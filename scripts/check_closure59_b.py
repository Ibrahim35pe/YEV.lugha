#!/usr/bin/env python3
"""Closure59-b: std libraries completeness/quality pass.

Audit areas deliberately different from batches 57-58
(crypto, db, secure_storage, security, storage, ui, device
and the 57 tracks): csv, datetime, diff, ini, math, sort
and zip, checked against Python oracles (float(),
datetime.fromisoformat, configparser, difflib/GNU diff
no-newline markers, math.cosh/sinh/erf/remainder, zipfile)
and the units' own documented contracts. glob was also
audited (differential fuzz vs fnmatch over 4681 patterns,
no divergence) and needed no change. Each candidate was
verified by running it before any fix. Additions only, no
new units (still 118):

1. csv: delimiter bytes 0 and >=128 were accepted, so
   formatting emitted NUL / lone invalid UTF-8 bytes (or
   split Arabic UTF-8) that its own parser rejects;
   csv_field_is_number missed Python float() shapes
   (underscores between digits, surrounding whitespace,
   Arabic-Indic digits, mixed-case inf/nan), so
   QUOTE_NONNUMERIC quoted numeric fields.
2. datetime: dt_from_unix_ms/dt_to_unix_ms trapped at
   INT_MIN ms, dt_pad and dt_format_duration_ms trapped
   on INT_MIN, dt_compare trapped for far-apart valid
   years, dt_add_months/dt_add_years trapped for huge
   deltas whose result fits, dt_parse_iso rejected the
   minute-fraction and comma-fraction forms Python
   fromisoformat accepts, dt_parse_duration_ms rejected
   durations far below the Int range, and dt_age_years
   ignored the time of day of the anniversary.
3. diff: diff_unified trapped on context = INT_MAX
   (2*ctx); an equal line that ends one side without a
   newline but is terminated on the other printed the
   "\\ No newline" marker after a context line instead
   of splitting into delete/insert like GNU diff.
4. ini: ini_parse used the first ']' as the header close
   where configparser (greedy) and the options parser use
   the last, so "[s]extra]" named different sections;
   ini_set/ini_add_section refused bracketed section
   names the parser accepts, dropping them in merge and
   the options parser; ini_set accepted a value ending
   in a newline, which silently round-tripped without it.
5. math: cosh/sinh returned Infinity for x in
   (709.78, 710.48) where the true value is finite,
   remainder(-4, 2) lost its negative zero, and erf
   cancelled catastrophically for small x (erf(1e-12)
   off by 5e-5 relative).
6. sort: sort_codepoint_len counted overlong/surrogate
   UTF-8 sequences as one codepoint instead of one per
   invalid byte as documented; sort_argsort_floats_fast
   used NaN-last order while sort_argsort_floats uses
   total order, so the fast form was a different argsort
   for -NaN (what 0.0/0.0 produces).
7. zip: zip_dos_date accepted Feb 31 / Apr 31 / Feb 29
   in common years; duplicate entry names and directory
   entries carrying data were accepted on read (build
   refuses both; zip_extract returned the first duplicate
   where zipfile returns the last); zip_parse did not
   cross-check local method/flags against the central
   directory; a 65535-entry archive (what zip_build and
   Python zipfile emit) was rejected as ZIP64 on read;
   zip_total_size trapped on a forged archive.

Checks: fixes present in source, 118 std units with
example + doc page each, Python-oracle values, and one
probe program per unit asserting each fix plus Arabic
behaviour found correct. yevc from YEV_YEVC, target/,
../yev/target/, or PATH; static checks still run without
it. Probes run sequentially.
"""
import configparser
import csv
import datetime
import io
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


def has(path, *needles):
    text = (ROOT / path).read_text()
    return all(n in text for n in needles)


UNITS = ("csv", "datetime", "diff", "ini", "math", "sort", "zip")
for unit in UNITS:
    check("closure59-b fix in " + unit,
          has("std/%s.yev" % unit, "closure59-b"))

std = sorted((ROOT / "std").glob("*.yev"))
check("118 std units", len(std) == 118)
check("every unit has example + doc page",
      all((ROOT / "examples/std" / (p.stem + ".yev")).exists()
          and (ROOT / "docs/std" / (p.stem + ".md")).exists()
          for p in std))

# Differential oracles (values the probes must match).
check("oracle float shapes",
      float("1_000") == 1000.0 and float(" 1 ") == 1.0
      and float("١٢٣") == 123.0
      and math.isinf(float("InFiNiTy"))
      and math.isnan(float("+NaN")))
out = io.StringIO()
csv.writer(out, quoting=csv.QUOTE_NONNUMERIC).writerow(
    ["x", "y"])
check("oracle csv quote_nonnumeric strings",
      out.getvalue() == '"x","y"\r\n')
check("oracle fromisoformat fractions",
      datetime.datetime.fromisoformat("2026-12-25T12:00.5")
      == datetime.datetime(2026, 12, 25, 12, 0, 0, 500000)
      and datetime.datetime.fromisoformat(
          "2026-12-25T12:00:00,5")
      == datetime.datetime(2026, 12, 25, 12, 0, 0, 500000))
cp = configparser.ConfigParser(interpolation=None)
cp.read_string("[s]extra]\nk=v\n")
check("oracle configparser greedy header",
      cp.sections() == ["s]extra"] and cp["s]extra"]["k"] == "v")
check("oracle cosh/sinh 710 finite",
      math.cosh(710.0) == 1.1169973830808557e308
      and math.sinh(710.0) == 1.1169973830808557e308)
check("oracle remainder negative zero",
      math.copysign(1.0, math.remainder(-4.0, 2.0)) == -1.0)
check("oracle erf small",
      abs(math.erf(1e-12) - 1.1283791670955126e-12) < 1e-27)
check("oracle duration arithmetic",
      divmod(9223372036854775808, 86400000)
      == (106751991167, 25975808))

PROBES = {}

PROBES["csv"] = """
import "{root}/std/csv.yev";
fn main() -> Int {{
    let rows: List<List<String>> = [["a", "b"]];
    var fmt0 = "ok";
    match csv_format_delimited(&rows, 0) {{
        Ok(s) => {{ fmt0 = "ok"; }},
        Err(e) => {{ fmt0 = "err"; }}
    }};
    var fmt217 = "ok";
    match csv_format_delimited(&rows, 217) {{
        Ok(s) => {{ fmt217 = "ok"; }},
        Err(e) => {{ fmt217 = "err"; }}
    }};
    println("csv delim0=" + to_string(csv_delimiter_ok(0))
        + " delim217=" + to_string(csv_delimiter_ok(217))
        + " delim9=" + to_string(csv_delimiter_ok(9))
        + " fmt0=" + fmt0 + " fmt217=" + fmt217);
    println("csv num_underscore="
        + to_string(csv_field_is_number(&"1_000"))
        + " num_space=" + to_string(csv_field_is_number(&" 1 "))
        + " num_arabic=" + to_string(csv_field_is_number(&"١٢٣"))
        + " num_infmix="
        + to_string(csv_field_is_number(&"InFiNiTy"))
        + " num_bad_underscore="
        + to_string(csv_field_is_number(&"1__0"))
        + " num_text=" + to_string(csv_field_is_number(&"قلم")));
    let data: List<List<String>> = [["1_000", "قلم"]];
    match csv_format_quoting(&data, CSV_QUOTE_NONNUMERIC,
                             &"\\n") {{
        Ok(s) => {{ println("csv nonnumeric=" + s); }},
        Err(e) => {{ println("csv nonnumeric_err=" + e); }}
    }};
    match csv_parse(&"a,م\\n\\"x\\ny\\",z") {{
        Ok(r) => {{
            println("csv parse_rows=" + to_string(r.len())
                + " f=" + r[0][1] + "/" + r[1][0]);
        }},
        Err(e) => {{ println("csv parse_err=" + e); }}
    }};
    return 0;
}}
"""

PROBES["datetime"] = """
import "{root}/std/datetime.yev";
fn main() -> Int {{
    let minv = 0 - 9223372036854775807 - 1;
    let dt = dt_from_unix_ms(minv);
    println("dt from_min=" + dt_format_iso(&dt)
        + " roundtrip=" + to_string(dt_to_unix_ms(&dt) == minv)
        + " pad_min=" + dt_pad(minv, 4));
    var p1 = "none";
    match dt_parse_iso(&"2026-12-25T12:00.5") {{
        Some(v) => {{ p1 = dt_format_iso(&v); }},
        None => {{ p1 = "none"; }}
    }};
    var p2 = "none";
    match dt_parse_iso(&"2026-12-25T12:00:00,5") {{
        Some(v) => {{ p2 = dt_format_iso(&v); }},
        None => {{ p2 = "none"; }}
    }};
    println("dt parse_min_frac=" + p1 + " parse_comma=" + p2);
    let a = DateTime {{ year: 0 - 200000000, month: 1, day: 1,
        hour: 0, minute: 0, second: 0, millisecond: 0 }};
    let b = DateTime {{ year: 200000000, month: 1, day: 1,
        hour: 0, minute: 0, second: 0, millisecond: 0 }};
    let base = DateTime {{ year: 2026, month: 1, day: 31,
        hour: 0, minute: 0, second: 0, millisecond: 0 }};
    let huge = dt_add_months(&base, 9223372036854775807);
    println("dt compare_far=" + to_string(dt_compare(&a, &b))
        + " min_year=" + to_string(dt_min(&a, &b).year)
        + " add_months_huge=" + to_string(huge.year)
        + "-" + to_string(huge.month));
    println("dt dur_min=" + dt_format_duration_ms(minv));
    var dur = "none";
    match dt_parse_duration_ms(&"P200000000D") {{
        Some(v) => {{ dur = to_string(v); }},
        None => {{ dur = "none"; }}
    }};
    let birth = DateTime {{ year: 2020, month: 12, day: 31,
        hour: 23, minute: 0, second: 0, millisecond: 0 }};
    let on = DateTime {{ year: 2021, month: 12, day: 31,
        hour: 1, minute: 0, second: 0, millisecond: 0 }};
    println("dt dur200m=" + dur + " age="
        + to_string(dt_age_years(&birth, &on)));
    return 0;
}}
"""

PROBES["diff"] = """
import "{root}/std/diff.yev";
fn main() -> Int {{
    let a: List<String> = ["a", "b", "c"];
    let b: List<String> = ["a", "x", "c"];
    print(diff_unified(&a, &b, 9223372036854775807,
                       &"a", &"b"));
    print(diff_unified_texts(&"a", &"a\\nb\\n", 3,
                             &"a", &"b"));
    print(diff_unified_texts(&"a\\nb", &"a\\nb\\nc\\n", 3,
                             &"a", &"b"));
    println("diff lev_ar="
        + to_string(diff_levenshtein(&"مرحبا", &"مرحباا"))
        + " same_no_nl=["
        + diff_unified_texts(&"a", &"a", 3, &"a", &"b") + "]");
    return 0;
}}
"""

PROBES["ini"] = """
import "{root}/std/ini.yev";
fn main() -> Int {{
    var section = "?";
    match ini_parse(&"[s]extra]\\nk=v\\n") {{
        Ok(ini) => {{ section = ini_sections(&ini)[0]; }},
        Err(e) => {{ section = "err"; }}
    }};
    var opt_section = "?";
    match ini_parse_with_options_full(&"[s]extra]\\nk=v\\n",
                                      61, 59, 0 - 1, false) {{
        Some(doc) => {{
            opt_section = ini_sections(&doc.ini)[0];
        }},
        None => {{ opt_section = "none"; }}
    }};
    var ini = ini_new();
    let trailing = ini_set(&mut ini, &"s", &"k", &"a\\n");
    let bracket = ini_set(&mut ini, &"a]b", &"مفتاح",
                          &"قيمة");
    var roundtrip = "?";
    match ini_parse(&ini_format(&ini)) {{
        Ok(ini2) => {{
            match ini_get(&ini2, &"a]b", &"مفتاح") {{
                Some(v) => {{ roundtrip = v; }},
                None => {{ roundtrip = "none"; }}
            }};
        }},
        Err(e) => {{ roundtrip = "err"; }}
    }};
    println("ini section=" + section + " opt_section="
        + opt_section + " trailing_nl_set="
        + to_string(trailing) + " bracket_set="
        + to_string(bracket) + " roundtrip=" + roundtrip);
    return 0;
}}
"""

PROBES["math"] = """
import "{root}/std/math.yev";
fn main() -> Int {{
    println("math cosh710=" + to_string(cosh_float(710.0))
        + " sinh710=" + to_string(sinh_float(710.0))
        + " cosh_inf=" + to_string(math_is_inf(
            cosh_float(710.0))));
    println("math remainder_negzero="
        + to_string(math_is_neg_zero(
            remainder_float(0.0 - 4.0, 2.0)))
        + " erf1e-12=" + to_string(erf_float(0.000000000001))
        + " erf1=" + to_string(erf_float(1.0)));
    return 0;
}}
"""

PROBES["sort"] = """
import "{root}/std/sort.yev";
fn dump(xs: &List<Int>) -> String {{
    var s = "";
    var i = 0;
    while i < xs.len() {{
        s = s + to_string(xs[i]) + ",";
        i = i + 1;
    }}
    return s;
}}
fn main() -> Int {{
    let xs: List<Float> = [1.0, 0.0 / 0.0, 0.0 - 1.0];
    println("sort argsort=" + dump(&sort_argsort_floats(&xs))
        + " fast=" + dump(&sort_argsort_floats_fast(&xs)));
    let overlong = byte_string(224) + byte_string(128)
        + byte_string(128);
    let surrogate = byte_string(237) + byte_string(160)
        + byte_string(128);
    println("sort cp_overlong="
        + to_string(sort_codepoint_len(&overlong))
        + " cp_surrogate="
        + to_string(sort_codepoint_len(&surrogate))
        + " cp_arabic=" + to_string(sort_codepoint_len(&"مرحبا")));
    var ints: List<Int> = [5, 0 - 9223372036854775807 - 1,
        9223372036854775807, 0];
    sort_ints_radix(&mut ints);
    println("sort radix=" + dump(&ints));
    return 0;
}}
"""

PROBES["zip"] = """
import "{root}/std/zip.yev";
fn set_byte(s: &String, at: Int, b: Int) -> String {{
    return s.slice(0, at) + byte_string(b)
        + s.slice(at + 1, s.len());
}}
fn main() -> Int {{
    println("zip dos_feb31=" + to_string(zip_dos_date(2026, 2, 31))
        + " dos_feb29_2026=" + to_string(zip_dos_date(2026, 2, 29))
        + " dos_feb29_2024=" + to_string(zip_dos_date(2024, 2, 29)));
    let entries: List<ZipEntry> = [
        ZipEntry {{ name: "a", data: "1" }},
        ZipEntry {{ name: "b", data: "2" }}];
    let arc = zip_build_epoch(&entries);
    var dup = set_byte(&arc, 62, 97);
    dup = set_byte(&dup, 157, 97);
    let lm = set_byte(&arc, 8, 8);
    let lf = set_byte(&arc, 6, 8);
    println("zip dup_ok=" + to_string(zip_parse(&dup).ok)
        + " dup_full_ok=" + to_string(zip_parse_full(&dup).ok)
        + " local_method_ok=" + to_string(zip_parse(&lm).ok)
        + " local_dd_ok=" + to_string(zip_parse(&lf).ok));
    let e2: List<ZipEntry> = [
        ZipEntry {{ name: "da", data: "x" }}];
    let arc2 = zip_build_epoch(&e2);
    var dirdata = set_byte(&arc2, 31, 47);
    dirdata = set_byte(&dirdata, 80, 47);
    let forged = ZipArchive {{ ok: true, error: "",
        entries: [ZipEntryInfo {{ name: "a", method: 0, crc: 0,
            size: 9223372036854775807,
            compressed_size: 9223372036854775807,
            local_offset: 0, mod_time: 0, mod_date: 0,
            is_directory: false, data: "" }},
            ZipEntryInfo {{ name: "b", method: 0, crc: 0,
            size: 9223372036854775807, compressed_size: 1,
            local_offset: 0, mod_time: 0, mod_date: 0,
            is_directory: false, data: "" }}],
        comment: "" }};
    println("zip dir_data_ok="
        + to_string(zip_parse(&dirdata).ok)
        + " total=" + to_string(zip_total_size(&forged)));
    let ar: List<ZipEntry> = [
        ZipEntry {{ name: "ملف.txt", data: "مرحبا بالعالم" }}];
    let parsed = zip_parse(&zip_build_epoch(&ar));
    var extracted = "?";
    match zip_extract(&parsed, &"ملف.txt") {{
        Some(v) => {{ extracted = v; }},
        None => {{ extracted = "none"; }}
    }};
    println("zip arabic_ok=" + to_string(parsed.ok)
        + " data=" + extracted);
    return 0;
}}
"""

EXPECTED = {
    "csv": [
        "csv delim0=false delim217=false delim9=true "
        "fmt0=err fmt217=err",
        "csv num_underscore=true num_space=true "
        "num_arabic=true num_infmix=true "
        "num_bad_underscore=false num_text=false",
        'csv nonnumeric=1_000,"قلم"',
        "",
        "csv parse_rows=2 f=م/x",
        "y",
    ],
    "datetime": [
        "dt from_min=-292275055-05-16T16:47:04.192Z "
        "roundtrip=true pad_min=-9223372036854775808",
        "dt parse_min_frac=2026-12-25T12:00:00.500Z "
        "parse_comma=2026-12-25T12:00:00.500Z",
        "dt compare_far=-1 min_year=-200000000 "
        "add_months_huge=768614336404566676-8",
        "dt dur_min=-P106751991167DT7H12M55.808S",
        "dt dur200m=17280000000000000 age=0",
    ],
    "diff": [
        "--- a",
        "+++ b",
        "@@ -1,3 +1,3 @@",
        " a",
        "-b",
        "+x",
        " c",
        "--- a",
        "+++ b",
        "@@ -1 +1,2 @@",
        "-a",
        "\\ No newline at end of file",
        "+a",
        "+b",
        "--- a",
        "+++ b",
        "@@ -1,2 +1,3 @@",
        " a",
        "-b",
        "\\ No newline at end of file",
        "+b",
        "+c",
        "diff lev_ar=1 same_no_nl=[]",
    ],
    "ini": [
        "ini section=s]extra opt_section=s]extra "
        "trailing_nl_set=false bracket_set=true "
        "roundtrip=قيمة",
    ],
    "math": [
        "math cosh710=1.116997e308 sinh710=1.116997e308 "
        "cosh_inf=false",
        "math remainder_negzero=true erf1e-12=1.128379e-12 "
        "erf1=0.842701",
    ],
    "sort": [
        "sort argsort=1,2,0, fast=1,2,0,",
        "sort cp_overlong=3 cp_surrogate=3 cp_arabic=5",
        "sort radix=-9223372036854775808,0,5,"
        "9223372036854775807,",
    ],
    "zip": [
        "zip dos_feb31=-1 dos_feb29_2026=-1 "
        "dos_feb29_2024=22621",
        "zip dup_ok=false dup_full_ok=false "
        "local_method_ok=false local_dd_ok=false",
        "zip dir_data_ok=false "
        "total=9223372036854775807",
        "zip arabic_ok=true data=مرحبا بالعالم",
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
        for unit in UNITS:
            probe = pathlib.Path(td) / ("probe59b_%s.yev" % unit)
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
