# Closure batch 63 track A — language/compiler quality

Audit of the closure61-a named remainders (generic type
aliases, `for (a, b)` destructuring), with every item
reproduced against the base compiler (426234e) before
fixing, plus two defects found beside them. Additions
only; no new std units; no push, no app.

## Defects found and fixed

1. **Generic type aliases were a parse error**
   (parser/checker/fmt). `type Box<T> = List<T>;` drew
   "expected `=`, found `<`". Aliases now take type
   parameters with bounds and `where` clauses (either
   side of `=`) exactly like generic functions. The
   body resolves once with the parameters in scope
   (bounds validated there, like a generic function's),
   and each use expands transparently: `Box<Int>` is
   `List<Int>` in every later check, including inside
   other generic types, function signatures, imported
   files and the read-only bound-binding resolver. No
   generic instance is registered under the alias name,
   so method dispatch, layout and reflection see the
   underlying type. Arity (`Box<Int, String>`, and a
   plain alias used with arguments), bare use, unknown
   body/bound names, duplicate parameters and cycles
   (`A<T> = B<T>`, `B<T> = A<T>`, `A<T> = List<A<T>>`)
   are clean diagnostics; a bound violation names the
   trait and parameter, and a caller parameter must
   declare the bound the alias requires.
2. **`for` destructuring was a parse error**
   (parser/checker/YIR/fmt/debugger/LSP). `for (a, b)
   in pairs` drew "expected identifier, found `(`",
   and `for _ in xs` likewise. A `for` head may now be
   any pattern — tuple, struct (rename/`..`), nested,
   `@`, wildcard, single-variant enum, exhaustive
   or-pattern — binding like a one-arm match over each
   element, over lists, arrays and generators alike,
   with break/continue/labels, defer, closure capture
   loop invariants naming the bindings, behaving as
   for a plain name.
   The pattern must be exhaustive over the element
   type: `for Some(v) in opts` is E103 naming the
   element type, never a silent skip. A pattern over
   a range is a parse diagnostic (ranges yield plain
   `Int`). The debugger snapshots the pattern bindings
   typed from the element type, like match-arm
   bindings, and rename/free-variable/import passes
   treat the bindings as the loop's bound names.
3. **`subst_type` had no `Array` arm** (checker). A
   generic struct field `a: Array<T, 3>` kept the bare
   parameter after instantiation, so `B<Int>` rejected
   Int elements with "expected T, found Int" and
   `b.a[0] + b.a[2]` was "operator `+` not defined
   for T" — on the base compiler, with no alias
   involved. Array element types now substitute like
   list element types.
4. **Struct literals inside delimiters in a condition
   were a parse error** (parser). `for p in [P { x: 1
   }] { ... }`, `if [P { x: 1 }].len() == 1 { ... }`,
   `if (P { x: 2 }).x == 2 { ... }` and `if f(P { x:
   3 }) { ... }` all drew "expected `]`, found `{`"
   (or the paren/argument equivalent), although the
   literal is unambiguous inside `[]`, `()`, call
   arguments and an index. The no-struct-literal
   condition context now ends at the opening delimiter
   and resumes after it; a bare struct literal as a
   whole condition/scrutinee keeps the existing rule.

Guide chapters 4 (control flow) and 8 (generics) and
`docs/GRAMMAR.ebnf` now document both forms.

## Audited, not defects

- Minimum-value literals (`-9223372036854775808`,
  `-128i8`, pattern forms), division/modulo signs,
  shift/overflow/conversion traps, NaN comparisons,
  short-circuit order, argument/index/compound
  evaluation order, closure capture in loops, defer
  order, match ranges (negative, Char, or-patterns),
  move/borrow/pure/tailrec/exhaustiveness diagnostics,
  and plain-vs-`--opt` output over ~150 probes —
  behaved as documented, no plain/`--opt` divergence.
- `T: Clone` without importing `std/core.yev` is
  "unknown trait `Clone`" for generic functions and
  structs on the base too; alias bounds behave the
  same. `@deprecated` on a generic alias reports at
  the use, like a plain alias.

## Limits / remainders

- Constructing through an alias still names the
  underlying type: `type P2 = P; P2 { x: 1 }` is
  "unknown struct `P2`" and `E2::A(3)` through an
  enum alias is "unknown name `E2::A`" (both clean,
  both pre-existing for plain aliases).
- `@derive(Ord)`/`Hash` still do not exist (clean
  E205 naming the supported derives); function and
  closure parameters still cannot be patterns
  (`fn f((a, b): (Int, Int))` is a parse error).
- Self-host parity: the self-hosted compiler does not
  yet implement generic type aliases, `for` patterns,
  the `Array` substitution fix, or delimited struct
  literals in conditions (on top of the closure62-a
  parity list).

## Verification

- `scripts/check_closure63_a.py`: structural checks
  plus a probe (generic aliases incl. nested/bounded/
  array/function-typed, tuple/struct/wildcard `for`
  patterns, generator destructuring, generic-struct
  `Array<T, 3>` field, delimited struct literals)
  built and run plain and `--opt` with identical exact
  output, YIR and x86-64/AArch64 emission, formatter
  round-trip with a comment inside the pattern
  (idempotent, formatted form runs identically), the
  example, 9 diagnostic cases asserted with no
  internal name leaking, a generic alias across an
  import, and a debugger session snapshotting pattern
  bindings. Example: `examples/closure63_a.yev`.
- `cargo fmt`, clippy and relevant existing closure
  checks are recorded in the batch report.
