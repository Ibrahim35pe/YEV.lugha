# Closure batch 33 track B — Cloud enumeration audit

Base `eb1518c` (closure batch 32 merged), branch
`closure33-b`, worktree `~/workspace/yev-wt33b`.
No push. Blocked content untouched (`yev.net`
runtime UTS #46/DNSSEC, `yev.device`/`yev.media`).
Phone/device proof last, as ordered; it does not
block stage-code closure.

Counters, unchanged by this track: **118 std units,
5 libraries complete in full here, 31 complete
except deferred device proof, chapters 0/31 in the
documents' full sense, no stage 1–13 fully closed.**
Cloud is enumerated in full below, its three named
closable tails from `docs/closure32-audit.md` are
closed, and it stays **(3) partial**; the verdict
section says exactly why it is neither (1) nor (2),
by name. Definitions are those of
`docs/CLOSURE_PASS.md`: (1) every document item
implemented and tested here; (2) logic complete and
tested here, only platform adapter/device proof
deferred; (3) named remainders remain.

## What the documents actually require of Cloud

Verified by extracting both PDFs
(`YEV_Specification_Draft_0_2_AR.pdf`,
`YEV_Mobile_Extensions_Specification_0_1_AR.pdf`)
and searching every cloud mention. The main
specification names Cloud in exactly two places:
the ch. 18 engine table (YEV Cloud Engine, P3:
distributed build, enterprise caches/stores, CI
integration) and §20.17 (`yev.cloud` as a *future*
specialized package behind five gates). The mobile
document names no cloud component at all; its
adjacent requirements are the §7.3 Network Engine
and §7.4 Offline-First & Sync Engine, audited below
only where the cloud client is the transport they
would run over. The large built surface
(`std/cloud.yev`, 146 functions after this batch:
signed HTTP/1.1 + TLS/mTLS + HTTP/2/h2c client,
pooling, multiplexed batch, SigV4 + presigning, S3
multipart) is therefore mostly beyond the
documents; part B audits it anyway, because a
component cannot be promoted on a surface nobody
enumerated (the batch-30/31 rule).

Status key: **here** = implemented and tested on
this machine; **device** = platform adapter /
real-device proof deferred to the phone stage;
**external** = account, service, or hosting outside
this repository, named, not faked; **declared** = a
stated policy/gate, not work owed in code;
**closed-33** = a closable-here gap this batch
closed with code + tests.

### A. Document requirements

| # | Requirement (source) | Evidence | Status |
|---|---|---|---|
| A1 | Cloud Engine: distributed build (ch. 18, P3) | Decision/state layer closed this batch: idempotent job identity + state machine with retry cap (`cloud_build_job_new/transition/retryable`, B17). Actually running builds needs a worker fleet | external (fleet); logic closed-33 |
| A2 | Cloud Engine: enterprise caches/stores (ch. 18, P3) | Content-addressed key + sharded path + digest-verified get/put over the signed client (`cloud_cache_key/object_path/get/put`, B16). Hosting the store, its tenancy/quotas/eviction, is a service | external (hosting); logic closed-33 |
| A3 | Cloud Engine: CI integration (ch. 18, P3) | Status aggregation over job states (`cloud_ci_verdict`, B18). A CI service, runners, and provider webhooks are outside | external (service); logic closed-33 |
| A4 | An engine coordinates a complex service behind a stable API; it may start as a library (ch. 18 preamble) | `std/cloud.yev` is that library form; API stability is A7 | here (library form) |
| A5 | Naming an engine does not create it; it is YEV's own only after API, executive ownership, tests, documentation, and independent maintenance are defined (ch. 18 preamble) | API/tests/docs exist in-repo; ownership/maintenance are governance records that do not exist | declared |
| A6 | `yev.cloud` may be added as a future specialized package (§20.17) | `std/cloud.yev` exists | here |
| A7 | Not in the minimal stdlib until need is proven (§20.17) | No such proof recorded | declared |
| A8 | API stability settled before minimal-stdlib entry (§20.17) | No stability declaration for the cloud API | declared |
| A9 | Dependency policy settled (§20.17) | Unit imports only sibling std units (hash/http/tls/https/http2 via https); policy itself unrecorded | declared |
| A10 | Licensing policy settled (§20.17) | Repo MIT default only; no cloud-specific record | declared |
| A11 | Security policy settled (§20.17) | Mandatory TLS verification, no skip-verify, same-host redirects, reserved-header refusal (B4/B5); policy itself unrecorded | declared |
| A12 | `yev.net`: HttpClient/Request/Response, get/post/send/download/upload (§20.7, adjacent transport) | Cloud client covers get/post/put/delete/full/batch and multipart upload; streaming download/upload and cancellation are Mobile §7.3 rows A16/A17. The `yev.net` unit's own blocked tails (runtime UTS #46/DNSSEC) were not attempted | here (client); blocked tails untouched |
| A13 | TLS on by default; no disabling certificate verification in production configuration (§20.7) | https requires a caller CA bundle, verification mandatory, no skip-verify mode, no silent downgrade; plain http exists only when the caller configures it explicitly (host/port or http:// URL) | here |
| A14 | Validate input from networks/external systems; no secret keys in source/public packages; error logs must not leak secrets (§24.2) | URL/header/method/response validation by name (B2/B5); secrets are caller-supplied at runtime, signing headers are never caller-overridable; the unit logs nothing | here |
| A15 | Mobile Network Engine: HTTP/HTTPS, WebSocket when needed (Mobile §7.3) | HTTP/HTTPS here; WebSocket is `std/websocket.yev`, a separate component | here / other component |
| A16 | Streaming upload/download, request cancellation (Mobile §7.3, §14 `Network.request`) | Bodies are buffered `String`s (32 MiB response cap); no streaming body API and no cancellation token in this unit. This is a Mobile Network Engine surface, not a Cloud Engine one; named here so it is not silently absorbed | declared (other component's surface; not closed here) |
| A17 | Timeouts, considered retry with backoff + jitter; connectivity state is an estimate, not a success guarantee (Mobile §7.3) | Socket timeout (default 30 s), bounded retries, exponential backoff with deterministic jitter, Retry-After honoured (B3); no connectivity-state claim is made anywhere in the unit | here |
| A18 | Chunked upload and resumable download when the service supports it (Mobile §7.3) | S3 multipart upload with abort-on-failure (B15); resumable download (Range) is not in this unit | here (upload); declared (download resume, other component's surface) |
| A19 | Data-usage monitoring, preferring metered/Wi-Fi networks (Mobile §7.3) | Platform adapter + device policy; the unit counts requests/retries/pool connections only | device |
| A20 | Offline-first sync: local queue, resumable operations, per-model conflict policy, never a blanket latest-wins (Mobile §7.4) | `std/mobile.yev` OfflineSync is that component; cloud is only a possible transport for it | other component |
| A21 | Secrets in secure system stores, never in logs or plain config (Mobile §7.2) | Caller supplies api_key/secret/PEM material at runtime; secure storage is `std/secure_storage.yev` + platform keystore adapter | device (keystore) |
| A22 | Every public API documented with inputs/outputs/errors/effects/permissions; complex features enter stable only after compatibility tests, docs, migration tools (§27.1) | Unit header + `docs/std/cloud.md` (stale function list noted in B19); no stability/migration record (A8) | declared |

### B. Built surface (beyond the documents, audited anyway)

| # | Surface | Evidence | Status |
|---|---|---|---|
| B1 | Client construction from host/port or URL (http/https, IPv6, base path), configuration clamping | `cloud_client_new/from_url`, `cloud_configure`, `cloud_parse_url` | here |
| B2 | Request validation: method, path, host/port, headers (reserved names refused, injection refused), content type | `cloud_method_valid`, `cloud_headers_valid` | here |
| B3 | Bounded retries (connect failure, empty reply, 429, 5xx), exponential backoff + jitter, Retry-After (seconds and HTTP-date forms, capped sleep) | `cloud_should_retry`, `cloud_backoff_ms`, `cloud_retry_after_ms_at` | here |
| B4 | HMAC-SHA256 request signing + freshness verification; API key header | `cloud_sign`, `cloud_signature_fresh_valid` | here |
| B5 | Full requests: custom headers, response headers, same-host redirects (301/302/303/307/308 rules), cross-host/scheme-changing Location refused | `cloud_request_full`, `cloud_redirect_path` | here |
| B6 | TLS with mandatory CA + hostname verification, mTLS client identity, incomplete pair refused by name | `cloud_set_tls/mtls`, `cloud_client_from_url_tls/mtls` (closure12/14) | here |
| B7 | Keep-alive pooling (plain/TLS), stale-connection single retry for idempotent methods only, pool counters | `cloud_set_keep_alive`, `cloud_attempt_mut` (closure12) | here |
| B8 | HTTP/2 over ALPN + h2c prior knowledge, pooled, ALPN-decline remembered with fallback on the open connection | `cloud_set_http2`, `cloud_h2_ensure_pooled` (closure16–19) | here |
| B9 | Multiplexed batch on pooled h2/h2c: every stream opened before any response collected, per-entry invalid slots, out-of-order answers returned in request order | `cloud_request_batch` (closure27-e, live mTLS+h2 proof) | here |
| B10 | Batch retries/redirects: batch was one attempt round (batch-32 audit tail 1) | `cloud_request_batch_full`: round-by-round retry (per-hop budget, one capped wait per round) and same-host redirect following with `cloud_request_full`'s method/body rules; finished entries never resent; cross-host refused; live-proven this batch | closed-33 |
| B11 | HTTP/1.1 batch form was sequential (batch-32 audit tail 2) | `cloud_set_batch_parallel` (1..32, default 1 = original sequential pooled form preserved): entries run concurrently on separate short-lived connections carrying the same credentials/TLS/mTLS identity, in waves; barrier-server proven this batch. HTTP/1.1 itself still has no multiplexing — concurrency is across connections, stated plainly | closed-33 |
| B12 | Very large batch bodies were not interleaved chunk-by-chunk; one body blocked in DATA send while its window was closed (batch-32 audit tail 3) | `std/http2.yev` head/body split (`http2_client_open_request_head`, `http2_client_try_send_body` one frame or 0 when window-blocked, `http2_client_pump`); cloud batch feeds bodies round-robin frame-by-frame and pumps only when a whole round makes no progress; two 100000-byte bodies proven interleaving DATA frames (both feeding from the start, no run over 3 frames), both intact, this batch. `http2_client_open_request` keeps its exact earlier behaviour | closed-33 |
| B13 | SigV4 signing: canonical request, arbitrary signed headers, presigned URLs + server-side verification | `cloud_sigv4_authorization_headers`, `cloud_sigv4_presigned_url`, `cloud_sigv4_presign_verify` (closure12/13) | here |
| B14 | Query build/parse, Link-header pagination, JSON field/path access, content-type table, part planning | `cloud_with_query`, `cloud_link_next`, `cloud_json_path_*`, `cloud_part_count/size` | here |
| B15 | S3 multipart upload: initiate/parts/complete, ETag collection, abort on any failure, S3 limits refused by name, 200-with-`<Error>` detected | `cloud_s3_multipart_upload/abort` (closure20) | here (against loopback; a real S3 account is external) |
| B16 | Content-addressed build cache (A2 logic) | `cloud_cache_key` (order-invariant, tool/target/input-sensitive, malformed refused), `cloud_cache_object_path`, `cloud_cache_get` (404 = clean miss; digest mismatch refused, body never returned), `cloud_cache_put` (sends content digest) | closed-33 |
| B17 | Distributed-build job identity + state machine (A1 logic) | `cloud_build_job_new` (idempotent id from target+cache key), `cloud_build_job_transition` (legal transitions only, attempt counted on start, retry only while attempts remain, terminal states final) | closed-33 |
| B18 | CI status aggregation (A3 logic) | `cloud_ci_verdict`: required failure > cancelled > pending > passed; non-required failure does not fail the run; malformed input is `invalid`, never guessed | closed-33 |
| B19 | Documentation surface | `docs/std/cloud.md` function list predates closure16–33 (it stops at mTLS and its count is stale); the unit header is current. Regenerating the std-doc set is the docs track's surface, named not hidden | declared |
| B20 | Related: `std/http.yev`/`http2.yev`/`https.yev`/`tls.yev` transports, `std/server.yev` serving side | Separate components; http2 gained only the B12 split this batch | here (transport) |

Not required by either document and not claimed, so
not remainders: provider SDKs beyond SigV4/S3
multipart (no GCP/Azure signing), HTTP/3 in this
client (QUIC units exist separately), connection
pooling beyond one pooled connection plus batch
parallelism, and a general object-store API.

## Gaps closed this batch (additions only)

All in existing units (`std/cloud.yev`,
`std/http2.yev`); no new std units (still 118);
every earlier entry point keeps its signature and
behaviour — `cloud_request_batch` still is one
attempt round, its HTTP/1.1 form is still sequential
unless `cloud_set_batch_parallel` opts in, and
`http2_client_open_request` still sends head + whole
body:

1. **Batch retry/redirect rounds** (B10):
   `cloud_request_batch_full`.
2. **Parallel HTTP/1.1 batch** (B11):
   `cloud_set_batch_parallel` + worker connections
   cloned from the client's configuration.
3. **Interleaved large-body DATA** (B12): http2
   head/body split + round-robin feeding in the
   cloud batch.
4. **Ch.18 decision/state layer** (B16–B18):
   cache key/path/get/put, build-job state machine,
   CI verdict. This is logic over a
   caller-configured endpoint, not a service.

## Remaining, by name

- **External** (accounts/services/hosting, not
  faked): a real cloud account and endpoints (incl.
  real S3), a hosted distributed-build worker fleet,
  an enterprise cache/store service with
  tenancy/quotas/eviction, a CI service with runners
  and provider integration, public TLS certificates
  for any hosted form, WAN/load proof.
- **Governance / declared**: the §20.17 gates
  (proven need, API stability, dependency,
  licensing, security policy — A7–A11), engine
  ownership/maintenance definition (A5), the
  §27.1 stability/migration record (A22), stale
  `docs/std/cloud.md` function list (B19), and the
  Mobile Network Engine surfaces that are not
  Cloud's (streaming bodies, cancellation, resumable
  download — A16/A18).
- **Device** (phone stage last): data-usage /
  metered-network policy (A19), platform secure
  storage for credentials (A21), real-device proof
  of the client on a phone.
- **Blocked**: none inside Cloud. The blocked
  tracks (`yev.net` runtime UTS #46/DNSSEC,
  `yev.device`/`yev.media`) were not attempted; the
  http2 split is transport code the batch already
  used, not the blocked `yev.net` surface.
- **Closable here**: no remaining named tail from
  the batch-32 audit (3 → 0) and no remaining
  document requirement with a closable-here logic
  part found by this enumeration. That is not
  completeness — see the verdict.

## Verdict: Cloud stays (3) partial; counter unchanged

Not (1): A1–A3 in their full sense (a running
distributed build, an enterprise cache service, CI
integration with a real provider) and A19/A21 are
document requirements that are not implemented and
tested here — they need hosting, accounts, and a
device. Not (2): (2) allows only deferred platform
adapter/device proof. Cloud's remainders include
external services and hosting plus the unsettled
§20.17 policy gates — the same blockers that kept
server, geo, vision, and package at (3) in the
batch-32 audit. No hosted cloud is claimed, and
promoting Cloud by redefining (2) to absorb hosting
and governance would be inflation by redefinition;
refused.

What would move Cloud honestly: settling the §20.17
gates as recorded policy, plus a real hosted form
(worker fleet / cache service / CI provider
arrangement with accounts) or an open counter
definition change by Ibrahim — then re-auditing.
Device proof alone cannot do it.

## Verification

`scripts/check_closure33_b.py` — live loopback
proofs, sequential: batch_full retry/redirect/
refusal against a threaded HTTP/1.1 server (finished
entry hit once, invalid entry unsent, counts exact);
parallel HTTP/1.1 batch against a 3-party barrier
server a sequential batch cannot pass; two
100000-byte bodies on one pooled h2c connection
against a raw frame server (DATA frames interleave both streams
throughout, both bodies byte-intact);
cache put/get/miss/corruption-refusal against a
dict store; job transitions and CI verdicts;
`examples/closure33_b.yev` outside trial; 118 std
units. **47/47 passed.** Regressions:
`scripts/check_closure27_e.py` **39/39** (its raw
mTLS+h2 server now also waits for the POST DATA,
since batch heads open before bodies are fed — the
multiplexing assertion itself is unchanged);
`scripts/check_closure20_c.py` **70/71**, the one
failure being the Studio binary absent from this
worktree, in an area this track does not touch.
`cargo test --release` **148 passed**;
`cargo fmt --check` clean. No push.
