#!/usr/bin/env python3
"""Closure64-b: std/glob, encoding, json, decimal, geo
(+ collections/hash audited, no defect found).

Differential oracles: Python fnmatch / base64 / urllib /
codecs, json + RFC 6901 pointer, decimal, math.fmod /
atan2, hashlib. Every defect was reproduced (trap or
wrong acceptance) before fixing. Additions only, no new
units (still 118):

1. glob_escape, encoding rot13/form_url_decode/
   base64_url_decode(+no_pad), json_pointer_get/tokens
   and geo's json-escape/ascii-case/WKT/GeoJSON helpers
   copied string bytes with slice(i, i + 1), trapping on
   Arabic text; bytes are copied with byte_string and
   prefix tests are byte-wise (json literal "t"+Arabic
   trapped instead of Err, geo_find_substring likewise).
2. decimal_quantize(INT_MIN/INT_MAX target) and
   decimal_round_places(INT_MIN) trapped on overflow
   instead of returning None past the digit cap.
3. geo toInt conversions trapped for huge finite/inf
   inputs: normalize_lon/bearing_normalize(1e30, inf),
   geo_sin(1e30), format_coord/dms(1e30), destination
   with a huge bearing. Exact fmod-360 (1e30 -> 16),
   NaN for inf/sin past 1e15, IEEE atan2 infinities
   (atan2(inf, inf) = pi/4, was NaN).
4. WKT/GeoJSON invalid-input honesty: "POINTX (1 2)",
   "POINT (1a 2)", "POINT (1, 2)", trailing junk and
   "{...} junk" GeoJSON all parsed ok; now refused.

yevc from YEV_YEVC, target/, ../yev/target/ or PATH;
static checks still run without it.
"""
import codecs
import fnmatch
import hashlib
import json
import math
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


for unit in ("glob", "encoding", "json", "decimal", "geo"):
    check("closure64-b fix in " + unit,
          "closure64-b" in (ROOT / "std" / (unit + ".yev"))
          .read_text())
check("118 std units",
      len(list((ROOT / "std").glob("*.yev"))) == 118)

# Oracles.
check("oracle fnmatch arabic/class",
      fnmatch.fnmatchcase("مرحبا", "مر*")
      and fnmatch.fnmatchcase("]", "[]]")
      and not fnmatch.fnmatchcase("a", "[!]"))
check("oracle rot13/form arabic",
      codecs.decode("مرحبا Abc", "rot_13") == "مرحبا Nop"
      and urllib.parse.unquote_plus("مرحبا+x") == "مرحبا x")
check("oracle json arabic key",
      json.loads('{"مرحبا": 42}') == {"مرحبا": 42})
check("oracle fmod/atan2",
      math.fmod(1e30, 360) == 16.0
      and abs(math.atan2(math.inf, math.inf)
              - math.pi / 4) < 1e-15)
check("oracle hashlib arabic/pbkdf2",
      hashlib.sha256("مرحبا".encode()).hexdigest()
      == "80eff1a750bb540045622ad23c148c8875790515e3f768c"
         "77d5dff8c1d221b49"
      and hashlib.pbkdf2_hmac(
          "sha256", b"password", b"salt", 1, 32).hex()
      == "120fb6cffcf8b32c43e7225256c4f837a86548c92ccc35"
         "480805987cb70be17b")

PROBES = {'collections': 'import "{root}/std/collections.yev";\nfn main() -> Int {\n    let xs: List<Int> = [1, 2, 3];\n    let c = chunked(&xs, 9223372036854775807);\n    println(to_string(c.len()) + " " + to_string(c[0].len())\n        + " " + to_string(list_range_ints(0, 3, 9223372036854775807).len()));\n    let s = seq_range(9223372036854775807 - 2, 9223372036854775807);\n    println(to_string(seq_collect(s).len()));\n    var m = map_new();\n    map_put(&mut m, &"مرحبا", 7);\n    match map_get(&m, &"مرحبا") {\n        Some(v) => println(to_string(v)),\n        None => println("none"),\n    };\n    return 0;\n}\n', 'decimal': 'import "{root}/std/decimal.yev";\nfn show(x: Option<Decimal>) -> Unit {\n    match x { Some(v) => println(decimal_to_string(&v)), None => println("none"), };\n}\nfn main() -> Int {\n    let d = decimal_from_int(15);\n    show(decimal_quantize(&d, 0 - 9223372036854775807 - 1, 0));\n    show(decimal_quantize(&d, 9223372036854775807, 0));\n    show(decimal_round_places(&d, 0 - 9223372036854775807 - 1, 0));\n    show(decimal_quantize(&d, 0 - 2, 0));\n    println(decimal_to_string(&decimal_from_int(0 - 9223372036854775807 - 1)));\n    match decimal_parse(&"1.20") {\n        Some(v) => println(decimal_to_string(&v)),\n        None => println("none"),\n    };\n    return 0;\n}\n', 'encoding': 'import "{root}/std/encoding.yev";\nfn show(x: Option<String>) -> Unit {\n    match x { Some(v) => println("some " + v), None => println("none"), };\n}\nfn main() -> Int {\n    println(encoding_rot13(&"مرحبا Abc"));\n    show(form_url_decode(&"مرحبا+x"));\n    show(base64_url_decode(&"مرحبا"));\n    show(base64_url_decode_no_pad(&"مرحبا"));\n    println(base64_encode(&"مرحبا") + " " + hex_encode(&"مرحبا"));\n    show(url_decode(&"%D9%85%D8%B1%D8%AD%D8%A8%D8%A7"));\n    return 0;\n}\n', 'geo': 'import "{root}/std/geo.yev";\nfn main() -> Int {\n    println(to_string(geo_normalize_lon(1e30)) + " "\n        + to_string(geo_normalize_lon(0.0 - 1e30)) + " "\n        + to_string(geo_normalize_lon(1.0 / 0.0)) + " "\n        + to_string(geo_bearing_normalize(1e30)));\n    println(to_string(geo_sin(1e30)) + " "\n        + to_string(geo_atan2(1.0 / 0.0, 1.0 / 0.0)) + " "\n        + to_string(geo_atan2(0.0 - 1.0 / 0.0, 0.0 - 1.0 / 0.0)));\n    println(geo_format_coord(1e30) + " " + geo_format_dms(1e30, true));\n    println(geo_json_escape(&"مرحبا") + " " + geo_ascii_lower(&"مرحبا ABC"));\n    println(to_string(geo_wkt_parse(&"POINT (1 2)").ok) + " "\n        + to_string(geo_wkt_parse(&"POINT (1 2) مرحبا").ok) + " "\n        + to_string(geo_wkt_parse(&"POINTX (1 2)").ok) + " "\n        + to_string(geo_wkt_parse(&"POINT (1, 2)").ok));\n    println(to_string(geo_geojson_parse(&"{\\"type\\":\\"Point\\",\\"coordinates\\":[1,2],\\"name\\":\\"مرحبا\\"}").ok) + " "\n        + to_string(geo_geojson_parse(&"{\\"type\\":\\"Point\\",\\"coordinates\\":[1,2]} junk").ok));\n    let p = geo_destination(&geo_point(0.0, 0.0), 1e30, 100.0);\n    println(to_string(p.lat) + " " + to_string(p.lon));\n    return 0;\n}\n', 'glob': 'import "{root}/std/glob.yev";\nfn main() -> Int {\n    println(glob_escape(&"مرحبا*?[]"));\n    println(to_string(glob_match(&glob_escape(&"مرحبا*"), &"مرحبا*"))\n        + " " + to_string(glob_match(&"مر*", &"مرحبا"))\n        + " " + to_string(glob_match(&"[]]", &"]"))\n        + " " + to_string(glob_match(&"[!]", &"a"))\n        + " " + to_string(glob_match(&"[[:^digit:]]", &"a")));\n    println(to_string(glob_match_path(&"a/**/مرحبا.txt", &"a/b/مرحبا.txt")));\n    return 0;\n}\n', 'hash': 'import "{root}/std/hash.yev";\nfn main() -> Int {\n    println(sha256_hex(&"مرحبا"));\n    println(to_string(hash_constant_time_equal(&"مرحبا", &"مرحبا")));\n    match hash_pbkdf2_sha256_hex(&"password", &"salt", 1, 32) {\n        Some(v) => println(v),\n        None => println("none"),\n    };\n    return 0;\n}\n', 'json': 'import "{root}/std/json.yev";\nfn main() -> Int {\n    match json_parse(&"{\\"مرحبا\\": 42}") {\n        Ok(v) => {\n            match json_pointer_get(&v, &"/مرحبا") {\n                Some(x) => println(json_stringify(&x)),\n                None => println("none"),\n            };\n        },\n        Err(e) => println("err " + e),\n    };\n    println(to_string(json_validate(&"tمرحبا"))\n        + " " + to_string(json_validate(&"nulمرحبا"))\n        + " " + to_string(json_validate(&"falsمرحبا"))\n        + " " + to_string(json_validate(&"true"))\n        + " " + to_string(json_validate(&"{\\"a\\":1}")));\n    return 0;\n}\n'}

EXPECTED = {'collections': ['1 3 1', '2', '7'], 'decimal': ['none', 'none', 'none', '15.00', '-9223372036854775808', '1.20'], 'encoding': ['مرحبا Nop', 'some مرحبا x', 'none', 'none', '2YXYsdit2KjYpw== d985d8b1d8add8a8d8a7', 'some مرحبا'], 'geo': ['16 -16 NaN 16', 'NaN 0.785398 -2.356194', '1e30 1e30N', 'مرحبا مرحبا abc', 'true false false false', 'true false', '0.86448 0.247905'], 'glob': ['مرحبا[*][?][[][]]', 'true true true false true', 'true'], 'hash': ['80eff1a750bb540045622ad23c148c8875790515e3f768c77d5dff8c1d221b49', 'true', '120fb6cffcf8b32c43e7225256c4f837a86548c92ccc35480805987cb70be17b'], 'json': ['42', 'false false false true true']}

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
            probe = pathlib.Path(td) / ("probe64b_%s.yev" % unit)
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

print("failures:", len(fails))
sys.exit(1 if fails else 0)
