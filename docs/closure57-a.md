# Closure batch 57 track A — language/compiler quality

Audit of iteration, ownership of shared handles, and
`@derive` against the guide, with every candidate
reproduced against the base compiler (f2f1999) before
fixing. Additions only; no new std units; no push, no app.

## Defects found and fixed

1. **`for x in xs` rejected every non-Copy element type**
   (checker/YIR). `List<String>`, `List<struct>`,
   `List<List<Int>>`, `Array<String, N>`, `List<fn(..)>`
   and generic `List<T>` (even instantiated with `Int`)
   all drew E201 "for-each element must be Copy in this
   version", although the guide says `for` iterates lists
   and an index read of the same element already
   deep-clones it. The checker restriction is gone; the
   lowering clones the element each iteration exactly
   like an index read (`clone_owned`), so the body owns
   its copy — mutating or moving it cannot disturb the
   collection, which stays reusable after the loop —
   while shared class/`fn`/`dyn` elements keep identity.
   Mutating the iterated collection is still E202
   (closure52-a), and generator/task iteration is
   unchanged.
2. **Reading a class/`fn` handle out of a collection
   freed the owner's box** (YIR). `let p = xs[0];` shared
   the element's box (mutation through `p` was visible in
   `xs`, capture state persisted across `fs[0]` reads),
   but the binding dropped and freed it at scope exit:
   reusing the list afterwards segfaulted. Passing
   `xs[0]` to an owned parameter and reusing the list
   segfaulted the same way, and a class destructor ran
   on the shared copy. `clone_owned` now records shared
   handles in `shared_temps`; a binding to one does not
   drop it, and class/`fn`/`dyn` boxes are never freed
   by a drop (the box leaks instead of dangling;
   destructors still run for owned locals). Identity and
   capture-state semantics are preserved.
3. **`@derive(Clone, Eq, Debug)` only supported primitive
   payloads** (parser). `Option<String>`,
   `Option<List<Int>>`, `Result<String, List<Int>>`,
   `List<Option<String>>` and enum variants carrying
   strings/lists/options all drew E205, although the
   guide says derive synthesizes these implementations;
   `Array<Int, 3>` and `dyn Trait` fields leaked
   generated-code E101 "has no method clone/eq/debug"
   instead of a clean diagnostic. Derive now recurses
   through `Option`/`Result`/enum payloads, treats
   `Array<T, N>` as a fixed-length list for
   Clone/Eq/Debug/Default, and `dyn` draws the clean
   E205. `fn`/reference fields keep their clean E205.

## Audited, not defects

- Defer order, defer in loops and on `break`; closure
  capture-copy semantics (outer variable unchanged,
  capture state persists in the closure); macro
  precedence; `pure` enforcement through methods,
  closures and `&mut` parameters; `tailrec` position and
  depth; contract postconditions on early return; match
  or-pattern binding types; formatter round-trip with
  execution over 38 constructs; plain vs `--opt`
  arithmetic, float identities, division/modulo strength
  reduction and overflow traps.

## Limits / remainders

- Annotations on a local function (`@must_use fn` in a
  block) are still a parse error (closure56-a remainder).
- A class destructor can still run an extra time when a
  shared handle is passed to an owned parameter: there
  is no refcounting, so the callee cannot tell a shared
  copy from an owned transfer. The box itself no longer
  dangles, and a shared binding's own scope exit no
  longer runs the destructor.
- `@derive(Default)` on a `Result` field is still E205
  (no canonical default variant), as are `fn`/reference
  fields for every derive.
- Self-host parity remainder: the self-hosted compiler
  does not yet implement for-each over non-Copy elements,
  shared-handle drop suppression, or derive over heap
  payloads.

## Verification

- `scripts/check_closure57_a.py`: structural checks plus
  a probe (for-each String/struct/list/Array/generic,
  break/continue/return, shared class/`fn` index/param/
  for-each reuse, derive heap payloads incl. mutation
  independence) built and run plain and `--opt`, YIR and
  x86-64/AArch64 emission, formatter round-trip, and
  diagnostics (E202 mutate-while-iterating, clean E205
  for `dyn`/`fn` derive). Example:
  `examples/closure57_a.yev`.
- Relevant existing checks and `cargo fmt` results are
  recorded in the batch report.
