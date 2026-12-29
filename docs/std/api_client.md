# `std/api_client.yev`

YEV standard library: external JSON API client
(written in YEV), over std/https.yev + std/json.yev.

What a developer actually needs to call a public API
(Open-Meteo, Frankfurter, JSONPlaceholder, ...) from
YEV without secret keys and without another language:

let r = api_get_json(&"https://api.open-meteo.com/...");
if r.status == 200 { let doc = json_parse(&r.body); }

Honest behaviour, no silent fallbacks:
- TLS certificate verification is mandatory (the
https layer has no skip-verify mode). Trust anchors
come from $SSL_CERT_FILE, the system CA bundle, or --
on Android, which has no bundle file -- the system
trust store directory (/system/etc/security/cacerts,
or the Conscrypt APEX store), read one PEM per file.
Anchors our X.509 parser cannot parse are dropped
one by one (counted in api_ca_dropped) instead of
failing the whole bundle: 3 of 121 anchors in a
typical bundle are unparseable today, and dropping
them keeps verification real for the other 118.
- Accept-Encoding: identity is requested, so bodies
arrive as plain JSON (the https layer passes content
coding through; a gzipped body is reported, not
silently mis-parsed).
- Redirects (301/302/307/308) are followed up to 3
hops, https only.
- When https_proxy/HTTPS_PROXY/http_proxy is set in
the environment (corporate networks, sandboxes), the
connection goes through an HTTP CONNECT tunnel and
TLS runs over it end to end; credentials are read
from the environment at runtime, never embedded.
Without a proxy the host is dialled directly
(tcp_connect resolves names).
- Every failure is a named error string in the
response; status 0 means no HTTP response arrived.

## Status

**(3) not yet complete in the documents' full sense** — component `network`; audit basis: HTTPS JSON API client with verified TLS; live external services remain (media expansion). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/api_client.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/api_client.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/api_client.yev (see docs/std/api_client.md).
// Build and run: yevc run examples/std/api_client.yev
// Expected stdout:
// fmt1=10.6
// fmt2=53.88
// bad_url_status=0
import "../../std/api_client.yev";

fn main() -> Int {
    println("fmt1=" + api_fmt1(10.64));
    println("fmt2=" + api_fmt2(53.876));
    let bad = api_get_json(&"http://example.com/insecure");
    println("bad_url_status=" + to_string(bad.status));
    return 0;
}
```

Output:

```output
fmt1=10.6
fmt2=53.88
bad_url_status=0
```

## Types

- `struct ApiResponse`
- `struct ApiProxy`
- `struct ApiUrl`

## Functions

19 top-level functions. Methods on the types above are documented by their declarations in `std/api_client.yev` and by `yevc doc std/api_client.yev`.

```text
fn api_fail(error: &String) -> ApiResponse
fn api_find_from(s: &String, needle: &String, start: Int) -> Int
fn api_env(name: &String) -> String
fn api_filter_ca(pem: &String) -> (String, Int)
fn api_ca_from_dir(dir: &String) -> (String, Int)
fn api_ca_bundle() -> (String, Int)
fn api_parse_int(text: &String) -> Int
fn api_proxy_from_env() -> ApiProxy
fn api_connect_tunnel(proxy: &ApiProxy, host: &String, port: Int) -> (Int, String)
fn api_parse_url(url: &String) -> ApiUrl
fn api_status_of(raw: &String) -> Int
fn api_get_once(url: &String, ca_pem: &String, ca_dropped: Int) -> ApiResponse
fn api_get_json(url: &String) -> ApiResponse
fn api_json_child(doc: &Json, key: &String) -> Json
fn api_json_num(doc: &Json, key: &String) -> Float
fn api_json_str(doc: &Json, key: &String) -> String
fn api_fmt1(value: Float) -> String
fn api_fmt2(value: Float) -> String
fn api_fmt4(value: Float) -> String
```
