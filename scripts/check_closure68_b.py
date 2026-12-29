#!/usr/bin/env python3
"""Closure68-b: std/generator, log, net_idna, testkit,
mqtt, io.

Fresh subset absent from the recent audit lists.
Differential oracles: Python idna (UTS #46), math.isclose,
pathlib, MQTT 3.1.1 sections 1.5.3/2.2.3/4.7. Every
defect was reproduced (trap or wrong value) on the base
before fixing. Additions only, no new units in this batch (118 then; 162 after later units):

1. generator: gen_range trapped on overflow after its
   last value at the INT_MAX/INT_MIN edge (the async
   range already stopped); now stops like Python range.
2. log: log_replace_all sliced one byte at a time and
   trapped on any Arabic/non-ASCII text; level 999 was
   recorded and enabled(999) was true.
3. net_idna: valid A-labels were refused by ni_to_ascii,
   symbols/emoji/NBSP/leading combining marks validated,
   soft-hyphen was punycoded instead of mapping-ignored,
   Persian ZWNJ labels were refused as format chars,
   ni_to_unicode ignored verify_dns_length.
4. testkit: assert_near(inf, inf, 0) failed,
   testkit_eventually(INT_MAX) trapped on deadline
   overflow, full-range draws never left lo..lo+1e6,
   and INT_MAX was unreachable inclusively.
5. mqtt: control/noncharacter string fields validated
   (1.5.3), non-minimal remaining-length decoded,
   forged QoS-3/DUP-at-QoS-0 publishes parsed, negative
   offsets trapped, forged next_packet_id trapped.
6. io: delete_recursive("sub/..") emptied the working
   directory (guard was a 4-string denylist; "//",
   "./", "/." also bypassed), copy_directory into
   itself recursed, forged Bytes elements sliced
   through, io_watch_parse trapped on long digit runs.

yevc from YEV_YEVC, target/, ../yev/target/ or PATH;
static checks still run without it.
"""
import math
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import PurePosixPath

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


for unit in ("generator", "log", "net_idna", "testkit",
             "mqtt", "io"):
    check("closure68-b fix in " + unit,
          "closure68-b" in (ROOT / "std" / (unit + ".yev"))
          .read_text())
check("162 std units",
      len(list((ROOT / "std").glob("*.yev"))) == 162)

# Oracles.
check("oracle isclose/pathlib",
      math.isclose(float("inf"), float("inf"))
      and str(PurePosixPath("//a").parent) == "//"
      and PurePosixPath("..txt").suffix == ".txt")
try:
    import idna
    check("oracle idna uts46",
          idna.encode("xn--bcher-kva.ch", uts46=True)
          == b"xn--bcher-kva.ch"
          and idna.encode("bücher.ch", uts46=True)
          == b"xn--bcher-kva.ch"
          and idna.encode("a\u00adb.com", uts46=True)
          == b"ab.com"
          and idna.encode("می‌خواهم.com", uts46=True)
          == b"xn--mgbn2ecje63gr19l.com")
    for bad in ("☃.com", "😀.com", "a\u00a0b.com",
                "\u0301a.com", "a\u200cb.com"):
        try:
            idna.encode(bad, uts46=True)
            check("oracle idna rejects " + repr(bad), False)
        except Exception:
            pass
except ImportError:
    print("skip - idna oracle unavailable")

PROBES = {
    "generator": """import "{root}/std/generator.yev";
fn main() -> Int {
    for v in gen_range(9223372036854775806,
            9223372036854775807, 5) {
        println(to_string(v));
    }
    for v in gen_range(0 - 9223372036854775807,
            0 - 9223372036854775807 - 1, 0 - 5) {
        println(to_string(v));
    }
    var sum = 0;
    for v in gen_range(0, 10, 3) { sum = sum + v; }
    println("sum " + to_string(sum) + " "
        + to_string(gen_count(gen_range(5, 0, 0 - 2))));
    return 0;
}
""",
    "log": """import "{root}/std/log.yev";
fn main() -> Int {
    println(log_replace_all(&"مرحبا secret عالم secret",
        &"secret", &"[x]"));
    println(log_replace_all(&"مرحبا بالعالم",
        &"secret", &"[x]"));
    var lg = Logger::buffered(&"t", LOG_INFO, 16);
    println(to_string(lg.enabled(999)) + " "
        + to_string(lg.log(999, &"hi")) + " "
        + to_string(lg.count()) + " "
        + to_string(lg.info(&"ok")) + " "
        + to_string(lg.count()));
    return 0;
}
""",
    "net_idna": """import "{root}/std/net_idna.yev";
fn show(d: &String) -> Unit {
    let o = ni_options_default();
    let r = ni_to_ascii(d, &o);
    println(to_string(r.ok) + " " + r.value);
}
fn main() -> Int {
    show(&"xn--bcher-kva.ch");
    show(&"XN--BCHER-KVA.CH");
    show(&"xn--n3h.com");
    show(&"bücher.ch");
    show(&"☃.com");
    show(&"a\\u{00ad}b.com");
    show(&"a\\u{200c}b.com");
    show(&"می‌خواهم.com");
    show(&"مثال.com");
    let o = ni_options_default();
    let long = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.com";
    println("tounicode64 "
        + to_string(ni_to_unicode(&long, &o).ok));
    println("back "
        + ni_to_unicode(&"xn--bcher-kva.ch", &o).value);
    return 0;
}
""",
    "testkit": """import "{root}/std/testkit.yev";
fn yes() -> Bool { return true; }
fn main() -> Int {
    var s = testkit_suite_new(&"s", 1);
    let inf = 1.0 / 0.0;
    println(to_string(testkit_assert_near(
        &mut s, &"inf", inf, inf, 0.0)) + " "
        + to_string(testkit_assert_near(
            &mut s, &"nan", 0.0 / 0.0, 0.0 / 0.0, 1.0)));
    println(to_string(testkit_eventually(
        &mut s, &"e", 9223372036854775807, yes)));
    var rng = testkit_rng_new(42);
    var seen = [false, false, false];
    var i = 0;
    while i < 300 {
        let v = testkit_rng_range_inclusive(&mut rng,
            9223372036854775805, 9223372036854775807);
        seen[v - 9223372036854775805] = true;
        i = i + 1;
    }
    println(to_string(seen[0]) + " " + to_string(seen[1])
        + " " + to_string(seen[2]));
    var rng2 = testkit_rng_new(7);
    var hi_seen = false;
    var lo_seen = false;
    i = 0;
    while i < 2000 {
        let v = testkit_rng_range(&mut rng2,
            0 - 9223372036854775807 - 1,
            9223372036854775807);
        if v > 1000000000000 { hi_seen = true; }
        if v < 0 - 1000000000000 { lo_seen = true; }
        i = i + 1;
    }
    println(to_string(hi_seen) + " " + to_string(lo_seen));
    return 0;
}
""",
    "mqtt": """import "{root}/std/mqtt.yev";
fn main() -> Int {
    println(to_string(mqtt_utf8_valid(&"a\\u{0001}b"))
        + " " + to_string(mqtt_utf8_valid(&"a\\u{007f}b"))
        + " " + to_string(mqtt_utf8_valid(&"a\\u{0085}b"))
        + " " + to_string(mqtt_utf8_valid(&"a\\u{fdd0}b"))
        + " " + to_string(mqtt_utf8_valid(&"مثال")));
    let nonmin = byte_string(192) + byte_string(128)
        + byte_string(0);
    println("nonmin "
        + to_string(mqtt_decode_packet(&nonmin).ok) + " "
        + to_string(mqtt_decode_packet(
            &mqtt_pingreq_packet()).ok));
    var forged = mqtt_decode_packet(&mqtt_publish_packet(
        &"a/b", &"hi", 1, false, false, 7));
    forged.flags = 14;
    println("qos3 "
        + to_string(mqtt_parse_publish(&forged).ok));
    println("offset "
        + to_string(mqtt_decode_remaining_length(
            &"abc", 0 - 1).0) + " "
        + to_string(mqtt_read_u16(&"a", 0)));
    var conn = mqtt_dead_conn();
    conn.next_packet_id = 9223372036854775807;
    println("alloc "
        + to_string(mqtt_conn_allocate_id(&mut conn)));
    println("match "
        + to_string(mqtt_topic_matches(&"sport/#", &"sport"))
        + " " + to_string(mqtt_topic_matches(
            &"#", &"$SYS/x")));
    return 0;
}
""",
    "io": """import "{root}/std/io.yev";
fn show(name: &String, r: Result<(), IoError>) -> Unit {
    match r {
        Ok(u) => { println(name + " ok"); },
        Err(e) => {
            println(name + " err " + io_error_kind(&e));
        }
    };
}
fn main() -> Int {
    show(&"write", writeText(&path_new(&"keep.txt"), &"keep"));
    show(&"dotdot",
        delete_recursive(&path_new(&"sub/..")));
    show(&"dotslash", delete_recursive(&path_new(&"./")));
    show(&"slashes", delete_recursive(&path_new(&"//")));
    show(&"rootdot", delete_recursive(&path_new(&"/.")));
    show(&"copyinside", copy_directory(
        &path_new(&"sub"), &path_new(&"sub/copy")));
    println("keep "
        + to_string(exists(&path_new(&"keep.txt"))));
    var forged = Bytes { data: [65, 999] };
    match bytes_get(&forged, 1) {
        Some(v) => { println("get " + to_string(v)); },
        None => { println("get none"); }
    };
    match bytes_slice(&forged, 0, 2) {
        Ok(b) => { println("slice ok"); },
        Err(e) => { println("slice err"); }
    };
    println("watch " + to_string(io_watch_parse(
        &"99999999999999999999999 1 a\\n", 0).0) + " "
        + to_string(io_watch_parse(&"256 1 a\\n", 0).0));
    return 0;
}
""",
}

EXPECTED = {
    "generator": ["9223372036854775806",
                  "-9223372036854775807",
                  "sum 18 3"],
    "log": ["مرحبا [x] عالم [x]",
            "مرحبا بالعالم",
            "false false 0 true 1"],
    "net_idna": ["true xn--bcher-kva.ch",
                 "true xn--bcher-kva.ch",
                 "false ",
                 "true xn--bcher-kva.ch",
                 "false ",
                 "true ab.com",
                 "false ",
                 "true xn--mgbn2ecje63gr19l.com",
                 "true xn--mgbh0fb.com",
                 "tounicode64 false",
                 "back bücher.ch"],
    "testkit": ["true false", "true", "true true true",
                "true true"],
    "mqtt": ["false false false false true",
             "nonmin false true",
             "qos3 false",
             "offset -2 -1",
             "alloc 1",
             "match true false"],
    "io": ["write ok",
           "dotdot err InvalidInput",
           "dotslash err InvalidInput",
           "slashes err InvalidInput",
           "rootdot err InvalidInput",
           "copyinside err InvalidInput",
           "keep true",
           "get none",
           "slice err",
           "watch -1 256"],
}

yevc = os.environ.get("YEV_YEVC")
if not yevc:
    for cand in (ROOT / "target/release/yevc",
                 ROOT / "target/debug/yevc",
                 ROOT.parent / "yev/target/release/yevc"):
        if cand.exists() and os.access(cand, os.X_OK):
            yevc = str(cand)
            break
if not yevc:
    yevc = shutil.which("yevc")

if not yevc:
    print("skip - no yevc binary found for probe run")
else:
    with tempfile.TemporaryDirectory() as td:
        for unit, probe_src in sorted(PROBES.items()):
            probe = pathlib.Path(td) / (
                "probe68b_%s.yev" % unit)
            probe.write_text(probe_src.replace(
                "{root}", str(ROOT)))
            r = subprocess.run([yevc, "run", str(probe)],
                               capture_output=True, text=True,
                               timeout=300, cwd=td)
            got = r.stdout.rstrip("\n").splitlines()
            check("probe %s compiles and runs" % unit,
                  r.returncode == 0)
            if got != EXPECTED[unit]:
                print(unit, "expected:", EXPECTED[unit])
                print(unit, "got:     ", got)
                print(unit, "stderr:  ", r.stderr[:500])
            check("probe %s output exact" % unit,
                  got == EXPECTED[unit])

print("FAILURES:", len(fails))
sys.exit(1 if fails else 0)
