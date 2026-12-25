#!/usr/bin/env python3
"""Build and run the auto_std YEV tests, after verifying the
expected values they embed against Python's standard library
(decimal, urllib.parse, fnmatch, tomllib, ElementTree, difflib,
hashlib, math, textwrap, datetime).

Usage: python3 tests/auto_std/run_auto_std.py
Exit code 0 only when every reference check and every YEV test
program passes (exit 0 and "ALL CHECKS PASSED").
"""
import datetime
import difflib
import fnmatch
import hashlib
import math
import subprocess
import sys
import tempfile
import textwrap
import tomllib
import urllib.parse
import xml.etree.ElementTree as ET
from decimal import (
    Decimal,
    ROUND_CEILING,
    ROUND_DOWN,
    ROUND_FLOOR,
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
    ROUND_UP,
    getcontext,
)
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
YEVC = ROOT / "target" / "debug" / "yevc"
TESTS = [
    "01_decimal.yev",
    "02_url_glob.yev",
    "03_toml_xml.yev",
    "04_diff.yev",
    "05_deepened.yev",
]


def reference_checks() -> int:
    checks = []

    def eq(got, want):
        checks.append(got == want)
        assert got == want, f"reference mismatch: {got!r} != {want!r}"

    # decimal (YEV add/sub/mul are exact; Python is given enough
    # context precision here to match, except where noted).
    getcontext().prec = 50
    eq(str(Decimal("1.20") + Decimal("1.3")), "2.50")
    eq(str(Decimal("1.20") * Decimal("3")), "3.60")
    eq(str(Decimal("123456789123456789") * Decimal("987654321")),
       "121932631234567900112635269")
    eq(str(Decimal("2.5").quantize(Decimal("1"), ROUND_HALF_EVEN)), "2")
    eq(str(Decimal("3.5").quantize(Decimal("1"), ROUND_HALF_EVEN)), "4")
    eq(str(Decimal("-2.5").quantize(Decimal("1"), ROUND_FLOOR)), "-3")
    eq(str(Decimal("-2.5").quantize(Decimal("1"), ROUND_CEILING)), "-2")
    eq(str(Decimal("-2.5").quantize(Decimal("1"), ROUND_DOWN)), "-2")
    eq(str(Decimal("-2.5").quantize(Decimal("1"), ROUND_UP)), "-3")
    eq(str(Decimal("0.05").quantize(Decimal("0.1"), ROUND_HALF_EVEN)), "0.0")
    eq(str(Decimal("0.05").quantize(Decimal("0.1"), ROUND_HALF_UP)), "0.1")
    getcontext().prec = 10
    eq(str(Decimal(1) / Decimal(3)), "0.3333333333")
    eq(str(Decimal(2) / Decimal(3)), "0.6666666667")
    eq(str(Decimal(355) / Decimal(113)), "3.141592920")
    getcontext().prec = 2
    eq(str(Decimal(999) / Decimal(1000)), "1.0")
    getcontext().prec = 28
    eq(str(Decimal(10) % Decimal(3)), "1")
    eq(str(Decimal(-10) % Decimal(3)), "-1")
    eq(str(Decimal("10.5") % Decimal(3)), "1.5")
    eq(str(Decimal(2) ** -3), "0.125")
    getcontext().prec = 15
    eq(str(Decimal(2).sqrt()), "1.41421356237310")
    getcontext().prec = 10
    eq(str(Decimal("1.44").sqrt()), "1.2")

    # url resolution: RFC 3986 5.4 examples via urllib (strict
    # same-scheme handling differs; not exercised here).
    base = "http://a/b/c/d;p?q"
    for ref, want in [
        ("g", "http://a/b/c/g"), ("./g", "http://a/b/c/g"),
        ("g/", "http://a/b/c/g/"), ("/g", "http://a/g"),
        ("//g", "http://g"), ("?y", "http://a/b/c/d;p?y"),
        ("#s", "http://a/b/c/d;p?q#s"), (";x", "http://a/b/c/;x"),
        ("", "http://a/b/c/d;p?q"), (".", "http://a/b/c/"),
        ("..", "http://a/b/"), ("../g", "http://a/b/g"),
        ("../../../g", "http://a/g"), ("/./g", "http://a/g"),
        ("/../g", "http://a/g"), ("g.", "http://a/b/c/g."),
        ("./../g", "http://a/b/g"), ("g/./h", "http://a/b/c/g/h"),
        ("g/../h", "http://a/b/c/h"),
        ("g;x=1/../y", "http://a/b/c/y"),
        ("g?y/./x", "http://a/b/c/g?y/./x"),
    ]:
        eq(urllib.parse.urljoin(base, ref), want)
    eq(urllib.parse.quote("a b/c~d", safe=""), "a%20b%2Fc~d")
    eq(urllib.parse.quote_plus("a b+c"), "a+b%2Bc")
    eq(urllib.parse.parse_qsl("a=1&b&c=&a=2", keep_blank_values=True),
       [("a", "1"), ("b", ""), ("c", ""), ("a", "2")])

    # glob: fnmatchcase.
    for pattern, name, want in [
        ("*.txt", "a/b.txt", True), ("*", "", True),
        ("a?c", "abc", True), ("a?c", "ac", False),
        ("[a-c]x", "bx", True), ("[!a-c]x", "dx", True),
        ("[[]", "[", True), ("[]a]", "]", True),
        ("[a-]", "-", True), ("[abc", "[abc", True),
        ("*.TXT", "a.txt", False),
    ]:
        eq(fnmatch.fnmatchcase(name, pattern), want)

    # toml: the document the YEV test parses.
    doc = tomllib.loads(
        'title = "TOML Example"\ncount = 1_000\nhex = 0xDEADBEEF\n'
        "oct = 0o17\nbin = 0b1010\nratio = 3.14\nexp = 1e6\n"
        "enabled = true\nwhen = 1979-05-27T07:32:00Z\n"
        "day = 1979-05-27\nclock = 07:32:00.5\n"
        'tags = ["a", "b",]\nmatrix = [[1, 2], [3]]\n'
        "point = {x = 1, y = 2}\n[owner]\nname = \"Tom\"\nage = 42\n"
        '[owner.address]\ncity = "Cairo"\n[[items]]\nname = "first"\n'
        '[[items]]\nname = "second"\n[items.meta]\nk = true\n')
    eq(doc["count"], 1000)
    eq(doc["hex"], 3735928559)
    eq(doc["owner"]["address"]["city"], "Cairo")
    eq(doc["items"][0]["name"], "first")
    eq(doc["items"][1]["meta"]["k"], True)
    eq(str(doc["when"]), "1979-05-27 07:32:00+00:00")
    for bad in [
        "a = 1\na = 2\n", "[a]\nb = 1\n[a]\nc = 2\n",
        "a.b = 1\n[a]\nc = 2\n", "a = {b = 1}\na.c = 2\n",
        "a = []\n[[a]]\nb = 1\n", "a = 0123\n", "a = 1__2\n",
        "a = hello\n", "a = 2023-02-29\n", "a = 24:00:00\n",
        "a = {b = 1,}\n", "a = {b = 1,\nc = 2}\n",
        'a = "x\n', 'a = "\\q"\n', "a = [1 2]\n",
    ]:
        try:
            tomllib.loads(bad)
            raise AssertionError(f"tomllib accepted invalid doc: {bad!r}")
        except tomllib.TOMLDecodeError:
            checks.append(True)

    # xml: ElementTree structure/text/attrs for the same document.
    root = ET.fromstring(
        '<root a="1&amp;2" b=\'x\'>hi <b>bold</b> tail'
        "<![CDATA[<raw>&]]><!-- note --><?pi data?>"
        "<empty/></root>")
    eq(root.attrib, {"a": "1&2", "b": "x"})
    eq("".join(root.itertext()), "hi bold tail<raw>&")
    eq([child.tag for child in root], ["b", "empty"])
    for bad in [
        "<a><b></a>", "<a>", "<a/><b/>", "hello<a/>",
        '<a b="1" b="2"/>', "<a b=1/>", '<a b="<"/>',
        "<a>&xxe;</a>", "<a><!-- x -- y --></a>", "<a>]]></a>",
        "<a>&#0;</a>", "", "<1a/>",
    ]:
        try:
            ET.fromstring(bad)
            raise AssertionError(f"ElementTree accepted invalid xml: {bad!r}")
        except ET.ParseError:
            checks.append(True)

    # diff: difflib unified format for the embedded cases.
    eq("".join(difflib.unified_diff(
        ["a\n", "b\n", "c\n"], ["a\n", "x\n", "c\n"], "a", "b", n=1)),
        "--- a\n+++ b\n@@ -1,3 +1,3 @@\n a\n-b\n+x\n c\n")
    eq("".join(difflib.unified_diff(
        ["a\n", "b\n", "c\n"], ["new\n", "a\n", "b\n", "c\n"],
        "a", "b", n=3)),
        "--- a\n+++ b\n@@ -1,3 +1,4 @@\n+new\n a\n b\n c\n")

    # deepened units.
    eq(math.sin(1.0), 0.8414709848078965)
    eq(math.cos(1.0), 0.5403023058681398)
    eq(math.tan(0.5), 0.5463024898437905)
    eq(math.atan(2.0), 1.1071487177940904)
    eq(math.sinh(1.0), 1.1752011936438014)
    eq(math.tanh(0.5), 0.46211715726000974)
    eq(hashlib.pbkdf2_hmac("sha256", b"password", b"salt", 1, 32).hex(),
       "120fb6cffcf8b32c43e7225256c4f837a86548c92ccc35480805987cb70be17b")
    eq(hashlib.pbkdf2_hmac("sha256", b"password", b"salt", 2, 32).hex(),
       "ae4d0c95af6b46d32d0adff928f06dd02a303f8ef3c251dfd6e2d85a95474c43")
    eq("a\tb".expandtabs(4), "a   b")
    eq("abcd\te".expandtabs(4), "abcd    e")
    eq(textwrap.dedent("  a\n    b\n\n  c\n"), "a\n  b\n\nc\n")
    eq(textwrap.wrap("the quick brown fox jumps over", width=10,
                     break_long_words=False, break_on_hyphens=False),
       ["the quick", "brown fox", "jumps over"])
    eq(datetime.date(1970, 1, 1).toordinal(), 719163)
    eq(datetime.date(2026, 12, 25).toordinal(), 739975)
    eq(datetime.date(2015, 12, 28).isocalendar()[1], 53)
    eq(datetime.date(2016, 12, 28).isocalendar()[1], 52)
    eq(datetime.date(2026, 12, 28).isocalendar()[1], 53)
    return len(checks)


def main() -> int:
    if not YEVC.exists():
        print(f"yevc not built: {YEVC} (run cargo build first)")
        return 2
    refs = reference_checks()
    print(f"python reference checks: {refs} passed")
    total_passed = 0
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        for name in TESTS:
            source = ROOT / "tests" / "auto_std" / name
            binary = Path(tmp) / name.replace(".yev", "")
            build = subprocess.run(
                [str(YEVC), "build", str(source), "-o", str(binary)],
                capture_output=True, text=True, timeout=180)
            if build.returncode != 0:
                print(f"{name}: BUILD FAILED\n{build.stdout}{build.stderr}")
                failures += 1
                continue
            proc = subprocess.run([str(binary)], capture_output=True,
                                  text=True, timeout=120)
            ok = proc.returncode == 0 and "ALL CHECKS PASSED" in proc.stdout
            summary = [ln for ln in proc.stdout.splitlines()
                       if "passed=" in ln]
            print(f"{name}: {summary[0] if summary else proc.stdout.strip()}"
                  f" exit={proc.returncode}")
            if not ok:
                print(proc.stdout)
                print(proc.stderr)
                failures += 1
            elif summary:
                total_passed += int(
                    summary[0].split("passed=")[1].split()[0])
    print(f"total YEV checks passed: {total_passed}")
    if failures:
        print(f"FAILURES: {failures}")
        return 1
    print("ALL AUTO_STD TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
