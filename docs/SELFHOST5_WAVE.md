# Self-host wave 5: class inheritance (2026-12-25)

Track 4 of wave 5. Stage 0 inheritance landed in 57a4a02
(`docs/INHERITANCE.md`); `selfhost/parser.yev` already parses the
full syntax, but `selfhost/checker.yev` and
`selfhost/compiler.yev` reject it with a subset diagnostic.
This track removes that rejection: the YEV-written checker
understands inheritance semantics and the YEV-written compiler
executes inheritance programs with Stage-0-identical behaviour,
preserving the byte-identical fixed point.

## Completion criteria (declared before implementation)

1. **Declarations**: `abstract`/`final`/`sealed class`,
   single `extends`, `implements Trait, ...`, member
   visibility `pub`/`protected`/`private`, member
   `abstract`/`final`/`override`, and field defaults compile
   and check in the self-hosted tools. Plain classes keep
   their historical layout/behaviour and may be extended.
   Extended-form classes default fields to `private`,
   methods to `pub`, as Stage 0.
2. **Layout/init**: hierarchy classes carry a hidden class-id
   slot, then ancestor fields root-to-leaf, then own fields.
   Struct literals initialise inherited + own fields;
   initialisers and defaults evaluate root-to-leaf regardless
   of written order; a defaulted field may be omitted.
3. **Dispatch**: borrowed-receiver methods dispatch
   dynamically through a base value, `&Base`, `&mut Base` and
   heterogeneous `List<Base>` (closed-world class-id
   branching, as Stage 0); inherited and `final` methods,
   multi-level (3+) hierarchies, and trait-method calls
   reaching subclass overrides work. `super.method(...)`,
   `super.field` (read and assign) and `super::assoc(...)`
   bypass the override.
4. **Rules (joint rejection with Stage 0)**: abstract/sealed
   instantiation, unimplemented abstract methods in a
   concrete subclass (multi-level deferral accepted),
   extending `final`, overriding `final`, missing/spurious
   `override`, override signature/receiver mismatch,
   visibility narrowing, private/protected access from
   outside the allowed class chain (fields, methods,
   associated functions, struct literals), inheritance
   cycles, self-extension, unknown/struct/enum/trait parent,
   field shadowing and field/method collisions,
   `implements` with no satisfying impl (inherited impl and
   abstract deferral accepted), `super` misuse, implicit
   downcast, container invariance (`List<Dog>` is not
   `List<Animal>`).
5. **Subtyping**: upcast in binding, assignment, argument,
   return, struct field and `Option`/`Result` payload
   positions; least-upper-bound inference for list literals
   and `if`/`match` branches of sibling classes.
6. **Checked downcast**: `downcast::<T>(v) ->
   Result<T, Base>` (Err returns the original value),
   `is_a::<T>(&v)`, `class_name(&v)`, with unrelated-target
   rejection.
7. **Differential corpus**: valid programs byte-identical to
   Stage 0 in stdout/stderr/exit code through the self
   compiler and accepted by the self checker; invalid
   programs rejected by Stage 0, self checker (with the
   frozen diagnostic code where the checker reports codes)
   and self compiler; `examples/inheritance.yev` through
   Stage 0, parser, checker and self compiler with identical
   output; existing selfhost checks still green; the
   byte-identical fixed point re-proven, with the
   second-generation compiler compiling an inheritance
   program.

## Named gaps (not part of this slice, clear subset rejection)

Properties (`get`/`set`, including virtual/abstract/final
properties) remain outside the self compiler/checker subset
(they were never in it; parser awareness only), as do the
pre-existing subset exclusions: imports (so cross-file
parents and sealed cross-file rejection are Stage-0-only
here; sealed same-file works), Float/numeric types,
closures, user generics, tuples, type aliases, async/actors/
lazy generators/cancellation, `@derive` on classes, and
generic classes. Ownership/borrow soundness around upcast
remains the self checker's gradual approximation, as before.

## Result (2026-12-25)

Full execution was closable; no fallback needed.
`selfhost/checker.yev` validates inheritance semantics
(parent resolution, cycles, sealed same-file/cross-file via
imports, visibility defaults, shadowing/collisions, override
and abstract rules, `implements` satisfaction) and checks
expressions (chain lookup, visibility E104, `super`,
`downcast`/`is_a`/`class_name`, upcast + LUB, struct-literal
inherited fields/defaults, pattern inherited fields,
constructor-payload upcast with `Option`/`Result` invariance
preserved). `selfhost/compiler.yev` executes inheritance:
hidden class-id slot, root-to-leaf layout/init, closed-world
virtual dispatch, `super`, checked downcast. Parser gained
empty struct literals and member modifiers in `impl` blocks
(additions only; existing S-expressions unchanged).

Differential corpus `tests/selfhost5/test_selfhost5.py`
(`scripts/check_selfhost5.py`): **273/273 checks passed** —
17 valid programs byte-identical to Stage 0 in
stdout/stderr/exit through the self compiler and accepted by
parser + self checker; 41 invalid programs rejected by
Stage 0, self checker (frozen code asserted) and self
compiler; 1 subset program (properties) accepted by Stage 0
and subset-rejected by checker/compiler; the shipped
`examples/inheritance.yev` through all four tools with
identical output; checker imported-parent acceptance and
sealed cross-file rejection (compiler subset-rejects imports,
as before); parser + self checker accept all four selfhost
sources; byte-identical fixed point re-proven
(**1,616,885 bytes** of assembly), gen-2 compiler compiles
and runs an inheritance program.

Regressions: `scripts/check_inheritance.py` 60 checks
(its self-host section now asserts checker acceptance and
compiler execution of the example instead of subset
rejection), `scripts/check_selfhost4.py` 335/335,
`scripts/check_selfhost3.py` 213/213.

**Classification: complete by the declared criteria above.**
Not complete in the full spec sense: properties remain
outside the self checker/compiler subset, the compiler has
no imports (cross-file parents are checker/Stage-0 only),
and the other named gaps stand. YEV overall and chapter 9
remain partial.
