# `std/io.yev`

YEV standard library: yev.io (spec chapter 20.6, files and
directories, written in YEV).

The catalog surface, with the signatures this language can
actually give it (spec ch.20: signatures are preliminary and
are pinned here; `throws` is pinned as `Result<_, IoError>`
with a typed error, never a Bool or a fixed message string,
and borrowed `&Path`/`&String`/`&Bytes` parameters as
everywhere in YEV):

readText(path)                  -> Result<String, IoError>
readBytes(path)                 -> Result<Bytes, IoError>
writeText(path, text)           -> Result<(), IoError>
writeBytes(path, data)          -> Result<(), IoError>
exists(path)                    -> Bool
copy(source, target)            -> Result<(), IoError>
move(source, target)            -> Result<(), IoError>
delete(path)                    -> Result<(), IoError>
list(directory)                 -> Result<List<FileInfo>, IoError>
createDirectory(path, recursive)-> Result<(), IoError>
watch(path)                     -> Result<Stream<FileEvent>, IoError>

Process execution (closure69-b, end of this unit):
process_run(program, args)      -> Result<ProcessResult, IoError>
process_run_with(program, args, options)
No shell is ever involved; see the process section
for capture/inherit, stdin, env, cwd, timeout, output
caps and PATH resolution rules.

Types: Path, Bytes, FileInfo, FileEvent, IoError (below).
Bytes is a validated wrapper over the core/data convention
`List<Int>` with every element in 0..255.

Semantics pinned against Python os/shutil/pathlib and Rust
std::fs (docs/closure-io.md has the requirement table and
the deliberate differences):
* readText/writeText are UTF-8 only ("known encoding"):
invalid UTF-8 is IoError::InvalidData, never a lossy
replacement; a BOM is preserved as U+FEFF, as in Python
and Rust. writeText validates before touching the file.
* An empty path or a path containing a NUL byte is
IoError::InvalidInput in every operation (exists returns
false); a NUL is never silently truncated to a different
path. Non-UTF-8 file names cannot be represented in a
YEV String path and are out of scope for this surface.
* exists follows symlinks (a broken symlink does not
exist, like Python os.path.exists); symlink_exists is
the lstat form. list/stat metadata: list entries and
symlink_metadata describe the link itself, stat follows.
* copy copies one regular file's bytes and permission
bits (shutil.copy), following a source symlink; the
target is an explicit file path (a directory target is
IsADirectory, unlike shutil.copy which copies into it),
and copying a file onto itself is InvalidInput with the
file left intact. copy_directory is the recursive form
and requires a fresh target.
* move is rename(2) (atomic replace within a filesystem);
across filesystems it falls back to copy + delete
(recursively for a directory), like shutil.move.
* delete removes a file, a symlink, or one empty
directory; a non-empty directory is DirectoryNotEmpty.
delete_recursive is the explicit tree form and refuses
"", "." , ".." and "/".
* createDirectory(path, false) is mkdir: AlreadyExists if
anything is there, NotFound if the parent is missing.
createDirectory(path, true) creates every missing level
and succeeds if the directory already exists
(makedirs exist_ok / create_dir_all).
* list returns entries sorted by name (byte order), each
with FileInfo metadata; an entry that vanishes between
listing and stat is skipped, any other metadata failure
is an Err.
* watch is inotify where the platform allows it (Linux
here, all three runtimes): events are delivered on a
Stream<FileEvent> from a producer task. Delivery is
at-least-once per kernel record with no coalescing
beyond the kernel's own (one write commonly yields
Modified twice: modify + close-write); a full kernel
queue yields FileEvent::Rescan, meaning "re-list the
directory, events may have been lost". Watching a
directory reports its immediate entries only (not
recursive). watch_start additionally returns a stop
handle; closing the stream also stops the producer,
which then closes the kernel watch. If the platform
refuses the watch, watch returns the typed Err instead
of a stream that never fires.

Effect / errors / cost / permissions (spec ch.20 general
rule, for every function in this unit): the catalog
operations perform filesystem I/O under the process's own
permissions -- there is no ambient permission broker on
this platform, so PermissionDenied / ReadOnlyFilesystem
are reported as typed errors when the OS refuses (on
mobile, the Files & Share engine's granted-scope rules in
std/files_share.yev decide which paths an app may hand
here). Errors are IoError values carrying the path; the
underlying OS errno is preserved (io_error_errno). Cost:
read/write/copy are linear in the byte count and hold the
whole file in memory (no streaming form in the catalog);
list is linear in the entry count plus an O(n^2) insertion
sort by name; createDirectory recursive and
delete_recursive/copy_directory are linear in the number
of path components / tree entries; watch costs one blocked
producer task and O(1) per event. Pure Path/Bytes helpers
have no effect and need no permissions.

## Status

**(2) complete except deferred device/platform proof** — component `io`; audit basis: closure16-d (2) list #12. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/io.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/io.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/io.yev (see docs/std/io.md).
// Build and run: yevc run examples/std/io.yev
// Expected stdout:
// path=docs/guide.md
// absolute=true
// valid=true
import "../../std/io.yev";

fn main() -> Int {
    let path = path_join(&path_new(&"docs"), &path_new(&"guide.md"));
    println("path=" + path_text(&path));
    println("absolute=" + to_string(path_is_absolute(&path_new(&"/absolute/x"))));
    println("valid=" + to_string(path_is_valid(&path)));
    return 0;
}
```

Output:

```output
path=docs/guide.md
absolute=true
valid=true
```

## Types

- `enum IoError`
- `struct Path`
- `struct Bytes`
- `struct FileInfo`
- `enum FileEvent`
- `struct FileWatch`
- `struct ProcessOptions`
- `struct ProcessResult`

## Constants

`FILE_KIND_FILE`, `FILE_KIND_DIRECTORY`, `FILE_KIND_SYMLINK`, `FILE_KIND_OTHER`

## Functions

71 top-level functions. Methods on the types above are documented by their declarations in `std/io.yev` and by `yevc doc std/io.yev`.

```text
fn io_error_kind(error: &IoError) -> String
fn io_error_message(error: &IoError) -> String
fn io_error_errno(error: &IoError) -> Int
fn io_error_to_string(error: &IoError) -> String
fn io_err_from_errno(errno: Int, path: &String) -> IoError
fn path_new(text: &String) -> Path
fn path_text(path: &Path) -> String
fn path_is_valid(path: &Path) -> Bool
fn path_is_absolute(path: &Path) -> Bool
fn path_join(base: &Path, other: &Path) -> Path
fn path_parent(path: &Path) -> Option<Path>
fn path_file_name(path: &Path) -> Option<String>
fn path_extension(path: &Path) -> Option<String>
fn bytes_empty() -> Bytes
fn bytes_from_list(data: &List<Int>) -> Result<Bytes, IoError>
fn bytes_from_string(text: &String) -> Bytes
fn bytes_len(data: &Bytes) -> Int
fn bytes_is_empty(data: &Bytes) -> Bool
fn bytes_get(data: &Bytes, index: Int) -> Option<Int>
fn bytes_to_list(data: &Bytes) -> List<Int>
fn bytes_equal(a: &Bytes, b: &Bytes) -> Bool
fn bytes_concat(a: &Bytes, b: &Bytes) -> Bytes
fn bytes_slice(data: &Bytes, start: Int, end: Int) -> Result<Bytes, IoError>
fn io_utf8_valid(text: &String) -> Bool
fn io_bytes_to_raw(data: &Bytes) -> Result<String, IoError>
fn bytes_to_string(data: &Bytes) -> Result<String, IoError>
fn io_file_info(path: &Path, follow: Bool) -> Result<FileInfo, IoError>
fn stat(path: &Path) -> Result<FileInfo, IoError>
fn symlink_metadata(path: &Path) -> Result<FileInfo, IoError>
fn readRange(path: &Path, offset: Int, length: Int) -> Result<Bytes, IoError>
fn readBytes(path: &Path) -> Result<Bytes, IoError>
fn readText(path: &Path) -> Result<String, IoError>
fn writeBytes(path: &Path, data: &Bytes) -> Result<(), IoError>
fn writeText(path: &Path, text: &String) -> Result<(), IoError>
fn appendBytes(path: &Path, data: &Bytes) -> Result<(), IoError>
fn appendText(path: &Path, text: &String) -> Result<(), IoError>
fn exists(path: &Path) -> Bool
fn symlink_exists(path: &Path) -> Bool
fn is_file(path: &Path) -> Bool
fn is_directory(path: &Path) -> Bool
fn is_symbolic_link(path: &Path) -> Bool
fn copy(source: &Path, target: &Path) -> Result<(), IoError>
fn copy_directory(source: &Path, target: &Path) -> Result<(), IoError>
fn io_copy_directory_depth(source: &Path, target: &Path, depth: Int) -> Result<(), IoError>
fn move(source: &Path, target: &Path) -> Result<(), IoError>
fn delete(path: &Path) -> Result<(), IoError>
fn io_delete_recursive_refused(path: &Path) -> Bool
fn delete_recursive(path: &Path) -> Result<(), IoError>
fn io_str_cmp(a: &String, b: &String) -> Int
fn io_clone_info(info: &FileInfo) -> FileInfo
fn list(directory: &Path) -> Result<List<FileInfo>, IoError>
fn createDirectory(path: &Path, recursive: Bool) -> Result<(), IoError>
fn file_event_kind(event: &FileEvent) -> String
fn file_event_path(event: &FileEvent) -> Option<Path>
fn io_watch_event(mask: Int, path: Path) -> Option<FileEvent>
fn io_watch_parse(raw: &String, pos: Int) -> (Int, String, Int)
fn io_clone_event(event: &FileEvent) -> FileEvent
fn io_watch_send(out: Channel<FileEvent>, cancel: AtomicBool, event: FileEvent) -> Bool
fn watch_start(path: &Path) -> Result<FileWatch, IoError>
fn watch_stop(watch: FileWatch) -> Unit
fn watch(path: &Path) -> Result<Stream<FileEvent>, IoError>
fn set_permissions(path: &Path, mode: Int) -> Result<(), IoError>
fn process_options_new() -> ProcessOptions
fn process_success(result: &ProcessResult) -> Bool
fn io_process_has_nul(text: &String) -> Bool
fn io_process_clone_list(items: &List<String>) -> List<String>
fn io_process_path_value(options: &ProcessOptions) -> String
fn io_process_resolve(program: &String, options: &ProcessOptions) -> Option<String>
fn io_process_parse_int(raw: &String, pos: Int) -> (Int, Int)
fn process_run_with(program: &String, args: &List<String>, options: &ProcessOptions) -> Result<ProcessResult, IoError>
fn process_run(program: &String, args: &List<String>) -> Result<ProcessResult, IoError>
```
