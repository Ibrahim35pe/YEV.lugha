# Closure batch 20 track E — dyn operators, impl bounds, depth guard

Branch `closure20-e` from `c18a24f`. **No new std
units** (118 before and after, asserted by the check).
Blocked items untouched: `yev.net` runtime UTS #46/
DNSSEC, `yev.device/media`. Local commit only, no push.
Phone/device proof remains last.

Verification: `scripts/check_closure20_e.sh` (sequential,
scratch under `target/closure20-e-tmp`): Stage 0 dyn
cases, self-host differential impl-bound/shapes cases
with byte-identical stdout, self-host parser/checker
accept, the outside-developer example
`examples/closure20_e.yev`, depth-guard exit 101 with
byte-identical message under both compilers, AArch64
dyn asm emit + clang assemble (assemble-only, not
device proof), reject cases, and the fixed point —
gen-1 compiles `selfhost/compiler.yev`, gen-2
recompiles it to byte-identical assembly and
compiles/runs an impl-bound program. Counts and the
fixed-point size are recorded in the commit message.

## Closed remainders

- **Stage 0 operators/index/compound through
  `dyn Trait`** (`src/checker.rs`, `src/yir.rs`): the
  closure19-e named remainder. Binary (including
  bit/shift and ordering), unary (`neg`/`not`/
  `bitnot`), `!=` fallback to `!eq(...)`, index
  `get`/`set`, compound through an index, and compound
  assignment on a dyn place all dispatch to the trait
  object's method, exactly as explicit method calls
  already did. Still refused (checked): equality with
  no `eq` in the trait, wrong index type, index
  assignment with no `set`, and nested `Self`
  (`List<Self>` etc., E205 — only top-level
  `Self`/`&Self`/`&mut Self` has a dyn meaning).
- **Stage 0 dyn `Self` defects found on the way**
  (`src/yir.rs`): a dyn method returning `Self` handed
  back the concrete value as if it were a trait
  object, so the next dispatch segfaulted
  (`a.neg().val()`, `a.add(&b).val()`); `a.eq(&b)`
  compared against the trait-object box itself and
  answered wrong (`false` for equal values); a `Self`
  argument (`take(b)`, `take(V { ... })`) was read as
  the box. The dyn call now unwraps top-level
  `Self`/`&Self`/`&mut Self` arguments to the concrete
  value inside the argument's box (a borrowed concrete
  `&V` passes unchanged) and rewraps a `Self` return
  with the receiver's own vtable slots, so the result
  is a genuine `dyn Trait` of the same concrete type
  (verified across two concrete implementors, `&dyn`
  parameters, dyn returns, `List<dyn Trait>`, and
  String-keyed index get/set/compound moving `Self`).
- **Self-host impl-block bound scopes** (shared lt
  fragment in `selfhost/parser.yev`, `checker.yev`,
  `compiler.yev`, kept byte-identical): the other
  closure19-e named remainder. `lt_bound_scopes` now
  brings a generic owner's parameters and bounds into
  scope for the whole impl body, plus the core-trait
  rule (`T: Clone` inside `impl Clone for Box<T>`,
  likewise `Default`; builtin generic owners
  List/Option/Channel/Task/Generator/Result included),
  mirroring Stage 0's `impl_type_params_for`. Operators
  and index reads on `T` inside such an impl body now
  rewrite instead of falling through to the core
  compiler's plain-operator error.
- **Self-host generic-owner impl signatures**
  (`selfhost/compiler.yev`): an impl method spelling
  its return or a parameter as the generic instance
  over the template's own parameters (`-> Box<T>` in
  `impl Clone for Box`) was rejected as a trait
  signature mismatch where Stage 0 accepts it;
  `validate_impls` now accepts exactly that spelling
  (same template, arguments are the parameters).
- **Self-host call-depth guard**
  (`selfhost/compiler.yev`): the closure17-e named
  parity gap. Every emitted function (plain, closure,
  generator producer/wrapper, actor run loop) now
  enters/exits the same guard Stage 0 emits — atomic
  counter, 60000 limit, `yev: stack overflow (call
  depth limit)` on stderr, exit 101. Before this,
  deep recursion in a self-host-compiled program
  segfaulted (139) where Stage 0 died cleanly (101);
  both now agree byte-for-byte, and deep-but-legal
  recursion (5000), closures and generators stay
  balanced.

## Counter (unchanged, audited not inflated)

(1) complete in full here = **5** (collections, time,
data/json, localization, text). (2) logic complete
except adapter/device = **30 named**. Chapters
complete in the documents' full sense: **0/31**. Std
units: **118**. No stage 1-13 fully closed yet.

## Named remainders

- Self-host `dyn Trait` generally (unknown type in the
  self-host core today); Stage 0 dyn operators above
  have no self-host counterpart yet.
- Self-host unused generic templates are not checked
  (a no-bound operator in a never-instantiated generic
  body is accepted; instantiated bodies reject).
- Compound assignment place base is evaluated for both
  the read and the write in the lt rewrite (pure
  name/field chains in practice; index places use
  temporaries for index and RHS).
- Overload choice among several same-name operator
  methods for compound/index forms uses the
  method-table entry, not argument-type overload
  resolution (closure17-e remainder, unchanged).
