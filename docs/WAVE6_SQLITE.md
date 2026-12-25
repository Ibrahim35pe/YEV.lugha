# YEV wave 6 track 4: SQLite WAL + triggers/FK/CHECK

Scope: `std/sqlite_write.yev` (writer) and the WAL replay half
of `std/db.yev` (reader), verified against Python `sqlite3`
(3.45.1) in both directions by `scripts/check_sqlite_write.py`.

## Criteria (declared up front)

SQLite documented behavior + competitor parity:

1. WAL mode: real write-ahead log file format (header, salts,
   cumulative checksums, commit frames), journal-mode
   switching both ways, checkpointing (explicit, auto at a
   configurable threshold, on close), recovery from torn /
   corrupt / uncommitted WAL tails, readers not blocking the
   writer within a stated model.
2. CHECK enforcement on insert/update, named and unnamed,
   NULL passes, SQLite error messages.
3. FOREIGN KEY enforcement under a `foreign_keys` toggle
   (default off, as in SQLite): child existence, parent
   NO ACTION / RESTRICT / CASCADE / SET NULL / SET DEFAULT,
   composite and self-referencing keys, deferred constraints
   checked at COMMIT.
4. Trigger firing: BEFORE/AFTER INSERT/UPDATE [OF]/DELETE,
   WHEN, body INSERT/UPDATE/DELETE/SELECT,
   RAISE(ABORT/FAIL/IGNORE/ROLLBACK), recursive_triggers
   default off.
5. Everything applies to Python-written schema as well as
   YEV-created schema; SQLite enforces/fires what YEV writes.

## Implemented

- WAL writer/reader: mode switch (change-counter bump,
  header format version 2), changed-page commit frames,
  checkpoint = committed image to main file + WAL truncate,
  auto-checkpoint (default 1000 frames), close checkpoint,
  replay in `sqlitew_open` and `sqlite_read_wal_image`,
  torn/bad-checksum/uncommitted tail recovery, WAL-only
  image (missing main file), VACUUM in WAL mode, snapshot
  reader handles, stale-writer/checkpoint detection.
- SQL expression evaluator with SQLite semantics
  (three-valued logic, affinity/collation propagation,
  CASE/CAST/IN/BETWEEN/LIKE/GLOB, common scalar functions),
  checked expression-by-expression against SQLite itself.
- CHECK (column/table, named/unnamed), FK (all actions,
  composite, self-referential, deferred-at-commit with the
  transaction left active, drop-parent guard), triggers
  (create/drop, WHEN, UPDATE OF, RAISE all four kinds,
  recursion control + depth cap), on both YEV-created and
  Python-written tables.

## Verification

`python3 scripts/check_sqlite_write.py`: 511 YEV scenario
checks + 341 Python external checks, 0 failures (baseline
240 + 137). Includes: YEV WAL commits replayed/checkpointed
by SQLite, Python uncheckpointed frames replayed by YEV,
crash-tail simulations, reader snapshot isolation, live
SQLite connection refusal, mode switching, FK/CHECK/trigger
final state + schema verified by SQLite, SQLite firing
YEV-created triggers and enforcing YEV-written CHECKs.
`cargo test`: 59/59.

## Honest classification / gaps

WAL, CHECK, FK and triggers are complete within the stated
model; the component as a whole remains partial:

- No `-shm` wal-index maintenance: a live SQLite connection
  holding the database while YEV writes/checkpoints WAL is
  detected and refused by name (single-writer model; YEV
  snapshot readers are unaffected). Concurrent writers and
  file locking remain out of scope.
- No INSTEAD OF triggers, INSERT ... SELECT / REPLACE /
  conflict clauses in trigger bodies, subqueries/aggregates
  in expressions, generated columns, WITHOUT ROWID/virtual
  tables, expression/partial indexes — refused by name,
  never silently skipped.
- Whole page image in memory; rollback mode rewrites the
  file per commit, checkpoint rewrites the main file; no
  fsync builtin yet, so power-loss durability is bounded by
  OS write-back.
