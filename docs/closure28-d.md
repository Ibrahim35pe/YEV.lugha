# Closure28 track D — Stage 4 remainders

Base `6f6b6e2`, branch `closure28-d`. Additions only, no
new std units, no push. Blocked tracks untouched
(`yev.net` UTS #46/DNSSEC, `yev.device`/`yev.media`,
Stage 1 self-host track). Phone/device proof last;
everything below is headless/loopback proof, not phone
proof.

Stage 4 closable-here remainders per
`docs/closure26-audit.md`: **14 before**. One of the 14
(inheritance self-host parity) was explicitly skipped as
blocked for this track. Of the other 13, this batch
closes 11 in full here and closes the write half of
whole-image storage, whose in-memory page image on open
remains. So: **14 before, 2 after** — inheritance
self-host parity (blocked, skipped) and the in-memory
page image on open. That does not close Stage 4 in
full: device/phone proof remains excluded, and the two
items above remain.

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.**

Evidence: `scripts/check_closure28_d.py` — **92/92**
(sequential, Python `sqlite3` and live loopback
oracles) and the outside-developer trial
`examples/closure28_d.yev`. Regressions:
`check_closure20_b.py` 57/57, `check_closure17_b.py`
128/128 (its two bridge-PLUS validation markers
updated to the auto-derive semantics),
`check_closure12_stage4.py` 72/72.
`cargo test --release` 148 passed, `cargo fmt --check`
clean.
Audit note: the closure26 audit predated closure26-A,
so busy-timeout retry for `-shm` locks and explicit WAL
reader registration already existed in the base; this
batch extends both (writer flock, reader-handle
auto-registration) rather than adding them from scratch.

## Closed here

### 1. SQLite FTS index DML (`std/sqlite_write.yev`)

Insert/update/delete (full-row, named-column, many,
where, rowid) now maintain the FTS segment index in
SQLite's own format for fts5/fts4/fts3: normal content
(rebuild from content rows), external content and
contentless (append insert/delete-marker segments, so
index/content divergence is preserved exactly as
SQLite preserves it). Tokenizers: unicode61 (diacritic
removal modes, tokenchars/separators), ascii, simple,
porter (Porter 1980 stemming over the configured base),
trigram. Options: `detail=full/column/none`,
`columnsize=0` (no `_docsize` shadow is created, as in
SQLite), `matchinfo=fts3` (likewise), prefix indexes,
UNINDEXED/NOTINDEXED columns. Duplicate rowid is
`constraint failed`; contentless UPDATE/DELETE are
refused by name, as in SQLite. Named refusals remain
for `categories=`, `languageid=`, `compress=`/
`uncompress=`, `order=`, unknown tokenizers/options,
and the FTS special-insert column
(`INSERT INTO f(f) VALUES('delete', …)` through the
structured API). Verified both directions against
Python sqlite3: YEV-written indexes MATCH (term,
phrase, column filter, prefix), pass
`integrity-check`, and accept further SQLite DML;
Python-written indexes accept YEV DML and then MATCH.

### 2. Snapshot view materialisation

Subquery/view snapshots are demand-driven:
`sqlitew_snapshot_build_for` materialises only the
tables/views the statement text references (bare and
quoted identifiers; string literals skipped), plus
transitive view dependencies and the synthetic
`sqlite_schema`/`sqlite_master`. An unreferenced broken
view no longer affects a subquery; referenced view
chains and quoted identifiers still resolve. The
full-schema `sqlitew_snapshot_build` remains for
compatibility.

### 3. Recursive-CTE row cap

The fixed 1,000,000-row cap is gone: the default is
unlimited, matching SQLite.
`sqlitew_set_recursive_cte_limit(db, n)` opts into a
cap (0 = unlimited, negative refused by name); the
error names the configured limit. The limit propagates
through trigger, subquery, and view evaluation.

### 4. MQTT clustering (`std/mqtt_broker.yev`)

Core-integrated cluster links: nodes link as MQTT
clients of each other (`cluster_node_id`,
`cluster_peers` full mesh, optional link credentials).
Local publishes and retained messages replicate to
every peer exactly once (link clients are excluded
from live delivery; retained arrives via the
subscribe-time path; origin-only forwarding prevents
mesh relay). Persistent sessions sync to peers —
including offline-queue updates after teardown — so a
client can resume on another node with its queue;
connecting on one node takes over the same client id
on the others (DISCONNECT 0x8E, will discarded).
Verified live on a 3-node loopback mesh: publish
exactly once per node, retained set/clear replication,
offline resume on a different node, takeover.
Named limits: plain-TCP peer links only (no TLS
cluster links), no relay through a third node when a
direct link is down (outbound channel queues bounded
1024 while reconnecting; overflow and a publish that
fails mid-link drop), shared-subscription groups are
per-node, No Local does not see through a cluster hop,
session sync carries subscriptions + offline
topic/payload/qos/retain (not will, inflight, aliases,
or offline properties/expiry), and ACLs must allow the
link client (`#` subscribe, `$SYS/cluster/*`).

### 5. Bridge PLUS binding auto-derivation

Empty binding data on a SCRAM-SHA-256-PLUS bridge side
now means auto-derive: `mqtt5_connect_tls_with_auth_binding`
hands the callback the tls-server-end-point binding of
the certificate actually presented
(`tls_channel_binding_end_point`, signature-hash aware
with the RFC 5929 SHA-256 upgrade), and an
operator-supplied value still wins. Plain SCRAM over
TLS is not upgraded to PLUS; PLUS with neither derived
nor operator binding fails rather than downgrading.
On the broker side, a TLS listener with SCRAM
verifiers, no operator binding, and no SNI certificate
selection derives the binding from the serving
certificate and offers PLUS; with SNI the presented
certificate varies, so operator binding remains
required there (named). Binding data without PLUS is
still refused; PLUS still requires TLS. Verified live:
broker and bridge both unconfigured, PLUS
authentication and forwarding both directions, plain
SCRAM beside it.

### 6. Game TURN client (`std/game.yev`)

RFC 5766 client over the game UDP transport: Allocate
with 401 long-term-credential challenge
(`MD5(username:realm:password)`, MESSAGE-INTEGRITY,
FINGERPRINT), Refresh including lifetime-0 delete,
CreatePermission, ChannelBind, Send/Data indications,
ChannelData both ways. Verified against a from-spec
Python TURN server on loopback that independently
verifies MESSAGE-INTEGRITY. Named limits: peer
addresses in CreatePermission/ChannelBind/Send are
IPv4 (IPv6 XOR addresses are parsed in responses); no
TURN over TCP/TLS, no ICE agent, no alternate-server
handling beyond error reporting.

### 7. Hole-punch orchestration (`std/game.yev`)

`game_hole_punch` / `game_hole_punch_candidates`:
both peers probe each other's candidates (one
candidate at a time over a connected socket, cycling
the list each round) with a shared
token (`YEVPUNCH1 <token> <seq>`), answer probes with
acks, ignore wrong-token datagrams, and report the
winning candidate (recorded as the transport peer);
`game_hole_punch_keepalive` refreshes the mapping.
Verified with two YEV peers punching simultaneously
and a candidate list whose first entry is dead.
Signaling/matchmaking (exchanging candidates and the
token) remains application work, as before.

### 8. Geo Feature properties preserved (`std/geo.yev`)

`GeoGeometrySet` gains `properties_json`, `id_json`,
and `foreign_json`. Parsing preserves a Feature's
`properties` verbatim (including explicit `null`),
its `id` verbatim, and foreign members plus `bbox`
(RFC 7946 §6.1) on geometries, GeometryCollection,
Feature, and FeatureCollection — per Feature inside a
collection, and on nested geometry members. Invalid
properties (not object/null) and id (not
string/number) are refused by name. Serialization
re-emits everything preserved.

### 9. Separately-compiled vtable ABI

Class ids are stable across compilations: FNV-1a
64-bit over `yev-class-v1\0<name>`, folded to a
positive 63-bit integer, never 0, independent of
declaration/import order; collisions in one program
are E102 naming both classes. `class_id(x)` returns
the dynamic class's id. The ABI (slot 0 `$vtable`,
root-to-leaf flattened fields, parent layout as
subclass prefix, `dyn Trait` box layout, dispatch by
stable-id comparison) is documented in
`docs/INHERITANCE.md`. No dynamic loading of
hierarchies. Inheritance self-host parity remains
blocked/skipped (Stage 1 self-host track).

### 10. `-shm` tails

- **Lock waits / busy-timeout retry:** already present
  for `-shm` write/checkpoint/recover locks
  (closure26-A); now the writer flock
  (`<path>-yevlock`) also retries every 1 ms until the
  handle's busy-timeout deadline instead of failing
  fast; `sqlitew_open_busy(path, ms)` applies the
  timeout from open (journal recovery included).
  Zero timeout still refuses immediately.
- **Reader read-mark registration:** explicit
  registration already present (closure26-A); now
  `sqlitew_open_reader` auto-registers its read
  mark/slot for WAL databases and holds it in the
  handle (`sqlitew_reader_slot`,
  `sqlitew_reader_release_handle`; `sqlitew_close`
  releases before checkpointing). Persisting through a
  registered reader handle is refused by name until
  released. Verified live: a foreign
  `wal_checkpoint(TRUNCATE)` is busy while the YEV
  reader handle is held and succeeds after close.
- **Big-endian wal-index maintained in place:** the
  live `-shm` code detects a big-endian index header
  and maintains header, marks, offset-128 mirror,
  `aPgno`, and `aHash` in big-endian instead of
  rebuilding little-endian. Verified with a
  foreign-file-state fixture (a live index byte-swapped
  to big-endian — this machine's SQLite is
  little-endian, so there is no live big-endian
  connection): YEV commits, the index stays
  big-endian with a valid header checksum and the new
  frame indexed, and SQLite then reads every row.

## Partially closed

### Whole-image storage — write half closed

Rollback-journal commits and WAL checkpoint copies now
write only changed pages when the on-disk image still
matches the handle's committed state (size + header
change counter), followed by truncate + fsync; the
journal is still written before database pages, so
recovery semantics are unchanged. Otherwise they fall
back to the whole-file rewrite.
`sqlitew_last_persist_pages` / `sqlitew_last_persist_bytes`
report what was actually written (a one-row update in
a multi-hundred-page database persists a handful of
pages; verified against Python sqlite3 integrity and
data). **Remaining:** opening a database still reads
the whole main file/WAL into an in-memory page image;
there is no paged/lazy reader yet. That is the named
remainder for this item.

## Remaining after this batch

Stage 4 closable-here: **2**.

1. Inheritance self-host parity — blocked (Stage 1
   self-host track), skipped by instruction, not
   attempted.
2. Whole-image storage, read half — in-memory page
   image on open; a paged/lazy reader is still needed
   for large-database work.

Plus the standing exclusions that were never counted
as closable here: device/phone proof last, and the
named per-feature limits above (TURN IPv6 peer
encoding/TCP/TLS/ICE, cluster TLS links/relay/shared
groups, SNI PLUS auto-derivation, FTS
categories/languageid/compress/order/special-insert).
