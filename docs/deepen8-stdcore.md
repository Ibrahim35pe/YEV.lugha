# Deepen wave 8, track 5: std core completion audit

Audit of `collections`, `text`, `datetime`, `json`, `http` against
competitor-parity criteria — what a developer coming from
Python / Rust / Go expects from these units — with edge-case
probing and independent Python reference values. Permanent check:
`scripts/check_deepen8_stdcore.py` (149 in-program checks, 1221
REF comparisons against Python references, plus an
outside-developer trial using all five units together).

## Criteria per unit

- **collections**: Python `dict`/`set`/`deque`/`Counter`/`heapq`
  and Rust `HashMap::entry`/`VecDeque`/`BinaryHeap` surface:
  insertion-ordered maps, set algebra, entry/pop, deque, LRU,
  priority queue with payloads, binary search, saturating
  aggregates that never abort on overflow.
- **text**: Python `str` semantics: Unicode whitespace trim,
  codepoint (not byte) operations, correctly-rounded float
  parse, shortest round-trip float format, partition/zfill,
  case mapping beyond ASCII.
- **datetime**: Python `datetime`/`calendar`/`email.utils` and
  ISO 8601 / RFC 2822 / RFC 3339: exact civil conversion,
  ISO week dates, business days, strftime, durations, offsets.
- **json**: Python `json` / `JSON.parse` / serde_json: numbers
  correctly rounded and shortest round-trip, strict grammar,
  RFC 6901/6902/7396 pointer/patch/merge-patch, NDJSON.
- **http**: RFC 9110/9112: full status registry, header list
  semantics incl. obs-fold, chunked coding, request-smuggling
  shapes rejected, Range, Accept negotiation, cookies, ETags,
  header-injection-safe builders.

## Defects found by probing and fixed

### Numbers (text + json) — the big one
- `parse_float("0.3")`, `"0.30000000000000004"`, `"1.5e300"`,
  `"123.456e-7"`, `"1.7976931348623157e308"` (largest double),
  `"2.2250738585072014e-308"` were all off by an ulp (place-value
  accumulation); a tiny mantissa with a huge exponent
  (`0.000…1e400`, true value `1e80`) was off by ~1e-5 relative
  (`9.9998886718e79`). JSON number parsing had the same defects.
- `json_stringify` truncated numbers to 10 fractional digits:
  `0.123456789012345678` → `0.123456789`, so stringify∘parse
  changed values. `float_to_string` keeps its documented
  10-digit display contract; a new `float_to_string_exact`
  provides the round-trip form.
- Fix: exact big-integer decimal↔Float conversion (base-1e9
  limbs, midpoint comparison, round-to-nearest-even; shortest
  digit search over the exact decimal expansion), duplicated in
  `text.yev`/`json.yev` like the previous formatter. Verified:
  427 decimal inputs match Python `float()` exactly and produce
  Python-`repr`-shortest digits; 2000 generated doubles
  round-trip format→parse identically. Cost: 5000-number JSON
  stringify+parse ≈ 0.5 s in the debug-built runtime.

### text
- `trim`/`trim_start`/`trim_end` only removed space/tab/LF/CR:
  VT, FF, NBSP, U+2003, U+3000 survived. Now the full Unicode
  White_Space set (Python `strip` / Rust `trim`).
- `text_common_prefix("éclair", "êclair")` returned a lone
  `0xC3` byte — invalid UTF-8. Now backs off to a codepoint
  boundary.
- `text_levenshtein` counted bytes: `سلام`/`سلا` = 2, `é`/`e` = 2.
  Now codepoints (= 1, = 1).
- `text_dedent` dropped a trailing CR; `text_expand_tabs` and
  `text_wrap_words` counted bytes as columns (Arabic text
  misaligned). All fixed to codepoints / preserved break.
- `text_split_lines` now also splits on VT/FF/NEL/U+2028/U+2029
  (Python `splitlines`).

### datetime
- `dt_parse_iso` rejected lowercase `t`/`z` (RFC 3339 allows)
  and offset seconds `+05:30:15` (Python accepts); accepted a
  zone with no time (`2026-12-25Z`, Python/RFC 3339 reject).
  All three fixed.
- `dt_age_years` before birth gave −2 a year before the first
  birthday; now symmetric (−1).

### json
- JSON Patch `copy` without a `from` member silently copied the
  whole document (empty pointer default). RFC 6902 requires
  `from`; now rejected (also for `move`, and non-string `from`).

### http
- `http_status_text` knew 15 codes; 308/418/etc. said `"Status"`.
  Full IANA registry now.
- `http_request_path` treated any `://` in the path as a scheme:
  `GET /a://b/c` → path `/c`. Only a valid scheme at offset 0 is
  absolute-form now; asterisk-form returns `"*"`.
- Header lookup truncated obs-fold continuations (`one` instead
  of `one two`) and had no duplicate access. New
  `http_header_values` / `http_header_combined`, unfolding in
  `http_header_value`.
- `http_is_chunked` only read the first Transfer-Encoding line
  and choked on parameters: `gzip` + second line `chunked` was
  false. Now all lines, parameters ignored.
- `Content-Length: 5, 5` (RFC 9112 list form) was invalid (−2).
  Identical list values accepted; conflicts still −2.
- Cookie parsing: `a = "x y" ; b=2` found nothing, `a=1 ; …`
  kept a trailing space. Now trimmed and unquoted (RFC 6265).
- `http_query_has("", "")` was true; empty segments are skipped.
- `http_build_client_request` allowed CRLF header injection via
  host/method/target. Now sanitised (token method, stripped
  host, percent-encoded target).
- `http_parse_response` accepted `HTTP/ 200OK` as a 200. Status
  line is now strict `HTTP/D.D SP code`.
- Readers accepted `GET / XYZ/9` and header lines with no colon
  (smuggling shapes, silently ignored). Both readers now 400 on
  unsupported version (`http_request_version`) or malformed
  header lines (`http_headers_valid`).
- Chunked trailers were not validated; a trailer line without a
  colon is now a protocol error.

## Gaps closed (additions)

- **collections**: `str_set_equals` (was missing),
  symmetric-difference / superset / disjoint for both set types,
  `map_get_or_insert`/`strmap_get_or_insert` (entry API),
  `map_pop`/`strmap_pop`, list contains/index-of/reverse/
  is-sorted/binary-search (Rust/Java contract)/zip,
  `list_count_strings` + `map_most_common` (Counter),
  `IntDeque`/`StrDeque` (ring buffer, O(1) amortised),
  `StrLruCache` (eviction reported), `StrPriorityQueue`
  (min-heap, FIFO ties — stable, unlike raw `heapq`).
- **text**: `float_to_string_exact`, `inf`/`infinity`/`nan`
  literals in `parse_float`, `text_upper_unicode` /
  `text_lower_unicode` (simple 1:1 mapping: Latin-1, Latin
  Extended-A, Greek, Cyrillic; ß stays ß), `text_partition` /
  `text_rpartition`, `text_zfill`, `text_is_ascii`,
  codepoint decode/encode helpers.
- **datetime**: `dt_parse_rfc2822` (IMF-fixdate + obsolete
  2-digit years, named/military zones, comments — the inverse of
  the existing formatter), `dt_strftime` subset,
  `dt_format_duration_ms` / `dt_parse_duration_ms` (ISO 8601),
  `dt_add_hours/minutes/seconds`, start/end of month, start of
  year, `dt_days_in_year`, `dt_min`/`dt_max`.
- **json**: `json_as_int` / `json_object_get_int`,
  `json_pointer_set`, `json_ndjson_parse` /
  `json_ndjson_stringify`.
- **http**: `http_header_values`/`http_header_combined`,
  `http_request_version`, `http_headers_valid`,
  `http_response_with_headers` (injection-safe),
  `http_form_encode`, `http_set_cookie`, `http_parse_range`
  (single range incl. suffix), `http_accept_quality`
  (specificity-aware q-values), `http_etag_matches` (weak
  comparison).

## Verification

- `scripts/check_deepen8_stdcore.py` — PASSED. 131 dates vs
  Python `datetime` (weekday/ordinal/ISO week/day-of-year/weeks
  in year), ISO/RFC 2822 parsing vs `fromisoformat` /
  `email.utils`, strftime vs Python, 427 float texts vs
  `float()`+`repr` shortest digits, 2000 round-trips, JSON
  documents/invalids vs Python `json`, text vs Python `str`,
  collections vs `set`/`Counter`/`deque`/`bisect`/LRU model,
  HTTP status phrases vs `http.HTTPStatus` (RFC 9110 names where
  Python's table is stale), Range/Accept models, form encoding
  vs `urllib.parse.urlencode`, plus the trial program (raw HTTP
  request → JSON body → Counter → Arabic receipt → 201 JSON
  response, total 219.25, `+02:00` stamp converted to UTC).
- Existing checks: `tests/deepen_std` 551 checks PASSED;
  `check_deep`, `check_quality` (incl. `std_edge`),
  `check_auto` (incl. `auto_std`, `auto_pkg`),
  `check_engines5`, `check_engines6` (all-std coexistence,
  80 modules), `tests/deepen_pkg` (real sockets),
  `tests/packages2` (socket server) — all PASSED.
  `check_deepen` fails inside `tests/deepen_lang`
  (`contract_trait_impl: unexpectedly accepted`) and
  `check_next` needs a studio binary; both reproduce on the
  pristine head, unrelated to this track.

## Classification

- **collections — complete to declared criteria** for the
  spelled-out element types. Remaining: no generic containers
  (Stage-0 language limit, blocked topic), linear-scan maps/sets
  (documented), no `Float`/`Bool` spellings.
- **text — complete to declared criteria** for byte/codepoint
  string work. Remaining: case mapping is simple 1:1 over
  Latin/Greek/Cyrillic (no full mappings like ß→SS, no
  context-sensitive final sigma, no grapheme clusters);
  `upper`/`lower`/`capitalize`/`title`/`swap_case` stay ASCII
  by design, Unicode forms are the new functions.
- **datetime — complete to declared criteria** as a UTC
  date/time unit. Remaining: no timezone database (offsets only
  at parse), no leap seconds, millisecond resolution, year 0000
  accepted where Python rejects (ISO 8601 reading, documented),
  duration years/months rejected as calendar-dependent.
- **json — complete to declared criteria**. Remaining: numbers
  are `Float` (integers above 2^53 lose precision, like
  JavaScript; `json_as_int` guards the Int range), lone
  surrogates and `1e400` rejected where Python accepts
  (serde_json agrees on surrogates), nesting capped at 200,
  duplicate keys last-wins, invalid UTF-8 bytes in strings pass
  through on stringify.
- **http — complete to declared criteria** as an HTTP/1.1
  message/server-helper unit. Remaining: one request per
  connection (`Connection: close`, no keep-alive/pipelining),
  single-range only (multi-range rejected), no TLS here
  (`https.yev` owns it), HEAD response framing is the caller's
  concern, `http_header_value` returns the first value by design
  (list forms added alongside).
