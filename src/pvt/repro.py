"""Reproducer bundles and the regression corpus (3.7, R14, R16).

A bundle is a self-contained directory for one confirmed error: the original and minimized inputs, a
copy of the sanitized binary and its SHA-256, the commit hash, build settings, effective environment,
the exact command, the observed result, three replay results with a flaky flag, and a `replay.sh`
that re-runs it via `pvt replay`. The regression corpus stores each minimized input under
`regression/<target>/<id>/` with the signature expected on the base and the "no such error" check for
the patch; every later `validate` run loads the corpus inputs automatically.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
from dataclasses import dataclass, field
from pathlib import Path

from .classify import classify, Classification
from .run import run_once, RunResult


@dataclass
class ReplayOutcome:
    signature: str | None
    termination: str
    confirmed: bool

    def as_dict(self) -> dict:
        return {"signature": self.signature, "termination": self.termination, "confirmed": self.confirmed}


@dataclass
class ReplaySet:
    outcomes: list[ReplayOutcome]
    flaky: bool
    stable_signature: str | None

    def as_dict(self) -> dict:
        return {"flaky": self.flaky, "stable_signature": self.stable_signature,
                "replays": [o.as_dict() for o in self.outcomes]}


def run_replays(binary: Path, test_case, *, timeout_sec: float, cpu_sec: int, fsize_mb: int,
                rss_mb: int, input_bytes: bytes | None = None, n: int = 3) -> ReplaySet:
    """Run the same input n times (default 3) and decide whether the signature is stable (R14)."""
    data = test_case.input_bytes if input_bytes is None else input_bytes
    outcomes: list[ReplayOutcome] = []
    for _ in range(n):
        r = run_once(binary, test_case.args, delivery=test_case.delivery, input_bytes=data,
                     profile="sanitized", timeout_sec=timeout_sec, cpu_sec=cpu_sec,
                     fsize_mb=fsize_mb, rss_mb=rss_mb)
        c = classify(r)
        sig = c.signature.key() if (c.confirmed and c.signature) else None
        outcomes.append(ReplayOutcome(sig, r.summary(), c.confirmed))
    sigs = {o.signature for o in outcomes}
    confirmed_all = all(o.confirmed for o in outcomes)
    stable = next(iter(sigs)) if len(sigs) == 1 else None
    flaky = not (confirmed_all and len(sigs) == 1 and stable is not None)
    return ReplaySet(outcomes=outcomes, flaky=flaky, stable_signature=None if flaky else stable)


def _make_executable(p: Path) -> None:
    p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_bundle(bundle_dir: Path, *, target_name: str, test_id: str, version_label: str,
                 commit: str, binary_info, delivery: str, args: list[str], env: dict,
                 classification: Classification, run_result: RunResult,
                 original_input: bytes, minimized_input: bytes, replays: ReplaySet) -> Path:
    bundle_dir = Path(bundle_dir)
    bundle_dir.mkdir(parents=True, exist_ok=True)
    (bundle_dir / "input.bin").write_bytes(original_input)
    (bundle_dir / "minimized.bin").write_bytes(minimized_input)
    shutil.copy2(binary_info.path, bundle_dir / "binary")
    _make_executable(bundle_dir / "binary")

    manifest = {
        "target": target_name,
        "test_id": test_id,
        "version": version_label,
        "commit": commit,
        "binary_sha256": binary_info.sha256,
        "compiler": binary_info.compiler,
        "compiler_version": binary_info.compiler_version,
        "cflags": binary_info.cflags,
        "ldflags": binary_info.ldflags,
        "delivery": delivery,
        "args": args,
        "env": env,
        "error_type": classification.error_type,
        "mechanism": classification.mechanism,
        "signature": classification.signature.key() if classification.signature else None,
        "observed": run_result.summary(),
        "replays": replays.as_dict(),
    }
    (bundle_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))

    replay_sh = bundle_dir / "replay.sh"
    replay_sh.write_text(
        "#!/bin/sh\n"
        "# Re-run this reproducer. Requires the pvt tool on PATH, or set PVT to the launcher.\n"
        'DIR="$(cd "$(dirname "$0")" && pwd)"\n'
        '${PVT:-pvt} replay "$DIR"\n'
    )
    _make_executable(replay_sh)
    return bundle_dir


def load_manifest(bundle_dir: Path) -> dict:
    return json.loads((Path(bundle_dir) / "manifest.json").read_text())


# -- regression corpus ------------------------------------------------------

@dataclass
class CorpusEntry:
    target: str
    id: str
    input_path: Path
    signature: str
    error_type: str
    delivery: str
    args: list[str]
    expect_patch_stdout: str | None = None
    expect_patch_exit: int | None = None

    @property
    def input_bytes(self) -> bytes:
        return self.input_path.read_bytes()


def corpus_dir(regression_root: Path, target: str) -> Path:
    return Path(regression_root) / target


def add_to_corpus(regression_root: Path, target: str, entry_id: str, *, minimized_input: bytes,
                  signature: str, error_type: str, delivery: str, args: list[str],
                  expect_patch_stdout: str | None = None, expect_patch_exit: int | None = None
                  ) -> Path | None:
    """Save a minimized input to the corpus. Skips duplicates (same signature already present with
    identical bytes). Returns the entry directory, or None if skipped as a duplicate."""
    cdir = corpus_dir(regression_root, target)
    cdir.mkdir(parents=True, exist_ok=True)
    # Duplicate check: any existing entry with same signature and identical input bytes.
    for meta_path in cdir.glob("*/meta.json"):
        meta = json.loads(meta_path.read_text())
        if meta.get("signature") == signature:
            existing = (meta_path.parent / "input.bin")
            if existing.is_file() and existing.read_bytes() == minimized_input:
                return None
    entry_path = cdir / entry_id
    entry_path.mkdir(parents=True, exist_ok=True)
    (entry_path / "input.bin").write_bytes(minimized_input)
    meta = {
        "target": target, "id": entry_id, "signature": signature, "error_type": error_type,
        "delivery": delivery, "args": args,
        "expect_on_base": {"signature": signature},
        "expect_on_patch": {"no_such_error": True,
                            "expect_stdout": expect_patch_stdout, "expect_exit": expect_patch_exit},
    }
    (entry_path / "meta.json").write_text(json.dumps(meta, indent=2))
    return entry_path


def load_corpus(regression_root: Path, target: str) -> list[CorpusEntry]:
    cdir = corpus_dir(regression_root, target)
    out: list[CorpusEntry] = []
    if not cdir.is_dir():
        return out
    for meta_path in sorted(cdir.glob("*/meta.json")):
        meta = json.loads(meta_path.read_text())
        patch = meta.get("expect_on_patch", {})
        out.append(CorpusEntry(
            target=meta["target"], id=meta["id"], input_path=meta_path.parent / "input.bin",
            signature=meta["signature"], error_type=meta.get("error_type", ""),
            delivery=meta["delivery"], args=meta["args"],
            expect_patch_stdout=patch.get("expect_stdout"),
            expect_patch_exit=patch.get("expect_exit"),
        ))
    return out
