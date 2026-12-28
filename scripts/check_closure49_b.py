#!/usr/bin/env python3
"""Closure49-b: std libraries completeness/correctness pass.

Audit of the std units except gfx/mobile_ui (116 units): a
static stub/TODO scan over all of them, plus differential
probes against Python oracles (fnmatch, configparser, csv,
urllib, decimal, json, tomllib, re, hashlib, ipaddress,
datetime, zipfile) and known vectors (RFC 3986 5.4, RFC 5952,
RFC 6455, MQTT topic rules, FIPS/NIST crypto vectors) over the
pure libraries. Most differences found were documented,
pinned semantics (decimal has no negative zero, text replace
with an empty needle is a copy, JSON stringify follows JS,
regex_match_str is a full match, url resolve follows
urllib's "//g" -> "http://g", colour parsing is hex-only).
Six closable defects/gaps were verified and fixed, additions
only, no new units:

1. glob: the GNU POSIX classes [[:word:]] / [[:ascii:]] and
   the negated form [[:^digit:]] were treated as literal
   bracket members (never matched). Now implemented, the
   negated form as complement ranges over 0..0x10FFFF.
2. ini: a UTF-8 BOM (Windows editors) made ini_parse /
   ini_parse_lenient / the options parsers reject the whole
   file. The BOM is now stripped, like csv already did.
3. validation: valid_slugify dropped every accented letter
   ("Café Über" -> "caf-ber"). Latin-1 / Latin Extended-A /
   Vietnamese letters now transliterate to their ASCII base
   ("cafe-uber", Django slugify semantics) and combining
   marks drop without becoming separators.
4. url: url_normalize left IPv6 hosts uncompressed, so
   "[0:0:0:0:0:0:0:1]" and "[::1]" normalised differently
   and url_equivalent called the same host different. Hosts
   are now RFC 5952 canonical (longest zero run >= 2
   compressed, no leading zeros, ::ffff:a.b.c.d mixed form,
   zone id kept).
5. datetime: dt_parse_iso rejected the ISO week date
   "2024-W01-1" (Python fromisoformat accepts it) and the
   ordinal date "2024-060". Both parse now, with week
   1..ISO-weeks-in-year and ordinal 1..days-in-year checked.
6. markdown: md_slug lowercased ASCII only, so "Café Über"
   anchored as "café-Über". It now lowercases Latin-1 /
   Latin Extended-A / Greek / Cyrillic / Armenian /
   fullwidth codepoints (İ -> i + combining dot, as JS).

Checks: the fixes are present in source, 118 std units with
example + doc page each, and a probe program exercising each
fix compiles and prints the exact expected output (yevc in
target/, ../yev/target/, or PATH; static checks still run
without it).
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


glob = (ROOT / "std/glob.yev").read_text()
check("glob word/ascii classes + negated POSIX form",
      'name == "word"' in glob and 'name == "ascii"' in glob
      and "fn glob_ranges_complement" in glob
      and "name.byte_at(0) == 94" in glob)

ini = (ROOT / "std/ini.yev").read_text()
check("ini BOM stripped in both parsers",
      ini.count("s.byte_at(0) == 239") == 1
      and ini.count("src.byte_at(0) == 239") == 1)

validation = (ROOT / "std/validation.yev").read_text()
check("slugify transliteration present",
      "fn valid_slugify_fold" in validation
      and "cafe-uber" in validation)

url = (ROOT / "std/url.yev").read_text()
check("url IPv6 RFC 5952 canonicalisation present",
      "fn url_ipv6_canonical" in url
      and "url_ipv6_canonical(" in url.split(
          "fn url_normalize(u: &Url)")[1][:400])

datetime = (ROOT / "std/datetime.yev").read_text()
check("dt_parse_iso week + ordinal dates",
      "ISO week date" in datetime and "Ordinal date" in datetime
      and "dt_iso_weeks_in_year(year)" in datetime)

markdown = (ROOT / "std/markdown.yev").read_text()
check("md_slug Unicode lowercase present",
      "fn md_slug_lower_cp" in markdown
      and "café-Über" in markdown)

std = sorted((ROOT / "std").glob("*.yev"))
check("118 std units", len(std) == 118)
check("every unit has example + doc page",
      all((ROOT / "examples/std" / (p.stem + ".yev")).exists()
          and (ROOT / "docs/std" / (p.stem + ".md")).exists()
          for p in std))

PROBE = """
import "{root}/std/glob.yev";
import "{root}/std/ini.yev";
import "{root}/std/validation.yev";
import "{root}/std/url.yev";
import "{root}/std/datetime.yev";
import "{root}/std/markdown.yev";
fn b(label: String, v: Bool) -> Unit {{
    println(label + "=" + to_string(v));
}}
fn os(label: String, v: Option<String>) -> Unit {{
    match v {{
        Some(x) => println(label + "=" + x),
        None => println(label + "=None"),
    }};
}}
fn dt(label: String, s: &String) -> Unit {{
    match dt_parse_iso(s) {{
        Some(v) => println(label + "=" + dt_format_iso(&v)),
        None => println(label + "=None"),
    }};
}}
fn main() -> Int {{
    b("glob_word", glob_match(&"[[:word:]]", &"_"));
    b("glob_ascii", glob_match(&"[[:ascii:]]", &"x"));
    b("glob_ascii_ar", glob_match(&"[[:ascii:]]", &"س"));
    b("glob_neg_digit_x", glob_match(&"[[:^digit:]]", &"x"));
    b("glob_neg_digit_5", glob_match(&"[[:^digit:]]", &"5"));
    b("glob_neg_mixed", glob_match(&"[a[:^digit:]]", &"b"));
    b("glob_alpha_still", glob_match(&"[[:alpha:]]", &"x"));
    match ini_parse(&"\\u{{FEFF}}[app]\\nname = yev\\n") {{
        Ok(c) => println("ini_bom="
            + ini_get_or(&c, &"app", &"name", &"<none>")),
        Err(e) => println("ini_bom=Err:" + e),
    }};
    match ini_parse_lenient(&"\\u{{FEFF}}[app]\\nname = yev\\n") {{
        Ok(c) => println("ini_bom_lenient="
            + ini_get_or(&c, &"app", &"name", &"<none>")),
        Err(e) => println("ini_bom_lenient=Err:" + e),
    }};
    println("slug_cafe=" + valid_slugify(&"Café Über"));
    println("slug_strasse=" + valid_slugify(&"Straße Æsop"));
    println("slug_combining=" + valid_slugify(&"cafe\\u{{301}}x"));
    println("slug_plain=" + valid_slugify(&"Hello,  World!"));
    os("url_v6_loop", url_normalize_string(
        &"http://[0:0:0:0:0:0:0:1]:8080/x"));
    os("url_v6_doc", url_normalize_string(
        &"http://[2001:0DB8:0000:0000:0000:FF00:0042:8329]/"));
    os("url_v6_mapped", url_normalize_string(
        &"http://[0:0:0:0:0:ffff:c000:0201]/"));
    os("url_v6_zone", url_normalize_string(
        &"http://[fe80:0:0:0:0:0:0:1%25eth0]/x"));
    b("url_v6_equiv", url_equivalent(
        &"http://[0:0:0:0:0:0:0:1]/", &"http://[::1]/"));
    dt("dt_week", &"2024-W01-1");
    dt("dt_week53", &"2020-W53-7");
    dt("dt_week53_bad", &"2021-W53-1");
    dt("dt_week_time", &"2019-W01-1T12:00:00+02:00");
    dt("dt_ordinal", &"2024-060");
    dt("dt_ordinal_bad", &"2023-366");
    dt("dt_calendar", &"2024-02-29");
    println("md_slug_cafe=" + md_slug(&"Café Über"));
    println("md_slug_greek=" + md_slug(&"ΑΒΓ Αλφα"));
    println("md_slug_plain=" + md_slug(&"Hello, World! 2"));
    return 0;
}}
"""

EXPECTED = [
    "glob_word=true",
    "glob_ascii=true",
    "glob_ascii_ar=false",
    "glob_neg_digit_x=true",
    "glob_neg_digit_5=false",
    "glob_neg_mixed=true",
    "glob_alpha_still=true",
    "ini_bom=yev",
    "ini_bom_lenient=yev",
    "slug_cafe=cafe-uber",
    "slug_strasse=strasse-aesop",
    "slug_combining=cafex",
    "slug_plain=hello-world",
    "url_v6_loop=http://[::1]:8080/x",
    "url_v6_doc=http://[2001:db8::ff00:42:8329]/",
    "url_v6_mapped=http://[::ffff:192.0.2.1]/",
    "url_v6_zone=http://[fe80::1%25eth0]/x",
    "url_v6_equiv=true",
    "dt_week=2024-01-01T00:00:00.000Z",
    "dt_week53=2021-01-03T00:00:00.000Z",
    "dt_week53_bad=None",
    "dt_week_time=2018-12-31T10:00:00.000Z",
    "dt_ordinal=2024-02-29T00:00:00.000Z",
    "dt_ordinal_bad=None",
    "dt_calendar=2024-02-29T00:00:00.000Z",
    "md_slug_cafe=café-über",
    "md_slug_greek=αβγ-αλφα",
    "md_slug_plain=hello-world-2",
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
        probe = pathlib.Path(td) / "probe49b.yev"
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
        check("probe output exact (28 lines)", got == EXPECTED)

print("failures:", len(fails))
sys.exit(1 if fails else 0)
