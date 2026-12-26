#!/usr/bin/env python3
"""Deepen wave 9, track 5: std core remaining units audit check.

Audits math / encoding / csv / hash / random / decimal / url /
toml / xml / ini against competitor-parity criteria (Python /
Rust / Go developer expectations), probing edge cases and
verifying REF values against independent Python references:
math/decimal/statistics, base64/codecs, csv, hashlib/hmac,
urllib.parse + idna, tomllib, xml.etree, configparser.
"""
import base64
import binascii
import configparser
import csv
import hashlib
import hmac as hmac_mod
import io
import math
import os
import random
import struct
import subprocess
import sys
import tempfile
import tomllib
import zlib
import xml.etree.ElementTree as ET
from decimal import (Decimal, getcontext, localcontext, ROUND_HALF_EVEN,
                     ROUND_HALF_UP, ROUND_HALF_DOWN, ROUND_DOWN,
                     ROUND_UP, ROUND_FLOOR, ROUND_CEILING,
                     ROUND_05UP)
from pathlib import Path
from urllib.parse import urlparse, urljoin, parse_qsl

getcontext().prec = 300
ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = ROOT / "target" / "debug" / "yevc"
REF_COUNT = [0]
rng = random.Random(20261225)


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-6000:])
        print(r.stderr[-6000:])
        sys.exit(1)
    return r.stdout


def exact(name, got, want):
    REF_COUNT[0] += 1
    if got != want:
        print(f"REF MISMATCH {name}: yev={got!r} reference={want!r}")
        sys.exit(1)


def ulp_diff(a, b):
    if math.isnan(a) and math.isnan(b):
        return 0
    if a == b:
        return 0
    if math.isinf(a) or math.isinf(b):
        return 10 ** 9
    ia = struct.unpack("<q", struct.pack("<d", a))[0]
    ib = struct.unpack("<q", struct.pack("<d", b))[0]
    if ia < 0:
        ia = -(ia & 0x7FFFFFFFFFFFFFFF)
    if ib < 0:
        ib = -(ib & 0x7FFFFFFFFFFFFFFF)
    return abs(ia - ib)


def close_float(name, got_text, want, max_ulp):
    REF_COUNT[0] += 1
    got = float(got_text)
    d = ulp_diff(got, want)
    if d > max_ulp and abs(got - want) > max_ulp * 1e-16 * max(1.0, abs(want)):
        print(f"REF MISMATCH {name}: yev={got!r} reference={want!r} "
              f"ulp={d} allowed={max_ulp}")
        sys.exit(1)


def parse_refs(out):
    refs = {}
    for line in out.split("\n"):
        if line.startswith("REF "):
            key, _, value = line[4:].partition("=")
            refs[key] = value
    return refs


def yev_str(s):
    out = []
    for ch in s:
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append("\\u{%x}" % ord(ch))
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def yev_float(x):
    if math.isnan(x):
        return "(0.0 / 0.0)"
    if math.isinf(x):
        return "(1.0 / 0.0)" if x > 0 else "(0.0 - 1.0 / 0.0)"
    return repr(x)


def yev_int(n):
    if n == -9223372036854775808:
        return "(0 - 9223372036854775807 - 1)"
    if n < 0:
        return f"(0 - {-n})"
    return str(n)


def unescape(s):
    out = []
    i = 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s):
            nxt = s[i + 1]
            out.append({"n": "\n", "r": "\r", "\\": "\\"}.get(nxt, nxt))
            i += 2
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


# ---------------- generated cases ----------------
MATH_FLOAT_FNS = [
    ("sin_float", math.sin, 4), ("cos_float", math.cos, 4),
    ("tan_float", math.tan, 8), ("atan_float", math.atan, 4),
    ("asin_float", math.asin, 4), ("acos_float", math.acos, 4),
    ("sinh_float", math.sinh, 8), ("cosh_float", math.cosh, 8),
    ("tanh_float", math.tanh, 4), ("exp_float", math.exp, 4),
    ("expm1_float", math.expm1, 4), ("ln_float", math.log, 4),
    ("log2_float", math.log2, 4), ("log10_float", math.log10, 4),
    ("log1p_float", math.log1p, 4), ("sqrt_float", math.sqrt, 2),
    ("cbrt_float", math.cbrt, 4), ("gamma_float", math.gamma, 2048),
    ("lgamma_float", math.lgamma, 64), ("erf_float", math.erf, 64),
    ("erfc_float", math.erfc, 256),
]
MATH_XS = [0.0, 0.1, 0.5, 1.0, 1.5, 2.0, 3.7, 10.0, 100.0,
           1e6, 1e8, 1e12, 1e15, 123456.789]
MATH_NEG_XS = [-0.1, -0.5, -1.0, -2.5, -10.0, -100.0, -1e6]
POWF_CASES = [(2.0, 0.5), (2.0, 10.0), (-2.0, 3.0), (-2.0, 2.0),
              (0.5, -2.0), (10.0, -3.0), (1.5, 2.5), (0.0, -1.0),
              (0.0, 0.0), (1.0, float("nan")), (-8.0, 1 / 3),
              (1e308, 2.0), (1e-308, 2.0)]
FMOD_CASES = [(7.5, 2.0), (-7.5, 2.0), (7.5, -2.0), (5.0, 3.0),
              (1e308, 3.0), (0.3, 0.1), (5.5, 2.75)]
DEC_TEXTS = ["0", "1.20", "-999.999", "123456789123456789",
             "0.000001", "1E+10", "5e-324", "2.5", "-2.5", "0.00",
             "9999999999999999999999999999", "3.14159265358979"]
DEC_PAIRS = [("1.20", "1.3"), ("0.1", "0.2"), ("999", "1"),
             ("-5.5", "2.25"), ("123456789", "987654321"),
             ("1", "3"), ("22", "7"), ("-7", "3"), ("7", "-3"),
             ("100", "0.01"), ("0.00", "5.0")]
DEC_MODES = [(0, ROUND_HALF_EVEN), (1, ROUND_HALF_UP),
             (2, ROUND_DOWN), (3, ROUND_UP), (4, ROUND_FLOOR),
             (5, ROUND_CEILING), (6, ROUND_HALF_DOWN),
             (7, ROUND_05UP)]
ENC_BYTES = [b"", b"f", b"fo", b"foo", b"foob", b"fooba", b"foobar",
             bytes(range(256)), "سلام".encode(),
             bytes(rng.randrange(256) for _ in range(100))]
ENC_BAD_B64 = ["Zh==", "Zg=", "Zg===", "====", "Z===", "Zm9v!",
               "Zm9v YmFy", "Zm9vYg", "AB=C"]
CSV_DOCS = ["a,b,c\n1,2,3\n", 'a,"b,c","d""e"\n"x\ny",,z',
            "a;b;c\n", "\ufeffa,b\r\n1,2\r\n", "single",
            "a,,c\n,,\n", '"quoted"', "a,b\n\"multi\nline\",2\n"]
CSV_BAD = ['a,"unterminated', 'a,b"c', 'a,"b"x', '"a" "b"']
HASH_MSGS = ["", "abc", "a" * 55, "a" * 56, "a" * 64, "a" * 119,
             "a" * 120, "سلام", "x" * 1000]
URLS = ["http://user:pass@example.com:8080/a/b?x=1&y=2#frag",
        "https://EXAMPLE.com/%7euser/", "ftp://ftp.example.com/resource.txt",
        "mailto:someone@example.com", "http://[::1]:8080/x",
        "http://[2001:db8::ffff:192.0.2.1]/",
        "http://[fe80::1%25eth0]/", "/relative/path?query",
        "../up", "a/b:c", "http://@example.com/",
        "http://example.com:080/"]
URL_BAD = ["http://example.com/<x>", "http://[1:2:3:4:5:6:7:8:9]/",
           "http://[12345::]/", "http://[::ffff:999.1.1.1]/",
           "http://exa mple.com/", "http://example.com:99999/",
           "http://example.com/%zz", "1http://example.com/",
           "http://example.com/{x}", "http://example.com/\\path"]
RESOLVE_BASE = "http://a/b/c/d;p?q"
RESOLVE_REFS = ["g", "./g", "g/", "/g", "//g", "?y", "g?y", "#s",
                "g#s", "g?y#s", ";x", "g;x", "", ".", "./", "..",
                "../", "../g", "../..", "../../g", "../../../g",
                "/./g", "/../g", "g.", ".g", "g..", "..g",
                "./../g", "./g/.", "g/./h", "g/../h", "g;x=1/./y",
                "g;x=1/../y"]
TOML_DOCS = [
    'title = "TOML Example"\n[owner]\nname = "Tom"\ndob = 1979-05-27T07:32:00-08:00\n',
    'x = 0.3\ny = 1.7976931348623157e308\nz = -0.0\nw = 1e400\n',
    'arr = [1, 2.5, "three", [true], {a = 1}]\n',
    'a.b.c = 1\na.b.d = "x"\n[t]\nk = 0xDEADBEEF\no = 0o755\nb = 0b1010\n',
    '[[products]]\nname = "Hammer"\n[[products]]\nname = "Nail"\nsku = 738594937\n',
    's = """line1\nline2"""\nt = \'literal\\path\'\nu = """a\\\n# not comment\nb"""\n',
    'd1 = 1979-05-27\nd2 = 07:32:00.999\nd3 = 1979-05-27 07:32:00Z\n',
    '"quoted key" = 1\n\'\' = "empty key"\n',
]
TOML_BAD = ["x = 01\n", "x = 1__2\n", "x = \n", "[t]\n[t]\n",
            "x = 1\nx = 2\n", "x = 0000-01-01\n", "x = 25:00:00\n",
            "x = {a = 1,}\n", "x = [1, 2\n", 'x = "bad\\q"\n']
XML_DOCS = [
    '<root a="1" b="&lt;&amp;">text<child>سلام</child>tail</root>',
    '<?xml version="1.0" encoding="UTF-8"?><a><b/></a>',
    '<a><!-- comment --><?pi data?><![CDATA[<raw>&]]></a>',
    '<ns:root xmlns:ns="urn:x"><ns:item id="7">v</ns:item></ns:root>',
    '<a x="&#9;&#x41;">&#x1f600;</a>',
    '<catalog><book id="1"><title>A</title></book>'
    '<book id="2"><title>B</title></book></catalog>',
]
XML_BAD = ["<a></b>", "<a>", "<a/><b/>", "text<a/>", "<a b=1/>",
           "<a b='1' b='2'/>", "<a>&undefined;</a>", "<a>&#0;</a>",
           "<a>]]></a>", "<!-- -- --><a/>", "<a><?Xml x?></a>",
           "<?xml garbage?><a/>", "<a:b:c/>", "<:a/>",
           "<!--\x00--><a/>", "<a><![CDATA[\x01]]></a>"]
INI_DOCS = [
    "[DEFAULT]\nhost = localhost\nport = 80\n[server]\nport = 8080\n"
    "url = http://%(host)s:%(port)s/\n",
    "[a]\nk1 = v1 ; inline\nk2: v2\nempty =\n[b]\nx = 1_000\ny = 0.3\nz = yes\n",
    "[a]\nkey = line1\n    line2\n\n    line4\n[empty]\n",
    "[s]\na = 1\nb = %(a)s2\nc = %%literal\n",
]
INI_BAD = ["[a]\nk = 1\nk = 2\n", "[a]\n[a]\n", "k = 1\n",
           "[a]\nbare\n", "[]\nk = 1\n"]


def build_program():
    p = []
    for unit in ["math", "encoding", "csv", "hash", "random",
                 "decimal", "url", "toml", "xml", "ini", "text"]:
        p.append(f'import "{ROOT}/std/{unit}.yev";')
    p.append("""
struct Checks { passed: Int, failed: Int }
fn check(c: &mut Checks, name: &String, cond: Bool) -> Unit {
    if cond { c.passed = c.passed + 1; }
    else { c.failed = c.failed + 1; println("FAIL: " + name); }
}
fn ref(name: &String, value: &String) -> Unit {
    println("REF " + name + "=" + value);
}
fn ref_escaped(name: &String, value: &String) -> Unit {
    let flat = replace(&replace(value, &"\\\\", &"\\\\\\\\"), &"\\n", &"\\\\n");
    ref(name, &replace(&flat, &"\\r", &"\\\\r"));
}
fn ref_int(name: &String, value: Int) -> Unit {
    print("REF " + name + "=");
    println(value);
}
fn ref_float(name: &String, value: Float) -> Unit {
    ref(name, &float_to_string_exact(value));
}
fn opt_str(o: Option<String>) -> String {
    return match o { Some(v) => v, None => "NONE" };
}
fn opt_int(o: Option<Int>) -> String {
    return match o { Some(v) => int_to_string(v), None => "NONE" };
}
fn dec(s: &String) -> Decimal {
    return match decimal_parse(s) { Some(v) => v, None => decimal_zero() };
}
fn opt_dec(o: Option<Decimal>) -> String {
    return match o { Some(v) => decimal_to_string(&v), None => "NONE" };
}
fn bytes_of(s: &String) -> List<Int> {
    var out: List<Int> = [];
    var i = 0;
    while i < s.len() { out.push(s.byte_at(i)); i = i + 1; }
    return out;
}
fn main() -> Int {
    var c = Checks { passed: 0, failed: 0 };
    let int_min = 0 - 9223372036854775807 - 1;
    let int_max = 9223372036854775807;
    let nan = 0.0 / 0.0;
    let inf = 1.0 / 0.0;
""")
    # ---- math ints ----
    int_cases = []
    for a, b in [(12, 18), (0, 0), (-12, 18), (1071, 462),
                 (9223372036854775807, 9223372036854775806)]:
        int_cases.append((f"gcd({a},{b})", f"gcd({yev_int(a)}, {yev_int(b)})",
                          math.gcd(a, b)))
        int_cases.append((f"lcm({a},{b})", f"lcm({yev_int(a)}, {yev_int(b)})",
                          min(math.lcm(a, b), 9223372036854775807)
                          if a and b else 0))
    for n, k in [(10, 3), (52, 5), (100, 50), (0, 0), (5, 9)]:
        want = math.comb(n, k) if 0 <= k <= n else 0
        int_cases.append((f"comb{n}_{k}", f"math_comb({n}, {k})",
                          min(want, 9223372036854775807)))
        want = math.perm(n, k) if 0 <= k <= n else 0
        int_cases.append((f"perm{n}_{k}", f"math_perm({n}, {k})",
                          min(want, 9223372036854775807)))
    for n in [0, 1, 5, 20, 21, 100]:
        int_cases.append((f"fact{n}", f"factorial({n})",
                          min(math.factorial(n), 9223372036854775807)))
    for n in [0, 2, 3, 4, 97, 561, 1105, 999999937,
               9223372036854775783, 9223372036854775807,
               2305843009213693951]:
        int_cases.append((f"prime{n}", f"if is_prime({yev_int(n)}) {{ 1 }} else {{ 0 }}",
                          1 if _is_prime(n) else 0))
    for a, b, m in [(2, 10, 1000), (123456789, 987654321, 1000000007),
                    (-3, 5, 7), (5, 0, 1)]:
        int_cases.append((f"modpow{a}_{b}_{m}",
                          f"match math_mod_pow({yev_int(a)}, {b}, {m}) {{ Some(v) => v, None => 0 - 1 }}",
                          pow(a, b, m)))
    for a, m in [(3, 7), (17, 3120), (2, 4), (-3, 7)]:
        try:
            want = pow(a, -1, m)
        except ValueError:
            want = -1
        int_cases.append((f"modinv{a}_{m}",
                          f"match math_mod_inv({yev_int(a)}, {m}) {{ Some(v) => v, None => 0 - 1 }}",
                          want))
    for i, (name, expr, want) in enumerate(int_cases):
        p.append(f'    ref_int(&"mi_{i}", {expr});')
    p.append("""
    check(&mut c, &"mul_mod neg", math_mul_mod(3, 0 - 4, 7) == 2);
    check(&mut c, &"mul_mod m0", math_mul_mod(1, 2, 0) == 0);
    check(&mut c, &"add_mod neg", math_add_mod(0 - 5, 1, 7) == 3);
    let (g, ex, ey) = math_egcd(1071, 462);
    check(&mut c, &"egcd identity", 1071 * ex + 462 * ey == g && g == 21);
    check(&mut c, &"pow saturate", pow(2, 100) == int_max);
    check(&mut c, &"pow min exact", pow(0 - 2, 63) == int_min);
""")
    # ---- math floats ----
    float_cases = []
    for fname, pyfn, ulp in MATH_FLOAT_FNS:
        xs = list(MATH_XS)
        if fname in ("asin_float", "acos_float"):
            xs = [0.0, 0.1, 0.5, 0.9999999999999999, 1.0]
        if fname in ("ln_float", "log2_float", "log10_float",
                     "sqrt_float", "gamma_float", "lgamma_float"):
            xs = [x for x in xs if x > 0] + [5e-324, 0.5]
        if fname == "log1p_float":
            xs = [0.0, 1e-16, 0.1, 1.0, 10.0, 1e15]
        if fname in ("exp_float", "sinh_float", "cosh_float",
                     "gamma_float"):
            xs = [x for x in xs if x <= 100]
        for x in xs:
            try:
                want = pyfn(x)
            except (ValueError, OverflowError):
                continue
            float_cases.append((f"{fname}({x})", f"{fname}({yev_float(x)})",
                                want, ulp))
        if fname not in ("ln_float", "log2_float", "log10_float",
                         "sqrt_float"):
            for x in MATH_NEG_XS:
                if fname in ("asin_float", "acos_float") and abs(x) > 1:
                    continue
                if fname == "log1p_float" and x <= -1:
                    continue
                if fname in ("gamma_float", "lgamma_float") and x == int(x):
                    continue
                try:
                    want = pyfn(x)
                except (ValueError, OverflowError):
                    continue
                float_cases.append((f"{fname}({x})",
                                    f"{fname}({yev_float(x)})", want, ulp))
    for x, y in POWF_CASES:
        try:
            want = math.pow(x, y)
        except (ValueError, OverflowError):
            want = float("nan") if not (x == 0 and y < 0) else float("inf")
            if x == 1e308 and y == 2:
                want = float("inf")
        float_cases.append((f"powf({x},{y})",
                            f"powf_float({yev_float(x)}, {yev_float(y)})",
                            want, 16))
    for x, y in FMOD_CASES:
        float_cases.append((f"fmod({x},{y})",
                            f"fmod_float({yev_float(x)}, {yev_float(y)})",
                            math.fmod(x, y), 0))
        float_cases.append((f"remainder({x},{y})",
                            f"remainder_float({yev_float(x)}, {yev_float(y)})",
                            math.remainder(x, y), 0))
    for i, (name, expr, want, ulp) in enumerate(float_cases):
        p.append(f'    ref_float(&"mf_{i}", {expr});')
    p.append("""
    ref_float(&"atan2_inf_inf", atan2_float(inf, inf));
    ref_float(&"atan2_negzero", atan2_float(copysign_float(0.0, 0.0 - 1.0), 0.0 - 1.0));
    ref_float(&"copysign_negzero", copysign_float(1.0, copysign_float(0.0, 0.0 - 1.0)));
    check(&mut c, &"is_inf", math_is_inf(inf) && !math_is_inf(1.0));
    check(&mut c, &"is_finite", math_is_finite(1.0) && !math_is_finite(nan));
    ref_float(&"log_base", log_float(8.0, 2.0));
    ref_float(&"log_base10", log_float(1000.0, 10.0));
""")
    # ---- decimal ----
    dec_cases = []
    for a, b in DEC_PAIRS:
        da, db = Decimal(a), Decimal(b)
        dec_cases.append((f"add {a} {b}",
                          f'decimal_to_string(&decimal_add(&dec(&{yev_str(a)}), &dec(&{yev_str(b)})))',
                          str(da + db)))
        dec_cases.append((f"sub {a} {b}",
                          f'decimal_to_string(&decimal_sub(&dec(&{yev_str(a)}), &dec(&{yev_str(b)})))',
                          str(da - db)))
        dec_cases.append((f"mul {a} {b}",
                          f'decimal_to_string(&decimal_mul(&dec(&{yev_str(a)}), &dec(&{yev_str(b)})))',
                          str(da * db)))
        if db != 0:
            dec_cases.append((f"floordiv {a} {b}",
                              f'opt_dec(decimal_floor_div(&dec(&{yev_str(a)}), &dec(&{yev_str(b)})))',
                              str(math.floor(da / db))))
            dec_cases.append((f"mod {a} {b}",
                              f'opt_dec(decimal_mod(&dec(&{yev_str(a)}), &dec(&{yev_str(b)})))',
                              str(da - math.floor(da / db) * db)))
            dec_cases.append((f"rem {a} {b}",
                              f'opt_dec(decimal_rem(&dec(&{yev_str(a)}), &dec(&{yev_str(b)})))',
                              str(da % db)))
    for a in DEC_TEXTS:
        dec_cases.append((f"parse {a}",
                          f'decimal_to_string(&dec(&{yev_str(a)}))',
                          format(Decimal(a), "f")))
    for mode_i, mode in DEC_MODES:
        for a in ["2.5", "3.5", "-2.5", "1.005", "0.4", "1.6", "2.675"]:
            want = str(Decimal(a).quantize(Decimal("0.01"), rounding=mode))
            dec_cases.append((f"quant {a} {mode}",
                              f'opt_dec(decimal_quantize(&dec(&{yev_str(a)}), 0 - 2, {mode_i}))',
                              want))
    for i, (name, expr, want) in enumerate(dec_cases):
        p.append(f'    ref(&"dec_{i}", &({expr}));')
    for i, a in enumerate(DEC_TEXTS + ["1.7976931348623157e308",
                                       "0.30000000000000004"]):
        p.append(f'    ref_float(&"decf_{i}", decimal_to_float(&dec(&{yev_str(a)})));')
    p.append("""
    ref(&"dec_sqrt2", &opt_dec(decimal_sqrt(&dec(&"2"), 30, 0)));
    ref(&"dec_sqrt_exact", &opt_dec(decimal_sqrt(&dec(&"1.44"), 28, 0)));
    ref(&"dec_sqrt_zero", &opt_dec(decimal_sqrt(&dec(&"0.00"), 28, 0)));
    ref(&"dec_pow", &opt_dec(decimal_pow_int(&dec(&"1.1"), 10, 28, 0)));
    ref(&"dec_pow_neg", &opt_dec(decimal_pow_int(&dec(&"3"), 0 - 3, 20, 0)));
    check(&mut c, &"dec pow intmin none",
        match decimal_pow_int(&dec(&"2"), int_min, 10, 0) { Some(v) => false, None => true });
    check(&mut c, &"dec invalid", !decimal_is_valid(&"1_000")
        && !decimal_is_valid(&"Infinity") && !decimal_is_valid(&"1e1000001"));
""")
    # ---- encoding ----
    for i, data in enumerate(ENC_BYTES):
        lit = "[" + ", ".join(str(b) for b in data) + "]"
        p.append(f"""
    if true {{ let data: List<Int> = {lit};
      ref(&"enc_b64_{i}", &opt_str(base64_encode_bytes(&data)));
      ref(&"enc_b32_{i}", &opt_str(base32_encode_bytes(&data)));
      ref(&"enc_b32hex_{i}", &opt_str(base32hex_encode_bytes(&data)));
      ref(&"enc_hex_{i}", &opt_str(hex_encode_bytes(&data)));
      ref(&"enc_b58_{i}", &opt_str(base58_encode_bytes(&data)));
      ref(&"enc_url_{i}", &opt_str(url_encode_bytes(&data)));
    }}""")
    for i, bad in enumerate(ENC_BAD_B64):
        p.append(f'    ref(&"enc_bad_{i}", &opt_str(base64_decode(&{yev_str(bad)})));')
    p.append("""
    ref_escaped(&"enc_mime", &base64_encode_mime(&"foobarfoobarfoobarfoobarfoobarfoobarfoobarfoobarfoobarfoobar"));
    ref(&"enc_mime_dec", &opt_str(base64_decode_mime(&"Zm9v\\r\\n YmFy")));
    ref(&"enc_lossy1", &utf8_decode_lossy(&"a\\u{fffd}b"));
    ref_int(&"enc_utf16le_len", match utf16le_encode(&"A\\u{1f600}سلام") { Some(v) => v.len(), None => 0 - 1 });
    ref(&"enc_utf16_rt", &opt_str(utf16le_decode(&opt_str(utf16le_encode(&"A\\u{1f600}سلام")))));
    check(&mut c, &"utf16 lone surrogate",
        match utf16_decode_units(&[55296, 65]) { Some(v) => false, None => true });
""")
    # lossy cases with raw bytes built in YEV
    lossy_cases = [b"a\xffb", b"\xc3\x28", b"\xe2\x82", b"\xf0\x9f\x98",
                   b"\xed\xa0\x80", b"ok\xc0\xafend", b"\xf4\x90\x80\x80"]
    for i, data in enumerate(lossy_cases):
        lit = "[" + ", ".join(str(b) for b in data) + "]"
        p.append(f"""
    if true {{ let data: List<Int> = {lit};
      ref(&"lossy_{i}", &utf8_decode_lossy(&opt_str(encoding_bytes_to_string(&data))));
    }}""")
    # ---- csv ----
    for i, doc in enumerate(CSV_DOCS):
        p.append(f"""
    match csv_parse(&{yev_str(doc)}) {{
        Ok(rows) => {{
            var flat = "";
            var ri = 0;
            while ri < rows.len() {{
                if ri > 0 {{ flat = flat + "\\u{{1e}}"; }}
                var fi = 0;
                while fi < rows[ri].len() {{
                    if fi > 0 {{ flat = flat + "\\u{{1f}}"; }}
                    flat = flat + rows[ri][fi];
                    fi = fi + 1;
                }}
                ri = ri + 1;
            }}
            ref_escaped(&"csv_{i}", &flat);
            ref_escaped(&"csvfmt_{i}", &match csv_format(&rows) {{ Ok(v) => v, Err(e) => "ERR" }});
            ref_escaped(&"csvcrlf_{i}", &match csv_format_crlf(&rows) {{ Ok(v) => v, Err(e) => "ERR" }});
        }},
        Err(e) => ref(&"csv_{i}", &"ERR")
    }};""")
    for i, doc in enumerate(CSV_BAD):
        p.append(f'    ref(&"csvbad_{i}", &match csv_parse(&{yev_str(doc)}) {{ Ok(r) => "OK", Err(e) => "ERR" }});')
    p.append("""
    ref(&"csv_line_multi", &match csv_parse_line(&"a,b\\nc,d") { Ok(r) => "OK", Err(e) => "ERR" });
    ref_int(&"csv_sniff_semi", csv_sniff_delimiter(&"a;b;c\\n1;2;3\\n"));
    ref_int(&"csv_sniff_tab", csv_sniff_delimiter(&"a\\tb\\tc\\n1\\t2\\t3\\n"));
    ref_escaped(&"csv_quote_all", &match csv_format_quoting(&[["a", "1"], ["b,c", "2.5"]], CSV_QUOTE_ALL, &"\\n") { Ok(v) => v, Err(e) => "ERR" });
    ref_escaped(&"csv_quote_nonnum", &match csv_format_quoting(&[["a", "1"], ["b", "2.5"]], CSV_QUOTE_NONNUMERIC, &"\\n") { Ok(v) => v, Err(e) => "ERR" });
    ref(&"csv_quote_none_err", &match csv_format_quoting(&[["a,b"]], CSV_QUOTE_NONE, &"\\n") { Ok(v) => "OK", Err(e) => "ERR" });
    match csv_parse_table(&"name,age\\nTom,30\\nAna,25\\n") {
        Ok(t) => {
            ref(&"csv_table_get", &opt_str(csv_table_get(&t, 1, &"name")));
            ref_escaped(&"csv_table_fmt", &match csv_format_table(&t) { Ok(v) => v, Err(e) => "ERR" });
        },
        Err(e) => ref(&"csv_table_get", &"ERR")
    };
    check(&mut c, &"csv dup header",
        match csv_parse_table(&"a,a\\n1,2\\n") { Ok(t) => false, Err(e) => true });
""")
    # ---- hash ----
    for i, msg in enumerate(HASH_MSGS):
        p.append(f"""
    ref(&"sha1_{i}", &sha1_hex(&{yev_str(msg)}));
    ref(&"sha224_{i}", &sha224_hex(&{yev_str(msg)}));
    ref(&"sha256_{i}", &sha256_hex(&{yev_str(msg)}));
    ref(&"sha384_{i}", &sha384_hex(&{yev_str(msg)}));
    ref(&"sha512_{i}", &sha512_hex(&{yev_str(msg)}));
    ref(&"sha3_{i}", &sha3_256_hex(&{yev_str(msg)}));
    ref_int(&"crc32_{i}", crc32(&{yev_str(msg)}));
    ref_int(&"crc32c_{i}", crc32c(&{yev_str(msg)}));
    ref_int(&"adler_{i}", adler32(&{yev_str(msg)}));
    ref(&"fnv64_{i}", &fnv1a_64_hex(&{yev_str(msg)}));
    ref(&"hmac256_{i}", &hmac_sha256_hex(&"key", &{yev_str(msg)}));
    ref(&"hmac512_{i}", &hmac_sha512_hex(&"key", &{yev_str(msg)}));""")
    p.append("""
    var hh = sha256_new();
    sha256_update(&mut hh, &"a");
    ref(&"sha256_inc_mid", &sha256_final_hex(&hh));
    sha256_update(&mut hh, &"bc");
    ref(&"sha256_inc", &sha256_final_hex(&hh));
    var hh2 = sha256_clone(&hh);
    sha256_update(&mut hh2, &"d");
    ref(&"sha256_clone", &sha256_final_hex(&hh2));
    ref(&"pbkdf2", &opt_str(hash_pbkdf2_sha256_hex(&"password", &"salt", 4096, 32)));
    ref(&"hkdf", &opt_str(hash_hkdf_sha256_hex(&"ikm", &"salt", &"info", 42)));
    check(&mut c, &"ct equal", hash_constant_time_equal(&"abc", &"abc")
        && !hash_constant_time_equal(&"abc", &"abd")
        && !hash_constant_time_equal(&"abc", &"ab"));
    check(&mut c, &"hash32 neg", hash_and32(0 - 1, 255) == 255
        && hash_xor32(0 - 1, 0) == 4294967295
        && hash_rotr32(123, 0) == 123 && hash_rotl32(123, 32) == 123);
""")
    # ---- random ----
    p.append("""
    var r1 = rng_new(42);
    var r2 = rng_new(42);
    var det_ok = true;
    var di = 0;
    while di < 100 {
        if rng_next_u64(&mut r1) != rng_next_u64(&mut r2) { det_ok = false; }
        di = di + 1;
    }
    check(&mut c, &"rng deterministic", det_ok);
    var rwide = rng_new(7);
    var wide_ok = true;
    di = 0;
    while di < 1000 {
        let v = rng_range(&mut rwide, int_min, int_max);
        if v < int_min || v >= int_max { wide_ok = false; }
        let w = rng_range_inclusive(&mut rwide, int_max - 2, int_max);
        if w < int_max - 2 || w > int_max { wide_ok = false; }
        di = di + 1;
    }
    check(&mut c, &"rng wide range", wide_ok);
    var rhit = rng_new(99);
    var hit_max = false;
    di = 0;
    while di < 2000 {
        if rng_range_inclusive(&mut rhit, int_max - 2, int_max) == int_max {
            hit_max = true;
        }
        di = di + 1;
    }
    check(&mut c, &"rng inclusive endpoint reachable", hit_max);
    var rf = rng_new(5);
    var gran_ok = true;
    di = 0;
    while di < 100 {
        let v = rng_float01(&mut rf) * 9007199254740992.0;
        if v != trunc_float(v) { gran_ok = false; }
        di = di + 1;
    }
    check(&mut c, &"rng float01 53-bit", gran_ok);
    ref_int(&"rng_poisson_huge", rng_poisson(&mut rf, 1e300));
""")
    dist_cases = [
        ("normal", "rng_normal(&mut rd, 10.0, 2.0)", 10.0, 4.0),
        ("exponential", "rng_exponential(&mut rd, 0.5)", 2.0, 4.0),
        ("triangular", "rng_triangular(&mut rd, 0.0, 10.0, 3.0)",
         13 / 3, (100 + 9 - 30) / 18),
        ("poisson", "toFloat(rng_poisson(&mut rd, 4.0))", 4.0, 4.0),
        ("binomial", "toFloat(rng_binomial(&mut rd, 20, 0.3))",
         6.0, 20 * 0.3 * 0.7),
        ("gamma", "rng_gamma(&mut rd, 2.0, 3.0)", 6.0, 18.0),
        ("weibull", "rng_weibull(&mut rd, 1.5, 2.0)",
         2 * math.gamma(1 + 1 / 1.5),
         4 * (math.gamma(1 + 2 / 1.5) - math.gamma(1 + 1 / 1.5) ** 2)),
        ("lognormal", "rng_lognormal(&mut rd, 0.0, 0.5)",
         math.exp(0.125), (math.exp(0.25) - 1) * math.exp(0.25)),
        ("pareto", "rng_pareto(&mut rd, 3.0)", 1.5, 0.75),
        ("geometric", "toFloat(rng_geometric(&mut rd, 250))",
         4.0, 0.75 / 0.0625),
    ]
    for name, expr, mean, var in dist_cases:
        p.append(f"""
    if true {{ var rd = rng_new(12345);
      var sum = 0.0; var sumsq = 0.0; var n = 0;
      while n < 20000 {{
        let v = {expr};
        sum = sum + v; sumsq = sumsq + v * v; n = n + 1;
      }}
      ref_float(&"dist_{name}_mean", sum / 20000.0);
      ref_float(&"dist_{name}_var",
          sumsq / 20000.0 - (sum / 20000.0) * (sum / 20000.0));
    }}""")
    p.append("""
    var rsh = rng_new(2026);
    var xs: List<Int> = [1, 2, 3, 4, 5, 6, 7, 8];
    rng_shuffle_ints(&mut rsh, &mut xs);
    var xsum = 0;
    di = 0;
    while di < xs.len() { xsum = xsum + xs[di]; di = di + 1; }
    check(&mut c, &"shuffle permutes", xsum == 36);
    check(&mut c, &"sample distinct",
        match rng_sample_ints(&mut rsh, &[1, 2, 3, 4, 5], 3) {
            Some(v) => v.len() == 3, None => false });
    check(&mut c, &"choices", match rng_choices_ints(&mut rsh, &[7], 5) {
        Some(v) => v.len() == 5 && v[0] == 7, None => false });
    ref(&"uuid", &rng_uuid_v4(&mut rsh));
""")
    # ---- url ----
    for i, u in enumerate(URLS):
        p.append(f"""
    match url_parse(&{yev_str(u)}) {{
        Some(parsed) => {{
            ref(&"url_{i}", &url_to_string(&parsed));
            ref(&"urlhost_{i}", &parsed.host);
            ref_int(&"urlport_{i}", parsed.port);
            ref(&"urluser_{i}", &opt_str(url_username(&parsed)));
            ref(&"urlpass_{i}", &opt_str(url_password(&parsed)));
        }},
        None => ref(&"url_{i}", &"NONE")
    }};""")
    for i, u in enumerate(URL_BAD):
        p.append(f'    ref(&"urlbad_{i}", &opt_str(url_normalize_string(&{yev_str(u)})));')
    for i, r in enumerate(RESOLVE_REFS):
        p.append(f'    ref(&"resolve_{i}", &opt_str(url_resolve_string(&{yev_str(RESOLVE_BASE)}, &{yev_str(r)})));')
    p.append("""
    ref(&"url_norm_pct", &opt_str(url_normalize_string(&"HTTP://EXAMPLE.com/%2e%2e/x")));
    ref(&"url_norm_host_pct", &opt_str(url_normalize_string(&"http://%65xample.com:80/")));
    check(&mut c, &"url equivalent",
        url_equivalent(&"http://example.com/a/../b", &"http://EXAMPLE.com/b"));
    match url_parse(&"http://example.com/?a=1&b=2&a=3") {
        Some(u) => {
            ref(&"url_qset", &url_to_string(&url_query_set(&u, &"a", &"9")));
            ref(&"url_qremove", &url_to_string(&url_query_remove(&u, &"a")));
        },
        None => ref(&"url_qset", &"NONE")
    };
    ref(&"puny1", &opt_str(url_host_to_ascii(&"bücher.de")));
    ref(&"puny2", &opt_str(url_host_to_ascii(&"مثال.com")));
    ref(&"puny3", &opt_str(url_punycode_decode(&"xn--bcher-kva")));
    ref(&"puny4", &opt_str(url_punycode_decode(&"xn--mgbh0fb")));
""")
    # ---- toml ----
    for i, doc in enumerate(TOML_DOCS):
        p.append(f"""
    match toml_parse(&{yev_str(doc)}) {{
        Ok(v) => ref_escaped(&"toml_{i}", &toml_stringify(&v)),
        Err(e) => ref(&"toml_{i}", &"ERR")
    }};""")
    for i, doc in enumerate(TOML_BAD):
        p.append(f'    ref(&"tomlbad_{i}", &match toml_parse(&{yev_str(doc)}) {{ Ok(v) => "OK", Err(e) => "ERR" }});')
    # ---- xml ----
    for i, doc in enumerate(XML_DOCS):
        p.append(f"""
    match xml_parse(&{yev_str(doc)}) {{
        Ok(root) => {{
            ref_escaped(&"xml_{i}", &xml_serialize(&root));
            ref(&"xmltext_{i}", &xml_text_content(&root));
        }},
        Err(e) => ref(&"xml_{i}", &"ERR")
    }};""")
    for i, doc in enumerate(XML_BAD):
        p.append(f'    ref(&"xmlbad_{i}", &match xml_parse(&{yev_str(doc)}) {{ Ok(v) => "OK", Err(e) => "ERR" }});')
    p.append("""
    match xml_parse(&"<catalog><book id=\\"1\\"><title>A</title></book><book id=\\"2\\"><title>B</title></book></catalog>") {
        Ok(root) => {
            ref_int(&"xml_path_books", xml_find_path(&root, &"book").len());
            ref_int(&"xml_path_title", xml_find_path(&root, &"//title").len());
            let picked = xml_find_path(&root, &"book[@id='2']/title");
            ref(&"xml_path_pred", &if picked.len() == 1 { xml_text_content(&picked[0]) } else { "NONE" });
            let second = xml_find_path(&root, &"book[2]/title");
            ref(&"xml_path_index", &if second.len() == 1 { xml_text_content(&second[0]) } else { "NONE" });
            ref_escaped(&"xml_pretty", &xml_serialize_pretty(&root));
        },
        Err(e) => ref(&"xml_path_pred", &"ERR")
    };
    var bad_comment = xml_make(XML_COMMENT);
    bad_comment.text = "a--b";
    check(&mut c, &"xml checked comment",
        match xml_serialize_checked(&bad_comment) { Some(v) => false, None => true });
""")
    # ---- ini ----
    for i, doc in enumerate(INI_DOCS):
        p.append(f"""
    match ini_parse(&{yev_str(doc)}) {{
        Ok(ini) => ref_escaped(&"ini_{i}", &ini_format(&ini)),
        Err(e) => ref(&"ini_{i}", &"ERR")
    }};""")
    for i, doc in enumerate(INI_BAD):
        p.append(f'    ref(&"inibad_{i}", &match ini_parse(&{yev_str(doc)}) {{ Ok(v) => "OK", Err(e) => "ERR" }});')
    p.append("""
    match ini_parse(&"[DEFAULT]\\nhost = localhost\\n[server]\\nport = 8080\\nurl = http://%(host)s:%(port)s/\\next = ${server:port}-${host}-$$\\n") {
        Ok(ini) => {
            ref(&"ini_interp", &opt_str(ini_get_interpolated(&ini, &"server", &"url")));
            ref(&"ini_extended", &opt_str(ini_get_extended(&ini, &"server", &"ext")));
            ref_int(&"ini_port", match ini_get_int(&ini, &"server", &"port") { Some(v) => v, None => 0 - 1 });
        },
        Err(e) => ref(&"ini_interp", &"ERR")
    };
    var built = ini_new();
    check(&mut c, &"ini set comment key rejected",
        !ini_set(&mut built, &"s", &";key", &"v"));
    check(&mut c, &"ini set padded value rejected",
        !ini_set(&mut built, &"s", &"k", &" v"));
    check(&mut c, &"ini set ok", ini_set(&mut built, &"s", &"k", &"v"));
    match ini_parse(&"[s]\\nk = overridden\\n[t]\\nx = 1\\n") {
        Ok(other) => {
            ref_int(&"ini_merge", ini_merge(&mut built, &other));
            ref(&"ini_merged", &opt_str(ini_get(&built, &"s", &"k")));
        },
        Err(e) => ref(&"ini_merged", &"ERR")
    };
    ref_float(&"ini_float_exact", match ini_parse_float_text(&"0.3") { Some(v) => v, None => 0.0 });
    ref_float(&"ini_float_overflow", match ini_parse_float_text(&"1e400") { Some(v) => v, None => 0.0 });
    print("CHECKS ");
    print(c.passed);
    print("/");
    println(c.passed + c.failed);
    if c.failed == 0 {
        println("STDCORE9 TEST PASSED");
        return 0;
    }
    return 1;
}
""")
    return "\n".join(p), int_cases, float_cases, dec_cases, dist_cases


def _is_prime(n):
    if n < 2:
        return False
    small = [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37]
    for p in small:
        if n == p:
            return True
        if n % p == 0:
            return False
    d, s = n - 1, 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for a in [2, 325, 9375, 28178, 450775, 9780504, 1795265022]:
        a %= n
        if a == 0:
            continue
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(s - 1):
            x = x * x % n
            if x == n - 1:
                break
        else:
            return False
    return True


def fnv1a64(data):
    h = 14695981039346656037
    for b in data:
        h ^= b
        h = (h * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return "%016x" % h


def crc32c(data):
    poly = 0x82F63B78
    crc = 0xFFFFFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ (poly if crc & 1 else 0)
    return crc ^ 0xFFFFFFFF


def b58encode(data):
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    n = int.from_bytes(data, "big") if data else 0
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = alphabet[r] + out
    pad = len(data) - len(data.lstrip(b"\0"))
    return "1" * pad + out


def hkdf(ikm, salt, info, length):
    prk = hmac_mod.new(salt, ikm, hashlib.sha256).digest()
    out, prev, counter = b"", b"", 1
    while len(out) < length:
        prev = hmac_mod.new(prk, prev + info + bytes([counter]),
                            hashlib.sha256).digest()
        out += prev
        counter += 1
    return out[:length].hex()


def xml_canon(elem):
    return (elem.tag, dict(elem.attrib), (elem.text or ""),
            [(xml_canon(ch), ch.tail or "") for ch in elem])


def main():
    src, int_cases, float_cases, dec_cases, dist_cases = build_program()
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env)
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        src_path = Path(td) / "probe.yev"
        exe = Path(td) / "probe"
        src_path.write_text(src, encoding="utf-8")
        run([str(YEVC), "build", str(src_path), "-o", str(exe)], cwd=ROOT)
        out = run([str(exe)], cwd=ROOT)
    assert "STDCORE9 TEST PASSED" in out, out[-3000:]
    refs = parse_refs(out)

    for i, (name, expr, want) in enumerate(int_cases):
        exact(f"math int {name}", int(refs[f"mi_{i}"]), want)
    for i, (name, expr, want, ulp) in enumerate(float_cases):
        close_float(f"math float {name}", refs[f"mf_{i}"], want, ulp)
    close_float("atan2 inf inf", refs["atan2_inf_inf"], math.pi / 4, 2)
    exact("atan2 -0 -1", float(refs["atan2_negzero"]), -math.pi)
    exact("copysign -0", float(refs["copysign_negzero"]), -1.0)
    close_float("log base", refs["log_base"], 3.0, 2)
    close_float("log base10", refs["log_base10"], 3.0, 2)

    for i, (name, expr, want) in enumerate(dec_cases):
        exact(f"decimal {name}", refs[f"dec_{i}"], want)
    for i, a in enumerate(DEC_TEXTS + ["1.7976931348623157e308",
                                       "0.30000000000000004"]):
        exact(f"decimal to_float {a}", float(refs[f"decf_{i}"]),
              float(Decimal(a)))
    exact("dec sqrt2", refs["dec_sqrt2"],
          str(Decimal(2).sqrt().quantize(Decimal(1).scaleb(-29))))
    exact("dec sqrt exact", refs["dec_sqrt_exact"], "1.2")
    exact("dec sqrt zero", refs["dec_sqrt_zero"], "0.0")
    exact("dec pow", refs["dec_pow"], str(Decimal("1.1") ** 10))
    with localcontext() as ctx:
        ctx.prec = 20
        pow_neg_want = str(Decimal(1) / Decimal(27))
    exact("dec pow neg", refs["dec_pow_neg"], pow_neg_want)

    for i, data in enumerate(ENC_BYTES):
        exact(f"b64 {i}", refs[f"enc_b64_{i}"],
              base64.b64encode(data).decode())
        exact(f"b32 {i}", refs[f"enc_b32_{i}"],
              base64.b32encode(data).decode())
        exact(f"b32hex {i}", refs[f"enc_b32hex_{i}"],
              base64.b32hexencode(data).decode())
        exact(f"hex {i}", refs[f"enc_hex_{i}"], data.hex())
        exact(f"b58 {i}", refs[f"enc_b58_{i}"], b58encode(data))
        from urllib.parse import quote_from_bytes
        exact(f"urlenc {i}", refs[f"enc_url_{i}"],
              quote_from_bytes(data, safe=""))
    for i, bad in enumerate(ENC_BAD_B64):
        exact(f"b64 bad {bad}", refs[f"enc_bad_{i}"], "NONE")
    mime_want = base64.encodebytes(
        b"foobar" * 10).decode().replace("\n", "\r\n")
    exact("mime", unescape(refs["enc_mime"]), mime_want)
    exact("mime dec", refs["enc_mime_dec"], "foobar")
    exact("utf16le len", int(refs["enc_utf16le_len"]),
          len("A\U0001f600سلام".encode("utf-16-le")))
    exact("utf16 rt", refs["enc_utf16_rt"], "A\U0001f600سلام")
    lossy_cases = [b"a\xffb", b"\xc3\x28", b"\xe2\x82", b"\xf0\x9f\x98",
                   b"\xed\xa0\x80", b"ok\xc0\xafend", b"\xf4\x90\x80\x80"]
    for i, data in enumerate(lossy_cases):
        exact(f"lossy {i}", refs[f"lossy_{i}"],
              data.decode("utf-8", "replace"))

    for i, doc in enumerate(CSV_DOCS):
        rows = list(csv.reader(io.StringIO(doc.lstrip("\ufeff"))))
        flat = "\x1e".join("\x1f".join(r) for r in rows)
        exact(f"csv {i}", unescape(refs[f"csv_{i}"]), flat)
        buf = io.StringIO()
        csv.writer(buf, lineterminator="\n").writerows(rows)
        exact(f"csvfmt {i}", unescape(refs[f"csvfmt_{i}"]),
              buf.getvalue())
        buf = io.StringIO()
        csv.writer(buf, lineterminator="\r\n").writerows(rows)
        exact(f"csvcrlf {i}", unescape(refs[f"csvcrlf_{i}"]),
              buf.getvalue())
    for i, doc in enumerate(CSV_BAD):
        exact(f"csv bad {i}", refs[f"csvbad_{i}"], "ERR")
    exact("csv line multi", refs["csv_line_multi"], "ERR")
    exact("csv sniff semi", int(refs["csv_sniff_semi"]), 59)
    exact("csv sniff tab", int(refs["csv_sniff_tab"]), 9)
    exact("csv quote all", unescape(refs["csv_quote_all"]),
          '"a","1"\n"b,c","2.5"\n')
    exact("csv quote nonnum", unescape(refs["csv_quote_nonnum"]),
          '"a",1\n"b",2.5\n')
    exact("csv quote none", refs["csv_quote_none_err"], "ERR")
    exact("csv table get", refs["csv_table_get"], "Ana")
    exact("csv table fmt", unescape(refs["csv_table_fmt"]),
          "name,age\nTom,30\nAna,25\n")

    for i, msg in enumerate(HASH_MSGS):
        data = msg.encode()
        exact(f"sha1 {i}", refs[f"sha1_{i}"],
              hashlib.sha1(data).hexdigest())
        exact(f"sha224 {i}", refs[f"sha224_{i}"],
              hashlib.sha224(data).hexdigest())
        exact(f"sha256 {i}", refs[f"sha256_{i}"],
              hashlib.sha256(data).hexdigest())
        exact(f"sha384 {i}", refs[f"sha384_{i}"],
              hashlib.sha384(data).hexdigest())
        exact(f"sha512 {i}", refs[f"sha512_{i}"],
              hashlib.sha512(data).hexdigest())
        exact(f"sha3 {i}", refs[f"sha3_{i}"],
              hashlib.sha3_256(data).hexdigest())
        exact(f"crc32 {i}", int(refs[f"crc32_{i}"]),
              binascii.crc32(data) & 0xFFFFFFFF)
        exact(f"crc32c {i}", int(refs[f"crc32c_{i}"]), crc32c(data))
        exact(f"adler {i}", int(refs[f"adler_{i}"]),
              zlib.adler32(data) & 0xFFFFFFFF)
        exact(f"fnv64 {i}", refs[f"fnv64_{i}"], fnv1a64(data))
        exact(f"hmac256 {i}", refs[f"hmac256_{i}"],
              hmac_mod.new(b"key", data, hashlib.sha256).hexdigest())
        exact(f"hmac512 {i}", refs[f"hmac512_{i}"],
              hmac_mod.new(b"key", data, hashlib.sha512).hexdigest())
    exact("sha256 inc mid", refs["sha256_inc_mid"],
          hashlib.sha256(b"a").hexdigest())
    exact("sha256 inc", refs["sha256_inc"],
          hashlib.sha256(b"abc").hexdigest())
    exact("sha256 clone", refs["sha256_clone"],
          hashlib.sha256(b"abcd").hexdigest())
    exact("pbkdf2", refs["pbkdf2"],
          hashlib.pbkdf2_hmac("sha256", b"password", b"salt",
                              4096, 32).hex())
    exact("hkdf", refs["hkdf"], hkdf(b"ikm", b"salt", b"info", 42))

    exact("poisson huge", int(refs["rng_poisson_huge"]),
          9223372036854775807)
    for name, expr, mean, var in dist_cases:
        got_mean = float(refs[f"dist_{name}_mean"])
        got_var = float(refs[f"dist_{name}_var"])
        REF_COUNT[0] += 2
        se = math.sqrt(var / 20000)
        if abs(got_mean - mean) > 6 * se:
            print(f"DIST {name} mean {got_mean} vs {mean} (6se={6*se})")
            sys.exit(1)
        if abs(got_var - var) > 0.15 * var + 6 * var * math.sqrt(2 / 20000):
            print(f"DIST {name} var {got_var} vs {var}")
            sys.exit(1)
    uuid = refs["uuid"]
    REF_COUNT[0] += 1
    assert len(uuid) == 36 and uuid[14] == "4" and uuid[19] in "89ab", uuid

    for i, u in enumerate(URLS):
        parsed = urlparse(u)
        want = u.replace(":080/", ":80/")
        exact(f"url {i}", refs[f"url_{i}"], want)
        exact(f"url host {i}", refs[f"urlhost_{i}"].lower(),
              f"[{parsed.hostname}]" if parsed.hostname and
              ":" in parsed.hostname else (parsed.hostname or ""))
        exact(f"url port {i}", int(refs[f"urlport_{i}"]),
              parsed.port if parsed.port is not None else -1)
        exact(f"url user {i}", refs[f"urluser_{i}"],
              parsed.username if parsed.username is not None else "NONE")
        exact(f"url pass {i}", refs[f"urlpass_{i}"],
              parsed.password if parsed.password is not None else "NONE")
    for i, u in enumerate(URL_BAD):
        exact(f"url bad {i}", refs[f"urlbad_{i}"], "NONE")
    for i, r in enumerate(RESOLVE_REFS):
        exact(f"resolve {r!r}", refs[f"resolve_{i}"],
              urljoin(RESOLVE_BASE, r))
    exact("url norm pct", refs["url_norm_pct"],
          "http://example.com/x")
    exact("url norm host pct", refs["url_norm_host_pct"],
          "http://example.com/")
    exact("url qset", refs["url_qset"],
          "http://example.com/?a=9&b=2")
    exact("url qremove", refs["url_qremove"],
          "http://example.com/?b=2")
    exact("puny1", refs["puny1"], "bücher.de".encode("idna").decode())
    exact("puny2", refs["puny2"], "مثال.com".encode("idna").decode())
    exact("puny3", refs["puny3"], "bücher")
    exact("puny4", refs["puny4"], "مثال")

    def toml_norm(v):
        if isinstance(v, dict):
            return {k: toml_norm(x) for k, x in v.items()}
        if isinstance(v, list):
            return [toml_norm(x) for x in v]
        if hasattr(v, "isoformat"):
            return v.isoformat().replace("+00:00", "Z")
        return v

    for i, doc in enumerate(TOML_DOCS):
        want = toml_norm(tomllib.loads(doc))
        got = toml_norm(tomllib.loads(unescape(refs[f"toml_{i}"])))
        exact(f"toml roundtrip {i}", got, want)
    for i, doc in enumerate(TOML_BAD):
        exact(f"toml bad {i}", refs[f"tomlbad_{i}"], "ERR")
        try:
            tomllib.loads(doc)
            print(f"toml bad {i} accepted by tomllib: {doc!r}")
            sys.exit(1)
        except Exception:
            pass

    for i, doc in enumerate(XML_DOCS):
        got = ET.fromstring(unescape(refs[f"xml_{i}"]))
        want = ET.fromstring(doc)
        exact(f"xml {i}", xml_canon(got), xml_canon(want))
        exact(f"xml text {i}", refs[f"xmltext_{i}"],
              "".join(want.itertext()))
    for i, doc in enumerate(XML_BAD):
        exact(f"xml bad {i}", refs[f"xmlbad_{i}"], "ERR")
    exact("xml path books", int(refs["xml_path_books"]), 2)
    exact("xml path title", int(refs["xml_path_title"]), 2)
    exact("xml path pred", refs["xml_path_pred"], "B")
    exact("xml path index", refs["xml_path_index"], "B")
    ET.fromstring(unescape(refs["xml_pretty"]))
    REF_COUNT[0] += 1

    for i, doc in enumerate(INI_DOCS):
        want = configparser.ConfigParser()
        want.read_string(doc)
        got = configparser.ConfigParser()
        got.read_string(unescape(refs[f"ini_{i}"]))
        exact(f"ini sections {i}", got.sections(), want.sections())
        for section in want.sections():
            exact(f"ini options {i} {section}",
                  sorted(got.options(section)),
                  sorted(want.options(section)))
            for opt in want.options(section):
                exact(f"ini value {i} {section} {opt}",
                      got.get(section, opt, raw=True),
                      want.get(section, opt, raw=True))
    for i, doc in enumerate(INI_BAD):
        exact(f"ini bad {i}", refs[f"inibad_{i}"], "ERR")
    exact("ini interp", refs["ini_interp"],
          "http://localhost:8080/")
    exact("ini extended", refs["ini_extended"], "8080-localhost-$")
    exact("ini port", int(refs["ini_port"]), 8080)
    exact("ini merge count", int(refs["ini_merge"]), 2)
    exact("ini merged", refs["ini_merged"], "overridden")
    exact("ini float exact", float(refs["ini_float_exact"]), 0.3)
    exact("ini float overflow", float(refs["ini_float_overflow"]),
          float("inf"))

    # Outside-developer trial: config + data + money + receipt.
    trial = f"""
import "{ROOT}/std/toml.yev";
import "{ROOT}/std/csv.yev";
import "{ROOT}/std/decimal.yev";
import "{ROOT}/std/hash.yev";
import "{ROOT}/std/url.yev";
import "{ROOT}/std/xml.yev";
import "{ROOT}/std/ini.yev";
fn dec(s: &String) -> Decimal {{
    return match decimal_parse(s) {{ Some(v) => v, None => decimal_zero() }};
}}
fn main() -> Int {{
    var total = decimal_zero();
    match csv_parse_table(&"item,price\\nقهوة,12.50\\nشاي,7.25\\n") {{
        Ok(t) => {{
            var i = 0;
            while i < t.rows.len() {{
                total = decimal_add(&total, &dec(&t.rows[i][1]));
                i = i + 1;
            }}
        }},
        Err(e) => println(e)
    }};
    let tax = match decimal_div(&decimal_mul(&total, &dec(&"15")),
        &dec(&"100"), 10, DECIMAL_ROUND_HALF_EVEN) {{
        Some(v) => v, None => decimal_zero()
    }};
    let grand = decimal_quantize(&decimal_add(&total, &tax),
        0 - 2, DECIMAL_ROUND_HALF_EVEN);
    let grand_text = match grand {{
        Some(v) => decimal_to_string(&v), None => "?"
    }};
    println("total=" + decimal_to_string(&total)
        + " grand=" + grand_text);
    println("receipt=" + sha256_hex(&grand_text));
    let checkout = "https://shop.example.com/checkout?total="
        + grand_text;
    match url_parse(&checkout) {{
        Some(u) => println("host=" + u.host),
        None => println("bad url")
    }};
    return 0;
}}
"""
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        src_path = Path(td) / "trial.yev"
        exe = Path(td) / "trial"
        src_path.write_text(trial, encoding="utf-8")
        run([str(YEVC), "build", str(src_path), "-o", str(exe)], cwd=ROOT)
        trial_out = run([str(exe)], cwd=ROOT)
    assert "total=19.75 grand=22.71" in trial_out, trial_out
    assert "receipt=" + hashlib.sha256(b"22.71").hexdigest() in trial_out
    assert "host=shop.example.com" in trial_out

    print(f"check_deepen9_stdcore PASSED "
          f"({REF_COUNT[0]} REF comparisons)")


if __name__ == "__main__":
    main()
