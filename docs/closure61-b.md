# Closure 61-b — std libraries completeness/correctness

Scope: 8 libraries not covered by the batch 58–60
library tracks — `url`, `json`, `encoding`, `validation`,
`random`, `observability` (through its `log` surface),
`kv`, `localization`. Method: differential oracles
(Python `idna`/`json`/`base64`/`unicodedata`, RFC
3986/5322/6902/8259, CLDR plural and numbering rules,
CSS Color 4, semver.org), the units' own documented
contracts, Arabic/UTF-8 edge cases, overflow/INT_MAX,
invalid-input acceptance and round-trips. Every defect
below was verified by running it before fixing.
Additions only, no new units (still 118).

## Fixed (6 libraries)

1. **url** — IDNA case folding was ASCII-only, so an
   uppercase non-ASCII label encoded the uppercase
   codepoints: `MÜNCHEN.DE` became `xn--mnchen-psa.de`
   instead of `xn--mnchen-3ya.de`, and Greek, Cyrillic
   and Armenian uppercase hosts likewise produced
   labels no resolver would match. Folding now covers
   Latin-1, Greek (with tonos), Cyrillic, Armenian and
   fullwidth forms, plus the nameprep mappings for
   U+0130, U+212A and U+212B. `url_host_to_ascii("")`
   returned `"."` (the root label) instead of `None`.
   The `xn--` prefix was case-sensitive on decode, so
   `XN--MNCHEN-3YA` passed through raw. `url_origin`
   echoed the parsed IPv6 spelling
   (`[0:0:0:0:0:0:0:1]`) instead of the canonical
   `[::1]`, so two spellings of one origin compared
   unequal as strings. RFC 3986 §5.4 resolution, query
   parse/build, form encoding and WHATWG parsing
   (IPv4 number forms, backslash, IDNA host + percent
   path) matched the oracles.
2. **validation** — `valid_text_new` counted bytes, so
   a 5-letter Arabic name measured 10 and failed
   `max_len 5`; it counts codepoints now.
   `valid_is_blank` knew only ASCII whitespace, so a
   name of NBSP / U+2003 / U+3000 was non-blank; it
   follows Unicode White_Space (ZWSP still is not
   whitespace). `valid_slugify` dropped Arabic, Greek
   and Cyrillic entirely — an Arabic title slugified
   to `""`; those scripts transliterate now (diacritics
   and tatweel drop without becoming separators,
   Arabic-Indic digits fold to ASCII), so
   `مرحبا بالعالم` → `mrhba-balaalm`. Email rejected
   the RFC 5322 atext specials
   `! # $ & ' * / = ? ^ \` { | } ~` in the local part.
   Semver prerelease identifiers wider than an Int
   (19+ digits) compared lexically, so
   `1.0.0-10000000000000000000` sorted before
   `1.0.0-9999999999999999999`; numeric order is now
   length-then-lexical at any width. The CSS Color 4
   `#RGBA` shorthand was rejected.
3. **random** — weighted choice saturated the weight
   total at Int::MAX, so with equal huge weights
   (`[MAX, MAX]`) the draw always fell inside the
   first weight and the second item could never be
   chosen (1000 draws: 1000/0 before, 477/523 after).
   Weights now scale down by a common power of two
   when the total would overflow; the ordinary path
   is unchanged draw-for-draw. Float weights summing
   to Infinity (`[1e308, 1e308]`) were refused; they
   scale by the largest weight now. Full-width
   `rng_range`/`rng_range_inclusive`, state
   export/import (zero state refused), Arabic/emoji
   alphabets and the distribution guards matched.
4. **observability** — the free-text scrubber did not
   treat `&` as a value terminator, so scrubbing
   `https://example.com/?token=X&x=1` swallowed every
   following query parameter into the redaction and
   destroyed the rest of the log line. `credit_card`
   and `card_number` field names were not sensitive,
   so their values were stored verbatim unless they
   happened to look like a card number. Quoted/JSON
   secret assignments, Bearer/Basic, URL passwords,
   card/email/phone (strict) scrubbing and the
   Logger/Metrics/Trace surfaces matched.
5. **kv** — `kv_export_json` exported expired TTL
   entries despite its "live entries" contract, so a
   TTL'd session token reappeared in every export
   after it expired; export now filters against the
   wall clock, keeping sorted-key order. Arabic
   keys/values, escaping (`=`, newline, NUL, tab),
   increment overflow refusal, TTL boundaries, LRU
   eviction, scan cursors, set-options NX/XX/KEEPTTL,
   rename TTL preservation and expire modes matched.
   (Cache capacity ≤ 0 = unbounded and byte-based
   STRLEN/GETRANGE are documented semantics, kept.)
6. **localization** — `loc_is_valid_tag` accepted
   `en-`, `-en`, `en--US` (empty subtags were silently
   dropped) and a trailing singleton extension
   (`en-u`). `ar-EG-u-nu-latn` kept the Arabic group
   separator, decimal point and percent sign around
   Latin digits (`1٬234٬567`); CLDR symbols follow
   the numbering system, so latn now yields
   `1,234,567` and `50.0%`. Arabic CLDR plurals
   (0/1/2/3–10/11–99/100/102/103/111/1002), ordinals,
   Indian grouping, Hijri conversion round-trip,
   grapheme counting (flag/family/skin-tone = 1) and
   bidi visual order matched.

## Audited, no defect found (documented semantics kept)

- **json** — RFC 8259 invalid forms (leading zeros,
  `+1`, `.5`, trailing commas, raw controls, lone
  surrogates, duplicate keys incl. via `\u0061`),
  exact integers past 2^53, JCS UTF-16 key order and
  ECMAScript numbers, JSON Pointer/Patch/Merge Patch
  RFC examples, NDJSON, depth/size limits all matched
  Python/RFC oracles.
- **encoding** — RFC 4648 vectors, non-canonical
  pad-bit rejection (base64/base32/Crockford),
  base58/85/ascii85/z85 overflow rejection, Crockford
  I/L/O aliases, quoted-printable soft breaks, UTF-16
  lone-surrogate rejection, lossy UTF-8 replacement
  counts vs Python, and streaming encoder/decoder
  splits (including QP escapes split across chunks)
  all matched.

## Verification

`scripts/check_closure61_b.py` (sequential): source
markers, 118 units with example + doc page each,
Python oracles, and one probe per unit asserting every
fix plus Arabic behaviour — **0 failures**. The eight
units' `examples/std/*.yev` (plus `log`) run clean.
`check_closure49_b` (slugify) passes with 0 failures.
`docs/std/` was regenerated with
`scripts/gen_std_docs.py`, which changed only the
`url` and `validation` pages (new helper functions
`url_idna_fold_into`, `valid_codepoint_len`,
`valid_semver_is_numeric`) and the index counts.
