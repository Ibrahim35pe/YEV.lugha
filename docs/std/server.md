# `std/server.yev`

YEV standard library: HTTP server with routing and middleware
(written in YEV, directly over the TCP primitives).

var srv = server_new();
server_use(&mut srv, auth_middleware);
server_get(&mut srv, &"/users/:id", show_user);
server_serve(&srv, 8080);

Route patterns are '/'-separated; a ":name" segment captures
one path segment into the request (server_param), and a final
"*" segment matches the rest of the path. Matching is exact
per segment otherwise (percent-encoding is NOT decoded in the
path, so "/a%20b" and "/a b" are different routes). Empty
segments are ignored, so "/hello/", "//hello" and "/hello"
are the same route, and "/" is the empty-segment root.

Middleware runs in registration order before routing; each
returns Option<ServerResponse>: Some short-circuits with that
response, None passes the request on. Handlers and middleware
receive the request by value (a copy they may keep).

Wire behaviour: HTTP/1.1; connections close after each
response unless the client explicitly asks for keep-alive
(Connection: keep-alive), in which case up to 100 requests
are served on the connection with pipelined bytes carried
over. (Close-by-default preserves this unit's original
behaviour for clients that read to EOF; there is no read
timeout, so a keep-alive connection held idle blocks the
sequential server.) Requests are
read until the header block plus the body have arrived,
however fragmented; bodies may be Content-Length or chunked
(limits: 64 KiB headers -> 431, 16 MiB decoded body -> 413,
malformed request line / Content-Length / chunk framing ->
400, non-chunked Transfer-Encoding -> 501, Content-Length
together with Transfer-Encoding -> 400;
"Expect: 100-continue" is answered, any other Expect ->
417; the request line must carry HTTP/1.0 or HTTP/1.1 and
header lines must be well-formed (no obs-fold, no space
before the colon, no control bytes, at most one Host);
the serving paths additionally require exactly one Host
on HTTP/1.1). HEAD is answered from
the GET handler with the body stripped, OPTIONS automatically,
and 405 carries an Allow header. Plain serving is sequential
(server_serve_concurrent_n for thread-per-connection).

Closure batch 11 (stage 4): TLS + HTTP/2 integration --
server_serve_tls_n / server_serve_tls_concurrent_n serve
the same router/middleware over TLS, ALPN "h2" (HTTP/2,
multiplexed streams via std/http2.yev) or "http/1.1"
(keep-alive, chunked bodies, same limits as plain), so a
Server needs no changes to gain HTTPS.

## Status

**(3) not yet complete in the documents' full sense** — component `server`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/server.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/server.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/server.yev (see docs/std/server.md).
// Build and run: yevc run examples/std/server.yev
// Expected stdout:
// routes=1
import "../../std/server.yev";

fn hello(request: ServerRequest) -> ServerResponse {
    return ServerResponse {
        status: 200,
        content_type: "text/plain",
        body: "hello",
        extra_headers: []
    };
}

fn main() -> Int {
    var srv = server_new();
    server_get(&mut srv, &"/hello", hello);
    println("routes=" + to_string(server_route_count(&srv)));
    return 0;
}
```

Output:

```output
routes=1
```

## Types

- `struct ServerRequest`
- `struct ServerResponse`
- `struct Server`
- `struct ServerRead`
- `struct ServerBuffer`
- `struct ServerConnRead`
- `struct ServerRange`
- `struct ServerChunked`
- `struct ServerBasicAuth`
- `struct ServerPart`
- `struct ServerMultipart`
- `struct ServerOptions`
- `struct ServerBitWriter`
- `struct ServerWsFrame`
- `struct ServerRanges`
- `struct ServerStats`
- `struct ServerRateLimiter`
- `struct ServerStream`
- `struct ServerPeerLimiter`
- `struct ServerTlsStream`
- `struct ServerH2Stream`
- `struct ServerBitReader`
- `struct ServerHuffman`

## Constants

`SERVER_MAX_HEADER`, `SERVER_MAX_BODY`, `SERVER_MAX_REQUESTS_PER_CONN`, `SERVER_WS_TEXT`, `SERVER_WS_BINARY`, `SERVER_WS_CLOSE`, `SERVER_WS_PING`, `SERVER_WS_PONG`

## Functions

247 top-level functions. Methods on the types above are documented by their declarations in `std/server.yev` and by `yevc doc std/server.yev`.

```text
fn server_slice_boundary(data: &String, at: Int) -> Bool
fn server_byte_slice(data: &String, start: Int, end: Int) -> String
fn server_new() -> Server
fn server_copy_string(s: &String) -> String
fn server_join_pieces(parts: List<String>) -> String
fn server_route(srv: &mut Server, method: &String, pattern: &String, handler: fn(ServerRequest) -> ServerResponse) -> Unit
fn server_get(srv: &mut Server, pattern: &String, handler: fn(ServerRequest) -> ServerResponse) -> Unit
fn server_post(srv: &mut Server, pattern: &String, handler: fn(ServerRequest) -> ServerResponse) -> Unit
fn server_put(srv: &mut Server, pattern: &String, handler: fn(ServerRequest) -> ServerResponse) -> Unit
fn server_delete(srv: &mut Server, pattern: &String, handler: fn(ServerRequest) -> ServerResponse) -> Unit
fn server_use(srv: &mut Server, middleware: fn(ServerRequest) -> Option<ServerResponse>) -> Unit
fn server_route_count(srv: &Server) -> Int
fn server_response_new(status: Int, content_type: &String, body: &String) -> ServerResponse
fn server_text(status: Int, body: &String) -> ServerResponse
fn server_html(status: Int, body: &String) -> ServerResponse
fn server_json(status: Int, body: &String) -> ServerResponse
fn server_ok(body: &String) -> ServerResponse
fn server_not_found() -> ServerResponse
fn server_response_header(resp: &mut ServerResponse, name: &String, value: &String) -> Bool
fn server_status_text(status: Int) -> String
fn server_safe_content_type(content_type: &String) -> String
fn server_format_response(resp: &ServerResponse) -> String
fn server_copy_request(req: &ServerRequest) -> ServerRequest
fn server_param(req: &ServerRequest, name: &String) -> String
fn server_lower_byte(b: Int) -> Int
fn server_header(req: &ServerRequest, name: &String) -> String
fn server_hex_value(b: Int) -> Int
fn server_url_decode(s: &String) -> String
fn server_query_param(req: &ServerRequest, name: &String) -> String
fn server_split_path(path: &String) -> List<String>
fn server_match_pattern(pattern: &String, path: &String, names: &mut List<String>, values: &mut List<String>) -> Bool
fn server_dispatch(srv: &Server, req: ServerRequest) -> ServerResponse
fn server_header_end(raw: &String) -> Int
fn server_has_header(raw: &String, name: &String) -> Bool
fn server_content_length(raw: &String) -> Int
fn server_parse_request(raw: &String) -> Option<ServerRequest>
fn server_conn_error(status: Int, message: &String) -> ServerConnRead
fn server_header_has_token(req: &ServerRequest, name: &String, token: &String) -> Bool
fn server_read_conn(client: Int, buffer: &mut ServerBuffer) -> ServerConnRead
fn server_read_conn_deadline(client: Int, buffer: &mut ServerBuffer, deadline_abs_ms: Int) -> ServerConnRead
fn server_read_conn_deadline_cap(client: Int, buffer: &mut ServerBuffer, deadline_abs_ms: Int, per_recv_cap_ms: Int) -> ServerConnRead
fn server_read_request(client: Int) -> ServerRead
fn server_copy_chunks(chunks: &List<String>) -> List<String>
fn server_ascii_ieq(a: &String, b: &String) -> Bool
fn server_handle_client_n(srv: &Server, client: Int, max_requests: Int) -> Int
fn server_handle_client(srv: &Server, client: Int) -> Unit
fn server_serve_n(srv: &Server, port: Int, n: Int) -> Bool
fn server_serve_once(srv: &Server, port: Int) -> Bool
fn server_serve(srv: &Server, port: Int) -> Bool
fn server_redirect(status: Int, location: &String) -> ServerResponse
fn server_set_cookie(resp: ServerResponse, name: &String, value: &String, max_age_s: Int, http_only: Bool, secure: Bool, same_site: &String) -> ServerResponse
fn server_etag(body: &String) -> String
fn server_conditional(req: &ServerRequest, body: &String) -> ServerResponse
fn server_cors(resp: ServerResponse, origin: &String, methods: &String) -> ServerResponse
fn server_range_none() -> ServerRange
fn server_parse_range_number(text: &String, start: Int, end: Int) -> Int
fn server_range_parse(req: &ServerRequest, total: Int) -> ServerRange
fn server_range_response(req: &ServerRequest, content_type: &String, body: &String) -> ServerResponse
fn server_status_text_full(status: Int) -> String
fn server_format_response_full(resp: &ServerResponse) -> String
fn server_find_substring(haystack: &String, needle: &String, from: Int) -> Int
fn server_trim(s: &String) -> String
fn server_decode_chunked(raw: &String, start: Int) -> ServerChunked
fn server_format_response_chunked(resp: &ServerResponse) -> String
fn server_format_response_conn(resp: &ServerResponse, keep_alive: Bool, head_only: Bool) -> String
fn server_wants_keep_alive(raw: &String) -> Bool
fn server_url_encode(s: &String) -> String
fn server_percent_decode(s: &String) -> String
fn server_pairs_values(text: &String, name: &String) -> List<String>
fn server_query_params(req: &ServerRequest, name: &String) -> List<String>
fn server_content_type_is(req: &ServerRequest, media_type: &String) -> Bool
fn server_form_params(req: &ServerRequest, name: &String) -> List<String>
fn server_form_param(req: &ServerRequest, name: &String) -> String
fn server_cookie(req: &ServerRequest, name: &String) -> String
fn server_base64_value(b: Int) -> Int
fn server_basic_auth(req: &ServerRequest) -> ServerBasicAuth
fn server_bearer_token(req: &ServerRequest) -> String
fn server_disposition_param(disposition: &String, param: &String) -> String
fn server_parse_multipart(req: &ServerRequest) -> ServerMultipart
fn server_multipart_part(parsed: &ServerMultipart, name: &String) -> ServerPart
fn server_mime_type(path: &String) -> String
fn server_static_file(root: &String, req: &ServerRequest) -> ServerResponse
fn server_no_content() -> ServerResponse
fn server_created(body: &String) -> ServerResponse
fn server_json_escape(s: &String) -> String
fn server_sse_event(event: &String, data: &String) -> String
fn server_clone(srv: &Server) -> Server
fn server_options() -> ServerOptions
fn server_handle_client_opts(srv: &Server, client: Int, options: &ServerOptions) -> Int
fn server_serve_concurrent_n(srv: &Server, port: Int, total_requests: Int, options: &ServerOptions) -> Bool
fn server_serve_concurrent_listener(srv: &Server, listener: Int, total_requests: Int, options: &ServerOptions) -> Bool
fn server_crc32(data: &String) -> Int
fn server_bits_push(w: &mut ServerBitWriter, value: Int, count: Int) -> Unit
fn server_bits_push_code(w: &mut ServerBitWriter, code: Int, count: Int) -> Unit
fn server_deflate_fixed_literal(w: &mut ServerBitWriter, symbol: Int) -> Unit
fn server_deflate_length_code(length: Int) -> Int
fn server_deflate_length_extra(symbol: Int) -> Int
fn server_deflate_length_base(symbol: Int) -> Int
fn server_deflate_distance_code(distance: Int) -> Int
fn server_deflate_distance_extra(code: Int) -> Int
fn server_deflate_distance_base(code: Int) -> Int
fn server_deflate(data: &String) -> String
fn server_gzip(data: &String) -> String
fn server_gzip_response(request: &ServerRequest, response: &ServerResponse) -> ServerResponse
fn server_sha1_hex(data: &String) -> String
fn server_rotl32(x: Int, n: Int) -> Int
fn server_sha1(data: &String) -> String
fn server_base64(data: &String) -> String
fn server_websocket_accept(key: &String) -> String
fn server_is_websocket_upgrade(request: &ServerRequest) -> Bool
fn server_websocket_handshake(request: &ServerRequest) -> String
fn server_websocket_frame(opcode: Int, payload: &String) -> String
fn server_ws_incomplete() -> ServerWsFrame
fn server_ws_error(message: &String) -> ServerWsFrame
fn server_websocket_decode(data: &String) -> ServerWsFrame
fn server_ws_protocol_close(client: Int) -> Unit
fn server_serve_websocket_n( port: Int, max_messages: Int, read_timeout_ms: Int, handler: fn(&String) -> Option<String>) -> Int
fn server_copy_tls_config(config: &TlsServerConfig) -> TlsServerConfig
fn server_tls_config_ready(config: &TlsServerConfig) -> TlsServerConfig
fn server_read_tls_conn(conn: &mut TlsClient, buffer: &mut ServerBuffer) -> ServerConnRead
fn server_read_tls_conn_deadline(conn: &mut TlsClient, buffer: &mut ServerBuffer, deadline_abs_ms: Int) -> ServerConnRead
fn server_read_tls_conn_deadline_cap(conn: &mut TlsClient, buffer: &mut ServerBuffer, deadline_abs_ms: Int, per_recv_cap_ms: Int) -> ServerConnRead
fn server_handle_tls_http1(srv: &Server, conn: &mut TlsClient, max_requests: Int) -> Int
fn server_lower_string(s: &String) -> String
fn server_dispatch_h2(srv: &Server, request: &Http2Request) -> Http2ServerResponse
fn server_handle_tls_h2(srv: &Server, conn: TlsClient) -> Int
fn server_handle_tls_h2_push(srv: &Server, conn: TlsClient, enable_push: Bool) -> Int
fn server_handle_tls_conn(srv: &Server, fd: Int, config: &TlsServerConfig, options: &ServerOptions) -> Int
fn server_handle_tls_conn_push(srv: &Server, fd: Int, config: &TlsServerConfig, options: &ServerOptions, enable_push: Bool) -> Int
fn server_tls_credentials_ok(config: &TlsServerConfig) -> Bool
fn server_serve_tls_n(srv: &Server, port: Int, config: &TlsServerConfig, n: Int) -> Bool
fn server_serve_tls_concurrent_n(srv: &Server, port: Int, config: &TlsServerConfig, n: Int, options: &ServerOptions) -> Bool
fn server_serve_tls_concurrent_push_n( srv: &Server, port: Int, config: &TlsServerConfig, n: Int, options: &ServerOptions) -> Bool
fn server_serve_tls_concurrent_push_inner( srv: &Server, port: Int, config: &TlsServerConfig, n: Int, options: &ServerOptions, enable_push: Bool) -> Bool
fn server_serve_tls_concurrent_listener( srv: &Server, listener: Int, config: &TlsServerConfig, n: Int, options: &ServerOptions, enable_push: Bool) -> Bool
fn server_link_entries(value: &String) -> List<String>
fn server_link_preload_paths( extra_headers: &List<String>) -> List<String>
fn server_router_pushes(srv: &Server, parent_path: &String, response: &ServerResponse) -> List<Http2PushResource>
fn server_router_pushes_h2(srv: &Server, request: &Http2Request, response: &Http2ServerResponse) -> List<Http2PushResource>
fn server_serve_tls_push_n(srv: &Server, port: Int, config: &TlsServerConfig, n: Int) -> Bool
fn server_websocket_handshake_subprotocol( request: &ServerRequest, supported: &List<String>) -> String
fn server_ws_tls_protocol_close( conn: &mut TlsClient) -> Unit
fn server_ws_tls_loop(conn: &mut TlsClient, rest_in: &String, max_messages: Int, handler: fn(&String) -> Option<String>) -> Int
fn server_ws_tls_config(config: &TlsServerConfig) -> TlsServerConfig
fn server_serve_websocket_tls_n( port: Int, config: &TlsServerConfig, max_messages: Int, read_timeout_ms: Int, handler: fn(&String) -> Option<String>) -> Int
fn server_serve_websocket_tls_subprotocol_n( port: Int, config: &TlsServerConfig, max_messages: Int, read_timeout_ms: Int, supported: &List<String>, handler: fn(&String) -> Option<String>) -> Int
fn server_serve_tls_websocket_n( srv: &Server, port: Int, config: &TlsServerConfig, n: Int, max_messages: Int, read_timeout_ms: Int, supported: &List<String>, handler: fn(&String) -> Option<String>) -> Bool
fn server_ct_equal(a: &String, b: &String) -> Bool
fn server_basic_auth_check(req: &ServerRequest, username: &String, password: &String) -> Bool
fn server_bearer_token_check(req: &ServerRequest, token: &String) -> Bool
fn server_is_tchar(b: Int) -> Bool
fn server_headers_well_formed(headers_raw: &String) -> Bool
fn server_request_host_ok(raw: &String) -> Bool
fn server_header_all(req: &ServerRequest, name: &String) -> List<String>
fn server_te_chunked_only(req: &ServerRequest) -> Bool
fn server_status_no_body(status: Int) -> Bool
fn server_wire_body_len(status: Int, body_len: Int) -> Int
fn server_extra_header_name_is(header: &String, name: &String) -> Bool
fn server_extra_header_safe(header: &String) -> Bool
fn server_accepts_gzip(req: &ServerRequest) -> Bool
fn server_parse_q_milli(text: &String) -> Int
fn server_etag_matches(req: &ServerRequest, tag: &String) -> Bool
fn server_ranges_parse(req: &ServerRequest, total: Int) -> ServerRanges
fn server_range_spec(spec: &String, total: Int) -> ServerRange
fn server_multipart_range_response(ranges: &ServerRanges, content_type: &String, body: &String) -> ServerResponse
fn server_serve_opts_n(srv: &Server, port: Int, n: Int, options: &ServerOptions) -> Bool
fn server_serve_addr_n(srv: &Server, host: &String, port: Int, n: Int) -> Bool
fn server_serve6_n(srv: &Server, port: Int, n: Int) -> Bool
fn server_serve_concurrent_addr_n(srv: &Server, host: &String, port: Int, total_requests: Int, options: &ServerOptions) -> Bool
fn server_serve_tls_addr_n(srv: &Server, host: &String, port: Int, config: &TlsServerConfig, n: Int) -> Bool
fn server_serve_tls6_n(srv: &Server, port: Int, config: &TlsServerConfig, n: Int) -> Bool
fn server_stats_new() -> ServerStats
fn server_handle_client_stats(srv: &Server, client: Int, max_requests: Int, options: &ServerOptions) -> ServerStats
fn server_stats_add(into: &mut ServerStats, from: &ServerStats) -> Unit
fn server_serve_stats_n(srv: &Server, port: Int, n: Int, options: &ServerOptions) -> ServerStats
fn server_serve_until(srv: &Server, port: Int, options: &ServerOptions, stop: Channel<Int>) -> ServerStats
fn server_access_log_line(req: &ServerRequest, status: Int, bytes_sent: Int) -> String
fn server_cors_preflight(req: &ServerRequest, allowed_origin: &String, allowed_methods: &String, allowed_headers: &String, max_age_seconds: Int) -> Option<ServerResponse>
fn server_rate_limiter(capacity: Int, refill_per_second: Int) -> ServerRateLimiter
fn server_rate_allow(limiter: &mut ServerRateLimiter, now_ms: Int) -> Bool
fn server_rate_allow_now(limiter: &mut ServerRateLimiter) -> Bool
fn server_dispatch_rate_limited(srv: &Server, req: ServerRequest, limiter: &mut ServerRateLimiter, now_ms: Int) -> ServerResponse
fn server_stream_begin(stream: &mut ServerStream, status: Int, content_type: &String) -> Bool
fn server_stream_write(stream: &mut ServerStream, chunk: &String) -> Bool
fn server_stream_end(stream: &mut ServerStream) -> Bool
fn server_stream_peer_host(stream: &ServerStream) -> String
fn server_serve_streaming_n( handler: fn(ServerRequest, &mut ServerStream) -> Unit, port: Int, n: Int, options: &ServerOptions) -> ServerStats
fn server_http_date(now_ms: Int) -> String
fn server_pad2(value: Int) -> String
fn server_pad_year(year: Int) -> String
fn server_date_header_value() -> String
fn server_parse_uint(text: &String) -> Int
fn server_response_has_date(resp: &ServerResponse) -> Bool
fn server_stream_header(stream: &mut ServerStream, name: &String, value: &String) -> Bool
fn server_peer_limiter(capacity: Int, refill_per_second: Int, max_peers: Int) -> ServerPeerLimiter
fn server_peer_rate_allow(limiter: &mut ServerPeerLimiter, peer: &String, now_ms: Int) -> Bool
fn server_peer_count(limiter: &ServerPeerLimiter) -> Int
fn server_dispatch_peer_rate_limited( srv: &Server, req: ServerRequest, peer: &String, limiter: &mut ServerPeerLimiter, now_ms: Int) -> ServerResponse
fn server_handle_client_full( srv: &Server, client: Int, max_requests: Int, options: &ServerOptions, deadline_ms: Int, limiter: &mut ServerPeerLimiter) -> ServerStats
fn server_no_peer_limiter() -> ServerPeerLimiter
fn server_serve_deadline_n(srv: &Server, port: Int, n: Int, options: &ServerOptions, deadline_ms: Int) -> ServerStats
fn server_serve_peer_limited_n( srv: &Server, port: Int, n: Int, options: &ServerOptions, deadline_ms: Int, limiter: &mut ServerPeerLimiter) -> ServerStats
fn server_serve_full_n(srv: &Server, port: Int, n: Int, options: &ServerOptions, deadline_ms: Int, limiter: &mut ServerPeerLimiter) -> ServerStats
fn server_serve_concurrent_stats_n( srv: &Server, port: Int, total_requests: Int, options: &ServerOptions, deadline_ms: Int) -> ServerStats
fn server_serve_concurrent_until( srv: &Server, port: Int, options: &ServerOptions, deadline_ms: Int, stop: Channel<Int>) -> ServerStats
fn server_concurrent_listener_stats( srv: &Server, listener: Int, total_requests: Int, options: &ServerOptions, deadline_ms: Int, stop: Channel<Int>, until_stop: Bool) -> ServerStats
fn server_handle_tls_http1_full( srv: &Server, conn: &mut TlsClient, max_requests: Int, options: &ServerOptions, deadline_ms: Int, limiter: &mut ServerPeerLimiter) -> ServerStats
fn server_handle_tls_conn_full( srv: &Server, fd: Int, config: &TlsServerConfig, options: &ServerOptions, deadline_ms: Int, limiter: &mut ServerPeerLimiter) -> ServerStats
fn server_serve_tls_stats_n( srv: &Server, port: Int, config: &TlsServerConfig, n: Int, options: &ServerOptions, deadline_ms: Int) -> ServerStats
fn server_serve_tls_peer_limited_n( srv: &Server, port: Int, config: &TlsServerConfig, n: Int, options: &ServerOptions, deadline_ms: Int, limiter: &mut ServerPeerLimiter) -> ServerStats
fn server_serve_tls_full_n( srv: &Server, port: Int, config: &TlsServerConfig, n: Int, options: &ServerOptions, deadline_ms: Int, limiter: &mut ServerPeerLimiter) -> ServerStats
fn server_serve_tls_until( srv: &Server, port: Int, config: &TlsServerConfig, options: &ServerOptions, deadline_ms: Int, stop: Channel<Int>) -> ServerStats
fn server_serve_tls_concurrent_stats_n( srv: &Server, port: Int, config: &TlsServerConfig, n: Int, options: &ServerOptions, deadline_ms: Int) -> ServerStats
fn server_serve_tls_concurrent_until( srv: &Server, port: Int, config: &TlsServerConfig, options: &ServerOptions, deadline_ms: Int, stop: Channel<Int>) -> ServerStats
fn server_tls_concurrent_listener_stats( srv: &Server, listener: Int, config: &TlsServerConfig, n: Int, options: &ServerOptions, deadline_ms: Int, stop: Channel<Int>, until_stop: Bool) -> ServerStats
fn server_tls_stream_header(stream: &mut ServerTlsStream, name: &String, value: &String) -> Bool
fn server_tls_stream_begin(stream: &mut ServerTlsStream, status: Int, content_type: &String) -> Bool
fn server_chunk_frame(chunk: &String) -> String
fn server_tls_stream_write(stream: &mut ServerTlsStream, chunk: &String) -> Bool
fn server_tls_stream_end(stream: &mut ServerTlsStream) -> Bool
fn server_serve_streaming_tls_n( handler: fn(ServerRequest, &mut ServerTlsStream) -> Unit, port: Int, config: &TlsServerConfig, n: Int, options: &ServerOptions, deadline_ms: Int) -> ServerStats
fn server_h2_stream_new() -> ServerH2Stream
fn server_h2_stream_header(stream: &mut ServerH2Stream, name: &String, value: &String) -> Bool
fn server_h2_stream_begin(stream: &mut ServerH2Stream, status: Int, content_type: &String) -> Bool
fn server_h2_stream_write(stream: &mut ServerH2Stream, chunk: &String) -> Bool
fn server_h2_stream_end(stream: &mut ServerH2Stream) -> Bool
fn server_request_from_h2(request: &Http2Request) -> ServerRequest
fn server_h2_stream_send(conn: &mut Http2Conn, stream_id: Int, stream: &ServerH2Stream, head_only: Bool) -> String
fn server_serve_streaming_h2_n( handler: fn(ServerRequest, &mut ServerH2Stream) -> Unit, port: Int, config: &TlsServerConfig, n: Int, options: &ServerOptions) -> ServerStats
fn server_h2_stream_dispatch( conn: &mut Http2Conn, handlers: &List<fn(ServerRequest, &mut ServerH2Stream) -> Unit>, assembly: &Http2Assembly, stats: &mut ServerStats) -> Unit
fn server_stream_static_file( stream: &mut ServerStream, root: &String, req: &ServerRequest, chunk_size: Int) -> Bool
fn server_tls_stream_static_file( stream: &mut ServerTlsStream, root: &String, req: &ServerRequest, chunk_size: Int) -> Bool
fn server_h2_stream_static_file( stream: &mut ServerH2Stream, root: &String, req: &ServerRequest, chunk_size: Int) -> Bool
fn server_bits_read(r: &mut ServerBitReader, count: Int) -> Int
fn server_huffman_build(lengths: &List<Int>) -> ServerHuffman
fn server_huffman_decode(r: &mut ServerBitReader, h: &ServerHuffman) -> Int
fn server_inflate_lengths() -> List<Int>
fn server_inflate_length_extra() -> List<Int>
fn server_inflate_distances() -> List<Int>
fn server_inflate_distance_extra() -> List<Int>
fn server_inflate(data: &String, max_out: Int) -> Option<String>
fn server_ws_pmd_decompress(payload: &String) -> Option<String>
fn server_ws_pmd_compress(payload: &String) -> String
fn server_ws_offers_deflate(req: &ServerRequest) -> Bool
fn server_websocket_frame_rsv1(opcode: Int, payload: &String) -> String
fn server_serve_websocket_deflate_n( port: Int, max_messages: Int, read_timeout_ms: Int, handler: fn(&String) -> Option<String>) -> Int
fn server_ws_send_reply(client: Int, opcode: Int, reply: &String, use_deflate: Bool) -> Unit
```
