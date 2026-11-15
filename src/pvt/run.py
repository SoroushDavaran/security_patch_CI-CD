"""Isolated execution of a target binary on one test input.

Every verdict in this tool comes from here: a real process, run with a fixed minimal environment and
hard resource limits, its termination recorded precisely (exit code / signal / timeout / resource
limit) with stdout, stderr and any sanitizer logs kept separate (R11, R2). This module is
Linux-only by design (the targets are ELF x86-64); it is meant to run inside the project container
or an equivalent isolated environment (R27).
"""
from __future__ import annotations

import os
import resource
import signal
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

# Sanitizer options (3.3). log_path routes sanitizer output to files so it never mixes with the
# program's own stderr. halt/abort on first error makes detection deterministic.
ASAN_BASE = "abort_on_error=1:halt_on_error=1:symbolize=1:detect_leaks=0"
UBSAN_BASE = "print_stacktrace=1:halt_on_error=1"

SIGNAL_NAMES = {int(s): s.name for s in signal.Signals}


@dataclass
class RunResult:
    profile: str                   # "release" or "sanitized"
    argv: list[str]
    exit_code: int | None          # process exit status if it exited normally, else None
    signal_num: int | None         # terminating signal number if killed by a signal, else None
    signal_name: str | None
    timed_out: bool
    rlimit_hit: bool               # CPU or file-size limit hit (SIGXCPU/SIGXFSZ or kill after CPU)
    stdout: bytes
    stderr: bytes
    asan_log: str                  # concatenated ASan report file(s), "" if none
    ubsan_log: str
    duration_sec: float
    env: dict[str, str]            # the environment actually used (for the reproducer bundle)
    input_desc: str = ""

    @property
    def terminated_by_signal(self) -> bool:
        return self.signal_num is not None

    def summary(self) -> str:
        if self.timed_out:
            return "timeout"
        if self.signal_num is not None:
            return f"signal {self.signal_name}({self.signal_num})"
        return f"exit {self.exit_code}"

    def as_dict(self) -> dict:
        return {
            "termination": self.summary(),
            "exit_code": self.exit_code,
            "signal_num": self.signal_num,
            "signal_name": self.signal_name,
            "timed_out": self.timed_out,
            "rlimit_hit": self.rlimit_hit,
            "stdout": self.stdout.decode(errors="replace"),
            "stderr": self.stderr.decode(errors="replace"),
        }


def _preexec(cpu_sec: int, fsize_mb: int, as_mb: int | None):
    """Child-process setup: new session (own process group) + resource limits."""
    def fn():
        os.setsid()
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_sec, cpu_sec))
        resource.setrlimit(resource.RLIMIT_FSIZE, (fsize_mb * 1024 * 1024,) * 2)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))  # no core dumps
        if as_mb is not None:
            lim = as_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (lim, lim))
    return fn


def _build_env(rundir: Path, sanitized: bool, rss_mb: int) -> dict[str, str]:
    env = {
        "PATH": "/usr/bin:/bin",
        "LANG": "C",
        "LC_ALL": "C",
        "TZ": "UTC",
        "HOME": str(rundir),
    }
    if sanitized:
        env["ASAN_OPTIONS"] = f"{ASAN_BASE}:hard_rss_limit_mb={rss_mb}:log_path={rundir}/asan"
        env["UBSAN_OPTIONS"] = f"{UBSAN_BASE}:log_path={rundir}/ubsan"
    return env


def _read_logs(rundir: Path, prefix: str) -> str:
    parts = []
    for p in sorted(rundir.glob(f"{prefix}.*")):
        try:
            parts.append(p.read_text(errors="replace"))
        except OSError:
            pass
    return "\n".join(parts)


def _subst_input(args: list[str], token: str, value: str) -> list[str]:
    return [a.replace(token, value) if token in a else a for a in args]


def run_once(
    binary: Path,
    args: list[str],
    *,
    delivery: str,
    input_bytes: bytes,
    profile: str,
    timeout_sec: float,
    cpu_sec: int,
    fsize_mb: int,
    rss_mb: int,
    input_desc: str = "",
    cwd: Path | None = None,
) -> RunResult:
    """Run *binary* once on one input, fully isolated. Never raises for target failures; a crash,
    timeout or limit hit is reported in the RunResult."""
    sanitized = profile == "sanitized"
    binary = Path(binary).resolve()

    with tempfile.TemporaryDirectory(prefix="pvt-run-") as td:
        rundir = Path(td)
        workdir = cwd or rundir
        env = _build_env(rundir, sanitized, rss_mb)

        final_args = list(args)
        stdin_data: bytes | None = None
        input_path: Path | None = None

        if delivery == "stdin":
            stdin_data = input_bytes
        elif delivery == "file":
            input_path = rundir / "input.bin"
            input_path.write_bytes(input_bytes)
            final_args = _subst_input(final_args, "{INPUT}", str(input_path))
        elif delivery == "argv":
            final_args = _subst_input(final_args, "{INPUT}", input_bytes.decode(errors="replace"))
        else:
            raise ValueError(f"unknown delivery {delivery!r}")

        argv = [str(binary), *final_args]
        # Do not apply RLIMIT_AS on sanitized runs (ASan reserves huge virtual memory); rely on
        # hard_rss_limit_mb + the container there.
        as_mb = None if sanitized else rss_mb

        start = time.monotonic()
        timed_out = False
        try:
            proc = subprocess.Popen(
                argv, cwd=str(workdir), env=env,
                stdin=subprocess.PIPE if stdin_data is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                preexec_fn=_preexec(cpu_sec, fsize_mb, as_mb),
            )
        except OSError as e:
            # Binary missing / not executable: this is a tool/config/environment failure.
            raise RunError(f"cannot execute {binary}: {e}")

        try:
            out, err = proc.communicate(input=stdin_data, timeout=timeout_sec)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            out, err = proc.communicate()
        duration = time.monotonic() - start

        rc = proc.returncode
        exit_code: int | None
        sig_num: int | None
        if rc is not None and rc < 0:
            sig_num = -rc
            exit_code = None
        else:
            sig_num = None
            exit_code = rc
        sig_name = SIGNAL_NAMES.get(sig_num) if sig_num is not None else None

        rlimit_hit = sig_num in (signal.SIGXCPU, signal.SIGXFSZ)

        return RunResult(
            profile=profile, argv=argv, exit_code=exit_code,
            signal_num=sig_num, signal_name=sig_name,
            timed_out=timed_out, rlimit_hit=bool(rlimit_hit),
            stdout=out or b"", stderr=err or b"",
            asan_log=_read_logs(rundir, "asan"),
            ubsan_log=_read_logs(rundir, "ubsan"),
            duration_sec=duration, env=env, input_desc=input_desc,
        )


class RunError(Exception):
    """Raised when the binary cannot be executed at all (tool/environment error -> exit 30)."""
