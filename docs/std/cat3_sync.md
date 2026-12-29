# `std/cat3_sync.yev`

YEV cat3 file-sync planner (written in YEV, group3 sweep).

std/files_share.yev models a sandbox/share sheet and
std/cloud.yev moves bytes over HTTP/S3, but nothing decided
WHAT a sync should do -- the capability every large
ecosystem's cloud-files stack has (Drive/iCloud-style
reconciliation). This unit is that decision engine:
a three-way diff of local, remote and last-synced base
manifests producing an explicit, inspectable plan
(upload / download / delete-remote / delete-local /
conflict / unchanged) with a reason per file. It moves no
bytes itself; the caller executes the plan with the
existing io/cloud units and only then records the new base.
Conflicts are never auto-resolved by overwriting.

## Status

**(3) not yet complete in the documents' full sense** — component `cloud`; audit basis: category-sweep group 3 file-sync planner; hosted sync proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat3_sync.yev";
```

Adjust the path to where your file lives.

## Example

No runnable example yet: `examples/std/cat3_sync.yev` does not exist. The signatures below are extracted from the source; add an example there and regenerate with `python3 scripts/gen_std_docs.py`.

## Types

- `struct Cat3SyncEntry`
- `struct Cat3SyncAction`
- `struct Cat3SyncPlan`

## Constants

`CAT3_SYNC_UPLOAD`, `CAT3_SYNC_DOWNLOAD`, `CAT3_SYNC_DELETE_REMOTE`, `CAT3_SYNC_DELETE_LOCAL`, `CAT3_SYNC_CONFLICT`, `CAT3_SYNC_UNCHANGED`

## Functions

11 top-level functions. Methods on the types above are documented by their declarations in `std/cat3_sync.yev` and by `yevc doc std/cat3_sync.yev`.

```text
fn cat3sy_copy(s: &String) -> String
fn cat3_sync_entry(path: &String, hash: &String, size: Int, mtime: Int) -> Cat3SyncEntry
fn cat3sy_path_ok(path: &String) -> Bool
fn cat3sy_find(entries: &List<Cat3SyncEntry>, path: &String) -> Int
fn cat3sy_validate(entries: &List<Cat3SyncEntry>, side: &String) -> String
fn cat3_sync_action_name(action: Int) -> String
fn cat3_sync_plan_count(plan: &Cat3SyncPlan, action: Int) -> Int
fn cat3_sync_plan(local: &List<Cat3SyncEntry>, remote: &List<Cat3SyncEntry>, base: &List<Cat3SyncEntry>) -> Cat3SyncPlan
fn cat3sy_parse_uint(s: &String) -> Int
fn cat3_sync_manifest_serialize( entries: &List<Cat3SyncEntry>) -> String
fn cat3_sync_manifest_parse( text: &String) -> List<Cat3SyncEntry>
```
