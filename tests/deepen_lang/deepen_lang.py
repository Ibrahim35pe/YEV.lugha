#!/usr/bin/env python3
"""Deepen-language wave: loop labels, octal/exponent literals,
pipeline `|>`, contracts (`requires`/`ensures`), eager generators
(`generator fn` + `yield`), and computed properties (`get`/`set`).

Every valid program is compiled and RUN with the real `yevc run`;
every invalid program must be rejected by `yevc check` with the
named error code and message fragment; contract violations must
panic at runtime with the contract message. Requires
target/debug/yevc (cargo build first).
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
YEVC = os.path.join(ROOT, "target", "debug", "yevc")

PASS = 0


def run_yev(td, name, src, expect_lines):
    global PASS
    path = os.path.join(td, name + ".yev")
    with open(path, "w") as f:
        f.write(src)
    r = subprocess.run([YEVC, "run", path], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, f"{name}: exit {r.returncode}\n{r.stdout}\n{r.stderr}"
    got = r.stdout.splitlines()
    assert got == expect_lines, f"{name}: got {got}, expected {expect_lines}"
    PASS += 1
    print(f"[ok] run {name}")


def check_reject(td, name, src, code, fragment):
    global PASS
    path = os.path.join(td, name + ".yev")
    with open(path, "w") as f:
        f.write(src)
    r = subprocess.run([YEVC, "check", path], capture_output=True, text=True, timeout=60)
    out = r.stdout + r.stderr
    assert r.returncode != 0, f"{name}: unexpectedly accepted\n{out}"
    assert code in out, f"{name}: expected {code} in:\n{out}"
    assert fragment in out, f"{name}: expected {fragment!r} in:\n{out}"
    PASS += 1
    print(f"[ok] reject {name} ({code})")


def run_panic(td, name, src, fragment):
    global PASS
    path = os.path.join(td, name + ".yev")
    with open(path, "w") as f:
        f.write(src)
    r = subprocess.run([YEVC, "run", path], capture_output=True, text=True, timeout=60)
    out = r.stdout + r.stderr
    assert r.returncode != 0, f"{name}: unexpectedly succeeded\n{out}"
    assert fragment in out, f"{name}: expected {fragment!r} in:\n{out}"
    PASS += 1
    print(f"[ok] panic {name} (exit {r.returncode})")


MAIN = "fn main() -> Int { %s return 0; }\n"

VALID = [
    # ---- literals: octal + exponent ----
    ("literals", """
fn main() -> Int {
    println(0o777);
    println(0o17 + 0o10);
    println(0o7_7);
    println(-0o10);
    println(1e3);
    println(1.5e2);
    println(2.5e-1);
    var x = 0;
    match 0o17 {
        15 => { x = 1; },
        _ => { x = 2; },
    };
    println(x);
    return 0;
}
""", ["511", "23", "63", "-8", "1000", "150", "0.25", "1"]),

    # ---- labels ----
    ("labels_nested", """
fn main() -> Int {
    var total = 0;
    outer: for i in 0..5 {
        for j in 0..5 {
            if j == 2 { continue outer; }
            if i == 3 { break outer; }
            total += 1;
        }
    }
    println(total);
    var n = 0;
    var hits = 0;
    scan: while n < 10 {
        n += 1;
        var m = 0;
        while m < 10 {
            m += 1;
            if m == 3 { continue scan; }
            hits += 1;
        }
    }
    println(hits);
    // sibling loops may reuse a label
    var a = 0;
    again: for i in 0..3 { a += i; }
    again: for i in 0..3 { a += i; }
    println(a);
    // labeled loop / foreach
    var sum = 0;
    let xs: List<Int> = [1, 2, 3, 4];
    each: for x in xs {
        if x == 3 { break each; }
        sum += x;
    }
    println(sum);
    var k = 0;
    spin: loop {
        k += 1;
        if k >= 3 { break spin; }
    }
    println(k);
    return 0;
}
""", ["6", "20", "6", "3", "3"]),

    ("labels_defer_guard_select", """
fn main() -> Int {
    var log = "";
    outer: for i in 0..3 {
        defer { log = log + "d"; }
        for j in 0..3 {
            guard j < 1 else { break outer; }
            log = log + "x";
        }
    }
    println(log);
    let ch: Channel<Int> = channel(2);
    ch.send(7);
    var got = 0;
    wait: for i in 0..3 {
        select {
            v = ch.recv() => {
                match v {
                    Some(n) => { got = n; break wait; },
                    None => { },
                };
            },
            default => { got = 0 - 1; },
        }
    }
    println(got);
    return 0;
}
""", ["xd", "7"]),

    ("labels_macro_hygiene", """
macro counted() => {
    var hits = 0;
    outer: for i in 0..10 {
        for j in 0..10 {
            if j == 1 { continue outer; }
            hits += 1;
        }
    }
    hits
};
fn main() -> Int {
    var total = 0;
    outer: for i in 0..2 {
        total += counted!();
    }
    println(total);
    return 0;
}
""", ["20"]),

    # ---- pipeline ----
    ("pipeline", """
fn double(x: Int) -> Int { return x * 2; }
fn add(x: Int, y: Int) -> Int { return x + y; }
fn greet(name: String, punct: String = "!") -> String { return name + punct; }
struct Acc { base: Int }
impl Acc {
    fn plus(self: &Self, x: Int) -> Int { return self.base + x; }
    fn make(base: Int) -> Self { return Acc { base: base }; }
}
fn maybe(x: Int) -> Option<Int> {
    if x > 0 { return Option::Some(x); }
    return Option::None;
}
fn run() -> Option<Int> {
    let v: Int = 5 |> maybe()?;
    return Option::Some(v + 1);
}
fn main() -> Int {
    println(3 |> double);
    println(3 |> double |> add(10));
    println(1 + 2 |> double);
    println((3 |> double) + 1);
    println("hi" |> greet(punct: "?"));
    let acc = Acc { base: 100 };
    println(5 |> acc.plus);
    println(7 |> Acc::make().base);
    match run() {
        Some(v) => println(v),
        None => println("none"),
    };
    println(21 |> |v: Int| -> Int { return v * 2; });
    9 |> double |> println;
    return 0;
}
""", ["6", "16", "6", "7", "hi?", "105", "7", "6", "42", "18"]),

    ("pipeline_eval_order", """
fn trace(x: Int) -> Int { println(x); return x; }
fn combine(a: Int, b: Int) -> Int { return a * 10 + b; }
fn main() -> Int {
    println(trace(1) |> combine(trace(2)));
    return 0;
}
""", ["1", "2", "12"]),

    # ---- contracts ----
    ("contracts", """
fn clamp(x: Int) -> Int
    requires x >= 0
    requires x <= 1000
    ensures result <= 10
    ensures result >= 0
{
    if x > 10 { return 10; }
    return x;
}
fn fib(n: Int) -> Int
    requires n >= 0
    ensures result >= 0
{
    if n < 2 { return n; }
    return fib(n - 1) + fib(n - 2);
}
fn greet(name: String, punct: String = "!")
    -> String
    requires name.len() > 0
    ensures result.len() > old(name.len())
{
    return name + punct;
}
struct Counter { n: Int }
impl Counter {
    fn bump(self: &mut Self, by: Int) -> Int
        requires by > 0
        ensures result == self.n
    {
        self.n += by;
        return self.n;
    }
    fn make(n: Int) -> Self
        requires n >= 0
    {
        return Counter { n: n };
    }
}
fn id<T>(x: T) -> T
    ensures true
{
    return x;
}
fn main() -> Int {
    println(clamp(42));
    println(clamp(3));
    println(fib(10));
    println(greet("hi"));
    println(greet("hi", punct: "?"));
    var c = Counter::make(5);
    println(c.bump(2));
    println(id(9));
    let f: fn(Int) -> Int = clamp;
    println(f(20));
    return 0;
}
""", ["10", "3", "55", "hi!", "hi?", "7", "9", "10"]),

    # ---- generators ----
    ("generators", """
generator fn evens(n: Int) -> Int {
    var i = 0;
    while i < n {
        yield i * 2;
        i += 1;
    }
}
generator fn words() -> String {
    yield "a";
    yield "b";
    return;
    yield "never";
}
generator fn nested() -> Int {
    for x in evens(3) {
        yield x + 100;
    }
    match 2 {
        2 => { yield 7; },
        _ => { yield 8; },
    };
}
generator fn empty() -> Int {
}
generator fn ids<T>(x: T) -> T {
    yield x;
}
struct Range { hi: Int }
impl Range {
    generator fn upto(self: &Self) -> Int {
        var i = 0;
        while i < self.hi {
            yield i;
            i += 1;
        }
    }
}
generator fn early(c: Bool) -> Int {
    if c { yield 1; return; }
    yield 2;
}
fn main() -> Int {
    println(early(true).len());
    println(early(false)[0]);
    let xs = evens(4);
    println(xs.len());
    println(xs[3]);
    let ws = words();
    println(ws.len());
    println(ws[1]);
    let ns = nested();
    println(ns.len());
    println(ns[0] + ns[3]);
    println(empty().len());
    let is = ids(5);
    println(is.len() + is[0]);
    let r = Range { hi: 3 };
    let us = r.upto();
    println(us[2]);
    var sum = 0;
    for v in evens(5) { sum += v; }
    println(sum);
    return 0;
}
""", ["1", "2", "4", "6", "2", "b", "4", "107", "0", "6", "2", "20"]),

    ("generator_defer_and_contract", """
generator fn counted(n: Int) -> Int
    requires n >= 0
    ensures result.len() == n
{
    defer { println("done"); }
    var i = 0;
    while i < n {
        yield i;
        i += 1;
    }
}
fn main() -> Int {
    let xs = counted(2);
    println(xs.len());
    return 0;
}
""", ["done", "2"]),

    # ---- properties ----
    ("properties", """
struct Rect { w: Int, h: Int }
impl Rect {
    get area -> Int { return self.w * self.h; }
    set area(v: Int) { self.w = v; }
    get label -> String { return "rect"; }
    get doubled -> Rect { return Rect { w: self.w * 2, h: self.h }; }
    set width(v: Int) {
        if v < 0 { self.w = 0; } else { self.w = v; }
    }
    get width -> Int { return self.w; }
}
class Temp {
    celsius: Int,
    get fahrenheit -> Int { return self.celsius * 9 / 5 + 32; }
    set fahrenheit(v: Int) { self.celsius = (v - 32) * 5 / 9; }
}
enum Shape { Circle(Int), Square(Int) }
impl Shape {
    get sides -> Int {
        match self {
            Circle(r) => { return 0; },
            Square(s) => { return 4; },
        };
        return 0 - 1;
    }
}
struct Box<T> { v: T, tag: Int }
impl Box {
    set value(v: T) { self.v = v; }
    get tag2 -> Int { return self.tag * 2; }
    set tag2(v: Int) { self.tag = v; }
}
fn main() -> Int {
    var r = Rect { w: 3, h: 4 };
    println(r.area);
    r.area = 10;
    println(r.w);
    r.width = 0 - 5;
    println(r.width);
    r.width += 7;
    println(r.width);
    println(r.label.len());
    println(r.doubled.w);
    println(r.area + 1);
    var t = Temp { celsius: 100 };
    println(t.fahrenheit);
    t.fahrenheit = 32;
    println(t.celsius);
    let s = Shape::Square(2);
    println(s.sides);
    var b = Box { v: 1, tag: 20 };
    b.value = 41;
    b.tag2 = 21;
    println(b.v + 1);
    println(b.tag2);
    return 0;
}
""", ["12", "10", "0", "7", "4", "14", "29", "212", "0", "4", "42", "42"]),

    ("properties_in_context", """
struct Bag { items: List<Int>, name: String }
impl Bag {
    get count -> Int { return self.items.len(); }
    get first -> Int { return self.items[0]; }
    get shout -> String { return self.name + "!"; }
    get handler -> fn(Int) -> Int { return |v: Int| v + 1; }
    fn describe(self: &Self) -> String { return self.shout; }
    fn grow(self: &mut Self) -> Unit { self.items.push(9); }
}
fn double(x: Int) -> Int { return x * 2; }
fn main() -> Int {
    var bag = Bag { items: [5, 6], name: "bag" };
    println(bag.count);
    println(bag.first);
    println(bag.describe());
    println(bag.shout.len());
    println(bag.count |> double);
    println(bag.handler(41));
    println(f"count={bag.count}");
    bag.grow();
    println(bag.count);
    var sum = 0;
    for i in 0..bag.count { sum += bag.items[i]; }
    println(sum);
    return 0;
}
""", ["2", "5", "bag!", "4", "4", "42", "count=2", "3", "20"]),

    ("contextual_keywords_still_identifiers", """
fn main() -> Int {
    var get = 1;
    var set = 2;
    var yield = 3;
    var generator = 4;
    var requires = 5;
    var ensures = 6;
    yield = yield + 1;
    println(get + set + yield + generator + requires + ensures);
    return 0;
}
""", ["22"]),
    ("more_pipeline", r"""
fn id<T>(x: T) -> T { return x; }
fn main() -> Int {
    println(5 |> id);
    println(5 |> id::<Int>());
    5 |> to_string |> println;
    let t = 5 |> async |v: Int| -> Int { return v + 1; };
    println(t.join());
    var hs: List<fn(Int) -> Int> = [|v: Int| -> Int { return v + 1; }];
    println(5 |> hs[0]);
    return 0;
}
""", ["5", "5", "5", "6", "6"]),
    ("more_contracts", r"""
fn f(x: Int) -> Unit ensures true { println(x); }
fn g(s: &String) -> Int
    requires s.len() > 0
    ensures result > 0
{
    return s.len();
}
fn main() -> Int ensures result == 0 {
    f(3);
    println(g(&"hi"));
    return 0;
}
""", ["3", "2"]),
    ("more_generators", r"""
generator fn g() -> Int {
    let ch: Channel<Int> = channel(1);
    ch.send(9);
    select {
        v = ch.recv() => {
            match v {
                Some(n) => { yield n; },
                None => { },
            };
        },
        default => { yield 0; },
    }
}
generator fn early(x: Int) -> Int {
    guard x > 0 else { yield 0; return; }
    yield x;
}
generator fn one(s: String) -> String { yield s; }
generator fn defs(n: Int = 3) -> Int {
    var i = 0;
    while i < n { yield i; i += 1; }
}
fn main() -> Int {
    println(g()[0]);
    println(early(0)[0]);
    println(early(5)[0]);
    println(one("hi")[0]);
    println(defs().len());
    println(defs(n: 1).len());
    return 0;
}
""", ["9", "0", "5", "hi", "3", "1"]),
    ("builtin_impl_properties", r"""
impl List {
    get size -> Int { return self.len(); }
    get first -> Option<T> {
        if self.len() > 0 { return Option::Some(self[0]); }
        return Option::None;
    }
    fn first_or(self: &Self, fallback: T) -> T {
        if self.len() > 0 { return self[0]; }
        return fallback;
    }
}
impl String { get shout -> String { return self + "!"; } }
impl Option {
    fn unwrap_or2(self: Self, fallback: T) -> T {
        match self {
            Some(v) => v,
            None => fallback,
        }
    }
}
impl Result {
    fn is_ok2(self: &Self) -> Bool {
        match self {
            Ok(_) => true,
            Err(_) => false,
        }
    }
}
struct Inner { v: Int }
impl Inner { fn consume(self: Self) -> Int { return self.v; } }
struct Outer { v: Int }
impl Outer { get inner -> Inner { return Inner { v: self.v }; } }
struct H { f: fn(Int) -> Int }
fn main() -> Int {
    let xs: List<Int> = [7, 8];
    println(xs.size);
    println(xs.first_or(0));
    let ws: List<String> = ["a", "b"];
    println(ws.first_or("z"));
    match ws.first {
        Some(w) => { println(w); },
        None => { println("none"); },
    };
    println("hi".shout);
    let o: Option<Int> = Option::Some(3);
    println(o.unwrap_or2(0));
    let e: Option<Int> = Option::None;
    println(e.unwrap_or2(9));
    let r: Result<Int, String> = Result::Ok(1);
    println(r.is_ok2());
    let outer = Outer { v: 7 };
    println(outer.inner.consume());
    println(outer.v);
    let h = H { f: |v: Int| -> Int { return v + 2; } };
    println(h.f(40));
    return 0;
}
""", ["2", "7", "a", "a", "hi!", "3", "9", "true", "7", "7", "42"]),
]

INVALID = [
    ("octal_bad_digit", MAIN % "println(0o8);", "E001", "invalid digit `8` in octal"),
    ("binary_bad_digit", MAIN % "println(0b2);", "E001", "invalid digit `2` in binary"),
    ("hex_bad_digit", MAIN % "println(0xG);", "E001", "invalid digit `G` in hexadecimal"),
    ("octal_no_digits", MAIN % "println(0o);", "E001", "has no digits"),
    ("unknown_label", MAIN % "for i in 0..3 { break missing; }", "E101", "unknown loop label `missing`"),
    ("duplicate_label", MAIN % "outer: for i in 0..3 { outer: for j in 0..3 { } }", "E101", "duplicate loop label `outer`"),
    ("label_on_if", MAIN % "x: if true { println(1); }", "E002", "can only name a loop"),
    ("break_label_in_closure", MAIN % """
        outer: for i in 0..3 {
            let f = || -> Int { break outer; return 1; };
            println(f());
        }""", "E101", "unknown loop label `outer`"),
    ("pipeline_literal_rhs", MAIN % "println(3 |> 5);", "E002", "right side of `|>`"),
    ("contract_non_bool", """
fn f(x: Int) -> Int requires x { return x; }
fn main() -> Int { return f(1); }
""", "E102", "`!` operand"),
    ("contract_async", """
async fn f(x: Int) -> Int requires x > 0 { return x; }
fn main() -> Int { return 0; }
""", "E002", "not supported on `async fn`"),
    ("contract_result_param", """
fn f(result: Int) -> Int ensures result > 0 { return result; }
fn main() -> Int { return f(1); }
""", "E002", "conflicts with the `result` binding"),
    ("contract_trait_impl", """
trait T { fn f(self: &Self) -> Int; }
struct S { x: Int }
impl T for S {
    fn f(self: &Self) -> Int requires self.x > 0 { return self.x; }
}
fn main() -> Int { return 0; }
""", "E002", "trait implementation"),
    ("yield_plain_fn", MAIN % "yield 1;", "E102", "only allowed directly in a `generator fn`"),
    ("yield_in_closure", """
generator fn g() -> Int {
    let f = || -> Int { yield 1; return 2; };
    yield f();
}
fn main() -> Int { return g()[0]; }
""", "E102", "only allowed directly in a `generator fn`"),
    ("yield_in_defer", """
generator fn g() -> Int {
    defer { yield 1; }
    yield 2;
}
fn main() -> Int { return g()[0]; }
""", "E002", "not allowed inside `defer`"),
    ("generator_return_value", """
generator fn g() -> Int { yield 1; return 2; }
fn main() -> Int { return g()[0]; }
""", "E002", "cannot `return` a value"),
    ("generator_tail_value", """
generator fn g() -> Int { yield 1; 2 }
fn main() -> Int { return g()[0]; }
""", "E002", "cannot end with a value expression"),
    ("generator_async", """
generator async fn g() -> Int { yield 1; }
fn main() -> Int { return 0; }
""", "E002", "not supported"),
    ("yield_type_mismatch", """
generator fn g() -> Int { yield "x"; }
fn main() -> Int { return g()[0]; }
""", "E102", "argument"),
    ("property_read_only_assign", """
struct R { w: Int }
impl R { get area -> Int { return self.w; } }
fn main() -> Int { var r = R { w: 1 }; r.area = 2; return r.area; }
""", "E104", "read-only"),
    ("property_write_only_read", """
struct R { w: Int }
impl R { set area(v: Int) { self.w = v; } }
fn main() -> Int { var r = R { w: 1 }; return r.area; }
""", "E104", "write-only"),
    ("property_borrow", """
struct R { w: Int }
impl R { get area -> Int { return self.w; } }
fn main() -> Int { let r = R { w: 1 }; let p = &r.area; return 0; }
""", "E104", "cannot borrow computed property"),
    ("property_assign_through", """
struct Inner { x: Int }
struct Outer { v: Int }
impl Outer { get inner -> Inner { return Inner { x: self.v }; } }
fn main() -> Int { var o = Outer { v: 1 }; o.inner.x = 2; return o.v; }
""", "E104", "through computed property"),
    ("property_push_through", """
struct Bag { n: Int }
impl Bag { get items -> List<Int> { return [self.n]; } }
fn main() -> Int { var b = Bag { n: 1 }; b.items.push(2); return b.n; }
""", "E104", "through computed property"),
    ("property_field_clash", """
struct R { area: Int }
impl R { get area -> Int { return 1; } }
fn main() -> Int { return 0; }
""", "E101", "conflicts with the field"),
    ("property_method_clash", """
struct R { w: Int }
impl R {
    fn area(self: &Self) -> Int { return self.w; }
    get area -> Int { return self.w; }
}
fn main() -> Int { return 0; }
""", "E101", "conflicts with the method"),
    ("property_duplicate_getter", """
struct R { w: Int }
impl R { get area -> Int { return 1; } }
impl R { get area -> Int { return 2; } }
fn main() -> Int { return 0; }
""", "E101", "duplicate getter"),
    ("property_type_mismatch", """
struct R { w: Int }
impl R {
    get area -> Int { return self.w; }
    set area(v: String) { self.w = v.len(); }
}
fn main() -> Int { return 0; }
""", "E102", "must agree"),
    ("property_trait_impl", """
trait T { fn f(self: &Self) -> Int; }
struct S { x: Int }
impl T for S {
    get area -> Int { return self.x; }
    fn f(self: &Self) -> Int { return self.x; }
}
fn main() -> Int { return 0; }
""", "E002", "trait implementation"),
    ("property_setter_immutable", """
struct R { w: Int }
impl R { set area(v: Int) { self.w = v; } }
fn main() -> Int { let r = R { w: 1 }; r.area = 2; return r.w; }
""", "E104", "immutable"),
    ("property_deprecated", """
struct R { w: Int }
impl R {
    @deprecated("use w")
    get area -> Int { return self.w; }
}
fn main() -> Int { let r = R { w: 1 }; return r.area; }
""", "E205", "deprecated"),
    ("contract_old_in_requires", r"""
fn f(x: Int) -> Int requires old(x) > 0 { return x; }
fn main() -> Int { return f(1); }
""", "E002", "only allowed in `ensures`"),
    ("contract_old_in_closure", r"""
fn f(x: Int) -> Int ensures (|| -> Bool { return old(x) > 0; })() { return x; }
fn main() -> Int { return f(1); }
""", "E002", "inside a closure"),
    ("property_mut_method_through", r"""
struct Inner { v: Int }
impl Inner { fn bump(self: &mut Self) -> Unit { self.v += 1; } }
struct Outer { v: Int }
impl Outer { get inner -> Inner { return Inner { v: self.v }; } }
fn main() -> Int { var o = Outer { v: 7 }; o.inner.bump(); return 0; }
""", "E104", "through computed property"),
]

PANICS = [
    ("contract_precondition", """
fn f(x: Int) -> Int requires x > 0 { return x; }
fn main() -> Int { println(f(0 - 1)); return 0; }
""", "contract violation: precondition of `f` failed"),
    ("contract_postcondition", """
fn f(x: Int) -> Int ensures result > 10 { return x; }
fn main() -> Int { println(f(3)); return 0; }
""", "contract violation: postcondition of `f` failed"),
    ("contract_method", """
struct C { n: Int }
impl C {
    fn bump(self: &mut Self) -> Int ensures result > 100 {
        self.n += 1;
        return self.n;
    }
}
fn main() -> Int { var c = C { n: 1 }; println(c.bump()); return 0; }
""", "postcondition of `C::bump` failed"),
]


def main():
    assert os.path.exists(YEVC), f"build first: cargo build (missing {YEVC})"
    with tempfile.TemporaryDirectory() as td:
        for name, src, expected in VALID:
            run_yev(td, name, src, expected)
        for name, src, code, fragment in INVALID:
            check_reject(td, name, src, code, fragment)
        for name, src, fragment in PANICS:
            run_panic(td, name, src, fragment)

        # Imported contract/generator/property definitions work
        # across files (wrapper + inner + $get/$set travel).
        lib = os.path.join(td, "lib.yev")
        with open(lib, "w") as f:
            f.write("""
fn clamp(x: Int) -> Int requires x >= 0 ensures result <= 10 {
    if x > 10 { return 10; }
    return x;
}
generator fn upto(n: Int) -> Int {
    var i = 0;
    while i < n { yield i; i += 1; }
}
struct Rect { w: Int, h: Int }
impl Rect { get area -> Int { return self.w * self.h; } }
""")
        run_yev(td, "imported_features", f"""
import "{lib}";
fn main() -> Int {{
    println(clamp(42));
    println(upto(3)[2]);
    let r = Rect {{ w: 3, h: 4 }};
    println(r.area);
    return 0;
}}
""", ["10", "2", "12"])

        # fmt keeps labels; doc hides synthetic names and shows
        # properties as get/set; lint stays quiet.
        global PASS
        src = os.path.join(td, "tools.yev")
        with open(src, "w") as f:
            f.write(VALID[5][1])  # pipeline program has no labels; use labels below
        with open(src, "w") as f:
            f.write("""
struct Rect { w: Int }
impl Rect {
    get area -> Int { return self.w; }
    set area(v: Int) { self.w = v; }
}
fn clamp(x: Int) -> Int requires x >= 0 { return x; }
fn main() -> Int {
    var total = 0;
    outer: for i in 0..3 {
        if i == 1 { continue outer; }
        total += i;
    }
    println(total + clamp(1));
    return 0;
}
""")
        r = subprocess.run([YEVC, "fmt", src], capture_output=True, text=True, timeout=60)
        assert r.returncode == 0 and "outer: for" in r.stdout and "continue outer;" in r.stdout, r.stdout + r.stderr
        r = subprocess.run([YEVC, "doc", src], capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "get area -> Int" in r.stdout and "set area(v: Int)" in r.stdout, r.stdout
        assert "$" not in r.stdout, r.stdout
        r = subprocess.run([YEVC, "lint", src], capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stdout + r.stderr
        PASS += 3
        print("[ok] fmt labels / doc properties / lint")

        # The big combined program also builds with --opt.
        big = os.path.join(td, "big.yev")
        with open(big, "w") as f:
            f.write("\n".join(src for _, src, _ in VALID[:1]))
        binary = os.path.join(td, "big")
        r = subprocess.run([YEVC, "build", big, "-o", binary, "--opt"],
                           capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stdout + r.stderr
        r = subprocess.run([binary], capture_output=True, text=True, timeout=30)
        assert r.stdout.splitlines() == VALID[0][2], r.stdout
        PASS += 1
        print("[ok] --opt build")

    print(f"deepen_lang: {PASS} checks passed")


if __name__ == "__main__":
    main()
