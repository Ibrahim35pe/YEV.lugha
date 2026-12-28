# Closure 54-b — std libraries completeness/quality

Scope: 118 std units, audit areas deliberately different from
batches 48–53 (gfx/mobile_ui text; glob/ini/validation/url/
datetime/markdown; observability/animation/resource/audio/
vision/ai; websocket/zip/http/smtp/json; server/random/
testkit/proptest/graphics3d/ml; geo/regex_bytes/
bluetooth_nfc/video). Method: differential probes against
Python oracles (csv, tomllib, ElementTree, unicodedata,
decimal, difflib, zoneinfo, hashlib/zlib), CLDR plural and
grouping rules, MQTT topic rules and the TOML 1.1
specification, over csv, toml, yaml, xml, encoding, decimal,
diff, template, time, sort, text, localization, mqtt and
math. Each candidate was verified in code and by running it
before any fix. Additions only, no new units, no app, no push.

## Fixed (4 libraries)

1. **diff** — `diff_unified_texts` split both texts into
   lines and dropped whether the last line had a terminator,
   so `"a\nb"` vs `"a\nb\n"` diffed as identical (`""`) and
   a changed unterminated last line never got the standard
   `\ No newline at end of file` marker. The terminator fact
   now travels into the unified formatter: a same-line/
   different-terminator ending shows as a delete/insert pair
   with the marker on the unterminated side, changed last
   lines get the marker on whichever side lacks the newline
   (both, if both do), and a context line at an unterminated
   EOF is marked too. Identical texts, ordinary diffs and
   the line-list `diff_unified` are unchanged.
2. **localization** — negating `INT_MIN` trapped with
   "integer overflow" across the formatting family:
   `loc_int_to_string`, `loc_format_int` (en-US and ar-EG
   and en-IN grouping), plural/ordinal categories, and the
   percent/currency/compact/relative-time formatters all
   crashed on the smallest Int, where Python
   `format(-2**63, ",")` gives `-9,223,372,036,854,775,808`.
   Digits are now extracted from the negative value itself
   (exact), magnitudes saturate where they only feed a
   float or a threshold, and plural mod-10/mod-100 are
   computed from the signed remainder so `INT_MIN` keeps
   its true category (ar `few`, ru `many`). The same trap
   family in `loc_format_decimal`: a scaled value that does
   not fit in Int (`1e18` at 2 places, percent/currency of
   `INT_MIN`) died in `toInt`, as did NaN/infinity. Large
   finite values now format from the float's own digits
   (`1e18` → `1,000,000,000,000,000,000.00`), NaN/infinity
   return `NaN`/`∞`/`-∞`.
3. **yaml** — `yaml_dump` emitted the strings `"---"` and
   `"..."` unquoted (as a value, a key, or a top-level
   scalar), which its own parser — correctly, per YAML —
   rejects as document markers, so dump/parse did not
   round-trip for those two strings. `yaml_plain_safe` now
   quotes them, like it already did for `"<<"`. A 43-string
   adversarial round-trip probe (indicators, `a: b`, `#`,
   anchors, timestamps, Arabic digits, …) passes in full.
4. **toml** — TOML 1.1 was half in: the `\e`/`\xHH` escapes
   and optional seconds parsed, but inline tables still
   rejected the other 1.1 addition — newlines, comments
   and a trailing comma between pairs — so a 1.1 config
   file failed while the docs claimed 1.0. Inline tables
   now skip comments/newlines around pairs and accept a
   trailing comma (a key and its value still sit on one
   line; duplicate keys still fail), and the header/doc
   page say 1.1, noting tomllib (1.0) rejects those forms.
   Also `\xHH` emitted a raw byte: `"\xe9"` was the lone
   byte `0xE9` (invalid UTF-8) instead of the U+00E9 that
   `"\u00e9"` gives; it is the code point U+00HH now.

## Audited, no defect found (documented semantics kept)

- **csv / xml / encoding** — quoting modes, strict quoting,
  sniffing; XML CRLF/attribute normalisation, CDATA,
  duplicate attributes, character references; base64/32/58/
  85, Z85, Crockford aliases, quoted-printable, UTF-16
  surrogates all matched the Python/RFC references.
- **decimal / math / sort** — add/div/quantize/sqrt/rem/mod
  matched Python `decimal`; gamma/erf/hypot/log1p matched;
  total-order float sort puts `-NaN` (what `0.0/0.0` yields)
  first, correctly. Saturating `factorial(21)`/`pow(2,63)`/
  `gcd(INT_MIN,0)` are the documented Int behaviour.
- **template / time** — Jinja-style filters, loops, macros,
  whitespace control and signed `%`/`//` matched; period/
  duration ISO forms, month-end clamping, and Africa/Cairo
  and America/New_York DST transitions matched `zoneinfo`.
- **text** — NFC/NFD/NFKC/NFKD, case folding, final sigma,
  grapheme clusters (ZWJ family, flags, keycaps, Arabic
  marks, Devanagari), word/sentence segmentation matched
  `unicodedata`/UAX #29. ASCII-only `upper`/`lower` and the
  10-significant-digit `float_to_string` are documented.
- **mqtt** — `#`/`+` matching, the `$SYS` wildcard rule and
  topic/filter validation matched MQTT 3.1.1 §4.7.
- **Remaining units**: examples and doc pages exist for
  118/118 (checked). This pass did not re-probe every
  protocol state machine behaviourally.

## Honest limits

- `loc_format_decimal` beyond 2^53 prints the float's own
  approximate trailing digits (as any float formatter
  does); `NaN`/`∞` are not locale symbols — the embedded
  locale data carries no CLDR nan/infinity symbols.
  Compact formatting still caps its unit power at 10^15,
  so `INT_MAX` renders `9223372T`, as before this pass.
- `diff_unified_texts` still treats CRLF and LF line
  endings as the same line (the documented
  `diff_split_lines` semantics); only the final-newline
  fact is now preserved.
- TOML 1.1 acceptance is a superset of 1.0: a file using
  multi-line inline tables or `\xHH` will not parse in
  tomllib. That is the spec's own compatibility story,
  now stated in the doc page instead of hidden.

## Verify

Fresh `yevc` built in this worktree (`cargo build
--release`, 5m58s). `python3 scripts/check_closure54_b.py`
— static checks plus a probe asserting the four fixes with
exact output (72 lines), 0 failures. The four touched
units' examples (diff/localization/yaml/toml) run clean.
Existing suites, sequentially:
`tests/auto_std/03_toml_xml.yev` 81/81 (its two assertions
pinning TOML 1.0 inline-table rejection updated to 1.1
acceptance), `tests/auto_std/04_diff.yev` 33/33,
`tests/auto2_std/02_yaml.yev` 69/69 and
`tests/wave5_engines/engines5_test.yev` (localization
91/91), all passing.
