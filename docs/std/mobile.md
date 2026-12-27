# `std/mobile.yev`

YEV mobile engine (written in YEV): the platform-independent core
of the YEV Mobile Extensions Specification 0.1 -- AppModel,
LifecycleEngine, PermissionBroker, CapabilityRegistry,
BackgroundScheduler, Notifications + DeepLinks, OfflineSync and
Diagnostics redaction.

Honest scope: this is the decision/model layer an app and a
platform adapter share. It does NOT talk to Android/iOS: there is
no OS permission prompt, no real background execution, no push
delivery and no network here. The platform adapter feeds real
events/results in (lifecycle events, the OS permission outcome,
device conditions, server conflict versions) and acts on the
verdicts this layer returns. That split is deliberate: the spec
forbids hiding platform differences behind a fake unified API, so
every place the OS decides is an explicit input, and nothing here
promises what only the OS can grant (see
mob_bg_execution_guarantee: always "none-best-effort").

Rules enforced here, straight from the spec:
* lifecycle moves only through valid transitions; an invalid
event changes nothing and is counted, never silently applied.
* a permission is requested only with a declared, human reason;
denial disables that feature only, never the whole app.
* capability answers name WHY something is unavailable
(platform / OS version / device class), and differences
between two devices are listable, not hidden.
* background work is best-effort with declared constraints
(network / charging / battery / window); no false promise.
* notification text carrying sensitive data (email, phone,
secret-looking words) is rejected before it can reach a
lock screen; deep-link parameters are validated per route.
* offline sync conflict policy is explicit PER MODEL. There is
deliberately no global "latest wins": registering that (or
enqueueing for a model with no policy) is refused.
* diagnostics text is redacted (secrets, emails, phones)
before it is stored or shown.

## Adapter status

Adapter status (closure36-c): DECISION/MODEL LAYER in
std. The Tasks app imports this unit and its Android
bridge feeds real lifecycle/permission/settings events
into that app's contract, which is the one wired consumer;
there is no generic mobile runtime that runs an arbitrary
YEV app on Android, and no iOS adapter at all.

## Status

**(3) not yet complete in the documents' full sense** — component `mobile`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/mobile.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/mobile.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/mobile.yev (see docs/std/mobile.md).
// Build and run: yevc run examples/std/mobile.yev
// Expected stdout:
// screens=1
// route=/home
import "../../std/mobile.yev";

fn main() -> Int {
    var app = mob_app_new(&"com.example.yev", &"YEV Demo", 1);
    mob_app_add_screen(&mut app, &"home", &"/home", &"");
    mob_app_set_entry(&mut app, &"home");
    println("screens=" + to_string(mob_app_screen_count(&app)));
    println("route=" + mob_app_screen_route(&app, &"home"));
    return 0;
}
```

Output:

```output
screens=1
route=/home
```

## Types

- `struct MobSpan`
- `struct MobScreen`
- `struct MobResource`
- `struct MobApp`
- `struct MobLifecycle`
- `struct MobParsedUint`
- `struct MobPermission`
- `struct MobAuditEntry`
- `struct MobPermissionBroker`
- `struct MobCapability`
- `struct MobCapabilityRegistry`
- `struct MobBgConditions`
- `struct MobBgTask`
- `struct MobBackgroundScheduler`
- `struct MobNotifChannel`
- `struct MobNotification`
- `struct MobNotificationCenter`
- `struct MobLinkRoute`
- `struct MobLinkRouter`
- `struct MobLinkResult`
- `struct MobSyncModel`
- `struct MobSyncOp`
- `struct MobSyncQueue`
- `struct MobVersion`
- `struct MobSemver`
- `struct MobDecoded`
- `struct MobSyncUint`
- `struct MobSyncRestore`
- `struct MobBgRestore`
- `struct MobNotifRestore`

## Constants

`MOB_PLATFORM_UNKNOWN`, `MOB_PLATFORM_ANDROID`, `MOB_PLATFORM_IOS`, `MOB_RESOURCE_IMAGE`, `MOB_RESOURCE_STRING`, `MOB_RESOURCE_FONT`, `MOB_RESOURCE_DATA`, `MOB_LC_NOT_LAUNCHED`, `MOB_LC_LAUNCHING`, `MOB_LC_ACTIVE`, `MOB_LC_INACTIVE`, `MOB_LC_BACKGROUND`, `MOB_LC_SUSPENDED`, `MOB_LC_TERMINATED`, `MOB_LC_EVENT_LAUNCH`, `MOB_LC_EVENT_BECAME_ACTIVE`, `MOB_LC_EVENT_BECAME_INACTIVE`, `MOB_LC_EVENT_ENTER_BACKGROUND`, `MOB_LC_EVENT_SUSPEND`, `MOB_LC_EVENT_MEMORY_PRESSURE`, `MOB_LC_EVENT_PERMISSION_CHANGED`, `MOB_LC_EVENT_TERMINATE`, `MOB_LC_MAX_SAVED_ENTRIES`, `MOB_LC_MAX_SAVED_KEY`, `MOB_LC_MAX_SAVED_VALUE`, `MOB_LC_MAX_SAVED_TOTAL`, `MOB_PERM_UNKNOWN`, `MOB_PERM_GRANTED`, `MOB_PERM_DENIED`, `MOB_PERM_DENIED_FOREVER`, `MOB_PERM_LIMITED`, `MOB_PERM_UNAVAILABLE`, `MOB_PERM_NEEDS_SETTINGS`, `MOB_PERM_CANCELLED`, `MOB_PERM_REQUEST_REJECTED`, `MOB_AUDIT_DECLARE`, `MOB_AUDIT_REQUEST`, `MOB_AUDIT_REQUEST_REJECTED`, `MOB_AUDIT_REQUEST_BLOCKED`, `MOB_AUDIT_STATE_CHANGED`, `MOB_CAP_AVAILABLE`, `MOB_CAP_NOT_REGISTERED`, `MOB_CAP_WRONG_PLATFORM`, `MOB_CAP_OS_TOO_OLD`, `MOB_CAP_OS_TOO_NEW`, `MOB_CAP_WRONG_DEVICE`, `MOB_CAP_DISABLED`, `MOB_BG_SHORT`, `MOB_BG_DEFERRED`, `MOB_BG_RESUMABLE`, `MOB_BG_NET_NONE`, `MOB_BG_NET_ANY`, `MOB_BG_NET_UNMETERED`, `MOB_BG_PENDING`, `MOB_BG_RUNNING`, `MOB_BG_COMPLETED`, `MOB_BG_FAILED`, `MOB_BG_CANCELLED`, `MOB_BG_EXPIRED`, `MOB_NOTIF_OK`, `MOB_NOTIF_NO_CHANNEL`, `MOB_NOTIF_EMPTY_TITLE`, `MOB_NOTIF_TOO_LONG`, `MOB_NOTIF_SENSITIVE`, `MOB_NOTIF_WRONG_CATEGORY`, `MOB_NOTIF_MAX_TITLE`, `MOB_NOTIF_MAX_BODY`, `MOB_LINK_OK`, `MOB_LINK_BAD_URL`, `MOB_LINK_BAD_SCHEME`, `MOB_LINK_BAD_HOST`, `MOB_LINK_NO_ROUTE`, `MOB_LINK_BAD_PARAM`, `MOB_LINK_SENSITIVE_QUERY`, `MOB_LINK_TRAVERSAL`, `MOB_PARAM_INT`, `MOB_PARAM_SLUG`, `MOB_PARAM_TEXT`, `MOB_SYNC_POLICY_MANUAL`, `MOB_SYNC_POLICY_SERVER_WINS`, `MOB_SYNC_POLICY_CLIENT_WINS`, `MOB_SYNC_POLICY_MERGE_FIELDS`, `MOB_SYNC_POLICY_APPEND_ONLY`, `MOB_SYNC_POLICY_REJECT_IF_STALE`, `MOB_SYNC_POLICY_LATEST_WINS`, `MOB_SYNC_CREATE`, `MOB_SYNC_UPDATE`, `MOB_SYNC_DELETE`, `MOB_SYNC_PENDING`, `MOB_SYNC_RUNNING`, `MOB_SYNC_FAILED`, `MOB_SYNC_NEEDS_INTERVENTION`, `MOB_SYNC_DONE`, `MOB_SYNC_MAX_PAYLOAD`, `MOB_SYNC_MAX_ATTEMPTS`, `MOB_UPDATE_NONE`, `MOB_UPDATE_OPTIONAL`, `MOB_UPDATE_FORCED`, `MOB_NOTIF_DELIVER`, `MOB_NOTIF_DEFER_QUIET`, `MOB_NOTIF_REJECT`, `MOB_BG_KEEP`, `MOB_BG_REPLACE`, `MOB_PERM_ASK`, `MOB_PERM_ALREADY_GRANTED`, `MOB_PERM_GO_SETTINGS`, `MOB_PERM_FEATURE_OFF`, `MOB_PERM_NOT_DECLARED`

## Functions

158 top-level functions. Methods on the types above are documented by their declarations in `std/mobile.yev` and by `yevc doc std/mobile.yev`.

```text
fn mob_copy(s: &String) -> String
fn mob_is_space(b: Int) -> Bool
fn mob_is_digit(b: Int) -> Bool
fn mob_is_alpha(b: Int) -> Bool
fn mob_is_alnum(b: Int) -> Bool
fn mob_lower_byte(b: Int) -> Int
fn mob_is_blank(s: &String) -> Bool
fn mob_trim(s: &String) -> String
fn mob_starts_with(s: &String, prefix: &String) -> Bool
fn mob_index_of(s: &String, needle: &String) -> Int
fn mob_join_pieces(parts: List<String>) -> String
fn mob_split(s: &String, sep: &String) -> List<String>
fn mob_int_str(n: Int) -> String
fn mob_word_at(s: &String, i: Int, word: &String) -> Bool
fn mob_contains_word_ci(s: &String, word: &String) -> Bool
fn mob_list_contains(xs: &List<String>, v: &String) -> Bool
fn mob_secret_keywords() -> List<String>
fn mob_no_span() -> MobSpan
fn mob_email_span(s: &String) -> MobSpan
fn mob_phone_span(s: &String) -> MobSpan
fn mob_has_secret_word(s: &String) -> Bool
fn mob_contains_sensitive(s: &String) -> Bool
fn mob_redact_spans(s: &String, email: Bool) -> String
fn mob_redact_assignments(s: &String) -> String
fn mob_redact(s: &String) -> String
fn mob_diag_event(category: &String, message: &String) -> String
fn mob_app_new(id: &String, name: &String, version_code: Int) -> MobApp
fn mob_app_screen_index(app: &MobApp, name: &String) -> Int
fn mob_app_add_screen(app: &mut MobApp, name: &String, route: &String, permission: &String) -> Bool
fn mob_app_set_entry(app: &mut MobApp, name: &String) -> Bool
fn mob_app_add_resource(app: &mut MobApp, name: &String, kind: Int, path: &String, bytes: Int) -> Bool
fn mob_app_screen_count(app: &MobApp) -> Int
fn mob_app_resource_count(app: &MobApp) -> Int
fn mob_app_resource_bytes(app: &MobApp) -> Int
fn mob_app_screen_route(app: &MobApp, name: &String) -> String
fn mob_app_declared_permissions(app: &MobApp) -> List<String>
fn mob_app_validation_errors(app: &MobApp) -> List<String>
fn mob_app_is_valid(app: &MobApp) -> Bool
fn mob_lifecycle_new() -> MobLifecycle
fn mob_lifecycle_state(eng: &MobLifecycle) -> Int
fn mob_lifecycle_state_name(state: Int) -> String
fn mob_lifecycle_next_state(state: Int, event: Int) -> Int
fn mob_lifecycle_can_dispatch(eng: &MobLifecycle, event: Int) -> Bool
fn mob_lifecycle_dispatch(eng: &mut MobLifecycle, event: Int) -> Bool
fn mob_lifecycle_is_foreground(eng: &MobLifecycle) -> Bool
fn mob_lifecycle_ack_cache_trim(eng: &mut MobLifecycle) -> Bool
fn mob_lifecycle_save(eng: &mut MobLifecycle, key: &String, value: &String) -> Bool
fn mob_lifecycle_saved_get(eng: &MobLifecycle, key: &String) -> Option<String>
fn mob_lifecycle_saved_count(eng: &MobLifecycle) -> Int
fn mob_checksum(s: &String) -> Int
fn mob_lifecycle_snapshot(eng: &MobLifecycle) -> String
fn mob_parse_uint(s: &String, at: Int, limit: Int) -> MobParsedUint
fn mob_lifecycle_restore(eng: &mut MobLifecycle, snapshot: &String) -> Bool
fn mob_perm_broker_new() -> MobPermissionBroker
fn mob_perm_state_name(state: Int) -> String
fn mob_perm_index(broker: &MobPermissionBroker, name: &String) -> Int
fn mob_perm_audit(broker: &mut MobPermissionBroker, name: &String, action: Int, detail: &String) -> Unit
fn mob_perm_reason_ok(reason: &String) -> Bool
fn mob_perm_declare(broker: &mut MobPermissionBroker, name: &String, feature: &String, reason: &String) -> Bool
fn mob_perm_state(broker: &MobPermissionBroker, name: &String) -> Int
fn mob_perm_request_count(broker: &MobPermissionBroker, name: &String) -> Int
fn mob_perm_set_state(broker: &mut MobPermissionBroker, name: &String, state: Int) -> Bool
fn mob_perm_request(broker: &mut MobPermissionBroker, name: &String, reason: &String, os_result: Int) -> Int
fn mob_perm_feature_enabled(broker: &MobPermissionBroker, feature: &String) -> Bool
fn mob_perm_feature_limited(broker: &MobPermissionBroker, feature: &String) -> Bool
fn mob_perm_audit_count(broker: &MobPermissionBroker) -> Int
fn mob_perm_audit_action(broker: &MobPermissionBroker, index: Int) -> Int
fn mob_perm_audit_detail(broker: &MobPermissionBroker, index: Int) -> String
fn mob_cap_registry_new() -> MobCapabilityRegistry
fn mob_cap_status_name(status: Int) -> String
fn mob_cap_register(reg: &mut MobCapabilityRegistry, name: &String, platform: Int, min_os: Int, max_os: Int, device_class: &String, enabled: Bool, note: &String) -> Bool
fn mob_cap_check(reg: &MobCapabilityRegistry, name: &String, platform: Int, os_version: Int, device_class: &String) -> Int
fn mob_cap_is_available(reg: &MobCapabilityRegistry, name: &String, platform: Int, os_version: Int, device_class: &String) -> Bool
fn mob_cap_note(reg: &MobCapabilityRegistry, name: &String, platform: Int) -> String
fn mob_cap_differences(reg: &MobCapabilityRegistry, platform_a: Int, os_a: Int, device_a: &String, platform_b: Int, os_b: Int, device_b: &String) -> List<String>
fn mob_bg_scheduler_new() -> MobBackgroundScheduler
fn mob_bg_conditions(now: Int, network: Int, charging: Bool, battery_percent: Int) -> MobBgConditions
fn mob_bg_execution_guarantee() -> String
fn mob_bg_task_index(sched: &MobBackgroundScheduler, id: Int) -> Int
fn mob_bg_schedule(sched: &mut MobBackgroundScheduler, name: &String, kind: Int, requires_network: Int, requires_charging: Bool, min_battery: Int, earliest: Int, deadline: Int, max_attempts: Int) -> Int
fn mob_bg_state(sched: &MobBackgroundScheduler, id: Int) -> Int
fn mob_bg_progress(sched: &MobBackgroundScheduler, id: Int) -> Int
fn mob_bg_attempts(sched: &MobBackgroundScheduler, id: Int) -> Int
fn mob_bg_eligible(sched: &MobBackgroundScheduler, id: Int, cond: &MobBgConditions) -> Bool
fn mob_bg_next_eligible(sched: &MobBackgroundScheduler, cond: &MobBgConditions) -> Int
fn mob_bg_start(sched: &mut MobBackgroundScheduler, id: Int, cond: &MobBgConditions) -> Bool
fn mob_bg_complete(sched: &mut MobBackgroundScheduler, id: Int) -> Bool
fn mob_bg_fail(sched: &mut MobBackgroundScheduler, id: Int) -> Bool
fn mob_bg_update_progress(sched: &mut MobBackgroundScheduler, id: Int, progress: Int) -> Bool
fn mob_bg_cancel(sched: &mut MobBackgroundScheduler, id: Int) -> Bool
fn mob_bg_expire_overdue(sched: &mut MobBackgroundScheduler, now: Int) -> Int
fn mob_bg_count_in_state(sched: &MobBackgroundScheduler, state: Int) -> Int
fn mob_notif_center_new() -> MobNotificationCenter
fn mob_notif_add_channel(center: &mut MobNotificationCenter, id: &String, name: &String, category: &String, importance: Int) -> Bool
fn mob_notif_channel_index(center: &MobNotificationCenter, id: &String) -> Int
fn mob_notif_validate(center: &MobNotificationCenter, channel_id: &String, title: &String, body: &String, category: &String) -> Int
fn mob_notif_queue(center: &mut MobNotificationCenter, channel_id: &String, title: &String, body: &String, category: &String) -> Int
fn mob_notif_queued_count(center: &MobNotificationCenter) -> Int
fn mob_link_router_new() -> MobLinkRouter
fn mob_link_allow_scheme(router: &mut MobLinkRouter, scheme: &String) -> Bool
fn mob_link_allow_host(router: &mut MobLinkRouter, host: &String) -> Bool
fn mob_link_add_route(router: &mut MobLinkRouter, pattern: &String, screen: &String, param_kinds: List<Int>) -> Bool
fn mob_link_param_ok(value: &String, kind: Int) -> Bool
fn mob_link_invalid(error: Int) -> MobLinkResult
fn mob_link_parse(router: &MobLinkRouter, url: &String) -> MobLinkResult
fn mob_link_param(result: &MobLinkResult, name: &String) -> Option<String>
fn mob_sync_new() -> MobSyncQueue
fn mob_sync_policy_name(policy: Int) -> String
fn mob_sync_model_index(queue: &MobSyncQueue, name: &String) -> Int
fn mob_sync_register_model(queue: &mut MobSyncQueue, name: &String, policy: Int) -> Bool
fn mob_sync_model_policy(queue: &MobSyncQueue, name: &String) -> Int
fn mob_sync_op_index(queue: &MobSyncQueue, id: Int) -> Int
fn mob_sync_enqueue(queue: &mut MobSyncQueue, model: &String, entity_id: &String, kind: Int, payload: &String, base_version: Int, idempotency_key: &String) -> Int
fn mob_sync_state(queue: &MobSyncQueue, id: Int) -> Int
fn mob_sync_resolution(queue: &MobSyncQueue, id: Int) -> String
fn mob_sync_base_version(queue: &MobSyncQueue, id: Int) -> Int
fn mob_sync_count_in_state(queue: &MobSyncQueue, state: Int) -> Int
fn mob_sync_next_pending(queue: &MobSyncQueue) -> Int
fn mob_sync_start(queue: &mut MobSyncQueue, id: Int) -> Bool
fn mob_sync_ack(queue: &mut MobSyncQueue, id: Int) -> Bool
fn mob_sync_fail(queue: &mut MobSyncQueue, id: Int, error: &String, retryable: Bool) -> Bool
fn mob_sync_conflict(queue: &mut MobSyncQueue, id: Int, server_version: Int, fields_disjoint: Bool) -> Int
fn mob_sync_resolve(queue: &mut MobSyncQueue, id: Int, keep_local: Bool, server_version: Int) -> Bool
fn mob_sync_prune_finished(queue: &mut MobSyncQueue) -> Int
fn mob_backoff_ms(attempt: Int, base_ms: Int, cap_ms: Int, seed: Int) -> Int
fn mob_version_parse(text: &String) -> MobVersion
fn mob_version_compare(a: &String, b: &String) -> Int
fn mob_update_decision(current: &String, latest: &String, minimum: &String) -> Int
fn mob_semver_invalid() -> MobSemver
fn mob_semver_ident_ok(ident: &String, numeric_no_leading_zero: Bool) -> Bool
fn mob_semver_parse(text: &String) -> MobSemver
fn mob_semver_is_numeric(ident: &String) -> Bool
fn mob_semver_compare(a: &String, b: &String) -> Int
fn mob_lower_str(s: &String) -> String
fn mob_list_contains_ci(list: &List<String>, value: &String) -> Bool
fn mob_hex_value(b: Int) -> Int
fn mob_percent_decode(s: &String, plus_as_space: Bool) -> MobDecoded
fn mob_percent_encode(s: &String) -> String
fn mob_link_build(scheme: &String, host: &String, segments: &List<String>, query_names: &List<String>, query_values: &List<String>) -> String
fn mob_notif_quiet_active(minute_of_day: Int, start: Int, end: Int) -> Bool
fn mob_notif_quiet_remaining(minute_of_day: Int, start: Int, end: Int) -> Int
fn mob_notif_decision(center: &MobNotificationCenter, channel_id: &String, title: &String, body: &String, category: &String, minute_of_day: Int, quiet_start: Int, quiet_end: Int, urgent: Bool) -> Int
fn mob_bg_schedule_unique(sched: &mut MobBackgroundScheduler, name: &String, policy: Int, kind: Int, requires_network: Int, requires_charging: Bool, min_battery: Int, earliest: Int, deadline: Int, max_attempts: Int) -> Int
fn mob_perm_ask_decision(broker: &MobPermissionBroker, name: &String) -> Int
fn mob_sync_escape(s: &String) -> String
fn mob_sync_unescape(s: &String) -> MobDecoded
fn mob_sync_parse_uint(s: &String) -> MobSyncUint
fn mob_sync_snapshot(queue: &MobSyncQueue) -> String
fn mob_sync_restore_fail(message: &String) -> MobSyncRestore
fn mob_sync_restore(text: &String) -> MobSyncRestore
fn mob_bg_restore_fail(message: &String) -> MobBgRestore
fn mob_bg_snapshot(sched: &MobBackgroundScheduler) -> String
fn mob_snapshot_checksum_ok(lines: &List<String>, sum_at: Int) -> Bool
fn mob_snapshot_sum_line(lines: &List<String>) -> Int
fn mob_bg_restore(text: &String) -> MobBgRestore
fn mob_notif_restore_fail(message: &String) -> MobNotifRestore
fn mob_notif_snapshot(center: &MobNotificationCenter) -> String
fn mob_notif_restore(text: &String) -> MobNotifRestore
```
