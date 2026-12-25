# YEV deepening wave 10, track 2 — lazy generators, channels, select and the remaining closable self-host gaps

Date: 2026-12-25. Scope: **execution in the YEV-written
compiler** of the features the wave-9 doc named as the
remaining self-host gaps — lazy generators (`Generator<T>`),
`Channel<T>`, `select`, `CancelToken` and the cancellation
builtins — plus every other closable gap found by enumerating
the full language surface against Stage 0: `defer`/`guard`,
type aliases, named/default arguments, pipeline `|>`, const
expressions, properties (`get`/`set`), TCP builtins, more
than 12 parameters, `\u{...}` escapes, and rejection-wording
parity (composite equality/printing, String indexing,
`Option::Some` payload inference). Parser and checker gained
the syntax/semantics they were missing (`select`, `defer`,
`guard`, named/default arguments, pipeline, properties,
const-initializer validation). Generic classes / extending
generics / `@derive` on extended / `super(...)` chaining and
YAML/Markdown/Template remain blocked and untouched.

**Classification: partial.** The self-host component is not
complete in the documents' full sense, and no spec chapter
is claimed complete; the count stays 0/31. The full
remaining-requirements enumeration is at the end of this
document, distinguishing closable-here-but-not-done from
externally blocked.

## Declared completion criteria

1. Compiler executes lazy generators, channels, `select`
   and cancellation with behavior identical to Stage 0:
   bounded MPMC channels (FIFO, blocking send while full,
   close idempotent and waking blocked senders/receivers,
   drain-then-`None`), lazy producer on its own OS thread
   with `next`/`take`/`collect`/`close`/`is_closed`,
   for-each, `yield from` (Generator and Copy-element List),
   generic/method/associated/fn-value lazy functions,
   scope-exit close+join (block, return, `?`, break/continue
   to an outer loop, reassignment, parameter drop) with
   defers running before generator drops, both LIFO;
   `select` polling arms in written order (first ready
   wins, closed+drained ready with `None`, `default` after
   the first poll, timeout deadline, break/continue to the
   enclosing loop); `CancelToken` with
   `sleep_cancellable`, `spawn_cancellable`,
   `send_cancellable`, `recv_cancellable`.
2. The other closable gaps close the same way: `defer`
   (block/expr, LIFO, sees later mutations, loop-body defer
   per iteration), `guard`, type aliases (forward/chained),
   named/default arguments (free functions only, constant
   defaults, evaluation in parameter order), pipeline `|>`
   (call/bare callable/method/generic/closure/named/await/
   `?` right-hand sides), const expressions (inlined at
   each use, later consts, cycle/call/closure rejection),
   properties in classes and `impl` blocks (virtual
   dispatch, abstract/final/override, read-only/write-only
   rejection, compound assignment), TCP builtins
   (localhost/dotted-IPv4 only, `-1` on failure, one
   4096-byte read per `tcp_recv`), any parameter count,
   `\u{...}` escapes in all three tools.
3. Rejection parity: invalid programs are rejected by
   Stage 0, the self checker with the frozen E-code, and
   the self compiler — channel inference/arity/unknown
   method/equality, lazy borrowed parameters and immutable
   `next`/`close`, select arm shape/count/timeout+default,
   defer `return`, guard non-divergence, named/default
   errors (E205 family), pipeline non-callable (E002),
   const call/cycle, property read-only/write-only (E104),
   String indexing and composite equality (E102).
4. Differential corpus, regressions and fixed point:
   `scripts/check_deepen10_selfhost.py` runs valid programs
   byte-identical (stdout/stderr/exit) to Stage 0 through
   parser, checker, compiler and linker, invalid programs
   rejected by all three, remaining subset limits asserted
   by name, Stage 0 defects asserted as divergences (not
   copied), and the byte-identical self-host fixed point
   with a gen-2 compiler compiling and running a
   lazy+channel+select+defer+named+pipeline program.
   Stale subset cases in the wave-3/5/7/8/9 scripts that
   this wave makes valid are converted to valid cases and
   named, not hidden.

## Runtime design (compiler.yev)

- `Channel<T>`, `Generator<T>` and `CancelToken` are type
  kinds 12/13/14. Channel/Generator are builtin generic
  templates (placeholder owner for `impl Channel` /
  `impl Generator`, instantiations carry the element type),
  so user methods on them monomorphise through the existing
  method-instantiation path; builtin method names cannot be
  redefined, as Stage 0. A channel value is the actor
  mailbox cell from wave 9 (bounded futex ring); new
  try-send/try-recv/recv-with-found routines distinguish a
  queued `0` from empty, which actor messages never needed.
- A lazy function compiles to a wrapper plus a producer:
  the wrapper creates a capacity-1 channel, spawns the
  producer body on its own thread with the arguments plus
  the channel, and returns a box `[channel][task][closed]`.
  `yield` is a blocking send; a rejected send (closed)
  runs the producer's scope cleanup and returns. Producer
  exit closes the channel after its defers, so the consumer
  observes them before exhaustion/`close` returns.
  `close`/`take`/`collect`/for-each exhaustion join the
  producer thread.
- Scope cleanup is an explicit stack in the compiler:
  defer bodies (compiled at the declaration point, so they
  read current slot values) and generator drops, emitted
  defers-first then drops, both LIFO, on block exit,
  `return`, `?` propagation, break/continue, yield-reject
  and fallthrough. Loading a generator variable moves it
  and suppresses its drop; borrowing method calls reactivate
  it; `take`/`collect` consume it. Known approximations,
  all strictly better than Stage 0's hang in the same
  shapes: a conditional move suppresses the drop on the
  path not taken, closure creation deactivates captured
  generator drops scope-wide, and a generator in a struct
  field, closure capture or temporary is not auto-closed
  (matching Stage 0's shallow drop, minus its hang).
- `select` evaluates channel/timeout expressions once, then
  polls arms in written order with `try_recv` (rechecking
  after `is_closed` so a queued value is never lost to a
  spurious `None`), sleeping 1 ms between polls — Stage 0's
  lowering, including its written-order (not randomized)
  choice.
- Properties register as synthetic methods `$get_name` /
  `$set_name` (borrowed/mut-borrowed receiver), so
  inheritance validation, override discipline, visibility
  and virtual dispatch treat them exactly like methods;
  field access calls the getter, assignment (including
  compound and nested places) calls the setter. The checker
  mirrors the same registration.
- Named/default arguments and pipeline are source-level
  desugarings in all three tools, mirroring Stage 0:
  arguments are mapped to parameter order before compiling
  (so evaluation order is parameter order), defaults are
  constant expressions inserted at the call site, and
  `x |> f(a)` rewrites to `f(x, a)`. Const initializers are
  likewise inlined at each use site, so a list const is
  fresh per use and `1 / 0` panics only when used.
- The bump arena grew from 1 GiB to 4 GiB of virtual
  address space (resident pages only as touched):
  self-compiling the enlarged `compiler.yev` exhausted
  1 GiB. Pipeline handling also gained a fast path in
  compiler and checker (parse/compile the lhs first, only
  desugar when `|>` actually follows); scanning every
  expression for a pipeline made checking `compiler.yev`
  run out of memory.

## Stage 0 defects found, not copied

- Panic/exit inside a lazy producer (the task/actor defect
  family): Stage 0 hangs or swallows the exit code; the
  self compiler exits the whole process with the panic
  message and code 101.
- Generator leak-hang: a generator temporary as a
  statement, a generator in a struct field dropped with its
  container, a generator captured by a closure, and a
  conditional move not taken all hang Stage 0 with an
  infinite producer (the producer is never closed/joined
  and the process does not exit). The self compiler exits
  promptly at main return; the producer's defers simply do
  not run in those shapes.
- `yield_from_lazy` output interleaving in early probing
  was a Stage 0 producer/consumer stdout race, not a
  semantic difference; ordering-sensitive cases use
  `eprintln` in the check script.

## Verification

- `scripts/check_deepen10_selfhost.py`: **271/271 checks
  passed** — parser S-expression forms (alias, default,
  named, defer, guard, select, Channel type), 26 valid
  programs byte-identical to Stage 0, 22 invalid programs
  rejected by all three tools with frozen checker codes,
  5 remaining subset limits asserted by name (Float,
  `@derive`, macros, reflection, import), 2 Stage 0
  defects asserted as divergences, fixed point
  byte-identical (**3,058,316 bytes**) with gen-2
  compiling and running a wave-10 program.
- Regressions: `cargo test` 78/78; selfhost wave 3
  231/231, wave 4 324/324, wave 5 270/270, wave 6
  254/254, wave 7 349/349, wave 8 473/473, wave 9
  425/425 (waves 3–9 with `SKIP_FIXED_POINT=1`; the
  wave-10 script runs the fixed point in full). Stale
  subset cases converted to valid, by name: wave 3 lazy
  generator / cancellation builtin / Generator type,
  wave 5 properties, wave 7 lazy-generator / cancel-token /
  const-generic, wave 8 lazy-generator / cancel-token /
  channel / task-alias / defer-in-async / guard-in-async /
  default-arg / named-arg, wave 9 lazy-generator /
  cancel-token / channel / type-alias / defer /
  default-arg / named-arg.
- Each self-host file passes `./target/debug/yevc check`;
  the checker accepts `compiler.yev` and `checker.yev`
  itself again after the pipeline fast path.

## Remaining requirements enumeration (met / unmet)

Met by this wave (in addition to everything waves 1–9
already covered): lazy generators, channels, `select`,
cancellation, `defer`, `guard`, type aliases, named/default
arguments, pipeline, const expressions, properties, TCP
builtins, unrestricted parameter count, `\u{...}` escapes,
composite equality/printing and String-indexing rejection
parity, `Option::Some` payload inference.

Unmet, closable here but not yet done:

- `@derive(Debug, Eq, Clone, Default)` on plain
  struct/enum/class and annotations
  (`@deprecated`/`@allow(deprecated)`/`@must_use`) in all
  three tools, with Stage 0's E205 diagnostics
  (`tests/meta/valid/01,02,06`, `tests/meta/invalid/01–04`).
- Macros (`macro name(params) => expr;`, `name!(args)` with
  hygiene) and compile-time reflection (`field_names!`,
  `field_count!`, `has_field!`, `variant_names!`,
  `variant_count!`, `type_name!`)
  (`tests/meta/valid/03,04`, `tests/meta/invalid/05,06,10`).
- Imports in the self compiler (the checker already follows
  them for declarations; the compiler subset-rejects
  `import`), including cross-file derive/annotations
  (`tests/meta/valid/07_cross_file.yev`).
- The numeric family: `Float`/`Float32`, `Int8/16/32`,
  `Byte`, `UInt16/32/64`, `Char` with suffixed literals,
  checked arithmetic, conversions, `wrapping_`/
  `saturating_`/`checked_` methods, `Type::MAX/MIN/...`,
  exact float formatting, range patterns/for over integer
  types and Char (`docs/NUMERIC_TYPES.md`). The checker
  already understands these types; the compiler
  subset-rejects them and the parser lexes float literals.
- Checker gradual-typing gaps against Stage 0, e.g.
  `let ch = channel(1);` without annotation or turbofish
  is accepted by the self checker (Stage 0 and the self
  compiler reject it, E102), and full lifetime/borrow
  checking beyond the current simple ownership form.
- AArch64 emission from the self compiler (x86-64 only
  today; Stage 0 has AArch64 codegen).
- Smaller known approximations: conditional-move and
  closure-capture generator drops (above), defer bodies
  cannot see locals declared after the `defer`, property
  assignment through a temporary receiver
  (`make().val = 2`, accepted by Stage 0), and
  `impl` properties on generic types.

Externally blocked:

- Generic classes, extending generics, `@derive` on
  extended classes, `super(...)` chaining — blocked by the
  execution-risk check, awaiting Ibrahim's explicit
  confirmation; not attempted.
- YAML/Markdown/Template — blocked; not attempted.
- iOS self-host execution (needs macOS/Xcode), real
  hardware adapters, a public hosted package registry,
  and AArch64 execution proof on this machine.
