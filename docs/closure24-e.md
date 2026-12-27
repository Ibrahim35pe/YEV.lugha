# Closure batch 24 track E — stage audit + stage 6 tails

Base `afb4666` (closure batch 23 merged), branch
`closure24-e`, worktree `~/workspace/yev-wt24e`.
Additions only, no new std units (118), no push. Blocked
tracks untouched (`yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media`). Phone/device proof last.

`docs/closure24-stage-audit.md` is the audit half:
stage 9 before batch 24 recounts to **35 items — 21 true
remainders (20 closable here + 1 platform-external),
9 [declared] limits, 5 device/external/hosted D1–D5** —
and stages 1–8/10–13 count **4/5/7/12/3/2/5/8/3/6/4/4**
named closable-here remainders, making **stage 6** (2)
the next closest. This track closes stage 6's smallest
named tails, without spreading to other stages.

Evidence: `scripts/check_closure24_e.py` — **40/40**
against real Python `sqlite3` WAL fixtures (live
connection, garbage/foreign/torn/beyond-WAL indexes,
synthetic big-endian index) plus the outside trial
`examples/closure24_e.yev`. Regressions, sequential:
`check_sqlite_write.py` passed (511 YEV + 341 Python
checks), `check_mqtt5.py` 86/86, `check_closure16_b.py`
73/73. `cargo test --release` **144 passed**,
`cargo fmt --check` clean, clippy 6 warnings, all
pre-existing (no Rust changes in this track).
Counters unchanged: **118
std units, 5 complete in full here, 30 complete except
device proof, chapters 0/31, no stage closed** — stage 6
keeps its 2 named remainders, narrowed below.

## Tail 1 — `-shm` wal-index inspection + stale recovery

Stage 6 remainder: live `-shm` wal-index maintenance for
a concurrent foreign SQLite connection. The writer
refused by name whenever a non-empty `-shm` existed,
with no way to tell a live index from one a crashed
process left behind — the stale file blocked writes
forever. Appended to `std/sqlite_write.yev` (existing
refusals unchanged; recovery is explicit):

- `sqlitew_wal_shm_info(path)` parses the wal-index:
  the 48-byte header (version, change counter, isInit,
  page size, mxFrame, nPage, salts), its duplicate at
  offset 48, and the five read marks at offset 96.
  Fields are native-endian; both byte orders are tried
  and the header checksum over the first 40 bytes
  decides, as SQLite's `walIndexRecover` validates. A
  torn first copy falls back to the duplicate. Header
  salts and mxFrame are cross-checked against the `-wal`
  beside it (salt bytes verbatim, valid frame count from
  the existing replay).
- Classification: `absent`, `current` (valid, salts
  match, mxFrame within the WAL — a live connection may
  own it), `stale-invalid` (neither header copy
  validates), `stale-salt` (valid header, salts belong
  to an older WAL generation), `stale-beyond-wal`
  (mxFrame past the WAL's valid frames — reported, not
  auto-recovered; a writer mid-append is not excluded).
- `sqlitew_wal_shm_recover_stale(path)` removes the
  `-shm` only for `stale-invalid`/`stale-salt` (SQLite
  rebuilds the index from the WAL on next open — proven
  in the check: `sqlite3` reopens and reads all rows
  after recovery), is a no-op for `absent`, and refuses
  `current`/`stale-beyond-wal` removing nothing (proven
  byte-identical against a live connection's index).

Still named, not claimed: live maintenance itself —
POSIX byte-range locks, the hash table, and read-mark
updates while a foreign connection is open. Writing
beside a live foreign connection still refuses by name.

## Tail 2 — constant-time audit fixes

Stage 6 remainder: constant-time audit beyond fixed
comparisons. Audited secret comparisons across
`std/tls.yev`, `std/quic.yev`, `std/dns.yev` (TSIG),
`std/mqtt_broker.yev` (SCRAM), `std/cloud.yev` (SigV4),
`std/security.yev`, and the registry in `src/tools.rs`:
finished/binder/PSK/cookie, AEAD tags, retry tokens,
MACs, proofs and presented tokens already compare with
`crypto_ct_equal` / `ct_eq` / an inline diff loop. Two
gaps found and closed:

- **MQTT broker username/password**: the username was
  compared with `!=` and short-circuited, so a wrong
  username skipped the constant-time password compare
  entirely. Both fields now compare with
  `hash_constant_time_equal` and combine without
  short-circuiting; the refusal (reason code, timing of
  the refusal path) is otherwise unchanged.
- **HTTP credentials**: `server_basic_auth` /
  `server_bearer_token` only parsed, leaving callers to
  compare with `==`. Appended to `std/server.yev`:
  `server_ct_equal`, `server_basic_auth_check` (both
  fields always compared, empty expected password never
  matches) and `server_bearer_token_check` (empty
  expected token never matches).

Still named, not claimed: bignum / scalar-multiplication
timing (double-and-add in RSA/EC paths) and any
codegen-level side-channel guarantee — the comparisons
are constant-time at source level, as
`hash_constant_time_equal` already declared.

## Remainders after this track, by name

- **Stage 9** — 35 items as recounted in the audit doc
  (21 true / 9 declared / D1–D5); untouched here.
- **Stage 6** — the same 2 named remainders, narrowed:
  live `-shm` maintenance (locks/hash/read-marks beside
  a live foreign connection); constant-time beyond
  comparisons (bignum/scalar timing, codegen audit).
  Ed448 TLS 1.3-only stays [declared].
- Blocked, untouched: `yev.net` runtime UTS #46/DNSSEC,
  `yev.device`/`yev.media`. Phone/device proof last.
