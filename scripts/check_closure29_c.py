#!/usr/bin/env python3
"""Closure batch 29 track C checks: Stage 4 whole-image
read half -- paged/lazy SQLite reader.

A large Python-sqlite3 database is opened lazily: open
reads only the 100-byte header (+ page-1 type byte) from
the main file and, for WAL, the 32-byte WAL header plus
24-byte frame headers; pages are fetched on demand
through a bounded LRU cache and WAL pages through a
frame index built from those headers (checksum chain
stream-verified, pages discarded, before the first page
is served). Rowid lookup, limited/full scan, count,
index and WITHOUT ROWID scans, overflow chains, cache
eviction/no-cache, named errors, torn WAL tail, WAL-only
image, UTF-16, 512/65536 page sizes, a registered lazy
reader holding a -shm read mark against a foreign
TRUNCATE, and explicit materialisation into a writer
handle that then commits beside live Python sqlite3.

Blocked tracks (yev.net UTS #46/DNSSEC, yev.device /
yev.media, Stage 1 self-host incl. inheritance parity)
are not attempted. Headless proof only; no phone proof.
Sequential by design; scratch under target/.
"""
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure29-c"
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


def build(source, name):
    src = TMP / f"{name}.yev"
    src.write_text(source)
    exe = TMP / name
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=900,
        env=env)
    if result.returncode != 0:
        raise RuntimeError(
            f"build {name} failed:\n"
            f"{result.stdout}{result.stderr}")
    return exe


def run(exe, args=(), timeout=300):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    return subprocess.run(
        [str(exe), *[str(a) for a in args]],
        capture_output=True, text=True, timeout=timeout,
        env=env)


def imp(*units):
    out = ""
    for unit in units:
        rel = os.path.relpath(ROOT / "std" / unit, TMP)
        out += f'import "{rel}";\n'
    return out


def kv(text):
    out = {}
    for line in text.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
    return out


def num(out, key, default=-999999):
    try:
        return int(out.get(key, ""))
    except ValueError:
        return default


YEV_SRC = r'''
fn print_counters(prefix: &String,
                  db: &SqliteLazyDb) -> Unit {
    println(prefix.slice(0, prefix.len())
        + "_main_at_open="
        + to_string(db.main_bytes_read_at_open));
    println(prefix.slice(0, prefix.len())
        + "_wal_at_open="
        + to_string(db.wal_bytes_read_at_open));
    println(prefix.slice(0, prefix.len())
        + "_main_read=" + to_string(db.main_bytes_read));
    println(prefix.slice(0, prefix.len())
        + "_wal_read=" + to_string(db.wal_bytes_read));
    println(prefix.slice(0, prefix.len())
        + "_page_reads=" + to_string(db.page_reads));
    println(prefix.slice(0, prefix.len())
        + "_wal_page_reads="
        + to_string(db.wal_page_reads));
    println(prefix.slice(0, prefix.len())
        + "_hits=" + to_string(db.cache_hits));
    println(prefix.slice(0, prefix.len())
        + "_misses=" + to_string(db.cache_misses));
    println(prefix.slice(0, prefix.len())
        + "_evictions=" + to_string(db.cache_evictions));
    println(prefix.slice(0, prefix.len())
        + "_cached_pages="
        + to_string(sqlite_lazy_cached_pages(db)));
    println(prefix.slice(0, prefix.len())
        + "_cached_bytes="
        + to_string(sqlite_lazy_cached_bytes(db)));
    println(prefix.slice(0, prefix.len())
        + "_page_count=" + to_string(db.page_count));
    println(prefix.slice(0, prefix.len())
        + "_verified=" + to_string(db.wal_verified));
}

fn main() -> Int {
    let path = arg(1);
    let mode = arg(2);
    if &mode == &"big" {
        var db = sqlitew_open_lazy(&path, 8);
        println("open_ok=" + to_string(db.ok));
        println("open_error=" + db.error);
        println("user_version="
            + to_string(db.header.user_version));
        print_counters(&"open", &db);
        let entries = sqlite_lazy_schema_entries(&mut db);
        var names = "";
        var i = 0;
        while i < entries.len() {
            if entries[i].ok
                    && entries[i].record.values.len() >= 2 {
                names += entries[i].record.values[1].s
                    + ",";
            }
            i = i + 1;
        }
        println("schema_names=" + names);
        let before_lookup = db.page_reads;
        let cell = sqlite_lazy_row_by_name(
            &mut db, &"big", 59999);
        println("lookup_ok=" + to_string(cell.ok));
        println("lookup_error=" + cell.error);
        if cell.ok {
            println("lookup_v="
                + cell.record.values[1].s);
            println("lookup_n="
                + to_string(cell.record.values[2].i));
        }
        println("lookup_page_reads="
            + to_string(db.page_reads - before_lookup));
        print_counters(&"lookup", &db);
        let reads_after_lookup = db.page_reads;
        let hits_after_lookup = db.cache_hits;
        let again = sqlite_lazy_row_by_name(
            &mut db, &"big", 59999);
        println("again_ok=" + to_string(again.ok));
        println("again_page_reads_delta="
            + to_string(db.page_reads
                - reads_after_lookup));
        println("again_hits_delta="
            + to_string(db.cache_hits - hits_after_lookup));
        let missing = sqlite_lazy_row_by_name(
            &mut db, &"big", 999999);
        println("missing_ok=" + to_string(missing.ok));
        println("missing_error=" + missing.error);
        let first = sqlite_lazy_row_by_name(
            &mut db, &"big", 1);
        println("first_v=" + first.record.values[1].s);
        let before_limit = db.page_reads;
        let limited = sqlite_lazy_rows_by_name(
            &mut db, &"big", 5);
        println("limited_len=" + to_string(limited.len()));
        if limited.len() == 5 {
            println("limited_first="
                + to_string(limited[0].rowid));
            println("limited_last="
                + to_string(limited[4].rowid));
        }
        println("limited_page_reads="
            + to_string(db.page_reads - before_limit));
        println("count=" + to_string(
            sqlite_lazy_count_by_name(&mut db, &"big")));
        print_counters(&"count", &db);
        let main_before_scan = db.main_bytes_read;
        let all = sqlite_lazy_rows_by_name(
            &mut db, &"big", 0);
        println("scan_main_delta="
            + to_string(db.main_bytes_read
                - main_before_scan));
        var sum = 0;
        i = 0;
        while i < all.len() {
            sum = sum + all[i].rowid;
            i = i + 1;
        }
        println("scan_len=" + to_string(all.len()));
        println("scan_sum=" + to_string(sum));
        print_counters(&"scan", &db);
        let idx_root = sqlite_lazy_root_page(
            &mut db, &"big_n_idx");
        println("idx_root=" + to_string(idx_root));
        let idx = sqlite_lazy_index_rows_limit(
            &mut db, idx_root, 3);
        println("idx_len=" + to_string(idx.len()));
        if idx.len() == 3 {
            println("idx_first_n="
                + to_string(idx[0].record.values[0].i));
            println("idx_first_rowid="
                + to_string(idx[0].record.values[1].i));
        }
        let wr_root = sqlite_lazy_root_page(&mut db, &"wr");
        let wr = sqlite_lazy_index_rows(&mut db, wr_root);
        println("wr_len=" + to_string(wr.len()));
        if wr.len() > 0 {
            println("wr_first="
                + wr[0].record.values[0].s);
            println("wr_last="
                + wr[wr.len() - 1].record.values[0].s);
        }
        let blob = sqlite_lazy_row_by_name(
            &mut db, &"blobs", 2);
        println("blob_ok=" + to_string(blob.ok));
        if blob.ok {
            let data = blob.record.values[1].s;
            println("blob_len=" + to_string(data.len()));
            println("blob_first="
                + to_string(data.byte_at(0)));
            println("blob_mid="
                + to_string(data.byte_at(100000)));
            println("blob_last="
                + to_string(data.byte_at(data.len() - 1)));
        }
        print_counters(&"blob", &db);
        println("close_ok="
            + to_string(sqlite_lazy_close(&mut db)));
        let after_close = sqlite_lazy_page(&mut db, 1);
        println("after_close_len="
            + to_string(after_close.len()));
        println("after_close_error=" + db.error);
        // Cache eviction and no-cache behaviour.
        var small = sqlite_lazy_open_cache(&path, 4);
        var pgno = 1;
        while pgno <= 20 {
            let page = sqlite_lazy_page(&mut small, pgno);
            if page.len() != small.page_size {
                println("evict_fetch_error=" + small.error);
            }
            pgno = pgno + 1;
        }
        print_counters(&"evict", &small);
        let reads_before_refetch = small.page_reads;
        let refetch = sqlite_lazy_page(&mut small, 1);
        println("refetch_len=" + to_string(refetch.len()));
        println("refetch_reads_delta="
            + to_string(small.page_reads
                - reads_before_refetch));
        let oor = sqlite_lazy_page(
            &mut small, small.page_count + 1);
        println("oor_len=" + to_string(oor.len()));
        println("oor_error=" + small.error);
        sqlite_lazy_close(&mut small);
        var nocache = sqlite_lazy_open_cache(&path, 0);
        let p1 = sqlite_lazy_page(&mut nocache, 3);
        let p2 = sqlite_lazy_page(&mut nocache, 3);
        println("nocache_lens=" + to_string(p1.len())
            + "/" + to_string(p2.len()));
        print_counters(&"nocache", &nocache);
        sqlite_lazy_close(&mut nocache);
        var absent = sqlite_lazy_open(
            &(path + ".absent"));
        println("absent_ok=" + to_string(absent.ok));
        println("absent_error=" + absent.error);
        var negative = sqlite_lazy_open_cache(&path, 0 - 1);
        println("negative_ok=" + to_string(negative.ok));
        println("negative_error=" + negative.error);
        return 0;
    }
    if &mode == &"wal" || &mode == &"torn"
            || &mode == &"walonly" {
        var db = sqlitew_open_lazy(&path, 8);
        println("open_ok=" + to_string(db.ok));
        println("open_error=" + db.error);
        println("wal_mode=" + to_string(db.wal_mode));
        println("wal_frames_candidate="
            + to_string(db.wal_frame_pgnos.len()));
        println("wal_index_pages="
            + to_string(db.wal_index_pgnos.len()));
        println("user_version_at_open="
            + to_string(db.header.user_version));
        print_counters(&"open", &db);
        let updated = sqlite_lazy_row_by_name(
            &mut db, &"t", 1);
        println("row1_ok=" + to_string(updated.ok));
        if updated.ok {
            println("row1_v="
                + updated.record.values[1].s);
        }
        println("user_version_after="
            + to_string(db.header.user_version));
        let deleted = sqlite_lazy_row_by_name(
            &mut db, &"t", 2);
        println("row2_ok=" + to_string(deleted.ok));
        println("row2_error=" + deleted.error);
        let tail = sqlite_lazy_row_by_name(
            &mut db, &"t", parse_num29(&arg(3)));
        println("tail_ok=" + to_string(tail.ok));
        if tail.ok {
            println("tail_v=" + tail.record.values[1].s);
        }
        println("count=" + to_string(
            sqlite_lazy_count_by_name(&mut db, &"t")));
        println("valid_frames="
            + to_string(db.wal_valid_frames));
        println("commit_frames="
            + to_string(db.wal_commit_frames));
        print_counters(&"wal", &db);
        println("close_ok="
            + to_string(sqlite_lazy_close(&mut db)));
        return 0;
    }
    if &mode == &"materialize" {
        var lazy = sqlitew_open_lazy(&path, 8);
        println("lazy_ok=" + to_string(lazy.ok));
        var db = sqlitew_lazy_to_writer(&mut lazy);
        println("writer_ok=" + to_string(db.ok));
        println("writer_error=" + db.error);
        println("writer_pages="
            + to_string(sqlitew_page_count(&db)));
        println("lazy_page_reads="
            + to_string(lazy.page_reads));
        let r = sqlitew_insert_cols(&mut db, &"t",
            ["id", "v"],
            [sqlitew_int(27000),
             sqlitew_text(&"from-lazy")]);
        println("insert_ok=" + to_string(r.ok));
        println("insert_error=" + r.error);
        println("close_ok="
            + to_string(sqlitew_close(&mut db)));
        sqlite_lazy_close(&mut lazy);
        return if r.ok { 0 } else { 1 };
    }
    if &mode == &"wal_hold" {
        var db = sqlitew_open_lazy_reader(&path, 8, 5000);
        println("reader_ok=" + to_string(db.ok));
        println("reader_error=" + db.error);
        println("reader_slot=" + to_string(db.reader_slot));
        if !db.ok {
            return 1;
        }
        let cell = sqlite_lazy_row_by_name(
            &mut db, &"t", 26000);
        println("hold_row_ok=" + to_string(cell.ok));
        if cell.ok {
            println("hold_row_v="
                + cell.record.values[1].s);
        }
        sleep_ms(4000);
        println("close_ok="
            + to_string(sqlite_lazy_close(&mut db)));
        return 0;
    }
    if &mode == &"simple" {
        var db = sqlite_lazy_open_cache(&path, 4);
        println("open_ok=" + to_string(db.ok));
        println("open_error=" + db.error);
        println("page_size=" + to_string(db.page_size));
        print_counters(&"open", &db);
        let cell = sqlite_lazy_row_by_name(
            &mut db, &"t", parse_num29(&arg(3)));
        println("row_ok=" + to_string(cell.ok));
        if cell.ok {
            println("row_v=" + cell.record.values[1].s);
        }
        println("count=" + to_string(
            sqlite_lazy_count_by_name(&mut db, &"t")));
        print_counters(&"simple", &db);
        sqlite_lazy_close(&mut db);
        return 0;
    }
    println("error=unknown mode");
    return 1;
}

fn parse_num29(text: &String) -> Int {
    var value = 0;
    var i = 0;
    var negative = false;
    if text.len() > 0 && text.byte_at(0) == 45 {
        negative = true;
        i = 1;
    }
    while i < text.len() {
        value = value * 10 + (text.byte_at(i) - 48);
        i = i + 1;
    }
    if negative {
        return 0 - value;
    }
    return value;
}
'''


def big_checks(exe):
    path = TMP / "big.db"
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA page_size=4096")
    conn.execute("PRAGMA user_version=7")
    conn.execute(
        "CREATE TABLE big(id INTEGER PRIMARY KEY,"
        " v TEXT, n INTEGER)")
    conn.executemany(
        "INSERT INTO big VALUES(?,?,?)",
        [(i, f"value-{i}-" + "x" * 80, i * 3)
         for i in range(1, 60001)])
    conn.execute("CREATE INDEX big_n_idx ON big(n)")
    conn.execute("CREATE TABLE small(v TEXT)")
    conn.execute("INSERT INTO small VALUES('s')")
    conn.execute(
        "CREATE TABLE wr(k TEXT PRIMARY KEY, v INTEGER)"
        " WITHOUT ROWID")
    conn.executemany(
        "INSERT INTO wr VALUES(?,?)",
        [(f"k{i:05d}", i) for i in range(1, 5001)])
    conn.execute(
        "CREATE TABLE blobs(id INTEGER PRIMARY KEY,"
        " data BLOB)")
    blob = bytes((i * 7) % 256 for i in range(200000))
    conn.execute("INSERT INTO blobs VALUES(1,?)",
                 (b"tiny",))
    conn.execute("INSERT INTO blobs VALUES(2,?)", (blob,))
    conn.commit()
    page_count = conn.execute(
        "PRAGMA page_count").fetchone()[0]
    conn.close()
    file_bytes = path.stat().st_size
    check(file_bytes > 4_000_000 and page_count > 1000,
          f"large fixture ({file_bytes} bytes,"
          f" {page_count} pages)")

    result = run(exe, [path, "big"], timeout=600)
    out = kv(result.stdout)
    detail = result.stdout + result.stderr
    check(result.returncode == 0
          and out.get("open_ok") == "true",
          "big lazy open", detail)
    check(num(out, "open_main_at_open") == 101
          and num(out, "open_wal_at_open") == 0
          and num(out, "open_cached_pages") == 0
          and num(out, "open_page_count") == page_count
          and out.get("user_version") == "7",
          "open reads 101 header bytes of"
          f" {file_bytes}, retains nothing", detail)
    check(all(name in out.get("schema_names", "")
              for name in ("big", "big_n_idx", "small",
                           "wr", "blobs")),
          "schema entries via lazy page 1", detail)
    check(out.get("lookup_ok") == "true"
          and out.get("lookup_v")
          == "value-59999-" + "x" * 80
          and out.get("lookup_n") == str(59999 * 3),
          "rowid lookup value matches python fixture",
          detail)
    check(0 < num(out, "lookup_page_reads") <= 8
          and num(out, "lookup_cached_pages") <= 8
          and num(out, "lookup_cached_bytes") <= 8 * 4096,
          "lookup fetches only search-path pages"
          f" ({out.get('lookup_page_reads')} reads)",
          detail)
    check(out.get("again_ok") == "true"
          and num(out, "again_page_reads_delta") == 0
          and num(out, "again_hits_delta") > 0,
          "repeat lookup served from page cache", detail)
    check(out.get("missing_ok") == "false"
          and "no row" in out.get("missing_error", ""),
          "missing rowid named", detail)
    check(out.get("first_v") == "value-1-" + "x" * 80,
          "first row lookup", detail)
    check(out.get("limited_len") == "5"
          and out.get("limited_first") == "1"
          and out.get("limited_last") == "5"
          and num(out, "limited_page_reads") <= 4,
          "limited scan stops before later leaves",
          detail)
    check(out.get("count") == "60000"
          and num(out, "count_cached_bytes") <= 8 * 4096,
          "count from leaf cell counts, cache bounded",
          detail)
    check(out.get("scan_len") == "60000"
          and num(out, "scan_sum")
          == 60000 * 60001 // 2
          and num(out, "scan_cached_bytes") <= 8 * 4096
          and 0 < num(out, "scan_main_delta")
          <= file_bytes,
          "full scan correct, retained bytes bounded",
          detail)
    check(out.get("idx_len") == "3"
          and out.get("idx_first_n") == "3"
          and out.get("idx_first_rowid") == "1",
          "index b-tree lazy scan", detail)
    check(out.get("wr_len") == "5000"
          and out.get("wr_first") == "k00001"
          and out.get("wr_last") == "k05000",
          "WITHOUT ROWID lazy scan", detail)
    check(out.get("blob_ok") == "true"
          and out.get("blob_len") == "200000"
          and num(out, "blob_first") == blob[0]
          and num(out, "blob_mid") == blob[100000]
          and num(out, "blob_last") == blob[-1]
          and num(out, "blob_cached_bytes") <= 8 * 4096,
          "overflow chain fetched on demand, cache"
          " bounded", detail)
    check(out.get("close_ok") == "true"
          and out.get("after_close_len") == "0"
          and "closed" in out.get("after_close_error", ""),
          "fetch after close refused by name", detail)
    check(num(out, "evict_cached_pages") == 4
          and num(out, "evict_evictions") >= 16
          and num(out, "refetch_reads_delta") == 1,
          "LRU cache evicts beyond capacity", detail)
    check(out.get("oor_len") == "0"
          and "out of range" in out.get("oor_error", ""),
          "page out of range named", detail)
    check(out.get("nocache_lens") == "4096/4096"
          and num(out, "nocache_cached_pages") == 0
          and num(out, "nocache_page_reads") == 2,
          "zero-capacity cache retains nothing", detail)
    check(out.get("absent_ok") == "false"
          and "no such database" in out.get(
              "absent_error", ""),
          "missing file refused (reader does not create)",
          detail)
    check(out.get("negative_ok") == "false"
          and "negative" in out.get("negative_error", ""),
          "negative cache capacity refused", detail)


def wal_checks(exe):
    path = TMP / "wal.db"
    conn = sqlite3.connect(str(path), timeout=0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA wal_autocheckpoint=0")
    conn.execute(
        "CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    conn.executemany(
        "INSERT INTO t VALUES(?,?)",
        [(i, f"base-{i}") for i in range(1, 20001)])
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.execute("PRAGMA user_version=9")
    conn.execute("UPDATE t SET v='wal-updated' WHERE id=1")
    conn.execute("DELETE FROM t WHERE id=2")
    conn.executemany(
        "INSERT INTO t VALUES(?,?)",
        [(i, f"wal-{i}") for i in range(20001, 26001)])
    conn.commit()
    page_count = conn.execute(
        "PRAGMA page_count").fetchone()[0]
    wal_bytes = Path(str(path) + "-wal").stat().st_size
    frames = (wal_bytes - 32) // (24 + 4096)
    check(frames > 20,
          f"WAL fixture ({wal_bytes} bytes, {frames}"
          " frames)")

    result = run(exe, [path, "wal", "26000"], timeout=600)
    out = kv(result.stdout)
    detail = result.stdout + result.stderr
    check(result.returncode == 0
          and out.get("open_ok") == "true"
          and out.get("wal_mode") == "true",
          "WAL lazy open beside live python", detail)
    check(num(out, "open_main_at_open") == 101
          and num(out, "open_wal_at_open")
          == 32 + 24 * frames
          and num(out, "open_wal_at_open") < wal_bytes // 10
          and num(out, "open_cached_pages") == 0
          and out.get("open_verified") == "false"
          and num(out, "open_page_count") == page_count,
          "WAL open reads frame headers only"
          f" ({out.get('open_wal_at_open')} of"
          f" {wal_bytes} WAL bytes), unverified",
          detail)
    check(out.get("row1_ok") == "true"
          and out.get("row1_v") == "wal-updated"
          and out.get("row2_ok") == "false"
          and out.get("tail_ok") == "true"
          and out.get("tail_v") == "wal-26000"
          and out.get("count") == "25999",
          "WAL updates/deletes/inserts visible lazily",
          detail)
    check(out.get("user_version_after") == "9"
          and out.get("wal_verified") == "true"
          and num(out, "wal_wal_page_reads") > 0
          and num(out, "wal_cached_bytes") <= 8 * 4096,
          "first read stream-verifies WAL, refreshes"
          " header from page-1 frame, cache bounded",
          detail)

    # Explicit materialisation into a writer handle,
    # which commits beside the live Python connection.
    result = run(exe, [path, "materialize"], timeout=600)
    out = kv(result.stdout)
    detail = result.stdout + result.stderr
    check(result.returncode == 0
          and out.get("writer_ok") == "true"
          and out.get("insert_ok") == "true"
          and num(out, "writer_pages") == page_count,
          "lazy handle materialises into writer", detail)
    check(conn.execute(
        "SELECT v FROM t WHERE id=27000").fetchone()
        == ("from-lazy",)
        and conn.execute(
            "PRAGMA integrity_check").fetchone()[0]
        == "ok",
        "writer commit from lazy snapshot seen by python")

    # Registered lazy reader holds its snapshot against a
    # foreign TRUNCATE checkpoint.
    proc = subprocess.Popen(
        [str(exe), str(path), "wal_hold"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True,
        env={**os.environ, "TMPDIR": str(TMP)})
    time.sleep(1.5)
    conn.execute("INSERT INTO t VALUES(30000,'later')")
    conn.commit()
    busy = conn.execute(
        "PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    check(busy is not None and busy[0] == 1,
          "registered lazy reader blocks foreign"
          " TRUNCATE", repr(busy))
    out_text, _ = proc.communicate(timeout=60)
    check("reader_ok=true" in out_text
          and "reader_slot=-1" not in out_text
          and "hold_row_v=wal-26000" in out_text,
          "registered lazy reader read its snapshot",
          out_text)
    done = conn.execute(
        "PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    check(done is not None and done[0] == 0,
          "TRUNCATE succeeds after lazy reader close",
          repr(done))
    conn.close()


def torn_and_walonly_checks(exe):
    # Torn/corrupt WAL tail: last commit's checksum is
    # broken and a partial frame appended; the lazy
    # reader must fall back to the previous commit.
    path = TMP / "torn.db"
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA wal_autocheckpoint=0")
    conn.execute(
        "CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    conn.executemany(
        "INSERT INTO t VALUES(?,?)",
        [(i, f"base-{i}") for i in range(1, 3001)])
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.execute("INSERT INTO t VALUES(100000,'commit-a')")
    conn.commit()
    conn.execute("INSERT INTO t VALUES(100001,'commit-b')")
    conn.commit()
    copy = TMP / "torncopy.db"
    shutil.copyfile(path, copy)
    shutil.copyfile(str(path) + "-wal", str(copy) + "-wal")
    conn.close()
    wal = bytearray(Path(str(copy) + "-wal").read_bytes())
    wal[-10] ^= 0xFF
    wal += b"\x00" * 100
    Path(str(copy) + "-wal").write_bytes(bytes(wal))
    result = run(exe, [copy, "torn", "100000"], timeout=600)
    out = kv(result.stdout)
    detail = result.stdout + result.stderr
    check(result.returncode == 0
          and out.get("open_ok") == "true"
          and out.get("tail_ok") == "true"
          and out.get("tail_v") == "commit-a"
          and out.get("count") == "3001",
          "corrupt last WAL commit ignored, previous"
          " commit served", detail)

    # WAL-only image: never checkpointed, main file
    # empty beside the copied WAL.
    path = TMP / "walonly.db"
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA wal_autocheckpoint=0")
    conn.execute("PRAGMA user_version=5")
    conn.execute(
        "CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    conn.executemany(
        "INSERT INTO t VALUES(?,?)",
        [(i, f"only-{i}") for i in range(1, 5001)])
    conn.commit()
    copy = TMP / "walonlycopy.db"
    copy.write_bytes(b"")
    shutil.copyfile(str(path) + "-wal", str(copy) + "-wal")
    conn.close()
    result = run(exe, [copy, "walonly", "5000"],
                 timeout=600)
    out = kv(result.stdout)
    detail = result.stdout + result.stderr
    check(result.returncode == 0
          and out.get("open_ok") == "true"
          and out.get("tail_ok") == "true"
          and out.get("tail_v") == "only-5000"
          and out.get("count") == "5000"
          and out.get("user_version_after") == "5",
          "empty main file + WAL-only image read lazily",
          detail)


def variant_checks(exe):
    for page_size, rows in ((512, 3000), (65536, 3000)):
        path = TMP / f"page{page_size}.db"
        conn = sqlite3.connect(str(path))
        conn.execute(f"PRAGMA page_size={page_size}")
        conn.execute(
            "CREATE TABLE t(id INTEGER PRIMARY KEY,"
            " v TEXT)")
        conn.executemany(
            "INSERT INTO t VALUES(?,?)",
            [(i, f"p{page_size}-{i}")
             for i in range(1, rows + 1)])
        conn.commit()
        conn.close()
        result = run(exe, [path, "simple", str(rows)],
                     timeout=600)
        out = kv(result.stdout)
        check(result.returncode == 0
              and out.get("open_ok") == "true"
              and num(out, "page_size") == page_size
              and num(out, "open_main_at_open") == 101
              and out.get("row_v") == f"p{page_size}-{rows}"
              and num(out, "count") == rows,
              f"page_size={page_size} lazy read",
              result.stdout + result.stderr)

    path = TMP / "utf16.db"
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA encoding='UTF-16le'")
    conn.execute(
        "CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    conn.executemany(
        "INSERT INTO t VALUES(?,?)",
        [(i, f"نص-{i}") for i in range(1, 2001)])
    conn.commit()
    conn.close()
    result = run(exe, [path, "simple", "2000"],
                 timeout=600)
    out = kv(result.stdout)
    check(result.returncode == 0
          and out.get("open_ok") == "true"
          and out.get("row_v") == "نص-2000"
          and num(out, "count") == 2000,
          "UTF-16le database lazy read",
          result.stdout + result.stderr)


def example_checks():
    src = ROOT / "examples" / "closure29_c.yev"
    exe = TMP / "example29"
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=900,
        env=env)
    check(result.returncode == 0, "example builds",
          result.stdout + result.stderr)
    if result.returncode != 0:
        return
    result = run(exe, [TMP / "example29.db"], timeout=300)
    out = kv(result.stdout)
    check(result.returncode == 0
          and out.get("open_main_at_open") == "101"
          and out.get("lookup_v") == "row-20000"
          and out.get("count") == "20000",
          "example lazy lookup + counters",
          result.stdout + result.stderr)
    conn = sqlite3.connect(str(TMP / "example29.db"))
    check(conn.execute(
        "PRAGMA integrity_check").fetchone()[0] == "ok",
        "example database integrity (python sqlite3)")
    conn.close()


def main():
    if TMP.exists():
        shutil.rmtree(TMP)
    TMP.mkdir(parents=True)
    exe = build(imp("sqlite_write.yev") + YEV_SRC, "lazy29")
    big_checks(exe)
    wal_checks(exe)
    torn_and_walonly_checks(exe)
    variant_checks(exe)
    example_checks()
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks"
          " passed")
    if FAILURES:
        print("FAILURES:")
        for failure in FAILURES:
            print(f"  - {failure}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
