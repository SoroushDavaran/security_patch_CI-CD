"""Exercise validate and its report with synthetic process results."""
import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from pvt import cli
from pvt.classify import MECH_NONE, Classification, Signature
from pvt.config import RunLimits
from pvt.repro import ReplaySet
from pvt.run import RunResult


class ValidationReportTests(TestCase):
    base_sig = Signature("example-error", "base_function", "example.c")
    patched_sig = Signature("example-error", "patched_function", "example.c")

    def validate(self, *, patched_signature=None, patched_timeout=False, bad_oracle=False,
                 corpus=None):
        def outcome(binary, spec, profile, limits):
            patched = binary.name.startswith("patched")
            timed_out = spec.id == "security" and patched and patched_timeout
            sig = None
            if spec.id == "security" and profile == "sanitized":
                sig = patched_signature if patched else self.base_sig
            code = int(spec.id == "valid" and bad_oracle)
            run = RunResult(profile, [str(binary)], None if timed_out else code,
                            None, None, timed_out, False, b"sample output\n", b"", "", "", 0, {})
            result = Classification(sig.error_type if sig else None, "asan" if sig else MECH_NONE,
                                    sig, sig is not None)
            return run, result

        def build_version(label, commit, patch_sha, config):
            binaries = {}
            for build in ("release", "sanitized"):
                binaries[build] = SimpleNamespace(
                    path=Path(f"{label}-{build}"), worktree=None, sha256="mock",
                    compiler="mock", compiler_version="mock", cflags=[], ldflags=[])
            return SimpleNamespace(commit=commit, patch_sha256=patch_sha, binaries=binaries)

        def replay(binary, *args, **kwargs):
            sig = patched_signature if binary.name.startswith("patched") else self.base_sig
            return ReplaySet([], False, sig.key())

        builder = Mock()
        builder.resolve_commit.side_effect = lambda *, rev: (rev, None)
        builder.build_version.side_effect = build_version
        security = SimpleNamespace(id="security", args=[], delivery="stdin", input_bytes=b"x")
        valid = SimpleNamespace(id="valid", kind="functional", args=[], delivery="stdin",
                                input_bytes=b"x", expect_exit=0, expect_stdout=None,
                                expect_stdout_regex=None)
        config = SimpleNamespace(name="mock", security_tests=lambda: [security],
                                 oracle_tests=lambda: [valid],
                                 limits=RunLimits(timeout_sec=1, cpu_sec=1, fsize_mb=1, rss_mb=1))
        hardening = SimpleNamespace(error=None, as_dict=lambda: {})

        with TemporaryDirectory() as directory:
            out_dir = Path(directory) / "out"
            args = SimpleNamespace(out=out_dir, regression=directory, target="mock.yaml",
                                   repo=directory, base="base", patched="patched", patch=None)
            with patch.multiple(
                cli, Builder=Mock(return_value=builder), load_target=Mock(return_value=config),
                _diff_text=Mock(return_value=""), _run=Mock(side_effect=outcome),
                load_corpus=Mock(return_value=[corpus] if corpus else []),
                run_replays=Mock(side_effect=replay),
                minimize=Mock(return_value=SimpleNamespace(minimized=b"x")),
                write_bundle=Mock(), add_to_corpus=Mock(),
                hardening_analyze=Mock(return_value=hardening),
                hardening_compare=Mock(return_value=[]),
            ), contextlib.redirect_stdout(io.StringIO()):
                code = cli.cmd_validate(args)
            return code, json.loads((out_dir / "report.json").read_text(encoding="utf-8"))

    def test_timeout_has_evidence_and_does_not_claim_a_fix(self):
        code, report = self.validate(patched_timeout=True)
        self.assertEqual(code, 40)
        self.assertEqual(report["findings"][0]["status"], "INCONCLUSIVE")
        run = report["test_runs"][0]["patched"]["profiles"]["sanitized"]
        self.assertTrue(run["timed_out"])
        self.assertEqual(run["stdout"], "sample output\n")
        self.assertEqual(run["stderr"], "")

    def test_mandatory_oracle_failure_blocks_pass_and_reports_both_builds(self):
        code, report = self.validate(bad_oracle=True)
        self.assertEqual(code, 40)
        self.assertFalse(report["flags"]["functional_regression"])
        profiles = report["functional"][0]["profiles"]
        self.assertEqual(set(profiles), {"release", "sanitized"})
        for profile in profiles.values():
            self.assertEqual(profile["runs"]["base"][0]["exit_code"], 1)
            self.assertEqual(profile["runs"]["patched"][0]["exit_code"], 1)

    def test_new_issue_details_survive_report_aggregation(self):
        code, report = self.validate(patched_signature=self.patched_sig)
        self.assertEqual(code, 10)
        finding = next(f for f in report["findings"] if f["status"] == "NEW_ISSUE")
        self.assertEqual(finding["version"], "patched")
        self.assertEqual(finding["signature"], self.patched_sig.key())
        self.assertIn("relation", finding)

    def test_corpus_expectations_are_enforced(self):
        corpus = SimpleNamespace(id="old", args=[], delivery="stdin", input_bytes=b"x",
                                 signature=self.base_sig.key(), expect_patch_stdout="expected",
                                 expect_patch_exit=0)
        code, report = self.validate(corpus=corpus)
        self.assertEqual(code, 40)
        self.assertTrue(any("expected base signature" in reason for reason in report["reasons"]))
        self.assertTrue(any("patched release expectation" in reason for reason in report["reasons"]))
