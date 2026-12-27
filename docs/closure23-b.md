# Closure batch 23 track B — stage 9 only (package manager)

Base `6084a04` (closure batch 22 merged), branch
`closure23-b`, worktree `~/workspace/yev-wt23b`.
Additions only, **no new std units**; local commit,
no push. Blocked tracks (`yev.net` runtime
UTS #46/DNSSEC, `yev.device`/`yev.media`) not
attempted. Phone/device proof last, as ordered.

Evidence: `scripts/check_closure23_b.py` —
**38/38** against a local registry fixture plus the
Studio lock viewer over HTTP (target pinning,
vendor/SBOM/audit/outdated/update/remove/add,
multi-version SBOM edges, workspace-inherited
optional + publish rewrite, build scripts:
approval/env-clearing/permissions/timeout, Studio
build/optional pins). Example:
`examples/closure23_b.yev` (runs).
`cargo test --release` **138 passed** (one closure16
unit assertion updated: target-section inheritance
is now recorded target-keyed for every platform),
Studio `cargo test --release` **22 passed**,
`cargo fmt --check` clean (both crates),
`cargo clippy --release` 6 warnings, none in new
code (Studio clippy 2 pre-existing in designer).
Regressions, sequential: `check_closure22_e.py`
**44/44**, `check_closure20_b.py` **57/57**;
`check_closure21_b.py` **33/37** and
`check_closure12_stage9.py` **31/34** — every
failure is an assertion this or the previous batch
supersedes (optional dependencies pin while
disabled; a non-host target dependency now pins for
its platform, so an unresolvable windows dependency
fails the lock instead of being ignored);
`check_closure22_b.py` passes 17 checks then stops
at its superseded assertion that a windows
build-dependency (`ghost`, unpublished in its
fixture) stays out of the lock — it now must
resolve and pin, as cargo's lock does.

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This batch
closes the named stage-9 package remainders below;
it does not close stage 9.

## Remaining before this batch

From `docs/closure22-b.md`, stage 9:

- Non-host target dependencies (normal/dev/build,
  optional or not) were validated and excluded
  rather than pinned for all platforms as cargo's
  lock does.
- No build-script execution: build-dependencies had
  no import/code surface.
- A workspace-inherited optional dependency could
  not be named by a member `[features]` entry unless
  the member also declared it optional.
- SBOM dependency edges were name-keyed, so with
  several versions of one package an edge pointed at
  the first component of that name.
- Dev-dependencies of non-root packages never
  participate — to declare as cargo's rule if
  correct, not a remainder.

Audit tails found in this batch (all closed below):
target-only declarations were invisible to
`add`/`remove`/`update`/`outdated`, unvalidated in
manifest/publish checks, and unmarked in
audit/SBOM; `{ workspace = true }` under a target
section did not inherit; publishing a workspace
member copied `{ workspace = true }` verbatim to
consumers; the Studio lock viewer did not parse
`build-dependency`/`optional-dependency` pins
(closure22-b) at all.

## Non-host target dependencies pinned for all platforms

The canonical pinned graph now includes every
non-host target declaration — normal, dev, build,
optional or not, root and transitive — in target
scopes (`target-normal`/`target-dev`/`target-build`/
`target-optional`) that no build subset contains, so
they pin in `yev.lock` under the ordinary kind lines
(`dependency`/`dev-dependency`/`build-dependency`/
`optional-dependency`, with `-sha256`/`-signer`) and
stay invisible to builds and tests on this host.
One lock serves every platform, cargo-style; vendor
carries the target graph, SBOM/audit mark target
scopes (audit counts target-only pins, text and
JSON), `outdated` lists target rows (`(target)`,
`"target":true`, pinned current version), `update`
rewrites the exact target section (quoted
`cfg(...)` included), `remove` drops a target-only
declaration and its pin, and

```
yevc add <project> ghost --target windows
yevc add <project> winbuild --dev --target cfg(windows)
```

writes the target section and pin (unknown targets
refuse; a host-target dev/build form duplicating a
plain declaration refuses). Manifest validation
covers non-host declarations; a path-only target
normal/build dependency is unpublishable like a
normal one (target dev path-only stays publishable,
stripped like dev).

Behaviour change, deliberate (cargo semantics): a
non-host target dependency that cannot resolve now
fails `lock`/`build`/`test`, because the lock must
pin it for its platform. The closure22-b check
asserting a windows build dependency stays out of
the lock is superseded by this.

## Build scripts: build-dependencies get a code surface

The documents require it: spec §15.2 lists
`scripts/plugins` (build tasks or plugins, isolated
environment, explicit approval), §14.2 bars macros
from free network/device access during build without
a declared build plugin, §15.3 bars plugins from
unauthorized commands and environment secrets. So a
package may declare a build script, three equivalent
forms (conflicting declarations refuse):

```toml
[package]
build = "build.yev"
# or [build] script = "build.yev"
# or [scripts] build = "build.yev"

[build-dependencies]
buildtool = "^1.0.0"

[build]
permissions = ["env"]
```

The script is a YEV program with `main`; it imports
`pkg:` packages from the build-dependency subset
only (declared build requirement picks the version,
build path wins over a normal path of the same
alias; normal/dev/optional packages refuse, and a
normal build still cannot import a build-only
package). Scripts of the build targets and of
normal/dev/build-visible resolved packages run in
dependency order before the entry compiles, so
generated files exist for the entry to import;
optional-only and non-host target packages never run
a script on this host.

Safety model, per §15.2/§15.3: nothing runs without
explicit approval — `yevc build|run|test
--allow-build-scripts` (or `YEV_ALLOW_BUILD_SCRIPTS=1`);
without it the build refuses first, naming each
script and its permissions. The environment is
cleared (only `YEV_BUILD_OUT_DIR`,
`YEV_BUILD_MANIFEST_DIR`, `YEV_BUILD_PACKAGE_NAME`,
`YEV_BUILD_PACKAGE_VERSION`, `YEV_BUILD_TARGET`,
`YEV_BUILD_FEATURES` are set, so parent secrets are
not visible), stdin is closed, the working directory
is the output directory
`build/build-out/<name>-<version>/`, output is
captured and echoed prefixed, a timeout
(`YEV_BUILD_SCRIPT_TIMEOUT_MS`, default 60 s) kills
the script, and a nonzero exit fails the build.
Declared `[build] permissions` gate capabilities by
static scan of the script and its imported build
packages' entries: default grant is `log` +
`storage-write`; `network`, `storage-read`, `env`,
`clock` must be declared (unknown permissions refuse
at parse time); `extern`/`unsafe`/`input`/`device_*`
are always refused. `yevc audit` surfaces every
declared build script and its permissions (missing
script is an error) before any build runs it.

Named limitation: this is approval + cleared
environment + output-directory isolation + timeout +
static permission gate, not OS-level sandboxing (no
seccomp/namespace/chroot), and the permission scan
covers the script and imported package entries, not
plain file imports a build package makes. Approval
is therefore a trust decision; OS sandboxing remains
hardening for a later batch. Generated output is
imported by file path (e.g.
`../build/build-out/app-0.1.0/generated.yev`); there
is no automatic include wiring beyond
`$YEV_BUILD_OUT_DIR`.

## Workspace-inherited optional named by member features

A member may now name a workspace-inherited optional
dependency in `[features]` without declaring it
optional itself:

```toml
# workspace root
[workspace.dependencies]
optlib = { version = "^1.0.0", optional = true }
# member
[dependencies]
optlib = { workspace = true }
[features]
useopt = ["dep:optlib"]
```

Inherited names seed parse-time feature validation;
after inheritance the manifest is re-validated, so a
feature naming a root-non-optional inherited
dependency still refuses, and a member-declared
`optional = true` stays optional. `{ workspace =
true }` under `[target.<name>.*-dependencies]` now
inherits too (requirement, rename, root-relative
path, features/default-features, optional).
`{ workspace = true }` outside a workspace refuses
by name instead of resolving `*`. Publishing a
workspace member rewrites inherited declarations
explicit in the published copy (requirement,
features, default-features, optional, rename; path
stripped), as cargo does, so consumers never see
inheritance they cannot resolve.

## SBOM edges version/scope-keyed

SBOM dependency edges are keyed by the resolved
component's (name, version, scope), not by name: the
edge target is the resolved package whose version
satisfies the declaration, tie-broken by declaration
class scope, then highest version. With `core 1.0.0`
and `core 2.0.0` both in the graph, `usescore1`
(depends `core ^1.0.0`) edges to `core@1.0.0` and
`usescore2` to `core@2.0.0`, in CycloneDX
`dependsOn` and SPDX relationships alike; root and
transitive edges include target declarations, and
bom-ref/SPDXID collisions disambiguate by digest.

## Studio lock viewer parses build/optional pins

The Studio package viewer now parses
`build-dependency`/`optional-dependency` lock lines
and their `-sha256`/`-signer` pins as build/optional
rows, exactly like dev pins: checksum and signer
land on the row, supplied verify bundles check
against them, orphan/conflicting/malformed pins are
diagnostics, and a manifest `optional = true`
requirement annotates as `optional` (target form
`target-optional`), not direct.

## Dev-dependencies of non-root packages: declared, not a remainder

Verified correct and declared: dev-dependencies of
non-root packages never participate in a consumer's
graph — not pinned, not in SBOM/audit/vendor — which
is cargo's rule (dev-dependencies are for the
package's own tests/examples/benches and are stripped
on publish). The check script proves it: `platlib`
dev-depends on `windev`, and a consumer's lock pins
its target normal/build graph but never `windev`.

## Remainders after this batch, by name

- **Stage 9** — the five closure22-b package
  remainders above are closed; dev-dependencies of
  non-root packages are declared cargo rule, not a
  remainder. Remaining package hardening, named:
  build scripts have no OS-level sandbox and the
  permission scan does not cover plain file imports
  of a build package; generated build output has no
  automatic include wiring beyond
  `$YEV_BUILD_OUT_DIR` + file import.
- **Plain imports** — unchanged from closure22
  (outside this track): colliding plain *file*
  imports still duplicate-error; macros/contracts of
  a second version are not separately reachable; a
  re-export of a second version is mangled, not
  re-exported plainly; a third distinct entry under
  one alias still duplicates; two path/workspace
  sources of one package remain a single-version
  conflict.
- Blocked, untouched: `yev.net` runtime
  UTS #46/DNSSEC, `yev.device` / `yev.media`.
  Phone/device proof last.
