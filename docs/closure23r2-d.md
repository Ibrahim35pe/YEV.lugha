# YEV closure batch 23 round 2 track D — toml/xml (2026-12-26, local only)

Scope: the remainders named in `docs/closure23-d.md` for
toml and xml, plus a fresh audit of both units. Additions
only — appended surfaces in the existing std units, no new
units, blocked tracks untouched, nothing pushed. Every
strict/older entry point keeps its exact previous behaviour
(`toml_bigint_pow` still caps its exponent at 10000, the
`*_ext` digit caps still refuse a cap past 10000000,
`toml_bigint_pow_mod` still caps the exponent at 30000
digits, `xml_parse` still rejects every internal subset,
`xml_parse_dtd`/`xml_parse_dtd_markup` still charge stored
bytes and refuse parameter entities,
`xml_parse_dtd_document` still does not enforce validity
and still refuses parameter entities); each closure is an
explicit opt-in surface.

Verification: `scripts/check_closure23r2_d.py` — 329
checks against independent oracles (Python `int` for
to_bytes/from_bytes/bit_count/three-argument pow, expat for
parameter-entity and tokenized-attribute behaviour;
validity expectations follow XML 1.0 validity constraints,
expat being non-validating). Outside trial:
`examples/closure23r2_d.yev`. Regression:
`scripts/check_closure23_d.py` still passes 138/138
(`check_closure22_d.py` now fails one ini check,
`bare-cont`, from track E's later ini change — unrelated
to this track, which touches only toml/xml).
`cargo fmt --check` clean, `cargo test --release`
141/141 (no Rust changes in this track).

## Remainders before → after

- **toml** — before: no `to_bytes`/`from_bytes` or
  `bit_count` surface; result-size caps remained where a
  result is materialised (`pow_ext`/`shl_ext`/
  `factorial_ext` digit cap at most 10000000, `pow_mod`
  exponent up to 30000 digits, internal step caps in
  gcd/mod_inverse/isqrt). After: `toml_bigint_bit_count`
  (Python semantics, ones in the magnitude);
  `toml_bigint_to_bytes`/`_ext`/`_minimal` and
  `toml_bigint_from_bytes`/`_ext` (Python
  `int.to_bytes`/`from_bytes`: "big"/"little", signed
  two's complement, length 0 fits only zero, empty input
  is zero, overflow/bad byteorder/bad byte answers None;
  bytes are `List<Int>` 0..255, with `*_byte_string` forms
  carrying the same bytes in a String, NUL included; the
  plain forms cap at 1000000 bytes, the `_ext` forms take
  the caller's byte cap up to 100000000). Caller-capped
  materialisation forms: `toml_bigint_pow_capped`,
  `pow_big_capped`, `shl_capped`, `shl_big_capped`,
  `factorial_capped` and `mul_ext` take a caller digit cap
  up to 100000000 (ten times the `*_ext` ceiling), refused
  from size bounds before materialising past the cap;
  `toml_bigint_pow_mod_ext` takes a caller exponent-digit
  cap up to 1000000 and consumes the exponent decimal
  digit by digit, so an exponent past the plain 30000-digit
  cap stays proportional to its digit count;
  `gcd_ext`/`lcm_ext`/`mod_inverse_ext`/`isqrt_ext` take a
  caller step cap up to 100000000 and answer None past it
  (never a partial result). Audit also closed the rest of
  the Python `int` surface: `is_integer`, `real`, `imag`,
  `numerator`, `denominator`, `conjugate`,
  `as_integer_ratio`, a plain `toml_bigint_factorial`
  (1000000-digit cap) beside `factorial_ext`, and
  `toml_bigint_canonical`, a one-pass validated builder
  for text already in canonical form (the digit-by-digit
  `toml_bigint` conversion is needlessly slow for a huge
  canonical value such as a past-cap exponent).
- **xml** — before: validity was not enforced (`#REQUIRED`
  presence, `#FIXED` agreement, enumeration membership, ID
  uniqueness, ELEMENT content models); parameter and
  external entities were refused by design; the older
  `xml_parse_dtd`/`xml_parse_dtd_markup` kept stored-byte
  charging. After:
  - *Validity* (`xml_parse_dtd_validate`/`_limited`,
    `xml_parse_dtd_validated`/`_limited`,
    `xml_dtd_validity_errors`, `xml_is_dtd_valid`): the
    document surface plus validity enforcement, reported
    as `valid` plus the list of errors (or Err for the
    `validated` form). Checked: root type matches the
    DOCTYPE name; every element/attribute declared;
    duplicate ELEMENT/NOTATION declarations; content
    models (EMPTY, ANY, mixed incl. duplicate mixed
    types, element content with sequence/choice/groups
    and `?`/`*`/`+`, character data refused in element
    content); `#REQUIRED` presence; `#FIXED` agreement;
    enumeration and NOTATION membership with notation
    declaration; ID name shape, uniqueness and one ID
    attribute per element type, ID default must be
    `#IMPLIED`/`#REQUIRED`; IDREF/IDREFS matching an ID
    (forward references allowed); NMTOKEN/NMTOKENS shape;
    ENTITY/ENTITIES naming a declared unparsed entity
    (none can exist here, see remainders); default-value
    legality (enumeration/notation membership,
    NMTOKEN/NMTOKENS/IDREF/IDREFS shape, ENTITY default). Tokenized attribute values
    are normalised in the tree (trim/collapse), as expat
    does. An external subset or a missing DOCTYPE makes
    validity unestablishable without fetching, reported
    as invalid with that named, never guessed.
  - *Parameter entities* (`xml_parse_dtd_pe`/`_limited`,
    and inside the validating surface): an internal
    parameter entity (`<!ENTITY % name "value">`) may be
    referenced where markup declarations can occur; its
    replacement text is parsed as declarations (so it can
    supply ENTITY/ATTLIST/ELEMENT/NOTATION declarations,
    comments, PIs) and charged exactly, by its
    materialised bytes per reference, against
    `max_expanded` together with general-entity expansion
    and applied defaults. First declaration wins; a
    parameter entity must be declared before use. The
    internal-subset well-formedness rule is enforced: a
    parameter-entity reference within a markup declaration
    (including inside an entity value) is refused, so
    parameter entities cannot nest or recurse here.
    External parameter entities, external general
    entities and conditional sections are refused and
    nothing is fetched; an external DTD subset may be
    declared and is recorded in `XmlDoctypeInfo`, never
    fetched, as before. An undeclared parameter entity is
    refused (it could only come from the unfetched
    external subset).
  - *Exact charging for the older parsers*
    (`xml_parse_dtd_exact`/`_limited`,
    `xml_parse_dtd_markup_exact`/`_limited`): the older
    semantics preserved (text-only entities with
    ELEMENT/ATTLIST/NOTATION skipped unvalidated, resp.
    markup entities with declarations validated; neither
    applies defaults; both refuse parameter entities),
    with exact expansion charging reported as
    `expanded_bytes` instead of stored-byte charging. For
    the text form the charge is the decoded bytes entity
    references insert into text and attribute values,
    nested references charged once for their final bytes,
    measured with memoised saturating sizes before
    expanding; for the markup form it is the document
    charge without the defaults part.

## Classification per unit

- **(1) complete here**: toml, xml — every remainder named
  in closure23-d for these units is closed, with the
  honest remainders below. This does not close stage 9 as
  a whole, and spec chapters remain 0/31 in the documents'
  full sense.
- **(2) complete except device proof**: none in this track.
- **(3) remainders closable here, named**:
  - toml: a cap remains wherever a result is materialised,
    now caller-chosen up to the stated ceilings (digit
    caps 100000000, byte caps 100000000, exponent digits
    1000000, step caps 100000000); work and memory follow
    the cap actually used, and digit-string arithmetic is
    quadratic in the size, so a cap near the ceiling is a
    caller decision, not a practical default.
    `to_string_base`/`from_string_base`/`bit_length`/
    `bit_count` have no cap (their input is already
    materialised and the output is proportional to it).
  - xml: deterministic (1-unambiguous) content models are
    not checked — an ambiguous model is accepted and
    matched; `xml:space`/`xml:lang`/`xml:id` special
    attribute rules and standalone-declaration consistency
    with an external subset are not enforced; ENTITY/
    ENTITIES attribute validity can never be satisfied
    because unparsed (external) entities are refused and
    nothing is fetched, so a document needing its external
    subset cannot be fully processed or validated here;
    each declared ATTLIST default must still fit
    `max_expanded` on its own, since resolving it
    materialises it; declaration whitespace grammar is as
    lenient as the older surfaces (the tokeniser skips
    whitespace the grammar would require).
