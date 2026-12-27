# `std/hash.yev`

YEV standard library: hashing (written in YEV).
32-bit words are carried in Int masked to 0..2^32-1; the
AND/OR/XOR helpers mask to 32 bits (closure-security pass:
native bitwise ops replaced the original 32-step arithmetic
emulation, same results, ~an order of magnitude faster --
PBKDF2/HMAC at production iteration counts depend on it).

## Status

**(3) not yet complete in the documents' full sense** — component `hash`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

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
- `struct HashAlgorithmInfo`
- `struct HashXofInfo`
- `struct HashKeyedInfo`
- `struct HashXofStream`
- `struct Blake2Params`
- `struct HashStream`
- `struct HashKeccakStream`
- `struct ParallelHashStream`
- `struct SipHashStream`
- `struct HmacStream`
- `struct ChecksumStream`

## Constants

`HASH_WIDE_MAX_SQUEEZE`, `HASH_WIDE_MAX_OUTPUT`, `SIPHASH_WIDE_MAX_ROUNDS`, `CHECKSUM_CRC32`, `CHECKSUM_CRC32C`, `CHECKSUM_FNV1A32`, `CHECKSUM_FNV1A64`, `CHECKSUM_ADLER32`

## Functions

324 top-level functions. Methods on the types above are documented by their declarations in `std/hash.yev` and by `yevc doc std/hash.yev`.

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
fn hash_normalize_name(name: &String) -> String
fn hash_algorithm_info(name: &String) -> Option<HashAlgorithmInfo>
fn hash_algorithm_names() -> List<String>
fn hash_is_weak(name: &String) -> Bool
fn hash_digest_by_name(name: &String, data: &String, allow_weak: Bool) -> Option<List<Int> >
fn hash_hex_by_name(name: &String, data: &String, allow_weak: Bool) -> Option<String>
fn md5_digest_bytes(bytes: &List<Int>) -> Option<List<Int> >
fn sha512_224_digest_bytes(bytes: &List<Int>) -> Option<List<Int> >
fn sha512_256_digest_bytes(bytes: &List<Int>) -> Option<List<Int> >
fn shake128_hex(s: &String, out_len: Int) -> Option<String>
fn shake256_hex(s: &String, out_len: Int) -> Option<String>
fn hash_xof_info(name: &String) -> Option<HashXofInfo>
fn hash_xof_names() -> List<String>
fn hash_is_xof(name: &String) -> Bool
fn hash_xof_digest_by_name(name: &String, data: &String, out_len: Int) -> Option<List<Int> >
fn hash_xof_hex_by_name(name: &String, data: &String, out_len: Int) -> Option<String>
fn shake128_digest_bytes(bytes: &List<Int>, out_len: Int) -> Option<List<Int> >
fn shake256_digest_bytes(bytes: &List<Int>, out_len: Int) -> Option<List<Int> >
fn hash_keyed_info(name: &String) -> Option<HashKeyedInfo>
fn hash_keyed_names() -> List<String>
fn hash_keyed_digest_by_name(name: &String, data: &List<Int>, key: &List<Int>, out_len: Int) -> Option<List<Int> >
fn hash_keyed_hex_by_name(name: &String, data: &String, key: &String, out_len: Int) -> Option<String>
fn blake2b_keyed_hex(data: &String, key: &String, out_len: Int) -> Option<String>
fn blake2s_keyed_hex(data: &String, key: &String, out_len: Int) -> Option<String>
fn hash_hmac_info(name: &String) -> Option<HashAlgorithmInfo>
fn hash_hmac_names() -> List<String>
fn hash_hmac_digest_by_name(name: &String, key: &List<Int>, message: &List<Int>, allow_weak: Bool) -> Option<List<Int> >
fn hash_hmac_hex_by_name(name: &String, key: &String, message: &String, allow_weak: Bool) -> Option<String>
fn hmac_sha224_hex(key: &String, message: &String) -> String
fn hash_xof_stream_new_bytes(name: &String, data: &List<Int>) -> Option<HashXofStream>
fn hash_xof_stream_new(name: &String, data: &String) -> Option<HashXofStream>
fn hash_xof_stream_squeeze(stream: &mut HashXofStream, out_len: Int) -> Option<List<Int> >
fn hash_xof_stream_squeeze_hex(stream: &mut HashXofStream, out_len: Int) -> Option<String>
fn shake128_digest_ext(s: &String, out_len: Int, max_out: Int) -> Option<List<Int> >
fn shake256_digest_ext(s: &String, out_len: Int, max_out: Int) -> Option<List<Int> >
fn hash_left_encode(x: Int) -> List<Int>
fn hash_right_encode(x: Int) -> List<Int>
fn hash_encode_string(bytes: &List<Int>) -> List<Int>
fn hash_bytepad(bytes: &List<Int>, width: Int) -> List<Int>
fn hash_concat_bytes(a: &List<Int>, b: &List<Int>) -> List<Int>
fn hash_cshake_digest(rate: Int, data: &List<Int>, out_len: Int, name: &List<Int>, custom: &List<Int>) -> Option<List<Int> >
fn cshake128_digest_bytes(data: &List<Int>, out_len: Int, name: &List<Int>, custom: &List<Int>) -> Option<List<Int> >
fn cshake256_digest_bytes(data: &List<Int>, out_len: Int, name: &List<Int>, custom: &List<Int>) -> Option<List<Int> >
fn cshake128_hex(data: &String, out_len: Int, name: &String, custom: &String) -> Option<String>
fn cshake256_hex(data: &String, out_len: Int, name: &String, custom: &String) -> Option<String>
fn hash_kmac_digest(rate: Int, key: &List<Int>, data: &List<Int>, out_len: Int, custom: &List<Int>, xof: Bool) -> Option<List<Int> >
fn kmac128_digest_bytes(key: &List<Int>, data: &List<Int>, out_len: Int, custom: &List<Int>) -> Option<List<Int> >
fn kmac256_digest_bytes(key: &List<Int>, data: &List<Int>, out_len: Int, custom: &List<Int>) -> Option<List<Int> >
fn kmac128_xof_digest_bytes(key: &List<Int>, data: &List<Int>, out_len: Int, custom: &List<Int>) -> Option<List<Int> >
fn kmac256_xof_digest_bytes(key: &List<Int>, data: &List<Int>, out_len: Int, custom: &List<Int>) -> Option<List<Int> >
fn kmac128_hex(key: &String, data: &String, out_len: Int, custom: &String) -> Option<String>
fn kmac256_hex(key: &String, data: &String, out_len: Int, custom: &String) -> Option<String>
fn hash_md5_compress(state: &mut List<Int>, block: &List<Int>) -> Unit
fn hash_sha1_compress(state: &mut List<Int>, block: &List<Int>) -> Unit
fn hash_sha512_compress(state: &mut List<Int>, block: &List<Int>) -> Unit
fn hash_blake2b_compress_ext(h: &mut List<Int>, block: &List<Int>, counter: Int, last: Bool, last_node: Bool) -> Unit
fn hash_blake2s_compress_ext(h: &mut List<Int>, block: &List<Int>, counter: Int, last: Bool, last_node: Bool) -> Unit
fn blake2_params_default() -> Blake2Params
fn hash_bytes_valid(bytes: &List<Int>) -> Bool
fn blake2_params_valid(is_b: Bool, params: &Blake2Params) -> Bool
fn blake2_digest_len(is_b: Bool, params: &Blake2Params) -> Int
fn blake2_param_block(is_b: Bool, params: &Blake2Params) -> List<Int>
fn blake2_initial_state(is_b: Bool, params: &Blake2Params) -> List<Int>
fn hash_stream_initial_state(name: &String) -> List<Int>
fn hash_stream_new(name: &String, allow_weak: Bool) -> Option<HashStream>
fn hash_stream_new_blake2(name: &String, params: &Blake2Params) -> Option<HashStream>
fn hash_stream_clone(stream: &HashStream) -> HashStream
fn hash_stream_name(stream: &HashStream) -> String
fn hash_stream_digest_len(stream: &HashStream) -> Int
fn hash_stream_block_len(stream: &HashStream) -> Int
fn hash_stream_total(stream: &HashStream) -> Int
fn hash_stream_compress_block(stream: &mut HashStream, block: &List<Int>) -> Unit
fn hash_stream_update_bytes(stream: &mut HashStream, bytes: &List<Int>) -> Bool
fn hash_stream_update(stream: &mut HashStream, text: &String) -> Bool
fn hash_stream_final(stream: &HashStream) -> List<Int>
fn hash_stream_final_hex(stream: &HashStream) -> String
fn blake2_digest_params(name: &String, data: &List<Int>, params: &Blake2Params) -> Option<List<Int>>
fn blake2b_digest_params(data: &List<Int>, params: &Blake2Params) -> Option<List<Int>>
fn blake2s_digest_params(data: &List<Int>, params: &Blake2Params) -> Option<List<Int>>
fn blake2b_hex_params(data: &String, params: &Blake2Params) -> Option<String>
fn blake2s_hex_params(data: &String, params: &Blake2Params) -> Option<String>
fn blake2_salt_person_params(key: &List<Int>, out_len: Int, salt: &List<Int>, person: &List<Int>) -> Blake2Params
fn blake2b_digest_salt_person(data: &List<Int>, key: &List<Int>, out_len: Int, salt: &List<Int>, person: &List<Int>) -> Option<List<Int>>
fn blake2s_digest_salt_person(data: &List<Int>, key: &List<Int>, out_len: Int, salt: &List<Int>, person: &List<Int>) -> Option<List<Int>>
fn blake2b_hex_salt_person(data: &String, key: &String, out_len: Int, salt: &String, person: &String) -> Option<String>
fn blake2s_hex_salt_person(data: &String, key: &String, out_len: Int, salt: &String, person: &String) -> Option<String>
fn hash_keccak_stream_blank(rate: Int, suffix: Int) -> HashKeccakStream
fn hash_keccak_stream_absorb_block( stream: &mut HashKeccakStream, block: &List<Int>) -> Unit
fn hash_keccak_stream_update_bytes( stream: &mut HashKeccakStream, bytes: &List<Int>) -> Bool
fn hash_keccak_stream_update(stream: &mut HashKeccakStream, text: &String) -> Bool
fn hash_keccak_stream_squeeze(stream: &mut HashKeccakStream, out_len: Int) -> Option<List<Int>>
fn hash_keccak_stream_squeeze_hex( stream: &mut HashKeccakStream, out_len: Int) -> Option<String>
fn shake128_stream_new() -> HashKeccakStream
fn shake256_stream_new() -> HashKeccakStream
fn hash_cshake_stream_new(rate: Int, name: &List<Int>, custom: &List<Int>) -> Option<HashKeccakStream>
fn cshake128_stream_new(name: &List<Int>, custom: &List<Int>) -> Option<HashKeccakStream>
fn cshake256_stream_new(name: &List<Int>, custom: &List<Int>) -> Option<HashKeccakStream>
fn tuplehash_stream_new(rate: Int, out_len: Int, custom: &List<Int>) -> Option<HashKeccakStream>
fn tuplehash128_stream_new(out_len: Int, custom: &List<Int>) -> Option<HashKeccakStream>
fn tuplehash256_stream_new(out_len: Int, custom: &List<Int>) -> Option<HashKeccakStream>
fn tuplehash_stream_add_item(stream: &mut HashKeccakStream, item: &List<Int>) -> Bool
fn tuplehash_digest(rate: Int, items: &List<List<Int>>, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn tuplehash128_digest_bytes(items: &List<List<Int>>, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn tuplehash256_digest_bytes(items: &List<List<Int>>, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn tuplehash128_xof_digest_bytes(items: &List<List<Int>>, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn tuplehash256_xof_digest_bytes(items: &List<List<Int>>, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn tuplehash128_hex(items: &List<String>, out_len: Int, custom: &String) -> Option<String>
fn tuplehash256_hex(items: &List<String>, out_len: Int, custom: &String) -> Option<String>
fn parallelhash_stream_new(rate: Int, block_size: Int, out_len: Int, custom: &List<Int>) -> Option<ParallelHashStream>
fn parallelhash128_stream_new(block_size: Int, out_len: Int, custom: &List<Int>) -> Option<ParallelHashStream>
fn parallelhash256_stream_new(block_size: Int, out_len: Int, custom: &List<Int>) -> Option<ParallelHashStream>
fn parallelhash_stream_leaf(stream: &mut ParallelHashStream, block: &List<Int>) -> Bool
fn parallelhash_stream_update_bytes( stream: &mut ParallelHashStream, bytes: &List<Int>) -> Bool
fn parallelhash_stream_update( stream: &mut ParallelHashStream, text: &String) -> Bool
fn parallelhash_stream_final(stream: &mut ParallelHashStream, out_len: Int) -> Option<List<Int>>
fn parallelhash_digest(rate: Int, data: &List<Int>, block_size: Int, out_len: Int, custom: &List<Int>, xof: Bool) -> Option<List<Int>>
fn parallelhash128_digest_bytes(data: &List<Int>, block_size: Int, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn parallelhash256_digest_bytes(data: &List<Int>, block_size: Int, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn parallelhash128_xof_digest_bytes(data: &List<Int>, block_size: Int, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn parallelhash256_xof_digest_bytes(data: &List<Int>, block_size: Int, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn parallelhash128_hex(data: &String, block_size: Int, out_len: Int, custom: &String) -> Option<String>
fn parallelhash256_hex(data: &String, block_size: Int, out_len: Int, custom: &String) -> Option<String>
fn hash_rotl64(x: Int, n: Int) -> Int
fn siphash_stream_new(key: &List<Int>, c_rounds: Int, d_rounds: Int) -> Option<SipHashStream>
fn siphash_round(v: &mut List<Int>) -> Unit
fn siphash_stream_update_bytes(stream: &mut SipHashStream, bytes: &List<Int>) -> Bool
fn siphash_stream_update(stream: &mut SipHashStream, text: &String) -> Bool
fn siphash_stream_clone(stream: &SipHashStream) -> SipHashStream
fn siphash_stream_final_words(stream: &SipHashStream, words: Int) -> List<Int>
fn siphash_words_to_bytes(words: &List<Int>) -> List<Int>
fn siphash_stream_final(stream: &SipHashStream) -> List<Int>
fn siphash_stream_final128(stream: &SipHashStream) -> List<Int>
fn siphash_stream_final_int(stream: &SipHashStream) -> Int
fn siphash_stream_final_hex(stream: &SipHashStream) -> String
fn siphash_digest(key: &List<Int>, data: &List<Int>, c_rounds: Int, d_rounds: Int, words: Int) -> Option<List<Int>>
fn siphash24_digest(key: &List<Int>, data: &List<Int>) -> Option<List<Int>>
fn siphash13_digest(key: &List<Int>, data: &List<Int>) -> Option<List<Int>>
fn siphash24_128_digest(key: &List<Int>, data: &List<Int>) -> Option<List<Int>>
fn siphash13_128_digest(key: &List<Int>, data: &List<Int>) -> Option<List<Int>>
fn siphash24_hex(key: &String, data: &String) -> Option<String>
fn siphash24_int(key: &List<Int>, data: &List<Int>) -> Option<Int>
fn hmac_stream_new(name: &String, key: &List<Int>, allow_weak: Bool) -> Option<HmacStream>
fn hmac_stream_clone(stream: &HmacStream) -> HmacStream
fn hmac_stream_update_bytes(stream: &mut HmacStream, bytes: &List<Int>) -> Bool
fn hmac_stream_update(stream: &mut HmacStream, text: &String) -> Bool
fn hmac_stream_final(stream: &HmacStream) -> List<Int>
fn hmac_stream_final_hex(stream: &HmacStream) -> String
fn hash_kmac_stream_new(rate: Int, key: &List<Int>, out_len: Int, custom: &List<Int>, xof: Bool) -> Option<HashKeccakStream>
fn kmac128_stream_new(key: &List<Int>, out_len: Int, custom: &List<Int>) -> Option<HashKeccakStream>
fn kmac256_stream_new(key: &List<Int>, out_len: Int, custom: &List<Int>) -> Option<HashKeccakStream>
fn kmac128_xof_stream_new(key: &List<Int>, custom: &List<Int>) -> Option<HashKeccakStream>
fn kmac256_xof_stream_new(key: &List<Int>, custom: &List<Int>) -> Option<HashKeccakStream>
fn checksum_stream_new_kind(kind: Int) -> Option<ChecksumStream>
fn checksum_stream_new(name: &String) -> Option<ChecksumStream>
fn crc32_stream_new() -> ChecksumStream
fn crc32c_stream_new() -> ChecksumStream
fn fnv1a32_stream_new() -> ChecksumStream
fn fnv1a64_stream_new() -> ChecksumStream
fn adler32_stream_new() -> ChecksumStream
fn checksum_stream_name(stream: &ChecksumStream) -> String
fn checksum_stream_total(stream: &ChecksumStream) -> Int
fn checksum_stream_clone(stream: &ChecksumStream) -> ChecksumStream
fn checksum_stream_reset(stream: &mut ChecksumStream) -> Unit
fn checksum_stream_update_bytes(stream: &mut ChecksumStream, bytes: &List<Int>) -> Bool
fn checksum_stream_update(stream: &mut ChecksumStream, text: &String) -> Bool
fn checksum_stream_final(stream: &ChecksumStream) -> Int
fn checksum_stream_final_hex(stream: &ChecksumStream) -> String
fn fnv1a_64_bytes(bytes: &List<Int>) -> Option<Int>
fn adler32_hex(s: &String) -> String
fn crc32_hex(s: &String) -> String
fn crc32c_hex(s: &String) -> String
fn fnv1a_32_hex(s: &String) -> String
fn hash_crc_combine(poly: Int, crc1: Int, crc2: Int, len2: Int) -> Option<Int>
fn crc32_combine(crc1: Int, crc2: Int, len2: Int) -> Option<Int>
fn crc32c_combine(crc1: Int, crc2: Int, len2: Int) -> Option<Int>
fn adler32_combine(adler1: Int, adler2: Int, len2: Int) -> Option<Int>
fn hash_keccak_stream_clone(stream: &HashKeccakStream) -> HashKeccakStream
fn hash_keccak_stream_squeeze_wide( stream: &mut HashKeccakStream, out_len: Int) -> Option<List<Int>>
fn hash_keccak_stream_squeeze_hex_wide( stream: &mut HashKeccakStream, out_len: Int) -> Option<String>
fn hash_xof_stream_clone(stream: &HashXofStream) -> HashXofStream
fn hash_xof_stream_squeeze_wide(stream: &mut HashXofStream, out_len: Int) -> Option<List<Int>>
fn hash_xof_stream_squeeze_hex_wide( stream: &mut HashXofStream, out_len: Int) -> Option<String>
fn hash_keccak_stream_squeeze_all_wide( stream: &mut HashKeccakStream, out_len: Int) -> Option<List<Int>>
fn hash_cshake_digest_wide(rate: Int, data: &List<Int>, out_len: Int, name: &List<Int>, custom: &List<Int>) -> Option<List<Int>>
fn cshake128_digest_wide(data: &List<Int>, out_len: Int, name: &List<Int>, custom: &List<Int>) -> Option<List<Int>>
fn cshake256_digest_wide(data: &List<Int>, out_len: Int, name: &List<Int>, custom: &List<Int>) -> Option<List<Int>>
fn shake128_digest_wide(data: &List<Int>, out_len: Int) -> Option<List<Int>>
fn shake256_digest_wide(data: &List<Int>, out_len: Int) -> Option<List<Int>>
fn shake128_hex_wide(data: &String, out_len: Int) -> Option<String>
fn shake256_hex_wide(data: &String, out_len: Int) -> Option<String>
fn tuplehash_stream_new_wide(rate: Int, out_len: Int, custom: &List<Int>) -> Option<HashKeccakStream>
fn tuplehash128_stream_new_wide(out_len: Int, custom: &List<Int>) -> Option<HashKeccakStream>
fn tuplehash256_stream_new_wide(out_len: Int, custom: &List<Int>) -> Option<HashKeccakStream>
fn tuplehash_digest_wide(rate: Int, items: &List<List<Int>>, out_len: Int, custom: &List<Int>, xof: Bool) -> Option<List<Int>>
fn tuplehash128_digest_wide(items: &List<List<Int>>, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn tuplehash256_digest_wide(items: &List<List<Int>>, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn tuplehash128_xof_digest_wide(items: &List<List<Int>>, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn tuplehash256_xof_digest_wide(items: &List<List<Int>>, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn hash_kmac_stream_new_wide(rate: Int, key: &List<Int>, out_len: Int, custom: &List<Int>, xof: Bool) -> Option<HashKeccakStream>
fn kmac128_stream_new_wide(key: &List<Int>, out_len: Int, custom: &List<Int>) -> Option<HashKeccakStream>
fn kmac256_stream_new_wide(key: &List<Int>, out_len: Int, custom: &List<Int>) -> Option<HashKeccakStream>
fn kmac128_xof_stream_new_wide(key: &List<Int>, custom: &List<Int>) -> Option<HashKeccakStream>
fn kmac256_xof_stream_new_wide(key: &List<Int>, custom: &List<Int>) -> Option<HashKeccakStream>
fn hash_kmac_digest_wide(rate: Int, key: &List<Int>, data: &List<Int>, out_len: Int, custom: &List<Int>, xof: Bool) -> Option<List<Int>>
fn kmac128_digest_wide(key: &List<Int>, data: &List<Int>, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn kmac256_digest_wide(key: &List<Int>, data: &List<Int>, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn kmac128_xof_digest_wide(key: &List<Int>, data: &List<Int>, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn kmac256_xof_digest_wide(key: &List<Int>, data: &List<Int>, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn parallelhash_stream_clone(stream: &ParallelHashStream) -> ParallelHashStream
fn parallelhash_stream_new_wide(rate: Int, block_size: Int, out_len: Int, custom: &List<Int>) -> Option<ParallelHashStream>
fn parallelhash128_stream_new_wide(block_size: Int, out_len: Int, custom: &List<Int>) -> Option<ParallelHashStream>
fn parallelhash256_stream_new_wide(block_size: Int, out_len: Int, custom: &List<Int>) -> Option<ParallelHashStream>
fn parallelhash_stream_final_ext( stream: &ParallelHashStream, out_len: Int) -> Option<List<Int>>
fn parallelhash_stream_final_hex_ext( stream: &ParallelHashStream, out_len: Int) -> Option<String>
fn parallelhash_digest_wide(rate: Int, data: &List<Int>, block_size: Int, out_len: Int, custom: &List<Int>, xof: Bool) -> Option<List<Int>>
fn parallelhash128_digest_wide(data: &List<Int>, block_size: Int, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn parallelhash256_digest_wide(data: &List<Int>, block_size: Int, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn parallelhash128_xof_digest_wide(data: &List<Int>, block_size: Int, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn parallelhash256_xof_digest_wide(data: &List<Int>, block_size: Int, out_len: Int, custom: &List<Int>) -> Option<List<Int>>
fn siphash_stream_new_wide(key: &List<Int>, c_rounds: Int, d_rounds: Int) -> Option<SipHashStream>
fn siphash_digest_wide(key: &List<Int>, data: &List<Int>, c_rounds: Int, d_rounds: Int, words: Int) -> Option<List<Int>>
fn siphash_hex_wide(key: &String, data: &String, c_rounds: Int, d_rounds: Int) -> Option<String>
fn siphash128_hex_wide(key: &String, data: &String, c_rounds: Int, d_rounds: Int) -> Option<String>
```
