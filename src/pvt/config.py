"""Load and validate a target.yaml configuration.

The configuration is the *only* target-specific knowledge the tool has (R3): it carries the build
commands, the binary path, how test inputs are delivered, and the test sets. Nothing here encodes a
verdict, and the loader keeps all referenced paths inside the target directory so a target cannot
reach elsewhere in the filesystem.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

TEST_KINDS = ("functional", "boundary", "invalid", "security")
DELIVERIES = ("stdin", "file", "argv")


class ConfigError(Exception):
    """Raised for a missing or malformed configuration (maps to exit 30)."""


@dataclass(frozen=True)
class TestCase:
    id: str
    kind: str                      # one of TEST_KINDS
    delivery: str                  # one of DELIVERIES
    args: list[str]
    input_bytes: bytes             # the input to deliver (already read from inline/file)
    input_desc: str                # human description of where the input came from
    expect_stdout: str | None = None
    expect_stdout_regex: str | None = None
    expect_exit: int | None = None
    oracle_source: str | None = None

    @property
    def is_security(self) -> bool:
        return self.kind == "security"

    @property
    def is_functional_oracle(self) -> bool:
        # functional + boundary are the "valid input" oracle tests (R10); invalid tests check
        # predictable failure; security tests carry no oracle.
        return self.kind in ("functional", "boundary", "invalid")


@dataclass(frozen=True)
class RunLimits:
    timeout_sec: float = 15.0
    sanitized_timeout_factor: float = 4.0
    cpu_sec: int = 30
    fsize_mb: int = 64
    rss_mb: int = 2048


@dataclass(frozen=True)
class TargetConfig:
    name: str
    dir: Path                      # the target directory (absolute)
    source_dir: Path               # absolute path to the base source tree
    build: dict[str, list[list[str]]]   # profile -> list of argv command lists
    binary: str                    # binary path relative to build dir
    limits: RunLimits
    tests: dict[str, list[TestCase]]
    versions: dict[str, dict[str, Any]]

    def all_tests(self) -> list[TestCase]:
        out: list[TestCase] = []
        for kind in TEST_KINDS:
            out.extend(self.tests.get(kind, []))
        return out

    def security_tests(self) -> list[TestCase]:
        return list(self.tests.get("security", []))

    def oracle_tests(self) -> list[TestCase]:
        out: list[TestCase] = []
        for kind in ("functional", "boundary", "invalid"):
            out.extend(self.tests.get(kind, []))
        return out


def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise ConfigError(msg)


def _safe_path(base: Path, rel: str, what: str) -> Path:
    """Resolve *rel* against *base* and ensure the result stays inside *base*."""
    base = base.resolve()
    p = (base / rel).resolve()
    try:
        p.relative_to(base)
    except ValueError:
        raise ConfigError(f"{what} path {rel!r} escapes the target directory")
    return p


def _parse_argv_list(raw: Any, what: str) -> list[list[str]]:
    _require(isinstance(raw, list) and raw, f"{what} must be a non-empty list of commands")
    cmds: list[list[str]] = []
    for cmd in raw:
        _require(isinstance(cmd, list) and all(isinstance(a, (str, int, float)) for a in cmd),
                 f"{what}: each command must be an argv list of scalars (no shell strings)")
        cmds.append([str(a) for a in cmd])
    return cmds


def _parse_tests(raw: dict[str, Any], target_dir: Path) -> dict[str, list[TestCase]]:
    tests: dict[str, list[TestCase]] = {k: [] for k in TEST_KINDS}
    seen_ids: set[str] = set()
    for kind in TEST_KINDS:
        for entry in (raw.get(kind) or []):
            _require(isinstance(entry, dict), f"test entry in {kind} must be a mapping")
            tid = entry.get("id")
            _require(isinstance(tid, str) and tid, f"a {kind} test is missing an id")
            _require(tid not in seen_ids, f"duplicate test id {tid!r}")
            seen_ids.add(tid)

            delivery = entry.get("delivery", "stdin")
            _require(delivery in DELIVERIES, f"{tid}: delivery must be one of {DELIVERIES}")

            if "input_inline" in entry:
                data = entry["input_inline"]
                _require(isinstance(data, str), f"{tid}: input_inline must be a string")
                input_bytes = data.encode()
                input_desc = "inline"
            elif "input_file" in entry:
                p = _safe_path(target_dir, entry["input_file"], f"{tid} input_file")
                _require(p.is_file(), f"{tid}: input_file {entry['input_file']} not found")
                input_bytes = p.read_bytes()
                input_desc = entry["input_file"]
            else:
                input_bytes = b""
                input_desc = "empty"

            args = entry.get("args", [])
            _require(isinstance(args, list), f"{tid}: args must be a list")
            args = [str(a) for a in args]

            if delivery in ("file", "argv"):
                _require(any("{INPUT}" in a for a in args),
                         f"{tid}: delivery {delivery} requires an {{INPUT}} placeholder in args")

            exp_exit = entry.get("expect_exit")
            _require(exp_exit is None or isinstance(exp_exit, int),
                     f"{tid}: expect_exit must be an integer")

            if kind != "security":
                _require("oracle_source" in entry and entry["oracle_source"],
                         f"{tid}: non-security tests require an oracle_source (R4)")

            tests[kind].append(TestCase(
                id=tid, kind=kind, delivery=delivery, args=args,
                input_bytes=input_bytes, input_desc=input_desc,
                expect_stdout=entry.get("expect_stdout"),
                expect_stdout_regex=entry.get("expect_stdout_regex"),
                expect_exit=exp_exit,
                oracle_source=entry.get("oracle_source"),
            ))
    return tests


def load_target(path: str | os.PathLike) -> TargetConfig:
    """Load a target.yaml, validating structure and path safety. Raises ConfigError on any problem."""
    cfg_path = Path(path).resolve()
    _require(cfg_path.is_file(), f"target config not found: {path}")
    try:
        raw = yaml.safe_load(cfg_path.read_text())
    except yaml.YAMLError as e:
        raise ConfigError(f"invalid YAML in {path}: {e}")
    _require(isinstance(raw, dict), "target config must be a mapping")

    target_dir = cfg_path.parent
    name = raw.get("name")
    _require(isinstance(name, str) and name, "target config needs a non-empty name")

    source_dir = _safe_path(target_dir, raw.get("source_dir", "src-base"), "source_dir")
    _require(source_dir.is_dir(), f"source_dir {raw.get('source_dir')} is not a directory")

    build_raw = raw.get("build")
    _require(isinstance(build_raw, dict), "build must be a mapping of profile -> commands")
    _require("release" in build_raw and "sanitized" in build_raw,
             "build must define both 'release' and 'sanitized' profiles")
    build = {prof: _parse_argv_list(cmds, f"build.{prof}") for prof, cmds in build_raw.items()}

    binary = raw.get("binary")
    _require(isinstance(binary, str) and binary, "binary (path relative to build dir) is required")

    run_raw = raw.get("run", {}) or {}
    limits = RunLimits(
        timeout_sec=float(run_raw.get("timeout_sec", 15.0)),
        sanitized_timeout_factor=float(run_raw.get("sanitized_timeout_factor", 4.0)),
        cpu_sec=int(run_raw.get("cpu_sec", 30)),
        fsize_mb=int(run_raw.get("fsize_mb", 64)),
        rss_mb=int(run_raw.get("rss_mb", 2048)),
    )

    tests = _parse_tests(raw.get("tests", {}) or {}, target_dir)
    _require(tests["security"], "at least one security test (triggering input) is required")

    versions = raw.get("versions", {}) or {}
    _require(isinstance(versions, dict), "versions must be a mapping")

    return TargetConfig(
        name=name, dir=target_dir, source_dir=source_dir, build=build,
        binary=binary, limits=limits, tests=tests, versions=versions,
    )
