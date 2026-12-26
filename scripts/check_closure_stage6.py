#!/usr/bin/env python3
"""Closure stage 6 independent reference checks.

Tracks: TLS 1.2/mTLS/PSK remainders (P-384/X448 groups,
P-384 certificates, name constraints, CRL, OCSP stapling
+ must-staple, AIA fetch, cross-signed/out-of-order path
search, session-ID resumption, encrypted PKCS#8),
supervision remainders (significant/auto_shutdown,
count_children, GenActor stats/dead letters, TaskScope
deadline), navigation remainders (nested/layout routes,
constraint alternation, tab snapshot, scroll restoration,
loader/async-guard/transition decisions), observability
remainders (float metrics + exemplars, native histogram
buckets, typed span attributes, OTLP protobuf, log
sampling/rotation, burn-rate alerts), SQLite WAL
remainders (checkpoint modes + busy/log/checkpointed,
generated columns VIRTUAL/STORED, STRICT tables).

References are independent: OpenSSL/Python ssl + hashlib
for TLS/crypto, Python sqlite3 both directions for
SQLite, plain Python models for the decision layers.
Mandatory TLS verification is re-checked (wrong CA and
wrong hostname still fail) -- there is no skip-verify.
"""
import hashlib
import http.server
import os
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import threading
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


def build(source, tmp, name):
    src = tmp / f"{name}.yev"
    src.write_text(source.replace("__ROOT__", str(ROOT)))
    exe = tmp / name
    result = subprocess.run(
        [str(YEVC), "build", str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        raise RuntimeError(
            f"build {name} failed:\n{result.stdout}{result.stderr}")
    return exe


def run(exe, args=(), timeout=60):
    return subprocess.run([str(exe), *args], capture_output=True,
                          text=True, timeout=timeout)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------------- crypto
CRYPTO_SRC = """
import "__ROOT__/std/crypto.yev";
fn hex_of(value: Option<List<Int>>) -> String {
    match value {
        Some(bytes) => { return crypto_hex(&bytes); },
        None => { return "none"; }
    };
}
fn main() -> Int {
    var priv: List<Int> = [];
    var i = 1;
    while i <= 56 { priv.push(i); i += 1; }
    println("x448pub=" + hex_of(x448_public_key(&priv)));
    var priv2: List<Int> = [];
    i = 56;
    while i >= 1 { priv2.push(i); i -= 1; }
    let pub1 = match x448_public_key(&priv) {
        Some(b) => b, None => crypto_zeros(0)
    };
    let pub2 = match x448_public_key(&priv2) {
        Some(b) => b, None => crypto_zeros(0)
    };
    let shared1 = hex_of(x448_shared(&priv, &pub2));
    let shared2 = hex_of(x448_shared(&priv2, &pub1));
    println("x448shared_eq=" + to_string(shared1 == shared2
        && shared1.len() == 112));
    println("x448zero=" + hex_of(x448_shared(&priv,
        &crypto_zeros(56))));
    var one_bytes: List<Int> = crypto_zeros(48);
    one_bytes[47] = 1;
    let one = match p384_private_from_bytes(&one_bytes) {
        Some(b) => b, None => crypto_zeros(0)
    };
    println("p384pub=" + hex_of(p384_public_key(&one)));
    var two_bytes: List<Int> = crypto_zeros(48);
    two_bytes[47] = 2;
    let two = match p384_private_from_bytes(&two_bytes) {
        Some(b) => b, None => crypto_zeros(0)
    };
    let p384_pub2 = match p384_public_key(&two) {
        Some(b) => b, None => crypto_zeros(0)
    };
    let p384_pub1 = match p384_public_key(&one) {
        Some(b) => b, None => crypto_zeros(0)
    };
    println("p384shared_eq=" + to_string(
        hex_of(p384_shared(&one, &p384_pub2))
        == hex_of(p384_shared(&two, &p384_pub1))));
    // ECDSA P-384 sign (RFC 6979) + verify, tamper fails.
    let msg = crypto_bytes_of(&"stage6");
    match ecdsa_p384_sign_hash(&one, &msg, 384) {
        Some(sig) => {
            let qx = crypto_bn_from_bytes_be(
                &crypto_slice(&p384_pub1, 1, 48));
            let qy = crypto_bn_from_bytes_be(
                &crypto_slice(&p384_pub1, 49, 48));
            println("p384ecdsa=" + to_string(
                ecdsa_p384_verify_hash(&qx, &qy, &msg,
                    &sig.r, &sig.s, 384)));
            println("p384ecdsa_tamper=" + to_string(
                ecdsa_p384_verify_hash(&qx, &qy,
                    &crypto_bytes_of(&"stage7"),
                    &sig.r, &sig.s, 384)));
        },
        None => println("p384ecdsa=none")
    };
    // AES-256-CBC decrypt of the FIPS-197 block, IV zero.
    let key = match crypto_unhex(
        &"000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f") {
        Some(b) => b, None => crypto_zeros(0)
    };
    let ct = match crypto_unhex(
        &"8ea2b7ca516745bfeafc49904b496089") {
        Some(b) => b, None => crypto_zeros(0)
    };
    println("aesdec=" + hex_of(aes_cbc_decrypt(
        &key, &crypto_zeros(16), &ct)));
    println("pbkdf2=" + hex_of(crypto_pbkdf2(256,
        &crypto_bytes_of(&"password"),
        &crypto_bytes_of(&"salt"), 4096, 32)));
    return 0;
}
"""


def x448_reference(priv):
    p = 2**448 - 2**224 - 1
    k = bytearray(priv)
    k[0] &= 252
    k[55] |= 128
    scalar = int.from_bytes(k, "little")
    x1, x2, z2, x3, z3, swap = 5, 1, 0, 5, 1, 0
    a24 = 39081
    for t in range(447, -1, -1):
        bit = (scalar >> t) & 1
        swap ^= bit
        if swap:
            x2, x3 = x3, x2
            z2, z3 = z3, z2
        swap = bit
        a = (x2 + z2) % p
        aa = a * a % p
        b = (x2 - z2) % p
        bb = b * b % p
        e = (aa - bb) % p
        c = (x3 + z3) % p
        d = (x3 - z3) % p
        da = d * a % p
        cb = c * b % p
        x3 = (da + cb) ** 2 % p
        z3 = x1 * (da - cb) ** 2 % p
        x2 = aa * bb % p
        z2 = e * (aa + a24 * e) % p
    if swap:
        x2, x3 = x3, x2
        z2, z3 = z3, z2
    result = x2 * pow(z2, p - 2, p) % p
    return result.to_bytes(56, "little").hex()


def test_crypto(tmp):
    exe = build(CRYPTO_SRC, tmp, "crypto6")
    out = run(exe).stdout
    lines = dict(line.split("=", 1) for line in out.splitlines()
                 if "=" in line)
    check(lines.get("x448pub") == x448_reference(bytes(range(1, 57))),
          "X448 public key matches RFC 7748 reference ladder",
          out)
    check(lines.get("x448shared_eq") == "true",
          "X448 shared secret symmetric", out)
    check(lines.get("x448zero") == "none",
          "X448 all-zero shared secret rejected", out)
    check(lines.get("p384pub", "").startswith(
        "04aa87ca22be8b05378eb1c71ef320ad746e1d3b628ba79b9859f741e082542a385502f25dbf55296c3a545e3872760ab7"),
        "P-384 generator public key", out)
    check(lines.get("p384shared_eq") == "true",
          "P-384 ECDH symmetric", out)
    check(lines.get("p384ecdsa") == "true"
          and lines.get("p384ecdsa_tamper") == "false",
          "ECDSA P-384 sign/verify + tamper rejected", out)
    check(lines.get("aesdec")
          == "00112233445566778899aabbccddeeff",
          "AES-256 decrypt FIPS-197 vector", out)
    check(lines.get("pbkdf2") == hashlib.pbkdf2_hmac(
        "sha256", b"password", b"salt", 4096, 32).hex(),
        "PBKDF2-HMAC-SHA256 matches hashlib", out)


# ---------------------------------------------------------------- engines
ENGINES_SRC = """
import "__ROOT__/std/supervision.yev";
import "__ROOT__/std/navigation.yev";
import "__ROOT__/std/observability.yev";

enum Msg { Ping(Int), Stop }
struct Counter { total: Int }

fn main() -> Int {
    // Supervision: significant child + auto_shutdown any.
    let config = supervisor_config_auto_shutdown(
        supervisor_config(RestartStrategy::OneForOne, 3, 5000),
        SUP_AUTO_ANY_SIGNIFICANT);
    let main_child = child_spec_significant("main",
        |tok: CancelToken| -> ChildExit {
            sleep_ms(30);
            return ChildExit::Normal;
        }, RestartType::Transient, 500);
    let worker = child_spec("worker",
        |tok: CancelToken| -> ChildExit {
            var waited = 0;
            while !tok.is_cancelled() && waited < 5000 {
                sleep_ms(5);
                waited += 5;
            }
            return ChildExit::Normal;
        }, RestartType::Permanent, 500);
    match supervisor_start(config, [main_child, worker]) {
        Ok(sup) => {
            let counts = supervisor_count_children(sup);
            println("counts=" + to_string(counts.specs) + "/"
                + to_string(counts.active));
            let report = supervisor_wait(sup);
            println("auto_outcome="
                + to_string(report.outcome_code));
        },
        Err(reason) => println("sup_err=" + reason)
    };
    // Significant + permanent is refused.
    let bad = child_spec_significant("bad",
        |tok: CancelToken| -> ChildExit {
            return ChildExit::Normal;
        }, RestartType::Permanent, 100);
    match supervisor_start(
            supervisor_config(RestartStrategy::OneForOne, 3, 5000),
            [bad]) {
        Ok(sup) => {
            supervisor_shutdown(sup);
            println("sig_perm=accepted");
        },
        Err(reason) => println("sig_perm=refused")
    };
    // GenActor stats + dead letters (try_tell on full mailbox).
    let pair = gen_actor_spawn(2,
        || -> Counter { return Counter { total: 0 }; },
        |state: &mut Counter, msg: Msg| -> ActorFlow {
            match msg {
                Ping(n) => {
                    state.total += n;
                    return ActorFlow::Continue;
                },
                Stop => { return ActorFlow::Stop; }
            };
        });
    let actor = pair.0;
    println("tell1=" + to_string(
        gen_actor_tell(actor, Msg::Ping(1))));
    sleep_ms(50);
    let stats = gen_actor_stats(actor);
    println("actor_sent=" + to_string(stats.sent)
        + " handled=" + to_string(stats.handled));
    gen_actor_close(actor);
    println("tell_closed=" + to_string(
        gen_actor_tell(actor, Msg::Ping(2))));
    println("dead=" + to_string(
        gen_actor_stats(actor).dead_letters));
    match pair.1.join() {
        Normal => println("actor_exit=normal"),
        Failed(reason) => println("actor_exit=failed")
    };
    // TaskScope deadline cancels cooperative tasks.
    let timed = scope_run_timeout(ScopeMode::CollectAll, 60,
        |scope: TaskScope<Int>| -> TaskExit<Int> {
            scope_spawn(scope, |tok: CancelToken|
                    -> TaskExit<Int> {
                var waited = 0;
                while !tok.is_cancelled() && waited < 5000 {
                    sleep_ms(5);
                    waited += 5;
                }
                if tok.is_cancelled() {
                    return TaskExit::Cancelled;
                }
                return TaskExit::Done(1);
            });
            return TaskExit::Done(0);
        });
    println("scope_timed_out=" + to_string(timed.timed_out)
        + " cancelled=" + to_string(scope_timed_cancelled(&timed)));

    // Navigation: nested/layout routes + alternation.
    var nav = nav_new();
    nav_add_route(&mut nav, &"/settings", &"settings");
    println("nested=" + nav_add_nested_route(
        &mut nav, &"/settings", &"profile", &"settings.profile"));
    println("nested_index=" + nav_add_nested_route(
        &mut nav, &"/home", &"", &"home"));
    nav_add_route(&mut nav, &"/:lang(en|ar)/about", &"about");
    println("alt_en=" + to_string(
        nav_match(&nav, &"/en/about").found));
    println("alt_ar=" + to_string(
        nav_match(&nav, &"/ar/about").found));
    println("alt_fr=" + to_string(
        nav_match(&nav, &"/fr/about").found));
    println("nested_match=" + nav_match(
        &nav, &"/settings/profile").name);
    println("ancestors=" + to_string(
        nav_route_ancestors(&"settings.profile").len()));
    // Tab snapshot/restore.
    var tabs = nav_tabs_new(&["home", "search"]);
    nav_tabs_push(&mut tabs, &"/home");
    nav_tabs_push(&mut tabs, &"/home/detail");
    nav_tabs_select(&mut tabs, 1);
    nav_tabs_push(&mut tabs, &"/search");
    let snap = nav_tabs_snapshot(&tabs);
    var tabs2 = nav_tabs_new(&["home", "search"]);
    println("tabs_restore=" + to_string(
        nav_tabs_restore(&mut tabs2, &snap)));
    println("tabs_selected=" + to_string(
        nav_tabs_selected(&tabs2)));
    println("tabs_depth=" + to_string(nav_tabs_depth(&tabs2, 0)));
    println("tabs_tamper=" + to_string(
        nav_tabs_restore(&mut tabs2, &"TAB1x;")));
    // Scroll restoration with capacity eviction.
    var scroll = nav_scroll_new(2);
    nav_scroll_save(&mut scroll, &"/a", 1500);
    nav_scroll_save(&mut scroll, &"/b", 2500);
    nav_scroll_save(&mut scroll, &"/c", 3500);
    println("scroll_a=" + to_string(
        nav_scroll_restore(&scroll, &"/a")));
    println("scroll_c=" + to_string(
        nav_scroll_restore(&scroll, &"/c")));
    // Loader generation guard + stale data.
    var loader = nav_loader_new();
    let gen1 = nav_loader_begin(&mut loader);
    let gen2 = nav_loader_begin(&mut loader);
    println("loader_stale_complete=" + to_string(
        nav_loader_complete(&mut loader, gen1, &"old")));
    println("loader_complete=" + to_string(
        nav_loader_complete(&mut loader, gen2, &"new")));
    nav_loader_begin(&mut loader);
    println("loader_stale=" + to_string(loader.stale)
        + " data=" + loader.data);
    // Async guard generation guard.
    var gate = nav_async_guard_new();
    let g1 = nav_async_guard_begin(&mut gate, &"/a", &"/b");
    let g2 = nav_async_guard_begin(&mut gate, &"/a", &"/c");
    println("guard_stale=" + to_string(
        nav_async_guard_resolve(&mut gate, g1, NAV_GUARD_ALLOW)));
    println("guard_allow=" + to_string(
        nav_async_guard_resolve(&mut gate, g2, NAV_GUARD_ALLOW)));
    println("transition=" + to_string(nav_transition_decide(0, false))
        + "/" + to_string(nav_transition_decide(0, true))
        + "/" + to_string(nav_transition_decide(1, false)));

    // Observability: float metrics + exemplar export.
    var fm = obs_float_metrics_new();
    obs_float_counter_add(&mut fm, &"requests_total", 2.5);
    obs_float_counter_add(&mut fm, &"requests_total", 0.25);
    println("float_counter=" + obs_format_float(
        obs_float_value(&fm, &"requests_total")));
    println("float_negative=" + to_string(
        obs_float_counter_add(&mut fm, &"requests_total", 0.0 - 1.0)));
    obs_float_gauge_set(&mut fm, &"temperature", 21.125);
    obs_float_exemplar(&mut fm, &"requests_total",
        &"abc123", 2.5, 1700000000123);
    let prom = obs_float_prometheus(&fm);
    println("prom_exemplar=" + to_string(
        obs_contains(&prom, &"trace_id=\\"abc123\\"")));
    println("prom_eof=" + to_string(
        obs_contains(&prom, &"# EOF")));
    // Native histogram buckets, schema 0: [1,2)->0 [2,4)->1
    println("native=" + to_string(obs_native_bucket(0, 1.5))
        + "/" + to_string(obs_native_bucket(0, 3.0))
        + "/" + to_string(obs_native_bucket(0, 0.5))
        + "/" + to_string(obs_native_bucket(1, 1.5)));
    // Typed attributes OTLP JSON.
    var attrs = obs_typed_attrs_new();
    obs_attr_int(&mut attrs, &"http.status_code", 200);
    obs_attr_bool(&mut attrs, &"cache.hit", true);
    obs_attr_double(&mut attrs, &"ratio", 0.5);
    obs_attr_string(&mut attrs, &"password", &"hunter2");
    let attrs_json = obs_typed_attrs_otlp_json(&attrs);
    println("attrs_int=" + to_string(obs_contains(
        &attrs_json, &"\\"intValue\\":\\"200\\"")));
    println("attrs_redacted=" + to_string(
        !obs_contains(&attrs_json, &"hunter2")));
    // OTLP protobuf gauge metric: field tags present.
    let pb = obs_otlp_metric_gauge_int(&"queue_depth", 7, 1000);
    println("otlp_len=" + to_string(pb.len() > 10)
        + " tag=" + to_string(pb[0]));
    // Log sampling deterministic + errors kept.
    var kept = 0;
    var seq = 0;
    while seq < 1000 {
        if obs_log_sample_keep(OBS_INFO, &"api", seq, 10) {
            kept += 1;
        }
        seq += 1;
    }
    println("sample_kept=" + to_string(kept));
    println("sample_error=" + to_string(
        obs_log_sample_keep(OBS_ERROR, &"api", 3, 1000)));
    // Rotation decision.
    var rot = obs_rotation_new(100, 3);
    println("rot1=" + to_string(obs_rotation_write(&mut rot, 60)));
    println("rot2=" + to_string(obs_rotation_write(&mut rot, 60)));
    println("rot_name=" + obs_rotation_file_name(&"app.log", 2));
    // Burn-rate: both windows must exceed.
    println("burn=" + to_string(obs_burn_rate_firing(
            50, 1000, 50, 1000, 10, 2000))
        + "/" + to_string(obs_burn_rate_firing(
            50, 1000, 5, 1000, 10, 2000)));
    return 0;
}
"""


def test_engines(tmp):
    exe = build(ENGINES_SRC, tmp, "engines6")
    result = run(exe, timeout=90)
    out = result.stdout
    lines = dict(line.split("=", 1) for line in out.splitlines()
                 if "=" in line)
    expect = {
        "counts": "2/2",
        "auto_outcome": "2",  # SUP_AUTO_SHUTDOWN
        "sig_perm": "refused",
        "tell1": "true",
        "actor_sent": "1 handled=1",
        "tell_closed": "false",
        "dead": "1",
        "actor_exit": "normal",
        "scope_timed_out": "true cancelled=1",
        "nested": "/settings/profile",
        "nested_index": "/home",
        "alt_en": "true", "alt_ar": "true", "alt_fr": "false",
        "nested_match": "settings.profile",
        "ancestors": "2",
        "tabs_restore": "true", "tabs_selected": "1",
        "tabs_depth": "2", "tabs_tamper": "false",
        "scroll_a": "0", "scroll_c": "3500",
        "loader_stale_complete": "false",
        "loader_complete": "true",
        "loader_stale": "true data=new",
        "guard_stale": "2", "guard_allow": "0",
        "transition": "1/0/2",
        "float_counter": "2.75",
        "float_negative": "false",
        "prom_exemplar": "true", "prom_eof": "true",
        "native": "0/1/-1/1",
        "attrs_int": "true", "attrs_redacted": "true",
        "sample_error": "true",
        "rot1": "false", "rot2": "true",
        "rot_name": "app.log.2",
        "burn": "true/false",
    }
    for key, want in expect.items():
        check(lines.get(key) == want, f"engines {key}={want}",
              f"got {lines.get(key)!r}\n{out}{result.stderr}")
    kept = int(lines.get("sample_kept", "-1"))
    check(50 <= kept <= 160,
          "log sampling keeps roughly 1-in-10 deterministically",
          out)
    check(lines.get("otlp_len", "").startswith("true tag=10"),
          "OTLP protobuf metric starts with name field tag", out)


# ---------------------------------------------------------------- sqlite
SQLITE_SRC = """
import "__ROOT__/std/sqlite_write.yev";
fn main() -> Int {
    // args: mode db_path
    let mode = arg(1);
    var db = sqlitew_open(&arg(2));
    if !db.ok {
        println("open_failed=" + db.error);
        return 1;
    }
    if mode == "create" {
        println("wal=" + to_string(
            sqlitew_set_journal_mode(&mut db, &"wal")));
        let cols = [
            sqlitew_column(&"id", &"INTEGER"),
            sqlitew_column(&"a", &"INT"),
            sqlitew_column_generated(
                &sqlitew_column(&"b", &"INT"), &"a * 2", false),
            sqlitew_column(&"c", &"TEXT"),
            sqlitew_column_generated(
                &sqlitew_column(&"d", &"INT"), &"a + 1", true)
        ];
        var pk: List<String> = [];
        println("create=" + to_string(
            sqlitew_create_table(&mut db, &"t", cols, pk)));
        let r1 = sqlitew_insert_cols(&mut db, &"t",
            ["a", "c"], [sqlitew_int(21), sqlitew_text(&"x")]);
        println("insert1=" + to_string(r1.ok) + " " + r1.error);
        let bad = sqlitew_insert_cols(&mut db, &"t",
            ["a", "b"], [sqlitew_int(1), sqlitew_int(2)]);
        println("insert_generated=" + to_string(bad.ok)
            + " " + bad.error);
        let r2 = sqlitew_insert_cols(&mut db, &"t",
            ["a", "c"], [sqlitew_int(5), sqlitew_text(&"y")]);
        println("insert2=" + to_string(r2.ok));
        let upd = sqlitew_update_where(&mut db, &"t",
            &"a", DB_OP_EQ, sqlitew_int(5),
            ["a"], [sqlitew_int(6)]);
        println("update=" + to_string(upd.ok) + " "
            + to_string(upd.changes));
        // STRICT table.
        let scols = [
            sqlitew_column(&"a", &"INT"),
            sqlitew_column(&"b", &"REAL"),
            sqlitew_column(&"c", &"TEXT"),
            sqlitew_column(&"d", &"BLOB")
        ];
        println("strict_create=" + to_string(
            sqlitew_create_table_strict(&mut db, &"s", scols, [])));
        let sok = sqlitew_insert_cols(&mut db, &"s",
            ["a", "b", "c", "d"],
            [sqlitew_int(1), sqlitew_int(2),
             sqlitew_text(&"x"), sqlitew_blob(&"z")]);
        println("strict_ok=" + to_string(sok.ok) + " " + sok.error);
        let sbad = sqlitew_insert_cols(&mut db, &"s",
            ["a"], [sqlitew_real(1.5)]);
        println("strict_bad=" + to_string(sbad.ok)
            + " " + sbad.error);
        let sbad2 = sqlitew_insert_cols(&mut db, &"s",
            ["d"], [sqlitew_text(&"y")]);
        println("strict_bad2=" + to_string(sbad2.ok)
            + " " + sbad2.error);
        // Checkpoint modes.
        let passive = sqlitew_wal_checkpoint_mode(&mut db,
            &"PASSIVE");
        println("cp_passive=" + to_string(passive.busy) + "/"
            + to_string(passive.log_frames) + "/"
            + to_string(passive.checkpointed) + " "
            + passive.error);
        println("frames_after_passive="
            + to_string(sqlitew_wal_frame_count(&db)));
        let restart = sqlitew_wal_checkpoint_mode(&mut db,
            &"RESTART");
        println("cp_restart=" + to_string(restart.busy) + "/"
            + to_string(restart.checkpointed) + " "
            + restart.error);
        println("frames_after_restart="
            + to_string(sqlitew_wal_frame_count(&db)));
        let r3 = sqlitew_insert_cols(&mut db, &"t",
            ["a", "c"], [sqlitew_int(9), sqlitew_text(&"z")]);
        println("insert3=" + to_string(r3.ok) + " " + r3.error);
        let trunc = sqlitew_wal_checkpoint_mode(&mut db,
            &"TRUNCATE");
        println("cp_truncate=" + to_string(trunc.busy) + "/"
            + to_string(trunc.log_frames) + "/"
            + to_string(trunc.checkpointed) + " " + trunc.error);
        let bogus = sqlitew_wal_checkpoint_mode(&mut db,
            &"BOGUS");
        println("cp_bogus=" + bogus.error);
    } else if mode == "modify" {
        // Modify a Python-written generated/STRICT database.
        let r = sqlitew_insert_cols(&mut db, &"t",
            ["a", "c"], [sqlitew_int(10), sqlitew_text(&"m")]);
        println("modify_insert=" + to_string(r.ok)
            + " " + r.error);
        let upd = sqlitew_update_where(&mut db, &"t",
            &"a", DB_OP_EQ, sqlitew_int(3),
            ["a"], [sqlitew_int(4)]);
        println("modify_update=" + to_string(upd.ok) + " "
            + to_string(upd.changes) + " " + upd.error);
        let sbad = sqlitew_insert_cols(&mut db, &"s",
            ["a"], [sqlitew_text(&"nope")]);
        println("modify_strict_bad=" + to_string(sbad.ok)
            + " " + sbad.error);
    }
    println("close=" + to_string(sqlitew_close(&mut db)));
    return 0;
}
"""


def test_sqlite(tmp):
    exe = build(SQLITE_SRC, tmp, "sqlite6")
    db_path = tmp / "stage6.db"
    result = run(exe, ["create", str(db_path)], timeout=90)
    out = result.stdout
    for needle in ["wal=true", "create=true", "insert1=true",
                   "insert_generated=false",
                   "cannot INSERT into generated column",
                   "insert2=true", "update=true 1",
                   "strict_create=true", "strict_ok=true",
                   "strict_bad=false",
                   "cannot store REAL value in INT column s.a",
                   "strict_bad2=false",
                   "cannot store TEXT value in BLOB column s.d",
                   "cp_passive=0/", "frames_after_restart=0",
                   "insert3=true", "cp_truncate=0/",
                   "cp_bogus=unknown wal_checkpoint mode",
                   "close=true"]:
        check(needle in out, f"sqlite yev {needle!r}",
              out + result.stderr)
    passive_frames = [line for line in out.splitlines()
                      if line.startswith("frames_after_passive=")]
    check(passive_frames and int(passive_frames[0].split("=")[1]) > 0,
          "PASSIVE checkpoint leaves WAL frames in place", out)
    wal = Path(str(db_path) + "-wal")
    check(not wal.exists() or wal.stat().st_size == 0,
          "TRUNCATE checkpoint empties the WAL file")
    conn = sqlite3.connect(str(db_path))
    rows = conn.execute(
        "select a,b,c,d from t order by a").fetchall()
    check(rows == [(6, 12, "y", 7), (9, 18, "z", 10),
                   (21, 42, "x", 22)],
          "Python sqlite3 reads generated VIRTUAL+STORED values",
          str(rows))
    srows = conn.execute(
        "select a,b,typeof(b),c,d from s").fetchall()
    check(srows == [(1, 2.0, "real", "x", b"z")],
          "Python sqlite3 reads STRICT table row", str(srows))
    check(conn.execute("pragma integrity_check").fetchone()[0]
          == "ok", "integrity_check ok after YEV writes")
    conn.close()

    # Reverse: Python writes, YEV modifies.
    db2 = tmp / "py.db"
    conn = sqlite3.connect(str(db2))
    conn.execute(
        "create table t(a int, b int generated always as "
        "(a*2) virtual, c text, d int generated always as "
        "(a+1) stored)")
    conn.execute("insert into t(a,c) values(3,'p')")
    conn.execute(
        "create table s(a int, b real, c text) strict")
    conn.execute("insert into s values(1,2.0,'x')")
    conn.commit()
    conn.close()
    result = run(exe, ["modify", str(db2)], timeout=90)
    out = result.stdout
    for needle in ["modify_insert=true", "modify_update=true 1",
                   "modify_strict_bad=false", "close=true"]:
        check(needle in out, f"sqlite modify {needle!r}",
              out + result.stderr)
    conn = sqlite3.connect(str(db2))
    rows = conn.execute(
        "select a,b,c,d from t order by a").fetchall()
    check(rows == [(4, 8, "p", 5), (10, 20, "m", 11)],
          "YEV recomputes generated columns in Python-written db",
          str(rows))
    check(conn.execute("pragma integrity_check").fetchone()[0]
          == "ok", "integrity_check ok after YEV modify")
    conn.close()


# ---------------------------------------------------------------- TLS
TLS_CLIENT_SRC = """
import "__ROOT__/std/tls.yev";
fn parse_int(text: &String) -> Int {
    var value = 0;
    var i = 0;
    var neg = false;
    if text.len() > 0 && text.byte_at(0) == 45 {
        neg = true;
        i = 1;
    }
    while i < text.len() {
        value = value * 10 + text.byte_at(i) - 48;
        i += 1;
    }
    if neg { return 0 - value; }
    return value;
}
fn split_ints(text: &String) -> List<Int> {
    var out: List<Int> = [];
    var start = 0;
    var i = 0;
    while i <= text.len() {
        if i == text.len() || text.byte_at(i) == 44 {
            if i > start {
                out.push(parse_int(&text.slice(start, i)));
            }
            start = i + 1;
        }
        i += 1;
    }
    return out;
}
fn read_or_empty(path: &String) -> String {
    if path.len() == 0 || path == "-" { return ""; }
    return match read_file(path) {
        Ok(c) => c, Err(e) => ""
    };
}
fn main() -> Int {
    // args: host port sni ca groups min max crl require_crl
    //       session_in session_out fetch_aia client_cert
    //       client_key passphrase
    var config = tls_client_config(&read_or_empty(&arg(4)), &"");
    config.groups = split_ints(&arg(5));
    config.min_version = parse_int(&arg(6));
    config.max_version = parse_int(&arg(7));
    config.crl_pem = read_or_empty(&arg(8));
    config.require_crl = arg(9) == "1";
    if arg(10) != "-" {
        config.session = read_or_empty(&arg(10));
    }
    config.fetch_aia = arg(12) == "1";
    config.client_cert_pem = read_or_empty(&arg(13));
    config.client_key_pem = read_or_empty(&arg(14));
    config.key_passphrase = if arg(15) == "-" { "" } else { arg(15) };
    var result = tls_connect_config(&arg(1),
        parse_int(&arg(2)), &arg(3), &config);
    var client = match result {
        Ok(c) => c,
        Err(reason) => {
            println("TLS FAILED: " + reason);
            return 1;
        }
    };
    println("CONNECTED version=" + tls_version_name(&client)
        + " resumed=" + to_string(tls_resumed(&client)));
    if !tls_send(&mut client, &"ping\\n") {
        println("TLS FAILED: send");
        return 1;
    }
    var received = "";
    var rounds = 0;
    while rounds < 20 && received.len() < 5 {
        let chunk = tls_recv(&mut client);
        if chunk.len() == 0 { break; }
        received = received + chunk;
        rounds += 1;
    }
    print("ECHO:" + received);
    if arg(11) != "-" {
        var tries = 0;
        while tls_export_session(&client).len() == 0
                && tries < 20 {
            let chunk = tls_recv(&mut client);
            if chunk.len() > 0 { received = received + chunk; }
            tries += 1;
        }
        println("SESSION_LEN="
            + to_string(tls_export_session(&client).len()));
        write_file(&arg(11), &tls_export_session(&client));
    }
    tls_close(&mut client);
    if received.len() >= 5 {
        println("CLIENT OK");
        return 0;
    }
    println("TLS FAILED: bad echo");
    return 1;
}
"""

TLS_SERVER_SRC = """
import "__ROOT__/std/tls.yev";
fn parse_int(text: &String) -> Int {
    var value = 0;
    var i = 0;
    while i < text.len() {
        value = value * 10 + text.byte_at(i) - 48;
        i += 1;
    }
    return value;
}
fn split_ints(text: &String) -> List<Int> {
    var out: List<Int> = [];
    var start = 0;
    var i = 0;
    while i <= text.len() {
        if i == text.len() || text.byte_at(i) == 44 {
            if i > start {
                out.push(parse_int(&text.slice(start, i)));
            }
            start = i + 1;
        }
        i += 1;
    }
    return out;
}
fn read_or_empty(path: &String) -> String {
    if path.len() == 0 || path == "-" { return ""; }
    return match read_file(path) {
        Ok(c) => c, Err(e) => ""
    };
}
fn main() -> Int {
    // args: port chain key groups min max staple_hex_file
    //       client_ca require_client passphrase cache count
    var config = tls_server_config(&read_or_empty(&arg(2)),
        &read_or_empty(&arg(3)), &"");
    config.groups = split_ints(&arg(4));
    config.min_version = parse_int(&arg(5));
    config.max_version = parse_int(&arg(6));
    config.ocsp_staple_hex = read_or_empty(&arg(7));
    config.client_ca_pem = read_or_empty(&arg(8));
    config.require_client_cert = arg(9) == "1";
    config.key_passphrase = if arg(10) == "-" { "" } else { arg(10) };
    config.session_cache_capacity = parse_int(&arg(11));
    var server = tls_server_new(&config);
    let count = parse_int(&arg(12));
    var done = 0;
    while done < count {
        println("LISTENING");
        var result = tls_server_accept_port(&mut server,
            parse_int(&arg(1)));
        var accepted = true;
        var conn = match result {
            Ok(c) => c,
            Err(reason) => {
                println("ACCEPT FAILED: " + reason);
                accepted = false;
                // Placeholder never used: accepted is false.
                match tls_server_accept_port(&mut server, 0) {
                    Ok(c2) => c2,
                    Err(r2) => {
                        println("placeholder failed");
                        return 1;
                    }
                }
            }
        };
        if !accepted {
            done += 1;
            continue;
        }
        println("ACCEPTED version=" + tls_version_name(&conn)
            + " resumed=" + to_string(tls_resumed(&conn)));
        var rounds = 0;
        while rounds < 100 {
            let chunk = tls_recv(&mut conn);
            if chunk.len() == 0 { break; }
            if !tls_send(&mut conn, &chunk) { break; }
            rounds += 1;
        }
        tls_close(&mut conn);
        println("SERVED");
        done += 1;
    }
    println("SERVER DONE");
    return 0;
}
"""

X509_SRC = """
import "__ROOT__/std/tls.yev";
fn read_or_empty(path: &String) -> String {
    return match read_file(path) {
        Ok(c) => c, Err(e) => ""
    };
}
fn main() -> Int {
    // args: mode chain_pem roots_pem hostname extra
    let mode = arg(1);
    if mode == "verify" {
        let chain = match x509_parse_pem_all(
                &read_or_empty(&arg(2))) {
            Some(certs) => certs,
            None => {
                println("parse_failed");
                return 1;
            }
        };
        let roots = match x509_parse_pem_all(
                &read_or_empty(&arg(3))) {
            Some(certs) => certs,
            None => {
                println("roots_failed");
                return 1;
            }
        };
        match x509_verify_chain(&chain, &roots, &arg(4),
                time_ms() / 1000) {
            Ok(n) => println("verify=ok " + to_string(n)),
            Err(reason) => println("verify=err " + reason)
        };
        if chain.len() > 0 {
            println("aia_ca_issuers="
                + to_string(chain[0].aia_ca_issuers.len()));
            println("must_staple="
                + to_string(chain[0].must_staple));
            println("san_emails="
                + to_string(chain[0].san_emails.len()));
        }
        return 0;
    }
    if mode == "key" {
        // args: key key_pem passphrase
        let pass = if arg(3) == "-" { "" } else { arg(3) };
        match x509_parse_private_key_pem_passphrase(
                &read_or_empty(&arg(2)), &pass) {
            Some(key) => println("key=ok kind="
                + to_string(key.kind)),
            None => println("key=none")
        };
        return 0;
    }
    println("unknown mode");
    return 1;
}
"""


def openssl(*args, cwd, inp=None):
    result = subprocess.run(["openssl", *args], cwd=cwd, input=inp,
                            capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"openssl {args}: {result.stderr}")
    return result


def make_ca(tmp, name, curve=None, extra=()):
    key = tmp / f"{name}_key.pem"
    cert = tmp / f"{name}.pem"
    if curve:
        openssl("ecparam", "-genkey", "-name", curve,
                "-noout", "-out", str(key), cwd=tmp)
    else:
        openssl("genrsa", "-out", str(key), "2048", cwd=tmp)
    openssl("req", "-new", "-x509", "-key", str(key),
            "-out", str(cert), "-days", "2", "-sha256",
            "-subj", f"/CN={name}",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign",
            *extra, cwd=tmp)
    return cert, key


def make_leaf(tmp, name, ca_cert, ca_key, san, curve=None,
              ext_lines=(), digest="sha256"):
    key = tmp / f"{name}_key.pem"
    csr = tmp / f"{name}.csr"
    cert = tmp / f"{name}.pem"
    if curve:
        openssl("ecparam", "-genkey", "-name", curve,
                "-noout", "-out", str(key), cwd=tmp)
    else:
        openssl("genrsa", "-out", str(key), "2048", cwd=tmp)
    openssl("req", "-new", "-key", str(key), "-out", str(csr),
            "-subj", f"/CN={san}", cwd=tmp)
    ext = "\n".join([f"subjectAltName=DNS:{san}",
                     "basicConstraints=CA:FALSE", *ext_lines]) + "\n"
    openssl("x509", "-req", "-in", str(csr), "-CA", str(ca_cert),
            "-CAkey", str(ca_key), "-CAcreateserial",
            "-out", str(cert), "-days", "2", f"-{digest}",
            "-extfile", "/dev/stdin", cwd=tmp, inp=ext)
    chain = tmp / f"{name}_chain.pem"
    chain.write_text(cert.read_text() + ca_cert.read_text())
    return cert, key, chain


def py_tls_server(cert, key, curve=None, max_version=None,
                  min_version=None):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(cert), str(key))
    if curve:
        ctx.set_ecdh_curve(curve)
    if max_version:
        ctx.maximum_version = max_version
    if min_version:
        ctx.minimum_version = min_version
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]
    state = {}

    def serve():
        try:
            conn, _ = listener.accept()
            with ctx.wrap_socket(conn, server_side=True) as tls:
                state["version"] = tls.version()
                state["cipher"] = tls.cipher()
                data = tls.recv(1024)
                if data:
                    tls.sendall(data)
                time.sleep(0.2)
        except Exception as exc:  # noqa: BLE001
            state["error"] = str(exc)
        finally:
            listener.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    return port, thread, state


def client_args(port, sni, ca, groups="", min_v=771, max_v=772,
                crl="-", require_crl="0", session_in="-",
                session_out="-", fetch_aia="0", client_cert="-",
                client_key="-", passphrase="-", host="127.0.0.1"):
    return [host, str(port), sni, str(ca), groups, str(min_v),
            str(max_v), str(crl), require_crl, str(session_in),
            str(session_out), fetch_aia, str(client_cert),
            str(client_key), passphrase]


def start_yev_server(exe, tmp, chain, key, groups="",
                     min_v=771, max_v=772, staple="-",
                     client_ca="-", require_client="0",
                     passphrase="-", cache=0, count=1):
    port = free_port()
    proc = subprocess.Popen(
        [str(exe), str(port), str(chain), str(key), groups,
         str(min_v), str(max_v), str(staple), str(client_ca),
         require_client, passphrase, str(cache), str(count)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    # Wait for the LISTENING line, then give accept_port a
    # moment to bind. (Probing with a TCP connection would
    # consume one accept from the server's count.)
    line = proc.stdout.readline()
    if "LISTENING" not in line:
        raise RuntimeError(f"yev server did not start: {line}")
    time.sleep(0.5)
    return port, proc


def finish_server(proc, timeout=20):
    try:
        out, _ = proc.communicate(timeout=timeout)
        return out
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
        return out + "\n[server killed: did not exit]"


def run_client_retry(exe, args, timeout=90):
    # A YEV server may still be validating credentials
    # (e.g. decrypting a PKCS#8 key) before it binds; a
    # refused TCP connection does not consume an accept.
    deadline = time.time() + 60
    while True:
        result = run(exe, args, timeout=timeout)
        if "TCP connect failed" not in result.stdout \
                or time.time() > deadline:
            return result
        time.sleep(0.5)


def test_tls(tmp):
    client_exe = build(TLS_CLIENT_SRC, tmp, "tls6_client")
    server_exe = build(TLS_SERVER_SRC, tmp, "tls6_server")
    x509_exe = build(X509_SRC, tmp, "x5096")

    # P-384 CA + leaf + client cert.
    p384_ca, p384_ca_key = make_ca(tmp, "p384ca", curve="secp384r1")
    p384_leaf, p384_leaf_key, p384_chain = make_leaf(
        tmp, "p384leaf", p384_ca, p384_ca_key, "localhost",
        curve="secp384r1", digest="sha384")
    p384_client, p384_client_key, p384_client_chain = make_leaf(
        tmp, "p384client", p384_ca, p384_ca_key, "client",
        curve="secp384r1", digest="sha384",
        ext_lines=["extendedKeyUsage=clientAuth"])
    rsa_ca, rsa_ca_key = make_ca(tmp, "rsaca")
    rsa_leaf, rsa_leaf_key, rsa_chain = make_leaf(
        tmp, "rsaleaf", rsa_ca, rsa_ca_key, "localhost")
    other_ca, _ = make_ca(tmp, "otherca")

    # TLS 1.3, P-384 group forced both sides, P-384 cert.
    port, thread, state = py_tls_server(
        p384_chain, p384_leaf_key, curve="secp384r1")
    result = run(client_exe, client_args(port, "localhost",
                                         p384_ca, groups="24"),
                 timeout=90)
    thread.join(10)
    check("CLIENT OK" in result.stdout
          and "version=TLSv1.3" in result.stdout,
          "TLS1.3 secp384r1 group + P-384 cert vs Python ssl",
          result.stdout + result.stderr)
    # X448 group forced.
    try:
        port, thread, state = py_tls_server(
            rsa_chain, rsa_leaf_key, curve="X448")
        result = run(client_exe, client_args(port, "localhost",
                                             rsa_ca, groups="30"),
                     timeout=90)
        thread.join(10)
        check("CLIENT OK" in result.stdout,
              "TLS1.3 X448 group vs Python ssl",
              result.stdout + result.stderr)
    except (ValueError, ssl.SSLError) as exc:
        check(False, "TLS1.3 X448 group vs Python ssl",
              f"python ssl lacks X448: {exc}")
    # TLS 1.2, P-384 cert + secp384r1 ECDHE.
    port, thread, state = py_tls_server(
        p384_chain, p384_leaf_key, curve="secp384r1",
        max_version=ssl.TLSVersion.TLSv1_2)
    result = run(client_exe, client_args(
        port, "localhost", p384_ca, groups="24",
        min_v=771, max_v=771), timeout=90)
    thread.join(10)
    check("CLIENT OK" in result.stdout
          and "version=TLSv1.2" in result.stdout,
          "TLS1.2 ECDSA P-384 + secp384r1 ECDHE vs Python ssl",
          result.stdout + result.stderr)
    # Mandatory verification still enforced.
    port, thread, state = py_tls_server(rsa_chain, rsa_leaf_key)
    result = run(client_exe, client_args(port, "localhost",
                                         other_ca), timeout=90)
    thread.join(10)
    check(result.returncode != 0 and "TLS FAILED" in result.stdout,
          "wrong CA still rejected (mandatory verification)",
          result.stdout)
    port, thread, state = py_tls_server(rsa_chain, rsa_leaf_key)
    result = run(client_exe, client_args(port, "wrong.example",
                                         rsa_ca), timeout=90)
    thread.join(10)
    check(result.returncode != 0 and "TLS FAILED" in result.stdout,
          "wrong hostname still rejected", result.stdout)

    # YEV server: P-384 group + mTLS with P-384 client cert.
    port, proc = start_yev_server(
        server_exe, tmp, p384_chain, p384_leaf_key, groups="24",
        client_ca=p384_ca, require_client="1")
    result = run_client_retry(client_exe, client_args(
        port, "localhost", p384_ca, groups="24",
        client_cert=p384_client_chain,
        client_key=p384_client_key), timeout=90)
    out = finish_server(proc)
    check("CLIENT OK" in result.stdout and "ACCEPTED" in out,
          "YEV mTLS P-384 client cert + secp384r1 group",
          result.stdout + out)
    # Encrypted PKCS#8 server key, right and wrong passphrase.
    enc_key = tmp / "enc_key.pem"
    openssl("pkcs8", "-topk8", "-in", str(rsa_leaf_key),
            "-out", str(enc_key), "-passout", "pass:stage6pw",
            cwd=tmp)
    result = run(x509_exe, ["key", str(enc_key), "stage6pw"])
    check("key=ok" in result.stdout,
          "encrypted PKCS#8 parses with passphrase", result.stdout)
    result = run(x509_exe, ["key", str(enc_key), "wrongpw"])
    check("key=none" in result.stdout,
          "encrypted PKCS#8 wrong passphrase rejected",
          result.stdout)
    port, proc = start_yev_server(
        server_exe, tmp, rsa_chain, enc_key,
        passphrase="stage6pw")
    result = run_client_retry(client_exe, client_args(
        port, "localhost", rsa_ca), timeout=90)
    out = finish_server(proc)
    check("CLIENT OK" in result.stdout,
          "YEV server with encrypted PKCS#8 key",
          result.stdout + out)

    # Session-ID resumption: YEV server cache, TLS 1.2,
    # no ticket key configured.
    session_file = tmp / "session.txt"
    port, proc = start_yev_server(
        server_exe, tmp, rsa_chain, rsa_leaf_key,
        min_v=771, max_v=771, cache=16, count=2)
    first = run_client_retry(client_exe, client_args(
        port, "localhost", rsa_ca, min_v=771, max_v=771,
        session_out=session_file), timeout=90)
    second = run_client_retry(client_exe, client_args(
        port, "localhost", rsa_ca, min_v=771, max_v=771,
        session_in=session_file), timeout=90)
    out = finish_server(proc)
    check("CLIENT OK" in first.stdout
          and "resumed=false" in first.stdout,
          "session-ID first handshake full", first.stdout + out)
    check("CLIENT OK" in second.stdout
          and "resumed=true" in second.stdout,
          "TLS1.2 session-ID resumption via server cache",
          second.stdout + out)

    # openssl ca for CRL + OCSP.
    ca_dir = tmp / "ca"
    ca_dir.mkdir()
    (ca_dir / "index.txt").write_text("")
    (ca_dir / "serial").write_text("1000\n")
    (ca_dir / "crlnumber").write_text("1000\n")
    (ca_dir / "ca.cnf").write_text(
        "[ca]\ndefault_ca=myca\n[myca]\n"
        "database=index.txt\nserial=serial\n"
        "crlnumber=crlnumber\nnew_certs_dir=.\n"
        f"certificate={rsa_ca}\nprivate_key={rsa_ca_key}\n"
        "default_md=sha256\ndefault_crl_days=2\nunique_subject=no\n"
        "policy=pol\ncopy_extensions=copy\n"
        "[pol]\ncommonName=supplied\n"
        "[ext]\nsubjectAltName=DNS:localhost\n"
        "basicConstraints=CA:FALSE\n"
        "[ext_staple]\nsubjectAltName=DNS:localhost\n"
        "basicConstraints=CA:FALSE\n"
        "tlsfeature=status_request\n")

    def ca_issue(name, ext="ext"):
        key = tmp / f"{name}_key.pem"
        csr = tmp / f"{name}.csr"
        cert = tmp / f"{name}.pem"
        openssl("genrsa", "-out", str(key), "2048", cwd=tmp)
        openssl("req", "-new", "-key", str(key), "-out", str(csr),
                "-subj", "/CN=localhost", cwd=tmp)
        openssl("ca", "-batch", "-config", "ca.cnf", "-in",
                str(csr), "-out", str(cert), "-extensions", ext,
                "-days", "2", cwd=ca_dir)
        chain = tmp / f"{name}_chain.pem"
        chain.write_text(cert.read_text() + rsa_ca.read_text())
        return cert, key, chain

    good_leaf, good_key, good_chain = ca_issue("goodleaf")
    bad_leaf, bad_key, bad_chain = ca_issue("badleaf")
    staple_leaf, staple_key, staple_chain = ca_issue(
        "stapleleaf", ext="ext_staple")
    openssl("ca", "-config", "ca.cnf", "-revoke",
            str(bad_leaf), cwd=ca_dir)
    crl = tmp / "crl.pem"
    openssl("ca", "-config", "ca.cnf", "-gencrl", "-out",
            str(crl), cwd=ca_dir)

    # CRL: revoked leaf rejected, good leaf accepted,
    # require_crl without CRL fails.
    port, thread, state = py_tls_server(bad_chain, bad_key)
    result = run(client_exe, client_args(
        port, "localhost", rsa_ca, crl=crl), timeout=90)
    thread.join(10)
    check(result.returncode != 0 and "revoked" in result.stdout,
          "CRL revoked certificate rejected", result.stdout)
    port, thread, state = py_tls_server(good_chain, good_key)
    result = run(client_exe, client_args(
        port, "localhost", rsa_ca, crl=crl, require_crl="1"),
        timeout=90)
    thread.join(10)
    check("CLIENT OK" in result.stdout,
          "CRL good certificate accepted (required)",
          result.stdout)
    port, thread, state = py_tls_server(good_chain, good_key)
    result = run(client_exe, client_args(
        port, "localhost", rsa_ca, require_crl="1"), timeout=90)
    thread.join(10)
    check(result.returncode != 0 and "TLS FAILED" in result.stdout,
          "require_crl without CRL fails closed", result.stdout)

    # OCSP stapling: good staple accepted, revoked staple
    # rejected, must-staple without staple rejected.
    def ocsp_response(cert, name):
        resp = tmp / f"{name}.der"
        openssl("ocsp", "-issuer", str(rsa_ca), "-cert",
                str(cert), "-CA", str(rsa_ca), "-rsigner",
                str(rsa_ca), "-rkey", str(rsa_ca_key),
                "-respout", str(resp), "-index", "index.txt",
                cwd=ca_dir)
        hexfile = tmp / f"{name}.hex"
        hexfile.write_text(resp.read_bytes().hex())
        return hexfile

    good_ocsp = ocsp_response(good_leaf, "ocsp_good")
    bad_ocsp = ocsp_response(bad_leaf, "ocsp_bad")
    port, proc = start_yev_server(
        server_exe, tmp, good_chain, good_key, staple=good_ocsp)
    result = run_client_retry(client_exe, client_args(
        port, "localhost", rsa_ca), timeout=90)
    out = finish_server(proc)
    check("CLIENT OK" in result.stdout,
          "OCSP staple (good) accepted", result.stdout + out)
    port, proc = start_yev_server(
        server_exe, tmp, bad_chain, bad_key, staple=bad_ocsp)
    result = run_client_retry(client_exe, client_args(
        port, "localhost", rsa_ca), timeout=90)
    out = finish_server(proc)
    check(result.returncode != 0 and "revoked" in result.stdout,
          "OCSP staple (revoked) rejected", result.stdout + out)
    port, proc = start_yev_server(
        server_exe, tmp, staple_chain, staple_key)
    result = run_client_retry(client_exe, client_args(
        port, "localhost", rsa_ca), timeout=90)
    out = finish_server(proc)
    check(result.returncode != 0
          and "stapling" in result.stdout,
          "must-staple certificate without staple rejected",
          result.stdout + out)
    result = run(x509_exe, ["verify", str(staple_chain),
                            str(rsa_ca), "localhost"])
    check("must_staple=true" in result.stdout,
          "TLS Feature must-staple parsed", result.stdout)

    # Name constraints: intermediate permitting example.com.
    inter_key = tmp / "inter_key.pem"
    inter_csr = tmp / "inter.csr"
    inter = tmp / "inter.pem"
    openssl("genrsa", "-out", str(inter_key), "2048", cwd=tmp)
    openssl("req", "-new", "-key", str(inter_key), "-out",
            str(inter_csr), "-subj", "/CN=inter", cwd=tmp)
    openssl("x509", "-req", "-in", str(inter_csr), "-CA",
            str(rsa_ca), "-CAkey", str(rsa_ca_key),
            "-CAcreateserial", "-out", str(inter), "-days", "2",
            "-sha256", "-extfile", "/dev/stdin", cwd=tmp,
            inp="basicConstraints=critical,CA:TRUE,pathlen:0\n"
                "keyUsage=critical,keyCertSign,cRLSign\n"
                "nameConstraints=critical,permitted;DNS:example.com\n")
    good_nc, good_nc_key, _ = make_leaf(
        tmp, "goodnc", inter, inter_key, "good.example.com")
    bad_nc, bad_nc_key, _ = make_leaf(
        tmp, "badnc", inter, inter_key, "bad.other.com")
    good_nc_chain = tmp / "goodnc_full.pem"
    good_nc_chain.write_text(
        good_nc.read_text() + inter.read_text())
    bad_nc_chain = tmp / "badnc_full.pem"
    bad_nc_chain.write_text(bad_nc.read_text() + inter.read_text())
    result = run(x509_exe, ["verify", str(good_nc_chain),
                            str(rsa_ca), "good.example.com"])
    check("verify=ok" in result.stdout,
          "name constraints permitted DNS accepted",
          result.stdout)
    result = run(x509_exe, ["verify", str(bad_nc_chain),
                            str(rsa_ca), "bad.other.com"])
    check("verify=err" in result.stdout
          and "name constraint" in result.stdout,
          "name constraints excluded DNS rejected",
          result.stdout)
    # Out-of-order chain with an extra unrelated cert: path
    # search still finds leaf -> intermediate -> root.
    shuffled = tmp / "shuffled.pem"
    # Leaf first (as TLS requires), intermediates shuffled
    # with an unrelated extra certificate in between.
    shuffled.write_text(good_nc.read_text()
                        + other_ca.read_text() + inter.read_text())
    result = run(x509_exe, ["verify", str(shuffled),
                            str(rsa_ca), "good.example.com"])
    check("verify=ok" in result.stdout,
          "out-of-order chain with extra cert path-searched",
          result.stdout)

    # AIA caIssuers fetch: leaf only presented, intermediate
    # fetched over plain HTTP from a local server.
    http_port = free_port()
    aia_leaf, aia_key, _ = make_leaf(
        tmp, "aialeaf", inter, inter_key, "good.example.com",
        ext_lines=[
            "authorityInfoAccess=caIssuers;"
            f"URI:http://127.0.0.1:{http_port}/inter.pem"])
    # NOTE: intermediate has name constraints; the AIA leaf
    # is inside example.com so it verifies once fetched.
    handler = http.server.SimpleHTTPRequestHandler

    class Quiet(handler):
        def log_message(self, *args):
            pass

    httpd = http.server.HTTPServer(
        ("127.0.0.1", http_port),
        lambda *a, **kw: Quiet(*a, directory=str(tmp), **kw))
    thread_http = threading.Thread(target=httpd.serve_forever,
                                   daemon=True)
    thread_http.start()
    try:
        port, thread, state = py_tls_server(aia_leaf, aia_key)
        result = run(client_exe, client_args(
            port, "good.example.com", rsa_ca, fetch_aia="1"),
            timeout=90)
        thread.join(10)
        check("CLIENT OK" in result.stdout,
              "AIA caIssuers fetched to complete chain",
              result.stdout + result.stderr)
        port, thread, state = py_tls_server(aia_leaf, aia_key)
        result = run(client_exe, client_args(
            port, "good.example.com", rsa_ca), timeout=90)
        thread.join(10)
        check(result.returncode != 0
              and "TLS FAILED" in result.stdout,
              "incomplete chain without AIA fetch rejected",
              result.stdout)
    finally:
        httpd.shutdown()

    # IPv6 dialing to a Python AF_INET6 TLS server.
    try:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(str(rsa_chain), str(rsa_leaf_key))
        listener = socket.socket(socket.AF_INET6,
                                 socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET,
                            socket.SO_REUSEADDR, 1)
        listener.bind(("::1", 0))
        listener.listen(1)
        v6_port = listener.getsockname()[1]

        def serve6():
            try:
                conn, _ = listener.accept()
                with ctx.wrap_socket(conn,
                                     server_side=True) as tls:
                    data = tls.recv(1024)
                    if data:
                        tls.sendall(data)
                    time.sleep(0.2)
            except Exception:
                pass
            finally:
                listener.close()

        thread6 = threading.Thread(target=serve6, daemon=True)
        thread6.start()
        result = run(client_exe, client_args(
            v6_port, "localhost", rsa_ca, host="::1"),
            timeout=90)
        thread6.join(10)
        check("CLIENT OK" in result.stdout,
              "TLS over IPv6 ::1 dialing",
              result.stdout + result.stderr)
    except OSError as exc:
        check(False, "TLS over IPv6 ::1 dialing",
              f"no IPv6 loopback: {exc}")


def main():
    if not YEVC.exists():
        print(f"missing {YEVC}; build release first")
        return 2
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as tmp_name:
        tmp = Path(tmp_name)
        test_crypto(tmp)
        test_engines(tmp)
        test_sqlite(tmp)
        test_tls(tmp)
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", *FAILURES, sep="\n  ")
        return 1
    print("CHECK CLOSURE STAGE6 PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
