#!/usr/bin/env python3
"""Closure batch 25 track A check: live -shm wal-index
maintenance beside a concurrent foreign SQLite connection.

Every scenario drives the outside-trial example
(examples/closure25_a.yev) as a separate process against a
real Python sqlite3 WAL database whose connection stays
open across the YEV operation:

1. commit beside a live reader snapshot (snapshot intact,
   fresh read sees the YEV row);
2. commit refused by name while a foreign writer holds
   the WAL write lock, then succeeds after it releases;
3. PASSIVE/FULL/RESTART/TRUNCATE checkpoint beside a
   reader holding an older snapshot (partial copy, busy
   reporting), then TRUNCATE once the reader closes;
4. RESTART beside an idle foreign connection, then more
   YEV commits it can read;
5. YEV creates the -shm itself when none exists;
6. garbage (stale-invalid) and behind-the-WAL indexes are
   rebuilt/extended in the commit path;
7. a WAL spanning two wal-index regions (>4062 frames);
8. foreign checkpoint, then YEV append (fresh WAL
   generation reset);
9. journal-mode change refused beside a live connection;
10. the fd builtins underneath (io_open_rw/io_pread/
    io_pwrite/io_lock_range/io_unlock_range/io_fsync_fd/
    io_ftruncate/io_close_fd) incl. lock contention with
    a Python fcntl holder.
"""
import fcntl
import shutil
import os
import sqlite3
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _tmp_parent():
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = os.path.join(ROOT, "target", "release", "yevc")
if not os.path.exists(YEVC):
    YEVC = os.path.expanduser("~/workspace/yev/target/release/yevc")
CHECKS = 0


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if not cond:
        raise AssertionError(f"check failed: {label} {detail}")
    print(f"  ok {CHECKS}: {label}")


def run_yev(db, *args):
    r = subprocess.run(
        [YEVC, "run",
         os.path.join(ROOT, "examples", "closure25_a.yev"),
         "--", db, *args],
        capture_output=True, text=True)
    out = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return r.returncode, out, r.stdout + r.stderr


def make_wal_db(path, rows, page_size=None):
    conn = sqlite3.connect(path)
    conn.isolation_level = None
    if page_size:
        conn.execute(f"PRAGMA page_size={page_size}")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA wal_autocheckpoint=0")
    conn.execute("CREATE TABLE t(v)")
    conn.execute("BEGIN")
    conn.executemany("INSERT INTO t VALUES (?)",
                     [(r,) for r in rows])
    conn.execute("COMMIT")
    return conn


def values(conn):
    return [r[0] for r in
            conn.execute("SELECT v FROM t ORDER BY rowid")]


def integrity(conn, label):
    check(conn.execute("PRAGMA integrity_check").fetchone()
          == ("ok",), f"integrity {label}")


def main():
    with tempfile.TemporaryDirectory(dir=_tmp_parent()) as td:
        # --- 1. commit beside a live reader snapshot ---
        db = os.path.join(td, "live.db")
        writer = make_wal_db(db, ["a", "b"])
        reader = sqlite3.connect(db)
        reader.isolation_level = None
        reader.execute("BEGIN")
        check(reader.execute(
            "SELECT count(*) FROM t").fetchone() == (2,),
            "reader snapshot before")
        rc, out, raw = run_yev(db, "insert", "c")
        check(rc == 0 and out.get("insert_ok") == "true",
              "yev commit beside live reader", raw)
        check(reader.execute(
            "SELECT count(*) FROM t").fetchone() == (2,),
            "reader snapshot undisturbed")
        reader.execute("ROLLBACK")
        reader.execute("BEGIN")
        check(values(reader) == ["a", "b", "c"],
              "fresh reader sees yev row", values(reader))
        reader.execute("ROLLBACK")
        integrity(reader, "live reader")
        reader.close()
        writer.close()

        # --- 2. foreign writer holds the write lock ---
        db = os.path.join(td, "writer.db")
        writer = make_wal_db(db, ["a"])
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("INSERT INTO t VALUES ('uncommitted')")
        rc, out, raw = run_yev(db, "insert", "yev")
        check(rc != 0 and out.get("insert_ok") == "false"
              and "-shm" in out.get("error", ""),
              "yev commit refused beside foreign writer", raw)
        writer.execute("ROLLBACK")
        rc, out, raw = run_yev(db, "insert", "yev")
        check(rc == 0 and out.get("insert_ok") == "true",
              "yev commit after writer releases", raw)
        check(values(writer) == ["a", "yev"],
              "writer sees yev row", values(writer))
        integrity(writer, "writer lock")
        writer.close()

        # --- 3. checkpoints beside an older snapshot ---
        db = os.path.join(td, "ckpt.db")
        writer = make_wal_db(db, ["a", "b"])
        reader = sqlite3.connect(db)
        reader.isolation_level = None
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM t").fetchone()
        rc, out, raw = run_yev(db, "insert", "c")
        check(out.get("insert_ok") == "true",
              "ckpt setup insert", raw)
        rc, out, raw = run_yev(db, "checkpoint", "PASSIVE")
        check(out.get("busy") == "0"
              and int(out["checkpointed"])
              < int(out["log_frames"]),
              "passive checkpoints to read mark", raw)
        passive_done = int(out["checkpointed"])
        rc, out, raw = run_yev(db, "checkpoint", "FULL")
        check(out.get("busy") == "1"
              and int(out["checkpointed"]) == passive_done,
              "full reports busy behind reader", raw)
        rc, out, raw = run_yev(db, "checkpoint", "RESTART")
        check(out.get("busy") == "1",
              "restart reports busy with reader", raw)
        rc, out, raw = run_yev(db, "checkpoint", "TRUNCATE")
        check(out.get("busy") == "1",
              "truncate reports busy behind reader", raw)
        check(reader.execute(
            "SELECT count(*) FROM t").fetchone() == (2,),
            "reader snapshot intact after checkpoints")
        reader.execute("ROLLBACK")
        reader.close()
        rc, out, raw = run_yev(db, "checkpoint", "TRUNCATE")
        check(out.get("busy") == "0"
              and out.get("log_frames") == "0",
              "truncate after reader closes", raw)
        check(os.path.getsize(db + "-wal") == 0,
              "wal truncated to zero")
        check(values(writer) == ["a", "b", "c"],
              "writer sees all rows after truncate",
              values(writer))
        integrity(writer, "checkpoint modes")
        writer.close()

        # --- 4. restart beside an idle connection ---
        db = os.path.join(td, "restart.db")
        writer = make_wal_db(db, ["a"])
        rc, out, raw = run_yev(db, "insert", "b")
        check(out.get("insert_ok") == "true",
              "restart setup insert", raw)
        rc, out, raw = run_yev(db, "checkpoint", "RESTART")
        check(out.get("busy") == "0"
              and out.get("frames") == "0",
              "restart beside idle connection", raw)
        rc, out, raw = run_yev(db, "insert", "c")
        check(out.get("insert_ok") == "true",
              "insert after restart", raw)
        check(values(writer) == ["a", "b", "c"],
              "idle connection reads across restart",
              values(writer))
        integrity(writer, "restart")
        writer.close()

        # --- 5. YEV creates the -shm itself ---
        db = os.path.join(td, "create.db")
        conn = make_wal_db(db, ["a"])
        conn.close()  # checkpoints; -wal/-shm removed
        check(not os.path.exists(db + "-shm"),
              "no shm before yev commit")
        rc, out, raw = run_yev(db, "insert", "b")
        check(out.get("insert_ok") == "true",
              "yev commit creates wal+shm", raw)
        check(os.path.exists(db + "-shm")
              and os.path.getsize(db + "-shm") == 32768,
              "yev created one-region shm")
        rc, out, raw = run_yev(db, "info")
        check(out.get("classification") == "current"
              and int(out["mx_frame"]) >= 1
              and len(out["read_marks"].split(",")) == 6,
              "yev-built index classifies current", raw)
        reader = sqlite3.connect(db)
        reader.isolation_level = None
        reader.execute("BEGIN")
        check(values(reader) == ["a", "b"],
              "sqlite reads yev-built index", values(reader))
        rc, out, raw = run_yev(db, "insert", "c")
        check(out.get("insert_ok") == "true",
              "yev commit beside reader of own index", raw)
        check(values(reader) == ["a", "b"],
              "snapshot held on yev-built index")
        reader.execute("ROLLBACK")
        check(values(reader) == ["a", "b", "c"],
              "fresh read on yev-built index")
        integrity(reader, "yev-built index")
        reader.close()

        # --- 6a. garbage index rebuilt in commit path ---
        db = os.path.join(td, "garbage.db")
        conn = make_wal_db(db, ["a", "b"])
        wal_bytes = open(db + "-wal", "rb").read()
        conn.close()
        open(db + "-wal", "wb").write(wal_bytes)
        open(db + "-shm", "wb").write(b"\xde\xad\xbe\xef" * 64)
        rc, out, raw = run_yev(db, "insert", "c")
        check(out.get("insert_ok") == "true",
              "commit rebuilds garbage index", raw)
        conn = sqlite3.connect(db)
        check(values(conn) == ["a", "b", "c"],
              "rows after garbage rebuild", values(conn))
        integrity(conn, "garbage rebuild")
        conn.close()

        # --- 6b. index behind the WAL is extended ---
        db = os.path.join(td, "behind.db")
        conn = make_wal_db(db, ["a"])
        shm_old = open(db + "-shm", "rb").read()
        conn.execute("BEGIN")
        conn.execute("INSERT INTO t VALUES ('b')")
        conn.execute("COMMIT")
        wal_new = open(db + "-wal", "rb").read()
        conn.close()
        open(db + "-wal", "wb").write(wal_new)
        open(db + "-shm", "wb").write(shm_old)
        rc, out, raw = run_yev(db, "insert", "c")
        check(out.get("insert_ok") == "true",
              "commit extends behind index", raw)
        conn = sqlite3.connect(db)
        check(values(conn) == ["a", "b", "c"],
              "rows after behind extension", values(conn))
        integrity(conn, "behind extension")
        conn.close()

        # --- 7. two wal-index regions ---
        db = os.path.join(td, "regions.db")
        writer = make_wal_db(db, [], page_size=512)
        writer.execute("BEGIN")
        writer.executemany(
            "INSERT INTO t VALUES (zeroblob(400))",
            [() for _ in range(5000)])
        writer.execute("COMMIT")
        check(os.path.getsize(db + "-shm") >= 65536,
              "two-region shm from sqlite")
        reader = sqlite3.connect(db)
        reader.isolation_level = None
        reader.execute("BEGIN")
        check(reader.execute(
            "SELECT count(*) FROM t").fetchone() == (5000,),
            "region reader snapshot")
        rc, out, raw = run_yev(db, "insert", "tail")
        check(out.get("insert_ok") == "true",
              "yev commit in second region", raw)
        check(reader.execute(
            "SELECT count(*) FROM t").fetchone() == (5000,),
            "region snapshot undisturbed")
        reader.execute("ROLLBACK")
        check(reader.execute(
            "SELECT count(*) FROM t").fetchone() == (5001,),
            "fresh read across regions")
        check(reader.execute(
            "SELECT v FROM t WHERE v='tail'").fetchone()
            == ("tail",), "tail row readable")
        integrity(reader, "regions")
        reader.close()
        writer.close()

        # --- 8. foreign checkpoint, then YEV append ---
        db = os.path.join(td, "foreign_ckpt.db")
        writer = make_wal_db(db, ["a"])
        rc, out, raw = run_yev(db, "insert", "b")
        check(out.get("insert_ok") == "true",
              "foreign-ckpt setup insert", raw)
        seq_before = struct.unpack(
            ">I", open(db + "-wal", "rb").read()[12:16])[0]
        ckpt = writer.execute(
            "PRAGMA wal_checkpoint(PASSIVE)").fetchone()
        check(ckpt[0] == 0 and ckpt[1] == ckpt[2],
              "foreign passive checkpoint", ckpt)
        rc, out, raw = run_yev(db, "insert", "c")
        check(out.get("insert_ok") == "true",
              "yev append after foreign checkpoint", raw)
        seq_after = struct.unpack(
            ">I", open(db + "-wal", "rb").read()[12:16])[0]
        check(seq_after == seq_before + 1,
              "fresh wal generation after checkpoint",
              f"{seq_before} -> {seq_after}")
        check(values(writer) == ["a", "b", "c"],
              "writer reads across generation reset",
              values(writer))
        integrity(writer, "foreign checkpoint")
        writer.close()

        # --- 9. journal mode beside a live connection ---
        db = os.path.join(td, "journal.db")
        writer = make_wal_db(db, ["a"])
        rc, out, raw = run_yev(db, "journal", "delete")
        check(out.get("journal_ok") == "false"
              and "-shm" in out.get("error", ""),
              "journal change refused beside live conn", raw)
        writer.close()
        rc, out, raw = run_yev(db, "journal", "delete")
        check(out.get("journal_ok") == "true",
              "journal change after conn closes", raw)
        conn = sqlite3.connect(db)
        check(conn.execute("PRAGMA journal_mode").fetchone()
              == ("delete",), "journal mode is delete")
        check(values(conn) == ["a"], "rows kept in delete mode")
        conn.close()

        # --- 10. fd builtins + lock contention ---
        fd_src = os.path.join(td, "fd.yev")
        with open(fd_src, "w") as f:
            f.write("""
fn main() -> Int {
    let fd = io_open_rw(&"fd.bin", true);
    println("fd_ok=" + to_string(fd >= 0));
    println("pwrite=" + to_string(io_pwrite(fd, 4, &"hello")));
    println("ftruncate=" + to_string(io_ftruncate(fd, 16)));
    match io_pread(fd, 0, 16) {
        Ok(s) => {
            println("pread_len=" + to_string(s.len()));
            println("pread_byte=" + to_string(s.byte_at(4)));
        },
        Err(e) => { println("pread_err=" + to_string(e)); }
    };
    println("lock=" + to_string(io_lock_range(fd, 120, 1, true)));
    println("unlock=" + to_string(io_unlock_range(fd, 120, 1)));
    println("fsync=" + to_string(io_fsync_fd(fd)));
    println("close=" + to_string(io_close_fd(fd)));
    println("bad_fd=" + to_string(io_pwrite(0 - 1, 0, &"x")));
    return 0;
}
""")
        lock_path = os.path.join(td, "fd.bin")
        holder = open(lock_path, "w+b")
        fcntl.lockf(holder, fcntl.LOCK_EX | fcntl.LOCK_NB,
                    1, 120, os.SEEK_SET)
        r = subprocess.run([YEVC, "run", fd_src],
                           capture_output=True, text=True, cwd=td)
        out = dict(line.split("=", 1) for line in
                   r.stdout.splitlines() if "=" in line)
        check(out.get("fd_ok") == "true", "io_open_rw", r.stdout)
        check(out.get("pwrite") == "0", "io_pwrite", r.stdout)
        check(out.get("ftruncate") == "0", "io_ftruncate")
        check(out.get("pread_len") == "16"
              and out.get("pread_byte") == "104", "io_pread")
        check(out.get("lock") in ("11", "13"),
              "io_lock_range contends with fcntl holder",
              r.stdout)
        fcntl.lockf(holder, fcntl.LOCK_UN, 1, 120, os.SEEK_SET)
        holder.close()
        r = subprocess.run([YEVC, "run", fd_src],
                           capture_output=True, text=True, cwd=td)
        out = dict(line.split("=", 1) for line in
                   r.stdout.splitlines() if "=" in line)
        check(out.get("lock") == "0", "io_lock_range free")
        check(out.get("unlock") == "0", "io_unlock_range")
        check(out.get("fsync") == "0", "io_fsync_fd")
        check(out.get("close") == "0", "io_close_fd")
        check(out.get("bad_fd") == "22", "io_pwrite bad fd EINVAL")
        # AArch64 runtime carries the same symbols and
        # assembles (device execution is deferred proof).
        r = subprocess.run(
            [YEVC, "emit-asm-aarch64", fd_src],
            capture_output=True, text=True, cwd=td)
        check(r.returncode == 0
              and "yev_rt_io_lock_range:" in r.stdout
              and "yev_rt_io_pwrite:" in r.stdout,
              "aarch64 fd builtin symbols", r.stderr)
        clang = shutil.which("clang")
        if clang:
            asm_path = os.path.join(td, "fd_a64.s")
            with open(asm_path, "w") as f:
                f.write(r.stdout)
            r = subprocess.run(
                [clang, "--target=aarch64-linux-gnu", "-c",
                 asm_path, "-o", os.path.join(td, "fd_a64.o")],
                capture_output=True, text=True)
            check(r.returncode == 0, "aarch64 asm assembles",
                  r.stderr)

    print(f"check_closure25_a: {CHECKS}/{CHECKS} passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
