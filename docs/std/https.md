# `std/https.yev`

YEV standard library: HTTPS client fetch and TLS file
server (written in YEV), over std/tls.yev + std/http.yev
+ std/http2.yev.

This is the layer the package registry runs on: `yevc`
fetches https:// registries through https_get_raw (with
full certificate verification against caller-supplied
trust anchors -- there is no skip-verify mode), publishes
and yanks through https_request_raw, and
`yevc registry serve` serves the registry through
https_serve_dynamic: this unit terminates TLS, the host
process (yevc) decides each response (auth, ownership,
signatures, yank, audit) and hands the raw response
back. https_serve_files remains the static document-root
server. All are also usable directly.

Transports (closure batches 8-9): the dynamic server is
concurrent -- one spawned thread per connection, bounded
in flight, a socket timeout per connection so a silent
or slow client never blocks the others -- and speaks
both HTTP/2 (ALPN "h2", multiplexed streams per
connection via std/http2.yev) and HTTP/1.1 (ALPN
"http/1.1" or no ALPN, keep-alive with pipelining:
up to HTTPS_MAX_KEEPALIVE_REQUESTS requests per
connection, chunked request bodies decoded) on the
same port. The transport peer IP is injected for the
host as x-yev-internal-peer (client copies stripped)
on both transports, for per-IP rate limiting. An h2 stream is
translated to the same raw HTTP/1.1 request the host
already parses, and the host's raw response is
translated back, so registry policy is identical on
both transports. The client offers ALPN
["h2", "http/1.1"] and speaks whichever the server
negotiates (no ALPN = HTTP/1.1, as before); the raw
request/response interface callers see is unchanged.

Limits, stated plainly: request headers capped at
64 KiB on both transports, request bodies capped at
16 MiB on the dynamic server, responses capped at
64 MiB on the client, no redirects (the caller
decides). Content coding (gzip/deflate) is the host's
layer: this unit passes Accept-Encoding/Content-
Encoding through and the registry host codes bodies.
The static file server remains one request per
connection. The file server serves
files under a document root only: percent-decoded path
segments that are empty, "." or "..", or contain a
backslash or NUL, are refused, so a request cannot
escape the root. The dynamic server never touches the
filesystem except its IPC directory; routing and path
safety are the host's.

## Status

**(3) not yet complete in the documents' full sense** — component `https`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/https.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/https.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/https.yev (see docs/std/https.md).
// Build and run: yevc run examples/std/https.yev
// Expected stdout:
// content_type=text/html; charset=utf-8
// docroot=/srv/www/index.html
// segment=hello yev
import "../../std/https.yev";

fn main() -> Int {
    println("content_type=" + https_content_type(&"index.html"));
    println("docroot=" + https_docroot_path(&"/srv/www", &"/index.html"));
    println("segment=" + https_decode_segment(&"hello%20yev"));
    return 0;
}
```

Output:

```output
content_type=text/html; charset=utf-8
docroot=/srv/www/index.html
segment=hello yev
```

## Types

- `struct HttpsHead`
- `struct HttpsRead`

## Constants

`HTTPS_MAX_RESPONSE`, `HTTPS_MAX_REQUEST`, `HTTPS_MAX_BODY`, `HTTPS_MAX_CONNECTIONS`, `HTTPS_SOCKET_TIMEOUT_MS`, `HTTPS_MAX_KEEPALIVE_REQUESTS`

## Functions

29 top-level functions. Methods on the types above are documented by their declarations in `std/https.yev` and by `yevc doc std/https.yev`.

```text
fn https_clone(s: &String) -> String
fn https_lower(s: &String) -> String
fn https_trim(s: &String) -> String
fn https_field_safe(name: &String, value: &String) -> Bool
fn https_connection_specific(name: &String) -> Bool
fn https_parse_head(raw: &String) -> HttpsHead
fn https_line_token(line: &String, which: Int) -> String
fn https_parse_int(text: &String) -> Int
fn https_get_raw(dial_host: &String, port: Int, server_name: &String, ca_pem: &String, path: &String, host_header: &String) -> Result<String, String>
fn https_request_via_h2(accepted: TlsClient, server_name: &String, request: &String) -> Result<String, String>
fn https_request_raw(dial_host: &String, port: Int, server_name: &String, ca_pem: &String, request: &String) -> Result<String, String>
fn https_request_http1(accepted: TlsClient, request: &String) -> Result<String, String>
fn https_decode_segment(segment: &String) -> String
fn https_docroot_path(docroot: &String, path: &String) -> String
fn https_content_type(path: &String) -> String
fn https_serve_one(conn: &mut TlsClient, docroot: &String) -> Unit
fn https_serve_files(port: Int, docroot: &String, cert_chain_pem: &String, private_key_pem: &String, max_requests: Int) -> Result<Int, String>
fn https_contains_ci(haystack: &String, needle: &String) -> Bool
fn https_normalize_request(head: &String, body_len: Int, peer_ip: &String) -> String
fn https_read_buffered(conn: &mut TlsClient, buffered: &String, peer_ip: &String) -> HttpsRead
fn https_read_request(conn: &mut TlsClient) -> HttpsRead
fn https_ready_field(text: &String, which: Int) -> Int
fn https_ipc_exchange(ipc_dir: &String, seq: Int, raw_request: &String) -> String
fn https_h2_request_to_raw(request: &Http2Request, peer_ip: &String) -> String
fn https_raw_response_to_h2(raw: &String) -> Http2ServerResponse
fn https_h2_error(status: Int, message: &String) -> Http2ServerResponse
fn https_serve_dynamic_h2(conn: TlsClient, ipc_dir: &String, conn_seq: Int, peer_ip: &String) -> Unit
fn https_serve_dynamic_one(accepted: TlsClient, ipc_dir: &String, conn_seq: Int) -> Unit
fn https_serve_dynamic(port: Int, ipc_dir: &String, cert_chain_pem: &String, private_key_pem: &String, max_requests: Int) -> Result<Int, String>
```
