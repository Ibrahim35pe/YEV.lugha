# Closure batch 66 track A — compiler/self-host parity

Priority per Ibrahim: a full compiler in YEV itself,
with the self-host fixed point re-run in full. This
batch closes the bound-value remainders named in
`docs/closure65-a.md`, each reproduced against the
base (`1009b33`) self-hosted tools before fixing, plus
fresh probing. Additions only; no new std units; host
proof only, no app, no push, no merge. No Rust/Stage 0
source changed in this batch — the work is in
`selfhost/parser.yev`, `selfhost/checker.yev`, and
`selfhost/compiler.yev`, with
`examples/closure66_a.yev` and
`scripts/check_closure66_a.py`. The shared lt desugar
helpers/passes edited here are byte-identical in all
three self-hosted tools (verified by hashing each
edited function across the three files).

## Fixed point

**Byte-identical.** asm1 and asm2 are both
22,293,052 bytes with SHA-256
`1dc9b28b91908302362f7a892bbb25b01ecc8fedd61451f571a2461ea10cc1e0`;
`cmp` reports no difference. Gen1 (built by Stage 0
in 5.3s) compiled `selfhost/compiler.yev` to asm1 in
18m17s wall under concurrent-track contention;
gen2 (assembled from asm1) compiled the same source
to asm2 in 5m21s. Gen2 also compiled
`examples/closure66_a.yev`; the assembled program's
output matches Stage 0 exactly. No defects were
exposed by this re-run, so no source changed after
it.

Procedure, run sequentially on the final
`selfhost/compiler.yev` source with a fresh release
Stage 0 `yevc`: Stage 0 builds `selfhost/compiler.yev`
to gen1; gen1 compiles `selfhost/compiler.yev` to
asm1; `yevc assemble` turns asm1 into gen2; gen2
compiles `selfhost/compiler.yev` to asm2; asm1 and
asm2 are byte-compared (`cmp`, sizes, SHA-256). Gen2
also compiles `examples/closure66_a.yev` as a smoke
test and the assembled program's output is compared
with Stage 0's.

## Closed remainders, with evidence

1. **Overloaded bound method / associated-function /
   free-function values.** Before: `let f: fn(Int) ->
   Int = c.pick;` (and the associated/free forms) were
   rejected by the self-hosted tools even with an
   annotation. Now the shared lt desugar passes
   resolve an overloaded value against the expected
   fn type at the use site and rewrite the written
   name to the existing signature-mangled declaration,
   so the core bound/associated/free value paths —
   including class-virtual dispatch — handle it
   unchanged. Expected-type contexts covered and
   output-compared against Stage 0: annotated binding
   (including a fn-type alias annotation), call
   argument, return position, assignment to a typed
   local, list element, tuple element, struct field,
   if branch, and match arm. Matching is exact, as in
   Stage 0: parameter/return subtyping does not match
   an overload, and a generic free overload does not
   match a concrete fn type. With no expected fn type,
   or no matching overload, all three tools reject
   with Stage 0-style E102 diagnostics ("used as a
   value needs an expected fn type; annotate the
   binding", "no overload of ... matches the expected
   function type ..."). Inherited overloads through a
   subclass, async overloaded bound methods, `&Self`
   parameters, and generic receivers
   (`let b: Box<Int> = ...; let f: fn(Int) -> Int =
   b.pick;`) are covered.
2. **Trait / dyn / class-virtual / generic / borrowed
   bound method values.** Probe-covered for parity
   (these already worked in the base tools; they are
   now regression-covered): trait bound, `dyn Speak`
   bound including a `&mut Self` dyn method whose
   mutation is visible afterwards, class-virtual bound
   through the base type dispatching to the override
   (including the overloaded virtual form),
   generic-receiver bound, borrowed `&C` and `&mut C`
   receiver bounds, and a generic trait-bound receiver
   (`fn bind<T: Speak>(x: &T) -> fn() -> String`).
3. **Actor handler bound values.** Before: the checker
   rejected a `&mut Self` handler bound as a mutating
   method on an immutable value, and the compiler
   rejected actor bounds with a state-confinement
   error, even for getters. Now ask handlers, tell
   handlers (bound type returns `Bool`, as in Stage 0),
   generated handle methods (`stop`, `is_stopped`,
   `mailbox_len`, `mailbox_capacity`), and generic
   actor handlers can be bound and called through the
   value; the capture is the mailbox handle, so no
   mutable handle is needed and tell/ask codegen is
   the direct-call codegen.
4. **`@must_use` through callable values.** Before:
   `let f = c.get; f();` (and the free/associated
   forms) were accepted by checker and compiler. Now
   a discarded call through a bound/free/associated
   value, a rebinding (`let g = f; g();`), a
   parenthesised binding, or an immediate bound call
   (`(c.get)();`) is rejected in both, matching
   Stage 0. Stage 0's non-tracking contexts stay
   accepted and are probe-covered: passing the value
   as a parameter, routing it through a list element,
   a struct field, an if-branch binding, or a closure
   wrap, plus used results and `let _ = f();`.
5. **Variadic callable values.** Before: plain
   variadic free/bound/associated values were accepted
   by all three self-hosted tools. Now they are
   rejected with Stage 0's E102 wording ("variadic
   function/method/associated function ... cannot be
   used as a value yet; wrap it in a closure"), while
   direct variadic calls and closure wraps keep
   working. An overloaded variadic candidate still
   never matches an expected fn type; when it is the
   only candidate for the annotated type the
   diagnostic is the no-overload-match wording rather
   than Stage 0's variadic wording (rejection either
   way; see remainders).
6. **Checker fn-type alias callable.** Before:
   `type F = fn(Int) -> Int; let f: F = inc; f(1)` was
   rejected by the checker ("`f` is not callable (type
   F)") although Stage 0 and the compiler accept it.
   The checker now alias-expands the callee type
   before the fn-type check.

## Fresh defects found and fixed

- **Class hierarchy before an actor broke
  `Name::spawn` in the compiler** (pre-existing in the
  base): with a subclass declared before an actor,
  spawn checked initial fields against inherited class
  field types (`expected String, found Int` for an
  `Int` actor field), because inheritance flattening
  rebuilt only kind-4 field segments and left the
  actor handle's (kind 11) field offset pointing into
  the pre-flatten segment. Flattening now rebuilds
  actor-handle segments too, and generic actor
  template offsets follow. Covered for plain and
  generic actors after a class hierarchy.
- **`@must_use` false positives through collections**
  in the first cut of item 4 (list/field routing
  captured the marker into the container binding) were
  fixed by capturing only direct callable-value
  initializer forms, matching Stage 0.

## Honest remainders

- This does not make the self-host compiler "the full
  compiler" in every corner; it closes the named
  closure65 bound-value remainders on the probes
  above. Known remaining gaps, not claimed closed:
  - Overloaded value resolution is syntactic (lt
    passes): expected-type contexts it does not model
    — for example an overloaded callee whose own
    parameter type is the expected fn type, a generic
    callee's type-parameter expected fn type, or
    deeply nested/complex contexts — still draw the
    needs-expected-fn-type diagnostic where Stage 0
    may accept. Annotating the binding is the
    workaround, as the diagnostic says.
  - An unspaced generic annotation
    (`let b:Box<Int>=Box{...}`) defeats the lt
    tokenizer's type scan (`>=` lexes as one
    operator), so a generic-receiver overloaded bound
    value after it does not resolve; the spaced form
    (`Box<Int> = Box {...}`, the formatter's style)
    works.
  - Associated-function values on a generic owner
    (`let f: fn(Int) -> Box<Int> = Box::of;`) are
    rejected by Stage 0 itself; the self-hosted tools
    also reject, with wording that may differ.
  - Variadic values: trait-method and actor-handler
    variadic declarations are themselves rejected by
    Stage 0 with different diagnostics than the
    self-hosted tools produce (the bound-value
    rejection above covers plain free/method/
    associated forms); an overloaded variadic-only
    match reports no-overload-match instead of the
    variadic wording.
  - `@must_use` tracking matches Stage 0's local
    forms (direct binding, rebinding, immediate call);
    contexts Stage 0 does not track (parameter, field,
    list, closure, if-branch) are intentionally not
    tracked here either. Other routes (tuple
    destructuring, match-arm bindings) are not
    probe-covered.
  - Bound values of builtin functions beyond
    `println`/`print`/`eprintln`/`eprint`/`to_string`
    remain only partially probe-covered.
  - `super.speak` as a bound value is rejected by
    Stage 0 and by the self-hosted tools; wording may
    differ.
  - AArch64 emission is checked only for successful
    emission of the example (`emit-asm-aarch64`), not
    device- or emulator-verified. No phone/device
    proof is claimed for anything in this batch; the
    phone app «تطبيق خارجي» is untouched by this work.
- Earlier remainders outside this track's scope
  (joint-exhaustiveness sealed-class detail, alias
  bounds through patterns, const-evaluation corners,
  sibling-inference contexts, derive-hint wording,
  `@derive(Ord)`/`Hash` trait design, function
  parameter patterns, formatter trailing-comment
  placement) are unchanged.

## Verification

- `scripts/check_closure66_a.py` — PASS (0 failures):
  structural markers; example plain and `--opt` with
  exact output; YIR and x86-64/AArch64 emission;
  formatter round-trip/idempotence; self-host
  parser/checker/compiler built sequentially; the
  example accepted by parser/checker and compiled by
  the self-host compiler with output identical to
  Stage 0; six parity probes (overloaded value
  contexts, trait/dyn/class/generic/borrowed bounds,
  actor bounds after a class hierarchy, `@must_use`
  non-tracking contexts, fn-type alias callable,
  direct variadic calls) accepted by Stage 0, parser,
  and checker with Stage 0 vs self-host-compiled
  stdout compared; seven lt negative probes
  (overloaded values without/with wrong annotation,
  variadic free/method/associated values) rejected by
  Stage 0, parser, checker, and compiler; six
  `@must_use` negative probes rejected by Stage 0,
  checker, and compiler.
- `examples/closure66_a.yev` output (plain, `--opt`,
  and self-host-compiled identical): overloaded bound/
  associated/free values, `@must_use` bound value
  used, trait/dyn/class-virtual bounds, generic
  receiver overload, actor tell/ask/stop bounds.
- Fixed point: see above.
- `scripts/check_closure65_a.py` — PASS (0 failures),
  re-run as a regression check.
- `cargo fmt` clean (no Rust source changed);
  `cargo clippy --release --all-targets -- -D
  warnings` clean; `cargo test --release` — 165
  passed, 0 failed.
- Shared lt helpers/passes edited in this batch are
  byte-identical across parser/checker/compiler
  (per-function SHA-256 comparison).
