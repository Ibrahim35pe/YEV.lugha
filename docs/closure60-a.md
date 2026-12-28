# Closure batch 60 track A — language/compiler quality

Audit of callable values, closing the remainders
closure59-a named, with every candidate reproduced
against the base compiler (77aac46) before fixing.
Additions only; no new std units; no push, no app.

## Defects found and fixed

1. **Bound builtin method values were rejected**
   (checker/YIR; closure59-a remainder). `let f = s.len;`
   and `let f = xs.push;` drew "builtin method … cannot
   be used as a value yet", although user methods bound
   since closure59-a. Every builtin method arm of the
   method checker now has a value signature mirroring the
   direct call exactly (`builtin_method_value_sig`):
   list (`push`/`pop`/`insert`/`remove`/`get`/`contains`/
   `clear`/`resize`/`len`/`is_empty`), array, string
   (`len`/`contains`/`starts_with`/`ends_with`/`slice`/
   `trim`/`upper`/`lower`/`repeat`/`byte_at`/`is_empty`),
   char, numeric (`abs`/`min`/`max`/wrapping/saturating/
   checked/`is_nan`/…), channel (`send`/`recv`/`close`/
   `len`/`capacity`/cancellable forms), generator
   (`next`/`close`/`is_closed`), task `is_done`, and
   cancel-token methods. The wrapper body is the ordinary
   builtin call on the captured receiver, so mutation
   through a heap receiver is visible in the original
   (`push` then `xs.len()` sees it), exactly as with a
   hand-written closure. Mutating methods require a
   mutable receiver at binding time, as a direct call
   does. The consuming builtins — `Task.join` and
   generator `take`/`collect` — stay unbindable with a
   clean diagnostic naming the rule, since each call
   through a bound value would consume the receiver
   again.
2. **Builtin function values drew "unknown name"**
   (checker/YIR; closure59-a remainder). `let f =
   println;` said ``unknown name `println` `` although
   `println` is a builtin. Fixed-signature builtins bind
   directly (`read_file`, `write_file`, `arg_count`,
   `env`, `float_bits`, the tcp/udp/file set, and the
   whole net/io builtin tables, whose kind strings drive
   the signature so checker and value cannot drift). The
   polymorphic ones — `print`/`println`/`eprint`/
   `eprintln`, `to_string`, `debug_render`, and the
   numeric conversions (`toInt`, …) — bind under an
   expected fn type, validated exactly like the direct
   call (printable/convertible parameter, exact return),
   with a diagnostic naming the annotation when it is
   missing or mismatched.
3. **Async and owning-`self` method values were
   rejected** (checker/YIR; closure59-a remainder). They
   bind now with precisely the semantics of the closure
   the old diagnostic suggested: the receiver is captured
   (heap receivers share their box, scalars copy) and the
   wrapper body is the ordinary call. An async method's
   value type is `async fn(...) -> R`, so calling it
   spawns and returns `Task<R>`; captures are copied
   across the thread boundary like an async lambda's.
4. **A generic free function under an expected fn type
   was rejected** (checker/YIR). `let f: fn(Int) -> Int =
   id;` drew "generic function `id` cannot be used as a
   value" although a generic method and a constructor
   under an expected fn type already worked
   (closure59-a). The expected type now fixes the
   instantiation (unified against parameters and return,
   async-ness must match), recorded at the binding span
   so the YIR wrapper call lowers the mangled
   instantiation; a mismatched annotation and a missing
   annotation each get their own clean diagnostic.
5. **A variadic free function bound silently mistyped**
   (checker). `let f = total;` for `fn total(xs: ...Int)`
   bound as `fn(List<Int>) -> Int`, so `f(4, 5)` drew a
   closure-arity error — unlike a variadic method or
   associated function, which are diagnosed at binding.
   The fn type cannot express `...T`, so a variadic
   function now gets the same clean diagnostic at
   binding time.
6. **`@must_use` was lost through a bound value**
   (checker; closure59-a remainder). `let f = compute;
   f();` discarded silently although `compute();` is
   E205. A binding now remembers the annotation it was
   bound from — function, bound method (including the
   closure58-a trait-annotation rule), associated
   function, variant constructor — copies of a bound
   variable keep it, reassignment replaces or clears it,
   and a discarded call through the variable is E205
   with the original display name.

Stale expectations in `scripts/check_closure58_a.py` and
`scripts/check_closure59_a.py` (diagnostics for the
now-supported builtin/owning/async method values and the
old generic-function wording) were updated to the new
behaviour; no other existing check changed.

## Limits / remainders

- Variadic callables (function, method, associated
  function) still cannot be values: the language has no
  variadic fn type, so there is no type to bind them at.
  Wrap in a closure. Consuming builtins (`join`,
  generator `take`/`collect`) likewise.
- `@must_use` follows a local binding (and copies /
  reassignment), not a value stored into a field, list
  element, or passed as an argument and called through
  the parameter.
- `for ch in "…"` still iterates UTF-8 bytes as `Int`;
  assigning through a `&mut Int`/`&mut String` parameter
  is still rejected (scalar borrow is a copy by design).
- Self-host parity remainder: the self-hosted compiler
  does not yet implement builtin/async/owning method
  values, builtin/generic function values, or bound
  `@must_use` (on top of the closure59-a parity list).

## Verification

- `scripts/check_closure60_a.py`: structural checks plus
  a probe (bound list/string/char/numeric/channel builtin
  methods with mutation visibility, builtin function
  values incl. polymorphic-under-annotation and
  conversion, owning-self and async method values called
  twice, generic function values at two instantiations)
  built and run plain and `--opt` with identical exact
  output, YIR and x86-64/AArch64 emission, formatter
  round-trip (idempotent, formatted form runs
  identically), 12 diagnostic cases and 2 clean cases
  asserted with no internal name leaking. Example:
  `examples/closure60_a.yev`.
- `scripts/check_closure59_a.py` and
  `scripts/check_closure58_a.py` pass with the updated
  expectations above.
- `cargo fmt`, clippy and `cargo test --release` are
  recorded in the batch report.
