# `std/plugin.yev`

YEV plugin engine (written in YEV): loads textual YEV plugin
modules, registers their declared capabilities, and enforces
permission bounds and per-plugin call quotas at dispatch time.

A plugin is a .yev source file whose header comments declare:

// @plugin name=greeter version=1.0.0
// @capability greet
// @capability shout
// @permission log
// @entry greet_main
// @entry-for shout shout_main

`@entry` is the default entry for every capability;
`@entry-for <capability> <fn>` (closure batch 33) gives
one capability its own entry function. A plugin may
omit `@entry` when every capability has an
`@entry-for`.

Loading parses and validates that manifest against the actual
source: the entry function must really be declared in the text
(`fn greet_main(`), names/versions must be well-formed,
capabilities must not repeat, and every requested permission
must be a known permission AND granted by the host registry --
a plugin asking for more than the host allows is refused, with
the reason. The source is fingerprinted (SHA-256) so the host
can pin exactly what was loaded.

Runtime isolation (closure batch 27): `yevc plugin-run`
compiles and executes plugin source in an OS-sandboxed
child process (see plugin_isolation_plan at the end of
this file); this engine itself still does not execute
plugin source in-process. The host declares
a handler binding per capability (plugin_register_handler) and
passes the handler function to plugin_call, which enforces
enabled state, binding presence and the plugin's call quota
before invoking it. Closure batch 33 adds stored handlers
(plugin_register_handler_fn + plugin_call_stored): the
Stage-0 segfault that once forced per-call passing
still reproduces when a function value is extracted
out of a list element into a variable (second call
segfaults, verified batch 33), so the stored handler
is invoked in place and never extracted. Manifest / capability /
permission / quota enforcement is real; in-process code
isolation is not claimed (isolation is the child-process
runner above).

## Status

**(2) complete except deferred device/platform proof** — component `plugin`; audit basis: closure33-audit: promoted (3)->(2). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/plugin.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/plugin.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/plugin.yev (see docs/std/plugin.md).
// Build and run: yevc run examples/std/plugin.yev
// Expected stdout:
// name_ok=true
// version_ok=true
// permissions=true
import "../../std/plugin.yev";

fn main() -> Int {
    println("name_ok=" + to_string(plugin_name_valid(&"yev-tools")));
    println("version_ok=" + to_string(plugin_version_valid(&"1.2.3")));
    println("permissions=" + to_string(plugin_known_permissions().len() > 0));
    return 0;
}
```

Output:

```output
name_ok=true
version_ok=true
permissions=true
```

## Types

- `struct PluginManifest`
- `struct Plugin`
- `struct PluginHandler`
- `struct PluginStoredHandler`
- `struct PluginRegistry`
- `struct PluginResult`
- `struct PluginCallResult`
- `struct PluginSemver`
- `struct PluginPartial`
- `struct PluginExpansion`
- `struct PluginReloadResult`
- `struct PluginSandboxReport`
- `struct PluginIsolationPlan`

## Functions

103 top-level functions. Methods on the types above are documented by their declarations in `std/plugin.yev` and by `yevc doc std/plugin.yev`.

```text
fn plugin_slice_boundary(data: &String, at: Int) -> Bool
fn plugin_byte_slice(data: &String, start: Int, end: Int) -> String
fn plugin_join_pieces(parts: List<String>) -> String
fn plugin_copy(s: &String) -> String
fn plugin_contains(list: &List<String>, value: &String) -> Bool
fn plugin_known_permissions() -> List<String>
fn plugin_permission_known(permission: &String) -> Bool
fn plugin_name_valid(name: &String) -> Bool
fn plugin_version_valid(version: &String) -> Bool
fn plugin_trim(s: &String) -> String
fn plugin_lines(source: &String) -> List<String>
fn plugin_words(line: &String) -> List<String>
fn plugin_invalid_manifest(source: &String, error: &String) -> PluginManifest
fn plugin_parse_manifest(source: &String) -> PluginManifest
fn plugin_entry_for_cap(pair: &String) -> String
fn plugin_entry_for_fn(pair: &String) -> String
fn plugin_entry_for(manifest: &PluginManifest, capability: &String) -> String
fn plugin_registry_new(allowed_permissions: &List<String>, default_call_limit: Int) -> PluginRegistry
fn plugin_index_of(reg: &PluginRegistry, name: &String) -> Int
fn plugin_capability_owner(reg: &PluginRegistry, capability: &String) -> Int
fn plugin_result_error(error: &String) -> PluginResult
fn plugin_load(reg: &mut PluginRegistry, source: &String) -> PluginResult
fn plugin_load_with_limit(reg: &mut PluginRegistry, source: &String, call_limit: Int) -> PluginResult
fn plugin_load_file(reg: &mut PluginRegistry, path: &String) -> PluginResult
fn plugin_register_handler(reg: &mut PluginRegistry, capability: &String) -> Bool
fn plugin_has_capability(reg: &PluginRegistry, capability: &String) -> Bool
fn plugin_list(reg: &PluginRegistry) -> List<String>
fn plugin_capabilities(reg: &PluginRegistry) -> List<String>
fn plugin_calls(reg: &PluginRegistry, name: &String) -> Int
fn plugin_set_enabled(reg: &mut PluginRegistry, name: &String, enabled: Bool) -> Bool
fn plugin_unload(reg: &mut PluginRegistry, name: &String) -> Bool
fn plugin_register_handler_fn(reg: &mut PluginRegistry, capability: &String, handler: fn(String) -> String) -> Bool
fn plugin_has_stored_handler(reg: &PluginRegistry, capability: &String) -> Bool
fn plugin_call_stored(reg: &mut PluginRegistry, capability: &String, argument: &String) -> PluginCallResult
fn plugin_call(reg: &mut PluginRegistry, capability: &String, argument: &String, handler: fn(String) -> String) -> PluginCallResult
fn plugin_version_parts(version: &String) -> List<Int>
fn plugin_version_compare(a: &String, b: &String) -> Int
fn plugin_version_satisfies(version: &String, range: &String) -> Bool
fn plugin_first_unmet(registry: &PluginRegistry, requirements: &List<String>) -> String
fn plugin_split_char(s: &String, sep: Int) -> List<String>
fn plugin_index_of_byte(s: &String, b: Int) -> Int
fn plugin_is_digit(b: Int) -> Bool
fn plugin_all_digits(s: &String) -> Bool
fn plugin_parse_component(s: &String) -> Int
fn plugin_ident_chars_ok(s: &String) -> Bool
fn plugin_semver_bad() -> PluginSemver
fn plugin_semver_parse(version: &String) -> PluginSemver
fn plugin_compare_ints(a: Int, b: Int) -> Int
fn plugin_compare_text(a: &String, b: &String) -> Int
fn plugin_prerelease_compare(a: &String, b: &String) -> Int
fn plugin_semver_compare_parsed(a: &PluginSemver, b: &PluginSemver) -> Int
fn plugin_semver_format(v: &PluginSemver) -> String
fn plugin_partial_bad() -> PluginPartial
fn plugin_is_wildcard(s: &String) -> Bool
fn plugin_parse_partial(text: &String) -> PluginPartial
fn plugin_expansion_bad() -> PluginExpansion
fn plugin_primitive(op: &String, major: Int, minor: Int, patch: Int, prerelease: &String) -> String
fn plugin_expand_comparator(word: &String) -> PluginExpansion
fn plugin_expand_hyphen(low_text: &String, high_text: &String) -> PluginExpansion
fn plugin_expand_set(set_text: &String) -> PluginExpansion
fn plugin_expand_range(range: &String) -> List<PluginExpansion>
fn plugin_range_valid(range: &String) -> Bool
fn plugin_primitive_satisfied(version: &PluginSemver, primitive: &String) -> Bool
fn plugin_range_satisfies(version: &String, range: &String) -> Bool
fn plugin_entry_valid(entry: &String) -> Bool
fn plugin_entry_declared(source: &String, entry: &String) -> Bool
fn plugin_depends_valid(req: &String) -> Bool
fn plugin_depends_cap(req: &String) -> String
fn plugin_depends_cap_seen(depends: &List<String>, req: &String) -> Bool
fn plugin_calls_remaining(reg: &PluginRegistry, name: &String) -> Int
fn plugin_reset_calls(reg: &mut PluginRegistry, name: &String) -> Bool
fn plugin_capability_calls(reg: &PluginRegistry, capability: &String) -> Int
fn plugin_has_permission(reg: &PluginRegistry, name: &String, permission: &String) -> Bool
fn plugin_permissions_of(reg: &PluginRegistry, name: &String) -> List<String>
fn plugin_grant_permission(reg: &mut PluginRegistry, name: &String, permission: &String) -> Bool
fn plugin_revoke_permission(reg: &mut PluginRegistry, name: &String, permission: &String) -> Bool
fn plugin_dependents(reg: &PluginRegistry, name: &String) -> List<String>
fn plugin_unmet_dependencies(reg: &PluginRegistry, name: &String) -> List<String>
fn plugin_dependencies_met(reg: &PluginRegistry, name: &String) -> Bool
fn plugin_load_order(reg: &PluginRegistry) -> List<String>
fn plugin_cycle_members(reg: &PluginRegistry) -> List<String>
fn plugin_upgrade(reg: &mut PluginRegistry, source: &String) -> PluginResult
fn plugin_version_of(reg: &PluginRegistry, name: &String) -> String
fn plugin_is_enabled(reg: &PluginRegistry, name: &String) -> Bool
fn plugin_join_csv(items: &List<String>) -> String
fn plugin_snapshot(reg: &PluginRegistry) -> String
fn plugin_abi_of(reg: &PluginRegistry, name: &String) -> Int
fn plugin_abi_compatible(reg: &PluginRegistry, name: &String, host_abi: Int) -> Bool
fn plugin_load_lifecycle(reg: &mut PluginRegistry, source: &String, handler: fn(String) -> String) -> PluginResult
fn plugin_unload_lifecycle(reg: &mut PluginRegistry, name: &String, handler: fn(String) -> String) -> Bool
fn plugin_reload_file(reg: &mut PluginRegistry, path: &String) -> PluginReloadResult
fn plugin_fetch_plan(reg: &PluginRegistry) -> List<String>
fn plugin_sandbox_strip(source: &String) -> String
fn plugin_sandbox_starts_with(name: &String, prefix: &String) -> Bool
fn plugin_sandbox_permission_for(name: &String) -> String
fn plugin_sandbox_has_fstring(source: &String) -> Bool
fn plugin_sandbox_audit(source: &String, granted: &List<String>) -> PluginSandboxReport
fn plugin_sandbox_import_path(line: &String) -> String
fn plugin_sandbox_audit_imports(source: &String, granted: &List<String>, allowed_imports: &List<String>) -> PluginSandboxReport
fn plugin_registry_new_sandboxed(allowed_permissions: &List<String>, default_call_limit: Int) -> PluginRegistry
fn plugin_registry_set_sandbox(reg: &mut PluginRegistry, enabled: Bool) -> Unit
fn plugin_load_sandboxed(reg: &mut PluginRegistry, source: &String) -> PluginResult
fn plugin_isolation_plan(reg: &PluginRegistry, capability: &String, granted: &List<String>) -> PluginIsolationPlan
```
