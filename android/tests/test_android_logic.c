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
          yev_sens_period_us(99999, 0) == 1000000);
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

    printf("CHECKS passed=%d failed=%d\n", passed, failed);
    if (failed == 0) {
        printf("ANDROID LOGIC HOST TEST PASSED\n");
        return 0;
    }
    return 1;
}
