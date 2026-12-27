# YEV closure batch 21 track C — stage 9 format units (2026-12-26, local only)

Scope: stage 9 only, the format units encoding / hash /
random / decimal / url / toml / xml / ini. Audited against
the declared limits in `docs/closure-stage9.md` (random not
cryptographic, MD5/SHA-1 interoperability-only, decimal
finite-only with no negative zero, TOML integers fit Int,
XML DTD entities rejected) plus each unit header. Additions
only, no new std units, blocked tracks untouched, nothing
pushed. Every previously documented behaviour is preserved:
the strict entry points (`decimal_parse`, `toml_parse`,
`xml_parse`, `ini_parse`) refuse exactly what they refused
before, and each closure is an explicit opt-in surface.

Verification: `scripts/check_closure21_c.py` — 145 checks
against independent Python oracles (hashlib registry
digests/sizes, `decimal` with traps disabled, tomllib,
configparser `strict=False` + writer options, ElementTree,
and from-spec Python Z85/Crockford/WHATWG-IPv4 tables).
Outside trial: `examples/closure21_c.yev`. Regression:
`scripts/check_closure_stage9.py` still passes 66/66 and
`scripts/check_deepen9_stdcore.py` passes (1022 REF
comparisons); `scripts/check_closure_data.py` fails
identically on the untouched head, pre-existing and not
caused by this track.

## What was closed here

- **random — cryptographic surface.** The xorshift `Rng`
  stays a statistical PRNG. New `rng_secure_*` draws from
  the OS CSPRNG via the existing `os_random` builtin
  (getrandom(2)), the same source `crypto_os_random` uses:
  bytes/byte-list, u64, unbiased range by rejection
  sampling (widths to 2^32), bool, hex token, RFC 4122 v4
  UUID, Fisher-Yates shuffle, and `rng_new_secure` seeding.
  No fallback anywhere: OS failure is `None`, never the
  PRNG or the clock.
- **decimal — Infinity/NaN/signed zero.** New `DecimalX`
  extended type (finite `Decimal` unchanged): parse
  `inf`/`infinity`/`nan` case-insensitively with sign and
  `-0.00` keeping its sign; add/sub/mul/div, compare
  (`None` when NaN-unordered), `compare_total`, GDA max/min
  (NaN ignored unless both), copy-sign, sqrt/exp/ln/log10
  and integer power specials. Traps-off GDA semantics:
  invalid operations give NaN, non-zero/0 gives signed
  Infinity. `decimalx_to_decimal_checked` is the explicit
  gate back to finite.
- **toml — big integers.** `toml_parse_with_bigints` keeps
  an integer outside Int range (decimal/hex/octal/binary)
  exactly as new kind `TOML_BIGINT` with canonical decimal
  text, tomllib-style; `toml_bigint` builder,
  `toml_as_bigint_string`, `toml_bigint_fits_int`,
  cross-kind `toml_integer_compare`, serializer/checked
  serializer/deep-equal/`toml_as_int`/`toml_as_float`
  support. `toml_parse` still refuses overflow.
- **xml — internal DTD entities, safely.** Opt-in
  `xml_parse_dtd` / `xml_parse_dtd_limited`: internal
  general entities expand in text and attribute values,
  nested, first declaration wins, character references
  follow XML 4.5 included-in-literal (so `&#38;#60;` is
  `<` as text, matching expat/ElementTree). Refused as
  parse errors: external entities (SYSTEM/PUBLIC/NDATA —
  nothing is fetched), parameter entities, markup-bearing
  entity values (literal or decoded `<`), recursive and
  undefined entities, and expansion beyond a byte budget
  (default 1,000,000 charged per expansion), so
  billion-laughs documents fail instead of allocating.
  ELEMENT/ATTLIST/NOTATION declarations are skipped, not
  validated. `xml_parse` still rejects every subset.
- **hash — weak-hash gate.** Algorithm registry
  (`hash_algorithm_info`/`hash_algorithm_names`/
  `hash_is_weak`: digest/block lengths, weak flag) and
  by-name digest/hex that refuse MD5/SHA-1 unless the
  caller passes `allow_weak = true`, so a config-driven
  choice cannot silently select a collision-broken hash.
  Names normalise case and `-`/`_`/space. Missing
  byte-list forms (md5, SHA-512/224, SHA-512/256) and
  SHAKE hex added. MD5/SHA-1 themselves remain
  interoperability-only by design — that is a property of
  the algorithms, not a gap to close.
- **encoding — Z85 + Crockford.** Z85 (ZeroMQ RFC 32,
  4 bytes ↔ 5 chars, overflow/alphabet/length checked)
  and Crockford base32 (no padding, decode
  case/hyphen-insensitive with I/L→1, O→0 aliases,
  canonical fill-bit and impossible-length rejection),
  each in bytes and string forms.
- **url — WHATWG IPv4 hosts.** `url_ipv4_parse_whatwg`
  (hex/octal/single-number/short forms, trailing dot,
  final-part range), `url_host_ends_in_number`, and
  `url_host_canonicalize_whatwg`; `url_whatwg_normalize`
  now canonicalises `http://0x7f.1/` to
  `http://127.0.0.1/` and refuses `http://256.1.1.1/`
  instead of treating it as a hostname. The strict
  RFC 3986 parser is unchanged.
- **ini — lenient parse + writer options.**
  `ini_parse_lenient` is configparser `strict=False`
  (duplicate sections merge, duplicate option last wins)
  through the full parser, continuations included;
  `ini_format_with_options` is `write()` with delimiter
  byte and `space_around_delimiters`. `ini_parse` stays
  strict.

## Classification per unit

- **(1) complete here**: encoding, hash, random, decimal,
  url, toml, xml, ini — every remainder named in
  closure-stage9 for these units is closed, with the
  honest remainders below. This does not close stage 9
  as a whole (biometric/photo/media_session device proof,
  formatter canonicalizations and package-manager items
  are other tracks), and spec chapters remain 0/31 in
  the documents' full sense.
- **(2) complete except device proof**: none in this
  track. (`rng_secure_*` is OS-backed and exercised here;
  on-phone getrandom behaviour belongs to the final phone
  stage like everything else.)
- **(3) remainders closable here, named**:
  - decimal: signalling NaN is rejected, not represented;
    finite/Infinity is a signed zero with exponent 0
    (Python's exponent is context-dependent);
    `decimalx_add` has no rounding-mode parameter, so the
    round-to−∞ exception for (−0)+(+0) is not modelled;
    no DecimalX quantize/fma/logb surface.
  - toml: bigint has no arithmetic surface (compare and
    conversion only — use std/decimal for arithmetic).
  - xml: markup-bearing entities are refused rather than
    parsed as replacement content; DTD declarations other
    than ENTITY are skipped unvalidated; no external DTD
    subset (by design — nothing is fetched); entity
    expansion charges stored-value bytes per expansion,
    which bounds but does not exactly equal output size.
  - hash: registry is fixed-length only (SHAKE excluded
    by design); BLAKE2 registry entries are unkeyed
    full-length (keyed forms stay on `*_digest_bytes`).
  - url: WHATWG coverage is the IPv4 host parser plus
    the stage-9 normalisation; full WHATWG URL parsing
    (opaque hosts, credentials-in-URL rules, file URLs,
    percent-encode sets per component) is not claimed.
  - ini: options parser (`ini_parse_with_options`) still
    has no continuation-line support; writer options do
    not cover `allow_no_value` output.
  - random: `rng_secure_shuffle_ints` cannot roll back
    swaps already made if the OS source fails mid-shuffle
    (documented: discard the list on `false`).
  - encoding: no streaming/chunked encoder surface.
