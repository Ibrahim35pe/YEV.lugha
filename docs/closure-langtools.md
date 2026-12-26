# Closure stage 1 — language / compiler / tools track

Method: enumerate the remainders from `docs/CLOSURE_PASS.md`,
`docs/SPEC_COVERAGE.md`, `docs/INHERITANCE.md` and both spec
documents (`YEV_Specification_Draft_0_2_AR.pdf` ch. 5–18, 22,
23, 31; `YEV_Mobile_Extensions_Specification_0_1_AR.pdf`),
probe the language as it stood, implement everything closable
here additions-only with ownership soundness preserved, and
name what remains. Ibrahim confirmed generic classes,
extending generic classes, `@derive` on extended classes and
`super(...)` chaining by name; accuracy first.

Verification: `scripts/check_closure_langtools.py` — **99
checks, all passing** (acceptance programs with exact stdout,
rejections with exact diagnostic codes, formatter idempotence
on every new form, doc/inspect, AArch64 emission + clang
assembly, the self-host AArch64 stat regression below, and an
outside-developer trial) — plus `cargo test` (**81 passed**),
`cargo clippy` (0 warnings), `cargo fmt --check`, and
`tests/inheritance/inheritance.py` (**60 checks**).

## Implemented in Stage 0

### Generic classes and extending them (ch. 7, 9)

`class Box<T>`, `class Box<T: Trait>`, `where T: Trait`,
`class IntBox extends Box<Int>`, `class Square<T> extends
Shape<T>`, abstract/final/sealed generic classes, nested
`Box<Box<Int>>`, `List<Box<Int>>`, heterogeneous
`List<Base<Int>>`, upcast/downcast/`is_a`/`class_name`
(`Square<String>`), struct-literal inference from the
expected type (including an expected ancestor instance) and
from fields, trait bounds checked at instantiation, container
invariance preserved. Architecture: checker monomorphization
mirroring generic structs — each concrete use is a real class
instance (`Box$Int`) with substituted fields/methods and a
concrete parent instance, so hierarchy, layout, dispatch and
YIR machinery are reused unchanged. A plain generic class is
an extended class (fields private by default; write `pub`).
Bare `Box` is E102 "needs type arguments"; a bound violation
is E102 naming the trait.

### `@derive` on extended and generic classes (ch. 14)

Clone/Eq/Debug/Default/Serialize/Deserialize synthesize after
flattened inherited+own fields are known (the parent may be
imported), per concrete instance for generic classes, so
`Pair<Int>` derives because `Int` supports it. A derived
method replacing an ancestor's derived method dispatches to
the subclass version (clone/debug through an `Animal` value
produce the `Dog` form; generated Eq first compares dynamic
class names). Serialize/Deserialize register
`DataEncode`/`DataDecode` (needs `std/data.yev`, else E205),
reject extra/missing fields, and carry name/version/schema.
Clone/Default/Deserialize on an abstract/sealed class is E205
guiding to derive on concrete subclasses. Diagnostics inside
synthesized bodies are prefixed `in synthesized @derive
method …`. The check script caught one real defect here:
derived `default` on a subclass was rejected by the
associated-function override rule; synthesized pairs now
shadow like written constructors.

### `super(...)` chaining (ch. 9)

`super(args);` as the first statement of a subclass
associated constructor calls the parent's `new(args)`
(generic parents resolve to the concrete instance); inherited
fields not given in the returned literal take the super
result's values, so private parent fields initialize through
the chain (`Puppy -> Dog -> Animal`, `Sub<T> -> Base<T>`).
In a `&mut Self` method it reinitializes the inherited part
in place. `super()` with no parent `new` is default inherited
initialization; arguments without a parent `new` are a
diagnostic with guidance. Wrong position/context/arity/type
are E102.

### Overloading, variadic, arguments (ch. 8)

- Free-function overloading by parameter types, with a
  generic overload as fallback; exact match beats
  subtype/upcast, expected return type breaks ties, ambiguity
  and duplicate signatures are diagnosed (E102/E101) listing
  candidates.
- Variadic parameters `xs: ...Int` / `xs: Int...` (stored as
  `List<Int>`), spread call arguments `f(...xs)`, named and
  default arguments on methods as well as free functions,
  including imported defaults. Method named/default/variadic
  resolution needs the method name's signature shape to be
  unique in the file/merged program; ambiguous names must be
  called positionally (diagnosed for named/spread forms).
- Operator overloading by method convention: `a + b` is
  `a.add(&b)` (likewise `sub/mul/div/rem/eq/ne/lt/le/gt/ge`,
  unary `neg`/`not`, index `get`); `!=` falls back to
  `!a.eq(&b)`. The right operand is borrowed when the method
  takes a reference, so operands are not moved.
- Generic traits `trait Converter<T>` with
  `impl Converter<Int> for C`, bounds `X: Converter<Int>`,
  `implements Converter<Int>` (checker instantiation of the
  trait, encoded `Converter$Int`).
- Generic methods `fn wrap<T>(...)` in `impl` and class
  bodies, inferred from call arguments, bounds checked, no
  virtual dispatch (abstract/override/trait generic methods
  are E102 with guidance).

### Syntax and types (ch. 6, 7, 10)

`?T` for `Option<T>`; `where` bounds on functions, methods
and classes; `pure` (enforced: no `&mut` parameters, no field
assignment, no calls to non-pure functions, no `await`),
`inline`/`noinline` (honoured by the optimizer: `noinline`
never inlines, `inline` raises the threshold tenfold),
`tailrec` (tail position enforced E102, and self tail calls
become a loop for scalar parameters with no per-iteration
drops — constant stack, with or without `--opt`), `static`
associated methods; `extension Type { … }` (including generic
owners); `record` (struct with implied
`@derive(Clone, Eq, Debug)`); `union` (safe tagged union,
exactly an enum — an untagged C-style union would break
memory safety); safe navigation `a?.field` / `a?.method()`
(access not evaluated on `None`); null coalescing `a ?? b`
(right-associative, RHS lazy); `when` as `match`; spread list
literals `[a, ...list, b]` preserving order and ownership;
`guard let x = option else { … }` (else must diverge);
local named functions (hoisted, recursion works, no capture —
closures remain the capturing mechanism); Char classification
`is_alphabetic/is_digit/is_numeric/is_alphanumeric/
is_whitespace/is_uppercase/is_lowercase/to_uppercase/
to_lowercase/code_point` over ASCII, Latin-1/Extended, Greek,
Cyrillic, Armenian, Hebrew, Arabic (including Arabic-Indic
digits), Devanagari, kana, CJK and Hangul ranges — the
documented major-script set, not full UCD.

In `std/collections.yev` (additions only): `Map<K, V>` and
`Set<T>` methods (`new/len/is_empty/get/put/has/remove`,
`add/contains/to_list`), `Range` value with
`len/is_empty/contains/to_list`, `Slice<T>`, `Vector<T>`,
`StringView`, `Buffer`. Slice/StringView are owned snapshots
(a borrowed view cannot be stored under YEV ownership);
`Bytes` already exists in `std/io.yev`, `Decimal` in
`std/decimal.yev`, `Any`/`Dynamic` in `std/core.yev`.

### Compiler engine (ch. 16, 17)

The optimizer already had inlining, constant folding,
algebraic simplification, CSE, local propagation, branch
simplification, unreachable/dead-store/dead-function
elimination and single-target devirtualization. This track
adds `inline`/`noinline` honoring and `tailrec` loop
conversion (above). AArch64 emission covers the new forms
through the same YIR (generic-class program emitted and
clang-assembled in the check).

### Self-host AArch64 stat regression (ch. 31)

`check_deepen13_net`'s regression: the self-host compiler's
AArch64 translator died with "unsupported syscall number" on
programs using `io_stat`/`io_copy_file`/watch, because x86-64
syscalls 4/5/6 (stat/fstat/lstat), 77 (ftruncate), 90/91
(chmod/fchmod) and 254/294 (inotify) were unmapped. They now
map to newfstatat (79, with `AT_SYMLINK_NOFOLLOW` for lstat),
fstat (80), ftruncate (46), fchmodat (53), fchmod (52),
inotify_add_watch (27) and inotify_init1 (26). The AArch64
`struct stat` puts `st_mode` at +16 where x86-64 puts it at
+24 (the translated runtime reads +24), so the translator
copies the mode word over the unused uid slot after a
successful call. A second defect surfaced while testing: the
embedded runtime chose stat-vs-lstat across a label join,
which resets the translator's known-syscall tracking; the
runtime now duplicates the syscall in both branches. The
check builds the self compiler, emits AArch64 for an
io_stat/io_copy_file/io_chmod/watch program, verifies every
mapped number and the mode fixup, clang-assembles it, and
runs the x86-64 self-compiled program differentially against
Stage 0 (identical stdout).

### Tools (ch. 22, 23)

The formatter preserves every new form (`?.`, `??`, `when`,
spread list, `guard let`, local `fn`, modifiers including
`static`, `where`, `?T`, generic traits/classes/methods,
variadic, `super(...)`) and is idempotent on all check
programs; preserve-source AST forms were added so desugars
no longer leak `$safe`/`$coalesce`/`$local$…` into formatted
output. `extension`/`record`/`union` format to their
canonical `impl`/`struct`+derive/`enum` forms. `yevc doc` and
`yevc inspect` handle generic classes. LSP/debugger consume
the same AST (new preserve forms are walked correctly).

## Classification

**(1) Complete here** (Stage 0, by the criteria above):
generic classes + extending generic classes; `@derive` on
extended/generic classes; `super(...)` chaining;
free-function overloading; variadic/spread/named/default
arguments; operator overloading; generic traits; generic
methods; `?T`/`where`/`pure`/`inline`/`noinline`/`tailrec`/
`static`/`extension`/`record`/`union`/`?.`/`??`/`when`/
spread list/`guard let`/local functions; Char classification
(major-script ranges); std Map/Set/Range/Slice/Vector/
StringView/Buffer surface; formatter preservation of the new
forms; self-host AArch64 stat/fstat/lstat mapping (x86-64
execution proven, AArch64 assembled).

**(2) Complete except device/external proof**: AArch64
execution of the new language forms and of the stat mapping
(assembled with clang; running needs an AArch64
device/emulator, unavailable here).

**(3) Remainders closable here, named honestly**:

- Self-host parity for the new language forms: closed by
  closure batch 7 (`docs/closure7-selfhost.md`,
  `scripts/check_closure7_selfhost.py`, 146 checks) — the
  self-host parser/checker/compiler now accept generic
  classes/traits/methods, `@derive` on extended/generic
  classes, `super(...)`, overloading, variadic/named/
  default method arguments, operator overloading and the
  new syntax differentially against Stage 0. Named
  remainders there: fixed point unproven at this VM's
  memory, Char major-script ranges vs full UCD, derive
  with an imported ancestor, struct/enum Serialize derive.
- `@derive` on generic structs/records (E205 today).
- Method/associated-function overloading; overloaded name as
  a function value; generic-method explicit type arguments
  and inference from expected return type.
- Constructors/destructors in the full sense (RAII `drop`),
  lazy properties, companion objects, static fields,
  associated types, multiple bounds per parameter, covariant
  returns, boxed trait objects, container covariance
  (intentionally absent).
- `Array<T, N>` const-generic type, `Int128`/`UInt128`,
  `Float16` language types (Decimal exists in std).
- `throws`/`try`/`catch` — the language's decision is
  `Result` + `?`; not changed here.
- Rich import forms (grouped/alias/re-export/conditional)
  beyond the existing loader.
- Compiler: escape analysis, vectorization, LTO/PGO,
  Profile/Sanitized/Reproducible modes; `tailrec` loop
  conversion for non-scalar parameters or bodies with drops.
- Tools: LSP range formatting and cross-file rename,
  formatter line wrapping, debugger wrapping of
  generic/async methods, DWARF/ptrace/attach/core dumps,
  Studio visual designer/debugger/package viewer.
- Char classification beyond the major-script ranges (full
  UCD tables).

Chapter counts do not change: still **0 of 31** spec chapters
complete in the documents' full sense. This track closes its
named stage-1 items in Stage 0; it does not by itself close
stage 1.
