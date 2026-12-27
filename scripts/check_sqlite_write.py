#!/usr/bin/env python3
"""SQLite writer check (std/sqlite_write.yev).

Builds the YEV test driver, runs every scenario, and verifies
each produced file EXTERNALLY with Python's sqlite3 module:
integrity_check, exact rows/typeof, schema SQL, index usage,
page/freelist counts, header fields, transaction visibility,
rollback byte-identity, rollback-journal crash recovery (by
SQLite itself and by YEV), modification of a Python-written
database, drop/vacuum, YEV-reader read-back, WAL mode in
both directions (YEV writes WAL Python reads/checkpoints and
vice versa, torn/uncommitted WAL tails, reader snapshot
isolation, journal-mode switching), CHECK / FOREIGN KEY
enforcement (incl. cascade/set-null/set-default/restrict,
deferred, composite, self-referencing) and trigger firing
(BEFORE/AFTER, UPDATE OF, WHEN, RAISE
ABORT/FAIL/IGNORE/ROLLBACK, recursive on/off), plus the SQL
expression evaluator checked against SQLite itself.

Usage: python3 scripts/check_sqlite_write.py   (from repo root)
Uses ./target/debug/yevc; builds it with cargo if missing.
Set YEVC to override.
"""
import hashlib
import math
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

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


YEVC = Path(os.environ.get(
    "YEVC", str(ROOT / "target" / "debug" / "yevc")))
DRIVER = ROOT / "tests" / "sqlite_write" / "sqlite_write_test.yev"

failures = []
py_checks = 0
yev_checks = 0


def check(name, cond, detail=""):
    global py_checks
    py_checks += 1
    if cond:
        print(f"ok: {name}")
    else:
        failures.append(name)
        print(f"FAIL: {name} {detail}")


def ensure_yevc():
    if YEVC.exists():
        return True
    cargo = shutil.which("cargo") or str(
        Path.home() / ".cargo" / "bin" / "cargo")
    print(f"yevc missing; building with {cargo}")
    r = subprocess.run([cargo, "build"], cwd=ROOT, timeout=900)
    return r.returncode == 0 and YEVC.exists()


def run_scenario(exe, scenario, path=None, timeout=180):
    global yev_checks
    args = [str(exe), scenario]
    if path is not None:
        args.append(str(path))
    r = subprocess.run(args, capture_output=True, text=True,
                       timeout=timeout)
    print(r.stdout, end="")
    if r.stderr:
        print(r.stderr, end="", file=sys.stderr)
    check(f"scenario {scenario} exit 0", r.returncode == 0,
          f"exit={r.returncode}")
    for line in r.stdout.splitlines():
        if " checks=" in line and " failures=" in line:
            yev_checks += int(
                line.split(" checks=")[1].split()[0])
            check(f"scenario {scenario} zero failures",
                  line.rstrip().endswith("failures=0"), line)
    return r.stdout


def integrity(conn, label):
    rows = conn.execute("PRAGMA integrity_check").fetchall()
    check(f"{label} integrity_check ok", rows == [("ok",)],
          str(rows))
    rows = conn.execute("PRAGMA foreign_key_check").fetchall()
    check(f"{label} foreign_key_check empty", rows == [],
          str(rows))


def header_fields(path):
    data = Path(path).read_bytes()
    u16 = lambda at: struct.unpack(">H", data[at:at + 2])[0]
    u32 = lambda at: struct.unpack(">I", data[at:at + 4])[0]
    return {
        "magic": data[:16],
        "page_size": u16(16) if u16(16) != 1 else 65536,
        "write_version": data[18],
        "read_version": data[19],
        "reserved": data[20],
        "change_counter": u32(24),
        "db_pages": u32(28),
        "freelist_trunk": u32(32),
        "freelist_count": u32(36),
        "schema_cookie": u32(40),
        "schema_format": u32(44),
        "encoding": u32(56),
        "user_version": u32(60),
        "application_id": u32(68),
        "version_valid_for": u32(92),
        "writer_version": u32(96),
        "size": len(data),
    }


def check_header(path, label, page_size, wal=False):
    h = header_fields(path)
    check(f"{label} header magic",
          h["magic"] == b"SQLite format 3\x00", repr(h["magic"]))
    check(f"{label} header page_size",
          h["page_size"] == page_size, str(h))
    want_version = 2 if wal else 1
    check(f"{label} header read/write versions "
          f"{want_version} ({'wal' if wal else 'rollback'})",
          h["write_version"] == want_version
          and h["read_version"] == want_version)
    check(f"{label} header schema format 4, utf-8",
          h["schema_format"] == 4 and h["encoding"] == 1)
    check(f"{label} header db size matches file",
          h["db_pages"] * h["page_size"] == h["size"], str(h))
    check(f"{label} header change counter == version-valid-for",
          h["change_counter"] == h["version_valid_for"]
          and h["change_counter"] > 0)
    check(f"{label} header writer version is YEV's own",
          h["writer_version"] == 1000000)
    return h


def printed_int(out, key):
    for line in out.splitlines():
        if line.startswith(key + " "):
            return int(line.split()[1])
    return None


def main() -> int:
    if not ensure_yevc():
        print("yevc not available and cargo build failed")
        return 2
    print(f"python sqlite3 library: {sqlite3.sqlite_version}")
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as tmp:
        tmp = Path(tmp)
        exe = tmp / "sqlite_write_test"
        r = subprocess.run(
            [str(YEVC), "build", str(DRIVER), "-o", str(exe)],
            capture_output=True, text=True, timeout=300)
        check("build sqlite_write_test.yev", r.returncode == 0,
              (r.stdout + r.stderr)[:2000])
        if r.returncode != 0:
            return 1

        run_scenario(exe, "unit")

        # ---- basic ----
        basic = tmp / "basic.db"
        out = run_scenario(exe, "basic", basic)
        check("basic unique error message",
              "unique_error UNIQUE constraint failed: users.name"
              in out, out)
        check("basic notnull error message",
              "notnull_error NOT NULL constraint failed: "
              "users.name" in out, out)
        h = check_header(basic, "basic", 512)
        check("basic header user_version/application_id",
              h["user_version"] == 7
              and h["application_id"] == 12345, str(h))
        conn = sqlite3.connect(basic)
        integrity(conn, "basic")
        rows = conn.execute(
            "SELECT id,name,score,data,note,age FROM users "
            "ORDER BY id").fetchall()
        check("basic users rows exact", rows == [
            (1, "alice", 2.5, b"xy", "first", 30),
            (2, "bob", 4.25, None, "hi", 41)], str(rows))
        check("basic sqlite_sequence",
              conn.execute("SELECT name,seq FROM "
                           "sqlite_sequence").fetchall()
              == [("users", 11)])
        check("basic pragmas user_version/application_id",
              conn.execute("PRAGMA user_version").fetchone()
              == (7,)
              and conn.execute(
                  "PRAGMA application_id").fetchone()
              == (12345,))
        schema = conn.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_schema "
            "ORDER BY rowid").fetchall()
        names = [(t, n) for t, n, _, _ in schema]
        check("basic schema objects", names == [
            ("table", "users"),
            ("index", "sqlite_autoindex_users_1"),
            ("table", "sqlite_sequence"),
            ("index", "idx_users_score")], str(schema))
        check("basic users sql has AUTOINCREMENT/NOT NULL/"
              "UNIQUE/DEFAULT",
              "AUTOINCREMENT" in schema[0][3]
              and "NOT NULL" in schema[0][3]
              and "UNIQUE" in schema[0][3]
              and "DEFAULT 'hi'" in schema[0][3]
              and "DEFAULT 18" in schema[0][3], schema[0][3])
        info = conn.execute("PRAGMA table_info(users)").fetchall()
        check("basic table_info pk/notnull",
              info[0][5] == 1 and info[1][3] == 1, str(info))
        plan = conn.execute(
            "EXPLAIN QUERY PLAN SELECT * FROM users "
            "WHERE score=2.5").fetchall()
        check("basic index used by SQLite planner",
              any("USING INDEX idx_users_score" in str(p)
                  for p in plan), str(plan))
        # SQLite itself can keep writing the YEV file.
        conn.execute("INSERT INTO users(name) VALUES ('frank')")
        conn.commit()
        check("basic SQLite continues autoincrement at 12",
              conn.execute("SELECT id FROM users WHERE "
                           "name='frank'").fetchone() == (12,))
        conn.close()

        # YEV reader reads back the YEV-written file.
        out = run_scenario(exe, "reader_back", basic)
        for marker in ["reader_page_size 512",
                       "reader_schema_entries 4",
                       "reader_users_rows 3",
                       "reader_first_name alice"]:
            check(f"reader_back marker {marker!r}",
                  marker in out, out)

        # ---- types / affinity / extremes ----
        types = tmp / "types.db"
        run_scenario(exe, "types", types)
        check_header(types, "types", 1024)
        conn = sqlite3.connect(types)
        integrity(conn, "types")
        typed = conn.execute(
            "SELECT typeof(a),a,typeof(b),b,typeof(c),c,"
            "typeof(d),d,typeof(e),e,typeof(f),f "
            "FROM vals ORDER BY rowid").fetchall()
        expected = [
            ("integer", 123, "text", "123", "real", 123.0,
             "integer", 123, "text", "123", "text", "123"),
            ("integer", 2, "text", "2.0", "real", 2.0,
             "integer", 2, "real", 2.0, "real", 2.0),
            ("integer", 300000, "text", "42", "text", "42x",
             "real", 3.5, "text", "x", "null", None),
            ("real", 5.5, "text", "5", "real", 5.5,
             "integer", 7, "blob", b"\x01", "real", 1.0e30),
            ("integer", 42, "text", "0.1", "real", 42.0,
             "real", float(2 ** 63), "integer", 7,
             "text", "inf"),
        ]
        check("types affinity rows exact (typeof+value)",
              typed == expected, str(typed))
        ext = conn.execute(
            "SELECT i,r,t,b FROM ext ORDER BY id").fetchall()
        check("types ext row count", len(ext) == 28,
              str(len(ext)))
        ints = [-9223372036854775808, 9223372036854775807, -1,
                0, 1, 127, 128, -129, 32767, 32768, 8388607,
                8388608, 2147483647, 2147483648,
                140737488355327, 140737488355328]
        check("types extreme ints exact",
              [row[0] for row in ext[:16]] == ints, str(ext[:16]))
        reals = [row[1] for row in ext[16:24]]
        check("types extreme reals exact",
              reals[0] == 0.1 and reals[1] == 0.0
              and math.isinf(reals[2]) and reals[2] > 0
              and math.isinf(reals[3]) and reals[3] < 0
              and reals[4] == 1.0e300
              and reals[5] == 5.0e-324 and reals[5] > 0
              and reals[6] == 2.5
              and reals[7] == -123456789.123456789, str(reals))
        check("types NaN stored as NULL", ext[24][1] is None)
        check("types arabic text + all-bytes blob",
              ext[25][2] == "مرحبا بالعالم"
              and ext[25][3] == bytes(range(256)))
        check("types embedded-NUL text + empty blob",
              ext[26][2] == "a\x00b" and ext[26][3] == b"")
        check("types empty text", ext[27][2] == "")
        conn.close()

        # ---- schema variants ----
        variants = tmp / "variants.db"
        out = run_scenario(exe, "schema_variants", variants)
        check("variants nocase error",
              "nocase_error UNIQUE constraint failed: "
              "people.name" in out, out)
        conn = sqlite3.connect(variants)
        integrity(conn, "variants")
        check("variants composite pk rows",
              conn.execute("SELECT a,b,c,d FROM comp "
                           "ORDER BY d").fetchall() == [
                  ("a1", "b1", "c1", 1),
                  (None, None, None, 4),
                  (None, None, None, 5)])
        auto = conn.execute(
            "SELECT name FROM sqlite_schema WHERE "
            "tbl_name='comp' AND sql IS NULL ORDER BY name"
        ).fetchall()
        check("variants comp autoindexes",
              auto == [("sqlite_autoindex_comp_1",),
                       ("sqlite_autoindex_comp_2",)], str(auto))
        check("variants autoindex_2 is (b,c)",
              [r[2] for r in conn.execute(
                  "PRAGMA index_info("
                  "sqlite_autoindex_comp_2)")] == ["b", "c"])
        check("variants text pk row",
              conn.execute("SELECT k,v FROM kv").fetchall()
              == [("x", "1")])
        check("variants people count",
              conn.execute("SELECT count(*) FROM people")
              .fetchone() == (11,))
        xinfo = conn.execute(
            "PRAGMA index_xinfo(idx_people_city_age)").fetchall()
        check("variants multi-col index (city ASC, age DESC)",
              [(r[2], r[3]) for r in xinfo if r[1] >= 0]
              == [("city", 0), ("age", 1)], str(xinfo))
        plan = conn.execute(
            "EXPLAIN QUERY PLAN SELECT * FROM people "
            "INDEXED BY idx_people_name "
            "WHERE name='ALICE' COLLATE NOCASE").fetchall()
        check("variants nocase unique index usable",
              any("idx_people_name" in str(p) for p in plan)
              and conn.execute(
                  "SELECT name FROM people "
                  "INDEXED BY idx_people_name "
                  "WHERE name='ALICE' COLLATE NOCASE").fetchall()
              == [("Alice",)], str(plan))
        check("variants nulls-first index absent",
              conn.execute("SELECT count(*) FROM sqlite_schema "
                           "WHERE name='idx_nulls_first'")
              .fetchone() == (0,))
        check("variants weird identifiers",
              conn.execute('SELECT "select","with""quote" '
                           'FROM "my table"').fetchall()
              == [("v", 3)])
        check("variants negative/auto rowid sequence",
              conn.execute("SELECT rowid,x FROM neg").fetchall()
              == [(1, "fresh")])
        check("variants literal defaults of each kind",
              conn.execute("SELECT a,b,c FROM defaults_t")
              .fetchall() == [(b"\x00\xff", -1.5, "it's")])
        conn.close()

        # ---- errors ----
        errors = tmp / "errors.db"
        out = run_scenario(exe, "errors", errors)
        for marker in ["missing_error no such table: missing",
                       "arity_error table t has 2 columns but "
                       "1 values were supplied",
                       "autoindex_error index associated with "
                       "UNIQUE or PRIMARY KEY constraint "
                       "cannot be dropped"]:
            check(f"errors marker {marker[:24]!r}",
                  marker in out, out)
        conn = sqlite3.connect(errors)
        integrity(conn, "errors")
        check("errors insert_many left t empty",
              conn.execute("SELECT count(*) FROM t").fetchone()
              == (0,))
        conn.close()

        # ---- big: splits, overflow, freelist reuse ----
        big = tmp / "big.db"
        out = run_scenario(exe, "big", big)
        pages_2000 = printed_int(out, "pages_after_2000")
        free_overflow = printed_int(
            out, "freelist_after_overflow_ops")
        pages_delete = printed_int(out, "pages_after_delete")
        free_delete = printed_int(out, "freelist_after_delete")
        pages_reinsert = printed_int(out, "pages_after_reinsert")
        free_reinsert = printed_int(
            out, "freelist_after_reinsert")
        check("big multi-level b-tree page count sane",
              pages_2000 is not None and pages_2000 > 100,
              str(pages_2000))
        check("big overflow delete/shrink freed pages",
              free_overflow is not None and free_overflow > 0,
              str(free_overflow))
        check("big freelist reused on reinsert (no growth)",
              pages_reinsert == pages_delete
              and free_reinsert < free_delete,
              f"pages {pages_delete}->{pages_reinsert} "
              f"free {free_delete}->{free_reinsert}")
        conn = sqlite3.connect(big)
        integrity(conn, "big")
        check("big final aggregate",
              conn.execute("SELECT count(*),sum(n),min(id),"
                           "max(id) FROM t").fetchone()
              == (2000, 6003000, 1, 2000))
        check("big page_size/freelist match YEV report",
              conn.execute("PRAGMA page_size").fetchone()
              == (512,)
              and conn.execute("PRAGMA page_count").fetchone()
              == (pages_reinsert,)
              and conn.execute("PRAGMA freelist_count")
              .fetchone() == (free_reinsert,))
        plan = conn.execute(
            "EXPLAIN QUERY PLAN SELECT * FROM t "
            "WHERE v='val-1000'").fetchall()
        check("big index used after delete/reinsert",
              any("USING INDEX idx_t_v" in str(p)
                  for p in plan), str(plan))
        check("big spot rows",
              conn.execute("SELECT v,n FROM t WHERE id IN "
                           "(1,999,1000,2000) ORDER BY id")
              .fetchall() == [("val-0001", 3),
                              ("val-0999", 2997),
                              ("val-1000", 3000),
                              ("val-2000", 6000)])
        conn.close()

        # ---- transactions / savepoints ----
        txn = tmp / "txn.db"
        shutil.copy(big, txn)
        run_scenario(exe, "txn", txn)
        conn = sqlite3.connect(txn)
        integrity(conn, "txn")
        check("txn committed savepoint outcome",
              conn.execute("SELECT id,v FROM t WHERE id>=9000")
              .fetchall() == [(9002, "keep")]
              and conn.execute("SELECT count(*) FROM t")
              .fetchone() == (2001,))
        conn.close()

        rb = tmp / "rollback.db"
        shutil.copy(big, rb)
        before = hashlib.sha256(rb.read_bytes()).hexdigest()
        run_scenario(exe, "txn_rollback_only", rb)
        after = hashlib.sha256(rb.read_bytes()).hexdigest()
        check("rollback leaves file byte-identical",
              before == after)
        conn = sqlite3.connect(rb)
        check("rollback ghost row/table absent",
              conn.execute("SELECT count(*) FROM t WHERE "
                           "id=9100").fetchone() == (0,)
              and conn.execute(
                  "SELECT count(*) FROM sqlite_schema WHERE "
                  "name='ghost_table'").fetchone() == (0,))
        conn.close()

        # ---- crash journal: SQLite recovers, YEV recovers ----
        crash = tmp / "crash.db"
        shutil.copy(txn, crash)
        run_scenario(exe, "crash_journal", crash)
        check("crash journal file present",
              Path(str(crash) + "-journal").exists())
        conn = sqlite3.connect(crash)
        integrity(conn, "crash-python-recover")
        check("crash python recovered pre-commit state",
              conn.execute("SELECT count(*) FROM t").fetchone()
              == (2001,)
              and conn.execute("SELECT count(*) FROM t WHERE "
                               "id=9200").fetchone() == (0,))
        conn.close()
        check("crash journal removed by SQLite recovery",
              not Path(str(crash) + "-journal").exists())

        crash2 = tmp / "crash2.db"
        shutil.copy(txn, crash2)
        run_scenario(exe, "crash_journal", crash2)
        out = run_scenario(exe, "recover_open", crash2)
        check("crash YEV recovered count",
              "recovered_count 2001" in out, out)
        check("crash journal removed by YEV recovery",
              not Path(str(crash2) + "-journal").exists())
        conn = sqlite3.connect(crash2)
        integrity(conn, "crash-yev-recover")
        check("crash YEV recovered pre-commit state",
              conn.execute("SELECT count(*) FROM t").fetchone()
              == (2001,))
        conn.close()

        # ---- modify a Python-written database ----
        modify = tmp / "modify.db"
        conn = sqlite3.connect(modify)
        conn.execute("PRAGMA page_size=512")
        conn.execute(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, "
            "name TEXT, score REAL, data BLOB, note TEXT)")
        conn.execute(
            "CREATE INDEX idx_users_name ON users(name)")
        rows = [(i, f"user-{i}", i * 0.5,
                 bytes([i % 256]) * 3,
                 None if i % 7 == 0 else f"note {i}")
                for i in range(1, 201)]
        conn.executemany("INSERT INTO users VALUES (?,?,?,?,?)",
                         rows)
        conn.execute(
            "INSERT INTO users VALUES (?,?,?,?,?)",
            (201, "A" + "x" * 4998 + "Z", 9.25,
             b"\x00\xff", None))
        conn.execute(
            "CREATE VIEW user_names AS SELECT id,name FROM users")
        conn.execute(
            "CREATE TABLE with_trigger (id INTEGER, v TEXT)")
        conn.execute(
            "CREATE TRIGGER trg AFTER INSERT ON with_trigger "
            "BEGIN SELECT 1; END")
        conn.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
        conn.execute(
            "CREATE TABLE with_fk (id INTEGER, "
            "pid INTEGER REFERENCES parent(id))")
        conn.execute(
            "CREATE TABLE with_check (x INTEGER CHECK (x>0))")
        conn.execute(
            "CREATE TABLE without_rowid_t (k TEXT PRIMARY KEY, "
            "v INTEGER) WITHOUT ROWID")
        conn.execute(
            "INSERT INTO without_rowid_t VALUES ('keep',7)")
        conn.execute("CREATE TABLE with_expr_index (v TEXT)")
        conn.execute(
            "CREATE INDEX idx_expr ON with_expr_index (lower(v))")
        conn.execute("INSERT INTO with_expr_index VALUES ('ABC')")
        conn.commit()
        conn.close()

        out = run_scenario(exe, "modify", modify)
        for marker in [
                "inserted_rowid 202",
                "fk_error FOREIGN KEY constraint failed",
                "check_error CHECK constraint failed: x>0",
                "wor_inserted true",
                "expr_inserted true"]:
            check(f"modify marker {marker[:28]!r}",
                  marker in out, out)
        conn = sqlite3.connect(modify)
        integrity(conn, "modify")
        check("modify users count/insert/update/delete",
              conn.execute("SELECT count(*) FROM users")
              .fetchone() == (201,)
              and conn.execute(
                  "SELECT id,name,score,data,note FROM users "
                  "WHERE name='yev-added'").fetchall()
              == [(202, "yev-added", 9.5, b"zz", None)]
              and conn.execute(
                  "SELECT score FROM users WHERE "
                  "name='user-5'").fetchone() == (55.5,)
              and conn.execute(
                  "SELECT count(*) FROM users WHERE "
                  "name='user-6'").fetchone() == (0,))
        check("modify overflow row preserved",
              conn.execute("SELECT length(name) FROM users "
                           "WHERE id=201").fetchone() == (5000,))
        check("modify new table+index",
              conn.execute("SELECT k,v FROM yev_table")
              .fetchall() == [("answer", 42)]
              and conn.execute(
                  "SELECT count(*) FROM sqlite_schema WHERE "
                  "name='idx_yev_v'").fetchone() == (1,))
        objects = {(t, n) for t, n in conn.execute(
            "SELECT type,name FROM sqlite_schema")}
        check("modify unsupported objects preserved",
              {("view", "user_names"), ("trigger", "trg"),
               ("table", "with_trigger"), ("table", "with_fk"),
               ("table", "with_check"),
               ("table", "without_rowid_t"),
               ("table", "with_expr_index"),
               ("index", "idx_expr")} <= objects, str(objects))
        check("modify trigger/fk/check tables enforced",
              conn.execute("SELECT id,v FROM with_trigger")
              .fetchall() == [(1, "x")]
              and conn.execute("SELECT id,pid FROM with_fk")
              .fetchall() == [(1, 1)]
              and conn.execute("SELECT x FROM with_check")
              .fetchall() == [(5,)]
              and conn.execute("SELECT id FROM parent")
              .fetchall() == [(1,)])
        check("modify preserved data + view works",
              conn.execute(
                  "SELECT k,v FROM without_rowid_t ORDER BY k")
              .fetchall() == [("a", 1), ("keep", 7)]
              and conn.execute(
                  "SELECT v FROM with_expr_index ORDER BY v")
              .fetchall() == [("ABC",), ("abc",)]
              and conn.execute("SELECT count(*) FROM user_names")
              .fetchone() == (201,))
        conn.close()

        # ---- drop + vacuum ----
        dv = tmp / "drop_vacuum.db"
        shutil.copy(big, dv)
        out = run_scenario(exe, "drop_vacuum", dv)
        pages_before = printed_int(out, "pages_before")
        pages_vacuum = printed_int(out, "pages_after_vacuum")
        check("vacuum shrinks file and clears freelist",
              pages_vacuum is not None
              and pages_before is not None
              and pages_vacuum < pages_before
              and printed_int(out, "freelist_after_vacuum") == 0,
              out)
        conn = sqlite3.connect(dv)
        integrity(conn, "drop_vacuum")
        check("drop_vacuum schema empty, freelist from drop",
              conn.execute("SELECT name FROM sqlite_schema")
              .fetchall() == []
              and conn.execute("PRAGMA freelist_count")
              .fetchone()[0] > 0)
        conn.close()

        # ---- WAL: Python writes, YEV opens/writes ----
        wal = tmp / "wal.db"
        conn = sqlite3.connect(wal)
        mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()
        check("wal fixture is WAL", mode == ("wal",), str(mode))
        conn.execute(
            "CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
        conn.execute("INSERT INTO t VALUES (1, 'wal-row')")
        conn.commit()
        conn.close()
        out = run_scenario(exe, "wal_refusal", wal)
        check("wal open rows marker", "wal_open_rows 1" in out,
              out)
        conn = sqlite3.connect(wal)
        integrity(conn, "wal-python-after-yev")
        check("wal db still WAL with YEV row",
              conn.execute("PRAGMA journal_mode").fetchone()
              == ("wal",)
              and conn.execute("SELECT v FROM t ORDER BY id")
              .fetchall() == [("wal-row",), ("yev-row",)])
        conn.close()

        # ---- WAL: YEV creates, Python verifies ----
        wal_create = tmp / "wal_create.db"
        out = run_scenario(exe, "wal_create", wal_create)
        frames = printed_int(out, "wal_frames_before_checkpoint")
        check("wal_create frames before checkpoint",
              frames is not None and frames > 0, out)
        check("wal_create checkpointed all frames",
              printed_int(out, "wal_checkpointed") == frames,
              out)
        check_header(wal_create, "wal_create", 512, wal=True)
        wal_file = Path(str(wal_create) + "-wal")
        check("wal_create wal truncated by close checkpoint",
              not wal_file.exists()
              or wal_file.stat().st_size == 0)
        conn = sqlite3.connect(wal_create)
        integrity(conn, "wal_create")
        check("wal_create journal_mode wal in SQLite",
              conn.execute("PRAGMA journal_mode").fetchone()
              == ("wal",))
        check("wal_create rows exact",
              conn.execute("SELECT id,v FROM t ORDER BY id")
              .fetchall() == [
                  (1, "before-wal"), (2, "in-wal-1"),
                  (3, "in-wal-2"), (4, "auto-ckpt"),
                  (5, "tail")])
        check("wal_create ghost row absent",
              conn.execute("SELECT count(*) FROM t WHERE "
                           "v='ghost'").fetchone() == (0,))
        conn.close()

        # ---- WAL: YEV commits without checkpoint, Python
        # replays the -wal file ----
        wal_nc = tmp / "wal_no_close.db"
        shutil.copy(wal_create, wal_nc)
        out = run_scenario(exe, "wal_no_close", wal_nc)
        check("wal_no_close count before",
              printed_int(out, "wal_count_before") == 5, out)
        check("wal_no_close left frames",
              (printed_int(out, "wal_frames") or 0) > 0, out)
        wal_nc_file = Path(str(wal_nc) + "-wal")
        check("wal_no_close wal file non-empty",
              wal_nc_file.exists()
              and wal_nc_file.stat().st_size > 32)
        # YEV reader (std/db.yev) replays the same WAL.
        out = run_scenario(exe, "reader_wal", wal_nc)
        check("reader_wal rows include uncheckpointed",
              printed_int(out, "reader_wal_rows") == 6, out)
        check("reader_wal frames reported",
              (printed_int(out, "reader_wal_frames") or 0) > 0,
              out)
        conn = sqlite3.connect(wal_nc)
        integrity(conn, "wal_no_close-python-replay")
        check("python replays YEV wal frames",
              conn.execute("SELECT count(*) FROM t").fetchone()
              == (6,)
              and conn.execute(
                  "SELECT v FROM t WHERE id=6").fetchone()
              == ("yev-wal-row",))
        ckpt = conn.execute(
            "PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        check("python checkpoints YEV wal",
              ckpt[0] == 0 and ckpt[1] == ckpt[2], str(ckpt))
        conn.close()

        # ---- WAL: Python uncheckpointed frames, YEV replays
        # and checkpoints ----
        wal_src = tmp / "wal_src.db"
        conn = sqlite3.connect(wal_src)
        conn.execute("PRAGMA page_size=512")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(
            "CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
        conn.executemany("INSERT INTO t VALUES (?,?)",
                         [(i, f"py-{i}") for i in range(1, 51)])
        conn.commit()
        # Copy db+wal while frames are uncheckpointed.
        wal_py = tmp / "wal_python.db"
        shutil.copy(wal_src, wal_py)
        shutil.copy(str(wal_src) + "-wal", str(wal_py) + "-wal")
        conn.close()
        out = run_scenario(exe, "wal_open_write", wal_py)
        check("yev replays python wal count",
              printed_int(out, "wal_open_count") == 50, out)
        check("yev saw python wal frames",
              (printed_int(out, "wal_open_frames") or 0) > 0,
              out)
        conn = sqlite3.connect(wal_py)
        integrity(conn, "wal_python-after-yev")
        check("wal_python rows after YEV insert+checkpoint",
              conn.execute("SELECT count(*) FROM t").fetchone()
              == (51,)
              and conn.execute(
                  "SELECT v FROM t WHERE id=51").fetchone()
              == ("yev-added",)
              and conn.execute(
                  "SELECT v FROM t WHERE id=50").fetchone()
              == ("py-50",))
        conn.close()

        # ---- WAL crash recovery: torn tail, bad checksum,
        # uncommitted frames are ignored by YEV ----
        for label, mutate in [
                ("torn", lambda data: data + b"\x00" * 100),
                ("truncated", lambda data: data[:-100]),
                ("badcksum", lambda data: data[:-1]
                 + bytes([data[-1] ^ 0xFF]))]:
            crash_wal = tmp / f"wal_crash_{label}.db"
            shutil.copy(wal_src, crash_wal)
            # wal_src was checkpointed on close; rebuild an
            # uncheckpointed wal via YEV no-close instead.
            run_scenario(exe, "wal_no_close", crash_wal)
            wal_bytes = Path(
                str(crash_wal) + "-wal").read_bytes()
            Path(str(crash_wal) + "-wal").write_bytes(
                mutate(wal_bytes))
            out = run_scenario(exe, "wal_open_write",
                               crash_wal)
            count = printed_int(out, "wal_open_count")
            if label == "torn":
                # Committed frames intact, garbage tail cut.
                check("wal torn tail keeps committed row",
                      count == 51, out)
            else:
                # Last commit frame damaged: that transaction
                # is rolled back by recovery.
                check(f"wal {label} drops damaged commit",
                      count == 50, out)
            conn = sqlite3.connect(crash_wal)
            integrity(conn, f"wal_crash_{label}")
            conn.close()

        # Uncommitted frame (commit size 0) appended with a
        # valid checksum chain must not become visible.
        uncommitted = tmp / "wal_uncommitted.db"
        shutil.copy(wal_src, uncommitted)
        run_scenario(exe, "wal_no_close", uncommitted)
        wal_path = Path(str(uncommitted) + "-wal")
        data = wal_path.read_bytes()
        page_size = struct.unpack(">I", data[8:12])[0]
        salt1, salt2 = struct.unpack(">II", data[16:24])
        # Recover checksum state from the last frame.
        last = data[-(24 + page_size):]
        s1, s2 = struct.unpack(">II", last[16:24])

        def wal_cksum(blob, s1, s2, big_endian=False):
            for i in range(0, len(blob), 8):
                fmt = ">II" if big_endian else "<II"
                x, y = struct.unpack(fmt, blob[i:i + 8])
                s1 = (s1 + x + s2) & 0xFFFFFFFF
                s2 = (s2 + y + s1) & 0xFFFFFFFF
            return s1, s2

        ghost_page = bytearray(last[24:])
        frame_head = struct.pack(">IIII", 2, 0, salt1, salt2)
        s1, s2 = wal_cksum(frame_head[:8], s1, s2)
        s1, s2 = wal_cksum(bytes(ghost_page), s1, s2)
        frame = frame_head + struct.pack(">II", s1, s2) \
            + bytes(ghost_page)
        wal_path.write_bytes(data + frame)
        out = run_scenario(exe, "wal_open_write", uncommitted)
        check("wal uncommitted frame invisible to YEV",
              printed_int(out, "wal_open_count") == 51, out)
        conn = sqlite3.connect(uncommitted)
        integrity(conn, "wal_uncommitted")
        check("wal uncommitted frame invisible to SQLite",
              conn.execute("SELECT count(*) FROM t").fetchone()
              == (52,))  # 51 + wal_open_write's yev-added
        conn.close()

        # ---- WAL reader snapshot isolation (YEV handles) ----
        snap = tmp / "wal_snapshot.db"
        shutil.copy(wal_create, snap)
        out = run_scenario(exe, "wal_snapshot", snap)
        check("snapshot stale writer refused by name",
              "stale_error WAL changed by another writer"
              in out, out)
        conn = sqlite3.connect(snap)
        integrity(conn, "wal_snapshot")
        check("snapshot writer row present, stale absent",
              conn.execute("SELECT count(*) FROM t WHERE "
                           "v='writer-row'").fetchone() == (1,)
              and conn.execute("SELECT count(*) FROM t WHERE "
                               "v='stale-row'").fetchone()
              == (0,))
        conn.close()

        # ---- WAL: SQLite reader snapshot vs YEV writer ----
        live = tmp / "wal_live.db"
        shutil.copy(wal_create, live)
        conn = sqlite3.connect(live)
        conn.isolation_level = None
        conn.execute("BEGIN")
        before = conn.execute(
            "SELECT count(*) FROM t").fetchone()[0]
        # YEV maintains the -shm wal-index live (closure
        # batch 25), so it commits beside the live SQLite
        # reader: the reader's snapshot is undisturbed and
        # a fresh read sees the YEV row.
        out = run_scenario(exe, "wal_try_write", live)
        check("yev wal write beside live sqlite reader",
              "wal_try_write ok" in out, out)
        during = conn.execute(
            "SELECT count(*) FROM t").fetchone()[0]
        check("sqlite reader snapshot not disturbed",
              during == before, f"{before} -> {during}")
        conn.execute("COMMIT")
        conn.execute("BEGIN")
        fresh = conn.execute(
            "SELECT count(*) FROM t").fetchone()[0]
        check("sqlite fresh read sees yev wal commit",
              fresh == before + 1, f"{before} -> {fresh}")
        conn.execute("COMMIT")
        conn.close()
        # A further YEV write, then SQLite replays on
        # reconnect.
        run_scenario(exe, "wal_no_close", live)
        conn = sqlite3.connect(live)
        check("sqlite reconnect sees YEV wal commit",
              conn.execute("SELECT count(*) FROM t").fetchone()
              == (before + 2,))
        integrity(conn, "wal_live")
        conn.close()

        # ---- journal mode switch back to delete ----
        to_delete = tmp / "wal_to_delete.db"
        shutil.copy(wal_create, to_delete)
        run_scenario(exe, "wal_to_delete", to_delete)
        check_header(to_delete, "wal_to_delete", 512)
        check("wal file removed after switch to delete",
              not Path(str(to_delete) + "-wal").exists())
        conn = sqlite3.connect(to_delete)
        integrity(conn, "wal_to_delete")
        check("to_delete journal_mode delete, rows kept",
              conn.execute("PRAGMA journal_mode").fetchone()
              == ("delete",)
              and conn.execute("SELECT count(*) FROM t")
              .fetchone() == (6,))
        conn.close()

        # ---- WAL-only image: main file deleted, log remains
        wal_only = tmp / "wal_only.db"
        shutil.copy(wal_create, wal_only)
        run_scenario(exe, "wal_no_close", wal_only)
        wal_only.unlink()
        out = run_scenario(exe, "wal_open_write", wal_only)
        check("wal-only image recovered by YEV",
              printed_int(out, "wal_open_count") == 6, out)
        conn = sqlite3.connect(wal_only)
        integrity(conn, "wal_only")
        check("wal-only rows after checkpoint",
              conn.execute("SELECT count(*) FROM t").fetchone()
              == (7,))
        conn.close()

        # ---- VACUUM in WAL mode ----
        wal_vac = tmp / "wal_vacuum.db"
        shutil.copy(wal_create, wal_vac)
        out = run_scenario(exe, "vacuum_only", wal_vac)
        check("vacuum ran in wal mode",
              "vacuum_mode wal" in out, out)
        conn = sqlite3.connect(wal_vac)
        integrity(conn, "wal_vacuum")
        check("wal_vacuum still wal, rows kept",
              conn.execute("PRAGMA journal_mode").fetchone()
              == ("wal",)
              and conn.execute("SELECT count(*) FROM t")
              .fetchone() == (5,))
        conn.close()

        # ---- CHECK / FOREIGN KEY enforcement ----
        check_fk = tmp / "check_fk.db"
        out = run_scenario(exe, "check_fk", check_fk)
        for marker in [
                "check_error CHECK constraint failed: "
                "amount > 0",
                "named_check_error CHECK constraint failed: "
                "note_len",
                "fk_error FOREIGN KEY constraint failed",
                "restrict_error FOREIGN KEY constraint failed",
                "deferred_error FOREIGN KEY constraint failed",
                "drop_parent_error FOREIGN KEY constraint "
                "failed"]:
            check(f"check_fk marker {marker[:30]!r}",
                  marker in out, out)
        conn = sqlite3.connect(check_fk)
        conn.execute("PRAGMA foreign_keys=ON")
        integrity(conn, "check_fk")
        check("check_fk parent rows",
              conn.execute("SELECT id FROM parent ORDER BY id")
              .fetchall() == [(7,), (12345,)])
        check("check_fk child rows (set-null + orphan cleaned)",
              conn.execute(
                  "SELECT id,pid,amount FROM child ORDER BY id")
              .fetchall() == [(1, None, 10), (2, None, None)])
        check("check_fk guard/defchild/deferred rows",
              conn.execute("SELECT pid FROM guard").fetchall()
              == [(7,)]
              and conn.execute("SELECT pid FROM defchild")
              .fetchall() == [(7,)]
              and conn.execute(
                  "SELECT pid FROM deferred_t").fetchall()
              == [(12345,)])
        check("check_fk node cascade emptied table",
              conn.execute("SELECT count(*) FROM node")
              .fetchone() == (0,))
        check("check_fk composite rows",
              conn.execute("SELECT x,y FROM cc").fetchall()
              == [(1, "one")])
        schema_sql = dict(conn.execute(
            "SELECT name,sql FROM sqlite_schema "
            "WHERE type='table'").fetchall())
        check("check_fk schema carries CHECK/REFERENCES",
              "CHECK (amount > 0)" in schema_sql["child"]
              and "REFERENCES" in schema_sql["child"]
              and "ON DELETE CASCADE" in schema_sql["child"]
              and "DEFERRABLE INITIALLY DEFERRED"
              in schema_sql["deferred_t"],
              str(schema_sql.get("child")))
        fk_list = conn.execute(
            "PRAGMA foreign_key_list(child)").fetchall()
        check("check_fk foreign_key_list from SQLite",
              len(fk_list) == 1 and fk_list[0][2] == "parent"
              and fk_list[0][6] == "CASCADE"
              and fk_list[0][5] == "SET NULL", str(fk_list))
        # SQLite enforces the same constraints on YEV's file.
        try:
            conn.execute(
                "INSERT INTO child VALUES (99, 7, 0, 'ok')")
            check("sqlite enforces YEV check", False)
        except sqlite3.IntegrityError as e:
            check("sqlite enforces YEV check",
                  "CHECK constraint failed" in str(e), str(e))
        conn.rollback()
        conn.close()

        # ---- triggers ----
        triggers = tmp / "triggers.db"
        out = run_scenario(exe, "triggers", triggers)
        for marker in ["raise_error negative balance",
                       "fail_error fail at 99",
                       "rollback_error rollback now"]:
            check(f"triggers marker {marker!r}",
                  marker in out, out)
        conn = sqlite3.connect(triggers)
        integrity(conn, "triggers")
        check("triggers acct/nums/chain final rows",
              conn.execute("SELECT id,balance FROM acct")
              .fetchall() == [(5, 10)]
              and conn.execute(
                  "SELECT x FROM nums ORDER BY x").fetchall()
              == [(5,), (7,)]
              and conn.execute(
                  "SELECT x FROM chain ORDER BY x").fetchall()
              == [(0,), (0,), (1,), (1,), (2,), (3,), (4,),
                  (5,)])
        check("triggers audit trail",
              conn.execute(
                  "SELECT msg,amount FROM audit ORDER BY rowid")
              .fetchall() == [("insert", 100),
                              ("balance", 30),
                              ("delete", 130)])
        check("triggers counter/failt/child_t final",
              conn.execute("SELECT n FROM counter").fetchall()
              == [(1,)]
              and conn.execute("SELECT x FROM failt")
              .fetchall() == [(1,)]
              and conn.execute("SELECT pid FROM child_t")
              .fetchall() == [(2,)])
        trigger_names = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_schema "
            "WHERE type='trigger' ORDER BY name")]
        check("triggers schema objects (audit dropped)",
              trigger_names == [
                  "acct_balance_audit", "acct_del",
                  "acct_guard", "chain_trg", "fail_trg",
                  "nums_skip", "parent_del", "rb_trg"],
              str(trigger_names))
        # SQLite fires YEV-created triggers itself.
        conn.execute("INSERT INTO nums VALUES (-3)")
        conn.execute("INSERT INTO nums VALUES (11)")
        conn.commit()
        check("sqlite fires YEV ignore trigger",
              conn.execute(
                  "SELECT x FROM nums ORDER BY x").fetchall()
              == [(5,), (7,), (11,)])
        try:
            conn.execute("INSERT INTO acct VALUES (6, -1)")
            check("sqlite fires YEV guard trigger", False)
        except sqlite3.IntegrityError as e:
            check("sqlite fires YEV guard trigger",
                  str(e) == "negative balance", str(e))
        conn.rollback()
        conn.close()

        # ---- Python-written FK cascade + trigger, YEV DML --
        py_fk = tmp / "py_fk.db"
        conn = sqlite3.connect(py_fk)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(
            "CREATE TABLE p (id INTEGER PRIMARY KEY)")
        conn.execute(
            "CREATE TABLE c (pid INTEGER REFERENCES p(id) "
            "ON DELETE CASCADE)")
        conn.execute("CREATE TABLE log (m TEXT)")
        conn.execute(
            "CREATE TRIGGER c_del AFTER DELETE ON c "
            "BEGIN INSERT INTO log VALUES ('child gone'); END")
        conn.execute("INSERT INTO p VALUES (1)")
        conn.executemany("INSERT INTO c VALUES (1)",
                         [(), ()])
        conn.commit()
        conn.close()
        out = run_scenario(exe, "py_fk_cascade", py_fk)
        conn = sqlite3.connect(py_fk)
        integrity(conn, "py_fk_cascade")
        check("yev cascade + python trigger fired twice",
              conn.execute("SELECT count(*) FROM c").fetchone()
              == (0,)
              and conn.execute("SELECT m FROM log").fetchall()
              == [("child gone",), ("child gone",)])
        conn.close()

        # ---- expression evaluator vs SQLite ----
        out = run_scenario(exe, "expr")
        conn = sqlite3.connect(":memory:")
        expr_cases = 0
        for line in out.splitlines():
            if line.startswith("expr ") and " = " in line:
                expr, _, shown = line[5:].rpartition(" = ")
                expr_cases += 1
                value = conn.execute(
                    f"SELECT {expr}").fetchone()[0]
                if value is None:
                    want = "NULL"
                elif isinstance(value, float):
                    want = None  # compare numerically below
                elif isinstance(value, bytes):
                    want = value.decode("latin1")
                else:
                    want = str(value)
                if want is None:
                    try:
                        same = abs(float(shown) - value) \
                            <= abs(value) * 1e-12 + 1e-12
                    except ValueError:
                        same = False
                else:
                    same = shown == want
                check(f"expr matches sqlite: {expr}", same,
                      f"yev={shown!r} sqlite={value!r}")
        check("expr cases compared", expr_cases >= 50,
              str(expr_cases))
        conn.close()

    print(f"YEV scenario checks: {yev_checks}, "
          f"python external checks: {py_checks}, "
          f"failures: {len(failures)}")
    if failures:
        print("CHECK SQLITE WRITE FAILED: "
              + ", ".join(failures))
        return 1
    print("CHECK SQLITE WRITE PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
