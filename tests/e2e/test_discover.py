"""End-to-end (slow): `pvt discover` on jq finds a classifier-confirmed input, and that same input
through `pvt validate --with-discovered` reproduces the known finding (Part 2 done-criterion)."""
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
    shutil.which("clang") is None or shutil.which("gcc") is None, reason="clang/gcc required")


def _env():
    e = dict(os.environ)
    e["PYTHONPATH"] = str(SRC)
    return e


def _build_repo(target, workroot):
    subprocess.run(["bash", str(REPO / "scripts/build_target_repo.sh"),
                    str(REPO / "targets" / target), str(workroot)],
                   cwd=str(REPO), env=_env(), check=True, capture_output=True, text=True)
    return workroot / target


@pytest.mark.slow
def test_jq_discover_then_validate(tmp_path):
    repo = _build_repo("jq", tmp_path / "work")
    disc_out = tmp_path / "disc"
    cp = subprocess.run(
        [PY, "-m", "pvt", "discover", "--target", str(REPO / "targets/jq/target.yaml"),
         "--repo", str(repo), "--base", "base", "--patched", "incomplete",
         "--out", str(disc_out), "--budget", "150", "--seed", "0"],
        cwd=str(REPO), env=_env(), capture_output=True, text=True, timeout=600)
    assert cp.returncode == 0, cp.stdout + cp.stderr
    disc = json.loads((disc_out / "discovered.json").read_text())
    assert disc["advisory"] is True
    assert "check_literal" in disc["hypothesis"]["changed_functions"]
    assert 256 in disc["hypothesis"]["constants"]
    confirmed = disc["candidates"]
    assert confirmed, "discover found no confirmed candidate"
    assert any("check_literal" in c["signature"] and c["through_changed_func"] for c in confirmed)
    assert (disc_out / "candidates" / "cand00.bin").is_file()

    # Feed the discovered candidates back into the real verdict pipeline.
    val_out = tmp_path / "val"
    cp2 = subprocess.run(
        [PY, "-m", "pvt", "validate", "--target", str(REPO / "targets/jq/target.yaml"),
         "--repo", str(repo), "--base", "base", "--patched", "incomplete",
         "--out", str(val_out), "--regression", str(tmp_path / "reg"),
         "--with-discovered", str(disc_out)],
        cwd=str(REPO), env=_env(), capture_output=True, text=True, timeout=600)
    assert cp2.returncode == 10, cp2.stdout + cp2.stderr
    rep = json.loads((val_out / "report.json").read_text())
    disc_runs = [t for t in rep["test_runs"] if t["source"] == "discovered"]
    assert disc_runs, "discovered inputs not run by validate"
    assert any(t["base"]["classification"]["signature"] and
               "check_literal" in t["base"]["classification"]["signature"] for t in disc_runs)
