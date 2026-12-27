# `std/db.yev`

YEV standard library: embedded table database (written in YEV).

A Db holds named tables; a table has named columns and rows of
DbValue cells (null / bool / int / float / text). Queries are
built with db_query + db_where / db_select_cols / db_order_by /
db_limit / db_offset and run with db_run -- a small, typed,
in-process equivalent of
SELECT cols FROM t WHERE col OP value ORDER BY col DESC
LIMIT n OFFSET m
There is deliberately no SQL text parser: the builder cannot be
injected into, and a misspelled column is reported in
DbResult.error instead of silently returning no rows.

Persistence (db_save / db_load) is a documented line format:
YEVDB1
TABLE<TAB>name<TAB>col<TAB>col...
ROW<TAB>cell<TAB>cell...        (one per row, after its TABLE)
Cells are tagged: N (null), B0/B1, I<decimal>, F<sign>:<exp>:
<mantissa> (exact IEEE-754 decomposition, so floats round-trip
bit-for-bit; Fnan / Finf / F-inf for the specials), T<text>.
Names and text are escaped (\\, \t, \n, \r, \0), so any byte
string round-trips. This is a whole-database snapshot format,
not a WAL: db_save rewrites the file, there are no transactions
and no concurrent writers. Loading a malformed file returns
None rather than a half-built database.

## Status

**(2) complete except deferred device/platform proof** — component `storage/db`; audit basis: closure16-d (2) list #22. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/db.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/db.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/db.yev (see docs/std/db.md).
// Build and run: yevc run examples/std/db.yev
// Expected stdout:
// tables=1
// rows=2
import "../../std/db.yev";

fn main() -> Int {
    var db = db_new();
    db_create_table(&mut db, &"items", ["name", "price"]);
    db_insert(&mut db, &"items", [db_text(&"pen"), db_int(5)]);
    db_insert(&mut db, &"items", [db_text(&"book"), db_int(20)]);
    let result = db_run(&db, &db_query(&"items"));
    println("tables=" + to_string(db_table_names(&db).len()));
    println("rows=" + to_string(result.rows.len()));
    return 0;
}
```

Output:

```output
tables=1
rows=2
```

## Types

- `struct DbValue`
- `struct DbTable`
- `struct Db`
- `struct DbQuery`
- `struct DbResult`
- `struct DbUnescaped`
- `struct DbParsedInt`
- `struct SqliteHeader`
- `struct SqlitePage`
- `struct SqliteVarint`
- `struct SqliteValue`
- `struct SqliteRecord`
- `struct SqliteCell`
- `struct SqliteWalReplay`
- `struct SqliteWalChecksum`
- `struct SqliteLazyDb`
- `struct SqliteLazyPageInfo`
- `struct SqliteLazyPayload`

## Constants

`DB_NULL`, `DB_BOOL`, `DB_INT`, `DB_FLOAT`, `DB_TEXT`, `DB_BLOB`, `DB_OP_EQ`, `DB_OP_NE`, `DB_OP_LT`, `DB_OP_LE`, `DB_OP_GT`, `DB_OP_GE`, `DB_OP_CONTAINS`

## Functions

140 top-level functions. Methods on the types above are documented by their declarations in `std/db.yev` and by `yevc doc std/db.yev`.

```text
fn db_null() -> DbValue
fn db_bool(v: Bool) -> DbValue
fn db_int(v: Int) -> DbValue
fn db_float(v: Float) -> DbValue
fn db_blob(v: &String) -> DbValue
fn db_text(v: &String) -> DbValue
fn db_copy_value(v: &DbValue) -> DbValue
fn db_is_null(v: &DbValue) -> Bool
fn db_is_number(v: &DbValue) -> Bool
fn db_as_float(v: &DbValue) -> Float
fn db_kind_name(kind: Int) -> String
fn db_is_nan(x: Float) -> Bool
fn db_value_to_string(v: &DbValue) -> String
fn db_compare_int_float(i: Int, f: Float) -> Int
fn db_value_compare(a: &DbValue, b: &DbValue) -> Int
fn db_kind_rank(kind: Int) -> Int
fn db_string_compare(a: &String, b: &String) -> Int
fn db_value_equals(a: &DbValue, b: &DbValue) -> Bool
fn db_contains(haystack: &String, needle: &String) -> Bool
fn db_matches(cell: &DbValue, op: Int, value: &DbValue) -> Bool
fn db_new() -> Db
fn db_table_index(db: &Db, name: &String) -> Int
fn db_has_table(db: &Db, name: &String) -> Bool
fn db_table_names(db: &Db) -> List<String>
fn db_column_index_in(columns: &List<String>, name: &String) -> Int
fn db_create_table(db: &mut Db, name: &String, columns: List<String>) -> Bool
fn db_drop_table(db: &mut Db, name: &String) -> Bool
fn db_columns(db: &Db, table: &String) -> List<String>
fn db_row_count(db: &Db, table: &String) -> Int
fn db_insert(db: &mut Db, table: &String, row: List<DbValue>) -> Bool
fn db_get_cell(db: &Db, table: &String, row_index: Int, column: &String) -> Option<DbValue>
fn db_delete_where(db: &mut Db, table: &String, column: &String, op: Int, value: DbValue) -> Int
fn db_update_where(db: &mut Db, table: &String, where_col: &String, op: Int, where_value: DbValue, set_col: &String, set_value: DbValue) -> Int
fn db_query(table: &String) -> DbQuery
fn db_select_cols(q: DbQuery, columns: List<String>) -> DbQuery
fn db_where(q: DbQuery, column: &String, op: Int, value: DbValue) -> DbQuery
fn db_order_by(q: DbQuery, column: &String, descending: Bool) -> DbQuery
fn db_limit(q: DbQuery, n: Int) -> DbQuery
fn db_offset(q: DbQuery, n: Int) -> DbQuery
fn db_error_result(message: String) -> DbResult
fn db_run(db: &Db, q: &DbQuery) -> DbResult
fn db_select_all(db: &Db, table: &String) -> DbResult
fn db_count_where(db: &Db, table: &String, column: &String, op: Int, value: DbValue) -> Int
fn db_result_to_string(result: &DbResult) -> String
fn db_join_pieces(parts: List<String>) -> String
fn db_escape(s: &String) -> String
fn db_unescape(s: &String) -> DbUnescaped
fn db_encode_float(x: Float) -> String
fn db_parse_int(s: &String) -> DbParsedInt
fn db_decode_float(s: &String) -> Option<DbValue>
fn db_encode_cell(v: &DbValue) -> String
fn db_decode_cell(s: &String) -> Option<DbValue>
fn db_serialize(db: &Db) -> String
fn db_dir_of(path: &String) -> String
fn db_save(db: &Db, path: &String) -> Bool
fn db_split_tabs(line: &String) -> List<String>
fn db_deserialize(content: &String) -> Option<Db>
fn db_load(path: &String) -> Option<Db>
fn db_aggregate(db: &Db, table: &String, column: &String, kind: Int) -> Option<Float>
fn db_distinct_values(db: &Db, table: &String, column: &String) -> List<DbValue>
fn db_add_column(db: &mut Db, table: &String, column: &String, fill: DbValue) -> Bool
fn db_clone(db: &Db) -> Db
fn db_rename_table(db: &mut Db, old_name: &String, new_name: &String) -> Bool
fn db_drop_column(db: &mut Db, table: &String, column: &String) -> Bool
fn db_rename_column(db: &mut Db, table: &String, old_name: &String, new_name: &String) -> Bool
fn db_serialized_bytes(db: &Db) -> Int
fn db_total_rows(db: &Db) -> Int
fn sqlite_header_error(message: &String) -> SqliteHeader
fn sqlite_u16be(data: &String, offset: Int) -> Int
fn sqlite_u32be(data: &String, offset: Int) -> Int
fn sqlite_is_sqlite(data: &String) -> Bool
fn sqlite_parse_header(data: &String) -> SqliteHeader
fn sqlite_read_header_file(path: &String) -> SqliteHeader
fn sqlite_encoding_name(encoding: Int) -> String
fn sqlite_utf8_push(out: &mut List<String>, cp: Int) -> Unit
fn sqlite_join_pieces(pieces: &List<String>) -> String
fn sqlite_utf16_to_utf8(data: &String, encoding: Int) -> String
fn sqlite_utf8_to_utf16(data: &String, encoding: Int) -> String
fn sqlite_text_decode(data: &String, encoding: Int) -> String
fn sqlite_text_encode(data: &String, encoding: Int) -> String
fn sqlite_page_error(page_number: Int, message: &String) -> SqlitePage
fn sqlite_parse_page(data: &String, page_number: Int) -> SqlitePage
fn sqlite_cell_pointers(data: &String, page_number: Int) -> List<Int>
fn sqlite_varint(data: &String, offset: Int) -> SqliteVarint
fn sqlite_signed_be(data: &String, offset: Int, width: Int) -> Int
fn sqlite_float64be(data: &String, offset: Int) -> Float
fn sqlite_record_error(message: &String) -> SqliteRecord
fn sqlite_parse_record(data: &String, offset: Int, length: Int) -> SqliteRecord
fn sqlite_parse_record_encoding(data: &String, offset: Int, length: Int, encoding: Int) -> SqliteRecord
fn sqlite_cell_error(message: &String) -> SqliteCell
fn sqlite_table_leaf_cell_at(data: &String, cell_offset: Int) -> SqliteCell
fn sqlite_table_leaf_cells(data: &String, page_number: Int) -> List<SqliteCell>
fn sqlite_interior_children(data: &String, page_number: Int) -> List<Int>
fn sqlite_collect_leaf_pages(data: &String, page_number: Int, depth: Int, pages: &mut List<Int>) -> Unit
fn sqlite_clone_cell(cell: &SqliteCell) -> SqliteCell
fn sqlite_table_rows(data: &String, root_page: Int) -> List<SqliteCell>
fn sqlite_index_cell_at(data: &String, cell_offset: Int) -> SqliteCell
fn sqlite_index_rows_rec(data: &String, page_number: Int, depth: Int, out: &mut List<SqliteCell>) -> Unit
fn sqlite_index_rows(data: &String, root_page: Int) -> List<SqliteCell>
fn sqlite_schema_entries(data: &String) -> List<SqliteCell>
fn sqlite_root_page(data: &String, name: &String) -> Int
fn sqlite_wal_replay_error(message: &String) -> SqliteWalReplay
fn sqlite_wal_replay_copy(r: &SqliteWalReplay) -> SqliteWalReplay
fn sqlite_wal_word(data: &String, at: Int, big_endian: Bool) -> Int
fn sqlite_wal_checksum(data: &String, start: Int, length: Int, big_endian: Bool, s1_in: Int, s2_in: Int) -> SqliteWalChecksum
fn sqlite_wal_zeros(n: Int) -> String
fn sqlite_wal_replay(db_image: &String, wal: &String) -> SqliteWalReplay
fn sqlite_read_wal_image(path: &String) -> SqliteWalReplay
fn sqlite_lazy_error(path: &String, message: &String) -> SqliteLazyDb
fn sqlite_lazy_u32be_bytes(v: Int) -> String
fn sqlite_lazy_read(db: &mut SqliteLazyDb, wal: Bool, offset: Int, length: Int) -> String
fn sqlite_lazy_rebuild_index(db: &mut SqliteLazyDb, upto: Int) -> Unit
fn sqlite_lazy_wal_offset(db: &SqliteLazyDb, pgno: Int) -> Int
fn sqlite_lazy_open_cache(path: &String, cache_capacity: Int) -> SqliteLazyDb
fn sqlite_lazy_open(path: &String) -> SqliteLazyDb
fn sqlite_lazy_cached_pages(db: &SqliteLazyDb) -> Int
fn sqlite_lazy_cached_bytes(db: &SqliteLazyDb) -> Int
fn sqlite_lazy_close(db: &mut SqliteLazyDb) -> Bool
fn sqlite_lazy_verify_wal(db: &mut SqliteLazyDb) -> Bool
fn sqlite_lazy_page(db: &mut SqliteLazyDb, pgno: Int) -> String
fn sqlite_lazy_page_info_error(message: &String) -> SqliteLazyPageInfo
fn sqlite_lazy_page_info(db: &mut SqliteLazyDb, pgno: Int, page: &String) -> SqliteLazyPageInfo
fn sqlite_lazy_payload_error(message: &String) -> SqliteLazyPayload
fn sqlite_lazy_payload(db: &mut SqliteLazyDb, page: &String, payload_at: Int, total: Int, index_cell: Bool) -> SqliteLazyPayload
fn sqlite_lazy_table_cell(db: &mut SqliteLazyDb, page: &String, cell_offset: Int) -> SqliteCell
fn sqlite_lazy_index_cell(db: &mut SqliteLazyDb, page: &String, cell_offset: Int) -> SqliteCell
fn sqlite_lazy_table_rows_rec(db: &mut SqliteLazyDb, pgno: Int, depth: Int, limit: Int, out: &mut List<SqliteCell>) -> Unit
fn sqlite_lazy_table_rows_limit(db: &mut SqliteLazyDb, root_page: Int, limit: Int) -> List<SqliteCell>
fn sqlite_lazy_table_rows(db: &mut SqliteLazyDb, root_page: Int) -> List<SqliteCell>
fn sqlite_lazy_table_row(db: &mut SqliteLazyDb, root_page: Int, rowid: Int) -> SqliteCell
fn sqlite_lazy_table_count_rec(db: &mut SqliteLazyDb, pgno: Int, depth: Int) -> Int
fn sqlite_lazy_table_count(db: &mut SqliteLazyDb, root_page: Int) -> Int
fn sqlite_lazy_index_rows_rec(db: &mut SqliteLazyDb, pgno: Int, depth: Int, limit: Int, out: &mut List<SqliteCell>) -> Unit
fn sqlite_lazy_index_rows_limit(db: &mut SqliteLazyDb, root_page: Int, limit: Int) -> List<SqliteCell>
fn sqlite_lazy_index_rows(db: &mut SqliteLazyDb, root_page: Int) -> List<SqliteCell>
fn sqlite_lazy_schema_entries(db: &mut SqliteLazyDb) -> List<SqliteCell>
fn sqlite_lazy_root_page(db: &mut SqliteLazyDb, name: &String) -> Int
fn sqlite_lazy_rows_by_name(db: &mut SqliteLazyDb, name: &String, limit: Int) -> List<SqliteCell>
fn sqlite_lazy_row_by_name(db: &mut SqliteLazyDb, name: &String, rowid: Int) -> SqliteCell
fn sqlite_lazy_count_by_name(db: &mut SqliteLazyDb, name: &String) -> Int
```
