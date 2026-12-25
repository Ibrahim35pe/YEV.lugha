# YEV package manager completion (deepen wave 9, track 4)

Declared criteria, what is implemented against them, and the honest
gaps. Baseline before this wave: exact-version dependencies only,
local + HTTP/TLS registry with Ed25519 signing, publish/yank/audit
(wave 7, `docs/REGISTRY.md`), `add`/`remove`/`update`/`lock`, an
FNV-entry-hash lockfile that `build` rewrote without verifying.

## Declared criteria (cargo / npm / pub parity subset)

1. **Semver requirements.** A dependency value is a requirement:
   exact `1.2.3` (the historical YEV meaning, unchanged), `=1.2.3`,
   caret `^1.2.3` (incl. the `0.x` rules), tilde `~1.2.3`/`~1.2`/`~1`,
   comparisons `>=1.2.0, <2.0.0` (comma/space AND), partials `1.2`,
   `1`, wildcards `1.2.x`, `1.x`, `*`. Resolution picks the highest
   published version satisfying **all** requirements on that package
   in the graph (direct + transitive unification); an unsatisfiable
   set is an error naming every requirement and who required it.
   Precedence is real semver: `1.0.0-alpha < 1.0.0-alpha.1 <
   1.0.0-alpha.beta < 1.0.0-beta < 1.0.0-beta.2 < 1.0.0-beta.11 <
   1.0.0-rc.1 < 1.0.0`; build metadata (`+build`) does not affect
   precedence. A prerelease version only matches a requirement that
   itself mentions a prerelease of the same `major.minor.patch`
   (npm rule), and "latest" (bare `add`, `update`, undeclared import)
   is the highest **stable** version, falling back to the highest
   prerelease only when no stable version exists. Yanked versions
   stay excluded as before.
2. **Lockfile integrity.** `yev.lock` v2 pins, per dependency, the
   exact version, the entry FNV hash (kept for compatibility), a
   SHA-256 package digest over the canonical payload (name, version,
   entry, entry hash, every file's SHA-256/size), and the signer key
   when signed; plus the root entry SHA-256. A lock pin that still
   satisfies every requirement is what resolution uses (builds do
   not drift to newer versions on their own). `build` verifies an
   existing lock against the resolved packages before building: a
   tampered hash/signer for a pinned version fails the build and the
   lock is **not** silently rewritten. `yevc build <dir> --locked`
   additionally fails when the lock is missing or stale and never
   rewrites it; `--frozen` is `--locked --offline`. `lock --check`
   distinguishes tampered from merely stale. Old (v1) locks still
   parse, are verified on their FNV pins, and are upgraded on the
   next unlocked build/`lock`.
3. **Workspaces.** A root `yev.toml` with `[workspace] members =
   ["crates/a", ...]` (single- or multi-line array; the root may
   also be a package, or virtual). Members depend on each other by
   name (requirement must match the member's version) or by
   `name = { path = "../a" }` / `{ version = "^1.0", path = "../a" }`
   path dependencies, resolved from the local tree in preference to
   any registry. One shared `yev.lock` at the workspace root covers
   the union of all members' external dependencies. `yevc build
   <root>` builds every member; building a member uses the shared
   lock and sibling sources and writes no member lock. `lock`,
   `update`, `outdated`, and `vendor` run from a member act on the
   workspace. Member names must be unique; nested workspaces and
   member paths escaping the root (`..`, absolute) are refused.
4. **Offline vendor directory.** `yevc vendor [<project>] [--out
   <dir>]` copies the full resolved graph (transitive included,
   workspace/path packages excluded — they are already local) into
   `vendor/` in registry layout with a `.yev-vendor.json` manifest
   (name, version, SHA-256 digest, signer per package), verifying
   each package before and after the copy. A project (or workspace
   root) `vendor/` with that marker, or `$YEV_VENDOR`, is a
   resolution source that takes precedence over the network
   registry; a vendored package that fails verification fails the
   build instead of falling through to the network. `YEV_OFFLINE=1`
   / `build --offline` forbids network fetches (vendor, local
   registry, and the verified HTTP cache still work). Publishing
   never includes `vendor/`.
5. **`update` / `outdated` with correct semver.** `yevc outdated
   [<project>] [--json]` reports per direct dependency: requirement,
   current (locked), wanted (highest satisfying the requirement),
   latest (highest stable published). `yevc update [<project>]
   [<name>]`: exact dependencies move to the latest stable version
   (manifest rewritten, the historical behaviour — but never to a
   prerelease); ranged dependencies keep their requirement and move
   only the lock pin to the wanted version; path/workspace
   dependencies are left alone. Everything resolves before any file
   is written, so a failure leaves the project unchanged.
   `yevc add <project> <name> [<requirement>]`: no requirement adds
   `^<latest-stable>`; a requirement is resolved and recorded as
   written.
6. **Declared imports.** A project build refuses a `pkg:` import
   that no manifest in the graph declares (it could not be pinned);
   `yevc check <file>` still resolves undeclared imports at the
   latest stable version for ad-hoc use. An explicitly configured
   registry is authoritative: a package present there but tampered,
   symlinked or yanked fails resolution instead of falling through
   to another registry that might serve different bytes.
7. **Path/symlink safety (probed defects).** Package names and
   versions remain single path components. Additionally: a registry
   `<name>` or `<name>/<version>` directory that is a symlink is
   refused (previously a symlinked version dir escaped the registry
   and its outside code was built); a legacy package entry that is a
   symlink is refused; vendoring refuses symlinked sources and will
   not delete a non-vendor directory; duplicate dependency keys in
   `yev.toml` are an error instead of silently overwriting.
8. **Additions only.** Exact-version manifests, the local/HTTP/TLS
   registry protocols, signing, yank, and audit keep working
   unchanged; wave-7 registry checks still pass.

## Classification

**Complete against the declared criteria above**, verified by
`scripts/check_deepen9_pkg.py` (56 end-to-end checks in temp dirs:
requirement forms, unification/conflicts, lock pinning and
tamper refusal, `--locked`/`--frozen`, outdated/update, vendor
offline build with the registry deleted, workspace build-all and
shared lock, path dependencies, symlink/traversal/duplicate
refusals), 5 new unit tests in `src/tools.rs` (`pkg9_tests`:
semver precedence chain, requirement table, lockfile parsing,
manifest parsing), and the pre-existing suites still passing:
`cargo test` 74/74, registry7 e2e 32/32, https registry e2e
10/10, HTTP registry/Studio e2e, tools spec e2e, tools2 CLI e2e,
check_m7, check_m9.

Defects found by probing and fixed: `update`/latest chose
prereleases over stable releases (numeric version key); `build`
silently rewrote a tampered lockfile; a symlinked registry
version directory escaped the registry and its outside code was
built; duplicate dependency keys silently overwrote; the import
loader re-resolved transitive imports against only the importer's
requirement, ignoring graph unification (found by the new check).

**Partial / not claimed** — a production package manager also
needs, and this wave does not provide:

- hyphen ranges (`1.2.3 - 2.3.4`), `||` alternation, dist-tags;
- `[workspace.dependencies]` inheritance, dev/build/target-specific
  dependencies, features/optional dependencies;
- multiple versions of one package in a single graph (one version
  is unified; unsatisfiable sets are errors);
- a hosted public registry (deployment, as in wave 7) and
  lockfile/vendor support in the Studio UI;
- `yevc check <file>` resolves undeclared imports at latest
  stable without a lock (project builds require declaration).

Spec chapter 15 therefore remains **partial** overall; the
package-manager slice declared here (requirements, lockfile
integrity, workspaces, vendor/offline, update/outdated) is
complete against these criteria.
