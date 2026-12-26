#!/usr/bin/env python3
"""Closure batch 17 track A: self-host macro/deprecated parity.

Closes the remainder named in docs/closure16-e.md: the
self-host parser/checker/compiler now implement variadic
macros, macro export across imports (plain/pub transitive,
names selection/renaming, alias `lib::m!(...)`, diamond
dedupe, collision diagnostics) and `@deprecated` on types,
struct fields and enum variants, in parity with Stage 0.
No new std units. Blocked tracks untouched: yev.net runtime
(UTS #46/DNSSEC), yev.device/media.

Differential: accept cases must produce byte-identical
stdout under Stage 0 and under the self-host compiler
(linked with cc -nostdlib -static), and the self-host
parser/checker must accept. Reject cases must fail in
Stage 0 and in the self-host checker/compiler with the
same message fragment; the parser must accept deprecated
uses (enforcement is checker/compiler) and reject macro
errors. Builds are sequential (memory is tight).

See docs/closure17-a.md.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "debug" / "yevc"
TMP = ROOT / "target" / "closure17-a-tmp"
CHECKS = [0]
FAILURES = []


def check(cond, label, detail=""):
    CHECKS[0] += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def run(cmd, cwd=None, timeout=600):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    return subprocess.run(cmd, cwd=cwd, capture_output=True,
                          text=True, timeout=timeout, env=env)


def ensure_yevc():
    if YEVC.exists():
        return
    env = dict(os.environ)
    env["PATH"] = (str(Path.home() / ".cargo" / "bin") + ":"
                   + env.get("PATH", ""))
    env["TMPDIR"] = str(TMP)
    r = subprocess.run(["cargo", "build"], cwd=ROOT, env=env,
                       capture_output=True, text=True,
                       timeout=900)
    if r.returncode != 0:
        print(r.stdout[-4000:], r.stderr[-4000:])
        check(False, "cargo build")


def build_tools():
    tools = {}
    for name in ("parser", "checker", "compiler"):
        exe = TMP / name
        r = run([str(YEVC), "build",
                 str(ROOT / "selfhost" / f"{name}.yev"),
                 "-o", str(exe)])
        check(r.returncode == 0, f"build selfhost {name}",
              r.stderr[-2000:])
        tools[name] = exe
    return tools


LIB = '''
fn helper(x: Int) -> Int { return x + 1; }
macro triple(x) => x * 3;
macro twice(x) => x + x;
macro with_helper(x) => helper(x) * 10;
macro sibling(x) => twice!(x) + 1;
macro sum_all(xs...) => xs.len();
macro head_tail(first, rest...) => first + rest.len();
@deprecated("use New") struct Old { v: Int }
struct S { v: Int, @deprecated("use v") old_v: Int }
enum E { A, @deprecated("use A") B, C(Int), @deprecated D(Int) }
@deprecated("gone") fn old_fn() -> Int { return 9; }
'''
LIB2 = '''
macro triple(x) => x * 100;
'''
MID = '''
import "lib.yev";
fn mid_fn() -> Int { return 5; }
'''
DEP = '''
@deprecated("use New") struct Old { v: Int, kids: List<Old> }
impl Old { fn make() -> Old { return Old { v: 1, kids: [] }; } fn get(self: &Self) -> Int { return self.v; } }
struct Wrap { o: Old }
type A = Old;
struct S { v: Int, @deprecated("use v") old_v: Int }
impl S { fn read(self: &Self) -> Int { return self.old_v; } }
enum E { A, @deprecated("use A") B, C(Int), @deprecated D(Int) }
impl E { fn is_b(self: &Self) -> Bool { return match self { B => true, _ => false }; } }
@deprecated trait T { fn f(self: &Self) -> Int; }
struct ImplOld { v: Int }
'''

TOOLS = {}


def case(name, main, files=None, accept=True, frag="",
         parser_accept=None):
    d = Path(tempfile.mkdtemp(dir=TMP))
    (d / "lib.yev").write_text(LIB)
    (d / "lib2.yev").write_text(LIB2)
    (d / "mid.yev").write_text(MID)
    for k, v in (files or {}).items():
        (d / k).write_text(v)
    (d / "main.yev").write_text(main)
    s0 = run([str(YEVC), "check", "main.yev"], d, 120)
    ck = run([str(TOOLS["checker"]), "main.yev"], d, 120)
    pa = run([str(TOOLS["parser"]), "main.yev"], d, 120)
    cp = run([str(TOOLS["compiler"]), "main.yev"], d, 120)
    if parser_accept is None:
        parser_accept = accept
    if accept:
        ok = (s0.returncode == 0 and ck.returncode == 0
              and pa.returncode == 0 and cp.returncode == 0)
        detail = (s0.stderr + ck.stderr + pa.stderr
                  + cp.stderr)[-500:]
        if ok:
            b = run([str(YEVC), "build", "main.yev", "-o",
                     "s0.bin"], d, 120)
            ok = b.returncode == 0
            detail = b.stderr[-500:]
        if ok:
            o1 = run(["./s0.bin"], d, 30)
            (d / "main.s").write_text(cp.stdout)
            link = run(["cc", "-nostdlib", "-static", "-o",
                        "sh.bin", "main.s"], d, 120)
            ok = link.returncode == 0
            detail = link.stderr[-500:]
            if ok:
                o2 = run(["./sh.bin"], d, 30)
                ok = (o1.stdout == o2.stdout
                      and o1.returncode == o2.returncode)
                detail = f"stage0={o1.stdout!r} selfhost={o2.stdout!r}"
        check(ok, f"accept {name}", detail)
    else:
        ok = True
        detail = ""
        for label, r in (("stage0", s0), ("checker", ck),
                         ("compiler", cp)):
            if r.returncode == 0:
                ok = False
                detail += f" {label} accepted;"
            elif frag and frag not in r.stderr:
                ok = False
                detail += f" {label} frag missing: {r.stderr!r};"
        if parser_accept and pa.returncode != 0:
            ok = False
            detail += f" parser rejected: {pa.stderr!r};"
        if not parser_accept and pa.returncode == 0:
            ok = False
            detail += " parser accepted;"
        check(ok, f"reject {name}", detail)


def dep_case(name, body, frag):
    case(name, DEP + body, accept=False, frag=frag,
         parser_accept=True)


def main():
    if TMP.exists():
        shutil.rmtree(TMP)
    TMP.mkdir(parents=True)
    ensure_yevc()
    TOOLS.update(build_tools())
    run_cases()
    # Outside-developer example, both compilers.
    ex = ROOT / "examples" / "closure17_a.yev"
    d = Path(tempfile.mkdtemp(dir=TMP))
    b = run([str(YEVC), "build", str(ex), "-o",
             str(d / "ex0.bin")], d, 120)
    o1 = run([str(d / "ex0.bin")], d, 30) if b.returncode == 0 else b
    cp = run([str(TOOLS["compiler"]), str(ex)], d, 120)
    ok = b.returncode == 0 and cp.returncode == 0
    if ok:
        (d / "ex.s").write_text(cp.stdout)
        link = run(["cc", "-nostdlib", "-static", "-o",
                    "ex.bin", "ex.s"], d, 120)
        ok = link.returncode == 0
        if ok:
            o2 = run(["./ex.bin"], d, 30)
            ok = o1.stdout == o2.stdout
    check(ok, "example closure17_a",
          (b.stderr + cp.stderr)[-500:])
    print(f"\n{CHECKS[0]} checks, {len(FAILURES)} failures")
    if FAILURES:
        for f in FAILURES:
            print(" -", f)
        sys.exit(1)
    print("ALL OK")


def run_cases():
    # --- macro accept ---
    case("plain", 'import "lib.yev";\nfn main() -> Int { println(triple!(7)); println(with_helper!(10)); println(sibling!(7)); println(sum_all!(1,2,3)); println(head_tail!(100,1,2)); return 0; }')
    case("alias", 'import "lib.yev" as lib;\nfn main() -> Int { println(lib::triple!(7)); println(lib::sum_all!(1,2)); println(lib::helper(1)); return 0; }')
    case("names", 'import "lib.yev" { triple, helper };\nfn main() -> Int { println(triple!(7)); println(helper(1)); return 0; }')
    case("names-renamed", 'import "lib.yev" { triple as thrice, helper as h };\nfn main() -> Int { println(thrice!(7)); println(h(1)); return 0; }')
    case("transitive", 'import "mid.yev";\nfn main() -> Int { println(triple!(7)); println(mid_fn()); return 0; }')
    case("diamond", 'import "lib.yev";\nimport "mid.yev";\nfn main() -> Int { println(triple!(7)); return 0; }')
    case("variadic-local", '''
    fn total(xs: ...Int) -> Int { var s=0; for x in xs { s=s+x; } return s; }
    macro via(xs...) => total(...xs);
    macro ht(first, rest...) => first + rest.len();
    macro none(xs...) => xs.len();
    fn main() -> Int { println(via!(10,20,12)); println(ht!(100, 5)); println(ht!(100,1,2)); println(none!(1)); return 0; }''')
    case("variadic-block", 'macro m(xs...) => { var s = 0; for x in xs { s = s + x; } s };\nfn main() -> Int { println(m!(1,2,3)); return 0; }')
    case("allow-deprecated-fn", 'import "lib.yev";\n@allow(deprecated) fn main() -> Int { println(old_fn()); return 0; }')
    # --- macro reject ---
    case("alias-plain-use", 'import "lib.yev" as lib;\nfn main() -> Int { println(triple!(7)); return 0; }', accept=False, frag="unknown macro `triple!`", parser_accept=False)
    case("names-unlisted", 'import "lib.yev" { helper };\nfn main() -> Int { println(triple!(7)); return 0; }', accept=False, frag="unknown macro `triple!`", parser_accept=False)
    case("names-unknown", 'import "lib.yev" { nope };\nfn main() -> Int { return 0; }', accept=False, frag="nope", parser_accept=True)
    case("collide-fn", 'import "lib.yev";\nfn triple(x: Int) -> Int { return x; }\nfn main() -> Int { return 0; }', accept=False, frag="collides with the top-level declaration", parser_accept=False)
    case("collide-two", 'import "lib.yev";\nimport "lib2.yev";\nfn main() -> Int { return 0; }', accept=False, frag="exported by more than one import", parser_accept=False)
    case("collide-renamed-local-macro", 'import "lib.yev" { triple as thrice };\nmacro thrice(x) => x;\nfn main() -> Int { println(thrice!(1)); return 0; }', accept=False, frag="duplicate macro", parser_accept=False)
    case("variadic-too-few", 'macro ht(first, rest...) => first;\nfn main() -> Int { println(ht!()); return 0; }', accept=False, frag="takes at least 1 argument(s) (last parameter is variadic), found 0", parser_accept=False)
    case("variadic-prefix", 'macro m(...xs) => 1;\nfn main() -> Int { println(m!(1)); return 0; }', accept=False, frag="", parser_accept=False)
    case("variadic-not-last", 'macro m(xs..., y) => y;\nfn main() -> Int { println(m!(1,2)); return 0; }', accept=False, frag="must be the last parameter", parser_accept=False)
    case("unknown-macro", 'fn main() -> Int { println(nope!(1)); return 0; }', accept=False, frag="unknown macro `nope!`", parser_accept=False)
    # --- deprecated accept ---
    # note impl T for ImplOld is deprecated trait -> reject; separate below
    case("dep-accept-owner", '''
    @deprecated("use New") struct Old { v: Int, kids: List<Old> }
    impl Old { fn make() -> Old { return Old { v: 1, kids: [] }; } fn get(self: &Self) -> Int { return self.v; } }
    struct S { v: Int, @deprecated("use v") old_v: Int }
    impl S { fn read(self: &Self) -> Int { return self.old_v; } fn write(self: &mut Self) -> Unit { self.old_v = 3; } }
    enum E { A, @deprecated("use A") B }
    impl E { fn make_b() -> E { return E::B; } fn is_b(self: &Self) -> Bool { return match self { B => true, _ => false }; } }
    @allow(deprecated) fn main() -> Int {
      let o: Old = Old { v: 2, kids: [] };
      var s: S = S { v: 1, old_v: 5 };
      println(o.v + s.old_v);
      match E::B { B => { println(7); }, _ => { println(0); } };
      println(Old::make().get());
      return 0;
    }''')
    case("dep-accept-decl", '''
    @deprecated("use New") struct Old { v: Int }
    struct Wrap { o: Old }
    type A = Old;
    trait U { fn f(self: &Self, o: Old) -> Int; }
    fn main() -> Int { println(1); return 0; }''')
    case("dep-accept-pattern", '''
    struct S { v: Int, @deprecated("use v") old_v: Int }
    @allow(deprecated) fn make() -> S { return S { v: 1, old_v: 2 }; }
    fn main() -> Int { let s: S = make(); match s { S { v, old_v } => { println(v + old_v); } }; return 0; }''')
    case("dep-accept-method-on-value", '''
    @deprecated("use New") struct Old { v: Int }
    impl Old { fn get(self: &Self) -> Int { return self.v; } }
    @allow(deprecated) fn make() -> Old { return Old { v: 4 }; }
    fn main() -> Int { println(make().get()); return 0; }''')
    case("dep-accept-derive", '''
    @derive(Debug) @deprecated("use New") struct Old { v: Int, kids: List<Old> }
    impl Old { fn make() -> Old { return Old { v: 1, kids: [] }; } }
    @allow(deprecated) fn main() -> Int { println(Old::make().v); return 0; }''')
    # --- deprecated reject ---
    dep_case("dep-type-param", 'fn f(o: Old) -> Int { return o.v; }\nfn main() -> Int { return 0; }', "use of deprecated type `Old`")
    dep_case("dep-type-list", 'fn f(o: List<Old>) -> Int { return o.len(); }\nfn main() -> Int { return 0; }', "use of deprecated type `Old`")
    dep_case("dep-type-let", 'fn main() -> Int { let o: Old = Old::make(); return o.v; }', "use of deprecated type `Old`")
    dep_case("dep-type-lit", 'fn main() -> Int { let o = Old { v: 1, kids: [] }; return o.v; }', "use of deprecated type `Old`")
    dep_case("dep-type-assoc", 'fn main() -> Int { println(Old::make().v); return 0; }', "use of deprecated type `Old`")
    dep_case("dep-field-read", 'fn main() -> Int { let s: S = S { v: 1, old_v: 2 }; return s.old_v; }', "use of deprecated field `old_v` of `S`")
    dep_case("dep-field-write", 'fn main() -> Int { var s: S = S { v: 1, old_v: 2 }; s.old_v = 3; return s.v; }', "use of deprecated field `old_v` of `S`")
    dep_case("dep-field-lit", 'fn main() -> Int { let s: S = S { v: 1, old_v: 2 }; return s.v; }', "use of deprecated field `old_v` of `S`")
    dep_case("dep-variant-unit", 'fn main() -> Int { let e: E = E::B; return 0; }', "use of deprecated variant `E::B`")
    dep_case("dep-variant-payload", 'fn main() -> Int { let e: E = E::D(1); return 0; }', "use of deprecated variant `E::D`")
    dep_case("dep-variant-pattern", 'fn main() -> Int { let e: E = E::A; match e { B => { return 1; }, _ => { return 0; } } }', "use of deprecated variant `E::B`")
    dep_case("dep-variant-pattern-payload", 'fn main() -> Int { let e: E = E::A; match e { D(x) => { return x; }, _ => { return 0; } } }', "use of deprecated variant `E::D`")
    dep_case("dep-trait-impl", 'struct Z { v: Int }\nimpl T for Z { fn f(self: &Self) -> Int { return self.v; } }\nfn main() -> Int { return 0; }', "use of deprecated type `T`")
    dep_case("dep-const-type", 'const X: Old = Old { v: 1, kids: [] };\nfn main() -> Int { return 0; }', "use of deprecated type `Old`")
    dep_case("dep-turbofish", 'fn id<U>(x: U) -> U { return x; }\nfn main() -> Int { let o = id::<Old>(Old::make()); return o.v; }', "use of deprecated type `Old`")
    dep_case("dep-generic-lit", '@deprecated("x") struct Box2<U> { v: U }\nfn main() -> Int { let b: Box2<Int> = Box2 { v: 1 }; return b.v; }', "use of deprecated type `Box2`")
    dep_case("dep-alias-use", '@deprecated("x") type Alias2 = Int;\nfn f(x: Alias2) -> Int { return x; }\nfn main() -> Int { return f(1); }', "use of deprecated type `Alias2`")
    dep_case("dep-record", '@deprecated("x") record R { v: Int }\nfn main() -> Int { let r = R { v: 1 }; return r.v; }', "use of deprecated type `R`")
    case("dep-class-field-annot", 'class C { @deprecated v: Int }\nfn main() -> Int { return 0; }', accept=False, frag="class fields", parser_accept=False)

    # cross-file deprecated
    case("dep-imported-type", 'import "lib.yev";\nfn main() -> Int { let o: Old = Old { v: 1 }; return o.v; }', accept=False, frag="use of deprecated type `Old`", parser_accept=True)
    case("dep-imported-field", 'import "lib.yev";\nfn main() -> Int { let s: S = S { v: 1, old_v: 2 }; return s.v; }', accept=False, frag="use of deprecated field `old_v` of `S`", parser_accept=True)
    case("dep-imported-variant", 'import "lib.yev";\nfn main() -> Int { let e: E = E::B; return 0; }', accept=False, frag="use of deprecated variant `E::B`", parser_accept=True)
    case("dep-imported-allow", 'import "lib.yev";\n@allow(deprecated) fn main() -> Int { let o: Old = Old { v: 3 }; println(o.v); return 0; }')
    # sibling macro under alias/names: stage0 remainder, reject parity
    case("sibling-alias", 'import "lib.yev" as lib;\nfn main() -> Int { println(lib::sibling!(7)); return 0; }', accept=False, frag="unknown macro", parser_accept=False)
    case("sibling-names", 'import "lib.yev" { sibling };\nfn main() -> Int { println(sibling!(7)); return 0; }', accept=False, frag="unknown macro", parser_accept=False)
    case("sibling-names-both", 'import "lib.yev" { sibling, twice };\nfn main() -> Int { println(sibling!(7)); return 0; }')
    # cfg / pub import
    case("cfg-import-macro", 'import "lib.yev" if linux;\nfn main() -> Int { println(triple!(7)); return 0; }')
    case("cfg-import-dropped", 'import "lib.yev" if windows;\nfn main() -> Int { println(triple!(7)); return 0; }', accept=False, frag="unknown macro `triple!`", parser_accept=False)
    case("pub-import-macro", 'pub import "lib.yev";\nfn main() -> Int { println(triple!(7)); return 0; }')
    # f-string macro invocation local + alias
    case("fstring-local-macro", 'macro triple(x) => x * 3;\nfn main() -> Int { println(f"{triple!(7)}"); return 0; }')
    case("fstring-alias-macro", 'import "lib.yev" as lib;\nfn main() -> Int { println(f"{lib::triple!(7)}"); return 0; }')
    case("fstring-plain-imported", 'import "lib.yev";\nfn main() -> Int { println(f"{triple!(7)}"); return 0; }')
    # generic deprecated variant / enum
    case("dep-generic-variant", '''
    enum G<U> { Ok2(U), @deprecated("x") Bad2(U) }
    fn main() -> Int { let g: G<Int> = G::Bad2(1); return 0; }''', accept=False, frag="use of deprecated variant `G::Bad2`", parser_accept=True)
    case("dep-generic-enum", '''
    @deprecated("x") enum G<U> { Ok2(U) }
    fn main() -> Int { let g: G<Int> = G::Ok2(1); return 0; }''', accept=False, frag="use of deprecated type `G`", parser_accept=True)
    case("dep-class", '''
    @deprecated("x") class C { v: Int }
    fn main() -> Int { let c: C = C { v: 1 }; return c.v; }''', accept=False, frag="use of deprecated type `C`", parser_accept=True)
    case("dep-union", '''
    @deprecated("x") union U { A(Int), B }
    fn main() -> Int { let u: U = U::B; return 0; }''', accept=False, frag="use of deprecated type `U`", parser_accept=True)
    case("dep-interface-impl", '''
    @deprecated("x") interface I { fn f(self: &Self) -> Int; }
    struct Z { v: Int }
    impl I for Z { fn f(self: &Self) -> Int { return self.v; } }
    fn main() -> Int { return 0; }''', accept=False, frag="use of deprecated type `I`", parser_accept=True)
    case("dep-actor-annot", '@deprecated actor A { v: Int }\nfn main() -> Int { return 0; }', accept=False, frag="", parser_accept=False)
    case("dep-trait-method-annot", 'trait T { @deprecated fn f(self: &Self) -> Int; }\nfn main() -> Int { return 0; }', accept=False, frag="trait methods", parser_accept=False)
    # macro in imported file using deprecated type in body: expansion site check
    case("macro-body-deprecated", '''
    @deprecated("x") struct Old { v: Int }
    macro make_old() => Old { v: 1 };
    fn main() -> Int { let o = make_old!(); return o.v; }''', accept=False, frag="use of deprecated type `Old`", parser_accept=True)


if __name__ == "__main__":
    main()
