# Closure29 track C — Stage 4 whole-image read half

Base `a4123da`, branch `closure29-c`. Additions only, no
new std units, no push. Blocked tracks untouched
(`yev.net` UTS #46/DNSSEC, `yev.device`/`yev.media`,
Stage 1 self-host incl. inheritance parity). Phone/device
proof last; everything below is headless proof.

Stage 4 closable-here remainders per `docs/closure28-d.md`:
**2 before** — inheritance self-host parity (blocked) and
the whole-image read half (opening a database read the
whole main file/WAL into an in-memory page image). This
batch closes the read half: **2 before, 1 after**, the
remaining one being the blocked inheritance item. That
does not close Stage 4 in full: device/phone proof
remains excluded, and the writer handle's own
materialisation for mutation remains a named limit below.

Counters unchanged: **118 std units, 5 libraries complete
in full here, 30 complete except deferred device proof,
chapters 0/31 in the documents' full sense, no stage
1–13 fully closed.**

Evidence: `scripts/check_closure29_c.py` — **39/39**
(sequential, `TMPDIR` under `target/`, Python `sqlite3`
oracle, live foreign connection for the WAL parts) and
the outside-developer trial `examples/closure29_c.yev`.
Regressions: `check_closure12_stage4.py` 72/72,
`check_sqlite_write.py` 511 YEV scenario + 342 Python
external checks, 0 failures. No Rust/compiler changes.

## What was built

### Paged/lazy reader (`std/db.yev`)

`SqliteLazyDb` via `sqlite_lazy_open` /
`sqlite_lazy_open_cache(path, cache_pages)`:

- **Open reads headers only.** From the main file: the
  100-byte database header plus the page-1 b-tree type
  byte (101 bytes total), with the same named refusals
  `sqlitew_open` applies (format versions, encoding,
  schema format, whole-page size, reserved space, page-1
  type, in-header size for non-WAL). A missing/empty file
  with no committed WAL frames is refused by name — this
  is a reader, it does not create. An empty main file
  with a committed WAL opens from the WAL alone.
- **WAL frame lookup from frame headers.** Open reads the
  32-byte WAL header and each frame's 24-byte header
  (page data skipped by seeking), building the frame
  index (page number → latest committed frame offset,
  commit size = effective page count). A WAL whose header
  does not validate is treated as empty, as in
  `sqlite_wal_replay`; a page-size mismatch is refused.
- **Deferred checksum verification.** The cumulative WAL
  checksum chain is stream-verified — one frame in memory
  at a time, discarded after its checksum — before the
  first page is served from a WAL database (the point at
  which SQLite itself runs recovery), or explicitly via
  `sqlite_lazy_verify_wal`. A torn/corrupt/uncommitted
  tail is ignored and the index rebuilt to the last valid
  commit, exactly as replay treats it. Verification also
  refreshes the effective header from a committed WAL
  page-1 frame (change counter, user_version, encoding,
  in-header size checked against the commit size).
- **Bounded LRU page cache.** `sqlite_lazy_page` fetches
  on demand with ranged reads (`io_read_range`) — WAL
  frame first, else main file; pages past the main file
  inside the WAL commit size with no frame are zero
  pages, as in replay. Capacity is in pages, 0 = no
  cache, negative refused by name; eviction is LRU.
- **B-tree reads fetch only touched pages:** schema
  entries / root-page lookup, table scan with optional
  row limit (early stop never fetches later leaves),
  rowid lookup by interior descent (leaf probes read the
  rowid varint only; the found cell and its overflow
  chain decode once), row count from leaf cell counts
  (records/overflow never decoded), index scan (also the
  raw WITHOUT ROWID form), name-based variants of each.
  Overflow chains are fetched page by page through the
  cache.
- **Counters prove laziness:** `main_bytes_read` /
  `wal_bytes_read` with `*_at_open` snapshots,
  `page_reads`, `wal_page_reads`, `cache_hits` /
  `cache_misses` / `cache_evictions`, and
  `sqlite_lazy_cached_pages` / `_bytes` for what is
  actually retained.

Measured on the check fixture (Python-written,
7,434,240 bytes, 1,815 pages, 60,000 rows): open reads
101 main bytes and retains 0 pages; a rowid lookup near
the end fetches 3 search-path pages; count and full scan
stay within the 8-page / 32,768-byte cache. WAL fixture
(140,112-byte WAL, 34 frames, live Python connection):
open reads 101 main + 848 WAL bytes (32 + 24×34), retains
nothing, unverified; first read verifies, serves the
updated/deleted/inserted rows and the WAL `user_version`,
cache bounded. Also verified: corrupt last WAL commit +
partial appended frame falls back to the previous commit;
WAL-only image with empty main file; page sizes 512 and
65536; UTF-16le; WITHOUT ROWID and index scans; a
200,000-byte overflow blob; eviction, no-cache, closed
and out-of-range named refusals.

### Writer bridge (`std/sqlite_write.yev`)

Existing APIs and behaviour are preserved; three
additions connect the reader to the writer:

- `sqlitew_open_lazy(path, cache_pages)` — the lazy
  handle (unregistered snapshot).
- `sqlitew_open_lazy_reader(path, cache_pages, busy_ms)`
  — registers a WAL read mark/slot in the live `-shm`
  wal-index before opening (held in the handle, released
  by `sqlite_lazy_close` / `sqlitew_lazy_release_reader`),
  so a foreign `wal_checkpoint(TRUNCATE)` is busy while
  held and succeeds after close (verified live against
  Python). A WAL database with no live wal-index is
  refused by name, as `sqlitew_open_reader` refuses it;
  non-WAL opens unregistered.
- `sqlitew_lazy_to_writer(lazy)` — explicit
  materialisation into a writer handle identical to
  `sqlitew_open`'s (pages fetched through the lazy cache
  and counted there, WAL salts/checksums/valid bytes and
  main-file change counter carried over, read mark
  released). Verified: insert through the materialised
  handle commits beside the live Python connection,
  which then reads the row and passes `integrity_check`.

## Named limits (not counted as closable-here remainders)

- The **writer** handle still materialises its page
  image for mutation (`sqlitew_open`, or explicitly
  `sqlitew_lazy_to_writer`); large-database writing is
  still bounded by that, as the unit header now states.
  The read half is what closed here.
- The lazy snapshot is fixed at open; open a new handle
  for a newer snapshot. The unregistered handle's WAL
  frame offsets can be invalidated by a foreign
  checkpoint/truncate — use the registered reader where
  that matters.
- WAL verification streams the whole WAL once on first
  read (pages discarded, never retained); the retained
  frame index is O(candidate frames) integers plus
  O(distinct committed pages) for the lookup index.
- Count/full scan necessarily fetch every leaf page
  (retention stays cache-bounded); there is no SQL layer
  on the lazy handle — it is the structured b-tree API,
  like the rest of `db.yev`.

## Remaining after this batch

Stage 4 closable-here: **1**.

1. Inheritance self-host parity — blocked (Stage 1
   self-host track), skipped by instruction, not
   attempted.

Plus the standing exclusions never counted as closable
here: device/phone proof last, and the named limits
above.
