# `std/cat3_sync.yev`

YEV cat3 file-sync planner (written in YEV, group3 sweep).
Public name: `file_sync` (closure70-b alias; the file
and API keep their historical `cat3_sync` names for
compatibility -- import `std/cat3_sync.yev`).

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

Runnable as `yevc run examples/std/cat3_sync.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cat3_sync.yev (see docs/std/cat3_sync.md).
// Build and run: yevc run examples/std/cat3_sync.yev
// Expected stdout:
// ok=true
// uploads=1
// unchanged=1
// manifest=2
import "../../std/cat3_sync.yev";
fn main() -> Int {
    var local: List<Cat3SyncEntry> = [];
    local.push(cat3_sync_entry(&"a.txt", &"h2", 10, 200));
    local.push(cat3_sync_entry(&"b.txt", &"h1", 5, 100));
    var remote: List<Cat3SyncEntry> = [];
    remote.push(cat3_sync_entry(&"a.txt", &"h1", 9, 100));
    remote.push(cat3_sync_entry(&"b.txt", &"h1", 5, 100));
    var base: List<Cat3SyncEntry> = [];
    base.push(cat3_sync_entry(&"a.txt", &"h1", 9, 100));
    base.push(cat3_sync_entry(&"b.txt", &"h1", 5, 100));
    let plan = cat3_sync_plan(&local, &remote, &base);
    println("ok=" + to_string(plan.ok));
    println("uploads=" + to_string(cat3_sync_plan_count(&plan, CAT3_SYNC_UPLOAD)));
    println("unchanged=" + to_string(cat3_sync_plan_count(&plan, CAT3_SYNC_UNCHANGED)));
    println("manifest=" + to_string(cat3_sync_manifest_parse(&cat3_sync_manifest_serialize(&local)).len()));
    return 0;
}
```

Output:

```output
ok=true
uploads=1
unchanged=1
manifest=2
```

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
