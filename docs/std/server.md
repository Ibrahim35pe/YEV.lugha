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
"Expect: 100-continue" is answered). HEAD is answered from
the GET handler with the body stripped, OPTIONS automatically,
and 405 carries an Allow header. No TLS in this unit (see
std/https.yev) and no read timeout. Serving is sequential:
one connection at a time.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, the example below imports:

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
    return ServerResponse { status: 200, content_type: "text/plain", body: "hello", extra_headers: [] };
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

## Constants

`SERVER_MAX_HEADER`, `SERVER_MAX_BODY`, `SERVER_MAX_REQUESTS_PER_CONN`, `SERVER_WS_TEXT`, `SERVER_WS_BINARY`, `SERVER_WS_CLOSE`, `SERVER_WS_PING`, `SERVER_WS_PONG`

## Functions

110 top-level functions. Methods on the types above are documented by their declarations in `std/server.yev` and by `yevc doc std/server.yev`.

```text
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
```
