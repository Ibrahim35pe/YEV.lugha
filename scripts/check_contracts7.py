#!/usr/bin/env python3
"""Wave-7 contracts + property-testing acceptance check.

Real assertions only: every case builds a YEV program with the
Stage-0 compiler and checks its exit code and output (or its
compile diagnostic). Covers requires/ensures/old/result, class
invariants (plain/extended/constructor/private-exempt/parent
chain), loop invariants/variants (while/loop/for/foreach,
break/return/continue paths), contract inheritance (abstract
parent, concrete parent, trait), checking levels, rejection
diagnostics, and the proptest engine (edge generation,
shrinking to minimal counterexamples on seeded bugs, replay,
assume/give-up, testkit integration).
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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


YEVC = os.path.join(ROOT, "target", "debug", "yevc")
CHECKS = 0
FAILURES = []


def check(name, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"ok {CHECKS}: {name}")
    else:
        print(f"FAIL {CHECKS}: {name} {detail}")
        FAILURES.append(name)


def build_and_run(src, extra_args=(), env=None, name="prog"):
    """Returns (build_rc, run_rc, stdout, stderr)."""
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        path = os.path.join(td, name + ".yev")
        out = os.path.join(td, name)
        with open(path, "w") as f:
            f.write(src)
        full_env = dict(os.environ)
        if env:
            full_env.update(env)
        b = subprocess.run([YEVC, "build", path, "-o", out, *extra_args],
                           capture_output=True, text=True, env=full_env)
        if b.returncode != 0:
            return b.returncode, None, b.stdout, b.stderr
        r = subprocess.run([out], capture_output=True, text=True)
        return 0, r.returncode, r.stdout, r.stderr


def expect_ok(name, src, stdout_contains=(), **kw):
    brc, rrc, out, err = build_and_run(src, **kw)
    ok = brc == 0 and rrc == 0 and all(s in out for s in stdout_contains)
    check(name, ok, f"(build={brc} run={rrc} out={out!r} err={err!r})")


def expect_panic(name, src, stderr_contains=(), **kw):
    brc, rrc, out, err = build_and_run(src, **kw)
    ok = brc == 0 and rrc == 101 and all(s in err for s in stderr_contains)
    check(name, ok, f"(build={brc} run={rrc} out={out!r} err={err!r})")


def expect_compile_error(name, src, stderr_contains=(), **kw):
    brc, rrc, out, err = build_and_run(src, **kw)
    ok = brc != 0 and all(s in err for s in stderr_contains)
    check(name, ok, f"(build={brc} err={err!r})")


ACCOUNT = """
class Account {
    balance: Int,
    invariant self.balance >= 0
    fn new(balance: Int) -> Account { return Account { balance: balance }; }
    fn withdraw(self: &mut Self, amount: Int) -> Int
        requires amount > 0
        ensures result == old(self.balance) - amount
    {
        self.balance = self.balance - amount;
        return self.balance;
    }
    fn get(self: &Self) -> Int { return self.balance; }
}
"""

# ---- requires / ensures / old / result ----
expect_ok("requires/ensures/old acceptance", ACCOUNT + """
fn main() -> Int {
    var a = Account::new(100);
    println(a.withdraw(30));
    return 0;
}
""", ["70"])
expect_panic("precondition violation diagnostic", ACCOUNT + """
fn main() -> Int {
    var a = Account::new(100);
    println(a.withdraw(0));
    return 0;
}
""", ["contract violation: precondition #1 of `Account::withdraw`",
      ".yev:"])
expect_panic("postcondition violation diagnostic", """
fn bad(x: Int) -> Int
    ensures result > x
{ return x; }
fn main() -> Int { println(bad(5)); return 0; }
""", ["postcondition #1 of `bad`"])
expect_panic("old() snapshot is entry value", """
fn f(x: Int) -> Int
    ensures result == old(x) + 1
{ return x + 2; }
fn main() -> Int { println(f(1)); return 0; }
""", ["postcondition #1"])
expect_compile_error("old() in requires rejected", """
fn f(x: Int) -> Int
    requires old(x) > 0
{ return x; }
fn main() -> Int { return f(1); }
""", ["only allowed in `ensures`"])
# Stage 7: async contracts are supported (wrapper awaits
# the inner body; ensures checked after completion).
expect_ok("contract on async accepted", """
async fn f(x: Int) -> Int
    requires x > 0
    ensures result == x * 2
{ return x * 2; }
async fn main() -> Int { println(await f(21)); return 0; }
""", ["42"])
expect_compile_error("clause type error caught", """
fn f(x: Int) -> Int
    requires x + true
{ return x; }
fn main() -> Int { return f(1); }
""", ["error"])
expect_compile_error("clause type error caught even when off", """
fn f(x: Int) -> Int
    requires x + true
{ return x; }
fn main() -> Int { return f(1); }
""", ["error"], extra_args=("--contracts=off",))

# ---- class invariants ----
expect_panic("constructor invariant violation", ACCOUNT + """
fn main() -> Int {
    var a = Account::new(0 - 5);
    println(a.get());
    return 0;
}
""", ["class invariant #1 of `Account`"])
expect_panic("exit invariant violation", ACCOUNT + """
fn main() -> Int {
    var a = Account::new(10);
    println(a.withdraw(20));
    return 0;
}
""", ["class invariant #1 of `Account`"])
expect_panic("entry invariant violation after pub field write", """
class Box {
    pub v: Int,
    invariant self.v >= 0
    fn new(v: Int) -> Box { return Box { v: v }; }
    fn get(self: &Self) -> Int { return self.v; }
}
fn main() -> Int {
    var b = Box::new(1);
    b.v = 0 - 1;
    println(b.get());
    return 0;
}
""", ["class invariant #1 of `Box`"])
expect_ok("private helper exempt from invariant", """
class Counter {
    v: Int,
    invariant self.v >= 0
    fn new() -> Counter { return Counter { v: 0 }; }
    private fn dip(self: &mut Self) -> Unit { self.v = 0 - 1; }
    fn fix(self: &mut Self) -> Int {
        self.dip();
        self.v = 5;
        return self.v;
    }
}
fn main() -> Int {
    var c = Counter::new();
    println(c.fix());
    return 0;
}
""", ["5"])
expect_ok("field named invariant stays a field", """
class Weird {
    invariant: Int,
    fn new() -> Weird { return Weird { invariant: 7 }; }
    fn get(self: &Self) -> Int { return self.invariant; }
}
fn main() -> Int {
    var w = Weird::new();
    println(w.get());
    return 0;
}
""", ["7"])
expect_compile_error("old() in class invariant rejected", """
class Box {
    v: Int,
    invariant old(self.v) >= 0
    fn get(self: &Self) -> Int { return self.v; }
}
fn main() -> Int { return 0; }
""", ["only allowed in `ensures`"])
expect_compile_error("modifier on invariant rejected", """
class Box {
    v: Int,
    pub invariant self.v >= 0
    fn get(self: &Self) -> Int { return self.v; }
}
fn main() -> Int { return 0; }
""", ["takes no visibility"])

# ---- inheritance: invariant chain + contract merge ----
SHAPES = """
abstract class Shape {
    protected name: String,
    invariant self.name.len() > 0
    abstract fn area(self: &Self, scale: Int) -> Int
        requires scale > 0
        ensures result >= 0;
    pub fn label(self: &Self) -> String {
        return self.name.slice(0, self.name.len());
    }
}
final class Square extends Shape {
    pub side: Int,
    invariant self.side > 0
    pub fn new(name: String, side: Int) -> Square {
        return Square { name: name, side: side };
    }
    override fn area(self: &Self, factor: Int) -> Int
        requires factor >= 0
        ensures result == self.side * self.side * factor
    {
        return self.side * self.side * factor;
    }
}
"""
expect_ok("override weakens precondition (area(0) passes)", SHAPES + """
fn main() -> Int {
    var sq = Square::new("sq", 3);
    println(sq.label());
    println(sq.area(2));
    println(sq.area(0));
    return 0;
}
""", ["sq", "18", "0"])
expect_panic("merged precondition still rejects area(-1)", SHAPES + """
fn main() -> Int {
    var sq = Square::new("sq", 3);
    println(sq.area(0 - 1));
    return 0;
}
""", ["precondition #1 of `Square::area`"])
expect_panic("parent invariant chained in subclass constructor", SHAPES + """
fn main() -> Int {
    var sq = Square::new("", 3);
    println(sq.area(1));
    return 0;
}
""", ["class invariant #1 of `Shape`"])
expect_panic("subclass invariant in constructor", SHAPES + """
fn main() -> Int {
    var sq = Square::new("sq", 0);
    println(sq.area(1));
    return 0;
}
""", ["class invariant #1 of `Square`"])
expect_panic("ancestor postcondition strengthened (AND)", """
abstract class Base {
    abstract fn f(self: &Self, x: Int) -> Int
        ensures result >= 10;
}
final class Child extends Base {
    pub fn new() -> Child { return Child {}; }
    override fn f(self: &Self, x: Int) -> Int
        ensures result >= 0
    { return 5; }
}
fn main() -> Int {
    var c = Child::new();
    println(c.f(1));
    return 0;
}
""", ["postcondition"])
expect_ok("concrete parent contract inherited by override", """
class Greeter {
    pub fn greet(self: &Self, n: Int) -> Int
        requires n > 0
        ensures result == n * 2
    { return n * 2; }
}
final class LoudGreeter extends Greeter {
    pub fn new() -> LoudGreeter { return LoudGreeter {}; }
    override fn greet(self: &Self, n: Int) -> Int
    { return n * 2; }
}
fn main() -> Int {
    var g = LoudGreeter::new();
    println(g.greet(21));
    return 0;
}
""", ["42"])
expect_panic("concrete parent precondition enforced on override", """
class Greeter {
    pub fn greet(self: &Self, n: Int) -> Int
        requires n > 0
    { return n * 2; }
}
final class LoudGreeter extends Greeter {
    pub fn new() -> LoudGreeter { return LoudGreeter {}; }
    override fn greet(self: &Self, n: Int) -> Int
    { return n * 2; }
}
fn main() -> Int {
    var g = LoudGreeter::new();
    println(g.greet(0));
    return 0;
}
""", ["precondition"])
expect_panic("trait contract enforced on implementation", """
trait Named {
    fn title(self: &Self, prefix: String) -> String
        requires prefix.len() > 0
        ensures result.len() > 0;
}
class Doc {
    text: String,
    fn new(text: String) -> Doc { return Doc { text: text }; }
}
impl Named for Doc {
    fn title(self: &Self, p: String) -> String {
        return p + self.text;
    }
}
fn main() -> Int {
    var d = Doc::new("hello");
    println(d.title(""));
    return 0;
}
""", ["precondition #1 of `Doc::title`"])

# ---- loop invariants / variants ----
expect_ok("while invariant+variant acceptance", """
fn main() -> Int {
    var i = 0;
    var sum = 0;
    while i < 10
        invariant sum == i * (i - 1) / 2
        variant 10 - i
    {
        sum = sum + i;
        i = i + 1;
    }
    println(sum);
    return 0;
}
""", ["45"])
expect_panic("loop invariant violation in body", """
fn main() -> Int {
    var i = 0;
    while i < 10
        invariant i <= 5
    {
        i = i + 1;
    }
    println(i);
    return 0;
}
""", ["loop invariant #1"])
expect_panic("loop invariant violation on break", """
fn main() -> Int {
    var i = 0;
    while i < 10
        invariant i >= 0
    {
        i = 0 - 1;
        break;
    }
    println(i);
    return 0;
}
""", ["loop invariant #1"])
expect_panic("loop invariant violation on return", """
fn f() -> Int {
    var i = 0;
    while i < 10
        invariant i >= 0
    {
        i = 0 - 1;
        return i;
    }
    return i;
}
fn main() -> Int { println(f()); return 0; }
""", ["loop invariant #1"])
expect_ok("continue covered by iteration-start check", """
fn main() -> Int {
    var i = 0;
    var n = 0;
    while i < 10
        invariant i <= 10
        variant 10 - i
    {
        i = i + 1;
        if i % 2 == 0 {
            continue;
        }
        n = n + 1;
    }
    println(n);
    return 0;
}
""", ["5"])
expect_panic("variant did not decrease", """
fn main() -> Int {
    var i = 0;
    while i < 3
        variant 10
    {
        i = i + 1;
    }
    println(i);
    return 0;
}
""", ["loop variant did not decrease"])
expect_panic("variant negative", """
fn main() -> Int {
    var i = 0;
    while i < 3
        variant 0 - i
    {
        i = i + 1;
    }
    println(i);
    return 0;
}
""", ["loop variant is negative"])
expect_ok("for-range invariant+variant", """
fn main() -> Int {
    var sum = 0;
    for i in 0..5
        invariant sum >= 0
        variant 5 - i
    {
        sum = sum + i;
    }
    println(sum);
    return 0;
}
""", ["10"])
expect_ok("foreach invariant", """
fn main() -> Int {
    var sum = 0;
    for v in [1, 2, 3]
        invariant sum >= 0
    {
        sum = sum + v;
    }
    println(sum);
    return 0;
}
""", ["6"])
expect_ok("loop invariant+variant with break", """
fn main() -> Int {
    var i = 0;
    loop
        invariant i >= 0
        variant 100 - i
    {
        i = i + 1;
        if i >= 3 {
            break;
        }
    }
    println(i);
    return 0;
}
""", ["3"])
expect_compile_error("duplicate variant rejected", """
fn main() -> Int {
    var i = 0;
    while i < 3
        variant 3 - i
        variant i
    {
        i = i + 1;
    }
    return i;
}
""", ["at most one `variant`"])
expect_ok("variable named invariant as while condition", """
fn main() -> Int {
    var invariant = true;
    var n = 0;
    while invariant {
        n = n + 1;
        invariant = false;
    }
    println(n);
    return 0;
}
""", ["1"])

# ---- checking levels ----
LEVELS = """
class Box {
    v: Int,
    invariant self.v >= 0
    fn new(v: Int) -> Box { return Box { v: v }; }
    fn set(self: &mut Self, v: Int) -> Unit
        requires v != 999
        ensures self.v != 888
    { self.v = v; }
}
fn main() -> Int {
    var b = Box::new(1);
    b.set(0 - 5);
    println(b.v);
    return 0;
}
"""
expect_panic("level all: invariant checked", LEVELS,
             ["class invariant"], extra_args=("--contracts=all",))
expect_panic("level invariant: invariant checked", LEVELS,
             ["class invariant"], extra_args=("--contracts=invariant",))
expect_ok("level ensure: invariant not checked", LEVELS, ["-5"],
          extra_args=("--contracts=ensure",))
expect_ok("level off: nothing checked", LEVELS, ["-5"],
          extra_args=("--contracts=off",))
expect_ok("YEV_CONTRACTS=off", LEVELS, ["-5"],
          env={"YEV_CONTRACTS": "off"})
PRE_POST = """
fn f(x: Int) -> Int
    requires x > 0
    ensures result > 100
{ return x; }
fn main() -> Int { println(f(5)); return 0; }
"""
expect_panic("level ensure: postcondition checked", PRE_POST,
             ["postcondition"], extra_args=("--contracts=ensure",))
expect_ok("level pre: postcondition not checked", PRE_POST, ["5"],
          extra_args=("--contracts=pre",))
expect_panic("level pre: precondition checked", """
fn f(x: Int) -> Int
    requires x > 0
{ return x; }
fn main() -> Int { println(f(0)); return 0; }
""", ["precondition"], extra_args=("--contracts=pre",))
VARIANT_ONLY = """
fn main() -> Int {
    var i = 0;
    while i < 3
        variant 10
    {
        i = i + 1;
    }
    println(i);
    return 0;
}
"""
expect_ok("level invariant: variant not checked", VARIANT_ONLY, ["3"],
          extra_args=("--contracts=invariant",))
expect_panic("level all: variant checked", VARIANT_ONLY,
             ["did not decrease"], extra_args=("--contracts=all",))
brc, rrc, out, err = build_and_run(LEVELS,
                                   extra_args=("--contracts=bogus",))
check("unknown contract level is usage error", brc == 2
      and "unknown contract level" in err, f"(build={brc} err={err!r})")

# ---- proptest engine (seeded bugs shrink to minimal) ----
PROP = 'import "%s/std/proptest.yev";\n' % ROOT
expect_ok("proptest int shrink to exact boundary + replay", PROP + """
fn main() -> Int {
    let cfg = prop_config_cases(42, 200);
    let r = prop_for_all_int(&cfg, &"lt100", 0, 10000,
        |x: Int| -> Bool { return x < 100; });
    println(prop_result_report(&r));
    println(prop_replay_int(42, r.failure_case, 0, 10000));
    println(r.original);
    return 0;
}
""", ["counterexample=100", "original=9999", "seed=42",
      "9999\n9999"])
expect_ok("proptest passing property reports cases+seed", PROP + """
fn main() -> Int {
    let cfg = prop_config_cases(42, 200);
    let r = prop_for_all_int(&cfg, &"abs", 0 - 1000, 1000,
        |x: Int| -> Bool {
            var a = x;
            if a < 0 { a = 0 - a; }
            return a >= 0;
        });
    println(prop_result_report(&r));
    return 0;
}
""", ["PASS cases=200", "seed=42"])
expect_ok("proptest list shrink to [50]", PROP + """
fn main() -> Int {
    let cfg = prop_config_cases(42, 200);
    let r = prop_for_all_list_int(&cfg, &"sum", 0, 100, 8,
        |xs: &List<Int>| -> Bool {
            var s = 0;
            var i = 0;
            while i < xs.len() { s = s + xs[i]; i = i + 1; }
            return s < 50;
        });
    println(prop_result_report(&r));
    return 0;
}
""", ["counterexample=[50]"])
expect_ok("proptest string shrink to \"z\"", PROP + """
fn main() -> Int {
    let cfg = prop_config_cases(42, 200);
    let r = prop_for_all_string(&cfg, &"no-z", &"abz", 10,
        |s: &String| -> Bool {
            var i = 0;
            while i < s.len() {
                if s.slice(i, i + 1) == "z" { return false; }
                i = i + 1;
            }
            return true;
        });
    println(prop_result_report(&r));
    return 0;
}
""", ['counterexample="z"'])
expect_ok("proptest filtered shrink keeps assume, exact 100", PROP + """
fn main() -> Int {
    let cfg = prop_config_cases(42, 200);
    let r = prop_for_all_int_filtered(&cfg, &"even", 0, 1000,
        |x: Int| -> Bool { return x % 2 == 0; },
        |x: Int| -> Bool { return x != 100; });
    println(prop_result_report(&r));
    return 0;
}
""", ["counterexample=100"])
expect_ok("proptest give-up is failure not pass", PROP + """
fn main() -> Int {
    let cfg = prop_config_cases(7, 10);
    let r = prop_for_all_int_filtered(&cfg, &"impossible", 0, 10,
        |x: Int| -> Bool { return x > 100; },
        |x: Int| -> Bool { return true; });
    println(prop_result_report(&r));
    println(r.passed);
    return 0;
}
""", ["GAVE UP", "false"])
expect_ok("proptest zero cases gives up", PROP + """
fn main() -> Int {
    let cfg = prop_config_cases(7, 0);
    let r = prop_for_all_int(&cfg, &"none", 0, 10,
        |x: Int| -> Bool { return true; });
    println(prop_result_report(&r));
    return 0;
}
""", ["GAVE UP"])
expect_ok("proptest pair shrink", PROP + """
fn main() -> Int {
    let cfg = prop_config_cases(3, 200);
    let r = prop_for_all_pair_int(&cfg, &"sum-lt-10", 0, 100,
        |a: Int, b: Int| -> Bool { return a + b < 10; });
    println(prop_result_report(&r));
    return 0;
}
""", ["counterexample=(0, 10)"])
expect_ok("proptest float shrink toward boundary", PROP + """
fn main() -> Int {
    let cfg = prop_config_cases(3, 50);
    let r = prop_for_all_float(&cfg, &"lt-half", 0.0, 1.0,
        |x: Float| -> Bool { return x < 0.5; });
    println(r.passed);
    println(r.counterexample);
    return 0;
}
""", ["false", "0.5"])
expect_ok("proptest seed reproducibility", PROP + """
fn main() -> Int {
    let cfg = prop_config_cases(99, 50);
    let r1 = prop_for_all_int(&cfg, &"lt7", 0, 1000,
        |x: Int| -> Bool { return x < 7; });
    let r2 = prop_for_all_int(&cfg, &"lt7", 0, 1000,
        |x: Int| -> Bool { return x < 7; });
    println(r1.original == r2.original);
    println(r1.counterexample);
    return 0;
}
""", ["true", "7"])
expect_ok("proptest testkit integration", PROP + """
fn main() -> Int {
    var suite = testkit_suite_new(&"props", 42);
    let cfg = prop_config_cases(42, 100);
    let r = prop_for_all_int(&cfg, &"nonneg-square", 0 - 50, 50,
        |x: Int| -> Bool { return x * x >= 0; });
    prop_assert(&mut suite, &r);
    println(testkit_report(&suite));
    return testkit_exit_code(&suite);
}
""", ["RESULT: PASS"])

expect_ok("property get/set invariant-checked", """
class Temp {
    celsius: Int,
    invariant self.celsius >= 0 - 273
    fn new(c: Int) -> Temp { return Temp { celsius: c }; }
    get kelvin -> Int { return self.celsius + 273; }
    set checked(v: Int) { self.celsius = v; }
}
fn main() -> Int {
    var t = Temp::new(20);
    t.checked = 30;
    println(t.kelvin);
    return 0;
}
""", ["303"])
expect_panic("property setter exit invariant", """
class Temp {
    celsius: Int,
    invariant self.celsius >= 0 - 273
    fn new(c: Int) -> Temp { return Temp { celsius: c }; }
    set checked(v: Int) { self.celsius = v; }
}
fn main() -> Int {
    var t = Temp::new(20);
    t.checked = 0 - 300;
    return 0;
}
""", ["class invariant #1 of `Temp`"])
expect_ok("super.m() runs parent body, not override inner", """
class A {
    pub fn f(self: &Self, x: Int) -> Int
        requires x > 0
    { return x; }
}
final class B extends A {
    pub fn new() -> B { return B {}; }
    override fn f(self: &Self, x: Int) -> Int
        requires x > 0
    { return x * 10; }
    pub fn via_super(self: &Self, x: Int) -> Int {
        return super.f(x);
    }
}
fn main() -> Int {
    var b = B::new();
    println(b.f(3));
    println(b.via_super(3));
    return 0;
}
""", ["30\n3"])
OLD_SIDE_EFFECT = """
fn counter() -> Int { println("OLD-EVALUATED"); return 1; }
fn g(x: Int) -> Int
    ensures result == old(counter()) + x
{ return x + 1; }
fn main() -> Int { println(g(1)); return 0; }
"""
expect_ok("old() evaluated at level all", OLD_SIDE_EFFECT,
          ["OLD-EVALUATED", "2"])
brc, rrc, out, err = build_and_run(OLD_SIDE_EFFECT,
                                   extra_args=("--contracts=pre",))
check("old() not evaluated when ensures disabled",
      brc == 0 and rrc == 0 and "OLD-EVALUATED" not in out
      and "2" in out, f"(out={out!r})")

# ---- outside-developer example + pre-existing behavior ----
for example, needles in [
    ("examples/contracts_proptest.yev",
     ["150", "120", "45", "RESULT: PASS"]),
    ("examples/contracts_generators.yev", ["5", "16", "105", "70"]),
    ("examples/inheritance.yev", ["total area 28"]),
]:
    path = os.path.join(ROOT, example)
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        out = os.path.join(td, "prog")
        b = subprocess.run([YEVC, "build", path, "-o", out],
                           capture_output=True, text=True)
        if b.returncode == 0:
            r = subprocess.run([out], capture_output=True, text=True)
            ok = r.returncode == 0 and all(n in r.stdout
                                           for n in needles)
            detail = f"(run={r.returncode} out={r.stdout!r})"
        else:
            ok, detail = False, f"(build={b.returncode} err={b.stderr!r})"
    check(f"example {example}", ok, detail)

print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
if FAILURES:
    print("FAILED:", ", ".join(FAILURES))
    sys.exit(1)
print("CHECK CONTRACTS7 PASSED")
