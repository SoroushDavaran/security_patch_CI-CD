"""Resolve versions and build them, each in its own git worktree, for both profiles.

A "version" is a git revision (for --base/--patched) or the base revision plus a diff file applied in
a throwaway worktree and committed (for --patch) — either way we end up with a commit hash. Each
(version, profile) pair is built in its own worktree so release and sanitized never clobber each
other (3.3). The tool, not the target, owns the sanitizer flags; the release profile uses the
project's own flags. We record the commit hash, compiler version, flags, environment and the binary
SHA-256 for the reproducer bundle (R14) and the report.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

# Sanitizer build profile, fixed by the tool (3.3).
SAN_CFLAGS = ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined",
              "-fno-omit-frame-pointer", "-g", "-O1"]
SAN_LDFLAGS = ["-fsanitize=address,undefined"]
SAN_CC = "clang"

PLACEHOLDERS = {
    "release": {"CC": ["cc"], "CFLAGS": [], "LDFLAGS": []},
    "sanitized": {"CC": [SAN_CC], "CFLAGS": SAN_CFLAGS, "LDFLAGS": SAN_LDFLAGS},
}


class BuildError(Exception):
    """Build or configuration failure (maps to exit 30)."""


@dataclass
class BinaryInfo:
    profile: str
    path: Path
    sha256: str
    compiler: str
    compiler_version: str
    cflags: list[str]
    ldflags: list[str]
    build_log: str
    worktree: Path


@dataclass
class VersionBuild:
    label: str                 # "base" or "patched" (not used for any decision)
    commit: str
    patch_sha256: str | None
    binaries: dict[str, BinaryInfo] = field(default_factory=dict)  # profile -> BinaryInfo


def _run(argv: list[str], cwd: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(argv, cwd=str(cwd), env=env, capture_output=True, text=True)


def _git(args: list[str], cwd: Path) -> str:
    cp = _run(["git", *args], cwd)
    if cp.returncode != 0:
        raise BuildError(f"git {' '.join(args)} failed: {cp.stderr.strip()}")
    return cp.stdout.strip()


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def substitute(argv: list[str], mapping: dict[str, list[str]]) -> list[str]:
    """Substitute {NAME} placeholders. A token equal to '{NAME}' splices the mapped token list;
    a token merely containing '{NAME}' gets the space-joined value substituted in place."""
    out: list[str] = []
    for tok in argv:
        exact = None
        for name, vals in mapping.items():
            if tok == "{" + name + "}":
                exact = vals
                break
        if exact is not None:
            out.extend(exact)
            continue
        new = tok
        for name, vals in mapping.items():
            new = new.replace("{" + name + "}", " ".join(vals))
        out.append(new)
    return out


class Builder:
    def __init__(self, repo: Path, base_rev: str, work_root: Path):
        self.repo = Path(repo).resolve()
        if not (self.repo / ".git").exists():
            raise BuildError(f"{self.repo} is not a git repository")
        self.base_rev = base_rev
        self.work_root = Path(work_root).resolve()
        self.work_root.mkdir(parents=True, exist_ok=True)
        self._worktrees: list[Path] = []
        try:
            self.base_commit = _git(["rev-parse", "--verify", f"{base_rev}^{{commit}}"], self.repo)
        except BuildError as e:
            raise BuildError(f"cannot resolve base revision {base_rev!r}: {e}")

    # -- version resolution -------------------------------------------------
    def resolve_commit(self, *, rev: str | None = None, patch_file: str | None = None
                       ) -> tuple[str, str | None]:
        """Return (commit_hash, patch_sha256|None) for the patched/other version."""
        if rev is not None:
            try:
                return _git(["rev-parse", "--verify", f"{rev}^{{commit}}"], self.repo), None
            except BuildError as e:
                raise BuildError(f"cannot resolve revision {rev!r}: {e}")
        if patch_file is not None:
            pf = Path(patch_file).resolve()
            if not pf.is_file():
                raise BuildError(f"patch file not found: {patch_file}")
            patch_sha = _sha256_file(pf)
            wt = self._add_worktree(self.base_commit, tag="patch-apply")
            cp = _run(["git", "apply", "--whitespace=nowarn", str(pf)], wt)
            if cp.returncode != 0:
                raise BuildError(f"patch does not apply cleanly: {cp.stderr.strip()}")
            _git(["add", "-A"], wt)
            commit = _git(["-c", "user.name=pvt", "-c", "user.email=pvt@localhost",
                           "commit", "-q", "-m", "patched", "--no-verify"], wt) or \
                _git(["rev-parse", "HEAD"], wt)
            return _git(["rev-parse", "HEAD"], wt), patch_sha
        raise BuildError("resolve_commit needs either rev or patch_file")

    # -- worktrees ----------------------------------------------------------
    def _add_worktree(self, commit: str, tag: str) -> Path:
        n = len(self._worktrees)
        dest = self.work_root / f"wt-{tag}-{n}"
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        _git(["worktree", "add", "--detach", "-f", str(dest), commit], self.repo)
        self._worktrees.append(dest)
        return dest

    def cleanup(self):
        for wt in self._worktrees:
            _run(["git", "worktree", "remove", "--force", str(wt)], self.repo)
        _run(["git", "worktree", "prune"], self.repo)
        self._worktrees.clear()

    # -- building -----------------------------------------------------------
    def build(self, label: str, commit: str, profile: str, target) -> BinaryInfo:
        """Build one (version, profile) in a fresh worktree. Raises BuildError on failure."""
        if profile not in target.build:
            raise BuildError(f"target has no build profile {profile!r}")
        wt = self._add_worktree(commit, tag=f"{label}-{profile}")
        mapping = PLACEHOLDERS[profile]
        env = dict(os.environ)
        env.update({"LANG": "C", "LC_ALL": "C"})

        log_parts = []
        for raw_cmd in target.build[profile]:
            cmd = substitute(raw_cmd, mapping)
            cp = _run(cmd, wt, env=env)
            log_parts.append(f"$ {' '.join(cmd)}\n{cp.stdout}{cp.stderr}")
            if cp.returncode != 0:
                raise BuildError(
                    f"build failed ({label}/{profile}): {' '.join(cmd)}\n"
                    f"{cp.stdout[-2000:]}{cp.stderr[-2000:]}")

        binary = (wt / target.binary).resolve()
        if not binary.is_file():
            raise BuildError(f"expected binary {target.binary} not produced ({label}/{profile})")
        if not os.access(binary, os.X_OK):
            raise BuildError(f"binary {target.binary} is not executable ({label}/{profile})")

        cc = (mapping["CC"] or ["cc"])[0]
        ver = _run([cc, "--version"], wt)
        compiler_version = (ver.stdout.splitlines() or [""])[0].strip()

        return BinaryInfo(
            profile=profile, path=binary, sha256=_sha256_file(binary),
            compiler=cc, compiler_version=compiler_version,
            cflags=mapping["CFLAGS"], ldflags=mapping["LDFLAGS"],
            build_log="\n".join(log_parts), worktree=wt,
        )

    def build_version(self, label: str, commit: str, patch_sha: str | None, target,
                      profiles=("release", "sanitized")) -> VersionBuild:
        vb = VersionBuild(label=label, commit=commit, patch_sha256=patch_sha)
        for profile in profiles:
            vb.binaries[profile] = self.build(label, commit, profile, target)
        return vb
