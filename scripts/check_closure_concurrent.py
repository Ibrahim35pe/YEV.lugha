#!/usr/bin/env python3
"""Closure pass for yev.concurrent (spec 20.10 + chapter 13).

Enumerates every catalogued requirement of 20.10 (13 operations
plus the separate memory-model reference) and the chapter-13
clauses (structured concurrency, async/await, actors, channels,
streams, mutex/atomic, Sendable, cooperative cancellation,
diagnostics), verifies each by running real programs on real
threads/processes, and runs an outside-developer trial
(examples/concurrent.yev) using only the catalogued surface.

Pinned signatures (ch20 signatures are preliminary): see the
header of std/concurrent.yev and docs/closure-concurrent.md.
Memory model: docs/MEMORY_MODEL.md.
"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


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


YEVC = ROOT / "target" / "debug" / "yevc"
CONC = ROOT / "std" / "concurrent.yev"
SUP = ROOT / "std" / "supervision.yev"
CHECKS = [0]
REF = [0]

# ch20.10 catalogue: (catalogued name, YEV surface realising it)
CATALOGUE = [
    ("spawn", ["spawn"]),
    ("join", ["join", "task.join", "is_done"]),
    ("cancel", ["cancel", "CancellableTask", "CancelToken"]),
    ("withTaskGroup", ["withTaskGroup", "TaskScope", "ScopeOutcome"]),
    ("channel", ["channel", "Channel", "rendezvous"]),
    ("select", ["select", "timeout", "default"]),
    ("withTimeout", ["withTimeout"]),
    ("mutex", ["mutex", "Mutex"]),
    ("lock", ["lock", "mutex_lock"]),
    ("unlock", ["unlock", "mutex_unlock"]),
    ("atomicLoad", ["atomicLoad", "AtomicInt"]),
    ("atomicStore", ["atomicStore", "AtomicBool"]),
    ("stream", ["stream", "Stream", "ResultStream"]),
]


def fail(msg):
    print("FAIL", msg)
    sys.exit(1)


def check(cond, msg):
    CHECKS[0] += 1
    if not cond:
        fail(msg)


def ensure_yevc():
    if YEVC.exists():
        return
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env.get("PATH", "")
    r = subprocess.run(["cargo", "build"], cwd=ROOT, env=env,
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-4000:], r.stderr[-4000:])
        fail("cargo build failed")


def build(src, name, td, extra=()):
    p = Path(td) / f"{name}.yev"
    exe = Path(td) / name
    p.write_text(src.replace("{conc}", str(CONC)).replace("{sup}", str(SUP)),
                 encoding="utf-8")
    r = subprocess.run([str(YEVC), "build", str(p), "-o", str(exe), *extra],
                       capture_output=True, text=True, cwd=ROOT, timeout=120)
    return r, exe


def expect_lines(src, want, name, extra=(), timeout=30):
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        r, exe = build(src, name, td, extra)
        check(r.returncode == 0,
              f"{name}: compile failed: {r.stdout} {r.stderr}")
        t0 = time.monotonic()
        try:
            r2 = subprocess.run([str(exe)], capture_output=True, text=True,
                                timeout=timeout)
        except subprocess.TimeoutExpired:
            fail(f"{name}: timed out after {timeout}s (deadlock?)")
        elapsed = time.monotonic() - t0
        check(r2.returncode == 0,
              f"{name}: exit {r2.returncode}: {r2.stdout} {r2.stderr}")
        got = r2.stdout.strip().splitlines()
        REF[0] += len(want)
        check(got == [str(w) for w in want],
              f"{name}: got {got}, want {want}")
        return elapsed


def expect_reject(src, code, name):
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        r, _ = build(src, name, td)
        check(r.returncode != 0 and code in (r.stdout + r.stderr),
              f"{name}: expected rejection {code}, got rc={r.returncode} "
              f"{r.stdout} {r.stderr}")


def expect_process(src, want_code, want_lines, name, extra=(), max_secs=10):
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        r, exe = build(src, name, td, extra)
        check(r.returncode == 0,
              f"{name}: compile failed: {r.stdout} {r.stderr}")
        t0 = time.monotonic()
        try:
            r2 = subprocess.run([str(exe)], capture_output=True, text=True,
                                timeout=max_secs)
        except subprocess.TimeoutExpired:
            fail(f"{name}: timed out (hang)")
        elapsed = time.monotonic() - t0
        REF[0] += 1 + len(want_lines)
        check(r2.returncode == want_code,
              f"{name}: exit {r2.returncode}, want {want_code}: "
              f"{r2.stdout} {r2.stderr}")
        check(r2.stdout.strip().splitlines() == want_lines,
              f"{name}: stdout {r2.stdout!r}, want {want_lines}")
        return elapsed


# ---------------------------------------------------------------- catalog
def catalog():
    src = '''
import "{conc}";
fn main() -> Int {
    let m = mutex(0);
    let v = lock(m);
    println(unlock(m, v + 1));
    println(mutex_peek_int(m));
    let a = atomic_int_new(5);
    println(atomicLoad(a));
    atomicStore(a, 6);
    println(atomic_int_swap(a, 7));
    println(atomicLoad(a));
    let g = atomic_new(1);
    println(atomicSwap(g, 2));
    let t = spawn(|| -> Int { return 3; });
    println(join(t));
    let ct = spawn_cancellable_task(|token: CancelToken| -> Int {
        if sleep_cancellable(token, 5000) { return 1; }
        return 2;
    });
    println(cancel(&ct));
    match join_cancellable(ct) { Some(v) => println(v), None => println("cancelled") };
    match withTimeout(50, |token: CancelToken| -> Int {
        sleep_cancellable(token, 5000);
        return 9;
    }) { Some(v) => println(v), None => println("timeout") };
    match withTimeout(2000, |token: CancelToken| -> Int { return 11; }) {
        Some(v) => println(v), None => println("timeout")
    };
    let s = stream(|out: Stream<Int>| -> Unit {
        var i: Int = 0;
        while i < 5 { stream_send(out, i); i += 1; }
    }, 2);
    println(stream_sum_ints(s));
    let rs = result_stream_producer(|out: ResultStream<Int>| -> Unit {
        result_stream_send_ok(out, 1);
        result_stream_send_err(out, "boom");
        result_stream_send_ok(out, 2);
    }, 2);
    match result_stream_collect(rs) {
        Ok(xs) => println(xs.len()),
        Err(reason) => println(reason)
    };
    let sem = semaphore_new(0);
    println(semaphore_available(sem));
    println(semaphore_try_acquire(sem));
    println(semaphore_release(sem));
    println(semaphore_try_acquire(sem));
    return 0;
}
'''
    expect_lines(src, ["true", 1, 5, 6, 7, 1, 3, "true", "cancelled",
                       "timeout", 11, 10, "boom", 0, "false", "true",
                       "true"], "catalog")


# ------------------------------------------------------- rendezvous/select
def rendezvous():
    src = '''
fn main() -> Int {
    let ch: Channel<Int> = channel();
    println(ch.capacity());
    match ch.try_send(1) { Ok(u) => println("ok"), Err(v) => println(v) };
    let sender = spawn(|| -> Int {
        match ch.send(42) { Ok(u) => { return 1; }, Err(v) => { return 0; } };
    });
    sleep_ms(100);
    println(ch.len());
    println(sender.is_done());
    match ch.recv() { Some(v) => println(v), None => println("none") };
    println(sender.join());
    // select send to a blocking receiver
    let ch2: Channel<String> = channel(0);
    let receiver = spawn(|| -> String {
        match ch2.recv() { Some(v) => { return v; }, None => { return "none"; } };
    });
    sleep_ms(100);
    select {
        r = ch2.send("hello") => { println("sent"); },
        timeout(2000) => { println("timeout"); },
    }
    println(&receiver.join());
    // select send vs select recv (both polling)
    let ch3: Channel<Int> = channel(0);
    let peer = spawn(|| -> Int {
        var got: Int = 0;
        select {
            v = ch3.recv() => {
                match v { Some(x) => { got = x; }, None => { got = -1; } };
            },
            timeout(3000) => { got = -2; },
        }
        return got;
    });
    sleep_ms(50);
    select {
        r = ch3.send(7) => { println("sent7"); },
        timeout(3000) => { println("timeout7"); },
    }
    println(peer.join());
    // close wakes a blocked rendezvous sender with Err(value)
    let ch4: Channel<Int> = channel(0);
    let blocked = spawn(|| -> Int {
        match ch4.send(9) { Ok(u) => { return 1; }, Err(v) => { return v; } };
    });
    sleep_ms(100);
    ch4.close();
    println(blocked.join());
    match ch4.recv() { Some(v) => println(v), None => println("closed-none") };
    // select priority is written order; default when nothing ready
    let ch5: Channel<Int> = channel(2);
    ch5.send(1);
    ch5.send(2);
    select {
        v = ch5.recv() => { match v { Some(x) => println(x), None => println("none") }; },
        default => { println("default"); },
    }
    let ch6: Channel<Int> = channel(1);
    select {
        v = ch6.recv() => { println("recv"); },
        default => { println("default"); },
    }
    // select send on closed channel is ready with Err(value)
    let ch7: Channel<Int> = channel(1);
    ch7.close();
    select {
        r = ch7.send(5) => {
            match r { Ok(u) => println("ok"), Err(v) => println(v) };
        },
        timeout(1000) => { println("timeout"); },
    }
    return 0;
}
'''
    want = [0, 1, 1, "false", 42, 1, "sent", "hello", "sent7", 7, 9,
            "closed-none", 1, "default", 5]
    expect_lines(src, want, "rendezvous")
    expect_lines(src, want, "rendezvous_cc", extra=("--linker=cc",))


# ------------------------------------------------------------------ actors
def actors():
    src = '''
actor Counter {
    value: Int,
    fn inc(self: &mut Self, by: Int) -> Unit { self.value += by; }
    fn get(self: &Self) -> Int { return self.value; }
    fn slow(self: &Self) -> Int { sleep_ms(300); return self.value; }
}
fn main() -> Int {
    let (counter, task) = Counter::spawn(4, 10);
    println(counter.try_inc(5));
    println(counter.get());
    match counter.try_get() { Some(v) => println(v), None => println("none") };
    match counter.get_timeout(1000) { Some(v) => println(v), None => println("none") };
    match counter.slow_timeout(50) { Some(v) => println(v), None => println("slow-timeout") };
    let token = cancel_token();
    token.cancel();
    println(counter.inc_cancellable(100, token));
    match counter.get_cancellable(token) { Some(v) => println(v), None => println("cancelled") };
    println(counter.stop());
    println(counter.try_inc(1));
    match counter.try_get() { Some(v) => println(v), None => println("stopped-none") };
    match counter.get_timeout(100) { Some(v) => println(v), None => println("stopped-timeout-none") };
    let final_state = task.join();
    println(final_state.value);
    return 0;
}
'''
    expect_lines(src, ["true", 15, 15, 15, "slow-timeout", "false",
                       "cancelled", "true", "false", "stopped-none",
                       "stopped-timeout-none", 15], "actors")


# ------------------------------------------------------------------ stress
def stress():
    # MPMC exactly-once + mutex counter + atomic fetch_add + actor
    # mailbox, all with real threads.
    producers, per, consumers = 8, 5000, 4
    total = producers * per
    expect_sum = sum(p * 100000 + i for p in range(producers)
                     for i in range(per))
    src = f'''
import "{{conc}}";
actor Tally {{
    n: Int,
    fn add(self: &mut Self, by: Int) -> Unit {{ self.n += by; }}
    fn get(self: &Self) -> Int {{ return self.n; }}
}}
fn main() -> Int {{
    let ch: Channel<Int> = channel(64);
    var p: Int = 0;
    while p < {producers} {{
        let base = p * 100000;
        spawn(|| -> Int {{
            var i: Int = 0;
            while i < {per} {{ ch.send(base + i); i += 1; }}
            return 0;
        }});
        p += 1;
    }}
    let seen = atomic_int_new(0);
    let sum = atomic_int_new(0);
    var c: Int = 0;
    var consumers: TaskGroup<Int> = task_group_new();
    while c < {consumers} {{
        task_group_add(&mut consumers, spawn(|| -> Int {{
            var done: Bool = false;
            while !done {{
                match ch.recv() {{
                    Some(v) => {{
                        atomic_int_fetch_add(sum, v);
                        if atomic_int_fetch_add(seen, 1) + 1 >= {total} {{
                            ch.close();
                        }}
                    }},
                    None => {{ done = true; }},
                }};
            }}
            return 0;
        }}));
        c += 1;
    }}
    var j: Int = 0;
    task_group_join(consumers);
    println(atomic_int_load(seen));
    println(atomic_int_load(sum));
    let ledger = mutex(0);
    var w: Int = 0;
    var workers: TaskGroup<Int> = task_group_new();
    while w < 8 {{
        task_group_add(&mut workers, spawn(|| -> Int {{
            var i: Int = 0;
            while i < 10000 {{
                mutex_with(ledger, |v: Int| -> (Int, Int) {{
                    return (v + 1, v);
                }});
                i += 1;
            }}
            return 0;
        }}));
        w += 1;
    }}
    j = 0;
    task_group_join(workers);
    println(mutex_peek_int(ledger));
    let (tally, tally_task) = Tally::spawn(64, 0);
    var a: Int = 0;
    var tellers: TaskGroup<Int> = task_group_new();
    while a < 4 {{
        task_group_add(&mut tellers, spawn(|| -> Int {{
            var i: Int = 0;
            while i < 2500 {{ tally.add(1); i += 1; }}
            return 0;
        }}));
        a += 1;
    }}
    j = 0;
    task_group_join(tellers);
    println(tally.get());
    tally.stop();
    println(tally_task.join().n);
    return 0;
}}
'''
    expect_lines(src, [total, expect_sum, 80000, 10000, 10000], "stress",
                 timeout=60)

    # Rendezvous stress: 4 producers x 1000 through capacity 0.
    src = '''
fn main() -> Int {
    let ch: Channel<Int> = channel(0);
    var p: Int = 0;
    while p < 4 {
        let base = p * 1000;
        spawn(|| -> Int {
            var i: Int = 0;
            while i < 1000 { ch.send(base + i); i += 1; }
            return 0;
        });
        p += 1;
    }
    var seen: Int = 0;
    var sum: Int = 0;
    while seen < 4000 {
        match ch.recv() {
            Some(v) => { sum += v; seen += 1; },
            None => { seen = 99999; },
        };
    }
    println(seen);
    println(sum);
    return 0;
}
'''
    expect_lines(src, [4000, sum(p * 1000 + i for p in range(4)
                                  for i in range(1000))],
                 "rendezvous_stress", timeout=60)

    # Close racing senders: every value is either received or
    # returned to its sender as Err — never lost, never doubled.
    src = '''
import "{conc}";
fn main() -> Int {
    let ch: Channel<Int> = channel(8);
    let returned = atomic_int_new(0);
    var p: Int = 0;
    while p < 4 {
        spawn(|| -> Int {
            var i: Int = 0;
            while i < 1000 {
                match ch.send(i) {
                    Ok(u) => {},
                    Err(v) => { atomic_int_fetch_add(returned, 1); },
                };
                i += 1;
            }
            return 0;
        });
        p += 1;
    }
    sleep_ms(20);
    ch.close();
    var received: Int = 0;
    var done: Bool = false;
    while !done {
        match ch.recv() {
            Some(v) => { received += 1; },
            None => { done = true; },
        };
    }
    sleep_ms(200);
    println(received + atomic_int_load(returned));
    return 0;
}
'''
    expect_lines(src, [4000], "close_race", timeout=60)


# ------------------------------------------------------------------- scope
def scope():
    # FailFast cancels siblings immediately, not at join time:
    # the sibling must observe cancellation while the body is
    # still sleeping before scope_join.
    src = '''
import "{conc}";
fn main() -> Int {
    let observed = atomic_int_new(0);
    let outcome = withTaskGroup(|scope: TaskScope<Int>| -> TaskExit<Int> {
        scope_spawn(scope, |token: CancelToken| -> TaskExit<Int> {
            sleep_ms(50);
            return TaskExit::Failed("boom");
        });
        scope_spawn(scope, |token: CancelToken| -> TaskExit<Int> {
            var waited: Int = 0;
            while !token.is_cancelled() && waited < 5000 {
                sleep_ms(5);
                waited += 5;
            }
            if token.is_cancelled() {
                atomic_int_store(observed, 1);
                return TaskExit::Cancelled;
            }
            return TaskExit::Done(0);
        });
        sleep_ms(400);
        println(atomic_int_load(observed));
        return TaskExit::Done(0);
    });
    println(outcome.errors.len());
    println(outcome.cancelled);
    return 0;
}
'''
    expect_lines(src, [1, 1, 1], "scope_failfast_immediate")

    # More completions than the result buffer (4096): no deadlock,
    # nothing lost.
    n = 5000
    src = f'''
import "{{conc}}";
fn main() -> Int {{
    let outcome = withTaskGroupCollectAll(
        |scope: TaskScope<Int>| -> TaskExit<Int> {{
            var i: Int = 0;
            while i < {n} {{
                let v = i % 7;
                scope_spawn(scope, |token: CancelToken| -> TaskExit<Int> {{
                    return TaskExit::Done(v);
                }});
                i += 1;
            }}
            return TaskExit::Done(0);
        }});
    println(outcome.results.len());
    var sum: Int = 0;
    var j: Int = 0;
    while j < outcome.results.len() {{
        sum += outcome.results[j].1;
        j += 1;
    }}
    println(sum);
    println(outcome.errors.len());
    return 0;
}}
'''
    expect_lines(src, [n, sum(i % 7 for i in range(n)), 0], "scope_5000",
                 timeout=60)


# ------------------------------------------------------------ stream/sem/etc
def primitives():
    # Early stream_take/any closes the stream: the producer task
    # finishes instead of staying blocked on a full channel.
    src = '''
import "{conc}";
fn main() -> Int {
    let finished: Channel<Int> = channel(1);
    let s = stream(|out: Stream<Int>| -> Unit {
        var i: Int = 0;
        while i < 100 {
            if !stream_send(out, i) { i = 100; }
            i += 1;
        }
        finished.send(1);
    }, 2);
    let taken = stream_take(s, 3);
    println(taken.len());
    println(taken[0] + taken[1] + taken[2]);
    select {
        v = finished.recv() => { println("producer-finished"); },
        timeout(3000) => { println("producer-blocked"); },
    }
    // Rendezvous stream (capacity 0).
    let rs = stream(|out: Stream<Int>| -> Unit {
        stream_send(out, 40);
        stream_send(out, 2);
    }, 0);
    println(stream_sum_ints(rs));
    // Barrier: 4 parties, 3 generations, exact rendezvous count.
    let barrier = barrier_new(4);
    let passed = atomic_int_new(0);
    var parties: TaskGroup<Int> = task_group_new();
    var p: Int = 0;
    while p < 4 {
        task_group_add(&mut parties, spawn(|| -> Int {
            var g: Int = 0;
            while g < 3 {
                barrier_wait(barrier);
                atomic_int_fetch_add(passed, 1);
                g += 1;
            }
            return 0;
        }));
        p += 1;
    }
    var j: Int = 0;
    task_group_join(parties);
    println(atomic_int_load(passed));
    // Latch + Once + RwLock smoke with exact counts.
    let latch = latch_new(3);
    spawn(|| -> Int {
        latch_count_down(latch);
        latch_count_down(latch);
        latch_count_down(latch);
        return 0;
    });
    latch_wait(latch);
    println(latch_is_open(latch));
    let once = once_new();
    let runs = atomic_int_new(0);
    var o: Int = 0;
    var once_tasks: TaskGroup<Int> = task_group_new();
    while o < 8 {
        task_group_add(&mut once_tasks, spawn(|| -> Int {
            once_run(once, || -> Int {
                atomic_int_fetch_add(runs, 1);
                return 0;
            });
            return 0;
        }));
        o += 1;
    }
    j = 0;
    task_group_join(once_tasks);
    println(atomic_int_load(runs));
    let rw = rwlock_new();
    rwlock_read_acquire(rw);
    rwlock_read_acquire(rw);
    println(rwlock_reader_count(rw));
    rwlock_read_release(rw);
    rwlock_read_release(rw);
    rwlock_write_acquire(rw);
    println(rwlock_reader_count(rw));
    println(rwlock_write_release(rw));
    return 0;
}
'''
    expect_lines(src, [3, 3, "producer-finished", 42, 12, "true", 1, 2, 0,
                       "true"], "primitives", timeout=60)


# ------------------------------------------------------------ boundary copy
def boundary():
    src = '''
import "{conc}";
struct Counter { value: Int }
fn main() -> Int {
    var c = Counter { value: 0 };
    var tasks: TaskGroup<Int> = task_group_new();
    var i: Int = 0;
    while i < 4 {
        task_group_add(&mut tasks, spawn(|| -> Int {
            var n: Int = 0;
            while n < 50000 { c.value += 1; n += 1; }
            return c.value;
        }));
        i += 1;
    }
    let results = task_group_join(tasks);
    var total: Int = 0;
    var j: Int = 0;
    while j < results.len() { total += results[j]; j += 1; }
    println(total);
    println(c.value);
    let ch: Channel<Counter> = channel(1);
    ch.send(c);
    c.value = 99;
    match ch.recv() {
        Some(snapshot) => println(snapshot.value),
        None => println("none"),
    };
    return 0;
}
'''
    expect_lines(src, [200000, 0, 0], "boundary_copy")


# ----------------------------------------------------------------- process
def process_semantics():
    orphan = '''
fn main() -> Int {
    spawn(|| -> Int { sleep_ms(2000); println("orphan-ran"); return 0; });
    println("main-done");
    return 7;
}
'''
    elapsed = expect_process(orphan, 7, ["main-done"], "orphan")
    check(elapsed < 1.5, f"orphan: detached task outlived main ({elapsed}s)")
    elapsed = expect_process(orphan, 7, ["main-done"], "orphan_cc",
                             extra=("--linker=cc",))
    check(elapsed < 1.5, f"orphan_cc: detached task outlived main ({elapsed}s)")

    panic_task = '''
fn main() -> Int {
    let t = spawn(|| -> Int { panic(&"boom-in-task"); return 0; });
    println(t.join());
    return 0;
}
'''
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        r, exe = build(panic_task, "panic_task", td)
        check(r.returncode == 0, f"panic_task compile: {r.stderr}")
        try:
            r2 = subprocess.run([str(exe)], capture_output=True, text=True,
                                timeout=10)
        except subprocess.TimeoutExpired:
            fail("panic_task: join hung after task panic")
        REF[0] += 1
        check(r2.returncode == 101,
              f"panic_task: exit {r2.returncode}, want 101")
        check("boom-in-task" in (r2.stdout + r2.stderr),
              "panic_task: panic message missing")


# --------------------------------------------------------------- rejections
def rejections():
    expect_reject('''
fn main() -> Int {
    var xs: List<Int> = [0];
    let a = spawn(|| -> Int {
        var i: Int = 0;
        while i < 3 { xs[0] = xs[0] + 1; i += 1; }
        return xs[0];
    });
    let b = spawn(|| -> Int { return xs[0]; });
    return a.join() + b.join();
}
''', "E201", "reject_list_race")
    expect_reject('''
class Counter { value: Int }
fn main() -> Int {
    let c = Counter { value: 0 };
    let a = spawn(|| -> Int { return c.value; });
    return a.join();
}
''', "E203", "reject_class_capture")
    expect_reject('''
class Counter { value: Int }
fn main() -> Int {
    let ch: Channel<Counter> = channel(1);
    return 0;
}
''', "E203", "reject_class_channel")
    expect_reject('''
fn main() -> Int {
    let ch: Channel<Int> = channel(1);
    select {
        r = ch.send("text") => { println("sent"); },
        default => { println("default"); },
    }
    return 0;
}
''', "E102", "reject_select_send_type")
    expect_reject('''
actor A {
    value: Int,
    fn get(self: &Self) -> Int { return self.value; }
    fn try_get(self: &Self) -> Int { return self.value; }
}
fn main() -> Int { return 0; }
''', "E002", "reject_actor_reserved_name")
    # Channel capacity bounds are a runtime death, not silent clamp.
    for cap in ("-1", "2000000"):
        src = f'''
fn main() -> Int {{
    let ch: Channel<Int> = channel({cap});
    println(ch.capacity());
    return 0;
}}
'''
        with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
            r, exe = build(src, "badcap", td)
            check(r.returncode == 0, f"badcap compile: {r.stderr}")
            r2 = subprocess.run([str(exe)], capture_output=True, text=True,
                                timeout=10)
            REF[0] += 1
            check(r2.returncode != 0,
                  f"channel({cap}) should die, exited 0: {r2.stdout}")


# -------------------------------------------------------------- supervision
def supervision():
    # The shipped outside trial for supervision trees still runs.
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        exe = Path(td) / "supervision"
        r = subprocess.run([str(YEVC), "build",
                            str(ROOT / "examples" / "supervision.yev"),
                            "-o", str(exe)],
                           capture_output=True, text=True, cwd=ROOT,
                           timeout=120)
        check(r.returncode == 0, f"supervision example compile: {r.stderr}")
        r2 = subprocess.run([str(exe)], capture_output=True, text=True,
                            timeout=30)
        check(r2.returncode == 0,
              f"supervision example exit {r2.returncode}: {r2.stdout} {r2.stderr}")
        REF[0] += 1
    # Deadlines are monotonic, not wall-clock (code evidence; the
    # system clock cannot be moved from a test).
    text = SUP.read_text(encoding="utf-8")
    check("time_ms()" not in text, "supervision still uses wall-clock time_ms")
    check(text.count("monotonic_ms()") >= 7,
          "supervision deadlines not on monotonic_ms")


# ------------------------------------------------------------ outside trial
def outside_trial():
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        exe = Path(td) / "concurrent"
        r = subprocess.run([str(YEVC), "build",
                            str(ROOT / "examples" / "concurrent.yev"),
                            "-o", str(exe)],
                           capture_output=True, text=True, cwd=ROOT,
                           timeout=120)
        check(r.returncode == 0, f"outside trial compile: {r.stderr}")
        r2 = subprocess.run([str(exe)], capture_output=True, text=True,
                            timeout=30)
        want = ["200", "4", "1", "4", "4000", "4000", "55",
                "lookup-timeout", "4"]
        REF[0] += len(want)
        check(r2.returncode == 0 and r2.stdout.strip().splitlines() == want,
              f"outside trial: rc={r2.returncode} out={r2.stdout!r} "
              f"err={r2.stderr!r}")


# ------------------------------------------------------------------ aarch64
def aarch64():
    src = '''
fn main() -> Int {
    let ch: Channel<Int> = channel(0);
    let sender = spawn(|| -> Int {
        match ch.send(42) { Ok(u) => { return 1; }, Err(v) => { return 0; } };
    });
    var got: Int = 0;
    select {
        v = ch.recv() => {
            match v { Some(x) => { got = x; }, None => { got = -1; } };
        },
        timeout(1000) => { got = -2; },
    }
    println(sender.is_done());
    println(got + sender.join());
    return 0;
}
'''
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        p = Path(td) / "a64.yev"
        p.write_text(src, encoding="utf-8")
        r = subprocess.run([str(YEVC), "emit-asm-aarch64", str(p)],
                           capture_output=True, text=True, cwd=ROOT,
                           timeout=120)
        check(r.returncode == 0, f"aarch64 emit: {r.stderr}")
        asm = Path(td) / "a64.s"
        asm.write_text(r.stdout, encoding="utf-8")
        r2 = subprocess.run(["clang", "--target=aarch64-linux-gnu", "-c",
                             str(asm), "-o", str(Path(td) / "a64.o")],
                            capture_output=True, text=True, timeout=120)
        check(r2.returncode == 0, f"aarch64 assemble: {r2.stderr}")
        REF[0] += 1


# ------------------------------------------------------------------ fmt/docs
def fmt_and_docs():
    src = '''
fn main() -> Int {
    let ch: Channel<Int> = channel(0);
    select {
        r = ch.send(1) => { println("sent"); },
        default => { println("default"); },
    }
    return 0;
}
'''
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        p = Path(td) / "fmt.yev"
        p.write_text(src, encoding="utf-8")
        r = subprocess.run([str(YEVC), "fmt", str(p)], capture_output=True,
                           text=True, cwd=ROOT, timeout=60)
        check(r.returncode == 0 and "ch.send(1)" in r.stdout,
              f"fmt select send: rc={r.returncode} out={r.stdout!r} "
              f"err={r.stderr!r}")
        REF[0] += 1
    conc = CONC.read_text(encoding="utf-8")
    for name, _ in CATALOGUE:
        check(name in conc or name in ("spawn", "channel", "select"),
              f"catalog name {name} missing from std/concurrent.yev")
    check((ROOT / "docs" / "MEMORY_MODEL.md").exists(),
          "docs/MEMORY_MODEL.md missing (spec 20.10 separate reference)")
    check((ROOT / "docs" / "closure-concurrent.md").exists(),
          "docs/closure-concurrent.md missing")


def main():
    ensure_yevc()
    catalog()
    rendezvous()
    actors()
    stress()
    scope()
    primitives()
    boundary()
    process_semantics()
    rejections()
    supervision()
    outside_trial()
    aarch64()
    fmt_and_docs()
    print(f"check_closure_concurrent: {CHECKS[0]} checks, "
          f"{REF[0]} reference comparisons, all passed")


if __name__ == "__main__":
    main()
