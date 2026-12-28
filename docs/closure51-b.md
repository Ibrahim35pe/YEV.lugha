# Closure 51-b — std libraries completeness/quality

Scope: 118 std units, audit areas deliberately different from
batch49-b (glob/ini/validation/url/datetime/markdown) and
batch50-b (observability/animation/resource/audio/vision/ai).
Method: differential probes against Python oracles
(base64/quopri/decimal/unicodedata/re/difflib/gzip/zlib) and
known vectors — RFC 8785 JCS, RFC 5321 mailboxes, RFC 6455
close codes, RFC 6265bis SameSite, Windows extraction names,
OLC plus codes, UTM zone exceptions, MQTT topic rules, CLDR
plurals — over encoding, decimal, geo, json, yaml, toml,
xml, csv, localization, math, regex, template, diff, sort,
websocket, smtp, http, zip, net, mqtt, dns, text, maps and
media. Each candidate was verified in code and by running
it before any fix. Additions only, no new units, no app,
no push.

## Fixed (5 libraries)

1. **websocket** — close code 1004 is reserved (RFC 6455
   §7.4) but `ws_close_code_valid` / `ws_close_payload`
   accepted it as sendable, and `ws_decode_frame` accepted
   close frames carrying 1004 or 1015, or a reason that is
   not valid UTF-8. All are frame errors now
   (`reserved close code` / `close reason is not valid
   UTF-8`); `ws_close_payload` refuses a non-UTF-8 reason
   and truncates a long reason on a character boundary
   (a 200-byte Arabic reason previously cut mid-letter).
   One shared `ws_close_code_wire_valid` backs all three.
2. **zip** — `zip_validate_entry_name` called `C:/evil.txt`
   a safe relative name; on Windows extraction that is an
   absolute path (likewise drive-relative `c:evil.txt`).
   Reserved device names (`CON`, `dir/nul.txt`, `com1`,
   any extension) and components Windows silently strips
   (`evil.txt `, `dir./file`) are also rejected now;
   `console.txt` / `com10.txt` / normal names stay valid.
3. **http** — `http_set_cookie` emitted `SameSite=None`
   without `Secure`, a cookie browsers reject outright
   (RFC 6265bis). `None` now always emits `Secure` too;
   `Lax`/`Strict` output is unchanged.
4. **smtp** — `smtp_validate_address` rejected two RFC 5321
   mailbox forms: the quoted-string local part
   (`"a@b"@example.com`, spaces and quoted-pairs included,
   ≤64 octets) and address literals (`user@[127.0.0.1]`,
   `user@[IPv6:2001:db8::1]`, `::ffff:192.0.2.1` tail).
   Leading-zero IPv4 octets, bad compression
   (`2001:db8:::1`), zone ids and mixed atom/quoted local
   parts stay rejected. `smtp_extract_address` is now
   quote-aware, so `Name <"a>b"@example.com>` extracts
   correctly, and `smtp_path` carries both new forms.
5. **json** — no RFC 8785 (JCS) canonical form existed for
   signing/hash interop; `json_canonical` is bytewise-keyed
   with this library's own number form (astral keys sort
   after U+FB33, `0.000001` prints `1e-6`, `1e21` prints
   without `+`). New `json_canonical_jcs` /
   `json_canonical_jcs_checked`: keys sorted by UTF-16
   code units (the RFC 8785 §3.2.3 key example reproduces
   exactly, emoji before U+FB33), ECMAScript
   Number::toString numbers (`333333333.3333333`, `1e+30`,
   `0.000001`, `-0` → `0`, `5e-324`), minimal string
   escaping (DEL/non-ASCII raw). The checked form rejects
   a number with no finite double form instead of rounding
   it silently. `json_canonical` is unchanged.

Plus a stale doc line: regex full folding (closure18) had
superseded the "sharp s never matches SS" text in
`std/regex.yev` / `docs/std/regex.md` — verified
`(?i)straße` matches `STRASSE` — and both now say so.

## Audited, no defect found (documented semantics kept)

- **encoding / decimal / geo** — ascii85 (`z`, partial,
  overflow), base85, z85 (`HelloWorld`), Crockford,
  quoted-printable (trailing tab, soft breaks, 75-column),
  form/url encoding, lossy UTF-8 replacement lengths and
  UTF-16 surrogate handling all matched Python; decimal
  rem/mod/floor-div signs matched, and negative-zero /
  underscore rejection are documented differences; UTM
  Norway/Svalbard zone exceptions, DMS rounding carry
  (`1.9999999` → `2°00'00.00"N`), geohash
  encode/neighbours (pole/antimeridian wrap) matched.
- **yaml / toml / xml / csv / localization / math** —
  YAML 1.2 core resolution (`yes`/`on` strings, `0o17`,
  `.inf`), anchors/merge keys, block scalars, duplicate
  keys; TOML datetimes, radix integers, duplicate/dotted
  redefinition; XML CRLF and attribute-value
  normalisation, character references, CDATA (DOCTYPE
  internal subset is the explicit `xml_parse_dtd` path);
  CSV quoting modes; Arabic/Russian CLDR plural
  categories, currency exponents (JPY 0, KWD 3); gamma,
  erf, remainder/fmod signs, cbrt of negatives.
- **regex / template / diff / sort** — leftmost-longest is
  the documented default (lazy quantifiers order captures;
  `regex_compile_first` is the Perl form), class
  intersection/subtraction, `\p{Greek}`, `\X` graphemes,
  backreference/lookaround rejection by design; template
  escaping/filters/loop variables/whitespace control
  matched Jinja semantics on the probed set; unified diff
  hunks matched difflib; total-order float sort puts the
  x86 `-NaN` first, which is correct IEEE totalOrder.
- **http / net / mqtt / dns** — range suffix/clamp/
  unsatisfiable, Accept specificity (`q=0` exact beats
  `text/*`), weak ETag comparison, quoted cookies; IPv6
  canonicalisation incl. mapped form, leading-zero IPv4
  rejection; MQTT `#` parent match and `$SYS` wildcard
  exclusion; DNS label rules.
- **text / maps / media** — NFC/NFD/NFKC, casefold
  (ß/Σ/İ), grapheme clusters (family ZWJ, flags, keycap,
  CRLF, Indic conjuncts), word/sentence segmentation;
  plus-code encode/shorten/recover against the Google
  example (`8FVC9G8F+6X`), tile/quadkey/polyline known
  values; gzip multi-member + filename + CRC/ISIZE
  rejection, zlib Adler rejection.
- **Remaining units**: examples and doc pages exist for
  118/118 (checked). This pass did not re-probe every
  protocol state machine behaviourally.

## Honest limits

- JCS numbers are IEEE doubles by definition: an exact
  bigint inside double range rounds to the double every
  other JCS implementation would produce
  (`123456789012345678901234567890` →
  `1.2345678901234568e+29`); only a value with no finite
  double form is an error in the checked variant.
- SMTP still has no SMTPUTF8/IDN addresses, no obsolete
  forms (mixed atom/quoted local parts, route addresses),
  and no general `[tag:content]` literals beyond IPv4 /
  `IPv6:`.
- ZIP names containing a colon elsewhere (`a:b.txt`, an
  NTFS alternate-data-stream spelling) are still accepted;
  only the drive prefix is rejected, to keep Unix-legal
  names readable.
- WebSocket text-frame UTF-8 is still validated at the
  reassembled-message layer (existing design), not per
  frame; only the close reason is checked in the frame
  decoder, where the whole reason is present.
- HTTP qvalue parsing stays lenient (`q=0.1234` truncates
  to 123 milli, `q=1.5` clamps), as its comment declares.

## Verify

`python3 scripts/check_closure51_b.py` — static checks plus
a probe asserting the five fixes with exact output
(39 lines), 0 failures (yevc from `../yev/target/release`,
std imported from this worktree; the compiler is unchanged
by this pass). The six touched units' examples
(websocket/zip/http/smtp/json/regex) run clean. Existing
suites: `tests/auto_pkg/auto_pkg_test.yev` 113/113 and
`tests/auto2_pkg/auto2_pkg_test.yev` 169/169, both
"ALL CHECKS PASSED".
