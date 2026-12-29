# `std/webauthn.yev`

YEV standard library: WebAuthn / passkeys relying-party
verification (W3C WebAuthn Level 3, FIDO2/CTAP2 data
formats), written in YEV on std/cbor.yev.

Why: passkeys are how large ecosystems now do login
(SimpleWebAuthn in JS, py_webauthn in Python, go-webauthn,
webauthn-rs). YEV had no CBOR and no WebAuthn code at
all, so a YEV server could not verify a passkey
registration or login even though the signature
primitives (ECDSA P-256, RSA, Ed25519 in std/crypto.yev)
already existed.

What is verified here, per WebAuthn section 7.1/7.2:
* clientDataJSON: type (webauthn.create / .get),
challenge (exact base64url match), origin (exact
match against the caller's expected origin),
crossOrigin must not be true.
* authenticatorData: rpIdHash == SHA-256(rpId),
user-present flag required, user-verified flag
required when the caller asks for it, backup
flags surfaced, signCount clone detection on
assertion (a non-increasing counter when both are
non-zero is rejected).
* Registration: attestation formats "none" and
"packed" (self-attestation and x5c leaf
certificate; the leaf signature over
authData || SHA-256(clientDataJSON) is verified).
Certificate-chain trust to a FIDO MDS root is the
caller's policy and is NOT claimed here: the leaf
certificate bytes are returned for that check.
* Assertion: signature over
authData || SHA-256(clientDataJSON) with the stored
credential public key.
* Credential keys: COSE_Key ES256 (-7, EC2 P-256),
RS256 (-257, RSA >= 2048) and EdDSA (-8, Ed25519).

The stored credential record an app must keep is:
credential_id, public_key_cose (raw bytes), sign_count.
wa_verify_registration returns exactly those.

## Status

**(3) not yet complete in the documents' full sense** — component `security/auth`; audit basis: new unit (2026-12-29); named remainders in its header remain. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/webauthn.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/webauthn.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/webauthn.yev (see
// docs/std/webauthn.md). Build and run:
// yevc run examples/std/webauthn.yev
// Parses an assertion authenticatorData blob and checks
// a clientDataJSON document.
// Expected stdout:
// ok=true
// user_verified=true
// sign_count=7
// client_error_len=0
import "../../std/webauthn.yev";

fn main() -> Int {
    // rpIdHash = SHA-256("example.com"), flags UP|UV|BS,
    // signCount = 7.
    var auth_data = sha256_digest(&"example.com");
    auth_data.push(21);
    auth_data.push(0);
    auth_data.push(0);
    auth_data.push(0);
    auth_data.push(7);
    let auth = wa_parse_auth_data(&auth_data);
    println("ok=" + to_string(auth.ok));
    println("user_verified=" + to_string(auth.user_verified));
    println("sign_count=" + to_string(auth.sign_count));
    let client = r#"{"type":"webauthn.get","challenge":"AAAA","# + r#""origin":"https://example.com","crossOrigin":false}"#;
    let error = wa_check_client_data(&client, &"webauthn.get", &"AAAA", &"https://example.com");
    println("client_error_len=" + to_string(error.len()));
    return 0;
}
```

Output:

```output
ok=true
user_verified=true
sign_count=7
client_error_len=0
```

## Types

- `struct WaPublicKey`
- `struct WaAuthData`
- `struct WaRegistration`
- `struct WaAssertion`
- `struct WaDerSignature`

## Constants

`WA_ALG_ES256`, `WA_ALG_EDDSA`, `WA_ALG_RS256`

## Functions

19 top-level functions. Methods on the types above are documented by their declarations in `std/webauthn.yev` and by `yevc doc std/webauthn.yev`.

```text
fn wa_key_blank() -> WaPublicKey
fn wa_clone_bytes(bytes: &List<Int>) -> List<Int>
fn wa_concat(a: &List<Int>, b: &List<Int>) -> List<Int>
fn wa_bytes_equal(a: &List<Int>, b: &List<Int>) -> Bool
fn wa_parse_cose_key(value: &Cbor) -> WaPublicKey
fn wa_clone_key(key: &WaPublicKey) -> WaPublicKey
fn wa_cose_int(map: &Cbor, label: Int) -> Int
fn wa_cose_bytes(map: &Cbor, label: Int) -> List<Int>
fn wa_parse_auth_data(data: &List<Int>) -> WaAuthData
fn wa_clone_auth(auth: &WaAuthData) -> WaAuthData
fn wa_check_client_data( client_data_json: &String, expected_type: &String, expected_challenge_b64url: &String, expected_origin: &String ) -> String
fn wa_check_auth_common( auth: &WaAuthData, expected_rp_id: &String, require_user_verification: Bool ) -> String
fn wa_parse_der_ecdsa(signature: &List<Int>) -> WaDerSignature
fn wa_verify_signature(key: &WaPublicKey, message: &List<Int>, signature: &List<Int>) -> Bool
fn wa_registration_fail(message: &String) -> WaRegistration
fn wa_verify_registration( attestation_object: &List<Int>, client_data_json: &String, expected_challenge_b64url: &String, expected_origin: &String, expected_rp_id: &String, require_user_verification: Bool ) -> WaRegistration
fn wa_verify_packed( att_stmt: &Cbor, auth: &WaAuthData, auth_data: &List<Int>, client_data_json: &String, attestation_cert: & mut List<Int> ) -> String
fn wa_packed_alg(att_stmt: &Cbor) -> Int
fn wa_verify_assertion( auth_data: &List<Int>, client_data_json: &String, signature: &List<Int>, stored_public_key_cose: &List<Int>, stored_sign_count: Int, expected_challenge_b64url: &String, expected_origin: &String, expected_rp_id: &String, require_user_verification: Bool ) -> WaAssertion
```
