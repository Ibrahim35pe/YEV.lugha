# Closure batch 31 track D — server enumeration audit

Base `53ae557` (closure batch 30 merged), branch
`closure31-d`, worktree `~/workspace/yev-wt31d`. No push.
Blocked content untouched (`yev.net` runtime UTS #46 /
DNSSEC, `yev.device`/`yev.media`, `selfhost/`). Counter
definitions from `docs/closure30-audit.md` /
`docs/CLOSURE_PASS.md`: (1) every document item
implemented and tested here; (2) logic complete and
tested here, only platform adapter/device proof deferred;
(3) named remainders remain.

## What the documents actually require

The server component is thinly specified; every server
mention in both documents is enumerated here. Nothing
below is invented: implementation sub-surfaces are marked
as such and audited under the document item they serve.

| # | Source | Requirement | State |
|---|---|---|---|
| S1 | Spec §20.17 | `yev.server` is a *future specialised package*; it does not enter the minimal standard library until need is proven and API stability, dependency policy, licensing and security are settled | Package exists as `std/server.yev` (4,654 lines at base, 6,065 after this batch); the five gates are governance, not code — see Remaining |
| S2 | Spec §17.3 | Server Runtime for backend services, components Networking + Async Runtime + Observability + Process APIs | Networking/async: router + concurrent serving (below). Observability: `std/log.yev`/`std/observability.yev` are (2) already; server-side stats/access-log added this batch. Process APIs: runtime-level, not server-unit — remaining |
| S3 | Spec ch. 18 | Network Engine (P1): HTTP, WebSocket, TLS, connection operations | `std/http.yev`, `std/http2.yev`, `std/websocket.yev`, `std/tls.yev`, `std/https.yev`, `std/net.yev` + server integration below |
| S4 | Spec §20.7 | `yev.net` types/functions incl. `listen(address)`/`connect(address)`; TLS on by default; no disabling certificate verification in production configuration | `listen` primitive exists; server bind-address variants added this batch. TLS serving requires credentials (no plaintext fallback in TLS entry points); client verification policy is `yev.net`'s, blocked UTS #46/DNSSEC tail excluded |
| S5 | Spec §20.9/§20.10/§20.15 | Security/crypto, concurrency, log/test/observability as cross-cutting server dependencies | (2) components already; server consumes them (constant-time auth checks batch 24, thread-per-connection, secret-safe access log this batch) |
| S6 | Spec §24.2 | Validate input from networks/files/external systems; no secret keys in source/public packages; protect error logs from leaking passwords/tokens/user data; security-update policy | Input validation hardened this batch (below); access-log line omits query string; update policy is governance — remaining |
| S7 | Spec ch. 25 | Server platform target: outputs are services, CLI processes and containers; requirements are a server runtime, resource management, monitoring and network security | Runtime/resource/monitoring/network-security in code below; containers and hosted deployment are external — remaining |
| S8 | Spec compilation table | AOT by default; JIT optional for development tools or *future* server environments | AOT native binary serving is the tested path; JIT server mode is declared-future in the document itself |
| S9 | Mobile §1.4 | Building server programs as standalone products is out of scope for YEV Mobile Extensions; a phone may connect to a server over the network, building the server is not in that document's scope | No server requirement from the mobile document; interoperability is via S3/S4 client networking (Mobile §7: HTTP/HTTPS, streaming up/download, WebSocket, cancellation, TLS by default) |
| S10 | Mobile §11 | `YEV Language Server` is a development tool (completion/definitions/rename) | Not `yev.server`; audited under langtools, excluded here |

## Implementation audit (sub-surfaces of S2/S3/S7)

Already present at base, spot-verified in code:
routing (`:param`, trailing `*`, last-registration-wins),
middleware short-circuit, HTTP/1.1 wire with fragmented
reads, Content-Length and chunked bodies (extensions,
trailers), 64 KiB header / 16 MiB body limits with
431/413, CL+TE smuggling refusal, `Expect: 100-continue`,
keep-alive with pipelining (explicit token, close by
default — preserved behaviour), HEAD-from-GET, automatic
OPTIONS, 405+Allow, query/form/cookie/multipart parsing,
Basic/Bearer auth parsing + constant-time checks, static
files (traversal refusal, index.html, MIME table),
single-range + If-Range, ETag conditional, gzip response,
CORS headers, redirect/cookie/SSE-event helpers,
WebSocket serving plain/TLS/subprotocol (permessage-
deflate in `std/websocket.yev`), TLS serving with ALPN
`h2`/`http/1.1` dispatch of the same router, HTTP/2
multiplexed serving + opt-in router push, concurrent
thread-per-connection serving with connection cap and
read timeout, sequential serving.

### Gaps found and closed this batch (real code + tests)

All in `std/server.yev`, additions only; every prior
entry point keeps its signature and its behaviour for
well-formed traffic.

1. **Request-line version was not validated.** Any
   trailing bytes, or no version at all, were routed.
   Now exactly `HTTP/1.0`/`HTTP/1.1`; control/DEL bytes
   in the target refused.
2. **Header lines were not validated.** Obs-fold,
   space-before-colon, colon-less lines, control bytes
   and duplicate/empty Host were accepted. All refused
   at parse; missing Host on HTTP/1.1 is refused by the
   serving paths (`server_request_host_ok`, 400) — the
   parser keeps its prior contract for raw fragments
   (an existing wave-4 test parses a Host-less fragment).
3. **Transfer-Encoding token was substring-matched.**
   `gzip, chunked` was half-honoured (gzip coding
   ignored) and `chunkedx` counted as chunked. Now
   `server_te_chunked_only`: exactly one `chunked` token
   across all TE values, else 501. `server_header_all`
   added (first-value-only lookup hid duplicates).
4. **Unknown `Expect` was ignored.** Now 417, both plain
   and TLS read paths, before waiting for the body.
5. **Response framing could be split by a handler.**
   Extra headers duplicating Content-Length /
   Transfer-Encoding / Connection / Content-Type /
   Keep-Alive are dropped by all three formatters;
   1xx/204/304 responses no longer emit a handler body
   (304 keeps the would-be Content-Length; chunked
   formatter delegates to the no-body form).
6. **Gzip negotiation ignored q-values and could
   double-encode.** `gzip;q=0` compressed anyway,
   `xgzip` counted, `*` was missed, and an already
   `Content-Encoding`-marked or no-body response was
   compressed again despite the "never twice" comment.
   Proper token/q parsing now (`server_accepts_gzip`).
7. **ETag matching was exact-string only.** Weak
   validators and list form in If-None-Match now match
   (`server_etag_matches`), used by conditional and
   static serving.
8. **Multi-range was ignored with a full 200** (named in
   the code). Now `multipart/byteranges` 206 with
   per-part Content-Type/Content-Range, unsatisfiable
   parts dropped, all-unsatisfiable 416, invalid list
   ignored to 200, If-Range honoured
   (`server_ranges_parse`, `server_multipart_range_response`).
9. **Bind address was any-interface IPv4 only**, although
   `tcp_listen_addr`/`tcp_listen6` exist.
   `server_serve_addr_n`, `server_serve6_n`,
   `server_serve_concurrent_addr_n`,
   `server_serve_tls_addr_n`, `server_serve_tls6_n`
   added (concurrent/TLS loops parameterised by listener,
   behaviour unchanged).
10. **Sequential serving had no timeout variant** (a
    silent client blocked `server_serve_n` forever).
    `server_serve_opts_n` applies options per connection.
11. **No serving statistics / monitoring surface**
    (S2/S7). `ServerStats` (connections, requests,
    errors = protocol + status ≥ 400, wire bytes),
    `server_handle_client_stats`, `server_serve_stats_n`,
    and a secret-safe `server_access_log_line`
    (method/path/status/bytes; query string omitted so
    tokens cannot leak, S6).
12. **No graceful shutdown** (`server_serve` runs until
    the process is killed). `server_serve_until` polls
    the listener, drains the in-flight connection, closes
    and returns statistics on a stop-channel signal.
13. **No CORS preflight handling** (headers helper only).
    `server_cors_preflight` answers real preflights with
    204 + allow origin/methods/headers + max-age + Vary,
    refusing non-printable caller values.
14. **No rate limiting** (resource management, S7).
    Token bucket `ServerRateLimiter` with deterministic
    clock injection, `server_dispatch_rate_limited`
    answering 429 + Retry-After.
15. **Response bodies were always fully buffered.**
    Streaming handler API (`ServerStream`,
    `server_stream_begin/write/end`,
    `server_serve_streaming_n`) writes chunked pieces as
    produced; peer host exposed for per-client policy.
16. **No HTTP Date helper.** `server_http_date`
    (IMF-fixdate, civil-from-days) +
    `server_date_header_value`.

## Remaining, by name

**Closable here (named, not done):** graceful shutdown
and statistics for the TLS/concurrent serving variants
(plain sequential has both); a total request deadline
(per-recv timeout exists, a slow-drip client can still
hold a connection by sending a byte per timeout);
streaming over TLS/HTTP/2 and streaming static-file
bodies (plain HTTP/1.1 streaming exists); per-peer rate
limiting inside the router path (limiter + peer host
exist, router handlers receive no client identity);
automatic `Date` emission (helper exists, formatters
stay pure).

**Declared (by design / document):** close-by-default
keep-alive (preserved EOF-client behaviour, explicit
token opts in); virtual-host routing and health endpoints
are application/middleware concerns (Host header and
routing are available); HTTP/3 router integration (not
named in either document; QUIC transport units exist
separately); JIT server environment (S8, future in the
document); trailer response headers / 103 Early Hints
(not document-required).

**External / device / governance:** the §20.17 gates
(proven need, API stability commitment, dependency
policy, licensing, security policy — S1/S6); containers
and hosted deployment, public TLS certificates, WAN/load
proof (S7); Process APIs as a runtime surface (S2,
belongs to the Runtime component, not this unit);
AArch64/device-run proof of a serving binary (device
stage last, as everywhere).

**Blocked:** none of the server work itself; the
adjacent `yev.net` runtime UTS #46/DNSSEC tail stays
blocked and untouched, as do `yev.device`/`yev.media`
and `selfhost/`.

## Verdict

**Server stays (3) partial; counter unchanged** (118 std
units, 5 complete in full here, 30 complete except
device proof, chapters 0/31, no stage fully closed).
It is not (1): named closable remainders above plus the
§20.17 governance gates. It is not (2): (2) is only
deferred device proof, and the remainders include
closable logic, external hosting/containers and
governance — the same reason Package stayed (3) in
`docs/closure30-audit.md`. What this batch changes is
that the component has now been enumerated item by item
against both documents (it had not been since batch 16)
and its named wire/resource/observability gaps are
closed and live-tested; the remainder list above is the
honest distance to (1).

## Verification

`scripts/check_closure31_d.py`: **87/87 passed** —
in-YEV unit checks (parse/TE/gzip/ETag/range/framing/
CORS/rate/access-log/Date) plus live loopback (stats
server with protocol refusals, multi-range multipart,
Expect 417, TE 501, duplicate-CL drop, 304 keep-alive
reuse, silent-client timeout, graceful shutdown, IPv6,
streaming chunked, TLS bind-address with an openssl
self-signed certificate). Regression: `scripts/check_engines4.py` **PASSED**
(geo/game/server unit checks, live socket server,
example, all-std coexistence 118 modules; its one initial
failure was a Host-less raw fragment in the wave-4 test,
resolved by keeping the parser contract and enforcing
Host in the serving paths). Release
compiler built sequentially with `TMPDIR=target/check-tmp`.
No push.
