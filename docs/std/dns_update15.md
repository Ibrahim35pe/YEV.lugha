# `std/dns_update15.yev`

YEV standard library: TSIG/TKEY-authenticated DNS
Public name: `dns_update` (closure70-b alias; the file
and API keep their historical `dns_update15` names for
compatibility -- import `std/dns_update15.yev`).
UPDATE (written in YEV) -- closure batch 15 track D,
stages 12-13.

The pieces existed separately: TSIG sign/verify and
the running-digest envelope (std/dns.yev,
std/dns_closure11.yev), TKEY build/parse/decision
and DH shared-secret derivation
(std/dns_closure11.yev), and an authoritative zone
applying UPDATEs behind a caller-supplied
`authorized` boolean (std/dns_authoritative.yev).
The named remainder was TSIG/TKEY *for UPDATE*:
nobody owned the key ring, the per-key authorization
scope, the signed error responses, or the TKEY key
lifecycle feeding the UPDATE gate. This unit owns
exactly that, additions only:

1. A key ring with scoped keys. Each key names its
zone, the subtree it may touch ("" = whole zone),
the record types it may write (empty = ordinary
types; SOA/NS/DNSKEY/DS/RRSIG/NSEC/TKEY/TSIG/OPT
always need an explicit listing), whether it may
delete, its validity window and its source
(static configuration or TKEY-negotiated). Weak
TSIG algorithms (hmac-md5/sha1/sha224) are refused
at install time unless the policy explicitly
allows them; secrets shorter than 16 bytes are
refused. A key never authorizes outside its
subtree, and prerequisites are scoped too -- a
key cannot even probe existence outside its
subtree through a prerequisite.

2. dns15_apply_signed_update is the whole gate in
one step: locate the TSIG, find the key (unknown
or revoked key -> BADKEY, unsigned TSIG error
response with empty MAC, as RFC 8945 5.2
requires -- there is no key to sign with),
verify MAC and time (BADSIG/BADALG/BADTRUNC and
BADTIME answered with a signed TSIG error
response chaining the request MAC; BADTIME
carries the server time in Other Data), check
the key window and the ACL scope (REFUSED,
signed), then apply through
dns12_zone_apply_update and sign the response
chaining the request MAC. An unsigned UPDATE
under a require-TSIG policy is REFUSED and
changes nothing. The zone is mutated only after
every check passes.

3. TKEY lifecycle into the same ring: server- and
resolver-assignment install the negotiated secret
(only over an authenticated channel, per the
existing decision), Diffie-Hellman mode derives
the shared secret from the accompanying KEY RR
and the caller's private exponent and installs
it (leading zero bytes stripped, fixed-width
padding is a wire concern, not key material),
key-deletion revokes the named key, and expired
keys are pruned. An installed key immediately
authorizes UPDATEs under its scope; a deleted or
expired key answers BADKEY. GSS-API mode remains
token ferrying only -- no GSS stack exists in
std and none is faked here.

The blocked track is untouched: no yev.net runtime
code and no yev.device/media.

## Status

**(3) not yet complete in the documents' full sense** — component `dns_update15`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/dns_update15.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/dns_update15.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/dns_update15.yev (see docs/std/dns_update15.md).
// Build and run: yevc run examples/std/dns_update15.yev
// Expected stdout:
// sha1_weak=true
// sha256_weak=false
import "../../std/dns_update15.yev";

fn main() -> Int {
    println("sha1_weak=" + to_string(dns15_algorithm_weak(&"hmac-sha1")));
    println("sha256_weak=" + to_string(dns15_algorithm_weak(&"hmac-sha256")));
    return 0;
}
```

Output:

```output
sha1_weak=true
sha256_weak=false
```

## Types

- `struct Dns15UpdateKey`
- `struct Dns15UpdatePolicy`
- `struct Dns15UpdateResult`
- `struct Dns15TkeyResult`
- `struct Dns17GssToken`

## Constants

`DNS15_KEY_STATIC`, `DNS15_KEY_TKEY`, `DNS17_GSS_MECH_KERBEROS5`, `DNS17_GSS_MECH_SPNEGO`, `DNS_KEY_STATIC`, `DNS_KEY_TKEY`, `DNS_GSS_MECH_KERBEROS5`, `DNS_GSS_MECH_SPNEGO`

## Functions

55 top-level functions. Methods on the types above are documented by their declarations in `std/dns_update15.yev` and by `yevc doc std/dns_update15.yev`.

```text
fn dns15_copy(s: &String) -> String
fn dns15_policy_new(require_tsig: Bool, allow_weak_algorithms: Bool) -> Dns15UpdatePolicy
fn dns15_algorithm_weak(algorithm: &String) -> Bool
fn dns15_name_in_zone(name: &String, zone: &String) -> Bool
fn dns15_clone_key(key: &Dns15UpdateKey) -> Dns15UpdateKey
fn dns15_policy_add_key(policy: &mut Dns15UpdatePolicy, key: &Dns15UpdateKey) -> String
fn dns15_policy_find(policy: &Dns15UpdatePolicy, key_name: &String) -> Int
fn dns15_policy_revoke(policy: &mut Dns15UpdatePolicy, key_name: &String) -> Bool
fn dns15_policy_prune(policy: &mut Dns15UpdatePolicy, now: Int) -> Int
fn dns15_type_is_sensitive(rtype: Int) -> Bool
fn dns15_key_may_write(key: &Dns15UpdateKey, zone_name: &String, record_name: &String, rtype: Int, is_delete: Bool) -> Bool
fn dns15_key_authorizes_update(key: &Dns15UpdateKey, update: &DnsUpdateMessage) -> String
fn dns15_append_tsig_error(message: &String, key_name: &String, algorithm: &String, time_signed: Int, fudge: Int, mac: &String, original_id: Int, tsig_error: Int, other: &String) -> String
fn dns15_time48(value: Int) -> String
fn dns15_result(zone: &Dns12Zone, response: &String, rcode: Int, tsig_error: Int, applied: Bool, changed: Bool, key_name: &String, reason: &String) -> Dns15UpdateResult
fn dns15_signed_error(zone: &Dns12Zone, unsigned_message: &String, key: &Dns15UpdateKey, tsig_error: Int, other: &String, now: Int, request_mac: &String, reason: &String) -> Dns15UpdateResult
fn dns15_apply_signed_update(zone: &mut Dns12Zone, policy: &Dns15UpdatePolicy, message: &String, now: Int) -> Dns15UpdateResult
fn dns15_tkey_response(request: &String, tkey: &Dns11Tkey, error_code: Int, key_data: &String) -> String
fn dns15_install_tkey_key(policy: &mut Dns15UpdatePolicy, tkey: &Dns11Tkey, secret: &String, zone_name: &String, subtree: &String, allowed_types: &List<Int>, can_delete: Bool) -> String
fn dns15_tkey_handle(policy: &mut Dns15UpdatePolicy, message: &String, now: Int, supported_modes: Int, authenticated: Bool, zone_name: &String, subtree: &String, allowed_types: &List<Int>, can_delete: Bool) -> Dns15TkeyResult
fn dns15_tkey_dh_install(policy: &mut Dns15UpdatePolicy, message: &String, now: Int, private_exponent: &String, zone_name: &String, subtree: &String, allowed_types: &List<Int>, can_delete: Bool) -> Dns15TkeyResult
fn dns17_der_length(len: Int) -> String
fn dns17_gss_mech_oid(mech: Int) -> String
fn dns17_gss_token_wrap(mech: Int, token: &String) -> String
fn dns17_gss_bad(error: &String) -> Dns17GssToken
fn dns17_der_length_at(data: &String, at: Int) -> Int
fn dns17_der_length_size(data: &String, at: Int) -> Int
fn dns17_gss_token_unwrap(data: &String) -> Dns17GssToken
fn dns_policy_new( require_tsig: Bool, allow_weak_algorithms: Bool ) -> Dns15UpdatePolicy
fn dns_algorithm_weak(algorithm: &String) -> Bool
fn dns_name_in_zone(name: &String, zone: &String) -> Bool
fn dns_clone_key(key: &Dns15UpdateKey) -> Dns15UpdateKey
fn dns_policy_add_key( policy: &mut Dns15UpdatePolicy, key: &Dns15UpdateKey ) -> String
fn dns_policy_find(policy: &Dns15UpdatePolicy, key_name: &String) -> Int
fn dns_policy_revoke( policy: &mut Dns15UpdatePolicy, key_name: &String ) -> Bool
fn dns_policy_prune(policy: &mut Dns15UpdatePolicy, now: Int) -> Int
fn dns_type_is_sensitive(rtype: Int) -> Bool
fn dns_key_may_write( key: &Dns15UpdateKey, zone_name: &String, record_name: &String, rtype: Int, is_delete: Bool ) -> Bool
fn dns_key_authorizes_update( key: &Dns15UpdateKey, update: &DnsUpdateMessage ) -> String
fn dns_append_tsig_error( message: &String, key_name: &String, algorithm: &String, time_signed: Int, fudge: Int, mac: &String, original_id: Int, tsig_error: Int, other: &String ) -> String
fn dns_time48(value: Int) -> String
fn dns_result( zone: &Dns12Zone, response: &String, rcode: Int, tsig_error: Int, applied: Bool, changed: Bool, key_name: &String, reason: &String ) -> Dns15UpdateResult
fn dns_signed_error( zone: &Dns12Zone, unsigned_message: &String, key: &Dns15UpdateKey, tsig_error: Int, other: &String, now: Int, request_mac: &String, reason: &String ) -> Dns15UpdateResult
fn dns_apply_signed_update( zone: &mut Dns12Zone, policy: &Dns15UpdatePolicy, message: &String, now: Int ) -> Dns15UpdateResult
fn dns_tkey_response( request: &String, tkey: &Dns11Tkey, error_code: Int, key_data: &String ) -> String
fn dns_install_tkey_key( policy: &mut Dns15UpdatePolicy, tkey: &Dns11Tkey, secret: &String, zone_name: &String, subtree: &String, allowed_types: &List<Int>, can_delete: Bool ) -> String
fn dns_tkey_handle( policy: &mut Dns15UpdatePolicy, message: &String, now: Int, supported_modes: Int, authenticated: Bool, zone_name: &String, subtree: &String, allowed_types: &List<Int>, can_delete: Bool ) -> Dns15TkeyResult
fn dns_tkey_dh_install( policy: &mut Dns15UpdatePolicy, message: &String, now: Int, private_exponent: &String, zone_name: &String, subtree: &String, allowed_types: &List<Int>, can_delete: Bool ) -> Dns15TkeyResult
fn dns_der_length(len: Int) -> String
fn dns_gss_mech_oid(mech: Int) -> String
fn dns_gss_token_wrap(mech: Int, token: &String) -> String
fn dns_gss_bad(error: &String) -> Dns17GssToken
fn dns_der_length_at(data: &String, at: Int) -> Int
fn dns_der_length_size(data: &String, at: Int) -> Int
fn dns_gss_token_unwrap(data: &String) -> Dns17GssToken
```
