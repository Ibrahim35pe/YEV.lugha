# Closure 52-b — std libraries completeness/quality

Scope: 118 std units, audit areas deliberately different
from batches 48–51 (gfx/mobile_ui text;
glob/ini/validation/url/datetime/markdown;
observability/animation/resource/audio/vision/ai;
websocket/zip/http/smtp/json). Method: differential
probes against Python oracles (hashlib/zlib, `ssl`
wildcard rules, `float()`) and known vectors (RFC 9000
varint/packet-number examples, semver.org precedence
chain, WCAG contrast values, IDNA/punycode examples,
SigV4 URI/query encoding, MQTT 5 shared subscriptions)
over hash, random, navigation, location, game, x509,
quic, io, files_share, kv, collections, contracts, core,
net_idna, accessibility, plugin, https, data, cloud,
mqtt5, contacts_calendar, server, testkit, proptest,
graphics3d and ml. Each candidate was verified in code
and by running it before any fix. Additions only, no new
units, no app, no push.

## Fixed (6 libraries, 3 defect classes)

1. **server** — `server_status_text` knew only 17 status
   codes, so the plain `server_format_response` emitted
   `HTTP/1.1 503 Status` (likewise 101/202/307/308/418/
   422/429/502/504…) while `server_format_response_full`
   said `Service Unavailable` for the same response, and
   `std/http.yev`'s `http_status_text` already had the
   full table. `server_status_text` now carries the full
   IANA reason-phrase table (RFC 9110 spellings: 413
   `Content Too Large`, 422 `Unprocessable Content`);
   unknown codes still return `Status`, and
   `server_status_text_full` is unchanged.
2. **random / testkit / proptest** — `rng_string`,
   `testkit_rng_string` and `prop_gen_string` picked a
   random *byte* of the caller's alphabet, so a non-ASCII
   alphabet produced invalid UTF-8: with alphabet `اب`,
   19 of 20 generated property strings were invalid, and
   `rng_string`/`testkit_rng_string` returned 8 stray
   bytes for length 8. All three now pick whole UTF-8
   characters (length counts characters); ASCII alphabets
   are byte-identical to before, including the draw
   sequence (pinned in the check: seed 7, `abc` →
   `bcaabbba`). `prop_shrink_string` likewise removed /
   replaced single bytes, so candidates and the reported
   counterexample could split a character; shrinking is
   character-based now, with ASCII step counts unchanged.
3. **graphics3d / ml** — the decimal-float parsers
   (`g3_parse_float` for OBJ, `ml_onnx_parse_float_string`
   for ONNX Cast-from-string) scaled by looping `exp`
   times: `1e999999999` hung the parser (~10⁹ iterations,
   and the exponent itself overflowed on many digits),
   `0e400` gave NaN (0 × ∞) and `5e-324` gave 0 (division
   by an infinite factor), where Python `float()` gives
   `inf`, `0.0` and the smallest subnormal
   `4.940656e-324`. The exponent is capped while reading,
   scaling runs in exact 1e22 chunks and stops at 0/∞;
   ordinary values are unchanged (`1.5e3` = 1500,
   `1e-3` = 0.001).

## Audited, no defect found (documented semantics kept)

- **hash / random** — crc32/crc32c/adler32 combine
  reproduced the concatenated checksum; MD5, SHA3-256,
  BLAKE2b/s matched hashlib. Weighted choice rejects
  zero/negative weights, triangular clamps an out-of-range
  mode, Poisson uses a normal approximation above λ=30.
- **navigation / location / game** — path normalisation
  (`%2e%2e`, `//`, trailing slash), query parsing
  (`+`, repeated keys, `eq=a=b`, fragment), `%2F` param
  decoding, optional/wildcard routes; great-circle
  midpoint across the antimeridian (179/−179 → −180),
  longitude normalisation; A* around a blocked centre
  and no corner-cutting through blocked diagonals.
- **x509 / quic / io / files_share / kv** — wildcard
  matching (one label, case-insensitive, partial
  wildcards and empty labels rejected; trailing-dot
  rejection matches Python `ssl`), RFC 9000 varint and
  packet-number examples, dotfile extension, absolute
  join, filename sanitisation (reserved names, bidi
  controls), MIME lookup/matching, kv escape round-trip
  and LRU/TTL cache (capacity ≤ 0 is the documented
  unbounded convention, closure50-b).
- **collections / contracts / core / data** — reversed
  Range is empty, Slice clamps, contract range
  width/clamp, `any_eq` NaN/−0/int-vs-float, schema
  length counted in codepoints.
- **net_idna / accessibility / plugin / https / cloud /
  mqtt5 / contacts_calendar** — punycode examples
  (münchen, bücher, 例え, مثال), non-transitional ß,
  bidi/underscore/reserved-hyphen rejection; WCAG
  contrast (black/white 21.000, #777777 4.478,
  #767676 4.542); semver.org precedence chain, caret/
  tilde/range/wildcard satisfaction, leading-zero
  rejection; docroot traversal (`..`, `%2e%2e`, `%2f`)
  refused; SigV4 URI encoding and canonical query
  sorting; `$share/<group>/…` validation; vCard escape
  and 75-octet UTF-8-safe folding.
- **Remaining units**: examples and doc pages exist for
  118/118 (checked). This pass did not re-probe every
  protocol state machine behaviourally.

## Honest limits

- The float parsers still accumulate the mantissa in a
  double, so a mantissa that itself overflows
  (hundreds of digits) with a large negative exponent
  can still yield inf/NaN instead of the finite value;
  correctly-rounded parsing (Eisel–Lemire) is not
  claimed. The same uncapped-exponent loop shape exists
  in `std/geo.yev`'s number scanner (audited in
  closure51-b, left for its own pass rather than widened
  here).
- `server_parse_request` stays the documented lenient
  parser (duplicate differing `Content-Length` and
  `Content-Length` + `Transfer-Encoding` are accepted
  there); the wire read path rejects those as a smuggling
  guard, as its comment states.
- Alphabet characters are codepoints, not grapheme
  clusters: a combining-mark alphabet can still generate
  a leading mark. That matches how the length was always
  counted for ASCII and is stated in the code.

## Verify

`python3 scripts/check_closure52_b.py` — static checks
plus a probe asserting the three fixes with exact output
(21 lines), 0 failures (yevc from `../yev/target/release`,
std imported from this worktree; the compiler is unchanged
by this pass). The six touched units' examples
(server/random/testkit/proptest/graphics3d/ml) run clean.
Existing suites: `tests/auto_pkg/auto_pkg_test.yev`
113/113 and `tests/auto2_pkg/auto2_pkg_test.yev` 169/169,
both "ALL CHECKS PASSED".
