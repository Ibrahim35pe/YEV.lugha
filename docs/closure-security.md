# Closure: `yev.security` / `yev.crypto` (spec chapter 20.9)

Classification (Ibrahim's categories): **(2) complete here
except device/external proof.** Every catalog function of
chapter 20.9 is implemented for real on this machine with
safe-by-default pinned semantics — AEAD-only encryption,
Ed25519 signatures, OS-CSPRNG randomness with no fallback,
constant-time comparison, and a password-encrypted
`secureStore` file (PBKDF2-HMAC-SHA256 + ChaCha20-Poly1305,
atomic replace, mode 0600) — proven against Python
hashlib/hmac, OpenSSL, libsodium and libargon2. What
remains is category (2) only, named below: the Android
Keystore / iOS Keychain adapter behind the same put/get
surface and device proof, an independent security audit of
the implementations (spec 20.9 asks for audited providers;
the algorithms are the published standard ones and YEV
designs none of its own, but the code is YEV's own and has
not been audited), and constant-time code generation in
the compiler/runtime, which has not been audited either.
No closable-here remainder is left in category (3) against
the documents' requirements. Chapter 20 as a whole stays
partial; this pass closes 20.9 only.

Evidence: `scripts/check_closure_security.py` — **362 REF
comparisons**: digests/HMAC over 9 algorithms × boundary
lengths and key lengths vs hashlib/hmac, SHAKE vs hashlib,
ChaCha20-Poly1305/XChaCha20-Poly1305 vs libsodium,
AES-128/192/256-GCM vs OpenSSL EVP, Ed25519 vs RFC 8032
vectors and libsodium (including S = L, small-order and
non-canonical public-key rejection), ECDSA P-256 both
directions vs the OpenSSL CLI, X25519 vs libsodium-checked
vectors with small-order rejection, P-256 agreement
symmetry and off-curve rejection, HKDF vs RFC 5869 and a
Python reference, PBKDF2/scrypt vs hashlib (RFC 7914
vectors), Argon2id vs libargon2 over four parameter sets
(multi-lane, multi-pass, non-multiple memory) plus PHC
string interop in both directions, password-hash
interop encodings built by hashlib, tamper matrices for
every AEAD form and for the secureStore file (ciphertext,
salt, iteration count, magic, truncation), secureStore
decrypted independently with hashlib + libsodium, file
mode 0600 and plaintext-absence checks, an
outside-developer trial (X25519 + HKDF + seal, Ed25519
license sign/verify, secureStore token, password login),
a `--linker=cc` libc-runtime rerun, AArch64 emit +
`clang --target=aarch64-linux-gnu` assembly, and
self-host checker/compiler execution of the new
`io_chmod` builtin. Regressions: `cargo test` 81/81,
`cargo clippy` clean, `check_tls.py` 22/22,
`check_closure_io.py` 126 REF, `check_deepen9_stdcore.py`
1022 REF, `check_deepen11_engines.py` PASS,
`check_deepen11_dns.py` 78 REF, `yevc fmt --check` clean
on `std/security.yev` and `std/io.yev`.

## Requirements enumerated from the documents

Chapter 20.9 (main spec, p. 41) lists nine functions and
one rule; chapter 20 adds a general rule for every stdlib
function; chapter 24.2 (trust boundaries) and Mobile
Extensions §10.1 (Mobile Security Engine) add the
safe-interface, keystore and no-home-grown-crypto
requirements around them. Signatures in the spec are
preliminary and are pinned in the `std/security.yev`
header, the way `yev.io` pinned 20.6: fallible operations
return `Result<_, SecurityError>`, byte strings are the
`Bytes` type from `std/io.yev`.

| # | Requirement | Surface | Evidence |
|---|---|---|---|
| 1 | `hash(data, algorithm)` | `hash(&Bytes, &String)` in `std/security.yev`: sha224/256/384/512, sha3-224/256/384/512, blake2b; md5/sha1 refused `UnsupportedAlgorithm` (SHA-1 primitive remains in `std/hash.yev` for protocol interop only); `shake128/256` XOF forms | REF vs hashlib, 9 algorithms × 15 boundary lengths incl. padding/rate edges, 100000-byte input |
| 2 | `hmac(data, key, algorithm)` | `hmac(&Bytes, &Bytes, &String)`, same algorithm set, each digest's own block size | REF vs Python `hmac`, key lengths 0..200 incl. longer-than-block |
| 3 | `randomBytes(count)` | OS CSPRNG via `os_random` (getrandom(2)), no fallback — failure is `RandomUnavailable`, never PRNG output; 0 is empty, negative/>1 MiB `InvalidInput` | Length/distinctness/bounds checks |
| 4 | `encrypt(data, key, nonce)` | AEAD only: ChaCha20-Poly1305 catalog form; `encrypt_aead` adds XChaCha20-Poly1305 and AES-128/192/256-GCM with AAD; `seal` is the nonce-managed form (random 24-byte nonce prepended). No unauthenticated mode exists in the surface | REF vs libsodium (ChaCha/XChaCha) and OpenSSL EVP (AES-GCM all key sizes, empty plaintext) |
| 5 | `decrypt(ciphertext, key, nonce)` | Tag verified before any plaintext; tampered ciphertext/tag/nonce/key/AAD or truncation is `AuthenticationFailed` | Tamper matrix, all forms |
| 6 | `sign(data, privateKey)` | Ed25519 (RFC 8032), 32-byte seed, deterministic; `sign_ecdsa_p256` raw r‖s, RFC 6979 nonces, low-s | RFC 8032 vectors 1–3, libsodium cross-check, OpenSSL verifies YEV ECDSA |
| 7 | `verify(data, signature, publicKey)` | `Ok(false)` for well-formed-but-wrong, `Err` for malformed; strict Ed25519 acceptance (S < L, canonical points, small-order A/R rejected — ZIP-215 permissive encodings deliberately not accepted) | Forgery/malformation matrix; YEV verifies OpenSSL ECDSA |
| 8 | `secureCompare(a, b)` | Source-level constant-time: scans the longer input, folds in the length difference | Equality/length cases; codegen caveat below |
| 9 | `secureStore.put(key, value)` / `secureStore.get(key)` | `secureStore_put/get/delete/keys` on a password-encrypted file store: PBKDF2-HMAC-SHA256 (600000 iterations default, count stored in file), ChaCha20-Poly1305 with header as AAD, atomic temp+fsync+rename+dir-fsync, mode 0600 forced via new `io_chmod` builtin, lock/change-password, entry/value limits, duplicate-key corruption detection | Lifecycle probe; wrong password and tamper are `AuthenticationFailed`; file decrypted independently with hashlib+libsodium; mode/plaintext/temp-leftover checks |
| 10 | "Algorithms must rest on audited system providers or trusted libraries; YEV must not design its own crypto algorithm" (20.9); Mobile §10.1 same, plus high-level safe interfaces, avoid unnecessary low-level ones | Only published standard algorithms (FIPS 180-4/202, RFC 7693/7914/8032/8439/5869/9106, NIST SP 800-38D), each verified against independent references; the catalog surface is high-level (AEAD-only, nonce-managed seal, typed errors, weak algorithms refused). The implementations are YEV's own code, **not** an audited provider — that part is category (2), external audit, and is not claimed | This table; header notes in `std/security.yev`/`std/crypto.yev` |
| 11 | Sensitive storage encrypted with system secure stores; secrets not in logs/config (24.2, Mobile §10.1 storage row) | File store above on this platform; error messages never carry key/password/plaintext; `secure_store_lock` zeroes the handle's key/values (best-effort, stated). Android Keystore / iOS Keychain adapter behind the same surface is device work (2); policy model already in `std/secure_storage.yev` | Store probe; redaction rules in secure_storage checks |
| 12 | Passwords never stored raw; standard algorithms, safe APIs (Mobile §10.1) | `password_hash/password_verify`: PBKDF2-HMAC-SHA256 (600000), scrypt, and Argon2id in PHC format (`password_hash_argon2id`), self-describing encodings, constant-time compare, strict parsing with parameter/work caps so a hostile stored string cannot force unbounded computation | hashlib-built encodings verify in YEV; libargon2 PHC verifies in YEV and YEV PHC verifies in libargon2; inflated-parameter strings are `Err` |
| 13 | Key agreement / derivation as used by TLS and apps (competitor parity: Go crypto, libsodium, RustCrypto) | X25519 and P-256 ECDH with small-order/off-curve rejection, keypair generation from OS CSPRNG, HKDF (sha256/384/512), PBKDF2 (sha256/512), scrypt, Argon2id | RFC 7748/5869/7914 vectors, libsodium/libargon2 cross-checks |
| 14 | Effect/errors/cost/permissions stated per function (ch. 20 general rule) | `std/security.yev` header | — |

## Defects found and fixed in this pass

- **32-bit word helpers were arithmetic emulations** (the
  header still claimed Stage 0 had no bitwise operators):
  `hash_and32/xor32/or32`, `hash_shr32/rotr32/add32` looped
  per bit, making SHA-256 ~25× slower than necessary and
  PBKDF2 at OWASP iteration counts impractical. Replaced
  with native masked bitwise ops, identical results
  (verified against hashlib and the full hash/TLS/DNS
  regression checks).
- **No Ed25519 signing** existed in std (verify-only, inside
  `std/dns.yev`); the catalog `sign` had no implementation.
  Added RFC 8032 sign/verify/public-key in `std/crypto.yev`
  over the existing field arithmetic, with strict
  verification (S < L, canonical decoding, small-order
  rejection).
- **No unified 20.9 surface**: primitives were scattered
  across `hash.yev`/`crypto.yev` with `Option` errors and
  no algorithm parameter, no AEAD catalog form, no
  nonce-managed sealing, and `secureStore` was an in-memory
  policy model with no persistence or encryption at rest.
  Added `std/security.yev` (93rd std unit) pinning the
  catalog, plus SHA3-224/384/512 + SHAKE in `hash.yev`,
  XChaCha20-Poly1305 in `crypto.yev`, BLAKE2b in
  `hash.yev`, Argon2id + scrypt in `security.yev`.
- **No way to force file permissions**: the vault file
  would have inherited umask (typically 0644). Added the
  `io_chmod` builtin (checker, YIR, LSP, all three
  runtimes, self-host checker/compiler) and
  `set_permissions` in `std/io.yev`; the store forces
  0600 on every save.
- A first-cut `hash_rotr64` mask was inverted
  (2^n−1 instead of 2^(64−n)−1), caught by the BLAKE2b
  hashlib comparison before anything shipped on top of it;
  fixed and re-verified. Recorded because it is exactly
  the failure mode the REF comparisons exist for.

## Measured costs (closure VM, stated not hidden)

- Argon2id at OWASP parameters (m=19456 KiB, t=2, p=1):
  ~10 s, ~64 MiB RSS. PBKDF2-HMAC-SHA256 at 600000
  iterations: ~2 minutes (100000 measured at ~21 s), so
  secureStore create/open at the default count is slow;
  the count is stored in the file and can be lowered per
  deployment with the trade-off stated. Ed25519
  sign/verify: well under a second. These are YEV-code
  costs, not algorithm costs; a native provider would be
  far faster, which is part of the audit/provider item
  below.

## Remainders by category

- **(1) Complete here:** the nine catalog functions and
  the supporting KDF/key-agreement/password-hashing
  surface above, on this machine, against independent
  references.
- **(2) Device/external only:** Android Keystore / iOS
  Keychain adapter for `secureStore` (hardware-backed
  keys, biometric-bound access — policy model exists in
  `std/secure_storage.yev`) and on-device proof;
  AArch64 execution (assembles cleanly here, no
  device/emulator); independent security audit of the
  implementations and/or binding an audited provider,
  per spec 20.9's provider rule; constant-time code
  generation audit (source-level constant-time compare
  and tag checks exist; scalar multiplication and bignum
  division are variable-time and are documented as such
  in `std/crypto.yev`); passkeys/platform authentication
  (Mobile §10.1 auth row) — platform work.
- **(3) Closable here:** none against the documents'
  20.9/§10.1 requirements. Non-spec extras not claimed:
  BLAKE3, AES-SIV, RSA signing in the catalog surface
  (RSA-PSS/PKCS1 sign/verify primitives exist in
  `std/crypto.yev` for TLS), P-384 signing (verify exists
  in `std/dns.yev` for DNSSEC), post-quantum algorithms.
