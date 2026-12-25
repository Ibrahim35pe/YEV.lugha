/* Pure adapter logic shared by the Android bridge and the
 * host test (android/tests/test_android_logic.c).
 *
 * Everything here is free of Android/JNI types so the mapping
 * and policy decisions — sensor type translation, haptic
 * pattern compilation and suppression, notification action
 * routing, accessibility action translation, outcome codes —
 * are verified on the host. The bridge supplies the platform
 * facts (has vibrator, silent mode, SDK level, ...); this
 * header decides. Contracts mirror the std engines:
 * std/sensors.yev, std/haptics.yev, std/files_share.yev,
 * std/secure_storage.yev, std/accessibility.yev.
 */
#ifndef YEV_ANDROID_LOGIC_H
#define YEV_ANDROID_LOGIC_H

#include <stdint.h>
#include <string.h>

/* ---- flag bits returned by YEV (mirror yev_tasks.yev) ---- */
enum {
    YEV_FLAG_REDRAW = 1,
    YEV_FLAG_SHOW_KEYBOARD = 2,
    YEV_FLAG_HIDE_KEYBOARD = 4,
    YEV_FLAG_REQUEST_PERMISSION = 8,
    YEV_FLAG_SAVED = 16,
    YEV_FLAG_NOTIFY = 32,
    YEV_FLAG_HAPTIC = 64,
    YEV_FLAG_SHARE = 128,
    YEV_FLAG_IMPORT_FILE = 256,
    YEV_FLAG_EXPORT_FILE = 512,
    YEV_FLAG_SECURE_BACKUP = 1024,
    YEV_FLAG_SECURE_RESTORE = 2048,
    YEV_FLAG_SENSORS_CHANGED = 4096
};

/* ---- sensors: std SENS_TYPE_* <-> ASENSOR_TYPE_* ---- */
/* std/sensors.yev types. */
enum {
    YEV_SENS_ACCELEROMETER = 1,
    YEV_SENS_GYROSCOPE = 2,
    YEV_SENS_MAGNETOMETER = 3,
    YEV_SENS_BAROMETER = 4,
    YEV_SENS_LIGHT = 5,
    YEV_SENS_PROXIMITY = 6,
    YEV_SENS_STEP_COUNTER = 7,
    YEV_SENS_HEART_RATE = 8,
    YEV_SENS_GRAVITY = 9,
    YEV_SENS_LINEAR_ACCEL = 10,
    YEV_SENS_ROTATION = 11,
    YEV_SENS_HUMIDITY = 12,
    YEV_SENS_TEMPERATURE = 13
};
/* android/sensor.h ASENSOR_TYPE_* values. */
enum {
    YEV_ASENSOR_ACCELEROMETER = 1,
    YEV_ASENSOR_MAGNETIC_FIELD = 2,
    YEV_ASENSOR_GYROSCOPE = 4,
    YEV_ASENSOR_LIGHT = 5,
    YEV_ASENSOR_PRESSURE = 6,
    YEV_ASENSOR_PROXIMITY = 8,
    YEV_ASENSOR_GRAVITY = 9,
    YEV_ASENSOR_LINEAR_ACCELERATION = 10,
    YEV_ASENSOR_ROTATION_VECTOR = 11,
    YEV_ASENSOR_RELATIVE_HUMIDITY = 12,
    YEV_ASENSOR_AMBIENT_TEMPERATURE = 13,
    YEV_ASENSOR_HEART_RATE = 21,
    YEV_ASENSOR_STEP_COUNTER = 19
};

/* std type -> ASENSOR type, or 0 when Android has no direct
 * equivalent. Every std type maps; availability on a given
 * device is a separate, runtime fact. */
static inline int yev_sens_to_asensor(int std_type) {
    switch (std_type) {
    case YEV_SENS_ACCELEROMETER: return YEV_ASENSOR_ACCELEROMETER;
    case YEV_SENS_GYROSCOPE: return YEV_ASENSOR_GYROSCOPE;
    case YEV_SENS_MAGNETOMETER: return YEV_ASENSOR_MAGNETIC_FIELD;
    case YEV_SENS_BAROMETER: return YEV_ASENSOR_PRESSURE;
    case YEV_SENS_LIGHT: return YEV_ASENSOR_LIGHT;
    case YEV_SENS_PROXIMITY: return YEV_ASENSOR_PROXIMITY;
    case YEV_SENS_STEP_COUNTER: return YEV_ASENSOR_STEP_COUNTER;
    case YEV_SENS_HEART_RATE: return YEV_ASENSOR_HEART_RATE;
    case YEV_SENS_GRAVITY: return YEV_ASENSOR_GRAVITY;
    case YEV_SENS_LINEAR_ACCEL: return YEV_ASENSOR_LINEAR_ACCELERATION;
    case YEV_SENS_ROTATION: return YEV_ASENSOR_ROTATION_VECTOR;
    case YEV_SENS_HUMIDITY: return YEV_ASENSOR_RELATIVE_HUMIDITY;
    case YEV_SENS_TEMPERATURE: return YEV_ASENSOR_AMBIENT_TEMPERATURE;
    default: return 0;
    }
}

static inline int yev_asensor_to_sens(int asensor_type) {
    switch (asensor_type) {
    case YEV_ASENSOR_ACCELEROMETER: return YEV_SENS_ACCELEROMETER;
    case YEV_ASENSOR_GYROSCOPE: return YEV_SENS_GYROSCOPE;
    case YEV_ASENSOR_MAGNETIC_FIELD: return YEV_SENS_MAGNETOMETER;
    case YEV_ASENSOR_PRESSURE: return YEV_SENS_BAROMETER;
    case YEV_ASENSOR_LIGHT: return YEV_SENS_LIGHT;
    case YEV_ASENSOR_PROXIMITY: return YEV_SENS_PROXIMITY;
    case YEV_ASENSOR_STEP_COUNTER: return YEV_SENS_STEP_COUNTER;
    case YEV_ASENSOR_HEART_RATE: return YEV_SENS_HEART_RATE;
    case YEV_ASENSOR_GRAVITY: return YEV_SENS_GRAVITY;
    case YEV_ASENSOR_LINEAR_ACCELERATION: return YEV_SENS_LINEAR_ACCEL;
    case YEV_ASENSOR_ROTATION_VECTOR: return YEV_SENS_ROTATION;
    case YEV_ASENSOR_RELATIVE_HUMIDITY: return YEV_SENS_HUMIDITY;
    case YEV_ASENSOR_AMBIENT_TEMPERATURE: return YEV_SENS_TEMPERATURE;
    default: return 0;
    }
}

/* Runtime permission a sensor needs on Android, or NULL.
 * Least privilege: the tasks app subscribes only to the
 * permission-free trio; body/activity sensors stay opt-in
 * for apps that declare and request them. */
static inline const char* yev_sens_permission(int std_type) {
    switch (std_type) {
    case YEV_SENS_HEART_RATE:
        return "android.permission.BODY_SENSORS";
    case YEV_SENS_STEP_COUNTER:
        return "android.permission.ACTIVITY_RECOGNITION";
    default:
        return NULL;
    }
}

/* Sampling period (microseconds) for a requested rate tier:
 * std SENS_PERIOD_*_MS values, clamped to what the sensor
 * itself allows (min_delay_us from ASensor_getMinDelay). */
static inline int yev_sens_period_us(int period_ms,
                                     int min_delay_us) {
    int us = period_ms * 1000;
    if (us < 1000) us = 1000;          /* never above 1 kHz */
    if (us > 1000000) us = 1000000;    /* never below 1 Hz */
    if (min_delay_us > us) us = min_delay_us;
    return us;
}

/* ASENSOR_STATUS_* -> std SENS_ACCURACY_*. */
static inline int yev_sens_accuracy(int asensor_status) {
    /* -1 unreliable, 0 low, 1 medium, 2 high (sensor.h). */
    if (asensor_status < 0) return 0;
    if (asensor_status > 2) return 3;
    return asensor_status + 1;
}

/* ---- haptics: std/haptics.yev presets + policy ---- */
/* Preset ids mirror hap_preset_names() order. Segments are
 * (duration_ms, intensity 0..100); a 0-intensity segment is a
 * pause. Identical numbers to hap_preset() in std. */
typedef struct {
    int duration_ms;
    int intensity;
} YevHapSegment;

typedef struct {
    const char* name;
    YevHapSegment segments[8];
    int count;
} YevHapPreset;

static const YevHapPreset YEV_HAP_PRESETS[] = {
    {"tap",          {{30, 60}}, 1},
    {"selection",    {{15, 40}}, 1},
    {"double-tap",   {{30, 70}, {80, 0}, {30, 70}}, 3},
    {"success",      {{40, 50}, {60, 0}, {80, 90}}, 3},
    {"warning",      {{60, 80}, {80, 0}, {60, 80}}, 3},
    {"error",        {{80, 100}, {60, 0}, {80, 100},
                      {60, 0}, {120, 100}}, 5},
    {"long-press",   {{120, 70}}, 1},
    {"tick",         {{10, 35}}, 1},
    {"click",        {{20, 80}}, 1},
    {"heavy-click",  {{35, 100}}, 1},
    {"thud",         {{60, 90}}, 1},
};
enum { YEV_HAP_PRESET_COUNT = 11 };

static inline const YevHapPreset* yev_hap_preset(int id) {
    if (id < 0 || id >= YEV_HAP_PRESET_COUNT) return NULL;
    return &YEV_HAP_PRESETS[id];
}

/* Suppression verdicts mirror std HAP_* codes. */
enum {
    YEV_HAP_PLAY = 0,
    YEV_HAP_SUPPRESS_DISABLED = 1,
    YEV_HAP_SUPPRESS_SILENT = 2,
    YEV_HAP_SUPPRESS_NO_HARDWARE = 3,
    YEV_HAP_SUPPRESS_RATE_LIMITED = 4,
    YEV_HAP_SUPPRESS_BUSY = 5,
    YEV_HAP_SUPPRESS_BAD_PATTERN = 6,
    YEV_HAP_SUPPRESS_BAD_CATEGORY = 7
};
/* Categories mirror std HAP_CATEGORY_*. */
enum {
    YEV_HAP_CATEGORY_FEEDBACK = 0,
    YEV_HAP_CATEGORY_NOTIFICATION = 1,
    YEV_HAP_CATEGORY_ALARM = 2
};

/* Decide whether a pattern may play, from platform facts:
 * user haptic setting, ringer mode, hardware presence.
 * Alarm category is the only one allowed through silent
 * mode, and only when the caller opted in. */
static inline int yev_hap_decide(int preset_id, int category,
                                 int has_vibrator,
                                 int user_enabled,
                                 int silent_mode,
                                 int alarm_through_silent) {
    if (!yev_hap_preset(preset_id)) {
        return YEV_HAP_SUPPRESS_BAD_PATTERN;
    }
    if (category < 0 || category > 2) {
        return YEV_HAP_SUPPRESS_BAD_CATEGORY;
    }
    if (!has_vibrator) return YEV_HAP_SUPPRESS_NO_HARDWARE;
    if (!user_enabled) return YEV_HAP_SUPPRESS_DISABLED;
    if (silent_mode &&
        !(category == YEV_HAP_CATEGORY_ALARM &&
          alarm_through_silent)) {
        return YEV_HAP_SUPPRESS_SILENT;
    }
    return YEV_HAP_PLAY;
}

/* Compile a preset to a VibrationEffect waveform: timings
 * alternate pause/vibrate starting with a pause, amplitudes
 * are 0..255 (0 = pause). Without amplitude control every
 * active segment is full strength (std hap_compile rule).
 * Returns the number of waveform entries, or 0 if invalid.
 * out_* arrays must hold at least 2*8+1 entries. */
static inline int yev_hap_waveform(int preset_id,
                                   int amplitude_control,
                                   int user_percent,
                                   int64_t* out_timings,
                                   int* out_amplitudes) {
    const YevHapPreset* preset = yev_hap_preset(preset_id);
    if (!preset) return 0;
    if (user_percent < 0) user_percent = 0;
    if (user_percent > 100) user_percent = 100;
    int n = 0;
    /* Waveforms start with a (possibly zero) pause. */
    out_timings[n] = 0;
    out_amplitudes[n] = 0;
    n++;
    for (int i = 0; i < preset->count; i++) {
        int intensity = preset->segments[i].intensity *
                        user_percent / 100;
        if (preset->segments[i].intensity > 0 &&
            user_percent > 0 && intensity == 0) {
            intensity = 1;
        }
        if (!amplitude_control && intensity > 0) {
            intensity = 100;
        }
        int amplitude = intensity * 255 / 100;
        if (intensity > 0 && amplitude == 0) amplitude = 1;
        out_timings[n] = preset->segments[i].duration_ms;
        out_amplitudes[n] = amplitude;
        n++;
    }
    return n;
}

/* ---- notifications: channels, categories, actions ---- */
/* Channel ids are stable once created on a device; renaming
 * one orphans the user's per-channel settings. */
#define YEV_NOTIF_CHANNEL_REMINDERS "yev_reminders"
#define YEV_NOTIF_CHANNEL_UPDATES "yev_updates"
/* NotificationManager.IMPORTANCE_* */
enum {
    YEV_NOTIF_IMPORTANCE_LOW = 2,
    YEV_NOTIF_IMPORTANCE_DEFAULT = 3,
    YEV_NOTIF_IMPORTANCE_HIGH = 4
};
/* android.app.Notification category strings. */
#define YEV_NOTIF_CATEGORY_REMINDER "reminder"
#define YEV_NOTIF_CATEGORY_STATUS "status"
/* Intent extra carrying the in-app route for tap/actions;
 * values are deep-link paths validated again in YEV. */
#define YEV_NOTIF_EXTRA_ROUTE "yev_route"
#define YEV_NOTIF_ROUTE_OPEN "/tasks/open"
#define YEV_NOTIF_ROUTE_DONE "/tasks/done"
#define YEV_NOTIF_ROUTE_ALL "/tasks"

/* A route extra is only ever a known in-app path; anything
 * else (a forged intent from another app) is dropped. */
static inline int yev_notif_route_valid(const char* route) {
    if (!route) return 0;
    return strcmp(route, YEV_NOTIF_ROUTE_OPEN) == 0 ||
           strcmp(route, YEV_NOTIF_ROUTE_DONE) == 0 ||
           strcmp(route, YEV_NOTIF_ROUTE_ALL) == 0;
}

/* ---- accessibility action translation ---- */
/* android.view.accessibility.AccessibilityNodeInfo action
 * ids -> YEV_A11Y_* codes (yev_tasks.yev). 0 = unsupported;
 * the provider must not advertise actions it cannot do. */
enum {
    YEV_ANDROID_ACTION_FOCUS = 1,
    YEV_ANDROID_ACTION_CLEAR_FOCUS = 2,
    YEV_ANDROID_ACTION_SELECT = 4,
    YEV_ANDROID_ACTION_CLICK = 16,
    YEV_ANDROID_ACTION_LONG_CLICK = 32,
    YEV_ANDROID_ACTION_ACCESSIBILITY_FOCUS = 64,
    YEV_ANDROID_ACTION_CLEAR_ACCESSIBILITY_FOCUS = 128,
    YEV_ANDROID_ACTION_SCROLL_FORWARD = 4096,
    YEV_ANDROID_ACTION_SCROLL_BACKWARD = 8192,
    YEV_ANDROID_ACTION_SET_TEXT = 2097152
};
enum {
    YEV_A11Y_CLICK = 1,
    YEV_A11Y_LONG_CLICK = 2,
    YEV_A11Y_FOCUS = 3,
    YEV_A11Y_CLEAR_FOCUS = 4,
    YEV_A11Y_SCROLL_FORWARD = 5,
    YEV_A11Y_SCROLL_BACKWARD = 6,
    YEV_A11Y_SET_TEXT = 7,
    YEV_A11Y_INPUT_FOCUS = 8,
    YEV_A11Y_CLEAR_INPUT_FOCUS = 9
};

static inline int yev_a11y_action_from_android(int action) {
    switch (action) {
    case YEV_ANDROID_ACTION_CLICK: return YEV_A11Y_CLICK;
    case YEV_ANDROID_ACTION_LONG_CLICK: return YEV_A11Y_LONG_CLICK;
    case YEV_ANDROID_ACTION_ACCESSIBILITY_FOCUS:
        return YEV_A11Y_FOCUS;
    case YEV_ANDROID_ACTION_CLEAR_ACCESSIBILITY_FOCUS:
        return YEV_A11Y_CLEAR_FOCUS;
    case YEV_ANDROID_ACTION_SCROLL_FORWARD:
        return YEV_A11Y_SCROLL_FORWARD;
    case YEV_ANDROID_ACTION_SCROLL_BACKWARD:
        return YEV_A11Y_SCROLL_BACKWARD;
    case YEV_ANDROID_ACTION_SET_TEXT: return YEV_A11Y_SET_TEXT;
    case YEV_ANDROID_ACTION_FOCUS: return YEV_A11Y_INPUT_FOCUS;
    case YEV_ANDROID_ACTION_CLEAR_FOCUS:
        return YEV_A11Y_CLEAR_INPUT_FOCUS;
    default: return 0;
    }
}

/* ---- outcome codes shared with YEV ---- */
/* std/files_share.yev FSH_* / std/secure_storage.yev SEC_*
 * subset the adapter can produce, plus adapter-level codes. */
enum {
    YEV_OUTCOME_OK = 0,
    YEV_OUTCOME_BAD_PATH = 1,      /* FSH_ERR_BAD_PATH */
    YEV_OUTCOME_NOT_FOUND = 3,     /* FSH/SEC_ERR_NOT_FOUND */
    YEV_OUTCOME_INTEGRITY = 5,     /* SEC_ERR_INTEGRITY */
    YEV_OUTCOME_TOO_BIG = 8,       /* FSH_ERR_TOO_BIG_FOR_TARGET */
    YEV_OUTCOME_GRANT_DENIED = 9,  /* FSH_ERR_GRANT_DENIED */
    YEV_OUTCOME_UNAVAILABLE = 11,  /* adapter/OS capability */
    YEV_OUTCOME_CANCELLED = 20     /* user cancelled picker */
};

/* Import/export/secure payload caps. A picker file larger
 * than this is refused before reading it into memory. */
enum {
    YEV_FILE_MAX_BYTES = 262144,
    YEV_SECURE_MAX_BYTES = 262144,
    YEV_SHARE_MAX_BYTES = 100000
};

static inline int yev_file_size_outcome(int64_t bytes) {
    if (bytes < 0) return YEV_OUTCOME_BAD_PATH;
    if (bytes > YEV_FILE_MAX_BYTES) return YEV_OUTCOME_TOO_BIG;
    return YEV_OUTCOME_OK;
}

/* Permission outcome code for YEV from platform facts:
 * 1 granted, 0 denied (rationale available), 2 denied
 * forever. Mirrors the bridge's poll/callback contract. */
static inline int yev_permission_outcome(int granted,
                                         int rationale) {
    if (granted) return 1;
    return rationale ? 0 : 2;
}

#endif /* YEV_ANDROID_LOGIC_H */
