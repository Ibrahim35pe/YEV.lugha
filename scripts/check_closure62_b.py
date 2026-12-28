#!/usr/bin/env python3
"""Closure62-b: audit of std/http, std/net, std/regex only.

Differential oracles: Python ipaddress/re, RFC 9110
(qvalue, field values, tchar, entity-tag), RFC 6265bis
(SameSite), RFC 3986 dec-octet. Every defect was run
and verified before fixing. Additions only, no new
units (still 118):

1. net_ip_class trapped (slice out of bounds) on short
   IPv6 literals reaching the documentation test
   (2001::1, fe90::1); link-local was the literal
   prefix "fe80", not fe80::/10; IPv4-mapped addresses
   classified "public" (::ffff:127.0.0.1 passed a
   no-private policy); 0.0.0.0/8 and 198.18.0.0/15
   were "public".
2. net_ipv4_octets accepted 999.1.1.1 and leading
   zeros, and trapped on Int overflow for a long
   digit run.
3. http qvalues were not the RFC 9110 grammar:
   q=1.5/q=1abc read as 1, q=0.1234 truncated to 123.
   http_accept_quality never matched a wanted type
   carrying parameters, split entries/parameters on
   commas/semicolons inside quoted strings, and
   ignored "q = 0.5" (BWS around "=").
4. http_etag_matches matched unquoted tags, and "*"
   matched an empty etag.
5. http_headers_valid accepted NUL, other controls,
   DEL and bare CR inside field values.
6. http_set_cookie silently omitted SameSite for
   non-canonical case ("lax").
7. http_response_with_headers dropped valid tchar
   header names outside [A-Za-z0-9_-] (X-Custom.Header).
8. regex byte mode folded a negated class after
   negation, so (?i)[^a] matched "A" (the Unicode
   and mixed engines were already correct).

Checks: fix markers, 118 units, Python oracles, and
one probe per unit asserting each fix. yevc from
YEV_YEVC, target/, ../yev/target/, /tmp/yev62b-target/
or PATH; static checks still run without it.
"""
import ipaddress
import os
import pathlib
import re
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


for unit in ("http", "net", "regex"):
    check("closure62-b fix in " + unit,
          "closure62-b" in (ROOT / "std" / (unit + ".yev"))
          .read_text())
check("118 std units",
      len(list((ROOT / "std").glob("*.yev"))) == 118)

# Oracles.
check("oracle mapped/link-local",
      ipaddress.ip_address("::ffff:127.0.0.1").ipv4_mapped
      == ipaddress.ip_address("127.0.0.1")
      and ipaddress.ip_address("fe90::1").is_link_local
      and ipaddress.ip_address("febf::1").is_link_local
      and not ipaddress.ip_address("fec0::1").is_link_local
      and not ipaddress.ip_address("0.1.2.3").is_global
      and not ipaddress.ip_address("198.18.0.1").is_global)
qvalue = re.compile(r"^(0(\.\d{0,3})?|1(\.0{0,3})?)$")
check("oracle qvalue grammar",
      all(qvalue.match(s) for s in
          ("0", "0.5", "0.", "1", "1.000"))
      and not any(qvalue.match(s) for s in
                  ("1.5", "1.001", "0.1234", "1abc", "00.5")))
check("oracle bytes negated ci class",
      re.search(rb"(?i)[^a]", b"A") is None
      and re.search(rb"(?i)[^a]", b"b") is not None)
check("oracle dec-octet",
      all(0 <= int(p) <= 255 and str(int(p)) == p
          for p in "192.168.0.1".split("."))
      and not all(0 <= int(p) <= 255
                  for p in "999.1.1.1".split(".")))

PROBES = {
    "http": r'''
import "{root}/std/http.yev";
fn main() -> Int {
    println("q bad=" + to_string(http_parse_qvalue(&"1.5"))
        + "," + to_string(http_parse_qvalue(&"0.1234"))
        + " good=" + to_string(http_parse_qvalue(&"0.85"))
        + "," + to_string(http_parse_qvalue(&"1.000")));
    println("accept param=" + to_string(http_accept_quality(
            &"text/html", &"text/html; charset=utf-8"))
        + " qspace=" + to_string(http_accept_quality(
            &"text/html; q = 0.5", &"text/html"))
        + " quoted=" + to_string(http_accept_quality(
            &"text/html;foo=\"a,b\";q=0.5, */*;q=0.1",
            &"text/html"))
        + " badq=" + to_string(http_accept_quality(
            &"text/html;q=1.5", &"text/html")));
    println("etag unquoted=" + to_string(
            http_etag_matches(&"abc", &"abc"))
        + " star_empty=" + to_string(
            http_etag_matches(&"*", &""))
        + " weak=" + to_string(http_etag_matches(
            &"W/\"v1\", \"v2\"", &"\"v1\"")));
    println("headers nul=" + to_string(http_headers_valid(
            &"GET / HTTP/1.1\r\nX-A: a\u{0}b\r\n\r\n"))
        + " barecr=" + to_string(http_headers_valid(
            &"GET / HTTP/1.1\r\nX-A: a\rb\r\n\r\n"))
        + " arabic=" + to_string(http_headers_valid(
            &"GET / HTTP/1.1\r\nX-A: مرحبا\r\n\r\n")));
    println("cookie=" + http_set_cookie(
        &"sid", &"v", 60, &"/", true, false, &"lax"));
    let extra: List<(String, String)> =
        [("X-Custom.Header", "v")];
    let resp = http_response_with_headers(
        200, &"text/plain", &extra, &"hi");
    println("resp_header="
        + http_header_value(&resp, &"X-Custom.Header"));
    return 0;
}
''',
    "net": r'''
import "{root}/std/net.yev";
fn main() -> Int {
    println("class mapped=" + net_ip_class(&"::ffff:127.0.0.1")
        + "," + net_ip_class(&"::ffff:10.0.0.1")
        + "," + net_ip_class(&"::ffff:8.8.8.8")
        + " link=" + net_ip_class(&"fe90::1")
        + "," + net_ip_class(&"febf::1")
        + "," + net_ip_class(&"fec0::1"));
    println("class short=" + net_ip_class(&"2001::1")
        + " doc=" + net_ip_class(&"2001:db8::1")
        + " zero=" + net_ip_class(&"0.1.2.3")
        + " bench=" + net_ip_class(&"198.18.0.1")
        + " pub=" + net_ip_class(&"8.8.8.8"));
    let good = net_ipv4_octets(&"192.168.0.1");
    println("octets good=" + to_string(good.len())
        + "," + to_string(good[0] + good[3])
        + " bad=" + to_string(
            net_ipv4_octets(&"999.1.1.1").len())
        + "," + to_string(net_ipv4_octets(&"01.2.3.4").len())
        + "," + to_string(net_ipv4_octets(
            &"99999999999999999999999.1.1.1").len()));
    let verdict = net_check_policy(&"::ffff:127.0.0.1", 80,
        &net_policy_no_private());
    println("policy mapped_loopback_denied="
        + to_string(verdict.code != 0));
    return 0;
}
''',
    "regex": r'''
import "{root}/std/regex.yev";
fn bytes_m(pat: &String, text: &String) -> String {
    match regex_bytes_compile(pat) {
        Some(re) => {
            match regex_bytes_search(&re, text) {
                Some(s) => {
                    let (a, b) = s;
                    return to_string(a) + "-" + to_string(b);
                },
                None => { return "NONE"; }
            };
        },
        None => { return "INVALID"; }
    };
}
fn main() -> Int {
    println("bytes neg_ci A=" + bytes_m(&"(?i)[^a]", &"A")
        + " b=" + bytes_m(&"(?i)[^a]", &"b")
        + " range=" + bytes_m(&"(?i)[^a-z]", &"A")
        + " pos=" + bytes_m(&"(?i)[a]", &"A"));
    println("unicode neg_ci="
        + to_string(regex_match_str(&"(?i)[^a]", &"A"))
        + " arabic=" + to_string(regex_match_str(
            &"^\\p{Arabic}+$", &"مرحبا")));
    return 0;
}
''',
}

EXPECTED = {
    "http": [
        "q bad=0,0 good=850,1000",
        "accept param=1000 qspace=500 quoted=500 badq=0",
        "etag unquoted=false star_empty=false weak=true",
        "headers nul=false barecr=false arabic=true",
        "cookie=sid=v; Max-Age=60; Path=/; HttpOnly; "
        "SameSite=Lax",
        "resp_header=v",
    ],
    "net": [
        "class mapped=loopback,private,public "
        "link=link_local,link_local,public",
        "class short=public doc=documentation "
        "zero=reserved bench=reserved pub=public",
        "octets good=4,193 bad=0,0,0",
        "policy mapped_loopback_denied=true",
    ],
    "regex": [
        "bytes neg_ci A=NONE b=0-1 range=NONE pos=0-1",
        "unicode neg_ci=false arabic=true",
    ],
}

yevc = os.environ.get("YEV_YEVC")
if not yevc:
    for cand in (ROOT / "target/release/yevc",
                 ROOT / "target/debug/yevc",
                 ROOT.parent / "yev/target/release/yevc",
                 pathlib.Path("/tmp/yev62b-target/release/yevc")):
        if cand.exists() and os.access(cand, os.X_OK):
            yevc = str(cand)
            break
if not yevc:
    yevc = shutil.which("yevc")

if not yevc:
    print("skip - no yevc binary found for probe run")
else:
    with tempfile.TemporaryDirectory() as td:
        for unit, probe_src in PROBES.items():
            probe = pathlib.Path(td) / ("probe62b_%s.yev" % unit)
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
