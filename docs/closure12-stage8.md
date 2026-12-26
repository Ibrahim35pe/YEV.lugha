# Closure batch 12 track A — stage 8 remainders

Base `6b55dcf`, branch `closure12-stage8`, worktree
`~/workspace/yev-closure12-a`. Additions only; local commit,
no push. Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) not attempted.

Evidence: `scripts/check_closure12_stage8.py` — **48/48**
(live `os.statvfs` cross-check, openssl-CA TLS against a
Python `ssl` server, connection-counting pooling servers,
AWS SigV4 vector + Python-computed reference, raw-socket
HTTP, REPL + DAP debugger sessions). Example:
`examples/closure12_stage8.yev`.

## statvfs builtin + device disk usage

- New builtin `io_statvfs(path) -> List<Int>`:
  `[errno, block_size, fragment_size, total_blocks,
  free_blocks, available_blocks, total_inodes, free_inodes,
  available_inodes, fsid, flags, name_max]`, wired through
  the checker table, reserved names, LSP builtins/signatures,
  the YIR whitelist, both x86-64 runtimes (syscall 137
  `statfs` mapped to statvfs field order; `available_inodes`
  mirrors `free_inodes` as glibc does), the aarch64 runtime
  (libc `statvfs`), and the self-host compiler/checker tables
  plus its embedded runtime. Live fields match Python
  `os.statvfs("/")` exactly; both x86-64 runtimes run it
  (default + `--linker=cc`); aarch64 asm carries the symbol
  (assemble-verified only, no device run).
- `std/device.yev`: `DeviceDiskUsage`,
  `device_disk_usage(path)`, `device_disk_usages()` (per
  mount), and the pure `device_parse_disk_usage(fields, path)`
  conversion. Byte counts saturate at `Int::MAX`; `used`
  follows df (total − free, reserved blocks count as used);
  `used_percent_x100` is df capacity with df's round-up,
  `-1` when the filesystem reports no space. Errors carry the
  OS errno (`valid=false`), never invented numbers.

## cloud TLS / pooling / SigV4 headers

- TLS: `cloud_set_tls(client, ca_pem, server_name)` and
  `cloud_client_from_url_tls(url, ca_pem)`; `https://` URLs
  now build a TLS client instead of being refused.
  Verification is mandatory against the caller-supplied CA
  (no skip-verify, no downgrade); a missing CA fails by name,
  a wrong CA fails the handshake. ALPN offers `http/1.1`
  only. Redirects stay same-host **and same-scheme**.
- Pooling: `cloud_set_keep_alive(client, true)` reuses one
  plain or TLS connection across `cloud_request` /
  `cloud_request_full` (new `cloud_attempt_mut` core;
  `cloud_attempt`/`cloud_attempt_ex` remain one-shot, now
  TLS-capable). Exact response framing
  (`cloud_response_consumed`: Content-Length, chunked with
  trailers, HEAD/204/304, close-delimited) decides reuse;
  surplus bytes carry over; `Connection` disposition and
  HTTP/1.0 defaults are honoured. A silently dropped pooled
  connection is retried once on a fresh connection for
  idempotent methods only — a POST is never replayed
  (server-side request counts prove both).
  `pool_opened`/`pool_reused` expose the counts;
  `cloud_close_pool` drops the connection.
- SigV4: `cloud_sigv4_authorization_headers(...)` signs an
  arbitrary header set (lowercased names, trimmed/
  space-collapsed values, sorted, duplicates comma-combined;
  `host` and `x-amz-date` required, invalid input returns
  `""`). It reproduces AWS's published IAM vector signature
  and a Python-computed duplicate/whitespace vector. The
  original `cloud_sigv4_authorization` is unchanged.

## debugger set param/field + match/closure steps

Batch 11 had landed the base form (set parameter, set
`p.x`, stepping into match arms/closures). This batch closes
the remaining edges:

- Nested struct fields: `set p.inner.x 7` (parameter) and
  `set o.inner.x 3` (local, inside a match arm), depth-capped
  expansion so recursive struct types terminate.
- Closure parameters are shadowed by mutable copies in debug
  builds, so `set v 100` works at pauses inside a closure
  (captures stay read-only; async closures still not
  instrumented).
- DAP `setVariable` (capability advertised), validated
  against the same settable registry as REPL `set`, queued
  and applied on resume; unknown names and invalid values
  are refused with named errors.

Verified end-to-end: the three sets above change the result
to the hand-computed 138 (REPL) and DAP `setVariable` at the
entry pause changes it to 35.

Also fixed while regressing: an LSP panic
(`decl_end_pos` depth underflow on a closing brace before a
declaration's opening brace) that broke
`check_closure_stage8.py`'s call-hierarchy section at base.

## http chunked request bodies in the persistent reader

`http_read_request_buffered` (behind `http_serve_keep_alive`)
no longer answers 501 to chunked bodies: it decodes them and
normalizes to `Content-Length` like `http_read_request_full`,
consumes trailers, preserves pipelined surplus past the
trailers, answers `Expect: 100-continue`, refuses
Transfer-Encoding + Content-Length with 400 (smuggling
shape), non-chunked final codings with 501, and malformed
chunks with 400. Verified over raw sockets: chunked POST +
trailers + pipelined GET in one send, split sends with
100-continue, and the three refusals.

## Regression

- `cargo test` 102/102; `cargo fmt` clean; clippy warnings
  are the pre-existing set (none in new code).
- `scripts/check_closure_stage8.py` 42/42 (studio binary
  built locally first).
- `scripts/check_closure11_stage59.py` 36/36.
- cloud + https + device + http + tls imported together
  compile and run (coexistence).
- `docs/std/cloud.md` / `docs/std/device.md` updated by hand:
  `scripts/gen_std_docs.py` fails at base on a missing
  `examples/std/android_decisions.yev` (pre-existing, not
  this track).

## Remaining stage-8 gaps (named, not attempted here)

- device: real sensors/display/input, non-Linux backend,
  phone proof last.
- cloud: HTTP/2 in this client (https.yev owns h2), mTLS
  client certificates, SigV4 presigned URLs.
- debugger: methods/generic/async wrapping, multithreaded
  event stream, remote/device debugging, set on match
  pattern bindings (type unknown to the instrumenter).
- LSP: cross-file hierarchy, pattern-binding hover types.
- Studio: nested designer, signing/build management, stop
  button.
- http: TLS stays in https.yev.
