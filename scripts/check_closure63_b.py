#!/usr/bin/env python3
"""Closure63-b: std/toml, yaml, xml, markdown, template, smtp.

The closure62-a remainder: std prefix/byte slices that
trap on multi-byte text. Differential oracles: Python
tomllib / PyYAML / ElementTree / email, CommonMark/GFM
expectations, Jinja/Python arithmetic. Every defect was
run and verified before fixing. Additions only, no new
units (still 118):

1. toml/xml copied string bytes with slice(pos, pos+1),
   so any Arabic key/value/text/attribute trapped the
   parser (and toml's serializer escape, xml's escape/
   DTD/entity paths); bytes are copied with byte_string.
2. yaml/markdown/template/xml compared prefixes with
   slice(0, N) / slice(i, i + needle.len()): "a: مرحبا"
   trapped in the document-marker test, an Arabic
   markdown heading trapped, template replace/split/
   startswith/endswith/find/`in` trapped on Arabic.
   Byte-wise *_bytes_eq_at helpers replace them.
3. yaml explicit core tags did not resolve quoted
   scalars (!!int "12" was an error; PyYAML gives 12).
4. template Int arithmetic trapped on overflow
   (INT_MAX + 1, -INT_MIN, INT_MIN|abs, 2**63, sum past
   2^53, range(INT_MAX) through Float, 1e300 % 7);
   overflow is a template error, sums are exact.
5. smtp EHLO SIZE with a huge digit run trapped in
   smtp_parse_int (now saturates); an address literal
   with non-ASCII trapped instead of returning false.

Checks: fix markers, 118 units, Python oracles, and one
probe per unit asserting each fix. yevc from YEV_YEVC,
target/, ../yev/target/, /tmp/yev63b-target/ or PATH;
static checks still run without it.
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import tomllib
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


for unit in ("toml", "yaml", "xml", "markdown", "template", "smtp"):
    check("closure63-b fix in " + unit,
          "closure63-b" in (ROOT / "std" / (unit + ".yev"))
          .read_text())
check("118 std units",
      len(list((ROOT / "std").glob("*.yev"))) == 118)

# Oracles.
check("oracle tomllib arabic",
      tomllib.loads('"مرحبا" = "عالم"\n') == {"مرحبا": "عالم"})
try:
    import yaml as pyyaml
    check("oracle pyyaml tags/arabic",
          pyyaml.safe_load('a: !!int "12"') == {"a": 12}
          and pyyaml.safe_load('a: !!bool "true"') == {"a": True}
          and pyyaml.safe_load("a: مرحبا") == {"a": "مرحبا"})
except ImportError:
    print("skip - no PyYAML for oracle")
check("oracle ElementTree arabic",
      ET.fromstring("<جذر><عنصر>نص</عنصر></جذر>")[0].text == "نص")
check("oracle python float mod",
      1e300 % 7 == 1.0 and -1e300 % 7 == 6.0)
check("oracle python int sum exact",
      sum([9007199254740993]) == 9007199254740993)

PROBES = {'toml': 'import "{root}/std/toml.yev";\nfn main() -> Int {\n    match toml_parse(&"\\"مرحبا\\" = \\"عالم\\"\\n\'مفتاح\' = \'قيمة\'\\n\\"نص\\" = \\"\\"\\"سطر\\nآخر\\"\\"\\"\\n") {\n        Ok(v) => println("parse=" + toml_stringify(&v)),\n        Err(e) => println("err " + e),\n    };\n    var t = toml_table();\n    toml_table_put(&mut t, &"مرحبا", toml_string(&"عالم"));\n    let out = toml_stringify(&t);\n    println("ser=" + out + "valid=" + to_string(toml_is_valid(&out)));\n    println("del=" + to_string(toml_is_valid(&"a = \\"x\\u{7f}y\\"\\n"))\n        + " ctrl_comment=" + to_string(toml_is_valid(&"a = 1 # x\\u{1}\\n")));\n    return 0;\n}\n', 'yaml': 'import "{root}/std/yaml.yev";\nfn t(s: &String) -> Unit { match yaml_parse(s) { Ok(x) => println("ok " + yaml_dump(&x)), Err(e) => println("err " + e), }; }\nfn main() -> Int {\n    t(&"a: مرحبا\\n");\n    t(&"مرحبا: عالم\\n");\n    t(&"a: !!int \\"12\\"\\n");\n    t(&"a: !!bool \\"true\\"\\n");\n    t(&"a: !!float \\"1.5\\"\\n");\n    t(&"a: !!null \\"~\\"\\n");\n    t(&"a: !!bool yes\\n");\n    t(&"%مرحبا x\\n---\\na: 1\\n");\n    var m = yaml_map();\n    yaml_map_put(&mut m, &"k", yaml_string(&"مرحبا"));\n    println("dump=" + yaml_dump(&m));\n    return 0;\n}\n', 'xml': 'import "{root}/std/xml.yev";\nfn main() -> Int {\n    match xml_parse(&"<جذر><عنصر اسم=\\"قيمة\\">نص</عنصر></جذر>") {\n        Ok(x) => {\n            println("ser=" + xml_serialize(&x));\n            println("find=" + to_string(xml_find_all(&x, &"عنصر").len())\n                + " xpath=" + to_string(xml_xpath(&x, &"//عنصر[@اسم=\'قيمة\']").len())\n                + " text=" + xml_text_content(&x));\n        },\n        Err(e) => println("err " + e),\n    };\n    match xml_parse_dtd(&"<!DOCTYPE a [<!ENTITY x \\"مرحبا\\">]><a>&x;</a>") {\n        Ok(x) => println("dtd=" + xml_serialize(&x)),\n        Err(e) => println("dtd err " + e),\n    };\n    println("esc=" + xml_escape_text(&"مرحبا ]]>"));\n    return 0;\n}\n', 'markdown': 'import "{root}/std/markdown.yev";\nfn main() -> Int {\n    println(md_to_html(&"# مرحبا بالعالم\\n\\nنص **مهم** www.example.com\\n"));\n    println("slug=" + md_slug(&"مرحبا بالعالم!"));\n    println(md_to_html(&"| اسم |\\n|---|\\n| مرحبا |\\n"));\n    return 0;\n}\n', 'template': 'import "{root}/std/template.yev";\nfn r(ctx: &TplValue, s: &String) -> Unit {\n    match tpl_render(s, ctx) {\n        Ok(x) => println("ok [" + x + "]"),\n        Err(e) => println("err " + e),\n    };\n}\nfn main() -> Int {\n    var ctx = tpl_map();\n    tpl_map_put(&mut ctx, &"name", tpl_string(&"مرحبا بالعالم"));\n    tpl_map_put(&mut ctx, &"n", tpl_int(0 - 9223372036854775807 - 1));\n    tpl_map_put(&mut ctx, &"m", tpl_int(9223372036854775807));\n    tpl_map_put(&mut ctx, &"big", tpl_float(1e300));\n    r(&ctx, &"{{ name|replace(\'بالعالم\', \'يا عالم\') }}");\n    r(&ctx, &"{{ name.split(\' \')|join(\'-\') }}");\n    r(&ctx, &"{{ name.startswith(\'مر\') }} {{ name.endswith(\'لم\') }} {{ \'عالم\' in name }}");\n    r(&ctx, &"{% for x in name.split(\' \') %}{{ x }};{% endfor %}");\n    r(&ctx, &"{{ m + 1 }}");\n    r(&ctx, &"{{ -n }}");\n    r(&ctx, &"{{ n|abs }}");\n    r(&ctx, &"{{ n % -1 }}");\n    r(&ctx, &"{{ big % 7 }} {{ -big % 7 }}");\n    r(&ctx, &"{{ [9007199254740993]|sum }}");\n    r(&ctx, &"{{ range(m - 1, m, 2)|join(\',\') }}");\n    r(&ctx, &"{{ 2 ** 62 }}");\n    return 0;\n}\n', 'smtp': 'import "{root}/std/smtp.yev";\nfn main() -> Int {\n    let ehlo = smtp_parse_reply(&"250-mail.example.com\\r\\n250-SIZE 99999999999999999999999\\r\\n250 AUTH PLAIN\\r\\n");\n    let ext = smtp_parse_ehlo(&ehlo);\n    println("size=" + to_string(ext.size));\n    println("addr_ar=" + to_string(smtp_validate_address(&"a@[مرحبا]"))\n        + " addr_v6=" + to_string(smtp_validate_address(&"a@[IPv6:2001:db8::1]")));\n    println("hdr=" + smtp_encode_header_text(&"مرحبا"));\n    println("qp_len=" + to_string(smtp_qp_encode(&"مرحبا\\n").len()));\n    return 0;\n}\n'}

EXPECTED = {'toml': ['parse="مرحبا" = "عالم"', '"مفتاح" = "قيمة"', '"نص" = "سطر\\nآخر"', '', 'ser="مرحبا" = "عالم"', 'valid=true', 'del=false ctrl_comment=false'], 'yaml': ['ok a: مرحبا', '', 'ok مرحبا: عالم', '', 'ok a: 12', '', 'ok a: true', '', 'ok a: 1.5', '', 'ok a: null', '', "err yaml: tag '!!bool' does not match the value", 'ok a: 1', '', 'dump=k: مرحبا'], 'xml': ['ser=<جذر><عنصر اسم="قيمة">نص</عنصر></جذر>', 'find=1 xpath=1 text=نص', 'dtd=<a>مرحبا</a>', 'esc=مرحبا ]]&gt;'], 'markdown': ['<h1 id="مرحبا-بالعالم">مرحبا بالعالم</h1>', '<p>نص <strong>مهم</strong> <a href="http://www.example.com">www.example.com</a></p>', '', 'slug=مرحبا-بالعالم', '<table>', '<thead>', '<tr>', '<th>اسم</th>', '</tr>', '</thead>', '<tbody>', '<tr>', '<td>مرحبا</td>', '</tr>', '</tbody>', '</table>'], 'template': ['ok [مرحبا يا عالم]', 'ok [مرحبا-بالعالم]', 'ok [true true true]', 'ok [مرحبا;بالعالم;]', 'err template: line 1: integer overflow', 'err template: line 1: integer overflow', 'err template: line 1: integer overflow', 'ok [0]', 'ok [1.0 6.0]', 'ok [9007199254740993]', 'ok [9223372036854775806]', 'ok [4611686018427387904]'], 'smtp': ['size=9223372036854775807', 'addr_ar=false addr_v6=true', 'hdr==?UTF-8?B?2YXYsdit2KjYpw==?=', 'qp_len=32']}

yevc = os.environ.get("YEV_YEVC")
if not yevc:
    for cand in (ROOT / "target/release/yevc",
                 ROOT / "target/debug/yevc",
                 ROOT.parent / "yev/target/release/yevc",
                 pathlib.Path("/tmp/yev63b-target/release/yevc")):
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
            probe = pathlib.Path(td) / ("probe63b_%s.yev" % unit)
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
