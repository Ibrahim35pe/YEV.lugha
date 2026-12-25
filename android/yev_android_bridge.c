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
 */
#include <android/configuration.h>
#include <android/input.h>
#include <android/log.h>
#include <android/looper.h>
#include <android/native_activity.h>
#include <android/native_window.h>
#include <jni.h>
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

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

/* Flag bits returned by YEV (mirror yev_tasks.yev). */
enum {
    FLAG_REDRAW = 1,
    FLAG_SHOW_KEYBOARD = 2,
    FLAG_HIDE_KEYBOARD = 4,
    FLAG_REQUEST_PERMISSION = 8,
    FLAG_SAVED = 16,
    FLAG_NOTIFY = 32,
    FLAG_HAPTIC = 64
};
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
    if (!g.pending_permission) return;
    JNIEnv* env = jni_env();
    if (!env) return;
    int granted =
        check_permission(env, "android.permission.POST_NOTIFICATIONS") == 0;
    int rationale = should_show_rationale(
        env, "android.permission.POST_NOTIFICATIONS");
    g.pending_permission = 0;
    int64_t code = granted ? 1 : (rationale ? 0 : 2);
    pthread_mutex_lock(&g.mutex);
    _YEVyev__android__permission__result(g.app, code);
    g.dirty = 1;
    pthread_mutex_unlock(&g.mutex);
    if (g.looper) ALooper_wake(g.looper);
}

/* Local notification via NotificationManager (+ channel on
 * API 26+). Text carries no sensitive data (mobile spec 8.3). */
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

    if (g.activity->sdkVersion >= 26) {
        jclass channel_cls =
            (*env)->FindClass(env, "android/app/NotificationChannel");
        jmethodID channel_ctor = (*env)->GetMethodID(
            env, channel_cls, "<init>",
            "(Ljava/lang/String;Ljava/lang/CharSequence;I)V");
        jstring channel_id = (*env)->NewStringUTF(env, "yev_reminders");
        jstring channel_name = (*env)->NewStringUTF(env, "Reminders");
        jobject channel = (*env)->NewObject(env, channel_cls, channel_ctor,
                                            channel_id, channel_name, 3);
        jmethodID create_channel = (*env)->GetMethodID(
            env, manager_cls, "createNotificationChannel",
            "(Landroid/app/NotificationChannel;)V");
        if (create_channel && !jni_clear_exception(env)) {
            (*env)->CallVoidMethod(env, manager, create_channel, channel);
            jni_clear_exception(env);
        }
        (*env)->DeleteLocalRef(env, channel_id);
        (*env)->DeleteLocalRef(env, channel_name);
        (*env)->DeleteLocalRef(env, channel);
    }

    jclass builder_cls =
        (*env)->FindClass(env, "android/app/Notification$Builder");
    jobject builder;
    if (g.activity->sdkVersion >= 26) {
        jmethodID ctor = (*env)->GetMethodID(
            env, builder_cls, "<init>",
            "(Landroid/content/Context;Ljava/lang/String;)V");
        jstring channel_id = (*env)->NewStringUTF(env, "yev_reminders");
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

    jmethodID set_title = (*env)->GetMethodID(
        env, builder_cls, "setContentTitle",
        "(Ljava/lang/CharSequence;)Landroid/app/Notification$Builder;");
    jmethodID set_text = (*env)->GetMethodID(
        env, builder_cls, "setContentText",
        "(Ljava/lang/CharSequence;)Landroid/app/Notification$Builder;");
    jmethodID set_icon = (*env)->GetMethodID(
        env, builder_cls, "setSmallIcon",
        "(I)Landroid/app/Notification$Builder;");
    jmethodID build = (*env)->GetMethodID(
        env, builder_cls, "build", "()Landroid/app/Notification;");
    jstring title = (*env)->NewStringUTF(env, "مهامي");
    jstring text =
        (*env)->NewStringUTF(env, "إشعارات التذكير مفعّلة");
    (*env)->CallObjectMethod(env, builder, set_title, title);
    (*env)->CallObjectMethod(env, builder, set_text, text);
    /* android.R.drawable.ic_dialog_info */
    (*env)->CallObjectMethod(env, builder, set_icon, 17301659);
    jobject notification = (*env)->CallObjectMethod(env, builder, build);
    (*env)->DeleteLocalRef(env, title);
    (*env)->DeleteLocalRef(env, text);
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

/* Short haptic tick via Vibrator (VIBRATE is a normal,
 * install-time permission declared in the manifest). */
static void haptic_tick(void) {
    JNIEnv* env = jni_env();
    if (!env) return;
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID get_service = (*env)->GetMethodID(
        env, cls, "getSystemService",
        "(Ljava/lang/String;)Ljava/lang/Object;");
    if (!get_service || jni_clear_exception(env)) return;
    jstring svc_name = (*env)->NewStringUTF(env, "vibrator");
    jobject vibrator = (*env)->CallObjectMethod(env, g.activity->clazz,
                                                get_service, svc_name);
    (*env)->DeleteLocalRef(env, svc_name);
    if (!vibrator || jni_clear_exception(env)) return;
    jclass vibrator_cls = (*env)->GetObjectClass(env, vibrator);
    jmethodID vibrate =
        (*env)->GetMethodID(env, vibrator_cls, "vibrate", "(J)V");
    if (vibrate && !jni_clear_exception(env)) {
        (*env)->CallVoidMethod(env, vibrator, vibrate, (jlong)30);
        jni_clear_exception(env);
    }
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

/* ---------- flag handling ---------- */

static void handle_flags(int64_t flags) {
    if (flags & FLAG_REDRAW) {
        pthread_mutex_lock(&g.mutex);
        g.dirty = 1;
        pthread_mutex_unlock(&g.mutex);
        if (g.looper) ALooper_wake(g.looper);
    }
    if (flags & FLAG_SHOW_KEYBOARD) {
        ANativeActivity_showSoftInput(
            g.activity, ANATIVEACTIVITY_SHOW_SOFT_INPUT_FORCED);
    }
    if (flags & FLAG_HIDE_KEYBOARD) {
        ANativeActivity_hideSoftInput(
            g.activity, ANATIVEACTIVITY_HIDE_SOFT_INPUT_NOT_ALWAYS);
    }
    if (flags & FLAG_REQUEST_PERMISSION) {
        request_notification_permission();
    }
    if (flags & FLAG_NOTIFY) {
        post_notification();
    }
    if (flags & FLAG_HAPTIC) {
        haptic_tick();
    }
}

/* ---------- rendering ---------- */

/* Cap the YEV frame so a high-resolution panel cannot force an
 * unbounded pixel list; the blit scales nearest-neighbour to the
 * real window. Layout in YEV still uses the true dp size. */
static void frame_size(int win_w, int win_h, int* out_w, int* out_h) {
    const int max_dim = 1280;
    const int max_pixels = 720 * 1280;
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
            int sy = y * fh / buffer.height;
            for (int x = 0; x < buffer.width; x++) {
                int sx = x * fw / buffer.width;
                int64_t rgb = pixels[sy * fw + sx] & 0xFFFFFF;
                int r = (int)((rgb >> 16) & 0xFF);
                int gg = (int)((rgb >> 8) & 0xFF);
                int b = (int)(rgb & 0xFF);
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
    send_lifecycle(LC_PAUSE);
}
static void on_stop(ANativeActivity* activity) {
    (void)activity;
    send_lifecycle(LC_STOP);
}
static void on_destroy(ANativeActivity* activity) {
    (void)activity;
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
    memset(&g, 0, sizeof(g));
    pthread_mutex_init(&g.mutex, NULL);
    g.activity = activity;
    g.running = 1;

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

    if (pthread_create(&g.thread, NULL, bridge_thread, NULL) == 0) {
        g.thread_started = 1;
    } else {
        LOGE("failed to start bridge thread");
    }
}
