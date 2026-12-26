# Closure batch 13 track A — channel/Mutex fairness

## Audit

The HTTP/2 background-reader starvation fixed in `9c1c3cb` was one
instance of a general runtime fairness hole:

- The channel lock was a classic 0/1/2 futex mutex: unlock wakes
  one waiter, but any new arrival could barge ahead of the woken
  waiter and re-take the lock. Under a holder unlock/re-lock loop
  a waiter could starve for hundreds of cycles.
- Blocking `send`/`recv` woke one arbitrary futex waiter
  (`wake(1)` on a sequence word) while newly arriving operations
  proceeded immediately whenever a slot/value was momentarily
  free. `Mutex<T>` is a capacity-1 channel, so `mutex_lock`
  waiters could be barged past by the previous holder unlocking
  and immediately re-locking — exactly the HTTP/2 failure mode,
  at the language level.
- `try_send`/`try_recv` (hence `mutex_try_lock`, select arms,
  `recv_cancellable`/`send_cancellable` polling) also barged
  ahead of queued blocking waiters.
- Rendezvous senders were woken all-at-once and raced; a new
  sender could hand off ahead of every queued sender.
- The std `Semaphore` acquire polled `try_acquire` every 1 ms:
  a steady stream of new acquirers could barge indefinitely.
- The allocator/GC lock was the same barging futex mutex in both
  x86-64 runtimes and AArch64, and a pure barging spinlock in the
  self-host emitted runtime.
- `select` arm order is written-order priority by documented
  design (`docs/MEMORY_MODEL.md`, "deterministic priority, not
  random fairness") — retained, not changed. What was unfair was
  a select poller barging ahead of a blocking waiter already
  queued on the same channel.
- `RwLock` is reader-preference by design and can starve a
  writer under a steady reader stream — already stated in
  `std/concurrent.yev`, retained.
- Latch/barrier/scope waiters poll at 1 ms; all waiters are
  released together, so that is wake latency, not starvation.

## Fix

Fair FIFO everywhere closable, additions only:

- **Channel lock is a ticket lock** (x86-64 `src/codegen.rs`,
  AArch64 `src/codegen_aarch64.rs`, self-host mailbox in
  `selfhost/compiler.yev`): atomic fetch-add ticket, serving
  counter, brief spin then futex wait, unlock advances serving
  and wakes all queued tickets. Acquisition is strict FIFO.
- **Blocking send/recv take FIFO tickets.** Only the head ticket
  may enqueue/dequeue/hand off, or an arrival when the queue is
  empty. State changes bump both sequence words and wake all
  queued waiters on each non-empty side (rendezvous channels
  always wake both: a handoff-pending sender waits without a
  ticket); only the head proceeds, the rest re-wait on the new
  snapshot, so no wakeup is lost and none can overtake. Queued
  waiters also leave in ticket order on close (head advances
  serving and wakes the rest); queued values still drain FIFO.
- **`try_send`/`try_recv` never barge**: they fail while the
  corresponding ticket queue is non-empty, even if a slot/value
  is momentarily free — it is reserved for the head waiter.
  `mutex_try_lock` therefore fails while lock waiters are
  queued. Poll-based waiters (select, cancellable variants)
  hold no ticket — they may abandon the wait, which would
  strand a queue head — so they are subordinate to queued
  blocking waiters and race only with other pollers.
- **`Mutex<T>` inherits channel fairness**: waiters acquire in
  blocking order; unlock + immediate re-lock queues behind them.
  AtomicInt/AtomicBool operations queue fairly the same way.
- **Std `Semaphore` rewritten** from 1 ms polling to a FIFO
  waiter queue: each blocked acquirer waits on its own
  capacity-1 channel, release hands the permit directly to the
  head waiter, `try_acquire` fails while waiters are queued.
  API and over-release reporting unchanged;
  `semaphore_available` counts pooled permits only (a permit
  being handed to the head waiter is not "available").
- **Allocator/GC lock is a ticket lock** in
  `runtime/yev_rt.s`, `runtime/yev_rt_syscall.s`,
  `runtime/yev_rt_aarch64.s`, and the self-host emitted runtime
  (whose `yev_alloc`/`yev_free` wrappers now call the same
  `yev_gc_lock`/`yev_gc_unlock` instead of open-coding the old
  spinlock on the shared word).
- Channel state layout grew (ring moved from +88 to +128 on
  Stage 0, +64 to +104 in the self-host mailbox); no other
  layout consumers exist.

The HTTP/2 reader's post-unlock sleep from `9c1c3cb` is now
redundant for fairness but harmless; it is retained (removing
it is a separate, riskier change to a timing-sensitive path).

## Verification

`scripts/check_closure13_fair.py` — 47/47 checks:

- Mutex FIFO exact order 1..6 under holder barging re-locks,
  both runtimes (syscall + `--linker=cc`); `try_lock` never
  barges ahead of a queued waiter.
- Channel recv FIFO (receiver *i* gets value *i*), send FIFO
  behind a full capacity-1 channel with barging `try_send`
  denied at every step, rendezvous sender FIFO with sender
  completion joined (lost-wakeup regression), close chains for
  queued senders (own value back) and receivers (FIFO drain,
  then `None`).
- Semaphore FIFO 1..4, `try_acquire` denied while queued,
  over-release still reported.
- Contention: 8 threads × 2000 mutex increments = 16000 exact,
  MPMC channel 4×500 exact — no starvation, no lost wakeup.
- Select: written-order priority retained; a select poller does
  not barge ahead of a queued blocking receiver (queued
  receiver gets the value, select times out).
- AArch64 channel asm emitted and assembled with clang
  (`--target=aarch64-linux-gnu`); self-host mailbox asm carries
  the ticket protocol and assembles.
- `examples/closure13_fair.yev` prints
  `mutex order: 1 2 3 4` / `semaphore order: 1 2 3 4`.

Regressions: `cargo test` 106/106, `cargo fmt --check` clean,
`scripts/check_closure_concurrent.py` 77 checks / 105 reference
comparisons, `scripts/check_closure12_stage57.py` 32/32
(HTTP/2, the original starvation site). Alloc-heavy threaded
GC stress (6 threads × 3000 list/string allocations) exact on
both runtimes. Self-host compiler rebuilt with Stage 0 and a
channel program compiled by it (send/recv/try_recv/len/close)
runs identically to before the change.

## Remainders

- Poll-based waiters (select, `recv_cancellable`,
  `send_cancellable`) are not FIFO-queued among themselves:
  they may abandon the wait (timeout/default/cancel), so a
  ticket would strand the queue. They are subordinate to
  blocking waiters; poller-vs-poller is a 1 ms polling race.
- Select arm priority is written order by design; an opt-in
  fair/random select would be a spec change, not done here.
- `RwLock` writer starvation under steady readers is by
  design (reader-preference, documented in std).
- Latch/barrier/scope polling wake latency (1 ms) remains;
  broadcast wakeup would need a condvar primitive.
- Wake-all + ticket recheck is O(waiters) wakeups per handoff
  under contention; a per-waiter futex queue (MCS-style) would
  be O(1) but needs waiter-node allocation/lifetime handling
  in asm on both architectures.
- AArch64 channel/GC asm is assemble-verified only, not
  device-run (phone proof last, as ordered).
- Self-host spawn-closure channel capture still fails with
  `yev: missing value` — identical before and after this
  change (pre-existing self-host subset limit, verified
  against the pre-change compiler), not a fairness regression.
- Blocked tracks untouched: yev.net runtime UTS #46/DNSSEC,
  yev.device/media.
