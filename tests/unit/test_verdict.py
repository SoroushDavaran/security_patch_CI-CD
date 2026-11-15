"""Unit tests for verdict.py — status derivation and the 16 exit-code flag combinations."""
import itertools

from pvt.verdict import (
    Flags, exit_code_from_flags, compute_verdict, Finding, FunctionalResult, Status,
    EXIT_PASS, EXIT_SECURITY, EXIT_FUNC_REGRESSION, EXIT_BUILD_CONFIG, EXIT_INCONCLUSIVE,
)


def test_all_16_flag_combinations_priority():
    # priority: 30 > 10 > 20 > 40 > 0
    for b, s, r, i in itertools.product([False, True], repeat=4):
        code = exit_code_from_flags(Flags(b, s, r, i))
        if b:
            assert code == EXIT_BUILD_CONFIG
        elif s:
            assert code == EXIT_SECURITY
        elif r:
            assert code == EXIT_FUNC_REGRESSION
        elif i:
            assert code == EXIT_INCONCLUSIVE
        else:
            assert code == EXIT_PASS


def _bf(sig="t@f@x.c", cid="s1"):
    return Finding(sig, "heap-buffer-overflow", "asan", cid, confirmed=True)


def test_fixed_gives_pass():
    v = compute_verdict(base_findings=[_bf()], patched_findings=[],
                        functional=[FunctionalResult("f1", "functional", True, True)])
    assert v.exit_code == EXIT_PASS
    assert any(s.status == Status.FIXED for s in v.statuses)
    assert v.base_reproduced


def test_incomplete_fix_gives_security():
    v = compute_verdict(base_findings=[_bf()], patched_findings=[_bf(cid="s2")],
                        functional=[FunctionalResult("f1", "functional", True, True)])
    assert v.exit_code == EXIT_SECURITY
    assert any(s.status == Status.INCOMPLETE_FIX for s in v.statuses)


def test_new_issue_gives_security():
    v = compute_verdict(base_findings=[_bf("A@f@x.c")],
                        patched_findings=[_bf("B@g@y.c", cid="s3")],
                        functional=[])
    assert v.exit_code == EXIT_SECURITY
    assert any(s.status == Status.NEW_ISSUE for s in v.statuses)
    assert any(s.status == Status.FIXED for s in v.statuses)   # the base finding A is fixed


def test_functional_regression_gives_20():
    v = compute_verdict(base_findings=[_bf()], patched_findings=[],
                        functional=[FunctionalResult("bd1", "boundary", True, False)])
    assert v.exit_code == EXIT_FUNC_REGRESSION
    assert any(s.status == Status.FUNCTIONAL_REGRESSION for s in v.statuses)


def test_security_beats_regression():
    v = compute_verdict(base_findings=[_bf()], patched_findings=[_bf(cid="s2")],
                        functional=[FunctionalResult("bd1", "boundary", True, False)])
    assert v.exit_code == EXIT_SECURITY   # 10 before 20


def test_base_not_reproduced_is_inconclusive():
    v = compute_verdict(base_findings=[], patched_findings=[],
                        functional=[FunctionalResult("f1", "functional", True, True)])
    assert v.exit_code == EXIT_INCONCLUSIVE
    assert not v.base_reproduced


def test_preexisting_base_failure_blocks_pass_without_counting_as_regression():
    v = compute_verdict(base_findings=[_bf()], patched_findings=[],
                        functional=[FunctionalResult("f1", "functional", False, False)])
    assert v.exit_code == EXIT_INCONCLUSIVE
    assert all(s.status != Status.FUNCTIONAL_REGRESSION for s in v.statuses)


def test_incomplete_patched_check_does_not_claim_fix_for_matching_input():
    finding = _bf()
    observation = Finding("", "", "", finding.input_id, confirmed=False, detail="timeout")
    v = compute_verdict(base_findings=[finding], patched_findings=[observation], functional=[])
    assert v.exit_code == EXIT_INCONCLUSIVE
    assert any(s.status == Status.INCONCLUSIVE and s.signature == finding.signature
               for s in v.statuses)
    assert all(s.status != Status.FIXED for s in v.statuses)


def test_incomplete_functional_check_is_inconclusive():
    v = compute_verdict(base_findings=[_bf()], patched_findings=[], functional=[
        FunctionalResult("f1", "functional", True, False, profile="sanitized", complete=False),
    ])
    assert v.exit_code == EXIT_INCONCLUSIVE
    assert not v.flags.functional_regression


def test_invalid_input_oracle_failure_blocks_pass():
    v = compute_verdict(base_findings=[_bf()], patched_findings=[], functional=[
        FunctionalResult("invalid", "invalid", True, False),
    ])
    assert v.exit_code == EXIT_INCONCLUSIVE
    assert not v.flags.functional_regression


def test_build_error_dominates():
    v = compute_verdict(base_findings=[_bf()], patched_findings=[_bf(cid="s2")],
                        functional=[FunctionalResult("bd1", "boundary", True, False)],
                        build_config_error=True)
    assert v.exit_code == EXIT_BUILD_CONFIG
