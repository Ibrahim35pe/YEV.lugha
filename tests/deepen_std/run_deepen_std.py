#!/usr/bin/env python3
"""Build and run the deepen_std YEV tests, after verifying the
expected values they embed against Python's standard library
(the external reference for math/text/json/csv/encoding/hash/
datetime/regex semantics).

Usage: python3 tests/deepen_std/run_deepen_std.py [--repeat N]
Exit code 0 only when every reference check and every YEV test
program passes (exit 0 and "ALL CHECKS PASSED").
"""
import base64
import codecs
import datetime
import hashlib
import hmac
import ipaddress
import json
import math
import re
import subprocess
import sys
import tempfile
import urllib.parse
import uuid
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
YEVC = ROOT / "target" / "debug" / "yevc"
TESTS = [
    "01_math_text.yev",
    "02_collections_sort.yev",
    "03_json_csv_encoding_hash.yev",
    "04_datetime_random_regex.yev",
    "05_concurrent.yev",
    "06_validation_contracts_testkit.yev",
]


def reference_checks() -> int:
    """Assert the constants embedded in the .yev tests match the
    reference implementation. Returns the number of checks."""
    checks = []

    def eq(got, want):
        checks.append(got == want)
        assert got == want, f"reference mismatch: {got!r} != {want!r}"

    # math
    eq(-7 // 2, -4)
    eq(-7 % 2, 1)
    eq(7 % -2, -1)
    eq(math.isqrt(9223372036854775807), 3037000499)
    eq(math.comb(60, 30), 118264581564861424)
    eq(math.perm(20, 10), 670442572800)
    eq(pow(4, 13, 497), 445)
    eq(pow(-4, 13, 497), 52)
    eq(pow(123456789, 1000000007, 9223372036854775807), 6078319283039599142)
    eq(pow(3, -1, 11), 4)
    eq(pow(-3, -1, 11), 7)
    eq(round(2.5), 2)
    eq(round(3.5), 4)
    eq(round(-2.5), -2)
    eq(math.hypot(3, 4), 5.0)
    assert abs(math.log(10) - 2.302585092994046) < 1e-15
    checks.append(True)
    assert abs(math.log(1e-10) - -23.025850929940457) < 1e-12
    checks.append(True)

    # text
    eq("aabaa".rfind("aa"), 3)
    eq("aaaa".count("aa"), 2)
    eq("abc".count(""), 4)
    eq("a\r\nb\rc\n".splitlines(), ["a", "b", "c"])
    eq("they're bill".title(), "They'Re Bill")
    eq("ab".center(5), "  ab ")
    eq("ab".center(6), "  ab  ")
    eq("abc1".islower(), True)
    eq("123".islower(), False)
    eq(int("zz", 36), 1295)
    eq(format(-255, "x"), "-ff")

    # json / csv shapes used in the tests
    eq(json.dumps({"a": [1, 2], "b": {}}, indent=2),
       '{\n  "a": [\n    1,\n    2\n  ],\n  "b": {}\n}')
    eq(json.dumps({"b": 1, "a": {"d": 4, "c": 3}}, sort_keys=True,
                  separators=(",", ":")),
       '{"a":{"c":3,"d":4},"b":1}')

    # encoding
    eq(base64.urlsafe_b64encode(bytes([251, 255])), b"-_8=")
    eq(base64.b64encode(b"f"), b"Zg==")
    for raw, coded in [(b"", b""), (b"f", b"MY======"),
                       (b"fo", b"MZXQ===="), (b"foo", b"MZXW6==="),
                       (b"foob", b"MZXW6YQ="), (b"fooba", b"MZXW6YTB"),
                       (b"foobar", b"MZXW6YTBOI======")]:
        eq(base64.b32encode(raw), coded)
    eq("héllo".encode().decode(), "héllo")
    eq([ord(ch) for ch in "aé😀"], [97, 233, 128512])
    # form encoding: YEV follows WHATWG (~ -> %7E, * literal);
    # Python quote_plus keeps ~ literal -- a documented difference,
    # so only the shared part is asserted here.
    eq(urllib.parse.quote_plus("a b+c"), "a+b%2Bc")
    eq(codecs.encode("Hello, World!", "rot13"), "Uryyb, Jbeyq!")

    # hash
    eq(hashlib.sha1(b"abc").hexdigest(),
       "a9993e364706816aba3e25717850c26c9cd0d89d")
    eq(hashlib.sha1(b"").hexdigest(),
       "da39a3ee5e6b4b0d3255bfef95601890afd80709")
    eq(hashlib.sha1(
        b"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq"
    ).hexdigest(), "84983e441c3bd26ebaae4aa1f95129e5e54670f1")
    eq(hmac.new(bytes([11]) * 20, b"Hi There", hashlib.sha256).hexdigest(),
       "b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7")
    eq(hmac.new(b"Jefe", b"what do ya want for nothing?",
                hashlib.sha256).hexdigest(),
       "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843")
    eq(zlib.adler32(b"Wikipedia"), 300286872)
    eq(zlib.crc32(b"123456789"), 3421780262)
    eq(hashlib.sha256(b"abc").hexdigest(),
       "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")

    def fnv1a64(data: bytes) -> str:
        h = 14695981039346656037
        for byte in data:
            h = ((h ^ byte) * 1099511628211) % 2**64
        return format(h, "016x")

    eq(fnv1a64(b""), "cbf29ce484222325")
    eq(fnv1a64(b"a"), "af63dc4c8601ec8c")
    eq(fnv1a64(b"foobar"), "85944171f73967e8")

    # datetime
    eq(tuple(datetime.date(2021, 1, 1).isocalendar()), (2020, 53, 5))
    eq(tuple(datetime.date(2019, 12, 30).isocalendar()), (2020, 1, 1))
    eq(tuple(datetime.date(2026, 12, 25).isocalendar()), (2026, 52, 5))
    eq(tuple(datetime.date(2023, 1, 1).isocalendar()), (2022, 52, 7))
    eq(datetime.date(2026, 12, 25).strftime("%a"), "Fri")
    eq((datetime.date(2025, 1, 1) - datetime.date(2024, 1, 1)).days, 366)

    # regex
    eq(re.split(",", ",a,,b,"), ["", "a", "", "b", ""])
    eq(re.split("x*", "axbxc"), ["", "a", "", "b", "", "c", ""])
    eq(re.findall(r"[0-9]+", "a1 b22"), ["1", "22"])
    eq(re.escape("a.b*c"), r"a\.b\*c")

    # validation
    eq(int(ipaddress.IPv4Address("1.2.3.4")), 16909060)
    eq(ipaddress.IPv4Address("172.31.0.1").is_private, True)
    eq(ipaddress.IPv4Address("172.32.0.1").is_private, False)
    eq(uuid.UUID("550e8400-e29b-41d4-a716-446655440000").version, 4)
    return len(checks)


def main() -> int:
    repeat = 1
    if "--repeat" in sys.argv:
        repeat = int(sys.argv[sys.argv.index("--repeat") + 1])
    if not YEVC.exists():
        print(f"yevc not built: {YEVC} (run cargo build first)")
        return 2
    refs = reference_checks()
    print(f"python reference checks: {refs} passed")
    total_passed = 0
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        for name in TESTS:
            source = ROOT / "tests" / "deepen_std" / name
            binary = Path(tmp) / name.replace(".yev", "")
            build = subprocess.run(
                [str(YEVC), "build", str(source), "-o", str(binary)],
                capture_output=True, text=True, timeout=120)
            if build.returncode != 0:
                print(f"{name}: BUILD FAILED\n{build.stdout}{build.stderr}")
                failures += 1
                continue
            runs = repeat if name == "05_concurrent.yev" else 1
            for run in range(runs):
                proc = subprocess.run([str(binary)], capture_output=True,
                                      text=True, timeout=60)
                ok = proc.returncode == 0 and "ALL CHECKS PASSED" in proc.stdout
                summary = [ln for ln in proc.stdout.splitlines()
                           if "passed=" in ln]
                print(f"{name} run {run + 1}/{runs}: "
                      f"{summary[0] if summary else proc.stdout.strip()}"
                      f" exit={proc.returncode}")
                if not ok:
                    print(proc.stdout)
                    print(proc.stderr)
                    failures += 1
                elif summary and run == 0:
                    total_passed += int(
                        summary[0].split("passed=")[1].split()[0])
    print(f"total YEV checks passed (first run of each): {total_passed}")
    if failures:
        print(f"FAILURES: {failures}")
        return 1
    print("ALL DEEPEN_STD TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
