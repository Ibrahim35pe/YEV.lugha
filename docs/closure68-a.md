# Closure 68-a — @derive(Ord/Hash), debugger instrumentation, big-app checking

Track A (compiler/self-host parity). Base `281019c`.
No push, no app sent, no phone APK claim.

## 1. `@derive(Ord)` / `@derive(Hash)` (named remainder, closed)

Base reproduced: `@derive(Ord, Hash, Eq) struct P { x: Int, name: String }`
→ `error[E205]: unknown derive 'Ord'; supported derives are Debug, Eq,
Clone, Default, Serialize, Deserialize` (Stage 0; self-hosted tools
likewise). This was the batch-67 named remainder ("@derive(Ord/Hash)
absent (trait-design)").

Design (same in Stage 0 `src/parser.rs`/`src/checker.rs` and in the
self-hosted meta + lt generation in all three of
`selfhost/parser.yev`, `selfhost/checker.yev`, `selfhost/compiler.yev`):

- `Ord` generates an inherent `fn cmp(self: &Self, other: &Self) -> Int`
  returning -1/0/1, lexicographic in declaration order. Enum variants
  order by declaration, then payload; `None < Some`; `Ok < Err`; lists
  and arrays lexicographic then length; tuples lexicographic;
  `false < true`; Float is a total order (NaN greatest, NaN == NaN for
  `cmp`, -0.0 == +0.0, matching `std/collections` Comparable).
- `Hash` generates an inherent `fn hash(self: &Self) -> Int`: the
  bounded modular mix (modulus 1000000007, seed 17, factor 31 — the
  `std/collections` mix) folded over fields / variant index + payload,
  so Eq-equal values hash equally. Wide integers reduce modulo the
  modulus in their own type first (`toInt` overflow-panics on wide
  values); Float hashes by bits with NaN and ±0.0 canonicalised;
  String hashes its bytes. Hash values are identical between Stage 0
  and the self-hosted compiler (dual-compiler probes print them).
- Names are `cmp`/`hash`, not `compare`/`hash_value`:
  `std/collections` traits `Comparable::compare -> Ordering` (the
  `Ordering` enum lives only in that std unit; core derive generation
  cannot name it) and `Hashable::hash_value` would collide. Existing
  derives are inherent methods too (`eq`, `debug`, `clone`,
  `default`). A user importing `std/collections` bridges to the traits
  in one line each. Derived `Ord` does not enable the `<` operator on
  the type (operators stay primitive-only, as with Eq and `==`).
- Structs, enums, generic instances (conditional on the type
  arguments, like Eq/Clone), and classes. Class cmp/hash order/hash
  the dynamic class name first when the class is in a hierarchy
  (parent or subclass), matching Eq's same-dynamic-class rule; the
  self-hosted generation routes a base class with a subclass through
  the lt path so it gets the same term and dispatch (the meta
  expansion alone would have generated field-only cmp/hash,
  asymmetric against the subclass).
- Lazy cache fields are skipped (derived state, as Serialize skips
  them), so cmp/hash never depend on cache state.
- `fn`/`dyn`/reference fields are E205 with the existing
  derive-unsupported wording. Unknown/duplicate derives stay E205.

Also fixed while probing parity: the self-hosted checker rejected
every non-Copy pattern binding out of a borrowed scrutinee
(`match self { E::A(n, s) => s.len() }` with `self: &Self` → E201
"cannot move `s` out of a borrowed scrutinee"), where Stage 0 binds
by reference. That broke the self-hosted checker on the generated
enum cmp/hash methods and on ordinary user code. Bindings now bind
as `&T` in `selfhost/checker.yev`; moving one into an owned position
still fails the type check. (The self-hosted compiler already
accepted and ran such code correctly.)

## 2. Debugger instrumentation type mismatch (external report, fixed)

Claim: debugger instrumentation type mismatch on the big app «نبض»;
preview draws constants. Coordinator probe: `yevc trace
apps/external/src/main.yev` instrumented, compiled and ran with no type
mismatch (90s timeout = the app loop). So the defect is
construct-specific. Probing `yevc debug <file> --all` (debug mode
adds line snapshots rendering every visible binding; trace does not)
against a wide construct matrix reproduced real defects on the base
in `src/debugger.rs` — the instrumented program failed its own check
("this program cannot be traced (instrumentation does not check)"):

1. **Moved-binding snapshots (E201).** Any heap local moved by an
   earlier statement was still rendered by later line snapshots,
   which borrow it: `var xs = [1,2,3]; let ys = xs; println(ys.len());`
   and a heap match scrutinee (`match e { E::A(n, s) => … }` rendered
   `e` inside the arms) both failed E201. A big app moves heap locals
   constantly; this is the likely «نبض» failure class.
2. **Async local type mismatch (E102).** `let t = work(21);` for
   `async fn work(...) -> Int` was inferred as `Int`, so the snapshot
   rendered `to_string(t)` → ``error[E102]: `to_string` cannot
   convert Task<Int>``. This matches the reported wording exactly.
3. Rendering a handle by value (`debug_render(t)` on a `Task`) moved
   the handle, so a later `t.join()` was use-of-moved.

Fixes in `src/debugger.rs` only (Studio untouched):

- Move tracking over statements/expressions (move vs borrow
  positions; Copy types exempt; owned-self method receivers and
  `Task::join` consume; plain assignment re-initialises). Moved
  bindings render as `<moved>` in snapshots and are not settable.
  Match-arm and loop-body snapshots see scrutinee/iterable/condition
  moves, restored afterwards.
- Async fn calls infer `Task<ret>` for snapshot rendering.
- Snapshot rendering borrows (`debug_render(&value)`), never moves
  a handle.

Verified: the three reproducing programs plus owned-self-consume and
for-each cases run under plain, `debug --all` and `trace --all`
(check script); the wider construct matrix (generics, dyn, closures,
async, actors, generators, wide numerics, Option/Result, enum
payloads, class inheritance/super, variadics, `Array<T,N>`, fn
values, Char/String, tuples, trait defaults, associated types,
derive Ord/Hash, generic class) passes trace/debug.

## 3. "Checker failed on a big app" (external report, not reproduced)

- `yevc check apps/external/src/main.yev` (2579 lines, imports
  `std/mobile_ui.yev` + `std/mobile.yev`, ~16k lines total) and
  `apps/external` (2639 lines) both check ok, ~0.8–0.9s CPU each.
  Wall times of 5–7s seen under parallel load are the 1.5-CPU
  throttling of this VM, not checker work. Import diamonds are
  deduplicated (8-level diamond checks in 0.03s CPU); deep nesting
  gives clean E002 diagnostics (limits 256/512), not stack overflow.
- Scaling probe (synthetic structs+fns): 500→0.05s CPU/24MB,
  2000→0.30s/78MB, 8000→1.77s/293MB maxrss — mildly superlinear CPU
  and high memory (~36KB per decl pair), no blowup at app scale.
- One real superlinear path: nested generic depth
  `wrap(wrap(…))` — depth 50→0.02s, 100→0.14s, 200→1.48s CPU
  (~8–10× per doubling; encoded type-name length grows with depth).
  Depth-200 nesting is not realistic app code; documented as a
  remainder, not fixed here.
- The plausible real failure behind the report is §2: a big app
  under `debug`/`trace` instrumentation failed to check at all.
  That is fixed. No Stage 0 checker false error was reproduced on
  our big apps.
- The self-hosted checker on `apps/external` took 3m57s wall (under
  parallel load) and then failed `error[E101]: List<Int> has no
  method \`resize\`` in `std/gfx.yev` — a real parity defect:
  Stage 0 has `List.resize`, the self-hosted checker rejected it
  and the self-hosted compiler called it an unsupported subset
  method, so the self-hosted tools could not check/compile the big
  apps at all. Both are fixed (`selfhost/checker.yev` method table,
  `selfhost/compiler.yev` codegen + `yev_list_resize` runtime
  helper; negative length clamps to 0, as Stage 0; after the fix
  the self-hosted checker accepts external-app, §Verification). The
  self-hosted checker is still far slower than Stage 0 on app-scale
  input (minutes vs ~1s CPU) — documented, not fixed here.

## 4. Preview draws constants / phone APK (boundary, honest status)

- No preview renderer exists in `src/` (`grep preview src/*.rs` is
  empty; hits are only `std/` camera/video/etc. units and docs).
  Preview is Studio-side; Studio is Ibrahim's and was not touched.
  If preview draws constants, the cause is in Studio's preview
  rendering, not in compiler constant folding/codegen — the same
  programs compile and run with correct values here.
- Nothing in this batch produces or verifies a phone APK. No claim.

## Verification

- `scripts/check_closure68_a.py`: selfhost markers; example
  `examples/closure68_a.yev` plain/`--opt` build+run, emit-yir/asm/
  aarch64, fmt idempotent; self-hosted parser/checker/compiler built
  sequentially; example + 10 parity probes (struct fields, enum
  variants, containers, Float total order, wide numerics, generic
  struct/enum, nested derive, class hierarchy, list resize, empty/unit) with
  Stage 0 stdout == self-host-compiled stdout (hash values included);
  5 negative probes rejected by all four tools with the expected
  code; 5 debugger cases under plain/debug/trace; external-app + external-app
  check. Result: PASS, 0 failures.
- Note: `scripts/check_closure67_a.py` negative cases `derive_ord` /
  `derive_hash` expected E205 and are superseded by this batch.
- `cargo fmt` clean; `cargo clippy --release --all-targets --
  -D warnings` clean; `cargo test --release` 166 passed (one
  existing unit test updated: it used `@derive(Hash)` as its E205
  example, now `@derive(Bogus)`).
- Self-hosted checker on `apps/external/src/main.yev` after the
  `List.resize` fix: ok in 4m5s wall under parallel load (was:
  E101 failure at 3m57s). Still minutes vs Stage 0 ~1s CPU.
- Edited meta/lt derive functions verified byte-identical across
  the three self-hosted tools.
- Self-host fixed point: NOT re-run in this batch (batch-67 gen1
  compile alone took 19m42s under parallel load). The self-hosted
  parser/checker/compiler build with Stage 0 and agree with Stage 0
  on all dual-compiler probes above; byte-identical fixed point
  remains to be re-verified.

## Honest remainders

- fn parameter patterns still E002 (batch-67 remainder, unchanged).
- Self-hosted meta enum Eq/Clone/Debug still restrict payloads to
  primitive types where Stage 0 accepts e.g. String payloads;
  Ord/Hash do not have that restriction. Not relaxed for the older
  derives in this batch (scope/risk).
- Generic enum unit-variant construction (`Maybe::Empty`) with any
  derive present fails in the self-hosted checker/compiler
  (pre-existing: also with `@derive(Eq)` on the base); without a
  derive it works. Parity probes therefore construct `Just` values.
- Debugger move tracking under-marks some consuming positions
  (e.g. moves inside closure bodies are not marked on outer
  bindings); over-marking only hides a value as `<moved>`, and the
  remaining under-marking can still in principle produce an E201
  snapshot on exotic code. The reproduced classes are fixed.
- Nested-generic-depth checker cost (§3) and checker memory at very
  large decl counts.
- Preview constants: Studio-side (§4), not edited.
- No phone APK produced or verified.
