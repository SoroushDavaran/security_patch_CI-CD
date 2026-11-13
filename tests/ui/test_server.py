"""Tests for the redesigned UI server: path-escape rejection, project listing with per-patch state
(sorting/filtering source), report parsing, notes, and a real job running a target through the CLI.
The server only calls the CLI and reads JSON; it never imports from src/pvt."""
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
    (tmp_path / "a").mkdir()
    assert server.safe_under(tmp_path, "a") == (tmp_path / "a").resolve()
    for bad in ("../etc/passwd", "/etc/passwd", "a/../../x"):
        with pytest.raises(ValueError):
            server.safe_under(tmp_path, bad)


def test_server_source_does_not_import_pvt():
    # The server process must not import the graded tool (it only shells out to the CLI). A `from
    # pvt.config` string inside the subprocess code the server runs separately is fine; we check for
    # an actual top-level import statement.
    for line in (REPO / "ui" / "server.py").read_text().splitlines():
        s = line.strip()
        assert not (s.startswith("import pvt") or s.startswith("from pvt")), line


def test_list_projects_sorted_with_summary():
    projects = server.list_projects()
    names = [p["name"] for p in projects]
    assert "jq" in names and "recsum" in names
    assert [p["dir"] for p in projects] == sorted(p["dir"] for p in projects)
    jq = next(p for p in projects if p["name"] == "jq")
    labels = [v["label"] for v in jq["patches"]]
    assert {"base", "correct", "incomplete", "regression"} <= set(labels)
    assert jq["description"] and "n_patches" in jq["summary"] and "n_failing" in jq["summary"]


def test_record_run_populates_last_and_feeds_filtering(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DATA", tmp_path)
    monkeypatch.setattr(server, "STATE_FILE", tmp_path / "state.json")
    rd = tmp_path / "runs" / "job1" / "out"
    rd.mkdir(parents=True)
    (rd / "report.json").write_text(json.dumps({"exit_code": 10, "exit_label": "VULN", "findings": [{}, {}]}))
    server.record_run("targets/recsum", "incomplete", "runs/job1/out")
    st = server.load_state()
    last = st["patches"]["targets/recsum::incomplete"]
    assert last["exit"] == 10 and last["findings"] == 2 and last["result_dir"] == "runs/job1/out"


def test_report_parsing_rejects_escape(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DATA", tmp_path)
    rd = tmp_path / "runs" / "j" / "out"; rd.mkdir(parents=True)
    (rd / "report.json").write_text(json.dumps({"exit_code": 0}))
    assert json.loads((server.safe_under(server.DATA, "runs/j/out") / "report.json").read_text())["exit_code"] == 0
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
    monkeypatch.setattr(server, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(server, "DATA", tmp_path)
    monkeypatch.setattr(server, "STATE_FILE", tmp_path / "state.json")
    os.environ["PVT_PYTHON"] = sys.executable
    jid = server._new_job()
    server.job_validate(jid, REPO / "targets" / "recsum", "targets/recsum", "correct", "correct", None)
    job = server._jobs[jid]
    assert job["status"] == "done", "\n".join(job["log"])
    assert job["exit_code"] == 0
    rp = tmp_path / "runs" / jid / "out" / "report.json"
    assert rp.is_file() and json.loads(rp.read_text())["exit_code"] == 0
    # the run was recorded into state for the card
    assert server.load_state()["patches"]["targets/recsum::correct"]["exit"] == 0
