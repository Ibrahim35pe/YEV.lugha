#!/usr/bin/env python3
"""Closure batch 24 track E check: stage-6 smallest tails.

1. -shm wal-index inspection / provably-stale recovery
   (std/sqlite_write.yev) against real Python sqlite3 WAL
   fixtures: a live connection's index classifies "current"
   and is never removed; garbage and foreign-salt indexes
   classify stale and are removed; a torn first header copy
   falls back to the duplicate; mxFrame past the WAL's valid
   frames is reported but not removed; a synthetic
   big-endian index parses.
2. Constant-time credential checks (std/server.yev) via the
   outside-trial example, plus a source audit that the MQTT
   broker username/password check no longer short-circuits
   (behavioural broker regressions run separately).
"""
import os
import shutil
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


def run_example(cwd):
    r = subprocess.run(
        [YEVC, "run", os.path.join(ROOT, "examples",
                                   "closure24_e.yev")],
        capture_output=True, text=True, cwd=cwd)
    if r.returncode != 0:
        raise AssertionError(
            f"example rc={r.returncode}\n{r.stdout}\n{r.stderr}")
    out = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return out


def make_wal_db(path, rows):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE t(x)")
    conn.executemany("INSERT INTO t VALUES (?)",
                     [(i,) for i in rows])
    conn.commit()
    return conn


def wal_checksum(data, endian):
    s1 = s2 = 0
    for i in range(0, len(data), 8):
        x, y = struct.unpack(endian + "II", data[i:i + 8])
        s1 = (s1 + x + s2) & 0xFFFFFFFF
        s2 = (s2 + y + s1) & 0xFFFFFFFF
    return s1, s2


def main():
    with tempfile.TemporaryDirectory(dir=_tmp_parent()) as td:
        # --- absent ---
        out = run_example(td)
        check(out["classification"] == "absent", "absent shm")
        check(out["recover"] == "absent", "absent recover no-op")

        # --- live connection: current, never removed ---
        db = os.path.join(td, "closure24_e.db")
        conn = make_wal_db(db, range(5))
        conn.execute("BEGIN")
        conn.execute("SELECT count(*) FROM t").fetchone()
        check(os.path.exists(db + "-shm"), "live shm exists")
        shm_before = open(db + "-shm", "rb").read()
        out = run_example(td)
        check(out["present"] == "true", "live present")
        check(out["classification"] == "current",
              "live classification", out)
        check(out["header_valid"] == "true", "live header valid")
        check(out["little_endian"] == "true", "live LE header")
        check(int(out["mx_frame"]) >= 1, "live mx_frame", out)
        check(int(out["mx_frame"])
              == int(out["wal_valid_frames"]),
              "mx_frame == wal valid frames", out)
        check(out["wal_salt_match"] == "true", "live salt match")
        check(int(out["page_size"]) == 4096, "live page size")
        marks = [int(v) for v in out["read_marks"].split(",")]
        check(len(marks) == 6 and int(out["mx_frame"]) in marks,
              "read marks carry mx_frame", out)
        check(out["recover"] == "current",
              "recover refuses live index")
        check(os.path.exists(db + "-shm")
              and open(db + "-shm", "rb").read() == shm_before,
              "live shm untouched")
        conn.execute("ROLLBACK")
        # Snapshot the WAL generation before closing (close
        # checkpoints and removes -wal/-shm).
        wal_bytes = open(db + "-wal", "rb").read()
        shm_bytes = open(db + "-shm", "rb").read()
        conn.close()

        def restore(wal=wal_bytes, shm=shm_bytes):
            open(db + "-wal", "wb").write(wal)
            if shm is None:
                if os.path.exists(db + "-shm"):
                    os.remove(db + "-shm")
            else:
                open(db + "-shm", "wb").write(shm)

        # --- stale-invalid: garbage index removed ---
        restore(shm=b"\xde\xad\xbe\xef" * 64)
        out = run_example(td)
        check(out["classification"] == "stale-invalid",
              "garbage classification", out)
        check(out["recover"] == "stale-invalid",
              "garbage recovered")
        check(not os.path.exists(db + "-shm"),
              "garbage shm removed")
        check(out["after"] == "absent", "after garbage absent")
        c2 = sqlite3.connect(db)
        check(c2.execute("SELECT count(*) FROM t").fetchone()[0]
              == 5, "sqlite3 reopens after stale recovery")
        c2.close()

        # --- stale-salt: another database's valid index ---
        other = os.path.join(td, "other.db")
        oc = make_wal_db(other, range(3))
        oc.execute("BEGIN")
        oc.execute("SELECT count(*) FROM t").fetchone()
        foreign_shm = open(other + "-shm", "rb").read()
        oc.execute("ROLLBACK")
        oc.close()
        restore(shm=foreign_shm)
        out = run_example(td)
        check(out["header_valid"] == "true",
              "foreign header itself valid", out)
        check(out["classification"] == "stale-salt",
              "foreign salt classification", out)
        check(not os.path.exists(db + "-shm"),
              "foreign shm removed")

        # --- torn first header: duplicate copy wins ---
        torn = bytearray(shm_bytes)
        torn[20] ^= 0xFF  # inside first copy, breaks checksum
        restore(shm=bytes(torn))
        out = run_example(td)
        check(out["header_valid"] == "false",
              "torn first header invalid", out)
        check(out["classification"] == "current",
              "duplicate header classifies current", out)
        check(os.path.exists(db + "-shm"),
              "torn-but-current shm kept")

        # --- stale-beyond-wal: reported, not removed ---
        restore(wal=wal_bytes[:32])  # header only, no frames
        out = run_example(td)
        check(out["classification"] == "stale-beyond-wal",
              "beyond-wal classification", out)
        check(out["recover"] == "stale-beyond-wal",
              "beyond-wal recover refuses")
        check(os.path.exists(db + "-shm"),
              "beyond-wal shm kept")

        # --- synthetic big-endian index ---
        restore()
        frames = (len(wal_bytes) - 32) // (24 + 4096)
        hdr = struct.pack(">III", 3007000, 0, 7)
        hdr += struct.pack(">BBH", 1, 0, 4096)
        hdr += struct.pack(">II", frames, 2)
        hdr += b"\x00" * 8            # frame checksum
        hdr += wal_bytes[16:24]       # salt bytes verbatim
        s1, s2 = wal_checksum(hdr, ">")
        hdr += struct.pack(">II", s1, s2)
        assert len(hdr) == 48
        be_shm = hdr + hdr + struct.pack(
            ">IIIII", 0, 0, frames, 0xFFFFFFFF, 0xFFFFFFFF)
        be_shm += b"\x00" * (32768 - len(be_shm))
        restore(shm=be_shm)
        out = run_example(td)
        check(out["little_endian"] == "false", "BE header read")
        check(out["classification"] == "current",
              "BE classification current", out)
        check(int(out["mx_frame"]) == frames, "BE mx_frame")

        # --- constant-time credential checks (example) ---
        check(out["basic_ok"] == "true", "basic ok")
        check(out["basic_bad_pass"] == "false", "basic bad pass")
        check(out["basic_bad_user"] == "false", "basic bad user")
        check(out["basic_empty_expected"] == "false",
              "basic empty expected refused")
        check(out["bearer_ok"] == "true", "bearer ok")
        check(out["bearer_bad"] == "false", "bearer bad")
        check(out["bearer_empty_expected"] == "false",
              "bearer empty expected refused")

    # --- MQTT broker: no username short-circuit (audit) ---
    broker = open(os.path.join(
        ROOT, "std", "mqtt_broker.yev")).read()
    check("let user_ok = hash_constant_time_equal(" in broker
          and "let pass_ok = hash_constant_time_equal(" in broker,
          "broker compares both fields constant-time")
    check("&options.username != &state.config.username"
          not in broker,
          "broker old short-circuit form gone")

    print(f"check_closure24_e: {CHECKS}/{CHECKS} passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
