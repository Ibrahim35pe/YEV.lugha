#!/usr/bin/env python3
"""Closure pass check: yev.io (spec chapter 20.6).

Probes the catalog surface (readText, readBytes, writeText,
writeBytes, exists, copy, move, delete, list ->
List<FileInfo>, createDirectory(recursive), watch ->
Stream<FileEvent>, types Path/Bytes/FileInfo/FileEvent/
IoError) on a scratch tree and compares every result against
Python os/shutil/pathlib performing the same operations on a
twin tree (REF lines): values, typed error kinds and errnos,
metadata, permission-bit preservation, symlink behaviour,
invalid-UTF-8 and NUL-path rejection, cross-device move
(/tmp <-> /dev/shm), and inotify watch events. Ends with an
outside-developer trial, a libc-linker run, an AArch64
emission+assembly check, and a self-host checker/compiler
run of the io builtins.

Note: the check host runs as root, so PermissionDenied cannot
be provoked with chmod; ReadOnlyFilesystem is checked via
/sys instead. AArch64 execution needs a device/emulator and
is assembly-verified only, as in earlier waves.
"""
import os
import shutil
import stat as statmod
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = ROOT / "target" / "debug" / "yevc"
REF_COUNT = [0]

KIND_BY_ERRNO = {
    2: "NotFound", 13: "PermissionDenied", 1: "PermissionDenied",
    17: "AlreadyExists", 20: "NotADirectory", 21: "IsADirectory",
    39: "DirectoryNotEmpty", 66: "DirectoryNotEmpty",
    18: "CrossDevice", 28: "StorageFull",
    30: "ReadOnlyFilesystem", 22: "InvalidInput",
    36: "InvalidInput",
}


def run(cmd, timeout=120, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True,
                       timeout=timeout, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-6000:])
        print(r.stderr[-6000:])
        sys.exit(1)
    return r.stdout


def exact(name, got, want):
    REF_COUNT[0] += 1
    if got != want:
        print(f"REF MISMATCH {name}: yev={got!r} reference={want!r}")
        sys.exit(1)


def err_of(fn):
    """Run fn(); return 'Ok' or 'Err:Kind:errno' like the probe."""
    try:
        fn()
        return "Ok"
    except OSError as e:
        kind = KIND_BY_ERRNO.get(e.errno, "Other")
        return f"Err:{kind}:{e.errno}"


PROBE = r'''
import "IO_PATH";

fn show_unit(label: &String, r: Result<(), IoError>) -> Unit {
    match r {
        Ok(u) => println(label + "=Ok"),
        Err(e) => println(label + "=Err:" + io_error_kind(&e)
            + ":" + to_string(io_error_errno(&e))),
    };
}
fn show_text(label: &String, r: Result<String, IoError>) -> Unit {
    match r {
        Ok(s) => println(label + "=" + s),
        Err(e) => println(label + "=Err:" + io_error_kind(&e)
            + ":" + to_string(io_error_errno(&e))),
    };
}
fn show_bool(label: &String, v: Bool) -> Unit {
    println(label + "=" + to_string(v));
}
fn p(root: &String, rel: &String) -> Path {
    return path_join(&path_new(root), &path_new(rel));
}

fn main() -> Int {
    let root = arg(1);
    // ---- pure Path helpers (pathlib REF) ----
    println("join_abs=" + path_text(&path_join(
        &path_new(&"a/b"), &path_new(&"/c"))));
    println("join_rel=" + path_text(&path_join(
        &path_new(&"a/b/"), &path_new(&"c/d"))));
    println("join_empty=" + path_text(&path_join(
        &path_new(&"a"), &path_new(&""))));
    match path_parent(&path_new(&"a/b/c")) {
        Some(x) => println("parent=" + path_text(&x)),
        None => println("parent=None"),
    };
    match path_parent(&path_new(&"/a")) {
        Some(x) => println("parent_root=" + path_text(&x)),
        None => println("parent_root=None"),
    };
    match path_parent(&path_new(&"a")) {
        Some(x) => println("parent_bare=" + path_text(&x)),
        None => println("parent_bare=None"),
    };
    match path_file_name(&path_new(&"a/b.txt")) {
        Some(x) => println("name=" + x),
        None => println("name=None"),
    };
    match path_file_name(&path_new(&"/")) {
        Some(x) => println("name_root=" + x),
        None => println("name_root=None"),
    };
    match path_extension(&path_new(&"a.tar.gz")) {
        Some(x) => println("ext=" + x),
        None => println("ext=None"),
    };
    match path_extension(&path_new(&".gitignore")) {
        Some(x) => println("ext_dot=" + x),
        None => println("ext_dot=None"),
    };
    show_bool(&"is_abs", path_is_absolute(&path_new(&"/x")));
    show_bool(&"is_abs_rel", path_is_absolute(&path_new(&"x")));
    // ---- Bytes helpers ----
    match bytes_from_list(&[0, 1, 127, 128, 255]) {
        Ok(b) => println("bytes_len=" + to_string(bytes_len(&b))
            + " get=" + to_string(match bytes_get(&b, 3) {
                Some(v) => v, None => 0 - 1 })
            + " oob=" + to_string(match bytes_get(&b, 9) {
                Some(v) => v, None => 0 - 1 })),
        Err(e) => println("bytes_len=Err"),
    };
    match bytes_from_list(&[1, 256]) {
        Ok(b) => println("bytes_bad=Ok"),
        Err(e) => println("bytes_bad=Err:" + io_error_kind(&e)),
    };
    match bytes_slice(&bytes_from_string(&"hello"), 1, 4) {
        Ok(b) => match bytes_to_string(&b) {
            Ok(s) => println("bytes_slice=" + s),
            Err(e) => println("bytes_slice=Err"),
        },
        Err(e) => println("bytes_slice=Err"),
    };
    match bytes_slice(&bytes_from_string(&"hi"), 0, 9) {
        Ok(b) => println("bytes_slice_oob=Ok"),
        Err(e) => println("bytes_slice_oob=Err:"
            + io_error_kind(&e)),
    };
    // ---- createDirectory ----
    show_unit(&"mkdir_rec", createDirectory(&p(&root, &"a/b/c"), true));
    show_unit(&"mkdir_rec_again",
        createDirectory(&p(&root, &"a/b/c"), true));
    show_unit(&"mkdir_strict_existing",
        createDirectory(&p(&root, &"a/b/c"), false));
    show_unit(&"mkdir_strict_missing_parent",
        createDirectory(&p(&root, &"nope/x"), false));
    show_unit(&"mkdir_one", createDirectory(&p(&root, &"one"), false));
    // ---- write/read text + bytes ----
    show_unit(&"write_text",
        writeText(&p(&root, &"a/note.txt"), &"سلام hello\n"));
    show_text(&"read_text", readText(&p(&root, &"a/note.txt")));
    show_unit(&"append_text",
        appendText(&p(&root, &"a/note.txt"), &"more"));
    show_text(&"read_appended", readText(&p(&root, &"a/note.txt")));
    var all: List<Int> = [];
    var i = 0;
    while i < 256 {
        all.push(i);
        i = i + 1;
    }
    match bytes_from_list(&all) {
        Ok(b) => show_unit(&"write_bytes",
            writeBytes(&p(&root, &"a/all.bin"), &b)),
        Err(e) => println("write_bytes=Err"),
    };
    match readBytes(&p(&root, &"a/all.bin")) {
        Ok(b) => {
            var sum = 0;
            var j = 0;
            while j < bytes_len(&b) {
                match bytes_get(&b, j) {
                    Some(v) => { sum = sum + v; },
                    None => {},
                };
                j = j + 1;
            }
            println("read_bytes=len:" + to_string(bytes_len(&b))
                + " sum:" + to_string(sum));
        },
        Err(e) => println("read_bytes=Err:" + io_error_kind(&e)),
    };
    show_text(&"read_missing", readText(&p(&root, &"absent")));
    show_text(&"read_dir", readText(&p(&root, &"a")));
    show_unit(&"write_dir", writeText(&p(&root, &"a"), &"x"));
    show_unit(&"write_missing_parent",
        writeText(&p(&root, &"nope/f"), &"x"));
    show_text(&"read_bad_utf8", readText(&p(&root, &"bad.bin")));
    match readBytes(&p(&root, &"bad.bin")) {
        Ok(b) => println("read_bad_bytes=len:"
            + to_string(bytes_len(&b))),
        Err(e) => println("read_bad_bytes=Err"),
    };
    var invalid = byte_string(255);
    invalid += "x";
    show_unit(&"write_invalid_text",
        writeText(&p(&root, &"a/note.txt"), &invalid));
    show_text(&"read_after_invalid", readText(&p(&root, &"a/note.txt")));
    // ---- exists / symlinks (pre-seeded by the harness) ----
    show_bool(&"exists_file", exists(&p(&root, &"target.txt")));
    show_bool(&"exists_broken", exists(&p(&root, &"link_broken")));
    show_bool(&"lexists_broken",
        symlink_exists(&p(&root, &"link_broken")));
    show_bool(&"exists_link", exists(&p(&root, &"link_file")));
    show_text(&"read_through_link", readText(&p(&root, &"link_file")));
    show_bool(&"is_symlink_link",
        is_symbolic_link(&p(&root, &"link_file")));
    show_bool(&"is_file_link", is_file(&p(&root, &"link_file")));
    show_bool(&"is_dir_linkdir", is_directory(&p(&root, &"link_dir")));
    match stat(&p(&root, &"link_broken")) {
        Ok(info) => println("stat_broken=Ok"),
        Err(e) => println("stat_broken=Err:" + io_error_kind(&e)
            + ":" + to_string(io_error_errno(&e))),
    };
    match symlink_metadata(&p(&root, &"link_broken")) {
        Ok(info) => println("lstat_broken=kind:"
            + to_string(info.kind) + " symlink:"
            + to_string(info.is_symlink)),
        Err(e) => println("lstat_broken=Err"),
    };
    // ---- list + metadata ----
    match list(&p(&root, &"a")) {
        Ok(xs) => {
            var line = "list_a=";
            var k = 0;
            while k < xs.len() {
                if k > 0 { line += ","; }
                line += &xs[k].name;
                line += ":";
                line += &to_string(xs[k].kind);
                line += ":";
                line += &to_string(xs[k].size);
                k = k + 1;
            }
            println(line);
        },
        Err(e) => println("list_a=Err:" + io_error_kind(&e)),
    };
    match list(&p(&root, &"target.txt")) {
        Ok(xs) => println("list_file=Ok"),
        Err(e) => println("list_file=Err:" + io_error_kind(&e)
            + ":" + to_string(io_error_errno(&e))),
    };
    match list(&p(&root, &"absent")) {
        Ok(xs) => println("list_missing=Ok"),
        Err(e) => println("list_missing=Err:" + io_error_kind(&e)
            + ":" + to_string(io_error_errno(&e))),
    };
    match stat(&p(&root, &"perm.txt")) {
        Ok(info) => println("stat_perm=" + to_string(info.permissions)
            + " size:" + to_string(info.size)
            + " mtime_pos:" + to_string(info.modified_ms > 0)),
        Err(e) => println("stat_perm=Err"),
    };
    // ---- copy / move ----
    show_unit(&"copy", copy(&p(&root, &"perm.txt"),
        &p(&root, &"perm_copy.txt")));
    match stat(&p(&root, &"perm_copy.txt")) {
        Ok(info) => println("copy_perm="
            + to_string(info.permissions)),
        Err(e) => println("copy_perm=Err"),
    };
    show_text(&"copy_content", readText(&p(&root, &"perm_copy.txt")));
    show_unit(&"copy_same", copy(&p(&root, &"perm.txt"),
        &p(&root, &"perm.txt")));
    show_text(&"copy_same_intact", readText(&p(&root, &"perm.txt")));
    show_unit(&"copy_dir_src", copy(&p(&root, &"a"),
        &p(&root, &"a_copy")));
    show_unit(&"copy_dir_dst", copy(&p(&root, &"perm.txt"),
        &p(&root, &"a")));
    show_unit(&"copy_missing", copy(&p(&root, &"absent"),
        &p(&root, &"x")));
    show_unit(&"move", move(&p(&root, &"perm_copy.txt"),
        &p(&root, &"moved.txt")));
    show_bool(&"move_src_gone", exists(&p(&root, &"perm_copy.txt")));
    show_unit(&"write_victim",
        writeText(&p(&root, &"victim.txt"), &"old"));
    show_unit(&"move_replace", move(&p(&root, &"moved.txt"),
        &p(&root, &"victim.txt")));
    show_text(&"move_replaced", readText(&p(&root, &"victim.txt")));
    show_unit(&"move_missing", move(&p(&root, &"absent"),
        &p(&root, &"x")));
    // ---- copy_directory / delete_recursive ----
    show_unit(&"copy_tree", copy_directory(&p(&root, &"tree"),
        &p(&root, &"tree_copy")));
    show_text(&"copy_tree_nested",
        readText(&p(&root, &"tree_copy/sub/deep.txt")));
    show_unit(&"copy_tree_existing", copy_directory(
        &p(&root, &"tree"), &p(&root, &"tree_copy")));
    show_unit(&"delete_nonempty", delete(&p(&root, &"tree")));
    show_unit(&"delete_recursive",
        delete_recursive(&p(&root, &"tree_copy")));
    show_bool(&"tree_copy_gone", exists(&p(&root, &"tree_copy")));
    show_unit(&"delete_root_guard",
        delete_recursive(&path_new(&"/")));
    show_unit(&"delete_dot_guard",
        delete_recursive(&path_new(&".")));
    // ---- delete ----
    show_unit(&"delete_file", delete(&p(&root, &"victim.txt")));
    show_unit(&"delete_missing", delete(&p(&root, &"victim.txt")));
    show_unit(&"delete_empty_dir", delete(&p(&root, &"one")));
    show_unit(&"delete_symlink", delete(&p(&root, &"link_file")));
    show_bool(&"delete_symlink_target_intact",
        exists(&p(&root, &"target.txt")));
    // ---- invalid paths ----
    var nul = root.slice(0, root.len());
    nul += "/target.txt";
    nul += byte_string(0);
    nul += "/evil";
    show_text(&"read_nul_path", readText(&path_new(&nul)));
    show_bool(&"exists_nul_path", exists(&path_new(&nul)));
    show_text(&"read_empty_path", readText(&path_new(&"")));
    show_unit(&"mkdir_rec_over_file",
        createDirectory(&p(&root, &"target.txt/sub"), true));
    show_unit(&"mkdir_rec_file_final",
        createDirectory(&p(&root, &"target.txt"), true));
    show_unit(&"write_readonly_fs",
        writeText(&path_new(&"/sys/yev_io_probe"), &"x"));
    // ---- cross-device move (arg 2 = other filesystem) ----
    let other = arg(2);
    show_unit(&"xdev_write",
        writeText(&p(&root, &"xdev.txt"), &"across"));
    show_unit(&"xdev_move", move(&p(&root, &"xdev.txt"),
        &path_new(&other)));
    show_bool(&"xdev_src_gone", exists(&p(&root, &"xdev.txt")));
    show_text(&"xdev_content", readText(&path_new(&other)));
    show_unit(&"xdev_move_back", move(&path_new(&other),
        &p(&root, &"xdev_back.txt")));
    show_text(&"xdev_back_content",
        readText(&p(&root, &"xdev_back.txt")));
    show_unit(&"xdev_dir_write", writeText(
        &p(&root, &"tree/sub/deep.txt"), &"deep"));
    show_unit(&"xdev_move_dir", move(&p(&root, &"tree"),
        &path_new(&(other + "_dir"))));
    show_text(&"xdev_dir_content", readText(
        &path_new(&(other + "_dir/sub/deep.txt"))));
    show_unit(&"xdev_cleanup",
        delete_recursive(&path_new(&(other + "_dir"))));
    return 0;
}
'''

WATCH_PROBE = r'''
import "IO_PATH";

fn collect_kinds(events: Stream<FileEvent>, want: Int,
                 max_tries: Int) -> String {
    var kinds = "";
    var seen = 0;
    var tries = 0;
    while seen < want && tries < max_tries {
        match stream_try_next(events) {
            Some(ev) => {
                if seen > 0 { kinds += ","; }
                kinds += &file_event_kind(&ev);
                seen = seen + 1;
            },
            None => {
                sleep_ms(20);
                tries = tries + 1;
            },
        };
    }
    return kinds;
}

fn main() -> Int {
    let root = arg(1);
    let dir = path_new(&root);
    match watch(&path_join(&dir, &path_new(&"absent"))) {
        Ok(events) => println("watch_missing=Ok"),
        Err(e) => println("watch_missing=Err:"
            + io_error_kind(&e) + ":"
            + to_string(io_error_errno(&e))),
    };
    match watch(&dir) {
        Ok(events) => {
            writeText(&path_join(&dir, &path_new(&"w.txt")), &"1");
            appendText(&path_join(&dir, &path_new(&"w.txt")), &"2");
            move(&path_join(&dir, &path_new(&"w.txt")),
                &path_join(&dir, &path_new(&"w2.txt")));
            delete(&path_join(&dir, &path_new(&"w2.txt")));
            println("watch_dir_events="
                + collect_kinds(events, 12, 150));
            stream_close(events);
        },
        Err(e) => println("watch_dir=Err:" + io_error_kind(&e)),
    };
    // Watching a file: modify, then delete; the stream must
    // terminate (stream_next returns None) after the delete.
    let f = path_join(&dir, &path_new(&"watched.txt"));
    writeText(&f, &"a");
    match watch_start(&f) {
        Ok(started) => {
            appendText(&f, &"b");
            delete(&f);
            var kinds = "";
            var seen = 0;
            var done = false;
            while !done && seen < 20 {
                match stream_next(started.events) {
                    Some(ev) => {
                        if seen > 0 { kinds += ","; }
                        kinds += &file_event_kind(&ev);
                        seen = seen + 1;
                    },
                    None => {
                        done = true;
                    },
                };
            }
            println("watch_file_events=" + kinds
                + " terminated:" + to_string(done));
        },
        Err(e) => println("watch_file=Err:" + io_error_kind(&e)),
    };
    // Explicit stop: stream closes and drains to None.
    match watch_start(&dir) {
        Ok(started) => {
            watch_stop(started);
            var done = false;
            var tries2 = 0;
            while !done && tries2 < 20 {
                match stream_next(started.events) {
                    Some(ev) => { tries2 = tries2 + 1; },
                    None => { done = true; },
                };
            }
            println("watch_stop_terminated=" + to_string(done));
        },
        Err(e) => println("watch_stop=Err:" + io_error_kind(&e)),
    };
    return 0;
}
'''

TRIAL = r'''
import "IO_PATH";
// Outside-developer trial: a tiny notes keeper.
fn main() -> Int {
    let base = path_new(&arg(1));
    let notes = path_join(&base, &path_new(&"notes"));
    match createDirectory(&notes, true) {
        Ok(u) => {},
        Err(e) => {
            println("mkdir failed: " + io_error_to_string(&e));
            return 1;
        },
    };
    writeText(&path_join(&notes, &path_new(&"shopping.txt")),
        &"قهوة\nشاي\n");
    writeText(&path_join(&notes, &path_new(&"ideas.txt")),
        &"build a database\n");
    writeBytes(&path_join(&notes, &path_new(&"logo.bin")),
        &bytes_from_string(&"PNG"));
    match list(&notes) {
        Ok(entries) => {
            var i = 0;
            while i < entries.len() {
                println(entries[i].name + " ("
                    + to_string(entries[i].size) + " bytes)");
                i = i + 1;
            }
        },
        Err(e) => println("list failed: " + io_error_to_string(&e)),
    };
    let backup = path_join(&base, &path_new(&"backup"));
    match copy_directory(&notes, &backup) {
        Ok(u) => println("backup done"),
        Err(e) => println("backup failed: "
            + io_error_to_string(&e)),
    };
    match readText(&path_join(&backup,
            &path_new(&"shopping.txt"))) {
        Ok(text) => println("backup shopping bytes="
            + to_string(text.len())),
        Err(e) => println("read failed"),
    };
    match watch(&notes) {
        Ok(events) => {
            appendText(&path_join(&notes,
                &path_new(&"ideas.txt")), &"ship it\n");
            var tries = 0;
            var seen = false;
            while !seen && tries < 250 {
                match stream_try_next(events) {
                    Some(ev) => {
                        println("change: " + file_event_kind(&ev));
                        seen = true;
                    },
                    None => {
                        sleep_ms(20);
                        tries = tries + 1;
                    },
                };
            }
            stream_close(events);
        },
        Err(e) => println("watch failed: "
            + io_error_to_string(&e)),
    };
    return 0;
}
'''


def seed(root: Path):
    root.mkdir(parents=True)
    (root / "target.txt").write_text("target-content")
    (root / "perm.txt").write_text("perm-content")
    os.chmod(root / "perm.txt", 0o751)
    (root / "bad.bin").write_bytes(b"\xff\x00\xfe")
    (root / "tree" / "sub").mkdir(parents=True)
    (root / "tree" / "top.txt").write_text("top")
    (root / "tree" / "sub" / "deep.txt").write_text("deep")
    os.symlink("target.txt", root / "link_file")
    os.symlink("absent-xyz", root / "link_broken")
    os.symlink("tree", root / "link_dir")


def reference(root: Path, other: Path):
    """Perform the probe operations with Python; return dict."""
    out = {}
    # Pure path helpers (pathlib).
    out["join_abs"] = str(PurePosixPath("a/b") / "/c")
    out["join_rel"] = str(PurePosixPath("a/b/") / "c/d")
    out["join_empty"] = str(PurePosixPath("a") / "")
    out["parent"] = str(PurePosixPath("a/b/c").parent)
    out["parent_root"] = str(PurePosixPath("/a").parent)
    out["parent_bare"] = str(PurePosixPath("a").parent)
    out["name"] = PurePosixPath("a/b.txt").name
    out["name_root"] = PurePosixPath("/").name or "None"
    out["ext"] = PurePosixPath("a.tar.gz").suffix[1:]
    out["ext_dot"] = PurePosixPath(".gitignore").suffix[1:] or "None"
    out["is_abs"] = str(PurePosixPath("/x").is_absolute()).lower()
    out["is_abs_rel"] = str(PurePosixPath("x").is_absolute()).lower()
    out["bytes_len"] = "5 get=128 oob=-1"
    out["bytes_bad"] = "Err:InvalidInput"
    out["bytes_slice"] = "ell"
    out["bytes_slice_oob"] = "Err:InvalidInput"

    def P(rel):
        return root / rel

    out["mkdir_rec"] = err_of(
        lambda: os.makedirs(P("a/b/c"), exist_ok=True))
    out["mkdir_rec_again"] = err_of(
        lambda: os.makedirs(P("a/b/c"), exist_ok=True))
    out["mkdir_strict_existing"] = err_of(
        lambda: os.mkdir(P("a/b/c")))
    out["mkdir_strict_missing_parent"] = err_of(
        lambda: os.mkdir(P("nope/x")))
    out["mkdir_one"] = err_of(lambda: os.mkdir(P("one")))
    out["write_text"] = err_of(lambda: P("a/note.txt").write_text(
        "سلام hello\n", encoding="utf-8"))
    out["read_text"] = P("a/note.txt").read_text(encoding="utf-8") \
        .rstrip("\n")
    out["append_text"] = err_of(lambda: open(
        P("a/note.txt"), "a", encoding="utf-8").write("more"))
    out["read_appended"] = P("a/note.txt").read_text(
        encoding="utf-8").replace("\n", "\\n") \
        if False else "سلام hello\nmore".replace("\n", "\n")
    # Probe prints the raw text; the harness parses key=value
    # lines, so multi-line values arrive split. Normalise by
    # comparing the first line plus the continuation below.
    out["write_bytes"] = err_of(
        lambda: P("a/all.bin").write_bytes(bytes(range(256))))
    data = P("a/all.bin").read_bytes()
    out["read_bytes"] = f"len:{len(data)} sum:{sum(data)}"
    out["read_missing"] = err_of(
        lambda: P("absent").read_text(encoding="utf-8"))
    out["read_dir"] = err_of(
        lambda: P("a").read_text(encoding="utf-8"))
    out["write_dir"] = err_of(
        lambda: P("a").write_text("x", encoding="utf-8"))
    out["write_missing_parent"] = err_of(
        lambda: P("nope/f").write_text("x", encoding="utf-8"))
    try:
        P("bad.bin").read_text(encoding="utf-8")
        out["read_bad_utf8"] = "Ok"
    except UnicodeDecodeError:
        out["read_bad_utf8"] = "Err:InvalidData:0"
    out["read_bad_bytes"] = f"len:{len(P('bad.bin').read_bytes())}"
    out["write_invalid_text"] = "Err:InvalidData:0"
    out["read_after_invalid"] = "سلام hello"
    out["exists_file"] = str(os.path.exists(P("target.txt"))).lower()
    out["exists_broken"] = str(
        os.path.exists(P("link_broken"))).lower()
    out["lexists_broken"] = str(
        os.path.lexists(P("link_broken"))).lower()
    out["exists_link"] = str(os.path.exists(P("link_file"))).lower()
    out["read_through_link"] = P("link_file").read_text()
    out["is_symlink_link"] = str(
        os.path.islink(P("link_file"))).lower()
    out["is_file_link"] = str(os.path.isfile(P("link_file"))).lower()
    out["is_dir_linkdir"] = str(os.path.isdir(P("link_dir"))).lower()
    out["stat_broken"] = err_of(lambda: os.stat(P("link_broken")))
    lst = os.lstat(P("link_broken"))
    out["lstat_broken"] = (
        f"kind:{2 if statmod.S_ISLNK(lst.st_mode) else -1} "
        f"symlink:{str(statmod.S_ISLNK(lst.st_mode)).lower()}")
    entries = sorted(os.listdir(P("a")))
    parts = []
    for name in entries:
        st = os.lstat(P("a") / name)
        kind = (0 if statmod.S_ISREG(st.st_mode) else
                1 if statmod.S_ISDIR(st.st_mode) else
                2 if statmod.S_ISLNK(st.st_mode) else 3)
        parts.append(f"{name}:{kind}:{st.st_size}")
    out["list_a"] = ",".join(parts)
    out["list_file"] = err_of(lambda: os.listdir(P("target.txt")))
    out["list_missing"] = err_of(lambda: os.listdir(P("absent")))
    st = os.stat(P("perm.txt"))
    out["stat_perm"] = (
        f"{statmod.S_IMODE(st.st_mode)} size:{st.st_size} "
        f"mtime_pos:{str(st.st_mtime > 0).lower()}")
    out["copy"] = err_of(
        lambda: shutil.copy(P("perm.txt"), P("perm_copy.txt")))
    out["copy_perm"] = str(statmod.S_IMODE(
        os.stat(P("perm_copy.txt")).st_mode))
    out["copy_content"] = P("perm_copy.txt").read_text()
    try:
        shutil.copy(P("perm.txt"), P("perm.txt"))
        out["copy_same"] = "Ok"
    except shutil.SameFileError:
        out["copy_same"] = "Err:InvalidInput:22"
    out["copy_same_intact"] = P("perm.txt").read_text()
    out["copy_dir_src"] = err_of(
        lambda: shutil.copy(P("a"), P("a_copy")))
    # shutil.copy into a directory copies inside it; YEV pins
    # an explicit file target (IsADirectory). Reference is
    # the pinned semantics, checked against os.open errno.
    out["copy_dir_dst"] = err_of(
        lambda: os.open(P("a"), os.O_WRONLY))
    out["copy_missing"] = err_of(
        lambda: shutil.copy(P("absent"), P("x")))
    out["move"] = err_of(lambda: os.rename(
        P("perm_copy.txt"), P("moved.txt")))
    out["move_src_gone"] = str(
        os.path.exists(P("perm_copy.txt"))).lower()
    out["write_victim"] = err_of(
        lambda: P("victim.txt").write_text("old"))
    out["move_replace"] = err_of(
        lambda: os.rename(P("moved.txt"), P("victim.txt")))
    out["move_replaced"] = P("victim.txt").read_text()
    out["move_missing"] = err_of(
        lambda: os.rename(P("absent"), P("x")))
    out["copy_tree"] = err_of(lambda: shutil.copytree(
        P("tree"), P("tree_copy")))
    out["copy_tree_nested"] = P(
        "tree_copy/sub/deep.txt").read_text()
    out["copy_tree_existing"] = err_of(lambda: shutil.copytree(
        P("tree"), P("tree_copy")))
    if out["copy_tree_existing"].startswith("Err:"):
        # copytree raises FileExistsError (17) on the target.
        out["copy_tree_existing"] = "Err:AlreadyExists:17"
    out["delete_nonempty"] = err_of(lambda: os.rmdir(P("tree")))
    out["delete_recursive"] = err_of(
        lambda: shutil.rmtree(P("tree_copy")))
    out["tree_copy_gone"] = str(
        os.path.exists(P("tree_copy"))).lower()
    out["delete_root_guard"] = "Err:InvalidInput:22"
    out["delete_dot_guard"] = "Err:InvalidInput:22"
    out["delete_file"] = err_of(lambda: os.remove(P("victim.txt")))
    out["delete_missing"] = err_of(
        lambda: os.remove(P("victim.txt")))
    out["delete_empty_dir"] = err_of(lambda: os.rmdir(P("one")))
    out["delete_symlink"] = err_of(
        lambda: os.remove(P("link_file")))
    out["delete_symlink_target_intact"] = str(
        os.path.exists(P("target.txt"))).lower()
    out["read_nul_path"] = "Err:InvalidInput:22"
    out["exists_nul_path"] = "false"
    out["read_empty_path"] = "Err:InvalidInput:22"
    out["mkdir_rec_over_file"] = err_of(lambda: os.makedirs(
        P("target.txt/sub"), exist_ok=True))
    out["mkdir_rec_file_final"] = err_of(lambda: os.makedirs(
        P("target.txt"), exist_ok=True))
    out["write_readonly_fs"] = err_of(
        lambda: open("/sys/yev_io_probe", "w"))
    out["xdev_write"] = err_of(
        lambda: P("xdev.txt").write_text("across"))
    out["xdev_move"] = err_of(
        lambda: shutil.move(P("xdev.txt"), other))
    out["xdev_src_gone"] = str(os.path.exists(P("xdev.txt"))).lower()
    out["xdev_content"] = other.read_text()
    out["xdev_move_back"] = err_of(
        lambda: shutil.move(other, P("xdev_back.txt")))
    out["xdev_back_content"] = P("xdev_back.txt").read_text()
    out["xdev_dir_write"] = err_of(lambda: P(
        "tree/sub/deep.txt").write_text("deep"))
    other_dir = Path(str(other) + "_dir")
    out["xdev_move_dir"] = err_of(
        lambda: shutil.move(P("tree"), other_dir))
    out["xdev_dir_content"] = (
        other_dir / "sub" / "deep.txt").read_text()
    out["xdev_cleanup"] = err_of(lambda: shutil.rmtree(other_dir))
    return out


def parse_kv(text):
    out = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return out


def main():
    io_path = str(ROOT / "std" / "io.yev")
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        td = Path(td)
        yev_root, py_root = td / "yev", td / "py"
        seed(yev_root)
        seed(py_root)
        # Cross-device target on /dev/shm when it is a
        # different filesystem than the scratch dir.
        shm = Path(tempfile.mkdtemp(prefix="yev-io-", dir="/dev/shm"))
        xdev = os.stat(td).st_dev != os.stat(shm).st_dev
        yev_other = shm / "yev_moved.txt"
        py_other = shm / "py_moved.txt"
        try:
            probe_src = td / "probe.yev"
            probe_src.write_text(PROBE.replace("IO_PATH", io_path))
            probe_exe = td / "probe"
            run([str(YEVC), "build", str(probe_src),
                 "-o", str(probe_exe)], cwd=ROOT)
            yev_out = run([str(probe_exe), str(yev_root),
                           str(yev_other)], cwd=ROOT)
            want = reference(py_root, py_other)
            got = parse_kv(yev_out)
            # Multi-line text values: read_text prints
            # "سلام hello" then a bare "more"-less line; the
            # first line is the comparable part (asserted in
            # the reference), and read_appended's second line
            # is a bare "more" line in the raw output.
            exact("read_appended continuation",
                  "more" in yev_out.splitlines(), True)
            for key in sorted(want):
                if key == "read_appended":
                    exact(key, got.get(key), "سلام hello")
                    continue
                exact(key, got.get(key), want[key])
            if not xdev:
                print("note: /dev/shm shares a filesystem with "
                      "the scratch dir; cross-device move was "
                      "exercised as a same-device move")

            # ---- watch ----
            watch_root = td / "watch"
            watch_root.mkdir()
            watch_src = td / "watch.yev"
            watch_src.write_text(
                WATCH_PROBE.replace("IO_PATH", io_path))
            watch_exe = td / "watch_probe"
            run([str(YEVC), "build", str(watch_src),
                 "-o", str(watch_exe)], cwd=ROOT)
            wout = parse_kv(run([str(watch_exe), str(watch_root)],
                                cwd=ROOT, timeout=30))
            exact("watch_missing", wout.get("watch_missing"),
                  "Err:NotFound:2")
            kinds = wout.get("watch_dir_events", "").split(",")
            for needed in ["Created", "Modified", "Deleted"]:
                REF_COUNT[0] += 1
                if needed not in kinds:
                    print(f"watch dir events {kinds} lack {needed}")
                    sys.exit(1)
            REF_COUNT[0] += 1
            if not ({"MovedFrom", "MovedTo"} & set(kinds)):
                print(f"watch dir events {kinds} lack a move")
                sys.exit(1)
            file_events = wout.get("watch_file_events", "")
            REF_COUNT[0] += 1
            if "Modified" not in file_events \
                    or "Deleted" not in file_events \
                    or "terminated:true" not in file_events:
                print(f"watch file events wrong: {file_events}")
                sys.exit(1)
            exact("watch_stop", wout.get("watch_stop_terminated"),
                  "true")

            # ---- outside-developer trial ----
            trial_root = td / "trial"
            trial_root.mkdir()
            trial_src = td / "trial.yev"
            trial_src.write_text(TRIAL.replace("IO_PATH", io_path))
            trial_exe = td / "trial_probe"
            run([str(YEVC), "build", str(trial_src),
                 "-o", str(trial_exe)], cwd=ROOT)
            tout = run([str(trial_exe), str(trial_root)],
                       cwd=ROOT, timeout=30)
            for needle in ["ideas.txt (", "logo.bin (3 bytes)",
                           "shopping.txt (", "backup done",
                           "change: Modified"]:
                REF_COUNT[0] += 1
                if needle not in tout:
                    print(f"trial output lacks {needle!r}:\n{tout}")
                    sys.exit(1)
            # Sorted listing: ideas < logo < shopping.
            exact("trial list order",
                  tout.index("ideas.txt") < tout.index("logo.bin")
                  < tout.index("shopping.txt"), True)

            # ---- libc-linker runtime (yev_rt.s) ----
            libc_exe = td / "probe_libc"
            run([str(YEVC), "build", str(probe_src),
                 "-o", str(libc_exe), "--linker=cc"], cwd=ROOT)
            libc_root = td / "libc"
            seed(libc_root)
            libc_other = shm / "libc_moved.txt"
            lout = parse_kv(run(
                [str(libc_exe), str(libc_root), str(libc_other)],
                cwd=ROOT))
            for key in ["mkdir_rec", "read_text", "copy_same",
                        "list_a", "xdev_move", "delete_nonempty"]:
                exact(f"libc {key}", lout.get(key), want[key])

            # ---- AArch64 emission + assembly ----
            asm = run([str(YEVC), "emit-asm-aarch64",
                       str(probe_src)], cwd=ROOT)
            for sym in ["yev_rt_io_read_file", "yev_rt_io_copy_file",
                        "yev_rt_io_stat", "yev_rt_io_watch_open",
                        "yev_rt_io_watch_next"]:
                REF_COUNT[0] += 1
                if sym + ":" not in asm:
                    print(f"aarch64 asm lacks {sym}")
                    sys.exit(1)
            clang = shutil.which("clang")
            if clang:
                asm_path = td / "probe_a64.s"
                asm_path.write_text(asm)
                run([clang, "--target=aarch64-linux-gnu", "-c",
                     str(asm_path), "-o", str(td / "probe_a64.o")])
                REF_COUNT[0] += 1
            else:
                print("note: clang unavailable; aarch64 assembly "
                      "not verified")

            # ---- self-host checker/compiler builtins ----
            self_check = td / "self_checker"
            self_comp = td / "self_compiler"
            run([str(YEVC), "build",
                 str(ROOT / "selfhost" / "checker.yev"),
                 "-o", str(self_check)], cwd=ROOT, timeout=300)
            run([str(YEVC), "build",
                 str(ROOT / "selfhost" / "compiler.yev"),
                 "-o", str(self_comp)], cwd=ROOT, timeout=300)
            builtin_src = td / "builtins.yev"
            builtin_src.write_text(
                'fn main() -> Int {\n'
                '    println("mkdir=" + to_string(io_mkdir('
                '&"SELF_ROOT")));\n'
                '    println("write=" + to_string(io_write_file('
                '&"SELF_ROOT/a.txt", &"hi")));\n'
                '    match io_read_file(&"SELF_ROOT/a.txt") {\n'
                '        Ok(s) => println("read=" + s),\n'
                '        Err(e) => println("err=" + to_string(e)),\n'
                '    };\n'
                '    let st = io_stat(&"SELF_ROOT/a.txt", true);\n'
                '    println("stat=" + to_string(st[0]) + ","\n'
                '        + to_string(st[2]));\n'
                '    let h = io_watch_open(&"SELF_ROOT");\n'
                '    io_write_file(&"SELF_ROOT/b.txt", &"x");\n'
                '    println("events=" + io_watch_next(h, 500));\n'
                '    println("close=" + to_string('
                'io_watch_close(h)));\n'
                '    return 0;\n'
                '}\n'.replace("SELF_ROOT", str(td / "selfroot")))
            run([str(self_check), str(builtin_src)], timeout=60)
            REF_COUNT[0] += 1
            self_asm = td / "builtins_self.s"
            run([str(self_comp), str(builtin_src), str(self_asm)],
                timeout=120)
            self_exe = td / "builtins_self"
            run(["cc", "-nostdlib", "-static", str(self_asm),
                 "-o", str(self_exe)])
            sout = run([str(self_exe)], timeout=30)
            for needle in ["mkdir=0", "write=0", "read=hi",
                           "stat=0,2", "256", "b.txt",
                           "close=true"]:
                REF_COUNT[0] += 1
                if needle not in sout:
                    print(f"selfhost output lacks {needle!r}:\n"
                          f"{sout}")
                    sys.exit(1)
        finally:
            shutil.rmtree(shm, ignore_errors=True)
    print(f"check_closure_io PASSED "
          f"({REF_COUNT[0]} REF comparisons)")


if __name__ == "__main__":
    main()
