# Self-host wave 6 track 5: closures + generic functions (2026-12-25)

`selfhost/parser.yev` and `selfhost/checker.yev` already parse
and check closures, `fn(...) -> T` types and generic functions
(`tests/deep/02_generics.yev`, `03_closures.yev` pass the self
checker), but `selfhost/compiler.yev` subset-rejects all three.
This track removes that rejection: the YEV-written compiler
executes closure and generic-function programs with
Stage-0-identical behaviour, preserving the byte-identical
fixed point. Generic classes/structs/enums/traits/methods stay
out (generic methods are rejected by Stage 0 too; generic
classes await Ibrahim's confirmation and are not touched).

Stage 0 semantics pinned by probes before implementation:

- Capture is by value-copy into a per-closure cell at creation:
  later outer writes are invisible inside, closure writes
  persist across calls of that closure but are invisible
  outside and to sibling closures capturing the same variable.
  Captured mutability is preserved (`let`/parameter captures
  cannot be assigned; `var` captures can). Nested closures
  copy from the enclosing closure's current cell values.
- A plain function name is a value of `fn(...) -> T` type;
  a generic function name is not (`generic function ... cannot
  be used as a value`), nor are builtins or associated
  functions. Fn values live in variables, parameters, returns,
  struct fields, lists, `Option`, and are called through any
  postfix position (`fs[0](x)`, `s.f(x)`, `make(5)(x)`).
- Closure parameter/return types come from annotations or the
  expected `fn` type (binding annotation, argument, return,
  list element); with neither, Stage 0 rejects ("cannot infer
  type of closure parameter" / "cannot infer closure return
  type"). Equality/printing of fn values is rejected.
- Generic functions: type arguments inferred from arguments
  (including through `List<T>`, `Option<T>`, `Result<T,E>`,
  `fn(T) -> T`) and from the expected return type, or given
  by turbofish `name::<T, ...>(...)` (exact count). One trait
  bound per parameter (`<T: Trait>`), resolved against
  `impl Trait for Type` at instantiation; the bound trait may
  be declared after the function. Contracts and
  `generator fn` combine with generics. Instantiation is
  capped at 256 (polymorphic recursion), as Stage 0.

## Completion criteria (declared before implementation)

1. **Fn types**: `fn(A, ...) -> R` parses everywhere a type
   does (parameters incl. `&T`/`&mut T` parameters, returns,
   fields, `List`/`Option`/`Result` payloads, nested fn
   types), with type identity/equality checking as Stage 0.
2. **Closures**: `|x| expr`, `|x: T| -> R { ... }`, `|| ...`
   compile and run: capture-copy semantics above, shadowing,
   nested closures, closures capturing `self`/parameters/
   pattern bindings, recursion through a reassigned `var`,
   immediate invocation, `return`/`break`/`continue` scoping
   (a closure is a fresh function boundary: `yield`, loop
   labels and `break` do not cross it), up to 12 parameters
   (register + stack arguments) like plain functions.
3. **Fn values**: plain function names as values (thunked to
   the same calling convention), calls through variables,
   fields, indices and call results; wrong argument count /
   types and calling a non-function rejected.
4. **Generic functions**: declaration with bounds, inference
   and turbofish as above, monomorphised per distinct type
   argument tuple (deduplicated), generic calling generic,
   generic recursion, closures as generic arguments with
   parameter inference from the other arguments
   (`apply(|x| x + 1, 41)`), bound satisfaction checked at
   instantiation (unknown bound trait and duplicate type
   parameter rejected at declaration), contracts/generators
   on generic functions, 256-instantiation cap.
5. **Differential corpus**: valid programs byte-identical to
   Stage 0 in stdout/stderr/exit code through the self
   compiler and accepted by self checker/parser; invalid
   programs rejected by Stage 0, self checker (frozen code
   where stated) and self compiler;
   `tests/deep/03_closures.yev` through all tools with
   identical output; existing selfhost checks (3/4/5) still
   green; byte-identical fixed point re-proven, with the
   second-generation compiler compiling a closure+generic
   program.

## Named gaps (not part of this slice)

Generic structs/enums/classes/traits (subset rejection kept;
generic classes blocked on Ibrahim's confirmation), Float/
numeric types, tuples, imports, type aliases, async/actors/
lazy generators/cancellation, properties — all as before.
Ownership/borrow soundness stays the self checker's job: the
compiler does not reject use-after-move through capture, as
with the rest of its subset, and neither self tool yet
rejects capturing a borrowed value (`self` of a `&Self`
method) where Stage 0 reports E203. A generic body is
type-checked by the compiler at each instantiation; an
abstractly invalid but never-instantiated generic body is
rejected by Stage 0 and the self checker, not by the self
compiler alone. The self checker's documented gradual limits
also remain: no expected-type propagation, so closure
parameter/return inference failures and uninferable type
arguments pass it while Stage 0 and the self compiler reject
them (asserted as checker-gap cases in the corpus).

## Result (2026-12-25)

Full execution was closable; no fallback needed.
`selfhost/compiler.yev` now compiles closures (deferred body
compilation with a capture snapshot as the body's variable
table, env cell `[code][captures...]`, env pointer in r12),
fn values (plain-function thunks, indirect calls through any
postfix position), and generic functions (template registry,
inference incl. closure arguments inferred against placeholder
fn types and patched after inference, turbofish,
monomorphisation worklist shared with closure bodies, bound
checks, 256 cap). `selfhost/checker.yev` gained the matching
rejections it was missing: duplicate type parameters, generic
methods, printing/equality of fn and composite values,
fn-valued field calls, bound satisfaction, `super` inside a
closure, and unbound type parameters becoming the gradual
unknown instead of leaking into later checks (ret-only
inference programs are no longer falsely rejected).

Differential corpus `tests/selfhost6/test_selfhost6.py`
(`scripts/check_selfhost6.py`): **267/267 checks passed** —
22 valid programs byte-identical to Stage 0 (capture-copy
semantics, escaping/nested/loop closures, inference contexts,
fn values in fields/lists/Option/Result, generic inference/
turbofish/bounds/contracts/generators, closure in method and
field default, 8-parameter closures, panic and contract
violation through closures/generics), 26 invalid rejected by
Stage 0, self checker (frozen codes) and self compiler, 3
subset rejections (generic struct/enum, Float), 3 checker-gap
and 1 named-gap cases asserted as such,
`tests/deep/03_closures.yev` through all four tools, and the
byte-identical fixed point (**1,850,979 bytes**) with the
second-generation compiler compiling a closure+generic
program. Regression: `check_selfhost3.py` (213/213),
`check_selfhost4.py`, `check_selfhost5.py` all pass;
`cargo test` 59/59.
