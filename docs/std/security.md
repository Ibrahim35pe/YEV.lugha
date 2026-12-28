# `std/security.yev`

YEV standard library: yev.security / yev.crypto (spec
chapter 20.9, written in YEV). Closure-security pass; the
requirement table and evidence are in
docs/closure-security.md.

The catalog surface, pinned the way yev.io pinned 20.6
(spec ch.20: signatures are preliminary; fallible
operations return Result<_, SecurityError>, never a Bool
or a fixed message; byte strings are the Bytes type from
std/io.yev):

hash(data, algorithm)            -> Result<Bytes, SecurityError>
hmac(data, key, algorithm)       -> Result<Bytes, SecurityError>
randomBytes(count)               -> Result<Bytes, SecurityError>
encrypt(data, key, nonce)        -> Result<Bytes, SecurityError>
decrypt(ciphertext, key, nonce)  -> Result<Bytes, SecurityError>
sign(data, privateKey)           -> Result<Bytes, SecurityError>
verify(data, signature, publicKey)
-> Result<Bool, SecurityError>
secureCompare(a, b)              -> Bool
secureStore_put(store, key, value)
-> Result<(), SecurityError>
secureStore_get(store, key)      -> Result<Option<Bytes>, SecurityError>

Pinned choices, each deliberate and safe-by-default (the
Mobile Extensions document, section 10.1: standard
algorithms, high-level safe interfaces, no home-grown
cryptography):
* encrypt/decrypt are AEAD only -- ChaCha20-Poly1305
(RFC 8439), key 32 bytes, nonce 12 bytes, output is
ciphertext || 16-byte tag. There is no unauthenticated
mode in this surface, and decrypt verifies the tag
before producing any plaintext; a tampered ciphertext,
tag, nonce, key or AAD is AuthenticationFailed, never
partially-decrypted output. encrypt_aead/decrypt_aead
add XChaCha20-Poly1305 (24-byte nonce) and
AES-128/192/256-GCM with explicit AAD. seal/open are
the nonce-managed form (random 24-byte nonce prepended)
for callers who should not handle nonces at all.
* sign/verify are Ed25519 (RFC 8032): privateKey is the
32-byte seed, publicKey 32 bytes, signature 64 bytes,
deterministic. verify returns Ok(false) for a
well-formed signature that does not match and Err for
malformed keys/signatures, so "forged" and "garbage"
are never confused. ECDSA P-256 (RFC 6979 deterministic
signing) is available as sign_ecdsa_p256 /
verify_ecdsa_p256 with raw r || s signatures.
* hash algorithms: sha224, sha256, sha384, sha512,
sha3-224, sha3-256, sha3-384, sha3-512, blake2b
(FIPS 180-4 / RFC 7693 /
FIPS 202). Weak digests (md5, sha1) are refused with
UnsupportedAlgorithm in this surface; the SHA-1
primitive remains in std/hash.yev for protocol interop
(DNSSEC/TLS legacy) only. shake128/shake256 are the
XOF forms with an explicit output length.
* hmac algorithms: the hash set above (RFC 2104 over
each digest's own block size).
* randomBytes is the OS CSPRNG (getrandom(2) via the
os_random builtin) with NO fallback: if the OS cannot
supply the bytes the result is RandomUnavailable, never
statistical-PRNG output. Count 0 is the empty Bytes;
negative or over 1 MiB is InvalidInput.
* secureCompare is constant-time in the source-level
sense: it scans the longer input and folds the length
difference in, so the position of the first difference
does not change the work. The compiler/runtime are not
audited for constant-time code generation (see
std/crypto.yev header); do not treat this as a formal
side-channel guarantee.
* secureStore is a password-encrypted file store for
this platform: PBKDF2-HMAC-SHA256 key derivation
(600000 iterations by default, the OWASP 2023 figure;
the count is stored in the file and can be raised),
ChaCha20-Poly1305 over the serialized entries with the
header as AAD, atomic replace (write temp, fsync,
rename, fsync directory) and mode 0600 forced on every
save regardless of umask. A wrong password and a
tampered file are indistinguishable by design and both
are AuthenticationFailed; a structurally invalid file
is StoreCorrupted. On Android/iOS the same put/get
surface is backed by Keystore/Keychain through the
platform adapter (policy model in
std/secure_storage.yev); that adapter is device work
and is not claimed here.
* Password hashing for login verification is
password_hash/password_verify (PBKDF2-HMAC-SHA256 or
scrypt, self-describing encoded form, constant-time
comparison, strict parsing -- a malformed or
parameter-inflated stored string is Err, never a
silent false and never an unbounded computation).

Effect / errors / cost / permissions (spec ch.20 general
rule): hash/hmac/encrypt/decrypt/sign/verify/secureCompare
and the KDFs are pure computation, linear in the input
(sign/verify and key agreement are fixed-cost curve
operations; PBKDF2/scrypt cost is their parameters, which
is the point). randomBytes and key generation read the OS
CSPRNG. secureStore reads/writes one file under the
process's own permissions. No function here logs, and
error messages never contain key, password or plaintext
material. Key material passed in is the caller's to
protect; secure_store_lock zeroes the store's derived key
and entry values in memory (best-effort: the runtime may
have copied them, so this is not a zeroization guarantee).

The algorithms are the published standard ones, each
verified against independent references in
scripts/check_closure_security.py (Python hashlib/hmac,
OpenSSL, libsodium). YEV designs no algorithm of its own,
per spec 20.9; the implementations are YEV's own code, not
an audited provider, and that limit is stated in
docs/closure-security.md rather than hidden.

## Status

**(2) complete except deferred device/platform proof** — component `security/crypto`; audit basis: closure16-d (2) list #23. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/security.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/security.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/security.yev (see docs/std/security.md).
// Build and run: yevc run examples/std/security.yev
// Expected stdout:
// digest_bytes=32
// algo=sha256
import "../../std/security.yev";

fn main() -> Int {
    let data = Bytes { data: [97, 98, 99] };
    match hash(&data, &"sha256") {
        Ok(digest) => println("digest_bytes=" + to_string(digest.data.len())),
        Err(e) => println("error=" + security_error_message(&e)),
    };
    println("algo=" + sec_algo_name(&"SHA256"));
    return 0;
}
```

Output:

```output
digest_bytes=32
algo=sha256
```

## Types

- `enum SecurityError`
- `struct KeyPair`
- `struct SecureStore`

## Functions

82 top-level functions. Methods on the types above are documented by their declarations in `std/security.yev` and by `yevc doc std/security.yev`.

```text
fn security_error_kind(error: &SecurityError) -> String
fn security_error_message(error: &SecurityError) -> String
fn sec_list(data: &Bytes) -> List<Int>
fn sec_bytes(list: &List<Int>) -> Bytes
fn sec_text(list: &List<Int>) -> String
fn sec_bytes_valid(list: &List<Int>) -> Bool
fn sec_algo_name(algorithm: &String) -> String
fn sec_hash_list(data: &List<Int>, algorithm: &String) -> Result<List<Int>, SecurityError>
fn hash(data: &Bytes, algorithm: &String) -> Result<Bytes, SecurityError>
fn sec_block_size(name: &String) -> Int
fn sec_hmac_list(data: &List<Int>, key: &List<Int>, algorithm: &String) -> Result<List<Int>, SecurityError>
fn hmac(data: &Bytes, key: &Bytes, algorithm: &String) -> Result<Bytes, SecurityError>
fn shake128(data: &Bytes, out_len: Int) -> Result<Bytes, SecurityError>
fn shake256(data: &Bytes, out_len: Int) -> Result<Bytes, SecurityError>
fn randomBytes(count: Int) -> Result<Bytes, SecurityError>
fn secureCompare(a: &Bytes, b: &Bytes) -> Bool
fn sec_aead_key_nonce(algorithm: &String, key_len: Int, nonce_len: Int) -> Result<(), SecurityError>
fn encrypt_aead(algorithm: &String, data: &Bytes, key: &Bytes, nonce: &Bytes, aad: &Bytes) -> Result<Bytes, SecurityError>
fn decrypt_aead(algorithm: &String, ciphertext: &Bytes, key: &Bytes, nonce: &Bytes, aad: &Bytes) -> Result<Bytes, SecurityError>
fn encrypt(data: &Bytes, key: &Bytes, nonce: &Bytes) -> Result<Bytes, SecurityError>
fn decrypt(ciphertext: &Bytes, key: &Bytes, nonce: &Bytes) -> Result<Bytes, SecurityError>
fn seal(data: &Bytes, key: &Bytes, aad: &Bytes) -> Result<Bytes, SecurityError>
fn open_sealed(sealed: &Bytes, key: &Bytes, aad: &Bytes) -> Result<Bytes, SecurityError>
fn ed25519_generate_keypair() -> Result<KeyPair, SecurityError>
fn ed25519_public_from_seed(seed: &Bytes) -> Result<Bytes, SecurityError>
fn sign(data: &Bytes, private_key: &Bytes) -> Result<Bytes, SecurityError>
fn verify(data: &Bytes, signature: &Bytes, public_key: &Bytes) -> Result<Bool, SecurityError>
fn sign_ecdsa_p256(data: &Bytes, private_key: &Bytes) -> Result<Bytes, SecurityError>
fn verify_ecdsa_p256(data: &Bytes, signature: &Bytes, public_key: &Bytes) -> Result<Bool, SecurityError>
fn p256_generate_keypair() -> Result<KeyPair, SecurityError>
fn x25519_generate_keypair() -> Result<KeyPair, SecurityError>
fn x25519_agree(private_key: &Bytes, peer_public: &Bytes) -> Result<Bytes, SecurityError>
fn p256_agree(private_key: &Bytes, peer_public: &Bytes) -> Result<Bytes, SecurityError>
fn hkdf(ikm: &Bytes, salt: &Bytes, info: &Bytes, length: Int, algorithm: &String) -> Result<Bytes, SecurityError>
fn pbkdf2(password: &Bytes, salt: &Bytes, iterations: Int, length: Int, algorithm: &String) -> Result<Bytes, SecurityError>
fn sec_salsa_qr(x: &mut List<Int>, a: Int, b: Int, c: Int, d: Int) -> Unit
fn sec_salsa208(block: &List<Int>) -> List<Int>
fn sec_scrypt_block_mix(block: &List<Int>, r: Int) -> List<Int>
fn scrypt(password: &Bytes, salt: &Bytes, n: Int, r: Int, p: Int, length: Int) -> Result<Bytes, SecurityError>
fn sec_b64(bytes: &List<Int>) -> String
fn password_hash(password: &Bytes) -> Result<String, SecurityError>
fn password_hash_pbkdf2(password: &Bytes, iterations: Int) -> Result<String, SecurityError>
fn password_hash_scrypt(password: &Bytes, n: Int, r: Int, p: Int) -> Result<String, SecurityError>
fn sec_split(text: &String, separator: Int) -> List<String>
fn sec_parse_uint(text: &String) -> Option<Int>
fn password_verify(password: &Bytes, encoded: &String) -> Result<Bool, SecurityError>
fn sec_store_magic() -> List<Int>
fn sec_u32be(value: Int) -> List<Int>
fn sec_read_u32be(bytes: &List<Int>, at: Int) -> Int
fn sec_io_error(error: &IoError) -> SecurityError
fn sec_store_serialize(store: &SecureStore) -> List<Int>
fn sec_store_parent(path: &String) -> String
fn sec_store_save(store: &SecureStore) -> Result<(), SecurityError>
fn sec_store_derive(password: &Bytes, salt: &List<Int>, iterations: Int) -> Result<List<Int>, SecurityError>
fn secure_store_create_with_iterations(path: &String, password: &Bytes, iterations: Int) -> Result<SecureStore, SecurityError>
fn secure_store_create(path: &String, password: &Bytes) -> Result<SecureStore, SecurityError>
fn secure_store_open(path: &String, password: &Bytes) -> Result<SecureStore, SecurityError>
fn sec_clone_keys(store: &SecureStore) -> List<String>
fn sec_clone_values(store: &SecureStore) -> List<Bytes>
fn sec_store_index(store: &SecureStore, key: &String) -> Int
fn secureStore_put(store: &mut SecureStore, key: &String, value: &Bytes) -> Result<(), SecurityError>
fn secureStore_get(store: &SecureStore, key: &String) -> Result<Option<Bytes>, SecurityError>
fn secureStore_delete(store: &mut SecureStore, key: &String) -> Result<Bool, SecurityError>
fn secureStore_keys(store: &SecureStore) -> Result<List<String>, SecurityError>
fn secure_store_change_password(store: &mut SecureStore, new_password: &Bytes, iterations: Int) -> Result<(), SecurityError>
fn secure_store_lock(store: &mut SecureStore) -> Unit
fn sec_le32(value: Int) -> List<Int>
fn sec_blake2b(data: &List<Int>, out_len: Int) -> List<Int>
fn sec_argon2_hprime(data: &List<Int>, out_len: Int) -> List<Int>
fn sec_argon2_f(a: Int, b: Int) -> Int
fn sec_argon2_g(v: &mut List<Int>, a: Int, b: Int, c: Int, d: Int) -> Unit
fn sec_argon2_round(v: &mut List<Int>) -> Unit
fn sec_argon2_compress(memory: &List<Int>, x_at: Int, y_at: Int, xor_at: Int) -> List<Int>
fn sec_bytes_to_words(bytes: &List<Int>) -> List<Int>
fn sec_words_to_bytes(words: &List<Int>) -> List<Int>
fn argon2id(password: &Bytes, salt: &Bytes, memory_kib: Int, passes: Int, lanes: Int, length: Int) -> Result<Bytes, SecurityError>
fn sec_argon2_compress_words(x: &List<Int>, y: &List<Int>) -> List<Int>
fn sec_b64_nopad(bytes: &List<Int>) -> String
fn sec_b64_nopad_decode(text: &String) -> Option<List<Int>>
fn password_hash_argon2id(password: &Bytes, memory_kib: Int, passes: Int, lanes: Int) -> Result<String, SecurityError>
fn sec_parse_phc_params(text: &String) -> Option<List<Int>>
fn sec_password_verify_argon2id(password: &Bytes, encoded: &String) -> Result<Bool, SecurityError>
```
