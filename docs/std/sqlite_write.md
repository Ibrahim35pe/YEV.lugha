# `std/sqlite_write.yev`

YEV standard library: SQLite database WRITER (written in YEV).

Companion to the SQLite reader in std/db.yev (imported here):
this unit creates and modifies real SQLite database files
(file format: sqlite.org/fileformat2.html) that other SQLite
implementations -- verified against Python's sqlite3 module in
scripts/check_sqlite_write.py -- open, query and pass
PRAGMA integrity_check on. It is a structured API in the
style of std/db.yev (no SQL text parser for statements, so
values can never be injected), but the schema SQL stored in
sqlite_schema is generated faithfully, and the CREATE TABLE /
CREATE INDEX SQL of an existing database is parsed so a file
written by another tool can be modified in place.

Completion criteria (declared up front; classification in
docs of the check script and the wave report):
1. Create a database file: 100-byte header (magic, selectable
page size 512..65536, UTF-8, schema format 4, change
counter, in-header database size, version-valid-for),
page-1 schema b-tree.
2. CREATE TABLE with declared types, NOT NULL, UNIQUE,
literal DEFAULT, COLLATE BINARY/NOCASE/RTRIM, single
INTEGER PRIMARY KEY as rowid alias (incl. AUTOINCREMENT
with sqlite_sequence), other single/composite PRIMARY
KEY via sqlite_autoindex; DROP TABLE / DROP INDEX.
3. INSERT / UPDATE / DELETE (by rowid and by single-column
predicate) with SQLite type affinity (numeric text is
converted exactly, correctly rounded like SQLite),
NOT NULL / UNIQUE /
PRIMARY KEY enforcement, statement atomicity (a failed
statement changes nothing), auto-assigned rowids.
4. Values: NULL, full-range signed 64-bit integers (smallest
serial type), IEEE-754 doubles bit-exact (NaN stored as
NULL, as SQLite does), UTF-8 text (incl. empty and
embedded NUL), blobs (incl. empty and every byte value).
5. CREATE [UNIQUE] INDEX, single/multi-column, ASC/DESC,
collations; indexes maintained on every
insert/update/delete so the query planner can use them.
6. Real b-trees: leaf/interior pages, page splits on insert,
multi-level trees, overflow-page chains for large rows
and index entries, overflow freed on delete/update,
deleted pages go to the freelist (trunk/leaf) and are
reused by later allocations before the file grows.
7. Transactions: autocommit per statement by default;
BEGIN/COMMIT/ROLLBACK and SAVEPOINT/RELEASE/ROLLBACK TO.
Uncommitted changes never reach the file; ROLLBACK leaves
the file byte-identical. In rollback-journal mode COMMIT
writes a journal in the real SQLite format (header
sector, page records, checksums) before rewriting the
database file and deletes it after, so a crash
mid-commit is recovered by SQLite itself on next open;
opening a database with a hot journal recovers it the
same way. Change counter increments per commit, schema
cookie per DDL statement.
8. WAL mode (sqlitew_set_journal_mode "wal"/"delete"):
real write-ahead log format (32-byte header, salts,
cumulative checksums, commit frames) interoperable in
both directions with SQLite -- YEV commits are replayed
and checkpointed by Python sqlite3, Python's
uncheckpointed frames are replayed by YEV (and by the
std/db.yev reader). Commit appends changed-page frames
only; checkpoint (explicit, auto at a configurable
frame threshold, or on close) copies the committed
image into the main file and truncates the log. Torn,
corrupt-checksum and uncommitted WAL tails are ignored
on recovery and truncated on the next commit. Reader
handles hold snapshot images, so readers never block
the writer and see the database as of their open; a
stale handle writing or checkpointing over a newer WAL
is refused by name. Model boundary: one writer at a
time, and no live SQLite connection may hold the
database while YEV writes/checkpoints WAL (detected via
the -shm wal-index, which YEV does not maintain, and
refused by name rather than risking lost frames).
9. CHECK constraints (column and table, named and
unnamed), FOREIGN KEY enforcement under
sqlitew_set_foreign_keys (default off, as in SQLite):
child existence, ON DELETE/UPDATE NO ACTION, RESTRICT,
CASCADE, SET NULL, SET DEFAULT, composite and
self-referencing keys, DEFERRABLE INITIALLY DEFERRED
checked at COMMIT with the transaction left active on
failure. Triggers: CREATE/DROP TRIGGER, BEFORE/AFTER
INSERT/UPDATE [OF columns]/DELETE FOR EACH ROW, WHEN,
body INSERT/UPDATE/DELETE/SELECT with
RAISE(ABORT/FAIL/IGNORE/ROLLBACK), creation-order
firing, recursive_triggers off by default. Expressions
(CHECK/WHEN/body) are evaluated with SQLite semantics
(three-valued logic, affinity/collation propagation,
CASE/CAST/IN/BETWEEN/LIKE/GLOB and the common scalar
functions). All of this applies equally to tables
created through this API and to Python-written schema.
10. Open and modify a database written by Python sqlite3:
existing tables/indexes (incl. autoindexes and
AUTOINCREMENT), views and triggers are preserved;
reserved space per page is preserved.
11. VACUUM (both journal modes): rebuild compactly,
dropping the freelist, preserving schema SQL verbatim,
rowids, user_version and application_id. PRAGMA-style
user_version/application_id/journal_mode/foreign_keys/
recursive_triggers/wal_autocheckpoint get/set.

Honest gaps (partial, by name): no WITHOUT ROWID or
virtual tables (refused for DML, preserved untouched), no
generated-column computation, no INSTEAD OF triggers on
views, no INSERT ... SELECT / REPLACE / conflict-clause
handling in trigger bodies, no subqueries or aggregates in
CHECK/WHEN/trigger expressions (all refused by name, never
silently skipped), no expression or partial indexes
(creation not offered; DML on a table carrying one is
refused), ALTER TABLE add/rename/drop column and rename
table (closure pass, named refusals in that section),
no auto-vacuum/
incremental-vacuum databases (refused), no UTF-16
databases (refused), no STRICT-table enforcement, no
DEFAULT expressions beyond literals (inserting a row that
omits such a column is refused), no -shm wal-index
maintenance (see the WAL model boundary in 8), and no
concurrent writers (single-writer model, with stale-writer
detection in WAL mode). Durability (wave 11): journal, WAL
and main-file writes are fsynced in commit order and the
containing directory is fsynced after journal/WAL creation
and deletion, and every persist/checkpoint/journal-mode
change/recovery runs under an exclusive non-blocking flock
on "<path>-yevlock" (a contended writer fails fast with
"database is locked by another writer" instead of
interleaving file writes). This is not SQLite's own POSIX
byte-range locking: a live SQLite connection is still
detected/refused only as described in 8, and there is no
pwrite, so whole-file rewrites remain. The page image is
held in memory; rollback
mode rewrites the whole file per commit and WAL checkpoint
rewrites the main file, so this is not yet a
large-database/high-throughput writer; batch bulk work in
one transaction or insert_many. Rowid auto-assignment at
the i64 maximum errors instead of picking a random rowid.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, the example below imports:

```text
import "../../std/sqlite_write.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/sqlite_write.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/sqlite_write.yev (see docs/std/sqlite_write.md).
// Build and run: yevc run examples/std/sqlite_write.yev
// Expected stdout:
// null=true
// int_null=false
// u16_len=2
import "../../std/sqlite_write.yev";

fn main() -> Int {
    println("null=" + to_string(sqlitew_is_null(&sqlitew_null())));
    println("int_null=" + to_string(sqlitew_is_null(&sqlitew_int(42))));
    println("u16_len=" + to_string(sqlitew_u16be_bytes(4660).len()));
    return 0;
}
```

Output:

```output
null=true
int_null=false
u16_len=2
```

## Types

- `struct SqliteWParsedNumber`
- `struct SqliteWBigDiv`
- `struct SqliteWColumn`
- `struct SqliteWCheck`
- `struct SqliteWForeignKey`
- `struct SqliteWIndexCol`
- `struct SqliteWIndex`
- `struct SqliteWTable`
- `struct SqliteWSchemaEntry`
- `struct SqliteWResult`
- `struct SqliteWSqlTok`
- `struct SqliteWParsedIndexCols`
- `struct SqliteWParsedDefault`
- `struct SqliteWParsedReferences`
- `struct SqliteWParsedColumn`
- `struct SqliteWParsedTableConstraint`
- `struct SqliteWSnapshot`
- `struct SqliteWDb`
- `struct SqliteWCheckpoint`
- `struct SqliteWCell`
- `struct SqliteWPageCells`
- `struct SqliteWBuiltCell`
- `struct SqliteWFoundCell`
- `struct SqliteWMaxRowid`
- `struct SqliteWSplit`
- `struct SqliteWDelete`
- `struct SqliteWUniqueProbe`
- `struct SqliteWFoundEntry`
- `struct SqliteWExprCtx`
- `struct SqliteWExprResult`
- `struct SqliteWExprParser`
- `struct SqliteWPreparedRow`
- `struct SqliteWNextRowid`
- `struct SqliteWWhere`
- `struct SqliteWFkParentCols`
- `struct SqliteWTrigger`
- `struct SqliteWTriggerSet`

## Constants

`SQLITEW_OP_IS_NULL`, `SQLITEW_OP_IS_NOT_NULL`, `SQLITEW_AFF_NONE`, `SQLITEW_AFF_TEXT`, `SQLITEW_AFF_NUMERIC`, `SQLITEW_AFF_INTEGER`, `SQLITEW_AFF_REAL`

## Functions

376 top-level functions. Methods on the types above are documented by their declarations in `std/sqlite_write.yev` and by `yevc doc std/sqlite_write.yev`.

```text
fn sqlitew_null() -> SqliteValue
fn sqlitew_int(v: Int) -> SqliteValue
fn sqlitew_real(v: Float) -> SqliteValue
fn sqlitew_text(v: &String) -> SqliteValue
fn sqlitew_blob(v: &String) -> SqliteValue
fn sqlitew_copy_value(v: &SqliteValue) -> SqliteValue
fn sqlitew_is_null(v: &SqliteValue) -> Bool
fn sqlitew_zeros(n: Int) -> String
fn sqlitew_u16be_bytes(v: Int) -> String
fn sqlitew_u32be_bytes(v: Int) -> String
fn sqlitew_splice(s: &String, offset: Int, replacement: &String) -> String
fn sqlitew_join_pieces(parts: List<String>) -> String
fn sqlitew_ascii_lower(s: &String) -> String
fn sqlitew_name_eq(a: &String, b: &String) -> Bool
fn sqlitew_varint_bytes(v: Int) -> String
fn sqlitew_float64be_bytes(x: Float) -> String
fn sqlitew_int_be_bytes(v: Int, width: Int) -> String
fn sqlitew_serial_type(v: &SqliteValue) -> Int
fn sqlitew_serial_width(serial: Int) -> Int
fn sqlitew_encode_record(values: &List<SqliteValue>) -> String
fn sqlitew_kind_rank(kind: &String) -> Int
fn sqlitew_compare_int_float(i: Int, f: Float) -> Int
fn sqlitew_compare_bytes(a: &String, b: &String, collate: &String) -> Int
fn sqlitew_value_compare(a: &SqliteValue, b: &SqliteValue, collate: &String) -> Int
fn sqlitew_values_equal(a: &SqliteValue, b: &SqliteValue, collate: &String) -> Bool
fn sqlitew_float_to_text(x: Float) -> String
fn sqlitew_big_trim(a: List<Int>) -> List<Int>
fn sqlitew_big_mul_small_add(a: &List<Int>, mul: Int, add: Int) -> List<Int>
fn sqlitew_big_from_digits(digits: &List<Int>) -> List<Int>
fn sqlitew_big_pow10(exp: Int) -> List<Int>
fn sqlitew_big_bit_len(a: &List<Int>) -> Int
fn sqlitew_big_shl(a: &List<Int>, shift: Int) -> List<Int>
fn sqlitew_big_cmp(a: &List<Int>, b: &List<Int>) -> Int
fn sqlitew_big_sub(a: &List<Int>, b: &List<Int>) -> List<Int>
fn sqlitew_big_div_small(num: &List<Int>, den: &List<Int>) -> SqliteWBigDiv
fn sqlitew_scale_pow2(value: Float, exp: Int) -> Float
fn sqlitew_decimal_to_float(digits_in: &List<Int>, exp10_in: Int, negative: Bool) -> Float
fn sqlitew_parse_number_text(s: &String) -> SqliteWParsedNumber
fn sqlitew_is_space(b: Int) -> Bool
fn sqlitew_contains(haystack: &String, needle: &String) -> Bool
fn sqlitew_affinity_of(decl_type: &String) -> Int
fn sqlitew_apply_affinity(value: &SqliteValue, affinity: Int) -> SqliteValue
fn sqlitew_column(name: &String, decl_type: &String) -> SqliteWColumn
fn sqlitew_copy_column(c: &SqliteWColumn) -> SqliteWColumn
fn sqlitew_column_check(col: &SqliteWColumn, name: &String, expr: &String) -> SqliteWColumn
fn sqlitew_column_references(col: &SqliteWColumn, parent_table: &String, parent_column: &String, on_delete: &String, on_update: &String, deferred: Bool) -> SqliteWColumn
fn sqlitew_copy_check(c: &SqliteWCheck) -> SqliteWCheck
fn sqlitew_copy_strings(values: &List<String>) -> List<String>
fn sqlitew_copy_fk(fk: &SqliteWForeignKey) -> SqliteWForeignKey
fn sqlitew_table_error(name: &String, message: &String) -> SqliteWTable
fn sqlitew_result_ok(rowid: Int, changes: Int) -> SqliteWResult
fn sqlitew_result_error(message: &String) -> SqliteWResult
fn sqlitew_copy_index_col(c: &SqliteWIndexCol) -> SqliteWIndexCol
fn sqlitew_copy_index(index: &SqliteWIndex) -> SqliteWIndex
fn sqlitew_copy_table(table: &SqliteWTable) -> SqliteWTable
fn sqlitew_copy_entry(e: &SqliteWSchemaEntry) -> SqliteWSchemaEntry
fn sqlitew_copy_result(r: &SqliteWResult) -> SqliteWResult
fn sqlitew_copy_values(values: &List<SqliteValue>) -> List<SqliteValue>
fn sqlitew_copy_ints(values: &List<Int>) -> List<Int>
fn sqlitew_copy_parsed_number(v: &SqliteWParsedNumber) -> SqliteWParsedNumber
fn sqlitew_copy_tok(t: &SqliteWSqlTok) -> SqliteWSqlTok
fn sqlitew_copy_index_cols_list(cols: &List<SqliteWIndexCol>) -> List<SqliteWIndexCol>
fn sqlitew_copy_parsed_index_cols(v: &SqliteWParsedIndexCols) -> SqliteWParsedIndexCols
fn sqlitew_copy_parsed_default(v: &SqliteWParsedDefault) -> SqliteWParsedDefault
fn sqlitew_copy_parsed_column(v: &SqliteWParsedColumn) -> SqliteWParsedColumn
fn sqlitew_copy_parsed_table_constraint( v: &SqliteWParsedTableConstraint) -> SqliteWParsedTableConstraint
fn sqlitew_copy_snapshot(snap: &SqliteWSnapshot) -> SqliteWSnapshot
fn sqlitew_copy_page_cells(v: &SqliteWPageCells) -> SqliteWPageCells
fn sqlitew_copy_built_cell(v: &SqliteWBuiltCell) -> SqliteWBuiltCell
fn sqlitew_copy_found_cell(v: &SqliteWFoundCell) -> SqliteWFoundCell
fn sqlitew_copy_found_entry(v: &SqliteWFoundEntry) -> SqliteWFoundEntry
fn sqlitew_copy_split(v: &SqliteWSplit) -> SqliteWSplit
fn sqlitew_copy_delete(v: &SqliteWDelete) -> SqliteWDelete
fn sqlitew_copy_prepared(v: &SqliteWPreparedRow) -> SqliteWPreparedRow
fn sqlitew_copy_where(v: &SqliteWWhere) -> SqliteWWhere
fn sqlitew_copy_entries(entries: &List<SqliteWSchemaEntry>) -> List<SqliteWSchemaEntry>
fn sqlitew_quote_ident(name: &String) -> String
fn sqlitew_sql_literal(v: &SqliteValue) -> String
fn sqlitew_fk_action_sql(action: &String) -> String
fn sqlitew_create_table_sql(name: &String, columns: &List<SqliteWColumn>, pk_columns: &List<String>, constraints: &List<String>) -> String
fn sqlitew_create_table_sql_opts(name: &String, columns: &List<SqliteWColumn>, pk_columns: &List<String>, constraints: &List<String>, strict: Bool) -> String
fn sqlitew_create_index_sql(name: &String, table: &String, columns: &List<SqliteWIndexCol>, unique: Bool) -> String
fn sqlitew_sql_skip_ws(s: &String, from: Int) -> Int
fn sqlitew_sql_upper(s: &String) -> String
fn sqlitew_is_ident_start(b: Int) -> Bool
fn sqlitew_is_ident_part(b: Int) -> Bool
fn sqlitew_sql_read_ident(s: &String, from: Int) -> SqliteWSqlTok
fn sqlitew_sql_peek_word(s: &String, from: Int) -> String
fn sqlitew_sql_matching_paren(s: &String, open_at: Int) -> Int
fn sqlitew_sql_split_top(s: &String, start: Int, end: Int) -> List<String>
fn sqlitew_sql_trim(s: &String) -> String
fn sqlitew_parse_index_cols(inner: &String) -> SqliteWParsedIndexCols
fn sqlitew_hex_value(b: Int) -> Int
fn sqlitew_parse_default(s: &String, from: Int) -> SqliteWParsedDefault
fn sqlitew_skip_on_conflict(s: &String, from: Int) -> Int
fn sqlitew_empty_fk() -> SqliteWForeignKey
fn sqlitew_copy_parsed_references( v: &SqliteWParsedReferences) -> SqliteWParsedReferences
fn sqlitew_parse_references(s: &String, from: Int) -> SqliteWParsedReferences
fn sqlitew_is_constraint_word(word: &String) -> Bool
fn sqlitew_parse_column_def(seg: &String) -> SqliteWParsedColumn
fn sqlitew_parse_table_constraint( seg: &String) -> SqliteWParsedTableConstraint
fn sqlitew_column_index(table: &SqliteWTable, name: &String) -> Int
fn sqlitew_resolve_index_cols(table: &SqliteWTable, index: &mut SqliteWIndex) -> Bool
fn sqlitew_make_autoindex(origin: &String, columns: List<SqliteWIndexCol>) -> SqliteWIndex
fn sqlitew_parse_create_table(sql: &String, root_page: Int) -> SqliteWTable
fn sqlitew_parse_create_index(sql: &String, root_page: Int) -> SqliteWIndex
fn sqlitew_empty_snapshot() -> SqliteWSnapshot
fn sqlitew_db_error(path: &String, message: &String) -> SqliteWDb
fn sqlitew_fail(db: &mut SqliteWDb, message: &String) -> Bool
fn sqlitew_clear_cache(db: &mut SqliteWDb) -> Unit
fn sqlitew_usable(db: &SqliteWDb) -> Int
fn sqlitew_copy_pages(pages: &List<String>) -> List<String>
fn sqlitew_snapshot(db: &SqliteWDb) -> SqliteWSnapshot
fn sqlitew_restore(db: &mut SqliteWDb, snap: &SqliteWSnapshot) -> Unit
fn sqlitew_set_page(db: &mut SqliteWDb, pgno: Int, content: &String) -> Unit
fn sqlitew_begin_statement(db: &mut SqliteWDb) -> Bool
fn sqlitew_rollback_statement(db: &mut SqliteWDb) -> Unit
fn sqlitew_end_statement(db: &mut SqliteWDb) -> Unit
fn sqlitew_render_header(db: &mut SqliteWDb) -> Unit
fn sqlitew_serialize(db: &mut SqliteWDb) -> String
fn sqlitew_page_count(db: &SqliteWDb) -> Int
fn sqlitew_freelist_count(db: &SqliteWDb) -> Int
fn sqlitew_dir_of(path: &String) -> String
fn sqlitew_sync_dir_of(path: &String) -> Bool
fn sqlitew_try_lock(path: &String) -> Int
fn sqlitew_journal_path(path: &String) -> String
fn sqlitew_journal_checksum(data: &String, nonce: Int) -> Int
fn sqlitew_write_rollback_journal(db: &mut SqliteWDb) -> Bool
fn sqlitew_recover_journal(path: &String) -> Bool
fn sqlitew_recover_journal_unlocked(path: &String) -> Bool
fn sqlitew_persist(db: &mut SqliteWDb) -> Bool
fn sqlitew_persist_unlocked(db: &mut SqliteWDb) -> Bool
fn sqlitew_wal_path(path: &String) -> String
fn sqlitew_journal_mode(db: &SqliteWDb) -> String
fn sqlitew_wal_header_bytes(db: &SqliteWDb) -> String
fn sqlitew_random_u32() -> Int
fn sqlitew_wal_read_current(db: &mut SqliteWDb) -> SqliteWalReplay
fn sqlitew_main_file_counter(db: &SqliteWDb) -> Int
fn sqlitew_wal_shm_present(db: &SqliteWDb) -> Bool
fn sqlitew_persist_wal(db: &mut SqliteWDb) -> Bool
fn sqlitew_wal_checkpoint(db: &mut SqliteWDb) -> Int
fn sqlitew_wal_checkpoint_unlocked(db: &mut SqliteWDb) -> Int
fn sqlitew_copy_checkpoint(c: &SqliteWCheckpoint) -> SqliteWCheckpoint
fn sqlitew_wal_checkpoint_mode(db: &mut SqliteWDb, mode: &String) -> SqliteWCheckpoint
fn sqlitew_wal_frame_count(db: &SqliteWDb) -> Int
fn sqlitew_set_wal_autocheckpoint(db: &mut SqliteWDb, frames: Int) -> Bool
fn sqlitew_set_journal_mode(db: &mut SqliteWDb, mode: &String) -> Bool
fn sqlitew_set_journal_mode_unlocked(db: &mut SqliteWDb, mode: &String) -> Bool
fn sqlitew_valid_page_size(page_size: Int) -> Bool
fn sqlitew_empty_leaf_page(db: &SqliteWDb, pgno: Int) -> String
fn sqlitew_new_db(path: &String, page_size: Int, committed_exists: Bool) -> SqliteWDb
fn sqlitew_create(path: &String, page_size: Int) -> SqliteWDb
fn sqlitew_open(path: &String) -> SqliteWDb
fn sqlitew_close(db: &mut SqliteWDb) -> Bool
fn sqlitew_image_differs_committed(db: &SqliteWDb) -> Bool
fn sqlitew_begin(db: &mut SqliteWDb) -> Bool
fn sqlitew_commit(db: &mut SqliteWDb) -> Bool
fn sqlitew_rollback(db: &mut SqliteWDb) -> Bool
fn sqlitew_savepoint(db: &mut SqliteWDb, name: &String) -> Bool
fn sqlitew_find_savepoint(db: &SqliteWDb, name: &String) -> Int
fn sqlitew_release(db: &mut SqliteWDb, name: &String) -> Bool
fn sqlitew_rollback_to(db: &mut SqliteWDb, name: &String) -> Bool
fn sqlitew_finish_statement(db: &mut SqliteWDb, changed: Bool) -> Bool
fn sqlitew_user_version(db: &SqliteWDb) -> Int
fn sqlitew_application_id(db: &SqliteWDb) -> Int
fn sqlitew_set_user_version(db: &mut SqliteWDb, value: Int) -> Bool
fn sqlitew_set_application_id(db: &mut SqliteWDb, value: Int) -> Bool
fn sqlitew_set_foreign_keys(db: &mut SqliteWDb, enabled: Bool) -> Bool
fn sqlitew_foreign_keys(db: &SqliteWDb) -> Bool
fn sqlitew_set_recursive_triggers(db: &mut SqliteWDb, enabled: Bool) -> Bool
fn sqlitew_recursive_triggers(db: &SqliteWDb) -> Bool
fn sqlitew_alloc_page(db: &mut SqliteWDb) -> Int
fn sqlitew_free_page(db: &mut SqliteWDb, pgno: Int) -> Bool
fn sqlitew_overflow_chain(db: &SqliteWDb, first: Int) -> List<Int>
fn sqlitew_free_overflow(db: &mut SqliteWDb, first: Int) -> Bool
fn sqlitew_empty_cell() -> SqliteWCell
fn sqlitew_copy_cell(cell: &SqliteWCell) -> SqliteWCell
fn sqlitew_local_payload(db: &SqliteWDb, payload_len: Int, table_leaf: Bool) -> Int
fn sqlitew_spills(db: &SqliteWDb, payload_len: Int, table_leaf: Bool) -> Bool
fn sqlitew_page_cells_error(message: &String) -> SqliteWPageCells
fn sqlitew_read_overflow(db: &SqliteWDb, first: Int, local: &String, total: Int) -> String
fn sqlitew_parse_page_ex(db: &SqliteWDb, pgno: Int, decode: Bool, keep_encoded: Bool, keep_payload: Bool) -> SqliteWPageCells
fn sqlitew_parse_page(db: &SqliteWDb, pgno: Int) -> SqliteWPageCells
fn sqlitew_cell_stored_len(page_type: Int, cell: &SqliteWCell) -> Int
fn sqlitew_cells_total_len(page_type: Int, cells: &List<SqliteWCell>) -> Int
fn sqlitew_page_fits(db: &SqliteWDb, pgno: Int, page_type: Int, cells: &List<SqliteWCell>) -> Bool
fn sqlitew_build_page(db: &SqliteWDb, pgno: Int, page_type: Int, cells: &List<SqliteWCell>, rightmost: Int) -> String
fn sqlitew_write_page(db: &mut SqliteWDb, pgno: Int, page_type: Int, cells: &List<SqliteWCell>, rightmost: Int) -> Bool
fn sqlitew_alloc_overflow(db: &mut SqliteWDb, payload: &String, local: Int) -> Int
fn sqlitew_build_table_cell(db: &mut SqliteWDb, rowid: Int, payload: &String, values: &List<SqliteValue>) -> SqliteWBuiltCell
fn sqlitew_build_index_cell(db: &mut SqliteWDb, values: &List<SqliteValue>) -> SqliteWBuiltCell
fn sqlitew_scan_table_rec(db: &SqliteWDb, pgno: Int, depth: Int, out: &mut List<SqliteWCell>) -> Bool
fn sqlitew_scan_table(db: &mut SqliteWDb, root: Int) -> List<SqliteWCell>
fn sqlitew_scan_index_rec(db: &SqliteWDb, pgno: Int, depth: Int, out: &mut List<SqliteWCell>) -> Bool
fn sqlitew_scan_index(db: &mut SqliteWDb, root: Int) -> List<SqliteWCell>
fn sqlitew_collect_btree_rec(db: &SqliteWDb, pgno: Int, depth: Int, pages: &mut List<Int>, overflow: &mut List<Int>) -> Bool
fn sqlitew_free_btree(db: &mut SqliteWDb, root: Int) -> Bool
fn sqlitew_find_row_ex(db: &SqliteWDb, root: Int, rowid: Int, decode: Bool) -> SqliteWFoundCell
fn sqlitew_find_row(db: &SqliteWDb, root: Int, rowid: Int) -> SqliteWFoundCell
fn sqlitew_find_row_light(db: &SqliteWDb, root: Int, rowid: Int) -> SqliteWFoundCell
fn sqlitew_max_rowid(db: &SqliteWDb, root: Int) -> SqliteWMaxRowid
fn sqlitew_no_split() -> SqliteWSplit
fn sqlitew_split_failed() -> SqliteWSplit
fn sqlitew_subcells(cells: &List<SqliteWCell>, start: Int, end: Int) -> List<SqliteWCell>
fn sqlitew_page_fits_bytes(db: &SqliteWDb, pgno: Int, page_type: Int, cell_count: Int, total_bytes: Int) -> Bool
fn sqlitew_prefix_lens(page_type: Int, cells: &List<SqliteWCell>) -> List<Int>
fn sqlitew_take_tail(cells: &mut List<SqliteWCell>, start: Int) -> List<SqliteWCell>
fn sqlitew_choose_leaf_split(db: &SqliteWDb, pgno: Int, page_type: Int, cells: &List<SqliteWCell>) -> Int
fn sqlitew_choose_index_leaf_split(db: &SqliteWDb, pgno: Int, cells: &List<SqliteWCell>) -> Int
fn sqlitew_choose_interior_split(db: &SqliteWDb, pgno: Int, page_type: Int, cells: &List<SqliteWCell>) -> Int
fn sqlitew_table_insert_rec(db: &mut SqliteWDb, pgno: Int, cell: &SqliteWCell) -> SqliteWSplit
fn sqlitew_table_insert(db: &mut SqliteWDb, root: Int, cell: &SqliteWCell) -> Bool
fn sqlitew_index_entry_compare(index: &SqliteWIndex, a: &List<SqliteValue>, b: &List<SqliteValue>) -> Int
fn sqlitew_index_key_compare(index: &SqliteWIndex, a: &List<SqliteValue>, b: &List<SqliteValue>) -> Int
fn sqlitew_index_insert_rec(db: &mut SqliteWDb, pgno: Int, index: &SqliteWIndex, cell: &SqliteWCell) -> SqliteWSplit
fn sqlitew_index_insert(db: &mut SqliteWDb, index: &SqliteWIndex, cell: &SqliteWCell) -> Bool
fn sqlitew_delete_result(ok: Bool, found: Bool) -> SqliteWDelete
fn sqlitew_collapse_child(db: &mut SqliteWDb, pgno: Int, child_page: Int) -> Bool
fn sqlitew_unlink_empty_child(db: &mut SqliteWDb, pgno: Int, page_type: Int, cells: List<SqliteWCell>, rightmost: Int, child_index: Int, child_page: Int) -> Bool
fn sqlitew_table_delete_rec(db: &mut SqliteWDb, pgno: Int, rowid: Int, is_root: Bool) -> SqliteWDelete
fn sqlitew_table_delete(db: &mut SqliteWDb, root: Int, rowid: Int) -> SqliteWDelete
fn sqlitew_index_entry_location(db: &SqliteWDb, index: &SqliteWIndex, values: &List<SqliteValue>) -> Int
fn sqlitew_index_delete_rec(db: &mut SqliteWDb, pgno: Int, index: &SqliteWIndex, values: &List<SqliteValue>, is_root: Bool) -> SqliteWDelete
fn sqlitew_unique_probe_rec(db: &SqliteWDb, pgno: Int, index: &SqliteWIndex, values: &List<SqliteValue>, exclude_rowid: Int, depth: Int) -> SqliteWUniqueProbe
fn sqlitew_unique_conflict(db: &SqliteWDb, index: &SqliteWIndex, values: &List<SqliteValue>, exclude_rowid: Int) -> SqliteWUniqueProbe
fn sqlitew_schema_entries(db: &mut SqliteWDb) -> List<SqliteWSchemaEntry>
fn sqlitew_empty_entry() -> SqliteWSchemaEntry
fn sqlitew_find_entry(db: &mut SqliteWDb, kind: &String, name: &String) -> SqliteWFoundEntry
fn sqlitew_autoindex_suffix(name: &String) -> Int
fn sqlitew_load_table(db: &mut SqliteWDb, name: &String) -> SqliteWTable
fn sqlitew_insert_schema_row(db: &mut SqliteWDb, kind: &String, name: &String, tbl_name: &String, root_page: Int, has_sql: Bool, sql: &String) -> Bool
fn sqlitew_delete_schema_row(db: &mut SqliteWDb, rowid: Int) -> Bool
fn sqlitew_stored_column_count(table: &SqliteWTable) -> Int
fn sqlitew_compute_generated(table: &SqliteWTable, values: &mut List<SqliteValue>, rowid: Int) -> String
fn sqlitew_strict_check(table: &SqliteWTable, at: Int, value: &SqliteValue) -> String
fn sqlitew_row_values(table: &SqliteWTable, cell: &SqliteWCell) -> List<SqliteValue>
fn sqlitew_index_entry_values(table: &SqliteWTable, index: &SqliteWIndex, row_values: &List<SqliteValue>, rowid: Int) -> List<SqliteValue>
fn sqlitew_sort_index_cells(cells: List<SqliteWCell>, index: &SqliteWIndex) -> List<SqliteWCell>
fn sqlitew_rebuild_index(db: &mut SqliteWDb, table: &SqliteWTable, index: &SqliteWIndex) -> Bool
fn sqlitew_known_collate(collate: &String) -> Bool
fn sqlitew_fk_targets(sql: &String) -> List<String>
fn sqlitew_check_writable_table(db: &mut SqliteWDb, table: &SqliteWTable) -> Bool
fn sqlitew_check_writable_inner(db: &mut SqliteWDb, table: &SqliteWTable) -> Bool
fn sqlitew_index_col(name: &String) -> SqliteWIndexCol
fn sqlitew_valid_decl_type(decl_type: &String) -> Bool
fn sqlitew_valid_fk_action(action: &String) -> Bool
fn sqlitew_create_table_inner(db: &mut SqliteWDb, name: &String, columns: &List<SqliteWColumn>, pk_columns: &List<String>, constraints: &List<String>) -> Bool
fn sqlitew_create_table_inner_opts(db: &mut SqliteWDb, name: &String, columns: &List<SqliteWColumn>, pk_columns: &List<String>, constraints: &List<String>, strict: Bool) -> Bool
fn sqlitew_create_table(db: &mut SqliteWDb, name: &String, columns: List<SqliteWColumn>, pk_columns: List<String>) -> Bool
fn sqlitew_create_table_ex(db: &mut SqliteWDb, name: &String, columns: List<SqliteWColumn>, pk_columns: List<String>, constraints: List<String>) -> Bool
fn sqlitew_create_table_strict(db: &mut SqliteWDb, name: &String, columns: List<SqliteWColumn>, pk_columns: List<String>) -> Bool
fn sqlitew_column_generated(col: &SqliteWColumn, expr: &String, stored: Bool) -> SqliteWColumn
fn sqlitew_create_index_inner(db: &mut SqliteWDb, name: &String, table_name: &String, columns: &List<SqliteWIndexCol>, unique: Bool) -> Bool
fn sqlitew_create_index(db: &mut SqliteWDb, name: &String, table_name: &String, columns: List<SqliteWIndexCol>, unique: Bool) -> Bool
fn sqlitew_drop_table_inner(db: &mut SqliteWDb, name: &String) -> Bool
fn sqlitew_drop_table(db: &mut SqliteWDb, name: &String) -> Bool
fn sqlitew_drop_index_inner(db: &mut SqliteWDb, name: &String) -> Bool
fn sqlitew_drop_index(db: &mut SqliteWDb, name: &String) -> Bool
fn sqlitew_expr_ctx(table: &SqliteWTable, row_values: &List<SqliteValue>, rowid: Int) -> SqliteWExprCtx
fn sqlitew_copy_expr_ctx(ctx: &SqliteWExprCtx) -> SqliteWExprCtx
fn sqlitew_expr_ok(value: &SqliteValue) -> SqliteWExprResult
fn sqlitew_expr_error(message: &String) -> SqliteWExprResult
fn sqlitew_copy_expr_result(r: &SqliteWExprResult) -> SqliteWExprResult
fn sqlitew_value_to_number(v: &SqliteValue) -> SqliteValue
fn sqlitew_parse_number_prefix(s: &String) -> SqliteWParsedNumber
fn sqlitew_value_to_int(v: &SqliteValue) -> Int
fn sqlitew_value_to_float(v: &SqliteValue) -> Float
fn sqlitew_value_to_text(v: &SqliteValue) -> String
fn sqlitew_value_truth(v: &SqliteValue) -> Int
fn sqlitew_bool_value(truth: Int) -> SqliteValue
fn sqlitew_compare_operands(a: &SqliteWExprResult, b: &SqliteWExprResult) -> Int
fn sqlitew_expr_skip_ws(p: &mut SqliteWExprParser) -> Unit
fn sqlitew_expr_peek_word(p: &mut SqliteWExprParser) -> String
fn sqlitew_expr_eat_word(p: &mut SqliteWExprParser, word: &String) -> Bool
fn sqlitew_expr_eat(p: &mut SqliteWExprParser, text: &String) -> Bool
fn sqlitew_expr_peek_byte(p: &mut SqliteWExprParser) -> Int
fn sqlitew_eval_expr(expr: &String, ctx: &SqliteWExprCtx) -> SqliteWExprResult
fn sqlitew_expr_validate(expr: &String, table: &SqliteWTable) -> String
fn sqlitew_parse_or(p: &mut SqliteWExprParser) -> SqliteWExprResult
fn sqlitew_parse_and(p: &mut SqliteWExprParser) -> SqliteWExprResult
fn sqlitew_parse_not(p: &mut SqliteWExprParser) -> SqliteWExprResult
fn sqlitew_like_match(pattern: &String, text: &String, escape: Int, glob: Bool) -> Bool
fn sqlitew_like_byte_eq(pattern_byte: Int, text_byte: Int, glob: Bool) -> Bool
fn sqlitew_parse_comparison(p: &mut SqliteWExprParser) -> SqliteWExprResult
fn sqlitew_parse_bitwise(p: &mut SqliteWExprParser) -> SqliteWExprResult
fn sqlitew_arith(left: &SqliteWExprResult, right: &SqliteWExprResult, op: &String) -> SqliteWExprResult
fn sqlitew_parse_additive(p: &mut SqliteWExprParser) -> SqliteWExprResult
fn sqlitew_parse_multiplicative(p: &mut SqliteWExprParser) -> SqliteWExprResult
fn sqlitew_parse_concat(p: &mut SqliteWExprParser) -> SqliteWExprResult
fn sqlitew_parse_unary(p: &mut SqliteWExprParser) -> SqliteWExprResult
fn sqlitew_parse_postfix(p: &mut SqliteWExprParser) -> SqliteWExprResult
fn sqlitew_resolve_column(ctx: &SqliteWExprCtx, qualifier: &String, name: &String) -> SqliteWExprResult
fn sqlitew_parse_number_literal(p: &mut SqliteWExprParser) -> SqliteWExprResult
fn sqlitew_parse_string_literal(p: &mut SqliteWExprParser) -> SqliteWExprResult
fn sqlitew_cast_value(value: &SqliteValue, type_name: &String) -> SqliteValue
fn sqlitew_parse_case(p: &mut SqliteWExprParser) -> SqliteWExprResult
fn sqlitew_parse_primary(p: &mut SqliteWExprParser) -> SqliteWExprResult
fn sqlitew_utf8_char_len(s: &String, at: Int) -> Int
fn sqlitew_utf8_count(s: &String) -> Int
fn sqlitew_utf8_slice_chars(s: &String, start_char: Int, char_count: Int) -> String
fn sqlitew_ascii_case(s: &String, upper: Bool) -> String
fn sqlitew_trim_text(s: &String, chars: &String, left: Bool, right: Bool) -> String
fn sqlitew_parse_function(p: &mut SqliteWExprParser, name: &String) -> SqliteWExprResult
fn sqlitew_fn_arity(name: &String, args: &List<SqliteWExprResult>, min: Int, max: Int) -> SqliteWExprResult
fn sqlitew_call_function(name: &String, args: &List<SqliteWExprResult>) -> SqliteWExprResult
fn sqlitew_prepared_error(message: &String) -> SqliteWPreparedRow
fn sqlitew_sequence_value(db: &mut SqliteWDb, table_name: &String) -> Int
fn sqlitew_next_rowid(db: &mut SqliteWDb, table: &SqliteWTable) -> SqliteWNextRowid
fn sqlitew_prepare_insert(db: &mut SqliteWDb, table: &SqliteWTable, col_names: &List<String>, values: &List<SqliteValue>, full_row: Bool) -> SqliteWPreparedRow
fn sqlitew_check_unique(db: &mut SqliteWDb, table: &SqliteWTable, row_values: &List<SqliteValue>, rowid: Int, exclude_rowid: Int) -> Bool
fn sqlitew_check_unique_ex(db: &mut SqliteWDb, table: &SqliteWTable, row_values: &List<SqliteValue>, rowid: Int, exclude_rowid: Int, probe_by_scan: Bool) -> Bool
fn sqlitew_sequence_update(db: &mut SqliteWDb, table: &SqliteWTable, rowid: Int) -> Bool
fn sqlitew_insert_prepared(db: &mut SqliteWDb, table: &SqliteWTable, prepared: &SqliteWPreparedRow, extras: &List<SqliteValue>) -> Bool
fn sqlitew_insert_prepared_ex(db: &mut SqliteWDb, table: &SqliteWTable, prepared: &SqliteWPreparedRow, extras: &List<SqliteValue>, skip: &List<Int>) -> Bool
fn sqlitew_insert_inner(db: &mut SqliteWDb, table: &SqliteWTable, col_names: &List<String>, values: &List<SqliteValue>, full_row: Bool) -> SqliteWResult
fn sqlitew_insert(db: &mut SqliteWDb, table_name: &String, row: List<SqliteValue>) -> SqliteWResult
fn sqlitew_insert_cols(db: &mut SqliteWDb, table_name: &String, col_names: List<String>, values: List<SqliteValue>) -> SqliteWResult
fn sqlitew_insert_many(db: &mut SqliteWDb, table_name: &String, rows: List<List<SqliteValue>>) -> SqliteWResult
fn sqlitew_rebuild_marked(db: &mut SqliteWDb, table: &SqliteWTable, marks: &List<Int>) -> Bool
fn sqlitew_delete_row(db: &mut SqliteWDb, table: &SqliteWTable, cell: &SqliteWCell) -> Bool
fn sqlitew_delete_row_ex(db: &mut SqliteWDb, table: &SqliteWTable, cell: &SqliteWCell, rebuild: &mut List<Int>) -> Bool
fn sqlitew_update_row(db: &mut SqliteWDb, table: &SqliteWTable, cell: &SqliteWCell, col_names: &List<String>, values: &List<SqliteValue>) -> Bool
fn sqlitew_prepare_update(db: &mut SqliteWDb, table: &SqliteWTable, cell: &SqliteWCell, col_names: &List<String>, values: &List<SqliteValue>) -> SqliteWPreparedRow
fn sqlitew_update_row_ex(db: &mut SqliteWDb, table: &SqliteWTable, cell: &SqliteWCell, col_names: &List<String>, values: &List<SqliteValue>, rebuild: &mut List<Int>) -> Bool
fn sqlitew_prepare_where(table: &SqliteWTable, where_col: &String, op: Int, where_value: &SqliteValue) -> SqliteWWhere
fn sqlitew_row_matches(table: &SqliteWTable, cell: &SqliteWCell, where: &SqliteWWhere) -> Bool
fn sqlitew_update_where(db: &mut SqliteWDb, table_name: &String, where_col: &String, op: Int, where_value: SqliteValue, set_cols: List<String>, set_values: List<SqliteValue>) -> SqliteWResult
fn sqlitew_delete_where(db: &mut SqliteWDb, table_name: &String, where_col: &String, op: Int, where_value: SqliteValue) -> SqliteWResult
fn sqlitew_update_rowid(db: &mut SqliteWDb, table_name: &String, rowid: Int, set_cols: List<String>, set_values: List<SqliteValue>) -> SqliteWResult
fn sqlitew_delete_rowid(db: &mut SqliteWDb, table_name: &String, rowid: Int) -> SqliteWResult
fn sqlitew_table_names(db: &mut SqliteWDb) -> List<String>
fn sqlitew_rows(db: &mut SqliteWDb, table_name: &String) -> List<SqliteCell>
fn sqlitew_count(db: &mut SqliteWDb, table_name: &String) -> Int
fn sqlitew_check_constraints(db: &mut SqliteWDb, table: &SqliteWTable, values: &List<SqliteValue>, rowid: Int) -> Bool
fn sqlitew_copy_fk_parent_cols(v: &SqliteWFkParentCols) -> SqliteWFkParentCols
fn sqlitew_fk_parent_cols(fk: &SqliteWForeignKey, child_table: &String, parent: &SqliteWTable) -> SqliteWFkParentCols
fn sqlitew_fk_key_equal(parent: &SqliteWTable, parent_cols: &List<String>, parent_values: &List<SqliteValue>, parent_rowid: Int, child_values: &List<SqliteValue>) -> Bool
fn sqlitew_fk_child_values(table: &SqliteWTable, fk: &SqliteWForeignKey, values: &List<SqliteValue>) -> List<SqliteValue>
fn sqlitew_fk_child_check(db: &mut SqliteWDb, table: &SqliteWTable, values: &List<SqliteValue>, rowid: Int, deferred_only: Bool) -> Bool
fn sqlitew_fk_validate_deferred(db: &mut SqliteWDb) -> Bool
fn sqlitew_fk_parent_actions(db: &mut SqliteWDb, table: &SqliteWTable, old_values: &List<SqliteValue>, old_rowid: Int, new_values: &List<SqliteValue>, new_rowid: Int, is_delete: Bool) -> Bool
fn sqlitew_trigger_error(message: &String) -> SqliteWTrigger
fn sqlitew_copy_trigger(t: &SqliteWTrigger) -> SqliteWTrigger
fn sqlitew_parse_trigger(sql: &String) -> SqliteWTrigger
fn sqlitew_load_triggers(db: &mut SqliteWDb, table_name: &String) -> List<SqliteWTrigger>
fn sqlitew_all_fks(db: &mut SqliteWDb) -> Bool
fn sqlitew_split_statements(body: &String) -> List<String>
fn sqlitew_trigger_ctx(trigger_table: &SqliteWTable, old_values: &List<SqliteValue>, old_rowid: Int, has_old: Bool, new_values: &List<SqliteValue>, new_rowid: Int, has_new: Bool) -> SqliteWExprCtx
fn sqlitew_exec_trigger_body(db: &mut SqliteWDb, trigger: &SqliteWTrigger, trigger_table: &SqliteWTable, old_values: &List<SqliteValue>, old_rowid: Int, has_old: Bool, new_values: &List<SqliteValue>, new_rowid: Int, has_new: Bool) -> Bool
fn sqlitew_exec_trigger_statement( db: &mut SqliteWDb, stmt: &String, trigger_table: &SqliteWTable, old_values: &List<SqliteValue>, old_rowid: Int, has_old: Bool, new_values: &List<SqliteValue>, new_rowid: Int, has_new: Bool) -> Bool
fn sqlitew_exec_trigger_select(db: &mut SqliteWDb, stmt: &String, ctx: &SqliteWExprCtx) -> Bool
fn sqlitew_exec_trigger_insert(db: &mut SqliteWDb, stmt: &String, ctx: &SqliteWExprCtx) -> Bool
fn sqlitew_copy_trigger_set(v: &SqliteWTriggerSet) -> SqliteWTriggerSet
fn sqlitew_parse_trigger_set(stmt: &String, from: Int) -> SqliteWTriggerSet
fn sqlitew_exec_trigger_update(db: &mut SqliteWDb, stmt: &String, ctx: &SqliteWExprCtx) -> Bool
fn sqlitew_exec_trigger_delete(db: &mut SqliteWDb, stmt: &String, ctx: &SqliteWExprCtx) -> Bool
fn sqlitew_fire_triggers(db: &mut SqliteWDb, table: &SqliteWTable, timing: &String, event: &String, set_cols: &List<String>, old_values: &List<SqliteValue>, old_rowid: Int, has_old: Bool, new_values: &List<SqliteValue>, new_rowid: Int, has_new: Bool) -> Bool
fn sqlitew_insert_row_full(db: &mut SqliteWDb, table: &SqliteWTable, col_names: &List<String>, values: &List<SqliteValue>, full_row: Bool) -> SqliteWResult
fn sqlitew_update_row_full(db: &mut SqliteWDb, table: &SqliteWTable, cell: &SqliteWCell, col_names: &List<String>, values: &List<SqliteValue>, rebuild: &mut List<Int>) -> Bool
fn sqlitew_delete_row_full(db: &mut SqliteWDb, table: &SqliteWTable, cell: &SqliteWCell, rebuild: &mut List<Int>) -> Bool
fn sqlitew_statement_failed(db: &mut SqliteWDb, message: &String) -> Unit
fn sqlitew_create_trigger(db: &mut SqliteWDb, sql: &String) -> Bool
fn sqlitew_drop_trigger(db: &mut SqliteWDb, name: &String) -> Bool
fn sqlitew_vacuum_inner(db: &mut SqliteWDb) -> Bool
fn sqlitew_vacuum(db: &mut SqliteWDb) -> Bool
fn sqlitew_update_schema_entry(db: &mut SqliteWDb, entry: &SqliteWSchemaEntry) -> Bool
fn sqlitew_sql_rewrite_ident(sql: &String, old: &String, new_name: &String, mode: Int, after: &String) -> String
fn sqlitew_sql_mentions_ident(sql: &String, name: &String) -> Bool
fn sqlitew_alter_finish(db: &mut SqliteWDb) -> Bool
fn sqlitew_alter_begin(db: &mut SqliteWDb, table_name: &String) -> SqliteWTable
fn sqlitew_alter_fail(db: &mut SqliteWDb, message: &String) -> Bool
fn sqlitew_column_def_sql(c: &SqliteWColumn) -> String
fn sqlitew_add_column(db: &mut SqliteWDb, table_name: &String, column: SqliteWColumn) -> Bool
fn sqlitew_rename_table(db: &mut SqliteWDb, old_name: &String, new_name: &String) -> Bool
fn sqlitew_rename_column(db: &mut SqliteWDb, table_name: &String, old_name: &String, new_name: &String) -> Bool
fn sqlitew_drop_column(db: &mut SqliteWDb, table_name: &String, column_name: &String) -> Bool
```
