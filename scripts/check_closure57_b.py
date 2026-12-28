#!/usr/bin/env python3
"""Closure57-b: std libraries completeness/quality pass.

Audit areas deliberately different from batches 48-56
(gfx/mobile_ui text; glob/ini/validation/url/datetime/
markdown; observability/animation/resource/audio/vision/
ai; websocket/zip/http/smtp/json; server/random/testkit/
proptest/graphics3d/ml; geo/regex_bytes/bluetooth_nfc/
video; csv/toml/yaml/xml/encoding/decimal/diff/template/
time/sort/text/localization/mqtt/math; accessibility/
collections/compiler_runtime/concurrent/debugger/
generator/hot_reload/state/sort_parallel/backoff;
contacts_calendar/location/gpu/haptics/game/kv/core/io/
biometric/media_session/sensors/maps): net_idna,
maps_pluscode14, photo, log, test, data and cloud,
checked against Python oracles (the idna package's
UTS #46 verdicts, math.isclose for infinities, the
Open Location Code reference behaviour at the
antimeridian) and the units' own documented contracts.
Each candidate was verified in code and by running it
before any fix. Additions only, no new units:

1. net_idna: an original U+E000/U+E001 label collided
   with the ß/ς placeholders and validated as xn--zca;
   supplementary private use and U+FDD0..FDEF
   noncharacters were accepted; punycode encode
   accepted surrogates and codepoints past U+10FFFF;
   ni_to_unicode accepted "", a bare "xn--" and junk
   labels, and rejected the valid ß A-label under
   transitional options.
2. maps_pluscode14: shorten refused a reference just
   across the antimeridian (359.9999 degrees away on
   paper, 0.0001 in fact); recover_nearest returned
   "" when the prefix shift crossed +-180 instead of
   normalising longitude like the reference algorithm.
3. photo: total/selection bytes trapped on two
   INT_MAX records (average and evict plan with them),
   a forged duplicate selection id double-counted, a
   forged access level (999) read/wrote freely, DMS
   conversion folded 90 minutes into degrees and
   trapped on INT_MIN, microdeg->DMS trapped on
   INT_MIN, and GPS distance invented a value for a
   999-degree latitude.
4. log: a registered secret in the tag, a field name
   or a context key rode into stored lines/JSON
   unredacted (only messages and values were
   scrubbed), a secret registered after buffering
   still rode out through line()/dump(), and an
   unknown sink silently swallowed entries.
5. test: assertNear failed equal infinities,
   test_snapshot_path handed back a traversal path,
   assertSnapshotNear accepted any snapshot under a
   negative similarity threshold, percentile trapped
   on an INT_MAX percent, and bench stats let a
   negative sample drag min/mean below zero (and
   trapped summing huge samples).
6. data: NaN/infinite schema bounds passed
   data_schema_check and a NaN minimum let every
   value validate; range bounds on a bool schema,
   length bounds on an int schema and items on a
   string schema were silently ignored despite the
   documented "misplaced constraints are Err".
7. cloud: cloud_presign_valid and
   cloud_signature_fresh_valid trapped on clock
   extremes (INT_MAX expiry vs INT_MIN now).

Checks: fixes present in source, 118 std units with
example + doc page each, and a probe program exercising
each fix (plus Arabic IDNA and Cairo GPS behaviour
found correct) compiles and prints the exact expected
output (yevc in target/, ../yev/target/, or PATH;
static checks still run without it).
"""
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


def has(path, *needles):
    text = (ROOT / path).read_text()
    return all(n in text for n in needles)


for unit in ("net_idna", "maps_pluscode14", "photo",
             "log", "test", "data", "cloud"):
    check("closure57-b fix in " + unit,
          has("std/%s.yev" % unit, "closure57-b"))

std = sorted((ROOT / "std").glob("*.yev"))
check("118 std units", len(std) == 118)
check("every unit has example + doc page",
      all((ROOT / "examples/std" / (p.stem + ".yev")).exists()
          and (ROOT / "docs/std" / (p.stem + ".md")).exists()
          for p in std))

PROBE = """
import "{root}/std/net_idna.yev";
import "{root}/std/maps_pluscode14.yev";
import "{root}/std/photo.yev";
import "{root}/std/log.yev";
import "{root}/std/test.yev";
import "{root}/std/data.yev";
fn has_sub(hay: &String, needle: &String) -> Bool {{
    var i = 0;
    while i + needle.len() <= hay.len() {{
        if hay.slice(i, i + needle.len()) == needle {{
            return true;
        }}
        i = i + 1;
    }}
    return false;
}}
fn main() -> Int {{
    let minv = 0 - 9223372036854775807 - 1;
    let maxv = 9223372036854775807;
    let opts = ni_options_default();
    var topts = ni_options_default();
    topts.transitional = true;
    let ar = ni_to_ascii(&"مثال.com", &opts);
    println("idna_pu=" + to_string(
        ni_to_ascii(&"\\u{{e000}}.com", &opts).ok)
        + "/" + to_string(
            ni_to_ascii(&"\\u{{e001}}.com", &opts).ok)
        + " spu=" + to_string(
            ni_to_ascii(&"\\u{{f0000}}.com", &opts).ok)
        + " nc=" + to_string(
            ni_to_ascii(&"\\u{{fdd0}}.com", &opts).ok)
        + " ar=" + ar.value
        + " back=" + ni_to_unicode(&ar.value, &opts).value);
    println("idna_unicode_bad=" + to_string(
        ni_to_unicode(&"", &opts).ok)
        + "/" + to_string(ni_to_unicode(&"xn--.com", &opts).ok)
        + "/" + to_string(ni_to_unicode(&"a b.._x", &opts).ok)
        + " trans_sz=" + ni_to_unicode(&"xn--zca.com", &topts).value
        + " puny_bad=[" + ni_punycode_encode(&[1114112])
        + "][" + ni_punycode_encode(&[55296]) + "]");
    let pt = MapsPoint {{ lat: 0.0, lon: 179.99995 }};
    let refw = MapsPoint {{ lat: 0.0, lon: 0.0 - 179.99995 }};
    let code = maps_plus_code_encode(&pt, 10);
    let short = maps14_plus_code_shorten(&code, &refw);
    println("olc=" + code + " short_wrap=" + short
        + " recover_wrap="
        + maps14_plus_code_recover_nearest(&short, &refw)
        + " contains_self=" + to_string(
            maps14_plus_code_contains(&code, &pt)));
    var lib = photo_library_new(PHOTO_ACCESS_FULL);
    photo_add(&mut lib, photo_meta_new(
        &"a", 10, 10, 1, 1, maxv, 0, &"", []));
    photo_add(&mut lib, photo_meta_new(
        &"b", 10, 10, 1, 1, maxv, 1, &"", []));
    var sel = photo_selection_new(0);
    sel.ids.push("a");
    sel.ids.push("a");
    var forged = photo_library_new(PHOTO_ACCESS_FULL);
    forged.access = 999;
    println("photo_total=" + to_string(photo_total_bytes(&lib))
        + " avg=" + to_string(photo_average_bytes(&lib))
        + " sel_bytes=" + to_string(
            photo_selection_bytes(&sel, &lib))
        + " evict=" + to_string(
            photo_evict_plan(&lib, maxv).len())
        + " forged_add=" + to_string(photo_add(
            &mut forged, photo_meta_new(
                &"x", 10, 10, 1, 1, 100, 0, &"", []))));
    println("photo_gps dms_bad=" + to_string(
        photo_dms_to_microdeg(30, 90000, 0))
        + " dms_min=" + to_string(
            photo_dms_to_microdeg(minv, 0, 0))
        + " dms_ok=" + to_string(
            photo_dms_to_microdeg(30, 30000, 0))
        + " micro_big_len=" + to_string(
            photo_microdeg_to_dms(200000000).len())
        + " micro_min_len=" + to_string(
            photo_microdeg_to_dms(minv).len())
        + " dist_bad=" + to_string(
            photo_gps_distance_m(999000000, 0, 0, 0))
        + " dist_cairo=" + to_string(photo_gps_distance_m(
            30044420, 31235710, 30050000, 31240000)));
    var lg = Logger::buffered(&"svc-hunter2secret", LOG_INFO, 16);
    lg.info(&"before registration");
    lg.redact_value(&"hunter2secret");
    lg.add_context(&"hunter2secret", &"v");
    lg.info_fields(&"hello hunter2secret",
                   &["hunter2secret"], &["x"]);
    println("log_secret_leak=" + to_string(
        has_sub(&lg.dump(), &"hunter2secret")
        || has_sub(&lg.dump_json(), &"hunter2secret")
        || has_sub(&lg.line(1), &"hunter2secret")));
    var lg2 = Logger::buffered(&"svc", LOG_INFO, 16);
    lg2.set_sink(999);
    lg2.info(&"hello");
    var lg3 = Logger::buffered(&"svc", LOG_INFO, 16);
    lg3.sink = 999;
    lg3.info(&"hello");
    println("log_sink kept=" + to_string(lg2.sink)
        + " errors=" + to_string(lg2.sink_errors())
        + " forged_errors=" + to_string(lg3.sink_errors()));
    var ctx = test_context_new(&"t", 1);
    make_dir(&"snapshots");
    write_file(&"snapshots/demo.snap", &"expected\\n");
    let bench = test_bench_stats(
        &"b", &[100, 0 - 50, 200], 1, 0, 0, 0);
    let bench_huge = test_bench_stats(
        &"b", &[maxv, maxv], 1, 0, 0, 0);
    println("test_near_inf=" + to_string(assertNear(
        &mut ctx, 1.0 / 0.0, 1.0 / 0.0, 0.0))
        + " near_nan=" + to_string(assertNear(
            &mut ctx, 0.0 / 0.0, 0.0 / 0.0, 1.0))
        + " snap_path=[" + test_snapshot_path(
            &ctx, &"../../etc/passwd") + "]"
        + " snap_neg=" + to_string(assertSnapshotNear(
            &mut ctx, &"demo", &"different\\n", 0 - 500))
        + " pct_max=" + to_string(
            test_percentile_sorted(&[1, 2, 3], maxv))
        + " bench=" + to_string(bench.min_ns_per_op)
        + "/" + to_string(bench.mean_ns_per_op)
        + " bench_huge_mean="
        + to_string(bench_huge.mean_ns_per_op));
    var sch_nan = data_schema_range(
        &data_schema_float(), 0.0 / 0.0, 10.0);
    var sch_inf = data_schema_range(
        &data_schema_float(), 0.0, 1.0 / 0.0);
    var sch_bool = data_schema_range(
        &data_schema_bool(), 0.0, 1.0);
    var sch_len = data_schema_length(
        &data_schema_int(), 5, 9);
    var sch_items = data_schema_string();
    sch_items.items.push(data_schema_int());
    var sch_ok = data_schema_range(
        &data_schema_float(), 0.0, 10.0);
    println("data_schema nan_errs=" + to_string(
        data_validate_all(
            &json_number(0.0 - 99999.0), &sch_nan).len())
        + " inf_errs=" + to_string(data_validate_all(
            &json_number(5.0), &sch_inf).len())
        + " bool_range_errs=" + to_string(
            data_validate_all(
                &json_bool(true), &sch_bool).len())
        + " int_len_errs=" + to_string(data_validate_all(
            &json_int(3), &sch_len).len())
        + " items_errs=" + to_string(data_validate_all(
            &json_string(&"x"), &sch_items).len())
        + " ok_errs=" + to_string(data_validate_all(
            &json_number(5.0), &sch_ok).len())
        + " ok_range_errs=" + to_string(
            data_validate_all(
                &json_number(50.0), &sch_ok).len()));
    return 0;
}}
"""

PROBE_CLOUD = """
import "{root}/std/cloud.yev";
fn main() -> Int {{
    let minv = 0 - 9223372036854775807 - 1;
    let maxv = 9223372036854775807;
    let sig = cloud_sign(
        &"secret", &"GET", &"/x", 1000, &"");
    println("cloud_presign_extreme=" + to_string(
        cloud_presign_valid(maxv, minv, 0))
        + " presign_plain=" + to_string(
            cloud_presign_valid(2000, 1000, 60))
        + "/" + to_string(cloud_presign_valid(1030, 1000, 60))
        + " fresh_extreme=" + to_string(
            cloud_signature_fresh_valid(
                &"secret", &"GET", &"/x", minv, &"",
                &sig, maxv, maxv))
        + " fresh_plain=" + to_string(
            cloud_signature_fresh_valid(
                &"secret", &"GET", &"/x", 1000, &"",
                &sig, 1500, 1000)));
    return 0;
}}
"""

EXPECTED = [
    "idna_pu=false/false spu=false nc=false "
    "ar=xn--mgbh0fb.com back=مثال.com",
    "idna_unicode_bad=false/false/false trans_sz=ß.com "
    "puny_bad=[][]",
    "olc=6VGX2X2X+2X short_wrap=+2X "
    "recover_wrap=6VGX2X2X+2X contains_self=true",
    "photo_total=9223372036854775807 "
    "avg=9223372036854775807 "
    "sel_bytes=9223372036854775807 evict=1 forged_add=2",
    "photo_gps dms_bad=999999999 dms_min=999999999 "
    "dms_ok=30500000 micro_big_len=0 micro_min_len=0 "
    "dist_bad=-1 dist_cairo=745",
    "log_secret_leak=false",
    "log_sink kept=0 errors=0 forged_errors=1",
    "test_near_inf=true near_nan=false snap_path=[] "
    "snap_neg=false pct_max=3 bench=0/100 "
    "bench_huge_mean=9223372036854775807",
    "data_schema nan_errs=1 inf_errs=1 bool_range_errs=1 "
    "int_len_errs=1 items_errs=1 ok_errs=0 ok_range_errs=1",
    "cloud_presign_extreme=true presign_plain=true/false "
    "fresh_extreme=false fresh_plain=true",
]

yevc = None
for cand in (ROOT / "target/release/yevc",
             ROOT / "target/debug/yevc",
             ROOT.parent / "yev/target/release/yevc",
             ROOT.parent / "yev/target/debug/yevc"):
    if cand.exists() and os.access(cand, os.X_OK):
        yevc = str(cand)
        break
if yevc is None:
    yevc = shutil.which("yevc")

if yevc is None:
    print("skip - no yevc binary found for probe run")
else:
    with tempfile.TemporaryDirectory() as td:
        probe = pathlib.Path(td) / "probe57b.yev"
        probe.write_text(PROBE.format(root=ROOT))
        r = subprocess.run([yevc, "run", str(probe)],
                           capture_output=True, text=True,
                           timeout=300, cwd=td)
        got = r.stdout.rstrip("\n").splitlines()
        # cloud imports core transitively a second way,
        # so it gets its own probe program.
        probe2 = pathlib.Path(td) / "probe57b_cloud.yev"
        probe2.write_text(PROBE_CLOUD.format(root=ROOT))
        r2 = subprocess.run([yevc, "run", str(probe2)],
                            capture_output=True, text=True,
                            timeout=300, cwd=td)
        got = got + r2.stdout.rstrip("\n").splitlines()
        check("probe compiles and runs",
              r.returncode == 0 and r2.returncode == 0)
        if r2.returncode != 0:
            print("cloud probe stderr:", r2.stderr[:500])
        if got != EXPECTED:
            print("expected:", EXPECTED)
            print("got:     ", got)
            print("stderr:  ", r.stderr[:500])
        check("probe output exact (%d lines)" % len(EXPECTED),
              got == EXPECTED)

print("failures:", len(fails))
sys.exit(1 if fails else 0)
