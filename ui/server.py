"""Local debugging web UI for pvt — a viewer/workbench, not part of the graded tool.

It ONLY calls the existing CLI (`validate`, `replay`, `discover`) and reads their JSON, plus reads
`targets/` to list projects. It never imports from `src/pvt`, never changes a verdict, never runs a
target binary directly, and never uses a shell. It binds to 127.0.0.1 only and refuses any path that
escapes the repo or `ui/data/`.

Start:  python3 ui/server.py [--port 8765]   (or `make ui`)
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

import yaml

UI_DIR = Path(__file__).resolve().parent
REPO = UI_DIR.parent
DATA = UI_DIR / "data"
STATIC = UI_DIR / "static"
RUNS = DATA / "runs"
CAND = DATA / "candidates"
NOTES_FILE = DATA / "notes.json"

for d in (DATA, RUNS, CAND):
    d.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------- safety
def safe_under(root: Path, candidate: str | Path) -> Path:
    """Resolve *candidate* and ensure it stays within *root*; raise ValueError otherwise."""
    root = root.resolve()
    p = (root / candidate).resolve() if not Path(candidate).is_absolute() else Path(candidate).resolve()
    try:
        p.relative_to(root)
    except ValueError:
        raise ValueError(f"path escapes {root}: {candidate}")
    return p


def _cli_env() -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO / "src")
    return env


# ---------------------------------------------------------------- projects
def list_projects() -> list[dict]:
    """Discover targets by reading targets/*/target.yaml — names are never hardcoded in the server."""
    out = []
    troot = REPO / "targets"
    if not troot.is_dir():
        return out
    for tdir in sorted(troot.iterdir()):
        cfg = tdir / "target.yaml"
        if not cfg.is_file():
            continue
        try:
            y = yaml.safe_load(cfg.read_text())
        except Exception:
            continue
        name = y.get("name", tdir.name)
        versions = list((y.get("versions") or {}).keys())
        patches = {v: spec.get("patch") for v, spec in (y.get("versions") or {}).items() if spec}
        sec = (y.get("tests", {}) or {}).get("security", []) or []
        delivery = sec[0].get("delivery", "stdin") if sec else "stdin"
        args = sec[0].get("args", []) if sec else []
        out.append({
            "name": name, "dir": str(tdir.relative_to(REPO)),
            "versions": versions or ["base"], "patches": patches,
            "delivery": delivery, "args": args,
        })
    return out


def _first_security_io(target_dir: Path) -> tuple[str, list]:
    y = yaml.safe_load((target_dir / "target.yaml").read_text())
    sec = (y.get("tests", {}) or {}).get("security", []) or []
    if sec:
        return sec[0].get("delivery", "stdin"), sec[0].get("args", [])
    return "stdin", []


# ---------------------------------------------------------------- jobs
_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()


def _new_job() -> str:
    jid = uuid.uuid4().hex[:12]
    with _jobs_lock:
        _jobs[jid] = {"status": "running", "log": [], "exit_code": None, "result_dir": None}
    return jid


def _log(jid: str, line: str) -> None:
    with _jobs_lock:
        _jobs[jid]["log"].append(line)


def _run_cli(jid: str, argv: list[str]) -> int:
    """Run a CLI command (argv list, no shell), streaming its output into the job log."""
    _log(jid, "$ python -m " + " ".join(argv))
    proc = subprocess.Popen(
        [os.environ.get("PVT_PYTHON", "python3"), "-m", *argv],
        cwd=str(REPO), env=_cli_env(),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    for line in proc.stdout:
        _log(jid, line.rstrip("\n"))
    proc.wait()
    with _jobs_lock:
        _jobs[jid]["exit_code"] = proc.returncode
    return proc.returncode


def _build_repo(jid: str, target_dir: Path, workroot: Path) -> Path | None:
    name = yaml.safe_load((target_dir / "target.yaml").read_text())["name"]
    _log(jid, f"$ build_target_repo {target_dir.name}")
    cp = subprocess.run(["bash", str(REPO / "scripts/build_target_repo.sh"),
                         str(target_dir), str(workroot)],
                        cwd=str(REPO), env=_cli_env(), capture_output=True, text=True)
    _log(jid, cp.stdout + cp.stderr)
    if cp.returncode != 0:
        return None
    return workroot / name


def job_validate(jid: str, target_dir: Path, base: str, patched: str | None,
                 patch: str | None, with_discovered: str | None = None):
    try:
        rid = jid
        result_dir = RUNS / rid
        workroot = result_dir / "repo"
        repo = _build_repo(jid, target_dir, workroot)
        if repo is None:
            _finish(jid, "error"); return
        argv = ["pvt", "validate", "--target", str(target_dir / "target.yaml"),
                "--repo", str(repo), "--base", base, "--out", str(result_dir / "out"),
                "--regression", str(result_dir / "reg")]
        if patch:
            argv += ["--patch", str(safe_under(REPO, patch))]
        else:
            argv += ["--patched", patched or "base"]
        if with_discovered:
            argv += ["--with-discovered", str(safe_under(DATA, with_discovered))]
        _run_cli(jid, argv)
        with _jobs_lock:
            _jobs[jid]["result_dir"] = f"runs/{jid}/out"
        _finish(jid, "done" if (result_dir / "out" / "report.json").is_file() else "error")
    except Exception as e:  # noqa: BLE001
        _log(jid, f"job error: {e}")
        _finish(jid, "error")


def job_discover(jid: str, target_dir: Path, base: str, patched: str | None, patch: str | None,
                 budget: int, seed: int):
    try:
        result_dir = RUNS / jid
        repo = _build_repo(jid, target_dir, result_dir / "repo")
        if repo is None:
            _finish(jid, "error"); return
        argv = ["pvt", "discover", "--target", str(target_dir / "target.yaml"),
                "--repo", str(repo), "--base", base, "--out", str(result_dir / "disc"),
                "--budget", str(budget), "--seed", str(seed)]
        argv += (["--patch", str(safe_under(REPO, patch))] if patch else ["--patched", patched or "base"])
        _run_cli(jid, argv)
        with _jobs_lock:
            _jobs[jid]["result_dir"] = f"runs/{jid}/disc"
        _finish(jid, "done" if (result_dir / "disc" / "discovered.json").is_file() else "error")
    except Exception as e:  # noqa: BLE001
        _log(jid, f"job error: {e}")
        _finish(jid, "error")


def _finish(jid: str, status: str):
    with _jobs_lock:
        _jobs[jid]["status"] = status


# ---------------------------------------------------------------- notes
def load_notes() -> list:
    if NOTES_FILE.is_file():
        try:
            return json.loads(NOTES_FILE.read_text())
        except Exception:
            return []
    return []


def save_note(note: dict) -> list:
    notes = load_notes()
    note["ts"] = time.time()
    note["id"] = uuid.uuid4().hex[:8]
    notes.append(note)
    NOTES_FILE.write_text(json.dumps(notes, indent=2))
    return notes


# ---------------------------------------------------------------- http
class Handler(BaseHTTPRequestHandler):
    server_version = "pvt-ui/1.0"

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj).encode(), "application/json")

    def _text(self, s: str, code: int = 200, ctype="text/plain; charset=utf-8"):
        self._send(code, s.encode(), ctype)

    def log_message(self, *a):  # quiet
        pass

    # -- GET --
    def do_GET(self):
        u = urlparse(self.path)
        path, q = u.path, parse_qs(u.query)
        try:
            if path == "/":
                self._text((STATIC / "index.html").read_text(), ctype="text/html; charset=utf-8")
            elif path.startswith("/static/"):
                f = safe_under(STATIC, path[len("/static/"):])
                ctype = ("text/css" if f.suffix == ".css" else
                         "application/javascript" if f.suffix == ".js" else "text/plain")
                self._text(f.read_text(), ctype=ctype + "; charset=utf-8")
            elif path == "/api/projects":
                self._json({"projects": list_projects()})
            elif path == "/api/notes":
                self._json({"notes": load_notes()})
            elif path == "/api/jobs":
                jid = q.get("id", [""])[0]
                with _jobs_lock:
                    job = _jobs.get(jid)
                    self._json(job or {"status": "unknown", "log": []})
            elif path == "/api/report":
                # report dir is under ui/data/runs or the repo's examples/reports
                d = q.get("dir", [""])[0]
                root = REPO if d.startswith("examples/") else DATA
                rp = safe_under(root, d) / "report.json"
                self._json(json.loads(rp.read_text()))
            elif path == "/api/discovered":
                d = q.get("dir", [""])[0]
                dp = safe_under(DATA, d) / "discovered.json"
                self._json(json.loads(dp.read_text()))
            elif path == "/api/diff":
                tdir = safe_under(REPO, q.get("target_dir", [""])[0])
                version = q.get("version", [""])[0]
                y = yaml.safe_load((tdir / "target.yaml").read_text())
                patch = (y.get("versions", {}).get(version) or {}).get("patch")
                self._text((tdir / patch).read_text() if patch else "(base — no patch)")
            else:
                self._json({"error": "not found"}, 404)
        except ValueError as e:
            self._json({"error": str(e)}, 400)
        except FileNotFoundError:
            self._json({"error": "not found"}, 404)
        except Exception as e:  # noqa: BLE001
            self._json({"error": str(e)}, 500)

    # -- POST --
    def do_POST(self):
        u = urlparse(self.path)
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw or b"{}")
        except Exception:
            self._json({"error": "bad json"}, 400); return
        try:
            if u.path == "/api/run":
                tdir = safe_under(REPO, body["target_dir"])
                jid = _new_job()
                action = body.get("action", "validate")
                if action == "discover":
                    t = threading.Thread(target=job_discover, args=(
                        jid, tdir, body.get("base", "base"), body.get("patched"),
                        body.get("patch"), int(body.get("budget", 150)), int(body.get("seed", 0))))
                else:
                    t = threading.Thread(target=job_validate, args=(
                        jid, tdir, body.get("base", "base"), body.get("patched"),
                        body.get("patch"), body.get("with_discovered")))
                t.daemon = True
                t.start()
                self._json({"job_id": jid})
            elif u.path == "/api/explore":
                self._explore(body)
            elif u.path == "/api/notes":
                self._json({"notes": save_note({
                    "scope": body.get("scope", "general"), "ref": body.get("ref", ""),
                    "text": body.get("text", "")})})
            else:
                self._json({"error": "not found"}, 404)
        except ValueError as e:
            self._json({"error": str(e)}, 400)
        except KeyError as e:
            self._json({"error": f"missing field {e}"}, 400)
        except Exception as e:  # noqa: BLE001
            self._json({"error": str(e)}, 500)

    def _explore(self, body):
        """Run a pasted/uploaded input through the real pipeline via validate --with-discovered.
        Writes only under ui/data/candidates/. Labeled in the UI as not affecting verdicts."""
        tdir = safe_under(REPO, body["target_dir"])
        delivery, args = _first_security_io(tdir)
        data = base64.b64decode(body["input_b64"]) if body.get("input_b64") else \
            body.get("input_text", "").encode()
        cid = uuid.uuid4().hex[:8]
        cdir = CAND / cid
        (cdir / "candidates").mkdir(parents=True, exist_ok=True)
        (cdir / "candidates" / "cand00.bin").write_bytes(data)
        (cdir / "discovered.json").write_text(json.dumps(
            {"delivery": delivery, "args": args, "candidates": [], "advisory": True}))
        jid = _new_job()
        t = threading.Thread(target=job_validate, args=(
            jid, tdir, body.get("base", "base"), body.get("patched"), body.get("patch"),
            str(cdir.relative_to(DATA))))
        t.daemon = True
        t.start()
        self._json({"job_id": jid, "candidate_dir": str(cdir.relative_to(DATA))})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"pvt UI on http://127.0.0.1:{args.port}  (Ctrl-C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
