# Closure batch 22 track C — stage 9 plain-import / loader tails

Base `8962177` (closure batch 21 merged), branch
`closure22-c`, worktree `~/workspace/yev-wt22c`.
Additions only, **no new std units**; local commit,
no push. Blocked tracks (`yev.net` runtime
UTS #46/DNSSEC, `yev.device`/`yev.media`) not
attempted. Phone/device proof last, as ordered.

Evidence: `scripts/check_closure22_c.py` — **22/22**
against a local registry fixture plus plain file
fixtures. Example: `examples/closure22_c.yev`.
`cargo test --release` **132 passed**, `cargo fmt --check`
clean, `cargo clippy --release` 7 warnings, none in
new code. Regressions, sequential:
`check_closure21_b.py` **37/37**,
`check_closure12_stage9.py` **34/34**,
`check_closure11_stage59.py` **36/36**,
`check_closure20_c.py` **70/71**,
`check_closure19_c.py` **86/87**,
`check_closure18_stage811.py` **79/80** (the one
failure in each is `studio binary present` — Studio
is not built in this worktree),
`check_closure17_c.py` **53/55** (Studio absent,
and the fmt tuple-pattern failure reproduces
identically with the base binary),
`check_closure16_c.py` **73/77** (the same four
failures closure21-b recorded), and
`check_closure16_e.py` **28/29**: its one failure
is superseded by this batch — it asserted two
plain file imports exporting one macro name are
rejected, which is exactly the colliding plain
file import this batch mangles instead.

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This batch
closes the five plain-import/loader remainders
named in `docs/closure21-b.md`; it does not close
stage 9.

## How plain copies are assigned now

Every plain (`import "x";`) or re-export
(`pub import "x";`) target gets one global plain
assignment the first time any file plain-imports
it, in depth-first import order. The first copy of
a package — or the first file providing a
declaration — keeps the plain names, so
single-version programs are unchanged. A later
colliding copy is mangled under a unique prefix
instead of duplicate-erroring. Each importing file
binds its own unqualified references to the first
plain import in that file providing each name, and
reaches every plain import qualified as
`qualifier::name` (renamed dependency alias,
package name, or a file import's directory
qualifier), macros and contract owners included.

## The five remainders

- **Colliding plain file imports** mangle like
  package copies: `import "v1/util.yev"; import
  "v2/util.yev";` binds plain names to v1 and
  `v2::name` / `v2::macro!(...)` to v2; reversing
  the order swaps them; a transitive importer binds
  its own copy. Collision is declaration-based:
  overloaded functions with different parameter
  types across files stay one overload set, exactly
  as before. A third copy whose directory qualifier
  is taken gets a disambiguated qualifier
  (`v2_2::name`).
- **Macros and contracts of a second version** are
  separately reachable: `core2::core_macro!(...)`
  (a sibling-macro invocation inside it binds the
  second copy), and `class Fast extends
  core2::CoreBase` inherits the second version's
  precondition/postcondition and invariant chain,
  while plain `extends CoreBase` still binds the
  first version. Synthetic contract/invariant names
  rename with their owner, so two copies never emit
  identical synthetic declarations.
- **`pub import` re-export of a second version** is
  plainly re-exported: an importer with no earlier
  provider binds the plain name (and plain macro)
  to the re-exported copy; with an earlier copy
  plain, `reexporter::name` and
  `reexporter::macro!(...)` reach it. An alias
  import of the re-exporter reaches the re-exported
  declarations as `alias::name` too.
- **A third distinct entry under the same alias**
  (app binds `core2` to core 2.x, a dependency binds
  `core2` to core 3.x) gets a disambiguated mangled
  prefix — no duplicate mangled names — and the
  dependency's own plain references, qualified
  `core2::` references, and macros all bind its
  3.x copy.
- **Two path/workspace sources of one package**
  coexist as distinct graph entries: two path
  dependencies at two versions, one version from
  two trees, and a path dependency beside a
  workspace member, through `build` and
  `build --locked` (local sources are not pinned
  by digest, as before). A registry requirement
  satisfied by exactly one local source joins it;
  satisfied by several, it is refused by name
  rather than silently picking a tree; satisfied
  by none, it resolves from the registry as a
  further distinct entry. A dev-only local source
  no longer marks a normal local source of the
  same name+version dev-only (dev-only identity
  carries the directory).

## Remainders after this batch, by name

- **Stage 9** — the other closure21-b remainders
  stand: optional dependencies no enabled feature
  names are still not pinned in `yev.lock`;
  `lock --features` is not offered; feature
  requests on `[workspace.dependencies]` are not
  inherited; no build-dependencies section; a
  registry dev-dependency on the root package
  itself is refused; `add` has no `--path`/rename
  form; SBOM/audit still report the normal graph;
  feature unification is resolver-v1 style.
- **Plain imports** — a declaration colliding with
  the importing file's own declaration still
  duplicate-errors (only import-vs-import
  collisions mangle); a generic function and a
  non-generic overload of one name across plain
  file imports still duplicate-error; two workspace
  members declaring one package name still resolve
  as the first member (path-beside-workspace and
  path-beside-path are the closed forms); a
  hyphenated package name's qualifier is its
  sanitized form (`core_lib::name` for
  `pkg:core-lib`); reflection forms
  (`field_count!(T)` and friends) still take a
  plain type name only, so a second copy's
  reflection data is not separately reachable
  qualified, and a qualified enum-variant pattern
  (`v2::Mood::Wild`) is not parser syntax in any
  import form.
- Blocked, untouched: `yev.net` runtime
  UTS #46/DNSSEC, `yev.device` / `yev.media`.
  Phone/device proof last.
