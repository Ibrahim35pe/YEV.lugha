# `std/core.yev`

YEV standard library: yev.core (written in YEV, spec 20.1).

The catalogue (spec Draft 0.2, ch20.1) is eight operations:
typeOf(value: Any) -> TypeInfo
clone<T>(value: T) -> T          (deep-copyable types)
drop<T>(value: Owned<T>) -> Unit
assert(condition: Bool, message: String?) -> Unit
panic(message: String) -> Never  (language builtin, below)
identity<T>(value: T) -> T
swap<T>(left: Ref<T>, right: Ref<T>) -> Unit
default<T: Default>() -> T
Chapter 20 states its signatures are preliminary and must be
pinned down before 1.0; this file is that pinning for 20.1,
in the language as it exists (see docs/closure-core.md for
the requirement-by-requirement evidence):

* `panic` is a compiler builtin, not redefined here:
`panic(&message) -> Never` prints `yev panic: <message>`
to stderr and exits 101 (spec 12.4: last resort for an
unrecoverable programming defect, with a diagnostic).
The message is borrowed (`&String`), as everywhere in
YEV; `Never` is a real type and coerces to any type.
* `clone` borrows: `clone<T: Clone>(value: &T) -> T`.
The catalogued by-value form would consume the original
to copy it, which defeats the purpose; the receiver of
the `Clone` trait method is likewise `&Self`, matching
`@derive(Clone)`. A type with an inherent
`clone(self: &Self) -> Self` (derived or manual)
satisfies the `Clone` bound structurally.
* `assert`'s optional message is a defaulted parameter:
`assert(cond)` and `assert(cond, "why")` both work.
`assert_opt(cond, Option<String>)` is the literal
`String?` form. Assertions are always enabled; there is
no release-mode stripping switch in the language.
* `Ref<T>` is a mutable reference cell (a heap struct
with a public `value` field): two names for one cell
alias, and `swap(&mut left, &mut right)` exchanges
the cells' values (the catalogued `Ref<T>` parameters
pinned as mutable borrows: by-value would move a
`Ref<String>` cell instead of referencing it).
Swapping a cell with itself through two aliases is a
no-op; `swap(&mut a, &mut a)` is a borrow error. YEV
borrows of scalar values are copies, so there is no
`swap(&mut x, &mut y)` for plain `Int` variables;
`swapped(a, b) -> (T, T)` covers that case by value.
`swap` needs `T: Clone` (values are cloned through the
cells; the replaced values are dropped by assignment
semantics of the field store -- in this runtime the old
heap value is leaked, never double-freed).
* `Owned<T>` is an exclusive-ownership wrapper cell;
`drop` consumes it, and use after `drop` is a compile
error (E201), as is use after any move. `drop_value`
consumes a plain owned value the same way.
* `Any` is a safe tagged box (spec 7.1) for the core
value kinds -- unit, Bool, Int, Float, Char, String,
List<Any>, and a string-keyed map of Any -- built only
through the `any_*` constructors and read only through
checked `any_as_*` accessors returning `Option`.
`typeOf` reports its `TypeInfo`. There is no implicit
conversion to or from `Any`, and no unchecked cast.
* `Dynamic` wraps an `Any` whose kind must be checked
before use (spec 7.1: "Dynamic requires a check"):
every accessor returns `Option`, never a guess.
* `TypeInfo` is plain data (name, kind, field/variant
counts, Copy-ness). Compile-time reflection
(`type_name!(T)`, `field_names!(T)`, ...) feeds it via
`type_info_struct` / `type_info_enum` /
`type_info_class`; no runtime metadata is forced into
a program that does not ask for it (spec 14.3, mobile
4.5: limited, safe, reducible reflection).
* `Default` is a trait with `fn default() -> Self`.
A type with an inherent `default() -> Self` (from
`@derive(Default)` or manual) satisfies the bound
structurally, like `Clone` above.

Every function below states its effect, errors, approximate
cost and permission requirements (ch20 general rule).
Permissions are none throughout: pure computation, no I/O,
no system access, except `assert`/`assert_opt` on failure,
which panic (stderr diagnostic + exit 101) by design.

## Status

**(2) complete except deferred device/platform proof** — component `core`; audit basis: closure16-d (2) list #2. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/core.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/core.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/core.yev (see docs/std/core.md).
// Build and run: yevc run examples/std/core.yev
// Expected stdout:
// identity=42
// type=Int
// swapped=2/1
import "../../std/core.yev";

fn main() -> Int {
    println("identity=" + to_string(identity(42)));
    let boxed = any_int(7);
    println("type=" + typeOf(clone(&boxed)).name);
    var a: Ref<Int> = ref_new(1);
    var b: Ref<Int> = ref_new(2);
    swap(&mut a, &mut b);
    println("swapped=" + to_string(a.value) + "/" + to_string(b.value));
    assert(a.value == 2, "swap worked");
    return 0;
}
```

Output:

```output
identity=42
type=Int
swapped=2/1
```

## Types

- `trait Clone`
- `trait Default`
- `struct TypeInfo`
- `struct Any`
- `struct Dynamic`
- `struct Ref`
- `struct Owned`

## Constants

`ANY_UNIT`, `ANY_BOOL`, `ANY_INT`, `ANY_FLOAT`, `ANY_CHAR`, `ANY_STRING`, `ANY_LIST`, `ANY_MAP`

## Functions

96 top-level functions. Methods on the types above are documented by their declarations in `std/core.yev` and by `yevc doc std/core.yev`.

```text
fn type_info_new(name: &String, kind: &String) -> TypeInfo
fn type_info_with_counts(name: &String, kind: &String, field_count: Int, variant_count: Int, is_copy: Bool) -> TypeInfo
fn type_info_eq(a: &TypeInfo, b: &TypeInfo) -> Bool
fn type_info_is(info: &TypeInfo, name: &String) -> Bool
fn type_info_to_string(info: &TypeInfo) -> String
fn type_info_unit() -> TypeInfo
fn type_info_bool() -> TypeInfo
fn type_info_int() -> TypeInfo
fn type_info_float() -> TypeInfo
fn type_info_char() -> TypeInfo
fn type_info_string() -> TypeInfo
fn type_info_list() -> TypeInfo
fn type_info_option() -> TypeInfo
fn type_info_result() -> TypeInfo
fn type_info_any() -> TypeInfo
fn type_info_dynamic() -> TypeInfo
fn type_info_struct(name: &String, fields: &List<String>) -> TypeInfo
fn type_info_enum(name: &String, variants: &List<String>) -> TypeInfo
fn type_info_class(name: &String, fields: &List<String>) -> TypeInfo
fn any_blank(kind: Int) -> Any
fn any_unit() -> Any
fn any_bool(value: Bool) -> Any
fn any_int(value: Int) -> Any
fn any_float(value: Float) -> Any
fn any_char(value: Char) -> Any
fn any_string(value: &String) -> Any
fn any_list(items: List<Any>) -> Any
fn any_map(keys: &List<String>, values: &List<Any>) -> Any
fn any_kind(value: &Any) -> Int
fn any_kind_name(value: &Any) -> String
fn any_type_name(value: &Any) -> String
fn typeOf(value: Any) -> TypeInfo
fn type_of(value: &Any) -> TypeInfo
fn any_is_unit(value: &Any) -> Bool
fn any_is_bool(value: &Any) -> Bool
fn any_is_int(value: &Any) -> Bool
fn any_is_float(value: &Any) -> Bool
fn any_is_char(value: &Any) -> Bool
fn any_is_string(value: &Any) -> Bool
fn any_is_list(value: &Any) -> Bool
fn any_is_map(value: &Any) -> Bool
fn any_as_bool(value: &Any) -> Option<Bool>
fn any_as_int(value: &Any) -> Option<Int>
fn any_as_float(value: &Any) -> Option<Float>
fn any_as_char(value: &Any) -> Option<Char>
fn any_as_string(value: &Any) -> Option<String>
fn any_as_list(value: &Any) -> Option<List<Any>>
fn any_list_len(value: &Any) -> Int
fn any_list_get(value: &Any, index: Int) -> Option<Any>
fn any_map_len(value: &Any) -> Int
fn any_map_has(value: &Any, key: &String) -> Bool
fn any_map_get(value: &Any, key: &String) -> Option<Any>
fn any_eq(a: &Any, b: &Any) -> Bool
fn any_clone(value: &Any) -> Any
fn any_to_string(value: &Any) -> String
fn dynamic_from_any(value: Any) -> Dynamic
fn dynamic_unit() -> Dynamic
fn dynamic_bool(value: Bool) -> Dynamic
fn dynamic_int(value: Int) -> Dynamic
fn dynamic_float(value: Float) -> Dynamic
fn dynamic_char(value: Char) -> Dynamic
fn dynamic_string(value: &String) -> Dynamic
fn dynamic_type_of(value: &Dynamic) -> TypeInfo
fn dynamic_kind_name(value: &Dynamic) -> String
fn dynamic_to_any(value: &Dynamic) -> Any
fn dynamic_as_bool(value: &Dynamic) -> Option<Bool>
fn dynamic_as_int(value: &Dynamic) -> Option<Int>
fn dynamic_as_float(value: &Dynamic) -> Option<Float>
fn dynamic_as_char(value: &Dynamic) -> Option<Char>
fn dynamic_as_string(value: &Dynamic) -> Option<String>
fn dynamic_is_unit(value: &Dynamic) -> Bool
fn dynamic_is_bool(value: &Dynamic) -> Bool
fn dynamic_is_int(value: &Dynamic) -> Bool
fn dynamic_is_float(value: &Dynamic) -> Bool
fn dynamic_is_char(value: &Dynamic) -> Bool
fn dynamic_is_string(value: &Dynamic) -> Bool
fn dynamic_is_list(value: &Dynamic) -> Bool
fn dynamic_is_map(value: &Dynamic) -> Bool
fn dynamic_eq(a: &Dynamic, b: &Dynamic) -> Bool
fn ref_new<T>(value: T) -> Ref<T>
fn ref_value<T: Clone>(cell: &Ref<T>) -> T
fn ref_set<T>(cell: &mut Ref<T>, value: T) -> Unit
fn ref_replace<T: Clone>(cell: &mut Ref<T>, value: T) -> T
fn ref_update<T: Clone>(cell: &mut Ref<T>, f: fn(&T) -> T) -> Unit
fn owned_new<T>(value: T) -> Owned<T>
fn owned_into_inner<T>(owned: Owned<T>) -> T
fn owned_value<T: Clone>(owned: &Owned<T>) -> T
fn identity<T>(value: T) -> T
fn clone<T: Clone>(value: &T) -> T
fn drop<T>(value: Owned<T>) -> Unit
fn drop_value<T>(value: T) -> Unit
fn assert(condition: Bool, message: String = "") -> Unit
fn assert_opt(condition: Bool, message: Option<String>) -> Unit
fn swap<T: Clone>(left: &mut Ref<T>, right: &mut Ref<T>) -> Unit
fn swapped<T>(a: T, b: T) -> (T, T)
fn default<T: Default>() -> T
```
