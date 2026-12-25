# Closure pass — `yev.core` (spec ch20.1)

Method: enumerate every requirement of ch20.1 and the ch20 general
rule, plus the clauses they depend on elsewhere in the documents,
probe the language as it stood, implement what was missing
additions-only, fix the real defects the probing exposed, and run
an outside-developer trial using only the catalogued API.
Verification: `scripts/check_closure_core.py` — **241 checks, all
passing** (catalogue surface, per-function effect/errors/cost
documentation, a 70-value behaviour program, an outside-developer
trial, panic/assert failure paths with exact stderr and exit 101,
and 10 must-not-compile programs) — plus `cargo test` (**81
passed**, including 3 new unit tests for this pass) and the
related checks `check_closure_collections.py`,
`check_closure_data.py`, `check_deepen9_fmt.py`,
`check_deepen8_stdcore.py`, `check_deepen9_stdcore.py` and
`check_inheritance.py`, all passing.

Sources checked in full for core requirements:

- `YEV_Specification_Draft_0_2_AR.pdf` ch20 (general rule) and
  ch20.1 `yev.core` (the 8 catalogued operations below). Ch20
  states its signatures are preliminary and must be pinned down in
  a separate API specification before 1.0, and that every std
  function must state its effect, its errors, its approximate
  cost, and its permission requirements if any — the table below
  and the leading comment of every function in `std/core.yev`
  (96 functions; the check script enforces the comments) are
  that statement for `yev.core`.
- The same document's dependent clauses: ch7.1 special types
  (`Unit`, `Never`, `Any` as a safe type box, `Dynamic` requiring
  a check), ch11.1–11.2 ownership (`Owned` exclusive ownership,
  move semantics, borrowing), ch12.4 (`assert`/`check` are
  internal checks, not input validation; `panic` is the last
  resort for an unrecoverable defect and must produce a
  diagnostic report), ch14.3 reflection (metadata for requested
  types, reducible/disableable in release, must not force all
  metadata into every application), ch14.4 derive.
- `YEV_Mobile_Extensions_Specification_0_1_AR.pdf`: searched in
  full; it contains **no** `yev.core` requirements (no `yev.core`,
  `typeOf`, `TypeInfo`, `clone`, `assert`, `panic`, `identity` or
  `swap` mentions). Its §4.5 reflection rule — limited, safe,
  permitted type/field descriptions only, disableable/reducible
  in production — is honoured by the `TypeInfo` design below.
  ("Dynamic Type" in mobile §5.1 is a UI/theme feature, and
  "Package Identity" is unrelated to core `identity`.)

## Pinned signatures

Ch20 signatures are preliminary; these are the pinning decisions,
also recorded in the header of `std/core.yev`:

- `typeOf(value: Any) -> TypeInfo` — exactly as catalogued
  (by value); `type_of(&value)` is the borrowing form.
- `clone<T: Clone>(value: &T) -> T` — borrows. The catalogued
  by-value form would consume the original in order to copy it,
  which defeats the purpose; the `Clone` trait receiver is
  `&Self`, matching `@derive(Clone)`.
- `drop<T>(value: Owned<T>) -> Unit` — exactly as catalogued;
  `drop_value<T>(value: T)` consumes a plain owned value.
- `assert(condition: Bool, message: String = "") -> Unit` — the
  optional message is a defaulted parameter, so `assert(cond)`
  and `assert(cond, "why")` both work, including when `assert`
  is imported. `assert_opt(cond, Option<String>)` is the literal
  `String?` form.
- `panic(&message) -> Never` — the pre-existing language builtin,
  not redefined: prints `yev panic: <message>` to stderr and
  exits 101. The message is borrowed (`&String`), as everywhere
  in YEV. `Never` is a real type and coerces to any type.
- `identity<T>(value: T) -> T` — exactly as catalogued; a
  non-Copy value is moved through it.
- `swap<T: Clone>(left: &mut Ref<T>, right: &mut Ref<T>) -> Unit`
  — `Ref<T>` is a mutable reference cell (heap struct with a
  public `value`); two names for one cell alias. The catalogued
  `Ref<T>` parameters are pinned as mutable borrows because
  by-value would *move* a `Ref<String>` cell instead of
  referencing it. YEV borrows of scalar values are copies, so
  there is no `swap(&mut x, &mut y)` for plain `Int` variables;
  `swapped(a, b) -> (T, T)` covers that case by value.
- `default<T: Default>() -> T` — exactly as catalogued; the type
  is given by turbofish or inferred from the expected type.

A type with an inherent `clone(self: &Self) -> Self` or
`default() -> Self` — from `@derive(Clone, Default)` or written
manually — satisfies the `Clone`/`Default` bound structurally
(signature shape must match; a same-named wrong-shaped method
does not). `Clone`/`Default` are implemented for `Bool`, `Int`,
`Int8`, `Int16`, `Int32`, `Byte`, `UInt16`, `UInt32`, `UInt64`,
`Float`, `Float32`, `Char`, `String`, `Unit`, `List<T>`,
`Option<T>`, `TypeInfo`, `Any`, `Dynamic`, `Ref<T>` and
`Owned<T>`; `Result<T, E>` implements `Clone` only — neither
`Ok` nor `Err` is a neutral default, so `default::<Result<..>>()`
is a compile error by design. Element bounds are enforced:
`List<P>` is `Clone` only if `P` is, through both the generic
`clone(&xs)` and the direct `xs.clone()`.

`Any` is a safe tagged box for the core value kinds — unit,
`Bool`, `Int`, `Float`, `Char`, `String`, `List<Any>`, and a
string-keyed map of `Any` — built only through the `any_*`
constructors and read only through checked `any_as_*` accessors
returning `Option`. There is no implicit conversion to or from
`Any` and no unchecked cast; an `Int` box is not a `Float`.
`Dynamic` wraps an `Any` and every accessor returns `Option`
(ch7.1: "Dynamic requires a check"). `TypeInfo` is plain data
(name, kind, field/variant counts, Copy-ness); compile-time
reflection (`type_name!(T)`, `field_names!(T)`,
`variant_names!(E)`) feeds it via `type_info_struct` /
`type_info_enum` / `type_info_class`, so no runtime metadata is
forced into a program that does not ask for it (ch14.3, mobile
§4.5).

## Requirement-by-requirement evidence

All functions are permission-free (pure computation, no I/O, no
system access) except `assert`/`assert_opt` on failure and the
`panic` builtin, which write a diagnostic to stderr and exit 101
by design.

| Catalogued | YEV surface | Effect | Errors | Cost | Permissions |
|---|---|---|---|---|---|
| `typeOf` | `typeOf(Any)`, `type_of(&Any)` → `TypeInfo` | Reports the box's kind as plain `TypeInfo` data (`Int`, `String`, `List<Any>`, `Map<String, Any>`, …) with Copy-ness | none (a forged tag reports kind `unknown`) | O(1) | none |
| `clone` | `clone<T: Clone>(&T) -> T`, trait `Clone` | Explicit deep copy: the result is independent of the original at every level (nested lists, options, results, cells, `Any` boxes); `-0.0` and NaN are preserved | none of its own; non-`Clone` types (incl. `List<NonClone>`, direct `.clone()`) are compile errors | O(size of the value) | none |
| `drop` | `drop<T>(Owned<T>)`, `drop_value<T>(T)` | Consumes the owned value / wrapper, releasing ownership explicitly; use after `drop` is compile error E201 | none at runtime | O(1) | none |
| `assert` | `assert(Bool, String = "")`, `assert_opt(Bool, Option<String>)` | Programming assertion (ch12.4): passes silently, or panics with `assertion failed` / `assertion failed: <message>` | failure is a panic, exit 101 — by design, not input validation | O(1) | none (stderr + exit on failure) |
| `panic` | builtin `panic(&String) -> Never` | Terminates an unrecoverable-defect path with the diagnostic `yev panic: <message>` (ch12.4); usable in any type position | always terminates, exit 101 | O(message) | none (stderr + exit) |
| `identity` | `identity<T>(T) -> T` | Returns the value as-is; non-Copy values move, Copy values keep the original usable | none | O(1) | none |
| `swap` | `swap<T: Clone>(&mut Ref<T>, &mut Ref<T>)`, `swapped<T>(T, T) -> (T, T)` | Exchanges two cells' values; aliases see the writes; self-swap through aliases is a no-op; `swap(&mut a, &mut a)` is a borrow error | none of its own | O(clone of `T`); `swapped` O(1) moves | none |
| `default` | `default<T: Default>() -> T`, trait `Default` | Creates the type's neutral value (zero, empty, `None`, derived field-wise default); two calls give independent values | none of its own; non-`Default` types (incl. `Result`) are compile errors | the impl's; O(1) for core types | none |

Beyond the catalogue, `std/core.yev` also provides (not required
by ch20.1, not counted toward closure): the `any_*` /
`dynamic_*` constructor, inspection, equality, deep-clone and
display families, `type_info_*` constructors and comparisons,
and `ref_new`/`ref_value`/`ref_set`/`ref_replace`/`ref_update`,
`owned_new`/`owned_into_inner`/`owned_value`.

## Defects found and fixed in this pass

All fixes are additions-only; existing behaviour is preserved
(the related closure/meta/inheritance checks above still pass).

- **Missing catalogued surface**: there was no `std/core.yev` at
  all — no `Any`, `Dynamic`, `TypeInfo`, `Ref`, `Owned`, `Clone`
  or `Default` types/traits, and none of the catalogued functions
  except the `panic` builtin. Added as `std/core.yev`
  (96 functions, formatter-clean).
- **Compiler panic in generic associated calls**: `T::default()`
  inside a generic function panicked the compiler (YIR
  `unwrap()` on a missing enum variant) whenever `T` was a
  builtin or builtin-generic type (`default::<Int>()`,
  `default::<List<Int>>()`). Substitution now resolves builtin
  and builtin-generic concrete owners, the enum-variant
  fallthrough is total, and each monomorphisation records its
  own concrete owner — a stale-owner cache also made
  `default::<List<Int>>()` followed by `default::<Bool>()`
  return garbage/`true`; both are covered by the check script
  and a unit test.
- **Derived `Clone`/`Default` did not satisfy bounds**:
  `@derive(Clone, Default)` generates inherent methods, so
  derived types failed `T: Clone` / `T: Default`. Inherent
  methods of the exact trait shape now satisfy the bound
  structurally. Generic element bounds were also missing
  (`List<NonClone>` cloned shallowly, silently, via direct
  `xs.clone()`); they are now enforced on every path, and inside
  `impl Clone for List`-style impls each type parameter is
  bounded by the trait being implemented, so deep element
  cloning type-checks without new bounded-impl syntax.
- **Borrowed match bindings rejected**: matching through a
  borrow (`match &option { Some(s) => … }`) errored on any
  non-Copy payload, which also made `Option`/`Result` cloning
  impossible. Non-Copy payloads now bind as `&T` (Copy payloads
  still by value), the arm never drops the borrowed payload, and
  moving it out remains a compile error.
- **Imported default arguments did not resolve**: `assert(cond)`
  failed when `assert` was imported, because defaults were only
  recorded on declarations in source-preserving (formatter)
  mode and same-file expansion cannot see imported declarations.
  Defaults are now recorded in every mode and a merged-program
  pass fills omitted arguments at cross-file call sites.

## Boundaries (named, not hidden)

- `Any` covers the core value kinds only; arbitrary user types
  are not boxed, and there is no implicit conversion either way.
  `Dynamic` extraction is always checked (`Option`), never a
  guess. Runtime type identity for classes remains the existing
  `class_name` / `is_a` / `downcast` surface.
- `clone` borrows and `panic` borrows its message (pinning
  decisions above); `swap` exchanges `Ref<T>` cells — plain
  scalar variables use `swapped`. Assertions are always enabled;
  the language has no release-mode stripping switch, so ch12.4
  assertions cannot be compiled out.
- Reflection is compile-time-fed `TypeInfo` data; there is no
  runtime metadata registry, and none is forced into programs
  that do not ask (ch14.3 / mobile §4.5).
- The compiler support above is Stage 0 (`yevc`); self-host
  compiler parity for these semantics belongs to the self-host
  component and is not claimed here.
- No phone/device proof was run: per Ibrahim's ordering, device
  testing is last.

## Verdict

Classification per Ibrahim's closure method (language itself
first, phone/device testing last):

**(2) Complete except device proof deferred.** Every ch20.1
catalogued operation and the ch20 general rule are implemented
and verified here (`scripts/check_closure_core.py`, 241 checks;
`cargo test`, 81 passed; related checks passing), with the
pinning decisions and boundaries named above. The completion
counter may move for `yev.core` as a catalogue closure on this
machine; on-device proof remains deferred to the final device
pass, as ordered.
