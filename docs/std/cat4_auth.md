# `std/cat4_auth.yev`

YEV category-sweep group 4 (security & authentication):
Public name: `auth_totp_jwt` (closure70-b alias; the file
and API keep their historical `cat4_auth` names for
compatibility -- import `std/cat4_auth.yev`).
HOTP (RFC 4226), TOTP (RFC 6238) and JWT HS256
(RFC 7515/7519) -- the two-factor and token
capabilities every large ecosystem ships (otpauth /
pyotp / otplib, jsonwebtoken / PyJWT) and YEV lacked:
the sweep found zero totp/hotp/oauth code in std/ and
"JWT" only as a base64url comment in std/encoding.yev
plus log-scrubbing patterns.

Built only on YEV's own std/hash digests and
std/encoding base32. No home-grown hash: HMAC is
RFC 2104 over SHA-1/SHA-256/SHA-512 from std/hash.
SHA-1 appears ONLY as the RFC 6238 default
authenticator algorithm (HMAC-SHA1 is not broken by
SHA-1 collision attacks); new deployments should
prefer SHA-256 where their authenticator allows it.

Security rules enforced here:
* TOTP verify checks the whole acceptance window
with no early exit and compares codes in
constant time (source-level; see the same caveat
as secureCompare in std/security.yev).
* JWT verify accepts HS256 ONLY. alg=none and
RS256/HS384 confusion tokens are rejected before
any signature work, the signature is compared in
constant time, and exp/nbf (when present) are
enforced against caller-supplied time. A token
without exp is reported valid-but-no-expiry via
has_exp so the caller decides policy.
* Secrets are byte lists, never logged or returned
inside result structs.

## Status

**(3) not yet complete in the documents' full sense** — component `security/auth`; audit basis: category-sweep group 4 HOTP/TOTP/JWT HS256; OAuth/OIDC client was the named remainder. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat4_auth.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/cat4_auth.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cat4_auth.yev (see docs/std/cat4_auth.md).
// Build and run: yevc run examples/std/cat4_auth.yev
// Expected stdout:
// hotp=755224
// totp_verify=true
// jwt_valid=true
// jwt_exp=2000000000
import "../../std/cat4_auth.yev";
fn main() -> Int {
    // RFC 4226 test secret "12345678901234567890": HOTP counter 0 = 755224.
    let secret = cat4_bytes_of(&"12345678901234567890");
    println("hotp=" + to_string(cat4_hotp(&secret, 0, 6, CAT4_ALGO_SHA1)));
    println("totp_verify=" + to_string(cat4_totp_verify(&secret, cat4_totp(&secret, 59, 30, 8, CAT4_ALGO_SHA1), 59, 30, 8, CAT4_ALGO_SHA1, 1)));
    let token = cat4_jwt_sign_hs256(&"{\"sub\":\"yev\",\"exp\":2000000000}", &secret);
    let result = cat4_jwt_verify_hs256(&token, &secret, 1700000000);
    println("jwt_valid=" + to_string(result.valid));
    println("jwt_exp=" + to_string(result.exp));
    return 0;
}
```

Output:

```output
hotp=755224
totp_verify=true
jwt_valid=true
jwt_exp=2000000000
```

## Types

- `struct Cat4JwtResult`

## Constants

`CAT4_ALGO_SHA1`, `CAT4_ALGO_SHA256`, `CAT4_ALGO_SHA512`, `CAT4_JWT_OK`, `CAT4_JWT_MALFORMED`, `CAT4_JWT_BAD_ALG`, `CAT4_JWT_BAD_SIGNATURE`, `CAT4_JWT_EXPIRED`, `CAT4_JWT_NOT_YET_VALID`

## Functions

22 top-level functions. Methods on the types above are documented by their declarations in `std/cat4_auth.yev` and by `yevc doc std/cat4_auth.yev`.

```text
fn cat4_bytes_of(s: &String) -> List<Int>
fn cat4_string_of(bytes: &List<Int>) -> String
fn cat4_digest(algo: Int, data: &List<Int>) -> List<Int>
fn cat4_block_size(algo: Int) -> Int
fn cat4_hmac(algo: Int, key: &List<Int>, message: &List<Int>) -> List<Int>
fn cat4_ct_equal(a: &List<Int>, b: &List<Int>) -> Bool
fn cat4_pow10(n: Int) -> Int
fn cat4_hotp(secret: &List<Int>, counter: Int, digits: Int, algo: Int) -> Int
fn cat4_totp(secret: &List<Int>, unix_seconds: Int, period: Int, digits: Int, algo: Int) -> Int
fn cat4_totp_verify( secret: &List<Int>, code: Int, unix_seconds: Int, period: Int, digits: Int, algo: Int, window: Int ) -> Bool
fn cat4_totp_secret_from_base32(text: &String) -> Option<List<Int>>
fn cat4_percent_encode(s: &String) -> String
fn cat4_otpauth_uri( issuer: &String, account: &String, secret_base32: &String, digits: Int, period: Int, algo: Int ) -> String
fn cat4_b64url_encode(bytes: &List<Int>) -> String
fn cat4_b64url_value(b: Int) -> Int
fn cat4_b64url_decode(text: &String) -> Option<List<Int>>
fn cat4_jwt_sign_hs256(payload_json: &String, secret: &List<Int>) -> String
fn cat4_jwt_bad(reason: Int) -> Cat4JwtResult
fn cat4_json_find_value(json: &String, key: &String) -> Int
fn cat4_json_string_field(json: &String, key: &String) -> Option<String>
fn cat4_json_int_field(json: &String, key: &String) -> Option<Int>
fn cat4_jwt_verify_hs256(token: &String, secret: &List<Int>, now_seconds: Int) -> Cat4JwtResult
```
