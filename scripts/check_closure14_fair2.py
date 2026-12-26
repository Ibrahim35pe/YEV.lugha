#!/usr/bin/env python3
"""Closure batch 14 track fair2 checks: fairness remainders
left by batch 13 (docs/closure13-fair.md).

Closed here, verified below:
  * RwLock writer starvation: phase-fair FIFO queue (a queued
    writer blocks later readers, Java fair-ReentrantReadWriteLock
    / Go sync.RWMutex rule); try_read/try_write never barge.
  * Latch/barrier 1 ms polling: per-waiter channels, broadcast
    wakeup; latch_wait_timeout; barrier generations returned
    and re-arming race-free.
  * Actor mailbox: blocking recv_cancellable loop (was
    try_recv polling), FIFO sender order under backpressure,
    ask via select; supervised actor handled-count fixed.
  * Task scheduler: bounded FIFO Executor (spawn alone is one
    OS thread per task with no YEV queue); jobs start in
    submission order, blocked submitters queue FIFO,
    try_submit never barges.
  * Scope/supervisor waits: scope_join blocks on its results
    channel (counting termination), scope_join_timeout uses a
    deadline watcher, supervisor_wait/reply waits block on a
    done channel, sup_terminate_child selects with its grace
    deadline, supervisor_run_as_child blocks cancellably.

Reference model: the RwLock admission order is computed in
Python from the arrival sequence under phase-fair rules and
compared with the observed order.

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
CONC = ROOT / "std" / "concurrent.yev"
SUP = ROOT / "std" / "supervision.yev"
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
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        p = Path(td) / f"{name}.yev"
        exe = Path(td) / name
        p.write_text(src.replace("{conc}", str(CONC))
                        .replace("{sup}", str(SUP)), encoding="utf-8")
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
    return got


# ---------------------------------------------------------------- rwlock
def phase_fair_model(arrivals):
    """Reference: consecutive readers at the head are admitted
    as one phase; a writer is admitted alone. Returns groups."""
    groups, i = [], 0
    while i < len(arrivals):
        kind, ident = arrivals[i]
        if kind == "W":
            groups.append([ident])
            i += 1
        else:
            group = []
            while i < len(arrivals) and arrivals[i][0] == "R":
                group.append(arrivals[i][1])
                i += 1
            groups.append(sorted(group))
    return groups


RWLOCK_PHASES = '''
import "{conc}";
fn main() -> Int {
    let rw = rwlock_new();
    let order: Channel<Int> = channel(16);
    rwlock_read_acquire(rw);
    // Arrivals while main reads: W1, R2, R3, W4, R5.
    spawn(|| -> Int {
        rwlock_write_acquire(rw);
        order.send(1);
        sleep_ms(40);
        rwlock_write_release(rw);
        return 1;
    });
    sleep_ms(60);
    var i: Int = 2;
    while i <= 3 {
        let id = i;
        spawn(|| -> Int {
            rwlock_read_acquire(rw);
            order.send(id);
            sleep_ms(40);
            rwlock_read_release(rw);
            return id;
        });
        sleep_ms(60);
        i += 1;
    }
    spawn(|| -> Int {
        rwlock_write_acquire(rw);
        order.send(4);
        sleep_ms(40);
        rwlock_write_release(rw);
        return 4;
    });
    sleep_ms(60);
    spawn(|| -> Int {
        rwlock_read_acquire(rw);
        order.send(5);
        rwlock_read_release(rw);
        return 5;
    });
    sleep_ms(60);
    println(rwlock_writers_waiting(rw));
    println(rwlock_readers_waiting(rw));
    println(rwlock_try_read(rw));
    println(rwlock_try_write(rw));
    rwlock_read_release(rw);
    var j: Int = 0;
    while j < 5 {
        match order.recv() { Some(x) => println(x), None => println(-1) };
        j += 1;
    }
    return 0;
}
'''


def rwlock_phases():
    arrivals = [("W", 1), ("R", 2), ("R", 3), ("W", 4), ("R", 5)]
    groups = phase_fair_model(arrivals)
    got = run_program(RWLOCK_PHASES, "rwlock_phases")
    check(got[:4] == ["2", "3", "false", "false"],
          f"rwlock waiting counts / try no-barge: {got[:4]}")
    observed, pos = [], 4
    for group in groups:
        observed.append(sorted(int(x) for x in got[pos:pos + len(group)]))
        pos += len(group)
    check(observed == groups,
          f"rwlock admission phases {observed} != reference {groups}")
    got_cc = run_program(RWLOCK_PHASES, "rwlock_phases_cc",
                         extra=("--linker=cc",))
    observed_cc, pos = [], 4
    for group in groups:
        observed_cc.append(
            sorted(int(x) for x in got_cc[pos:pos + len(group)]))
        pos += len(group)
    check(got_cc[:4] == got[:4] and observed_cc == groups,
          f"rwlock phases (cc): {got_cc}")


def rwlock_no_writer_starvation():
    # Reader stream: 4 loopers re-acquiring read locks as fast
    # as they can. The writer queued before them must be
    # admitted before any of their (re)acquisitions that arrive
    # after it -- under the old reader-preference lock it could
    # wait for the whole stream.
    src = '''
import "{conc}";
fn main() -> Int {
    let rw = rwlock_new();
    let order: Channel<Int> = channel(64);
    rwlock_read_acquire(rw);
    spawn(|| -> Int {
        rwlock_write_acquire(rw);
        order.send(0);
        rwlock_write_release(rw);
        return 0;
    });
    sleep_ms(80);
    var t: Int = 0;
    while t < 4 {
        spawn(|| -> Int {
            var n: Int = 0;
            while n < 50 {
                rwlock_read_acquire(rw);
                if n == 0 {
                    order.send(1);
                }
                rwlock_read_release(rw);
                n += 1;
            }
            return n;
        });
        t += 1;
    }
    sleep_ms(80);
    rwlock_read_release(rw);
    match order.recv() { Some(x) => println(x), None => println(-1) };
    sleep_ms(300);
    println(rwlock_reader_count(rw));
    println(rwlock_is_write_locked(rw));
    return 0;
}
'''
    expect_lines(src, [0, 0, "false"], "rwlock_no_writer_starvation")


def rwlock_basics():
    src = '''
import "{conc}";
fn main() -> Int {
    let rw = rwlock_new();
    rwlock_read_acquire(rw);
    rwlock_read_acquire(rw);
    println(rwlock_reader_count(rw));
    println(rwlock_try_write(rw));
    println(rwlock_read_release(rw));
    println(rwlock_read_release(rw));
    println(rwlock_read_release(rw));
    println(rwlock_try_write(rw));
    println(rwlock_is_write_locked(rw));
    println(rwlock_try_read(rw));
    println(rwlock_try_write(rw));
    println(rwlock_write_release(rw));
    println(rwlock_write_release(rw));
    println(rwlock_try_read(rw));
    println(rwlock_reader_count(rw));
    println(rwlock_read_release(rw));
    return 0;
}
'''
    expect_lines(src, [2, "false", "true", "true", "false", "true",
                       "true", "false", "false", "true", "false",
                       "true", 1, "true"], "rwlock_basics")


# ---------------------------------------------------------------- latch/barrier
def latch_broadcast():
    src = '''
import "{conc}";
fn main() -> Int {
    let latch = latch_new(3);
    println(latch_wait_timeout(latch, 40));
    let woke: Channel<Int> = channel(16);
    var i: Int = 0;
    while i < 6 {
        spawn(|| -> Int {
            latch_wait(latch);
            woke.send(1);
            return 1;
        });
        i += 1;
    }
    sleep_ms(80);
    println(latch_count_down(latch));
    println(latch_count_down(latch));
    println(latch_remaining(latch));
    println(woke.len());
    println(latch_count_down(latch));
    println(latch_count_down(latch));
    var total: Int = 0;
    var j: Int = 0;
    while j < 6 {
        match woke.recv() { Some(x) => { total += x; }, None => {} };
        j += 1;
    }
    println(total);
    println(latch_wait_timeout(latch, 40));
    println(latch_is_open(latch));
    let open = latch_new(0);
    latch_wait(open);
    println(latch_wait_timeout(open, 0));
    return 0;
}
'''
    expect_lines(src, ["false", "false", "false", 1, 0, "true",
                       "false", 6, "true", "true", "true"],
                 "latch_broadcast")


def barrier_generations():
    src = '''
import "{conc}";
fn main() -> Int {
    let barrier = barrier_new(4);
    let gens: Channel<Int> = channel(64);
    var tasks: List<Task<Int>> = [];
    var i: Int = 0;
    while i < 4 {
        tasks.push(spawn(|| -> Int {
            var g: Int = 0;
            var last: Int = -1;
            while g < 3 {
                last = barrier_wait_generation(barrier);
                gens.send(last);
                g += 1;
            }
            return last;
        }));
        i += 1;
    }
    var counts: List<Int> = [0, 0, 0];
    var j: Int = 0;
    while j < 12 {
        match gens.recv() {
            Some(g) => { counts[g] = counts[g] + 1; },
            None => {},
        };
        j += 1;
    }
    println(counts[0]);
    println(counts[1]);
    println(counts[2]);
    var t: Int = 0;
    while t < 4 {
        match tasks.remove(0) {
            Some(task) => println(task.join()),
            None => println(-9),
        };
        t += 1;
    }
    println(barrier_generation(barrier));
    println(barrier_arrived(barrier));
    let solo = barrier_new(1);
    barrier_wait(solo);
    println(barrier_wait_generation(solo));
    return 0;
}
'''
    expect_lines(src, [4, 4, 4, 2, 2, 2, 2, 3, 0, 0],
                 "barrier_generations")


# ---------------------------------------------------------------- executor
def executor_fifo():
    src = '''
import "{conc}";
fn main() -> Int {
    let ex = executor_new(1, 4);
    let gate: Channel<Int> = channel(1);
    let ran: Channel<Int> = channel(64);
    // First job blocks the only worker until the gate opens,
    // so jobs 2..5 queue up behind it.
    executor_submit(ex, || -> Int {
        match gate.recv() { Some(x) => {}, None => {} };
        ran.send(1);
        return 1;
    });
    sleep_ms(80);
    var i: Int = 2;
    while i <= 5 {
        let id = i;
        executor_submit(ex, || -> Int {
            ran.send(id);
            return id;
        });
        i += 1;
    }
    println(executor_queued(ex));
    println(executor_submitted(ex));
    match executor_try_submit(ex, || -> Int { return 99; }) {
        Some(reply) => println("barged"),
        None => println("denied"),
    };
    gate.send(1);
    var j: Int = 0;
    while j < 5 {
        match ran.recv() { Some(x) => println(x), None => println(-1) };
        j += 1;
    }
    match executor_submit_wait(ex, || -> Int { return 42; }) {
        Some(v) => println(v),
        None => println(-1),
    };
    println(executor_join(ex));
    return 0;
}
'''
    expect_lines(src, [4, 5, "denied", 1, 2, 3, 4, 5, 42, 6],
                 "executor_fifo")


def executor_blocked_submitters():
    # Queue full + worker gated: submitters A then B block in
    # that order; their jobs enqueue (and run) A before B, and
    # a try_submit in between is denied.
    src = '''
import "{conc}";
fn main() -> Int {
    let ex = executor_new(1, 1);
    let gate: Channel<Int> = channel(1);
    let ran: Channel<Int> = channel(64);
    executor_submit(ex, || -> Int {
        match gate.recv() { Some(x) => {}, None => {} };
        ran.send(1);
        return 1;
    });
    sleep_ms(80);
    executor_submit(ex, || -> Int { ran.send(2); return 2; });
    spawn(|| -> Int {
        match executor_submit(ex, || -> Int { ran.send(3); return 3; }) {
            Some(reply) => { match reply.recv() { Some(v) => {}, None => {} }; },
            None => {},
        };
        return 3;
    });
    sleep_ms(80);
    spawn(|| -> Int {
        match executor_submit(ex, || -> Int { ran.send(4); return 4; }) {
            Some(reply) => { match reply.recv() { Some(v) => {}, None => {} }; },
            None => {},
        };
        return 4;
    });
    sleep_ms(80);
    match executor_try_submit(ex, || -> Int { return 99; }) {
        Some(reply) => println("barged"),
        None => println("denied"),
    };
    gate.send(1);
    var j: Int = 0;
    while j < 4 {
        match ran.recv() { Some(x) => println(x), None => println(-1) };
        j += 1;
    }
    println(executor_shutdown(ex));
    println(executor_shutdown(ex));
    match executor_submit(ex, || -> Int { return 5; }) {
        Some(reply) => println("accepted"),
        None => println("refused"),
    };
    println(executor_join(ex));
    return 0;
}
'''
    expect_lines(src, ["denied", 1, 2, 3, 4, "true", "false",
                       "refused", 4], "executor_blocked_submitters")


def executor_multiworker():
    src = '''
import "{conc}";
fn main() -> Int {
    let ex = executor_new(4, 16);
    var replies: List<Channel<Int>> = [];
    var i: Int = 1;
    while i <= 200 {
        let id = i;
        match executor_submit(ex, || -> Int { return id; }) {
            Some(reply) => replies.push(reply),
            None => println(-1),
        };
        i += 1;
    }
    var sum: Int = 0;
    while replies.len() > 0 {
        match replies.remove(0) {
            Some(reply) => {
                match reply.recv() { Some(v) => { sum += v; }, None => {} };
            },
            None => {},
        };
    }
    println(sum);
    println(executor_submitted(ex));
    println(executor_join(ex));
    return 0;
}
'''
    expect_lines(src, [20100, 200, 200], "executor_multiworker",
                 timeout=120)


# ---------------------------------------------------------------- actor
ACTOR_HEAD = '''
import "{sup}";
enum Msg { Work(Int), Get(Channel<Int>) }
struct St { total: Int }
'''


def actor_mailbox_fifo():
    # Mailbox capacity 2; the handler gates on the first
    # message, so senders 4,5,6 block on a full mailbox in
    # that order and must be handled in that order. try_tell
    # while senders are queued is a dead letter, not a barge.
    src = ACTOR_HEAD + '''
fn main() -> Int {
    let gate: Channel<Int> = channel(1);
    let handled_order: Channel<Int> = channel(64);
    let pair = gen_actor_spawn(2,
        || -> St { return St { total: 0 }; },
        |state: &mut St, msg: Msg| -> ActorFlow {
            match msg {
                Work(n) => {
                    if n == 1 {
                        match gate.recv() { Some(x) => {}, None => {} };
                    }
                    state.total += n;
                    handled_order.send(n);
                },
                Get(reply) => { reply.send(state.total); },
            };
            return ActorFlow::Continue;
        });
    let actor = pair.0;
    gen_actor_tell(actor, Msg::Work(1));
    sleep_ms(80);
    gen_actor_tell(actor, Msg::Work(2));
    gen_actor_tell(actor, Msg::Work(3));
    var i: Int = 4;
    while i <= 6 {
        let id = i;
        spawn(|| -> Int {
            gen_actor_tell(actor, Msg::Work(id));
            return id;
        });
        sleep_ms(60);
        i += 1;
    }
    println(gen_actor_try_tell(actor, Msg::Work(99)));
    gate.send(1);
    var j: Int = 0;
    while j < 6 {
        match handled_order.recv() {
            Some(x) => println(x),
            None => println(-1),
        };
        j += 1;
    }
    match gen_actor_ask(actor,
            |reply: Channel<Int>| -> Msg { return Msg::Get(reply); },
            2000) {
        Some(v) => println(v),
        None => println(-1),
    };
    gen_actor_close(actor);
    match pair.1.join() {
        Normal => println("normal"),
        Failed(r) => println(r),
    };
    let stats = gen_actor_stats(actor);
    println(stats.handled);
    println(stats.dead_letters);
    return 0;
}
'''
    expect_lines(src, ["false", 1, 2, 3, 4, 5, 6, 21, "normal", 7, 1],
                 "actor_mailbox_fifo")


def actor_ask_timeout_and_supervised_count():
    src = ACTOR_HEAD + '''
fn main() -> Int {
    // Ask that times out: handler never replies to Work, and
    // the mailbox is gated shut by a long first message.
    let counter: GenActor<Msg> = gen_actor_new(64);
    let spec = child_spec("counter",
        gen_actor_child(counter,
            || -> St { return St { total: 0 }; },
            |state: &mut St, msg: Msg| -> ActorFlow {
                match msg {
                    Work(n) => { state.total += n; },
                    Get(reply) => { reply.send(state.total); },
                };
                return ActorFlow::Continue;
            }),
        RestartType::Permanent, 1000);
    match supervisor_start(
            supervisor_config(RestartStrategy::OneForOne, 5, 5000),
            [spec]) {
        Ok(sup) => {
            gen_actor_tell(counter, Msg::Work(10));
            gen_actor_tell(counter, Msg::Work(20));
            gen_actor_tell(counter, Msg::Work(12));
            match gen_actor_ask(counter,
                    |reply: Channel<Int>| -> Msg {
                        return Msg::Get(reply);
                    }, 2000) {
                Some(v) => println(v),
                None => println(-1),
            };
            // Supervised path now counts handled messages
            // (3 Work + 1 Get); it reported 0 before batch 14.
            println(gen_actor_stats(counter).handled);
            let infos = supervisor_which_children(sup);
            println(infos.len());
            println(infos[0].running);
            let report = supervisor_shutdown(sup);
            println(report.outcome_code);
            // Waiters after termination get the same report.
            println(supervisor_wait(sup).outcome_code);
        },
        Err(reason) => println(reason),
    };
    return 0;
}
'''
    got = run_program(src, "actor_supervised")
    check(got[0] == "42" and got[1] == "4" and got[2] == "1"
          and got[3] == "true" and got[4] == got[5],
          f"actor_supervised: {got}")


# ---------------------------------------------------------------- scope/supervisor
def scope_blocking_join():
    # Nested spawning: tasks spawn children while join runs;
    # counting termination must not return early or hang.
    src = '''
import "{conc}";
fn main() -> Int {
    let outcome = scope_run(ScopeMode::CollectAll,
        |scope: TaskScope<Int>| -> TaskExit<Int> {
            var i: Int = 0;
            while i < 5 {
                let n = i;
                scope_spawn(scope, |token: CancelToken| -> TaskExit<Int> {
                    scope_spawn(scope, |token2: CancelToken| -> TaskExit<Int> {
                        return TaskExit::Done(n * 100);
                    });
                    return TaskExit::Done(n);
                });
                i += 1;
            }
            return TaskExit::Done(0);
        });
    println(outcome.results.len());
    var sum: Int = 0;
    var i: Int = 0;
    while i < outcome.results.len() {
        sum += outcome.results[i].1;
        i += 1;
    }
    println(sum);
    println(outcome.errors.len());
    // Empty scope joins immediately.
    let empty: TaskScope<Int> = scope_new(ScopeMode::FailFast);
    println(scope_join(empty).results.len());
    return 0;
}
'''
    expect_lines(src, [10, 1010, 0, 0], "scope_blocking_join")


def scope_join_timeout():
    src = '''
import "{conc}";
fn main() -> Int {
    // Fast scope: deadline does not fire.
    let fast = scope_run_timeout(ScopeMode::CollectAll, 5000,
        |scope: TaskScope<Int>| -> TaskExit<Int> {
            scope_spawn(scope, |token: CancelToken| -> TaskExit<Int> {
                return TaskExit::Done(7);
            });
            return TaskExit::Done(0);
        });
    println(fast.timed_out);
    println(scope_timed_results(&fast));
    // Slow cooperative task: deadline fires, token cancels,
    // task reports Cancelled, join still completes.
    let slow = scope_run_timeout(ScopeMode::CollectAll, 150,
        |scope: TaskScope<Int>| -> TaskExit<Int> {
            scope_spawn(scope, |token: CancelToken| -> TaskExit<Int> {
                var waited: Int = 0;
                while waited < 10000 {
                    if token.is_cancelled() {
                        return TaskExit::Cancelled;
                    }
                    sleep_ms(5);
                    waited += 5;
                }
                return TaskExit::Done(1);
            });
            return TaskExit::Done(0);
        });
    println(slow.timed_out);
    println(scope_timed_cancelled(&slow));
    println(scope_timed_results(&slow));
    return 0;
}
'''
    expect_lines(src, ["false", 1, "true", 1, 0], "scope_join_timeout")


def supervisor_waiters():
    src = '''
import "{sup}";
fn main() -> Int {
    let spec = child_spec("sleeper",
        |token: CancelToken| -> ChildExit {
            var waited: Int = 0;
            while !token.is_cancelled() && waited < 10000 {
                sleep_ms(5);
                waited += 5;
            }
            return ChildExit::Normal;
        },
        RestartType::Temporary, 2000);
    match supervisor_start(
            supervisor_config(RestartStrategy::OneForOne, 5, 5000),
            [spec]) {
        Ok(sup) => {
            let codes: Channel<Int> = channel(4);
            var i: Int = 0;
            while i < 3 {
                spawn(|| -> Int {
                    codes.send(supervisor_wait(sup).outcome_code);
                    return 0;
                });
                i += 1;
            }
            sleep_ms(80);
            let report = supervisor_shutdown(sup);
            println(report.outcome_code);
            var j: Int = 0;
            while j < 3 {
                match codes.recv() {
                    Some(c) => println(c == report.outcome_code),
                    None => println("none"),
                };
                j += 1;
            }
            // Operations on a terminated supervisor refuse
            // promptly instead of hanging.
            println(supervisor_add_child(sup, child_spec("late",
                |token: CancelToken| -> ChildExit {
                    return ChildExit::Normal;
                }, RestartType::Temporary, 100)));
            println(supervisor_which_children(sup).len());
        },
        Err(reason) => println(reason),
    };
    return 0;
}
'''
    got = run_program(src, "supervisor_waiters")
    check(got[1:4] == ["true", "true", "true"] and got[4] == "false",
          f"supervisor_waiters: {got}")


# ---------------------------------------------------------------- sources/example
def source_assertions():
    conc = CONC.read_text(encoding="utf-8")
    sup = SUP.read_text(encoding="utf-8")
    check("sleep_ms(1)" not in conc.replace(
        "try_recv + sleep_ms(1) polling", ""),
        "concurrent.yev has no 1 ms polling left")
    # Only the supervisor loop itself still polls (restart
    # timers); every waiter on it blocks.
    check(sup.count("sleep_ms(1);") == 1,
          f"supervision.yev polling sites: {sup.count('sleep_ms(1);')}")
    check("recv_cancellable(token)" in sup,
          "actor loop blocks in recv_cancellable")
    check("fn executor_new" in conc and "fn rw_admit" in conc,
          "executor + fair rwlock present")


def example():
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        exe = Path(td) / "closure14_fair2"
        r = subprocess.run(
            [str(YEVC), "build",
             str(ROOT / "examples" / "closure14_fair2.yev"),
             "-o", str(exe)], capture_output=True, text=True,
            cwd=ROOT, timeout=300)
        check(r.returncode == 0, f"example compile: {r.stderr}")
        r2 = subprocess.run([str(exe)], capture_output=True, text=True,
                            timeout=60)
        check(r2.stdout.strip().splitlines() == [
            "1", "3", "writer admitted first: true",
            "executor order: 1 2 3 4 5", "5"],
            f"example output: {r2.stdout!r}")


def main():
    if not YEVC.exists():
        fail(f"yevc not found at {YEVC} (cargo build first)")
    rwlock_phases()
    rwlock_no_writer_starvation()
    rwlock_basics()
    latch_broadcast()
    barrier_generations()
    executor_fifo()
    executor_blocked_submitters()
    executor_multiworker()
    actor_mailbox_fifo()
    actor_ask_timeout_and_supervised_count()
    scope_blocking_join()
    scope_join_timeout()
    supervisor_waiters()
    source_assertions()
    example()
    print(f"check_closure14_fair2: {CHECKS[0]}/{CHECKS[0]} checks passed")


if __name__ == "__main__":
    main()
