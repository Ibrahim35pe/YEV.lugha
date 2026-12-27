#!/usr/bin/env python3
"""Closure batch 26 track E checks (stage 9 tails).

Two named stage-9 remainders closed:

- `pub import "x" as alias;` (closure24-a): the alias
  qualifier is re-exported, so importers of the
  declaring file reach the copy as `alias::name`
  (function, const, type, macro); plain names are
  not brought in. A plain `pub import` of that file
  re-exports the alias further; a private import
  does not.
- xml deferred ATTLIST defaults (closure24-c): a
  deferred default's NMTOKEN(S)/IDREF(S) legality is
  decided from the summarised expansion past
  max_expanded, and a #FIXED default past the cap
  with an instance carrying the attribute is
  compared by streaming instead of failing the
  parse. Expected validity follows XML 1.0 DTD
  rules; small analogues are cross-checked against
  libxml2 (lxml) where it is not lenient.

Sequential; scratch under target/check-tmp. No new
std units. Blocked tracks (yev.net runtime
UTS #46/DNSSEC, yev.device/media) untouched; phone
proof last.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure26-e"
CHECKS = 0
FAILURES = []


def check(label, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def run_fixture(name, files, main="main.yev", cmd="run"):
    d = TMP / name
    if d.exists():
        shutil.rmtree(d)
    for rel, src in files.items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src)
    env = dict(os.environ)
    env["TMPDIR"] = str(ROOT / "target" / "check-tmp")
    return subprocess.run([str(YEVC), cmd, str(d / main)],
                          capture_output=True, text=True,
                          timeout=300, env=env)


def expect_run(name, files, want, main="main.yev"):
    r = run_fixture(name, files, main)
    check(name, r.returncode == 0 and r.stdout.strip() == want,
          f"rc={r.returncode} out={r.stdout!r} err={r.stderr[:300]!r}")


def expect_fail(name, files, needle, main="main.yev"):
    r = run_fixture(name, files, main)
    check(name, r.returncode != 0 and needle in r.stderr,
          f"rc={r.returncode} out={r.stdout!r} err={r.stderr[:300]!r}")


LIB = (
    "fn helper() -> Int { return 41; }\n"
    "fn pick(x: Int) -> Int { return x + 1; }\n"
    "fn pick(x: String) -> Int { return x.len() + 100; }\n"
    "const ANSWER: Int = 42;\n"
    "struct Box { v: Int }\n"
    "impl Box { fn get(self: &Self) -> Int { return self.v; } }\n"
    "macro inner() => 40;\n"
    "macro outer() => inner!() + helper() - 39;\n"
)
MID = 'pub import "lib.yev" as lib;\n'

# --- alias re-export: basics -----------------------

expect_run("alias re-export fn/const/type/overloads", {
    "lib.yev": LIB, "mid.yev": MID,
    "main.yev": 'import "mid.yev";\n'
    "fn main() -> Int {\n"
    "    let b = lib::Box { v: lib::helper() };\n"
    "    println(b.get() + lib::ANSWER + lib::pick(1)"
    " + lib::pick(\"abcd\"));\n"
    "    return 0;\n}\n",
}, "189")

expect_fail("alias re-export brings no plain names", {
    "lib.yev": LIB, "mid.yev": MID,
    "main.yev": 'import "mid.yev";\n'
    "fn main() -> Int { println(helper()); return 0; }\n",
}, "unknown function `helper`")

expect_run("alias re-export macro with siblings", {
    "lib.yev": LIB, "mid.yev": MID,
    "main.yev": 'import "mid.yev";\n'
    "fn main() -> Int { println(lib::outer!()); return 0; }\n",
}, "42")

expect_run("declaring file uses its own alias", {
    "lib.yev": LIB,
    "mid.yev": MID
    + "fn via() -> Int { return lib::helper() + 1; }\n",
    "main.yev": 'import "mid.yev";\n'
    "fn main() -> Int { println(via() + lib::helper());"
    " return 0; }\n",
}, "83")

expect_run("hyphenated alias re-export", {
    "lib.yev": LIB,
    "mid.yev": 'pub import "lib.yev" as my-lib;\n',
    "main.yev": 'import "mid.yev";\n'
    "fn main() -> Int { println(my-lib::helper() + 1);"
    " return 0; }\n",
}, "42")

expect_run("plain pub import re-exports the alias", {
    "lib.yev": LIB, "mid.yev": MID,
    "top.yev": 'pub import "mid.yev";\n',
    "main.yev": 'import "top.yev";\n'
    "fn main() -> Int { println(lib::helper() + 1);"
    " return 0; }\n",
}, "42")

expect_fail("private import does not re-export alias", {
    "lib.yev": LIB, "mid.yev": MID,
    "top.yev": 'import "mid.yev";\n'
    "fn via() -> Int { return lib::helper(); }\n",
    "main.yev": 'import "top.yev";\n'
    "fn main() -> Int { println(lib::helper()); return 0; }\n",
}, "lib")

expect_run("two importers share the alias copy", {
    "lib.yev": LIB, "mid.yev": MID,
    "other.yev": 'import "mid.yev";\n'
    "fn other() -> Int { return lib::helper(); }\n",
    "main.yev": 'import "mid.yev";\nimport "other.yev";\n'
    "fn main() -> Int { println(other() + lib::helper());"
    " return 0; }\n",
}, "82")

expect_run("own declaration beside alias qualifier", {
    "lib.yev": LIB, "mid.yev": MID,
    "main.yev": 'import "mid.yev";\n'
    "fn helper() -> Int { return 1; }\n"
    "fn main() -> Int { println(helper() + lib::helper());"
    " return 0; }\n",
}, "42")

expect_run("cfg alias re-export", {
    "lib.yev": LIB,
    "mid.yev": 'pub import "lib.yev" as lib if linux;\n',
    "main.yev": 'import "mid.yev";\n'
    "fn main() -> Int { println(lib::helper() + 1);"
    " return 0; }\n",
}, "42")

expect_run("two alias re-exports share one copy", {
    "lib.yev": LIB, "mid1.yev": MID, "mid2.yev": MID,
    "main.yev": 'import "mid1.yev";\nimport "mid2.yev";\n'
    "fn main() -> Int { println(lib::helper() + 1);"
    " return 0; }\n",
}, "42")

expect_run("two plain alias imports share one copy", {
    "lib.yev": LIB,
    "a1.yev": 'import "lib.yev" as lib;\n'
    "fn via1() -> Int { return lib::helper(); }\n",
    "a2.yev": 'import "lib.yev" as lib;\n'
    "fn via2() -> Int { return lib::helper(); }\n",
    "main.yev": 'import "a1.yev";\nimport "a2.yev";\n'
    "fn main() -> Int { println(via1() + via2());"
    " return 0; }\n",
}, "82")

# Formatter preserves and is idempotent.
r = run_fixture("fmt-alias-reexport", {
    "lib.yev": LIB, "mid.yev": MID,
    "main.yev": 'import "mid.yev";\n'
    "fn main() -> Int { println(lib::helper()); return 0; }\n",
}, main="mid.yev", cmd="fmt")
check("fmt preserves pub import alias",
      r.returncode == 0 and 'pub import "lib.yev" as lib;' in r.stdout,
      f"rc={r.returncode} out={r.stdout!r} err={r.stderr[:200]!r}")
if r.returncode == 0:
    d = TMP / "fmt-alias-reexport"
    (d / "mid.yev").write_text(r.stdout)
    env = dict(os.environ)
    env["TMPDIR"] = str(ROOT / "target" / "check-tmp")
    r2 = subprocess.run([str(YEVC), "fmt", str(d / "mid.yev")],
                        capture_output=True, text=True,
                        timeout=300, env=env)
    check("fmt pub import alias idempotent",
          r2.returncode == 0 and r2.stdout == r.stdout,
          f"rc={r2.returncode} err={r2.stderr[:200]!r}")

# --- xml deferred defaults -------------------------

def q(s):
    return json.dumps(s)


XML_HELPERS = """
fn show_lim(label: &String, src: &String, limit: Int)
        -> Unit {
    match xml_parse_dtd_strict_limited(
            src, 0 - 1, 256, limit) {
        Ok(doc) => {
            println(label + "=valid:" + to_string(doc.valid)
                + " expanded:" + to_string(doc.expanded_bytes));
            var i = 0;
            while i < doc.errors.len() {
                println(label + "-err=" + doc.errors[i]);
                i = i + 1;
            }
        },
        Err(e) => { println(label + "=ERR:" + e); }
    };
}
"""

DECLS = ("<!ENTITY a \"xxxxxxxxxx\">"
         "<!ENTITY b \"&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;\">")
BAD = ("<!ENTITY a \"x!xxxxxxxx\">"
       "<!ENTITY b \"&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;\">")
DIGIT = ("<!ENTITY a \"1xxxxxxxxx\">"
         "<!ENTITY b \"&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;\">")
SPACE = ("<!ENTITY a \"xxxxx xxxx\">"
         "<!ENTITY b \"&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;\">")


def doc(inner, root):
    return f"<!DOCTYPE r [{inner}]>{root}"


def unused(decls, attlist):
    return doc(decls + "<!ELEMENT r EMPTY><!ELEMENT q EMPTY>"
               + attlist, "<r/>")


CASES = [
    # (label, doc, limit, category, error-needle or None)
    ("nmtoken-ok", unused(DECLS,
     "<!ATTLIST q v NMTOKEN \"&b;\">"), 50, "valid", None),
    ("nmtoken-badchar", unused(BAD,
     "<!ATTLIST q v NMTOKEN \"&b;\">"), 50, "invalid",
     "is not a name token"),
    ("nmtoken-space", unused(SPACE,
     "<!ATTLIST q v NMTOKEN \"&b;\">"), 50, "invalid",
     "is not a name token"),
    ("nmtokens-ok", unused(SPACE,
     "<!ATTLIST q v NMTOKENS \"&b;\">"), 50, "valid", None),
    ("idref-ok", unused(DECLS,
     "<!ATTLIST q v IDREF \"&b;\">"), 50, "valid", None),
    ("idref-digit", unused(DIGIT,
     "<!ATTLIST q v IDREF \"&b;\">"), 50, "invalid",
     "is not a name"),
    ("idrefs-ok", unused(SPACE,
     "<!ATTLIST q v IDREFS \"&b;\">"), 50, "valid", None),
    ("idrefs-digit", unused(
     "<!ENTITY a \"xxxxx 1xxx\">"
     "<!ENTITY b \"&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;\">",
     "<!ATTLIST q v IDREFS \"&b;\">"), 50, "invalid",
     "is not a name"),
    ("fixed-bad", doc(DECLS + "<!ELEMENT r EMPTY>"
     "<!ATTLIST r v CDATA #FIXED \"&b;\">",
     "<r v=\"hi\"/>"), 50, "invalid", "fixed value"),
    ("fixed-ok", doc(DECLS + "<!ELEMENT r EMPTY>"
     "<!ATTLIST r v CDATA #FIXED \"&b;\">",
     "<r v=\"" + "x" * 100 + "\"/>"), 50, "valid", None),
    ("fixed-tokenized-collapse", doc(DECLS
     + "<!ELEMENT r EMPTY>"
     "<!ATTLIST r v NMTOKENS #FIXED \"&b; &b;\">",
     "<r v=\"  " + "x" * 100 + "   " + "x" * 100
     + "  \"/>"), 50, "valid", None),
    ("fixed-applied-still-capped", doc(DECLS
     + "<!ELEMENT r EMPTY>"
     "<!ATTLIST r v CDATA #FIXED \"&b;\">",
     "<r/>"), 50, "err", None),
    ("enum-still-named", unused(DECLS,
     "<!ATTLIST q v (x|y) \"&b;\">"), 50, "invalid",
     "not in the enumeration"),
]

lines = [f"    show_lim(&{q(label)}, &{q(d)}, {limit});"
         for label, d, limit, _, _ in CASES]
body = (f'import "{ROOT}/std/xml.yev";\n' + XML_HELPERS
        + "\nfn main() -> Int {\n" + "\n".join(lines)
        + "\n    return 0;\n}\n")
d = TMP / "xml"
if d.exists():
    shutil.rmtree(d)
d.mkdir(parents=True)
(d / "main.yev").write_text(body)
env = dict(os.environ)
env["TMPDIR"] = str(ROOT / "target" / "check-tmp")
r = subprocess.run([str(YEVC), "run", str(d / "main.yev")],
                   capture_output=True, text=True,
                   timeout=300, env=env)
check("xml probe runs", r.returncode == 0,
      f"rc={r.returncode} err={r.stderr[:300]!r}")
out = {}
for line in r.stdout.splitlines():
    if "=" in line:
        k, v = line.split("=", 1)
        out.setdefault(k, []).append(v)
for label, _d, _limit, expected, needle in CASES:
    v = out.get(label, ["missing"])[0]
    if v.startswith("ERR:"):
        category = "err"
    elif v.startswith("valid:true"):
        category = "valid"
    else:
        category = "invalid"
    check(f"xml deferred {label}", category == expected,
          f"{v} want {expected}")
    if needle is not None:
        check(f"xml deferred {label} error named",
              any(needle in e for e in out.get(label + "-err", [])),
              str(out.get(label + "-err")))
    if expected in ("valid", "invalid"):
        check(f"xml deferred {label} uncharged",
              "expanded:0" in v, v)

print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
if FAILURES:
    raise SystemExit(1)
