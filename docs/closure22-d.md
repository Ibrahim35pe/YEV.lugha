# YEV closure batch 22 track D — stage 9 format-unit tails (2026-12-26, local only)

Scope: stage 9 only, the format units encoding / hash /
random / decimal / url / toml / xml / ini, closing the
remainders named in `docs/closure21-c.md` section (3).
Additions only — appended surfaces in the existing std units,
no new units, blocked tracks untouched, nothing pushed.
Every strict entry point keeps its exact previous behaviour
(`decimalx_parse` still rejects `sNaN`, `xml_parse` still
rejects every internal subset, `xml_parse_dtd` still rejects
markup-bearing entities, the fixed-length hash registry and
its weak-hash gate are unchanged); each closure is an explicit
opt-in surface.

Verification: `scripts/check_closure22_d.py` — 265 checks
against independent oracles (Python `decimal` with traps
disabled, Python `int`, `hashlib`, `base64`/`base32`/`hex`,
`configparser`, ElementTree/expat, and Node's WHATWG `URL`
for the URL table, re-verified live when Node is present).
Outside trial: `examples/closure22_d.yev`. Regression:
`scripts/check_closure21_c.py` still passes 145/145;
`scripts/check_closure_stage9.py` fails identically on the
untouched head (a registry dev-dependency lookup, unrelated
to these units), pre-existing and not caused by this track.
`cargo test` 132/132, `cargo fmt --check` clean, clippy
warnings pre-existing (no Rust changes in this track).

## What was closed here

- **decimal — quantize/fma/logb, rounding-mode add, sNaN.**
  `decimalx_quantize` (Infinity → NaN, signed-zero results
  keep their sign), `decimalx_fma` (exact finite, GDA
  specials), `decimalx_logb`, and `decimalx_add_mode` /
  `decimalx_sub_mode`, where `ROUND_FLOOR` gives the
  (−0)+(+0) = −0 exception. Signalling NaN is represented
  (kind 3, payload digits canonicalised like Python) through
  `decimalx_parse_extended` / `decimalx_snan_payload`;
  arithmetic on this surface quiets it keeping sign+payload,
  and `decimalx_quieten` does so explicitly.
- **toml — bigint arithmetic.** `toml_bigint_add/sub/mul/
  div/mod/divmod/pow/gcd/neg/abs` on integer/bigint values,
  exact digit-string arithmetic at any size, Python floor
  division semantics, results always canonical `TOML_BIGINT`.
- **xml — markup entities + DTD declaration validation.**
  `xml_parse_dtd_markup` parses an internal entity's
  replacement text as content (nested entities, comments/
  CDATA/PIs inside replacement text, references inside
  comments/CDATA/PIs left alone), under the same budget,
  cycle and no-fetch rules: external and parameter entities
  refused, expansion charged per use. A literal `<` in an
  entity used in an attribute value is refused, while a `<`
  from a character reference is a plain character (expat
  parity). ELEMENT / ATTLIST / NOTATION declarations are
  validated grammatically (contentspecs incl. `#PCDATA`
  mixed content and consistent separators, attribute types
  incl. enumerations and `NOTATION (...)`, defaults,
  SYSTEM/PUBLIC notation forms) instead of skipped;
  `xml_validate_dtd_declaration` exposes that check directly.
- **hash — SHAKE + keyed BLAKE2 registry.** `hash_xof_info` /
  `hash_xof_digest_by_name` / `hash_xof_hex_by_name` for
  SHAKE128/256 with explicit output length, byte-list SHAKE
  forms, and `hash_keyed_info` /
  `hash_keyed_digest_by_name` / `hash_keyed_hex_by_name`
  for keyed/variable-length BLAKE2b/BLAKE2s with key and
  digest-size validation (hashlib parity).
- **url — fuller WHATWG.** `url_whatwg_parse` /
  `url_whatwg_to_string` / `url_whatwg_parse_string` for
  absolute URLs: opaque hosts for non-special schemes (case
  preserved, forbidden host code points refused), credentials
  (last `@`, first `:`, userinfo encode set, empty password
  dropped), file URLs (`localhost` folds to empty, drive
  letters `c:`/`c|`, credentials/ports refused), special-
  scheme slash/backslash leniency, default-port removal,
  percent-decoded special hosts, dot-segment removal
  including `%2e` forms, opaque paths, and the WHATWG
  percent-encode sets (C0, fragment, query, special-query,
  path, userinfo, component, form-urlencoded, opaque-host)
  via `url_whatwg_percent_encode`.
- **ini — options continuation + allow_no_value writer.**
  `ini_parse_with_options_full` adds configparser
  continuation lines (blank lines inside a value, comments
  do not break it) under the delimiter/comment/inline-comment
  options and records which entries had no value;
  `ini_format_options_doc` writes those back as bare keys
  while empty values keep their delimiter, and
  `ini_options_doc_get` / `ini_options_doc_has_no_value`
  tell bare from empty. A continuation after a bare key is
  refused (configparser crashes on it).
- **random — shuffle rollback by pre-draw.**
  `rng_secure_shuffle_ints_atomic` /
  `rng_secure_shuffle_strings_atomic` pre-draw every
  Fisher-Yates index before swapping, so an OS failure
  leaves the list untouched; copying forms
  `rng_secure_shuffled_ints/strings` return `None` on
  failure with the input never modified.
- **encoding — streaming/chunked codecs.**
  `EncodingEncoder` / `EncodingDecoder` state for base64,
  base64url, base32, base32hex, hex, Z85 and Crockford:
  arbitrary chunk boundaries, only complete groups emitted
  per update, padded tail at finish, Crockford bit-stream
  state with canonical-final-symbol enforcement, data after
  a padded group refused, dead stream after finish/error.
  Concatenated chunked output equals the one-shot encoding.

## Classification per unit

- **(1) complete here**: encoding, hash, random, decimal,
  url, toml, xml, ini — every remainder named in closure21-c
  for these units is closed, with the honest remainders
  below. This does not close stage 9 as a whole, and spec
  chapters remain 0/31 in the documents' full sense.
- **(2) complete except device proof**: none in this track.
  (The atomic shuffle's failure path cannot be forced here
  without an OS that refuses getrandom; the pre-draw
  structure is what guarantees the untouched list, and
  on-phone behaviour belongs to the final phone stage.)
- **(3) remainders closable here, named**:
  - decimal: the pre-22 DecimalX operations
    (`decimalx_add`, `decimalx_compare_total`, …) do not
    recognise kind-3 sNaN — use the closure22 surfaces or
    `decimalx_quieten` first; finite/Infinity is still a
    signed zero with exponent 0 (Python's is
    context-dependent).
  - toml: bigint `pow` exponent capped at 10000; no
    modular-inverse/shift surface (arithmetic proper is
    complete).
  - xml: no external DTD subset (by design — nothing is
    fetched); ATTLIST defaults are validated, not applied
    to the tree; entity expansion charges stored-value
    bytes per expansion, bounding but not exactly equalling
    output size.
  - hash: keyed registry covers BLAKE2 only (the only keyed
    hashes in the unit); SHAKE output capped at 1 MiB as
    before.
  - url: absolute URLs only (relative resolution stays
    `url_resolve`); IPv6 literals are validated and kept as
    written, not re-compressed to canonical form; no
    base-URL WHATWG resolution state machine.
  - ini: a continuation after a bare key is refused rather
    than modelled; the older `ini_parse_with_options` /
    `ini_format_with_options` keep their exact previous
    behaviour (no continuation, bare stored as empty).
  - random: the original `rng_secure_shuffle_ints` still
    swaps as it draws (documented discard-on-false); the
    atomic forms are the rollback-safe surface.
  - encoding: streaming covers the block encodings above;
    base85/ascii85/quoted-printable have no streaming form.
