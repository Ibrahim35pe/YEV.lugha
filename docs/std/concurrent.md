# `std/concurrent.yev`

YEV standard library: concurrency (written in YEV, spec 20.10).

Built on the language primitives `spawn`/`Task<T>.join()` /
`is_done`, bounded MPMC `Channel<T>` (capacity 0 = rendezvous),
`select` recv/send arms, actors and `CancelToken`.

Catalog surface (spec 20.10, signatures pinned here because the
document's are preliminary; bottom of this file):
spawn(operation)          language builtin -> Task<T>
join(task)                -> T
cancel(task)              CancellableTask<T> -> Bool
withTaskGroup(body)       fail-fast TaskScope -> ScopeOutcome<T>
channel<T>(capacity = 0)  language builtin (0 = rendezvous)
select { ... }            language statement, recv/send arms
withTimeout(ms, operation) -> Option<T> (cooperative)
mutex<T>(value), lock(m), unlock(m, value)
atomicLoad(ref), atomicStore(ref, value)  Atomic<T> cell
stream<T>(producer, capacity) -> Stream<T>
Memory model / atomic ordering: docs/MEMORY_MODEL.md (the
separate reference spec 20.10 requires).

let counter = mutex_new(0);
mutex_with(counter, |v: Int| -> (Int, Int) { return (v + 1, v + 1); });

Types provided:
Mutex<T>      mutual exclusion over a value: the value itself
travels through a capacity-1 channel, so holding
the lock *is* holding the value. `mutex_lock`
blocks until the previous holder unlocks.
Fair: channel send/recv queue FIFO by ticket
(closure batch 13), so waiters acquire in the
order they blocked and a holder unlocking and
immediately re-locking queues behind them --
no barging, no starvation. `mutex_try_lock`
likewise fails while waiters are queued, even
if the value is momentarily back in the slot.
AtomicInt     sequentially-consistent integer cell
(load/store/fetch_add/fetch_sub/compare_exchange).
AtomicBool    the same for Bool.
Semaphore     counting semaphore (acquire/release/try_acquire).
TaskGroup<T>  a set of spawned tasks joined together, in spawn
order.
Stream<T>     a producer/consumer sequence over a channel:
next/collect/map/filter/range/from_list.
TaskScope<T>  structured concurrency: scoped tasks that
cannot outlive the scope, one cancellation
token, fail-fast/collect-all, aggregated
results and errors (bottom of this file;
supervision trees are std/supervision.yev).

Honest limits: AtomicInt/AtomicBool/Semaphore are mutex/channel
(Semaphore acquire queues FIFO on per-waiter channels; see its
section. RwLock is phase-fair FIFO since closure batch 14: a
queued writer blocks later readers, so neither side starves.)
backed, not lock-free hardware atomics — they give the same
observable semantics (each operation is indivisible and
sequentially consistent) at blocking cost. Cancellation is
cooperative only (CancelToken): a task that ignores its token
runs to completion, and `task_group_join`/`scope_join` wait
for it. Forgetting `mutex_unlock`
(or unlocking twice) deadlocks/errors exactly like forgetting to
release any lock; prefer `mutex_with`, which cannot forget.
There is no parallel-map helper: YEV fn values are move-only, so a
library cannot duplicate one closure into N spawned tasks; spawn
each task at the call site (each closure literal captures its own
inputs) and collect them with TaskGroup.
---------- Mutex<T> ----------

## Status

**(2) complete except deferred device/platform proof** — component `concurrent`; audit basis: closure16-d (2) list #24. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/concurrent.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/concurrent.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/concurrent.yev (see docs/std/concurrent.md).
// Build and run: yevc run examples/std/concurrent.yev
// Expected stdout:
// counter=42
// mutex=7
import "../../std/concurrent.yev";

fn main() -> Int {
    var counter = atomic_int_new(41);
    atomic_int_store(counter, atomic_int_load(counter) + 1);
    println("counter=" + to_string(atomic_int_load(counter)));
    var cell = mutex_new(7);
    println("mutex=" + to_string(mutex_peek_int(cell)));
    return 0;
}
```

Output:

```output
counter=42
mutex=7
```

## Types

- `struct Mutex`
- `struct AtomicInt`
- `struct AtomicBool`
- `struct Semaphore`
- `struct TaskGroup`
- `struct Stream`
- `struct Once`
- `struct RwWaiter`
- `struct RwLock`
- `struct CountdownLatch`
- `struct Barrier`
- `struct ExecJob`
- `struct Executor`
- `enum TaskExit`
- `enum ScopeMode`
- `struct TaskScope`
- `struct ScopeOutcome`
- `struct ScopeTimedOutcome`
- `struct CancellableTask`
- `struct Atomic`
- `struct ResultStream`

## Functions

130 top-level functions. Methods on the types above are documented by their declarations in `std/concurrent.yev` and by `yevc doc std/concurrent.yev`.

```text
fn mutex_new<T>(value: T) -> Mutex<T>
fn mutex_lock<T>(m: Mutex<T>) -> T
fn mutex_unlock<T>(m: Mutex<T>, value: T) -> Bool
fn mutex_try_lock<T>(m: Mutex<T>) -> Option<T>
fn mutex_is_locked<T>(m: Mutex<T>) -> Bool
fn mutex_with<T, R>(m: Mutex<T>, f: fn(T) -> (T, R)) -> R
fn mutex_peek_int(m: Mutex<Int>) -> Int
fn atomic_int_new(value: Int) -> AtomicInt
fn atomic_int_load(a: AtomicInt) -> Int
fn atomic_int_store(a: AtomicInt, value: Int) -> Unit
fn atomic_int_fetch_add(a: AtomicInt, delta: Int) -> Int
fn atomic_int_fetch_sub(a: AtomicInt, delta: Int) -> Int
fn atomic_int_compare_exchange(a: AtomicInt, expected: Int, desired: Int) -> Int
fn atomic_bool_new(value: Bool) -> AtomicBool
fn atomic_bool_load(a: AtomicBool) -> Bool
fn atomic_bool_store(a: AtomicBool, value: Bool) -> Unit
fn atomic_bool_swap(a: AtomicBool, value: Bool) -> Bool
fn semaphore_new(permits: Int) -> Semaphore
fn semaphore_try_acquire(s: Semaphore) -> Bool
fn semaphore_acquire(s: Semaphore) -> Unit
fn semaphore_release(s: Semaphore) -> Bool
fn semaphore_available(s: Semaphore) -> Int
fn task_group_new<T>() -> TaskGroup<T>
fn task_group_add<T>(g: &mut TaskGroup<T>, task: Task<T>) -> Unit
fn task_group_spawn<T>(g: &mut TaskGroup<T>, f: fn() -> T) -> Unit
fn task_group_len<T>(g: &TaskGroup<T>) -> Int
fn task_group_join<T>(g: TaskGroup<T>) -> List<T>
fn stream_new<T>(capacity: Int) -> Stream<T>
fn stream_send<T>(s: Stream<T>, value: T) -> Bool
fn stream_close<T>(s: Stream<T>) -> Bool
fn stream_next<T>(s: Stream<T>) -> Option<T>
fn stream_try_next<T>(s: Stream<T>) -> Option<T>
fn stream_collect<T>(s: Stream<T>) -> List<T>
fn stream_fold<T, R>(s: Stream<T>, init: R, f: fn(R, T) -> R) -> R
fn stream_from_list<T>(xs: List<T>, capacity: Int) -> Stream<T>
fn stream_range(from: Int, to: Int, capacity: Int) -> Stream<Int>
fn stream_map<T, R>(s: Stream<T>, f: fn(T) -> R, capacity: Int) -> Stream<R>
fn stream_filter<T>(s: Stream<T>, keep: fn(&T) -> Bool, capacity: Int) -> Stream<T>
fn atomic_int_swap(a: AtomicInt, value: Int) -> Int
fn atomic_int_fetch_max(a: AtomicInt, value: Int) -> Int
fn atomic_int_fetch_min(a: AtomicInt, value: Int) -> Int
fn atomic_bool_compare_exchange(a: AtomicBool, expected: Bool, desired: Bool) -> Bool
fn once_new() -> Once
fn once_run(once: Once, f: fn() -> Int) -> Bool
fn once_is_done(once: Once) -> Bool
fn rwlock_new() -> RwLock
fn rw_admit(readers_in: Int, writer_in: Bool, queue_in: List<RwWaiter>) -> (Int, Bool, List<RwWaiter>, List<Channel<Int>>)
fn rw_wake_all(wake: List<Channel<Int>>) -> Unit
fn rwlock_read_acquire(lock: RwLock) -> Unit
fn rwlock_write_acquire(lock: RwLock) -> Unit
fn rwlock_read_release(lock: RwLock) -> Bool
fn rwlock_write_release(lock: RwLock) -> Bool
fn rwlock_try_read(lock: RwLock) -> Bool
fn rwlock_try_write(lock: RwLock) -> Bool
fn rwlock_reader_count(lock: RwLock) -> Int
fn rwlock_is_write_locked(lock: RwLock) -> Bool
fn rwlock_writers_waiting(lock: RwLock) -> Int
fn rwlock_readers_waiting(lock: RwLock) -> Int
fn latch_new(count: Int) -> CountdownLatch
fn latch_count_down(latch: CountdownLatch) -> Bool
fn latch_remaining(latch: CountdownLatch) -> Int
fn latch_is_open(latch: CountdownLatch) -> Bool
fn latch_wait(latch: CountdownLatch) -> Unit
fn latch_wait_timeout(latch: CountdownLatch, timeout_ms: Int) -> Bool
fn barrier_new(parties: Int) -> Barrier
fn barrier_wait_generation(barrier: Barrier) -> Int
fn barrier_wait(barrier: Barrier) -> Unit
fn barrier_generation(barrier: Barrier) -> Int
fn barrier_arrived(barrier: Barrier) -> Int
fn stream_take<T>(s: Stream<T>, n: Int) -> List<T>
fn stream_any<T>(s: Stream<T>, pred: fn(&T) -> Bool) -> Bool
fn stream_count<T>(s: Stream<T>) -> Int
fn stream_zip_ints(a: Stream<Int>, b: Stream<Int>) -> List<(Int, Int)>
fn stream_sum_ints(s: Stream<Int>) -> Int
fn stream_skip<T>(s: Stream<T>, n: Int) -> Int
fn executor_new(worker_count: Int, queue_capacity: Int) -> Executor
fn executor_submit(ex: Executor, work: fn() -> Int) -> Option<Channel<Int>>
fn executor_try_submit(ex: Executor, work: fn() -> Int) -> Option<Channel<Int>>
fn executor_submit_wait(ex: Executor, work: fn() -> Int) -> Option<Int>
fn executor_queued(ex: Executor) -> Int
fn executor_submitted(ex: Executor) -> Int
fn executor_shutdown(ex: Executor) -> Bool
fn executor_join(ex: Executor) -> Int
fn scope_new<T>(mode: ScopeMode) -> TaskScope<T>
fn scope_token<T>(scope: TaskScope<T>) -> CancelToken
fn scope_cancel<T>(scope: TaskScope<T>) -> Bool
fn scope_is_cancelled<T>(scope: TaskScope<T>) -> Bool
fn scope_spawn<T>(scope: TaskScope<T>, f: fn(CancelToken) -> TaskExit<T>) -> Int
fn scope_join<T>(scope: TaskScope<T>) -> ScopeOutcome<T>
fn scope_run<T>(mode: ScopeMode, body: fn(TaskScope<T>) -> TaskExit<Int>) -> ScopeOutcome<T>
fn scope_timed_cancelled<T>(timed: &ScopeTimedOutcome<T>) -> Int
fn scope_timed_results<T>(timed: &ScopeTimedOutcome<T>) -> Int
fn scope_timed_errors<T>(timed: &ScopeTimedOutcome<T>) -> Int
fn scope_join_timeout<T>(scope: TaskScope<T>, timeout_ms: Int) -> ScopeTimedOutcome<T>
fn scope_run_timeout<T>(mode: ScopeMode, timeout_ms: Int, body: fn(TaskScope<T>) -> TaskExit<Int>) -> ScopeTimedOutcome<T>
fn join<T>(task: Task<T>) -> T
fn spawn_cancellable_task<T>(f: fn(CancelToken) -> T) -> CancellableTask<T>
fn cancel<T>(task: &CancellableTask<T>) -> Bool
fn cancellable_task_is_cancelled<T>(task: &CancellableTask<T>) -> Bool
fn cancellable_task_token<T>(task: &CancellableTask<T>) -> CancelToken
fn cancellable_task_is_done<T>(task: &CancellableTask<T>) -> Bool
fn join_cancellable<T>(task: CancellableTask<T>) -> Option<T>
fn cancellable_task_join_timeout<T>(task: &CancellableTask<T>, timeout_ms: Int) -> Option<Option<T>>
fn withTaskGroup<T>(body: fn(TaskScope<T>) -> TaskExit<Int>) -> ScopeOutcome<T>
fn with_task_group<T>(body: fn(TaskScope<T>) -> TaskExit<Int>) -> ScopeOutcome<T>
fn withTaskGroupCollectAll<T>(body: fn(TaskScope<T>) -> TaskExit<Int>) -> ScopeOutcome<T>
fn withTimeout<T>(duration_ms: Int, operation: fn(CancelToken) -> T) -> Option<T>
fn with_timeout<T>(duration_ms: Int, operation: fn(CancelToken) -> T) -> Option<T>
fn mutex<T>(value: T) -> Mutex<T>
fn lock<T>(m: Mutex<T>) -> T
fn unlock<T>(m: Mutex<T>, value: T) -> Bool
fn tryLock<T>(m: Mutex<T>) -> Option<T>
fn withLock<T, R>(m: Mutex<T>, f: fn(T) -> (T, R)) -> R
fn atomic_new<T>(value: T) -> Atomic<T>
fn atomicStoreGeneric<T>(a: Atomic<T>, value: T) -> Unit
fn atomicSwap<T>(a: Atomic<T>, value: T) -> T
fn atomicLoad(a: AtomicInt) -> Int
fn atomicStore(a: AtomicInt, value: Int) -> Unit
fn atomicLoadBool(a: AtomicBool) -> Bool
fn atomicStoreBool(a: AtomicBool, value: Bool) -> Unit
fn stream<T>(producer: fn(Stream<T>) -> Unit, capacity: Int) -> Stream<T>
fn stream_producer<T>(producer: fn(Stream<T>) -> Unit, capacity: Int) -> Stream<T>
fn result_stream_new<T>(capacity: Int) -> ResultStream<T>
fn result_stream_send_ok<T>(s: ResultStream<T>, value: T) -> Bool
fn result_stream_send_err<T>(s: ResultStream<T>, reason: String) -> Bool
fn result_stream_close<T>(s: ResultStream<T>) -> Bool
fn result_stream_next<T>(s: ResultStream<T>) -> Option<Result<T, String>>
fn result_stream_collect<T>(s: ResultStream<T>) -> Result<List<T>, String>
fn result_stream_producer<T>(producer: fn(ResultStream<T>) -> Unit, capacity: Int) -> ResultStream<T>
async fn sleepAsync(duration_ms: Int) -> Unit
```
