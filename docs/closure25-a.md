# Closure batch 25 track A — stage 6 SQLite `-shm` live maintenance

Base `484f556` (closure batch 24 merged), branch
`closure25-a`, worktree `~/workspace/yev-wt25a`.
Additions only, no new std units (118), no push. Blocked
tracks untouched (`yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media`). Phone/device proof last.

## Remaining before

Stage 6 had **2 named closable-here remainders**
(`docs/closure24-stage-audit.md`): live `-shm` wal-index
maintenance beside a concurrent foreign SQLite connection
(this track), and constant-time audit beyond fixed
comparisons (another track). Closure24-e had closed the
read-only half of the first: wal-index inspection and
provably-stale removal, with writes still refusing by name
whenever a non-empty `-shm` existed. Stage 4 counts the
same surface (`-shm` wal-index) among its 12.

## What was implemented

The writer now maintains the wal-index live, following
SQLite's own protocol, verified empirically against Python
sqlite3 3.45.1 (layout, hash function, lock bytes and
checkpoint behaviour were probed from live fixtures, not
assumed):

- **Layout**: 32768-byte regions; region 0 carries the
  48-byte header, its duplicate, six marks at offset 96
  (checkpoint mark, empty-snapshot reader slot, four
  reader slots — correcting closure24-e's five-mark
  reading), lock bytes 120–127, the dead-man's-switch
  byte 128, `aPgno[4062]` at 136 and `aHash[8192]` at
  16384; later regions repeat pgno/hash, 4062 frames per
  region. Hash slot `(pgno * 383) & 8191` with linear
  probing, as SQLite inserts.
- **Locks**: POSIX fcntl byte-range locks on the `-shm`
  file — 120 write, 121 checkpoint, 122 recover, 123–127
  reader slots, 128 dead-man's switch (shared while live;
  last connection removes the `-shm`). All non-blocking:
  contention is a named busy refusal.
- **Commit**: DMS shared + write exclusive, WAL verified
  against the handle, frames appended and fsynced, hash/
  pgno entries inserted, header published (duplicate copy
  first) with new mxFrame/nPage/frame-checksum/iChange.
  A foreign reader's snapshot is undisturbed; its fresh
  reads see the YEV frames; a foreign writer holding the
  write lock refuses the commit by name. A fully
  checkpointed WAL with no active reader resets to a
  fresh generation on the next write (sequence and salt-1
  advance), as SQLite does; with an active reader frames
  append to the current generation. A foreign checkpoint
  of this handle's own frames no longer reads as a stale
  handle.
- **Checkpoint**: PASSIVE/FULL take only the checkpoint
  lock and copy frames up to the smallest active read
  mark (active readers detected by probing slot locks,
  not stale mark values), FULL reporting busy behind a
  reader; RESTART also takes the write lock and resets
  the generation, busy while any reader is active;
  TRUNCATE truncates once every frame is copied, busy
  behind an older snapshot, and reports `log_frames=0`
  as SQLite does. Close/autocheckpoint keep TRUNCATE
  semantics and defer by name behind a live reader,
  keeping partial checkpoint progress. A stale handle may
  still PASSIVE/FULL checkpoint from the files when the
  index agrees with the WAL.
- **Recovery**: a missing/empty index is created; a
  behind-the-WAL index is extended; an invalid, foreign-
  generation or beyond-WAL index is rebuilt from the WAL
  under the recover lock when no reader is active, and
  refused by name while one is. Journal-mode change
  refuses only while a foreign connection actually holds
  the DMS lock, not merely because a `-shm` file exists.
- **Runtime primitives** (the fd surface this needs, in
  the existing `io_*` errno style): `io_open_rw`,
  `io_pread`, `io_pwrite`, `io_lock_range`,
  `io_unlock_range`, `io_close_fd`, `io_fsync_fd`,
  `io_ftruncate` — checker/YIR/LSP tables, all three
  Stage 0 runtimes, and self-host checker/compiler parity
  (signature table plus embedded runtime). POSIX lock
  semantics are honoured in the writer: while a live
  session holds locks, nothing else in the process opens
  the `-shm` by path, and sessions never nest.

## Evidence

`scripts/check_closure25_a.py` — **68/68** (including the
AArch64 symbol/assemble checks) against
real Python sqlite3 connections held open across each YEV
operation, driven through the outside trial
`examples/closure25_a.yev`: commit beside a live reader
snapshot; refusal beside a foreign writer, then success;
PASSIVE/FULL/RESTART/TRUNCATE beside an older snapshot
with busy reporting, then TRUNCATE after the reader
closes; RESTART beside an idle connection; YEV creating
the `-shm` itself; garbage-index rebuild and
behind-index extension in the commit path; a two-region
WAL (>4062 frames, page size 512); foreign checkpoint
then YEV append with generation reset; journal-mode
refusal beside a live connection; and the fd builtins
including lock contention with a Python fcntl holder.
`integrity_check` passes after every scenario. The fd
builtins were also compiled and run through the
self-host compiler (identical output), and the AArch64
runtime assembles under clang.

Regressions, sequential: `check_sqlite_write.py` passed
(511 YEV + 342 Python checks; its live-reader scenario
now expects the commit to succeed beside the reader),
`check_closure24_e.py` 40/40 (read marks now six),
`check_closure_stage6.py` 104/104, `cargo test --release`
145 passed, `cargo fmt --check` clean.

## Remaining after

- **Stage 6**: the `-shm` remainder is **closed
  closable-here** — live maintenance, checkpointing,
  recovery and generation reset all run beside a foreign
  connection, proven above. The other stage-6 remainder
  (constant-time beyond comparisons) is untouched by
  this track, so stage 6 is not closed until that lands.
  Ed448 TLS 1.3-only stays [declared].
- **Stage 4**: its `-shm` wal-index item is closed by
  the same work (11 named closable remainders remain
  there, by the batch-24 count).
- New tails named honestly, none of them the old
  remainder: (1) lock waits are never blocking — a
  contended commit/checkpoint fails fast with a named
  busy error instead of SQLite's busy-timeout retry;
  (2) a YEV reader handle does not register a read mark
  (it holds a snapshot image, so foreign checkpointing
  cannot disturb it; a later write from a stale handle
  still refuses by name); (3) AArch64 fd builtins are
  assemble-verified, not device-run (deferred device
  proof, as elsewhere); (4) the index header is written
  little-endian — a big-endian index left by another
  machine is rebuilt when no reader is active rather
  than maintained in place, since a live connection on
  this machine is always native-endian.
- Counters unchanged: **118 std units, 5 complete in
  full here, 30 complete except device proof, chapters
  0/31, no stage closed yet.**
- Blocked, untouched: `yev.net` runtime UTS #46/DNSSEC,
  `yev.device`/`yev.media`. Phone/device proof last.
