# `std/hash.yev`

YEV standard library: hashing (written in YEV).
32-bit words are carried in Int masked to 0..2^32-1; the
AND/OR/XOR helpers mask to 32 bits (closure-security pass:
native bitwise ops replaced the original 32-step arithmetic
emulation, same results, ~an order of magnitude faster --
PBKDF2/HMAC at production iteration counts depend on it).

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, the example below imports:

```text
import "../../std/hash.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/hash.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/hash.yev (see docs/std/hash.md).
// Build and run: yevc run examples/std/hash.yev
// Expected stdout:
// sha256_abc=ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad
// sha256_empty_len=64
import "../../std/hash.yev";

fn main() -> Int {
    println("sha256_abc=" + sha256_hex(&"abc"));
    println("sha256_empty_len=" + to_string(sha256_hex(&"").len()));
    return 0;
}
```

Output:

```output
sha256_abc=ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad
sha256_empty_len=64
```

## Types

- `struct Sha256`

## Functions

101 top-level functions. Methods on the types above are documented by their declarations in `std/hash.yev` and by `yevc doc std/hash.yev`.

```text
fn hash_pow2(n: Int) -> Int
fn hash_and32(a: Int, b: Int) -> Int
fn hash_xor32(a: Int, b: Int) -> Int
fn hash_or32(a: Int, b: Int) -> Int
fn hash_not32(a: Int) -> Int
fn hash_shr32(a: Int, n: Int) -> Int
fn hash_rotr32(a: Int, n: Int) -> Int
fn hash_add32(a: Int, b: Int) -> Int
fn hash_sha256_core(input: &List<Int>, iv: &List<Int>, out_len: Int) -> List<Int>
fn hash_sha256_iv() -> List<Int>
fn sha256_digest(s: &String) -> List<Int>
fn sha224_digest(s: &String) -> List<Int>
fn sha224_hex(s: &String) -> String
fn sha256_hex(s: &String) -> String
fn fnv1a_32(s: &String) -> Int
fn crc32(s: &String) -> Int
fn hash_digest_hex(digest: &List<Int>) -> Option<String>
fn hash_rotl32(a: Int, n: Int) -> Int
fn sha1_digest(s: &String) -> List<Int>
fn sha1_hex(s: &String) -> String
fn sha256_digest_bytes(bytes: &List<Int>) -> Option<List<Int> >
fn hmac_sha256_digest(key: &String, message: &String) -> List<Int>
fn hmac_sha256_hex(key: &String, message: &String) -> String
fn adler32(s: &String) -> Int
fn hash_add64(a: Int, b: Int) -> Int
fn hash_mul64_low(a: Int, b: Int) -> Int
fn fnv1a_64(s: &String) -> Int
fn fnv1a_64_hex(s: &String) -> String
fn crc32_bytes(bytes: &List<Int>) -> Option<Int>
fn hash_constant_time_equal(a: &String, b: &String) -> Bool
fn crc32c(s: &String) -> Int
fn crc32c_bytes(bytes: &List<Int>) -> Option<Int>
fn hash_bytes_to_string(bytes: &List<Int>) -> String
fn hash_pbkdf2_sha256(password: &String, salt: &String, iterations: Int, dklen: Int) -> Option<List<Int>>
fn hash_pbkdf2_sha256_hex(password: &String, salt: &String, iterations: Int, dklen: Int) -> Option<String>
fn hash_hkdf_sha256(ikm: &String, salt: &String, info: &String, length: Int) -> Option<List<Int>>
fn hash_hkdf_sha256_hex(ikm: &String, salt: &String, info: &String, length: Int) -> Option<String>
fn hash_sha512_k_hi() -> List<Int>
fn hash_sha512_k_lo() -> List<Int>
fn hash_add64w(a: &List<Int>, b: &List<Int>) -> List<Int>
fn hash_rotr64w(a: &List<Int>, n: Int) -> List<Int>
fn hash_shr64w(a: &List<Int>, n: Int) -> List<Int>
fn hash_xor64w(a: &List<Int>, b: &List<Int>) -> List<Int>
fn hash_sha512_core(msg: &List<Int>, iv_hi: &List<Int>, iv_lo: &List<Int>, out_len: Int) -> List<Int>
fn hash_bytes_of_string(s: &String) -> List<Int>
fn sha512_digest(s: &String) -> List<Int>
fn sha384_digest(s: &String) -> List<Int>
fn sha512_hex(s: &String) -> String
fn sha384_hex(s: &String) -> String
fn hmac_sha384_digest(key: &String, message: &String) -> List<Int>
fn sha256_new() -> Sha256
fn sha256_clone(h: &Sha256) -> Sha256
fn hash_sha256_compress(state: &mut List<Int>, block: &List<Int>) -> Unit
fn sha256_update_bytes(h: &mut Sha256, bytes: &List<Int>) -> Bool
fn sha256_update(h: &mut Sha256, s: &String) -> Unit
fn sha256_final(h: &Sha256) -> List<Int>
fn sha256_final_hex(h: &Sha256) -> String
fn hmac_sha512_digest(key: &String, message: &String) -> List<Int>
fn hmac_sha512_hex(key: &String, message: &String) -> String
fn hmac_sha384_hex(key: &String, message: &String) -> String
fn hash_checked_string(bytes: &List<Int>) -> Option<String>
fn sha1_digest_bytes(bytes: &List<Int>) -> Option<List<Int> >
fn sha512_digest_bytes(bytes: &List<Int>) -> Option<List<Int> >
fn sha384_digest_bytes(bytes: &List<Int>) -> Option<List<Int> >
fn adler32_bytes(bytes: &List<Int>) -> Option<Int>
fn fnv1a_32_bytes(bytes: &List<Int>) -> Option<Int>
fn hash_keccak_rotl(x: Int, n: Int) -> Int
fn hash_keccak_f1600(state: &mut List<Int>) -> Unit
fn sha3_256_digest(s: &String) -> List<Int>
fn sha3_256_hex(s: &String) -> String
fn hash_keccak_sponge(s: &String, rate: Int, suffix: Int, out_len: Int) -> List<Int>
fn sha3_224_digest(s: &String) -> List<Int>
fn sha3_224_hex(s: &String) -> String
fn sha3_384_digest(s: &String) -> List<Int>
fn sha3_384_hex(s: &String) -> String
fn sha3_512_digest(s: &String) -> List<Int>
fn sha3_512_hex(s: &String) -> String
fn sha3_224_digest_bytes(bytes: &List<Int>) -> Option<List<Int> >
fn sha3_256_digest_bytes(bytes: &List<Int>) -> Option<List<Int> >
fn sha3_384_digest_bytes(bytes: &List<Int>) -> Option<List<Int> >
fn sha3_512_digest_bytes(bytes: &List<Int>) -> Option<List<Int> >
fn shake128_digest(s: &String, out_len: Int) -> Option<List<Int>>
fn shake256_digest(s: &String, out_len: Int) -> Option<List<Int>>
fn hash_blake2b_iv() -> List<Int>
fn hash_blake2b_sigma() -> List<Int>
fn hash_rotr64(x: Int, n: Int) -> Int
fn hash_blake2b_g(v: &mut List<Int>, a: Int, b: Int, c: Int, d: Int, x: Int, y: Int) -> Unit
fn hash_blake2b_compress(h: &mut List<Int>, block: &List<Int>, counter: Int, last: Bool) -> Unit
fn blake2b_digest_bytes(data: &List<Int>, key: &List<Int>, out_len: Int) -> Option<List<Int>>
fn blake2b_hex(s: &String) -> String
fn sha512_224_digest(s: &String) -> List<Int>
fn sha512_256_digest(s: &String) -> List<Int>
fn sha512_224_hex(s: &String) -> String
fn sha512_256_hex(s: &String) -> String
fn hash_md5_k() -> List<Int>
fn hash_md5_shifts() -> List<Int>
fn md5_digest(s: &String) -> List<Int>
fn md5_hex(s: &String) -> String
fn hash_blake2s_g(v: &mut List<Int>, a: Int, b: Int, c: Int, d: Int, x: Int, y: Int) -> Unit
fn blake2s_digest_bytes(data: &List<Int>, key: &List<Int>, out_len: Int) -> Option<List<Int>>
fn blake2s_hex(s: &String) -> String
```
