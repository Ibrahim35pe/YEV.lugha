#!/usr/bin/env python3
"""Closure54-b: std libraries completeness/quality pass.

Audit areas deliberately different from batches 48-53
(gfx/mobile_ui text; glob/ini/validation/url/datetime/markdown;
observability/animation/resource/audio/vision/ai;
websocket/zip/http/smtp/json; server/random/testkit/proptest/
graphics3d/ml; geo/regex_bytes/bluetooth_nfc/video):
differential probes against Python oracles (csv/tomllib/
ElementTree/unicodedata/decimal/difflib/zoneinfo/hashlib),
CLDR plural/grouping rules, MQTT topic rules and the TOML
1.1 specification over csv, toml, yaml, xml, encoding,
decimal, diff, template, time, sort, text, localization,
mqtt and math. Each candidate was verified in code and by
running it before any fix. Additions only, no new units:

1. diff: diff_unified_texts dropped the final-newline fact
   when splitting, so texts differing only in the trailing
   newline diffed as identical ("") and a changed last line
   never got the "\\ No newline at end of file" marker.
2. localization: negating INT_MIN trapped (integer
   overflow) in loc_int_to_string, loc_format_int, plural/
   ordinal categories and the percent/currency/compact/
   relative formatters; loc_format_decimal also trapped in
   toInt for |scaled| >= 2^63 (1e18 at 2 places, percent/
   currency of INT_MIN) and for NaN/infinity.
3. yaml: yaml_dump emitted the strings "---" and "..."
   unquoted, which its own parser (and YAML itself) rejects
   as document markers, so dump/parse did not round-trip.
4. toml: the 1.1 features were half in -- \\e, \\xHH and
   optional seconds parsed, but inline tables still
   rejected newlines, comments and a trailing comma; and
   \\xHH emitted a raw byte, so "\\xe9" was the lone byte
   0xE9 instead of the UTF-8 for U+00E9 that "\\u00e9" gives.

Checks: fixes present in source, 118 std units with
example + doc page each, and a probe program exercising
each fix compiles and prints the exact expected output
(yevc in target/, ../yev/target/, or PATH; static checks
still run without it).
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


diff = (ROOT / "std/diff.yev").read_text()
check("diff final-newline marker",
      "closure54-b" in diff
      and "fn diff_unified_impl" in diff
      and "No newline at end of file" in diff
      and "a_no_nl" in diff and "b_no_nl" in diff)

loc = (ROOT / "std/localization.yev").read_text()
check("localization INT_MIN magnitude",
      "fn loc_abs_saturating" in loc
      and "magnitude = 0 - magnitude" not in loc
      and "count = 0 - count" not in loc)
check("localization large decimal",
      "9223372036854775808.0" in loc
      and 'return "NaN";' in loc)

yaml = (ROOT / "std/yaml.yev").read_text()
check("yaml marker strings quoted",
      'if s == "---" || s == "..."' in yaml)

toml = (ROOT / "std/toml.yev").read_text()
check("toml inline table 1.1",
      "closure54-b: TOML 1.1 inline tables" in toml
      and "trailing comma in inline table" not in toml
      and "newline in inline table" not in toml)
check("toml hex escape is a code point",
      "closure54-b: \\xHH is the code point" in toml)

std = sorted((ROOT / "std").glob("*.yev"))
check("118 std units", len(std) == 118)
check("every unit has example + doc page",
      all((ROOT / "examples/std" / (p.stem + ".yev")).exists()
          and (ROOT / "docs/std" / (p.stem + ".md")).exists()
          for p in std))

PROBE = """
import "{root}/std/diff.yev";
import "{root}/std/localization.yev";
import "{root}/std/yaml.yev";
import "{root}/std/toml.yev";
fn yaml_rt(s: String) -> String {{
    var m = yaml_map();
    yaml_map_put(&mut m, &"k", yaml_string(&s));
    let dumped = yaml_dump(&m);
    match yaml_parse(&dumped) {{
        Ok(v) => match yaml_get(&v, &"k") {{
            Some(x) => {{ return to_string(x.s == s)
                + "/" + dumped; }},
            None => {{ return "no-k/" + dumped; }},
        }},
        Err(e) => {{ return "err/" + dumped; }},
    }};
}}
fn main() -> Int {{
    println("diff_nl_add=[" + diff_unified_texts(
        &"a\\nb", &"a\\nb\\n", 3, &"old", &"new") + "]");
    println("diff_nl_remove=[" + diff_unified_texts(
        &"a\\nb\\n", &"a\\nb", 3, &"old", &"new") + "]");
    println("diff_same_no_nl=[" + diff_unified_texts(
        &"a\\nb", &"a\\nb", 3, &"old", &"new") + "]");
    println("diff_change_both=[" + diff_unified_texts(
        &"a\\nb", &"a\\nc", 3, &"old", &"new") + "]");
    println("diff_early_ctx0=[" + diff_unified_texts(
        &"x\\nb\\nc", &"y\\nb\\nc", 0, &"old", &"new") + "]");
    println("diff_plain=[" + diff_unified_texts(
        &"a\\nb\\nc\\n", &"a\\nX\\nc\\n", 3, &"old", &"new")
        + "]");
    let minv = 0 - 9223372036854775807 - 1;
    println("loc_int_str=" + loc_int_to_string(minv));
    println("loc_fmt_en=" + loc_format_int(&"en-US", minv));
    println("loc_fmt_in=" + loc_format_int(&"en-IN", minv));
    println("loc_fmt_neg="
        + loc_format_int(&"en-US", 0 - 1234567));
    println("loc_plural_ar=" + loc_plural_category_name(
        loc_plural_category(&"ar", minv)));
    println("loc_plural_ru=" + loc_plural_category_name(
        loc_plural_category(&"ru", minv)));
    println("loc_plural_ar103=" + loc_plural_category_name(
        loc_plural_category(&"ar", 103)));
    println("loc_ordinal_en=" + loc_plural_category_name(
        loc_ordinal_category(&"en", minv)));
    println("loc_plural_dec=" + loc_plural_category_name(
        loc_plural_category_decimal(&"ar", minv, 0)));
    println("loc_percent="
        + loc_format_percent(&"en-US", minv));
    println("loc_currency="
        + loc_format_currency_code(&"en-US", minv, &"USD"));
    println("loc_compact="
        + loc_format_compact(&"en-US", minv));
    println("loc_relative="
        + loc_relative_time(&"en-US", minv));
    println("loc_decimal_huge="
        + loc_format_decimal(&"en-US", 1e18, 2));
    println("loc_decimal_big="
        + loc_format_decimal(&"en-US", 1e15, 2));
    println("loc_decimal_inf="
        + loc_format_decimal(&"en-US", 1.0 / 0.0, 2));
    println("loc_decimal_nan="
        + loc_format_decimal(&"en-US", 0.0 / 0.0, 2));
    println("yaml_rt_marker=" + yaml_rt("---"));
    println("yaml_rt_dots=" + yaml_rt("..."));
    println("yaml_rt_plain=" + yaml_rt("hello"));
    var mk = yaml_map();
    yaml_map_put(&mut mk, &"---", yaml_int(1));
    let key_dump = yaml_dump(&mk);
    println("yaml_key_marker=" + key_dump + "/"
        + to_string(yaml_is_valid(&key_dump)));
    println("toml_inline_ml=" + to_string(toml_is_valid(
        &"a = {{x = 1,\\ny = 2,}}\\n")));
    println("toml_inline_comment=" + to_string(
        toml_is_valid(&"a = {{x = 1, # hi\\ny = 2}}\\n")));
    println("toml_inline_nested=" + to_string(
        toml_is_valid(&"a = {{x = {{\\ny = 1}}}}\\n")));
    println("toml_inline_plain=" + to_string(
        toml_is_valid(&"a = {{x = 1, y = 2}}\\n")));
    println("toml_inline_dup=" + to_string(toml_is_valid(
        &"a = {{x = 1,\\nx = 2}}\\n")));
    match toml_parse(&"a = \\"\\\\xe9\\"\\n") {{
        Ok(v) => match toml_get(&v, &"a") {{
            Some(x) => println("toml_x_e9="
                + to_string(x.s.len()) + "/"
                + to_string(x.s.byte_at(0)) + "/"
                + to_string(x.s.byte_at(1))),
            None => println("toml_x_e9=no-a"),
        }},
        Err(e) => println("toml_x_e9=err"),
    }};
    match toml_parse(&"a = \\"\\\\x41\\\\e\\"\\n") {{
        Ok(v) => match toml_get(&v, &"a") {{
            Some(x) => println("toml_x_ascii="
                + to_string(x.s.len()) + "/"
                + to_string(x.s.byte_at(0)) + "/"
                + to_string(x.s.byte_at(1))),
            None => println("toml_x_ascii=no-a"),
        }},
        Err(e) => println("toml_x_ascii=err"),
    }};
    return 0;
}}
"""

EXPECTED = [
    "diff_nl_add=[--- old",
    "+++ new",
    "@@ -1,2 +1,2 @@",
    " a",
    "-b",
    "\\ No newline at end of file",
    "+b",
    "]",
    "diff_nl_remove=[--- old",
    "+++ new",
    "@@ -1,2 +1,2 @@",
    " a",
    "-b",
    "+b",
    "\\ No newline at end of file",
    "]",
    "diff_same_no_nl=[]",
    "diff_change_both=[--- old",
    "+++ new",
    "@@ -1,2 +1,2 @@",
    " a",
    "-b",
    "\\ No newline at end of file",
    "+c",
    "\\ No newline at end of file",
    "]",
    "diff_early_ctx0=[--- old",
    "+++ new",
    "@@ -1 +1 @@",
    "-x",
    "+y",
    "]",
    "diff_plain=[--- old",
    "+++ new",
    "@@ -1,3 +1,3 @@",
    " a",
    "-b",
    "+X",
    " c",
    "]",
    "loc_int_str=-9223372036854775808",
    "loc_fmt_en=-9,223,372,036,854,775,808",
    "loc_fmt_in=-92,23,37,20,36,85,47,75,808",
    "loc_fmt_neg=-1,234,567",
    "loc_plural_ar=few",
    "loc_plural_ru=many",
    "loc_plural_ar103=few",
    "loc_ordinal_en=other",
    "loc_plural_dec=few",
    "loc_percent=-922,337,203,685,477,600.0%",
    "loc_currency=-$92,233,720,368,547,760.00",
    "loc_compact=-9223372T",
    "loc_relative=292,471,208,677 years ago",
    "loc_decimal_huge=1,000,000,000,000,000,000.00",
    "loc_decimal_big=1,000,000,000,000,000.00",
    "loc_decimal_inf=∞",
    "loc_decimal_nan=NaN",
    'yaml_rt_marker=true/k: "---"',
    "",
    'yaml_rt_dots=true/k: "..."',
    "",
    "yaml_rt_plain=true/k: hello",
    "",
    'yaml_key_marker="---": 1',
    "/true",
    "toml_inline_ml=true",
    "toml_inline_comment=true",
    "toml_inline_nested=true",
    "toml_inline_plain=true",
    "toml_inline_dup=false",
    "toml_x_e9=2/195/169",
    "toml_x_ascii=2/65/27",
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
        probe = pathlib.Path(td) / "probe54b.yev"
        probe.write_text(PROBE.format(root=ROOT))
        r = subprocess.run([yevc, "run", str(probe)],
                           capture_output=True, text=True,
                           timeout=300)
        got = r.stdout.rstrip("\n").splitlines()
        check("probe compiles and runs", r.returncode == 0)
        if got != EXPECTED:
            print("expected:", EXPECTED)
            print("got:     ", got)
            print("stderr:  ", r.stderr[:500])
        check("probe output exact (%d lines)" % len(EXPECTED),
              got == EXPECTED)

print("failures:", len(fails))
sys.exit(1 if fails else 0)
