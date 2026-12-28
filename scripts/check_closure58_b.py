#!/usr/bin/env python3
"""Closure58-b: std libraries completeness/quality pass.

Audit areas deliberately different from batches 48-57
(gfx/mobile_ui; glob/ini/validation/url/datetime/
markdown; observability/animation/resource/audio/
vision/ai; websocket/zip/http/smtp/json; server/
random/testkit/proptest/graphics3d/ml; geo/
regex_bytes/bluetooth_nfc/video; csv/toml/yaml/xml/
encoding/decimal/diff/template/time/sort/text/
localization/mqtt/math; accessibility/collections/
compiler_runtime/concurrent/debugger/generator/
hot_reload/state/sort_parallel/backoff;
contacts_calendar/location/gpu/haptics/game/kv/core/
io/biometric/media_session/sensors/maps; net_idna/
maps_pluscode14/photo/log/test/data/cloud): crypto,
db, secure_storage, security, storage, ui and device,
checked against Python oracles (hashlib/hmac/pbkdf2,
sqlite3 LIKE and AVG, bigint shifts) and the units'
own documented contracts. Each candidate was verified
by running it before any fix. Additions only, no new
units (still 118):

1. crypto: crypto_mgf1_hash hung forever on an
   unknown hash_id (every digest empty, output never
   filled); HKDF-Expand (256/384) and PBKDF2 truncated
   out-of-range bytes, so info [256] derived the same
   key as info [0]; bignum shifts of 16+ bits produced
   unnormalised/negative limbs (1<<32 = [0, 65536],
   1<<63 a negative limb) instead of Python's bigint
   result; bn_to_bytes_be trapped on a negative length.
2. db: float/float comparison fell through to
   comparing 0 against the left float, so 5.0 > 5.0,
   db_value_equals(5.0, 5.0) was false and WHERE
   x = 5.0 matched nothing; db_value_to_string trapped
   in toInt for 9.2e12..1e15; db_decode_float accepted
   exponent 1200, decoding a finite encoding to
   infinity.
3. secure_storage: clock arithmetic trapped at Int
   extremes (idle check INT_MIN vs INT_MAX, lockout
   deadline now+delay at INT_MAX, lockout remaining
   and expiry windows across the full range);
   sec_redact_log_line leaked the colon, spaced and
   JSON assignment forms and Authorization bearer/
   basic credentials (the leak closure-logtest named
   for this component).
4. security: a hand-forged Bytes with out-of-range
   elements was truncated, so hash([256]) equalled
   hash([0]) and hash([-1]) equalled hash([255]),
   against std/io's typed-error promise; hash, hmac,
   hkdf, pbkdf2, scrypt, shake, argon2id, ECDSA
   sign/verify and secureStore_put now refuse them.
5. storage: LIKE "_" matched one byte, so one Arabic
   letter needed "__" and "_" matched half of it
   (SQLite matches one character); AVG of two INT_MAX
   values errored as integer overflow where SQLite
   returns the float 9.223372036854776e18 (SUM still
   errors, as SQLite does).
6. ui: geometry trapped at Int extremes -- a virtual
   list whose heights sum past INT_MAX, scroll_by /
   scroll fraction / set_fraction on a huge range, a
   slider tapped at x=INT_MAX, layout after an
   INT_MAX-wide widget, dropdown list height
   count*h. All saturate/clamp now.
7. device: per-mille memory/swap readings trapped
   when the parser saturated a huge total at INT_MAX
   (used*1000); cpu-times total trapped summing two
   saturated fields; disk percent trapped on
   used=1 with INT_MAX available; process rss
   trapped multiplying saturated pages; a negative
   parse offset indexed before the string; battery
   capacity "50abc" and thermal "45000abc" were
   accepted as readings.

Checks: fixes present in source, 118 std units with
example + doc page each, Python-oracle values, and
one probe program per unit (the units' sec_* helper
names collide across secure_storage/security/storage,
so they cannot share a program) asserting each fix
plus Arabic behaviour found correct. yevc from
YEV_YEVC, target/, ../yev/target/, or PATH; static
checks still run without it. Probes run sequentially.
"""
import hashlib
import hmac
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


def has(path, *needles):
    text = (ROOT / path).read_text()
    return all(n in text for n in needles)


for unit in ("crypto", "db", "secure_storage", "security",
             "storage", "ui", "device"):
    check("closure58-b fix in " + unit,
          has("std/%s.yev" % unit, "closure58-b"))

std = sorted((ROOT / "std").glob("*.yev"))
check("118 std units", len(std) == 118)
check("every unit has example + doc page",
      all((ROOT / "examples/std" / (p.stem + ".yev")).exists()
          and (ROOT / "docs/std" / (p.stem + ".md")).exists()
          for p in std))

# Differential oracles (values the probes must match).
check("oracle hkdf-expand info[0]",
      hmac.new(bytes(32), bytes([0, 1]),
               hashlib.sha256).hexdigest()
      == "7fb6320ac36b44530affc2f146223122ff28f752adea33d61166ecb667a83129")
check("oracle mgf1-sha256 seed 0102",
      hashlib.sha256(bytes([1, 2, 0, 0, 0, 0])).hexdigest()
      == "361595a6901387c14718e6b6cc57183f07ed5c6440273d5adddeb76f70eea7a7")
check("oracle pbkdf2 password/salt/1",
      hashlib.pbkdf2_hmac("sha256", b"password", b"salt",
                          1, 32).hex()
      == "120fb6cffcf8b32c43e7225256c4f837a86548c92ccc35480805987cb70be17b")
conn = sqlite3.connect(":memory:")
check("oracle sqlite LIKE one Arabic char",
      conn.execute("select 'م' like '_'").fetchone()[0] == 1
      and conn.execute("select 'م' like '__'").fetchone()[0] == 0
      and conn.execute("select 'ما' like 'م_'").fetchone()[0] == 1)
conn.execute("create table t(v)")
conn.executemany("insert into t values(?)",
                 [(9223372036854775807,)] * 2)
check("oracle sqlite avg INT_MAX pair",
      conn.execute("select avg(v) from t").fetchone()[0]
      == 9.223372036854776e18)
try:
    conn.execute("select sum(v) from t").fetchone()
    sum_overflow = False
except sqlite3.OperationalError:
    sum_overflow = True
check("oracle sqlite sum INT_MAX pair overflows", sum_overflow)
check("oracle bigint shifts",
      (1 << 32) == 4294967296
      and ((2 << 32) >> 17) == 65536)

PROBES = {}

PROBES["crypto"] = """
import "{root}/std/crypto.yev";
fn limbs(v: &List<Int>) -> String {{
    var s = "";
    var i = 0;
    while i < v.len() {{
        s = s + to_string(v[i]) + ",";
        i = i + 1;
    }}
    return s;
}}
fn main() -> Int {{
    let prk = crypto_zeros(32);
    var hkdf_bad = "some";
    match crypto_hkdf_expand(&prk, &[256], 32) {{
        Some(v) => {{ hkdf_bad = "some"; }},
        None => {{ hkdf_bad = "none"; }},
    }};
    var hkdf_ok = "";
    match crypto_hkdf_expand(&prk, &[0], 32) {{
        Some(v) => {{ hkdf_ok = crypto_hex(&v); }},
        None => {{ hkdf_ok = "none"; }},
    }};
    var pbkdf2_bad = "some";
    match crypto_pbkdf2(256, &crypto_bytes_of(&"password"),
                        &[256], 1, 32) {{
        Some(v) => {{ pbkdf2_bad = "some"; }},
        None => {{ pbkdf2_bad = "none"; }},
    }};
    var pbkdf2_ok = "";
    match crypto_pbkdf2(256, &crypto_bytes_of(&"password"),
                        &crypto_bytes_of(&"salt"), 1, 32) {{
        Some(v) => {{ pbkdf2_ok = crypto_hex(&v); }},
        None => {{ pbkdf2_ok = "none"; }},
    }};
    println("crypto hkdf_bad=" + hkdf_bad + " hkdf=" + hkdf_ok);
    println("crypto mgf_bad_len="
        + to_string(crypto_mgf1_hash(999, &[1, 2], 32).len())
        + " mgf=" + crypto_hex(
            &crypto_mgf1_hash(256, &[1, 2], 32)));
    println("crypto pbkdf2_bad=" + pbkdf2_bad
        + " pbkdf2=" + pbkdf2_ok);
    println("crypto shl32=" + limbs(&crypto_bn_shl_bits(&[1], 32))
        + " shl63=" + limbs(&crypto_bn_shl_bits(&[1], 63))
        + " shr17=" + limbs(&crypto_bn_shr_bits(&[0, 0, 2], 17))
        + " roundtrip=" + limbs(&crypto_bn_shr_bits(
            &crypto_bn_shl_bits(&[4660], 40), 40)));
    return 0;
}}
"""

PROBES["db"] = """
import "{root}/std/db.yev";
fn main() -> Int {{
    println("db cmp5=" + to_string(db_value_compare(
            &db_float(5.0), &db_float(5.0)))
        + " cmpneg5=" + to_string(db_value_compare(
            &db_float(0.0 - 5.0), &db_float(0.0 - 5.0)))
        + " eq5=" + to_string(db_value_equals(
            &db_float(5.0), &db_float(5.0)))
        + " match5=" + to_string(db_matches(
            &db_float(5.0), DB_OP_EQ, &db_float(5.0)))
        + " cmp_int_float=" + to_string(db_value_compare(
            &db_int(9007199254740993),
            &db_float(9007199254740992.0))));
    var db = db_new();
    db_create_table(&mut db, &"t", ["name", "price"]);
    db_insert(&mut db, &"t", [db_text(&"قلم"), db_float(5.0)]);
    db_insert(&mut db, &"t", [db_text(&"كتاب"), db_float(5.0)]);
    db_insert(&mut db, &"t", [db_text(&"دفتر"), db_float(7.5)]);
    let q = db_where(db_query(&"t"), &"price", DB_OP_EQ,
                     db_float(5.0));
    let result = db_run(&db, &q);
    var roundtrip = "none";
    match db_deserialize(&db_serialize(&db)) {{
        Some(db2) => {{
            roundtrip = to_string(db_row_count(&db2, &"t"));
        }},
        None => {{ roundtrip = "none"; }},
    }};
    println("db where_rows=" + to_string(result.rows.len())
        + " distinct_prices=" + to_string(
            db_distinct_values(&db, &"t", &"price").len())
        + " roundtrip_rows=" + roundtrip);
    var decode_bad = "some";
    match db_decode_cell(&"F0:1200:0") {{
        Some(v) => {{ decode_bad = "some"; }},
        None => {{ decode_bad = "none"; }},
    }};
    println("db str1e13="
        + db_value_to_string(&db_float(10000000000000.0))
        + " str_neginf="
        + db_value_to_string(&db_float(0.0 - 1.0 / 0.0))
        + " decode_exp1200=" + decode_bad);
    return 0;
}}
"""

PROBES["device"] = """
import "{root}/std/device.yev";
fn main() -> Int {{
    let cpu = device_parse_cpu_times(
        &"cpu 9223372036854775807 9223372036854775807 0 0\\n",
        0 - 1);
    let disk = device_parse_disk_usage(
        &[0, 4096, 4096, 2, 1, 9223372036854775807,
          0, 0, 0, 0, 0, 255], &"/");
    let proc_stat = device_parse_process_stat(
        &"1 (x) S 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 0 0 0 9223372036854775807",
        4);
    println("device swap_mille=" + to_string(
            device_swap_used_per_mille_from(
                &"SwapTotal: 9223372036854775807 kB\\nSwapFree: 0 kB\\n"))
        + " cpu_valid=" + to_string(cpu.valid)
        + " cpu_total=" + to_string(cpu.total)
        + " disk_pct=" + to_string(disk.used_percent_x100)
        + " rss_kb=" + to_string(proc_stat.rss_kb));
    println("device batt_junk=" + to_string(
            device_parse_battery(&"Battery", &"50abc",
                &"Charging").present)
        + " batt_ok=" + to_string(device_parse_battery(
            &"Battery", &"50", &"Charging").capacity_pct)
        + " therm_junk=" + to_string(
            device_parse_thermal_milli_c(&"45000abc"))
        + " therm_neg=" + to_string(
            device_parse_thermal_milli_c(&"-5000"))
        + " uint_neg_from=" + to_string(
            device_parse_uint_from(&"123", 0 - 1))
        + " milli_neg_from=" + to_string(
            device_parse_milli_from(&"1.5", 0 - 1)));
    return 0;
}}
"""

PROBES["secure_storage"] = """
import "{root}/std/secure_storage.yev";
fn main() -> Int {{
    println("redact eq=" + sec_redact_log_line(
        &"password=hunter2 user=ibrahim"));
    println("redact colon=" + sec_redact_log_line(
        &"password: hunter2 user: ibrahim"));
    println("redact spaced=" + sec_redact_log_line(
        &"password = hunter2"));
    println("redact json=" + sec_redact_log_line(
        &"{{\\"password\\":\\"hunter2\\",\\"user\\":\\"ibrahim\\"}}"));
    println("redact auth=" + sec_redact_log_line(
        &"Authorization: Bearer abc123token"));
    println("redact plain=" + sec_redact_log_line(
        &"time: 12:30 bearer of news"));
    let maxv = 9223372036854775807;
    let minv = 0 - 9223372036854775807 - 1;
    var vault = sec_vault_new(&"salt");
    vault.unlocked = true;
    vault.last_activity = minv;
    let unlocked_extreme = sec_is_unlocked(&vault, maxv);
    vault.lockout_until = maxv;
    let remaining = sec_lockout_remaining(&vault, minv);
    var vault2 = sec_vault_new(&"salt");
    var code = 0;
    var i = 0;
    while i < 5 {{
        code = sec_unlock(&mut vault2, false, maxv);
        i = i + 1;
    }}
    var vault3 = sec_vault_new(&"salt");
    sec_unlock(&mut vault3, true, 1000);
    sec_secret_put(&mut vault3, &"k", &"v", 1000, maxv);
    println("secure unlocked_extreme="
        + to_string(unlocked_extreme)
        + " lockout_remaining=" + to_string(remaining)
        + " lockout_until=" + to_string(vault2.lockout_until)
        + " expiring_extreme=" + to_string(
            sec_expiring_within(&vault3, minv, 10))
        + " expiring_wide=" + to_string(
            sec_expiring_within(&vault3, 1000, maxv)));
    return 0;
}}
"""

PROBES["security"] = """
import "{root}/std/security.yev";
fn hexof(r: Result<Bytes, SecurityError>) -> String {{
    match r {{
        Ok(d) => {{ return crypto_hex(&d.data); }},
        Err(e) => {{ return "err:" + security_error_kind(&e); }},
    }};
    return "?";
}}
fn main() -> Int {{
    println("security hash_forged=" + hexof(
            hash(&Bytes {{ data: [256] }}, &"sha256"))
        + " hash_neg=" + hexof(
            hash(&Bytes {{ data: [0 - 1] }}, &"sha256"))
        + " hash_abc=" + hexof(
            hash(&Bytes {{ data: [97, 98, 99] }}, &"sha256")));
    println("security hmac_forged=" + hexof(hmac(
            &Bytes {{ data: [97] }},
            &Bytes {{ data: [256] }}, &"sha256"))
        + " shake_forged=" + hexof(shake128(
            &Bytes {{ data: [256] }}, 16))
        + " hash_arabic=" + hexof(hash(
            &Bytes {{ data: [217, 133] }}, &"sha256")));
    var argon = "ok";
    let forged = Bytes {{ data: [256] }};
    let salt = Bytes {{ data: [1, 2, 3, 4, 5, 6, 7, 8] }};
    match argon2id(&forged, &salt, 64, 1, 1, 16) {{
        Ok(d) => {{ argon = "ok"; }},
        Err(e) => {{ argon = "err:" + security_error_kind(&e); }},
    }};
    println("security argon_forged=" + argon);
    return 0;
}}
"""

PROBES["storage"] = """
import "{root}/std/storage.yev";
fn main() -> Int {{
    println("storage like_ar1=" + to_string(
            storage_like_match(&"_", &"م"))
        + " like_ar2=" + to_string(
            storage_like_match(&"__", &"م"))
        + " like_ar3=" + to_string(
            storage_like_match(&"م_", &"ما"))
        + " like_case=" + to_string(
            storage_like_match(&"A%", &"abc"))
        + " like_pct=" + to_string(
            storage_like_match(&"%عالم", &"مرحبا بالعالم")));
    match connect(&config_memory()) {{
        Ok(conn0) => {{
            var conn = conn0;
            execute(&mut conn, &"CREATE TABLE t (v)", &[]);
            execute(&mut conn,
                &"INSERT INTO t VALUES (9223372036854775807), (9223372036854775807)",
                &[]);
            var avg = "?";
            match query(&mut conn,
                        &"SELECT AVG(v) FROM t", &[]) {{
                Ok(rows) => {{
                    avg = value_to_string(&rows[0].values[0]);
                }},
                Err(e) => {{
                    avg = "err:" + storage_error_message(&e);
                }},
            }};
            var sum = "?";
            match query(&mut conn,
                        &"SELECT SUM(v) FROM t", &[]) {{
                Ok(rows) => {{
                    sum = value_to_string(&rows[0].values[0]);
                }},
                Err(e) => {{
                    sum = "err:" + storage_error_message(&e);
                }},
            }};
            println("storage avg_max=" + avg
                + " sum_max=" + sum);
        }},
        Err(e) => println("storage conn_err"),
    }};
    return 0;
}}
"""

PROBES["ui"] = """
import "{root}/std/ui.yev";
fn main() -> Int {{
    let maxv = 9223372036854775807;
    var vl = ui_vlist_new(&[maxv, maxv], 100, 0);
    var vl2 = ui_vlist_new(&[100, 100], 50, 0);
    ui_vlist_set_scroll(&mut vl2, 10);
    var vl3 = ui_vlist_new(&[maxv], 0, 0);
    ui_vlist_set_scroll(&mut vl3, maxv);
    println("ui vlist_total=" + to_string(
            ui_vlist_total_height(&vl))
        + " scroll_by_max=" + to_string(
            ui_vlist_scroll_by(&mut vl2, maxv))
        + " fraction=" + to_string(
            ui_vlist_scroll_fraction(&vl3))
        + " set_fraction_half=" + to_string(
            ui_vlist_set_fraction(&mut vl3, 500)));
    var app = ui_app_new(320, 240);
    let slider = ui_add_slider(&mut app, 10, 10, 200, 24, 0);
    ui_slider_set_from_x(&mut app, slider, maxv);
    let slider_max = ui_get_value(&app, slider);
    ui_slider_set_from_x(&mut app, slider, 0 - maxv);
    let slider_min = ui_get_value(&app, slider);
    let a = ui_add_label(&mut app, 0, 0, maxv, 24, &"a");
    let b = ui_add_label(&mut app, 0, 0, 10, 24, &"b");
    ui_layout_hbox(&mut app, &[a, b], 10, 0, 5);
    let lines = ui_wrap_text(&"مرحبا بالعالم", 7);
    println("ui slider_max=" + to_string(slider_max)
        + " slider_min=" + to_string(slider_min)
        + " layout_bx=" + to_string(ui_get_x(&app, b))
        + " wrap_lines=" + to_string(lines.len())
        + " wrap_first=" + lines[0]);
    return 0;
}}
"""

EXPECTED = {
    "crypto": [
        "crypto hkdf_bad=none hkdf="
        "7fb6320ac36b44530affc2f146223122ff28f752adea33d61166ecb667a83129",
        "crypto mgf_bad_len=0 mgf="
        "361595a6901387c14718e6b6cc57183f07ed5c6440273d5adddeb76f70eea7a7",
        "crypto pbkdf2_bad=none pbkdf2="
        "120fb6cffcf8b32c43e7225256c4f837a86548c92ccc35480805987cb70be17b",
        "crypto shl32=0,0,1, shl63=0,0,0,32768, "
        "shr17=0,1, roundtrip=4660,",
    ],
    "db": [
        "db cmp5=0 cmpneg5=0 eq5=true match5=true "
        "cmp_int_float=1",
        "db where_rows=2 distinct_prices=2 roundtrip_rows=3",
        "db str1e13=1.000000e13 str_neginf=-inf "
        "decode_exp1200=none",
    ],
    "device": [
        "device swap_mille=1000 cpu_valid=true "
        "cpu_total=9223372036854775807 disk_pct=1 "
        "rss_kb=9223372036854775807",
        "device batt_junk=false batt_ok=50 therm_junk=-1 "
        "therm_neg=-5000 uint_neg_from=-1 milli_neg_from=-1",
    ],
    "secure_storage": [
        "redact eq=password=[redacted] user=ibrahim",
        "redact colon=password: [redacted] user: ibrahim",
        "redact spaced=password = [redacted]",
        'redact json={"password":"[redacted]","user":"ibrahim"}',
        "redact auth=Authorization: Bearer [redacted]",
        "redact plain=time: 12:30 bearer of news",
        "secure unlocked_extreme=false "
        "lockout_remaining=9223372036854775807 "
        "lockout_until=9223372036854775807 expiring_extreme=0 "
        "expiring_wide=1",
    ],
    "security": [
        "security hash_forged=err:InvalidInput "
        "hash_neg=err:InvalidInput hash_abc="
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        "security hmac_forged=err:InvalidInput "
        "shake_forged=err:InvalidInput hash_arabic="
        "988ada1c5b979ec64d5e52f89028403777059b2d2e6fd60f350e44481858aa90",
        "security argon_forged=err:InvalidInput",
    ],
    "storage": [
        "storage like_ar1=true like_ar2=false like_ar3=true "
        "like_case=true like_pct=true",
        "storage avg_max=9.223372036854776e18 "
        "sum_max=err:integer overflow in SUM",
    ],
    "ui": [
        "ui vlist_total=9223372036854775807 "
        "scroll_by_max=150 fraction=1000 "
        "set_fraction_half=4611686018427387903",
        "ui slider_max=100 slider_min=0 "
        "layout_bx=9223372036854775807 wrap_lines=2 "
        "wrap_first=مرحبا",
    ],
}

yevc = os.environ.get("YEV_YEVC")
if not yevc:
    for cand in (ROOT / "target/release/yevc",
                 ROOT / "target/debug/yevc",
                 ROOT.parent / "yev/target/release/yevc",
                 ROOT.parent / "yev/target/debug/yevc"):
        if cand.exists() and os.access(cand, os.X_OK):
            yevc = str(cand)
            break
if not yevc:
    yevc = shutil.which("yevc")

if not yevc:
    print("skip - no yevc binary found for probe run")
else:
    with tempfile.TemporaryDirectory() as td:
        for unit in ("crypto", "db", "device",
                     "secure_storage", "security",
                     "storage", "ui"):
            probe = pathlib.Path(td) / ("probe58b_%s.yev" % unit)
            probe.write_text(PROBES[unit].format(root=ROOT))
            r = subprocess.run([yevc, "run", str(probe)],
                               capture_output=True, text=True,
                               timeout=300, cwd=td)
            got = r.stdout.rstrip("\n").splitlines()
            check("probe %s compiles and runs" % unit,
                  r.returncode == 0)
            if r.returncode != 0:
                print(unit, "stderr:", r.stderr[:500])
            if got != EXPECTED[unit]:
                print(unit, "expected:", EXPECTED[unit])
                print(unit, "got:     ", got)
                print(unit, "stderr:  ", r.stderr[:500])
            check("probe %s output exact (%d lines)"
                  % (unit, len(EXPECTED[unit])),
                  got == EXPECTED[unit])

print("failures:", len(fails))
sys.exit(1 if fails else 0)
