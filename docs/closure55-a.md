# Closure batch 55 track A — language/compiler quality

Audit of traits, method receivers, and the surrounding
checker/formatter/doc surface against differential probes
(plain vs `--opt`, formatter round-trip with execution,
cross-file imports, every guide example). Every candidate
was reproduced against the base compiler (ca71e94) before
fixing. Additions only; no new std units; no push, no app.

## Defects found and fixed

1. **Trait default methods did not exist** (parser/checker/
   formatter/doc). The guide has always claimed traits
   declare behaviour "with default methods", but a body in
   a trait was a parse error (`expected ';', found '{'`).
   A default body is now recorded on the trait method
   (`TraitMethod::body`) and synthesized as an ordinary
   impl method into every `impl Trait for Type` that does
   not provide the method itself — an impl method wins —
   so concrete calls, `dyn` dispatch, trait-bound calls,
   supertrait defaults, associated types (`Self::Item`),
   generic traits (type parameters substituted from the
   impl header's recorded `trait_args`, including types
   written inside the body), generic methods, `pure`,
   `async` and `&mut Self` defaults all go through the
   existing checking, dispatch and codegen with no special
   case. The copy is checked against the concrete `Self`
   at each impl, so a type error in the body points at the
   body. Contract clauses on a default are wrapped per
   impl (inner body in a separate inherent impl, as for
   written methods) and enforced at runtime. Synthesis
   runs per file in `expand_program` and again over the
   merged program in the loader, so a trait and its impl
   split across files work; it is idempotent. The
   formatter prints the body (round-trip idempotent,
   formatted form runs identically) and `yevc doc` marks
   the method `(default)`. A missing required method
   beside a default is still diagnosed by name.
2. **The `self` parameter type was barely checked**
   (checker). `check_self_param` accepted any named or
   scalar type, so `impl S { fn f(self: Int) }` compiled
   and reinterpreted the receiver pointer as an `Int`
   (garbage that differed between plain and `--opt`),
   `self: String` segfaulted, `self: Option<Self>` passed,
   and a concrete `self: &Box<Int>` inside `impl Box` did
   the same on a `Box<String>` receiver. `self` must now
   resolve to the owner type itself — `Self`, `&Self` or
   `&mut Self` — in traits, impls/extensions and classes,
   with the found type named in the diagnostic. Writing
   the owner name (`&S`, `&Box<T>`) resolves to the same
   type and stays accepted, as do builtin owners
   (`self: Int` in `extension Int`, `self: String` in
   `extension String`). Actors already validated this.

## Audited, not defects / kept semantics

- Float identities under `--opt` (NaN comparisons,
  `-0.0`, `x * 0.0`, `x - x`), div/mod strength
  reduction on negative operands, shift-amount traps,
  and float-to-int conversion traps (NaN/inf/overflow)
  match plain exactly.
- Named/default/variadic arguments (duplicates, unknown
  names, positional-after-named all diagnosed; defaults
  must be constant expressions), overload resolution and
  ambiguity, `tailrec` tail-position enforcement,
  generators, closure capture-by-value (including loop
  and escaping counters), defer order, or-patterns,
  `??`/`?.`/guard-let (non-diverging else rejected),
  compound assignment (place evaluated once), operator
  overloads, records, generic methods, bound violations,
  macros, derive (unknown names named with the supported
  list), class abstract/final/private/protected rules,
  contracts, arrays, `?T`, `?` propagation, extensions
  on primitives, supertrait requirements, associated
  types, literals/escapes, and short-circuit side
  effects all behave correctly.
- Checker soundness: use-after-move (including in loops),
  mutating through `&`, returning a borrow, container
  invariance, override signature mismatch, unimplemented
  abstract methods, duplicate fields/variants/parameters/
  type parameters/trait methods, guarded non-exhaustive
  matches, infinite-size types, cyclic consts, and
  missing returns all diagnose correctly.
- Optimizer: LICM does not hoist a trapping division out
  of a zero-trip loop, dead trapping code and inlined
  traps still trap, loop sums and string concatenation
  match plain exactly.
- Formatter: 40 generated programs (unparenthesized
  operator mixes, unary, postfix `abs`, calls) format
  idempotently and run identically; `??`, if/match as
  operands, `?`, `await` and range bounds round-trip.
- Every guide example runs with its documented output
  (21/23 as extracted; the other two import paths are
  relative to the guide tree, not the compiler).
- Declared remainders: a default body is checked at each
  impl against the concrete `Self`, so a trait that is
  never implemented does not have its default body
  type-checked; self-host parity for both fixes (the
  self-host compiler does not yet parse trait default
  bodies or reject a wrong-typed `self`).

## Verification

- `scripts/check_closure55_a.py`: structural checks plus
  a behavioural probe (inherited, overridden,
  default-calling-default, bound, `dyn`, generic-trait
  and `&mut Self` defaults, owner-named `self`) built and
  run in plain and `--opt` modes with identical exact
  output, YIR/x86-64/AArch64 emission in both modes,
  formatter round-trip (body kept, idempotent, formatted
  form runs identically), `yevc doc` default marker, a
  contract-carrying default enforced in both modes
  (exit 101), a cross-file trait/impl pair in both
  modes, and 8 diagnostic cases each asserted exactly
  once. 39 checks, PASS (AArch64 emission checked, not
  executed on AArch64 hardware).
- All 142 examples still pass `yevc check` (141 before,
  plus `examples/closure55_a.yev`).
- Regression: `check_closure54_a.py`,
  `check_closure53_a.py`, `check_closure52_a.py`,
  `check_closure51_a.py` PASS, and the formatter corpus
  sweep `check_closure21_a.py` 93/93.
- `cargo fmt --check` clean; `cargo clippy --release
  --all-targets -- -D warnings` clean; `cargo test
  --release` 156 passed, 0 failed. Fresh
  `cargo build --release` yevc used throughout
  (stale-yevc gate).
