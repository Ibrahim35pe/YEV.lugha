# `std/tls.yev`

YEV standard library: TLS 1.3 and TLS 1.2 client and
server (written in YEV), RFC 8446 + RFC 5246, over the TCP
syscalls and std/crypto.yev + std/x509.yev.

TLS 1.3 suites: TLS_AES_128_GCM_SHA256 (0x1301),
TLS_AES_256_GCM_SHA384 (0x1302),
TLS_CHACHA20_POLY1305_SHA256 (0x1303), X25519 key share,
HelloRetryRequest, KeyUpdate.
TLS 1.2 suites (ECDHE+AEAD only, no CBC/static-RSA/<1.2):
ECDHE-RSA/ECDSA-AES128-GCM-SHA256, -AES256-GCM-SHA384 and
-CHACHA20-POLY1305, plus ECDHE-PSK-AES128/256-GCM and
ECDHE-PSK-CHACHA20-POLY1305 for external PSK; groups
X25519 and secp256r1; extended master secret (RFC 7627),
secure-renegotiation indication (renegotiation itself is
refused), downgrade-sentinel checks (RFC 8446 4.1.3).
Default version range negotiates 1.3 down to 1.2;
TlsClientConfig/TlsServerConfig pin min/max version and
optionally the exact cipher-suite list.

Authentication: the client always verifies the server
chain, validity, hostname and CertificateVerify /
ServerKeyExchange signature against caller-supplied trust
anchors -- there is no skip-verify mode anywhere. Client
certificates work in both versions and directions: a
server configured with client_ca_pem requests one (and
with require_client_cert refuses absent/unverifiable
ones), verifying chain/validity/clientAuth EKU; a client
configured with client_cert_pem/client_key_pem presents
it when asked (and only when the request's CA list, if
any, names its issuer). tls_peer_identity reports the
authenticated peer leaf subject (DER, hex), or the PSK /
ticket-carried identity on resumed/PSK connections.

Resumption and PSK: TLS 1.3 PSK resumption (client
captures NewSessionTicket during tls_recv, exports an
opaque session string with tls_export_session, offers it
back via config.session with a psk_dhe_ke binder; server
issues stateless AEAD-encrypted tickets when
config.ticket_key is set and validates binder + expiry),
TLS 1.2 session tickets (RFC 5077 abbreviated handshake,
EMS-bound), and external PSK (TLS 1.3 pre_shared_key with
SHA-256 binder hash; TLS 1.2 ECDHE-PSK suites). Exported
sessions and ticket keys are credentials: store them
like private keys. Ticket-key rotation: new tickets are
sealed under config.ticket_key, previous keys in
config.ticket_keys_old still open old tickets. ALPN:
config.alpn_list offers/accepts several names (server
preference on the server side; a selection the client
did not offer is refused). SNI: the server selects a
certificate from config.sni_certs (exact name beats
single-label wildcard); require_sni_match refuses an
unmatched/absent SNI with unrecognized_name (112).
Signature schemes offered and verified: RSA-PSS and
RSA PKCS#1 with SHA-256/384/512, ECDSA P-256/P-384 with
SHA-256/384/512. ECDHE groups: x25519, secp384r1, x448,
secp256r1 (config.groups pins preference). Revocation:
CRL (crl_pem/require_crl, fail-closed) and OCSP stapling
in both versions -- the client requests status_request
by default (request_ocsp / request_ocsp_staple; either
name requests, both false disables), require_ocsp also
refuses a missing staple, a presented staple is always
verified, and must-staple certificates are enforced;
the server staples ocsp_response_hex (stage-3 name) or
ocsp_staple_hex (stage-6 name), the same DER hex value.
Closure batch 12: AIA caIssuers fetching over https
(verified against the caller's roots; the nested
handshake never fetches AIA itself, so no recursion and
no skip-verify) beside plain http, and live OCSP
fetching (tls_ocsp_fetch: SHA-256 request built by
std/x509.yev, POSTed to the responder URI, response
validated like a staple).
No 0-RTT (early data is never sent or accepted), no
post-handshake auth.
tcp_connect resolves hostnames (own resolver on x86-64,
getaddrinfo on AArch64) and dials IPv4/IPv6; the TLS
server name is separate (SNI + hostname). Live TLS proof
so far is loopback-only (see docs/TLS.md).
The connection handle is TlsClient on both sides.

Verified in tests/tls/ against openssl s_server/s_client
and Python ssl in both directions, forced versions and
suites, mTLS and resumption cases (scripts/check_tls.py,
check_tls_server.py, check_tls12.py). See docs/TLS.md
for completion criteria, classification and limits.

## Status

**(3) not yet complete in the documents' full sense** — component `tls`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/tls.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/tls.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/tls.yev (see docs/std/tls.md).
// Build and run: yevc run examples/std/tls.yev
// Expected stdout:
// sha384_suite=true
// hash_len=32
import "../../std/tls.yev";

fn main() -> Int {
    println("sha384_suite=" + to_string(tls_suite_is_sha384(4866)));
    println("hash_len=" + to_string(tls_hash_len(4865)));
    return 0;
}
```

Output:

```output
sha384_suite=true
hash_len=32
```

## Types

- `struct TlsKeys`
- `struct TlsClient`
- `struct TlsClientConfig`
- `struct TlsSniCert`
- `struct TlsServerConfig`
- `struct TlsRecord`
- `struct TlsPlaintext`
- `struct Tls12KeyBlock`
- `struct TlsEcdheKey`
- `struct TlsSession`
- `struct TlsTicket`
- `struct TlsTransport`
- `struct TlsHelloParams`
- `struct TlsServerHello`
- `struct TlsFlight`
- `struct TlsExtensionsResult`
- `struct TlsCertificateMessage`
- `struct TlsCertRequest`
- `struct TlsPlainHandshake`
- `struct Tls12Reader`
- `struct TlsClientHandshake`
- `struct TlsHttpFetch`
- `struct TlsClientHello`
- `struct TlsServerCredentials`
- `struct TlsSessionCacheEntry`
- `struct TlsSelection`
- `struct TlsServerHandshake`
- `struct TlsServer`

## Constants

`TLS_MAX_PLAINTEXT`, `TLS_MAX_RECORD`, `TLS_SUITE_AES128_GCM`, `TLS_SUITE_AES256_GCM`, `TLS_SUITE_CHACHA20_POLY1305`, `TLS12_ECDHE_ECDSA_AES128_GCM`, `TLS12_ECDHE_ECDSA_AES256_GCM`, `TLS12_ECDHE_RSA_AES128_GCM`, `TLS12_ECDHE_RSA_AES256_GCM`, `TLS12_ECDHE_RSA_CHACHA20`, `TLS12_ECDHE_ECDSA_CHACHA20`, `TLS12_ECDHE_PSK_CHACHA20`, `TLS12_ECDHE_PSK_AES128_GCM`, `TLS12_ECDHE_PSK_AES256_GCM`, `TLS_VERSION_12`, `TLS_VERSION_13`

## Functions

186 top-level functions. Methods on the types above are documented by their declarations in `std/tls.yev` and by `yevc doc std/tls.yev`.

```text
fn tls_client_config(ca_pem: &String, alpn: &String) -> TlsClientConfig
fn tls_server_config(cert_chain_pem: &String, private_key_pem: &String, alpn: &String) -> TlsServerConfig
fn tls_client_wants_ocsp(config: &TlsClientConfig) -> Bool
fn tls_server_ocsp_hex(config: &TlsServerConfig) -> String
fn tls_push_u16(out: &mut List<Int>, value: Int) -> Unit
fn tls_push_u24(out: &mut List<Int>, value: Int) -> Unit
fn tls_push_bytes(out: &mut List<Int>, bytes: &List<Int>) -> Unit
fn tls_u16_at(bytes: &List<Int>, at: Int) -> Int
fn tls_u24_at(bytes: &List<Int>, at: Int) -> Int
fn tls_suite_is_sha384(suite: Int) -> Bool
fn tls_hash_len(suite: Int) -> Int
fn tls_transcript_hash(suite: Int, data: &List<Int>) -> List<Int>
fn tls_hkdf_extract(suite: Int, salt: &List<Int>, ikm: &List<Int>) -> List<Int>
fn tls_expand_label(secret: &List<Int>, label: &String, context: &List<Int>, length: Int, suite: Int) -> List<Int>
fn tls_derive_secret(secret: &List<Int>, label: &String, transcript_hash: &List<Int>, suite: Int) -> List<Int>
fn tls_suite_is_aes128(suite: Int) -> Bool
fn tls_suite_is_aes256(suite: Int) -> Bool
fn tls_suite_is_chacha(suite: Int) -> Bool
fn tls_suite_is_tls13(suite: Int) -> Bool
fn tls_suite_is_tls12(suite: Int) -> Bool
fn tls_suite_supported(suite: Int) -> Bool
fn tls12_suite_auth(suite: Int) -> Int
fn tls_suite_key_len(suite: Int) -> Int
fn tls_suite_name(suite: Int) -> String
fn tls_traffic_keys(secret: &List<Int>, suite: Int) -> TlsKeys
fn tls_aead_encrypt(keys: &TlsKeys, nonce: &List<Int>, plaintext: &List<Int>, aad: &List<Int>) -> List<Int>
fn tls_aead_decrypt(keys: &TlsKeys, nonce: &List<Int>, ciphertext: &List<Int>, aad: &List<Int>) -> Option<List<Int>>
fn tls_record_nonce(iv: &List<Int>, seq: Int) -> List<Int>
fn tls_encrypt_record(keys: &TlsKeys, seq: Int, content_type: Int, plaintext: &List<Int>) -> List<Int>
fn tls_decrypt_record(keys: &TlsKeys, seq: Int, header: &List<Int>, payload: &List<Int>) -> Option<TlsPlaintext>
fn tls12_record_aad(seq: Int, content_type: Int, plaintext_len: Int) -> List<Int>
fn tls12_encrypt_record(keys: &TlsKeys, seq: Int, content_type: Int, plaintext: &List<Int>) -> List<Int>
fn tls12_decrypt_record(keys: &TlsKeys, seq: Int, content_type: Int, payload: &List<Int>) -> Option<List<Int>>
fn tls12_prf(suite: Int, secret: &List<Int>, label: &String, seed: &List<Int>, length: Int) -> List<Int>
fn tls12_finished_data(suite: Int, master: &List<Int>, is_client: Bool, transcript: &List<Int>) -> List<Int>
fn tls12_finished_message(suite: Int, master: &List<Int>, is_client: Bool, transcript: &List<Int>) -> List<Int>
fn tls12_key_block(suite: Int, master: &List<Int>, client_random: &List<Int>, server_random: &List<Int>) -> Tls12KeyBlock
fn tls_group_share_len(group: Int) -> Int
fn tls_groups_effective(groups: &List<Int>) -> List<Int>
fn tls_ecdhe_generate(group: Int) -> TlsEcdheKey
fn tls_ecdhe_shared(key: &TlsEcdheKey, peer_public: &List<Int>) -> Option<List<Int>>
fn tls_scheme_hash_id(scheme: Int) -> Int
fn tls_pick_sig_scheme(key_kind: Int, offered: &List<Int>, pss_only: Bool) -> Int
fn tls_pick_sig_scheme12(key_kind: Int, offered: &List<Int>) -> Int
fn tls_der_sequence(body: &List<Int>) -> List<Int>
fn tls_ecdsa_der(sig: &EcdsaSignature) -> List<Int>
fn tls_sign_digitally(key: &X509PrivateKey, message: &List<Int>, wanted_scheme: Int) -> Option<List<Int>>
fn tls_verify_digitally(body: &List<Int>, leaf: &X509Certificate, message: &List<Int>) -> String
fn tls_push_u32(out: &mut List<Int>, value: Int) -> Unit
fn tls_u32_at(bytes: &List<Int>, at: Int) -> Int
fn tls_push_lp(out: &mut List<Int>, bytes: &List<Int>) -> Unit
fn tls_bad_session(problem: &String) -> TlsSession
fn tls_session_encode(session: &TlsSession) -> String
fn tls_session_decode(text: &String) -> TlsSession
fn tls_bad_ticket(problem: &String) -> TlsTicket
fn tls_ticket_key_bytes(ticket_key: &String) -> List<Int>
fn tls_ticket_seal(ticket_key: &String, ticket: &TlsTicket) -> Option<List<Int>>
fn tls_ticket_open(ticket_key: &String, sealed: &List<Int>) -> TlsTicket
fn tls_psk_key(config_identity: &String, config_key_hex: &String) -> Option<List<Int>>
fn tls_config_versions_ok(min_version: Int, max_version: Int) -> Bool
fn tls_suites_for(min_version: Int, max_version: Int, pinned: &List<Int>, with_psk: Bool) -> List<Int>
fn tls_suite_in(suites: &List<Int>, suite: Int) -> Bool
fn tls_int_in(values: &List<Int>, value: Int) -> Bool
fn tls_clone_ints(values: &List<Int>) -> List<Int>
fn tls_clone_chain(chain: &List<List<Int>>) -> List<List<Int>>
fn tls_clone_ticket(ticket: &TlsTicket) -> TlsTicket
fn tls_transport_read_exact(transport: &mut TlsTransport, count: Int) -> Option<List<Int>>
fn tls_transport_read_record(transport: &mut TlsTransport) -> Option<TlsRecord>
fn tls_transport_send(transport: &mut TlsTransport, bytes: &List<Int>) -> Bool
fn tls_send_plaintext_record(transport: &mut TlsTransport, record_type: Int, payload: &List<Int>) -> Bool
fn tls_send_alert(transport: &mut TlsTransport, code: Int) -> Unit
fn tls_alert_name(code: Int) -> String
fn tls_is_ipv4_literal(name: &String) -> Bool
fn tls_psk_binder(psk: &List<Int>, suite: Int, is_resumption: Bool, transcript_prefix: &List<Int>, partial_hello: &List<Int>) -> List<Int>
fn tls_build_client_hello(params: &TlsHelloParams) -> List<Int>
fn tls_patch_psk_age(message: &List<Int>, binder_len: Int, age: Int) -> List<Int>
fn tls_patch_binder(message: &List<Int>, binder: &List<Int>) -> List<Int>
fn tls_partial_hello(message: &List<Int>, binder_len: Int) -> List<Int>
fn tls_bad_server_hello(problem: &String) -> TlsServerHello
fn tls_parse_server_hello(message: &List<Int>, session_id: &List<Int>, offered_suites: &List<Int>, min_version: Int, max_version: Int, offered_groups: &List<Int>) -> TlsServerHello
fn tls_read_flight(transport: &mut TlsTransport, keys: &TlsKeys, seq: Int, stream: &List<Int>, wanted: Int) -> TlsFlight
fn tls_parse_encrypted_extensions(message: &List<Int>, offered_alpn: &List<String>) -> TlsExtensionsResult
fn tls_parse_certificate_message(message: &List<Int>) -> Option<List<X509Certificate>>
fn tls12_parse_certificate_message(message: &List<Int>) -> Option<List<X509Certificate>>
fn tls_parse_certificate_message_staple(message: &List<Int>) -> TlsCertificateMessage
fn tls_build_certificate_message(chain_der: &List<List<Int>>, version: Int) -> List<Int>
fn tls_build_certificate_message_staple(chain_der: &List<List<Int>>, version: Int, staple: &List<Int>) -> List<Int>
fn tls_bad_cert_request(problem: &String) -> TlsCertRequest
fn tls_parse_cert_request(message: &List<Int>, version: Int) -> TlsCertRequest
fn tls_build_cert_request(ca_names: &List<List<Int>>, version: Int) -> List<Int>
fn tls_cert_request_accepts(request: &TlsCertRequest, chain: &List<X509Certificate>) -> Bool
fn tls_verify_certificate_verify(message: &List<Int>, leaf: &X509Certificate, transcript_hash: &List<Int>, is_client: Bool) -> String
fn tls_finished_verify_data(secret: &List<Int>, transcript_hash: &List<Int>, suite: Int) -> List<Int>
fn tls_read_plaintext_handshake(transport: &mut TlsTransport) -> TlsPlainHandshake
fn tls12_read_message(reader: &mut Tls12Reader) -> List<Int>
fn tls_send_plain_record(transport: &mut TlsTransport, record_type: Int, payload: &List<Int>, minor: Int) -> Bool
fn tls_empty_credentials() -> TlsServerCredentials
fn tls_chain_issuer(chain: &List<X509Certificate>, roots: &List<X509Certificate>, index: Int) -> X509Certificate
fn tls_http_fetch_clone(result: &TlsHttpFetch) -> TlsHttpFetch
fn tls_http_fetch_bad(reason: &String) -> TlsHttpFetch
fn tls_parse_fetch_uri(uri: &String) -> (String, String, Int, String)
fn tls_http_dechunk(body: &String) -> (String, Bool)
fn tls_http_parse_response(response: &String) -> (TlsHttpFetch, String)
fn tls_http_response_complete(response: &String) -> Bool
fn tls_http_fetch(uri: &String, method: &String, body: &String, content_type: &String, accept: &String, ca_pem: &String) -> TlsHttpFetch
fn tls_roots_to_pem(roots: &List<X509Certificate>) -> String
fn tls_fetch_aia_certificates_with_roots(uri: &String, ca_pem: &String) -> List<X509Certificate>
fn tls_fetch_aia_certificates(uri: &String) -> List<X509Certificate>
fn tls_ocsp_fetch_der(uri: &String, request_der: &List<Int>, ca_pem: &String) -> List<Int>
fn tls_ocsp_fetch(uri: &String, leaf: &X509Certificate, issuer: &X509Certificate, nonce: &List<Int>, ca_pem: &String, now_epoch: Int) -> X509OcspResult
fn tls_verify_chain_full(chain: &List<X509Certificate>, roots: &List<X509Certificate>, hostname: &String, now_epoch: Int, purpose: Int, crl_pem: &String, require_crl: Bool, staple: &List<Int>, fetch_aia: Bool, require_ocsp: Bool) -> String
fn tls_connect(host: &String, port: Int, server_name: &String, ca_pem: &String, alpn: &String) -> Result<TlsClient, String>
fn tls_connect_config(host: &String, port: Int, server_name: &String, config: &TlsClientConfig) -> Result<TlsClient, String>
fn tls_connect_config_on_fd(fd: Int, server_name: &String, config: &TlsClientConfig) -> Result<TlsClient, String>
fn tls_connect_config_inner(host: &String, port: Int, server_name: &String, config: &TlsClientConfig, preset_fd: Int) -> Result<TlsClient, String>
fn tls13_client_finish(hs: &TlsClientHandshake) -> Result<TlsClient, String>
fn tls12_client_finish(hs: &TlsClientHandshake) -> Result<TlsClient, String>
fn tls_last_error(client: &TlsClient) -> String
fn tls_is_closed(client: &TlsClient) -> Bool
fn tls_is_server(client: &TlsClient) -> Bool
fn tls_negotiated_alpn(client: &TlsClient) -> String
fn tls_negotiated_suite(client: &TlsClient) -> Int
fn tls_negotiated_suite_name(client: &TlsClient) -> String
fn tls_version(client: &TlsClient) -> Int
fn tls_version_name(client: &TlsClient) -> String
fn tls_resumed(client: &TlsClient) -> Bool
fn tls_peer_identity(client: &TlsClient) -> String
fn tls_peer_certificate_hex(client: &TlsClient) -> String
fn tls_channel_binding_end_point(client: &TlsClient) -> String
fn tls_export_session(client: &TlsClient) -> String
fn tls_clone_keys(keys: &TlsKeys) -> TlsKeys
fn tls_send_keys(client: &TlsClient) -> TlsKeys
fn tls_recv_keys(client: &TlsClient) -> TlsKeys
fn tls_send_seq(client: &TlsClient) -> Int
fn tls_recv_seq(client: &TlsClient) -> Int
fn tls_bump_send_seq(client: &mut TlsClient) -> Unit
fn tls_bump_recv_seq(client: &mut TlsClient) -> Unit
fn tls_rotate_send_keys(client: &mut TlsClient) -> Unit
fn tls_rotate_recv_keys(client: &mut TlsClient) -> Unit
fn tls_send_record(client: &mut TlsClient, content_type: Int, data: &List<Int>) -> Bool
fn tls_send(client: &mut TlsClient, data: &String) -> Bool
fn tls_key_update(client: &mut TlsClient, request_peer: Bool) -> Bool
fn tls_recv(client: &mut TlsClient) -> String
fn tls12_recv_record(client: &mut TlsClient, record: &TlsRecord, transport: &mut TlsTransport) -> String
fn tls_handle_post_handshake(client: &mut TlsClient, data: &List<Int>, transport: &mut TlsTransport) -> String
fn tls_close(client: &mut TlsClient) -> Unit
fn tls_bad_client_hello(problem: &String, alert: Int) -> TlsClientHello
fn tls_parse_client_hello(message: &List<Int>) -> TlsClientHello
fn tls_choose_suite(suites: &List<Int>, allowed: &List<Int>) -> Int
fn tls_build_server_hello(random: &List<Int>, session_id: &List<Int>, suite: Int, public_key: &List<Int>, is_retry: Bool, cookie: &List<Int>, psk_index: Int, group: Int) -> List<Int>
fn tls12_build_server_hello(random: &List<Int>, session_id: &List<Int>, suite: Int, alpn: &String, has_sni: Bool, ems: Bool, ticket_ext: Bool, status_request: Bool) -> List<Int>
fn tls_der_integer(value: &List<Int>) -> List<Int>
fn tls_sign_certificate_verify(key: &X509PrivateKey, transcript_hash: &List<Int>, is_client: Bool, wanted_scheme: Int) -> Option<List<Int>>
fn tls_key_matches_leaf(key: &X509PrivateKey, leaf: &X509Certificate) -> Bool
fn tls_bad_credentials(problem: &String) -> TlsServerCredentials
fn tls_load_server_credentials(cert_chain_pem: &String, private_key_pem: &String) -> TlsServerCredentials
fn tls_load_server_credentials_pass(cert_chain_pem: &String, private_key_pem: &String, passphrase: &String) -> TlsServerCredentials
fn tls_hello_share(hello: &TlsClientHello, group: Int) -> List<Int>
fn tls_select_group(config_groups: &List<Int>, hello: &TlsClientHello) -> Int
fn tls_bad_selection(problem: &String, alert: Int) -> TlsSelection
fn tls_clone_strings(values: &List<String>) -> List<String>
fn tls_alpn_effective(alpn: &String, alpn_list: &List<String>) -> List<String>
fn tls_alpn_in(list: &List<String>, name: &String) -> Bool
fn tls_alpn_select_list(server_list: &List<String>, offered: &List<String>) -> String
fn tls_alpn_mismatch_list(server_list: &List<String>, offered: &List<String>) -> Bool
fn tls_alpn_select(config_alpn: &String, offered: &List<String>) -> String
fn tls_alpn_mismatch(config_alpn: &String, offered: &List<String>) -> Bool
fn tls_ticket_open_any(config: &TlsServerConfig, identity: &List<Int>) -> TlsTicket
fn tls_lower_ascii(text: &String) -> String
fn tls_sni_name_matches(pattern: &String, server_name: &String) -> Bool
fn tls_sni_select(config: &TlsServerConfig, server_name: &String) -> Int
fn tls_select_handshake(config: &TlsServerConfig, credentials: &TlsServerCredentials, has_credentials: Bool, psk_key: &List<Int>, hello: &TlsClientHello, session_cache: &List<TlsSessionCacheEntry>) -> TlsSelection
fn tls_accept(fd: Int, cert_chain_pem: &String, private_key_pem: &String, alpn: &String) -> Result<TlsClient, String>
fn tls_accept_port(port: Int, cert_chain_pem: &String, private_key_pem: &String, alpn: &String) -> Result<TlsClient, String>
fn tls_validate_server_config(config: &TlsServerConfig) -> String
fn tls_accept_port_config(port: Int, config: &TlsServerConfig) -> Result<TlsClient, String>
fn tls_server_new(config: &TlsServerConfig) -> TlsServer
fn tls_server_accept(server: &mut TlsServer, fd: Int) -> Result<TlsClient, String>
fn tls_server_accept_port(server: &mut TlsServer, port: Int) -> Result<TlsClient, String>
fn tls_accept_config(fd: Int, config: &TlsServerConfig) -> Result<TlsClient, String>
fn tls_accept_internal(fd: Int, config: &TlsServerConfig, session_cache: &mut List<TlsSessionCacheEntry>) -> Result<TlsClient, String>
fn tls13_server_finish(hs: &TlsServerHandshake) -> Result<TlsClient, String>
fn tls12_server_finish(hs: &TlsServerHandshake, session_cache: &mut List<TlsSessionCacheEntry>) -> Result<TlsClient, String>
fn tls12_seal_ticket(hs: &TlsServerHandshake, suite: Int, master: &List<Int>, peer_identity: &String, ems: Bool) -> List<Int>
fn tls12_nst_message(ticket: &List<Int>, lifetime: Int) -> List<Int>
fn tls12_read_client_finished(reader: &mut Tls12Reader, suite: Int, master: &List<Int>, transcript: &List<Int>) -> String
```
