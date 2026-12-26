# Closure batch 14 track fair2 — fairness remainders after batch 13

## Audit

Batch 13 (`docs/closure13-fair.md`) made channel/Mutex/
Semaphore wakeup FIFO and named these remainders. Audited
against `docs/closure9-stages.md` (stage 2 actors, stage 6
supervision) and the std sources, the closable ones were:

- **`RwLock` writer starvation** (reader-preference by design,
  stated in std): a steady reader stream could starve a
  writer forever. The classic unfair lock.
- **Latch/barrier/scope 1 ms polling**: broadcast wakeup was
  said to need a condvar primitive. It does not — per-waiter
  channels (the batch-13 Semaphore pattern) are that
  primitive. Polling also burns wakeups on every waiter.
- **Actor mailbox loop polling** (`gen_actor_loop_counted` and
  the inlined `gen_actor_child` loop): `try_recv` + 1 ms
  sleep. Mailbox senders already queue FIFO (batch 13), but
  the actor woke 1000×/s to check, and the supervised path
  captured the `handled` counter without ever incrementing
  it (supervised actors reported `handled == 0`).
- **No task scheduler queue**: `spawn` is one OS thread per
  task; YEV had no bounded, order-preserving way to run many
  small jobs, so job order/starvation was whatever unbounded
  thread creation produced.
- **Supervisor waits polling**: `supervisor_wait`, the reply
  waits, `supervisor_which_children`,
  `supervisor_run_as_child`, `gen_actor_ask`, and
  `sup_terminate_child` all polled at 1 ms. The supervisor
  loop itself processes at most one exit and one control
  message per pass, so neither starves the other — that part
  was already bounded-fair; only its latency remains (below).

## Fix

Additions only, APIs preserved, all in std (no runtime/asm
change, so x86-64/AArch64/self-host inherit it unchanged):

- **`RwLock` is phase-fair FIFO** (`std/concurrent.yev`): one
  waiter queue; consecutive readers at the head are admitted
  together, a writer alone at the head with no active
  readers/writer. A queued writer blocks later readers (the
  Java fair-`ReentrantReadWriteLock` / Go `sync.RWMutex`
  rule) and a queued reader blocks later writers, so neither
  side starves. Granted waiters are counted before being
  woken, closing the wakeup-window barge. New
  `rwlock_try_read`/`rwlock_try_write` never barge (fail
  while anyone is queued), plus `rwlock_is_write_locked`,
  `rwlock_writers_waiting`, `rwlock_readers_waiting`.
  Over-release of either side returns false. Still not
  reentrant, no upgrade/downgrade (documented; same-thread
  multiple read acquires still work).
- **`CountdownLatch`/`Barrier` block on per-waiter channels**
  and are woken directly by the final count-down / last
  arrival. New `latch_wait_timeout` (a timed-out waiter slot
  absorbs its later wakeup harmlessly). Barrier generations
  are drained and re-armed atomically before anyone wakes,
  wakeups carry the completed generation index, and
  `barrier_wait_generation`/`barrier_generation`/
  `barrier_arrived` expose it. No barrier timeout variant: a
  timed-out party would strand its generation.
- **`Executor`: bounded FIFO worker pool** (`executor_new/
  submit/try_submit/submit_wait/queued/submitted/shutdown/
  join`). Jobs are taken in strict FIFO order — one worker:
  execution order is submission order; several: jobs start
  in submission order. Blocked submitters hold FIFO channel
  tickets; `executor_try_submit` never barges. Shutdown
  drains queued jobs, refuses later submits, `executor_join`
  returns the total jobs run. `Executor` is a copyable handle
  (workers behind a mutex) so any thread can submit.
- **Actor loop blocks in `recv_cancellable`** (both the
  counted loop and the supervised child loop); a queued
  message may still be handled once after cancellation lands,
  then the token check stops the loop. The supervised path
  now increments `handled`. `gen_actor_ask` selects on its
  reply channel instead of polling.
- **Scope/supervisor waits block**: `scope_join` blocks on
  the results channel with counting termination (received vs
  `next_id`; nested spawning during join is safe because
  `scope_spawn` bumps `next_id` before the spawner can send
  its own result). `scope_join_timeout` uses a deadline
  watcher task instead of polling `pending`.
  `supervisor_wait` and the reply/`which_children` waits
  block on a done channel closed after the report is stored
  (reply arm first in the select, so a reply racing
  termination is honoured). `sup_terminate_child` selects on
  the exits channel with its remaining grace time, stashing
  other exits in arrival order. `supervisor_run_as_child`
  blocks in `recv_cancellable`. New
  `scope_timed_results`/`scope_timed_errors` accessors beside
  the existing `scope_timed_cancelled`.
- `docs/MEMORY_MODEL.md` now states the phase-fair/FIFO
  synchronizer rules.

## Verification

`scripts/check_closure14_fair2.py` — 49/49 checks:

- RwLock admission phases for arrivals W,R,R,W,R match a
  Python phase-fair reference model, on both runtimes
  (syscall + `--linker=cc`); waiting counts and try-no-barge
  asserted mid-queue. Writer admitted before a 4-task reader
  stream re-acquiring 50× each (starvation regression).
  Basics: double read, over-release both sides, try rules.
- Latch: 6 waiters all woken by the final count-down, none
  before; timeout false before / true after; count-down past
  zero refused. Barrier: 4 parties × 3 generations, each
  generation reported exactly 4 times, re-arm clean.
- Executor: gated single worker runs queued jobs 1..5 in
  exact order, `try_submit` denied on a full queue; blocked
  submitters A,B enqueue/run in order; 4 workers × 200 jobs
  sum and join total exact; submit after shutdown refused.
- Actor: capacity-2 mailbox, handler gated, blocked senders
  4,5,6 handled in order, `try_tell` dead-lettered not
  barged, ask returns the exact total, handled/dead-letter
  counts exact. Supervised actor: ask exact,
  `handled == 4` (was 0), `which_children`, shutdown and
  post-termination wait agree.
- Scope: nested spawning during join (10 results, exact
  sum), empty scope, join-timeout fires and cancels a
  cooperative task, does not fire for a fast scope.
  Supervisor: 3 concurrent waiters all get the shutdown
  report; add-child after termination refused promptly.
- Source assertions: no `sleep_ms(1)` left in
  `std/concurrent.yev`; exactly one in `std/supervision.yev`
  (the supervisor loop itself).
- Outside trial `examples/closure14_fair2.yev` prints
  `1 / 3 / writer admitted first: true / executor order:
  1 2 3 4 5 / 5`.

Regressions: `scripts/check_closure13_fair.py` 47/47.
`scripts/check_closure_concurrent.py` reaches `scope_5000`,
which times out at 60 s on this 1.5-CPU VM both with and
without this batch (verified against the pre-batch
`concurrent.yev`: 5000 OS threads, wake-all channel tickets;
at 1000 tasks both finish in ~1 s) — pre-existing,
environment-bound, not a fairness regression introduced
here. `tests/supervision/supervision.py` passes every run
test and then fails a language-checker reject case
(`actor_get_moves_t`, no std import, no `src/` change in
this batch) — pre-existing at the base commit.
`scripts/check_closure_stage6.py` 104/104, `cargo test`
108/108.

## Remainders

- Poll-based channel waiters (`select`,
  `recv_cancellable`/`send_cancellable`) are still not
  FIFO-queued among themselves (they may abandon the wait;
  a ticket would strand the queue). They remain subordinate
  to blocking waiters. Select arm priority is written order
  by documented design; an opt-in fair/random select is a
  spec change, not done here.
- The supervisor loop still polls control/exits at 1 ms: it
  owns restart timers and processes one exit + one control
  per pass (bounded-fair, latency only). Blocking it needs a
  select with a timer arm computed from the next restart
  deadline — closable, left for a supervision-focused batch
  to avoid destabilising restart scheduling here.
- Wake-all + ticket recheck is still O(waiters) wakeups per
  channel handoff under contention (the `scope_5000` cost
  above); a per-waiter futex queue (MCS-style) needs
  waiter-node lifetime handling in asm on both architectures.
- `Executor` jobs are `fn() -> Int`; no priorities, no
  work-stealing, no job cancellation (a blocked job occupies
  its worker; cooperative limits apply).
- `RwLock` is not reentrant and has no upgrade/downgrade;
  a writer reading (or reader writing) deadlocks, as before.
- AArch64/self-host inherit the std changes unchanged (no
  asm touched) but are not device-run (phone proof last).
- Blocked tracks untouched: yev.net runtime UTS #46/DNSSEC,
  yev.device/media.

Counters unchanged: 5 complete / 29+ except device proof /
chapters 0/31, no stage fully closed.
