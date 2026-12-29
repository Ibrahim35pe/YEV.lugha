# Closure batch 65, track B (libraries)

Base `ef38148`, branch `closure65-b`, worktree
`~/workspace/yev-wt65b`. No push, no app. 118 std units,
additions only, no new units.

Units audited (not in the batch 60–64 library tracks'
lists): `math`, `ini`, `csv`, `time`, `datetime`,
`sort`, `diff`. Differential oracles: Python `math`,
`configparser`, `csv`/`float()`, `difflib`. Every defect
below was reproduced by running it (trap or wrong value)
before fixing.

## Causes and fixes

1. **math** — `radians_float(1e308)` returned `inf`:
   `x * pi / 180` overflows before the division, while the
   true value `1.745e306` is finite (Python oracle). Both
   conversions now multiply by the precomputed factor, as
   CPython does. `erf_float(1e-200)` returned exactly `0`:
   `x*x` underflows in the incomplete-gamma form; small
   `x` now uses the Maclaurin series in `x` itself
   (`1.128379e-200`, matching Python). `sin_float` /
   `cos_float` past the pinned Cody–Waite range returned
   garbage outside `[-1, 1]` (`sin(1e30)` ≈ `1e212`,
   `sin(1.4e17)` already wrong in the second decimal);
   past `1e17` they return NaN instead of a fabricated
   value, like `geo_sin` past its pinned range (no
   Payne–Hanek reduction).
2. **ini** — `ini_parse_int_text` / `ini_parse_float_text`
   of Arabic text trapped in `ini_strip_underscores`
   (`slice(i, i + 1)` copies a byte only when it is a
   whole character), so `ini_get_int` of a non-numeric
   Arabic value crashed the caller instead of returning
   `None`. Numeric text is now normalised the way Python
   `int()`/`float()` read it — Unicode whitespace stripped,
   underscores only between digits, every Unicode Nd
   digit (Arabic-Indic `١_٢٣`, Devanagari, fullwidth, …)
   rewritten as ASCII — so `configparser` getint/getfloat
   values parse identically, `INT_MIN` included.
   Interpolation with a negative starting depth never hit
   the depth cap and recursed until the stack gave out;
   it returns `None` now (both basic and extended).
3. **csv** — `csv_field_is_number` (QUOTE_NONNUMERIC)
   knew only ASCII/Arabic-Indic digits and ASCII
   whitespace, so fields Python `float()` parses
   (`१२३`, `１２３`, NBSP-padded `1`) were quoted as
   non-numeric. All Nd blocks and Unicode whitespace
   count now.
4. **time / datetime** — Arabic `MMM`/`EEE` abbreviations
   trapped: `slice(0, 3)` bytes cuts inside the second
   Arabic letter of يناير / الاثنين. The same byte-slice
   trap hit Arabic pattern literals (quoted and bare), an
   Arabic locale string, `time_arabic_digits` over Arabic
   text, parsing an Arabic month/weekday name (the
   abbreviation form itself trapped before matching), an
   AM/PM field starting with a multi-byte character
   (`aمرحبا` trapped instead of `None`), `dt_strftime`
   with an Arabic literal, and `dt_parse_rfc2822` of
   Arabic text. Fix: `byte_string` byte copies,
   abbreviations are the first three codepoints
   (`time_first_codepoints`), prefix tests are byte-wise
   (`time_bytes_eq_at`).

`sort` and `diff` were audited with no defect found:
NaN-last float sort and descending order, `INT_MIN`
rotation, Arabic string order (byte order is codepoint
order), Arabic unified diff byte-identical to `difflib`,
Arabic Levenshtein, and `INT_MAX` diff context all match
the oracles (probes in the check script).

## Verification

- `python3 scripts/check_closure65_b.py` — 0 failures
  (fix markers, 118 units, Python oracles, one exact-
  output probe per audited unit), run with the existing
  release `yevc` at base `ef38148` in `../yev/target`
  (std units are source-imported, so the fixes under
  test are this worktree's).
- Regression: `scripts/check_closure59_b.py` — 0
  failures; `scripts/check_closure_math.py` — PASSED
  (901 REF comparisons, max ulp observed 3).

## Honest remainders

- `sin_float`/`cos_float`/`tan_float` past `1e17` return
  NaN rather than a correctly rounded residue (needs
  Payne–Hanek); gamma/lgamma reflection through
  `sin(pi*x)` inherits that for large negative `x`.
- The ini *parser* still trims only ASCII whitespace and
  counts only space/tab indentation, so a NBSP-indented
  line differs from `configparser` (which treats it as a
  continuation); numeric *values* now match. Reworking
  parser whitespace is a separate, wider change.
- Phone/device proof unchanged; nothing here was
  phone-tested.
