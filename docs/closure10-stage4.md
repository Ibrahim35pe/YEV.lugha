# Closure batch 10 — track D, stage 4

Worktree `yev-closure10-stage4`, branch `closure10-stage4`,
from `89e2391` (closure batch 9 merged). Additions only,
local commit only, **no push**. Phone/device proof remains
the last stage and is not claimed here.

Evidence: `scripts/check_closure10_stage4.py` **316/316**
(Python `sqlite3` in both directions, raw MQTT packets from
Python over `ssl` with an openssl-generated CA, mpmath
high-precision geodesic reference) plus the outside trial
`examples/closure10_stage4.yev`, built and run, with its
database verified by Python. Regressions:
`check_sqlite_write` 511 YEV + 341 Python checks, 0 failures
(its WITHOUT ROWID / expression-index expectations updated
from refusal to supported behaviour);
`check_closure_stage4` 98/98; `check_mqtt5` 87/87;
`cargo fmt --check` clean; `cargo clippy --release --
-D warnings` clean; `cargo test --release` 99/99. Geo accuracy against the mpmath
reference: max distance error 0.000001 m, max bearing error
0.00000050 degrees over the checked cases (the printed
float formatting is the limiting factor).

Counters unchanged: complete here **5**, complete except
device proof **29+**, spec chapters **0/31**, std units
**103**, no stage fully closed. Stage 4 is not closed;
remainders are named at the end.

## SQLite (`std/sqlite_write.yev`, reader in `std/db.yev`)

- **WITHOUT ROWID tables**: create
  (`sqlitew_create_table_without_rowid`, optional STRICT),
  insert/update/delete, composite/DESC/collated primary
  keys stored as an index b-tree in PK order, implicit
  NOT NULL on PK columns, secondary and unique indexes with
  PK tails, generated STORED/VIRTUAL columns, foreign keys
  (cascade update/delete verified), triggers, REPLACE /
  upsert in trigger bodies, VACUUM, ALTER add/rename/drop
  column and rename table. Rowid references and
  rowid-addressed APIs refuse by name, as SQLite does.
  A table-constraint `PRIMARY KEY(id)` on a sole INTEGER
  column is now a rowid alias, matching SQLite (this fixed
  an orphan-autoindex bug found by the check).
- **Expression and partial indexes**: creation via
  `sqlitew_create_index_expr` (expression key parts with
  COLLATE/ASC/DESC/NULLS modifiers, partial WHERE),
  maintenance on every insert/update/delete path, unique
  conflicts reported as SQLite reports them
  (`UNIQUE constraint failed: index '<name>'`), partial
  inclusion transitions, VACUUM and ALTER interactions.
  ALTER ADD COLUMN now inserts the new column definition
  before table constraints in the stored schema SQL
  (SQLite rejects a column definition after
  `PRIMARY KEY (...)`); found by this batch's check.
- **Views and INSTEAD OF triggers**: `sqlitew_create_view`,
  `sqlitew_drop_view` (drops its INSTEAD OF triggers),
  insert/update/delete through views firing INSTEAD OF
  triggers with `changes = 0` as SQLite reports, WHEN and
  UPDATE OF relevance, trigger bodies targeting views,
  INSERT ... SELECT from a simple view. BEFORE/AFTER on a
  view and INSTEAD OF on a table are refused with SQLite's
  messages. Named subset: UPDATE/DELETE enumerate OLD rows
  only for simple views (`SELECT ... FROM one table
  [WHERE ...]`); complex views insert through their
  trigger but update/delete refuse by name. INSERT OR /
  ON CONFLICT into a view refuse by name.
- **Auto/incremental vacuum**: pointer-map maintenance
  (recomputed from schema roots, b-trees, overflow chains
  and freelist before every persist), modes 0/1/2,
  `sqlitew_create_auto_vacuum`, `sqlitew_set_auto_vacuum`,
  `sqlitew_incremental_vacuum`, verified against Python
  `sqlite3` in both directions including WAL mode, mode
  changes on empty and non-empty databases, and page counts
  past the first pointer-map page. Named subsets: full
  auto-vacuum compacts by rebuild at commit (same file
  result as SQLite's truncation, schema cookie not bumped);
  `sqlitew_set_auto_vacuum` combines the pragma with the
  VACUUM SQLite requires for a mode change on a non-empty
  database.
- **Reader**: `sqlite_index_rows` in `std/db.yev` reads
  index b-trees (interior cells are real entries); for a
  WITHOUT ROWID table it returns raw record order (PK
  columns first). `sqlitew_rows` returns declaration order.

## MQTT broker TLS listener (`std/mqtt_broker.yev`)

Decision: plain and TLS listeners share one broker core and
state (retained messages, sessions, ACLs, persistence,
`$SYS`), as in Mosquitto dual listeners.
`mqtt_broker_serve_tls(port, config, tls_config)` serves
TLS only; `mqtt_broker_serve_dual(plain, tls, config,
tls_config)` serves both; `mqtt_broker_serve` is unchanged
plain behaviour. ALPN defaults to `"mqtt"` unless the
caller's `TlsServerConfig` names another; optional mTLS is
the config's `client_ca_pem` / `require_client_cert`. Each
TLS connection is owned by an actor thread (the only thread
touching its `TlsClient`); the core sends plaintext through
a bounded per-client outbound channel (1024 packets;
overflow disconnects that client rather than stalling the
core), and a core close flushes queued plaintext (e.g. a
DISCONNECT) before closing the TLS session. Handshake
failure closes that socket and the broker keeps serving;
plain MQTT bytes to the TLS port and a wrong CA are both
rejected without killing the broker (checked). Named
limits: the TLS 1.2 session cache is per-connection
(resumption tickets still work with a `ticket_key`), and a
partial TLS record blocks that connection's actor (outbound
drain waits for the record to complete).

## Geo Karney geodesic (`std/geo.yev`)

`geo_karney_inverse` / `geo_karney_direct` implement
Karney's auxiliary-sphere formulation, which converges for
antipodal and near-antipodal points where Vincenty does
not (equator antipode, pole-to-pole, near-antipodal cases
checked). GeographicLib evaluates the distance/longitude
integrals with series in f; here they are evaluated
directly by 10-point Gauss-Legendre quadrature on panels
of at most 0.25 rad, the direct problem Newton-solves the
auxiliary arc from the distance integral, and the inverse
is a two-variable Newton shooting with extra starting
azimuths near the antipode, keeping the shortest solution.
The longitude integrand is used in its algebraically
identical stable form `(2-f) / (1 + (1-f) sqrt(1 + k^2
sin^2 sigma))`, avoiding the 0/0 at pole crossings.
`converged` is true only when residuals are below
2e-13 rad; otherwise the numeric fields are NaN. Pole
starts/ends, meridian, equator, antimeridian, short legs
and 24 random global pairs are checked against mpmath.

## Stage 4 remainders after this batch, by name

- SQLite: virtual tables, subqueries/aggregates in
  CHECK/WHEN/trigger expressions, UTF-16 databases,
  `-shm` wal-index maintenance, whole-image storage
  (single-writer model), complex-view OLD-row enumeration
  and INSERT OR / ON CONFLICT into views (named refusals
  above).
- MQTT: bridging/clustering; enhanced authentication is a
  single configured method with a static
  challenge/expected response (the AUTH flow itself is
  real, including over the TLS listener).
- Geo: Karney is closed for the inverse/direct problems
  above; Vincenty remains available unchanged.
- Everything else in stage 4 is as recorded in
  `docs/closure-stage4.md` and `docs/closure9-stages.md`.
