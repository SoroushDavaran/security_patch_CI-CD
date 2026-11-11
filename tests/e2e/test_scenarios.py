"""End-to-end scenario tests through the real CLI (R25, R26, R16, R21).

Builds the recsum target repo (fast C program) and runs `pvt validate` for each version, checking the
exit codes, that the base vulnerability is observed, corpus pickup on a second run, that renamed
patch files give identical results (name-independence), a build-breaking patch -> exit 30, and that a
produced reproducer bundle replays. One jq scenario is included as a real-CVE smoke test.

Skipped if clang/gcc are unavailable.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"
PY = sys.executable

pytestmark = pytest.mark.skipif(
    shutil.which("clang") is None or shutil.which("gcc") is None,
    reason="clang/gcc required")


def _env():
    e = dict(os.environ)
    e["PYTHONPATH"] = str(SRC)
    return e


def _build_repo(target: str, workroot: Path) -> Path:
    subprocess.run(["bash", str(REPO / "scripts/build_target_repo.sh"),
                    str(REPO / "targets" / target), str(workroot)],
                   cwd=str(REPO), env=_env(), check=True, capture_output=True, text=True)
    return workroot / target


def _validate(target_yaml, repo, out, regression, *, patched=None, patch=None):
    args = [PY, "-m", "pvt", "validate", "--target", str(target_yaml), "--repo", str(repo),
            "--base", "base", "--out", str(out), "--regression", str(regression)]
    if patched:
        args += ["--patched", patched]
    if patch:
        args += ["--patch", str(patch)]
    cp = subprocess.run(args, cwd=str(REPO), env=_env(), capture_output=True, text=True, timeout=600)
    return cp


@pytest.fixture(scope="module")
def recsum_repo(tmp_path_factory):
    return _build_repo("recsum", tmp_path_factory.mktemp("work"))


RECSUM_YAML = REPO / "targets/recsum/target.yaml"


@pytest.mark.parametrize("version,expected", [("correct", 0), ("incomplete", 10), ("regression", 20)])
def test_recsum_scenarios(recsum_repo, tmp_path, version, expected):
    out = tmp_path / version
    reg = tmp_path / ("reg_" + version)
    cp = _validate(RECSUM_YAML, recsum_repo, out, reg, patched=version)
    assert cp.returncode == expected, cp.stdout + cp.stderr
    report = json.loads((out / "report.json").read_text())
    assert report["exit_code"] == expected
    # base vulnerability must have been observed (a confirmed base finding exists)
    assert report["findings"], "no base finding recorded"


def test_corpus_pickup_second_run(recsum_repo, tmp_path):
    reg = tmp_path / "reg"
    # First run against the correct patch grows the corpus from base findings.
    cp1 = _validate(RECSUM_YAML, recsum_repo, tmp_path / "run1", reg, patched="correct")
    assert cp1.returncode == 0
    corpus_entries = list((reg / "recsum").glob("*/input.bin"))
    assert corpus_entries, "corpus was not grown"
    # Second run loads the corpus inputs automatically (they appear as corpus:* test runs).
    cp2 = _validate(RECSUM_YAML, recsum_repo, tmp_path / "run2", reg, patched="correct")
    assert cp2.returncode == 0
    report = json.loads((tmp_path / "run2" / "report.json").read_text())
    assert any(tr["source"] == "corpus" for tr in report["test_runs"]), "corpus inputs not picked up"


def test_renamed_patch_is_name_independent(recsum_repo, tmp_path):
    # Same patch content under a random name must give the same verdict (R26).
    randname = tmp_path / "zz_9f3a7c.patch"
    shutil.copy(REPO / "targets/recsum/patches/incomplete.patch", randname)
    cp = _validate(RECSUM_YAML, recsum_repo, tmp_path / "ren", tmp_path / "reg", patch=randname)
    assert cp.returncode == 10, cp.stdout + cp.stderr


def test_build_breaking_patch_is_exit_30(recsum_repo, tmp_path):
    bad = tmp_path / "bad.patch"
    bad.write_text(
        "diff --git a/recsum.c b/recsum.c\n"
        "--- a/recsum.c\n+++ b/recsum.c\n"
        "@@ -1,1 +1,1 @@\n"
        "-/*\n+this is not valid C @@@ ;\n"
    )
    cp = _validate(RECSUM_YAML, recsum_repo, tmp_path / "bad", tmp_path / "reg", patch=bad)
    assert cp.returncode == 30, cp.stdout + cp.stderr


def test_replay_bundle(recsum_repo, tmp_path):
    out = tmp_path / "run"
    cp = _validate(RECSUM_YAML, recsum_repo, out, tmp_path / "reg", patched="correct")
    assert cp.returncode == 0
    bundles = sorted((out / "bundles").glob("*"))
    assert bundles, "no bundle produced"
    r = subprocess.run([PY, "-m", "pvt", "replay", str(bundles[0])],
                       cwd=str(REPO), env=_env(), capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "REPRODUCED" in r.stdout


@pytest.mark.slow
def test_jq_incomplete_real_cve(tmp_path_factory, tmp_path):
    repo = _build_repo("jq", tmp_path_factory.mktemp("jqwork"))
    cp = _validate(REPO / "targets/jq/target.yaml", repo, tmp_path / "out", tmp_path / "reg",
                   patched="incomplete")
    assert cp.returncode == 10, cp.stdout + cp.stderr
    report = json.loads((tmp_path / "out" / "report.json").read_text())
    sigs = [f["signature"] for f in report["findings"]]
    assert any("check_literal" in s for s in sigs)
