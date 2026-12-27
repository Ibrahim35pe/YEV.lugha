# YEV supervision trees, structured concurrency, generic actors

أشجار الإشراف والتزامن المهيكل والممثلون العامّون: معايير معلنة
قبل التنفيذ، من وثيقة YEV (فصل التزامن) ومساواة المنافسين
(Erlang/OTP supervisor، Akka، Kotlin coroutines structured
concurrency)، وتصنيف صادق في النهاية.

Criteria declared before implementation, from the YEV
specification's concurrency chapter and competitor parity
(Erlang/OTP `supervisor`, Akka supervision, Kotlin coroutines
structured concurrency). The honest classification is at the
end; nothing below is claimed beyond what the check script
actually runs.

## Ground rules forced by the language as it is

These are stated up front because they shape every semantic
choice:

- A YEV `panic` exits the whole process (exit 101) when it
  is uncaught in main or a plain spawned thread. Since
  closure batch 27-a, a panic (or runtime failure) inside an
  actor handler or a supervised child is recovered: the
  actor stops with `failure_message()` set, and a child
  reports `ChildExit::Failed("panic: <message>")` and
  restarts under the usual rules. Children may still report
  failure as a value (`ChildExit::Failed(reason)`), exactly
  as an Erlang child exits with a non-`normal` reason.
- Shutdown is cooperative by default: the supervisor
  cancels the child's `CancelToken` and waits a per-child
  grace period (`shutdown_ms`). A child that ignores its
  token past the grace period is reported as timed out and
  abandoned (its late exit is ignored by generation), never
  silently waited on forever and never claimed dead. Since
  closure batch 27-a, `child_spec_brutal_kill` gives
  Erlang's `brutal_kill`: the child thread is terminated at
  its next safepoint (loop iteration, function entry,
  interrupted sleep) and reported as
  `Failed("brutal_kill")`; a child blocked in a
  channel/socket/file call is killed when that call returns,
  and the supervisor waits at most 5000 ms before counting
  it timed out. Actors expose the same operation as
  `handle.brutal_kill()`.
- Fn values are move-only and not `Copy`. A restartable child
  factory is therefore held in a capacity-1 channel (the same
  idiom as `Mutex<T>` in `std/concurrent.yev`): the running
  child takes it out and returns it before reporting its exit,
  so a restart always has the factory.
- Generic classes (and extending them, `@derive` on extended
  classes, `super(...)` chaining) are blocked awaiting
  Ibrahim's explicit confirmation and are not touched.
  Generic actors below need only generic structs/enums/fns,
  which already exist.

## Criteria

### Generic actors (`actor Name<T, ...>`)

1. `actor Store<T> { value: T, fn put(self: &mut Self, v: T)
   -> Unit, fn echo(self: &Self, v: T) -> T }` declares a
   generic actor; fields and handler signatures may use the
   type parameters, several parameters allowed.
2. `Store::spawn(capacity, init...)` infers the type arguments
   from the initial field values (the final-state type cannot
   be named in an annotation, so inference must not require
   one); tell returns `Bool`, ask returns the reply type,
   `stop`/`is_stopped`/`mailbox_len`/`mailbox_capacity` work,
   and `join` yields the final state with fields readable.
3. Two instantiations (`Store<String>`, `Store<Int>`) coexist
   in one program with independent mailboxes and states.
4. Rejection, with named diagnostics: trait bounds on actor
   type parameters, duplicate type parameters, a parameter
   named `Self` or the actor's own name, generic handler
   methods, wrong-typed tell/ask arguments.
5. Associated functions on generic types in general
   (`Box::new("hi")`) infer type arguments from the expected
   type or the arguments; this is the mechanism criterion 2
   rests on, so it is tested directly too.
6. Named limit, shared with generic structs: the language has
   no `Copy` bound, so a handler cannot move a `T` field out
   of borrowed `self` (`fn get(self: &Self) -> T { return
   self.value; }` is rejected E201). Handlers may store,
   replace, echo and compute over `T` values they own.

### Supervision trees (`std/supervision.yev`, written in YEV)

7. Child specs: unique `id`, start factory
   `fn(CancelToken) -> ChildExit`, restart type
   (`Permanent` = restart after any exit, `Transient` =
   restart only after `Failed`, `Temporary` = never restart;
   Erlang's three restart types), per-child shutdown grace.
   Duplicate ids and invalid configuration are rejected at
   start (`Result::Err`), and dynamic add of a duplicate id
   returns `false`.
8. Restart strategies (Erlang's three): `OneForOne` restarts
   only the failed child; `OneForAll` terminates and restarts
   every child; `RestForOne` terminates and restarts the
   failed child plus those started after it. Siblings
   terminated for a strategy restart are shut down in reverse
   start order and restarted in start order.
9. Restart intensity: more than `max_restarts` child restarts
   within `period_ms` (sliding window, each restarted child
   counts once) escalates — the supervisor terminates all
   children in reverse order and itself terminates with
   outcome `IntensityExceeded`, so a parent supervisor can
   restart it. Optional exponential restart backoff
   (`backoff_ms`, capped by `backoff_max_ms`, Akka-style);
   a shutdown during backoff cancels the pending restart.
10. Lifecycle: children start in spec order; shutdown
    terminates in reverse order, each with its grace period;
    dynamic `add_child`/`remove_child` while running;
    `which_children` reports id/running/restart count/
    generation in start order; `supervisor_wait` returns the
    final report to any number of waiters, including after
    termination; operations on a terminated supervisor return
    `false`/empty instead of hanging.
11. Trees: a supervisor runs as a child of another supervisor
    (`supervisor_run_as_child`): intensity escalation inside
    becomes `Failed` to the parent, parent shutdown cancels
    the token and the nested supervisor shuts its children
    down before returning `Normal`.
12. Supervised generic actor (`GenActor<S, M>`): state type
    `S` and message type `M` are parameters; the mailbox
    survives restart, state is re-initialized fresh, messages
    queued before/during the crash are handled after restart
    in order, and the one message being handled when the
    handler reports `Crash` is consumed and lost
    (at-most-once for the in-flight message; its ask, if any,
    times out — `gen_actor_ask` takes a timeout and returns
    `Option<R>`, Akka-style). Tell to a full mailbox blocks
    (backpressure); tell after the mailbox is closed returns
    `false`.

### Structured concurrency (`TaskScope<T>` in `std/concurrent.yev`)

13. Scoped tasks cannot outlive the scope: `scope_join`
    returns only after every task spawned into the scope —
    including tasks spawned by tasks — has finished;
    `scope_run(mode, body)` runs a body that spawns into the
    scope and joins before returning, so no task escapes the
    call.
14. Cancellation propagation: one scope token; cancelling the
    scope (or, in `FailFast` mode, the first task failure)
    cancels every sibling cooperatively. In `CollectAll`
    mode (Kotlin `supervisorScope`) a failure does not cancel
    siblings. A task that ignores its token delays the join;
    it is never claimed cancelled.
15. Error aggregation: the outcome carries every task's
    result or failure with its spawn id, results and errors
    each in spawn order, plus how many tasks reported
    `Cancelled` and whether the scope token was cancelled.
    `scope_run`'s body failure is aggregated as id `-1`.
16. Stress: many crashing children restarted under intensity
    limits with no message loss beyond criterion 12's stated
    semantics; a supervisor tree under repeated crashes; a
    scope with many tasks where one fails fast and siblings
    observe cancellation. All runs are timeout-guarded in the
    check script, so a hang fails instead of blocking.

## Implementation

- **Generic actors** are a parser desugar extension
  (`src/parser.rs`): the generated state/message/handle types
  and the run loop carry the actor's type parameters, so the
  checker/YIR/codegen see ordinary generic structs, enums and
  functions. Two checker gaps had to close for this to work at
  all, and both are general fixes, not actor special cases:
  associated functions on generic types now infer type
  arguments from the expected type or the arguments
  (`Store::spawn(8, "init", 0)`, `Box::new("hi")`), recording
  the concrete owner for YIR; and substituted signature types
  are materialized, so a final state (or a `Box<Int>` returned
  from a generic function) has fields and correct copyability.
  Method lookup also resolves `$`-containing generated owner
  names through the generic-instance registry instead of
  splitting on `$`. The self-hosted parser/checker
  (`selfhost/parser.yev`, `selfhost/checker.yev`) accept and
  reject the same generic-actor programs, spawn inference
  included.
- **Supervision** is `std/supervision.yev` (the 79th `std/`
  unit, written in YEV on channels/`CancelToken`/`spawn` plus
  `Mutex` from `std/concurrent.yev`): one supervisor thread
  polling control/exit channels, child wrapper threads that
  return the factory before reporting exit, generation-tagged
  exit reports so abandoned incarnations cannot confuse a
  restart, and a report stored in a mutex so any number of
  waiters can read it after termination.
- **Structured concurrency** is `TaskScope<T>` appended to
  `std/concurrent.yev`: pending-count + results channel, one
  scope token, fail-fast/collect-all modes, outcome aggregated
  in spawn order.
- **Verification**: `scripts/check_supervision.py` —
  34 acceptance/rejection/panic checks in
  `tests/supervision/supervision.py` (every program compiled
  and run natively, timeout-guarded; stress: 20 crashing
  children restarted exactly 19 times with 39 starts, 500
  messages across 4 actor crashes with exactly the 100
  post-crash increments counted, 100 scope tasks with 10
  failures aggregated) plus the outside-developer trial
  `examples/supervision.yev`. `cargo test` 59/59, fmt clean,
  clippy clean, `scripts/check_lang_wave.py` 60/60, selfhost3
  differential suite green including the new generic-actor
  cases.

## Classification (honest)

- **Generic actors: complete against criteria 1–5**, with the
  criterion-6 limit (no `Copy` bound in the language, so no
  moving a `T` field out of borrowed `self`; same limit as
  generic structs). Not blocked by generic classes: actors
  desugar to generic structs/enums, which already existed.
- **Supervision trees: complete against criteria 7–12** as
  declared. Since closure batch 27-a a panicking child is
  recovered as `ChildExit::Failed("panic: ...")` and
  `child_spec_brutal_kill` terminates at the next safepoint;
  cooperative shutdown with a grace timeout remains the
  default, and after a
  shutdown timeout the next incarnation waits for the
  abandoned one to return the factory. No `simple_one_for_one`
  template children (dynamic add of full specs covers the use
  case), no child restart delay jitter, no supervisor
  `terminate_child`/`restart_child` by id beyond remove/add.
- **Structured concurrency: complete against criteria
  13–15**, cooperative cancellation only; results buffered
  4096-deep before backpressure; spawning from outside during
  a join is misuse.
- Against the specification documents as a whole this remains
  **partial**, like every other chapter: the documents'
  concurrency chapter in full (and the 0-of-31 complete
  counter) does not move on the strength of one track.
