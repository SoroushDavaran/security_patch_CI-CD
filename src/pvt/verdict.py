"""Finding statuses and exit-code aggregation (3.6, R7, R21, R22).

The exit code is a pure function of four independent flags, applied with priority 30 > 10 > 20 > 40 > 0.
Statuses are derived from confirmed findings (produced elsewhere by real runs + replays) and the
functional oracle results; this module contains no execution and no randomness.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

# Exit codes (R21).
EXIT_PASS = 0
EXIT_SECURITY = 10          # VULN_REMAINS or NEW_ISSUE
EXIT_FUNC_REGRESSION = 20
EXIT_BUILD_CONFIG = 30
EXIT_INCONCLUSIVE = 40


class Status(str, Enum):
    FIXED = "FIXED"
    INCOMPLETE_FIX = "INCOMPLETE_FIX"
    NEW_ISSUE = "NEW_ISSUE"
    FUNCTIONAL_REGRESSION = "FUNCTIONAL_REGRESSION"
    INCONCLUSIVE = "INCONCLUSIVE"


@dataclass
class Finding:
    """A confirmed security error (already validated by replays upstream), or an inconclusive
    observation when confirmed is False."""
    signature: str
    error_type: str
    mechanism: str
    input_id: str
    confirmed: bool
    detail: str = ""


@dataclass
class FunctionalResult:
    id: str
    kind: str                 # functional | boundary | invalid
    base_pass: bool
    patched_pass: bool
    detail: str = ""
    profile: str = "release"
    complete: bool = True

    @property
    def is_regression(self) -> bool:
        # A regression requires the base to have met the oracle and the patched to violate it.
        return (self.complete and self.kind in {"functional", "boundary"}
                and self.base_pass and not self.patched_pass)


@dataclass
class StatusItem:
    status: Status
    signature: str | None
    input_id: str | None
    detail: str


@dataclass
class Flags:
    build_config_error: bool = False
    security_failure: bool = False
    functional_regression: bool = False
    inconclusive: bool = False

    def as_dict(self) -> dict:
        return {
            "build_config_error": self.build_config_error,
            "security_failure": self.security_failure,
            "functional_regression": self.functional_regression,
            "inconclusive": self.inconclusive,
        }


@dataclass
class VerdictResult:
    exit_code: int
    label: str
    flags: Flags
    statuses: list[StatusItem]
    reasons: list[str]
    base_reproduced: bool

    def as_dict(self) -> dict:
        return {
            "exit_code": self.exit_code,
            "label": self.label,
            "flags": self.flags.as_dict(),
            "statuses": [
                {"status": s.status.value, "signature": s.signature,
                 "input_id": s.input_id, "detail": s.detail}
                for s in self.statuses
            ],
            "reasons": self.reasons,
            "base_reproduced": self.base_reproduced,
        }


def exit_code_from_flags(flags: Flags) -> int:
    """Pure priority rule 30 > 10 > 20 > 40 > 0 (R22)."""
    if flags.build_config_error:
        return EXIT_BUILD_CONFIG
    if flags.security_failure:
        return EXIT_SECURITY
    if flags.functional_regression:
        return EXIT_FUNC_REGRESSION
    if flags.inconclusive:
        return EXIT_INCONCLUSIVE
    return EXIT_PASS


EXIT_LABELS = {
    EXIT_PASS: "PASS",
    EXIT_SECURITY: "VULN_REMAINS_OR_NEW_ISSUE",
    EXIT_FUNC_REGRESSION: "FUNC_REGRESSION",
    EXIT_BUILD_CONFIG: "BUILD_OR_CONFIG_ERROR",
    EXIT_INCONCLUSIVE: "INCONCLUSIVE",
}


def _dedup_by_signature(findings: list[Finding]) -> dict[str, Finding]:
    out: dict[str, Finding] = {}
    for f in findings:
        if f.signature and f.signature not in out:
            out[f.signature] = f
    return out


def compute_verdict(
    *,
    base_findings: list[Finding],
    patched_findings: list[Finding],
    functional: list[FunctionalResult],
    inconclusive_reasons: list[str] | None = None,
    build_config_error: bool = False,
) -> VerdictResult:
    """Derive statuses and the exit code.

    base_findings / patched_findings: confirmed security errors (confirmed=True) plus any
    inconclusive observations (confirmed=False) carried for reporting. functional: oracle results on
    valid/boundary/invalid inputs, with base/patched pass booleans decided upstream over replays.
    """
    reasons = list(inconclusive_reasons or [])
    statuses: list[StatusItem] = []

    confirmed_base = [f for f in base_findings if f.confirmed]
    confirmed_patched = [f for f in patched_findings if f.confirmed]
    incomplete_patch_inputs = {f.input_id for f in patched_findings if not f.confirmed}
    base_sig = _dedup_by_signature(confirmed_base)
    patched_sig = _dedup_by_signature(confirmed_patched)

    base_reproduced = bool(confirmed_base)

    flags = Flags(build_config_error=build_config_error)

    # Per base finding: remaining (incomplete) or fixed.
    for sig, f in base_sig.items():
        if sig in patched_sig:
            statuses.append(StatusItem(Status.INCOMPLETE_FIX, sig, patched_sig[sig].input_id,
                                       f"base error {sig} still confirmed on patched"))
            flags.security_failure = True
        elif any(item.signature == sig and item.input_id in incomplete_patch_inputs
                 for item in confirmed_base):
            statuses.append(StatusItem(Status.INCONCLUSIVE, sig, f.input_id,
                                       "a corresponding patched security check was inconclusive"))
        else:
            statuses.append(StatusItem(Status.FIXED, sig, f.input_id,
                                        f"base error {sig} not observed on patched within the tests"))

    # New confirmed errors on patched that do not match any base finding.
    for sig, f in patched_sig.items():
        if sig not in base_sig:
            statuses.append(StatusItem(Status.NEW_ISSUE, sig, f.input_id,
                                        f"confirmed error {sig} on patched, no matching base finding"))
            flags.security_failure = True

    # Functional regressions.
    for fr in functional:
        label = f"{fr.id} ({fr.profile})"
        if fr.is_regression:
            statuses.append(StatusItem(Status.FUNCTIONAL_REGRESSION, None, fr.id,
                                        f"valid test {label} passed on base, failed on patched"))
            flags.functional_regression = True
        elif not (fr.complete and fr.base_pass and fr.patched_pass):
            detail = fr.detail or f"mandatory test {label} did not pass on both versions"
            flags.inconclusive = True
            statuses.append(StatusItem(Status.INCONCLUSIVE, None, fr.id, detail))
            reasons.append(detail)

    # Inconclusive conditions.
    if not base_reproduced:
        flags.inconclusive = True
        reasons.append("base error not reproduced within the tested scope")
        statuses.append(StatusItem(Status.INCONCLUSIVE, None, None,
                                    "no confirmed security error on base"))
    for f in base_findings:
        if not f.confirmed and f.detail:
            flags.inconclusive = True
            detail = f"unconfirmed base observation ({f.input_id}): {f.detail}"
            reasons.append(detail)
            statuses.append(StatusItem(Status.INCONCLUSIVE, None, f.input_id, detail))
    for f in patched_findings:
        if not f.confirmed and f.detail:
            flags.inconclusive = True
            detail = f"unconfirmed patched observation ({f.input_id}): {f.detail}"
            reasons.append(detail)
            statuses.append(StatusItem(Status.INCONCLUSIVE, None, f.input_id, detail))
    for detail in inconclusive_reasons or []:
        flags.inconclusive = True
        statuses.append(StatusItem(Status.INCONCLUSIVE, None, None, detail))

    exit_code = exit_code_from_flags(flags)
    return VerdictResult(
        exit_code=exit_code, label=EXIT_LABELS[exit_code], flags=flags,
        statuses=statuses, reasons=reasons, base_reproduced=base_reproduced,
    )
