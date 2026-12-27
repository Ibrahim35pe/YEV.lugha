# Closure batch 30, track A — bound associated-type constraints (Stage 0 side)

Base: `ba89c59` (closure batch 29 merged). Worktree
`~/workspace/yev-wt30a`, branch `closure30-a`.
Stage-0 compiler only (`src/`): `selfhost/` untouched
(blocked track), `yev.net` UTS #46/DNSSEC and
`yev.device`/`yev.media` untouched, no new std units,
additions only. Honest counters unchanged: 118 std
units, 5 libraries complete in full here, 30 complete
except deferred device proof, chapters 0/31, no stage
1–13 fully closed. No stage is claimed closed.

## Remaining before (from closure29-d, verified in code)

Bound associated-type constraints
(`T: Iter<Item = Int>`) were not implemented; the
parser gave E002 guidance that bindings were only for
`dyn` and supertraits (`src/parser.rs` `parse_trait_use`).
`dyn` bindings and supertrait constraints already
existed (closure29-d) and their mechanisms are reused.

## What closed

`fn f<T: Iter<Item = Int>>(x: T)` and the equivalent
`where T: Iter<Item = Int>` clause. The same parser
path (`parse_type_params` / `parse_where_bounds`) also
covers generic class bounds (`class Holder<T:
Iter<Item = Int>>`), generic trait-method bounds
(`fn pick<U: Iter<Item = Int>>(...)` in a trait, with
the impl declaring the identical bound), and generic
inherent/class method bounds. Bindings may follow
generic trait arguments (`T: Conv<Int, Out = String>`)
and several associated types may be bound at once.

Semantics:

- The bound fixes `T::Item` to the binding type inside
  the body: bound method calls (parameters and return
  type), a declared `T::Item` parameter/return type,
  operator methods, and associated functions through
  the bound (`T::make()`) are all seen at the fixed
  type. The binding type may be a container, tuple,
  `Result`, generic struct, class, or another type
  parameter (`Item = U`).
- At a call site the impl's associated-type assignment
  must match the binding (E102 naming the bound, the
  actual assignment, and the required type). A generic
  impl's assignment substitutes the owner's arguments
  (`Box<Int>::Item = Int`); a subclass uses an ancestor
  class's assignment. Generic class instantiation
  checks the same way.
- A caller type parameter satisfies the bound only when
  its own bound fixes the same associated type to the
  same type — explicitly, or through a supertrait
  constraint (`U: B` where `trait B: Iter<Item = Int>`
  satisfies `T: Iter<Item = Int>`). An unfixed or
  differently fixed parameter is E102 naming both.
- A binding may name an inherited associated type
  (`T: B<Item = Int>` where `B: A` declares `Item`).
  A binding conflicting with a supertrait constraint
  is rejected at the declaration.
- Unknown associated type, duplicate binding in one
  trait use, conflicting bindings across `+`, unknown
  trait, and unknown binding type are E101 at the
  declaration (free functions, class bounds, trait
  methods, generic inherent/class methods). Repeating
  the identical fixing inline and in a `where` clause
  is allowed.
- Formatter preserves bindings (inline, `where`
  canonicalised inline, class, trait method, generic
  trait arguments) and is idempotent. Import renaming
  rewrites the binding type, not the associated-type
  name: plain, names-only renamed, and qualified
  (`b::Iter<Item = b::MyType>`) imports are checked.
- Bindings in an `impl` header or `implements` list
  remain E002, now naming bounds as a supported place.

Implementation notes: the bound string carries the
bindings after the encoded trait use
(`Iter#Item=<type>`, `+`-joined as before); the
binding type uses a self-delimiting length-prefixed
encoding (`ast::encode_bound_type`) because the
`$`-encoding of trait arguments is lossy for
`Result`/tuple/fn types and cannot carry a renamed
name unambiguously. A preserving parse stores the
display form, as for trait uses. One YIR guard was
needed: a bound method named like a builtin
(`x.get()` where `U: Iter<Item = Int>`) on a type
parameter no longer falls into the builtin list/string
dispatch while a generic method's template body
lowers (it panicked); the instantiation dispatches to
the impl with the concrete receiver.

## Remaining after (honest)

- Self-host parity for bound associated-type
  constraints remains blocked by the track scope —
  `selfhost/` was not touched.
- Struct, enum, and actor type parameters still reject
  trait bounds entirely (pre-existing E002: "trait
  bounds on struct type parameters are not supported"),
  so there is no struct bound to attach a binding to;
  that is a separate feature, not this parser path's
  storage. A trait's own type-parameter bound
  (`trait Conv<T: Named>`) is likewise still dropped
  outside the formatter (pre-existing).
- A class that satisfies a trait through `implements`
  without an `impl Trait for Class` associated-type
  assignment has no assignment to match, so a bound
  binding call with it is E102 naming the missing
  assignment — the same limit `dyn` coercion already
  had. `dyn B` to `dyn A` upcast also remains
  unimplemented (closure29-d).
- AArch64 execution was not proven here; the checker
  change is target-independent and device proof stays
  last.
- LSP hover/signature help renders the bound through
  the shared display helper; no deeper LSP work was
  done.

## Verification

- `scripts/check_closure30_a.py`: 47/47 (inline/where
  bounds, call-site
  and caller-parameter matching, supertrait fixing,
  generic trait arguments, several bindings, binding
  types incl. another parameter, declaration E101s,
  class and trait-method bounds, generic methods,
  operator/associated-function paths, formatter
  round-trip and idempotence, plain/renamed/qualified
  imports).
- `examples/closure30_a.yev` runs: `1, 2, 41`.
- Regressions: `check_closure29_d.py` 42/42,
  `check_closure28_e.py` 28/28,
  `check_closure26_e.py` 46/46,
  `check_closure24_a.py` 52/52.
  `check_closure23_c.py` is 32/33 both here and with
  the base binary (qualified enum-variant patterns;
  pre-existing, unrelated).
- `cargo test --release`, `cargo fmt --check`, and
  `cargo clippy --release` run sequentially with
  `TMPDIR` under `target/` (results in the commit
  report; clippy warnings are the pre-existing set).

Committed locally on `closure30-a`, not pushed.
