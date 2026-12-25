# YEV deepening wave 9, track 2 — actors in the self-host tools

Date: 2026-12-25. Scope: **actor execution complete in the
self-host compiler** (parser/checker already understood
actors semantically since the language wave; the compiler
subset-rejected actor declarations), plus the **tuple
support the actor surface rests on** (`Name::spawn` returns
`(Name, Task<State>)`). Generic classes / extending
generics / `@derive` on extended / `super(...)` chaining
and YAML/Markdown/Template remain blocked and untouched.
No spec chapter is claimed complete by this wave; the count
stays 0/31 in the documents' full sense.

Stage 0's actor surface, probed before implementation
(2026-12-25): `actor Name { fields..., handlers... }` and
generic `actor Name<T, ...> { ... }` (no bounds, no
duplicate/`Self`/own-name parameters); handlers take
`self: &Self` or `self: &mut Self` first, owned message
parameters only, an explicit `-> R` (a `Unit` handler is a
tell whose handle method returns `Bool`; any other `R`,
including `()`, is an ask returning `R`); reserved handler
names `spawn`/`stop`/`is_stopped`/`mailbox_len`/
`mailbox_capacity`; `Name::spawn(capacity, initial_fields...)`
returns `(Name, Task<State>)`, evaluating arguments left to
right, inferring generic type arguments from the initial
fields (a phantom parameter that no field mentions is
rejected as uninferable); the handle is Copy (copies share
the mailbox), may be annotated (`C`, `S<String>`), stored in
structs/lists/`Option`, captured by closures, passed to and
returned from functions, and given extra inherent/trait
methods via `impl Name` / `impl Trait for Name` (redefining
a handler or a generated method is a duplicate-method
error). State fields are confined: `handle.field` and a
handle struct literal are rejected; the joined final state's
fields are readable and writable. `self.other()` inside a
handler is a direct synchronous call on the actor thread.
Tell blocks while the bounded mailbox is full and returns
`false` once stopped (payload dropped); ask blocks for the
reply, an ask queued before `stop` is still answered, and
asking a stopped actor panics naming the actor and method.
`stop()` is graceful (queued messages drain, then `join`
yields the final state), idempotent (`true` then `false`);
`is_stopped`/`mailbox_len`/`mailbox_capacity` read the
mailbox. Capacity outside 1..=1048576 is a runtime panic
(`channel capacity must be between 1 and 1048576`, exit
101). Messages are handled one at a time in enqueue order;
multiple producers through handle copies lose nothing.

## Declared completion criteria

1. Compiler executes all of the above with behavior
   identical to Stage 0: plain and generic actors (several
   type parameters, two instantiations coexisting), empty
   actors (no fields and/or no handlers), tell/ask with
   payloads of the supported types (including String, List,
   struct/enum, generic instantiations, tuples, fn values,
   `Task<T>`, other actor handles), handlers calling
   handlers, spawning tasks/actors and awaiting-by-join
   inside handlers, recursive handlers, many fields/params
   (past the six register arguments), backpressure on a
   full mailbox, graceful drain, ask-queued-before-stop,
   tell/ask/stop after stop, multi-producer stress, and
   actors composed with async/await (async main awaiting the
   done task, `Task<Handle>`).
2. Tuples, as far as the actor surface and general use
   need: tuple types `(A, B)`, `(A,)`, `()` (distinct from
   `Unit`, as Stage 0), tuple literals, `.0`/`.1` access
   and assignment, plain destructuring `let (a, b) = ...`
   (including `_` and nested), tuple patterns in
   match/if-let/while-let/`let ... else` with guards and
   `@` bindings, tuples in lists/structs/fields/parameters/
   returns/closures/generic inference. Equality and
   printing of tuples stay rejected, as Stage 0 rejects
   them.
3. Rejection parity: invalid actor/tuple programs are
   rejected by Stage 0, the self checker (frozen E-code
   where it already had one) and the self compiler —
   reserved/duplicate handler, duplicate field, field named
   `self`, missing/owned receiver, borrowed message
   parameter, async/generator/contract/generic handler,
   `Never` handler return, generic-actor bound/duplicate/
   `Self`/own-name parameter, wrong tell/ask/spawn argument
   types and counts, unknown handle method, handle field
   access, handle struct literal, `impl` redefinition of a
   handler/generated method, phantom generic spawn, tuple
   index/arity/non-tuple destructuring errors.
4. Checker fix found by probing: a generic actor handle is
   Copy (the self checker wrongly reported use-of-moved
   E201 when a `S<String>` handle was passed and reused).
5. Differential corpus, regressions and fixed point:
   `scripts/check_deepen9_selfhost.py` runs valid programs
   byte-identical (stdout/stderr/exit) to Stage 0 through
   parser, checker, compiler and linker, invalid programs
   rejected by all three, subset limits asserted as such,
   Stage 0 defects asserted as divergences (not copied),
   and the byte-identical self-host fixed point
   (gen-1 compiles `selfhost/compiler.yev`, gen-2 emits
   byte-identical assembly and compiles+runs an actor
   program). Existing selfhost check scripts keep passing
   (stale subset cases that this wave makes valid are
   named, not hidden).

## Runtime design (compiler.yev)

- Mailbox cell `[mutex][closed][capacity][count][head]
  [tail][send_seq][recv_seq][ring...]`, the same layout and
  futex protocol as Stage 0's channel runtime: waiters
  snapshot a sequence word under the mutex, drop the mutex
  and futex-wait on the snapshot; state changes bump the
  sequence under the mutex and wake after unlocking, so no
  wakeup is lost. Send blocks while full, rejects once
  closed; recv drains queued messages after close, then
  reports empty. The handle value is the mailbox pointer
  itself (Copy = pointer copy).
- A message is a heap box `[tag][args...]` plus, for asks,
  a reply cell `[done][value]` the actor fills and
  futex-wakes; the asker waits on it. Asking a stopped
  actor (send rejected) panics with Stage 0's message
  `actor \`Name\` stopped before answering \`method\``.
- The actor loop is a generated function per actor
  instantiation running on the existing wave-8 task thread
  (`yev_task_start`): recv, dispatch on the tag to the
  handler body (compiled once per instantiation like a
  generic-impl method, `self` = the state box), reply for
  asks, loop; on closed-and-drained it returns the state
  box as the task result, so `done.join()` / `await done`
  yield the final state with fields at their declared
  offsets.
- Panic, `exit` and fatal runtime errors use `exit_group`
  from any thread (wave 8), including inside a handler, and
  returning from `main` exits immediately even with a live
  unjoined actor. Stage 0 hangs or swallows those cases
  (below); that defect is not copied.

## Stage 0 defects found (asserted, not copied)

Probed with timeouts on 2026-12-25; the corpus asserts the
divergence instead of reproducing it:

1. Panic inside an ask handler: Stage 0 prints
   `yev panic: ...`, then hangs forever in the ask. Self:
   exits 101 promptly.
2. Panic inside a tell handler: Stage 0 prints the panic
   and keeps running (exit 0). Self: exits 101.
3. `exit(7)` inside a handler: Stage 0 hangs. Self:
   exits 7.
4. Unjoined actor when `main` returns: Stage 0 waits for
   the actor (prints its late output) and then hangs.
   Self: exits immediately with main's code.
5. Generic actor handle as a plain function parameter
   (`fn take(s: S<String>) -> String`) passes `yevc check`
   but crashes Stage 0's YIR lowering (compiler panic,
   `src/yir.rs` unwrap). Self checker/compiler accept and
   run it. (With the handle also in return position Stage 0
   builds fine; the crash is specific to some positions.)

These are the same thread-exit semantics leaking in Stage 0
that wave 8 recorded for tasks, plus a generic-actor
lowering gap.

## Verification

`python3 scripts/check_deepen9_selfhost.py`:
**411/411 checks passed** (2026-12-25) — parser
S-expression forms for actors/tuples; 40 valid programs
byte-identical (stdout/stderr/exit) to Stage 0 through
parser, checker, compiler and linker (plain/generic actors,
empty actors, tell/ask payloads, handler-to-handler calls,
spawning tasks/actors inside handlers, recursion, many
fields/params, backpressure, graceful drain,
ask-before-stop, multi-producer stress 4x250, async
composition, capacity/ask-stopped panics, and the tuple
surface); 37 invalid programs rejected by Stage 0, the self
checker (frozen E-code where it had one) and the self
compiler; 8 subset limits asserted as such (lazy
generators, CancelToken, channels, Float, type aliases,
defer, default/named arguments); the 5 Stage 0 defects
above asserted as divergences. Fixed point: gen-1 compiles
`selfhost/compiler.yev`, gen-2 emits **byte-identical
assembly (2,472,398 bytes)** and compiles+runs an actor
program.

Checker fixes beyond the declared Copy fix, found by the
corpus: field named `self`, `Self` in a handler
parameter/return, `impl` redefinition of a generated handle
method (including impl-before-declaration), phantom generic
spawn, and handle struct literals are now rejected by the
self checker as Stage 0 rejects them. The wave-3, wave-7 and wave-8 scripts'
actor subset cases are stale by design (actors are valid
now); they were converted to valid cases rather than left
failing.

Regressions: `check_selfhost4.py`, `check_selfhost5.py`
and `check_selfhost6.py` pass in full (including their
fixed points); `check_selfhost3.py` (219/219),
`check_selfhost7.py` (337/337) and
`check_deepen8_selfhost.py` (449/449) pass with
`SKIP_FIXED_POINT=1` after their stale actor subset cases
were converted to valid cases (the fixed point itself is
proven above at the new size). `cargo test`: 69/69.

## Honest remaining self-host gaps

- Lazy generators (`Generator<T>`), channels/`select`,
  `CancelToken` and the cancellation builtins: compiler
  subset-rejects; checker understands them. (The mailbox
  runtime now exists internally, but the `Channel<T>`
  surface is a separate slice.)
- `defer`/`guard`, default and named arguments: Stage 0
  accepts; self tools reject. Pre-existing.
- Float and other numeric types, imports, type aliases,
  properties, TCP builtins, composite equality: unchanged
  subset limits. Generic classes remain blocked awaiting
  Ibrahim's confirmation and were not attempted.
- Ownership/move/borrow checking beyond the actor rules
  above is checker territory: the compiler alone accepts
  some moved/borrowed forms the checker rejects.
- Actor/task stacks (8 MiB virtual each), mailboxes,
  messages and the arena are never freed; a program
  spawning unbounded actors grows virtual memory. Printing
  from concurrent actors/tasks can interleave.
