# Closure batch 11 — track C, stage 4

Worktree `yev-closure11-stage4`, branch `closure11-stage4`,
from `c609300` (closure batch 10 merged). Additions only,
local commit only, **no push**. Blocked tracks not
attempted: `yev.net` runtime UTS #46/DNSSEC, `yev.device`
/ `yev.media`. Phone/device proof remains last.

Batch 10 already closed WITHOUT ROWID, INSTEAD OF
triggers, expression/partial index maintenance,
auto/incremental vacuum, the MQTT broker TLS listener and
Karney geodesic (regression-verified here:
`check_closure10_stage4` 316/316). This batch closes the
remaining stage-4 items named for it: SQLite virtual
tables, game binary replay + networking decision layer,
and server TLS/HTTP2 integration.

Evidence: `scripts/check_closure11_stage4.py` **104/104**
(Python `sqlite3` both directions, independent Python
decoders for the replay/net wire formats, Python `ssl`
plus curl/nghttp2 for HTTP/2) plus the outside trial
`examples/closure11_stage4.yev`. Regressions:
`check_closure10_stage4` 316/316, `check_closure_stage4`
98/98, `check_sqlite_write` 511 YEV + 341 Python checks
0 failures, `check_mqtt5` 86 checks 0 failures,
`cargo fmt --check` clean (no Rust changes).
`check_engines4` fails in its all-std coexistence probe
on a pre-existing duplicate `RegexBytes` definition
(`std/regex.yev` vs `std/regex_bytes.yev`), reproduced
unchanged at `c609300`; not touched by this batch.

Counters unchanged: complete here **5**, complete except
device proof **29+**, spec chapters **0/31**, std units
**103**, no stage fully closed.

## SQLite virtual tables (`std/sqlite_write.yev`)

`sqlitew_create_virtual_table(db, name, module, args)`
for the modules Python sqlite3 ships:

- **rtree / rtree_i32 — full DML.** Create (with
  auxiliary `+col` columns), insert / insert_cols /
  insert_many, update/delete by where and by rowid,
  rows/count, drop, rename, VACUUM. Shadow tables are
  maintained in SQLite's own format: node blobs
  (depth/ncell header, i64 id + float32/int32 bounds per
  cell, zero-padded to `min(page_size-64, 4+51*cell)`
  bytes — the node size SQLite computes, verified at
  page sizes 512–4096, 1–5 dimensions), `_rowid`
  id→leaf (+aux), `_parent`. Maintenance is a
  deterministic rebuild per mutation (entries sorted by
  first-dimension centre, packed bottom-up, root nodeno
  1); the tree is valid rather than byte-identical to
  SQLite's incremental splits — SQLite range queries,
  further DML and `integrity_check` pass on it, and YEV
  DML works on Python-built trees (checked both ways,
  300 rows at page size 512 so the tree is multi-level).
  SQLite semantics matched: auto-id, NULL coordinate → 0,
  numeric-text conversion, `UNIQUE constraint failed:
  r.id`, `rtree constraint failed: r.(x0<=x1)`.
- **fts5 / fts4 / fts3 — creation in SQLite's exact
  shadow schema** (normal, contentless `content=''`,
  external-content; `_data`/`_idx`/`_content`/`_docsize`/
  `_config` with SQLite's initial rows, fts4/3
  `_segments`/`_segdir` (+autoindex)/`_docsize`/`_stat`),
  drop (shadows removed), rename (shadows + segdir
  autoindex move), VACUUM, and content rows read through
  `sqlitew_rows`/`sqlitew_count` (external content reads
  the content table). Option validation matches SQLite
  (`detail=`, `columnsize=`, tokenizer names, unrecognized
  options). A database YEV creates is immediately usable
  by SQLite: Python inserts and MATCH queries verified
  for fts5 normal/contentless/external and fts3.
  **Named remainder:** DML into the FTS index itself
  (segment format) is refused by name; contentless rows
  are unreadable by construction and refuse by name.
- **dbstat** — create/drop/rename/VACUUM; SQLite
  computes the table from the b-trees (verified
  queryable). `sqlitew_rows` refuses by name.
- Unknown modules parse (VACUUM preserves them) but
  create/DML/drop refuse with `no such module: X`, as
  SQLite does. Index/alter on a virtual table refuse
  with SQLite's messages.

## Game (`std/game.yev`)

- **Binary replay `YEVREPLAY2`**: magic, version, flags,
  frame count, seed, run-length-encoded frames (varint
  run/buttons, zigzag-varint axis milli-units), CRC-32
  trailer. `game_replay_encode_binary` /
  `game_replay_decode_binary`; decode refuses bad
  magic/version/flags, truncation, trailing bytes, CRC
  mismatch, zero runs, run-sum mismatch and out-of-range
  axes by name. Verified against an independent Python
  encoder/decoder in both directions. The text
  `YEVREPLAY1` format is unchanged.
- **Networking decision layer**: deterministic lockstep
  with input delay (neutral primed frames), prediction
  (repeat last confirmed remote input), rollback on
  misprediction, stall when the unconfirmed gap exceeds
  the rollback window, per-frame input checksum desync
  detection, ack/ack-bits bookkeeping, peer-left and
  timeout decisions. Wire format `YEVN` packets (kind,
  sender, seq, ack, ack_bits, frame, up to 16 redundant
  inputs, checksum frame/value, CRC-32) with strict
  decode. This is decision/state logic only — sockets
  and transport stay with the application (`std/net`,
  `std/quic`), as with the device decision layers.
  Verified: two-peer simulation at 3-tick latency with
  every 5th packet dropped (redundancy recovers),
  rollbacks occur, confirmed frames advance past 80 with
  no desync; stall/desync/bye/timeout decisions checked;
  packet bytes decoded independently in Python.

## Server TLS/HTTP2 (`std/server.yev`)

`server_serve_tls_n` (sequential) and
`server_serve_tls_concurrent_n` (thread per connection,
bounded) serve the **same** `Server` router/middleware
over TLS. ALPN defaults to `["h2", "http/1.1"]` when the
caller's `TlsServerConfig` names neither; a caller-named
ALPN is respected; mTLS/SNI/tickets are the config's.
HTTP/1.1 over TLS keeps the plain framing decisions and
limits (keep-alive, chunked bodies, 100-continue,
431/413/400/501). HTTP/2 streams dispatch through
`server_dispatch` (route params, query, headers via
`headers_raw` with host from `:authority`, 404/405/
OPTIONS, middleware); response `extra_headers` carry
over lowercased minus connection-specific fields.
Credentials are validated before listening; handshake
failures (plain garbage, wrong CA) close that connection
and the server keeps serving. Counts in the `*_n`
functions are connections, since h2 multiplexes.
Verified with Python `ssl` (h1 chunked + keep-alive
pipelining) and curl/nghttp2 (h2 GET with route param
and query), wrong-CA rejection, concurrent serving.

## Stage 4 remainders after this batch, by name

- SQLite: FTS index DML (segment format) and dbstat rows
  through this writer (named refusals above);
  subqueries/aggregates in CHECK/WHEN/trigger
  expressions, UTF-16 databases, `-shm` wal-index
  maintenance, whole-image storage (single-writer model),
  complex-view OLD-row enumeration, INSERT OR /
  ON CONFLICT into views.
- MQTT: bridging/clustering; enhanced authentication is
  a single configured method with a static
  challenge/expected response.
- Game: continuous time-of-impact for rotating bodies
  (substepping documented); networking transport/NAT is
  application work over the decision layer; window/input
  hardware is device proof, last.
- Server: WebSocket-over-TLS serving loop (plain
  WebSocket loop exists; TLS loop not integrated);
  HTTP/2 server push from the router.
- Geo: timezone/geocoding data and services.
- Inheritance: as recorded in `docs/closure-stage4.md`.
