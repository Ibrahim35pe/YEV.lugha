# Closure batch 30, track B — `dyn B` to `dyn A` upcast (Stage 0 side)

Base: `ba89c59` (closure batch 29 merged). Worktree
`~/workspace/yev-wt30b`, branch `closure30-b`.
Stage-0 compiler only (`src/checker.rs`, `src/yir.rs`):
`selfhost/` untouched (blocked track), `yev.net`
UTS #46/DNSSEC and `yev.device`/`yev.media` untouched,
no new std units, additions only. Honest counters
unchanged: 118 std units, 5 libraries complete in full
here, 30 complete except deferred device proof,
chapters 0/31, no stage 1–13 fully closed. No stage
is claimed closed by this track; it closes the
`dyn B` to `dyn A` upcast remainder named in
`docs/closure29-d.md`.

## Remaining before (verified in code and by running)

`trait B: A` existed (closure29-d) and supertrait
methods were callable directly on `dyn B`, but using a
`dyn B` where a `dyn A` was expected was E102 at every
position:

```yev
let b: dyn B = S { n: 10 };
let a: dyn A = b;   // E102: expected dyn A, found dyn B
```

The trait-object box is `[value, method fn ptrs...]`
with `dyn B` laying `B`'s own dispatchable methods out
before its supertraits', so the box cannot simply be
reused as a `dyn A`: slot 1 of a `dyn B` box is `B`'s
first own method, slot 1 of a `dyn A` box is `A`'s
first method. An upcast must rebuild the box.

Two neighbouring defects were verified by running
before fixing:

- `&S` where `&dyn A` was expected was accepted by the
  checker but segfaulted: YIR never boxed the concrete
  value under a reference.
- A class override returning a concrete type where the
  ancestor returned `dyn A` was accepted and segfaulted
  at the caller's dispatch.

## What closed

### The coercion

`dyn B` coerces to `dyn A` exactly when `A` is in
`B`'s supertrait closure (transitive; diamond
inheritance included), at every expected-type position
the existing concrete-to-`dyn` coercion supports, all
of which lower through one place in YIR
(`expr` with an expected type, now `coerce_dyn`):
let/var initializer, assignment (including list-element
and field places), `return` and tail expression,
function/method/closure argument, struct field,
enum payload, `Option::Some`/`Result::Ok` payload,
annotated list element, and annotated tuple element
(the tuple checker now normalizes a coerced element to
the expected element type, as `Option::Some` already
did for its payload; before, even a concrete value in
an annotated `dyn` tuple element was E102).

`dyn B` to `dyn B` identity is unaffected: no new box,
same dispatch. There is no downcast (`dyn A` to
`dyn B` is E102) and no coercion to an unrelated trait
even when the concrete type implements both.
Containers stay invariant: `List<dyn B>` is not a
`List<dyn A>` and `Option<dyn B>` is not an
`Option<dyn A>` (constructing `Option::Some(b)` where
`Option<dyn A>` is expected does coerce the payload,
as it already did for a concrete payload).

Branch least-upper-bound positions work when the
branch types are guessable in YIR (names, calls,
fields, pattern-bound payloads): `if c { dyn_b } else
{ dyn_a }`, the same `match`, and an unannotated
`[dyn_b, dyn_a]` list all store the `dyn B` branch
upcast into `A`'s layout. This also fixes the
pre-existing concrete/`dyn` branch mix, which stored
the concrete value raw under a `dyn` result type.

### Vtable adjustment

YIR `upcast_dyn` allocates a fresh box: slot 0 is the
same concrete value pointer, and each of `A`'s
dispatchable methods, in `A`'s layout order, copies
its function pointer from that method's slot in the
`dyn B` box (looked up by name, so diamond and generic
supertraits need no special case; both layouts are
already deduplicated). The concrete value is shared,
never duplicated, so mutating supertrait methods
through the upcast value mutate the one object, and
`Self` arguments/returns and index `get` through the
upcast value behave as through any `dyn A`. The
source box is abandoned, not freed — the value was
moved (or borrowed, under `&dyn`), matching the
existing conservative allocation style.

References coerce too: `&dyn B`, `&mut dyn B`, and a
`&dyn B`/`&mut dyn B` variable where `&dyn A` (or
`&mut dyn A` from `&mut`) is expected build the
`dyn A` box and pass its pointer; mutation through a
`&mut dyn A` upcast is visible through the original
`dyn B`. `&dyn B` to `&mut dyn A` is rejected. The
pre-existing `&S` to `&dyn A` segfault is fixed by the
same path.

### Generic supertraits

Encoded trait names must match exactly, so arguments
are checked: `dyn IntConv` (where
`trait IntConv: Conv<Int>`) upcasts to `dyn Conv<Int>`
and not to `dyn Conv<String>`; `dyn Wrap<Int>` (where
`trait Wrap<T>: Conv<T>`) upcasts to `dyn Conv<Int>`,
`dyn Wrap<String>` does not.

### Associated-type bindings (explicit rule)

For every associated type visible through the target
`dyn A`, if the target fixes it — explicit binding
first, then a supertrait constraint of `A`, then the
trait default, exactly the `dyn_assoc_type` order from
closure29-d — the source must fix it to exactly that
type by the same mechanism. If the target does not
fix it, the coercion drops the knowledge.
Consequences, all covered by checks:

- `dyn NamedIter` (where
  `trait NamedIter: Iter<Item = Int>`) upcasts to
  `dyn Iter<Item = Int>` and to plain `dyn Iter`
  (whose `next` is then E205, as for any unfixed
  `dyn`), but not to `dyn Iter<Item = String>`.
- `dyn PlainIter` (no constraint) does not upcast to
  `dyn Iter<Item = Int>`: an unfixed source cannot
  prove the impl's `Item`, so it is rejected rather
  than trusted.
- `dyn Iter<Item = Int>` upcasts to plain `dyn Iter`
  and to itself, not to `dyn Iter<Item = String>`;
  plain `dyn Iter` does not upcast to
  `dyn Iter<Item = Int>`.
- With a trait default (`type Item = Int`), plain
  `dyn DefIter` fixes `Item = Int`: a subtrait upcasts
  to it and to `dyn DefIter<Item = Int>`, not to
  `dyn DefIter<Item = String>`, and
  `dyn DefIter<Item = String>` does not upcast to
  plain `dyn DefIter`.
- An associated type only the subtrait declares is
  dropped with the subtrait's own methods:
  `dyn B<Extra = Int>` upcasts to `dyn A`.
- A binding written on the subtrait for an inherited
  associated type (`dyn NamedIter<Item = Int>`) carries
  across to `dyn Iter<Item = Int>`, as does a binding
  on a generic trait (`dyn IntConv<Out = String>` to
  `dyn Conv<Int, Out = String>`).

### Override returns

Covariant override returns do not extend to `dyn`: an
override returning `dyn B` (or a concrete type) where
the ancestor returns `dyn A` is now E102, because
virtual dispatch hands the result to a caller expecting
the ancestor's exact layout with no place to rebuild
the box. Returning the same `dyn A` — including by
upcasting a `dyn B` inside the body — works and
dispatches correctly. This rejects the pre-existing
concrete-return program that segfaulted.

## Remaining after (honest)

- Self-host parity for the upcast remains blocked by
  the track scope — `selfhost/` was not touched.
- A generic parameter value does not coerce to `dyn`
  (`fn f<T: B>(x: T) -> dyn A`): that was already true
  for concrete-to-`dyn` from a bound parameter and is
  unchanged here.
- Branch least-upper-bound upcast needs the branch
  types guessable in YIR; a branch whose type cannot
  be guessed (for example a value produced by a
  construct `guess_ty` does not cover) can still store
  raw under a wider `dyn` result, exactly as the
  concrete/`dyn` mix could before this batch. The
  named positions (let/return/argument/assignment and
  the other expected-type positions above) do not
  depend on guessing.
- Each upcast allocates a new box and abandons the
  source box (leaked, not freed); there is no
  layout-identical shortcut beyond exact identity.
- AArch64 execution was not proven here; the YIR
  lowering is shared and device proof stays last.
- Error messages print an encoded generic trait name
  (`dyn Conv$String`) in a mismatch, as they already
  did before this batch; not changed here.

## Verification

- `scripts/check_closure30_b.py`: 44/44 (positions,
  transitive/chained/diamond upcasts, two impls so
  dispatch provably comes from the source box,
  mutation/`Self`/index through the upcast, `&dyn`
  and `&mut dyn`, generic supertraits right and wrong
  arguments, the associated-type rule in all forms
  above, downcast/unrelated/invariant-container
  rejections, override returns, imported traits,
  formatter round-trip and idempotence). Every run
  check executes supertrait methods through the
  upcast value with per-method, per-impl distinct
  values.
- `examples/closure30_b.yev` runs:
  `a counter, counter, 7, counter, 11, 42, 101,
  counter-iter`.
- Regressions: `check_closure29_d.py` 42/42,
  `check_closure28_e.py` 28/28,
  `check_closure26_e.py` 46/46,
  `check_closure24_a.py` 52/52.
- `cargo test --release` 148 passed, `cargo fmt
  --check` clean, `cargo clippy --release` 9 warnings,
  none in the changed lines (pre-existing set), all
  sequential with `TMPDIR` under `target/`.

Committed locally on `closure30-b`, not pushed.
