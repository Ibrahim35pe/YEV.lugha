# Closure batch 23 track C — plain-import / loader tails

Base `6084a04` (closure batch 22 merged), branch
`closure23-c`, worktree `~/workspace/yev-wt23c`.
Additions only, **no new std units**; local commit,
no push. Blocked tracks (`yev.net` runtime
UTS #46/DNSSEC, `yev.device`/`yev.media`) not
attempted. Phone/device proof last, as ordered.
The stage 9 package list in `docs/closure22-c.md`
is superseded by closure22-b merged and is not
repeated here.

Evidence: `scripts/check_closure23_c.py` —
**33/33** against a local registry fixture plus
plain file and workspace fixtures. Example:
`examples/closure23_c.yev`.
`cargo test --release` **137 passed**,
`cargo fmt --check` clean,
`cargo clippy --release` 6 warnings, none in
new code. Regressions, sequential:
`check_closure22_c.py` **22/22**,
`check_closure22_b.py` **53/53**,
`check_closure11_stage59.py` **36/36**,
`check_closure21_b.py` **33/37** and
`check_closure12_stage9.py` **32/34** (the
assertions closure22-b superseded, as recorded
there), `check_closure20_c.py` **70/71**,
`check_closure19_c.py` **86/87**,
`check_closure18_stage811.py` **79/80** (Studio
not built in this worktree),
`check_closure17_c.py` **53/55** (Studio absent,
plus the fmt tuple-pattern failure recorded
before this batch), `check_closure16_c.py`
**72/77** (as recorded by closure22-b), and
`check_closure16_e.py` **27/29**: one failure is
the colliding plain macro import closure22
superseded, the other is the imported-macro vs
local-declaration collision this batch supersedes
(the own declaration now wins the plain name and
the macro is reached qualified).

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This batch
closes the six plain-import remainders named in
`docs/closure22-c.md`; it does not close stage 9.

## Remaining before this batch

From `docs/closure22-c.md`, plain imports:

- A declaration colliding with the importing
  file's own declaration still duplicate-errors
  (only import-vs-import collisions mangle).
- A generic function and a non-generic overload
  of one name across plain file imports still
  duplicate-error.
- Two workspace members declaring one package
  name still resolve as the first member.
- A hyphenated package name's qualifier is its
  sanitized form (`core_lib::name` for
  `pkg:core-lib`).
- Reflection forms (`field_count!(T)` and
  friends) still take a plain type name only, so
  a second copy's reflection data is not
  separately reachable qualified.
- A qualified enum-variant pattern
  (`v2::Mood::Wild`) is not parser syntax in any
  import form.

## The six remainders, closed

- **Own-declaration collision** mangles the
  import, exactly like an import-vs-import
  collision: the importing file's own declaration
  keeps the plain name and the import is reached
  qualified (`v1::util_value()`, `v1::Box`,
  `v1::util_macro!(...)`, `v1::UTIL_TAG`,
  `field_count!(v1::Box)`). Detection is by exact
  declaration key after the importing file is
  harvested, so an own overload with different
  parameter types stays one overload set with the
  import, unchanged. A transitive importer's own
  declaration wins in that file while another
  file's plain import of the same target still
  binds it plain; an own collision inside an
  alias/names import target and beside a
  `pub import` re-export (plain own, qualified
  re-exported) work the same way. Implementation:
  the load restarts with the colliding entries
  forced to mangle, each restart forcing at least
  one more entry.
- **Generic + non-generic overload** across plain
  file imports is one overload set in either
  order: `pick(1)` binds the concrete overload,
  `pick("s")` the generic, `pick::<Int>(1)` the
  generic explicitly, and the qualified forms
  `a::pick::<Int>(1)` / `b::pick(1)` reach each
  file's overload. (At the base the simple plain
  form already resolved as an overload set; the
  qualified explicit-generic form was not parser
  syntax, and an own generic colliding with an
  imported generic duplicate-errored — both are
  closed and locked by checks here.)
- **Two workspace members declaring one package
  name** are distinct graph entries, like two
  path sources (closure22): renamed dependencies
  at two versions build and build `--locked`, a
  plain dependency binds the member whose version
  satisfies its requirement, a requirement
  several same-name members satisfy is refused
  by name (naming the member directories), and a
  path dependency disambiguates. Lockfile member
  pins may repeat a name; staleness compares the
  member multiset.
- **Hyphenated qualifier** is written as-is,
  beside its sanitized form: `core-lib::lib_value()`,
  `core-lib::lib_macro!(...)`, `core-lib::Box` in
  type position, `extends core-lib::LibBase`
  (contract/invariant chain included),
  `core-lib::Mood::Wild(n)` patterns, and
  `field_count!(core-lib::Box)`. A hyphenated
  import alias (`as my-lib`) and a hyphenated
  file-import directory (`my-dir::util_value()`)
  work the same way. The hyphenated form is
  written without spaces, so a subtraction whose
  right side is qualified (`core - lib::value()`)
  keeps its meaning.
- **Qualified reflection**: every form takes a
  qualified type — `field_count!(v2::Box)`,
  `field_names!(v2::Box)`, `has_field!(v2::Box, "b")`,
  `variant_count!(v2::Mood)`,
  `variant_names!(v2::Mood)`, `type_name!(v2::Box)`
  (reported as written) — through plain, alias,
  re-export and hyphenated qualifiers, and a
  names-renamed type reflects under its new name.
  A second copy's reflection data is separately
  reachable, and an own type shadows the plain
  reflection name while the qualified form still
  reaches the import.
- **Qualified enum-variant pattern** is parser
  syntax in every import form:
  `match v2::mood() { v2::Mood::Wild(n) => n, ... }`,
  enum-qualified `Mood::Wild(n)`, alias-qualified,
  hyphenated, nested in tuple patterns, and in
  `if let` / `let ... else`. The named owner must
  be the scrutinee's enum; a wrong owner is
  refused by name. Exhaustiveness counts the bare
  variant, as before.

## Audit tails also closed

- Qualified struct literal (`v2::Box { a: 2, b: 3 }`)
  and qualified struct/class patterns
  (`v2::Box { b: n, .. }`, `v2::Dog(d)`).
- Qualified generic type (`b::Box<Int>`, formatter
  included) and qualified generic call
  (`b::pick::<Int>(...)`).
- Qualified `impl`/`extension`/`companion`
  targets (`impl b::Box<Int>`, `extension b::Box`,
  `companion b::Box`), qualified trait names in
  bounds (`T: b::Show`), `implements b::Show`,
  `impl b::Show for C`, and `dyn b::Show`.
- Qualified references inside let-chain statement
  forms (`if let` / `while let` / `let ... else`
  patterns and values, local functions), which the
  alias rewrite previously skipped.
- An own macro no longer replaces a re-exported
  macro of the same name in the qualified view.

## Remaining after this batch, by name

- **Plain imports** — a qualified overload
  reference does not pin its file's overload when
  the arguments also match another file's overload
  of the same name (resolution is by argument
  types, concrete before generic, as for a plain
  call; the explicit-generic qualified form pins
  the generic). A names-import rename cannot be
  hyphenated (`{ foo as my-foo }` — a rename is a
  plain name, not a qualifier). Reflection takes
  a type name, not a generic instantiation
  (`field_count!(Box<Int>)`).
- **Stage 9** — as left by closure22-b merged;
  not repeated here.
- Blocked, untouched: `yev.net` runtime
  UTS #46/DNSSEC, `yev.device` / `yev.media`.
  Phone/device proof last.
