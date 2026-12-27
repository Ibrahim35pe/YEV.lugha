#!/usr/bin/env python3
"""Closure batch 25 track C checks: Stage 5 tails.

Differential Stage 0 vs self-host parser/checker/
compiler for the forms closed in this batch:
generic-owner static/lazy, derive-Eq operators, lazy
cache representation/Debug label, Array<T, N>,
rich-import visibility, nested generic bound
violations in never-instantiated templates,
associated types, boxed dyn Trait, callable fn
fields, and imported-body error filename prefixes
(including the parser checking imported files and
the compiler naming an imported file with unbalanced
delimiters). Accept cases must produce byte-identical
stdout from the Stage 0 binary and the self-host
compiler binary; reject cases must be rejected by
Stage 0 and by the named self-host tools with the
named diagnostic fragment.

Sequential; scratch under target/check-tmp. No new
std units. Blocked tracks (yev.net runtime
UTS #46/DNSSEC, yev.device/media) untouched; phone
proof last.

Run:  python3 scripts/check_closure25_c.py
Env:  TOOLS_DIR=<dir with parser/checker/compiler>
      (default: build them into the scratch dir)
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure25-c"
TOOLS = Path(os.environ.get("TOOLS_DIR", TMP / "tools"))
CHECKS = 0
FAILURES = []


def run(cmd):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    r = subprocess.run(cmd, capture_output=True,
                       text=True, timeout=600, env=env)
    return r.returncode, r.stdout, r.stderr


def check(label, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def build_tools():
    if os.environ.get("TOOLS_DIR"):
        return
    TOOLS.mkdir(parents=True, exist_ok=True)
    for name in ("parser", "checker", "compiler"):
        rc, out, err = run(
            [str(YEVC), "build",
             str(ROOT / "selfhost" / f"{name}.yev"),
             "-o", str(TOOLS / name)])
        check(f"build self-host {name}", rc == 0,
              err[-400:])


def fixture(name, files):
    d = TMP / name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    for rel, src in files.items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src)
    return d


def diff(name, files, main="main.yev"):
    d = fixture(name, files)
    m = d / main
    rc, out, err = run([str(YEVC), "build", str(m),
                        "-o", str(d / "bin0")])
    if rc != 0:
        check(name, False, f"stage0 build: {err[-400:]}")
        return
    rc, want, err = run([str(d / "bin0")])
    ok = rc == 0
    detail = ""
    for t in ("parser", "checker"):
        rc2, o2, e2 = run([str(TOOLS / t), str(m)])
        if rc2 != 0:
            ok = False
            detail += f" {t}: {e2[-300:]}"
    rc2, o2, e2 = run([str(TOOLS / "compiler"), str(m),
                       str(d / "p.s")])
    if rc2 != 0:
        ok = False
        detail += f" compiler: {e2[-300:]}"
    else:
        rc2, o2, e2 = run(["cc", "-nostdlib", "-static",
                           str(d / "p.s"),
                           "-o", str(d / "bin1")])
        if rc2 != 0:
            ok = False
            detail += f" link: {e2[-300:]}"
        else:
            rc2, got, e2 = run([str(d / "bin1")])
            if got != want:
                ok = False
                detail += (f" stdout want {want!r}"
                           f" got {got!r}")
    check(name, ok, detail)


def reject(name, files, code, frag,
           tools=("checker", "compiler")):
    d = fixture(name, files)
    m = d / "main.yev"
    rc, o, e = run([str(YEVC), "check", str(m)])
    ok = rc != 0 and code in e
    detail = "" if ok else f" stage0 rc={rc} {e[-300:]}"
    for t in tools:
        args = [str(TOOLS / t), str(m)]
        if t == "compiler":
            args.append(str(d / "p.s"))
        rc, o, e = run(args)
        if rc == 0:
            ok = False
            detail += f" {t} accepted"
        elif frag not in e:
            ok = False
            detail += f" {t} frag missing: {e[-300:]}"
    check(name, ok, detail)


def main():
    TMP.mkdir(parents=True, exist_ok=True)
    build_tools()
    diff("generic_static",{"main.yev":'class Box<T> { pub static count: Int = 10, pub v: T, } fn main() -> Int { println(Box::count); Box::count = 11; let b = Box { v: 1 }; let c = Box { v: "s" }; println(Box::count); println(b.v); println(c.v); return 0; }'})
    diff("generic_lazy_class",{"main.yev":'fn compute() -> Int { println("c"); return 40; } class Box<T> { pub lazy val: Int = compute() + 2, pub v: T, } fn main() -> Int { var b = Box { v: 1 }; println(b.val); println(b.val); var c = Box { v: "s" }; println(c.val); return 0; }'})
    diff("generic_lazy_struct",{"main.yev":'fn compute() -> Int { println("c"); return 40; } struct Box<T> { lazy val: Int = compute() + 2, v: T, } fn main() -> Int { var b = Box { v: 1 }; println(b.val); println(b.val); return 0; }'})
    diff("generic_lazy_T",{"main.yev":'class Box<T> { pub lazy val: T = self.v, pub v: T, } fn main() -> Int { var b = Box { v: 3 }; println(b.val); var c = Box { v: "hi" }; println(c.val); return 0; }'})
    diff("generic_lazy_self",{"main.yev":'fn compute() -> Int { return 40; } class Box<T> { pub lazy val: Int = compute(), pub v: T, pub fn show(self: &Self) -> Int { return self.val + 1; } } fn main() -> Int { var b = Box { v: 1 }; println(b.show()); return 0; }'})
    reject("generic_lazy_assign",{"main.yev":'fn compute() -> Int { return 40; } class Box<T> { pub lazy val: Int = compute(), pub v: T, } fn main() -> Int { var b = Box { v: 1 }; b.val = 9; return 0; }'},"E104","read-only")
    diff("derive_eq_op",{"main.yev":'@derive(Debug, Eq) struct S { x: Int, name: String, } fn main() -> Int { let a = S { x: 1, name: "n" }; let b = S { x: 1, name: "n" }; let c = S { x: 2, name: "n" }; println(a == b); println(a != c); println(a.debug()); return 0; }'})
    diff("derive_eq_enum",{"main.yev":'@derive(Eq, Debug) enum E { A(Int), B } fn main() -> Int { let a = E::A(1); let b = E::A(1); println(a == b); println(a != E::B); println(a.debug()); return 0; }'})
    diff("lazy_derive_eq_debug",{"main.yev":'fn compute() -> Int { return 40; } @derive(Debug, Eq) struct S { lazy v: Int = compute(), x: Int, } fn main() -> Int { let a = S { x: 1 }; let b = S { x: 1 }; println(a == b); println(a.debug()); println(a.v); println(a == b); println(b.v); println(a == b); println(a.debug()); return 0; }'})
    diff("derive_eq_list_field",{"main.yev":'@derive(Debug, Eq) struct S { v: List<Int>, x: Int, } fn main() -> Int { let a = S { v: [1, 2], x: 1 }; let b = S { v: [1, 2], x: 1 }; println(a == b); println(a.debug()); return 0; }'})
    diff("array_basic",{"main.yev":'fn sum(a: &Array<Int, 3>) -> Int { return a[0] + a[1] + a[2]; } fn main() -> Int { var a: Array<Int, 3> = [10, 20, 12]; println(sum(&a)); println(a.len()); a[1] = 30; var t = 0; for x in a { t += x; } println(t); println(a[1]); return 0; }'})
    diff("array_nested",{"main.yev":'fn main() -> Int { let a: List<Array<Int, 2>> = [[1, 2], [3, 4]]; println(a[1][0]); let b: Array<Array<Int, 2>, 2> = [[1, 2], [3, 4]]; println(b[0][1]); let c: Array<String, 2> = ["x", "y"]; println(c[1]); return 0; }'})
    diff("array_field_return",{"main.yev":'struct S { v: Array<Int, 2>, } fn make() -> Array<Int, 2> { return [7, 8]; } fn main() -> Int { let s = S { v: [1, 2] }; println(s.v[1]); println(make()[0]); var a: Array<Int, 2> = [0, 0]; a = [5, 6]; println(a[1]); return 0; }'})
    reject("array_badlen_let",{"main.yev":'fn main() -> Int { let a: Array<Int, 3> = [1, 2]; println(a.len()); return 0; }'},"E102","array literal has 2 element(s), expected Array<_, 3>",tools=("parser","checker","compiler"))
    reject("array_badlen_arg",{"main.yev":'fn f(a: Array<Int, 3>) -> Int { return a.len(); } fn main() -> Int { println(f([1, 2])); return 0; }'},"E102","array literal has 2",tools=("parser","checker","compiler"))
    reject("array_badlen_nested",{"main.yev":'fn main() -> Int { let b: Array<Array<Int, 2>, 2> = [[1, 2], [3]]; println(b[0][1]); return 0; }'},"E102","array literal has 1",tools=("parser","checker","compiler"))
    reject("array_badlen_return",{"main.yev":'fn make() -> Array<Int, 2> { return [7]; } fn main() -> Int { println(make()[0]); return 0; }'},"E102","array literal has 1",tools=("parser","checker","compiler"))
    reject("array_badlen_field",{"main.yev":'struct S { v: Array<Int, 2>, } fn main() -> Int { let s = S { v: [1] }; println(s.v[0]); return 0; }'},"E102","array literal has 1",tools=("parser","checker","compiler"))
    reject("array_const_len",{"main.yev":'const N: Int = 3; fn main() -> Int { let a: Array<Int, N> = [1, 2, 3]; println(a.len()); return 0; }'},"E002","needs a non-negative integer literal length",tools=("parser","checker","compiler"))
    reject("array_print",{"main.yev":'fn main() -> Int { let a: Array<Int, 2> = [1, 2]; println(a); return 0; }'},"E102","cannot print Array<Int, 2>",tools=("checker","compiler"))
    reject("rich_unselected",{"lib.yev":'fn chosen() -> Int { return 1; } fn unchosen() -> Int { return 2; }',"main.yev":'import "lib.yev" { chosen }; fn main() -> Int { println(unchosen()); return 0; }'},"E101","unknown function `unchosen`")
    reject("rich_alias_plain",{"lib.yev":'fn thing() -> Int { return 7; }',"main.yev":'import "lib.yev" as geo; fn main() -> Int { println(thing()); return 0; }'},"E101","unknown function `thing`")
    diff("rich_alias_ok",{"lib.yev":'fn thing() -> Int { return 7; }',"main.yev":'import "lib.yev" as geo; fn main() -> Int { println(geo::thing()); return 0; }'})
    reject("rich_transitive",{"deep.yev":'fn deep_fn() -> Int { return 5; }','lib.yev':'import "deep.yev"; fn lib_fn() -> Int { return deep_fn(); }',"main.yev":'import "lib.yev" { lib_fn }; fn main() -> Int { println(deep_fn()); return 0; }'},"E101","unknown function `deep_fn`")
    reject("rich_type_unselected",{"lib.yev":'struct Thing { x: Int, } fn make() -> Thing { return Thing { x: 1 }; }',"main.yev":'import "lib.yev" { make }; fn main() -> Int { let t: Thing = make(); println(t.x); return 0; }'},"E101","unknown type `Thing`")
    reject("rich_const",{"lib.yev":'const LIMIT: Int = 5; fn chosen() -> Int { return 1; }',"main.yev":'import "lib.yev" { chosen }; fn main() -> Int { println(LIMIT); return 0; }'},"E101","unknown name `LIMIT`")
    diff("rich_local_shadow",{"lib.yev":'fn chosen() -> Int { return 1; } fn unchosen() -> Int { return 2; }',"main.yev":'import "lib.yev" { chosen }; fn main() -> Int { let unchosen: Int = 9; println(unchosen); println(chosen()); return 0; }'})
    reject("rich_rename_orig",{"lib.yev":'fn thing() -> Int { return 7; } fn other() -> Int { return 8; }',"main.yev":'import "lib.yev" { thing as renamed }; fn main() -> Int { println(thing()); return 0; }'},"E101","unknown function `thing`")
    diff("rich_rename_ok",{"lib.yev":'fn thing() -> Int { return 7; } fn other() -> Int { return 8; }',"main.yev":'import "lib.yev" { thing as renamed }; fn main() -> Int { println(renamed()); return 0; }'})
    reject("nested_bound",{"main.yev":'trait Show { fn show(self: &Self) -> String; } fn render<T: Show>(v: &T) -> String { return v.show(); } fn wrap<U>(v: &U) -> String { return render(v); } fn main() -> Int { return 0; }'},"E102","does not declare bound `Show`")
    diff("nested_bound_ok",{"main.yev":'trait Show { fn show(self: &Self) -> String; } struct S { x: Int, } impl Show for S { fn show(self: &Self) -> String { return "s"; } } fn render<T: Show>(v: &T) -> String { return v.show(); } fn wrap<U: Show>(v: &U) -> String { return render(v); } fn main() -> Int { let s = S { x: 1 }; println(wrap(&s)); return 0; }'})
    reject("nested_bound_turbofish",{"main.yev":'trait Show { fn show(self: &Self) -> String; } fn render<T: Show>(v: &T) -> String { return v.show(); } fn wrap<U>(v: &U) -> String { return render::<U>(v); } fn main() -> Int { return 0; }'},"E102","does not declare bound `Show`")
    diff("rich_field_selected",{"lib.yev":'fn chosen() -> Int { return 1; } fn unchosen() -> Int { return 2; } struct S { unchosen: Int, }',"main.yev":'import "lib.yev" { chosen, S }; fn main() -> Int { let s = S { unchosen: 5 }; println(s.unchosen); println(chosen()); return 0; }'})
    diff("rich_method_name",{"lib.yev":'fn chosen() -> Int { return 1; } fn unchosen() -> Int { return 2; } struct S { x: Int, } impl S { fn unchosen(self: &Self) -> Int { return self.x; } }',"main.yev":'import "lib.yev" { chosen, S }; fn main() -> Int { let s = S { x: 5 }; println(s.unchosen()); println(chosen()); return 0; }'})
    reject("imported_bad_body",{"lib.yev":'fn bad() -> Int { return "nope"; }',"main.yev":'import "lib.yev"; fn main() -> Int { println(1); return 0; }'},"E102","lib.yev: error")
    reject("imported_syntax",{"lib.yev":'fn broken( -> Int { return 1; }',"main.yev":'import "lib.yev"; fn main() -> Int { println(1); return 0; }'},"E002","lib.yev:",tools=("parser","checker","compiler"))
    reject("imported_bad_transitive",{"deep.yev":'fn bad() -> Int { return "nope"; }','mid.yev':'import "deep.yev"; fn mid() -> Int { return 1; }',"main.yev":'import "mid.yev"; fn main() -> Int { println(mid()); return 0; }'},"E102","deep.yev: error")
    diff("imported_static_lazy", {"lib.yev": 'class Reg { pub static total: Int = 10, } struct Cfg { base: Int, lazy doubled: Int = self.base * 2, }', "main.yev": 'import "lib.yev"; fn main() -> Int { Reg::total += 5; println(Reg::total); let c: Cfg = Cfg { base: 21 }; println(c.doubled); println(c.doubled); return 0; }'})
    diff("imported_ok",{"lib.yev":'fn thing() -> Int { return 7; }',"main.yev":'import "lib.yev"; fn main() -> Int { println(thing()); return 0; }'})
    diff("assoc_basic",{"main.yev":'trait Iter { type Item; fn next(self: &mut Self) -> Option<Self::Item>; } struct Counter { n: Int, } impl Iter for Counter { type Item = Int; fn next(self: &mut Self) -> Option<Int> { if self.n >= 3 { return Option::None; } self.n += 1; return Option::Some(self.n); } } fn first<T: Iter>(it: &mut T) -> Option<T::Item> { return it.next(); } fn main() -> Int { var c = Counter { n: 0 }; println(match first(&mut c) { Some(v) => v, None => 0, }); println(match c.next() { Some(v) => v, None => 0, }); let x: Counter::Item = 42; println(x); return 0; }'})
    diff("assoc_string",{"main.yev":'trait Iter { type Item; fn next(self: &mut Self) -> Option<Self::Item>; } struct C { n: Int, } impl Iter for C { type Item = String; fn next(self: &mut Self) -> Option<String> { return Option::Some("hi"); } } fn first<T: Iter>(it: &mut T) -> Option<T::Item> { return it.next(); } fn main() -> Int { var c = C { n: 0 }; println(match first(&mut c) { Some(v) => v, None => "none", }); return 0; }'})
    diff("assoc_default",{"main.yev":'trait T { type Item = Int; fn get(self: &Self) -> Self::Item; } struct S { x: Int, } impl T for S { fn get(self: &Self) -> Int { return self.x; } } fn main() -> Int { let s = S { x: 3 }; println(s.get()); let y: S::Item = 4; println(y); return 0; }'})
    diff("assoc_param",{"main.yev":'trait Sink { type Item; fn put(self: &mut Self, v: Self::Item) -> Int; } struct S { x: Int, } impl Sink for S { type Item = String; fn put(self: &mut Self, v: String) -> Int { return v.len(); } } fn feed<T: Sink>(s: &mut T, v: T::Item) -> Int { return s.put(v); } fn main() -> Int { var s = S { x: 0 }; println(feed(&mut s, "hello")); return 0; }'})
    reject("assoc_wrong_sig",{"main.yev":'trait Iter { type Item; fn next(self: &mut Self) -> Option<Self::Item>; } struct C { n: Int, } impl Iter for C { type Item = Int; fn next(self: &mut Self) -> Option<String> { return Option::None; } } fn main() -> Int { return 0; }'},"E102","does not match trait")
    reject("assoc_missing",{"main.yev":'trait Iter { type Item; fn next(self: &mut Self) -> Option<Self::Item>; } struct C { n: Int, } impl Iter for C { fn next(self: &mut Self) -> Option<Int> { return Option::None; } } fn main() -> Int { return 0; }'},"E102","missing associated type `Item`",tools=("parser","checker","compiler"))
    reject("assoc_undeclared",{"main.yev":'trait T { fn get(self: &Self) -> Int; } struct S { x: Int, } impl T for S { type Item = Int; fn get(self: &Self) -> Int { return self.x; } } fn main() -> Int { return 0; }'},"E101","has no associated type `Item`",tools=("parser","checker","compiler"))
    diff("assoc_imported",{"lib.yev":'trait Iter { type Item; fn next(self: &mut Self) -> Option<Self::Item>; } struct Counter { n: Int, } impl Iter for Counter { type Item = Int; fn next(self: &mut Self) -> Option<Int> { self.n += 1; return Option::Some(self.n); } }',"main.yev":'import "lib.yev"; fn first<T: Iter>(it: &mut T) -> Option<T::Item> { return it.next(); } fn main() -> Int { var c = Counter { n: 0 }; println(match first(&mut c) { Some(v) => v, None => 0, }); let x: Counter::Item = 42; println(x); return 0; }'})
    SHAPE='trait Shape { fn area(self: &Self) -> Int; fn scaled(self: &Self, k: Int) -> Int; } struct Sq { side: Int, } impl Shape for Sq { fn area(self: &Self) -> Int { return self.side * self.side; } fn scaled(self: &Self, k: Int) -> Int { return self.area() * k; } } '
    diff("dyn_variants",{"main.yev":SHAPE+'fn describe(s: &dyn Shape) -> Int { return s.scaled(2); } fn make() -> dyn Shape { return Sq { side: 3 }; } struct Holder { s: dyn Shape, } fn main() -> Int { let one: dyn Shape = Sq { side: 2 }; println(one.area()); println(describe(&one)); println(make().area()); let h = Holder { s: Sq { side: 4 } }; println(h.s.area()); var shapes: List<dyn Shape> = [Sq { side: 1 }, Sq { side: 5 }]; println(shapes[1].area()); shapes.push(Sq { side: 6 }); println(shapes[2].area()); return 0; }'})
    diff("dyn_mut",{"main.yev":'trait Counter { fn inc(self: &mut Self) -> Int; fn get(self: &Self) -> Int; } struct C { n: Int, } impl Counter for C { fn inc(self: &mut Self) -> Int { self.n += 1; return self.n; } fn get(self: &Self) -> Int { return self.n; } } fn main() -> Int { var d: dyn Counter = C { n: 0 }; println(d.inc()); println(d.inc()); println(d.get()); var list: List<dyn Counter> = [C { n: 10 }]; println(list[0].inc()); println(list[0].get()); return 0; }'})
    diff("dyn_assign",{"main.yev":SHAPE+'fn main() -> Int { var d: dyn Shape = Sq { side: 2 }; println(d.area()); d = Sq { side: 7 }; println(d.area()); return 0; }'})
    diff("dyn_imported",{"lib.yev":'trait Shape { fn area(self: &Self) -> Int; } struct Sq { side: Int, } impl Shape for Sq { fn area(self: &Self) -> Int { return self.side * self.side; } }',"main.yev":'import "lib.yev"; fn main() -> Int { let d: dyn Shape = Sq { side: 3 }; println(d.area()); return 0; }'})
    diff("dyn_hetero",{"main.yev":SHAPE+'struct Rect { w: Int, h: Int, } impl Shape for Rect { fn area(self: &Self) -> Int { return self.w * self.h; } fn scaled(self: &Self, k: Int) -> Int { return self.area() * k; } } fn main() -> Int { var shapes: List<dyn Shape> = [Sq { side: 3 }, Rect { w: 2, h: 5 }]; var total: Int = 0; var i: Int = 0; while i < shapes.len() { total += shapes[i].area(); i += 1; } println(total); return 0; }'})
    reject("dyn_nonimpl",{"main.yev":SHAPE+'struct Other { x: Int, } fn main() -> Int { let d: dyn Shape = Other { x: 1 }; println(d.area()); return 0; }'},"E102","",("checker",))

    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        sys.exit(1)


if __name__ == "__main__":
    main()
