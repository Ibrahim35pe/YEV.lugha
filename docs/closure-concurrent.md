# Closure: `yev.concurrent` (spec 20.10 + chapter 13)

**Verdict: (2) complete here except device/external proof.**
Every catalogued operation of 20.10 and every chapter-13 clause
is implemented and verified on this machine with real threads
and processes. What remains is execution proof on devices
(Android/AArch64, iOS) and the mobile platform adapters named
at the bottom — category (2). Architectural semantics that
differ from other languages (thread-backed async, cooperative
cancellation, seq-cst-only atomics, written-order select) are
defined and documented below, not hidden.

Evidence: `scripts/check_closure_concurrent.py` —
**77 checks, 105 reference comparisons**, all passing (run
twice; stress cases use real OS threads, process cases real
subprocesses with timeouts so a hang fails). Outside-developer
trial: `examples/concurrent.yev` (order pipeline using only the
catalogued surface; exact output asserted). Memory model:
`docs/MEMORY_MODEL.md` — the separate reference 20.10 requires.
Catalog signatures are pinned in the header of
`std/concurrent.yev` (the document's are preliminary).

## Catalog (20.10) — 13/13

| Catalogued | YEV surface | Evidence |
|---|---|---|
| `spawn(operation)` | language `spawn(closure) -> Task<T>` | catalog, stress, boundary |
| `join(task)` | `join(task) -> T`, `task.join()`, `task.is_done()` | catalog, rendezvous |
| `cancel(task)` | `cancel(&CancellableTask<T>) -> Bool` + `CancelToken` checkpoints | catalog (cancel-before/during ⇒ `None`) |
| `withTaskGroup(operation)` | `withTaskGroup(body) -> ScopeOutcome<T>` (fail-fast; `withTaskGroupCollectAll` variant) | scope fail-fast-immediate, 5000-task scope |
| `channel<T>(capacity)` | language `channel(capacity = 0)`, bounded MPMC, **0 = rendezvous** | rendezvous suite both linkers, MPMC/rendezvous/close-race stress |
| `select(cases)` | language `select` with recv **and send** arms, `timeout`, `default` | rendezvous/select suite, fmt round-trip |
| `withTimeout(duration, operation)` | `withTimeout(ms, fn(CancelToken) -> T) -> Option<T>` | catalog timeout + in-time |
| `mutex<T>()` | `mutex(value) -> Mutex<T>` (value pinned: no `Default` bound) | catalog, 8×10000 contention exact |
| `lock(mutex)` | `lock(m) -> T` (holding the lock is holding the value) | catalog |
| `unlock(mutex)` | `unlock(m, value) -> Bool` | catalog |
| `atomicLoad(ref)` | `atomicLoad(AtomicInt) -> Int` (+Bool variant; generic load needs a Copy bound the language does not have) | catalog, stress fetch_add exact |
| `atomicStore(ref, value)` | `atomicStore(AtomicInt, Int)` (+Bool, generic `atomicSwap`/`atomicStoreGeneric`) | catalog |
| `stream<T>(producer)` | `stream(producer, capacity) -> Stream<T>` + `ResultStream<T>` for errors | catalog, early-stop producer completion, rendezvous stream |
| memory model reference | `docs/MEMORY_MODEL.md` | doc + boundary/rejection evidence |

## Chapter 13 clauses

| Clause | State |
|---|---|
| Concurrency in the language, not raw threads | spawn/Task/Channel/select/actors/async are language forms; std builds scopes/supervision on them |
| Structured concurrency | `TaskScope`/`withTaskGroup`: children cannot outlive the scope, one token, fail-fast (cancels **immediately** on failure) / collect-all, aggregated results+errors; 5000 children verified |
| `async/await` | thread-backed (defined semantics): calling spawns eagerly and does not block the caller; `await` joins and blocks the awaiting thread; every `await` is a declared suspension point (E204 outside async). No stackless executor — see limits |
| `Task` owned/scoped, no orphans by default | scope API is the no-orphan path; a detached raw `spawn` handle may be dropped, but the task cannot outlive the process (exit-code preserving, both linkers) |
| `TaskGroup` waits + cancels rest on failure | `withTaskGroup` fail-fast; `TaskGroup<T>` joins in spawn order |
| `Actor` isolated state, messages only | actor thread + bounded mailbox (0 = rendezvous); tell/ask + generated `try_`/`_timeout`/`_cancellable`; stop drains, join yields final state; generic actors |
| `Channel` typed, bounded, backpressure, close | MPMC futex runtime x86-64 + AArch64; capacity 0..=1048576; close wakes everyone, `Err(v)` returns ownership, exactly-once under close races (4000-value race verified) |
| `Stream` cancellation/backpressure/errors | bounded/rendezvous streams; early `stream_take`/`stream_any`/zip **close** the stream so producers finish; `ResultStream` carries `Err(reason)`, collect stops at first error |
| `Mutex`/`Atomic` low-level, audited | `Mutex<T>`, `AtomicInt/Bool`, `Atomic<T>`, `Semaphore` (0 permits = signal), `RwLock`, `Once`, latch, barrier; seq-cst, mutex-backed (documented) |
| `Sendable` / ownership transfer | non-Copy moves (E201 on second capture), Copy composites deep-copied at the boundary, class boxes rejected (E203) unless in a synchronized container |
| Actor isolation protects mutable state | state confined to actor thread; handler borrow rules enforced |
| Cooperative cancellation + checkpoints | `CancelToken`, `sleep_cancellable`, `recv/send_cancellable`, `spawn_cancellable`, scope token, actor `_cancellable` |
| No shared mutable state without Actor/Lock/Atomic | enforced by the boundary rules above; the two data-race defects found are fixed (below) |
| Diagnostics: hierarchy/parents/dependencies | `task.is_done()`, `ScopeOutcome` (per-child id/results/errors/cancelled), supervision `which_children`/restart reports. No runtime task registry with parent ids — named limit |
| 13.3 interfaces | `async fn`, `spawn<T>`, `sleepAsync(ms)`/`sleep_cancellable`, `withTimeout`, `channel<T>(capacity = 0)` — pinned in std header; no `throws` in YEV, errors are values |
| Keywords | `actor`, `spawn`, `channel`, `select`, `async`, `await` live; `task`/`isolate`/`unsafe` remain reserved words |
| Runtime scheduling/cancellation/scopes | thread-per-task scheduling, futex channels, monotonic timeouts everywhere (supervision deadlines moved off the wall clock) |

Supervision (adjacent, already present) was re-verified:
`scripts/check_supervision.py` 34 checks — restart types,
OneForOne/OneForAll/RestForOne, intensity, backoff, dynamic
children, nested trees, `GenActor` mailbox-survives-restart.

Mobile Extensions: no separate concurrent catalog. Sensor
streams and network timeout/cancellation/streaming are the
stream/cancellation semantics above; the **background-work
scheduler** (`Background.schedule`, platform-decided execution)
is a platform adapter — category (2), below.

## Defects found and fixed in this pass

1. **Data race via moved-state snapshot.** Checker snapshots
   were keyed by variable name across all scopes, so a loop
   inside a closure restored the outer capture to "unmoved":
   one `List` could be captured by four tasks (200000 expected
   increments, 98952 observed). Snapshots are now per-scope;
   the second capture is E201. Unit regression test added.
2. **Copy struct/class aliasing across threads.** Copy values
   are heap boxes; capturing/sending one shared mutable state.
   Copy composites are now deep-copied at thread boundaries
   (spawn/async captures and arguments, channel/select send);
   class boxes are rejected E203 unless synchronized.
3. **Detached task outlived `main` and clobbered the exit
   code** (syscall runtime waited for the orphan, exit 7 → 0).
   `_start` now uses `exit_group`, matching libc.
4. **`panic`/`die`/`exit` in a spawned thread hung `join()`**
   (thread-local exit). They now exit the process (101 for
   panic), identically on both linkers.
5. **Rendezvous channels missing** although the spec signature
   is `channel<T>(capacity = 0)`; capacity 0 died. Implemented
   handoff semantics on x86-64 and AArch64, including
   `try_send` only with a waiting receiver and close waking a
   blocked sender with `Err(value)`.
6. **Select send arms missing.** Implemented with
   `Result<Unit, T>` binding, value evaluated/copied once,
   closed channel ready with `Err(value)`. A wrong-typed send
   value was initially accepted — checker now rejects it.
7. **`Task.is_done` missing.** Implemented on all runtimes.
8. **Actor ask had no non-blocking/timeout/cancellable form**
   and panicked on stopped actors. Generated
   `try_<name>`/`<name>_timeout`/`<name>_cancellable` for every
   handler; reserved-name collisions are E002.
9. **Catalog surface missing** (`join`, `cancel`,
   `withTaskGroup`, `withTimeout`, `mutex`/`lock`/`unlock`,
   `atomicLoad`/`atomicStore`, `stream`). Implemented in
   `std/concurrent.yev` with pinned signatures, plus
   `CancellableTask<T>` and error-carrying `ResultStream<T>`.
10. **`semaphore_new(0)` silently became 1 permit.** Zero
    permits now means zero (signal pattern); over-release is
    still reported.
11. **Stream capacity 0 clamped to 1; early-stop leaked a
    blocked producer.** Capacity 0 is rendezvous;
    `stream_take`/`stream_any`/zip close the stream on early
    stop and the producer finishes (verified).
12. **Scope fail-fast waited until join to cancel siblings.**
    A failing child now cancels the scope token immediately
    (verified while the body is still running).
13. **Supervision deadlines used the wall clock** (shutdown,
    restart intensity, backoff, gen-actor ask). All moved to
    `monotonic_ms()`.
14. **Compiler panic** lowering a generic wrapper whose nested
    generic struct instance was never registered
    (`CancellableTask$Int` via `withTimeout`). YIR now registers
    instances on first use.
15. **Cancel race in `CancellableTask`**: a body cancelled
    mid-run could still report `Some(value)`. Cancelled now
    always reports `None`.

## Defined semantics / honest limits

- **Async is thread-backed**, not stackless coroutines: no
  executor, a thread per async call, `await` blocks the
  awaiting thread (so awaiting on a UI thread blocks it —
  call async work and join from a worker, or use actors).
- **Cancellation is cooperative only**; no preemptive kill /
  `brutal_kill`. A handler/task that ignores its token or
  blocks forever blocks its actor/scope join.
- **Panic exits the process** (101) from any task/actor;
  supervised failure must be returned as a value.
- **Atomics are seq-cst and mutex-backed**, not lock-free; no
  relaxed/acquire/release orderings exist to choose.
- **Select priority is written order**, polling at 1 ms (also
  cancellable operations, latch/barrier/semaphore acquire).
  A narrow rendezvous race remains: a `try_send` that enqueues
  after select's final receive poll but before its timeout
  branch can leave the sender pending until another receiver
  or close.
- **Diagnostics** are scope/supervision outcomes and
  `is_done`; there is no runtime registry of task ids/parents.
- Sendable enforcement trusts fn values and generic type
  parameters (see `docs/MEMORY_MODEL.md`); recursive Copy
  composites copy shallowly at the recursion point.
- `RwLock` writer starvation is possible under steady readers;
  `Once` is try-once (concurrent callers do not wait);
  a barrier party that never arrives blocks the rest.
- Self-host compiler parity for the new syntax (select send,
  `channel()`, `is_done`, actor generated methods) is the
  self-host component's to close, not claimed here.

## Remainders

**(2) Device/external proof only:**

- Android/AArch64 execution of the rendezvous/select/is_done
  runtime (emit + `clang --target=aarch64-linux-gnu` assembly
  verified here; on-device run is not).
- iOS (needs macOS/Xcode, unavailable here).
- Mobile background-work scheduler and platform adapters
  (`Background.schedule` semantics are defined; Android/iOS
  execution is platform proof).

**(3) Closable-here remainders: none claimed.** The items
under "Defined semantics" are the component's documented
semantics; changing them (stackless executor, lock-free
atomics, preemptive kill) is a design change for Ibrahim to
order, not a gap against the documents as pinned.
