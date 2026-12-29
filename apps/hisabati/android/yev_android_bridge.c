/* YEV Android platform adapter (embedder).
 *
 * This is toolchain-internal platform glue, the same role the
 * Flutter engine shell plays for Dart: the app developer writes
 * only YEV (android/app/main.yev); this file adapts the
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
#include <fcntl.h>
#include <jni.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#include "yev_android_logic.h"

#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, "YEV", __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, "YEV", __VA_ARGS__)

/* ---------- crash self-report (closure43 addition) ----------
 * The user cannot read logcat. On a fatal signal this handler
 * writes "YEVCrash1 signal=<n> stage=<n>" to
 * <internal>/yev_crash.txt; on the next launch the YEV app
 * reads it and shows the reason on screen (Arabic) with a
 * dismiss button, so the user can screenshot it. Breadcrumb
 * stages (yev_android_logic.h YEV_STAGE_*) are updated at
 * startup milestones: entered, GC registration, app create,
 * window, first frame, running, input, lifecycle.
 *
 * Async-signal-safety: the handler only calls open, write,
 * lseek, ftruncate, fsync, close, sigaction, signal, raise
 * and _exit (all on the POSIX async-signal-safe list) plus
 * yev_crash_format (pure arithmetic, no libc). The path is
 * precomputed and the fd pre-opened at install time (no
 * O_TRUNC: an undismissed previous report survives until
 * the app reads it; dismiss truncates the file to empty,
 * which keeps the pre-opened fd valid). The handler also
 * re-opens by path, so even an externally deleted file is
 * recreated. SIGUSR2 is NOT touched (GC stop-the-world).
 *
 * Chaining: ART installs its own SIGSEGV handler for
 * implicit null checks and debuggerd handles SIGABRT; both
 * must keep working. The previous handler is called after
 * the record is written; if it returns (the fault was
 * handled, e.g. an implicit check), the record is cleared
 * again so no false report shows next launch. If it does
 * not return, or there was none, the default disposition is
 * restored and the signal re-raised so Android still shows
 * its crash dialog and writes a tombstone. */
static volatile sig_atomic_t crash_stage = YEV_STAGE_ENTERED;
/* closure52-d: the in-handler flag was a plain global.
 * ART's implicit-null-check SIGSEGVs are handled (the
 * previous handler returns) and are frequent; while one
 * thread was inside this handler for such a check, a real
 * crash on another thread saw the flag set and took the
 * re-entry path -- default disposition + raise + _exit
 * with NO crash record written and no chaining to
 * debuggerd -- and the first thread then cleared whatever
 * record existed. The record file is shared state, so
 * handler entry is now an atomic claim: a second thread
 * spins boundedly (an implicit check returns quickly),
 * then proceeds to write its record anyway rather than
 * dying unrecorded. Only the claim owner clears the
 * record / releases the claim. */
static _Atomic int crash_claimed;
static int crash_claim(void) {
    int expected = 0;
    if (atomic_compare_exchange_strong(&crash_claimed,
                                       &expected, 1)) {
        return 1;
    }
    for (int i = 0; i < 2000000; i++) {
        expected = 0;
        if (atomic_compare_exchange_strong(
                &crash_claimed, &expected, 1)) {
            return 1;
        }
    }
    return 0;
}
static void crash_release(void) {
    atomic_store(&crash_claimed, 0);
}
/* closure68-d: non-spinning claim for normal-context
 * record maintenance (see crash_clear_stale_record):
 * if a handler owns the claim, skip rather than wait
 * and then clear the record it is writing. */
static int crash_try_claim(void) {
    int expected = 0;
    return atomic_compare_exchange_strong(&crash_claimed,
                                          &expected, 1);
}
static volatile sig_atomic_t crash_installed = 0;
static int crash_fd = -1;
static char crash_path[1024];
/* closure68-d: identity (size + mtime) of the crash
 * record as found at first install in this process,
 * so the first posted frame can tell a previous
 * session's undismissed record from one written
 * during this session (see crash_clear_stale_record). */
static int crash_snapshot_valid = 0;
static off_t crash_snapshot_size = -1;
static struct timespec crash_snapshot_mtime;
static char crash_altstack[65536];
static struct sigaction crash_prev[32];

static void crash_set_stage(int stage) {
    crash_stage = stage;
}

/* closure54-d: write() may return short (interrupted /
 * partial); a truncated record parses as no crash. Loop
 * until done or a real error. Async-signal-safe. */
static void crash_write_all(int fd, const char* buf, int n) {
    int done_total = 0;
    while (done_total < n) {
        ssize_t done = write(fd, buf + done_total,
                             (size_t)(n - done_total));
        if (done <= 0) return;
        done_total += (int)done;
    }
}

static void crash_write_record(int signal_no) {
    char buf[64];
    int n = yev_crash_format(buf, (int)sizeof(buf), signal_no,
                             (int)crash_stage);
    if (n <= 0) return;
    int fd = -1;
    if (crash_path[0] != '\0') {
        fd = open(crash_path, O_WRONLY | O_CREAT | O_TRUNC,
                  0600);
    }
    if (fd < 0) fd = crash_fd;
    if (fd < 0) return;
    if (fd == crash_fd) {
        if (lseek(fd, 0, SEEK_SET) < 0) return;
    }
    crash_write_all(fd, buf, n);
    if (fd == crash_fd) {
        int truncated = ftruncate(fd, n);
        (void)truncated;
    }
    int synced = fsync(fd);
    (void)synced;
    if (fd != crash_fd) {
        int closed = close(fd);
        (void)closed;
    }
}

static void crash_clear_record(void) {
    int fd = -1;
    if (crash_path[0] != '\0') {
        /* closure54-d: mode bits without O_CREAT (fortify
         * diagnose_if); the file is only truncated here. */
        fd = open(crash_path, O_WRONLY | O_TRUNC);
    }
    if (fd < 0) fd = crash_fd;
    if (fd < 0) return;
    if (fd == crash_fd) {
        if (lseek(fd, 0, SEEK_SET) >= 0) {
            int truncated = ftruncate(fd, 0);
            (void)truncated;
        }
    }
    int synced = fsync(fd);
    (void)synced;
    if (fd != crash_fd) {
        int closed = close(fd);
        (void)closed;
    }
}

/* closure68-d: an undismissed record was cleared only
 * by the launcher dialog's Continue button. Entries
 * that bypass the launcher -- a deep link, a share, a
 * notification tap, all addressed to YevActivity
 * directly -- could run the app successfully for
 * days, and the next icon launch still showed the
 * old crash as "the app closed last time". Once a
 * usable frame has posted, startup demonstrably
 * survived, so a record byte-identical to the one
 * found at install is stale and is cleared here.
 * A record written during this session (size/mtime
 * changed: the Java uncaught handler, which does not
 * take the native claim) is kept, and the try-claim
 * keeps a concurrent native handler's record safe:
 * if it owns the claim, clearing is skipped and the
 * status quo (launcher dialog) applies. */
static void crash_clear_stale_record(void) {
    if (!crash_snapshot_valid || crash_snapshot_size <= 0 ||
        crash_path[0] == '\0') {
        return;
    }
    if (!crash_try_claim()) return;
    struct stat st;
    if (stat(crash_path, &st) == 0 &&
        st.st_size == crash_snapshot_size &&
        st.st_mtim.tv_sec == crash_snapshot_mtime.tv_sec &&
        st.st_mtim.tv_nsec == crash_snapshot_mtime.tv_nsec) {
        crash_clear_record();
    }
    crash_release();
}

static void crash_signal_handler(int sig, siginfo_t* info,
                                 void* ucontext) {
    /* Same-thread re-entry cannot happen for the handled
     * signals (they are masked in sa_mask while handling);
     * a concurrent thread waits for the claim above. If
     * the claim never frees (owner died mid-handler), this
     * thread still records and chains -- never the old
     * unrecorded _exit -- but does not clear the record
     * or release a claim it does not own. */
    int owner = crash_claim();
    crash_write_record(sig);
    if (sig >= 0 && sig < 32) {
        struct sigaction* prev = &crash_prev[sig];
        if ((prev->sa_flags & SA_SIGINFO) != 0 &&
            prev->sa_sigaction != NULL) {
            prev->sa_sigaction(sig, info, ucontext);
            /* Handled (e.g. ART implicit check): no crash. */
            if (owner) {
                crash_clear_record();
                crash_release();
            }
            return;
        }
        if (prev->sa_handler != NULL &&
            prev->sa_handler != SIG_DFL &&
            prev->sa_handler != SIG_IGN) {
            prev->sa_handler(sig);
            if (owner) {
                crash_clear_record();
                crash_release();
            }
            return;
        }
        if (prev->sa_handler == SIG_IGN) {
            /* closure54-d: the previous disposition was
             * ignore; falling through converted an ignored
             * signal into a fatal crash with a record. */
            if (owner) {
                crash_clear_record();
                crash_release();
            }
            return;
        }
    }
    signal(sig, SIG_DFL);
    raise(sig);
    _exit(128 + sig);
}

/* Install once per process (recreation only refreshes the
 * path/fd/stage; handlers and the alt stack stay). Called at
 * the very start of ANativeActivity_onCreate, before GC
 * registration, so even a startup abort is recorded. */
static void crash_install(const char* internal) {
    crash_stage = YEV_STAGE_ENTERED;
    if (!internal || internal[0] == '\0') internal = ".";
    /* closure52-d: recreation used to snprintf crash_path
     * and close/reopen crash_fd unconditionally, racing a
     * handler on another thread reading the path (torn
     * string -> record written to a wrong file) or using
     * the fd (closed, then reused by an unrelated open ->
     * record written into that file). The internal path
     * does not change for an app; only write it when it
     * actually differs, and keep the first pre-opened fd
     * for the process life (the handler reopens by path
     * first anyway; the fd is only a fallback). */
    char wanted[1024];
    snprintf(wanted, sizeof(wanted), "%s/yev_crash.txt",
             internal);
    if (strcmp(crash_path, wanted) != 0) {
        snprintf(crash_path, sizeof(crash_path), "%s",
                 wanted);
    }
    if (crash_fd < 0) {
        crash_fd = open(crash_path, O_WRONLY | O_CREAT, 0600);
    }
    if (!crash_installed) {
        /* closure68-d: snapshot the record this process
         * inherited (see crash_clear_stale_record).
         * After the pre-open above, so a first-ever
         * launch snapshots the empty file it created. */
        struct stat st;
        if (stat(crash_path, &st) == 0) {
            crash_snapshot_size = st.st_size;
            crash_snapshot_mtime = st.st_mtim;
            crash_snapshot_valid = 1;
        }
    }
    if (crash_installed) return;
    crash_installed = 1;
    stack_t alt;
    alt.ss_sp = crash_altstack;
    alt.ss_size = sizeof(crash_altstack);
    alt.ss_flags = 0;
    sigaltstack(&alt, NULL);
    static const int signals[] = {SIGSEGV, SIGABRT, SIGBUS,
                                  SIGILL, SIGFPE, SIGTRAP};
    for (size_t i = 0; i < sizeof(signals) / sizeof(signals[0]);
         i++) {
        int sig = signals[i];
        struct sigaction action;
        memset(&action, 0, sizeof(action));
        action.sa_sigaction = crash_signal_handler;
        sigemptyset(&action.sa_mask);
        /* closure44: block the other fatal signals while
         * handling one, so a second thread cannot re-enter
         * mid-write. */
        for (size_t j = 0;
             j < sizeof(signals) / sizeof(signals[0]); j++) {
            sigaddset(&action.sa_mask, signals[j]);
        }
        /* SA_ONSTACK: a stack-overflow SIGSEGV still gets a
         * usable stack. No SA_RESETHAND: chaining/clearing
         * above decides whether this was a real crash. */
        action.sa_flags = SA_SIGINFO | SA_ONSTACK;
        if (sigaction(sig, &action, &crash_prev[sig]) != 0) {
            memset(&crash_prev[sig], 0,
                   sizeof(crash_prev[sig]));
        }
    }
}

/* Normal-context record for runtime die/panic (signal 0):
 * same file/format, with a sanitised one-line message. */
static void crash_write_message(const char* message) {
    if (crash_path[0] == '\0' && crash_fd < 0) return;
    /* closure52-d: same claim as the signal handler, so a
     * handled implicit check on another thread cannot
     * clear this record between write and exit(101). The
     * claim is deliberately not released: die/panic exits
     * the process immediately after. */
    (void)crash_claim();
    char buf[256];
    int n = yev_crash_format(buf, (int)sizeof(buf), 0,
                             (int)crash_stage);
    if (n <= 0) return;
    /* Replace the trailing newline with " msg=...\n". */
    n--;
    static const char tag[] = " msg=";
    for (size_t i = 0; tag[i] != '\0' && n < 240; i++) {
        buf[n++] = tag[i];
    }
    if (message) {
        for (size_t i = 0; message[i] != '\0' && n < 240;
             i++) {
            char ch = message[i];
            if (ch == '\n' || ch == '\r') ch = ' ';
            buf[n++] = ch;
        }
    }
    buf[n++] = '\n';
    int fd = open(crash_path, O_WRONLY | O_CREAT | O_TRUNC,
                  0600);
    if (fd < 0) fd = crash_fd;
    if (fd < 0) return;
    if (fd == crash_fd) lseek(fd, 0, SEEK_SET);
    crash_write_all(fd, buf, n);
    if (fd == crash_fd) {
        int truncated = ftruncate(fd, n);
        (void)truncated;
    }
    int synced = fsync(fd);
    (void)synced;
    if (fd != crash_fd) close(fd);
}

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
extern void* yev_rt_alloc_zero(int64_t size);
/* GC thread registration (closure38-e). The YEV allocator
 * only collects when the allocating thread is registered:
 * yev_gc_collect skips collection when it cannot find the
 * caller's stack top, because it cannot scan that stack for
 * roots. A standalone executable registers its main thread
 * from _start (yev_gc_init_main), but a shared library has
 * no _start, so this bridge must register every long-lived
 * thread that calls YEV (main, bridge, sensor) itself.
 * Without it collection was skipped forever in libyev.so
 * and every rendered frame leaked ~30 MB of heap until
 * Android killed the process (the v1.2.3 exit on device). */
extern void yev_gc_spawn_begin(void);
extern void yev_gc_spawn_abort(void);
extern void yev_gc_thread_register(void* stack_top, void* root);
extern void yev_gc_thread_exit(void);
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
/* Media channel (optional): an app that wants sound
 * defines yev_android_tone_samples (List<Int> PCM16 mono)
 * and yev_android_tone_rate and returns YEV_FLAG_PLAY_TONE.
 * Weak symbols keep every older app linking and running
 * unchanged -- without them the flag is a no-op. */
extern YevSeq* _YEVyev__android__tone__samples(void* app)
    __attribute__((weak));
extern int64_t _YEVyev__android__tone__rate(void* app)
    __attribute__((weak));
/* Embedded media channel (optional, std/media_player.yev):
 * command queue out, state events in. Weak symbols keep
 * older apps linking unchanged. */
extern YevSeq* _YEVyev__android__media__command(void* app)
    __attribute__((weak));
extern int64_t _YEVyev__android__media__event(
    void* app, int64_t id, int64_t state,
    int64_t position_ms, int64_t duration_ms)
    __attribute__((weak));
/* Live-data poll (optional, std/live_api.yev): called on
 * every bridge loop pass (250 ms heartbeat, ~33 ms while
 * the animation loop runs) so an app can apply results
 * that arrive off the touch path -- a spawned HTTPS fetch
 * completing, a timeout expiring -- and answer with the
 * usual flag word (REDRAW / ANIMATE_START / ANIMATE_STOP).
 * Weak symbol: apps without it poll nothing. It must stay
 * cheap when idle; the YEV side is one try_recv. */
extern int64_t _YEVyev__android__poll__flags(void* app)
    __attribute__((weak));

/* Flag bits returned by YEV: YEV_FLAG_* in
 * yev_android_logic.h (mirror main.yev). */
/* Lifecycle codes sent to YEV (mirror main.yev). */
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
    /* closure49-d: serialises bridge-thread input draining
     * against on_input_queue_destroyed. The bridge used to
     * capture g.input_queue, unlock, poll up to 250 ms, then
     * drain the captured pointer; the framework frees the
     * queue after the destroyed callback returns, so a
     * destroy during the poll was a use-after-free. The
     * destroyed callback now waits on this mutex, and the
     * bridge revalidates the queue under it before draining.
     * Lock order: input_mutex -> mutex, never the reverse. */
    pthread_mutex_t input_mutex;
    /* closure49-d: single-active-pointer touch tracking
     * (yev_touch_decide) + coalesced MOVE. A drag flood used
     * to call YEV + handle_flags (JNI a11y notify, announce
     * poll) for every queued MOVE; only the latest position
     * before the next non-MOVE event / end of drain matters. */
    int active_pointer_id;
    int pending_move_valid;
    int pending_move_x;
    int pending_move_y;
    /* closure55-d: dirty/render_blocked/foreground/
     * pending_probe/density/night and the sensor
     * pending flags are written on the main (or JNI/
     * sensor) thread and read/cleared on the bridge
     * thread without a common lock: plain ints raced,
     * so a redraw or sensor refresh request could be
     * lost between the bridge's read and its clear
     * (stale/black window, sensors silently dead).
     * They are _Atomic now; the bridge claims the
     * sensor flags with atomic_exchange. */
    _Atomic int dirty;
    /* closure49-d: last render could not post a usable
     * frame (unwritable buffer / unusable YEV frame); retry
     * on the 250 ms heartbeat instead of spinning. */
    _Atomic int render_blocked;
    /* closure49-d: sensor refresh is deferred to the bridge
     * thread (see request_sensor_refresh); foreground gates
     * starting sensors from a deferred refresh that lands
     * after pause. */
    _Atomic int foreground;
    _Atomic int pending_sensor_refresh;
    /* closure50-d: main thread requests a sensor stop,
     * bridge thread performs the join (see
     * yev_sensor_lifecycle_decide). */
    _Atomic int pending_sensor_stop;
    /* closure50-d: capped input drain left events queued. */
    int input_backlog;
    _Atomic int density_milli;
    _Atomic int night;
    /* Window size reported by framework callbacks; applied to
     * YEV by the bridge thread so the main thread never blocks
     * on the render mutex (closure37: black screen + hang).
     * Packed into one atomic (w<<32 | h): two plain int stores
     * could be read torn (new height + old width after a
     * rotation), leaving a wrong-aspect layout that crops
     * until the next resize event (closure38-a). */
    _Atomic int64_t pending_size;
    /* closure53-d: written by handle_flags on any thread
     * (request_notification_permission) and by the shim
     * result on the main thread, read/cleared by
     * poll_permission_result on the main thread: plain
     * ints raced, so a result could be consumed twice or
     * a pending request lost. */
    _Atomic int pending_permission;
    _Atomic int pending_probe;
    /* Media animation loop (YEV_FLAG_ANIMATE_START/STOP):
     * while set, foregrounded and windowed, the bridge
     * thread redraws at ~30 fps so the app can show real
     * moving video frames from yev_android_frame. */
    _Atomic int animate;
    _Atomic int perm_known_code;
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
    /* closure57-d: transcoded shared/URI text may hold
     * NUL bytes; lengths travel with the slots. */
    int64_t pending_shared_len;
    int64_t pending_uri_len;
    /* closure54-d: a warm-intent URI arriving before the
     * app exists was freed and dropped, while route and
     * shared text were queued. Queue it the same way. */
    char* pending_uri;
    pthread_mutex_t mutex;
    /* closure50-d: serialises secure backup/restore.
     * handle_flags runs on bridge/main/sensor/JNI-worker
     * threads concurrently, and backup writes a fixed
     * "<path>.tmp": two concurrent backups interleaved
     * writes to the same tmp file and raced the rename,
     * corrupting the backup. Lock order:
     * secure_mutex -> mutex, never the reverse; the
     * restore follow-up flags are handled after this
     * mutex is released (they may re-request a backup). */
    pthread_mutex_t secure_mutex;
    /* GC root box: a YEV-heap object registered as the root
     * of every bridge thread. Slot 0 holds the app handle
     * (g.app itself lives in bridge .bss, which the
     * collector's .bss scan does not cover: that scan is
     * bounded by the generated code's yev_bss_start/end),
     * slot 1 holds a transient String being handed to YEV
     * from a JNI thread that may not be registered, slot 2
     * holds the frame being blitted while the bridge has
     * released g.mutex around ANativeWindow_lock
     * (closure50-d), so a collection on another thread
     * cannot free it mid-blit. */
    void** gc_root_box;
} Bridge;

static Bridge g;

/* Register the calling thread with the YEV GC using its
 * exact stack bounds, so the collector can scan this stack
 * for roots and stop this thread with its SIGUSR2
 * handshake while another thread collects. Registration is
 * idempotent per thread in the runtime (activity recreation
 * re-registers the main thread). spawn_begin/thread_register
 * are the runtime's pair: begin announces a thread that is
 * about to exist so collection skips until it registers. */
/* Stack top of the calling thread, or NULL. The main
 * thread must NOT use pthread_getattr_np: bionic's
 * implementation for the main thread re-reads
 * /proc/self/maps itself and SIGABRTs when that read or
 * parse fails (Chromium hit the same abort and reads the
 * maps itself for exactly this reason) — an immediate
 * exit on tap, before the app is even created, with no
 * chance to handle the error. Parse the maps here with a
 * graceful failure instead: find the mapping containing a
 * stack address and use its end as the scan bound. For
 * threads this bridge created, pthread_getattr_np reads
 * pthread state only and is safe. */
static void* current_stack_top(void) {
    volatile char marker = 0;
    uintptr_t sp = (uintptr_t)&marker;
    (void)marker;
    if (gettid() != getpid()) {
        pthread_attr_t attr;
        void* stack_addr = NULL;
        size_t stack_size = 0;
        if (pthread_getattr_np(pthread_self(), &attr) == 0) {
            pthread_attr_getstack(&attr, &stack_addr,
                                  &stack_size);
            pthread_attr_destroy(&attr);
        }
        if (stack_addr && stack_size != 0) {
            return (char*)stack_addr + stack_size;
        }
        /* Fall through to the maps parse. */
    }
    FILE* maps = fopen("/proc/self/maps", "r");
    if (!maps) return NULL;
    char line[512];
    void* top = NULL;
    while (fgets(line, sizeof(line), maps)) {
        unsigned long long lo = 0, hi = 0;
        char perms[8] = {0};
        if (sscanf(line, "%llx-%llx %7s", &lo, &hi,
                   perms) != 3) {
            continue;
        }
        if (perms[0] == 'r' && perms[1] == 'w' &&
            sp >= (uintptr_t)lo && sp < (uintptr_t)hi) {
            top = (void*)(uintptr_t)hi;
            break;
        }
    }
    fclose(maps);
    return top;
}

static void gc_register_current_thread(const char* who,
                                       int completes_spawn) {
    void* stack_top = current_stack_top();
    if (!stack_top) {
        LOGE("gc: no stack bounds for %s thread; "
             "collection will be skipped on it", who);
        if (completes_spawn) yev_gc_spawn_abort();
        return;
    }
    if (!completes_spawn) yev_gc_spawn_begin();
    yev_gc_thread_register(stack_top, g.gc_root_box);
    LOGI("gc: registered %s thread stack_top=%p", who,
         stack_top);
}

/* Transient GC root for a String created on a JNI thread
 * that may not be GC-registered: while slot 1 holds it,
 * a collection on another thread cannot free it. Caller
 * holds g.mutex (so only one transient root at a time). */
static void gc_set_transient_root(void* value) {
    if (g.gc_root_box) g.gc_root_box[1] = value;
}

/* Create a bridge-owned thread with a host-sized stack.
 * The bionic pthread default (1 MiB) is far below the
 * 8 MiB main/host stack YEV call chains are exercised on;
 * deep layout/text recursion could overflow it and exit
 * with SIGSEGV long before the runtime depth guard. */
static int create_bridge_thread(pthread_t* thread,
                                void* (*start)(void*)) {
    pthread_attr_t attr;
    /* closure54-d: init/setstacksize failures were
     * ignored, silently spawning the bridge/sensor thread
     * on bionic's 1 MiB default -- the overflow the 8 MiB
     * stack exists to prevent (same class as the runtime
     * spawn fix in closure53-d). Fail instead; callers
     * already handle a failed create. */
    if (pthread_attr_init(&attr) != 0) return -1;
    if (pthread_attr_setstacksize(&attr,
                                  8 * 1024 * 1024) != 0) {
        pthread_attr_destroy(&attr);
        return -1;
    }
    /* closure42: the spawner announces the thread before
     * it exists, so a collection cannot run while the new
     * thread holds YEV pointers but is not yet registered
     * (the child used to announce itself, too late). The
     * child's registration completes the spawn; on create
     * failure the announcement is aborted here. */
    yev_gc_spawn_begin();
    int result = pthread_create(thread, &attr, start, NULL);
    pthread_attr_destroy(&attr);
    if (result != 0) yev_gc_spawn_abort();
    return result;
}

/* ---------- JNI helpers (exceptions cleared, never fatal) ---------- */

/* Set only on threads this bridge attached itself (bridge,
 * sensor): those must DetachCurrentThread before exiting or
 * ART keeps the thread's JNI local-reference table (and, on
 * some versions, aborts the exiting thread). Threads the JVM
 * attached (main, shim callbacks) never set it and must not
 * detach. Local refs created on an attached thread are NOT
 * freed when the native call returns -- there is no returning
 * Java frame -- so every helper below deletes each local ref
 * it creates, on every path (closure39-c: call_activity_void
 * runs per redraw and leaked its jclass each time). */
static _Thread_local int jni_attached_by_bridge;

static JNIEnv* jni_env(void) {
    if (!g.activity || !g.activity->vm) return NULL;
    JNIEnv* env = NULL;
    JavaVM* vm = g.activity->vm;
    if ((*vm)->GetEnv(vm, (void**)&env, JNI_VERSION_1_6) != JNI_OK) {
        if ((*vm)->AttachCurrentThread(vm, &env, NULL) != JNI_OK) {
            return NULL;
        }
        jni_attached_by_bridge = 1;
    }
    return env;
}

static void jni_detach_current_thread(void) {
    if (!jni_attached_by_bridge) return;
    jni_attached_by_bridge = 0;
    if (g.activity && g.activity->vm) {
        (*g.activity->vm)->DetachCurrentThread(g.activity->vm);
    }
}

/* Runtime fatal/panic sink (closure39-c). The libc runtimes
 * (runtime/yev_rt.s, runtime/yev_rt_aarch64.s) weak-reference
 * these two symbols and call them, when present, before the
 * fprintf(stderr) + exit(101) they always did: on Android
 * stderr goes nowhere visible, so a YEV panic/die left no
 * trace in logcat. On host builds the weak symbols resolve
 * to NULL and behaviour is unchanged. The message is the
 * runtime's own (panic text is app data the app itself
 * raised; it is logged at FATAL like a native crash). */
void yev_rt_android_log_die(const char* message) {
    crash_write_message(message ? message : "runtime die");
    __android_log_print(ANDROID_LOG_FATAL, "YEV", "yev: %s",
                        message ? message : "(null)");
}

void yev_rt_android_log_panic(const char* bytes, int64_t len) {
    if (!bytes || len < 0) len = 0;
    {
        char message[160];
        int64_t shown = len > 150 ? 150 : len;
        memcpy(message, bytes ? bytes : "", (size_t)shown);
        message[shown] = '\0';
        crash_write_message(message);
    }
    /* closure55-d: %.*s takes an int precision; a len
     * above INT_MAX truncated to a negative precision,
     * which printf reads as "print to the NUL" -- bytes
     * is a YEV string, not NUL-terminated, so the log
     * call over-read. Cap the shown length like the
     * crash record above. */
    __android_log_print(ANDROID_LOG_FATAL, "YEV",
                        "yev panic: %.*s",
                        (int)(len > 512 ? 512 : len),
                        bytes ? bytes : "");
}

/* closure55-d: spawned-task thread start hook (the
 * AArch64 runtime weak-references this symbol and calls
 * it first in every task thread). Main/bridge/sensor
 * threads install their own signal alt stack so the
 * SA_ONSTACK crash handler can run after a stack
 * overflow; task threads had none, so an overflow there
 * faulted inside the handler and died with no crash
 * record. The buffer is per-thread heap, released by
 * the TLS destructor at thread exit (after the alt
 * stack is disabled); failure to allocate just leaves
 * the thread as it was. */
static pthread_key_t altstack_key;
static pthread_once_t altstack_key_once = PTHREAD_ONCE_INIT;

static void altstack_release(void* buffer) {
    stack_t alt;
    alt.ss_sp = NULL;
    alt.ss_size = 0;
    alt.ss_flags = SS_DISABLE;
    sigaltstack(&alt, NULL);
    free(buffer);
}

static int altstack_key_ok;

static void altstack_key_create(void) {
    altstack_key_ok =
        pthread_key_create(&altstack_key,
                           altstack_release) == 0;
}

void yev_rt_android_thread_start(void) {
    if (pthread_once(&altstack_key_once,
                     altstack_key_create) != 0 ||
        !altstack_key_ok) {
        return;
    }
    if (pthread_getspecific(altstack_key) != NULL) return;
    char* buffer = (char*)malloc(65536);
    if (!buffer) return;
    if (pthread_setspecific(altstack_key, buffer) != 0) {
        free(buffer);
        return;
    }
    stack_t alt;
    alt.ss_sp = buffer;
    alt.ss_size = 65536;
    alt.ss_flags = 0;
    if (sigaltstack(&alt, NULL) != 0) {
        pthread_setspecific(altstack_key, NULL);
        free(buffer);
    }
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
    /* closure52-d: len was trusted unbounded -- malloc
     * (len+1) wraps for a corrupt/huge len, and a legit
     * but enormous share/export/a11y string was copied
     * whole (then again by NewStringUTF) with no cap,
     * unlike every inbound string (closure51-d). 64 MiB
     * is far above the 16 MiB file cap and any semantic
     * tree; above it the copy is refused, not truncated
     * silently into a wrong export. */
    if (!seq || !seq->ptr || seq->len < 0 ||
        seq->len > 64 * 1024 * 1024) {
        return NULL;
    }
    char* copy = (char*)malloc((size_t)seq->len + 1);
    if (!copy) return NULL;
    memcpy(copy, seq->ptr, (size_t)seq->len);
    copy[seq->len] = '\0';
    return copy;
}

/* closure54-d: exact-length variant. The secure-backup
 * payload was measured with strlen after yev_string_dup,
 * so a payload containing an embedded NUL was silently
 * truncated before encryption and restored truncated,
 * with an OK outcome both times. */
static char* yev_string_dup_len(YevSeq* seq, int64_t* out_len) {
    *out_len = 0;
    char* copy = yev_string_dup(seq);
    if (copy) *out_len = seq->len;
    return copy;
}

/* closure57-d: GetStringUTFChars returns JNI *modified*
 * UTF-8 (emoji as CESU-8 surrogate bytes, NUL as C0 80);
 * YEV strings are standard UTF-8. Transcode on the way in
 * and report the exact length (the result may contain NUL
 * bytes, so strlen would truncate it). */
static char* jstring_dup_len(JNIEnv* env, jstring value,
                             int64_t* out_len) {
    *out_len = 0;
    if (!value) return NULL;
    const char* utf = (*env)->GetStringUTFChars(env, value, NULL);
    if (!utf) {
        jni_clear_exception(env);
        return NULL;
    }
    char* copy = strdup(utf);
    (*env)->ReleaseStringUTFChars(env, value, utf);
    if (!copy) return NULL;
    *out_len = yev_modified_utf8_to_utf8_inplace(
        copy, (int64_t)strlen(copy));
    copy[*out_len] = '\0';
    return copy;
}

/* closure57-d: standard UTF-8 (YEV) -> jstring through
 * modified UTF-8, exact length in (embedded NUL and
 * supplementary characters survive; invalid bytes become
 * U+FFFD instead of reaching NewStringUTF raw). */
static jstring jstring_from_utf8(JNIEnv* env, const char* text,
                                 int64_t len) {
    if (!text) {
        text = "";
        len = 0;
    }
    int64_t need = yev_utf8_to_modified_utf8(text, len,
                                             NULL, 0);
    char* modified = (char*)malloc((size_t)need + 1);
    if (!modified) return NULL;
    yev_utf8_to_modified_utf8(text, len, modified, need);
    modified[need] = '\0';
    jstring result = (*env)->NewStringUTF(env, modified);
    free(modified);
    jni_clear_exception(env);
    return result;
}

/* closure51-d: capped variant for externally supplied
 * strings (shared text, deep-link URI, picked file,
 * a11y set-text). The old path strdup'd first and checked
 * the cap after, so a multi-megabyte share/file string
 * was fully copied (twice: UTF chars + strdup) before
 * rejection -- an OOM lever any sender app could pull.
 * Returns NULL with *too_big set when over the cap,
 * without copying. */
static char* jstring_dup_capped_len(JNIEnv* env, jstring value,
                                    int64_t cap, int* too_big,
                                    int64_t* out_len) {
    *too_big = 0;
    *out_len = 0;
    if (!value) return NULL;
    jsize len = (*env)->GetStringUTFLength(env, value);
    if (jni_clear_exception(env) || len < 0) return NULL;
    if ((int64_t)len > cap) {
        *too_big = 1;
        return NULL;
    }
    return jstring_dup_len(env, value, out_len);
}

static char* jstring_dup_capped(JNIEnv* env, jstring value,
                                int64_t cap, int* too_big) {
    int64_t len;
    return jstring_dup_capped_len(env, value, cap, too_big,
                                  &len);
}

/* closure51-d: a shim callback from a destroyed activity
 * instance (import/export worker finishing after rotation,
 * a queued runOnUiThread) must not act on the recreated
 * instance's app: it delivered the old instance's file /
 * intent into the new one, and the pending-route path
 * accepted it even with no live activity at all. Once an
 * instance has been destroyed, pending (pre-create)
 * delivery is closed: the Java shim only calls native
 * after super.onCreate, which creates the native side
 * synchronously, so no legitimate caller needs it then. */
static _Atomic int bridge_ever_destroyed;

static int jni_from_live_activity(JNIEnv* env, jobject thiz) {
    if (g.activity && g.activity->clazz) {
        return (*env)->IsSameObject(env, thiz,
                                    g.activity->clazz) ==
               JNI_TRUE;
    }
    return !atomic_load(&bridge_ever_destroyed);
}

/* Call a no-arg void method on the activity shim. Missing
 * method (plain NativeActivity) is not an error. */
static void call_activity_void(const char* method) {
    JNIEnv* env = jni_env();
    if (!env || !g.activity || !g.activity->clazz) return;
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID mid = cls
        ? (*env)->GetMethodID(env, cls, method, "()V") : NULL;
    (*env)->DeleteLocalRef(env, cls);
    if (!mid || jni_clear_exception(env)) return;
    (*env)->CallVoidMethod(env, g.activity->clazz, mid);
    jni_clear_exception(env);
}

/* closure63-d: int-arg variant (yevAdjustVolume). */
static void call_activity_int(const char* method, int value) {
    JNIEnv* env = jni_env();
    if (!env || !g.activity || !g.activity->clazz) return;
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID mid = cls
        ? (*env)->GetMethodID(env, cls, method, "(I)V") : NULL;
    (*env)->DeleteLocalRef(env, cls);
    if (!mid || jni_clear_exception(env)) return;
    (*env)->CallVoidMethod(env, g.activity->clazz, mid,
                           (jint)value);
    jni_clear_exception(env);
}

static void call_activity_string_len(const char* method,
                                     const char* value,
                                     int64_t len) {
    JNIEnv* env = jni_env();
    if (!env || !g.activity || !g.activity->clazz) return;
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID mid = cls ? (*env)->GetMethodID(
        env, cls, method, "(Ljava/lang/String;)V") : NULL;
    (*env)->DeleteLocalRef(env, cls);
    if (!mid || jni_clear_exception(env)) return;
    jstring text = jstring_from_utf8(env, value, len);
    if (text) {
        (*env)->CallVoidMethod(env, g.activity->clazz, mid, text);
    }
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
        YevSeq* message = g.app
            ? _YEVyev__android__poll__announcement(g.app)
            : NULL;
        int64_t len = 0;
        char* copy = yev_string_dup_len(message, &len);
        pthread_mutex_unlock(&g.mutex);
        if (!copy) return;
        if (len == 0) {
            /* closure60-d: an empty announcement queued
             * ahead of real ones stopped the drain, so
             * later announcements sat unsaid until the
             * next flag word. Poll also returns "" for
             * none, which cannot be told apart here;
             * continuing is safe because the batch is
             * bounded at 8 cheap polls. */
            free(copy);
            continue;
        }
        call_activity_string_len("yevAnnounce", copy, len);
        free(copy);
    }
}

/* Permission check -> 0 granted, -1 denied
 * (PackageManager.PERMISSION_DENIED), -2 unknown (JNI
 * failure). closure57-d: denied and JNI failure both
 * returned -1, so poll_permission_result treated every
 * denial as "unknown" and a grant revoked in Settings
 * never synced back to the broker. Also,
 * Activity.checkSelfPermission is API 23+ and minSdk is
 * 21: on API 21-22 GetMethodID failed, every check read
 * unknown, and install-time grants (the only kind there)
 * never reached the adapter facts. PackageManager
 * .checkPermission(perm, package) exists since API 1 and
 * is the pre-23 path. */
static int check_permission(JNIEnv* env, const char* permission) {
    if (!env || !g.activity || !g.activity->clazz || !permission) {
        return -2;
    }
    jstring name = (*env)->NewStringUTF(env, permission);
    if (!name) {
        jni_clear_exception(env);
        return -2;
    }
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jint result;
    if (g.activity->sdkVersion >= 23) {
        jmethodID mid = cls ? (*env)->GetMethodID(
            env, cls, "checkSelfPermission",
            "(Ljava/lang/String;)I") : NULL;
        if (!mid || jni_clear_exception(env)) {
            (*env)->DeleteLocalRef(env, cls);
            (*env)->DeleteLocalRef(env, name);
            return -2;
        }
        result = (*env)->CallIntMethod(env, g.activity->clazz,
                                       mid, name);
    } else {
        jmethodID get_pm = cls ? (*env)->GetMethodID(
            env, cls, "getPackageManager",
            "()Landroid/content/pm/PackageManager;") : NULL;
        jmethodID get_pkg = cls ? (*env)->GetMethodID(
            env, cls, "getPackageName",
            "()Ljava/lang/String;") : NULL;
        jobject pm = (get_pm && !jni_clear_exception(env))
            ? (*env)->CallObjectMethod(env, g.activity->clazz,
                                       get_pm)
            : NULL;
        jstring pkg = (get_pkg && !jni_clear_exception(env))
            ? (jstring)(*env)->CallObjectMethod(
                  env, g.activity->clazz, get_pkg)
            : NULL;
        jclass pm_cls = pm ? (*env)->GetObjectClass(env, pm)
                           : NULL;
        jmethodID check = pm_cls ? (*env)->GetMethodID(
            env, pm_cls, "checkPermission",
            "(Ljava/lang/String;Ljava/lang/String;)I") : NULL;
        (*env)->DeleteLocalRef(env, pm_cls);
        if (!pm || !pkg || !check
                || jni_clear_exception(env)) {
            (*env)->DeleteLocalRef(env, pm);
            (*env)->DeleteLocalRef(env, pkg);
            (*env)->DeleteLocalRef(env, cls);
            (*env)->DeleteLocalRef(env, name);
            return -2;
        }
        result = (*env)->CallIntMethod(env, pm, check, name,
                                       pkg);
        (*env)->DeleteLocalRef(env, pm);
        (*env)->DeleteLocalRef(env, pkg);
    }
    (*env)->DeleteLocalRef(env, cls);
    (*env)->DeleteLocalRef(env, name);
    if (jni_clear_exception(env)) return -2;
    return (int)result;
}

/* Activity.shouldShowRequestPermissionRationale(String) -> bool. */
static int should_show_rationale(JNIEnv* env, const char* permission) {
    if (!env || !g.activity || !g.activity->clazz || !permission) {
        return 0;
    }
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID mid = cls ? (*env)->GetMethodID(
        env, cls, "shouldShowRequestPermissionRationale",
        "(Ljava/lang/String;)Z") : NULL;
    (*env)->DeleteLocalRef(env, cls);
    if (!mid || jni_clear_exception(env)) return 0;
    jstring name = (*env)->NewStringUTF(env, permission);
    if (!name) {
        jni_clear_exception(env);
        return 0;
    }
    jboolean result =
        (*env)->CallBooleanMethod(env, g.activity->clazz, mid, name);
    (*env)->DeleteLocalRef(env, name);
    if (jni_clear_exception(env)) return 0;
    return result == JNI_TRUE;
}

/* closure58-d: pre-API-33 notification truth (see
 * yev_notif_pre33_state in the logic header).
 * NotificationManager.areNotificationsEnabled() is
 * API 24+ (verified in the SDK api-versions.xml);
 * API 21-23 read the same fact through AppOpsManager
 * OP_POST_NOTIFICATION (the NotificationManagerCompat
 * route). On any JNI failure the answer is
 * unknown (-1) and nothing is synced or delivered --
 * the old code fabricated "granted" on request while
 * the poll read the nonexistent POST_NOTIFICATIONS
 * permission as not-asked, so notifications disabled
 * in Settings still read as on and every post was
 * silently dropped by the system.
 * Returns 1 enabled, 0 disabled, -1 unknown. */
static int notifications_enabled(JNIEnv* env) {
    if (!env || !g.activity || !g.activity->clazz) {
        return -1;
    }
    if (g.activity->sdkVersion < 24) {
        /* AppOpsManager.checkOpNoThrow(
         * OP_POST_NOTIFICATION=11, myUid, package)
         * == MODE_ALLOWED(0). */
        jclass cls = (*env)->GetObjectClass(
            env, g.activity->clazz);
        jmethodID get_service = cls ? (*env)->GetMethodID(
            env, cls, "getSystemService",
            "(Ljava/lang/String;)Ljava/lang/Object;") : NULL;
        jmethodID get_pkg = cls ? (*env)->GetMethodID(
            env, cls, "getPackageName",
            "()Ljava/lang/String;") : NULL;
        (*env)->DeleteLocalRef(env, cls);
        jstring svc_name =
            (*env)->NewStringUTF(env, "appops");
        jobject appops = (get_service && svc_name
                && !jni_clear_exception(env))
            ? (*env)->CallObjectMethod(env,
                  g.activity->clazz, get_service, svc_name)
            : NULL;
        (*env)->DeleteLocalRef(env, svc_name);
        jstring pkg = (get_pkg && !jni_clear_exception(env))
            ? (jstring)(*env)->CallObjectMethod(
                  env, g.activity->clazz, get_pkg)
            : NULL;
        jclass appops_cls = appops
            ? (*env)->GetObjectClass(env, appops) : NULL;
        jmethodID check_op = appops_cls
            ? (*env)->GetMethodID(env, appops_cls,
                  "checkOpNoThrow",
                  "(IILjava/lang/String;)I")
            : NULL;
        (*env)->DeleteLocalRef(env, appops_cls);
        jclass process_cls = (*env)->FindClass(
            env, "android/os/Process");
        jmethodID my_uid = process_cls
            ? (*env)->GetStaticMethodID(env, process_cls,
                  "myUid", "()I")
            : NULL;
        if (!appops || !pkg || !check_op || !my_uid
                || jni_clear_exception(env)) {
            (*env)->DeleteLocalRef(env, process_cls);
            (*env)->DeleteLocalRef(env, appops);
            (*env)->DeleteLocalRef(env, pkg);
            return -1;
        }
        jint uid = (*env)->CallStaticIntMethod(
            env, process_cls, my_uid);
        (*env)->DeleteLocalRef(env, process_cls);
        if (jni_clear_exception(env)) {
            (*env)->DeleteLocalRef(env, appops);
            (*env)->DeleteLocalRef(env, pkg);
            return -1;
        }
        jint mode = (*env)->CallIntMethod(
            env, appops, check_op, 11, uid, pkg);
        (*env)->DeleteLocalRef(env, appops);
        (*env)->DeleteLocalRef(env, pkg);
        if (jni_clear_exception(env)) return -1;
        return mode == 0 ? 1 : 0;
    }
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID get_service = cls ? (*env)->GetMethodID(
        env, cls, "getSystemService",
        "(Ljava/lang/String;)Ljava/lang/Object;") : NULL;
    (*env)->DeleteLocalRef(env, cls);
    if (!get_service || jni_clear_exception(env)) return -1;
    jstring svc_name = (*env)->NewStringUTF(env, "notification");
    jobject manager = svc_name ? (*env)->CallObjectMethod(
        env, g.activity->clazz, get_service, svc_name) : NULL;
    (*env)->DeleteLocalRef(env, svc_name);
    if (!manager || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, manager);
        return -1;
    }
    jclass manager_cls = (*env)->GetObjectClass(env, manager);
    jmethodID are_enabled = manager_cls ? (*env)->GetMethodID(
        env, manager_cls, "areNotificationsEnabled", "()Z")
        : NULL;
    (*env)->DeleteLocalRef(env, manager_cls);
    if (!are_enabled || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, manager);
        return -1;
    }
    jboolean enabled = (*env)->CallBooleanMethod(
        env, manager, are_enabled);
    (*env)->DeleteLocalRef(env, manager);
    if (jni_clear_exception(env)) return -1;
    return enabled == JNI_TRUE ? 1 : 0;
}

/* Real OS runtime-permission prompt via
 * Activity.requestPermissions(String[], int). NativeActivity
 * delivers no result callback to native code, so the outcome is
 * read back with checkSelfPermission when focus returns (see
 * poll_permission_result). This is the platform truth, surfaced
 * to YEV as an explicit input, not hidden. */
static void request_notification_permission(void) {
    if (!g.activity || !g.app) return;
    if (g.activity->sdkVersion < 33) {
        /* POST_NOTIFICATIONS is a runtime permission only
         * from API 33. closure58-d: before that there is
         * no prompt to show, but "granted at install
         * time" was fabricated -- the user may have
         * turned the app's notifications off in Settings.
         * Report the areNotificationsEnabled() truth;
         * unknown (JNI failure) delivers
         * nothing instead of inventing a grant. */
        JNIEnv* pre_env = jni_env();
        int enabled = pre_env
            ? notifications_enabled(pre_env) : -1;
        int result = yev_notif_pre33_result(enabled >= 0,
                                            enabled == 1);
        if (result < 0) return;
        g.perm_known_code =
            yev_permission_state_from_result(result);
        pthread_mutex_lock(&g.mutex);
        int64_t flags = g.app
            ? _YEVyev__android__permission__result(g.app,
                                                   result)
            : 0;
        g.dirty = 1;
        pthread_mutex_unlock(&g.mutex);
        /* closure54-d: follow flags were discarded here and
         * in the already-granted path below; a granted
         * result returns REDRAW|NOTIFY, so the notification
         * the user just enabled never posted. Mask the
         * request bit so a re-ask cannot recurse. */
        handle_flags(flags & ~YEV_FLAG_REQUEST_PERMISSION);
        return;
    }
    JNIEnv* env = jni_env();
    if (!env) return;
    if (check_permission(env, "android.permission.POST_NOTIFICATIONS") == 0) {
        /* closure59-d: this was the one permission-result
         * delivery that did not record the known state
         * (pre-33, shim-result and poll paths all do).
         * With a stale denied-forever code left behind, a
         * later revocation in Settings computed the same
         * code in poll_permission_result and was swallowed
         * as "unchanged": the broker kept reporting
         * granted after the user turned notifications
         * off. */
        g.perm_known_code = 1;
        pthread_mutex_lock(&g.mutex);
        int64_t flags = g.app
            ? _YEVyev__android__permission__result(g.app, 1) : 0;
        g.dirty = 1;
        pthread_mutex_unlock(&g.mutex);
        handle_flags(flags & ~YEV_FLAG_REQUEST_PERMISSION);
        return;
    }
    jclass string_cls = (*env)->FindClass(env, "java/lang/String");
    jobjectArray perms = string_cls
        ? (*env)->NewObjectArray(env, 1, string_cls, NULL) : NULL;
    (*env)->DeleteLocalRef(env, string_cls);
    jstring name =
        (*env)->NewStringUTF(env, "android.permission.POST_NOTIFICATIONS");
    if (perms && name) {
        (*env)->SetObjectArrayElement(env, perms, 0, name);
    }
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID mid = cls ? (*env)->GetMethodID(
        env, cls, "requestPermissions",
        "([Ljava/lang/String;I)V") : NULL;
    (*env)->DeleteLocalRef(env, cls);
    if (perms && name && mid && !jni_clear_exception(env)) {
        g.pending_permission = 1;
        (*env)->CallVoidMethod(env, g.activity->clazz, mid, perms, 1001);
        if (jni_clear_exception(env)) {
            /* closure54-d: the prompt never launched
             * (activity finishing); a stale pending flag
             * made the next focus poll fabricate a result
             * for a request the user never saw. */
            g.pending_permission = 0;
        }
    } else {
        jni_clear_exception(env);
    }
    (*env)->DeleteLocalRef(env, name);
    (*env)->DeleteLocalRef(env, perms);
}

static void poll_permission_result(void) {
    JNIEnv* env = jni_env();
    if (!env || !g.app) return;
    if (g.activity && g.activity->sdkVersion < 33) {
        /* closure58-d: no POST_NOTIFICATIONS permission
         * exists pre-33; sync the notifications-enabled
         * truth instead (see notifications_enabled).
         * The old poll read the nonexistent permission
         * as denied/not-asked and overwrote a granted
         * broker state back to not-asked. */
        int enabled = notifications_enabled(env);
        int code = yev_notif_pre33_state(enabled >= 0,
                                         enabled == 1);
        if (code < 0 || code == g.perm_known_code) return;
        g.perm_known_code = code;
        pthread_mutex_lock(&g.mutex);
        int64_t flags = g.app
            ? _YEVyev__android__permission__state(g.app,
                                                  code)
            : 0;
        pthread_mutex_unlock(&g.mutex);
        if (flags) handle_flags(flags);
        return;
    }
    int check = check_permission(
        env, "android.permission.POST_NOTIFICATIONS");
    /* closure54-d: a JNI failure (activity going away)
     * must not read as "denied, no rationale" and
     * fabricate a denied-forever result. Unknown (-2,
     * closure57-d) is not a denial: sync nothing. A real
     * denial (-1) does sync, so revoking the grant in
     * Settings reaches the broker. */
    if (check < -1) return;
    int granted = check == 0;
    int rationale = should_show_rationale(
        env, "android.permission.POST_NOTIFICATIONS");
    /* closure54-d: claim the pending request atomically.
     * The check-then-clear raced the shim result on
     * another thread and could deliver one result twice. */
    if (atomic_exchange(&g.pending_permission, 0)) {
        /* The shim's onRequestPermissionsResult normally
         * delivers this first; the poll is the fallback for a
         * plain NativeActivity host. */
        int64_t code = yev_permission_outcome(granted, rationale);
        g.perm_known_code =
            yev_permission_state_from_result((int)code);
        pthread_mutex_lock(&g.mutex);
        int64_t flags = g.app
            ? _YEVyev__android__permission__result(g.app, code)
            : 0;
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
    int64_t flags = g.app
        ? _YEVyev__android__permission__state(g.app, code) : 0;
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
    if (!env || !g.activity || !g.activity->clazz || !route) {
        return NULL;
    }
    jclass intent_cls = (*env)->FindClass(env, "android/content/Intent");
    jclass activity_cls =
        (*env)->FindClass(env, "com/yev/hisabati/YevActivity");
    if (!intent_cls || !activity_cls || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, intent_cls);
        (*env)->DeleteLocalRef(env, activity_cls);
        return NULL;
    }
    jmethodID ctor = (*env)->GetMethodID(
        env, intent_cls, "<init>",
        "(Landroid/content/Context;Ljava/lang/Class;)V");
    jobject intent = ctor ? (*env)->NewObject(
        env, intent_cls, ctor, g.activity->clazz, activity_cls)
        : NULL;
    (*env)->DeleteLocalRef(env, activity_cls);
    if (!intent || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, intent);
        (*env)->DeleteLocalRef(env, intent_cls);
        return NULL;
    }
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
    (*env)->DeleteLocalRef(env, intent_cls);
    jstring action = (*env)->NewStringUTF(env, "com.yev.hisabati.OPEN_ROUTE");
    jstring extra_name = (*env)->NewStringUTF(env, YEV_NOTIF_EXTRA_ROUTE);
    jstring extra_value = (*env)->NewStringUTF(env, route);
    /* Each fluent call returns `this` as a NEW local ref;
     * discarding it leaks one ref per call.
     * closure66-d: clear between fluent calls -- a
     * throwing setter left the exception pending while
     * the next JNI call ran, which is undefined (and
     * aborts under CheckJNI). Track failure so a
     * half-built intent is refused, not posted. */
    int fluent_ok = action && extra_name && extra_value &&
        !jni_clear_exception(env);
    if (fluent_ok && set_action) {
        (*env)->DeleteLocalRef(env, (*env)->CallObjectMethod(
            env, intent, set_action, action));
        fluent_ok = !jni_clear_exception(env);
    }
    if (fluent_ok && put_extra) {
        (*env)->DeleteLocalRef(env, (*env)->CallObjectMethod(
            env, intent, put_extra, extra_name, extra_value));
        fluent_ok = !jni_clear_exception(env);
    }
    /* FLAG_ACTIVITY_NEW_TASK | CLEAR_TOP | SINGLE_TOP */
    if (fluent_ok && add_flags) {
        (*env)->DeleteLocalRef(env, (*env)->CallObjectMethod(
            env, intent, add_flags,
            0x10000000 | 0x04000000 | 0x20000000));
        fluent_ok = !jni_clear_exception(env);
    }
    (*env)->DeleteLocalRef(env, action);
    (*env)->DeleteLocalRef(env, extra_name);
    (*env)->DeleteLocalRef(env, extra_value);
    if (!fluent_ok || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, intent);
        return NULL;
    }
    jclass pending_cls =
        (*env)->FindClass(env, "android/app/PendingIntent");
    jmethodID get_activity = pending_cls ? (*env)->GetStaticMethodID(
        env, pending_cls, "getActivity",
        "(Landroid/content/Context;ILandroid/content/Intent;I)"
        "Landroid/app/PendingIntent;") : NULL;
    if (!get_activity || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, pending_cls);
        (*env)->DeleteLocalRef(env, intent);
        return NULL;
    }
    /* FLAG_UPDATE_CURRENT, plus FLAG_IMMUTABLE from API 23
     * (required for targetSdk 31+). */
    int flags = 0x08000000;
    if (g.activity->sdkVersion >= 23) flags |= 0x04000000;
    jobject pending = (*env)->CallStaticObjectMethod(
        env, pending_cls, get_activity, g.activity->clazz,
        request_code, intent, flags);
    (*env)->DeleteLocalRef(env, pending_cls);
    (*env)->DeleteLocalRef(env, intent);
    if (jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, pending);
        return NULL;
    }
    return pending;
}

static void create_notification_channel(JNIEnv* env,
                                        jobject manager,
                                        jclass manager_cls,
                                        const char* id,
                                        const char* name,
                                        int importance) {
    if (!env || !g.activity || g.activity->sdkVersion < 26) return;
    jclass channel_cls =
        (*env)->FindClass(env, "android/app/NotificationChannel");
    jmethodID ctor = channel_cls ? (*env)->GetMethodID(
        env, channel_cls, "<init>",
        "(Ljava/lang/String;Ljava/lang/CharSequence;I)V") : NULL;
    jstring channel_id = (*env)->NewStringUTF(env, id);
    jstring channel_name = (*env)->NewStringUTF(env, name);
    jobject channel = (ctor && channel_id && channel_name)
        ? (*env)->NewObject(env, channel_cls, ctor,
                            channel_id, channel_name, importance)
        : NULL;
    jmethodID create = (*env)->GetMethodID(
        env, manager_cls, "createNotificationChannel",
        "(Landroid/app/NotificationChannel;)V");
    if (channel && create && !jni_clear_exception(env)) {
        (*env)->CallVoidMethod(env, manager, create, channel);
    }
    jni_clear_exception(env);
    (*env)->DeleteLocalRef(env, channel_cls);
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
    if (!env || !g.activity || !g.activity->clazz) return;
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID get_service = cls ? (*env)->GetMethodID(
        env, cls, "getSystemService",
        "(Ljava/lang/String;)Ljava/lang/Object;") : NULL;
    (*env)->DeleteLocalRef(env, cls);
    if (!get_service || jni_clear_exception(env)) return;
    jstring svc_name = (*env)->NewStringUTF(env, "notification");
    jobject manager = svc_name ? (*env)->CallObjectMethod(
        env, g.activity->clazz, get_service, svc_name) : NULL;
    (*env)->DeleteLocalRef(env, svc_name);
    if (!manager || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, manager);
        return;
    }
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
    jobject builder = NULL;
    if (builder_cls && g.activity->sdkVersion >= 26) {
        jmethodID ctor = (*env)->GetMethodID(
            env, builder_cls, "<init>",
            "(Landroid/content/Context;Ljava/lang/String;)V");
        jstring channel_id =
            (*env)->NewStringUTF(env, YEV_NOTIF_CHANNEL_REMINDERS);
        if (ctor && channel_id) {
            builder = (*env)->NewObject(env, builder_cls, ctor,
                                        g.activity->clazz, channel_id);
        }
        (*env)->DeleteLocalRef(env, channel_id);
    } else if (builder_cls) {
        jmethodID ctor = (*env)->GetMethodID(
            env, builder_cls, "<init>", "(Landroid/content/Context;)V");
        if (ctor) {
            builder = (*env)->NewObject(env, builder_cls, ctor,
                                        g.activity->clazz);
        }
    }
    if (!builder || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, builder);
        (*env)->DeleteLocalRef(env, builder_cls);
        (*env)->DeleteLocalRef(env, manager_cls);
        (*env)->DeleteLocalRef(env, manager);
        return;
    }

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
    (*env)->DeleteLocalRef(env, builder_cls);
    jstring title = (*env)->NewStringUTF(env, "حساباتي");
    jstring text =
        (*env)->NewStringUTF(env, "Notifications are on");
    jstring category =
        (*env)->NewStringUTF(env, YEV_NOTIF_CATEGORY_REMINDER);
    /* Fluent setters return `this` as a new local ref each;
     * delete every return or each notification leaks ~10.
     * closure66-d: clear between setters (see
     * make_route_pending_intent): a throwing setter
     * left the exception pending across the next JNI
     * call, and the half-built notification was posted
     * anyway. Track failure and refuse the post. */
    int fluent_ok = title && text && category &&
        !jni_clear_exception(env);
    if (fluent_ok && set_title) {
        (*env)->DeleteLocalRef(env, (*env)->CallObjectMethod(
            env, builder, set_title, title));
        fluent_ok = !jni_clear_exception(env);
    }
    if (fluent_ok && set_text) {
        (*env)->DeleteLocalRef(env, (*env)->CallObjectMethod(
            env, builder, set_text, text));
        fluent_ok = !jni_clear_exception(env);
    }
    if (fluent_ok && set_category) {
        (*env)->DeleteLocalRef(env, (*env)->CallObjectMethod(
            env, builder, set_category, category));
        fluent_ok = !jni_clear_exception(env);
    }
    /* android.R.drawable.ic_dialog_info */
    if (fluent_ok && set_icon) {
        (*env)->DeleteLocalRef(env, (*env)->CallObjectMethod(
            env, builder, set_icon, 17301659));
        fluent_ok = !jni_clear_exception(env);
    }
    if (fluent_ok && set_auto_cancel) {
        (*env)->DeleteLocalRef(env, (*env)->CallObjectMethod(
            env, builder, set_auto_cancel, JNI_TRUE));
        fluent_ok = !jni_clear_exception(env);
    }
    /* VISIBILITY_PRIVATE: generic on the lock screen. */
    if (fluent_ok && set_visibility) {
        (*env)->DeleteLocalRef(env, (*env)->CallObjectMethod(
            env, builder, set_visibility, 0));
        fluent_ok = !jni_clear_exception(env);
    }
    /* PRIORITY_DEFAULT for pre-channel devices. */
    if (fluent_ok && set_priority) {
        (*env)->DeleteLocalRef(env, (*env)->CallObjectMethod(
            env, builder, set_priority, 0));
        fluent_ok = !jni_clear_exception(env);
    }
    jobject tap = fluent_ok ? make_route_pending_intent(
        env, YEV_NOTIF_ROUTE_OPEN, 3001) : NULL;
    if (tap) {
        if (set_content_intent) {
            (*env)->DeleteLocalRef(env,
                (*env)->CallObjectMethod(
                    env, builder, set_content_intent, tap));
            fluent_ok = !jni_clear_exception(env);
        }
        (*env)->DeleteLocalRef(env, tap);
    }
    jobject open_action = fluent_ok
        ? make_route_pending_intent(
              env, YEV_NOTIF_ROUTE_OPEN, 3002)
        : NULL;
    if (open_action) {
        jstring label = (*env)->NewStringUTF(env, "Open");
        if (add_action) {
            (*env)->DeleteLocalRef(env,
                (*env)->CallObjectMethod(
                    env, builder, add_action, 17301659,
                    label, open_action));
            fluent_ok = !jni_clear_exception(env);
        }
        (*env)->DeleteLocalRef(env, label);
        (*env)->DeleteLocalRef(env, open_action);
    }
    jobject done_action = fluent_ok
        ? make_route_pending_intent(
              env, YEV_NOTIF_ROUTE_DONE, 3003)
        : NULL;
    if (done_action) {
        jstring label = (*env)->NewStringUTF(env, "Done");
        if (add_action) {
            (*env)->DeleteLocalRef(env,
                (*env)->CallObjectMethod(
                    env, builder, add_action, 17301659,
                    label, done_action));
            fluent_ok = !jni_clear_exception(env);
        }
        (*env)->DeleteLocalRef(env, label);
        (*env)->DeleteLocalRef(env, done_action);
    }
    jni_clear_exception(env);
    jobject notification = (fluent_ok && build)
        ? (*env)->CallObjectMethod(env, builder, build) : NULL;
    (*env)->DeleteLocalRef(env, title);
    (*env)->DeleteLocalRef(env, text);
    (*env)->DeleteLocalRef(env, category);
    if (notification && !jni_clear_exception(env)) {
        jmethodID notify = (*env)->GetMethodID(
            env, manager_cls, "notify", "(ILandroid/app/Notification;)V");
        if (notify && !jni_clear_exception(env)) {
            (*env)->CallVoidMethod(env, manager, notify, 1001,
                                   notification);
            jni_clear_exception(env);
        }
    } else {
        jni_clear_exception(env);
    }
    (*env)->DeleteLocalRef(env, notification);
    (*env)->DeleteLocalRef(env, builder);
    (*env)->DeleteLocalRef(env, manager_cls);
    (*env)->DeleteLocalRef(env, manager);
}

/* Haptic pattern playback honoring platform facts and user
 * settings: the preset comes from YEV (std/haptics.yev ids),
 * the waveform compilation and suppression decision are the
 * host-tested logic in yev_android_logic.h. VIBRATE is a
 * normal, install-time permission in the manifest. */
static void haptic_tick(void) {
    JNIEnv* env = jni_env();
    if (!env || !g.activity || !g.activity->clazz) return;
    pthread_mutex_lock(&g.mutex);
    int preset = g.app
        ? (int)_YEVyev__android__haptic__pattern(g.app) : 0;
    pthread_mutex_unlock(&g.mutex);
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID get_service = cls ? (*env)->GetMethodID(
        env, cls, "getSystemService",
        "(Ljava/lang/String;)Ljava/lang/Object;") : NULL;
    jmethodID get_resolver = cls ? (*env)->GetMethodID(
        env, cls, "getContentResolver",
        "()Landroid/content/ContentResolver;") : NULL;
    (*env)->DeleteLocalRef(env, cls);
    if (!get_service || !get_resolver ||
        jni_clear_exception(env)) {
        return;
    }
    jstring svc_name = (*env)->NewStringUTF(env, "vibrator");
    jobject vibrator = svc_name ? (*env)->CallObjectMethod(
        env, g.activity->clazz, get_service, svc_name) : NULL;
    (*env)->DeleteLocalRef(env, svc_name);
    if (!vibrator || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, vibrator);
        return;
    }
    jclass vibrator_cls = (*env)->GetObjectClass(env, vibrator);
    jmethodID has_vibrator = (*env)->GetMethodID(
        env, vibrator_cls, "hasVibrator", "()Z");
    int has_hw = has_vibrator &&
        (*env)->CallBooleanMethod(env, vibrator, has_vibrator) ==
            JNI_TRUE;
    /* closure66-d: a throwing hasVibrator left the
     * exception pending while the JNI calls below ran
     * -- calling most JNI functions with a pending
     * exception is undefined and can abort the
     * process. Every other call in this helper clears
     * after itself; this one did not. */
    if (jni_clear_exception(env)) has_hw = 0;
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
    jmethodID get_int = settings_cls ? (*env)->GetStaticMethodID(
        env, settings_cls, "getInt",
        "(Landroid/content/ContentResolver;Ljava/lang/String;I)I")
        : NULL;
    if (resolver && get_int && !jni_clear_exception(env)) {
        jstring key =
            (*env)->NewStringUTF(env, "haptic_feedback_enabled");
        if (key) {
            user_enabled = (*env)->CallStaticIntMethod(
                env, settings_cls, get_int, resolver, key, 1) != 0;
        }
        (*env)->DeleteLocalRef(env, key);
        jni_clear_exception(env);
    } else {
        jni_clear_exception(env);
    }
    (*env)->DeleteLocalRef(env, settings_cls);
    (*env)->DeleteLocalRef(env, resolver);
    /* Ringer mode: 0 = silent suppresses feedback haptics. */
    int silent = 0;
    jstring audio_name = (*env)->NewStringUTF(env, "audio");
    jobject audio = audio_name ? (*env)->CallObjectMethod(
        env, g.activity->clazz, get_service, audio_name) : NULL;
    (*env)->DeleteLocalRef(env, audio_name);
    if (audio && !jni_clear_exception(env)) {
        jclass audio_cls = (*env)->GetObjectClass(env, audio);
        jmethodID ringer = audio_cls ? (*env)->GetMethodID(
            env, audio_cls, "getRingerMode", "()I") : NULL;
        (*env)->DeleteLocalRef(env, audio_cls);
        if (ringer && !jni_clear_exception(env)) {
            silent = (*env)->CallIntMethod(env, audio, ringer) == 0;
            jni_clear_exception(env);
        }
    } else {
        jni_clear_exception(env);
    }
    (*env)->DeleteLocalRef(env, audio);
    int verdict = yev_hap_decide(preset,
                                 YEV_HAP_CATEGORY_FEEDBACK,
                                 has_hw, user_enabled, silent, 0);
    if (verdict != YEV_HAP_PLAY) {
        LOGI("haptic suppressed: preset=%d verdict=%d",
             preset, verdict);
        (*env)->DeleteLocalRef(env, vibrator_cls);
        (*env)->DeleteLocalRef(env, vibrator);
        return;
    }
    int64_t timings[17];
    int amplitudes[17];
    int n = yev_hap_waveform(preset, amplitude_control, 100,
                             timings, amplitudes);
    if (n <= 0) {
        (*env)->DeleteLocalRef(env, vibrator_cls);
        (*env)->DeleteLocalRef(env, vibrator);
        return;
    }
    jlongArray jtimings = (*env)->NewLongArray(env, n);
    if (!jtimings) {
        jni_clear_exception(env);
        (*env)->DeleteLocalRef(env, vibrator_cls);
        (*env)->DeleteLocalRef(env, vibrator);
        return;
    }
    (*env)->SetLongArrayRegion(env, jtimings, 0, n,
                               (const jlong*)timings);
    if (g.activity->sdkVersion >= 26) {
        jintArray jamplitudes = (*env)->NewIntArray(env, n);
        if (jamplitudes) {
            (*env)->SetIntArrayRegion(env, jamplitudes, 0, n,
                                      (const jint*)amplitudes);
        } else {
            jni_clear_exception(env);
        }
        jclass effect_cls =
            (*env)->FindClass(env, "android/os/VibrationEffect");
        jmethodID create_waveform = effect_cls
            ? (*env)->GetStaticMethodID(
                env, effect_cls, "createWaveform",
                "([J[II)Landroid/os/VibrationEffect;") : NULL;
        jni_clear_exception(env);
        jmethodID vibrate_effect = (*env)->GetMethodID(
            env, vibrator_cls, "vibrate",
            "(Landroid/os/VibrationEffect;)V");
        if (jamplitudes && create_waveform && vibrate_effect &&
            !jni_clear_exception(env)) {
            jobject effect = (*env)->CallStaticObjectMethod(
                env, effect_cls, create_waveform, jtimings,
                jamplitudes, -1);
            if (effect && !jni_clear_exception(env)) {
                (*env)->CallVoidMethod(env, vibrator,
                                       vibrate_effect, effect);
                jni_clear_exception(env);
            } else {
                jni_clear_exception(env);
            }
            (*env)->DeleteLocalRef(env, effect);
        }
        (*env)->DeleteLocalRef(env, effect_cls);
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
    (*env)->DeleteLocalRef(env, vibrator_cls);
    (*env)->DeleteLocalRef(env, vibrator);
}

/* Intent data URI at cold start (deep link). Warm-start
 * onNewIntent is not delivered to NativeActivity; that limit is
 * documented, not hidden. Caller frees the returned string. */
static char* intent_data_uri(int64_t* out_len) {
    *out_len = 0;
    JNIEnv* env = jni_env();
    if (!env || !g.activity || !g.activity->clazz) return NULL;
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID get_intent = cls ? (*env)->GetMethodID(
        env, cls, "getIntent", "()Landroid/content/Intent;") : NULL;
    (*env)->DeleteLocalRef(env, cls);
    if (!get_intent || jni_clear_exception(env)) return NULL;
    jobject intent =
        (*env)->CallObjectMethod(env, g.activity->clazz, get_intent);
    if (!intent || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, intent);
        return NULL;
    }
    jclass intent_cls = (*env)->GetObjectClass(env, intent);
    jmethodID get_data = intent_cls ? (*env)->GetMethodID(
        env, intent_cls, "getDataString", "()Ljava/lang/String;")
        : NULL;
    (*env)->DeleteLocalRef(env, intent_cls);
    if (!get_data || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, intent);
        return NULL;
    }
    jstring data = (jstring)(*env)->CallObjectMethod(env, intent, get_data);
    (*env)->DeleteLocalRef(env, intent);
    if (!data || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, data);
        return NULL;
    }
    /* closure52-d: cold-start URI is sender-controlled
     * (any app can VIEW a deep link); it was strdup'd
     * unbounded, the one inbound string closure51-d's
     * cap missed. Same cap as warm-intent strings. */
    int too_big = 0;
    char* copy = jstring_dup_capped_len(env, data,
                                        YEV_SHARE_MAX_BYTES,
                                        &too_big, out_len);
    if (too_big) LOGI("rejected oversized cold-start URI");
    jni_clear_exception(env);
    (*env)->DeleteLocalRef(env, data);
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
    if (g.app) _YEVyev__android__sensor__capabilities(g.app, mask);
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
    if (!env || !g.activity || !g.activity->clazz || !feature) {
        return 0;
    }
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID get_pm = cls ? (*env)->GetMethodID(
        env, cls, "getPackageManager",
        "()Landroid/content/pm/PackageManager;") : NULL;
    (*env)->DeleteLocalRef(env, cls);
    if (!get_pm || jni_clear_exception(env)) return 0;
    jobject pm = (*env)->CallObjectMethod(env, g.activity->clazz,
                                          get_pm);
    if (!pm || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, pm);
        return 0;
    }
    jclass pm_cls = (*env)->GetObjectClass(env, pm);
    jmethodID has = pm_cls ? (*env)->GetMethodID(
        env, pm_cls, "hasSystemFeature",
        "(Ljava/lang/String;)Z") : NULL;
    (*env)->DeleteLocalRef(env, pm_cls);
    if (!has || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, pm);
        return 0;
    }
    jstring name = (*env)->NewStringUTF(env, feature);
    if (!name) {
        jni_clear_exception(env);
        (*env)->DeleteLocalRef(env, pm);
        return 0;
    }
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
    if (!env || !g.activity || !g.activity->clazz) return 0;
    jclass cls = (*env)->GetObjectClass(env, g.activity->clazz);
    jmethodID get_svc = cls ? (*env)->GetMethodID(
        env, cls, "getSystemService",
        "(Ljava/lang/String;)Ljava/lang/Object;") : NULL;
    (*env)->DeleteLocalRef(env, cls);
    if (!get_svc || jni_clear_exception(env)) return 0;
    jstring svc_name = (*env)->NewStringUTF(env, "activity");
    jobject am = svc_name ? (*env)->CallObjectMethod(
        env, g.activity->clazz, get_svc, svc_name) : NULL;
    (*env)->DeleteLocalRef(env, svc_name);
    if (!am || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, am);
        return 0;
    }
    jclass am_cls = (*env)->GetObjectClass(env, am);
    jmethodID get_info = am_cls ? (*env)->GetMethodID(
        env, am_cls, "getDeviceConfigurationInfo",
        "()Landroid/content/pm/ConfigurationInfo;") : NULL;
    (*env)->DeleteLocalRef(env, am_cls);
    if (!get_info || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, am);
        return 0;
    }
    jobject info = (*env)->CallObjectMethod(env, am, get_info);
    (*env)->DeleteLocalRef(env, am);
    if (!info || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, info);
        return 0;
    }
    jclass info_cls = (*env)->GetObjectClass(env, info);
    jfieldID field = info_cls ? (*env)->GetFieldID(
        env, info_cls, "reqGlEsVersion", "I") : NULL;
    (*env)->DeleteLocalRef(env, info_cls);
    if (!field || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, info);
        return 0;
    }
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
    /* closure67-d: biometric/NFC install-time
     * permission facts. Capability used to assume
     * both grants, so an app declaring neither read
     * READY for sessions the framework then refused.
     * USE_BIOMETRIC does not exist before API 28,
     * where the adapter is unsupported anyway and
     * the check simply reads denied. */
    if (check_permission(env, yev_adapter_permission(
            YEV_ADAPTER_BIOMETRIC, 0)) == 0)
        facts |= YEV_FACT_BIOMETRIC_PERM;
    if (check_permission(env, yev_adapter_permission(
            YEV_ADAPTER_NFC, 0)) == 0)
        facts |= YEV_FACT_NFC_PERM;
    int gles = gles_version_milli(env);
    int tier = yev_gpu_tier_from_facts(gles,
                    (facts & YEV_FACT_VULKAN_HW) ? 11 : 0,
                    0 /* RAM unknown here: never claim Vulkan
                         tier on feature presence alone */);
    LOGI("adapter facts=%d gles_milli=%d gpu_tier<=%d sdk=%d",
         facts, gles, tier, g.activity->sdkVersion);
    pthread_mutex_lock(&g.mutex);
    if (g.app) {
        _YEVyev__android__adapter__facts(g.app, facts, gles,
                                         g.activity->sdkVersion);
    }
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
    /* closure50-d: bounded batch (see logic header); a
     * flooding sensor must not starve this thread's
     * running check / stop join. Leftovers stay queued
     * and re-trigger the callback. */
    int budget = YEV_SENSOR_DRAIN_BUDGET;
    while (budget-- > 0 && g.sensor_queue &&
           ASensorEventQueue_getEvents(g.sensor_queue, &event,
                                       1) > 0) {
        int std_type = yev_asensor_to_sens(event.type);
        if (std_type <= 0 || std_type >= 14) continue;
        /* Rate limit: at most ~6 events/s per type to
         * YEV (closure56-d: a backwards sensor timestamp
         * rebases instead of muting the sensor until the
         * new clock epoch catches up; see logic header). */
        if (!yev_sensor_rate_ok(
                g.last_sensor_ns[std_type],
                event.timestamp)) {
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
        /* closure49-d: NaN/Inf-safe conversion (the raw
         * cast is UB and yielded INT64_MIN readings). */
        int64_t x_milli = yev_sensor_milli(x);
        int64_t y_milli = yev_sensor_milli(y);
        int64_t z_milli = yev_sensor_milli(z);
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
    /* closure52-d: own alt stack, like the bridge thread
     * (closure44) and main. The sensor thread calls YEV
     * per event; without an alt stack a stack-overflow
     * SIGSEGV here ran the crash handler on the exhausted
     * stack and died with no record. */
    static char sensor_altstack[65536];
    stack_t alt;
    alt.ss_sp = sensor_altstack;
    alt.ss_size = sizeof(sensor_altstack);
    alt.ss_flags = 0;
    sigaltstack(&alt, NULL);
    gc_register_current_thread("sensor", 1);
    g.sensor_looper =
        ALooper_prepare(ALOOPER_PREPARE_ALLOW_NON_CALLBACKS);
    g.sensor_queue = ASensorManager_createEventQueue(
        g.sensor_manager, g.sensor_looper, 2, sensor_callback,
        NULL);
    if (!g.sensor_queue) {
        /* closure49-d: enableSensor(NULL queue) below would
         * crash; report unavailable and exit cleanly. */
        LOGE("sensor event queue creation failed");
        /* closure51-d: clear running before exiting. It
         * stayed 1 with sensor_thread_started=1, so the
         * same-mask refresh early-return treated this dead
         * thread as live and sensors never restarted. With
         * running=0 the next refresh joins this exited
         * thread (immediate) and starts a fresh one. */
        g.sensors_running = 0;
        pthread_mutex_lock(&g.mutex);
        if (g.app) {
            _YEVyev__android__sensor__status(
                g.app, YEV_SENS_ACCELEROMETER,
                3 /* SENS_UNAVAILABLE */);
        }
        pthread_mutex_unlock(&g.mutex);
        yev_gc_thread_exit();
        jni_detach_current_thread();
        return NULL;
    }
    /* Enable the wanted sensors now that the queue exists. */
    int wanted = g.sensors_wanted_mask;
    for (int std_type = 1; std_type < 14; std_type++) {
        /* closure51-d: a stop requested during enable
         * (pause racing startup) must not keep enabling
         * sensors and reporting OK after the pause. */
        if (!g.sensors_running) break;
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
        /* closure54-d: enable/rate failures were ignored
         * and SENS_OK reported anyway; the app believed a
         * sensor was streaming that never would. */
        if (ASensorEventQueue_enableSensor(g.sensor_queue,
                                           sensor) != 0) {
            pthread_mutex_lock(&g.mutex);
            if (g.app) {
                _YEVyev__android__sensor__status(
                    g.app, std_type, 3 /* SENS_UNAVAILABLE */);
            }
            pthread_mutex_unlock(&g.mutex);
            continue;
        }
        int period_us = yev_sens_period_us(
            200 /* SENS_PERIOD_NORMAL_MS */,
            ASensor_getMinDelay(sensor));
        (void)ASensorEventQueue_setEventRate(g.sensor_queue,
                                             sensor,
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
    yev_gc_thread_exit();
    jni_detach_current_thread();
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
    int wanted = g.app
        ? (int)_YEVyev__android__sensors__wanted(g.app) : 0;
    pthread_mutex_unlock(&g.mutex);
    /* closure60-d: unknown bits / a negative mask
     * started a sensor thread that enabled nothing and
     * reported no status (see yev_sens_wanted_mask). */
    wanted = yev_sens_wanted_mask(wanted);
    if (!g.foreground) {
        /* closure49-d: a deferred refresh landing after
         * pause must not restart sensors in the background;
         * on_resume re-requests. */
        stop_sensors();
        return;
    }
    push_sensor_capabilities();
    push_adapter_facts();
    if (wanted == 0) {
        stop_sensors();
        g.sensors_wanted_mask = 0;
        return;
    }
    if (g.sensor_thread_started && g.sensors_running &&
        wanted == g.sensors_wanted_mask) {
        return;
    }
    /* closure50-d: a requested stop (pause) clears
     * sensors_running before the bridge joins the thread;
     * if resume+refresh lands first, the started-but-
     * stopping thread must be joined and restarted, not
     * mistaken for a live one (sensors silently dead). */
    stop_sensors();
    if (!g.sensor_manager) {
        g.sensor_manager = ASensorManager_getInstance();
    }
    if (!g.sensor_manager) {
        pthread_mutex_lock(&g.mutex);
        if (g.app) {
            _YEVyev__android__sensor__status(
                g.app, YEV_SENS_ACCELEROMETER,
                3 /* SENS_UNAVAILABLE */);
        }
        pthread_mutex_unlock(&g.mutex);
        return;
    }
    g.sensors_wanted_mask = wanted;
    g.sensors_running = 1;
    if (create_bridge_thread(&g.sensor_thread,
                             sensor_thread) == 0) {
        g.sensor_thread_started = 1;
    } else {
        g.sensors_running = 0;
        LOGE("failed to start sensor thread");
    }
}

/* closure49-d: defer sensor refresh to the bridge thread.
 * refresh_sensors joins/creates the sensor thread and probes
 * adapter facts over JNI (PackageManager IPCs). Called
 * directly it ran on the main thread every on_resume (jank /
 * ANR risk behind a rendering frame), and from the sensor
 * thread itself via FLAG_SENSORS_CHANGED, where stop_sensors
 * could not join itself and refresh then overwrote
 * g.sensor_thread while the old thread still owned
 * g.sensor_queue/g.sensor_looper (two sensor threads racing
 * on the same globals). The bridge thread is the one thread
 * that never needs joining here. */
static void request_sensor_refresh(void) {
    g.pending_sensor_refresh = 1;
    if (g.looper) ALooper_wake(g.looper);
}

/* closure50-d: defer the sensor join to the bridge
 * thread. on_pause/on_stop used to stop_sensors() on the
 * main thread: pthread_join behind a sensor callback
 * blocked on g.mutex (held by a rendering frame) is an
 * ANR, and racing a bridge-thread refresh could join the
 * same sensor thread twice. Clearing sensors_running and
 * waking the sensor looper stops delivery promptly; the
 * bridge thread reaps the thread on its next pass (or at
 * exit, for destroy). */
static void request_sensor_stop(void) {
    g.sensors_running = 0;
    if (g.sensor_looper) ALooper_wake(g.sensor_looper);
    g.pending_sensor_stop = 1;
    if (g.looper) ALooper_wake(g.looper);
}

/* ---------- secure storage (Android Keystore) ----------
 * AES-256-GCM with a non-exportable Keystore key (alias
 * hisabati_backup, unlocked-device-required from API 28).
 * Only ciphertext + IV touch internal storage, in
 * yev_secure_backup.bin ("YEVSEC1\n" + iv_len + iv +
 * ciphertext). The plaintext payload is the YEV serialized
 * state; neither side logs it, and buffers are zeroized.
 * Outcomes mirror std/secure_storage.yev SEC_* codes:
 * 0 ok, 2 locked/key invalidated, 3 not found,
 * 5 integrity (GCM tag), 6 too big, 11 unavailable. */

#define YEV_SECURE_ALIAS "hisabati_backup"

static int secure_exception_outcome(JNIEnv* env) {
    if (!env) return YEV_OUTCOME_UNAVAILABLE;
    if (!(*env)->ExceptionCheck(env)) return YEV_OUTCOME_OK;
    jthrowable thrown = (*env)->ExceptionOccurred(env);
    (*env)->ExceptionClear(env);
    int outcome = YEV_OUTCOME_UNAVAILABLE;
    if (thrown) {
        /* closure68-d: KeyPermanentlyInvalidatedException
         * is API 23+ (api-versions.xml) and minSdk is
         * 21: on API 21-22 the FindClass threw
         * NoClassDefFoundError, and the AEADBadTag
         * FindClass below then ran with that exception
         * pending. Secure storage is unavailable below
         * 23 (see secure_key), so there is no
         * invalidated-key outcome to name there. */
        jclass invalidated =
            (g.activity && g.activity->sdkVersion >= 23)
                ? (*env)->FindClass(
                      env,
                      "android/security/keystore/"
                      "KeyPermanentlyInvalidatedException")
                : NULL;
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
        (*env)->DeleteLocalRef(env, invalidated);
        (*env)->DeleteLocalRef(env, bad_tag);
        (*env)->DeleteLocalRef(env, thrown);
    }
    jni_clear_exception(env);
    return outcome;
}

/* Returns a local ref to the key; caller DeleteLocalRefs it.
 * Every other local ref created here is deleted here, on
 * every path (closure39-c). */
static jobject secure_key(JNIEnv* env, int* outcome) {
    *outcome = YEV_OUTCOME_UNAVAILABLE;
    if (!env || !g.activity) return NULL;
    /* closure68-d: AndroidKeyStore AES keys and
     * KeyGenParameterSpec are API 23+ (api-versions.xml)
     * and minSdk is 21. Unguarded, a secure backup or
     * restore on API 21-22 ran a chain of JNI calls
     * with the FindClass NoClassDefFoundError pending
     * (the closure66-d exception-discipline class)
     * before finally reporting unavailable. Name the
     * truth up front, like the other API-gated paths. */
    if (g.activity->sdkVersion < 23) return NULL;
    jobject key = NULL;
    jobject keystore = NULL;
    jobject generator = NULL;
    jobject builder = NULL;
    jobject spec = NULL;
    jobject generated = NULL;
    jobjectArray modes = NULL;
    jobjectArray paddings = NULL;
    jstring alias = NULL;
    jclass keystore_cls =
        (*env)->FindClass(env, "java/security/KeyStore");
    jmethodID get_instance = keystore_cls
        ? (*env)->GetStaticMethodID(
            env, keystore_cls, "getInstance",
            "(Ljava/lang/String;)Ljava/security/KeyStore;") : NULL;
    jstring store_name = (*env)->NewStringUTF(env, "AndroidKeyStore");
    if (get_instance && store_name) {
        keystore = (*env)->CallStaticObjectMethod(
            env, keystore_cls, get_instance, store_name);
    }
    (*env)->DeleteLocalRef(env, store_name);
    if (!keystore || jni_clear_exception(env)) goto done;
    jmethodID load = (*env)->GetMethodID(
        env, keystore_cls, "load",
        "(Ljava/security/KeyStore$LoadStoreParameter;)V");
    if (!load) {
        jni_clear_exception(env);
        goto done;
    }
    (*env)->CallVoidMethod(env, keystore, load, NULL);
    if (jni_clear_exception(env)) goto done;
    jmethodID contains = (*env)->GetMethodID(
        env, keystore_cls, "containsAlias",
        "(Ljava/lang/String;)Z");
    alias = (*env)->NewStringUTF(env, YEV_SECURE_ALIAS);
    if (!contains || !alias) {
        jni_clear_exception(env);
        goto done;
    }
    int exists = (*env)->CallBooleanMethod(env, keystore, contains,
                                           alias) == JNI_TRUE;
    if (jni_clear_exception(env)) goto done;
    if (!exists) {
        jclass generator_cls =
            (*env)->FindClass(env, "javax/crypto/KeyGenerator");
        jmethodID gen_instance = generator_cls
            ? (*env)->GetStaticMethodID(
                env, generator_cls, "getInstance",
                "(Ljava/lang/String;Ljava/lang/String;)"
                "Ljavax/crypto/KeyGenerator;") : NULL;
        jstring aes = (*env)->NewStringUTF(env, "AES");
        jstring store = (*env)->NewStringUTF(env, "AndroidKeyStore");
        if (gen_instance && aes && store) {
            generator = (*env)->CallStaticObjectMethod(
                env, generator_cls, gen_instance, aes, store);
        }
        (*env)->DeleteLocalRef(env, aes);
        (*env)->DeleteLocalRef(env, store);
        if (!generator || jni_clear_exception(env)) {
            (*env)->DeleteLocalRef(env, generator_cls);
            goto done;
        }
        jclass spec_builder_cls = (*env)->FindClass(
            env,
            "android/security/keystore/KeyGenParameterSpec$Builder");
        jmethodID spec_ctor = spec_builder_cls
            ? (*env)->GetMethodID(env, spec_builder_cls, "<init>",
                                  "(Ljava/lang/String;I)V") : NULL;
        /* PURPOSE_ENCRYPT | PURPOSE_DECRYPT = 3 */
        if (spec_ctor) {
            builder = (*env)->NewObject(
                env, spec_builder_cls, spec_ctor, alias, 3);
        }
        jclass string_cls = (*env)->FindClass(env, "java/lang/String");
        if (string_cls) {
            modes = (*env)->NewObjectArray(env, 1, string_cls, NULL);
            paddings =
                (*env)->NewObjectArray(env, 1, string_cls, NULL);
        }
        (*env)->DeleteLocalRef(env, string_cls);
        jstring gcm = (*env)->NewStringUTF(env, "GCM");
        if (modes && gcm) {
            (*env)->SetObjectArrayElement(env, modes, 0, gcm);
        }
        jstring no_padding = (*env)->NewStringUTF(env, "NoPadding");
        if (paddings && no_padding) {
            (*env)->SetObjectArrayElement(env, paddings, 0,
                                          no_padding);
        }
        jmethodID set_modes = spec_builder_cls
            ? (*env)->GetMethodID(
                env, spec_builder_cls, "setBlockModes",
                "([Ljava/lang/String;)"
                "Landroid/security/keystore/"
                "KeyGenParameterSpec$Builder;") : NULL;
        jmethodID set_paddings = spec_builder_cls
            ? (*env)->GetMethodID(
                env, spec_builder_cls, "setEncryptionPaddings",
                "([Ljava/lang/String;)"
                "Landroid/security/keystore/"
                "KeyGenParameterSpec$Builder;") : NULL;
        jmethodID set_key_size = spec_builder_cls
            ? (*env)->GetMethodID(
                env, spec_builder_cls, "setKeySize",
                "(I)Landroid/security/keystore/"
                "KeyGenParameterSpec$Builder;") : NULL;
        if (!builder || !modes || !paddings || !gcm ||
            !no_padding || !set_modes || !set_paddings ||
            !set_key_size || jni_clear_exception(env)) {
            (*env)->DeleteLocalRef(env, gcm);
            (*env)->DeleteLocalRef(env, no_padding);
            (*env)->DeleteLocalRef(env, spec_builder_cls);
            (*env)->DeleteLocalRef(env, generator_cls);
            goto done;
        }
        /* Fluent setters return `this` as new local refs.
         * closure66-d: clear between setters (see
         * make_route_pending_intent) and refuse a
         * half-configured key spec instead of building
         * it anyway. */
        (*env)->DeleteLocalRef(env, (*env)->CallObjectMethod(
            env, builder, set_modes, modes));
        int fluent_ok = !jni_clear_exception(env);
        if (fluent_ok) {
            (*env)->DeleteLocalRef(env,
                (*env)->CallObjectMethod(
                    env, builder, set_paddings, paddings));
            fluent_ok = !jni_clear_exception(env);
        }
        if (fluent_ok) {
            (*env)->DeleteLocalRef(env,
                (*env)->CallObjectMethod(
                    env, builder, set_key_size, 256));
            fluent_ok = !jni_clear_exception(env);
        }
        if (!fluent_ok) {
            (*env)->DeleteLocalRef(env, gcm);
            (*env)->DeleteLocalRef(env, no_padding);
            (*env)->DeleteLocalRef(env, spec_builder_cls);
            (*env)->DeleteLocalRef(env, generator_cls);
            goto done;
        }
        if (g.activity->sdkVersion >= 28) {
            jmethodID set_unlocked = (*env)->GetMethodID(
                env, spec_builder_cls, "setUnlockedDeviceRequired",
                "(Z)Landroid/security/keystore/"
                "KeyGenParameterSpec$Builder;");
            if (set_unlocked && !jni_clear_exception(env)) {
                (*env)->DeleteLocalRef(env,
                    (*env)->CallObjectMethod(
                        env, builder, set_unlocked, JNI_TRUE));
            }
            jni_clear_exception(env);
        }
        jmethodID build_spec = (*env)->GetMethodID(
            env, spec_builder_cls, "build",
            "()Landroid/security/keystore/KeyGenParameterSpec;");
        if (build_spec && !jni_clear_exception(env)) {
            spec = (*env)->CallObjectMethod(env, builder,
                                            build_spec);
        }
        (*env)->DeleteLocalRef(env, spec_builder_cls);
        jmethodID init = (*env)->GetMethodID(
            env, generator_cls, "init",
            "(Ljava/security/spec/AlgorithmParameterSpec;)V");
        jmethodID generate = (*env)->GetMethodID(
            env, generator_cls, "generateKey",
            "()Ljavax/crypto/SecretKey;");
        (*env)->DeleteLocalRef(env, generator_cls);
        (*env)->DeleteLocalRef(env, gcm);
        (*env)->DeleteLocalRef(env, no_padding);
        if (!spec || !init || !generate ||
            jni_clear_exception(env)) {
            goto done;
        }
        (*env)->CallVoidMethod(env, generator, init, spec);
        if (!jni_clear_exception(env)) {
            generated =
                (*env)->CallObjectMethod(env, generator, generate);
        }
        if (!generated || jni_clear_exception(env)) goto done;
    }
    jmethodID get_key = (*env)->GetMethodID(
        env, keystore_cls, "getKey",
        "(Ljava/lang/String;[C)Ljava/security/Key;");
    if (get_key && !jni_clear_exception(env)) {
        key = (*env)->CallObjectMethod(env, keystore, get_key,
                                       alias, NULL);
    }
    if (!key || jni_clear_exception(env)) {
        (*env)->DeleteLocalRef(env, key);
        key = NULL;
        goto done;
    }
    *outcome = YEV_OUTCOME_OK;
done:
    jni_clear_exception(env);
    (*env)->DeleteLocalRef(env, generated);
    (*env)->DeleteLocalRef(env, spec);
    (*env)->DeleteLocalRef(env, builder);
    (*env)->DeleteLocalRef(env, modes);
    (*env)->DeleteLocalRef(env, paddings);
    (*env)->DeleteLocalRef(env, generator);
    (*env)->DeleteLocalRef(env, alias);
    (*env)->DeleteLocalRef(env, keystore);
    (*env)->DeleteLocalRef(env, keystore_cls);
    return key;
}

static void secure_backup_path(char* out, size_t size) {
    snprintf(out, size, "%s/yev_secure_backup.bin",
             g.internal_path);
}

/* closure50-d: caller holds g.secure_mutex (wrapper
 * below); see the mutex comment in Bridge. */
static int secure_backup_write_locked(void) {
    pthread_mutex_lock(&g.mutex);
    YevSeq* payload_seq = g.app
        ? _YEVyev__android__secure__payload(g.app) : NULL;
    int64_t payload_len_i = 0;
    char* payload =
        yev_string_dup_len(payload_seq, &payload_len_i);
    pthread_mutex_unlock(&g.mutex);
    if (!payload) return YEV_OUTCOME_UNAVAILABLE;
    /* closure54-d: exact YEV length, not strlen (embedded
     * NUL truncation; see yev_string_dup_len). */
    size_t payload_len = (size_t)payload_len_i;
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
    jobject cipher = NULL;
    jbyteArray iv = NULL;
    jbyteArray plain = NULL;
    jbyteArray cipher_text = NULL;
    jclass cipher_cls = NULL;
    if (!key) goto done;
    cipher_cls = (*env)->FindClass(env, "javax/crypto/Cipher");
    jmethodID get_cipher = cipher_cls
        ? (*env)->GetStaticMethodID(
            env, cipher_cls, "getInstance",
            "(Ljava/lang/String;)Ljavax/crypto/Cipher;") : NULL;
    jstring transform =
        (*env)->NewStringUTF(env, "AES/GCM/NoPadding");
    if (get_cipher && transform) {
        cipher = (*env)->CallStaticObjectMethod(
            env, cipher_cls, get_cipher, transform);
    }
    (*env)->DeleteLocalRef(env, transform);
    jmethodID init = cipher_cls ? (*env)->GetMethodID(
        env, cipher_cls, "init", "(ILjava/security/Key;)V") : NULL;
    if (!cipher || !init) {
        jni_clear_exception(env);
        outcome = YEV_OUTCOME_UNAVAILABLE;
        goto done;
    }
    (*env)->CallVoidMethod(env, cipher, init, 1, key);
    outcome = secure_exception_outcome(env);
    if (outcome != YEV_OUTCOME_OK) goto done;
    jmethodID get_iv = (*env)->GetMethodID(env, cipher_cls, "getIV",
                                           "()[B");
    if (get_iv && !jni_clear_exception(env)) {
        iv = (jbyteArray)(*env)->CallObjectMethod(env, cipher,
                                                  get_iv);
    }
    jmethodID do_final = (*env)->GetMethodID(
        env, cipher_cls, "doFinal", "([B)[B");
    plain = (*env)->NewByteArray(env, (jsize)payload_len);
    if (plain) {
        (*env)->SetByteArrayRegion(env, plain, 0,
                                   (jsize)payload_len,
                                   (const jbyte*)payload);
    }
    memset(payload, 0, payload_len);
    free(payload);
    payload = NULL;
    if (!do_final || !plain || jni_clear_exception(env)) {
        outcome = YEV_OUTCOME_UNAVAILABLE;
        goto done;
    }
    cipher_text = (jbyteArray)(*env)->CallObjectMethod(
        env, cipher, do_final, plain);
    outcome = secure_exception_outcome(env);
    /* closure53-d: the Java byte[] still holds the
     * plaintext state on the managed heap until GC;
     * overwrite it now that encryption is done. */
    if (plain && payload_len > 0) {
        static const jbyte zeros[256] = {0};
        size_t off = 0;
        while (off < payload_len) {
            size_t chunk = payload_len - off;
            if (chunk > sizeof(zeros)) chunk = sizeof(zeros);
            (*env)->SetByteArrayRegion(
                env, plain, (jsize)off, (jsize)chunk, zeros);
            off += chunk;
        }
        jni_clear_exception(env);
    }
    if (outcome != YEV_OUTCOME_OK || !iv || !cipher_text) {
        if (outcome == YEV_OUTCOME_OK) {
            outcome = YEV_OUTCOME_UNAVAILABLE;
        }
        goto done;
    }
    jsize iv_len = (*env)->GetArrayLength(env, iv);
    jsize cipher_len = (*env)->GetArrayLength(env, cipher_text);
    if (iv_len <= 0 || iv_len > 64 || cipher_len < 0) {
        outcome = YEV_OUTCOME_UNAVAILABLE;
        goto done;
    }
    char path[1100];
    char tmp_path[1120];
    secure_backup_path(path, sizeof(path));
    snprintf(tmp_path, sizeof(tmp_path), "%s.tmp", path);
    FILE* file = fopen(tmp_path, "wb");
    if (!file) {
        outcome = YEV_OUTCOME_UNAVAILABLE;
        goto done;
    }
    jbyte* iv_bytes = (*env)->GetByteArrayElements(env, iv, NULL);
    jbyte* cipher_bytes =
        (*env)->GetByteArrayElements(env, cipher_text, NULL);
    int ok = iv_bytes && cipher_bytes &&
             fwrite("YEVSEC1\n", 1, 8, file) == 8 &&
             fputc((int)iv_len, file) != EOF &&
             fwrite(iv_bytes, 1, (size_t)iv_len, file) ==
                 (size_t)iv_len &&
             fwrite(cipher_bytes, 1, (size_t)cipher_len, file) ==
                 (size_t)cipher_len;
    if (iv_bytes) {
        (*env)->ReleaseByteArrayElements(env, iv, iv_bytes,
                                         JNI_ABORT);
    }
    if (cipher_bytes) {
        (*env)->ReleaseByteArrayElements(env, cipher_text,
                                         cipher_bytes, JNI_ABORT);
    }
    jni_clear_exception(env);
    /* closure49-d: fsync before rename, or a power loss can
     * leave the renamed backup empty/partial (rename metadata
     * durable, file data not) and restore then fails GCM. */
    if (ok && fflush(file) != 0) ok = 0;
    if (ok && fsync(fileno(file)) != 0) ok = 0;
    if (fclose(file) != 0) ok = 0;
    if (!ok || rename(tmp_path, path) != 0) {
        remove(tmp_path);
        outcome = YEV_OUTCOME_UNAVAILABLE;
        goto done;
    }
    /* closure53-d: fsync the containing directory too.
     * The file data was fsynced before the rename
     * (closure49-d), but the rename itself is directory
     * metadata: without this a power loss could resurrect
     * the old backup (or none) despite a reported-ok
     * write. Best effort: the backup is already valid. */
    {
        int dir_fd = open(g.internal_path,
                          O_RDONLY | O_DIRECTORY);
        if (dir_fd >= 0) {
            (void)fsync(dir_fd);
            close(dir_fd);
        }
    }
    LOGI("secure backup written: %d ciphertext bytes",
         (int)cipher_len);
    outcome = YEV_OUTCOME_OK;
done:
    if (payload) {
        memset(payload, 0, payload_len);
        free(payload);
    }
    (*env)->DeleteLocalRef(env, cipher_text);
    (*env)->DeleteLocalRef(env, plain);
    (*env)->DeleteLocalRef(env, iv);
    (*env)->DeleteLocalRef(env, cipher);
    (*env)->DeleteLocalRef(env, cipher_cls);
    (*env)->DeleteLocalRef(env, key);
    return outcome;
}

/* closure50-d: caller holds g.secure_mutex. Follow-up
 * flags are returned via out_flags and handled by the
 * wrapper AFTER the mutex is released: handling them
 * here could re-enter secure_backup_write (a restore
 * result asking for a fresh backup) and self-deadlock
 * on the non-recursive secure_mutex. */
static int secure_restore_read_locked(int64_t* out_flags) {
    *out_flags = 0;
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
    /* closure54-d: a short read from an I/O error was
     * indistinguishable from a short file and surfaced as
     * an integrity failure; name it unavailable. */
    int read_error = ferror(file) != 0;
    /* closure49-d: an oversized file used to truncate
     * silently and surface as a GCM integrity failure;
     * report too-big distinctly. */
    int oversized = len == YEV_SECURE_MAX_BYTES + 4096 &&
                    fgetc(file) != EOF;
    fclose(file);
    if (read_error) {
        free(data);
        return YEV_OUTCOME_UNAVAILABLE;
    }
    if (oversized) {
        free(data);
        return 6; /* SEC_ERR_TOO_BIG */
    }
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
    jobject cipher = NULL;
    jobject spec = NULL;
    jbyteArray iv = NULL;
    jbyteArray cipher_text = NULL;
    jbyteArray plain = NULL;
    jclass cipher_cls = NULL;
    jclass spec_cls = NULL;
    int64_t flags = 0;
    int have_flags = 0;
    if (!key) goto done;
    cipher_cls = (*env)->FindClass(env, "javax/crypto/Cipher");
    jmethodID get_cipher = cipher_cls
        ? (*env)->GetStaticMethodID(
            env, cipher_cls, "getInstance",
            "(Ljava/lang/String;)Ljavax/crypto/Cipher;") : NULL;
    jstring transform =
        (*env)->NewStringUTF(env, "AES/GCM/NoPadding");
    if (get_cipher && transform) {
        cipher = (*env)->CallStaticObjectMethod(
            env, cipher_cls, get_cipher, transform);
    }
    (*env)->DeleteLocalRef(env, transform);
    spec_cls =
        (*env)->FindClass(env, "javax/crypto/spec/GCMParameterSpec");
    jmethodID spec_ctor = spec_cls ? (*env)->GetMethodID(
        env, spec_cls, "<init>", "(I[B)V") : NULL;
    iv = (*env)->NewByteArray(env, iv_len);
    if (iv) {
        (*env)->SetByteArrayRegion(env, iv, 0, iv_len,
                                   (const jbyte*)(data + 9));
    }
    if (spec_ctor && iv && !jni_clear_exception(env)) {
        spec = (*env)->NewObject(env, spec_cls, spec_ctor, 128, iv);
    }
    jmethodID init = cipher_cls ? (*env)->GetMethodID(
        env, cipher_cls, "init",
        "(ILjava/security/Key;"
        "Ljava/security/spec/AlgorithmParameterSpec;)V") : NULL;
    if (!cipher || !spec || !init) {
        jni_clear_exception(env);
        outcome = YEV_OUTCOME_UNAVAILABLE;
        goto done;
    }
    (*env)->CallVoidMethod(env, cipher, init, 2, key, spec);
    outcome = secure_exception_outcome(env);
    if (outcome != YEV_OUTCOME_OK) goto done;
    size_t cipher_len = len - 9 - (size_t)iv_len;
    cipher_text = (*env)->NewByteArray(env, (jsize)cipher_len);
    if (cipher_text) {
        (*env)->SetByteArrayRegion(env, cipher_text, 0,
                                   (jsize)cipher_len,
                                   (const jbyte*)(data + 9 + iv_len));
    }
    free(data);
    data = NULL;
    jmethodID do_final = (*env)->GetMethodID(
        env, cipher_cls, "doFinal", "([B)[B");
    if (!do_final || !cipher_text || jni_clear_exception(env)) {
        outcome = YEV_OUTCOME_UNAVAILABLE;
        goto done;
    }
    plain = (jbyteArray)(*env)->CallObjectMethod(
        env, cipher, do_final, cipher_text);
    outcome = secure_exception_outcome(env);
    if (outcome != YEV_OUTCOME_OK || !plain) {
        if (outcome == YEV_OUTCOME_OK) {
            outcome = YEV_OUTCOME_UNAVAILABLE;
        }
        goto done;
    }
    jsize plain_len = (*env)->GetArrayLength(env, plain);
    if (plain_len < 0 || plain_len > YEV_SECURE_MAX_BYTES) {
        outcome = 6; /* SEC_ERR_TOO_BIG */
        goto done;
    }
    char* payload = (char*)malloc((size_t)plain_len + 1);
    if (!payload) {
        outcome = YEV_OUTCOME_UNAVAILABLE;
        goto done;
    }
    (*env)->GetByteArrayRegion(env, plain, 0, plain_len,
                               (jbyte*)payload);
    /* closure53-d: an exception here (OOM in the copy)
     * left payload uninitialised heap, which was then
     * handed to YEV as the restored state. Fail closed,
     * and overwrite the managed plaintext copy either
     * way (it otherwise lives on the Java heap to GC). */
    int copy_failed = jni_clear_exception(env);
    if (plain_len > 0) {
        static const jbyte zeros[256] = {0};
        jsize off = 0;
        while (off < plain_len) {
            jsize chunk = plain_len - off;
            if (chunk > (jsize)sizeof(zeros)) {
                chunk = (jsize)sizeof(zeros);
            }
            (*env)->SetByteArrayRegion(env, plain, off,
                                       chunk, zeros);
            off += chunk;
        }
        jni_clear_exception(env);
    }
    if (copy_failed) {
        memset(payload, 0, (size_t)plain_len);
        free(payload);
        outcome = YEV_OUTCOME_UNAVAILABLE;
        goto done;
    }
    payload[plain_len] = '\0';
    pthread_mutex_lock(&g.mutex);
    YevSeq* seq = yev_rt_string_from(payload, plain_len);
    gc_set_transient_root(seq);
    memset(payload, 0, (size_t)plain_len);
    free(payload);
    flags = g.app
        ? _YEVyev__android__secure__restore(g.app, seq) : 0;
    gc_set_transient_root(NULL);
    pthread_mutex_unlock(&g.mutex);
    have_flags = 1;
    outcome = YEV_OUTCOME_OK;
done:
    free(data);
    (*env)->DeleteLocalRef(env, plain);
    (*env)->DeleteLocalRef(env, cipher_text);
    (*env)->DeleteLocalRef(env, iv);
    (*env)->DeleteLocalRef(env, spec);
    (*env)->DeleteLocalRef(env, spec_cls);
    (*env)->DeleteLocalRef(env, cipher);
    (*env)->DeleteLocalRef(env, cipher_cls);
    (*env)->DeleteLocalRef(env, key);
    if (have_flags) *out_flags = flags;
    return outcome;
}

static int secure_backup_write(void) {
    pthread_mutex_lock(&g.secure_mutex);
    int outcome = secure_backup_write_locked();
    pthread_mutex_unlock(&g.secure_mutex);
    return outcome;
}

static int secure_restore_read(void) {
    int64_t flags = 0;
    pthread_mutex_lock(&g.secure_mutex);
    int outcome = secure_restore_read_locked(&flags);
    pthread_mutex_unlock(&g.secure_mutex);
    /* Flags after refs are gone and secure_mutex is
     * released: handle_flags re-enters JNI (redraw/a11y)
     * and may re-request a secure backup. Flags 0 still
     * drains announcements, as the old in-lock call did. */
    handle_flags(flags);
    return outcome;
}

/* ---------- media channel: tone playback ---------- */
/* The samples are generated in YEV (std/sound.yev over
 * std/audio.yev); the bridge only owns the AudioTrack.
 * One track at a time: a new request stops and releases
 * the previous one. media_mutex serialises handle_flags
 * callers (bridge/main/JNI threads). */
static pthread_mutex_t media_mutex =
    PTHREAD_MUTEX_INITIALIZER;
static jobject media_track; /* global ref, media_mutex */

static void stop_tone_locked(JNIEnv* env) {
    if (!media_track || !env) {
        media_track = NULL;
        return;
    }
    jclass cls = (*env)->GetObjectClass(env, media_track);
    jmethodID stop = cls ? (*env)->GetMethodID(
        env, cls, "stop", "()V") : NULL;
    jmethodID release = cls ? (*env)->GetMethodID(
        env, cls, "release", "()V") : NULL;
    (*env)->DeleteLocalRef(env, cls);
    if (stop && !jni_clear_exception(env)) {
        (*env)->CallVoidMethod(env, media_track, stop);
        jni_clear_exception(env);
    }
    if (release && !jni_clear_exception(env)) {
        (*env)->CallVoidMethod(env, media_track, release);
        jni_clear_exception(env);
    }
    (*env)->DeleteGlobalRef(env, media_track);
    media_track = NULL;
}
static void stop_tone(void) {
    JNIEnv* env = jni_env();
    pthread_mutex_lock(&media_mutex);
    stop_tone_locked(env);
    pthread_mutex_unlock(&media_mutex);
}
static void play_tone(void) {
    if (!_YEVyev__android__tone__samples
        || !_YEVyev__android__tone__rate) {
        LOGI("play_tone: app defines no tone samples");
        return;
    }
    JNIEnv* env = jni_env();
    if (!env) return;
    /* Pull and copy the PCM under g.mutex: the YEV list
     * is GC-owned and must not be read after unlocking. */
    pthread_mutex_lock(&g.mutex);
    int64_t rate = g.app
        ? _YEVyev__android__tone__rate(g.app) : 0;
    YevSeq* samples = g.app
        ? _YEVyev__android__tone__samples(g.app) : NULL;
    int64_t count = samples ? samples->len : 0;
    int16_t* pcm = NULL;
    if (samples && samples->ptr
        && yev_tone_request_valid(rate, count)) {
        pcm = malloc((size_t)count * sizeof(int16_t));
        if (pcm) {
            const int64_t* src =
                (const int64_t*)samples->ptr;
            for (int64_t i = 0; i < count; i++) {
                int64_t v = src[i];
                if (v > 32767) v = 32767;
                if (v < -32768) v = -32768;
                pcm[i] = (int16_t)v;
            }
        }
    }
    pthread_mutex_unlock(&g.mutex);
    if (!pcm) {
        LOGE("play_tone: invalid request rate=%lld "
             "count=%lld", (long long)rate,
             (long long)count);
        return;
    }
    pthread_mutex_lock(&media_mutex);
    stop_tone_locked(env);
    jclass cls = (*env)->FindClass(
        env, "android/media/AudioTrack");
    jmethodID ctor = cls ? (*env)->GetMethodID(
        env, cls, "<init>", "(IIIIII)V") : NULL;
    jobject track = NULL;
    if (ctor && !jni_clear_exception(env)) {
        /* STREAM_MUSIC=3, CHANNEL_OUT_MONO=4,
         * ENCODING_PCM_16BIT=2, MODE_STATIC=0. The
         * deprecated constructor is used deliberately:
         * it exists on every API level the bridge
         * supports (minSdk 23), unlike Builder (API 23+
         * but with different failure modes). */
        track = (*env)->NewObject(
            env, cls, ctor, 3, (jint)rate, 4, 2,
            (jint)(count * 2), 0);
        if (jni_clear_exception(env)) track = NULL;
    }
    if (track) {
        jmethodID get_state = (*env)->GetMethodID(
            env, cls, "getState", "()I");
        jint state = get_state
            ? (*env)->CallIntMethod(env, track, get_state)
            : 0;
        jni_clear_exception(env);
        jmethodID write = (*env)->GetMethodID(
            env, cls, "write", "([SII)I");
        jmethodID play = (*env)->GetMethodID(
            env, cls, "play", "()V");
        jshortArray buf = (*env)->NewShortArray(
            env, (jsize)count);
        if (state == 1 /* STATE_INITIALIZED */ && write
            && play && buf
            && !jni_clear_exception(env)) {
            (*env)->SetShortArrayRegion(
                env, buf, 0, (jsize)count, pcm);
            jint written = (*env)->CallIntMethod(
                env, track, write, buf, 0, (jint)count);
            jni_clear_exception(env);
            if (written > 0) {
                (*env)->CallVoidMethod(env, track, play);
                jni_clear_exception(env);
                media_track = (*env)->NewGlobalRef(
                    env, track);
                LOGI("play_tone: %lld samples at %lld Hz",
                     (long long)written,
                     (long long)rate);
            }
        }
        (*env)->DeleteLocalRef(env, buf);
        if (!media_track) {
            jmethodID release = (*env)->GetMethodID(
                env, cls, "release", "()V");
            if (release && !jni_clear_exception(env)) {
                (*env)->CallVoidMethod(env, track, release);
                jni_clear_exception(env);
            }
        }
        (*env)->DeleteLocalRef(env, track);
    } else {
        LOGE("play_tone: AudioTrack creation failed");
    }
    (*env)->DeleteLocalRef(env, cls);
    pthread_mutex_unlock(&media_mutex);
    free(pcm);
}

/* ---------- flag handling ---------- */

static void handle_flags(int64_t flags) {
    /* closure55-d: follow-up flags recurse (share ->
     * secure -> share ...). Each level masks only its
     * own bit, so an app that answers a share failure
     * with SECURE_BACKUP and a secure result with SHARE
     * ping-ponged until the thread stack overflowed.
     * Cap the chain; legitimate follow-ups are 1-2 deep. */
    static _Thread_local int depth;
    if (depth >= 8) {
        LOGE("handle_flags: follow-up chain too deep, "
             "dropping flags %lld", (long long)flags);
        return;
    }
    depth++;
    if (!flags) {
        drain_announcements();
        depth--;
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
        /* The shim's real EditText editor owns the IME;
         * ANativeActivity_showSoftInput had no editor to
         * attach to, so the keyboard never appeared. */
        call_activity_void("yevShowKeyboard");
    }
    if (flags & YEV_FLAG_HIDE_KEYBOARD) {
        call_activity_void("yevHideKeyboard");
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
        int64_t len = 0;
        char* copy = yev_string_dup_len(text, &len);
        pthread_mutex_unlock(&g.mutex);
        if (copy) {
            call_activity_string_len("yevShareText", copy, len);
            free(copy);
        } else {
            /* closure54-d: a failed/oversized share text
             * opened the chooser with empty text and
             * reported nothing; deliver the named outcome
             * (op 3 = share) like the shim failures do. */
            pthread_mutex_lock(&g.mutex);
            int64_t follow = 0;
            if (g.app) {
                YevSeq* empty = yev_rt_string_from("", 0);
                gc_set_transient_root(empty);
                follow = _YEVyev__android__file__result(
                    g.app, 3, YEV_OUTCOME_UNAVAILABLE, empty);
                gc_set_transient_root(NULL);
            }
            pthread_mutex_unlock(&g.mutex);
            handle_flags(follow & ~YEV_FLAG_SHARE);
        }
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
        /* closure54-d: only REDRAW was honoured from a
         * secure-result follow-up; NOTIFY/HAPTIC/share
         * requests were dropped. Honour all but the
         * secure bits themselves (re-asking would loop
         * on the same outcome). */
        handle_flags(follow & ~(YEV_FLAG_SECURE_BACKUP |
                                YEV_FLAG_SECURE_RESTORE));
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
            handle_flags(follow & ~(YEV_FLAG_SECURE_BACKUP |
                                    YEV_FLAG_SECURE_RESTORE));
        }
    }
    if (flags & YEV_FLAG_SENSORS_CHANGED) {
        request_sensor_refresh();
    }
    if (flags & YEV_FLAG_PLAY_TONE) {
        play_tone();
    }
    if (flags & YEV_FLAG_ANIMATE_START) {
        g.animate = 1;
        pthread_mutex_lock(&g.mutex);
        g.dirty = 1;
        pthread_mutex_unlock(&g.mutex);
        if (g.looper) ALooper_wake(g.looper);
    }
    if (flags & YEV_FLAG_ANIMATE_STOP) {
        g.animate = 0;
    }
    if (flags & YEV_FLAG_MEDIA) {
        if (_YEVyev__android__media__command) {
            pthread_mutex_lock(&g.mutex);
            YevSeq* text = g.app
                ? _YEVyev__android__media__command(g.app)
                : NULL;
            int64_t len = 0;
            char* copy = yev_string_dup_len(text, &len);
            pthread_mutex_unlock(&g.mutex);
            if (copy && len > 0) {
                call_activity_string_len(
                    "yevMediaCommand", copy, len);
            }
            free(copy);
        }
    }
    drain_announcements();
    depth--;
}

/* ---------- JNI entry points for the Java shim ----------
 * YevActivity forwards the platform events native code
 * cannot receive. Every entry validates its input, calls
 * YEV under the mutex, then routes returned flags. */

JNIEXPORT void JNICALL
Java_com_yev_hisabati_YevActivity_nativeWarmIntent(
    JNIEnv* env, jobject thiz, jstring uri, jstring route,
    jstring shared_text) {
    if (!jni_from_live_activity(env, thiz)) return;
    int too_big = 0;
    int64_t uri_len = 0, shared_len = 0;
    char* uri_copy = jstring_dup_capped_len(
        env, uri, YEV_SHARE_MAX_BYTES, &too_big, &uri_len);
    char* route_copy =
        jstring_dup_capped(env, route, 256, &too_big);
    char* shared_copy = jstring_dup_capped_len(
        env, shared_text, YEV_SHARE_MAX_BYTES, &too_big,
        &shared_len);
    if (too_big) {
        LOGI("rejected oversized warm intent string");
    }
    /* closure52-d: the pending slots were written here
     * unlocked, read/freed in onCreate and freed in
     * on_destroy, all on different threads (shim worker,
     * main): two warm intents racing pre-create double-
     * freed, and a destroy racing delivery freed a slot
     * being assigned. All pending-slot access is under
     * g.mutex now (zero-initialised static mutex is valid
     * before the first onCreate inits it), with g.app
     * rechecked inside the lock. */
    pthread_mutex_lock(&g.mutex);
    if (!g.app) {
        free(g.pending_route);
        free(g.pending_shared);
        free(g.pending_uri);
        g.pending_route = route_copy;
        g.pending_shared = shared_copy;
        g.pending_shared_len = shared_len;
        g.pending_uri_len = uri_len;
        /* closure54-d: queue the URI too; it was freed
         * and the deep link silently lost. */
        g.pending_uri = uri_copy;
        pthread_mutex_unlock(&g.mutex);
        return;
    }
    pthread_mutex_unlock(&g.mutex);
    if (uri_copy && uri_len > 0) {
        pthread_mutex_lock(&g.mutex);
        YevSeq* link = yev_rt_string_from(uri_copy, uri_len);
        gc_set_transient_root(link);
        int64_t result = g.app
            ? _YEVyev__android__deep__link(g.app, link) : -1;
        gc_set_transient_root(NULL);
        pthread_mutex_unlock(&g.mutex);
        LOGI("warm deep link -> %lld", (long long)result);
        if (result > 0) handle_flags(result);
    }
    /* closure60-d: route was else-if behind the URI, so
     * an intent carrying both (the launcher forwards
     * data + extras together) silently dropped the
     * notification route. Both are allow-listed inputs;
     * deliver both, like shared text below. */
    if (route_copy && yev_notif_route_valid(route_copy)) {
        char link_text[128];
        snprintf(link_text, sizeof(link_text),
                 "hisabati://app%s", route_copy);
        pthread_mutex_lock(&g.mutex);
        YevSeq* link = yev_rt_string_from(
            link_text, (int64_t)strlen(link_text));
        gc_set_transient_root(link);
        int64_t result = g.app
            ? _YEVyev__android__deep__link(g.app, link) : -1;
        gc_set_transient_root(NULL);
        pthread_mutex_unlock(&g.mutex);
        LOGI("notification route %s -> %lld", route_copy,
             (long long)result);
        if (result > 0) handle_flags(result);
    } else if (route_copy && route_copy[0]) {
        LOGI("rejected unknown notification route");
    }
    if (shared_copy && shared_len > 0) {
        if (shared_len <= YEV_SHARE_MAX_BYTES) {
            pthread_mutex_lock(&g.mutex);
            YevSeq* text = yev_rt_string_from(
                shared_copy, shared_len);
            gc_set_transient_root(text);
            int64_t flags = g.app
                ? _YEVyev__android__shared__text(g.app, text) : 0;
            gc_set_transient_root(NULL);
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
Java_com_yev_hisabati_YevActivity_nativePermissionResult(
    JNIEnv* env, jobject thiz, jint code) {
    (void)thiz;
    if (!jni_from_live_activity(env, thiz)) return;
    if (!g.app) return;
    if (code < 0 || code > 2) return;
    /* closure54-d: exactly-once against the focus poll
     * (atomic claim), and store the STATE code, not the
     * raw result code (denied-with-rationale is result 0
     * but state 3; see yev_permission_state_from_result). */
    if (!atomic_exchange(&g.pending_permission, 0)) return;
    g.perm_known_code = yev_permission_state_from_result(code);
    pthread_mutex_lock(&g.mutex);
    int64_t flags = g.app
        ? _YEVyev__android__permission__result(g.app, code) : 0;
    pthread_mutex_unlock(&g.mutex);
    handle_flags(flags | YEV_FLAG_REDRAW);
}

JNIEXPORT void JNICALL
Java_com_yev_hisabati_YevActivity_nativeFileResult(
    JNIEnv* env, jobject thiz, jint op, jint outcome,
    jstring text) {
    if (!jni_from_live_activity(env, thiz)) return;
    if (!g.app) return;
    /* closure60-d: op/outcome were passed through
     * unvalidated; the apps treat an unknown op with
     * OUTCOME_OK as an import (see
     * yev_file_result_valid). */
    if (!yev_file_result_valid(op, outcome)) return;
    int too_big = 0;
    int64_t len = 0;
    char* copy = jstring_dup_capped_len(env, text,
                                        YEV_FILE_MAX_BYTES,
                                        &too_big, &len);
    const char* safe = copy ? copy : "";
    if (too_big) {
        outcome = YEV_OUTCOME_TOO_BIG;
        safe = "";
        len = 0;
    }
    pthread_mutex_lock(&g.mutex);
    YevSeq* seq = yev_rt_string_from(safe, len);
    gc_set_transient_root(seq);
    int64_t flags = g.app
        ? _YEVyev__android__file__result(g.app, op, outcome, seq)
        : 0;
    gc_set_transient_root(NULL);
    pthread_mutex_unlock(&g.mutex);
    free(copy);
    if (flags > 0) handle_flags(flags);
}

/* IME editor delta from the shim (YevImeDiff): delete N
 * codepoints before the cursor, then insert text. This is
 * how Arabic/English commit and composing text reaches
 * YEV; the hardware-keycode path below only ever mapped
 * ASCII. Applied through the existing key/text contract
 * under one lock, so one keystroke is one redraw. */
JNIEXPORT void JNICALL
Java_com_yev_hisabati_YevActivity_nativeTextDelta(
    JNIEnv* env, jobject thiz, jint delete_codepoints,
    jstring insert) {
    if (!jni_from_live_activity(env, thiz)) return;
    if (!g.app) return;
    if (delete_codepoints < 0) delete_codepoints = 0;
    if (delete_codepoints > 10000) delete_codepoints = 10000;
    int too_big = 0;
    int64_t len = 0;
    char* copy = jstring_dup_capped_len(env, insert,
                                        65536, &too_big,
                                        &len);
    if (too_big) {
        free(copy);
        return;
    }
    pthread_mutex_lock(&g.mutex);
    int64_t flags = 0;
    if (g.app) {
        for (int i = 0; i < delete_codepoints; i++) {
            flags |= _YEVyev__android__key(g.app, 67);
        }
        if (copy && len > 0) {
            YevSeq* seq = yev_rt_string_from(copy, len);
            gc_set_transient_root(seq);
            flags |= _YEVyev__android__text(g.app, seq);
            gc_set_transient_root(NULL);
        }
    }
    pthread_mutex_unlock(&g.mutex);
    free(copy);
    if (flags > 0) handle_flags(flags);
}

JNIEXPORT void JNICALL
Java_com_yev_hisabati_YevActivity_nativeImeKey(
    JNIEnv* env, jobject thiz, jint code) {
    if (!jni_from_live_activity(env, thiz)) return;
    if (!g.app) return;
    pthread_mutex_lock(&g.mutex);
    int64_t flags = g.app
        ? _YEVyev__android__key(g.app, code) : 0;
    pthread_mutex_unlock(&g.mutex);
    if (flags > 0) handle_flags(flags);
}

JNIEXPORT void JNICALL
Java_com_yev_hisabati_YevActivity_nativeMediaEvent(
    JNIEnv* env, jobject thiz, jint id, jint state,
    jint position_ms, jint duration_ms) {
    if (!jni_from_live_activity(env, thiz)) return;
    if (!_YEVyev__android__media__event) return;
    pthread_mutex_lock(&g.mutex);
    int64_t flags = g.app
        ? _YEVyev__android__media__event(
              g.app, id, state, position_ms, duration_ms)
        : 0;
    pthread_mutex_unlock(&g.mutex);
    if (flags > 0) handle_flags(flags);
}

JNIEXPORT void JNICALL
Java_com_yev_hisabati_YevActivity_nativeOsSettings(
    JNIEnv* env, jobject thiz, jint font_scale_milli,
    jint safe_l, jint safe_t, jint safe_r, jint safe_b,
    jint os_bits) {
    (void)thiz;
    if (!jni_from_live_activity(env, thiz)) return;
    pthread_mutex_lock(&g.mutex);
    if (!g.app) {
        /* closure52-d: pending tuple under the mutex, like
         * the pending route/shared slots (see
         * nativeWarmIntent); onCreate consumed it unlocked
         * and could read a torn tuple. */
        g.has_pending_os = 1;
        g.pending_os[0] = font_scale_milli;
        g.pending_os[1] = safe_l;
        g.pending_os[2] = safe_t;
        g.pending_os[3] = safe_r;
        g.pending_os[4] = safe_b;
        g.pending_os[5] = os_bits;
        pthread_mutex_unlock(&g.mutex);
        return;
    }
    pthread_mutex_unlock(&g.mutex);
    pthread_mutex_lock(&g.mutex);
    int64_t flags = g.app ? _YEVyev__android__os__settings(
        g.app, font_scale_milli, safe_l, safe_t, safe_r, safe_b,
        os_bits) : 0;
    pthread_mutex_unlock(&g.mutex);
    handle_flags(flags);
}

JNIEXPORT jstring JNICALL
Java_com_yev_hisabati_YevActivity_nativeA11yTree(JNIEnv* env,
                                              jobject thiz) {
    if (!jni_from_live_activity(env, thiz)) {
        return (*env)->NewStringUTF(env, "");
    }
    if (!g.app) return (*env)->NewStringUTF(env, "");
    pthread_mutex_lock(&g.mutex);
    YevSeq* tree = g.app ? _YEVyev__android__a11y__tree(g.app)
                         : NULL;
    int64_t len = 0;
    char* copy = yev_string_dup_len(tree, &len);
    pthread_mutex_unlock(&g.mutex);
    jstring result = jstring_from_utf8(env, copy, len);
    free(copy);
    return result;
}

JNIEXPORT jboolean JNICALL
Java_com_yev_hisabati_YevActivity_nativeA11yAction(
    JNIEnv* env, jobject thiz, jint index, jint android_action,
    jstring arg) {
    if (!jni_from_live_activity(env, thiz)) return JNI_FALSE;
    if (!g.app) return JNI_FALSE;
    int action = yev_a11y_action_from_android(android_action);
    if (action == 0) return JNI_FALSE;
    int64_t flags;
    if (action == YEV_A11Y_SET_TEXT) {
        int too_big = 0;
        int64_t len = 0;
        char* copy = jstring_dup_capped_len(
            env, arg, YEV_FILE_MAX_BYTES, &too_big, &len);
        /* closure55-d: an oversized set-text fell through
         * as "" and CLEARED the field, reporting success
         * to the accessibility service. Refuse it; the
         * existing text stays. (A null arg still clears,
         * which is the platform's set-text contract.) */
        if (too_big) return JNI_FALSE;
        const char* safe = copy ? copy : "";
        pthread_mutex_lock(&g.mutex);
        YevSeq* seq = yev_rt_string_from(safe, len);
        gc_set_transient_root(seq);
        flags = g.app ? _YEVyev__android__a11y__set__text(
                            g.app, index, seq)
                      : -1;
        gc_set_transient_root(NULL);
        pthread_mutex_unlock(&g.mutex);
        free(copy);
    } else {
        pthread_mutex_lock(&g.mutex);
        flags = g.app ? _YEVyev__android__a11y__action(
                            g.app, index, action)
                      : -1;
        pthread_mutex_unlock(&g.mutex);
    }
    if (flags < 0) return JNI_FALSE;
    handle_flags(flags);
    return JNI_TRUE;
}

JNIEXPORT jstring JNICALL
Java_com_yev_hisabati_YevActivity_nativeExportText(JNIEnv* env,
                                                jobject thiz) {
    /* closure54-d: failure used to return "" -- the shim
     * then truncated the user's chosen export file and
     * wrote nothing, reporting success (the stale-
     * instance case closure52-d tried to close). NULL is
     * the failure the shim already checks for; a legit
     * empty export is a non-NULL empty string. */
    if (!jni_from_live_activity(env, thiz)) {
        return NULL;
    }
    if (!g.app) return NULL;
    pthread_mutex_lock(&g.mutex);
    YevSeq* text = g.app ? _YEVyev__android__share__text(g.app)
                         : NULL;
    int64_t len = 0;
    char* copy = yev_string_dup_len(text, &len);
    pthread_mutex_unlock(&g.mutex);
    if (!copy) return NULL;
    jstring result = jstring_from_utf8(env, copy, len);
    free(copy);
    return result;
}

/* ---------- rendering ---------- */

/* Write one pixel in the buffer's own format. Callers
 * validate the format with yev_window_format_writable()
 * first; unknown formats are never written. */
static void buffer_put_pixel(ANativeWindow_Buffer* buffer,
                             int x, int y,
                             int r, int gg, int b) {
    if (r < 0) r = 0;
    if (r > 255) r = 255;
    if (gg < 0) gg = 0;
    if (gg > 255) gg = 255;
    if (b < 0) b = 0;
    if (b > 255) b = 255;
    if (buffer->format == WINDOW_FORMAT_RGB_565) {
        uint16_t* row =
            (uint16_t*)buffer->bits + y * buffer->stride;
        row[x] = (uint16_t)(((r >> 3) << 11) |
                            ((gg >> 2) << 5) | (b >> 3));
    } else if (buffer->format == YEV_WINDOW_FORMAT_BGRA_8888) {
        /* Bytes B,G,R,A. */
        uint32_t* row =
            (uint32_t*)buffer->bits + y * buffer->stride;
        row[x] = (uint32_t)b | ((uint32_t)gg << 8) |
                 ((uint32_t)r << 16) | 0xFF000000u;
    } else {
        /* RGBA_8888 / RGBX_8888: bytes R,G,B,A. */
        uint32_t* row =
            (uint32_t*)buffer->bits + y * buffer->stride;
        row[x] = (uint32_t)r | ((uint32_t)gg << 8) |
                 ((uint32_t)b << 16) | 0xFF000000u;
    }
}

/* A locked buffer is writable only with real geometry:
 * bits present, positive size, stride (in pixels) covering
 * the width, and a format the blit understands. */
static int buffer_writable(ANativeWindow_Buffer* buffer) {
    return buffer->bits != NULL && buffer->width > 0 &&
           buffer->height > 0 &&
           buffer->stride >= buffer->width &&
           yev_window_format_writable(buffer->format);
}


/* Fill a rectangle of the window buffer (letterbox bars,
 * window-created background). closure50-d: the old
 * per-pixel buffer_put_pixel loop ran over the whole
 * 1080x2400 buffer on the MAIN thread in
 * on_window_created (every rotation/recreation) with a
 * format branch and three clamps per pixel -- main-thread
 * jank behind ANativeWindow_lock. Compute the packed
 * pixel once and fill rows directly. */
static void buffer_fill_rect(ANativeWindow_Buffer* buffer,
                             int x, int y, int w, int h,
                             int r, int gg, int b) {
    if (w <= 0 || h <= 0) return;
    if (x < 0) { w += x; x = 0; }
    if (y < 0) { h += y; y = 0; }
    if (x + w > buffer->width) w = buffer->width - x;
    if (y + h > buffer->height) h = buffer->height - y;
    if (w <= 0 || h <= 0) return;
    if (r < 0) r = 0;
    if (r > 255) r = 255;
    if (gg < 0) gg = 0;
    if (gg > 255) gg = 255;
    if (b < 0) b = 0;
    if (b > 255) b = 255;
    if (buffer->format == WINDOW_FORMAT_RGB_565) {
        uint16_t value = (uint16_t)(((r >> 3) << 11) |
                                    ((gg >> 2) << 5) |
                                    (b >> 3));
        for (int yy = y; yy < y + h; yy++) {
            uint16_t* row = (uint16_t*)buffer->bits +
                (size_t)yy * buffer->stride + x;
            for (int xx = 0; xx < w; xx++) row[xx] = value;
        }
    } else {
        uint32_t value = buffer->format ==
                YEV_WINDOW_FORMAT_BGRA_8888
            ? (uint32_t)b | ((uint32_t)gg << 8) |
                  ((uint32_t)r << 16) | 0xFF000000u
            : (uint32_t)r | ((uint32_t)gg << 8) |
                  ((uint32_t)b << 16) | 0xFF000000u;
        for (int yy = y; yy < y + h; yy++) {
            uint32_t* row = (uint32_t*)buffer->bits +
                (size_t)yy * buffer->stride + x;
            for (int xx = 0; xx < w; xx++) row[xx] = value;
        }
    }
}

/* Blit a fw x fh 0xRRGGBB frame into the destination rect
 * (closure46-perf). Fast paths first: 1:1 direct convert
 * and integer-scale replication; the general bilinear path
 * precomputes the column mapping once and uses integer
 * weights (the old loop did two float divisions and built
 * two arrays per pixel over the whole 1080x2400 buffer).
 * Integer weights round instead of truncating, so a
 * channel may differ by at most 1 from the old float path. */
static void blit_frame(ANativeWindow_Buffer* buffer,
                       const int64_t* pixels, int fw, int fh,
                       int dx, int dy, int dw, int dh) {
    if (dw == fw && dh == fh) {
        for (int y = 0; y < fh; y++) {
            const int64_t* src = pixels + (size_t)y * fw;
            if (buffer->format == WINDOW_FORMAT_RGB_565) {
                uint16_t* row = (uint16_t*)buffer->bits +
                    (size_t)(dy + y) * buffer->stride + dx;
                for (int x = 0; x < fw; x++) {
                    int64_t p = src[x] & 0xFFFFFF;
                    row[x] = (uint16_t)(
                        (((p >> 19) & 0x1F) << 11) |
                        (((p >> 10) & 0x3F) << 5) |
                        ((p >> 3) & 0x1F));
                }
            } else if (buffer->format ==
                       YEV_WINDOW_FORMAT_BGRA_8888) {
                uint32_t* row = (uint32_t*)buffer->bits +
                    (size_t)(dy + y) * buffer->stride + dx;
                for (int x = 0; x < fw; x++) {
                    row[x] = (uint32_t)(src[x] & 0xFFFFFF) |
                             0xFF000000u;
                }
            } else {
                uint32_t* row = (uint32_t*)buffer->bits +
                    (size_t)(dy + y) * buffer->stride + dx;
                for (int x = 0; x < fw; x++) {
                    int64_t p = src[x] & 0xFFFFFF;
                    row[x] = (uint32_t)(((p & 0xFF) << 16) |
                                        (p & 0xFF00) |
                                        ((p >> 16) & 0xFF)) |
                             0xFF000000u;
                }
            }
        }
        return;
    }
    if (fw > 0 && fh > 0 && dw % fw == 0 && dh % fh == 0 &&
        dw / fw == dh / fh) {
        int k = dw / fw;
        for (int y = 0; y < dh; y++) {
            const int64_t* src =
                pixels + (size_t)(y / k) * fw;
            for (int x = 0; x < dw; x++) {
                int64_t p = src[x / k] & 0xFFFFFF;
                buffer_put_pixel(buffer, dx + x, dy + y,
                                 (int)((p >> 16) & 0xFF),
                                 (int)((p >> 8) & 0xFF),
                                 (int)(p & 0xFF));
            }
        }
        return;
    }
    /* General bilinear: column source index + weight are
     * the same for every row; compute once. Sample-position
     * clamping matches the old float loop (closure38-a). */
    int* col_sx = (int*)malloc((size_t)dw * sizeof(int));
    int* col_tx = (int*)malloc((size_t)dw * sizeof(int));
    if (!col_sx || !col_tx) {
        free(col_sx);
        free(col_tx);
        return;
    }
    for (int x = 0; x < dw; x++) {
        float fx = (x + 0.5f) * fw / dw - 0.5f;
        if (fx < 0) fx = 0;
        if (fx > fw - 1) fx = (float)(fw - 1);
        int sx = (int)fx;
        float tx = fx - sx;
        if (sx > fw - 2) { sx = fw - 2; tx = 1; }
        if (fw < 2) { sx = 0; tx = 0; }
        col_sx[x] = sx;
        int w = (int)(tx * 256.0f + 0.5f);
        col_tx[x] = w > 256 ? 256 : w;
    }
    int ddx = fw > 1 ? 1 : 0;
    int ddy = fh > 1 ? fw : 0;
    for (int y = 0; y < dh; y++) {
        float fy = (y + 0.5f) * fh / dh - 0.5f;
        if (fy < 0) fy = 0;
        if (fy > fh - 1) fy = (float)(fh - 1);
        int sy = (int)fy;
        float ty = fy - sy;
        if (sy > fh - 2) { sy = fh - 2; ty = 1; }
        if (fh < 2) { sy = 0; ty = 0; }
        int wy = (int)(ty * 256.0f + 0.5f);
        if (wy > 256) wy = 256;
        const int64_t* row0 = pixels + (size_t)sy * fw;
        const int64_t* row1 = row0 + ddy;
        for (int x = 0; x < dw; x++) {
            int sx = col_sx[x];
            int wx = col_tx[x];
            int w00 = (256 - wx) * (256 - wy);
            int w10 = wx * (256 - wy);
            int w01 = (256 - wx) * wy;
            int w11 = wx * wy;
            int64_t p00 = row0[sx] & 0xFFFFFF;
            int64_t p10 = row0[sx + ddx] & 0xFFFFFF;
            int64_t p01 = row1[sx] & 0xFFFFFF;
            int64_t p11 = row1[sx + ddx] & 0xFFFFFF;
            /* SWAR: R and B interpolated together in one
             * 64-bit accumulator (field sums stay below
             * 2^24, so no cross-field carry), G apart. */
            int64_t rb = (((p00 & 0xFF00FF) * w00 +
                           (p10 & 0xFF00FF) * w10 +
                           (p01 & 0xFF00FF) * w01 +
                           (p11 & 0xFF00FF) * w11 +
                           0x80008000LL) >> 16) & 0xFF00FF;
            int64_t gg = ((((p00 >> 8) & 0xFF) * w00 +
                            ((p10 >> 8) & 0xFF) * w10 +
                            ((p01 >> 8) & 0xFF) * w01 +
                            ((p11 >> 8) & 0xFF) * w11 +
                            32768) >> 16) & 0xFF;
            int64_t p = rb | (gg << 8);
            if (buffer->format == WINDOW_FORMAT_RGB_565) {
                uint16_t* row = (uint16_t*)buffer->bits +
                    (size_t)(dy + y) * buffer->stride + dx;
                row[x] = (uint16_t)((((p >> 19) & 0x1F) << 11) |
                                    (((p >> 10) & 0x3F) << 5) |
                                    ((p >> 3) & 0x1F));
            } else if (buffer->format ==
                       YEV_WINDOW_FORMAT_BGRA_8888) {
                uint32_t* row = (uint32_t*)buffer->bits +
                    (size_t)(dy + y) * buffer->stride + dx;
                row[x] = (uint32_t)p | 0xFF000000u;
            } else {
                uint32_t* row = (uint32_t*)buffer->bits +
                    (size_t)(dy + y) * buffer->stride + dx;
                row[x] = (uint32_t)(((p & 0xFF) << 16) |
                                    (p & 0xFF00) |
                                    ((p >> 16) & 0xFF)) |
                         0xFF000000u;
            }
        }
    }
    free(col_sx);
    free(col_tx);
}

static int crash_first_frame_done = 0;

/* Called with g.mutex held, returns with it held.
 * closure50-d: the mutex is RELEASED around
 * ANativeWindow_lock/blit/post. ANativeWindow_lock can
 * block indefinitely when the compositor stops consuming
 * buffers (surface being torn down, buffer queue full);
 * holding g.mutex across it froze every main-thread
 * lifecycle/window callback, a11y call and JNI entry
 * behind it -- the ANR / dead-button class -- and even
 * on_window_destroyed could not run to abandon the
 * surface and unblock the lock. The frame is rooted in
 * gc_root_box slot 2 while unlocked (a collection on
 * another thread must not free it mid-blit) and the
 * window is reference-held, so a concurrent
 * on_window_destroyed only nulls g.window; dirty/blocked
 * results are applied after re-locking only if this
 * window is still the live one. */
static void render_locked(void) {
    if (!g.window || !g.app) return;
    crash_set_stage(crash_first_frame_done
                        ? YEV_STAGE_RENDER
                        : YEV_STAGE_FIRST_FRAME);
    /* Generate the YEV frame BEFORE locking the window.
     * Locking first (the old order) held the only buffer for
     * the whole render, so the compositor had nothing to show
     * but black until the first frame finished (closure37). */
    ANativeWindow* window = g.window;
    int win_w = ANativeWindow_getWidth(window);
    int win_h = ANativeWindow_getHeight(window);
    if (win_w <= 0 || win_h <= 0) return;
    int fw, fh;
    yev_frame_size(win_w, win_h, &fw, &fh);
    YevSeq* frame = _YEVyev__android__frame(g.app, fw, fh);
    if (g.gc_root_box) g.gc_root_box[2] = frame;
    ANativeWindow_acquire(window);
    pthread_mutex_unlock(&g.mutex);
    int want_dirty = 0;
    int want_blocked = -1; /* -1 keep, 0 clear, 1 set */
    int posted = 0;
    /* closure54-d: a posted-but-unwritable/unusable
     * buffer is not a first frame; it used to clear the
     * launcher starting marker and mark startup survived
     * while the window stayed black. */
    int posted_usable = 0;
    ANativeWindow_Buffer buffer;
    if (ANativeWindow_lock(window, &buffer, NULL) == 0) {
        if (!buffer_writable(&buffer)) {
            /* Never write an unknown format as 32-bit RGBA
             * (that overflows e.g. an RGB_888 buffer). Post
             * the buffer untouched once, re-request
             * RGBA_8888 geometry and redraw; the next lock
             * should be writable. */
            LOGE("unwritable window buffer: %dx%d stride=%d "
                 "format=%d bits=%p",
                 buffer.width, buffer.height, buffer.stride,
                 buffer.format, buffer.bits);
            ANativeWindow_unlockAndPost(window);
            ANativeWindow_setBuffersGeometry(
                window, 0, 0, WINDOW_FORMAT_RGBA_8888);
            want_dirty = 1;
            want_blocked = 1; /* heartbeat retry */
            posted = 1;
        } else if (frame && frame->ptr &&
                   frame->len >= (int64_t)fw * fh) {
            const int64_t* pixels =
                (const int64_t*)frame->ptr;
            /* Aspect-preserving destination: normally the
             * whole buffer; after a resize/rotation race
             * the frame and buffer aspects differ and
             * letterboxing beats one stretched frame
             * (closure38-a). */
            int dx, dy, dw, dh;
            yev_letterbox_rect(fw, fh, buffer.width,
                               buffer.height,
                               &dx, &dy, &dw, &dh);
            if (dx > 0 || dy > 0 || dw < buffer.width ||
                dh < buffer.height) {
                int64_t corner = pixels[0] & 0xFFFFFF;
                int br = (int)((corner >> 16) & 0xFF);
                int bgc = (int)((corner >> 8) & 0xFF);
                int bb = (int)(corner & 0xFF);
                /* Fill only the bars (closure46-perf). */
                buffer_fill_rect(&buffer, 0, 0,
                                 buffer.width, dy,
                                 br, bgc, bb);
                buffer_fill_rect(&buffer, 0, dy + dh,
                                 buffer.width,
                                 buffer.height - dy - dh,
                                 br, bgc, bb);
                buffer_fill_rect(&buffer, 0, dy, dx, dh,
                                 br, bgc, bb);
                buffer_fill_rect(&buffer, dx + dw, dy,
                                 buffer.width - dx - dw, dh,
                                 br, bgc, bb);
                /* Re-dirty only when a resize is actually
                 * pending (closure46-perf): a capped frame
                 * letterboxes by a pixel or two
                 * permanently, and unconditional re-dirty
                 * re-rendered forever at full frame cost. */
                if (atomic_load(&g.pending_size) != 0) {
                    want_dirty = 1;
                }
            }
            blit_frame(&buffer, pixels, fw, fh, dx, dy,
                       dw, dh);
            want_blocked = 0;
            ANativeWindow_unlockAndPost(window);
            posted = 1;
            posted_usable = 1;
        } else {
            /* closure49-d: an unusable YEV frame (NULL/
             * short) used to post the untouched buffer and
             * clear dirty, leaving a stale/black window
             * until the next input. Retry on the
             * heartbeat; a transient failure recovers
             * without user input, a persistent one does
             * not spin. */
            LOGE("unusable YEV frame: %p len=%lld "
                 "want=%lld",
                 (void*)frame,
                 frame ? (long long)frame->len : -1LL,
                 (long long)fw * fh);
            want_dirty = 1;
            want_blocked = 1;
            ANativeWindow_unlockAndPost(window);
            posted = 1;
        }
    }
    if (!posted) {
        /* Lock failed (surface tearing down / queue full):
         * retry on the heartbeat if this window is still
         * live, instead of dropping the redraw the caller
         * already cleared dirty for. */
        want_dirty = 1;
        want_blocked = 1;
    }
    ANativeWindow_release(window);
    pthread_mutex_lock(&g.mutex);
    if (g.gc_root_box) g.gc_root_box[2] = NULL;
    if (g.window == window) {
        if (want_dirty) g.dirty = 1;
        if (want_blocked >= 0) {
            g.render_blocked = want_blocked;
        }
    }
    if (!posted) return;
    if (!posted_usable) return;
    if (!crash_first_frame_done && g.internal_path[0]) {
        /* closure44: first frame posted = startup survived;
         * clear the Java launcher's starting marker so the
         * next launch does not report a false early death. */
        char marker[1100];
        snprintf(marker, sizeof(marker), "%s/yev_starting.txt",
                 g.internal_path);
        unlink(marker);
        /* closure68-d: same proof of survival clears a
         * previous session's undismissed crash record
         * when this launch bypassed the launcher dialog
         * (deep link / share / notification tap). */
        crash_clear_stale_record();
    }
    crash_first_frame_done = 1;
    crash_set_stage(YEV_STAGE_RUNNING);
}

/* ---------- input ---------- */

static int px_to_dp(float px) {
    int density = g.density_milli > 0 ? g.density_milli : 1000;
    /* closure52-d: (int) of a NaN/Inf/huge float is UB
     * (in practice INT_MIN on AArch64): a stylus/digitiser
     * reporting an out-of-range coordinate teleported the
     * touch to a wild dp position. Clamp to a generous
     * screen bound first; NaN fails both comparisons and
     * lands on 0 via the px != px check. */
    if (px != px) px = 0;
    if (px > 100000.0f) px = 100000.0f;
    if (px < -100000.0f) px = -100000.0f;
    int px_i = (int)(px >= 0 ? px + 0.5f : px - 0.5f);
    return yev_px_to_dp(px_i, density);
}

/* closure49-d: deliver the coalesced MOVE (latest position
 * only). Called before any non-MOVE event and at the end of
 * an input drain, so ordering vs down/up/key is preserved. */
/* closure51-d: returns flags instead of handling them.
 * The input drain holds input_mutex (queue lifetime);
 * handle_flags does JNI IPCs, notification posting and
 * secure-storage Keystore+fsync, and on_input_queue_
 * destroyed waits on input_mutex on the MAIN thread --
 * handling flags under it turned a tap that requested a
 * secure backup into a main-thread ANR on rotation. The
 * drain collects flag words in order and handles them
 * after releasing input_mutex. */
static int64_t flush_pending_move(void) {
    if (!g.pending_move_valid) return 0;
    g.pending_move_valid = 0;
    pthread_mutex_lock(&g.mutex);
    int64_t flags = g.app ? _YEVyev__android__touch(
                                g.app, 2, g.pending_move_x,
                                g.pending_move_y)
                          : 0;
    pthread_mutex_unlock(&g.mutex);
    return flags;
}

/* Index of pointer_id in this event, or -1. */
static int motion_pointer_index(AInputEvent* event,
                                int pointer_id) {
    size_t count = AMotionEvent_getPointerCount(event);
    for (size_t i = 0; i < count; i++) {
        if (AMotionEvent_getPointerId(event, i) == pointer_id) {
            return (int)i;
        }
    }
    return -1;
}

static int64_t handle_input_event(AInputEvent* event) {
    crash_set_stage(YEV_STAGE_INPUT);
    int32_t type = AInputEvent_getType(event);
    int64_t flags = 0;
    if (type == AINPUT_EVENT_TYPE_MOTION) {
        int32_t raw_action = AMotionEvent_getAction(event);
        int32_t action = raw_action & AMOTION_EVENT_ACTION_MASK;
        if (AMotionEvent_getPointerCount(event) == 0) {
            /* closure53-d: getPointerId(0) below on an
             * empty motion event is out of contract. */
            crash_set_stage(YEV_STAGE_RUNNING);
            return 0;
        }
        size_t changed = (size_t)((raw_action &
            AMOTION_EVENT_ACTION_POINTER_INDEX_MASK) >>
            AMOTION_EVENT_ACTION_POINTER_INDEX_SHIFT);
        if (changed >= AMotionEvent_getPointerCount(event)) {
            changed = 0;
        }
        int pointer_id =
            AMotionEvent_getPointerId(event, changed);
        int new_active = g.active_pointer_id;
        int act = yev_touch_decide(action, pointer_id,
                                   g.active_pointer_id,
                                   &new_active);
        if (act == YEV_TOUCH_ACT_MOVE) {
            int index = motion_pointer_index(
                event, g.active_pointer_id);
            if (index >= 0) {
                /* Coalesce: remember, deliver at drain end. */
                g.pending_move_x =
                    px_to_dp(AMotionEvent_getX(event, index));
                g.pending_move_y =
                    px_to_dp(AMotionEvent_getY(event, index));
                g.pending_move_valid = 1;
            }
            crash_set_stage(YEV_STAGE_RUNNING);
            return 0;
        }
        if (act == YEV_TOUCH_ACT_IGNORE) {
            crash_set_stage(YEV_STAGE_RUNNING);
            return 0;
        }
        flags |= flush_pending_move();
        g.active_pointer_id = new_active;
        int index = (int)changed;
        if (act == YEV_TOUCH_ACT_END &&
            action == AMOTION_EVENT_ACTION_CANCEL) {
            int owner = motion_pointer_index(event, pointer_id);
            if (owner >= 0) index = owner;
        }
        int x = px_to_dp(AMotionEvent_getX(event, index));
        int y = px_to_dp(AMotionEvent_getY(event, index));
        pthread_mutex_lock(&g.mutex);
        if (g.app) {
            flags |= _YEVyev__android__touch(
                g.app, act == YEV_TOUCH_ACT_BEGIN ? 0 : 1, x, y);
        }
        pthread_mutex_unlock(&g.mutex);
    } else if (type == AINPUT_EVENT_TYPE_KEY &&
               AKeyEvent_getAction(event) == AKEY_EVENT_ACTION_DOWN) {
        int32_t keycode = AKeyEvent_getKeyCode(event);
        /* closure53-d: holding BACK/ENTER/TAB auto-repeats
         * ACTION_DOWN; each repeat navigated/submitted
         * again (one long press exited several screens).
         * Character and DEL repeats are intended typing. */
        if (AKeyEvent_getRepeatCount(event) > 0 &&
            (keycode == AKEYCODE_BACK ||
             keycode == AKEYCODE_ESCAPE ||
             keycode == AKEYCODE_ENTER ||
             keycode == AKEYCODE_NUMPAD_ENTER ||
             keycode == AKEYCODE_DPAD_CENTER ||
             keycode == AKEYCODE_BUTTON_A ||
             keycode == AKEYCODE_BUTTON_B ||
             keycode == AKEYCODE_TAB)) {
            crash_set_stage(YEV_STAGE_RUNNING);
            return 0;
        }
        /* Hardware keycodes are mapped to ASCII here.
         * Soft-keyboard commit/composing text (Arabic
         * included) arrives through the shim's real
         * EditText editor as nativeTextDelta deltas;
         * NativeActivity alone has no InputConnection. */
        /* closure61-d: full US-layout mapping in the
         * logic header (Caps Lock, Shift+digit/punct,
         * numpad, punctuation); Ctrl/Alt/Meta chords
         * commit no text instead of inserting the
         * letter (Ctrl+C typed "c"). */
        /* closure63-d: volume keys were consumed
         * (finishEvent handled=1) and mapped nowhere,
         * so they did nothing in-app. Route them to
         * the shim's AudioManager adjustment, the
         * Activity.onKeyDown default NativeActivity
         * input bypasses. Repeats are intended (hold
         * to raise/lower), like DEL. */
        int volume = yev_key_volume_adjust(keycode);
        if (volume != 0) {
            call_activity_int("yevAdjustVolume", volume);
            crash_set_stage(YEV_STAGE_RUNNING);
            return flags;
        }
        int32_t meta = AKeyEvent_getMetaState(event);
        int32_t unicode = yev_key_unicode(keycode, meta);
        /* closure62-d: DPAD arrows/center and Shift+Tab
         * were dead / moved focus the wrong way; the
         * control mapping (incl. DEL/ENTER/TAB/BACK) is
         * host-tested in the logic header. Arrow repeats
         * are intended (hold to move), like DEL. */
        int control = yev_key_control(keycode, meta);
        flags |= flush_pending_move();
        pthread_mutex_lock(&g.mutex);
        if (!g.app) {
            /* Destroy raced input: drop the key. */
        } else if (control != 0) {
            flags |= _YEVyev__android__key(g.app, control);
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
            flags |= _YEVyev__android__text(g.app, text);
        }
        pthread_mutex_unlock(&g.mutex);
    }
    crash_set_stage(YEV_STAGE_RUNNING);
    return flags;
}

static void* bridge_thread(void* unused) {
    (void)unused;
    /* closure44: own alt stack so SA_ONSTACK crash handling
     * works on this thread too, not only the main thread. */
    static char bridge_altstack[65536];
    stack_t alt;
    alt.ss_sp = bridge_altstack;
    alt.ss_size = sizeof(bridge_altstack);
    alt.ss_flags = 0;
    sigaltstack(&alt, NULL);
    gc_register_current_thread("bridge", 1);
    g.looper = ALooper_prepare(ALOOPER_PREPARE_ALLOW_NON_CALLBACKS);
    while (g.running) {
        pthread_mutex_lock(&g.mutex);
        if (g.input_queue && !g.input_attached) {
            AInputQueue_attachLooper(g.input_queue, g.looper, 1, NULL, NULL);
            g.input_attached = 1;
        }
        int64_t pending =
            atomic_exchange(&g.pending_size, 0);
        if (pending != 0 && g.app) {
            int density = g.density_milli > 0 ? g.density_milli : 1000;
            int pending_w = (int)(pending >> 32);
            int pending_h = (int)(pending & 0xFFFFFFFF);
            _YEVyev__android__resize(
                g.app, yev_px_to_dp(pending_w, density),
                yev_px_to_dp(pending_h, density), density);
            g.dirty = 1;
        } else if (pending != 0) {
            /* App not created yet: keep the size for the
             * first loop pass after creation.
             * closure55-d: restore only if still empty.
             * The plain store overwrote a NEWER size
             * resize_to_window had just published between
             * the exchange above and here, leaving the
             * layout at the stale size until the next
             * resize event. */
            int64_t expected = 0;
            atomic_compare_exchange_strong(
                &g.pending_size, &expected, pending);
        }
        /* Live-data poll: let the app apply off-touch
         * results (a spawned fetch landing) and return
         * flags. REDRAW/ANIMATE bits take effect in this
         * same pass; the full flag word is handled after
         * the mutex is released below, because handle_flags
         * locks it itself. */
        int64_t poll_flags = 0;
        if (g.app && _YEVyev__android__poll__flags) {
            poll_flags =
                _YEVyev__android__poll__flags(g.app);
            if (poll_flags & YEV_FLAG_REDRAW) g.dirty = 1;
            if (poll_flags & YEV_FLAG_ANIMATE_START) {
                g.animate = 1;
            }
            if (poll_flags & YEV_FLAG_ANIMATE_STOP) {
                g.animate = 0;
            }
        }
        /* Media animation: while the app asked for it
         * and is foregrounded with a window, every loop
         * pass is a new video frame (~30 fps via the
         * poll timeout below). */
        int animate_ms = yev_animate_poll_ms(
            g.animate, g.window != NULL, g.foreground);
        if (animate_ms >= 0) g.dirty = 1;
        int should_render = g.dirty && g.window != NULL;
        int do_probe = 0;
        if (should_render) {
            /* closure40: clear before rendering, not after:
             * render_locked re-sets dirty when the buffer is
             * unwritable or letterboxed, and clearing after
             * discarded that redraw, leaving a blank window. */
            g.dirty = 0;
            render_locked();
            if (crash_first_frame_done && g.pending_probe) {
                g.pending_probe = 0;
                do_probe = 1;
            }
        }
        /* closure49-d/50-d: frame pacing + deferred sensor
         * refresh/stop, decided under the mutex. The
         * bridge thread is the only thread that joins or
         * starts the sensor thread. */
        int poll_ms = yev_poll_timeout_ms(
            g.dirty, g.window != NULL, g.render_blocked,
            g.input_backlog);
        if (animate_ms >= 0 && poll_ms > animate_ms) {
            poll_ms = animate_ms;
        }
        /* closure55-d: claim atomically; read-then-clear
         * lost a refresh/stop requested between the two
         * (main thread sets them without g.mutex). */
        int sensor_act = yev_sensor_lifecycle_decide(
            atomic_exchange(&g.pending_sensor_refresh, 0),
            atomic_exchange(&g.pending_sensor_stop, 0));
        pthread_mutex_unlock(&g.mutex);
        if (poll_flags) {
            handle_flags(poll_flags);
        }
        if (sensor_act == YEV_SENSOR_ACT_REFRESH) {
            refresh_sensors();
        } else if (sensor_act == YEV_SENSOR_ACT_STOP) {
            stop_sensors();
        }
        if (do_probe) {
            /* closure46: probe AFTER unlocking. Both push_*
             * helpers lock g.mutex themselves; calling them
             * above (closure44) self-deadlocked the bridge
             * thread on its own non-recursive mutex right
             * after the first frame: UI rendered once, input
             * was never drained (dead buttons), and every
             * main-thread callback then blocked on the mutex
             * forever (ANR "لا يستجيب" on device). */
            push_sensor_capabilities();
            push_adapter_facts();
        }

        int ident = ALooper_pollOnce(poll_ms, NULL, NULL, NULL);
        if (ident == 1) {
            /* closure49-d: drain under input_mutex after
             * revalidating the queue is still the live one;
             * on_input_queue_destroyed waits on the same
             * mutex, so the framework cannot free the queue
             * mid-drain (the old captured-pointer drain could
             * use it after free). */
            pthread_mutex_lock(&g.input_mutex);
            AInputQueue* queue = g.input_queue;
            if (queue && g.input_attached) {
                AInputEvent* event = NULL;
                /* closure50-d: bounded batch; an input
                 * flood must not starve rendering or the
                 * running check (destroy join -> ANR).
                 * Leftovers set input_backlog so the next
                 * poll is immediate. */
                int budget = YEV_INPUT_DRAIN_BUDGET;
                /* closure51-d: flag words in event order,
                 * handled after input_mutex is released
                 * (see flush_pending_move). Budget bounds
                 * the count: at most budget+2 words. */
                int64_t pending_flags[YEV_INPUT_DRAIN_BUDGET + 2];
                int pending_count = 0;
                g.input_backlog = 0;
                while (AInputQueue_getEvent(queue, &event) >= 0) {
                    if (budget-- <= 0) {
                        /* Put it back: finishEvent with
                         * handled=0 would drop it; instead
                         * handle this one and stop after,
                         * so no event is lost. */
                        if (!AInputQueue_preDispatchEvent(
                                queue, event)) {
                            pending_flags[pending_count++] =
                                handle_input_event(event);
                            AInputQueue_finishEvent(
                                queue, event, 1);
                        }
                        g.input_backlog = 1;
                        break;
                    }
                    if (AInputQueue_preDispatchEvent(queue,
                                                     event)) {
                        continue;
                    }
                    pending_flags[pending_count++] =
                        handle_input_event(event);
                    AInputQueue_finishEvent(queue, event, 1);
                }
                pending_flags[pending_count++] =
                    flush_pending_move();
                pthread_mutex_unlock(&g.input_mutex);
                for (int i = 0; i < pending_count; i++) {
                    if (pending_flags[i]) {
                        handle_flags(pending_flags[i]);
                    }
                }
            } else {
                g.input_backlog = 0;
                pthread_mutex_unlock(&g.input_mutex);
            }
        }
    }
    /* closure50-d: reap the sensor thread here so
     * on_destroy only joins this thread (transitively
     * joining sensors) instead of joining both itself. */
    stop_sensors();
    yev_gc_thread_exit();
    /* This thread attached to the JVM for handle_flags /
     * call_activity_void; detach before exiting so ART can
     * drop its local-reference table (closure39-c). */
    jni_detach_current_thread();
    return NULL;
}

/* ---------- configuration ---------- */

static void read_configuration(int* density_milli, int* rtl,
                               int* night) {
    *density_milli = 1000;
    *rtl = 0;
    *night = 0;
    if (!g.activity || !g.activity->assetManager) return;
    AConfiguration* config = AConfiguration_new();
    if (!config) return;
    AConfiguration_fromAssetManager(config, g.activity->assetManager);
    int32_t dpi = AConfiguration_getDensity(config);
    /* Guarded: DENSITY_ANY/NONE are not physical densities
     * (closure38-a, yev_density_milli_from_dpi). */
    *density_milli = yev_density_milli_from_dpi(dpi);
    char language[3] = {0, 0, 0};
    AConfiguration_getLanguage(config, language);
    /* closure54-d: Pashto, Sindhi, Uyghur, Divehi and
     * Yiddish are RTL too; they laid out LTR.
     * closure62-d: Kashmiri was still missing; the list
     * is host-tested in the logic header now. */
    if (yev_language_rtl(language)) {
        *rtl = 1;
    }
    if (AConfiguration_getUiModeNight(config) ==
        ACONFIGURATION_UI_MODE_NIGHT_YES) {
        *night = 1;
    }
    AConfiguration_delete(config);
}

/* Framework callbacks run on the main thread: record the new
 * size and let the bridge thread apply it. Blocking here on
 * the render mutex froze the main thread behind a slow frame
 * (closure37 black screen + severe hang). */
static void resize_to_window(void) {
    if (!g.window) return;
    int32_t w = ANativeWindow_getWidth(g.window);
    int32_t h = ANativeWindow_getHeight(g.window);
    if (w <= 0 || h <= 0) return;
    atomic_store(&g.pending_size,
                 ((int64_t)w << 32) | (uint32_t)h);
    g.dirty = 1;
    if (g.looper) ALooper_wake(g.looper);
}

/* closure49-d: clear the launcher starting marker whenever
 * the activity is demonstrably alive, not only after the
 * first frame. Tapping the icon while the app already runs
 * rewrites the marker and starts the singleTop activity; if
 * no redraw followed, the marker survived a normal exit and
 * the next launch showed a false "died while starting"
 * dialog. */
static void clear_starting_marker(void) {
    if (!g.internal_path[0]) return;
    char marker[1100];
    snprintf(marker, sizeof(marker), "%s/yev_starting.txt",
             g.internal_path);
    unlink(marker);
}

static void send_lifecycle(int code) {
    if (code == LC_PAUSE || code == LC_STOP
        || code == LC_DESTROY) {
        /* Media never runs in the background: stop the
         * animation loop and any playing tone. The app
         * re-requests ANIMATE_START on resume if its
         * player is still playing. */
        g.animate = 0;
        stop_tone();
    }
    if (code == LC_PAUSE || code == LC_STOP) {
        crash_set_stage(YEV_STAGE_PAUSE);
    } else if (code == LC_DESTROY) {
        crash_set_stage(YEV_STAGE_DESTROY);
    } else {
        crash_set_stage(YEV_STAGE_LIFECYCLE);
    }
    if (!g.app) return;
    pthread_mutex_lock(&g.mutex);
    int64_t flags = g.app
        ? _YEVyev__android__lifecycle(g.app, code) : 0;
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
    g.foreground = 1;
    clear_starting_marker();
    send_lifecycle(LC_RESUME);
    poll_permission_result();
    /* Sensors are foreground-only; restart if still wanted.
     * closure49-d: deferred to the bridge thread so the
     * JNI adapter probe + sensor join/create never run on
     * the main thread. */
    request_sensor_refresh();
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
    g.foreground = 0;
    /* closure50-d: never join the sensor thread on the
     * main thread (ANR / double-join race). */
    request_sensor_stop();
    send_lifecycle(LC_PAUSE);
}
static void on_stop(ANativeActivity* activity) {
    (void)activity;
    g.foreground = 0;
    request_sensor_stop();
    send_lifecycle(LC_STOP);
}
static void on_destroy(ANativeActivity* activity) {
    (void)activity;
    atomic_store(&bridge_ever_destroyed, 1);
    g.foreground = 0;
    g.pending_sensor_refresh = 0;
    /* closure50-d: bridge thread reaps sensors at exit;
     * main joins only the bridge below. If the bridge
     * never started there is no sensor thread either
     * (refresh runs on the bridge), but stop directly as
     * a belt-and-braces fallback. */
    request_sensor_stop();
    if (!g.thread_started) stop_sensors();
    /* LC_DESTROY first, while activity/app are still valid:
     * handle_flags may call back into Java. */
    send_lifecycle(LC_DESTROY);
    g.running = 0;
    if (g.looper) ALooper_wake(g.looper);
    if (g.thread_started &&
        !pthread_equal(pthread_self(), g.thread)) {
        pthread_join(g.thread, NULL);
        g.thread_started = 0;
    }
    /* Null the handles only after the bridge/sensor threads
     * are joined (closure39-c): a shim callback or lifecycle
     * call racing destroy then sees NULL and returns instead
     * of dereferencing a dead activity/app. The YEV app
     * object itself is GC-owned and simply becomes
     * unreachable; onCreate memsets g for the next instance.
     * g.mutex stays initialised for any late window/input
     * callback that still locks it. */
    pthread_mutex_lock(&g.mutex);
    ANativeWindow* live_window = g.window;
    g.app = NULL;
    if (g.gc_root_box) {
        g.gc_root_box[0] = NULL;
        g.gc_root_box[1] = NULL;
        g.gc_root_box[2] = NULL;
    }
    g.window = NULL;
    g.input_queue = NULL;
    g.input_attached = 0;
    /* closure52-d: pending slots freed under the mutex
     * (see nativeWarmIntent). */
    free(g.pending_route);
    free(g.pending_shared);
    free(g.pending_uri);
    g.pending_route = NULL;
    g.pending_shared = NULL;
    g.pending_uri = NULL;
    g.pending_shared_len = 0;
    g.pending_uri_len = 0;
    g.has_pending_os = 0;
    pthread_mutex_unlock(&g.mutex);
    /* closure53-d: destroy without a window-destroyed
     * callback leaked the acquire ref from
     * on_window_created (memset in the next onCreate
     * lost the pointer). Release exactly the live one;
     * a replaced window was already released there. */
    if (live_window) ANativeWindow_release(live_window);
    g.looper = NULL;
    g.activity = NULL;
    g.pending_permission = 0;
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
    if (ANativeWindow_setBuffersGeometry(
            window, 0, 0, WINDOW_FORMAT_RGBA_8888) != 0) {
        LOGE("setBuffersGeometry(RGBA_8888) failed");
    }
    /* closure51-d: do NOT lock/fill the buffer here. This
     * callback runs on the main thread and
     * ANativeWindow_lock can block indefinitely when the
     * compositor stops consuming buffers -- the exact
     * ANR closure50-d removed from render_locked, still
     * present on every window creation/rotation. Mark
     * dirty and wake the bridge thread, which renders
     * the first frame (its poll is immediate when dirty
     * with a window). */
    pthread_mutex_lock(&g.mutex);
    ANativeWindow* previous = g.window;
    g.window = window;
    g.dirty = 1;
    g.render_blocked = 0;
    pthread_mutex_unlock(&g.mutex);
    if (previous && previous != window) {
        /* A created callback without a matching destroyed
         * for the old window leaked its acquire ref. */
        ANativeWindow_release(previous);
    }
    if (g.looper) ALooper_wake(g.looper);
    crash_set_stage(YEV_STAGE_WINDOW);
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
    /* Never render on the main thread: mark dirty and let the
     * bridge thread draw (closure37). */
    g.dirty = 1;
    g.render_blocked = 0;
    if (g.looper) ALooper_wake(g.looper);
}
static void on_window_destroyed(ANativeActivity* activity,
                                ANativeWindow* window) {
    (void)activity;
    pthread_mutex_lock(&g.mutex);
    int was_live = g.window == window;
    if (was_live) g.window = NULL;
    pthread_mutex_unlock(&g.mutex);
    /* closure53-d: a destroyed callback for a window
     * already replaced by on_window_created released it
     * a second time there (closure51-d added that
     * release): refcount underflow on the framework's
     * ANativeWindow. Release only the live window;
     * replaced ones were released at replacement. */
    if (was_live) ANativeWindow_release(window);
}
static void on_input_queue_created(ANativeActivity* activity,
                                   AInputQueue* queue) {
    (void)activity;
    /* closure53-d: a created callback replacing a live
     * queue (no destroyed first) left the old queue
     * attached to the bridge looper; the framework then
     * freed it after its destroyed callback, which saw
     * a different g.input_queue and never detached --
     * the looper held a freed queue. Detach the old one
     * here under input_mutex (drain exclusion, same
     * lock order as on_input_queue_destroyed). */
    pthread_mutex_lock(&g.input_mutex);
    pthread_mutex_lock(&g.mutex);
    if (g.input_queue && g.input_queue != queue &&
        g.input_attached) {
        AInputQueue_detachLooper(g.input_queue);
    }
    if (g.input_queue != queue) {
        g.active_pointer_id = -1;
        g.pending_move_valid = 0;
    }
    g.input_queue = queue;
    g.input_attached = 0;
    pthread_mutex_unlock(&g.mutex);
    pthread_mutex_unlock(&g.input_mutex);
    if (g.looper) ALooper_wake(g.looper);
}
static void on_input_queue_destroyed(ANativeActivity* activity,
                                     AInputQueue* queue) {
    (void)activity;
    /* closure49-d: wait for any in-progress drain; the
     * framework frees the queue when this callback returns. */
    pthread_mutex_lock(&g.input_mutex);
    pthread_mutex_lock(&g.mutex);
    if (g.input_queue == queue) {
        if (g.input_attached) AInputQueue_detachLooper(queue);
        g.input_queue = NULL;
        g.input_attached = 0;
        g.active_pointer_id = -1;
        g.pending_move_valid = 0;
    }
    pthread_mutex_unlock(&g.mutex);
    pthread_mutex_unlock(&g.input_mutex);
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
    g.night = night;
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
    if (!activity || !activity->callbacks) return;
    /* Crash self-report first, before GC registration or any
     * YEV allocation: a startup abort must still leave the
     * record the next launch shows on screen. */
    crash_install(activity->internalDataPath);
    crash_first_frame_done = 0; /* closure44: per-creation */
    crash_set_stage(YEV_STAGE_GC_REGISTER);
    memset(&g, 0, sizeof(g));
    atomic_init(&g.pending_size, 0);
    atomic_init(&g.pending_permission, 0);
    atomic_init(&g.perm_known_code, -1);
    /* closure55-d: cross-thread flags (see Bridge). */
    atomic_init(&g.dirty, 0);
    atomic_init(&g.render_blocked, 0);
    atomic_init(&g.foreground, 0);
    atomic_init(&g.pending_sensor_refresh, 0);
    atomic_init(&g.pending_sensor_stop, 0);
    atomic_init(&g.density_milli, 0);
    atomic_init(&g.night, 0);
    atomic_init(&g.pending_probe, 0);
    pthread_mutex_init(&g.mutex, NULL);
    pthread_mutex_init(&g.input_mutex, NULL);
    pthread_mutex_init(&g.secure_mutex, NULL);
    g.active_pointer_id = -1;
    g.activity = activity;
    g.running = 1;
    g.perm_known_code = -1;
    /* GC root box + main-thread registration BEFORE the
     * first YEV allocation below (closure38-e: without a
     * registered thread the collector skips forever and
     * the heap grows ~30 MB per frame until Android kills
     * the app). Register first with a NULL root, then
     * allocate the box and re-register (idempotent slot
     * update) so even the box allocation itself runs on a
     * registered thread with a current root (closure42:
     * on recreation the previous root was already cleared
     * by on_destroy). */
    gc_register_current_thread("main", 0);
    g.gc_root_box = (void**)yev_rt_alloc_zero(64);
    gc_register_current_thread("main", 0);
    crash_set_stage(YEV_STAGE_CREATE_APP);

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
    g.night = night;

    char state_path[1024];
    const char* internal = activity->internalDataPath;
    if (!internal) internal = ".";
    snprintf(g.internal_path, sizeof(g.internal_path), "%s",
             internal);
    snprintf(state_path, sizeof(state_path), "%s/yev_state.txt",
             internal);
    YevSeq* path = yev_rt_string_from(state_path,
                                      (int64_t)strlen(state_path));
    g.app = _YEVyev__android__create(path, 360, 640, density, rtl, night);
    crash_set_stage(YEV_STAGE_APP_CREATED);
    if (g.gc_root_box) g.gc_root_box[0] = g.app;
    LOGI("created: sdk=%d density_milli=%d rtl=%d night=%d "
         "saved_state=%zu state=%s",
         activity->sdkVersion, density, rtl, night, saved_state_size,
         state_path);

    /* closure58-d: every delivery below returns flag
     * words (the warm-intent path honours them); the
     * cold-start/pending deliveries discarded them, so
     * a deep link or shared text that asked for NOTIFY/
     * HAPTIC/SHARE/SECURE work at cold start silently
     * never did it. Accumulate and handle once the
     * bridge thread exists (below). Also, the intent
     * URI was re-delivered on every recreation: the
     * Java shim guards shared text with
     * savedInstanceState, but this read had no guard,
     * so a process-death restore re-navigated the
     * original deep link. saved_state is non-NULL
     * exactly on recreation with saved state. */
    int64_t cold_flags = 0;
    int64_t uri_len = 0;
    char* uri = saved_state ? NULL
                            : intent_data_uri(&uri_len);
    if (uri) {
        YevSeq* link = yev_rt_string_from(uri, uri_len);
        pthread_mutex_lock(&g.mutex);
        int64_t result = _YEVyev__android__deep__link(g.app, link);
        pthread_mutex_unlock(&g.mutex);
        if (result > 0) cold_flags |= result;
        /* closure66-d: the URI itself was logged whole.
         * A deep link is sender-controlled and can carry
         * tokens in its query; logcat is readable by
         * other tooling on the device. The warm path
         * already logs only the result. */
        LOGI("deep link -> %lld", (long long)result);
        free(uri);
    }

    /* closure44: sensor/adapter JNI probing deferred until
     * after the first posted frame (bridge thread below).
     * It sat between tap and first frame, so any fault in
     * it killed the app before anything was visible and
     * before the crash banner could ever render. */
    g.pending_probe = 1;
    /* closure52-d: take the pending tuple/slots under the
     * mutex (see nativeWarmIntent), then deliver unlocked
     * apart from the per-call YEV lock below. */
    int pending_os[6];
    int has_pending_os;
    char* pending_route;
    char* pending_shared;
    char* pending_uri;
    int64_t pending_shared_len;
    int64_t pending_uri_len;
    pthread_mutex_lock(&g.mutex);
    has_pending_os = g.has_pending_os;
    g.has_pending_os = 0;
    for (int i = 0; i < 6; i++) pending_os[i] = g.pending_os[i];
    pending_route = g.pending_route;
    pending_shared = g.pending_shared;
    pending_uri = g.pending_uri;
    pending_shared_len = g.pending_shared_len;
    pending_uri_len = g.pending_uri_len;
    g.pending_route = NULL;
    g.pending_shared = NULL;
    g.pending_uri = NULL;
    g.pending_shared_len = 0;
    g.pending_uri_len = 0;
    pthread_mutex_unlock(&g.mutex);
    if (pending_uri && pending_uri_len > 0) {
        YevSeq* link = yev_rt_string_from(
            pending_uri, pending_uri_len);
        pthread_mutex_lock(&g.mutex);
        int64_t result =
            _YEVyev__android__deep__link(g.app, link);
        pthread_mutex_unlock(&g.mutex);
        if (result > 0) cold_flags |= result;
    }
    free(pending_uri);
    if (has_pending_os) {
        pthread_mutex_lock(&g.mutex);
        cold_flags |= _YEVyev__android__os__settings(
            g.app, pending_os[0], pending_os[1],
            pending_os[2], pending_os[3], pending_os[4],
            pending_os[5]);
        pthread_mutex_unlock(&g.mutex);
    }
    if (pending_route || pending_shared) {
        char* route = pending_route;
        char* shared = pending_shared;
        if (route && yev_notif_route_valid(route)) {
            char link_text[128];
            snprintf(link_text, sizeof(link_text),
                     "hisabati://app%s", route);
            YevSeq* link = yev_rt_string_from(
                link_text, (int64_t)strlen(link_text));
            pthread_mutex_lock(&g.mutex);
            int64_t result =
                _YEVyev__android__deep__link(g.app, link);
            pthread_mutex_unlock(&g.mutex);
            if (result > 0) cold_flags |= result;
        }
        if (shared && pending_shared_len > 0 &&
            pending_shared_len <= YEV_SHARE_MAX_BYTES) {
            YevSeq* text = yev_rt_string_from(
                shared, pending_shared_len);
            pthread_mutex_lock(&g.mutex);
            cold_flags |=
                _YEVyev__android__shared__text(g.app, text);
            pthread_mutex_unlock(&g.mutex);
        }
        free(route);
        free(shared);
    }
    if (create_bridge_thread(&g.thread, bridge_thread) == 0) {
        g.thread_started = 1;
    } else {
        LOGE("failed to start bridge thread");
    }
    if (cold_flags) handle_flags(cold_flags);
}
