"""Unit tests for classify.py — sanitizer/signal parsing, error type, mechanism, signature."""
import signal

from pvt.classify import classify, Signature
from pvt.run import RunResult


def mk(asan="", ubsan="", stderr=b"", exit_code=0, sig=None, timed_out=False):
    return RunResult(
        profile="sanitized", argv=["x"], exit_code=None if sig else exit_code,
        signal_num=sig, signal_name=(signal.Signals(sig).name if sig else None),
        timed_out=timed_out, rlimit_hit=False, stdout=b"", stderr=stderr,
        asan_log=asan, ubsan_log=ubsan, duration_sec=0.0, env={},
    )


ASAN_HEAP = """=================================================================
==1==ERROR: AddressSanitizer: heap-buffer-overflow on address 0x60200000 at pc 0x1 bp 0x2 sp 0x3
WRITE of size 1 at 0x60200000 thread T0
    #0 0x111 in __interceptor_malloc (/x+0x1)
    #1 0x222 in tokenadd /home/u/jq/src/jv_parse.c:391:3
    #2 0x333 in check_literal /home/u/jq/src/jv_parse.c:488:30
    #3 0x444 in main /home/u/jq/src/main.c:528:34
"""

ASAN_UAF = """==1==ERROR: AddressSanitizer: heap-use-after-free on address 0x60200000
READ of size 4 thread T0
    #0 0x1 in use_it /app/foo.c:12:5
"""

ASAN_SEGV_NULL = """==1==ERROR: AddressSanitizer: SEGV on unknown address 0x000000000000 (pc 0x1 bp 0x2)
    #0 0x1 in deref /app/bar.c:7:9
"""

UBSAN_DIV0 = "/app/calc.c:9:12: runtime error: division by zero\n    #0 0x1 in divide /app/calc.c:9:12\n"


def test_asan_heap_overflow_signature_skips_interceptor():
    c = classify(mk(ubsan=ASAN_HEAP))  # combined runtime may route ASan into the ubsan file
    assert c.error_type == "heap-buffer-overflow"
    assert c.mechanism == "asan"
    assert c.confirmed is True
    # top *program* frame is tokenadd (the interceptor frame is skipped), file basename only.
    assert c.signature == Signature("heap-buffer-overflow", "tokenadd", "jv_parse.c")
    assert c.signature.key() == "heap-buffer-overflow@tokenadd@jv_parse.c"


def test_asan_use_after_free():
    c = classify(mk(asan=ASAN_UAF))
    assert c.error_type == "heap-use-after-free"
    assert c.confirmed and c.signature.func == "use_it" and c.signature.file == "foo.c"


def test_asan_segv_null_is_null_deref():
    c = classify(mk(asan=ASAN_SEGV_NULL))
    assert c.error_type == "null-pointer-dereference"
    assert c.mechanism == "asan" and c.confirmed is True


def test_ubsan_division_by_zero():
    c = classify(mk(ubsan=UBSAN_DIV0))
    assert c.error_type == "division-by-zero"
    assert c.mechanism == "ubsan" and c.confirmed is True
    assert c.signature.func == "divide" and c.signature.file == "calc.c"


UBSAN_OOB = ("/app/rec.c:10:9: runtime error: index 40 out of bounds for type "
             "'volatile char[40]'\n    #0 0x1 in emit /app/rec.c:10:9\n")


def test_ubsan_out_of_bounds_is_confirmed_memory_error():
    c = classify(mk(ubsan=UBSAN_OOB))
    assert c.error_type == "array-index-out-of-bounds"
    assert c.mechanism == "ubsan" and c.confirmed is True
    assert c.signature.func == "emit" and c.signature.file == "rec.c"


def test_stack_canary_is_confirmed():
    c = classify(mk(stderr=b"*** stack smashing detected ***: terminated\n", sig=signal.SIGABRT))
    assert c.error_type == "stack-buffer-overflow"
    assert c.mechanism == "stack_protector" and c.confirmed is True


def test_plain_segv_not_confirmed():
    c = classify(mk(sig=signal.SIGSEGV))
    assert c.mechanism == "signal"
    assert c.confirmed is False
    assert c.error_type == "SIGSEGV"


def test_normal_nonzero_exit_is_not_a_vulnerability():
    c = classify(mk(exit_code=1, stderr=b"error: bad input\n"))
    assert c.confirmed is False
    assert c.mechanism == "none"


def test_timeout_not_confirmed():
    c = classify(mk(timed_out=True, sig=signal.SIGKILL))
    assert c.confirmed is False
    assert c.detail == "timeout"
