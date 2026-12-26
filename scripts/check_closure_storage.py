#!/usr/bin/env python3
"""Closure pass check: yev.storage / yev.db (spec 20.11,
mobile 7.1/7.2).

Evidence layers:
  1. One SQL program run unchanged on all three shipped
     drivers (sqlite file, memory, yevdb snapshot) and
     compared line-by-line against Python sqlite3 running
     the equivalent statements (REF comparisons): DDL,
     bound-parameter DML (injection string stored as data),
     WHERE/ORDER BY/LIMIT/DISTINCT/JOIN/aggregates,
     constraints, transactions/savepoints, ALTER TABLE,
     migrations, PRAGMA.
  2. ALTER TABLE interop both directions with Python
     sqlite3 (FK/index/AUTOINCREMENT rename, rename/drop
     column, add column), integrity_check after each.
  3. KeyValueStore/preferences/Cache/SecureStore against a
     Python dict/json model: persistent TTL + purge, range
     scans, stats, atomic batch, JSON import/export,
     backup/restore, lock contention.
  4. Crash atomicity: child processes killed with SIGKILL
     mid-loop; kv atomic batch, db_save snapshot and
     sqlite transaction invariants must hold (old or new
     generation, never torn).
  5. Encrypted backup round-trip + wrong-key refusal,
     policy-gated migration, outside-developer trial
     (Arabic notes/accounts app), libc-linker rerun and
     AArch64 emit+assembly.
"""
import atexit
import json
import os
import signal
import sqlite3
import shutil
import subprocess
import sys
import tempfile
import time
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


YEVC = ROOT / "target" / "debug" / "yevc"
REF = [0]
FAIL = []


def run(cmd, timeout=180, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True,
                       timeout=timeout, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-8000:])
        print(r.stderr[-8000:])
        sys.exit(1)
    return r.stdout


def exact(name, got, want):
    REF[0] += 1
    if got != want:
        print(f"REF MISMATCH {name}: yev={got!r} reference={want!r}")
        FAIL.append(name)


def build(src, out, extra=None):
    cmd = [str(YEVC), "build", str(src), "-o", str(out)]
    if extra:
        cmd += extra
    run(cmd)
    return out


PROBE = r'''
import "STORAGE_PATH";

fn none() -> List<StorageValue> {
    var p: List<StorageValue> = [];
    return p;
}
fn show_exec(label: &String,
             r: Result<ExecResult, StorageError>) -> Unit {
    match r {
        Ok(v) => println(label + "=ok:" + to_string(v.changes)
            + ":" + to_string(v.last_rowid)),
        Err(e) => println(label + "=err:"
            + storage_error_kind(&e))
    };
}
fn fmt_value(v: &StorageValue) -> String {
    if &v.kind == &"null" { return "NULL"; }
    if &v.kind == &"blob" {
        var hex = "";
        var i = 0;
        let digits = "0123456789abcdef";
        while i < v.s.len() {
            let b = v.s.byte_at(i);
            hex += digits.slice(b / 16, b / 16 + 1)
                + digits.slice(b % 16, b % 16 + 1);
            i = i + 1;
        }
        return "blob:" + hex;
    }
    return v.kind + ":" + value_to_string(v);
}
fn show_query(label: &String,
              r: Result<List<Row>, StorageError>) -> Unit {
    match r {
        Ok(rows) => {
            var line = label + "=";
            var i = 0;
            while i < rows.len() {
                if i > 0 { line += ";"; }
                var k = 0;
                while k < rows[i].values.len() {
                    if k > 0 { line += "|"; }
                    line += fmt_value(&rows[i].values[k]);
                    k = k + 1;
                }
                i = i + 1;
            }
            println(line);
        },
        Err(e) => println(label + "=err:"
            + storage_error_kind(&e))
    };
}
fn scenario(driver: &String, path: &String) -> Unit {
    var cfg = config_memory();
    if driver == &"sqlite" { cfg = config_sqlite(path); }
    if driver == &"yevdb" { cfg = config_yevdb(path); }
    var conn = match connect(&cfg) {
        Ok(c) => c,
        Err(e) => {
            println(driver + ".connect=err:"
                + storage_error_kind(&e));
            return;
        }
    };
    let d = driver.slice(0, driver.len());
    show_exec(&(d + ".create_users"), execute(&mut conn,
        &"CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, age INTEGER DEFAULT 18, score REAL, data BLOB)", &none()));
    show_exec(&(d + ".create_orders"), execute(&mut conn,
        &"CREATE TABLE orders (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, total INTEGER NOT NULL)", &none()));
    var p: List<StorageValue> = [value_int(1),
        value_text(&"ibrahim"), value_int(30),
        value_float(9.5),
        value_blob(&(byte_string(0) + byte_string(255)))];
    show_exec(&(d + ".ins1"), execute(&mut conn,
        &"INSERT INTO users VALUES (?, ?, ?, ?, ?)", &p));
    var p2: List<StorageValue> = [
        value_text(&"x'); DROP TABLE users;--")];
    show_exec(&(d + ".ins_inject"), execute(&mut conn,
        &"INSERT INTO users (name) VALUES (?)", &p2));
    var p3: List<StorageValue> = [value_int(3),
        value_text(&"سارة"), value_int(25), value_null(),
        value_null()];
    show_exec(&(d + ".ins3"), execute(&mut conn,
        &"INSERT INTO users VALUES (?, ?, ?, ?, ?)", &p3));
    show_exec(&(d + ".ins_dup"), execute(&mut conn,
        &"INSERT INTO users (name) VALUES ('ibrahim')",
        &none()));
    show_exec(&(d + ".ins_ignore"), execute(&mut conn,
        &"INSERT OR IGNORE INTO users (name) VALUES ('ibrahim')",
        &none()));
    show_exec(&(d + ".ins_notnull"), execute(&mut conn,
        &"INSERT INTO users (name) VALUES (NULL)", &none()));
    show_exec(&(d + ".ins_multi"), execute(&mut conn,
        &"INSERT INTO orders VALUES (1, 1, 100), (2, 1, 50), (3, 3, 70)",
        &none()));
    show_exec(&(d + ".ins_multi_atomic"), execute(&mut conn,
        &"INSERT INTO orders VALUES (4, 1, 10), (1, 1, 10)",
        &none()));
    show_query(&(d + ".orders_count"), query(&mut conn,
        &"SELECT COUNT(*) AS n FROM orders", &none()));
    show_query(&(d + ".select_all"), query(&mut conn,
        &"SELECT id, name, age, score, data FROM users ORDER BY id ASC",
        &none()));
    show_query(&(d + ".where_and"), query(&mut conn,
        &"SELECT name FROM users WHERE age >= 18 AND age < 30 ORDER BY age DESC",
        &none()));
    show_query(&(d + ".where_like"), query(&mut conn,
        &"SELECT name FROM users WHERE name LIKE 'IB%'",
        &none()));
    show_query(&(d + ".where_in"), query(&mut conn,
        &"SELECT id FROM users WHERE id IN (1, 3, 99) ORDER BY id",
        &none()));
    show_query(&(d + ".where_between"), query(&mut conn,
        &"SELECT id FROM users WHERE age BETWEEN 18 AND 25 ORDER BY id",
        &none()));
    show_query(&(d + ".where_null"), query(&mut conn,
        &"SELECT id FROM users WHERE score IS NULL ORDER BY id",
        &none()));
    show_query(&(d + ".limit_offset"), query(&mut conn,
        &"SELECT id FROM users ORDER BY id LIMIT 1 OFFSET 1",
        &none()));
    show_query(&(d + ".distinct"), query(&mut conn,
        &"SELECT DISTINCT age FROM users ORDER BY age ASC",
        &none()));
    show_query(&(d + ".join"), query(&mut conn,
        &"SELECT users.name, orders.total FROM users JOIN orders ON orders.user_id = users.id ORDER BY orders.id",
        &none()));
    show_query(&(d + ".agg"), query(&mut conn,
        &"SELECT COUNT(*) AS n, SUM(total) AS s, AVG(total) AS a, MIN(total) AS mn, MAX(total) AS mx FROM orders",
        &none()));
    show_exec(&(d + ".update_expr"), execute(&mut conn,
        &"UPDATE users SET age = age + 1 WHERE id = 1",
        &none()));
    show_query(&(d + ".age_after"), query(&mut conn,
        &"SELECT age FROM users WHERE id = 1", &none()));
    show_exec(&(d + ".delete"), execute(&mut conn,
        &"DELETE FROM orders WHERE total < 60", &none()));
    show_query(&(d + ".orders_left"), query(&mut conn,
        &"SELECT id FROM orders ORDER BY id", &none()));
    // Transaction closure rollback + failed statement.
    let verdict = transaction(&mut conn,
        |c: &mut Connection| -> Bool {
            var pp: List<StorageValue> = [
                value_text(&"temp")];
            execute(c, &"INSERT INTO users (name) VALUES (?)",
                &pp);
            return false;
        });
    match verdict {
        Ok(v) => println(d + ".txn_verdict=" + to_string(v)),
        Err(e) => println(d + ".txn_verdict=err:"
            + storage_error_kind(&e))
    };
    show_query(&(d + ".temp_gone"), query(&mut conn,
        &"SELECT COUNT(*) AS n FROM users WHERE name = 'temp'",
        &none()));
    show_exec(&(d + ".begin"), execute(&mut conn,
        &"BEGIN", &none()));
    show_exec(&(d + ".txn_ins"), execute(&mut conn,
        &"INSERT INTO users (name) VALUES ('staged')",
        &none()));
    show_exec(&(d + ".savepoint"), execute(&mut conn,
        &"SAVEPOINT s1", &none()));
    show_exec(&(d + ".txn_ins2"), execute(&mut conn,
        &"INSERT INTO users (name) VALUES ('staged2')",
        &none()));
    show_exec(&(d + ".rollback_to"), execute(&mut conn,
        &"ROLLBACK TO s1", &none()));
    show_exec(&(d + ".commit"), execute(&mut conn,
        &"COMMIT", &none()));
    show_query(&(d + ".staged"), query(&mut conn,
        &"SELECT name FROM users WHERE name LIKE 'staged%' ORDER BY name",
        &none()));
    // ALTER family.
    show_exec(&(d + ".alter_add"), execute(&mut conn,
        &"ALTER TABLE users ADD COLUMN city TEXT DEFAULT 'cairo'",
        &none()));
    show_exec(&(d + ".alter_rename_col"), execute(&mut conn,
        &"ALTER TABLE users RENAME COLUMN city TO town",
        &none()));
    show_query(&(d + ".town"), query(&mut conn,
        &"SELECT town FROM users WHERE id = 1", &none()));
    show_exec(&(d + ".alter_drop_col"), execute(&mut conn,
        &"ALTER TABLE users DROP COLUMN town", &none()));
    show_exec(&(d + ".create_index"), execute(&mut conn,
        &"CREATE UNIQUE INDEX idx_orders_total ON orders (total)",
        &none()));
    show_exec(&(d + ".index_violation"), execute(&mut conn,
        &"INSERT INTO orders VALUES (9, 1, 100)", &none()));
    show_exec(&(d + ".drop_index"), execute(&mut conn,
        &"DROP INDEX idx_orders_total", &none()));
    show_exec(&(d + ".alter_rename_table"), execute(&mut conn,
        &"ALTER TABLE orders RENAME TO purchases", &none()));
    show_query(&(d + ".purchases"), query(&mut conn,
        &"SELECT COUNT(*) AS n FROM purchases", &none()));
    // Errors by name.
    show_query(&(d + ".err_or"), query(&mut conn,
        &"SELECT id FROM users WHERE id = 1 OR id = 2",
        &none()));
    show_query(&(d + ".err_col"), query(&mut conn,
        &"SELECT nope FROM users", &none()));
    show_query(&(d + ".err_table"), query(&mut conn,
        &"SELECT id FROM nope", &none()));
    var bad_params: List<StorageValue> = [value_int(1),
        value_int(2)];
    show_query(&(d + ".err_params"), query(&mut conn,
        &"SELECT id FROM users WHERE id = ?", &bad_params));
    show_exec(&(d + ".pragma_set"), execute(&mut conn,
        &"PRAGMA user_version = 7", &none()));
    show_query(&(d + ".pragma_get"), query(&mut conn,
        &"PRAGMA user_version", &none()));
    let stats = storage_stats(&mut conn);
    println(d + ".stats=tables:" + to_string(stats.table_count)
        + ",rows:" + to_string(stats.total_rows)
        + ",version:" + to_string(stats.user_version));
    close(&mut conn);
    // Reopen persistence for file drivers.
    if driver != &"memory" {
        var conn2 = match connect(&cfg) {
            Ok(c) => c,
            Err(e) => {
                println(d + ".reopen=err");
                return;
            }
        };
        show_query(&(d + ".reopen_users"), query(&mut conn2,
            &"SELECT COUNT(*) AS n FROM users", &none()));
        close(&mut conn2);
    }
}
fn migrations_scenario(driver: &String,
                       path: &String) -> Unit {
    var cfg = config_memory();
    if driver == &"sqlite" { cfg = config_sqlite(path); }
    if driver == &"yevdb" { cfg = config_yevdb(path); }
    var stmts1: List<String> = [
        "CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT NOT NULL)"
    ];
    var stmts2: List<String> = [
        "ALTER TABLE notes ADD COLUMN pinned INTEGER DEFAULT 0",
        "CREATE INDEX idx_notes_pinned ON notes (pinned)"
    ];
    var migs: List<Migration> = [
        migration_new(1, &"create notes", stmts1),
        migration_new(2, &"pin notes", stmts2)
    ];
    var conn = match database_open(&cfg, &migs) {
        Ok(c) => c,
        Err(e) => {
            println(driver + ".mig_open=err:"
                + storage_error_kind(&e) + ":"
                + storage_error_message(&e));
            return;
        }
    };
    println(driver + ".mig_version="
        + to_string(storage_user_version(&conn)));
    show_exec(&(driver + ".mig_insert"), execute(&mut conn,
        &"INSERT INTO notes (body) VALUES ('hello')",
        &none()));
    match migrate(&mut conn, &migs, 0) {
        Ok(v) => println(driver + ".mig_again="
            + to_string(v)),
        Err(e) => println(driver + ".mig_again=err:"
            + storage_error_kind(&e))
    };
    match migrate(&mut conn, &migs, 1) {
        Ok(v) => println(driver + ".mig_down="
            + to_string(v)),
        Err(e) => println(driver + ".mig_down=err:"
            + storage_error_kind(&e))
    };
    var stmts_bad: List<String> = [
        "ALTER TABLE notes ADD COLUMN x TEXT",
        "INSERT INTO nope VALUES (1)"
    ];
    var stmts1b: List<String> = [
        "CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT NOT NULL)"
    ];
    var stmts2b: List<String> = [
        "ALTER TABLE notes ADD COLUMN pinned INTEGER DEFAULT 0",
        "CREATE INDEX idx_notes_pinned ON notes (pinned)"
    ];
    var migs_bad: List<Migration> = [
        migration_new(1, &"create notes", stmts1b),
        migration_new(2, &"pin notes", stmts2b),
        migration_new(3, &"bad", stmts_bad)
    ];
    match migrate(&mut conn, &migs_bad, 0) {
        Ok(v) => println(driver + ".mig_bad="
            + to_string(v)),
        Err(e) => println(driver + ".mig_bad=err:"
            + storage_error_kind(&e))
    };
    println(driver + ".mig_version_after_bad="
        + to_string(storage_user_version(&conn)));
    show_query(&(driver + ".mig_x_absent"), query(&mut conn,
        &"SELECT x FROM notes", &none()));
    close(&mut conn);
}
fn main() -> Int {
    scenario(&"memory", &"");
    scenario(&"sqlite", &arg(1));
    scenario(&"yevdb", &arg(2));
    migrations_scenario(&"memory", &"");
    migrations_scenario(&"sqlite", &arg(3));
    migrations_scenario(&"yevdb", &arg(4));
    return 0;
}
'''


def python_reference():
    """Same scenario in Python sqlite3; returns expected
    label -> value map for the sqlite driver (and, by
    parity, the other drivers)."""
    c = sqlite3.connect(":memory:", isolation_level=None)
    out = {}

    def ex(label, sql, params=()):
        try:
            cur = c.execute(sql, params)
            out[label] = f"ok:{cur.rowcount if cur.rowcount >= 0 else 0}:{cur.lastrowid or 0}"
        except sqlite3.IntegrityError:
            out[label] = "err:Constraint"
        except sqlite3.Error:
            out[label] = "err:SqlError"

    def fmt(v):
        if v is None:
            return "NULL"
        if isinstance(v, bytes):
            return "blob:" + v.hex()
        if isinstance(v, float):
            return "float:" + repr(v)
        if isinstance(v, int):
            return f"int:{v}"
        return f"text:{v}"

    def q(label, sql, params=()):
        try:
            rows = c.execute(sql, params).fetchall()
            out[label] = ";".join(
                "|".join(fmt(v) for v in row) for row in rows)
        except sqlite3.Error:
            out[label] = "err:SqlError"

    ex("create_users", "CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, age INTEGER DEFAULT 18, score REAL, data BLOB)")
    ex("create_orders", "CREATE TABLE orders (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, total INTEGER NOT NULL)")
    ex("ins1", "INSERT INTO users VALUES (?,?,?,?,?)",
       (1, "ibrahim", 30, 9.5, b"\x00\xff"))
    ex("ins_inject", "INSERT INTO users (name) VALUES (?)",
       ("x'); DROP TABLE users;--",))
    ex("ins3", "INSERT INTO users VALUES (?,?,?,?,?)",
       (3, "سارة", 25, None, None))
    ex("ins_dup", "INSERT INTO users (name) VALUES ('ibrahim')")
    ex("ins_ignore", "INSERT OR IGNORE INTO users (name) VALUES ('ibrahim')")
    ex("ins_notnull", "INSERT INTO users (name) VALUES (NULL)")
    # multi-row: rowcount/lastrowid semantics differ; YEV
    # reports changes=3 rowid=3, Python rowcount=3.
    cur = c.execute("INSERT INTO orders VALUES (1,1,100),(2,1,50),(3,3,70)")
    out["ins_multi"] = f"ok:{cur.rowcount}:{cur.lastrowid}"
    ex("ins_multi_atomic",
       "INSERT INTO orders VALUES (4,1,10),(1,1,10)")
    q("orders_count", "SELECT COUNT(*) FROM orders")
    q("select_all", "SELECT id,name,age,score,data FROM users ORDER BY id")
    q("where_and", "SELECT name FROM users WHERE age>=18 AND age<30 ORDER BY age DESC")
    q("where_like", "SELECT name FROM users WHERE name LIKE 'IB%'")
    q("where_in", "SELECT id FROM users WHERE id IN (1,3,99) ORDER BY id")
    q("where_between", "SELECT id FROM users WHERE age BETWEEN 18 AND 25 ORDER BY id")
    q("where_null", "SELECT id FROM users WHERE score IS NULL ORDER BY id")
    q("limit_offset", "SELECT id FROM users ORDER BY id LIMIT 1 OFFSET 1")
    q("distinct", "SELECT DISTINCT age FROM users ORDER BY age")
    q("join", "SELECT users.name, orders.total FROM users JOIN orders ON orders.user_id=users.id ORDER BY orders.id")
    q("agg", "SELECT COUNT(*),SUM(total),AVG(total),MIN(total),MAX(total) FROM orders")
    ex("update_expr", "UPDATE users SET age=age+1 WHERE id=1")
    q("age_after", "SELECT age FROM users WHERE id=1")
    ex("delete", "DELETE FROM orders WHERE total<60")
    q("orders_left", "SELECT id FROM orders ORDER BY id")
    out["txn_verdict"] = "false"
    q("temp_gone", "SELECT COUNT(*) FROM users WHERE name='temp'")
    ex("begin", "BEGIN")
    ex("txn_ins", "INSERT INTO users (name) VALUES ('staged')")
    ex("savepoint", "SAVEPOINT s1")
    ex("txn_ins2", "INSERT INTO users (name) VALUES ('staged2')")
    ex("rollback_to", "ROLLBACK TO s1")
    ex("commit", "COMMIT")
    q("staged", "SELECT name FROM users WHERE name LIKE 'staged%' ORDER BY name")
    ex("alter_add", "ALTER TABLE users ADD COLUMN city TEXT DEFAULT 'cairo'")
    ex("alter_rename_col", "ALTER TABLE users RENAME COLUMN city TO town")
    q("town", "SELECT town FROM users WHERE id=1")
    ex("alter_drop_col", "ALTER TABLE users DROP COLUMN town")
    ex("create_index", "CREATE UNIQUE INDEX idx_orders_total ON orders(total)")
    ex("index_violation", "INSERT INTO orders VALUES (9,1,100)")
    ex("drop_index", "DROP INDEX idx_orders_total")
    ex("alter_rename_table", "ALTER TABLE orders RENAME TO purchases")
    q("purchases", "SELECT COUNT(*) FROM purchases")
    out["err_or"] = "err:Unsupported"
    out["err_col"] = "err:SqlError"
    out["err_table"] = "err:SqlError"
    out["err_params"] = "err:SqlError"
    ex("pragma_set", "PRAGMA user_version=7")
    q("pragma_get", "PRAGMA user_version")
    out["stats"] = "tables:2,rows:6,version:7"
    out["reopen_users"] = "int:4"
    return out


def parse_lines(text):
    out = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return out


def main():
    scratch = Path(tempfile.mkdtemp(prefix="yev-storage-", dir=_check_tmp_parent()))
    atexit.register(shutil.rmtree, scratch, ignore_errors=True)
    probe_src = scratch / "probe.yev"
    probe_src.write_text(PROBE.replace(
        "STORAGE_PATH", str(ROOT / "std" / "storage.yev")))
    probe = build(probe_src, scratch / "probe")
    out = run([str(probe), str(scratch / "s.db"),
               str(scratch / "y.db"), str(scratch / "ms.db"),
               str(scratch / "my.db")])
    got = parse_lines(out)
    ref = python_reference()
    # Labels whose rowid/changes reporting legitimately
    # differs in form are still compared after normalising
    # the DDL rowid (YEV keeps last_rowid, Python resets).
    for driver in ("memory", "sqlite", "yevdb"):
        for label, want in ref.items():
            if driver == "memory" and label == "reopen_users":
                continue
            key = f"{driver}.{label}"
            if key not in got:
                exact(key, "<missing>", want)
                continue
            g = got[key]
            if label.startswith(("create_", "alter_", "drop_",
                                 "begin", "savepoint",
                                 "rollback_to", "commit",
                                 "pragma_set", "update_expr",
                                 "delete")):
                g = g.rsplit(":", 1)[0]
                want = want.rsplit(":", 1)[0]
            if label == "agg":
                # AVG float formatting: compare numerically.
                gparts = g.split("|")
                wparts = want.split("|")
                exact(key + ".count_sum", gparts[:2], wparts[:2])
                exact(key + ".avg",
                      abs(float(gparts[2].split(":")[1])
                          - float(wparts[2].split(":")[1])) < 1e-9,
                      True)
                exact(key + ".minmax", gparts[3:], wparts[3:])
                continue
            if label == "select_all":
                # float 9.5 formatting identical; keep exact.
                pass
            exact(key, g, want)
    # Migrations parity across drivers.
    for driver in ("memory", "sqlite", "yevdb"):
        exact(f"{driver}.mig_version",
              got.get(f"{driver}.mig_version"), "2")
        exact(f"{driver}.mig_again",
              got.get(f"{driver}.mig_again"), "2")
        exact(f"{driver}.mig_down",
              got.get(f"{driver}.mig_down"),
              "err:MigrationError")
        exact(f"{driver}.mig_bad",
              got.get(f"{driver}.mig_bad"),
              "err:MigrationError")
        exact(f"{driver}.mig_version_after_bad",
              got.get(f"{driver}.mig_version_after_bad"), "2")
        exact(f"{driver}.mig_x_absent",
              got.get(f"{driver}.mig_x_absent"),
              "err:SqlError")
    # Python verifies the sqlite files YEV wrote.
    for dbname in ("s.db", "ms.db"):
        c = sqlite3.connect(scratch / dbname)
        exact(dbname + ".integrity",
              c.execute("PRAGMA integrity_check").fetchone()[0],
              "ok")
        c.close()
    c = sqlite3.connect(scratch / "s.db")
    exact("s.db.users",
          c.execute("SELECT COUNT(*) FROM users").fetchone()[0], 4)
    exact("s.db.injection_stored_as_data",
          c.execute("SELECT name FROM users WHERE id=2")
          .fetchone()[0], "x'); DROP TABLE users;--")
    c.close()
    print(f"storage probe REF so far: {REF[0]}")
    kv_checks(scratch)
    alter_interop(scratch)
    crash_checks(scratch)
    backup_checks(scratch)
    outside_trial(scratch)
    extra_checks(scratch)
    # libc linker rerun of the probe (memory path only
    # matters; full run is cheap).
    probe_cc = build(probe_src, scratch / "probe_cc",
                     ["--linker=cc"])
    out_cc = run([str(probe_cc), str(scratch / "s2.db"),
                  str(scratch / "y2.db"),
                  str(scratch / "ms2.db"),
                  str(scratch / "my2.db")])
    exact("libc.memory.select_all",
          parse_lines(out_cc).get("memory.select_all"),
          got.get("memory.select_all"))
    # AArch64 emit + assembly.
    asm = run([str(YEVC), "emit-asm-aarch64", str(probe_src)])
    asm_path = scratch / "probe.s"
    asm_path.write_text(asm)
    r = subprocess.run(
        ["clang", "--target=aarch64-linux-gnu", "-c",
         str(asm_path), "-o", str(scratch / "probe.o")],
        capture_output=True, text=True)
    exact("aarch64.assembles", r.returncode, 0)
    if FAIL:
        print("FAILURES:", FAIL)
        sys.exit(1)
    print(f"CHECK CLOSURE STORAGE PASSED ({REF[0]} REF comparisons)")


KV_PROBE = r'''
import "STORAGE_PATH";
fn main() -> Int {
    let dir = arg(1);
    let path = dir + "/prefs.kv";
    var store = key_value_store(&path);
    println("set1=" + to_string(preferences_set(&store, &"lang", &"ar")));
    println("set2=" + to_string(preferences_set_int(&store, &"volume", 7)));
    println("set3=" + to_string(preferences_set_bool(&store, &"dark", true)));
    match preferences_get(&store, &"lang") {
        Some(v) => println("get_lang=" + v),
        None => println("get_lang=none")
    };
    match preferences_get_int(&store, &"volume") {
        Some(v) => println("get_volume=" + to_string(v)),
        None => println("get_volume=none")
    };
    // Persistent TTL with explicit clock via kv layer.
    println("ttl_put=" + to_string(kv_put_ttl(&path, &"session", &"tok", 1000, 10000)));
    match kv_get_at(&path, &"session", 10500) {
        Some(v) => println("ttl_alive=" + v),
        None => println("ttl_alive=none")
    };
    match kv_get_at(&path, &"session", 11000) {
        Some(v) => println("ttl_expired=" + v),
        None => println("ttl_expired=none")
    };
    println("purge=" + to_string(kv_purge_expired(&path, 11000)));
    println("has_after_purge=" + to_string(kv_has(&path, &"session")));
    // Range + prefix + stats.
    kv_put(&path, &"user:1", &"a");
    kv_put(&path, &"user:2", &"b");
    kv_put(&path, &"user:10", &"c");
    kv_put(&path, &"admin:1", &"z");
    let ranged = kv_keys_range(&path, &"user:", &"user;");
    var line = "range=";
    var i = 0;
    while i < ranged.len() {
        if i > 0 { line += ","; }
        line += ranged[i].slice(0, ranged[i].len());
        i = i + 1;
    }
    println(line);
    let stats = kv_stats(&path);
    println("stats=live:" + to_string(stats.live_keys)
        + ",ttl:" + to_string(stats.ttl_keys));
    // Atomic batch.
    var puts: List<KvPair> = [
        KvPair { key: "batch:a", value: "1" },
        KvPair { key: "batch:b", value: "2" }
    ];
    var deletes: List<String> = ["admin:1"];
    println("batch=" + to_string(kv_apply_batch(&path, &puts, &deletes)));
    println("batch_admin_gone=" + to_string(!kv_has(&path, &"admin:1")));
    // JSON export/import.
    match kv_export_json(&path) {
        Some(text) => println("json=" + text),
        None => println("json=none")
    };
    let path2 = dir + "/imported.kv";
    println("import=" + to_string(kv_import_json(&path2,
        &"{\"x\":\"1\",\"y\":\"سارة\",\"z\":\"a\\nb\"}", true)));
    println("import_y=" + kv_get(&path2, &"y"));
    println("import_dup_refused=" + to_string(!kv_import_json(
        &path2, &"{\"x\":\"1\",\"x\":\"2\"}", true)));
    println("import_x_intact=" + kv_get(&path2, &"x"));
    // Backup/restore.
    let backup = dir + "/prefs.bak";
    println("backup=" + to_string(kv_backup(&path, &backup)));
    kv_put(&path, &"lang", &"en");
    println("restore=" + to_string(kv_restore(&backup, &path)));
    println("restored_lang=" + kv_get(&path, &"lang"));
    // Checked put limits.
    println("checked_big=" + to_string(kv_put_checked(
        &path, &"k", &"0123456789", 0, 4)));
    // Cache.
    var cache = cache_new(2);
    cache_set(&mut cache, &"a", &"1", 0);
    cache_set(&mut cache, &"b", &"2", 0);
    match cache_get(&mut cache, &"a") {
        Some(v) => println("cache_a=" + v),
        None => println("cache_a=none")
    };
    cache_set(&mut cache, &"c", &"3", 0);
    match cache_get(&mut cache, &"b") {
        Some(v) => println("cache_b_evicted=" + v),
        None => println("cache_b_evicted=none")
    };
    let cstats = cache_stats(&cache);
    println("cache_stats=hits:" + to_string(cstats.hits)
        + ",evictions:" + to_string(cstats.evictions)
        + ",live:" + to_string(cstats.live_entries));
    // SecureStore.
    var secure = storage_secure_store_new(&"salt-123");
    let policy = sec_policy_new(&"token-key");
    match storage_secure_store_set(&mut secure, &"token", &"s3cret",
            &policy, 0) {
        Ok(u) => println("secure_set_locked=ok"),
        Err(e) => println("secure_set_locked=err:"
            + storage_error_kind(&e))
    };
    println("secure_unlock=" + to_string(
        storage_secure_store_unlock(&mut secure, true)));
    match storage_secure_store_set(&mut secure, &"token", &"s3cret",
            &policy, 0) {
        Ok(u) => println("secure_set=ok"),
        Err(e) => println("secure_set=err:"
            + storage_error_kind(&e))
    };
    match storage_secure_store_get(&mut secure, &"token") {
        Ok(v) => println("secure_get=" + v),
        Err(e) => println("secure_get=err")
    };
    storage_secure_store_lock(&mut secure);
    match storage_secure_store_get(&mut secure, &"token") {
        Ok(v) => println("secure_get_locked=" + v),
        Err(e) => println("secure_get_locked=err:"
            + storage_error_kind(&e))
    };
    return 0;
}
'''


def kv_checks(scratch):
    src = scratch / "kv_probe.yev"
    src.write_text(KV_PROBE.replace(
        "STORAGE_PATH", str(ROOT / "std" / "storage.yev")))
    probe = build(src, scratch / "kv_probe")
    got = parse_lines(run([str(probe), str(scratch)]))
    model = {"lang": "ar", "volume": "7", "dark": "true",
             "user:1": "a", "user:2": "b", "user:10": "c",
             "batch:a": "1", "batch:b": "2"}
    exact("kv.get_lang", got.get("get_lang"), model["lang"])
    exact("kv.get_volume", got.get("get_volume"), "7")
    exact("kv.ttl_alive", got.get("ttl_alive"), "tok")
    exact("kv.ttl_expired", got.get("ttl_expired"), "none")
    exact("kv.purge", got.get("purge"), "1")
    exact("kv.has_after_purge", got.get("has_after_purge"),
          "false")
    exact("kv.range", got.get("range"),
          ",".join(sorted(k for k in model
                          if k.startswith("user:"))))
    exact("kv.stats", got.get("stats"),
          "live:7,ttl:0")
    exact("kv.batch", got.get("batch"), "true")
    exact("kv.batch_admin_gone", got.get("batch_admin_gone"),
          "true")
    exported = json.loads(got.get("json", "{}"))
    exact("kv.json_export", exported, model)
    exact("kv.import_y", got.get("import_y"), "سارة")
    exact("kv.import_dup_refused",
          got.get("import_dup_refused"), "true")
    exact("kv.import_x_intact", got.get("import_x_intact"), "1")
    exact("kv.backup", got.get("backup"), "true")
    exact("kv.restore", got.get("restore"), "true")
    exact("kv.restored_lang", got.get("restored_lang"), "ar")
    exact("kv.checked_big", got.get("checked_big"), "false")
    exact("kv.cache_a", got.get("cache_a"), "1")
    exact("kv.cache_b_evicted", got.get("cache_b_evicted"),
          "none")
    exact("kv.cache_stats", got.get("cache_stats"),
          "hits:1,evictions:1,live:2")
    exact("kv.secure_set_locked", got.get("secure_set_locked"),
          "err:Io")
    exact("kv.secure_set", got.get("secure_set"), "ok")
    exact("kv.secure_get", got.get("secure_get"), "s3cret")
    exact("kv.secure_get_locked", got.get("secure_get_locked"),
          "err:Io")
    # Lock contention: hold the flock, YEV put must fail fast.
    import fcntl
    lock_path = scratch / "prefs.kv.lock"
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    lock_probe_src = scratch / "lock_probe.yev"
    lock_probe_src.write_text(
        'import "' + str(ROOT / "std" / "kv.yev") + '";\n'
        'fn main() -> Int { println("put=" + to_string('
        'kv_put(&arg(1), &"k", &"v"))); return 0; }\n')
    lock_probe = build(lock_probe_src, scratch / "lock_probe")
    out = run([str(lock_probe), str(scratch / "prefs.kv")])
    exact("kv.lock_contention", parse_lines(out).get("put"),
          "false")
    fcntl.flock(fd, fcntl.LOCK_UN)
    os.close(fd)
    out = run([str(lock_probe), str(scratch / "prefs.kv")])
    exact("kv.lock_released", parse_lines(out).get("put"),
          "true")
    print(f"kv REF so far: {REF[0]}")


ALTER_PROBE = r'''
import "STORAGE_PATH";
fn none() -> List<StorageValue> {
    var p: List<StorageValue> = [];
    return p;
}
fn main() -> Int {
    let mode = arg(1);
    let path = arg(2);
    var cfg = config_sqlite(&path);
    cfg.foreign_keys = true;
    var conn = match connect(&cfg) {
        Ok(c) => c,
        Err(e) => {
            println("connect=err:" + storage_error_message(&e));
            return 1;
        }
    };
    if mode == &"make" {
        execute(&mut conn, &"CREATE TABLE authors (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL)", &none());
        execute(&mut conn, &"CREATE TABLE books (id INTEGER PRIMARY KEY, author_id INTEGER REFERENCES authors(id), title TEXT, junk TEXT)", &none());
        execute(&mut conn, &"CREATE INDEX idx_books_author ON books (author_id)", &none());
        execute(&mut conn, &"INSERT INTO authors (name) VALUES ('a1')", &none());
        execute(&mut conn, &"INSERT INTO books VALUES (1, 1, 't1', 'x')", &none());
        println("make=ok");
    } else {
        // Alter a Python-written database.
        var r1 = execute(&mut conn,
            &"ALTER TABLE authors RENAME TO writers", &none());
        match r1 {
            Ok(v) => println("rename_table=ok"),
            Err(e) => println("rename_table=err:"
                + storage_error_message(&e))
        };
        var r2 = execute(&mut conn,
            &"ALTER TABLE books RENAME COLUMN title TO headline",
            &none());
        match r2 {
            Ok(v) => println("rename_col=ok"),
            Err(e) => println("rename_col=err:"
                + storage_error_message(&e))
        };
        var r3 = execute(&mut conn,
            &"ALTER TABLE books DROP COLUMN junk", &none());
        match r3 {
            Ok(v) => println("drop_col=ok"),
            Err(e) => println("drop_col=err:"
                + storage_error_message(&e))
        };
        var r4 = execute(&mut conn,
            &"ALTER TABLE books ADD COLUMN pages INTEGER NOT NULL DEFAULT 100",
            &none());
        match r4 {
            Ok(v) => println("add_col=ok"),
            Err(e) => println("add_col=err:"
                + storage_error_message(&e))
        };
        var r5 = execute(&mut conn,
            &"INSERT INTO writers (name) VALUES ('a2')",
            &none());
        match r5 {
            Ok(v) => println("insert_writer=ok:"
                + to_string(v.last_rowid)),
            Err(e) => println("insert_writer=err:"
                + storage_error_message(&e))
        };
    }
    close(&mut conn);
    return 0;
}
'''


def alter_interop(scratch):
    src = scratch / "alter_probe.yev"
    src.write_text(ALTER_PROBE.replace(
        "STORAGE_PATH", str(ROOT / "std" / "storage.yev")))
    probe = build(src, scratch / "alter_probe")
    # YEV makes, Python alters + verifies.
    db = scratch / "alter1.db"
    run([str(probe), "make", str(db)])
    c = sqlite3.connect(db)
    c.execute("PRAGMA foreign_keys=ON")
    exact("alter.py_integrity_before",
          c.execute("PRAGMA integrity_check").fetchone()[0],
          "ok")
    c.execute("ALTER TABLE authors RENAME TO writers")
    c.execute("ALTER TABLE books RENAME COLUMN title TO headline")
    c.execute("ALTER TABLE books DROP COLUMN junk")
    c.commit()
    exact("alter.py_fk_after",
          c.execute("SELECT sql FROM sqlite_schema WHERE name='books'")
          .fetchone()[0].count("writers"), 1)
    exact("alter.py_data",
          c.execute("SELECT headline FROM books").fetchall(),
          [("t1",)])
    c.close()
    # Python makes, YEV alters, Python verifies.
    db2 = scratch / "alter2.db"
    c = sqlite3.connect(db2)
    c.executescript(
        "CREATE TABLE authors (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL);"
        "CREATE TABLE books (id INTEGER PRIMARY KEY, author_id INTEGER REFERENCES authors(id), title TEXT, junk TEXT);"
        "CREATE INDEX idx_books_author ON books(author_id);"
        "INSERT INTO authors(name) VALUES('a1');"
        "INSERT INTO books VALUES(1,1,'t1','x');")
    c.commit()
    c.close()
    got = parse_lines(run([str(probe), "alter", str(db2)]))
    for label in ("rename_table", "rename_col", "drop_col",
                  "add_col"):
        exact("alter.yev_" + label, got.get(label), "ok")
    exact("alter.yev_insert_writer",
          got.get("insert_writer"), "ok:2")
    c = sqlite3.connect(db2)
    c.execute("PRAGMA foreign_keys=ON")
    exact("alter.integrity",
          c.execute("PRAGMA integrity_check").fetchone()[0],
          "ok")
    exact("alter.fk_check",
          c.execute("PRAGMA foreign_key_check").fetchall(), [])
    exact("alter.schema",
          c.execute("SELECT name FROM sqlite_schema ORDER BY name")
          .fetchall(),
          [("books",), ("idx_books_author",),
           ("sqlite_sequence",), ("writers",)])
    exact("alter.data",
          c.execute("SELECT id, author_id, headline, pages FROM books")
          .fetchall(), [(1, 1, "t1", 100)])
    exact("alter.sequence",
          c.execute("SELECT name, seq FROM sqlite_sequence")
          .fetchall(), [("writers", 2)])
    exact("alter.fk_enforced_by_python",
          _fk_violation(c), True)
    c.close()
    print(f"alter REF so far: {REF[0]}")


def _fk_violation(c):
    try:
        c.execute("INSERT INTO books VALUES (2, 99, 'bad', 1)")
        c.commit()
        return False
    except sqlite3.IntegrityError:
        c.rollback()
        return True


CRASH_PROBE = r'''
import "STORAGE_PATH";
fn main() -> Int {
    let mode = arg(1);
    let path = arg(2);
    var gen = 0;
    while gen < 100000 {
        gen = gen + 1;
        if mode == &"kv" {
            var puts: List<KvPair> = [];
            var i = 0;
            while i < 50 {
                puts.push(KvPair {
                    key: "k" + to_string(i),
                    value: to_string(gen)
                });
                i = i + 1;
            }
            var deletes: List<String> = [];
            kv_apply_batch(&path, &puts, &deletes);
        } else if mode == &"db" {
            var db = db_new();
            var cols: List<String> = ["gen"];
            db_create_table(&mut db, &"t", cols);
            var i = 0;
            while i < 50 {
                var row: List<DbValue> = [db_int(gen)];
                db_insert(&mut db, &"t", row);
                i = i + 1;
            }
            db_save(&db, &path);
        } else {
            var cfg = config_sqlite(&path);
            var conn = match connect(&cfg) {
                Ok(c) => c,
                Err(e) => { return 1; }
            };
            var none: List<StorageValue> = [];
            execute(&mut conn,
                &"CREATE TABLE IF NOT EXISTS t (gen INTEGER)",
                &none);
            begin_transaction(&mut conn);
            execute(&mut conn, &"DELETE FROM t", &none);
            var i = 0;
            while i < 50 {
                var p: List<StorageValue> = [value_int(gen)];
                execute(&mut conn,
                    &"INSERT INTO t VALUES (?)", &p);
                i = i + 1;
            }
            commit(&mut conn);
            close(&mut conn);
        }
    }
    return 0;
}
'''


def crash_checks(scratch):
    src = scratch / "crash_probe.yev"
    src.write_text(CRASH_PROBE.replace(
        "STORAGE_PATH", str(ROOT / "std" / "storage.yev")))
    probe = build(src, scratch / "crash_probe")
    for mode in ("kv", "db", "sqlite"):
        for trial in range(3):
            path = scratch / f"crash_{mode}_{trial}.dat"
            proc = subprocess.Popen(
                [str(probe), mode, str(path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL)
            time.sleep(0.35)
            proc.send_signal(signal.SIGKILL)
            proc.wait()
            if mode == "kv":
                gens = set()
                if path.exists():
                    for line in path.read_text(
                            errors="replace").splitlines():
                        if "=" in line:
                            gens.add(line.split("=", 1)[1])
                exact(f"crash.kv.{trial}.one_generation",
                      len(gens) <= 1, True)
            elif mode == "db":
                gens = set()
                if path.exists():
                    for line in path.read_text(
                            errors="replace").splitlines():
                        if line.startswith("ROW\tI"):
                            gens.add(line[5:])
                exact(f"crash.db.{trial}.one_generation",
                      len(gens) <= 1, True)
            else:
                if path.exists() and path.stat().st_size > 0:
                    c = sqlite3.connect(path)
                    try:
                        rows = c.execute(
                            "SELECT DISTINCT gen FROM t"
                        ).fetchall()
                        exact(f"crash.sqlite.{trial}.one_gen",
                              len(rows) <= 1, True)
                        exact(f"crash.sqlite.{trial}.integrity",
                              c.execute(
                                  "PRAGMA integrity_check")
                              .fetchone()[0], "ok")
                    except sqlite3.Error as e:
                        exact(f"crash.sqlite.{trial}.readable",
                              str(e), "ok")
                    c.close()
    print(f"crash REF so far: {REF[0]}")


BACKUP_PROBE = r'''
import "STORAGE_PATH";
fn none() -> List<StorageValue> {
    var p: List<StorageValue> = [];
    return p;
}
fn main() -> Int {
    let dir = arg(1);
    var cfg = config_sqlite(&(dir + "/main.db"));
    var conn = match connect(&cfg) {
        Ok(c) => c,
        Err(e) => { println("connect=err"); return 1; }
    };
    execute(&mut conn,
        &"CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)",
        &none());
    execute(&mut conn,
        &"INSERT INTO t VALUES (1, 'secret-data')", &none());
    println("backup=" + to_string(match storage_backup(
            &mut conn, &(dir + "/backup.db")) {
        Ok(u) => true,
        Err(e) => false
    }));
    var key: List<Int> = [];
    var i = 0;
    while i < 32 {
        key.push(i + 1);
        i = i + 1;
    }
    println("enc_backup=" + to_string(match
            storage_backup_encrypted(&mut conn,
                &(dir + "/backup.enc"), &key) {
        Ok(u) => true,
        Err(e) => false
    }));
    var wrong: List<Int> = [];
    i = 0;
    while i < 32 {
        wrong.push(200 - i);
        i = i + 1;
    }
    match storage_restore_encrypted(&(dir + "/backup.enc"),
            &(dir + "/restored.db"), &wrong) {
        Ok(u) => println("wrong_key=ok"),
        Err(e) => println("wrong_key=err:"
            + storage_error_kind(&e))
    };
    match storage_restore_encrypted(&(dir + "/backup.enc"),
            &(dir + "/restored.db"), &key) {
        Ok(u) => println("restore=ok"),
        Err(e) => println("restore=err:"
            + storage_error_message(&e))
    };
    // Policy migration with encrypted backup.
    var stmts: List<String> = [
        "ALTER TABLE t ADD COLUMN extra TEXT"
    ];
    var migs: List<Migration> = [
        migration_new(1, &"extra", stmts)
    ];
    var policy = storage_policy_default();
    policy.require_encryption = true;
    match migrate_with_policy(&mut conn, &migs, 0, &policy,
            &(dir + "/pre-migrate.enc"), &key) {
        Ok(v) => println("policy_migrate=" + to_string(v)),
        Err(e) => println("policy_migrate=err:"
            + storage_error_message(&e))
    };
    var tight = storage_policy_default();
    tight.max_size_bytes = 10;
    match storage_check_size(&mut conn, &tight) {
        Ok(u) => println("size_check=ok"),
        Err(e) => println("size_check=err:"
            + storage_error_kind(&e))
    };
    close(&mut conn);
    return 0;
}
'''


def backup_checks(scratch):
    src = scratch / "backup_probe.yev"
    src.write_text(BACKUP_PROBE.replace(
        "STORAGE_PATH", str(ROOT / "std" / "storage.yev")))
    probe = build(src, scratch / "backup_probe")
    got = parse_lines(run([str(probe), str(scratch)]))
    exact("backup.plain", got.get("backup"), "true")
    exact("backup.encrypted", got.get("enc_backup"), "true")
    exact("backup.wrong_key", got.get("wrong_key"), "err:Io")
    exact("backup.restore", got.get("restore"), "ok")
    exact("backup.policy_migrate",
          got.get("policy_migrate"), "1")
    exact("backup.size_check", got.get("size_check"), "err:Io")
    enc = (scratch / "backup.enc").read_bytes()
    exact("backup.enc_magic", enc[:8], b"YEVENC1\n")
    exact("backup.enc_no_plaintext",
          b"secret-data" in enc, False)
    for name in ("backup.db", "restored.db"):
        c = sqlite3.connect(scratch / name)
        exact("backup." + name,
              c.execute("SELECT v FROM t").fetchall(),
              [("secret-data",)])
        c.close()
    print(f"backup REF so far: {REF[0]}")


OUTSIDE = r'''
// Outside-developer trial: Arabic notes + accounts app
// using only the documented storage surface.
import "STORAGE_PATH";
fn none() -> List<StorageValue> {
    var p: List<StorageValue> = [];
    return p;
}
fn main() -> Int {
    let dir = arg(1);
    var prefs = key_value_store(&(dir + "/app.prefs"));
    preferences_set(&prefs, &"language", &"ar");
    preferences_set_bool(&prefs, &"dark_mode", true);
    var cache = cache_new(100);
    cache_set(&mut cache, &"greeting", &"مرحبا", 60000);
    var migs: List<Migration> = [
        migration_new(1, &"accounts", [
            "CREATE TABLE accounts (id INTEGER PRIMARY KEY, owner TEXT NOT NULL, balance INTEGER NOT NULL)"
        ]),
        migration_new(2, &"notes", [
            "CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT NOT NULL, pinned INTEGER DEFAULT 0)"
        ])
    ];
    var cfg = config_sqlite(&(dir + "/app.db"));
    var conn = match database_open(&cfg, &migs) {
        Ok(c) => c,
        Err(e) => {
            println("open=err:" + storage_error_message(&e));
            return 1;
        }
    };
    execute(&mut conn,
        &"INSERT INTO accounts VALUES (1, 'ibrahim', 500), (2, 'sara', 300)",
        &none());
    // Transfer 120 in one transaction.
    let ok = transaction(&mut conn,
        |c: &mut Connection| -> Bool {
            var none2: List<StorageValue> = [];
            execute(c,
                &"UPDATE accounts SET balance = balance - 120 WHERE id = 1",
                &none2);
            execute(c,
                &"UPDATE accounts SET balance = balance + 120 WHERE id = 2",
                &none2);
            return true;
        });
    match ok {
        Ok(v) => println("transfer=" + to_string(v)),
        Err(e) => println("transfer=err")
    };
    execute(&mut conn,
        &"INSERT INTO notes (body, pinned) VALUES ('اجتماع الغد', 1)",
        &none());
    match query(&mut conn,
            &"SELECT owner, balance FROM accounts ORDER BY id",
            &none()) {
        Ok(rows) => {
            var i = 0;
            while i < rows.len() {
                println("account=" + value_to_string(
                        &rows[i].values[0]) + ":"
                    + value_to_string(&rows[i].values[1]));
                i = i + 1;
            }
        },
        Err(e) => println("accounts=err")
    };
    match cache_get(&mut cache, &"greeting") {
        Some(v) => println("greeting=" + v),
        None => println("greeting=none")
    };
    match preferences_get(&prefs, &"language") {
        Some(v) => println("language=" + v),
        None => println("language=none")
    };
    let stats = storage_stats(&mut conn);
    println("version=" + to_string(stats.user_version)
        + " tables=" + to_string(stats.table_count));
    close(&mut conn);
    return 0;
}
'''


def outside_trial(scratch):
    src = scratch / "outside.yev"
    src.write_text(OUTSIDE.replace(
        "STORAGE_PATH", str(ROOT / "std" / "storage.yev")))
    probe = build(src, scratch / "outside")
    out = run([str(probe), str(scratch)])
    got = parse_lines(out)
    exact("outside.transfer", got.get("transfer"), "true")
    exact("outside.greeting", got.get("greeting"), "مرحبا")
    exact("outside.language", got.get("language"), "ar")
    exact("outside.version", got.get("version"),
          "2 tables=3")
    accounts = [ln.split("=", 1)[1] for ln in out.splitlines()
                if ln.startswith("account=")]
    exact("outside.accounts", accounts,
          ["ibrahim:380", "sara:420"])
    c = sqlite3.connect(scratch / "app.db")
    exact("outside.py_notes",
          c.execute("SELECT body, pinned FROM notes")
          .fetchall(), [("اجتماع الغد", 1)])
    c.close()
    print(f"outside REF so far: {REF[0]}")


EXTRA_PROBE = r"""
import "STORAGE_PATH";
fn none() -> List<StorageValue> {
    var p: List<StorageValue> = [];
    return p;
}
fn show(label: &String, r: Result<ExecResult, StorageError>) -> Unit {
    match r {
        Ok(v) => println(label + "=ok:" + to_string(v.changes)),
        Err(e) => println(label + "=err:" + storage_error_kind(&e))
    };
}
fn main() -> Int {
    let dir = arg(1);
    // FK + CHECK enforcement on sqlite, refusal on memory.
    var cfg = config_sqlite(&(dir + "/fk.db"));
    cfg.foreign_keys = true;
    cfg.journal_mode = "wal";
    var conn = match connect(&cfg) {
        Ok(c) => c,
        Err(e) => { println("fk_connect=err"); return 1; }
    };
    show(&"fk_create_parent", execute(&mut conn,
        &"CREATE TABLE p (id INTEGER PRIMARY KEY)", &none()));
    show(&"fk_create_child", execute(&mut conn,
        &"CREATE TABLE ch (id INTEGER PRIMARY KEY, pid INTEGER REFERENCES p(id), n INTEGER CHECK (n > 0))",
        &none()));
    show(&"fk_violation", execute(&mut conn,
        &"INSERT INTO ch VALUES (1, 99, 5)", &none()));
    show(&"check_violation", execute(&mut conn,
        &"INSERT INTO ch VALUES (1, NULL, -1)", &none()));
    show(&"fk_ok", execute(&mut conn,
        &"INSERT INTO p VALUES (1)", &none()));
    show(&"child_ok", execute(&mut conn,
        &"INSERT INTO ch VALUES (1, 1, 5)", &none()));
    match query(&mut conn, &"PRAGMA journal_mode", &none()) {
        Ok(rows) => println("journal=" + value_to_string(&rows[0].values[0])),
        Err(e) => println("journal=err")
    };
    println("wal_backup=" + to_string(match storage_backup(
            &mut conn, &(dir + "/fk-backup.db")) {
        Ok(u) => true,
        Err(e) => false
    }));
    close(&mut conn);
    var mem = match connect(&config_memory()) {
        Ok(c) => c,
        Err(e) => { return 1; }
    };
    show(&"mem_fk_refused", execute(&mut mem,
        &"CREATE TABLE ch (id INTEGER, pid INTEGER REFERENCES p(id))",
        &none()));
    show(&"mem_check_refused", execute(&mut mem,
        &"CREATE TABLE ch2 (n INTEGER CHECK (n > 0))",
        &none()));
    // Failed statement inside transaction() rolls back all.
    execute(&mut mem,
        &"CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT UNIQUE)",
        &none());
    execute(&mut mem, &"INSERT INTO t VALUES (1, 'a')",
        &none());
    let verdict = transaction(&mut mem,
        |c: &mut Connection| -> Bool {
            var none2: List<StorageValue> = [];
            execute(c, &"INSERT INTO t VALUES (2, 'b')",
                &none2);
            execute(c, &"INSERT INTO t VALUES (3, 'a')",
                &none2);
            return true;
        });
    match verdict {
        Ok(v) => println("txn_failed_stmt=ok:" + to_string(v)),
        Err(e) => println("txn_failed_stmt=err:"
            + storage_error_kind(&e))
    };
    match query(&mut mem, &"SELECT COUNT(*) AS n FROM t",
            &none()) {
        Ok(rows) => println("txn_rows="
            + value_to_string(&rows[0].values[0])),
        Err(e) => println("txn_rows=err")
    };
    close(&mut mem);
    // yevdb schema survives reopen (unique still enforced).
    var ycfg = config_yevdb(&(dir + "/schema.yevdb"));
    var y1 = match connect(&ycfg) {
        Ok(c) => c,
        Err(e) => { return 1; }
    };
    execute(&mut y1,
        &"CREATE TABLE u (id INTEGER PRIMARY KEY, email TEXT UNIQUE)",
        &none());
    execute(&mut y1, &"INSERT INTO u VALUES (1, 'a@b')",
        &none());
    close(&mut y1);
    var y2 = match connect(&ycfg) {
        Ok(c) => c,
        Err(e) => { return 1; }
    };
    show(&"yevdb_unique_after_reopen", execute(&mut y2,
        &"INSERT INTO u VALUES (2, 'a@b')", &none()));
    close(&mut y2);
    // Migration checksum tamper.
    var mcfg = config_sqlite(&(dir + "/tamper.db"));
    var m1: List<Migration> = [migration_new(1, &"one", [
        "CREATE TABLE z (id INTEGER)"
    ])];
    var mc = match database_open(&mcfg, &m1) {
        Ok(c) => c,
        Err(e) => { return 1; }
    };
    var m1_tampered: List<Migration> = [
        migration_new(1, &"one", [
            "CREATE TABLE z (id INTEGER, extra TEXT)"
        ])
    ];
    match migrate(&mut mc, &m1_tampered, 0) {
        Ok(v) => println("tamper=ok:" + to_string(v)),
        Err(e) => println("tamper=err:"
            + storage_error_kind(&e))
    };
    close(&mut mc);
    // Big-int exact ordering.
    var big = match connect(&config_memory()) {
        Ok(c) => c,
        Err(e) => { return 1; }
    };
    execute(&mut big, &"CREATE TABLE b (v)", &none());
    var bp: List<StorageValue> = [
        value_int(9007199254740993)];
    execute(&mut big, &"INSERT INTO b VALUES (?)", &bp);
    var bp2: List<StorageValue> = [
        value_float(9007199254740992.0)];
    execute(&mut big, &"INSERT INTO b VALUES (?)", &bp2);
    match query(&mut big,
            &"SELECT v FROM b ORDER BY v ASC", &none()) {
        Ok(rows) => println("big_order="
            + rows[0].values[0].kind + ","
            + rows[1].values[0].kind),
        Err(e) => println("big_order=err")
    };
    close(&mut big);
    // KV scale: 3000 keys, hash-index entries.
    let kv_path = dir + "/big.kv";
    var i = 0;
    var puts: List<KvPair> = [];
    while i < 3000 {
        puts.push(KvPair {
            key: "key" + to_string(i),
            value: "v" + to_string(i * 7)
        });
        i = i + 1;
    }
    var no_deletes: List<String> = [];
    kv_apply_batch(&kv_path, &puts, &no_deletes);
    println("kv_big_count=" + to_string(kv_count(&kv_path)));
    println("kv_big_get=" + kv_get(&kv_path, &"key2999"));
    println("kv_big_sorted_first="
        + kv_sorted_keys(&kv_path)[0]);
    return 0;
}
"""


def extra_checks(scratch):
    src = scratch / "extra_probe.yev"
    src.write_text(EXTRA_PROBE.replace(
        "STORAGE_PATH", str(ROOT / "std" / "storage.yev")))
    probe = build(src, scratch / "extra_probe")
    got = parse_lines(run([str(probe), str(scratch)]))
    expected = {
        "fk_create_parent": "ok:0",
        "fk_create_child": "ok:0",
        "fk_violation": "err:Constraint",
        "check_violation": "err:Constraint",
        "fk_ok": "ok:1",
        "child_ok": "ok:1",
        "journal": "wal",
        "wal_backup": "true",
        "mem_fk_refused": "err:Unsupported",
        "mem_check_refused": "err:Unsupported",
        "txn_failed_stmt": "err:SqlError",
        "txn_rows": "1",
        "yevdb_unique_after_reopen": "err:Constraint",
        "tamper": "err:MigrationError",
        "big_order": "float,int",
        "kv_big_count": "3000",
        "kv_big_get": "v20993",
        "kv_big_sorted_first": "key0",
    }
    for label, want in expected.items():
        exact("extra." + label, got.get(label), want)
    c = sqlite3.connect(scratch / "fk-backup.db")
    exact("extra.wal_backup_data",
          c.execute("SELECT COUNT(*) FROM ch").fetchone()[0], 1)
    c.close()
    print(f"extra REF so far: {REF[0]}")


if __name__ == "__main__":
    main()
