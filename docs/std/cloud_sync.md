# `std/cloud_sync.yev`

YEV standard library: cloud sync engine for app
records (written in YEV), over std/http.yev +
std/https.yev (through std/api_client.yev's CA-bundle
and proxy handling) + std/json.yev + std/hash.yev.

std/cat3_sync.yev plans file reconciliation and
std/cloud.yev moves bytes, but nothing synced app
data between devices -- the capability every large
ecosystem's cloud stack has (iCloud / Drive app-data
sync, CouchDB/PouchDB replication, Realm/Firebase
offline sync). This unit is that engine for
key/value records (notes, tasks, settings, game
progress -- values are strings, JSON if you like):

var store = csync_store_new(&"phone-1");
csync_put(&mut store, &"note/1", &"hello", now);
let report = csync_sync(&"https://sync.example.com",
&mut store, &token, CSYNC_LAST_WRITER, now);

How it works: every record carries a vector clock
(per-node counters). Editing ticks this node's
counter, so causality is tracked exactly: a record
version that dominates another is newer, versions
that are concurrent were edited on two devices
without seeing each other and are a real conflict,
never silently overwritten. Deletes are tombstones
that sync like edits. Dirty records (changed since
the server acknowledged them) are pushed; pull asks
the server for everything the client's clock does
not already cover. Conflict policy is the caller's:
manual (keep local, report both sides), local-wins,
remote-wins, or last-writer-wins by caller-supplied
timestamp with a deterministic tie-break. After any
resolution the merged clock propagates on the next
push, so replicas converge instead of re-conflicting.

The wire protocol is small JSON over HTTP(S):
POST {base}/push   {"node":..,"records":[...]}
-> {"accepted":[keys],"conflicts":[keys],
"current":[server records],"clock":"n:1"}
GET  {base}/pull?since=<clock>
-> {"records":[...],"clock":"n:1"}
csync_server_handle implements the server side as a
pure function over a CloudSyncServer value, so a YEV
program can host the endpoint (std/http.yev server)
and tests can drive both sides. Any other server
implementing the same JSON works too.

Security/honesty rules: plain http:// is refused
except on loopback (local development/tests); real
sync is https with mandatory TLS verification and
environment proxy support like std/api_client.yev.
An optional Bearer token is sent when supplied --
issuing and checking tokens is the server's job
(see std/oauth.yev for obtaining one). This unit
does not encrypt record values end-to-end and does
not run background sync; the app decides when to
call csync_sync and where to persist the store
(csync_store_serialize / csync_store_parse). A real
hosted account is still required for internet sync;
the loopback tests prove the protocol and merge
engine, not a hosted service.

## Status

**(3) not yet complete in the documents' full sense** — component `cloud`; audit basis: record sync engine with vector clocks, loopback-proven push/pull; hosted account and background sync remain. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cloud_sync.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/cloud_sync.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cloud_sync.yev (see docs/std/cloud_sync.md).
// Build and run: yevc run examples/std/cloud_sync.yev
// Expected stdout:
// phone_clock=phone:2 pending=2
// tablet_note=hello from phone
// conflict=kept-local-manual local=phone edit remote=tablet edit
// converged=true
import "../../std/cloud_sync.yev";

fn get_or(store: &CloudSyncStore, key: &String) -> String {
    match csync_get(store, key) {
        Some(value) => {
            return value;
        },
        None => {
            return "<none>";
        },
    };
    return "<none>";
}

fn main() -> Int {
    var phone = csync_store_new(&"phone");
    csync_put(&mut phone, &"note/1", &"hello from phone", 1000);
    csync_put(&mut phone, &"note/2", &"second note", 1001);
    println("phone_clock=" + csync_clock_to_string(&phone.clock) + " pending="
        + to_string(csync_pending_count(&phone)));
    // A second replica receives the records (over HTTP
    // in a real app: csync_sync against a sync server).
    var tablet = csync_store_new(&"tablet");
    csync_apply_remote(&mut tablet, &phone.records, CSYNC_MANUAL);
    println("tablet_note=" + get_or(&tablet, &"note/1"));
    // Both edit the same record without seeing each
    // other: a real conflict, reported, never silently
    // overwritten.
    csync_put(&mut phone, &"note/1", &"phone edit", 2000);
    csync_put(&mut tablet, &"note/1", &"tablet edit", 2000);
    let merge = csync_apply_remote(&mut phone, &tablet.records, CSYNC_MANUAL);
    println("conflict=" + merge.conflicts[0].resolution + " local=" + merge.conflicts[0].local_value
        + " remote=" + merge.conflicts[0].remote_value);
    // The merged clock now dominates both sides, so the
    // resolution propagates and replicas converge.
    csync_apply_remote(&mut tablet, &phone.records, CSYNC_MANUAL);
    println("converged=" + to_string(get_or(&tablet, &"note/1") == get_or(&phone, &"note/1")));
    return 0;
}
```

Output:

```output
phone_clock=phone:2 pending=2
tablet_note=hello from phone
conflict=kept-local-manual local=phone edit remote=tablet edit
converged=true
```

## Types

- `struct CloudSyncClockEntry`
- `struct CloudSyncClock`
- `struct CloudSyncRecord`
- `struct CloudSyncStore`
- `struct CloudSyncConflict`
- `struct CloudSyncMerge`
- `struct CloudSyncParsed`
- `struct CloudSyncStoreParsed`
- `struct CloudSyncServer`
- `struct CloudSyncHttpResponse`
- `struct CloudSyncHttpResult`
- `struct CloudSyncUrl`
- `struct CloudSyncReport`

## Constants

`CSYNC_MANUAL`, `CSYNC_LOCAL_WINS`, `CSYNC_REMOTE_WINS`, `CSYNC_LAST_WRITER`, `CSYNC_CLOCK_EQUAL`, `CSYNC_CLOCK_DOMINATES`, `CSYNC_CLOCK_DOMINATED`, `CSYNC_CLOCK_CONCURRENT`

## Functions

46 top-level functions. Methods on the types above are documented by their declarations in `std/cloud_sync.yev` and by `yevc doc std/cloud_sync.yev`.

```text
fn csync_copy(s: &String) -> String
fn csync_has_control(s: &String) -> Bool
fn csync_node_valid(node: &String) -> Bool
fn csync_key_valid(key: &String) -> Bool
fn csync_clock_empty() -> CloudSyncClock
fn csync_clock_get(clock: &CloudSyncClock, node: &String) -> Int
fn csync_clock_clone(clock: &CloudSyncClock) -> CloudSyncClock
fn csync_clock_set(clock: & mut CloudSyncClock, node: &String, count: Int) -> Unit
fn csync_clock_tick(clock: & mut CloudSyncClock, node: &String) -> Unit
fn csync_clock_merge(a: &CloudSyncClock, b: &CloudSyncClock) -> CloudSyncClock
fn csync_clock_compare(a: &CloudSyncClock, b: &CloudSyncClock) -> Int
fn csync_clock_to_string(clock: &CloudSyncClock) -> String
fn csync_parse_uint(s: &String) -> Int
fn csync_clock_parse(text: &String) -> Option<CloudSyncClock>
fn csync_record_clone(record: &CloudSyncRecord) -> CloudSyncRecord
fn csync_store_new(node_id: &String) -> CloudSyncStore
fn csync_find(store: &CloudSyncStore, key: &String) -> Int
fn csync_put(store: & mut CloudSyncStore, key: &String, value: &String, now_seconds: Int) -> Bool
fn csync_delete(store: & mut CloudSyncStore, key: &String, now_seconds: Int) -> Bool
fn csync_get(store: &CloudSyncStore, key: &String) -> Option<String>
fn csync_live_count(store: &CloudSyncStore) -> Int
fn csync_pending_count(store: &CloudSyncStore) -> Int
fn csync_value_hash(value: &String) -> String
fn csync_remote_wins_last_writer(local: &CloudSyncRecord, remote: &CloudSyncRecord) -> Bool
fn csync_apply_remote( store: & mut CloudSyncStore, incoming: &List<CloudSyncRecord>, strategy: Int ) -> CloudSyncMerge
fn csync_record_to_json(record: &CloudSyncRecord) -> Json
fn csync_records_to_json(records: &List<CloudSyncRecord>) -> Json
fn csync_json_string(doc: &Json, key: &String) -> String
fn csync_parse_records(doc: &Json) -> CloudSyncParsed
fn csync_changes_json(store: &CloudSyncStore, only_dirty: Bool) -> String
fn csync_store_serialize(store: &CloudSyncStore) -> String
fn csync_store_parse(text: &String) -> CloudSyncStoreParsed
fn csync_server_new() -> CloudSyncServer
fn csync_json_error(status: Int, error: &String) -> CloudSyncHttpResponse
fn csync_server_handle( server: & mut CloudSyncServer, method: &String, target: &String, body: &String ) -> CloudSyncHttpResponse
fn csync_find(s: &String, needle: &String, start: Int) -> Int
fn csync_lower(s: &String) -> String
fn csync_is_loopback_host(host: &String) -> Bool
fn csync_parse_url(url: &String) -> CloudSyncUrl
fn csync_http_send( method: &String, url: &String, auth_token: &String, body: &String ) -> CloudSyncHttpResult
fn csync_base_trim(base_url: &String) -> String
fn csync_report_bad(error: &String) -> CloudSyncReport
fn csync_push( base_url: &String, store: & mut CloudSyncStore, auth_token: &String ) -> CloudSyncReport
fn csync_pull( base_url: &String, store: & mut CloudSyncStore, auth_token: &String, strategy: Int ) -> CloudSyncReport
fn csync_clone_conflicts(conflicts: &List<CloudSyncConflict>) -> List<CloudSyncConflict>
fn csync_sync( base_url: &String, store: & mut CloudSyncStore, auth_token: &String, strategy: Int ) -> CloudSyncReport
```
