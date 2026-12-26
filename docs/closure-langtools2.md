# Closure stage 1 — langtools remainders, track 2

Method: take every remainder named in
`docs/closure-langtools.md` classification (3) for this
track, plus the `gmap_get<String, Any>` heap corruption
found by the text track, probe each one, implement
everything closable here additions-only, and name what
remains honestly. Ibrahim confirmed all items by name;
accuracy first, phone proof last. Worktree branch
`closure4-langtools2` from `e1654d1`; **no push**.

Verification: `scripts/check_closure_langtools2.py` —
**122 checks, all passing** (acceptance programs with
exact stdout, rejections with exact diagnostic codes,
formatter idempotence on every new form, LSP protocol
trials, AArch64 emission + clang assembly, Stage 0 vs
self-host differential, outside-developer trial) — plus
`cargo test` (**84 passed**), `cargo clippy` (0
warnings), `cargo fmt --check`,
`scripts/check_closure_langtools.py` (**99 checks**),
`tests/inheritance/inheritance.py` (**60 checks**),
`scripts/check_closure_collections.py` (**PASS, 259 REF
comparisons**), `scripts/check_closure_text.py`
(**5915 REF comparisons PASS**) and
`scripts/check_closure_core.py` (**241 checks**).

## Implemented in Stage 0

### Deep-clone index/field reads (gmap_get heap corruption)

Root cause: indexing `List<T>` in value context emitted a
shallow `yev_rt_list_get`; after monomorphization
(`V = Any`) reader and map owned the same heap buffers,
so dropping the copy freed buffers the map still owned —
the third repeated `gmap_get<String, Any>` corrupted the
heap and hung. Fix: value-context indexing of a non-Copy
element deep-clones the element (checker-synthesized
`$deep_clone` helpers per concrete struct/enum, recursive
types included); borrowed contexts stay shallow. Reading
a type-parameter field through a borrow
(`fn get(self: &Self) -> T { return self.value; }`) is
now allowed and deep-cloned when concrete. The previous
`E201 cannot move an element out of a list by indexing`
rejection is gone: indexing yields an independent copy.
Regression: 20 repeated `gmap_get<String, Any>` calls
print the kind 20 times, then `done`.

### `@derive` on generic structs, enums and records

Derives synthesize per concrete instance
(`Pair<String>`, `Wrap<Int>`), conditional on the type
arguments. Structs reuse the class derive generation;
enums implement Clone/Eq/Debug/Default plus
Serialize/Deserialize (unit variants encode as the
variant name string, payload variants as a single-key
object — the plain-enum format — with name/version/
schema methods and `DataEncode`/`DataDecode`
registration). Generic `record` merges the implied
Clone/Eq/Debug. Function/borrowed fields are E205.
Two latent defects were fixed on the way: trait-bound
checks now look up the encoded generic owner
(`Pair$Int`), and `call_instantiations` is keyed by
(span, name) so synthesized bodies sharing one span
cannot collide (`data_ok` vs `data_err`).

### Multiple bounds, covariant returns

`T: A + B` in parameter lists and `where` clauses;
repeated `where T: A, T: B` merges. Method and
associated-function lookup on `T` searches every bound
trait; generic-class instantiation checks every bound.
An override may return a subtype of the ancestor's
return type (class layout is a prefix, so this is
sound); containers stay invariant.

### Method overloading, overloaded values

Inherent `impl` methods and associated functions
overload by parameter types (exact match beats upcast,
generic overload is the fallback, ambiguity/no-match is
E102 naming candidates, identical parameter types are
E101). Plain class-body methods overload through the
same path. An overloaded free function can be used as a
value when the expected `fn(...) -> ...` type selects
exactly one overload.

### RAII destructors

`fn drop(self: &mut Self) -> Unit` runs automatically:
own destructor first, subclass before ancestor, then
fields/payload/elements in reverse order, at scope exit,
on move-into-call, and on overwrite (local, field and
static). A type with a destructor (transitively) is
never Copy, so `drop` cannot run twice. Explicit
`value.drop()` is E102.

### Lazy fields, static fields, companion objects

`lazy val: Int = expr` (class and struct) computes on
first access exactly once and caches; every access
returns an owned copy. `static count: Int = 0` is one
shared cell per owner, read/written as `Owner::count`
(plain and compound assignment), initialized once at
program start in declaration order. `companion S { ... }`
groups associated functions and static fields for `S`.
The formatter preserves all three forms idempotently.

### Associated types

`trait Iter { type Item; fn next(...) ->
Option<Self::Item>; }`, `impl Iter for Counter { type
Item = Int; ... }` (defaults allowed), `T::Item` in
generic signatures, `Counter::Item` as a concrete type.
Missing assignment without a default is E102, unknown
or duplicate assignment E101, ambiguous concrete lookup
E102.

### `Array<T, N>` and boxed `dyn Trait`

`Array<Int, 3>` is length-checked at literal
construction (wrong length E102), indexable, iterable,
with `len`/`get`/`contains`/`is_empty`; representation
is the existing list representation with a type-level
length (not an inline stack array). `dyn Shape` boxes
`[value, method fn pointers]`; `List<dyn Shape>` and
`&dyn Shape` dispatch through the vtable. By-value
`self` methods and associated-type returns through
`dyn` are E205 with guidance.

### `Int128` / `UInt128` / `Float16`

Real numeric types: suffixed literals (`42i128`,
`340282366920938463463374607431768211455u128`,
`1.5f16`), checked arithmetic (overflow panics like the
other integer types, including `min * -1` and
`min / -1`), division/modulo (bitwise long division),
comparisons, bitwise ops and shifts, unary minus/not, compound
assignment, conversions (`toInt128`, `toUInt128`,
`toFloat16`, and back), printing and `to_string`.
128-bit values are boxed `[lo, hi]` word pairs lowered
in YIR, so x86-64 and AArch64 share the semantics.
`Float16` is IEEE-754 binary16 bits in the slot;
arithmetic widens to `Float` and rounds back
(round-to-nearest-even, subnormals, inf/NaN).

### Rich imports

`import "lib.yev" as geo;` (references as `geo::name`,
`geo::Type`), grouped imports
`import "core.yev" { any_int, any_kind as kind_of };`
(unselected declarations stay hidden), re-export
`pub import "lib.yev";`, and conditional imports
`import "win.yev" if windows;` / `if !windows` (a
non-matching file is not even read; the condition is
evaluated against the compiler host). Selecting a name
the file does not declare is E101.

### Generic-method explicit type arguments

`s.get::<String>(x)` and inference from the expected
return type (`let xs: List<Int> = s.make();`) both work,
in addition to argument inference.

### Full-UCD `Char` tables

`is_alphabetic` / `is_digit` (category Nd) /
`is_numeric` / `is_alphanumeric` / `is_whitespace` /
`is_uppercase` / `is_lowercase` / `to_uppercase` /
`to_lowercase` / `code_point` now use full Unicode
Character Database tables in `src/ucd.rs`, emitted as
binary-search branching YIR. Tables were generated
from the host Rust `char` UCD properties (alphabetic,
numeric, alphanumeric, whitespace, upper/lower, simple
case mappings) plus Python `unicodedata` 15.0 category
Nd for `is_digit`; regenerate by iterating every scalar
value with those properties and emitting sorted ranges
(the generator shape is described in the `src/ucd.rs`
header). This replaces the major-script subset.

### LSP range formatting and cross-file rename

`textDocument/rangeFormatting` is advertised and
implemented: when formatting keeps the line count, the
edit covers exactly the requested lines; otherwise a
whole-document edit is returned (the selection cannot
be mapped). References, prepareRename and rename cross
files: the declaring file plus open/workspace files
that import it (direct importers), for top-level symbols
and unique members; locals stay in-file. Renaming from
an importer use updates the declaration and every
importer.

## Classification

### (1) Complete here

Everything above, in Stage 0, verified by the check
script: deep-clone reads / gmap fix, generic derive
(struct/enum/record, incl. Serialize/Deserialize),
multiple bounds, covariant returns, method/associated/
class-body overloading, overloaded fn values, RAII
destructors, lazy fields, static fields, companion
objects, associated types, `Array<T,N>`, boxed
`dyn Trait`, `Int128`/`UInt128`/`Float16`, rich
imports, generic-method explicit type arguments and
expected-return inference, full-UCD `Char`, LSP range
formatting and cross-file rename/references.

### (2) Complete except device/external proof

- AArch64 code generation for the new forms: emitted
  and assembled with clang in the check script, but not
  executed — no AArch64 device/emulator here. Phone
  proof is last by Ibrahim's ordering and has not been
  done for this track.
- Conditional imports keyed on the compiler host, not a
  cross-compilation target.

### (3) Remainders closable here, named honestly

- **Self-host parity (largest remainder).** The
  self-host parser/checker/compiler do not implement
  this track's syntax (generic classes/extending
  generics/@derive on extended/`super(...)`/overloading
  from the previous track, and lazy/static/companion,
  associated types, `Array<T,N>`, `dyn`, rich imports,
  `Int128`/`Float16`, multiple bounds, generic-method
  turbofish from this one). Differential result: they
  reject these programs with a clear diagnostic — never
  silently miscompile — and the check script asserts
  exactly that. Full parity (parse, check, and compile
  in `selfhost/*.yev`) remains open.
- Chapter count unchanged: **0 of 31** spec chapters
  complete in the documents' full sense.
- `dyn Trait`: async trait methods, generic traits as
  `dyn`, coercion nested inside Option/Result/tuple/
  field/return positions (only direct expected-`dyn`
  positions coerce), inner-value destructor on box drop
  (box is freed shallowly), `dyn` Eq/Debug/derive.
- `Array<T,N>`: no const-generic `N`, no checked
  conversion from an existing `List<T>`, length checked
  where the expected type reaches the literal.
- Associated types: no `T: Iter<Item = Int>` bound
  constraints; associated types on generic traits are
  untested.
- Rich imports: traits are not renamed under alias/
  grouped imports (checker semantics are keyed by trait
  name; selecting a trait works, aliasing one has no
  renaming effect); alias-reference rewriting does not
  cover every expression form (e.g. struct literal
  `geo::Point { ... }`); a rich import and a plain
  import of the same file create two copies with
  distinct static cells; LSP cross-file rename misses
  `alias::name` references, grouped-alias names and
  re-export chains (direct importers only), and member
  rename uniqueness is judged in the declaring file.
- Static fields: visibility is not enforced on access;
  one shared cell per template owner across generic
  instantiations; no program-exit destructors for
  static values; no synchronization (plain global cell).
- Lazy fields: derive Eq/Debug/Serialize may expose the
  cache state; concurrent first access through a shared
  borrow is not synchronized; reentrant initializer
  access is untested.
- RAII: panic-path destructor semantics, index-overwrite
  destructors, and generic-class destructor chains are
  untested beyond the covered order/nesting/list/move/
  overwrite cases.
- Overloading: virtual overloaded methods / override
  interaction, and named/default/variadic overload
  resolution beyond exact-arity argument matching.
- Numeric: conversions from `Float` to
  128-bit go through `Int` (truncation, range of the
  64-bit conversion); `Float16` literal rendering in
  the formatter goes through the exact f64 value.
- Compiler/tool remainders carried from the previous
  track, untouched here: escape analysis, vectorization,
  LTO/PGO, Profile/Sanitized/Reproducible modes,
  `tailrec` loop conversion for non-scalar parameters,
  formatter line wrapping, debugger wrapping of
  generic/async methods, DWARF/ptrace/attach/core dumps,
  Studio visual designer/debugger/package viewer,
  container covariance (intentionally absent),
  `throws`/`try`/`catch` (language decision: `Result`
  + `?`).
