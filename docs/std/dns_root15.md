# `std/dns_root15.yev`

YEV standard library: root recursion decision layer
Public name: `dns_root` (closure70-b alias; the file
and API keep their historical `dns_root15` names for
compatibility -- import `std/dns_root15.yev`).
(written in YEV) -- closure batch 15 track D,
stages 12-13.

std/dns.yev had the stub resolver, QNAME
minimisation planning (RFC 9156) and the wire
codec; the named remainder was recursion from the
root. This unit is the decision layer such a
resolver loop consumes, additions only. The caller
owns transport (UDP/TCP sockets, timeouts, the
clock); this unit owns every decision that makes
iterative resolution safe:

1. Root hints (the thirteen root servers, name +
IPv4 + IPv6) as replaceable data, plus priming:
when a priming response is due, and applying one
(root NS set + in-bailiwick glue replace the
hints; a priming answer that is not the root NS
set changes nothing).

2. The iterative state machine. Start at the root
with RD=0, follow referrals only when they make
progress (the referred zone is a strict suffix
of the QNAME and strictly deeper than the
current zone -- a referral loop or a sideways
referral is refused, never chased), accept
answers only in bailiwick (owner is the QNAME,
its CNAME chain, or inside the current zone for
SOA/NS proof), and treat out-of-bailiwick data
as poison: the server is dropped for this query,
its records are never used. Glue is used only
when the glue owner exactly matches an NS target
of the referral (the .com servers are
a.gtld-servers.net: glue outside the referred
zone is normal, glue for an unrelated name is
poison and is ignored);
a referral without usable glue yields a
GLUE_LOOKUP decision naming the NS host the
caller must resolve as a subquery, after which
dns15_recursion_add_server resumes the walk.

3. Termination discipline: query budget, referral
depth budget, CNAME chain budget with loop
detection, per-server failure fallthrough
(SERVFAIL/REFUSED/FORMERR from one server tries
the next; all servers failing is SERVFAIL, not
a guess), TC bit answered with a RETRY_TCP
decision for the same server, NXDOMAIN/NODATA
only on an authoritative SOA proof inside the
current zone. QNAME minimisation is honoured
when enabled: intermediate queries ask one more
label as NS, a referral or answer jumps to the
full name.

DNSSEC validation of the chain (DS/DNSKEY from the
root trust anchor) is the validator in std/dns.yev
plus the signer's DS in std/dns_signing14.yev; this
layer decides where to ask next and what may be
believed about *placement*, it does not invent a
validation verdict. The blocked track is
untouched: no yev.net runtime resolver code.

## Status

**(3) not yet complete in the documents' full sense** — component `dns_root15`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/dns_root15.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/dns_root15.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/dns_root15.yev (see docs/std/dns_root15.md).
// Build and run: yevc run examples/std/dns_root15.yev
// Expected stdout:
// root_hints=13
import "../../std/dns_root15.yev";

fn main() -> Int {
    println("root_hints=" + to_string(dns15_root_hints().len()));
    return 0;
}
```

Output:

```output
root_hints=13
```

## Types

- `struct Dns15RootHint`
- `struct Dns15Recursion`
- `struct Dns15Decision`

## Constants

`DNS15_ACT_QUERY`, `DNS15_ACT_ANSWER`, `DNS15_ACT_NXDOMAIN`, `DNS15_ACT_NODATA`, `DNS15_ACT_CNAME_RESTART`, `DNS15_ACT_GLUE_LOOKUP`, `DNS15_ACT_RETRY_TCP`, `DNS15_ACT_SERVFAIL`, `DNS17_RETRY_BASE_MS`, `DNS17_RETRY_CAP_MS`, `DNS17_UDP_NO_EDNS`, `DNS17_UDP_EDNS_DEFAULT`, `DNS17_UDP_EDNS_MAX`, `DNS_ACT_QUERY`, `DNS_ACT_ANSWER`, `DNS_ACT_NXDOMAIN`, `DNS_ACT_NODATA`, `DNS_ACT_CNAME_RESTART`, `DNS_ACT_GLUE_LOOKUP`, `DNS_ACT_RETRY_TCP`, `DNS_ACT_SERVFAIL`, `DNS_RETRY_BASE_MS`, `DNS_RETRY_CAP_MS`, `DNS_UDP_NO_EDNS`, `DNS_UDP_EDNS_DEFAULT`, `DNS_UDP_EDNS_MAX`

## Functions

55 top-level functions. Methods on the types above are documented by their declarations in `std/dns_root15.yev` and by `yevc doc std/dns_root15.yev`.

```text
fn dns15r_copy(s: &String) -> String
fn dns15_root_hints() -> List<Dns15RootHint>
fn dns15_hint_addresses(hints: &List<Dns15RootHint>, prefer_ipv6: Bool) -> List<String>
fn dns15_rdata_name(rdata: &String) -> String
fn dns15_format_ipv4(rdata: &String) -> String
fn dns15_hex_group(value: Int) -> String
fn dns15_format_ipv6(rdata: &String) -> String
fn dns15_priming_due(last_primed: Int, now: Int, root_ns_ttl: Int) -> Bool
fn dns15_clone_hints(hints: &List<Dns15RootHint>) -> List<Dns15RootHint>
fn dns15_priming_apply(hints: &List<Dns15RootHint>, message: &String) -> List<Dns15RootHint>
fn dns15_decision(action: Int, reason: &String) -> Dns15Decision
fn dns15_label_count(name: &String) -> Int
fn dns15_in_zone(name: &String, zone: &String) -> Bool
fn dns15_recursion_new(qname: &String, qtype: Int, hints: &List<Dns15RootHint>, prefer_ipv6: Bool, minimisation: Bool) -> Dns15Recursion
fn dns15_server_tried(state: &Dns15Recursion, server: &String) -> Bool
fn dns15_recursion_next(state: &mut Dns15Recursion) -> Dns15Decision
fn dns15_recursion_add_server( state: &mut Dns15Recursion, address: &String) -> Bool
fn dns15_fail_server(state: &mut Dns15Recursion, reason: &String) -> Dns15Decision
fn dns15_recursion_on_response( state: &mut Dns15Recursion, message: &String) -> Dns15Decision
fn dns17_retry_timeout_ms(attempt: Int, jitter_ms: Int) -> Int
fn dns17_recursion_deadline_ms(max_queries: Int) -> Int
fn dns17_recursion_timed_out(state: &Dns15Recursion, elapsed_ms: Int) -> Bool
fn dns17_udp_payload_size(mtu_budget: Int) -> Int
fn dns17_udp_response_action(response_bytes: Int, tc_bit: Bool, advertised: Int) -> Int
fn dns19_negative_cache_ttl(soa_ttl: Int, soa_minimum: Int, cap: Int) -> Int
fn dns19_serve_stale_decision(expired_for_s: Int, stale_window_s: Int, upstream_failed: Bool, waited_ms: Int) -> Int
fn dns20_cache_remaining_ttl(ttl_s: Int, age_s: Int) -> Int
fn dns20_cache_entry_state(ttl_s: Int, age_s: Int, stale_window_s: Int) -> Int
fn dns20_prefetch_due(ttl_s: Int, age_s: Int) -> Int
fn dns_root_hints() -> List<Dns15RootHint>
fn dns_hint_addresses( hints: &List<Dns15RootHint>, prefer_ipv6: Bool ) -> List<String>
fn dns_format_ipv4(rdata: &String) -> String
fn dns_format_ipv6(rdata: &String) -> String
fn dns_priming_due(last_primed: Int, now: Int, root_ns_ttl: Int) -> Bool
fn dns_clone_hints(hints: &List<Dns15RootHint>) -> List<Dns15RootHint>
fn dns_priming_apply( hints: &List<Dns15RootHint>, message: &String ) -> List<Dns15RootHint>
fn dns_decision(action: Int, reason: &String) -> Dns15Decision
fn dns_label_count(name: &String) -> Int
fn dns_in_zone(name: &String, zone: &String) -> Bool
fn dns_recursion_new( qname: &String, qtype: Int, hints: &List<Dns15RootHint>, prefer_ipv6: Bool, minimisation: Bool ) -> Dns15Recursion
fn dns_server_tried(state: &Dns15Recursion, server: &String) -> Bool
fn dns_recursion_next(state: &mut Dns15Recursion) -> Dns15Decision
fn dns_recursion_add_server( state: &mut Dns15Recursion, address: &String ) -> Bool
fn dns_fail_server( state: &mut Dns15Recursion, reason: &String ) -> Dns15Decision
fn dns_recursion_on_response( state: &mut Dns15Recursion, message: &String ) -> Dns15Decision
fn dns_retry_timeout_ms(attempt: Int, jitter_ms: Int) -> Int
fn dns_recursion_deadline_ms(max_queries: Int) -> Int
fn dns_recursion_timed_out( state: &Dns15Recursion, elapsed_ms: Int ) -> Bool
fn dns_udp_payload_size(mtu_budget: Int) -> Int
fn dns_udp_response_action( response_bytes: Int, tc_bit: Bool, advertised: Int ) -> Int
fn dns_negative_cache_ttl(soa_ttl: Int, soa_minimum: Int, cap: Int) -> Int
fn dns_serve_stale_decision( expired_for_s: Int, stale_window_s: Int, upstream_failed: Bool, waited_ms: Int ) -> Int
fn dns_cache_remaining_ttl(ttl_s: Int, age_s: Int) -> Int
fn dns_cache_entry_state( ttl_s: Int, age_s: Int, stale_window_s: Int ) -> Int
fn dns_prefetch_due(ttl_s: Int, age_s: Int) -> Int
```
