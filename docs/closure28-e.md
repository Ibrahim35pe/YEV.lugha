# Closure batch 28 track E — Stage 5 remainders, Stage 0 side

Base `6f6b6e2` (closure batch 27 merged), branch
`closure28-e`, worktree `~/workspace/yev-wt28e`.
Additions only, no new std units, no push. Blocked
tracks untouched (`yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media`). Phone/device proof last.

Scope note: this track excludes self-host content.
`selfhost/` was not touched. The Stage 5 items that
are self-host work stay named blocked below
(`Int128`/`UInt128`/`Float16` in the self-host tools,
compiler `impl List` / std-core subset, and the
self-host faces of the other tails); what closed
here is every Stage 0 defect found by verifying the
batch-26 audit's Stage 5 list (14) in code. Several
listed items were already correct in Stage 0 (their
gap was the self-host face, closed in closure25-c /
closure26-a); those are pinned by checks, not
claimed as new work.

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31, no stage 1–13 fully
closed.** Stage 5 is not claimed closed.

Evidence: `scripts/check_closure28_e.py` — **28/28**,
outside trial `examples/closure28_e.yev`.
Regressions and `cargo test` at the end.

## Remaining before (Stage 5 list, verified in code)

From `docs/closure26-audit.md` Stage 5 (14), with the
Stage 0 verdict for each:

1. `Int128`/`UInt128`/`Float16` in self-host tools —
   self-host content, excluded. Stage 0 defect found
   beside it: negative-float conversion.
2. RAII destructors — Stage 0 ran them except on
   `break`/`continue`, where the drop leaked
   (named in closure26-a).
3. Compiler `impl List` / std-core subset —
   self-host content, excluded. Stage 0 defect
   beside it: grouped import of `std/core.yev`
   failed (item 14).
4. Array length through variables/untyped positions
   plus imported `Array` shadowing — variable and
   untyped mismatches were already E102; indexing an
   `Array` in return position and through `&Array`
   was rejected, `Array` equality was unsupported,
   and a user type named `Array` (local or imported)
   did not parse.
5. Associated-type tails — a wrong concrete argument
   or return type for `T::Item` was accepted
   (garbage/segfault at runtime); `Box<Int>::Item`
   did not parse; generic-owner associated types
   were not substituted (`Item = T` stayed `T`).
6. `dyn Trait` tails — generic traits and
   `Self`-returning methods already worked;
   `dyn` + associated type was E205 even when the
   trait declares a default associated type.
7. Rich-import visibility conservative scan — that
   scan is the self-host face; Stage 0 was already
   exact (unselected name E101, shadowing accepted).
8. Unknown function in a never-instantiated generic
   — Stage 0 already rejected it (E101).
9. Imported syntax error position — Stage 0 already
   named the imported file and line.
10. Lazy-field `@derive(Serialize, Deserialize)` —
    fixed on the Stage 0 side in closure26-a;
    verified still correct.
11. Grouped-plus-plain import assembler crash — the
    plain form worked; with overloaded selected
    names it failed with an empty-candidate overload
    error leaking the mangled name.
12. `@derive(Eq)` nested-list crash — worse:
    `[[1,2],[3]] == [[1,2],[4]]` returned `true`,
    three levels crashed; derive Debug/Clone on
    nested lists were likewise wrong.
13. Self-compiled `tailrec` stack overflow — Stage 0
    codegen side: `tailrec` with a non-scalar
    parameter (String/List) segfaulted at depth,
    `yevc run` skipped tail-call elimination
    entirely (even scalar `tailrec` segfaulted
    under `run` while `build` worked), and `--opt`
    inlining a tailrec body produced invalid YIR.
14. `check_closure_langtools2.py` rich-import failure
    in `std/core.yev` — grouped import failed in
    `impl Clone for List` (`T` had no `clone` bound)
    because the renamed trait was not recognised.

## What closed (Stage 0)

- **RAII drop on break/continue** (`src/yir.rs`):
  loop entries record the scope depth whose locals
  drop on exit (loop-variable scope included, so a
  generator element drops too); labeled break drops
  inner and outer locals innermost-first. Defers
  still run before drops, as on return.
- **Derive Eq/Debug/Clone nested lists**
  (`src/parser.rs`): generated loop variables are
  depth-suffixed (`$i0`/`$i1`, `$ok0`, …). The inner
  block's `$i` had shadowed the outer index in the
  duplicated place expression (`a[$i].len()`), so
  only the first inner list was really compared.
- **Array** (`src/checker.rs`, `src/yir.rs`,
  `src/parser.rs`): indexing works in every position
  including through `&Array`; `==`/`!=` are
  structural for Array/List/Option/Result/Tuple and
  containers of derive-Eq types (new `deep_eq`
  lowering; element types that cannot compare stay
  E102); a bare `Array`/`List`/`Option`/`Result`
  with no `<` is a user type shadowing the builtin
  name, local or imported, while `Array<T, N>` keeps
  the builtin form. Variable/untyped length
  mismatches remain E102 (pinned).
- **Associated types** (`src/checker.rs`,
  `src/yir.rs`, `src/parser.rs`, `src/fmt.rs`,
  `src/main.rs`): `unify` no longer binds a
  `T::Item` placeholder from the argument itself —
  it is determined by `T`'s impl and the argument /
  expected return is checked against the concrete
  type. `Box<Int>::Item` parses (`$assoc_owner`
  encoding, formatter and import renaming handled)
  and resolves with owner arguments substituted
  (`assoc_type_of`, also used by
  `enrich_assoc_subst`, so `first(&mut Box{..})`
  through a generic bound is exact).
- **`dyn` + associated type with a default**
  (`src/checker.rs`): `Self::Item` through `dyn` is
  the trait's default associated type; only an impl
  assigning exactly the default may coerce to the
  trait object (a non-default impl is E102 at the
  coercion). Without a default the method stays
  E205 at the call, as before.
- **Grouped-plus-plain overloaded import**
  (`src/checker.rs`): overload declaration keys are
  keyed by (line, col, name); the grouped and plain
  copies of one declaration share a span, and the
  span-only key made one copy overwrite the other.
- **Grouped `std/core.yev` import**
  (`src/checker.rs`): `impl Clone/Default for
  List/Option/Result/Box<T>` bounds the impl's type
  parameters by the trait even when a rich import
  renamed it (`$scope$<hash>$Clone`, `alias$Clone`);
  the bound is the renamed trait itself.
  `check_closure_langtools2.py` now passes its
  `rich_import` case; the script later fails its
  self-host differential expectation, which is
  stale since closure25-c/26-a taught the self-host
  tools those forms (not this track's scope).
- **`tailrec`** (`src/opt.rs`, `src/yir.rs`):
  tail-call elimination no longer requires scalar
  parameters or a drop-free body — every YIR value
  is one word, and a site only qualifies when `Ret`
  immediately follows the call, so no frame cleanup
  is skipped. Elimination now runs inside
  `yir::lower`, so `run`/trace/build-script paths
  get the constant-stack guarantee too. The
  optimiser no longer inlines a tailrec body.
- **Negative-float wide conversions**
  (`src/yir.rs`): `toInt128(-2.9)` is `-2` and
  `toUInt128(-1.0)` wraps modulo 2^128 (hi word
  sign-extended; same for Float16 sources), instead
  of `18446744073709551614`.

Pinned as already-correct in Stage 0 (checks, no
code change): rich-import visibility exactness and
match-pattern shadowing, unknown function in a
never-instantiated generic (E101), imported syntax
error naming file and line, lazy-field
Serialize/Deserialize, `dyn` generic traits and
`Self`-returning methods, Array variable-length
mismatch E102.

## Remaining after (honest)

Stage 5 named remainders after this track:

- **Blocked by track scope (self-host content, not
  touched):** `Int128`/`UInt128`/`Float16` in the
  self-host tools; compiler `impl List` / std-core
  subset; the self-host faces of RAII/Array/
  associated/`dyn`/rich-visibility/unknown-generic/
  imported-syntax/lazy-serialize parity beyond what
  closure25-c/26-a closed (e.g. self-host `dyn`
  generic traits/methods and `Self` signatures
  E205, drop temporaries, Array untyped positions,
  rich-visibility scoped-shadowing precision,
  compiler imported-syntax exact column).
- **`dyn` + associated type without a trait
  default** stays E205 at the call: the concrete
  associated type is not known through the trait
  object. Generic methods on a trait
  (`fn pick<U>(...)` in a trait) do not parse in
  Stage 0 either; not attempted.
- **Trait inheritance with associated types** has
  no Stage 0 syntax (`trait B: A` is E002); not
  attempted.
- **Float-to-wide beyond `Int` magnitude** still
  saturates through the 64-bit conversion
  (closure26-a's named tail).
- Array/List printing stays E102, consistent with
  every non-scalar type; `println` takes scalars
  and String only.

No stage is closed and no counter moves: 118 std
units, 5 complete in full here, 30 complete except
device proof, chapters 0/31. Blocked, untouched:
`yev.net` runtime UTS #46/DNSSEC, `yev.device`/
`yev.media`. Phone/device proof last.

## Verification

Sequential, `TMPDIR` under `target/`:
`scripts/check_closure28_e.py` **28/28**;
`examples/closure28_e.yev` runs as documented;
regressions `scripts/check_closure24_a.py` **52/52**
and `scripts/check_closure26_e.py` **46/46**;
`check_closure_langtools2.py` passes `rich_import`
and fails later on its stale self-host differential
expectation (above). `cargo test --release`
**148 passed**; `cargo fmt --check` clean;
`cargo clippy --release` 9 warnings, all
pre-existing, none in this track's code. No push.
