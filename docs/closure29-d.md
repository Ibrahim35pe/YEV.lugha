# Closure batch 29, track D — Stage 5 tails (Stage 0 side)

Base: `a4123da` (closure batch 28 merged). Worktree
`~/workspace/yev-wt29d`, branch `closure29-d`.
Stage-0 compiler only (`src/`): `selfhost/` untouched
(blocked track), `yev.net` UTS #46/DNSSEC and
`yev.device`/`yev.media` untouched, no new std units,
additions only. Honest counters unchanged: 118 std
units, 5 libraries complete in full here, 30 complete
except deferred device proof, chapters 0/31, no stage
1–13 fully closed. Stage 5 is not claimed closed.

## Remaining before (from closure28-e, verified in code)

1. `dyn` + associated type without a trait default:
   calling a method mentioning the associated type was
   E205; there was no way to fix the type.
2. Generic methods in traits did not parse
   (`fn conv<U>(...)` was E002).
3. Trait inheritance with associated types had no
   syntax (`trait B: A` was E002).
4. Float-to-wide beyond `Int` magnitude went through
   the checked 64-bit `Float -> Int` conversion and
   panicked (`toInt128(1.0e30)` — closure28-e said
   "saturates/fails"; verified: it panicked, it did
   not saturate).

All four were closable in Stage 0; none needed a
language-design decision beyond the semantics below,
which are stated explicitly.

## What closed

### 1. Associated-type bindings on `dyn`

`dyn Iter<Item = Int>`, including after generic trait
arguments (`dyn Conv<Int, Out = String>`). An explicit
binding wins over a supertrait constraint, which wins
over the trait default. Only an impl assigning exactly
the fixed associated type coerces. A binding may differ
from the default (an `Item = String` impl coerces to
`dyn Iter<Item = String>` while plain `dyn Iter` keeps
the closure28-e rule). Unknown or duplicate bindings
are E101. Without binding/constraint/default, a method
mentioning the associated type stays E205, now naming
the fix (`dyn Iter<Item = ...>`); other methods still
dispatch.

### 2. Generic methods in traits

`fn pick<U: Named>(...)` parses in trait declarations
(including `where` bounds). The impl must declare the
same number of type parameters with identical bounds;
parameter names may differ. Concrete-receiver calls use
the existing generic-method monomorphisation
(inference from arguments, turbofish, expected
return); bound calls (`T: Conv`, `x.conv(...)`) infer
the same way and record the instantiation for YIR.
Generic methods are not dispatchable through `dyn`:
E205 at the call, the same per-method object-safety
rule as by-value `self`; other `dyn` methods on the
trait remain usable and generic methods get no vtable
slot. Shadowing a trait parameter or duplicating a
parameter is E101; an unknown bound trait is E101.

### 3. Trait inheritance

`trait B: A + C`, supertraits may be generic
(`trait B: Conv<Int>`, `trait C<T>: Conv<T>`) and may
constrain associated types (`trait B: Iter<Item = Int>`).

- Implementing `B` requires implementing every
  supertrait; checked after all impls are registered,
  so source order does not matter (`impl B` before
  `impl A` is allowed). Missing supertrait impl is
  E102 naming both impls.
- A supertrait associated-type constraint must match
  the supertrait impl's assignment (E102 otherwise),
  and fixes the associated type through a bound
  (`T: B` sees `T::Item` as the constrained type) and
  through `dyn B` without a binding.
- `T: B` sees supertrait methods and associated types;
  `T: B` satisfies a requirement `T: A`. `dyn B` sees
  supertrait methods; the vtable is own dispatchable
  methods then supertraits', deduplicated (diamond
  inheritance shares one supertrait).
- Associated types are inherited. Redeclaring an
  inherited associated type or method in the subtrait
  is E101 (method override is not supported — a
  deliberate decision, named below); assigning an
  inherited associated type in the subtrait impl is
  E101 pointing at the supertrait impl; implementing a
  supertrait method in the subtrait impl is E102
  likewise. The same associated type inherited from
  two different declarations is E101 (ambiguous).
  Unknown supertrait is E101; cyclic supertraits E102.
- Class `implements B` where `B: A`: abstract
  deferral must declare the flattened supertrait
  methods too. Generic trait methods cannot be
  satisfied by abstract-class deferral.
- Formatter preserves supertraits, generic trait
  method parameters, and `dyn` bindings; import
  renaming rewrites supertrait names/arguments/
  constraints, trait-method bounds, and `dyn` binding
  types (not the associated-type name).

### 4. Float-to-wide beyond `Int`

Direct exact `Float`/`Float32`/`Float16` to
`Int128`/`UInt128` conversion in YIR, never through
the 64-bit conversion: the f64 is decomposed
(sign/exponent/fraction) and shifted exactly.
Semantics preserved (checked conversions): truncation
toward zero; overflow, NaN, and infinity panic
`conversion overflow`; negative to `UInt128` wraps
modulo 2^128 (closure28-e behavior), now for
magnitudes below 2^128. Exact boundaries verified:
Int128 min from float, 2^127 to Int128 panics, the
largest f64 below 2^128 converts exactly, 2^128 to
UInt128 panics, `-0.9` to UInt128 is 0.

## Remaining after (honest)

- Self-host parity for all new syntax/semantics
  (bindings, generic trait methods, supertraits,
  float-to-wide) remains blocked by the track scope —
  `selfhost/` was not touched.
- Bound associated-type constraints
  (`T: Iter<Item = Int>`) are not implemented; the
  parser gives E002 guidance that bindings are only
  for `dyn` and supertraits.
- `dyn B` to `dyn A` upcast (where `B: A`) is not
  implemented; calling supertrait methods directly on
  `dyn B` is.
- Generic methods are not dispatchable through `dyn`
  (E205) — object safety, by design.
- Trait method override/redeclaration of an inherited
  method is rejected (E101) — by design.
- Generic associated functions: through a bound they
  are E205 with guidance to call on the concrete type;
  concrete generic associated functions remain a
  pre-existing unsupported limit, not new here.
- AArch64 execution was not proven here; the YIR
  lowering is shared and device proof stays last.
- LSP hover/signature help may omit the new syntax;
  no TraitMethod rendering site was found in
  `src/lsp.rs`/`src/tools.rs`, and the scope was not
  expanded silently.

## Verification

- `scripts/check_closure29_d.py`: 42/42 (dyn bindings,
  generic trait methods concrete/bound/dyn, trait
  inheritance incl. diamond/constraint/class
  implements/import, float-to-wide exact values and
  overflow/NaN/inf panics, formatter round-trip and
  idempotence).
- `examples/closure29_d.yev` runs:
  `1, 11, counter, counter, 42, bound,
  1000000000000000019884624838656,
  340282366920938463463374607431768211455`.
- Regressions: `check_closure28_e.py` 28/28,
  `check_closure26_e.py` 46/46,
  `check_closure24_a.py` 52/52.
- `cargo test --release`, `cargo fmt --check`,
  `cargo clippy --release` run sequentially with
  `TMPDIR` under `target/` (results in the commit
  report; clippy warnings are the pre-existing set).

Committed locally on `closure29-d`, not pushed.
