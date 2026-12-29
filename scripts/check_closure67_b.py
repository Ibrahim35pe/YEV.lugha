#!/usr/bin/env python3
"""Closure67-b: std/geo, maps, location, proptest,
random, sort_parallel, tzdata.

Fresh subset not heavily covered in batches 63-66
(geo/maps/location only for the sin remainder closure66-b
named; proptest/random/sort_parallel/tzdata absent from
those tracks). Differential oracles: Python math,
random/zoneinfo semantics, sorted(). Every defect was
reproduced (trap, hang or wrong value) before fixing.
Additions only, no new units in this batch (118 then; 162 after later units):

1. geo/maps/location: sin/cos returned NaN past 1e15
   (closure66-b remainder) and were wrong by ~4e-5 at
   1e12; Payne-Hanek now pins every finite Float.
   maps_sin/loc_sin(-3) were positive (sign flip on
   [-pi, -pi/2) geo fixed in wave 4). deg_to_rad(1e308)
   overflowed to inf. loc_normalize_lon(1e30) was NaN
   instead of the exact residue 16.
2. random: rng_ln(0/negative/inf) and rng_sqrt(inf)
   looped forever, hanging rng_poisson(inf) and
   triangular samples with an overflowed span
   (-1e308..1e308, where Python returns -inf).
   rng_pow_positive(0, 0) was 0, negative/inf bases
   hung; gamma(inf, beta) spun.
3. proptest: prop_int_edges(Int::MIN, Int::MAX) and
   full-range shrinking trapped on overflow; guided
   buckets <= 0 trapped, negative cases in the
   stateful/guided/record runners reported PASS,
   mismatched record bounds trapped; the failure DB
   silently lost names/counterexamples containing |
   or a newline (Arabic included) and its int parser
   trapped on long digit runs.
4. sort_parallel and tzdata audited, no defect found:
   INT_MIN/INT_MAX and Arabic parallel sorts, stable
   argsort, tzdata 2026e with 498 zones matching
   Python zoneinfo on this system.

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

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


for unit in ("geo", "maps", "location", "proptest",
             "random"):
    check("closure67-b fix in " + unit,
          "closure67-b" in (ROOT / "std" / (unit + ".yev"))
          .read_text())
check("162 std units",
      len(list((ROOT / "std").glob("*.yev"))) == 162)

# Oracles (scaled by 1e12, truncating, as the probes do).
def scaled(x):
    return int(x * 1e12)


check("oracle sin/cos huge",
      scaled(math.sin(1e12)) == -611238702376
      and scaled(math.cos(1e12)) == 791446301852
      and scaled(math.sin(1e16)) == 779688006606
      and scaled(math.cos(1e30)) == -999956460895
      and scaled(math.sin(-3.0)) == -141120008059
      and scaled(math.cos(-4.5)) == -210795799430
      and math.fmod(1e30, 360.0) == 16.0
      and math.radians(1e308) == 1.7453292519943295e306
      and 0.0 ** 0.0 == 1.0)
try:
    from zoneinfo import available_timezones
    zones = sorted(available_timezones())
    check("oracle zoneinfo zones",
          len(zones) == 498 and zones[0] == "Africa/Abidjan"
          and zones[-1] == "localtime")
except Exception:
    print("skip - zoneinfo oracle unavailable")

PROBES = {
    "geo": """import "{root}/std/geo.yev";
fn scaled(x: Float) -> Int {
    return toInt(x * 1000000000000.0);
}
fn main() -> Int {
    println(to_string(scaled(geo_sin(1e12))) + " "
        + to_string(scaled(geo_cos(1e12))) + " "
        + to_string(scaled(geo_sin(1e16))));
    println(to_string(scaled(geo_sin(1e30))) + " "
        + to_string(scaled(geo_cos(1e30))) + " "
        + to_string(scaled(geo_sin(0.0 - 1e30))));
    println(to_string(scaled(geo_sin(
        1.7976931348623157e308))) + " "
        + to_string(scaled(geo_cos(
            1.7976931348623157e308))) + " "
        + to_string(geo_sin(1.0 / 0.0)));
    println(to_string(scaled(geo_sin(0.0 - 3.0)))
        + " " + to_string(geo_deg_to_rad(1e308))
        + " " + to_string(geo_tan(1e30)));
    return 0;
}
""",
    "maps": """import "{root}/std/maps.yev";
fn scaled(x: Float) -> Int {
    return toInt(x * 1000000000000.0);
}
fn main() -> Int {
    println(to_string(scaled(maps_sin(1e12))) + " "
        + to_string(scaled(maps_cos(1e16))) + " "
        + to_string(scaled(maps_cos(1e30))));
    println(to_string(scaled(maps_sin(0.0 - 3.0)))
        + " " + to_string(scaled(maps_cos(0.0 - 4.5)))
        + " " + to_string(maps_sin(1.0 / 0.0)));
    println(to_string(maps_deg_to_rad(1e308)) + " "
        + to_string(maps_tan(1e30)));
    return 0;
}
""",
    "location": """import "{root}/std/location.yev";
fn scaled(x: Float) -> Int {
    return toInt(x * 1000000000000.0);
}
fn main() -> Int {
    println(to_string(scaled(loc_sin(1e16))) + " "
        + to_string(scaled(loc_cos(1e30))) + " "
        + to_string(scaled(loc_sin(0.0 - 3.0))));
    println(to_string(loc_normalize_lon(1e30)) + " "
        + to_string(loc_normalize_lon(0.0 - 1e30))
        + " " + to_string(loc_normalize_lon(1.0 / 0.0))
        + " " + to_string(loc_normalize_lon(540.0)));
    println(to_string(loc_deg_to_rad(1e308)));
    return 0;
}
""",
    "random": """import "{root}/std/random.yev";
fn main() -> Int {
    let inf = 1.0 / 0.0;
    println(to_string(rng_ln(0.0)) + " "
        + to_string(rng_ln(0.0 - 1.0)) + " "
        + to_string(rng_ln(inf)) + " "
        + to_string(rng_sqrt(inf)));
    var rng = rng_new(42);
    let tri = rng_triangular(&mut rng,
        0.0 - 1e308, 1e308, 0.0);
    println(to_string(tri >= 0.0 - 1e308
        && tri <= 1e308) + " "
        + to_string(rng_poisson(&mut rng, inf)));
    println(to_string(rng_pow_positive(0.0, 0.0))
        + " " + to_string(rng_pow_positive(0.0 - 2.0, 0.5))
        + " " + to_string(rng_pow_positive(inf, 0.0 - 1.0))
        + " " + to_string(rng_gamma(&mut rng, inf, 1.0)));
    var rng2 = rng_new(7);
    let u = rng_float01(&mut rng2);
    println(to_string(u >= 0.0 && u < 1.0) + " "
        + to_string(rng_range_inclusive(&mut rng2,
            0 - 9223372036854775807 - 1,
            9223372036854775807) != 0));
    return 0;
}
""",
    "proptest": """import "{root}/std/proptest.yev";
fn pred_nonneg(x: Int) -> Bool { return x >= 0; }
fn step(s: Int, c: Int) -> Int { return s + c; }
fn inv(s: Int) -> Bool { return true; }
fn rec_pred(xs: &List<Int>) -> Bool { return true; }
fn main() -> Int {
    let mx = 9223372036854775807;
    let mn = 0 - mx - 1;
    let e = prop_int_edges(mn, mx);
    println(to_string(e.len()) + " " + to_string(e[0] == mn)
        + " " + to_string(e[1] == mx - 1));
    let shrunk = prop_shrink_int(mn, mn, mx, pred_nonneg, 100);
    println(to_string(shrunk.0));
    var cfg = prop_config_cases(1, 5);
    let p = PropPredInt { p: pred_nonneg };
    let guided = prop_run_int_guided(&"y", &cfg, 0, 10, 0, &p);
    var neg = prop_config_cases(1, 0 - 5);
    let m = PropStateful { step: step, invariant: inv };
    let stateful = prop_run_stateful(&"x", &neg, 0, 3, 4, &m);
    let lows: List<Int> = [0, 0];
    let highs: List<Int> = [10];
    let rp = PropPredRecord { p: rec_pred };
    let record = prop_run_record(&"r", &cfg, &lows, &highs, &rp);
    println(to_string(guided.gave_up) + " "
        + to_string(stateful.gave_up) + " "
        + to_string(record.gave_up));
    var res = prop_fail_result(&"مرحبا|x", &cfg, 1, 0, 3,
        "orig", "\\"a|b\\nc\\"", 0, "r");
    let saved = prop_failure_db_save(&"faildb67.txt", &res);
    let loaded = prop_failure_db_load(&"faildb67.txt");
    println(to_string(saved) + " "
        + to_string(loaded.len()) + " " + loaded[0].name
        + " / " + loaded[0].counterexample);
    println(to_string(prop_parse_int_text(
            &"-9223372036854775808")) + " "
        + to_string(prop_parse_int_text(
            &"99999999999999999999999")));
    var rng = testkit_rng_new(3);
    println("[" + prop_gen_string(&mut rng, &"", 5, 1) + "] "
        + to_string(prop_gen_float(&mut rng,
            0.0 - 1e308, 1e308, 1)));
    return 0;
}
""",
    "sort_parallel": """import "{root}/std/sort_parallel.yev";
fn main() -> Int {
    var xs: List<Int> = [5, 0 - 9223372036854775807 - 1,
        9223372036854775807, 5, 0 - 1];
    sort_ints_parallel_ex(&mut xs, 3, 0);
    println(to_string(xs[0]) + " " + to_string(xs[1])
        + " " + to_string(xs[4]));
    var ss: List<String> = ["مرحبا", "abc", "أهلا", "abc"];
    sort_strings_parallel_ex(&mut ss, 2, 0);
    println(ss[0] + " " + ss[1] + " " + ss[3]);
    let keys: List<Int> = [2, 1, 2, 1];
    let o = sort_argsort_ints_parallel_ex(&keys, 2, 0);
    println(to_string(o[0]) + to_string(o[1])
        + to_string(o[2]) + to_string(o[3]));
    let plan = sort_parallel_plan(10, 3, 0);
    println(to_string(plan.len()) + " "
        + to_string(plan[0]) + " " + to_string(plan[5]));
    return 0;
}
""",
    "tzdata": """import "{root}/std/tzdata.yev";
fn main() -> Int {
    let names = tzdata_zone_names();
    println(tzdata_version() + " "
        + to_string(tzdata_zone_count()) + " "
        + to_string(names.len()));
    println(names[0] + " " + names[names.len() - 1]);
    return 0;
}
""",
}

EXPECTED = {
    "geo": ["-611238702376 791446301852 779688006606",
            "9331468931 -999956460895 -9331468931",
            "4961954789 -999987689426 NaN",
            "-141120008059 1.745329e306 -0.009332"],
    "maps": ["-611238702376 -626168198133 -999956460895",
             "-141120008059 -210795799430 NaN",
             "1.745329e306 -0.009332"],
    "location": ["779688006606 -999956460895 -141120008059",
                 "16 -16 NaN -180",
                 "1.745329e306"],
    "random": ["-inf NaN inf inf",
               "true 9223372036854775807",
               "1 NaN 0 inf",
               "true true"],
    "proptest": ["7 true true",
                 "-1",
                 "true true true",
                 "true 1 مرحبا|x / \"a|b",
                 "c\"",
                 "-9223372036854775808 9223372036854775807",
                 "[] 0"],
    "sort_parallel": ["-9223372036854775808 -1 "
                      "9223372036854775807",
                      "abc abc مرحبا",
                      "1302",
                      "6 0 10"],
    "tzdata": ["2026e 498 498",
               "Africa/Abidjan localtime"],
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
                "probe67b_%s.yev" % unit)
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
