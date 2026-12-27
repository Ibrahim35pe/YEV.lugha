# Closure batch 22 track B — stage 9 only (package manager)

Base `8962177` (closure batch 21 merged), branch
`closure22-b`, worktree `~/workspace/yev-wt22b`.
Additions only, **no new std units**; local commit,
no push. Blocked tracks (`yev.net` runtime
UTS #46/DNSSEC, `yev.device`/`yev.media`) not
attempted. Phone/device proof last, as ordered.

Evidence: `scripts/check_closure22_b.py` —
**53/53** against a local registry fixture
(lock/build/test/add/update/remove/vendor/sbom/
audit end to end). Example:
`examples/closure22_b.yev` (runs).
`cargo test --release` **133 passed**,
`cargo fmt --check` clean, `cargo clippy --release`
8 warnings, none in new code. Regressions,
sequential: `check_closure21_b.py` **33/37** and
`check_closure12_stage9.py` **32/34** — every
failure is an assertion this batch supersedes
(optional dependencies now pin while disabled, so
"not pinned / stays out of the lock" no longer
holds; the normal graph still excludes them);
`check_closure18_stage811.py` **79/80**,
`check_closure19_c.py` **86/87**,
`check_closure20_c.py` **70/71** (Studio not built
in this worktree), `check_closure17_c.py` **53/55**
(Studio absent; a fmt tuple-pattern comment check
also fails — `fmt.rs` is untouched by this batch),
and `check_closure16_c.py` **72/77** (trace/cloud/
Studio as before, plus the two superseded
optional/dev lock assertions).

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This batch
closes the named stage-9 remainders below; it does
not close stage 9.

## Optional dependencies pinned, `lock --features`

The lock now pins the canonical pinned graph:
normal + dev + build + **every optional dependency,
enabled or not** (cargo-style), transitive optionals
included. A package reachable only through unenabled
optionals pins as

```
optional-dependency = "optlib 1.0.0 <entry-hash>"
optional-dependency-sha256 = "optlib <sha256>"
optional-dependency-signer = "optlib <key>"   (when signed)
```

Pin kind precedence is normal > dev > build >
optional; a package reachable in several scopes pins
once in the most visible kind. Lock writing,
`--locked` staleness, vendor, SBOM and audit all
compare against this canonical graph (default root
features), so a CLI-feature build neither rewrites
pin kinds nor finds the lock stale afterwards, and a
later `--locked` build without those features is
still current — the closure21 remainder.

`yevc lock [<project>] [--check] [--features a,dep/feat]
[--no-default-features]` validates the requested
feature set against the graph (unknown feature or
dependency refuses, lock untouched) and writes the
same canonical lock. `update`/`outdated` cover
optional dependencies (marked `(optional)`,
`"optional":true` in JSON, pinned current version
shown), and `vendor` carries them for offline
feature builds.

Behaviour change, deliberate (cargo semantics): an
optional dependency that cannot resolve — including
an exact-version conflict inside one compatibility
class with the normal graph — now fails
`lock`/`build`/`test` even if no feature enables it,
because the lock must pin it.

## Workspace dependency feature inheritance

Feature requests declared on `[workspace.dependencies]`
at the root are inherited by members declaring
`{ workspace = true }`, for normal, dev and build
declarations alike: member-side features union with
the root's, and `default-features = false` on either
side wins. A root `optional = true` is inherited too
(the member dependency becomes optional; enabling it
by a member `[features]` entry still needs the member
to declare it optional itself, since features are
validated at parse time before inheritance — CLI
`--features <name>` works either way).

## Build-dependencies

`[build-dependencies]` and host-matching
`[target.*.build-dependencies]` resolve and pin
build-only:

```
build-dependency = "buildtool 1.0.0 <entry-hash>"
build-dependency-sha256 = "buildtool <sha256>"
```

Root and transitive build-dependencies participate
(a registry package's build-dependencies pin too);
their feature requests are recorded apart from
normal/dev. Visibility is build-only in the cargo
sense: neither a normal build nor a test build may
import a build-only package (the loader now refuses
any `pkg:` import outside the graph-resolved visible
subset, which also covers dev/unenabled-optional
imports in tests). YEV has no build script for build
dependencies to serve yet, so there is no build-time
code execution or import surface for them — they
resolve, pin, vendor, and appear in
SBOM/audit/outdated/update/remove (`add --build`,
`remove --build`). A path-only build-dependency is
unpublishable, like a normal one; dev path-only
stays publishable.

## Registry dev/build dependency on the root itself

Allowed, as cargo allows it: a root package may
dev-depend (or build-depend) on a published version
of itself. It resolves the registry copy as a
dev/build-only package, pins marked, and tests may
import it; a normal build still cannot. A normal or
optional dependency on the root itself is still
refused as a self-dependency. In a workspace, a
member dev-depending on its own name still resolves
the local member (workspace shadowing), not the
registry.

## `add --path` and rename forms

```
yevc add <project> --path ../pathlib
yevc add <project> alias --path ../pathlib
yevc add <project> core ^1.0.0 --rename core1
yevc add <project> core2 ^2.0.0 --package core
yevc add <project> buildtool --build
```

`--path` resolves relative to the current directory
(falling back to project-relative), infers the name
from the path package's manifest when omitted,
writes the path-only form (`name = { path = "..." }`)
stored relative to the project when possible, and
renames (`package = "..."`) when the alias differs.
All forms resolve the full pinned graph before
writing anything, then refresh the lock.

## SBOM/audit include the dev graph, marked

SBOM (CycloneDX `yev:scope` property, SPDX
`yev:scope=` comment) and audit now cover the full
pinned graph: normal, dev, build and optional
components/findings are marked by scope, audit
reports per-scope counts (text and JSON), and
dev/build/optional lock pins count for audit drift
instead of being ignored. CycloneDX bom-refs and
SPDXIDs disambiguate repeated names (multiple
versions, a dev copy of the root) by scope/version.

## Resolver-v2 feature separation

Feature unification is per scope. A package's
normal feature set unions only normal dependents'
requests; the dev set unions normal + dev (a test
build sees both); build and optional sets union only
their own. So a feature requested only through a dev
(or build) declaration — e.g. dev-depending on
`shared` with `features = ["extra"]` where `extra`
enables its optional `deep` — pins `deep` as a
dev-dependency and does **not** enable it in the
normal graph: a normal build importing `deep` is
refused, a test build imports it at the pinned
version. Version unification still spans all scopes
(one lock resolution, as cargo).

## Remainders after this batch, by name

- **Stage 9** — non-host target dependencies
  (normal/dev/build, optional or not) are still
  validated and excluded rather than pinned for all
  platforms as cargo's lock does. No build script
  execution: build-dependencies have no import/code
  surface yet. A workspace-inherited optional
  dependency cannot be named by a member `[features]`
  entry unless the member also declares it optional
  (parse-time feature validation). SBOM dependency
  edges are name-keyed, so with several versions of
  one package an edge points at the first component
  of that name. Dev-dependencies of non-root
  packages still never participate (cargo's rule).
- **Plain imports** — unchanged from closure21:
  colliding plain *file* imports still
  duplicate-error; macros/contracts of a second
  version are not separately reachable; a re-export
  of a second version is mangled, not re-exported
  plainly; a third distinct entry under one alias
  still duplicates; two path/workspace sources of
  one package remain a single-version conflict.
- Blocked, untouched: `yev.net` runtime
  UTS #46/DNSSEC, `yev.device` / `yev.media`.
  Phone/device proof last.
