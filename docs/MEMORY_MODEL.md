# YEV memory model and atomic ordering

The separate reference that spec 20.10 (`yev.concurrent`) requires:
"the memory model and atomic ordering are defined in a separate
reference." This is that reference. It describes the model as
implemented and tested (`scripts/check_closure_concurrent.py`),
not an aspiration.

## The short version

- **One ordering: sequentially consistent.** Every synchronization
  operation below is indivisible and all of them appear in a
  single global order consistent with each thread's program
  order. There are no relaxed / acquire / release variants to
  choose between; `atomicLoad`/`atomicStore` and every other
  atomic operation are seq-cst.
- **No shared mutable state without synchronization.** A value
  crosses a thread boundary by ownership transfer (non-Copy) or
  by deep copy (Copy composites). The only things two threads
  can both hold are synchronized handles: `Channel<T>`,
  `CancelToken`, actor handles, and the `std/concurrent.yev`
  cells built on them (`Mutex<T>`, `AtomicInt`, `Semaphore`, …).
- A program that follows those rules (which the checker enforces,
  see "Enforcement" below) is **data-race-free**: no two threads
  ever access the same mutable memory without a happens-before
  edge between them.

## Happens-before edges

Each of these orders everything before it in one thread before
everything after it in the other:

| Operation | Edge |
|---|---|
| `spawn(closure)` | spawner before spawn → task body |
| `task.join()` / `await` | task body → joiner after join |
| `ch.send(v)` → matching `ch.recv()` | sender before send → receiver after recv (the value itself is transferred/copied, see below) |
| `ch.close()` | closer → receivers that observe `None`/closed and senders woken with `Err(v)` |
| actor tell/ask enqueue → handler | sender → handler; handler reply → asker after the ask returns |
| `mutex_unlock` → next `mutex_lock` | holder → next holder (the value travels through the lock) |
| atomic operation → later atomic operation on the same cell | total order per cell, seq-cst across cells |
| `token.cancel()` → `is_cancelled()` observing true | canceller → observer |
| scope child completion → `scope_join` return | every child → joiner |
| supervisor restart | crashed child's exit → replacement child's start |

`task.is_done()` is an **observation**, not a synchronization
edge: it may report completion, but the result value and the
task's writes are only guaranteed visible after `join()`.

## What crosses a boundary

- **Non-Copy values move.** Sending a `List<Int>` through a
  channel, or capturing it into one spawned closure, transfers
  ownership; using it afterwards (or capturing it into a second
  task) is use-after-move (E201).
- **Copy composites are deep-copied at the boundary.** A plain
  struct/enum/tuple/`Option`/`Result` captured into a task or
  sent through a channel is copied field by field, so each task
  mutates its own snapshot and the sender's value is unchanged.
  (Inside one thread, plain closure capture keeps its ordinary
  aliasing semantics; the copy happens only at the boundary.)
- **Classes are reference types and do not cross.** A Copy class
  value is a shared heap box; capturing it into a task, passing
  it to an async function, or sending it through a channel is
  rejected (E203). Wrap it in `Mutex<T>` or put it behind an
  actor — the synchronized container may cross, the bare box
  may not.
- **Synchronized handles are Copy and shared.** `Channel<T>`,
  `CancelToken`, actor handles, `Mutex<T>`, `AtomicInt` etc.
  copy the handle, not the state; the state stays behind the
  synchronization.

## Atomics

`AtomicInt` / `AtomicBool` / `Atomic<T>` are **mutex/channel
backed, not lock-free hardware atomics**. Each operation
(load, store, swap, fetch_add/sub/max/min, compare_exchange)
is indivisible and sequentially consistent; the cost is a
blocking lock acquisition instead of a hardware instruction.
There is no ordering parameter because there is only one
ordering. A generic `atomicLoad<T>` would need to duplicate a
`T`, and the language has no Copy bound, so the catalog
load/store are pinned to `AtomicInt` (with Bool variants);
generic cells support swap/store.

## Channels, select, actors

- Channels are bounded MPMC queues; capacity 0 is rendezvous
  (send completes only when a receiver takes the value).
  `try_send` on a rendezvous channel succeeds only while a
  receiver is waiting. Close is idempotent, wakes everyone,
  queued values still drain, and a blocked sender gets its
  value back as `Err(v)` unless a receiver already took it —
  exactly one outcome.
- Channel wakeup is **fair FIFO** (closure batch 13): the
  channel lock is a ticket lock, blocking send/recv take FIFO
  tickets, and only the head ticket may proceed. `try_send` /
  `try_recv` never barge ahead of a queued waiter (they fail
  while the opposite queue is non-empty, even if a slot/value
  is momentarily free), and queued waiters also leave in ticket
  order on close. `Mutex<T>` is a capacity-1 channel and
  inherits this: waiters acquire in blocking order, a holder
  unlocking and immediately re-locking queues behind them, and
  `mutex_try_lock` fails while waiters are queued. The std
  `Semaphore` queues acquirers FIFO the same way. Poll-based
  waiters (`select`, `recv_cancellable`/`send_cancellable`)
  hold no ticket -- they may abandon the wait -- so they are
  subordinate to queued blocking waiters and race only with
  other pollers.
- `select` polls its arms **in written order** (deterministic
  priority, not random fairness) every 1 ms; `timeout` uses the
  monotonic clock. A send arm's value is evaluated once on
  entry and dropped if another arm wins.
- Actor state is confined to the actor thread; every mutation
  crosses the mailbox. Messages from one sender are handled in
  send order. `try_`/`_timeout`/`_cancellable` variants never
  change that: a message that was enqueued may still run after
  the caller times out, and its reply goes to a capacity-1
  reply channel that nobody blocks on.
- The std synchronizers are **phase-fair / FIFO** (closure
  batch 14, `docs/closure14-fair2.md`): `RwLock` admits from
  one FIFO queue — consecutive readers together, a writer
  alone, a queued writer blocks later readers, and
  `rwlock_try_read`/`rwlock_try_write` never barge — so
  neither readers nor writers starve. `CountdownLatch` and
  `Barrier` waiters block on per-waiter channels and are woken
  directly (no polling). The bounded `Executor` takes jobs
  from its queue in strict FIFO order (one worker: execution
  order is submission order; several: jobs start in
  submission order), blocked submitters queue FIFO, and
  `executor_try_submit` never barges. Actor loops block in
  `recv_cancellable` on the mailbox; scope and supervisor
  waits block on their result/done channels instead of
  polling.

## Cancellation and process exit

Cancellation is **cooperative**: a task that ignores its token
runs to completion; there is no preemptive kill. Checkpoints
are `token.is_cancelled()`, `sleep_cancellable`,
`recv_cancellable`/`send_cancellable`, and the scope/supervision
machinery built on them.

A detached task does **not** outlive the process. `main`
returning, `exit(code)`, or `panic` in any task exits the whole
process with that code (101 for panic), identically on the
syscall runtime and `--linker=cc`. Structured scopes
(`withTaskGroup`/`TaskScope`) are the no-orphan API: children
cannot outlive the scope.

## Enforcement and its named limits

The checker enforces the rules above for concrete types:
E201 (move/capture races), E203 (class boxes and borrowed
values at boundaries). Named limits, stated plainly:

- A **fn value** crossing a boundary is trusted: captures
  inside an already-created closure are not re-inspected.
- A **generic type parameter** is trusted at the generic
  definition; a concrete class instantiation reached only
  through generic containers may not be fully Sendable-checked.
- A **recursive Copy composite** is copied shallowly at the
  recursion point (copying it fully would not terminate).
- `Mutex<T>`'s inner channel field is visible; closing it
  directly is misuse that can deadlock `mutex_lock` — prefer
  `mutex_with`, which cannot forget to unlock.
