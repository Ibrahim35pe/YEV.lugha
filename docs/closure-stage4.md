# Closure stage 4 — SQLite / MQTT / geo / game / server / inheritance remainders

Batch: `closure5-stage4` worktree from `d35cdf2`, local only,
no push. Phone/device proof deferred to the last stage, as
ordered. Enumeration against both specification PDFs
(`YEV_Specification_Draft_0_2_AR.pdf`,
`YEV_Mobile_Extensions_Specification_0_1_AR.pdf`) plus the
named remaining lists in `docs/DEEPEN4_WAVE.md`,
`docs/INHERITANCE.md`, `docs/WAVE4_ENGINES.md` and
`docs/WAVE6_SQLITE.md`.

Spec grounding: geo/game/server are named only as future
specialized packages in §20.17 (`yev.geo`, `yev.game`,
`yev.server`); the mobile document puts building a server
outside YEV Mobile scope and connecting to one inside it.
Inheritance is chapter 9 (single class inheritance, traits
for composition, `final`/`abstract`/`sealed`, visibility,
constructors/initializers/destructors under RAII). SQLite
and MQTT remainder lists come from the wave documents.

Classification key: **(1)** complete here, **(2)** complete
except device/external proof, **(3)** remainders closable
here remain (named below). Chapter count unchanged:
**0 of 31** complete in the documents' full sense.
`std/` units unchanged at 99 (additions appended to
existing units).

## Implemented

### SQLite (`std/sqlite_write.yev`)

- STORED generated columns: parsed, created through
  `sqlitew_column_generated`, computed on insert/update in
  declaration order (may reference earlier generated
  columns), affinity applied; explicit INSERT/UPDATE into a
  generated column refused with SQLite's message shape.
  VIRTUAL generated columns were refused by name on write
  at stage 4; stage 6 computes them (not stored), and the
  stage-4 check now verifies that superseding behaviour.
  (Closure batch 7 restored this stage's DEFAULT-expression,
  trigger-conflict/SELECT/upsert and generated/STRICT code
  beside stage 6 after a merge dropped it.)
- DEFAULT expressions evaluated on insert, including
  `CURRENT_DATE`/`CURRENT_TIME`/`CURRENT_TIMESTAMP`
  (UTC, civil-from-days from `time_ms()`).
- STRICT tables writable: type enforcement after affinity
  with SQLite's error messages
  (`cannot store TEXT value in BLOB column t.d`), integral
  REAL → INTEGER and INTEGER → REAL conversions.
- Trigger bodies: `REPLACE INTO`,
  `INSERT OR REPLACE/IGNORE/ABORT/FAIL/ROLLBACK`,
  multi-row `VALUES`, `INSERT ... SELECT ... FROM ... WHERE`
  (and without `FROM`), and `ON CONFLICT [(cols)] DO
  NOTHING / DO UPDATE SET ... [WHERE ...]` with
  `excluded.col`. REPLACE deletes conflicting rows through
  the full delete path (indexes rebuilt).

### MQTT client (`std/mqtt5.yev`)

- MQTT over TLS (`mqtt5_connect_tls`): verified TLS client,
  ALPN `mqtt`, mandatory certificate + hostname
  verification, no skip-verify. QoS 0/1/2 publish,
  subscribe, inbound queue with PUBACK/PUBREC/PUBCOMP,
  ping, disconnect.
- Reconnecting session (`Mqtt5Session`): exponential
  backoff (`mqtt5_backoff_ms`), resubscribe on reconnect,
  outbox flush in order.
- Disk-persisted offline queue (`YEVQ1` binary format,
  arbitrary payload bytes, atomic write-temp-fsync-rename):
  QoS 1/2 publishes while disconnected are queued and
  persisted; QoS 0 while disconnected is an explicit
  error, never silently dropped.

### MQTT broker (`std/mqtt_broker.yev`)

- ACLs: `username|filter|access|effect` rules, first match
  wins, deny-by-default when rules exist; denied publish
  answers PUBACK/PUBREC reason 135, denied subscribe
  SUBACK 135, denied QoS 0 dropped with connection up.
- Persistence (`YEVB1`, atomic replace): retained
  messages and persistent sessions (subscriptions +
  offline queue, expiry as remaining time quantized to
  seconds) survive restart; session-present is reported.
  Message properties are not persisted.
- `$SYS/broker/uptime`, `clients/connected`,
  `messages/received`, `retained/count` published to
  matching subscribers every `sys_interval_ms`.

### Geo (`std/geo.yev`)

- UTM forward/inverse (WGS84 USGS series), Norway/Svalbard
  zone exceptions; latitude outside [-80, 84] refused by
  name (UPS not implemented).
- GeoJSON (RFC 7946) Point/LineString/Polygon encode and
  parse, Feature wrapping, polygon holes via ring starts,
  `[lon, lat]` order, nesting/range validation; altitude
  (3-element positions) refused.
- WKT (ISO 19125) POINT/LINESTRING/POLYGON encode/parse
  with holes; `EMPTY` refused by name.

### Game (`std/game.yev`)

- Oriented boxes: SAT collision with MTV depth and normal,
  corners, point containment.
- Rotating rigid bodies: gravity, integration, pairwise
  OBB positional correction split by inverse mass, normal
  impulse with restitution, angular impulse/inertia,
  Coulomb friction clamped by the normal impulse.
- Distance joints: position projection, stiffness in
  (0, 1], inverse-mass split.
- Deterministic input/replay: button constants, pressed /
  just-pressed edges, `YEVREPLAY1` encode/decode.

### Server (`std/server.yev`)

- Concurrent serving (`server_serve_concurrent_n`): thread
  per connection, cloned routes/middlewares, bounded
  in-flight connections, returns after N responses total.
- Read timeout (`ServerOptions.read_timeout_ms`): an idle
  or silent client is dropped instead of blocking.
- Gzip: DEFLATE fixed-Huffman + greedy LZ77, CRC32,
  `server_gzip_response` honoring `Accept-Encoding`
  (body ≥ 64 bytes, sets `Content-Encoding`/`Vary`).
- WebSocket (RFC 6455): SHA-1, base64, accept key,
  upgrade detection/handshake, server frame encoder,
  client frame decoder requiring masking and rejecting
  reserved bits/opcodes and fragmented/oversized control
  frames, incomplete-vs-error distinction.

### Inheritance (parser/checker/YIR/LSP)

- `init(params) { ... }` initializer in classes and
  inherent impls (chapter 9): desugars to
  `fn new(params) -> Self`; `super(...)` chaining and field
  defaults work unchanged; generic classes included.
  `self` parameter, async/generator/lazy init and a wrong
  explicit return type are rejected (E002). The formatter
  prints the desugared `pub fn new(...) -> Self` form,
  idempotently.
- Runtime reflection: `class_parent_name(&value)` and
  `class_ancestors(&value)` (dynamic class chain, e.g.
  `"Puppy,Dog,Animal"`; root parent is `""`), beside the
  existing `class_name`/`is_a`/`downcast`. Non-class
  arguments rejected (E102); LSP completions added.

## Independent verification

`scripts/check_closure_stage4.py` — **97/97 checks passed**.
References independent of the implementation:

- Python `sqlite3` (3.45.1) in both directions: Python
  creates STRICT/generated/default/trigger schema, YEV
  writes, Python verifies rows, `integrity_check`, and
  recomputes generated columns on its own update; YEV
  creates a generated/default table and Python inserts
  into it.
- A from-spec Python MQTT 5.0 peer (plain and over Python
  `ssl` with an openssl CA + leaf): reconnect/resubscribe/
  flush, offline queue across separate YEV processes, TLS
  publish/subscribe/receive/ping, wrong-CA refusal. Raw
  Python MQTT clients against the YEV broker for ACL
  denials (reason 135), `$SYS` delivery, and retained +
  session survival across broker restart.
- Python UTM series and SAT implementations, Python
  `json`/`gzip`, the RFC 6455 accept-key vector, real
  sockets for concurrent serving (4×400 ms handlers finish
  in parallel) and read-timeout dropping a silent client.

Outside-developer trial: `examples/stage4_closure.yev`
(geo, game, server, MQTT offline queue, inheritance,
SQLite) builds and runs native; its database is verified
by Python `sqlite3` in the check script.

Regression: `cargo test --release` 90 passed,
`cargo clippy --release -- -D warnings` clean,
`cargo fmt --check` clean; existing checks re-run green:
`check_sqlite_write` (511 + 341, 0 failures),
`check_mqtt5` (86, 0 failures), `check_inheritance` (60),
`check_engines4` (incl. 99-module coexistence).

## Classification and named remainders

- **SQLite — (3).** Still closable here and not done:
  WITHOUT ROWID and virtual tables,
  INSTEAD OF triggers on views,
  subqueries/aggregates in CHECK/WHEN/trigger expressions,
  expression/partial index maintenance, auto-vacuum /
  incremental-vacuum, UTF-16 databases, `-shm` wal-index
  maintenance and concurrent writers, whole-image-in-memory
  storage. STRICT support is for writing existing STRICT
  tables; there is no YEV API to create one yet.
- **MQTT client/session/TLS — (2).** Logic complete and
  verified against independent peers here; proof against a
  real external broker and on device is deferred.
  Enhanced AUTH is not wired through the TLS wrapper, and
  topic-alias handling there is minimal.
- **MQTT broker — (3).** No TLS listener, no
  bridging/clustering, offline queue unbounded, message
  properties not persisted, single configured enhanced-auth
  method.
- **Geo — (3).** No Karney geodesic (Vincenty
  near-antipodal non-convergence still reported), no UPS,
  no timezone/geocoding data or services.
- **Game — (3).** No ECS, no networking/multiplayer, no
  continuous time-of-impact solver for rotating bodies
  (substepping is the documented approach), text replay
  format only. Window/input hardware backend is device
  work, deferred with phone proof.
- **Server — (3).** TLS and HTTP/2 remain the separate
  `std/https.yev` / `std/http2.yev` units; WebSocket is
  handshake + frame codec, not yet a long-lived serving
  loop integrated into HTTP dispatch.
- **Inheritance — (3).** No pattern-matching downcast, no
  general RTTI/metadata beyond name/parent/ancestors/
  `is_a`/`downcast`, compile-time reflection same-file
  limit, async/by-value/associated methods cannot be
  virtual, closed-world dispatch with no separately
  compiled vtable ABI, self-host parity for `init` and the
  new reflection builtins not done, an abstract class
  `init` constructing itself is rejected, and the
  formatter prints `init` in its desugared `fn new` form.
  Multiple class inheritance and container covariance are
  absent by design (chapter 9).
