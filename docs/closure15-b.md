# Closure batch 15, track B — stages 4–7 remainders

Worktree `yev-closure15-b`, branch `closure15-b`, from
`c79ff2a` (closure batch 14 merged counters). Additions
only; existing entry points keep their behaviour (legacy
MQTT auth triple, static methods, shared bridge
credentials, UTF-8 databases, borrowed-receiver dispatch,
linear contract clauses). Local commit only, **no push**.
Blocked tracks not attempted: `yev.net` runtime
UTS #46/DNSSEC, `yev.device` / `yev.media`. Phone/device
proof remains last.

Evidence: `scripts/check_closure15_b.py` **185/185**
against the debug `yevc`, with Python `sqlite3` as the
independent SQLite reference (both directions), a
raw-socket Python MQTT 5 peer implementing SCRAM-SHA-256
from RFC 7677, brute-force evaluation of contract claims
over a bounded integer box, and the outside trial
`examples/closure15_b.yev`. Regressions:
`check_closure14_stage47` 70/70, `check_mqtt5` passed,
`check_contracts7` passed, `check_sqlite_write` 511 YEV
+ 341 Python checks, 0 failures, `cargo test` 109/109,
`cargo fmt` clean. `check_inheritance` fails at
`properties_virtual` — verified identical on the base
commit `c79ff2a` (pre-existing property/overload identity
bug, not introduced here).

Counters unchanged: complete here **5**, complete except
device proof **29+**, spec chapters **0/31**, std units
**114**, no stage fully closed. This batch closes named
remainders inside stages 4–7; it does not close a stage.

## Stage 4 — SQLite UTF-16 databases

Reader (`std/db.yev`) and writer (`std/sqlite_write.yev`)
support UTF-16le and UTF-16be databases: header encoding
2/3, transcoding at the record layer (value model stays
UTF-8), `sqlitew_create_encoding`,
`sqlitew_set_encoding` (refused by name once tables
exist), `sqlitew_encoding`. Ordering follows SQLite:
UTF-16le BINARY comparison is little-endian memcmp order
(implemented encoding-aware in index/sort/expression
comparisons); UTF-16be memcmp equals codepoint order.
Verified against Python `sqlite3` both directions:
integrity, index order, lookups, embedded NUL, overflow
text, VACUUM preserving encoding. This closes "UTF-16
databases".

## Stage 4 — SQLite subqueries/aggregates

Subqueries and aggregates are evaluated where SQLite
allows them and refused with SQLite's own messages where
it prohibits them. Trigger `WHEN`, trigger-body
VALUES/SET/WHERE/RAISE/plain SELECT and
`INSERT...SELECT` accept scalar subqueries, `EXISTS`,
`IN (SELECT...)`, nested correlated subqueries (including
`NEW.`/`OLD.`), and a SELECT engine with joins
(cross/inner/left/right/full, ON/USING), GROUP BY/HAVING,
aggregates (count/sum/total/avg/min/max/group_concat/
string_agg, DISTINCT, FILTER), compound
UNION/INTERSECT/EXCEPT, ORDER BY/LIMIT, non-recursive
CTEs and `sqlite_schema`. CHECK, generated columns,
index expressions, partial-index WHERE and column
DEFAULT refuse subqueries with SQLite's messages
(`subqueries prohibited in CHECK constraints`, …), as
does aggregate misuse. Snapshot-at-statement-start
semantics. This closes "subqueries/aggregates in
CHECK/WHEN/trigger expressions". Remainders: recursive
CTEs, window functions, aggregate `ORDER BY`, subqueries
over views/virtual tables, ambiguous unqualified join
columns (first match wins).

## Stage 4 — MQTT enhanced AUTH: SCRAM + bridge

`SCRAM-SHA-256` (RFC 5802/7677) is a real enhanced-auth
method (`std/mqtt_broker.yev`): the broker stores
verifier records only (salt, iterations ≥ 4096,
StoredKey, ServerKey), never passwords; unknown users
get a deterministic fake verifier so the exchange does
not enumerate accounts; re-authentication runs the full
exchange; wrong proof/unknown user/malformed client-first
are refused 135. Verified against the RFC 7677 vector
and a raw-socket Python peer. The bridge gained per-side
enhanced-auth configuration (`local_auth_method` etc.):
static methods use the configured response, SCRAM sides
compute client-first/final from that side's
username/password with a fresh nonce per attempt;
half-configured auth fails validation. Verified live:
static local + SCRAM remote forwarding both ways. This
closes "enhanced-auth methods carry static data (SCRAM is
application code)" and "bridge has no enhanced-auth
client configuration". Remainders: clustering (a bridge
is not a cluster), SCRAM channel binding and SASLprep.

## Stage 4 — geo timezone decision layer

`std/geo.yev` embeds 418 representative anchors generated
from IANA tzdb `zone.tab` by `scripts/gen_geo_tz.py`.
`geo_timezone_decide` returns the nearest zone with
distance, runner-up, confidence (heuristic ranking, not
a probability), ambiguity flag and nautical `Etc/GMT∓n`
fallback; `geo_timezone_candidates` lists zones by
distance. This is a decision layer over anchor points,
not boundary-polygon data: near borders the nearest
anchor can differ from the legal zone, and the result
says so via `ambiguous`. Geocoding and polygon-grade
data remain named remainders.

## Stages 4–5 — inheritance async/by-value virtual methods

Abstract and overriding methods may be `async` and/or
take an owning `self: Self` receiver. Dispatch selects
the override by dynamic class id; the full subclass
layout is preserved (no slicing, nested class fields
deep-copied); an async receiver is deep-copied before
crossing to the spawned thread, so mutations affect the
copy. Async-effect and receiver-kind mismatches remain
E102. This closes "async/by-value virtual methods" in
the Stage 0 compiler. Remainders: self-host parity,
`super` calling owning/async parent methods (super
borrows), associated virtual methods, separately
compiled vtable ABI, recursive class deep-copy aliasing
point.

## Stage 7 — contracts prover: boolean formulas + clamp

`contract_prove_linear` hypotheses and goal accept
boolean formulas (`&&`, `||`, `!(...)`, parentheses,
`=>`) over linear clauses, plus `clamp(expr, lo, hi)`
(= `min(max(expr, lo), hi)`), beside the existing
abs/min/max. DNF branching with caps (32 branches /
literals / combinations) returns `invalid` rather than
proving partially; verdicts stay sound. Verified against
brute force over a bounded box. Compiler-integrated
proving (`requires`/`ensures` proved by the compiler
itself) remains the named remainder.

## Remainders after this batch, by name

- **Stage 4** — SQLite: FTS index DML, dbstat rows,
  `-shm` wal-index, whole-image storage, complex-view
  OLD-row enumeration, INSERT OR / ON CONFLICT into
  views, recursive CTEs, window functions, aggregate
  `ORDER BY`, subqueries over views/virtual tables.
  MQTT: clustering; SCRAM channel binding/SASLprep.
  Game: networking transport/NAT is application work.
  Geo: boundary-polygon timezone data, geocoding.
  Inheritance: self-host parity (incl. async/by-value),
  struct-pattern `let ... else`, compile-time reflection
  same-file limit, associated virtual methods,
  separately-compiled vtable ABI, pre-existing
  property/overload identity failure in
  `check_inheritance`.
- **Stage 5** — HTTP/2 0-RTT early data (never sent by
  design); self-host langtools parity tail, checker
  gradual-typing gaps, imported-body rechecking.
- **Stage 6** — SQLite `-shm` live maintenance (as
  stage 4); constant-time audit; Ed448 is TLS 1.3-only.
- **Stage 7** — registry public hosted instance and
  accounts/2FA/OAuth/trusted publishing (external);
  JPEG SOF11/hierarchical/progressive-arithmetic (media
  track, not touched); plugin runtime isolation;
  contracts compiler-integrated proving; coverage
  exclusions for generic/async/reference-returning
  methods.
- Blocked, untouched: `yev.net` runtime UTS #46/DNSSEC,
  `yev.device` / `yev.media`. Phone/device proof last.
