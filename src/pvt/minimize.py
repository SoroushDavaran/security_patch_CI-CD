"""Automatic minimization of a triggering input by delta debugging (3.7, R15).

We shrink the input with a ddmin-style search whose predicate is "the minimized input still produces
the **same signature**" (error type + crash function + file) on the sanitized build of the version
that fails — never "nonzero exit", which would accept an unrelated failure. The search runs within a
fixed budget of executions and keeps the smallest input that still reproduces the signature; the
caller re-checks that input with three replays.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .classify import classify, Signature
from .run import run_once


@dataclass
class MinimizeResult:
    original: bytes
    minimized: bytes
    runs: int
    budget_exhausted: bool
    signature: str


def ddmin(data: bytes, predicate: Callable[[bytes], bool], *, max_runs: int = 300) -> tuple[bytes, int, bool]:
    """Return (minimized_data, runs_used, budget_exhausted). `predicate(candidate)` is True iff the
    candidate still reproduces the target signature. `data` must already satisfy the predicate."""
    runs = 0
    exhausted = False

    def test(cand: bytes) -> bool:
        nonlocal runs, exhausted
        if runs >= max_runs:
            exhausted = True
            return False
        runs += 1
        return predicate(cand)

    best = data
    n = 2
    while len(best) >= 2 and not exhausted:
        chunk = max(1, len(best) // n)
        subsets = [best[i:i + chunk] for i in range(0, len(best), chunk)]
        reduced = False
        # Try removing each complement (ddmin: prefer removing large pieces first).
        for i in range(len(subsets)):
            complement = b"".join(subsets[:i] + subsets[i + 1:])
            if complement and test(complement):
                best = complement
                n = max(n - 1, 2)
                reduced = True
                break
        if not reduced:
            if n >= len(best):
                break
            n = min(len(best), n * 2)
    return best, runs, exhausted


def make_signature_predicate(binary: Path, test_case, target_sig: str, *,
                             timeout_sec: float, cpu_sec: int, fsize_mb: int, rss_mb: int
                             ) -> Callable[[bytes], bool]:
    """Build a predicate that runs `binary` (sanitized) on candidate bytes delivered the same way as
    `test_case`, and returns True iff the classified signature equals `target_sig`."""
    def predicate(candidate: bytes) -> bool:
        r = run_once(binary, test_case.args, delivery=test_case.delivery,
                     input_bytes=candidate, profile="sanitized",
                     timeout_sec=timeout_sec, cpu_sec=cpu_sec, fsize_mb=fsize_mb, rss_mb=rss_mb)
        c = classify(r)
        return bool(c.confirmed and c.signature and c.signature.key() == target_sig)
    return predicate


def minimize(binary: Path, test_case, target_sig: str, data: bytes, *,
             timeout_sec: float, cpu_sec: int, fsize_mb: int, rss_mb: int,
             max_runs: int = 300) -> MinimizeResult:
    predicate = make_signature_predicate(
        binary, test_case, target_sig,
        timeout_sec=timeout_sec, cpu_sec=cpu_sec, fsize_mb=fsize_mb, rss_mb=rss_mb)
    if not predicate(data):
        # The original does not reproduce under the predicate (e.g. flaky) — keep it unchanged.
        return MinimizeResult(original=data, minimized=data, runs=1,
                              budget_exhausted=False, signature=target_sig)
    minimized, runs, exhausted = ddmin(data, predicate, max_runs=max_runs)
    return MinimizeResult(original=data, minimized=minimized, runs=runs + 1,
                          budget_exhausted=exhausted, signature=target_sig)
