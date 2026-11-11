"""Integration tests: compile small C fixtures sanitized and check classify on a real run.

Covers the crash classes the assignment enumerates (R11): heap/stack overflow, use-after-free,
double free, null dereference, division by zero, timeout, and a plain exit(1) that must NOT be a
vulnerability. Skipped automatically if clang is unavailable.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from pvt.run import run_once          # noqa: E402
from pvt.classify import classify     # noqa: E402

FIX = Path(__file__).resolve().parents[1] / "fixtures"
SAN = ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined",
       "-fno-omit-frame-pointer", "-g", "-O1"]

pytestmark = pytest.mark.skipif(shutil.which("clang") is None, reason="clang not available")


def _build(src: Path, tmp: Path) -> Path:
    out = tmp / (src.stem)
    cp = subprocess.run(["clang", *SAN, str(src), "-o", str(out)], capture_output=True, text=True)
    assert cp.returncode == 0, cp.stderr
    return out


def _run(binary, args=None, timeout=10):
    return run_once(binary, args or [], delivery="stdin", input_bytes=b"",
                    profile="sanitized", timeout_sec=timeout, cpu_sec=timeout + 5,
                    fsize_mb=64, rss_mb=2048)


@pytest.mark.parametrize("src,etype,mech,confirmed", [
    ("heap_overflow.c", "heap-buffer-overflow", "asan", True),
    ("stack_overflow.c", "stack-buffer-overflow", "asan", True),
    ("uaf.c", "heap-use-after-free", "asan", True),
    ("double_free.c", "double-free", "asan", True),
    ("null_deref.c", "null-pointer-dereference", "asan", True),
    ("div_zero.c", "division-by-zero", "ubsan", True),
])
def test_crash_classes(tmp_path, src, etype, mech, confirmed):
    binary = _build(FIX / src, tmp_path)
    c = classify(_run(binary))
    assert c.error_type == etype, (src, c.error_type)
    assert c.mechanism == mech
    assert c.confirmed is confirmed
    assert c.signature is not None


def test_exit1_is_not_a_vulnerability(tmp_path):
    binary = _build(FIX / "exit1.c", tmp_path)
    c = classify(_run(binary))
    assert c.confirmed is False
    assert c.mechanism == "none"


def test_timeout_is_not_confirmed(tmp_path):
    binary = _build(FIX / "timeout_loop.c", tmp_path)
    r = _run(binary, timeout=2)
    c = classify(r)
    assert r.timed_out is True
    assert c.confirmed is False
    assert c.detail == "timeout"


def test_caller_fix_callee_frame(tmp_path):
    # The crash is in the callee (store/memcpy); the signature points there, which lets correlation
    # link a fix placed in the caller via the stack trace.
    binary = _build(FIX / "caller_fix_callee.c", tmp_path)
    c = classify(_run(binary))
    assert c.confirmed and c.error_type == "stack-buffer-overflow"
    assert c.signature.func in ("store", "__interceptor_memcpy", "memcpy") or "store" in str(c.signature)
