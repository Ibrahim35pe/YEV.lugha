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
`std/tls.yev`): `https_request_raw` on the client,
`https_serve_dynamic` on the server. The server helper frames
one request per connection and exchanges raw request/response
with the `yevc` host process through a private IPC directory
(sequence-numbered ready files); registry policy (auth,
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

State files are written atomically (temp + rename). The server
is sequential (one connection at a time), which serializes
mutations; running operator CLI commands against the same
directory while serving is last-writer-wins per file — stop the
server for token/owner surgery.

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
