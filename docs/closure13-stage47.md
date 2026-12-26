# Closure batch 13, track C — stages 4–7 remainders

Worktree `yev-closure13-c`, branch `closure13-stage47`,
from `484543d` (closure batch 12 merged). Additions only;
existing APIs and behaviour are preserved (the two
internal refactors — TLS connection handling and the
concurrent TLS serve loop gaining an `enable_push`
parameter — keep the old entry points as wrappers with
push off). Local commit only, **no push**. Blocked tracks
not attempted: `yev.net` runtime UTS #46/DNSSEC,
`yev.device` / `yev.media`. Phone/device proof remains
last for every stage.

Evidence: `scripts/check_closure13_stage47.py` **25/25**
against the debug `yevc`, with Python `ssl` + raw masked
RFC 6455 frames, a YEV HTTP/2 client, and OpenSSL's
`ocsp` client as independent peers, plus the outside
trial `examples/closure13_stage47.yev`. Regressions:
`check_contracts7` 65/65, `check_tls` 22/22,
`check_http2` 125 checks 0 failures.
`check_closure11_stage4` requires a release `yevc` and
was not run in this worktree.

Counters unchanged: complete here **5**, complete except
device proof **29+**, spec chapters **0/31**, std units
**103**, no stage fully closed. This batch closes named
remainders inside stages 4–7; it does not close a stage.

## Stage 4 — WebSocket over TLS (`std/server.yev`)

- `server_serve_websocket_tls_n` /
  `server_serve_websocket_tls_subprotocol_n`: the plain
  RFC 6455 loop over TLS (mTLS/SNI/tickets are the
  config's), ALPN pinned to `http/1.1` because the
  upgrade is an HTTP/1.1 exchange (WebSocket over h2
  stays the extended-CONNECT tunnel). Fragmentation
  reassembly, ping→pong, close echo, protocol-error
  close (1002), message cap and read timeout as plain;
  a non-upgrade request gets a 400 over TLS.
- Subprotocol negotiation
  (`server_websocket_handshake_subprotocol`): first
  client-offered `Sec-WebSocket-Protocol` that the
  server supports is echoed in the 101; no overlap
  means no subprotocol header.
- `server_serve_tls_websocket_n`: router-integrated —
  plain requests dispatch through the router with
  keep-alive, an upgrade on the same listener goes to
  the WebSocket handler and ends its connection.

## Stages 4–5 — HTTP/2 server push from the router

- `std/http2.yev`: dynamic push providers
  (`http2_conn_set_push_provider`,
  `http2_serve_connection_with_push_provider`) consulted
  per response beside the static `pending_pushes` list.
  At most 16 pushes per response; empty/non-absolute
  paths, the parent path and duplicates are skipped; a
  client that disabled push is silently skipped
  (RFC 9113 §8.4).
- `std/server.yev`: a handler answering with
  `Link: </style.css>; rel=preload` in `extra_headers`
  gets that resource promised when serving through
  `server_serve_tls_push_n` /
  `server_serve_tls_concurrent_push_n` (opt-in; plain
  `server_serve_tls_n` does not push). Pushed bodies are
  dispatched through the same router/middleware as a GET,
  only 200 parents push, only 200 same-origin absolute
  targets are pushed, at most 8 per response, and the
  Link header is still sent for HTTP/1.1 and
  push-disabled clients. `server_link_preload_paths` /
  `server_router_pushes` expose the decision layer.

## Stage 6 — live OCSP responder (`std/x509.yev`)

The serving half of RFC 6960, complementing request
building, response validation and live fetch from
batches 6/12:

- `x509_ocsp_parse_request`: strict request parsing
  (version/requestorName tolerated, 1–64 CertIDs,
  SHA-1/256/384/512 CertID hashes with length checks,
  nonce extension extracted, signed requests accepted
  and ignored).
- `x509_ocsp_respond`: answers from a caller-supplied
  serial-status table (good / revoked with time+reason /
  unknown — an unlisted serial is `unknown`, never
  silently `good`), echoes the nonce, signs with the
  issuer key directly or a delegated responder
  certificate (OCSP-signing EKU required, certificate
  included), RSA/ECDSA P-256/384/521/Ed448 signing, and
  verifies its own signature against the signer
  certificate before returning. A foreign issuer gets
  `unauthorized`, a malformed request
  `malformedRequest` (`x509_ocsp_error_response` covers
  the other statuses).
- `x509_ocsp_serve_n`: HTTP transport, POST
  `application/ocsp-request` and the GET base64url form,
  one request per connection. Verified with OpenSSL's
  `ocsp` client (good/revoked/unknown, delegated RSA
  responder and EC issuer-signed) and with YEV's own
  fetch+validate path.

## Stage 7 — contracts static linear prover

`contract_prove_linear(hypotheses, goal)` in
`std/contracts.yev`: a sound clause-level prover for
linear integer arithmetic (variables, integer constants,
`+`/`-`, multiplication by an integer constant,
parentheses; `<= < >= > == !=` on both sides), decided
by Fourier–Motzkin elimination after exact integer
normalisation (strict `<` is `<= -1`; gcd reduction
floors the bound, which is sound for integer variables).
`!=` hypotheses branch; `==`/`!=` goals are proved in
both/either direction. Verdicts are `proven` (holds for
every integer assignment), `not-proven` (explicitly not
a counterexample — non-linear or deeper integer-rounding
reasoning stays here), and `invalid` (malformed,
division, variable×variable, >12 variables, >32
hypotheses, or exact-arithmetic overflow).
`contract_prove_and_record` records a proven clause as
a passed check and records nothing otherwise, so an
unproven clause stays honestly unproven in the report.
This does not make the compiler prove `requires`/
`ensures` by itself; runtime checking is unchanged.

## Remainders after this batch, by name

- **Stage 4** — SQLite: FTS index DML, dbstat rows,
  subqueries/aggregates in CHECK/WHEN/trigger
  expressions, UTF-16, `-shm` wal-index, whole-image
  storage, complex-view OLD-row enumeration, INSERT OR /
  ON CONFLICT into views. MQTT: clustering; enhanced
  authentication is a single configured method; bridge
  credentials are the same on both sides and the bridge
  client is plain TCP. Game: networking transport/NAT is
  application work; CCD resolves at most 8 contact
  events per step. Geo: timezone/geocoding data and
  services. Inheritance: self-host parity for pattern
  downcast/RTTI/formatter `init`, struct-pattern
  `let ... else`, compile-time reflection same-file
  limit, async/by-value/associated virtual methods,
  separately-compiled vtable ABI.
- **Stage 5** — HTTP/2 0-RTT early data (never sent by
  design in the TLS layer); self-host langtools parity
  tail, checker gradual-typing gaps, imported-body
  rechecking.
- **Stage 6** — SQLite `-shm` live maintenance (as
  stage 4); constant-time audit (not honestly closable
  here); Ed448 is TLS 1.3-only.
- **Stage 7** — registry public hosted instance and
  self-service accounts/2FA/OAuth/trusted publishing
  (external); JPEG SOF11/hierarchical/progressive-
  arithmetic (media track, not touched); plugin runtime
  isolation (the engine still does not execute plugin
  source — load-time audit only); contracts: compiler-
  integrated proving beyond the clause-level linear
  prover above; coverage exclusions for
  generic/async/reference-returning methods.
