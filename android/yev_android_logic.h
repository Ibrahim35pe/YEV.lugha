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

/* ---- wave 12: camera/location/audio/biometric adapters ---- */
/* Decision layer only: the bridge supplies platform facts
 * (hasSystemFeature, checkSelfPermission, SDK, provider and
 * enrollment state); this header decides what may be attempted,
 * which permission flow step comes next, and how an OS error
 * maps to the std outcome vocabulary. Mirrors
 * std/device_adapters.yev (same codes). The tasks app declares
 * NONE of these permissions (least privilege); an app that opts
 * into an adapter declares exactly yev_adapter_permission(). */
enum {
    YEV_ADAPTER_CAMERA = 1,
    YEV_ADAPTER_LOCATION = 2,
    YEV_ADAPTER_AUDIO_RECORD = 3,
    YEV_ADAPTER_BIOMETRIC = 4,
    YEV_ADAPTER_AUDIO_PLAYBACK = 5 /* no permission, ever */
};
/* Location variants; other adapters use variant 0. */
enum {
    YEV_LOC_VARIANT_COARSE = 0,
    YEV_LOC_VARIANT_FINE = 1,
    YEV_LOC_VARIANT_BACKGROUND = 2
};
/* Permission states mirror std/mobile.yev MOB_PERM_*. */
enum {
    YEV_PERM_UNKNOWN = 0,
    YEV_PERM_GRANTED = 1,
    YEV_PERM_DENIED = 2,
    YEV_PERM_DENIED_FOREVER = 3,
    YEV_PERM_LIMITED = 4,      /* e.g. approximate location */
    YEV_PERM_UNAVAILABLE = 5,
    YEV_PERM_NEEDS_SETTINGS = 6,
    YEV_PERM_CANCELLED = 7
};
/* Next step of a permission flow. */
enum {
    YEV_PERM_ACT_READY = 0,
    YEV_PERM_ACT_SHOW_RATIONALE = 1,
    YEV_PERM_ACT_REQUEST = 2,
    YEV_PERM_ACT_OPEN_SETTINGS = 3,
    YEV_PERM_ACT_USE_LIMITED = 4,
    YEV_PERM_ACT_UNAVAILABLE = 5,
    YEV_PERM_ACT_ASK_LATER = 6 /* denied once, do not nag now */
};

static inline const char* yev_adapter_permission(int adapter,
                                                 int variant) {
    switch (adapter) {
    case YEV_ADAPTER_CAMERA:
        return "android.permission.CAMERA";
    case YEV_ADAPTER_LOCATION:
        if (variant == YEV_LOC_VARIANT_FINE)
            return "android.permission.ACCESS_FINE_LOCATION";
        if (variant == YEV_LOC_VARIANT_BACKGROUND)
            return "android.permission.ACCESS_BACKGROUND_LOCATION";
        return "android.permission.ACCESS_COARSE_LOCATION";
    case YEV_ADAPTER_AUDIO_RECORD:
        return "android.permission.RECORD_AUDIO";
    case YEV_ADAPTER_BIOMETRIC:
        /* Normal (install-time) permission, API 28+. The older
         * USE_FINGERPRINT (API 23) is deprecated; never declare
         * both. No raw biometric data ever reaches the app:
         * the OS prompt returns a verdict (+ optional
         * CryptoObject), nothing else. */
        return "android.permission.USE_BIOMETRIC";
    default:
        return NULL; /* playback and unknown adapters */
    }
}

/* PackageManager.hasSystemFeature() string, or NULL. */
static inline const char* yev_adapter_feature(int adapter,
                                              int variant) {
    switch (adapter) {
    case YEV_ADAPTER_CAMERA:
        return "android.hardware.camera.any";
    case YEV_ADAPTER_LOCATION:
        return variant == YEV_LOC_VARIANT_FINE
                   ? "android.hardware.location.gps"
                   : "android.hardware.location";
    case YEV_ADAPTER_AUDIO_RECORD:
        return "android.hardware.microphone";
    case YEV_ADAPTER_BIOMETRIC:
        return variant == 1 ? "android.hardware.biometrics.face"
                            : "android.hardware.fingerprint";
    default:
        return NULL;
    }
}

/* Minimum SDK for the adapter API this layer targets. */
static inline int yev_adapter_min_sdk(int adapter) {
    switch (adapter) {
    case YEV_ADAPTER_BIOMETRIC: return 28; /* BiometricPrompt */
    case YEV_ADAPTER_CAMERA: return 21;    /* Camera2 */
    case YEV_ADAPTER_LOCATION: return 21;
    case YEV_ADAPTER_AUDIO_RECORD: return 21;
    case YEV_ADAPTER_AUDIO_PLAYBACK: return 21;
    default: return 0;
    }
}

/* 1 when the permission is a runtime (dangerous) permission on
 * this SDK and must be requested at the moment of need. */
static inline int yev_adapter_permission_is_runtime(int adapter,
                                                    int sdk) {
    if (adapter == YEV_ADAPTER_BIOMETRIC ||
        adapter == YEV_ADAPTER_AUDIO_PLAYBACK) {
        return 0; /* normal / none */
    }
    if (!yev_adapter_permission(adapter, 0)) return 0;
    return sdk >= 23;
}

/* Permission-flow state machine. Facts: current state, whether
 * the OS will show rationale, whether we have asked before,
 * whether a limited grant (approximate location / selected
 * photos style) can serve the feature, and whether the user
 * just tapped the feature (moment of need) vs. a passive check.
 * Rules: never prompt passively, never re-prompt after
 * denied-forever (settings is the only path), rationale before
 * a re-request, limited grant is used rather than nagging. */
static inline int yev_perm_flow_next(int state, int rationale,
                                     int asked_before,
                                     int limited_ok,
                                     int user_initiated) {
    switch (state) {
    case YEV_PERM_GRANTED:
        return YEV_PERM_ACT_READY;
    case YEV_PERM_LIMITED:
        return limited_ok ? YEV_PERM_ACT_USE_LIMITED
                          : (user_initiated
                                 ? YEV_PERM_ACT_REQUEST
                                 : YEV_PERM_ACT_USE_LIMITED);
    case YEV_PERM_DENIED_FOREVER:
    case YEV_PERM_NEEDS_SETTINGS:
        return user_initiated ? YEV_PERM_ACT_OPEN_SETTINGS
                              : YEV_PERM_ACT_ASK_LATER;
    case YEV_PERM_UNAVAILABLE:
        return YEV_PERM_ACT_UNAVAILABLE;
    case YEV_PERM_DENIED:
    case YEV_PERM_CANCELLED:
        if (!user_initiated) return YEV_PERM_ACT_ASK_LATER;
        return rationale ? YEV_PERM_ACT_SHOW_RATIONALE
                         : YEV_PERM_ACT_REQUEST;
    case YEV_PERM_UNKNOWN:
    default:
        if (!user_initiated) return YEV_PERM_ACT_ASK_LATER;
        if (asked_before && rationale)
            return YEV_PERM_ACT_SHOW_RATIONALE;
        return YEV_PERM_ACT_REQUEST;
    }
}

/* Capability verdicts. */
enum {
    YEV_CAP_READY = 0,
    YEV_CAP_NO_HARDWARE = 1,
    YEV_CAP_UNSUPPORTED_SDK = 2,
    YEV_CAP_OS_DISABLED = 3,  /* provider off / none enrolled */
    YEV_CAP_NEEDS_PERMISSION = 4,
    YEV_CAP_DENIED_FOREVER = 5,
    YEV_CAP_LIMITED_READY = 6
};

/* has_hardware: hasSystemFeature; os_enabled: location provider
 * on / biometric enrolled / mic not muted by policy. Order is
 * deliberate: hardware and SDK facts are not the user's fault
 * and must not trigger a permission prompt. */
static inline int yev_adapter_capability(int adapter, int sdk,
                                         int has_hardware,
                                         int os_enabled,
                                         int perm_state) {
    int min_sdk = yev_adapter_min_sdk(adapter);
    if (min_sdk == 0) return YEV_CAP_NO_HARDWARE;
    if (sdk < min_sdk) return YEV_CAP_UNSUPPORTED_SDK;
    if (!has_hardware) return YEV_CAP_NO_HARDWARE;
    if (!os_enabled) return YEV_CAP_OS_DISABLED;
    if (adapter == YEV_ADAPTER_BIOMETRIC ||
        adapter == YEV_ADAPTER_AUDIO_PLAYBACK) {
        return YEV_CAP_READY; /* no runtime permission */
    }
    switch (perm_state) {
    case YEV_PERM_GRANTED: return YEV_CAP_READY;
    case YEV_PERM_LIMITED: return YEV_CAP_LIMITED_READY;
    case YEV_PERM_DENIED_FOREVER:
    case YEV_PERM_NEEDS_SETTINGS: return YEV_CAP_DENIED_FOREVER;
    case YEV_PERM_UNAVAILABLE: return YEV_CAP_OS_DISABLED;
    default: return YEV_CAP_NEEDS_PERMISSION;
    }
}

/* Unified adapter outcomes (mirror std CAM/LOC numbering
 * where they overlap; 9/10 are adapter-level additions). */
enum {
    YEV_AD_OK = 1,
    YEV_AD_DENIED = 2,
    YEV_AD_CANCELLED = 3,
    YEV_AD_UNAVAILABLE = 4,
    YEV_AD_INVALID = 5,
    YEV_AD_BUSY = 6,
    YEV_AD_ERROR = 7,
    YEV_AD_NOT_READY = 8,
    YEV_AD_LOCKED_OUT = 9,
    YEV_AD_TIMEOUT = 10
};

/* CameraDevice.StateCallback.onError error codes 1..5
 * (ERROR_CAMERA_IN_USE, MAX_CAMERAS_IN_USE, DISABLED, DEVICE,
 * SERVICE). Unknown codes are ERROR, never OK. */
static inline int yev_camera2_error_to_outcome(int error) {
    switch (error) {
    case 1: return YEV_AD_BUSY;        /* in use by other app */
    case 2: return YEV_AD_BUSY;        /* max cameras in use */
    case 3: return YEV_AD_DENIED;      /* disabled by policy */
    case 4: return YEV_AD_ERROR;       /* fatal device error */
    case 5: return YEV_AD_UNAVAILABLE; /* camera service died */
    default: return YEV_AD_ERROR;
    }
}

/* BiometricPrompt error codes (androidx / android.hardware.
 * biometrics): 1 HW_UNAVAILABLE, 2 UNABLE_TO_PROCESS,
 * 3 TIMEOUT, 4 NO_SPACE, 5 CANCELED, 7 LOCKOUT,
 * 8 VENDOR, 9 LOCKOUT_PERMANENT, 10 USER_CANCELED,
 * 11 NO_BIOMETRICS, 12 HW_NOT_PRESENT, 13 NEGATIVE_BUTTON,
 * 14 NO_DEVICE_CREDENTIAL, 15 SECURITY_UPDATE_REQUIRED.
 * The verdict is all the app receives -- no template, sample
 * or embedding exists on this side of the boundary. */
static inline int yev_biometric_error_to_outcome(int error) {
    switch (error) {
    case 1: return YEV_AD_UNAVAILABLE;
    case 2: return YEV_AD_ERROR;
    case 3: return YEV_AD_TIMEOUT;
    case 5: return YEV_AD_CANCELLED;   /* system cancel */
    case 7: return YEV_AD_LOCKED_OUT;
    case 9: return YEV_AD_LOCKED_OUT;  /* permanent: credential */
    case 10: return YEV_AD_CANCELLED;  /* user cancel */
    case 11: return YEV_AD_NOT_READY;  /* none enrolled */
    case 12: return YEV_AD_UNAVAILABLE;/* no hardware */
    case 13: return YEV_AD_CANCELLED;  /* negative button */
    case 14: return YEV_AD_NOT_READY;  /* no device credential */
    case 15: return YEV_AD_UNAVAILABLE;
    default: return YEV_AD_ERROR;
    }
}

/* AudioRecord/AudioTrack error codes: 0 SUCCESS, -1 ERROR,
 * -2 BAD_VALUE, -3 INVALID_OPERATION, -6 DEAD_OBJECT,
 * -20 NO_INIT (AudioRecord.ERROR_NO_INIT is -20 in the
 * recording-state family; state UNINITIALIZED maps via
 * yev_audio_state_to_outcome). */
static inline int yev_audio_error_to_outcome(int error) {
    switch (error) {
    case 0: return YEV_AD_OK;
    case -2: return YEV_AD_INVALID;
    case -3: return YEV_AD_NOT_READY;
    case -6: return YEV_AD_UNAVAILABLE;
    case -20: return YEV_AD_NOT_READY;
    default: return YEV_AD_ERROR;
    }
}
/* AudioRecord state: 0 UNINITIALIZED, 1 INITIALIZED;
 * recording state 1 STOPPED, 3 RECORDING. */
static inline int yev_audio_state_to_outcome(int state) {
    return state == 1 ? YEV_AD_OK : YEV_AD_NOT_READY;
}

/* LocationManager provider facts -> outcome. A disabled
 * provider is UNAVAILABLE (user can enable it), a missing
 * permission is DENIED; they must not be conflated. */
static inline int yev_location_outcome(int perm_state,
                                       int provider_enabled,
                                       int has_provider) {
    if (!has_provider) return YEV_AD_UNAVAILABLE;
    if (perm_state == YEV_PERM_DENIED_FOREVER ||
        perm_state == YEV_PERM_DENIED) return YEV_AD_DENIED;
    if (perm_state != YEV_PERM_GRANTED &&
        perm_state != YEV_PERM_LIMITED) return YEV_AD_NOT_READY;
    if (!provider_enabled) return YEV_AD_UNAVAILABLE;
    return YEV_AD_OK;
}

/* ---- privacy gates (decisions, enforced before any capture) */
/* Precision actually delivered: 0 none, 1 coarse, 2 fine.
 * A coarse/limited grant can never be upgraded by asking the
 * provider for fine fixes; the adapter must fuzz (std
 * loc_fuzz_coarse) and report coarse. */
static inline int yev_location_precision(int perm_state,
                                         int fine_granted) {
    if (perm_state == YEV_PERM_GRANTED)
        return fine_granted ? 2 : 1;
    if (perm_state == YEV_PERM_LIMITED) return 1;
    return 0;
}
/* Background location (API 29+; separate settings-only grant
 * from API 30) may only be requested after foreground location
 * is already granted -- requesting both at once is refused by
 * the OS and by this layer. */
static inline int yev_background_location_may_request(
        int sdk, int foreground_state, int background_state) {
    if (sdk < 29) return 0; /* covered by foreground grant */
    if (background_state == YEV_PERM_GRANTED) return 0;
    return foreground_state == YEV_PERM_GRANTED ||
           foreground_state == YEV_PERM_LIMITED;
}
/* Mic/camera capture gate: foreground + granted + (API 31+
 * privacy indicator is OS-shown; the app must still surface
 * its own recording state). Background capture is refused
 * unless a foreground service of the matching type runs. */
static inline int yev_capture_may_start(int perm_state,
                                        int in_foreground,
                                        int fgs_of_type_running) {
    if (perm_state != YEV_PERM_GRANTED) return 0;
    return in_foreground || fgs_of_type_running;
}
/* Biometric binding: a sensitive operation requires STRONG
 * biometrics bound to a CryptoObject (key use is the proof);
 * a bare prompt verdict is enough only for low-risk unlock.
 * strength: std BIO_STRENGTH_* (1 weak, 2 strong). */
static inline int yev_biometric_binding_ok(int strength,
                                           int crypto_bound,
                                           int sensitive) {
    if (strength <= 0) return 0;
    if (!sensitive) return 1;
    return strength == 2 && crypto_bound;
}

/* Adapter session state machine (shared shape; biometric
 * prompts cannot pause, location pause = stop updates).
 * Returns the new state, or -1 for an invalid transition
 * (state unchanged -- caller counts the rejection). */
enum {
    YEV_SESS_IDLE = 0,
    YEV_SESS_OPENING = 1,
    YEV_SESS_ACTIVE = 2,
    YEV_SESS_PAUSED = 3,
    YEV_SESS_CLOSING = 4,
    YEV_SESS_ERROR = 5
};
enum {
    YEV_SESS_EV_OPEN = 1,
    YEV_SESS_EV_OPENED = 2,
    YEV_SESS_EV_PAUSE = 3,
    YEV_SESS_EV_RESUME = 4,
    YEV_SESS_EV_CLOSE = 5,
    YEV_SESS_EV_CLOSED = 6,
    YEV_SESS_EV_ERROR = 7,
    YEV_SESS_EV_RESET = 8
};
static inline int yev_adapter_session_transition(int adapter,
                                                 int state,
                                                 int event) {
    switch (state) {
    case YEV_SESS_IDLE:
        if (event == YEV_SESS_EV_OPEN) return YEV_SESS_OPENING;
        return -1;
    case YEV_SESS_OPENING:
        if (event == YEV_SESS_EV_OPENED) return YEV_SESS_ACTIVE;
        if (event == YEV_SESS_EV_CLOSE) return YEV_SESS_CLOSING;
        if (event == YEV_SESS_EV_ERROR) return YEV_SESS_ERROR;
        return -1;
    case YEV_SESS_ACTIVE:
        if (event == YEV_SESS_EV_PAUSE)
            return adapter == YEV_ADAPTER_BIOMETRIC
                       ? -1 : YEV_SESS_PAUSED;
        if (event == YEV_SESS_EV_CLOSE) return YEV_SESS_CLOSING;
        if (event == YEV_SESS_EV_ERROR) return YEV_SESS_ERROR;
        return -1;
    case YEV_SESS_PAUSED:
        if (event == YEV_SESS_EV_RESUME) return YEV_SESS_ACTIVE;
        if (event == YEV_SESS_EV_CLOSE) return YEV_SESS_CLOSING;
        if (event == YEV_SESS_EV_ERROR) return YEV_SESS_ERROR;
        return -1;
    case YEV_SESS_CLOSING:
        if (event == YEV_SESS_EV_CLOSED) return YEV_SESS_IDLE;
        if (event == YEV_SESS_EV_ERROR) return YEV_SESS_ERROR;
        return -1;
    case YEV_SESS_ERROR:
        if (event == YEV_SESS_EV_RESET) return YEV_SESS_IDLE;
        if (event == YEV_SESS_EV_CLOSE) return YEV_SESS_CLOSING;
        return -1;
    default:
        return -1;
    }
}

/* Capability fact bits probed by the bridge and handed to YEV
 * (yev_android_adapter_facts). Facts, not verdicts: YEV/std
 * decides. Permission bits mean "granted right now". */
enum {
    YEV_FACT_CAMERA_HW = 1,
    YEV_FACT_CAMERA_PERM = 2,
    YEV_FACT_LOCATION_HW = 4,
    YEV_FACT_GPS_HW = 8,
    YEV_FACT_COARSE_PERM = 16,
    YEV_FACT_FINE_PERM = 32,
    YEV_FACT_MIC_HW = 64,
    YEV_FACT_MIC_PERM = 128,
    YEV_FACT_FINGERPRINT_HW = 256,
    YEV_FACT_FACE_HW = 512,
    YEV_FACT_VULKAN_HW = 1024
};

/* ---- wave 12: hot reload decision layer ---- */
/* Dev-only by construction: a release build refuses every
 * reload, and the shipped bridge contains no reload transport
 * (compile-time gate YEV_HOT_RELOAD_DEV, default off; the
 * check script asserts its absence from the APK). Mirrors
 * std/hot_reload.yev. */
enum {
    YEV_HR_CHANGE_CODE = 1,        /* YEV code only */
    YEV_HR_CHANGE_ASSETS = 2,
    YEV_HR_CHANGE_STATE_SCHEMA = 3,
    YEV_HR_CHANGE_NATIVE = 4,      /* bridge/ABI: restart */
    YEV_HR_CHANGE_MANIFEST = 5     /* permissions: reinstall */
};
enum {
    YEV_HR_APPLY = 0,
    YEV_HR_RESTART_REQUIRED = 1,
    YEV_HR_REFUSE_RELEASE = 2,
    YEV_HR_REFUSE_UNAUTH = 3,
    YEV_HR_REFUSE_STALE = 4,
    YEV_HR_REFUSE_SCHEMA = 5,
    YEV_HR_REFUSE_PROTOCOL = 6
};
/* schema_compat: 0 same, 1 additive (new fields default),
 * 2 breaking. Generations are monotonic; a replayed or older
 * bundle is stale even if authentic. */
static inline int yev_hr_decide(int debug_build,
                                int transport_loopback,
                                int token_ok,
                                int protocol_ok,
                                int change_kind,
                                int schema_compat,
                                int64_t generation,
                                int64_t current_generation) {
    if (!debug_build) return YEV_HR_REFUSE_RELEASE;
    if (!protocol_ok) return YEV_HR_REFUSE_PROTOCOL;
    if (!transport_loopback && !token_ok)
        return YEV_HR_REFUSE_UNAUTH;
    if (generation <= current_generation)
        return YEV_HR_REFUSE_STALE;
    if (change_kind == YEV_HR_CHANGE_NATIVE ||
        change_kind == YEV_HR_CHANGE_MANIFEST)
        return YEV_HR_RESTART_REQUIRED;
    if (change_kind == YEV_HR_CHANGE_STATE_SCHEMA &&
        schema_compat >= 2)
        return YEV_HR_REFUSE_SCHEMA;
    if (change_kind < YEV_HR_CHANGE_CODE ||
        change_kind > YEV_HR_CHANGE_MANIFEST)
        return YEV_HR_REFUSE_PROTOCOL;
    return YEV_HR_APPLY;
}
enum {
    YEV_HR_KEEP = 0,
    YEV_HR_WAIT = 1,
    YEV_HR_ROLLBACK = 2
};
/* Verify window after applying: any crash, or health not
 * proven by window end, rolls back to the last-good
 * generation and quarantines the bad one. */
static inline int yev_hr_verify_decide(int crashes,
                                       int health_ok,
                                       int64_t elapsed_ms,
                                       int64_t window_ms) {
    if (crashes > 0) return YEV_HR_ROLLBACK;
    if (health_ok) return YEV_HR_KEEP;
    if (elapsed_ms >= window_ms) return YEV_HR_ROLLBACK;
    return YEV_HR_WAIT;
}
/* Preserved-state snapshot header gate: versioned, bounded,
 * checksummed. A snapshot that fails is discarded and the app
 * cold-starts -- never partially restored. */
enum { YEV_HR_STATE_MAX_BYTES = 1048576 };
static inline int yev_hr_state_snapshot_ok(int version,
                                           int64_t bytes,
                                           int checksum_ok) {
    return version >= 1 && bytes > 0 &&
           bytes <= YEV_HR_STATE_MAX_BYTES && checksum_ok;
}

/* ---- wave 12: GPU decision layer ---- */
/* Capability tiers + fallback chain + frame budget. The
 * current renderer is software (RGB frame); this layer decides
 * which tier a device should use and when to step down, so the
 * GLES/Vulkan renderers plug into tested policy. Mirrors
 * std/gpu.yev. */
enum {
    YEV_GPU_SOFTWARE = 0,
    YEV_GPU_GLES2 = 1,
    YEV_GPU_GLES3 = 2,
    YEV_GPU_VULKAN = 3
};
/* gles_milli: 2000/3000/3100...; vulkan_major_minor: 0 none,
 * 10 = 1.0, 11 = 1.1, 13 = 1.3. Vulkan is preferred only with
 * enough RAM (driver + pipeline cache footprint); GLES3 is
 * the safe accelerated tier; software always works. */
static inline int yev_gpu_tier_from_facts(int gles_milli,
                                          int vulkan_x10,
                                          int ram_mb) {
    if (vulkan_x10 >= 11 && ram_mb >= 2048)
        return YEV_GPU_VULKAN;
    if (gles_milli >= 3000) return YEV_GPU_GLES3;
    if (gles_milli >= 2000) return YEV_GPU_GLES2;
    return YEV_GPU_SOFTWARE;
}
/* Fallback after a tier failure (init failure, device lost,
 * shader compile failure): strictly down the chain, software
 * is terminal. Never retry the same tier in one session. */
static inline int yev_gpu_fallback_next(int tier) {
    if (tier > YEV_GPU_SOFTWARE) return tier - 1;
    return YEV_GPU_SOFTWARE;
}
static inline int yev_gpu_frame_budget_us(int fps) {
    if (fps <= 0) fps = 60;
    if (fps > 240) fps = 240;
    return 1000000 / fps;
}
/* Jank classes: 0 within budget, 1 over budget (<2x),
 * 2 dropped frame (>=2x), 3 severe (>=4x). */
static inline int yev_gpu_jank_class(int frame_us, int fps) {
    int budget = yev_gpu_frame_budget_us(fps);
    if (frame_us <= budget) return 0;
    if (frame_us < budget * 2) return 1;
    if (frame_us < budget * 4) return 2;
    return 3;
}
/* Adaptive quality step: -1 down, 0 hold, +1 up.
 * Down fast (EMA over budget, thermal throttling, battery
 * saver), up slow (EMA under 60% of budget and a cooldown
 * since the last change) -- hysteresis prevents oscillation.
 * thermal: 0 none, 1 light, 2 moderate, 3 severe+. */
static inline int yev_gpu_quality_step(int quality, int max_quality,
                                       int ema_frame_us, int fps,
                                       int thermal,
                                       int battery_saver,
                                       int frames_since_change) {
    int budget = yev_gpu_frame_budget_us(fps);
    if (quality > 0 &&
        (ema_frame_us > budget || thermal >= 2 ||
         battery_saver)) {
        return -1;
    }
    if (quality < max_quality && thermal == 0 &&
        !battery_saver && frames_since_change >= 240 &&
        ema_frame_us * 5 < budget * 3) {
        return 1;
    }
    return 0;
}
/* Per-tier caps the renderer must respect. */
static inline int yev_gpu_max_texture(int tier) {
    switch (tier) {
    case YEV_GPU_VULKAN: return 8192;
    case YEV_GPU_GLES3: return 4096;
    case YEV_GPU_GLES2: return 2048;
    default: return 1024;
    }
}
static inline int yev_gpu_texture_bytes(int width, int height,
                                        int tier) {
    int cap = yev_gpu_max_texture(tier);
    if (width <= 0 || height <= 0) return 0;
    if (width > cap) width = cap;
    if (height > cap) height = cap;
    return width * height * 4; /* RGBA8 */
}


#endif /* YEV_ANDROID_LOGIC_H */
