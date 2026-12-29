# `std/kv.yev`

YEV data engine: append-only file key-value store (written in YEV).

Format: one "key=value" line per put; get returns the latest value.
Keys and values are escaped on write (\\, \=, \n, \r, \0), so keys
may contain '=' and values may contain '=' and newlines and still
round-trip. Unrecognised escape sequences in a file are kept
literally, so plain legacy lines keep working unless they contain
one of the recognised sequences (e.g. a legacy value with a literal
backslash-n is now read as a newline; rewrite such entries).
CRLF line endings are accepted on read. Blank lines and lines
without an unescaped '=' are ignored on read and preserved
verbatim by kv_delete.

This is the yev.storage KeyValueStore / preferences surface
(spec 20.11, mobile 7.2 ordinary settings storage -- NOT the
secure store: values are plaintext, never put secrets here).
The Cache type from spec 20.11 is KvCache at the bottom of
this file (in-memory, TTL + LRU).

Durability / multi-writer model (wave 11 runtime primitives):
every mutator (put, put_many, delete, compact, clear, pop,
increment, put_if_absent) takes an exclusive non-blocking
flock on "<path>.lock" for the whole read-modify-write and
returns its failure value (false / -1 / None) when another
process holds it -- writers never interleave, but a contended
writer fails fast instead of queueing. Readers take no lock:
rewrites are crash-atomic (write "<path>.tmp", fsync it,
rename over the store, fsync the directory), so a reader or
a crash sees the old file or the new file, never a torn one;
appends are fsynced before success is reported. The .lock
and .tmp sidecar files are part of the store; the rename
replaces the inode, so file permissions/ownership of a
pre-existing store file are not preserved across a rewrite.

## Status

**(3) not yet complete in the documents' full sense** — component `kv`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/kv.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/kv.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/kv.yev (see docs/std/kv.md).
// Build and run: yevc run examples/std/kv.yev
// Expected stdout:
// greeting=hello
// missing=
import "../../std/kv.yev";

fn main() -> Int {
    let path = "yev_docs_kv_example.db";
    kv_put(&path, &"greeting", &"hello");
    println("greeting=" + kv_get(&path, &"greeting"));
    println("missing=" + kv_get(&path, &"nope"));
    return 0;
}
```

Output:

```output
greeting=hello
missing=
```

## Types

- `struct KvEntry`
- `struct KvPair`
- `struct KvCacheEntry`
- `struct KvCache`
- `struct KvStats`
- `struct KvExpectation`
- `struct KvJsonParser`
- `struct KvCacheStats`
- `struct KvScanPage`
- `struct KvDiff`
- `struct KvSetResult`

## Functions

128 top-level functions. Methods on the types above are documented by their declarations in `std/kv.yev` and by `yevc doc std/kv.yev`.

```text
fn kv_join_pieces(parts: List<String>) -> String
fn kv_escape(s: &String) -> String
fn kv_unescape(s: &String) -> String
fn kv_parse_line(line: &String) -> KvEntry
fn kv_lines(content: &String) -> List<String>
fn kv_hash_key(key: &String) -> Int
fn kv_index_new(hint: Int) -> List<Int>
fn kv_index_lookup(slots: &List<Int>, keys: &List<String>, key: &String) -> Int
fn kv_index_insert(slots: &mut List<Int>, keys: &List<String>, index: Int) -> Unit
fn kv_ttl_prefix() -> String
fn kv_ttl_key(key: &String) -> String
fn kv_is_ttl_key(key: &String) -> Bool
fn kv_dir_of(path: &String) -> String
fn kv_lock_path(path: &String) -> String
fn kv_lock(path: &String) -> Int
fn kv_unlock(handle: Int) -> Bool
fn kv_atomic_replace(path: &String, content: &String) -> Bool
fn kv_sync_append(path: &String, existed: Bool) -> Bool
fn kv_put_unlocked(path: &String, key: &String, value: &String) -> Bool
fn kv_put(path: &String, key: &String, value: &String) -> Bool
fn kv_get_opt(path: &String, key: &String) -> Option<String>
fn kv_get(path: &String, key: &String) -> String
fn kv_has(path: &String, key: &String) -> Bool
fn kv_delete(path: &String, key: &String) -> Bool
fn kv_delete_unlocked(path: &String, key: &String) -> Bool
fn kv_keys(path: &String) -> List<String>
fn kv_count(path: &String) -> Int
fn kv_keys_with_prefix(path: &String, prefix: &String) -> List<String>
fn kv_parse_int_strict(s: &String) -> Int
fn kv_int_strict_ok(s: &String) -> Bool
fn kv_parse_int_checked(s: &String) -> Option<Int>
fn kv_increment(path: &String, key: &String, delta: Int) -> Bool
fn kv_increment_value(path: &String, key: &String, delta: Int) -> Option<Int>
fn kv_compact(path: &String) -> Int
fn kv_compact_unlocked(path: &String) -> Int
fn kv_file_bytes(path: &String) -> Int
fn kv_entries(path: &String) -> List<KvPair>
fn kv_values(path: &String) -> List<String>
fn kv_sorted_keys(path: &String) -> List<String>
fn kv_get_or_default(path: &String, key: &String, fallback: &String) -> String
fn kv_put_if_absent(path: &String, key: &String, value: &String) -> Bool
fn kv_pop(path: &String, key: &String) -> Option<String>
fn kv_put_many(path: &String, entries: &List<KvPair>) -> Bool
fn kv_clear(path: &String) -> Bool
fn kv_put_int(path: &String, key: &String, value: Int) -> Bool
fn kv_get_int(path: &String, key: &String) -> Option<Int>
fn kv_put_bool(path: &String, key: &String, value: Bool) -> Bool
fn kv_get_bool(path: &String, key: &String) -> Option<Bool>
fn kv_put_float(path: &String, key: &String, value: Float) -> Bool
fn kv_get_float(path: &String, key: &String) -> Option<Float>
fn kv_cache_new(capacity: Int) -> KvCache
fn kv_cache_find(cache: &KvCache, key: &String) -> Int
fn kv_cache_remove_at(cache: &mut KvCache, at: Int) -> Unit
fn kv_cache_expiry(ttl_ms: Int, now_ms: Int) -> Int
fn kv_cache_set(cache: &mut KvCache, key: &String, value: &String, ttl_ms: Int, now_ms: Int) -> Unit
fn kv_cache_get(cache: &mut KvCache, key: &String, now_ms: Int) -> Option<String>
fn kv_cache_delete(cache: &mut KvCache, key: &String) -> Bool
fn kv_cache_clear(cache: &mut KvCache) -> Unit
fn kv_cache_len(cache: &KvCache, now_ms: Int) -> Int
fn kv_stats(path: &String) -> KvStats
fn kv_string_compare(a: &String, b: &String) -> Int
fn kv_sort_strings(items: &List<String>) -> List<String>
fn kv_entries_range(path: &String, from: &String, to: &String) -> List<KvPair>
fn kv_keys_range(path: &String, from: &String, to: &String) -> List<String>
fn kv_entries_with_prefix(path: &String, prefix: &String) -> List<KvPair>
fn kv_put_checked(path: &String, key: &String, value: &String, max_key_bytes: Int, max_value_bytes: Int) -> Bool
fn kv_expiry_of(path: &String, key: &String) -> Option<Int>
fn kv_is_expired(path: &String, key: &String, now_ms: Int) -> Bool
fn kv_get_at(path: &String, key: &String, now_ms: Int) -> Option<String>
fn kv_has_at(path: &String, key: &String, now_ms: Int) -> Bool
fn kv_entries_at(path: &String, now_ms: Int) -> List<KvPair>
fn kv_keys_at(path: &String, now_ms: Int) -> List<String>
fn kv_rewrite_unlocked(path: &String, entries: &List<KvPair>) -> Bool
fn kv_entries_raw(path: &String) -> List<KvPair>
fn kv_set_entry(entries: &mut List<KvPair>, key: &String, value: &String) -> Unit
fn kv_put_ttl(path: &String, key: &String, value: &String, ttl_ms: Int, now_ms: Int) -> Bool
fn kv_set_expiry(path: &String, key: &String, ttl_ms: Int, now_ms: Int) -> Bool
fn kv_purge_expired(path: &String, now_ms: Int) -> Int
fn kv_apply_batch(path: &String, puts: &List<KvPair>, deletes: &List<String>) -> Bool
fn kv_apply_batch_if(path: &String, expected: &List<KvExpectation>, puts: &List<KvPair>, deletes: &List<String>) -> Bool
fn kv_join_ref(pieces: &List<String>) -> String
fn kv_copy_pairs(pairs: &List<KvPair>) -> List<KvPair>
fn kv_utf8_valid(s: &String) -> Bool
fn kv_utf8_width(b: Int) -> Int
fn kv_json_escape(s: &String) -> String
fn kv_export_json(path: &String) -> Option<String>
fn kv_json_skip_ws(p: &mut KvJsonParser) -> Unit
fn kv_json_hex4(p: &mut KvJsonParser) -> Int
fn kv_utf8_encode(cp: Int) -> String
fn kv_json_string(p: &mut KvJsonParser) -> String
fn kv_parse_json_object(text: &String) -> Option<List<KvPair>>
fn kv_import_json(path: &String, text: &String, replace: Bool) -> Bool
fn kv_backup(path: &String, dest: &String) -> Bool
fn kv_restore(backup: &String, path: &String) -> Bool
fn kv_cache_stats(cache: &KvCache, now_ms: Int) -> KvCacheStats
fn kv_cache_purge_expired(cache: &mut KvCache, now_ms: Int) -> Int
fn kv_cache_keys(cache: &KvCache, now_ms: Int) -> List<String>
fn kv_cache_get_or_set(cache: &mut KvCache, key: &String, ttl_ms: Int, now_ms: Int, load: fn() -> String) -> String
fn kv_entries_sorted(path: &String) -> List<KvPair>
fn kv_scan(path: &String, token: &String, limit: Int) -> KvScanPage
fn kv_diff(before_path: &String, after_path: &String) -> KvDiff
fn kv_add64(a: Int, b: Int) -> Int
fn kv_mul64_low(a: Int, b: Int) -> Int
fn kv_change_token(path: &String) -> Int
fn kv_changed_since(path: &String, token: Int) -> Bool
fn kv_compare_and_swap(path: &String, key: &String, expected: Option<String>, new_value: Option<String>) -> Bool
fn kv_get_or_put(path: &String, key: &String, value: &String) -> String
fn kv_compare_and_swap_at(path: &String, key: &String, expected: Option<String>, new_value: Option<String>, now_ms: Int) -> Bool
fn kv_apply_batch_if_at(path: &String, expected: &List<KvExpectation>, puts: &List<KvPair>, deletes: &List<String>, now_ms: Int) -> Bool
fn kv18_entry_value(entries: &List<KvPair>, key: &String) -> Option<String>
fn kv18_live(entries: &List<KvPair>, key: &String, now_ms: Int) -> Bool
fn kv18_without(entries: &List<KvPair>, key: &String) -> List<KvPair>
fn kv_rename_at(path: &String, from_key: &String, to_key: &String, replace: Bool, now_ms: Int) -> Bool
fn kv_copy_at(path: &String, from_key: &String, to_key: &String, replace: Bool, now_ms: Int) -> Bool
fn kv_expire_at_if(path: &String, key: &String, expires_at_ms: Int, mode: &String, now_ms: Int) -> Bool
fn kv_get_and_expire_at(path: &String, key: &String, ttl_ms: Int, now_ms: Int) -> Option<String>
fn kv19_next_with(entries: &List<KvPair>, key: &String, value: &String, now_ms: Int) -> List<KvPair>
fn kv_append_at(path: &String, key: &String, suffix: &String, now_ms: Int) -> Int
fn kv_strlen_at(path: &String, key: &String, now_ms: Int) -> Int
fn kv_get_range_at(path: &String, key: &String, start: Int, end: Int, now_ms: Int) -> String
fn kv_set_range_at(path: &String, key: &String, offset: Int, value: &String, now_ms: Int) -> Int
fn kv_incr_by_float_at(path: &String, key: &String, delta: Float, now_ms: Int) -> Option<Float>
fn kv_get_del_at(path: &String, key: &String, now_ms: Int) -> Option<String>
fn kv_set_refused() -> KvSetResult
fn kv_copy_opt(value: &Option<String>) -> Option<String>
fn kv_set_options_at(path: &String, key: &String, value: &String, condition: &String, ttl_ms: Int, keep_ttl: Bool, get_old: Bool, now_ms: Int) -> KvSetResult
fn kv_mset_nx_at(path: &String, pairs: &List<KvPair>, now_ms: Int) -> Bool
fn kv_mget_at(path: &String, keys: &List<String>, now_ms: Int) -> List<Option<String>>
```
