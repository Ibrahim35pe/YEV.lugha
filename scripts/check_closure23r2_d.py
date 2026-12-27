#!/usr/bin/env python3
"""Closure23 round2 track D check: toml/xml remainders.

Independent references: Python int (to_bytes/from_bytes,
bit_count, three-argument pow, math) and expat for
parameter-entity and tokenized-attribute behaviour.
Validity expectations follow XML 1.0 validity constraints
(expat is non-validating, so it is not the oracle there).
"""
import json
import math
import os
import subprocess
import sys
import tempfile
import xml.parsers.expat as expat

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
    return out


def q(s):
    return json.dumps(s)


def bytes_str(bs):
    return ",".join(str(b) for b in bs) if bs else "empty"


def main():
    with tempfile.TemporaryDirectory(dir=_tmp_parent()) as td:
        # ---------- toml: bit_count / to_bytes / from_bytes ----
        values = [0, 1, -1, 13, -13, 127, 128, 255, 256, -128,
                  -129, 2**64, -(2**64),
                  123456789012345678901234567890,
                  -987654321098765432109876543210]
        lines = []
        expect = {}
        for idx, v in enumerate(values):
            lines.append(
                f'println("bc{idx}=" + to_string(match '
                f'toml_bigint_bit_count(&bv(&"{v}")) '
                f'{{ Some(n) => n, None => 0 - 1 }}));')
            expect[f"bc{idx}"] = str(v.bit_count())
            for length, order, signed in [
                    (0, "big", False), (1, "big", False),
                    (1, "big", True), (2, "little", True),
                    (4, "big", True), (16, "little", False),
                    (17, "big", True)]:
                label = f"tb{idx}-{length}{order[0]}{int(signed)}"
                lines.append(
                    f'show_bytes(&"{label}", toml_bigint_to_bytes('
                    f'&bv(&"{v}"), {length}, &"{order}", '
                    f'{"true" if signed else "false"}));')
                try:
                    expect[label] = bytes_str(
                        v.to_bytes(length, order, signed=signed))
                except OverflowError:
                    expect[label] = "none"
            for order, signed in [("big", False), ("little", True)]:
                label = f"min{idx}{order[0]}{int(signed)}"
                lines.append(
                    f'show_bytes(&"{label}", '
                    f'toml_bigint_to_bytes_minimal(&bv(&"{v}"), '
                    f'&"{order}", {"true" if signed else "false"}));')
                if v < 0 and not signed:
                    expect[label] = "none"
                else:
                    length = 1
                    while True:
                        try:
                            bs = v.to_bytes(length, order,
                                            signed=signed)
                            break
                        except OverflowError:
                            length += 1
                    expect[label] = bytes_str(bs)
        # from_bytes inputs, incl. a 100-byte pattern.
        fb_cases = [
            ([], "big", False), ([], "little", True),
            ([0], "big", True), ([255], "big", True),
            ([255], "big", False), ([128, 0], "big", True),
            ([0, 128], "little", True),
            ([(i * 37 + 11) % 256 for i in range(100)],
             "big", False),
            ([(i * 37 + 11) % 256 for i in range(100)],
             "little", True),
            ([256], "big", False), ([0 - 1], "big", False),
        ]
        for idx, (bs, order, signed) in enumerate(fb_cases):
            literal = "[" + ", ".join(
                str(b) if b >= 0 else "0 - 1" for b in bs) + "]"
            lines.append(
                f'show_big(&"fb{idx}", toml_bigint_from_bytes('
                f'&{literal}, &"{order}", '
                f'{"true" if signed else "false"}));')
            if any(b < 0 or b > 255 for b in bs):
                expect[f"fb{idx}"] = "none"
            else:
                expect[f"fb{idx}"] = str(int.from_bytes(
                    bytes(bs), order, signed=signed))
        body = r'''
fn bv(s: &String) -> TomlValue {
    return match toml_bigint(s) {
        Some(v) => v, None => toml_integer(0) };
}
fn show_big(label: &String, v: Option<TomlValue>) -> Unit {
    println(label + "=" + match v {
        Some(x) => match toml_as_bigint_string(&x) {
            Some(t) => t, None => "?" },
        None => "none" });
}
fn show_bytes(label: &String, v: Option<List<Int>>) -> Unit {
    match v {
        Some(bytes) => {
            if bytes.len() == 0 {
                println(label + "=empty");
            } else {
                var line = label + "=";
                var i = 0;
                while i < bytes.len() {
                    if i > 0 { line = line + ","; }
                    line = line + to_string(bytes[i]);
                    i = i + 1;
                }
                println(line);
            }
        },
        None => { println(label + "=none"); }
    };
}
fn main() -> Int {
''' + "\n".join(lines) + r'''
    // Byte-string forms, NUL bytes included.
    match toml_bigint_to_byte_string(
            &bv(&"0"), 3, &"big", false) {
        Some(s) => {
            println("bs0=" + to_string(s.len()) + ":"
                + to_string(s.byte_at(0)) + ","
                + to_string(s.byte_at(2)));
            show_big(&"bs0-back", toml_bigint_from_byte_string(
                &s, &"big", false));
        },
        None => { println("bs0=none"); }
    };
    let raw = byte_string(255) + byte_string(0)
        + byte_string(128);
    show_big(&"bs-raw", toml_bigint_from_byte_string(
        &raw, &"big", true));
    show_bytes(&"tb-bad-order", toml_bigint_to_bytes(
        &bv(&"1"), 1, &"middle", false));
    show_bytes(&"tb-neg-len", toml_bigint_to_bytes(
        &bv(&"1"), 0 - 1, &"big", false));
    show_bytes(&"tb-plain-cap", toml_bigint_to_bytes(
        &bv(&"1"), 1000001, &"big", false));
    match toml_bigint_to_bytes_ext(
            &bv(&"1"), 1000001, &"big", false, 2000000) {
        Some(bytes) => {
            println("tb-ext-cap=" + to_string(bytes.len())
                + ":" + to_string(bytes[1000000]));
        },
        None => { println("tb-ext-cap=none"); }
    };
    show_big(&"fb-ext-cap", toml_bigint_from_bytes_ext(
        &[1, 2, 3], &"big", false, 2));
    // Python int surface audit.
    println("is-int=" + to_string(
        toml_bigint_is_integer(&bv(&"-5"))));
    println("is-int-str=" + to_string(
        toml_bigint_is_integer(&toml_string(&"x"))));
    show_big(&"real", toml_bigint_real(&bv(&"-5")));
    show_big(&"imag", toml_bigint_imag(&bv(&"-5")));
    show_big(&"numerator", toml_bigint_numerator(&bv(&"-5")));
    show_big(&"denominator",
        toml_bigint_denominator(&bv(&"-5")));
    show_big(&"conjugate", toml_bigint_conjugate(&bv(&"-5")));
    match toml_bigint_as_integer_ratio(&bv(&"-5")) {
        Some(r) => {
            show_big(&"ratio-num",
                Option::Some(toml_clone(&r.numerator)));
            show_big(&"ratio-den",
                Option::Some(toml_clone(&r.denominator)));
        },
        None => { println("ratio-num=none"); }
    };
    println("bc-str=" + to_string(match toml_bigint_bit_count(
            &toml_string(&"x")) {
        Some(n) => n, None => 0 - 1 }));
    // Caller-capped materialisation forms. The *_ext forms
    // refuse a cap past 10000000; *_capped accept the
    // caller's cap up to 100000000.
    show_big(&"pow-ext-cap-range", toml_bigint_pow_ext(
        &bv(&"2"), 10, 20000000));
    show_big(&"pow-capped", toml_bigint_pow_capped(
        &bv(&"2"), 10, 20000000));
    show_big(&"pow-capped-over", toml_bigint_pow_capped(
        &bv(&"10"), 100, 50));
    show_big(&"pow-big-capped", toml_bigint_pow_big_capped(
        &bv(&"-3"), &bv(&"101"), 20000000));
    show_big(&"shl-capped", toml_bigint_shl_capped(
        &bv(&"-3"), 100, 20000000));
    show_big(&"shl-big-capped", toml_bigint_shl_big_capped(
        &bv(&"1"), &bv(&"200"), 20000000));
    show_big(&"shl-capped-over", toml_bigint_shl_capped(
        &bv(&"1"), 1000, 100));
    show_big(&"mul-ext", toml_bigint_mul_ext(
        &bv(&"123456789"), &bv(&"987654321"), 20000000));
    show_big(&"mul-ext-over", toml_bigint_mul_ext(
        &bv(&"123456789"), &bv(&"987654321"), 10));
    show_big(&"fact-capped", toml_bigint_factorial_capped(
        25, 20000000));
    show_big(&"fact-capped-bound",
        toml_bigint_factorial_capped(1000000, 100));
    show_big(&"fact-plain", toml_bigint_factorial(20));
    show_big(&"fact-neg", toml_bigint_factorial(0 - 1));
    // pow_mod_ext: caller exponent-digit cap, incl. past
    // the plain form's 30000 digits.
    show_big(&"powmod-ext", toml_bigint_pow_mod_ext(
        &bv(&"2"), &bv(&"123456"), &bv(&"1000003"), 10));
    show_big(&"powmod-ext-cap", toml_bigint_pow_mod_ext(
        &bv(&"2"), &bv(&"123456"), &bv(&"1000003"), 5));
    show_big(&"powmod-ext-neg", toml_bigint_pow_mod_ext(
        &bv(&"2"), &bv(&"-3"), &bv(&"-5"), 10));
    var big_exp = "1";
    var i = 0;
    while i < 30000 {
        big_exp = big_exp + "0";
        i = i + 1;
    }
    let big_exp_value = match toml_bigint_canonical(&big_exp) {
        Some(v) => v, None => toml_integer(0) };
    show_big(&"powmod-plain-bigexp", toml_bigint_pow_mod(
        &bv(&"2"), &big_exp_value, &bv(&"1000003")));
    show_big(&"powmod-ext-bigexp", toml_bigint_pow_mod_ext(
        &bv(&"2"), &big_exp_value, &bv(&"1000003"), 40000));
    show_big(&"canonical-ok", toml_bigint_canonical(
        &"-12345678901234567890"));
    show_big(&"canonical-leading-zero",
        toml_bigint_canonical(&"0123"));
    show_big(&"canonical-neg-zero",
        toml_bigint_canonical(&"-0"));
    // Caller step caps.
    show_big(&"gcd-ext", toml_bigint_gcd_ext(
        &bv(&"1071"), &bv(&"462"), 3));
    show_big(&"gcd-ext-cap", toml_bigint_gcd_ext(
        &bv(&"1071"), &bv(&"462"), 2));
    show_big(&"lcm-ext", toml_bigint_lcm_ext(
        &bv(&"-12"), &bv(&"18"), 100));
    show_big(&"inv-ext", toml_bigint_mod_inverse_ext(
        &bv(&"3"), &bv(&"11"), 4));
    show_big(&"inv-ext-cap", toml_bigint_mod_inverse_ext(
        &bv(&"3"), &bv(&"11"), 3));
    show_big(&"isqrt-ext", toml_bigint_isqrt_ext(
        &bv(&"15241578750190521"), 100));
    show_big(&"isqrt-ext-cap", toml_bigint_isqrt_ext(
        &bv(&"15241578750190521"), 1));
    return 0;
}
'''
        out = yev(td, "toml.yev", ["toml"], body)
        for label, want in expect.items():
            check(out.get(label) == want, f"toml {label}",
                  f"{out.get(label)} != {want}")
        fixed = {
            "bs0": "3:0,0", "bs0-back": "0",
            "bs-raw": str(int.from_bytes(
                bytes([255, 0, 128]), "big", signed=True)),
            "tb-bad-order": "none", "tb-neg-len": "none",
            "tb-plain-cap": "none", "tb-ext-cap": "1000001:1",
            "fb-ext-cap": "none",
            "is-int": "true", "is-int-str": "false",
            "real": "-5", "imag": "0", "numerator": "-5",
            "denominator": "1", "conjugate": "-5",
            "ratio-num": "-5", "ratio-den": "1", "bc-str": "-1",
            "pow-ext-cap-range": "none",
            "pow-capped": str(2**10),
            "pow-capped-over": "none",
            "pow-big-capped": str((-3)**101),
            "shl-capped": str(-3 << 100),
            "shl-big-capped": str(1 << 200),
            "shl-capped-over": "none",
            "mul-ext": str(123456789 * 987654321),
            "mul-ext-over": "none",
            "fact-capped": str(math.factorial(25)),
            "fact-capped-bound": "none",
            "fact-plain": str(math.factorial(20)),
            "fact-neg": "none",
            "powmod-ext": str(pow(2, 123456, 1000003)),
            "powmod-ext-cap": "none",
            "powmod-ext-neg": str(pow(2, -3, -5)),
            "powmod-plain-bigexp": "none",
            "powmod-ext-bigexp": str(pow(2, 10**30000, 1000003)),
            "canonical-ok": "-12345678901234567890",
            "canonical-leading-zero": "none",
            "canonical-neg-zero": "none",
            "gcd-ext": "21", "gcd-ext-cap": "none",
            "lcm-ext": "36", "inv-ext": "4",
            "inv-ext-cap": "none",
            "isqrt-ext": str(math.isqrt(15241578750190521)),
            "isqrt-ext-cap": "none",
        }
        for label, want in fixed.items():
            check(out.get(label) == want, f"toml {label}",
                  f"{out.get(label)} != {want}")

        # ---------- xml ----------
        # Validity cases: label -> (document, valid, substring
        # that must appear in the joined errors, or "")
        decl_r = "<!ELEMENT r ANY>"
        valid_cases = {
            "valid-complex": (
                "<!DOCTYPE r [<!ELEMENT r (a,b*)>"
                "<!ELEMENT a EMPTY><!ELEMENT b (#PCDATA)>"
                "<!ATTLIST r id ID #REQUIRED ref IDREF #IMPLIED "
                "kind (x|y) 'x'>]>"
                "<r id=\"i1\" ref=\"i1\"><a/><b>hi</b><b/></r>",
                True, ""),
            "valid-forward-idref": (
                "<!DOCTYPE r [<!ELEMENT r (a)>"
                "<!ELEMENT a EMPTY>"
                "<!ATTLIST r ref IDREF #IMPLIED>"
                "<!ATTLIST a id ID #IMPLIED>]>"
                "<r ref=\"later\"><a id=\"later\"/></r>",
                True, ""),
            "valid-choice-quant": (
                "<!DOCTYPE r [<!ELEMENT r ((a|b)+,c?)>"
                "<!ELEMENT a EMPTY><!ELEMENT b EMPTY>"
                "<!ELEMENT c EMPTY>]>"
                "<r><b/><a/><b/></r>", True, ""),
            "valid-mixed": (
                "<!DOCTYPE r [<!ELEMENT r (#PCDATA|a)*>"
                "<!ELEMENT a EMPTY>]>"
                "<r>text<a/>more</r>", True, ""),
            "valid-empty-comment": (
                "<!DOCTYPE r [<!ELEMENT r EMPTY>]>"
                "<r><!-- hi --></r>", True, ""),
            "valid-fixed-absent": (
                "<!DOCTYPE r [" + decl_r +
                "<!ATTLIST r a CDATA #FIXED \"fx\">]>"
                "<r/>", True, ""),
            "valid-notation": (
                "<!DOCTYPE r [" + decl_r +
                "<!NOTATION gif SYSTEM \"viewer\">"
                "<!ATTLIST r kind NOTATION (gif|png) #IMPLIED>"
                "<!NOTATION png SYSTEM \"viewer\">]>"
                "<r kind=\"png\"/>", True, ""),
            "valid-tokenized-normalized": (
                "<!DOCTYPE r [" + decl_r +
                "<!ATTLIST r id ID #IMPLIED "
                "toks NMTOKENS #IMPLIED>]>"
                "<r id=\"  i1  \" toks=\"  p   q \"/>",
                True, ""),
            "root-mismatch": (
                "<!DOCTYPE q [" + decl_r + "]><r/>",
                False, "does not match DOCTYPE"),
            "undeclared-element": (
                "<!DOCTYPE r [" + decl_r + "]><r><x/></r>",
                False, "element 'x' is not declared"),
            "undeclared-attr": (
                "<!DOCTYPE r [" + decl_r + "]><r a=\"1\"/>",
                False, "attribute 'a' of element 'r' "
                       "is not declared"),
            "required-missing": (
                "<!DOCTYPE r [" + decl_r +
                "<!ATTLIST r a CDATA #REQUIRED>]><r/>",
                False, "missing required attribute 'a'"),
            "fixed-mismatch": (
                "<!DOCTYPE r [" + decl_r +
                "<!ATTLIST r a CDATA #FIXED \"fx\">]>"
                "<r a=\"other\"/>",
                False, "must have the fixed value 'fx'"),
            "enum-bad": (
                "<!DOCTYPE r [" + decl_r +
                "<!ATTLIST r a (x|y) #IMPLIED>]><r a=\"z\"/>",
                False, "is not in the enumeration"),
            "enum-default-bad": (
                "<!DOCTYPE r [" + decl_r +
                "<!ATTLIST r a (x|y) 'z'>]><r/>",
                False, "default value 'z'"),
            "notation-bad-value": (
                "<!DOCTYPE r [" + decl_r +
                "<!NOTATION gif SYSTEM \"v\">"
                "<!ATTLIST r a NOTATION (gif) #IMPLIED>]>"
                "<r a=\"png\"/>",
                False, "is not in the notation list"),
            "notation-undeclared": (
                "<!DOCTYPE r [" + decl_r +
                "<!ATTLIST r a NOTATION (gif) #IMPLIED>]>"
                "<r a=\"gif\"/>",
                False, "notation 'gif' is not declared"),
            "notation-duplicate": (
                "<!DOCTYPE r [" + decl_r +
                "<!NOTATION gif SYSTEM \"v\">"
                "<!NOTATION gif SYSTEM \"w\">]><r/>",
                False, "notation 'gif' is declared more than once"),
            "id-duplicate": (
                "<!DOCTYPE r [<!ELEMENT r (a,a)>"
                "<!ELEMENT a EMPTY>"
                "<!ATTLIST a id ID #IMPLIED>]>"
                "<r><a id=\"x\"/><a id=\"x\"/></r>",
                False, "duplicate ID value 'x'"),
            "id-bad-name": (
                "<!DOCTYPE r [" + decl_r +
                "<!ATTLIST r id ID #IMPLIED>]>"
                "<r id=\"1x\"/>",
                False, "ID value '1x' is not a name"),
            "idref-unmatched": (
                "<!DOCTYPE r [" + decl_r +
                "<!ATTLIST r ref IDREF #IMPLIED>]>"
                "<r ref=\"missing\"/>",
                False, "IDREF value 'missing' does not match"),
            "idrefs-unmatched": (
                "<!DOCTYPE r [" + decl_r +
                "<!ATTLIST r id ID #IMPLIED "
                "refs IDREFS #IMPLIED>]>"
                "<r id=\"a\" refs=\"a b\"/>",
                False, "IDREF value 'b' does not match"),
            "two-id-attrs": (
                "<!DOCTYPE r [" + decl_r +
                "<!ATTLIST r a ID #IMPLIED b ID #IMPLIED>]>"
                "<r/>", False, "more than one ID attribute"),
            "id-default": (
                "<!DOCTYPE r [" + decl_r +
                "<!ATTLIST r id ID 'x'>]><r/>",
                False, "must be #IMPLIED or #REQUIRED"),
            "idref-default-bad": (
                "<!DOCTYPE r [" + decl_r +
                "<!ATTLIST r ref IDREF '1x'>]><r/>",
                False, "default value '1x'"),
            "nmtokens-default-bad": (
                "<!DOCTYPE r [" + decl_r +
                "<!ATTLIST r a NMTOKENS 'p q!'>]><r/>",
                False, "invalid token 'q!'"),
            "nmtoken-bad": (
                "<!DOCTYPE r [" + decl_r +
                "<!ATTLIST r a NMTOKEN #IMPLIED>]>"
                "<r a=\"a b\"/>",
                False, "NMTOKEN value 'a b'"),
            "entity-attr": (
                "<!DOCTYPE r [" + decl_r +
                "<!ATTLIST r a ENTITY #IMPLIED>]>"
                "<r a=\"pic\"/>",
                False, "does not name a declared unparsed entity"),
            "content-order": (
                "<!DOCTYPE r [<!ELEMENT r (a,b)>"
                "<!ELEMENT a EMPTY><!ELEMENT b EMPTY>]>"
                "<r><b/><a/></r>",
                False, "does not match its content model"),
            "content-missing": (
                "<!DOCTYPE r [<!ELEMENT r (a,b+)>"
                "<!ELEMENT a EMPTY><!ELEMENT b EMPTY>]>"
                "<r><a/></r>",
                False, "does not match its content model"),
            "empty-with-text": (
                "<!DOCTYPE r [<!ELEMENT r EMPTY>]>"
                "<r> </r>", False, "declared EMPTY"),
            "any-undeclared-child": (
                "<!DOCTYPE r [" + decl_r + "]><r><x/></r>",
                False, "element 'x' is not declared"),
            "mixed-disallowed": (
                "<!DOCTYPE r [<!ELEMENT r (#PCDATA|a)*>"
                "<!ELEMENT a EMPTY><!ELEMENT b EMPTY>]>"
                "<r><b/></r>",
                False, "not allowed in mixed content"),
            "element-content-text": (
                "<!DOCTYPE r [<!ELEMENT r (a)>"
                "<!ELEMENT a EMPTY>]>"
                "<r>text<a/></r>",
                False, "character data is not allowed"),
            "duplicate-element-decl": (
                "<!DOCTYPE r [" + decl_r + decl_r + "]><r/>",
                False, "element 'r' is declared more than once"),
            "duplicate-mixed-type": (
                "<!DOCTYPE r [<!ELEMENT r (#PCDATA|a|a)*>"
                "<!ELEMENT a EMPTY>]><r/>",
                False, "duplicate type 'a' in mixed content"),
            "no-doctype": ("<r/>", False, "no DOCTYPE"),
            "external-subset": (
                "<!DOCTYPE r SYSTEM \"x.dtd\" [" + decl_r +
                "]><r/>",
                False, "is not fetched"),
            "doctype-no-subset": (
                "<!DOCTYPE r><r/>",
                False, "element 'r' is not declared"),
        }
        lines = []
        for label, (doc, _valid, _sub) in valid_cases.items():
            lines.append(
                f'show_validate(&"{label}", &{q(doc)});')
        pe_replacement = ("<!ENTITY g 'hi'>"
                          "<!ATTLIST r a CDATA 'v'>")
        pe_doc = ("<!DOCTYPE r [<!ENTITY % d \"" +
                  pe_replacement + "\"> %d;]><r>&g;</r>")
        lines.append(f'show_pe(&"pe-basic", &{q(pe_doc)});')
        lines.append(
            'show_pe_limited(&"pe-at-limit", &%s, %d);'
            % (q(pe_doc), len(pe_replacement) + 2 + 1))
        lines.append(
            'show_pe_limited(&"pe-over-limit", &%s, %d);'
            % (q(pe_doc), len(pe_replacement) + 2))
        extra_docs = {
            "pe-first-wins":
                "<!DOCTYPE r [<!ENTITY % d \"<!ENTITY g 'one'>\">"
                "<!ENTITY % d \"<!ENTITY g 'two'>\"> %d;]>"
                "<r>&g;</r>",
            "pe-twice":
                "<!DOCTYPE r [<!ENTITY % d \"<!ENTITY g 'hi'>\">"
                " %d; %d;]><r>&g;</r>",
            "pe-comment":
                "<!DOCTYPE r [<!ENTITY % d \"<!-- hi -->\">"
                " %d;]><r/>",
            "pe-charref-markup":
                "<!DOCTYPE r [<!ENTITY % d "
                "\"&#60;!ELEMENT r EMPTY>\"> %d;]><r/>",
            "pe-undefined": "<!DOCTYPE r [%d;]><r/>",
            "pe-external":
                "<!DOCTYPE r [<!ENTITY % d SYSTEM \"x.dtd\">"
                " %d;]><r/>",
            "pe-in-decl":
                "<!DOCTYPE r [<!ENTITY % a \"EMPTY\">"
                "<!ELEMENT r %a;>]><r/>",
            "pe-in-entity-value":
                "<!DOCTYPE r [<!ENTITY % a \"x\">"
                "<!ENTITY % b \"%a;\"> %b;]><r/>",
            "pe-nested-decl":
                "<!DOCTYPE r [<!ENTITY % a "
                "\"<!ENTITY % b 'x'> %b;\"> %a;]><r/>",
            "pe-conditional":
                "<!DOCTYPE r [<![INCLUDE[<!ELEMENT r EMPTY>]>]>"
                "<r/>",
            "pe-use-before-decl":
                "<!DOCTYPE r [%d; <!ENTITY % d "
                "\"<!ENTITY g 'hi'>\">]><r>&g;</r>",
        }
        for label, doc in extra_docs.items():
            lines.append(f'show_pe(&"{label}", &{q(doc)});')
        # Older parsers refuse parameter entities; the exact
        # forms keep the older semantics.
        lines.append(f'show_old(&"old-pe", &{q(pe_doc)});')
        exact_docs = {
            "exact-nested":
                "<!DOCTYPE r [<!ENTITY e \"12345\">"
                "<!ENTITY f \"&e;&e;&e;\">]><r>&f;</r>",
            "exact-attr-text":
                "<!DOCTYPE r [<!ENTITY e \"hi &amp; bye\">]>"
                "<r x=\"&e;\">&e;</r>",
            "exact-markup-refused":
                "<!DOCTYPE r [<!ENTITY e \"<b>hi</b>\">]>"
                "<r>&e;</r>",
            "exact-default-not-applied":
                "<!DOCTYPE r [<!ATTLIST r a CDATA 'v'>]><r/>",
            "exact-attlist-skipped":
                "<!DOCTYPE r [<!ATTLIST r a>]><r/>",
            "exact-billion":
                "<!DOCTYPE r [<!ENTITY a \"xxxxxxxxxx\">"
                "<!ENTITY b \"" + "&a;" * 10 + "\">"
                "<!ENTITY c \"" + "&b;" * 10 + "\">]>"
                "<r>&c;</r>",
        }
        for label, doc in exact_docs.items():
            lines.append(f'show_exact(&"{label}", &{q(doc)});')
        lines.append(
            'show_exact_limited(&"exact-nested-at", &%s, 15);'
            % q(exact_docs["exact-nested"]))
        lines.append(
            'show_exact_limited(&"exact-nested-over", &%s, 14);'
            % q(exact_docs["exact-nested"]))
        lines.append(
            'show_old_limited(&"old-nested-stored", &%s, 15);'
            % q(exact_docs["exact-nested"]))
        lines.append(
            'show_exact_limited(&"exact-billion-at", &%s, 1000);'
            % q(exact_docs["exact-billion"]))
        lines.append(
            'show_exact_limited(&"exact-billion-over", &%s, 999);'
            % q(exact_docs["exact-billion"]))
        markup_docs = {
            "markup-exact-nested":
                "<!DOCTYPE r [<!ENTITY e \"<b>x</b>\">"
                "<!ENTITY f \"&e;&e;\">]><r>&f;</r>",
            "markup-exact-default-not-applied":
                "<!DOCTYPE r [<!ATTLIST r a CDATA 'v'>]><r/>",
            "markup-exact-attlist-invalid":
                "<!DOCTYPE r [<!ATTLIST r a>]><r/>",
        }
        for label, doc in markup_docs.items():
            lines.append(
                f'show_markup_exact(&"{label}", &{q(doc)});')
        lines.append(
            'show_markup_exact_limited('
            '&"markup-exact-at", &%s, 16);'
            % q(markup_docs["markup-exact-nested"]))
        lines.append(
            'show_markup_exact_limited('
            '&"markup-exact-over", &%s, 15);'
            % q(markup_docs["markup-exact-nested"]))
        # Strict/document surfaces unchanged.
        lines.append(
            'show_strict(&"strict-subset", '
            '&"<!DOCTYPE r [<!ENTITY e \\"x\\">]><r>&e;</r>");')
        lines.append(
            'show_document(&"document-no-validity", &%s);'
            % q("<!DOCTYPE r [<!ELEMENT r EMPTY>"
                "<!ATTLIST r a CDATA #REQUIRED>]><r/>"))
        lines.append(
            'show_validated(&"validated-ok", &%s);'
            % q(valid_cases["valid-complex"][0]))
        lines.append(
            'show_validated(&"validated-bad", &%s);'
            % q(valid_cases["required-missing"][0]))
        lines.append(
            'println("validity-errors-count=" + to_string('
            'xml_dtd_validity_errors(&%s).len()));'
            % q(valid_cases["required-missing"][0]))
        lines.append(
            'println("is-valid=" + to_string(xml_is_dtd_valid('
            '&%s)));' % q(valid_cases["valid-complex"][0]))
        body = r'''
fn show_validate(label: &String, src: &String) -> Unit {
    match xml_parse_dtd_validate(src) {
        Ok(doc) => {
            var joined = "";
            var i = 0;
            while i < doc.errors.len() {
                if i > 0 { joined = joined + "~"; }
                joined = joined + doc.errors[i];
                i = i + 1;
            }
            println(label + "=" + to_string(doc.valid)
                + "|" + joined + "|"
                + to_string(doc.expanded_bytes) + "|"
                + xml_serialize(&doc.root));
        },
        Err(e) => { println(label + "=err|" + e); }
    };
}
fn show_doc(label: &String,
        result: Result<XmlDtdDocument, String>) -> Unit {
    match result {
        Ok(doc) => {
            println(label + "=ok|"
                + to_string(doc.expanded_bytes) + "|"
                + xml_serialize(&doc.root));
        },
        Err(e) => { println(label + "=err|" + e); }
    };
}
fn show_pe(label: &String, src: &String) -> Unit {
    show_doc(label, xml_parse_dtd_pe(src));
}
fn show_pe_limited(label: &String, src: &String,
        limit: Int) -> Unit {
    show_doc(label, xml_parse_dtd_pe_limited(
        src, 0 - 1, 256, limit));
}
fn show_exact(label: &String, src: &String) -> Unit {
    show_doc(label, xml_parse_dtd_exact(src));
}
fn show_exact_limited(label: &String, src: &String,
        limit: Int) -> Unit {
    show_doc(label, xml_parse_dtd_exact_limited(
        src, 0 - 1, 256, limit));
}
fn show_markup_exact(label: &String, src: &String) -> Unit {
    show_doc(label, xml_parse_dtd_markup_exact(src));
}
fn show_markup_exact_limited(label: &String, src: &String,
        limit: Int) -> Unit {
    show_doc(label, xml_parse_dtd_markup_exact_limited(
        src, 0 - 1, 256, limit));
}
fn show_old(label: &String, src: &String) -> Unit {
    // Every older surface refuses a parameter entity.
    var refused = 0;
    match xml_parse_dtd(src) {
        Ok(v) => { }, Err(e) => { refused = refused + 1; }
    };
    match xml_parse_dtd_markup(src) {
        Ok(v) => { }, Err(e) => { refused = refused + 1; }
    };
    match xml_parse_dtd_document(src) {
        Ok(v) => { }, Err(e) => { refused = refused + 1; }
    };
    match xml_parse_dtd_exact(src) {
        Ok(v) => { }, Err(e) => { refused = refused + 1; }
    };
    match xml_parse_dtd_markup_exact(src) {
        Ok(v) => { }, Err(e) => { refused = refused + 1; }
    };
    println(label + "=" + to_string(refused));
}
fn show_old_limited(label: &String, src: &String,
        limit: Int) -> Unit {
    match xml_parse_dtd_limited(src, 0 - 1, 256, limit) {
        Ok(v) => { println(label + "=ok"); },
        Err(e) => { println(label + "=err|" + e); }
    };
}
fn show_strict(label: &String, src: &String) -> Unit {
    match xml_parse(src) {
        Ok(v) => { println(label + "=ok"); },
        Err(e) => { println(label + "=err"); }
    };
}
fn show_document(label: &String, src: &String) -> Unit {
    show_doc(label, xml_parse_dtd_document(src));
}
fn show_validated(label: &String, src: &String) -> Unit {
    show_doc(label, xml_parse_dtd_validated(src));
}
fn main() -> Int {
''' + "\n".join(lines) + r'''
    return 0;
}
'''
        out = yev(td, "xml.yev", ["xml"], body)
        for label, (doc, valid, sub) in valid_cases.items():
            got = out.get(label, "")
            parts = got.split("|")
            check(len(parts) >= 2 and parts[0] == str(valid).lower(),
                  f"xml {label} valid={valid}", got)
            if sub:
                check(sub in got, f"xml {label} error names it",
                      got)
            if valid:
                check(parts[1] == "", f"xml {label} no errors",
                      got)
        # Tokenized normalisation is visible in the tree.
        check('id="i1"' in out.get(
            "valid-tokenized-normalized", "")
            and 'toks="p q"' in out.get(
                "valid-tokenized-normalized", ""),
            "xml tokenized normalization in tree",
            out.get("valid-tokenized-normalized", ""))
        # Parameter entities.
        want_pe = ("ok|%d|<r a=\"v\">hi</r>"
                   % (len(pe_replacement) + 3))
        check(out.get("pe-basic") == want_pe, "xml pe-basic",
              out.get("pe-basic", ""))
        check(out.get("pe-at-limit") == want_pe,
              "xml pe exact charge at limit",
              out.get("pe-at-limit", ""))
        check(out.get("pe-over-limit", "").startswith("err|"),
              "xml pe exact charge over limit",
              out.get("pe-over-limit", ""))
        check(out.get("pe-first-wins", "").endswith(
            "|<r>one</r>"), "xml pe first declaration wins",
            out.get("pe-first-wins", ""))
        twice = len("<!ENTITY g 'hi'>") * 2 + 2
        check(out.get("pe-twice") == f"ok|{twice}|<r>hi</r>",
              "xml pe charged per reference",
              out.get("pe-twice", ""))
        for label in ["pe-comment", "pe-charref-markup"]:
            check(out.get(label, "").startswith("ok|"),
                  f"xml {label}", out.get(label, ""))
        for label in ["pe-undefined", "pe-external",
                      "pe-in-decl", "pe-in-entity-value",
                      "pe-nested-decl", "pe-conditional",
                      "pe-use-before-decl"]:
            check(out.get(label, "").startswith("err|"),
                  f"xml {label} refused", out.get(label, ""))
        check("within a markup declaration" in out.get(
            "pe-in-decl", ""), "xml pe-in-decl names the rule",
            out.get("pe-in-decl", ""))
        check(out.get("old-pe") == "5",
              "xml older surfaces refuse parameter entities",
              out.get("old-pe", ""))
        # Exact charging for the older parsers.
        check(out.get("exact-nested")
              == "ok|15|<r>123451234512345</r>",
              "xml exact nested charge", out.get("exact-nested", ""))
        check(out.get("exact-attr-text")
              == "ok|16|<r x=\"hi &amp; bye\">hi &amp; bye</r>",
              "xml exact attr+text charge",
              out.get("exact-attr-text", ""))
        check(out.get("exact-markup-refused", "").startswith(
            "err|"), "xml exact text form refuses markup",
            out.get("exact-markup-refused", ""))
        check(out.get("exact-default-not-applied")
              == "ok|0|<r/>",
              "xml exact form does not apply defaults",
              out.get("exact-default-not-applied", ""))
        check(out.get("exact-attlist-skipped") == "ok|0|<r/>",
              "xml exact form skips ATTLIST unvalidated",
              out.get("exact-attlist-skipped", ""))
        check(out.get("exact-nested-at", "").startswith("ok|15|"),
              "xml exact charge at limit passes",
              out.get("exact-nested-at", ""))
        check(out.get("exact-nested-over", "").startswith("err|"),
              "xml exact charge over limit refused",
              out.get("exact-nested-over", ""))
        check(out.get("old-nested-stored", "").startswith("err|"),
              "xml older parser stored-byte charging unchanged",
              out.get("old-nested-stored", ""))
        check(out.get("exact-billion", "").startswith("ok|1000|"),
              "xml exact billion-laughs charge",
              out.get("exact-billion", "")[:60])
        check(out.get("exact-billion-at", "").startswith(
            "ok|1000|"), "xml exact billion at limit",
            out.get("exact-billion-at", "")[:60])
        check(out.get("exact-billion-over", "").startswith(
            "err|"), "xml exact billion over limit",
            out.get("exact-billion-over", ""))
        check(out.get("markup-exact-nested")
              == "ok|16|<r><b>x</b><b>x</b></r>",
              "xml markup exact nested charge",
              out.get("markup-exact-nested", ""))
        check(out.get("markup-exact-default-not-applied")
              == "ok|0|<r/>",
              "xml markup exact does not apply defaults",
              out.get("markup-exact-default-not-applied", ""))
        check(out.get("markup-exact-attlist-invalid", "")
              .startswith("err|"),
              "xml markup exact validates ATTLIST",
              out.get("markup-exact-attlist-invalid", ""))
        check(out.get("markup-exact-at", "").startswith("ok|16|"),
              "xml markup exact at limit",
              out.get("markup-exact-at", ""))
        check(out.get("markup-exact-over", "").startswith("err|"),
              "xml markup exact over limit",
              out.get("markup-exact-over", ""))
        check(out.get("strict-subset") == "err",
              "xml strict parser unchanged",
              out.get("strict-subset", ""))
        check(out.get("document-no-validity", "").startswith(
            "ok|"), "xml document surface validity not enforced",
            out.get("document-no-validity", ""))
        check(out.get("validated-ok", "").startswith("ok|"),
              "xml validated accepts valid",
              out.get("validated-ok", ""))
        check("missing required attribute" in out.get(
            "validated-bad", ""),
            "xml validated rejects invalid with errors",
            out.get("validated-bad", ""))
        check(out.get("validity-errors-count") == "1",
              "xml validity errors helper",
              out.get("validity-errors-count", ""))
        check(out.get("is-valid") == "true",
              "xml is-valid helper", out.get("is-valid", ""))

        # expat oracle: parameter entities between
        # declarations and tokenized normalisation agree;
        # parameter-entity references within declarations
        # are refused by both.
        def expat_attrs(doc):
            seen = []
            parser = expat.ParserCreate()
            parser.SetParamEntityParsing(
                expat.XML_PARAM_ENTITY_PARSING_ALWAYS)
            parser.StartElementHandler = (
                lambda name, attrs: seen.append((name, attrs)))
            parser.Parse(doc, True)
            return seen

        seen = expat_attrs(pe_doc)
        check(seen and seen[0][1].get("a") == "v",
              "expat pe default agrees", str(seen))
        seen = expat_attrs(valid_cases[
            "valid-tokenized-normalized"][0])
        check(seen and seen[0][1].get("id") == "i1"
              and seen[0][1].get("toks") == "p q",
              "expat tokenized normalization agrees", str(seen))
        for label in ["pe-in-decl", "pe-in-entity-value",
                      "pe-conditional"]:
            try:
                expat_attrs(extra_docs[label])
                refused = False
            except expat.ExpatError:
                refused = True
            check(refused, f"expat also refuses {label}")
    print(f"closure23r2-d: {CHECKS} checks passed")


if __name__ == "__main__":
    main()
