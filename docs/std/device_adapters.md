# `std/device_adapters.yev`

YEV device-adapter decision layer (written in YEV): the
platform-independent policy for the camera, location, audio
(record/playback) and biometric adapters -- permission flows,
capability checks, session state machines, OS error mapping
and privacy gates. Codes mirror android/yev_android_logic.h
exactly, so the Android bridge and YEV app code decide
identically; std/camera.yev, std/location.yev, std/audio.yev
and std/biometric.yev remain the per-engine models this layer
feeds.

Honest scope: no hardware is touched here. The platform
adapter supplies facts (hasSystemFeature, checkSelfPermission,
SDK level, provider/enrollment state, OS error codes); this
layer decides what may be attempted, which permission step
comes next, and what an OS error means. In particular:
* a permission is requested only at the moment of need,
with rationale before a re-request, and never again after
denied-forever (system Settings is the only path);
* hardware/SDK absence never triggers a permission prompt;
* a coarse/limited location grant is never upgraded --
precision delivered is capped by the grant;
* background location is requested only after foreground;
* mic/camera capture requires foreground (or a foreground
service of the matching type);
* biometrics: NO raw biometric data exists in this layer
or may reach app code -- the OS prompt returns a verdict
(and optionally a CryptoObject-bound key use), nothing
else. Sensitive operations require STRONG + crypto
binding; a bare verdict is low-risk unlock only.
* manifest declarations are least-privilege: an app
declares exactly the permissions/features of the adapters
it opts into (the reference app opts into none of these).

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, the example below imports:

```text
import "../../std/device_adapters.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/device_adapters.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/device_adapters.yev (see docs/std/device_adapters.md).
// Build and run: yevc run examples/std/device_adapters.yev
// Expected stdout:
// min_sdk=21
// permission=android.permission.CAMERA
// feature=android.hardware.camera.any
import "../../std/device_adapters.yev";

fn main() -> Int {
    println("min_sdk=" + to_string(adp_min_sdk(ADP_CAMERA)));
    println("permission=" + adp_permission(ADP_CAMERA, 0));
    println("feature=" + adp_feature(ADP_CAMERA, 0));
    return 0;
}
```

Output:

```output
min_sdk=21
permission=android.permission.CAMERA
feature=android.hardware.camera.any
```

## Types

- `struct AdpSession`

## Constants

`ADP_CAMERA`, `ADP_LOCATION`, `ADP_AUDIO_RECORD`, `ADP_BIOMETRIC`, `ADP_AUDIO_PLAYBACK`, `ADP_BLUETOOTH`, `ADP_NFC`, `ADP_BT_SCAN`, `ADP_BT_CONNECT`, `ADP_BT_ADVERTISE`, `ADP_LOC_COARSE`, `ADP_LOC_FINE`, `ADP_LOC_BACKGROUND`, `ADP_PERM_UNKNOWN`, `ADP_PERM_GRANTED`, `ADP_PERM_DENIED`, `ADP_PERM_DENIED_FOREVER`, `ADP_PERM_LIMITED`, `ADP_PERM_UNAVAILABLE`, `ADP_PERM_NEEDS_SETTINGS`, `ADP_PERM_CANCELLED`, `ADP_ACT_READY`, `ADP_ACT_SHOW_RATIONALE`, `ADP_ACT_REQUEST`, `ADP_ACT_OPEN_SETTINGS`, `ADP_ACT_USE_LIMITED`, `ADP_ACT_UNAVAILABLE`, `ADP_ACT_ASK_LATER`, `ADP_CAP_READY`, `ADP_CAP_NO_HARDWARE`, `ADP_CAP_UNSUPPORTED_SDK`, `ADP_CAP_OS_DISABLED`, `ADP_CAP_NEEDS_PERMISSION`, `ADP_CAP_DENIED_FOREVER`, `ADP_CAP_LIMITED_READY`, `ADP_OK`, `ADP_DENIED`, `ADP_CANCELLED`, `ADP_UNAVAILABLE`, `ADP_INVALID`, `ADP_BUSY`, `ADP_ERROR`, `ADP_NOT_READY`, `ADP_LOCKED_OUT`, `ADP_TIMEOUT`, `ADP_SESS_IDLE`, `ADP_SESS_OPENING`, `ADP_SESS_ACTIVE`, `ADP_SESS_PAUSED`, `ADP_SESS_CLOSING`, `ADP_SESS_ERROR`, `ADP_EV_OPEN`, `ADP_EV_OPENED`, `ADP_EV_PAUSE`, `ADP_EV_RESUME`, `ADP_EV_CLOSE`, `ADP_EV_CLOSED`, `ADP_EV_ERROR`, `ADP_EV_RESET`, `ADP_FACT_CAMERA_HW`, `ADP_FACT_CAMERA_PERM`, `ADP_FACT_LOCATION_HW`, `ADP_FACT_GPS_HW`, `ADP_FACT_COARSE_PERM`, `ADP_FACT_FINE_PERM`, `ADP_FACT_MIC_HW`, `ADP_FACT_MIC_PERM`, `ADP_FACT_FINGERPRINT_HW`, `ADP_FACT_FACE_HW`, `ADP_FACT_VULKAN_HW`, `ADP_FACT_BLUETOOTH_HW`, `ADP_FACT_NFC_HW`, `ADP_FACT_BT_SCAN_PERM`, `ADP_FACT_BT_CONNECT_PERM`

## Functions

23 top-level functions. Methods on the types above are documented by their declarations in `std/device_adapters.yev` and by `yevc doc std/device_adapters.yev`.

```text
fn adp_copy(s: &String) -> String
fn adp_permission(adapter: Int, variant: Int) -> String
fn adp_feature(adapter: Int, variant: Int) -> String
fn adp_min_sdk(adapter: Int) -> Int
fn adp_permission_is_runtime(adapter: Int, sdk: Int) -> Bool
fn adp_perm_flow_next(state: Int, rationale: Bool, asked_before: Bool, limited_ok: Bool, user_initiated: Bool) -> Int
fn adp_capability(adapter: Int, sdk: Int, has_hardware: Bool, os_enabled: Bool, perm_state: Int) -> Int
fn adp_camera2_error(error: Int) -> Int
fn adp_biometric_error(error: Int) -> Int
fn adp_audio_error(error: Int) -> Int
fn adp_location_outcome(perm_state: Int, provider_enabled: Bool, has_provider: Bool) -> Int
fn adp_location_precision(perm_state: Int, fine_granted: Bool) -> Int
fn adp_background_location_may_request(sdk: Int, foreground_state: Int, background_state: Int) -> Bool
fn adp_capture_may_start(perm_state: Int, in_foreground: Bool, fgs_of_type_running: Bool) -> Bool
fn adp_biometric_binding_ok(strength: Int, crypto_bound: Bool, sensitive: Bool) -> Bool
fn adp_session_transition(adapter: Int, state: Int, event: Int) -> Int
fn adp_session_new(adapter: Int) -> AdpSession
fn adp_session_event(s: &mut AdpSession, event: Int, capability: Int) -> Int
fn adp_revocation_forces_stop(s: &mut AdpSession, perm_state: Int) -> Bool
fn adp_manifest_permissions(adapters: &List<Int>, location_variant: Int) -> List<String>
fn adp_manifest_features(adapters: &List<Int>, location_variant: Int) -> List<String>
fn adp_overdeclared_count(declared: &List<String>, adapters: &List<Int>, location_variant: Int) -> Int
fn adp_outcome_name(outcome: Int) -> String
```
