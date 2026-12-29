#!/usr/bin/env python3
"""Closure66-b: std/math, ini, zip, maps,
maps_pluscode14, location.

Differential oracles: Python math / configparser /
zipfile naming rules. Every defect was reproduced (trap,
hang or wrong value) before fixing. Additions only, no
new units (118 then; 162 after later units):

1. math: sin/cos/tan past 1e17 returned NaN (closure65-b
   remainder) and were wrong in the second decimal at
   1.4e17. A Payne-Hanek reduction now pins the residue
   for every finite Float, max included.
2. ini: the parser trimmed and indented by ASCII only,
   so NBSP/em-space/formfeed padding differed from
   configparser (value kept its NBSPs, a NBSP-indented
   line was a new option instead of a continuation, a
   NBSP-indented "[s]" errored). Trim and indent are
   Unicode-whitespace based; \\x1c-\\x1f count too.
3. zip: zip_validate_entry_name trapped on a two-letter
   Arabic stem ("مر.txt", slice(0, 3) cut the second
   letter), so building/reading such an archive crashed.
   COM0/LPT0 and CONIN$/CONOUT$ were accepted although
   std/files_share records them reserved.
4. maps: maps_normalize_lon / maps_normalize_bearing /
   camera-clamp bearing trapped in toInt for huge finite
   values (1e30); exact fmod now. maps_atan2(inf, inf)
   was NaN, not pi/4. Arabic tile templates, subdomains
   and GeoJSON properties trapped byte-slice scans.
5. maps_pluscode14: maps14_normalize_lon(inf) looped
   forever (and huge finite values effectively hung).
6. location: loc_atan2(inf, inf) was NaN; GPX elevation
   junk in multi-byte text trapped instead of returning
   bad-elevation.

yevc from YEV_YEVC, target/, ../yev/target/ or PATH;
static checks still run without it.
"""
import configparser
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


for unit in ("math", "ini", "zip", "maps",
             "maps_pluscode14", "location"):
    check("closure66-b fix in " + unit,
          "closure66-b" in (ROOT / "std" / (unit + ".yev"))
          .read_text())
check("162 std units",
      len(list((ROOT / "std").glob("*.yev"))) == 162)

# Oracles.
check("oracle sin/cos huge",
      int(math.sin(1.4e17) * 1e15) == 48008491437843
      and int(math.cos(1e30) * 1e15) == -999956460895966
      and abs(math.sin(1.7976931348623157e308)) <= 1.0
      and math.atan2(math.inf, math.inf) == math.pi / 4
      and math.fmod(1e30, 360.0) == 16.0)
cfg = configparser.ConfigParser(interpolation=None)
cfg.read_string("[s]\na = 1\n\u00a0b = 2\n")
cfg2 = configparser.ConfigParser(interpolation=None)
cfg2.read_string("\u00a0[s]\na =\u00a0x\u00a0\n")
check("oracle configparser unicode whitespace",
      cfg.get("s", "a") == "1\nb = 2"
      and cfg2.get("s", "a") == "x"
      and "\x1c42\x1c".strip() == "42")

PROBES = {
    "math": """import "{root}/std/math.yev";
fn scaled(x: Float) -> Int {
    return toInt(x * 1000000000000000.0);
}
fn main() -> Int {
    println(to_string(scaled(sin_float(1.4e17))) + " "
        + to_string(scaled(cos_float(1.4e17))));
    println(to_string(scaled(sin_float(1e30))) + " "
        + to_string(scaled(cos_float(1e30))) + " "
        + to_string(scaled(sin_float(0.0 - 1e30))));
    println(to_string(scaled(sin_float(
        1.7976931348623157e308))) + " "
        + to_string(scaled(cos_float(
            1.7976931348623157e308))));
    println(to_string(tan_float(1e30)) + " "
        + to_string(sin_float(1.0 / 0.0)) + " "
        + to_string(scaled(sin_float(1e15))));
    return 0;
}
""",
    "ini": """import "{root}/std/ini.yev";
fn show(doc: &Ini, sec: &String, key: &String) -> Unit {
    match ini_get(doc, sec, key) {
        Some(v) => println("[" + v + "]"),
        None => println("none"),
    };
}
fn main() -> Int {
    let nbsp = byte_string(194) + byte_string(160);
    match ini_parse(&("[s]\\na = 1\\n" + nbsp + "b = 2\\n")) {
        Ok(doc) => { show(&doc, &"s", &"a");
                     show(&doc, &"s", &"b"); },
        Err(e) => println("err " + e),
    };
    match ini_parse(&(nbsp + "[s]\\na =" + nbsp + "x"
                      + nbsp + "\\n")) {
        Ok(doc) => show(&doc, &"s", &"a"),
        Err(e) => println("err " + e),
    };
    match ini_parse(&("[s]\\na=1\\n" + byte_string(12)
                      + "b=2\\n")) {
        Ok(doc) => show(&doc, &"s", &"a"),
        Err(e) => println("err " + e),
    };
    match ini_parse_int_text(
            &(byte_string(28) + "42" + byte_string(31))) {
        Some(v) => println(to_string(v)),
        None => println("none"),
    };
    return 0;
}
""",
    "zip": """import "{root}/std/zip.yev";
fn main() -> Int {
    println(to_string(zip_validate_entry_name(&"مر.txt"))
        + " " + to_string(zip_validate_entry_name(
            &"a/مر.txt"))
        + " " + to_string(zip_validate_entry_name(
            &"COM0.txt"))
        + " " + to_string(zip_validate_entry_name(
            &"CONIN$.txt"))
        + " " + to_string(zip_validate_entry_name(
            &"conout$"))
        + " " + to_string(zip_validate_entry_name(
            &"مرحبا.txt")));
    var e: List<ZipEntry> = [ZipEntry {
        name: "مر.txt", data: "مرحبا" }];
    let z = zip_build_epoch(&e);
    let a = zip_parse(&z);
    println(to_string(a.ok) + " " + a.entries[0].name
        + " " + a.entries[0].data);
    return 0;
}
""",
    "maps": """import "{root}/std/maps.yev";
fn main() -> Int {
    let inf = 1.0 / 0.0;
    println(to_string(maps_normalize_lon(1e30)) + " "
        + to_string(maps_normalize_lon(0.0 - 1e30)) + " "
        + to_string(maps_normalize_bearing(1e30)) + " "
        + to_string(maps_normalize_lon(inf)));
    println(to_string(maps_atan2(inf, inf)) + " "
        + to_string(maps_atan2(0.0 - inf, 0.0 - inf))
        + " " + to_string(maps_atan2(1.0, 0.0 - inf)));
    println(to_string(maps_count_occurrences(
        &"مرحبا {z} {z}", &"{z}")));
    let p = MapsTileProvider {
        url_template: "https://{s}.example/مرحبا/{z}/{x}/{y}.png",
        attribution: "x", subdomains: "أب",
        min_zoom: 0, max_zoom: 22, tms: false,
        requires_key: false };
    println(maps_tile_url(&p, 1, 2, 3));
    let g = maps_geojson_parse_points(
        &"{\\"name\\":\\"مرحبا\\",\\"coordinates\\":[31.0,30.0]}");
    println(to_string(g.ok) + " "
        + to_string(g.points.len()) + " "
        + to_string(g.points[0].lat) + " "
        + to_string(g.points[0].lon));
    let cam = maps_camera_clamp(&MapsCamera {
        lat: 0.0, lon: 1e30, zoom: 3.0,
        bearing_deg: 1e30, tilt_deg: 0.0 });
    println(to_string(cam.lon) + " "
        + to_string(cam.bearing_deg));
    return 0;
}
""",
    "maps_pluscode14": """import "{root}/std/maps_pluscode14.yev";
fn main() -> Int {
    println(to_string(maps14_normalize_lon(540.0)) + " "
        + to_string(maps14_normalize_lon(1e30)) + " "
        + to_string(maps14_normalize_lon(1.0 / 0.0)));
    println(to_string(maps14_plus_code_is_valid(
        &"8FW4V75V+8F6")) + " "
        + to_string(maps14_plus_code_is_valid(&"مرحبا")));
    return 0;
}
""",
    "location": """import "{root}/std/location.yev";
fn main() -> Int {
    let inf = 1.0 / 0.0;
    println(to_string(loc_atan2(inf, inf)) + " "
        + to_string(loc_atan2(0.0 - inf, 0.0 - inf))
        + " " + to_string(loc_atan2(1.0, 0.0 - inf)));
    let r = loc_track_from_gpx(
        &"<gpx><trk><trkseg><trkpt lat=\\"1\\" lon=\\"2\\"><ele>3😀😀</ele></trkpt></trkseg></trk></gpx>");
    println(to_string(r.ok) + " " + r.error);
    let good = loc_track_from_gpx(
        &"<gpx><trk><trkseg><trkpt lat=\\"30\\" lon=\\"31\\"><ele>25</ele></trkpt></trkseg></trk></gpx>");
    println(to_string(good.ok) + " "
        + to_string(good.fixes.len()) + " "
        + to_string(good.fixes[0].altitude_m));
    return 0;
}
""",
}

EXPECTED = {
    "math": ["48008491437843 998846927586936",
             "9331468931175 -999956460895966 -9331468931175",
             "4961954789184 -999987689426559",
             "-0.009332 NaN 858272793170236"],
    "ini": ["[1", "b = 2]", "none", "[x]", "[1", "b=2]",
            "42"],
    "zip": ["true true false false false true",
            "true مر.txt مرحبا"],
    "maps": ["16 -16 16 NaN",
             "0.785398 -2.356194 3.141593",
             "2",
             "https://ب.example/مرحبا/3/1/2.png",
             "true 1 30 31",
             "16 16"],
    "maps_pluscode14": ["-180 16 NaN", "true false"],
    "location": ["0.785398 -2.356194 3.141593",
                 "false bad-elevation",
                 "true 1 25"],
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
                "probe66b_%s.yev" % unit)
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
