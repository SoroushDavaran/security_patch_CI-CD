"""Classify how a run terminated: error type, detection mechanism, and a cross-version signature.

This is classification, not root-cause analysis (R11). The rules (3.4):
  * detection mechanism = ASan report / UBSan report / stack protector (canary) / glibc heap check /
    plain OS signal / none;
  * error type comes from the sanitizer report or the binary protection message;
  * a *confirmed* memory-safety error is one a sanitizer or a binary protection classified into a
    memory-safety error type. A plain unclassified signal is NOT confirmed (-> leads to INCONCLUSIVE,
    not a security failure). A normal non-zero exit (error message + exit(1)) is never a vulnerability.
  * signature = error type + the top stack frame inside the program's own code (function and file),
    used for replay matching, cross-version matching and minimization. Line numbers are excluded on
    purpose (they move between versions).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .run import RunResult

# Memory-safety / security error types we recognize as "confirmed" when a tool classifies them.
MEMORY_SAFETY_TYPES = {
    "heap-buffer-overflow", "stack-buffer-overflow", "global-buffer-overflow",
    "heap-use-after-free", "stack-use-after-return", "stack-use-after-scope",
    "use-after-poison", "double-free", "bad-free", "invalid-free",
    "null-pointer-dereference", "wild-pointer-dereference",
    "dynamic-stack-buffer-overflow", "negative-size-param",
    # UBSan-classified runtime errors that the assignment treats as errors (R11):
    "division-by-zero", "shift-out-of-bounds", "signed-integer-overflow",
    "load-of-misaligned-address", "object-size-mismatch", "array-index-out-of-bounds",
}

MECH_ASAN = "asan"
MECH_UBSAN = "ubsan"
MECH_CANARY = "stack_protector"   # __stack_chk_fail
MECH_GLIBC = "glibc"              # glibc heap consistency check
MECH_SIGNAL = "signal"            # plain OS signal, unclassified
MECH_NONE = "none"

_ASAN_TYPE = re.compile(r"ERROR:\s+AddressSanitizer:\s+([a-z0-9\-]+)")
_ASAN_SEGV = re.compile(r"AddressSanitizer:\s+SEGV on unknown address\s+0x([0-9a-f]+)")
# A stack frame that carries a source file:  #1 0x... in <func> /path/<file>.c:<line>:<col>
# The path class excludes ':' so the trailing :line[:col] is not swallowed into the path.
_FRAME = re.compile(r"#\d+\s+0x[0-9a-f]+\s+in\s+(.+?)\s+([^\s():]+):(\d+)(?::\d+)?\s*$")
_UBSAN_LINE = re.compile(r"(\S+):(\d+):(?:\d+:)?\s+runtime error:\s+(.+)")

_SKIP_FUNC = ("__asan", "__ubsan", "__interceptor", "asan_", "__sanitizer")
_SKIP_FILE = ("/usr/", "libc.so", "/lib/", "compiler-rt", "sanitizer_common")


@dataclass(frozen=True)
class Signature:
    error_type: str
    func: str
    file: str            # basename only, so it matches across worktrees/builds

    def key(self) -> str:
        return f"{self.error_type}@{self.func}@{self.file}"

    def __str__(self) -> str:
        return self.key()


@dataclass
class Classification:
    error_type: str | None        # e.g. "heap-buffer-overflow", or None if nothing classified
    mechanism: str                # one of the MECH_* constants
    signature: Signature | None
    confirmed: bool               # True only for a classified memory-safety error type
    detail: str = ""              # short human note

    def as_dict(self) -> dict:
        return {
            "error_type": self.error_type,
            "mechanism": self.mechanism,
            "confirmed": self.confirmed,
            "signature": self.signature.key() if self.signature else None,
            "signature_parts": (
                {"error_type": self.signature.error_type, "func": self.signature.func,
                 "file": self.signature.file} if self.signature else None),
            "detail": self.detail,
        }


def _basename(path: str) -> str:
    return re.split(r"[\\/]", path)[-1]


def _top_program_frame(report: str) -> tuple[str, str] | None:
    """Return (func, file_basename) of the first stack frame inside the program's own code."""
    for line in report.splitlines():
        m = _FRAME.search(line)
        if not m:
            continue
        func, path = m.group(1).strip(), m.group(2)
        if any(func.startswith(p) for p in _SKIP_FUNC):
            continue
        if any(s in path for s in _SKIP_FILE):
            continue
        return func, _basename(path)
    return None


def _classify_asan(log: str) -> Classification:
    seg = _ASAN_SEGV.search(log)
    if seg:
        addr = int(seg.group(1), 16)
        etype = "null-pointer-dereference" if addr < 0x1000 else "wild-pointer-dereference"
    else:
        m = _ASAN_TYPE.search(log)
        etype = m.group(1) if m else "asan-error"
        # ASan phrases some errors as a sentence, e.g. "attempting double-free on 0x..." or
        # "attempting free on address which was not malloc()-ed".
        if etype == "attempting":
            if "double-free" in log:
                etype = "double-free"
            elif "not malloc" in log or "free on address" in log:
                etype = "bad-free"
    frame = _top_program_frame(log)
    sig = Signature(etype, frame[0], frame[1]) if frame else None
    confirmed = etype in MEMORY_SAFETY_TYPES and sig is not None
    return Classification(etype, MECH_ASAN, sig, confirmed, detail="AddressSanitizer report")


def _ubsan_type(msg: str) -> str:
    msg = msg.lower()
    if "out of bounds" in msg or "out-of-bounds for" in msg:
        return "array-index-out-of-bounds"
    if "division by zero" in msg:
        return "division-by-zero"
    if "shift" in msg:
        return "shift-out-of-bounds"
    if "null pointer" in msg:
        return "null-pointer-dereference"
    if "signed integer overflow" in msg:
        return "signed-integer-overflow"
    if "misaligned" in msg:
        return "load-of-misaligned-address"
    return "undefined-behavior"


def _classify_ubsan(log: str) -> Classification:
    m = _UBSAN_LINE.search(log)
    if m:
        path, _line, msg = m.group(1), m.group(2), m.group(3)
        etype = _ubsan_type(msg)
        frame = _top_program_frame(log)
        if frame:
            sig = Signature(etype, frame[0], frame[1])
        else:
            sig = Signature(etype, "<ubsan>", _basename(path))
        confirmed = etype in MEMORY_SAFETY_TYPES
        return Classification(etype, MECH_UBSAN, sig, confirmed, detail=f"UBSan: {msg[:80]}")
    return Classification("undefined-behavior", MECH_UBSAN, None, False, detail="UBSan report")


def classify(result: RunResult) -> Classification:
    """Classify a RunResult. Sanitizer reports take priority (detected by *content*, since a combined
    ASan+UBSan runtime may route an ASan report into either log file), then binary-protection
    messages in stderr, then plain signals."""
    stderr = result.stderr.decode(errors="replace")
    # 1) Sanitizer reports. Scan both sanitizer log files together; fall back to stderr only if a
    #    sanitizer marker appears there (e.g. log_path did not take effect).
    sanitizer_text = "\n".join(t for t in (result.asan_log, result.ubsan_log) if t.strip())
    if "AddressSanitizer" not in sanitizer_text and "runtime error:" not in sanitizer_text:
        if "AddressSanitizer" in stderr or "runtime error:" in stderr:
            sanitizer_text = stderr
    if "AddressSanitizer" in sanitizer_text:
        return _classify_asan(sanitizer_text)
    if "runtime error:" in sanitizer_text:
        return _classify_ubsan(sanitizer_text)

    # 2) Binary-protection / libc messages.
    if "stack smashing detected" in stderr or "__stack_chk_fail" in stderr:
        return Classification("stack-buffer-overflow", MECH_CANARY, None, True,
                              detail="stack protector (__stack_chk_fail)")
    for pat in ("double free or corruption", "free(): invalid", "malloc(): ",
                "corrupted", "munmap_chunk(): invalid pointer"):
        if pat in stderr:
            etype = "double-free" if "double free" in stderr else "heap-corruption"
            return Classification(etype, MECH_GLIBC, None, etype in MEMORY_SAFETY_TYPES,
                                  detail=f"glibc: {pat}")

    # 3) Plain signals (unclassified -> not confirmed).
    if result.timed_out:
        return Classification(None, MECH_NONE, None, False, detail="timeout")
    if result.signal_num is not None:
        return Classification(result.signal_name or f"signal-{result.signal_num}",
                              MECH_SIGNAL, None, False,
                              detail=f"terminated by {result.signal_name}")

    # 4) Normal exit (zero or non-zero) is not a security error by itself.
    return Classification(None, MECH_NONE, None, False,
                          detail=f"exit {result.exit_code}")
