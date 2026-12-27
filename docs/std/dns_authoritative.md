# `std/dns_authoritative.yev`

YEV standard library: authoritative DNS zone with
UPDATE applying and IXFR serving/applying (written in
YEV) -- closure batch 12, stages 12-13.

std/dns.yev already had the client/codec halves: UPDATE
build/parse, dns_update_apply over a bare record list,
IXFR query build, IXFR response parse, AXFR fetch. What
was missing is the authoritative side that owns a zone:
answering from it, applying UPDATEs to it with
prerequisite semantics and serial/journal discipline,
serving IXFR deltas from that journal, and a secondary
applying an IXFR delta sequence to its copy atomically.
That is this unit, additions only:

1. Zone model: apex SOA (serial owned by the zone,
rebuilt on every change), records validated in-zone
on load, duplicate suppression, a bounded journal of
per-serial deltas, and text serialize/parse so a
zone survives a restart (name/type/ttl/hex-rdata
lines; rdata is canonical wire, so no presentation
ambiguity).

2. Authoritative answering: exact answers, CNAME
chasing inside the zone, wildcard synthesis, empty
non-terminals as NODATA, NXDOMAIN, NODATA with SOA
in authority, delegation referrals with glue,
REFUSED outside the zone, AA always set for zone
data, UDP truncation via the existing response
builder. No recursion is offered (RA=0): this is an
authoritative server, not a resolver.

3. UPDATE applying (RFC 2136 section 3): zone-section
checks (NOTZONE/FORMERR), an authorization gate the
caller drives (TSIG verification lives in
std/dns.yev / dns_closure11.yev; an unauthorized
UPDATE is REFUSED, never applied), prerequisite
evaluation with the exact failure rcodes (NXDOMAIN,
YXDOMAIN, NXRRSET, YXRRSET, including value-
dependent RRset equality), update-section validation,
atomic application on a copy (a failed UPDATE
changes nothing), CNAME singleton rules, apex
SOA/NS protection, SOA-add serial rules (RFC 1982
comparison), serial bump only when the zone actually
changed, and a journal entry holding the exact
deleted/added diff for IXFR.

4. IXFR serving (RFC 1995): up-to-date single SOA,
delta sequences from the journal when it contiguously
covers client serial -> current serial, AXFR-style
full zone otherwise (unknown/expired journal, client
serial ahead), chunked into response messages.
AXFR serving is the same machinery.

5. IXFR applying (secondary side): the delta sequence
is applied delta by delta in wire order (not as a
flattened delete-set then add-set, which would
resurrect records added and later deleted across
deltas), each delta's from-serial must chain from
the local serial or the whole transfer is refused,
application is atomic, the journal gains the applied
deltas so this secondary can itself serve IXFR, and
an AXFR-style response replaces the zone wholesale.

Named remainders: NOTIFY sending/receiving and refresh
timers (a secondary's scheduling policy), TSIG signing
of the responses built here (caller wraps, as with
dns_update_send), DNSSEC signing of zone data, and
update forwarding from a secondary to the primary.
None of those are faked.

## Status

**(3) not yet complete in the documents' full sense** — component `dns_authoritative`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/dns_authoritative.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/dns_authoritative.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/dns_authoritative.yev (see docs/std/dns_authoritative.md).
// Build and run: yevc run examples/std/dns_authoritative.yev
// Expected stdout:
// wire_len=13
// wildcard=\052.example.com
import "../../std/dns_authoritative.yev";

fn main() -> Int {
    println("wire_len=" + to_string(dns12_name_wire(&"example.com").len()));
    println("wildcard=" + dns12_op_name(&"*.example.com"));
    return 0;
}
```

Output:

```output
wire_len=13
wildcard=\052.example.com
```

## Types

- `struct Dns12JournalEntry`
- `struct Dns12Zone`
- `struct Dns12UpdateResult`
- `struct Dns12TransferResult`
- `struct Dns12ApplyResult`
- `struct Dns12ZoneParse`

## Constants

`DNS12_RCODE_NOERROR`, `DNS12_RCODE_FORMERR`, `DNS12_RCODE_SERVFAIL`, `DNS12_RCODE_NXDOMAIN`, `DNS12_RCODE_NOTIMP`, `DNS12_RCODE_REFUSED`, `DNS12_RCODE_YXDOMAIN`, `DNS12_RCODE_YXRRSET`, `DNS12_RCODE_NXRRSET`, `DNS12_RCODE_NOTAUTH`, `DNS12_RCODE_NOTZONE`

## Functions

40 top-level functions. Methods on the types above are documented by their declarations in `std/dns_authoritative.yev` and by `yevc doc std/dns_authoritative.yev`.

```text
fn dns12_copy(s: &String) -> String
fn dns12_clone_strings(xs: &List<String>) -> List<String>
fn dns12_soa_record(zone: &Dns12Zone) -> DnsRawRecord
fn dns12_zone_new(name: &String, mname: &String, rname: &String, serial: Int, soa_ttl: Int) -> Dns12Zone
fn dns12_clone_zone(zone: &Dns12Zone) -> Dns12Zone
fn dns12_name_wire(name: &String) -> String
fn dns12_op_name(name: &String) -> String
fn dns12_in_zone(zone: &Dns12Zone, name_wire: &String) -> Bool
fn dns12_record_equal(a: &DnsRawRecord, b: &DnsRawRecord) -> Bool
fn dns12_find_record(records: &List<DnsRawRecord>, wanted: &DnsRawRecord) -> Int
fn dns12_zone_add(zone: &mut Dns12Zone, record_in: &DnsRawRecord) -> Bool
fn dns12_zone_record_count(zone: &Dns12Zone) -> Int
fn dns12_zone_lookup(zone: &Dns12Zone, name: &String, rtype: Int) -> List<DnsRawRecord>
fn dns12_name_exists(records: &List<DnsRawRecord>, name_wire: &String) -> Bool
fn dns12_is_empty_nonterminal( records: &List<DnsRawRecord>, name_wire: &String) -> Bool
fn dns12_delegation(zone: &Dns12Zone, qname_wire: &String) -> List<DnsRawRecord>
fn dns12_answer_records(zone: &Dns12Zone, qname_wire: &String, qtype: Int) -> List<DnsRawRecord>
fn dns12_zone_answer(zone: &Dns12Zone, message: &String, max_len: Int) -> String
fn dns12_update_fail(zone: &Dns12Zone, message: &String, rcode: Int, reason: &String) -> Dns12UpdateResult
fn dns12_rrset_exists(records: &List<DnsRawRecord>, name_wire: &String, rtype: Int) -> Bool
fn dns12_check_prerequisites( zone: &Dns12Zone, prerequisites: &List<DnsRawRecord>) -> Int
fn dns12_diff(old_records: &List<DnsRawRecord>, new_records: &List<DnsRawRecord>, deleted: &mut List<DnsRawRecord>, added: &mut List<DnsRawRecord>) -> Unit
fn dns12_replace_soa(zone: &mut Dns12Zone) -> Unit
fn dns12_journal_push(zone: &mut Dns12Zone, entry: Dns12JournalEntry) -> Unit
fn dns12_zone_apply_update(zone: &mut Dns12Zone, message: &String, authorized: Bool) -> Dns12UpdateResult
fn dns12_chunk_messages(zone: &Dns12Zone, query: &String, records: &List<DnsRawRecord>, per_message: Int) -> List<String>
fn dns12_axfr_records(zone: &Dns12Zone) -> List<DnsRawRecord>
fn dns12_soa_at_serial(zone: &Dns12Zone, serial: Int) -> DnsRawRecord
fn dns12_zone_serve_ixfr(zone: &Dns12Zone, message: &String, authorized: Bool) -> Dns12TransferResult
fn dns12_zone_serve_axfr(zone: &Dns12Zone, message: &String, authorized: Bool) -> Dns12TransferResult
fn dns12_apply_fail(reason: &String, from_serial: Int, to_serial: Int) -> Dns12ApplyResult
fn dns12_zone_apply_ixfr(zone: &mut Dns12Zone, messages: &List<String>) -> Dns12ApplyResult
fn dns12_hex_digit(value: Int) -> Int
fn dns12_hex_encode(data: &String) -> String
fn dns12_hex_value(byte: Int) -> Int
fn dns12_hex_decode(text: &String) -> String
fn dns12_zone_serialize(zone: &Dns12Zone) -> String
fn dns12_parse_int(text: &String) -> Int
fn dns12_split_words(line: &String) -> List<String>
fn dns12_zone_parse(text: &String) -> Dns12ZoneParse
```
