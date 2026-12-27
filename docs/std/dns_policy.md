# `std/dns_policy.yev`

YEV standard library: DNS resolver/server policy layer
(written in YEV) -- closure stage 11.

The wave-11/12 DNS remainder list named, among others:
iterative recursion with QNAME minimisation, EDE
generation, ECS policy, cookie secret management and
response rate limiting. std/dns.yev already carries the
wire codec, DNSSEC, DoT/DoH/DoQ, TSIG, IXFR/UPDATE and
mDNS; this unit adds the policy decisions on top of it,
as pure functions a resolver or authoritative server
calls -- no sockets, no hidden state:

* Extended DNS Errors (RFC 8914): option encode/decode
and the info-code registry names.
* ECS privacy policy (RFC 7871 + RFC 7871bis practice):
cap the source prefix a client reveals (default
/24 IPv4, /56 IPv6), validate scope answers.
* DNS cookies (RFC 7873) with the RFC 9018 server
cookie construction (SipHash-2-4 over client IP,
client cookie and timestamp) and secret rotation:
validate against current and previous secrets inside
a timestamp window, constant-time comparison.
* Response rate limiting (draft-ietf-dnsop-rrl /
BIND RRL shape): token bucket per (client prefix,
response class) with deterministic slip.
* QNAME minimisation (RFC 9156) planner + iterative
response classifier: given the target and how much
of it is already delegated, the next query to send;
given a response, whether it is an answer, a
delegation, a CNAME/DNAME step, NXDOMAIN/NODATA, or
lame -- including the RFC 9156 fallback rules.
* DNAME synthesis (RFC 6672): owner-name rewriting
under a DNAME, with the apex itself excluded.

Everything returns explicit ok/error or a named verdict;
nothing fails silently.

## Status

**(3) not yet complete in the documents' full sense** — component `dns_policy`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/dns_policy.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/dns_policy.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/dns_policy.yev (see docs/std/dns_policy.md).
// Build and run: yevc run examples/std/dns_policy.yev
// Expected stdout:
// next=shop.example.com
// ede=DNSSEC Bogus
import "../../std/dns_policy.yev";

fn main() -> Int {
    let step = dp_minimise_next(&"www.shop.example.com", 1, 2);
    println("next=" + step.query_name);
    println("ede=" + dp_ede_name(6));
    return 0;
}
```

Output:

```output
next=shop.example.com
ede=DNSSEC Bogus
```

## Types

- `struct DpU64`
- `struct DpSip`
- `struct DpEde`
- `struct DpEcsPolicy`
- `struct DpEcsVerdict`
- `struct DpCookieVerdict`
- `struct DpRrlBucket`
- `struct DpRrl`
- `struct DpMinStep`
- `struct DpIterVerdict`

## Functions

33 top-level functions. Methods on the types above are documented by their declarations in `std/dns_policy.yev` and by `yevc doc std/dns_policy.yev`.

```text
fn dp_copy_str(s: &String) -> String
fn dp_lower(s: &String) -> String
fn dp_ct_equal(a: &String, b: &String) -> Bool
fn dp_u64(hi: Int, lo: Int) -> DpU64
fn dp_u64_add(a: &DpU64, b: &DpU64) -> DpU64
fn dp_u64_xor(a: &DpU64, b: &DpU64) -> DpU64
fn dp_u64_rotl(a: &DpU64, n: Int) -> DpU64
fn dp_u64_from_le(bytes: &String, at: Int) -> DpU64
fn dp_u64_to_le(a: &DpU64) -> String
fn dp_sip_round(s: &mut DpSip) -> Unit
fn dp_siphash24(key: &String, data: &String) -> String
fn dp_ede_name(code: Int) -> String
fn dp_ede_option(info_code: Int, extra_text: &String) -> DnsEdnsOption
fn dp_ede_parse(option: &DnsEdnsOption) -> DpEde
fn dp_ede_from_message(message: &DnsRawMessage) -> List<DpEde>
fn dp_ecs_policy_default() -> DpEcsPolicy
fn dp_ecs_client_option(policy: &DpEcsPolicy, family: Int, wanted_prefix: Int, address: &String) -> DnsEdnsOption
fn dp_ecs_check_answer(query: &DnsEdnsOption, answer: &DnsEdnsOption) -> DpEcsVerdict
fn dp_cookie_server(secret: &String, client_ip: &String, client_cookie: &String, timestamp: Int) -> String
fn dp_cookie_validate(secret: &String, previous_secret: &String, client_ip: &String, client_cookie: &String, server_cookie: &String, now: Int, max_age: Int, skew: Int) -> DpCookieVerdict
fn dp_rrl_new(rate_per_sec: Int, burst: Int, slip_every: Int) -> DpRrl
fn dp_rrl_bucket_value(b: &DpRrlBucket) -> DpRrlBucket
fn dp_rrl_decide(rrl: &mut DpRrl, key: &String, now_ms: Int) -> Int
fn dp_rrl_verdict_name(verdict: Int) -> String
fn dp_rrl_key(client_ip: &String, response_class: &String) -> String
fn dp_labels(name: &String) -> List<String>
fn dp_join_labels(labels: &List<String>, from: Int) -> String
fn dp_minimise_next(target: &String, qtype: Int, known_depth: Int) -> DpMinStep
fn dp_name_below(name: &String, zone: &String) -> Bool
fn dp_name_at_or_below(name: &String, zone: &String) -> Bool
fn dp_classify_response(message: &DnsRawMessage, query_name: &String, qtype: Int, zone: &String) -> DpIterVerdict
fn dp_minimise_fallback(target: &String, qtype: Int, verdict: &String) -> DpMinStep
fn dp_dname_synthesize(name: &String, owner: &String, target: &String) -> String
```
