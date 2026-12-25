#!/usr/bin/env python3
"""SQLite writer check (std/sqlite_write.yev).

Builds the YEV test driver, runs every scenario, and verifies
each produced file EXTERNALLY with Python's sqlite3 module:
integrity_check, exact rows/typeof, schema SQL, index usage,
page/freelist counts, header fields, transaction visibility,
rollback byte-identity, rollback-journal crash recovery (by
SQLite itself and by YEV), modification of a Python-written
database, drop/vacuum, YEV-reader read-back, WAL refusal.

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


def check_header(path, label, page_size):
    h = header_fields(path)
    check(f"{label} header magic",
          h["magic"] == b"SQLite format 3\x00", repr(h["magic"]))
    check(f"{label} header page_size",
          h["page_size"] == page_size, str(h))
    check(f"{label} header read/write versions 1 (rollback)",
          h["write_version"] == 1 and h["read_version"] == 1)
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
    with tempfile.TemporaryDirectory() as tmp:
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
                "trigger_error table has triggers",
                "fk_error table has FOREIGN KEY constraints",
                "check_error table has CHECK constraints",
                "wor_error WITHOUT ROWID table is not supported",
                "expr_error table has an expression index"]:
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
        check("modify preserved data + view works",
              conn.execute("SELECT k,v FROM without_rowid_t")
              .fetchall() == [("keep", 7)]
              and conn.execute("SELECT v FROM with_expr_index")
              .fetchall() == [("ABC",)]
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

        # ---- WAL refusal ----
        wal = tmp / "wal.db"
        conn = sqlite3.connect(wal)
        mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()
        check("wal fixture is WAL", mode == ("wal",), str(mode))
        conn.execute("CREATE TABLE t (x TEXT)")
        conn.execute("INSERT INTO t VALUES ('wal-row')")
        conn.commit()
        conn.close()
        before = hashlib.sha256(wal.read_bytes()).hexdigest()
        out = run_scenario(exe, "wal_refusal", wal)
        check("wal refusal message",
              "wal_error WAL-mode database: writing is not "
              "supported" in out, out)
        check("wal file untouched by refusal",
              hashlib.sha256(wal.read_bytes()).hexdigest()
              == before)
        conn = sqlite3.connect(wal)
        check("wal db still usable by SQLite",
              conn.execute("SELECT x FROM t").fetchall()
              == [("wal-row",)])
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
