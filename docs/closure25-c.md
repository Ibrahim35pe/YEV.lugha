# Closure batch 25 track C — Stage 5 tails

Base: `484f556` (closure batch 24 merged). Worktree
`~/workspace/yev-wt25c`, branch `closure25-c`. Additions
only; no new std units; blocked tracks (`yev.net`
runtime UTS #46/DNSSEC, `yev.device`/`yev.media`)
untouched; no push. Phone/device proof remains last.

Counters are unchanged by this batch: **118 std units,
5 libraries complete in full here, 30 complete except
deferred device proof, chapters 0/31, no stage 1–13
fully closed.** Stage 5 is **not** claimed closed; the
remainders below are named honestly.

## Remaining before

Stage 5 had three named closable-here remainders
(`docs/closure24-stage-audit.md`, decomposed in
`docs/closure10-selfhost.md`):

1. **Self-host langtools parity tail** — associated
   types; `Array<T, N>` length checking; boxed
   `dyn Trait`; `Int128`/`UInt128`/`Float16`; RAII
   destructors; static/lazy fields on generic owners;
   generic companion objects; rich-import visibility
   restriction; lazy derive exposing the hidden cache;
   static visibility not enforced; compiler `impl List`
   / std-core subset. (Associated-function turbofish is
   not Stage 0 syntax.)
2. **Checker gradual-typing gaps** — rich-import
   visibility accepted by checker/compiler; compiler
   alone accepting a nested generic bound violation in
   a never-instantiated template; parser accepting an
   imported file with a syntax error.
3. **Imported-body rechecking** — error messages
   carried line:col but no imported filename prefix;
   parser accepted imported syntax errors.

HTTP/2 0-RTT stays `[declared]` never-sent by design.

## What closed

All in the shared langtools desugar fragment (kept
byte-identical across `selfhost/parser.yev`,
`selfhost/checker.yev`, `selfhost/compiler.yev` modulo
the documented `pkg:` branch and wave 12/13 tail),
plus small core fixes in checker/compiler. Evidence:
`scripts/check_closure25_c.py`, 53/53 differential and
reject checks (Stage 0 vs self-host parser/checker
acceptance, self-host compiler binary stdout
byte-identical; rejects carry the named code/fragment),
and `examples/closure25_c.yev` run identically under
Stage 0 and the self-host compiler.

### Tail 1 — langtools parity

- **Associated types** (`lt_pass_assoc`): trait
  `type Item;` / `type Item = Int;` defaults, impl
  assignments, `Self::Item`, `Owner::Item`, `T::Item`
  in parameter and return position, imported traits
  (extern summary carries markers, placeholder and the
  generated concrete trait `YevAssocTrait<Trait><Owner>`
  whose signatures make wrong impl signatures a trait
  mismatch). Missing associated type is E102,
  assigning an undeclared one is E101, both with Stage
  0 wording, in all three tools.
- **`Array<T, N>`**: rewrites to `List<T>` with literal
  length checking in typed positions (annotated
  binding/field/parameter default, return, call
  arguments positional and named, struct-literal
  fields, assignment), recursing through
  `List<Array<..>>` and `Array<Array<..>, n>`. Bad
  literal length is E102 with Stage 0 wording in all
  three tools; non-literal length is E002 with Stage 0
  wording; direct `println(array)` is E102.
- **Boxed `dyn Trait`** (`lt_pass_dyn`): generated
  wrapper struct `YevDyn<Trait>` whose fields are
  closures capturing the concrete value by reference
  (one bound local, so `&mut Self` methods mutate the
  object the other methods read). Coercion at annotated
  bindings, returns, call arguments, struct fields,
  assignments, `List<dyn Trait>` elements and
  `push`/`insert`; `&dyn Trait` parameters; imported
  traits; heterogeneous lists. A non-implementing
  concrete type is still rejected (E102). Generic
  traits, generic methods and `Self`-mentioning method
  signatures die with a clear E205 subset diagnostic.
  The checker also gained callable fn-field calls
  (`(w.f)(args)`), which the wrapper's method table
  needs and Stage 0 already accepted.
- **Static/lazy on generic owners**: the E205 guard is
  gone. A generic static is one cell per owner shared
  across instantiations, matching Stage 0 (a static
  type mentioning `T` is rejected as unknown type, as
  in Stage 0). A generic lazy field gets the hidden
  cache field plus a generated getter method; access
  rewrites through it, including `self.val` inside
  owner methods and lazy type `T` itself; assignment
  to it is E104 read-only.
- **Derive-Eq operators**: `==`/`!=` on a derive-Eq
  struct/enum was broken generally in the self-host
  tools (only `.eq(&)` worked); the operator pass now
  rewrites to the generated `eq(&other)`.
- **Lazy cache representation**: the hidden cache is
  now `List<T>` with `[]` literal and `.len()`/`[0]`
  getter, matching Stage 0, instead of `List<List<T>>`;
  derive Debug prints it under Stage 0's `$lazy$<name>`
  label. Derive Eq/Debug with a lazy field is now
  byte-identical to Stage 0, including cache-state
  sensitivity. The compiler core's imported-lazy empty
  cache literal was updated to match (`[]`, not `[[]]`).
- **Generic companion objects**: not a parity gap.
  Stage 0 itself rejects `companion Box<T>` and a
  companion for a generic owner (E101 unknown type in
  `impl`); the self-host tools reject with a clear
  E205 subset diagnostic. Acceptance matches.
- **Static visibility**: not a parity gap. Stage 0
  also allows accessing a private static from another
  file, so no work was owed.

### Tail 2 — gradual-typing gaps

- **Rich-import visibility** (`lt_check_rich_visibility`,
  checker/compiler, per file before expansion): an
  unselected grouped name, a plain name behind an
  alias import, a transitive deep name, an unselected
  type and an unselected const are now E101
  `unknown function/type/name` with Stage 0 wording.
  Selected/renamed/aliased names, local shadowing, and
  field/method/named-argument positions with the same
  name stay accepted. Unselected macros were already
  rejected via the meta seed. The parser stays
  syntax-only for this semantic check.
- **Nested generic bound violation**: a generic
  template calling a uniquely declared generic callee
  whose bound the caller's type parameter does not
  declare is now E102 with the checker wording, for
  both inferred and explicit turbofish type arguments,
  in checker and compiler.
- **Parser imported syntax**: the parser now parses
  transitive imports after the entry file and rejects
  an imported syntax error naming that file.

### Tail 3 — imported-body rechecking

- Imported-file error prefix: checker, parser and
  compiler errors inside an imported file now carry
  `<path>: ` before the usual diagnostic, for semantic
  errors in imported bodies (direct and transitive),
  imported syntax errors, and rich-visibility errors.
  Entry-file error format is unchanged. The compiler
  names the file via merged-program file markers
  (`__yev_lt_file_<seq>` consts) scanned back from the
  error position.
- Each imported file's delimiter balance is validated
  during expansion, so an imported file with unbalanced
  `()`/`[]`/`{}` is reported against that file instead
  of at merged-program end of file.

## Remaining after (honest)

Stage 5 still has named remainders; it is not closed.

- **`Int128`/`UInt128`/`Float16`** in the self-host
  tools: Stage 0 accepts literals, arithmetic and
  printing; the self-host lexer rejects the `i128`
  suffix and checker/compiler reject the types as
  unknown. Core numeric/codegen work, not attempted.
- **RAII destructors** (`fn drop`): Stage 0 runs the
  destructor; parser parses it, checker/compiler give
  a clear subset diagnostic. Scope-exit/move/reassign/
  nested/List drop semantics in the compiler core were
  not attempted; there is no silent miscompile.
- **Compiler `impl List` / std-core subset**: unchanged
  from before this batch.
- **Array length through variables/untyped positions**
  is not checked (only literal lengths in typed
  positions); Array equality/printing otherwise keep
  `List` behaviour except the direct `println` guard;
  an imported type named `Array` shadowing the builtin
  is not handled.
- **Associated types**: placeholder compatibility is
  gradual, so a wrong concrete argument type for
  `T::Item` can be accepted by checker/compiler even
  though impl signatures are exact via the generated
  concrete trait. Generic-owner associated types
  (`impl Trait for Box<T>`, `Box<Int>::Item`),
  associated types referencing owner parameters, trait
  inheritance with associated types, and `dyn` +
  associated types are not proven.
- **`dyn Trait`**: the wrapper is copyable where Stage
  0's `dyn` is move-only (gradual superset; mutation is
  shared through the closure capture). Generic traits,
  generic methods and `Self`-mentioning signatures are
  E205. Coercion through untyped positions (e.g. a
  bare `let d = Sq { .. };` later used as `dyn`) is
  not inferred.
- **Rich-import visibility** is a conservative scan:
  some shadowing shapes (closure parameters, exotic
  match patterns) are approximated to avoid false
  positives, so a reference in such a shape can still
  slip through.
- **Compiler unknown function in a never-instantiated
  generic template** is still accepted by the compiler
  alone (the checker rejects it; the nested-bound shape
  now rejects in both). The per-file pass cannot
  distinguish imported callees safely.
- **Compiler imported syntax errors** with balanced
  delimiters still report at the merged-program
  position; unbalanced delimiters and all
  parser/checker imported syntax errors name the file.
- **Lazy serialize**: Stage 0 itself is broken for
  `@derive(Serialize, Deserialize)` with a lazy field
  (``S` has no field `$lazy$v` ``); the self-host
  serialize generation may expose the `__yev_lazy_*`
  cache name instead. Not chased; Stage 0 defect below.

## Stage 0 defects found while probing (not fixed here)

- Grouped plus plain import of the same file crashes
  the Stage 0 assembler with duplicate label
  `_YEVchosen_x24_ov2`.
- `@derive(Eq)` with an explicit `List<List<Int>>`
  field checks but crashes at runtime (exit 101, list
  index out of bounds). The self-host tools implement
  nested-list Eq correctly; that is an improvement,
  not a parity break.
- `@derive(Serialize, Deserialize)` with a lazy field
  errors on the `$lazy$v` cache field (above).
- `closure7` `syntax_batch`: the self-compiled binary
  stack-overflows in `tailrec count(100000)`; identical
  at base `484f556` (asm differs only in string labels),
  so pre-existing, not a regression from this batch.
- `scripts/check_closure_langtools2.py` fails at
  `rich_import build` in `std/core.yev` (type parameter
  `clone`/`T::default` bounds) identically at base.

## Verification

Sequential, memory-aware; tools rebuilt with Stage 0
into `target/wt25c/` after each batch of edits.

- `python3 scripts/check_closure25_c.py` — 53/53.
- `examples/closure25_c.yev` — Stage 0 and self-host
  compiler stdout identical; parser/checker accept.
- `scripts/check_closure10_selfhost.py` — PASS, 208
  checks (caught the imported-lazy empty-cache literal,
  fixed in the compiler core).
- `scripts/check_closure8_selfhost.py` — PASS, 131
  checks; `scripts/check_closure9_selfhost.py` — PASS,
  273 checks (both initially failed on a compiler-core
  `bound_satisfied` index into `tr_name[-1]` for
  inherent impls introduced with associated types;
  guarded and re-run green).
- `scripts/check_closure7_selfhost.py` — fails only
  `syntax_batch`, identically at base (above).
- `scripts/check_closure18_selfhost.py` — PASS, 46
  checks including the byte-identical self-host fixed
  point (gen-1 compiles `selfhost/compiler.yev`, gen-2
  recompiles it to identical assembly and runs).
- `scripts/check_closure_langtools2.py` — fails
  identically at base (above).
- Fragment sync: parser/checker/compiler langtools
  fragment identical modulo the documented branches
  (also covered by closure9 `fragment_sync`).
- `cargo fmt --check` — clean (no Rust changed).

No push. Commit on `closure25-c` only.
