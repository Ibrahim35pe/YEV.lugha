# `std/https.yev`

YEV standard library: HTTPS client fetch and TLS file
server (written in YEV), over std/tls.yev + std/http.yev.

This is the layer the package registry runs on: `yevc`
fetches https:// registries through https_get_raw (with
full certificate verification against caller-supplied
trust anchors -- there is no skip-verify mode), publishes
and yanks through https_request_raw, and
`yevc registry serve` serves the registry through
https_serve_dynamic: this unit terminates TLS and frames
one HTTP request per connection, the host process (yevc)
decides the response (auth, ownership, signatures, yank,
audit) and hands the raw response back. https_serve_files
remains the static document-root server. All are also
usable directly.

Limits, stated plainly: one request per connection
(Connection: close), request headers capped at 64 KiB,
request bodies capped at 16 MiB on the dynamic server,
responses capped at 64 MiB on the client, no chunked
request bodies, no redirects (the caller decides), no
compression. The file server serves files under a
document root only: percent-decoded path segments that
are empty, "." or "..", or contain a backslash or NUL,
are refused, so a request cannot escape the root. The
dynamic server never touches the filesystem except its
IPC directory; routing and path safety are the host's.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, the example below imports:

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

- `struct HttpsRead`

## Constants

`HTTPS_MAX_RESPONSE`, `HTTPS_MAX_REQUEST`, `HTTPS_MAX_BODY`

## Functions

12 top-level functions. Methods on the types above are documented by their declarations in `std/https.yev` and by `yevc doc std/https.yev`.

```text
fn https_get_raw(dial_host: &String, port: Int, server_name: &String, ca_pem: &String, path: &String, host_header: &String) -> Result<String, String>
fn https_request_raw(dial_host: &String, port: Int, server_name: &String, ca_pem: &String, request: &String) -> Result<String, String>
fn https_decode_segment(segment: &String) -> String
fn https_docroot_path(docroot: &String, path: &String) -> String
fn https_content_type(path: &String) -> String
fn https_serve_one(conn: &mut TlsClient, docroot: &String) -> Unit
fn https_serve_files(port: Int, docroot: &String, cert_chain_pem: &String, private_key_pem: &String, max_requests: Int) -> Result<Int, String>
fn https_contains_ci(haystack: &String, needle: &String) -> Bool
fn https_read_request(conn: &mut TlsClient) -> HttpsRead
fn https_ready_field(text: &String, which: Int) -> Int
fn https_serve_dynamic_one(conn: &mut TlsClient, ipc_dir: &String, seq: Int) -> Unit
fn https_serve_dynamic(port: Int, ipc_dir: &String, cert_chain_pem: &String, private_key_pem: &String, max_requests: Int) -> Result<Int, String>
```
