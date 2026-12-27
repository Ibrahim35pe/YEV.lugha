# `std/dns_secondary.yev`

YEV standard library: DNS secondary operation -- NOTIFY,
refresh/retry/expire timers, TSIG-signed authoritative
responses, and UPDATE forwarding (written in YEV) --
closure batch 13, stages 12-13.

Batch 12 (std/dns_authoritative.yev) closed the zone
itself and named four remainders: NOTIFY sending/
receiving and refresh timers, TSIG signing of the
responses built there, DNSSEC signing of zone data, and
UPDATE forwarding from a secondary to the primary. This
unit closes the first, second and fourth, additions
only. DNSSEC zone signing is not touched here (it is
signing-key management plus RRSIG/NSEC generation, a
separate piece of work; the validator in std/dns.yev is
unchanged).

1. NOTIFY (RFC 1996): build/parse (opcode 4, AA set,
zone SOA question, optional SOA in the answer
section carrying the new serial), a primary-side
sender that notifies a target list over UDP with
retransmission and per-target acknowledgement
results, and a secondary-side handler that checks
the zone and the source against an allowlist,
acknowledges without refreshing when the notified
serial is not newer (RFC 1982 comparison), and
schedules an immediate refresh otherwise. An
unauthorized source gets silence, not a response
(no amplification, no oracle).

2. Refresh timers (RFC 1035 SOA fields): a secondary
state machine driven by explicit timestamps (the
caller owns the clock, so behaviour is testable and
the same code runs under any scheduler). Refresh
success re-reads refresh/retry/expire from the
primary's SOA; failure reschedules at the retry
interval; when now - last_success reaches expire the
zone is expired and dns13_secondary_may_answer
reports false until a refresh succeeds again -- an
expired secondary must stop answering, and that is
enforced here as state, not left as advice.
dns13_secondary_poll is the live driver: SOA query,
serial comparison, IXFR fetch and atomic apply via
batch 12 when the primary is newer.

3. TSIG response signing (RFC 8945): the batch-12
answer / UPDATE-apply / IXFR-serve / AXFR-serve
entry points wrapped so a TSIG-signed request is
verified, the work is done on the unsigned message,
and the response is signed with the request MAC as
prior MAC. Multi-message transfers are chain-signed:
every message carries a TSIG and each MAC covers the
previous message's MAC. Verification failures return
a TSIG error response (BADSIG/BADALG signed with the
known key, BADTIME signed with the request MAC as
prior and the server time in Other Data, BADKEY
unsigned because the named key is not held). An
unsigned request is served unsigned unless the
caller requires TSIG, in which case it is REFUSED.

4. UPDATE forwarding (RFC 2136 section 6 forwarding
behaviour): a secondary that receives an UPDATE for
a zone it does not primary forwards it to the
primary instead of applying it locally, waits for
the primary's response, and relays that rcode to the
client. The upstream message gets a fresh ID (mapped
back on relay), a client TSIG is verified and
stripped before forwarding and the relayed response
is re-signed for the client, and an upstream TSIG
key signs the forwarded request and verifies the
primary's response. An unreachable primary yields
SERVFAIL to the client; nothing is applied locally,
ever, on the forwarding path.

## Status

**(3) not yet complete in the documents' full sense** — component `dns_secondary`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/dns_secondary.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/dns_secondary.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/dns_secondary.yev (see docs/std/dns_secondary.md).
// Build and run: yevc run examples/std/dns_secondary.yev
// Expected stdout:
// ok=false
// serial=0
import "../../std/dns_secondary.yev";

fn main() -> Int {
    let soa = dns13_soa_error();
    println("ok=" + to_string(soa.ok));
    println("serial=" + to_string(soa.serial));
    return 0;
}
```

Output:

```output
ok=false
serial=0
```

## Types

- `struct Dns13Soa`
- `struct Dns13Notify`
- `struct Dns13Secondary`
- `struct Dns13NotifyResult`
- `struct Dns13NotifyTarget`
- `struct Dns13NotifyAck`
- `struct Dns13PollResult`
- `struct Dns13TsigKey`
- `struct Dns13TsigGate`
- `struct Dns13SignedResult`
- `struct Dns13SignedTransfer`
- `struct Dns13ForwardResult`

## Constants

`DNS13_OPCODE_NOTIFY`, `DNS13_NOTIFY_IGNORE`, `DNS13_NOTIFY_ACK_NOOP`, `DNS13_NOTIFY_REFRESH`, `DNS13_NOTIFY_REFUSED`, `DNS13_SECONDARY_NONE`, `DNS13_SECONDARY_REFRESH`, `DNS13_SECONDARY_EXPIRED`, `DNS13_FORWARD_APPLY`, `DNS13_FORWARD_FORWARD`, `DNS13_FORWARD_REFUSE`

## Functions

27 top-level functions. Methods on the types above are documented by their declarations in `std/dns_secondary.yev` and by `yevc doc std/dns_secondary.yev`.

```text
fn dns13_copy(s: &String) -> String
fn dns13_soa_error() -> Dns13Soa
fn dns13_parse_soa_rdata(rdata: &String) -> Dns13Soa
fn dns13_soa_from_record(record: &DnsRawRecord) -> Dns13Soa
fn dns13_notify_build(id: Int, zone: &String, serial: Int) -> String
fn dns13_notify_parse(message: &String) -> Dns13Notify
fn dns13_secondary_new(zone_name: &String, primary_host: &String, primary_port: Int, serial: Int, refresh_s: Int, retry_s: Int, expire_s: Int, now_s: Int) -> Dns13Secondary
fn dns13_secondary_due(sec: &mut Dns13Secondary, now_s: Int) -> Int
fn dns13_secondary_may_answer(sec: &Dns13Secondary, now_s: Int) -> Bool
fn dns13_secondary_on_success(sec: &mut Dns13Secondary, serial: Int, refresh_s: Int, retry_s: Int, expire_s: Int, now_s: Int) -> Unit
fn dns13_secondary_on_failure(sec: &mut Dns13Secondary, now_s: Int) -> Unit
fn dns13_notify_handle(sec: &mut Dns13Secondary, message: &String, source_host: &String, allowed_primaries: &List<String>, now_s: Int) -> Dns13NotifyResult
fn dns13_udp_exchange(host: &String, port: Int, message: &String, timeout_ms: Int, expect_id: Int, expect_opcode: Int) -> String
fn dns13_notify_send_all(zone: &String, serial: Int, targets: &List<Dns13NotifyTarget>, id_base: Int, timeout_ms: Int, max_attempts: Int) -> List<Dns13NotifyAck>
fn dns13_secondary_poll(sec: &mut Dns13Secondary, zone: &mut Dns12Zone, now_s: Int, timeout_ms: Int, id_base: Int) -> Dns13PollResult
fn dns13_tsig_key(key_name: &String, algorithm: &String, secret: &String, fudge: Int) -> Dns13TsigKey
fn dns13_tsig_none() -> Dns13TsigKey
fn dns13_time48(epoch_s: Int) -> String
fn dns13_tsig_gate(message: &String, key: &Dns13TsigKey, now_s: Int, require_tsig: Bool) -> Dns13TsigGate
fn dns13_tsig_sign_response(response: &String, key: &Dns13TsigKey, now_s: Int, gate: &Dns13TsigGate) -> String
fn dns13_zone_answer_signed(zone: &Dns12Zone, message: &String, max_len: Int, key: &Dns13TsigKey, now_s: Int, require_tsig: Bool) -> Dns13SignedResult
fn dns13_zone_apply_update_signed(zone: &mut Dns12Zone, message: &String, key: &Dns13TsigKey, now_s: Int, require_tsig: Bool) -> Dns13SignedResult
fn dns13_serve_transfer_signed(zone: &Dns12Zone, message: &String, is_axfr: Bool, key: &Dns13TsigKey, now_s: Int, require_tsig: Bool) -> Dns13SignedTransfer
fn dns13_zone_serve_ixfr_signed(zone: &Dns12Zone, message: &String, key: &Dns13TsigKey, now_s: Int, require_tsig: Bool) -> Dns13SignedTransfer
fn dns13_zone_serve_axfr_signed(zone: &Dns12Zone, message: &String, key: &Dns13TsigKey, now_s: Int, require_tsig: Bool) -> Dns13SignedTransfer
fn dns13_forward_decision(zone_name: &String, is_primary: Bool, message: &String) -> Int
fn dns13_forward_update(message: &String, zone_name: &String, primary_host: &String, primary_port: Int, timeout_ms: Int, max_attempts: Int, upstream_id: Int, client_key: &Dns13TsigKey, upstream_key: &Dns13TsigKey, now_s: Int) -> Dns13ForwardResult
```
