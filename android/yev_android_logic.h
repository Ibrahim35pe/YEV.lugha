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
    YEV_FLAG_SENSORS_CHANGED = 4096,
    /* Media channel (std/image.yev, std/sound.yev,
     * std/video_frames.yev): PLAY_TONE asks the bridge to
     * pull PCM16 samples from the app's optional
     * yev_android_tone_samples/rate functions (weak
     * symbols; apps without them ignore the flag) and
     * play them through AudioTrack. ANIMATE_START/STOP
     * switch the bridge frame loop to ~30 fps redraws
     * while foregrounded, which is how a YEV app shows
     * real moving video frames; the app advances its
     * own timeline inside yev_android_frame. */
    YEV_FLAG_PLAY_TONE = 8192,
    YEV_FLAG_ANIMATE_START = 16384,
    YEV_FLAG_ANIMATE_STOP = 32768,
    /* Embedded media (std/media_player.yev): the app
     * queues player commands (open/play/pause/seek/
     * volume/fullscreen/close for a real video, audio
     * or image from URL/file/content/asset); the bridge
     * pulls them via the optional weak
     * yev_android_media_command and forwards them to
     * the shim overlay, which decodes with the phone
     * codec (MediaPlayer) exactly as other languages'
     * video widgets do. State/position/duration flow
     * back through yev_android_media_event. */
    YEV_FLAG_MEDIA = 65536
};

/* A tone request is playable only inside sane bounds:
 * a real sample rate and at most ten seconds of PCM, so
 * a buggy app cannot allocate an unbounded AudioTrack. */
static inline int yev_tone_request_valid(int64_t rate,
                                         int64_t count) {
    if (rate < 8000 || rate > 48000) return 0;
    if (count <= 0 || count > rate * 10) return 0;
    return 1;
}
/* Frame-loop pacing while animating: ~30 fps, and only
 * with a window in the foreground (background animation
 * would burn battery for frames nobody sees). Returns
 * the poll timeout, or -1 when animation must not run. */
static inline int yev_animate_poll_ms(int animate,
                                      int has_window,
                                      int foreground) {
    if (!animate || !has_window || !foreground) return -1;
    return 33;
}

/* ---- OS-settings bits (yev_android_os_settings) ----
 * Mirror YevActivity OS_* and yev_tasks.yev YEV_OS_*.
 * closure59-d: SYSTEM_DARK / SYSTEM_RTL close the
 * closure58-d named remainder -- dark and RTL were
 * seeded only at create, so a system theme/language
 * change while running (configChanges delivers it
 * without recreation) never reached YEV. The shim now
 * reports the current system values on every
 * OS-settings push; the app applies a value only when
 * it differs from the last system value it saw
 * (yev_os_system_change), so routine insets pushes
 * never override the user's own dark toggle, while a
 * genuine system flip is followed. */
enum {
    YEV_OS_HIGH_CONTRAST = 1,
    YEV_OS_REDUCED_MOTION = 2,
    YEV_OS_TOUCH_EXPLORATION = 4,
    YEV_OS_A11Y_ENABLED = 8,
    YEV_OS_COLOR_INVERSION = 16,
    YEV_OS_BOLD_TEXT = 32,
    YEV_OS_SYSTEM_DARK = 64,
    YEV_OS_SYSTEM_RTL = 128,
    YEV_OS_KNOWN_MASK = 255
};

/* Apply-on-change decision for one system bit: returns
 * the new system value (0/1) when it differs from the
 * previously seen system value, or -1 when unchanged
 * (routine push: keep the app's current choice, which
 * may be the user's manual toggle or a persisted
 * preference that differs from the system). */
static inline int yev_os_system_change(int prev_system,
                                       int os_bits,
                                       int bit) {
    int now = (os_bits & bit) != 0;
    return now == (prev_system != 0) ? -1 : now;
}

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
    /* closure66-d: period_ms * 1000 overflowed int
     * (UB) for a period above ~24 days in ms, before
     * the clamp below could run. Clamp in ms first;
     * the result is unchanged for every real period. */
    int us;
    if (period_ms <= 1) us = 1000;     /* never above 1 kHz */
    else if (period_ms >= 1000) us = 1000000;
    else us = period_ms * 1000;        /* never below 1 Hz */
    if (min_delay_us > us) us = min_delay_us;
    return us;
}

/* closure60-d: sanitise the app's wanted-sensor mask to
 * the std types that exist (1..13). refresh_sensors
 * trusted the raw mask: a mask with only unknown bits
 * (or a negative value) started the sensor thread,
 * enabled nothing, reported no status, and the
 * same-mask early return then treated that dead thread
 * as live forever. */
static inline int yev_sens_wanted_mask(int wanted) {
    int mask = 0;
    for (int std_type = 1; std_type <= 13; std_type++) {
        if (wanted & (1 << std_type)) {
            mask |= 1 << std_type;
        }
    }
    return mask;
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

/* ---- hardware-keyboard text mapping (closure61-d) ----
 * The bridge mapped only A-Z/0-9/space/period/comma/minus
 * and only honoured Shift for letters: Caps Lock typed
 * lowercase, Shift+1 typed "1" not "!", the numpad and
 * every other punctuation key were dead, and Ctrl/Alt/
 * Meta+letter INSERTED the letter into the focused field
 * (Ctrl+C typed "c"). Pure mapping, host-tested; keycode
 * and meta values are the NDK AKEYCODE/AMETA constants
 * (android/keycodes.h, android/input.h), US layout like
 * the previous letter/digit mapping. Returns the Unicode
 * code point to commit, or 0 for no text. */
enum {
    YEV_META_SHIFT = 0x01,
    YEV_META_ALT = 0x02,
    YEV_META_CTRL = 0x1000,
    YEV_META_META = 0x10000,
    YEV_META_CAPS_LOCK = 0x100000,
    YEV_META_NUM_LOCK = 0x200000
};
static inline int yev_key_unicode(int keycode, int meta) {
    /* Shortcut chords are not text input. */
    if (meta & (YEV_META_CTRL | YEV_META_ALT | YEV_META_META)) {
        return 0;
    }
    int shift = (meta & YEV_META_SHIFT) != 0;
    if (keycode >= 29 && keycode <= 54) { /* AKEYCODE_A..Z */
        int upper = shift != ((meta & YEV_META_CAPS_LOCK) != 0);
        return (upper ? 'A' : 'a') + (keycode - 29);
    }
    if (keycode >= 7 && keycode <= 16) { /* AKEYCODE_0..9 */
        static const char shifted[] = ")!@#$%^&*(";
        return shift ? shifted[keycode - 7]
                     : '0' + (keycode - 7);
    }
    if (keycode >= 144 && keycode <= 153) { /* NUMPAD_0..9 */
        /* Like KeyEvent.getUnicodeChar: numpad digits are
         * navigation keys while Num Lock is off. */
        return (meta & YEV_META_NUM_LOCK)
            ? '0' + (keycode - 144) : 0;
    }
    switch (keycode) {
    case 62: return ' ';                    /* SPACE */
    case 17: return '*';                    /* STAR */
    case 18: return '#';                    /* POUND */
    case 55: return shift ? '<' : ',';      /* COMMA */
    case 56: return shift ? '>' : '.';      /* PERIOD */
    case 68: return shift ? '~' : '`';      /* GRAVE */
    case 69: return shift ? '_' : '-';      /* MINUS */
    case 70: return shift ? '+' : '=';      /* EQUALS */
    case 71: return shift ? '{' : '[';      /* LEFT_BRACKET */
    case 72: return shift ? '}' : ']';      /* RIGHT_BRACKET */
    case 73: return shift ? '|' : '\\';   /* BACKSLASH */
    case 74: return shift ? ':' : ';';      /* SEMICOLON */
    case 75: return shift ? '"' : '\'';    /* APOSTROPHE */
    case 76: return shift ? '?' : '/';      /* SLASH */
    case 77: return '@';                    /* AT */
    case 81: return '+';                    /* PLUS */
    case 154: return '/';                   /* NUMPAD_DIVIDE */
    case 155: return '*';                   /* NUMPAD_MULTIPLY */
    case 156: return '-';                   /* NUMPAD_SUBTRACT */
    case 157: return '+';                   /* NUMPAD_ADD */
    case 158:                               /* NUMPAD_DOT */
        return (meta & YEV_META_NUM_LOCK) ? '.' : 0;
    case 159:                               /* NUMPAD_COMMA */
        return (meta & YEV_META_NUM_LOCK) ? ',' : 0;
    /* closure66-d: the numpad equals/paren keys
     * (161-163, android/keycodes.h) were the last
     * printable hardware keys mapped nowhere: dead
     * on every numpad that has them, like the
     * closure61-d punctuation before them. They are
     * not Num-Lock gated (KeyEvent.getUnicodeChar
     * returns them either way, like NUMPAD_ADD). */
    case 161: return '=';                   /* NUMPAD_EQUALS */
    case 162: return '(';            /* NUMPAD_LEFT_PAREN */
    case 163: return ')';           /* NUMPAD_RIGHT_PAREN */
    default: return 0;
    }
}

/* closure62-d: control/navigation keys. The bridge mapped
 * only DEL/ENTER/TAB/BACK/ESCAPE inline, so the DPAD
 * arrows (hardware keyboard, TV remote, gamepad) were
 * dead even though the UI defines MUI_KEY_LEFT/RIGHT/UP/
 * DOWN (1001-1004, std/mobile_ui.yev) for exactly them,
 * DPAD_CENTER never activated the focused control, and
 * Shift+Tab moved focus FORWARD (plain TAB) instead of
 * sending MUI_KEY_SHIFT_TAB (1008). Pure mapping,
 * host-tested; keycodes are the NDK AKEYCODE constants.
 * Returns the yev_android_key code, or 0 for none.
 * Ctrl/Alt/Meta+Tab is a shortcut chord, not focus
 * navigation, and commits nothing.
 * closure64-d: SYSTEM_NAVIGATION_* (280-283, TV /
 * system-navigation remotes) are the same four
 * directions and were consumed dead; they map to the
 * same MUI arrow codes as DPAD. */
static inline int yev_key_control(int keycode, int meta) {
    switch (keycode) {
    case 67: return 8;                     /* DEL */
    case 66:                               /* ENTER */
    case 160:                              /* NUMPAD_ENTER */
    case 96:                               /* BUTTON_A */
    case 23: return 13;                    /* DPAD_CENTER */
    case 61:                               /* TAB */
        if (meta & (YEV_META_CTRL | YEV_META_ALT |
                    YEV_META_META)) {
            return 0;
        }
        return (meta & YEV_META_SHIFT) ? 1008 : 9;
    case 4:                                /* BACK */
    case 97:                               /* BUTTON_B */
    case 111: return 27;                   /* ESCAPE */
    case 21: return 1001;                  /* DPAD_LEFT */
    case 282: return 1001;   /* SYSTEM_NAVIGATION_LEFT */
    case 22: return 1002;                  /* DPAD_RIGHT */
    case 283: return 1002;  /* SYSTEM_NAVIGATION_RIGHT */
    case 19: return 1003;                  /* DPAD_UP */
    case 280: return 1003;     /* SYSTEM_NAVIGATION_UP */
    case 20: return 1004;                  /* DPAD_DOWN */
    case 281: return 1004;   /* SYSTEM_NAVIGATION_DOWN */
    default: return 0;
    }
}

/* closure63-d: volume keys. The bridge finishes every
 * input event handled=1, and neither the control nor
 * the unicode mapping named VOLUME_UP/DOWN/MUTE, so
 * the hardware volume keys were consumed and did
 * nothing inside a YEV app (NativeActivity input never
 * reaches Activity.onKeyDown, whose default adjusts
 * the volume). Map to the shim's yevAdjustVolume
 * direction: +1 raise, -1 lower, 2 toggle mute,
 * 0 not a volume key. Keycodes are the NDK AKEYCODE
 * constants. Pure mapping, host-tested. */
static inline int yev_key_volume_adjust(int keycode) {
    switch (keycode) {
    case 24: return 1;                     /* VOLUME_UP */
    case 25: return -1;                    /* VOLUME_DOWN */
    case 164: return 2;                    /* VOLUME_MUTE */
    default: return 0;
    }
}

/* closure62-d: RTL primary languages (ISO 639-1, the
 * 2-letter code AConfiguration_getLanguage returns).
 * The bridge's inline list missed Kashmiri (ks, Arabic
 * script), which laid out LTR; the list now lives here
 * so it is host-tested. Script-ambiguous languages
 * (e.g. Hausa, Latin by default) stay LTR. */
static inline int yev_language_rtl(const char* language) {
    if (!language || !language[0] || !language[1]) {
        return 0;
    }
    char a = language[0];
    char b = language[1];
    return (a == 'a' && b == 'r') || /* Arabic */
           (a == 'f' && b == 'a') || /* Persian */
           (a == 'u' && b == 'r') || /* Urdu */
           (a == 'h' && b == 'e') || /* Hebrew */
           (a == 'i' && b == 'w') || /* Hebrew, legacy */
           (a == 'p' && b == 's') || /* Pashto */
           (a == 's' && b == 'd') || /* Sindhi */
           (a == 'u' && b == 'g') || /* Uyghur */
           (a == 'd' && b == 'v') || /* Divehi */
           (a == 'y' && b == 'i') || /* Yiddish */
           /* closure67-d: Android's Java locale still
            * reports the legacy code "ji" for Yiddish
            * (like "iw" for Hebrew above, which was
            * handled); "ji" laid out LTR. */
           (a == 'j' && b == 'i') || /* Yiddish, legacy */
           (a == 'k' && b == 's');   /* Kashmiri */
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

/* Import/export/secure payload caps. A picker (SAF) file
 * larger than this is refused while streaming it in,
 * before it is handed to YEV as one String.
 *
 * YEV_FILE_MAX_BYTES (closure36-a): raised from 256 KiB
 * to 16 MiB. The SAF import path is text-in/String-out
 * (YevActivity.handleImportResult streams 8 KiB chunks
 * into a ByteArrayOutputStream and aborts past the cap;
 * the bridge re-checks strlen), so the cap is a memory
 * bound, not a format limit: 16 MiB of UTF-8 text is
 * ~32 MiB as a Java String plus the native copy, safe
 * on low-end devices, and covers real documents/exports
 * that 256 KiB refused. Binary/large media belongs to
 * the streaming adapter paths, not this String channel.
 * YevActivity.FILE_MAX_BYTES mirrors this value.
 *
 * YEV_SECURE_MAX_BYTES stays 256 KiB: secure-storage
 * payloads are secrets (tokens/keys), never documents;
 * a larger cap would only widen the plaintext held in
 * memory. YEV_SHARE_MAX_BYTES is the share-text cap. */
enum {
    YEV_FILE_MAX_BYTES = 16777216, /* 16 MiB */
    YEV_SECURE_MAX_BYTES = 262144, /* 256 KiB, secrets */
    YEV_SHARE_MAX_BYTES = 100000
};

/* closure60-d: a file-result delivery is only meaningful
 * for the three shim ops (1 import, 2 export, 3 share)
 * with a known outcome code. nativeFileResult passed
 * both through unvalidated, and the apps treat any
 * unknown op with OUTCOME_OK as an import -- a stale or
 * forged delivery could import text nobody picked. */
static inline int yev_file_result_valid(int op, int outcome) {
    if (op < 1 || op > 3) return 0;
    switch (outcome) {
    case YEV_OUTCOME_OK:
    case YEV_OUTCOME_BAD_PATH:
    case YEV_OUTCOME_NOT_FOUND:
    case YEV_OUTCOME_INTEGRITY:
    case YEV_OUTCOME_TOO_BIG:
    case YEV_OUTCOME_GRANT_DENIED:
    case YEV_OUTCOME_UNAVAILABLE:
    case YEV_OUTCOME_CANCELLED:
        return 1;
    default:
        return 0;
    }
}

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

/* closure54-d: the silent permission-STATE sync uses a
 * different code space than the permission RESULT:
 * state 3 = denied with rationale, where result 0 means
 * the same thing (and state 0 is not a state at all --
 * the bridge initialises its known-code to -1 and the
 * poll treats 0 as never-asked). Storing a raw result
 * code as the known state made every denied-with-
 * rationale result look like a state change on the next
 * poll, re-syncing the broker. Map at the boundary. */
static inline int yev_permission_state_from_result(
        int result_code) {
    if (result_code == 0) return 3;
    return result_code;
}

/* closure58-d: POST_NOTIFICATIONS is a runtime
 * permission only from API 33. Before that the bridge
 * fabricated "granted" on request and the poll read
 * the (nonexistent) permission as denied/not-asked, so
 * a user who had turned the app's notifications off in
 * Settings was told reminders were on while the system
 * silently dropped every post. The pre-33 truth is
 * NotificationManager.areNotificationsEnabled()
 * (API 24+): enabled -> granted (state/result 1),
 * disabled -> denied-with-rationale (state 3, result
 * 0: the user can re-enable in Settings, so it is not
 * denied-forever), unknown (JNI failure) -> -1,
 * sync/deliver nothing rather than invent a grant. */
static inline int yev_notif_pre33_state(int enabled_known,
                                        int enabled) {
    if (!enabled_known) return -1;
    return enabled ? 1 : 3;
}
static inline int yev_notif_pre33_result(int enabled_known,
                                         int enabled) {
    if (!enabled_known) return -1;
    return enabled ? 1 : 0;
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
    YEV_ADAPTER_AUDIO_PLAYBACK = 5, /* no permission, ever */
    YEV_ADAPTER_BLUETOOTH = 6,      /* wave 13 */
    YEV_ADAPTER_NFC = 7             /* wave 13 */
};
enum {
    YEV_BT_SCAN = 0,
    YEV_BT_CONNECT = 1,
    YEV_BT_ADVERTISE = 2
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
    case YEV_ADAPTER_BLUETOOTH:
        /* Modern (API 31+) names; per-SDK choice incl.
         * legacy names is yev_hs_permission below. */
        if (variant == YEV_BT_CONNECT)
            return "android.permission.BLUETOOTH_CONNECT";
        if (variant == YEV_BT_ADVERTISE)
            return "android.permission.BLUETOOTH_ADVERTISE";
        return "android.permission.BLUETOOTH_SCAN";
    case YEV_ADAPTER_NFC:
        return "android.permission.NFC"; /* normal */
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
    case YEV_ADAPTER_BLUETOOTH:
        return variant == 1 ? "android.hardware.bluetooth"
                            : "android.hardware.bluetooth_le";
    case YEV_ADAPTER_NFC:
        return "android.hardware.nfc";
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
    case YEV_ADAPTER_BLUETOOTH: return 21;
    case YEV_ADAPTER_NFC: return 21;
    default: return 0;
    }
}

/* 1 when the permission is a runtime (dangerous) permission on
 * this SDK and must be requested at the moment of need. */
static inline int yev_adapter_permission_is_runtime(int adapter,
                                                    int sdk) {
    if (adapter == YEV_ADAPTER_BIOMETRIC ||
        adapter == YEV_ADAPTER_AUDIO_PLAYBACK ||
        adapter == YEV_ADAPTER_NFC) {
        return 0; /* normal / none */
    }
    if (adapter == YEV_ADAPTER_BLUETOOTH) return sdk >= 31;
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
    if (adapter == YEV_ADAPTER_AUDIO_PLAYBACK) {
        return YEV_CAP_READY; /* no permission, ever */
    }
    /* closure67-d: biometric and NFC have no *runtime*
     * permission, but they do have a manifest one
     * (USE_BIOMETRIC / NFC, install-time). Capability
     * returned READY for every perm_state, so an app
     * that never declared either was told the session
     * was ready and then refused by the framework
     * (enableReaderMode / authenticate throw
     * SecurityException) -- the closure66-d Bluetooth
     * truth class. A declared install-time grant reads
     * GRANTED from checkSelfPermission, so requiring
     * it changes nothing for a correctly declared app. */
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
    YEV_FACT_VULKAN_HW = 1024,
    YEV_FACT_BLUETOOTH_HW = 2048,
    YEV_FACT_NFC_HW = 4096,
    YEV_FACT_BT_SCAN_PERM = 8192,
    YEV_FACT_BT_CONNECT_PERM = 16384,
    /* closure67-d: install-time permission facts for
     * the two adapters whose capability used to assume
     * the grant (see yev_adapter_capability). New bits
     * only; older YEV apps ignore them. */
    YEV_FACT_BIOMETRIC_PERM = 32768,
    YEV_FACT_NFC_PERM = 65536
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
        /* closure66-d: ema_frame_us * 5 overflowed
         * int for a pathological frame time. */
        (int64_t)ema_frame_us * 5 < (int64_t)budget * 3) {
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


/* ---- wave 13: hardware-session decision/state layer ---- */
/* Mirrors std/hardware_sessions.yev (same codes): camera,
 * location, audio record/playback, biometric, bluetooth and
 * NFC sessions -- lifecycle interruption/recovery, stale
 * callback generations, resource arbitration, permission
 * sequencing per SDK, and one error taxonomy. Decision
 * only: the bridge supplies facts/outcomes and acts on
 * verdicts; no hardware session is started by this header.
 * No raw biometric data exists on this side of the boundary. */
enum {
    YEV_HS_IDLE = 0, YEV_HS_OPENING = 1, YEV_HS_ACTIVE = 2,
    YEV_HS_PAUSED = 3, YEV_HS_CLOSING = 4, YEV_HS_ERROR = 5,
    YEV_HS_INTERRUPTED = 6, YEV_HS_RECOVERING = 7
};
enum {
    YEV_HS_EV_OPEN = 1, YEV_HS_EV_OPENED = 2,
    YEV_HS_EV_PAUSE = 3, YEV_HS_EV_RESUME = 4,
    YEV_HS_EV_CLOSE = 5, YEV_HS_EV_CLOSED = 6,
    YEV_HS_EV_ERROR = 7, YEV_HS_EV_RESET = 8,
    YEV_HS_EV_INTERRUPT = 9, YEV_HS_EV_RECOVER = 10,
    YEV_HS_EV_RECOVERED = 11, YEV_HS_EV_CONFIGURE = 12,
    YEV_HS_EV_START_WORK = 13, YEV_HS_EV_WORK_DONE = 14
};
enum {
    YEV_HS_STALE_CALLBACK = 11,
    YEV_HS_INTERRUPTED_OUT = 12,
    YEV_HS_CONFLICT = 14
};
enum {
    YEV_HS_LC_RESUME = 1, YEV_HS_LC_PAUSE = 2,
    YEV_HS_LC_STOP = 3, YEV_HS_LC_DESTROY = 4,
    YEV_HS_LC_CONFIG_CHANGE = 5, YEV_HS_LC_PROCESS_DEATH = 6,
    YEV_HS_LC_FOCUS_GAIN = 7, YEV_HS_LC_FOCUS_LOSS = 8
};
enum {
    YEV_HS_ACT_CONTINUE = 0, YEV_HS_ACT_PAUSE = 1,
    YEV_HS_ACT_STOP = 2, YEV_HS_ACT_CANCEL = 3,
    YEV_HS_ACT_KEEP_FGS = 4, YEV_HS_ACT_RESTART = 5,
    YEV_HS_ACT_RECONFIGURE = 6, YEV_HS_ACT_USER_ACTION = 7
};
enum {
    YEV_HS_CAT_NONE = 0, YEV_HS_CAT_USER = 1,
    YEV_HS_CAT_PERMISSION = 2, YEV_HS_CAT_HARDWARE = 3,
    YEV_HS_CAT_OS_SERVICE = 4, YEV_HS_CAT_CONFIG = 5,
    YEV_HS_CAT_TRANSIENT = 6, YEV_HS_CAT_FATAL = 7,
    YEV_HS_CAT_SECURITY = 8
};
enum {
    YEV_HS_REC_NONE = 0, YEV_HS_REC_RETRY_NOW = 1,
    YEV_HS_REC_RETRY_BACKOFF = 2, YEV_HS_REC_USER_ACTION = 3,
    YEV_HS_REC_SETTINGS = 4, YEV_HS_REC_RECONFIGURE = 5,
    YEV_HS_REC_GIVE_UP = 6
};
enum { YEV_HS_MAX_RECOVERIES = 5 };

static inline int yev_hs_is_capture(int kind) {
    return kind == YEV_ADAPTER_CAMERA ||
           kind == YEV_ADAPTER_AUDIO_RECORD;
}
static inline int yev_hs_requires_foreground(
        int kind, int background_granted, int fgs_running) {
    if (yev_hs_is_capture(kind)) return !fgs_running;
    if (kind == YEV_ADAPTER_LOCATION)
        return !background_granted && !fgs_running;
    if (kind == YEV_ADAPTER_BIOMETRIC ||
        kind == YEV_ADAPTER_NFC) return 1;
    return 0;
}
static inline int yev_hs_conflicts(int a, int b) {
    if (a < 1 || a > 7 || b < 1 || b > 7) return 1;
    if (a == b) return a != YEV_ADAPTER_LOCATION;
    if (a == YEV_ADAPTER_BIOMETRIC ||
        b == YEV_ADAPTER_BIOMETRIC) {
        int other = a == YEV_ADAPTER_BIOMETRIC ? b : a;
        return yev_hs_is_capture(other);
    }
    return 0;
}
enum {
    YEV_HS_ARB_ALLOW = 0, YEV_HS_ARB_DENY_BUSY = 1,
    YEV_HS_ARB_PREEMPT = 2, YEV_HS_ARB_MERGE = 3
};
static inline int yev_hs_arbitrate(int existing_kind,
                                   int existing_state,
                                   int new_kind,
                                   int existing_priority,
                                   int new_priority) {
    if (existing_state == YEV_HS_IDLE ||
        existing_state == YEV_HS_CLOSING ||
        existing_state == YEV_HS_ERROR)
        return YEV_HS_ARB_ALLOW;
    if (existing_kind == YEV_ADAPTER_LOCATION &&
        new_kind == YEV_ADAPTER_LOCATION)
        return YEV_HS_ARB_MERGE;
    if (!yev_hs_conflicts(existing_kind, new_kind))
        return YEV_HS_ARB_ALLOW;
    if (existing_kind == YEV_ADAPTER_BIOMETRIC ||
        existing_kind == YEV_ADAPTER_NFC)
        return YEV_HS_ARB_DENY_BUSY;
    if (new_priority > existing_priority)
        return YEV_HS_ARB_PREEMPT;
    return YEV_HS_ARB_DENY_BUSY;
}

/* Unified session machine. A biometric prompt cannot pause
 * or sit interrupted: interruption cancels it into ERROR. */
static inline int yev_hs_transition(int kind, int state,
                                    int event) {
    switch (state) {
    case YEV_HS_IDLE:
        if (event == YEV_HS_EV_OPEN) return YEV_HS_OPENING;
        if (event == YEV_HS_EV_CONFIGURE) return YEV_HS_IDLE;
        return -1;
    case YEV_HS_OPENING:
        if (event == YEV_HS_EV_OPENED) return YEV_HS_ACTIVE;
        if (event == YEV_HS_EV_CLOSE) return YEV_HS_CLOSING;
        if (event == YEV_HS_EV_INTERRUPT)
            return kind == YEV_ADAPTER_BIOMETRIC
                       ? YEV_HS_ERROR : YEV_HS_INTERRUPTED;
        if (event == YEV_HS_EV_ERROR) return YEV_HS_ERROR;
        return -1;
    case YEV_HS_ACTIVE:
        if (event == YEV_HS_EV_PAUSE)
            return kind == YEV_ADAPTER_BIOMETRIC
                       ? -1 : YEV_HS_PAUSED;
        if (event == YEV_HS_EV_INTERRUPT)
            return kind == YEV_ADAPTER_BIOMETRIC
                       ? YEV_HS_ERROR : YEV_HS_INTERRUPTED;
        if (event == YEV_HS_EV_START_WORK ||
            event == YEV_HS_EV_WORK_DONE) return YEV_HS_ACTIVE;
        if (event == YEV_HS_EV_CLOSE) return YEV_HS_CLOSING;
        if (event == YEV_HS_EV_ERROR) return YEV_HS_ERROR;
        return -1;
    case YEV_HS_PAUSED:
        if (event == YEV_HS_EV_RESUME) return YEV_HS_ACTIVE;
        if (event == YEV_HS_EV_CONFIGURE) return YEV_HS_PAUSED;
        if (event == YEV_HS_EV_INTERRUPT)
            return YEV_HS_INTERRUPTED;
        if (event == YEV_HS_EV_CLOSE) return YEV_HS_CLOSING;
        if (event == YEV_HS_EV_ERROR) return YEV_HS_ERROR;
        return -1;
    case YEV_HS_INTERRUPTED:
        if (event == YEV_HS_EV_RECOVER ||
            event == YEV_HS_EV_RESUME) return YEV_HS_RECOVERING;
        if (event == YEV_HS_EV_CLOSE) return YEV_HS_CLOSING;
        if (event == YEV_HS_EV_ERROR) return YEV_HS_ERROR;
        return -1;
    case YEV_HS_RECOVERING:
        if (event == YEV_HS_EV_RECOVERED) return YEV_HS_ACTIVE;
        if (event == YEV_HS_EV_INTERRUPT)
            return YEV_HS_INTERRUPTED;
        if (event == YEV_HS_EV_CLOSE) return YEV_HS_CLOSING;
        if (event == YEV_HS_EV_ERROR) return YEV_HS_ERROR;
        return -1;
    case YEV_HS_CLOSING:
        if (event == YEV_HS_EV_CLOSED) return YEV_HS_IDLE;
        if (event == YEV_HS_EV_ERROR) return YEV_HS_ERROR;
        return -1;
    case YEV_HS_ERROR:
        if (event == YEV_HS_EV_RESET) return YEV_HS_IDLE;
        if (event == YEV_HS_EV_CLOSE) return YEV_HS_CLOSING;
        return -1;
    default:
        return -1;
    }
}
static inline int yev_hs_is_callback_event(int event) {
    return event == YEV_HS_EV_OPENED ||
           event == YEV_HS_EV_CLOSED ||
           event == YEV_HS_EV_WORK_DONE ||
           event == YEV_HS_EV_RECOVERED ||
           event == YEV_HS_EV_ERROR;
}
/* Stale-generation callback gate: generation 0 is a local
 * command, not a callback. */
static inline int yev_hs_callback_is_stale(int event,
                                           int generation,
                                           int current) {
    return yev_hs_is_callback_event(event) &&
           generation != 0 && generation != current;
}
static inline int yev_hs_backoff_ms(int consecutive_failures) {
    int attempt = consecutive_failures;
    if (attempt < 1) attempt = 1;
    if (attempt > 6) attempt = 6;
    int delay = 250;
    for (int i = 1; i < attempt; i++) delay *= 2;
    if (delay > 8000) delay = 8000;
    return delay + (attempt * 137) % 250;
}
static inline int yev_hs_may_recover(int kind, int reason,
                                     int perm_state,
                                     int in_foreground,
                                     int fgs_running,
                                     int adapter_on) {
    if (reason == 7) return 0; /* PERM_REVOKED */
    if (kind == YEV_ADAPTER_BIOMETRIC) return 0;
    if (yev_hs_is_capture(kind))
        return perm_state == YEV_PERM_GRANTED &&
               (in_foreground || fgs_running);
    if (kind == YEV_ADAPTER_LOCATION)
        return adapter_on &&
               (perm_state == YEV_PERM_GRANTED ||
                perm_state == YEV_PERM_LIMITED);
    if (kind == YEV_ADAPTER_BLUETOOTH)
        return adapter_on && perm_state == YEV_PERM_GRANTED;
    if (kind == YEV_ADAPTER_NFC)
        return adapter_on && in_foreground;
    return 1;
}
static inline int yev_hs_recovery_decision(int category,
                                           int outcome,
                                           int failures) {
    if (category == YEV_HS_CAT_PERMISSION)
        return outcome == YEV_AD_DENIED
                   ? YEV_HS_REC_SETTINGS
                   : YEV_HS_REC_USER_ACTION;
    if (category == YEV_HS_CAT_USER ||
        category == YEV_HS_CAT_SECURITY)
        return YEV_HS_REC_USER_ACTION;
    if (category == YEV_HS_CAT_CONFIG)
        return YEV_HS_REC_RECONFIGURE;
    if (category == YEV_HS_CAT_FATAL) return YEV_HS_REC_GIVE_UP;
    if (failures >= YEV_HS_MAX_RECOVERIES)
        return YEV_HS_REC_GIVE_UP;
    if (category == YEV_HS_CAT_TRANSIENT ||
        outcome == YEV_AD_BUSY || outcome == YEV_AD_TIMEOUT)
        return failures <= 1 ? YEV_HS_REC_RETRY_NOW
                             : YEV_HS_REC_RETRY_BACKOFF;
    if (category == YEV_HS_CAT_HARDWARE ||
        category == YEV_HS_CAT_OS_SERVICE)
        return YEV_HS_REC_RETRY_BACKOFF;
    return YEV_HS_REC_GIVE_UP;
}
static inline int yev_hs_lifecycle_action(int kind, int lc,
                                          int state,
                                          int fgs_running,
                                          int bg_granted) {
    if (state == YEV_HS_IDLE || state == YEV_HS_CLOSING)
        return YEV_HS_ACT_CONTINUE;
    if (lc == YEV_HS_LC_DESTROY) return YEV_HS_ACT_STOP;
    if (lc == YEV_HS_LC_RESUME || lc == YEV_HS_LC_FOCUS_GAIN)
        return (state == YEV_HS_INTERRUPTED ||
                state == YEV_HS_PAUSED)
                   ? YEV_HS_ACT_RESTART : YEV_HS_ACT_CONTINUE;
    if (lc == YEV_HS_LC_CONFIG_CHANGE)
        return kind == YEV_ADAPTER_CAMERA
                   ? YEV_HS_ACT_RECONFIGURE
                   : YEV_HS_ACT_CONTINUE;
    if (lc == YEV_HS_LC_PROCESS_DEATH) return YEV_HS_ACT_STOP;
    if (kind == YEV_ADAPTER_BIOMETRIC) return YEV_HS_ACT_CANCEL;
    if (kind == YEV_ADAPTER_NFC) return YEV_HS_ACT_STOP;
    if (yev_hs_is_capture(kind))
        return fgs_running ? YEV_HS_ACT_KEEP_FGS
                           : YEV_HS_ACT_STOP;
    if (kind == YEV_ADAPTER_LOCATION)
        return (bg_granted || fgs_running)
                   ? YEV_HS_ACT_CONTINUE : YEV_HS_ACT_PAUSE;
    return YEV_HS_ACT_CONTINUE;
}
static inline int yev_hs_restore_action(int kind, int was_active,
                                        int perm_state,
                                        int focus_regranted) {
    if (!was_active) return YEV_HS_ACT_CONTINUE;
    if (kind == YEV_ADAPTER_LOCATION)
        return (perm_state == YEV_PERM_GRANTED ||
                perm_state == YEV_PERM_LIMITED)
                   ? YEV_HS_ACT_RESTART
                   : YEV_HS_ACT_USER_ACTION;
    if (kind == YEV_ADAPTER_BLUETOOTH)
        return perm_state == YEV_PERM_GRANTED
                   ? YEV_HS_ACT_RESTART
                   : YEV_HS_ACT_USER_ACTION;
    if (kind == YEV_ADAPTER_AUDIO_PLAYBACK)
        return focus_regranted ? YEV_HS_ACT_RESTART
                               : YEV_HS_ACT_USER_ACTION;
    return YEV_HS_ACT_USER_ACTION;
}

/* Permission per kind/variant/SDK. Bluetooth scan/connect/
 * advertise are runtime from API 31; legacy names are
 * normal and legacy scan needed location (sequence gate).
 * NFC is normal. INTERNET is never returned. */
static inline const char* yev_hs_permission(int kind,
                                            int variant,
                                            int sdk) {
    if (kind == YEV_ADAPTER_BLUETOOTH) {
        if (sdk >= 31) {
            if (variant == YEV_BT_CONNECT)
                return "android.permission.BLUETOOTH_CONNECT";
            if (variant == YEV_BT_ADVERTISE)
                return "android.permission.BLUETOOTH_ADVERTISE";
            return "android.permission.BLUETOOTH_SCAN";
        }
        return variant == YEV_BT_SCAN
                   ? "android.permission.BLUETOOTH"
                   : "android.permission.BLUETOOTH_ADMIN";
    }
    if (kind == YEV_ADAPTER_NFC)
        return "android.permission.NFC";
    return yev_adapter_permission(kind, variant);
}
static inline int yev_hs_permission_is_runtime(int kind,
                                               int variant,
                                               int sdk) {
    (void)variant;
    if (kind == YEV_ADAPTER_NFC ||
        kind == YEV_ADAPTER_BIOMETRIC ||
        kind == YEV_ADAPTER_AUDIO_PLAYBACK) return 0;
    if (kind == YEV_ADAPTER_BLUETOOTH) return sdk >= 31;
    return yev_adapter_permission_is_runtime(kind, sdk);
}
static inline int yev_hs_permission_sequence_ok(
        int kind, int variant, int sdk, int foreground_state,
        int second_state) {
    if (kind == YEV_ADAPTER_LOCATION &&
        variant == YEV_LOC_VARIANT_BACKGROUND)
        return yev_background_location_may_request(
            sdk, foreground_state, second_state);
    if (kind == YEV_ADAPTER_BLUETOOTH &&
        variant == YEV_BT_SCAN && sdk < 31)
        return foreground_state == YEV_PERM_GRANTED ||
               foreground_state == YEV_PERM_LIMITED;
    if (kind == YEV_ADAPTER_CAMERA && variant == 1)
        return foreground_state == YEV_PERM_GRANTED &&
               second_state == YEV_PERM_GRANTED;
    return 1;
}
static inline int yev_hs_perm_result_state(int granted,
                                           int rationale,
                                           int present) {
    if (!present) return YEV_PERM_CANCELLED;
    if (granted) return YEV_PERM_GRANTED;
    return rationale ? YEV_PERM_DENIED
                     : YEV_PERM_DENIED_FOREVER;
}
static inline int yev_hs_capability_from_facts(int kind,
                                               int sdk,
                                               int facts,
                                               int os_enabled) {
    int has_hw = 0;
    int perm = YEV_PERM_UNKNOWN;
    switch (kind) {
    case YEV_ADAPTER_CAMERA:
        has_hw = (facts & YEV_FACT_CAMERA_HW) != 0;
        if (facts & YEV_FACT_CAMERA_PERM)
            perm = YEV_PERM_GRANTED;
        break;
    case YEV_ADAPTER_LOCATION:
        has_hw = (facts & YEV_FACT_LOCATION_HW) != 0;
        if (facts & YEV_FACT_FINE_PERM) perm = YEV_PERM_GRANTED;
        else if (facts & YEV_FACT_COARSE_PERM)
            perm = YEV_PERM_LIMITED;
        break;
    case YEV_ADAPTER_AUDIO_RECORD:
        has_hw = (facts & YEV_FACT_MIC_HW) != 0;
        if (facts & YEV_FACT_MIC_PERM) perm = YEV_PERM_GRANTED;
        break;
    case YEV_ADAPTER_BIOMETRIC:
        has_hw = (facts & (YEV_FACT_FINGERPRINT_HW |
                           YEV_FACT_FACE_HW)) != 0;
        /* closure67-d: was unconditionally GRANTED. */
        if (facts & YEV_FACT_BIOMETRIC_PERM)
            perm = YEV_PERM_GRANTED;
        break;
    case YEV_ADAPTER_AUDIO_PLAYBACK:
        has_hw = 1; perm = YEV_PERM_GRANTED; break;
    case YEV_ADAPTER_BLUETOOTH:
        has_hw = (facts & YEV_FACT_BLUETOOTH_HW) != 0;
        /* closure66-d: either permission alone read as
         * granted, so capability said READY with only
         * SCAN (or only CONNECT) -- but the session
         * contract reports device addresses and
         * closure64-d made startBluetoothScan refuse
         * without both. Capability must not promise a
         * session the adapter will not start. */
        if ((facts & YEV_FACT_BT_SCAN_PERM) &&
            (facts & YEV_FACT_BT_CONNECT_PERM) &&
            /* closure67-d: pre-31 scan RESULTS are
             * location-gated (closure58-d: the session
             * refuses without a location grant), so
             * capability said READY on API <= 30 for a
             * scan that could never sight anything.
             * Either location fact serves (the session
             * accepts coarse below targetSdk 29, fine
             * above; capability cannot see targetSdk,
             * so this stays a necessary condition). */
            (sdk >= 31 ||
             (facts & (YEV_FACT_FINE_PERM |
                       YEV_FACT_COARSE_PERM))))
            perm = YEV_PERM_GRANTED;
        break;
    case YEV_ADAPTER_NFC:
        has_hw = (facts & YEV_FACT_NFC_HW) != 0;
        /* closure67-d: was unconditionally GRANTED. */
        if (facts & YEV_FACT_NFC_PERM)
            perm = YEV_PERM_GRANTED;
        break;
    default: break;
    }
    return yev_adapter_capability(kind, sdk, has_hw, os_enabled,
                                  perm);
}

/* Per-kind config / event gates (mirror the YEV unit). */
static inline int yev_hs_camera_config_outcome(
        int width, int height, int fps, int max_width,
        int max_height, int max_fps, int format, int flash_on,
        int has_flash) {
    if (width <= 0 || height <= 0 || fps <= 0)
        return YEV_AD_INVALID;
    if (width > max_width || height > max_height ||
        fps > max_fps) return YEV_AD_INVALID;
    if (format < 1 || format > 3) return YEV_AD_INVALID;
    if (flash_on && !has_flash) return YEV_AD_INVALID;
    return YEV_AD_OK;
}
static inline int yev_hs_camera_capture_failure(int reason) {
    return reason == 1 ? YEV_AD_CANCELLED : YEV_AD_ERROR;
}
enum {
    YEV_HS_FIX_ACCEPT = 0, YEV_HS_FIX_STALE = 1,
    YEV_HS_FIX_INACCURATE = 2, YEV_HS_FIX_MOCK = 3,
    YEV_HS_FIX_OUT_OF_ORDER = 4, YEV_HS_FIX_THROTTLED = 5,
    YEV_HS_FIX_TOO_CLOSE = 6, YEV_HS_FIX_NO_PRECISION = 7
};
static inline int yev_hs_location_fix_decision(
        int64_t now_ms, int64_t fix_ms, int accuracy_m,
        int max_accuracy_m, int precision, int is_mock,
        int allow_mock, int64_t last_fix_ms,
        int min_interval_ms, int moved_milli,
        int min_distance_milli) {
    if (precision <= 0) return YEV_HS_FIX_NO_PRECISION;
    if (is_mock && !allow_mock) return YEV_HS_FIX_MOCK;
    if (fix_ms > now_ms) return YEV_HS_FIX_OUT_OF_ORDER;
    if (last_fix_ms > 0 && fix_ms <= last_fix_ms)
        return YEV_HS_FIX_OUT_OF_ORDER;
    if (now_ms - fix_ms > 30000) return YEV_HS_FIX_STALE;
    if (accuracy_m <= 0 || accuracy_m > max_accuracy_m)
        return YEV_HS_FIX_INACCURATE;
    if (last_fix_ms > 0 &&
        fix_ms - last_fix_ms < min_interval_ms)
        return YEV_HS_FIX_THROTTLED;
    if (min_distance_milli > 0 && last_fix_ms > 0 &&
        moved_milli < min_distance_milli)
        return YEV_HS_FIX_TOO_CLOSE;
    return YEV_HS_FIX_ACCEPT;
}
static inline int yev_hs_location_provider_status(int status) {
    if (status == 2) return YEV_AD_OK;
    if (status == 1) return YEV_AD_NOT_READY;
    if (status == 0) return YEV_AD_UNAVAILABLE;
    return YEV_AD_ERROR;
}
static inline int yev_hs_audio_config_outcome(
        int rate, int channels, int bits, int buffer_frames,
        int min_buffer_frames) {
    if (!(rate == 8000 || rate == 11025 || rate == 16000 ||
          rate == 22050 || rate == 32000 || rate == 44100 ||
          rate == 48000)) return YEV_AD_INVALID;
    if (channels < 1 || channels > 2) return YEV_AD_INVALID;
    if (bits != 8 && bits != 16 && bits != 32)
        return YEV_AD_INVALID;
    if (buffer_frames < min_buffer_frames ||
        min_buffer_frames <= 0) return YEV_AD_INVALID;
    return YEV_AD_OK;
}
enum {
    YEV_HS_PLAY_CONTINUE = 0, YEV_HS_PLAY_PAUSE = 1,
    YEV_HS_PLAY_DUCK = 2, YEV_HS_PLAY_RESUME = 3,
    YEV_HS_PLAY_STOP = 4
};
static inline int yev_hs_playback_focus_action(int focus_event,
                                               int duckable,
                                               int was_playing) {
    switch (focus_event) {
    case 1: return was_playing ? YEV_HS_PLAY_RESUME
                               : YEV_HS_PLAY_CONTINUE;
    case 2: return YEV_HS_PLAY_STOP;
    case 3: return YEV_HS_PLAY_PAUSE;
    case 4: return duckable ? YEV_HS_PLAY_DUCK
                            : YEV_HS_PLAY_PAUSE;
    default: return YEV_HS_PLAY_PAUSE;
    }
}
static inline int yev_hs_biometric_config_outcome(
        int strength, int required_strength, int crypto_bound,
        int sensitive, int negative_button,
        int device_credential) {
    if (negative_button && device_credential)
        return YEV_AD_INVALID;
    if (strength <= 0 || strength < required_strength)
        return YEV_AD_NOT_READY;
    if (!yev_biometric_binding_ok(strength, crypto_bound,
                                  sensitive))
        return YEV_AD_DENIED;
    return YEV_AD_OK;
}
static inline int yev_hs_bt_scan_may_start(
        int adapter_on, int perm_state, int scans_in_window,
        int window_ms, int requested_duration_ms) {
    if (!adapter_on) return YEV_AD_UNAVAILABLE;
    if (perm_state != YEV_PERM_GRANTED) return YEV_AD_DENIED;
    if (requested_duration_ms <= 0 ||
        requested_duration_ms > 30000) return YEV_AD_INVALID;
    if (scans_in_window >= 5 && window_ms < 30000)
        return YEV_AD_BUSY;
    return YEV_AD_OK;
}
static inline int yev_hs_bt_mtu_clamp(int requested) {
    if (requested < 23) return 23;
    if (requested > 517) return 517;
    return requested;
}
static inline int yev_hs_bt_gatt_may(int connected,
                                     int properties, int op) {
    if (!connected) return YEV_AD_NOT_READY;
    if (op != 2 && op != 4 && op != 8 && op != 16 && op != 32)
        return YEV_AD_INVALID;
    if ((properties & op) == 0) return YEV_AD_DENIED;
    return YEV_AD_OK;
}
static inline int yev_hs_bt_scan_failure(int error_code) {
    if (error_code == 1 || error_code == 5 || error_code == 6)
        return YEV_AD_BUSY;
    if (error_code == 4) return YEV_AD_UNAVAILABLE;
    return YEV_AD_ERROR;
}
static inline int yev_hs_bt_gatt_status(int status) {
    if (status == 0) return YEV_AD_OK;
    if (status == 8) return YEV_AD_TIMEOUT;
    if (status == 19 || status == 22) return YEV_AD_CANCELLED;
    return YEV_AD_ERROR;
}
static inline int yev_hs_nfc_may_start(int adapter_on,
                                       int in_foreground,
                                       int reader_mode) {
    if (!adapter_on) return YEV_AD_UNAVAILABLE;
    if (reader_mode && !in_foreground) return YEV_AD_DENIED;
    return YEV_AD_OK;
}
static inline int yev_hs_nfc_tag_decision(int tag_present,
                                          int write,
                                          int writable,
                                          int capacity_bytes,
                                          int payload_bytes) {
    if (!tag_present) return YEV_AD_NOT_READY;
    if (payload_bytes < 0) return YEV_AD_INVALID;
    if (write) {
        if (!writable) return YEV_AD_DENIED;
        if (capacity_bytes <= 0 ||
            payload_bytes > capacity_bytes)
            return YEV_AD_INVALID;
    }
    return YEV_AD_OK;
}
static inline int yev_hs_nfc_error(int family) {
    if (family == 1) return YEV_HS_INTERRUPTED_OUT;
    if (family == 3 || family == 5) return YEV_AD_INVALID;
    if (family == 4) return YEV_AD_DENIED;
    return YEV_AD_ERROR;
}
static inline int yev_hs_outcome_category(int outcome) {
    switch (outcome) {
    case YEV_AD_OK: return YEV_HS_CAT_NONE;
    case YEV_AD_CANCELLED: return YEV_HS_CAT_USER;
    case YEV_AD_DENIED: return YEV_HS_CAT_PERMISSION;
    case YEV_AD_UNAVAILABLE:
    case YEV_HS_INTERRUPTED_OUT: return YEV_HS_CAT_HARDWARE;
    case YEV_AD_INVALID: return YEV_HS_CAT_CONFIG;
    case YEV_AD_BUSY:
    case YEV_AD_TIMEOUT:
    case YEV_AD_NOT_READY:
    case YEV_HS_STALE_CALLBACK:
    case YEV_HS_CONFLICT: return YEV_HS_CAT_TRANSIENT;
    case YEV_AD_LOCKED_OUT: return YEV_HS_CAT_SECURITY;
    default: return YEV_HS_CAT_FATAL;
    }
}
static inline int yev_hs_error_retryable(int category,
                                         int outcome) {
    if (category == YEV_HS_CAT_TRANSIENT) return 1;
    if (category == YEV_HS_CAT_HARDWARE &&
        outcome == YEV_HS_INTERRUPTED_OUT) return 1;
    if (category == YEV_HS_CAT_OS_SERVICE) return 1;
    return 0;
}


/* ---- closure49-d: touch / sensor / frame-pacing policy ---- */
/* Pure decisions the bridge applies to platform facts, host-
 * tested in android/tests/test_android_logic.c. */

/* Android AMOTION_EVENT_ACTION_* masked values. */
enum {
    YEV_AMOTION_DOWN = 0,
    YEV_AMOTION_UP = 1,
    YEV_AMOTION_MOVE = 2,
    YEV_AMOTION_CANCEL = 3,
    YEV_AMOTION_POINTER_DOWN = 5,
    YEV_AMOTION_POINTER_UP = 6
};
/* What the bridge forwards to YEV (yev_android_touch action
 * 0/1/2 = down/up/move), or ignore. */
enum {
    YEV_TOUCH_ACT_IGNORE = 0,
    YEV_TOUCH_ACT_BEGIN = 1,
    YEV_TOUCH_ACT_MOVE = 2,
    YEV_TOUCH_ACT_END = 3
};

/* Single-active-pointer policy (closure49-d). The old bridge
 * always read pointer index 0 and ignored POINTER_UP, so a
 * second finger lifting (or the first lifting while a second
 * remained) made the reported position jump to the other
 * finger mid-gesture: scroll/slider jumps and taps landing
 * where no finger released. Now the first pointer owns the
 * gesture until it lifts; other pointers are ignored, and
 * the gesture ends when the owner lifts even if other
 * fingers remain down. *out_active is the owner after the
 * event (-1 = none). pointer_id is the changing pointer for
 * DOWN/UP/POINTER_*; MOVE carries every pointer, so the
 * bridge looks the owner up by id and ignores the event if
 * the owner is absent. */
static inline int yev_touch_decide(int android_action,
                                   int pointer_id,
                                   int active_pointer_id,
                                   int* out_active) {
    *out_active = active_pointer_id;
    switch (android_action) {
    case YEV_AMOTION_DOWN:
        if (active_pointer_id >= 0) return YEV_TOUCH_ACT_IGNORE;
        *out_active = pointer_id;
        return YEV_TOUCH_ACT_BEGIN;
    case YEV_AMOTION_POINTER_DOWN:
        return YEV_TOUCH_ACT_IGNORE;
    case YEV_AMOTION_MOVE:
        return active_pointer_id >= 0 ? YEV_TOUCH_ACT_MOVE
                                      : YEV_TOUCH_ACT_IGNORE;
    case YEV_AMOTION_POINTER_UP:
        if (pointer_id != active_pointer_id) {
            return YEV_TOUCH_ACT_IGNORE;
        }
        *out_active = -1;
        return YEV_TOUCH_ACT_END;
    case YEV_AMOTION_UP:
        if (active_pointer_id < 0) return YEV_TOUCH_ACT_IGNORE;
        *out_active = -1;
        return YEV_TOUCH_ACT_END;
    case YEV_AMOTION_CANCEL:
        /* Always end: clears any pressed state in YEV even
         * if the owner tracking already ended the gesture. */
        *out_active = -1;
        return YEV_TOUCH_ACT_END;
    default:
        return YEV_TOUCH_ACT_IGNORE;
    }
}

/* Sensor float -> milli-units (closure49-d). Some sensors
 * report NaN/Inf (uninitialised fusion, absent axis); the
 * old (int64_t)(x * 1000.0f) cast of NaN/Inf is undefined
 * behaviour in C and on AArch64 produced INT64_MIN, which
 * YEV then treated as a real reading. Non-finite becomes 0
 * (no reading), finite values clamp far outside any real
 * sensor range so the cast can never overflow. */
static inline int64_t yev_sensor_milli(float value) {
    double v = (double)value;
    if (v != v) return 0; /* NaN */
    if (v > 4.0e12) v = 4.0e12;
    if (v < -4.0e12) v = -4.0e12;
    return (int64_t)(v * 1000.0 + (v >= 0 ? 0.5 : -0.5));
}

/* Sensor rate-limit gate (closure56-d). ASensorEvent
 * timestamps are monotonic-since-boot nanoseconds, but
 * a sensor hub reset / clock epoch change can move
 * them backwards; the bridge's old inline check
 * (now - last < 150 ms) then dropped every event until
 * the new epoch caught up with the old timestamp --
 * sensors silently dead for up to the device uptime.
 * A backwards timestamp is a new epoch: accept it and
 * rebase. last == 0 means no accepted event yet. */
static inline int yev_sensor_rate_ok(int64_t last_ns,
                                     int64_t now_ns) {
    if (last_ns == 0) return 1;
    if (now_ns < last_ns) return 1;
    return now_ns - last_ns >= 150000000LL;
}

/* Bridge-thread poll timeout (closure49-d, backlog
 * closure50-d). Dirty with a window renders on the next
 * loop pass, so polling first only added up to 250 ms to a
 * resize/letterbox redraw that render_locked itself
 * re-dirtied. But a blocked render (unwritable buffer
 * format, unusable frame) must retry on the slow
 * heartbeat, not spin lock/post/setGeometry. A capped
 * input drain that left events queued (input_backlog)
 * also polls immediately, so the remainder is consumed on
 * the next pass even if the looper does not re-signal. */
static inline int yev_poll_timeout_ms(int dirty, int has_window,
                                      int render_blocked,
                                      int input_backlog) {
    if (input_backlog) return 0;
    if (dirty && has_window && !render_blocked) return 0;
    return 250;
}

/* ---- closure50-d: bounded drains / sensor lifecycle ---- */
/* The input drain and the sensor callback used to loop
 * until their queues were empty. Under an input flood
 * (key repeat, a stuck digitiser, synthetic events) the
 * bridge thread never returned to rendering or to its
 * running check: frozen frame, dead buttons, and
 * on_destroy's join of the bridge thread blocked the main
 * thread into an ANR. Each drain now takes a bounded
 * batch; leftovers stay queued for the next loop pass /
 * callback, interleaved with rendering. */
enum {
    YEV_INPUT_DRAIN_BUDGET = 64,
    YEV_SENSOR_DRAIN_BUDGET = 32
};

/* Sensor start/stop ownership (closure50-d). Refresh was
 * deferred to the bridge thread in closure49-d, but
 * on_pause/on_stop/on_destroy still called stop_sensors()
 * on the main thread, which pthread_joins the sensor
 * thread: the main thread blocked behind a sensor
 * callback waiting on the bridge mutex (ANR), and a
 * bridge-thread refresh racing a main-thread pause could
 * pthread_join the same sensor thread twice (undefined
 * behaviour). Now the main thread only requests a stop;
 * the bridge thread performs every join/start, so the
 * sensor thread has exactly one owner. A refresh request
 * subsumes a pending stop (refresh stops then restarts
 * as needed, and its foreground gate stops sensors when
 * a resume-then-pause raced), so refresh wins. */
enum {
    YEV_SENSOR_ACT_NONE = 0,
    YEV_SENSOR_ACT_REFRESH = 1,
    YEV_SENSOR_ACT_STOP = 2
};
static inline int yev_sensor_lifecycle_decide(
        int refresh_pending, int stop_pending) {
    if (refresh_pending) return YEV_SENSOR_ACT_REFRESH;
    if (stop_pending) return YEV_SENSOR_ACT_STOP;
    return YEV_SENSOR_ACT_NONE;
}

/* ---- closure38-a: frame / density / safe-area geometry ---- */
/* Pure geometry shared by the bridge and the host test.
 * The bridge supplies window/buffer facts; this section
 * decides the capped frame size, dp conversions and the
 * aspect-preserving blit rectangle, so the clipping math
 * for real panels is verified on the host. */

/* Cap the YEV frame so a high-resolution panel cannot
 * force an unbounded pixel list; the blit upscales
 * (bilinear) to the real window. Layout in YEV still
 * uses the true dp size, and yev_android_frame renders
 * at the frame's effective density, so the cap costs
 * sharpness, never field of view: both axes scale by
 * the same factor.
 *
 * The pixel budget is also the frame-time budget. The
 * old 720x1280 budget with crude 3/4 steps rendered a
 * 1080x2400 panel at only 607x1350 (56% linear). After
 * the studio renderer was sped up (background bands by
 * native resize-append instead of a per-pixel fill loop,
 * card borders as a ring instead of a second full fill,
 * cached label measurement), the same screens measure
 * on the host at ~7ms (607x1350), ~11ms (810x1800) and
 * ~18ms (1080x2400) per frame, versus ~12-16ms at
 * 607x1350 before. The budget is therefore raised to
 * 1080x1920 pixels with exact proportional scaling:
 * 1080x2400 -> 965x2146 (89% linear, ~2.5x the pixels
 * of the old frame at about the old frame time, and
 * the bridge blit becomes a near-copy instead of a
 * 1.78x bilinear upscale), 1440x3120 -> 978x2119, and
 * a 720x1600 panel now renders at full resolution.
 * Examples are host-tested in test_android_logic.c. */
enum {
    YEV_FRAME_MAX_DIM = 2560,
    YEV_FRAME_MAX_PIXELS = 1080 * 1920
};
static inline int64_t yev_isqrt64(int64_t n) {
    int64_t r = 0;
    int64_t bit = (int64_t)1 << 62;
    while (bit > n) bit >>= 2;
    while (bit != 0) {
        if (n >= r + bit) {
            n -= r + bit;
            r = (r >> 1) + bit;
        } else {
            r >>= 1;
        }
        bit >>= 2;
    }
    return r;
}
static inline void yev_frame_size(int win_w, int win_h,
                                  int* out_w, int* out_h) {
    int64_t w = win_w;
    int64_t h = win_h;
    if (w <= 0 || h <= 0) {
        *out_w = 1;
        *out_h = 1;
        return;
    }
    if (w * h > YEV_FRAME_MAX_PIXELS) {
        /* Exact proportional scale to the pixel budget:
         * w' = sqrt(w * budget / h), h' likewise, so
         * w' * h' <= budget and the aspect is preserved
         * within rounding. */
        int64_t nw = yev_isqrt64(
            w * YEV_FRAME_MAX_PIXELS / h);
        int64_t nh = yev_isqrt64(
            h * YEV_FRAME_MAX_PIXELS / w);
        w = nw > 0 ? nw : 1;
        h = nh > 0 ? nh : 1;
    }
    if (w > YEV_FRAME_MAX_DIM || h > YEV_FRAME_MAX_DIM) {
        if (w >= h) {
            h = h * YEV_FRAME_MAX_DIM / w;
            w = YEV_FRAME_MAX_DIM;
        } else {
            w = w * YEV_FRAME_MAX_DIM / h;
            h = YEV_FRAME_MAX_DIM;
        }
    }
    *out_w = w > 0 ? (int)w : 1;
    *out_h = h > 0 ? (int)h : 1;
}

/* AConfiguration_getDensity() densityDpi -> density_milli.
 * Guard the range: ACONFIGURATION_DENSITY_ANY (0xFFFE) and
 * _NONE (0) are not physical densities; feeding 65534 dpi
 * through would shrink the layout to a few dp and crop
 * almost everything. Real buckets are 120..640 dpi; the
 * accepted window leaves room for non-bucket OEM values. */
static inline int yev_density_milli_from_dpi(int dpi) {
    if (dpi < 72 || dpi > 960) return 1000;
    return (dpi * 1000 + 80) / 160;
}

/* px -> dp, rounded to nearest (symmetric for negatives),
 * matching mui_px_to_dp and the Java shim's Math.round.
 * Truncation (the old bridge code) biased every touch and
 * the layout size down by up to 1 dp. */
static inline int yev_px_to_dp(int px, int density_milli) {
    if (density_milli <= 0) density_milli = 1000;
    /* closure67-d: the quotient was cast to int
     * unclamped (the closure66-d letterbox class,
     * still present here): px_to_dp(INT_MAX, 1)
     * wrapped to -1000 and px_to_dp(INT_MIN, 1) to 0
     * on the host. Compute and clamp in int64;
     * results are unchanged for every real density. */
    int64_t dp;
    if (px >= 0) {
        dp = ((int64_t)px * 1000 + density_milli / 2) /
             density_milli;
    } else {
        /* closure56-d: -px was computed in int first,
         * so px == INT_MIN overflowed (UB) before the
         * cast; the negation of the quotient also
         * stays in int64. */
        dp = -(((-(int64_t)px) * 1000 +
                density_milli / 2) / density_milli);
    }
    if (dp > 2147483647LL) return 2147483647;
    if (dp < -2147483647LL - 1) return -2147483647 - 1;
    return (int)dp;
}

/* Effective render density (milli) for a capped frame:
 * the smaller of the width/height densities, so the dp
 * layout fits inside the canvas on BOTH axes. Using the
 * width alone (the old yev_android_frame) cropped the
 * bottom by a pixel or two whenever the truncated dp
 * aspect differed from the frame aspect; the min leaves
 * at most a background-coloured strip instead. */
static inline int yev_effective_density_milli(int frame_w,
                                              int frame_h,
                                              int w_dp,
                                              int h_dp) {
    if (w_dp <= 0 || h_dp <= 0) return 1000;
    /* closure66-d: same cast-before-clamp as the
     * letterbox: an extreme frame/dp ratio truncated
     * the density to a small or negative int and the
     * min() then picked the truncated value. */
    int64_t by_w = ((int64_t)frame_w * 1000 + w_dp / 2) / w_dp;
    int64_t by_h = ((int64_t)frame_h * 1000 + h_dp / 2) / h_dp;
    int64_t eff = by_w < by_h ? by_w : by_h;
    if (eff <= 0) return 1;
    return eff > 2147483647LL ? 2147483647 : (int)eff;
}

/* Aspect-preserving destination rectangle for blitting a
 * fw x fh frame into a bw x bh window buffer (letterbox).
 * Normally frame and buffer share the window aspect and
 * this is the full buffer; after a resize/rotation race
 * (frame generated for the old size, buffer already the
 * new size) it prevents one stretched/distorted frame.
 * The caller fills the bars outside the rectangle. */
static inline void yev_letterbox_rect(int fw, int fh,
                                      int bw, int bh,
                                      int* out_x, int* out_y,
                                      int* out_w, int* out_h) {
    if (fw <= 0 || fh <= 0 || bw <= 0 || bh <= 0) {
        *out_x = 0;
        *out_y = 0;
        *out_w = bw > 0 ? bw : 0;
        *out_h = bh > 0 ? bh : 0;
        return;
    }
    /* closure66-d: the int64 quotient was cast to
     * int before the bh comparison, so an extreme
     * aspect ratio truncated to a small/negative dh
     * and the rect came out wrong instead of
     * letterboxed. Compare and clamp in int64. */
    int dw = bw;
    int64_t dh64 = (int64_t)bw * fh / fw;
    int dh;
    if (dh64 > bh) {
        dh = bh;
        int64_t dw64 = (int64_t)bh * fw / fh;
        dw = dw64 > bw ? bw : (int)dw64;
    } else {
        dh = (int)dh64;
    }
    if (dw < 1) dw = 1;
    if (dh < 1) dh = 1;
    *out_x = (bw - dw) / 2;
    *out_y = (bh - dh) / 2;
    *out_w = dw;
    *out_h = dh;
}

/* ANativeWindow_Buffer formats the blit can write safely
 * (android/native_window.h WINDOW_FORMAT_* values; BGRA
 * is HAL_PIXEL_FORMAT_BGRA_8888, seen on some devices).
 * Anything else (RGB_888, RGBA_4444, ...) must not be
 * written as if it were 32-bit RGBA: that overflows the
 * buffer or scrambles channels. The bridge re-requests
 * RGBA_8888 geometry and skips the write instead. */
enum {
    YEV_WINDOW_FORMAT_RGBA_8888 = 1,
    YEV_WINDOW_FORMAT_RGBX_8888 = 2,
    YEV_WINDOW_FORMAT_RGB_565 = 4,
    YEV_WINDOW_FORMAT_BGRA_8888 = 5
};
static inline int yev_window_format_writable(int format) {
    return format == YEV_WINDOW_FORMAT_RGBA_8888 ||
           format == YEV_WINDOW_FORMAT_RGBX_8888 ||
           format == YEV_WINDOW_FORMAT_RGB_565 ||
           format == YEV_WINDOW_FORMAT_BGRA_8888;
}
/* Bytes per pixel for a writable format, else 0. */
static inline int yev_window_format_bpp(int format) {
    if (format == YEV_WINDOW_FORMAT_RGB_565) return 2;
    if (yev_window_format_writable(format)) return 4;
    return 0;
}


/* ---- crash self-report (closure43 addition) ----
 * The user cannot read logcat, so the bridge records a fatal
 * signal + the last startup breadcrumb stage into
 * <internal>/yev_crash.txt; on the next launch the YEV app
 * reads that file and shows the reason on screen (Arabic)
 * with a dismiss button, so the user can screenshot it.
 * Record format (one line):
 *   YEVCrash1 signal=<n> stage=<n>[ msg=<text>]
 * signal 0 = runtime die/panic or Java exception (msg set).
 * Stage codes are shown to the user, so they are stable. */
enum {
    YEV_STAGE_ENTERED = 0,     /* ANativeActivity_onCreate */
    YEV_STAGE_GC_REGISTER = 1, /* GC thread registration */
    YEV_STAGE_CREATE_APP = 2,  /* yev_android_create call */
    YEV_STAGE_APP_CREATED = 3, /* create returned */
    YEV_STAGE_WINDOW = 4,      /* native window created */
    YEV_STAGE_FIRST_FRAME = 5, /* rendering first frame */
    YEV_STAGE_RUNNING = 6,     /* idle / frame posted */
    YEV_STAGE_INPUT = 7,       /* handling touch/key */
    YEV_STAGE_PAUSE = 8,       /* pause/stop lifecycle */
    YEV_STAGE_DESTROY = 9,     /* destroy lifecycle */
    YEV_STAGE_RENDER = 10,     /* rendering a later frame */
    YEV_STAGE_LIFECYCLE = 11,  /* other lifecycle event */
    YEV_STAGE_JAVA = 12        /* Java shim exception */
};

/* Format the signal record into buf (no NUL needed by the
 * caller; one is written when it fits). Hand-rolled integer
 * formatting with no libc calls beyond none at all, so the
 * bridge signal handler can use it: only async-signal-safe
 * operations (write/lseek/ftruncate/fsync/open) happen
 * around it. Returns the record length, or 0 if cap is too
 * small for the fixed part. */
static inline int yev_crash_format(char* buf, int cap,
                                   int signal_no, int stage) {
    static const char head[] = "YEVCrash1 signal=";
    static const char mid[] = " stage=";
    int n = 0;
    int i;
    for (i = 0; head[i] != '\0'; i++) {
        if (n >= cap) return 0;
        buf[n++] = head[i];
    }
    {
        char digits[12];
        int d = 0;
        int v = signal_no < 0 ? 0 : signal_no;
        if (v == 0) digits[d++] = '0';
        while (v > 0) {
            digits[d++] = (char)('0' + v % 10);
            v /= 10;
        }
        while (d > 0) {
            if (n >= cap) return 0;
            buf[n++] = digits[--d];
        }
    }
    for (i = 0; mid[i] != '\0'; i++) {
        if (n >= cap) return 0;
        buf[n++] = mid[i];
    }
    {
        char digits[12];
        int d = 0;
        int v = stage < 0 ? 0 : stage;
        if (v == 0) digits[d++] = '0';
        while (v > 0) {
            digits[d++] = (char)('0' + v % 10);
            v /= 10;
        }
        while (d > 0) {
            if (n >= cap) return 0;
            buf[n++] = digits[--d];
        }
    }
    if (n >= cap) return 0;
    buf[n++] = '\n';
    if (n < cap) buf[n] = '\0';
    return n;
}


/* ---- JNI modified UTF-8 <-> standard UTF-8 (closure57-d) ----
 * GetStringUTFChars/NewStringUTF speak JNI *modified* UTF-8,
 * not the standard UTF-8 YEV strings hold: U+0000 is C0 80
 * and a supplementary character (emoji) is two 3-byte CESU-8
 * surrogate encodings (ED A0 BD ED B8 80 for U+1F600), where
 * standard UTF-8 is F0 9F 98 80. The bridge passed both
 * directions through untranscoded, so shared/imported/set-text
 * emoji entered YEV as surrogate bytes its strict UTF-8
 * decoders reject, and YEV emoji/NUL left through
 * NewStringUTF truncated at the NUL or as bytes the modified
 * decoder is not required to accept. BMP text (Arabic) is
 * identical in both encodings, which is why this hid.
 * Pure and host-tested; the bridge only mallocs. */

/* Decode one code point from standard UTF-8 at in[0..len).
 * Also accepts the two modified forms (C0 80 = U+0000, a
 * CESU-8 surrogate pair) so legacy stored text still reads.
 * Invalid input yields U+FFFD consuming one byte. Returns
 * bytes consumed (>= 1 when len > 0). */
static inline int yev_utf8_decode(const unsigned char* in,
                                  int64_t len,
                                  uint32_t* out_cp) {
    unsigned char c;
    if (len <= 0) { *out_cp = 0xFFFD; return 0; }
    c = in[0];
    if (c < 0x80) { *out_cp = c; return 1; }
    if (c == 0xC0 && len >= 2 && in[1] == 0x80) {
        *out_cp = 0; return 2;
    }
    if ((c & 0xE0) == 0xC0 && len >= 2
            && (in[1] & 0xC0) == 0x80) {
        uint32_t cp = ((uint32_t)(c & 0x1F) << 6)
                    | (uint32_t)(in[1] & 0x3F);
        if (cp >= 0x80) { *out_cp = cp; return 2; }
    }
    if ((c & 0xF0) == 0xE0 && len >= 3
            && (in[1] & 0xC0) == 0x80
            && (in[2] & 0xC0) == 0x80) {
        uint32_t cp = ((uint32_t)(c & 0x0F) << 12)
                    | ((uint32_t)(in[1] & 0x3F) << 6)
                    | (uint32_t)(in[2] & 0x3F);
        if (cp >= 0x800 && cp < 0xD800) {
            *out_cp = cp; return 3;
        }
        if (cp >= 0xE000 && cp <= 0xFFFF) {
            *out_cp = cp; return 3;
        }
        if (cp >= 0xD800 && cp <= 0xDBFF && len >= 6
                && in[3] == 0xED
                && (in[4] & 0xF0) == 0xB0
                && (in[5] & 0xC0) == 0x80) {
            uint32_t lo = ((uint32_t)(in[3] & 0x0F) << 12)
                        | ((uint32_t)(in[4] & 0x3F) << 6)
                        | (uint32_t)(in[5] & 0x3F);
            if (lo >= 0xDC00 && lo <= 0xDFFF) {
                *out_cp = 0x10000
                    + ((cp - 0xD800) << 10)
                    + (lo - 0xDC00);
                return 6;
            }
        }
        /* Lone surrogate: replacement, consume its 3 bytes. */
        if (cp >= 0xD800 && cp <= 0xDFFF) {
            *out_cp = 0xFFFD; return 3;
        }
    }
    if ((c & 0xF8) == 0xF0 && len >= 4
            && (in[1] & 0xC0) == 0x80
            && (in[2] & 0xC0) == 0x80
            && (in[3] & 0xC0) == 0x80) {
        uint32_t cp = ((uint32_t)(c & 0x07) << 18)
                    | ((uint32_t)(in[1] & 0x3F) << 12)
                    | ((uint32_t)(in[2] & 0x3F) << 6)
                    | (uint32_t)(in[3] & 0x3F);
        if (cp >= 0x10000 && cp <= 0x10FFFF) {
            *out_cp = cp; return 4;
        }
    }
    *out_cp = 0xFFFD;
    return 1;
}

/* Standard UTF-8 -> JNI modified UTF-8. With out == NULL
 * returns the byte count needed; otherwise writes at most
 * cap bytes and returns the count, or -1 if cap is short
 * (nothing is promised about partial output then). The
 * result contains no NUL byte, so the caller can
 * NUL-terminate it for NewStringUTF. */
static inline int64_t yev_utf8_to_modified_utf8(
        const char* in, int64_t len, char* out, int64_t cap) {
    int64_t i = 0, n = 0;
    while (i < len) {
        uint32_t cp;
        int used = yev_utf8_decode(
            (const unsigned char*)in + i, len - i, &cp);
        unsigned char enc[6];
        int enc_len;
        if (cp == 0) {
            enc[0] = 0xC0; enc[1] = 0x80; enc_len = 2;
        } else if (cp < 0x80) {
            enc[0] = (unsigned char)cp; enc_len = 1;
        } else if (cp < 0x800) {
            enc[0] = (unsigned char)(0xC0 | (cp >> 6));
            enc[1] = (unsigned char)(0x80 | (cp & 0x3F));
            enc_len = 2;
        } else if (cp < 0x10000) {
            enc[0] = (unsigned char)(0xE0 | (cp >> 12));
            enc[1] = (unsigned char)(
                0x80 | ((cp >> 6) & 0x3F));
            enc[2] = (unsigned char)(0x80 | (cp & 0x3F));
            enc_len = 3;
        } else {
            uint32_t hi = 0xD800 + ((cp - 0x10000) >> 10);
            uint32_t lo = 0xDC00 + ((cp - 0x10000) & 0x3FF);
            enc[0] = (unsigned char)(0xE0 | (hi >> 12));
            enc[1] = (unsigned char)(
                0x80 | ((hi >> 6) & 0x3F));
            enc[2] = (unsigned char)(0x80 | (hi & 0x3F));
            enc[3] = (unsigned char)(0xE0 | (lo >> 12));
            enc[4] = (unsigned char)(
                0x80 | ((lo >> 6) & 0x3F));
            enc[5] = (unsigned char)(0x80 | (lo & 0x3F));
            enc_len = 6;
        }
        if (out) {
            if (n + enc_len > cap) return -1;
            memcpy(out + n, enc, (size_t)enc_len);
        }
        n += enc_len;
        i += used;
    }
    return n;
}

/* JNI modified UTF-8 -> standard UTF-8, in place (output
 * never grows: a surrogate pair shrinks 6 -> 4, C0 80
 * shrinks 2 -> 1, a lone surrogate becomes U+FFFD at the
 * same 3 bytes; a truly invalid byte, which ART never
 * produces, becomes '?' at the same 1 byte). Returns the
 * new length; the result may contain NUL bytes, so callers
 * must use the length, not strlen. */
static inline int64_t yev_modified_utf8_to_utf8_inplace(
        char* buf, int64_t len) {
    int64_t i = 0, n = 0;
    while (i < len) {
        uint32_t cp;
        int used = yev_utf8_decode(
            (const unsigned char*)buf + i, len - i, &cp);
        unsigned char enc[4];
        int enc_len;
        if (cp == 0xFFFD && used == 1
                && (unsigned char)buf[i] >= 0x80) {
            enc[0] = '?'; enc_len = 1;
        } else if (cp < 0x80) {
            enc[0] = (unsigned char)cp; enc_len = 1;
        } else if (cp < 0x800) {
            enc[0] = (unsigned char)(0xC0 | (cp >> 6));
            enc[1] = (unsigned char)(0x80 | (cp & 0x3F));
            enc_len = 2;
        } else if (cp < 0x10000) {
            enc[0] = (unsigned char)(0xE0 | (cp >> 12));
            enc[1] = (unsigned char)(
                0x80 | ((cp >> 6) & 0x3F));
            enc[2] = (unsigned char)(0x80 | (cp & 0x3F));
            enc_len = 3;
        } else {
            enc[0] = (unsigned char)(0xF0 | (cp >> 18));
            enc[1] = (unsigned char)(
                0x80 | ((cp >> 12) & 0x3F));
            enc[2] = (unsigned char)(
                0x80 | ((cp >> 6) & 0x3F));
            enc[3] = (unsigned char)(0x80 | (cp & 0x3F));
            enc_len = 4;
        }
        memcpy(buf + n, enc, (size_t)enc_len);
        n += enc_len;
        i += used;
    }
    return n;
}

#endif /* YEV_ANDROID_LOGIC_H */
