#!/usr/bin/env python3
"""Closure batch 11 stage 4 independent reference checks.

SQLite virtual tables verified with Python sqlite3 in
both directions: YEV creates rtree/rtree_i32/fts5 (normal,
contentless, external-content)/fts4/fts3/dbstat and does
R*Tree DML, Python verifies integrity, range queries
against a brute-force model, MATCH after its own inserts,
and dbstat; Python creates, YEV modifies/reads/drops,
Python verifies again. Game: binary replay and net packet
formats decoded by an independent Python implementation
of the documented layout (binascii CRC-32), a Python-
encoded replay decoded by YEV, corruption refusals, and a
two-peer lockstep simulation with latency + loss.
Server: the same router over TLS HTTP/1.1 (Python ssl)
and HTTP/2 (curl/nghttp2), wrong-CA and plain-garbage
connections not killing the server. Plus the outside
trial examples/closure11_stage4.yev.

Usage: python3 scripts/check_closure11_stage4.py
Uses ./target/release/yevc (build it first).
"""
import binascii
import os
import re
import socket
import sqlite3
import ssl
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "release" / "yevc"
CHECKS = 0
FAILURES = []


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def tmp_parent():
    if os.environ.get("TMPDIR"):
        return None
    parent = ROOT / "target" / "check-tmp"
    parent.mkdir(parents=True, exist_ok=True)
    return str(parent)


def build(source, tmp, name):
    src = tmp / f"{name}.yev"
    src.write_text(source)
    exe = tmp / name
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        raise RuntimeError(
            f"build {name} failed:\n"
            f"{result.stdout}{result.stderr}")
    return exe


def run(exe, args=(), timeout=120):
    return subprocess.run(
        [str(exe), *[str(a) for a in args]],
        capture_output=True, text=True, timeout=timeout)


def imp(tmp, unit):
    rel = os.path.relpath(ROOT / "std" / unit, tmp)
    return f'import "{rel}";\n'


def markers(out, expected, label):
    for marker in expected:
        check(marker in out, f"{label} marker {marker!r}",
              out[-2000:])


def integrity(conn, label):
    rows = conn.execute("PRAGMA integrity_check").fetchall()
    check(rows == [("ok",)], f"{label} integrity_check",
          str(rows))


# ---------------------------------------------------------------- sqlite

SQLITE_YEV = r'''
__IMPORT__
fn mark(name: &String, ok: Bool, err: &String) -> Int {
    println(name + " " + to_string(ok) + " " + err);
    return 0;
}
fn main() -> Int {
    var db = sqlitew_create(&arg(1), 512);
    mark(&"open", db.ok, &db.error);
    mark(&"bad_module", !sqlitew_create_virtual_table(
        &mut db, &"x", &"banana", &"a"), &db.error);
    mark(&"bad_rtree", !sqlitew_create_virtual_table(
        &mut db, &"x", &"rtree", &"id, x0"), &db.error);
    mark(&"bad_detail", !sqlitew_create_virtual_table(
        &mut db, &"x", &"fts5", &"a, detail=banana"),
        &db.error);
    mark(&"bad_tokenizer", !sqlitew_create_virtual_table(
        &mut db, &"x", &"fts5", &"a, tokenize='banana'"),
        &db.error);
    mark(&"create_r", sqlitew_create_virtual_table(
        &mut db, &"r", &"rtree",
        &"id, x0, x1, y0, y1, +label"), &db.error);
    var rows: List<List<SqliteValue>> = [];
    var i = 0;
    while i < 300 {
        rows.push([sqlitew_int(i),
            sqlitew_real(toFloat(i) * 0.5),
            sqlitew_real(toFloat(i) * 0.5 + 1.25),
            sqlitew_real(toFloat(i % 23)),
            sqlitew_real(toFloat(i % 23) + 2.0),
            sqlitew_text(&("L" + to_string(i)))]);
        i = i + 1;
    }
    var r = sqlitew_insert_many(&mut db, &"r", rows);
    mark(&"insert_many", r.ok && r.changes == 300,
        &r.error);
    r = sqlitew_insert(&mut db, &"r",
        [sqlitew_int(7), sqlitew_real(0.0),
         sqlitew_real(1.0), sqlitew_real(0.0),
         sqlitew_real(1.0), sqlitew_text(&"dup")]);
    mark(&"dup_rejected", !r.ok, &r.error);
    r = sqlitew_insert(&mut db, &"r",
        [sqlitew_int(400), sqlitew_real(5.0),
         sqlitew_real(1.0), sqlitew_real(0.0),
         sqlitew_real(1.0), sqlitew_text(&"bad")]);
    mark(&"constraint_rejected", !r.ok, &r.error);
    r = sqlitew_insert_cols(&mut db, &"r",
        ["x0", "x1", "y0", "y1", "label"],
        [sqlitew_real(1000.0), sqlitew_real(1001.0),
         sqlitew_real(0.0), sqlitew_real(1.0),
         sqlitew_text(&"auto")]);
    mark(&"auto_id", r.ok && r.rowid == 300, &r.error);
    r = sqlitew_update_where(&mut db, &"r", &"id", DB_OP_EQ,
        sqlitew_int(10),
        ["x0", "x1", "label"],
        [sqlitew_real(2000.0), sqlitew_real(2001.0),
         sqlitew_text(&"moved")]);
    mark(&"update", r.ok && r.changes == 1, &r.error);
    r = sqlitew_delete_where(&mut db, &"r", &"id", DB_OP_GE,
        sqlitew_int(290));
    mark(&"delete", r.ok && r.changes == 11, &r.error);
    println("r_count " + to_string(sqlitew_count(&mut db, &"r")));
    mark(&"create_ri", sqlitew_create_virtual_table(
        &mut db, &"ri", &"rtree_i32", &"id, x0, x1"),
        &db.error);
    r = sqlitew_insert(&mut db, &"ri",
        [sqlitew_int(1), sqlitew_int(-5), sqlitew_int(5)]);
    mark(&"ri_insert", r.ok, &r.error);
    mark(&"create_f", sqlitew_create_virtual_table(
        &mut db, &"f", &"fts5", &"title, body"), &db.error);
    mark(&"create_fc", sqlitew_create_virtual_table(
        &mut db, &"fc", &"fts5", &"x, content=''"),
        &db.error);
    mark(&"create_content", sqlitew_create_table(
        &mut db, &"ext",
        [sqlitew_column(&"id", &"INTEGER"),
         sqlitew_column(&"x", &"TEXT")], ["id"]), &db.error);
    r = sqlitew_insert(&mut db, &"ext",
        [sqlitew_int(1), sqlitew_text(&"alpha beta")]);
    mark(&"ext_insert", r.ok, &r.error);
    mark(&"create_fe", sqlitew_create_virtual_table(
        &mut db, &"fe", &"fts5",
        &"x, content=ext, content_rowid=id"), &db.error);
    mark(&"create_f4", sqlitew_create_virtual_table(
        &mut db, &"f4", &"fts4", &"a, b"), &db.error);
    mark(&"create_f3", sqlitew_create_virtual_table(
        &mut db, &"f3", &"fts3", &"a"), &db.error);
    mark(&"create_d", sqlitew_create_virtual_table(
        &mut db, &"d", &"dbstat", &""), &db.error);
    r = sqlitew_insert(&mut db, &"f",
        [sqlitew_text(&"t"), sqlitew_text(&"b")]);
    mark(&"fts_insert_refused", !r.ok, &r.error);
    println("fc_rows " + to_string(
        sqlitew_rows(&mut db, &"fc").len())
        + " err=" + db.error);
    println("d_rows " + to_string(
        sqlitew_rows(&mut db, &"d").len())
        + " err=" + db.error);
    mark(&"vacuum", sqlitew_vacuum(&mut db), &db.error);
    mark(&"rename_r", sqlitew_rename_table(
        &mut db, &"r", &"r2"), &db.error);
    mark(&"rename_f", sqlitew_rename_table(
        &mut db, &"f", &"docs"), &db.error);
    mark(&"drop_f4", sqlitew_drop_table(&mut db, &"f4"),
        &db.error);
    println("r2_count "
        + to_string(sqlitew_count(&mut db, &"r2")));
    mark(&"close", sqlitew_close(&mut db), &db.error);
    return 0;
}
'''

SQLITE_PY_MODIFY = r'''
__IMPORT__
fn mark(name: &String, ok: Bool, err: &String) -> Int {
    println(name + " " + to_string(ok) + " " + err);
    return 0;
}
fn main() -> Int {
    var db = sqlitew_open(&arg(1));
    mark(&"open", db.ok, &db.error);
    println("pr_count "
        + to_string(sqlitew_count(&mut db, &"pr")));
    var r = sqlitew_insert(&mut db, &"pr",
        [sqlitew_int(999), sqlitew_real(50.25),
         sqlitew_real(51.25), sqlitew_real(0.0),
         sqlitew_real(1.0), sqlitew_text(&"yev")]);
    mark(&"pr_insert", r.ok, &r.error);
    r = sqlitew_update_where(&mut db, &"pr", &"id",
        DB_OP_EQ, sqlitew_int(3), ["label"],
        [sqlitew_text(&"renamed")]);
    mark(&"pr_update_aux", r.ok && r.changes == 1,
        &r.error);
    r = sqlitew_delete_where(&mut db, &"pr", &"id",
        DB_OP_EQ, sqlitew_int(4));
    mark(&"pr_delete", r.ok && r.changes == 1, &r.error);
    let frows = sqlitew_rows(&mut db, &"pf");
    println("pf_rows " + to_string(frows.len()));
    if frows.len() > 0 {
        println("pf_first " + to_string(frows[0].rowid)
            + " " + frows[0].record.values[0].s);
    }
    mark(&"drop_d", sqlitew_drop_table(&mut db, &"pd"),
        &db.error);
    mark(&"vacuum", sqlitew_vacuum(&mut db), &db.error);
    mark(&"close", sqlitew_close(&mut db), &db.error);
    return 0;
}
'''


def sqlite_checks(tmp):
    db_path = tmp / "yev_vtab.db"
    exe = build(SQLITE_YEV.replace(
        "__IMPORT__", imp(tmp, "sqlite_write.yev")),
        tmp, "sqlite_yev_vtab")
    result = run(exe, [db_path])
    out = result.stdout + result.stderr
    check(result.returncode == 0, "sqlite yev exit 0", out)
    markers(out, [
        "bad_module true", "bad_rtree true",
        "bad_detail true", "bad_tokenizer true",
        "create_r true", "insert_many true",
        "dup_rejected true", "constraint_rejected true",
        "auto_id true", "update true", "delete true",
        "r_count 290", "create_ri true", "ri_insert true",
        "create_f true", "create_fc true",
        "create_fe true", "create_f4 true",
        "create_f3 true", "create_d true",
        "fts_insert_refused true", "vacuum true",
        "rename_r true", "rename_f true", "drop_f4 true",
        "r2_count 290",
    ], "sqlite yev")
    check("no such module: banana" in out,
          "sqlite unknown module message", out)
    check("UNIQUE constraint failed: r.id" in out,
          "sqlite rtree dup message", out)
    check("rtree constraint failed: r.(x0<=x1)" in out,
          "sqlite rtree constraint message", out)
    check("contentless FTS table stores no content" in out,
          "sqlite contentless rows refusal", out)
    # Closure batch 18: dbstat rows are computed from
    # the page image instead of refused.
    d_rows = re.search(r"d_rows (\d+) err=\n", out)
    check(d_rows is not None
          and int(d_rows.group(1)) > 10,
          "sqlite dbstat rows readable", out)

    conn = sqlite3.connect(db_path)
    integrity(conn, "yev-created vtab")
    # Brute-force model of the surviving rtree rows.
    model = {}
    for i in range(290):
        model[i] = (i * 0.5, i * 0.5 + 1.25, i % 23,
                    i % 23 + 2.0, f"L{i}")
    model[10] = (2000.0, 2001.0, 10.0, 12.0, "moved")
    got = {row[0]: row[1:] for row in conn.execute(
        "SELECT * FROM r2")}
    check(got == model, "yev rtree rows match model",
          f"{len(got)} vs {len(model)}")
    for lo, hi in ((25.0, 40.0), (0.0, 10.0),
                   (100.0, 145.0)):
        expected = sorted(
            i for i, (x0, x1, y0, y1, _l) in model.items()
            if x0 >= lo and x1 <= hi and y0 >= 0
            and y1 <= 25)
        rows = [r[0] for r in conn.execute(
            "SELECT id FROM r2 WHERE x0>=? AND x1<=? "
            "AND y0>=0 AND y1<=25 ORDER BY id", (lo, hi))]
        check(rows == expected,
              f"yev rtree range {lo}-{hi}",
              f"{rows[:5]} vs {expected[:5]}")
    check(conn.execute("SELECT * FROM ri").fetchall()
          == [(1, -5, 5)], "yev rtree_i32 row")
    # SQLite now owns the FTS tables YEV created.
    conn.execute(
        "INSERT INTO docs(rowid,title,body) VALUES "
        "(1,'hello world','the quick brown fox'),"
        "(2,'other','lazy dog sleeps')")
    conn.execute(
        "INSERT INTO fc(rowid,x) VALUES (1,'gamma delta')")
    conn.execute("INSERT INTO fe(fe) VALUES('rebuild')")
    conn.execute(
        "INSERT INTO f3(rowid,a) VALUES (1,'epsilon zeta')")
    conn.commit()
    check(conn.execute(
        "SELECT rowid FROM docs WHERE docs MATCH 'quick'"
    ).fetchall() == [(1,)], "yev fts5 MATCH by Python")
    check(conn.execute(
        "SELECT rowid FROM fc WHERE fc MATCH 'gamma'"
    ).fetchall() == [(1,)], "yev fts5 contentless MATCH")
    check(conn.execute(
        "SELECT rowid, x FROM fe WHERE fe MATCH 'alpha'"
    ).fetchall() == [(1, "alpha beta")],
        "yev fts5 external-content MATCH")
    check(conn.execute(
        "SELECT rowid FROM f3 WHERE f3 MATCH 'epsilon'"
    ).fetchall() == [(1,)], "yev fts3 MATCH by Python")
    check(conn.execute(
        "SELECT count(*) FROM d").fetchone()[0] > 10,
        "yev dbstat queryable by Python")
    names = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_schema")}
    check("f4" not in names and "f4_content" not in names
          and "f4_segments" not in names,
          "yev drop fts4 removed shadows", str(names))
    check("docs_data" in names and "r2_node" in names,
          "yev rename moved shadows", str(names))
    integrity(conn, "yev-created after Python DML")
    conn.close()

    # Python-created, YEV modifies.
    py_path = tmp / "py_vtab.db"
    conn = sqlite3.connect(py_path)
    conn.execute("PRAGMA page_size=512")
    conn.execute(
        "CREATE VIRTUAL TABLE pr USING rtree"
        "(id,x0,x1,y0,y1,+label)")
    conn.executemany(
        "INSERT INTO pr VALUES (?,?,?,?,?,?)",
        [(i, i, i + 1, i % 7, i % 7 + 1, f"P{i}")
         for i in range(120)])
    conn.execute(
        "CREATE VIRTUAL TABLE pf USING fts5(title, body)")
    conn.execute(
        "INSERT INTO pf(rowid,title,body) VALUES "
        "(1,'first doc','body one'),(2,'second','body two')")
    conn.execute("CREATE VIRTUAL TABLE pd USING dbstat")
    conn.commit()
    conn.close()
    exe = build(SQLITE_PY_MODIFY.replace(
        "__IMPORT__", imp(tmp, "sqlite_write.yev")),
        tmp, "sqlite_py_vtab")
    result = run(exe, [py_path])
    out = result.stdout + result.stderr
    check(result.returncode == 0, "sqlite py-modify exit",
          out)
    markers(out, [
        "pr_count 120", "pr_insert true",
        "pr_update_aux true", "pr_delete true",
        "pf_rows 2", "pf_first 1 first doc",
        "drop_d true", "vacuum true",
    ], "sqlite py-modify")
    conn = sqlite3.connect(py_path)
    integrity(conn, "py-created yev-modified")
    check(conn.execute("SELECT count(*) FROM pr").fetchone()
          == (120,), "py rtree count after YEV DML")
    check(conn.execute(
        "SELECT label FROM pr WHERE id=999").fetchall()
        == [("yev",)], "py rtree YEV insert visible")
    check(conn.execute(
        "SELECT label FROM pr WHERE id=3").fetchall()
        == [("renamed",)], "py rtree aux update visible")
    check(conn.execute(
        "SELECT count(*) FROM pr WHERE x0>=50 AND x1<=52"
    ).fetchone() == (3,),
        "py rtree range after YEV rebuild")
    check(conn.execute(
        "SELECT rowid FROM pf WHERE pf MATCH 'body'"
    ).fetchall() == [(1,), (2,)],
        "py fts5 MATCH after YEV vacuum")
    check(conn.execute(
        "SELECT count(*) FROM sqlite_schema WHERE name='pd'"
    ).fetchone() == (0,), "py dbstat dropped by YEV")
    conn.close()


# ---------------------------------------------------------------- game

GAME_YEV = r'''
__IMPORT__
fn hex_of(data: &String) -> String {
    let digits = "0123456789abcdef";
    var out = "";
    var i = 0;
    while i < data.len() {
        let b = data.byte_at(i);
        out = out + digits.slice(b / 16, b / 16 + 1)
            + digits.slice(b % 16, b % 16 + 1);
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    var frames: List<GameInput> = [];
    var i = 0;
    while i < 200 {
        var input = game_input_new();
        if i < 80 {
            input.buttons = 2;
            input.axis_x = 1.0;
        } else if i < 120 {
            input.buttons = 18;
            input.axis_x = 0.5;
            input.axis_y = 0.0 - 0.25;
        } else {
            input.buttons = 0;
        }
        frames.push(input);
        i = i + 1;
    }
    let data = game_replay_encode_binary(&frames, 4242);
    println("replay_hex " + hex_of(&data));
    let back = game_replay_decode_binary(&data);
    println("replay_ok " + to_string(back.ok)
        + " seed " + to_string(back.seed)
        + " n " + to_string(back.frames.len())
        + " b100 " + to_string(back.frames[100].buttons));
    // Corruption refusals.
    var flipped = data.slice(0, 20)
        + byte_string(data.byte_at(20) ^ 1)
        + data.slice(21, data.len());
    println("flip_refused " + to_string(
        !game_replay_decode_binary(&flipped).ok));
    println("trunc_refused " + to_string(
        !game_replay_decode_binary(
            &data.slice(0, data.len() - 3)).ok));
    println("trail_refused " + to_string(
        !game_replay_decode_binary(&(
            data + byte_string(0))).ok));
    // Python-encoded replay from file.
    let py_data = match read_file(&arg(1)) {
        Ok(c) => c, Err(e) => ""
    };
    let py_back = game_replay_decode_binary(&py_data);
    println("py_replay_ok " + to_string(py_back.ok)
        + " seed " + to_string(py_back.seed)
        + " n " + to_string(py_back.frames.len()));
    if py_back.frames.len() == 5 {
        println("py_replay_last "
            + to_string(py_back.frames[4].buttons) + " "
            + to_string(py_back.frames[4].axis_x));
    }
    // Net packet wire bytes for the Python decoder.
    var session = game_net_session_new(7, 9, 2, 8);
    var packet = game_net_local_input(&mut session,
        &game_input_from_buttons(18));
    packet = game_net_local_input(&mut session,
        &game_input_from_buttons(2));
    println("packet_hex "
        + hex_of(&game_net_packet_encode(&packet)));
    let wire = game_net_packet_encode(&packet);
    let decoded = game_net_packet_decode(&wire);
    println("packet_ok " + to_string(decoded.ok)
        + " sender " + to_string(decoded.packet.sender)
        + " seq " + to_string(decoded.packet.seq)
        + " inputs "
        + to_string(decoded.packet.inputs.len()));
    // Two-peer lockstep: 3-tick latency, every 5th packet
    // dropped (redundancy must recover), changing inputs
    // force prediction + rollback.
    var alice = game_net_session_new(1, 2, 2, 16);
    var bob = game_net_session_new(2, 1, 2, 16);
    var queue_a: List<GameNetPacket> = [];
    var queue_b: List<GameNetPacket> = [];
    var due_a: List<Int> = [];
    var due_b: List<Int> = [];
    var rollbacks = 0;
    var stalls = 0;
    var tick = 0;
    while tick < 90 {
        var in_a = game_input_new();
        in_a.buttons = if tick % 11 == 0 { 16 } else { 2 };
        var in_b = game_input_new();
        in_b.buttons = if tick % 13 == 0 { 32 } else { 1 };
        let pa = game_net_local_input(&mut alice, &in_a);
        let pb = game_net_local_input(&mut bob, &in_b);
        if tick % 5 != 4 {
            queue_b.push(pa);
            due_b.push(tick + 3);
            queue_a.push(pb);
            due_a.push(tick + 3);
        }
        var q = 0;
        while q < queue_a.len() {
            if due_a[q] == tick {
                let event = game_net_receive(
                    &mut alice, &queue_a[q]);
                if event.action == "rollback" {
                    rollbacks = rollbacks + 1;
                }
            }
            q = q + 1;
        }
        q = 0;
        while q < queue_b.len() {
            if due_b[q] == tick {
                let event = game_net_receive(
                    &mut bob, &queue_b[q]);
                if event.action == "rollback" {
                    rollbacks = rollbacks + 1;
                }
            }
            q = q + 1;
        }
        var adv = game_net_advance(&mut alice);
        if adv.action == "stall" {
            stalls = stalls + 1;
        }
        adv = game_net_advance(&mut bob);
        if adv.action == "stall" {
            stalls = stalls + 1;
        }
        tick = tick + 1;
    }
    println("net rollbacks " + to_string(rollbacks)
        + " stalls " + to_string(stalls)
        + " confirmed_a " + to_string(alice.confirmed_frame)
        + " confirmed_b " + to_string(bob.confirmed_frame)
        + " desync " + to_string(alice.desynced)
        + "/" + to_string(bob.desynced));
    // Stall decision: window 0, no remote input beyond
    // the primed delay frames.
    var solo = game_net_session_new(1, 2, 1, 0);
    game_net_local_input(&mut solo,
        &game_input_from_buttons(2));
    game_net_local_input(&mut solo,
        &game_input_from_buttons(2));
    game_net_local_input(&mut solo,
        &game_input_from_buttons(2));
    var adv2 = game_net_advance(&mut solo);
    println("solo_first " + adv2.action);
    adv2 = game_net_advance(&mut solo);
    println("solo_second " + adv2.action
        + " pred " + to_string(adv2.predicted));
    adv2 = game_net_advance(&mut solo);
    println("solo_third " + adv2.action);
    // Desync: forged checksum for a confirmed frame.
    var forged = game_net_local_input(&mut bob,
        &game_input_from_buttons(1));
    forged.state_checksum = 12345;
    forged.checksum_frame = 10;
    let fevent = game_net_receive(&mut alice, &forged);
    println("forged_action " + fevent.action);
    // Peer left + timeout decisions.
    var bye = GameNetPacket {
        kind: GAME_NET_BYE, sender: 2, seq: 999, ack: 0,
        ack_bits: 0, frame: 0, inputs: [],
        checksum_frame: 0, state_checksum: 0
    };
    var carol = game_net_session_new(1, 2, 2, 8);
    let bevent = game_net_receive(&mut carol, &bye);
    println("bye_action " + bevent.action
        + " advance " + game_net_advance(&mut carol).action);
    println("timeout " + to_string(
        game_net_peer_timed_out(1000, 4001, 3000))
        + " " + to_string(
            game_net_peer_timed_out(1000, 4000, 3000)));
    return 0;
}
'''


def varint_encode(value):
    out = b""
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out += bytes([byte | 0x80])
        else:
            out += bytes([byte])
            return out


def varint_decode(data, pos):
    value = shift = 0
    while True:
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7


def zigzag(value):
    return (value << 1) if value >= 0 else ((-value) << 1) - 1


def unzigzag(value):
    return value // 2 if value % 2 == 0 else -((value + 1) // 2)


def py_encode_replay(frames, seed):
    out = b"YEVR" + bytes([2, 1]) + struct.pack(
        "<II", len(frames), seed)
    i = 0
    while i < len(frames):
        run = 1
        while i + run < len(frames) \
                and frames[i + run] == frames[i]:
            run += 1
        buttons, ax, ay = frames[i]
        out += varint_encode(run) + varint_encode(buttons) \
            + varint_encode(zigzag(ax)) \
            + varint_encode(zigzag(ay))
        i += run
    out += struct.pack("<I", binascii.crc32(out) & 0xFFFFFFFF)
    return out


def game_checks(tmp):
    py_frames = [(2, 1000, 0)] * 3 + [(18, 500, -250)] * 2
    py_path = tmp / "py_replay.bin"
    py_path.write_bytes(py_encode_replay(py_frames, 99))
    exe = build(GAME_YEV.replace(
        "__IMPORT__", imp(tmp, "game.yev")), tmp, "game")
    result = run(exe, [py_path])
    out = result.stdout + result.stderr
    check(result.returncode == 0, "game exit 0", out)
    markers(out, [
        "replay_ok true seed 4242 n 200 b100 18",
        "flip_refused true", "trunc_refused true",
        "trail_refused true",
        "py_replay_ok true seed 99 n 5",
        "py_replay_last 18 0.5",
        "packet_ok true sender 7 seq 2 inputs 4",
        "solo_first simulate",
        "solo_second simulate pred true",
        "solo_third stall",
        "forged_action desync",
        "bye_action peer_left advance peer_left",
        "timeout true false",
    ], "game")
    net_line = [l for l in out.splitlines()
                if l.startswith("net rollbacks")]
    check(len(net_line) == 1, "game net line", out)
    if net_line:
        parts = net_line[0].split()
        rollbacks = int(parts[2])
        confirmed_a = int(parts[6])
        confirmed_b = int(parts[8])
        check(rollbacks > 0, "game net rollbacks happened",
              net_line[0])
        check(confirmed_a >= 80 and confirmed_b >= 80,
              "game net confirmed advanced despite loss",
              net_line[0])
        check(parts[10] == "false/false",
              "game net no desync", net_line[0])
    # Independent Python decode of the YEV replay.
    hex_line = [l.split()[1] for l in out.splitlines()
                if l.startswith("replay_hex ")][0]
    data = bytes.fromhex(hex_line)
    check(data[:4] == b"YEVR" and data[4] == 2
          and data[5] == 1, "py replay header")
    count, seed = struct.unpack_from("<II", data, 6)
    check((count, seed) == (200, 4242), "py replay count/seed")
    check(binascii.crc32(data[:-4]) & 0xFFFFFFFF
          == struct.unpack_from("<I", data, len(data) - 4)[0],
          "py replay crc32")
    pos, frames = 14, []
    while len(frames) < count:
        run_len, pos = varint_decode(data, pos)
        buttons, pos = varint_decode(data, pos)
        ax, pos = varint_decode(data, pos)
        ay, pos = varint_decode(data, pos)
        frames += [(buttons, unzigzag(ax), unzigzag(ay))] \
            * run_len
    check(pos == len(data) - 4, "py replay exact length")
    check(frames[0] == (2, 1000, 0)
          and frames[100] == (18, 500, -250)
          and frames[199] == (0, 0, 0),
          "py replay frames match", str(frames[::50]))
    # Independent Python decode of the net packet.
    hex_line = [l.split()[1] for l in out.splitlines()
                if l.startswith("packet_hex ")][0]
    data = bytes.fromhex(hex_line)
    check(data[:4] == b"YEVN" and data[4] == 1
          and data[5] == 1, "py packet header")
    sender = struct.unpack_from("<H", data, 6)[0]
    seq, ack, bits, frame = struct.unpack_from(
        "<IIII", data, 8)
    count = data[24]
    check((sender, seq, frame, count) == (7, 2, 0, 4),
          "py packet fields", f"{sender} {seq} {frame} {count}")
    check(binascii.crc32(data[:-4]) & 0xFFFFFFFF
          == struct.unpack_from("<I", data, len(data) - 4)[0],
          "py packet crc32")
    pos, inputs = 33, []
    for _ in range(count):
        buttons, pos = varint_decode(data, pos)
        ax, pos = varint_decode(data, pos)
        ay, pos = varint_decode(data, pos)
        inputs.append((buttons, unzigzag(ax), unzigzag(ay)))
    check(inputs == [(0, 0, 0), (0, 0, 0), (18, 1000, 0),
                     (2, 1000, 0)],
          "py packet inputs (primed delay + redundancy)",
          str(inputs))


# ---------------------------------------------------------------- server

SERVER_YEV = r'''
__IMPORT__
fn hello(req: ServerRequest) -> ServerResponse {
    return server_text(200, &("hello "
        + server_param(&req, &"name") + " q="
        + server_query_param(&req, &"q") + " host="
        + server_header(&req, &"host")));
}
fn echo(req: ServerRequest) -> ServerResponse {
    var resp = server_text(201, &req.body);
    server_response_header(&mut resp, &"X-Echo", &"yes");
    return resp;
}
fn parse_port(text: &String) -> Int {
    var v = 0;
    var i = 0;
    while i < text.len() {
        v = v * 10 + (text.byte_at(i) - 48);
        i = i + 1;
    }
    return v;
}
fn main() -> Int {
    var srv = server_new();
    server_get(&mut srv, &"/hello/:name", hello);
    server_post(&mut srv, &"/echo", echo);
    let cert = match read_file(&arg(2)) {
        Ok(c) => c, Err(e) => ""
    };
    let key = match read_file(&arg(3)) {
        Ok(c) => c, Err(e) => ""
    };
    var config = tls_server_config(&cert, &key, &"");
    let options = server_options();
    let ok = server_serve_tls_concurrent_n(
        &srv, parse_port(&arg(1)), &config, 4, &options);
    println("serve " + to_string(ok));
    return 0;
}
'''


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def server_checks(tmp):
    cert_dir = tmp / "tls"
    cert_dir.mkdir()

    def openssl(*args):
        result = subprocess.run(
            ["openssl", *args], cwd=cert_dir,
            capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            raise RuntimeError(
                f"openssl {args}: {result.stderr}")

    openssl("req", "-x509", "-newkey", "rsa:2048",
            "-keyout", "ca.key", "-out", "ca.crt",
            "-days", "2", "-nodes", "-subj", "/CN=YEV Test CA")
    openssl("req", "-newkey", "rsa:2048",
            "-keyout", "server.key", "-out", "server.csr",
            "-nodes", "-subj", "/CN=localhost")
    (cert_dir / "ext.txt").write_text(
        "subjectAltName=DNS:localhost,IP:127.0.0.1\n")
    openssl("x509", "-req", "-in", "server.csr",
            "-CA", "ca.crt", "-CAkey", "ca.key",
            "-CAcreateserial", "-out", "server.crt",
            "-days", "2", "-extfile", "ext.txt")
    exe = build(SERVER_YEV.replace(
        "__IMPORT__", imp(tmp, "server.yev")), tmp, "server")
    port = free_port()
    proc = subprocess.Popen(
        [str(exe), str(port), str(cert_dir / "server.crt"),
         str(cert_dir / "server.key")],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    try:
        deadline = time.time() + 30
        while True:
            try:
                probe = socket.create_connection(
                    ("127.0.0.1", port), timeout=0.2)
                probe.close()
                break
            except OSError:
                if time.time() > deadline:
                    raise RuntimeError("server did not start")
                time.sleep(0.1)
        # The probe above consumed one of the 4
        # connections (handshake failure counts).
        ctx = ssl.create_default_context(
            cafile=str(cert_dir / "ca.crt"))
        ctx.set_alpn_protocols(["http/1.1"])
        conn = ctx.wrap_socket(
            socket.create_connection(
                ("127.0.0.1", port), timeout=5),
            server_hostname="localhost")
        check(conn.selected_alpn_protocol() == "http/1.1",
              "server TLS ALPN http/1.1")
        conn.sendall(
            b"POST /echo HTTP/1.1\r\nHost: localhost\r\n"
            b"Transfer-Encoding: chunked\r\n"
            b"Connection: keep-alive\r\n\r\n"
            b"5\r\nhello\r\n0\r\n\r\n"
            b"GET /hello/world?q=1 HTTP/1.1\r\n"
            b"Host: localhost\r\nConnection: close\r\n\r\n")
        data = b""
        while True:
            chunk = conn.recv(4096)
            if not chunk:
                break
            data += chunk
        conn.close()
        text = data.decode()
        check("201 Created" in text and "X-Echo: yes" in text
              and "hello world q=1 host=localhost" in text,
              "server TLS h1 chunked+keepalive+route", text)
        # HTTP/2 via curl/nghttp2 (independent client).
        result = subprocess.run(
            ["curl", "-sS", "--http2", "--cacert",
             str(cert_dir / "ca.crt"), "-i",
             f"https://localhost:{port}/hello/h2world?q=2"],
            capture_output=True, text=True, timeout=30)
        check(result.returncode == 0
              and "HTTP/2 200" in result.stdout
              and "hello h2world q=2" in result.stdout,
              "server TLS h2 GET via curl",
              result.stdout + result.stderr)
        # Wrong CA: handshake must fail; server survives
        # (this is the 4th connection, then it returns).
        wrong = ssl.create_default_context()
        try:
            wrong.wrap_socket(
                socket.create_connection(
                    ("127.0.0.1", port), timeout=5),
                server_hostname="localhost")
            check(False, "server TLS wrong CA rejected")
        except (ssl.SSLError, TimeoutError,
                ConnectionResetError, EOFError):
            check(True, "server TLS wrong CA rejected")
        out, _ = proc.communicate(timeout=15)
        check("serve true" in out,
              "server TLS concurrent served 4 connections",
              out)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate()


def trial_checks(tmp):
    exe = tmp / "trial"
    result = subprocess.run(
        [str(YEVC), "build",
         str(ROOT / "examples" / "closure11_stage4.yev"),
         "-o", str(exe)],
        capture_output=True, text=True, timeout=300)
    check(result.returncode == 0, "trial builds",
          result.stdout + result.stderr)
    db_path = tmp / "trial.db"
    result = run(exe, [db_path])
    out = result.stdout + result.stderr
    check(result.returncode == 0, "trial runs", out)
    markers(out, [
        "rtree inserted 2 count 2",
        "fts5 created for SQLite MATCH",
        "replay binary 27 bytes, decoded true frames 120",
        "net confirmed alice 21 bob 21 desynced false/false",
        "server routes 1",
    ], "trial")
    conn = sqlite3.connect(db_path)
    integrity(conn, "trial db")
    check(conn.execute(
        "SELECT label FROM places ORDER BY id").fetchall()
        == [("cairo",), ("london",)], "trial rtree rows")
    conn.execute(
        "INSERT INTO docs VALUES ('t','quick brown fox')")
    conn.commit()
    check(conn.execute(
        "SELECT title FROM docs WHERE docs MATCH 'quick'"
    ).fetchall() == [("t",)], "trial fts5 MATCH")
    conn.close()


def main():
    if not YEVC.exists():
        print(f"yevc missing at {YEVC}; build release first")
        return 1
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as tmp_name:
        tmp = Path(tmp_name)
        sqlite_checks(tmp)
        game_checks(tmp)
        server_checks(tmp)
        trial_checks(tmp)
    print(f"closure11 stage4 checks={CHECKS} "
          f"failures={len(FAILURES)}")
    if FAILURES:
        print("failed:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
