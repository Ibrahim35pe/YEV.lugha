#!/usr/bin/env python3
"""Closure65-b: std/math, ini, csv, time, datetime
(+ sort, diff audited, no defect found).

Differential oracles: Python math / configparser / csv /
float() / difflib. Every defect was reproduced (trap or
wrong value) before fixing. Additions only, no new units
(118 then; 162 after later units):

1. math: radians(1e308) overflowed to inf (x * pi before
   dividing; true 1.745e306); erf(1e-200) was exactly 0
   (x*x underflow in the incomplete-gamma form);
   sin/cos(1e30) returned ~1e212, outside [-1, 1], once the
   Cody-Waite residue stops being pinned past 1e17 -- now
   NaN there, like geo_sin past its pinned range.
2. ini: ini_get_int/get_float of Arabic text trapped in
   ini_strip_underscores (slice(i, i + 1)) instead of
   returning None; Arabic-Indic digits, underscores
   between them and NBSP padding now parse like
   configparser's getint/getfloat (Python int()/float()
   accept every Unicode Nd digit and strip Unicode
   whitespace). Interpolation with a negative starting
   depth never hit the cap; it returns None now.
3. csv: csv_field_is_number (QUOTE_NONNUMERIC) knew only
   ASCII/Arabic-Indic digits and ASCII whitespace, so
   fields Python float() parses ("१२३", "１２３", NBSP-
   padded) were quoted as non-numeric. All Nd blocks and
   Unicode whitespace now count.
4. time/datetime: Arabic MMM/EEE abbreviations trapped
   (slice(0, 3) bytes cuts the second Arabic letter), as
   did Arabic pattern literals, an Arabic locale string,
   time_arabic_digits over Arabic text, parsing an Arabic
   month/weekday name, an AM/PM field starting with a
   multi-byte character, dt_strftime with an Arabic
   literal and dt_parse_rfc2822 of Arabic text. Byte
   copies are byte_string, abbreviations are the first
   three codepoints, prefix tests are byte-wise.

yevc from YEV_YEVC, target/, ../yev/target/ or PATH;
static checks still run without it.
"""
import configparser
import difflib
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


for unit in ("math", "ini", "csv", "time", "datetime"):
    check("closure65-b fix in " + unit,
          "closure65-b" in (ROOT / "std" / (unit + ".yev"))
          .read_text())
check("162 std units",
      len(list((ROOT / "std").glob("*.yev"))) == 162)

# Oracles.
check("oracle radians/erf/sin",
      math.radians(1e308) == 1.7453292519943295e306
      and math.erf(1e-200) == 1.1283791670955125e-200
      and abs(math.sin(1e30)) <= 1.0)
cfg = configparser.ConfigParser(interpolation=None)
cfg.read_string("[s]\nn = ١_٢٣\nf = ١.٥\n")
check("oracle configparser arabic digits",
      cfg.getint("s", "n") == 123
      and cfg.getfloat("s", "f") == 1.5
      and float("\u00a01\u00a0") == 1.0)
check("oracle float nd digits",
      float("१२३") == 123.0 and float("１２３") == 123.0
      and float("١_٢") == 12.0)
check("oracle difflib arabic",
      "".join(difflib.unified_diff(
          ["مرحبا\n", "عالم\n"], ["مرحبا\n", "نور\n"],
          "a", "b")) == "--- a\n+++ b\n@@ -1,2 +1,2 @@\n"
          " مرحبا\n-عالم\n+نور\n")

PROBES = {
    "math": """import "{root}/std/math.yev";
fn main() -> Int {
    println(to_string(radians_float(1e308)));
    println(to_string(erf_float(1e-200)) + " "
        + to_string(erf_float(0.5)) + " "
        + to_string(erf_float(1.0)));
    println(to_string(sin_float(1e30)) + " "
        + to_string(cos_float(1e30)) + " "
        + to_string(tan_float(1e30)) + " "
        + to_string(sin_float(1e16)));
    println(to_string(degrees_float(3.141592653589793))
        + " " + to_string(radians_float(180.0)));
    return 0;
}
""",
    "ini": """import "{root}/std/ini.yev";
fn showi(x: Option<Int>) -> Unit {
    match x { Some(v) => println(to_string(v)),
              None => println("none"), };
}
fn showf(x: Option<Float>) -> Unit {
    match x { Some(v) => println(to_string(v)),
              None => println("none"), };
}
fn main() -> Int {
    showi(ini_parse_int_text(&"مرحبا"));
    showi(ini_parse_int_text(&"١_٢٣"));
    showi(ini_parse_int_text(&"१२३"));
    let nbsp = byte_string(194) + byte_string(160);
    showi(ini_parse_int_text(&(nbsp + "42" + nbsp)));
    showf(ini_parse_float_text(&"١.٥"));
    showf(ini_parse_float_text(&"مرحبا"));
    showi(ini_parse_int_text(&"1__2"));
    showi(ini_parse_int_text(&"-9223372036854775808"));
    match ini_parse(&"[s]\\nn = ١٢٣\\n") {
        Ok(doc) => showi(ini_get_int(&doc, &"s", &"n")),
        Err(e) => println("err"),
    };
    match ini_parse(&"[s]\\na = %(b)s\\nb = x\\n") {
        Ok(doc) => {
            match ini_interpolate(&doc, &"s", &"%(b)s",
                                  0 - 9223372036854775807 - 1) {
                Some(v) => println(v),
                None => println("none"),
            };
            match ini_get_interpolated(&doc, &"s", &"a") {
                Some(v) => println(v),
                None => println("none"),
            };
        },
        Err(e) => println("err"),
    };
    return 0;
}
""",
    "csv": """import "{root}/std/csv.yev";
fn main() -> Int {
    let nbsp = byte_string(194) + byte_string(160);
    println(to_string(csv_field_is_number(&"١٢٣")) + " "
        + to_string(csv_field_is_number(&"१२३")) + " "
        + to_string(csv_field_is_number(&"１２３")) + " "
        + to_string(csv_field_is_number(&(nbsp + "1" + nbsp)))
        + " " + to_string(csv_field_is_number(&"مرحبا"))
        + " " + to_string(csv_field_is_number(&"1__2")));
    match csv_parse(&"مرحبا,عالم\\n\\"a\\"\\"b\\",c") {
        Ok(rows) => println(rows[0][0] + " " + rows[1][0]),
        Err(e) => println("err " + e),
    };
    return 0;
}
""",
    "time": """import "{root}/std/time.yev";
fn main() -> Int {
    let dt = DateTime { year: 2026, month: 1, day: 5,
        hour: 13, minute: 7, second: 9, millisecond: 0 };
    println(time_format_pattern(&dt, &"MMM yyyy", &"ar"));
    println(time_format_pattern(&dt, &"EEE dd MMM yyyy a",
                                &"ar"));
    println(time_format_pattern(&dt, &"yyyy مرحبا 'نور' MM",
                                &"en"));
    println(time_format_date(
        &LocalDate { year: 2026, month: 1, day: 5 }, &"مرحبا"));
    println(time_arabic_digits(&"2026 مرحبا"));
    match time_parse_datetime_pattern(&"يناير 2026",
                                      &"MMMM yyyy") {
        Some(v) => println(to_string(v.month) + " "
                           + to_string(v.year)),
        None => println("none"),
    };
    match time_parse_datetime_pattern(&"ينا 2026",
                                      &"MMM yyyy") {
        Some(v) => println(to_string(v.month)),
        None => println("none"),
    };
    match time_parse_datetime_pattern(&"aمرحبا", &"a") {
        Some(v) => println("some"),
        None => println("none"),
    };
    match time_parse_datetime_pattern(&"الاثنين 05",
                                      &"EEEE dd") {
        Some(v) => println(to_string(v.day)),
        None => println("none"),
    };
    println(dt_strftime(&dt, &"%Y مرحبا %b"));
    match dt_parse_rfc2822(&"مرحبا") {
        Some(v) => println("some"),
        None => println("none"),
    };
    return 0;
}
""",
    "sort": """import "{root}/std/sort.yev";
fn main() -> Int {
    var xs: List<Float> = [3.0, 0.0 / 0.0, 1.0, 0.0 - 2.0];
    sort_floats(&mut xs);
    println(to_string(xs[0]) + " " + to_string(xs[1]) + " "
        + to_string(xs[2]) + " " + to_string(xs[3]));
    var zs: List<Int> = [1, 2, 3];
    sort_rotate_ints(&mut zs, 0 - 9223372036854775807 - 1);
    println(to_string(zs[0]) + to_string(zs[1])
        + to_string(zs[2]));
    var ws: List<String> = ["مرحبا", "a", "عالم"];
    sort_strings(&mut ws);
    println(ws[0] + " " + ws[1] + " " + ws[2]);
    return 0;
}
""",
    "diff": """import "{root}/std/diff.yev";
fn main() -> Int {
    print(diff_unified_texts(&"مرحبا\\nعالم\\n",
        &"مرحبا\\nنور\\n", 9223372036854775807, &"a", &"b"));
    println(to_string(diff_levenshtein(&"مرحبا", &"مرحباا"))
        + " " + to_string(diff_levenshtein(&"kitten",
                                           &"sitting")));
    return 0;
}
""",
}

EXPECTED = {
    "math": ["1.745329e306",
             "1.128379e-200 0.5205 0.842701",
             "0.009331 -0.999956 -0.009332 0.779688",
             "180 3.141593"],
    "ini": ["none", "123", "123", "42", "1.5", "none",
            "none", "-9223372036854775808", "123",
            "none", "x"],
    "csv": ["true true true true false false",
            "مرحبا a\"b"],
    "time": ["ينا 2026", "الا 05 ينا 2026 م",
             "2026 مرحبا نور 01", "2026-01-05",
             "٢٠٢٦ مرحبا", "1 2026", "1", "none", "5",
             "2026 مرحبا Jan", "none"],
    "sort": ["-2 1 3 NaN", "231", "a عالم مرحبا"],
    "diff": ["--- a", "+++ b", "@@ -1,2 +1,2 @@",
             " مرحبا", "-عالم", "+نور", "1 3"],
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
            probe = pathlib.Path(td) / ("probe65b_%s.yev" % unit)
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
