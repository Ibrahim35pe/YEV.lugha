# Closure batch 64 track A — language/compiler + self-host parity

Audit of the closure63 named remainders (alias
construction, `@derive(Ord)`/`Hash`, fn parameter
patterns, float literal correct rounding), with every
defect reproduced against the base compiler (219b411)
before fixing, plus fresh probing of checker/codegen/
formatter/lint. Priority per Ibrahim: improve the
compiler and missing things, self-host parity first.
Additions only; no new std units; no push, no app.

## Defects found and fixed (Stage 0)

1. **Constructing through a type alias failed**
   (checker/YIR). `type P2 = Point; P2 { x: 3 }` drew
   E101 unknown struct `P2`; `E2::A(3)`, `Maybe::None`,
   `R::Ok(3)`, `MyInt::MAX`, `P2::make()`, generic
   `Box { value: 3 }` / `Box::A(3)`, class alias
   literals, and patterns `E2::A(v)` / `P2 { x, .. }` /
   `D2(d)` likewise. An alias now names the underlying
   type for construction, qualification and patterns:
   a plain alias pins the result type (`Maybe::None`
   needs no annotation, `IP::make()` is `Pair<Int>`),
   a generic alias constructs with inference and its
   bounds are checked at construction
   (`Sorted { v: 3 }` is E102 naming the trait), an
   alias to a non-struct is a clean E102, and
   `@deprecated` on the alias is reported under its
   own name.
2. **Float16 literals were rounded twice** (lexer/ast).
   The decimal was parsed to `Float` then rounded to
   Float16, so `1.00048828125000000001f16` (just above
   the midpoint between 1.0 and the next Float16)
   became 1.0, and `0.00000003f16` became 0 instead of
   the smallest subnormal (a second bug zeroed values
   in (2^-25, 2^-24)). Literals now round the written
   decimal exactly to binary16, ties to even, with
   exact midpoint comparisons; `65520f16` and above
   remain out-of-range E001. Float32 suffix literals
   were already correctly rounded.
3. **A trapping `const` initializer panicked at first
   use** (checker). `const` is documented compile-time,
   but `const X: Int = 9223372036854775807 + 1;`,
   `1 / 0`, `[1, 2][5]`, `1 << 64`, `255u8 + 1u8` and
   chained consts passed `yevc check` and panicked at
   runtime (exit 101) when used. Const initializers
   are now evaluated at compile time (short-circuit
   and dead branches honoured, float division by zero
   still yields infinity); a certain trap is E102
   "const `X` initializer traps at compile time: …"
   at the trapping subexpression, reported once at
   the origin const. Anything the evaluator does not
   model is left alone — it only rejects certain
   panics.
4. **Const block/match bindings were rejected**
   (checker). `const X: Int = { let a = 3; a * 2 };`,
   tuple lets and `match Some(3) { Some(v) => v }`
   drew "`a` is not a const" although const blocks
   explicitly allow let bindings. Bindings are now
   tracked through blocks, branches and match arms.
5. **Generic inference had no `Array` arm** (checker,
   sibling of the closure63 `subst_type` fix).
   `fn first<T>(a: Array<T, 3>) -> T` called with
   `[7, 8, 9]`, and `struct B<T> { v: Array<T, 2> }`
   with `B { v: [3, 4] }`, failed inference.
   Unification (including list-literal against array,
   with length still checked), materialization,
   derive parameterisation and parameter detection
   now walk `Array<T, N>`. A real `List` value still
   does not match an `Array` parameter.

Fresh probing otherwise clean: ~60 semantic probes
plain vs `--opt` identical (Float16/32 arithmetic,
Int128, shifts, patterns, defer, closures, dyn
dispatch, literals, Arabic identifiers,
interpolation); formatter idempotent on all examples;
lint catches unused variables/functions and
unreachable arms/statements.

## Self-host parity

The self-hosted parser/checker/compiler
(`selfhost/*.yev`, each with its own front end) now
match Stage 0 on the parity probes in
`scripts/check_closure64_a.py` (compiled with both
compilers, stdout compared):

- **Generic type aliases** with bounds and `where`
  clauses (either side of `=`): parser S-expression,
  checker expansion/substitution with bound checking
  at annotation and construction, compiler
  substitution into the RHS. `Box<T>=List<T>` (no
  spaces, `>=` lexed as one token) works in all three.
- **Destructuring `for` patterns**: parser
  `(for-each-pat …)`, checker bindings typed from the
  element type with E103 for a refutable pattern and
  the range diagnostic, compiler bindings over lists,
  strings and generators.
- **Struct literals inside delimiters in conditions**
  (checker; parser and compiler already handled the
  probe / now match).
- **Alias construction and patterns**: struct/enum/
  Option/Result/scalar-associated/generic construction
  and struct/class/variant patterns through aliases,
  in checker and compiler.
- **Qualified and nested variant patterns**
  (`E2::A(v)`, `Option::Some(Option::Some(v))`) in
  parser, checker and compiler, including payload
  sub-pattern tests and exhaustiveness summaries
  (a nested non-catchall payload no longer counts as
  covering the variant).
- **Exact Float16 literals**: the shared wide-literal
  transform rounds the written decimal exactly and
  emits the exact decimal expansion; out-of-range
  literals are rejected by checker and compiler
  instead of producing infinity.
- **Const block/match bindings and const trap
  diagnosis**: checker and compiler both accept
  `{ let a = 3; a * 2 }` / match-bound consts and
  reject certainly-trapping initializers (overflow
  including chained consts, division by zero, shift
  out of range, list index out of bounds) with the
  Stage 0 wording.

## Honest remainders

- `@derive(Ord)` / `@derive(Hash)` still do not
  exist: there are no `Ord`/`Hash` traits in core
  (`Comparable`/`Hashable` live in `std/collections`),
  so this is a trait-design decision, not a small
  derive addition. Unknown derives remain E205.
- Function/closure parameters are not patterns
  (`fn f((a, b): (Int, Int))` is E002); parameters
  are immutable and there is no shadowing, by design
  as probed.
- Bound method values (`let f = p.get; f()`) work in
  Stage 0 and the self-hosted checker accepts them,
  but the self-hosted compiler still rejects them
  ("unknown field `get`"). Builtin/generic/async/
  owning method values likewise remain compiler
  parity remainders from closure59/60.
- Joint exhaustiveness of nested variant patterns
  (`Some(Some(v)) | Some(None) | None`) is
  approximated in the self-hosted checker/compiler
  summaries: each arm is classified alone, so a
  jointly-exhaustive nested match may draw a false
  non-exhaustive diagnostic there. Stage 0 decides
  it exactly.
- The self-hosted compiler does not enforce generic
  alias bounds (codegen only substitutes); Stage 0
  and the self-hosted checker reject violations.
- Const trap evaluation in the self-hosted tools
  covers integer/Bool expressions, chained consts,
  associated constants and list-literal indexing;
  traps inside const blocks/matches/structs are
  diagnosed by Stage 0 only. Struct-pattern shorthand
  bindings inside a const initializer are likewise
  Stage-0-only in the token-scan validation.
- Earlier named parity remainders not touched here:
  sibling/complementary inference details,
  local-fn annotation enforcement, slice boundary
  trap in generated runtime code, derive import
  hints, formatter trailing-comment placement.

## Verification

- `scripts/check_closure64_a.py`: structural checks,
  example plain + `--opt` with exact output, YIR and
  x86-64/AArch64 emission, formatter round-trip,
  nine diagnostics, and sixteen parity probes through
  Stage 0 and the self-hosted parser/checker/compiler
  with compared stdout.
- `examples/closure64_a.yev` output (plain and
  `--opt` identical): point/pair/box/circle/none/max,
  `f16=1.000977`, `tiny=5.960464e-8`, `const=46`,
  `first=7`.
