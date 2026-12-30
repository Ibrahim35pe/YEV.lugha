# `std/dns_signing14.yev`

YEV standard library: DNSSEC zone signing (written in
Public name: `dns_signing` (closure70-b alias; the file
and API keep their historical `dns_signing14` names for
compatibility -- import `std/dns_signing14.yev`).
YEV) -- closure batch 14, stages 12-13.

Batch 13 (std/dns_secondary.yev) closed NOTIFY,
refresh timers, TSIG-signed answers and UPDATE
forwarding, and named one DNS remainder: DNSSEC
signing of zone data (signing-key management plus
RRSIG/NSEC generation). The validator half already
existed in std/dns.yev; this unit is the signer half,
additions only. The blocked track is untouched: no
yev.net runtime code (UTS #46 / DNSSEC in the system
resolver) and no yev.device/media.

Scope, stated plainly:
* Algorithm 15 (Ed25519, RFC 8080) keys only for
signing. That is a current RFC 8624 MUST-implement
signing algorithm; RSA/ECDSA private-key signing
is not claimed (validation of those algorithms
already exists in std/dns.yev). A key is built
from a 32-byte seed the caller supplies from its
own entropy source -- this unit never invents
randomness and never serializes the seed: the
public view of a key contains no seed bytes.
* KSK (flags 257, SEP bit) signs the DNSKEY RRset;
ZSK (flags 256) signs every other authoritative
RRset. One key may serve as both.
* DS (digest types 2 SHA-256 and 4 SHA-384; SHA-1
type 1 is refused for new DS records per RFC 8624
deprecation), CDS/CDNSKEY (RFC 8078) including
the algorithm-0 delete signalling form.
* RRSIG generation over the exact canonical signed
data the validator reconstructs (RFC 4034 5.3.2),
including wildcard label counts.
* Whole-zone signing of a Dns12Zone: apex SOA,
DNSKEY, every authoritative RRset, and a complete
NSEC chain in canonical order (RFC 4034 6.1)
covering empty non-terminals and wildcard owners.
Delegations are handled as DNSSEC requires: the
delegation NS RRset is not signed, DS at the
delegation is signed, glue below a delegation is
excluded from the signed zone, and the delegation
NSEC bitmap carries NS (+DS when present) so the
absence of DS is provable. Pre-existing DNSKEY /
RRSIG / NSEC / NSEC3 / NSEC3PARAM records in the
zone are dropped and regenerated, never signed
over. NSEC TTL is the SOA MINIMUM (RFC 4034 4.1).
* Signature validity windows and re-sign decisions,
key revocation flagging (RFC 5011 bit), and
pre-publish ZSK / double-DS KSK rollover timers
(RFC 7583) as explicit-timestamp decisions: the
caller owns the clock and the parent-zone DS
submission, this unit owns the arithmetic.
NSEC3 signing is not claimed: NSEC is the denial
mechanism generated here (the validator already
verifies both).

## Status

**(3) not yet complete in the documents' full sense** — component `dns_signing14`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/dns_signing14.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/dns_signing14.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/dns_signing14.yev (see docs/std/dns_signing14.md).
// Build and run: yevc run examples/std/dns_signing14.yev
// Expected stdout:
// dnskey_is_dnssec=true
// a_is_dnssec=false
import "../../std/dns_signing14.yev";

fn main() -> Int {
    println("dnskey_is_dnssec=" + to_string(dns14_is_dnssec_type(DNS_TYPE_DNSKEY)));
    println("a_is_dnssec=" + to_string(dns14_is_dnssec_type(1)));
    return 0;
}
```

Output:

```output
dnskey_is_dnssec=true
a_is_dnssec=false
```

## Types

- `struct Dns14Key`
- `struct Dns14SignedZone`
- `struct Dns14Rollover`
- `struct Dns17SignedData`
- `struct Dns17EcdsaKey`
- `struct Dns17RsaKey`
- `struct Dns18P384Key`

## Constants

`DNS14_ALG_ED25519`, `DNS14_FLAGS_ZSK`, `DNS14_FLAGS_KSK`, `DNS14_FLAG_REVOKED`, `DNS14_DIGEST_SHA256`, `DNS14_DIGEST_SHA384`, `DNS17_ALG_RSASHA256`, `DNS17_ALG_ECDSAP256SHA256`, `DNS18_ALG_ECDSAP384SHA384`, `DNS26_ALG_ED448`, `DNS_ALG_ED25519`, `DNS_FLAGS_ZSK`, `DNS_FLAGS_KSK`, `DNS_FLAG_REVOKED`, `DNS_DIGEST_SHA256`, `DNS_DIGEST_SHA384`, `DNS_ALG_RSASHA256`, `DNS_ALG_ECDSAP256SHA256`, `DNS_ALG_ECDSAP384SHA384`, `DNS_ALG_ED448`

## Functions

105 top-level functions. Methods on the types above are documented by their declarations in `std/dns_signing14.yev` and by `yevc doc std/dns_signing14.yev`.

```text
fn dns14_empty_record() -> DnsRawRecord
fn dns14_bad_key(error: &String) -> Dns14Key
fn dns14_dnskey_rdata(flags: Int, public_key: &String) -> String
fn dns26_dnskey_rdata_alg(flags: Int, algorithm: Int, public_key: &String) -> String
fn dns14_key_from_seed(zone: &String, seed: &String, is_ksk: Bool, ttl: Int) -> Dns14Key
fn dns14_key_revoked(key: &Dns14Key) -> Dns14Key
fn dns14_key_is_revoked(key: &Dns14Key) -> Bool
fn dns14_key_public_view(key: &Dns14Key) -> String
fn dns14_ds_record(key: &Dns14Key, digest_type: Int, ttl: Int) -> DnsRawRecord
fn dns14_cds_record(key: &Dns14Key, digest_type: Int, ttl: Int) -> DnsRawRecord
fn dns14_cdnskey_record(key: &Dns14Key) -> DnsRawRecord
fn dns14_cds_delete_record(zone: &String, ttl: Int) -> DnsRawRecord
fn dns14_cdnskey_delete_record(zone: &String, ttl: Int) -> DnsRawRecord
fn dns14_u32be(value: Int) -> String
fn dns14_rrsig_labels(owner_wire: &String) -> Int
fn dns14_rrsig_sign(rrset: &List<DnsRawRecord>, key: &Dns14Key, inception: Int, expiration: Int) -> DnsRawRecord
fn dns14_bad_signed(error: &String) -> Dns14SignedZone
fn dns14_is_dnssec_type(rtype: Int) -> Bool
fn dns14_contains_wire(wires: &List<String>, wire: &String) -> Bool
fn dns14_contains_int(values: &List<Int>, value: Int) -> Bool
fn dns14_strictly_below(child: &String, parent: &String) -> Bool
fn dns14_soa_minimum(soa: &DnsRawRecord) -> Int
fn dns14_sign_zone(zone: &Dns12Zone, ksk: &Dns14Key, zsk: &Dns14Key, inception: Int, expiration: Int) -> Dns14SignedZone
fn dns14_signature_seconds_left(expiration: Int, now: Int) -> Int
fn dns14_resign_due(expiration: Int, now: Int, margin_s: Int) -> Bool
fn dns14_inception_for(now: Int, skew_s: Int) -> Int
fn dns14_bad_rollover(error: &String) -> Dns14Rollover
fn dns14_zsk_rollover(published_at: Int, dnskey_ttl: Int, max_signed_ttl: Int) -> Dns14Rollover
fn dns14_ksk_rollover(published_at: Int, dnskey_ttl: Int, parent_ds_ttl: Int) -> Dns14Rollover
fn dns16_nsec3_hash(owner_wire: &String, salt: &String, iterations: Int) -> String
fn dns16_base32hex_encode(data: &String) -> String
fn dns16_chr(b: Int) -> String
fn dns16_nsec3param_rdata(salt: &String, iterations: Int, opt_out: Bool) -> String
fn dns16_nsec3_rdata(next_hash: &String, bitmap: &String, salt: &String, iterations: Int, opt_out: Bool) -> String
fn dns17_signed_bad() -> Dns17SignedData
fn dns17_signed_data(rrset: &List<DnsRawRecord>, zone_wire: &String, algorithm: Int, key_tag: Int, inception: Int, expiration: Int, placeholder_len: Int) -> Dns17SignedData
fn dns17_rrsig_record(rrset: &List<DnsRawRecord>, zone_wire: &String, data: &Dns17SignedData, signature: &String) -> DnsRawRecord
fn dns17_ecdsa_bad(error: &String) -> Dns17EcdsaKey
fn dns17_ecdsa_key_from_private(zone: &String, private_key: &String, is_ksk: Bool, ttl: Int) -> Dns17EcdsaKey
fn dns17_ecdsa_rrsig_sign(rrset: &List<DnsRawRecord>, key: &Dns17EcdsaKey, inception: Int, expiration: Int) -> DnsRawRecord
fn dns17_rsa_bad(error: &String) -> Dns17RsaKey
fn dns17_rsa_public_key(exponent: &String, modulus: &String) -> String
fn dns17_rsa_key_from_crt(zone: &String, modulus: &String, public_exponent: &String, p: &String, q: &String, dp: &String, dq: &String, qinv: &String, is_ksk: Bool, ttl: Int) -> Dns17RsaKey
fn dns17_rsa_rrsig_sign(rrset: &List<DnsRawRecord>, key: &Dns17RsaKey, inception: Int, expiration: Int) -> DnsRawRecord
fn dns18_p384_bad(error: &String) -> Dns18P384Key
fn dns18_p384_key_from_private(zone: &String, private_key: &String, is_ksk: Bool, ttl: Int) -> Dns18P384Key
fn dns18_p384_rrsig_sign(rrset: &List<DnsRawRecord>, key: &Dns18P384Key, inception: Int, expiration: Int) -> DnsRawRecord
fn dns18_p384_ds_record(key: &Dns18P384Key, digest_type: Int, ttl: Int) -> DnsRawRecord
fn dns19_serial_diff(a: Int, b: Int) -> Int
fn dns19_signature_window_seconds(inception: Int, expiration: Int) -> Int
fn dns19_rrsig_time_state(now: Int, inception: Int, expiration: Int) -> Int
fn dns20_rrsig_wildcard_state(owner_wire: &String, labels_field: Int) -> Int
fn dns20_wildcard_owner(owner_wire: &String, labels_field: Int) -> String
fn dns26_ed448_key_from_seed(zone: &String, seed: &String, is_ksk: Bool, ttl: Int) -> Dns14Key
fn dns26_rrsig_verify(rrset: &List<DnsRawRecord>, rrsig: &DnsRawRecord, key: &Dns14Key) -> Bool
fn dns_empty_record() -> DnsRawRecord
fn dns_bad_key(error: &String) -> Dns14Key
fn dns_dnskey_rdata(flags: Int, public_key: &String) -> String
fn dns_dnskey_rdata_alg( flags: Int, algorithm: Int, public_key: &String ) -> String
fn dns_key_from_seed( zone: &String, seed: &String, is_ksk: Bool, ttl: Int ) -> Dns14Key
fn dns_key_revoked(key: &Dns14Key) -> Dns14Key
fn dns_key_is_revoked(key: &Dns14Key) -> Bool
fn dns_key_public_view(key: &Dns14Key) -> String
fn dns_ds_record( key: &Dns14Key, digest_type: Int, ttl: Int ) -> DnsRawRecord
fn dns_cds_record( key: &Dns14Key, digest_type: Int, ttl: Int ) -> DnsRawRecord
fn dns_cdnskey_record(key: &Dns14Key) -> DnsRawRecord
fn dns_cds_delete_record(zone: &String, ttl: Int) -> DnsRawRecord
fn dns_cdnskey_delete_record(zone: &String, ttl: Int) -> DnsRawRecord
fn dns_rrsig_labels(owner_wire: &String) -> Int
fn dns_rrsig_sign( rrset: &List<DnsRawRecord>, key: &Dns14Key, inception: Int, expiration: Int ) -> DnsRawRecord
fn dns_bad_signed(error: &String) -> Dns14SignedZone
fn dns_is_dnssec_type(rtype: Int) -> Bool
fn dns_contains_wire(wires: &List<String>, wire: &String) -> Bool
fn dns_contains_int(values: &List<Int>, value: Int) -> Bool
fn dns_strictly_below(child: &String, parent: &String) -> Bool
fn dns_soa_minimum(soa: &DnsRawRecord) -> Int
fn dns_sign_zone( zone: &Dns12Zone, ksk: &Dns14Key, zsk: &Dns14Key, inception: Int, expiration: Int ) -> Dns14SignedZone
fn dns_signature_seconds_left(expiration: Int, now: Int) -> Int
fn dns_resign_due(expiration: Int, now: Int, margin_s: Int) -> Bool
fn dns_inception_for(now: Int, skew_s: Int) -> Int
fn dns_bad_rollover(error: &String) -> Dns14Rollover
fn dns_zsk_rollover( published_at: Int, dnskey_ttl: Int, max_signed_ttl: Int ) -> Dns14Rollover
fn dns_ksk_rollover( published_at: Int, dnskey_ttl: Int, parent_ds_ttl: Int ) -> Dns14Rollover
fn dns_chr(b: Int) -> String
fn dns_nsec3param_rdata( salt: &String, iterations: Int, opt_out: Bool ) -> String
fn dns_nsec3_rdata( next_hash: &String, bitmap: &String, salt: &String, iterations: Int, opt_out: Bool ) -> String
fn dns_signed_bad() -> Dns17SignedData
fn dns_rrsig_record( rrset: &List<DnsRawRecord>, zone_wire: &String, data: &Dns17SignedData, signature: &String ) -> DnsRawRecord
fn dns_ecdsa_bad(error: &String) -> Dns17EcdsaKey
fn dns_ecdsa_key_from_private( zone: &String, private_key: &String, is_ksk: Bool, ttl: Int ) -> Dns17EcdsaKey
fn dns_ecdsa_rrsig_sign( rrset: &List<DnsRawRecord>, key: &Dns17EcdsaKey, inception: Int, expiration: Int ) -> DnsRawRecord
fn dns_rsa_bad(error: &String) -> Dns17RsaKey
fn dns_rsa_public_key(exponent: &String, modulus: &String) -> String
fn dns_rsa_key_from_crt( zone: &String, modulus: &String, public_exponent: &String, p: &String, q: &String, dp: &String, dq: &String, qinv: &String, is_ksk: Bool, ttl: Int ) -> Dns17RsaKey
fn dns_rsa_rrsig_sign( rrset: &List<DnsRawRecord>, key: &Dns17RsaKey, inception: Int, expiration: Int ) -> DnsRawRecord
fn dns_p384_bad(error: &String) -> Dns18P384Key
fn dns_p384_key_from_private( zone: &String, private_key: &String, is_ksk: Bool, ttl: Int ) -> Dns18P384Key
fn dns_p384_rrsig_sign( rrset: &List<DnsRawRecord>, key: &Dns18P384Key, inception: Int, expiration: Int ) -> DnsRawRecord
fn dns_p384_ds_record( key: &Dns18P384Key, digest_type: Int, ttl: Int ) -> DnsRawRecord
fn dns_signature_window_seconds(inception: Int, expiration: Int) -> Int
fn dns_rrsig_time_state(now: Int, inception: Int, expiration: Int) -> Int
fn dns_rrsig_wildcard_state(owner_wire: &String, labels_field: Int) -> Int
fn dns_wildcard_owner(owner_wire: &String, labels_field: Int) -> String
fn dns_ed448_key_from_seed( zone: &String, seed: &String, is_ksk: Bool, ttl: Int ) -> Dns14Key
fn dns_rrsig_verify( rrset: &List<DnsRawRecord>, rrsig: &DnsRawRecord, key: &Dns14Key ) -> Bool
```
