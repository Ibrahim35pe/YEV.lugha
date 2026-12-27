#!/usr/bin/env python3
"""Closure21 track C check: stage-9 format units
(encoding/hash/random/decimal/url/toml/xml/ini) declared
limits closed additively.

Independent references: Python hashlib (registry digests,
sizes), decimal with traps disabled (DecimalX), tomllib
(big integers), configparser strict=False + write options,
ElementTree (DTD entity expansion), and from-spec Python
implementations of Z85 (ZeroMQ RFC 32), Crockford base32
and the WHATWG IPv4 parser for the tables below.
"""
import configparser
import hashlib
import io
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import xml.etree.ElementTree as ET
from decimal import Decimal, localcontext

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _tmp_parent():
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = os.path.join(ROOT, "target", "release", "yevc")
if not os.path.exists(YEVC):
    # Worktree without its own build: use the main checkout's.
    YEVC = os.path.expanduser("~/workspace/yev/target/release/yevc")
CHECKS = 0


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if not cond:
        raise AssertionError(f"check failed: {label} {detail}")
    print(f"  ok {CHECKS}: {label}")


def yev(td, name, imports, body):
    path = os.path.join(td, name)
    src = "".join(f'import "{ROOT}/std/{u}.yev";\n' for u in imports)
    src += body
    with open(path, "w") as f:
        f.write(src)
    r = subprocess.run([YEVC, "run", path],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError(f"{name} rc={r.returncode}\n"
                             f"{r.stdout}\n{r.stderr}")
    out = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return out, r.stdout


# ---------- independent oracles ----------
Z85 = ("0123456789abcdefghijklmnopqrstuvwxyz"
       "ABCDEFGHIJKLMNOPQRSTUVWXYZ.-:+=^!/*?&<>()[]{}@%$#")


def z85_enc(data):
    out = ""
    for i in range(0, len(data), 4):
        v = int.from_bytes(data[i:i + 4], "big")
        chunk = ""
        for _ in range(5):
            chunk = Z85[v % 85] + chunk
            v //= 85
        out += chunk
    return out


CROCK = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def crock_enc(data):
    bits = acc = 0
    out = ""
    for b in data:
        acc = (acc << 8) | b
        bits += 8
        while bits >= 5:
            bits -= 5
            out += CROCK[(acc >> bits) & 31]
        acc &= (1 << bits) - 1
    if bits:
        out += CROCK[(acc << (5 - bits)) & 31]
    return out


def main():
    with tempfile.TemporaryDirectory(dir=_tmp_parent()) as td:
        # ----- encoding: Z85 + Crockford -----
        payload = bytes(range(0, 64, 7)) + b"YEV!"
        payload = payload[:len(payload) // 4 * 4]
        yev_bytes = ", ".join(str(b) for b in payload)
        out, _ = yev(td, "enc.yev", ["encoding"], f"""
fn opt(v: Option<String>) -> String {{
    return match v {{ Some(x) => x, None => "none" }};
}}
fn main() -> Int {{
    let bytes: List<Int> = [{yev_bytes}];
    println("z85=" + opt(z85_encode_bytes(&bytes)));
    println("z85rt=" + to_string(opt(z85_decode(
        &opt(z85_encode_bytes(&bytes)))).len()));
    println("z85badlen=" + opt(z85_encode(&"abc")));
    println("z85overflow=" + opt(z85_decode(&"#####")));
    println("z85badchar=" + opt(z85_decode(&"ab\\"cd")));
    println("crock=" + opt(crockford_encode_bytes(&bytes)));
    println("crockhi=" + opt(crockford_encode(&"hi")));
    println("crockalias=" + opt(crockford_decode(&"d1-mg")));
    println("crockbadlen=" + opt(crockford_decode(&"D")));
    println("crockfill=" + opt(crockford_decode(&"D1MH")));
    println("crocku=" + opt(crockford_decode(&"D1MU")));
    return 0;
}}
""")
        check(out["z85"] == z85_enc(payload), "z85 encode vs RFC32 oracle")
        check(out["z85rt"] == str(len(payload)), "z85 roundtrip length")
        check(out["z85badlen"] == "none", "z85 rejects non-multiple-of-4")
        check(out["z85overflow"] == "none", "z85 rejects >0xFFFFFFFF")
        check(out["z85badchar"] == "none", "z85 rejects non-alphabet")
        check(out["crock"] == crock_enc(payload),
              "crockford encode vs oracle")
        check(out["crockhi"] == crock_enc(b"hi") == "D1MG",
              "crockford 'hi'")
        check(out["crockalias"] == "hi",
              "crockford decode case/hyphen-insensitive")
        check(out["crockbadlen"] == "none",
              "crockford rejects impossible length")
        check(out["crockfill"] == "none",
              "crockford rejects non-zero fill bits")
        check(out["crocku"] == "none", "crockford rejects U")

        # ----- hash: registry + weak gate -----
        names = ["md5", "sha1", "sha224", "sha256", "sha384",
                 "sha512", "sha512224", "sha512256", "sha3224",
                 "sha3256", "sha3384", "sha3512", "blake2b",
                 "blake2s"]
        lines = []
        for n in names:
            lines.append(
                f'println("{n}=" + opt(hash_hex_by_name('
                f'&"{n}", &"abc", true)));')
            lines.append(
                f'println("{n}info=" + match '
                f'hash_algorithm_info(&"{n}") {{ '
                f'Some(i) => to_string(i.digest_len) + "/" '
                f'+ to_string(i.block_len) + "/" '
                f'+ to_string(i.weak), '
                f'None => "none" }});')
        out, _ = yev(td, "hash.yev", ["hash"], """
fn opt(v: Option<String>) -> String {
    return match v { Some(x) => x, None => "none" };
}
fn main() -> Int {
""" + "\n".join(lines) + """
    println("md5gated=" + opt(hash_hex_by_name(&"md5", &"abc", false)));
    println("sha1gated=" + opt(hash_hex_by_name(&"SHA-1", &"abc", false)));
    println("sha256open=" + opt(hash_hex_by_name(&"SHA-256", &"abc", false)));
    println("unknown=" + opt(hash_hex_by_name(&"sha999", &"abc", true)));
    println("names=" + to_string(hash_algorithm_names().len()));
    println("md5bytes=" + match md5_digest_bytes(&[97, 98, 99]) {
        Some(d) => opt(hash_digest_hex(&d)), None => "none" });
    println("badbyte=" + match sha512_256_digest_bytes(&[300]) {
        Some(d) => "some", None => "none" });
    println("shake=" + opt(shake128_hex(&"abc", 16)));
    return 0;
}
""")
        pyname = {"sha512224": "sha512_224", "sha512256": "sha512_256",
                  "sha3224": "sha3_224", "sha3256": "sha3_256",
                  "sha3384": "sha3_384", "sha3512": "sha3_512"}
        for n in names:
            h = hashlib.new(pyname.get(n, n), b"abc")
            check(out[n] == h.hexdigest(), f"registry {n} vs hashlib")
            weak = "true" if n in ("md5", "sha1") else "false"
            check(out[n + "info"] ==
                  f"{h.digest_size}/{h.block_size}/{weak}",
                  f"registry {n} info vs hashlib")
        check(out["md5gated"] == "none", "md5 refused without allow_weak")
        check(out["sha1gated"] == "none", "sha1 refused without allow_weak")
        check(out["sha256open"] == hashlib.sha256(b"abc").hexdigest(),
              "sha256 open, name normalised")
        check(out["unknown"] == "none", "unknown algorithm refused")
        check(out["names"] == str(len(names)), "registry name count")
        check(out["md5bytes"] == hashlib.md5(b"abc").hexdigest(),
              "md5_digest_bytes")
        check(out["badbyte"] == "none", "byte-list form validates bytes")
        check(out["shake"] == hashlib.shake_128(b"abc").hexdigest(16),
              "shake128_hex vs hashlib")

        # ----- random: OS CSPRNG surface -----
        out, _ = yev(td, "rand.yev", ["random"], """
fn opt(v: Option<String>) -> String {
    return match v { Some(x) => x, None => "none" };
}
fn main() -> Int {
    let a = opt(rng_secure_hex(64));
    let b = opt(rng_secure_hex(64));
    println("hexlen=" + to_string(a.len()));
    println("hexdiff=" + to_string((a != b)));
    println("uuid=" + opt(rng_secure_uuid_v4()));
    println("bytes=" + match rng_secure_bytes(100) {
        Some(x) => to_string(x.len()), None => "none" });
    println("badn=" + opt(rng_secure_hex(0)));
    println("badrange=" + match rng_secure_range(5, 5) {
        Some(x) => "some", None => "none" });
    var lo_seen = 100;
    var hi_seen = 0 - 1;
    var i = 0;
    var ok = true;
    while i < 2000 {
        match rng_secure_range(3, 10) {
            Some(v) => {
                if v < 3 || v >= 10 { ok = false; }
                if v < lo_seen { lo_seen = v; }
                if v > hi_seen { hi_seen = v; }
            },
            None => { ok = false; }
        };
        i = i + 1;
    }
    println("rangeok=" + to_string(ok));
    println("rangecover=" + to_string(lo_seen) + "-"
        + to_string(hi_seen));
    var xs: List<Int> = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9];
    println("shuffleok=" + to_string(rng_secure_shuffle_ints(&mut xs)));
    var sum = 0;
    i = 0;
    while i < xs.len() { sum = sum + xs[i]; i = i + 1; }
    println("shufflesum=" + to_string(sum));
    println("seeded=" + match rng_new_secure() {
        Some(r) => "some", None => "none" });
    println("u64=" + match rng_secure_u64() {
        Some(v) => "some", None => "none" });
    return 0;
}
""")
        check(out["hexlen"] == "64", "secure hex length")
        check(out["hexdiff"] == "true", "two CSPRNG draws differ")
        check(re.fullmatch(
            r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab]"
            r"[0-9a-f]{3}-[0-9a-f]{12}", out["uuid"]) is not None,
            "secure uuid v4 shape", out["uuid"])
        check(out["bytes"] == "100", "secure bytes length")
        check(out["badn"] == "none" and out["badrange"] == "none",
              "secure surface validates arguments")
        check(out["rangeok"] == "true" and out["rangecover"] == "3-9",
              "secure range bounds and coverage")
        check(out["shuffleok"] == "true" and out["shufflesum"] == "45",
              "secure shuffle is a permutation")
        check(out["seeded"] == "some" and out["u64"] == "some",
              "rng_new_secure / rng_secure_u64")

        # ----- decimal: DecimalX vs decimal (traps off) -----
        exprs = [
            ("add1", "decimalx_add(&p(&\"-0\"), &p(&\"-0\"))",
             lambda D: D("-0") + D("-0")),
            ("add2", "decimalx_add(&p(&\"-0\"), &p(&\"0\"))",
             lambda D: D("-0") + D("0")),
            ("add3", "decimalx_add(&p(&\"Infinity\"), &p(&\"-Infinity\"))",
             lambda D: D("Infinity") + D("-Infinity")),
            ("sub1", "decimalx_sub(&p(&\"1.5\"), &p(&\"1.5\"))",
             lambda D: D("1.5") - D("1.5")),
            ("mul1", "decimalx_mul(&p(&\"-0\"), &p(&\"5\"))",
             lambda D: D("-0") * D("5")),
            ("mul2", "decimalx_mul(&p(&\"Infinity\"), &p(&\"0\"))",
             lambda D: D("Infinity") * D("0")),
            ("mul3", "decimalx_mul(&p(&\"-Infinity\"), &p(&\"-2\"))",
             lambda D: D("-Infinity") * D("-2")),
            ("max1", "decimalx_max(&p(&\"NaN\"), &p(&\"1\"))",
             lambda D: D("NaN").max(D("1"))),
            ("min1", "decimalx_min(&p(&\"-0\"), &p(&\"0\"))",
             lambda D: D("-0").min(D("0"))),
            ("max2", "decimalx_max(&p(&\"-0\"), &p(&\"0\"))",
             lambda D: D("-0").max(D("0"))),
            ("copysign", "decimalx_copy_sign(&p(&\"0\"), &p(&\"-1\"))",
             lambda D: D("0").copy_sign(D("-1"))),
            ("negzero", "p(&\"-0.00\")", lambda D: D("-0.00")),
            ("negnan", "p(&\"-NaN\")", lambda D: D("-NaN")),
        ]
        divs = [
            ("div1", "1", "-0"), ("div2", "-5", "0"),
            ("div3", "0", "0"), ("div4", "Infinity", "Infinity"),
            ("div5", "-1", "Infinity"), ("div6", "-0", "5"),
            ("div7", "1", "3"),
        ]
        lines = []
        for key, yev_expr, _ in exprs:
            lines.append(f'println("{key}=" + s(&({yev_expr})));')
        for key, a, b in divs:
            lines.append(
                f'println("{key}=" + match decimalx_div('
                f'&p(&"{a}"), &p(&"{b}"), 10, 0) {{ '
                f'Some(v) => s(&v), None => "none" }});')
        out, _ = yev(td, "dec.yev", ["decimal"], """
fn p(text: &String) -> DecimalX {
    return match decimalx_parse(text) {
        Some(v) => v,
        None => decimalx_nan(false)
    };
}
fn s(x: &DecimalX) -> String {
    return decimalx_to_string(x);
}
fn main() -> Int {
""" + "\n".join(lines) + """
    println("parseinf=" + s(&p(&" +INF ")));
    println("parsesnan=" + match decimalx_parse(&"sNaN") {
        Some(v) => "some", None => "none" });
    println("total1=" + to_string(decimalx_compare_total(
        &p(&"-NaN"), &p(&"-Infinity"))));
    println("total2=" + to_string(decimalx_compare_total(
        &p(&"-0"), &p(&"0"))));
    println("total3=" + to_string(decimalx_compare_total(
        &p(&"1.0"), &p(&"1.00"))));
    println("total4=" + to_string(decimalx_compare_total(
        &p(&"Infinity"), &p(&"NaN"))));
    println("cmpnan=" + match decimalx_compare(
        &p(&"NaN"), &p(&"1")) {
        Some(c) => "some", None => "none" });
    println("eqnan=" + to_string(decimalx_eq(&p(&"NaN"), &p(&"NaN"))));
    println("eqzero=" + to_string(decimalx_eq(&p(&"-0"), &p(&"0"))));
    println("sqrtneg=" + match decimalx_sqrt(&p(&"-1"), 10, 0) {
        Some(v) => s(&v), None => "none" });
    println("sqrtnegzero=" + match decimalx_sqrt(&p(&"-0"), 10, 0) {
        Some(v) => s(&v), None => "none" });
    println("lnzero=" + match decimalx_ln(&p(&"0"), 10, 0) {
        Some(v) => s(&v), None => "none" });
    println("expneginf=" + match decimalx_exp(
        &p(&"-Infinity"), 10, 0) {
        Some(v) => s(&v), None => "none" });
    println("pow1=" + match decimalx_pow_int(&p(&"NaN"), 0, 10, 0) {
        Some(v) => s(&v), None => "none" });
    println("pow2=" + match decimalx_pow_int(&p(&"-0"), 3, 10, 0) {
        Some(v) => s(&v), None => "none" });
    println("pow3=" + match decimalx_pow_int(&p(&"0"), 0 - 1, 10, 0) {
        Some(v) => s(&v), None => "none" });
    println("checkedinf=" + match decimalx_to_decimal_checked(
        &p(&"Infinity")) {
        Some(v) => "some", None => "none" });
    println("checkednegzero=" + match decimalx_to_decimal_checked(
        &p(&"-0")) {
        Some(v) => decimal_to_string(&v), None => "none" });
    println("finiteunchanged=" + match decimal_parse(&"Infinity") {
        Some(v) => "some", None => "none" });
    return 0;
}
""")
        with localcontext() as ctx:
            ctx.prec = 10
            for trap in list(ctx.traps):
                ctx.traps[trap] = False
            for key, _, py in exprs:
                check(out[key] == str(py(Decimal)),
                      f"decimalx {key} vs decimal", out[key])
            for key, a, b in divs:
                want = Decimal(a) / Decimal(b)
                if key == "div5":
                    # Signed zero; exponent is context-dependent
                    # in Python, 0 in DecimalX (documented).
                    check(out[key] == "-0", "decimalx div5 signed zero")
                else:
                    check(out[key] == str(want),
                          f"decimalx {key} vs decimal", out[key])
            check(out["total1"] ==
                  str(Decimal("-NaN").compare_total(
                      Decimal("-Infinity"))), "compare_total -NaN")
            check(out["total3"] ==
                  str(Decimal("1.0").compare_total(Decimal("1.00"))),
                  "compare_total exponent order")
        check(out["parseinf"] == "Infinity", "decimalx parses +INF")
        check(out["parsesnan"] == "none", "decimalx rejects sNaN")
        check(out["total2"] == "-1" and out["total4"] == "-1",
              "compare_total -0<+0, Inf<NaN")
        check(out["cmpnan"] == "none" and out["eqnan"] == "false"
              and out["eqzero"] == "true", "decimalx ordering with NaN")
        check(out["sqrtneg"] == "NaN" and out["sqrtnegzero"] == "-0",
              "decimalx sqrt specials")
        check(out["lnzero"] == "-Infinity"
              and out["expneginf"] == "0", "decimalx ln/exp specials")
        check(out["pow1"] == "1" and out["pow2"] == "-0"
              and out["pow3"] == "Infinity", "decimalx pow specials")
        check(out["checkedinf"] == "none"
              and out["checkednegzero"] == "0",
              "decimalx_to_decimal_checked")
        check(out["finiteunchanged"] == "none",
              "finite decimal_parse still rejects Infinity")

        # ----- url: WHATWG IPv4 -----
        cases = {
            "0x7f.1": "127.0.0.1", "0177.0.0.1": "127.0.0.1",
            "2130706433": "127.0.0.1", "127.1": "127.0.0.1",
            "127.0.1": "127.0.0.1", "0x7f000001": "127.0.0.1",
            "1.2.3.04": "1.2.3.4", "127.0.0.1.": "127.0.0.1",
            "0": "0.0.0.0", "4294967295": "255.255.255.255",
            "256.1.1.1": "none", "1.2.3.256": "none",
            "1.2.3.4.5": "none", "4294967296": "none",
            "1.2.3.08": "none", "example.com": "none",
            "1..2": "none",
        }
        lines = [f'println("ip{i}=" + opt(url_ipv4_parse_whatwg(&"{h}")));'
                 for i, h in enumerate(cases)]
        out, _ = yev(td, "url.yev", ["url"], """
fn opt(v: Option<String>) -> String {
    return match v { Some(x) => x, None => "none" };
}
fn main() -> Int {
""" + "\n".join(lines) + """
    println("ends1=" + to_string(url_host_ends_in_number(&"256.1.1.1")));
    println("ends2=" + to_string(url_host_ends_in_number(&"example.com")));
    println("ends3=" + to_string(url_host_ends_in_number(&"1.2.3.4a")));
    println("norm1=" + opt(url_whatwg_normalize(&"http://2130706433/")));
    println("norm2=" + opt(url_whatwg_normalize(&"http://256.1.1.1/")));
    println("norm3=" + opt(url_whatwg_normalize(&"http://0x7f.1:80/x")));
    println("norm4=" + opt(url_whatwg_normalize(&"https://example.com/")));
    return 0;
}
""")
        for i, (host, want) in enumerate(cases.items()):
            check(out[f"ip{i}"] == want, f"whatwg ipv4 {host}", out[f"ip{i}"])
        check(out["ends1"] == "true" and out["ends2"] == "false"
              and out["ends3"] == "false", "ends-in-number detection")
        check(out["norm1"] == "http://127.0.0.1/",
              "whatwg normalize integer host")
        check(out["norm2"] == "none",
              "whatwg normalize rejects overflow host")
        check(out["norm3"] == "http://127.0.0.1/x",
              "whatwg normalize hex host + default port")
        check(out["norm4"] == "https://example.com/",
              "whatwg normalize hostname unchanged")

        # ----- toml: big integers vs tomllib -----
        doc = ("a = 9223372036854775808\n"
               "b = -9223372036854775809\n"
               "c = 0xFFFFFFFFFFFFFFFFFF\n"
               "d = 0o7777777777777777777777\n"
               "e = 0b11111111111111111111111111111111111111111111111111111111111111111\n"
               "f = [1, 340282366920938463463374607431768211456]\n"
               "g = 42\n")
        want = tomllib.loads(doc)
        out, _ = yev(td, "toml.yev", ["toml"], """
fn opt(v: Option<String>) -> String {
    return match v { Some(x) => x, None => "none" };
}
fn get_text(doc: &TomlValue, key: &String) -> String {
    return match toml_get(doc, key) {
        Some(v) => opt(toml_as_bigint_string(&v)),
        None => "missing"
    };
}
fn main() -> Int {
    let src = "a = 9223372036854775808\\n"
        + "b = -9223372036854775809\\n"
        + "c = 0xFFFFFFFFFFFFFFFFFF\\n"
        + "d = 0o7777777777777777777777\\n"
        + "e = 0b11111111111111111111111111111111111111111111111111111111111111111\\n"
        + "f = [1, 340282366920938463463374607431768211456]\\n"
        + "g = 42\\n";
    match toml_parse_with_bigints(&src) {
        Ok(doc) => {
            println("a=" + get_text(&doc, &"a"));
            println("b=" + get_text(&doc, &"b"));
            println("c=" + get_text(&doc, &"c"));
            println("d=" + get_text(&doc, &"d"));
            println("e=" + get_text(&doc, &"e"));
            println("g=" + get_text(&doc, &"g"));
            println("kind=" + match toml_get(&doc, &"a") {
                Some(v) => toml_kind_name(v.kind),
                None => "missing" });
            println("fits=" + match toml_get(&doc, &"a") {
                Some(v) => to_string(toml_bigint_fits_int(&v)),
                None => "missing" });
            println("asint=" + match toml_get(&doc, &"a") {
                Some(v) => match toml_as_int(&v) {
                    Some(n) => to_string(n), None => "none" },
                None => "missing" });
            println("cmp=" + match toml_get(&doc, &"b") {
                Some(v) => match toml_integer_compare(
                    &v, &toml_integer(0)) {
                    Some(c) => to_string(c), None => "none" },
                None => "missing" });
            println("checked=" + opt(toml_stringify_checked(&doc)));
            match toml_parse_with_bigints(&toml_stringify(&doc)) {
                Ok(again) => {
                    println("roundtrip=" + to_string(toml_deep_equal(
                        &doc, &again)));
                },
                Err(e) => { println("roundtrip=err"); }
            };
        },
        Err(e) => { println("a=err " + e); }
    };
    println("strict=" + match toml_parse(&"a = 9223372036854775808\\n") {
        Ok(v) => "ok", Err(e) => "err" });
    println("builder=" + match toml_bigint(&"0x1_0000_0000_0000_0000") {
        Some(v) => opt(toml_as_bigint_string(&v)), None => "none" });
    println("builderbad=" + match toml_bigint(&"0123") {
        Some(v) => "some", None => "none" });
    println("asfloat=" + match toml_bigint(&"100000000000000000000") {
        Some(v) => match toml_as_float(&v) {
            Some(f) => to_string((f == 1e20)), None => "none" },
        None => "none" });
    return 0;
}
""")
        for key in "abcdeg":
            check(out[key] == str(want[key]),
                  f"toml bigint {key} vs tomllib", out.get(key))
        check(out["kind"] == "bigint" and out["fits"] == "false"
              and out["asint"] == "none", "toml bigint kind/fits/as_int")
        check(out["cmp"] == "-1", "toml integer compare across kinds")
        check("a = 9223372036854775808" in out["checked"],
              "toml stringify_checked emits bigint")
        check(out["roundtrip"] == "true", "toml bigint roundtrip")
        check(out["strict"] == "err",
              "toml_parse still refuses overflow")
        check(out["builder"] == str(0x10000000000000000),
              "toml_bigint builder hex+underscores")
        check(out["builderbad"] == "none",
              "toml_bigint builder rejects leading zeros")
        check(out["asfloat"] == "true", "toml bigint as_float")

        # ----- xml: internal DTD entities vs ElementTree -----
        docs = {
            "basic": ('<!DOCTYPE r [<!ENTITY who "Ibrahim">]>'
                      "<r>hello &who;</r>"),
            "nested": ('<!DOCTYPE r [<!ENTITY a "x&b;y">'
                       '<!ENTITY b "B">]><r>&a;</r>'),
            "attr": ('<!DOCTYPE r [<!ENTITY v "42">]>'
                     '<r a="n=&v;"/>'),
            "charref": ('<!DOCTYPE r [<!ENTITY e "&#65;&#38;#60;">]>'
                        "<r>&e;</r>"),
            "firstwins": ('<!DOCTYPE r [<!ENTITY a "first">'
                          '<!ENTITY a "second">]><r>&a;</r>'),
            "elementdecl": ('<!DOCTYPE r [<!ELEMENT r (#PCDATA)>'
                            '<!ENTITY a "ok">]><r>&a;</r>'),
        }
        lines = []
        for i, (key, doc_text) in enumerate(docs.items()):
            esc = doc_text.replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f"""
    match xml_parse_dtd(&"{esc}") {{
        Ok(root) => {{
            println("{key}=" + xml_text_content(&root)
                + "|" + match xml_attr(&root, &"a") {{
                    Some(v) => v, None => "-" }});
        }},
        Err(e) => {{ println("{key}=err"); }}
    }};""")
        out, _ = yev(td, "xml.yev", ["xml"], """
fn main() -> Int {
""" + "\n".join(lines) + """
    println("external=" + match xml_parse_dtd(
        &"<!DOCTYPE r [<!ENTITY x SYSTEM \\"file:///etc/passwd\\">]><r>&x;</r>") {
        Ok(v) => "ok", Err(e) => "err" });
    println("param=" + match xml_parse_dtd(
        &"<!DOCTYPE r [<!ENTITY % p \\"x\\">]><r/>") {
        Ok(v) => "ok", Err(e) => "err" });
    println("recursive=" + match xml_parse_dtd(
        &"<!DOCTYPE r [<!ENTITY a \\"&b;\\"><!ENTITY b \\"&a;\\">]><r>&a;</r>") {
        Ok(v) => "ok", Err(e) => "err" });
    println("undefined=" + match xml_parse_dtd(
        &"<!DOCTYPE r [<!ENTITY a \\"x\\">]><r>&nope;</r>") {
        Ok(v) => "ok", Err(e) => "err" });
    println("markup=" + match xml_parse_dtd(
        &"<!DOCTYPE r [<!ENTITY a \\"<b>x</b>\\">]><r>&a;</r>") {
        Ok(v) => "ok", Err(e) => "err" });
    println("laughs=" + match xml_parse_dtd_limited(
        &"<!DOCTYPE r [<!ENTITY a \\"0123456789\\"><!ENTITY b \\"&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;\\"><!ENTITY c \\"&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;\\"><!ENTITY d \\"&c;&c;&c;&c;&c;&c;&c;&c;&c;&c;\\">]><r>&d;</r>",
        0 - 1, 256, 500) {
        Ok(v) => "ok", Err(e) => "err" });
    println("laughsok=" + match xml_parse_dtd(
        &"<!DOCTYPE r [<!ENTITY a \\"0123456789\\"><!ENTITY b \\"&a;&a;\\">]><r>&b;</r>") {
        Ok(v) => xml_text_content(&v), Err(e) => "err" });
    println("strict=" + match xml_parse(
        &"<!DOCTYPE r [<!ENTITY a \\"x\\">]><r>&a;</r>") {
        Ok(v) => "ok", Err(e) => "err" });
    println("predefined=" + match xml_parse_dtd(
        &"<!DOCTYPE r [<!ENTITY amp \\"HACKED\\">]><r>a &amp; b</r>") {
        Ok(v) => xml_text_content(&v), Err(e) => "err" });
    return 0;
}
""")
        for key, doc_text in docs.items():
            root = ET.fromstring(doc_text)
            want = (root.text or "") + "|" + root.attrib.get("a", "-")
            check(out[key] == want, f"xml dtd {key} vs ElementTree",
                  out.get(key))
        for key in ("external", "param", "recursive", "undefined",
                    "markup", "laughs", "strict"):
            check(out[key] == "err", f"xml dtd refuses {key}")
        check(out["laughsok"] == "01234567890123456789",
              "xml dtd modest expansion within budget")
        check(out["predefined"] == "a & b",
              "xml predefined entity cannot be overridden")

        # ----- ini: lenient + writer options vs configparser -----
        src = "[s]\nk = 1\nk = 2\n[s]\nj = 3\n[DEFAULT]\nd = x\n"
        cp = configparser.ConfigParser(strict=False)
        cp.read_string(src)
        out, stdout = yev(td, "ini.yev", ["ini"], """
fn opt(v: Option<String>) -> String {
    return match v { Some(x) => x, None => "none" };
}
fn main() -> Int {
    match ini_parse_lenient(&"[s]\\nk = 1\\nk = 2\\n[s]\\nj = 3\\n[DEFAULT]\\nd = x\\n") {
        Ok(cfg) => {
            println("k=" + opt(ini_get(&cfg, &"s", &"k")));
            println("j=" + opt(ini_get(&cfg, &"s", &"j")));
            println("d=" + opt(ini_get(&cfg, &"s", &"d")));
            println("tight=[" + ini_format_with_options(&cfg, 61, false) + "]");
            println("colon=[" + ini_format_with_options(&cfg, 58, true) + "]");
        },
        Err(e) => { println("k=err"); }
    };
    println("strict=" + match ini_parse(&"[s]\\nk = 1\\nk = 2\\n") {
        Ok(v) => "ok", Err(e) => "err" });
    match ini_parse_lenient(&"[s]\\nk = one\\n    two\\nk = last\\n") {
        Ok(cfg) => {
            println("cont=" + opt(ini_get(&cfg, &"s", &"k")));
        },
        Err(e) => { println("cont=err"); }
    };
    match ini_parse(&"[s]\\na = 1\\n") {
        Ok(cfg) => {
            println("baddelim=[" + ini_format_with_options(&cfg, 59, true) + "]");
        },
        Err(e) => { println("baddelim=err"); }
    };
    return 0;
}
""")
        check(out["k"] == cp["s"]["k"] == "2",
              "ini lenient duplicate option last wins")
        check(out["j"] == cp["s"]["j"] == "3",
              "ini lenient duplicate section merges")
        check(out["d"] == cp["s"]["d"] == "x",
              "ini lenient DEFAULT fallback")
        buf = io.StringIO()
        cp.write(buf, space_around_delimiters=False)
        check("k=2" in stdout and "k=2" in buf.getvalue(),
              "ini format tight delimiters vs configparser")
        check("k : 2" in stdout, "ini format colon delimiter")
        check(out["strict"] == "err",
              "ini_parse still strict by default")
        check(out["cont"] == "last",
              "ini lenient continuation then override")
        check(out["baddelim"] == "[]",
              "ini format refuses non-delimiter byte")

    print(f"check_closure21_c: {CHECKS} checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
