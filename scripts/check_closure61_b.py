#!/usr/bin/env python3
"""Closure61-b: std libraries completeness/quality pass.

Audit areas deliberately different from batches 58-60
library tracks: url, json, encoding, validation, random,
observability (through its log surface), kv and
localization, checked against Python oracles (idna/json/
base64/unicodedata), RFC 3986/5322/6902/8259, CLDR plural
and numbering rules, CSS Color 4, semver.org and the
units' own documented contracts. Every defect below was
verified by running it before fixing. Additions only, no
new units (still 118):

1. url: IDNA case folding was ASCII-only, so "MUENCHEN"
   with an uppercase U-umlaut encoded the uppercase
   codepoint (xn--mnchen-psa, not xn--mnchen-3ya) and
   Greek/Cyrillic/Armenian uppercase hosts likewise;
   url_host_to_ascii("") returned "."; the "xn--" prefix
   was case-sensitive on decode; url_origin echoed the
   parsed IPv6 spelling instead of the canonical form.
2. validation: valid_text_new counted bytes, so a
   5-letter Arabic name failed max_len 5; valid_is_blank
   knew only ASCII whitespace (NBSP/U+2003/U+3000 names
   were non-blank); slugify dropped Arabic/Greek/Cyrillic
   entirely (an Arabic title slugified to ""); email
   rejected RFC 5322 atext specials (! # $ & ' * / = ?
   ^ ` { | } ~); semver prerelease identifiers wider
   than an Int compared lexically; "#RGBA" was rejected.
3. random: weighted choice saturated the total at
   Int::MAX, so equal huge weights always picked the
   first item; Float weights summing to Infinity were
   refused instead of scaled.
4. observability: the text scrubber swallowed URL query
   parameters after a secret ("?token=X&x=1" lost x=1);
   credit_card/card_number field names were not treated
   as sensitive.
5. kv: kv_export_json exported expired TTL entries
   despite its "live entries" contract.
6. localization: loc_is_valid_tag accepted "en-", "-en",
   "en--US" and a trailing singleton extension "en-u";
   ar-EG-u-nu-latn kept Arabic group/decimal separators
   and percent sign around Latin digits.

json and encoding were audited against the same oracles
(RFC 8259 invalid forms, exact integers, JCS key order,
JSON Patch; RFC 4648 vectors and pad-bit rejection,
base58/85, Crockford aliases, quoted-printable, UTF-16
surrogates, lossy UTF-8 vs Python) with no defect found.

Checks: fixes present in source, 118 std units with
example + doc page each, Python-oracle values, and one
probe program per unit asserting each fix plus Arabic
behaviour found correct. yevc from YEV_YEVC, target/,
../yev/target/, or PATH; static checks still run
without it. Probes run sequentially.
"""
import base64
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unicodedata

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


def has(path, *needles):
    text = (ROOT / path).read_text()
    return all(n in text for n in needles)


UNITS = ("url", "json", "encoding", "validation",
         "random", "observability", "kv", "localization")
for unit in ("url", "validation", "random",
             "observability", "kv", "localization"):
    check("closure61-b fix in " + unit,
          has("std/%s.yev" % unit, "closure61-b"))

std = sorted((ROOT / "std").glob("*.yev"))
check("118 std units", len(std) == 118)
check("every unit has example + doc page",
      all((ROOT / "examples/std" / (p.stem + ".yev")).exists()
          and (ROOT / "docs/std" / (p.stem + ".md")).exists()
          for p in std))

# Differential oracles (values the probes must match).
check("oracle idna uppercase fold",
      "MÜNCHEN.DE".encode("idna") == b"xn--mnchen-3ya.DE"
      and "ΕΛΛΗΝΙΚΆ.gr".encode("idna")
      == b"xn--hxargifdar.gr"
      and "ПРИВЕТ.ru".encode("idna") == b"xn--b1agh1afp.ru")
check("oracle idna arabic",
      "مثال.إختبار".encode("idna")
      == b"xn--mgbh0fb.xn--kgbechtv")
check("oracle json exact int",
      json.loads("9007199254740993") == 9007199254740993)
check("oracle base64 arabic",
      base64.b64encode("مرحبا".encode())
      == b"2YXYsdit2KjYpw=="
      and base64.b32encode(b"foobar")
      == b"MZXW6YTBOI======")
check("oracle unicode whitespace",
      "  　".isspace()
      and not "​".isspace()
      and unicodedata.name(" ") == "NO-BREAK SPACE")
check("oracle arabic codepoints", len("مرحبا") == 5
      and len("مرحبا".encode()) == 10)


def cldr_ar_plural(n):
    n = abs(n)
    if n == 0:
        return "zero"
    if n == 1:
        return "one"
    if n == 2:
        return "two"
    if 3 <= n % 100 <= 10:
        return "few"
    if 11 <= n % 100 <= 99:
        return "many"
    return "other"


check("oracle cldr arabic plurals",
      [cldr_ar_plural(n) for n in (0, 1, 2, 3, 11, 100,
                                   102, 103, 111, 1002)]
      == ["zero", "one", "two", "few", "many", "other",
          "other", "few", "many", "other"])

PROBES = {}

PROBES["url"] = """
import "{root}/std/url.yev";
fn opts(o: Option<String>) -> String {{
    return match o {{ Some(v) => v, None => "NONE" }};
}}
fn main() -> Int {{
    println("url upper=" + opts(url_host_to_ascii(
        &"M\\u{{00dc}}NCHEN.DE"))
        + " greek=" + opts(url_host_to_ascii(
        &"\\u{{0395}}\\u{{039b}}\\u{{039b}}\\u{{0397}}\\u{{039d}}\\u{{0399}}\\u{{039a}}\\u{{0386}}.gr"))
        + " ar=" + opts(url_host_to_ascii(&"مثال.إختبار"))
        + " empty=" + opts(url_host_to_ascii(&"")));
    println("url punydec_upper=" + opts(url_punycode_decode(
        &"XN--MNCHEN-3YA"))
        + " resolve=" + opts(url_resolve_string(
        &"http://a/b/c/d;p?q", &"../../../g")));
    match url_parse(&"http://[0:0:0:0:0:0:0:1]:8080/") {{
        Some(u) => println("url origin=" + url_origin(&u)),
        None => println("url origin=NONE")
    }};
    return 0;
}}
"""

PROBES["json"] = """
import "{root}/std/json.yev";
fn show(s: &String) -> String {{
    return match json_parse(s) {{
        Ok(v) => json_stringify(&v),
        Err(e) => "ERR"
    }};
}}
fn main() -> Int {{
    println("json ar=" + show(&"{{\\"name\\":\\"مرحبا\\",\\"n\\":9007199254740993}}")
        + " dup=" + show(&"{{\\"a\\":1,\\"a\\":2}}")
        + " lone=" + show(&"\\"\\\\ud800\\"")
        + " leadzero=" + show(&"01"));
    match json_parse(&"{{\\"\\\\ud800\\\\udc00\\":1,\\"\\\\ue000\\":2,\\"a\\":3}}") {{
        Ok(v) => println("json jcs=" + json_canonical_jcs(&v)),
        Err(e) => println("json jcs=ERR")
    }};
    return 0;
}}
"""

PROBES["encoding"] = """
import "{root}/std/encoding.yev";
fn opts(o: Option<String>) -> String {{
    return match o {{ Some(v) => v, None => "NONE" }};
}}
fn main() -> Int {{
    println("enc b64_ar=" + base64_encode(&"مرحبا")
        + " b32=" + base32_encode(&"foobar")
        + " padbits=" + opts(base64_decode(&"Zh=="))
        + " b32padbits=" + opts(base32_decode(&"MZ======")));
    println("enc crock_alias=" + opts(crockford_decode(&"i0"))
        + " qp=" + opts(quoted_printable_decode(
        &"=D9=85=D8=B1=D8=AD=D8=A8=D8=A7"))
        + " utf16_lone=" + opts(utf16_decode_units(&[55296])));
    return 0;
}}
"""

PROBES["validation"] = """
import "{root}/std/validation.yev";
fn main() -> Int {{
    println("val text_ar=" + to_string(valid_text_is_valid(
        &valid_text_new(&"مرحبا", 5)))
        + " text_ar4=" + to_string(valid_text_is_valid(
        &valid_text_new(&"مرحبا", 4)))
        + " blank_nbsp=" + to_string(valid_is_blank(
        &"\\u{{00a0}}"))
        + " blank_zwsp=" + to_string(valid_is_blank(
        &"\\u{{200b}}")));
    println("val slug_ar=" + valid_slugify(&"مرحبا بالعالم")
        + " slug_gr=" + valid_slugify(&"Ελληνικά")
        + " slug_ru=" + valid_slugify(&"Привет мир")
        + " slug_digits=" + valid_slugify(&"عدد ١٢٣"));
    println("val email_atext=" + valid_error_name(
        valid_email_error(
        &"a!#$%&'*+-/=?^_`{{|}}~b@example.com"))
        + " semver_huge=" + to_string(valid_semver_compare(
        &valid_semver_parse(&"1.0.0-10000000000000000000"),
        &valid_semver_parse(&"1.0.0-9999999999999999999"))));
    let c = valid_color_parse(&"#f008");
    println("val color_rgba=" + to_string(
        valid_color_is_valid(&c))
        + " r=" + to_string(c.r) + " a=" + to_string(c.a));
    return 0;
}}
"""

PROBES["random"] = """
import "{root}/std/random.yev";
fn main() -> Int {{
    var r = rng_new(99);
    var ones = 0;
    var twos = 0;
    var i = 0;
    while i < 1000 {{
        match rng_weighted_choice_int(&mut r, &[1, 2],
            &[9223372036854775807, 9223372036854775807]) {{
            Some(v) => {{
                if v == 1 {{ ones = ones + 1; }}
                else {{ twos = twos + 1; }}
            }},
            None => {{}}
        }};
        i = i + 1;
    }}
    println("rng weighted_huge ones=" + to_string(ones)
        + " twos=" + to_string(twos));
    var r2 = rng_new(99);
    ones = 0;
    twos = 0;
    i = 0;
    while i < 1000 {{
        match rng_weighted_choice_float(&mut r2, &[1, 2],
            &[1.0e308, 1.0e308]) {{
            Some(v) => {{
                if v == 1 {{ ones = ones + 1; }}
                else {{ twos = twos + 1; }}
            }},
            None => {{}}
        }};
        i = i + 1;
    }}
    println("rng weighted_float_huge ones=" + to_string(ones)
        + " twos=" + to_string(twos));
    var r3 = rng_new(42);
    println("rng string_ar=" + rng_string(&mut r3, 10, &"مرحبا"));
    return 0;
}}
"""

PROBES["observability"] = """
import "{root}/std/observability.yev";
fn main() -> Int {{
    println("obs url=" + obs_redact_text(
        &"https://example.com/?token=qqq111&x=1 end"));
    println("obs form=" + obs_redact_text(
        &"token=qqq111&other=1"));
    println("obs key_credit=" + to_string(
        obs_key_sensitive(&"credit_card"))
        + " key_card_number=" + to_string(
        obs_key_sensitive(&"card_number"))
        + " key_monkey=" + to_string(
        obs_key_sensitive(&"monkey")));
    println("obs field=" + obs_redact_value(
        &"credit_card", &"not-a-card-shape"));
    return 0;
}}
"""

PROBES["kv"] = """
import "{root}/std/kv.yev";
fn opts(o: Option<String>) -> String {{
    return match o {{ Some(v) => v, None => "NONE" }};
}}
fn main() -> Int {{
    let path = "closure61b_kv.db";
    kv_clear(&path);
    kv_put(&path, &"live", &"1");
    kv_put_ttl(&path, &"dead", &"2", 1000, 1000);
    kv_put(&path, &"مرحبا", &"قيمة");
    println("kv export=" + opts(kv_export_json(&path)));
    println("kv ar=" + kv_get(&path, &"مرحبا")
        + " import=" + to_string(kv_import_json(&path,
        &"{{\\"a\\":\\"1\\"}}", false))
        + " a=" + kv_get(&path, &"a"));
    return 0;
}}
"""

PROBES["localization"] = """
import "{root}/std/localization.yev";
fn main() -> Int {{
    let ns: List<Int> = [0, 1, 2, 3, 11, 100, 102, 103,
        111, 1002];
    var out = "";
    var i = 0;
    while i < ns.len() {{
        if i > 0 {{ out = out + ","; }}
        out = out + loc_plural_category_name(
            loc_plural_category(&"ar", ns[i]));
        i = i + 1;
    }}
    println("loc plurals=" + out);
    println("loc fmt_latn=" + loc_format_int(
        &"ar-EG-u-nu-latn", 1234567)
        + " fmt_ar=" + loc_format_int(&"ar-EG", 1234567)
        + " pct_latn=" + loc_format_percent(
        &"ar-EG-u-nu-latn", 500));
    println("loc valid_trail=" + to_string(
        loc_is_valid_tag(&"en-"))
        + " valid_double=" + to_string(
        loc_is_valid_tag(&"en--US"))
        + " valid_singleton=" + to_string(
        loc_is_valid_tag(&"en-u"))
        + " valid_full=" + to_string(
        loc_is_valid_tag(&"ar-EG-u-nu-latn")));
    println("loc grapheme_flag=" + to_string(
        loc_grapheme_count(&"🇪🇬"))
        + " grapheme_ar=" + to_string(
        loc_grapheme_count(&"مرحبا")));
    return 0;
}}
"""

EXPECTED = {
    "url": [
        "url upper=xn--mnchen-3ya.de "
        "greek=xn--hxargifdar.gr "
        "ar=xn--mgbh0fb.xn--kgbechtv empty=NONE",
        "url punydec_upper=MüNCHEN resolve=http://a/g",
        "url origin=http://[::1]:8080",
    ],
    "json": [
        'json ar={"name":"مرحبا","n":9007199254740993} '
        "dup=ERR lone=ERR leadzero=ERR",
        'json jcs={"a":3,"𐀀":1,"":2}',
    ],
    "encoding": [
        "enc b64_ar=2YXYsdit2KjYpw== "
        "b32=MZXW6YTBOI====== padbits=NONE b32padbits=NONE",
        "enc crock_alias=\x08 qp=مرحبا utf16_lone=NONE",
    ],
    "validation": [
        "val text_ar=true text_ar4=false "
        "blank_nbsp=true blank_zwsp=false",
        "val slug_ar=mrhba-balaalm slug_gr=ellinika "
        "slug_ru=privet-mir slug_digits=add-123",
        "val email_atext=none semver_huge=1",
        "val color_rgba=true r=255 a=136",
    ],
    "random": [
        "rng weighted_huge ones=477 twos=523",
        "rng weighted_float_huge ones=522 twos=478",
        "rng string_ar=ربحممباررب",
    ],
    "observability": [
        "obs url=https://example.com/?token=[redacted]&x=1 end",
        "obs form=token=[redacted]&other=1",
        "obs key_credit=true key_card_number=true "
        "key_monkey=false",
        "obs field=***",
    ],
    "kv": [
        'kv export={"live":"1","مرحبا":"قيمة"}',
        "kv ar=قيمة import=true a=1",
    ],
    "localization": [
        "loc plurals=zero,one,two,few,many,other,other,"
        "few,many,other",
        "loc fmt_latn=1,234,567 fmt_ar=١٬٢٣٤٬٥٦٧ "
        "pct_latn=50.0%",
        "loc valid_trail=false valid_double=false "
        "valid_singleton=false valid_full=true",
        "loc grapheme_flag=1 grapheme_ar=5",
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
            probe = pathlib.Path(td) / ("probe61b_%s.yev" % unit)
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
