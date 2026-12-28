# Closure batch 59 track A — language/compiler quality

Audit of patterns, type inference and function values,
with every candidate reproduced against the base compiler
(1c9a21e) before fixing. Additions only; no new std units;
no push, no app. This batch closes the two remainders
closure58-a named: complementary sibling inference and
method values.

## Defects found and fixed

1. **Nested variant patterns were parse errors**
   (AST/parser/checker/YIR/formatter/LSP/debugger/lint).
   `Option::Some(Option::Some(v))`,
   `Option::Some(E::A(v))`, `Option::Some(P { x, y })`,
   `Option::Some(3)`, `Option::Some(1..=9)`, nested
   `if let` / `while let` / let-else all failed, because a
   variant payload could only be a binding name or `_`,
   unlike tuple/struct sub-patterns. Payloads are full
   recursive patterns now (`Pattern::Variant(String,
   Vec<Pattern>)`): literal, range, or-, at-, Bool and
   String payloads, multi-payload variants, deep nesting,
   joint exhaustiveness (an arm covers a variant only when
   every payload sub-pattern is irrefutable; the
   Maranget-style coverage check sees the real
   sub-patterns), and guarded payload evaluation in YIR —
   nested conditions run only inside the tag/class-test
   branch, so a literal pattern against a different
   variant never loads that variant's payload slot.
   `guard let` also takes a full pattern
   (`guard let Option::Some(Option::Some(v)) = o else
   { … }`); a plain name keeps the historical
   Option-unwrap meaning and source-preserving node, a
   compound pattern desugars to the same continuation
   match as pattern `let … else`.
2. **Complementary sibling inference was missing**
   (checker/YIR; the closure58-a remainder).
   `Result::Ok(1) == Result::Err("e")` in either order —
   and the same pair in if/list/match positions — drew
   "cannot infer …" because neither side alone fixes both
   type parameters. Generic enum constructors had the same
   shape: `MyOpt::None` beside `MyOpt::Some(5)`,
   `E::A(1)` beside `E::B("x")` for `E<T, U>`, a unit
   variant beside a typed value in equality, and a
   phantom-parameter struct literal beside a complete
   sibling. Partial types with holes (`Result<Int, ?>`,
   `MyOpt<?>`, …) are now merged across siblings in both
   checker and YIR, so String payloads lower with the
   right type instead of as pointer integers. Two
   supporting fixes fell out of the equality case: the
   expected type propagates through `&…` into a
   hint-needing inner (`a == MyOpt::None` passes
   `&MyOpt<Int>` to `eq`), and an overload candidate
   declared on the receiver's exact generic instance wins
   ties instead of a spurious "ambiguous call".
3. **Method values were unsupported** (checker/YIR; the
   other closure58-a remainder). `let f = p.get;` drew
   "has no field or property"; trait, extension,
   class-virtual, `dyn` and trait-bound methods likewise;
   `let f = P::of;` was treated as a zero-argument call;
   constructors (`Option::Some`, `Result::Ok`/`Err`,
   `E::A`, generic `MyOpt::Some`) could not be values.
   All of these are values now — generic and overloaded
   methods under an expected fn type, constructors under
   an expected fn type, associated functions including
   generic-owner (`Box::of`) and bound (`T::assoc`)
   forms. The wrapper body is an ordinary call at the
   binding span, so virtual/`dyn`/bound dispatch, overload
   selection, generic instantiation, visibility,
   deprecation (including the closure58-a trait-annotation
   rule) and purity match a direct call exactly. Receiver
   semantics are the closure-capture semantics: heap
   receivers share their box (mutation visible both ways,
   original stays usable), scalars copy. A real field or
   property of the same name keeps its meaning.

## Audited, not defects

- Generic `@derive(Clone, Eq, Debug)` on struct/enum/
  record; closure capture/escape (scalar snapshot, struct
  shared box, list move); operator overloads; ranges;
  while-let; try/`?`; defer; named/default/variadic
  methods; generics and supertraits; primitive impls;
  recursive types through lists; const string/list.
- Unsupported by design, unchanged, with clean
  diagnostics where applicable: list patterns,
  range-as-value, slice syntax, break-with-value, struct
  update syntax, tuple/unit/struct-variant enum syntax,
  generic type parameter defaults, const generics,
  type-alias generics, derive Hash/Ord, trait bounds on
  struct/enum type parameters (bound generic functions
  instead).

## Limits / remainders

- Bound builtin method values (`s.len`, `xs.push`) and
  builtin function values are still unsupported; the
  diagnostic names the rule and suggests a closure.
- Async, variadic and owning-`self` (`self: Self`)
  methods cannot be bound as values yet — each call would
  need its own spawn/argument list/receiver — and get
  clean diagnostics suggesting a closure. Generic and
  overloaded methods and payload constructors need an
  expected fn type to fix the signature.
- `@must_use` applies to calling a bound method value
  only through the direct-call path; discarding the
  result of `f()` where `f` is a bound `@must_use` method
  is not yet diagnosed (deprecation is checked at binding
  time).
- `for ch in "…"` still iterates UTF-8 bytes as `Int`;
  changing the element type would break existing
  programs. Assigning through a `&mut Int`/`&mut String`
  parameter is still rejected; a scalar borrow is a copy
  by design.
- Self-host parity remainder: the self-hosted compiler
  does not yet implement nested variant patterns,
  complementary sibling inference, method/associated/
  constructor values, or pattern `guard let`.

## Verification

- `scripts/check_closure59_a.py`: structural checks plus
  a probe (nested Option/enum/struct/literal/range/String
  patterns, nested while-let/if-let, pattern `guard let`;
  complementary Result/generic-enum sibling inference in
  equality/if/list/match with Int and String payloads;
  bound inherent/trait/extension/class-virtual/`dyn`/
  trait-bound/generic/overloaded method values,
  associated-function and constructor values) built and
  run plain and `--opt` with identical exact output, YIR
  and x86-64/AArch64 emission, formatter round-trip
  (nested patterns kept, idempotent, formatted form runs
  identically), and 12 diagnostic cases asserted with no
  internal name leaking. Example:
  `examples/closure59_a.yev`.
- `cargo fmt`, clippy and relevant existing closure
  checks are recorded in the batch report.
