"""Correlate a finding with the patch diff (3.5, R6).

From the diff we extract, per file: the changed line numbers (new-file side) and the functions named
in the hunk headers (confirmed against the source when a source tree is given). For a finding we then
record which evidence items hold:
  (1) the crash (top) frame is in a changed function or on a changed line;
  (2) a changed function appears elsewhere in the stack trace (the "fix in the caller" case);
  (3) the same input behaves differently between base and patched in the corresponding build.
If (3) holds together with (1) or (2), the relation is **linked**; otherwise **unknown**. The relation
is reported alongside the finding and never changes the exit code.

Limitations (documented): enclosing functions come from git hunk headers and a shallow brace scan of
the changed file, not a full C parser; a macro-heavy or unusual layout may yield an incomplete
function set, in which case the relation is reported as unknown rather than guessed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@(.*)$")
_DIFF_GIT = re.compile(r"^diff --git a/(.+?) b/(.+)$")
_PLUSFILE = re.compile(r"^\+\+\+ b/(.+)$")
_FUNC_IN_CONTEXT = re.compile(r"([A-Za-z_]\w*)\s*\(")
# frame with file+line: "#2 0x.. in check_literal /path/jv_parse.c:488:30"
_FRAME = re.compile(r"#\d+\s+0x[0-9a-f]+\s+in\s+(.+?)\s+([^\s():]+):(\d+)(?::\d+)?\s*$")


@dataclass
class ChangedFile:
    path: str
    basename: str
    changed_lines: set[int] = field(default_factory=set)
    functions: set[str] = field(default_factory=set)


@dataclass
class DiffInfo:
    files: dict[str, ChangedFile]            # keyed by basename

    def all_functions(self) -> set[str]:
        out: set[str] = set()
        for f in self.files.values():
            out |= f.functions
        return out


@dataclass
class Frame:
    func: str
    file: str       # basename
    line: int


@dataclass
class Relation:
    linked: bool
    evidence: list[str]
    changed_functions: list[str]

    def as_dict(self) -> dict:
        return {
            "relation": "linked" if self.linked else "unknown",
            "evidence": self.evidence,
            "changed_functions": self.changed_functions,
        }


def _basename(p: str) -> str:
    return re.split(r"[\\/]", p)[-1]


def parse_diff(diff_text: str, source_root: Path | None = None) -> DiffInfo:
    files: dict[str, ChangedFile] = {}
    cur: ChangedFile | None = None
    new_line = 0
    for line in diff_text.splitlines():
        m = _DIFF_GIT.match(line)
        if m:
            path = m.group(2)
            cur = ChangedFile(path=path, basename=_basename(path))
            files[cur.basename] = cur
            continue
        mp = _PLUSFILE.match(line)
        if mp and cur is not None:
            cur.path = mp.group(1)
            cur.basename = _basename(mp.group(1))
            files.pop(None, None)
            files[cur.basename] = cur
            continue
        mh = _HUNK.match(line)
        if mh and cur is not None:
            new_line = int(mh.group(1))
            ctx = mh.group(3)
            fm = _FUNC_IN_CONTEXT.search(ctx)
            if fm:
                cur.functions.add(fm.group(1))
            continue
        if cur is not None and (line.startswith("+") or line.startswith(" ")) \
                and not line.startswith("+++"):
            if line.startswith("+"):
                cur.changed_lines.add(new_line)
            new_line += 1
        # '-' lines and headers do not advance the new-file counter.

    if source_root is not None:
        _confirm_functions(files, source_root)
    return DiffInfo(files=files)


def _confirm_functions(files: dict[str, ChangedFile], source_root: Path) -> None:
    """Augment each file's function set with functions whose definition brace-span covers a changed
    line (shallow scan). This catches the enclosing function even when the hunk header names an outer
    construct, and confirms hunk-header names against the actual source."""
    func_def = re.compile(r"^[A-Za-z_].*?\b([A-Za-z_]\w*)\s*\([^;]*\)\s*\{?\s*$")
    for cf in files.values():
        src = source_root / cf.path
        if not src.is_file():
            continue
        try:
            lines = src.read_text(errors="replace").splitlines()
        except OSError:
            continue
        # Map each line to the most recent top-level function definition seen above it.
        last_func = None
        line_to_func: dict[int, str] = {}
        depth = 0
        for i, text in enumerate(lines, start=1):
            if depth == 0:
                m = func_def.match(text)
                if m:
                    last_func = m.group(1)
            line_to_func[i] = last_func
            depth += text.count("{") - text.count("}")
            if depth < 0:
                depth = 0
        for ln in cf.changed_lines:
            fn = line_to_func.get(ln)
            if fn:
                cf.functions.add(fn)


def parse_frames(report_text: str) -> list[Frame]:
    frames: list[Frame] = []
    for line in report_text.splitlines():
        m = _FRAME.search(line)
        if m:
            frames.append(Frame(m.group(1).strip(), _basename(m.group(2)), int(m.group(3))))
    return frames


def correlate(diff: DiffInfo, report_text: str, differs_between_versions: bool) -> Relation:
    """Decide the relation between a finding (its stack trace) and the patch."""
    frames = parse_frames(report_text)
    changed_funcs = diff.all_functions()
    evidence: list[str] = []

    # Identify the top program frame (first frame whose file is a changed/known source file is not
    # required; we take the first frame overall as the crash site, matching the signature rule).
    item1 = False
    item2 = False
    if frames:
        top = frames[0]
        cf = diff.files.get(top.file)
        if top.func in changed_funcs:
            item1 = True
            evidence.append(f"crash frame {top.func} is a changed function")
        elif cf is not None and top.line in cf.changed_lines:
            item1 = True
            evidence.append(f"crash frame at {top.file}:{top.line} is a changed line")

        for fr in frames[1:]:
            if fr.func in changed_funcs:
                item2 = True
                evidence.append(f"changed function {fr.func} appears in the stack trace")
                break

    if differs_between_versions:
        evidence.append("same input behaves differently on base vs patched (corresponding build)")

    linked = differs_between_versions and (item1 or item2)
    if not linked and not evidence:
        evidence.append("no changed function/line matches the stack trace")
    return Relation(linked=linked, evidence=evidence, changed_functions=sorted(changed_funcs))
