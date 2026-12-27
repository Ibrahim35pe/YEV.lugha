# `std/compiler_runtime.yev`

YEV Compiler + Runtime engines (written in YEV):
decision/state/computation layer.

Spec: main ch.16 (pipeline, YIR, optimisations, build
profiles), ch.17 (Core, Runtime, runtime environments),
ch.18 (Compiler/Runtime/Memory/Task engine rows), ch.31
(native toolchain policy); Mobile ch.3 (Frontend, Mobile
IR, Optimizer, Native Target Backend, Platform Adapter,
Mobile Runtime, Packaging), 4.2 (macro limits: bounded,
no network, no user secrets at compile time), 4.3
(static analyser rules), 15 (resource budgets per device
class).

The Stage 0 compiler and the syscall runtime themselves
are Rust/assembly (src/, runtime/); this unit is the
platform-neutral policy layer they and the tools consult:
which profile means what, which optimisation passes a
build may run and in which order, which runtime
environment a target gets and what it may do, how tasks
are scheduled and cancelled, what a compile-time macro
may never do, how analyser findings are classified, and
when a dynamic module may load. Every function is pure
decision logic with explicit inputs, so it is testable
here; executing the passes/environments on a device is
the phone stage, named in docs/closure-engines1.md.

## Status

**(3) not yet complete in the documents' full sense** — component `compiler_runtime`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/compiler_runtime.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/compiler_runtime.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/compiler_runtime.yev (see docs/std/compiler_runtime.md).
// Build and run: yevc run examples/std/compiler_runtime.yev
// Expected stdout:
// stages=9
// valid=true
// reproducible=true
// profile=debug
import "../../std/compiler_runtime.yev";

fn main() -> Int {
    let stages = crt_pipeline_stages();
    println("stages=" + to_string(stages.len()));
    println("valid=" + to_string(crt_pipeline_valid(&stages)));
    println("reproducible=" + to_string(crt_reproducible_ready(true, true, false, false)));
    println("profile=" + crt_profile_name(0));
    return 0;
}
```

Output:

```output
stages=9
valid=true
reproducible=true
profile=debug
```

## Types

- `struct CrtProfile`
- `struct CrtEnvCaps`
- `struct CrtTask`

## Constants

`CRT_PROFILE_DEBUG`, `CRT_PROFILE_RELEASE`, `CRT_PROFILE_PROFILE`, `CRT_PROFILE_SANITIZED`, `CRT_PROFILE_REPRODUCIBLE`, `CRT_ENV_NATIVE_APP`, `CRT_ENV_SERVER`, `CRT_ENV_EMBEDDED`, `CRT_ENV_WASM`, `CRT_ENV_PLUGIN`, `CRT_MACRO_ALLOW`, `CRT_MACRO_DENY_NETWORK`, `CRT_MACRO_DENY_SECRET`, `CRT_MACRO_DENY_UNBOUNDED`, `CRT_MACRO_DENY_HIDDEN_DEP`, `CRT_FINDING_PERMISSION_UNCHECKED`, `CRT_FINDING_UI_WRONG_CONTEXT`, `CRT_FINDING_RESOURCE_LEAK`, `CRT_FINDING_IGNORED_RESULT`, `CRT_FINDING_CLEARTEXT_NETWORK`, `CRT_FINDING_API_UNAVAILABLE`, `CRT_SEVERITY_WARN`, `CRT_SEVERITY_ERROR`

## Functions

21 top-level functions. Methods on the types above are documented by their declarations in `std/compiler_runtime.yev` and by `yevc doc std/compiler_runtime.yev`.

```text
fn crt_join(pieces: List<String>) -> String
fn crt_contains(list: &List<String>, value: &String) -> Bool
fn crt_profile(profile: Int) -> CrtProfile
fn crt_profile_name(profile: Int) -> String
fn crt_reproducible_ready(deps_locked: Bool, toolchain_locked: Bool, embeds_timestamp: Bool, embeds_abs_paths: Bool) -> Bool
fn crt_pipeline_stages() -> List<String>
fn crt_pipeline_valid(stages: &List<String>) -> Bool
fn crt_opt_plan(profile: Int, whole_program: Bool, target_vector: Bool, lto: Bool, pgo_data_locked: Bool, size_first: Bool) -> List<String>
fn crt_inline_decision(callee_instructions: Int, call_sites: Int, recursive: Bool, size_first: Bool) -> Bool
fn crt_env_caps(env: Int) -> CrtEnvCaps
fn crt_env_for_target(target: &String, freestanding: Bool) -> Int
fn crt_effective_priority(task: &CrtTask) -> Int
fn crt_schedule_next(tasks: &List<CrtTask>, now_ms: Int) -> Int
fn crt_cancel_subtree(tasks: &mut List<CrtTask>, root_id: Int) -> Int
fn crt_scope_complete(tasks: &List<CrtTask>, parent_id: Int) -> Bool
fn crt_cleanup_order(acquired: &List<String>) -> List<String>
fn crt_budget_ok(used_bytes: Int, limit_bytes: Int) -> Bool
fn crt_macro_decision(wants_network: Bool, wants_secrets: Bool, expansion_nodes: Int, expansion_limit: Int, hidden_deps: Int) -> Int
fn crt_finding_severity(code: Int, profile: Int) -> Int
fn crt_module_load_ok(module_abi_major: Int, host_abi_major: Int, signature_valid: Bool, requested: &List<String>, granted: &List<String>) -> Bool
fn crt_build_fingerprint_material(names: &List<String>, hashes: &List<String>) -> String
```
