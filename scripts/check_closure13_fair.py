#!/usr/bin/env python3
"""Closure batch 13 track A checks: channel/Mutex fairness.

Audit finding (the HTTP/2 reader starvation of 9c1c3cb was one
instance): the channel lock was a barging futex mutex and
blocking send/recv woke one arbitrary waiter while new arrivals
-- including try_send/try_recv and a Mutex holder unlocking and
immediately re-locking -- could snatch the slot/value ahead of
waiters already queued. A waiter could starve indefinitely.

Fix verified here: ticket lock + FIFO ticket queues for
blocking send/recv (x86-64, AArch64, and the self-host mailbox
mirror), try ops never barge ahead of a queued waiter, queued
waiters leave in ticket order on close, Mutex<T> and the std
Semaphore (rewritten from 1 ms polling to a FIFO waiter queue)
inherit the fairness, and select/recv_cancellable pollers are
subordinate to queued blocking waiters. Select arm order stays
written-order priority (documented semantics, MEMORY_MODEL.md).

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
CONC = ROOT / "std" / "concurrent.yev"
CHECKS = [0]


def _check_tmp_parent():
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


def fail(msg):
    print("FAIL", msg)
    sys.exit(1)


def check(cond, msg):
    CHECKS[0] += 1
    if cond:
        print(f"[ok] {msg}")
    else:
        fail(msg)


def run_program(src, name, extra=(), timeout=60):
    """Compile+run a YEV program importing std/concurrent.yev;
    return stdout lines."""
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        p = Path(td) / f"{name}.yev"
        exe = Path(td) / name
        p.write_text(src.replace("{conc}", str(CONC)), encoding="utf-8")
        r = subprocess.run([str(YEVC), "build", str(p), "-o", str(exe),
                            *extra], capture_output=True, text=True,
                           cwd=ROOT, timeout=300)
        check(r.returncode == 0,
              f"{name}: compile failed: {r.stdout} {r.stderr}")
        try:
            r2 = subprocess.run([str(exe)], capture_output=True,
                                text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            fail(f"{name}: timed out after {timeout}s (deadlock/starvation?)")
        check(r2.returncode == 0,
              f"{name}: exit {r2.returncode}: {r2.stdout} {r2.stderr}")
        return r2.stdout.strip().splitlines()


def expect_lines(src, want, name, extra=(), timeout=60):
    got = run_program(src, name, extra, timeout)
    check(got == [str(w) for w in want], f"{name}: got {got}, want {want}")


def expect_set(src, want, name, extra=(), timeout=60):
    got = run_program(src, name, extra, timeout)
    check(sorted(got) == sorted(str(w) for w in want),
          f"{name}: got {got}, want set {want}")


# ---------------------------------------------------------------- mutex
MUTEX_FIFO = '''
import "{conc}";
fn main() -> Int {
    let m = mutex_new(0);
    let order: Channel<Int> = channel(16);
    let held = mutex_lock(m);
    var i: Int = 1;
    while i <= 6 {
        let id = i;
        spawn(|| -> Int {
            let v = mutex_lock(m);
            order.send(id);
            mutex_unlock(m, v);
            return id;
        });
        sleep_ms(50);
        i += 1;
    }
    mutex_unlock(m, held);
    // Barging attempt: immediate re-lock in a tight loop must
    // queue behind every waiter already blocked.
    var k: Int = 0;
    while k < 50 {
        let v = mutex_lock(m);
        mutex_unlock(m, v);
        k += 1;
    }
    var j: Int = 0;
    while j < 6 {
        match order.recv() { Some(x) => println(x), None => println(-1) };
        j += 1;
    }
    return 0;
}
'''


def mutex_fifo():
    expect_lines(MUTEX_FIFO, [1, 2, 3, 4, 5, 6], "mutex_fifo")
    expect_lines(MUTEX_FIFO, [1, 2, 3, 4, 5, 6], "mutex_fifo_cc",
                 extra=("--linker=cc",))


def try_lock_no_barge():
    # Waiter queued; holder unlocks; try_lock in a tight loop
    # must never succeed before the queued waiter acquires
    # (waiter holds the lock until released by main).
    src = '''
import "{conc}";
fn main() -> Int {
    let m = mutex_new(0);
    let order: Channel<Int> = channel(4);
    let release: Channel<Int> = channel(1);
    let held = mutex_lock(m);
    spawn(|| -> Int {
        let v = mutex_lock(m);
        order.send(7);
        match release.recv() { Some(x) => {}, None => {} };
        mutex_unlock(m, v);
        return 7;
    });
    sleep_ms(100);
    mutex_unlock(m, held);
    var barged: Bool = false;
    var waiter_got: Bool = false;
    var spins: Int = 0;
    while !waiter_got && spins < 200000 {
        match mutex_try_lock(m) {
            Some(v) => { barged = true; mutex_unlock(m, v); },
            None => {},
        };
        match order.try_recv() {
            Some(x) => { waiter_got = true; },
            None => {},
        };
        spins += 1;
    }
    println(barged);
    println(waiter_got);
    release.send(1);
    sleep_ms(100);
    match mutex_try_lock(m) {
        Some(v) => println("free"),
        None => println("held"),
    };
    return 0;
}
'''
    expect_lines(src, ["false", "true", "free"], "try_lock_no_barge")


# ---------------------------------------------------------------- channel
def recv_fifo():
    # Receivers queue in order 1..6 on an empty channel; values
    # sent afterwards must be delivered in that same order
    # (receiver i gets value i), not to whoever wakes first.
    src = '''
import "{conc}";
fn main() -> Int {
    let ch: Channel<Int> = channel(4);
    let order: Channel<Int> = channel(16);
    var i: Int = 1;
    while i <= 6 {
        let id = i;
        spawn(|| -> Int {
            match ch.recv() {
                Some(v) => { order.send(id * 100 + v); },
                None => { order.send(id * 100 + 99); },
            };
            return id;
        });
        sleep_ms(50);
        i += 1;
    }
    var s: Int = 1;
    while s <= 6 {
        ch.send(s);
        s += 1;
    }
    var j: Int = 0;
    while j < 6 {
        match order.recv() { Some(x) => println(x), None => println(-1) };
        j += 1;
    }
    return 0;
}
'''
    expect_set(src, [101, 202, 303, 404, 505, 606], "recv_fifo")


def send_fifo():
    # Senders queue in order 1..6 behind a full capacity-1
    # channel; draining must yield 0,1,2,3,4,5,6 and a barging
    # try_send after each recv must be denied while senders
    # are queued (or the head has already refilled the slot).
    src = '''
import "{conc}";
fn main() -> Int {
    let ch: Channel<Int> = channel(1);
    ch.send(0);
    var i: Int = 1;
    while i <= 6 {
        let id = i;
        spawn(|| -> Int {
            match ch.send(id) { Ok(u) => { return id; }, Err(v) => { return -v; } };
        });
        sleep_ms(50);
        i += 1;
    }
    var j: Int = 0;
    while j < 7 {
        match ch.recv() { Some(x) => println(x), None => println(-1) };
        if j < 6 {
            match ch.try_send(99) {
                Ok(u) => println("barged"),
                Err(v) => println("denied"),
            };
        }
        j += 1;
    }
    return 0;
}
'''
    want = []
    for v in range(7):
        want.append(v)
        if v < 6:
            want.append("denied")
    expect_lines(src, want, "send_fifo")


def rendezvous_fifo():
    src = '''
import "{conc}";
fn main() -> Int {
    let ch: Channel<Int> = channel(0);
    var tasks: List<Task<Int>> = [];
    var i: Int = 1;
    while i <= 4 {
        let id = i;
        tasks.push(spawn(|| -> Int {
            match ch.send(id) { Ok(u) => { return id; }, Err(v) => { return -v; } };
        }));
        sleep_ms(50);
        i += 1;
    }
    match ch.try_send(99) {
        Ok(u) => println("barged"),
        Err(v) => println("denied"),
    };
    var j: Int = 0;
    while j < 4 {
        match ch.recv() { Some(x) => println(x), None => println(-1) };
        j += 1;
    }
    // Handoff-pending senders must wake and complete (lost-
    // wakeup regression: they hold no ticket while waiting
    // for the receiver to take the value).
    var t: Int = 0;
    while t < 4 {
        let task = tasks.remove(0);
        match task { Some(done) => println(done.join()), None => println(-99) };
        t += 1;
    }
    return 0;
}
'''
    expect_lines(src, ["denied", 1, 2, 3, 4, 1, 2, 3, 4],
                 "rendezvous_fifo")


def close_chains():
    # Queued senders on close: each gets its own value back.
    src = '''
import "{conc}";
fn main() -> Int {
    let ch: Channel<Int> = channel(1);
    ch.send(0);
    var tasks: List<Task<Int>> = [];
    var i: Int = 1;
    while i <= 4 {
        let id = i;
        tasks.push(spawn(|| -> Int {
            match ch.send(id) { Ok(u) => { return -id; }, Err(v) => { return v; } };
        }));
        sleep_ms(50);
        i += 1;
    }
    ch.close();
    var j: Int = 0;
    while j < 4 {
        let t = tasks.remove(0);
        match t { Some(task) => println(task.join()), None => println(-99) };
        j += 1;
    }
    match ch.recv() { Some(x) => println(x), None => println("none") };
    match ch.recv() { Some(x) => println(x), None => println("none") };
    return 0;
}
'''
    expect_lines(src, [1, 2, 3, 4, 0, "none"], "close_chain_send")
    # Queued receivers drain queued values FIFO, rest get None.
    src2 = '''
import "{conc}";
fn main() -> Int {
    let ch: Channel<Int> = channel(2);
    let order: Channel<Int> = channel(16);
    var i: Int = 1;
    while i <= 4 {
        let id = i;
        spawn(|| -> Int {
            match ch.recv() {
                Some(v) => { order.send(id * 100 + v); },
                None => { order.send(id * 100 + 99); },
            };
            return id;
        });
        sleep_ms(50);
        i += 1;
    }
    ch.send(10);
    ch.send(20);
    ch.close();
    var j: Int = 0;
    while j < 4 {
        match order.recv() { Some(x) => println(x), None => println(-1) };
        j += 1;
    }
    return 0;
}
'''
    expect_set(src2, [110, 220, 399, 499], "close_chain_recv")


# ---------------------------------------------------------------- semaphore
def semaphore_fifo():
    src = '''
import "{conc}";
fn main() -> Int {
    let sem = semaphore_new(0);
    let order: Channel<Int> = channel(16);
    var i: Int = 1;
    while i <= 4 {
        let id = i;
        spawn(|| -> Int {
            semaphore_acquire(sem);
            order.send(id);
            semaphore_release(sem);
            return id;
        });
        sleep_ms(50);
        i += 1;
    }
    println(semaphore_try_acquire(sem));
    println(semaphore_release(sem));
    var j: Int = 0;
    while j < 4 {
        match order.recv() { Some(x) => println(x), None => println(-1) };
        j += 1;
    }
    println(semaphore_available(sem));
    println(semaphore_release(sem));
    return 0;
}
'''
    expect_lines(src, ["false", "true", 1, 2, 3, 4, 1, "false"],
                 "semaphore_fifo")


# ---------------------------------------------------------------- contention
def contention():
    # No starvation / no lost wakeup under heavy contention:
    # exact totals, every worker completes all its iterations.
    src = '''
import "{conc}";
fn main() -> Int {
    let counter = mutex_new(0);
    var tasks: List<Task<Int>> = [];
    var i: Int = 0;
    while i < 8 {
        tasks.push(spawn(|| -> Int {
            var n: Int = 0;
            while n < 2000 {
                mutex_with(counter, |v: Int| -> (Int, Int) {
                    return (v + 1, v + 1);
                });
                n += 1;
            }
            return n;
        }));
        i += 1;
    }
    var total: Int = 0;
    var j: Int = 0;
    while j < 8 {
        let t = tasks.remove(0);
        match t { Some(task) => { total += task.join(); }, None => {} };
        j += 1;
    }
    println(total);
    println(mutex_peek_int(counter));
    // MPMC channel: 4 producers x 500, one consumer.
    let ch: Channel<Int> = channel(8);
    var p: Int = 0;
    while p < 4 {
        spawn(|| -> Int {
            var n: Int = 0;
            while n < 500 {
                ch.send(1);
                n += 1;
            }
            return n;
        });
        p += 1;
    }
    var sum: Int = 0;
    var got: Int = 0;
    while got < 2000 {
        match ch.recv() { Some(v) => { sum += v; }, None => {} };
        got += 1;
    }
    println(sum);
    return 0;
}
'''
    t0 = time.monotonic()
    expect_lines(src, [16000, 16000, 2000], "contention", timeout=120)
    print(f"       contention elapsed {time.monotonic() - t0:.1f}s")


# ---------------------------------------------------------------- select
def select_fairness():
    # Written-order priority retained when both arms are ready.
    src = '''
import "{conc}";
fn main() -> Int {
    let a: Channel<Int> = channel(1);
    let b: Channel<Int> = channel(1);
    a.send(1);
    b.send(2);
    select {
        v = a.recv() => { match v { Some(x) => println(x), None => println(-1) }; },
        v = b.recv() => { match v { Some(x) => println(x), None => println(-2) }; },
        default => { println("default"); },
    }
    return 0;
}
'''
    expect_lines(src, [1], "select_priority_retained")
    # A select poller must not barge ahead of a blocking
    # receiver already queued on the same channel: the queued
    # receiver gets the value, the select times out.
    src2 = '''
import "{conc}";
fn main() -> Int {
    let ch: Channel<Int> = channel(1);
    let order: Channel<Int> = channel(4);
    spawn(|| -> Int {
        match ch.recv() {
            Some(v) => { order.send(v); },
            None => { order.send(-1); },
        };
        return 0;
    });
    sleep_ms(100);
    spawn(|| -> Int {
        sleep_ms(100);
        ch.send(42);
        return 0;
    });
    select {
        v = ch.recv() => {
            match v { Some(x) => println(x), None => println("none") };
        },
        timeout(800) => { println("timeout"); },
    }
    match order.recv() { Some(x) => println(x), None => println(-9) };
    return 0;
}
'''
    expect_lines(src2, ["timeout", 42], "select_subordinate_to_queue")


# ---------------------------------------------------------------- mirrors
def aarch64_mirror():
    src = 'import "{conc}";\nfn main() -> Int {\n' \
          '    let ch: Channel<Int> = channel(1);\n' \
          '    ch.send(1);\n    return 0;\n}\n'
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        p = Path(td) / "arm.yev"
        p.write_text(src.replace("{conc}", str(CONC)), encoding="utf-8")
        r = subprocess.run([str(YEVC), "emit-asm-aarch64", str(p)],
                           capture_output=True, text=True, cwd=ROOT,
                           timeout=300)
        check(r.returncode == 0, f"aarch64 emit: {r.stderr}")
        check("yev_chan_bump_wake" in r.stdout
              and ".Lchan_lock_fetch" in r.stdout,
              "aarch64 asm carries ticket-fair channel")
        clang = shutil.which("clang")
        if clang:
            asm = Path(td) / "arm.s"
            asm.write_text(r.stdout, encoding="utf-8")
            r2 = subprocess.run(
                [clang, "--target=aarch64-linux-gnu", "-c", str(asm),
                 "-o", str(Path(td) / "arm.o")],
                capture_output=True, text=True, timeout=120)
            check(r2.returncode == 0, f"aarch64 assemble: {r2.stderr}")
        else:
            print("[skip] clang not found for aarch64 assemble")


def selfhost_mirror():
    # The self-host compiler emits its own mailbox asm; it must
    # carry the same ticket protocol and assemble cleanly. (The
    # end-to-end self-host run is recorded in
    # docs/closure13-fair.md; building the self-host compiler
    # here would dominate this check's runtime.)
    text = (ROOT / "selfhost" / "compiler.yev").read_text(encoding="utf-8")
    check("yev_mbox_bump_wake" in text
          and ".Lyev_mb_lock_ticket" in text
          and ".Lyev_mb_send_ticket" in text
          and ".Lyev_mb_recv_ticket" in text,
          "selfhost mbox carries ticket-fair protocol")
    check("yev_gc_mutex_serving" in text,
          "selfhost allocator lock is a ticket lock")
    for rt in ("runtime/yev_rt.s", "runtime/yev_rt_syscall.s",
               "runtime/yev_rt_aarch64.s"):
        check("yev_gc_mutex_serving" in
              (ROOT / rt).read_text(encoding="utf-8"),
              f"{rt} allocator lock is a ticket lock")
    clang = shutil.which("clang")
    if not clang:
        print("[skip] clang not found for selfhost mbox assemble")
        return
    a = text.index("yev_mbox_lock:")
    b = text.index("yev_gen_close:")
    seg = text[a:b].replace("\\n", "\n")
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        asm = Path(td) / "mbox.s"
        asm.write_text(
            "    .intel_syntax noprefix\n    .text\n" + seg + """
    .text
yev_alloc:
    ret
yev_write_all:
    ret
    .section .rodata
.Lyev_msg_mbox_cap: .asciz "cap"
""", encoding="utf-8")
        r = subprocess.run(
            [clang, "--target=x86_64-linux-gnu", "-c", str(asm),
             "-o", str(Path(td) / "mbox.o")],
            capture_output=True, text=True, timeout=120)
        check(r.returncode == 0, f"selfhost mbox assemble: {r.stderr}")


def example():
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        exe = Path(td) / "closure13_fair"
        r = subprocess.run(
            [str(YEVC), "build",
             str(ROOT / "examples" / "closure13_fair.yev"),
             "-o", str(exe)], capture_output=True, text=True,
            cwd=ROOT, timeout=300)
        check(r.returncode == 0, f"example compile: {r.stderr}")
        r2 = subprocess.run([str(exe)], capture_output=True, text=True,
                            timeout=60)
        check(r2.stdout.strip().splitlines() == [
            "mutex order: 1 2 3 4", "semaphore order: 1 2 3 4"],
            f"example output: {r2.stdout!r}")


def main():
    if not YEVC.exists():
        fail(f"yevc not found at {YEVC} (cargo build first)")
    mutex_fifo()
    try_lock_no_barge()
    recv_fifo()
    send_fifo()
    rendezvous_fifo()
    close_chains()
    semaphore_fifo()
    contention()
    select_fairness()
    aarch64_mirror()
    selfhost_mirror()
    example()
    print(f"check_closure13_fair: {CHECKS[0]}/{CHECKS[0]} checks passed")


if __name__ == "__main__":
    main()
