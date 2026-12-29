# Closure67-a — overloaded-value contexts, fixed-signature variadics, Studio language

Batch 67 track A (compiler/self-host priority), base
`53191db` on branch `closure67-a`. This batch closes the
overloaded-value syntactic-context remainders named in
`docs/closure66-a.md`, each reproduced against the base
self-hosted tools before fixing, plus fresh probing, and
adds the Studio English/Arabic language option Ibrahim
asked for. Additions only; no new std units; host proof
only, no app, no push, no merge. The shared lt desugar
helpers/passes edited here are byte-identical in all
three self-hosted tools (verified by hashing each edited
function across the three files; all 272 `lt_*` functions
match across parser/checker/compiler).

## Closed remainders, with evidence

Before this batch Stage 0 accepted and ran all of the
following; the base self-hosted parser, checker and
compiler rejected them (`needs an expected fn type`,
`unknown name`, or a parse error). They now run with
identical stdout under Stage 0 and under the
self-host-compiled program (probe battery plus
`scripts/check_closure67_a.py`):

1. **Field/index assignment** — `h.f = c.pick;`,
   `fs[0] = c.pick;` (expected type from the field /
   element type).
2. **Overloaded callee** — `apply(pick, 1)` /
   `apply(pick, "hi")` where `apply` itself is
   overloaded on an fn-type parameter, selected by the
   other arguments. Two root causes: `lt_encode_type`
   passed `-` (and `[`, `]`, `:`, `.`, `*`) through, so
   the mangled overload name contained `->` and the core
   parser read it as a declaration arrow
   (`expected (`, found `-`); and `lt_pass_overload` /
   `lt_pass_method_overload` skipped a call's arguments
   after renaming the callee, so an overloaded value
   nested in them was never resolved and the plain name
   was left unknown once the declarations were mangled.
3. **Generic callee** — `apply<T>(f: fn(T) -> T, x: T)`
   called as `apply(pick, 1)` (bound by the other
   argument) and `let g: fn(Int) -> Int = id(pick);`
   (bound by the expected return type). `lt_unify` now
   descends into fn types, tuples, borrows and slices,
   not only `Head<args>`. Generic and overloaded method
   callees work the same way, including the rewritten
   form that passes the receiver as an explicit first
   argument.
4. **Nested/unspaced generics** —
   `List<List<fn(Int) -> Int>> = [[pick]]`,
   `let b:Box<Int>=Box{value:1};`,
   `List<List<fn(Int)->Int>>=[[pick]]`. The annotation
   scan did not count the `>>` token, fused `>=`/`>>=`
   closers were not handled by the lt angle/type/join
   scans, and the compiler's token-level `eat`/`expect_gt`
   did not split `>>=`.
5. **Closure/block contexts** — `|| -> fn(Int) -> Int
   { return pick; }`, an annotated closure tail
   `let g: fn() -> fn(Int) -> Int = || { return pick; };`,
   block tails `{ let x = 1; pick }` (also in match arms
   and if branches), closure-parameter annotations
   (`|f: fn(Int) -> Int| -> Int` called with `pick`), and
   returns inside if/match/while inside a closure. The
   checker also now infers a block-bodied closure's
   return type from its `return` statements when none is
   written (it typed the annotated form `fn() -> Unit`).
6. **Variant payloads** — `Option::Some(pick)` /
   `Result::Ok(pick)` under an annotated expectation, in
   return and argument positions, with owner-parameter
   substitution. Byte scans in `lt_type_args`,
   `lt_parse_fn_type`, `lt_dyn_split_args` and the stage-5
   splitters counted the `>` of a nested fn type's `->`
   as an angle bracket; they are arrow-aware now.
7. **Callable-value callees** — `h.g(pick)` (fn field),
   `gs[0](pick)` (index), `(g)(pick)` (parens).
8. **`super.method` as a value** — `let f = super.speak;`
   Stage 0 rejected it with a misleading "no field"
   E101 and the self-hosted checker accepted it. Both
   now report E102: "`super.speak` cannot be used as a
   value; call it directly as `super.speak(...)` or wrap
   it in a closure" (Stage 0, checker, compiler).
9. **Variadic fixed signatures** — a variadic
   trait/interface method, trait-impl method or actor
   handler. Stage 0 gave a parse error (trait) or a
   nonsense list-element mismatch (actor); the
   self-hosted tools accepted and ran them. All four now
   reject with clean E205 ("the trait signature is
   fixed" / "the mailbox message type is fixed"), matching
   Stage 0's existing trait-impl wording. Supporting
   variadic trait/actor signatures remains a design
   decision (see remainders).
10. **Const/default diagnostics** — `const F: fn(Int) ->
    Int = pick;` and a default parameter
    `fn g(f: fn(Int) -> Int = pick)` now resolve the
    expected type in lt, so the core const/default E102/
    E205 reports instead of a misleading
    needs-expected-type error. Both stay rejected, as in
    Stage 0.
11. **@must_use non-tracking contexts** (closure66-a
    remainder): tuple destructuring and match-arm binding
    of a `@must_use` result stay accepted in Stage 0 and
    all self-hosted tools; now regression-covered.

## Studio language option

Studio (`studio/src/ui.html`, served by `yev-studio`) is
no longer Arabic-only:

- In-page selector in the header: العربية / English.
  The choice persists in `localStorage`
  (`yev-studio-lang`) and is reflected in `?lang=ar|en`,
  which also overrides on load (shareable link).
- Server default: `yev-studio serve --lang en` (or
  `YEV_STUDIO_LANG=en`) renders `<html lang="en"
  dir="ltr">`; Arabic RTL remains the default. An
  unsupported value is refused with a clear error.
  Precedence: `?lang=` > stored selector > server
  default > Arabic.
- Full string tables: 166 keys in each of Arabic and
  English, symmetric (verified), covering static markup
  (`data-i18n` / `-title` / `-aria` / `-placeholder`)
  and every dynamic message (run/check/build/test
  status, diagnostics, build plan, packages, designer,
  prompts, health). Arabic renders RTL, English LTR;
  `document.title`, selector value and persisted choice
  follow the active language.

Verified in `scripts/check_closure67_a.py` both modes
(node fake-DOM simulation of the real `applyLanguage` /
`initialLanguage` over the real `data-i18n` keys:
lang/dir/title/sample text/persistence/URL override),
plus a manual serve probe: `--lang ar` serves
`<html lang="ar" dir="rtl">`, `--lang en` serves
`<html lang="en" dir="ltr">`, `--lang fr` is refused.

## Verification

- `scripts/check_closure67_a.py` — PASS (0 failures).
  Sequential; stale-yevc gate rebuilds
  `target/release/yevc` first if it is missing or older
  than the Rust sources. Covers the example
  (plain/`--opt`, emit-yir/asm/aarch64, fmt idempotent),
  self-hosted parser/checker/compiler built sequentially,
  parity probes with Stage 0 vs self-host-compiled stdout
  compared, negative probes with diagnostic codes, and
  Studio in both language modes.
- `scripts/check_closure66_a.py` — PASS (0 failures),
  re-run as a regression check.
- `scripts/check_closure65_a.py` — PASS (0 failures).
- `scripts/check_deepen8_studio.py` — 126/127 checks;
  the one failure (`rename ambiguous member refused with
  reason`, LSP rename in `src/tools.rs`) is in code this
  batch does not touch and is not caused by these
  changes; recorded here rather than hidden.
- `cargo fmt` clean (root and `studio/`);
  `cargo clippy --release --all-targets -- -D warnings`
  clean at root. Studio clippy has two pre-existing
  `map_identity` errors in `studio/src/designer.rs`
  (untouched by this batch).
- `cargo test --release` — 166 passed, 0 failed.
  Studio `cargo test` — 19 + 3 + 1 passed, 0 failed.
- Fixed point: **byte-identical.** Gen1 (Stage 0-built,
  7.6s) compiled `selfhost/compiler.yev` to asm1 in
  19m42s; gen2 (assembled from asm1) compiled the same
  source to asm2 in 5m41s. asm1 and asm2 are both
  22,453,768 bytes, SHA-256
  `679181d1ae3d91f6a5d616bd2e96f68a1e9457b5dfb0fa1d66b13a200a8a7322`,
  `cmp` clean. Gen2 also compiled
  `examples/closure67_a.yev`; output matches Stage 0.
  No phone/device proof is claimed; AArch64 is
  emission-checked only.

## Honest remainders

- `@derive(Ord)` / `@derive(Hash)` stay rejected E205
  in Stage 0 and all self-hosted tools (supported-list
  wording differs slightly: Stage 0 also lists
  Serialize/Deserialize). There are no core Ord/Hash
  traits to derive (`Comparable`/`Hashable` live in
  std/collections); implementing them is a trait-design
  decision, not a parity fix, so it was not done here.
- Fn parameter patterns (`fn add((a, b): (Int, Int))`)
  stay rejected E002 in Stage 0 and all self-hosted
  tools; same design-decision status.
- Variadic trait/interface/actor signatures are
  rejected, not supported (fixed mailbox/trait
  signature); supporting them is a design decision.
- Overloaded values still need a syntactic expected fn
  type: sibling inference without annotation
  (`let fs = [pick, pick];`, if/match branches with no
  annotation), a discarded statement value, an ambiguous
  overloaded callee, and a generic callee with nothing to
  bind its parameter are rejected E102 in Stage 0 and
  all self-hosted tools (probe-covered parity, not a
  gap). Generic-owner associated values
  (`let f: fn(Int) -> G<Int> = G::of;`) are likewise
  rejected by both.
- Builtin fn values (`abs`, `min`) stay unknown-name
  E101 in both; `pick as fn(Int) -> Int` cast syntax and
  annotated tuple destructuring stay E002 in Stage 0
  (self-host rejects too, wording may differ).
- Studio: the Arabic static markup is the no-JS
  fallback; with `--lang en` the direction/language are
  correct immediately and the strings switch when the
  page script runs. Example program code inside Studio
  is not translated (it is YEV source).
