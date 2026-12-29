# `std/oauth.yev`

YEV standard library: OAuth 2.0 client with PKCE
(written in YEV), over std/http.yev + std/https.yev
(through std/api_client.yev's CA-bundle and proxy
handling) + std/json.yev + std/cat4_auth.yev.

The client every large ecosystem ships (AppAuth,
oauth2 / requests-oauthlib, golang.org/x/oauth2) and
YEV lacked: the category sweep found zero oauth code
in std/. This unit implements the parts a YEV app
needs to sign a user in with an existing provider
account, without another language:

let pkce = oauth_pkce_generate();        // S256
let state = oauth_state_generate();
let url = oauth_authorization_url(&config,
&state, &pkce.challenge, &[]);
// ... open url in the system browser, receive the
// redirect on config.redirect_uri, then:
let back = oauth_parse_redirect(&redirect_url,
&state);
let token = oauth_exchange_code(&config,
&back.code, &pkce.verifier);

Covered: authorization-code flow with PKCE
(RFC 6749 + RFC 7636, S256 only -- plain is never
emitted), state generation and constant-time state
checking on the redirect, code exchange, refresh,
client-credentials, token revocation (RFC 7009),
OpenID Connect discovery
(/.well-known/openid-configuration) and userinfo
fetch. Token-endpoint client authentication is
either HTTP Basic (RFC 6749 section 2.3.1, form-
encoded credentials) or client_secret in the body,
caller's choice; public clients send no secret and
rely on PKCE.

Security rules enforced here:
* Plain http:// endpoints are refused except on
loopback (127.0.0.1 / localhost / [::1]), which
exists for local development and tests. Real
providers are https with mandatory TLS
certificate verification (the https layer has no
skip-verify mode) and proxy support from the
environment, exactly like std/api_client.yev.
* state is required to build an authorization URL
and is compared in constant time (source-level;
same caveat as std/cat4_auth.yev) when parsing
the redirect. A mismatch is a hard failure, not
a warning.
* PKCE verifiers and state values come from the
OS CSPRNG (os_random); when the OS cannot supply
entropy the generators return None -- there is
deliberately no weaker fallback.
* Header values, endpoint URLs and redirect URIs
are validated so caller data cannot inject extra
headers or a second request.
* Secrets (client_secret, code_verifier, tokens)
are never put into error strings.

Honest limits: opening the browser and receiving
the redirect (custom scheme / loopback listener /
Android intent) is the app's job -- this unit builds
and parses the URLs. The id_token, when returned,
is passed through UNVALIDATED: verifying an OIDC
ID token needs the provider's JWKS and RS256/ES256
JWT verification, which YEV does not wrap yet
(std/cat4_auth.yev verifies HS256 only), so do not
trust id_token claims until that exists. Device
flow (RFC 8628) and PAR/DPoP are not implemented.
A real provider account (client_id/secret issued by
the provider) is required to sign anyone in; the
loopback tests prove the wire protocol, not a
provider contract.

## Status

**(3) not yet complete in the documents' full sense** — component `security/auth`; audit basis: OAuth 2.0 + PKCE client, loopback-provider and live-discovery proven; real provider account and ID-token JWKS verification remain. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/oauth.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/oauth.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/oauth.yev (see docs/std/oauth.md).
// Build and run: yevc run examples/std/oauth.yev
// Expected stdout:
// challenge=E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM
// authorize=https://provider.example.com/authorize?response_type=code&client_id=demo-app&redirect_uri=https%3A%2F%2Fapp.example.com%2Fcallback&scope=openid+profile&state=state-123&code_challenge=E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM&code_challenge_method=S256
// redirect_ok=true code=code-abc
// token_ok=true access=at-1 expires_in=3600
import "../../std/oauth.yev";

fn main() -> Int {
    // PKCE S256 challenge for a fixed verifier (RFC 7636).
    let pkce = match oauth_pkce_from_verifier(&"dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") {
        Some(pair) => pair,
        None => OauthPkce { verifier: "", challenge: "", method: "" },
    };
    println("challenge=" + pkce.challenge);
    let config = oauth_config_new(
        &"demo-app",
        &"https://app.example.com/callback",
        &"https://provider.example.com/authorize",
        &"https://provider.example.com/token",
        &"openid profile"
    );
    println("authorize=" + oauth_authorization_url(&config, &"state-123", &pkce.challenge, &[]));
    let back = oauth_parse_redirect(
        &"https://app.example.com/callback?code=code-abc&state=state-123",
        &"state-123"
    );
    println("redirect_ok=" + to_string(back.ok) + " code=" + back.code);
    let token = oauth_parse_token_response(
        200,
        &r#"{"access_token":"at-1","token_type":"Bearer","expires_in":3600}"#
    );
    println("token_ok=" + to_string(token.ok) + " access=" + token.access_token + " expires_in="
        + to_string(token.expires_in));
    return 0;
}
```

Output:

```output
challenge=E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM
authorize=https://provider.example.com/authorize?response_type=code&client_id=demo-app&redirect_uri=https%3A%2F%2Fapp.example.com%2Fcallback&scope=openid+profile&state=state-123&code_challenge=E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM&code_challenge_method=S256
redirect_ok=true code=code-abc
token_ok=true access=at-1 expires_in=3600
```

## Types

- `struct OauthConfig`
- `struct OauthUrl`
- `struct OauthPkce`
- `struct OauthRedirect`
- `struct OauthHttpResult`
- `struct OauthToken`
- `struct OauthResult`
- `struct OauthDiscovery`
- `struct OauthUserinfo`

## Functions

44 top-level functions. Methods on the types above are documented by their declarations in `std/oauth.yev` and by `yevc doc std/oauth.yev`.

```text
fn oauth_copy(s: &String) -> String
fn oauth_config_new( client_id: &String, redirect_uri: &String, authorization_endpoint: &String, token_endpoint: &String, scope: &String ) -> OauthConfig
fn oauth_find(s: &String, needle: &String, start: Int) -> Int
fn oauth_has_control(s: &String) -> Bool
fn oauth_lower(s: &String) -> String
fn oauth_parse_uint(s: &String) -> Int
fn oauth_url_bad(error: &String) -> OauthUrl
fn oauth_is_loopback_host(host: &String) -> Bool
fn oauth_parse_url(url: &String) -> OauthUrl
fn oauth_endpoint_error(url: &String, what: &String) -> String
fn oauth_config_error(config: &OauthConfig) -> String
fn oauth_pkce_verifier_valid(verifier: &String) -> Bool
fn oauth_pkce_challenge_s256(verifier: &String) -> String
fn oauth_pkce_from_verifier(verifier: &String) -> Option<OauthPkce>
fn oauth_pkce_generate() -> Option<OauthPkce>
fn oauth_random_token() -> Option<String>
fn oauth_state_generate() -> Option<String>
fn oauth_nonce_generate() -> Option<String>
fn oauth_is_reserved_param(name: &String) -> Bool
fn oauth_authorization_url( config: &OauthConfig, state: &String, pkce_challenge: &String, extra: &List<(String, String)> ) -> String
fn oauth_redirect_bad(error: &String, description: &String) -> OauthRedirect
fn oauth_query_of(url_or_query: &String) -> String
fn oauth_parse_redirect(url_or_query: &String, expected_state: &String) -> OauthRedirect
fn oauth_http_fail(error: &String) -> OauthHttpResult
fn oauth_header_name_ok(name: &String) -> Bool
fn oauth_build_request( method: &String, parsed: &OauthUrl, headers: &List<(String, String)>, body: &String ) -> String
fn oauth_http_send( method: &String, url: &String, headers: &List<(String, String)>, body: &String ) -> OauthHttpResult
fn oauth_http_get_follow(url: &String, headers: &List<(String, String)>) -> OauthHttpResult
fn oauth_token_bad(status: Int, error: &String, description: &String) -> OauthToken
fn oauth_json_string(doc: &Json, key: &String) -> String
fn oauth_json_int(doc: &Json, key: &String) -> Int
fn oauth_parse_token_response(status: Int, body: &String) -> OauthToken
fn oauth_token_expiry(now_seconds: Int, token: &OauthToken) -> Int
fn oauth_token_expired(expires_at: Int, now_seconds: Int, skew_seconds: Int) -> Bool
fn oauth_basic_auth_header(client_id: &String, client_secret: &String) -> String
fn oauth_token_post(config: &OauthConfig, pairs: &List<(String, String)>) -> OauthToken
fn oauth_exchange_code(config: &OauthConfig, code: &String, code_verifier: &String) -> OauthToken
fn oauth_refresh_token(config: &OauthConfig, refresh_token: &String) -> OauthToken
fn oauth_client_credentials(config: &OauthConfig, scope_override: &String) -> OauthToken
fn oauth_revoke_token( config: &OauthConfig, revocation_endpoint: &String, token: &String, token_type_hint: &String ) -> OauthResult
fn oauth_discovery_bad(status: Int, error: &String) -> OauthDiscovery
fn oauth_parse_discovery(status: Int, body: &String) -> OauthDiscovery
fn oauth_discover(issuer_url: &String) -> OauthDiscovery
fn oauth_userinfo(userinfo_endpoint: &String, access_token: &String) -> OauthUserinfo
```
