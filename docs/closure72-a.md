# Closure batch 72 track A — field/method-receiver temporary drop

Base `7a5cc5d`, work in `~/workspace/yev`, no commit,
no push. This track closes the closure71-a remainder:
field/method-receiver temporaries such as `make(7).n`,
`make(7).get()` and `make(8).n + make(9).n` ran no
destructor in either implementation. They now drop
exactly once. Phone/device proof last, none claimed
here; no `std/`, `studio/` or `apps/` file was touched
by this track.

## Semantics

An owned receiver temporary — a freshly produced value
(call, associated call, struct/list/tuple literal,
method result, field/index extraction from another
temporary, and in Stage 0 also match/if/block/try/
await/binary/unary results) of a destructor-bearing
type — is destroyed as soon as the field value or
method result it produced exists, before the
surrounding expression continues:

- `make(7).n` and `make(7).get()` print the destructor
  (`7`) before the surrounding `println` prints the
  value, in both implementations.
- `make(8).n + make(9).n` destroys `8`, then `9`, then
  the sum is used: left-to-right, each exactly once.
- A field moved out of a temporary is spared:
  `outer().inner` runs the outer destructor and its
  remaining fields at the extraction, and `inner`
  drops under its new owner; `outer().inner.n` then
  also destroys the extracted `inner` after reading
  `n`. The same exclusion applies to a tuple slot.
- Chained results are temporaries too:
  `make(13).again().n` destroys `13` once the reopened
  value exists and `113` once `n` has been read.
- Indexing an owned list temporary clones the element
  (as value-position indexing already did), then
  destroys the list and its original elements:
  `[make(24), make(25)][1].n` destroys `25`, `24`,
  then the clone `25`, before the value prints.
  Builtin methods on such a temporary
  (`[make(1)].len()`) destroy it after the call.
- Owning-`self` receivers are the callee's to drop in
  Stage 0 (unchanged); the self-host desugar, whose
  `self` parameter is not collected for dropping,
  destroys a temporary receiver after the call, so
  `make(12).consume()` is exactly-once in both.
  Borrowed (`&self`/`&mut self`) receivers drop in the
  caller in both.
- Named places are untouched: `o.inner.n`,
  `o.inner.get()` and `a.get()` destroy nothing early;
  the owner's scope-exit drop still accounts for them.
  A named receiver whose method result is a temporary
  (`a.again().n`, `let c = a.again();`, bare
  `a.again();`) now destroys/binds that result in the
  self-host tools as Stage 0 already did, without
  moving `a`.
- Contexts covered in both: statement, `let`/`var`
  initializer, return, `if`/`while` condition (each
  iteration), argument (including nested in another
  receiver call's arguments), binary operand,
  short-circuit operand (only when evaluated), match
  arm value, assignment right-hand side, struct field
  value and list element.

## Implementation

- Stage 0 (`src/yir.rs`): `is_owned_temp_expr`
  classifies a fresh temporary (a field/index read
  only when its own base is one, so `o.inner` stays
  the owner's); `drop_temp_receiver` destroys it at a
  field/property/index extraction, with
  `emit_destructors_skip` sparing a moved-out field
  slot; method calls queue the receiver in
  `pending_temp_drops` keyed by call span and the
  `call` wrapper flushes it after the result exists,
  so a nested call in an argument flushes only its
  own receiver. Registration happens only for
  borrowed-`self` user/generic methods and builtin
  methods on a destructor-bearing temporary; owning,
  async and `dyn` receivers are not queued. A bare
  field/index statement (`outer().inner;`, `xs[0];`)
  also drops its moved/cloned result at statement
  end.
- Self-host (`selfhost/parser.yev`, `checker.yev`,
  `compiler.yev`, identical chain code): `lt_pass_drop`
  first rewrites a postfix chain whose receiver or an
  intermediate result is an owned temporary of a
  destructor-bearing type into a block expression that
  binds each step (`__yev_rt_*`/`__yev_rr_*`, excluded
  from the binding scan), runs the same drop statement
  a named binding would after the consuming step, and
  yields the final value; nested chains rewrite in
  later rounds. The drop statement is now shared with
  binding drops (`lt_drop_stmt_full` delegates to it):
  own destructor, inherited destructors, then
  fields/payload/elements in reverse order, recursively,
  sparing a moved-out field. Inherited destructors and
  drop fields now count for binding collection too, so
  a bound `Child` whose `Base` declares `drop` drops
  in the self-host tools as in Stage 0. A let-bound
  chain result is annotated in the rewrite and the
  binding scan collects it. The compiler header now
  states this instead of the old remainder.
- Outside trial: `examples/closure72_a.yev` (guard /
  session), byte-identical under both.

## Remainders (named, not hidden)

- Self-host shapes whose receiver type cannot be
  resolved from same-file declarations are not
  rewritten (Stage 0 handles them): match/if/block
  expression receivers (`(match .. { .. }).n`,
  `(if c { make(1) } else { make(2) }).n`), operator
  and unary results (`(make(1) + make(2)).n` — Stage 0
  destroys the left operand and the result, the right
  operand is a borrowed argument temporary in both),
  generic-call receivers with unresolved type
  arguments, a method result reached through an
  unresolvable intermediate, and `?`/safe-navigation
  chains. Cross-file drop types are the pre-existing
  self-host limit for every drop form (a destructor
  declared in an imported file does not drop bindings,
  bare temporaries or receiver temporaries in the
  importing file); Stage 0 drops them.
- Async receivers: an owning async receiver drops in
  the spawned task in Stage 0; the self-host tools do
  not drop it (pre-existing). Borrowed async receivers
  are rejected in both.
- `dyn Trait` receivers: the concrete value inside a
  trait object never drops in either implementation,
  bound or temporary (pre-existing).
- Bound method values capture the receiver
  (`let f = make(6).get; f()`): neither implementation
  destroys the captured temporary after the call
  (pre-existing).
- A named owning-`self` receiver (`a.consume()`) drops
  inside the callee in Stage 0 and at scope exit in
  the self-host tools (pre-existing timing difference;
  exactly once in both). A match-scrutinee binding and
  a `let` bound directly from a field/index read
  (`let e = xs[0];`) drop in Stage 0 and not yet in
  the self-host tools (pre-existing inference limit);
  a chain result bound by `let` is fixed here.
- Argument temporaries that are not receivers
  (`take(&make(1))`, a borrowed operator operand)
  still do not drop in either implementation; that is
  the general owned-temporary lifetime pass, of which
  receiver temporaries are now closed. Panic-path and
  program-exit static destructors remain declared
  limits in both, as do the other closure70-a limits.
- External, separate: AArch64 emission is assembled
  in other tracks, not executed on AArch64 hardware
  here; device/phone proof, hosted services and codec
  completeness are other tracks' remainders.

## Verification

Sequential; scratch under `target/check-tmp/closure72-a`.
Cargo was needed for the Stage 0 change:
`cargo build -j2` (44s) and `cargo fmt --all -- --check`
clean; no heavy parallel cargo.

- `scripts/check_closure72_a.py` (with
  `YEVC=target/debug/yevc`): **76/76 checks passed** —
  static markers, chain code identical in all three
  tools, fragment sync, differential field/method,
  moved-field, contexts, named-untouched,
  class-property and inherited probes, the outside
  example byte-identical under Stage 0 and self-host,
  and the fixed point: gen-1 and gen-2 assembly both
  **23,302,326 bytes**, SHA-256
  `8ba71a95b68f088eb790a8a0a5968eccd05e13df22aac652ddb5c2b2eb5aafed`,
  byte-identical, gen-2 runs the example
  byte-identically.
- `cargo test -j2`: **174 passed, 0 failed**.
- Regression: `scripts/check_closure71_a.py`
  (SKIP_FIXED_POINT=1, tools from this batch) **74/74
  checks passed**; its fixed point is superseded by
  the one above on the new tree.

No push.
