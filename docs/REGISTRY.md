# YEV package registry (wave 7)

A public-registry implementation for YEV packages: authenticated
publishing over TLS, ownership with signer pinning, yank, and a
hash-chained audit log. This document declares the completion
criteria, what is implemented against them, and the honest gaps.
It does **not** claim a hosted public registry exists: operating
one (host, domain, public CA certificate, backups, abuse handling)
is deployment work on top of this code.

## Declared criteria (crates.io / npm parity subset)

1. **Auth.** Per-owner bearer tokens; only SHA-256 hashes stored;
   constant-time comparison; revocation; token shown once, passed
   to the client via `YEV_REGISTRY_TOKEN` (never a CLI flag, never
   logged). No tokens configured ⇒ registry is read-only.
2. **Publish over real TLS.** `PUT /packages/{name}/{version}`
   with a signed package tar. https only (plain http refused
   client- and server-side by construction: the server only
   speaks TLS), certificate verification mandatory (system CA
   bundle or `YEV_REGISTRY_CA_FILE`, no skip-verify).
3. **Signature verification on publish and install.** Remote
   publish requires a valid Ed25519 package signature; the server
   verifies signature, per-file SHA-256 exact set, entry hash,
   name/version match, and refuses secret paths, unsafe tar
   entries (links/devices/traversal), and oversized uploads
   (16 MiB body, 4096 files). Consumers verify signatures as
   before, plus `YEV_REQUIRE_SIGNATURE` /
   `YEV_TRUSTED_PUBLIC_KEYS` policy.
4. **Ownership + signer pinning.** First publisher claims the
   package name; only owners publish new versions or yank; the
   signer key is pinned at claim time (a different key is refused
   even for the owner). Claiming a name with locally-published
   signed versions requires the same signer.
5. **Immutability.** A published version can never be replaced
   (409), yanked or not.
6. **Yank.** Owner-only yank/unyank. Yanked versions leave the
   index `versions` list (listed under `yanked`), metadata is
   served with `"yanked":true`, files return 410, and clients
   refuse fresh resolution/download unless `YEV_ALLOW_YANKED=1`
   (lockfile reproduction). Already-cached packages keep
   resolving offline. Local directory registries support the
   same yank state (`yevc yank <name> <version> <registry-dir>`).
7. **Audit log.** Append-only, hash-chained JSON lines
   (`.registry/audit.log`): publish/yank/unyank/token events and
   auth/rejected attempts, with owner and signer fingerprint,
   never token material. Mutations fail closed when the chain is
   broken. `yevc registry audit <dir>` verifies and prints it.
8. **Download/install round-trip.** Fresh project:
   `YEV_REGISTRY=https://… yevc add` + `yevc build` + run, with
   signature policy enforced; publishes/yanks are visible
   immediately (the server is dynamic, no restart).
9. **Additions only.** Local directory publish/resolve and the
   existing https fetch protocol keep working unchanged; the
   index only gained a `yanked` field.

## Architecture

TLS and HTTP framing are YEV (`std/https.yev` over
`std/tls.yev` + `std/http2.yev`): `https_request_raw` on the
client, `https_serve_dynamic` on the server. The server
helper frames each request (HTTP/2 streams and HTTP/1.1
alike, concurrently — see the closure-batch-8 update at the
end) and exchanges raw request/response with the `yevc` host
process through a private IPC directory (per-request
sequence-numbered ready files); registry policy (auth,
ownership, signatures, yank, audit) lives in `src/tools.rs`.
No TLS implementation lives in Rust.

Registry state sits beside the packages:

```
<registry>/
  <name>/<version>/…          published packages (immutable)
  .registry/tokens.json       owner token SHA-256 hashes
  .registry/owners.json       package owners + pinned signer
  .registry/yanked.json       yanked versions
  .registry/audit.log         hash-chained audit entries
```

State files are written atomically (temp + rename). Serving
is concurrent with mutations serialized in the handler (see
the closure-batch-8 update); running operator CLI commands
against the same directory while serving is still
last-writer-wins per file — stop the server for token/owner
surgery.

## Operator flow

```sh
yevc registry token add ./registry --owner alice   # token shown once
yevc registry serve ./registry --port 8443 \
    --cert chain.pem --key leaf.key
yevc registry token list ./registry
yevc registry token revoke ./registry --owner alice [--id <prefix>]
yevc registry audit ./registry
```

Startup verifies every published package (a tampered package
refuses the serve) and validates state files. Each request logs
one line (method, path, status; no headers/bodies).

## Publisher flow

```sh
yevc keygen alice.yevkey
export YEV_REGISTRY_TOKEN=yev_…          # from the operator
export YEV_REGISTRY_CA_FILE=ca.pem       # only for a private CA
yevc publish ./mathx https://registry.example:8443 \
    --sign-key alice.yevkey
yevc yank mathx 1.3.0 https://registry.example:8443
yevc unyank mathx 1.3.0 https://registry.example:8443
```

The package must check (`yevc check` on the entry) before
upload; secrets/build output are excluded exactly as in local
publish.

## Consumer flow

```sh
export YEV_REGISTRY=https://registry.example:8443
export YEV_REQUIRE_SIGNATURE=1           # recommended
yevc add ./app mathx 1.2.0
yevc build ./app
```

## Protocol

```
GET  /packages/{name}                              index (+ yanked list)
GET  /packages/{name}/owners                       owners + signer
GET  /packages/{name}/{version}/yev-package.json   metadata (+ "yanked":true)
GET  /packages/{name}/{version}/files/{path}       file bytes (410 if yanked)
PUT  /packages/{name}/{version}                    publish (Bearer, signed tar)
POST /packages/{name}/{version}/yank | /unyank     yank (Bearer, owner)
```

Status codes: 201 published, 400 invalid/unsigned, 401 bad or
missing token, 403 read-only registry / non-owner / signer
mismatch, 404 unknown, 405 wrong method, 409 version exists,
410 yanked files, 413 over 16 MiB, 422 integrity/signature
failure. Errors are `{"error": "…"}` JSON.

## Classification

**Complete against the declared criteria above** (verified by
`scripts/check_registry7.py`: 32 real-TLS end-to-end checks
including wrong token, non-owner, unsigned, tampered tarball,
yanked install, wrong CA, revoked token, audit tampering; plus
the previous https registry proof and unit tests for the
handler).

**Partial / not claimed** — a production public registry also
needs, and this wave does not provide:

- a hosted instance (domain, public-CA certificate, uptime,
  backups, monitoring);
- self-service accounts (signup, email verification, password
  reset, 2FA, OAuth/trusted publishing) — tokens are
  operator-issued;
- signer key rotation and owner transfer endpoints (operator
  edits `owners.json` today; the audit log does not record
  manual edits);
- rate limiting, abuse/spam controls, download counts, search
  and a web UI;
- concurrent serving (sequential, one connection at a time),
  HTTP/2, compression, chunked request bodies, IPv6 dialing;
- transparency-log witnessing of the audit chain (the chain is
  tamper-evident locally, not externally anchored).

Spec chapter 15 therefore remains **partial** overall; the
registry publish/auth/yank/audit slice is complete against the
criteria declared here.

## Update — closure stage 3 (2026-12-26)

Superseding the "partial / not claimed" list above where it
conflicts, the registry now also implements (verified in
`scripts/check_closure_stage3.py`, 83/83 with the other
stage-3 tracks): channels `stable`/`beta`/`nightly` (owner-set
via `POST /packages/{name}/channels/{channel}`, resolved by
local and HTTP consumers; the index carries `channels`),
search (`GET /packages?q=&limit=`), download counts (successful
metadata GETs — not completed installs), an operator blocklist
(`.registry/blocked.json`, publish refused 403 and audited,
hidden from search), operator advisories
(`.registry/advisories.json`, `GET /advisories`, embedded in the
index, client stderr warnings), global fixed-window rate
limiting (`YEV_REGISTRY_RATE_LIMIT` requests/minute, 429; not
per-IP/per-owner), owner add/remove (`POST
/packages/{name}/owners`, last owner cannot be removed) and
signer rotation (`POST /packages/{name}/rotate-signer`) — all
owner-authenticated, audit-chain-checked before mutation, and
audited. New state files: `.registry/channels.json`,
`downloads.json`, `blocked.json`, `advisories.json`,
`rate.json`. Still not claimed: a hosted public instance,
self-service accounts (signup/email/2FA/OAuth/trusted
publishing), concurrent serving, HTTP/2, compression, chunked
request bodies, transparency-log witnessing, a web UI,
per-IP rate limits, completed-install counts, external
advisory sync. Spec chapter 15 remains partial overall.

## Update — blocklist re-added (closure batch 7, 2026-12-26)

The stage-3 operator blocklist above was lost in the stage-7
merge (the docs survived, the code did not) and is re-added,
preserving every stage-7 registry feature (search, download
counts, owners, signer rotation, channels, advisories, SBOM,
audit-head anchor, rate limit). Verified by
`scripts/check_closure_blocklist.py` (43/43, real TLS +
outside consumer) and a Rust unit test.

- State: `.registry/blocked.json`, a JSON array of package
  names (`{"blocked": [...]}` also accepted on read), read
  live per request. Managed operator-locally with
  `yevc registry block|unblock <dir> <package>` and
  `yevc registry blocked <dir>` (atomic write, audited as
  `block`/`unblock`); blocking a never-published name is
  allowed (pre-emptive squat/abuse protection). There is no
  https block route: the operator runs it on the registry
  host, like token management.
- A blocked name: publish refused 403 and audited (https and
  local-directory publish alike), hidden from search (https
  and local), and index/metadata/files/SBOM refused 403, so
  it cannot be downloaded and refused downloads are not
  counted. Local resolution from the registry directory
  refuses it too; vendor/cache copies already downloaded are
  unaffected (same rule as yanked versions). Advisories for a
  blocked package stay visible so consumers see the warning.
- A corrupt `blocked.json` fails closed (500 / CLI error),
  never silently unblocks. Unblocking restores publish,
  search and download exactly as before.
- Still not claimed: per-version or pattern block rules,
  block reasons/expiry in the state file, an https operator
  route, hosted public instance (unchanged). Spec chapter 15
  remains partial overall; chapters 0/31.

## Update — stage-3 registry routes restored (closure batch 7, 2026-12-26)

The stage-7 registry reimplementation kept the features but
changed several routes/body shapes, so clients built against
the stage-3 surface above got 404/400. Both generations now
work on the same state files; nothing stage-7 was removed.
Verified by `scripts/check_closure_stage3.py` (83/83,
end-to-end), `scripts/check_closure_stage7.py` (78/78),
`scripts/check_closure_blocklist.py` (43/43), a Rust unit
test (`stage3_and_stage7_registry_routes_coexist`), and an
outside-developer trial (publish → both searches → named
channel → consumer `add mathx stable` builds and runs the
channel version, advisory warning on stderr, signed CLI
rotation, SBOM, audit head, global rate limit).

Restored stage-3 surface, beside the stage-7 equivalent:

- Search: `GET /packages?q=&limit=` (default 50, cap 500)
  beside `GET /search?q=`; results carry `versions` (live
  count) as well as name/latest/description/license/owners/
  downloads/channels/advisories. Blocked names hidden on both.
- Channels: `POST /packages/{name}/channels/{stable|beta|
  nightly}` with `{"version":"…"}` (owner only, published
  non-yanked version; `{"version":"none"}` clears) and
  `GET …/channels/{channel}`, beside stage-7
  `POST /packages/{name}/{version}/channel` and
  `GET /packages/{name}/channels`. Same `channels.json`.
- Index: `GET /packages/{name}` (and static snapshots) again
  carries `channels`, `downloads` and embedded `advisories`
  beside `versions`/`yanked`; consumers warn on stderr about
  embedded advisories when resolving.
- Advisories: `GET /advisories` beside
  `GET /packages/{name}/advisories`. The operator file is
  read in both shapes (stage-3 bare array with `versions[]`,
  stage-7 `{"advisories":[…]}` with singular `version`);
  saving writes the stage-7 object with both fields, so a
  stage-3 file upgrades in place without losing entries.
  Advisory JSON always carries both `version` and `versions`.
- Owners: `{"add":"…"}` / `{"remove":"…"}` bodies beside
  stage-7 `{"action":…,"owner":…}` (transfer stays stage-7).
- Signer rotation: stage-3 `{"signer":"<hex>"}` (owner token
  only) beside the stage-7 signed form
  (`new_signer` + both signatures), which the CLI sends and
  which remains the recommended form — a partial signed form
  never falls back to the legacy one, and the response names
  which form was used (`"rotation":"signed"|"stage3-signer"`).
- Download counts: a successful metadata GET counts again
  (stage 3), as does a file GET (stage 7); HEAD and refused
  (blocked/yanked-file) requests do not. Still counts
  requests, not completed installs.
- Rate limiting: stage-3 `YEV_REGISTRY_RATE_LIMIT`
  (global fixed window over all routes, `.registry/rate.json`,
  off unless set) beside stage-7
  `YEV_REGISTRY_RATE_LIMIT_PER_MIN` (per-credential,
  mutations + both search routes). Both apply when both set.
- Consumer channel resolution fixed end to end: a dist-tag
  requirement (`stable`/`beta`/`nightly`/`latest`) is no
  longer mistaken for a legacy exact version, `yevc add
  <pkg> stable` and manifest channel requirements resolve
  through the graph (local and https), other requirements
  must match the channel version, a channel yanked after
  being set does not resolve fresh, and the lock pin from a
  channel resolution is honoured until `yevc update`
  re-resolves the channel.

Still not claimed: a hosted public instance, self-service
accounts, concurrent serving, HTTP/2, per-IP rate limits,
completed-install counts, external advisory sync (unchanged).
Spec chapter 15 remains partial overall; chapters 0/31.

## Update — concurrent serving + HTTP/2 (closure batch 8, 2026-12-26)

Superseding the "concurrent serving / HTTP/2" remainders
above: the registry server is now concurrent and speaks
HTTP/2, verified end to end by
`scripts/check_closure8_registry.py` (real TLS peers:
curl/nghttp2, openssl s_client, Python ssl, plus the
yevc client and an outside consumer that adds, builds
and runs a package). Every earlier registry feature is
preserved on both transports — search (both routes),
downloads, owners, signer rotation, channels,
advisories, SBOM, audit-head anchor, both rate limits,
and the operator blocklist were re-exercised over h2
and under parallel load, beside the existing
blocklist/stage-3/stage-7 checks.

- **Transports on one port.** ALPN offers `h2` then
  `http/1.1`. HTTP/2 clients get multiplexed streams
  (std/http2.yev: HPACK, flow control, SETTINGS/PING/
  GOAWAY/RST, header validation, `Expect: 100-continue`
  answered); HTTP/1.1 and no-ALPN clients keep the exact
  previous behaviour (one request per connection,
  `Connection: close`); a client offering only an
  unknown ALPN fails negotiation in the handshake. Each
  h2 stream is translated to the same raw request the
  host handler already parses and the raw response is
  translated back, so auth/ownership/signature/yank/
  audit policy is identical per transport, including
  HEAD declared-length, yanked-file 410, and the 16 MiB
  body cap (a declared Content-Length over the cap is
  refused 413 from the headers alone, before the body
  is read). The yevc client likewise offers
  `["h2", "http/1.1"]` and speaks what negotiates (no
  ALPN = HTTP/1.1 as before; certificate verification
  unchanged and mandatory, Authorization never-indexed
  in HPACK).
- **Concurrent serving.** One spawned thread per
  connection in the YEV helper (TLS handshake included,
  at most 64 in flight, further connections wait in the
  backlog; 120 s socket timeout per connection), and
  the host answers each framed request on its own
  thread via per-request IPC files
  (`req-<seq>.*`/`resp-<seq>.*`). A silent or trickling
  client no longer blocks anyone, and a client
  vanishing mid-download ends only its connection
  (runtime `tcp_send` now uses `MSG_NOSIGNAL`: EPIPE,
  not a process-killing SIGPIPE).
- **Correctness under parallelism.** Registry mutations
  (PUT/POST) are serialized inside
  `registry_handle_request` (write lock), reads run in
  parallel (read lock; state files and packages appear
  by atomic rename), and the download/rate counters hold
  their own mutex — proven by: exactly-one-winner
  parallel publish of one version (the loser gets the
  immutability refusal), six parallel publishes landing,
  24 parallel downloads counting exactly 24, parallel
  channel mutations leaving a verifiable audit chain,
  and the global rate limit still tripping under
  parallel load.
- **Limits, named.** Requests on one h2 connection are
  answered in completion order (the connection object
  is single-threaded; other connections run parallel);
  HTTP/1.1 keep-alive is still not offered (one request
  per connection); compression and chunked request
  bodies remain unsupported; TLS throughput is the YEV
  crypto cost it was before (large packages are slow,
  which is why oversized bodies are refused from the
  headers). Still not claimed: a hosted public instance
  (host/domain/public CA/uptime/backups/abuse handling
  are deployment, external), self-service accounts
  (signup/email/2FA/OAuth/trusted publishing),
  transparency-log witnessing, a web UI, per-IP rate
  limits, completed-install counts, external advisory
  sync. Spec chapter 15 remains partial overall;
  chapters 0/31, counters unchanged by this batch.

## Update — accounts, transparency, per-IP limits, compression, keep-alive (closure batch 9, 2026-12-26)

Superseding the matching remainders above. Verified end
to end by `scripts/check_closure9_registry.py` (real TLS
peers: curl on HTTP/2 and HTTP/1.1, Python ssl/http.client
raw sockets, openssl verifying Ed25519 signatures, plus
the yevc client and an outside consumer that adds, builds
and runs a package). Every earlier registry feature is
preserved on the same registry — publish/search (both
routes), channels, advisories, SBOM, owners, yank/unyank,
operator blocklist, hash-chained audit, concurrent
serving and HTTP/2 were re-exercised beside the new
routes. Work was additions-only in a worktree from
`f900fce`, with a dated backup note outside the repo
(`~/workspace/backups-2026-12-26-yev-closure9-registry-pre/`).

- **Self-service accounts** (`/accounts/*`). Signup is an
  operator opt-in (`YEV_REGISTRY_SIGNUP=1`): a registry
  that never enables it keeps the previous posture
  exactly (operator-issued tokens only), while existing
  accounts can still log in if signup is later disabled.
  `POST /accounts/signup` (username = package-name rules,
  reserved names and impersonating an existing token or
  package owner refused, password at least 12 characters),
  `POST /accounts/verify`, `POST /accounts/login`,
  `POST /accounts/password-reset[/confirm]`,
  `GET /accounts/me`, `GET|POST /accounts/tokens`,
  `POST /accounts/tokens/revoke`, `POST /accounts/password`,
  and TOTP `POST /accounts/totp/enroll|confirm|disable`
  (RFC 6238, HMAC-SHA-256, replay-protected). Passwords
  are PBKDF2-HMAC-SHA256 (120k iterations, per-account
  salt, count stored per account); verification/reset
  tokens are single-use, expiring, stored only as hashes,
  and never returned over HTTP — they are appended to a
  private mail spool (`.registry/mail-outbox.jsonl`, mode
  0600) for the operator's mailer to drain; the registry
  itself sends no mail, so a hosted deployment must wire
  a mail provider to that spool. Login failures are
  generic, unknown users cost the same PBKDF2 work, and
  repeated failures lock the account (429 +
  `Retry-After`). Successful verify/login issues an
  ordinary registry bearer token (only its hash stored,
  now with a label), so account users publish under the
  same ownership/signature rules as operator tokens.
  Password reset/change revokes all outstanding tokens.
  Account events are audited; passwords and tokens never
  are. CLI: `yevc registry account signup|verify|login|
  password-reset` (secrets via environment only).
  OAuth/trusted publishing against an external identity
  provider is not implemented.
- **Transparency witnessing** (`/transparency/*`). A
  Merkle tree (RFC 6962 style leaf/node domain
  separation) over the audit entry hashes:
  `GET /transparency/checkpoint` serves entries/head/
  root/timestamp, signed with Ed25519 when a checkpoint
  key exists (`yevc registry witness-init <dir>` creates
  `.registry/checkpoint.key`, refusing overwrite, or
  `YEV_REGISTRY_CHECKPOINT_KEY_FILE` points at a keygen
  seed; without a key the checkpoint is served explicitly
  `signed:false`). The canonical signed message is public
  (`yev-registry-checkpoint v1` + entries/head/root/ts).
  `GET /transparency/proof/{seq}` serves inclusion proofs
  that fold to the root, `GET /transparency/log` pages
  the entry hashes, and `POST /transparency/witness`
  accepts an independent witness's Ed25519 cosignature
  only when its entries/head/root exactly match the
  recomputed prefix tree — a forked or future head is
  refused 422. Cosignatures live in
  `.registry/witnesses.json` and are shown on the
  checkpoint; they are deliberately not audit-appended
  (that would move the head being witnessed).
  `yevc registry checkpoint <dir|https://…>` prints a
  checkpoint; `yevc registry witness <https://…> --key
  <witness.yevkey>` verifies the registry signature
  before cosigning. Running independent witnesses and
  comparing checkpoints over time is operations, external
  to this code.
- **Per-IP rate limits.**
  `YEV_REGISTRY_RATE_LIMIT_PER_IP_PER_MIN` caps requests
  per rolling minute per client IP across all routes;
  account routes default to 30/min/IP even when it is
  unset (`0` disables). The client IP is the transport
  peer injected by the TLS helper (`x-yev-internal-peer`,
  client copies stripped on both transports);
  `X-Forwarded-For` is trusted only with
  `YEV_REGISTRY_TRUST_PROXY=1`. Buckets persist in
  `.registry/rate-ip.json` keyed by a hash of the IP (the
  state file is not a visitor log), bounded and pruned.
  It composes with the existing global and per-credential
  limits; every 429 now carries `Retry-After`.
- **Compression and chunked bodies.** Responses are
  gzip/deflate content-coded when the client accepts it
  (`Accept-Encoding`, `q=0` honoured), the body is at
  least 256 bytes and coding actually shrinks it, with
  `Vary: Accept-Encoding` and HEAD declaring the coded
  length. Request bodies may arrive
  `Content-Encoding: gzip|deflate` (decoded before
  routing, decompressed size capped at the same 16 MiB;
  unsupported coding 415, malformed 400, over-cap 413)
  and/or `Transfer-Encoding: chunked` (extensions and
  trailers accepted, decoded and re-framed);
  Transfer-Encoding together with Content-Length is
  refused 400, a non-chunked final transfer coding 501.
  The DEFLATE/gzip/zlib codec is implemented in the host
  (no external crates) and the yevc client both offers
  and decodes gzip/deflate.
- **HTTP/1.1 keep-alive.** The dynamic server keeps
  HTTP/1.1 connections open (HTTP/1.0 only on request,
  `Connection: close` always honoured), reads pipelined
  requests from a persistent buffer, answers
  `Expect: 100-continue`, caps a connection at 100
  requests, and states the real disposition in every
  response's `Connection` header. The static file server
  remains one request per connection.

Still not claimed: a hosted public instance (host,
domain, public CA, uptime, backups and abuse handling
are deployment, external), mail delivery wiring,
independent witness operation, OAuth/trusted publishing,
a web UI, completed-install counts, external advisory
sync. Spec chapter 15 remains partial overall; chapters
0/31, counters unchanged by this batch.

## Update — web UI + completed-install counts (closure batch 16, 2026-12-26)

Superseding the "a web UI, completed-install counts"
remainders above: `GET /ui` and `GET /ui/packages/{name}`
serve a read-only, HTML-escaped browse/search and package
page over the same data as the JSON routes (blocked
packages hidden/refused as in search), and
`POST /packages/{name}/{version}/installed` records a
client report sent after fetch+verify+install, counted in
`.registry/installs.json` separately from `downloads`
(metadata/file requests) and exposed as `installs` in the
package index, search results and the web UI. Yanked
versions refuse the report (410). It is a client report,
rate-limited per IP and per credential, not proof against
a determined inflator. Verified by the
`closure16_web_ui_and_completed_install_counts` unit test
in `src/tools.rs`; detail in `docs/closure16-a.md`. Still
not claimed: a hosted public instance, mail delivery
wiring, independent witness operation, OAuth/trusted
publishing, external advisory sync. Counters unchanged.
