# `std/android_decisions.yev`

YEV standard library: Android IME, exact-alarm and
AAB split decision layer (written in YEV) -- closure
batch 11, stages 10-13; closure16 adds notification
permission, foreground-service type and media/photo
access decisions at the end of this unit.

docs/closure-stage10.md lists Android remainders
including "IME InputConnection, scheduled reminders /
exact alarm (permission decision), AAB splits". This
unit is the platform-independent decision layer for
those three, in the same style as
std/device_adapters.yev: the Android bridge supplies
facts (EditorInfo fields, SDK level,
canScheduleExactAlarms, device spec), this layer
decides, and the constants mirror the Android SDK
exactly so both sides decide identically. No device
is touched; device proof is the last stage, as
ordered. Nothing here is in yev.device / yev.media.

1. IME: EditorInfo inputType / imeOptions decoding
into a keyboard plan (class, variation, password
handling -- no suggestions, no learning -- action
button, multiline, enter-key behaviour), the
InputConnection composing-text state machine
(setComposingText / commitText /
finishComposingText / deleteSurroundingText /
selection), and the manifest service declaration
an IME must ship. Offsets inside the state machine
are codepoint indices; conversion helpers to and
from Android's UTF-16 code-unit offsets are
provided for the bridge.

2. Exact alarms: the permission decision across SDK
levels (no permission before 31,
SCHEDULE_EXACT_ALARM user grant on 31+,
USE_EXACT_ALARM auto-grant on 33+ only for
alarm-clock / calendar categories), the fallback
ladder (exact-and-allow-while-idle -> exact ->
window -> inexact), the idle quota decision, and
the manifest / Settings-intent strings.

3. AAB splits: split selection for a device spec
(ABI by device preference order, density bucket
smallest-not-smaller, language exact -> language
-> default), split naming as bundletool produces
it, the 64-bit requirement decision, and feature
module delivery-mode decision (install-time /
on-demand / conditional).

## Status

**(2) complete except deferred device/platform proof** — component `android`; audit basis: closure16-d (2) list #30. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/android_decisions.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/android_decisions.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/android_decisions.yev (see docs/std/android_decisions.md).
// Build and run: yevc run examples/std/android_decisions.yev
// Expected stdout:
// go=Go
import "../../std/android_decisions.yev";

fn main() -> Int {
    println("go=" + and11_ime_action_label(AND11_IME_ACTION_GO));
    return 0;
}
```

Output:

```output
go=Go
```

## Types

- `struct And11ImePlan`
- `struct And11ImeState`
- `struct And11AlarmDecision`
- `struct And11SplitPlan`
- `struct And11NotifDecision`
- `struct And11FgsDecision`
- `struct And11MediaDecision`
- `struct And11PermDecision`
- `struct And11BgDecision`
- `struct And11FgsStartDecision`

## Constants

`AND11_INPUT_CLASS_TEXT`, `AND11_INPUT_CLASS_NUMBER`, `AND11_INPUT_CLASS_PHONE`, `AND11_INPUT_CLASS_DATETIME`, `AND11_TEXT_VAR_URI`, `AND11_TEXT_VAR_EMAIL`, `AND11_TEXT_VAR_PASSWORD`, `AND11_TEXT_VAR_VISIBLE_PASSWORD`, `AND11_TEXT_VAR_WEB_EMAIL`, `AND11_TEXT_VAR_WEB_PASSWORD`, `AND11_TEXT_FLAG_CAP_CHARACTERS`, `AND11_TEXT_FLAG_CAP_WORDS`, `AND11_TEXT_FLAG_CAP_SENTENCES`, `AND11_TEXT_FLAG_AUTO_CORRECT`, `AND11_TEXT_FLAG_AUTO_COMPLETE`, `AND11_TEXT_FLAG_MULTI_LINE`, `AND11_TEXT_FLAG_NO_SUGGESTIONS`, `AND11_NUMBER_FLAG_SIGNED`, `AND11_NUMBER_FLAG_DECIMAL`, `AND11_IME_ACTION_UNSPECIFIED`, `AND11_IME_ACTION_NONE`, `AND11_IME_ACTION_GO`, `AND11_IME_ACTION_SEARCH`, `AND11_IME_ACTION_SEND`, `AND11_IME_ACTION_NEXT`, `AND11_IME_ACTION_DONE`, `AND11_IME_ACTION_PREVIOUS`, `AND11_IME_FLAG_NO_FULLSCREEN`, `AND11_IME_FLAG_NO_EXTRACT_UI`, `AND11_IME_FLAG_NO_ENTER_ACTION`, `AND11_KB_TEXT`, `AND11_KB_NUMBER`, `AND11_KB_PHONE`, `AND11_KB_DATETIME`, `AND11_KB_EMAIL`, `AND11_KB_URI`, `AND11_KB_PASSWORD`, `AND11_ALARM_RTC_WAKEUP`, `AND11_ALARM_RTC`, `AND11_ALARM_ELAPSED_WAKEUP`, `AND11_ALARM_ELAPSED`, `AND11_ALARM_CAT_OTHER`, `AND11_ALARM_CAT_ALARM_CLOCK`, `AND11_ALARM_CAT_CALENDAR`, `AND11_ALARM_CAT_REMINDER`, `AND11_ALARM_ACT_EXACT_IDLE`, `AND11_ALARM_ACT_EXACT`, `AND11_ALARM_ACT_WINDOW`, `AND11_ALARM_ACT_INEXACT`, `AND11_ALARM_ACT_REQUEST_PERMISSION`, `AND11_DELIVERY_INSTALL_TIME`, `AND11_DELIVERY_ON_DEMAND`, `AND11_DELIVERY_CONDITIONAL`, `AND11_NOTIF_CAN_POST`, `AND11_NOTIF_MUST_REQUEST`, `AND11_NOTIF_DENIED_FALLBACK`, `AND11_NOTIF_MANIFEST_MISSING`, `AND11_FGS_CAN_START`, `AND11_FGS_UNKNOWN_TYPE`, `AND11_FGS_TYPE_NOT_DECLARED`, `AND11_FGS_PERMISSION_MISSING`, `AND11_FGS_WHILE_IN_USE_REQUIRED`, `AND11_MEDIA_FULL`, `AND11_MEDIA_LIMITED_SELECTED`, `AND11_MEDIA_PICKER_ONLY`, `AND11_MEDIA_DENIED`, `AND11_MEDIA_LEGACY`, `AND11_PERM_CAN_USE`, `AND11_PERM_MUST_REQUEST`, `AND11_PERM_DENIED_FALLBACK`, `AND11_PERM_MANIFEST_MISSING`, `AND11_PERM_FOREGROUND_FIRST`, `AND11_PERM_UNKNOWN_CAPABILITY`, `AND11_PERM_SETTINGS_GRANT`, `AND11_BUCKET_ACTIVE`, `AND11_BUCKET_WORKING_SET`, `AND11_BUCKET_FREQUENT`, `AND11_BUCKET_RARE`, `AND11_BUCKET_RESTRICTED`, `AND11_BUCKET_NEVER`, `AND11_BG_RUN_NOW`, `AND11_BG_DEFER`, `AND11_BG_USER_INITIATED_ONLY`, `AND11_BG_BLOCKED`, `AND11_FGS_START_OK`, `AND11_FGS_START_BLOCKED_BACKGROUND`, `AND11_FGS_START_UNKNOWN_EXEMPTION`

## Functions

45 top-level functions. Methods on the types above are documented by their declarations in `std/android_decisions.yev` and by `yevc doc std/android_decisions.yev`.

```text
fn and11_copy(s: &String) -> String
fn and11_ime_action_label(action: Int) -> String
fn and11_ime_plan(input_type: Int, ime_options: Int) -> And11ImePlan
fn and11_xml_escape_attr(s: &String) -> String
fn and11_ime_manifest_service(service_class: &String, label: &String) -> String
fn and11_ime_state_new(text: &String) -> And11ImeState
fn and11_codepoint_count(text: &String) -> Int
fn and11_utf8_step(text: &String, pos: Int) -> Int
fn and11_byte_offset(text: &String, index: Int) -> Int
fn and11_utf16_length(text: &String) -> Int
fn and11_to_utf16_offset(text: &String, index: Int) -> Int
fn and11_ime_replace(state: &mut And11ImeState, start: Int, end: Int, replacement: &String) -> Unit
fn and11_ime_set_composing(state: &mut And11ImeState, composing: &String, new_cursor: Int) -> Unit
fn and11_ime_commit(state: &mut And11ImeState, committed: &String, new_cursor: Int) -> Unit
fn and11_ime_finish_composing( state: &mut And11ImeState) -> Unit
fn and11_ime_delete_surrounding( state: &mut And11ImeState, before: Int, after: Int) -> Unit
fn and11_ime_set_selection(state: &mut And11ImeState, start: Int, end: Int) -> Bool
fn and11_ime_text_before_cursor( state: &And11ImeState, count: Int) -> String
fn and11_alarm_decide(sdk: Int, can_schedule_exact: Bool, category: Int, needs_idle: Bool, exact_required: Bool) -> And11AlarmDecision
fn and11_alarm_idle_quota_ok(last_idle_alarm_ms: Int, now_ms: Int, whitelisted: Bool) -> Bool
fn and11_density_buckets() -> List<Int>
fn and11_density_name(dpi: Int) -> String
fn and11_density_bucket(device_dpi: Int) -> Int
fn and11_split_name(kind: &String, value: &String) -> String
fn and11_choose_abi(device_abis: &List<String>, bundle_abis: &List<String>) -> String
fn and11_abi_is_64bit(abi: &String) -> Bool
fn and11_bundle_64bit_ok(bundle_abis: &List<String>, has_native_code: Bool) -> Bool
fn and11_locale_lower(s: &String) -> String
fn and11_choose_language(device_locale: &String, bundle_languages: &List<String>) -> String
fn and11_split_plan(device_abis: &List<String>, device_dpi: Int, device_locale: &String, bundle_abis: &List<String>, bundle_densities: &List<Int>, bundle_languages: &List<String>, has_native_code: Bool) -> And11SplitPlan
fn and11_delivery_mode(module_bytes: Int, usage_percent: Int, needs_device_feature: Bool, feature_present: Bool) -> Int
fn and11_notification_decide(sdk: Int, declared_in_manifest: Bool, granted: Bool, can_request: Bool) -> And11NotifDecision
fn and11_fgs_permission(fgs_type: &String) -> String
fn and11_fgs_decide(sdk: Int, fgs_type: &String, declared_type: &String, type_permission_granted: Bool, runtime_permission_granted: Bool, while_in_use: Bool) -> And11FgsDecision
fn and11_media_permission(kind: &String) -> String
fn and11_media_decide(sdk: Int, kind: &String, granular_granted: Bool, partial_granted: Bool, legacy_granted: Bool) -> And11MediaDecision
fn and11_perm_rule(sdk: Int, capability: &String) -> (String, Int, Bool)
fn and11_runtime_permission_decide(sdk: Int, capability: &String, declared_in_manifest: Bool, granted: Bool, can_request: Bool, foreground_granted: Bool) -> And11PermDecision
fn and11_special_access_settings_action( capability: &String) -> String
fn and11_special_decision(action: Int, permission: &String, reason: &String) -> And11PermDecision
fn and11_special_access_decide(sdk: Int, capability: &String, declared: Bool, granted: Bool) -> And11PermDecision
fn and11_bg_decision(action: Int, minutes: Int, expedited: Bool, reason: &String) -> And11BgDecision
fn and11_background_decide(sdk: Int, bucket: Int, user_restricted: Bool, battery_exempt: Bool, user_initiated: Bool) -> And11BgDecision
fn and11_fgs_start_decision(action: Int, within: Int, reason: &String) -> And11FgsStartDecision
fn and11_fgs_start_decide(sdk: Int, app_visible: Bool, exemption: &String, fgs_type: &String) -> And11FgsStartDecision
```
