# Closure batch 54 track A — language/compiler quality

Audit of the parser/checker (impl headers, diagnostics),
formatter (precedence), and lint against differential
probes (plain vs `--opt`, formatter round-trip with
execution, lint shapes, LSP protocol). Every candidate
was reproduced against the base compiler (e1d6cc4)
before fixing. Additions only; no new std units; no
push, no app.

## Defects found and fixed

1. **Impl owner type arguments were parsed and
   discarded** (parser/checker). `impl Tr for
   List<String>` silently applied to every `List` — the
   method was callable on `List<Int>` — and
   `impl Box<Frobnicate>`, `impl Box<T, T>`,
   `impl S<Int>` on a non-generic `S`,
   `impl List<List<Int>>`, `extension Box<Frobnicate>`
   and `extension Box<T: Frobnicate>` all passed
   `yevc check`. A concrete argument (`impl Box<Int>`)
   failed later with a confusing `expected Int, found
   T`. The written arguments are now recorded on the
   impl (`ImplDecl::type_args`/`type_arg_bounds`) and
   the checker requires them to repeat the owner's
   parameters (`impl Box<T>` or plain `impl Box`),
   naming the written and expected forms; extension/
   companion bounds are validated like any bound. An
   impl for a generic class was also "unknown type"
   although its template is registered; it now checks,
   builds and runs. All 141 examples still check (the
   generic-trait impls in examples, `impl Sized<Int>
   for Crate`, are trait arguments and unaffected).
2. **The formatter changed program meaning at
   precedence 9** (formatter). Postfix receivers and
   unary operands printed at the same precedence as
   `*`/`/`/`%`, so `(a * b).abs()` formatted to
   `a * b.abs()` (30 became -30 for `a=-10, b=3`),
   `-(a * b)` formatted to `-a * b` and was not
   idempotent (the next format produced `(-a) * b`),
   and `(g()?).abs()` formatted to `g()?.abs()`, which
   re-parses as safe navigation and no longer checks.
   Receivers/operands now print one level above
   `*`/`/`/`%`, and a `?` in postfix/unary position
   keeps its parentheses. The corpus sweep
   (examples/std/selfhost) stays idempotent.
3. **`yevc lint` false positives and missed warnings**
   (lint). A function called only from a class method
   or a class field default was reported unused; a
   function that only calls itself counted as used; an
   unused local function was reported as
   `$local$1$inner`. Unused variables inside match
   arms, if-let bodies, defer blocks and class methods
   were never reported (nested blocks were only linted
   under if/while/for). Unreachable arms after a
   duplicate char or tuple pattern, after `true` +
   `false`, or inside the union of earlier ranges
   (`0..=5`, `6..=10`, then `3..=8`) were missed, as
   was a discarded `Result` from a method call
   (`s.go();`) and a statement after an if/else whose
   both branches return (or a `while true` with no
   break). The name collectors are now one complete
   traversal (the two hand-written walks each skipped
   statement/expression forms), nested blocks are
   linted wherever they appear, arm coverage merges
   interval unions and knows char/suffixed/composite
   duplicates and Bool coverage, discarded `Result`
   covers method/qualified/generic calls, and
   termination knows if/else, match and `while true`.
   Guarded arms still cover nothing and a same-named
   non-`Result` method still suppresses the guess.
4. **Diagnostics leaked the internal trait-use
   encoding** (diagnostics). `fn f<T: List<Int>>`,
   `dyn List<Int>`, `implements List<Int>` and a
   does-not-implement error printed ``unknown trait
   `List$Int` `` / `` `Conv$Int$Int` ``. A
   `display_trait_use` decoder now renders
   `List<Int>`, `Conv<Int, Int>` and nested builtin
   generics (`Conv<List<Int>>`); `display_bound`
   (hover/signature display) uses it too, including
   associated-type bindings.

## Audited, not defects / kept semantics

- Const division-by-zero/overflow traps at runtime,
  identically plain and `--opt` (lazy const inlining,
  closure49-a); shadowed parameters, move/borrow in
  loops and branches, duplicate declarations, pattern
  binding rules, generic bounds, infinite-size and
  cyclic types, deep-nesting (256) and operator-chain
  (512) limits all diagnose correctly.
- Lexer: BOM and CRLF accepted, Arabic identifiers
  work, invalid/surrogate/out-of-range escapes,
  multi-char literals and unterminated strings are
  named errors; formatter literal rendering
  (radix/underscores/suffixes/escapes) round-trips.
- Optimizer: dead trapping operations, unused calls
  with side effects, short-circuiting, constant
  folding (float/string/list/match) and loop sums
  match plain exactly.
- LSP: hover, definition, rename/references with
  shadowing (strings/comments untouched), rename
  validation, diagnostics and incremental `didChange`
  with emoji before the edit point (UTF-16 positions),
  semantic tokens and shutdown all behave correctly.
- Self-host parity: the self-host compiler does not yet
  validate impl-header type arguments, print postfix
  precedence 10, warn on the new lints, or decode
  trait-use display names; declared remainder, not
  hidden.

## Verification

- `scripts/check_closure54_a.py`: structural checks
  plus a behavioural probe (valid `impl Box<T>`,
  `extension Box<T>`, `impl Tr for List<T>`, generic
  class impl, `(a * b).abs()`, `-(a * b)`, `-(a / b)`,
  `-(a % b)`, `(g()?).abs()`) built and run in plain
  and `--opt` modes with identical exact output,
  YIR/x86-64/AArch64 emission in both modes, formatter
  round-trip (parentheses kept, idempotent, formatted
  form runs identically), 14 diagnostic cases each
  asserted exactly once with no encoding leak, and the
  lint probe (recursive-only and local unused
  functions, 4 nested unused variables, 4 unreachable
  arms, discarded method `Result`, unreachable
  statement; class-called helper stays quiet).
  83 checks, PASS (AArch64 emission checked, not
  executed on AArch64 hardware).
- All 141 examples still pass `yevc check`.
- Regression: `check_closure53_a.py`,
  `check_closure52_a.py`, `check_closure51_a.py` PASS,
  and the formatter corpus sweep
  `check_closure21_a.py` 93/93.
- `cargo fmt --check` clean; `cargo clippy --release
  --all-targets -- -D warnings` clean; `cargo test
  --release` 154 passed, 0 failed. Fresh
  `cargo build --release` yevc used throughout
  (stale-yevc gate).
