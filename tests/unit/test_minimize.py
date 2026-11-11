"""Unit tests for the ddmin core with synthetic predicates (no binary needed)."""
from pvt.minimize import ddmin


def test_ddmin_keeps_required_marker():
    data = b"AAAAAXAAAAA"
    # predicate: candidate still "triggers" iff it contains the marker byte 'X'
    out, runs, exhausted = ddmin(data, lambda c: b"X" in c, max_runs=1000)
    assert out == b"X"
    assert not exhausted


def test_ddmin_keeps_minimum_length():
    # predicate: needs at least 4 bytes (models a size-dependent overflow boundary)
    data = b"0" * 20
    out, runs, exhausted = ddmin(data, lambda c: len(c) >= 4, max_runs=1000)
    assert len(out) == 4


def test_ddmin_respects_budget():
    data = b"Z" * 64
    out, runs, exhausted = ddmin(data, lambda c: b"Z" * 2 in c, max_runs=3)
    assert runs <= 3
    assert exhausted


def test_ddmin_two_required_bytes():
    data = bytes(range(32))
    # must keep both byte 5 and byte 20
    out, runs, exhausted = ddmin(data, lambda c: (5 in c) and (20 in c), max_runs=2000)
    assert 5 in out and 20 in out
    assert len(out) == 2
