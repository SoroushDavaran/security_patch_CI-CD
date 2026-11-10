"""Unit tests for correlate.py — diff parsing and finding-to-patch linkage."""
from pvt.correlate import parse_diff, correlate, parse_frames

DIFF = """diff --git a/src/jv_parse.c b/src/jv_parse.c
index 3102ed4..84245b8 100644
--- a/src/jv_parse.c
+++ b/src/jv_parse.c
@@ -384,7 +384,7 @@ static void tokenadd(struct jv_parser* p, char c) {
   assert(p->tokenpos <= p->tokenlen);
-  if (p->tokenpos == p->tokenlen) {
+  if (p->tokenpos >= (p->tokenlen - 1)) {
     p->tokenlen = p->tokenlen*2 + 256;
"""

REPORT_IN_TOKENADD = """==1==ERROR: AddressSanitizer: heap-buffer-overflow
    #0 0x1 in __interceptor_strcpy (/x+0x1)
    #1 0x2 in tokenadd /home/u/src/jv_parse.c:391:3
    #2 0x3 in main /home/u/src/main.c:528:9
"""

REPORT_CALLER_FIX = """==1==ERROR: AddressSanitizer: heap-buffer-overflow
    #0 0x1 in check_literal /home/u/src/jv_parse.c:488:30
    #1 0x2 in tokenadd /home/u/src/jv_parse.c:391:3
"""


def test_parse_diff_extracts_file_and_function():
    d = parse_diff(DIFF)
    assert "jv_parse.c" in d.files
    cf = d.files["jv_parse.c"]
    assert "tokenadd" in cf.functions
    assert 385 in cf.changed_lines   # the added '+  if (...' line (new-file line number)


def test_linked_when_crash_in_changed_function_and_differs():
    d = parse_diff(DIFF)
    rel = correlate(d, REPORT_IN_TOKENADD, differs_between_versions=True)
    assert rel.linked is True
    assert any("tokenadd" in e for e in rel.evidence)


def test_unknown_when_not_differing():
    d = parse_diff(DIFF)
    rel = correlate(d, REPORT_IN_TOKENADD, differs_between_versions=False)
    assert rel.linked is False


def test_caller_fix_links_through_stack():
    # crash is in check_literal (not changed), but the changed function tokenadd is in the stack.
    d = parse_diff(DIFF)
    rel = correlate(d, REPORT_CALLER_FIX, differs_between_versions=True)
    assert rel.linked is True
    assert any("tokenadd" in e and "stack" in e for e in rel.evidence)


def test_frames_parse_basename_and_line():
    frames = parse_frames(REPORT_CALLER_FIX)
    assert frames[0].func == "check_literal"
    assert frames[0].file == "jv_parse.c"
    assert frames[0].line == 488
