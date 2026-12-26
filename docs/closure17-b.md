# Closure batch 17, track B — stages 4–7 remainders

Worktree `yev-wt17-b`, branch `closure17-b`, from
`7d03e19` (closure batch 16 merged counters). **No new
std units** (still 118). Additions only; existing entry
points keep their behaviour (plain SCRAM bridge sides,
exact struct-pattern `let ... else` refusal, plain
`yevc check`, non-recursive CTEs, qualified join
columns). Local commit only, **no push**. Blocked
tracks not attempted: `yev.net` runtime UTS #46/DNSSEC,
`yev.device` / `yev.media`. Phone/device proof remains
last.

Evidence: `scripts/check_closure17_b.py` **128/128**
(sequential), with Python `sqlite3` as the independent
SQLite reference (same schema/rows, values and error
strings compared query by query, resulting database
`integrity_check` clean), a live MQTT bridge whose
remote side is TLS + SCRAM-SHA-256-PLUS with the real
SHA-256 tls-server-end-point hash of the test
certificate, and the outside trial
`examples/closure17_b.yev`. `cargo fmt` clean;
`cargo test` **117 passed, 0 failed** (including 4 new
contract-prover unit tests). Regressions, sequential:
`scripts/check_closure16_b.py` **73/73**,
`scripts/check_closure15_b.py` **185/185**,
`scripts/check_closure11_stage4.py` **104 checks,
0 failures** (release `yevc`),
`scripts/check_inheritance.py` **60 checks passed**,
`scripts/check_contracts7.py` **65/65**.

Counters unchanged: complete here **5**, complete
except device proof **30 by name** (closure16 merge),
spec chapters **0/31**, std units **118**, no stage
fully closed. This batch closes named remainders
inside stages 4–7; it does not close a stage, and no
component is reclassified without the evidence below.

## Stage 4/6 — SQLite join columns, views, virtual tables, recursive CTEs

In `std/sqlite_write.yev`'s subquery/trigger engine:

- **Ambiguous unqualified join columns** now produce
  SQLite's `ambiguous column name: <name>` instead of
  silently reading the first factor — in select items,
  WHERE, GROUP BY, HAVING and join ON, including when
  the join yields no rows (lexical scan) and for the
  `rowid`/`oid`/`_rowid_` pseudo-columns when more
  than one factor carries a rowid. Qualified names
  resolve against their own factor only (`a.y` where
  `y` is `b`'s column is `no such column: a.y`), and
  correlated outer references skip the current join
  factors. This closes "ambiguous unqualified join
  columns".
- **USING/NATURAL coalescing**: `NATURAL [LEFT|RIGHT|
  FULL|INNER|CROSS] JOIN` is supported (ON/USING after
  NATURAL refused as SQLite refuses it); USING/NATURAL
  columns read the first non-NULL factor value
  (RIGHT/FULL included) and `SELECT *` hides the
  right-side duplicates, matching SQLite.
- **Subqueries over views**: snapshot building
  materialises views in dependency order — view-on-view,
  explicit view column lists, `WITH [RECURSIVE]` and
  `VALUES` view bodies (creation accepts them too,
  never as "simple" views), circular views reporting
  `view <name> is circularly defined` only when
  referenced, and a view over a missing table failing
  only the subquery that references it. View/derived
  `rowid` reads NULL; a CTE has no `rowid` column.
  Named model limit: views materialise when a
  statement snapshot is built (SQLite is lazier); the
  snapshot already loads table rows the same way.
  This closes "subqueries over views".
- **Subqueries over readable virtual tables**: rtree
  and FTS with content/external content are read into
  the snapshot; dbstat, contentless FTS and unknown
  modules stay refused by name. `sqlite_schema` and
  `sqlite_master` are queryable with real rowids.
  This closes "subqueries over virtual tables" for
  the readable modules; FTS index DML and dbstat rows
  remain named remainders.
- **Recursive CTEs**: `WITH RECURSIVE` (and recursion
  without the keyword, as SQLite allows) with
  working-table iteration, `UNION` deduplication
  against all rows produced, multi-column CTEs,
  VALUES anchors, earlier CTEs feeding the anchor,
  tree walks joining the recursive term to a table,
  and SQLite's error forms (`circular reference`,
  `multiple recursive references`, `recursive
  aggregate queries not supported`, column-count
  wording). Named limit: a 1,000,000-row cap with a
  named error keeps a non-terminating recursion from
  running forever in a trigger; SQLite itself has no
  cap. `VALUES` also works as a select core, compound
  core and `IN (VALUES ...)` list. This closes
  "recursive CTEs".

Remainders: window functions, FTS index DML, dbstat
rows, `-shm` wal-index/live maintenance, whole-image
storage, complex-view OLD-row enumeration, INSERT OR /
ON CONFLICT into views, plus the two named model
limits above (snapshot view materialisation,
recursive-CTE row cap).

## Stage 4 — MQTT bridge SCRAM-SHA-256-PLUS

The bridge can now authenticate either side with
`SCRAM-SHA-256-PLUS` (`std/mqtt_broker.yev`):
`local_scram_channel_binding_data` /
`remote_scram_channel_binding_data` carry the raw
tls-server-end-point hash bytes, computed by the
operator who owns the certificate — the same model as
the broker's `scram_channel_binding_data`; the bridge
does not derive the hash from the peer certificate
itself. Validation requires username/password with no
static auth data (as plain SCRAM), TLS on that side,
and non-empty binding data for PLUS, and refuses
binding data without PLUS so a half-configured side
never silently downgrades. The connect path sends the
`p=tls-server-end-point,,` gs2 header and the pinned
`c=` value; plain SCRAM is byte-identical to before.
Verified live: local plain broker + remote TLS broker
offering PLUS, bridge forwarding both ways
(`got_remote remote/temp=21`, `got_local
local/hum=40`, `bridge_stats ok=true in=1 out=1`).
This closes "bridge SCRAM-PLUS (no peer-certificate
hash surface on bridge sides)" in the operator-supplied
model. Remainder: clustering.

## Stage 4/5 — inheritance downcast struct-pattern `let ... else`

`let Dog { breed, .. } = animal else { return
"not-dog"; };` now compiles and runs both paths: the
parser's refutability check treats a struct pattern
naming a class with a parent as a downcast pattern
(it knows the hierarchy from declarations and the
loader seed). Exact struct patterns with `else` are
still refused ("this pattern always matches").
Named caveat: the parser does not know the scrutinee
type, so an exact-subclass scrutinee may leave the
`else` dead; the desugaring still type-checks. This
closes "struct-pattern `let ... else`" for the Stage 0
compiler; self-host parity for it remains named.

## Stage 7 — contracts compiler-integrated proving

`yevc check --prove-contracts <file.yev>` (opt-in;
plain `check` unchanged, the flag is rejected for
other commands) proves the root file's `ensures`
clauses after the normal frontend succeeds
(`src/contract_prove.rs`): free functions, impl
methods and non-abstract class methods, symbolic
execution over linear integer expressions
(let/assignment, if/else, guard, early return,
`old(...)`, `result`, `abs`/`min`/`max`/`clamp`),
boolean formulas in DNF, Fourier–Motzkin elimination
over the rationals. Verdicts are `proven`, `refuted`
(exit 1) or `unproven (<named construct>)`, with a
summary line. Named limits, stated plainly: the model
is mathematical integers — machine overflow is not
modelled — so a `proven` clause does **not** elide
its runtime check; only the root file is proven
(imported declarations keep runtime checks); caps
overflow to `unproven`, never to a guessed verdict.
This closes "contracts compiler-integrated proving"
within that model; proving beyond linear integer
arithmetic remains named.

## Audit notes (no code change, evidence only)

- Geo/game/graphics3d: no further remainder in those
  areas was closable here without external data or
  services; boundary-polygon/gazetteer data, geocoding
  and timezone services stay external (decision layers
  only), NAT traversal/matchmaking stay application
  work.
- Plugin runtime isolation remains a named remainder:
  no YEV std process-exec surface exists to run plugin
  source in a separate process from `std/plugin.yev`;
  the existing sandbox is a lexical/load-time audit and
  is not claimed as runtime isolation.
- HTTP/2 0-RTT early data is still never sent by
  design; registry public hosted instance/accounts
  remain external.

## Remainders after this batch, by name

- **Stage 4** — SQLite: window functions, FTS index
  DML, dbstat rows, `-shm` wal-index, whole-image
  storage, complex-view OLD-row enumeration, INSERT OR
  / ON CONFLICT into views; snapshot view
  materialisation and the recursive-CTE row cap as
  named model limits. MQTT: clustering; bridge PLUS
  binding data is operator-supplied, not auto-derived
  from the peer certificate. Game: NAT
  traversal/matchmaking (application). Geo:
  polygon/gazetteer data and services (external).
  Inheritance: self-host parity (incl. downcast
  struct-pattern `let ... else`, async/by-value),
  associated virtual methods, separately-compiled
  vtable ABI, compile-time reflection same-file limit.
- **Stage 5** — HTTP/2 0-RTT (never sent by design);
  self-host langtools parity tail, checker
  gradual-typing gaps, imported-body rechecking.
- **Stage 6** — SQLite `-shm` live maintenance;
  constant-time audit beyond fixed comparisons;
  Ed448 is TLS 1.3-only.
- **Stage 7** — registry hosted instance/accounts
  (external); JPEG SOF11/hierarchical/
  progressive-arithmetic (media track, untouched);
  plugin runtime isolation; contracts proving limited
  to the root-file linear integer model (overflow
  unmodelled, runtime checks retained).
- Blocked, untouched: `yev.net` runtime UTS #46/DNSSEC,
  `yev.device` / `yev.media`. Phone/device proof last.
