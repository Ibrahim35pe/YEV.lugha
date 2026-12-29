# Closure batch 65 track A — compiler/self-host parity

Priority per Ibrahim: a full compiler in YEV itself.
An external reviewer claimed the self-host compiler is
incomplete/a sub-compiler; this batch closes the named
remainders from `docs/closure64-a.md`, each reproduced
against the base (`ef38148`) self-hosted tools before
fixing, plus fresh probing. Additions only; no new std
units; no push, no app. No Rust/Stage 0 source changed
in this batch — the work is in `selfhost/parser.yev`,
`selfhost/checker.yev`, and `selfhost/compiler.yev`,
with `examples/closure65_a.yev` and
`scripts/check_closure65_a.py`.

## Closed remainders, with evidence

1. **Bound method values in the self-host compiler.**
   Before: `let f = c.get;` drew "unknown field `get`",
   `Counter::of` drew an arity error, generic method
   values were rejected by checker and compiler.
   Now a bound value is a synthetic closure over the
   already-evaluated receiver, so virtual/trait/builtin
   dispatch, async spawn, and ordinary call checking
   are preserved. Covered and output-compared against
   Stage 0: `&Self`, `&mut Self` (mutation visible),
   owning `self: Self` called twice, async owning
   (`f().join()`), generic method under an annotated
   `fn(String) -> String`, builtin List `push`/`len`
   and String `upper`/`slice`, associated function,
   `Option::Some` constructor, builtin `println`/
   `to_string`, generic free function, and plain
   function values. The checker accepts the same
   probes (generic free-function values no longer leak
   the type parameter name into the fn type).
2. **Joint exhaustiveness of nested patterns.**
   Before: `Some(Some(v)) | Some(None) | None` and
   `Some(true) | Some(false) | None` drew false
   non-exhaustive diagnostics in checker and compiler.
   Pattern summaries now keep nested sub-patterns
   (`variant:Name[sub;sub]`, `tuple[...]`,
   `struct[field=sub;...]`) and coverage is decided
   by a pattern-matrix algorithm in both tools:
   Option/Result/enum constructors, Bool, integer/Char
   interval partitions, and joint tuple/struct
   products. Genuinely non-exhaustive nested matches
   are still rejected, and guarded arms never cover.
3. **Generic alias bounds in the self-host compiler.**
   Before: `Sorted<Int>` and `Sorted { v: 3 }` with
   `type Sorted<T: Speak> = Pair<T>` compiled.
   Bounds (inline and `where`, on either side of `=`)
   are now preserved through prescan and checked at
   type application, signature use, struct-literal
   construction, and qualified construction, with the
   Stage 0 diagnostic wording. A latent bug where the
   contextual `where` keyword could not be `expect`ed
   was fixed on the way.
4. **Const traps in blocks/matches/structs.**
   Before: `const A: Int = { let a = 3; a / 0 };`,
   the match-arm and struct-field equivalents passed
   the self-host tools. Both now run a const-evaluation
   environment with pattern binding (tuple/struct/
   variant/range/or/`@` patterns), block lets,
   if/match branch selection, chained consts, list
   indexing, tuple/struct field access, and string/
   Char values. Dead branches are honoured
   (`if a > 2 { a * 2 } else { 1 / 0 }` is accepted);
   a trap is reported only when it certainly happens.
   A fresh bug was found here: `true`/`false` lex as
   keywords, so Bool const conditions were missed.
5. **Sibling/complementary inference.**
   Before: `Option::None == Option::Some(1)`,
   `Result::Ok(1) == Result::Err("bad")`, if/list/
   match siblings, and `if c { [] } else { [1, 2] }`
   were rejected by compiler and checker. Hint-needing
   constructors now carry a placeholder component that
   sibling contexts merge (equality, if branches, list
   elements, match arms); a placeholder surviving to a
   binding is diagnosed, and same-side complementary
   forms (`Result::Ok(1) == Result::Ok(2)`) still
   require annotation, as in Stage 0. Option/Result/
   List/tuple equality — previously rejected outright
   by both self-host tools although Stage 0 supports
   it — is implemented with deep comparison codegen.
6. **Local-fn annotation enforcement.**
   Before: `@must_use fn helper...` inside a block did
   not even parse in the self-host tools. Annotations
   and `async` are now hoisted with the local
   declaration, so `@must_use`, `@deprecated`, and
   `@allow(deprecated)` are enforced exactly as for
   top-level functions, diagnostics name the original
   local function (not the mangled hoisted name),
   sibling and use-before-declaration references
   resolve, plain `async fn` locals work, and an
   annotation before a non-function is the Stage 0
   E205 diagnostic in parser, checker, and compiler.
7. **Slice boundary trap in generated runtime.**
   Before: self-host-compiled `"héllo".slice(0, 2)`
   printed raw bytes `h\xc3` and exited 0. The
   generated `yev_str_slice` now traps on bounds that
   are not UTF-8 character boundaries, out-of-range
   slice bounds and `byte_at` report
   `yev: string index out of bounds` (not the list
   message), all with exit code 101, matching Stage 0.
8. **Derive import hints.** Verified already present
   and now probe-covered in all three tools: struct
   and enum `@derive(Serialize)`/`@derive(Deserialize)`
   without `std/data.yev` are rejected with the import
   hint. Stage 0 reports the unknown `Json`/
   `DataSchema` types with the same hint; the
   self-host tools report one E205 naming the missing
   import instead (wording difference, see remainders).

## Fresh defects found and fixed

- **If/else as a block tail** was treated as a
  statement in all three self-host tools, so
  `{ let x = 3; if x > 2 { x * 2 } else { 0 } }` had
  type `Unit`. A final if/else in a value block is
  now the tail expression; statement forms keep
  Stage 0 semantics.
- **Associated/constructor/builtin/generic function
  values** were missing in the compiler (see 1).
- **Option/Result/List/tuple equality** was rejected
  by checker and compiler (see 5).
- **Alias `where` clause** could not be parsed by the
  compiler's prescan (see 3).
- **Const `true`/`false`** were not evaluated (see 4).
- **Plain `async fn` locals** did not trigger the
  local-function desugar; sibling calls to annotated
  local functions were not renamed (see 6).

## Honest remainders

- This does not make the self-host compiler "the full
  compiler" in every corner; it closes the named
  closure64 remainders on the probes above. Known
  remaining gaps, not claimed closed:
  - Bound values: overloaded method values, trait/dyn/
    class-virtual bound methods, bound methods on
    generic/borrowed/actor receivers, `@must_use`
    enforcement through a bound value, and some
    builtin function values beyond
    `println`/`print`/`eprintln`/`eprint`/`to_string`
    are not probe-covered.
  - Joint exhaustiveness: sealed-class subtree
    patterns keep the previous subclass rule rather
    than full matrix coverage over class fields;
    missing-variant diagnostics for jointly
    incomplete nested matches name the outer variant.
  - Alias bounds: patterns through a generic alias,
    associated functions through a generic alias whose
    return does not unify with the RHS, and the
    diagnostic position for an unknown bound trait
    are not fully covered.
  - Const evaluation: const `?` postfix, if-let, and
    some or-pattern binding restoration cases are not
    modelled; unmodelled forms are left alone rather
    than falsely rejected, matching the Stage 0
    evaluator's contract.
  - Sibling inference covers equality/if/list/match;
    other sibling contexts (call arguments against
    each other, tuple elements, return-position
    merging beyond the expected type) still rely on
    annotation or the expected type.
  - Local-fn diagnostics: unknown-annotation and
    `@derive`-on-function wording differs from Stage 0,
    and diagnostic positions for hoisted locals are
    approximate.
  - Derive hints: one E205 import hint instead of
    Stage 0's per-type E101 hints.
  - A full self-compile fixed-point run (the
    self-host compiler compiling its own source,
    ~15 minutes here) exposed and led to fixes for
    three real bugs during this batch (matrix depth
    under large struct payloads, diverging if/else-if
    function tails, else-if chains without a final
    else), but the final re-run was interrupted by a
    runtime restart and is not claimed as verified.
  - AArch64 emission of the new runtime/equality code
    is not device- or emulator-verified here; the
    example's `emit-asm-aarch64` output is checked
    only for successful emission. No phone/device
    proof is claimed for anything in this batch.
- Earlier remainders outside this track's scope
  (e.g. `@derive(Ord)`/`Hash` trait design, function
  parameter patterns, formatter trailing-comment
  placement) are unchanged.

## Verification

- `scripts/check_closure65_a.py` — PASS (0 failures):
  structural markers; example plain and `--opt` with
  exact output; YIR and x86-64/AArch64 emission;
  formatter round-trip/idempotence; self-host
  parser/checker/compiler built sequentially; ten
  parity probes accepted by Stage 0, parser, and
  checker with Stage 0 vs self-host-compiled stdout
  compared; fourteen negative probes rejected by
  Stage 0, checker, and compiler; three runtime-trap
  probes (slice boundary, slice bounds, `byte_at`
  bounds) exiting 101 with the Stage 0 message.
- `examples/closure65_a.yev` output (plain, `--opt`,
  and self-host-compiled identical): bound-method
  results, joint-match results, sibling/complementary
  results, alias-bound construction, const sum `18`,
  local-fn result `5`.
