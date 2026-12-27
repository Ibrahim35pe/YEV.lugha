# YEV closure batch 23 track D — format units decimal/toml/xml/hash (2026-12-26, local only)

Scope: the remainders named in `docs/closure22-d.md` for
decimal, toml, xml and hash, plus an audit of those four
units for other closable tails. Additions only — appended
surfaces in the existing std units, no new units, blocked
tracks untouched, nothing pushed. Every strict entry point
keeps its exact previous behaviour (`decimalx_parse` still
rejects `sNaN`, the pre-22 DecimalX operations and
`decimalx_div`'s exponent-0 signed zero are unchanged,
`toml_bigint_pow` still caps its exponent at 10000,
`xml_parse` still rejects every internal subset,
`xml_parse_dtd_markup` still does not apply ATTLIST
defaults, the BLAKE2 keyed registry and the 1 MiB one-shot
SHAKE cap are unchanged); each closure is an explicit
opt-in surface.

Verification: `scripts/check_closure23_d.py` — 138 checks
against independent oracles (Python `decimal` with traps
off, Python `int`, `hashlib`/`hmac`, OpenSSL KMAC vectors,
expat for ATTLIST defaults). Outside trial:
`examples/closure23_d.yev`. Regression:
`scripts/check_closure22_d.py` still passes 265/265.
`cargo test` 137/137, `cargo fmt --check` clean, clippy
warnings pre-existing (no Rust changes in this track).

## Remainders before → after

- **decimal** — before: the pre-22 DecimalX operations did
  not recognise kind-3 sNaN; finite/Infinity was a signed
  zero with exponent 0. After: `decimalx_*_ext` forms of
  add/sub/mul/div/compare/eq/compare_total/max/min/sqrt/
  exp/ln/log10/pow_int plus classification (`is_nan_ext`
  true for both NaN kinds), `neg_ext`/`abs_ext` (quiet a
  signalling NaN keeping its sign, as Python), `copy_*`
  (never quiet), and `compare_signal_ext`. Arithmetic
  quiets a signalling NaN preserving sign+payload; a quiet
  NaN propagates as the first NaN operand, so `NaN7 * -1`
  is `NaN7`. Total ordering covers payloads and both NaN
  kinds (`-NaN < -sNaN < -Infinity < … < +Infinity <
  +sNaN < +NaN`, payloads descending on the negative side).
  `decimalx_div_ext`/`decimalx_div_ctx` give finite/Infinity
  the signed zero with exponent `Emin - precision + 1`
  (default Emin −999999, so precision 28 gives
  `-0E-1000026`), rendered by `decimalx_to_string_python`
  (Python `str` rules) and exposed by
  `decimalx_exponent_of`.
- **toml** — before: bigint `pow` exponent capped at
  10000; no modular-inverse/shift surface. After:
  `toml_bigint_pow_ext` (any Int exponent, caller cap on
  result digits 1..10000000, refused without materialising
  past the cap) and `toml_bigint_pow_big` (bigint exponent,
  any size for bases −1/0/1); `toml_bigint_mod_inverse`
  and `toml_bigint_pow_mod`/`_int` (Python three-argument
  `pow`, negative exponent via the inverse, result takes
  the modulus's sign, non-invertible → None); shifts
  `toml_bigint_shl`/`_ext`/`_big` and `toml_bigint_shr`/
  `_big` (Python floor semantics, `-1 >> n` is `-1`).
  Audit tails also closed: bitwise and/or/xor/not
  (infinite two's complement), `bit_length`, `lcm`,
  `isqrt`, capped `factorial_ext`, base 2..36
  rendering/parsing.
- **xml** — before: no external DTD subset; ATTLIST
  defaults validated, not applied; entity expansion
  charged stored-value bytes per expansion. After:
  `xml_parse_dtd_document`/`_limited` and
  `xml_parse_dtd_defaults`/`_limited` apply ATTLIST
  defaults (plain and `#FIXED`, declaration order, first
  declaration wins including a first `#IMPLIED`/`#REQUIRED`,
  entity/character references resolved at declaration time
  so a later-declared entity is refused, literal-whitespace
  normalisation, tokenized types trim/collapse spaces).
  Expansion is charged exactly and reported as
  `expanded_bytes`: bytes entity references insert into
  the expanded document (markup context: fully expanded
  replacement bytes; attribute context: escaped decoded
  text) plus default bytes actually applied, nested
  references charged once for their final bytes — measured
  with memoised saturating sizes before expanding, so a
  billion-laughs document is refused by its exact size,
  not by stored bytes. An external DTD subset
  (`SYSTEM`/`PUBLIC`, with or without an internal subset)
  may be declared: it is recorded in `XmlDoctypeInfo`
  (`xml_doctype_info`) and never fetched, so its entities
  and defaults are absent and the caller can see that.
  External/parameter entities in the internal subset are
  still refused.
- **hash** — before: keyed registry covered BLAKE2 only;
  SHAKE output capped at 1 MiB. After: HMAC over every
  fixed-length registry hash (`hash_hmac_info`/`_names`/
  `hash_hmac_digest_by_name`/`hash_hmac_hex_by_name`, weak
  md5/sha1 behind the same `allow_weak` gate, long keys
  hashed first) — the unit previously exposed HMAC only
  for SHA-256/384/512 — plus KMAC128/256 and KMAC-XOF
  with cSHAKE128/256 underneath (SP 800-185; empty
  name/customization cSHAKE is exactly SHAKE). SHAKE
  streaming (`hash_xof_stream_new`/`_bytes`,
  `hash_xof_stream_squeeze`/`_hex`) squeezes any total
  length in chunks with no total cap, and
  `shake128/256_digest_ext` takes a caller cap up to
  64 MiB.

## Classification per unit

- **(1) complete here**: decimal, toml, xml, hash — every
  remainder named in closure22-d for these units is closed,
  with the honest remainders below. This does not close
  stage 9 as a whole, and spec chapters remain 0/31 in the
  documents' full sense.
- **(2) complete except device proof**: none in this track.
- **(3) remainders closable here, named**:
  - decimal: no context object (precision/Emin are passed
    per call; Emax overflow, subnormal rounding and
    `next_plus`/`next_minus`/`next_toward`, `max_mag`/
    `min_mag`, `to_integral_exact` and radix/class
    reporting have no surface); the older renderers still
    print a far-negative-exponent zero in full — use
    `decimalx_to_string_python` for those.
  - toml: result-size caps remain where a result is
    materialised (`pow_ext`/`shl_ext`/`factorial_ext`
    digit cap, `pow_mod` exponent up to 30000 digits);
    no `to_bytes`/`from_bytes` or `bit_count` surface.
  - xml: validity is not enforced (`#REQUIRED` presence,
    `#FIXED` agreement, enumeration membership, ID
    uniqueness, ELEMENT content models); parameter
    entities and external entities are refused by design
    (nothing is fetched), so a document that needs its
    external subset cannot be fully processed here; the
    older `xml_parse_dtd`/`xml_parse_dtd_markup` keep
    stored-byte charging — exact charging is the
    `xml_parse_dtd_document` surface. Each declared
    ATTLIST default must fit `max_expanded` on its own,
    since resolving it materialises it.
  - hash: incremental (streaming-update) hashers exist
    only for SHA-256 (SHAKE has streaming squeeze, not
    absorb); BLAKE2 salt/person parameters, TupleHash/
    ParallelHash, scrypt/Argon2 and SipHash have no
    surface in this unit.
