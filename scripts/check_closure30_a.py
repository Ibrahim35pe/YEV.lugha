#!/usr/bin/env python3
"""Closure batch 30 track A checks (Stage 0 side).

Bound associated-type constraints:
`fn f<T: Iter<Item = Int>>(x: T)`, where-clauses, and
the same parser path for generic class and trait-method
bounds. The bound fixes `T::Item` inside the body
(method calls, return types, operators, associated
functions); at a call site the impl's associated-type
assignment must match, and a caller type parameter must
itself fix the associated type to the same type.
Unknown/duplicate/conflicting bindings are E101.
Formatter preserves the syntax; import renaming
rewrites the binding type, not the associated name.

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
TMP = ROOT / "target" / "check-tmp" / "closure30-a"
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
          f"rc={r.returncode} out={r.stdout!r} err={r.stderr[:600]!r}")


def expect_fail(name, files, needle, main="main.yev"):
    r = run_fixture(name, files, main)
    check(name, r.returncode != 0 and needle in r.stderr,
          f"rc={r.returncode} out={r.stdout!r} err={r.stderr[:600]!r}")


def one(src):
    return {"main.yev": src}


ITER = """
trait Iter {
    type Item;
    fn get(self: &Self) -> Self::Item;
    fn put(self: &mut Self, v: Self::Item) -> Int;
    fn label(self: &Self) -> String;
}
struct S { n: Int, }
impl Iter for S {
    type Item = Int;
    fn get(self: &Self) -> Int { return self.n; }
    fn put(self: &mut Self, v: Int) -> Int { self.n = v; return self.n; }
    fn label(self: &Self) -> String { return "s"; }
}
struct W { n: Int, }
impl Iter for W {
    type Item = String;
    fn get(self: &Self) -> String { return "w"; }
    fn put(self: &mut Self, v: String) -> Int { return v.len(); }
    fn label(self: &Self) -> String { return "w"; }
}
"""

# --- 1. Inline bound: method return, `T::Item` return
# and parameter positions are all fixed to Int.
expect_run("bound_inline", one(ITER + """
fn f<T: Iter<Item = Int>>(x: &mut T) -> Int {
    let a: Int = x.get();
    let b: T::Item = x.get();
    return a + b + x.put(10) + x.get();
}
fn g<T: Iter<Item = Int>>(x: &T) -> T::Item { return x.get(); }
fn main() -> Int {
    var s = S { n: 3 };
    println(f(&mut s));
    println(g(&s));
    return 0;
}
"""), "26\n10")

# --- 2. Where-clause bound, alone and combined with an
# inline bound; a second trait in the same bound.
expect_run("bound_where", one(ITER + """
trait Named { fn name(self: &Self) -> String; }
impl Named for S { fn name(self: &Self) -> String { return "S"; } }
fn f<T>(x: &T) -> Int where T: Iter<Item = Int> { return x.get() + 1; }
fn g<T: Named>(x: &T) -> String where T: Iter<Item = Int> {
    return x.name();
}
fn h<T: Iter<Item = Int> + Named>(x: &T) -> Int { return x.get() * 2; }
fn main() -> Int {
    let s = S { n: 4 };
    println(f(&s));
    println(g(&s));
    println(h(&s));
    return 0;
}
"""), "5\nS\n8")

# --- 3. Call site: the impl's assignment must match.
expect_fail("bound_call_mismatch", one(ITER + """
fn f<T: Iter<Item = Int>>(x: &T) -> Int { return x.get(); }
fn main() -> Int {
    let w = W { n: 1 };
    println(f(&w));
    return 0;
}
"""), "W does not satisfy bound `T: Iter<Item = Int>`: "
      "associated type `Item` of W is String, but the bound requires Int")
expect_fail("bound_call_mismatch_e102", one(ITER + """
fn f<T: Iter<Item = Int>>(x: &T) -> Int { return x.get(); }
fn main() -> Int {
    let w = W { n: 1 };
    println(f(&w));
    return 0;
}
"""), "error[E102]")

# A type with no impl of the trait at all keeps the
# plain bound error.
expect_fail("bound_call_no_impl", one(ITER + """
struct Z { n: Int, }
fn f<T: Iter<Item = Int>>(x: &T) -> Int { return x.get(); }
fn main() -> Int {
    let z = Z { n: 1 };
    println(f(&z));
    return 0;
}
"""), "Z does not implement trait `Iter` (bound on `T`)")

# --- 4. Caller type parameters: the caller's bound
# must fix the same associated type.
expect_run("bound_passthrough", one(ITER + """
fn f<T: Iter<Item = Int>>(x: &T) -> Int { return x.get(); }
fn pass<U: Iter<Item = Int>>(x: &U) -> Int { return f(x) + 1; }
fn main() -> Int {
    let s = S { n: 6 };
    println(pass(&s));
    return 0;
}
"""), "7")
expect_fail("bound_passthrough_unfixed", one(ITER + """
fn f<T: Iter<Item = Int>>(x: &T) -> Int { return x.get(); }
fn pass<U: Iter>(x: &U) -> Int { return f(x); }
fn main() -> Int { return 0; }
"""), "type parameter `U` does not satisfy bound `T: Iter<Item = Int>`: "
      "its bound does not fix associated type `Item` to Int")
expect_fail("bound_passthrough_wrong", one(ITER + """
fn f<T: Iter<Item = Int>>(x: &T) -> Int { return x.get(); }
fn pass<U: Iter<Item = String>>(x: &U) -> Int { return f(x); }
fn main() -> Int { return 0; }
"""), "its bound fixes associated type `Item` to String, "
      "but the bound requires Int")

# A supertrait constraint on the caller's bound also
# fixes the associated type, and a binding may name an
# inherited associated type.
expect_run("bound_supertrait", one("""
trait A {
    type Item;
    fn get(self: &Self) -> Self::Item;
}
trait B: A<Item = Int> { fn get2(self: &Self) -> Int; }
struct S { n: Int, }
impl A for S {
    type Item = Int;
    fn get(self: &Self) -> Int { return self.n; }
}
impl B for S { fn get2(self: &Self) -> Int { return self.n + 1; } }
fn need<T: A<Item = Int>>(x: &T) -> Int { return x.get(); }
fn via_b<U: B>(x: &U) -> Int { return need(x) + x.get2(); }
fn via_binding<U: B<Item = Int>>(x: &U) -> Int { return x.get() * 3; }
fn main() -> Int {
    let s = S { n: 5 };
    println(via_b(&s));
    println(via_binding(&s));
    return 0;
}
"""), "11\n15")
# A binding conflicting with the supertrait constraint
# is rejected at the declaration.
expect_fail("bound_supertrait_conflict", one("""
trait A {
    type Item;
    fn get(self: &Self) -> Self::Item;
}
trait B: A<Item = Int> { fn get2(self: &Self) -> Int; }
fn f<T: B<Item = String>>(x: &T) -> Int { return x.get2(); }
fn main() -> Int { return 0; }
"""), "conflicts with the supertrait constraint of `B`")

# --- 5. Generic trait with arguments plus a binding,
# and several associated types bound at once.
expect_run("bound_generic_trait", one("""
trait Conv<T> {
    type Out;
    fn conv(self: &Self, x: T) -> Self::Out;
}
struct S { n: Int, }
impl Conv<Int> for S {
    type Out = String;
    fn conv(self: &Self, x: Int) -> String { return "v"; }
}
fn f<T: Conv<Int, Out = String>>(x: &T) -> String { return x.conv(1); }
fn main() -> Int {
    let s = S { n: 0 };
    println(f(&s));
    return 0;
}
"""), "v")
expect_run("bound_two_assoc", one("""
trait Pair2 {
    type First;
    type Second;
    fn first(self: &Self) -> Self::First;
    fn second(self: &Self) -> Self::Second;
}
struct P { n: Int, }
impl Pair2 for P {
    type First = Int;
    type Second = String;
    fn first(self: &Self) -> Int { return self.n; }
    fn second(self: &Self) -> String { return "p"; }
}
fn f<T: Pair2<First = Int, Second = String>>(x: &T) -> Int {
    println(x.second());
    return x.first();
}
fn main() -> Int {
    let p = P { n: 9 };
    println(f(&p));
    return 0;
}
"""), "p\n9")

# --- 6. Binding types beyond plain names: containers,
# tuple, Result, a generic struct, a class, and another
# type parameter.
expect_run("bound_binding_types", one("""
trait Src {
    type Item;
    fn get(self: &Self) -> Self::Item;
}
struct Box<T> { v: T, }
class Cell { pub n: Int, pub fn new(n: Int) -> Cell { return Cell { n: n }; } }
struct A { n: Int, }
impl Src for A {
    type Item = List<Int>;
    fn get(self: &Self) -> List<Int> { return [self.n, self.n + 1]; }
}
struct B { n: Int, }
impl Src for B {
    type Item = (Int, String);
    fn get(self: &Self) -> (Int, String) { return (self.n, "b"); }
}
struct C { n: Int, }
impl Src for C {
    type Item = Box<Int>;
    fn get(self: &Self) -> Box<Int> { return Box { v: self.n }; }
}
struct D { n: Int, }
impl Src for D {
    type Item = Cell;
    fn get(self: &Self) -> Cell { return Cell::new(self.n); }
}
struct E { n: Int, }
impl Src for E {
    type Item = Result<Int, String>;
    fn get(self: &Self) -> Result<Int, String> { return Result::Ok(self.n); }
}
fn fa<T: Src<Item = List<Int>>>(x: &T) -> Int { return x.get()[1]; }
fn fb<T: Src<Item = (Int, String)>>(x: &T) -> Int { return x.get().0; }
fn fc<T: Src<Item = Box<Int>>>(x: &T) -> Int { return x.get().v; }
fn fd<T: Src<Item = Cell>>(x: &T) -> Int { return x.get().n; }
fn fe<T: Src<Item = Result<Int, String>>>(x: &T) -> Int {
    return match x.get() { Ok(v) => v, Err(_) => 0 };
}
fn main() -> Int {
    println(fa(&A { n: 1 }));
    println(fb(&B { n: 2 }));
    println(fc(&C { n: 3 }));
    println(fd(&D { n: 4 }));
    println(fe(&E { n: 5 }));
    return 0;
}
"""), "2\n2\n3\n4\n5")
expect_run("bound_binding_param", one(ITER + """
fn f<T: Iter<Item = U>, U>(x: &T) -> U { return x.get(); }
fn main() -> Int {
    let s = S { n: 7 };
    let v: Int = f(&s);
    println(v);
    return 0;
}
"""), "7")
expect_fail("bound_binding_param_mismatch", one(ITER + """
fn f<T: Iter<Item = U>, U>(x: &T) -> U { return x.get(); }
fn main() -> Int {
    let s = S { n: 7 };
    let v: String = f(&s);
    println(v);
    return 0;
}
"""), "associated type `Item` of S is Int, but the bound requires String")

# A generic impl's assignment substitutes the owner's
# arguments (`Box<Int>::Item = Int`).
expect_run("bound_generic_owner", one("""
trait Src {
    type Item;
    fn get(self: &Self) -> Self::Item;
}
struct Box<T> { v: T, }
impl Src for Box {
    type Item = T;
    fn get(self: &Self) -> T { return self.v; }
}
fn f<T: Src<Item = Int>>(x: &T) -> Int { return x.get(); }
fn main() -> Int {
    let b: Box<Int> = Box { v: 8 };
    println(f(&b));
    return 0;
}
"""), "8")

# --- 7. Declaration errors: unknown / duplicate /
# conflicting bindings and unknown names are E101.
for label, src, needle in [
    ("bound_unknown_assoc",
     "fn f<T: Iter<Nope = Int>>(x: &T) -> Int { return 0; }",
     "trait `Iter` has no associated type `Nope` to bind in bound on `T`"),
    ("bound_duplicate",
     "fn f<T: Iter<Item = Int, Item = Int>>(x: &T) -> Int { return x.get(); }",
     "duplicate associated-type binding `Item` in bound `T: Iter<Item = Int, Item = Int>`"),
    ("bound_conflicting",
     "fn f<T: Iter<Item = Int> + Iter<Item = String>>(x: &T) -> Int { return x.get(); }",
     "conflicting associated-type bindings for `Item`"),
    ("bound_unknown_type",
     "fn f<T: Iter<Item = Nope>>(x: &T) -> Int { return 0; }",
     "unknown type `Nope`"),
    ("bound_unknown_trait",
     "fn f<T: Nope<Item = Int>>(x: &T) -> Int { return 0; }",
     "unknown trait `Nope` in bound on `T`"),
]:
    expect_fail(label, one(ITER + src + "\nfn main() -> Int { return 0; }\n"),
                needle)
    expect_fail(label + "_e101", one(ITER + src + "\nfn main() -> Int { return 0; }\n"),
                "error[E101]")

# Repeating the identical fixing inline and in a
# where-clause is not a conflict.
expect_run("bound_repeat_same", one(ITER + """
fn f<T: Iter<Item = Int>>(x: &T) -> Int where T: Iter<Item = Int> {
    return x.get();
}
fn main() -> Int {
    let s = S { n: 2 };
    println(f(&s));
    return 0;
}
"""), "2")

# Inside the body the fixed type is real: returning it
# as another type is a type error.
expect_fail("bound_body_misuse", one(ITER + """
fn f<T: Iter<Item = Int>>(x: &T) -> String { return x.get(); }
fn main() -> Int { return 0; }
"""), "String")

# Bindings stay rejected in `impl` headers and
# `implements` lists, and struct type parameters keep
# rejecting bounds entirely (pre-existing).
expect_fail("bound_impl_header_rejected", one(ITER + """
struct Z { n: Int, }
impl Iter<Item = Int> for Z {
    type Item = Int;
    fn get(self: &Self) -> Int { return self.n; }
    fn put(self: &mut Self, v: Int) -> Int { return v; }
    fn label(self: &Self) -> String { return "z"; }
}
fn main() -> Int { return 0; }
"""), "not in an `impl` header or `implements` list")
expect_fail("bound_struct_param_rejected", one("""
struct Box<T: Clone> { v: T, }
fn main() -> Int { return 0; }
"""), "trait bounds on struct type parameters are not supported")

# --- 8. Generic class bound (same parser path):
# instantiation checks the binding, including through
# a caller type parameter.
CLASS_SRC = ITER + """
class Holder<T: Iter<Item = Int>> {
    pub v: T,
    pub fn new(v: T) -> Holder<T> { return Holder { v: v }; }
    pub fn get(self: &Self) -> Int { return self.v.get(); }
}
"""
expect_run("bound_class", one(CLASS_SRC + """
fn wrap<U: Iter<Item = Int>>(x: U) -> Int {
    let h: Holder<U> = Holder { v: x };
    return h.get();
}
fn main() -> Int {
    let h: Holder<S> = Holder::new(S { n: 11 });
    println(h.get());
    println(wrap(S { n: 12 }));
    return 0;
}
"""), "11\n12")
expect_fail("bound_class_mismatch", one(CLASS_SRC + """
fn main() -> Int {
    let h: Holder<W> = Holder::new(W { n: 1 });
    println(h.get());
    return 0;
}
"""), "does not satisfy bound `T: Iter<Item = Int>`")
expect_fail("bound_class_unfixed_param", one(CLASS_SRC + """
fn wrap<U: Iter>(x: U) -> Int {
    let h: Holder<U> = Holder { v: x };
    return h.get();
}
fn main() -> Int { return 0; }
"""), "does not fix associated type `Item` to Int")

# --- 9. Generic trait-method bound: declaration,
# impl matching, concrete and bound calls.
TRAIT_METHOD = ITER + """
trait Conv {
    fn pick<U: Iter<Item = Int>>(self: &Self, x: &U) -> Int;
}
struct Host { n: Int, }
impl Conv for Host {
    fn pick<V: Iter<Item = Int>>(self: &Self, x: &V) -> Int {
        return self.n + x.get();
    }
}
"""
expect_run("bound_trait_method", one(TRAIT_METHOD + """
fn via<T: Conv>(h: &T, s: &S) -> Int { return h.pick(s); }
fn main() -> Int {
    let h = Host { n: 100 };
    let s = S { n: 1 };
    println(h.pick(&s));
    println(via(&h, &s));
    return 0;
}
"""), "101\n101")
expect_fail("bound_trait_method_call_mismatch", one(TRAIT_METHOD + """
fn main() -> Int {
    let h = Host { n: 100 };
    let w = W { n: 1 };
    println(h.pick(&w));
    return 0;
}
"""), "does not satisfy bound `V: Iter<Item = Int>`")
expect_fail("bound_trait_method_impl_mismatch", one(ITER + """
trait Conv {
    fn pick<U: Iter<Item = Int>>(self: &Self, x: &U) -> Int;
}
struct Host { n: Int, }
impl Conv for Host {
    fn pick<V: Iter<Item = String>>(self: &Self, x: &V) -> Int {
        return self.n;
    }
}
fn main() -> Int { return 0; }
"""), "does not match trait `Conv`")
expect_fail("bound_trait_method_unknown_assoc", one(ITER + """
trait Conv {
    fn pick<U: Iter<Nope = Int>>(self: &Self, x: &U) -> Int;
}
fn main() -> Int { return 0; }
"""), "has no associated type `Nope` to bind")

# --- 10. Generic inherent / class methods.
expect_run("bound_generic_methods", one(ITER + """
struct Host { n: Int, }
impl Host {
    fn pick<U: Iter<Item = Int>>(self: &Self, x: &U) -> Int {
        return self.n + x.get();
    }
}
class KHost {
    pub n: Int,
    pub fn new(n: Int) -> KHost { return KHost { n: n }; }
    pub fn pick<U: Iter<Item = Int>>(self: &Self, x: &U) -> Int {
        return self.n + x.get();
    }
}
fn main() -> Int {
    let h = Host { n: 10 };
    let k = KHost::new(20);
    let s = S { n: 1 };
    println(h.pick(&s));
    println(k.pick(&s));
    return 0;
}
"""), "11\n21")
expect_fail("bound_generic_method_mismatch", one(ITER + """
struct Host { n: Int, }
impl Host {
    fn pick<U: Iter<Item = Int>>(self: &Self, x: &U) -> Int {
        return self.n + x.get();
    }
}
fn main() -> Int {
    let h = Host { n: 10 };
    let w = W { n: 1 };
    println(h.pick(&w));
    return 0;
}
"""), "does not satisfy bound `U: Iter<Item = Int>`")

# --- 11. Operator and associated-function paths see
# the fixed type.
expect_run("bound_operator", one("""
trait Addable {
    type Out;
    fn add(self: &Self, other: &Self) -> Self::Out;
}
struct S { n: Int, }
impl Addable for S {
    type Out = Int;
    fn add(self: &Self, other: &Self) -> Int { return self.n + other.n; }
}
fn f<T: Addable<Out = Int>>(a: &T, b: &T) -> Int { return a + b; }
fn main() -> Int {
    println(f(&S { n: 3 }, &S { n: 4 }));
    return 0;
}
"""), "7")
expect_run("bound_assoc_fn", one("""
trait Make {
    type Item;
    fn make() -> Self::Item;
}
struct S { n: Int, }
impl Make for S {
    type Item = Int;
    fn make() -> Int { return 42; }
}
fn f<T: Make<Item = Int>>() -> Int { return T::make(); }
fn main() -> Int {
    println(f::<S>());
    return 0;
}
"""), "42")

# --- 12. Formatter preserves bindings (inline, where
# canonicalised inline, class, trait method, generic
# trait arguments) and is idempotent.
FMT_SRC = ITER + """
trait Conv<T> {
    type Out;
    fn conv(self: &Self, x: T) -> Self::Out;
    fn pick<U: Iter<Item = Int>>(self: &Self, x: &U) -> Int;
}
class Holder<T: Iter<Item = Int>> {
    pub v: T,
    pub fn new(v: T) -> Holder<T> { return Holder { v: v }; }
}
fn f<T: Iter<Item = Int>>(x: &T) -> Int { return x.get(); }
fn g<T>(x: &T) -> Int where T: Iter<Item = Int> { return x.get(); }
fn h<T: Conv<Int, Out = String>>(x: &T) -> String { return x.conv(1); }
fn main() -> Int {
    let s = S { n: 1 };
    println(f(&s) + g(&s));
    return 0;
}
"""
r = run_fixture("fmt_bound", one(FMT_SRC), cmd="fmt")
check("fmt_bound",
      r.returncode == 0
      and "fn f<T: Iter<Item = Int>>(x: &T) -> Int" in r.stdout
      and "fn g<T: Iter<Item = Int>>(x: &T) -> Int" in r.stdout
      and "fn h<T: Conv<Int, Out = String>>(x: &T) -> String" in r.stdout
      and "class Holder<T: Iter<Item = Int>>" in r.stdout
      and "fn pick<U: Iter<Item = Int>>(self: &Self, x: &U) -> Int;" in r.stdout,
      f"rc={r.returncode} out={r.stdout!r} err={r.stderr[:400]!r}")
if r.returncode == 0:
    r2 = run_fixture("fmt_bound_idempotent", one(r.stdout), cmd="fmt")
    check("fmt_bound_idempotent",
          r2.returncode == 0 and r2.stdout == r.stdout,
          f"rc={r2.returncode} out={r2.stdout!r} err={r2.stderr[:400]!r}")
    expect_run("fmt_bound_runnable", one(r.stdout), "2")

# --- 13. Imports: the binding type renames with the
# import, the associated-type name does not.
LIB = """
trait Iter {
    type Item;
    fn get(self: &Self) -> Self::Item;
}
struct MyType { n: Int, }
struct S { n: Int, }
impl Iter for S {
    type Item = MyType;
    fn get(self: &Self) -> MyType { return MyType { n: self.n }; }
}
fn use_it<T: Iter<Item = MyType>>(x: &T) -> Int { return x.get().n; }
fn make() -> S { return S { n: 5 }; }
"""
expect_run("bound_import_plain", {
    "lib.yev": LIB,
    "main.yev": """
import "lib.yev";
fn main() -> Int {
    let s = make();
    println(use_it(&s));
    return 0;
}
""",
}, "5")
# Names-only renamed import: the copied generic
# function's bound must point at the renamed MyType.
expect_run("bound_import_renamed", {
    "lib.yev": LIB,
    "main.yev": """
import "lib.yev" { use_it as renamed_use, make, S, MyType, Iter };
fn main() -> Int {
    let s = make();
    println(renamed_use(&s));
    return 0;
}
""",
}, "5")
# Qualified (alias) bound and binding type, with a
# second copy of the same library imported alongside
# so every name is renamed.
expect_run("bound_import_qualified", {
    "a/lib.yev": LIB,
    "b/lib.yev": LIB,
    "main.yev": """
import "a/lib.yev";
import "b/lib.yev";
fn f<T: b::Iter<Item = b::MyType>>(x: &T) -> Int { return x.get().n; }
fn main() -> Int {
    let s = b::make();
    println(f(&s));
    println(b::use_it(&s));
    return 0;
}
""",
}, "5\n5")

print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
if FAILURES:
    print("FAILURES:", ", ".join(FAILURES))
    raise SystemExit(1)
