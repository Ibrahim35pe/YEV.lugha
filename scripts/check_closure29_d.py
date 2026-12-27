#!/usr/bin/env python3
"""Closure batch 29 track D checks (Stage 5 tails, Stage 0 side).

The four named remainders from docs/closure28-e.md,
verified in code first:

1. `dyn` + associated type without a trait default was
   E205. Closed with associated-type bindings
   (`dyn Iter<Item = Int>`); without a binding (and no
   default/constraint) the call stays E205, now naming
   the binding syntax.
2. Generic methods in traits did not parse. Closed:
   parse, impl matching (alpha-renamed parameters,
   identical bounds), concrete and bound calls
   (inference, turbofish, expected return). Through
   `dyn` a generic method is E205 (object safety, the
   same per-method rule as by-value `self`).
3. Trait inheritance with associated types had no
   syntax. Closed: `trait B: A + C<Item = Int>`,
   supertrait impl required (order-independent),
   bound/dyn see inherited methods and associated
   types, constraints checked against the supertrait
   impl, cycles/redeclaration rejected.
4. Float-to-wide beyond `Int` magnitude went through
   the checked 64-bit conversion and panicked. Closed
   with a direct exact 128-bit conversion.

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
TMP = ROOT / "target" / "check-tmp" / "closure29-d"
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


ITER = """
trait Iter {
    type Item;
    fn next(self: &mut Self) -> Option<Self::Item>;
    fn label(self: &Self) -> String;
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
struct W { n: Int, }
impl Iter for W {
    type Item = String;
    fn next(self: &mut Self) -> Option<String> {
        self.n += 1;
        return Option::Some("w");
    }
    fn label(self: &Self) -> String { return "w"; }
}
"""

# --- 1. dyn + associated type bindings.
expect_run("dyn_assoc_bind", one(ITER + """
fn take(it: &mut dyn Iter<Item = Int>) -> Int {
    return match it.next() { Some(v) => v, None => 0 };
}
fn make() -> dyn Iter<Item = Int> { return C { n: 40 }; }
fn main() -> Int {
    var it: dyn Iter<Item = Int> = C { n: 0 };
    println(match it.next() { Some(v) => v, None => 0 });
    println(take(&mut it));
    var w: dyn Iter<Item = String> = W { n: 0 };
    println(match w.next() { Some(v) => v, None => "none" });
    println(w.label());
    var m = make();
    println(match m.next() { Some(v) => v, None => 0 });
    let xs: List<dyn Iter<Item = Int>> = [C { n: 1 }, C { n: 2 }];
    println(xs.len());
    return 0;
}
"""), "1\n2\nw\nw\n41\n2")

# Without a binding and without a default the call is
# still E205, now naming the binding syntax; a method
# not mentioning the associated type still dispatches.
expect_fail("dyn_assoc_unbound_e205", one(ITER + """
fn main() -> Int {
    var it: dyn Iter = C { n: 0 };
    println(match it.next() { Some(v) => v, None => 0 });
    return 0;
}
"""), "bind it as `dyn Iter<Item = ...>`")
expect_run("dyn_assoc_unbound_other_method", one(ITER + """
fn main() -> Int {
    let it: dyn Iter = C { n: 0 };
    println(it.label());
    return 0;
}
"""), "c")

# Wrong impl for the binding does not coerce; unknown
# and duplicate bindings are E101.
expect_fail("dyn_assoc_bind_wrong_impl", one(ITER + """
fn main() -> Int {
    var it: dyn Iter<Item = Int> = W { n: 0 };
    println(1);
    return 0;
}
"""), "E102")
expect_fail("dyn_assoc_bind_unknown", one(ITER + """
fn main() -> Int {
    var it: dyn Iter<Thing = Int> = C { n: 0 };
    println(1);
    return 0;
}
"""), "no associated type `Thing`")
expect_fail("dyn_assoc_bind_duplicate", one(ITER + """
fn main() -> Int {
    var it: dyn Iter<Item = Int, Item = Int> = C { n: 0 };
    println(1);
    return 0;
}
"""), "duplicate associated-type binding")

# A binding may differ from the trait default: the
# impl assigning the bound type coerces, while the
# unbound form keeps the closure28-e rule (only the
# default impl coerces).
DYN_DEFAULT = """
trait Iter {
    type Item = Int;
    fn next(self: &mut Self) -> Option<Self::Item>;
}
struct C { n: Int, }
impl Iter for C {
    fn next(self: &mut Self) -> Option<Int> {
        self.n += 1;
        return Option::Some(self.n);
    }
}
struct W { n: Int, }
impl Iter for W {
    type Item = String;
    fn next(self: &mut Self) -> Option<String> {
        return Option::Some("w");
    }
}
"""
expect_run("dyn_assoc_bind_overrides_default", one(DYN_DEFAULT + """
fn main() -> Int {
    var w: dyn Iter<Item = String> = W { n: 0 };
    println(match w.next() { Some(v) => v, None => "none" });
    var c: dyn Iter = C { n: 0 };
    println(match c.next() { Some(v) => v, None => 0 });
    return 0;
}
"""), "w\n1")
expect_fail("dyn_assoc_default_nondefault_still_rejected", one(DYN_DEFAULT + """
fn main() -> Int {
    var w: dyn Iter = W { n: 0 };
    println(1);
    return 0;
}
"""), "E102")

# Generic trait + associated binding together.
expect_run("dyn_generic_trait_assoc_bind", one("""
trait Conv<T> {
    type Out;
    fn conv(self: &Self, x: T) -> Self::Out;
}
struct S { n: Int, }
impl Conv<Int> for S {
    type Out = String;
    fn conv(self: &Self, x: Int) -> String { return "v"; }
}
fn main() -> Int {
    let d: dyn Conv<Int, Out = String> = S { n: 1 };
    println(d.conv(3));
    return 0;
}
"""), "v")

# --- 2. Generic methods in traits.
CONV = """
trait Conv {
    fn conv<U>(self: &Self, x: U) -> U;
    fn tag(self: &Self) -> Int;
}
struct S { n: Int, }
impl Conv for S {
    fn conv<V>(self: &Self, x: V) -> V { return x; }
    fn tag(self: &Self) -> Int { return self.n; }
}
"""
expect_run("generic_trait_method_concrete", one(CONV + """
fn main() -> Int {
    let s = S { n: 2 };
    println(s.conv(42));
    println(s.conv::<String>("hi"));
    let v: String = s.conv("exp");
    println(v);
    println(s.conv([1, 2, 3]).len());
    return 0;
}
"""), "42\nhi\nexp\n3")
expect_run("generic_trait_method_bound", one(CONV + """
fn via<T: Conv>(x: &T) -> Int { return x.conv(40) + x.tag(); }
fn via_str<T: Conv>(x: &T) -> String { return x.conv::<String>("yo"); }
fn via_exp<T: Conv>(x: &T) -> String {
    let v: String = x.conv("bound-exp");
    return v;
}
fn main() -> Int {
    let s = S { n: 2 };
    println(via(&s));
    println(via_str(&s));
    println(via_exp(&s));
    return 0;
}
"""), "42\nyo\nbound-exp")

# Bounded generic method parameter, satisfied and not.
expect_run("generic_trait_method_param_bound", one("""
trait Named { fn name(self: &Self) -> String; }
struct P { n: Int, }
impl Named for P { fn name(self: &Self) -> String { return "p"; } }
trait Show { fn show<U: Named>(self: &Self, x: &U) -> String; }
struct S { n: Int, }
impl Show for S {
    fn show<U: Named>(self: &Self, x: &U) -> String { return x.name(); }
}
fn via<T: Show>(x: &T, p: &P) -> String { return x.show(p); }
fn main() -> Int {
    let s = S { n: 1 };
    let p = P { n: 2 };
    println(s.show(&p));
    println(via(&s, &p));
    return 0;
}
"""), "p\np")
expect_fail("generic_trait_method_param_bound_reject", one("""
trait Named { fn name(self: &Self) -> String; }
trait Show { fn show<U: Named>(self: &Self, x: &U) -> String; }
struct S { n: Int, }
impl Show for S {
    fn show<U: Named>(self: &Self, x: &U) -> String { return x.name(); }
}
fn main() -> Int {
    let s = S { n: 1 };
    println(s.show(&3));
    return 0;
}
"""), "does not implement trait `Named`")

# Impl must match: non-generic impl of a generic trait
# method, generic impl of a non-generic method, and a
# bound mismatch are all E102.
expect_fail("generic_trait_method_impl_nongeneric", one("""
trait Conv { fn conv<U>(self: &Self, x: U) -> U; }
struct S { n: Int, }
impl Conv for S { fn conv(self: &Self, x: Int) -> Int { return x; } }
fn main() -> Int { return 0; }
"""), "does not match trait `Conv`")
expect_fail("generic_trait_method_impl_generic_extra", one("""
trait Conv { fn conv(self: &Self, x: Int) -> Int; }
struct S { n: Int, }
impl Conv for S { fn conv<U>(self: &Self, x: U) -> U { return x; } }
fn main() -> Int { return 0; }
"""), "does not match trait `Conv`")
expect_fail("generic_trait_method_bound_mismatch", one("""
trait Named { fn name(self: &Self) -> String; }
trait Show { fn show<U: Named>(self: &Self, x: &U) -> String; }
struct S { n: Int, }
impl Show for S {
    fn show<U>(self: &Self, x: &U) -> String { return "s"; }
}
fn main() -> Int { return 0; }
"""), "does not match trait `Show`")

# Through dyn: generic method E205, other methods work.
expect_fail("generic_trait_method_dyn_e205", one(CONV + """
fn main() -> Int {
    let d: dyn Conv = S { n: 7 };
    println(d.conv(1));
    return 0;
}
"""), "cannot be dispatched through `dyn Conv`")
expect_run("generic_trait_method_dyn_other", one(CONV + """
fn main() -> Int {
    let d: dyn Conv = S { n: 7 };
    println(d.tag());
    return 0;
}
"""), "7")

# Cannot infer the method type argument.
expect_fail("generic_trait_method_cannot_infer", one("""
trait Make { fn make<U>(self: &Self) -> Option<U>; }
struct S { n: Int, }
impl Make for S {
    fn make<U>(self: &Self) -> Option<U> { return Option::None; }
}
fn main() -> Int {
    let s = S { n: 1 };
    println(s.make().is_none());
    return 0;
}
"""), "cannot infer type argument")

# --- 3. Trait inheritance with associated types.
INH = """
trait A {
    type Item;
    fn get(self: &Self) -> Self::Item;
}
trait B: A {
    fn get2(self: &Self) -> Self::Item;
}
struct S { n: Int, }
impl B for S {
    fn get2(self: &Self) -> Int { return self.n + 1; }
}
impl A for S {
    type Item = Int;
    fn get(self: &Self) -> Int { return self.n; }
}
"""
# Impl order reversed (B before A) is fine; bound and
# dyn see the supertrait method and associated type.
expect_run("trait_inheritance_bound_dyn", one(INH + """
fn use_b<T: B>(x: &T) -> T::Item { return x.get(); }
fn main() -> Int {
    let s = S { n: 10 };
    println(use_b(&s));
    println(s.get() + s.get2());
    let d: dyn B<Item = Int> = S { n: 20 };
    println(d.get() + d.get2());
    return 0;
}
"""), "10\n21\n41")

# A supertrait constraint fixes the associated type
# through a bound and through dyn without a binding.
expect_run("trait_inheritance_constraint", one("""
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
fn use_b<T: B>(x: &T) -> Int { return x.get() + x.get2(); }
fn main() -> Int {
    let s = S { n: 10 };
    println(use_b(&s));
    let d: dyn B = S { n: 20 };
    println(d.get() + d.get2());
    return 0;
}
"""), "21\n41")
expect_fail("trait_inheritance_constraint_mismatch", one("""
trait A {
    type Item;
    fn get(self: &Self) -> Self::Item;
}
trait B: A<Item = Int> {
    fn get2(self: &Self) -> Int;
}
struct S { n: Int, }
impl A for S {
    type Item = String;
    fn get(self: &Self) -> String { return "s"; }
}
impl B for S {
    fn get2(self: &Self) -> Int { return self.n; }
}
fn main() -> Int { return 0; }
"""), "supertrait constraint of `B` requires Int")

# Missing supertrait impl is E102 naming both impls.
expect_fail("trait_inheritance_missing_super_impl", one("""
trait A { fn get(self: &Self) -> Int; }
trait B: A { fn get2(self: &Self) -> Int; }
struct S { n: Int, }
impl B for S { fn get2(self: &Self) -> Int { return self.n; } }
fn main() -> Int { return 0; }
"""), "requires `impl A for S`")

# Multiple supertraits and a diamond: A listed once,
# one impl A satisfies both paths.
expect_run("trait_inheritance_diamond", one("""
trait A { fn a(self: &Self) -> Int; }
trait B: A { fn b(self: &Self) -> Int; }
trait C: A { fn c(self: &Self) -> Int; }
trait D: B + C { fn d(self: &Self) -> Int; }
struct S { n: Int, }
impl A for S { fn a(self: &Self) -> Int { return 1; } }
impl B for S { fn b(self: &Self) -> Int { return 2; } }
impl C for S { fn c(self: &Self) -> Int { return 3; } }
impl D for S { fn d(self: &Self) -> Int { return 4; } }
fn use_d<T: D>(x: &T) -> Int {
    return x.a() + x.b() + x.c() + x.d();
}
fn main() -> Int {
    let s = S { n: 0 };
    println(use_d(&s));
    let d: dyn D = S { n: 0 };
    println(d.a() + d.b() + d.c() + d.d());
    return 0;
}
"""), "10\n10")

# A bound on the subtrait satisfies a requirement for
# the supertrait.
expect_run("trait_inheritance_bound_implies_super", one("""
trait A { fn a(self: &Self) -> Int; }
trait B: A { fn b(self: &Self) -> Int; }
struct S { n: Int, }
impl A for S { fn a(self: &Self) -> Int { return 1; } }
impl B for S { fn b(self: &Self) -> Int { return 2; } }
fn need_a<T: A>(x: &T) -> Int { return x.a(); }
fn pass_b<T: B>(x: &T) -> Int { return need_a(x); }
fn main() -> Int {
    let s = S { n: 0 };
    println(pass_b(&s));
    return 0;
}
"""), "1")

# Generic supertrait, and a generic trait inheriting
# with its own parameter.
expect_run("trait_inheritance_generic_super", one("""
trait Conv<T> { fn conv(self: &Self, x: T) -> T; }
trait IntConv: Conv<Int> { fn twice(self: &Self, x: Int) -> Int; }
trait Wrap<T>: Conv<T> { fn wrap(self: &Self, x: T) -> T; }
struct S { n: Int, }
impl Conv<Int> for S {
    fn conv(self: &Self, x: Int) -> Int { return x + self.n; }
}
impl IntConv for S {
    fn twice(self: &Self, x: Int) -> Int { return self.conv(x) * 2; }
}
impl Wrap<Int> for S {
    fn wrap(self: &Self, x: Int) -> Int { return self.conv(x); }
}
fn use_ic<T: IntConv>(x: &T) -> Int { return x.conv(10); }
fn use_w<T: Wrap<Int>>(x: &T) -> Int { return x.conv(20); }
fn main() -> Int {
    let s = S { n: 1 };
    println(use_ic(&s));
    println(s.twice(10));
    println(use_w(&s));
    let d: dyn IntConv = S { n: 1 };
    println(d.conv(100));
    return 0;
}
"""), "11\n22\n21\n101")

# Cycles, unknown supertraits, redeclaration of an
# inherited method/associated type, and assigning an
# inherited associated type in the subtrait impl.
expect_fail("trait_inheritance_cycle", one("""
trait A: B { fn a(self: &Self) -> Int; }
trait B: A { fn b(self: &Self) -> Int; }
fn main() -> Int { return 0; }
"""), "cyclic supertrait")
expect_fail("trait_inheritance_unknown_super", one("""
trait B: Nope { fn b(self: &Self) -> Int; }
fn main() -> Int { return 0; }
"""), "unknown supertrait `Nope`")
expect_fail("trait_inheritance_redeclare_method", one("""
trait A { fn get(self: &Self) -> Int; }
trait B: A { fn get(self: &Self) -> Int; }
fn main() -> Int { return 0; }
"""), "already declared by supertrait `A`")
expect_fail("trait_inheritance_redeclare_assoc", one("""
trait A { type Item; fn get(self: &Self) -> Self::Item; }
trait B: A { type Item; fn get2(self: &Self) -> Int; }
fn main() -> Int { return 0; }
"""), "already declared by supertrait `A`")
expect_fail("trait_inheritance_assign_inherited_assoc", one(INH.replace(
    "impl B for S {\n    fn get2",
    "impl B for S {\n    type Item = Int;\n    fn get2") + """
fn main() -> Int { return 0; }
"""), "assign it in `impl A for S`")
expect_fail("trait_inheritance_impl_super_method_in_sub", one("""
trait A { fn get(self: &Self) -> Int; }
trait B: A { fn get2(self: &Self) -> Int; }
struct S { n: Int, }
impl A for S { fn get(self: &Self) -> Int { return 1; } }
impl B for S {
    fn get(self: &Self) -> Int { return 1; }
    fn get2(self: &Self) -> Int { return 2; }
}
fn main() -> Int { return 0; }
"""), "belongs to supertrait `A`")

# Class `implements` a subtrait: abstract deferral
# covers supertrait methods too.
expect_run("trait_inheritance_class_implements", one("""
trait A { fn a(self: &Self) -> Int; }
trait B: A { fn b(self: &Self) -> Int; }
abstract class Shape implements B {
    abstract fn a(self: &Self) -> Int;
    abstract fn b(self: &Self) -> Int;
    pub fn total(self: &Self) -> Int { return self.a() + self.b(); }
}
final class Sq extends Shape {
    pub side: Int,
    pub fn new(side: Int) -> Sq { return Sq { side: side }; }
    override fn a(self: &Self) -> Int { return self.side; }
    override fn b(self: &Self) -> Int { return self.side * 2; }
}
fn main() -> Int {
    let q = Sq::new(3);
    println(q.total());
    return 0;
}
"""), "9")

# --- 4. Float to wide beyond Int magnitude.
expect_run("float_to_wide_beyond_int", one("""
fn main() -> Int {
    println(toInt128(1.0e30));
    println(toUInt128(1.0e30));
    println(toInt128(0.0 - 1.0e30));
    println(toUInt128(0.0 - 1.0e30));
    println(toInt128(0.0 - 2.9));
    println(toUInt128(0.0 - 1.0));
    println(toUInt128(0.0 - 0.9));
    println(toInt128(0.5));
    println(toInt128(0.0 - 170141183460469231731687303715884105728.0));
    println(toUInt128(340282366920938425684442744474606501888.0));
    println(toInt128(toFloat32(1.0e30)));
    println(toInt128(1.5f16));
    println(toUInt128(18446744073709551616.0));
    return 0;
}
"""), "\n".join([
    "1000000000000000019884624838656",
    "1000000000000000019884624838656",
    "-1000000000000000019884624838656",
    "340282365920938463463374587547143372800",
    "-2",
    "340282366920938463463374607431768211455",
    "0",
    "0",
    "-170141183460469231731687303715884105728",
    "340282366920938425684442744474606501888",
    "1000000015047466219876688855040",
    "1",
    "18446744073709551616",
]))
for label, expr in [
    ("float_to_wide_int128_overflow",
     "toInt128(170141183460469231731687303715884105728.0)"),
    ("float_to_wide_uint128_overflow",
     "toUInt128(340282366920938463463374607431768211456.0)"),
    ("float_to_wide_uint128_negative_overflow",
     "toUInt128(0.0 - 340282366920938463463374607431768211456.0)"),
    ("float_to_wide_inf",
     "toInt128(float_from_bits(9218868437227405312))"),
    ("float_to_wide_nan",
     "toUInt128(float_from_bits(9221120237041090560))"),
]:
    expect_fail(label, one(
        f"fn main() -> Int {{ println({expr}); return 0; }}\n"),
        "conversion overflow")

# --- Formatter round-trips the new syntax.
FMT_SRC = """trait A {
    type Item;
    fn get(self: &Self) -> Self::Item;
}
trait B: A<Item = Int> {
    fn pick<U: A>(self: &Self, x: U) -> U;
}
struct S {
    n: Int,
}
impl A for S {
    type Item = Int;
    fn get(self: &Self) -> Int {
        return self.n;
    }
}
impl B for S {
    fn pick<U: A>(self: &Self, x: U) -> U {
        return x;
    }
}
fn main() -> Int {
    var it: dyn A<Item = Int> = S { n: 1 };
    println(match it.get() { v => v });
    return 0;
}
"""
# The match above is not valid YEV; keep the fmt
# fixture a runnable program instead.
FMT_SRC = FMT_SRC.replace(
    "    println(match it.get() { v => v });",
    "    println(it.get());")
r = run_fixture("fmt_roundtrip", one(FMT_SRC), cmd="fmt")
check("fmt_roundtrip",
      r.returncode == 0
      and "trait B: A<Item = Int>" in r.stdout
      and "fn pick<U: A>(self: &Self, x: U) -> U;" in r.stdout
      and "dyn A<Item = Int>" in r.stdout,
      f"rc={r.returncode} out={r.stdout!r} err={r.stderr[:400]!r}")
if r.returncode == 0:
    r2 = run_fixture("fmt_roundtrip_idempotent",
                     one(r.stdout), cmd="fmt")
    check("fmt_roundtrip_idempotent",
          r2.returncode == 0 and r2.stdout == r.stdout,
          f"rc={r2.returncode} out={r2.stdout!r} err={r2.stderr[:400]!r}")

# --- Imported trait inheritance + dyn binding: the
# supertrait and binding names rename with the import.
expect_run("trait_inheritance_imported", {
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
    println(d.get() + d.get2());
    var it: dyn A<Item = Int> = S { n: 7 };
    println(it.get());
    return 0;
}
""",
}, "11\n7")

print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
if FAILURES:
    print("FAILURES:", ", ".join(FAILURES))
    raise SystemExit(1)
