"""Tests for the UI server: path-escape rejection, project listing/sorting, report parsing, notes,
and a real job running a target through the CLI. The server only calls the CLI and reads JSON."""
import json
import os
import shutil
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ui"))
import server  # noqa: E402


def test_safe_under_accepts_inside_and_rejects_escape(tmp_path):
    root = tmp_path
    (root / "a").mkdir()
    assert server.safe_under(root, "a") == (root / "a").resolve()
    with pytest.raises(ValueError):
        server.safe_under(root, "../etc/passwd")
    with pytest.raises(ValueError):
        server.safe_under(root, "/etc/passwd")


def test_list_projects_sorted_and_named():
    projects = server.list_projects()
    names = [p["name"] for p in projects]
    assert "jq" in names and "recsum" in names
    dirs = [p["dir"] for p in projects]
    assert dirs == sorted(dirs)              # deterministic ordering
    jq = next(p for p in projects if p["name"] == "jq")
    assert "base" in jq["versions"] and jq["delivery"] in ("stdin", "file", "argv")


def test_report_parsing_via_safe_path(tmp_path, monkeypatch):
    # a report.json under DATA/runs is parsed; one outside DATA is rejected by safe_under
    monkeypatch.setattr(server, "DATA", tmp_path)
    rd = tmp_path / "runs" / "job1" / "out"
    rd.mkdir(parents=True)
    (rd / "report.json").write_text(json.dumps({"exit_code": 10, "findings": []}))
    p = server.safe_under(server.DATA, "runs/job1/out") / "report.json"
    assert json.loads(p.read_text())["exit_code"] == 10
    with pytest.raises(ValueError):
        server.safe_under(server.DATA, "../../../etc")


def test_notes_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "NOTES_FILE", tmp_path / "notes.json")
    server.save_note({"scope": "finding", "ref": "jq/incomplete", "text": "check 768 trigger"})
    notes = server.load_notes()
    assert len(notes) == 1 and notes[0]["text"] == "check 768 trigger"
    assert "ts" in notes[0] and "id" in notes[0]


@pytest.mark.slow
@pytest.mark.skipif(shutil.which("clang") is None or shutil.which("gcc") is None,
                    reason="clang/gcc required")
def test_job_runs_target_through_cli(tmp_path, monkeypatch):
    # Run a real validation of recsum (fast) via the job runner, through the actual CLI.
    monkeypatch.setattr(server, "RUNS", tmp_path / "runs")
    os.environ["PVT_PYTHON"] = sys.executable
    jid = server._new_job()
    server.job_validate(jid, REPO / "targets" / "recsum", "base", "correct", None)
    job = server._jobs[jid]
    assert job["status"] == "done", "\n".join(job["log"])
    assert job["exit_code"] == 0
    rp = tmp_path / "runs" / jid / "out" / "report.json"
    assert rp.is_file()
    assert json.loads(rp.read_text())["exit_code"] == 0
