# Self-host wave 4: user-defined methods (2026-12-25)

Track 5 of wave 4. Largest closable surface in the self-hosted
compiler subset: `impl`/`trait`/`interface`/`class` and methods
on user types were the biggest remaining exclusion that needs
no thread runtime, no Float formatting and no monomorphization
(parser.yev/checker.yev already understand them; only
compiler.yev rejected them).

## Completion criteria (declared before implementation)

1. **Declarations**: inherent `impl Type { ... }`,
   `impl Trait for Type { ... }`, `trait`/`interface`
   signature blocks, and `class` (fields and methods in any
   order) compile in compiler.yev. Owners: declared
   struct/enum/class types plus `Int`/`Bool`/`String`/`Unit`
   (the owners whose values this subset represents).
2. **Methods**: `self: Self` / `&Self` / `&mut Self` receivers,
   associated functions called as `Type::name(args)`, `Self`
   anywhere in a signature (nested `List<Self>`, `Option<Self>`,
   `&Self` parameters, `Self` return), contracts and eager
   `generator fn` methods with the existing machinery
   (contract panic names the method `Type::name`, as Stage 0),
   recursion/mutual recursion, chaining, more than six
   arguments (receiver plus eleven), multiple `impl` blocks,
   declarations used before they appear, a method and a field
   or free function sharing a name.
3. **Stage-0 parity on the tested surface**: same accepted
   programs and byte-identical stdout/stderr/exit code for
   valid programs; both compilers reject duplicate methods
   (inherent vs trait included), duplicate traits/trait
   methods, unknown trait/owner/method, missing/extra trait
   methods, trait signature mismatch (receiver mutability,
   parameter and return types), duplicate `impl Trait for
   Type`, `&mut self` on an immutable receiver (including
   through a field/index), a method called as `Type::name`,
   an associated function called on a value, redefining a
   builtin `String`/`Int` method, `Self` outside
   impl/trait/class, and `self` not first.
4. **Clear subset rejections** (Stage 0 accepts, this subset
   does not, never silent): `async` methods, `impl Float`
   and other numeric-type owners (`Int8` etc.), generic
   owners (already excluded with generic structs).
5. **Differential corpus**: at least 40 valid programs and
   20 invalid programs against Stage 0, an
   outside-developer example (`examples/methods.yev`)
   through Stage 0, parser, checker and the self compiler,
   existing selfhost checks still green, and the
   byte-identical fixed point re-proven with the
   second-generation compiler compiling a methods program.

## Result

`tests/selfhost4/test_selfhost4.py` (run by
`scripts/check_selfhost4.py`): **335/335 checks passed**
(~31 s): 40 valid programs byte-identical to Stage 0 in
stdout/stderr/exit code (inherent/trait/interface/class,
enum/Int/Bool/String/Unit owners, associated functions,
nested `Self`, contracts incl. a byte-identical violation
panic naming `S::get`, generator methods, receiver-plus-11
arguments, evaluation order, forward declarations),
35 invalid programs rejected by both compilers, 5 subset
rejections (async method, `impl Float`, `impl Int8`, builtin
numeric method call, generic struct impl), the
outside-developer example `examples/methods.yev` through
Stage 0/parser/checker/self compiler with identical output,
and the fixed point: the self compiler compiles
`compiler.yev`, the result compiles the same source to
byte-identical assembly (**1,355,909 bytes**), and the
second-generation compiler compiles and runs a
class/trait methods program.

One enabling parity fix in checker.yev: builtin impl owners
(`Int`/`Bool`/`String`/`Unit`/numeric/`List`/`Option`/
`Result`) were rejected as unknown types there; Stage 0
accepts them, and now the self checker does too.

Regression: `scripts/check_selfhost3.py` 213/213,
`tests/auto2_selfhost/test_auto2_selfhost.py` 277/277 and
`scripts/check_spec.py` all pass (the last needs
`studio/target/debug/yev-studio` built in this copy).

Classification: **complete by the criteria above.**
Named remaining gaps in the self compiler subset (not part
of this slice): Float and the other numeric types (incl.
their builtin methods and `impl` owners), closures, user
generics (incl. generic owners and trait bounds calling
methods through a type parameter), tuples, imports, type
aliases, composite equality, `@derive`/macros (which
generate impls in Stage 0), spawn/channels/TCP, and the
thread-backed features (async incl. async methods, lazy
generators, actors, cancellation). One deliberate
divergence: a `self` parameter typed as something other
than `Self`/`&Self`/`&mut Self` is rejected here; Stage 0
currently accepts it and reads an uninitialized receiver,
which is a Stage-0 bug, not semantics to copy.
