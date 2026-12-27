#!/usr/bin/env python3
"""Closure24 track C check: xml strict tails + toml caps.

Independent references: libxml2 (via lxml) DTD validation
for deterministic content models, xml:id, unparsed
entities and declaration whitespace; the XML 1.0 / xml:id
specification where libxml2 is lenient (xml:space
declaration type, xml:lang value grammar); Python int
for streamed/raised toml caps; Python urllib /
configparser / base64 for the brief url/ini/encoding
audit spot checks.
"""
import base64
import configparser
import json
import os
import random
import subprocess
import sys
import tempfile
from urllib.parse import urljoin

from lxml import etree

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
            out.setdefault(k, []).append(v)
    return out


def q(s):
    return json.dumps(s)


def lxml_valid(doc):
    parser = etree.XMLParser(dtd_validation=True,
                             load_dtd=False, no_network=True)
    try:
        etree.fromstring(doc.encode(), parser)
        return True
    except Exception:
        return False


XML_HELPERS = """
fn show(label: &String, src: &String) -> Unit {
    show_lim(label, src, 1000000);
}
fn show_lim(label: &String, src: &String, limit: Int)
        -> Unit {
    match xml_parse_dtd_strict_limited(
            src, 0 - 1, 256, limit) {
        Ok(doc) => {
            println(label + "=valid:" + to_string(doc.valid)
                + " expanded:" + to_string(doc.expanded_bytes)
                + " xml:" + xml_serialize(&doc.root));
            var i = 0;
            while i < doc.errors.len() {
                println(label + "-err=" + doc.errors[i]);
                i = i + 1;
            }
        },
        Err(e) => { println(label + "=ERR:" + e); }
    };
}
fn show_old(label: &String, src: &String, limit: Int)
        -> Unit {
    match xml_parse_dtd_validate_limited(
            src, 0 - 1, 256, limit) {
        Ok(doc) => {
            println(label + "=valid:" + to_string(doc.valid));
        },
        Err(e) => { println(label + "=ERR:" + e); }
    };
}
"""


def category(out, label):
    v = out[label][0]
    if v.startswith("ERR:"):
        return "err"
    return "valid" if v.startswith("valid:true") else "invalid"


def main():
    with tempfile.TemporaryDirectory(dir=_tmp_parent()) as td:
        # ---- deterministic content models vs libxml2 ----
        models = [
            ("(a,b)", "<a/><b/>"), ("((a,b)|(a,c))", "<a/><b/>"),
            ("(a*,a)", "<a/>"), ("(a?,a)", "<a/>"),
            ("(a+,a)", "<a/>"), ("(a*,b)", "<b/>"),
            ("((a|b)*,a)", "<a/>"), ("((a,b)|(c,d))", "<c/><d/>"),
            ("(a,(b|c)*,d)", "<a/><d/>"),
            ("((a|b),(c|a))", "<a/><c/>"),
            ("(a|b|c)*", "<a/>"), ("((a,b)*,a)", "<a/>"),
            ("(a,b?,b)", "<a/><b/>"), ("(a,(b,b?))", "<a/><b/>"),
            ("((a?,b)|(c))", "<c/>"), ("(a+)", "<a/><a/>"),
        ]
        lines = []
        for idx, (model, kids) in enumerate(models):
            decls = "".join(
                f"<!ELEMENT {n} EMPTY>" for n in "abcd")
            doc = (f"<!DOCTYPE r [<!ELEMENT r {model}>"
                   f"{decls}]><r>{kids}</r>")
            lines.append(
                f"    show(&\"model{idx}\", &{q(doc)});")
            lines.append(
                f"    println(\"det{idx}=\" + to_string("
                f"xml_content_model_deterministic("
                f"&{q(model)})));")
        body = XML_HELPERS + "\nfn main() -> Int {\n" \
            + "\n".join(lines) + "\n    return 0;\n}\n"
        out = yev(td, "models.yev", ["xml"], body)
        for idx, (model, kids) in enumerate(models):
            decls = "".join(
                f"<!ELEMENT {n} EMPTY>" for n in "abcd")
            doc = (f"<!DOCTYPE r [<!ELEMENT r {model}>"
                   f"{decls}]><r>{kids}</r>")
            expected = lxml_valid(doc)
            check(category(out, f"model{idx}")
                  == ("valid" if expected else "invalid"),
                  f"deterministic {model} vs libxml2",
                  out[f"model{idx}"][0])
            check(out[f"det{idx}"][0] == str(expected).lower(),
                  f"xml_content_model_deterministic {model}")

        # ---- xml:space / xml:lang / xml:id ----
        cases = [
            # (label, doc, expected category, lxml agrees?)
            ("space-ok",
             "<!DOCTYPE r [<!ELEMENT r EMPTY><!ATTLIST r "
             "xml:space (default|preserve) #IMPLIED>]>"
             "<r xml:space=\"preserve\"/>", "valid", True),
            ("space-single",
             "<!DOCTYPE r [<!ELEMENT r EMPTY><!ATTLIST r "
             "xml:space (default) #IMPLIED>]>"
             "<r xml:space=\"default\"/>", "valid", True),
            ("space-badval",
             "<!DOCTYPE r [<!ELEMENT r EMPTY><!ATTLIST r "
             "xml:space (default|preserve) #IMPLIED>]>"
             "<r xml:space=\"bogus\"/>", "invalid", True),
            # libxml2 accepts a CDATA xml:space declaration
            # and an enumeration with extra values; XML 1.0
            # section 2.10 does not.
            ("space-cdata-decl",
             "<!DOCTYPE r [<!ELEMENT r EMPTY><!ATTLIST r "
             "xml:space CDATA #IMPLIED>]>"
             "<r xml:space=\"default\"/>", "invalid", False),
            ("space-enum-extra",
             "<!DOCTYPE r [<!ELEMENT r EMPTY><!ATTLIST r "
             "xml:space (default|preserve|bogus) #IMPLIED>]>"
             "<r xml:space=\"bogus\"/>", "invalid", False),
            ("lang-ok",
             "<!DOCTYPE r [<!ELEMENT r EMPTY><!ATTLIST r "
             "xml:lang CDATA #IMPLIED>]>"
             "<r xml:lang=\"zh-Hant-TW\"/>", "valid", True),
            ("lang-empty",
             "<!DOCTYPE r [<!ELEMENT r EMPTY><!ATTLIST r "
             "xml:lang CDATA #IMPLIED>]>"
             "<r xml:lang=\"\"/>", "valid", True),
            # libxml2 does not check the LanguageID grammar.
            ("lang-bad",
             "<!DOCTYPE r [<!ELEMENT r EMPTY><!ATTLIST r "
             "xml:lang CDATA #IMPLIED>]>"
             "<r xml:lang=\"en_US!\"/>", "invalid", False),
            ("lang-bad-seg",
             "<!DOCTYPE r [<!ELEMENT r EMPTY><!ATTLIST r "
             "xml:lang CDATA #IMPLIED>]>"
             "<r xml:lang=\"en--US\"/>", "invalid", False),
            ("id-ok",
             "<!DOCTYPE r [<!ELEMENT r EMPTY><!ATTLIST r "
             "xml:id ID #IMPLIED>]><r xml:id=\"a\"/>",
             "valid", True),
            ("id-cdata-decl",
             "<!DOCTYPE r [<!ELEMENT r EMPTY><!ATTLIST r "
             "xml:id CDATA #IMPLIED>]><r xml:id=\"a\"/>",
             "invalid", True),
            ("id-bad",
             "<!DOCTYPE r [<!ELEMENT r EMPTY><!ATTLIST r "
             "xml:id ID #IMPLIED>]><r xml:id=\"1a\"/>",
             "invalid", True),
            ("id-colon",
             "<!DOCTYPE r [<!ELEMENT r EMPTY><!ATTLIST r "
             "xml:id ID #IMPLIED>]><r xml:id=\"a:b\"/>",
             "invalid", False),
            ("id-dup",
             "<!DOCTYPE r [<!ELEMENT r (c,c)><!ELEMENT c "
             "EMPTY><!ATTLIST c xml:id ID #IMPLIED>]>"
             "<r><c xml:id=\"a\"/><c xml:id=\"a\"/></r>",
             "invalid", True),
            ("id-plus-id",
             "<!DOCTYPE r [<!ELEMENT r EMPTY><!ATTLIST r "
             "xml:id ID #IMPLIED other ID #IMPLIED>]>"
             "<r xml:id=\"a\" other=\"b\"/>", "invalid", True),
            ("id-default",
             "<!DOCTYPE r [<!ELEMENT r EMPTY><!ATTLIST r "
             "xml:id ID \"a\">]><r/>", "invalid", True),
            ("id-undecl",
             "<!DOCTYPE r [<!ELEMENT r EMPTY>]>"
             "<r xml:id=\"a\"/>", "invalid", True),
        ]
        lines = [f"    show(&{q(label)}, &{q(doc)});"
                 for label, doc, _, _ in cases]
        # xml:id normalisation and IDREF matching it.
        lines.append(
            "    show(&\"id-norm\", &" + q(
                "<!DOCTYPE r [<!ELEMENT r EMPTY><!ATTLIST r "
                "xml:id ID #IMPLIED ref IDREF #IMPLIED>]>"
                "<r xml:id=\"  a  \" ref=\"a\"/>") + ");")
        body = XML_HELPERS + "\nfn main() -> Int {\n" \
            + "\n".join(lines) + "\n    return 0;\n}\n"
        out = yev(td, "xmlattrs.yev", ["xml"], body)
        for label, doc, expected, agrees in cases:
            check(category(out, label) == expected,
                  f"xml attr {label}", out[label][0])
            if agrees:
                check(lxml_valid(doc) == (expected == "valid"),
                      f"libxml2 agrees on {label}")
        check(category(out, "id-norm") == "valid"
              and 'xml:id="a"' in out["id-norm"][0],
              "xml:id tokenized-normalised, IDREF matches",
              out["id-norm"][0])

        # ---- standalone / declaration info ----
        lines = [
            "    show(&\"sa-ext\", &" + q(
                '<?xml version="1.0" standalone="yes"?>'
                '<!DOCTYPE r SYSTEM "x.dtd"><r/>') + ");",
            "    show(&\"sa-no-ext\", &" + q(
                '<?xml version="1.0" standalone="no"?>'
                '<!DOCTYPE r SYSTEM "x.dtd"><r/>') + ");",
            "    show(&\"sa-internal\", &" + q(
                '<?xml version="1.0" standalone="yes"?>'
                '<!DOCTYPE r [<!ELEMENT r EMPTY>]><r/>')
            + ");",
            "    show(&\"sa-none\", &" + q(
                '<?xml version="1.0" standalone="yes"?>'
                '<r/>') + ");",
            "    match xml_parse(&" + q(
                '<?xml version="1.0" standalone="yes"?>'
                '<r/>') + ") { Ok(n) => println("
            "\"plain-sa=ok\"), Err(e) => println("
            "\"plain-sa=ERR:\" + e) };",
        ]
        for label, doc in [
                ("decl-full",
                 '<?xml version="1.0" encoding="UTF-8" '
                 'standalone="no"?><r/>'),
                ("decl-sa-only",
                 '<?xml version="1.0" standalone="yes"?>'
                 '<r/>'),
                ("decl-none", "<r/>"),
                ("decl-pi", "<?xmlfoo bar?><r/>")]:
            lines.append(
                f"    let {label.replace('-', '_')} = "
                f"xml_declaration_info(&{q(doc)});")
            var = label.replace("-", "_")
            lines.append(
                f"    println(\"{label}=\" + to_string("
                f"{var}.present) + \"/\" + to_string("
                f"{var}.valid) + \"/\" + {var}.version"
                f" + \"/\" + {var}.encoding + \"/\""
                f" + {var}.standalone);")
        body = XML_HELPERS + "\nfn main() -> Int {\n" \
            + "\n".join(lines) + "\n    return 0;\n}\n"
        out = yev(td, "standalone.yev", ["xml"], body)
        check(category(out, "sa-ext") == "invalid"
              and any("standalone" in e
                      for e in out.get("sa-ext-err", [])),
              "standalone=yes + external subset named",
              str(out.get("sa-ext-err")))
        check(category(out, "sa-no-ext") == "invalid"
              and not any("standalone consistency" in e
                          for e in out.get("sa-no-ext-err",
                                           [])),
              "standalone=no: only external-subset error")
        check(category(out, "sa-internal") == "valid",
              "standalone=yes + internal subset valid")
        check(category(out, "sa-none") == "invalid",
              "standalone=yes, no DOCTYPE: validity "
              "unestablishable (no declarations)")
        check(out["plain-sa"][0] == "ok",
              "version+standalone declaration parses "
              "(encoding omitted)")
        check(out["decl-full"][0] == "true/true/1.0/UTF-8/no",
              "declaration info full", out["decl-full"][0])
        check(out["decl-sa-only"][0] == "true/true/1.0//yes",
              "declaration info standalone only")
        check(out["decl-none"][0] == "false/true///",
              "declaration info absent")
        check(out["decl-pi"][0] == "false/true///",
              "xmlfoo PI is not a declaration")

        # ---- unparsed entities ----
        cases = [
            ("unp-ok",
             "<!DOCTYPE r [<!ELEMENT r EMPTY>"
             "<!NOTATION gif SYSTEM \"x\">"
             "<!ENTITY img SYSTEM \"i.gif\" NDATA gif>"
             "<!ATTLIST r pic ENTITY #IMPLIED "
             "pics ENTITIES #IMPLIED>]>"
             "<r pic=\"img\" pics=\"img img\"/>",
             "valid", True),
            ("unp-public",
             "<!DOCTYPE r [<!ELEMENT r EMPTY>"
             "<!NOTATION gif SYSTEM \"x\">"
             "<!ENTITY img PUBLIC \"-//X//Y\" \"i.gif\" "
             "NDATA gif><!ATTLIST r pic ENTITY #IMPLIED>]>"
             "<r pic=\"img\"/>", "valid", True),
            ("unp-bad-notation",
             "<!DOCTYPE r [<!ELEMENT r EMPTY>"
             "<!ENTITY img SYSTEM \"i.gif\" NDATA gif>"
             "<!ATTLIST r pic ENTITY #IMPLIED>]>"
             "<r pic=\"img\"/>", "invalid", True),
            ("unp-bad-value",
             "<!DOCTYPE r [<!ELEMENT r EMPTY>"
             "<!NOTATION gif SYSTEM \"x\">"
             "<!ENTITY img SYSTEM \"i.gif\" NDATA gif>"
             "<!ATTLIST r pic ENTITY #IMPLIED>]>"
             "<r pic=\"other\"/>", "invalid", True),
            ("unp-default-ok",
             "<!DOCTYPE r [<!ELEMENT r EMPTY>"
             "<!NOTATION gif SYSTEM \"x\">"
             "<!ENTITY img SYSTEM \"i\" NDATA gif>"
             "<!ATTLIST r pic ENTITY \"img\">]><r/>",
             "valid", True),
            ("unp-default-bad",
             "<!DOCTYPE r [<!ELEMENT r EMPTY>"
             "<!NOTATION gif SYSTEM \"x\">"
             "<!ENTITY img SYSTEM \"i\" NDATA gif>"
             "<!ATTLIST r pic ENTITY \"nope\">]><r/>",
             "invalid", True),
            ("unp-ref-content",
             "<!DOCTYPE r [<!ELEMENT r (#PCDATA)>"
             "<!NOTATION gif SYSTEM \"x\">"
             "<!ENTITY img SYSTEM \"i\" NDATA gif>]>"
             "<r>&img;</r>", "err", True),
            ("parsed-external",
             "<!DOCTYPE r [<!ELEMENT r (#PCDATA)>"
             "<!ENTITY e SYSTEM \"x\">]><r>&e;</r>",
             "err", True),
        ]
        lines = [f"    show(&{q(label)}, &{q(doc)});"
                 for label, doc, _, _ in cases]
        lines.append(
            "    show_old(&\"unp-old\", &" + q(cases[0][1])
            + ", 1000000);")
        body = XML_HELPERS + "\nfn main() -> Int {\n" \
            + "\n".join(lines) + "\n    return 0;\n}\n"
        out = yev(td, "unparsed.yev", ["xml"], body)
        for label, doc, expected, agrees in cases:
            check(category(out, label) == expected,
                  f"unparsed {label}", out[label][0])
            if agrees:
                check(lxml_valid(doc) == (expected == "valid"),
                      f"libxml2 agrees on {label}")
        check(category(out, "unp-old") == "err",
              "older validating surface still refuses "
              "unparsed entities", out["unp-old"][0])

        # ---- declaration whitespace grammar vs libxml2 ----
        ws_cases = [
            "<!DOCTYPE r [<!ELEMENT r(a)><!ELEMENT a EMPTY>]><r><a/></r>",
            "<!DOCTYPE r [<!ELEMENT r (a , b)><!ELEMENT a EMPTY><!ELEMENT b EMPTY>]><r><a/><b/></r>",
            "<!DOCTYPE r [<!ELEMENT r (a?)><!ELEMENT a EMPTY>]><r/>",
            "<!DOCTYPE r [<!ELEMENT r (a ?)><!ELEMENT a EMPTY>]><r/>",
            "<!DOCTYPE r [<!ELEMENT r EMPTY >]><r/>",
            "<!DOCTYPE r [<!ELEMENT r (#PCDATA|a)*><!ELEMENT a EMPTY>]><r/>",
            "<!DOCTYPE r [<!ELEMENT r ( #PCDATA | a )*><!ELEMENT a EMPTY>]><r/>",
            "<!DOCTYPE r [<!ELEMENT r (#PCDATA|a) *><!ELEMENT a EMPTY>]><r/>",
            "<!DOCTYPE r [<!ATTLIST r a CDATA#IMPLIED><!ELEMENT r EMPTY>]><r/>",
            "<!DOCTYPE r [<!ATTLIST r a CDATA #IMPLIED><!ELEMENT r EMPTY>]><r/>",
            "<!DOCTYPE r [<!ATTLIST r a ( x | y ) #IMPLIED><!ELEMENT r EMPTY>]><r a=\"x\"/>",
            "<!DOCTYPE r [<!ATTLIST r a(x|y) #IMPLIED><!ELEMENT r EMPTY>]><r a=\"x\"/>",
            "<!DOCTYPE r [<!ATTLIST r a NOTATION(n) #IMPLIED><!NOTATION n SYSTEM \"x\"><!ELEMENT r EMPTY>]><r/>",
            "<!DOCTYPE r [<!ATTLIST r a NOTATION (n) #IMPLIED><!NOTATION n SYSTEM \"x\"><!ELEMENT r EMPTY>]><r/>",
            "<!DOCTYPE r [<!ATTLIST r a CDATA #FIXED\"v\"><!ELEMENT r EMPTY>]><r/>",
            "<!DOCTYPE r [<!ENTITY e\"v\"><!ELEMENT r (#PCDATA)>]><r>&e;</r>",
            "<!DOCTYPE r [<!ENTITY e \"v\"><!ELEMENT r (#PCDATA)>]><r>&e;</r>",
            "<!DOCTYPE r [<!ENTITY %p \"<!ELEMENT r EMPTY>\"> %p;]><r/>",
            "<!DOCTYPE r [<!ENTITY % p\"<!ELEMENT r EMPTY>\"> %p;]><r/>",
            "<!DOCTYPE r [<!ENTITY % p \"<!ELEMENT r EMPTY>\"> %p;]><r/>",
            "<!DOCTYPE r [<!NOTATION n SYSTEM\"x\"><!ELEMENT r EMPTY>]><r/>",
            "<!DOCTYPE r [<!NOTATION n PUBLIC \"-//X//Y\"\"x\"><!ELEMENT r EMPTY>]><r/>",
            "<!DOCTYPE r [<!NOTATION gif SYSTEM \"x\"><!ENTITY img SYSTEM \"i\"NDATA gif><!ELEMENT r EMPTY>]><r/>",
            "<!DOCTYPE r [<!NOTATION gif SYSTEM \"x\"><!ENTITY img SYSTEM \"i\" NDATAgif><!ELEMENT r EMPTY>]><r/>",
            "<!DOCTYPE r [<!ATTLIST r a CDATA #IMPLIED b CDATA #IMPLIED><!ELEMENT r EMPTY>]><r/>",
        ]
        lines = [f"    show(&\"ws{idx}\", &{q(doc)});"
                 for idx, doc in enumerate(ws_cases)]
        lines.append(
            "    show_old(&\"ws-old\", &" + q(ws_cases[0])
            + ", 1000000);")
        body = XML_HELPERS + "\nfn main() -> Int {\n" \
            + "\n".join(lines) + "\n    return 0;\n}\n"
        out = yev(td, "ws.yev", ["xml"], body)
        # Whitespace violations are parse errors; case 13
        # is whitespace-correct but validity-invalid
        # (NOTATION attribute on an EMPTY element).
        ws_expected = [
            "err", "valid", "valid", "err", "valid",
            "valid", "valid", "err", "err", "valid",
            "valid", "err", "err", "invalid", "err",
            "err", "valid", "err", "err", "valid",
            "err", "err", "err", "err", "valid",
        ]
        for idx, doc in enumerate(ws_cases):
            check(category(out, f"ws{idx}")
                  == ws_expected[idx],
                  f"whitespace grammar case {idx}",
                  f"{doc} -> {out[f'ws{idx}'][0]}")
            check(lxml_valid(doc)
                  == (ws_expected[idx] == "valid"),
                  f"libxml2 agrees on whitespace case {idx}")
        check(category(out, "ws-old") == "valid",
              "older surface keeps lenient whitespace")

        # ---- deferred ATTLIST defaults ----
        decls = ("<!ENTITY a \"xxxxxxxxxx\">"
                 "<!ENTITY b \"&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;\">")
        spaces = ("<!ENTITY s \"          \">"
                  "<!ENTITY t \"&s;&s;&s;&s;&s;&s;&s;&s;&s;&s;\">")
        def doc(inner, root):
            return f"<!DOCTYPE r [{inner}]>{root}"
        cases = [
            ("def-unused", doc(decls + "<!ELEMENT r EMPTY>"
             "<!ELEMENT q EMPTY><!ATTLIST q v CDATA \"&b;\">",
             "<r/>"), 50, "valid", 0),
            ("def-present", doc(decls + "<!ELEMENT r EMPTY>"
             "<!ATTLIST r v CDATA \"&b;\">",
             "<r v=\"hi\"/>"), 50, "valid", 0),
            ("def-used", doc(decls + "<!ELEMENT r EMPTY>"
             "<!ATTLIST r v CDATA \"&b;\">", "<r/>"),
             50, "err", None),
            ("def-fixed", doc(decls + "<!ELEMENT r EMPTY>"
             "<!ATTLIST r v CDATA #FIXED \"&b;\">",
             "<r v=\"hi\"/>"), 50, "invalid", 0),
            ("def-enum-unused", doc(decls
             + "<!ELEMENT r EMPTY><!ELEMENT q EMPTY>"
             "<!ATTLIST q v (x|y) \"&b;\">", "<r/>"),
             50, "invalid", 0),
            ("def-nmtoken-unused", doc(decls
             + "<!ELEMENT r EMPTY><!ELEMENT q EMPTY>"
             "<!ATTLIST q v NMTOKEN \"&b;\">", "<r/>"),
             50, "valid", 0),
            ("def-collapse", doc(spaces + "<!ELEMENT r EMPTY>"
             "<!ATTLIST r v NMTOKEN \"&t;x&t;\">", "<r/>"),
             50, "valid", 1),
            ("def-twice", doc("<!ELEMENT r (c,c)>"
             "<!ELEMENT c EMPTY>"
             "<!ATTLIST c v CDATA \"1234567890\">",
             "<r><c/><c/></r>"), 15, "err", None),
            ("def-twice-ok", doc("<!ELEMENT r (c,c)>"
             "<!ELEMENT c EMPTY>"
             "<!ATTLIST c v CDATA \"1234567890\">",
             "<r><c/><c/></r>"), 20, "valid", 20),
        ]
        lines = []
        for label, d, limit, _, _ in cases:
            lines.append(
                f"    show_lim(&{q(label)}, &{q(d)}, {limit});")
            lines.append(
                f"    show_old(&{q(label + '-old')}, "
                f"&{q(d)}, {limit});")
        body = XML_HELPERS + "\nfn main() -> Int {\n" \
            + "\n".join(lines) + "\n    return 0;\n}\n"
        out = yev(td, "defaults.yev", ["xml"], body)
        for label, d, limit, expected, expanded in cases:
            check(category(out, label) == expected,
                  f"deferred default {label}",
                  out[label][0])
            if expanded is not None:
                check(f"expanded:{expanded} " in out[label][0]
                      or out[label][0].endswith(
                          f"expanded:{expanded}"),
                      f"deferred default {label} charge",
                      out[label][0])
        check(category(out, "def-unused-old") == "err",
              "older surface still materialises unused "
              "default against the cap")
        # Closure26 superseded this expectation: the
        # summarised token shape decides NMTOKEN
        # legality past the cap (100 x's is legal).
        check(not out.get("def-nmtoken-unused-err"),
              "deferred NMTOKEN legality decided by shape")

        # ---- toml streamed / raised caps vs Python int ----
        rng = random.Random(24)
        lines = ["""
fn bv(s: &String) -> TomlValue {
    return match toml_bigint_canonical(s) {
        Some(v) => v, None => toml_integer(0)
    };
}
fn show_big(label: &String, v: Option<TomlValue>) -> Unit {
    println(label + "=" + match v {
        Some(x) => match toml_as_bigint_string(&x) {
            Some(t) => t, None => "?"
        },
        None => "none"
    });
}
"""]
        body_lines = []
        expectations = {}
        powmod_cases = [
            (2, "1" + "0" * 60 + "1", 1000000007),
            (2, "-3", 5), (3, "123456789", 97),
            (7, "0", 1009), (7, "00042", -1009),
            (10, "-1", 999999937), (5, "-2", 6),
            (5, "3", 1), (5, "3", -1), (5, "3", 0),
        ]
        for idx, (a, e, m) in enumerate(powmod_cases):
            body_lines.append(
                f"    show_big(&\"pm{idx}\", "
                f"toml_bigint_pow_mod_text(&bv(&\"{a}\"), "
                f"&{q(e)}, &bv(&\"{m}\")));")
            try:
                expectations[f"pm{idx}"] = str(
                    pow(a, int(e), m))
            except ValueError:
                expectations[f"pm{idx}"] = "none"
        # Streamed exponent in chunks, 12000 digits.
        big_exp = "9" * 12000
        body_lines.append(
            "    var stream = match "
            "toml_bigint_pow_mod_stream_new(&bv(&\"12345\"), "
            "false, &bv(&\"1000000007\")) { Some(v) => v, "
            "None => { println(\"stream=none\"); "
            "return 1; } };")
        for chunk_at in range(0, len(big_exp), 4000):
            chunk = big_exp[chunk_at:chunk_at + 4000]
            body_lines.append(
                "    println(\"chunk=\" + to_string("
                "toml_bigint_pow_mod_stream_update("
                f"&mut stream, &{q(chunk)})));")
        body_lines.append(
            "    show_big(&\"stream\", "
            "toml_bigint_pow_mod_stream_finish(&stream));")
        expectations["stream"] = str(
            pow(12345, int(big_exp), 1000000007))
        body_lines.append(
            "    var bad = match "
            "toml_bigint_pow_mod_stream_new(&bv(&\"2\"), "
            "false, &bv(&\"5\")) { Some(v) => v, "
            "None => { return 1; } };")
        body_lines.append(
            "    println(\"badchunk=\" + to_string("
            "toml_bigint_pow_mod_stream_update("
            "&mut bad, &\"12x\")));")
        body_lines.append(
            "    show_big(&\"badfinish\", "
            "toml_bigint_pow_mod_stream_finish(&bad));")
        body_lines.append(
            "    var empty = match "
            "toml_bigint_pow_mod_stream_new(&bv(&\"2\"), "
            "false, &bv(&\"5\")) { Some(v) => v, "
            "None => { return 1; } };")
        body_lines.append(
            "    show_big(&\"emptyfinish\", "
            "toml_bigint_pow_mod_stream_finish(&empty));")
        expectations["badfinish"] = "none"
        expectations["emptyfinish"] = "none"
        # Raised cap form and its boundaries.
        body_lines.append(
            "    show_big(&\"pmcapped\", "
            "toml_bigint_pow_mod_capped(&bv(&\"3\"), "
            "&bv(&\"123456789\"), &bv(&\"97\"), 100000000));")
        expectations["pmcapped"] = str(pow(3, 123456789, 97))
        body_lines.append(
            "    show_big(&\"pmcapped-over\", "
            "toml_bigint_pow_mod_capped(&bv(&\"3\"), "
            "&bv(&\"123456789\"), &bv(&\"97\"), 100000001));")
        expectations["pmcapped-over"] = "none"
        body_lines.append(
            "    show_big(&\"pmcapped-small\", "
            "toml_bigint_pow_mod_capped(&bv(&\"3\"), "
            "&bv(&\"123456789\"), &bv(&\"97\"), 8));")
        expectations["pmcapped-small"] = "none"
        # Unbounded byte conversions.
        for idx in range(6):
            n = rng.choice([0, 1, 3, 17, 60, 300])
            data = bytes(rng.randrange(256) for _ in range(n))
            order = rng.choice(["big", "little"])
            signed = rng.choice([True, False])
            byte_list = "[" + ",".join(str(b) for b in data) \
                + "]"
            body_lines.append(
                f"    show_big(&\"fb{idx}\", "
                f"toml_bigint_from_bytes_unbounded("
                f"&{byte_list}, &{q(order)}, "
                f"{str(signed).lower()}));")
            expectations[f"fb{idx}"] = str(int.from_bytes(
                data, order, signed=signed))
            value = rng.randrange(-(10 ** 60), 10 ** 60)
            body_lines.append(
                f"    match toml_bigint_to_bytes_minimal_"
                f"unbounded(&bv(&\"{value}\"), &{q(order)}, "
                f"{str(signed).lower()}) {{ "
                f"Some(bs) => {{ var line = \"tb{idx}=\"; "
                f"var i = 0; while i < bs.len() {{ "
                f"if i > 0 {{ line = line + \",\"; }} "
                f"line = line + to_string(bs[i]); "
                f"i = i + 1; }} println(line); }}, "
                f"None => println(\"tb{idx}=none\") }};")
            if value < 0 and not signed:
                expectations[f"tb{idx}"] = "none"
            else:
                length = 1
                while True:
                    try:
                        raw = value.to_bytes(
                            length, order, signed=signed)
                        break
                    except OverflowError:
                        length += 1
                expectations[f"tb{idx}"] = ",".join(
                    str(b) for b in raw)
        body = "\n".join(lines) + "\nfn main() -> Int {\n" \
            + "\n".join(body_lines) + "\n    return 0;\n}\n"
        out = yev(td, "toml.yev", ["toml"], body)
        for label, expected in expectations.items():
            check(out[label][0] == expected,
                  f"toml {label} vs Python int",
                  f"{out[label][0][:60]} != {expected[:60]}")
        check(out["badchunk"][0] == "false",
              "stream rejects non-digit chunk")
        check(all(v == "true" for v in out["chunk"]),
              "stream accepts 12000 exponent digits in chunks")

        # ---- brief audit spot checks: url/ini/encoding/random
        body = """
fn main() -> Int {
    println("url=" + match url_resolve_string(
            &"http://a/b/c/d;p?q", &"../g") {
        Some(v) => v, None => "none"
    });
    match ini_parse(&"[s]\\nk = v\\n[DEFAULT]\\nd = x\\n") {
        Ok(ini) => {
            println("ini=" + ini_get_or(&ini, &"s", &"k", &"?")
                + "/" + ini_get_or(&ini, &"s", &"d", &"?"));
        },
        Err(e) => { println("ini=ERR:" + e); }
    };
    println("b64=" + base64_encode(&"hello, yev"));
    println("b64d=" + match base64_decode(&"aGVsbG8sIHlldg==") {
        Some(v) => v, None => "none"
    });
    var rng = rng_new(42);
    var rng2 = rng_new(42);
    var same = true;
    var in_range = true;
    var i = 0;
    while i < 100 {
        let a = rng_range(&mut rng, 5, 9);
        let b = rng_range(&mut rng2, 5, 9);
        if a != b { same = false; }
        if a < 5 || a >= 9 { in_range = false; }
        i = i + 1;
    }
    println("rng=" + to_string(same) + "/" + to_string(in_range));
    return 0;
}
"""
        out = yev(td, "audit.yev",
                  ["url", "ini", "encoding", "random"], body)
        check(out["url"][0] == urljoin(
            "http://a/b/c/d;p?q", "../g"),
            "audit url resolve vs urllib", out["url"][0])
        parser = configparser.ConfigParser()
        parser.read_string("[s]\nk = v\n[DEFAULT]\nd = x\n")
        check(out["ini"][0] == parser["s"]["k"] + "/"
              + parser["s"]["d"],
              "audit ini vs configparser", out["ini"][0])
        check(out["b64"][0] == base64.b64encode(
            b"hello, yev").decode(),
            "audit base64 encode vs Python")
        check(out["b64d"][0] == "hello, yev",
              "audit base64 decode vs Python")
        check(out["rng"][0] == "true/true",
              "audit rng deterministic and in range")

    print(f"check_closure24_c: {CHECKS}/{CHECKS} passed")


if __name__ == "__main__":
    main()
