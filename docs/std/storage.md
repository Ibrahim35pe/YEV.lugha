# `std/storage.yev`

YEV standard library: yev.storage / yev.db (spec 20.11,
mobile 7.1/7.2), written in YEV.

The catalog surface, pinned as this language gives it
(spec ch. 20: signatures are preliminary; `throws`-style
failures are Result<_, StorageError>, never a bare Bool):

Types: Database, Connection, Query, Row, Transaction,
Migration, KeyValueStore, SecureStore, Cache
connect(config)              -> Result<Connection, _>
query(conn, sql, parameters) -> Result<List<Row>, _>
execute(conn, sql, params)   -> Result<ExecResult, _>
transaction(conn, operation) -> Result<Bool, _>
commit(conn) / rollback(conn)-> Result<(), _>
migrate(conn, migrations, version) -> Result<Int, _>
preferences_get/set(store, key[, value])
cache_get/set(cache, key[, value, ttl])

Driver layer (spec: "support different DB drivers, do not
tie the language to one database engine"): the same SQL
program runs on every shipped driver --
"sqlite"  a real SQLite file (std/sqlite_write.yev:
journal/WAL, FK, triggers, CHECK, indexes;
files interoperate with other SQLite tools)
"memory"  in-process tables (std/db.yev) with schema
enforcement in this layer
"yevdb"   the memory engine persisted as a crash-atomic
snapshot file (std/db.yev format)
External-server drivers (PostgreSQL/MySQL/...) need a
server and its wire protocol; they are not shipped and
connect() refuses their names as Unsupported instead of
pretending. Driver differences that remain are named in
docs/closure-storage.md; the headline ones: the memory
drivers refuse CHECK/FOREIGN KEY/generated columns at
CREATE TABLE (Unsupported, never silently unenforced),
and Bool is a distinct value there while SQLite stores
it as INTEGER 0/1 (as Python's sqlite3 does).

SQL: a deliberately bounded, fully parameterised subset.
`?` parameters are bound as values, never interpolated
into SQL text, so a parameter cannot inject. Supported:
CREATE TABLE [IF NOT EXISTS] (types, NOT NULL, UNIQUE,
PRIMARY KEY, DEFAULT literal, CHECK, REFERENCES,
AUTOINCREMENT on sqlite), CREATE [UNIQUE] INDEX, DROP
TABLE/INDEX [IF EXISTS], ALTER TABLE ADD COLUMN /
RENAME TO / RENAME COLUMN / DROP COLUMN, INSERT [OR
IGNORE] INTO ... VALUES (...)[,(...)], UPDATE ... SET
... [WHERE ...], DELETE FROM ... [WHERE ...], SELECT
[DISTINCT] cols|*|COUNT/SUM/AVG/MIN/MAX FROM t [JOIN u
ON a.x = b.y] [WHERE cond [AND cond...]] [ORDER BY
col [ASC|DESC], ...] [LIMIT n] [OFFSET n], BEGIN /
COMMIT / ROLLBACK / SAVEPOINT / RELEASE / ROLLBACK TO,
VACUUM (sqlite), PRAGMA user_version / application_id /
journal_mode / foreign_keys / page_count /
freelist_count / page_size. Conditions: col op value
(= != <> < <= > >=), IS [NOT] NULL, [NOT] LIKE, [NOT]
IN (values), [NOT] BETWEEN a AND b. Anything else --
OR, GROUP BY, subqueries, expressions in the select
list, named parameters, multiple statements -- is
refused by name (Unsupported/SqlError), never partially
executed. WHERE/ORDER BY comparison follows SQLite:
NULL smallest, exact int/float comparison, bytewise
text/blob, three-valued logic (comparison with NULL is
not true).

Transactions: transaction(conn, work) is
Database.transaction(work) from the mobile document --
commit all of work's changes, or roll every one back if
work returns false or any statement inside it failed.
Explicit begin/commit/rollback and savepoints are the
same machinery. Migrations apply one transaction per
migration, record a checksum per applied version in
__yev_migrations, and refuse tampered history and
downgrades by name.

KeyValueStore/preferences is std/kv.yev (ordinary
settings, plaintext -- never secrets); Cache is its LRU
TTL cache; SecureStore is the std/secure_storage.yev
policy vault. Real secret persistence belongs to the
platform keystore (Android Keystore / iOS Keychain);
that adapter is device work and is not claimed here.
Encrypted backup uses ChaCha20-Poly1305 (std/crypto.yev,
the standard AEAD construction) with a caller-supplied
32-byte key; key custody is the caller's/platform's.

Cost model, stated: query/update/delete scan the table
in this layer (indexes are maintained and enforced by
the sqlite engine, but this layer does not plan index
scans); whole results are materialised as List<Row>.

## Status

**(2) complete except deferred device/platform proof** — component `storage/db`; audit basis: closure16-d (2) list #22. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/storage.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/storage.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/storage.yev (see docs/std/storage.md).
// Build and run: yevc run examples/std/storage.yev
// Expected stdout:
// int=42
// text=yev
// equal=true
import "../../std/storage.yev";

fn main() -> Int {
    println("int=" + value_to_string(&value_int(42)));
    println("text=" + value_to_string(&value_text(&"yev")));
    println("equal=" + to_string(storage_values_equal(&value_int(7), &value_int(7))));
    return 0;
}
```

Output:

```output
int=42
text=yev
equal=true
```

## Types

- `enum StorageError`
- `struct StorageValue`
- `struct DbConfig`
- `struct MemColumn`
- `struct MemUniqueGroup`
- `struct MemSchema`
- `struct MemIndex`
- `struct Connection`
- `struct Database`
- `struct SqlTok`
- `struct SqlParser`
- `struct TableData`
- `struct Condition`
- `struct JoinedRow`
- `struct Row`
- `struct Query`
- `struct ExecResult`
- `struct SelectItem`
- `struct OrderKey`
- `struct Transaction`
- `struct Migration`
- `struct StorageStats`
- `struct StoragePolicy`
- `struct KeyValueStore`
- `struct Cache`
- `struct StorageSecureStore`

## Functions

165 top-level functions. Methods on the types above are documented by their declarations in `std/storage.yev` and by `yevc doc std/storage.yev`.

```text
fn storage_error_kind(error: &StorageError) -> String
fn storage_error_message(error: &StorageError) -> String
fn storage_err_sql(message: &String) -> StorageError
fn storage_err_unsupported(message: &String) -> StorageError
fn storage_classify(message: &String) -> StorageError
fn storage_contains(haystack: &String, needle: &String) -> Bool
fn value_null() -> StorageValue
fn value_bool(v: Bool) -> StorageValue
fn value_int(v: Int) -> StorageValue
fn value_float(v: Float) -> StorageValue
fn value_text(v: &String) -> StorageValue
fn value_blob(v: &String) -> StorageValue
fn storage_copy_value(v: &StorageValue) -> StorageValue
fn value_is_null(v: &StorageValue) -> Bool
fn value_as_int(v: &StorageValue) -> Option<Int>
fn value_as_float(v: &StorageValue) -> Option<Float>
fn value_as_text(v: &StorageValue) -> Option<String>
fn value_as_bool(v: &StorageValue) -> Option<Bool>
fn storage_value_rank(v: &StorageValue) -> Int
fn storage_value_compare(a: &StorageValue, b: &StorageValue) -> Int
fn storage_values_equal(a: &StorageValue, b: &StorageValue) -> Bool
fn value_to_string(v: &StorageValue) -> String
fn storage_to_sqlite(v: &StorageValue) -> SqliteValue
fn storage_from_sqlite(v: &SqliteValue) -> StorageValue
fn storage_to_db(v: &StorageValue) -> DbValue
fn storage_from_db(v: &DbValue) -> StorageValue
fn config_sqlite(path: &String) -> DbConfig
fn config_memory() -> DbConfig
fn config_yevdb(path: &String) -> DbConfig
fn config_from_dsn(dsn: &String) -> Result<DbConfig, StorageError>
fn database_new(config: DbConfig) -> Database
fn storage_copy_config(c: &DbConfig) -> DbConfig
fn storage_empty_connection(driver: &String, path: &String) -> Connection
fn storage_copy_mem_column(c: &MemColumn) -> MemColumn
fn storage_copy_mem_schemas(schemas: &List<MemSchema>) -> List<MemSchema>
fn storage_copy_mem_indexes(indexes: &List<MemIndex>) -> List<MemIndex>
fn storage_copy_mem_schema(schema: &MemSchema) -> MemSchema
fn storage_schema_index(conn: &Connection, table: &String) -> Int
fn storage_mem_sync_meta(conn: &mut Connection) -> Unit
fn storage_mem_load_meta(conn: &mut Connection) -> Unit
fn storage_is_reserved_table(name: &String) -> Bool
fn storage_mem_persist(conn: &mut Connection) -> Result<(), StorageError>
fn connect(config: &DbConfig) -> Result<Connection, StorageError>
fn database_connect(database: &Database) -> Result<Connection, StorageError>
fn database_open(config: &DbConfig, migrations: &List<Migration>) -> Result<Connection, StorageError>
fn close(conn: &mut Connection) -> Result<(), StorageError>
fn storage_check_open(conn: &Connection) -> Result<(), StorageError>
fn storage_tokenize(sql: &String) -> Result<List<SqlTok>, StorageError>
fn storage_parser_new(sql: &String, params: &List<StorageValue>) -> Result<SqlParser, StorageError>
fn storage_peek(p: &SqlParser) -> String
fn storage_peek_kind(p: &SqlParser) -> String
fn storage_peek_text(p: &SqlParser) -> String
fn storage_eat_word(p: &mut SqlParser, word: &String) -> Bool
fn storage_expect_word(p: &mut SqlParser, word: &String) -> Result<(), StorageError>
fn storage_eat_punct(p: &mut SqlParser, punct: &String) -> Bool
fn storage_expect_punct(p: &mut SqlParser, punct: &String) -> Result<(), StorageError>
fn storage_parse_ident(p: &mut SqlParser) -> Result<String, StorageError>
fn storage_is_reserved(upper: &String) -> Bool
fn storage_parse_value(p: &mut SqlParser) -> Result<StorageValue, StorageError>
fn storage_number_value(text: &String, neg: Bool) -> Result<StorageValue, StorageError>
fn storage_hex_blob(hex: &String) -> Result<StorageValue, StorageError>
fn storage_finish(p: &SqlParser) -> Result<(), StorageError>
fn storage_fetch_table(conn: &mut Connection, table: &String) -> Result<TableData, StorageError>
fn storage_column_index(columns: &List<String>, name: &String) -> Int
fn storage_table_names(conn: &mut Connection) -> List<String>
fn storage_copy_condition(cond: &Condition) -> Condition
fn storage_copy_conditions(conds: &List<Condition>) -> List<Condition>
fn storage_parse_column_ref(p: &mut SqlParser) -> Result<Condition, StorageError>
fn storage_parse_condition(p: &mut SqlParser) -> Result<Condition, StorageError>
fn storage_parse_where(p: &mut SqlParser) -> Result<List<Condition>, StorageError>
fn storage_like_cps(s: &String) -> List<Int>
fn storage_like_match(pattern: &String, text: &String) -> Bool
fn storage_ascii_lower(b: Int) -> Int
fn storage_copy_joined(row: &JoinedRow) -> JoinedRow
fn storage_copy_strings(items: &List<String>) -> List<String>
fn storage_resolve_field(row: &JoinedRow, table: &String, column: &String) -> Int
fn storage_condition_matches(cond: &Condition, row: &JoinedRow) -> Result<Bool, StorageError>
fn storage_row_matches(conds: &List<Condition>, row: &JoinedRow) -> Result<Bool, StorageError>
fn storage_joined_from(data: &TableData, alias: &String) -> List<JoinedRow>
fn row_get(row: &Row, column: &String) -> Option<StorageValue>
fn row_get_int(row: &Row, column: &String) -> Option<Int>
fn row_get_text(row: &Row, column: &String) -> Option<String>
fn row_get_float(row: &Row, column: &String) -> Option<Float>
fn query_new(sql: &String, params: List<StorageValue>) -> Query
fn storage_parse_select(conn: &mut Connection, p: &mut SqlParser) -> Result<List<Row>, StorageError>
fn storage_aggregate(item: &SelectItem, rows: &List<JoinedRow>) -> Result<StorageValue, StorageError>
fn storage_sort_indices(rows: &List<JoinedRow>, keys: &List<OrderKey>, indices: &List<Int>) -> Result<List<Int>, StorageError>
fn storage_order_compare(rows: &List<JoinedRow>, keys: &List<OrderKey>, a: Int, b: Int) -> Result<Int, StorageError>
fn storage_mem_column_index(schema: &MemSchema, name: &String) -> Int
fn storage_mem_build_row(conn: &Connection, schema: &MemSchema, names: &List<String>, values: &List<StorageValue>, exclude_row: Int) -> Result<List<StorageValue>, StorageError>
fn storage_name_in(names: &List<String>, name: &String) -> Bool
fn storage_mem_insert(conn: &mut Connection, table: &String, names: &List<String>, values: &List<StorageValue>, or_ignore: Bool) -> Result<ExecResult, StorageError>
fn storage_parse_insert(conn: &mut Connection, p: &mut SqlParser) -> Result<ExecResult, StorageError>
fn storage_sqlite_insert(conn: &mut Connection, table: &String, names: &List<String>, values: &List<StorageValue>, or_ignore: Bool) -> Result<ExecResult, StorageError>
fn storage_parse_update(conn: &mut Connection, p: &mut SqlParser) -> Result<ExecResult, StorageError>
fn storage_sqlite_update_row(conn: &mut Connection, table: &String, rowid: Int, names: &List<String>, values: &List<StorageValue>) -> Result<ExecResult, StorageError>
fn storage_mem_update_row(conn: &mut Connection, table: &String, row_at: Int, names: &List<String>, values: &List<StorageValue>) -> Result<ExecResult, StorageError>
fn storage_parse_delete(conn: &mut Connection, p: &mut SqlParser) -> Result<ExecResult, StorageError>
fn storage_apply_parsed_column(parsed: &SqliteWParsedColumn, extra_constraints: &mut List<String>) -> SqliteWColumn
fn storage_parse_create_table(conn: &mut Connection, p: &mut SqlParser) -> Result<ExecResult, StorageError>
fn storage_mem_autopersist(conn: &mut Connection) -> Result<(), StorageError>
fn storage_parse_create_index(conn: &mut Connection, p: &mut SqlParser, unique: Bool) -> Result<ExecResult, StorageError>
fn storage_parse_drop(conn: &mut Connection, p: &mut SqlParser) -> Result<ExecResult, StorageError>
fn storage_parse_alter(conn: &mut Connection, p: &mut SqlParser) -> Result<ExecResult, StorageError>
fn storage_find_word(haystack: &String, word: &String) -> Int
fn storage_begin_inner(conn: &mut Connection) -> Result<(), StorageError>
fn storage_commit_inner(conn: &mut Connection) -> Result<(), StorageError>
fn storage_rollback_inner(conn: &mut Connection) -> Result<(), StorageError>
fn begin_transaction(conn: &mut Connection) -> Result<Transaction, StorageError>
fn commit(conn: &mut Connection) -> Result<(), StorageError>
fn rollback(conn: &mut Connection) -> Result<(), StorageError>
fn transaction(conn: &mut Connection, work: fn(&mut Connection) -> Bool) -> Result<Bool, StorageError>
fn savepoint(conn: &mut Connection, name: &String) -> Result<(), StorageError>
fn storage_savepoint_index(conn: &Connection, name: &String) -> Int
fn release_savepoint(conn: &mut Connection, name: &String) -> Result<(), StorageError>
fn rollback_to_savepoint(conn: &mut Connection, name: &String) -> Result<(), StorageError>
fn storage_note_failure(conn: &mut Connection) -> Unit
fn query(conn: &mut Connection, sql: &String, params: &List<StorageValue>) -> Result<List<Row>, StorageError>
fn execute_query(conn: &mut Connection, q: &Query) -> Result<List<Row>, StorageError>
fn execute(conn: &mut Connection, sql: &String, params: &List<StorageValue>) -> Result<ExecResult, StorageError>
fn storage_parse_pragma_query(conn: &mut Connection, p: &mut SqlParser) -> Result<List<Row>, StorageError>
fn storage_parse_pragma_execute(conn: &mut Connection, p: &mut SqlParser) -> Result<ExecResult, StorageError>
fn storage_user_version(conn: &Connection) -> Int
fn storage_set_user_version(conn: &mut Connection, n: Int) -> Result<(), StorageError>
fn storage_integrity_check(conn: &mut Connection) -> String
fn migration_new(version: Int, name: &String, statements: List<String>) -> Migration
fn storage_migration_checksum(m: &Migration) -> String
fn storage_ensure_migrations_table(conn: &mut Connection) -> Result<(), StorageError>
fn migrate(conn: &mut Connection, migrations: &List<Migration>, target: Int) -> Result<Int, StorageError>
fn storage_schema_version(conn: &mut Connection) -> Result<Int, StorageError>
fn storage_stats(conn: &mut Connection) -> StorageStats
fn storage_policy_default() -> StoragePolicy
fn storage_policy_validate(policy: &StoragePolicy) -> Result<(), StorageError>
fn storage_check_size(conn: &mut Connection, policy: &StoragePolicy) -> Result<(), StorageError>
fn storage_backup(conn: &mut Connection, dest: &String) -> Result<(), StorageError>
fn storage_backup_encrypted(conn: &mut Connection, dest: &String, key: &List<Int>) -> Result<(), StorageError>
fn storage_restore_encrypted(src: &String, dest: &String, key: &List<Int>) -> Result<(), StorageError>
fn migrate_with_policy(conn: &mut Connection, migrations: &List<Migration>, target: Int, policy: &StoragePolicy, backup_path: &String, key: &List<Int>) -> Result<Int, StorageError>
fn key_value_store(path: &String) -> KeyValueStore
fn preferences_get(store: &KeyValueStore, key: &String) -> Option<String>
fn preferences_set(store: &KeyValueStore, key: &String, value: &String) -> Bool
fn preferences_delete(store: &KeyValueStore, key: &String) -> Bool
fn preferences_has(store: &KeyValueStore, key: &String) -> Bool
fn preferences_keys(store: &KeyValueStore) -> List<String>
fn preferences_get_int(store: &KeyValueStore, key: &String) -> Option<Int>
fn preferences_set_int(store: &KeyValueStore, key: &String, value: Int) -> Bool
fn preferences_get_bool(store: &KeyValueStore, key: &String) -> Option<Bool>
fn preferences_set_bool(store: &KeyValueStore, key: &String, value: Bool) -> Bool
fn preferences_set_ttl(store: &KeyValueStore, key: &String, value: &String, ttl_ms: Int) -> Bool
fn preferences_purge_expired(store: &KeyValueStore) -> Int
fn cache_new(capacity: Int) -> Cache
fn cache_get(cache: &mut Cache, key: &String) -> Option<String>
fn cache_set(cache: &mut Cache, key: &String, value: &String, ttl_ms: Int) -> Unit
fn cache_delete(cache: &mut Cache, key: &String) -> Bool
fn cache_clear(cache: &mut Cache) -> Unit
fn cache_len(cache: &Cache) -> Int
fn cache_stats(cache: &Cache) -> KvCacheStats
fn storage_secure_store_new(salt: &String) -> StorageSecureStore
fn storage_secure_store_unlock(store: &mut StorageSecureStore, verified: Bool) -> Bool
fn storage_secure_store_lock(store: &mut StorageSecureStore) -> Unit
fn storage_secure_store_is_unlocked(store: &StorageSecureStore) -> Bool
fn storage_secure_store_set(store: &mut StorageSecureStore, key: &String, value: &String, policy: &SecAccessPolicy, expires_at_ms: Int) -> Result<(), StorageError>
fn storage_secure_store_get(store: &mut StorageSecureStore, key: &String) -> Result<String, StorageError>
fn storage_secure_store_delete(store: &mut StorageSecureStore, key: &String) -> Bool
fn storage_secure_store_names(store: &mut StorageSecureStore) -> List<String>
```
