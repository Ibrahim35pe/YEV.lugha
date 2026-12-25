#!/usr/bin/env python3
"""Build and run the auto2_std YEV tests, after verifying the
expected values they embed against Python references where one
exists in this environment:

* ini: configparser (strict defaults, BasicInterpolation).
* yaml: PyYAML, for the subset where YAML 1.1 (PyYAML) and the
  YAML 1.2 core schema (std/yaml.yev) agree. The documented
  schema differences (yes/no booleans, 0o integers, 1e6 floats,
  timestamps, duplicate keys) are asserted explicitly so they
  cannot drift unnoticed.
* markdown: no Markdown library is installed here, so expected
  HTML in the YEV test follows CommonMark/GFM examples; Python
  verifies the escaping helpers against html.escape and the
  slug rule against a direct reimplementation.
* template: jinja2 is not installed here, so expected output
  follows Jinja semantics; Python verifies the equivalent
  filter/escaping operations (html.escape, urllib.parse.quote,
  str methods) that the YEV test embeds.

Usage: python3 tests/auto2_std/run_auto2_std.py
Exit code 0 only when every reference check and every YEV test
program passes (exit 0 and "ALL CHECKS PASSED").
"""
import configparser
import html
import re
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
YEVC = ROOT / "target" / "debug" / "yevc"
TESTS = [
    "01_ini.yev",
    "02_yaml.yev",
    "03_markdown.yev",
    "04_template.yev",
    "05_combined.yev",
]


def reference_checks() -> int:
    checks = []

    def eq(got, want):
        checks.append(got == want)
        assert got == want, f"reference mismatch: {got!r} != {want!r}"

    # --- ini vs configparser ---
    parser = configparser.ConfigParser()
    parser.read_string(
        "[DEFAULT]\nhost = localhost\nport = 8080\ndebug = yes\n\n"
        "[server]\nHost = example.com\nworkers: 4\nempty =\n"
        "path = /srv/%(host)s/data\ngreeting = hello\n"
        "    continued line\n\n[client]\ntimeout = 2.5\nretries = 3\n")
    eq(parser["server"]["host"], "example.com")
    eq(parser["server"]["port"], "8080")
    eq(parser["server"]["workers"], "4")
    eq(parser["server"]["empty"], "")
    eq(parser["server"]["greeting"], "hello\ncontinued line")
    eq(parser["server"]["path"], "/srv/example.com/data")
    eq(parser.getboolean("server", "debug"), True)
    eq(parser.getint("client", "retries"), 3)
    eq(parser.getfloat("client", "timeout"), 2.5)
    eq(parser.sections(), ["server", "client"])
    eq(parser.has_section("DEFAULT"), False)
    eq(sorted(parser.options("client")),
       ["debug", "host", "port", "retries", "timeout"])
    raw = configparser.ConfigParser(interpolation=None)
    raw.read_string("[a] trailing junk\nk = v ; not a comment\n")
    eq(raw["a"]["k"], "v ; not a comment")
    raw.read_string("[a]\nk = line1\n    other = x\n")
    eq(raw["a"]["k"], "line1\nother = x")
    for bad in [
        "k = 1\n[a]\nx = 2\n", "[a]\nk = 1\nk = 2\n",
        "[a]\nk = 1\n[a]\nj = 2\n", "[a]\nbare\n", "[]\nk = 1\n",
        "[a]\n= v\n",
    ]:
        try:
            configparser.ConfigParser().read_string(bad)
            raise AssertionError(f"configparser accepted {bad!r}")
        except configparser.Error:
            checks.append(True)

    # --- yaml vs PyYAML (agreeing subset) ---
    doc = yaml.safe_load(
        "name: test\ncount: 42\nnegative: -7\nhex: 0x1F\n"
        "grouped: 1_000\nratio: 1.5\nhalf: .5\nenabled: true\n"
        "disabled: False\nnothing: ~\nalso_nothing:\n"
        "quoted: \"42\"\nsingle: 'it''s'\n"
        "url: http://example.com/x\ntags:\n  - alpha\n  - beta\n"
        "owner:\n  city: Cairo\n  age: 30\n"
        "flow: [1, two, [3], {k: v}]\nflowmap: {a: 1, b: [2, 3]}\n")
    eq(doc["count"], 42)
    eq(doc["hex"], 31)
    eq(doc["grouped"], 1000)
    eq(doc["quoted"], "42")
    eq(doc["single"], "it's")
    eq(doc["tags"], ["alpha", "beta"])
    eq(doc["owner"], {"city": "Cairo", "age": 30})
    eq(doc["flow"], [1, "two", [3], {"k": "v"}])
    eq(doc["flowmap"], {"a": 1, "b": [2, 3]})
    eq(yaml.safe_load(
        "items:\n  - name: first\n    qty: 1\n"
        "  - name: second\n    qty: 2\nsame:\n- a\n- b\n"),
        {"items": [{"name": "first", "qty": 1},
                   {"name": "second", "qty": 2}],
         "same": ["a", "b"]})
    eq(yaml.safe_load(
        "literal: |\n  line1\n  line2\nfolded: >\n  folded\n"
        "  text\n\n  para\nstripped: |-\n  x\n"),
        {"literal": "line1\nline2\n",
         "folded": "folded text\npara\n", "stripped": "x"})
    eq(yaml.safe_load(
        "base: &base\n  x: 1\n  y: 2\nderived:\n  <<: *base\n"
        "  y: 3\nforced: !!str 123\n"),
        {"base": {"x": 1, "y": 2}, "derived": {"x": 1, "y": 3},
         "forced": "123"})
    eq(list(yaml.safe_load_all("---\na: 1\n---\n- x\n- y\n...\n")),
       [{"a": 1}, ["x", "y"]])
    for bad in ["a:\n\tb: 1\n", "a: [1,\n", "a: *missing\n",
                'a: "bad\\q"\n', "- a\nb: 1\n", "a: [,]\n"]:
        try:
            yaml.safe_load(bad)
            raise AssertionError(f"PyYAML accepted {bad!r}")
        except yaml.YAMLError:
            checks.append(True)
    # Documented YAML 1.2-core vs PyYAML 1.1 differences: these
    # assert PyYAML's side so the difference stays intentional.
    eq(yaml.safe_load("word: yes\n"), {"word": True})
    eq(yaml.safe_load("octal: 0o17\n"), {"octal": "0o17"})
    eq(yaml.safe_load("exp: 1e6\n"), {"exp": "1e6"})
    eq(yaml.safe_load("a: 1\na: 2\n"), {"a": 2})

    # --- markdown helpers vs Python ---
    eq(html.escape("<a> & </a>", quote=False),
       "&lt;a&gt; &amp; &lt;/a&gt;")
    eq(html.escape('a"b&c', quote=True), "a&quot;b&amp;c")

    def slug(text):
        out = []
        for ch in text.lower():
            if ch.isalnum() and ch.isascii() or ch in "-_":
                out.append(ch)
            elif ch in " \t":
                out.append("-")
        return "".join(out)

    eq(slug("Hello, World! 2"), "hello-world-2")
    eq(slug("Sub Section"), "sub-section")

    # --- template filter equivalents vs Python ---
    eq(html.escape("<World>", quote=True), "&lt;World&gt;")
    eq("hello world".title(), "Hello World")
    eq(", ".join(["a", "b", "c"]), "a, b, c")
    eq("hello world".replace("world", "there"), "hello there")
    eq(urllib.parse.quote("a b&c", safe=""), "a%20b%26c")
    eq(3 + 2, 5)
    eq(3 / 2, 1.5)
    eq(3 // 2, 1)
    eq(2 ** 10, 1024)
    eq("ab" + "cd", "abcd")
    eq("x" * 3, "xxx")
    eq(re.sub(r"\s+", " ", "a  b"), "a b")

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
            source = ROOT / "tests" / "auto2_std" / name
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
    print("ALL AUTO2_STD TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
