# Closure batch 9: self-host remainders

This batch closes the four self-host remainders named in
`docs/closure8-selfhost.md`:

1. `pkg:` extern summaries for the self-host parser/checker.
2. The extern-summary kept-declaration limit.
3. The empty-struct `@derive(Deserialize)` superset.
4. Stage 0 (and self-host) method overloading.

## What changed

### `pkg:` summaries in parser/checker

The parser now carries the same package resolver tail as
the checker/compiler (including the `std/https.yev` import
used for registry fetching and signature verification),
and the shared `lt_collect_imports` resolves `pkg:` imports
through `pkg_resolve_import` while walking transitive
imports, carrying pins/seen state in `Meta`. Parser and
checker therefore summarise package imports exactly like
relative imports: `super(...)` against a package ancestor,
overload sets, purity, generic templates and `@derive`
with a package ancestor all resolve in the parser/checker,
not only in the compiler's merged pass. Verified for both
a path dependency and a legacy-layout registry dependency
(`YEV_REGISTRY`).

### Kept declarations and call shapes

The extern summary now also emits original-form
call-shape declarations (mode 2 for parser/checker, mode 3
for the compiler's whole-program recovery): generic
methods, default/variadic parameters, method overload
sets (including hierarchy-added overloads), and
named-argument targets. A generic template instantiated
from an import can therefore call those forms on another
imported declaration, and the generated concrete
declaration kept after summary stripping references names
the separately registered imported file declares.
Generic-method hoisting uses a deterministic name derived
from owner, name, type parameters and parameter types
instead of a whole-file hash, so the summary stub and the
real declaration agree; summarised stubs are stripped.
Named-argument detection only counts identifiers directly
inside a call paren, so struct-literal fields and
parameter declarations no longer trigger spurious stubs.

### Empty derive

Stage 0 now propagates the expected type through `&`/`&mut`
when the operand is a list literal, so the generated
decode's `&[]` allowed-field list type-checks for empty
struct/class/record/enum/generic derives. This also fixes
user code such as `take(&[])` against `&List<String>`.
The self-host tools already accepted these; Stage 0 now
matches instead of the self-host side copying the
rejection. Decode error text for unexpected fields and
non-object input is identical.

### Method overloading

Stage 0: inherent `impl` and associated overloads already
worked; class-body overloads now do too. Declarations in
an overload set get `$ovN` keys (generic overloads keep
the plain key as fallback), candidates merge across the
class chain with same-signature shadowing, virtual
dispatch groups by the chosen overload key, abstract
obligations are per signature, and `override` rules apply
per signature (a different-signature ancestor method is a
new overload, not an override). Duplicate signatures are
E101; no-match and ambiguous calls are E102 listing
candidates. Named/default/variadic overload calls resolve
by candidate shape in the parser's call resolution for
free functions, methods and associated functions.

Self-host: a shared desugar pass mangles overloaded
method declarations to owner-independent
`__yev_lt_ovm_<name>...` names (so a same-signature
override shares the core virtual slot), generates
forwarding declarations for inherited plain signatures
when a subclass adds an overload, and rewrites method,
associated and `super` call sites by scored candidate
matching. The whole-program pass reruns it when a merged
program declares a method overload set. Operator-named
methods and trait/interface/trait-impl methods are not
overload sets.

## Verification

`scripts/check_closure9_selfhost.py` builds the three
self-host tools with Stage 0 and differentially compares
stdout (Stage 0 vs self-host compiler linked with
`cc -nostdlib -static`), with parser/checker acceptance,
across: the method-overload matrix (impl, class virtual,
subclass-added, abstract, generic class, associated,
`super`, generic fallback, final/private), named/default/
variadic overloads, imported call shapes and hierarchy
sets, template-body call-shape forms, empty derives,
package path/registry summaries, and five reject cases
with matching diagnostic codes.

Results: closure9 273 checks, closure8 regression 131
checks, closure7 regression 146 checks, `cargo test`
93 passed. Fixed point: the Stage 0-built self-host
compiler compiled `selfhost/compiler.yev` (195 s,
12,874,893-byte assembly); that compiler, linked with
`cc -nostdlib -static`, compiled the same source again
(69 s) and produced byte-identical assembly.

## Honest remainders

- Self-host reject messages for a wrong-signature
  `override` and a missing abstract overload expose the
  mangled `__yev_lt_ovm_...` name; the diagnostic code
  matches Stage 0, the wording does not yet.
- Static fields (`static count: Int = 7` in a struct or
  class) are accepted by Stage 0 but rejected by the
  self-host tools (E002); rich import forms (selective /
  alias imports) remain limited in the self-host checker
  core. Neither was part of this batch's four remainders.
- Operator overload sets are excluded from the self-host
  method-overload desugar.
- Chapter/library completeness counters are unchanged by
  this batch; nothing here closes a spec chapter in the
  documents' full sense.
