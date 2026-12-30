# `std/dns_closure11.yev`

YEV standard library: closure batch 11 DNS remainders
(written in YEV) -- stages 10-13.

Named remainders closed here, additions only;
std/dns.yev keeps its contracts:

1. TSIG running-digest envelope (RFC 8945 section
5.3.1, multi-message TCP answers such as AXFR).
The first message is signed as a standard answer
(request MAC chained, full TSIG variables). Each
subsequent signed message's MAC covers: prior MAC
(length-prefixed) || every unsigned message since
the last TSIG, in order || the current message
without its TSIG || only the TSIG timers (48-bit
time signed + fudge). Signer and verifier state
machines enforce the RFC rules: first and last
messages signed, at most 99 unsigned intermediaries
between signed messages, non-decreasing time
signed, fudge window, MAC truncation floor. A
stream that ends on an unsigned message fails
dns11_envelope_verifier_finish -- it is never
silently accepted.

2. TKEY (RFC 2930): message build/parse for the TKEY
RR (algorithm, inception, expiration, mode, error,
key data, other data) in the additional section of
a TKEY query, mode/error registries, and the
server-side decision: BADMODE for unknown or
unsupported modes, BADTIME outside the validity
window, BADKEY for deletion of an unknown key,
assignment modes refused without an authenticated
channel (their key data is a secret in cleartext
otherwise), Diffie-Hellman mode expecting the
accompanying KEY RR, GSS-API mode ferrying opaque
tokens. Closure13 added the KEY RR codec and the
RFC 2539 DH triple; closure14 the shared-secret
derivation (Montgomery modpow, capped at 2048-bit
primes, not constant-time). The GSS-API context
itself remains the named remainder: no GSS stack
exists in std, and inventing one here would be a
fake.

3. DoH over HTTP/2 (RFC 8484 over RFC 9113). The
existing dns_resolve_doh speaks HTTP/1.1 because
std/http2.yev was a server engine when it landed;
it has a client now. dns11_doh2_resolve offers ALPN
"h2" only (mandatory certificate verification, no
HTTP/1.1 fallback), sends GET (?dns= base64url) or
POST (application/dns-message), and validates
status, Content-Type and the DNS question echo
exactly as the HTTP/1.1 path does. A cleartext h2c
variant exists for loopback testing only and
refuses non-loopback hosts by name; RFC 8484
requires HTTPS on the wire.

## Status

**(3) not yet complete in the documents' full sense** — component `dns_closure11`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/dns_closure11.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/dns_closure11.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/dns_closure11.yev (see docs/std/dns_closure11.md).
// Build and run: yevc run examples/std/dns_closure11.yev
// Expected stdout:
// u32be_len=4
import "../../std/dns_closure11.yev";

fn main() -> Int {
    println("u32be_len=" + to_string(dns11_u32be(16909060).len()));
    return 0;
}
```

Output:

```output
u32be_len=4
```

## Types

- `struct Dns11EnvelopeResult`
- `struct Dns11EnvelopeSigner`
- `struct Dns11EnvelopeVerifier`
- `struct Dns11Tkey`
- `struct Dns11TkeyDecision`
- `struct Dns11KeyRr`
- `struct Dns11DhKey`
- `struct Dns11DhSecret`
- `struct Krb26Key`
- `struct Krb26Tlv`
- `struct Krb26Field`
- `struct Krb26Principal`
- `struct Krb26Encrypted`
- `struct Krb26PaData`
- `struct Krb26Ticket`
- `struct Krb26Cred`
- `struct Krb26Error`
- `struct Krb26EtypeInfo`
- `struct Krb26ApResult`
- `struct Krb26ApRep`
- `struct Krb26GssMic`
- `struct Krb26GssUnwrap`
- `struct Krb26GssTsigResult`
- `struct Krb26TcpFrame`

## Constants

`DNS11_ENVELOPE_MAX_UNSIGNED`, `DNS11_TKEY_MODE_SERVER_ASSIGNMENT`, `DNS11_TKEY_MODE_DIFFIE_HELLMAN`, `DNS11_TKEY_MODE_GSSAPI`, `DNS11_TKEY_MODE_RESOLVER_ASSIGNMENT`, `DNS11_TKEY_MODE_KEY_DELETION`, `DNS11_TSIG_ERROR_BADSIG`, `DNS11_TSIG_ERROR_BADKEY`, `DNS11_TSIG_ERROR_BADTIME`, `DNS11_TSIG_ERROR_BADMODE`, `DNS11_TSIG_ERROR_BADNAME`, `DNS11_TSIG_ERROR_BADALG`, `DNS11_TSIG_ERROR_BADTRUNC`, `DNS11_TKEY_ACT_REJECT`, `DNS11_TKEY_ACT_EXPECT_KEY_RR`, `DNS11_TKEY_ACT_FERRY_TOKEN`, `DNS11_TKEY_ACT_INSTALL_KEY`, `DNS11_TKEY_ACT_DELETE_KEY`, `DNS11_TYPE_KEY`, `DNS11_KEY_PROTOCOL_RESERVED`, `DNS11_KEY_PROTOCOL_TLS`, `DNS11_KEY_PROTOCOL_EMAIL`, `DNS11_KEY_PROTOCOL_DNSSEC`, `DNS11_KEY_PROTOCOL_IPSEC`, `DNS11_KEY_PROTOCOL_ALL`, `DNS11_KEY_ALGORITHM_DH`, `DNS11_TKEY_ACT_DH_KEY_READY`, `KRB26_ETYPE_AES128`, `KRB26_ETYPE_AES256`, `KRB26_PA_TGS_REQ`, `KRB26_PA_ENC_TIMESTAMP`, `KRB26_PA_ETYPE_INFO2`, `KRB26_USAGE_PA_ENC_TIMESTAMP`, `KRB26_USAGE_TICKET`, `KRB26_USAGE_AS_REP`, `KRB26_USAGE_TGS_AUTHENTICATOR`, `KRB26_USAGE_TGS_REP`, `KRB26_USAGE_AP_AUTHENTICATOR`, `KRB26_USAGE_AP_REP`, `KRB26_USAGE_GSS_ACCEPTOR_SEAL`, `KRB26_USAGE_GSS_ACCEPTOR_SIGN`, `KRB26_USAGE_GSS_INITIATOR_SEAL`, `KRB26_USAGE_GSS_INITIATOR_SIGN`, `DNS_ENVELOPE_MAX_UNSIGNED`, `DNS_TKEY_MODE_SERVER_ASSIGNMENT`, `DNS_TKEY_MODE_DIFFIE_HELLMAN`, `DNS_TKEY_MODE_GSSAPI`, `DNS_TKEY_MODE_RESOLVER_ASSIGNMENT`, `DNS_TKEY_MODE_KEY_DELETION`, `DNS_TSIG_ERROR_BADSIG`, `DNS_TSIG_ERROR_BADKEY`, `DNS_TSIG_ERROR_BADTIME`, `DNS_TSIG_ERROR_BADMODE`, `DNS_TSIG_ERROR_BADNAME`, `DNS_TSIG_ERROR_BADALG`, `DNS_TSIG_ERROR_BADTRUNC`, `DNS_TKEY_ACT_REJECT`, `DNS_TKEY_ACT_EXPECT_KEY_RR`, `DNS_TKEY_ACT_FERRY_TOKEN`, `DNS_TKEY_ACT_INSTALL_KEY`, `DNS_TKEY_ACT_DELETE_KEY`, `DNS_TYPE_KEY`, `DNS_KEY_PROTOCOL_RESERVED`, `DNS_KEY_PROTOCOL_TLS`, `DNS_KEY_PROTOCOL_EMAIL`, `DNS_KEY_PROTOCOL_DNSSEC`, `DNS_KEY_PROTOCOL_IPSEC`, `DNS_KEY_PROTOCOL_ALL`, `DNS_KEY_ALGORITHM_DH`, `DNS_TKEY_ACT_DH_KEY_READY`, `KRB_ETYPE_AES128`, `KRB_ETYPE_AES256`, `KRB_PA_TGS_REQ`, `KRB_PA_ENC_TIMESTAMP`, `KRB_PA_ETYPE_INFO2`, `KRB_USAGE_PA_ENC_TIMESTAMP`, `KRB_USAGE_TICKET`, `KRB_USAGE_AS_REP`, `KRB_USAGE_TGS_AUTHENTICATOR`, `KRB_USAGE_TGS_REP`, `KRB_USAGE_AP_AUTHENTICATOR`, `KRB_USAGE_AP_REP`, `KRB_USAGE_GSS_ACCEPTOR_SEAL`, `KRB_USAGE_GSS_ACCEPTOR_SIGN`, `KRB_USAGE_GSS_INITIATOR_SEAL`, `KRB_USAGE_GSS_INITIATOR_SIGN`

## Functions

299 top-level functions. Methods on the types above are documented by their declarations in `std/dns_closure11.yev` and by `yevc doc std/dns_closure11.yev`.

```text
fn krb26_slice_boundary(data: &String, at: Int) -> Bool
fn krb26_byte_slice(data: &String, start: Int, end: Int) -> String
fn krb26_join_pieces(parts: List<String>) -> String
fn dns11_copy(s: &String) -> String
fn dns11_u32be(value: Int) -> String
fn dns11_time48be(value: Int) -> String
fn dns11_envelope_fail(code: Int, reason: &String) -> Dns11EnvelopeResult
fn dns11_append_tsig(message: &String, key_name: &String, algorithm: &String, time_signed: Int, fudge: Int, mac: &String, original_id: Int) -> String
fn dns11_envelope_mac_input(prior_mac: &String, pending: &List<String>, current_unsigned: &String, time_signed: Int, fudge: Int) -> String
fn dns11_envelope_signer_new(key_name: &String, algorithm: &String, key_material: &String) -> Dns11EnvelopeSigner
fn dns11_envelope_sign_first( signer: &mut Dns11EnvelopeSigner, message: &String, time_signed: Int, fudge: Int, request_mac: &String) -> String
fn dns11_envelope_add_unsigned( signer: &mut Dns11EnvelopeSigner, message: &String) -> String
fn dns11_envelope_must_sign( signer: &Dns11EnvelopeSigner) -> Bool
fn dns11_envelope_sign_next( signer: &mut Dns11EnvelopeSigner, message: &String, time_signed: Int, fudge: Int, final: Bool) -> String
fn dns11_envelope_verifier_new(key_name: &String, algorithm: &String, key_material: &String) -> Dns11EnvelopeVerifier
fn dns11_envelope_verify_first( verifier: &mut Dns11EnvelopeVerifier, message: &String, now: Int, request_mac: &String) -> Dns11EnvelopeResult
fn dns11_envelope_accept_unsigned( verifier: &mut Dns11EnvelopeVerifier, message: &String) -> Dns11EnvelopeResult
fn dns11_envelope_verify_next( verifier: &mut Dns11EnvelopeVerifier, message: &String, now: Int) -> Dns11EnvelopeResult
fn dns11_envelope_verifier_finish( verifier: &Dns11EnvelopeVerifier) -> Dns11EnvelopeResult
fn dns11_tkey_mode_name(mode: Int) -> String
fn dns11_extended_error_name(code: Int) -> String
fn dns11_tkey_error(message: &String) -> Dns11Tkey
fn dns11_tkey_build_query(id: Int, key_name: &String, algorithm: &String, inception: Int, expiration: Int, mode: Int, error_code: Int, key_data: &String, other: &String) -> String
fn dns11_tkey_parse(message: &String) -> Dns11Tkey
fn dns11_tkey_decide(request: &Dns11Tkey, now: Int, supported_modes: Int, key_exists: Bool, authenticated: Bool) -> Dns11TkeyDecision
fn dns11_doh2_headers(method: &String) -> List<Http2Header>
fn dns11_doh2_parse_response(status: Int, headers: &List<Http2Header>, body: &String, name: &String, qtype: Int) -> DnsRawMessage
fn dns11_doh2_request(conn: &mut Http2Conn, scheme: &String, path: &String, host_header: &String, method: &String, name: &String, qtype: Int) -> DnsRawMessage
fn dns11_doh2_resolve(dial_host: &String, port: Int, server_name: &String, ca_pem: &String, path: &String, host_header: &String, method: &String, name: &String, qtype: Int) -> DnsRawMessage
fn dns11_doh2_resolve_h2c_loopback( host: &String, port: Int, path: &String, host_header: &String, method: &String, name: &String, qtype: Int) -> DnsRawMessage
fn dns11_key_protocol_name(protocol: Int) -> String
fn dns11_key_algorithm_name(algorithm: Int) -> String
fn dns11_lower(s: &String) -> String
fn dns11_key_error(message: &String) -> Dns11KeyRr
fn dns11_key_rdata(flags: Int, protocol: Int, algorithm: Int, public_key: &String) -> String
fn dns11_key_parse_rdata(rdata: &String) -> Dns11KeyRr
fn dns11_key_build_message(id: Int, owner: &String, flags: Int, protocol: Int, algorithm: Int, public_key: &String) -> String
fn dns11_key_parse_message(message: &String) -> Dns11KeyRr
fn dns11_dh_error(message: &String) -> Dns11DhKey
fn dns11_bigint_compare(a: &String, b: &String) -> Int
fn dns11_dh_key_validate(prime: &String, generator: &String, public_value: &String) -> String
fn dns11_dh_key_encode(prime: &String, generator: &String, public_value: &String) -> String
fn dns11_dh_key_decode(public_key: &String) -> Dns11DhKey
fn dns11_tkey_dh_decide(request: &Dns11Tkey, key: &Dns11KeyRr) -> Dns11TkeyDecision
fn dns11_dh_secret_error(message: &String) -> Dns11DhSecret
fn dns11_bigint_strip(s: &String) -> String
fn dns11_bigint_minus_one(s: &String) -> String
fn dns11_mont_limbs(s: &String, n: Int) -> List<Int>
fn dns11_mont_bytes(limbs: &List<Int>, byte_len: Int) -> String
fn dns11_mont_cmp(a: &List<Int>, b: &List<Int>) -> Int
fn dns11_mont_sub(a: &mut List<Int>, b: &List<Int>) -> Unit
fn dns11_mont_double(a: &mut List<Int>, p: &List<Int>) -> Unit
fn dns11_mont_mul(a: &List<Int>, b: &List<Int>, p: &List<Int>, p_prime: Int) -> List<Int>
fn dns11_dh_modpow(prime_in: &String, base_in: &String, exponent_in: &String) -> Dns11DhSecret
fn dns11_dh_public_value(prime: &String, generator: &String, private_exponent: &String) -> Dns11DhSecret
fn dns11_dh_shared_secret(prime: &String, peer_public: &String, private_exponent: &String) -> Dns11DhSecret
fn dns11_dh_shared_from_key(key: &Dns11DhKey, private_exponent: &String) -> Dns11DhSecret
fn krb26_key_len(etype: Int) -> Int
fn krb26_key_valid(key: &Krb26Key) -> Bool
fn krb26_copy(s: &String) -> String
fn krb26_zeros(n: Int) -> String
fn krb26_xor(a: &String, b: &String) -> String
fn krb26_sha1(data: &String) -> String
fn krb26_hmac_sha1(key: &String, data: &String) -> String
fn krb26_rotate_right(data: &String, bits: Int) -> String
fn krb26_nfold(data: &String, out_len: Int) -> String
fn krb26_aes_block(key: &String, block: &String, encrypt: Bool) -> String
fn krb26_dk(key: &Krb26Key, constant: &String) -> String
fn krb26_usage_constant(usage: Int, kind: Int) -> String
fn krb26_derive(key: &Krb26Key, usage: Int, kind: Int) -> Krb26Key
fn krb26_cts_encrypt(key: &String, plaintext: &String) -> String
fn krb26_cts_decrypt(key: &String, ciphertext: &String) -> String
fn krb26_encrypt(key: &Krb26Key, usage: Int, plaintext: &String, confounder: &String) -> String
fn krb26_decrypt(key: &Krb26Key, usage: Int, ciphertext: &String) -> String
fn krb26_checksum(key: &Krb26Key, usage: Int, data: &String) -> String
fn krb26_random_confounder() -> String
fn krb26_pbkdf2_sha1(password: &String, salt: &String, iterations: Int, out_len: Int) -> String
fn krb26_string_to_key(etype: Int, password: &String, salt: &String, iterations: Int) -> Krb26Key
fn krb26_default_salt(realm: &String, components: &List<String>) -> String
fn krb26_der_len(n: Int) -> String
fn krb26_tlv(tag: Int, content: &String) -> String
fn krb26_ctx(n: Int, content: &String) -> String
fn krb26_app(n: Int, content: &String) -> String
fn krb26_seq(content: &String) -> String
fn krb26_der_int(value: Int) -> String
fn krb26_der_octet(data: &String) -> String
fn krb26_der_general_string(s: &String) -> String
fn krb26_der_flags(flags: Int) -> String
fn krb26_generalized_time(epoch: Int) -> String
fn krb26_pad(value: Int, width: Int) -> String
fn krb26_der_time(epoch: Int) -> String
fn krb26_parse_generalized_time(text: &String) -> Int
fn krb26_bad_tlv() -> Krb26Tlv
fn krb26_read_tlv(data: &String, at: Int) -> Krb26Tlv
fn krb26_ctx_field(body: &String, n: Int) -> Krb26Field
fn krb26_ctx_unwrap(body: &String, n: Int) -> Krb26Tlv
fn krb26_field_int(body: &String, n: Int) -> Int
fn krb26_field_string(body: &String, n: Int, tag: Int) -> Krb26Field
fn krb26_field_time(body: &String, n: Int) -> Int
fn krb26_field_flags(body: &String, n: Int) -> Int
fn krb26_bad_principal() -> Krb26Principal
fn krb26_bad_encrypted() -> Krb26Encrypted
fn krb26_bad_error() -> Krb26Error
fn krb26_bad_etype_info() -> Krb26EtypeInfo
fn krb26_bad_ap_rep() -> Krb26ApRep
fn krb26_bad_gss_mic() -> Krb26GssMic
fn krb26_bad_gss_unwrap() -> Krb26GssUnwrap
fn krb26_bad_gss_tsig() -> Krb26GssTsigResult
fn krb26_bad_tcp_frame() -> Krb26TcpFrame
fn krb26_principal_der(name_type: Int, components: &List<String>) -> String
fn krb26_parse_principal(body: &String, n: Int) -> Krb26Principal
fn krb26_components_equal(a: &List<String>, b: &List<String>) -> Bool
fn krb26_encrypted_data_der(etype: Int, kvno: Int, cipher: &String) -> String
fn krb26_parse_encrypted_field(body: &String, n: Int) -> Krb26Encrypted
fn krb26_encryption_key_der(key: &Krb26Key) -> String
fn krb26_parse_encryption_key(body: &String, n: Int) -> Krb26Key
fn krb26_pa_data_der(pa_type: Int, value: &String) -> String
fn krb26_parse_pa_sequence(body: &String, n: Int) -> List<Krb26PaData>
fn krb26_bad_ticket() -> Krb26Ticket
fn krb26_parse_ticket(raw: &String) -> Krb26Ticket
fn krb26_build_ticket(realm: &String, sname: &List<String>, service_key: &Krb26Key, kvno: Int, enc_part: &String, confounder: &String) -> String
fn krb26_enc_ticket_part_der(flags: Int, session: &Krb26Key, crealm: &String, cname: &List<String>, authtime: Int, starttime: Int, endtime: Int, renew_till: Int) -> String
fn krb26_bad_cred(error: &String) -> Krb26Cred
fn krb26_kdc_req_body(cname: &List<String>, realm: &String, sname: &List<String>, till: Int, nonce: Int, etypes: &List<Int>, options: Int) -> String
fn krb26_kdc_req(msg_type: Int, app_tag: Int, padata: &List<Krb26PaData>, body_der: &String) -> String
fn krb26_pa_enc_timestamp(key: &Krb26Key, epoch: Int, usec: Int, confounder: &String) -> String
fn krb26_as_req(cname: &List<String>, realm: &String, till: Int, nonce: Int, etypes: &List<Int>, padata: &List<Krb26PaData>) -> String
fn krb26_authenticator_der(crealm: &String, cname: &List<String>, checksum_type: Int, checksum: &String, cusec: Int, ctime: Int, subkey: &Krb26Key, seq_number: Int) -> String
fn krb26_ap_req(cred: &Krb26Cred, usage: Int, ctime: Int, cusec: Int, confounder: &String, mutual: Bool, subkey: &Krb26Key, seq_number: Int, gss_flags: Int) -> String
fn krb26_tgs_req(tgt: &Krb26Cred, sname: &List<String>, till: Int, nonce: Int, etypes: &List<Int>, ctime: Int, cusec: Int, confounder: &String) -> String
fn krb26_parse_error(data: &String) -> Krb26Error
fn krb26_etype_info2(padata: &List<Krb26PaData>, etype: Int) -> Krb26EtypeInfo
fn krb26_parse_kdc_rep(data: &String, key: &Krb26Key, expected_msg_type: Int, expected_nonce: Int) -> Krb26Cred
fn krb26_bad_ap(error: &String) -> Krb26ApResult
fn krb26_ap_verify(ap_req: &String, service_key: &Krb26Key, usage: Int, now: Int, skew_seconds: Int, replay: &mut List<String>) -> Krb26ApResult
fn krb26_ap_rep(session: &Krb26Key, ctime: Int, cusec: Int, subkey: &Krb26Key, seq_number: Int, confounder: &String) -> String
fn krb26_parse_ap_rep(data: &String, session: &Krb26Key) -> Krb26ApRep
fn krb26_gss_init_token(ap_req: &String) -> String
fn krb26_gss_parse_init_token(token: &String) -> String
fn krb26_gss_seq_bytes(seq: Int) -> String
fn krb26_gss_read_seq(data: &String, at: Int) -> Int
fn krb26_gss_mic(key: &Krb26Key, initiator: Bool, seq: Int, message: &String) -> String
fn krb26_gss_verify_mic(key: &Krb26Key, token: &String, message: &String, expect_acceptor: Bool) -> Krb26GssMic
fn krb26_gss_wrap(key: &Krb26Key, initiator: Bool, seq: Int, data: &String, seal: Bool, confounder: &String) -> String
fn krb26_gss_unwrap(key: &Krb26Key, token: &String, expect_acceptor: Bool) -> Krb26GssUnwrap
fn krb26_gss_tkey_query(id: Int, key_name: &String, ap_req: &String, inception: Int, expiration: Int) -> String
fn krb26_gss_tkey_response(id: Int, key_name: &String, ap_rep: &String, inception: Int, expiration: Int, error_code: Int) -> String
fn krb26_gss_tsig_sign(message: &String, key_name: &String, key: &Krb26Key, initiator: Bool, seq: Int, time_signed: Int, fudge: Int, prior_mac: &String) -> String
fn krb26_gss_tsig_verify(message: &String, key_name: &String, key: &Krb26Key, expect_acceptor: Bool, now: Int, prior_mac: &String) -> Krb26GssTsigResult
fn krb26_tcp_frame(message: &String) -> String
fn krb26_tcp_unframe(data: &String) -> Krb26TcpFrame
fn dns_copy(s: &String) -> String
fn dns_u32be(value: Int) -> String
fn dns_time48be(value: Int) -> String
fn dns_envelope_fail(code: Int, reason: &String) -> Dns11EnvelopeResult
fn dns_append_tsig( message: &String, key_name: &String, algorithm: &String, time_signed: Int, fudge: Int, mac: &String, original_id: Int ) -> String
fn dns_envelope_mac_input( prior_mac: &String, pending: &List<String>, current_unsigned: &String, time_signed: Int, fudge: Int ) -> String
fn dns_envelope_signer_new( key_name: &String, algorithm: &String, key_material: &String ) -> Dns11EnvelopeSigner
fn dns_envelope_sign_first( signer: &mut Dns11EnvelopeSigner, message: &String, time_signed: Int, fudge: Int, request_mac: &String ) -> String
fn dns_envelope_add_unsigned( signer: &mut Dns11EnvelopeSigner, message: &String ) -> String
fn dns_envelope_must_sign(signer: &Dns11EnvelopeSigner) -> Bool
fn dns_envelope_sign_next( signer: &mut Dns11EnvelopeSigner, message: &String, time_signed: Int, fudge: Int, final: Bool ) -> String
fn dns_envelope_verifier_new( key_name: &String, algorithm: &String, key_material: &String ) -> Dns11EnvelopeVerifier
fn dns_envelope_verify_first( verifier: &mut Dns11EnvelopeVerifier, message: &String, now: Int, request_mac: &String ) -> Dns11EnvelopeResult
fn dns_envelope_accept_unsigned( verifier: &mut Dns11EnvelopeVerifier, message: &String ) -> Dns11EnvelopeResult
fn dns_envelope_verify_next( verifier: &mut Dns11EnvelopeVerifier, message: &String, now: Int ) -> Dns11EnvelopeResult
fn dns_envelope_verifier_finish( verifier: &Dns11EnvelopeVerifier ) -> Dns11EnvelopeResult
fn dns_tkey_mode_name(mode: Int) -> String
fn dns_extended_error_name(code: Int) -> String
fn dns_tkey_error(message: &String) -> Dns11Tkey
fn dns_tkey_build_query( id: Int, key_name: &String, algorithm: &String, inception: Int, expiration: Int, mode: Int, error_code: Int, key_data: &String, other: &String ) -> String
fn dns_tkey_parse(message: &String) -> Dns11Tkey
fn dns_tkey_decide( request: &Dns11Tkey, now: Int, supported_modes: Int, key_exists: Bool, authenticated: Bool ) -> Dns11TkeyDecision
fn dns_doh2_headers(method: &String) -> List<Http2Header>
fn dns_doh2_parse_response( status: Int, headers: &List<Http2Header>, body: &String, name: &String, qtype: Int ) -> DnsRawMessage
fn dns_doh2_request( conn: &mut Http2Conn, scheme: &String, path: &String, host_header: &String, method: &String, name: &String, qtype: Int ) -> DnsRawMessage
fn dns_doh2_resolve( dial_host: &String, port: Int, server_name: &String, ca_pem: &String, path: &String, host_header: &String, method: &String, name: &String, qtype: Int ) -> DnsRawMessage
fn dns_doh2_resolve_h2c_loopback( host: &String, port: Int, path: &String, host_header: &String, method: &String, name: &String, qtype: Int ) -> DnsRawMessage
fn dns_key_protocol_name(protocol: Int) -> String
fn dns_key_algorithm_name(algorithm: Int) -> String
fn dns_lower(s: &String) -> String
fn dns_key_error(message: &String) -> Dns11KeyRr
fn dns_key_rdata( flags: Int, protocol: Int, algorithm: Int, public_key: &String ) -> String
fn dns_key_parse_rdata(rdata: &String) -> Dns11KeyRr
fn dns_key_build_message( id: Int, owner: &String, flags: Int, protocol: Int, algorithm: Int, public_key: &String ) -> String
fn dns_key_parse_message(message: &String) -> Dns11KeyRr
fn dns_dh_error(message: &String) -> Dns11DhKey
fn dns_bigint_compare(a: &String, b: &String) -> Int
fn dns_dh_key_validate( prime: &String, generator: &String, public_value: &String ) -> String
fn dns_dh_key_encode( prime: &String, generator: &String, public_value: &String ) -> String
fn dns_dh_key_decode(public_key: &String) -> Dns11DhKey
fn dns_tkey_dh_decide( request: &Dns11Tkey, key: &Dns11KeyRr ) -> Dns11TkeyDecision
fn dns_dh_secret_error(message: &String) -> Dns11DhSecret
fn dns_bigint_strip(s: &String) -> String
fn dns_bigint_minus_one(s: &String) -> String
fn dns_mont_limbs(s: &String, n: Int) -> List<Int>
fn dns_mont_bytes(limbs: &List<Int>, byte_len: Int) -> String
fn dns_mont_cmp(a: &List<Int>, b: &List<Int>) -> Int
fn dns_mont_sub(a: &mut List<Int>, b: &List<Int>) -> Unit
fn dns_mont_double(a: &mut List<Int>, p: &List<Int>) -> Unit
fn dns_mont_mul( a: &List<Int>, b: &List<Int>, p: &List<Int>, p_prime: Int ) -> List<Int>
fn dns_dh_modpow( prime_in: &String, base_in: &String, exponent_in: &String ) -> Dns11DhSecret
fn dns_dh_public_value( prime: &String, generator: &String, private_exponent: &String ) -> Dns11DhSecret
fn dns_dh_shared_secret( prime: &String, peer_public: &String, private_exponent: &String ) -> Dns11DhSecret
fn dns_dh_shared_from_key( key: &Dns11DhKey, private_exponent: &String ) -> Dns11DhSecret
fn krb_key_len(etype: Int) -> Int
fn krb_key_valid(key: &Krb26Key) -> Bool
fn krb_copy(s: &String) -> String
fn krb_zeros(n: Int) -> String
fn krb_xor(a: &String, b: &String) -> String
fn krb_sha1(data: &String) -> String
fn krb_hmac_sha1(key: &String, data: &String) -> String
fn krb_rotate_right(data: &String, bits: Int) -> String
fn krb_nfold(data: &String, out_len: Int) -> String
fn krb_aes_block(key: &String, block: &String, encrypt: Bool) -> String
fn krb_dk(key: &Krb26Key, constant: &String) -> String
fn krb_usage_constant(usage: Int, kind: Int) -> String
fn krb_derive(key: &Krb26Key, usage: Int, kind: Int) -> Krb26Key
fn krb_cts_encrypt(key: &String, plaintext: &String) -> String
fn krb_cts_decrypt(key: &String, ciphertext: &String) -> String
fn krb_encrypt( key: &Krb26Key, usage: Int, plaintext: &String, confounder: &String ) -> String
fn krb_decrypt(key: &Krb26Key, usage: Int, ciphertext: &String) -> String
fn krb_checksum(key: &Krb26Key, usage: Int, data: &String) -> String
fn krb_random_confounder() -> String
fn krb_pbkdf2_sha1( password: &String, salt: &String, iterations: Int, out_len: Int ) -> String
fn krb_string_to_key( etype: Int, password: &String, salt: &String, iterations: Int ) -> Krb26Key
fn krb_default_salt(realm: &String, components: &List<String>) -> String
fn krb_der_len(n: Int) -> String
fn krb_tlv(tag: Int, content: &String) -> String
fn krb_ctx(n: Int, content: &String) -> String
fn krb_app(n: Int, content: &String) -> String
fn krb_seq(content: &String) -> String
fn krb_der_int(value: Int) -> String
fn krb_der_octet(data: &String) -> String
fn krb_der_general_string(s: &String) -> String
fn krb_der_flags(flags: Int) -> String
fn krb_generalized_time(epoch: Int) -> String
fn krb_pad(value: Int, width: Int) -> String
fn krb_der_time(epoch: Int) -> String
fn krb_parse_generalized_time(text: &String) -> Int
fn krb_bad_tlv() -> Krb26Tlv
fn krb_read_tlv(data: &String, at: Int) -> Krb26Tlv
fn krb_ctx_field(body: &String, n: Int) -> Krb26Field
fn krb_ctx_unwrap(body: &String, n: Int) -> Krb26Tlv
fn krb_field_int(body: &String, n: Int) -> Int
fn krb_field_string(body: &String, n: Int, tag: Int) -> Krb26Field
fn krb_field_time(body: &String, n: Int) -> Int
fn krb_field_flags(body: &String, n: Int) -> Int
fn krb_bad_principal() -> Krb26Principal
fn krb_bad_encrypted() -> Krb26Encrypted
fn krb_bad_error() -> Krb26Error
fn krb_bad_etype_info() -> Krb26EtypeInfo
fn krb_bad_ap_rep() -> Krb26ApRep
fn krb_bad_gss_mic() -> Krb26GssMic
fn krb_bad_gss_unwrap() -> Krb26GssUnwrap
fn krb_bad_gss_tsig() -> Krb26GssTsigResult
fn krb_bad_tcp_frame() -> Krb26TcpFrame
fn krb_principal_der(name_type: Int, components: &List<String>) -> String
fn krb_parse_principal(body: &String, n: Int) -> Krb26Principal
fn krb_components_equal(a: &List<String>, b: &List<String>) -> Bool
fn krb_encrypted_data_der( etype: Int, kvno: Int, cipher: &String ) -> String
fn krb_parse_encrypted_field(body: &String, n: Int) -> Krb26Encrypted
fn krb_encryption_key_der(key: &Krb26Key) -> String
fn krb_parse_encryption_key(body: &String, n: Int) -> Krb26Key
fn krb_pa_data_der(pa_type: Int, value: &String) -> String
fn krb_parse_pa_sequence(body: &String, n: Int) -> List<Krb26PaData>
fn krb_bad_ticket() -> Krb26Ticket
fn krb_parse_ticket(raw: &String) -> Krb26Ticket
fn krb_build_ticket( realm: &String, sname: &List<String>, service_key: &Krb26Key, kvno: Int, enc_part: &String, confounder: &String ) -> String
fn krb_enc_ticket_part_der( flags: Int, session: &Krb26Key, crealm: &String, cname: &List<String>, authtime: Int, starttime: Int, endtime: Int, renew_till: Int ) -> String
fn krb_bad_cred(error: &String) -> Krb26Cred
fn krb_kdc_req_body( cname: &List<String>, realm: &String, sname: &List<String>, till: Int, nonce: Int, etypes: &List<Int>, options: Int ) -> String
fn krb_kdc_req( msg_type: Int, app_tag: Int, padata: &List<Krb26PaData>, body_der: &String ) -> String
fn krb_pa_enc_timestamp( key: &Krb26Key, epoch: Int, usec: Int, confounder: &String ) -> String
fn krb_as_req( cname: &List<String>, realm: &String, till: Int, nonce: Int, etypes: &List<Int>, padata: &List<Krb26PaData> ) -> String
fn krb_authenticator_der( crealm: &String, cname: &List<String>, checksum_type: Int, checksum: &String, cusec: Int, ctime: Int, subkey: &Krb26Key, seq_number: Int ) -> String
fn krb_ap_req( cred: &Krb26Cred, usage: Int, ctime: Int, cusec: Int, confounder: &String, mutual: Bool, subkey: &Krb26Key, seq_number: Int, gss_flags: Int ) -> String
fn krb_tgs_req( tgt: &Krb26Cred, sname: &List<String>, till: Int, nonce: Int, etypes: &List<Int>, ctime: Int, cusec: Int, confounder: &String ) -> String
fn krb_parse_error(data: &String) -> Krb26Error
fn krb_etype_info2( padata: &List<Krb26PaData>, etype: Int ) -> Krb26EtypeInfo
fn krb_parse_kdc_rep( data: &String, key: &Krb26Key, expected_msg_type: Int, expected_nonce: Int ) -> Krb26Cred
fn krb_bad_ap(error: &String) -> Krb26ApResult
fn krb_ap_verify( ap_req: &String, service_key: &Krb26Key, usage: Int, now: Int, skew_seconds: Int, replay: &mut List<String> ) -> Krb26ApResult
fn krb_ap_rep( session: &Krb26Key, ctime: Int, cusec: Int, subkey: &Krb26Key, seq_number: Int, confounder: &String ) -> String
fn krb_parse_ap_rep(data: &String, session: &Krb26Key) -> Krb26ApRep
fn krb_gss_init_token(ap_req: &String) -> String
fn krb_gss_parse_init_token(token: &String) -> String
fn krb_gss_seq_bytes(seq: Int) -> String
fn krb_gss_read_seq(data: &String, at: Int) -> Int
fn krb_gss_mic( key: &Krb26Key, initiator: Bool, seq: Int, message: &String ) -> String
fn krb_gss_verify_mic( key: &Krb26Key, token: &String, message: &String, expect_acceptor: Bool ) -> Krb26GssMic
fn krb_gss_wrap( key: &Krb26Key, initiator: Bool, seq: Int, data: &String, seal: Bool, confounder: &String ) -> String
fn krb_gss_unwrap( key: &Krb26Key, token: &String, expect_acceptor: Bool ) -> Krb26GssUnwrap
fn krb_gss_tkey_query( id: Int, key_name: &String, ap_req: &String, inception: Int, expiration: Int ) -> String
fn krb_gss_tkey_response( id: Int, key_name: &String, ap_rep: &String, inception: Int, expiration: Int, error_code: Int ) -> String
fn krb_gss_tsig_sign( message: &String, key_name: &String, key: &Krb26Key, initiator: Bool, seq: Int, time_signed: Int, fudge: Int, prior_mac: &String ) -> String
fn krb_gss_tsig_verify( message: &String, key_name: &String, key: &Krb26Key, expect_acceptor: Bool, now: Int, prior_mac: &String ) -> Krb26GssTsigResult
fn krb_tcp_frame(message: &String) -> String
fn krb_tcp_unframe(data: &String) -> Krb26TcpFrame
```
