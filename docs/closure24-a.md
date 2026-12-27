# Closure batch 24 track A — plain imports/loader

Base `afb4666` (closure batch 23 merged), branch
`closure24-a`, worktree `~/workspace/yev-wt24a`.
Additions only, **no new std units**; local commit,
no push. Blocked tracks (`yev.net` runtime
UTS #46/DNSSEC, `yev.device`/`yev.media`) not
attempted. Phone/device proof last, as ordered.

Evidence: `scripts/check_closure24_a.py` —
**52/52** against plain file fixtures. Example:
`examples/closure24_a.yev`.
`cargo test --release` **144 passed**,
`cargo fmt --check` clean,
`cargo clippy --release` 6 warnings, none in
new code.
Regressions, sequential:
`check_closure23_c.py` **33/33**,
`check_closure23r2_c.py` **35/35**,
`check_closure22_c.py` **22/22**,
`check_closure11_stage59.py` **36/36**, and at
their recorded base counts
`check_closure16_e.py` **27/29**,
`check_closure19_c.py` **85/87**,
`check_closure12_stage9.py` **29/34**,
`check_closure20_c.py` **70/71**,
`check_closure21_b.py` **33/37** — each failure
as recorded in `docs/closure23r2-c.md` (Studio
absent, superseded assertions, formatter
comment placement), none touching the paths
changed here.

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This batch
closes the plain-import/loader tails named in
`docs/closure23r2-c.md`; it does not close
stage 9.

## Remaining before this batch

From `docs/closure23r2-c.md`, by name:

- A plain reference inside a defining or importing
  file (including macro bodies and contract
  clauses) resolves through the global plain
  overload set; only a qualified reference pins.
- A qualified reference inside a macro defined in
  one file and expanded in another file that does
  not import the qualifier is the macro-scope
  limitation.
- A names-imported declaration is not
  re-exportable under its renamed name.
- `@deprecated`/`@must_use` records are keyed by
  function name, so same-file overloads share one
  record.
- Purity validation is pre-selection: a plain call
  from a `pure fn` to an overload set is accepted
  when any overload of that name is pure.
- Reflection type arguments are parsed, displayed
  and arity-checked, but not type-checked.
- `yevc fmt` validates a single file without its
  imports, so an imported macro invocation or
  imported reflection type is refused.

Declared vs true at the base, found by probing
before fixing: the annotation tail was worse than
declared — a deprecated concrete overload among
same-file siblings was not enforced at all (the
record sat under the base name, the selected key
was `pick$ovN`), while a deprecated generic
governed its concrete sibling's calls; method
annotations were checked before overload
selection, so one overload's record governed the
set. Purity likewise accepted an impure method
overload when a pure sibling existed, and a user
method named like a builtin (`get`) was blessed
by the builtin allowance. A macro body referencing
an unselected declaration or sibling macro under
a names-only import, and reflection over an own
generic type inside a names-only macro, also
failed. All of these are closed below and covered
by the check script where they are user-visible.

## The named tails, closed

- **Plain reference binds its file's providers.**
  A plain free-function reference resolves among
  exactly the providers visible in its file: its
  own declarations plus its imports' plainly
  visible providers, transitively (a plain import
  of a file that plain-imports another still sees
  that file's plain providers, as before), renamed
  names/pub-names selections included; alias
  imports contribute no plain providers. When the
  merged program declares the name more than once,
  the load restarts with the name pinned (the
  closure23r2 mechanism, now learned from plain
  references too) and the reference rewrites to
  its single visible provider's final declaration
  or to a scope-set name encoding exactly its
  visible providers, which the checker expands to
  those declarations alone. Collision forcing is
  respected: a provider whose declaration key
  (name and signature, or a second generic of the
  name) is already provided plainly — an own
  declaration over a colliding import, an earlier
  import over a later one — is reached qualified
  only and does not join the plain set. This
  covers defining and importing files, own
  overload sets against other files, function
  values, pipelines, explicit generic calls,
  shadowed parameters (locals stay local), macro
  bodies and contract clauses (below), and
  diamond imports. Diagnostics name the written
  base name, never a pinned/hidden/scope internal.
- **Macro bodies expand in their defining scope.**
  An exported macro body is rewritten into its
  defining file's scope: plain references bind
  that file's providers, qualified and alias
  declarations (`helper::pick`, `h::pick`,
  self-qualified) bind the import they name,
  sibling and imported macro invocations (plain,
  qualified, alias, renamed) bind hidden siblings
  carried with the macro, and reflection lookups
  bind the defining file's type. A names-only or
  renamed import therefore keeps working when the
  body uses a sibling macro, an unselected
  declaration (loaded under a deterministic hidden
  name the body binds), or reflection over an own
  or qualified type. Contract seed clauses are
  scoped the same way, so an inherited clause
  binds the defining file's declarations; a clause
  mentioning an unselected declaration is no
  longer dropped from a names-import seed.
- **Renamed re-export.** `pub import "lib.yev"
  { foo as bar, Box as Crate, twice as dbl };`
  re-exports the selected declarations under the
  renamed names: importers reach `bar` and
  `mid::bar`, `dbl!`, `Crate` and
  `field_count!(Crate<Int>)`. A renamed re-export
  collides and mangles like an own declaration,
  contributes its provider to plain scope, and
  formats as written. `pub import ... as alias`
  remains refused (below).
- **Annotations exact per overload.** Each
  annotation record is associated with its exact
  declaration (the record's span is the annotation,
  immediately before the declaration in the same
  file), so `@deprecated`, `@must_use` and
  `@allow(deprecated)` follow the overload
  actually selected — same-file concrete, generic
  and method overloads, associated functions, and
  the cross-file pinned/renamed/mangled/hidden
  cases. Method enforcement moved after overload
  selection. `override`/`final`/visibility marks
  on method overloads are exact the same way.
- **Purity post-selection.** `pure` validation
  judges the declaration actually selected at each
  call site (recorded during checking): plain,
  generic, qualified, associated and method calls,
  function values taken inside a pure function,
  and calls in guard-let/match-guard/defer/select
  and the other call-bearing forms. One pure
  overload no longer blesses its impure sibling,
  and the builtin-method allowance (`len`, `get`,
  ...) applies only when no user method was
  selected. A pure generic selected explicitly
  (`pick::<Int>(1)`) or by argument stays clean.
- **Reflection type arguments type-checked.** The
  written type arguments travel in a synthetic
  `$reflect$typecheck` wrapper and are resolved in
  the current type-parameter scope: unknown type,
  nested unknown, and wrong nested arity
  (qualified heads included) are diagnosed by
  name; valid builtin/nested/tuple/fn-type and
  generic-parameter arguments stay accepted, in
  const initializers, default values, contract
  clauses and macro bodies.
- **Formatter validates with imports.** `yevc fmt`
  (and LSP formatting, through the document URI)
  seeds the validation parse from the file's
  imports resolvable on disk: plain, qualified,
  alias and names-imported macros and reflection
  types format as written, idempotently, and the
  pub-names form is preserved. An unresolved
  import contributes nothing and the file still
  formats, unless it uses a macro or reflection
  type from that import (below).

## Remaining after this batch, by name

- **Plain imports** — `pub import "x" as alias;`
  (alias re-export) is still refused by the
  parser; only the names form re-exports. Pinning
  is learned per name with the existing restart
  cap (256 pinned/forced names); a program needing
  more distinct pinned names than the cap keeps
  the last-learned names unpinned. Plain scope is
  exact for free functions; plain type/const/macro
  name collisions keep the existing
  first-provider/mangling semantics.
- **Annotations** — annotations on trait methods
  remain unsupported by the parser (annotate the
  implementation), so dyn/param-bound dispatch
  has no trait-method record to enforce; the
  selected implementation's record governs direct
  calls exactly.
- **Purity** — there is no `pure` trait-method
  form, so a `dyn Trait` method call from a
  `pure fn` is refused unless it is a builtin
  method name with no user method selected;
  purity of a closure value received as a
  parameter is not tracked (calling it is refused,
  as before).
- **Reflection** — the plain form on a generic
  type (`field_count!(Box)`) remains accepted, as
  before; only a written instantiation's type
  arguments are type-checked.
- **Formatter** — an imported macro or reflection
  type from an import that does not resolve on
  disk is still refused by the validator (the
  file otherwise formats); package imports resolve
  through the same loader bindings as compilation.
- **Stage 9** — as left by closure23 merged; not
  repeated here.
- Blocked, untouched: `yev.net` runtime
  UTS #46/DNSSEC, `yev.device` / `yev.media`.
  Phone/device proof last.
