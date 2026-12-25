# YEV deepening wave 8, track 2 — async/await in the self-host tools

Date: 2026-12-25. Scope chosen by inspection: **async/await
complete in parser + checker + compiler**, actors left as a
clear compiler subset rejection. The parser/checker already
understood actors semantically, but executing them needs a
mailbox/thread runtime, generic actors, a generated state
type, tell/ask/stop/spawn and a tuple return
`(Name, Task<State>)` — tuples are themselves outside the
self compiler subset, so actors are a second large slice.
Async was not understood by any of the three tools, so it
was the larger gap, and async + `Task<T>`/`join`/`spawn`
finishes properly on one thread runtime. No spec chapter is
claimed complete by this wave; the count stays 0/31 in the
documents' full sense.

## Declared completion criteria

1. Parser: `async fn`, specification form
   `fn f(...) async -> T`, trait/class async methods
   (prefix and specification form), abstract async,
   `async fn(A) -> R` types, async closures
   `async |x| -> T { ... }`, `await expr` as a prefix
   operator with unary precedence; `async`/`await` reserved
   (not identifiers). New S-expression forms only:
   `(async-fn ...)`, `(async-method ...)`,
   `(abstract-async-fn ...)`, `(async-fn-type ...)`,
   `(async-closure ...)`, `(await ...)`; old forms unchanged.
2. Checker: async call type is `Task<T>` for a declared
   return `T`; `await` only inside async fn/closure (E204),
   identity on plain values, consumes a task (E201 on reuse,
   E202 through a borrow); borrowed parameters/receivers on
   async functions, closures and fn types rejected (E203);
   capturing a borrowed value in any closure rejected
   (E203, fixed this wave for plain closures too); plain and
   async fn types never unify (E102); trait implementation
   must match the declaration's async effect exactly, even
   against a plain `fn -> Task<T>` (E102); abstract async
   and async/plain override mismatches rejected (E102);
   owning-`self` method through `super` rejected (E104);
   contracts on async, async+generator, duplicate `async`,
   async actor handlers rejected (E002); `spawn` of an async
   closure or a bare function name rejected (E102/E101);
   qualified method/associated function used as a value
   rejected (E102, fixed this wave); generic function used
   as a value rejected (E101, fixed this wave); `impl Task`
   extra methods accepted, redefining `join` rejected
   (E101); async `main` accepted.
3. Compiler: executes all of the above on real OS threads
   with Stage 0's thread-backed semantics — arguments
   evaluate left-to-right in the caller, the body starts
   immediately on a fresh thread, the call returns
   `Task<T>`, `await`/`join` block until the result is
   ready. Covers free/generic async functions (turbofish
   included), async `main`, async methods and associated
   functions (including generic owners and `impl Int`),
   trait async methods through generic bounds, class async
   methods including inherited ones, async closures
   (capture-by-copy `var` writes persist across calls),
   async fn types as fields/parameters/returns, async
   function values, `Task<T>` in lists/struct fields/
   `Option`/match/if-let, async returning `Task<T>` with
   double `await`, field defaults that spawn, extra
   `impl Task` methods, and plain `spawn(|| -> T { ... })`.
4. Differential corpus, regressions and fixed point below.

## Runtime design (compiler.yev)

- Task cell `[done][result][code][env][argc][args...]`
  allocated from the existing bump arena. Call sites copy
  the already-pushed arguments into the cell (receiver
  first for methods), then `yev_task_start` mmaps an 8 MiB
  stack plus a `PROT_NONE` guard page (never unmapped,
  consistent with the arena) and `clone`s a thread sharing
  the address space (`CLONE_VM|FS|FILES|SIGHAND|THREAD|
  SYSVSEM`). The child loads register/stack arguments
  (more than six included), puts the closure/fn-value cell
  in `r12`, calls the body, stores the result, publishes
  `done` with an atomic exchange and futex-wakes joiners.
  `yev_task_join` futex-waits on `done`.
- The bump allocator's reservation is spinlock-guarded, so
  concurrent tasks allocate safely; zeroing happens after
  release on the exclusively reserved region. Other shared
  state is read-only after init; user-level data races on
  shared lists/structs are the same class as Stage 0, and
  concurrent printing can interleave at write granularity.
- No stackless suspension and no cancellation, matching
  Stage 0: `await` is a blocking join on the current
  thread. A task that never finishes blocks its joiner.
- Panic, `exit` and fatal runtime errors use `exit_group`
  (syscall 231) from any thread, and returning from `main`
  exits the process immediately, killing unjoined tasks.

## Stage 0 defects found (asserted, not copied)

Probed with timeouts on 2026-12-25; the corpus asserts the
divergence instead of reproducing it:

1. Panic inside a task: Stage 0 prints `yev panic: boom`,
   then hangs forever in `join`. Self: exits 101 promptly.
2. `exit(7)` inside a task: Stage 0 hangs. Self: exits 7.
3. Integer overflow inside a task: Stage 0 prints the
   overflow message, then hangs. Self: exits 101.
4. Unjoined task when `main` returns: Stage 0 waits for
   the task (prints its output) before exiting. Self:
   exits immediately.
5. `exit(3)` in `main` with an unjoined task: Stage 0
   exits 0 after the task finishes. Self: exits 3.
6. Associated function in `impl Task`
   (`Task::answer()`): passes `yevc check`, fails to link
   in Stage 0 (undefined label). Self checker/compiler
   accept and run it.

These look like thread-exit semantics leaking in Stage 0:
fatal/exit ends only the current thread, `join` waits for a
dead task, and the process exit code is lost.

## Verification

`python3 scripts/check_deepen8_selfhost.py` —
**453/453 checks passed**:

- 7 parser S-expression form checks.
- 39 valid programs byte-identical (stdout/stderr/exit) to
  Stage 0 through parser, checker, compiler and linker,
  plus a concurrency timing proof: two 300 ms tasks finish
  in under 0.55 s (sequential would be 0.6 s).
- 43 invalid programs rejected by Stage 0, self checker
  (frozen E-code) and self compiler.
- 10 subset programs: actors, lazy generators,
  CancelToken/cancellation, channels, Float async, `Task`
  type alias (checker accepts, compiler subset-rejects);
  defer/guard in async and default/named arguments
  (pre-existing for all functions) rejected by both self
  tools while Stage 0 accepts.
- 4 named gaps asserted as such: await twice, join twice
  and moved-task reuse (ownership is checker territory;
  the compiler alone accepts), and `await` in a field
  default of a never-instantiated class (defaults compile
  at literal sites only).
- 6 Stage 0 defects above asserted as divergences.
- Fixed point: gen-1 self compiler compiles
  `selfhost/compiler.yev`; gen-2 compiles it to
  byte-identical assembly, **2,181,893 bytes** (was
  2,065,255 before this wave); gen-2 compiles and runs an
  async program.

Regressions: `check_selfhost3` 221/221, `check_selfhost5`
273/273, `check_selfhost6` 261/261 and `cargo test` 62/62
pass. `check_selfhost4` passes 332/333 and
`check_selfhost7` 341/343, failing only the two subset
cases that are
stale by design after this wave and need coordinator edits
(file ownership excluded them here): the async-method
subset case in `tests/selfhost4/test_selfhost4.py` and the
async-fn subset case in `tests/selfhost7/test_selfhost7.py`
now describe valid programs.

## Honest remaining self-host gaps

- Actors: parser/checker understand them; compiler
  subset-rejects actor declarations (mailbox runtime,
  generic actors, tuple spawn return not implemented).
- Lazy generators (`Generator<T>`), channels/`select`,
  `CancelToken` and the cancellation builtins: compiler
  subset-rejects; checker understands them.
- `defer`/`guard`: Stage 0 accepts; self parser/checker/
  compiler reject (unknown name). Not part of this slice.
- Default and named arguments: Stage 0 accepts for all
  functions; self tools reject. Pre-existing, not
  async-specific.
- Float and other numeric types, tuples, imports, type
  aliases, properties, TCP builtins, composite equality:
  unchanged subset limits. Generic classes remain blocked
  awaiting Ibrahim's confirmation and were not attempted.
- Ownership/move/borrow checking beyond the async rules
  above is checker territory: the compiler alone accepts
  await/join twice and moved-task reuse, and borrow
  erasure means some borrowed-receiver forms are only
  caught by the checker (obvious `await &t`, `(&t).join()`
  and borrowed closure captures are caught by the
  compiler too).
- Task stacks (8 MiB virtual each) and the arena are never
  freed; a program spawning unbounded tasks grows virtual
  memory. Printing from concurrent tasks can interleave.
