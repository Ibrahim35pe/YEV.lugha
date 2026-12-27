# `std/supervision.yev`

YEV standard library: supervision trees and generic actors
(written in YEV; criteria and honest limits in
docs/SUPERVISION.md).

A supervisor owns child specs and restarts children that exit,
Erlang/OTP style:

let config = supervisor_config(RestartStrategy::OneForOne, 3, 5000);
let spec = child_spec("worker", |token: CancelToken| -> ChildExit {
// ... work until done, failed, or token.is_cancelled() ...
return ChildExit::Normal;
}, RestartType::Permanent, 1000);
match supervisor_start(config, [spec]) {
Ok(sup) => { let report = supervisor_shutdown(sup); },
Err(reason) => println(reason)
};

Semantics that matter:
* A child reports failure by returning ChildExit::Failed.
Since closure batch 27-a a child that panics (or hits a
runtime failure) is recovered by the wrapper and
reported as Failed("panic: <message>"), so it restarts
under the same rules instead of exiting the process.
* Shutdown is cooperative: the child's CancelToken is
cancelled and the supervisor waits shutdown_ms. A child
that ignores its token is reported timed out and
abandoned (its late exit is ignored). A
child_spec_brutal_kill child instead gets Erlang's
brutal_kill: no grace period, the child thread is
terminated at its next safepoint (loop iteration,
function entry, interrupted sleep) and reported as
Failed("brutal_kill"); the supervisor waits up to
5000 ms for that exit before counting it timed out
(a child blocked in a channel/socket/file call is
killed when the call returns).
* Restart intensity: more than max_restarts child restarts
within period_ms escalates -- all children are terminated
and the supervisor itself terminates with outcome
SUP_INTENSITY_EXCEEDED, ready for a parent to restart it
(supervisor_run_as_child builds the tree).
* GenActor<S, M> is a generic actor whose mailbox survives
restart: queued messages are handled after restart with
fresh state; the message being handled when the handler
returns Crash is consumed and lost (at-most-once), so
asks take a timeout and return Option<R>.

The supervisor loop itself still polls its control/exit
channels with sleep_ms(1) (it also owns restart timers, and
processes at most one exit and one control message per
pass, so neither can starve the other); that costs up to a
millisecond of latency, never correctness. Everything
waiting *on* the supervisor or an actor blocks instead
(closure batch 14): supervisor_wait and the reply waits
block on a done channel closed at termination, the actor
loop blocks in recv_cancellable, and asks select on their
reply channel -- no 1 ms polling, no wakeup races.

## Status

**(3) not yet complete in the documents' full sense** — component `supervision`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/supervision.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/supervision.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/supervision.yev (see docs/std/supervision.md).
// Build and run: yevc run examples/std/supervision.yev
// Expected stdout:
// child=worker
// max_restarts=3
import "../../std/supervision.yev";

fn worker(token: CancelToken) -> ChildExit {
    return ChildExit::Normal;
}

fn main() -> Int {
    let spec = child_spec("worker", worker, RestartType::Permanent, 1000);
    println("child=" + spec.id);
    let config = supervisor_config(RestartStrategy::OneForOne, 3, 60000);
    println("max_restarts=" + to_string(config.max_restarts));
    return 0;
}
```

Output:

```output
child=worker
max_restarts=3
```

## Types

- `enum RestartStrategy`
- `enum RestartType`
- `enum ChildExit`
- `struct ChildSpec`
- `struct SupervisorConfig`
- `struct ChildInfo`
- `struct SupReport`
- `enum SupControl`
- `struct Supervisor`
- `struct SupExit`
- `struct SupChild`
- `struct SupState`
- `struct ChildTemplate`
- `enum ActorFlow`
- `struct GenActor`
- `struct GenActorStats`
- `struct SupCounts`

## Constants

`SUP_SHUTDOWN`, `SUP_INTENSITY_EXCEEDED`, `SUP_AUTO_SHUTDOWN`, `SUP_AUTO_NEVER`, `SUP_AUTO_ANY_SIGNIFICANT`, `SUP_AUTO_ALL_SIGNIFICANT`, `SUP_STRATEGY_ONE_FOR_ONE`, `SUP_STRATEGY_ONE_FOR_ALL`, `SUP_STRATEGY_REST_FOR_ONE`, `SUP_RESTART_PERMANENT`, `SUP_RESTART_TRANSIENT`, `SUP_RESTART_TEMPORARY`

## Functions

50 top-level functions. Methods on the types above are documented by their declarations in `std/supervision.yev` and by `yevc doc std/supervision.yev`.

```text
fn child_spec(id: String, start: fn(CancelToken) -> ChildExit, restart: RestartType, shutdown_ms: Int) -> ChildSpec
fn supervisor_config(strategy: RestartStrategy, max_restarts: Int, period_ms: Int) -> SupervisorConfig
fn supervisor_config_backoff(strategy: RestartStrategy, max_restarts: Int, period_ms: Int, backoff_ms: Int, backoff_max_ms: Int) -> SupervisorConfig
fn sup_clone_string(s: &String) -> String
fn sup_child_index(state: &SupState, id: &String) -> Int
fn sup_info(state: &SupState) -> List<ChildInfo>
fn sup_clone_info(infos: &List<ChildInfo>) -> List<ChildInfo>
fn sup_clone_report(report: &SupReport) -> SupReport
fn sup_start_child(state: &mut SupState, i: Int) -> Unit
fn sup_terminate_child(state: &mut SupState, i: Int) -> Bool
fn sup_terminate_range(state: &mut SupState, from: Int, to: Int) -> Unit
fn sup_record_restarts(state: &mut SupState, count: Int, now: Int) -> Bool
fn sup_jitter(state: &SupState) -> Int
fn sup_backoff_delay(state: &SupState, i: Int) -> Int
fn sup_schedule_restarts(state: &mut SupState, from: Int, to: Int) -> Unit
fn sup_handle_exit(state: &mut SupState, exit: SupExit) -> Int
fn sup_finish(state: &SupState, outcome_code: Int, report: Mutex<Option<SupReport>>, done_ch: Channel<Int>) -> Unit
fn sup_loop(config: SupervisorConfig, specs: List<ChildSpec>, control: Channel<SupControl>, report: Mutex<Option<SupReport>>, done_ch: Channel<Int>) -> Unit
fn sup_validate_config(config: &SupervisorConfig) -> String
fn supervisor_start(config: SupervisorConfig, specs: List<ChildSpec>) -> Result<Supervisor, String>
fn supervisor_try_wait(sup: Supervisor) -> Option<SupReport>
fn supervisor_wait(sup: Supervisor) -> SupReport
fn supervisor_shutdown(sup: Supervisor) -> SupReport
fn sup_wait_bool_reply(sup: Supervisor, reply: Channel<Bool>) -> Bool
fn supervisor_add_child(sup: Supervisor, spec: ChildSpec) -> Bool
fn supervisor_remove_child(sup: Supervisor, id: String) -> Bool
fn supervisor_config_jitter(strategy: RestartStrategy, max_restarts: Int, period_ms: Int, backoff_ms: Int, backoff_max_ms: Int, jitter_ms: Int) -> SupervisorConfig
fn sup_send_bool_control(sup: Supervisor, msg: SupControl, reply: Channel<Bool>) -> Bool
fn supervisor_terminate_child(sup: Supervisor, id: String) -> Bool
fn supervisor_restart_child(sup: Supervisor, id: String) -> Bool
fn child_template(make: fn(String) -> ChildSpec) -> ChildTemplate
fn supervisor_start_template_child(sup: Supervisor, template: ChildTemplate, prefix: String) -> String
fn supervisor_which_children(sup: Supervisor) -> List<ChildInfo>
fn supervisor_run_as_child(config: SupervisorConfig, specs: List<ChildSpec>, token: CancelToken) -> ChildExit
fn sup_counter_add(counter: Mutex<Int>, delta: Int) -> Unit
fn gen_actor_new<M>(capacity: Int) -> GenActor<M>
fn gen_actor_tell<M>(actor: GenActor<M>, msg: M) -> Bool
fn gen_actor_try_tell<M>(actor: GenActor<M>, msg: M) -> Bool
fn gen_actor_stats<M>(actor: GenActor<M>) -> GenActorStats
fn gen_actor_close<M>(actor: GenActor<M>) -> Bool
fn gen_actor_mailbox_len<M>(actor: GenActor<M>) -> Int
fn gen_actor_ask<M, R>(actor: GenActor<M>, make: fn(Channel<R>) -> M, timeout_ms: Int) -> Option<R>
fn gen_actor_loop<S, M>(mailbox: Channel<M>, token: CancelToken, init: fn() -> S, handler: fn(&mut S, M) -> ActorFlow) -> ChildExit
fn gen_actor_loop_counted<S, M>(mailbox: Channel<M>, token: CancelToken, init: fn() -> S, handler: fn(&mut S, M) -> ActorFlow, handled: Mutex<Int>) -> ChildExit
fn gen_actor_child<S, M>(actor: GenActor<M>, init: fn() -> S, handler: fn(&mut S, M) -> ActorFlow) -> fn(CancelToken) -> ChildExit
fn gen_actor_spawn<S, M>(capacity: Int, init: fn() -> S, handler: fn(&mut S, M) -> ActorFlow) -> (GenActor<M>, Task<ChildExit>)
fn child_spec_significant(id: String, start: fn(CancelToken) -> ChildExit, restart: RestartType, shutdown_ms: Int) -> ChildSpec
fn child_spec_brutal_kill(id: String, start: fn(CancelToken) -> ChildExit, restart: RestartType) -> ChildSpec
fn supervisor_config_auto_shutdown(config: SupervisorConfig, mode: Int) -> SupervisorConfig
fn supervisor_count_children(sup: Supervisor) -> SupCounts
```
