# `std/resource.yev`

YEV resource engine (written in YEV): a real resource bundle
format (.yres) for text and binary assets, with a SHA-256
fingerprint per entry and a whole-bundle checksum, verified on
load. A tampered, truncated or reordered bundle is rejected,
never silently handed to the caller.

Format (one entry per line, all payloads base64 so arbitrary
binary bytes -- including NUL and non-UTF-8 -- round-trip):

YEVRES1
<count>
<name-b64> <text|binary> <byte-length> <sha256-hex> <data-b64>
...
END <count> <sha256-hex of every byte before this line>

Entry names are base64 too, so names may contain spaces, '=' or
newlines. Duplicate names are rejected both when adding and when
parsing. Limits are explicit: at most RESOURCE_MAX_ENTRIES
entries and RESOURCE_MAX_ENTRY_BYTES bytes per entry; exceeding
either is a plain `false` / parse error, not a truncation.

## Status

**(2) complete except deferred device/platform proof** — component `resource`; audit basis: closure16-d (2) list #26. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/resource.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/resource.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/resource.yev (see docs/std/resource.md).
// Build and run: yevc run examples/std/resource.yev
// Expected stdout:
// count=1
// greeting=hello
import "../../std/resource.yev";

fn main() -> Int {
    var bundle = resource_new();
    resource_add_text(&mut bundle, &"greeting", &"hello");
    println("count=" + to_string(resource_count(&bundle)));
    match resource_get(&bundle, &"greeting") {
        Some(text) => println("greeting=" + text),
        None => println("missing"),
    };
    return 0;
}
```

Output:

```output
count=1
greeting=hello
```

## Types

- `struct ResourceEntry`
- `struct ResourceBundle`
- `struct ResourceResult`
- `struct ResourceExtractResult`
- `struct ResourceCache`
- `struct ResourceLoader`
- `struct ResourceBudgetVerdict`
- `struct ResourceIndexEntry`
- `struct ResourceIndex`
- `struct ResourceStream`

## Constants

`RESOURCE_MAX_ENTRIES`, `RESOURCE_MAX_ENTRY_BYTES`, `RESOURCE_MAX_TOTAL_BYTES`, `RESOURCE_PRESSURE_NONE`, `RESOURCE_PRESSURE_MODERATE`, `RESOURCE_PRESSURE_CRITICAL`, `RESOURCE_LOAD_IDLE`, `RESOURCE_LOAD_LOADING`, `RESOURCE_LOAD_READY`, `RESOURCE_LOAD_FAILED`, `RESOURCE_LOAD_CANCELLED`, `RESOURCE_BUDGET_OK`, `RESOURCE_BUDGET_WARN`, `RESOURCE_BUDGET_EXCEED`, `RESOURCE_REMEDY_NONE`, `RESOURCE_REMEDY_DOWNSCALE`, `RESOURCE_REMEDY_TRIM_CACHE`, `RESOURCE_REMEDY_SCHEDULE`, `RESOURCE_REMEDY_LAZY`

## Functions

95 top-level functions. Methods on the types above are documented by their declarations in `std/resource.yev` and by `yevc doc std/resource.yev`.

```text
fn resource_copy(s: &String) -> String
fn resource_new() -> ResourceBundle
fn resource_empty_result(error: &String) -> ResourceResult
fn resource_count(bundle: &ResourceBundle) -> Int
fn resource_total_bytes(bundle: &ResourceBundle) -> Int
fn resource_index_of(bundle: &ResourceBundle, name: &String) -> Int
fn resource_has(bundle: &ResourceBundle, name: &String) -> Bool
fn resource_names(bundle: &ResourceBundle) -> List<String>
fn resource_get(bundle: &ResourceBundle, name: &String) -> Option<String>
fn resource_kind(bundle: &ResourceBundle, name: &String) -> String
fn resource_fingerprint(bundle: &ResourceBundle, name: &String) -> String
fn resource_kind_valid(kind: &String) -> Bool
fn resource_add(bundle: &mut ResourceBundle, name: &String, kind: &String, data: &String) -> Bool
fn resource_add_text(bundle: &mut ResourceBundle, name: &String, text: &String) -> Bool
fn resource_add_binary(bundle: &mut ResourceBundle, name: &String, data: &String) -> Bool
fn resource_add_bytes(bundle: &mut ResourceBundle, name: &String, bytes: &List<Int>) -> Bool
fn resource_add_file(bundle: &mut ResourceBundle, name: &String, path: &String, kind: &String) -> Bool
fn resource_remove(bundle: &mut ResourceBundle, name: &String) -> Bool
fn resource_verify(bundle: &ResourceBundle) -> Bool
fn resource_join_pieces(parts: List<String>) -> String
fn resource_serialize(bundle: &ResourceBundle) -> String
fn resource_lines(content: &String) -> List<String>
fn resource_split_spaces(line: &String) -> List<String>
fn resource_parse_count(s: &String) -> Int
fn resource_parse(content: &String) -> ResourceResult
fn resource_save(bundle: &ResourceBundle, path: &String) -> Bool
fn resource_load(path: &String) -> ResourceResult
fn resource_extract(bundle: &ResourceBundle, name: &String, path: &String) -> Bool
fn resource_diff_added(older: &ResourceBundle, newer: &ResourceBundle) -> List<String>
fn resource_diff_removed(older: &ResourceBundle, newer: &ResourceBundle) -> List<String>
fn resource_diff_changed(older: &ResourceBundle, newer: &ResourceBundle) -> List<String>
fn resource_merge(base: &mut ResourceBundle, overlay: &ResourceBundle) -> Int
fn resource_bytes_of_kind(bundle: &ResourceBundle, kind: &String) -> Int
fn resource_name_has_nul(name: &String) -> Bool
fn resource_lf_normalised(s: &String) -> String
fn resource_validate(bundle: &ResourceBundle) -> String
fn resource_serialize_checked( bundle: &ResourceBundle) -> Option<String>
fn resource_upsert(bundle: &mut ResourceBundle, name: &String, kind: &String, data: &String) -> Int
fn resource_rename(bundle: &mut ResourceBundle, old_name: &String, new_name: &String) -> Bool
fn resource_clone(bundle: &ResourceBundle) -> ResourceBundle
fn resource_size_of(bundle: &ResourceBundle, name: &String) -> Int
fn resource_name_less(a: &String, b: &String) -> Bool
fn resource_sorted_names(bundle: &ResourceBundle) -> List<String>
fn resource_names_with_prefix(bundle: &ResourceBundle, prefix: &String) -> List<String>
fn resource_glob_match(pattern: &String, text: &String) -> Bool
fn resource_names_matching(bundle: &ResourceBundle, pattern: &String) -> List<String>
fn resource_largest(bundle: &ResourceBundle) -> String
fn resource_manifest(bundle: &ResourceBundle) -> String
fn resource_fingerprint_bundle( bundle: &ResourceBundle) -> String
fn resource_locale_normalised(locale: &String) -> String
fn resource_byte_string(b: Int) -> String
fn resource_variant_name(bundle: &ResourceBundle, name: &String, locale: &String) -> String
fn resource_get_variant(bundle: &ResourceBundle, name: &String, locale: &String) -> Option<String>
fn resource_name_safe_path(name: &String) -> Bool
fn resource_extract_all(bundle: &ResourceBundle, dir: &String) -> ResourceExtractResult
fn resource_bytes_at(data: &String, at: Int, text: &String) -> Bool
fn resource_byte_slice(data: &String, start: Int, end: Int) -> String
fn resource_starts_bytes(data: &String, magic: &List<Int>) -> Bool
fn resource_contains_svg(data: &String) -> Bool
fn resource_detect_kind(data: &String) -> String
fn resource_kind_agrees(declared: &String, data: &String) -> Bool
fn resource_variant_candidate(base: &String, locale_tag: &String, dark: Bool, density_milli: Int) -> String
fn resource_int_text(n: Int) -> String
fn resource_select_variant(bundle: &ResourceBundle, base: &String, density_milli: Int, dark: Bool, locale: &String) -> String
fn resource_cache_new(budget_bytes: Int) -> ResourceCache
fn resource_cache_index(cache: &ResourceCache, name: &String) -> Int
fn resource_cache_get(cache: &mut ResourceCache, name: &String) -> Bool
fn resource_cache_put(cache: &mut ResourceCache, name: &String, size: Int, pinned: Bool) -> Bool
fn resource_cache_trim(cache: &mut ResourceCache, pressure: Int) -> Int
fn resource_loader_new() -> ResourceLoader
fn resource_loader_begin(loader: &mut ResourceLoader) -> Bool
fn resource_loader_complete(loader: &mut ResourceLoader, bytes: Int) -> Bool
fn resource_loader_fail(loader: &mut ResourceLoader, error: &String, retryable: Bool) -> Bool
fn resource_loader_cancel(loader: &mut ResourceLoader) -> Bool
fn resource_loader_backoff_ms(loader: &ResourceLoader) -> Int
fn resource_budget_evaluate(total_bytes: Int, budget_bytes: Int, largest_bytes: Int, entry_count: Int) -> ResourceBudgetVerdict
fn resource_preload_plan(names: &List<String>, sizes: &List<Int>, priorities: &List<Int>, cached: &ResourceCache, budget_bytes: Int) -> List<String>
fn resource_bundle_to_zip(bundle: &ResourceBundle) -> String
fn resource_bundle_from_zip(data: &String) -> ResourceResult
fn resource_index_parse(content: &String) -> ResourceIndex
fn resource_index_get(content: &String, index: &ResourceIndex, name: &String) -> Option<String>
fn resource_mkdir_p(path: &String) -> Bool
fn resource_extract_all_mkdir(bundle: &ResourceBundle, dir: &String) -> ResourceExtractResult
fn resource_sign_bundle(bundle: &ResourceBundle, seed: &List<Int>) -> Option<List<Int>>
fn resource_verify_bundle_signature(bundle: &ResourceBundle, public_key: &List<Int>, signature: &List<Int>) -> Bool
fn resource_stream_bad(path: &String, error: &String) -> ResourceStream
fn resource_stream_open(path: &String) -> ResourceStream
fn resource_stream_open_chunked(path: &String, chunk_bytes: Int) -> ResourceStream
fn resource_stream_index_of(stream: &ResourceStream, name: &String) -> Int
fn resource_stream_names(stream: &ResourceStream) -> List<String>
fn resource_stream_get(stream: &ResourceStream, name: &String) -> Option<String>
fn resource_stream_verify_entry(stream: &ResourceStream, name: &String, chunk_bytes: Int) -> Bool
fn resource_stream_get_range(stream: &ResourceStream, name: &String, offset: Int, length: Int) -> Option<String>
fn resource_stream_get_range_verified(stream: &ResourceStream, name: &String, offset: Int, length: Int, chunk_bytes: Int) -> Option<String>
fn resource_stream_extract_entry(stream: &ResourceStream, name: &String, dest: &String, chunk_bytes: Int) -> Bool
```
