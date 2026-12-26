# Closure batch 7 — self-host parity for langtools syntax

The stage-1 langtools track (`docs/closure-langtools.md`)
named self-host parity as its largest remainder: the
self-host parser/checker/compiler (written in YEV, in
`selfhost/`) rejected generic classes/traits/methods,
`@derive` on extended/generic classes, `super(...)`,
overloading, variadic/named/default method arguments,
operator overloading and the new syntax with clear subset
errors. This batch closes that remainder for the forms
below, additions only, accuracy first.

Verification: `scripts/check_closure7_selfhost.py` —
**146 checks, all passing**. It builds the three self-host
tools with Stage 0 `yevc` (sequentially; memory is tight),
then runs every acceptance program from
`scripts/check_closure_langtools.py` (generic classes,
derive extended, super chain, overload/variadic, syntax
batch, operators/Char, generic trait/method, std types,
outside-developer trial) plus extra cases (super with no
parent `new`, Eq with NaN + covariant clone, generic
record, nested-only generic, `where` class with `static`,
Deserialize-only, operator ordering, extension on a generic
owner) through all three tools differentially: parser and
checker must accept, and the compiler's assembly linked with
`cc -nostdlib -static` must print exactly the Stage 0
stdout. Eight rejection cases (bare generic, bound
violation, `super` not first, impure `pure`, non-tail
`tailrec`, derive on abstract, duplicate overload, variadic
not last) fail in the self-host checker with the same
diagnostic codes (E102/E205/E101/E002) and fragments as
Stage 0. Regressions: `scripts/check_closure_langtools.py`
still **99 checks passing**; `tests/selfhost7/
test_selfhost7.py` **365/365 checks passing** with
`SKIP_FIXED_POINT=1` (its three generic-class/trait/method
cases moved from invalid to valid; the fixed-point leg is
the memory remainder below).

## Design

One shared token-level desugar pass, copied into
`parser.yev`, `checker.yev` and `compiler.yev` (keep the
three copies in sync; the fragment header says so), runs
per file before the existing meta derive/macro/import
expansion and rewrites the langtools surface into the
subset the self-host tools already implement. Parser AST
therefore shows the desugared form for these constructs,
following the existing meta-derive precedent. A conservative
trigger scan (`lt_needs_desugar`) returns files that use no
langtools form byte-identical without running the passes,
so ordinary programs — including the self-host tools' own
sources — are untouched. Anything the desugar cannot
rewrite accurately dies with a clear subset diagnostic
(E102/E205), never silent wrong code. The desugar itself is
written only in the old YEV subset.

Core changes beyond the desugar, in checker and compiler:
covariant return overrides (`Dog::clone() -> Dog` overriding
`Animal::clone() -> Animal`, as Stage 0); a narrow allowance
for generated `__yev_lt_` helpers (Eq field helper parameter
narrowing guarded by the dynamic class-name check in `eq`,
super-construction access to private inherited fields);
compiler generic associated-function inference from the
expected return type and list-literal element inference
against an unbound `List<T>` (this also fixes the
pre-existing `Slice::of([10, 20], …)` self-host failure).

## Parity gained

All of the following now work end-to-end in self-host
parser + checker + compiler, differentially against
Stage 0:

- Generic classes: bounds, `where` bounds, extending a
  concrete instantiation, generic extending generic,
  abstract generic classes with dispatch, nested
  `Box<Box<Int>>`, `List<Box<Int>>`, upcast, `class_name`
  printing `Square<String>`, construction inference from
  expected type (including expected ancestor), field
  values, and associated-function arguments. Generated
  concrete classes are named `YevLtBox__lt_Int__gt_` etc.
  (capitalised, because the self-host parser/checker only
  recognise capitalised type names) and emitted at the
  template site, since the tools resolve names in
  declaration order.
- Generic traits (`Converter<T>`, `impl Converter<Int>`,
  bound `X: Converter<Int>`) and generic methods in `impl`
  and class bodies.
- `@derive(Clone, Eq, Debug, Default, Serialize,
  Deserialize)` on extended and generic classes, including
  visibility/field defaults, flattened inherited fields,
  dynamic Eq (subclass vs ancestor is false, NaN field is
  unequal), covariant clone dispatch, and JSON
  encode/decode through `std/data.yev` (Deserialize-only
  included).
- `super(...)` chaining: associated constructors (private
  parent fields through injected parent getters and a
  generated make function; explicit inherited fields win),
  `&mut Self` reinitialisation, generic parents, chains
  (`Puppy -> Dog -> Animal`), and `super()` default
  inherited initialization when the parent has no `new`.
- Free-function overloading (exact/subtype/generic-fallback
  resolution, expected-return tie-break), variadic
  parameters and spread calls, named/default/variadic
  method and associated-function arguments (including
  inherited methods).
- Operator overloading: `add/sub/mul/div/rem/eq/ne`,
  ordering `lt/le/gt/ge` (full set required, as Stage 0),
  unary `neg`/`not`, index `get`; `!=` falls back to
  `!eq(...)`.
- Syntax: `?T`, `??`, `?.`, `where`, `pure`/`inline`/
  `noinline`/`tailrec`/`static`, `extension` (including
  generic owners), `record` (including generic records),
  `union`, `when`, spread list literals, `guard let`,
  local functions with recursion, Char classification
  methods, and the std `Map`/`Set`/`Range`/`Slice`/
  `Vector`/`StringView`/`Buffer` surface from
  `std/collections.yev`.

## Honest remainders

- Fixed point: the Stage 0-built self-host compiler
  compiling its own 39k-line source exceeds this VM's
  memory (OOM-killed at the 6 GiB limit), so the
  byte-identical fixed point could not be re-proven here.
  Re-prove on a larger-memory machine, or cut the
  arena allocation in expansion/core compile first
  (the allocator never frees; token-text dups are
  retained). Closure batch 7 (stage 5) fixed the two
  failures that masked this: generic classes are a
  differential-valid case now, not a subset rejection,
  and free-function overload resolution is
  whole-program in the self-host compiler (deferred to
  the merged program after import expansion, with
  scope-aware variable-type inference), so the
  `x509_verify_chain_pool` chain/leaf overloads resolve
  from `tls.yev` and `x509.yev` alike; gen-1 now gets
  through expansion and overload resolution and dies
  only on memory (~4.8 GiB RSS, before core compile).
  `check_closure_stage5.py` is therefore 44/45 here,
  the gen-1 fixed point being the one failure. The
  checker/parser still resolve overloads per file, so
  a checker run on a program calling an imported
  overload set dies unknown-name; the compiler
  accepts it, as Stage 0 does.
- Char classification covers the documented major-script
  ranges, not Stage 0's full UCD tables.
- `@derive` on a class whose ancestor is imported (not
  declared in the same file) dies E205; Stage 0 allows it.
  Likewise `super(...)` with a private-field imported
  parent reads fields directly (pub/protected work).
- Struct/enum Serialize/Deserialize derive is not
  generated by the desugar (class derive is); plain
  struct/enum Clone/Eq/Debug/Default still go through the
  existing meta expansion.
- Construction/overload/operator resolution depends on
  token-level type inference: contexts it cannot infer
  (some argument/field/list expected types, unknown-type
  operands) die with a clear diagnostic asking for an
  annotation, or are left for the core tools to reject.
- `pure` enforcement does not know imported functions'
  purity; `tailrec` is enforced for tail position but not
  loop-converted (recursion; 100000 depth verified).
- Safe-navigation chains (`a?.b.c`) are accepted as a
  superset; Stage 0 rejects some of these.
- Already Stage 0 remainders, unchanged: method/
  associated-function overloading, overloaded name as a
  value, generic-method explicit type arguments and
  inference from expected return, `@derive` on generic
  structs in the full Stage 0 sense.

Chapter counts do not change: still **0 of 31** spec
chapters complete in the documents' full sense.
