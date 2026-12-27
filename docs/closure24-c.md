# YEV closure batch 24 track C — xml/toml format units (2026-12-27, local only)

Scope: the remainders named in `docs/closure23r2-d.md` for
xml and toml, plus a brief audit of url/ini/random/
encoding. Additions only — appended opt-in surfaces in the
existing std units (plus the small mode-4 hooks they need
in the r2 core), no new units, blocked tracks untouched,
nothing pushed. Every older entry point keeps its exact
previous behaviour (`xml_parse` still rejects every
internal subset, `xml_parse_dtd_validate` still refuses
unparsed entities, keeps lenient declaration whitespace,
accepts ambiguous content models and materialises every
ATTLIST default against `max_expanded`; the toml `*_ext` /
`*_capped` ceilings are unchanged), with one named bug
fix: an XML declaration with `standalone` but no
`encoding` (`<?xml version="1.0" standalone="yes"?>`) was
wrongly rejected as malformed by every surface; it now
parses, as the grammar requires.

Verification: `scripts/check_closure24_c.py` — 191
checks against independent oracles (libxml2 via lxml for
deterministic content models, xml:id, unparsed entities
and declaration whitespace; the XML 1.0 / xml:id
specification where libxml2 is lenient — xml:space
declaration type and xml:lang value grammar; Python `int`
for streamed/raised toml caps; urllib/configparser/
base64 spot checks for the audit units). Outside trial:
`examples/closure24_c.yev`. Regression:
`scripts/check_closure23r2_d.py` 329/329 and
`scripts/check_closure23_d.py` 138/138 still pass;
`cargo fmt --check` clean, `cargo clippy --release
--all-targets` finishes with the pre-existing warnings
only, `cargo test --release` 144/144 (no Rust changes in
this track).

## Remainders before → after

- **xml** — before (closure23r2-d): deterministic
  (1-unambiguous) content models were not checked;
  `xml:space`/`xml:lang`/`xml:id` special rules and
  standalone consistency with an external subset were not
  enforced; ENTITY/ENTITIES validity could never be
  satisfied because unparsed entities were refused; each
  declared ATTLIST default had to fit `max_expanded` on
  its own; declaration whitespace grammar was lenient.
  After, on the new opt-in strict surface
  (`xml_parse_dtd_strict`/`_limited`,
  `xml_parse_dtd_strict_validated`/`_limited`,
  `xml_dtd_strict_validity_errors`,
  `xml_is_dtd_strict_valid`, plus
  `xml_declaration_info`, `xml_language_id_ok` and
  `xml_content_model_deterministic`):
  - *Deterministic content models*: Glushkov first/follow
    sets over the collected ELEMENT models; an ambiguous
    model (`((a,b)|(a,c))`, `(a*,a)`, …) is a validity
    error naming the element and the ambiguous particle,
    matching libxml2 on the checked table. Mixed-content
    duplicates were already validity errors.
  - *xml:space/lang/id*: an `xml:space` value must be
    `default` or `preserve` and its declaration, when
    present, an enumeration of only those values (XML 1.0
    §2.10; libxml2 accepts CDATA/extra values, this
    surface does not); an `xml:lang` value must be empty
    or a LanguageID (`[a-zA-Z]{1,8}(-[a-zA-Z0-9]{1,8})*`,
    libxml2 does not check it; no declaration-type
    constraint is imposed, as the spec imposes none);
    `xml:id` must be declared ID when declared, must not
    carry a default, its value must be an NCName, unique
    among all IDs (IDREFs can match it), it is
    tokenized-normalised, and an element type may not
    carry both `xml:id` and another ID attribute. The
    value rules apply even when the attribute is
    undeclared (which is itself a validity error). A
    NOTATION attribute declared for an EMPTY element is
    also a validity error here (found via the libxml2
    oracle; the older surface does not check it).
  - *Standalone vs external subset*: `xml_declaration_info`
    exposes version/encoding/standalone. On the strict
    surface, `standalone="yes"` together with an external
    DTD subset is a validity error naming that standalone
    consistency cannot be established without fetching
    the subset (its declarations could supply attribute
    defaults, entities or notations the document relies
    on); `standalone="yes"` with only an internal subset
    is consistent and valid. Nothing is fetched.
  - *ENTITY/ENTITIES*: unparsed entities may be declared
    (`<!ENTITY name SYSTEM "uri" NDATA notation>`, PUBLIC
    likewise, including via parameter entities) and are
    recorded, never fetched; ENTITY/ENTITIES attribute
    values and defaults must name declared unparsed
    entities, and the notation must be declared.
    Referencing an unparsed entity in content is an
    error, and parsed external entities are still
    refused — nothing is fetched, so a document needing
    its external subset still cannot be fully processed
    or validated here (declared, not hidden).
  - *Declaration whitespace grammar*: strict on the
    strict surface — whitespace is required where the
    grammar requires S (after the declaration keyword,
    between element/attribute names, types and defaults,
    after `NOTATION` before `(`, after `#FIXED`, around
    `SYSTEM`/`PUBLIC`/`NDATA`/`%`) and forbidden where
    the grammar allows none (before a quantifier, before
    the `*` of mixed content); a violation is a parse
    error, matching libxml2 on the checked table
    (including parameter-entity-supplied declarations).
  - *ATTLIST default materialisation*: a default is first
    measured exactly — memoised, saturating entity
    summaries that account for tokenized trim/collapse —
    before anything is materialised. A default past
    `max_expanded` that no element instance needs (the
    element type never occurs, or every instance carries
    the attribute and the default is not `#FIXED`) is
    deferred: the parse succeeds, nothing is charged, and
    default-value legality is decided from the exact size
    where that decides it (CDATA has no constraint; an
    enumeration/ENTITY default longer than every
    candidate cannot match), otherwise reported as not
    establishable past the cap rather than materialised
    or guessed. A needed default past the cap still fails
    with the expansion limit, and applied defaults are
    still charged per application. A tokenized default
    whose collapsed form fits is resolved by streaming
    expansion with summary pruning, so a huge run of
    entity-supplied spaces never materialises either
    (the older surface rejects that document).
- **toml** — before: caps remained wherever a result is
  materialised, caller-chosen up to the stated ceilings;
  `pow_mod_ext` capped the exponent at 1000000 digits.
  After: the exponent can be *streamed* with no cap at
  all (`toml_bigint_pow_mod_stream_new`/`_update`/
  `_finish`, decimal digit chunks, negative exponent
  chosen at init via the modular inverse; memory follows
  the modulus, work is one modular multiply chain per
  digit), `toml_bigint_pow_mod_text` takes the exponent
  as decimal text streamed the same way, and
  `toml_bigint_pow_mod_capped` raises the caller
  exponent-digit ceiling to 100000000. Byte conversions
  whose input/output is already materialised lose their
  cap: `toml_bigint_from_bytes_unbounded`,
  `toml_bigint_from_byte_string_unbounded` and
  `toml_bigint_to_bytes_minimal_unbounded` (the minimal
  length is derived from the value, so output is
  proportional to input). Declared precisely, not
  raised: the materialisation caps themselves
  (pow/shl/factorial/mul digit caps and `to_bytes`
  length, caller-chosen up to 100000000) remain, because
  the result is a materialised decimal string and the
  digit-string arithmetic is quadratic in its size — a
  higher ceiling would be a memory decision, not a
  soundness improvement; step caps
  (gcd/lcm/mod_inverse/isqrt up to 100000000) remain,
  actual steps being proportional to the input digit
  count, so the ceiling binds only a caller asking for
  more steps than the inputs can need.
- **url/ini/random/encoding audit** — brief re-audit
  against their oracles (urllib resolve, configparser
  DEFAULT visibility, Python base64, rng determinism/
  range) plus the closure23-e remainder list, which
  already named no closable remainder for these four
  units. No new closable tail found in this pass; the
  known by-design limits stand as documented in the unit
  headers (strict url parser does not IDNA-process host
  names, ini interpolation depth 10 matching
  configparser, xorshift64 is not cryptographic with
  `rng_secure_*` for that use, encoding is byte-string
  based). This was a spot audit, not a full surface
  re-verification; `scripts/check_closure23_e.py` remains
  their deep check.

## Classification per unit

- **(1) complete here**: toml, xml — every remainder
  named in closure23r2-d for these units is closed on
  the opt-in surfaces above, with the honest remainders
  below. This does not close stage 9 as a whole, and
  spec chapters remain 0/31 in the documents' full
  sense.
- **(2) complete except device proof**: none in this
  track.
- **(3) remainders closable here, named**:
  - xml: nothing is fetched, ever — parsed external
    entities, external parameter entities, conditional
    sections and the external DTD subset are refused or
    recorded-not-fetched, so a document that needs its
    external subset cannot be fully processed or
    validated here, and standalone consistency with an
    external subset is reported unestablishable rather
    than decided. A deferred ATTLIST default whose
    legality cannot be decided from its exact size
    (NMTOKEN(S)/IDREF(S)/ENTITIES shape past the cap) is
    reported unestablishable instead of materialised; a
    `#FIXED` default past the cap with an instance
    carrying the attribute still fails the parse instead
    of being compared by streaming. The strict rules
    live on the opt-in strict surface; the older
    surfaces keep their lenient behaviour by design.
  - toml: a cap remains wherever a result is
    materialised, caller-chosen up to the stated
    ceilings (digit/byte/step caps 100000000, exponent
    digits 100000000 in the capped form; the streamed
    exponent and the unbounded byte conversions have no
    cap); work and memory follow the cap actually used,
    and digit-string arithmetic is quadratic in the
    size, so a cap near the ceiling is a caller decision,
    not a practical default.
  - url/ini/random/encoding: no new remainder found in
    this brief audit; by-design limits as documented in
    their headers.
