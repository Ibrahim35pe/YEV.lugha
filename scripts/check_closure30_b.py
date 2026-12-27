#!/usr/bin/env python3
"""Closure batch 30 track B checks: `dyn B` -> `dyn A`
upcast (Stage 0 side), where `trait B: A`.

Before this batch the coercion was E102 at every
position (only calling supertrait methods directly on
`dyn B` worked, closure29-d). The trait-object box is
`[value, method fn ptrs...]` with `dyn B` laying `B`'s
own methods out before its supertraits', so an upcast
must rebuild the box in `A`'s layout; reusing it would
dispatch `B`'s first own method where `A`'s first
method is expected. Every run check below therefore
executes supertrait methods through the upcast value
with values that differ per method and per impl, so a
wrong slot cannot pass silently.

Associated-type rule (stated in docs/closure30-b.md):
for every associated type visible through the target,
if the target fixes it (explicit binding, then a
supertrait constraint, then the trait default) the
source must fix it to exactly that type the same way;
if the target does not fix it, the coercion drops the
knowledge. Incompatible or unprovable bindings are
E102.

Self-host content is excluded by the track scope:
`selfhost/` is untouched. Sequential; scratch under
target/check-tmp.
"""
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
TMP = ROOT / "target" / "check-tmp" / "closure30-b"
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
          f"rc={r.returncode} out={r.stdout!r} err={r.stderr[:400]!r}")


def expect_fail(name, files, needle, main="main.yev"):
    r = run_fixture(name, files, main)
    check(name, r.returncode != 0 and needle in r.stderr,
          f"rc={r.returncode} out={r.stdout!r} err={r.stderr[:400]!r}")


def one(src):
    return {"main.yev": src}


# A has two methods, B adds two more before them in the
# dyn B layout, C adds one more: any slot confusion
# changes the printed values. S and T implement the
# whole chain with different arithmetic, so dispatch
# must come from the source box, not a static guess.
CHAIN = """
trait A {
    fn a1(self: &Self) -> Int;
    fn a2(self: &Self) -> Int;
    fn inc(self: &mut Self) -> Int;
    fn val(self: &Self) -> Int;
}
trait B: A {
    fn b1(self: &Self) -> Int;
    fn b2(self: &Self) -> Int;
}
trait C: B {
    fn c1(self: &Self) -> Int;
}
struct S { n: Int, }
impl A for S {
    fn a1(self: &Self) -> Int { return self.n + 1; }
    fn a2(self: &Self) -> Int { return self.n + 2; }
    fn inc(self: &mut Self) -> Int { self.n += 10; return self.n; }
    fn val(self: &Self) -> Int { return self.n; }
}
impl B for S {
    fn b1(self: &Self) -> Int { return self.n + 100; }
    fn b2(self: &Self) -> Int { return self.n + 200; }
}
impl C for S {
    fn c1(self: &Self) -> Int { return self.n + 1000; }
}
struct T { n: Int, }
impl A for T {
    fn a1(self: &Self) -> Int { return self.n + 3000; }
    fn a2(self: &Self) -> Int { return self.n + 4000; }
    fn inc(self: &mut Self) -> Int { self.n += 20; return self.n; }
    fn val(self: &Self) -> Int { return self.n; }
}
impl B for T {
    fn b1(self: &Self) -> Int { return self.n + 5000; }
    fn b2(self: &Self) -> Int { return self.n + 6000; }
}
impl C for T {
    fn c1(self: &Self) -> Int { return self.n + 7000; }
}
"""

# --- Positions: let / assignment / return / argument.
expect_run("let_upcast_dispatch", one(CHAIN + """
fn main() -> Int {
    let b: dyn B = S { n: 10 };
    let a: dyn A = b;
    println(a.a1());
    println(a.a2());
    println(a.val());
    return 0;
}
"""), "11\n12\n10")

expect_run("let_upcast_second_impl", one(CHAIN + """
fn main() -> Int {
    let b: dyn B = T { n: 10 };
    let a: dyn A = b;
    println(a.a1());
    println(a.a2());
    return 0;
}
"""), "3010\n4010")

expect_run("identity_dyn_b_unaffected", one(CHAIN + """
fn main() -> Int {
    let b: dyn B = S { n: 10 };
    let b2: dyn B = b;
    println(b2.b1());
    println(b2.b2());
    println(b2.a1());
    println(b2.a2());
    return 0;
}
"""), "110\n210\n11\n12")

expect_run("transitive_and_chained_upcast", one(CHAIN + """
fn main() -> Int {
    let c: dyn C = S { n: 10 };
    let a: dyn A = c;
    println(a.a1());
    let c2: dyn C = T { n: 10 };
    let b: dyn B = c2;
    println(b.b1());
    println(b.a2());
    let a2: dyn A = b;
    println(a2.a1());
    return 0;
}
"""), "11\n5010\n4010\n3010")

expect_run("assignment_upcast", one(CHAIN + """
fn main() -> Int {
    var a: dyn A = S { n: 1 };
    let b: dyn B = T { n: 10 };
    a = b;
    println(a.a1());
    var xs: List<dyn A> = [S { n: 2 }];
    let b2: dyn B = S { n: 20 };
    xs[0] = b2;
    println(xs[0].a2());
    return 0;
}
"""), "3010\n22")

expect_run("return_upcast", one(CHAIN + """
fn make() -> dyn A {
    let b: dyn B = S { n: 10 };
    return b;
}
fn make_tail() -> dyn A {
    let b: dyn B = T { n: 10 };
    b
}
fn main() -> Int {
    println(make().a1());
    println(make_tail().a2());
    return 0;
}
"""), "11\n4010")

expect_run("argument_upcast", one(CHAIN + """
fn take(a: dyn A) -> Int { return a.a1() + a.a2(); }
fn main() -> Int {
    let b: dyn B = S { n: 10 };
    println(take(b));
    let c: dyn C = T { n: 10 };
    println(take(c));
    return 0;
}
"""), "23\n7020")

expect_run("mutating_method_through_upcast", one(CHAIN + """
fn main() -> Int {
    let b: dyn B = S { n: 10 };
    var a: dyn A = b;
    a.inc();
    a.inc();
    println(a.val());
    println(a.a1());
    return 0;
}
"""), "30\n31")

# --- Other expected-type positions the existing dyn
# coercion supports.
expect_run("field_enum_option_result_list_tuple", one(CHAIN + """
struct Holder { a: dyn A, }
enum E { V(dyn A), W }
fn main() -> Int {
    let b: dyn B = S { n: 10 };
    let h = Holder { a: b };
    println(h.a.a1());
    let b2: dyn B = T { n: 10 };
    let e = E::V(b2);
    println(match e { V(v) => v.a1(), W => 0 });
    let b3: dyn B = S { n: 20 };
    let o: Option<dyn A> = Option::Some(b3);
    println(match o { Some(v) => v.a2(), None => 0 });
    let b4: dyn B = T { n: 20 };
    let r: Result<dyn A, String> = Result::Ok(b4);
    println(match r { Ok(v) => v.a1(), Err(_) => 0 });
    let b5: dyn B = S { n: 30 };
    let xs: List<dyn A> = [b5, T { n: 30 }];
    println(xs[0].a1());
    println(xs[1].a1());
    let b6: dyn B = S { n: 40 };
    let pair: (dyn A, Int) = (b6, 7);
    println(pair.0.a1() + pair.1);
    return 0;
}
"""), "11\n3010\n22\n3020\n31\n3030\n48")

expect_run("generic_id_and_closure_argument", one(CHAIN + """
fn id<T>(x: T) -> T { return x; }
fn main() -> Int {
    let b: dyn B = S { n: 10 };
    let a: dyn A = id(b);
    println(a.a1());
    let f = |x: dyn A| -> Int { return x.a2(); };
    let b2: dyn B = T { n: 10 };
    println(f(b2));
    return 0;
}
"""), "11\n4010")

expect_run("branch_lub_upcast", one(CHAIN + """
fn main() -> Int {
    let b: dyn B = S { n: 10 };
    let a: dyn A = T { n: 10 };
    let x = if true { b } else { a };
    println(x.a1());
    let b2: dyn B = S { n: 20 };
    let a2: dyn A = T { n: 20 };
    let y = if false { b2 } else { a2 };
    println(y.a1());
    let b3: dyn B = S { n: 30 };
    let a3: dyn A = T { n: 30 };
    let z = if true { a3 } else { b3 };
    println(z.a1());
    let s = S { n: 40 };
    let a4: dyn A = T { n: 40 };
    let w = if true { s } else { a4 };
    println(w.a1());
    return 0;
}
"""), "11\n3020\n3030\n41")

expect_run("match_lub_upcast", one(CHAIN + """
fn main() -> Int {
    let a: dyn A = T { n: 10 };
    let o: Option<dyn B> = Option::Some(S { n: 10 });
    let x = match o { Some(v) => v, None => a };
    println(x.a1());
    let a2: dyn A = T { n: 20 };
    let o2: Option<dyn B> = Option::None;
    let y = match o2 { Some(v) => v, None => a2 };
    println(y.a1());
    return 0;
}
"""), "11\n3020")

expect_run("list_lub_upcast", one(CHAIN + """
fn main() -> Int {
    let b: dyn B = S { n: 10 };
    let a: dyn A = T { n: 10 };
    let xs = [b, a];
    println(xs[0].a1());
    println(xs[1].a1());
    return 0;
}
"""), "11\n3010")

# --- References: &dyn B -> &dyn A (and &mut). The
# concrete &S -> &dyn A form was accepted before this
# batch but segfaulted; it is covered here too.
expect_run("ref_dyn_upcast", one(CHAIN + """
fn take(a: &dyn A) -> Int { return a.a1() + a.a2(); }
fn main() -> Int {
    let b: dyn B = S { n: 10 };
    println(take(&b));
    println(b.b1());
    let r: &dyn B = &b;
    println(take(r));
    let s = S { n: 20 };
    println(take(&s));
    let r2: &dyn A = &b;
    println(r2.a1());
    return 0;
}
"""), "23\n110\n23\n43\n11")

expect_run("ref_mut_dyn_upcast_mutates", one(CHAIN + """
fn bump(a: &mut dyn A) -> Int {
    a.inc();
    return a.val();
}
fn main() -> Int {
    var b: dyn B = S { n: 10 };
    println(bump(&mut b));
    println(b.val());
    println(b.b1());
    return 0;
}
"""), "20\n20\n120")

expect_fail("ref_shared_to_mut_rejected", one(CHAIN + """
fn bump(a: &mut dyn A) -> Int { return a.val(); }
fn main() -> Int {
    let b: dyn B = S { n: 10 };
    println(bump(&b));
    return 0;
}
"""), "type mismatch in argument: expected &mut dyn A, found &dyn B")

# --- Self argument / Self return / index through the
# upcast value.
expect_run("self_arg_return_index_through_upcast", one("""
trait EqA {
    fn val(self: &Self) -> Int;
    fn same(self: &Self, other: &Self) -> Bool;
    fn dup(self: &Self) -> Self;
    fn get(self: &Self, i: Int) -> Int;
}
trait EqB: EqA {
    fn extra(self: &Self) -> Int;
}
struct S { n: Int, }
impl EqA for S {
    fn val(self: &Self) -> Int { return self.n; }
    fn same(self: &Self, other: &Self) -> Bool { return self.n == other.val(); }
    fn dup(self: &Self) -> Self { return S { n: self.n + 5 }; }
    fn get(self: &Self, i: Int) -> Int { return self.n + i; }
}
impl EqB for S {
    fn extra(self: &Self) -> Int { return self.n + 100; }
}
fn main() -> Int {
    let b: dyn EqB = S { n: 10 };
    let a: dyn EqA = b;
    let other: dyn EqA = S { n: 10 };
    println(a.same(&other));
    let d = a.dup();
    println(d.val());
    println(a[3]);
    return 0;
}
"""), "true\n15\n13")

# --- Generic supertraits: arguments must match.
GENERIC = """
trait Conv<T> {
    fn conv(self: &Self, x: T) -> T;
}
trait IntConv: Conv<Int> {
    fn twice(self: &Self, x: Int) -> Int;
}
trait Wrap<T>: Conv<T> {
    fn wrap(self: &Self, x: T) -> T;
}
struct S { n: Int, }
impl Conv<Int> for S {
    fn conv(self: &Self, x: Int) -> Int { return x + self.n; }
}
struct W { n: Int, }
impl Conv<String> for W {
    fn conv(self: &Self, x: String) -> String { return x; }
}
impl IntConv for S {
    fn twice(self: &Self, x: Int) -> Int { return x * 2; }
}
impl Wrap<Int> for S {
    fn wrap(self: &Self, x: Int) -> Int { return x + 1000; }
}
impl Wrap<String> for W {
    fn wrap(self: &Self, x: String) -> String { return x; }
}
"""

expect_run("generic_supertrait_upcast", one(GENERIC + """
fn main() -> Int {
    let d: dyn IntConv = S { n: 10 };
    let c: dyn Conv<Int> = d;
    println(c.conv(1));
    let w: dyn Wrap<Int> = S { n: 20 };
    let c2: dyn Conv<Int> = w;
    println(c2.conv(2));
    let w2: dyn Wrap<String> = W { n: 30 };
    let c3: dyn Conv<String> = w2;
    println(c3.conv("s"));
    return 0;
}
"""), "11\n22\ns")

expect_fail("generic_supertrait_wrong_arg_rejected", one(GENERIC + """
fn main() -> Int {
    let d: dyn IntConv = S { n: 10 };
    let c: dyn Conv<String> = d;
    println(c.conv("s"));
    return 0;
}
"""), "expected dyn Conv$String, found dyn IntConv")

expect_fail("generic_subtrait_wrong_arg_rejected", one(GENERIC + """
fn main() -> Int {
    let w: dyn Wrap<String> = W { n: 10 };
    let c: dyn Conv<Int> = w;
    println(c.conv(1));
    return 0;
}
"""), "expected dyn Conv$Int, found dyn Wrap$String")

# --- Associated-type bindings.
ITER = """
trait Iter {
    type Item;
    fn next(self: &mut Self) -> Option<Self::Item>;
    fn label(self: &Self) -> String;
}
trait NamedIter: Iter<Item = Int> {
    fn name(self: &Self) -> String;
}
trait PlainIter: Iter {
    fn name2(self: &Self) -> String;
}
struct C { n: Int, }
impl Iter for C {
    type Item = Int;
    fn next(self: &mut Self) -> Option<Int> {
        self.n += 1;
        return Option::Some(self.n);
    }
    fn label(self: &Self) -> String { return "c"; }
}
impl NamedIter for C {
    fn name(self: &Self) -> String { return "named"; }
}
impl PlainIter for C {
    fn name2(self: &Self) -> String { return "plain"; }
}
struct W { n: Int, }
impl Iter for W {
    type Item = String;
    fn next(self: &mut Self) -> Option<String> {
        return Option::Some("w");
    }
    fn label(self: &Self) -> String { return "w"; }
}
impl PlainIter for W {
    fn name2(self: &Self) -> String { return "plainw"; }
}
"""

expect_run("assoc_constraint_to_bound_target", one(ITER + """
fn main() -> Int {
    var d: dyn NamedIter = C { n: 10 };
    var it: dyn Iter<Item = Int> = d;
    println(match it.next() { Some(v) => v, None => 0 });
    println(it.label());
    return 0;
}
"""), "11\nc")

expect_run("assoc_constraint_to_plain_target", one(ITER + """
fn main() -> Int {
    let d: dyn NamedIter = C { n: 10 };
    let it: dyn Iter = d;
    println(it.label());
    return 0;
}
"""), "c")

expect_fail("assoc_constraint_to_wrong_binding_rejected", one(ITER + """
fn main() -> Int {
    let d: dyn NamedIter = C { n: 10 };
    let it: dyn Iter<Item = String> = d;
    println(it.label());
    return 0;
}
"""), "expected dyn Iter<Item = String>, found dyn NamedIter")

expect_fail("assoc_unfixed_source_to_bound_target_rejected", one(ITER + """
fn main() -> Int {
    let d: dyn PlainIter = C { n: 10 };
    let it: dyn Iter<Item = Int> = d;
    println(it.label());
    return 0;
}
"""), "expected dyn Iter<Item = Int>, found dyn PlainIter")

expect_run("assoc_bound_source_to_plain_and_same", one(ITER + """
fn main() -> Int {
    var d: dyn Iter<Item = Int> = C { n: 10 };
    var plain: dyn Iter = d;
    println(plain.label());
    var d2: dyn Iter<Item = Int> = C { n: 20 };
    var same: dyn Iter<Item = Int> = d2;
    println(match same.next() { Some(v) => v, None => 0 });
    return 0;
}
"""), "c\n21")

expect_fail("assoc_bound_source_to_wrong_binding_rejected", one(ITER + """
fn main() -> Int {
    let d: dyn Iter<Item = Int> = C { n: 10 };
    let it: dyn Iter<Item = String> = d;
    println(it.label());
    return 0;
}
"""), "expected dyn Iter<Item = String>, found dyn Iter<Item = Int>")

expect_fail("assoc_plain_source_to_bound_target_rejected", one(ITER + """
fn main() -> Int {
    let d: dyn Iter = C { n: 10 };
    let it: dyn Iter<Item = Int> = d;
    println(it.label());
    return 0;
}
"""), "expected dyn Iter<Item = Int>, found dyn Iter")

expect_run("assoc_binding_on_subtrait", one(ITER + """
fn main() -> Int {
    var d: dyn NamedIter<Item = Int> = C { n: 10 };
    var it: dyn Iter<Item = Int> = d;
    println(match it.next() { Some(v) => v, None => 0 });
    return 0;
}
"""), "11")

# Associated type with a trait default: plain dyn
# DefIter fixes Item = Int through the default.
DEFITER = """
trait DefIter {
    type Item = Int;
    fn next(self: &mut Self) -> Option<Self::Item>;
    fn label(self: &Self) -> String;
}
trait SubDef: DefIter {
    fn name(self: &Self) -> String;
}
struct C { n: Int, }
impl DefIter for C {
    type Item = Int;
    fn next(self: &mut Self) -> Option<Int> {
        self.n += 1;
        return Option::Some(self.n);
    }
    fn label(self: &Self) -> String { return "c"; }
}
impl SubDef for C {
    fn name(self: &Self) -> String { return "sub"; }
}
struct W { n: Int, }
impl DefIter for W {
    type Item = String;
    fn next(self: &mut Self) -> Option<String> {
        return Option::Some("w");
    }
    fn label(self: &Self) -> String { return "w"; }
}
"""

expect_run("assoc_default_target", one(DEFITER + """
fn main() -> Int {
    var d: dyn SubDef = C { n: 10 };
    var it: dyn DefIter = d;
    println(match it.next() { Some(v) => v, None => 0 });
    var d2: dyn SubDef = C { n: 20 };
    var it2: dyn DefIter<Item = Int> = d2;
    println(match it2.next() { Some(v) => v, None => 0 });
    return 0;
}
"""), "11\n21")

expect_fail("assoc_default_wrong_binding_rejected", one(DEFITER + """
fn main() -> Int {
    let d: dyn SubDef = C { n: 10 };
    let it: dyn DefIter<Item = String> = d;
    println(it.label());
    return 0;
}
"""), "expected dyn DefIter<Item = String>, found dyn SubDef")

expect_fail("assoc_binding_over_default_to_plain_rejected", one(DEFITER + """
fn main() -> Int {
    let d: dyn DefIter<Item = String> = W { n: 1 };
    let it: dyn DefIter = d;
    println(it.label());
    return 0;
}
"""), "expected dyn DefIter, found dyn DefIter<Item = String>")

# Associated type declared only by the subtrait is
# dropped with the subtrait's own methods.
expect_run("assoc_only_in_subtrait_dropped", one("""
trait A {
    fn a(self: &Self) -> Int;
}
trait B: A {
    type Extra;
    fn b(self: &Self) -> Self::Extra;
}
struct S { n: Int, }
impl A for S {
    fn a(self: &Self) -> Int { return self.n + 1; }
}
impl B for S {
    type Extra = Int;
    fn b(self: &Self) -> Int { return self.n + 100; }
}
fn main() -> Int {
    let d: dyn B<Extra = Int> = S { n: 10 };
    let a: dyn A = d;
    println(a.a());
    return 0;
}
"""), "11")

# Generic trait with an associated type, upcast with
# the binding carried across.
expect_run("generic_trait_assoc_binding_upcast", one("""
trait Conv<T> {
    type Out;
    fn conv(self: &Self, x: T) -> Self::Out;
}
trait IntConv: Conv<Int> {
    fn twice(self: &Self, x: Int) -> Int;
}
struct S { n: Int, }
impl Conv<Int> for S {
    type Out = String;
    fn conv(self: &Self, x: Int) -> String { return "s"; }
}
impl IntConv for S {
    fn twice(self: &Self, x: Int) -> Int { return x * 2; }
}
fn main() -> Int {
    let d: dyn IntConv<Out = String> = S { n: 1 };
    let c: dyn Conv<Int, Out = String> = d;
    println(c.conv(1));
    return 0;
}
"""), "s")

# --- Diamond inheritance.
expect_run("diamond_upcasts", one("""
trait A {
    fn a(self: &Self) -> Int;
}
trait B: A {
    fn b(self: &Self) -> Int;
}
trait C: A {
    fn c(self: &Self) -> Int;
}
trait D: B + C {
    fn d(self: &Self) -> Int;
}
struct S { n: Int, }
impl A for S {
    fn a(self: &Self) -> Int { return self.n + 1; }
}
impl B for S {
    fn b(self: &Self) -> Int { return self.n + 10; }
}
impl C for S {
    fn c(self: &Self) -> Int { return self.n + 100; }
}
impl D for S {
    fn d(self: &Self) -> Int { return self.n + 1000; }
}
fn main() -> Int {
    let d: dyn D = S { n: 1 };
    let a: dyn A = d;
    println(a.a());
    let d2: dyn D = S { n: 1 };
    let b: dyn B = d2;
    println(b.b());
    println(b.a());
    let d3: dyn D = S { n: 1 };
    let c: dyn C = d3;
    println(c.c());
    println(c.a());
    return 0;
}
"""), "2\n11\n2\n101\n2")

# --- Rejections: downcast, unrelated trait (even
# though the concrete type implements both), and
# invariant containers.
expect_fail("downcast_rejected", one(CHAIN + """
fn main() -> Int {
    let a: dyn A = S { n: 10 };
    let b: dyn B = a;
    println(b.b1());
    return 0;
}
"""), "expected dyn B, found dyn A")

expect_fail("unrelated_trait_rejected", one(CHAIN + """
trait X {
    fn x(self: &Self) -> Int;
}
impl X for S {
    fn x(self: &Self) -> Int { return self.n; }
}
fn main() -> Int {
    let b: dyn B = S { n: 10 };
    let x: dyn X = b;
    println(x.x());
    return 0;
}
"""), "expected dyn X, found dyn B")

expect_fail("list_of_dyn_invariant", one(CHAIN + """
fn main() -> Int {
    let bs: List<dyn B> = [S { n: 10 }];
    let xs: List<dyn A> = bs;
    println(xs[0].a1());
    return 0;
}
"""), "expected List<dyn A>, found List<dyn B>")

expect_fail("option_of_dyn_invariant", one(CHAIN + """
fn main() -> Int {
    let o: Option<dyn B> = Option::Some(S { n: 10 });
    let p: Option<dyn A> = o;
    println(match p { Some(v) => v.a1(), None => 0 });
    return 0;
}
"""), "expected Option<dyn A>, found Option<dyn B>")

# --- Override return covariance does not extend to
# dyn: virtual dispatch has no place to rebuild the
# box, so a differing dyn return does not match. The
# concrete-return case segfaulted before this batch.
expect_fail("override_dyn_b_return_rejected", one(CHAIN + """
class Base {
    fn make(self: &Self) -> dyn A { return S { n: 1 }; }
}
class Sub extends Base {
    override fn make(self: &Self) -> dyn B { return S { n: 10 }; }
}
fn main() -> Int {
    let x: Base = Sub {};
    println(x.make().a1());
    return 0;
}
"""), "does not match")

expect_fail("override_concrete_return_rejected", one(CHAIN + """
class Base {
    fn make(self: &Self) -> dyn A { return S { n: 1 }; }
}
class Sub extends Base {
    override fn make(self: &Self) -> S { return S { n: 10 }; }
}
fn main() -> Int {
    let x: Base = Sub {};
    println(x.make().a1());
    return 0;
}
"""), "does not match")

expect_run("override_same_dyn_return", one(CHAIN + """
class Base {
    fn make(self: &Self) -> dyn A { return S { n: 1 }; }
}
class Sub extends Base {
    override fn make(self: &Self) -> dyn A {
        let b: dyn B = T { n: 10 };
        return b;
    }
}
fn main() -> Int {
    let x: Base = Sub {};
    println(x.make().a1());
    return 0;
}
"""), "3010")

# --- Imported traits upcast across the import rename.
expect_run("upcast_imported", {
    "lib.yev": """
trait A {
    type Item;
    fn get(self: &Self) -> Self::Item;
}
trait B: A<Item = Int> {
    fn get2(self: &Self) -> Int;
}
struct S { n: Int, }
impl A for S {
    type Item = Int;
    fn get(self: &Self) -> Int { return self.n; }
}
impl B for S {
    fn get2(self: &Self) -> Int { return self.n + 1; }
}
""",
    "main.yev": """
import "lib.yev";
fn main() -> Int {
    let d: dyn B = S { n: 5 };
    let a: dyn A<Item = Int> = d;
    println(a.get());
    return 0;
}
""",
}, "5")

# --- Formatter: no new syntax, but the dyn types in
# upcast positions round-trip unchanged.
FMT_SRC = CHAIN + """
fn main() -> Int {
    let b: dyn B = S { n: 10 };
    let a: dyn A = b;
    println(a.a1());
    return 0;
}
"""
r = run_fixture("fmt_roundtrip", one(FMT_SRC), cmd="fmt")
check("fmt_roundtrip",
      r.returncode == 0
      and "trait B: A {" in r.stdout
      and "let a: dyn A = b;" in r.stdout,
      f"rc={r.returncode} out={r.stdout[:400]!r} err={r.stderr[:400]!r}")
if r.returncode == 0:
    r2 = run_fixture("fmt_roundtrip_idempotent",
                     one(r.stdout), cmd="fmt")
    check("fmt_roundtrip_idempotent",
          r2.returncode == 0 and r2.stdout == r.stdout,
          f"rc={r2.returncode} out={r2.stdout[:400]!r} err={r2.stderr[:400]!r}")

print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
if FAILURES:
    print("FAILURES:", ", ".join(FAILURES))
    raise SystemExit(1)
