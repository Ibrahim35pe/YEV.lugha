# `std/cloud.yev`

YEV cloud engine (written in YEV): an HTTP/1.1 client for
simple cloud-style services, over the TCP syscalls, with
bounded retries (exponential backoff) and HMAC-SHA256 request
signing. Responses may be Content-Length or chunked; both are
decoded. One request per connection (Connection: close).

Signing: when a secret is configured, every request carries
X-Yev-Timestamp: <unix ms>
X-Yev-Signature: sha256=<HMAC-SHA256 hex>
over the canonical string "METHOD\nPATH\nTIMESTAMP\nBODY"
(cloud_canonical), so a server holding the same secret can
verify method, path, freshness and body. An API key, when set,
is sent as X-Api-Key.

Closure12: https:// works over std/tls.yev with mandatory
certificate + hostname verification against a caller-supplied
CA bundle (cloud_set_tls / cloud_client_from_url_tls; there is
no skip-verify mode and no silent downgrade to http), and
keep-alive connection pooling (cloud_set_keep_alive) reuses
one plain or TLS connection across requests, with a single
stale-connection retry for idempotent methods. The retry
policy covers connect failures, empty replies, 429 and 5xx.
Closure14: mTLS client certificates (cloud_set_mtls /
cloud_set_client_cert / cloud_client_from_url_mtls) on
both the one-shot and pooled paths; an incomplete
cert/key pair is refused by name. Closure16: HTTP/2 in
this client, opt-in via cloud_set_http2 -- ALPN offers
h2 first and falls back to HTTP/1.1. Closure17: with
keep-alive on, an h2-negotiated connection is pooled
and reused across requests (pool_opened/pool_reused
count it, a stale pooled connection is retried once
for idempotent methods, GOAWAY drops the pool);
without keep-alive an h2 request still uses one
connection and closes it. Closure18: when the peer
declines h2 (http/1.1 or no ALPN), HTTP/1.1 is spoken
on the already-open connection as the pooled
connection and the decline is remembered
(h2_declined), so no request reconnects just to fall
back; cloud_set_http2 re-offers h2. Closure27-e:
cloud_request_batch multiplexes a batch of requests
concurrently on the pooled h2/h2c connection (every
stream opened before any response is collected).
Closure33-b: batch DATA frames interleave
chunk-by-chunk across streams (a large body no
longer blocks the streams behind it while its
flow-control window is closed);
cloud_request_batch_full adds the retry/redirect
rounds of cloud_request_full to a whole batch; and
cloud_set_batch_parallel makes the HTTP/1.1 form of
a batch run over several connections at once
instead of sequentially on the pooled one. The
end of the unit carries the ch.18 decision/state
layer: content-addressed build-cache keys and
verified cache get/put over this client, a
distributed-build job state machine, and CI status
aggregation. No hosted cloud, worker fleet, or CI
service is claimed: those are external (see
docs/closure33-b.md).

## Status

**(3) not yet complete in the documents' full sense** — component `cloud`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cloud.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/cloud.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cloud.yev (see docs/std/cloud.md).
// Build and run: yevc run examples/std/cloud.yev
// Expected stdout:
// canonical=GET
// /items
// 1000
//
// method_ok=true
// header_safe=true
// url_error=
import "../../std/cloud.yev";

fn main() -> Int {
    let url = cloud_parse_url(&"http://example.com:8080/items");
    println("canonical=" + cloud_canonical(&"GET", &"/items", 1000, &""));
    println("method_ok=" + to_string(cloud_method_valid(&"GET")));
    println("header_safe=" + to_string(cloud_header_safe(&"text/plain")));
    println("url_error=" + url.error);
    return 0;
}
```

Output:

```output
canonical=GET
/items
1000

method_ok=true
header_safe=true
url_error=
```

## Types

- `struct CloudClient`
- `struct CloudResponse`
- `struct CloudUrl`
- `struct CloudClientResult`
- `struct CloudChunked`
- `struct CloudHeader`
- `struct CloudFullResponse`
- `struct CloudAttemptEx`
- `struct CloudQuery`
- `struct CloudJsonString`
- `struct CloudJsonInt`
- `struct CloudJsonSpan`
- `struct CloudH2Ensure`
- `struct CloudBatchRequest`
- `struct CloudBatchWorkerResult`
- `struct CloudSigv4Canonical`
- `struct CloudPresignVerdict`
- `struct CloudS3Credentials`
- `struct CloudMultipartResult`
- `struct CloudCacheResult`
- `struct CloudBuildJob`

## Constants

`CLOUD_JOB_QUEUED`, `CLOUD_JOB_RUNNING`, `CLOUD_JOB_SUCCEEDED`, `CLOUD_JOB_FAILED`, `CLOUD_JOB_CANCELLED`

## Functions

146 top-level functions. Methods on the types above are documented by their declarations in `std/cloud.yev` and by `yevc doc std/cloud.yev`.

```text
fn cloud_copy(s: &String) -> String
fn cloud_empty_tls() -> TlsClient
fn cloud_empty_h2() -> Http2Conn
fn cloud_client_new(host: &String, port: Int) -> CloudClient
fn cloud_configure(client: &mut CloudClient, api_key: &String, secret: &String, max_retries: Int, backoff_ms: Int) -> Unit
fn cloud_lower_ascii(s: &String) -> String
fn cloud_url_error(tls: Bool, message: &String) -> CloudUrl
fn cloud_parse_url(url: &String) -> CloudUrl
fn cloud_client_from_url(url: &String) -> CloudClientResult
fn cloud_hex_bytes(bytes: &List<Int>) -> String
fn cloud_hmac_sha256_hex(secret: &String, message: &String) -> String
fn cloud_canonical(method: &String, path: &String, timestamp: Int, body: &String) -> String
fn cloud_sign(secret: &String, method: &String, path: &String, timestamp: Int, body: &String) -> String
fn cloud_signature_valid(secret: &String, method: &String, path: &String, timestamp: Int, body: &String, signature: &String) -> Bool
fn cloud_header_safe(value: &String) -> Bool
fn cloud_method_valid(method: &String) -> Bool
fn cloud_should_retry(status: Int) -> Bool
fn cloud_full_path(client: &CloudClient, path: &String) -> String
fn cloud_build_request(client: &CloudClient, method: &String, path: &String, body: &String, timestamp: Int) -> String
fn cloud_response_status(raw: &String) -> Int
fn cloud_hex_value(b: Int) -> Int
fn cloud_decode_chunked(raw: &String) -> CloudChunked
fn cloud_response_body(raw: &String) -> String
fn cloud_response_complete(raw: &String) -> Bool
fn cloud_attempt(client: &CloudClient, method: &String, path: &String, body: &String) -> CloudResponse
fn cloud_request(client: &mut CloudClient, method: &String, path: &String, body: &String) -> CloudResponse
fn cloud_get(client: &mut CloudClient, path: &String) -> CloudResponse
fn cloud_post(client: &mut CloudClient, path: &String, body: &String) -> CloudResponse
fn cloud_put(client: &mut CloudClient, path: &String, body: &String) -> CloudResponse
fn cloud_delete(client: &mut CloudClient, path: &String) -> CloudResponse
fn cloud_health(client: &mut CloudClient, path: &String) -> Bool
fn cloud_backoff_ms(base_ms: Int, cap_ms: Int, attempt: Int) -> Int
fn cloud_part_count(total_bytes: Int, part_bytes: Int) -> Int
fn cloud_part_size(total_bytes: Int, part_bytes: Int, index: Int) -> Int
fn cloud_content_type_for(name: &String) -> String
fn cloud_presign_valid(expires_at_s: Int, now_s: Int, margin_s: Int) -> Bool
fn cloud_index_of_from(haystack: &String, needle: &String, from: Int) -> Int
fn cloud_header(name: &String, value: &String) -> CloudHeader
fn cloud_full_header(response: &CloudFullResponse, name: &String) -> String
fn cloud_header_name_valid(name: &String) -> Bool
fn cloud_header_reserved(name: &String) -> Bool
fn cloud_headers_valid(headers: &List<CloudHeader>) -> Bool
fn cloud_parse_headers(raw: &String, names: &mut List<String>, values: &mut List<String>) -> Unit
fn cloud_retry_after_ms(value: &String) -> Int
fn cloud_status_is_success(status: Int) -> Bool
fn cloud_status_is_redirect(status: Int) -> Bool
fn cloud_status_is_client_error(status: Int) -> Bool
fn cloud_status_is_server_error(status: Int) -> Bool
fn cloud_copy_strings(list: &List<String>) -> List<String>
fn cloud_full_make(ok: Bool, status: Int, body: &String, error: &String, attempts: Int, redirects: Int, final_path: &String, names: &List<String>, values: &List<String>) -> CloudFullResponse
fn cloud_attempt_ex(client: &CloudClient, method: &String, path: &String, body: &String, headers: &List<CloudHeader>, content_type: &String) -> CloudAttemptEx
fn cloud_redirect_path(client: &CloudClient, location: &String) -> String
fn cloud_request_full(client: &mut CloudClient, method: &String, path: &String, body: &String, headers: &List<CloudHeader>, content_type: &String, max_redirects: Int) -> CloudFullResponse
fn cloud_post_json(client: &mut CloudClient, path: &String, body: &String) -> CloudFullResponse
fn cloud_url_encode(s: &String) -> String
fn cloud_with_query(path: &String, names: &List<String>, values: &List<String>) -> String
fn cloud_parse_query(query: &String) -> CloudQuery
fn cloud_query_get(query: &CloudQuery, name: &String) -> String
fn cloud_link_next(link_header: &String) -> String
fn cloud_json_escape(s: &String) -> String
fn cloud_json_value_at(body: &String, key: &String) -> Int
fn cloud_json_string_field(body: &String, key: &String) -> CloudJsonString
fn cloud_json_int_field(body: &String, key: &String) -> CloudJsonInt
fn cloud_signature_fresh_valid(secret: &String, method: &String, path: &String, timestamp: Int, body: &String, signature: &String, now_ms: Int, window_ms: Int) -> Bool
fn cloud_set_timeout(client: &mut CloudClient, timeout_ms: Int) -> Unit
fn cloud_days_from_civil(year: Int, month: Int, day: Int) -> Int
fn cloud_month_number(name: &String) -> Int
fn cloud_parse_fixed_uint(text: &String, from: Int, count: Int) -> Int
fn cloud_parse_http_date(value: &String) -> Int
fn cloud_retry_after_ms_at(value: &String, now_s: Int) -> Int
fn cloud_hmac_sha256_bytes(key: &List<Int>, message: &String) -> List<Int>
fn cloud_string_bytes(s: &String) -> List<Int>
fn cloud_sigv4_uri_encode(s: &String, keep_slash: Bool) -> String
fn cloud_sigv4_canonical_query(query: &String) -> String
fn cloud_sigv4_authorization_canonical( secret: &String, access_key: &String, region: &String, service: &String, method: &String, host: &String, path: &String, canonical_query: &String, payload: &String, amz_date: &String, date_stamp: &String, content_type: &String) -> String
fn cloud_sigv4_authorization(secret: &String, access_key: &String, region: &String, service: &String, method: &String, host: &String, path: &String, query: &String, payload: &String, amz_date: &String, date_stamp: &String, content_type: &String) -> String
fn cloud_json_skip_ws(s: &String, from: Int) -> Int
fn cloud_json_string_end(s: &String, from: Int) -> Int
fn cloud_json_value_end(s: &String, from: Int) -> Int
fn cloud_json_member_span(s: &String, obj_start: Int, key: &String) -> CloudJsonSpan
fn cloud_json_element_span(s: &String, arr_start: Int, index: Int) -> CloudJsonSpan
fn cloud_json_path_span(body: &String, path: &String) -> CloudJsonSpan
fn cloud_json_path_text(body: &String, path: &String) -> CloudJsonString
fn cloud_json_path_int(body: &String, path: &String) -> CloudJsonInt
fn cloud_client_cert_problem(client: &CloudClient) -> String
fn cloud_tls_config(client: &CloudClient) -> TlsClientConfig
fn cloud_set_http2(client: &mut CloudClient, enabled: Bool) -> Unit
fn cloud_set_client_cert(client: &mut CloudClient, cert_pem: &String, key_pem: &String) -> Bool
fn cloud_clear_client_cert(client: &mut CloudClient) -> Unit
fn cloud_set_mtls(client: &mut CloudClient, ca_pem: &String, server_name: &String, cert_pem: &String, key_pem: &String) -> Bool
fn cloud_client_from_url_mtls(url: &String, ca_pem: &String, cert_pem: &String, key_pem: &String) -> CloudClientResult
fn cloud_set_tls(client: &mut CloudClient, ca_pem: &String, server_name: &String) -> Unit
fn cloud_client_from_url_tls(url: &String, ca_pem: &String) -> CloudClientResult
fn cloud_set_keep_alive(client: &mut CloudClient, enabled: Bool) -> Unit
fn cloud_set_batch_parallel(client: &mut CloudClient, connections: Int) -> Unit
fn cloud_clone_config(client: &CloudClient) -> CloudClient
fn cloud_close_pool(client: &mut CloudClient) -> Unit
fn cloud_method_idempotent(method: &String) -> Bool
fn cloud_response_consumed(raw: &String, method: &String) -> Int
fn cloud_response_keep_alive(raw: &String) -> Bool
fn cloud_pool_connect(client: &mut CloudClient) -> String
fn cloud_h2_ensure_pooled(client: &mut CloudClient) -> CloudH2Ensure
fn cloud_h2_authority(client: &CloudClient) -> String
fn cloud_h2_headers(client: &CloudClient, method: &String, path: &String, body: &String, headers: &List<CloudHeader>, content_type: &String) -> List<Http2Header>
fn cloud_h2_proto(client: &CloudClient) -> String
fn cloud_h2_scheme(client: &CloudClient) -> String
fn cloud_h2_attempt_of(client: &CloudClient, result: Result<Http2Response, String>) -> CloudAttemptEx
fn cloud_h2_drop_if_done(client: &mut CloudClient) -> Unit
fn cloud_h2_pooled_attempt(client: &mut CloudClient, method: &String, path: &String, body: &String, headers: &List<CloudHeader>, content_type: &String) -> CloudAttemptEx
fn cloud_batch_request(method: &String, path: &String, body: &String) -> CloudBatchRequest
fn cloud_batch_parallel(client: &mut CloudClient, requests: &List<CloudBatchRequest>, valid: &List<Bool>, problems: &List<String>) -> List<CloudFullResponse>
fn cloud_batch_sequential(client: &mut CloudClient, requests: &List<CloudBatchRequest>, valid: &List<Bool>, problems: &List<String>) -> List<CloudFullResponse>
fn cloud_request_batch(client: &mut CloudClient, requests: &List<CloudBatchRequest>) -> List<CloudFullResponse>
fn cloud_request_batch_full(client: &mut CloudClient, requests: &List<CloudBatchRequest>, max_redirects: Int) -> List<CloudFullResponse>
fn cloud_attempt_mut(client: &mut CloudClient, method: &String, path: &String, body: &String, headers: &List<CloudHeader>, content_type: &String) -> CloudAttemptEx
fn cloud_sigv4_trim_value(value: &String) -> String
fn cloud_sigv4_authorization_headers( secret: &String, access_key: &String, region: &String, service: &String, method: &String, path: &String, query: &String, payload: &String, amz_date: &String, date_stamp: &String, headers: &List<CloudHeader>) -> String
fn cloud_sigv4_canonical_headers( headers: &List<CloudHeader>) -> CloudSigv4Canonical
fn cloud_sigv4_canonical_pairs(names: &List<String>, values: &List<String>) -> String
fn cloud_sigv4_amz_date_epoch(amz_date: &String) -> Int
fn cloud_sigv4_payload_hash_valid(payload_hash: &String) -> Bool
fn cloud_sigv4_presign_signature(secret: &String, region: &String, service: &String, method: &String, canonical_path: &String, canonical_query: &String, canonical: &CloudSigv4Canonical, payload_hash: &String, amz_date: &String, date_stamp: &String) -> String
fn cloud_sigv4_presigned_url(secret: &String, access_key: &String, region: &String, service: &String, method: &String, scheme: &String, host: &String, path: &String, query: &String, payload_hash: &String, amz_date: &String, date_stamp: &String, expires_s: Int, session_token: &String, headers: &List<CloudHeader>) -> String
fn cloud_sigv4_presigned_url_simple(secret: &String, access_key: &String, region: &String, service: &String, method: &String, host: &String, path: &String, amz_date: &String, date_stamp: &String, expires_s: Int) -> String
fn cloud_presign_fail(error: &String) -> CloudPresignVerdict
fn cloud_sigv4_presign_verify(secret: &String, access_key: &String, region: &String, service: &String, method: &String, host: &String, path: &String, url: &String, payload_hash: &String, now_epoch_s: Int, headers: &List<CloudHeader>) -> CloudPresignVerdict
fn cloud_xml_escape(s: &String) -> String
fn cloud_xml_tag_text(body: &String, tag: &String) -> String
fn cloud_s3_host_header(client: &CloudClient) -> String
fn cloud_s3_signed_request(client: &mut CloudClient, creds: &CloudS3Credentials, method: &String, path: &String, query_names: &List<String>, query_values: &List<String>, body: &String, content_type: &String, amz_date: &String, date_stamp: &String) -> CloudFullResponse
fn cloud_multipart_fail(upload_id: &String, etags: &List<String>, parts: Int, error: &String) -> CloudMultipartResult
fn cloud_s3_multipart_abort(client: &mut CloudClient, creds: &CloudS3Credentials, path: &String, upload_id: &String, amz_date: &String, date_stamp: &String) -> Bool
fn cloud_s3_multipart_upload(client: &mut CloudClient, creds: &CloudS3Credentials, path: &String, data: &String, part_bytes: Int, amz_date: &String, date_stamp: &String) -> CloudMultipartResult
fn cloud_digest_valid(digest: &String) -> Bool
fn cloud_canonical_name_valid(name: &String) -> Bool
fn cloud_cache_key(tool: &String, target: &String, input_names: &List<String>, input_digests: &List<String>) -> String
fn cloud_cache_object_path(prefix: &String, key: &String) -> String
fn cloud_cache_fail(status: Int, error: &String) -> CloudCacheResult
fn cloud_cache_get(client: &mut CloudClient, prefix: &String, key: &String, expected_digest: &String) -> CloudCacheResult
fn cloud_cache_put(client: &mut CloudClient, prefix: &String, key: &String, body: &String) -> CloudCacheResult
fn cloud_build_job_new(target: &String, cache_key: &String, max_attempts: Int) -> CloudBuildJob
fn cloud_build_job_valid(job: &CloudBuildJob) -> Bool
fn cloud_build_job_terminal(state: Int) -> Bool
fn cloud_build_job_retryable(job: &CloudBuildJob) -> Bool
fn cloud_build_job_transition( job: &mut CloudBuildJob, next: Int) -> Bool
fn cloud_ci_verdict(states: &List<Int>, required: &List<Bool>) -> String
```
