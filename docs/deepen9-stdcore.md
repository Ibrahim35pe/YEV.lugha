# Deepen wave 9 — std core remaining (track 5)

Units: `math`, `encoding`, `csv`, `hash`, `random`, `decimal`, `url`,
`toml`, `xml`, `ini`. Method follows wave 8: probe each unit against an
independent Python reference (`math`, `base64`, `csv`, `hashlib`/`hmac`,
`decimal`, `urllib`, `tomllib`, `xml.etree`, `configparser`) with edge
cases (rounding modes, overflow, invalid-input rejection, Unicode,
empty/huge inputs), fix real defects, additions only, declare criteria
and classify honestly.

Verification: `scripts/check_deepen9_stdcore.py` builds one YEV program
importing all ten units (plus `text`), prints `REF key=value` lines, and
compares them in Python against the references above — **1022 REF
comparisons, all passing** — plus in-program assertions and an
outside-developer trial (CSV table with Arabic items → decimal total/tax
→ SHA-256 receipt → URL host). Existing suites for touched units were
re-run (see end).

## Criteria per unit and classification

### std/math.yev — complete to declared criteria

Criteria: integer helpers exact over the full Int range (gcd/lcm with
overflow reported, comb/perm/factorial exact or `None`, deterministic
primality for all Int, modular arithmetic with negative operands);
float functions within a few ulp of libm on the probed domain, IEEE
edge behavior (infinities, signed zeros, NaN propagation) matching
Python `math`; `fmod`/`remainder` exact.

Defects found and fixed:

- `atan_float` returned 0 for |x| ≥ ~1e154 (`t*t` overflow); reciprocal
  form for large |x|.
- `atan2_float(inf, ±inf)` returned NaN; now π/4 and 3π/4; signed-zero
  quadrants per IEEE.
- `sin/cos` range reduction lost ~4e-11 at 1e6 and was grossly wrong at
  1e15; Dekker two-product Cody–Waite now matches libm exactly on probed
  values up to 1e15. Accuracy is declared to ~1e16; beyond that it
  degrades gracefully (no Payne–Hanek).
- `asin/acos` endpoint cancellation; `(1-x)(1+x)` form.
- `sinh/tanh` catastrophic cancellation for negative x; sign symmetry.
- `log1p` series inaccurate at |x| = 0.5; threshold lowered to 0.25.
- `math_mul_mod` wrong for negative operands; `math_add_mod`/`mul_mod`
  aborted on modulus 0 (now return 0, documented — the return type
  cannot signal an error; `mod_pow`/`mod_inv` return `None` there).
- `is_prime` was trial division (timed out on the largest 63-bit prime);
  deterministic Miller–Rabin (Sinclair bases, exact below 2^64).
- `trunc_float`/`ceil_float` lost negative zero; `copysign_float` added
  (its own signed-zero magnitude bug was caught by the check).

Additions: `math_is_inf`, `math_is_finite`, `copysign_float`,
`fmod_float`, `remainder_float`, `log_float(x, base)`, `powf_float`
(IEEE edge cases; general case `exp(y·ln|x|)`), `gamma_float`,
`lgamma_float` (Lanczos + Stirling for x ≥ 20; ~1e-13 relative, not
correctly rounded), `erf_float`, `erfc_float` (incomplete-gamma
series/continued fraction).

Remaining gaps: transcendentals are few-ulp, not correctly rounded;
`powf_float` accuracy degrades for large exponents; no complex math,
arbitrary precision, or wider special-function library.

### std/decimal.yev — complete to declared criteria

Criteria: exact add/sub/mul; division/sqrt/negative pow to a declared
significant-digit precision; all eight Python rounding modes at
quantize; parse/format round-trip; `decimal_to_float` correctly rounded
(matches `float(Decimal)` bit-for-bit on probed values including the
largest double and subnormals).

Defects found and fixed:

- `decimal_to_float` was approximate (largest double came back wrong);
  now exact via `text_decimal_to_float` with sticky-bit truncation.
- `decimal_sqrt(0.00)` returned `0`; now `0.0` (exponent halving like
  Python).
- `decimal_pow_int` aborted on exponent `INT_MIN`; now `None`.
- Missing rounding modes `ROUND_HALF_DOWN` and `ROUND_05UP`; added
  (constants 6 and 7).

Additions: `decimal_floor_div` / `decimal_mod` (true floor semantics,
like Python `int //`/`%`; note Python `Decimal //` truncates —
`decimal_rem` matches that), `decimal_to_integral`, `decimal_scaleb`
(exponent shift saturates at ±1,000,000), `decimal_copy_sign`.

Remaining gaps: finite values only (Infinity/NaN rejected); no context
precision (explicit precision arguments instead); no negative zero;
plain `decimal_to_string` never switches to scientific notation
(`decimal_to_scientific` exists); underscores rejected in literals;
exponent/division-precision/pow-exponent caps documented in the unit;
no exp/ln/log10/fma.

### std/encoding.yev — complete to declared criteria

Criteria: base64/base64url/base32/hex/base58/percent encode-decode
byte-exact vs Python for empty, short, all-256-bytes, Arabic UTF-8, and
random inputs; strict decoders reject non-canonical padding, non-zero
pad bits, and invalid characters; UTF-8 validation strict.

No correctness defect was confirmed in the existing paths. Additions:
base32hex (strict, same policy), MIME base64 (76-column CRLF encode,
whitespace-tolerant decode), `utf8_decode_lossy` (maximal-subpart
U+FFFD replacement, matches Python `errors="replace"` on probed cases),
UTF-16 units + LE/BE byte forms (strict lone-surrogate rejection; no
BOM written or expected, matching Python `utf-16-le/be`).

Remaining gaps: strict decoders reject whitespace where some Python
decoders are lenient (MIME decode is the tolerant path); no
base85/ascii85 or quoted-printable; base58 is quadratic-ish on huge
inputs.

### std/hash.yev — complete to declared criteria

Criteria: digests byte-exact vs `hashlib` for empty/short/block-boundary
(55/56/64/119/120 bytes)/1000-byte/Arabic messages; HMAC vs `hmac`;
PBKDF2 vs `hashlib.pbkdf2_hmac`; HKDF vs an independent Python
implementation; checksums vs `binascii`/`zlib`.

Defects found and fixed: 32-bit helpers mishandled negative/out-of-range
inputs (`hash_and32(-1, 255)` returned 0, `hash_xor32(-1, 0)` returned
1, `hash_not32(2^32)` returned −1); all now mask to 32 bits, with
documented shift/rotate count semantics.

Additions: SHA-224, SHA3-256 (Keccak-f1600), incremental SHA-256
(`Sha256` state, update/final/clone, non-consuming final), HMAC-SHA512
and HMAC-SHA384 hex, byte-list variants (`sha1/sha512/sha384_digest_bytes`,
`adler32_bytes`, `fnv1a_32_bytes`).

Remaining gaps: SHA-1 is interoperability-only (collision-broken); no
SHA-512/224, SHA-512/256, other SHA3 sizes, SHAKE, BLAKE2, MD5, or
scrypt/argon2; incremental API for SHA-256 only; constant-time equality
is source-level best effort, not a side-channel guarantee.

### std/url.yev — complete to declared criteria

Criteria: RFC 3986 parse/serialize/resolve/normalize; components match
`urllib.parse` on probed URLs; RFC 3986 §5.4 resolution examples match
`urljoin`; invalid input rejected (bad characters per component, bad
percent escapes, malformed IPv6 literals); normalization removes dot
segments including percent-encoded forms.

Defects found and fixed:

- Empty userinfo was lost (`http://@example.com/` serialized without
  `@`); `Url` gained a `has_userinfo` field. Compatibility note:
  external struct literals constructing `Url` directly need the new
  field; none exist in this repo.
- Invalid characters accepted (`http://example.com/<x>`); per-component
  RFC 3986 character validation added. Bytes ≥ 128 remain accepted as
  IRI text, kept as written.
- IPv6 validation accepted 9 groups, `[12345::]`, and
  `[::ffff:999.1.1.1]`; full validation now (group count, one `::`,
  IPv4 tail rules, RFC 6874 zone IDs).
- Normalization kept `%2e%2e` dot segments and encoded host characters;
  percent-normalization now runs before dot-segment removal and on the
  host. `%2F` stays encoded.
- Header claimed exact round-trip for every accepted URL; port leading
  zeros are canonicalized (`:080` → `:80`) — claim corrected.

Additions: `url_username`, `url_password`, `url_query_set`,
`url_query_remove`, punycode encode/decode and `url_host_to_ascii`
(label conversion only; not full UTS46 nameprep/bidi processing).

Remaining gaps: hostnames are not fully validated as DNS names; no
WHATWG parser behavior (backslash handling, special schemes, opaque
paths/origins); non-ASCII is kept as written rather than
percent-encoded on parse.

### std/csv.yev — complete to declared criteria

Criteria: parse/format byte-exact vs Python `csv` on probed documents
(quoted fields, embedded commas/quotes/newlines, CRLF, BOM, Arabic,
empty fields); invalid documents rejected; header-table access.

Defect found and fixed: `csv_parse_line` silently returned only the
first record of multi-record input; now returns `Err` (a quoted field
containing newlines is still one record).

Additions: quoting modes (`CSV_QUOTE_MINIMAL/ALL/NONNUMERIC/NONE` with
`csv_format_quoting`; `QUOTE_NONE` errors on fields needing quotes) and
`csv_format_crlf`.

Remaining gaps/divergences: a blank line parses as one empty field,
where Python yields an empty row (kept deliberately: zero-field rows
cannot be formatted, so this preserves round-trip); delimiter is a
single byte; no custom quotechar/escapechar or `DictReader`
restkey/restval; header table is stricter than `DictReader`
(empty/duplicate headers and ragged rows are errors); sniffer covers
comma/semicolon/tab/pipe only.

### std/toml.yev — complete to declared criteria (TOML 1.0)

Criteria: documents parse and re-serialize so `tomllib` reads back the
same structure (exact floats, arrays/inline tables, dotted keys, arrays
of tables, multi-line strings, datetimes, quoted/empty keys); invalid
documents rejected, cross-checked against `tomllib`.

Defects found and fixed:

- Float parsing was place-value accumulation, off by an ulp (`0.3`
  became `0.30000000000000004`); now correctly rounded via
  `text_decimal_to_float`, overflow to Infinity like `tomllib`.
- Float serialization truncated (`1.7976931348623157e308` became
  `1.797693e308`); now shortest round-trip form.
- Multi-line string line-ending backslash ate `#`-comment-looking
  content; now trims whitespace/newlines only.
- Year `0000` accepted; now rejected. Control characters in comments
  rejected in all contexts.

Additions: `toml_table_remove`, `toml_len`, `toml_array_get`.

Remaining gaps: TOML 1.0 scope (no 1.1 features); datetimes keep source
text, not structured values; integers must fit in Int; nesting capped
at 128; serializer canonicalizes layout (comments/formatting not
preserved); `toml_stringify` is total, so builder-created invalid
datetime text can be emitted raw.

### std/xml.yev — complete to declared criteria

Criteria: documents parse and serialize so ElementTree reads back the
same tree/text; invalid documents rejected (mismatched tags, bad
entities, control characters, reserved PI target, malformed
declaration); comments/PIs/CDATA preserved as nodes.

Defects found and fixed: accepted `<?Xml …?>` (reserved target in any
case), `<?xml garbage?>` (declaration not grammar-validated; now
version/encoding/standalone grammar enforced, version must be `1.` plus
digits), colon misuse in names (`<a:b:c/>`, `<:a/>`), and literal NUL in
comments/CDATA/PI data; literal DEL (a valid XML character) was wrongly
rejected in text.

Additions: `xml_remove_attr`, `xml_find_path` (ElementTree-style subset:
`/` steps, `//` descendant, `*`, `[@attr='value']`, `[n]`),
`xml_serialize_checked` (validating serializer; `xml_serialize` remains
total), `xml_serialize_pretty` (indents element-only content; mixed
content stays inline so text is never altered).

Remaining gaps/divergences: namespaces are not resolved (`ns:tag` is a
name with one colon); DOCTYPE internal subset/DTD entities rejected by
design, external DTD never fetched; declaration encoding is validated
grammatically but not transcoded (input treated as UTF-8 bytes);
`version="2.0"` is rejected, diverging from ElementTree's leniency;
invalid UTF-8 bytes in text may pass in some paths (byte-string model);
find-path is not XPath.

### std/ini.yev — complete to declared criteria

Criteria: documents format so `configparser` reads back the same
sections/options/raw values; interpolation (basic and extended) matches
configparser semantics on probed cases; invalid documents rejected;
typed getters exact.

Defects found and fixed:

- `ini_parse_float_text("0.3")` off by an ulp; now correctly rounded,
  overflow to Infinity like Python `float`.
- Python-style underscores rejected; `1_000` and `1_0.5` now parse
  (single underscores between digits only).
- Builder could create keys/values that do not round-trip through
  format/parse (keys starting with `;`, `#`, `[`; values with
  leading/trailing whitespace); `ini_set` now rejects those.

Additions: `ini_add_section`, `ini_merge`, ExtendedInterpolation
(`${name}`, `${section:name}`, `$$`, depth cap 10).

Remaining gaps: keys lowercased ASCII-only (configparser lowercases
Unicode); interpolation errors return `None` instead of raising;
canonical format does not preserve comments/spacing; no configparser
options surface (custom delimiters/comment prefixes/`allow_no_value`).

### std/random.yev — complete to declared criteria

Criteria: deterministic seeded sequences; unbiased bounded ranges over
the full Int span; 53-bit `rng_float01` granularity like Python
`random.random()`; distribution means/variances within statistical
tolerance over 20,000 seeded samples (normal, exponential, triangular,
Poisson, binomial, gamma, Weibull, lognormal, Pareto, geometric).

Defects found and fixed:

- `rng_range(rng, INT_MIN, INT_MAX)` aborted on width overflow; wide
  ranges (> 2^32) used a biased modulo fallback. Both now use unbiased
  64-bit rejection sampling; narrow ranges keep the previous 32-bit
  path and sequence behavior.
- `rng_range_inclusive(…, INT_MAX)` never returned the endpoint; now
  reachable, and the full inclusive Int range returns raw output.
- `rng_float01` had 32 bits of randomness; now 53 bits. This changes
  seeded float/distribution sequences from earlier versions.
- `rng_float_range(inf, inf)` returned NaN; equal bounds return the
  bound, overflowed spans interpolate from both ends.
- `rng_poisson(1e300)` aborted on conversion overflow; now saturates at
  `INT_MAX` (binomial approximation likewise clamped).

Additions: `rng_lognormal`, `rng_weibull`, `rng_pareto`, `rng_gamma`
(Marsaglia–Tsang including alpha < 1), `rng_choices_ints`,
`rng_sample_strings`, `rng_weighted_choice_float`.

Remaining gaps: xorshift64 is **not cryptographically secure** — UUIDs,
hex, and bytes from it must not be used as secrets/tokens;
`rng_from_time` has millisecond resolution; Poisson above 30 and
binomial above 10000 use normal approximations; no seed-from-string or
state-serialization API.

## Existing checks re-run

- `scripts/check_deepen9_stdcore.py` — PASSED (1022 REF comparisons).
- `scripts/check_auto.py` — PASSED after updating one stale expectation
  in `tests/auto_std/01_decimal.yev` (`sqrt(0.00)` is `0.0`, not `0` —
  the defect fix above); auto_std: 385 YEV checks + 112 Python
  reference checks.
- `scripts/check_auto2.py` — PASSED (includes auto2_std INI tests).
- `scripts/check_deep.py` — PASSED.
- `scripts/check_quality.py` — PASSED.
- `scripts/check_engines5.py` — PASSED (all-std coexistence, 80 modules;
  covers the new `text.yev` imports from decimal/toml/ini).
- `scripts/check_engines6.py` — PASSED (all-std coexistence, 77 REF).
- `scripts/check_deepen8_stdcore.py` — PASSED (1221 REF comparisons;
  wave-8 units unregressed).
