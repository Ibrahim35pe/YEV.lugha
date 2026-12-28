# Closure 59-b — std libraries completeness/correctness

Scope: 7 libraries not heavily touched in batches 57–58 —
`csv`, `datetime`, `diff`, `ini`, `math`, `sort`, `zip`.
Method: differential oracles (Python `float()`,
`datetime.fromisoformat`, `configparser`, GNU diff
no-newline markers, `math.cosh/sinh/erf/remainder`,
`zipfile`), the units' own documented contracts,
Arabic/UTF-8 edge cases, overflow/INT_MIN, invalid-input
acceptance and round-trips. Every defect below was
verified by running it before fixing. Additions only, no
new units (still 118). `glob` was also audited —
differential fuzz against `fnmatch.fnmatchcase` over
4681 patterns × 14 names, no divergence — and needed no
change.

## Fixed (7 libraries)

1. **csv** — delimiter bytes 0 and ≥128 were accepted, so
   `csv_format_delimited` emitted a NUL byte or a lone
   invalid UTF-8 byte (or split an Arabic letter's UTF-8
   at byte 217) that its own parser then rejected; both
   are now refused as invalid delimiters.
   `csv_field_is_number` missed Python `float()` shapes —
   underscores between digits (`1_000`), surrounding
   whitespace, Arabic-Indic digits (`١٢٣`), mixed-case
   `InFiNiTy` — so `QUOTE_NONNUMERIC` quoted numeric
   fields; it now matches `float()` on those shapes
   (misplaced underscores still reject).
2. **datetime** — `dt_from_unix_ms(INT_MIN)` trapped
   (`ms - days*86400000` underflows) and
   `dt_to_unix_ms` trapped on the date it produces;
   `dt_pad(INT_MIN)` and `dt_format_duration_ms(INT_MIN)`
   trapped negating INT_MIN; `dt_compare` trapped for
   valid dates far apart (years ±200000000) through
   `dt_diff_ms` — it now compares field-wise, and
   `dt_min`/`dt_max` clone instead of round-tripping
   through milliseconds. `dt_add_months`/`dt_add_years`
   trapped for huge deltas whose resulting year fits.
   `dt_parse_iso` rejected the minute-fraction
   (`T12:00.5`) and comma-fraction (`T12:00:00,5`) forms
   Python `fromisoformat` accepts.
   `dt_parse_duration_ms` rejected durations far below
   the Int range (`P200000000D`) despite documenting
   None only on overflow. `dt_age_years` ignored the
   anniversary's time of day (born Dec 31 23:00, it
   reported age 1 at Dec 31 01:00 the next year).
3. **diff** — `diff_unified` trapped on
   `context = INT_MAX` (`2*ctx`); context now clamps to
   the script length. An equal line that ends one side
   without a newline but is terminated on the other
   printed `\ No newline at end of file` after a context
   line (`"a"` vs `"a\nb\n"`); it now splits into a
   delete/insert pair like GNU diff, so the marker
   attaches to the changed line. Identical no-newline
   texts still diff as empty.
4. **ini** — `ini_parse` closed a section header at the
   first `]` where configparser's greedy header regex
   (and `ini_parse_with_options_full`) use the last, so
   `[s]extra]` named section `s` here and `s]extra`
   there; all three now agree. `ini_set`/`ini_add_section`
   refused bracketed section names the parser accepts,
   silently dropping them in `ini_merge` and the options
   parser; they are accepted now (the greedy parse reads
   `[a]b]` back as `a]b`). `ini_set` accepted a value
   ending in a newline, which the writer emitted as a
   blank continuation the parser drops — `"a\n"` silently
   round-tripped to `"a"`; it is refused like the other
   non-round-tripping forms.
5. **math** — `cosh_float`/`sinh_float` returned
   Infinity for x in (709.78, 710.48) where the true
   value is finite (`cosh(710) = 1.117e308`), because
   `exp(x)` overflows before the halving; they now use
   `exp(x - ln2)` there. `remainder_float(-4, 2)` lost
   its negative zero. `erf_float` computed small values
   as `1 - erfc(x)`, cancelling catastrophically
   (`erf(1e-12)` was off by 5e-5 relative); the series
   value is now returned directly for x² < 1.5.
6. **sort** — `sort_codepoint_len` counted overlong and
   surrogate UTF-8 sequences as one codepoint instead of
   one per invalid byte, against its own documented rule
   (and `std/glob`/`std/diff` decoding); Arabic text
   still counts one per letter.
   `sort_argsort_floats_fast` used NaN-last order while
   `sort_argsort_floats` uses total order, so for -NaN
   (what `0.0/0.0` produces) the fast form was a
   different argsort; it now matches the original.
   `is_sorted_floats` staying total-order is intentional
   (pinned by `check_deepen10_std`) and unchanged.
7. **zip** — `zip_dos_date` accepted Feb 31, Apr 31 and
   Feb 29 in common years. Duplicate entry names and
   directory entries carrying data were accepted on read
   although `zip_build` refuses both (`zip_extract`
   returned the first duplicate where Python `zipfile`
   returns the last — an entry could shadow another);
   both parsers now refuse them. `zip_parse` did not
   cross-check the local header's method/flags against
   the central directory (a local deflate/encryption/
   data-descriptor claim under a stored central entry
   was accepted); `zip_parse_full` now also checks local
   flags. A 65535-entry archive — what `zip_build` and
   Python `zipfile` emit with no ZIP64 record — was
   rejected as ZIP64 on read; only the size/offset
   sentinels mark ZIP64 now. `zip_total_size` /
   `zip_total_compressed_size` trapped on a hand-forged
   archive; they saturate.

## Audited, no defect found (documented semantics kept)

- **glob** — 4681-pattern differential fuzz vs
  `fnmatch.fnmatchcase` (classes, negation, ranges,
  reversed ranges, unclosed brackets) matched exactly;
  POSIX classes, `**` path segments and Arabic
  codepoint matching behaved as documented.
- **csv** — strict quoting, BOM stripping, NUL/invalid
  UTF-8 rejection and Arabic round-trips were correct.
- **math** — `log2`/`log10` of exact powers, `gamma(171)`,
  subnormal `cbrt`, signed-zero `atan2` and the Int
  saturating surface matched the Python oracle.
- **sort** — radix sort over the full Int range, NaN-last
  `sort_floats`/`sort_floats_desc`, and the median at
  INT_MAX were correct.

## Verification

`scripts/check_closure59_b.py` (sequential): source
markers, 118 units with example + doc page each, Python
oracles, and one probe per unit asserting every fix plus
Arabic behaviour — **0 failures** with a fresh
`target/release/yevc` built in this worktree. The seven
units' `examples/std/*.yev` run clean, and the earlier
library-track checks covering these units
(`check_closure49_b`, `check_closure51_b`,
`check_closure54_b`, `check_closure_math`,
`check_closure_time`) pass with 0 failures. New helper
functions (`csv_digit_width`, `csv_scan_digits`,
`dt_clone`, `math_erf_positive`, `sort_cmp_floats_total`)
mean `docs/std/*.md` regeneration is due at merge, as in
prior batches; no doc pages were edited here.
