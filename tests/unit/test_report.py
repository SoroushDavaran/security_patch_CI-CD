"""R20: the JSON report must contain all documented top-level keys, and Markdown must render."""
from pvt import report as report_mod


def _minimal_report():
    return {
        "tool_version": report_mod.TOOL_VERSION,
        "target": "demo",
        "inputs": {"repo": "/r", "base_rev": "base", "patched_rev": "p",
                   "base_commit": "a" * 40, "patched_commit": "b" * 40, "patch_sha256": None},
        "environment": {"tool": "pvt"},
        "builds": {"base": {}, "patched": {}},
        "test_runs": [],
        "findings": [{"status": "INCOMPLETE_FIX", "signature": "t@f@x.c", "error_type": "heap-buffer-overflow",
                      "mechanism": "asan", "input_id": "s1", "relation": {"relation": "linked", "evidence": []},
                      "original_len": 100, "minimized_len": 10, "bundle": "/b",
                      "replays": {"flaky": False, "replays": [1, 2, 3]}}],
        "functional": [{"id": "f1", "kind": "functional", "base_pass": True, "patched_pass": True,
                        "is_regression": False}],
        "hardening": {"base": {"properties": {"pie": {"value": "yes", "evidence": "x"}}},
                      "patched": {"properties": {}}, "warnings": []},
        "flags": {"build_config_error": False, "security_failure": True,
                  "functional_regression": False, "inconclusive": False},
        "exit_code": 10, "exit_label": "VULN_REMAINS_OR_NEW_ISSUE", "reasons": ["x"],
    }


def test_required_top_keys_present():
    rep = _minimal_report()
    for k in report_mod.REQUIRED_TOP_KEYS:
        assert k in rep, f"missing report key {k}"


def test_markdown_renders_verdict_and_caveats():
    md = report_mod.render_markdown(_minimal_report())
    assert "Verdict: exit 10" in md
    assert "INCOMPLETE_FIX" in md
    # R19 caveats must always be present
    assert "ASLR" in md
    assert "every function" in md


def test_json_roundtrips():
    import json
    rep = _minimal_report()
    s = report_mod.dump_json(rep)
    assert json.loads(s)["exit_code"] == 10


def test_markdown_handles_build_failure_before_commit_resolution():
    rep = _minimal_report()
    rep["exit_code"] = 30
    rep["inputs"].update(base_commit=None, patched_commit=None)
    assert "Verdict: exit 30" in report_mod.render_markdown(rep)
