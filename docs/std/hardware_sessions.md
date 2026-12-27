# `std/hardware_sessions.yev`

YEV hardware-session decision/state layer (written in YEV):
the complete session policy for every device-capability
adapter enumerated in the specification documents (Mobile
Extensions ch. 6 engines: camera, location, audio record /
playback, biometric, bluetooth, NFC -- the per-engine models
are std/camera.yev, std/location.yev, std/audio.yev +
std/media_session.yev, std/biometric.yev and
std/bluetooth_nfc.yev; the permission/capability tables are
std/device_adapters.yev, which this unit builds on).

Honest scope: this layer decides; it does not touch
hardware. The platform adapter (Android bridge + toolchain
Java shim, developer writes YEV only) supplies facts and OS
outcomes -- permission state, provider/adapter on-off,
lifecycle events, OS error codes, fix/frame/tag events --
and acts on the verdicts returned here. Codes mirror
android/yev_android_logic.h (yev_hs_*) and the pure-Java
mirror android/java/com/yev/tasks/YevSessionPolicy.java.

Rules enforced here, per kind and in general:
* a session opens only on a READY / LIMITED_READY
capability verdict; opening otherwise is rejected and
changes nothing;
* callbacks carry the session generation: a callback from
a previous open (stale generation) is rejected as
HS_STALE_CALLBACK, never applied to the new session;
* lifecycle interruption is explicit per kind: camera /
mic capture stops in the background unless a foreground
service of the matching type runs, a biometric prompt
is cancelled (it cannot pause), NFC reader mode is
foreground-only, location continues only with a
background grant or FGS, playback may continue;
* process-death restore never auto-restarts camera, mic,
biometric or NFC (privacy / user presence); location
and a bonded bluetooth connection may resume when the
permission is still granted;
* permission revocation mid-session forces an immediate
stop of capture/radio sessions (device_adapters);
* every OS error maps into one taxonomy (category +
retryable + user action); unknown codes are ERROR and
never retryable-by-default;
* biometrics: NO raw biometric data exists in this layer
or may reach app code -- verdict + optional crypto
binding only (see std/device_adapters.yev);
* manifest planning is least-privilege per SDK level and
INTERNET is never justified by any of these adapters.

## Status

**(3) not yet complete in the documents' full sense** — component `hardware_sessions`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/hardware_sessions.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/hardware_sessions.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/hardware_sessions.yev (see docs/std/hardware_sessions.md).
// Build and run: yevc run examples/std/hardware_sessions.yev
// Expected stdout:
// kind=camera
// valid=true
// capture=true
import "../../std/hardware_sessions.yev";

fn main() -> Int {
    println("kind=" + hs_kind_name(HS_CAMERA));
    println("valid=" + to_string(hs_kind_valid(HS_CAMERA)));
    println("capture=" + to_string(hs_is_capture(HS_CAMERA)));
    return 0;
}
```

Output:

```output
kind=camera
valid=true
capture=true
```

## Types

- `struct HsSession`

## Constants

`HS_CAMERA`, `HS_LOCATION`, `HS_AUDIO_RECORD`, `HS_BIOMETRIC`, `HS_AUDIO_PLAYBACK`, `HS_BLUETOOTH`, `HS_NFC`, `HS_BT_SCAN`, `HS_BT_CONNECT`, `HS_BT_ADVERTISE`, `HS_IDLE`, `HS_OPENING`, `HS_ACTIVE`, `HS_PAUSED`, `HS_CLOSING`, `HS_ERROR`, `HS_INTERRUPTED`, `HS_RECOVERING`, `HS_EV_OPEN`, `HS_EV_OPENED`, `HS_EV_PAUSE`, `HS_EV_RESUME`, `HS_EV_CLOSE`, `HS_EV_CLOSED`, `HS_EV_ERROR`, `HS_EV_RESET`, `HS_EV_INTERRUPT`, `HS_EV_RECOVER`, `HS_EV_RECOVERED`, `HS_EV_CONFIGURE`, `HS_EV_START_WORK`, `HS_EV_WORK_DONE`, `HS_OK`, `HS_DENIED`, `HS_CANCELLED`, `HS_UNAVAILABLE`, `HS_INVALID`, `HS_BUSY`, `HS_ERROR_OUT`, `HS_NOT_READY`, `HS_LOCKED_OUT`, `HS_TIMEOUT`, `HS_STALE_CALLBACK`, `HS_INTERRUPTED_OUT`, `HS_CONFLICT`, `HS_LC_RESUME`, `HS_LC_PAUSE`, `HS_LC_STOP`, `HS_LC_DESTROY`, `HS_LC_CONFIG_CHANGE`, `HS_LC_PROCESS_DEATH`, `HS_LC_FOCUS_GAIN`, `HS_LC_FOCUS_LOSS`, `HS_ACT_CONTINUE`, `HS_ACT_PAUSE`, `HS_ACT_STOP`, `HS_ACT_CANCEL`, `HS_ACT_KEEP_FGS`, `HS_ACT_RESTART`, `HS_ACT_RECONFIGURE`, `HS_ACT_USER_ACTION`, `HS_INT_NONE`, `HS_INT_LIFECYCLE`, `HS_INT_AUDIO_FOCUS`, `HS_INT_PHONE_CALL`, `HS_INT_OTHER_APP`, `HS_INT_PROVIDER_OFF`, `HS_INT_ADAPTER_OFF`, `HS_INT_PERM_REVOKED`, `HS_INT_THERMAL`, `HS_INT_LOW_BATTERY`, `HS_INT_ROUTE_CHANGE`, `HS_INT_SURFACE_LOST`, `HS_INT_ENROLLMENT`, `HS_INT_TAG_LOST`, `HS_INT_DISCONNECTED`, `HS_CAT_NONE`, `HS_CAT_USER`, `HS_CAT_PERMISSION`, `HS_CAT_HARDWARE`, `HS_CAT_OS_SERVICE`, `HS_CAT_CONFIG`, `HS_CAT_TRANSIENT`, `HS_CAT_FATAL`, `HS_CAT_SECURITY`, `HS_REC_NONE`, `HS_REC_RETRY_NOW`, `HS_REC_RETRY_BACKOFF`, `HS_REC_USER_ACTION`, `HS_REC_SETTINGS`, `HS_REC_RECONFIGURE`, `HS_REC_GIVE_UP`, `HS_MAX_RECOVERIES`, `HS_ARB_ALLOW`, `HS_ARB_DENY_BUSY`, `HS_ARB_PREEMPT`, `HS_ARB_MERGE`, `HS_CAM_FMT_JPEG`, `HS_CAM_FMT_YUV`, `HS_CAM_FMT_RAW`, `HS_CAM_WORK_PREVIEW`, `HS_CAM_WORK_CAPTURING`, `HS_CAM_WORK_PROCESSING`, `HS_CAM_WORK_RECORDING`, `HS_FIX_ACCEPT`, `HS_FIX_STALE`, `HS_FIX_INACCURATE`, `HS_FIX_MOCK`, `HS_FIX_OUT_OF_ORDER`, `HS_FIX_THROTTLED`, `HS_FIX_TOO_CLOSE`, `HS_FIX_NO_PRECISION`, `HS_FOCUS_GAIN`, `HS_FOCUS_LOSS`, `HS_FOCUS_LOSS_TRANSIENT`, `HS_FOCUS_LOSS_DUCK`, `HS_PLAY_CONTINUE`, `HS_PLAY_PAUSE`, `HS_PLAY_DUCK`, `HS_PLAY_RESUME`, `HS_PLAY_STOP`

## Functions

56 top-level functions. Methods on the types above are documented by their declarations in `std/hardware_sessions.yev` and by `yevc doc std/hardware_sessions.yev`.

```text
fn hs_kind_valid(kind: Int) -> Bool
fn hs_kind_name(kind: Int) -> String
fn hs_is_capture(kind: Int) -> Bool
fn hs_requires_foreground(kind: Int, background_granted: Bool, fgs_of_type_running: Bool) -> Bool
fn hs_conflicts(a: Int, b: Int) -> Bool
fn hs_arbitrate(existing_kind: Int, existing_state: Int, new_kind: Int, existing_priority: Int, new_priority: Int) -> Int
fn hs_transition(kind: Int, state: Int, event: Int) -> Int
fn hs_session_new(kind: Int, max_duration_ms: Int) -> HsSession
fn hs_is_callback_event(event: Int) -> Bool
fn hs_session_event(s: &mut HsSession, event: Int, capability: Int, generation: Int, now_ms: Int) -> Int
fn hs_interrupt(s: &mut HsSession, reason: Int, now_ms: Int) -> Int
fn hs_check_deadline(s: &mut HsSession, now_ms: Int) -> Bool
fn hs_backoff_ms(consecutive_failures: Int) -> Int
fn hs_may_recover(kind: Int, reason: Int, perm_state: Int, in_foreground: Bool, fgs_of_type_running: Bool, adapter_or_provider_on: Bool) -> Bool
fn hs_recovery_decision(category: Int, outcome: Int, consecutive_failures: Int) -> Int
fn hs_lifecycle_action(kind: Int, lc_event: Int, state: Int, fgs_of_type_running: Bool, background_granted: Bool) -> Int
fn hs_restore_action(kind: Int, was_active: Bool, perm_state: Int, focus_regranted: Bool) -> Int
fn hs_permission(kind: Int, variant: Int, sdk: Int) -> String
fn hs_permission_is_runtime(kind: Int, variant: Int, sdk: Int) -> Bool
fn hs_permission_sequence_ok(kind: Int, variant: Int, sdk: Int, foreground_state: Int, second_state: Int) -> Bool
fn hs_perm_result_state(granted: Bool, rationale: Bool, result_present: Bool) -> Int
fn hs_capability_from_facts(kind: Int, sdk: Int, facts: Int, os_enabled: Bool) -> Int
fn hs_camera_config_outcome(width: Int, height: Int, fps: Int, max_width: Int, max_height: Int, max_fps: Int, format: Int, flash_on: Bool, has_flash: Bool) -> Int
fn hs_camera_zoom_ok(zoom_milli: Int, min_milli: Int, max_milli: Int) -> Bool
fn hs_camera_work_transition(work: Int, event: Int) -> Int
fn hs_camera_capture_failure(reason: Int) -> Int
fn hs_location_config_outcome(interval_ms: Int, min_interval_ms: Int, min_distance_milli: Int, max_wait_ms: Int, batch_count: Int, priority: Int, background: Bool, background_granted: Bool) -> Int
fn hs_location_fix_decision(now_ms: Int, fix_ms: Int, accuracy_m: Int, max_accuracy_m: Int, precision: Int, is_mock: Bool, allow_mock: Bool, last_fix_ms: Int, min_interval_ms: Int, moved_milli: Int, min_distance_milli: Int) -> Int
fn hs_location_provider_status(status: Int) -> Int
fn hs_audio_rate_ok(rate: Int) -> Bool
fn hs_audio_config_outcome(rate: Int, channels: Int, bits: Int, buffer_frames: Int, min_buffer_frames: Int) -> Int
fn hs_audio_frames_for_ms(rate: Int, ms: Int) -> Int
fn hs_audio_bytes(rate: Int, channels: Int, bits: Int, ms: Int) -> Int
fn hs_recording_cap_reached(bytes: Int, max_bytes: Int, duration_ms: Int, max_duration_ms: Int) -> Bool
fn hs_playback_focus_action(focus_event: Int, duckable: Bool, was_playing: Bool) -> Int
fn hs_playback_position_clamp(position_ms: Int, duration_ms: Int) -> Int
fn hs_biometric_config_outcome(strength: Int, required_strength: Int, crypto_bound: Bool, sensitive: Bool, negative_button: Bool, device_credential: Bool) -> Int
fn hs_biometric_may_prompt(now_ms: Int, lockout_until_ms: Int, permanent_lockout: Bool, enrolled: Bool) -> Int
fn hs_biometric_enrollment_valid(issued_version: Int, current_version: Int) -> Bool
fn hs_bt_scan_may_start(adapter_on: Bool, perm_state: Int, scans_in_window: Int, window_ms: Int, requested_duration_ms: Int) -> Int
fn hs_bt_sighting_accept(rssi: Int, min_rssi: Int, duplicate: Bool, last_seen_ms: Int, now_ms: Int, dedup_window_ms: Int) -> Bool
fn hs_bt_mtu_clamp(requested: Int) -> Int
fn hs_bt_gatt_may(connected: Bool, properties: Int, op: Int) -> Int
fn hs_bt_scan_failure(error_code: Int) -> Int
fn hs_bt_gatt_status(status: Int) -> Int
fn hs_bt_reconnect_decision(attempts: Int, adapter_on: Bool, perm_state: Int, bonded: Bool) -> Int
fn hs_nfc_may_start(adapter_on: Bool, in_foreground: Bool, reader_mode: Bool) -> Int
fn hs_nfc_tag_decision(tag_present: Bool, write: Bool, writable: Bool, capacity_bytes: Int, payload_bytes: Int) -> Int
fn hs_nfc_error(family: Int) -> Int
fn hs_outcome_category(outcome: Int) -> Int
fn hs_error_retryable(category: Int, outcome: Int) -> Bool
fn hs_security_exception_outcome() -> Int
fn hs_outcome_name(outcome: Int) -> String
fn hs_manifest_permissions(kinds: &List<Int>, location_variant: Int, bt_variant_mask: Int, sdk: Int) -> List<String>
fn hs_manifest_features(kinds: &List<Int>, location_variant: Int) -> List<String>
fn hs_overdeclared_count(declared: &List<String>, kinds: &List<Int>, location_variant: Int, bt_variant_mask: Int, sdk: Int) -> Int
```
