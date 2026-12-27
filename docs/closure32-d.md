# Closure batch 32 track D — server tails

Base `9ac2347` (closure batch 31 merged), branch
`closure32-d`, worktree `~/workspace/yev-wt32d`. No push.
Blocked content untouched (`yev.net` runtime UTS #46 /
DNSSEC, `yev.device`/`yev.media`, `selfhost/`). This
track closes the closable remainders named in
`docs/closure31-d.md` (server enumeration S1–S10).

## Named tails, closed

All in `std/server.yev` (6,065 → 8,552 lines),
additions only except the Date emission and the
deadline parameterisation noted below; every prior
entry point keeps its signature.

1. **Graceful shutdown + statistics for TLS/concurrent
   variants** (plain sequential already had both).
   `server_serve_concurrent_stats_n`,
   `server_serve_concurrent_until`,
   `server_serve_tls_stats_n`, `server_serve_tls_until`,
   `server_serve_tls_concurrent_stats_n`,
   `server_serve_tls_concurrent_until`, on counted
   connection handlers (`server_handle_client_full`,
   `server_handle_tls_conn_full`). Stop-channel variants
   drain in-flight connections before returning stats.
   h2 requests are counted through the dispatch closure;
   h2 `bytes_sent` is body + header bytes, frame
   overhead excluded (stated in code).
2. **Total per-request deadline** (slow-drip).
   `server_read_conn_deadline` /
   `server_read_tls_conn_deadline` (plain read paths
   parameterised, behaviour unchanged with no deadline):
   headers + body must arrive by a monotonic deadline,
   per-recv timeout still caps each wait; expiry is
   408. `server_serve_deadline_n` plus a `deadline_ms`
   parameter on the new stats/until/peer/streaming-TLS
   variants.
3. **Streaming over TLS/HTTP/2 + streaming static
   bodies.** `ServerTlsStream` +
   `server_serve_streaming_tls_n` (ALPN pinned
   http/1.1, chunked pieces written as produced);
   `ServerH2Stream` + `server_serve_streaming_h2_n`
   (ALPN pinned h2, own assembly loop, each piece its
   own DATA frame); `server_stream_static_file` and
   TLS/h2 counterparts write the resolved static body
   (traversal/ETag/Range via `server_static_file`) in
   `chunk_size` pieces. Honest limits, in code: h2
   handler production is synchronous (pieces collected,
   then framed — the framing/API tail is closed, not
   async production), and the static file is still read
   whole because the runtime has no ranged-read
   primitive (`read_file` only).
4. **Per-peer rate limiting inside the router path.**
   `ServerPeerLimiter` (own bucket per peer, bounded
   peer table with least-recently-seen eviction),
   `server_dispatch_peer_rate_limited` (429 +
   Retry-After when refill is possible), and serving
   integration `server_serve_peer_limited_n` /
   `server_serve_tls_peer_limited_n` charging each
   request to `tcp_peer_host`'s bucket before dispatch.
   Not offered on concurrent variants or h2 dispatch:
   the limiter is single-owner state and those handlers
   run on connection threads / in a multiplexed closure
   (stated in code).
5. **Automatic `Date` emission.** The three formatters,
   the plain/TLS streaming heads and h2 dispatch now
   emit `Date:` (IMF-fixdate) unless the handler set
   one; a handler-supplied Date is preserved exactly
   once. This is the one behaviour change to existing
   wire output; framing/count checks are unaffected.
6. **WebSocket permessage-deflate in the server loop**
   (parent-named tail; `std/websocket.yev` had it, this
   unit's loop did not negotiate it).
   `server_serve_websocket_deflate_n` negotiates RFC
   7692 when offered (no context takeover), inflates
   RSV1 messages (fragmented compressed messages
   reassembled then inflated whole), deflates replies
   with RSV1 when compression round-trips and shrinks.
   Includes this unit's own output-capped DEFLATE
   inflater (stored/fixed/dynamic) — importing
   `std/media.yev` for its inflater would pull the
   media/gfx tree into every server program.

## Verified not document-named (not invented)

- **HTTP/3 router integration**: not named in either
  document (closure31-d declared). QUIC server
  transport exists separately (`std/quic*.yev`,
  `quic_server_accept`); no router binding added.
- **gRPC**: not named in either document and no unit
  exists; not invented as a half-surface. (h2 trailers
  exist in `std/http2.yev` if a future spec names it.)

## Remaining, by name

**Closable here (sub-tails of the above, named):**
async h2 streaming production; ranged static-file
reads (needs a runtime ranged-read primitive, i.e.
compiler/runtime work, not this unit); per-peer
limiting on concurrent/h2 paths (needs a shared-state
design); trailer response headers / 103 Early Hints
(declared, not document-required, unchanged).

**Declared:** close-by-default keep-alive, virtual-host
routing / health endpoints as application concerns,
HTTP/3 router, gRPC, JIT server environment (S8).

**External / device / governance:** unchanged from
closure31-d — the §20.17 gates, containers/hosted
deployment, public TLS certificates, WAN/load proof,
Process APIs (Runtime component), device-run proof.

## Verdict / counter impact

**Server stays (3) partial; counter unchanged** (118
std units, 5 complete in full here, 31 complete except
deferred device proof, chapters 0/31, no stage fully
closed). The closure31-d closable list is closed, but
(2) is only deferred device proof and the remainders
still include governance gates, external hosting and
the named sub-tails above — the same reason as
closure31-d. What changed: every tail closure31-d
named as closable now has real code and live proof.

## Verification

`scripts/check_closure32_d.py`: **49/49 passed** —
unit (auto/handler/chunked Date, per-peer buckets +
eviction + dispatch 200/429/200, PMD round-trip and
garbage refusal, extension-offer parsing) plus live
loopback (slow-drip 408 cut promptly with stats,
per-peer 200→429 plain and TLS, concurrent stats +
shutdown, streaming static chunked, WebSocket
permessage-deflate against a Python zlib peer
(RSV1 both ways), TLS stats/until/concurrent-stats/
concurrent-until/streaming with an openssl self-signed
certificate, HTTP/2 streaming + static-over-h2 + h2
stats via curl as independent client). Regression:
`scripts/check_closure31_d.py` **87/87** and
`scripts/check_engines4.py` **PASSED** (incl. all-std
coexistence, 118 modules). No Rust changed, so no cargo run.
No push.
