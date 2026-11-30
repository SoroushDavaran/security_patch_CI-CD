"""Local web UI for pvt — a calm, card-based viewer/workbench. Developer aid, not part of the tool.

Backend contract (unchanged): it ONLY calls the existing CLI (`validate`, `discover`, `replay`) and
reads their JSON, plus reads `targets/` to list projects. It never imports from `src/pvt`, never
changes a verdict, never runs a target binary directly, uses no shell, binds 127.0.0.1 only, and
refuses any path escaping the repo or `ui/data/`. Per-patch run results are cached in
`ui/data/state.json` so cards can show the last status without re-running.

Start:  make ui    (or  python3 ui/server.py --port 8765)
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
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
PATCHES = DATA / "patches"
PROJECTS_DIR = DATA / "projects"
NOTES_FILE = DATA / "notes.json"
STATE_FILE = DATA / "state.json"

for d in (DATA, RUNS, CAND, PATCHES, PROJECTS_DIR):
    d.mkdir(parents=True, exist_ok=True)

_state_lock = threading.Lock()


# ------------------------------------------------------------------ safety
def safe_under(root: Path, candidate: str | Path) -> Path:
    root = root.resolve()
    c = Path(candidate)
    p = (root / c).resolve() if not c.is_absolute() else c.resolve()
    try:
        p.relative_to(root)
    except ValueError:
        raise ValueError(f"path escapes {root}: {candidate}")
    return p


def _cli_env() -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO / "src")
    return env


# ------------------------------------------------------------------ state
def load_state() -> dict:
    with _state_lock:
        if STATE_FILE.is_file():
            try:
                return json.loads(STATE_FILE.read_text())
            except Exception:
                pass
        return {"patches": {}, "added": {}}


def _save_state(st: dict) -> None:
    with _state_lock:
        STATE_FILE.write_text(json.dumps(st, indent=2))


def _patch_key(target_dir: str, label: str) -> str:
    return f"{target_dir}::{label}"


def record_run(target_dir: str, label: str, result_dir: str) -> None:
    rp = DATA / result_dir / "report.json"
    exit_code = findings = None
    lbl = ""
    if rp.is_file():
        try:
            r = json.loads(rp.read_text())
            exit_code = r.get("exit_code")
            lbl = r.get("exit_label", "")
            findings = len(r.get("findings", []))
        except Exception:
            pass
    st = load_state()
    st["patches"][_patch_key(target_dir, label)] = {
        "exit": exit_code, "label": lbl, "findings": findings,
        "ts": time.time(), "result_dir": result_dir}
    _save_state(st)


# ------------------------------------------------------------------ projects
def _description(tdir: Path) -> str:
    """A one-line description read from the target's own docs (never hardcoded here)."""
    for fname in ("README.md", "VERSIONS.md", "ORACLE.md"):
        f = tdir / fname
        if f.is_file():
            for line in f.read_text(errors="replace").splitlines():
                s = line.strip()
                if s and not s.startswith("#") and not s.startswith("|"):
                    s = re.sub(r"[`*]", "", s)
                    return re.sub(r"\s+", " ", s)[:120]
    return "C/C++ target."


def _builtin_versions(y: dict) -> list[dict]:
    out = []
    for v, spec in (y.get("versions") or {}).items():
        out.append({"label": v, "kind": "builtin", "patch_path": None,
                    "patch_file": (spec or {}).get("patch")})
    return out


def list_projects() -> list[dict]:
    st = load_state()
    out = []
    troot = REPO / "targets"
    extra_roots = [troot]
    if PROJECTS_DIR.is_dir():
        extra_roots.append(PROJECTS_DIR)
    for root in extra_roots:
        if not root.is_dir():
            continue
        for tdir in sorted(root.iterdir()):
            cfg = tdir / "target.yaml"
            if not cfg.is_file():
                continue
            try:
                y = yaml.safe_load(cfg.read_text())
            except Exception:
                continue
            try:
                rel = str(tdir.resolve().relative_to(REPO))
            except ValueError:
                rel = str(tdir.resolve())
            name = y.get("name", tdir.name)
            sec = (y.get("tests", {}) or {}).get("security", []) or []
            patches = _builtin_versions(y)
            for ap in st.get("added", {}).get(rel, []):
                patches.append({"label": ap["name"], "kind": "added",
                                "patch_path": ap["patch_path"], "patch_file": None})
            n_fail = 0
            for p in patches:
                last = st.get("patches", {}).get(_patch_key(rel, p["label"]))
                if last is None:
                    sample = REPO / "examples" / "reports" / f"{name}_{p['label']}" / "report.json"
                    if sample.is_file():
                        try:
                            report = json.loads(sample.read_text())
                            last = {"exit": report.get("exit_code"),
                                    "findings": len(report.get("findings", [])),
                                    "result_dir": f"examples/reports/{name}_{p['label']}",
                                    "sample": True}
                        except (OSError, ValueError):
                            pass
                p["last"] = last
                if last and last.get("exit") not in (None, 0):
                    n_fail += 1
            out.append({
                "name": name, "dir": rel, "description": _description(tdir),
                "external": root == PROJECTS_DIR,
                "delivery": sec[0].get("delivery", "stdin") if sec else "stdin",
                "args": sec[0].get("args", []) if sec else [],
                "patches": patches,
                "summary": {"n_patches": len(patches), "n_failing": n_fail},
            })
    return out


def list_reports() -> list[dict]:
    """Reports available to the presentation UI, including checked-in examples."""
    reports = []
    for root, prefix in ((REPO / "examples" / "reports", "examples/reports"),
                         (RUNS, "runs")):
        if not root.is_dir():
            continue
        for report_path in root.glob("*/report.json") if prefix.startswith("examples") else root.glob("*/out/report.json"):
            try:
                report = json.loads(report_path.read_text())
                relative = report_path.parent.relative_to(root).as_posix()
                label = report_path.parent.name if prefix.startswith("examples") else report.get("inputs", {}).get("patched_rev") or report_path.parent.parent.name
                if label.startswith(report.get("target", "") + "_"):
                    label = label[len(report["target"]) + 1:]
                reports.append({"dir": f"{prefix}/{relative}",
                                "target": report.get("target", "unknown"),
                                "label": label,
                                "exit": report.get("exit_code"),
                                "findings": len(report.get("findings", [])),
                                "sample": prefix.startswith("examples")})
            except (OSError, ValueError):
                continue
    return sorted(reports, key=lambda item: (item["target"], item["label"], item["dir"]))


def _first_security_io(target_dir: Path) -> tuple[str, list]:
    y = yaml.safe_load((target_dir / "target.yaml").read_text())
    sec = (y.get("tests", {}) or {}).get("security", []) or []
    if sec:
        return sec[0].get("delivery", "stdin"), sec[0].get("args", [])
    return "stdin", []


# ------------------------------------------------------------------ jobs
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
    _log(jid, "$ pvt " + " ".join(argv[1:]))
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


def _scratch() -> Path:
    # Build on a disk-backed, SPACE-FREE path. The repo checkout lives under a directory containing a
    # space ('SUT Bin'); ASan stack frames then carry that spaced path and the signature parser mis-
    # splits them. Home is space-free, so build there and copy only the small artifacts into ui/data.
    base = Path(os.environ.get("PVT_UI_SCRATCH", Path.home() / ".pvt-ui"))
    base.mkdir(parents=True, exist_ok=True)
    return base


def _copy_run_artifacts(src_out: Path, dest_out: Path) -> None:
    """Copy report.json and each bundle's inputs/manifest (not the binary blob) into ui/data."""
    dest_out.mkdir(parents=True, exist_ok=True)
    rep = src_out / "report.json"
    if rep.is_file():
        (dest_out / "report.json").write_text(rep.read_text())
    bsrc = src_out / "bundles"
    if bsrc.is_dir():
        for bd in bsrc.iterdir():
            dd = dest_out / "bundles" / bd.name
            dd.mkdir(parents=True, exist_ok=True)
            for fn in ("input.bin", "minimized.bin", "manifest.json"):
                f = bd / fn
                if f.is_file():
                    (dd / fn).write_bytes(f.read_bytes())


def _copy_disc_artifacts(src_disc: Path, dest_disc: Path) -> None:
    dest_disc.mkdir(parents=True, exist_ok=True)
    for fn in ("discovered.json", "hypothesis.md"):
        f = src_disc / fn
        if f.is_file():
            (dest_disc / fn).write_bytes(f.read_bytes())
    csrc = src_disc / "candidates"
    if csrc.is_dir():
        (dest_disc / "candidates").mkdir(parents=True, exist_ok=True)
        for f in csrc.glob("*.bin"):
            (dest_disc / "candidates" / f.name).write_bytes(f.read_bytes())


def _build_repo(jid: str, target_dir: Path, workroot: Path) -> Path | None:
    name = yaml.safe_load((target_dir / "target.yaml").read_text())["name"]
    _log(jid, f"$ build_target_repo {target_dir.name}")
    cp = subprocess.run(["bash", str(REPO / "scripts/build_target_repo.sh"),
                         str(target_dir), str(workroot)],
                        cwd=str(REPO), env=_cli_env(), capture_output=True, text=True)
    if cp.stdout:
        _log(jid, cp.stdout.strip())
    if cp.returncode != 0:
        _log(jid, cp.stderr.strip())
        return None
    return workroot / name


def _patched_args(patched: str | None, patch_path: str | None) -> list[str]:
    if patch_path:
        return ["--patch", str(safe_under(REPO, patch_path))] if not patch_path.startswith("data/") \
            else ["--patch", str(safe_under(DATA, patch_path[len("data/"):]))]
    return ["--patched", patched or "base"]


def job_validate(jid, target_dir: Path, rel: str, label: str, patched, patch_path, with_discovered=None):
    import shutil
    work = _scratch() / jid
    try:
        repo = _build_repo(jid, target_dir, work / "repo")
        if repo is None:
            _finish(jid, "error"); return
        argv = ["pvt", "validate", "--target", str(target_dir / "target.yaml"),
                "--repo", str(repo), "--base", "base", "--out", str(work / "out"),
                "--regression", str(work / "reg")]
        argv += _patched_args(patched, patch_path)
        if with_discovered:
            argv += ["--with-discovered", str(safe_under(DATA, with_discovered))]
        _run_cli(jid, argv)
        ok = (work / "out" / "report.json").is_file()
        if ok:
            _copy_run_artifacts(work / "out", RUNS / jid / "out")
            rd = f"runs/{jid}/out"
            with _jobs_lock:
                _jobs[jid]["result_dir"] = rd
            if label and not with_discovered:
                record_run(rel, label, rd)
        _finish(jid, "done" if ok else "error")
    except Exception as e:  # noqa: BLE001
        _log(jid, f"job error: {e}"); _finish(jid, "error")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def job_discover(jid, target_dir: Path, patched, patch_path, budget, seed):
    import shutil
    work = _scratch() / jid
    try:
        repo = _build_repo(jid, target_dir, work / "repo")
        if repo is None:
            _finish(jid, "error"); return
        argv = ["pvt", "discover", "--target", str(target_dir / "target.yaml"),
                "--repo", str(repo), "--base", "base", "--out", str(work / "disc"),
                "--budget", str(budget), "--seed", str(seed)]
        argv += _patched_args(patched, patch_path)
        _run_cli(jid, argv)
        ok = (work / "disc" / "discovered.json").is_file()
        if ok:
            _copy_disc_artifacts(work / "disc", RUNS / jid / "disc")
            with _jobs_lock:
                _jobs[jid]["result_dir"] = f"runs/{jid}/disc"
        _finish(jid, "done" if ok else "error")
    except Exception as e:  # noqa: BLE001
        _log(jid, f"job error: {e}"); _finish(jid, "error")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _finish(jid: str, status: str):
    with _jobs_lock:
        _jobs[jid]["status"] = status


# ------------------------------------------------------------------ notes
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


# ------------------------------------------------------------------ config check (for add-project)
def check_config(yaml_path: Path) -> tuple[bool, str]:
    """Validate a target.yaml with the tool's own config loader, run as a subprocess (the server does
    not import from src/pvt)."""
    code = ("import sys; sys.path.insert(0, 'src'); from pvt.config import load_target; "
            "load_target(sys.argv[1]); print('ok')")
    cp = subprocess.run([os.environ.get("PVT_PYTHON", "python3"), "-c", code, str(yaml_path)],
                        cwd=str(REPO), env=_cli_env(), capture_output=True, text=True)
    return cp.returncode == 0, (cp.stdout + cp.stderr).strip()


# ------------------------------------------------------------------ http
class Handler(BaseHTTPRequestHandler):
    server_version = "pvt-ui/2.0"

    def _send(self, code, body: bytes, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj).encode(), "application/json")

    def _text(self, s, code=200, ctype="text/plain; charset=utf-8"):
        self._send(code, s.encode(), ctype)

    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urlparse(self.path)
        path, q = u.path, parse_qs(u.query)
        try:
            if path == "/":
                self._text((STATIC / "index.html").read_text(encoding="utf-8"), ctype="text/html; charset=utf-8")
            elif path.startswith("/static/"):
                f = safe_under(STATIC, path[len("/static/"):])
                ct = {"css": "text/css", "js": "application/javascript",
                      "svg": "image/svg+xml"}.get(f.suffix[1:], "text/plain")
                self._text(f.read_text(encoding="utf-8"), ctype=ct + "; charset=utf-8")
            elif path == "/api/projects":
                self._json({"projects": list_projects()})
            elif path == "/api/runs":
                self._json({"runs": list_reports()})
            elif path == "/api/notes":
                self._json({"notes": load_notes()})
            elif path == "/api/jobs":
                with _jobs_lock:
                    self._json(_jobs.get(q.get("id", [""])[0], {"status": "unknown", "log": []}))
            elif path == "/api/report":
                d = q.get("dir", [""])[0]
                root = REPO if d.startswith("examples/") else DATA
                self._json(json.loads((safe_under(root, d) / "report.json").read_text()))
            elif path == "/api/discovered":
                self._json(json.loads((safe_under(DATA, q.get("dir", [""])[0]) / "discovered.json").read_text()))
            elif path == "/api/finding-input":
                # read a finding's original/minimized input from its reproducer bundle (text preview)
                d = safe_under(DATA, q.get("dir", [""])[0])
                target = q.get("target", [""])[0]
                input_id = q.get("input_id", [""])[0]
                which = "minimized.bin" if q.get("which", ["orig"])[0] == "min" else "input.bin"
                safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", input_id)
                bp = d / "bundles" / f"{target}_{safe_id}" / which
                raw = bp.read_bytes()
                self._json({"len": len(raw),
                            "text": raw.decode("utf-8", errors="replace")[:4000],
                            "hex": raw[:256].hex()})
            elif path == "/api/diff":
                tdir = safe_under(REPO, q.get("target_dir", [""])[0]) if not q.get("target_dir", [""])[0].startswith("data/") else safe_under(DATA, q.get("target_dir", [""])[0][5:])
                version = q.get("version", [""])[0]
                patch_path = q.get("patch_path", [""])[0]
                if patch_path:
                    pp = safe_under(DATA, patch_path[5:]) if patch_path.startswith("data/") else safe_under(REPO, patch_path)
                    self._text(pp.read_text())
                else:
                    y = yaml.safe_load((tdir / "target.yaml").read_text())
                    patch = (y.get("versions", {}).get(version) or {}).get("patch")
                    self._text((tdir / patch).read_text() if patch else "(base — the reference version, no patch)")
            else:
                self._json({"error": "not found"}, 404)
        except ValueError as e:
            self._json({"error": str(e)}, 400)
        except FileNotFoundError:
            self._json({"error": "not found"}, 404)
        except Exception as e:  # noqa: BLE001
            self._json({"error": str(e)}, 500)

    def do_POST(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length", 0))
        try:
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        except Exception:
            self._json({"error": "bad json"}, 400); return
        try:
            name = u.path.strip("/").replace("/", "_").replace("-", "_")
            if name.startswith("api_"):
                name = name[len("api_"):]
            getattr(self, "_post_" + name, self._post_unknown)(body)
        except ValueError as e:
            self._json({"error": str(e)}, 400)
        except KeyError as e:
            self._json({"error": f"missing field {e}"}, 400)
        except Exception as e:  # noqa: BLE001
            self._json({"error": str(e)}, 500)

    def _post_unknown(self, body):
        self._json({"error": "not found"}, 404)

    def _post_run(self, body):
        tdir = self._tdir(body["target_dir"])
        rel = body["target_dir"]
        jid = _new_job()
        action = body.get("action", "validate")
        if action == "discover":
            t = threading.Thread(target=job_discover, args=(
                jid, tdir, body.get("patched"), body.get("patch_path"),
                int(body.get("budget", 150)), int(body.get("seed", 0))))
        else:
            t = threading.Thread(target=job_validate, args=(
                jid, tdir, rel, body.get("label", ""), body.get("patched"),
                body.get("patch_path"), None))
        t.daemon = True; t.start()
        self._json({"job_id": jid})

    def _post_explore(self, body):
        tdir = self._tdir(body["target_dir"])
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
            jid, tdir, body["target_dir"], "", body.get("patched"), body.get("patch_path"),
            str(cdir.relative_to(DATA))))
        t.daemon = True; t.start()
        self._json({"job_id": jid})

    def _post_notes(self, body):
        self._json({"notes": save_note({"scope": body.get("scope", "general"),
                                        "ref": body.get("ref", ""), "text": body.get("text", "")})})

    def _post_add_patch(self, body):
        """Register a .diff file as a new patch card for a project."""
        rel = body["target_dir"]
        src = safe_under(REPO, body["patch_path"]) if not body["patch_path"].startswith("data/") \
            else safe_under(DATA, body["patch_path"][5:])
        if not src.is_file():
            self._json({"error": "patch file not found"}, 400); return
        dest = PATCHES / (uuid.uuid4().hex[:8] + ".diff")
        dest.write_text(src.read_text())
        st = load_state()
        st.setdefault("added", {}).setdefault(rel, []).append(
            {"name": body.get("name", dest.stem), "patch_path": "data/" + str(dest.relative_to(DATA))})
        _save_state(st)
        self._json({"ok": True})

    def _post_add_project(self, body):
        """Draft + validate a target.yaml for an external project. Saved under ui/data/projects/."""
        name = re.sub(r"[^A-Za-z0-9_-]", "_", body["name"])[:40]
        pdir = PROJECTS_DIR / name
        (pdir / "src-base").mkdir(parents=True, exist_ok=True)
        yp = pdir / "target.yaml"
        yp.write_text(body["yaml_text"])
        ok, msg = check_config(yp)
        if not ok:
            yp.unlink(missing_ok=True)
            self._json({"ok": False, "error": "config check failed: " + msg}, 400); return
        self._json({"ok": True, "note": "Draft saved. It still needs a working build and a "
                    "functional oracle — it is not zero-config."})

    def _post_save_candidate(self, body):
        """Copy a discovered candidate into ui/data/candidates/ (advisory artifact only)."""
        src = safe_under(DATA, body["dir"]) / "candidates" / (body["cand_id"] + ".bin")
        dest = CAND / (uuid.uuid4().hex[:8] + "_" + body["cand_id"] + ".bin")
        dest.write_bytes(src.read_bytes())
        self._json({"ok": True, "saved": str(dest.relative_to(DATA))})

    def _tdir(self, rel: str) -> Path:
        return safe_under(DATA, rel[5:]) if rel.startswith("data/") else safe_under(REPO, rel)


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
