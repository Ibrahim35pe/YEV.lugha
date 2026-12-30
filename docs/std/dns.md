# `std/dns.yev`

YEV DNS engine (written in YEV): real DNS wire format
(RFC 1035) -- query building, response parsing with name
compression, and a working resolver.

Transport is DNS-over-TCP (RFC 1035 4.2.2, two-byte length
prefix): the runtime has TCP syscalls but no UDP, so there is
no UDP path here and none is faked. TCP also means truncated
(TC) answers are not a concern. The resolver address must be
"localhost" or a dotted IPv4 literal -- tcp_connect's limit,
and the reason this unit exists: resolve a name here, then
connect to the A record it returns.

Parsed records: A (dotted quad), AAAA (RFC 5952 text with ::
compression and dotted IPv4-mapped form), CNAME/NS/PTR
(name), MX (preference + name), TXT (character-strings
concatenated), SOA (mname, rname and the five counters as
text), SRV (priority, weight, port, target as text), CAA,
DS, DNSKEY, RRSIG, NSEC, SVCB/HTTPS (priority + target +
parameter hex), and EDNS OPT (surfaced on DnsMessage). Any
other type is returned as hex of its raw RDATA so nothing is
silently dropped. Names use RFC 1035 presentation escaping
(\. \\ \DDD) like dnspython, so a label containing a dot
or non-printable bytes cannot masquerade as more labels.

This is the yev.net resolveHost surface (spec 20.7) plus the
wire codec under it.

Wave 11 adds, in the marked section at the end of this file:
a raw/canonical record layer, DNSSEC validation (DS/DNSKEY/
RRSIG chain, NSEC/NSEC3 denial; algorithms 5, 7, 8, 10, 13,
14, 15 -- see dns_dnssec_algorithm_supported), DoT
(RFC 7858, ALPN "dot", mandatory certificate verification
via std/tls.yev), DoH (RFC 8484 GET and POST over
HTTP/1.1 + TLS, mandatory verification), a policy resolver
(timeouts, retry with exponential backoff and jitter,
multi-server failover, search domains with ndots), AXFR,
a response builder and one-shot servers, and structured
SVCB/EDNS-option/NSEC-bitmap decoding. The UDP transport
and the tcp/udp timeout calls sit between the
WAVE11-RUNTIME markers: they need the runtime builtins
udp_bind/udp_connect/udp_send/udp_send_to/udp_recv/
udp_recv_from/udp_peer_host/udp_peer_port/udp_close/
udp_local_port/tcp_set_timeout/udp_set_timeout, which land
in a parallel runtime track; everything outside the markers
compiles and is tested without them. Honest limits are
enumerated in docs/deepen11-dns.md (classification PARTIAL:
no Ed448/GOST/DSA, no mDNS/DNS-SD, no TSIG, no iterative
recursion from the root, no platform resolver integration).
Wave 12 adds Ed448 verification (algorithm 16, SHAKE256),
TSIG sign/verify (RFC 8945, hmac-md5/sha1/sha224/256/384/
512, response and multi-message chaining via prior MAC),
the DoQ message layer (RFC 9250 framing/validation; no
QUIC transport in std yet), and mDNS/DNS-SD (RFC 6762/
6763 codec, probing, known-answer suppression, unicast
.local resolution; multicast needs runtime socket
options). See docs/deepen12-regexdns.md.

## Status

**(3) not yet complete in the documents' full sense** — component `dns`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/dns.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/dns.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/dns.yev (see docs/std/dns.md).
// Build and run: yevc run examples/std/dns.yev
// Expected stdout:
// valid=true
// invalid=false
// query_len=29
import "../../std/dns.yev";

fn main() -> Int {
    println("valid=" + to_string(dns_validate_name(&"example.com")));
    println("invalid=" + to_string(dns_validate_name(&"-bad-.com")));
    println("query_len=" + to_string(dns_build_query(4660, &"example.com", 1).len()));
    return 0;
}
```

Output:

```output
valid=true
invalid=false
query_len=29
```

## Types

- `struct DnsNameResult`
- `struct DnsRecord`
- `struct DnsMessage`
- `struct DnsSection`
- `struct DnsCacheEntry`
- `struct DnsCache`
- `struct DnsLabels`
- `struct DnsEdnsOption`
- `struct DnsRawRecord`
- `struct DnsRawMessage`
- `struct DnsRawSection`
- `struct DnsEdnsOptionsResult`
- `struct DnsDs`
- `struct DnsDnskey`
- `struct DnsRrsig`
- `struct DnsNsec`
- `struct DnsNsec3`
- `struct DnsSvcParam`
- `struct DnsSvcb`
- `struct DnsEcs`
- `struct DnsEcPoint`
- `struct DnsEdPoint`
- `struct DnsEdDecoded`
- `struct DnsSecResult`
- `struct DnsRrsetBundle`
- `struct DnsDenialResult`
- `struct DnsValidatedNsecs`
- `struct DnsValidatedNsec3s`
- `struct DnsExchange`
- `struct DnsResolverConfig`
- `struct DnsAxfrResult`
- `struct DnsTrustAnchor`
- `struct DnsValidatedResult`
- `struct DnsKeySetResult`
- `struct DnsEd448Point`
- `struct DnsEd448Decoded`
- `struct DnsTsigInfo`
- `struct DnsTsigResult`
- `struct DnsDoqStream`
- `struct DnsDoqClient`
- `struct DnsDoqServeResult`
- `struct DnsMdnsResult`
- `struct DnsMdnsSocket`
- `struct DnsMdnsQueryResult`
- `struct DnsMdnsServeStats`
- `struct DnsMdnsCacheEntry`
- `struct DnsMdnsCache`
- `struct DnsIxfrResult`
- `struct DnsUpdateOp`
- `struct DnsUpdateMessage`
- `struct DnsEde`
- `struct DnsRrlBucket`

## Constants

`DNS_TYPE_A`, `DNS_TYPE_NS`, `DNS_TYPE_CNAME`, `DNS_TYPE_SOA`, `DNS_TYPE_PTR`, `DNS_TYPE_MX`, `DNS_TYPE_TXT`, `DNS_TYPE_AAAA`, `DNS_TYPE_SRV`, `DNS_TYPE_OPT`, `DNS_TYPE_DS`, `DNS_TYPE_RRSIG`, `DNS_TYPE_NSEC`, `DNS_TYPE_DNSKEY`, `DNS_TYPE_SVCB`, `DNS_TYPE_HTTPS`, `DNS_TYPE_CAA`, `DNS_CLASS_IN`, `DNS_MAX_MESSAGE`, `DNS_TYPE_NAPTR`, `DNS_TYPE_KX`, `DNS_TYPE_CERT`, `DNS_TYPE_DNAME`, `DNS_TYPE_APL`, `DNS_TYPE_SSHFP`, `DNS_TYPE_IPSECKEY`, `DNS_TYPE_NSEC3`, `DNS_TYPE_NSEC3PARAM`, `DNS_TYPE_TLSA`, `DNS_TYPE_SMIMEA`, `DNS_TYPE_HIP`, `DNS_TYPE_CDS`, `DNS_TYPE_CDNSKEY`, `DNS_TYPE_OPENPGPKEY`, `DNS_TYPE_CSYNC`, `DNS_TYPE_ZONEMD`, `DNS_TYPE_EUI48`, `DNS_TYPE_EUI64`, `DNS_TYPE_TKEY`, `DNS_TYPE_TSIG`, `DNS_TYPE_IXFR`, `DNS_TYPE_AXFR`, `DNS_TYPE_ANY`, `DNS_TYPE_URI`, `DNS_CLASS_CH`, `DNS_CLASS_HS`, `DNS_CLASS_NONE`, `DNS_CLASS_ANY`, `DNSSEC_SECURE`, `DNSSEC_BOGUS`, `DNSSEC_INSECURE`, `DNSSEC_INDETERMINATE`, `DNS_DOQ_PORT`, `DNS_MDNS_PORT`, `DNS_OPCODE_UPDATE`, `DNS_UPDATE_ADD`, `DNS_UPDATE_DELETE_RRSET`, `DNS_UPDATE_DELETE_RR`, `DNS_UPDATE_DELETE_ALL`

## Functions

318 top-level functions. Methods on the types above are documented by their declarations in `std/dns.yev` and by `yevc doc std/dns.yev`.

```text
fn dns_slice_boundary(data: &String, at: Int) -> Bool
fn dns_byte_slice(data: &String, start: Int, end: Int) -> String
fn dns_join_pieces(parts: &List<String>) -> String
fn dns_u16be(value: Int) -> String
fn dns_read_u16(msg: &String, offset: Int) -> Int
fn dns_read_u32(msg: &String, offset: Int) -> Int
fn dns_validate_name(name: &String) -> Bool
fn dns_encode_name(name: &String) -> String
fn dns_build_query_flags(id: Int, name: &String, qtype: Int, rd: Bool) -> String
fn dns_build_query(id: Int, name: &String, qtype: Int) -> String
fn dns_name_error(message: &String) -> DnsNameResult
fn dns_escape_label(label: &String) -> String
fn dns_parse_name(msg: &String, offset: Int) -> DnsNameResult
fn dns_message_error(message: &String) -> DnsMessage
fn dns_hex(data: &String) -> String
fn dns_hex_group(value: Int) -> String
fn dns_format_aaaa(rdata: &String) -> String
fn dns_uncompressed_name_end(msg: &String, offset: Int, end: Int) -> Int
fn dns_uncompressed_name_exact(msg: &String, offset: Int, end: Int) -> Bool
fn dns_format_rdata(msg: &String, rtype: Int, offset: Int, rdlen: Int) -> DnsNameResult
fn dns_parse_section(msg: &String, offset: Int, count: Int) -> DnsSection
fn dns_parse_message(msg: &String) -> DnsMessage
fn dns_rcode_name(rcode: Int) -> String
fn dns_type_name(rtype: Int) -> String
fn dns_first_a(message: &DnsMessage) -> String
fn dns_resolve(server: &String, port: Int, name: &String, qtype: Int, id: Int) -> DnsMessage
fn dns_resolve_a(server: &String, name: &String) -> List<String>
fn dns_names_equal(a: &String, b: &String) -> Bool
fn dns_build_query_ex(id: Int, name: &String, qtype: Int, rd: Bool, cd: Bool, edns_bufsize: Int, do_bit: Bool) -> String
fn dns_reverse_name_ipv4(ip: &String) -> String
fn dns_answers_of_type(message: &DnsMessage, rtype: Int) -> List<String>
fn dns_resolve_a_chase(server: &String, port: Int, name: &String) -> List<String>
fn dns_parse_resolv_conf(content: &String) -> List<String>
fn dns_parse_resolv_search(content: &String) -> List<String>
fn dns_resolv_conf_values(content: &String, keyword: &String) -> List<String>
fn dns_system_servers() -> List<String>
fn dns_cache_new() -> DnsCache
fn dns_cache_put(cache: &mut DnsCache, name: &String, rtype: Int, answers: &List<String>, ttl_seconds: Int, now_ms: Int) -> Unit
fn dns_cache_get(cache: &DnsCache, name: &String, rtype: Int, now_ms: Int) -> Option<List<String>>
fn dns_type_from_name(name: &String) -> Int
fn dns_lower_bytes(data: &String) -> String
fn dns_copy_str(s: &String) -> String
fn dns_clone_ints(values: &List<Int>) -> List<Int>
fn dns_clone_labels(labels: &List<String>) -> List<String>
fn dns_labels_error(message: &String) -> DnsLabels
fn dns_decode_labels(msg: &String, offset: Int, allow_pointers: Bool) -> DnsLabels
fn dns_labels_canonical_wire(labels: &List<String>) -> String
fn dns_labels_presentation(labels: &List<String>) -> String
fn dns_canonical_wire(name: &String) -> String
fn dns_wire_labels(wire: &String) -> List<String>
fn dns_wire_label_count(wire: &String) -> Int
fn dns_wire_presentation(wire: &String) -> String
fn dns_wire_parent(wire: &String) -> String
fn dns_wire_suffix(wire: &String, count: Int) -> String
fn dns_wire_is_subdomain(child: &String, parent: &String) -> Bool
fn dns_wire_compare(a: &String, b: &String) -> Int
fn dns_bytes_compare(a: &String, b: &String) -> Int
fn dns_canon_name_at(msg: &String, pos: Int, end: Int, allow_pointers: Bool) -> DnsNameResult
fn dns_canonical_rdata(msg: &String, rtype: Int, offset: Int, rdlen: Int, allow_pointers: Bool) -> DnsNameResult
fn dns_raw_message_error(message: &String) -> DnsRawMessage
fn dns_clone_raw_record(record: &DnsRawRecord) -> DnsRawRecord
fn dns_parse_raw_section(msg: &String, offset: Int, count: Int) -> DnsRawSection
fn dns_parse_edns_options(data: &String) -> DnsEdnsOptionsResult
fn dns_edns_option_name(code: Int) -> String
fn dns_parse_message_raw(msg: &String) -> DnsRawMessage
fn dns_raw_records_of_type(records: &List<DnsRawRecord>, rtype: Int) -> List<DnsRawRecord>
fn dns_parse_type_bitmap(data: &String) -> List<Int>
fn dns_bitmap_has(types: &List<Int>, rtype: Int) -> Bool
fn dns_build_type_bitmap(types: &List<Int>) -> String
fn dns_parse_ds(record: &DnsRawRecord) -> DnsDs
fn dns_key_tag(rdata: &String) -> Int
fn dns_parse_dnskey(record: &DnsRawRecord) -> DnsDnskey
fn dns_parse_rrsig(record: &DnsRawRecord) -> DnsRrsig
fn dns_parse_nsec(record: &DnsRawRecord) -> DnsNsec
fn dns_parse_nsec3(record: &DnsRawRecord) -> DnsNsec3
fn dns_svc_param_name(key: Int) -> String
fn dns_svc_param_text(key: Int, value: &String) -> String
fn dns_parse_svcb(record: &DnsRawRecord) -> DnsSvcb
fn dns_svcb_param(svcb: &DnsSvcb, key: Int) -> Option<DnsSvcParam>
fn dns_edns_options_wire(options: &List<DnsEdnsOption>) -> String
fn dns_build_query_edns(id: Int, name: &String, qtype: Int, rd: Bool, cd: Bool, bufsize: Int, do_bit: Bool, options: &List<DnsEdnsOption>) -> String
fn dns_edns_option_nsid() -> DnsEdnsOption
fn dns_edns_option_padding(length: Int) -> DnsEdnsOption
fn dns_edns_option_cookie(client_cookie: &String, server_cookie: &String) -> DnsEdnsOption
fn dns_edns_option_ecs(family: Int, source_prefix: Int, scope_prefix: Int, address: &String) -> DnsEdnsOption
fn dns_parse_ecs(option: &DnsEdnsOption) -> DnsEcs
fn dns_ipv4_bytes(ip: &String) -> String
fn dns_hex_value(b: Int) -> Int
fn dns_ipv6_bytes(text: &String) -> String
fn dns_ipv6_groups(text: &String) -> List<Int>
fn dns_rdata_a(ip: &String) -> String
fn dns_rdata_aaaa(ip: &String) -> String
fn dns_rdata_name(name: &String) -> String
fn dns_rdata_mx(preference: Int, name: &String) -> String
fn dns_rdata_srv(priority: Int, weight: Int, port: Int, target: &String) -> String
fn dns_rdata_txt(strings: &List<String>) -> String
fn dns_rdata_soa(mname: &String, rname: &String, serial: Int, refresh: Int, retry: Int, expire: Int, minimum: Int) -> String
fn dns_rdata_caa(flags: Int, tag: &String, value: &String) -> String
fn dns_make_record(name: &String, rtype: Int, ttl: Int, rdata: &String) -> DnsRawRecord
fn dns_record_wire(record: &DnsRawRecord) -> String
fn dns_build_message(id: Int, flags: Int, question_name: &String, question_type: Int, question_class: Int, answers: &List<DnsRawRecord>, authorities: &List<DnsRawRecord>, additionals: &List<DnsRawRecord>) -> String
fn dns_build_response(query: &String, rcode: Int, authoritative: Bool, recursion_available: Bool, answers: &List<DnsRawRecord>, authorities: &List<DnsRawRecord>, additionals: &List<DnsRawRecord>, max_len: Int) -> String
fn dns_build_error_response(query: &String, rcode: Int) -> String
fn dns_dnssec_algorithm_supported(algorithm: Int) -> Bool
fn dns_dnssec_algorithm_name(algorithm: Int) -> String
fn dns_digest_name(digest_type: Int) -> String
fn dns_ds_digest(digest_type: Int, data: &String) -> String
fn dns_ds_digest_hex(owner_wire: &String, dnskey_rdata: &String, digest_type: Int) -> String
fn dns_ds_matches_dnskey(ds_record: &DnsRawRecord, dnskey_record: &DnsRawRecord) -> Bool
fn dns_bn_of(data: &String) -> List<Int>
fn dns_bn_hex(hex: &String) -> List<Int>
fn dns_rsa_verify(algorithm: Int, public_key: &String, message: &String, signature: &String) -> Bool
fn dns_p384_p() -> List<Int>
fn dns_p384_n() -> List<Int>
fn dns_ec_infinity() -> DnsEcPoint
fn dns_ec_clone(point: &DnsEcPoint) -> DnsEcPoint
fn dns_ec_double(point: &DnsEcPoint, p: &List<Int>) -> DnsEcPoint
fn dns_ec_add(a: &DnsEcPoint, b: &DnsEcPoint, p: &List<Int>) -> DnsEcPoint
fn dns_ec_scalar_mul(scalar: &List<Int>, point: &DnsEcPoint, p: &List<Int>) -> DnsEcPoint
fn dns_ecdsa_p384_verify(public_key: &String, message: &String, signature: &String) -> Bool
fn dns_fe_small(value: Int) -> List<Int>
fn dns_fe_neg(a: &List<Int>) -> List<Int>
fn dns_fe_equal(a: &List<Int>, b: &List<Int>) -> Bool
fn dns_fe_pow(base: &List<Int>, exponent_hex: &String) -> List<Int>
fn dns_ed_d() -> List<Int>
fn dns_ed_clone(point: &DnsEdPoint) -> DnsEdPoint
fn dns_ed_identity() -> DnsEdPoint
fn dns_ed_add(a: &DnsEdPoint, b: &DnsEdPoint) -> DnsEdPoint
fn dns_ed_scalar_mul(scalar: &List<Int>, point: &DnsEdPoint) -> DnsEdPoint
fn dns_ed_decode(encoded: &String) -> DnsEdDecoded
fn dns_ed_is_identity(point: &DnsEdPoint) -> Bool
fn dns_ed_small_order(point: &DnsEdPoint) -> Bool
fn dns_ed25519_verify(public_key: &String, message: &String, signature: &String) -> Bool
fn dns_reverse_bytes(data: &String) -> String
fn dns_dnssec_verify_signature(algorithm: Int, public_key: &String, message: &String, signature: &String) -> Bool
fn dns_sec_result(outcome: &String, reason: &String) -> DnsSecResult
fn dns_now_epoch() -> Int
fn dns_serial_diff(a: Int, b: Int) -> Int
fn dns_rrsig_time_valid(rrsig: &DnsRrsig, now: Int) -> Bool
fn dns_signed_data(rrset: &List<DnsRawRecord>, rrsig_record: &DnsRawRecord) -> String
fn dns_validate_rrset(rrset: &List<DnsRawRecord>, rrsigs: &List<DnsRawRecord>, dnskeys: &List<DnsRawRecord>, now: Int) -> DnsSecResult
fn dns_rrset_bundle(records: &List<DnsRawRecord>, owner_wire: &String, rtype: Int) -> DnsRrsetBundle
fn dns_clone_records(records: &List<DnsRawRecord>) -> List<DnsRawRecord>
fn dns_concat_records(a: &List<DnsRawRecord>, b: &List<DnsRawRecord>) -> List<DnsRawRecord>
fn dns_denial_result(outcome: &String, reason: &String, proof: &String) -> DnsDenialResult
fn dns_nsec_covers(owner_wire: &String, next_wire: &String, name_wire: &String) -> Bool
fn dns_validated_nsecs(authority: &List<DnsRawRecord>, dnskeys: &List<DnsRawRecord>, zone_wire: &String, now: Int) -> DnsValidatedNsecs
fn dns_validate_nsec_denial(authority: &List<DnsRawRecord>, dnskeys: &List<DnsRawRecord>, zone_wire: &String, qname_wire: &String, qtype: Int, rcode: Int, now: Int) -> DnsDenialResult
fn dns_base32hex_encode(data: &String) -> String
fn dns_base32hex_decode(text: &String) -> String
fn dns_nsec3_hash(name_wire: &String, salt: &String, iterations: Int) -> String
fn dns_validated_nsec3s(authority: &List<DnsRawRecord>, dnskeys: &List<DnsRawRecord>, zone_wire: &String, now: Int) -> DnsValidatedNsec3s
fn dns_nsec3_owner_hash(record: &DnsRawRecord, zone_wire: &String) -> String
fn dns_hash_covers(owner_hash: &String, next_hash: &String, hash: &String) -> Bool
fn dns_validate_nsec3_denial(authority: &List<DnsRawRecord>, dnskeys: &List<DnsRawRecord>, zone_wire: &String, qname_wire: &String, qtype: Int, rcode: Int, now: Int) -> DnsDenialResult
fn dns_validate_denial(authority: &List<DnsRawRecord>, dnskeys: &List<DnsRawRecord>, zone_wire: &String, qname_wire: &String, qtype: Int, rcode: Int, now: Int) -> DnsDenialResult
fn dns_random_id() -> Int
fn dns_tcp_exchange(server: &String, port: Int, query: &String) -> DnsExchange
fn dns_response_mismatch(message: &DnsRawMessage, id: Int, name: &String, qtype: Int, check_id: Bool) -> String
fn dns_resolve_tcp_ex(server: &String, port: Int, name: &String, qtype: Int, rd: Bool, cd: Bool, do_bit: Bool) -> DnsRawMessage
fn dns_resolver_config(servers: &List<String>) -> DnsResolverConfig
fn dns_candidate_names(name: &String, search_domains: &List<String>, ndots: Int) -> List<String>
fn dns_backoff_ms(attempt: Int, base_ms: Int, max_ms: Int, jitter_ms: Int, jitter_sample: Int) -> Int
fn dns_jitter_sample() -> Int
fn dns_resolve_policy_tcp(config: &DnsResolverConfig, name: &String, qtype: Int) -> DnsRawMessage
fn dns_resolve_dot(dial_host: &String, port: Int, server_name: &String, ca_pem: &String, name: &String, qtype: Int) -> DnsRawMessage
fn dns_doh_get_path(path: &String, query: &String) -> String
fn dns_doh_build_request(method: &String, path: &String, host_header: &String, query: &String) -> String
fn dns_doh_parse_response(raw: &String, name: &String, qtype: Int) -> DnsRawMessage
fn dns_resolve_doh(dial_host: &String, port: Int, server_name: &String, ca_pem: &String, path: &String, host_header: &String, method: &String, name: &String, qtype: Int) -> DnsRawMessage
fn dns_axfr(server: &String, port: Int, zone: &String) -> DnsAxfrResult
fn dns_serve_once_tcp(port: Int, handler: fn(String) -> String) -> Bool
fn dns_clone_edns_options(options: &List<DnsEdnsOption>) -> List<DnsEdnsOption>
fn dns_clone_raw_message(message: &DnsRawMessage) -> DnsRawMessage
fn dns_validated_result(outcome: &String, reason: &String, message: &DnsRawMessage, chain: &List<String>) -> DnsValidatedResult
fn dns_fetch_validated_keys(server: &String, port: Int, zone: &String, trusted_ds: &List<DnsRawRecord>, trusted_keys: &List<DnsRawRecord>, now: Int) -> DnsKeySetResult
fn dns_validate_wildcard_proof(authority: &List<DnsRawRecord>, dnskeys: &List<DnsRawRecord>, zone_wire: &String, qname_wire: &String, now: Int) -> DnsSecResult
fn dns_resolve_validated_tcp(server: &String, port: Int, name: &String, qtype: Int, anchor: &DnsTrustAnchor, now: Int) -> DnsValidatedResult
fn dns_resolve_validated_depth(server: &String, port: Int, name: &String, qtype: Int, anchor: &DnsTrustAnchor, now: Int, depth: Int) -> DnsValidatedResult
fn dns_lookup_records(server: &String, port: Int, name: &String, qtype: Int) -> List<DnsRawRecord>
fn dns_lookup_host(server: &String, port: Int, name: &String) -> List<String>
fn dns_resolve_host(name: &String) -> List<String>
fn dns_lookup_text(server: &String, port: Int, name: &String, qtype: Int) -> List<String>
fn dns_lookup_addr(server: &String, port: Int, ip: &String) -> List<String>
fn dns_lookup_svcb(server: &String, port: Int, name: &String, qtype: Int) -> List<DnsSvcb>
fn dns_keccak_rotl(x: Int, n: Int) -> Int
fn dns_keccak_f1600(state: &mut List<Int>) -> Unit
fn dns_shake256(data: &String, out_len: Int) -> String
fn dns448_p() -> List<Int>
fn dns448_order() -> List<Int>
fn dns448_fe_mul(a: &List<Int>, b: &List<Int>) -> List<Int>
fn dns448_fe_add(a: &List<Int>, b: &List<Int>) -> List<Int>
fn dns448_fe_sub(a: &List<Int>, b: &List<Int>) -> List<Int>
fn dns448_fe_neg(a: &List<Int>) -> List<Int>
fn dns448_fe_equal(a: &List<Int>, b: &List<Int>) -> Bool
fn dns448_fe_pow(base: &List<Int>, exponent: &List<Int>) -> List<Int>
fn dns448_identity() -> DnsEd448Point
fn dns448_clone(point: &DnsEd448Point) -> DnsEd448Point
fn dns448_add(a: &DnsEd448Point, b: &DnsEd448Point) -> DnsEd448Point
fn dns448_scalar_mul(scalar: &List<Int>, point: &DnsEd448Point) -> DnsEd448Point
fn dns448_decode(encoded: &String) -> DnsEd448Decoded
fn dns448_is_identity(point: &DnsEd448Point) -> Bool
fn dns448_small_order(point: &DnsEd448Point) -> Bool
fn dns448_le_to_bn(data: &String) -> List<Int>
fn dns_ed448_verify(public_key: &String, message: &String, signature: &String) -> Bool
fn dns_md5_rotl(x: Int, n: Int) -> Int
fn dns_md5_digest(data: &String) -> String
fn dns_digest_by_name(algorithm: &String, data: &String) -> String
fn dns_tsig_algorithm_base(algorithm: &String) -> String
fn dns_tsig_algorithm_supported(algorithm: &String) -> Bool
fn dns_hmac_digest(algorithm: &String, key: &String, data: &String) -> String
fn dns_tsig_info_error(message: &String) -> DnsTsigInfo
fn dns_tsig_parse(msg: &String) -> DnsTsigInfo
fn dns_tsig_variables(key_name: &String, algorithm: &String, time_signed: Int, fudge: Int, tsig_error: Int, other: &String) -> String
fn dns_tsig_mac_input(unsigned_message: &String, key_name: &String, algorithm: &String, time_signed: Int, fudge: Int, tsig_error: Int, other: &String, prior_mac: &String) -> String
fn dns_tsig_sign_ex(message: &String, key_name: &String, algorithm: &String, secret: &String, time_signed: Int, fudge: Int, original_id: Int, tsig_error: Int, other: &String, prior_mac: &String) -> String
fn dns_tsig_sign(message: &String, key_name: &String, algorithm: &String, secret: &String, time_signed: Int, fudge: Int, prior_mac: &String) -> String
fn dns_tsig_error_name(code: Int) -> String
fn dns_tsig_result(info: &DnsTsigInfo, ok: Bool, mac_valid: Bool, error_code: Int, reason: &String) -> DnsTsigResult
fn dns_tsig_verify(message: &String, key_name: &String, secret: &String, now: Int, prior_mac: &String) -> DnsTsigResult
fn dns_doq_alpn() -> String
fn dns_doq_error_name(code: Int) -> String
fn dns_doq_encode(message: &String) -> String
fn dns_doq_build_query(name: &String, qtype: Int, do_bit: Bool, pad_to: Int) -> String
fn dns_clone_strings(values: &List<String>) -> List<String>
fn dns_doq_decode_stream(data: &String) -> DnsDoqStream
fn dns_doq_validate_response(query: &String, response: &String) -> String
fn dns_mdns_multicast_ipv4() -> String
fn dns_mdns_multicast_ipv6() -> String
fn dns_mdns_is_local(name: &String) -> Bool
fn dns_mdns_build_query(name: &String, qtype: Int, unicast_response: Bool) -> String
fn dns_mdns_build_query_multi(names: &List<String>, qtypes: &List<Int>, unicast_response: &List<Bool>) -> String
fn dns_mdns_record_cache_flush(record: &DnsRawRecord, flush: Bool) -> DnsRawRecord
fn dns_mdns_record_is_cache_flush( record: &DnsRawRecord) -> Bool
fn dns_mdns_build_response( answers: &List<DnsRawRecord>, additionals: &List<DnsRawRecord>) -> String
fn dns_mdns_filter_known( records: &List<DnsRawRecord>, known: &List<DnsRawRecord>) -> List<DnsRawRecord>
fn dns_mdns_build_probe( name: &String, qtype: Int, proposed: &List<DnsRawRecord>) -> String
fn dns_mdns_record_compare(a: &DnsRawRecord, b: &DnsRawRecord) -> Int
fn dns_mdns_probe_wins(ours: &List<DnsRawRecord>, theirs: &List<DnsRawRecord>) -> Bool
fn dns_mdns_service_name(instance: &String, service: &String, domain: &String) -> String
fn dns_mdns_enumeration_name(domain: &String) -> String
fn dns_mdns_resolve_unicast(server: &String, port: Int, name: &String, qtype: Int, timeout_ms: Int) -> DnsRawMessage
fn dns_mdns_answer_query(query: &String, records: &List<DnsRawRecord>) -> String
fn dns_mdns_serve_once_udp(port: Int, records: &List<DnsRawRecord>) -> Bool
fn dns_rt_udp_bind(port: Int) -> Int
fn dns_rt_udp_connect(fd: Int, host: &String, port: Int) -> Bool
fn dns_rt_udp_send(fd: Int, data: &String) -> Bool
fn dns_rt_udp_send_to(fd: Int, host: &String, port: Int, data: &String) -> Bool
fn dns_rt_udp_recv(fd: Int) -> String
fn dns_rt_udp_recv_from(fd: Int) -> String
fn dns_rt_udp_peer_host(fd: Int) -> String
fn dns_rt_udp_peer_port(fd: Int) -> Int
fn dns_rt_udp_close(fd: Int) -> Bool
fn dns_rt_udp_local_port(fd: Int) -> Int
fn dns_rt_tcp_set_timeout(fd: Int, ms: Int) -> Bool
fn dns_rt_udp_set_timeout(fd: Int, ms: Int) -> Bool
fn dns_resolve_udp(server: &String, port: Int, name: &String, qtype: Int, timeout_ms: Int, do_bit: Bool) -> DnsRawMessage
fn dns_resolve_udp_tcp(server: &String, port: Int, name: &String, qtype: Int, timeout_ms: Int, do_bit: Bool) -> DnsRawMessage
fn dns_resolve_policy(config: &DnsResolverConfig, name: &String, qtype: Int) -> DnsRawMessage
fn dns_tcp_exchange_timeout(server: &String, port: Int, query: &String, timeout_ms: Int) -> DnsExchange
fn dns_resolve_tcp_timeout(server: &String, port: Int, name: &String, qtype: Int, timeout_ms: Int) -> DnsRawMessage
fn dns_serve_once_udp(port: Int, handler: fn(String) -> String) -> Bool
fn dns_doq_connect(host: &String, port: Int, server_name: &String, ca_pem: &String, timeout_ms: Int) -> Result<DnsDoqClient, String>
fn dns_doq_close(client: &mut DnsDoqClient) -> Unit
fn dns_doq_query(client: &mut DnsDoqClient, name: &String, qtype: Int, do_bit: Bool, pad_to: Int, timeout_ms: Int) -> DnsRawMessage
fn dns_doq_unframe(framed: &String) -> String
fn dns_doq_query_once(host: &String, port: Int, server_name: &String, ca_pem: &String, name: &String, qtype: Int, timeout_ms: Int) -> DnsRawMessage
fn dns_answer_from_records(query: &String, records: &List<DnsRawRecord>) -> String
fn dns_doq_serve(port: Int, cert_chain_pem: &String, private_key_pem: &String, records: &List<DnsRawRecord>, max_queries: Int, timeout_ms: Int) -> DnsDoqServeResult
fn dns_mdns_ok() -> DnsMdnsResult
fn dns_mdns_failure(what: &String) -> DnsMdnsResult
fn dns_mdns_open_multicast(port: Int, ipv6: Bool) -> DnsMdnsSocket
fn dns_mdns_close_multicast(socket: &DnsMdnsSocket) -> Unit
fn dns_mdns_send_multicast(socket: &DnsMdnsSocket, message: &String) -> DnsMdnsResult
fn dns_mdns_reply_unicast(fd: Int, host: &String, port: Int, message: &String) -> DnsMdnsResult
fn dns_mdns_query_multicast(name: &String, qtype: Int, timeout_ms: Int, fallback_server: &String, fallback_port: Int) -> DnsMdnsQueryResult
fn dns_mdns_announce(socket: &DnsMdnsSocket, records: &List<DnsRawRecord>, goodbye: Bool) -> DnsMdnsResult
fn dns_mdns_serve_multicast(port: Int, records: &List<DnsRawRecord>, duration_ms: Int) -> DnsMdnsServeStats
fn dns_mdns_cache_new() -> DnsMdnsCache
fn dns_mdns_cache_add_message(cache: &mut DnsMdnsCache, message: &DnsRawMessage, now_ms: Int) -> Unit
fn dns_mdns_cache_lookup(cache: &DnsMdnsCache, name: &String, qtype: Int, now_ms: Int) -> List<DnsRawRecord>
fn dns_mdns_cache_expire(cache: &mut DnsMdnsCache, now_ms: Int) -> Int
fn dns_mdns_next_instance_name(instance: &String) -> String
fn dns_mdns_probe_decision(ours: &List<DnsRawRecord>, seen: &List<DnsRawRecord>) -> String
fn dns_soa_rdata(mname: &String, rname: &String, serial: Int) -> String
fn dns_soa_serial(record: &DnsRawRecord) -> Int
fn dns_ixfr_build_query(id: Int, zone: &String, serial: Int) -> String
fn dns_ixfr_parse(messages: &List<String>) -> DnsIxfrResult
fn dns_ixfr(server: &String, port: Int, zone: &String, serial: Int) -> DnsIxfrResult
fn dns_update_record(name: &String, rtype: Int, rclass: Int, ttl: Int, rdata: &String) -> DnsRawRecord
fn dns_update_prereq_rrset_exists(name: &String, rtype: Int) -> DnsRawRecord
fn dns_update_prereq_rrset_absent(name: &String, rtype: Int) -> DnsRawRecord
fn dns_update_prereq_name_in_use(name: &String) -> DnsRawRecord
fn dns_update_prereq_name_not_in_use(name: &String) -> DnsRawRecord
fn dns_update_prereq_rr_exists(name: &String, rtype: Int, rdata: &String) -> DnsRawRecord
fn dns_update_op_record(op: &DnsUpdateOp) -> DnsRawRecord
fn dns_update_build(id: Int, zone: &String, prerequisites: &List<DnsRawRecord>, updates: &List<DnsUpdateOp>) -> String
fn dns_update_parse(message: &String) -> DnsUpdateMessage
fn dns_update_apply(records: &List<DnsRawRecord>, zone: &String, updates: &List<DnsUpdateOp>) -> List<DnsRawRecord>
fn dns_update_send(server: &String, port: Int, message: &String, timeout_ms: Int) -> Int
fn dns_edns_option_ede(info_code: Int, extra_text: &String) -> DnsEdnsOption
fn dns_parse_ede(option: &DnsEdnsOption) -> DnsEde
fn dns_ede_name(info_code: Int) -> String
fn dns_ede_from_options(options: &List<DnsEdnsOption>) -> DnsEde
fn dns_cookie_server_mint(secret: &String, client_cookie: &String, client_ip: &String, now_seconds: Int) -> String
fn dns_cookie_equal(a: &String, b: &String) -> Bool
fn dns_cookie_server_verify(secret: &String, previous_secret: &String, client_cookie: &String, server_cookie: &String, client_ip: &String, now_seconds: Int, window_seconds: Int) -> Int
fn dns_ecs_policy_prefix(family: Int, requested: Int, max_allowed: Int, user_opted_out: Bool, resolver_trusted: Bool) -> Int
fn dns_rrl_decide(bucket: &mut DnsRrlBucket, now_ms: Int, rate_per_second: Int, burst: Int, slip_every: Int, response_count: Int) -> Int
fn dns_qname_minimisation_plan(name: &String) -> List<String>
fn dns_qname_minimisation_next(name: &String, revealed: Int) -> String
fn dns_serial_newer(a: Int, b: Int) -> Bool
fn dns_zone_next_serial(serial: Int) -> Int
fn dns_name_normalized(name: &String) -> String
fn dns_record_equal(a: &DnsRawRecord, b: &DnsRawRecord) -> Bool
fn dns_zone_contains(records: &List<DnsRawRecord>, wanted: &DnsRawRecord) -> Bool
fn dns_zone_ixfr_messages(id: Int, zone: &String, old_records: &List<DnsRawRecord>, new_records: &List<DnsRawRecord>, old_serial: Int, new_serial: Int, from_serial: Int) -> List<String>
fn dns_zone_apply_ixfr(records: &List<DnsRawRecord>, result: &DnsIxfrResult) -> List<DnsRawRecord>
```
