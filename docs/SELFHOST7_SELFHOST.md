# Self-host wave 7 track 5: generic structs/enums (2026-12-25)

Choice by inspection: **generic structs/enums**, not
async/actors. The YEV-written compiler already has the
machinery this builds on (type-parameter placeholders,
substitution, generic-function monomorphisation with a
deferred worklist, trait-bound checks), and generic
structs/enums are the last subset rejection in the
type system itself. Async/actors need an OS-thread /
mailbox runtime in the generated assembly, which this
compiler does not emit at all; that stays a clear subset
rejection. Generic classes stay blocked (awaiting
Ibrahim's confirmation) and are not touched;
YAML/Markdown/Template are other tracks.

Stage 0 semantics pinned by probes before implementation:

- `struct Box<T> { value: T }`, `enum Wrap<T> { Empty,
  Full(T) }`, multi-parameter `Pair<A, B>` /
  `Either<L, R>`, nested `Box<Box<Int>>`,
  `List<Box<Int>>`, `Option<Box<String>>`,
  `Box<fn(Int) -> Int>`, generic types in fields,
  parameters, returns, locals, class fields, contracts
  and generator element types all execute.
- Type arguments are written in type position only
  (`Box<Int>`); construction is bare (`Box { value: 7 }`,
  `Wrap::Full(9)`) with arguments inferred from field /
  payload values or from the expected type (annotation,
  return, argument, list element). Uninferable arguments
  are rejected (`cannot infer type arguments of ...;
  annotate the type`): a payload-less variant or a
  phantom parameter with no expected type. Turbofish on
  a literal/variant (`Box::<Int> { ... }`) is a syntax
  error, as is a bare variant name (`Full(9)`).
- Bounds on struct/enum parameters are rejected
  (`trait bounds on struct type parameters are not
  supported; bound the generic functions that use it`);
  duplicate parameters, unknown parameter names in
  fields, wrong argument counts, missing arguments
  (`generic type Box needs type arguments`), arguments
  on a plain type (`unknown generic type Plain`), and
  field/payload/assignment type mismatches against the
  instantiation are all rejected.
- There is no `impl<T> Box<T>`: methods live in a bare
  `impl Box` (or `impl Trait for Box`) and apply to
  every instantiation. The template parameters are in
  scope inside the impl (`fn set(self: &mut Self, v: T)`,
  `fn get(self: Self) -> T`, `fn make(v: T) -> Self`),
  `Self` is the instantiation at the call site, and a
  trait impl on the bare name satisfies a bound on any
  instantiation (`T: Show` with `T = Box<Int>`).
  Method bodies are monomorphised per instantiation, so
  `self.value == other.value` is String equality for
  `Box<String>` and Int equality for `Box<Int>`.
- Generic functions compose: `unbox<T>(b: Box<T>) -> T`,
  `wrap<T>(x: T) -> Box<T>`, inference through
  `Pair<A, B>`, locals of type `Box<T>` in a generic
  body, bounds on the payload (`show_box<T: Show>(b:
  &Box<T>)`).
- Patterns see the instantiation: struct patterns,
  variant patterns with guards/or-patterns, `if let` /
  `while let` / `let ... else` on generic enums,
  exhaustive-match checking in the self checker.
- Copy-ness follows the payload: `Box<Int>` is Copy,
  `Box<String>` moves (self checker).

Known Stage 0 defects found by the probes (not copied;
asserted as named gaps in the corpus where they bite):
a generic struct literal nested directly inside another
generic struct literal of a *different* template
(`Wrap2 { inner: Box { value: 2 } }`), a generic variant
constructed directly in a generic struct field
(`Holder { w: Wrap::Full(2) }`), and a generic struct
literal as a generic variant payload
(`Wrap::Full(Box { value: 6 })`) are rejected by
Stage 0 with `unknown struct` / `unknown name`, while
the same values through a variable work. An associated
function on a generic type (`Box::make() -> Int`)
passes `yevc check` but fails to link in Stage 0
(undefined label); with a `T` parameter it links and
runs. The self compiler implements all of these
correctly; the corpus asserts the divergence as named
gaps rather than reproducing the defects.

## Completion criteria (declared before implementation)

1. **Declarations**: generic struct/enum declarations
   (any parameter count, forward/mutual references,
   recursive through `List<...>`, unused/phantom
   parameters, a parameter shadowing a declared type
   name) register as templates; the rejections above
   match Stage 0.
2. **Instantiation types**: `Name<args>` parses
   everywhere a type does, deduplicates per argument
   tuple, is distinct per tuple (`Box<Int>` is not
   `Box<String>`), prints as `Box<Int>` in diagnostics,
   and substitutes through generic functions, closures,
   `List`/`Option`/`Result`/`fn` types and other
   instantiations.
3. **Construction**: struct literals and variant
   construction infer arguments from values or the
   expected type (including a generic-function argument
   whose expected type still mentions the function's
   parameters), reject uninferable/phantom cases and
   mismatched fields/payloads, and keep written-order
   evaluation.
4. **Use**: field access/assignment, indexing lists of
   instantiations, `for` over them, f-string fields,
   fn-valued fields called through the instantiation,
   match/if-let/while-let/let-else patterns, contracts
   and generators over instantiations — all with
   Stage-0-identical stdout/stderr/exit code.
5. **Methods**: bare-impl and trait-impl methods on
   generic structs/enums, monomorphised per
   instantiation (contracts and generator methods
   included), associated functions with argument
   inference, bound satisfaction through the bare impl,
   wrong-receiver-argument rejection (`same(Box<String>)`
   on a `Box<Int>`).
6. **Differential corpus**: valid programs
   byte-identical to Stage 0 through the self compiler
   and accepted by self checker/parser; invalid
   programs rejected by Stage 0, self checker (frozen
   code where stated) and self compiler; remaining
   subset rejections (async/actor/lazy/CancelToken,
   generic classes/traits, Float, const of generic
   type, `contains` on composite elements) stay clear;
   named gaps asserted as such; existing selfhost
   checks (3/4/5/6) still green; byte-identical fixed
   point re-proven, with the second-generation compiler
   compiling a generic struct/enum program.

## Named gaps (not part of this slice)

Async/actors/lazy generators/cancellation (thread
runtime), generic classes (blocked on Ibrahim's
confirmation), generic traits/methods (rejected by
Stage 0 too), Float/numeric types, tuples, imports,
type aliases, properties — all as before. Ownership /
borrow soundness stays the self checker's job. A
generic-impl method body that is abstractly invalid but
never instantiated is rejected by Stage 0 and the self
checker, not by the self compiler alone (same shape as
generic function bodies). The self checker's documented
gradual limits (no expected-type propagation in some
positions) may remain for named cases in the corpus.

## Result (2026-12-25)

All six criteria met. Classification: generic
structs/enums are **complete in the self compiler's
subset** in the sense declared above — declarations,
instantiation types, construction inference, use,
bare-impl/trait-impl methods monomorphised per
instantiation, associated functions and bound
satisfaction — with the named gaps below remaining
outside the slice. Async/actors were not attempted;
they remain clear subset rejections.

Differential corpus `tests/selfhost7/test_selfhost7.py`
(`scripts/check_selfhost7.py`): **343/343 checks
passed** — 26 valid programs byte-identical to Stage 0
(stdout/stderr/exit) and accepted by self
checker/parser, 31 invalid programs rejected by Stage
0, self checker (frozen code where stated) and self
compiler, 7 subset programs (actor, lazy generator,
CancelToken, `Box<Float>`, const of generic type,
`contains` on composite elements, `async fn`)
subset-rejecting clearly, 2 checker-gap programs
(uninferable empty-variant/phantom construction passes
the gradual self checker), 4 named-gap programs
(moved `Box<String>`, non-exhaustive match, abstractly
invalid impl methods — ownership/exhaustiveness and
abstract checking are checker territory), 3 Stage 0
defect programs (nested different-template literal,
generic variant in a generic struct field, associated
function with no type parameter in its signature —
implemented correctly here, not copied), and
`examples/generic_structs.yev` through all four tools.

Fixed point re-proven: gen-1 compiles
`selfhost/compiler.yev`, gen-2 output byte-identical,
**2,065,255 bytes** of assembly; gen-2 compiles and
runs a generic struct/enum program.

The self checker gained the missing rejections and
inference for this surface: argument-count / missing-
argument / plain-type-argument validation, struct
literal argument inference with field checking,
unbound variant parameters as unknown, associated
function owner inference, `Self` as the receiver
instantiation, Copy-ness following the payload,
bare-variant rejection, duplicate function/type
names, printing a type parameter, and infinite-size
types (also in the self compiler; recursion goes
through `List<...>`). Two signature-segment
interleaving bugs (fn-type substitution appending to
the shared parameter segment during generic-function
and method instantiation) were fixed.

Regressions: check_selfhost3 223/223, check_selfhost4
333/333 (its generic-struct subset case removed — now
valid, covered by wave 7), check_selfhost5 273/273,
check_selfhost6 261/261 (its two generic struct/enum
subset cases removed likewise; historical wave-6
numbers in its doc/README section are as originally
reported), `cargo test` 59/59.

Remaining named gaps: async/actors/lazy generators/
cancellation (OS-thread/mailbox runtime not emitted),
generic classes (blocked, untouched), generic
traits/methods (Stage 0 rejects too), Float/numeric
types, tuples, imports, type aliases, properties,
const values beyond literals, `contains` on composite
elements; ownership/borrow/exhaustiveness not checked
by the self compiler; abstractly invalid
never-instantiated generic bodies/methods rejected by
Stage 0 and the self checker only; self checker
gradual limits (no expected-type propagation) for
uninferable construction.
