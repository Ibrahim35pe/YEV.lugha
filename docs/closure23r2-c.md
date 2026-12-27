# Closure batch 23 round 2 track C — plain-import remainders

Base `43a194b` (closure batch 23 merged), branch
`closure23r2-c`, worktree `~/workspace/yev-wt23r2c`.
Additions only, **no new std units**; local commit,
no push. Blocked tracks (`yev.net` runtime
UTS #46/DNSSEC, `yev.device`/`yev.media`) not
attempted. Phone/device proof last, as ordered.

Evidence: `scripts/check_closure23r2_c.py` —
**35/35** against a local registry fixture plus plain
file fixtures. Example: `examples/closure23r2_c.yev`.
`cargo test --release` **141 passed**,
`cargo fmt --check` clean,
`cargo clippy --release` 6 warnings, none in
new code.
Regressions, sequential:
`check_closure23_c.py` **33/33**,
`check_closure22_c.py` **22/22**,
`check_closure11_stage59.py` **36/36**,
`check_closure21_b.py` **33/37** (the assertions
closure22-b superseded, as recorded in
`docs/closure23-c.md`),
`check_closure20_c.py` **70/71**,
`check_closure18_stage811.py` **79/80**,
`check_closure17_c.py` **53/55**,
`check_closure16_c.py` **72/77**, and
`check_closure16_e.py` **27/29** — each as recorded
there (Studio not built in this worktree where
named). Three scripts differ from the
closure23-c record because that record predates
the closure23-a/b merges now in the base:
`check_closure22_b.py` stops after 16 passing
checks when its lock fixture's non-host
`[target.windows.build-dependencies]` package is
resolved by the closure23-b resolver and not found;
`check_closure12_stage9.py` **29/34** (the two
recorded superseded assertions, two
closure23-a formatter comment-placement
assertions, and three closure23-b resolver
target/optional assertions); and
`check_closure19_c.py` **85/87** (Studio absent,
plus one closure23-a formatter comment-placement
assertion). No failure in these scripts touches
the plain-import loader paths changed here.

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This batch
closes the three plain-import remainders named in
`docs/closure23-c.md`; it does not close stage 9.

## Remaining before this batch

From `docs/closure23-c.md`, plain imports:

- A qualified overload reference does not pin its
  file's overload when the arguments also match
  another file's overload of the same name.
- A names-import rename cannot be hyphenated
  (`{ foo as my-foo }`).
- Reflection takes a type name, not a generic
  instantiation (`field_count!(Box<Int>)`).

## The three remainders, closed

- **Qualified overload pins its file.** When a
  qualified reference (`a::pick(1)`) names a plain
  copy whose function name is declared by more than
  one file in the merged program, the load restarts
  with that name pinned: each plain copy's
  declaration is renamed under a unique pin suffix
  (`pick$pin$a`), the qualified reference rewrites to
  its file's pinned declaration alone, and the plain
  name stays the overload set across files
  (`pick(1)` concrete before generic, `pick("s")`
  generic, `pick::<Int>(1)` generic explicitly).
  This covers generic-vs-concrete in either import
  order, concrete-vs-concrete (a qualified call whose
  arguments match only the other file is refused),
  own-vs-imported overloads, transitive and
  re-exported qualified references, hyphenated
  package qualifiers, named/default and variadic
  argument resolution against the pinned file alone,
  function values, pipelines and async overloads.
  `@deprecated`/`@must_use` enforcement follows the
  overload actually selected, qualified or plain,
  and diagnostics name the base function, never the
  pinned internal name.
- **Hyphenated names-import rename.**
  `import "lib.yev" { foo as my-foo, Box as My-Box,
  twice as my-twice };` binds the rename exactly as
  written, distinct from its sanitized twin
  (`my_foo`). Uses are written without spaces —
  `my-foo(1)`, `My-Box<Int>`, `My-Box { ... }`,
  `My-Mood::Wild(n)` in construction and patterns,
  `my-twice!(...)`, trait bounds, `dyn My-Show`,
  `implements My-Show`, `impl My-Show for C`,
  `extends My-Base`, `extension My-Box`,
  `companion My-Box`, constants, function values,
  pipelines, and a renamed overload set
  (`my-pick`). Spaced subtraction keeps its meaning
  (`my - foo`, `my- foo`), an unimported adjacent
  hyphen stays subtraction, and a cfg-gated-off
  rename contributes nothing, so the hyphenated form
  stays a subtraction there. The longest declared
  rename wins. A lowercase rename followed by `::`
  keeps the qualifier reading (`core-lib::pick()`
  is the package qualifier even if `core-lib` is
  also a function rename); an uppercase rename
  followed by `::` is the associated/variant form.
- **Reflection generic instantiation.** Every
  reflection form takes a generic instantiation:
  `field_count!(Box<Int>)`, `field_names!(Box<Int>)`,
  `has_field!(Box<Int>, "v")`,
  `variant_count!(Mood<Int>)`,
  `variant_names!(v2::Mood<Int>)`,
  `type_name!(core-lib::Box<List<Int>>)` (reported
  as written), through plain, qualified, alias,
  hyphenated-qualifier and hyphenated-rename heads,
  for generic structs, enums and classes. The
  written type-argument count is checked against
  the declaration: instantiating a non-generic type
  and a wrong count are refused by name. The plain
  form on a generic type (`field_count!(Box)`)
  remains accepted, as before.

## Audit tails also closed

- An associated function of a generic type whose
  signature mentions no type parameter
  (`companion Box { fn tag() -> Int }`, reached as
  `Box::tag()`) now lowers once under its
  declaration key; before, the generic impl was
  skipped and the call reached the linker as an
  undefined label. This also covers the renamed
  form (`companion My-Box`, `My-Box::tag()`).
- Annotation records (`@deprecated`, `@must_use`,
  `@allow(deprecated)`) follow a pinned declaration
  through plain, alias, names and mangled copies,
  instead of staying keyed by the base name where
  another overload could claim them.

## Remaining after this batch, by name

- **Plain imports** — only a qualified reference
  pins. A plain reference inside a defining or
  importing file (including macro bodies and
  contract clauses) still resolves through the
  global plain overload set. A qualified reference
  inside a macro defined in one file and expanded
  in another file that does not import the
  qualifier remains the existing macro-scope
  limitation. A names-imported declaration is not
  thereby re-exportable under its renamed name.
- **Annotations on same-file overloads** —
  `@deprecated`/`@must_use` records are keyed by
  function name, so two overloads declared in one
  file still share one record; the cross-file
  pinned case above is exact.
- **Purity** — `pure` validation is syntactic and
  pre-selection, so a plain call from a `pure fn`
  to an overload set is accepted when any overload
  of that name is pure; a qualified pinned call is
  checked against its file's declaration exactly.
- **Reflection** — type arguments are parsed,
  displayed and arity-checked, but not themselves
  type-checked (an unknown or ill-formed type
  argument inside `Box<...>` is not diagnosed by
  the reflection form).
- **Formatter** — `yevc fmt` validates a single
  file without its imports, so an imported macro
  invocation or imported reflection type in the
  formatted file is still refused by the validator
  (pre-existing; own-type reflection generic
  instantiation formats as written).
- **Stage 9** — as left by closure23 merged; not
  repeated here.
- Blocked, untouched: `yev.net` runtime
  UTS #46/DNSSEC, `yev.device` / `yev.media`.
  Phone/device proof last.
