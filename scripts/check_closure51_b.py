#!/usr/bin/env python3
"""Closure51-b: std libraries completeness/quality pass.

Audit areas deliberately different from batch49-b
(glob/ini/validation/url/datetime/markdown) and batch50-b
(observability/animation/resource/audio/vision/ai):
differential probes against Python oracles (base64/quopri/
decimal/unicodedata/re/difflib/gzip/zlib) and known vectors
(RFC 8785 JCS, RFC 5321 mailboxes, RFC 6455 close codes,
RFC 6265bis SameSite, Windows extraction names, OLC plus
codes, UTM zone exceptions, MQTT topic rules, CLDR plurals)
over encoding, decimal, geo, json, yaml, toml, xml, csv,
localization, math, regex, template, diff, sort, websocket,
smtp, http, zip, net, mqtt, dns, text, maps and media.
Each candidate was verified in code and by running it
before any fix. Five libraries fixed, additions only, no
new units:

1. websocket: close code 1004 (reserved, RFC 6455 7.4) was
   accepted as sendable, and ws_decode_frame accepted close
   frames carrying 1004/1015 or a non-UTF-8 reason;
   ws_close_payload also emitted a non-UTF-8 reason and
   truncated a long reason mid-character.
2. zip: zip_validate_entry_name called "C:/evil.txt" safe
   (a Windows absolute path on extraction), likewise
   reserved device names (CON, dir/nul.txt, com1) and
   components Windows silently strips ("evil.txt ",
   "dir./file").
3. http: http_set_cookie emitted SameSite=None without
   Secure, which browsers reject (RFC 6265bis); "None" now
   always emits Secure.
4. smtp: smtp_validate_address rejected the RFC 5321
   quoted-string local part ("a@b"@example.com) and address
   literals ([127.0.0.1], [IPv6:2001:db8::1]); both parse
   now, and smtp_extract_address is quote-aware.
5. json: no RFC 8785 (JCS) canonical form existed for
   signing interop -- json_canonical is bytewise-keyed with
   this library's number form. json_canonical_jcs /
   _checked added: UTF-16 code-unit key order, ECMAScript
   number form, minimal string escaping.

Plus a stale regex doc line (sharp s full folding, closure18,
had superseded the "never SS" text in std/regex.yev and
docs/std/regex.md; verified (?i)straße matches STRASSE).

Checks: fixes present in source, 118 std units with example
+ doc page each, and a probe program exercising each fix
compiles and prints the exact expected output (yevc in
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


ws = (ROOT / "std/websocket.yev").read_text()
check("ws close 1004 reserved + decode validation",
      "fn ws_close_code_wire_valid" in ws
      and "code != 1004" in ws
      and '"reserved close code"' in ws
      and '"close reason is not valid UTF-8"' in ws)

zip_src = (ROOT / "std/zip.yev").read_text()
check("zip drive/device/trailing-strip names rejected",
      "closure51-b: a Windows drive prefix" in zip_src
      and 'base == "CON"' in zip_src)

http = (ROOT / "std/http.yev").read_text()
check("http SameSite=None forces Secure",
      'secure || same_site == "None"' in http)

smtp = (ROOT / "std/smtp.yev").read_text()
check("smtp quoted local + address literals",
      "fn smtp_ipv4_literal_ok" in smtp
      and "fn smtp_ipv6_literal_ok" in smtp
      and "Quoted-string local part" in smtp)

json_src = (ROOT / "std/json.yev").read_text()
check("json RFC 8785 JCS canonical form",
      "fn json_canonical_jcs" in json_src
      and "fn json_canonical_jcs_checked" in json_src
      and "fn json_jcs_compare_keys" in json_src)

regex_doc = (ROOT / "docs/std/regex.md").read_text()
check("regex sharp-s doc matches full folding",
      'also matches the two letters "ss"/"SS"' in regex_doc)

std = sorted((ROOT / "std").glob("*.yev"))
check("118 std units", len(std) == 118)
check("every unit has example + doc page",
      all((ROOT / "examples/std" / (p.stem + ".yev")).exists()
          and (ROOT / "docs/std" / (p.stem + ".md")).exists()
          for p in std))

PROBE = """
import "{root}/std/websocket.yev";
import "{root}/std/zip.yev";
import "{root}/std/http.yev";
import "{root}/std/smtp.yev";
import "{root}/std/json.yev";
fn b(label: String, v: Bool) -> Unit {{
    println(label + "=" + to_string(v));
}}
fn main() -> Int {{
    b("ws_1004_valid", ws_close_code_valid(1004));
    b("ws_1000_valid", ws_close_code_valid(1000));
    println("ws_payload_1004_len="
        + to_string(ws_close_payload(1004, &"x").len()));
    let f1 = ws_decode_frame(&(byte_string(136)
        + byte_string(2) + byte_string(3)
        + byte_string(236)));
    println("ws_dec_1004=" + to_string(f1.ok)
        + ":" + f1.error);
    let f2 = ws_decode_frame(&(byte_string(136)
        + byte_string(2) + byte_string(3)
        + byte_string(247)));
    println("ws_dec_1015=" + to_string(f2.ok)
        + ":" + f2.error);
    let f3 = ws_decode_frame(&(byte_string(136)
        + byte_string(3) + byte_string(3)
        + byte_string(232) + byte_string(255)));
    println("ws_dec_bad_reason=" + to_string(f3.ok)
        + ":" + f3.error);
    let f4 = ws_decode_frame(&(byte_string(136)
        + byte_string(5) + byte_string(3)
        + byte_string(232) + "bye"));
    println("ws_dec_ok=" + to_string(f4.ok) + ":"
        + to_string(ws_close_code(&f4.payload)) + ":"
        + ws_close_reason(&f4.payload));
    println("ws_payload_bad_utf8_len=" + to_string(
        ws_close_payload(1000, &byte_string(255)).len()));
    var long_reason = "";
    var i = 0;
    while i < 50 {{
        long_reason += "اب";
        i = i + 1;
    }}
    let lp = ws_close_payload(1000, &long_reason);
    println("ws_payload_long=" + to_string(lp.len())
        + " valid=" + to_string(
            utf8_is_valid(&lp.slice(2, lp.len()))));
    b("zip_drive", zip_validate_entry_name(&"C:/evil.txt"));
    b("zip_drive_rel", zip_validate_entry_name(&"c:evil.txt"));
    b("zip_con", zip_validate_entry_name(&"CON"));
    b("zip_nul", zip_validate_entry_name(&"dir/nul.txt"));
    b("zip_com1", zip_validate_entry_name(&"com1"));
    b("zip_console", zip_validate_entry_name(
        &"console.txt"));
    b("zip_com10", zip_validate_entry_name(&"com10.txt"));
    b("zip_trail_space", zip_validate_entry_name(
        &"evil.txt "));
    b("zip_trail_dot", zip_validate_entry_name(
        &"dir./file"));
    b("zip_normal", zip_validate_entry_name(
        &"dir/file.txt"));
    println("cookie_none=" + http_set_cookie(
        &"s", &"v", 3600, &"/", true, false, &"None"));
    println("cookie_lax=" + http_set_cookie(
        &"s", &"v", 3600, &"/", true, false, &"Lax"));
    b("smtp_quoted", smtp_validate_address(
        &"\\"a@b\\"@example.com"));
    b("smtp_quoted_space", smtp_validate_address(
        &"\\"a b.c\\"@example.com"));
    b("smtp_quoted_pair", smtp_validate_address(
        &"\\"a\\\\\\"b\\"@example.com"));
    b("smtp_unclosed", smtp_validate_address(
        &"\\"abc@example.com"));
    b("smtp_mixed", smtp_validate_address(
        &"a.\\"b\\"@example.com"));
    b("smtp_ipv4lit", smtp_validate_address(
        &"user@[127.0.0.1]"));
    b("smtp_ipv4lit_bad", smtp_validate_address(
        &"user@[127.0.0.256]"));
    b("smtp_ipv4lit_lead0", smtp_validate_address(
        &"user@[010.0.0.1]"));
    b("smtp_ipv6lit", smtp_validate_address(
        &"user@[IPv6:2001:db8::1]"));
    b("smtp_ipv6lit_mapped", smtp_validate_address(
        &"user@[ipv6:::ffff:192.0.2.1]"));
    b("smtp_ipv6lit_bad", smtp_validate_address(
        &"user@[IPv6:2001:db8:::1]"));
    b("smtp_ipv6lit_zone", smtp_validate_address(
        &"user@[IPv6:fe80::1%eth0]"));
    println("smtp_extract=" + smtp_extract_address(
        &"Name <\\"a>b\\"@example.com>"));
    println("smtp_path=" + smtp_path(
        &"\\"a@b\\"@[127.0.0.1]"));
    match json_parse(&"{{\\"numbers\\":[333333333.33333329,1E30,4.50,2e-3,0.0000001,1e21,0.000001,-0,100000000000000000000],\\"literals\\":[null,true,false]}}") {{
        Ok(j) => println("jcs=" + json_canonical_jcs(&j)),
        Err(e) => println("jcs=Err:" + e),
    }};
    match json_parse(&"{{\\"\\\\u20ac\\":1,\\"\\\\r\\":2,\\"\\\\ufb33\\":3,\\"1\\":4,\\"\\\\u0080\\":5,\\"\\\\u00f6\\":6,\\"\\\\ud83d\\\\ude00\\":7}}") {{
        Ok(j) => println("jcs_keys="
            + json_canonical_jcs(&j)),
        Err(e) => println("jcs_keys=Err:" + e),
    }};
    match json_parse(
        &"[1e16,5e-324,1.7976931348623157e308,2.5e-10]") {{
        Ok(j) => println("jcs_nums="
            + json_canonical_jcs(&j)),
        Err(e) => println("jcs_nums=Err:" + e),
    }};
    var huge = "1";
    i = 0;
    while i < 400 {{
        huge += "0";
        i = i + 1;
    }}
    match json_bigint(&huge) {{
        Some(j) => {{
            match json_canonical_jcs_checked(&j) {{
                Ok(s) => println("jcs_huge=" + s),
                Err(e) => println("jcs_huge=Err"),
            }};
        }},
        None => println("jcs_huge=None"),
    }};
    return 0;
}}
"""

EXPECTED = [
    "ws_1004_valid=false",
    "ws_1000_valid=true",
    "ws_payload_1004_len=0",
    "ws_dec_1004=false:reserved close code",
    "ws_dec_1015=false:reserved close code",
    "ws_dec_bad_reason=false:close reason is not valid UTF-8",
    "ws_dec_ok=true:1000:bye",
    "ws_payload_bad_utf8_len=0",
    "ws_payload_long=124 valid=true",
    "zip_drive=false",
    "zip_drive_rel=false",
    "zip_con=false",
    "zip_nul=false",
    "zip_com1=false",
    "zip_console=true",
    "zip_com10=true",
    "zip_trail_space=false",
    "zip_trail_dot=false",
    "zip_normal=true",
    "cookie_none=s=v; Max-Age=3600; Path=/; HttpOnly; "
    "Secure; SameSite=None",
    "cookie_lax=s=v; Max-Age=3600; Path=/; HttpOnly; "
    "SameSite=Lax",
    "smtp_quoted=true",
    "smtp_quoted_space=true",
    "smtp_quoted_pair=true",
    "smtp_unclosed=false",
    "smtp_mixed=false",
    "smtp_ipv4lit=true",
    "smtp_ipv4lit_bad=false",
    "smtp_ipv4lit_lead0=false",
    "smtp_ipv6lit=true",
    "smtp_ipv6lit_mapped=true",
    "smtp_ipv6lit_bad=false",
    "smtp_ipv6lit_zone=false",
    'smtp_extract="a>b"@example.com',
    'smtp_path=<"a@b"@[127.0.0.1]>',
    'jcs={"literals":[null,true,false],"numbers":'
    "[333333333.3333333,1e+30,4.5,0.002,1e-7,1e+21,"
    "0.000001,0,100000000000000000000]}",
    'jcs_keys={"\\r":2,"1":4,"\u0080":5,"ö":6,"€":1,'
    '"\U0001f600":7,"דּ":3}',
    "jcs_nums=[10000000000000000,5e-324,"
    "1.7976931348623157e+308,2.5e-10]",
    "jcs_huge=Err",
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
        probe = pathlib.Path(td) / "probe51b.yev"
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
