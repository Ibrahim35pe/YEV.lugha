# `std/secure_files_adapter.yev`

YEV standard library: secure-storage / files-share
platform adapter plans (written in YEV) -- closure
stage 11.

std/secure_storage.yev and std/files_share.yev are the
decision layer (classified (2): complete except device
proof). Their named remainder is the platform adapter:
Android Keystore / SAF / ShareSheet with FileProvider
binary sharing and persistable URI grants, and the iOS
Keychain / document picker mapping. This unit is the
adapter contract as pure plans the embedder executes --
every value the platform call needs, computed and
validated here, so the Java/C shim stays mechanical:

* Keystore key generation plan (alias, purposes,
auth binding, validity window, biometric-enrollment
invalidation, StrongBox request with honest fallback
when the device lacks it, unlocked-device-required).
* Key invalidation recovery: wipe + re-enroll, never
a plaintext fallback.
* SAF persistable grants: intent flag masks, take /
release decisions, and the Android persisted-grant
limit (128 per app) LRU eviction plan.
* FileProvider sharing: authority validation, share
path validation (no traversal out of the share
root), content:// URI building with percent
encoding, and share-intent grant flags (read-only
unless the payload is explicitly editable).
* iOS Keychain accessibility mapping from the
SEC_ACCESS_* policy, with iCloud sync refused for
the secrets compartment.

The Android side of the FileProvider plan is
android/java/com/yev/tasks/YevShareProvider.java.
Device proof of all of it remains (2), phone last.

## Status

**(2) complete except deferred device/platform proof** — component `secure_storage`; audit basis: closure16-d (2) list #6. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/secure_files_adapter.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/secure_files_adapter.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/secure_files_adapter.yev (see docs/std/secure_files_adapter.md).
// Build and run: yevc run examples/std/secure_files_adapter.yev
// Expected stdout:
// uri=content://com.yev.tasks.fileprovider/exports/report.pdf
import "../../std/secure_files_adapter.yev";

fn main() -> Int {
    let share = sfa_share_plan(&"com.yev.tasks.fileprovider", &"exports/report.pdf", false, 1);
    println("uri=" + share.content_uri);
    return 0;
}
```

Output:

```output
uri=content://com.yev.tasks.fileprovider/exports/report.pdf
```

## Types

- `struct SfaKeyPlan`
- `struct SfaRecovery`
- `struct SfaGrantPlan`
- `struct SfaSharePlan`

## Constants

`SFA_AUTH_BIOMETRIC_STRONG`, `SFA_AUTH_DEVICE_CREDENTIAL`, `SFA_FLAG_GRANT_READ`, `SFA_FLAG_GRANT_WRITE`, `SFA_FLAG_GRANT_PERSISTABLE`, `SFA_FLAG_GRANT_PREFIX`, `SFA_MAX_PERSISTED_GRANTS`

## Functions

14 top-level functions. Methods on the types above are documented by their declarations in `std/secure_files_adapter.yev` and by `yevc doc std/secure_files_adapter.yev`.

```text
fn sfa_copy_str(s: &String) -> String
fn sfa_key_plan_value(p: &SfaKeyPlan) -> SfaKeyPlan
fn sfa_alias_ok(alias: &String) -> Bool
fn sfa_keystore_plan(alias: &String, compartment: Int, access: Int, api_level: Int, strongbox_available: Bool, want_strongbox: Bool) -> SfaKeyPlan
fn sfa_key_invalidated_recovery(compartment: Int) -> SfaRecovery
fn sfa_keychain_accessible(access: Int, compartment: Int, synchronizable: Bool) -> String
fn sfa_grant_plan_value(p: &SfaGrantPlan) -> SfaGrantPlan
fn sfa_persistable_grant_plan(want_read: Bool, want_write: Bool, offered_flags: Int, existing_uris: &List<String>, existing_last_used: &List<Int>) -> SfaGrantPlan
fn sfa_authority_ok(authority: &String) -> Bool
fn sfa_share_path_error(path: &String) -> String
fn sfa_percent_encode_segment(segment: &String) -> String
fn sfa_share_plan_value(p: &SfaSharePlan) -> SfaSharePlan
fn sfa_share_plan(authority: &String, share_path: &String, editable: Bool, attachment_count: Int) -> SfaSharePlan
fn sfa_share_mime(share_path: &String) -> String
```
