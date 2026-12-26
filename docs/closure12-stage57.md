# Closure batch 12, track D — stages 5–7 remainders

Base `6b55dcf`, branch `closure12-stage57`, worktree
`yev-closure12-d`. Additions only; existing APIs and
behaviour are preserved. The blocked tracks
(`yev.net` UTS #46/DNSSEC, `yev.device`/`yev.media`)
were not touched, and no phone/device proof is claimed
for this batch.

This batch closes three named remainders. It does not
close stages 5, 6 or 7 in full, and the honest counters
are unchanged: **5 libraries complete here, 29+ complete
except deferred device proof, chapters 0/31 complete in
the documents' full sense, 103 std units, no stage 1–13
fully closed.**

Evidence: `scripts/check_closure12_stage57.py` —
**32/32 checks** against the debug `yevc`, with OpenSSL
and Python as external peers (OCSP responder, https AIA
endpoint, TLS echo server presenting a leaf only).

## HTTP/2 extended CONNECT handler + background reader (`std/http2.yev`)

- Stream-callback tunnel handler:
  `http2_serve_connection_with_tunnel`,
  `http2_serve_once_with_tunnel` and
  `http2_serve_once_tls_with_tunnel` take a tunnel
  handler beside the ordinary request handler. Accepting
  (`http2_tunnel_accept` /
  `http2_tunnel_accept_with_headers`) supplies an
  `on_data(request, chunk, end_stream)` callback invoked
  for every DATA chunk and once on half-close/trailers;
  its `Http2TunnelReply` DATA is sent back, and
  `close=true` ends the server side after the reply
  (later client DATA is drained). Stateful protocols
  capture a channel/mutex/actor/atomic in the callback
  closure. Rejecting (`http2_tunnel_reject`) and the
  earlier greeting/echo `Http2ConnectDecision` API are
  unchanged; a server that did not opt in still answers
  501 without calling the handler.
- Background reader: `http2_background_start(conn,
  poll_ms, event_capacity)` moves the connection behind
  a `Mutex<Http2Conn>`; a reader thread pumps frames and
  delivers events in wire order on a bounded channel
  (`http2_background_next` / `try_next`), so a slow
  consumer back-pressures flow control instead of
  growing memory. Writer helpers cover opening streams
  and extended CONNECT (waiting for the peer's
  ENABLE_CONNECT_PROTOCOL), headers, DATA, PING, RST,
  GOAWAY, WINDOW_UPDATE, stream state and error/closed
  queries. `config.timeout_ms` remains the idle timeout,
  enforced by the reader. `http2_background_close`
  consumes the handle, joins the reader and closes
  gracefully; events still queued at close are discarded,
  so read what you need first.
- Limits, named plainly: a `send_data` blocked on flow
  control pumps inline under the lock — the writer makes
  progress itself while the reader waits, and events
  queued meanwhile are delivered afterwards in wire
  order. A bare `Http2Conn` must not be used after it is
  handed to `http2_background_start`. The convenience
  server still handles connections sequentially.

## TLS AIA https fetch + OCSP request building (`std/tls.yev`, `std/x509.yev`)

- AIA caIssuers fetching works over https as well as
  http (`tls_fetch_aia_certificates_with_roots`, built on
  the shared `tls_http_fetch`). The https endpoint is
  verified against the caller's trust anchors with the
  URI host as SNI/hostname and ALPN `http/1.1` — there
  is no skip-verify; the older
  `tls_fetch_aia_certificates(uri)` keeps working for
  http and refuses https because it has no roots. Inside
  `tls_verify_chain_full` the fetch verifies against the
  same roots as the chain, and the nested connection
  never fetches AIA or OCSP itself, so verification
  cannot recurse.
- Certificate-supplied URIs are refused if they carry
  userinfo, a fragment, spaces or control bytes (no
  header injection from a certificate). Redirects
  (301/302/307/308) are followed at most three times,
  relative or absolute, and an https→http downgrade is
  refused. Response bodies are capped at 1 MiB with a
  10 s body-read timeout; chunked transfer encoding is
  decoded; DER and PEM certificate bodies are accepted.
  IPv6 authority brackets and explicit ports work.
- OCSP request building (`x509_ocsp_build_request`,
  `x509_ocsp_build_request_multi`,
  `x509_ocsp_build_request_sha256`, plus DER helpers
  `x509_der_encode_tlv` / `x509_der_encode_oid`):
  unsigned RFC 6960 requests, SHA-1/256/384/512 CertIDs,
  optional nonce extension (≤64 bytes), 1–64 certificates
  per request. An issuer whose subject does not match
  the leaf's issuer, an unsupported hash, or empty
  serial/subject/key material is refused. Signed OCSP
  requests are not generated (the mainstream client
  default).
- Live OCSP fetching (`tls_ocsp_fetch`,
  `tls_ocsp_fetch_der`) POSTs `application/ocsp-request`
  over http or verified https, refuses a declared
  non-`application/ocsp-response` content type, and
  validates the response exactly like a staple. A sent
  nonce's echo is not required of the responder.
- Limits: the nested https handshake itself has no
  explicit timeout (the existing `tls_connect_config`
  has none), so a silent https AIA/OCSP endpoint can
  hang the handshake; the body read is timed. Verified
  end to end: a leaf-only TLS server completes its chain
  through an https AIA fetch inside verification, and a
  wrong-CA AIA endpoint fails closed.

## Contracts on actor handlers and lazy generators (`src/parser.rs`)

- Actor handlers accept `requires`/`ensures` (tell and
  ask, generic actors included). The wrapper runs on the
  actor thread, so clauses see handler state, including
  `old(self.field)`; violations panic naming the handler
  (``precondition #1 of `C::add` ``). The synthetic
  contract inner lives on the state impl but is not a
  message: no handle/`try_*`/`*_timeout` method is
  generated for it. The formatter keeps the clauses and
  hides the inner.
- `lazy generator fn` accepts contract clauses:
  `requires` is checked in the caller before the producer
  thread spawns; `ensures` is checked in the producer for
  every yielded element with `result` bound to that
  element and `old(...)` snapshotted at producer entry.
  A violating element is never delivered, and `yield
  from` elements are checked too. There is no final
  `ensures` check on exhaustion, because no final
  `result` exists. A class `lazy generator fn` method
  keeps its historical eager-body form (a class `self`
  is a reference type and cannot cross to a producer
  thread) with the same per-element `ensures`; struct
  `impl` lazy methods use the true lazy expansion.
- `--contracts=off|pre|ensure|invariant|all` levels apply
  to actor/lazy clauses exactly as elsewhere; a disabled
  clause is still parsed and type-checked.

## Regressions

Run for this batch (debug build): the new check script
32/32, `cargo test` 102/102, `scripts/check_contracts7.py`
65/65, `scripts/check_http2.py` 125 checks 0 failures,
and `scripts/check_tls.py` 22/22. `scripts/gen_std_docs.py --check` remains broken
at the base (missing `examples/std/android_decisions.yev`),
so generated `docs/std/*.md` were not regenerated, as in
batch 11.
