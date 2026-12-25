# TLS/crypto wave — state and limits

> Superseded in part by the deepen-wave-3 TLS track: AES-GCM,
> SHA-384, signing, a TLS 1.3 server, HelloRetryRequest and
> the registry over TLS now exist. Current state, completion
> criteria and classification are in `docs/TLS.md`; this file
> remains the record of the original client wave.

Three new std units written in YEV itself (73 std units total),
plus one new builtin. Everything below is verified by
`python3 scripts/check_tls.py` (`tests/tls/run_tls.py`); nothing
here is a stub presented as real.

## What exists

- `std/crypto.yev` — X25519 (RFC 7748, incl. all-zero
  shared-secret rejection), ChaCha20 + Poly1305 +
  ChaCha20-Poly1305 AEAD (RFC 8439), HKDF extract/expand over
  HMAC-SHA256 (RFC 5869), a 16-bit-limb bignum, RSA
  PKCS#1 v1.5 + PSS/MGF1-SHA256 verification, ECDSA P-256
  verification, and `crypto_os_random`.
- `os_random(n)` builtin — OS CSPRNG bytes via `getrandom(2)`
  in all three runtimes (`yev_rt_syscall.s`, `yev_rt.s`,
  `yev_rt_aarch64.s`). Failure returns the empty string and
  `crypto_os_random` turns that into `None`; there is no
  fallback to the statistical PRNG.
- `std/x509.yev` — DER parsing with strict length checks, RSA
  and EC P-256 keys, sha256WithRSA / RSASSA-PSS(SHA-256) /
  ecdsa-with-SHA256 signatures, validity window, SAN
  dNSName (exact + single-label wildcard) and IPv4 matching
  (no CN fallback), basicConstraints / keyUsage /
  extendedKeyUsage, unknown critical extensions rejected,
  chain validation to caller-supplied PEM trust anchors.
- `std/tls.yev` — TLS 1.3 client (RFC 8446), exactly one
  suite offered: `TLS_CHACHA20_POLY1305_SHA256` with X25519.
  SNI, ALPN, CertificateVerify (rsa_pss_rsae_sha256,
  ecdsa_secp256r1_sha256), Finished both ways, app-data
  send/recv, KeyUpdate honored, NewSessionTicket parsed and
  ignored, close_notify. **No skip-verify mode exists**:
  chain + hostname verification against the caller's PEM
  anchors is mandatory on every connection.

## Verification (scripts/check_tls.py, 22/22)

- Python references independently re-derive the RFC 7748 /
  5869 / 8439 values; the YEV vector program
  (`tests/tls/01_vectors.yev`, 21 checks) asserts them
  byte-for-byte, including tamper rejection (flipped
  ciphertext/tag/AAD) and small-order X25519 rejection. Run
  through both the syscall runtime and `--linker=cc`.
- Real handshakes + app-data echo against local Python `ssl`
  servers and `openssl s_server` (TLS 1.3, ChaCha20-Poly1305
  negotiated), certificates generated at test time by
  OpenSSL: RSA leaf/RSA CA, EC P-256 leaf/RSA CA, RSA
  leaf/EC CA — both CertificateVerify algorithms and both
  chain-signature algorithms exercised. ALPN negotiated.
- Negatives must fail and do: wrong CA, wrong hostname,
  expired chain, not-yet-valid chain.
- `cargo test` 53/53; `cargo fmt --check` clean; clippy has
  2 pre-existing warnings in untouched files
  (`src/main.rs`, `src/assembler.rs`), none in this wave.

## Honest limits

- Client only; no TLS server, no TLS ≤1.2, no AES-GCM suite
  (no AES in std/crypto.yev), no HelloRetryRequest, no
  PSK/session resumption, no 0-RTT, no client certificates.
- X.509: SHA-256 signatures only (SHA-384/512 chains are
  rejected), P-256 only, no name constraints / policy /
  revocation (CRL/OCSP) / AIA, no cross-signed path search
  beyond presented order; trust-anchor expiry itself is not
  checked.
- `tcp_connect` dials `localhost` or a dotted IPv4 literal;
  resolve names via `std/dns.yev` first and pass the DNS name
  separately for SNI/hostname verification.
- Not constant-time audited: the X25519 ladder and tag
  compare avoid secret-dependent branches, but Stage-0
  codegen is unaudited and bignum division is variable-time.
  Correct and interoperable, not hardened.
- AArch64 `os_random` is implemented but untested here (no
  qemu/device in this environment); x86-64 is tested.
- This wave does not complete YEV: it closes the TLS/crypto
  gap only, within the limits above.
