#!/usr/bin/env python3
r"""Closure66-a: compiler/self-host parity priority.

Closes the named remainders from docs/closure65-a.md,
each reproduced against the base (1009b33) self-hosted
tools before fixing:

1. Overloaded bound method / associated-function /
   free-function values in the self-hosted parser,
   checker and compiler, resolved by the expected fn
   type at the use site (annotated binding, call
   argument, return, assignment, list/tuple element,
   struct field, if branch, match arm, fn-type alias),
   with Stage 0-style E102 diagnostics when no
   expected fn type is available or no overload
   matches it exactly.
2. Trait, dyn, class-virtual (including overloaded),
   generic-receiver, borrowed-receiver and
   generic-trait-bound bound method values,
   probe-covered for Stage 0/self-host parity.
3. Actor handler bound values in checker/compiler:
   ask handlers, tell handlers (bound type returns
   Bool), generated handle methods (stop/is_stopped/
   mailbox_len/mailbox_capacity) and generic actors.
4. @must_use enforcement through callable values:
   discarded calls through a bound/free/associated
   value, a rebinding, or an immediate bound call are
   rejected, while Stage 0's non-tracking contexts
   (parameter, list element, struct field, if-branch
   binding, closure wrap) stay accepted.
5. Variadic callable values rejected in all three
   self-hosted tools, as in Stage 0 (plain free,
   bound method and associated-function values).
6. Checker: calling a local whose declared type is
   an alias for a fn type.
7. Compiler: a class hierarchy before an actor made
   `Name::spawn` check initial fields against
   inherited class field types (actor handle field
   segment not rebuilt by inheritance flattening).

The full self-host fixed-point re-run (gen1/gen2
byte-identical asm) is recorded in
docs/closure66-a.md; it is not part of this script
(it takes ~15 minutes). Honest remainders are in
docs/closure66-a.md.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok, detail=""):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)
        if detail:
            print(detail[-2000:])


def run(cmd, timeout=600):
    return subprocess.run(cmd, capture_output=True,
                          text=True, timeout=timeout)


for tool in ("parser", "checker", "compiler"):
    text = (ROOT / "selfhost" / f"{tool}.yev").read_text()
    check(f"selfhost {tool} Closure66-a markers",
          text.count("Closure66-a") >= 5)

YEVC = pathlib.Path(os.environ.get("YEVC", ""))
if not YEVC.is_file():
    YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.is_file():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.is_file():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure66-a structural")
    sys.exit(1 if fails else 0)
YEVC = str(YEVC)

EXPECTED_EXAMPLE = (
    "15\nhi!\n12\nyo!\n11\n7\n4\n2\nhey?\n3\n10\n"
    "dog:rex\ndog:fido\npuppy\nanimal3\n9\n"
    "true\n15\ntrue\n")

OVERLOAD = """struct C { n: Int }
impl C {
    fn pick(self: &Self, x: Int) -> Int {
        return self.n + x; }
    fn pick(self: &Self, x: String) -> String {
        return x + "!"; }
    fn of(n: Int) -> C { return C { n: n }; }
    fn of(s: String) -> C {
        return C { n: s.len() }; }
}
fn pick(x: Int) -> Int { return x + 1; }
fn pick(x: String) -> String { return x + "?"; }
fn apply(f: fn(Int) -> Int, x: Int) -> Int {
    return f(x); }
fn apply_s(f: fn(String) -> String, x: String)
    -> String { return f(x); }
fn apply_c(f: fn(Int) -> C, x: Int) -> C {
    return f(x); }
fn ret_pick() -> fn(Int) -> Int { return pick; }
fn ret_method(c: &C) -> fn(Int) -> Int {
    return c.pick; }
struct H { f: fn(Int) -> Int }
type F = fn(Int) -> Int;
fn main() -> Int {
    let c = C { n: 10 };
    let f: fn(Int) -> Int = c.pick;
    println(to_string(f(5)));
    let g: fn(String) -> String = c.pick;
    println(g("hi"));
    println(to_string(apply(c.pick, 2)));
    println(apply_s(pick, "hey"));
    var h: fn(Int) -> Int = pick;
    h = c.pick;
    println(to_string(h(1)));
    let make: fn(Int) -> C = C::of;
    println(to_string(make(7).n));
    let make_s: fn(String) -> C = C::of;
    println(to_string(make_s("abcd").n));
    println(to_string(apply_c(C::of, 3).n));
    let fs: List<fn(Int) -> Int> = [pick, c.pick];
    println(to_string(fs[0](1) + fs[1](2)));
    let holder = H { f: pick };
    println(to_string(holder.f(4)));
    let t: (fn(Int) -> Int, Int) = (c.pick, 9);
    println(to_string(t.0(1) + t.1));
    let chosen: fn(Int) -> Int =
        if true { c.pick } else { pick };
    println(to_string(chosen(3)));
    let matched: fn(Int) -> Int = match 1 {
        1 => pick, _ => c.pick };
    println(to_string(matched(6)));
    let aliased: F = pick;
    println(to_string(aliased(8)));
    println(to_string(ret_pick()(10)));
    println(to_string(ret_method(&c)(10)));
    return 0;
}
"""

BOUND_KINDS = """trait Speak {
    fn speak(self: &Self) -> String;
}
struct Dog { n: String }
impl Speak for Dog {
    fn speak(self: &Self) -> String {
        return "dog:" + self.n; }
}
struct Cat { n: String }
impl Speak for Cat {
    fn speak(self: &Self) -> String {
        return "cat:" + self.n; }
}
class Animal {
    name: String,
    fn speak(self: &Self) -> String {
        return "animal"; }
    fn speak(self: &Self, x: Int) -> String {
        return "animal" + to_string(x); }
}
class Puppy extends Animal {
    override fn speak(self: &Self) -> String {
        return "puppy"; }
}
struct Box<T> { value: T }
impl Box {
    fn get(self: &Self) -> T { return self.value; }
    fn pick(self: &Self, x: T) -> T { return x; }
    fn pick(self: &Self, x: String) -> String {
        return x; }
}
struct Counter { n: Int }
impl Counter {
    fn get(self: &Self) -> Int { return self.n; }
    fn add(self: &mut Self, x: Int) -> Int {
        self.n = self.n + x; return self.n; }
}
fn bind<T: Speak>(x: &T) -> fn() -> String {
    return x.speak;
}
fn use_it(c: &Counter) -> Int {
    let f = c.get;
    return f();
}
fn use_mut(c: &mut Counter) -> Int {
    let f = c.add;
    return f(3);
}
fn main() -> Int {
    let d = Dog { n: "rex" };
    let speak = d.speak;
    println(speak());
    let dyn_dog: dyn Speak = Dog { n: "fido" };
    let dyn_speak = dyn_dog.speak;
    println(dyn_speak());
    let a: Animal = Puppy { name: "rex" };
    let vf: fn() -> String = a.speak;
    println(vf());
    let vg: fn(Int) -> String = a.speak;
    println(vg(3));
    let b: Box<Int> = Box { value: 42 };
    let get = b.get;
    println(to_string(get()));
    let bf: fn(Int) -> Int = b.pick;
    println(to_string(bf(9)));
    var c = Counter { n: 10 };
    println(to_string(use_it(&c)));
    println(to_string(use_mut(&mut c)));
    println(to_string(c.n));
    println(bind(&d)());
    return 0;
}
"""

ACTOR = """class Animal {
    name: String,
    fn speak(self: &Self) -> String {
        return "animal"; }
}
class Puppy extends Animal {
    override fn speak(self: &Self) -> String {
        return "puppy"; }
}
actor Ledger {
    total: Int,
    fn add(self: &mut Self, x: Int) -> Unit {
        self.total = self.total + x;
    }
    fn inc(self: &mut Self, x: Int) -> Int {
        self.total = self.total + x;
        return self.total;
    }
    fn get(self: &Self) -> Int {
        return self.total;
    }
}
actor Store<T> {
    value: T,
    fn get(self: &Self) -> T { return self.value; }
    fn set(self: &mut Self, v: T) -> Unit {
        self.value = v;
    }
}
fn main() -> Int {
    let a: Animal = Puppy { name: "rex" };
    println(a.speak());
    let (ledger, task) = Ledger::spawn(8, 10);
    let inc = ledger.inc;
    println(to_string(inc(5)));
    let add = ledger.add;
    println(to_string(add(5)));
    let get = ledger.get;
    println(to_string(get()));
    let len = ledger.mailbox_len;
    println(to_string(len() >= 0));
    let stop = ledger.stop;
    println(to_string(stop()));
    let (store, task2) = Store::spawn(8, 10);
    let sget = store.get;
    println(to_string(sget()));
    let sset = store.set;
    println(to_string(sset(42)));
    println(to_string(sget()));
    println(to_string(store.stop()));
    return 0;
}
"""

MUST_USE_OK = """struct C { n: Int }
impl C {
    @must_use fn get(self: &Self) -> Int {
        return self.n; }
}
struct H { f: fn() -> Int }
fn run(f: fn() -> Int) -> Int { f(); return 0; }
fn main() -> Int {
    let c = C { n: 7 };
    let f = c.get;
    println(to_string(f()));
    println(to_string(run(c.get)));
    let fs = [c.get];
    fs[0]();
    let holder = H { f: c.get };
    holder.f();
    let g = if true { c.get } else { c.get };
    g();
    let wrapped = || -> Int { return c.get(); };
    wrapped();
    let _ = c.get();
    var assigned: Int = 0;
    assigned = c.get();
    println(to_string(assigned));
    return 0;
}
"""

FN_ALIAS = """fn inc(x: Int) -> Int { return x + 1; }
type F = fn(Int) -> Int;
fn main() -> Int {
    let f: F = inc;
    println(to_string(f(1)));
    let g: F = inc;
    println(to_string(g(2)));
    return 0;
}
"""

VARIADIC_CALLS = """struct C { n: Int }
impl C {
    fn go(self: &Self, xs: Int...) -> Int {
        return xs.len(); }
    fn of(xs: Int...) -> C {
        return C { n: xs.len() }; }
}
fn sum(xs: Int...) -> Int { return xs.len(); }
fn main() -> Int {
    let c = C { n: 1 };
    println(to_string(sum(1, 2, 3)));
    println(to_string(c.go(1, 2)));
    println(to_string(C::of(1, 2, 3, 4).n));
    let wrapped = |xs: List<Int>| -> Int {
        return sum(...xs); };
    println(to_string(wrapped([1, 2])));
    return 0;
}
"""

PARITY = [
    ("overload", OVERLOAD,
     "15\nhi!\n12\nhey?\n11\n7\n4\n3\n14\n5\n20\n"
     "13\n7\n9\n11\n20\n"),
    ("bound_kinds", BOUND_KINDS,
     "dog:rex\ndog:fido\npuppy\nanimal3\n42\n9\n"
     "10\n13\n13\ndog:rex\n"),
    ("actor", ACTOR,
     "puppy\n15\ntrue\n20\ntrue\ntrue\n10\ntrue\n"
     "42\ntrue\n"),
    ("must_use_ok", MUST_USE_OK, "7\n0\n7\n"),
    ("fn_alias", FN_ALIAS, "2\n3\n"),
    ("variadic_calls", VARIADIC_CALLS, "3\n2\n4\n2\n"),
]

# Rejected by Stage 0, the self-hosted parser, checker
# and compiler (lt-pass diagnostics).
NEGATIVE_LT = [
    ("overload_noannot_method",
     "struct C { n: Int }\n"
     "impl C {\n"
     " fn pick(self: &Self, x: Int) -> Int"
     " { return x; }\n"
     " fn pick(self: &Self, x: String) -> String"
     " { return x; }\n}\n"
     "fn main() -> Int { let c = C { n: 1 };"
     " let f = c.pick; return f(1); }\n"),
    ("overload_noannot_free",
     "fn pick(x: Int) -> Int { return x; }\n"
     "fn pick(x: String) -> String { return x; }\n"
     "fn main() -> Int { let f = pick;"
     " return f(1); }\n"),
    ("overload_noannot_assoc",
     "struct C { n: Int }\n"
     "impl C {\n"
     " fn of(n: Int) -> C { return C { n: n }; }\n"
     " fn of(s: String) -> C"
     " { return C { n: s.len() }; }\n}\n"
     "fn main() -> Int { let f = C::of;"
     " return f(1).n; }\n"),
    ("overload_wrong_annot",
     "struct C { n: Int }\n"
     "impl C {\n"
     " fn pick(self: &Self, x: Int) -> Int"
     " { return x; }\n"
     " fn pick(self: &Self, x: String) -> String"
     " { return x; }\n}\n"
     "fn main() -> Int { let c = C { n: 1 };"
     " let f: fn(Bool) -> Bool = c.pick;"
     " return 0; }\n"),
    ("variadic_free_value",
     "fn sum(xs: Int...) -> Int { return xs.len(); }\n"
     "fn main() -> Int { let f = sum;"
     " return f([1, 2]); }\n"),
    ("variadic_method_value",
     "struct C { n: Int }\n"
     "impl C { fn pick(self: &Self, xs: Int...)"
     " -> Int { return xs.len(); } }\n"
     "fn main() -> Int { let c = C { n: 1 };"
     " let f = c.pick; return f([1, 2]); }\n"),
    ("variadic_assoc_value",
     "struct C { n: Int }\n"
     "impl C { fn of(xs: Int...) -> C"
     " { return C { n: xs.len() }; } }\n"
     "fn main() -> Int { let f = C::of;"
     " return f([1, 2]).n; }\n"),
]

# Rejected by Stage 0, self-host checker and compiler.
MUST_USE_HEAD = (
    "struct C { n: Int }\n"
    "impl C {\n"
    " @must_use fn get(self: &Self) -> Int"
    " { return self.n; }\n"
    " @must_use fn of(n: Int) -> C"
    " { return C { n: n }; }\n}\n"
    "@must_use fn make() -> Int { return 1; }\n")
NEGATIVE = [
    ("must_use_bound_discard",
     MUST_USE_HEAD
     + "fn main() -> Int { let c = C { n: 1 };"
       " let f = c.get; f(); return 0; }\n"),
    ("must_use_free_discard",
     MUST_USE_HEAD
     + "fn main() -> Int { let f = make; f();"
       " return 0; }\n"),
    ("must_use_assoc_discard",
     MUST_USE_HEAD
     + "fn main() -> Int { let f = C::of; f(1);"
       " return 0; }\n"),
    ("must_use_rebind_discard",
     MUST_USE_HEAD
     + "fn main() -> Int { let c = C { n: 1 };"
       " let f = c.get; let g = f; g();"
       " return 0; }\n"),
    ("must_use_immediate_discard",
     MUST_USE_HEAD
     + "fn main() -> Int { let c = C { n: 1 };"
       " (c.get)(); return 0; }\n"),
    ("must_use_paren_discard",
     MUST_USE_HEAD
     + "fn main() -> Int { let c = C { n: 1 };"
       " let f = (c.get); f(); return 0; }\n"),
]

with tempfile.TemporaryDirectory() as td:
    tmp = pathlib.Path(td)
    example = ROOT / "examples" / "closure66_a.yev"
    for label, opt in (("plain", []), ("--opt", ["--opt"])):
        exe = tmp / ("example" + label.replace("-", "_"))
        r = run([YEVC, "build", str(example), "-o", str(exe)]
                + opt)
        check(f"example builds {label}",
              r.returncode == 0, r.stdout + r.stderr)
        if r.returncode == 0:
            r = run([str(exe)])
            check(f"example output {label}",
                  r.returncode == 0
                  and r.stdout == EXPECTED_EXAMPLE,
                  r.stdout + r.stderr)
    for emit in ("emit-yir", "emit-asm",
                 "emit-asm-aarch64"):
        r = run([YEVC, emit, str(example)])
        check(f"{emit} example",
              r.returncode == 0 and len(r.stdout) > 100,
              r.stderr)
    r = run([YEVC, "fmt", str(example)])
    check("fmt example", r.returncode == 0, r.stderr)
    formatted = tmp / "fmt_out.yev"
    formatted.write_text(r.stdout)
    r2 = run([YEVC, "fmt", str(formatted)])
    check("fmt idempotent (example)",
          r2.stdout == r.stdout, r2.stdout + r2.stderr)

    tools = {}
    for tool in ("parser", "checker", "compiler"):
        exe = tmp / f"sh-{tool}"
        r = run([YEVC, "build",
                 str(ROOT / "selfhost" / f"{tool}.yev"),
                 "-o", str(exe)])
        check(f"selfhost {tool} builds",
              r.returncode == 0, r.stdout + r.stderr)
        tools[tool] = str(exe)

    # The example itself through the self-hosted tools.
    rp = run([tools["parser"], str(example), "--compact"])
    rc = run([tools["checker"], str(example)])
    check("example parser+checker accept",
          rp.returncode == 0 and rc.returncode == 0,
          rp.stderr + rc.stdout + rc.stderr)
    rcomp = run([tools["compiler"], str(example)])
    out_sh = "<compile failed>"
    if rcomp.returncode == 0:
        asm = tmp / "example_sh.s"
        asm.write_text(rcomp.stdout)
        exe_sh = tmp / "example_sh"
        ra = run([YEVC, "assemble", str(asm),
                  "-o", str(exe_sh)])
        if ra.returncode == 0:
            out_sh = run([str(exe_sh)]).stdout
    check("example selfhost output matches",
          out_sh == EXPECTED_EXAMPLE,
          f"selfhost={out_sh!r} "
          f"compiler_err={rcomp.stderr[-500:]!r}")

    for name, src, expected in PARITY:
        f = tmp / f"par_{name}.yev"
        f.write_text(src)
        r0 = run([YEVC, "check", str(f)])
        rp = run([tools["parser"], str(f), "--compact"])
        rc = run([tools["checker"], str(f)])
        check(f"parity {name} parser+checker accept",
              r0.returncode == 0 and rp.returncode == 0
              and rc.returncode == 0,
              r0.stdout + r0.stderr + rp.stderr
              + rc.stdout + rc.stderr)
        exe0 = tmp / f"par_{name}_stage0"
        r = run([YEVC, "build", str(f), "-o", str(exe0)])
        out0 = run([str(exe0)]).stdout \
            if r.returncode == 0 else "<build failed>"
        rcomp = run([tools["compiler"], str(f)])
        out_sh = "<compile failed>"
        if rcomp.returncode == 0:
            asm = tmp / f"par_{name}.s"
            asm.write_text(rcomp.stdout)
            exe_sh = tmp / f"par_{name}_sh"
            ra = run([YEVC, "assemble", str(asm),
                      "-o", str(exe_sh)])
            if ra.returncode == 0:
                out_sh = run([str(exe_sh)]).stdout
        check(f"parity {name} outputs match",
              out0 == expected and out_sh == expected,
              f"stage0={out0!r} selfhost={out_sh!r} "
              f"expected={expected!r} "
              f"compiler_err={rcomp.stderr[-500:]!r}")

    for name, src in NEGATIVE_LT:
        f = tmp / f"neglt_{name}.yev"
        f.write_text(src)
        r0 = run([YEVC, "check", str(f)])
        rp = run([tools["parser"], str(f), "--compact"])
        rc = run([tools["checker"], str(f)])
        rcomp = run([tools["compiler"], str(f)])
        check(f"negative {name} rejected by all",
              r0.returncode != 0 and rp.returncode != 0
              and rc.returncode != 0
              and rcomp.returncode != 0,
              f"stage0={r0.returncode} "
              f"parser={rp.returncode} "
              f"checker={rc.returncode} "
              f"compiler={rcomp.returncode}\n"
              + r0.stdout + r0.stderr + rp.stderr
              + rc.stdout + rc.stderr
              + rcomp.stderr[-500:])

    for name, src in NEGATIVE:
        f = tmp / f"neg_{name}.yev"
        f.write_text(src)
        r0 = run([YEVC, "check", str(f)])
        rc = run([tools["checker"], str(f)])
        rcomp = run([tools["compiler"], str(f)])
        check(f"negative {name} rejected by all",
              r0.returncode != 0 and rc.returncode != 0
              and rcomp.returncode != 0,
              f"stage0={r0.returncode} "
              f"checker={rc.returncode} "
              f"compiler={rcomp.returncode}\n"
              + r0.stdout + r0.stderr + rc.stdout
              + rc.stderr + rcomp.stderr[-500:])

print(f"{'FAIL' if fails else 'PASS'} closure66-a "
      f"({len(fails)} failure(s))")
sys.exit(1 if fails else 0)
