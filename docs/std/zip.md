# `std/zip.yev`

YEV ZIP engine (written in YEV): real ZIP archives
(APPNOTE) with stored (uncompressed) entries and CRC-32
verification on both write and read.

Writing emits local file headers, a central directory and the
end-of-central-directory record; other tools (unzip, Python
zipfile) read the result. Reading walks the central
directory, cross-checks each local header, extracts stored
entries and verifies size + CRC-32 -- a corrupted archive is
reported, never handed back as if it were good.

DEFLATE (method 8) is supported via zip_build_deflated /
zip_build_ex and zip_parse_full (inflate with size cap +
CRC verify); the original zip_build/zip_parse pair remains
stored-only and rejects deflated entries explicitly.
closure72-b: zip_parse_any additionally reads ZIP64
(EOCD64 record/locator, 0x0001 extras) and
data-descriptor (streamed) archives, verifying the
descriptor against the central directory, and
zip_build_zip64 writes the forced-ZIP64 form; the
original zip_parse/zip_parse_full still refuse those
by name. Encryption and multi-disk archives are
rejected explicitly everywhere. Entry names are validated
against path traversal ("..", absolute paths, backslashes)
on both write and read, so extracting by name is safe.

## Status

**(3) not yet complete in the documents' full sense** — component `zip`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/zip.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/zip.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/zip.yev (see docs/std/zip.md).
// Build and run: yevc run examples/std/zip.yev
// Expected stdout:
// archive_bytes=125
// name_ok=true
// traversal_ok=false
// zip64_ok=true
// zip64_text=hello yev
import "../../std/zip.yev";

fn main() -> Int {
    let entries = [ZipEntry { name: "hello.txt", data: "hello yev" }];
    let archive = zip_build_epoch(&entries);
    println("archive_bytes=" + to_string(archive.len()));
    println("name_ok=" + to_string(zip_validate_entry_name(&"docs/hello.txt")));
    println("traversal_ok=" + to_string(zip_validate_entry_name(&"../evil.txt")));
    let ex = [ZipEntryEx {
        name: "hello.txt", data: "hello yev",
        method: ZIP_METHOD_DEFLATE
    }];
    let packed64 = zip_build_zip64(&ex,
        zip_dos_time(0, 0, 0), zip_dos_date(1980, 1, 1),
        &"");
    let parsed = zip_parse_any(&packed64);
    println("zip64_ok=" + to_string(parsed.ok
        && zip_is_zip64_or_streamed(&packed64)));
    match zip_extract(&parsed, &"hello.txt") {
        Some(text) => println("zip64_text=" + text),
        None => println("zip64_text=missing"),
    };
    return 0;
}
```

Output:

```output
archive_bytes=125
name_ok=true
traversal_ok=false
zip64_ok=true
zip64_text=hello yev
```

## Types

- `struct ZipEntry`
- `struct ZipEntryInfo`
- `struct ZipArchive`
- `struct ZipEntryEx`
- `struct Zip64Values`

## Constants

`ZIP_METHOD_STORED`, `ZIP_METHOD_DEFLATE`, `ZIP_MAX_ENTRIES`

## Functions

29 top-level functions. Methods on the types above are documented by their declarations in `std/zip.yev` and by `yevc doc std/zip.yev`.

```text
fn zip_archive_error(message: &String) -> ZipArchive
fn zip_join_pieces(parts: &List<String>) -> String
fn zip_u16le(value: Int) -> String
fn zip_u32le(value: Int) -> String
fn zip_read_u16(data: &String, offset: Int) -> Int
fn zip_read_u32(data: &String, offset: Int) -> Int
fn zip_validate_entry_name(name: &String) -> Bool
fn zip_is_directory_name(name: &String) -> Bool
fn zip_dos_time(hour: Int, minute: Int, second: Int) -> Int
fn zip_dos_date(year: Int, month: Int, day: Int) -> Int
fn zip_name_is_ascii(name: &String) -> Bool
fn zip_build(entries: &List<ZipEntry>, mod_time: Int, mod_date: Int) -> String
fn zip_build_epoch(entries: &List<ZipEntry>) -> String
fn zip_parse(data: &String) -> ZipArchive
fn zip_entry_names(archive: &ZipArchive) -> List<String>
fn zip_extract(archive: &ZipArchive, name: &String) -> Option<String>
fn zip_build_ex(entries: &List<ZipEntryEx>, mod_time: Int, mod_date: Int, comment: &String) -> String
fn zip_build_deflated(entries: &List<ZipEntry>, mod_time: Int, mod_date: Int) -> String
fn zip_build_deflated_epoch(entries: &List<ZipEntry>) -> String
fn zip_build_with_comment(entries: &List<ZipEntry>, mod_time: Int, mod_date: Int, comment: &String) -> String
fn zip_parse_full(data: &String) -> ZipArchive
fn zip_total_size(archive: &ZipArchive) -> Int
fn zip_total_compressed_size(archive: &ZipArchive) -> Int
fn zip_u64le(value: Int) -> String
fn zip_read_u64(data: &String, offset: Int) -> Int
fn zip_parse_zip64_extra(extra: &String, want_size: Bool, want_compressed: Bool, want_offset: Bool, want_disk: Bool) -> Zip64Values
fn zip_is_zip64_or_streamed(data: &String) -> Bool
fn zip_parse_any(data: &String) -> ZipArchive
fn zip_build_zip64(entries: &List<ZipEntryEx>, mod_time: Int, mod_date: Int, comment: &String) -> String
```
