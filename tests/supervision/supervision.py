#!/usr/bin/env python3
"""Supervision trees + structured concurrency + generic actors.

Criteria: docs/SUPERVISION.md. Every valid program is compiled
and RUN with the real `yevc run` (native code, real threads);
every invalid program must be rejected by `yevc check` with the
named error code and message fragment. Each run has a timeout,
so a hang (the failure mode supervision must not have) fails
the test instead of blocking it. Requires target/debug/yevc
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


def header(td):
    sup = os.path.relpath(os.path.join(ROOT, "std", "supervision.yev"), td)
    return f'import "{sup}";\n'


def run_yev(td, name, src, expect_lines, use_header=True):
    global PASS
    path = os.path.join(td, name + ".yev")
    with open(path, "w") as f:
        f.write((header(td) if use_header else "") + src)
    r = subprocess.run([YEVC, "run", path], capture_output=True, text=True,
                       timeout=TIMEOUT)
    assert r.returncode == 0, f"{name}: exit {r.returncode}\n{r.stdout}\n{r.stderr}"
    got = r.stdout.splitlines()
    assert got == expect_lines, f"{name}: got {got}, expected {expect_lines}"
    PASS += 1
    print(f"[ok] run {name}")


def check_reject(td, name, src, code, fragment, use_header=True):
    global PASS
    path = os.path.join(td, name + ".yev")
    with open(path, "w") as f:
        f.write((header(td) if use_header else "") + src)
    r = subprocess.run([YEVC, "check", path], capture_output=True, text=True,
                       timeout=TIMEOUT)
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
        f.write(header(td) + src)
    r = subprocess.run([YEVC, "run", path], capture_output=True, text=True,
                       timeout=TIMEOUT)
    out = r.stdout + r.stderr
    assert r.returncode != 0, f"{name}: unexpectedly succeeded\n{out}"
    assert fragment in out, f"{name}: expected {fragment!r} in:\n{out}"
    PASS += 1
    print(f"[ok] panic {name} (exit {r.returncode})")


# Shared YEV helpers: a crash-then-run child factory is written
# inline per program (closures capture their own counter
# channel); these helpers poll supervisor state with deadlines
# so tests are deterministic without fixed sleeps.
HELPERS = """
fn wait_restarts(sup: Supervisor, id: String, n: Int) -> Bool {
    let deadline = time_ms() + 8000;
    while time_ms() < deadline {
        let infos = supervisor_which_children(sup);
        var i = 0;
        while i < infos.len() {
            if infos[i].id == &id && infos[i].restarts >= n
                && infos[i].running {
                return true;
            }
            i += 1;
        }
        sleep_ms(2);
    }
    return false;
}
fn wait_children(sup: Supervisor, n: Int) -> Bool {
    let deadline = time_ms() + 8000;
    while time_ms() < deadline {
        if supervisor_which_children(sup).len() == n {
            return true;
        }
        sleep_ms(2);
    }
    return false;
}
fn counter_new() -> Channel<Int> {
    let ch: Channel<Int> = channel(1);
    ch.send(0);
    return ch;
}
fn counter_next(ch: Channel<Int>) -> Int {
    match ch.recv() {
        Some(v) => {
            ch.send(v + 1);
            return v;
        },
        None => { return 0 - 1; }
    };
}
fn counter_peek(ch: Channel<Int>) -> Int {
    match ch.recv() {
        Some(v) => {
            ch.send(v);
            return v;
        },
        None => { return 0 - 1; }
    };
}
fn run_until_cancelled(token: CancelToken) -> ChildExit {
    while !token.is_cancelled() { sleep_ms(1); }
    return ChildExit::Normal;
}
"""

VALID = [
    # ---- generic actors ----
    ("generic_actor_store_pair", """
actor Store<T> {
    value: T,
    puts: Int,
    fn put(self: &mut Self, v: T) -> Unit { self.value = v; self.puts += 1; }
    fn echo(self: &Self, v: T) -> T { return v; }
    fn put_count(self: &Self) -> Int { return self.puts; }
}
actor Pair<A, B> {
    first: A,
    second: B,
    fn set_first(self: &mut Self, v: A) -> Unit { self.first = v; }
    fn set_second(self: &mut Self, v: B) -> Unit { self.second = v; }
    fn echo_first(self: &Self, v: A) -> A { return v; }
    fn echo_second(self: &Self, v: B) -> B { return v; }
}
fn main() -> Int {
    let (s, sdone) = Store::spawn(8, "init", 0);
    println(s.put("hello"));
    println(s.echo("world"));
    println(s.put_count());
    let (n, ndone) = Store::spawn(8, 41, 0);
    println(n.put(42));
    println(n.echo(7));
    println(n.put_count());
    let (p, pdone) = Pair::spawn(4, 1, "x");
    println(p.set_first(9));
    println(p.set_second("y"));
    println(p.echo_first(3));
    println(p.echo_second("z"));
    println(s.mailbox_capacity());
    println(s.is_stopped());
    println(s.stop());
    let sstate = sdone.join();
    println(sstate.value);
    println(sstate.puts);
    println(s.put("late"));
    println(n.stop());
    println(ndone.join().value);
    println(p.stop());
    let pstate = pdone.join();
    println(pstate.first);
    println(pstate.second);
    return 0;
}
""", ["true", "world", "1", "true", "7", "1", "true", "true", "3", "z",
      "8", "false", "true", "hello", "1", "false", "true", "42",
      "true", "9", "y"]),

    ("generic_assoc_inference", """
struct Box<T> { value: T }
impl Box {
    fn new(v: T) -> Box<T> { return Box { value: v }; }
    fn echo(self: &Self, v: T) -> T { return v; }
}
actor Cell<T> {
    value: T,
    fn put(self: &mut Self, v: T) -> Unit { self.value = v; }
    fn echo(self: &Self, v: T) -> T { return v; }
}
fn main() -> Int {
    let b = Box::new("hi");
    println(b.value);
    println(b.echo("yo"));
    let c: Box<Int> = Box::new(3);
    println(c.echo(4));
    let (cell, done) = Cell::spawn(2, "a");
    println(echo_cell(cell));
    println(cell.stop());
    println(done.join().value);
    return 0;
}
fn echo_cell(cell: Cell<String>) -> String {
    return cell.echo("b");
}
""", ["hi", "yo", "4", "b", "true", "a"]),

    # ---- supervision: restart types + one_for_one ----
    ("sup_one_for_one_restart_types", HELPERS + """
fn main() -> Int {
    let attempts = counter_new();
    let worker = child_spec("worker", |token: CancelToken| -> ChildExit {
        let v = counter_next(attempts);
        if v < 2 { return ChildExit::Failed("boom"); }
        return run_until_cancelled(token);
    }, RestartType::Permanent, 1000);
    let transient = child_spec("transient", |token: CancelToken| -> ChildExit {
        return ChildExit::Normal;
    }, RestartType::Transient, 1000);
    let temporary = child_spec("temporary", |token: CancelToken| -> ChildExit {
        return ChildExit::Failed("once");
    }, RestartType::Temporary, 1000);
    match supervisor_start(
        supervisor_config(RestartStrategy::OneForOne, 10, 5000),
        [worker, transient, temporary]) {
        Ok(sup) => {
            println(wait_restarts(sup, "worker", 2));
            // Transient (normal) and temporary (failed) children
            // are gone; only the worker remains.
            println(wait_children(sup, 1));
            let infos = supervisor_which_children(sup);
            println(infos[0].id);
            println(infos[0].generation);
            let report = supervisor_shutdown(sup);
            println(report.outcome_code);
            println(report.total_restarts);
            println(report.timed_out);
            println(counter_peek(attempts));
            // Operations on a terminated supervisor do not hang.
            println(supervisor_remove_child(sup, "worker"));
            println(supervisor_which_children(sup).len());
            println(supervisor_wait(sup).total_restarts);
        },
        Err(reason) => println(reason)
    };
    return 0;
}
""", ["true", "true", "worker", "3", "0", "2", "0", "3", "false", "1", "2"]),

    ("sup_permanent_normal_restart", HELPERS + """
fn main() -> Int {
    let attempts = counter_new();
    let spec = child_spec("loop", |token: CancelToken| -> ChildExit {
        let v = counter_next(attempts);
        if v < 2 { return ChildExit::Normal; }
        return run_until_cancelled(token);
    }, RestartType::Permanent, 1000);
    match supervisor_start(
        supervisor_config(RestartStrategy::OneForOne, 10, 5000), [spec]) {
        Ok(sup) => {
            println(wait_restarts(sup, "loop", 2));
            let report = supervisor_shutdown(sup);
            println(report.total_restarts);
            println(counter_peek(attempts));
        },
        Err(reason) => println(reason)
    };
    return 0;
}
""", ["true", "2", "3"]),

    # ---- strategies ----
    ("sup_one_for_all", HELPERS + """
fn main() -> Int {
    let a_starts = counter_new();
    let b_starts = counter_new();
    let c_starts = counter_new();
    let a = child_spec("a", |token: CancelToken| -> ChildExit {
        let v = counter_next(a_starts);
        if v < 1 { return ChildExit::Failed("a boom"); }
        return run_until_cancelled(token);
    }, RestartType::Permanent, 1000);
    let b = child_spec("b", |token: CancelToken| -> ChildExit {
        counter_next(b_starts);
        return run_until_cancelled(token);
    }, RestartType::Permanent, 1000);
    let c = child_spec("c", |token: CancelToken| -> ChildExit {
        counter_next(c_starts);
        return run_until_cancelled(token);
    }, RestartType::Permanent, 1000);
    match supervisor_start(
        supervisor_config(RestartStrategy::OneForAll, 10, 5000), [a, b, c]) {
        Ok(sup) => {
            println(wait_restarts(sup, "c", 1));
            sleep_ms(50);
            println(counter_peek(a_starts));
            println(counter_peek(b_starts));
            println(counter_peek(c_starts));
            let report = supervisor_shutdown(sup);
            println(report.total_restarts);
        },
        Err(reason) => println(reason)
    };
    return 0;
}
""", ["true", "2", "2", "2", "3"]),

    ("sup_rest_for_one", HELPERS + """
fn main() -> Int {
    let a_starts = counter_new();
    let b_starts = counter_new();
    let c_starts = counter_new();
    let a = child_spec("a", |token: CancelToken| -> ChildExit {
        counter_next(a_starts);
        return run_until_cancelled(token);
    }, RestartType::Permanent, 1000);
    let b = child_spec("b", |token: CancelToken| -> ChildExit {
        let v = counter_next(b_starts);
        if v < 1 { return ChildExit::Failed("b boom"); }
        return run_until_cancelled(token);
    }, RestartType::Permanent, 1000);
    let c = child_spec("c", |token: CancelToken| -> ChildExit {
        counter_next(c_starts);
        return run_until_cancelled(token);
    }, RestartType::Permanent, 1000);
    match supervisor_start(
        supervisor_config(RestartStrategy::RestForOne, 10, 5000), [a, b, c]) {
        Ok(sup) => {
            println(wait_restarts(sup, "c", 1));
            sleep_ms(50);
            println(counter_peek(a_starts));
            println(counter_peek(b_starts));
            println(counter_peek(c_starts));
            let report = supervisor_shutdown(sup);
            println(report.total_restarts);
        },
        Err(reason) => println(reason)
    };
    return 0;
}
""", ["true", "1", "2", "2", "2"]),

    # ---- intensity + escalation ----
    ("sup_intensity_exceeded", HELPERS + """
fn main() -> Int {
    let attempts = counter_new();
    let spec = child_spec("crashy", |token: CancelToken| -> ChildExit {
        counter_next(attempts);
        return ChildExit::Failed("always");
    }, RestartType::Transient, 1000);
    match supervisor_start(
        supervisor_config(RestartStrategy::OneForOne, 3, 5000), [spec]) {
        Ok(sup) => {
            let report = supervisor_wait(sup);
            println(report.outcome_code);
            println(report.total_restarts);
            println(counter_peek(attempts));
            println(report.children.len());
            println(report.children[0].running);
        },
        Err(reason) => println(reason)
    };
    return 0;
}
""", ["1", "3", "4", "1", "false"]),

    ("sup_intensity_window_slides", HELPERS + """
fn main() -> Int {
    let attempts = counter_new();
    let spec = child_spec("slow-crash", |token: CancelToken| -> ChildExit {
        let v = counter_next(attempts);
        if v < 2 {
            // Crash, get restarted, then live past the window
            // before crashing again: intensity must not trip.
            if v == 1 { sleep_ms(500); }
            return ChildExit::Failed("boom");
        }
        return run_until_cancelled(token);
    }, RestartType::Transient, 1000);
    match supervisor_start(
        supervisor_config(RestartStrategy::OneForOne, 1, 300), [spec]) {
        Ok(sup) => {
            println(wait_restarts(sup, "slow-crash", 2));
            let report = supervisor_shutdown(sup);
            println(report.outcome_code);
            println(report.total_restarts);
        },
        Err(reason) => println(reason)
    };
    return 0;
}
""", ["true", "0", "2"]),

    ("sup_backoff", HELPERS + """
fn main() -> Int {
    let stamps: Channel<Int> = channel(16);
    let spec = child_spec("crashy", |token: CancelToken| -> ChildExit {
        stamps.send(time_ms());
        return ChildExit::Failed("always");
    }, RestartType::Transient, 1000);
    match supervisor_start(
        supervisor_config_backoff(RestartStrategy::OneForOne, 10, 10000,
                                  150, 1000),
        [spec]) {
        Ok(sup) => {
            var ts: List<Int> = [];
            while ts.len() < 3 {
                match stamps.recv() {
                    Some(v) => ts.push(v),
                    None => {}
                };
            }
            println(ts[1] - ts[0] >= 140);
            println(ts[2] - ts[1] >= 280);
            println(ts[2] - ts[0] < 3000);
            let report = supervisor_shutdown(sup);
            println(report.outcome_code);
        },
        Err(reason) => println(reason)
    };
    return 0;
}
""", ["true", "true", "true", "0"]),

    # ---- dynamic children, order, timeout ----
    ("sup_dynamic_add_remove", HELPERS + """
fn main() -> Int {
    match supervisor_start(
        supervisor_config(RestartStrategy::OneForOne, 5, 5000), []) {
        Ok(sup) => {
            println(supervisor_which_children(sup).len());
            let one = child_spec("one", |token: CancelToken| -> ChildExit {
                return run_until_cancelled(token);
            }, RestartType::Permanent, 1000);
            println(supervisor_add_child(sup, one));
            let dup = child_spec("one", |token: CancelToken| -> ChildExit {
                return run_until_cancelled(token);
            }, RestartType::Permanent, 1000);
            println(supervisor_add_child(sup, dup));
            println(wait_children(sup, 1));
            println(supervisor_remove_child(sup, "missing"));
            println(supervisor_remove_child(sup, "one"));
            println(supervisor_which_children(sup).len());
            let report = supervisor_shutdown(sup);
            println(report.outcome_code);
            let late = child_spec("late", |token: CancelToken| -> ChildExit {
                return run_until_cancelled(token);
            }, RestartType::Permanent, 1000);
            println(supervisor_add_child(sup, late));
        },
        Err(reason) => println(reason)
    };
    return 0;
}
""", ["0", "true", "false", "true", "false", "true", "0", "0", "false"]),

    ("sup_shutdown_reverse_order", HELPERS + """
fn main() -> Int {
    let order: Channel<String> = channel(16);
    let a = child_spec("a", |token: CancelToken| -> ChildExit {
        let exit = run_until_cancelled(token);
        order.send("a");
        return exit;
    }, RestartType::Permanent, 2000);
    let b = child_spec("b", |token: CancelToken| -> ChildExit {
        let exit = run_until_cancelled(token);
        order.send("b");
        return exit;
    }, RestartType::Permanent, 2000);
    let c = child_spec("c", |token: CancelToken| -> ChildExit {
        let exit = run_until_cancelled(token);
        order.send("c");
        return exit;
    }, RestartType::Permanent, 2000);
    match supervisor_start(
        supervisor_config(RestartStrategy::OneForOne, 5, 5000), [a, b, c]) {
        Ok(sup) => {
            sleep_ms(100);
            let report = supervisor_shutdown(sup);
            println(report.timed_out);
            var i = 0;
            while i < 3 {
                match order.recv() {
                    Some(id) => println(id),
                    None => println("none")
                };
                i += 1;
            }
        },
        Err(reason) => println(reason)
    };
    return 0;
}
""", ["0", "c", "b", "a"]),

    ("sup_shutdown_timeout", HELPERS + """
fn main() -> Int {
    let spec = child_spec("stubborn", |token: CancelToken| -> ChildExit {
        sleep_ms(800);
        return ChildExit::Normal;
    }, RestartType::Temporary, 100);
    match supervisor_start(
        supervisor_config(RestartStrategy::OneForOne, 5, 5000), [spec]) {
        Ok(sup) => {
            sleep_ms(50);
            let start = time_ms();
            let report = supervisor_shutdown(sup);
            println(time_ms() - start < 600);
            println(report.timed_out);
            println(report.outcome_code);
            // Let the abandoned child finish before exit.
            sleep_ms(900);
            println("done");
        },
        Err(reason) => println(reason)
    };
    return 0;
}
""", ["true", "1", "0", "done"]),

    ("sup_validation", HELPERS + """
fn main() -> Int {
    let a = child_spec("x", |token: CancelToken| -> ChildExit {
        return run_until_cancelled(token);
    }, RestartType::Permanent, 1000);
    let b = child_spec("x", |token: CancelToken| -> ChildExit {
        return run_until_cancelled(token);
    }, RestartType::Permanent, 1000);
    match supervisor_start(
        supervisor_config(RestartStrategy::OneForOne, 5, 5000), [a, b]) {
        Ok(sup) => println("started"),
        Err(reason) => println(reason)
    };
    let c = child_spec("y", |token: CancelToken| -> ChildExit {
        return run_until_cancelled(token);
    }, RestartType::Permanent, 0 - 1);
    match supervisor_start(
        supervisor_config(RestartStrategy::OneForOne, 5, 5000), [c]) {
        Ok(sup) => println("started"),
        Err(reason) => println(reason)
    };
    match supervisor_start(
        supervisor_config(RestartStrategy::OneForOne, 0 - 1, 5000), []) {
        Ok(sup) => println("started"),
        Err(reason) => println(reason)
    };
    match supervisor_start(
        supervisor_config(RestartStrategy::OneForOne, 5, 0), []) {
        Ok(sup) => println("started"),
        Err(reason) => println(reason)
    };
    return 0;
}
""", ["duplicate child id: x", "child shutdown_ms must be >= 0",
      "max_restarts must be >= 0", "period_ms must be > 0"]),

    # ---- tree ----
    ("sup_tree_escalation_and_shutdown", HELPERS + """
fn main() -> Int {
    let inner_attempts = counter_new();
    let parent_spec = child_spec("inner-sup",
        |token: CancelToken| -> ChildExit {
            let crashy = child_spec("crashy",
                |t2: CancelToken| -> ChildExit {
                    counter_next(inner_attempts);
                    return ChildExit::Failed("inner boom");
                }, RestartType::Transient, 1000);
            return supervisor_run_as_child(
                supervisor_config(RestartStrategy::OneForOne, 2, 5000),
                [crashy], token);
        }, RestartType::Permanent, 5000);
    match supervisor_start(
        supervisor_config(RestartStrategy::OneForOne, 10, 10000),
        [parent_spec]) {
        Ok(sup) => {
            // Each inner incarnation crashes 3 times (initial +
            // 2 restarts) then escalates; the parent restarts
            // the whole inner supervisor. Wait for two full
            // inner escalations.
            let deadline = time_ms() + 8000;
            var reached: Bool = false;
            while time_ms() < deadline && !reached {
                if counter_peek(inner_attempts) >= 7 {
                    reached = true;
                } else {
                    sleep_ms(2);
                }
            }
            println(reached);
            println(wait_restarts(sup, "inner-sup", 2));
            let report = supervisor_shutdown(sup);
            println(report.outcome_code);
            println(report.total_restarts >= 2);
        },
        Err(reason) => println(reason)
    };
    return 0;
}
""", ["true", "true", "0", "true"]),

    # ---- GenActor ----
    ("gen_actor_supervised_restart", HELPERS + """
enum CounterMsg {
    Inc,
    Get(Channel<Int>),
    Boom,
    AskBoom(Channel<Int>)
}
struct CounterState { count: Int }
fn main() -> Int {
    let actor: GenActor<CounterMsg> = gen_actor_new(64);
    let spec = child_spec("counter",
        gen_actor_child(actor,
            || -> CounterState { return CounterState { count: 0 }; },
            |state: &mut CounterState, msg: CounterMsg| -> ActorFlow {
                match msg {
                    Inc => {
                        state.count += 1;
                        return ActorFlow::Continue;
                    },
                    Get(reply) => {
                        reply.send(state.count);
                        return ActorFlow::Continue;
                    },
                    Boom => {
                        return ActorFlow::Crash("boom");
                    },
                    AskBoom(reply) => {
                        return ActorFlow::Crash("ask boom");
                    },
                };
            }),
        RestartType::Permanent, 1000);
    match supervisor_start(
        supervisor_config(RestartStrategy::OneForOne, 10, 5000), [spec]) {
        Ok(sup) => {
            println(gen_actor_tell(actor, CounterMsg::Inc));
            println(gen_actor_tell(actor, CounterMsg::Inc));
            println(gen_actor_tell(actor, CounterMsg::Inc));
            match gen_actor_ask(actor,
                    |reply: Channel<Int>| -> CounterMsg {
                        return CounterMsg::Get(reply);
                    }, 2000) {
                Some(v) => println(v),
                None => println(0 - 1)
            };
            // Crash, with two Incs queued behind it: they must
            // survive the restart and land on fresh state.
            println(gen_actor_tell(actor, CounterMsg::Boom));
            println(gen_actor_tell(actor, CounterMsg::Inc));
            println(gen_actor_tell(actor, CounterMsg::Inc));
            match gen_actor_ask(actor,
                    |reply: Channel<Int>| -> CounterMsg {
                        return CounterMsg::Get(reply);
                    }, 2000) {
                Some(v) => println(v),
                None => println(0 - 1)
            };
            // The in-flight ask at a crash is lost: timeout.
            match gen_actor_ask(actor,
                    |reply: Channel<Int>| -> CounterMsg {
                        return CounterMsg::AskBoom(reply);
                    }, 300) {
                Some(v) => println(v),
                None => println("timeout")
            };
            println(gen_actor_tell(actor, CounterMsg::Inc));
            match gen_actor_ask(actor,
                    |reply: Channel<Int>| -> CounterMsg {
                        return CounterMsg::Get(reply);
                    }, 2000) {
                Some(v) => println(v),
                None => println(0 - 1)
            };
            let report = supervisor_shutdown(sup);
            println(report.total_restarts);
            println(report.outcome_code);
        },
        Err(reason) => println(reason)
    };
    return 0;
}
""", ["true", "true", "true", "3", "true", "true", "true", "2",
      "timeout", "true", "1", "2", "0"]),

    ("gen_actor_spawn_close", """
enum Msg { Add(Int), Get(Channel<Int>) }
struct State { total: Int }
fn main() -> Int {
    let (actor, done) = gen_actor_spawn(16,
        || -> State { return State { total: 0 }; },
        |state: &mut State, msg: Msg| -> ActorFlow {
            match msg {
                Add(v) => {
                    state.total += v;
                    return ActorFlow::Continue;
                },
                Get(reply) => {
                    reply.send(state.total);
                    return ActorFlow::Continue;
                },
            };
        });
    println(gen_actor_tell(actor, Msg::Add(20)));
    println(gen_actor_tell(actor, Msg::Add(22)));
    match gen_actor_ask(actor, |reply: Channel<Int>| -> Msg {
            return Msg::Get(reply);
        }, 2000) {
        Some(v) => println(v),
        None => println(0 - 1)
    };
    println(gen_actor_close(actor));
    println(gen_actor_tell(actor, Msg::Add(1)));
    match done.join() {
        Normal => println("normal"),
        Failed(reason) => println(reason)
    };
    return 0;
}
""", ["true", "true", "42", "true", "false", "normal"]),

    # ---- structured concurrency ----
    ("scope_collect_all", """
fn main() -> Int {
    let outcome = scope_run(ScopeMode::CollectAll,
        |scope: TaskScope<Int>| -> TaskExit<Int> {
            var i = 0;
            while i < 5 {
                let n = i;
                scope_spawn(scope, |token: CancelToken| -> TaskExit<Int> {
                    sleep_ms(10 * (5 - n));
                    if n == 1 || n == 3 {
                        return TaskExit::Failed("bad " + to_string(n));
                    }
                    return TaskExit::Done(n * 10);
                });
                i += 1;
            }
            return TaskExit::Done(0);
        });
    println(outcome.results.len());
    println(outcome.results[0].0);
    println(outcome.results[0].1);
    println(outcome.results[1].1);
    println(outcome.results[2].1);
    println(outcome.errors.len());
    println(outcome.errors[0].0);
    println(outcome.errors[0].1);
    println(outcome.errors[1].1);
    println(outcome.cancelled);
    println(outcome.was_cancelled);
    return 0;
}
""", ["3", "0", "0", "20", "40", "2", "1", "bad 1", "bad 3",
      "0", "false"]),

    ("scope_fail_fast", """
fn main() -> Int {
    let outcome = scope_run(ScopeMode::FailFast,
        |scope: TaskScope<Int>| -> TaskExit<Int> {
            scope_spawn(scope, |token: CancelToken| -> TaskExit<Int> {
                sleep_ms(20);
                return TaskExit::Failed("first failure");
            });
            var i = 0;
            while i < 3 {
                scope_spawn(scope, |token: CancelToken| -> TaskExit<Int> {
                    while !token.is_cancelled() { sleep_ms(1); }
                    return TaskExit::Cancelled;
                });
                i += 1;
            }
            return TaskExit::Done(0);
        });
    println(outcome.results.len());
    println(outcome.errors.len());
    println(outcome.errors[0].1);
    println(outcome.cancelled);
    println(outcome.was_cancelled);
    return 0;
}
""", ["0", "1", "first failure", "3", "true"]),

    ("scope_nested_and_body_failure", """
fn main() -> Int {
    let outcome = scope_run(ScopeMode::CollectAll,
        |scope: TaskScope<Int>| -> TaskExit<Int> {
            scope_spawn(scope, |token: CancelToken| -> TaskExit<Int> {
                var i = 0;
                while i < 3 {
                    let n = i;
                    scope_spawn(scope, |t2: CancelToken| -> TaskExit<Int> {
                        return TaskExit::Done(100 + n);
                    });
                    i += 1;
                }
                return TaskExit::Done(1);
            });
            return TaskExit::Done(0);
        });
    println(outcome.results.len());
    println(outcome.results[0].1);
    println(outcome.results[3].1);
    let failed = scope_run(ScopeMode::CollectAll,
        |scope: TaskScope<Int>| -> TaskExit<Int> {
            scope_spawn(scope, |token: CancelToken| -> TaskExit<Int> {
                while !token.is_cancelled() { sleep_ms(1); }
                return TaskExit::Cancelled;
            });
            return TaskExit::Failed("body failed");
        });
    println(failed.errors.len());
    println(failed.errors[0].0);
    println(failed.errors[0].1);
    println(failed.cancelled);
    println(failed.was_cancelled);
    return 0;
}
""", ["4", "1", "102", "1", "-1", "body failed", "1", "true"]),

    ("scope_external_cancel", """
fn main() -> Int {
    let scope: TaskScope<Int> = scope_new(ScopeMode::CollectAll);
    var i = 0;
    while i < 4 {
        scope_spawn(scope, |token: CancelToken| -> TaskExit<Int> {
            while !token.is_cancelled() { sleep_ms(1); }
            return TaskExit::Cancelled;
        });
        i += 1;
    }
    sleep_ms(50);
    println(scope_is_cancelled(scope));
    println(scope_cancel(scope));
    println(scope_cancel(scope));
    let outcome = scope_join(scope);
    println(outcome.cancelled);
    println(outcome.errors.len());
    println(outcome.was_cancelled);
    return 0;
}
""", ["false", "true", "false", "4", "0", "true"]),

    # ---- stress ----
    ("stress_many_crashing_children", HELPERS + """
fn main() -> Int {
    let total_attempts = counter_new();
    var specs: List<ChildSpec> = [];
    var i = 0;
    while i < 20 {
        let crashes = i % 3;
        let mine = counter_new();
        let id = "child-" + to_string(i);
        specs.push(child_spec(id, |token: CancelToken| -> ChildExit {
            counter_next(total_attempts);
            let v = counter_next(mine);
            if v < crashes { return ChildExit::Failed("boom"); }
            return run_until_cancelled(token);
        }, RestartType::Permanent, 2000));
        i += 1;
    }
    match supervisor_start(
        supervisor_config(RestartStrategy::OneForOne, 100, 10000), specs) {
        Ok(sup) => {
            // Sum of i%3 for i in 0..20 is 19 restarts, 39 starts.
            let deadline = time_ms() + 8000;
            var settled: Bool = false;
            while time_ms() < deadline && !settled {
                let infos = supervisor_which_children(sup);
                var restarts: Int = 0;
                var running: Int = 0;
                var j = 0;
                while j < infos.len() {
                    restarts += infos[j].restarts;
                    if infos[j].running { running += 1; }
                    j += 1;
                }
                if restarts == 19 && running == 20 {
                    settled = true;
                } else {
                    sleep_ms(2);
                }
            }
            println(settled);
            println(counter_peek(total_attempts));
            let report = supervisor_shutdown(sup);
            println(report.total_restarts);
            println(report.timed_out);
            println(report.children.len());
        },
        Err(reason) => println(reason)
    };
    return 0;
}
""", ["true", "39", "19", "0", "20"]),

    ("stress_gen_actor_message_loss", HELPERS + """
enum Msg { Inc, Get(Channel<Int>), Boom }
struct State { count: Int }
fn main() -> Int {
    let actor: GenActor<Msg> = gen_actor_new(1024);
    let spec = child_spec("counter",
        gen_actor_child(actor,
            || -> State { return State { count: 0 }; },
            |state: &mut State, msg: Msg| -> ActorFlow {
                match msg {
                    Inc => {
                        state.count += 1;
                        return ActorFlow::Continue;
                    },
                    Get(reply) => {
                        reply.send(state.count);
                        return ActorFlow::Continue;
                    },
                    Boom => {
                        return ActorFlow::Crash("boom");
                    },
                };
            }),
        RestartType::Permanent, 1000);
    match supervisor_start(
        supervisor_config(RestartStrategy::OneForOne, 100, 10000), [spec]) {
        Ok(sup) => {
            var i = 1;
            while i <= 500 {
                gen_actor_tell(actor, Msg::Inc);
                if i % 100 == 0 && i < 500 {
                    gen_actor_tell(actor, Msg::Boom);
                }
                i += 1;
            }
            // Ordered after every tell: exactly the 100 Incs
            // since the last crash, none of the queued ones lost.
            match gen_actor_ask(actor, |reply: Channel<Int>| -> Msg {
                    return Msg::Get(reply);
                }, 5000) {
                Some(v) => println(v),
                None => println(0 - 1)
            };
            let report = supervisor_shutdown(sup);
            println(report.total_restarts);
        },
        Err(reason) => println(reason)
    };
    return 0;
}
""", ["100", "4"]),

    ("stress_scope_many_tasks", """
fn main() -> Int {
    let outcome = scope_run(ScopeMode::CollectAll,
        |scope: TaskScope<Int>| -> TaskExit<Int> {
            var i = 0;
            while i < 100 {
                let n = i;
                scope_spawn(scope, |token: CancelToken| -> TaskExit<Int> {
                    if n % 10 == 0 {
                        return TaskExit::Failed("bad");
                    }
                    return TaskExit::Done(n);
                });
                i += 1;
            }
            return TaskExit::Done(0);
        });
    println(outcome.results.len());
    println(outcome.errors.len());
    var sum: Int = 0;
    var i = 0;
    while i < outcome.results.len() {
        sum += outcome.results[i].1;
        i += 1;
    }
    // Sum 0..100 minus multiples of 10 (0+10+...+90=450).
    println(sum);
    return 0;
}
""", ["90", "10", "4500"]),
]

REJECT = [
    ("actor_bound",
     "actor A<T: Foo> { x: T }\nfn main() -> Int { return 0; }",
     "E002", "trait bounds on actor type parameters are not supported"),
    ("actor_dup_param",
     "actor A<T, T> { x: T }\nfn main() -> Int { return 0; }",
     "E002", "duplicate type parameter `T` in actor `A`"),
    ("actor_self_param",
     "actor A<Self> { x: Int }\nfn main() -> Int { return 0; }",
     "E002", "collides with the actor's own name or `Self`"),
    ("actor_get_moves_t",
     "actor A<T> { x: T, fn get(self: &Self) -> T { return self.x; } }\n"
     "fn main() -> Int { return 0; }",
     "E201", "cannot move field `x` out of a borrowed value"),
    ("actor_wrong_tell_type",
     "actor A<T> { x: T, fn put(self: &mut Self, v: T) -> Unit { self.x = v; } }\n"
     "fn main() -> Int { let (a, d) = A::spawn(2, 1); a.put(\"s\"); return 0; }",
     "E102", "type mismatch in argument: expected Int, found String"),
    ("actor_generic_method",
     "actor A<T> { x: T, fn f<U>(self: &Self, v: U) -> Unit { } }\n"
     "fn main() -> Int { return 0; }",
     "E002", "generic actor methods are not supported"),
    ("actor_spawn_wrong_init",
     "actor A<T> { x: T, y: Int, fn put(self: &mut Self, v: T) -> Unit { self.x = v; } }\n"
     "fn main() -> Int { let (a, d) = A::spawn(2, 1, \"s\"); return 0; }",
     "E102", "type mismatch in argument: expected Int, found String"),
    ("child_spec_wrong_factory",
     "fn main() -> Int { let s = child_spec(\"x\", "
     "|token: CancelToken| -> Int { return 1; }, "
     "RestartType::Permanent, 100); return 0; }",
     "E102", "type mismatch"),
    ("scope_spawn_wrong_exit",
     "fn main() -> Int { let scope: TaskScope<Int> = scope_new(ScopeMode::FailFast); "
     "scope_spawn(scope, |token: CancelToken| -> TaskExit<String> { "
     "return TaskExit::Done(\"x\"); }); return 0; }",
     "E102", "type mismatch"),
    ("gen_actor_wrong_message",
     "enum M { Inc }\n"
     "fn main() -> Int { let a: GenActor<M> = gen_actor_new(4); "
     "gen_actor_tell(a, 42); return 0; }",
     "E102", "type mismatch"),
]


def main():
    with tempfile.TemporaryDirectory() as td:
        for name, src, expected in VALID:
            run_yev(td, name, src, expected)
        for name, src, code, fragment in REJECT:
            check_reject(td, name, src, code, fragment)
        run_panic(td, "generic_actor_ask_after_stop", """
actor Store<T> {
    value: T,
    fn echo(self: &Self, v: T) -> T { return v; }
}
fn main() -> Int {
    let (s, done) = Store::spawn(2, "x");
    s.stop();
    done.join();
    println(s.echo("y"));
    return 0;
}
""", "actor `Store` stopped before answering `echo`")
    print(f"SUPERVISION TESTS PASSED ({PASS} checks)")


if __name__ == "__main__":
    main()
