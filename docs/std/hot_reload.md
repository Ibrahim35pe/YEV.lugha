# `std/hot_reload.yev`

YEV hot-reload decision layer (written in YEV): protocol
negotiation, change classification, state preservation and
failure rollback for development-time hot reload. Codes
mirror android/yev_android_logic.h (yev_hr_*).

Honest scope and hard rules:
* DEV ONLY. A release build refuses every reload, and the
shipped Android bridge contains no reload transport at
all (compile-time gate YEV_HOT_RELOAD_DEV, default off;
scripts/check_deepen12_android.py asserts its absence
from the APK). Hot reload must never become a code-
delivery channel in a store build.
* The transport is authenticated: loopback, or a paired
token. An unauthenticated bundle is refused even in dev.
* Generations are monotonic. A replayed/older bundle is
stale even if authentic.
* Code/asset changes reload in place; native-bridge/ABI
and manifest/permission changes require restart/reinstall
and are never faked as reloads.
* State is preserved through a versioned, bounded,
checksummed snapshot. A snapshot that fails validation
is discarded whole (cold start), never partially
restored. Breaking state-schema changes are refused.
* After applying, a verify window runs: any crash, or
health not proven by window end, rolls back to the
last-good generation and quarantines the bad one so it
is not retried in a loop.

## Status

**(3) not yet complete in the documents' full sense** — component `hot_reload`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/hot_reload.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/hot_reload.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/hot_reload.yev (see docs/std/hot_reload.md).
// Build and run: yevc run examples/std/hot_reload.yev
// Expected stdout:
// checksum_stable=true
// compat=0
// generation=7
import "../../std/hot_reload.yev";

fn main() -> Int {
    let snapshot = hr_snapshot_make(1, 7, &"count=3");
    let parsed = hr_snapshot_parse(&snapshot);
    println("checksum_stable=" + to_string(hr_checksum(&"yev") == hr_checksum(&"yev")));
    println("compat=" + to_string(hr_schema_compat(1, 1)));
    println("generation=" + to_string(parsed.generation));
    return 0;
}
```

Output:

```output
checksum_stable=true
compat=0
generation=7
```

## Types

- `struct HrSnapshot`
- `struct HrSession`

## Constants

`HR_PROTOCOL_VERSION`, `HR_CHANGE_CODE`, `HR_CHANGE_ASSETS`, `HR_CHANGE_STATE_SCHEMA`, `HR_CHANGE_NATIVE`, `HR_CHANGE_MANIFEST`, `HR_APPLY`, `HR_RESTART_REQUIRED`, `HR_REFUSE_RELEASE`, `HR_REFUSE_UNAUTH`, `HR_REFUSE_STALE`, `HR_REFUSE_SCHEMA`, `HR_REFUSE_PROTOCOL`, `HR_KEEP`, `HR_WAIT`, `HR_ROLLBACK`, `HR_SCHEMA_SAME`, `HR_SCHEMA_ADDITIVE`, `HR_SCHEMA_BREAKING`, `HR_STATE_MAX_BYTES`, `HR_VERIFY_WINDOW_MS`, `HR_SESS_IDLE`, `HR_SESS_NEGOTIATING`, `HR_SESS_APPLYING`, `HR_SESS_VERIFYING`, `HR_SESS_ROLLED_BACK`, `HR_SESS_FAILED`

## Functions

14 top-level functions. Methods on the types above are documented by their declarations in `std/hot_reload.yev` and by `yevc doc std/hot_reload.yev`.

```text
fn hr_copy(s: &String) -> String
fn hr_checksum(data: &String) -> Int
fn hr_snapshot_make(schema_version: Int, generation: Int, body: &String) -> String
fn hr_snapshot_bad() -> HrSnapshot
fn hr_parse_uint(s: &String, start: Int, end: Int) -> Int
fn hr_snapshot_parse(snapshot: &String) -> HrSnapshot
fn hr_schema_compat(snapshot_schema: Int, code_schema: Int) -> Int
fn hr_decide(debug_build: Bool, transport_loopback: Bool, token_ok: Bool, protocol_version: Int, change_kind: Int, schema_compat: Int, generation: Int, current_generation: Int) -> Int
fn hr_verify_decide(crashes: Int, health_ok: Bool, elapsed_ms: Int, window_ms: Int) -> Int
fn hr_session_new(generation: Int) -> HrSession
fn hr_offer(s: &mut HrSession, debug_build: Bool, transport_loopback: Bool, token_ok: Bool, protocol_version: Int, change_kind: Int, schema_compat: Int, generation: Int, now_ms: Int) -> Int
fn hr_verify(s: &mut HrSession, crashed: Bool, health_ok: Bool, now_ms: Int) -> Int
fn hr_ack_rollback(s: &mut HrSession) -> Bool
fn hr_verdict_name(verdict: Int) -> String
```
