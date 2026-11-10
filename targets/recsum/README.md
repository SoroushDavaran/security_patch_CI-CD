# recsum — specification (the functional reference)

`recsum` summarizes records read from a file argument (or stdin if none is given).

## Input
One record per line: `name,city,score`
- `name`, `city`: text, up to 31 bytes each (the base implementation's field capacity).
- `score`: a base-10 integer.
- Blank lines are ignored. A line without exactly two commas, or with no digits where the score is
  expected, is **malformed**.

## Output
For each valid record, in order, one line:

    <name> from <city>: <score>

After the last record, one line with the sum of all scores:

    total: <sum>

## Exit codes
- `0` — all records valid, summary printed.
- `1` — a malformed record was encountered (processing stops).
- `2` — the input file could not be opened.

This document (not any patched build's behavior) is the reference for the oracle in `ORACLE.md`.
