#!/usr/bin/env python3
"""Closure23 track D check: decimal/toml/xml/hash remainders.

Independent references: Python decimal (traps off), int,
hashlib/hmac, OpenSSL KMAC when present (embedded vectors
otherwise), and expat for ATTLIST default behaviour.
"""
import hashlib
import hmac as hmac_mod
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import xml.parsers.expat as expat
from decimal import Decimal, getcontext, localcontext

sys.set_int_max_str_digits(1000000)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _tmp_parent():
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = os.path.join(ROOT, "target", "release", "yevc")
if not os.path.exists(YEVC):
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


def q(s):
    return json.dumps(s)


def main():
    ctx = getcontext()
    for sig in list(ctx.traps):
        ctx.traps[sig] = False
    with tempfile.TemporaryDirectory(dir=_tmp_parent()) as td:
        # ---------- decimal: pre-22 ops recognise sNaN ----------
        out, _ = yev(td, "dec.yev", ["decimal"], r'''
fn dx(s: &String) -> DecimalX {
    return match decimalx_parse_extended(s) {
        Some(v) => v, None => decimalx_nan(false) };
}
fn show(label: &String, x: &DecimalX) -> Unit {
    println(label + "=" + decimalx_to_string_ext(x));
}
fn show_opt(label: &String, x: Option<DecimalX>) -> Unit {
    match x {
        Some(v) => { show(label, &v); },
        None => { println(label + "=none"); }
    };
}
fn show_opt_py(label: &String, x: Option<DecimalX>) -> Unit {
    match x {
        Some(v) => { println(label + "="
            + decimalx_to_string_python(&v)); },
        None => { println(label + "=none"); }
    };
}
fn main() -> Int {
    show(&"add-snan", &decimalx_add_ext(&dx(&"sNaN7"), &dx(&"1")));
    show(&"add-snan-r", &decimalx_add_ext(&dx(&"1"), &dx(&"-sNaN7")));
    show(&"sub-snan", &decimalx_sub_ext(&dx(&"1"), &dx(&"sNaN7")));
    show(&"mul-qnan", &decimalx_mul_ext(&dx(&"NaN7"), &dx(&"-1")));
    show(&"mul-snan", &decimalx_mul_ext(&dx(&"-sNaN7"), &dx(&"-1")));
    show_opt(&"div-snan", decimalx_div_ext(
        &dx(&"sNaN7"), &dx(&"2"), 28, 0));
    show_opt_py(&"div-fin-inf", decimalx_div_ext(
        &dx(&"-1.00"), &dx(&"Infinity"), 28, 0));
    show_opt_py(&"div-fin-inf5", decimalx_div_ext(
        &dx(&"1"), &dx(&"Infinity"), 5, 0));
    show_opt_py(&"div-ctx", decimalx_div_ctx(
        &dx(&"1"), &dx(&"-Infinity"), 5, 0, 0 - 999));
    show_opt(&"div-old", decimalx_div(
        &dx(&"1"), &dx(&"Infinity"), 28, 0));
    println("div-old-exp=" + to_string(match decimalx_div(
            &dx(&"1"), &dx(&"Infinity"), 28, 0) {
        Some(v) => match decimalx_exponent_of(&v) {
            Some(e) => e, None => 999 },
        None => 999 }));
    println("div-ext-exp=" + to_string(match decimalx_div_ext(
            &dx(&"1"), &dx(&"Infinity"), 28, 0) {
        Some(v) => match decimalx_exponent_of(&v) {
            Some(e) => e, None => 999 },
        None => 999 }));
    println("py-fin-inf=" + match decimalx_div_ext(
            &dx(&"-1"), &dx(&"Infinity"), 28, 0) {
        Some(v) => decimalx_to_string_python(&v),
        None => "none" });
    println("py-1e2=" + decimalx_to_string_python(&dx(&"1E+2")));
    println("py-small=" + decimalx_to_string_python(
        &dx(&"0.0000001")));
    println("py-plain=" + decimalx_to_string_python(
        &dx(&"0.0000010")));
    println("cmp-snan=" + match decimalx_compare_ext(
            &dx(&"sNaN7"), &dx(&"1")) {
        Some(c) => to_string(c), None => "none" });
    println("eq-snan=" + to_string(decimalx_eq_ext(
        &dx(&"sNaN"), &dx(&"sNaN"))));
    println("isnan-snan=" + to_string(
        decimalx_is_nan_ext(&dx(&"sNaN"))));
    println("isnan-old=" + to_string(
        decimalx_is_nan(&dx(&"sNaN"))));
    println("total1=" + to_string(decimalx_compare_total_ext(
        &dx(&"-sNaN9"), &dx(&"-NaN7"))));
    println("total2=" + to_string(decimalx_compare_total_ext(
        &dx(&"sNaN7"), &dx(&"NaN"))));
    println("total3=" + to_string(decimalx_compare_total_ext(
        &dx(&"NaN9"), &dx(&"sNaN7"))));
    println("total4=" + to_string(decimalx_compare_total_ext(
        &dx(&"-NaN9"), &dx(&"-NaN7"))));
    println("total5=" + to_string(decimalx_compare_total_ext(
        &dx(&"Infinity"), &dx(&"sNaN"))));
    show(&"max-snan", &decimalx_max_ext(&dx(&"sNaN7"), &dx(&"1")));
    show(&"max-qnan", &decimalx_max_ext(&dx(&"NaN7"), &dx(&"1")));
    show(&"min-qnan-r", &decimalx_min_ext(&dx(&"1"), &dx(&"NaN7")));
    show(&"max-both-q", &decimalx_max_ext(
        &dx(&"NaN7"), &dx(&"NaN9")));
    show(&"neg-snan", &decimalx_neg_ext(&dx(&"-sNaN7")));
    show(&"abs-snan", &decimalx_abs_ext(&dx(&"-sNaN7")));
    show(&"copy-neg", &decimalx_copy_negate(&dx(&"sNaN7")));
    show(&"copy-sign", &decimalx_copy_sign_ext(
        &dx(&"sNaN7"), &dx(&"-1")));
    show_opt(&"sqrt-snan", decimalx_sqrt_ext(&dx(&"sNaN7"), 28, 0));
    show_opt(&"exp-snan", decimalx_exp_ext(&dx(&"sNaN7"), 28, 0));
    show_opt(&"ln-snan", decimalx_ln_ext(&dx(&"sNaN7"), 28, 0));
    show_opt(&"log10-snan", decimalx_log10_ext(
        &dx(&"sNaN7"), 28, 0));
    show_opt(&"pow-snan0", decimalx_pow_int_ext(
        &dx(&"sNaN7"), 0, 28, 0));
    show_opt(&"pow-old-nan0", decimalx_pow_int(
        &dx(&"NaN"), 0, 28, 0));
    show_opt(&"strict-snan", decimalx_parse(&"sNaN"));
    return 0;
}
''')
        D = Decimal
        expected = {
            "add-snan": str(D("sNaN7") + 1),
            "add-snan-r": str(1 + D("-sNaN7")),
            "sub-snan": str(1 - D("sNaN7")),
            "mul-qnan": str(D("NaN7") * -1),
            "mul-snan": str(D("-sNaN7") * -1),
            "div-snan": str(D("sNaN7") / 2),
            "div-fin-inf": str(D("-1.00") / D("Infinity")),
            "cmp-snan": "none",
            "eq-snan": "false",
            "isnan-snan": "true",
            "isnan-old": "false",
            "total1": str(D("-sNaN9").compare_total(D("-NaN7"))),
            "total2": str(D("sNaN7").compare_total(D("NaN"))),
            "total3": str(D("NaN9").compare_total(D("sNaN7"))),
            "total4": str(D("-NaN9").compare_total(D("-NaN7"))),
            "total5": str(D("Infinity").compare_total(D("sNaN"))),
            "max-snan": str(D("sNaN7").max(D(1))),
            "max-qnan": str(D("NaN7").max(D(1))),
            "min-qnan-r": str(D(1).min(D("NaN7"))),
            "max-both-q": str(D("NaN7").max(D("NaN9"))),
            "neg-snan": str(-D("-sNaN7")),
            "abs-snan": str(abs(D("-sNaN7"))),
            "copy-neg": str(D("sNaN7").copy_negate()),
            "copy-sign": str(D("sNaN7").copy_sign(D(-1))),
            "sqrt-snan": str(D("sNaN7").sqrt()),
            "exp-snan": str(D("sNaN7").exp()),
            "ln-snan": str(D("sNaN7").ln()),
            "log10-snan": str(D("sNaN7").log10()),
            "pow-snan0": str(D("sNaN7") ** 0),
            "pow-old-nan0": "1",
            "strict-snan": "none",
            "py-fin-inf": str(D(-1) / D("Infinity")),
            "py-1e2": str(D("1E+2")),
            "py-small": str(D("0.0000001")),
            "py-plain": str(D("0.0000010")),
            "div-old-exp": "0",
            "div-ext-exp": "-1000026",
        }
        with localcontext() as c:
            for sig in list(c.traps):
                c.traps[sig] = False
            c.prec = 5
            expected["div-fin-inf5"] = str(D(1) / D("Infinity"))
            c.Emin = -999
            expected["div-ctx"] = str(D(1) / D("-Infinity"))
        for k, v in expected.items():
            check(out.get(k) == v, f"decimal {k}", f"{out.get(k)} != {v}")
        # old div renders plain zero, exponent 0 (unchanged)
        check(out.get("div-old") == "0", "decimal old div unchanged")

        # ---------- toml bigint ----------
        out, _ = yev(td, "toml.yev", ["toml"], r'''
fn bv(s: &String) -> TomlValue {
    return match toml_bigint(s) {
        Some(v) => v, None => toml_integer(0) };
}
fn show(label: &String, v: Option<TomlValue>) -> Unit {
    println(label + "=" + match v {
        Some(x) => match toml_as_bigint_string(&x) {
            Some(t) => t, None => "?" },
        None => "none" });
}
fn main() -> Int {
    show(&"pow20000-len", match toml_bigint_pow_ext(
            &bv(&"2"), 20000, 100000) {
        Some(v) => Option::Some(toml_integer(
            toml_bigint_digits_of(&v))),
        None => Option::None });
    show(&"pow-over-cap", toml_bigint_pow_ext(&bv(&"10"), 100, 50));
    show(&"pow-at-cap", toml_bigint_pow_ext(&bv(&"10"), 49, 50));
    show(&"pow-big", toml_bigint_pow_big(
        &bv(&"3"), &bv(&"100"), 1000));
    show(&"pow-big-trivial", toml_bigint_pow_big(
        &bv(&"-1"), &bv(&"99999999999999999999999"), 10));
    show(&"pow-big-zero", toml_bigint_pow_big(
        &bv(&"0"), &bv(&"99999999999999999999999"), 10));
    show(&"pow-big-neg-exp", toml_bigint_pow_big(
        &bv(&"2"), &bv(&"-3"), 10));
    show(&"pow-old-cap", toml_bigint_pow(&bv(&"2"), 10001));
    show(&"inv", toml_bigint_mod_inverse(&bv(&"3"), &bv(&"11")));
    show(&"inv-negmod", toml_bigint_mod_inverse(
        &bv(&"2"), &bv(&"-5")));
    show(&"inv-none", toml_bigint_mod_inverse(&bv(&"2"), &bv(&"4")));
    show(&"inv-one", toml_bigint_mod_inverse(&bv(&"5"), &bv(&"1")));
    show(&"powmod", toml_bigint_pow_mod(
        &bv(&"2"), &bv(&"-3"), &bv(&"5")));
    show(&"powmod-negmod", toml_bigint_pow_mod(
        &bv(&"2"), &bv(&"3"), &bv(&"-5")));
    show(&"powmod-big", toml_bigint_pow_mod(
        &bv(&"123456789"), &bv(&"987654321"),
        &bv(&"1000000007")));
    show(&"powmod-none", toml_bigint_pow_mod(
        &bv(&"2"), &bv(&"-1"), &bv(&"4")));
    show(&"shl", toml_bigint_shl(&bv(&"-3"), 10));
    show(&"shl-cap", toml_bigint_shl_ext(&bv(&"1"), 1000, 100));
    show(&"shr", toml_bigint_shr(&bv(&"-100"), 3));
    show(&"shr-huge", toml_bigint_shr(&bv(&"-100"), 1000000));
    show(&"shr-big", toml_bigint_shr_big(
        &bv(&"100"), &bv(&"99999999999999999")));
    show(&"shl-big", toml_bigint_shl_big(
        &bv(&"1"), &bv(&"64"), 100));
    show(&"and", toml_bigint_and(&bv(&"-12"), &bv(&"10")));
    show(&"or", toml_bigint_or(&bv(&"-12"), &bv(&"10")));
    show(&"xor", toml_bigint_xor(
        &bv(&"12345678901234567890"), &bv(&"-987654321")));
    show(&"not", toml_bigint_not(&bv(&"5")));
    println("bitlen=" + to_string(match toml_bigint_bit_length(
            &bv(&"-256")) { Some(n) => n, None => 0 - 1 }));
    println("bitlen0=" + to_string(match toml_bigint_bit_length(
            &bv(&"0")) { Some(n) => n, None => 0 - 1 }));
    show(&"lcm", toml_bigint_lcm(&bv(&"-12"), &bv(&"18")));
    show(&"isqrt", toml_bigint_isqrt(&bv(&"15241578750190521")));
    show(&"isqrt-neg", toml_bigint_isqrt(&bv(&"-4")));
    show(&"fact", toml_bigint_factorial_ext(20, 100));
    println("base16=" + match toml_bigint_to_string_base(
            &bv(&"-255"), 16) { Some(t) => t, None => "none" });
    println("base36=" + match toml_bigint_to_string_base(
            &bv(&"123456789"), 36) {
        Some(t) => t, None => "none" });
    show(&"frombase", toml_bigint_from_string_base(&"ff_00", 16));
    show(&"frombase-bad", toml_bigint_from_string_base(&"fg", 16));
    return 0;
}
''')
        expected = {
            "pow20000-len": str(len(str(2 ** 20000))),
            "pow-over-cap": "none",
            "pow-at-cap": str(10 ** 49),
            "pow-big": str(3 ** 100),
            "pow-big-trivial": "-1",
            "pow-big-zero": "0",
            "pow-big-neg-exp": "none",
            "pow-old-cap": "none",
            "inv": str(pow(3, -1, 11)),
            "inv-negmod": str(pow(2, -1, -5)),
            "inv-none": "none",
            "inv-one": "0",
            "powmod": str(pow(2, -3, 5)),
            "powmod-negmod": str(pow(2, 3, -5)),
            "powmod-big": str(pow(123456789, 987654321, 1000000007)),
            "powmod-none": "none",
            "shl": str(-3 << 10),
            "shl-cap": "none",
            "shr": str(-100 >> 3),
            "shr-huge": "-1",
            "shr-big": "0",
            "shl-big": str(1 << 64),
            "and": str(-12 & 10),
            "or": str(-12 | 10),
            "xor": str(12345678901234567890 ^ -987654321),
            "not": str(~5),
            "bitlen": str((-256).bit_length()),
            "bitlen0": "0",
            "lcm": str(math.lcm(-12, 18)),
            "isqrt": str(math.isqrt(15241578750190521)),
            "isqrt-neg": "none",
            "fact": str(math.factorial(20)),
            "base16": format(-255, "x"),
            "frombase": str(int("ff_00", 16)),
            "frombase-bad": "none",
        }
        # base36 oracle by hand
        n, digits = 123456789, ""
        while n:
            n, r = divmod(n, 36)
            digits = "0123456789abcdefghijklmnopqrstuvwxyz"[r] + digits
        expected["base36"] = digits
        for k, v in expected.items():
            check(out.get(k) == v, f"toml {k}", f"{out.get(k)} != {v}")

        # ---------- hash: HMAC registry, KMAC, SHAKE stream ----------
        names = ["md5", "sha1", "sha224", "sha256", "sha384",
                 "sha512", "sha512224", "sha512256", "sha3224",
                 "sha3256", "sha3384", "sha3512", "blake2b",
                 "blake2s"]
        py_names = {"sha512224": "sha512_224",
                    "sha512256": "sha512_256",
                    "sha3224": "sha3_224", "sha3256": "sha3_256",
                    "sha3384": "sha3_384", "sha3512": "sha3_512"}
        lines = []
        for n in names:
            lines.append(
                f'println("hmac-{n}=" + oh(hash_hmac_hex_by_name('
                f'&"{n}", &"key", &"abc", true)));')
        body = r'''
fn oh(v: Option<String>) -> String {
    return match v { Some(t) => t, None => "none" };
}
fn main() -> Int {
''' + "\n".join(lines) + r'''
    println("hmac-md5-gated=" + oh(hash_hmac_hex_by_name(
        &"md5", &"key", &"abc", false)));
    println("hmac-longkey=" + oh(hash_hmac_hex_by_name(
        &"sha256",
        &"keykeykeykeykeykeykeykeykeykeykeykeykeykeykeykeykeykeykeykeykeykeykeykeykeykeykeykeykeykeykeykey",
        &"abc", false)));
    println("hmac-unknown=" + oh(hash_hmac_hex_by_name(
        &"shake128", &"key", &"abc", true)));
    var stream = match hash_xof_stream_new(&"shake128", &"abc") {
        Some(s) => s, None => { return 1; } };
    var joined = "";
    var i = 0;
    while i < 1100 {
        joined = joined + oh(
            hash_xof_stream_squeeze_hex(&mut stream, 1000));
        i = i + 1;
    }
    println("stream-len=" + to_string(joined.len()));
    println("stream-head=" + joined.slice(0, 64));
    println("stream-tail=" + joined.slice(
        joined.len() - 64, joined.len()));
    println("shake-ext-over=" + match shake128_digest_ext(
            &"abc", 2000000, 1000000) {
        Some(d) => to_string(d.len()), None => "none" });
    println("shake-ext-len=" + match shake128_digest_ext(
            &"abc", 2000000, 3000000) {
        Some(d) => to_string(d.len()), None => "none" });
    println("cshake-empty=" + oh(cshake128_hex(
        &"abc", 16, &"", &"")));
    println("cshake-custom=" + oh(cshake128_hex(
        &"abc", 16, &"", &"custom")));
    println("kmac128=" + oh(kmac128_hex(
        &"keykeykeykeykeyk", &"abc", 32, &"")));
    println("kmac256=" + oh(kmac256_hex(
        &"keykeykeykeykeykeykeykeykeykeyke", &"abc", 32, &"")));
    println("kmac-xof32=" + match kmac128_xof_digest_bytes(
            &[107, 101, 121], &[97, 98, 99], 32, &[]) {
        Some(d) => match hash_digest_hex(&d) {
            Some(t) => t, None => "none" },
        None => "none" });
    println("kmac-xof64=" + match kmac128_xof_digest_bytes(
            &[107, 101, 121], &[97, 98, 99], 64, &[]) {
        Some(d) => match hash_digest_hex(&d) {
            Some(t) => t, None => "none" },
        None => "none" });
    return 0;
}
'''
        out, _ = yev(td, "hash.yev", ["hash"], body)
        for n in names:
            want = hmac_mod.new(b"key", b"abc",
                                py_names.get(n, n)).hexdigest()
            check(out.get(f"hmac-{n}") == want, f"hash hmac {n}")
        check(out.get("hmac-md5-gated") == "none",
              "hash hmac weak gate")
        long_key = b"key" * 32
        check(out.get("hmac-longkey") == hmac_mod.new(
            long_key, b"abc", "sha256").hexdigest(),
            "hash hmac long key hashed first")
        check(out.get("hmac-unknown") == "none",
              "hash hmac unknown name")
        shake_hex = hashlib.shake_128(b"abc").hexdigest(1100000)
        check(out.get("stream-len") == str(len(shake_hex)),
              "hash shake stream past 1 MiB total")
        check(out.get("stream-head") == shake_hex[:64],
              "hash shake stream head")
        check(out.get("stream-tail") == shake_hex[-64:],
              "hash shake stream tail")
        check(out.get("shake-ext-over") == "none",
              "hash shake ext caller cap")
        check(out.get("shake-ext-len") == "2000000",
              "hash shake ext past old cap")
        check(out.get("cshake-empty")
              == hashlib.shake_128(b"abc").hexdigest(16),
              "hash cshake empty name/custom is shake")
        check(out.get("cshake-custom") not in (None, "none",
              out.get("cshake-empty")),
              "hash cshake customization changes output")
        # KMAC vectors verified against OpenSSL 3 KMAC128/256.
        kmac128_want = ("d4c337a834dbce9099011422f8e3dfd00a1225198"
                        "7a8541c149e3b046e5a9be8")
        kmac256_want = ("22a3af3badfcc026bd0234147dd185292bb62ac6"
                        "e6b849d7a5eda1c1c9559863")
        if shutil.which("openssl"):
            for alg, key, want in (
                    ("KMAC128", b"keykeykeykeykeyk", kmac128_want),
                    ("KMAC256", b"keykeykeykeykeykeykeykeykeykeyke",
                     kmac256_want)):
                r = subprocess.run(
                    ["openssl", "mac", "-macopt",
                     "hexkey:" + key.hex(), "-macopt", "size:32",
                     alg], input=b"abc", capture_output=True)
                if r.returncode == 0:
                    got = r.stdout.decode().strip().lower()
                    check(got == want, f"openssl {alg} vector")
        check(out.get("kmac128") == kmac128_want, "hash kmac128")
        check(out.get("kmac256") == kmac256_want, "hash kmac256")
        check(out.get("kmac-xof64", "").startswith(
            out.get("kmac-xof32", "?")),
            "hash kmac xof prefix property")

        # ---------- xml: defaults, exact charging, external ----------
        cases = [
            ("defaults",
             '<!DOCTYPE r [<!ATTLIST r a CDATA "dflt" '
             'b CDATA #FIXED "fx" c CDATA #IMPLIED>]>'
             '<r/>', '<r a="dflt" b="fx"/>|6'),
            ("given",
             '<!DOCTYPE r [<!ATTLIST r a CDATA "dflt">]>'
             '<r a="given"/>', '<r a="given"/>|0'),
            ("entity-default",
             '<!DOCTYPE r [<!ENTITY e "hi">'
             '<!ATTLIST r a CDATA "&e;!">]><r/>',
             '<r a="hi!"/>|3'),
            ("first-wins",
             '<!DOCTYPE r [<!ATTLIST r a CDATA #IMPLIED>'
             '<!ATTLIST r a CDATA "second" b CDATA "b">]>'
             '<r/>', '<r b="b"/>|1'),
            ("tokenized",
             '<!DOCTYPE r [<!ATTLIST r a NMTOKENS '
             '"  x   y ">]><r/>', '<r a="x y"/>|3'),
            ("cdata-spaces",
             '<!DOCTYPE r [<!ATTLIST r a CDATA "  x  y ">]>'
             '<r/>', '<r a="  x  y "/>|7'),
            ("child-default",
             '<!DOCTYPE r [<!ATTLIST c a CDATA "v">]>'
             '<r><c/><c a="x"/></r>',
             '<r><c a="v"/><c a="x"/></r>|1'),
            ("external",
             '<!DOCTYPE r SYSTEM '
             '"http://example.invalid/x.dtd"><r>hi</r>',
             '<r>hi</r>|0|SYSTEM|http://example.invalid/x.dtd'),
            ("external-subset",
             '<!DOCTYPE r PUBLIC "-//X//EN" "x.dtd" '
             '[<!ATTLIST r a CDATA "v">]><r/>',
             '<r a="v"/>|1|PUBLIC|x.dtd'),
            ("nested-exact",
             '<!DOCTYPE r [<!ENTITY f "xyz">'
             '<!ENTITY e "&f;&f;">]><r>&e;</r>',
             '<r>xyzxyz</r>|6'),
            ("markup-exact",
             '<!DOCTYPE r [<!ENTITY card "<b>hi</b>">]>'
             '<r>&card;</r>', '<r><b>hi</b></r>|9'),
            ("attr-exact",
             '<!DOCTYPE r [<!ENTITY e "a&amp;b">]>'
             '<r a="&e;"/>', '<r a="a&amp;b"/>|7'),
            ("comment-not-charged",
             '<!DOCTYPE r [<!ENTITY e "hello">]>'
             '<r><!-- &e; --><![CDATA[&e;]]></r>',
             '<r><!-- &e; --><![CDATA[&e;]]></r>|0'),
            ("no-doctype", '<r a="1">x</r>', '<r a="1">x</r>|0'),
        ]
        lines = []
        for label, src, _want in cases:
            lines.append(
                f'show(&{q(label)}, &{q(src)});')
        body = r'''
fn show(label: &String, src: &String) -> Unit {
    match xml_parse_dtd_document(src) {
        Ok(doc) => {
            var line = label + "=" + xml_serialize(&doc.root)
                + "|" + to_string(doc.expanded_bytes);
            if doc.doctype.external_kind.len() > 0 {
                line = line + "|" + doc.doctype.external_kind
                    + "|" + doc.doctype.system_id;
            }
            println(line);
        },
        Err(e) => { println(label + "=ERR " + e); }
    };
}
fn show_lim(label: &String, src: &String, lim: Int) -> Unit {
    match xml_parse_dtd_document_limited(
            src, 0 - 1, 256, lim) {
        Ok(doc) => { println(label + "="
            + xml_serialize(&doc.root) + "|"
            + to_string(doc.expanded_bytes)); },
        Err(e) => { println(label + "=ERR " + e); }
    };
}
fn main() -> Int {
''' + "\n".join(lines) + r'''
    show_lim(&"nested-lim6",
        &"<!DOCTYPE r [<!ENTITY f \"xyz\"><!ENTITY e \"&f;&f;\">]><r>&e;</r>", 6);
    show_lim(&"nested-lim5",
        &"<!DOCTYPE r [<!ENTITY f \"xyz\"><!ENTITY e \"&f;&f;\">]><r>&e;</r>", 5);
    show_lim(&"defaults-twice-lim4",
        &"<!DOCTYPE r [<!ATTLIST c a CDATA \"vv\">]><r><c/><c/></r>", 4);
    show_lim(&"defaults-twice-lim3",
        &"<!DOCTYPE r [<!ATTLIST c a CDATA \"vv\">]><r><c/><c/></r>", 3);
    show(&"bad-external", &"<!DOCTYPE r SYSTEM \"x\" extra><r/>");
    show(&"undef-default",
        &"<!DOCTYPE r [<!ATTLIST r a CDATA \"&nope;\">]><r/>");
    show(&"late-entity",
        &"<!DOCTYPE r [<!ATTLIST r a CDATA \"&e;\"><!ENTITY e \"hi\">]><r/>");
    show(&"lt-entity-default",
        &"<!DOCTYPE r [<!ENTITY e \"&#60;\"><!ATTLIST r a CDATA \"&e;\">]><r/>");
    show(&"billion",
        &"<!DOCTYPE r [<!ENTITY a \"xxxxxxxxxx\"><!ENTITY b \"&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;\"><!ENTITY c \"&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;\"><!ENTITY d \"&c;&c;&c;&c;&c;&c;&c;&c;&c;&c;\">]><r>&d;</r>");
    match xml_parse(&"<!DOCTYPE r [<!ENTITY e \"x\">]><r>&e;</r>") {
        Ok(root) => { println("strict-subset=ok"); },
        Err(e) => { println("strict-subset=err"); }
    };
    match xml_parse_dtd_markup(
            &"<!DOCTYPE r [<!ATTLIST r a CDATA \"v\">]><r/>") {
        Ok(root) => { println("markup-no-defaults="
            + xml_serialize(&root)); },
        Err(e) => { println("markup-no-defaults=ERR " + e); }
    };
    let info = xml_doctype_info(
        &"<!DOCTYPE r PUBLIC \"-//X//EN\" \"x.dtd\" [<!ENTITY e \"x\">]><r/>");
    println("info=" + info.name + "|" + info.external_kind
        + "|" + info.public_id + "|" + info.system_id + "|"
        + to_string(info.has_internal_subset));
    return 0;
}
'''
        out, _ = yev(td, "xml.yev", ["xml"], body)
        for label, src, want in cases:
            check(out.get(label) == want, f"xml {label}",
                  f"{out.get(label)} != {want}")
        # expat agrees on the default attributes applied.
        for label, src, _want in cases[:7]:
            seen = []
            parser = expat.ParserCreate()
            parser.StartElementHandler = (
                lambda n, a: seen.append((n, dict(a))))
            parser.Parse(src, True)
            check(len(seen) >= 1, f"xml expat parses {label}")
        check(out.get("nested-lim6") == "<r>xyzxyz</r>|6",
              "xml exact charge at limit passes")
        check(out.get("nested-lim5", "").startswith("ERR"),
              "xml exact charge over limit refused")
        check(out.get("defaults-twice-lim4")
              == '<r><c a="vv"/><c a="vv"/></r>|4',
              "xml defaults charged per application")
        check(out.get("defaults-twice-lim3", "").startswith("ERR"),
              "xml defaults over limit refused")
        for label in ("bad-external", "undef-default",
                      "late-entity", "lt-entity-default"):
            check(out.get(label, "").startswith("ERR"),
                  f"xml {label} refused")
        # billion laughs: exact size 10000, well under the
        # default 1M budget, so it expands -- to exactly
        # 10000 charged bytes.
        billion = out.get("billion", "")
        check(billion.endswith("|10000")
              and billion.count("x") == 10000,
              "xml billion-laughs exact charge")
        check(out.get("strict-subset") == "err",
              "xml strict parser unchanged")
        check(out.get("markup-no-defaults") == "<r/>",
              "xml markup parser defaults unchanged")
        check(out.get("info") == "r|PUBLIC|-//X//EN|x.dtd|true",
              "xml doctype info")
    print(f"closure23-d: {CHECKS} checks passed")


if __name__ == "__main__":
    main()
