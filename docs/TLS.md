# TLS in YEV — completion criteria, state, limits

The TLS stack is written in YEV itself: `std/crypto.yev`
(primitives), `std/x509.yev` (certificates and private keys),
`std/tls.yev` (TLS 1.3 + TLS 1.2 client and server,
client certificates, PSK/session resumption), `std/https.yev`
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
4. **Failure is clean.** Malformed handshakes, peers below
   the configured minimum version, ALPN mismatch, mismatched
   cert/key pairs and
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
- **TLS client (1.3 + 1.2): complete by the wave-6
  criteria, partial vs Go/Rustls overall.** Three 1.3
  suites + six ECDHE+AEAD 1.2 suites + three ECDHE-PSK
  1.2 suites, X25519/secp256r1, SNI, single-name ALPN,
  HRR, KeyUpdate, EMS, downgrade sentinel, client
  certificates, PSK + ticket resumption with exported
  sessions, mandatory verification. Missing: P-384/X448
  groups, SHA-384/512 signature schemes (chain or
  handshake), OCSP stapling, multiple ALPN names, IPv6
  dialing, session-ID resumption, 0-RTT (never sent).
- **TLS server (1.3 + 1.2): complete by the wave-6
  criteria, partial vs Go/Rustls overall.** Same suite/
  group set, HRR with cookie, ALPN selection, SNI
  acknowledgement (one certificate regardless of name),
  client-certificate request/require with clientAuth
  verification, stateless AEAD-encrypted tickets (caller
  supplies `ticket_key`; without it no tickets are
  issued), external PSK, KeyUpdate. Missing: OCSP
  stapling, SNI-based certificate selection, ticket-key
  rotation, concurrent connection handling in the library
  (the accept loop is the caller's), session-ID cache.
- **X.509: partial.** RSA/EC P-256, SHA-256-family chain
  signatures, SAN/wildcard/IP, validity, CA/usage
  constraints, unknown critical extensions rejected.
  Missing: SHA-384/512 chain signatures, other curves,
  name constraints, revocation (CRL/OCSP), AIA fetching,
  cross-signed path search.
- **HTTPS + registry over TLS: partial.** Fetch with
  verification and downgrade-refusing redirects; dynamic
  serve (publish/yank visible without restart) with
  authenticated publish over TLS, ownership, yank and an
  audit log (wave 7, `docs/REGISTRY.md`). Missing: a hosted
  public registry instance and the account/operations layer
  around it (see REGISTRY.md classification).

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
- Exported sessions (`tls_export_session`) and the server
  `ticket_key` are credentials: the session string carries
  the resumption/master secret, and anyone with the ticket
  key can mint tickets carrying any client identity. Store
  both like private keys. Tickets expire after 24 h
  (server-issued); a tampered/expired ticket is declined
  and a full verified handshake runs instead, while a
  valid ticket with a wrong PSK binder aborts.
- TLS 1.2 renegotiation is refused (`no_renegotiation`);
  only the secure-renegotiation indication is sent.
  Compression, CBC, static RSA and TLS < 1.2 are not
  offered or accepted.

## Verification

- `python3 scripts/check_tls.py` — client wave: RFC vectors
  and client handshakes against Python/OpenSSL servers.
- `python3 scripts/check_tls12.py` — wave 6: PRF/P-256/
  binder/ticket vectors, every TLS 1.2 suite forced in
  both directions against Python/OpenSSL, mTLS
  accept/reject in 1.2 and 1.3, resumption second
  connections (YEV/Python/OpenSSL each side), external
  PSK, downgrade sentinel, version pinning.
- `python3 scripts/check_tls_server.py` — AES-GCM/SHA-384/
  signing vectors, server and AES-suite client against
  OpenSSL/Python in both directions with each suite forced,
  HRR completion against raw peers (OpenSSL/Python never
  trigger it), KeyUpdate, rejections, and the HTTPS
  registry end-to-end (`tests/tools_https_registry_e2e.py`).

## Wave 6 criteria (TLS 1.2, client certificates, PSK/resumption)

Declared before implementation, against RFC 5246/5288/5077/
7627/7905/8446 and Go `crypto/tls` / Rustls behaviour:

1. TLS 1.2 client+server, ECDHE+AEAD only: ECDHE-RSA and
   ECDHE-ECDSA with AES-128-GCM-SHA256, AES-256-GCM-SHA384
   and CHACHA20-POLY1305-SHA256; X25519 and secp256r1 groups;
   SNI, ALPN, extended master secret, secure renegotiation
   indication, downgrade sentinel checks. No CBC, RC4, static
   RSA key transport, TLS < 1.2, compression, or renegotiation.
   Version range is configurable (min/max); default negotiates
   1.3 down to 1.2.
2. Client certificates both directions, TLS 1.2 and 1.3:
   server may request (optionally or required) and verifies
   chain/validity/clientAuth EKU against caller-supplied client
   CA anchors; client presents chain+key when asked. Required
   + absent/wrong-CA/expired/wrong-EKU fails the handshake.
   Server never accepts an unverified client certificate;
   client never sends one unasked. No skip-verify anywhere.
3. Resumption/PSK: TLS 1.3 PSK resumption (client captures
   NewSessionTicket, exports/imports an opaque session, offers
   psk_dhe_ke with binder; server issues stateless encrypted
   tickets when a ticket key is configured and validates
   binder/expiry); TLS 1.2 session-ticket resumption (RFC 5077,
   abbreviated handshake, EMS binding); external PSK for
   TLS 1.3 (both sides) and ECDHE-PSK AEAD suites for TLS 1.2
   where the peer supports them. Tickets are AEAD-encrypted
   under a caller-supplied key, carry expiry + client identity,
   and a resumed connection reports `tls_resumed` and the
   authenticated peer identity.
4. Interop verified against real peers both directions:
   OpenSSL `s_server`/`s_client` and Python `ssl`, forced
   TLS 1.2 per suite, forced TLS 1.3, mTLS accept/reject cases,
   resumption second-connection cases; wrong CA/hostname/
   expired still rejected in 1.2. Existing TLS 1.3 checks keep
   passing (the old "TLS 1.2-only peer rejected" case becomes
   "rejected when min version is pinned to 1.3").

## Update — closure stage 2 (2026-12-26)

Superseding the "missing" lists above where they conflict:
SHA-384/SHA-512 chain signatures and handshake signature
schemes (RSA PKCS#1, RSA-PSS with matching MGF1, ECDSA
P-256), multiple ALPN names (`alpn_list`, server
preference, unoffered selection refused), SNI-based
certificate selection (`sni_certs`, exact beats
single-label wildcard, `require_sni_match` refuses with
unrecognized_name), and ticket-key rotation
(`ticket_keys_old` opens, `ticket_key` seals) are
implemented and verified against Python ssl/OpenSSL in
`scripts/check_closure_stage2.py` (82/82 with the other
stage-2 tracks). Mandatory verification is unchanged: no
skip-verify anywhere, wrong CA/hostname still rejected.
Still missing, named in `docs/closure-stage2.md`: P-384/
X448 groups, OCSP stapling, name constraints, CRL/OCSP
revocation, AIA, cross-signed path search, session-ID
resumption, encrypted private keys, IPv6 dialing,
constant-time audit. 0-RTT is never sent, deliberately.

## Update — closure stage 3 (2026-12-26)

Superseding the "missing" lists above where they conflict:
name constraints (DNS/IP permitted+excluded, unevaluated
permitted types fail closed), CRL revocation (client and
server client-certificate paths, fail-closed, optional
coverage requirement), OCSP stapling both directions (TLS 1.3
CertificateEntry and TLS 1.2 CertificateStatus, client
`request_ocsp`/`require_ocsp`, server `ocsp_response_hex`),
AIA/CRL distribution-point URL extraction (fetching inside
path validation deliberately not done — no SSRF-shaped
default), cross-signed path search over an unordered
intermediate pool, and IPv6 literal dialing (`::1` proven)
are implemented and verified against OpenSSL/Python ssl in
`scripts/check_closure_stage3.py` (83/83 with the other
stage-3 tracks), including OpenSSL `s_client -status`
verifying a YEV server's staple. Mandatory verification is
unchanged: no skip-verify anywhere; wrong CA/hostname,
revoked certificates and a missing required staple fail real
handshakes. Still missing, named in `docs/closure-stage3.md`:
P-384/X448 groups, encrypted private keys, session-ID
resumption, AIA/OCSP/CRL fetching and OCSP request
generation, policy processing beyond name constraints,
constant-time audit. 0-RTT is never sent, deliberately.
## Update — closure stage 6 (2026-12-26)

Superseding the stage-2 "still missing" list: P-384/X448
groups (server preference, HelloRetryRequest, `groups`
config), P-384 certificates and mTLS, name constraints,
CRL revocation (`crl_pem`/`require_crl`, fail-closed),
OCSP stapling with must-staple enforcement, AIA parsing
plus opt-in plain-HTTP caIssuers fetch (`fetch_aia`),
cross-signed/out-of-order-intermediate path search,
TLS 1.2 session-ID resumption (`TlsServer` cache), and
encrypted PKCS#8 keys (PBES2/PBKDF2/AES-CBC,
`key_passphrase`) are implemented and verified against
OpenSSL/Python ssl in `scripts/check_closure_stage6.py`
(104/104 with the other stage-6 tracks), including IPv6
dialing and wrong-CA/hostname rejection. Still missing,
named in `docs/closure-stage6.md`: constant-time audit,
AIA over https, live OCSP requests, P-521/Ed448. 0-RTT
is never sent, deliberately.

## Update — closure batch 7 OCSP restore (2026-12-26)

The stage-6 merge had dropped the stage-3 OCSP config names
(`request_ocsp`/`require_ocsp`, server `ocsp_response_hex`)
and related stage-3 x509 names (`serial`,
`permitted_dns`/`excluded_dns`, `permitted_ips`/`excluded_ips`,
`aia_ocsp_urls`, `aia_issuer_urls`, `crl_urls`,
`x509_clone_cert`, leaf-form `x509_verify_chain_pool`), and
the TLS 1.2 client rejected the ServerHello `status_request`
extension (5) its own server sends. All are restored
alongside the stage-6 names with unified semantics: either
request name sends `status_request` (default on; both false
disables), `require_ocsp` implies the request and refuses a
missing staple in TLS 1.3 and 1.2, a presented staple is
always verified, must-staple stays enforced, the server
staples `ocsp_response_hex` or `ocsp_staple_hex` (both set
to different values is a configuration error), and the
1.2 ServerHello/CertificateStatus pair must agree.
Mandatory verification is unchanged: no skip-verify
anywhere. Verified: stage-3 TLS/pool checks (good/revoked/
missing-required staple in both versions, OpenSSL
`s_client -status`, name constraints, CRL, cross-signed
pool) and stage-6 104/104 (P-384/X448, must-staple, AIA
fetch, session-ID). The stage-3 registry section still
fails on this base for the separate stage-3-vs-stage-7
registry API divergence (search/channels/downloads/
owners/rotation/advisories routes), not TLS. Still
missing: constant-time audit, AIA over https, live OCSP
requests, P-521/Ed448. 0-RTT is never sent, deliberately.

## Update — closure batch 10 track E (2026-12-26)

P-521 and Ed448 certificates are implemented: X.509 chain
verification and SEC1/PKCS#8 keys for both, TLS 1.3 schemes
`ecdsa_secp521r1_sha512` and `ed448` offered/selected both
directions, P-521 also in TLS 1.2 (Ed448 stays 1.3-only).
Verified against OpenSSL-generated chains and live
handshakes both ways in `scripts/check_closure10_stage69.py`.
Still missing at that point: constant-time audit, AIA
over https, live OCSP requests (both closed in batch 12
below). 0-RTT is never sent, deliberately.

## Update — closure batch 12 track D (2026-12-26)

AIA fetching now works over **https** as well as http
(`tls_fetch_aia_certificates_with_roots`,
`tls_http_fetch`): the endpoint is verified against the
caller's trust anchors with the URI host as SNI/hostname
— no skip-verify, and plain `tls_fetch_aia_certificates`
still refuses https because it has no roots. Inside
`tls_verify_chain_full`, https AIA verifies against the
same roots as the chain, and the nested connection never
fetches AIA or OCSP itself, so verification cannot
recurse. Certificate-supplied URIs are refused if they
carry userinfo, a fragment or header-injection bytes;
redirects are followed at most three times and an
https→http downgrade is refused; bodies are capped at
1 MiB, chunked encoding is decoded, and DER or PEM
certificates are accepted.

OCSP **request building** is implemented in
`std/x509.yev` (`x509_ocsp_build_request`,
`x509_ocsp_build_request_multi`,
`x509_ocsp_build_request_sha256`): unsigned RFC 6960
requests with SHA-1/256/384/512 CertIDs and an optional
nonce extension, refusing an issuer that does not match
the leaf. Live fetching (`tls_ocsp_fetch`,
`tls_ocsp_fetch_der`) POSTs the request over http or
verified https and validates the response exactly like a
staple; a declared non-OCSP content type is refused. A
sent nonce's echo is not required of the responder, and
signed OCSP requests are not generated. Verified against
OpenSSL's OCSP responder (request parsing, good/revoked,
multi-cert) and Python https endpoints in
`scripts/check_closure12_stage57.py`. Still missing:
constant-time audit. 0-RTT is never sent, deliberately.
