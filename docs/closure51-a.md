# Closure batch 51 track A — language/compiler quality

Audit of the parser, type checker (match exhaustiveness)
and optimizer against differential probes (plain vs
`--opt`, exhaustive vs missing-combination matches,
generic syntax with and without spaces). Every candidate
was reproduced against the base compiler (7556928)
before fixing. Additions only; no new std units; no push.

## Defects found and fixed

1. **Generic type with no space before `=` did not parse**
   (parser). `let xs: List<Int>=[1];` was
   `expected '>', found '>='` and
   `List<List<Int>>=[[1]]` was `expected '>', found '>>='`:
   the lexer merges the generic closer with the following
   `=`, and `expect_gt` only split `>>`. The same hit
   `Option<..>=`, `Result<..>=`, `Array<.., N>=`,
   `const XS: List<Int>=...` and triple/quadruple nesting
   (`>>>=`, `>>>>=`). `expect_gt` now also splits
   `>=` into `>` + `=` and `>>=` into `>` + `>=` (the
   next closer splits that in turn). Every caller parses
   a type, a bound, or a turbofish argument list (whose
   closer is followed by the call's `(`), so genuine `>=`
   comparisons and `>>=` compound assignment in expression
   position are unaffected and covered by the probe.
2. **Jointly-exhaustive product matches were rejected**
   (checker). The covered-set exhaustiveness only knew a
   whole arm is a wildcard, a variant name, a Bool
   literal, or an integer interval set, so coverage
   across columns was invisible: `(true, _)` /
   `(false, _)` and all four pairs on `(Bool, Bool)`,
   `P { x: true, .. }` / `P { x: false, .. }` on a
   struct (including a generic struct), `(Some(_), true)`
   / `(Some(_), false)` / `(None, _)` on
   `(Option<Int>, Bool)`, integer-range × Bool, and the
   enum/Result/String/Char/nested-tuple/or-pattern/
   `@`-pattern forms all drew E103 despite covering every
   value. The lowering already matched them correctly
   once a `_` arm was added; only the checker was wrong.
   A usefulness (Maranget) check over the unguarded arms
   now decides coverage: constructor splitting for
   Bool/tuple/Option/Result/enum/plain-struct, interval
   segment splitting for integer/Char columns (UInt128
   in sign-flip key space, Char across the surrogate
   gap), literal splitting for String. It is purely
   additive (it can only suppress E103) and bails out
   conservatively on class downcast patterns, ill-typed
   heads, opaque types, and row/depth/budget caps, so
   sealed-class and existing diagnostics are unchanged.
   Missing combinations and guarded arms still draw E103.
3. **`--opt` erased the `MIN % -1` trap** (optimizer).
   Constant folding computed the remainder in i128, where
   a narrower MIN gives 0 and is in range, so
   `Int::MIN % -1` (and Int8/Int16/Int32) printed `0`
   under `--opt` while plain aborted with
   `integer overflow` — and `checked_rem` returns `None`
   for the same case. Folding now refuses `MIN % -1` at
   every signed width, leaving the runtime trap in place.
   (`MIN / -1` already refused to fold: the quotient is
   out of range.)

## Audited, not defects / kept semantics

- Nested variant payload patterns (`Some(1)`,
  `Some(Some(n))`, `A((x, y))`) are still a parse error:
  variant payloads are bindings only. That is a declared
  language gap with a named diagnostic, not a silent
  miscompile; closing it needs a `Pattern::Variant`
  payload-type change across checker/YIR/fmt/LSP and the
  self-host compiler, so it is not folded into this
  batch.
- String `slice` is byte-indexed and can split a UTF-8
  character, producing invalid UTF-8; std scans bytes
  through it (`slice(i, i + 1)`), so trapping mid-char
  slices would break std. `upper`/`lower` are ASCII-only;
  the catalogued Unicode case operations live in
  `std/text.yev`.
- `&mut Int` / `&mut String` parameters cannot be
  assigned through (`cannot assign to immutable`):
  borrowing a scalar is a copy (guide ch. 5), and
  `&mut` struct/list/tuple field and index writes work.
- Optimizer folding of the other trap cases (overflow
  add/sub/mul/neg/abs, shift out of range, div/rem by
  zero, conversion overflow, list/string bounds) already
  refused to fold and traps identically plain and
  `--opt`; float identities (`x == x`, `x - x`, `x * 0`)
  are not simplified across NaN/infinity.
- Formatter round-trip over all 141 examples was already
  idempotent; the probe's formatted form also checks and
  is idempotent.
- Self-host parity: the self-host compiler does not yet
  split `>=`/`>>=` generic closers, decide product
  exhaustiveness, or trap folded `MIN % -1`; declared
  remainder, not hidden.

## Verification

- `scripts/check_closure51_a.py`: structural checks plus
  a behavioural probe (generic closers at depths 1–4,
  Option/Result/Array/const/alias forms, genuine
  `>=`/`>>=`/`>>`, 19 product-match results covering
  every arm form, remainder-by-`-1` and `checked_rem`)
  built and run in plain and `--opt` modes with identical
  exact output, YIR/x86-64/AArch64 emission in both
  modes, formatter round-trip, 5 `MIN % -1` panic cases
  in both modes, and 6 non-exhaustive diagnostic cases.
  37 checks, PASS (AArch64 emission checked, not
  executed on AArch64 hardware).
- Regression: `check_closure50_a.py` PASS,
  `check_closure49_a.py` PASS.
- `cargo fmt --check` clean; `cargo clippy --release`
  clean; `cargo test --release`: 154 passed, 0 failed.
  Fresh `cargo build --release` yevc used throughout
  (stale-yevc gate).
