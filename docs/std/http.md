# `std/http.yev`

YEV HTTP engine (written in YEV): minimal HTTP/1.1 server helpers
over the TCP syscalls. One request per connection, Connection: close.

Reading a request: tcp_recv returns at most one TCP segment
(4096 bytes here), so the server loops until the header block is
complete AND Content-Length body bytes have arrived, however the
request was fragmented. Limits are explicit: a header block over
64 KiB gets 431, a body over 16 MiB gets 413, a malformed request
line / Content-Length gets 400, and a non-chunked final
Transfer-Encoding gets 501 (chunked bodies are decoded by
the *_full and persistent buffered readers) -- never a silently
truncated request handed to the handler. "Expect: 100-continue"
is answered so clients that wait before sending the body proceed.

## Status

**(3) not yet complete in the documents' full sense** — component `http`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/http.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/http.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/http.yev (see docs/std/http.md).
// Build and run: yevc run examples/std/http.yev
// Expected stdout:
// status=Not Found
// method=GET
// path=/items
// query=page=2
import "../../std/http.yev";

fn main() -> Int {
    println("status=" + http_status_text(404));
    let request = "GET /items?page=2 HTTP/1.1\r\nHost: example.com\r\n\r\n";
    println("method=" + http_request_method(&request));
    println("path=" + http_request_path(&request));
    println("query=" + http_request_query(&request));
    return 0;
}
```

Output:

```output
status=Not Found
method=GET
path=/items
query=page=2
```

## Types

- `struct HttpRead`
- `struct HttpChunked`
- `struct HttpResponseParts`
- `struct HttpRange`
- `struct HttpBufferedRead`
- `struct HttpRanges`

## Constants

`HTTP_MAX_HEADER`, `HTTP_MAX_BODY`

## Functions

60 top-level functions. Methods on the types above are documented by their declarations in `std/http.yev` and by `yevc doc std/http.yev`.

```text
fn http_status_text(status: Int) -> String
fn http_safe_content_type(content_type: &String) -> String
fn http_response(status: Int, content_type: &String, body: &String) -> String
fn http_request_target(request: &String) -> String
fn http_request_path(request: &String) -> String
fn http_request_query(request: &String) -> String
fn http_request_method(request: &String) -> String
fn http_header_end(request: &String) -> Int
fn http_lower_byte(b: Int) -> Int
fn http_ascii_ieq(a: &String, b: &String) -> Bool
fn http_header_values(request: &String, name: &String) -> List<String>
fn http_header_value(request: &String, name: &String) -> String
fn http_header_combined(request: &String, name: &String) -> String
fn http_has_header(request: &String, name: &String) -> Bool
fn http_content_length(request: &String) -> Int
fn http_request_body(request: &String) -> String
fn http_join_chunks(chunks: &List<String>) -> String
fn http_read_request(client: Int) -> HttpRead
fn http_serve_once(port: Int, handler: fn(String) -> String) -> Bool
fn http_serve(port: Int, handler: fn(String) -> String) -> Bool
fn http_url_encode(s: &String) -> String
fn http_hex_digit(b: Int) -> Int
fn http_url_decode(s: &String, plus_as_space: Bool) -> String
fn http_query_param(query: &String, name: &String) -> String
fn http_query_has(query: &String, name: &String) -> Bool
fn http_cookie_value(header: &String, name: &String) -> String
fn http_status_class(status: Int) -> Int
fn http_build_client_request(method: &String, host: &String, target: &String, body: &String) -> String
fn http_client_roundtrip(host: &String, port: Int, request: &String) -> String
fn http_encode_chunked(body: &String, chunk_size: Int) -> String
fn http_chunked_incomplete() -> HttpChunked
fn http_chunked_invalid(message: &String) -> HttpChunked
fn http_decode_chunked(raw: &String) -> HttpChunked
fn http_is_chunked(message: &String) -> Bool
fn http_normalize_headers(header_block: &String, body_len: Int) -> String
fn http_read_request_full(client: Int) -> HttpRead
fn http_serve_once_full(port: Int, handler: fn(String) -> String) -> Bool
fn http_chunked_response(status: Int, content_type: &String, body: &String, chunk_size: Int) -> String
fn http_parse_response(raw: &String) -> HttpResponseParts
fn http_clone_response_parts(p: &HttpResponseParts) -> HttpResponseParts
fn http_client_roundtrip_full(host: &String, port: Int, request: &String) -> HttpResponseParts
fn http_request_version(request: &String) -> String
fn http_headers_valid(request: &String) -> Bool
fn http_response_with_headers(status: Int, content_type: &String, extra: &List<(String, String)>, body: &String) -> String
fn http_form_encode(pairs: &List<(String, String)>) -> String
fn http_form_component(s: &String) -> String
fn http_set_cookie(name: &String, value: &String, max_age: Int, path: &String, http_only: Bool, secure: Bool, same_site: &String) -> String
fn http_parse_range(header: &String, size: Int) -> HttpRange
fn http_accept_quality(accept: &String, media_type: &String) -> Int
fn http_parse_qvalue(text: &String) -> Int
fn http_etag_matches(if_none_match: &String, etag: &String) -> Bool
fn http_client_roundtrip_timeout(host: &String, port: Int, request: &String, timeout_ms: Int) -> String
fn http_wants_keep_alive(request: &String) -> Bool
fn http_with_connection(response: &String, keep_alive: Bool) -> String
fn http_head_response(response: &String) -> String
fn http_read_request_buffered(client: Int, buffered: &String) -> HttpBufferedRead
fn http_serve_keep_alive(port: Int, handler: fn(String) -> String, max_requests: Int, idle_timeout_ms: Int) -> Bool
fn http_ranges_bad() -> HttpRanges
fn http_parse_ranges(header: &String, size: Int) -> HttpRanges
fn http_multipart_ranges(body: &String, content_type: &String, ranges: &HttpRanges, boundary: &String) -> String
```
