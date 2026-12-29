# `std/http2.yev`

YEV HTTP/2 engine (written in YEV): client + server over
cleartext h2c prior knowledge and over TLS 1.3 with ALPN
"h2" (std/tls.yev). RFC 9113 (HTTP/2) + RFC 7541 (HPACK).

Completion criteria (declared before implementation, from
RFC 9113/7541 + competitor parity -- Go net/http +
golang.org/x/net/http2, Rust h2/hyper, nghttp2):
* Frame layer: DATA, HEADERS, PRIORITY, RST_STREAM,
SETTINGS, PUSH_PROMISE (parse + reject: push is
disabled), PING, GOAWAY, WINDOW_UPDATE, CONTINUATION;
unknown frame types ignored; padding on DATA/HEADERS;
header-block fragmentation via CONTINUATION respecting
the peer's SETTINGS_MAX_FRAME_SIZE both directions.
* HPACK: 61-entry static table, dynamic table with
eviction on both encode and decode, dynamic table size
updates in both directions, all four representations,
never-indexed for sensitive fields, Huffman encode
(chosen when no longer than raw) and decode with EOS / padding
validation, prefix integers with overflow rejection.
RFC 7541 Appendix C examples reproduce byte for byte
(encoder, Huffman on and off) and decode exactly.
* Stream multiplexing: many concurrent streams on one
connection, interleaved DATA, responses in any order,
full stream state machine (idle / open / half-closed
either way / closed), stream-id parity and monotonicity,
SETTINGS_MAX_CONCURRENT_STREAMS enforced and respected.
* Flow control: connection + per-stream windows in both
directions, SETTINGS_INITIAL_WINDOW_SIZE changes
adjusting live streams (windows may go negative),
padding counted, WINDOW_UPDATE overflow rejected,
sending blocks (pumping the connection) until the peer
opens the window; receiving replenishes as data is
delivered to the caller.
* SETTINGS: all six identifiers validated and applied,
ACK both ways, first-frame-must-be-SETTINGS, client
preface checked byte for byte. PING/ACK, GOAWAY send
and receive (graceful close, no new streams after),
RST_STREAM send and receive, PRIORITY recorded and
sendable (including in HEADERS).
* Header validation (RFC 9113 section 8): pseudo-header
rules for requests (incl. CONNECT), responses and
trailers, lowercase field names, no connection-specific
fields (TE: trailers only), content-length checked
against DATA actually received, HEAD / 1xx / 204 / 304
body rules, header-list size limit enforced after HPACK
decoding so the dynamic table stays in sync.
* Error handling: connection errors send GOAWAY with the
RFC error code and close; stream errors send
RST_STREAM. Malformed frames (bad lengths, stream 0
misuse, frames on idle streams, interleaved
CONTINUATION, oversized frames, bad padding, HPACK
errors, flow-control violations) are rejected, never
silently accepted.
* Transports: h2c prior knowledge client + server, and
TLS ALPN "h2" client + server (negotiated ALPN is
required to be exactly "h2").

Closure stage 5 additions: opt-in server push
(config.enable_push; default off, preserving the old
SETTINGS_ENABLE_PUSH=0 behaviour), HTTP/1.1 Upgrade to
h2c both directions, socket timeouts (config.timeout_ms),
RFC 9218 priority fields + PRIORITY_UPDATE and a
prioritised DATA batch scheduler, Alt-Svc parsing and a
connection-coalescing decision, extended CONNECT helper.
Closure batch 11: extended CONNECT (RFC 8441) completed --
SETTINGS_ENABLE_CONNECT_PROTOCOL advertised by an opted-in
server (config.enable_connect_protocol), required by the
client before opening a tunnel, :protocol validated
(exactly once, CONNECT only, :authority required), and a
server tunnel handler (http2_serve_connection_with_connect)
that accepts/rejects the tunnel and echoes DATA until
END_STREAM instead of buffering it as a request body.
Closure batch 12: a stream-callback tunnel handler
(http2_serve_connection_with_tunnel: on_data consumes
each DATA chunk and returns the reply bytes / close
decision) beside the echo/greeting decision API, and a
background reader (http2_background_start: a reader
thread pumps frames into an event channel while the
caller sends through the shared, mutex-guarded
connection).
Honest limits: no 0-RTT; one bare Http2Conn object is
single-threaded (share it only through
Http2Background); a background send that blocks on flow
control pumps inline under the lock, queueing events
for the reader to deliver afterwards.

## Status

**(3) not yet complete in the documents' full sense** — component `http2`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/http2.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/http2.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/http2.yev (see docs/std/http2.md).
// Build and run: yevc run examples/std/http2.yev
// Expected stdout:
// error=NO_ERROR
// header=content-type: text/plain
// u16=4660
import "../../std/http2.yev";

fn main() -> Int {
    println("error=" + http2_error_name(0));
    let header = http2_header(&"content-type", &"text/plain");
    println("header=" + header.name + ": " + header.value);
    println("u16=" + to_string(http2_read_u16(&http2_u16be(4660), 0)));
    return 0;
}
```

Output:

```output
error=NO_ERROR
header=content-type: text/plain
u16=4660
```

## Types

- `struct Http2Header`
- `struct Http2HuffmanResult`
- `struct Http2HpackInt`
- `struct Http2HpackString`
- `struct Http2Hpack`
- `struct Http2HpackDecoded`
- `struct Http2Frame`
- `struct Http2Settings`
- `struct Http2Goaway`
- `struct Http2Priority`
- `struct Http2PushPromise`
- `struct Http2PriorityField`
- `struct Http2Config`
- `struct Http2Stream`
- `struct Http2Event`
- `struct Http2PriorityInfo`
- `struct Http2Conn`
- `struct Http2PushResource`
- `struct Http2PriorityUpdateInfo`
- `struct Http2OpenResult`
- `struct Http2Response`
- `struct Http2Request`
- `struct Http2ServerResponse`
- `struct Http2Assembly`
- `struct Http2ConnectDecision`
- `struct Http2TunnelReply`
- `struct Http2TunnelDecision`
- `struct Http2DataChunk`
- `struct Http2AltSvc`
- `struct Http2Http1Head`
- `struct Http2Background`

## Constants

`HTTP2_FRAME_DATA`, `HTTP2_FRAME_HEADERS`, `HTTP2_FRAME_PRIORITY`, `HTTP2_FRAME_RST_STREAM`, `HTTP2_FRAME_SETTINGS`, `HTTP2_FRAME_PUSH_PROMISE`, `HTTP2_FRAME_PING`, `HTTP2_FRAME_GOAWAY`, `HTTP2_FRAME_WINDOW_UPDATE`, `HTTP2_FRAME_CONTINUATION`, `HTTP2_FRAME_PRIORITY_UPDATE`, `HTTP2_FLAG_END_STREAM`, `HTTP2_FLAG_ACK`, `HTTP2_FLAG_END_HEADERS`, `HTTP2_FLAG_PADDED`, `HTTP2_FLAG_PRIORITY`, `HTTP2_NO_ERROR`, `HTTP2_PROTOCOL_ERROR`, `HTTP2_INTERNAL_ERROR`, `HTTP2_FLOW_CONTROL_ERROR`, `HTTP2_SETTINGS_TIMEOUT`, `HTTP2_STREAM_CLOSED`, `HTTP2_FRAME_SIZE_ERROR`, `HTTP2_REFUSED_STREAM`, `HTTP2_CANCEL`, `HTTP2_COMPRESSION_ERROR`, `HTTP2_CONNECT_ERROR`, `HTTP2_ENHANCE_YOUR_CALM`, `HTTP2_INADEQUATE_SECURITY`, `HTTP2_HTTP_1_1_REQUIRED`, `HTTP2_SETTINGS_HEADER_TABLE_SIZE`, `HTTP2_SETTINGS_ENABLE_PUSH`, `HTTP2_SETTINGS_MAX_CONCURRENT_STREAMS`, `HTTP2_SETTINGS_INITIAL_WINDOW_SIZE`, `HTTP2_SETTINGS_MAX_FRAME_SIZE`, `HTTP2_SETTINGS_MAX_HEADER_LIST_SIZE`, `HTTP2_SETTINGS_ENABLE_CONNECT_PROTOCOL`, `HTTP2_PREFACE`, `HTTP2_DEFAULT_WINDOW`, `HTTP2_MAX_WINDOW`, `HTTP2_MIN_MAX_FRAME`, `HTTP2_MAX_MAX_FRAME`, `HTTP2_STATE_IDLE`, `HTTP2_STATE_OPEN`, `HTTP2_STATE_HALF_CLOSED_LOCAL`, `HTTP2_STATE_HALF_CLOSED_REMOTE`, `HTTP2_STATE_CLOSED`, `HTTP2_EVENT_HEADERS`, `HTTP2_EVENT_DATA`, `HTTP2_EVENT_TRAILERS`, `HTTP2_EVENT_RST_RECEIVED`, `HTTP2_EVENT_GOAWAY_RECEIVED`, `HTTP2_EVENT_PING_ACK`, `HTTP2_EVENT_SETTINGS`, `HTTP2_EVENT_SETTINGS_ACK`, `HTTP2_EVENT_WINDOW_UPDATE`, `HTTP2_EVENT_PRIORITY`, `HTTP2_EVENT_CLOSED`, `HTTP2_EVENT_ERROR`, `HTTP2_EVENT_STREAM_ERROR`, `HTTP2_EVENT_INFORMATIONAL`, `HTTP2_EVENT_PUSH_PROMISE`, `HTTP2_EVENT_PRIORITY_UPDATE`

## Functions

196 top-level functions. Methods on the types above are documented by their declarations in `std/http2.yev` and by `yevc doc std/http2.yev`.

```text
fn http2_error_name(code: Int) -> String
fn http2_join(pieces: &List<String>) -> String
fn http2_u16be(value: Int) -> String
fn http2_u24be(value: Int) -> String
fn http2_u32be(value: Int) -> String
fn http2_read_u16(data: &String, at: Int) -> Int
fn http2_read_u24(data: &String, at: Int) -> Int
fn http2_read_u32(data: &String, at: Int) -> Int
fn http2_clone_string(s: &String) -> String
fn http2_slice_boundary(data: &String, at: Int) -> Bool
fn http2_byte_slice(data: &String, start: Int, end: Int) -> String
fn http2_header(name: &String, value: &String) -> Http2Header
fn http2_header_never_indexed(name: &String, value: &String) -> Http2Header
fn http2_clone_header(h: &Http2Header) -> Http2Header
fn http2_clone_headers(headers: &List<Http2Header>) -> List<Http2Header>
fn http2_headers_get(headers: &List<Http2Header>, name: &String) -> String
fn http2_headers_has(headers: &List<Http2Header>, name: &String) -> Bool
fn http2_headers_count(headers: &List<Http2Header>, name: &String) -> Int
fn http2_header_list_size(headers: &List<Http2Header>) -> Int
fn http2_huffman_codes() -> List<Int>
fn http2_huffman_lengths() -> List<Int>
fn http2_huffman_encode(data: &String) -> String
fn http2_huffman_encoded_len(data: &String) -> Int
fn http2_huffman_decode(data: &String) -> Http2HuffmanResult
fn http2_hpack_encode_int(value: Int, prefix: Int, prefix_bits: Int) -> String
fn http2_hpack_decode_int(data: &String, at: Int, prefix: Int) -> Http2HpackInt
fn http2_hpack_encode_string(data: &String, use_huffman: Bool) -> String
fn http2_hpack_decode_string(data: &String, at: Int) -> Http2HpackString
fn http2_hpack_static_entry(index: Int) -> Http2Header
fn http2_hpack_new(max_size: Int) -> Http2Hpack
fn http2_hpack_entry_size(h: &Http2Header) -> Int
fn http2_hpack_evict(ctx: &mut Http2Hpack) -> Unit
fn http2_hpack_insert(ctx: &mut Http2Hpack, h: &Http2Header) -> Unit
fn http2_hpack_set_max_size(ctx: &mut Http2Hpack, max_size: Int) -> Unit
fn http2_hpack_index_valid(ctx: &Http2Hpack, index: Int) -> Bool
fn http2_hpack_entry_at(ctx: &Http2Hpack, index: Int) -> Http2Header
fn http2_hpack_sensitive(name: &String) -> Bool
fn http2_hpack_encode(ctx: &mut Http2Hpack, headers: &List<Http2Header>) -> String
fn http2_hpack_decode_error(message: &String) -> Http2HpackDecoded
fn http2_hpack_decode(ctx: &mut Http2Hpack, block: &String) -> Http2HpackDecoded
fn http2_frame_encode(frame_type: Int, flags: Int, stream_id: Int, payload: &String) -> String
fn http2_frame_incomplete() -> Http2Frame
fn http2_frame_decode(data: &String, max_frame_size: Int) -> Http2Frame
fn http2_settings_payload(ids: &List<Int>, values: &List<Int>) -> String
fn http2_parse_settings(payload: &String) -> Http2Settings
fn http2_settings_value_error(id: Int, value: Int) -> Int
fn http2_rst_payload(error_code: Int) -> String
fn http2_ping_payload(data: &String) -> String
fn http2_goaway_payload(last_stream_id: Int, error_code: Int, debug: &String) -> String
fn http2_parse_goaway(payload: &String) -> Http2Goaway
fn http2_window_update_payload(increment: Int) -> String
fn http2_priority_payload(dependency: Int, weight: Int, exclusive: Bool) -> String
fn http2_parse_priority(payload: &String) -> Http2Priority
fn http2_parse_push_promise(payload: &String, flags: Int) -> Http2PushPromise
fn http2_push_promise_payload(promised_stream_id: Int, fragment: &String) -> String
fn http2_is_token_byte(b: Int) -> Bool
fn http2_valid_field_name(name: &String) -> Bool
fn http2_valid_field_value(value: &String) -> Bool
fn http2_connection_specific(name: &String) -> Bool
fn http2_content_length(headers: &List<Http2Header>) -> Int
fn http2_validate_headers(headers: &List<Http2Header>, kind: &String) -> String
fn http2_status_code(headers: &List<Http2Header>) -> Int
fn http2_parse_priority_field(value: &String) -> Http2PriorityField
fn http2_priority_field_value(urgency: Int, incremental: Bool) -> String
fn http2_apply_priority_header(conn: &mut Http2Conn, stream_id: Int, headers: &List<Http2Header>) -> Unit
fn http2_config() -> Http2Config
fn http2_config_error(config: &Http2Config) -> String
fn http2_new_stream(id: Int, send_window: Int, recv_window: Int) -> Http2Stream
fn http2_event(kind: Int, stream_id: Int) -> Http2Event
fn http2_dead_tls() -> TlsClient
fn http2_conn_is_closed(conn: &Http2Conn) -> Bool
fn http2_conn_error(conn: &Http2Conn) -> String
fn http2_conn_stream_index(conn: &Http2Conn, stream_id: Int) -> Int
fn http2_conn_stream_state(conn: &Http2Conn, stream_id: Int) -> Int
fn http2_conn_queue_event(conn: &mut Http2Conn, event: Http2Event) -> Unit
fn http2_conn_send_raw(conn: &mut Http2Conn, data: &String) -> Bool
fn http2_conn_recv_raw(conn: &mut Http2Conn) -> String
fn http2_conn_close_transport(conn: &mut Http2Conn) -> Unit
fn http2_conn_close_transport_quiet(conn: &mut Http2Conn) -> Unit
fn http2_conn_send_frame(conn: &mut Http2Conn, frame_type: Int, flags: Int, stream_id: Int, payload: &String) -> Bool
fn http2_conn_fail(conn: &mut Http2Conn, code: Int, message: &String) -> Bool
fn http2_conn_reset_stream(conn: &mut Http2Conn, stream_id: Int, code: Int, message: &String, queue: Bool) -> Unit
fn http2_conn_prune_streams(conn: &mut Http2Conn) -> Unit
fn http2_conn_active_streams(conn: &Http2Conn, peer: Bool) -> Int
fn http2_conn_our_settings(conn: &Http2Conn) -> String
fn http2_conn_start(fd: Int, use_tls: Bool, tls: TlsClient, is_client: Bool, config: Http2Config) -> Http2Conn
fn http2_conn_send_header_block(conn: &mut Http2Conn, stream_id: Int, headers: &List<Http2Header>, end_stream: Bool) -> Bool
fn http2_conn_open_stream(conn: &mut Http2Conn, headers: &List<Http2Header>, end_stream: Bool) -> Http2OpenResult
fn http2_conn_send_headers(conn: &mut Http2Conn, stream_id: Int, headers: &List<Http2Header>, end_stream: Bool) -> String
fn http2_conn_send_data(conn: &mut Http2Conn, stream_id: Int, data: &String, end_stream: Bool) -> String
fn http2_conn_reset(conn: &mut Http2Conn, stream_id: Int, error_code: Int) -> Bool
fn http2_conn_send_ping(conn: &mut Http2Conn, data: &String) -> String
fn http2_conn_send_priority(conn: &mut Http2Conn, stream_id: Int, dependency: Int, weight: Int, exclusive: Bool) -> String
fn http2_conn_send_window_update(conn: &mut Http2Conn, stream_id: Int, increment: Int) -> String
fn http2_conn_send_goaway(conn: &mut Http2Conn, error_code: Int, debug: &String) -> String
fn http2_conn_close(conn: &mut Http2Conn) -> Unit
fn http2_conn_abort(conn: &mut Http2Conn) -> Unit
fn http2_conn_replenish(conn: &mut Http2Conn, stream_id: Int, amount: Int, stream_too: Bool) -> Unit
fn http2_conn_process_header_block(conn: &mut Http2Conn, stream_id: Int, block: &String, end_stream: Bool, has_priority: Bool, dep: Int, weight: Int, exclusive: Bool) -> Bool
fn http2_conn_process_data(conn: &mut Http2Conn, frame: &Http2Frame) -> Bool
fn http2_conn_process_settings(conn: &mut Http2Conn, frame: &Http2Frame) -> Bool
fn http2_conn_pump(conn: &mut Http2Conn) -> Bool
fn http2_conn_pump_mode(conn: &mut Http2Conn, allow_timeout: Bool) -> Int
fn http2_conn_next_event(conn: &mut Http2Conn) -> Http2Event
fn http2_conn_wait_settings(conn: &mut Http2Conn) -> String
fn http2_client_connect(host: &String, port: Int, config: Http2Config) -> Result<Http2Conn, String>
fn http2_client_connect_tls(host: &String, port: Int, server_name: &String, ca_pem: &String, config: Http2Config) -> Result<Http2Conn, String>
fn http2_server_finish_accept(conn: &mut Http2Conn) -> String
fn http2_server_accept(fd: Int, config: Http2Config) -> Result<Http2Conn, String>
fn http2_server_accept_tls(fd: Int, cert_chain_pem: &String, private_key_pem: &String, config: Http2Config) -> Result<Http2Conn, String>
fn http2_server_listen_accept(port: Int, config: Http2Config) -> Result<Http2Conn, String>
fn http2_server_listen_accept_tls(port: Int, cert_chain_pem: &String, private_key_pem: &String, config: Http2Config) -> Result<Http2Conn, String>
fn http2_clone_response(response: &Http2Response) -> Http2Response
fn http2_client_open_request_head(conn: &mut Http2Conn, method: &String, scheme: &String, path: &String, authority: &String, headers: &List<Http2Header>, body_len: Int) -> Result<Int, String>
fn http2_client_try_send_body(conn: &mut Http2Conn, stream_id: Int, data: &String, end_stream: Bool) -> Result<Int, String>
fn http2_client_pump(conn: &mut Http2Conn) -> Bool
fn http2_client_open_request(conn: &mut Http2Conn, method: &String, scheme: &String, path: &String, authority: &String, headers: &List<Http2Header>, body: &String) -> Result<Int, String>
fn http2_client_collect_response(conn: &mut Http2Conn, stream_id: Int) -> Result<Http2Response, String>
fn http2_client_request(conn: &mut Http2Conn, method: &String, scheme: &String, path: &String, authority: &String, headers: &List<Http2Header>, body: &String) -> Result<Http2Response, String>
fn http2_client_get(conn: &mut Http2Conn, path: &String, authority: &String) -> Result<Http2Response, String>
fn http2_client_fetch(host: &String, port: Int, path: &String, authority: &String) -> Result<Http2Response, String>
fn http2_client_fetch_tls(host: &String, port: Int, server_name: &String, ca_pem: &String, path: &String, authority: &String) -> Result<Http2Response, String>
fn http2_server_response(status: Int, body: &String) -> Http2ServerResponse
fn http2_text_response(status: Int, body: &String) -> Http2ServerResponse
fn http2_serve_send_response(conn: &mut Http2Conn, request: &Http2Request, response: &Http2ServerResponse) -> String
fn http2_connect_accept(echo: Bool, greeting: &String) -> Http2ConnectDecision
fn http2_connect_reject(status: Int) -> Http2ConnectDecision
fn http2_tunnel_reply(data: &String) -> Http2TunnelReply
fn http2_tunnel_reply_close(data: &String) -> Http2TunnelReply
fn http2_tunnel_discard(request: Http2Request, data: String, end_stream: Bool) -> Http2TunnelReply
fn http2_tunnel_echo(request: Http2Request, data: String, end_stream: Bool) -> Http2TunnelReply
fn http2_tunnel_accept(greeting: &String, on_data: fn(Http2Request, String, Bool) -> Http2TunnelReply) -> Http2TunnelDecision
fn http2_tunnel_accept_with_headers(status: Int, headers: &List<Http2Header>, greeting: &String, on_data: fn(Http2Request, String, Bool) -> Http2TunnelReply) -> Http2TunnelDecision
fn http2_tunnel_reject(status: Int) -> Http2TunnelDecision
fn http2_clone_request(request: &Http2Request) -> Http2Request
fn http2_serve_connection_inner(conn: &mut Http2Conn, handlers: &List<fn(Http2Request) -> Http2ServerResponse>, connect_handlers: &List<fn(Http2Request) -> Http2ConnectDecision>) -> String
fn http2_serve_connection_inner_tunnel( conn: &mut Http2Conn, handlers: &List<fn(Http2Request) -> Http2ServerResponse>, connect_handlers: &List<fn(Http2Request) -> Http2ConnectDecision>, tunnel_handlers: &List<fn(Http2Request) -> Http2TunnelDecision>) -> String
fn http2_serve_connection(conn: &mut Http2Conn, handler: fn(Http2Request) -> Http2ServerResponse) -> String
fn http2_serve_connection_with_connect( conn: &mut Http2Conn, handler: fn(Http2Request) -> Http2ServerResponse, connect_handler: fn(Http2Request) -> Http2ConnectDecision) -> String
fn http2_serve_once(port: Int, config: Http2Config, handler: fn(Http2Request) -> Http2ServerResponse) -> String
fn http2_serve_once_with_connect(port: Int, config: Http2Config, handler: fn(Http2Request) -> Http2ServerResponse, connect_handler: fn(Http2Request) -> Http2ConnectDecision) -> String
fn http2_serve_connection_with_tunnel( conn: &mut Http2Conn, handler: fn(Http2Request) -> Http2ServerResponse, tunnel_handler: fn(Http2Request) -> Http2TunnelDecision) -> String
fn http2_serve_once_with_tunnel(port: Int, config: Http2Config, handler: fn(Http2Request) -> Http2ServerResponse, tunnel_handler: fn(Http2Request) -> Http2TunnelDecision) -> String
fn http2_serve_once_tls_with_tunnel(port: Int, cert_chain_pem: &String, private_key_pem: &String, config: Http2Config, handler: fn(Http2Request) -> Http2ServerResponse, tunnel_handler: fn(Http2Request) -> Http2TunnelDecision) -> String
fn http2_serve(port: Int, config: Http2Config, handler: fn(Http2Request) -> Http2ServerResponse) -> String
fn http2_serve_once_tls(port: Int, cert_chain_pem: &String, private_key_pem: &String, config: Http2Config, handler: fn(Http2Request) -> Http2ServerResponse) -> String
fn http2_serve_tls(port: Int, cert_chain_pem: &String, private_key_pem: &String, config: Http2Config, handler: fn(Http2Request) -> Http2ServerResponse) -> String
fn http2_record_priority_update(conn: &mut Http2Conn, stream_id: Int, urgency: Int, incremental: Bool) -> Unit
fn http2_apply_priority_update(conn: &mut Http2Conn, stream_id: Int) -> Unit
fn http2_conn_send_priority_update(conn: &mut Http2Conn, stream_id: Int, urgency: Int, incremental: Bool) -> String
fn http2_stream_urgency(conn: &Http2Conn, stream_id: Int) -> Int
fn http2_schedule_order(conn: &Http2Conn, stream_ids: &List<Int>) -> List<Int>
fn http2_schedule_before(conn: &Http2Conn, x: Int, y: Int) -> Bool
fn http2_conn_send_data_prioritized(conn: &mut Http2Conn, chunks: &List<Http2DataChunk>) -> String
fn http2_conn_process_push_promise(conn: &mut Http2Conn, parent_id: Int, promised_id: Int, block: &String) -> Bool
fn http2_conn_send_push_promise(conn: &mut Http2Conn, parent_id: Int, headers: &List<Http2Header>) -> Http2OpenResult
fn http2_conn_push_resource(conn: &mut Http2Conn, parent_id: Int, path: &String, authority: &String, content_type: &String, body: &String) -> String
fn http2_serve_connection_with_pushes( conn: &mut Http2Conn, handler: fn(Http2Request) -> Http2ServerResponse, pushes: &List<Http2PushResource>) -> String
fn http2_conn_set_push_provider(conn: &mut Http2Conn, provider: fn(&Http2Request, &Http2ServerResponse) -> List<Http2PushResource>) -> Unit
fn http2_serve_connection_with_push_provider( conn: &mut Http2Conn, handler: fn(Http2Request) -> Http2ServerResponse, provider: fn(&Http2Request, &Http2ServerResponse) -> List<Http2PushResource>) -> String
fn http2_conn_open_extended_connect(conn: &mut Http2Conn, protocol: &String, scheme: &String, path: &String, authority: &String, headers: &List<Http2Header>) -> Http2OpenResult
fn http2_lower_ascii(s: &String) -> String
fn http2_trim(s: &String) -> String
fn http2_parse_alt_svc(value: &String) -> Http2AltSvc
fn http2_alt_svc_bad() -> Http2AltSvc
fn http2_parse_alt_svc_entry(entry: &String) -> Http2AltSvc
fn http2_san_matches(host: &String, san: &String) -> Bool
fn http2_can_coalesce(origin_host: &String, origin_port: Int, conn_host: &String, conn_port: Int, sans: &List<String>, same_ip: Bool, alt_svc_advertised: Bool) -> Bool
fn http2_base64url_encode(data: &String) -> String
fn http2_base64url_decode(data: &String) -> Result<String, String>
fn http2_settings_payload_for(is_client: Bool, config: &Http2Config) -> String
fn http2_find_head_end(data: &String) -> Int
fn http2_parse_http1_head(data: &String) -> Http2Http1Head
fn http2_http1_header(head: &Http2Http1Head, name: &String) -> String
fn http2_header_has_token(value: &String, token: &String) -> Bool
fn http2_read_http1_head(fd: Int) -> Result<Http2Http1Head, String>
fn http2_client_connect_upgrade(host: &String, port: Int, path: &String, authority: &String, config: Http2Config) -> Result<Http2Conn, String>
fn http2_server_accept_upgrade(fd: Int, config: Http2Config) -> Result<Http2Conn, String>
fn http2_background_drain(conn: &mut Http2Conn) -> List<Http2Event>
fn http2_background_reader( shared: Mutex<Http2Conn>, events: Channel<Http2Event>, stop: Channel<Int>, poll_ms: Int) -> Int
fn http2_background_start(conn: Http2Conn, poll_ms: Int, event_capacity: Int) -> Http2Background
fn http2_background_next(bg: &Http2Background) -> Http2Event
fn http2_background_try_next(bg: &Http2Background) -> Option<Http2Event>
fn http2_background_is_closed(bg: &Http2Background) -> Bool
fn http2_background_stream_state(bg: &Http2Background, stream_id: Int) -> Int
fn http2_background_error(bg: &Http2Background) -> String
fn http2_background_wait_settings(bg: &Http2Background, timeout_ms: Int) -> String
fn http2_background_open_stream(bg: &Http2Background, headers: &List<Http2Header>, end_stream: Bool) -> Http2OpenResult
fn http2_background_open_extended_connect( bg: &Http2Background, protocol: &String, scheme: &String, path: &String, authority: &String, headers: &List<Http2Header>) -> Http2OpenResult
fn http2_background_send_headers(bg: &Http2Background, stream_id: Int, headers: &List<Http2Header>, end_stream: Bool) -> String
fn http2_background_send_data(bg: &Http2Background, stream_id: Int, data: &String, end_stream: Bool) -> String
fn http2_background_send_ping(bg: &Http2Background, data: &String) -> String
fn http2_background_reset(bg: &Http2Background, stream_id: Int, error_code: Int) -> Bool
fn http2_background_send_goaway(bg: &Http2Background, error_code: Int, debug: &String) -> String
fn http2_background_send_window_update( bg: &Http2Background, stream_id: Int, increment: Int) -> String
fn http2_background_close(bg: Http2Background) -> Int
```
