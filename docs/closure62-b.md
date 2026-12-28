# Closure 62-b — std/http, std/net, std/regex audit

Scope kept tight: only `std/http.yev`, `std/net.yev`,
`std/regex.yev`. Method: differential probes against
Python `ipaddress`/`re`, RFC 9110/6265bis/3986 and the
units' documented contracts. Every defect below was
run and verified before fixing. Additions only, no
new units (still 118), no app changes.

## Fixed (8 defects)

1. **net** — `net_ip_class` trapped with a slice
   out-of-bounds on short IPv6 literals that reached
   the unguarded 9-byte documentation-prefix test
   (`2001::1`, `fe90::1` crashed the caller).
   Link-local was the literal prefix `fe80`, not
   fe80::/10, so `fe90::1`/`febf::1` were not
   link-local. IPv4-mapped addresses classified
   `public`, so `::ffff:127.0.0.1` passed a
   no-private policy; they now classify as the
   embedded IPv4 address. `0.0.0.0/8` and
   `198.18.0.0/15` were `public`; now `reserved`.
2. **net** — `net_ipv4_octets` accepted `999.1.1.1`
   and leading zeros (`01.2.3.4`), and trapped on
   Int overflow for a long digit run. Octets are
   now RFC 3986 dec-octets (0–255, no leading zero),
   anything else returns `[]`.
3. **http** — qvalues were not the RFC 9110 grammar:
   `q=1.5` and `q=1abc` read as quality 1, `q=0.1234`
   truncated to 123. `http_accept_quality` never
   matched a wanted type carrying parameters
   (`text/html; charset=utf-8` scored 0), split
   entries/parameters on commas and semicolons inside
   quoted strings (`foo="a,b"`), and ignored
   `q = 0.5` (BWS around `=`), scoring it 1.
4. **http** — `http_etag_matches` matched unquoted
   tags against each other and `*` matched an empty
   etag (no current representation). Both sides must
   now be quoted opaque tags (optional `W/`).
5. **http** — `http_headers_valid` accepted NUL,
   other controls, DEL and a bare CR inside field
   values (and obs-fold continuations); values are
   now HTAB/SP/VCHAR/obs-text only, so Arabic
   obs-text still passes.
6. **http** — `http_set_cookie` silently omitted
   SameSite for non-canonical case (`"lax"`),
   downgrading the cookie; values now match
   case-insensitively and emit canonical case
   (`None` still forces `Secure`).
7. **http** — `http_response_with_headers` dropped
   valid RFC 9110 tchar header names outside
   `[A-Za-z0-9_-]`, e.g. `X-Custom.Header` vanished
   from the response.
8. **regex** — byte mode folded a negated class
   after negation, re-adding the opposite case, so
   `(?i)[^a]` matched `"A"`. The positive set is
   folded before negation, as the Unicode and mixed
   engines already did.

Audited with no defect found (documented semantics
kept): regex search/captures/split/replace against
Python `re` on the common subset (empty-match
iteration follows Rust, as documented in the unit),
chunked decoding, Content-Length duplicates,
ranges, cookie/query parsing, status text, host:port
splitting and backoff.

## Verification

`scripts/check_closure62_b.py`: fix markers, 118
units, Python oracles (`ipaddress`, qvalue grammar,
bytes `re`, dec-octet), and one probe per unit
asserting every fix plus Arabic behaviour —
**0 failures**. yevc built with
`CARGO_TARGET_DIR=/tmp/yev62b-target cargo build
--release`.
