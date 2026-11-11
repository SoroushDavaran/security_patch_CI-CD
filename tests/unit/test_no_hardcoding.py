"""R2: the tool's source must not hardcode target-specific knowledge.

`src/pvt` must contain no target names, target function names, patch/scenario labels, or
target-specific identifiers. All such knowledge lives in targets/<name>/ configuration. This test
greps the source and fails on any match.
"""
import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src" / "pvt"

# Target-specific identifiers that must never appear in the tool source.
FORBIDDEN = [
    "jq", "recsum", "tokenadd", "check_literal", "copy_field", "jv_parse",
    "stedolan", "oniguruma", "cve", "8863", "num256", "num300",
    "sec_num", "sec_name", "sec_city", "sec_orig", "sec_alt",
]


@pytest.mark.parametrize("pyfile", sorted(SRC.glob("*.py")), ids=lambda p: p.name)
def test_no_target_identifiers(pyfile):
    text = pyfile.read_text().lower()
    hits = [w for w in FORBIDDEN if re.search(r"(?<![a-z0-9_])" + re.escape(w) + r"(?![a-z0-9_])", text)]
    assert not hits, f"{pyfile.name} contains target-specific identifiers: {hits}"


def test_no_expected_exit_codes_tied_to_names():
    # The tool must not map a scenario name to an expected exit code anywhere in src.
    for pyfile in SRC.glob("*.py"):
        text = pyfile.read_text().lower()
        for label in ("correct", "incomplete", "regression"):
            # a status constant FUNCTIONAL_REGRESSION is fine; a dict/compare tying the *patch* label
            # to an exit code is not. Flag the suspicious co-occurrence on one line.
            for line in text.splitlines():
                if label in line and "patch" in line and ("exit" in line or "== 10" in line or "== 20" in line):
                    raise AssertionError(f"{pyfile.name}: scenario label tied to a verdict: {line!r}")
