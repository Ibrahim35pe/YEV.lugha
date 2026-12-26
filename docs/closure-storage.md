# Closure: `yev.storage` / `yev.db` (spec chapter 20.11)

Classification (Ibrahim's categories): **(2) complete here,
except device/external proof.** Every catalog type and
function of chapter 20.11 is implemented for real on this
machine in the new `std/storage.yev` (93rd std unit) over
three shipped drivers, with the pre-existing engines
(`std/sqlite_write.yev`, `std/db.yev`, `std/kv.yev`,
`std/secure_storage.yev`) deepened where the enumeration
found closable gaps. What remains is category (2) only,
named below: the platform keystore adapter behind
`SecureStore` (Android Keystore / iOS Keychain) and
AArch64/Android execution proof, plus external-server DB
drivers (PostgreSQL/MySQL wire protocols need their
servers; `connect` refuses those names as `Unsupported`
instead of pretending). No closable-here remainder is left
in category (3) against the document enumeration; the
declared SQL-subset boundary is stated under Honest
limits. Chapter 20 as a whole stays partial; this pass
closes 20.11 only.

Evidence: `scripts/check_closure_storage.py` — **270 REF
comparisons**: one SQL program run unchanged on all three
drivers compared line-by-line against Python `sqlite3`
running the equivalent statements; ALTER TABLE interop in
both directions with Python (FK/index/AUTOINCREMENT
rename, rename/drop/add column, `integrity_check` +
`foreign_key_check`); KeyValueStore/preferences/Cache/
SecureStore against a Python dict/json model; SIGKILL
crash-atomicity trials (kv atomic batch, `db_save`
snapshot, sqlite transaction — one generation or the
other, never torn); encrypted-backup round-trip and
wrong-key refusal; policy-gated migration; an
outside-developer trial (Arabic notes/accounts app:
preferences, cache, migrations, transfer transaction);
libc-linker rerun; AArch64 emit + clang assembly.
Regressions: `cargo test` 81/81,
`check_sqlite_write.py` 511+341, `check_deepen10_std.py`
328 REF, `yevc fmt std/storage.yev --check` clean.

## Requirements enumerated from the documents

Chapter 20.11 (main spec) lists nine types, thirteen
functions and one architectural sentence; the Mobile
Extensions document adds the Local Database Engine (7.1),
the Secure Storage Engine (7.2) and three API rows
(`Database.open`, `Database.transaction`,
`SecureStore.get/set`). Signatures are preliminary and
are pinned in the `std/storage.yev` header.

| # | Requirement | Surface | Evidence |
|---|---|---|---|
| 1 | Types `Database, Connection, Query, Row, Transaction, Migration, KeyValueStore, SecureStore, Cache` | all nine in `std/storage.yev` (+ `DbConfig`, `StorageValue`, `ExecResult`, `StorageError`) | probe compiles/uses each |
| 2 | `connect(config)` | `connect(&DbConfig) -> Result<Connection, StorageError>`; `config_sqlite/memory/yevdb`, `config_from_dsn`, `database_connect`, `database_open(config, migrations)` | three drivers, unknown driver refused |
| 3 | `query(sql, parameters)` | `query(conn, sql, params) -> Result<List<Row>, _>`; `?` bound as values, never interpolated | injection string stored as data on all drivers; param-count errors typed |
| 4 | `execute(command, parameters)` | `execute(conn, sql, params) -> Result<ExecResult, _>` (changes + last_rowid) | REF vs Python rowcount/lastrowid |
| 5 | `transaction(operation)`, `commit()`, `rollback()` | closure form: commit all, or roll back all when work returns false **or any statement inside failed**; explicit begin/commit/rollback + savepoints | rollback/savepoint/failed-statement REF on all drivers |
| 6 | `migrate(version)` | `migrate(conn, migrations, target)`: one transaction per migration, `__yev_migrations` checksum history, `user_version` in the same transaction; downgrade/tamper/unsorted refused by name | apply/re-apply/downgrade/bad-migration-rollback/tamper REF |
| 7 | `preferences.get/set(key[, value])` | `KeyValueStore` over `std/kv.yev`: typed int/bool, TTL, purge, keys | dict-model REF |
| 8 | `cache.get/set(key, value, ttl)` | `Cache` LRU + per-entry TTL + stats over `KvCache` | eviction/stats REF |
| 9 | "DB Drivers layer supports different drivers; do not tie the language to one engine" | same SQL program on `sqlite` (real SQLite file), `memory` (in-process, schema-enforced), `yevdb` (crash-atomic snapshot) | identical REF lines on all three |
| 10 | Mobile 7.1: transactions, schema migrations, indexes, relations, safe parameterised queries, size monitoring | all of the above + `CREATE [UNIQUE] INDEX`, FK relations on sqlite, `storage_stats` (bytes/pages/freelist/tables/rows/version) | FK/CHECK/index-violation REF; stats REF |
| 11 | Mobile 7.1: developer defines encryption/backup/retention policy | `StoragePolicy` + `migrate_with_policy` (pre-migration backup, encrypted when required), `storage_backup`, `storage_backup_encrypted`/`storage_restore_encrypted` (ChaCha20-Poly1305, caller key), `storage_check_size`, TTL purge for retention | encrypted round-trip, wrong-key refusal, no-plaintext check, size-policy REF |
| 12 | Mobile 7.2: ordinary settings / files / secrets separated; keys in platform keystores; secrets never in logs/plain config | preferences (plaintext, declared), `SecureStore` policy vault (lock state, expiry, integrity tags, policy validation, redaction) | locked-set/get refused, unlock flow REF; keystore adapter is (2) |
| 13 | `Database.open(schema, options)` returns a connection with transactions and migrations | `database_open(config, migrations)` connects + migrates to latest | migration scenario on all drivers |
| 14 | `Database.transaction(work)`: apply all changes or roll back | row 5 | REF |
| 15 | `SecureStore.set(key, value, policy)` / `get(key)` with explicit access policy | `secure_store_set/get` validating `SecAccessPolicy` | REF |
| 16 | Storage Engine (ch. 17): files, preferences, encrypted storage, databases | `yev.io` (closed earlier) + rows 7/11/2 | — |

## What was there before, and defects found by probing

Before this pass the pieces existed but the catalog
surface did not: no `Database/Connection/Query/Row/
Transaction/Migration/KeyValueStore/SecureStore/Cache`
types, no `connect/query/execute/transaction/commit/
rollback/migrate/preferences/cache` names, no driver
layer (the sqlite writer's structured API and the
in-memory builder were separate worlds), no migrations,
no ALTER TABLE in the sqlite writer, and the kv
closable-here list from deepen10 (persistent TTL, range
scans, stats, limits, JSON import/export, O(n²) entries)
was still open. Probing found real defects, all fixed:

- **`db_save` rewrote in place** — a crash mid-save could
  destroy the only snapshot. Now temp + fsync + rename +
  directory fsync under a writer lock, like kv.
- **CREATE TABLE through the new layer silently dropped
  `REFERENCES`/`CHECK`** (the schema parser reports them
  beside the column struct, not in it). Transferred
  explicitly; FK/CHECK enforcement REF-proven, and the
  memory drivers now refuse them by name instead of
  accepting unenforced.
- **`transaction()` reported success after a failed
  statement** (the failure flag was cleared by rollback
  before it was read). Captured before rollback.
- **INTEGER PRIMARY KEY NULL did not auto-assign** on the
  memory drivers (rowid-alias semantics missing).
- **`db_value_compare` equated 9007199254740993 with
  9007199254740992.0** (float rounding); exact int/float
  comparison now, SQLite-style. `db_run` limit window
  could overflow for limit near Int max; guarded.
- **AArch64 codegen emitted `ldr x0, =<64-bit>`**, which
  fails assembly ("fixup value out of range") for float
  bit patterns and large constants — any program importing
  storage could not assemble for the device. Now
  movz/movk chunk loading (also large frames/string
  lengths). Assembly REF-proven; execution stays (2).

## What was built

- **`std/storage.yev`** (new): typed `StorageError`
  (InvalidConfig/Unsupported/SqlError/Constraint/Locked/
  Io/MigrationError/Closed), `StorageValue` with exact
  SQLite ordering, config/DSN, three drivers behind one
  SQL surface, bounded parameterised SQL (CREATE
  TABLE/INDEX, DROP, ALTER, INSERT [OR IGNORE] multi-row
  atomic, UPDATE with `col = col ± value`, DELETE, SELECT
  with DISTINCT/JOIN/aggregates/WHERE AND-conditions
  incl. LIKE/IN/BETWEEN/IS NULL, ORDER BY multi-key,
  LIMIT/OFFSET, BEGIN/COMMIT/ROLLBACK/SAVEPOINT, VACUUM,
  PRAGMA user_version/application_id/journal_mode/
  foreign_keys/page_count/freelist_count/page_size/
  integrity_check), transactions, migrations, stats,
  policy, plain + encrypted backup/restore,
  preferences/cache/secure wrappers. Unsupported SQL
  (OR, GROUP BY, subqueries, named parameters, multiple
  statements) is refused by name, never partially run.
- **`std/sqlite_write.yev`**: ALTER TABLE ADD COLUMN /
  RENAME TO / RENAME COLUMN / DROP COLUMN with SQLite
  semantics and named refusals (PK/unique/generated/
  check/FK/index/trigger/view involvement), token-based
  identifier rewriting that skips string literals,
  autoindex + `sqlite_sequence` + REFERENCES updates on
  rename. Verified against Python in both directions.
- **`std/kv.yev`**: hash-indexed entries/keys/compact
  (O(n) expected, order/semantics unchanged), persistent
  TTL with expiry-aware readers and purge, range/prefix
  entry scans, `kv_stats`, checked size limits, atomic
  multi-key batch (crash all-or-nothing), strict JSON
  import/export (duplicate keys refused, invalid UTF-8
  refused on export), backup/restore, cache stats/purge/
  get-or-set. Plain `kv_put` clears TTL (Redis SET
  semantics); expiry metadata keys are reserved and
  hidden, declared in the header.
- **`std/db.yev`**: crash-atomic `db_save`, `DB_BLOB`
  cells, exact compare, drop/rename column, size helpers.
- **`src/codegen_aarch64.rs`**: 64-bit immediate loading.

## Honest limits

- **SQL is a bounded subset**, listed in the header.
  Full SQLite SQL (OR/GROUP BY/subqueries/expressions/
  window functions/CTEs) is not claimed; each refusal
  names itself. The document requires
  `query(sql, parameters)`, not a dialect.
- **Driver differences are named, not hidden**: memory
  drivers refuse CHECK/FK/generated/collation at CREATE
  (Unsupported) where sqlite enforces them; Bool is
  distinct in memory, INTEGER 0/1 in sqlite (Python
  parity); releasing the outermost savepoint commits on
  sqlite, memory keeps the transaction open until
  `commit()`; `PRAGMA integrity_check` here is a
  structural scan of every table, not SQLite's full
  index cross-check.
- **Query/update/delete scan in this layer**; indexes are
  maintained/enforced by the sqlite engine but this layer
  does not plan index scans. Whole results materialise.
- **SecureStore persistence is the platform's**: the
  vault enforces policy/lock/expiry/integrity here;
  keystore-backed at-rest storage and biometric unlock
  are device work (2). Encrypted backup's key custody is
  the caller's; the AEAD implementation is YEV's own
  ChaCha20-Poly1305 (standard construction, not an
  audited provider — spec 20.9's provider rule is why
  keystore custody stays external).
- **External-server drivers** (PostgreSQL/MySQL/…) need
  their servers and wire protocols: external, refused by
  name today.
- AArch64 assembly is proven; **execution on a device is
  not** (2), as with every closure so far.
