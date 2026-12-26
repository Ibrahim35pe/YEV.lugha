# Closure batch 10 (track A): self-host tail, stages 1/5

This batch closes the self-host remainders named for
stages 1 and 5 in `docs/closure9-stages.md` that are
closable here: the checker `pkg:`/gradual-typing tail,
imported-body rechecking, and the langtools2 parity tail
that fits the shared desugar. It does not close a spec
chapter or a stage in the documents' full sense; the
honest counters are unchanged (5 libraries complete in
full here, 29+ complete except deferred device proof,
chapters 0/31, 103 std units, no stage fully closed).
Phone/device proof stays last, as ordered. The blocked
`yev.net` runtime UTS #46/DNSSEC and `yev.device`/media
items were not attempted.

## What changed

All changes are in the three self-host sources
(`selfhost/parser.yev`, `selfhost/checker.yev`,
`selfhost/compiler.yev`); no Rust/Stage 0 code changed.
The langtools desugar fragment stays byte-identical in
all three tools (modulo the one documented `pkg:`-leave
branch), enforced by the check script.

### Langtools2 tail via shared desugar (`lt_pass_langtools2`)

- **Rich imports.** `import "x" as geo;` becomes a plain
  import with `geo::name` rewritten to `name`;
  `import "x" { a, b as c };` becomes a plain import with
  `c` renamed to `b` plus a marker const the checker
  validates against the imported declarations (unknown
  selected name is E101, as Stage 0); `pub import`
  becomes a plain import (transitive registration already
  re-exports); `import "x" if [!]cond;` keeps or drops
  the import by host condition (linux/unix/debug hold
  here), unknown conditions are E002 with Stage 0's list.
  A rich-import name colliding with a local declaration
  is a clear E205 subset diagnostic, never a silent
  capture.
- **Static fields** in struct/class/companion become a
  `__yev_static_<Owner>_<name>` const cell. The checker
  treats the cell as a mutable place; the self compiler
  emits a `.bss` cell (inside the GC root scan region),
  loads/stores it, deep-clones heap values on read
  (Stage 0 copy-on-read: `Reg::names.push(..)` does not
  mutate the cell), and calls the generated
  `__yev_static_init_<hash>` in declaration order after
  `yev_init`, before `main`. Initializers may call
  functions. Imported statics resolve through a core
  fallback (`Owner::name` reads) plus an assignment-target
  rewrite, since the importing file's desugar cannot see
  the declaration.
- **Lazy fields** become a hidden
  `__yev_lazy_<name>: List<List<T>>` field (literals gain
  `[[]]`, including inherited and empty-literal owners;
  imported owners get the empty cache from the
  checker/compiler literal cores) plus a property getter
  that computes once and caches. Assignment stays
  read-only (E104), matching Stage 0. The parser now
  parses `get`/`set` properties inside `impl` blocks.
- **Companion objects** become `impl Owner { ... }` with
  static/lazy members handled as above.
- **Multiple trait bounds** (`T: A + B` inline, and
  `where T: A, T: B` merged by the desugar) are parsed
  and checked by all three tools; a concrete type missing
  any bound is rejected naming that bound.
- **Generic-method turbofish** (`s.get::<String>("hi")`,
  `s.make::<String>()`) rewrites to the hoisted generic
  free function with explicit type arguments when the
  declaration is visible; otherwise the turbofish is
  stripped for the later passes/core.
- **Operator overload sets** (`add(&V)` plus `add(Int)`)
  are no longer excluded from method-overload mangling;
  operator/index rewrites pick the candidate whose
  parameter type matches the right-hand side.

### Checker gradual-typing gaps

Stage 0 rejections the checker previously accepted are
now rejected with the same codes: unknown enum variant
(E101), unknown associated name `S::NOPE` (E101),
trait-impl method signature mismatch (E102), a nested
generic call whose type parameter does not declare the
required bound (E102), and field access on a primitive
(E102). Override/abstract diagnostics demangle
`__yev_lt_ovm_...` names in both checker and compiler.
Reference-copy compatibility (`&Int`/`&Bool` used as the
owned scalar) now matches Stage 0, which std bodies
need. False rejections exposed by body rechecking were
also fixed: `impl Clone for List`/`Option`/`Result`
(implicit `T`/`E` in scope, builtin generic owners in
type validation) and associated calls on a type
parameter (`T::default()`, `T::data_encode_name()`).

### Imported-body rechecking and `pkg:`

After checking the main file, the checker collects
transitive imports from the desugared source (so
conditional-dropped imports are excluded and `pkg:`
targets resolve through the package resolver) and
rechecks each imported file's bodies with a fresh
checker, including package entry bodies. A bad imported
body is now rejected even when unused, directly or
transitively. Unresolved `pkg:nonexistent_pkg_xyz` is
rejected E101 by parser, checker and compiler alike,
matching Stage 0. A program importing `std/core.yev`
rechecks cleanly; `std/data.yev` was also verified
manually (slow under contention, so not in the script).

## Verification

`scripts/check_closure10_selfhost.py` builds the three
self-host tools sequentially with Stage 0 and runs
differential cases (byte-identical stdout vs Stage 0,
parser/checker accept; rejects match Stage 0 code in the
checker and message fragment in checker/compiler),
including the langtools2 `LAZY_STATIC_COMPANION` program
whole, rich-import/re-export/conditional trees, imported
static/lazy, a path-dependency package with static/lazy
entry, a bad package entry body, unresolved `pkg:`, and
the std/core import recheck.

- closure10 check: **208 checks PASS**.
- Fixed point: the Stage 0-built self compiler compiles
  `selfhost/compiler.yev` (5m54s under parallel-track
  contention) to 13,268,535 bytes of assembly; the
  linked gen-1 compiler recompiles it in 1m18s to
  byte-identical assembly (`cmp` clean). An earlier
  version re-ran the langtools2 pass every desugar
  iteration and segfaulted on this input under
  token-list copying; the pass now runs until its first
  no-change report and is then skipped, with a cheap
  trigger scan in front of it.
- Regressions: closure9 self-host **273 checks PASS**,
  closure8 **131 checks PASS**, closure7 **146 checks
  PASS**, all re-run after this batch. No Rust changed,
  so `cargo test` was not re-run for this batch.

## Honest remainders

Not closed here, by name:

- Associated types in the self-host tools (generic
  `T::Item` needs real support, not a desugar).
- `Array<T, N>` length checking, boxed `dyn Trait`,
  `Int128`/`UInt128`/`Float16`, RAII destructors
  (`fn drop` stays a clear subset diagnostic).
- Static/lazy fields on generic owners and generic
  companion objects (clear E205 diagnostic).
- Rich-import visibility restriction: a plain import
  brings all names, so using an unselected name, or the
  plain name behind an alias, is still accepted
  (gradual superset). Alias/grouped collisions with a
  local declaration are E205 instead of Stage 0's
  shadowing rules.
- Associated-function turbofish (`Store::empty::<Int>()`)
  is not Stage 0 syntax either; method turbofish only.
- The compiler alone still accepts a nested generic
  bound violation in a never-instantiated template
  (the checker rejects it); template bodies are not
  validated by the compiler core.
- Imported-body error messages carry line:col but no
  imported filename prefix. The parser still accepts an
  imported file with a syntax error that the
  checker/compiler/Stage 0 reject.
- Lazy `@derive(Eq/Debug/Serialize)` may expose the
  hidden cache field. Static-field visibility is not
  enforced (matching the prior Stage 0 limitation note).
- The self compiler's `impl List` subset limit is
  unchanged: importing `std/core.yev` directly is a
  checker/parser accept and a compiler subset
  diagnostic, as before this batch.
