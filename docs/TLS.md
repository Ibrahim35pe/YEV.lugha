# TLS in YEV — completion criteria, state, limits

The TLS stack is written in YEV itself: `std/crypto.yev`
(primitives), `std/x509.yev` (certificates and private keys),
`std/tls.yev` (TLS 1.3 client and server), `std/https.yev`
(HTTPS fetch and TLS file serving, the layer the package
registry runs on), plus SHA-384/SHA-512 in `std/hash.yev`.
Rust is Stage-0 bootstrap only: `yevc` compiles and runs
helpers built from these units for registry fetch/serve; no
TLS implementation lives in Rust.

## Completion criteria

Defined against RFC 8446, the YEV specification's security
expectations, and what a developer coming from Go's
`crypto/tls`, Rustls, Kotlin/OkHttp or Swift/Network expects
to be able to do:

1. **Primitives byte-exact.** Every primitive matches its
   published vectors (FIPS 197, SP 800-38D, RFC 5116,
   FIPS 180-4, RFC 6979, RFC 7748/5869/8439) and an
   independent reference implementation in the check script.
2. **Interop both directions, every suite.** Client and
   server complete real handshakes and echo application
   data against OpenSSL and Python `ssl` peers, with each
   of the three TLS 1.3 suites forced separately, EC P-256
   and RSA certificates, ALPN, fragmented/large records,
   KeyUpdate, and HelloRetryRequest.
3. **Verification cannot be skipped.** Chain, validity,
   hostname, usage constraints and CertificateVerify are
   checked on every client connection; wrong CA, wrong
   hostname and expired certificates fail real handshakes.
   There is no skip-verify option anywhere, in the library
   or the registry client.
4. **Failure is clean.** Malformed handshakes, TLS 1.2-only
   peers, ALPN mismatch, mismatched cert/key pairs and
   tampered registry content produce errors (and fatal
   alerts where the record layer allows), never hangs or
   silently accepted data.
5. **Registry over TLS end to end.** `yevc registry serve`
   serves a verified snapshot over TLS; `YEV_REGISTRY=
   https://...` fetches with certificate verification
   (system CA bundle or `YEV_REGISTRY_CA_FILE`), per-file
   SHA-256 and signature policy unchanged from HTTP.
6. **Usable by an outside developer.** Public API documented
   in the unit headers, a runnable example
   (`examples/tls_echo.yev`), and error strings that name
   the actual failure.

## Classification

- **AES-GCM (128/192/256) + SHA-384/512 + signing
  (RSA-PSS, ECDSA P-256 RFC 6979): complete by the
  criteria above.** Not constant-time (see below).
- **TLS 1.3 client: partial.** Complete for the three
  suites, X25519, SNI, single-name ALPN, HRR, KeyUpdate,
  mandatory verification. Missing vs Go/Rustls: TLS 1.2,
  other groups (P-256/P-384 key share), client
  certificates, session resumption/PSK, OCSP stapling,
  multiple ALPN names, IPv6 dialing.
- **TLS 1.3 server: partial.** Same suite/group set, HRR
  with cookie, ALPN selection, SNI acknowledgement (one
  certificate regardless of name), KeyUpdate. Missing:
  TLS 1.2, client-certificate requests, session tickets /
  resumption, OCSP stapling, SNI-based certificate
  selection, concurrent connection handling in the library
  (the accept loop is the caller's).
- **X.509: partial.** RSA/EC P-256, SHA-256-family chain
  signatures, SAN/wildcard/IP, validity, CA/usage
  constraints, unknown critical extensions rejected.
  Missing: SHA-384/512 chain signatures, other curves,
  name constraints, revocation (CRL/OCSP), AIA fetching,
  cross-signed path search.
- **HTTPS + registry over TLS: partial.** Fetch with
  verification and downgrade-refusing redirects; serve a
  verified snapshot. Missing: publish over TLS (publish
  locally or via Studio HTTP), live reload of the snapshot
  (restart to pick up new versions), a public registry.

## Security notes, plainly

- No skip-verify mode exists in the library, the HTTPS
  layer, or the registry client. If verification cannot be
  performed (no CA bundle), the fetch fails.
- The implementation is correct and interoperable, not
  hardened: bignum division, scalar multiplication and
  GHASH are variable-time, and the Stage-0 compiler has not
  been audited for constant-time code generation. Do not
  expose a server built on this to timing-attack
  adversaries without that stated limit.
- Private keys must be unencrypted PKCS#8 / PKCS#1 / SEC 1
  (RSA ≥ 2048 or EC P-256). Encrypted keys are refused;
  there is no passphrase handling.
- The server checks the private key matches the leaf
  certificate before listening.

## Verification

- `python3 scripts/check_tls.py` — client wave: RFC vectors
  and client handshakes against Python/OpenSSL servers.
- `python3 scripts/check_tls_server.py` — AES-GCM/SHA-384/
  signing vectors, server and AES-suite client against
  OpenSSL/Python in both directions with each suite forced,
  HRR completion against raw peers (OpenSSL/Python never
  trigger it), KeyUpdate, rejections, and the HTTPS
  registry end-to-end (`tests/tools_https_registry_e2e.py`).
