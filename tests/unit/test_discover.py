"""Unit tests for discover.py pure logic: hypothesis extraction, deterministic generation, budget."""
import os

from pvt.discover import (extract_hypothesis, generate_candidates, _fill_bytes, _Budget,
                          detect_fuzzer, llm_candidates)

DIFF = """diff --git a/parse.c b/parse.c
--- a/parse.c
+++ b/parse.c
@@ -10,7 +10,7 @@ static void copy_token(char *dst, const char *src) {
   size_t len = strlen(src);
-  if (len == 256) {
+  if (len >= 256 && len <= 512) {
     grow(dst);
   }
"""


def test_extract_hypothesis_finds_function_and_constants():
    h = extract_hypothesis(DIFF)
    assert "copy_token" in h.changed_functions
    assert 256 in h.constants and 512 in h.constants
    assert "comparison" in h.text or "constant" in h.text
    assert "copy_token" in h.text


def test_generate_is_deterministic_for_a_seed():
    seeds = [b"12345", b"abc"]
    a = generate_candidates(seeds, [8], seed=7)
    b = generate_candidates(seeds, [8], seed=7)
    assert a == b                       # same seed -> identical order
    # candidates include a width-8 and width-7/9 (C and C+-1) construction
    lengths = {len(x) for x, _ in a}
    assert {7, 8, 9} <= lengths


def test_generate_includes_boundary_fill_of_constant_length():
    # a homogeneous fill whose length equals the constant must be present (the jq-style trigger shape)
    cands = generate_candidates([b"1111"], [16], seed=0)
    assert any(len(x) == 16 and len(set(x)) == 1 for x, _ in cands)


def test_different_seed_changes_order_not_set():
    seeds = [b"xyz", b"999"]
    a = generate_candidates(seeds, [5], seed=1)
    b = generate_candidates(seeds, [5], seed=2)
    assert set(a) == set(b)             # same candidates
    assert a != b                       # (very likely) different order under budget selection


def test_fill_bytes_ignores_whitespace():
    fb = _fill_bytes([b"aa bb\n"])
    assert 0x20 not in fb and 0x0a not in fb
    assert ord("a") in fb


def test_budget_counts_and_caps():
    b = _Budget(3)
    assert b.take() and b.take(2)
    assert not b.take()                 # exhausted
    assert b.remaining == 0


def test_llm_disabled_without_key(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    hyp, cands = llm_candidates("diff", "desc")
    assert hyp is None and cands == []


def test_detect_fuzzer_returns_str_or_none():
    assert detect_fuzzer() is None or isinstance(detect_fuzzer(), str)
