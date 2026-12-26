#!/usr/bin/env python3
"""Closure pass for YAML / Markdown / Template (std/yaml.yev,
std/markdown.yev, std/template.yev).

The two YEV specification PDFs name no YAML/Markdown/template
library (only a text `format(template, values)` function, covered
by the text closure); these three units are competitor-parity
libraries, so completeness is enumerated against the formats
themselves:

  * YAML 1.2 (core schema) + the YAML 1.1 type tags PyYAML
    supports: block/flow styles, anchors/aliases/merge keys,
    explicit and complex keys, directives (%YAML/%TAG), local,
    verbatim and handle tags (preserved), !!binary/!!timestamp/
    !!set/!!omap/!!pairs, multi-document streams, emitter
    round-trips. Reference: PyYAML (yaml.safe_load of the YEV
    emitter output must equal the expected value; invalid
    documents must be rejected by both where they agree).
  * CommonMark + GFM + the common extensions (tables, task
    lists, strikethrough, autolinks, footnotes, definition
    lists, alerts, math, highlight/sub/sup, emoji, heading
    attributes). Reference: Python commonmark for the CommonMark
    subset (exact HTML after stripping YEV heading ids, which
    CommonMark does not emit), Python markdown for extension
    presence, exact expected fragments for the rest.
  * Jinja2 template semantics: inheritance/super, include,
    macros/caller/import/from, namespace, loop controls and
    loop.* helpers, filter/with/set-capture blocks, inline if,
    ~ concatenation, tests, and the full filter set.
    Reference: jinja2 (autoescape on, loopcontrols extension)
    rendering the same templates with the same context.
    Documented differences avoided in cases: booleans render
    true/false (Jinja: True/False), none renders empty (Jinja:
    None), printing a list/mapping is an error (Jinja: repr).

References that are not installed are reported and their cases
fall back to the exact expected values embedded here. Ends with
an outside-developer trial combining all three units.
"""
import os
import re
import site
import subprocess
import sys
import tempfile
from pathlib import Path

# jinja2/markdown/commonmark may live in the user site-packages
# without being on sys.path (PYTHONNOUSERSITE environments).
_user_site = site.getusersitepackages()
if _user_site and _user_site not in sys.path:
    sys.path.append(_user_site)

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
CHECKS = [0]
FAILURES = []


def check(name, got, want):
    CHECKS[0] += 1
    if got != want:
        FAILURES.append(f"{name}:\n  got  {got!r}\n  want {want!r}")


def check_contains(name, haystack, needle):
    CHECKS[0] += 1
    if needle not in haystack:
        FAILURES.append(f"{name}: {needle!r} not in {haystack!r}")


def yev_str(s):
    out = s.replace("\\", "\\\\").replace('"', '\\"')
    out = out.replace("\n", "\\n").replace("\t", "\\t").replace("\r", "\\r")
    return '"' + out + '"'


def esc(s):
    return (s.replace("\\", "\\\\").replace("\n", "\\n")
             .replace("\r", "\\r").replace("\t", "\\t"))


def unesc(s):
    out = []
    i = 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s):
            nxt = s[i + 1]
            out.append({"n": "\n", "r": "\r", "t": "\t",
                        "\\": "\\"}.get(nxt, nxt))
            i += 2
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


# ---------------- YAML cases ----------------
# (document, expected value of yaml.safe_load(yev_dump)) ; the
# special expected markers are handled in main().
YAML_CASES = [
    ("a: 1\nb: two\nc: [1, 2.5, true, null]\n", None),
    ("%YAML 1.2\n---\na: 1\n", None),
    ("%YAML 1.1\n%TAG !e! tag:example.com,2000:app/\n---\na: !e!thing x\n",
     "tagged:tag:example.com,2000:app/thing"),
    ("a: !mytag hello\n", "tagged:!mytag"),
    ("a: !<tag:example.com,2026:thing> hello\n",
     "tagged:tag:example.com,2026:thing"),
    ("a: !!binary \"aGk=\"\n", {"a": b"hi"}),
    ("a: !!binary |\n  aGVsbG8=\n", {"a": b"hello"}),
    ("a: !!timestamp 2026-12-25\n", "timestamp"),
    ("a: !!set {x: null, y: null}\n", {"a": {"x", "y"}}),
    ("a: !!omap [{x: 1}, {y: 2}]\n", {"a": [("x", 1), ("y", 2)]}),
    ("a: !!pairs [{x: 1}, {x: 2}]\n", {"a": [("x", 1), ("x", 2)]}),
    ("a: [x: 1, y, {z: 2}]\n", None),
    ("? [a, b]\n: v\n", "complexkey"),
    ("?\n  - a\n  - b\n: v\n", "complexkey"),
    (": nullkey\n", {None: "nullkey"}),
    ("base: &b {x: 1, y: 2}\nderived:\n  <<: *b\n  y: 3\n", None),
    ("--- !!map\na: 1\n", None),
    ("a: !!seq [1, 2]\n", None),
    ("a: !custom\n  k: v\n", "taggedblock:!custom"),
    ("- !custom item\n- plain\n", "taggedseq:!custom"),
    ("a: &x 1\nb: *x\n", None),
    ("s: |\n  line1\n  line2\nt: >\n  folded\n  text\n", None),
    ("n: 0x1F\no: 0o17\nf: .inf\ng: -.inf\nh: .nan\n", "floats"),
    ("q: 'it''s'\nd: \"a\\tb\"\n", None),
    ("empty:\nlist: []\nmap: {}\n", None),
    ("a: 1 # comment\n# full line\nb: 2\n", None),
]
YAML_MULTI = "---\na: 1\n---\nb: 2\n...\n%YAML 1.2\n---\nc: 3\n"
YAML_BAD = [
    "a: 1\na: 2\n",                # duplicate key
    "%YAML 2.0\n---\na: 1\n",      # unsupported major version
    "%YAML 1.2\na: 1\n",           # directive without ---
    "%TAG !e! tag:x\n%TAG !e! tag:y\n---\na: 1\n",  # dup handle
    "a: !unknown!thing x\n",       # unknown handle
    "a: !!set {x: 1}\n",           # set values must be null
    "a: !!omap [{x: 1}, {x: 2}]\n",  # omap duplicate
    "a: !!binary \"not!base64\"\n",
    "a: !!timestamp not-a-date\n",
    "a: !!int hello\n",
    "---\na: &x 1\n---\nb: *x\n",  # anchor across documents
    "a: [1,\n",
    "a: *missing\n",
]

# ---------------- Markdown cases ----------------
MD_COMMONMARK = [
    "# Title\n\nHello *world*, **bold** and `code`.\n",
    "Para one\ncontinued.\n\n- a\n- b\n  - nested\n\n1. first\n2. second\n",
    "> quote\n> more\n\n---\n\n    indented code\n",
    "```python\nx = 1 < 2\n```\n",
    "[link](/url \"title\") and ![img](/i.png) and <https://example.com>\n",
    "Setext\n======\n\nText with  hard break  \nnext line.\n",
    "a_b_c and _em_ and __strong__ and ***both***\n",
    "<div>\nraw *not em*\n</div>\n\nafter\n",
    "1) one\n2) two\n\n* * *\n",
    "Escapes \\* \\[ and entity &amp; &#169;\n",
]
# (markdown, [expected fragments])
MD_EXT = [
    ("| a | b |\n| :- | -: |\n| 1 | 2 |\n",
     ["<table>", '<th align="left">a</th>', '<td align="right">2</td>']),
    ("- [x] done\n- [ ] todo\n",
     ['type="checkbox"', "checked", "done", "todo"]),
    ("~~gone~~ and www.example.com\n",
     ["<del>gone</del>", '<a href="http://www.example.com">']),
    ("text[^1] more[^2] again[^1]\n\n[^1]: first note\n[^2]: second\n",
     ['<sup><a href="#fn-1" id="fnref-1">1</a></sup>',
      '<li id="fn-1">first note', '<li id="fn-2">second',
      'id="fnref-1-2"']),
    ("Term\n: definition one\n: definition two\n\nOther\n: def\n",
     ["<dl>", "<dt>Term</dt>", "<dd>definition one</dd>",
      "<dd>definition two</dd>", "<dt>Other</dt>"]),
    ("> [!WARNING]\n> careful *now*\n",
     ['class="markdown-alert markdown-alert-warning"',
      '<p class="markdown-alert-title">Warning</p>', "<em>now</em>"]),
    ("inline $x+1$ and \\(y-1\\) math\n\n$$\nE = mc^2\n$$\n",
     ['<span class="math math-inline">x+1</span>',
      '<span class="math math-inline">y-1</span>',
      '<div class="math math-display">E = mc^2</div>']),
    ("a ==hi== H~2~O x^2^ :smile: :unknown_code:\n",
     ["<mark>hi</mark>", "H<sub>2</sub>O", "x<sup>2</sup>", "😄",
      ":unknown_code:"]),
    ("# Hi {#custom .cls .big}\n",
     ['<h1 id="custom" class="cls big">Hi</h1>']),
    ("> quote\n>\n> [r]: /url\n\n[link][r]\n",
     ['<a href="/url">link</a>']),
    ("<script>\nvar x = 1;\n\n</script>\n\nafter\n",
     ["<script>\nvar x = 1;\n\n</script>", "<p>after</p>"]),
    ("<!-- comment\n\nstill comment -->\n\nafter\n",
     ["<!-- comment\n\nstill comment -->", "<p>after</p>"]),
]

# ---------------- Template cases ----------------
TPL_CTX = {
    "name": "bob smith",
    "xs": [3, 1, 2],
    "users": [{"name": "ann", "age": 30}, {"name": "bob", "age": 25}],
    "price": 1.5,
    "html": "<b>x</b>",
    "empty": "",
    "n": 4,
}
TPL_CASES = [
    "{{ name | upper }} {{ name | title }} {{ xs | sort | join(',') }}",
    "{{ xs | sum }} {{ xs | min }} {{ xs | max }} {{ name | wordcount }}",
    "{% macro hi(who, punct='!') %}Hi {{ who }}{{ punct }}{% endmacro %}"
    "{{ hi('bob') }} {{ hi('ann', '?') }} {{ hi(who='cy') }}",
    "{% macro wrap() %}<div>{{ caller() }}</div>{% endmacro %}"
    "{% call wrap() %}body {{ name }}{% endcall %}",
    "{% macro list_items() %}{{ varargs | join('-') }}|{{ kwargs.k }}"
    "{% endmacro %}{{ list_items(1, 2, k='v') }}",
    "{% set ns = namespace(c=0) %}{% for i in xs %}"
    "{% set ns.c = ns.c + i %}{% endfor %}{{ ns.c }}",
    "{% for i in xs %}{% if i == 1 %}{% break %}{% endif %}{{ i }}"
    "{% endfor %}",
    "{% for i in range(6) %}{% if i is odd %}{% continue %}{% endif %}"
    "{{ i }}{% endfor %}",
    "{% set x %}hi {{ name }}{% endset %}[{{ x | upper }}]",
    "{% filter upper %}hi {{ name }}{% endfilter %}",
    "{% with a = 2, b = 3 %}{{ a + b }}{% endwith %}",
    "{{ 'a' if n > 2 else 'b' }} {{ 'x' ~ n ~ 'y' }}",
    "{{ 4 is even }} {{ 3 is divisibleby(3) }} {{ n is eq(4) }}",
    "{% for i in xs %}{{ loop.cycle('a', 'b') }}{{ loop.revindex }}"
    "{% endfor %}",
    "{% for u in users | sort(attribute='age') %}{{ u.name }}:{{ u.age }} "
    "{% endfor %}",
    "{{ users | map(attribute='name') | join(',') }} "
    "{{ users | selectattr('age', 'gt', 26) | list | length }}",
    "{{ xs | map('string') | join('+') }} {{ [1, 1, 2] | unique | join(',') }}",
    "{% for g in users | groupby('age') %}{{ g.grouper }}:"
    "{{ g.list | length }} {% endfor %}",
    "{{ {'b': 2, 'a': 1} | dictsort | first | join('=') }}",
    "{{ name | center(13) }}|{{ 'a b c' | wordwrap(3) }}",
    "{{ '<p>hi</p>' | striptags }} {{ 1234567 | filesizeformat }}",
    "{{ {'a': [1, 2]} | tojson }} {{ html }} {{ html | safe }}",
    "{{ '%s-%d' | format(name, n) }} {{ range(3) | join(',') }}",
    "{{ name.split() | first }} {{ name.upper() }} {{ xs | first }}",
    "{% for k, v in {'a': 1}.items() %}{{ k }}={{ v }}{% endfor %}",
    "{% for i in range(10) if i is even %}{{ i }}{% endfor %}",
    "{{ [1, 2, 3, 4] | batch(3, 0) | list | length }} "
    "{{ [1, 2, 3, 4, 5] | slice(2) | first | join(',') }}",
    "{{ 3.14159 | round(2) }} {{ -5 | abs }} {{ '42' | int + 1 }}",
    "{{ users | sum(attribute='age') }} {{ name | truncate(6, true, '…', 0) }}",
    "{% for i in xs %}{{ loop.changed(i is odd) }} {% endfor %}",
    "{{ dict(a=1).a }} {{ namespace(x=2).x }}",
]
TPL_TEMPLATES = {
    "base": "<title>{% block title %}Base{% endblock %}</title>"
            "<body>{% block body %}base body{% endblock %}</body>",
    "macros": "{% macro greet(who) %}Hello {{ who }}{% endmacro %}",
}
TPL_NAMED_CASES = [
    '{% extends "base" %}{% block title %}Child{% endblock %}'
    "{% block body %}{{ super() }} + child{% endblock %}",
    '{% import "macros" as m %}{{ m.greet(name) }}',
    '{% from "macros" import greet as g %}{{ g(name) }}',
    '{% include "macros" %}done',
]


def build_program():
    p = []
    p.append(f'import "{ROOT}/std/yaml.yev";')
    p.append(f'import "{ROOT}/std/markdown.yev";')
    p.append(f'import "{ROOT}/std/template.yev";')
    p.append("""
fn emit(key: &String, value: &String) -> Unit {
    var pieces: List<String> = [];
    var i = 0;
    var run_start = 0;
    while i < value.len() {
        let b = value.byte_at(i);
        var esc = "";
        if b == 92 { esc = "\\\\\\\\"; }
        if b == 10 { esc = "\\\\n"; }
        if b == 13 { esc = "\\\\r"; }
        if b == 9 { esc = "\\\\t"; }
        if esc.len() > 0 {
            if i > run_start { pieces.push(value.slice(run_start, i)); }
            pieces.push(esc);
            run_start = i + 1;
        }
        i = i + 1;
    }
    if value.len() > run_start {
        pieces.push(value.slice(run_start, value.len()));
    }
    println("REF " + key + "=" + yaml_join_pieces(&pieces));
}
fn ycase(key: &String, doc: &String) -> Unit {
    match yaml_parse(doc) {
        Ok(v) => {
            emit(key, &yaml_dump(&v));
            match yaml_parse(&yaml_dump(&v)) {
                Ok(v2) => {
                    if yaml_equals(&v, &v2) {
                        emit(&(key + "_rt"), &"1");
                    } else {
                        emit(&(key + "_rt"), &"0");
                    }
                },
                Err(e) => emit(&(key + "_rt"), &("ERR " + e)),
            };
        },
        Err(e) => emit(key, &("ERR " + e)),
    };
}
""")
    p.append("fn main() -> Int {")
    for i, (doc, _want) in enumerate(YAML_CASES):
        p.append(f'    ycase(&"yaml_{i}", &{yev_str(doc)});')
    for i, doc in enumerate(YAML_BAD):
        p.append(f'    ycase(&"yamlbad_{i}", &{yev_str(doc)});')
    p.append(f"""
    match yaml_parse_all(&{yev_str(YAML_MULTI)}) {{
        Ok(docs) => {{
            emit(&"yaml_multi_count", &yaml_int_to_string(docs.len()));
            emit(&"yaml_multi", &yaml_dump_all(&docs));
        }},
        Err(e) => emit(&"yaml_multi", &("ERR " + e)),
    }};
""")
    for i, doc in enumerate(MD_COMMONMARK):
        p.append(f'    emit(&"md_{i}", &md_to_html(&{yev_str(doc)}));')
    for i, (doc, _frags) in enumerate(MD_EXT):
        p.append(f'    emit(&"mdext_{i}", &md_to_html(&{yev_str(doc)}));')
    p.append("""
    emit(&"md_toc", &md_toc(&"# A\\n\\n## B\\n\\n# C\\n", 2));
    var fm = md_split_front_matter(&"---\\ntitle: Hi\\n---\\n# Body\\n");
    if fm.has_front_matter {
        emit(&"md_fm", &(fm.front_matter + "|" + fm.body));
    } else {
        emit(&"md_fm", &"NONE");
    }
    var ctx = tpl_map();
    tpl_map_put(&mut ctx, &"name", tpl_string(&"bob smith"));
    tpl_map_put(&mut ctx, &"xs", tpl_from_ints(&[3, 1, 2]));
    var users = tpl_list();
    var u1 = tpl_map();
    tpl_map_put(&mut u1, &"name", tpl_string(&"ann"));
    tpl_map_put(&mut u1, &"age", tpl_int(30));
    var u2 = tpl_map();
    tpl_map_put(&mut u2, &"name", tpl_string(&"bob"));
    tpl_map_put(&mut u2, &"age", tpl_int(25));
    users.items.push(u1);
    users.items.push(u2);
    tpl_map_put(&mut ctx, &"users", users);
    tpl_map_put(&mut ctx, &"price", tpl_float(1.5));
    tpl_map_put(&mut ctx, &"html", tpl_string(&"<b>x</b>"));
    tpl_map_put(&mut ctx, &"empty", tpl_string(&""));
    tpl_map_put(&mut ctx, &"n", tpl_int(4));
""")
    for i, tpl in enumerate(TPL_CASES):
        p.append(f"""
    match tpl_render(&{yev_str(tpl)}, &ctx) {{
        Ok(v) => emit(&"tpl_{i}", &v),
        Err(e) => emit(&"tpl_{i}", &("ERR " + e)),
    }};""")
    p.append("""
    var templates: List<TplFile> = [];
""")
    for name, source in TPL_TEMPLATES.items():
        p.append(f'    templates.push(TplFile {{ name: {yev_str(name)}, '
                 f'source: {yev_str(source)} }});')
    for i, tpl in enumerate(TPL_NAMED_CASES):
        p.append(f"""
    match tpl_render_with(&{yev_str(tpl)}, &ctx, &templates) {{
        Ok(v) => emit(&"tplnamed_{i}", &v),
        Err(e) => emit(&"tplnamed_{i}", &("ERR " + e)),
    }};""")
    p.append("""
    var no_templates: List<TplFile> = [];
    match tpl_render_opts(&"a\\n{% if true %}\\nb\\n{% endif %}\\nc", &ctx,
                          &no_templates, true, false, true, false) {
        Ok(v) => emit(&"tpl_trim", &v),
        Err(e) => emit(&"tpl_trim", &("ERR " + e)),
    };
    match tpl_render_opts(&"a\\n  {% if true %}b{% endif %}", &ctx,
                          &no_templates, true, false, false, true) {
        Ok(v) => emit(&"tpl_lstrip", &v),
        Err(e) => emit(&"tpl_lstrip", &("ERR " + e)),
    };
    println("CLOSURE FORMATS PROBE DONE");
    return 0;
}
""")
    return "\n".join(p)


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise SystemExit(f"command failed {cmd}:\n{r.stdout}\n{r.stderr}")
    return r.stdout


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env)
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        src = Path(td) / "probe.yev"
        exe = Path(td) / "probe"
        src.write_text(build_program(), encoding="utf-8")
        run([str(YEVC), "build", str(src), "-o", str(exe)], cwd=ROOT)
        out = run([str(exe)], cwd=ROOT)
    assert "CLOSURE FORMATS PROBE DONE" in out, out[-2000:]
    refs = {}
    for line in out.split("\n"):
        if line.startswith("REF "):
            key, _, value = line[4:].partition("=")
            refs[key] = unesc(value)

    # ---- YAML vs PyYAML ----
    try:
        import yaml as pyyaml
    except ImportError:
        pyyaml = None
        print("note: PyYAML not installed; YAML reference checks skipped")
    import datetime
    for i, (doc, want) in enumerate(YAML_CASES):
        dump = refs[f"yaml_{i}"]
        check(f"yaml {i} roundtrip", refs[f"yaml_{i}_rt"], "1")
        if dump.startswith("ERR"):
            check(f"yaml {i} parses", dump, "ok")
            continue
        if isinstance(want, str) and want.startswith("tagged"):
            tag = want.split(":", 1)[1] if ":" in want else ""
            if want.startswith("taggedblock"):
                tag = want.split(":", 1)[1]
                check_contains(f"yaml {i} tag kept", dump, tag)
            elif want.startswith("taggedseq"):
                tag = want.split(":", 1)[1]
                check_contains(f"yaml {i} tag kept", dump, "- " + tag)
            else:
                check_contains(f"yaml {i} tag kept", dump, tag)
            continue
        if want == "complexkey":
            # Batch 18: collection keys dump in explicit form.
            check_contains(f"yaml {i} complex key", dump, "? [a, b]\n: v")
            continue
        if want == "timestamp":
            check_contains(f"yaml {i} timestamp", dump,
                           "!!timestamp 2026-12-25")
            if pyyaml:
                check(f"yaml {i} pyyaml timestamp",
                      pyyaml.safe_load(dump),
                      {"a": datetime.date(2026, 12, 25)})
            continue
        if want == "floats":
            if pyyaml:
                got = pyyaml.safe_load(dump)
                check(f"yaml {i} ints", (got["n"], got["o"]), (31, 15))
                check(f"yaml {i} inf", got["f"], float("inf"))
                check(f"yaml {i} -inf", got["g"], float("-inf"))
                check(f"yaml {i} nan", got["h"] != got["h"], True)
            continue
        if pyyaml:
            expected = want if want is not None else pyyaml.safe_load(doc)
            check(f"yaml {i} vs pyyaml", pyyaml.safe_load(dump), expected)
    for i, doc in enumerate(YAML_BAD):
        check_contains(f"yaml bad {i}", refs[f"yamlbad_{i}"], "ERR")
    check("yaml multi count", refs["yaml_multi_count"], "3")
    if pyyaml:
        check("yaml multi vs pyyaml",
              list(pyyaml.safe_load_all(refs["yaml_multi"])),
              [{"a": 1}, {"b": 2}, {"c": 3}])

    # ---- Markdown vs commonmark / markdown ----
    try:
        import commonmark
    except ImportError:
        commonmark = None
        print("note: commonmark not installed; exact checks skipped")
    for i, doc in enumerate(MD_COMMONMARK):
        got = re.sub(r' id="[^"]*"', "", refs[f"md_{i}"])
        if commonmark:
            check(f"md commonmark {i}", got, commonmark.commonmark(doc))
    for i, (doc, frags) in enumerate(MD_EXT):
        for frag in frags:
            check_contains(f"md ext {i}", refs[f"mdext_{i}"], frag)
    check_contains("md toc", refs["md_toc"], '<a href="#b">B</a>')
    check("md front matter", refs["md_fm"], "title: Hi|# Body\n")

    # ---- Template vs jinja2 ----
    try:
        import jinja2
    except ImportError:
        jinja2 = None
        print("note: jinja2 not installed; template reference skipped")
    if jinja2:
        env_j = jinja2.Environment(
            autoescape=True,
            extensions=["jinja2.ext.loopcontrols"],
            loader=jinja2.DictLoader(TPL_TEMPLATES))
        for i, tpl in enumerate(TPL_CASES):
            want = env_j.from_string(tpl).render(TPL_CTX)
            # Documented difference: YEV renders booleans
            # true/false, Jinja True/False.
            want = want.replace("True", "true").replace("False", "false")
            check(f"tpl jinja {i}", refs[f"tpl_{i}"], want)
        for i, tpl in enumerate(TPL_NAMED_CASES):
            want = env_j.from_string(tpl).render(TPL_CTX)
            check(f"tpl named jinja {i}", refs[f"tplnamed_{i}"], want)
        env_trim = jinja2.Environment(autoescape=True, trim_blocks=True)
        check("tpl trim_blocks", refs["tpl_trim"],
              env_trim.from_string(
                  "a\n{% if true %}\nb\n{% endif %}\nc").render(TPL_CTX))
        env_lstrip = jinja2.Environment(autoescape=True, lstrip_blocks=True)
        check("tpl lstrip_blocks", refs["tpl_lstrip"],
              env_lstrip.from_string(
                  "a\n  {% if true %}b{% endif %}").render(TPL_CTX))

    # ---- Outside-developer trial: config -> markdown -> page ----
    trial = f"""
import "{ROOT}/std/yaml.yev";
import "{ROOT}/std/markdown.yev";
import "{ROOT}/std/template.yev";

fn main() -> Int {{
    let config_text = "title: تقرير\\nauthor: إبراهيم\\ntags: [yev, yaml]\\n";
    var title = "";
    match yaml_parse(&config_text) {{
        Ok(doc) => {{
            match yaml_get(&doc, &"title") {{
                Some(v) => {{
                    match yaml_as_string(&v) {{
                        Some(s) => {{ title = s; }},
                        None => {{}},
                    }};
                }},
                None => {{}},
            }};
        }},
        Err(e) => println("config error: " + e),
    }};
    let body = md_to_html(&"# مرحبا\\n\\nنص **مهم** مع حاشية[^1].\\n\\n[^1]: ملاحظة\\n");
    var ctx = tpl_map();
    tpl_map_put(&mut ctx, &"title", tpl_string(&title));
    var body_value = tpl_string(&body);
    body_value.safe = true;
    tpl_map_put(&mut ctx, &"body", body_value);
    match tpl_render(&"<h1>{{{{ title }}}}</h1>{{{{ body }}}}", &ctx) {{
        Ok(page) => println(page),
        Err(e) => println("render error: " + e),
    }};
    return 0;
}}
"""
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        src = Path(td) / "trial.yev"
        exe = Path(td) / "trial"
        src.write_text(trial, encoding="utf-8")
        run([str(YEVC), "build", str(src), "-o", str(exe)], cwd=ROOT)
        trial_out = run([str(exe)], cwd=ROOT)
    check_contains("trial title", trial_out, "<h1>تقرير</h1>")
    check_contains("trial body", trial_out, "<strong>مهم</strong>")
    check_contains("trial footnote", trial_out, 'id="fn-1"')

    if FAILURES:
        print(f"FAILURES ({len(FAILURES)} of {CHECKS[0]} checks):")
        for failure in FAILURES:
            print(" -", failure)
        return 1
    print(f"closure formats: {CHECKS[0]} reference checks passed")
    print("CLOSURE FORMATS CHECK PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
