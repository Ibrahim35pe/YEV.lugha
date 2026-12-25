# Closure: `yev.io` (spec chapter 20.6)

Classification (Ibrahim's categories): **(1) complete in full
here, except device proof.** Every catalog function and type
of chapter 20.6 is implemented for real on this machine —
typed errors, metadata, recursive operations and a kernel
inotify watch stream, proven against Python
`os`/`shutil`/`pathlib` on twin directory trees. What remains
is category (2), device-blocked only: executing the AArch64
runtime (assembles cleanly here; no qemu/device in this
environment) and the mobile granted-scope file picker
integration (the policy model already exists in
`std/files_share.yev`; the system picker itself is device
work). No closable-here remainder is left in category (3).
Chapter 20 as a whole stays partial; this pass closes 20.6
only.

Evidence: `scripts/check_closure_io.py` — **126 REF
comparisons** against a Python reference performing the same
operations on a seeded twin tree, plus watch-stream checks
(directory create/modify/move/delete, file modify+delete with
stream termination, cancellation, typed watch-open error), an
outside-developer trial (Arabic notes keeper: recursive
create, sorted listing, `copy_directory` backup, watch for a
`Modified` event), a `--linker=cc` libc-runtime rerun of the
probe subset, AArch64 emit + `clang --target=aarch64-linux-gnu`
assembly, and self-host checker/compiler execution of the new
builtins. Regressions: `cargo test` 81/81, `cargo clippy`
clean, `check_deepen11_runtime.py` 261 checks,
`check_deepen11_engines.py` PASS, `check_closure_data.py`
122 REF, `yevc fmt std/io.yev --check` clean.

## Requirements enumerated from the documents

Chapter 20.6 (main spec, pp. 39–40) lists eleven functions
and two types; chapter 20 adds a general rule for every
stdlib function; the Mobile Extensions document adds the
Files & Share engine and permission broker around them.
Signatures in the spec are preliminary and must be pinned
before 1.0 — the pinning decisions are recorded below and in
the `std/io.yev` header.

| # | Requirement | Surface | Evidence |
|---|---|---|---|
| 1 | `readText(path: Path) throws -> String`, "read text with known encoding" | `readText(&Path) -> Result<String, IoError>` in `std/io.yev`; UTF-8 only, invalid bytes are `InvalidData`, BOM preserved | REF vs `Path.read_text`, Arabic text, bad-UTF-8 rejection |
| 2 | `readBytes(path) throws -> Bytes` | `readBytes(&Path) -> Result<Bytes, IoError>` | REF byte-exact incl. `\xff\x00\xfe` |
| 3 | `writeText(path, text) throws -> Unit` | `writeText(&Path, &String) -> Result<(), IoError>`; text validated as UTF-8 before the file is touched | REF + invalid-text leaves file intact |
| 4 | `writeBytes(path, bytes) throws -> Unit` | `writeBytes(&Path, &Bytes) -> Result<(), IoError>` | REF 0..255 round-trip |
| 5 | `exists(path) -> Bool` | `exists(&Path) -> Bool`, follows symlinks (Python `Path.exists`); `symlink_exists` is the `lexists` form | REF incl. broken symlink false/true pair |
| 6 | `copy(source, target) throws -> Unit` | `copy(&Path, &Path)` one file, bytes + permission bits (`shutil.copy`), follows source symlink; `copy_directory` recursive | REF incl. mode `0o751` preserved, same-file `InvalidInput` with file intact, directory target `IsADirectory` |
| 7 | `move(source, target) throws -> Unit` | `move(&Path, &Path)` rename, with copy+delete fallback across devices (recursive for directories) | REF same-device replace + real cross-device `/tmp`↔`/dev/shm` file and directory moves |
| 8 | `delete(path) throws -> Unit`, "delete file or path per permission" | `delete(&Path)` file/symlink/empty directory; non-empty is `DirectoryNotEmpty`; `delete_recursive` refuses `""`, `"."`, `".."`, `"/"` | REF incl. guards |
| 9 | `list(path) throws -> List<FileInfo>` | `list(&Path) -> Result<List<FileInfo>, IoError>`, sorted by name byte order; entries describe the link itself (`lstat`) | REF names/kinds/sizes vs `os.scandir` + `lstat` |
| 10 | `createDirectory(path, recursive: Bool) throws -> Unit` | `createDirectory(&Path, Bool)`; non-recursive is `mkdir` (`AlreadyExists`), recursive is `makedirs(exist_ok)`/`create_dir_all` | REF incl. intermediate-file `NotADirectory`, final-file `AlreadyExists` |
| 11 | `watch(path) throws -> Stream<FileEvent>`, "where platform allows" | `watch(&Path) -> Result<Stream<FileEvent>, IoError>` over real kernel inotify; `watch_start`/`watch_stop` cancellable form | live event checks: Created/Modified/MovedFrom/MovedTo/Deleted, stream ends on watched-file delete, stop terminates |
| 12 | Types `Path`, `Bytes` | `Path{text}` with pure helpers (join/parent/file_name/extension/is_absolute, pathlib semantics); `Bytes{data: List<Int>}` validated 0..255 (the core/data byte convention) | REF vs `pathlib.PurePosixPath`, Bytes bounds checks |
| 13 | Ch. 20: effect/errors/cost/permissions per function | documented in the `std/io.yev` header: filesystem effect, `IoError` typed errors carrying path + errno, whole-file linear cost, OS permission checks apply | header + typed-error REF (kind and errno compared) |
| 14 | Mobile: Files & Share engine, granted scope, permission broker | policy model pre-exists in `std/files_share.yev` (sandbox/share scopes); `yev.io` is the mechanism underneath it. System pickers and granted-scope enforcement on Android/iOS are device work — category (2) | model unchanged; no picker claimed here |

## What was there before, and defects found by probing

Before this pass there was no `yev.io` surface at all: no
`Path`/`Bytes`/`FileInfo`/`FileEvent`, none of the catalog
names, no copy, no metadata, no watch. The low-level file
builtins existed but probing them against Python showed:

- **Bool errors**: `write_file`/`remove_file`/`make_dir`/…
  returned `Bool`, so missing file, permission denied and
  is-a-directory were indistinguishable.
- **Generic read error**: `read_file` returned the same
  `"cannot read file"` for a directory and a missing file,
  and accepted invalid UTF-8 as a `String`.
- **NUL truncation (dangerous)**: `exists("f.txt\0/evil")`
  silently truncated at the NUL and answered for `f.txt`.
  Every `yev.io` entry point now rejects empty/NUL paths as
  `InvalidInput` before any syscall.
- **`make_dir` single-level and idempotent-true**, so neither
  `mkdir` nor `makedirs` semantics were expressible.
- **No metadata builtin**, so `list -> List<FileInfo>` and
  same-file copy protection were impossible.
- **Libc/AArch64 `arg`/`arg_count` were stubs** returning
  `""`/`0` (found because the closure probe passes its
  scratch root as an argument): both runtimes now capture
  argc/argv via `.init_array` and implement them for real.

The old builtins are unchanged (additions only); `std/kv.yev`
(storage, 20.11) and `std/files_share.yev` (mobile policy
model) are untouched and are not part of 20.6.

## Design decisions (the pinning the spec asks for)

- **`throws` is pinned as `Result<_, IoError>`** with borrowed
  parameters (`&Path`, `&String`, `&Bytes`), matching the
  data/time closures. `IoError` is a typed enum
  (`NotFound`, `PermissionDenied`, `AlreadyExists`,
  `InvalidInput`, `InvalidData`, `NotADirectory`,
  `IsADirectory`, `DirectoryNotEmpty`, `CrossDevice`,
  `StorageFull`, `ReadOnlyFilesystem`, `Other(errno, path)`);
  each variant carries the path, and `io_error_errno` recovers
  the exact OS errno. Nothing collapses to `Bool` or a bare
  string.
- **Encoding is UTF-8, stated**: `readText` rejects invalid
  UTF-8 as `InvalidData` (Python `UnicodeDecodeError`), never
  lossy-decodes; a BOM is preserved as U+FEFF. `writeText`
  validates before opening, so bad text cannot truncate a
  good file.
- **Semantics follow Python/Rust where they agree**, and the
  differences are deliberate and documented: `copy` takes an
  explicit file target (a directory target is
  `IsADirectory`, unlike `shutil.copy` copying *into* a
  directory); `copy_directory` requires a fresh target;
  `list` is sorted (Python `os.listdir` order is arbitrary —
  sorted is the deterministic choice for a stdlib) and skips
  an entry that vanishes mid-listing; `delete` on a non-empty
  directory is an error, recursion is the separate
  `delete_recursive` with root guards.
- **Watch is real inotify, not polling** — it was closable
  here, so polling would have been a downgrade. The kernel
  watch is opened synchronously, so a missing path is an
  immediate typed `Err`, not a stream that fails later. A
  producer task forwards events; directory watches cover
  immediate entries only (non-recursive, like inotify
  itself); queue overflow surfaces as `Rescan`, never silent
  loss; deleting the watched file ends the stream. There is
  no coalescing beyond the kernel's: one write typically
  yields `Modified` twice (MODIFY + CLOSE_WRITE), stated in
  the header.
- **New low-level builtins** (13, table-driven like the net
  builtins): `io_read_file`, `io_write_file`, `io_append_file`,
  `io_copy_file`, `io_rename`, `io_remove`, `io_mkdir`,
  `io_rmdir`, `io_list_dir`, `io_stat`, `io_watch_open`,
  `io_watch_next`, `io_watch_close` — errno-typed, implemented
  in the checker, YIR, LSP, all three runtimes (x86-64
  syscall, x86-64 libc, AArch64 libc) and the self-host
  checker/compiler (whose compiled output for the builtin
  probe is byte-identical to stage-0).
- **Extras beyond the catalog** are the minimum a real user
  needs and are named as such: `appendText`/`appendBytes`,
  `stat`/`symlink_metadata`, `is_file`/`is_directory`/
  `is_symbolic_link`, `copy_directory`, `delete_recursive`,
  `watch_start`/`watch_stop`, Path/Bytes helpers.

## Honest limits

- Whole-file in memory: `readText`/`readBytes`/`copy` load or
  stream through a fixed buffer but the API is whole-value;
  there is no incremental reader/writer type in the catalog
  and none was invented. Cost is linear in file size, stated.
- Filenames that are not valid UTF-8 cannot be represented
  (`String` paths); `list` reports such an entry name as
  `InvalidData` rather than lossy-renaming it.
- `list` sorts with an O(n²) insertion sort in YEV; fine for
  directory sizes, stated in the header.
- Watch is Linux inotify. Other platforms are the spec's own
  "where platform allows" — the `Stream<FileEvent>` surface
  is the portable part; kqueue/ReadDirectoryChangesW backends
  are not claimed.
- Permission-denied could not be provoked on this host (it
  runs as root, so chmod does not deny); the mapping
  EACCES/EPERM → `PermissionDenied` is implemented and the
  neighbouring typed errors are REF-proven, including
  `ReadOnlyFilesystem` (EROFS) via `/sys`. This is a host
  limitation of the proof, not of the code.
- The self-host checker/compiler handle the new builtins, but
  cannot yet check/compile `std/io.yev` itself — the same
  pre-existing class as `std/data.yev`/`std/core.yev`
  (borrowed enum-payload move) and `std/concurrent.yev`
  (which `io.yev` imports for `Stream`) failing the
  self-host compiler. Not a regression from this pass;
  builtin parity is the self-host deliverable here.
- AArch64: assembly verified with clang, execution is
  device-blocked (category 2), as are Android/iOS sandbox
  scope enforcement and system file pickers. No phone proof
  is claimed.
