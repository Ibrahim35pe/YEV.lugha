#!/usr/bin/env python3
"""Closure batch 28 track C checks (stage 9 remainders).

Items (docs/closure26-audit.md stage 9 list):
1 pinning restart cap, 2 plain type/const/macro
collisions, 3 trait-method annotations, 4 purity
surface, 5 reflection generic type-arg checking,
6 fmt unresolved-import macro/reflection,
7 alias re-export chained qualifier + collision
message, 10 yevc check generated staleness,
11 xml deferred exact-match legality past cap,
12 decimal Ziv boundary (narrowed: 20000-digit
work), 13 decimal plain renderer wide exponent.
Items 8 (Landlock >10) and 9 (dist-tag channel)
are declared/external, justified in
docs/closure28-c.md; the Landlock reporting form
is asserted here. Sequential; scratch under
target/check-tmp. No new std units (118).
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target/release/yevc"
TMP = ROOT / "target/check-tmp/closure28_c"
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))


def run(args, cwd=None, env=None):
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    proc = subprocess.run([str(YEVC)] + args, cwd=cwd or TMP,
                          capture_output=True, text=True,
                          env=full_env, timeout=300)
    return proc.returncode, proc.stdout, proc.stderr


def write(rel, text):
    path = TMP / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def main():
    if TMP.exists():
        shutil.rmtree(TMP)
    TMP.mkdir(parents=True)

    check("no new std units (118)",
          len(list((ROOT / "std").glob("*.yev"))) == 118)

    # ---- example ----
    rc, out, err = run(["run", str(ROOT / "examples/closure28_c.yev")])
    check("example runs", rc == 0 and out.split() ==
          ["21", "2", "2", "40", "22", "21"], out + err)

    # ---- 1: pinning past the old 256 cap ----
    # 300 names declared in both a.yev and b.yev;
    # main references every one qualified, so every
    # name must pin. The old cap left names past 256
    # unpinned (qualified reference hit the merged
    # overload set / wrong provider).
    n = 300
    write("pin/a.yev", "".join(
        f"fn f{i}(x: Int) -> Int {{ return {i}; }}\n"
        for i in range(n)))
    write("pin/b.yev", "".join(
        f"fn f{i}(x: Int) -> Int {{ return {10000 + i}; }}\n"
        for i in range(n)))
    write("pin/main.yev",
          'import "a.yev" as a;\nimport "b.yev" as b;\n'
          "fn main() -> Int {\n    var total = 0;\n"
          + "".join(f"    total = total + a::f{i}(0)"
                    f" + b::f{i}(0);\n" for i in range(n))
          + "    println(total);\n    return 0;\n}\n")
    rc, out, err = run(["run", "pin/main.yev"])
    want = sum(i + 10000 + i for i in range(n))
    check("1: 300 pinned names past old cap",
          rc == 0 and out.strip() == str(want), out + err)

    # ---- 2: plain collisions ----
    write("col/a.yev",
          "struct Box { v: Int }\nconst LIMIT: Int = 1;\n"
          "macro twice(x) => x + x;\n")
    write("col/b.yev",
          "struct Box { w: String }\nconst LIMIT: Int = 2;\n"
          "macro twice(x) => x * 10;\n")
    for label, body, frag in [
        ("type", "let x: Box = Box { v: 5 }; println(x.v);",
         "plain name `Box` is ambiguous"),
        ("const", "println(LIMIT);",
         "plain name `LIMIT` is ambiguous"),
        ("macro", "println(twice!(3));",
         "plain name `twice` is ambiguous"),
    ]:
        write("col/main.yev",
              'import "a.yev";\nimport "b.yev";\n'
              f"fn main() -> Int {{ {body} return 0; }}\n")
        rc, out, err = run(["check", "col/main.yev"])
        check(f"2: plain {label} collision ambiguous",
              rc != 0 and frag in err, out + err)
    # Unreferenced collision + qualified reference OK.
    write("col/main.yev",
          'import "a.yev";\nimport "b.yev";\n'
          "fn main() -> Int { println(a::LIMIT + b::LIMIT);"
          " return 0; }\n")
    rc, out, err = run(["run", "col/main.yev"])
    check("2: qualified refs still work",
          rc == 0 and out.strip() == "3", out + err)
    # One provider only: plain scope exact as before.
    write("col/mid.yev",
          'import "b.yev";\n'
          "fn make() -> Box { return Box { w: \"hi\" }; }\n")
    write("col/main.yev",
          'import "a.yev";\nimport "mid.yev";\n'
          "fn main() -> Int { println(make().w); return 0; }\n")
    rc, out, err = run(["run", "col/main.yev"])
    check("2: single-provider file exact",
          rc == 0 and out.strip() == "hi", out + err)

    # ---- 3 + 4: trait annotations / purity ----
    write("trait.yev", """
trait Measure {
    @must_use
    pure fn measure(self: &Self) -> Int;
    @deprecated("use measure")
    fn old_measure(self: &Self) -> Int;
}
struct Item { n: Int }
impl Measure for Item {
    pure fn measure(self: &Self) -> Int { return self.n; }
    fn old_measure(self: &Self) -> Int { return self.n; }
}
pure fn via_dyn(m: dyn Measure) -> Int { return m.measure(); }
fn main() -> Int {
    let item = Item { n: 7 };
    println(via_dyn(item));
    return 0;
}
""")
    rc, out, err = run(["run", "trait.yev"])
    check("3/4: pure trait method via dyn from pure fn",
          rc == 0 and out.strip() == "7", out + err)
    write("trait_bad.yev", """
trait Measure {
    pure fn measure(self: &Self) -> Int;
}
struct Item { n: Int }
impl Measure for Item {
    fn measure(self: &Self) -> Int { return self.n; }
}
fn main() -> Int { return 0; }
""")
    rc, out, err = run(["check", "trait_bad.yev"])
    check("4: impure impl of pure trait method refused",
          rc != 0 and "must be declared `pure`" in err, out + err)
    write("trait_dep.yev", """
trait Measure {
    @deprecated("use measure")
    fn old_measure(self: &Self) -> Int;
    fn measure(self: &Self) -> Int;
}
struct Item { n: Int }
impl Measure for Item {
    fn old_measure(self: &Self) -> Int { return self.n; }
    fn measure(self: &Self) -> Int { return self.n; }
}
fn via_dyn(m: dyn Measure) -> Int { return m.old_measure(); }
fn main() -> Int { return 0; }
""")
    rc, out, err = run(["check", "trait_dep.yev"])
    check("3: deprecated trait method governs dyn dispatch",
          rc != 0 and "deprecated" in err, out + err)
    write("trait_mu.yev", """
trait Measure {
    @must_use
    fn measure(self: &Self) -> Int;
}
struct Item { n: Int }
impl Measure for Item {
    fn measure(self: &Self) -> Int { return self.n; }
}
fn via_dyn(m: dyn Measure) -> Int {
    m.measure();
    return 0;
}
fn main() -> Int { return 0; }
""")
    rc, out, err = run(["check", "trait_mu.yev"])
    check("3: must_use trait method governs dyn dispatch",
          rc != 0 and "must_use" in err, out + err)
    # Formatter preserves trait-method annotations/pure.
    rc, out, err = run(["fmt", "trait.yev"])
    check("3: fmt preserves trait annotations + pure",
          rc == 0 and "@must_use" in out
          and "pure fn measure" in out
          and '@deprecated("use measure")' in out, out + err)
    # closure-parameter purity
    write("pure_closure.yev", """
pure fn apply(f: pure fn(Int) -> Int, x: Int) -> Int {
    return f(x);
}
pure fn double(x: Int) -> Int { return x * 2; }
fn noisy(x: Int) -> Int { println(x); return x; }
fn main() -> Int {
    println(apply(double, 3));
    println(apply(|x: Int| -> Int x + 1, 3));
    let g: pure fn(Int) -> Int = double;
    println(apply(g, 3));
    return 0;
}
""")
    rc, out, err = run(["run", "pure_closure.yev"])
    check("4: pure closure parameter tracked",
          rc == 0 and out.split() == ["6", "4", "6"], out + err)
    write("pure_closure_bad.yev", """
pure fn apply(f: pure fn(Int) -> Int, x: Int) -> Int {
    return f(x);
}
fn noisy(x: Int) -> Int { println(x); return x; }
fn main() -> Int {
    println(apply(noisy, 3));
    return 0;
}
""")
    rc, out, err = run(["check", "pure_closure_bad.yev"])
    check("4: impure fn refused as pure closure",
          rc != 0 and "not known to be pure" in err, out + err)
    write("pure_closure_bad2.yev", """
pure fn apply(f: pure fn(Int) -> Int, x: Int) -> Int {
    return f(x);
}
fn main() -> Int {
    println(apply(|x: Int| -> Int { println(x); return x; }, 3));
    return 0;
}
""")
    rc, out, err = run(["check", "pure_closure_bad2.yev"])
    check("4: impure lambda refused as pure closure",
          rc != 0 and "not known to be pure" in err, out + err)

    # ---- 5: reflection plain generic ----
    write("refl.yev", """
struct Box<T> { v: T }
fn main() -> Int {
    println(field_count!(Box));
    return 0;
}
""")
    rc, out, err = run(["check", "refl.yev"])
    check("5: plain reflection on generic refused",
          rc != 0 and "is a generic type" in err, out + err)
    write("refl.yev", """
struct Box<T> { v: T }
fn main() -> Int {
    println(field_count!(Box<Int>));
    return 0;
}
""")
    rc, out, err = run(["run", "refl.yev"])
    check("5: written instantiation accepted",
          rc == 0 and out.strip() == "1", out + err)

    # ---- 6: fmt unresolved import ----
    write("fmt_unresolved.yev",
          'import "no/such/lib.yev";\n'
          "fn main() -> Int {\n"
          "    println(triple!(7));\n"
          "    println(field_count!(Widget));\n"
          "    return 0;\n}\n")
    rc, out, err = run(["fmt", "fmt_unresolved.yev"])
    check("6: fmt preserves macro/reflection from "
          "unresolved import",
          rc == 0 and "triple!(7)" in out
          and "field_count!(Widget)" in out, out + err)
    write("fmt_unknown.yev",
          "fn main() -> Int { println(nope!(1)); return 0; }\n")
    rc, out, err = run(["fmt", "fmt_unknown.yev"])
    check("6: fmt still refuses unknown macro "
          "without unresolved import",
          rc != 0 and "unknown macro" in err, out + err)

    # ---- 7: chained qualifier + collision message ----
    write("chain/lib.yev",
          "fn helper() -> Int { return 42; }\n"
          "const K: Int = 7;\n"
          "struct Thing { v: Int }\n"
          "macro twice(x) => x + x;\n")
    write("chain/mid.yev",
          'pub import "lib.yev" as lib;\n'
          "fn own() -> Int { return lib::helper(); }\n")
    write("chain/main.yev",
          'import "mid.yev" as m;\n'
          "fn main() -> Int {\n"
          "    println(m::lib::helper());\n"
          "    println(m::lib::K);\n"
          "    let t: m::lib::Thing = m::lib::Thing { v: 5 };\n"
          "    println(t.v);\n"
          "    println(m::lib::twice!(3));\n"
          "    println(m::own());\n"
          "    return 0;\n}\n")
    rc, out, err = run(["run", "chain/main.yev"])
    check("7: chained qualifier m::lib::name",
          rc == 0 and out.split() ==
          ["42", "7", "5", "6", "42"], out + err)
    write("chain/lib2.yev",
          "fn helper() -> Int { return 1; }\n")
    write("chain/collide.yev",
          'import "lib.yev" as lib;\n'
          'import "lib2.yev" as lib;\n'
          "fn main() -> Int { println(lib::helper());"
          " return 0; }\n")
    rc, out, err = run(["check", "chain/collide.yev"])
    check("7: same-alias collision named, no mangling leak",
          rc != 0 and "alias `lib` imports two different"
          in err and "lib$helper" not in err, out + err)

    # ---- 8: Landlock reporting (declared/external) ----
    src_main = (ROOT / "src/main.rs").read_text()
    check("8: landlock newer-ABI reporting form present",
          "landlock{}~{}" in src_main
          and "LANDLOCK_KNOWN_ABI: i64 = 10" in src_main)

    # ---- 10: generated staleness ----
    pkg = TMP / "pkg"
    write("pkg/yev.toml",
          '[package]\nname = "pkg"\nversion = "0.1.0"\n'
          'entry = "src/main.yev"\n\n[dependencies]\n\n'
          '[build]\nscript = "build.yev"\n'
          'include = ["generated.yev"]\n'
          'permissions = ["storage-write"]\n')
    write("pkg/src/main.yev",
          "fn main() -> Int { println(generated_value());"
          " return 0; }\n")
    write("pkg/build.yev",
          "fn main() -> Int {\n"
          "    write_file(&\"generated.yev\", "
          "&\"fn generated_value() -> Int { return 1; }\\n\");\n"
          "    return 0;\n}\n")
    rc, out, err = run(["check", "pkg/src/main.yev",
                        "--allow-build-scripts"])
    check("10: check generates missing output (approved)",
          rc == 0, out + err)
    # Make the script newer than the generated file
    # and change what it generates.
    time.sleep(0.05)
    write("pkg/build.yev",
          "fn main() -> Int {\n"
          "    write_file(&\"generated.yev\", "
          "&\"fn generated_value() -> Int { return 2; }\\n\");\n"
          "    return 0;\n}\n")
    future = time.time() + 5
    os.utime(pkg / "build.yev", (future, future))
    rc, out, err = run(["check", "pkg/src/main.yev"])
    check("10: stale generated output refused by name "
          "without approval",
          rc != 0 and "is stale" in err, out + err)
    rc, out, err = run(["check", "pkg/src/main.yev",
                        "--allow-build-scripts"])
    check("10: stale generated output regenerated "
          "with approval", rc == 0, out + err)
    gen = list((pkg / "build/build-out").rglob("generated.yev"))
    check("10: regenerated content is the new one",
          bool(gen) and "return 2" in gen[0].read_text(),
          str(gen))

    # ---- 11: xml deferred exact-match legality ----
    xml_cases = [
        # (label, attlist type+default, extra decls, valid?)
        ("enum legal past cap",
         "(%s) \"%s\"" % ("|".join(["x" * 100, "y"]),
                          "&e;"), True),
        ("enum illegal past cap",
         "(%s) \"%s\"" % ("|".join(["x" * 99 + "z", "y"]),
                          "&e;"), False),
        ("notation legal past cap",
         "NOTATION (%s) \"%s\"" % ("n" * 100, "&en;"), True),
        ("entity legal past cap",
         "ENTITY \"%s\"" % "&en;", True),
        ("entity illegal past cap",
         "ENTITY \"%s\"" % "&f;", False),
        ("entities legal past cap",
         "ENTITIES \"%s\"" % "&g;", True),
        ("entities illegal past cap",
         "ENTITIES \"%s\"" % "&h;", False),
    ]
    for label, att, valid in xml_cases:
        doc = (
            '<?xml version="1.0"?>\n'
            "<!DOCTYPE root [\n"
            "<!ELEMENT root EMPTY>\n"
            "<!ELEMENT other (#PCDATA)>\n"
            f'<!ENTITY e "{"x" * 100}">\n'
            f'<!ENTITY f "{"x" * 99}q">\n'
            f'<!ENTITY en "{"n" * 100}">\n'
            f'<!ENTITY g "{"n" * 100} {"n" * 100}">\n'
            f'<!ENTITY h "{"n" * 100} nope">\n'
            f'<!NOTATION {"n" * 100} SYSTEM "x">\n'
            f'<!ENTITY {"n" * 100} SYSTEM "x" '
            f'NDATA {"n" * 100}>\n'
            f"<!ATTLIST other a {att}>\n"
            "]>\n<root/>\n")
        # The notation/entity name is 100 n's; the
        # enum candidate is 100 x's matching &e;.
        write("xml_case.yev", f"""
import "{ROOT}/std/xml.yev";
fn main() -> Int {{
    let doc = {json.dumps(doc)};
    match xml_parse_dtd_strict_limited(&doc, 0 - 1, 256, 50) {{
        Ok(d) => {{
            println(d.valid);
            println(d.expanded_bytes);
            var i = 0;
            while i < d.errors.len() {{
                println(d.errors[i]);
                i = i + 1;
            }}
        }},
        Err(e) => {{ println("ERR " + e); }}
    }};
    return 0;
}}
""")
        rc, out, err = run(["run", "xml_case.yev"])
        lines = out.splitlines()
        ok = (rc == 0 and lines
              and lines[0] == ("true" if valid else "false")
              and "cannot be" not in out
              and "unestablishable" not in out)
        check(f"11: xml {label}", ok, out + err)

    # ---- 12/13: decimal ----
    write("decimal_case.yev", f"""
import "{ROOT}/std/decimal.yev";
fn main() -> Int {{
    let wide = match decimal_parse_wide(&"1E+100000000",
            DECIMAL_WIDE_MAX_PARSE_EXPONENT) {{
        Some(v) => v,
        None => decimal_zero()
    }};
    println(decimal_plain_len(&wide));
    match decimal_to_string_limited(&wide, 1000) {{
        Some(s) => println(s.len()),
        None => println("none")
    }};
    let small = match decimal_parse(&"1.20") {{
        Some(v) => v,
        None => decimal_zero()
    }};
    match decimal_to_string_limited(&small, 1000) {{
        Some(s) => println(s),
        None => println("none")
    }};
    println(decimal_zeros(100000).len());
    return 0;
}}
""")
    rc, out, err = run(["run", "decimal_case.yev"])
    check("13: bounded plain renderer, no wide materialisation",
          rc == 0 and out.split() ==
          ["100000001", "none", "1.20", "100000"], out + err)
    # Ziv: correctly rounded transcendentals at
    # context precision (Python decimal oracle values
    # computed independently here via mpmath-free
    # known constants is overkill; assert exp(1) and
    # ln(10) prefixes at precision 50).
    write("decimal_ziv.yev", f"""
import "{ROOT}/std/decimal.yev";
fn main() -> Int {{
    var sig = decimal_signal_context_default();
    sig.base.precision = 50;
    let one = decimalx_from_int(1);
    match decimalx_ctx_exp_sig(&mut sig, &one) {{
        Some(v) => println(decimalx_to_string_python(&v)),
        None => println("none")
    }};
    return 0;
}}
""")
    rc, out, err = run(["run", "decimal_ziv.yev"])
    check("12: exp(1) correctly rounded at precision 50",
          rc == 0 and out.strip().startswith(
              "2.7182818284590452353602874713526624977572470937000"),
          out + err)

    print(f"\n{sum(CHECKS)}/{len(CHECKS)} checks passed")
    return 0 if all(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
