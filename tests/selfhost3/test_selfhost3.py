#!/usr/bin/env python3
"""Self-host wave 3: contracts, eager generators, and
parser/checker parity for lazy generators, actors and
cooperative cancellation.

Completion criteria for this slice (depth over breadth):
  * compiler.yev compiles contracts (requires/ensures/old,
    checked on entry and on every exit incl. `?`, panic
    message byte-identical to Stage 0) and eager generators
    (yield / yield from / early return) for every program in
    its existing subset, differentially identical stdout,
    stderr and exit code;
  * parser.yev parses the same syntax plus lazy generator /
    actor declarations into documented S-expr forms, and
    rejects what Stage 0's parser rejects (contracts on lazy
    generators / actor handlers / trait impls, generator
    handlers, return-value/tail in a generator, old() in
    requires, result-parameter conflict, actor type-parameter bounds);
  * checker.yev accepts/rejects the same programs as Stage 0
    for contracts, eager/lazy generators, actors and
    cancellation builtins (tell vs ask, spawn/state, reserved
    names, borrowed lazy parameters, Generator methods and
    move semantics, CancelToken);
  * compiler.yev rejects the thread-backed features (lazy
    generators, actors, CancelToken/cancellation, async) with
    a clear subset error, never silently;
  * the fixed point still holds, and the second-generation
    compiler compiles a contracts/generator program;
  * examples/contracts_generators.yev works through all four
    tools (outside-developer trial).

Run:  python3 tests/selfhost3/test_selfhost3.py
Env:  YEVC=/path/to/yevc  (default target/debug/yevc)
      SKIP_FIXED_POINT=1
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
YEVC = Path(os.environ.get("YEVC", ROOT / "target/debug/yevc"))

FAILURES = []
CHECKS = 0


def check(name, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"ok {CHECKS} - {name}")
    else:
        print(f"FAIL {CHECKS} - {name} {detail}")
        FAILURES.append(name)


def run(cmd, timeout=120):
    r = subprocess.run([str(c) for c in cmd], capture_output=True,
                       text=True, timeout=timeout)
    return r.returncode, r.stdout, r.stderr


class Harness:
    def __init__(self, tmp):
        self.tmp = Path(tmp)
        self.n = 0
        self.tools = {}
        for tool in ("lexer", "parser", "checker", "compiler"):
            out = self.tmp / tool
            rc, _, err = run([YEVC, "build", ROOT / f"selfhost/{tool}.yev",
                              "-o", out])
            if rc != 0:
                print(f"cannot build selfhost/{tool}.yev:\n{err}")
                sys.exit(1)
            self.tools[tool] = out

    def src(self, text):
        self.n += 1
        path = self.tmp / f"case{self.n}.yev"
        path.write_text(text)
        return path

    def stage0_check(self, path):
        rc, out, err = run([YEVC, "check", path])
        return rc == 0, out + err

    def differential_check(self, name, text, valid):
        path = self.src(text)
        s_ok, s_msg = self.stage0_check(path)
        rc, out, err = run([self.tools["checker"], path])
        check(f"checker {name}: stage0 {'accepts' if valid else 'rejects'}",
              s_ok == valid, s_msg.strip()[:200])
        check(f"checker {name}: self checker agrees",
              (rc == 0) == valid, (out + err).strip()[:200])

    def parse(self, name, text, needles):
        path = self.src(text)
        rc, out, err = run([self.tools["parser"], path, "--compact"])
        check(f"parser {name}: parses", rc == 0, err.strip()[:200])
        for needle in needles:
            check(f"parser {name}: AST has {needle}", needle in out)

    def parse_reject(self, name, text):
        path = self.src(text)
        s_ok, _ = self.stage0_check(path)
        rc, _, _ = run([self.tools["parser"], path, "--compact"])
        check(f"parser {name}: stage0 rejects", not s_ok)
        check(f"parser {name}: self parser rejects", rc != 0)

    def compile_run_both(self, name, text, expected_out,
                         expected_rc=0, expected_err=None):
        path = self.src(text)
        exe0 = self.tmp / f"case{self.n}_stage0"
        rc, _, err = run([YEVC, "build", path, "-o", exe0])
        check(f"compiler {name}: stage0 builds", rc == 0,
              err.strip()[:200])
        if rc != 0:
            return
        rc0, out0, err0 = run([exe0], timeout=10)
        asm = self.tmp / f"case{self.n}.s"
        rc, _, err = run([self.tools["compiler"], path, asm])
        check(f"compiler {name}: self compiler builds", rc == 0,
              err.strip()[:200])
        if rc != 0:
            return
        exe1 = self.tmp / f"case{self.n}_self"
        rc, _, err = run(["cc", "-nostdlib", "-static", asm,
                          "-o", exe1])
        check(f"compiler {name}: assembly links", rc == 0,
              err.strip()[:200])
        if rc != 0:
            return
        rc1, out1, err1 = run([exe1], timeout=10)
        check(f"compiler {name}: stdout matches expected",
              out1 == expected_out,
              f"got {out1!r} want {expected_out!r}")
        check(f"compiler {name}: stdout/stderr/rc match stage0",
              (out1, err1, rc1) == (out0, err0, rc0),
              f"self {(out1, err1, rc1)!r} stage0 {(out0, err0, rc0)!r}")
        check(f"compiler {name}: exit code is {expected_rc}",
              rc1 == expected_rc)
        if expected_err is not None:
            check(f"compiler {name}: stderr matches expected",
                  err1 == expected_err, f"got {err1!r}")

    def compile_reject(self, name, text):
        path = self.src(text)
        s_ok, _ = self.stage0_check(path)
        rc, _, _ = run([self.tools["compiler"], path,
                        self.tmp / f"case{self.n}.s"])
        check(f"compiler {name}: stage0 rejects", not s_ok)
        check(f"compiler {name}: self compiler rejects", rc != 0)

    def compile_subset_reject(self, name, text, needle):
        path = self.src(text)
        s_ok, s_msg = self.stage0_check(path)
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"compiler {name}: stage0 accepts (subset limit)",
              s_ok, s_msg.strip()[:200])
        check(f"compiler {name}: self compiler subset-rejects",
              rc != 0 and needle in err, err.strip()[:200])


def parser_tests(h):
    h.parse("contracts + generator + yield-from", """
generator fn squares(n: Int) -> Int requires n >= 0
    ensures result.len() == n {
    var i = 0;
    while i < n { yield i * i; i += 1; }
}
generator fn all() -> Int { yield from squares(2); yield 9; }
fn bump(x: Int) -> Int ensures result == old(x) + 1 { return x + 1; }
fn main() -> Int { return bump(1); }
""", ["(generator-fn squares", "(requires (binary >= (name n) (int 0)))",
      "(ensures (binary == (call (field (name result) len)) (name n)))",
      "(yield (binary * (name i) (name i)))",
      "(yield-from (call (name squares) (int 2)))",
      "(ensures (binary == (name result) (binary + (call (name old) (name x)) (int 1))))"])
    h.parse("lazy + actor + cancel types", """
lazy generator fn naturals() -> Int {
    var i = 0;
    loop { yield i; i += 1; }
}
actor Counter {
    count: Int,
    fn inc(self: &mut Self, by: Int) -> Unit { self.count += by; }
    fn get(self: &Self) -> Int { return self.count; }
}
fn main() -> Int {
    let token: CancelToken = cancel_token();
    var g: Generator<Int> = naturals();
    return 0;
}
""", ["(lazy-generator-fn naturals", "(actor Counter",
      "(field count Int)", "(fn inc", "(fn get",
      "CancelToken", "(generic Generator Int)"])
    h.parse("generic actor", """
actor Store<T> {
    value: T,
    fn put(self: &mut Self, v: T) -> Unit { self.value = v; }
}
fn main() -> Int { return 0; }
""", ["(actor Store", "(type-params (T))", "(field value T)"])
    h.parse("yield variable named from", """
generator fn g() -> Int {
    let from = 7;
    yield from;
    yield from + 1;
}
fn main() -> Int { return g()[0]; }
""", ["(yield (name from))", "(yield (binary + (name from) (int 1)))"])
    h.parse("old forms unchanged", """
fn main() -> Int {
    let xs: List<Int> = [1, 2];
    return xs[0];
}
""", ["(program (fn main (params) Int (block (let xs"])
    for name, text in [
        ("contracts on lazy",
         "lazy generator fn g() -> Int requires true { yield 1; }\n"
         "fn main() -> Int { return 0; }"),
        ("contracts on actor handler",
         "actor A { x: Int, fn get(self: &Self) -> Int requires true"
         " { return self.x; } }\nfn main() -> Int { return 0; }"),
        ("generator actor handler",
         "actor A { x: Int, generator fn get(self: &Self) -> Int"
         " { yield self.x; } }\nfn main() -> Int { return 0; }"),
        ("actor type-parameter bound",
         "actor A<T: Foo> { x: T }\nfn main() -> Int { return 0; }"),
        ("generator return value",
         "generator fn g() -> Int { yield 1; return 2; }\n"
         "fn main() -> Int { return 0; }"),
        ("generator tail value",
         "generator fn g() -> Int { yield 1; 5 }\n"
         "fn main() -> Int { return 0; }"),
        ("old in requires",
         "fn f(x: Int) -> Int requires old(x) > 0 { return x; }\n"
         "fn main() -> Int { return 0; }"),
        ("result parameter conflict",
         "fn f(result: Int) -> Int ensures result > 0"
         " { return result; }\nfn main() -> Int { return 0; }"),
    ]:
        h.parse_reject(name, text)


def checker_tests(h):
    valid = [
        ("contract basic", """
fn div(a: Int, b: Int) -> Int requires b != 0
    ensures result * b == a { return a / b; }
fn main() -> Int { return div(10, 2); }"""),
        ("contract old + multiple clauses", """
fn f(x: Int) -> Int requires x > 0 requires x < 10
    ensures result == old(x + 1) + old(x + 2)
    ensures result > x { return 2 * x + 3; }
fn main() -> Int { return f(3); }"""),
        ("eager generator + yield from", """
generator fn a() -> Int { yield 1; yield 2; }
generator fn b() -> Int { yield from a(); yield from [3, 4]; }
fn main() -> Int { return b()[3]; }"""),
        ("generator contract", """
generator fn g(n: Int) -> Int requires n >= 0
    ensures result.len() == n {
    var i = 0;
    while i < n { yield i; i += 1; }
}
fn main() -> Int { return g(3).len(); }"""),
        ("lazy generator api", """
lazy generator fn naturals() -> Int {
    var i = 0;
    loop { yield i; i += 1; }
}
fn main() -> Int {
    let first5 = naturals().take(5);
    var g = naturals();
    match g.next() { Some(v) => println(v), None => println(0 - 1) };
    println(g.close());
    println(g.is_closed());
    var total = 0;
    for x in naturals() {
        if x >= 3 { break; }
        total += x;
    }
    return total + first5.len();
}"""),
        ("lazy yield from generator + string list via index", """
lazy generator fn words() -> String { yield "a"; yield "b"; }
lazy generator fn more() -> String { yield from words(); yield "c"; }
fn main() -> Int {
    let xs = more().collect();
    println(xs[2]);
    return xs.len();
}"""),
        ("actor tell/ask/spawn/state", """
actor Counter {
    count: Int,
    fn inc(self: &mut Self, by: Int) -> Unit { self.count += by; }
    fn get(self: &Self) -> Int { return self.count; }
    fn reset(self: &mut Self) -> Unit {
        self.count = 0;
        self.inc(1);
    }
}
fn main() -> Int {
    let (counter, done) = Counter::spawn(16, 0);
    let queued: Bool = counter.inc(2);
    println(queued);
    println(counter.get());
    println(counter.mailbox_capacity());
    println(counter.is_stopped());
    println(counter.stop());
    println(done.join().count);
    return 0;
}"""),
        ("generic actor tell/ask/spawn/state", """
actor Store<T> {
    value: T,
    puts: Int,
    fn put(self: &mut Self, v: T) -> Unit { self.value = v; self.puts += 1; }
    fn echo(self: &Self, v: T) -> T { return v; }
    fn put_count(self: &Self) -> Int { return self.puts; }
}
fn main() -> Int {
    let (s, sdone) = Store::spawn(8, "init", 0);
    println(s.put("hello"));
    println(s.echo("world"));
    println(s.put_count());
    let (n, ndone) = Store::spawn(8, 41, 0);
    println(n.put(42));
    println(n.echo(7));
    println(s.stop());
    println(sdone.join().value);
    println(n.stop());
    println(ndone.join().value);
    return 0;
}"""),
        ("cancellation builtins", """
fn main() -> Int {
    let token = cancel_token();
    println(token.is_cancelled());
    println(sleep_cancellable(token, 1));
    println(token.cancel());
    println(token.cancel());
    let ch: Channel<Int> = channel(1);
    match ch.send_cancellable(token, 7) {
        Ok(v) => println(1),
        Err(v) => println(v)
    };
    match ch.recv_cancellable(token) {
        Some(v) => println(v),
        None => println(0 - 1)
    };
    let task = spawn_cancellable(token, || -> Int { return 5; });
    match task.join() {
        Some(v) => println(v),
        None => println(0 - 1)
    };
    return 0;
}"""),
        ("impl Generator/CancelToken extra methods", """
impl Generator {
    fn first_or(self: &mut Self, fallback: Int) -> Int {
        return fallback;
    }
}
impl CancelToken {
    fn is_live(self: &Self) -> Bool { return !self.is_cancelled(); }
}
fn main() -> Int {
    let token = cancel_token();
    println(token.is_live());
    return 0;
}"""),
        ("contract on method", """
struct P { x: Int }
impl P {
    fn doubled(self: &Self) -> Int ensures result == self.x * 2 {
        return self.x * 2;
    }
}
fn main() -> Int {
    let p: P = P { x: 21 };
    return p.doubled();
}"""),
    ]
    for name, text in valid:
        h.differential_check(name, text, True)

    invalid = [
        ("contract non-Bool", """
fn f(x: Int) -> Int requires x { return x; }
fn main() -> Int { return 0; }"""),
        ("contract unknown name", """
fn f(x: Int) -> Int requires y > 0 { return x; }
fn main() -> Int { return 0; }"""),
        ("result in requires", """
fn f(x: Int) -> Int requires result > 0 { return x; }
fn main() -> Int { return 0; }"""),
        ("old in body", """
fn f(x: Int) -> Int { return old(x); }
fn main() -> Int { return 0; }"""),
        ("ensures reads moved param", """
fn f(s: String) -> Int ensures result == s.len() {
    return s.len();
}
fn main() -> Int { return f("abc"); }"""),
        ("yield outside generator", """
fn main() -> Int { yield 1; return 0; }"""),
        ("yield in closure inside generator", """
generator fn g() -> Int {
    let f = || -> Int { yield 1; return 0; };
    yield f();
}
fn main() -> Int { return 0; }"""),
        ("yield wrong type", """
generator fn g() -> Int { yield "s"; }
fn main() -> Int { return 0; }"""),
        ("yield from non-copy list", """
generator fn g() -> String { yield from ["a", "b"]; }
fn main() -> Int { return 0; }"""),
        ("lazy borrowed parameter", """
lazy generator fn g(x: &Int) -> Int { yield 1; }
fn main() -> Int { return 0; }"""),
        ("lazy contracts", """
lazy generator fn g() -> Int requires true { yield 1; }
fn main() -> Int { return 0; }"""),
        ("generator used after move", """
lazy generator fn g() -> Int { yield 1; }
fn main() -> Int {
    var a = g();
    var b = a;
    match b.next() { Some(v) => println(v), None => println(0) };
    match a.next() { Some(v) => println(v), None => println(0) };
    return 0;
}"""),
        ("next on immutable generator", """
lazy generator fn g() -> Int { yield 1; }
fn main() -> Int {
    let a = g();
    match a.next() { Some(v) => println(v), None => println(0) };
    return 0;
}"""),
        ("bare Generator type", """
fn f(g: Generator) -> Int { return 0; }
fn main() -> Int { return 0; }"""),
        ("actor reserved handler", """
actor A { x: Int, fn stop(self: &mut Self) -> Unit { } }
fn main() -> Int { return 0; }"""),
        ("actor type-parameter bound (checker)", """
actor A<T: Foo> { x: T }
fn main() -> Int { return 0; }"""),
        ("actor duplicate type parameter", """
actor A<T, T> { x: T }
fn main() -> Int { return 0; }"""),
        ("actor handler without self", """
actor A { x: Int, fn get() -> Int { return 1; } }
fn main() -> Int { return 0; }"""),
        ("actor borrowed message parameter", """
actor A {
    x: Int,
    fn set(self: &mut Self, v: &Int) -> Unit { self.x = 1; }
}
fn main() -> Int { return 0; }"""),
        ("actor field through handle", """
actor A { x: Int, fn get(self: &Self) -> Int { return self.x; } }
fn main() -> Int {
    let (a, done) = A::spawn(4, 7);
    println(a.x);
    return 0;
}"""),
        ("actor spawn wrong field type", """
actor A { x: Int, fn get(self: &Self) -> Int { return self.x; } }
fn main() -> Int {
    let (a, done) = A::spawn(4, "seven");
    return 0;
}"""),
        ("tell result used as Int", """
actor A {
    x: Int,
    fn inc(self: &mut Self) -> Unit { self.x += 1; }
}
fn main() -> Int {
    let (a, done) = A::spawn(4, 0);
    let n: Int = a.inc();
    return n;
}"""),
        ("redefine Generator.next", """
impl Generator {
    fn next(self: &mut Self) -> Int { return 0; }
}
fn main() -> Int { return 0; }"""),
        ("redefine CancelToken.cancel", """
impl CancelToken {
    fn cancel(self: &Self) -> Bool { return true; }
}
fn main() -> Int { return 0; }"""),
        ("redefine cancel_token", """
fn cancel_token() -> Int { return 0; }
fn main() -> Int { return 0; }"""),
        ("sleep_cancellable wrong token", """
fn main() -> Int {
    println(sleep_cancellable(1, 5));
    return 0;
}"""),
    ]
    for name, text in invalid:
        h.differential_check(name, text, False)


def compiler_tests(h):
    h.compile_run_both("contracts + generator example", """
generator fn squares(n: Int) -> Int requires n >= 0
    ensures result.len() == n {
    var i = 0;
    while i < n { yield i * i; i += 1; }
}
fn div(a: Int, b: Int) -> Int requires b != 0
    ensures result * b == a { return a / b; }
fn bump(x: Int) -> Int ensures result == old(x) + 1 {
    return x + 1;
}
generator fn all() -> Int {
    yield from squares(3);
    yield from [10, 20];
    yield 99;
}
fn main() -> Int {
    let xs = squares(4);
    println(xs.len());
    println(xs[3]);
    println(div(10, 2));
    println(bump(41));
    let ys = all();
    println(ys.len());
    println(ys[5]);
    var s = 0;
    for v in squares(3) { s += v; }
    println(s);
    return 0;
}
""", "4\n9\n5\n42\n6\n99\n5\n")
    h.compile_run_both("precondition violation", """
fn div(a: Int, b: Int) -> Int requires b != 0
    ensures result * b == a { return a / b; }
fn main() -> Int {
    println(div(10, 2));
    println(div(10, 0));
    return 0;
}
""", "5\n", expected_rc=101)
    h.compile_run_both("postcondition violation", """
fn f(x: Int) -> Int ensures result > 100 { return x + 1; }
fn main() -> Int { println(f(1)); return 0; }
""", "", expected_rc=101)
    h.compile_run_both("ensures on ? exit", """
fn is_pos(o: Option<Int>) -> Bool {
    match o { Some(v) => { return v > 0; },
              None => { return false; } };
}
fn f(x: Int) -> Option<Int> ensures is_pos(result) {
    let v: Option<Int> = if x > 0 { Option::Some(x) }
                          else { Option::None };
    let w = v?;
    return Option::Some(w);
}
fn main() -> Int {
    match f(0 - 1) { Some(v) => println(v), None => println(0) };
    return 0;
}
""", "", expected_rc=101)
    h.compile_run_both("contract recursion + tail + unit", """
fn fact(n: Int) -> Int requires n >= 0 ensures result >= 1 {
    if n <= 1 { return 1; }
    return n * fact(n - 1);
}
fn twice(x: Int) -> Int ensures result == x * 2 { x * 2 }
fn show(x: Int) -> Unit requires x > 0 ensures true {
    println(x);
}
fn main() -> Int {
    println(fact(5));
    println(twice(21));
    show(7);
    return 0;
}
""", "120\n42\n7\n")
    h.compile_run_both("old snapshots", """
fn f(x: Int) -> Int
    ensures result == old(x + 1) + old(x + 2) {
    return 2 * x + 3;
}
fn g(s: String) -> Int ensures result == old(s.len()) {
    return s.len();
}
fn h(x: Int) -> Int ensures result == old(old(x)) { return x; }
fn main() -> Int {
    println(f(10));
    println(g("abc"));
    println(h(9));
    return 0;
}
""", "23\n3\n9\n")
    h.compile_run_both("clause forms block/match/if/call", """
fn pos(v: Int) -> Bool { return v > 0; }
fn a(x: Int) -> Int requires { x > 0 } { return x; }
fn b(x: Int) -> Int
    ensures match result { 0 => false, _ => true } {
    return x;
}
fn c(x: Int) -> Int
    requires if x > 0 { true } else { false } { return x; }
fn d(x: Int) -> Int requires pos(x) { return x; }
fn main() -> Int {
    println(a(1) + b(2) + c(3) + d(4));
    return 0;
}
""", "10\n")
    h.compile_run_both("generator control flow", """
generator fn g(x: Int) -> Int {
    match x {
        0 => { yield 10; },
        _ => { yield 20; yield 30; }
    };
    if x > 100 { return; }
    yield 40;
}
generator fn strings() -> String { yield "a"; yield "b"; }
generator fn empty() -> Int { println(9); }
fn main() -> Int {
    println(g(1).len());
    println(g(0)[1]);
    println(g(200).len());
    println(strings()[1]);
    println(empty().len());
    return 0;
}
""", "3\n40\n2\nb\n9\n0\n")
    h.compile_run_both("yield variable named from", """
generator fn g() -> Int {
    let from = 7;
    yield from;
    yield from + 1;
}
fn main() -> Int {
    println(g()[0]);
    println(g()[1]);
    return 0;
}
""", "7\n8\n")
    h.compile_run_both("generator in nested blocks", """
generator fn g() -> Int {
    var i = 0;
    while i < 3 {
        if i == 1 { yield 100; } else { yield i; }
        i += 1;
    }
    for j in 0..2 { yield j * 10; }
}
fn main() -> Int {
    let xs = g();
    println(xs.len());
    println(xs[1]);
    println(xs[4]);
    return 0;
}
""", "5\n100\n10\n")
    for name, text in [
        ("yield outside generator",
         "fn main() -> Int { yield 1; return 0; }"),
        ("generator return value",
         "generator fn g() -> Int { yield 1; return 2; }\n"
         "fn main() -> Int { return 0; }"),
        ("generator tail value",
         "generator fn g() -> Int { yield 1; 5 }\n"
         "fn main() -> Int { return 0; }"),
        ("yield wrong type",
         "generator fn g() -> Int { yield \"s\"; }\n"
         "fn main() -> Int { return 0; }"),
        ("contract non-Bool",
         "fn f(x: Int) -> Int requires x { return x; }\n"
         "fn main() -> Int { return 0; }"),
        ("old in requires",
         "fn f(x: Int) -> Int requires old(x) > 0 { return x; }\n"
         "fn main() -> Int { return 0; }"),
        ("old in body",
         "fn f(x: Int) -> Int { return old(x); }\n"
         "fn main() -> Int { return 0; }"),
        ("result parameter conflict",
         "fn f(result: Int) -> Int ensures result > 0"
         " { return result; }\nfn main() -> Int { return 0; }"),
    ]:
        h.compile_reject(name, text)
    # Wave 10 made lazy generators valid.
    h.compile_run_both("lazy generator", """
lazy generator fn g() -> Int { yield 1; }
fn main() -> Int {
    var a = g();
    match a.next() { Some(v) => println(v), None => println(0) };
    return 0;
}
""", "1\n")
    # Wave 9 made actors valid; this was the wave-3
    # subset case, now asserted as a valid program.
    h.compile_run_both("actor", """
actor Counter {
    count: Int,
    fn get(self: &Self) -> Int { return self.count; }
}
fn main() -> Int {
    let (counter, done) = Counter::spawn(4, 0);
    println(counter.get());
    println(counter.stop());
    println(done.join().count);
    return 0;
}
""", "0\ntrue\n0\n")
    h.compile_run_both("cancellation builtin", """
fn main() -> Int {
    let token = cancel_token();
    println(token.is_cancelled());
    return 0;
}
""", "false\n")
    h.compile_run_both("Generator type", """
lazy generator fn g() -> Int { yield 1; }
fn first(gen: Generator<Int>) -> Int { return 0; }
fn main() -> Int { println(first(g())); return 0; }
""", "0\n")


def regression_tests(h):
    for example, expected in [("hello.yev", "Hello, YEV\n"),
                              ("fibonacci.yev", "55\n")]:
        path = ROOT / "examples" / example
        asm = h.tmp / f"{example}.s"
        rc, _, err = run([h.tools["compiler"], path, asm])
        check(f"regression {example}: self compiler builds",
              rc == 0, err.strip()[:200])
        if rc == 0:
            exe = h.tmp / f"{example}.bin"
            run(["cc", "-nostdlib", "-static", asm, "-o", exe])
            rc, out, _ = run([exe])
            check(f"regression {example}: output",
                  out == expected and rc == 0, f"got {out!r} rc {rc}")
    # Outside-developer example through all four tools.
    example = ROOT / "examples/contracts_generators.yev"
    rc, out, err = run([h.tools["parser"], example, "--compact"])
    check("example: parser parses", rc == 0 and
          "(generator-fn squares" in out, err.strip()[:200])
    rc, out, err = run([h.tools["checker"], example])
    check("example: checker accepts", rc == 0, err.strip()[:200])
    exe0 = h.tmp / "example_stage0"
    rc, _, err = run([YEVC, "build", example, "-o", exe0])
    check("example: stage0 builds", rc == 0, err.strip()[:200])
    rc0, out0, _ = run([exe0])
    asm = h.tmp / "example.s"
    rc, _, err = run([h.tools["compiler"], example, asm])
    check("example: self compiler builds", rc == 0,
          err.strip()[:200])
    if rc == 0:
        exe1 = h.tmp / "example_self"
        run(["cc", "-nostdlib", "-static", asm, "-o", exe1])
        rc1, out1, _ = run([exe1])
        check("example: outputs match",
              (out1, rc1) == (out0, rc0) == ("5\n16\n105\n70\n", 0),
              f"self {(out1, rc1)!r} stage0 {(out0, rc0)!r}")
    # Self-host sources still parse and check.
    for tool in ("lexer", "parser", "checker", "compiler"):
        src = ROOT / f"selfhost/{tool}.yev"
        rc, _, err = run([h.tools["parser"], src, "--compact"])
        check(f"regression: parser parses {tool}.yev", rc == 0,
              err.strip()[:200])
        rc, _, err = run([h.tools["checker"], src])
        check(f"regression: checker accepts {tool}.yev", rc == 0,
              err.strip()[:200])


def fixed_point_tests(h):
    if os.environ.get("SKIP_FIXED_POINT") == "1":
        print("fixed point: skipped (SKIP_FIXED_POINT=1)")
        return
    src = ROOT / "selfhost/compiler.yev"
    asm_a = h.tmp / "compiler_a.s"
    rc, _, err = run([h.tools["compiler"], src, asm_a], timeout=300)
    check("fixed point: self compiler compiles its source",
          rc == 0, err.strip()[:200])
    if rc != 0:
        return
    compiler_b = h.tmp / "compiler_b"
    rc, _, err = run(["cc", "-nostdlib", "-static", asm_a,
                      "-o", compiler_b])
    check("fixed point: gen-1 assembly links", rc == 0,
          err.strip()[:200])
    if rc != 0:
        return
    asm_b = h.tmp / "compiler_b.s"
    rc, _, err = run([compiler_b, src, asm_b], timeout=300)
    check("fixed point: gen-2 compiler compiles source",
          rc == 0, err.strip()[:200])
    if rc != 0:
        return
    a_bytes = asm_a.read_bytes()
    b_bytes = asm_b.read_bytes()
    check(f"fixed point: assembly byte-identical "
          f"({len(a_bytes)} bytes)", a_bytes == b_bytes)
    # Gen-2 compiler handles the new slice.
    path = h.src("""
generator fn squares(n: Int) -> Int requires n >= 0
    ensures result.len() == n {
    var i = 0;
    while i < n { yield i * i; i += 1; }
}
fn main() -> Int {
    println(squares(4)[3]);
    return 0;
}
""")
    asm = h.tmp / "gen2_probe.s"
    rc, _, err = run([compiler_b, path, asm])
    check("fixed point: gen-2 compiles contracts/generator",
          rc == 0, err.strip()[:200])
    if rc == 0:
        exe = h.tmp / "gen2_probe"
        run(["cc", "-nostdlib", "-static", asm, "-o", exe])
        rc, out, _ = run([exe])
        check("fixed point: gen-2 program output",
              out == "9\n" and rc == 0, f"got {out!r} rc {rc}")


def main():
    if not YEVC.exists():
        print(f"Stage 0 binary not found: {YEVC} "
              "(build it or set YEVC)")
        return 1
    with tempfile.TemporaryDirectory(prefix="selfhost3_") as tmp:
        h = Harness(tmp)
        parser_tests(h)
        checker_tests(h)
        compiler_tests(h)
        regression_tests(h)
        fixed_point_tests(h)
    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:")
        for name in FAILURES:
            print(f"  - {name}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
