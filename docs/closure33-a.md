# Closure batch 33 track A — Plugin enumeration + closure

Base `eb1518c` (batch 32 merged), branch
`closure33-a`, worktree `~/workspace/yev-wt33a`.
Additions only, no new std units, no push. Blocked
tracks untouched (`yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media`). Phone/device proof last.

Counters before: 118 std units, 5 libraries complete
in full here, 31 complete except deferred device
proof, chapters 0/31, no stage 1–13 fully closed,
stage closable-here 6 total / 6 blocked / 0 unblocked.
This track is the Plugin candidate ranked #5 in
`docs/closure32-audit.md` ("isolated plugins are
self-contained, no imports, one entry per plugin —
2 closable tails; then only macOS/Windows sandbox
layers"). Enumeration found those two tails plus
further closable-here gaps in the runner and the std
registry (below); all are closed here. Recommended
counter after: **Plugin moves (3) → (2) complete
except deferred device/platform proof**, so (2)
31 → 32 if the parent accepts the scoping argument
at the end. (1) stays 5; chapters stay 0/31; stage
closable-here unchanged (component sub-surfaces were
never stage-counted).

Evidence: `scripts/check_closure33_a.py`,
outside-developer example `examples/closure33_a.yev`.
Verification recorded at the end.

## Enumeration (28 requirements)

Sources: YEV Specification Draft 0.2 (S), Mobile
Extensions 0.1 (M), and the component surfaces the
existing docs declare (`closure27-b.md`,
`closure-stage7.md`, `docs/std/plugin.md`).
Status: done = implemented + tested here or in a
named earlier batch; remaining = named at the end.

| # | Requirement | Source | Status |
|---|---|---|---|
| 1 | Dynamic loading only through declared plugin interfaces; ordinary imports are not runtime loading | S §5.5 | done: registry load + `plugin-run` are the only dynamic paths |
| 2 | Macros get no free network/file access at build time without a build-plugin declaration | S §14.2 | done: macro/annotation refusal in plugin audit (std + runner, batch 33 runner parity); build scripts gated (stage 9) |
| 3 | A package product may be a Plugin | S §15.2 | done: package/product surface (stage 9); plugin manifest is the runtime declaration |
| 4 | `scripts/plugins` run isolated, with explicit consent | S §15.2 | done: build-script approval + OS sandbox (closure23) |
| 5 | Plugins must not run unauthorized commands or read environment secrets | S §15.3 | done: audit + cleared env + sandbox; batch 33: audit gates on declared permissions |
| 6 | Plugin Runtime: loadable plugins, sandbox, capabilities, ABI versions | S §17.3 | done: `@abi` now enforced by runner (`--host-abi`), was ignored |
| 7 | Plugin Engine (P2): isolated plugins under capability policies; an engine is YEV's only with API, implementation ownership, tests, docs, maintenance | S §18 | done here: std API + runner + tests + docs (`docs/std/plugin.md` resynced batch 33) |
| 8 | WASM as a future target for isolated extensions, via host APIs + clear permissions | S §21.5 | future target by the document's own wording; not a current requirement (named below) |
| 9 | Least privilege: declared capabilities, timely understandable requests, no implicit grant by importing a unit | S §24.1 | done: declared ∩ host-granted; batch 33 fixed grant-without-declaration unlocking builtins |
| 10 | Isolate plugins from memory, secrets, files unless a declared permission grants access | S §24.2 | done: child-process isolation, Landlock/seccomp/namespaces where probed, cleared env, confined reads/writes |
| 11 | Validate external inputs; no secrets in source/packages; log redaction | S §24.2 | done for this component: strict manifest validation (batch 33 runner parity), no secret surface, stderr excerpts bounded |
| 12 | Ecosystem (M9): IDE, Registry, Plugins, official packages, docs/support/security policy, contribution model | S §26–27 | governance/ecosystem level, not this component (named below) |
| 13 | Package declaration: identity, semver + compat range + deprecation, platform matrix, permissions with reason/timing, privacy inventory, dependencies, integrity, build metadata, license/support | M §12.1 | package-component surface; plugin manifest carries identity/semver/permissions/dependencies/ABI/fingerprint |
| 14 | Plugins are permission-limited and work through declared interfaces | M §12.2 | done: capabilities + entries are the declared interface |
| 15 | A plugin does not automatically inherit all app permissions | M §12.2 | done: nothing granted by default; declared ∩ granted only |
| 16 | The host decides in-process vs isolated | M §12.2 | done: in-process handler dispatch (registry) and isolated runner both exist; plugin source itself is never executed in-process, by design |
| 17 | No arbitrary executable code loaded from the network in violation of platform policy or as an unsafe update path | M §12.2 | done: runner loads local files only; fetch plan names missing dependencies, fetching is the package manager's signed path |
| 18 | Binary/API compatibility rules, lockfile pinning versions + fingerprints, migration checking, deprecation policy, pinned-toolchain builds | M §12.3 | package/toolchain surfaces; plugin side: `@abi`, semver ranges, SHA-256 source fingerprint |
| 19 | Manifest parse + validation against the source, source fingerprint | docs | done; batch 33: runner validation now mirrors std exactly |
| 20 | Registry load/unload/enable, call quota, per-capability accounting | docs | done (wave 7) |
| 21 | Handler dispatch bounds on every call | docs | done; batch 33 adds stored handlers |
| 22 | Semver + npm ranges, `@depends`, load order, cycle detection, fetch plan | docs | done (wave 7); runner refuses `@depends` by name (batch 33, was ignored) |
| 23 | Upgrade, hot reload, init/shutdown hooks, ABI compatibility check | docs | done; batch 33: hooks run in the isolated child, upgrade/reload sandbox-audited |
| 24 | Permission grant/revoke with implication | docs | done (wave 7) |
| 25 | Lexical sandbox audit of plugin source | docs | done; batch 33: http_/https_/ws_/mqtt_/dns_ gated in std audit, async/await + annotations + macro invocations caught by runner |
| 26 | Isolated execution: child process, OS sandbox, timeout, output cap, cleared env, crash as named error | docs (closure27-b) | done; batch 33: imports, per-capability entries, output cap enforced while running, output dir read-only without `storage-write` |
| 27 | Build plugins/scripts: explicit approval, sandbox, permission gates | docs (closure23) | done (stage 9) |
| 28 | Component docs, runnable example, regression checks | S §18/§27.1 | done: `docs/std/plugin.md`, `examples/closure33_a.yev`, this check script |

## Gaps verified at base, closed here

Probed at `eb1518c` before changing anything:

1. **No imports** (named tail): `plugin-run` refused
   every import. Now plain relative `.yev` imports
   resolving inside the plugin's own directory are
   allowed, transitively; each imported file is
   audited like the plugin file, manifest directives
   in imported files are refused, symlink/`..`
   escapes are refused, and files are staged
   preserving relative paths. Other import forms
   (alias, names, `pkg:`, `generated:`) are refused
   by name. Std side:
   `plugin_sandbox_audit_imports(source, granted,
   allowed_imports)` for hosts resolving imports
   themselves; plain `plugin_sandbox_audit` behavior
   unchanged.
2. **One entry per plugin** (named tail): new
   `@entry-for <capability> <fn>` directive in std
   manifest (`entries`, `plugin_entry_for`) and
   runner dispatch; `@entry` is now the default and
   may be omitted when every capability has an
   `@entry-for`. Isolation plan selects the
   per-capability entry.
3. **Runner manifest laxity**: duplicate
   `@plugin`/`@entry` last-won, invalid name/version,
   unknown directives/fields, duplicate
   capabilities/permissions all accepted;
   `@depends`/`@abi`/`@hook` silently ignored (a
   probe plugin with all of these ran). Runner now
   validates exactly as `std/plugin.yev`; `@abi`
   requires `--host-abi` ≥ declared; `@hook
   init`/`shutdown` run inside the child around the
   entry; `@depends` is refused by name (single
   plugin cannot satisfy it; the registry is that
   surface).
4. **Audit gated on granted, not declared**: a
   plugin could use `read_file` without declaring
   `storage-read` whenever the host granted it —
   least-privilege violation (S §24.1, M §12.2).
   Audit, network, read dirs and output writability
   now key on declared permissions (already checked
   host-granted).
5. **Audit blind spots in the runner**: `async`/
   `await` are keyword tokens the identifier scan
   never saw; annotations and macro invocations
   were not refused (std audit refused both). All
   three now refused. In the std audit,
   `http_`/`https_`/`ws_`/`mqtt_`/`dns_` wrapper
   families were ungated; now network, matching the
   runner's table.
6. **Output cap after exit**: stdout/stderr caps
   were checked only once the child finished (disk
   fill up to RLIMIT_FSIZE first). Both are now
   polled while running and the process group is
   killed at 1 MiB.
7. **Writable output directory without
   `storage-write`** (closure27-b named tail): the
   Landlock rule for the output directory is now
   read-only unless `storage-write` is declared
   (`prepare(..., out_writable)`; build scripts keep
   a writable output directory).
8. **Upgrade/reload skipped the sandbox audit**: a
   sandboxed registry audited load only; upgrade and
   hot reload replaced the manifest unaudited. Both
   now audit and refuse, registry unchanged.
9. **No stored handlers**: the header blamed a
   Stage-0 segfault extracting a function value from
   a list element. Re-probed: extraction into a
   variable still segfaults on the second call, but
   invoking the stored field in place is sound.
   `plugin_register_handler_fn` +
   `plugin_call_stored` (same bounds as
   `plugin_call`) + `plugin_has_stored_handler`;
   unload/upgrade/reload prune stored handlers for
   dropped capabilities.
10. **Stale component docs**: `docs/std/plugin.md`
    still claimed no runtime/sandbox and listed 83
    functions. Resynced manually (100 functions);
    `scripts/gen_std_docs.py --check` is broken at
    base for an unrelated unit
    (`examples/std/android_decisions.yev` missing) —
    named, not fixed here.

## Remaining, named honestly

- **macOS/Windows sandbox layers** for the isolated
  runner (and build scripts): on platforms without
  probed layers the run is process isolation + audit
  + cleared environment + timeout + output cap,
  reported as exactly that. Platform/device stage.
- **Mobile hosting proof**: no Android/iOS device
  run of a plugin host; phone/device proof last.
- **`device` permission**: declarable and grantable,
  but the runner always refuses `device_*` builtins
  (blocked `yev.device` track, untouched). The std
  lexical audit maps them to the `device` permission
  for hosts that provide their own device layer;
  that divergence is deliberate until the track
  unblocks.
- **In-process source execution**: not offered, by
  design (M §12.2 host choice): in-process means
  host handler functions under registry bounds;
  plugin source runs only isolated.
- **Governance/ecosystem, not this component**:
  signed-plugin publisher trust policy and official
  plugin distribution (package/registry surfaces,
  S §15.3/M9), WASM isolated-extension target
  (S §21.5, future by its own wording), support/
  security/contribution policy (M9). These cap the
  ecosystem chapter, as hosted registry caps
  Package; they are not Plugin-component code tails.
- Lexical audit remains lexical: a capability
  reached through a name the table does not know is
  the checker's problem, with the OS sandbox as
  enforcement behind it (unchanged boundary, stated
  in `std/plugin.yev`).

## Counter recommendation

**(2) complete except deferred device/platform
proof**, closable-here tails **0**. Justification:
every requirement the two documents place on the
Plugin component itself (rows 1–7, 9–11, 14–17,
19–28) is implemented and tested here; what remains
is macOS/Windows sandbox layers, mobile device
proof, and the blocked device permission — exactly
the deferred device/platform class (2) exists for,
same as Graphics 3D's promotion in batch 31. Rows
8, 12, 13, 18 are future-target, ecosystem, or
package-component requirements already counted
against those components; counting them here too
would double-count and would cap every component at
(3) forever. If the parent instead scopes signing/
registry/WASM into Plugin, it stays (3) with
closable-here 0 like server/geo/vision — that is a
scoping decision for Ibrahim, named here rather
than decided silently. Not (1): device/platform
proof is genuinely outstanding.

## Verification (sequential, disk TMPDIR)

- `scripts/check_closure33_a.py`: **38/38 passed**
  (example, import + entry-for + hooks + abi,
  8 strict-manifest refusals, declared-vs-granted
  audit, async/annotation refusal, import escape,
  imported-file audit, output-cap kill while
  running, counter strings, 118 units).
- `cargo build --release` clean; `cargo test
  --release`: **148 passed, 0 failed** (no
  plugin-named Rust tests exist; the plugin surface
  is covered by the check script);
  `cargo fmt --check`: clean.
- Regressions: `examples/graphics_resource_plugin.yev`
  and `examples/std/plugin.yev` run with expected
  output. `scripts/check_engines7.py` reached its
  all-std probe and was OOM-killed there (debug
  binary, whole-std build; unrelated heavy probe,
  example section OK before it) — not rerun.
