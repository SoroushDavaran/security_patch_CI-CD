"""Unit tests for config.py — loading, validation, path safety."""
import textwrap

import pytest

from pvt.config import load_target, ConfigError

REPO = __import__("pathlib").Path(__file__).resolve().parents[2]


def test_load_jq_target():
    cfg = load_target(REPO / "targets/jq/target.yaml")
    assert cfg.name == "jq"
    assert "release" in cfg.build and "sanitized" in cfg.build
    assert cfg.security_tests()                 # at least one trigger
    # every non-security test cites an oracle source (R4)
    for tc in cfg.oracle_tests():
        assert tc.oracle_source
    # build commands are argv lists of strings (no shell)
    for cmds in cfg.build.values():
        for cmd in cmds:
            assert all(isinstance(a, str) for a in cmd)


def test_load_recsum_target_file_delivery():
    cfg = load_target(REPO / "targets/recsum/target.yaml")
    assert cfg.name == "recsum"
    sec = cfg.security_tests()
    assert all(t.delivery == "file" for t in sec)
    # file delivery requires an {INPUT} placeholder
    assert all(any("{INPUT}" in a for a in t.args) for t in sec)


def _write(tmp_path, body):
    (tmp_path / "src-base").mkdir()
    p = tmp_path / "target.yaml"
    p.write_text(textwrap.dedent(body))
    return p


def test_rejects_missing_security(tmp_path):
    p = _write(tmp_path, """
        name: t
        build: {release: [[make]], sanitized: [[make]]}
        binary: t
        tests:
          functional:
            - {id: f1, delivery: stdin, args: [], input_inline: "x", expect_exit: 0, oracle_source: doc}
    """)
    with pytest.raises(ConfigError, match="security"):
        load_target(p)


def test_rejects_input_file_escape(tmp_path):
    p = _write(tmp_path, """
        name: t
        build: {release: [[make]], sanitized: [[make]]}
        binary: t
        tests:
          security:
            - {id: s1, delivery: file, args: ["{INPUT}"], input_file: "../../etc/passwd"}
    """)
    with pytest.raises(ConfigError, match="escape"):
        load_target(p)


def test_rejects_non_argv_build(tmp_path):
    p = _write(tmp_path, """
        name: t
        build: {release: "make all", sanitized: [[make]]}
        binary: t
        tests:
          security:
            - {id: s1, delivery: stdin, args: [], input_inline: "x"}
    """)
    with pytest.raises(ConfigError):
        load_target(p)
