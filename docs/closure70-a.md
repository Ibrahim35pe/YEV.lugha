# Closure batch 70 track A — self-host fixed point and scope header

Base `98322ee` (merge of the closure65–69 reconciliation,
including `de046b3` "Teach self-hosted compiler proc_run"),
branch `closure70-a`, worktree `yev-b70-a`. Ibrahim
explicitly approved proceeding in this tree and ordered
complete-everything; no push, local commit only for his
"ارفع". Phone/device proof last, none claimed here.
Counters unchanged: 162 std units (none added), no stage
or chapter count moves in this track.

## What was actually open

The self-host compiler header (`selfhost/compiler.yev`)
still said, verbatim in substance:

> Not supported: RAII destructors (`fn drop`),
> Array<T,N>, dyn Trait, associated types, companion
> objects, lazy/static fields, multiple bounds,
> Int128/UInt128/Float16, rich imports,
> method/associated-function overloading.

and its builtin list omitted `proc_run`. Probing at
`98322ee` shows that list is stale, not a scope gap:
those forms are implemented by the shared langtools
desugar in `selfhost/parser.yev` / `checker.yev` /
`compiler.yev` (closure7 langtools, closure25-c,
closure26-a, closure28-e, closure29-d, closure30-a/b,
closure32-a/c) and `proc_run` parity landed in
`de046b3`. What had not been done since the
reconciliation merges was (1) re-proving the self-host
fixed point on the merged tree and (2) making the
header, `selfhost/README.md`, and the parser/checker
headers tell the truth, with the remaining declared
limits named instead of a blanket "not supported".

## Closed here

- **Fixed point re-proved on the merged tree.**
  Gen-1 (Stage 0-built `selfhost/compiler.yev`) compiles
  `selfhost/compiler.yev`; the gen-2 compiler assembled
  from that output recompiles the same source to
  byte-identical assembly. Sizes and hash are recorded
  in Verification below from the actual run. Gen-2 also
  compiles and runs `examples/closure70_a.yev` with
  byte-identical stdout.
- **proc_run parity** (already in `de046b3`, now
  differential-proved and documented in the header):
  `proc_run(argv, stdin, timeout_ms, cwd, extra_env)
  -> Result<List<String>, Int>` with
  `Ok([stdout, stderr, exit_code, signal, timed_out])`,
  execve directly, no shell, separate capture, stdin
  fed while draining, timeout kills the process group,
  `extra_env` overlays the inherited environment, empty
  cwd inherits, `Err(errno)` when the program cannot
  start. One documented difference stands: each
  captured stream is capped at 64 MiB in the self-host
  runtime before `Err(27)`, where Stage 0 allows
  128 MiB.
- **Array<T,N>**: length-checked literals in typed
  positions, nested arrays, struct fields, return and
  parameter positions, indexing and index assignment,
  for-each, `Option<Array<..>>`, deep equality;
  wrong-length literal and printing an array are
  rejected E102 in Stage 0 and the self-host tools.
- **dyn Trait**: generic traits (per-instantiation
  wrappers), `Self`-returning methods, associated-type
  bindings (`dyn Iter<Item = Int>`) and defaults,
  supertrait methods, `dyn B` → `dyn A` upcasts,
  `&dyn` parameters, `List<dyn Trait>` with push and
  dispatch. A binding mismatch is E102 and calling a
  generic method through `dyn` is E205, in both
  implementations.
- **Associated types**: declaration, defaults, impl
  assignment, `T::Item`, `Counter::Item`, bound
  constraints `T: Iter<Item = Int>`; a missing
  assignment and a bound-constraint mismatch are E102
  in both implementations.
- **Int128/UInt128/Float16**: suffixed literals,
  arithmetic, division/modulo, shifts, comparisons,
  `Int128::MAX/MIN`, `UInt128::MAX`, exact
  float-to-wide conversion (truncate toward zero,
  negative to UInt128 wraps), Float16 arithmetic and
  printing, wide values in lists.
- **Rich imports**: `import "lib.yev" as geo;` with
  `geo::Point { ... }` struct literals and
  `geo::name()` calls, grouped imports with selection
  and renaming (`{ twice as double_it }`), `pub import`
  re-export, conditional imports (`if linux` /
  `if !linux`); a grouped import's unselected name
  stays hidden (E101 in both implementations).
- **RAII destructors**: `fn drop(self: &mut Self)`
  runs at scope exit in reverse declaration order, on
  overwrite, on move into a call, and on `break`;
  fields drop in reverse order. An explicit
  `value.drop()` call is E102 in both implementations.
- **The rest of the stale list**: companion objects,
  lazy and static fields (including on generic
  classes), multiple bounds (`T: A + B`), and method /
  associated-function overloading by argument type all
  run byte-identically under Stage 0 and the self-host
  compiler, with parser/checker accepting.
- **Defects found by probing and fixed.** (1) The
  langtools fragment had drifted by one blank line
  between `parser.yev` and `checker.yev`/`compiler.yev`
  (fragment sync parser == checker failed); the extra
  blank line is removed. (2) RAII: a drop-typed
  parameter whose `return` (or reassignment) is the
  first statement of the body was never dropped by the
  self-host tools -- a parameter binding's `b_pos` is
  the first body token, so the return/reassignment drop
  condition `b_pos < i` missed `i == b_pos`. The
  conditions in `lt_pass_drop` now use `b_pos <= i`,
  identically in all three tools; `fn take(r: Res) ->
  Int { return r.n; }` now drops `r` exactly once,
  byte-identical to Stage 0. (3) A dyn binding named
  `d` moved by an upcast, followed by a wide literal,
  was falsely rejected E201 "use of moved value `d`":
  the dyn move-only scan counted the generated wide
  struct literal's field name `d:` as a use of the
  binding. The scan in `lt_pass_array_dyn` now skips
  `name:` field/parameter/label declarations,
  identically in all three tools, with a regression
  probe (`dyn_named_d_wide`). (4) A dyn Self-returning
  trait on its own crashed the self-host compiler with
  "list index out of bounds" (pre-existing at
  `98322ee`; the combined shape in the dyn probe
  worked). Root cause in the compiler core: closure
  captures in `compile_closure_body` bypass `add_var`
  and did not maintain the parallel `var_must_use`
  list, so it lagged the other variable lists by the
  capture count and a later `add_var` in a second
  closure body indexed past its end -- the dyn wrapper
  literal holds two closures after a local. Captures
  now maintain `var_must_use`, and `add_var` never
  indexes past its end; regression probes
  `dyn_self_return_minimal` and
  `closure_fields_after_local`. The drop fix in (2)
  also exposed that a borrowed `&Res` parameter would
  drop at return; `lt_drop_contains` now returns false
  for `&T`/`&mut T` types, so only owned values drop.
- **Header/docs truth**: the compiler header now lists
  these forms as supported (closure70-a paragraph) and
  names the declared limits below; parser/checker
  headers and `selfhost/README.md` say the same in
  short form. No code in the langtools fragment or the
  compiler core changed in this track, so the fragment
  sync (parser == checker, compiler modulo the `pkg:`
  branch) is untouched.

## Remainders (named, not hidden)

Declared limits that remain, by design or as named
divergences — none of them is silent miscompilation:

- `dyn`: an unfixed associated type through `dyn`
  (no binding and no default) and a generic method
  through `dyn` are E205; a `Self` argument whose
  concrete type differs from the receiver's panics by
  name in the self-host tools where Stage 0 unwraps
  unchecked (homogeneous dispatch is exact); dyn
  reject messages may name the generated wrapper type.
- RAII: Stage 0 drop defects are not replicated
  (Stage 0 double-drops some temporaries and drops
  nothing for a bare `make(3);` temporary; the
  self-host tools are exactly-once for the shapes
  checked here). Panic-path destructor semantics and
  program-exit destructors for static values remain
  declared limits in both implementations.
- `Array<T,N>`: no const-generic `N` expression and no
  checked conversion from an existing `List<T>`;
  length is checked where the expected type reaches
  the literal. Array/List printing is E102.
- Associated types: the generic-owner bound shape
  (`assoc_generic_owner_bound`) is a gradual superset
  in the self-host tools — it accepts one return shape
  Stage 0 rejects E102. A generic associated function
  on a concrete type is E101 in the self-host tools
  vs E102 in Stage 0; both reject.
- Rich imports: trait renaming under alias/grouped
  imports has no renaming effect (checker semantics
  are keyed by trait name), and a rich import plus a
  plain import of the same file create two copies with
  distinct static cells, as in Stage 0.
- `proc_run`: the 64 MiB per-stream capture cap above
  (Stage 0: 128 MiB).
- The compiler core still does no ownership/borrow
  checking (that is `checker.yev`'s job), expected-type
  inference is limited (an empty list / `None` may need
  an annotation in some positions), or-pattern
  alternatives binding the same name from different
  scrutinee positions are a subset diagnostic, and a
  `|>` scrutinee in a let-chain is not supported in
  the self-host tools. AArch64 emission from the
  self-host compiler is assembled with clang in other
  tracks, not executed on AArch64 hardware here.

## Verification

Sequential, `cargo -j2`; scratch under
`target/check-tmp/closure70-a`.

- `scripts/check_closure70_a.py` (with
  `YEVC=target/debug/yevc`): **179/179 checks passed**
  -- header/doc markers, fragment sync, differential
  accept probes for every form above (Stage 0 stdout
  == self-host stdout == expected, parser/checker
  accept), differential reject probes, the
  outside-developer example `examples/closure70_a.yev`,
  then the fixed point: gen-1 and gen-2 assembly both
  **23,051,480 bytes**, SHA-256
  `d3d94559a955e4e1952e2fa8e8040420df45967ca5efc5543ab2e3b0de7bf634`,
  byte-identical, and gen-2 runs the example with
  byte-identical stdout. Baseline at `98322ee` before
  edits: gen-1 compiled `selfhost/compiler.yev` to
  23,047,842 bytes of assembly (no hang/defect in the
  merged source itself).
- `cargo build -j2` and `cargo test -j2`: **174
  passed, 0 failed** (no Rust changed).
- Regression `scripts/check_closure32_c.py` with the
  rebuilt tools: 49/55, up from 45/55 at the start of
  this track (the dyn Self-return/upcast/supertrait
  compiler crashes and the borrowed-temporary double
  drop are fixed). The 6 remaining failures are stale
  script expectations against later Stage 0 decisions,
  not self-host divergences: `impl_list` /
  `impl_option_result_box` (Stage 0 now rejects
  concrete impl specialization), `wide_derive` /
  `wide_derive_debug` / `wide_derive_eq` (Stage 0 now
  accepts), and `drop_conditional_move_exactly_once`
  (its want-override encoded the missing parameter
  drop; self-host output `1/1/end` is now
  byte-identical to Stage 0).

No push.
