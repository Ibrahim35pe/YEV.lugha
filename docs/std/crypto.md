# `std/crypto.yev`

YEV standard library: cryptographic primitives (written in YEV).

What is here, each verified against its published test vectors
in tests/tls/ (see scripts/check_tls.py):
* X25519 key agreement (RFC 7748), including the all-zero
shared-secret rejection RFC 8446 section 7.4.2 requires.
* ChaCha20 stream cipher (RFC 8439 section 2.4) and
Poly1305 one-time authenticator (RFC 8439 section 2.5),
combined as the ChaCha20-Poly1305 AEAD (RFC 8439 2.8).
* HKDF extract/expand over HMAC-SHA256 (RFC 5869); the
one-shot form already lives in std/hash.yev as
hash_hkdf_sha256.
* AES-128/192/256 (FIPS 197, encryption direction) and
AES-GCM (NIST SP 800-38D, 96-bit nonces), including the
pinned AES-128-GCM / AES-256-GCM forms TLS 1.3 uses.
* A 16-bit-limb bignum (Knuth Algorithm D division) plus
RSA verification (RSASSA-PKCS1-v1_5 and RSASSA-PSS with
MGF1-SHA256, RFC 8017) and ECDSA verification over NIST
P-256 (FIPS 186-4), plus the matching signing paths
(RSA-PSS with caller-supplied salt, ECDSA with RFC 6979
deterministic nonces) for the TLS server.
* crypto_os_random: bytes from the operating system CSPRNG
via the os_random builtin (getrandom(2)). It returns None
when the OS cannot supply the bytes; there is deliberately
no fallback to the statistical PRNG in std/random.yev,
which must never be used for key material.

Byte strings are List<Int> with every element in 0..255; the
functions below return Option::None on malformed input (wrong
key/nonce lengths, out-of-range bytes, bad tags) instead of
guessing. Int is a signed 64-bit integer whose arithmetic
aborts on overflow, so every intermediate below is kept well
inside 2^63 by construction (the bounds are noted per part).

Side channels: secret bignum/scalar operations (RSA private
exponentiation incl. CRT, ECDSA/ECDH on P-256/384/521,
Ed25519/Ed448 signing, X25519/X448 ladders) run on the
constant-time paths at the end of this file (closure 25-b):
fixed limb counts, mask selection, Montgomery multiplication,
complete addition formulas. The variable-time bignum remains
for public inputs (verification). But the Stage-0 compiler
and runtime have not been audited for constant-time code
generation, so treat this as a correct, interoperable
implementation with source-level constant-time secret
arithmetic, not a hardened one.

## Status

**(2) complete except deferred device/platform proof** — component `security/crypto`; audit basis: closure16-d (2) list #23. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/crypto.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/crypto.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/crypto.yev (see docs/std/crypto.md).
// Build and run: yevc run examples/std/crypto.yev
// Expected stdout:
// hex=594556
// roundtrip=YEV
// valid=true
// equal=true
import "../../std/crypto.yev";

fn main() -> Int {
    let bytes = crypto_bytes_of(&"YEV");
    println("hex=" + crypto_hex(&bytes));
    println("roundtrip=" + crypto_string_of(&bytes));
    println("valid=" + to_string(crypto_bytes_valid(&bytes)));
    println("equal=" + to_string(crypto_ct_equal(&bytes, &bytes)));
    return 0;
}
```

Output:

```output
hex=594556
roundtrip=YEV
valid=true
equal=true
```

## Types

- `struct CryptoDivMod`
- `struct P256Point`
- `struct EcdsaSignature`
- `struct EdPoint`
- `struct Ed448Point`
- `struct Ed448Decoded`
- `struct CryptoCtMont`
- `struct CryptoEcCt`

## Functions

236 top-level functions. Methods on the types above are documented by their declarations in `std/crypto.yev` and by `yevc doc std/crypto.yev`.

```text
fn crypto_bytes_of(s: &String) -> List<Int>
fn crypto_string_of(bytes: &List<Int>) -> String
fn crypto_bytes_valid(bytes: &List<Int>) -> Bool
fn crypto_hex(bytes: &List<Int>) -> String
fn crypto_unhex(text: &String) -> Option<List<Int>>
fn crypto_const_hex(text: &String) -> List<Int>
fn crypto_concat(a: &List<Int>, b: &List<Int>) -> List<Int>
fn crypto_slice(bytes: &List<Int>, start: Int, length: Int) -> List<Int>
fn crypto_zeros(n: Int) -> List<Int>
fn crypto_ct_equal(a: &List<Int>, b: &List<Int>) -> Bool
fn crypto_is_all_zero(bytes: &List<Int>) -> Bool
fn crypto_os_random(n: Int) -> Option<List<Int>>
fn crypto_hkdf_extract(salt: &List<Int>, ikm: &List<Int>) -> List<Int>
fn crypto_hkdf_expand(prk: &List<Int>, info: &List<Int>, length: Int) -> Option<List<Int>>
fn crypto_load32le(bytes: &List<Int>, at: Int) -> Int
fn crypto_store32le(out: &mut List<Int>, at: Int, word: Int) -> Unit
fn crypto_rotl32(word: Int, bits: Int) -> Int
fn crypto_quarter_round(state: &mut List<Int>, a: Int, b: Int, c: Int, d: Int) -> Unit
fn chacha20_block(key: &List<Int>, nonce: &List<Int>, counter: Int) -> Option<List<Int>>
fn chacha20_xor(key: &List<Int>, nonce: &List<Int>, counter: Int, data: &List<Int>) -> Option<List<Int>>
fn crypto_poly1305_clamp_r(key: &List<Int>) -> List<Int>
fn poly1305_mac(message: &List<Int>, key: &List<Int>) -> Option<List<Int>>
fn crypto_aead_mac_data(aad: &List<Int>, ciphertext: &List<Int>) -> List<Int>
fn chacha20_poly1305_encrypt(key: &List<Int>, nonce: &List<Int>, plaintext: &List<Int>, aad: &List<Int>) -> Option<List<Int>>
fn chacha20_poly1305_decrypt(key: &List<Int>, nonce: &List<Int>, ciphertext_and_tag: &List<Int>, aad: &List<Int>) -> Option<List<Int>>
fn crypto_fe_p() -> List<Int>
fn crypto_fe_zero() -> List<Int>
fn crypto_fe_one() -> List<Int>
fn crypto_fe_freeze(limbs: &List<Int>) -> List<Int>
fn crypto_fe_add(a: &List<Int>, b: &List<Int>) -> List<Int>
fn crypto_fe_sub(a: &List<Int>, b: &List<Int>) -> List<Int>
fn crypto_fe_mul(a: &List<Int>, b: &List<Int>) -> List<Int>
fn crypto_fe_mul_small(a: &List<Int>, m: Int) -> List<Int>
fn crypto_fe_cswap(a: &mut List<Int>, b: &mut List<Int>, swap: Int) -> Unit
fn crypto_fe_from_bytes(bytes: &List<Int>) -> List<Int>
fn crypto_fe_to_bytes(x: &List<Int>) -> List<Int>
fn crypto_fe_invert(x: &List<Int>) -> List<Int>
fn x25519_raw(scalar: &List<Int>, u: &List<Int>) -> Option<List<Int>>
fn x25519_public_key(private_key: &List<Int>) -> Option<List<Int>>
fn x25519_shared(private_key: &List<Int>, peer_public: &List<Int>) -> Option<List<Int>>
fn crypto_bn_trim(x: &List<Int>) -> List<Int>
fn crypto_bn_zero() -> List<Int>
fn crypto_bn_one() -> List<Int>
fn crypto_bn_is_zero(x: &List<Int>) -> Bool
fn crypto_bn_from_bytes_be(bytes: &List<Int>) -> List<Int>
fn crypto_bn_to_bytes_be(x: &List<Int>, length: Int) -> Option<List<Int>>
fn crypto_bn_cmp(a: &List<Int>, b: &List<Int>) -> Int
fn crypto_bn_add(a: &List<Int>, b: &List<Int>) -> List<Int>
fn crypto_bn_sub(a: &List<Int>, b: &List<Int>) -> List<Int>
fn crypto_bn_mul(a: &List<Int>, b: &List<Int>) -> List<Int>
fn crypto_bn_shl_bits(x: &List<Int>, bits: Int) -> List<Int>
fn crypto_bn_shr_bits(x: &List<Int>, bits: Int) -> List<Int>
fn crypto_bn_divmod(a: &List<Int>, b: &List<Int>) -> Option<CryptoDivMod>
fn crypto_bn_mod(a: &List<Int>, modulus: &List<Int>) -> List<Int>
fn crypto_bn_modmul(a: &List<Int>, b: &List<Int>, modulus: &List<Int>) -> List<Int>
fn crypto_bn_modadd(a: &List<Int>, b: &List<Int>, modulus: &List<Int>) -> List<Int>
fn crypto_bn_modsub(a: &List<Int>, b: &List<Int>, modulus: &List<Int>) -> List<Int>
fn crypto_bn_bit_len(x: &List<Int>) -> Int
fn crypto_bn_bit(x: &List<Int>, bit: Int) -> Int
fn crypto_bn_modexp(base: &List<Int>, exponent: &List<Int>, modulus: &List<Int>) -> List<Int>
fn crypto_bn_modinv_prime(a: &List<Int>, prime: &List<Int>) -> List<Int>
fn crypto_sha256_bytes(data: &List<Int>) -> List<Int>
fn crypto_mgf1_sha256(seed: &List<Int>, length: Int) -> List<Int>
fn rsa_pss_sha256_verify(modulus: &List<Int>, exponent: &List<Int>, message: &List<Int>, signature: &List<Int>, required_salt_len: Int) -> Bool
fn rsa_pkcs1_sha256_verify(modulus: &List<Int>, exponent: &List<Int>, message: &List<Int>, signature: &List<Int>) -> Bool
fn crypto_p256_p() -> List<Int>
fn crypto_p256_n() -> List<Int>
fn crypto_p256_b() -> List<Int>
fn crypto_p256_generator() -> P256Point
fn crypto_p256_infinity() -> P256Point
fn crypto_p256_is_infinity(point: &P256Point) -> Bool
fn p256_point_on_curve(x: &List<Int>, y: &List<Int>) -> Bool
fn crypto_p256_double(point: &P256Point) -> P256Point
fn crypto_p256_add(a: &P256Point, b: &P256Point) -> P256Point
fn crypto_p256_scalar_mul(scalar: &List<Int>, point: &P256Point) -> P256Point
fn ecdsa_p256_sha256_verify(qx: &List<Int>, qy: &List<Int>, message: &List<Int>, r: &List<Int>, s: &List<Int>) -> Bool
fn crypto_gf_xtime(a: Int) -> Int
fn crypto_gf_mul(a: Int, b: Int) -> Int
fn crypto_aes_sbox() -> List<Int>
fn crypto_aes_sbox_byte(value: Int) -> Int
fn crypto_aes_inv_sbox_byte(value: Int) -> Int
fn crypto_aes_expand_key(key: &List<Int>, sbox: &List<Int>) -> List<Int>
fn crypto_aes_add_round_key(state: &mut List<Int>, expanded: &List<Int>, round: Int) -> Unit
fn crypto_aes_encrypt_expanded(expanded: &List<Int>, rounds: Int, sbox: &List<Int>, block: &List<Int>) -> List<Int>
fn aes_encrypt_block(key: &List<Int>, block: &List<Int>) -> Option<List<Int>>
fn crypto_ghash_mul(x: &List<Int>, h: &List<Int>) -> List<Int>
fn crypto_ghash(h: &List<Int>, aad: &List<Int>, ciphertext: &List<Int>) -> List<Int>
fn crypto_gcm_ctr(expanded: &List<Int>, rounds: Int, sbox: &List<Int>, j0: &List<Int>, data: &List<Int>) -> Option<List<Int>>
fn crypto_gcm_tag(expanded: &List<Int>, rounds: Int, sbox: &List<Int>, nonce: &List<Int>, aad: &List<Int>, ciphertext: &List<Int>) -> List<Int>
fn crypto_gcm_setup(key: &List<Int>, sbox: &List<Int>) -> List<Int>
fn aes_gcm_encrypt(key: &List<Int>, nonce: &List<Int>, plaintext: &List<Int>, aad: &List<Int>) -> Option<List<Int>>
fn aes_gcm_decrypt(key: &List<Int>, nonce: &List<Int>, ciphertext_and_tag: &List<Int>, aad: &List<Int>) -> Option<List<Int>>
fn aes128_gcm_encrypt(key: &List<Int>, nonce: &List<Int>, plaintext: &List<Int>, aad: &List<Int>) -> Option<List<Int>>
fn aes128_gcm_decrypt(key: &List<Int>, nonce: &List<Int>, ciphertext_and_tag: &List<Int>, aad: &List<Int>) -> Option<List<Int>>
fn aes256_gcm_encrypt(key: &List<Int>, nonce: &List<Int>, plaintext: &List<Int>, aad: &List<Int>) -> Option<List<Int>>
fn aes256_gcm_decrypt(key: &List<Int>, nonce: &List<Int>, ciphertext_and_tag: &List<Int>, aad: &List<Int>) -> Option<List<Int>>
fn crypto_rsa_pss_encode(modulus: &List<Int>, message: &List<Int>, salt: &List<Int>) -> Option<List<Int>>
fn rsa_pss_sha256_sign(modulus: &List<Int>, private_exponent: &List<Int>, message: &List<Int>, salt: &List<Int>) -> Option<List<Int>>
fn rsa_pss_sha256_sign_crt(modulus: &List<Int>, public_exponent: &List<Int>, p: &List<Int>, q: &List<Int>, dp: &List<Int>, dq: &List<Int>, qinv: &List<Int>, message: &List<Int>, salt: &List<Int>) -> Option<List<Int>>
fn crypto_rfc6979_k(private_key: &List<Int>, digest: &List<Int>, attempt: Int) -> List<Int>
fn ecdsa_p256_sha256_sign(private_key: &List<Int>, message: &List<Int>) -> Option<EcdsaSignature>
fn crypto_sha384_bytes(data: &List<Int>) -> List<Int>
fn crypto_hkdf_extract384(salt: &List<Int>, ikm: &List<Int>) -> List<Int>
fn crypto_hkdf_expand384(prk: &List<Int>, info: &List<Int>, length: Int) -> Option<List<Int>>
fn crypto_rsa_pkcs1_sha256_encode(modulus: &List<Int>, message: &List<Int>) -> Option<List<Int>>
fn rsa_pkcs1_sha256_sign_crt(modulus: &List<Int>, public_exponent: &List<Int>, p: &List<Int>, q: &List<Int>, dp: &List<Int>, dq: &List<Int>, qinv: &List<Int>, message: &List<Int>) -> Option<List<Int>>
fn crypto_p256_affine(point: &P256Point) -> P256Point
fn p256_private_from_bytes(bytes: &List<Int>) -> Option<List<Int>>
fn p256_public_key(private_key: &List<Int>) -> Option<List<Int>>
fn p256_shared(private_key: &List<Int>, peer_public: &List<Int>) -> Option<List<Int>>
fn crypto_ed_d() -> List<Int>
fn crypto_ed_sqrt_m1() -> List<Int>
fn crypto_fe_pow_p58(x: &List<Int>) -> List<Int>
fn crypto_ed_identity() -> EdPoint
fn crypto_ed_add(p: &EdPoint, q: &EdPoint) -> EdPoint
fn crypto_ed_scalar_mul(scalar: &List<Int>, point: &EdPoint) -> EdPoint
fn crypto_ed_encode(point: &EdPoint) -> List<Int>
fn crypto_ed_decode(bytes: &List<Int>) -> Option<EdPoint>
fn crypto_ed_base() -> EdPoint
fn crypto_ed_is_small_order(point: &EdPoint) -> Bool
fn crypto_ed_order() -> List<Int>
fn crypto_ed_scalar_reduce(bytes64: &List<Int>) -> List<Int>
fn crypto_ed_hash512(parts: &List<Int>) -> List<Int>
fn ed25519_public_key(seed: &List<Int>) -> Option<List<Int>>
fn ed25519_sign(seed: &List<Int>, message: &List<Int>) -> Option<List<Int>>
fn ed25519_verify(public_key: &List<Int>, message: &List<Int>, signature: &List<Int>) -> Bool
fn crypto_hchacha20(key: &List<Int>, nonce16: &List<Int>) -> Option<List<Int>>
fn xchacha20_poly1305_encrypt(key: &List<Int>, nonce: &List<Int>, plaintext: &List<Int>, aad: &List<Int>) -> Option<List<Int>>
fn xchacha20_poly1305_decrypt(key: &List<Int>, nonce: &List<Int>, ciphertext_and_tag: &List<Int>, aad: &List<Int>) -> Option<List<Int>>
fn crypto_sha512_bytes(data: &List<Int>) -> List<Int>
fn crypto_hash_bytes(hash_id: Int, data: &List<Int>) -> List<Int>
fn crypto_hash_len(hash_id: Int) -> Int
fn crypto_mgf1_hash(hash_id: Int, seed: &List<Int>, length: Int) -> List<Int>
fn rsa_pkcs1_verify_hash(modulus: &List<Int>, exponent: &List<Int>, message: &List<Int>, signature: &List<Int>, hash_id: Int) -> Bool
fn rsa_pss_verify_hash(modulus: &List<Int>, exponent: &List<Int>, message: &List<Int>, signature: &List<Int>, required_salt_len: Int, hash_id: Int) -> Bool
fn crypto_rsa_crt_private(modulus: &List<Int>, public_exponent: &List<Int>, p: &List<Int>, q: &List<Int>, dp: &List<Int>, dq: &List<Int>, qinv: &List<Int>, em: &List<Int>) -> Option<List<Int>>
fn rsa_pkcs1_sign_crt_hash(modulus: &List<Int>, public_exponent: &List<Int>, p: &List<Int>, q: &List<Int>, dp: &List<Int>, dq: &List<Int>, qinv: &List<Int>, message: &List<Int>, hash_id: Int) -> Option<List<Int>>
fn rsa_pss_sign_crt_hash(modulus: &List<Int>, public_exponent: &List<Int>, p: &List<Int>, q: &List<Int>, dp: &List<Int>, dq: &List<Int>, qinv: &List<Int>, message: &List<Int>, salt: &List<Int>, hash_id: Int) -> Option<List<Int>>
fn ecdsa_p256_verify_hash(qx: &List<Int>, qy: &List<Int>, message: &List<Int>, r: &List<Int>, s: &List<Int>, hash_id: Int) -> Bool
fn ecdsa_p256_sign_hash(private_key: &List<Int>, message: &List<Int>, hash_id: Int) -> Option<EcdsaSignature>
fn crypto_p384_p() -> List<Int>
fn crypto_p384_n() -> List<Int>
fn crypto_p384_b() -> List<Int>
fn crypto_p384_generator() -> P256Point
fn p384_point_on_curve(x: &List<Int>, y: &List<Int>) -> Bool
fn crypto_ec_double(point: &P256Point, p: &List<Int>) -> P256Point
fn crypto_ec_add(a: &P256Point, b: &P256Point, p: &List<Int>) -> P256Point
fn crypto_ec_scalar_mul(scalar: &List<Int>, point: &P256Point, p: &List<Int>) -> P256Point
fn crypto_ec_affine(point: &P256Point, p: &List<Int>) -> P256Point
fn p384_private_from_bytes(bytes: &List<Int>) -> Option<List<Int>>
fn p384_public_key(private_key: &List<Int>) -> Option<List<Int>>
fn p384_shared(private_key: &List<Int>, peer_public: &List<Int>) -> Option<List<Int>>
fn ecdsa_p384_verify_hash(qx: &List<Int>, qy: &List<Int>, message: &List<Int>, r: &List<Int>, s: &List<Int>, hash_id: Int) -> Bool
fn crypto_rfc6979_k384(private_key: &List<Int>, digest: &List<Int>, attempt: Int) -> List<Int>
fn ecdsa_p384_sign_hash(private_key: &List<Int>, message: &List<Int>, hash_id: Int) -> Option<EcdsaSignature>
fn crypto_x448_p() -> List<Int>
fn crypto_bn_from_bytes_le(bytes: &List<Int>) -> List<Int>
fn crypto_bn_to_bytes_le(x: &List<Int>, length: Int) -> Option<List<Int>>
fn x448_raw(scalar: &List<Int>, u_bytes: &List<Int>) -> Option<List<Int>>
fn x448_public_key(private_key: &List<Int>) -> Option<List<Int>>
fn x448_shared(private_key: &List<Int>, peer_public: &List<Int>) -> Option<List<Int>>
fn crypto_aes_inv_sbox(sbox: &List<Int>) -> List<Int>
fn aes_decrypt_block(key: &List<Int>, block: &List<Int>) -> Option<List<Int>>
fn aes_cbc_decrypt(key: &List<Int>, iv: &List<Int>, ciphertext: &List<Int>) -> Option<List<Int>>
fn aes_cbc_decrypt_pkcs7(key: &List<Int>, iv: &List<Int>, ciphertext: &List<Int>) -> Option<List<Int>>
fn crypto_hmac_hash(hash_id: Int, key: &List<Int>, message: &List<Int>) -> List<Int>
fn crypto_pbkdf2(hash_id: Int, password: &List<Int>, salt: &List<Int>, iterations: Int, dklen: Int) -> Option<List<Int>>
fn crypto_p521_p() -> List<Int>
fn crypto_p521_n() -> List<Int>
fn crypto_p521_b() -> List<Int>
fn crypto_p521_generator() -> P256Point
fn p521_point_on_curve(x: &List<Int>, y: &List<Int>) -> Bool
fn p521_private_from_bytes(bytes: &List<Int>) -> Option<List<Int>>
fn p521_public_key(private_key: &List<Int>) -> Option<List<Int>>
fn p521_shared(private_key: &List<Int>, peer_public: &List<Int>) -> Option<List<Int>>
fn ecdsa_p521_verify_hash(qx: &List<Int>, qy: &List<Int>, message: &List<Int>, r: &List<Int>, s: &List<Int>, hash_id: Int) -> Bool
fn crypto_rfc6979_k521(private_key: &List<Int>, digest: &List<Int>, attempt: Int) -> List<Int>
fn ecdsa_p521_sign_hash(private_key: &List<Int>, message: &List<Int>, hash_id: Int) -> Option<EcdsaSignature>
fn crypto_ed448_p() -> List<Int>
fn crypto_ed448_order() -> List<Int>
fn crypto_ed448_d() -> List<Int>
fn crypto_ed448_fe_mul(a: &List<Int>, b: &List<Int>) -> List<Int>
fn crypto_ed448_fe_pow(base: &List<Int>, exponent: &List<Int>) -> List<Int>
fn crypto_ed448_identity() -> Ed448Point
fn crypto_ed448_clone(point: &Ed448Point) -> Ed448Point
fn crypto_ed448_add(a: &Ed448Point, b: &Ed448Point) -> Ed448Point
fn crypto_ed448_scalar_mul(scalar: &List<Int>, point: &Ed448Point) -> Ed448Point
fn crypto_ed448_decode(encoded: &List<Int>) -> Ed448Decoded
fn crypto_ed448_encode(point: &Ed448Point) -> Option<List<Int>>
fn crypto_ed448_base() -> Ed448Decoded
fn crypto_ed448_is_identity(point: &Ed448Point) -> Bool
fn crypto_ed448_small_order(point: &Ed448Point) -> Bool
fn crypto_ed448_hash114(data: &List<Int>) -> Option<List<Int>>
fn crypto_ed448_expand(seed: &List<Int>) -> Option<List<Int>>
fn crypto_ed448_scalar_of(expanded: &List<Int>) -> List<Int>
fn ed448_public_key(seed: &List<Int>) -> Option<List<Int>>
fn ed448_sign(seed: &List<Int>, message: &List<Int>) -> Option<List<Int>>
fn ed448_verify(public_key: &List<Int>, message: &List<Int>, signature: &List<Int>) -> Bool
fn crypto_ct_pad(x: &List<Int>, n: Int) -> List<Int>
fn crypto_ct_select(bit: Int, a: &List<Int>, b: &List<Int>) -> List<Int>
fn crypto_ct_is_zero_bit(x: &List<Int>) -> Int
fn crypto_ct_ge_bit(a: &List<Int>, b: &List<Int>) -> Int
fn crypto_ct_eq_bit(a: &List<Int>, b: &List<Int>) -> Int
fn crypto_ct_in_range(x: &List<Int>, bound: &List<Int>) -> Bool
fn crypto_ct_limbs_from_bytes_be(bytes: &List<Int>, limbs: Int) -> List<Int>
fn crypto_ct_limbs_from_bytes_le(bytes: &List<Int>, limbs: Int) -> List<Int>
fn crypto_ct_to_bytes_be(x: &List<Int>, length: Int) -> List<Int>
fn crypto_ct_to_bytes_le(x: &List<Int>, length: Int) -> List<Int>
fn crypto_ct_mul_fixed(a: &List<Int>, b: &List<Int>, out_limbs: Int) -> List<Int>
fn crypto_ct_add_fixed(a: &List<Int>, b: &List<Int>, out_limbs: Int) -> List<Int>
fn crypto_ct_mont_new(modulus: &List<Int>) -> Option<CryptoCtMont>
fn crypto_ct_mont_mul(ctx: &CryptoCtMont, a: &List<Int>, b: &List<Int>) -> List<Int>
fn crypto_ct_add_mod(ctx: &CryptoCtMont, a: &List<Int>, b: &List<Int>) -> List<Int>
fn crypto_ct_sub_mod(ctx: &CryptoCtMont, a: &List<Int>, b: &List<Int>) -> List<Int>
fn crypto_ct_reduce(ctx: &CryptoCtMont, x: &List<Int>, input_bits: Int) -> List<Int>
fn crypto_bn_reduce_ct(x: &List<Int>, modulus: &List<Int>, input_bits: Int) -> Option<List<Int>>
fn crypto_bn_modmul_ct(a: &List<Int>, b: &List<Int>, modulus: &List<Int>) -> Option<List<Int>>
fn crypto_bn_modadd_ct(a: &List<Int>, b: &List<Int>, modulus: &List<Int>) -> Option<List<Int>>
fn crypto_bn_modsub_ct(a: &List<Int>, b: &List<Int>, modulus: &List<Int>) -> Option<List<Int>>
fn crypto_bn_modexp_ct(base: &List<Int>, base_bits: Int, exponent: &List<Int>, modulus: &List<Int>, exponent_bits: Int) -> Option<List<Int>>
fn crypto_bn_modinv_prime_ct(a: &List<Int>, prime: &List<Int>, bits: Int) -> Option<List<Int>>
fn crypto_ct_unwrap(value: Option<List<Int>>, limbs: Int) -> List<Int>
fn crypto_ec_ct_new(p: &List<Int>, b: &List<Int>, bits: Int) -> Option<CryptoEcCt>
fn crypto_ec_ct_neg_triple(ec: &CryptoEcCt, x: &List<Int>) -> List<Int>
fn crypto_ec_ct_add(ec: &CryptoEcCt, p1: &P256Point, p2: &P256Point) -> P256Point
fn crypto_ec_scalar_mul_ct(scalar: &List<Int>, point: &P256Point, p: &List<Int>, b: &List<Int>, bits: Int) -> Option<P256Point>
fn crypto_ec_affine_ct(point: &P256Point, p: &List<Int>, bits: Int) -> Option<P256Point>
fn crypto_ec_scalar_mul_affine_ct(scalar: &List<Int>, point: &P256Point, p: &List<Int>, b: &List<Int>, bits: Int) -> P256Point
fn crypto_ed_scalar_mul_ct(scalar: &List<Int>, point: &EdPoint) -> EdPoint
fn crypto_ed_scalar_reduce_ct(bytes64: &List<Int>) -> List<Int>
fn crypto_ed448_add_ct(ctx: &CryptoCtMont, d_mont: &List<Int>, a: &Ed448Point, b: &Ed448Point) -> Ed448Point
fn crypto_ed448_scalar_mul_ct(scalar: &List<Int>, point: &Ed448Point) -> Ed448Point
fn crypto_ed448_encode_ct(point: &Ed448Point) -> Option<List<Int>>
fn crypto_ed448_scalar_reduce_ct(bytes114: &List<Int>) -> List<Int>
fn crypto_ct_shr_bits_fixed(x: &List<Int>, bits: Int) -> List<Int>
fn crypto_ecdsa_sign_attempt_ct(private_key: &List<Int>, k: &List<Int>, e: &List<Int>, generator: &P256Point, p: &List<Int>, b: &List<Int>, n: &List<Int>, bits: Int) -> Option<EcdsaSignature>
```
