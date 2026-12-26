#!/usr/bin/env python3
"""Language-deepening wave: lazy generators (`lazy generator fn` +
`Generator<T>` iterator protocol + `yield from`), actors with typed
mailboxes (`actor Name { ... }`), and cooperative cancellation
(`CancelToken`, cancellable channel/sleep/spawn).

Every valid program is compiled and RUN with the real `yevc run`
(native code, real threads); every invalid program must be rejected
by `yevc check` with the named error code and message fragment;
ask-after-stop must panic at runtime. Each run has a timeout, so a
hang (the failure mode these features must not have) fails the
test instead of blocking it. Requires target/debug/yevc
(cargo build first).
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
YEVC = os.path.join(ROOT, "target", "debug", "yevc")

PASS = 0
TIMEOUT = 30


def run_yev(td, name, src, expect_lines):
    global PASS
    path = os.path.join(td, name + ".yev")
    with open(path, "w") as f:
        f.write(src)
    r = subprocess.run([YEVC, "run", path], capture_output=True, text=True, timeout=TIMEOUT)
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
    r = subprocess.run([YEVC, "check", path], capture_output=True, text=True, timeout=TIMEOUT)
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
    r = subprocess.run([YEVC, "run", path], capture_output=True, text=True, timeout=TIMEOUT)
    out = r.stdout + r.stderr
    assert r.returncode != 0, f"{name}: unexpectedly succeeded\n{out}"
    assert fragment in out, f"{name}: expected {fragment!r} in:\n{out}"
    PASS += 1
    print(f"[ok] panic {name} (exit {r.returncode})")


NATURALS = """
lazy generator fn naturals() -> Int {
    var i = 0;
    loop { yield i; i += 1; }
}
"""

COUNTED = """
lazy generator fn counted(limit: Int, done: Channel<Int>) -> Int {
    defer { done.send(1); }
    var i = 0;
    loop {
        if i >= limit { return; }
        yield i;
        i += 1;
    }
}
"""

VALID = [
    # ---- lazy generators: infinite + take/next/close ----
    ("lazy_infinite_take", NATURALS + """
fn main() -> Int {
    let first5 = naturals().take(5);
    println(first5.len());
    println(first5[0]);
    println(first5[4]);
    var g = naturals();
    match g.next() { Some(v) => println(v), None => println(0 - 1) };
    match g.next() { Some(v) => println(v), None => println(0 - 1) };
    println(g.is_closed());
    println(g.close());
    println(g.close());
    println(g.is_closed());
    match g.next() { Some(v) => println(v), None => println(0 - 1) };
    return 0;
}
""", ["5", "0", "4", "0", "1", "false", "true", "false", "true", "-1"]),

    ("lazy_finite_collect_exhaustion", """
lazy generator fn three() -> Int { yield 10; yield 20; yield 30; }
lazy generator fn empty() -> Int { return; }
fn main() -> Int {
    let all = three().collect();
    println(all.len());
    println(all[2]);
    var g = three();
    var sum = 0;
    loop {
        match g.next() {
            Some(v) => { sum += v; },
            None => { break; }
        };
    }
    println(sum);
    match g.next() { Some(v) => println(v), None => println(0 - 1) };
    println(g.close());
    println(g.is_closed());
    println(empty().collect().len());
    var e = empty();
    match e.next() { Some(v) => println(v), None => println(0 - 2) };
    return 0;
}
""", ["3", "30", "60", "-1", "false", "true", "0", "-2"]),

    ("lazy_foreach_break_cleanup", COUNTED + """
fn main() -> Int {
    let done: Channel<Int> = channel(8);
    for x in counted(1000000, done) {
        if x >= 2 { break; }
        println(x);
    }
    // Producer cleanup defer already ran: break closed + joined it.
    println(done.len());
    for x in counted(3, done) { println(x); }
    println(done.len());
    return 0;
}
""", ["0", "1", "1", "0", "1", "2", "2"]),

    ("lazy_drop_and_reassign_cleanup", COUNTED + """
fn main() -> Int {
    let done: Channel<Int> = channel(8);
    if true {
        var g = counted(1000000, done);
        match g.next() { Some(v) => println(v), None => println(0 - 1) };
    }
    println(done.len());
    var g2 = counted(1000000, done);
    g2 = counted(2, done);
    println(done.len());
    println(g2.collect().len());
    println(done.len());
    println(counted(1000000, done).take(0).len());
    println(done.len());
    return 0;
}
""", ["0", "1", "2", "2", "3", "0", "4"]),

    ("lazy_return_and_try_cleanup", COUNTED + """
fn early(done: Channel<Int>) -> Int {
    for x in counted(1000000, done) {
        if x == 1 { return x; }
    }
    return 0 - 1;
}
fn fail_at(x: Int) -> Result<Int, String> {
    if x == 2 { return Result::Err("stop"); }
    return Result::Ok(x);
}
fn try_exit(done: Channel<Int>) -> Result<Int, String> {
    for x in counted(1000000, done) {
        let v = fail_at(x)?;
        println(v);
    }
    return Result::Ok(0);
}
fn main() -> Int {
    let done: Channel<Int> = channel(8);
    println(early(done));
    println(done.len());
    match try_exit(done) {
        Ok(v) => println(v),
        Err(e) => println(e)
    };
    println(done.len());
    return 0;
}
""", ["1", "1", "0", "1", "stop", "2"]),

    ("lazy_labeled_break_cleanup", COUNTED + """
fn main() -> Int {
    let done: Channel<Int> = channel(8);
    var rounds = 0;
    outer: while rounds < 3 {
        rounds += 1;
        for x in counted(1000000, done) {
            if x == 1 { break outer; }
        }
    }
    println(rounds);
    println(done.len());
    return 0;
}
""", ["1", "1"]),

    ("lazy_yield_from_composition", COUNTED + """
lazy generator fn delegated(done: Channel<Int>) -> Int {
    yield from counted(3, done);
    yield 99;
}
lazy generator fn mapped() -> Int {
    var i = 0;
    loop { yield i * i; i += 1; }
}
lazy generator fn filtered() -> Int {
    for v in mapped() {
        if v > 20 { return; }
        if v % 2 == 0 { yield v; }
    }
}
fn main() -> Int {
    let done: Channel<Int> = channel(8);
    let d = delegated(done).collect();
    println(d.len());
    println(d[3]);
    println(done.len());
    let f = filtered().collect();
    println(f.len());
    println(f[0]);
    println(f[2]);
    return 0;
}
""", ["4", "99", "1", "3", "0", "16"]),

    ("lazy_string_generic_method_default", """
lazy generator fn words() -> String { yield "a"; yield "bb"; }
lazy generator fn ids<T>(a: T, b: T) -> T { yield a; yield b; }
struct Box2 { base: Int }
impl Box2 {
    lazy generator fn seq(self: Self) -> Int {
        yield self.base;
        yield self.base + 1;
    }
}
lazy generator fn from_default(start: Int = 10) -> Int {
    yield start;
    yield start + 1;
}
fn main() -> Int {
    for w in words() { println(w); }
    println(ids("x", "y").collect()[1]);
    println(ids(3, 4).take(1)[0]);
    let b = Box2 { base: 40 };
    println(b.seq().collect()[1]);
    println(from_default().collect()[0]);
    println(from_default(5).collect()[1]);
    return 0;
}
""", ["a", "bb", "y", "3", "41", "10", "6"]),

    ("lazy_borrowed_drive_and_impl", NATURALS + """
impl Generator {
    fn first_or(self: &mut Self, fallback: T) -> T {
        match self.next() {
            Some(v) => { return v; },
            None => { return fallback; }
        };
    }
}
fn drive(g: &mut Generator<Int>) -> Int {
    match g.next() {
        Some(v) => { return v; },
        None => { return 0 - 1; }
    };
}
fn main() -> Int {
    var g = naturals();
    println(drive(&mut g));
    println(g.first_or(0 - 9));
    println(g.close());
    return 0;
}
""", ["0", "1", "true"]),

    ("eager_generator_preserved", """
generator fn eager() -> Int { yield 1; yield 2; }
fn main() -> Int {
    let xs = eager();
    println(xs.len());
    println(xs[1]);
    var lazy = 41;
    var actor = 1;
    println(lazy + actor);
    return 0;
}
""", ["2", "2", "42"]),

    # ---- actors ----
    ("actor_counter_tell_ask", """
actor Counter {
    count: Int,
    fn inc(self: &mut Self, by: Int) -> Unit { self.count += by; }
    fn get(self: &Self) -> Int { return self.count; }
    fn next_id(self: &mut Self) -> Int {
        self.count += 1;
        return self.count;
    }
}
fn main() -> Int {
    let (counter, done) = Counter::spawn(16, 0);
    println(counter.inc(2));
    println(counter.inc(3));
    println(counter.get());
    println(counter.next_id());
    println(counter.mailbox_capacity());
    println(counter.is_stopped());
    println(counter.stop());
    println(counter.stop());
    println(counter.is_stopped());
    println(counter.inc(100));
    let state = done.join();
    println(state.count);
    return 0;
}
""", ["true", "true", "5", "6", "16", "false", "true", "false",
      "true", "false", "6"]),

    ("actor_graceful_drain", """
actor Acc {
    total: Int,
    fn add(self: &mut Self, v: Int) -> Unit { self.total += v; }
    fn get(self: &Self) -> Int { return self.total; }
}
fn main() -> Int {
    let (acc, done) = Acc::spawn(128, 0);
    var i = 0;
    while i < 100 { acc.add(1); i += 1; }
    // Ask queued before stop is still answered; stop drains.
    println(acc.stop());
    let state = done.join();
    println(state.total);
    return 0;
}
""", ["true", "100"]),

    ("actor_multi_producer", """
actor Acc {
    total: Int,
    fn add(self: &mut Self, v: Int) -> Unit { self.total += v; }
    fn get(self: &Self) -> Int { return self.total; }
    fn twice(self: &Self) -> Int { return self.get() * 2; }
}
fn main() -> Int {
    let (acc, done) = Acc::spawn(4, 0);
    var tasks: List<Task<Unit>> = [];
    var i = 0;
    while i < 4 {
        let copy = acc;
        tasks.push(spawn(|| -> Unit {
            var j = 0;
            while j < 250 { copy.add(1); j += 1; }
            return;
        }));
        i += 1;
    }
    while tasks.len() > 0 {
        match tasks.pop() {
            Some(t) => { t.join(); },
            None => { }
        };
    }
    println(acc.get());
    println(acc.twice());
    println(acc.stop());
    println(done.join().total);
    return 0;
}
""", ["1000", "2000", "true", "1000"]),

    ("actor_payloads_and_empty", """
actor Greeter {
    prefix: String,
    fn greet(self: &Self, name: String) -> String {
        return self.prefix + name;
    }
    fn set_prefix(self: &mut Self, p: String) -> Unit { self.prefix = p; }
}
actor Ping {
    fn hi(self: &Self, name: String) -> String { return name + "!"; }
}
actor Silent {
}
fn main() -> Int {
    let (g, gdone) = Greeter::spawn(4, "hi ");
    println(g.greet("yev"));
    println(g.set_prefix("yo "));
    println(g.greet("yev"));
    println(g.stop());
    println(gdone.join().prefix);
    let (ping, pdone) = Ping::spawn(2);
    println(ping.hi("yev"));
    println(ping.stop());
    pdone.join();
    let (silent, sdone) = Silent::spawn(1);
    println(silent.mailbox_len());
    println(silent.stop());
    sdone.join();
    return 0;
}
""", ["hi yev", "true", "yo yev", "true", "yo ", "yev!", "true",
      "0", "true"]),

    # ---- cancellation ----
    ("cancel_token_basics", """
impl CancelToken {
    fn cancel_twice(self: &Self) -> Bool {
        let first = self.cancel();
        let second = self.cancel();
        return first && !second;
    }
}
fn main() -> Int {
    let token = cancel_token();
    let copy = token;
    println(token.is_cancelled());
    println(copy.cancel_twice());
    println(token.is_cancelled());
    println(token.cancel());
    return 0;
}
""", ["false", "true", "true", "false"]),

    ("cancel_blocking_recv", """
fn main() -> Int {
    let token = cancel_token();
    let ch: Channel<Int> = channel(1);
    let task = spawn_cancellable(token, || -> Int {
        defer { println("cleaned"); }
        match ch.recv_cancellable(token) {
            Some(v) => { return v; },
            None => { return 0 - 1; }
        };
    });
    sleep_ms(50);
    println(token.cancel());
    match task.join() {
        Some(v) => println(v),
        None => println("cancelled")
    };
    return 0;
}
""", ["true", "cleaned", "cancelled"]),

    ("cancel_recv_value_and_close", """
fn main() -> Int {
    let token = cancel_token();
    let ch: Channel<Int> = channel(2);
    ch.send(42);
    token.cancel();
    // A queued value wins over cancellation and is drained.
    match ch.recv_cancellable(token) {
        Some(v) => println(v),
        None => println(0 - 1)
    };
    match ch.recv_cancellable(token) {
        Some(v) => println(v),
        None => println(0 - 2)
    };
    let token2 = cancel_token();
    let ch2: Channel<Int> = channel(1);
    ch2.close();
    match ch2.recv_cancellable(token2) {
        Some(v) => println(v),
        None => println(0 - 3)
    };
    println(token2.is_cancelled());
    return 0;
}
""", ["42", "-2", "-3", "false"]),

    ("cancel_send", """
fn main() -> Int {
    let token = cancel_token();
    let ch: Channel<Int> = channel(1);
    ch.send(1);
    let task = spawn(|| -> Int {
        match ch.send_cancellable(token, 2) {
            Ok(u) => { return 100; },
            Err(v) => { return v; }
        };
    });
    sleep_ms(50);
    token.cancel();
    println(task.join());
    println(ch.len());
    match ch.recv() { Some(v) => println(v), None => println(0 - 1) };
    match ch.send_cancellable(token, 7) {
        Ok(u) => println(1),
        Err(v) => println(v)
    };
    println(ch.len());
    let token2 = cancel_token();
    match ch.send_cancellable(token2, 9) {
        Ok(u) => println(1),
        Err(v) => println(v)
    };
    match ch.recv() { Some(v) => println(v), None => println(0 - 1) };
    return 0;
}
""", ["2", "1", "1", "7", "0", "1", "9"]),

    ("cancel_sleep_and_spawn", """
fn main() -> Int {
    let token = cancel_token();
    let task = spawn_cancellable(token, || -> Int {
        defer { println("cleaned"); }
        if sleep_cancellable(token, 60000) { return 1; }
        return 2;
    });
    sleep_ms(50);
    token.cancel();
    match task.join() {
        Some(v) => println(v),
        None => println("cancelled")
    };
    let token2 = cancel_token();
    token2.cancel();
    let skipped = spawn_cancellable(token2, || -> Int {
        println("should not run");
        return 5;
    });
    match skipped.join() {
        Some(v) => println(v),
        None => println("skipped")
    };
    println(sleep_cancellable(token2, 0));
    let token3 = cancel_token();
    println(sleep_cancellable(token3, 10));
    println(sleep_cancellable(token3, 0));
    let done_task = spawn_cancellable(token3, || -> Int { return 7; });
    match done_task.join() {
        Some(v) => println(v),
        None => println("cancelled")
    };
    return 0;
}
""", ["cleaned", "cancelled", "skipped", "false", "true", "true", "7"]),

    ("cancel_polling_loop", """
fn main() -> Int {
    let token = cancel_token();
    let task = spawn_cancellable(token, || -> Int {
        var ticks = 0;
        while !token.is_cancelled() {
            ticks += 1;
            if !sleep_cancellable(token, 5) { break; }
        }
        println("stopped");
        return ticks;
    });
    sleep_ms(60);
    token.cancel();
    match task.join() {
        Some(v) => println(v),
        None => println("cancelled")
    };
    return 0;
}
""", ["stopped", "cancelled"]),
    # Capacity 0 is a rendezvous mailbox since the yev.concurrent
    # closure: tell/ask hand off directly to the actor thread.
    ("actor_capacity_zero_rendezvous", """
actor Counter {
    count: Int,
    fn inc(self: &mut Self) -> Unit { self.count += 1; }
    fn get(self: &Self) -> Int { return self.count; }
}
fn main() -> Int {
    let (counter, done) = Counter::spawn(0, 41);
    counter.inc();
    println(counter.get());
    counter.stop();
    println(done.join().count);
    return 0;
}
""", ["42", "42"]),
]

REJECT = [
    ("lazy_return_value",
     "lazy generator fn f() -> Int { yield 1; return 2; }\n"
     "fn main() -> Int { return 0; }",
     "E002", "cannot `return` a value"),
    ("lazy_tail_value",
     "lazy generator fn f() -> Int { yield 1; 2 }\n"
     "fn main() -> Int { return 0; }",
     "E002", "cannot end with a value expression"),
    ("lazy_async",
     "lazy generator async fn f() -> Int { yield 1; }\n"
     "fn main() -> Int { return 0; }",
     "E002", "`lazy generator async fn` is not supported"),
    ("lazy_borrow_param",
     "lazy generator fn f(x: &Int) -> Int { yield 1; }\n"
     "fn main() -> Int { return 0; }",
     "E002", "parameter cannot be a reference"),
    ("lazy_borrow_receiver",
     "struct S { x: Int }\n"
     "impl S { lazy generator fn f(self: &Self) -> Int { yield self.x; } }\n"
     "fn main() -> Int { return 0; }",
     "E002", "cannot borrow `self`"),
    ("lazy_contract",
     "lazy generator fn f() -> Int requires true { yield 1; }\n"
     "fn main() -> Int { return 0; }",
     "E002", "not supported on `lazy generator fn`"),
    ("lazy_yield_wrong_type",
     "lazy generator fn f() -> Int { yield \"x\"; }\n"
     "fn main() -> Int { return 0; }",
     "E102", "type mismatch"),
    ("lazy_yield_in_defer",
     "lazy generator fn f() -> Int { defer { yield 1; } yield 2; }\n"
     "fn main() -> Int { return 0; }",
     "E002", "`yield` is not allowed inside `defer`"),
    ("next_immutable", NATURALS +
     "fn main() -> Int { let g = naturals(); "
     "match g.next() { Some(v) => println(v), None => println(0) }; return 0; }",
     "E104", "declare it with `var`"),
    ("reuse_after_take", NATURALS +
     "fn main() -> Int { var g = naturals(); println(g.take(1).len()); "
     "println(g.take(1).len()); return 0; }",
     "E201", "use of moved value `g`"),
    ("iterate_borrowed_generator", NATURALS +
     "fn drive(g: &Generator<Int>) -> Int { "
     "for x in g { println(x); } return 0; }\n"
     "fn main() -> Int { return 0; }",
     "E202", "cannot iterate a generator through a borrowed value"),
    ("generator_no_type_arg",
     "fn main() -> Int { let g: Generator = naturals(); return 0; }\n" + NATURALS,
     "E102", "`Generator` needs a type argument"),
    ("generator_borrowed_elem",
     "fn f(g: Generator<&Int>) -> Int { return 0; }\n"
     "fn main() -> Int { return 0; }",
     "E203", "cannot yield a borrowed value"),
    ("generator_literal",
     "fn main() -> Int { let g = Generator { x: 1 }; return 0; }",
     "E102", "cannot be constructed with a struct literal"),
    ("generator_redefine_next",
     "impl Generator { fn next(self: &mut Self) -> Int { return 1; } }\n"
     "fn main() -> Int { return 0; }",
     "E101", "cannot be redefined"),
    ("generator_type_redefine",
     "struct Generator { x: Int }\nfn main() -> Int { return 0; }",
     "E101", "reserved type name"),
    ("yield_from_plain_fn",
     "fn main() -> Int { let xs = [1, 2]; yield from xs; return 0; }",
     "E102", "`yield` is only allowed directly in a `generator fn` body"),
    ("yield_from_wrong_elem",
     "lazy generator fn words() -> String { yield \"a\"; }\n"
     "lazy generator fn nums() -> Int { yield from words(); }\n"
     "fn main() -> Int { return 0; }",
     "E102", "type mismatch"),
    ("actor_no_receiver",
     "actor A { x: Int, fn get() -> Int { return 1; } }\n"
     "fn main() -> Int { return 0; }",
     "E002", "must take `self: &Self`"),
    ("actor_owned_receiver",
     "actor A { x: Int, fn get(self: Self) -> Int { return 1; } }\n"
     "fn main() -> Int { return 0; }",
     "E002", "must take `self: &Self`"),
    ("actor_reserved_method",
     "actor A { x: Int, fn stop(self: &Self) -> Unit { } }\n"
     "fn main() -> Int { return 0; }",
     "E002", "generated for every actor handle"),
    ("actor_generic_bound",
     "actor A<T: Foo> { x: T }\nfn main() -> Int { return 0; }",
     "E002", "trait bounds on actor type parameters are not supported"),
    ("actor_borrow_param",
     "actor A { x: Int, fn put(self: &mut Self, v: &Int) -> Unit { } }\n"
     "fn main() -> Int { return 0; }",
     "E002", "cannot be a reference"),
    ("actor_async_method",
     "actor A { x: Int, async fn get(self: &Self) -> Int { return 1; } }\n"
     "fn main() -> Int { return 0; }",
     "E002", "actor method cannot be `async fn`"),
    ("actor_generator_method",
     "actor A { x: Int, generator fn get(self: &Self) -> Int { yield 1; } }\n"
     "fn main() -> Int { return 0; }",
     "E002", "actor method cannot be a `generator fn`"),
    ("actor_duplicate_method",
     "actor A { x: Int, fn get(self: &Self) -> Int { return 1; } "
     "fn get(self: &Self) -> Int { return 2; } }\n"
     "fn main() -> Int { return 0; }",
     "E002", "duplicate method `get`"),
    ("actor_tell_wrong_type",
     "actor A { x: Int, fn put(self: &mut Self, v: Int) -> Unit { self.x = v; } }\n"
     "fn main() -> Int { let (a, done) = A::spawn(4, 0); a.put(\"x\"); return 0; }",
     "E102", "type mismatch"),
    ("actor_spawn_wrong_init",
     "actor A { x: Int, fn get(self: &Self) -> Int { return self.x; } }\n"
     "fn main() -> Int { let (a, done) = A::spawn(4, \"x\"); return 0; }",
     "E102", "type mismatch"),
    ("actor_unknown_method",
     "actor A { x: Int, fn get(self: &Self) -> Int { return self.x; } }\n"
     "fn main() -> Int { let (a, done) = A::spawn(4, 0); println(a.nope()); return 0; }",
     "E101", "no method `nope`"),
    ("cancel_token_arg",
     "fn main() -> Int { let t = cancel_token(1); return 0; }",
     "E102", "`cancel_token` takes no arguments"),
    ("cancel_token_literal",
     "fn main() -> Int { let t = CancelToken { x: 1 }; return 0; }",
     "E102", "cannot be constructed with a struct literal"),
    ("cancel_token_redefine",
     "impl CancelToken { fn cancel(self: &Self) -> Bool { return true; } }\n"
     "fn main() -> Int { return 0; }",
     "E101", "cannot be redefined"),
    ("sleep_cancellable_wrong_type",
     "fn main() -> Int { println(sleep_cancellable(1, 10)); return 0; }",
     "E102", "type mismatch"),
    ("spawn_cancellable_async",
     "fn main() -> Int { let t = cancel_token(); "
     "let task = spawn_cancellable(t, async || -> Int { return 1; }); return 0; }",
     "E102", "plain `fn() -> T` closure"),
    ("recv_cancellable_wrong_token",
     "fn main() -> Int { let ch: Channel<Int> = channel(1); "
     "match ch.recv_cancellable(1) { Some(v) => println(v), None => println(0) }; return 0; }",
     "E102", "type mismatch"),
]

PANIC = [
    ("actor_ask_after_stop", """
actor Counter {
    count: Int,
    fn get(self: &Self) -> Int { return self.count; }
}
fn main() -> Int {
    let (counter, done) = Counter::spawn(4, 0);
    counter.stop();
    done.join();
    println(counter.get());
    return 0;
}
""", "actor `Counter` stopped before answering `get`"),
]

COMBINED = """
actor Acc {
    total: Int,
    fn add(self: &mut Self, v: Int) -> Unit { self.total += v; }
    fn get(self: &Self) -> Int { return self.total; }
}
lazy generator fn naturals() -> Int {
    var i = 0;
    loop { yield i; i += 1; }
}
fn main() -> Int {
    let (acc, done) = Acc::spawn(8, 0);
    for x in naturals().take(10) { acc.add(x); }
    println(acc.get());
    let token = cancel_token();
    let ch: Channel<Int> = channel(1);
    let task = spawn_cancellable(token, || -> Int {
        match ch.recv_cancellable(token) {
            Some(v) => { return v; },
            None => { return 0 - 1; }
        };
    });
    sleep_ms(30);
    token.cancel();
    match task.join() {
        Some(v) => println(v),
        None => println("cancelled")
    };
    println(acc.stop());
    println(done.join().total);
    return 0;
}
"""


def imported_actor_and_generator(td):
    """Actor + lazy generator defined in an imported file."""
    global PASS
    lib = os.path.join(td, "lib.yev")
    with open(lib, "w") as f:
        f.write("""
actor Counter {
    count: Int,
    fn inc(self: &mut Self, by: Int) -> Unit { self.count += by; }
    fn get(self: &Self) -> Int { return self.count; }
}
lazy generator fn naturals() -> Int {
    var i = 0;
    loop { yield i; i += 1; }
}
""")
    main = os.path.join(td, "import_main.yev")
    with open(main, "w") as f:
        f.write("""
import "lib.yev";
fn main() -> Int {
    let (counter, done) = Counter::spawn(4, 10);
    counter.inc(5);
    println(counter.get());
    println(naturals().take(3)[2]);
    println(counter.stop());
    println(done.join().count);
    return 0;
}
""")
    r = subprocess.run([YEVC, "run", main], capture_output=True, text=True, timeout=TIMEOUT)
    assert r.returncode == 0, f"import: exit {r.returncode}\n{r.stdout}\n{r.stderr}"
    assert r.stdout.splitlines() == ["15", "2", "true", "15"], r.stdout
    PASS += 1
    print("[ok] run imported_actor_and_generator")


def optimizer_and_aarch64(td):
    """Combined program under --opt (native run) and AArch64 asm
    emission (no device execution claimed)."""
    global PASS
    src = os.path.join(td, "combined.yev")
    with open(src, "w") as f:
        f.write(COMBINED)
    exe = os.path.join(td, "combined_opt")
    r = subprocess.run([YEVC, "build", src, "-o", exe, "--opt"],
                       capture_output=True, text=True, timeout=TIMEOUT)
    assert r.returncode == 0, f"build --opt: {r.stdout}\n{r.stderr}"
    r = subprocess.run([exe], capture_output=True, text=True, timeout=TIMEOUT)
    assert r.returncode == 0, f"run --opt: {r.stdout}\n{r.stderr}"
    assert r.stdout.splitlines() == ["45", "cancelled", "true", "45"], r.stdout
    PASS += 1
    print("[ok] run combined --opt")
    r = subprocess.run([YEVC, "emit-asm-aarch64", src],
                       capture_output=True, text=True, timeout=TIMEOUT)
    assert r.returncode == 0, f"emit-asm-aarch64: {r.stdout}\n{r.stderr}"
    assert "yev_rt_channel" in r.stdout, "aarch64 asm missing channel runtime"
    PASS += 1
    print("[ok] emit-asm-aarch64 combined")


def main():
    if not os.path.isfile(YEVC):
        print(f"missing {YEVC}; run `cargo build` first", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory() as td:
        for name, src, expected in VALID:
            run_yev(td, name, src, expected)
        for name, src, code, fragment in REJECT:
            check_reject(td, name, src, code, fragment)
        for name, src, fragment in PANIC:
            run_panic(td, name, src, fragment)
        imported_actor_and_generator(td)
        optimizer_and_aarch64(td)
    print(f"LANG WAVE PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
