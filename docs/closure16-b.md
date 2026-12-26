# Closure batch 16, track B — stages 4–7 remainders

Worktree `yev-closure16-b`, branch `closure16-b`, from
`34bf7cc` (closure batch 15 merged counters). **No new
std units** (still 118). Additions only; existing entry
points keep their behaviour (plain SCRAM exchange,
ASCII credentials, anchor time-zone decision, painter
renderer, `test_*` discovery, aggregate calls without
ORDER BY). Local commit only, **no push**. Blocked
tracks not attempted: `yev.net` runtime UTS #46/DNSSEC,
`yev.device` / `yev.media`. Phone/device proof remains
last.

Evidence: `scripts/check_closure16_b.py` **73/73**
against the debug `yevc`, with Python `sqlite3` as the
independent SQLite reference for aggregate ORDER BY,
RFC 4013 §3 examples for SASLprep, and the outside
trial `examples/closure16_b.yev` (virtual properties,
polygon time zone, gazetteer, UDP loopback packet
exchange, near-clipped textured triangle).
Regressions: `cargo test` **109 passed, 0 failed**;
`scripts/check_inheritance.py` **60 checks passed**
(includes the previously failing `properties_virtual`);
`scripts/check_closure15_b.py` **181/185**, where the
4 failures are the live bridge markers. Those 4 were
reproduced identically with the same bridge program
built from the unmodified base tree (`~/workspace/yev`)
under the same machine load (load average ≈5.7 on
1.5 CPUs): the remote broker's two 4096-iteration
SCRAM verifiers take longer to create than the test's
fixed startup sleeps, so the bridge and the check
client connect before the remote broker prints READY.
That is a pre-existing timing fragility in the
closure15 bridge test under load, not a batch16
regression; the other 181 closure15 checks pass,
including its SCRAM, SQLite and geo markers. Re-run
standalone after the load dropped, the same bridge
program passes in full (`remote_ok true`,
`got_remote remote/temp=21`, `got_local
local/hum=40`, `bridge_stats ok=true in=1 out=1`).

Counters unchanged: complete here **5**, complete except
device proof **29+**, spec chapters **0/31**, std units
**118**, no stage fully closed. This batch closes named
remainders inside stages 4–7; it does not close a stage,
and no component is reclassified without the evidence
below.

## Stage 4 — inheritance: virtual property overrides

The pre-existing `properties_virtual` failure (named in
batches 14/15) is fixed at the root: properties
(`$get$`/`$set$`) are excluded from the overload
pre-pass, so their receiver flag was never recorded and
`method_sig_identity` treated the receiver as an
ordinary parameter — a property override's identity
(`&Square`) never matched its ancestor's (`&Shape`),
abstract properties could not be implemented, and
`final`/missing-`override` rules never fired for
properties. The checker now records the receiver flag
for class-body and impl-block declarations
(`src/checker.rs`). Abstract get/set, concrete
override, `super.label`, dynamic dispatch through
`List<Shape>`, final-property and unmarked-override
refusals, abstract obligation and wrong-return
refusal are all verified. This closes "pre-existing
property/overload identity failure in
`check_inheritance`".

## Stage 4 — SQLite aggregate ORDER BY

`group_concat(x ORDER BY y)`,
`group_concat(x, '-' ORDER BY y DESC)`,
`string_agg(x, ',' ORDER BY y NULLS LAST)`, DISTINCT,
FILTER, multi-term keys, and ORDER BY on
sum/count/min all evaluate in the subquery/trigger
engine (`std/sqlite_write.yev`): rows are sorted by
the aggregate's own keys (stable, after FILTER,
before DISTINCT) exactly as SQLite orders aggregate
input, cross-checked query-by-query against Python
`sqlite3` on the same rows, with the resulting
database read back and `integrity_check` clean.
`count(* ORDER BY ...)` is refused with SQLite's
`near "order": syntax error`, and — because SQLite
parses trigger/view SQL at CREATE time — that refusal
now happens in `sqlitew_create_trigger` /
`sqlitew_create_view` before anything is stored, so
the schema never contains SQL sqlite3 itself calls
malformed. This closes "aggregate ORDER BY".
Remainders: recursive CTEs, window functions,
subqueries over views/virtual tables, ambiguous
unqualified join columns, FTS index DML, dbstat rows,
`-shm` wal-index, whole-image storage, complex-view
OLD-row enumeration, INSERT OR / ON CONFLICT into
views.

## Stage 4 — MQTT SASLprep + SCRAM-SHA-256-PLUS

`mqtt_saslprep` (`std/mqtt_broker.yev`) implements
RFC 4013: map B.1 to nothing, C.1.2 to space, NFKC,
prohibited output (C.2.1/C.2.2/C.3–C.9) refused, bidi
rules (D.1/D.2) enforced. Two stated deviations: NFKC
uses this tree's Unicode 15.1 tables (RFC 3454 froze
3.2), and code points unassigned in 3.2 (table A.1)
are accepted rather than refused, so newer characters
in a password keep working. Usernames/passwords are
prepared in verifier creation, client-first and
client-final; ASCII is unchanged, so existing records
verify, and SASLprep-equivalent credentials (soft
hyphen in the stored password, prepared form from the
client) verify. RFC 4013 §3 examples pass. Printable
ASCII takes an exact fast path (every SASLprep step is
the identity on it), so ordinary credentials do not
pay the full table scan in a live handshake.

Channel binding: `SCRAM-SHA-256-PLUS` with
tls-server-end-point (RFC 5929). Setting
`MqttBrokerConfig.scram_channel_binding_data` (raw
server-certificate hash bytes, computed by the
operator who owns the certificate) offers PLUS beside
plain SCRAM in CONNECT and re-authentication; the gs2
header must be `p=tls-server-end-point,,`, the exact
`c=` value is pinned per connection, wrong binding
data and a `c=biws` downgrade are refused, and a
`y,,` claim while PLUS is on offer is refused as a
downgrade. Client functions
`mqtt_scram_client_first_plus` /
`mqtt_scram_client_final_cb` mirror it. The bridge
still authenticates with plain SCRAM (its sides have
no peer-certificate hash surface yet) — named
remainder, with clustering. This closes "SCRAM
channel binding and SASLprep" for the broker/client
protocol; bridge PLUS remains.

Constant-time audit slice (stage 6): the broker's
username/password and static enhanced-auth expected
data comparisons were plain `!=`; they now use
`hash_constant_time_equal`. TLS Finished/binder
comparisons already used `crypto_ct_equal` (audited,
asserted in the check script). This is a source-level
property, not a formal side-channel guarantee; the
constant-time audit as a whole remains named.

## Stage 4 — geo polygon time zones + gazetteer

`geo_timezone_decide_polygons[_eps]` decides from
caller-supplied boundary polygons (outer ring +
holes, several entries per zone, antimeridian
unwrapping so a Fiji-style 177 → −178 ring works).
Overlap is reported (`matches`, `ambiguous`, caller
order is priority), a border-epsilon variant flags
near-border points with the measured border distance,
and no match falls back to the anchor decision
labelled `source="anchor"`. The polygon dataset
itself (megabytes of external data) stays the
caller's — none is embedded or claimed.
`geo_reverse_geocode` / `geo_geocode` are the matching
gazetteer decision layer over caller-supplied places
(nearest within range; exact ASCII-case-insensitive
name, highest population wins, match count reported).
This closes the boundary-polygon and geocoding
*decision* remainders; polygon/place data and any
geocoding service remain external.

## Stage 4 — game networking transport

The lockstep decision layer (packets, sessions,
prediction/rollback, desync checksums) gains its UDP
transport in `std/game.yev`: `game_net_udp_bind` /
`connect` / `send` / `send_to` / `recv` / `close`,
packets as datagrams, sender reported on unconnected
sockets, undecodable datagrams reported and never fed
to the session. Verified by a two-peer loopback
exchange in the outside trial (hello + input packet,
buttons/frame intact). NAT traversal (STUN/TURN, hole
punching) and matchmaking remain application work,
stated as before. Note this sandbox refuses UDP
`sendto()` with an explicit destination (EPERM, the
deepen11 environment note); connected sockets are the
verified path here, `send_to` fails cleanly.

## Stage 7 — graphics3d textured near/far clipping

`g3_render_textured` no longer skips triangles
crossing the near plane whole: the view-space polygon
is Sutherland–Hodgman clipped against near and far
with UVs interpolated at clip points, and the visible
fan is rasterised perspective-correctly. The return
value still counts source triangles with a visible
part. A triangle with one vertex behind the camera
draws and paints (732 pixels in the trial); this
closes "triangles crossing the near plane in the
textured renderer are skipped whole". GPU/window/
input and device proof remain deferred. Resource
disk streaming was audited and already present since
closure10 (`resource_stream_open_chunked`,
range reads, `peak_buffer_bytes`) — no change needed,
asserted in the check script. Plugin runtime
isolation (executing plugin source in a sandbox)
remains a named remainder.

## Stage 7 — proptest discovery + coverage exclusions

`yevc test` discovers zero-argument
`fn prop_*() -> PropResult` in `src/`, `lib/` and
`tests/` beside `test_*() -> Bool`: `--list` and
`--filter` include them, each runs in its own
process, the proptest report (cases/seed, and
counterexample/replay on failure) is printed, and
gave-up counts as failure, matching `prop_assert`.
This closes "test discovery in `yevc test`" for
proptest.

Coverage (`yevc test --coverage`) now instruments
generic, async and reference-returning functions and
methods (including generic-class methods) and counts
tail-expression lines. Coverage markers are
lock-serialised statements, safe in a monomorphised
generic body and on an async body's spawned thread,
and they do not touch a returned borrow (which the
checker rejects in any case). Debug/trace wrapping
still skips those shapes — it rewrites signatures,
a different problem, still named there. This closes
"coverage exclusions for generic/async/
reference-returning methods" for coverage mode.
Contracts compiler-integrated proving remains the
named contracts remainder; the clause prover is
unchanged this batch.

## Audit notes (no code change, evidence only)

- HTTP/2: 0-RTT early data is still never sent by
  design in the TLS layer; no other HTTP/2 remainder
  was found closable here without changing that
  design decision.
- Server: WebSocket serving is already integrated
  with the router over plain and TLS listeners
  (closure13); no new server remainder closed.
- Registry: public hosted instance and
  accounts/2FA/OAuth/trusted publishing remain
  external; no local registry remainder was closed.
- Self-host parity: the property-override fix is
  Stage 0; the self-host checker has its own property
  path and parity for this fix was not verified here
  (no gen-1 build this batch) — parity remains named,
  not claimed.

## Remainders after this batch, by name

- **Stage 4** — SQLite: recursive CTEs, window
  functions, subqueries over views/virtual tables,
  ambiguous join columns, FTS index DML, dbstat,
  `-shm`, whole-image storage, complex-view OLD-row
  enumeration, INSERT OR / ON CONFLICT into views.
  MQTT: clustering; bridge SCRAM-PLUS (no
  peer-certificate hash surface on bridge sides).
  Game: NAT traversal/matchmaking (application).
  Geo: polygon/gazetteer data and services
  (external). Inheritance: self-host parity (incl.
  property overrides, async/by-value), struct-pattern
  `let ... else`, compile-time reflection same-file
  limit, associated virtual methods,
  separately-compiled vtable ABI.
- **Stage 5** — HTTP/2 0-RTT (never sent by design);
  self-host langtools parity tail, checker
  gradual-typing gaps, imported-body rechecking.
- **Stage 6** — SQLite `-shm` live maintenance;
  constant-time audit beyond the comparisons fixed
  here; Ed448 is TLS 1.3-only.
- **Stage 7** — registry hosted instance/accounts
  (external); JPEG SOF11/hierarchical/
  progressive-arithmetic (media track, untouched);
  plugin runtime isolation; contracts
  compiler-integrated proving.
- Blocked, untouched: `yev.net` runtime UTS #46/DNSSEC,
  `yev.device` / `yev.media`. Phone/device proof last.
