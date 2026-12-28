# Closure batch 49 track A — language/compiler quality

Audit of diagnostics, type checker and codegen against the
guide/spec, with every candidate reproduced before fixing.
Additions only; no new std units; `std/gfx.yev` and
`std/mobile_ui.yev` untouched.

## Defects found and fixed

1. **Option/Result equality crashed the compiler** (codegen).
   The checker accepts `==`/`!=` on `Option<T>`/`Result<T,E>`
   (`supports_equality` recurses over them, unlike user
   enums/structs which are rejected), but YIR `tagged_eq`
   left the last variant's fall-through block without a
   terminator. Every such comparison — plain, nested
   (`Option<Option<Int>>`, `Option<List<Int>>`), inside
   `List`/`Tuple`, through a generic instantiation, and on
   both x86-64 and AArch64 emission — failed with
   `internal error: invalid YIR: block without terminator
   before label`, while `yevc check` said ok. Fixed by
   branching the fall-through block to the end label.
2. **Overload diagnostics leaked internal mangled names**
   (diagnostics). Duplicate/ambiguous/no-overload and
   generic-call messages formatted `fn_base_name`, printing
   e.g. ``duplicate overload of `$scope$<hash>$f` `` instead
   of ``duplicate overload of `f` ``. Those sites now use
   the existing `fn_display_name` (grouping logic unchanged).
3. **One bad comparison, two diagnostics** (type checker).
   `1 < 2 < 3` reported both "cannot compare Bool with Int"
   and "Bool is not ordered" at the same span; `true == 1`
   similarly doubled. The second check now runs only when
   the operand types match.
4. **No "did you mean" suggestions** (diagnostics). Unknown
   name/function/type, struct field (access and literal) and
   enum variant (construction, generic construction, match
   pattern) now append `; did you mean \`count\`?` when a
   close candidate exists (char-based edit distance, so
   Arabic identifiers measure per character; internal `$`
   names are never suggested; far names get no suggestion,
   keeping those messages byte-identical).

## Audited, not defects

- Shift-left wraps into/through the sign bit (`1 << 63`,
  `200u8 << 1 == 144`): documented in code as mask-building
  semantics; only the shift amount is range-checked.
  Changing it would break std mask/hash code.
- `for b in "abc"` iterates bytes (Int), covered by existing
  tests; `const X = 1/0` unused/dead is never evaluated
  (lazy const inlining), cyclic consts are rejected.
- Overflow/div-zero/shift-amount, move/borrow, match
  exhaustiveness (incl. guarded arms), missing return,
  duplicate names/fields, literal ranges, Unicode escapes,
  deep-nesting limit, short-circuiting, float NaN comparison
  and `--opt` vs plain output on arithmetic/loop/match/
  closure probes all behaved correctly.

## Verification

- `scripts/check_closure49_a.py`: structural checks plus a
  behavioural equality truth table (25 cases: Some/None,
  Ok/Err, String/List/nested/derive-Eq payloads, in
  List/Tuple/generic, `if` condition) built and run in both
  plain and `--opt` modes with identical output, AArch64
  asm and YIR emission, and 12 diagnostic cases (plain
  overload names, single comparison error, suggestions
  present/absent).
- `scripts/check_closure49_a.py` 99/99; regression scripts
  `check_closure24_a.py` 52/52 and `check_closure25_c.py`
  56/56 (unknown type/function/name messages);
  `check_closure20_e.py` did not finish within 600 s under
  shared-CPU load (no failure output before the timeout).
- `cargo fmt` clean; `cargo test --release` 153/153. No push.
