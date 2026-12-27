# Closure batch 32 track C — stage 5 self-host umbrella

Base `9ac2347`, branch `closure32-c`, local commit only (no push).

## What closed

Self-host parser/checker/compiler parity for the stage 5 umbrella
named in `docs/closure30-audit.md`, via a new `lt_pass_stage5`
desugar pass (byte-identical langtools fragment across the three
tools, modulo the existing `pkg:` branch and wave tail) plus
checker-core tolerances for duplicated wide support and generic
pattern bindings:

- **Supertraits**: `trait B: A, C<Item = Int>` stripping + markers;
  cycle/unknown/redeclared-member/missing-impl/constraint
  validation with Stage 0 codes and wording; `class implements`
  expands to supertraits.
- **Generic trait methods**: concrete and bound dispatch,
  impl signature validation, `dyn` dispatch rejects E205;
  generic associated functions reject (E205 through a bound,
  E101 concrete — Stage 0 says E102 there, named below).
- **`dyn Trait`**: associated-type bindings and defaults, generic
  traits, `Self`-returning and `Self`-taking methods (homogeneous
  concrete type), supertrait methods, `dyn B` → `dyn A` upcasts
  (let/argument/return/`&dyn`/`Option<dyn>`), downcast and
  wrong-binding rejects. Clone-trait lowering
  (`YevDynTrait…`) with per-clone method names.
- **Bound associated-type constraints** `T: Iter<Item = Int>`:
  declaration, call-site, generic-class instantiation and
  caller-parameter validation with Stage 0 wording.
- **Builtin generic owners**: `impl Trait for List/Option/Result/
  Channel/Task/Generator` (incl. bare `impl Clone for List`),
  receiver and associated-function call rewriting, bound use,
  and std/core `List`/`Option` Clone through all three tools.
- **Wide types**: `Int128`/`UInt128`/`Float16` in generic,
  derive (reject parity), reflection and multi-import contexts;
  duplicate generated support deduplicated; exact IEEE
  float→wide conversion (truncate toward zero, overflow/NaN/inf
  panic, negative→UInt128 wraps, Int128-min boundary).
- **Array/List**: deep equality (incl. nested/Option/Result),
  printing/`to_string`/f-string rejects E102, untyped and
  complex positions, imported `Array` shadowing.
- **Rich-import visibility**: scoped shadowing ranges (params,
  let/var blocks, for, closures, patterns) instead of a
  file-wide shadow list; imported syntax errors keep exact
  file/line/column.
- **RAII drop**: temporaries in statement/let shapes,
  conditional-move moved-flag exactly-once drops (scope, return,
  break, reassignment), duplicate drop binding E101.

## Verification

- `scripts/check_closure32_c.py`: differential Stage 0 vs
  self-host parser/checker/compiler (29 run cases, 18 rejects,
  2 exactly-once drop cases, std/core clone, examples
  `closure29_d`/`30_a`/`30_b`/`32_c`, fragment sync).
- Regressions: closure25_c 53/53, closure26_a 32/32,
  closure28_e 28/28, closure29_d 42/42, closure30_a 47/47,
  closure30_b 44/44, closure9_selfhost 273 checks.
  (closure25_c array-print fragment updated to Stage 0
  spacing `Array<Int, 2>`; closure26_a array_equality is
  now a differential run case, equality being implemented.)
- Fixed point: gen-1 self-host compiler compiles
  `selfhost/compiler.yev` (17,224,371 bytes asm), gen-2
  recompiles to byte-identical asm (`cmp` clean).

## Honest remainders (named, not hidden)

- Heterogeneous or generic-owner `dyn` Self-argument: self-host
  panics with a named message; Stage 0 layout-puns. Homogeneous
  case is exact.
- Stage 0 drop defects are not replicated: Stage 0 double-drops
  `take(make(5))`/match scrutinee/conditional move and drops
  nothing for bare `make(3);`, if-condition, return-field and
  second temporary in one `println`. Self-host is exactly-once
  for the statement/let/conditional shapes checked here.
- `assoc_generic_owner_bound`: self-host accepts a generic-owner
  associated-type return Stage 0 rejects E102 (superset).
- Generic associated function on a concrete type: self-host
  E101 "`S::make` is not a generic function", Stage 0 E102
  type mismatch. Both reject.
- Dyn reject messages name the generated clone/wrapper type
  (`YevDynYevDynTrait…`) instead of `dyn Iter<Item = Int>`;
  codes match.
- Declared Stage 0 limits remain declared, not implemented:
  unfixed associated type through `dyn` (E205), generic method
  through `dyn` (E205), Array/List printing (E102), trait
  method override (E101), generic associated functions.

Counters unchanged by this track alone: 118 std units, 5
libraries complete in full here, 31 complete except deferred
device proof, chapters 0/31, no stage 1–13 fully closed. The
stage 5 self-host umbrella item is closed as above; stage 5 in
the documents' full sense still has its declared items.
