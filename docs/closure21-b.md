# Closure batch 21 track B — stage 9 only (package manager)

Base `e815c2f` (closure batch 20 merged), branch
`closure21-b`, worktree `~/workspace/yev-wt21b`.
Additions only, **no new std units**; local commit,
no push. Blocked tracks (`yev.net` runtime
UTS #46/DNSSEC, `yev.device`/`yev.media`) not
attempted. Phone/device proof last, as ordered.

Evidence: `scripts/check_closure21_b.py` —
**37/37** against a local registry fixture
(publish → lock/build/test/run/add/update/remove/
vendor end to end). Example:
`examples/closure21_b.yev`. `cargo test --release`
**128 passed**, `cargo fmt --check` clean,
`cargo clippy --release` 7 warnings, none in new
code. Regressions, sequential:
`check_closure12_stage9.py` **34/34**,
`check_closure17_c.py` **54/55**,
`check_closure18_stage811.py` **79/80**,
`check_closure19_c.py` **86/87**,
`check_closure20_c.py` **70/71** (the one failure
in each is `studio binary present` — Studio is not
built in this worktree), and
`check_closure16_c.py` **73/77**: trace and cloud
h2 failures reproduce identically with the base
binary, Studio is absent, and
`pkg target dev-dependencies parse, excluded from
build` is superseded by this batch — it asserted
dev-dependencies stay out of `yev.lock` and named
dev packages that do not exist in its registry,
which now correctly fail resolution (see below).

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This batch
closes the three named stage-9 remainders below;
it does not close stage 9.

## Dev-dependencies in `yev.lock`, `--locked` honoring

The lock now pins the full graph, as cargo's does:
roots' dev-dependencies (plain, host-matching
`[target.*.dev-dependencies]`, workspace-inherited,
renamed, path/workspace) and their transitive graph
resolve together with the normal graph — one
version/feature unification spanning both — and
packages reachable only through dev edges pin as

```
dev-dependency = "helper 1.1.0 <entry-hash>"
dev-dependency-sha256 = "helper <sha256>"
dev-dependency-signer = "helper <key>"   (when signed)
```

A package also in the normal graph pins once,
normally. Dev-dependency declarations now record
their `features`/`default-features` requests (kept
apart from normal declarations, so a dev
declaration cannot change a normal build's
unification) and `optional = true` dev-dependencies
join only when an enabled root feature names them.

Honoring, end to end in the check:

- `yevc lock` / `lock --check`, `build`, `test`,
  `update`, `add`, `vendor` all resolve the full
  graph; `build`/`test --locked` (new for `test`,
  with `--offline`/`--frozen`) refuse a missing or
  stale lock, where staleness now includes dev pins
  added, removed, moved, or reclassified
  normal↔dev-only. A newer published dev version
  does not move a locked build or test.
- A normal build still cannot import a dev-only
  package: the build sees only the normal subset,
  and the loader honours dev pins only in test
  builds. `yevc test` loads imports at the
  full-graph resolved versions and refreshes the
  lock like a build (unless `--locked`).
- `update [<name>]` covers dev-dependencies
  (exact dev requirements rewrite in
  `[dev-dependencies]`), `outdated` lists them
  marked `(dev)` (`"dev":true` in JSON), `vendor`
  carries the dev graph for offline tests, and
  `remove [--dev]` drops the declaration and its
  pin (re-marking the pin dev-only when the package
  is still needed only as a dev-dependency).
- Workspace members' dev-dependencies pin in the
  shared workspace lock.

Behaviour change, deliberate: a project whose
dev-dependencies cannot resolve now fails
`build`/`lock`/`test` even if nothing imports them,
because the lock must pin them (cargo semantics).
Dev-dependencies of non-root packages still never
participate.

## Plain-importing two versions of one package

Plain (`import "pkg:x";`) and re-export imports of
a package already plain-loaded from a different
entry — another version, or the same version from
another source — no longer collide on declaration
names. The first plain copy keeps the plain names,
so single-version programs are unchanged. The
later copy is mangled:

- Renamed dependency (`core2 = { package = "core",
  version = "^2.0.0" }`, plain-imported as
  `pkg:core2`): declarations mangle under the alias
  and the importer reaches them qualified —
  `core2::core_value()`, `core2::CoreBox` in type
  position, `core2::CORE_TAG` — while unqualified
  names keep binding the first copy. Reversing the
  import order swaps which version is plain.
- Import naming the package itself (the transitive
  case: `mid1` plain-imports core 1.x, `mid2`
  plain-imports core 2.x): the second copy mangles
  under a hidden versioned prefix and that
  importer's own unqualified references are
  rewritten to it, so each importer binds its own
  version. Two importers of the second version
  share one mangled copy. Nested through renamed
  deps (`wrap1`/`wrap2`, each plain-importing its
  own core) works the same way.
- Structs, enums, consts, type aliases, classes,
  actors and traits mangle with the functions;
  references inside the mangled copy and in the
  importer's own items (types, struct literals,
  patterns, impls) follow. A name the importer
  itself declares stays plain and wins.

## Requesting features on a dependency from the CLI

`--features dep/feature` and weak
`--features dep?/feature` (closure16, build only)
now work on `build`, `test` and `run`, including
naming a dev-dependency in a test build
(`test --features featlib/extra` pins the enabled
dev graph as dev-only). Strong enables an optional
dependency and requests the feature; weak alone
enables nothing; an unknown dependency is refused
by name. `test`/`run` also gained
`--locked/--offline/--frozen/--no-default-features`
parity with `build`.

Persisted form, new:

```
yevc add <project> featlib --features extra
yevc add <project> optlib --dev --features extra
yevc add <project> deep --optional
yevc add <project> lib --no-default-features
```

`add` resolves the full graph with the request
before writing anything — an unknown feature
refuses with `yev.toml`/`yev.lock` untouched — then
writes the declaration (preserving existing inline
keys such as `package`/`path`) and refreshes the
lock, dev pins included.

## Remainders after this batch, by name

- **Stage 9** — optional dependencies no enabled
  feature names are still not pinned in `yev.lock`
  (cargo pins all optionals), so a CLI-feature
  build's lock is stale for a later `--locked`
  build without those features (pre-existing);
  `lock --features` is not offered. Feature
  requests declared on `[workspace.dependencies]`
  at the root are not inherited. No
  build-dependencies section. A registry
  dev-dependency on the root package itself is
  refused. `add` has no `--path`/rename form.
  SBOM/audit still report the normal graph (audit
  ignores dev pins rather than calling them drift).
  Feature unification is resolver-v1 style: a
  dev-requested feature on a normal package can
  enable its optional dependency in the normal
  graph.
- **Plain imports** — colliding plain *file*
  imports (non-`pkg:`) still duplicate-error;
  macros and contract declarations are harvested
  before loading and are not mangled, so a second
  version's macros/contracts are not separately
  reachable (alias import remains the route); a
  re-export (`pub import`) of a second version is
  mangled, not re-exported plainly; a third
  distinct entry of the same package under the same
  alias still duplicates the mangled names; two
  path/workspace sources of one package remain a
  single-version graph conflict.
- Blocked, untouched: `yev.net` runtime
  UTS #46/DNSSEC, `yev.device` / `yev.media`.
  Phone/device proof last.
