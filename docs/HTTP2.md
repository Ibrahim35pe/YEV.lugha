# HTTP/2 in YEV — completion criteria, state, limits

`std/http2.yev` is a client and server HTTP/2 implementation
written in YEV itself (RFC 9113 + HPACK RFC 7541), over
cleartext h2c prior knowledge and over TLS 1.3 with ALPN
`h2` (`std/tls.yev`). It is the 78th `std/` unit. No HTTP/2
code lives in the Rust compiler; `yevc` only compiles the
unit like any other.

## Completion criteria

Declared before implementation, from RFC 9113/7541 and
competitor parity (Go `net/http` + `golang.org/x/net/http2`,
Rust `h2`/`hyper`, nghttp2):

1. **Frame layer.** All ten frame types (DATA, HEADERS,
   PRIORITY, RST_STREAM, SETTINGS, PUSH_PROMISE, PING,
   GOAWAY, WINDOW_UPDATE, CONTINUATION), padding on
   DATA/HEADERS, header-block fragmentation through
   CONTINUATION respecting the peer's
   `SETTINGS_MAX_FRAME_SIZE` in both directions, unknown
   frame types ignored.
2. **HPACK.** 61-entry static table, dynamic table with
   eviction on encode and decode, dynamic table size
   updates in both directions, all four representations,
   never-indexed for sensitive fields (`authorization`,
   `cookie`, `set-cookie`, `proxy-authorization`, or
   per-field), Huffman encode (chosen when no longer than
   raw) and decode with EOS/padding validation, prefix
   integers with overflow rejection. The RFC 7541
   Appendix C examples encode byte for byte (C.2.3, C.3,
   C.4, C.5.1–2, C.6.1–2; C.5.3/C.6.3 differ only in that
   `set-cookie` is never-indexed here) and decode exactly,
   including dynamic-table sizes through evictions.
3. **Multiplexing.** Many concurrent streams on one
   connection, interleaved DATA, responses in any order,
   the full stream state machine (idle / open /
   half-closed either way / closed), stream-id parity and
   monotonicity, `SETTINGS_MAX_CONCURRENT_STREAMS`
   enforced on receive (REFUSED_STREAM) and respected on
   send.
4. **Flow control.** Connection and per-stream windows in
   both directions, `SETTINGS_INITIAL_WINDOW_SIZE`
   changes adjusting live streams (windows may go
   negative), padding counted, WINDOW_UPDATE overflow
   rejected, sending blocks — pumping the connection and
   queueing other streams' events — until the peer opens
   the window; receiving replenishes as DATA is delivered.
5. **Connection management.** All six SETTINGS identifiers
   validated and applied with ACKs both ways,
   first-frame-must-be-SETTINGS, client preface checked
   byte for byte, PING/ACK, GOAWAY send/receive (graceful
   close, no new streams after, in-flight streams inside
   the horizon finish), RST_STREAM send/receive, PRIORITY
   recorded and sendable (including in HEADERS).
6. **Header validation** (RFC 9113 §8): pseudo-header
   rules for requests (including classic CONNECT),
   responses, informational responses and trailers;
   lowercase field names; no connection-specific fields
   (`te: trailers` only); `host` must agree with
   `:authority`; content-length checked against DATA
   actually received; HEAD / 1xx / 204 / 304 body rules;
   header-list size limit enforced after HPACK decoding
   so the dynamic table stays in sync.
7. **Errors.** Connection errors send GOAWAY with the RFC
   error code and close; stream errors send RST_STREAM.
   Malformed frames — bad lengths, stream-0 misuse, frames
   on idle streams, interleaved CONTINUATION, oversized
   frames, bad padding, HPACK errors, flow-control
   violations — are rejected, never silently accepted.
8. **Transports.** h2c prior-knowledge client and server;
   TLS ALPN `h2` client and server, with the negotiated
   ALPN required to be exactly `h2` (no silent HTTP/1.1
   fallback, no skip-verify).

## API shape

Three layers, all in `std/http2.yev`:

- **Codec:** `http2_frame_encode/decode`, payload
  builders/parsers, `http2_hpack_encode/decode` over an
  `Http2Hpack` context, `http2_huffman_encode/decode`,
  `http2_validate_headers`.
- **Connection:** `http2_client_connect[_tls]`,
  `http2_server_accept[_tls]`, `http2_conn_open_stream`,
  `http2_conn_send_headers/data/trailers` (trailers are
  `send_headers` with END_STREAM), `http2_conn_next_event`
  (headers / data / trailers / informational / RST /
  GOAWAY / PING ACK / SETTINGS / WINDOW_UPDATE /
  PRIORITY / closed / error), `http2_conn_send_ping`,
  `http2_conn_send_priority`,
  `http2_conn_send_window_update`, `http2_conn_reset`,
  `http2_conn_send_goaway`, `http2_conn_close/abort`.
  Behaviour is tuned with `Http2Config` (header table
  size, max concurrent streams, initial/connection
  windows, max frame size, header-list/block/body caps).
- **Convenience:** `http2_client_request/get/fetch[_tls]`
  returning status/headers/body/trailers, and
  `http2_serve[_once][_tls]` with a
  `fn(Http2Request) -> Http2ServerResponse` handler that
  assembles multiplexed requests per stream and answers
  in completion order. See `examples/http2.yev`.

## Verification

`python3 scripts/check_http2.py` (125 checks at the time
of writing):

1. RFC 7541 Appendix C vectors from `tests/http2/unit.yev`
   (encode byte-exact, decode with table sizes), Huffman
   all-bytes round trip cross-checked against
   libnghttp2's inflater, malformed-HPACK battery.
2. YEV client ↔ YEV server over real sockets: fetch,
   100000-byte echo upload, 200000-byte download,
   3-stream multiplexing, PING, sequential requests,
   small-window (1024-byte) flow control.
3. Real external peer: **curl (nghttp2)** against the YEV
   server — h2c GET/HEAD/204, 100000-byte POST echo,
   200000-byte download, and TLS `--http2` ALPN — plus
   Python `ssl` with ALPN `h2` in both directions.
4. Independent raw-socket Python HTTP/2 peer (frame layer
   written from RFC 9113; HPACK via libnghttp2
   deflate/inflate) against the YEV server and as a
   server for the YEV client: multiplexing, flow-control
   enforcement and replenishment, header-table-size
   shrink (size update emitted), GOAWAY/RST handling,
   103 informational, CONTINUATION and padding, large
   headers fragmented both ways, and a malformed-frame
   battery (bad preface, first frame not SETTINGS,
   invalid SETTINGS values, bad PING/RST/WINDOW_UPDATE
   shapes, DATA on idle stream, uppercase header,
   interleaved CONTINUATION, PUSH_PROMISE, oversized
   frame, HPACK errors, flow-control overflow).
5. TLS: YEV↔YEV, curl ALPN, Python `ssl` ALPN both
   directions, HTTP/1.1-only ALPN refused.

## Honest classification and limits

**Complete** for the core protocol as a client and server
over h2c prior knowledge and TLS ALPN, by the criteria
above. Closure stage 5 (`docs/closure-stage5.md`) added
the former remainders: opt-in server push
(`config.enable_push`, default off), HTTP/1.1 Upgrade
to h2c in both directions, socket timeouts
(`config.timeout_ms`), RFC 9218 priority fields +
PRIORITY_UPDATE + a prioritised DATA batch scheduler,
Alt-Svc parsing with a connection-coalescing decision,
and an extended CONNECT helper. Verified by
`scripts/check_closure_stage5.py` (curl/nghttp2 peers,
raw Python peer with libnghttp2 HPACK) on top of
`scripts/check_http2.py`.

Remaining limits, named plainly:

- No 0-RTT; connection coalescing is decision logic,
  the caller opens/reuses the connection.
- Background reader (closure batch 12):
  `http2_background_start` moves a connection behind a
  mutex with a reader thread delivering events on a
  bounded channel (`http2_background_next`), plus writer
  helpers for streams, extended CONNECT, DATA, PING,
  RST, GOAWAY and WINDOW_UPDATE; `config.timeout_ms`
  stays the idle timeout. A bare connection object is
  still single-threaded, and the convenience server
  still handles connections sequentially (streams within
  a connection are multiplexed). A `send_data` blocked
  on flow control pumps inline under the lock, so the
  reader waits for that send; events it queues are
  delivered afterwards, in wire order.
- Extended CONNECT tunnel handler (closure batch 12):
  `http2_serve_once_with_tunnel` /
  `http2_serve_once_tls_with_tunnel` take a tunnel
  handler beside the ordinary handler; accepting returns
  an `on_data(request, chunk, end_stream)` callback
  whose reply DATA (and optional close) is sent per
  chunk, so stateful protocols (WebSocket-style) run
  without assembling a complete request. The earlier
  greeting/echo decision API is unchanged.
- Device proof (on-phone network) is the last stage,
  as ordered.
