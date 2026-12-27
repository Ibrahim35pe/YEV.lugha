/* YEV Android platform adapter (embedder).
 *
 * This is toolchain-internal platform glue, the same role the
 * Flutter engine shell plays for Dart: the app developer writes
 * only YEV (android/app/yev_tasks.yev); this file adapts the
 * Android NativeActivity lifecycle, input queue, native window,
 * runtime-permission prompt, notifications and haptics to the
 * narrow yev_android_* contract documented in
 * docs/deepen10-android.md. No Kotlin/Java is required from the
 * app developer (mobile spec section 3.1), and platform
 * differences are not hidden: permission outcomes, lifecycle
 * events and deep links are explicit inputs to YEV code.
 *
 * Threading: ANativeActivityCallbacks arrive on the main thread.
 * A dedicated thread owns the ALooper + input queue and renders.
 * All YEV calls are serialised by one mutex, so YEV app code
 * never runs concurrently with itself.
 *
 * Wave 11 adds the accessibility/hardware adapter layer
 * (docs/deepen11-android.md): TalkBack virtual hierarchy via
 * the toolchain Java shim (android/java/.../YevActivity.java,
 * required because AccessibilityNodeProvider, onNewIntent and
 * onActivityResult cannot be subclassed/received from native
 * code), OS font-scale/safe-area/contrast/reduced-motion
 * inputs, notification channels/categories/actions/tap
 * intents, warm deep links, NDK sensors (ASensorManager),
 * Android Keystore secure storage, system file/share
 * pickers, and haptic patterns honoring user settings.
 * Pure mapping/policy logic lives in yev_android_logic.h and
 * is host-tested; this file supplies the platform facts.
 *
 * Wave 12 adds the camera/location/audio/biometric adapter
 * decision layer, hot-reload and GPU decision layers
 * (docs/deepen12-android.md): this file probes adapter/GPU
 * capability facts (hasSystemFeature, permission state, GLES
 * version) and hands them to YEV; it starts no camera, mic,
 * location or biometric session, and the app declares none
 * of those permissions. There is no reload transport in a
 * release build (YEV_HOT_RELOAD_DEV gate, default off).
 */
#include <android/configuration.h>
#include <android/input.h>
#include <android/log.h>
#include <android/looper.h>
#include <android/native_activity.h>
#include <android/native_window.h>
#include <android/sensor.h>
#include <jni.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "yev_android_logic.h"

#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, "YEV", __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, "YEV", __VA_ARGS__)

/* YEV runtime / app entry points (mangled names, ABI 0).
 * String and List layout: { void* ptr; int64 len; int64 cap; },
 * elements are 8-byte slots. A YEV struct value is a pointer to
 * its fields; the adapter treats the app handle as opaque. */
typedef struct {
    void* ptr;
    int64_t len;
    int64_t cap;
} YevSeq;

extern YevSeq* yev_rt_string_from(const char* bytes, int64_t len);
extern void* _YEVyev__android__create(YevSeq* state_path, int64_t w_dp,
                                      int64_t h_dp, int64_t density_milli,
                                      int64_t rtl, int64_t system_dark);
extern int64_t _YEVyev__android__resize(void* app, int64_t w_dp, int64_t h_dp,
                                        int64_t density_milli);
extern int64_t _YEVyev__android__lifecycle(void* app, int64_t event);
extern int64_t _YEVyev__android__touch(void* app, int64_t action, int64_t x_dp,
                                       int64_t y_dp);
extern int64_t _YEVyev__android__key(void* app, int64_t code);
extern int64_t _YEVyev__android__text(void* app, YevSeq* text);
extern int64_t _YEVyev__android__permission__result(void* app, int64_t granted);
extern int64_t _YEVyev__android__deep__link(void* app, YevSeq* uri);
extern YevSeq* _YEVyev__android__frame(void* app, int64_t w_px, int64_t h_px);
extern int64_t _YEVyev__android__state__info(void* app);
/* Wave 11 contract (docs/deepen11-android.md). */
extern int64_t _YEVyev__android__os__settings(
    void* app, int64_t font_milli, int64_t safe_l, int64_t safe_t,
    int64_t safe_r, int64_t safe_b, int64_t os_bits);
extern int64_t _YEVyev__android__permission__state(void* app,
                                                   int64_t code);
extern YevSeq* _YEVyev__android__a11y__tree(void* app);
extern int64_t _YEVyev__android__a11y__action(void* app,
                                              int64_t index,
                                              int64_t action);
extern int64_t _YEVyev__android__a11y__set__text(void* app,
                                                 int64_t index,
                                                 YevSeq* text);
extern YevSeq* _YEVyev__android__poll__announcement(void* app);
extern int64_t _YEVyev__android__haptic__pattern(void* app);
extern YevSeq* _YEVyev__android__share__text(void* app);
extern int64_t _YEVyev__android__file__result(void* app, int64_t op,
                                              int64_t outcome,
                                              YevSeq* text);
extern int64_t _YEVyev__android__shared__text(void* app,
                                              YevSeq* text);
extern YevSeq* _YEVyev__android__secure__payload(void* app);
extern int64_t _YEVyev__android__secure__restore(void* app,
                                                 YevSeq* payload);
extern int64_t _YEVyev__android__secure__result(void* app,
                                                int64_t op,
                                                int64_t outcome);
extern int64_t _YEVyev__android__sensors__wanted(void* app);
extern int64_t _YEVyev__android__sensor__capabilities(void* app,
                                                      int64_t mask);
extern int64_t _YEVyev__android__sensor__status(void* app,
                                                int64_t type,
                                                int64_t outcome);
/* Wave 12 contract (docs/deepen12-android.md). */
extern int64_t _YEVyev__android__adapter__facts(void* app,
                                                int64_t facts,
                                                int64_t gles_milli,
                                                int64_t sdk);
extern int64_t _YEVyev__android__sensor__event(
    void* app, int64_t type, int64_t x_milli, int64_t y_milli,
    int64_t z_milli, int64_t accuracy);

/* Flag bits returned by YEV: YEV_FLAG_* in
 * yev_android_logic.h (mirror yev_tasks.yev). */
/* Lifecycle codes sent to YEV (mirror yev_tasks.yev). */
enum {
    LC_START = 1, LC_RESUME = 2, LC_PAUSE = 3, LC_STOP = 4,
    LC_DESTROY = 5, LC_LOW_MEMORY = 6, LC_FOCUS_GAINED = 7,
    LC_FOCUS_LOST = 8, LC_CONFIG_CHANGED = 9
};

typedef struct {
    ANativeActivity* activity;
    void* app;
    pthread_t thread;
    int thread_started;
    volatile int running;
    ALooper* looper;
    ANativeWindow* window;
    AInputQueue* input_queue;
    int input_attached;
    int dirty;
    int density_milli;
    int pending_permission;
    int perm_known_code;
    char internal_path[1024];
    ASensorManager* sensor_manager;
    ASensorEventQueue* sensor_queue;
    ALooper* sensor_looper;
    pthread_t sensor_thread;
    int sensor_thread_started;
    volatile int sensors_running;
    int sensors_wanted_mask;
    int64_t last_sensor_ns[14];
    /* Shim callbacks that arrive before the YEV app exists
     * (NativeActivity may create it on its own thread) are
     * queued and applied at the end of onCreate. */
    int has_pending_os;
    int pending_os[6];
    char* pending_route;
    char* pending_shared;
    pthread_mutex_t mutex;
} Bridge;

static Bridge g;

/* ---------- JNI helpers (exceptions cleared, never fatal) ---------- */

static JNIEnv* jni_env(void) {
    JNIEnv* env = NULL;
    JavaVM* vm = g.activity->vm;
    if ((*vm)->GetEnv(vm, (void**)&env, JNI_VERSION_1_6) != JNI_OK) {
        if ((*vm)->AttachCurrentThread(vm, &env, NULL) != JNI_OK) {
            return NULL;
        }
    }
    return env;
}

static int jni_clear_exception(JNIEnv* env) {
    if ((*env)->ExceptionCheck(env)) {
        (*env)->ExceptionClear(env);
        return 1;
    }
    return 0;
}

static void handle_flags(int64_t flags);

/* Copy a YEV String out as a NUL-terminated C string.
 * Caller frees. YEV strings are byte strings; the contract
 * only passes UTF-8 text through here. */
static char* yev_string_dup(YevSeq* seq) {
    if (!seq || !seq->ptr || seq->len < 0) return NULL;
    char* copy = (char*)malloc((size_t)seq->len + 1);
    if (!copy) return NULL;
    memcpy(copy, seq->ptr, (size_t)seq->len);
    copy[seq->len] = '\0';
    return copy;
}

static char* jstring_dup(JNIEnv* env, jstring value) {
    if (!value) return NULL;
    const char* utf = (*env)->GetStringUTFChars(env, value, NULL);
    if (!utf) {
        jni_clear_exception(env);
        return NULL;
    }
    char* copy = strdup(utf);
    (*env)->ReleaseStringUTFChars(env, value, utf);
    return copy;
}

/* Call a no-arg void method on the activity shim. Missing
 * method (plain NativeActivity) is not an error. */
static void call_activity_void(const char* method) {
    JNIEnv* env = jni_env();
    if (!env || !g.activity) return;
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID mid = (*env)->GetMethodID(env, cls, method, "()V");
    if (!mid || jni_clear_exception(env)) return;
    (*env)->CallVoidMethod(env, g.activity->clazz, mid);
    jni_clear_exception(env);
}

static void call_activity_string(const char* method,
                                 const char* value) {
    JNIEnv* env = jni_env();
    if (!env || !g.activity) return;
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID mid = (*env)->GetMethodID(
        env, cls, method, "(Ljava/lang/String;)V");
    if (!mid || jni_clear_exception(env)) return;
    jstring text = (*env)->NewStringUTF(env, value ? value : "");
    (*env)->CallVoidMethod(env, g.activity->clazz, mid, text);
    jni_clear_exception(env);
    (*env)->DeleteLocalRef(env, text);
}

/* Speak queued YEV announcements through the shim
 * (announceForAccessibility). Never called with g.mutex held:
 * each poll locks, releases, then talks to Java. */
static void drain_announcements(void) {
    if (!g.app) return;
    for (int i = 0; i < 8; i++) {
        pthread_mutex_lock(&g.mutex);
        YevSeq* message =
            _YEVyev__android__poll__announcement(g.app);
        char* copy = yev_string_dup(message);
        pthread_mutex_unlock(&g.mutex);
        if (!copy || copy[0] == '\0') {
            free(copy);
            return;
        }
        call_activity_string("yevAnnounce", copy);
        free(copy);
    }
}

/* Activity.checkSelfPermission(String) -> int (0 = granted). */
static int check_permission(JNIEnv* env, const char* permission) {
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID mid = (*env)->GetMethodID(env, cls, "checkSelfPermission",
                                        "(Ljava/lang/String;)I");
    if (!mid || jni_clear_exception(env)) return -1;
    jstring name = (*env)->NewStringUTF(env, permission);
    jint result = (*env)->CallIntMethod(env, g.activity->clazz, mid, name);
    (*env)->DeleteLocalRef(env, name);
    if (jni_clear_exception(env)) return -1;
    return (int)result;
}

/* Activity.shouldShowRequestPermissionRationale(String) -> bool. */
static int should_show_rationale(JNIEnv* env, const char* permission) {
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID mid = (*env)->GetMethodID(
        env, cls, "shouldShowRequestPermissionRationale",
        "(Ljava/lang/String;)Z");
    if (!mid || jni_clear_exception(env)) return 0;
    jstring name = (*env)->NewStringUTF(env, permission);
    jboolean result =
        (*env)->CallBooleanMethod(env, g.activity->clazz, mid, name);
    (*env)->DeleteLocalRef(env, name);
    if (jni_clear_exception(env)) return 0;
    return result == JNI_TRUE;
}

/* Real OS runtime-permission prompt via
 * Activity.requestPermissions(String[], int). NativeActivity
 * delivers no result callback to native code, so the outcome is
 * read back with checkSelfPermission when focus returns (see
 * poll_permission_result). This is the platform truth, surfaced
 * to YEV as an explicit input, not hidden. */
static void request_notification_permission(void) {
    if (g.activity->sdkVersion < 33) {
        /* POST_NOTIFICATIONS is a runtime permission only from
         * API 33; before that it is granted at install time. */
        pthread_mutex_lock(&g.mutex);
        int64_t flags = _YEVyev__android__permission__result(g.app, 1);
        g.dirty = 1;
        pthread_mutex_unlock(&g.mutex);
        (void)flags;
        return;
    }
    JNIEnv* env = jni_env();
    if (!env) return;
    if (check_permission(env, "android.permission.POST_NOTIFICATIONS") == 0) {
        pthread_mutex_lock(&g.mutex);
        _YEVyev__android__permission__result(g.app, 1);
        g.dirty = 1;
        pthread_mutex_unlock(&g.mutex);
        return;
    }
    jclass string_cls = (*env)->FindClass(env, "java/lang/String");
    jobjectArray perms = (*env)->NewObjectArray(env, 1, string_cls, NULL);
    jstring name =
        (*env)->NewStringUTF(env, "android.permission.POST_NOTIFICATIONS");
    (*env)->SetObjectArrayElement(env, perms, 0, name);
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID mid = (*env)->GetMethodID(env, cls, "requestPermissions",
                                        "([Ljava/lang/String;I)V");
    if (mid && !jni_clear_exception(env)) {
        g.pending_permission = 1;
        (*env)->CallVoidMethod(env, g.activity->clazz, mid, perms, 1001);
        jni_clear_exception(env);
    }
    (*env)->DeleteLocalRef(env, name);
    (*env)->DeleteLocalRef(env, perms);
}

static void poll_permission_result(void) {
    JNIEnv* env = jni_env();
    if (!env || !g.app) return;
    int granted =
        check_permission(env, "android.permission.POST_NOTIFICATIONS") == 0;
    int rationale = should_show_rationale(
        env, "android.permission.POST_NOTIFICATIONS");
    if (g.pending_permission) {
        /* The shim's onRequestPermissionsResult normally
         * delivers this first; the poll is the fallback for a
         * plain NativeActivity host. */
        g.pending_permission = 0;
        int64_t code = yev_permission_outcome(granted, rationale);
        g.perm_known_code = (int)code;
        pthread_mutex_lock(&g.mutex);
        int64_t flags =
            _YEVyev__android__permission__result(g.app, code);
        pthread_mutex_unlock(&g.mutex);
        handle_flags(flags | YEV_FLAG_REDRAW);
        return;
    }
    /* Silent sync: grant/revocation in system Settings is
     * re-read on resume/focus so the broker never lies.
     * Code 4 = not asked yet (first launch), distinct from
     * a denial. */
    int code;
    if (granted) {
        code = 1;
    } else if (rationale) {
        code = 3;
    } else if (g.perm_known_code == 0 ||
               g.perm_known_code == 2 ||
               g.perm_known_code == 3) {
        code = 2;
    } else {
        code = 4;
    }
    if (code == g.perm_known_code) return;
    g.perm_known_code = code;
    pthread_mutex_lock(&g.mutex);
    int64_t flags =
        _YEVyev__android__permission__state(g.app, code);
    pthread_mutex_unlock(&g.mutex);
    if (flags) handle_flags(flags);
}

/* PendingIntent that reopens the app on a validated route.
 * Used for the notification tap target and its actions; the
 * route extra is allow-listed again in nativeWarmIntent and
 * in YEV, so a forged intent cannot navigate elsewhere. */
static jobject make_route_pending_intent(JNIEnv* env,
                                         const char* route,
                                         int request_code) {
    jclass intent_cls = (*env)->FindClass(env, "android/content/Intent");
    jclass activity_cls =
        (*env)->FindClass(env, "com/yev/tasks/YevActivity");
    if (!intent_cls || !activity_cls || jni_clear_exception(env)) {
        return NULL;
    }
    jmethodID ctor = (*env)->GetMethodID(
        env, intent_cls, "<init>",
        "(Landroid/content/Context;Ljava/lang/Class;)V");
    jobject intent = (*env)->NewObject(env, intent_cls, ctor,
                                       g.activity->clazz,
                                       activity_cls);
    if (!intent || jni_clear_exception(env)) return NULL;
    jmethodID set_action = (*env)->GetMethodID(
        env, intent_cls, "setAction",
        "(Ljava/lang/String;)Landroid/content/Intent;");
    jmethodID put_extra = (*env)->GetMethodID(
        env, intent_cls, "putExtra",
        "(Ljava/lang/String;Ljava/lang/String;)"
        "Landroid/content/Intent;");
    jmethodID add_flags = (*env)->GetMethodID(
        env, intent_cls, "addFlags",
        "(I)Landroid/content/Intent;");
    jstring action = (*env)->NewStringUTF(env, "com.yev.tasks.OPEN_ROUTE");
    jstring extra_name = (*env)->NewStringUTF(env, YEV_NOTIF_EXTRA_ROUTE);
    jstring extra_value = (*env)->NewStringUTF(env, route);
    (*env)->CallObjectMethod(env, intent, set_action, action);
    (*env)->CallObjectMethod(env, intent, put_extra, extra_name,
                             extra_value);
    /* FLAG_ACTIVITY_NEW_TASK | CLEAR_TOP | SINGLE_TOP */
    (*env)->CallObjectMethod(env, intent, add_flags,
                             0x10000000 | 0x04000000 | 0x20000000);
    (*env)->DeleteLocalRef(env, action);
    (*env)->DeleteLocalRef(env, extra_name);
    (*env)->DeleteLocalRef(env, extra_value);
    if (jni_clear_exception(env)) return NULL;
    jclass pending_cls =
        (*env)->FindClass(env, "android/app/PendingIntent");
    jmethodID get_activity = (*env)->GetStaticMethodID(
        env, pending_cls, "getActivity",
        "(Landroid/content/Context;ILandroid/content/Intent;I)"
        "Landroid/app/PendingIntent;");
    if (!get_activity || jni_clear_exception(env)) return NULL;
    /* FLAG_UPDATE_CURRENT, plus FLAG_IMMUTABLE from API 23
     * (required for targetSdk 31+). */
    int flags = 0x08000000;
    if (g.activity->sdkVersion >= 23) flags |= 0x04000000;
    jobject pending = (*env)->CallStaticObjectMethod(
        env, pending_cls, get_activity, g.activity->clazz,
        request_code, intent, flags);
    (*env)->DeleteLocalRef(env, intent);
    if (jni_clear_exception(env)) return NULL;
    return pending;
}

static void create_notification_channel(JNIEnv* env,
                                        jobject manager,
                                        jclass manager_cls,
                                        const char* id,
                                        const char* name,
                                        int importance) {
    if (g.activity->sdkVersion < 26) return;
    jclass channel_cls =
        (*env)->FindClass(env, "android/app/NotificationChannel");
    jmethodID ctor = (*env)->GetMethodID(
        env, channel_cls, "<init>",
        "(Ljava/lang/String;Ljava/lang/CharSequence;I)V");
    jstring channel_id = (*env)->NewStringUTF(env, id);
    jstring channel_name = (*env)->NewStringUTF(env, name);
    jobject channel = (*env)->NewObject(env, channel_cls, ctor,
                                        channel_id, channel_name,
                                        importance);
    jmethodID create = (*env)->GetMethodID(
        env, manager_cls, "createNotificationChannel",
        "(Landroid/app/NotificationChannel;)V");
    if (create && !jni_clear_exception(env)) {
        (*env)->CallVoidMethod(env, manager, create, channel);
        jni_clear_exception(env);
    }
    (*env)->DeleteLocalRef(env, channel_id);
    (*env)->DeleteLocalRef(env, channel_name);
    (*env)->DeleteLocalRef(env, channel);
}

/* Local notification: reminders channel (default importance)
 * plus a low-importance updates channel, CATEGORY_REMINDER,
 * tap intent to the open-tasks route, and two actions
 * (open/done routes). Text carries no sensitive data and
 * visibility is private, so the lock screen stays generic
 * (mobile spec 8.3). */
static void post_notification(void) {
    JNIEnv* env = jni_env();
    if (!env) return;
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID get_service = (*env)->GetMethodID(
        env, cls, "getSystemService",
        "(Ljava/lang/String;)Ljava/lang/Object;");
    if (!get_service || jni_clear_exception(env)) return;
    jstring svc_name = (*env)->NewStringUTF(env, "notification");
    jobject manager = (*env)->CallObjectMethod(env, g.activity->clazz,
                                               get_service, svc_name);
    (*env)->DeleteLocalRef(env, svc_name);
    if (!manager || jni_clear_exception(env)) return;
    jclass manager_cls = (*env)->GetObjectClass(env, manager);
    create_notification_channel(env, manager, manager_cls,
                                YEV_NOTIF_CHANNEL_REMINDERS,
                                "Reminders",
                                YEV_NOTIF_IMPORTANCE_DEFAULT);
    create_notification_channel(env, manager, manager_cls,
                                YEV_NOTIF_CHANNEL_UPDATES,
                                "Updates",
                                YEV_NOTIF_IMPORTANCE_LOW);

    jclass builder_cls =
        (*env)->FindClass(env, "android/app/Notification$Builder");
    jobject builder;
    if (g.activity->sdkVersion >= 26) {
        jmethodID ctor = (*env)->GetMethodID(
            env, builder_cls, "<init>",
            "(Landroid/content/Context;Ljava/lang/String;)V");
        jstring channel_id =
            (*env)->NewStringUTF(env, YEV_NOTIF_CHANNEL_REMINDERS);
        builder = (*env)->NewObject(env, builder_cls, ctor,
                                    g.activity->clazz, channel_id);
        (*env)->DeleteLocalRef(env, channel_id);
    } else {
        jmethodID ctor = (*env)->GetMethodID(
            env, builder_cls, "<init>", "(Landroid/content/Context;)V");
        builder = (*env)->NewObject(env, builder_cls, ctor,
                                    g.activity->clazz);
    }
    if (!builder || jni_clear_exception(env)) return;

    const char* builder_sig =
        "(Ljava/lang/CharSequence;)Landroid/app/Notification$Builder;";
    jmethodID set_title = (*env)->GetMethodID(
        env, builder_cls, "setContentTitle", builder_sig);
    jmethodID set_text = (*env)->GetMethodID(
        env, builder_cls, "setContentText", builder_sig);
    jmethodID set_category = (*env)->GetMethodID(
        env, builder_cls, "setCategory",
        "(Ljava/lang/String;)Landroid/app/Notification$Builder;");
    jmethodID set_icon = (*env)->GetMethodID(
        env, builder_cls, "setSmallIcon",
        "(I)Landroid/app/Notification$Builder;");
    jmethodID set_auto_cancel = (*env)->GetMethodID(
        env, builder_cls, "setAutoCancel",
        "(Z)Landroid/app/Notification$Builder;");
    jmethodID set_visibility = (*env)->GetMethodID(
        env, builder_cls, "setVisibility",
        "(I)Landroid/app/Notification$Builder;");
    jmethodID set_priority = (*env)->GetMethodID(
        env, builder_cls, "setPriority",
        "(I)Landroid/app/Notification$Builder;");
    jmethodID set_content_intent = (*env)->GetMethodID(
        env, builder_cls, "setContentIntent",
        "(Landroid/app/PendingIntent;)"
        "Landroid/app/Notification$Builder;");
    jmethodID add_action = (*env)->GetMethodID(
        env, builder_cls, "addAction",
        "(ILjava/lang/CharSequence;Landroid/app/PendingIntent;)"
        "Landroid/app/Notification$Builder;");
    jmethodID build = (*env)->GetMethodID(
        env, builder_cls, "build", "()Landroid/app/Notification;");
    jstring title = (*env)->NewStringUTF(env, "مهامي");
    jstring text =
        (*env)->NewStringUTF(env, "إشعارات التذكير مفعّلة");
    jstring category =
        (*env)->NewStringUTF(env, YEV_NOTIF_CATEGORY_REMINDER);
    (*env)->CallObjectMethod(env, builder, set_title, title);
    (*env)->CallObjectMethod(env, builder, set_text, text);
    (*env)->CallObjectMethod(env, builder, set_category, category);
    /* android.R.drawable.ic_dialog_info */
    (*env)->CallObjectMethod(env, builder, set_icon, 17301659);
    (*env)->CallObjectMethod(env, builder, set_auto_cancel, JNI_TRUE);
    /* VISIBILITY_PRIVATE: generic on the lock screen. */
    (*env)->CallObjectMethod(env, builder, set_visibility, 0);
    /* PRIORITY_DEFAULT for pre-channel devices. */
    (*env)->CallObjectMethod(env, builder, set_priority, 0);
    jobject tap = make_route_pending_intent(
        env, YEV_NOTIF_ROUTE_OPEN, 3001);
    if (tap) {
        (*env)->CallObjectMethod(env, builder, set_content_intent,
                                 tap);
        (*env)->DeleteLocalRef(env, tap);
    }
    jobject open_action = make_route_pending_intent(
        env, YEV_NOTIF_ROUTE_OPEN, 3002);
    if (open_action) {
        jstring label = (*env)->NewStringUTF(env, "المتبقية");
        (*env)->CallObjectMethod(env, builder, add_action,
                                 17301659, label, open_action);
        (*env)->DeleteLocalRef(env, label);
        (*env)->DeleteLocalRef(env, open_action);
    }
    jobject done_action = make_route_pending_intent(
        env, YEV_NOTIF_ROUTE_DONE, 3003);
    if (done_action) {
        jstring label = (*env)->NewStringUTF(env, "المنجزة");
        (*env)->CallObjectMethod(env, builder, add_action,
                                 17301659, label, done_action);
        (*env)->DeleteLocalRef(env, label);
        (*env)->DeleteLocalRef(env, done_action);
    }
    jni_clear_exception(env);
    jobject notification = (*env)->CallObjectMethod(env, builder, build);
    (*env)->DeleteLocalRef(env, title);
    (*env)->DeleteLocalRef(env, text);
    (*env)->DeleteLocalRef(env, category);
    if (!notification || jni_clear_exception(env)) return;
    jmethodID notify = (*env)->GetMethodID(
        env, manager_cls, "notify", "(ILandroid/app/Notification;)V");
    if (notify && !jni_clear_exception(env)) {
        (*env)->CallVoidMethod(env, manager, notify, 1001, notification);
        jni_clear_exception(env);
    }
    (*env)->DeleteLocalRef(env, notification);
    (*env)->DeleteLocalRef(env, builder);
    (*env)->DeleteLocalRef(env, manager);
}

/* Haptic pattern playback honoring platform facts and user
 * settings: the preset comes from YEV (std/haptics.yev ids),
 * the waveform compilation and suppression decision are the
 * host-tested logic in yev_android_logic.h. VIBRATE is a
 * normal, install-time permission in the manifest. */
static void haptic_tick(void) {
    JNIEnv* env = jni_env();
    if (!env) return;
    pthread_mutex_lock(&g.mutex);
    int preset = g.app
        ? (int)_YEVyev__android__haptic__pattern(g.app) : 0;
    pthread_mutex_unlock(&g.mutex);
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID get_service = (*env)->GetMethodID(
        env, cls, "getSystemService",
        "(Ljava/lang/String;)Ljava/lang/Object;");
    jmethodID get_resolver = (*env)->GetMethodID(
        env, cls, "getContentResolver",
        "()Landroid/content/ContentResolver;");
    if (!get_service || !get_resolver ||
        jni_clear_exception(env)) {
        return;
    }
    jstring svc_name = (*env)->NewStringUTF(env, "vibrator");
    jobject vibrator = (*env)->CallObjectMethod(env, g.activity->clazz,
                                                get_service, svc_name);
    (*env)->DeleteLocalRef(env, svc_name);
    if (!vibrator || jni_clear_exception(env)) return;
    jclass vibrator_cls = (*env)->GetObjectClass(env, vibrator);
    jmethodID has_vibrator = (*env)->GetMethodID(
        env, vibrator_cls, "hasVibrator", "()Z");
    int has_hw = has_vibrator &&
        (*env)->CallBooleanMethod(env, vibrator, has_vibrator) ==
            JNI_TRUE;
    int amplitude_control = 0;
    if (g.activity->sdkVersion >= 26) {
        jmethodID has_amplitude = (*env)->GetMethodID(
            env, vibrator_cls, "hasAmplitudeControl", "()Z");
        if (has_amplitude && !jni_clear_exception(env)) {
            amplitude_control =
                (*env)->CallBooleanMethod(env, vibrator,
                                          has_amplitude) == JNI_TRUE;
        }
    }
    /* User setting: Settings.System.HAPTIC_FEEDBACK_ENABLED. */
    int user_enabled = 1;
    jobject resolver = (*env)->CallObjectMethod(
        env, g.activity->clazz, get_resolver);
    jclass settings_cls =
        (*env)->FindClass(env, "android/provider/Settings$System");
    jmethodID get_int = (*env)->GetStaticMethodID(
        env, settings_cls, "getInt",
        "(Landroid/content/ContentResolver;Ljava/lang/String;I)I");
    if (resolver && get_int && !jni_clear_exception(env)) {
        jstring key =
            (*env)->NewStringUTF(env, "haptic_feedback_enabled");
        user_enabled = (*env)->CallStaticIntMethod(
            env, settings_cls, get_int, resolver, key, 1) != 0;
        (*env)->DeleteLocalRef(env, key);
        jni_clear_exception(env);
    }
    /* Ringer mode: 0 = silent suppresses feedback haptics. */
    int silent = 0;
    jstring audio_name = (*env)->NewStringUTF(env, "audio");
    jobject audio = (*env)->CallObjectMethod(env, g.activity->clazz,
                                             get_service, audio_name);
    (*env)->DeleteLocalRef(env, audio_name);
    if (audio && !jni_clear_exception(env)) {
        jclass audio_cls = (*env)->GetObjectClass(env, audio);
        jmethodID ringer = (*env)->GetMethodID(
            env, audio_cls, "getRingerMode", "()I");
        if (ringer && !jni_clear_exception(env)) {
            silent = (*env)->CallIntMethod(env, audio, ringer) == 0;
        }
        (*env)->DeleteLocalRef(env, audio);
    }
    int verdict = yev_hap_decide(preset,
                                 YEV_HAP_CATEGORY_FEEDBACK,
                                 has_hw, user_enabled, silent, 0);
    if (verdict != YEV_HAP_PLAY) {
        LOGI("haptic suppressed: preset=%d verdict=%d",
             preset, verdict);
        (*env)->DeleteLocalRef(env, vibrator);
        return;
    }
    int64_t timings[17];
    int amplitudes[17];
    int n = yev_hap_waveform(preset, amplitude_control, 100,
                             timings, amplitudes);
    if (n <= 0) {
        (*env)->DeleteLocalRef(env, vibrator);
        return;
    }
    jlongArray jtimings = (*env)->NewLongArray(env, n);
    (*env)->SetLongArrayRegion(env, jtimings, 0, n,
                               (const jlong*)timings);
    if (g.activity->sdkVersion >= 26) {
        jintArray jamplitudes = (*env)->NewIntArray(env, n);
        (*env)->SetIntArrayRegion(env, jamplitudes, 0, n,
                                  (const jint*)amplitudes);
        jclass effect_cls =
            (*env)->FindClass(env, "android/os/VibrationEffect");
        jmethodID create_waveform = (*env)->GetStaticMethodID(
            env, effect_cls, "createWaveform",
            "([J[II)Landroid/os/VibrationEffect;");
        jni_clear_exception(env);
        jmethodID vibrate_effect = (*env)->GetMethodID(
            env, vibrator_cls, "vibrate",
            "(Landroid/os/VibrationEffect;)V");
        if (create_waveform && vibrate_effect &&
            !jni_clear_exception(env)) {
            jobject effect = (*env)->CallStaticObjectMethod(
                env, effect_cls, create_waveform, jtimings,
                jamplitudes, -1);
            if (effect && !jni_clear_exception(env)) {
                (*env)->CallVoidMethod(env, vibrator,
                                       vibrate_effect, effect);
                jni_clear_exception(env);
                (*env)->DeleteLocalRef(env, effect);
            }
        }
        (*env)->DeleteLocalRef(env, jamplitudes);
    } else {
        jmethodID vibrate = (*env)->GetMethodID(
            env, vibrator_cls, "vibrate", "([JI)V");
        if (vibrate && !jni_clear_exception(env)) {
            (*env)->CallVoidMethod(env, vibrator, vibrate,
                                   jtimings, -1);
            jni_clear_exception(env);
        }
    }
    (*env)->DeleteLocalRef(env, jtimings);
    (*env)->DeleteLocalRef(env, vibrator);
}

/* Intent data URI at cold start (deep link). Warm-start
 * onNewIntent is not delivered to NativeActivity; that limit is
 * documented, not hidden. Caller frees the returned string. */
static char* intent_data_uri(void) {
    JNIEnv* env = jni_env();
    if (!env) return NULL;
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID get_intent = (*env)->GetMethodID(
        env, cls, "getIntent", "()Landroid/content/Intent;");
    if (!get_intent || jni_clear_exception(env)) return NULL;
    jobject intent =
        (*env)->CallObjectMethod(env, g.activity->clazz, get_intent);
    if (!intent || jni_clear_exception(env)) return NULL;
    jclass intent_cls = (*env)->GetObjectClass(env, intent);
    jmethodID get_data = (*env)->GetMethodID(
        env, intent_cls, "getDataString", "()Ljava/lang/String;");
    if (!get_data || jni_clear_exception(env)) return NULL;
    jstring data = (jstring)(*env)->CallObjectMethod(env, intent, get_data);
    if (!data || jni_clear_exception(env)) return NULL;
    const char* utf = (*env)->GetStringUTFChars(env, data, NULL);
    char* copy = utf ? strdup(utf) : NULL;
    if (utf) (*env)->ReleaseStringUTFChars(env, data, utf);
    (*env)->DeleteLocalRef(env, data);
    (*env)->DeleteLocalRef(env, intent);
    return copy;
}

/* ---------- sensors (NDK ASensorManager) ----------
 * Opt-in from YEV (yev_android_sensors_wanted mask of std
 * types), foreground only: the queue stops on pause/stop/
 * destroy and restarts on resume if still wanted. The tasks
 * app subscribes to accelerometer/light/proximity, none of
 * which needs a permission; permission-gated types
 * (heart-rate/step-counter) are refused with a denied
 * status unless the app declared and was granted them.
 * Events are rate-limited per type and delivered to YEV in
 * milli-units under the same mutex as every YEV call. */

static int sensor_capability_mask(void) {
    if (!g.sensor_manager) {
        g.sensor_manager = ASensorManager_getInstance();
    }
    if (!g.sensor_manager) return 0;
    ASensorList list = NULL;
    int count = ASensorManager_getSensorList(g.sensor_manager,
                                             &list);
    int mask = 0;
    for (int i = 0; i < count; i++) {
        int std_type = yev_asensor_to_sens(
            ASensor_getType(list[i]));
        if (std_type > 0 && std_type < 31) {
            mask |= 1 << std_type;
        }
    }
    return mask;
}

static void push_sensor_capabilities(void) {
    if (!g.app) return;
    int mask = sensor_capability_mask();
    pthread_mutex_lock(&g.mutex);
    _YEVyev__android__sensor__capabilities(g.app, mask);
    pthread_mutex_unlock(&g.mutex);
}

/* ---- wave 12: adapter/GPU capability probe ----
 * Facts only (YEV_FACT_* in yev_android_logic.h): hardware
 * presence via PackageManager.hasSystemFeature, current
 * permission grants via checkSelfPermission, GLES version via
 * ActivityManager. Probing starts nothing and requests
 * nothing; the tasks app declares none of these permissions,
 * so the permission bits read 0 until a future opted-in
 * feature declares and is granted them. Decision logic
 * (capability verdicts, permission flow, privacy gates,
 * error mapping) is pure and host-tested in the logic header
 * / std/device_adapters.yev. */
static int has_system_feature(JNIEnv* env, const char* feature) {
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID get_pm = (*env)->GetMethodID(
        env, cls, "getPackageManager",
        "()Landroid/content/pm/PackageManager;");
    if (!get_pm || jni_clear_exception(env)) return 0;
    jobject pm = (*env)->CallObjectMethod(env, g.activity->clazz,
                                          get_pm);
    if (!pm || jni_clear_exception(env)) return 0;
    jclass pm_cls = (*env)->GetObjectClass(env, pm);
    jmethodID has = (*env)->GetMethodID(
        env, pm_cls, "hasSystemFeature",
        "(Ljava/lang/String;)Z");
    if (!has || jni_clear_exception(env)) return 0;
    jstring name = (*env)->NewStringUTF(env, feature);
    jboolean result = (*env)->CallBooleanMethod(env, pm, has,
                                                name);
    (*env)->DeleteLocalRef(env, name);
    (*env)->DeleteLocalRef(env, pm);
    if (jni_clear_exception(env)) return 0;
    return result == JNI_TRUE;
}

static int gles_version_milli(JNIEnv* env) {
    /* ActivityManager.getDeviceConfigurationInfo()
     * .reqGlEsVersion: packed 0xMMMMmmmm (major<<16|minor). */
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID get_svc = (*env)->GetMethodID(
        env, cls, "getSystemService",
        "(Ljava/lang/String;)Ljava/lang/Object;");
    if (!get_svc || jni_clear_exception(env)) return 0;
    jstring svc_name = (*env)->NewStringUTF(env, "activity");
    jobject am = (*env)->CallObjectMethod(env, g.activity->clazz,
                                          get_svc, svc_name);
    (*env)->DeleteLocalRef(env, svc_name);
    if (!am || jni_clear_exception(env)) return 0;
    jclass am_cls = (*env)->GetObjectClass(env, am);
    jmethodID get_info = (*env)->GetMethodID(
        env, am_cls, "getDeviceConfigurationInfo",
        "()Landroid/content/pm/ConfigurationInfo;");
    if (!get_info || jni_clear_exception(env)) return 0;
    jobject info = (*env)->CallObjectMethod(env, am, get_info);
    (*env)->DeleteLocalRef(env, am);
    if (!info || jni_clear_exception(env)) return 0;
    jclass info_cls = (*env)->GetObjectClass(env, info);
    jfieldID field = (*env)->GetFieldID(env, info_cls,
                                        "reqGlEsVersion", "I");
    if (!field || jni_clear_exception(env)) return 0;
    jint packed = (*env)->GetIntField(env, info, field);
    (*env)->DeleteLocalRef(env, info);
    if (jni_clear_exception(env)) return 0;
    int major = (packed >> 16) & 0xffff;
    int minor = packed & 0xffff;
    return major * 1000 + minor * 100;
}

static void push_adapter_facts(void) {
    if (!g.app || !g.activity) return;
    JNIEnv* env = jni_env();
    if (!env) return;
    int facts = 0;
    if (has_system_feature(env,
            yev_adapter_feature(YEV_ADAPTER_CAMERA, 0)))
        facts |= YEV_FACT_CAMERA_HW;
    if (has_system_feature(env,
            yev_adapter_feature(YEV_ADAPTER_LOCATION, 0)))
        facts |= YEV_FACT_LOCATION_HW;
    if (has_system_feature(env,
            yev_adapter_feature(YEV_ADAPTER_LOCATION,
                                YEV_LOC_VARIANT_FINE)))
        facts |= YEV_FACT_GPS_HW;
    if (has_system_feature(env,
            yev_adapter_feature(YEV_ADAPTER_AUDIO_RECORD, 0)))
        facts |= YEV_FACT_MIC_HW;
    if (has_system_feature(env,
            yev_adapter_feature(YEV_ADAPTER_BIOMETRIC, 0)))
        facts |= YEV_FACT_FINGERPRINT_HW;
    if (has_system_feature(env,
            yev_adapter_feature(YEV_ADAPTER_BIOMETRIC, 1)))
        facts |= YEV_FACT_FACE_HW;
    if (has_system_feature(env, "android.hardware.vulkan.level"))
        facts |= YEV_FACT_VULKAN_HW;
    /* Wave 13: bluetooth/NFC hardware facts join the probe.
     * Facts only -- probing starts no scan, connection, tag
     * session or prompt, and requests no permission. */
    if (has_system_feature(env,
            yev_adapter_feature(YEV_ADAPTER_BLUETOOTH, 0)))
        facts |= YEV_FACT_BLUETOOTH_HW;
    if (has_system_feature(env,
            yev_adapter_feature(YEV_ADAPTER_NFC, 0)))
        facts |= YEV_FACT_NFC_HW;
    if (check_permission(env, yev_adapter_permission(
            YEV_ADAPTER_CAMERA, 0)) == 0)
        facts |= YEV_FACT_CAMERA_PERM;
    if (check_permission(env, yev_adapter_permission(
            YEV_ADAPTER_LOCATION, YEV_LOC_VARIANT_COARSE)) == 0)
        facts |= YEV_FACT_COARSE_PERM;
    if (check_permission(env, yev_adapter_permission(
            YEV_ADAPTER_LOCATION, YEV_LOC_VARIANT_FINE)) == 0)
        facts |= YEV_FACT_FINE_PERM;
    if (check_permission(env, yev_adapter_permission(
            YEV_ADAPTER_AUDIO_RECORD, 0)) == 0)
        facts |= YEV_FACT_MIC_PERM;
    if (check_permission(env, yev_hs_permission(
            YEV_ADAPTER_BLUETOOTH, YEV_BT_SCAN,
            g.activity->sdkVersion)) == 0)
        facts |= YEV_FACT_BT_SCAN_PERM;
    if (check_permission(env, yev_hs_permission(
            YEV_ADAPTER_BLUETOOTH, YEV_BT_CONNECT,
            g.activity->sdkVersion)) == 0)
        facts |= YEV_FACT_BT_CONNECT_PERM;
    int gles = gles_version_milli(env);
    int tier = yev_gpu_tier_from_facts(gles,
                    (facts & YEV_FACT_VULKAN_HW) ? 11 : 0,
                    0 /* RAM unknown here: never claim Vulkan
                         tier on feature presence alone */);
    LOGI("adapter facts=%d gles_milli=%d gpu_tier<=%d sdk=%d",
         facts, gles, tier, g.activity->sdkVersion);
    pthread_mutex_lock(&g.mutex);
    _YEVyev__android__adapter__facts(g.app, facts, gles,
                                     g.activity->sdkVersion);
    pthread_mutex_unlock(&g.mutex);
}

#ifdef YEV_HOT_RELOAD_DEV
/* Dev-only reload decision entry. The transport (loopback
 * socket + pairing token, bundle swap, state snapshot) is
 * deliberately not in the release bridge: defining this gate
 * is a local development build, never a store build. The
 * decision itself is yev_hr_decide (logic header) /
 * std/hot_reload.yev, host-tested. */
static int __attribute__((used)) yev_hot_reload_dev_decide(int loopback, int token_ok,
                                     int change_kind,
                                     int schema_compat,
                                     int64_t generation,
                                     int64_t current) {
    return yev_hr_decide(1, loopback, token_ok, 1, change_kind,
                         schema_compat, generation, current);
}
#endif /* YEV_HOT_RELOAD_DEV */

static int sensor_callback(int fd, int events, void* data) {
    (void)fd;
    (void)events;
    (void)data;
    ASensorEvent event;
    while (g.sensor_queue &&
           ASensorEventQueue_getEvents(g.sensor_queue, &event,
                                       1) > 0) {
        int std_type = yev_asensor_to_sens(event.type);
        if (std_type <= 0 || std_type >= 14) continue;
        /* Rate limit: at most ~6 events/s per type to YEV. */
        int64_t last = g.last_sensor_ns[std_type];
        if (last != 0 &&
            event.timestamp - last < 150000000LL) {
            continue;
        }
        g.last_sensor_ns[std_type] = event.timestamp;
        float x = event.data[0];
        float y = event.data[1];
        float z = event.data[2];
        /* Scalar sensors report in data[0] only. */
        if (std_type == YEV_SENS_LIGHT ||
            std_type == YEV_SENS_PROXIMITY ||
            std_type == YEV_SENS_BAROMETER ||
            std_type == YEV_SENS_HUMIDITY ||
            std_type == YEV_SENS_TEMPERATURE ||
            std_type == YEV_SENS_STEP_COUNTER ||
            std_type == YEV_SENS_HEART_RATE) {
            y = 0.0f;
            z = 0.0f;
        }
        int64_t x_milli = (int64_t)(x * 1000.0f +
            (x >= 0 ? 0.5f : -0.5f));
        int64_t y_milli = (int64_t)(y * 1000.0f +
            (y >= 0 ? 0.5f : -0.5f));
        int64_t z_milli = (int64_t)(z * 1000.0f +
            (z >= 0 ? 0.5f : -0.5f));
        pthread_mutex_lock(&g.mutex);
        int64_t flags = g.app
            ? _YEVyev__android__sensor__event(
                  g.app, std_type, x_milli, y_milli, z_milli,
                  /* NDK ASensorEvent carries no accuracy
                   * field; report unknown (0), not a guess. */
                  0)
            : 0;
        pthread_mutex_unlock(&g.mutex);
        if (flags) handle_flags(flags);
    }
    return 1;
}

static void* sensor_thread(void* unused) {
    (void)unused;
    g.sensor_looper =
        ALooper_prepare(ALOOPER_PREPARE_ALLOW_NON_CALLBACKS);
    g.sensor_queue = ASensorManager_createEventQueue(
        g.sensor_manager, g.sensor_looper, 2, sensor_callback,
        NULL);
    /* Enable the wanted sensors now that the queue exists. */
    int wanted = g.sensors_wanted_mask;
    for (int std_type = 1; std_type < 14; std_type++) {
        if (!(wanted & (1 << std_type))) continue;
        const char* permission = yev_sens_permission(std_type);
        if (permission) {
            JNIEnv* env = jni_env();
            int granted = env &&
                check_permission(env, permission) == 0;
            if (!granted) {
                pthread_mutex_lock(&g.mutex);
                if (g.app) {
                    _YEVyev__android__sensor__status(
                        g.app, std_type, 2 /* SENS_DENIED */);
                }
                pthread_mutex_unlock(&g.mutex);
                continue;
            }
        }
        const ASensor* sensor = ASensorManager_getDefaultSensor(
            g.sensor_manager, yev_sens_to_asensor(std_type));
        if (!sensor) {
            pthread_mutex_lock(&g.mutex);
            if (g.app) {
                _YEVyev__android__sensor__status(
                    g.app, std_type, 3 /* SENS_UNAVAILABLE */);
            }
            pthread_mutex_unlock(&g.mutex);
            continue;
        }
        ASensorEventQueue_enableSensor(g.sensor_queue, sensor);
        int period_us = yev_sens_period_us(
            200 /* SENS_PERIOD_NORMAL_MS */,
            ASensor_getMinDelay(sensor));
        ASensorEventQueue_setEventRate(g.sensor_queue, sensor,
                                       period_us);
        pthread_mutex_lock(&g.mutex);
        if (g.app) {
            _YEVyev__android__sensor__status(
                g.app, std_type, 1 /* SENS_OK */);
        }
        pthread_mutex_unlock(&g.mutex);
    }
    while (g.sensors_running) {
        ALooper_pollOnce(-1, NULL, NULL, NULL);
    }
    if (g.sensor_queue) {
        ASensorManager_destroyEventQueue(g.sensor_manager,
                                         g.sensor_queue);
        g.sensor_queue = NULL;
    }
    return NULL;
}

static void stop_sensors(void) {
    if (!g.sensor_thread_started) return;
    if (pthread_equal(pthread_self(), g.sensor_thread)) {
        g.sensors_running = 0;
        return;
    }
    g.sensors_running = 0;
    if (g.sensor_looper) ALooper_wake(g.sensor_looper);
    pthread_join(g.sensor_thread, NULL);
    g.sensor_thread_started = 0;
    g.sensor_looper = NULL;
}

/* Re-read the wanted mask from YEV and start/stop the queue
 * to match. Called on FLAG_SENSORS_CHANGED and on resume. */
static void refresh_sensors(void) {
    if (!g.app) return;
    pthread_mutex_lock(&g.mutex);
    int wanted = (int)_YEVyev__android__sensors__wanted(g.app);
    pthread_mutex_unlock(&g.mutex);
    push_sensor_capabilities();
    push_adapter_facts();
    if (wanted == 0) {
        stop_sensors();
        g.sensors_wanted_mask = 0;
        return;
    }
    if (g.sensor_thread_started &&
        wanted == g.sensors_wanted_mask) {
        return;
    }
    stop_sensors();
    if (!g.sensor_manager) {
        g.sensor_manager = ASensorManager_getInstance();
    }
    if (!g.sensor_manager) {
        pthread_mutex_lock(&g.mutex);
        _YEVyev__android__sensor__status(
            g.app, YEV_SENS_ACCELEROMETER,
            3 /* SENS_UNAVAILABLE */);
        pthread_mutex_unlock(&g.mutex);
        return;
    }
    g.sensors_wanted_mask = wanted;
    g.sensors_running = 1;
    if (pthread_create(&g.sensor_thread, NULL, sensor_thread,
                       NULL) == 0) {
        g.sensor_thread_started = 1;
    } else {
        g.sensors_running = 0;
        LOGE("failed to start sensor thread");
    }
}

/* ---------- secure storage (Android Keystore) ----------
 * AES-256-GCM with a non-exportable Keystore key (alias
 * yev_tasks_backup, unlocked-device-required from API 28).
 * Only ciphertext + IV touch internal storage, in
 * yev_secure_backup.bin ("YEVSEC1\n" + iv_len + iv +
 * ciphertext). The plaintext payload is the YEV serialized
 * state; neither side logs it, and buffers are zeroized.
 * Outcomes mirror std/secure_storage.yev SEC_* codes:
 * 0 ok, 2 locked/key invalidated, 3 not found,
 * 5 integrity (GCM tag), 6 too big, 11 unavailable. */

#define YEV_SECURE_ALIAS "yev_tasks_backup"

static int secure_exception_outcome(JNIEnv* env) {
    if (!(*env)->ExceptionCheck(env)) return YEV_OUTCOME_OK;
    jthrowable thrown = (*env)->ExceptionOccurred(env);
    (*env)->ExceptionClear(env);
    int outcome = YEV_OUTCOME_UNAVAILABLE;
    if (thrown) {
        jclass invalidated = (*env)->FindClass(
            env,
            "android/security/keystore/"
            "KeyPermanentlyInvalidatedException");
        jclass bad_tag = (*env)->FindClass(
            env, "javax/crypto/AEADBadTagException");
        jni_clear_exception(env);
        if (invalidated &&
            (*env)->IsInstanceOf(env, thrown, invalidated)) {
            outcome = 2; /* SEC_ERR_LOCKED */
        } else if (bad_tag &&
                   (*env)->IsInstanceOf(env, thrown, bad_tag)) {
            outcome = YEV_OUTCOME_INTEGRITY;
        }
        (*env)->DeleteLocalRef(env, thrown);
    }
    jni_clear_exception(env);
    return outcome;
}

static jobject secure_key(JNIEnv* env, int* outcome) {
    *outcome = YEV_OUTCOME_UNAVAILABLE;
    jclass keystore_cls =
        (*env)->FindClass(env, "java/security/KeyStore");
    jmethodID get_instance = (*env)->GetStaticMethodID(
        env, keystore_cls, "getInstance",
        "(Ljava/lang/String;)Ljava/security/KeyStore;");
    jstring store_name = (*env)->NewStringUTF(env, "AndroidKeyStore");
    jobject keystore = (*env)->CallStaticObjectMethod(
        env, keystore_cls, get_instance, store_name);
    (*env)->DeleteLocalRef(env, store_name);
    if (!keystore || jni_clear_exception(env)) return NULL;
    jmethodID load = (*env)->GetMethodID(
        env, keystore_cls, "load",
        "(Ljava/security/KeyStore$LoadStoreParameter;)V");
    (*env)->CallVoidMethod(env, keystore, load, NULL);
    if (jni_clear_exception(env)) return NULL;
    jmethodID contains = (*env)->GetMethodID(
        env, keystore_cls, "containsAlias",
        "(Ljava/lang/String;)Z");
    jstring alias = (*env)->NewStringUTF(env, YEV_SECURE_ALIAS);
    int exists = (*env)->CallBooleanMethod(env, keystore, contains,
                                           alias) == JNI_TRUE;
    if (jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, alias);
        return NULL;
    }
    if (!exists) {
        jclass generator_cls =
            (*env)->FindClass(env, "javax/crypto/KeyGenerator");
        jmethodID gen_instance = (*env)->GetStaticMethodID(
            env, generator_cls, "getInstance",
            "(Ljava/lang/String;Ljava/lang/String;)"
            "Ljavax/crypto/KeyGenerator;");
        jstring aes = (*env)->NewStringUTF(env, "AES");
        jstring store = (*env)->NewStringUTF(env, "AndroidKeyStore");
        jobject generator = (*env)->CallStaticObjectMethod(
            env, generator_cls, gen_instance, aes, store);
        (*env)->DeleteLocalRef(env, aes);
        (*env)->DeleteLocalRef(env, store);
        if (!generator || jni_clear_exception(env)) {
            (*env)->DeleteLocalRef(env, alias);
            return NULL;
        }
        jclass spec_builder_cls = (*env)->FindClass(
            env,
            "android/security/keystore/KeyGenParameterSpec$Builder");
        jmethodID spec_ctor = (*env)->GetMethodID(
            env, spec_builder_cls, "<init>",
            "(Ljava/lang/String;I)V");
        /* PURPOSE_ENCRYPT | PURPOSE_DECRYPT = 3 */
        jobject builder = (*env)->NewObject(
            env, spec_builder_cls, spec_ctor, alias, 3);
        jclass string_cls = (*env)->FindClass(env, "java/lang/String");
        jobjectArray modes =
            (*env)->NewObjectArray(env, 1, string_cls, NULL);
        jstring gcm = (*env)->NewStringUTF(env, "GCM");
        (*env)->SetObjectArrayElement(env, modes, 0, gcm);
        jobjectArray paddings =
            (*env)->NewObjectArray(env, 1, string_cls, NULL);
        jstring no_padding = (*env)->NewStringUTF(env, "NoPadding");
        (*env)->SetObjectArrayElement(env, paddings, 0, no_padding);
        jmethodID set_modes = (*env)->GetMethodID(
            env, spec_builder_cls, "setBlockModes",
            "([Ljava/lang/String;)"
            "Landroid/security/keystore/"
            "KeyGenParameterSpec$Builder;");
        jmethodID set_paddings = (*env)->GetMethodID(
            env, spec_builder_cls, "setEncryptionPaddings",
            "([Ljava/lang/String;)"
            "Landroid/security/keystore/"
            "KeyGenParameterSpec$Builder;");
        jmethodID set_key_size = (*env)->GetMethodID(
            env, spec_builder_cls, "setKeySize",
            "(I)Landroid/security/keystore/"
            "KeyGenParameterSpec$Builder;");
        (*env)->CallObjectMethod(env, builder, set_modes, modes);
        (*env)->CallObjectMethod(env, builder, set_paddings,
                                 paddings);
        (*env)->CallObjectMethod(env, builder, set_key_size, 256);
        if (g.activity->sdkVersion >= 28) {
            jmethodID set_unlocked = (*env)->GetMethodID(
                env, spec_builder_cls, "setUnlockedDeviceRequired",
                "(Z)Landroid/security/keystore/"
                "KeyGenParameterSpec$Builder;");
            if (set_unlocked && !jni_clear_exception(env)) {
                (*env)->CallObjectMethod(env, builder, set_unlocked,
                                         JNI_TRUE);
            }
            jni_clear_exception(env);
        }
        jmethodID build_spec = (*env)->GetMethodID(
            env, spec_builder_cls, "build",
            "()Landroid/security/keystore/KeyGenParameterSpec;");
        jobject spec =
            (*env)->CallObjectMethod(env, builder, build_spec);
        jmethodID init = (*env)->GetMethodID(
            env, generator_cls, "init",
            "(Ljava/security/spec/AlgorithmParameterSpec;)V");
        jmethodID generate = (*env)->GetMethodID(
            env, generator_cls, "generateKey",
            "()Ljavax/crypto/SecretKey;");
        (*env)->CallVoidMethod(env, generator, init, spec);
        jobject generated =
            (*env)->CallObjectMethod(env, generator, generate);
        (*env)->DeleteLocalRef(env, gcm);
        (*env)->DeleteLocalRef(env, no_padding);
        (*env)->DeleteLocalRef(env, modes);
        (*env)->DeleteLocalRef(env, paddings);
        if (!generated || jni_clear_exception(env)) {
            (*env)->DeleteLocalRef(env, alias);
            return NULL;
        }
        (*env)->DeleteLocalRef(env, generated);
    }
    jmethodID get_key = (*env)->GetMethodID(
        env, keystore_cls, "getKey",
        "(Ljava/lang/String;[C)Ljava/security/Key;");
    jobject key = (*env)->CallObjectMethod(env, keystore, get_key,
                                           alias, NULL);
    (*env)->DeleteLocalRef(env, alias);
    if (!key || jni_clear_exception(env)) return NULL;
    *outcome = YEV_OUTCOME_OK;
    return key;
}

static void secure_backup_path(char* out, size_t size) {
    snprintf(out, size, "%s/yev_secure_backup.bin",
             g.internal_path);
}

static int secure_backup_write(void) {
    pthread_mutex_lock(&g.mutex);
    YevSeq* payload_seq = g.app
        ? _YEVyev__android__secure__payload(g.app) : NULL;
    char* payload = yev_string_dup(payload_seq);
    pthread_mutex_unlock(&g.mutex);
    if (!payload) return YEV_OUTCOME_UNAVAILABLE;
    size_t payload_len = strlen(payload);
    if (payload_len > YEV_SECURE_MAX_BYTES) {
        memset(payload, 0, payload_len);
        free(payload);
        return 6; /* SEC_ERR_TOO_BIG */
    }
    JNIEnv* env = jni_env();
    if (!env) {
        memset(payload, 0, payload_len);
        free(payload);
        return YEV_OUTCOME_UNAVAILABLE;
    }
    int outcome = YEV_OUTCOME_UNAVAILABLE;
    jobject key = secure_key(env, &outcome);
    if (!key) {
        memset(payload, 0, payload_len);
        free(payload);
        return outcome;
    }
    jclass cipher_cls = (*env)->FindClass(env, "javax/crypto/Cipher");
    jmethodID get_cipher = (*env)->GetStaticMethodID(
        env, cipher_cls, "getInstance",
        "(Ljava/lang/String;)Ljavax/crypto/Cipher;");
    jstring transform =
        (*env)->NewStringUTF(env, "AES/GCM/NoPadding");
    jobject cipher = (*env)->CallStaticObjectMethod(
        env, cipher_cls, get_cipher, transform);
    (*env)->DeleteLocalRef(env, transform);
    jmethodID init = (*env)->GetMethodID(
        env, cipher_cls, "init", "(ILjava/security/Key;)V");
    (*env)->CallVoidMethod(env, cipher, init, 1, key);
    outcome = secure_exception_outcome(env);
    if (outcome != YEV_OUTCOME_OK) {
        memset(payload, 0, payload_len);
        free(payload);
        return outcome;
    }
    jmethodID get_iv = (*env)->GetMethodID(env, cipher_cls, "getIV",
                                           "()[B");
    jbyteArray iv = (jbyteArray)(*env)->CallObjectMethod(
        env, cipher, get_iv);
    jmethodID do_final = (*env)->GetMethodID(
        env, cipher_cls, "doFinal", "([B)[B");
    jbyteArray plain = (*env)->NewByteArray(env, (jsize)payload_len);
    (*env)->SetByteArrayRegion(env, plain, 0, (jsize)payload_len,
                               (const jbyte*)payload);
    memset(payload, 0, payload_len);
    free(payload);
    jbyteArray cipher_text = (jbyteArray)(*env)->CallObjectMethod(
        env, cipher, do_final, plain);
    outcome = secure_exception_outcome(env);
    if (outcome != YEV_OUTCOME_OK || !iv || !cipher_text) {
        return outcome != YEV_OUTCOME_OK
            ? outcome : YEV_OUTCOME_UNAVAILABLE;
    }
    jsize iv_len = (*env)->GetArrayLength(env, iv);
    jsize cipher_len = (*env)->GetArrayLength(env, cipher_text);
    if (iv_len <= 0 || iv_len > 64) return YEV_OUTCOME_UNAVAILABLE;
    char path[1100];
    char tmp_path[1120];
    secure_backup_path(path, sizeof(path));
    snprintf(tmp_path, sizeof(tmp_path), "%s.tmp", path);
    FILE* file = fopen(tmp_path, "wb");
    if (!file) return YEV_OUTCOME_UNAVAILABLE;
    jbyte* iv_bytes = (*env)->GetByteArrayElements(env, iv, NULL);
    jbyte* cipher_bytes =
        (*env)->GetByteArrayElements(env, cipher_text, NULL);
    int ok = fwrite("YEVSEC1\n", 1, 8, file) == 8 &&
             fputc((int)iv_len, file) != EOF &&
             fwrite(iv_bytes, 1, (size_t)iv_len, file) ==
                 (size_t)iv_len &&
             fwrite(cipher_bytes, 1, (size_t)cipher_len, file) ==
                 (size_t)cipher_len;
    (*env)->ReleaseByteArrayElements(env, iv, iv_bytes, JNI_ABORT);
    (*env)->ReleaseByteArrayElements(env, cipher_text, cipher_bytes,
                                     JNI_ABORT);
    if (fclose(file) != 0) ok = 0;
    if (!ok || rename(tmp_path, path) != 0) {
        remove(tmp_path);
        return YEV_OUTCOME_UNAVAILABLE;
    }
    LOGI("secure backup written: %d ciphertext bytes",
         (int)cipher_len);
    return YEV_OUTCOME_OK;
}

static int secure_restore_read(void) {
    char path[1100];
    secure_backup_path(path, sizeof(path));
    FILE* file = fopen(path, "rb");
    if (!file) return YEV_OUTCOME_NOT_FOUND;
    unsigned char* data =
        (unsigned char*)malloc(YEV_SECURE_MAX_BYTES + 4096);
    if (!data) {
        fclose(file);
        return YEV_OUTCOME_UNAVAILABLE;
    }
    size_t len = fread(data, 1, YEV_SECURE_MAX_BYTES + 4096, file);
    fclose(file);
    if (len < 9 || memcmp(data, "YEVSEC1\n", 8) != 0) {
        free(data);
        return YEV_OUTCOME_INTEGRITY;
    }
    int iv_len = data[8];
    if (iv_len <= 0 || iv_len > 64 ||
        len <= (size_t)(9 + iv_len)) {
        free(data);
        return YEV_OUTCOME_INTEGRITY;
    }
    JNIEnv* env = jni_env();
    if (!env) {
        free(data);
        return YEV_OUTCOME_UNAVAILABLE;
    }
    int outcome = YEV_OUTCOME_UNAVAILABLE;
    jobject key = secure_key(env, &outcome);
    if (!key) {
        free(data);
        return outcome;
    }
    jclass cipher_cls = (*env)->FindClass(env, "javax/crypto/Cipher");
    jmethodID get_cipher = (*env)->GetStaticMethodID(
        env, cipher_cls, "getInstance",
        "(Ljava/lang/String;)Ljavax/crypto/Cipher;");
    jstring transform =
        (*env)->NewStringUTF(env, "AES/GCM/NoPadding");
    jobject cipher = (*env)->CallStaticObjectMethod(
        env, cipher_cls, get_cipher, transform);
    (*env)->DeleteLocalRef(env, transform);
    jclass spec_cls =
        (*env)->FindClass(env, "javax/crypto/spec/GCMParameterSpec");
    jmethodID spec_ctor = (*env)->GetMethodID(
        env, spec_cls, "<init>", "(I[B)V");
    jbyteArray iv = (*env)->NewByteArray(env, iv_len);
    (*env)->SetByteArrayRegion(env, iv, 0, iv_len,
                               (const jbyte*)(data + 9));
    jobject spec = (*env)->NewObject(env, spec_cls, spec_ctor, 128,
                                     iv);
    jmethodID init = (*env)->GetMethodID(
        env, cipher_cls, "init",
        "(ILjava/security/Key;"
        "Ljava/security/spec/AlgorithmParameterSpec;)V");
    (*env)->CallVoidMethod(env, cipher, init, 2, key, spec);
    outcome = secure_exception_outcome(env);
    if (outcome != YEV_OUTCOME_OK) {
        free(data);
        return outcome;
    }
    size_t cipher_len = len - 9 - (size_t)iv_len;
    jbyteArray cipher_text =
        (*env)->NewByteArray(env, (jsize)cipher_len);
    (*env)->SetByteArrayRegion(env, cipher_text, 0,
                               (jsize)cipher_len,
                               (const jbyte*)(data + 9 + iv_len));
    free(data);
    jmethodID do_final = (*env)->GetMethodID(
        env, cipher_cls, "doFinal", "([B)[B");
    jbyteArray plain = (jbyteArray)(*env)->CallObjectMethod(
        env, cipher, do_final, cipher_text);
    outcome = secure_exception_outcome(env);
    if (outcome != YEV_OUTCOME_OK || !plain) {
        return outcome != YEV_OUTCOME_OK
            ? outcome : YEV_OUTCOME_UNAVAILABLE;
    }
    jsize plain_len = (*env)->GetArrayLength(env, plain);
    if (plain_len < 0 || plain_len > YEV_SECURE_MAX_BYTES) {
        return 6; /* SEC_ERR_TOO_BIG */
    }
    char* payload = (char*)malloc((size_t)plain_len + 1);
    if (!payload) return YEV_OUTCOME_UNAVAILABLE;
    (*env)->GetByteArrayRegion(env, plain, 0, plain_len,
                               (jbyte*)payload);
    payload[plain_len] = '\0';
    YevSeq* seq = yev_rt_string_from(payload, plain_len);
    memset(payload, 0, (size_t)plain_len);
    free(payload);
    pthread_mutex_lock(&g.mutex);
    int64_t flags = g.app
        ? _YEVyev__android__secure__restore(g.app, seq) : 0;
    pthread_mutex_unlock(&g.mutex);
    handle_flags(flags);
    return YEV_OUTCOME_OK;
}

/* ---------- flag handling ---------- */

static void handle_flags(int64_t flags) {
    if (!flags) {
        drain_announcements();
        return;
    }
    if (flags & YEV_FLAG_REDRAW) {
        pthread_mutex_lock(&g.mutex);
        g.dirty = 1;
        pthread_mutex_unlock(&g.mutex);
        if (g.looper) ALooper_wake(g.looper);
        /* The semantic tree changed with the frame. */
        call_activity_void("yevA11yChanged");
    }
    if (flags & YEV_FLAG_SHOW_KEYBOARD) {
        ANativeActivity_showSoftInput(
            g.activity, ANATIVEACTIVITY_SHOW_SOFT_INPUT_FORCED);
    }
    if (flags & YEV_FLAG_HIDE_KEYBOARD) {
        ANativeActivity_hideSoftInput(
            g.activity, ANATIVEACTIVITY_HIDE_SOFT_INPUT_NOT_ALWAYS);
    }
    if (flags & YEV_FLAG_REQUEST_PERMISSION) {
        request_notification_permission();
    }
    if (flags & YEV_FLAG_NOTIFY) {
        post_notification();
    }
    if (flags & YEV_FLAG_HAPTIC) {
        haptic_tick();
    }
    if (flags & YEV_FLAG_SHARE) {
        pthread_mutex_lock(&g.mutex);
        YevSeq* text = g.app
            ? _YEVyev__android__share__text(g.app) : NULL;
        char* copy = yev_string_dup(text);
        pthread_mutex_unlock(&g.mutex);
        call_activity_string("yevShareText", copy ? copy : "");
        free(copy);
    }
    if (flags & YEV_FLAG_IMPORT_FILE) {
        call_activity_void("yevPickFile");
    }
    if (flags & YEV_FLAG_EXPORT_FILE) {
        call_activity_void("yevCreateFile");
    }
    if (flags & YEV_FLAG_SECURE_BACKUP) {
        int outcome = secure_backup_write();
        pthread_mutex_lock(&g.mutex);
        int64_t follow = g.app
            ? _YEVyev__android__secure__result(g.app, 1, outcome)
            : 0;
        pthread_mutex_unlock(&g.mutex);
        if (follow & YEV_FLAG_REDRAW) {
            pthread_mutex_lock(&g.mutex);
            g.dirty = 1;
            pthread_mutex_unlock(&g.mutex);
            if (g.looper) ALooper_wake(g.looper);
            call_activity_void("yevA11yChanged");
        }
    }
    if (flags & YEV_FLAG_SECURE_RESTORE) {
        int outcome = secure_restore_read();
        if (outcome != YEV_OUTCOME_OK) {
            pthread_mutex_lock(&g.mutex);
            int64_t follow = g.app
                ? _YEVyev__android__secure__result(g.app, 2,
                                                   outcome)
                : 0;
            pthread_mutex_unlock(&g.mutex);
            if (follow & YEV_FLAG_REDRAW) {
                pthread_mutex_lock(&g.mutex);
                g.dirty = 1;
                pthread_mutex_unlock(&g.mutex);
                if (g.looper) ALooper_wake(g.looper);
                call_activity_void("yevA11yChanged");
            }
        }
    }
    if (flags & YEV_FLAG_SENSORS_CHANGED) {
        refresh_sensors();
    }
    drain_announcements();
}

/* ---------- JNI entry points for the Java shim ----------
 * YevActivity forwards the platform events native code
 * cannot receive. Every entry validates its input, calls
 * YEV under the mutex, then routes returned flags. */

JNIEXPORT void JNICALL
Java_com_yev_tasks_YevActivity_nativeWarmIntent(
    JNIEnv* env, jobject thiz, jstring uri, jstring route,
    jstring shared_text) {
    (void)thiz;
    char* uri_copy = jstring_dup(env, uri);
    char* route_copy = jstring_dup(env, route);
    char* shared_copy = jstring_dup(env, shared_text);
    if (!g.app) {
        free(g.pending_route);
        free(g.pending_shared);
        g.pending_route = route_copy;
        g.pending_shared = shared_copy;
        free(uri_copy);
        return;
    }
    if (uri_copy && uri_copy[0]) {
        YevSeq* link = yev_rt_string_from(
            uri_copy, (int64_t)strlen(uri_copy));
        pthread_mutex_lock(&g.mutex);
        int64_t result = _YEVyev__android__deep__link(g.app, link);
        pthread_mutex_unlock(&g.mutex);
        LOGI("warm deep link -> %lld", (long long)result);
        if (result > 0) handle_flags(result);
    } else if (route_copy && yev_notif_route_valid(route_copy)) {
        char link_text[128];
        snprintf(link_text, sizeof(link_text),
                 "yevtasks://app%s", route_copy);
        YevSeq* link = yev_rt_string_from(
            link_text, (int64_t)strlen(link_text));
        pthread_mutex_lock(&g.mutex);
        int64_t result = _YEVyev__android__deep__link(g.app, link);
        pthread_mutex_unlock(&g.mutex);
        LOGI("notification route %s -> %lld", route_copy,
             (long long)result);
        if (result > 0) handle_flags(result);
    } else if (route_copy && route_copy[0]) {
        LOGI("rejected unknown notification route");
    }
    if (shared_copy && shared_copy[0]) {
        if (strlen(shared_copy) <= YEV_SHARE_MAX_BYTES) {
            YevSeq* text = yev_rt_string_from(
                shared_copy, (int64_t)strlen(shared_copy));
            pthread_mutex_lock(&g.mutex);
            int64_t flags =
                _YEVyev__android__shared__text(g.app, text);
            pthread_mutex_unlock(&g.mutex);
            handle_flags(flags);
        } else {
            LOGI("rejected oversized shared text");
        }
    }
    free(uri_copy);
    free(route_copy);
    free(shared_copy);
}

JNIEXPORT void JNICALL
Java_com_yev_tasks_YevActivity_nativePermissionResult(
    JNIEnv* env, jobject thiz, jint code) {
    (void)env;
    (void)thiz;
    if (!g.app) return;
    g.pending_permission = 0;
    g.perm_known_code = code;
    pthread_mutex_lock(&g.mutex);
    int64_t flags =
        _YEVyev__android__permission__result(g.app, code);
    pthread_mutex_unlock(&g.mutex);
    handle_flags(flags | YEV_FLAG_REDRAW);
}

JNIEXPORT void JNICALL
Java_com_yev_tasks_YevActivity_nativeFileResult(
    JNIEnv* env, jobject thiz, jint op, jint outcome,
    jstring text) {
    (void)thiz;
    if (!g.app) return;
    char* copy = jstring_dup(env, text);
    const char* safe = copy ? copy : "";
    if (strlen(safe) > YEV_FILE_MAX_BYTES) {
        outcome = YEV_OUTCOME_TOO_BIG;
        safe = "";
    }
    YevSeq* seq = yev_rt_string_from(safe, (int64_t)strlen(safe));
    pthread_mutex_lock(&g.mutex);
    int64_t flags =
        _YEVyev__android__file__result(g.app, op, outcome, seq);
    pthread_mutex_unlock(&g.mutex);
    free(copy);
    if (flags > 0) handle_flags(flags);
}

JNIEXPORT void JNICALL
Java_com_yev_tasks_YevActivity_nativeOsSettings(
    JNIEnv* env, jobject thiz, jint font_scale_milli,
    jint safe_l, jint safe_t, jint safe_r, jint safe_b,
    jint os_bits) {
    (void)env;
    (void)thiz;
    if (!g.app) {
        g.has_pending_os = 1;
        g.pending_os[0] = font_scale_milli;
        g.pending_os[1] = safe_l;
        g.pending_os[2] = safe_t;
        g.pending_os[3] = safe_r;
        g.pending_os[4] = safe_b;
        g.pending_os[5] = os_bits;
        return;
    }
    pthread_mutex_lock(&g.mutex);
    int64_t flags = _YEVyev__android__os__settings(
        g.app, font_scale_milli, safe_l, safe_t, safe_r, safe_b,
        os_bits);
    pthread_mutex_unlock(&g.mutex);
    handle_flags(flags);
}

JNIEXPORT jstring JNICALL
Java_com_yev_tasks_YevActivity_nativeA11yTree(JNIEnv* env,
                                              jobject thiz) {
    (void)thiz;
    if (!g.app) return (*env)->NewStringUTF(env, "");
    pthread_mutex_lock(&g.mutex);
    YevSeq* tree = _YEVyev__android__a11y__tree(g.app);
    char* copy = yev_string_dup(tree);
    pthread_mutex_unlock(&g.mutex);
    jstring result = (*env)->NewStringUTF(env, copy ? copy : "");
    free(copy);
    return result;
}

JNIEXPORT jboolean JNICALL
Java_com_yev_tasks_YevActivity_nativeA11yAction(
    JNIEnv* env, jobject thiz, jint index, jint android_action,
    jstring arg) {
    (void)thiz;
    if (!g.app) return JNI_FALSE;
    int action = yev_a11y_action_from_android(android_action);
    if (action == 0) return JNI_FALSE;
    int64_t flags;
    if (action == YEV_A11Y_SET_TEXT) {
        char* copy = jstring_dup(env, arg);
        const char* safe = copy ? copy : "";
        YevSeq* seq =
            yev_rt_string_from(safe, (int64_t)strlen(safe));
        pthread_mutex_lock(&g.mutex);
        flags = _YEVyev__android__a11y__set__text(g.app, index,
                                                  seq);
        pthread_mutex_unlock(&g.mutex);
        free(copy);
    } else {
        pthread_mutex_lock(&g.mutex);
        flags = _YEVyev__android__a11y__action(g.app, index,
                                               action);
        pthread_mutex_unlock(&g.mutex);
    }
    if (flags < 0) return JNI_FALSE;
    handle_flags(flags);
    return JNI_TRUE;
}

JNIEXPORT jstring JNICALL
Java_com_yev_tasks_YevActivity_nativeExportText(JNIEnv* env,
                                                jobject thiz) {
    (void)thiz;
    if (!g.app) return (*env)->NewStringUTF(env, "");
    pthread_mutex_lock(&g.mutex);
    YevSeq* text = _YEVyev__android__share__text(g.app);
    char* copy = yev_string_dup(text);
    pthread_mutex_unlock(&g.mutex);
    jstring result = (*env)->NewStringUTF(env, copy ? copy : "");
    free(copy);
    return result;
}

/* ---------- rendering ---------- */

/* Cap the YEV frame so a high-resolution panel cannot force an
 * unbounded pixel list; the blit scales nearest-neighbour to the
 * real window. Layout in YEV still uses the true dp size. */
static void frame_size(int win_w, int win_h, int* out_w, int* out_h) {
    const int max_dim = 1920;
    const int max_pixels = 1080 * 1920;
    int w = win_w;
    int h = win_h;
    while (w > max_dim || h > max_dim || w * h > max_pixels) {
        w = w * 3 / 4;
        h = h * 3 / 4;
    }
    *out_w = w > 0 ? w : 1;
    *out_h = h > 0 ? h : 1;
}

static void render_locked(void) {
    if (!g.window || !g.app) return;
    ANativeWindow_Buffer buffer;
    if (ANativeWindow_lock(g.window, &buffer, NULL) != 0) return;
    int fw, fh;
    frame_size(buffer.width, buffer.height, &fw, &fh);
    YevSeq* frame = _YEVyev__android__frame(g.app, fw, fh);
    if (frame && frame->ptr && frame->len >= (int64_t)fw * fh) {
        const int64_t* pixels = (const int64_t*)frame->ptr;
        for (int y = 0; y < buffer.height; y++) {
            /* Bilinear upscale (was nearest-neighbour, which
             * made text edges visibly blocky on device). */
            float fy = (y + 0.5f) * fh / buffer.height - 0.5f;
            int sy = (int)fy;
            float ty = fy - sy;
            if (sy < 0) { sy = 0; ty = 0; }
            if (sy > fh - 2) { sy = fh - 2; ty = 1; }
            if (fh < 2) { sy = 0; ty = 0; }
            for (int x = 0; x < buffer.width; x++) {
                float fx = (x + 0.5f) * fw / buffer.width - 0.5f;
                int sx = (int)fx;
                float tx = fx - sx;
                if (sx < 0) { sx = 0; tx = 0; }
                if (sx > fw - 2) { sx = fw - 2; tx = 1; }
                if (fw < 2) { sx = 0; tx = 0; }
                int dx = fw > 1 ? 1 : 0;
                int dy = fh > 1 ? fw : 0;
                int64_t p00 = pixels[sy * fw + sx];
                int64_t p10 = pixels[sy * fw + sx + dx];
                int64_t p01 = pixels[sy * fw + sx + dy];
                int64_t p11 = pixels[sy * fw + sx + dy + dx];
                int r = 0, gg = 0, b = 0;
                const int64_t ps[4] = {p00, p10, p01, p11};
                const float ws[4] = {(1 - tx) * (1 - ty),
                                     tx * (1 - ty),
                                     (1 - tx) * ty, tx * ty};
                for (int k = 0; k < 4; k++) {
                    int64_t rgb = ps[k] & 0xFFFFFF;
                    r += (int)(((rgb >> 16) & 0xFF) * ws[k]);
                    gg += (int)(((rgb >> 8) & 0xFF) * ws[k]);
                    b += (int)((rgb & 0xFF) * ws[k]);
                }
                if (buffer.format == WINDOW_FORMAT_RGB_565) {
                    uint16_t* row =
                        (uint16_t*)buffer.bits + y * buffer.stride;
                    row[x] = (uint16_t)(((r >> 3) << 11) |
                                        ((gg >> 2) << 5) | (b >> 3));
                } else {
                    /* RGBA_8888 / RGBX_8888: bytes R,G,B,A. */
                    uint32_t* row =
                        (uint32_t*)buffer.bits + y * buffer.stride;
                    row[x] = (uint32_t)r | ((uint32_t)gg << 8) |
                             ((uint32_t)b << 16) | 0xFF000000u;
                }
            }
        }
    }
    ANativeWindow_unlockAndPost(g.window);
}

/* ---------- input ---------- */

static int px_to_dp(float px) {
    int density = g.density_milli > 0 ? g.density_milli : 1000;
    return (int)(px * 1000.0f / (float)density);
}

static void handle_input_event(AInputEvent* event) {
    int32_t type = AInputEvent_getType(event);
    int64_t flags = 0;
    if (type == AINPUT_EVENT_TYPE_MOTION) {
        int32_t action =
            AMotionEvent_getAction(event) & AMOTION_EVENT_ACTION_MASK;
        int x = px_to_dp(AMotionEvent_getX(event, 0));
        int y = px_to_dp(AMotionEvent_getY(event, 0));
        pthread_mutex_lock(&g.mutex);
        if (action == AMOTION_EVENT_ACTION_DOWN) {
            flags = _YEVyev__android__touch(g.app, 0, x, y);
        } else if (action == AMOTION_EVENT_ACTION_UP ||
                   action == AMOTION_EVENT_ACTION_CANCEL) {
            flags = _YEVyev__android__touch(g.app, 1, x, y);
        } else if (action == AMOTION_EVENT_ACTION_MOVE) {
            flags = _YEVyev__android__touch(g.app, 2, x, y);
        }
        pthread_mutex_unlock(&g.mutex);
    } else if (type == AINPUT_EVENT_TYPE_KEY &&
               AKeyEvent_getAction(event) == AKEY_EVENT_ACTION_DOWN) {
        int32_t keycode = AKeyEvent_getKeyCode(event);
        /* The NDK exposes no unicode-char accessor and
         * NativeActivity has no InputConnection, so IME commit
         * text (e.g. Arabic from Gboard) cannot reach native
         * code. Hardware/soft keycodes are mapped to ASCII
         * here; Arabic entry uses the in-YEV on-screen
         * keyboard (yev_tasks.yev). Documented, not hidden. */
        int32_t unicode = 0;
        int shift = (AKeyEvent_getMetaState(event) &
                     AMETA_SHIFT_ON) != 0;
        if (keycode >= AKEYCODE_A && keycode <= AKEYCODE_Z) {
            unicode = (shift ? 'A' : 'a') + (keycode - AKEYCODE_A);
        } else if (keycode >= AKEYCODE_0 && keycode <= AKEYCODE_9) {
            unicode = '0' + (keycode - AKEYCODE_0);
        } else if (keycode == AKEYCODE_SPACE) {
            unicode = ' ';
        } else if (keycode == AKEYCODE_PERIOD) {
            unicode = '.';
        } else if (keycode == AKEYCODE_COMMA) {
            unicode = ',';
        } else if (keycode == AKEYCODE_MINUS) {
            unicode = '-';
        }
        pthread_mutex_lock(&g.mutex);
        if (keycode == AKEYCODE_DEL) {
            flags = _YEVyev__android__key(g.app, 8);
        } else if (keycode == AKEYCODE_ENTER ||
                   keycode == AKEYCODE_NUMPAD_ENTER) {
            flags = _YEVyev__android__key(g.app, 13);
        } else if (keycode == AKEYCODE_TAB) {
            flags = _YEVyev__android__key(g.app, 9);
        } else if (keycode == AKEYCODE_BACK ||
                   keycode == AKEYCODE_ESCAPE) {
            flags = _YEVyev__android__key(g.app, 27);
        } else if (unicode >= 32) {
            /* Encode the committed character as UTF-8 and hand
             * it to YEV as IME text (Arabic included). */
            char utf8[5];
            int n = 0;
            uint32_t cp = (uint32_t)unicode;
            if (cp < 0x80) {
                utf8[n++] = (char)cp;
            } else if (cp < 0x800) {
                utf8[n++] = (char)(0xC0 | (cp >> 6));
                utf8[n++] = (char)(0x80 | (cp & 0x3F));
            } else if (cp < 0x10000) {
                utf8[n++] = (char)(0xE0 | (cp >> 12));
                utf8[n++] = (char)(0x80 | ((cp >> 6) & 0x3F));
                utf8[n++] = (char)(0x80 | (cp & 0x3F));
            } else {
                utf8[n++] = (char)(0xF0 | (cp >> 18));
                utf8[n++] = (char)(0x80 | ((cp >> 12) & 0x3F));
                utf8[n++] = (char)(0x80 | ((cp >> 6) & 0x3F));
                utf8[n++] = (char)(0x80 | (cp & 0x3F));
            }
            utf8[n] = '\0';
            YevSeq* text = yev_rt_string_from(utf8, n);
            flags = _YEVyev__android__text(g.app, text);
        }
        pthread_mutex_unlock(&g.mutex);
    }
    if (flags) handle_flags(flags);
}

static void* bridge_thread(void* unused) {
    (void)unused;
    g.looper = ALooper_prepare(ALOOPER_PREPARE_ALLOW_NON_CALLBACKS);
    while (g.running) {
        pthread_mutex_lock(&g.mutex);
        if (g.input_queue && !g.input_attached) {
            AInputQueue_attachLooper(g.input_queue, g.looper, 1, NULL, NULL);
            g.input_attached = 1;
        }
        int should_render = g.dirty && g.window != NULL;
        if (should_render) {
            render_locked();
            g.dirty = 0;
        }
        AInputQueue* queue = g.input_queue;
        pthread_mutex_unlock(&g.mutex);

        int ident = ALooper_pollOnce(250, NULL, NULL, NULL);
        if (ident == 1 && queue) {
            AInputEvent* event = NULL;
            while (AInputQueue_getEvent(queue, &event) >= 0) {
                if (AInputQueue_preDispatchEvent(queue, event)) {
                    continue;
                }
                handle_input_event(event);
                AInputQueue_finishEvent(queue, event, 1);
            }
        }
    }
    return NULL;
}

/* ---------- configuration ---------- */

static void read_configuration(int* density_milli, int* rtl,
                               int* night) {
    *density_milli = 1000;
    *rtl = 0;
    *night = 0;
    AConfiguration* config = AConfiguration_new();
    if (!config) return;
    AConfiguration_fromAssetManager(config, g.activity->assetManager);
    int32_t dpi = AConfiguration_getDensity(config);
    if (dpi > 0) {
        *density_milli = dpi * 1000 / 160;
    }
    char language[3] = {0, 0, 0};
    AConfiguration_getLanguage(config, language);
    if ((language[0] == 'a' && language[1] == 'r') ||
        (language[0] == 'f' && language[1] == 'a') ||
        (language[0] == 'u' && language[1] == 'r') ||
        (language[0] == 'h' && language[1] == 'e') ||
        (language[0] == 'i' && language[1] == 'w')) {
        *rtl = 1;
    }
    if (AConfiguration_getUiModeNight(config) ==
        ACONFIGURATION_UI_MODE_NIGHT_YES) {
        *night = 1;
    }
    AConfiguration_delete(config);
}

static void resize_to_window(void) {
    if (!g.window || !g.app) return;
    int32_t w = ANativeWindow_getWidth(g.window);
    int32_t h = ANativeWindow_getHeight(g.window);
    if (w <= 0 || h <= 0) return;
    int density = g.density_milli > 0 ? g.density_milli : 1000;
    pthread_mutex_lock(&g.mutex);
    _YEVyev__android__resize(g.app, w * 1000 / density,
                             h * 1000 / density, density);
    g.dirty = 1;
    pthread_mutex_unlock(&g.mutex);
    if (g.looper) ALooper_wake(g.looper);
}

static void send_lifecycle(int code) {
    if (!g.app) return;
    pthread_mutex_lock(&g.mutex);
    int64_t flags = _YEVyev__android__lifecycle(g.app, code);
    pthread_mutex_unlock(&g.mutex);
    handle_flags(flags);
}

/* ---------- ANativeActivityCallbacks ---------- */

static void on_start(ANativeActivity* activity) {
    (void)activity;
    send_lifecycle(LC_START);
}
static void on_resume(ANativeActivity* activity) {
    (void)activity;
    send_lifecycle(LC_RESUME);
    poll_permission_result();
    /* Sensors are foreground-only; restart if still wanted. */
    refresh_sensors();
}
static void* on_save_instance_state(ANativeActivity* activity,
                                    size_t* out_size) {
    (void)activity;
    /* Durable state lives in the internal-storage file YEV
     * saves on pause/stop; the instance bundle only carries a
     * marker so a recreated activity knows state was saved. */
    char* state = (char*)malloc(16);
    if (!state) {
        *out_size = 0;
        return NULL;
    }
    memcpy(state, "YEVTASKS-STATE1", 16);
    *out_size = 16;
    pthread_mutex_lock(&g.mutex);
    if (g.app) {
        LOGI("saveInstanceState: state_info=%lld",
             (long long)_YEVyev__android__state__info(g.app));
    }
    pthread_mutex_unlock(&g.mutex);
    return state;
}
static void on_pause(ANativeActivity* activity) {
    (void)activity;
    stop_sensors();
    send_lifecycle(LC_PAUSE);
}
static void on_stop(ANativeActivity* activity) {
    (void)activity;
    stop_sensors();
    send_lifecycle(LC_STOP);
}
static void on_destroy(ANativeActivity* activity) {
    (void)activity;
    stop_sensors();
    send_lifecycle(LC_DESTROY);
    g.running = 0;
    if (g.looper) ALooper_wake(g.looper);
    if (g.thread_started) {
        pthread_join(g.thread, NULL);
        g.thread_started = 0;
    }
}
static void on_window_focus_changed(ANativeActivity* activity,
                                    int has_focus) {
    (void)activity;
    send_lifecycle(has_focus ? LC_FOCUS_GAINED : LC_FOCUS_LOST);
    if (has_focus) poll_permission_result();
}
static void on_window_created(ANativeActivity* activity,
                              ANativeWindow* window) {
    (void)activity;
    ANativeWindow_acquire(window);
    ANativeWindow_setBuffersGeometry(window, 0, 0,
                                     WINDOW_FORMAT_RGBA_8888);
    pthread_mutex_lock(&g.mutex);
    g.window = window;
    g.dirty = 1;
    pthread_mutex_unlock(&g.mutex);
    resize_to_window();
}
static void on_window_resized(ANativeActivity* activity,
                              ANativeWindow* window) {
    (void)activity;
    (void)window;
    resize_to_window();
}
static void on_window_redraw_needed(ANativeActivity* activity,
                                    ANativeWindow* window) {
    (void)activity;
    (void)window;
    pthread_mutex_lock(&g.mutex);
    g.dirty = 1;
    if (g.window) render_locked();
    g.dirty = 0;
    pthread_mutex_unlock(&g.mutex);
}
static void on_window_destroyed(ANativeActivity* activity,
                                ANativeWindow* window) {
    (void)activity;
    pthread_mutex_lock(&g.mutex);
    if (g.window == window) g.window = NULL;
    pthread_mutex_unlock(&g.mutex);
    ANativeWindow_release(window);
}
static void on_input_queue_created(ANativeActivity* activity,
                                   AInputQueue* queue) {
    (void)activity;
    pthread_mutex_lock(&g.mutex);
    g.input_queue = queue;
    g.input_attached = 0;
    pthread_mutex_unlock(&g.mutex);
    if (g.looper) ALooper_wake(g.looper);
}
static void on_input_queue_destroyed(ANativeActivity* activity,
                                     AInputQueue* queue) {
    (void)activity;
    pthread_mutex_lock(&g.mutex);
    if (g.input_queue == queue) {
        if (g.input_attached) AInputQueue_detachLooper(queue);
        g.input_queue = NULL;
        g.input_attached = 0;
    }
    pthread_mutex_unlock(&g.mutex);
}
static void on_content_rect_changed(ANativeActivity* activity,
                                    const ARect* rect) {
    (void)activity;
    (void)rect;
    resize_to_window();
}
static void on_configuration_changed(ANativeActivity* activity) {
    (void)activity;
    int density, rtl, night;
    read_configuration(&density, &rtl, &night);
    g.density_milli = density;
    send_lifecycle(LC_CONFIG_CHANGED);
    resize_to_window();
}
static void on_low_memory(ANativeActivity* activity) {
    (void)activity;
    send_lifecycle(LC_LOW_MEMORY);
}

void ANativeActivity_onCreate(ANativeActivity* activity, void* saved_state,
                              size_t saved_state_size) {
    /* First log line, before any YEV call: if a future
     * build dies on tap, logcat shows whether native entry
     * was reached at all (closure36-f). */
    LOGI("ANativeActivity_onCreate entered");
    memset(&g, 0, sizeof(g));
    pthread_mutex_init(&g.mutex, NULL);
    g.activity = activity;
    g.running = 1;
    g.perm_known_code = -1;

    /* Fill the framework-owned callback table in place. The
     * header forbids replacing activity->callbacks itself. */
    ANativeActivityCallbacks* cb = activity->callbacks;
    cb->onStart = on_start;
    cb->onResume = on_resume;
    cb->onSaveInstanceState = on_save_instance_state;
    cb->onPause = on_pause;
    cb->onStop = on_stop;
    cb->onDestroy = on_destroy;
    cb->onWindowFocusChanged = on_window_focus_changed;
    cb->onNativeWindowCreated = on_window_created;
    cb->onNativeWindowResized = on_window_resized;
    cb->onNativeWindowRedrawNeeded = on_window_redraw_needed;
    cb->onNativeWindowDestroyed = on_window_destroyed;
    cb->onInputQueueCreated = on_input_queue_created;
    cb->onInputQueueDestroyed = on_input_queue_destroyed;
    cb->onContentRectChanged = on_content_rect_changed;
    cb->onConfigurationChanged = on_configuration_changed;
    cb->onLowMemory = on_low_memory;

    int density, rtl, night;
    read_configuration(&density, &rtl, &night);
    g.density_milli = density;

    char state_path[1024];
    const char* internal = activity->internalDataPath;
    if (!internal) internal = ".";
    snprintf(g.internal_path, sizeof(g.internal_path), "%s",
             internal);
    snprintf(state_path, sizeof(state_path), "%s/yev_tasks_state.txt",
             internal);
    YevSeq* path = yev_rt_string_from(state_path,
                                      (int64_t)strlen(state_path));
    g.app = _YEVyev__android__create(path, 360, 640, density, rtl, night);
    LOGI("created: sdk=%d density_milli=%d rtl=%d night=%d "
         "saved_state=%zu state=%s",
         activity->sdkVersion, density, rtl, night, saved_state_size,
         state_path);
    (void)saved_state;

    char* uri = intent_data_uri();
    if (uri) {
        YevSeq* link = yev_rt_string_from(uri, (int64_t)strlen(uri));
        pthread_mutex_lock(&g.mutex);
        int64_t result = _YEVyev__android__deep__link(g.app, link);
        pthread_mutex_unlock(&g.mutex);
        LOGI("deep link %s -> %lld", uri, (long long)result);
        free(uri);
    }

    push_sensor_capabilities();
    push_adapter_facts();
    if (g.has_pending_os) {
        g.has_pending_os = 0;
        pthread_mutex_lock(&g.mutex);
        _YEVyev__android__os__settings(
            g.app, g.pending_os[0], g.pending_os[1],
            g.pending_os[2], g.pending_os[3], g.pending_os[4],
            g.pending_os[5]);
        pthread_mutex_unlock(&g.mutex);
    }
    if (g.pending_route || g.pending_shared) {
        char* route = g.pending_route;
        char* shared = g.pending_shared;
        g.pending_route = NULL;
        g.pending_shared = NULL;
        if (route && yev_notif_route_valid(route)) {
            char link_text[128];
            snprintf(link_text, sizeof(link_text),
                     "yevtasks://app%s", route);
            YevSeq* link = yev_rt_string_from(
                link_text, (int64_t)strlen(link_text));
            pthread_mutex_lock(&g.mutex);
            _YEVyev__android__deep__link(g.app, link);
            pthread_mutex_unlock(&g.mutex);
        }
        if (shared && shared[0] &&
            strlen(shared) <= YEV_SHARE_MAX_BYTES) {
            YevSeq* text = yev_rt_string_from(
                shared, (int64_t)strlen(shared));
            pthread_mutex_lock(&g.mutex);
            _YEVyev__android__shared__text(g.app, text);
            pthread_mutex_unlock(&g.mutex);
        }
        free(route);
        free(shared);
    }
    if (pthread_create(&g.thread, NULL, bridge_thread, NULL) == 0) {
        g.thread_started = 1;
    } else {
        LOGE("failed to start bridge thread");
    }
}
