/* Host test for android/yev_android_logic.h — the pure
 * mapping/policy layer of the Android adapter. Built and run
 * by scripts/check_deepen11_android.py with
 * -Wall -Wextra -Werror. No Android headers involved. */
#include <stdio.h>
#include <string.h>

#include "../yev_android_logic.h"

static int passed = 0;
static int failed = 0;

#define CHECK(name, cond)                                     \
    do {                                                      \
        if (cond) {                                           \
            passed++;                                         \
            printf("ok - %s\n", name);                        \
        } else {                                              \
            failed++;                                         \
            printf("FAIL - %s\n", name);                      \
        }                                                     \
    } while (0)

int main(void) {
    /* Sensor mapping is a bijection over the std types. */
    int bijection = 1;
    for (int t = 1; t <= 13; t++) {
        int a = yev_sens_to_asensor(t);
        if (a == 0 || yev_asensor_to_sens(a) != t) {
            bijection = 0;
        }
    }
    CHECK("sensor type mapping round-trips", bijection);
    CHECK("unknown sensor type maps to 0",
          yev_sens_to_asensor(99) == 0 &&
          yev_asensor_to_sens(99) == 0);
    CHECK("accel/light/proximity need no permission",
          yev_sens_permission(YEV_SENS_ACCELEROMETER) == NULL &&
          yev_sens_permission(YEV_SENS_LIGHT) == NULL &&
          yev_sens_permission(YEV_SENS_PROXIMITY) == NULL);
    CHECK("heart rate needs BODY_SENSORS",
          strcmp(yev_sens_permission(YEV_SENS_HEART_RATE),
                 "android.permission.BODY_SENSORS") == 0);
    CHECK("step counter needs ACTIVITY_RECOGNITION",
          strcmp(yev_sens_permission(YEV_SENS_STEP_COUNTER),
                 "android.permission.ACTIVITY_RECOGNITION") == 0);
    CHECK("period respects sensor min delay",
          yev_sens_period_us(200, 500000) == 500000);
    CHECK("period clamped to sane range",
          yev_sens_period_us(0, 0) == 1000 &&
          yev_sens_period_us(99999, 0) == 1000000 &&
          /* closure66-d: no int overflow at INT_MAX */
          yev_sens_period_us(2147483647, 0) == 1000000 &&
          yev_sens_period_us(-2147483647, 0) == 1000);
    CHECK("accuracy mapping",
          yev_sens_accuracy(-1) == 0 &&
          yev_sens_accuracy(0) == 1 &&
          yev_sens_accuracy(2) == 3);

    /* Haptic presets mirror std/haptics.yev. */
    CHECK("11 haptic presets", YEV_HAP_PRESET_COUNT == 11);
    CHECK("preset names in std order",
          strcmp(yev_hap_preset(0)->name, "tap") == 0 &&
          strcmp(yev_hap_preset(3)->name, "success") == 0 &&
          strcmp(yev_hap_preset(10)->name, "thud") == 0);
    CHECK("bad preset id rejected",
          yev_hap_preset(-1) == NULL &&
          yev_hap_preset(11) == NULL);
    int64_t timings[17];
    int amplitudes[17];
    int n = yev_hap_waveform(3, 1, 100, timings, amplitudes);
    CHECK("success waveform shape",
          n == 4 && timings[0] == 0 && amplitudes[0] == 0 &&
          timings[1] == 40 && timings[2] == 60 &&
          amplitudes[2] == 0 && timings[3] == 80);
    CHECK("success amplitudes scale to 255",
          amplitudes[1] == 50 * 255 / 100 &&
          amplitudes[3] == 90 * 255 / 100);
    n = yev_hap_waveform(3, 0, 100, timings, amplitudes);
    CHECK("no amplitude control means full strength",
          amplitudes[1] == 255 && amplitudes[3] == 255);
    n = yev_hap_waveform(3, 1, 10, timings, amplitudes);
    CHECK("quiet user percent keeps segments audible",
          amplitudes[1] > 0 && amplitudes[1] < 50);
    CHECK("bad waveform preset rejected",
          yev_hap_waveform(99, 1, 100, timings, amplitudes) == 0);

    /* Haptic suppression policy. */
    CHECK("haptics play when allowed",
          yev_hap_decide(0, 0, 1, 1, 0, 0) == YEV_HAP_PLAY);
    CHECK("no hardware suppresses",
          yev_hap_decide(0, 0, 0, 1, 0, 0) ==
              YEV_HAP_SUPPRESS_NO_HARDWARE);
    CHECK("user setting suppresses",
          yev_hap_decide(0, 0, 1, 0, 0, 0) ==
              YEV_HAP_SUPPRESS_DISABLED);
    CHECK("silent mode suppresses feedback",
          yev_hap_decide(0, 0, 1, 1, 1, 0) ==
              YEV_HAP_SUPPRESS_SILENT);
    CHECK("alarm may pass silent only when opted in",
          yev_hap_decide(0, 2, 1, 1, 1, 1) == YEV_HAP_PLAY &&
          yev_hap_decide(0, 2, 1, 1, 1, 0) ==
              YEV_HAP_SUPPRESS_SILENT);
    CHECK("bad pattern/category suppressed",
          yev_hap_decide(99, 0, 1, 1, 0, 0) ==
              YEV_HAP_SUPPRESS_BAD_PATTERN &&
          yev_hap_decide(0, 99, 1, 1, 0, 0) ==
              YEV_HAP_SUPPRESS_BAD_CATEGORY);

    /* Notification routes are an allow-list. */
    CHECK("known notification routes valid",
          yev_notif_route_valid("/tasks") &&
          yev_notif_route_valid("/tasks/open") &&
          yev_notif_route_valid("/tasks/done"));
    CHECK("forged notification route rejected",
          !yev_notif_route_valid("/admin") &&
          !yev_notif_route_valid("yevtasks://evil") &&
          !yev_notif_route_valid(NULL));

    /* Accessibility action translation. */
    CHECK("a11y click/long/focus map",
          yev_a11y_action_from_android(16) == YEV_A11Y_CLICK &&
          yev_a11y_action_from_android(32) ==
              YEV_A11Y_LONG_CLICK &&
          yev_a11y_action_from_android(64) == YEV_A11Y_FOCUS);
    CHECK("a11y scroll/set-text map",
          yev_a11y_action_from_android(4096) ==
              YEV_A11Y_SCROLL_FORWARD &&
          yev_a11y_action_from_android(2097152) ==
              YEV_A11Y_SET_TEXT);
    CHECK("unsupported a11y action maps to 0",
          yev_a11y_action_from_android(999999) == 0);

    /* File caps and permission outcomes. */
    CHECK("SAF cap is 16 MiB, secure cap stays 256 KiB",
          YEV_FILE_MAX_BYTES == 16777216 &&
          YEV_SECURE_MAX_BYTES == 262144);
    CHECK("file size outcomes",
          yev_file_size_outcome(0) == YEV_OUTCOME_OK &&
          yev_file_size_outcome(YEV_FILE_MAX_BYTES) ==
              YEV_OUTCOME_OK &&
          yev_file_size_outcome(YEV_FILE_MAX_BYTES + 1) ==
              YEV_OUTCOME_TOO_BIG &&
          yev_file_size_outcome(-1) == YEV_OUTCOME_BAD_PATH);
    CHECK("permission outcomes",
          yev_permission_outcome(1, 0) == 1 &&
          yev_permission_outcome(0, 1) == 0 &&
          yev_permission_outcome(0, 0) == 2);
    /* closure54-d: result 0 (denied, rationale) is state
     * 3 in the silent-sync code space, never state 0. */
    CHECK("permission state from result",
          yev_permission_state_from_result(0) == 3 &&
          yev_permission_state_from_result(1) == 1 &&
          yev_permission_state_from_result(2) == 2);


    /* ---- wave 12: adapter decision layer ---- */
    CHECK("adapter permissions exact",
          strcmp(yev_adapter_permission(YEV_ADAPTER_CAMERA, 0),
                 "android.permission.CAMERA") == 0 &&
          strcmp(yev_adapter_permission(YEV_ADAPTER_LOCATION, 2),
                 "android.permission.ACCESS_BACKGROUND_LOCATION")
              == 0 &&
          strcmp(yev_adapter_permission(YEV_ADAPTER_AUDIO_RECORD,
                                        0),
                 "android.permission.RECORD_AUDIO") == 0 &&
          strcmp(yev_adapter_permission(YEV_ADAPTER_BIOMETRIC, 0),
                 "android.permission.USE_BIOMETRIC") == 0 &&
          yev_adapter_permission(YEV_ADAPTER_AUDIO_PLAYBACK, 0)
              == NULL);
    CHECK("adapter features exact",
          strcmp(yev_adapter_feature(YEV_ADAPTER_CAMERA, 0),
                 "android.hardware.camera.any") == 0 &&
          strcmp(yev_adapter_feature(YEV_ADAPTER_LOCATION, 1),
                 "android.hardware.location.gps") == 0 &&
          strcmp(yev_adapter_feature(YEV_ADAPTER_BIOMETRIC, 1),
                 "android.hardware.biometrics.face") == 0);
    CHECK("biometric permission not runtime, camera is",
          yev_adapter_permission_is_runtime(YEV_ADAPTER_BIOMETRIC,
                                            34) == 0 &&
          yev_adapter_permission_is_runtime(YEV_ADAPTER_CAMERA,
                                            34) == 1 &&
          yev_adapter_permission_is_runtime(YEV_ADAPTER_CAMERA,
                                            22) == 0);
    CHECK("perm flow: no passive prompt",
          yev_perm_flow_next(YEV_PERM_UNKNOWN, 0, 0, 0, 0)
              == YEV_PERM_ACT_ASK_LATER &&
          yev_perm_flow_next(YEV_PERM_UNKNOWN, 0, 0, 0, 1)
              == YEV_PERM_ACT_REQUEST);
    CHECK("perm flow: rationale before re-request",
          yev_perm_flow_next(YEV_PERM_DENIED, 1, 1, 0, 1)
              == YEV_PERM_ACT_SHOW_RATIONALE);
    CHECK("perm flow: denied-forever goes to settings only",
          yev_perm_flow_next(YEV_PERM_DENIED_FOREVER, 0, 1, 0, 1)
              == YEV_PERM_ACT_OPEN_SETTINGS &&
          yev_perm_flow_next(YEV_PERM_DENIED_FOREVER, 0, 1, 0, 0)
              == YEV_PERM_ACT_ASK_LATER);
    CHECK("perm flow: limited grant used, not nagged",
          yev_perm_flow_next(YEV_PERM_LIMITED, 0, 1, 1, 1)
              == YEV_PERM_ACT_USE_LIMITED &&
          yev_perm_flow_next(YEV_PERM_GRANTED, 0, 1, 0, 0)
              == YEV_PERM_ACT_READY);
    CHECK("capability: hardware/sdk before permission",
          yev_adapter_capability(YEV_ADAPTER_CAMERA, 34, 0, 1,
                                 YEV_PERM_UNKNOWN)
              == YEV_CAP_NO_HARDWARE &&
          yev_adapter_capability(YEV_ADAPTER_BIOMETRIC, 27, 1, 1,
                                 YEV_PERM_GRANTED)
              == YEV_CAP_UNSUPPORTED_SDK &&
          yev_adapter_capability(YEV_ADAPTER_LOCATION, 34, 1, 0,
                                 YEV_PERM_GRANTED)
              == YEV_CAP_OS_DISABLED);
    CHECK("capability: permission verdicts",
          yev_adapter_capability(YEV_ADAPTER_CAMERA, 34, 1, 1,
                                 YEV_PERM_UNKNOWN)
              == YEV_CAP_NEEDS_PERMISSION &&
          yev_adapter_capability(YEV_ADAPTER_LOCATION, 34, 1, 1,
                                 YEV_PERM_LIMITED)
              == YEV_CAP_LIMITED_READY &&
          /* closure67-d: biometric/NFC READY assumed
           * the install-time grant; an undeclared
           * USE_BIOMETRIC/NFC must read NEEDS. */
          yev_adapter_capability(YEV_ADAPTER_BIOMETRIC, 34, 1, 1,
                                 YEV_PERM_UNKNOWN)
              == YEV_CAP_NEEDS_PERMISSION &&
          yev_adapter_capability(YEV_ADAPTER_BIOMETRIC, 34, 1, 1,
                                 YEV_PERM_GRANTED)
              == YEV_CAP_READY &&
          yev_adapter_capability(YEV_ADAPTER_NFC, 34, 1, 1,
                                 YEV_PERM_UNKNOWN)
              == YEV_CAP_NEEDS_PERMISSION &&
          yev_adapter_capability(YEV_ADAPTER_AUDIO_PLAYBACK,
                                 34, 1, 1, YEV_PERM_UNKNOWN)
              == YEV_CAP_READY);
    CHECK("camera2 error mapping",
          yev_camera2_error_to_outcome(1) == YEV_AD_BUSY &&
          yev_camera2_error_to_outcome(3) == YEV_AD_DENIED &&
          yev_camera2_error_to_outcome(5) == YEV_AD_UNAVAILABLE &&
          yev_camera2_error_to_outcome(99) == YEV_AD_ERROR);
    CHECK("biometric error mapping, no raw data",
          yev_biometric_error_to_outcome(7) == YEV_AD_LOCKED_OUT &&
          yev_biometric_error_to_outcome(9) == YEV_AD_LOCKED_OUT &&
          yev_biometric_error_to_outcome(10) == YEV_AD_CANCELLED &&
          yev_biometric_error_to_outcome(11) == YEV_AD_NOT_READY &&
          yev_biometric_error_to_outcome(12)
              == YEV_AD_UNAVAILABLE &&
          yev_biometric_error_to_outcome(0) == YEV_AD_ERROR);
    CHECK("audio error mapping",
          yev_audio_error_to_outcome(0) == YEV_AD_OK &&
          yev_audio_error_to_outcome(-2) == YEV_AD_INVALID &&
          yev_audio_error_to_outcome(-3) == YEV_AD_NOT_READY &&
          yev_audio_state_to_outcome(0) == YEV_AD_NOT_READY);
    CHECK("location outcome distinguishes denied vs disabled",
          yev_location_outcome(YEV_PERM_DENIED, 1, 1)
              == YEV_AD_DENIED &&
          yev_location_outcome(YEV_PERM_GRANTED, 0, 1)
              == YEV_AD_UNAVAILABLE &&
          yev_location_outcome(YEV_PERM_LIMITED, 1, 1)
              == YEV_AD_OK);
    CHECK("privacy: precision capped by grant",
          yev_location_precision(YEV_PERM_LIMITED, 1) == 1 &&
          yev_location_precision(YEV_PERM_GRANTED, 1) == 2 &&
          yev_location_precision(YEV_PERM_DENIED, 1) == 0);
    CHECK("privacy: background location sequencing",
          yev_background_location_may_request(
              34, YEV_PERM_GRANTED, YEV_PERM_UNKNOWN) == 1 &&
          yev_background_location_may_request(
              34, YEV_PERM_UNKNOWN, YEV_PERM_UNKNOWN) == 0 &&
          yev_background_location_may_request(
              28, YEV_PERM_GRANTED, YEV_PERM_UNKNOWN) == 0);
    CHECK("privacy: capture needs foreground or FGS",
          yev_capture_may_start(YEV_PERM_GRANTED, 1, 0) == 1 &&
          yev_capture_may_start(YEV_PERM_GRANTED, 0, 0) == 0 &&
          yev_capture_may_start(YEV_PERM_GRANTED, 0, 1) == 1 &&
          yev_capture_may_start(YEV_PERM_DENIED, 1, 1) == 0);
    CHECK("privacy: sensitive biometric needs strong+crypto",
          yev_biometric_binding_ok(2, 1, 1) == 1 &&
          yev_biometric_binding_ok(2, 0, 1) == 0 &&
          yev_biometric_binding_ok(1, 1, 1) == 0 &&
          yev_biometric_binding_ok(1, 0, 0) == 1);
    CHECK("session machine valid path",
          yev_adapter_session_transition(
              YEV_ADAPTER_CAMERA, YEV_SESS_IDLE, YEV_SESS_EV_OPEN)
              == YEV_SESS_OPENING &&
          yev_adapter_session_transition(
              YEV_ADAPTER_CAMERA, YEV_SESS_ACTIVE,
              YEV_SESS_EV_PAUSE) == YEV_SESS_PAUSED &&
          yev_adapter_session_transition(
              YEV_ADAPTER_CAMERA, YEV_SESS_ERROR,
              YEV_SESS_EV_RESET) == YEV_SESS_IDLE);
    CHECK("session machine rejects invalid + biometric pause",
          yev_adapter_session_transition(
              YEV_ADAPTER_CAMERA, YEV_SESS_IDLE,
              YEV_SESS_EV_PAUSE) == -1 &&
          yev_adapter_session_transition(
              YEV_ADAPTER_BIOMETRIC, YEV_SESS_ACTIVE,
              YEV_SESS_EV_PAUSE) == -1);

    /* ---- wave 12: hot reload decisions ---- */
    CHECK("hot reload: release build refuses everything",
          yev_hr_decide(0, 1, 1, 1, YEV_HR_CHANGE_CODE, 0, 2, 1)
              == YEV_HR_REFUSE_RELEASE);
    CHECK("hot reload: auth + staleness",
          yev_hr_decide(1, 0, 0, 1, YEV_HR_CHANGE_CODE, 0, 2, 1)
              == YEV_HR_REFUSE_UNAUTH &&
          yev_hr_decide(1, 1, 0, 1, YEV_HR_CHANGE_CODE, 0, 1, 1)
              == YEV_HR_REFUSE_STALE &&
          yev_hr_decide(1, 0, 1, 1, YEV_HR_CHANGE_CODE, 0, 2, 1)
              == YEV_HR_APPLY);
    CHECK("hot reload: native/manifest need restart",
          yev_hr_decide(1, 1, 0, 1, YEV_HR_CHANGE_NATIVE, 0, 2, 1)
              == YEV_HR_RESTART_REQUIRED &&
          yev_hr_decide(1, 1, 0, 1, YEV_HR_CHANGE_MANIFEST, 0,
                        2, 1) == YEV_HR_RESTART_REQUIRED);
    CHECK("hot reload: breaking schema refused, additive ok",
          yev_hr_decide(1, 1, 0, 1, YEV_HR_CHANGE_STATE_SCHEMA,
                        2, 2, 1) == YEV_HR_REFUSE_SCHEMA &&
          yev_hr_decide(1, 1, 0, 1, YEV_HR_CHANGE_STATE_SCHEMA,
                        1, 2, 1) == YEV_HR_APPLY);
    CHECK("hot reload: verify window rollback logic",
          yev_hr_verify_decide(1, 1, 0, 10000) == YEV_HR_ROLLBACK &&
          yev_hr_verify_decide(0, 1, 0, 10000) == YEV_HR_KEEP &&
          yev_hr_verify_decide(0, 0, 5000, 10000) == YEV_HR_WAIT &&
          yev_hr_verify_decide(0, 0, 10000, 10000)
              == YEV_HR_ROLLBACK);
    CHECK("hot reload: state snapshot gate",
          yev_hr_state_snapshot_ok(1, 1024, 1) == 1 &&
          yev_hr_state_snapshot_ok(1, 1024, 0) == 0 &&
          yev_hr_state_snapshot_ok(1, YEV_HR_STATE_MAX_BYTES + 1,
                                   1) == 0);

    /* ---- wave 12: GPU decisions ---- */
    CHECK("gpu tier from facts",
          yev_gpu_tier_from_facts(3200, 13, 4096)
              == YEV_GPU_VULKAN &&
          yev_gpu_tier_from_facts(3200, 13, 1024)
              == YEV_GPU_GLES3 &&
          yev_gpu_tier_from_facts(2000, 0, 4096)
              == YEV_GPU_GLES2 &&
          yev_gpu_tier_from_facts(0, 0, 4096)
              == YEV_GPU_SOFTWARE);
    CHECK("gpu fallback chain is strict, software terminal",
          yev_gpu_fallback_next(YEV_GPU_VULKAN) == YEV_GPU_GLES3 &&
          yev_gpu_fallback_next(YEV_GPU_GLES2) == YEV_GPU_SOFTWARE &&
          yev_gpu_fallback_next(YEV_GPU_SOFTWARE)
              == YEV_GPU_SOFTWARE);
    CHECK("gpu frame budget + jank classes",
          yev_gpu_frame_budget_us(60) == 16666 &&
          yev_gpu_frame_budget_us(120) == 8333 &&
          yev_gpu_jank_class(16000, 60) == 0 &&
          yev_gpu_jank_class(20000, 60) == 1 &&
          yev_gpu_jank_class(34000, 60) == 2 &&
          yev_gpu_jank_class(70000, 60) == 3);
    CHECK("gpu quality: down fast, up slow with cooldown",
          yev_gpu_quality_step(2, 3, 20000, 60, 0, 0, 999) == -1 &&
          yev_gpu_quality_step(2, 3, 8000, 60, 2, 0, 999) == -1 &&
          yev_gpu_quality_step(2, 3, 8000, 60, 0, 0, 100) == 0 &&
          yev_gpu_quality_step(2, 3, 8000, 60, 0, 0, 240) == 1 &&
          yev_gpu_quality_step(0, 3, 99999, 60, 3, 1, 0) == 0);
    CHECK("gpu texture caps per tier",
          yev_gpu_max_texture(YEV_GPU_GLES2) == 2048 &&
          yev_gpu_texture_bytes(8192, 8192, YEV_GPU_GLES2)
              == 2048 * 2048 * 4 &&
          yev_gpu_texture_bytes(0, 10, YEV_GPU_VULKAN) == 0);


    /* ---- wave 13: hardware-session layer ---- */
    CHECK("hs bluetooth/nfc permission per sdk",
          strcmp(yev_hs_permission(YEV_ADAPTER_BLUETOOTH,
                                   YEV_BT_SCAN, 34),
                 "android.permission.BLUETOOTH_SCAN") == 0 &&
          strcmp(yev_hs_permission(YEV_ADAPTER_BLUETOOTH,
                                   YEV_BT_CONNECT, 30),
                 "android.permission.BLUETOOTH_ADMIN") == 0 &&
          strcmp(yev_hs_permission(YEV_ADAPTER_NFC, 0, 34),
                 "android.permission.NFC") == 0 &&
          yev_hs_permission_is_runtime(YEV_ADAPTER_BLUETOOTH,
                                       YEV_BT_SCAN, 34) == 1 &&
          yev_hs_permission_is_runtime(YEV_ADAPTER_BLUETOOTH,
                                       YEV_BT_SCAN, 30) == 0 &&
          yev_hs_permission_is_runtime(YEV_ADAPTER_NFC, 0, 34)
              == 0);
    CHECK("hs permission sequencing",
          yev_hs_permission_sequence_ok(
              YEV_ADAPTER_BLUETOOTH, YEV_BT_SCAN, 30,
              YEV_PERM_UNKNOWN, 0) == 0 &&
          yev_hs_permission_sequence_ok(
              YEV_ADAPTER_BLUETOOTH, YEV_BT_SCAN, 30,
              YEV_PERM_LIMITED, 0) == 1 &&
          yev_hs_permission_sequence_ok(
              YEV_ADAPTER_CAMERA, 1, 34, YEV_PERM_GRANTED,
              YEV_PERM_DENIED) == 0 &&
          yev_hs_permission_sequence_ok(
              YEV_ADAPTER_CAMERA, 1, 34, YEV_PERM_GRANTED,
              YEV_PERM_GRANTED) == 1);
    CHECK("hs perm result classification",
          yev_hs_perm_result_state(1, 0, 1) == YEV_PERM_GRANTED &&
          yev_hs_perm_result_state(0, 1, 1) == YEV_PERM_DENIED &&
          yev_hs_perm_result_state(0, 0, 1) ==
              YEV_PERM_DENIED_FOREVER &&
          yev_hs_perm_result_state(0, 0, 0) ==
              YEV_PERM_CANCELLED);
    CHECK("hs session interrupt/recover path",
          yev_hs_transition(YEV_ADAPTER_CAMERA, YEV_HS_ACTIVE,
                            YEV_HS_EV_INTERRUPT) ==
              YEV_HS_INTERRUPTED &&
          yev_hs_transition(YEV_ADAPTER_CAMERA,
                            YEV_HS_INTERRUPTED,
                            YEV_HS_EV_RECOVER) ==
              YEV_HS_RECOVERING &&
          yev_hs_transition(YEV_ADAPTER_CAMERA,
                            YEV_HS_RECOVERING,
                            YEV_HS_EV_RECOVERED) ==
              YEV_HS_ACTIVE &&
          yev_hs_transition(YEV_ADAPTER_BIOMETRIC, YEV_HS_ACTIVE,
                            YEV_HS_EV_INTERRUPT) == YEV_HS_ERROR &&
          yev_hs_transition(YEV_ADAPTER_BIOMETRIC, YEV_HS_ACTIVE,
                            YEV_HS_EV_PAUSE) == -1);
    CHECK("hs stale callback gate",
          yev_hs_callback_is_stale(YEV_HS_EV_OPENED, 1, 2) == 1 &&
          yev_hs_callback_is_stale(YEV_HS_EV_OPENED, 2, 2) == 0 &&
          yev_hs_callback_is_stale(YEV_HS_EV_PAUSE, 1, 2) == 0);
    CHECK("hs arbitration merge/preempt/deny",
          yev_hs_arbitrate(YEV_ADAPTER_LOCATION, YEV_HS_ACTIVE,
                           YEV_ADAPTER_LOCATION, 1, 1) ==
              YEV_HS_ARB_MERGE &&
          yev_hs_arbitrate(YEV_ADAPTER_CAMERA, YEV_HS_ACTIVE,
                           YEV_ADAPTER_CAMERA, 1, 2) ==
              YEV_HS_ARB_PREEMPT &&
          yev_hs_arbitrate(YEV_ADAPTER_BIOMETRIC, YEV_HS_ACTIVE,
                           YEV_ADAPTER_CAMERA, 1, 9) ==
              YEV_HS_ARB_DENY_BUSY &&
          yev_hs_arbitrate(YEV_ADAPTER_CAMERA, YEV_HS_ACTIVE,
                           YEV_ADAPTER_AUDIO_RECORD, 1, 1) ==
              YEV_HS_ARB_ALLOW);
    CHECK("hs lifecycle matrix",
          yev_hs_lifecycle_action(YEV_ADAPTER_CAMERA,
                                  YEV_HS_LC_PAUSE,
                                  YEV_HS_ACTIVE, 0, 0) ==
              YEV_HS_ACT_STOP &&
          yev_hs_lifecycle_action(YEV_ADAPTER_CAMERA,
                                  YEV_HS_LC_PAUSE,
                                  YEV_HS_ACTIVE, 1, 0) ==
              YEV_HS_ACT_KEEP_FGS &&
          yev_hs_lifecycle_action(YEV_ADAPTER_BIOMETRIC,
                                  YEV_HS_LC_PAUSE,
                                  YEV_HS_ACTIVE, 0, 0) ==
              YEV_HS_ACT_CANCEL &&
          yev_hs_lifecycle_action(YEV_ADAPTER_LOCATION,
                                  YEV_HS_LC_STOP,
                                  YEV_HS_ACTIVE, 0, 1) ==
              YEV_HS_ACT_CONTINUE &&
          yev_hs_lifecycle_action(YEV_ADAPTER_NFC,
                                  YEV_HS_LC_PAUSE,
                                  YEV_HS_ACTIVE, 0, 0) ==
              YEV_HS_ACT_STOP);
    CHECK("hs restore never auto-restarts capture",
          yev_hs_restore_action(YEV_ADAPTER_CAMERA, 1,
                                YEV_PERM_GRANTED, 1) ==
              YEV_HS_ACT_USER_ACTION &&
          yev_hs_restore_action(YEV_ADAPTER_LOCATION, 1,
                                YEV_PERM_LIMITED, 0) ==
              YEV_HS_ACT_RESTART &&
          yev_hs_restore_action(YEV_ADAPTER_AUDIO_PLAYBACK, 1,
                                YEV_PERM_GRANTED, 0) ==
              YEV_HS_ACT_USER_ACTION);
    CHECK("hs capability from facts incl bluetooth/nfc",
          /* closure67-d: hardware alone is not READY
           * for NFC/biometric without the declared
           * install-time permission fact. */
          yev_hs_capability_from_facts(
              YEV_ADAPTER_NFC, 34, YEV_FACT_NFC_HW, 1) ==
              YEV_CAP_NEEDS_PERMISSION &&
          yev_hs_capability_from_facts(
              YEV_ADAPTER_NFC, 34,
              YEV_FACT_NFC_HW | YEV_FACT_NFC_PERM, 1) ==
              YEV_CAP_READY &&
          yev_hs_capability_from_facts(
              YEV_ADAPTER_BIOMETRIC, 34,
              YEV_FACT_FINGERPRINT_HW, 1) ==
              YEV_CAP_NEEDS_PERMISSION &&
          yev_hs_capability_from_facts(
              YEV_ADAPTER_BIOMETRIC, 34,
              YEV_FACT_FINGERPRINT_HW |
                  YEV_FACT_BIOMETRIC_PERM, 1) ==
              YEV_CAP_READY &&
          /* closure67-d: pre-31 BLE results are
           * location-gated; no location fact, no READY. */
          yev_hs_capability_from_facts(
              YEV_ADAPTER_BLUETOOTH, 30,
              YEV_FACT_BLUETOOTH_HW | YEV_FACT_BT_SCAN_PERM |
                  YEV_FACT_BT_CONNECT_PERM, 1) ==
              YEV_CAP_NEEDS_PERMISSION &&
          yev_hs_capability_from_facts(
              YEV_ADAPTER_BLUETOOTH, 30,
              YEV_FACT_BLUETOOTH_HW | YEV_FACT_BT_SCAN_PERM |
                  YEV_FACT_BT_CONNECT_PERM |
                  YEV_FACT_FINE_PERM, 1) ==
              YEV_CAP_READY &&
          yev_hs_capability_from_facts(
              YEV_ADAPTER_BLUETOOTH, 34, YEV_FACT_BLUETOOTH_HW,
              1) == YEV_CAP_NEEDS_PERMISSION &&
          /* closure66-d: scan alone (or connect alone)
           * is not READY -- the session reports device
           * addresses and refuses without both. */
          yev_hs_capability_from_facts(
              YEV_ADAPTER_BLUETOOTH, 34,
              YEV_FACT_BLUETOOTH_HW | YEV_FACT_BT_SCAN_PERM, 1) ==
              YEV_CAP_NEEDS_PERMISSION &&
          yev_hs_capability_from_facts(
              YEV_ADAPTER_BLUETOOTH, 34,
              YEV_FACT_BLUETOOTH_HW |
                  YEV_FACT_BT_CONNECT_PERM, 1) ==
              YEV_CAP_NEEDS_PERMISSION &&
          yev_hs_capability_from_facts(
              YEV_ADAPTER_BLUETOOTH, 34,
              YEV_FACT_BLUETOOTH_HW | YEV_FACT_BT_SCAN_PERM |
                  YEV_FACT_BT_CONNECT_PERM, 1) ==
              YEV_CAP_READY &&
          yev_hs_capability_from_facts(
              YEV_ADAPTER_LOCATION, 34,
              YEV_FACT_LOCATION_HW | YEV_FACT_COARSE_PERM, 1) ==
              YEV_CAP_LIMITED_READY);
    CHECK("hs camera/location/audio gates",
          yev_hs_camera_config_outcome(1920, 1080, 30, 3840,
                                       2160, 60, 1, 0, 0) ==
              YEV_AD_OK &&
          yev_hs_camera_config_outcome(9999, 1080, 30, 3840,
                                       2160, 60, 1, 0, 0) ==
              YEV_AD_INVALID &&
          yev_hs_camera_capture_failure(1) ==
              YEV_AD_CANCELLED &&
          yev_hs_location_fix_decision(100000, 99000, 5, 50, 2,
                                       0, 0, 90000, 1000, 5000,
                                       1000) ==
              YEV_HS_FIX_ACCEPT &&
          yev_hs_location_fix_decision(100000, 99000, 5, 50, 0,
                                       0, 0, 90000, 1000, 5000,
                                       1000) ==
              YEV_HS_FIX_NO_PRECISION &&
          yev_hs_audio_config_outcome(44100, 2, 16, 4096,
                                      2048) == YEV_AD_OK &&
          yev_hs_audio_config_outcome(12345, 2, 16, 4096,
                                      2048) == YEV_AD_INVALID &&
          yev_hs_playback_focus_action(4, 1, 1) ==
              YEV_HS_PLAY_DUCK &&
          yev_hs_playback_focus_action(2, 1, 1) ==
              YEV_HS_PLAY_STOP);
    CHECK("hs biometric config exclusivity",
          yev_hs_biometric_config_outcome(2, 2, 1, 1, 1, 1) ==
              YEV_AD_INVALID &&
          yev_hs_biometric_config_outcome(2, 2, 1, 1, 1, 0) ==
              YEV_AD_OK &&
          yev_hs_biometric_config_outcome(1, 2, 1, 1, 1, 0) ==
              YEV_AD_NOT_READY);
    CHECK("hs bluetooth/nfc gates",
          yev_hs_bt_scan_may_start(1, YEV_PERM_GRANTED, 5,
                                   10000, 10000) == YEV_AD_BUSY &&
          yev_hs_bt_scan_may_start(0, YEV_PERM_GRANTED, 0, 0,
                                   10000) == YEV_AD_UNAVAILABLE &&
          yev_hs_bt_mtu_clamp(9999) == 517 &&
          yev_hs_bt_gatt_may(1, 2, 8) == YEV_AD_DENIED &&
          yev_hs_bt_scan_failure(6) == YEV_AD_BUSY &&
          yev_hs_bt_gatt_status(133) == YEV_AD_ERROR &&
          yev_hs_nfc_may_start(1, 0, 1) == YEV_AD_DENIED &&
          yev_hs_nfc_tag_decision(1, 1, 1, 100, 101) ==
              YEV_AD_INVALID &&
          yev_hs_nfc_error(1) == YEV_HS_INTERRUPTED_OUT);
    CHECK("hs error taxonomy + recovery",
          yev_hs_outcome_category(YEV_AD_DENIED) ==
              YEV_HS_CAT_PERMISSION &&
          yev_hs_outcome_category(YEV_AD_LOCKED_OUT) ==
              YEV_HS_CAT_SECURITY &&
          yev_hs_outcome_category(99) == YEV_HS_CAT_FATAL &&
          yev_hs_error_retryable(YEV_HS_CAT_TRANSIENT,
                                 YEV_AD_BUSY) == 1 &&
          yev_hs_error_retryable(YEV_HS_CAT_FATAL,
                                 YEV_AD_ERROR) == 0 &&
          yev_hs_recovery_decision(YEV_HS_CAT_PERMISSION,
                                   YEV_AD_DENIED, 1) ==
              YEV_HS_REC_SETTINGS &&
          yev_hs_recovery_decision(YEV_HS_CAT_TRANSIENT,
                                   YEV_AD_BUSY, 99) ==
              YEV_HS_REC_GIVE_UP &&
          yev_hs_backoff_ms(1) == 387 &&
          yev_hs_backoff_ms(99) <= 8250);
    CHECK("hs may-recover gates",
          yev_hs_may_recover(YEV_ADAPTER_CAMERA, 1,
                             YEV_PERM_GRANTED, 1, 0, 1) == 1 &&
          yev_hs_may_recover(YEV_ADAPTER_CAMERA, 7,
                             YEV_PERM_GRANTED, 1, 0, 1) == 0 &&
          yev_hs_may_recover(YEV_ADAPTER_BIOMETRIC, 1,
                             YEV_PERM_GRANTED, 1, 0, 1) == 0 &&
          yev_hs_may_recover(YEV_ADAPTER_NFC, 1,
                             YEV_PERM_GRANTED, 0, 0, 1) == 0);


    /* closure38-a: frame cap / density / letterbox geometry.
     * Common panels: the cap scales both axes equally, so
     * nothing is cropped; only sharpness is traded. */
    {
        int fw, fh;
        yev_frame_size(1080, 2400, &fw, &fh);
        CHECK("frame 1080x2400 -> 965x2146",
              fw == 965 && fh == 2146);
        yev_frame_size(1440, 3120, &fw, &fh);
        CHECK("frame 1440x3120 -> 978x2119",
              fw == 978 && fh == 2119);
        yev_frame_size(720, 1600, &fw, &fh);
        CHECK("frame 720x1600 full resolution",
              fw == 720 && fh == 1600);
        yev_frame_size(2400, 1080, &fw, &fh);
        CHECK("frame landscape 2400x1080 -> 2146x965",
              fw == 2146 && fh == 965);
        yev_frame_size(0, 0, &fw, &fh);
        CHECK("frame degenerate size clamps to 1x1",
              fw == 1 && fh == 1);
        /* Aspect preserved within rounding for odd sizes. */
        yev_frame_size(1242, 2688, &fw, &fh);
        CHECK("frame odd size keeps aspect",
              fw == 978 && fh == 2118);
        /* closure66-d: extreme dimensions scale in
         * int64 instead of overflowing int (UB). */
        yev_frame_size(2147483647, 100, &fw, &fh);
        /* Cap is YEV_FRAME_MAX_DIM (2560 since the
         * full-resolution frame change), not the old 1920. */
        CHECK("frame extreme width capped",
              fw > 0 && fw <= YEV_FRAME_MAX_DIM && fh >= 1);
        yev_frame_size(-2147483647, -2147483647, &fw, &fh);
        CHECK("frame extreme negative clamps",
              fw == 1 && fh == 1);
    }
    CHECK("density dpi buckets",
          yev_density_milli_from_dpi(160) == 1000 &&
          yev_density_milli_from_dpi(320) == 2000 &&
          yev_density_milli_from_dpi(420) == 2625 &&
          yev_density_milli_from_dpi(560) == 3500);
    CHECK("density ANY/NONE guarded",
          yev_density_milli_from_dpi(0) == 1000 &&
          yev_density_milli_from_dpi(0xFFFE) == 1000 &&
          yev_density_milli_from_dpi(-1) == 1000);
    CHECK("px_to_dp rounds to nearest",
          yev_px_to_dp(1080, 2625) == 411 &&
          yev_px_to_dp(1440, 3500) == 411 &&
          yev_px_to_dp(720, 2000) == 360 &&
          yev_px_to_dp(3, 2000) == 2 &&
          yev_px_to_dp(-3, 2000) == -2 &&
          yev_px_to_dp(100, 0) == 100 &&
          /* closure67-d: quotient clamps, never wraps */
          yev_px_to_dp(2147483647, 1) == 2147483647 &&
          yev_px_to_dp(-2147483647 - 1, 1) ==
              -2147483647 - 1);
    /* Effective density: layout fits both axes. For
     * 1080x2400@2.625 (411x914dp, frame 810x1800) the
     * height density (1969) is the min, so the 914dp
     * column ends at 1799.7px, inside the 1800px frame;
     * width-only density (1970) ended at 1800.6px. */
    CHECK("effective density is min of axes",
          yev_effective_density_milli(810, 1800, 411, 914) ==
              1969 &&
          yev_effective_density_milli(810, 1755, 411, 891) ==
              1970 &&
          yev_effective_density_milli(720, 1600, 360, 800) ==
              2000 &&
          yev_effective_density_milli(810, 1800, 0, 0) == 1000);
    {
        int dx, dy, dw, dh;
        yev_letterbox_rect(810, 1800, 1080, 2400,
                           &dx, &dy, &dw, &dh);
        CHECK("letterbox same aspect fills buffer",
              dx == 0 && dy == 0 && dw == 1080 && dh == 2400);
        /* Rotation race: portrait frame, landscape buffer. */
        yev_letterbox_rect(810, 1800, 2400, 1080,
                           &dx, &dy, &dw, &dh);
        CHECK("letterbox rotation race centres frame",
              dh == 1080 && dw == 486 && dx == 957 && dy == 0);
        yev_letterbox_rect(1800, 810, 1080, 2400,
                           &dx, &dy, &dw, &dh);
        CHECK("letterbox landscape frame in portrait buffer",
              dw == 1080 && dh == 486 && dx == 0 && dy == 957);
        yev_letterbox_rect(0, 0, 1080, 2400, &dx, &dy, &dw, &dh);
        CHECK("letterbox degenerate frame fills",
              dw == 1080 && dh == 2400);
        /* closure66-d: extreme aspect clamps in
         * int64 instead of truncating the quotient. */
        yev_letterbox_rect(1, 100000, 2147483647, 100,
                           &dx, &dy, &dw, &dh);
        CHECK("letterbox extreme aspect stays in buffer",
              dh == 100 && dw >= 1 && dw <= 2147483647 &&
              dx >= 0 && dy == 0);
    }
    CHECK("effective density extreme ratio clamped",
          yev_effective_density_milli(2147483647, 100,
                                      1, 100) == 1000);
    CHECK("window formats writable set",
          yev_window_format_writable(1) &&
          yev_window_format_writable(2) &&
          yev_window_format_writable(4) &&
          yev_window_format_writable(5) &&
          !yev_window_format_writable(3) &&
          !yev_window_format_writable(0) &&
          yev_window_format_bpp(4) == 2 &&
          yev_window_format_bpp(1) == 4 &&
          yev_window_format_bpp(3) == 0);

    {
        char buf[64];
        int n = yev_crash_format(buf, (int)sizeof(buf), 11,
                                 YEV_STAGE_FIRST_FRAME);
        CHECK("crash record format",
              n == 28
                  && strcmp(buf,
                            "YEVCrash1 signal=11 stage=5\n")
                         == 0);
        n = yev_crash_format(buf, (int)sizeof(buf), 0,
                             YEV_STAGE_JAVA);
        CHECK("crash record panic format",
              strcmp(buf, "YEVCrash1 signal=0 stage=12\n")
                  == 0);
        CHECK("crash record tiny buffer refused",
              yev_crash_format(buf, 8, 11, 5) == 0);
    }

    /* closure49-d: single-active-pointer touch policy. */
    {
        int active = -1;
        int out = -99;
        CHECK("touch down begins and owns",
              yev_touch_decide(YEV_AMOTION_DOWN, 3, active,
                               &out) == YEV_TOUCH_ACT_BEGIN
                  && out == 3);
        active = out;
        CHECK("touch second finger ignored",
              yev_touch_decide(YEV_AMOTION_POINTER_DOWN, 4,
                               active, &out)
                      == YEV_TOUCH_ACT_IGNORE
                  && out == 3);
        CHECK("touch move while owned",
              yev_touch_decide(YEV_AMOTION_MOVE, 4, active,
                               &out) == YEV_TOUCH_ACT_MOVE
                  && out == 3);
        CHECK("touch non-owner lift ignored",
              yev_touch_decide(YEV_AMOTION_POINTER_UP, 4,
                               active, &out)
                      == YEV_TOUCH_ACT_IGNORE
                  && out == 3);
        CHECK("touch owner lift ends gesture",
              yev_touch_decide(YEV_AMOTION_POINTER_UP, 3,
                               active, &out)
                      == YEV_TOUCH_ACT_END
                  && out == -1);
        CHECK("touch final up after end ignored",
              yev_touch_decide(YEV_AMOTION_UP, 4, -1, &out)
                  == YEV_TOUCH_ACT_IGNORE);
        CHECK("touch move with no owner ignored",
              yev_touch_decide(YEV_AMOTION_MOVE, 0, -1, &out)
                  == YEV_TOUCH_ACT_IGNORE);
        CHECK("touch cancel always ends",
              yev_touch_decide(YEV_AMOTION_CANCEL, 0, -1, &out)
                      == YEV_TOUCH_ACT_END
                  && out == -1);
        CHECK("touch down while owned ignored",
              yev_touch_decide(YEV_AMOTION_DOWN, 5, 3, &out)
                      == YEV_TOUCH_ACT_IGNORE
                  && out == 3);
    }
    /* closure49-d: sensor milli conversion. */
    {
        volatile float zero = 0.0f;
        float nan_v = zero / zero;
        float inf_v = 1.0f / zero;
        CHECK("sensor milli normal",
              yev_sensor_milli(1.5f) == 1500
                  && yev_sensor_milli(-0.25f) == -250
                  && yev_sensor_milli(0.0f) == 0);
        CHECK("sensor milli NaN/Inf safe",
              yev_sensor_milli(nan_v) == 0
                  && yev_sensor_milli(inf_v) == 4000000000000000LL
                  && yev_sensor_milli(-inf_v)
                         == -4000000000000000LL);
    }
    /* closure49-d: frame-pacing poll timeout. */
    CHECK("poll immediate when dirty with window",
          yev_poll_timeout_ms(1, 1, 0, 0) == 0);
    CHECK("poll heartbeat when blocked/idle/no window",
          yev_poll_timeout_ms(1, 1, 1, 0) == 250
              && yev_poll_timeout_ms(0, 1, 0, 0) == 250
              && yev_poll_timeout_ms(1, 0, 0, 0) == 250);
    /* closure50-d: input backlog polls immediately even
     * when the render is blocked/idle. */
    CHECK("poll immediate on input backlog",
          yev_poll_timeout_ms(0, 0, 1, 1) == 0
              && yev_poll_timeout_ms(1, 1, 1, 1) == 0);
    /* Media channel: tone bounds + animation pacing. */
    CHECK("tone request bounds",
          yev_tone_request_valid(22050, 22050) == 1
              && yev_tone_request_valid(8000, 80000) == 1
              && yev_tone_request_valid(7999, 100) == 0
              && yev_tone_request_valid(48001, 100) == 0
              && yev_tone_request_valid(22050, 0) == 0
              && yev_tone_request_valid(22050, 220501) == 0);
    CHECK("animate poll pacing",
          yev_animate_poll_ms(1, 1, 1) == 33
              && yev_animate_poll_ms(0, 1, 1) == -1
              && yev_animate_poll_ms(1, 0, 1) == -1
              && yev_animate_poll_ms(1, 1, 0) == -1);
    CHECK("media flag bits distinct",
          (YEV_FLAG_PLAY_TONE & YEV_FLAG_ANIMATE_START) == 0
              && (YEV_FLAG_PLAY_TONE & YEV_FLAG_REDRAW) == 0
              && (YEV_FLAG_ANIMATE_START
                  & YEV_FLAG_ANIMATE_STOP) == 0);
    /* closure50-d: bounded drain budgets are finite and
     * large enough for a normal gesture batch. */
    CHECK("drain budgets bounded",
          YEV_INPUT_DRAIN_BUDGET >= 16
              && YEV_INPUT_DRAIN_BUDGET <= 256
              && YEV_SENSOR_DRAIN_BUDGET >= 8
              && YEV_SENSOR_DRAIN_BUDGET <= 128);
    /* closure50-d: sensor lifecycle ownership: refresh
     * subsumes a pending stop, stop alone stops, neither
     * is a no-op. */
    CHECK("sensor lifecycle decide",
          yev_sensor_lifecycle_decide(1, 1)
                  == YEV_SENSOR_ACT_REFRESH
              && yev_sensor_lifecycle_decide(1, 0)
                  == YEV_SENSOR_ACT_REFRESH
              && yev_sensor_lifecycle_decide(0, 1)
                  == YEV_SENSOR_ACT_STOP
              && yev_sensor_lifecycle_decide(0, 0)
                  == YEV_SENSOR_ACT_NONE);

    /* closure57-d: JNI modified UTF-8 transcoding.
     * U+1F600 is F0 9F 98 80 in standard UTF-8 and
     * ED A0 BD ED B8 80 in modified; U+0000 is 00 vs
     * C0 80. Arabic (BMP) is identical in both. */
    {
        const char std_text[] = "a\xF0\x9F\x98\x80\x00"
                                "\xD8\xB3\xD9\x84\xD8\xA7\xD9\x85";
        const char mod_text[] = "a\xED\xA0\xBD\xED\xB8\x80"
                                "\xC0\x80"
                                "\xD8\xB3\xD9\x84\xD8\xA7\xD9\x85";
        char buf[64];
        int64_t need = yev_utf8_to_modified_utf8(
            std_text, (int64_t)sizeof(std_text) - 1,
            NULL, 0);
        CHECK("utf8->modified size",
              need == (int64_t)sizeof(mod_text) - 1);
        CHECK("utf8->modified bytes",
              yev_utf8_to_modified_utf8(
                  std_text, (int64_t)sizeof(std_text) - 1,
                  buf, (int64_t)sizeof(buf)) == need
              && memcmp(buf, mod_text, (size_t)need) == 0);
        CHECK("utf8->modified short cap refused",
              yev_utf8_to_modified_utf8(
                  std_text, (int64_t)sizeof(std_text) - 1,
                  buf, need - 1) == -1);
        memcpy(buf, mod_text, sizeof(mod_text));
        int64_t back = yev_modified_utf8_to_utf8_inplace(
            buf, (int64_t)sizeof(mod_text) - 1);
        CHECK("modified->utf8 round-trips incl NUL/emoji",
              back == (int64_t)sizeof(std_text) - 1
              && memcmp(buf, std_text, (size_t)back) == 0);
        /* Lone surrogate -> U+FFFD; invalid byte -> '?'. */
        char lone[] = "\xED\xA0\xBD\xFF";
        int64_t ln = yev_modified_utf8_to_utf8_inplace(
            lone, 4);
        CHECK("modified lone surrogate/invalid replaced",
              ln == 4
              && memcmp(lone, "\xEF\xBF\xBD?", 4) == 0);
        /* Invalid standard bytes -> U+FFFD modified. */
        char out2[16];
        int64_t n2 = yev_utf8_to_modified_utf8(
            "\xFF\xFE", 2, out2, (int64_t)sizeof(out2));
        CHECK("utf8 invalid bytes become U+FFFD",
              n2 == 6
              && memcmp(out2, "\xEF\xBF\xBD\xEF\xBF\xBD",
                        6) == 0);
    }

    /* closure58-d: pre-33 notification truth. */
    CHECK("pre33 notif enabled is granted",
          yev_notif_pre33_state(1, 1) == 1
          && yev_notif_pre33_result(1, 1) == 1);
    CHECK("pre33 notif disabled is denied-rationale",
          yev_notif_pre33_state(1, 0) == 3
          && yev_notif_pre33_result(1, 0) == 0);
    CHECK("pre33 notif unknown syncs nothing",
          yev_notif_pre33_state(0, 1) == -1
          && yev_notif_pre33_result(0, 0) == -1);

    /* closure59-d: system dark/RTL apply-on-change. */
    CHECK("os dark unchanged is routine push",
          yev_os_system_change(0, 0, YEV_OS_SYSTEM_DARK)
              == -1
          && yev_os_system_change(
                 1, YEV_OS_SYSTEM_DARK, YEV_OS_SYSTEM_DARK)
              == -1);
    CHECK("os dark flip applies both ways",
          yev_os_system_change(
              0, YEV_OS_SYSTEM_DARK, YEV_OS_SYSTEM_DARK)
              == 1
          && yev_os_system_change(1, 0, YEV_OS_SYSTEM_DARK)
              == 0);
    CHECK("os rtl flip independent of dark bit",
          yev_os_system_change(
              1, YEV_OS_SYSTEM_DARK, YEV_OS_SYSTEM_RTL)
              == 0
          && yev_os_system_change(
                 0,
                 YEV_OS_SYSTEM_DARK | YEV_OS_SYSTEM_RTL,
                 YEV_OS_SYSTEM_RTL)
              == 1);
    CHECK("os known mask covers all bits",
          YEV_OS_KNOWN_MASK == 255
          && (YEV_OS_SYSTEM_DARK | YEV_OS_SYSTEM_RTL)
              == 192);

    /* closure60-d: file-result + sensor-mask guards. */
    CHECK("file result valid ops/outcomes",
          yev_file_result_valid(1, YEV_OUTCOME_OK)
          && yev_file_result_valid(2, YEV_OUTCOME_CANCELLED)
          && yev_file_result_valid(3, YEV_OUTCOME_UNAVAILABLE));
    CHECK("file result rejects unknown op/outcome",
          !yev_file_result_valid(0, YEV_OUTCOME_OK)
          && !yev_file_result_valid(4, YEV_OUTCOME_OK)
          && !yev_file_result_valid(-1, YEV_OUTCOME_OK)
          && !yev_file_result_valid(1, 2)
          && !yev_file_result_valid(1, -1)
          && !yev_file_result_valid(1, 99));
    CHECK("sensor wanted mask keeps known types",
          yev_sens_wanted_mask((1 << 1) | (1 << 5)
                               | (1 << 13))
              == ((1 << 1) | (1 << 5) | (1 << 13)));
    CHECK("sensor wanted mask drops unknown/negative",
          yev_sens_wanted_mask(1 << 20) == 0
          && yev_sens_wanted_mask(-1)
                 == (int)((1u << 14) - 2)
          && yev_sens_wanted_mask(0) == 0
          && yev_sens_wanted_mask(1) == 0);

    /* closure61-d: hardware-keyboard text mapping. */
    CHECK("key letters shift/caps",
          yev_key_unicode(29, 0) == 'a'
          && yev_key_unicode(29, YEV_META_SHIFT) == 'A'
          && yev_key_unicode(29, YEV_META_CAPS_LOCK) == 'A'
          && yev_key_unicode(29, YEV_META_SHIFT
                                   | YEV_META_CAPS_LOCK)
                 == 'a'
          && yev_key_unicode(54, 0) == 'z');
    CHECK("key shift digit and punct",
          yev_key_unicode(8, YEV_META_SHIFT) == '!'
          && yev_key_unicode(7, YEV_META_SHIFT) == ')'
          && yev_key_unicode(8, 0) == '1'
          && yev_key_unicode(56, YEV_META_SHIFT) == '>'
          && yev_key_unicode(73, 0) == '\\'
          && yev_key_unicode(75, YEV_META_SHIFT) == '"'
          && yev_key_unicode(76, 0) == '/');
    CHECK("key chords commit no text",
          yev_key_unicode(31, YEV_META_CTRL) == 0
          && yev_key_unicode(31, YEV_META_ALT) == 0
          && yev_key_unicode(31, YEV_META_META) == 0
          && yev_key_unicode(31, YEV_META_CTRL
                                   | YEV_META_SHIFT) == 0);
    CHECK("key numpad needs num lock",
          yev_key_unicode(144, YEV_META_NUM_LOCK) == '0'
          && yev_key_unicode(153, YEV_META_NUM_LOCK) == '9'
          && yev_key_unicode(144, 0) == 0
          && yev_key_unicode(157, 0) == '+'
          && yev_key_unicode(154, 0) == '/'
          /* closure66-d: numpad equals/parens */
          && yev_key_unicode(161, 0) == '='
          && yev_key_unicode(162, 0) == '('
          && yev_key_unicode(163, 0) == ')');
    CHECK("key unknown commits nothing",
          yev_key_unicode(4, 0) == 0
          && yev_key_unicode(0, 0) == 0
          && yev_key_unicode(-1, 0) == 0);

    /* closure62-d: control/navigation keys. */
    CHECK("key control basics",
          yev_key_control(67, 0) == 8
          && yev_key_control(66, 0) == 13
          && yev_key_control(160, 0) == 13
          && yev_key_control(4, 0) == 27
          && yev_key_control(111, 0) == 27
          && yev_key_control(29, 0) == 0);
    CHECK("key dpad arrows and center",
          yev_key_control(21, 0) == 1001
          && yev_key_control(22, 0) == 1002
          && yev_key_control(19, 0) == 1003
          && yev_key_control(20, 0) == 1004
          && yev_key_control(23, 0) == 13);
    CHECK("key shift-tab goes backward",
          yev_key_control(61, 0) == 9
          && yev_key_control(61, YEV_META_SHIFT) == 1008
          && yev_key_control(61, YEV_META_CTRL) == 0
          && yev_key_control(61, YEV_META_ALT
                                   | YEV_META_SHIFT) == 0);
    /* closure63-d: gamepad buttons + volume keys. */
    CHECK("key gamepad a b activate and back",
          yev_key_control(96, 0) == 13
          && yev_key_control(97, 0) == 27);
    CHECK("key system navigation arrows",
          yev_key_control(282, 0) == 1001
          && yev_key_control(283, 0) == 1002
          && yev_key_control(280, 0) == 1003
          && yev_key_control(281, 0) == 1004);
    CHECK("key volume adjust mapping",
          yev_key_volume_adjust(24) == 1
          && yev_key_volume_adjust(25) == -1
          && yev_key_volume_adjust(164) == 2
          && yev_key_volume_adjust(29) == 0
          && yev_key_volume_adjust(0) == 0);
    CHECK("rtl languages incl kashmiri",
          yev_language_rtl("ar") == 1
          && yev_language_rtl("ks") == 1
          /* closure67-d: legacy Yiddish code */
          && yev_language_rtl("ji") == 1
          && yev_language_rtl("yi") == 1
          && yev_language_rtl("he") == 1
          && yev_language_rtl("en") == 0
          && yev_language_rtl("ha") == 0
          && yev_language_rtl("") == 0
          && yev_language_rtl(NULL) == 0);

    printf("CHECKS passed=%d failed=%d\n", passed, failed);
    if (failed == 0) {
        printf("ANDROID LOGIC HOST TEST PASSED\n");
        return 0;
    }
    return 1;
}
