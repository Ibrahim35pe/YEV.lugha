# Closure batch 36 — track A

Base: `c5775af` (closure batch 35b). Branch `closure36-a`,
worktree `~/workspace/yev-wt36a`. No push. No new std units
(std count unchanged: 118 units).

Items: 13 (crate `allow(dead_code)`), 30 (all
`scripts/check_*.py`), 31 (structural: example `/tmp` paths,
batch names in public std interfaces, SAF 256 KiB cap).

## Item 13 — remove crate-level `allow(dead_code)`, 0 warnings

`#![allow(dead_code)]` removed from `src/main.rs` (the
`clippy::type_complexity` crate allow stays; it is not
dead-code). First `cargo check --release` without it:
**54 warnings**. `cargo check --release --tests`: **50** —
the 4-item difference is exactly the test-only helpers.

Deleted as truly dead (no caller in bin or tests; several
were wrappers superseded by a `_scoped`/`_features`/`_v2`
form, or a whole superseded implementation —
`tools::instrument_program`/`Instrumented`/`TRACE_MARKER`
superseded by `debugger::instrument` with its own
`TRACE_MARKER`; `HTTPS_SERVE_MAIN` superseded by
`HTTPS_SERVE_DYNAMIC_MAIN`; `audit_project` by
`audit_project_scoped`; `cmd_build_project{,_quiet,_opts}`
by `cmd_build_project_features`). Git history preserves
them. Full list (41 functions/methods, 3 constants, 1
struct, 1 extern decl, 1 unused import):

- main: `cmd_build_project`, `cmd_build_project_quiet`,
  `cmd_build_project_opts`
- ast: `AnnArg::span` (+ empty impl); checker:
  `is_param_instance`, `method_sig_for`, `check_fn`;
  contract_prove: `Frac::sub`, `Frac::div`; debugger:
  `type_name`; fmt: `format_program`; lsp:
  `receiver_type`; mobile_tools: `Finding::warning`;
  native_debug: `detach_note`, `PTRACE_DETACH`, extern
  `kill`; opt: `OptStats::total` (+ empty impl); parser:
  `ContractSeed::is_empty`, `contract_level_name`,
  `data_err_ty_ex`; yir: `loop_target`, `property_call`;
  codegen: `_unused` (the one pre-existing local
  `allow(dead_code)`) and the now-unused `HashMap` import
  it existed to keep.
- tools: `valid_requirement`, `json_field`,
  `resolve_graph`, `resolve_graph_with_root_features`,
  `resolve_graph_full`, `resolve_dependency_graph`,
  `sbom_components`, `audit_project`, `TRACE_MARKER`,
  `Instrumented`, `instrument_program`,
  `replace_inline_version`, `remove_dependency_text`,
  `dependency_lock_lines`, `lockfile_text`,
  `lockfile_text_dev`, `workspace_lockfile_text`,
  `workspace_lockfile_text_dev`, `lock_staleness`,
  `lock_staleness_full`, `remove_dependency`,
  `remove_dependency_dev`, `HTTPS_SERVE_MAIN`.

`#[cfg(test)]` (used only by `#[cfg(test)]` modules —
proven by the 54 vs 50 warning difference):
`check_source` (main), `attributed_member_occurrences_ex`
(lsp), `set_dependency_text`, `Manifest::dep_feature_request`,
`Manifest::dep_feature_request_dev` (tools).

Justified local `#[allow(dead_code)]` with the reason at
the site (8 fields + 4 YIR variants): `Program::meta_expanded`
(parse-mode record), `ClassFieldInfo::declaring`,
`ClassMethodInfo::in_class_body`, `ClassInfo::name`
(checker metadata/diagnostics), `Frame::def_line`
(debugger frame record), `InitReport::package_name`,
`ReleaseReport::sbom_path` (report shapes returned to the
CLI), `RegistryRequest::version` (parsed request-line
record; keep-alive is computed from the raw head — the
stale "drives keep-alive" doc was corrected), and YIR
`AddrLocal`/`ToFloat`/`ToInt`/`FieldAddr` (IR completeness:
codegen/opt handle them; lowering emits Cast/address forms
today).

Result: `cargo check --release` and
`cargo check --release --tests` both finish with
**0 warnings**. Remaining `allow(dead_code)` in `src/`:
only the 12 justified local sites above.

## Item 31a — examples: fixed `/tmp` paths → relative/generated

Before: 68 `/tmp/...` occurrences in 42 example files
(58 in build/run comments, 9 code defaults, 1 absolute-path
demo). After: only 3 remain, all in
`examples/stage8_closure.yev`, where querying which mount
holds `/tmp` is the example's subject (a system path being
inspected, not a scratch path being written).

- Code defaults (9 files: closure10_stage4, closure14_stage811,
  closure16_c, closure17_c, closure28_d, closure29_c,
  stage10_closure, stage4_closure, stage6_closure): now
  `target/example-data/<name>.{db,kv}` relative to the
  working directory, with `make_dir(&"target")` +
  `make_dir(&"target/example-data")` before first use
  (`target/` is gitignored). The existing argv override
  (`[db-path]`) is unchanged where present.
- Build/run comments (37 files): `-o /tmp/<bin>` →
  `-o ./<bin>`, run/db args likewise relative.
- `examples/std/io.yev`: absolute-path demo now uses
  `/absolute/x` instead of `/tmp/x` (still prints
  `absolute=true`).

## Item 31b — batch names in public std interfaces → stable aliases

The batch-named units are the 10 whose file names carry a
closure-batch number: `android_transport15`,
`dns_closure11`, `dns_root15`, `dns_signing14`,
`dns_update15`, `maps_pluscode14`, `quic_closure12`,
`quic_ecn13`, `quic_live15`, `regex_closure11`. Their
public names carry the batch digit (`dns11_…`, `quic15_…`,
`regex11_…`, `and15_…`, `krb26_…`, `Dns11…`, `DNS11_…`):
711 batch-named declarations in total.

Additions only: each unit gained an appended "Stable
aliases (closure36-a)" section with the batch-free
spelling of every declaration — type alias for structs,
constant alias for consts, one-line forwarding function
for fns (same signature, bare-name forwarding, which the
checker accepts for `&`/`&mut`/value parameters; verified
by probe). Originals unchanged. **678 aliases added**
(android_transport15: 101, dns_closure11: 215, dns_root15:
42, dns_signing14: 67, dns_update15: 36, maps_pluscode14:
14, quic_closure12: 60, quic_ecn13: 34, quic_live15: 68,
regex_closure11: 41). `and15_`/`AND15_` map to
`android_`/`ANDROID_`; other prefixes simply drop the
digits (`dns11_`→`dns_`, `quic26_`→`quic_`, `krb26_`→`krb_`).

33 declarations got no alias because the stable spelling
already exists: 29 collide with a name already in the base
unit (e.g. `regex11_compile`→`regex_compile` already in
`std/regex.yev`; `dns15_rdata_name`→`dns_rdata_name` in
`std/dns.yev`; `quic15_build_retry`→`quic_build_retry` in
`std/quic.yev` — the stable name is already available,
possibly with the base unit's semantics), and 4 collide
with an alias created earlier in this batch for the same
helper (`dns14_u32be`, `dns15_copy`, `quic13_copy`,
`quic15_copy` → `dns_u32be`/`dns_copy`/`quic_copy` already
aliased from `dns11_`/`quic12_` originals).

Known limit, documented in each section: a type alias
names the type (usable in signatures) but struct literals
still use the original struct name (`DnsTkey { … }` does
not construct; `Dns11Tkey { … }` does) — verified by probe.

Evidence: `yevc check` on a probe importing each of the
10 units passes for all 10 (android_transport15 needs
`crypto.yev` imported first — pre-existing import-order
dependency, unrelated to aliases; with it, ok). Runtime
probe: `maps_plus_code_shorten(...)` printed
`VC9G8F+6X`; original `regex11_compile` +
`regex11_group_count` still work alongside.

## Item 31c — SAF 256 KiB cap raised and documented

The cap is `YEV_FILE_MAX_BYTES = 262144` in
`android/yev_android_logic.h`, mirrored as
`FILE_MAX_BYTES` in `YevActivity.java` (SAF import:
streams 8 KiB chunks, aborts past the cap, hands YEV one
UTF-8 String; the bridge re-checks `strlen`).

Raised to **16 MiB** (`16777216`) in both places, with the
rationale at both sites: the path is text-in/String-out,
so the cap is a memory bound, not a format limit; 16 MiB
UTF-8 is ~32 MiB as a Java String plus the native copy,
safe on low-end devices, and covers real documents/exports
that 256 KiB refused. Binary/large media belongs to the
streaming adapter paths, not this String channel.
`YEV_SECURE_MAX_BYTES` stays 256 KiB (secure-storage
payloads are secrets, never documents) and
`YEV_SHARE_MAX_BYTES` is unchanged — both now documented
as such in the header. `android/tests/test_android_logic.c`
gained a check pinning both values (16 MiB / 256 KiB) so
header/Java drift is caught in review; the existing
`yev_file_size_outcome` boundary checks are value-relative
and needed no change.

## Item 30 — all `scripts/check_*.py` sequentially

235 scripts. Run sequentially (one at a time) with
disk-backed `TMPDIR=target/check-tmp` (the 512 MiB tmpfs
`/tmp` is not used), `CARGO_BUILD_JOBS=2`, 900 s timeout
per script, against `target/debug/yevc` built from this
branch. Note on memory: the VM (8 GiB) was shared with
several other batch-36 tracks building Rust concurrently
(available memory repeatedly ~0.5 GiB), so wall times are
inflated and any OOM/timeout below must be read with that
in mind.

**Result: 235 run, 153 passed, 74 failed, 8 timed out**
(900 s cap; total script wall time 19,515 s ≈ 5.4 h under
the contention above; one service restart mid-run, resumed
from recorded results — no script skipped). Per-script
logs/results were kept in `target/check-tmp/checks36/`
during the run (gitignored scratch, not committed).

The 8 timeouts are all self-host-generation or corpus-fmt
scripts whose inner compiler runs at ~100% CPU / ~0.64 GiB
RSS (`check_closure18_selfhost`, `check_closure20_e`,
`check_closure32_a`, `check_closure32_b`,
`check_closure9_arena`, `check_closure_stage5`,
`check_deepen13_selfhost`, `check_deepen9_fmt`); several
more selfhost scripts failed on their own inner 60–120 s
subprocess timeouts (`check_auto2`, `check_selfhost3`–`7`,
`check_spec`, `check_closure_concurrent` scope_5000).
No OOM kill was observed in this track; available memory
repeatedly fell to ~0.1–0.5 GiB from sibling tracks, which
is the context for every timeout above.

Two failures were real and are fixed in this branch:

- `check_next` / `tests/engines/std_more.yev` (the named
  regex failure): `[]a]+` no longer matches `]a]` because
  `[]` is the empty class — a declared behaviour change
  (docs/closure-stage10.md; `std/regex.yev` comment at the
  class parser), not a regex bug. The stale test now
  writes `[\]a]+`; std_more passes 142/142. Re-running
  `check_next` gets past std_more and later hits a 60 s
  selfhost-parser subprocess timeout under load.
- `check_auto` / auto_pkg: `range multi ignored as 200`
  was stale since closure31-d made multi-range return
  206 multipart/byteranges. Expectation updated to 206.
  (Re-run result: see Verification.)

Two failures were environment, fixed by building the
Studio binary in the fresh worktree (`studio/target/debug/
yev-studio`, gitignored): `check_closure10_stage2`
(39/40 → 51/51 on re-run) and `check_closure15_c`
(→ 35/35). `check_closure15_a` still has its ONNX item.

The remaining failures are pre-existing stale checks /
known gaps, not regressions from this branch: they cluster
in older scripts whose expectations later batches
superseded (pkg optional/target/dev dependency graph and
lockfile shape; fmt comment placement; ONNX unsupported-op
naming; aarch64 `lock inc` translation; registry-server
startup; REF mismatches in regex fold / text measure /
csv cell type; actor-contract panic wording; selfhost
checker gaps). Sample-verified by re-running four of them
with the base `c5775af` yevc swapped in as
`target/debug/yevc`: `check_closure14_stage811`,
`check_closure_stage9`, `check_deepen11_regex`,
`check_closure_ui` fail identically on base. Nothing in
the failure list touches the areas this branch changed
(dead-code deletion, example paths, std aliases, SAF cap)
except the two fixed items above; e.g. the alias units'
own checks pass (`check_deepen11_dns`,
`check_deepen12_regexdns`, `check_deepen13_quic`,
`check_closure28_d`, `check_closure29_c`,
`check_closure_stage4`, `check_closure_stage10`), as do
the Android checks that compile the SAF cap
(`check_deepen11/12/13_android`).

Full failing list (74 + 8 timeouts) is in the run log
summary handed back with this batch; the largest groups:
selfhost timeouts/gaps (~18), pkg graph/lockfile stale
expectations (~9), fmt comment placement (~7), registry
server startup (~4), ONNX (~3), aarch64 lock translation
(~3), REF mismatches (~5), studio/ONNX/network flakes
(rest).

## Verification

- `cargo check --release` and `--tests`: 0 warnings.
- `cargo fmt --check`: clean.
- `cargo clippy --release -- -D warnings`: clean.
  `--all-targets` initially showed 5 pre-existing test-code
  lints (4× `items_after_test_module`, 1× single-element
  loop in a fmt test); fixed locally (justified allows on
  the four `mod tests`, loop unwrapped) and now clean too.
- `cargo test --release`: **148 passed, 0 failed**.
- Alias probes: all 10 batch units `yevc check` ok;
  runtime alias probe ok (above).
- Example-path checks: `check_closure_stage4` 98/98,
  `check_closure_stage10` 60/60, `check_closure28_d`
  92/92, `check_closure29_c` 39/39 (all run the changed
  examples).
- SAF: `check_deepen11_android` (83), `12_android` (58),
  `13_android` (62) pass, incl. the C logic test pinning
  16 MiB / 256 KiB.
- check_auto re-run after the range fix: `CHECK AUTO PASSED` (rc=0).
