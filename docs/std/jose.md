# `std/jose.yev`

YEV standard library: JOSE / JWT with asymmetric keys
(RFC 7515 JWS, RFC 7517 JWK, RFC 7518 JWA, RFC 7519
JWT, RFC 7638 thumbprints), written in YEV.

Why: std/cat4_auth.yev covers HS256 (shared secret).
The tokens real identity providers issue -- Google,
Microsoft, Apple, Auth0, Keycloak -- are RS256 (or
ES256/PS256) verified against a published JWKS. Every
large ecosystem ships this (PyJWT + cryptography,
jsonwebtoken, jose4j, lestrrat-go/jwx); YEV had the
RSA/ECDSA verification primitives in std/crypto.yev
but no JWK parsing, no kid selection and no JWT claim
enforcement around them, so an app could not verify a
real provider token at all.

Security rules enforced here:
* alg is an allow-list: RS256, PS256, ES256 only.
none/HS256 confusion tokens are rejected before
any signature work, and the key type must match
the alg family (an EC key never verifies RS256).
* A crit header is rejected (RFC 7515 section 4.3:
extensions we do not understand must not pass).
* kid selects the key; an unknown kid fails closed
instead of trying every key. Without a kid, the
key set must contain exactly one usable key of
the right family.
* RSA moduli below 2048 bits are rejected (the
std/crypto verifiers enforce this too), EC keys
must be P-256 points on the curve, and the ES256
signature must be exactly 64 bytes r||s.
* exp is REQUIRED and enforced, nbf/iat are checked
when present, and iss/aud are enforced exactly
when the caller supplies expected values (aud may
be a string or an array, per RFC 7519).
* A clock-skew allowance is explicit (seconds,
caller-chosen), never silently applied.

## Status

**(3) not yet complete in the documents' full sense** — component `security/auth`; audit basis: new unit (2026-12-29); named remainders in its header remain. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/jose.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/jose.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/jose.yev (see docs/std/jose.md).
// Build and run: yevc run examples/std/jose.yev
// Signs an ES256 token with the P-256 generator-point key
// (private scalar 1, demo only) and verifies it via JWKS.
// Expected stdout:
// keys=1
// valid=true
// sub=yev
import "../../std/jose.yev";

fn main() -> Int {
    let jwks = r#"{"keys":[{"kty":"EC","kid":"demo","crv":"P-256","#
        + r#""x":"axfR8uEsQkf4vOblY6RA8ncDfYEt6zOg9KE5RdiYwpY","#
        + r#""y":"T-NC4v4af5uO5-tKfA-eFivOM1drMV7Oy7ZAaDe_UfU"}]}"#;
    let set = jose_parse_jwks(&jwks);
    println("keys=" + to_string(set.keys.len()));
    var private_key: List<Int> = [];
    var i = 0;
    while i < 31 {
        private_key.push(0);
        i = i + 1;
    }
    private_key.push(1);
    let token = jose_jwt_sign_es256(&r#"{"iss":"https://issuer.example","sub":"yev","exp":2000000000}"#, &"demo", &private_key);
    let result = jose_jwt_verify(&token, &set.keys, 1800000000, &"https://issuer.example", &"", 0);
    println("valid=" + to_string(result.valid));
    println("sub=" + result.sub);
    return 0;
}
```

Output:

```output
keys=1
valid=true
sub=yev
```

## Types

- `struct JoseKey`
- `struct JoseKeySet`
- `struct JoseResult`

## Constants

`JOSE_OK`, `JOSE_MALFORMED`, `JOSE_BAD_ALG`, `JOSE_UNKNOWN_KID`, `JOSE_BAD_SIGNATURE`, `JOSE_EXPIRED`, `JOSE_NOT_YET_VALID`, `JOSE_BAD_ISSUER`, `JOSE_BAD_AUDIENCE`, `JOSE_MISSING_EXP`

## Functions

22 top-level functions. Methods on the types above are documented by their declarations in `std/jose.yev` and by `yevc doc std/jose.yev`.

```text
fn jose_key_blank() -> JoseKey
fn jose_clone_bytes(bytes: &List<Int>) -> List<Int>
fn jose_clone_key(key: &JoseKey) -> JoseKey
fn jose_clone_keys(keys: &List<JoseKey>) -> List<JoseKey>
fn jose_clone_result(result: &JoseResult) -> JoseResult
fn jose_bytes_of(s: &String) -> List<Int>
fn jose_string_of(bytes: &List<Int>) -> String
fn jose_b64url_encode(bytes: &List<Int>) -> String
fn jose_b64url_value(b: Int) -> Int
fn jose_b64url_decode(text: &String) -> Option<List<Int>>
fn jose_json_string(doc: &Json, key: &String) -> String
fn jose_key_from_json(doc: &Json) -> JoseKey
fn jose_parse_jwk(text: &String) -> JoseKey
fn jose_parse_jwks(text: &String) -> JoseKeySet
fn jose_thumbprint(key: &JoseKey) -> String
fn jose_fail(reason: Int, message: &String) -> JoseResult
fn jose_claim_int(doc: &Json, key: &String) -> Option<Int>
fn jose_float_to_int(value: Float) -> Int
fn jose_int_to_float(value: Int) -> Float
fn jose_audience_matches(doc: &Json, expected: &String) -> Bool
fn jose_jwt_verify( token: &String, keys: &List<JoseKey>, now_seconds: Int, expected_iss: &String, expected_aud: &String, skew_seconds: Int ) -> JoseResult
fn jose_jwt_sign_es256(payload_json: &String, kid: &String, private_key: &List<Int>) -> String
```
