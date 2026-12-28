package com.yev.hisabati;

/**
 * Pure-Java mirror of the hardware-session decision layer
 * (std/hardware_sessions.yev / yev_hs_* in
 * android/yev_android_logic.h), for the parts of the session
 * contract the toolchain shim itself must decide: permission
 * result classification and lifecycle actions. No Android
 * imports, so it is host-tested on the JVM
 * (android/tests/YevSessionPolicyTest.java) exactly like
 * YevA11yTree. The app developer writes only YEV; this is
 * embedder code. It starts no hardware session and holds no
 * biometric data of any kind.
 */
final class YevSessionPolicy {
    // Kinds (ADP_* / HS_* ids).
    static final int KIND_CAMERA = 1;
    static final int KIND_LOCATION = 2;
    static final int KIND_AUDIO_RECORD = 3;
    static final int KIND_BIOMETRIC = 4;
    static final int KIND_AUDIO_PLAYBACK = 5;
    static final int KIND_BLUETOOTH = 6;
    static final int KIND_NFC = 7;

    // Session states.
    static final int STATE_IDLE = 0;
    static final int STATE_ACTIVE = 2;
    static final int STATE_PAUSED = 3;
    static final int STATE_CLOSING = 4;
    static final int STATE_INTERRUPTED = 6;

    // Lifecycle events.
    static final int LC_RESUME = 1;
    static final int LC_PAUSE = 2;
    static final int LC_STOP = 3;
    static final int LC_DESTROY = 4;
    static final int LC_CONFIG_CHANGE = 5;
    static final int LC_PROCESS_DEATH = 6;
    static final int LC_FOCUS_GAIN = 7;
    static final int LC_FOCUS_LOSS = 8;

    // Actions.
    static final int ACT_CONTINUE = 0;
    static final int ACT_PAUSE = 1;
    static final int ACT_STOP = 2;
    static final int ACT_CANCEL = 3;
    static final int ACT_KEEP_FGS = 4;
    static final int ACT_RESTART = 5;
    static final int ACT_RECONFIGURE = 6;
    static final int ACT_USER_ACTION = 7;

    // Permission states (ADP_PERM_*).
    static final int PERM_GRANTED = 1;
    static final int PERM_DENIED = 2;
    static final int PERM_DENIED_FOREVER = 3;
    static final int PERM_LIMITED = 4;
    static final int PERM_CANCELLED = 7;

    // Error categories (HS_CAT_*).
    static final int CAT_NONE = 0;
    static final int CAT_USER = 1;
    static final int CAT_PERMISSION = 2;
    static final int CAT_HARDWARE = 3;
    static final int CAT_CONFIG = 5;
    static final int CAT_TRANSIENT = 6;
    static final int CAT_FATAL = 7;
    static final int CAT_SECURITY = 8;

    private YevSessionPolicy() {
    }

    /**
     * Bridge permission-result code: 1 granted, 0 denied
     * (rationale may be shown), 2 denied-forever. An empty
     * grant array means the request was interrupted; the
     * shim forwards nothing in that case (returns -1 here).
     */
    static int permissionResultCode(boolean granted,
                                    boolean rationale,
                                    boolean resultPresent) {
        if (!resultPresent) {
            return -1;
        }
        if (granted) {
            return 1;
        }
        return rationale ? 0 : 2;
    }

    /** Permission state for an OS permission result. */
    static int permResultState(boolean granted,
                               boolean rationale,
                               boolean resultPresent) {
        if (!resultPresent) {
            return PERM_CANCELLED;
        }
        if (granted) {
            return PERM_GRANTED;
        }
        return rationale ? PERM_DENIED : PERM_DENIED_FOREVER;
    }

    static boolean isCapture(int kind) {
        return kind == KIND_CAMERA || kind == KIND_AUDIO_RECORD;
    }

    /** Lifecycle interruption matrix (hs_lifecycle_action). */
    static int lifecycleAction(int kind, int lcEvent, int state,
                               boolean fgsRunning,
                               boolean backgroundGranted) {
        if (state == STATE_IDLE || state == STATE_CLOSING) {
            return ACT_CONTINUE;
        }
        if (lcEvent == LC_DESTROY) {
            return ACT_STOP;
        }
        if (lcEvent == LC_RESUME || lcEvent == LC_FOCUS_GAIN) {
            if (state == STATE_INTERRUPTED
                    || state == STATE_PAUSED) {
                return ACT_RESTART;
            }
            return ACT_CONTINUE;
        }
        if (lcEvent == LC_CONFIG_CHANGE) {
            return kind == KIND_CAMERA
                ? ACT_RECONFIGURE : ACT_CONTINUE;
        }
        if (lcEvent == LC_PROCESS_DEATH) {
            return ACT_STOP;
        }
        if (kind == KIND_BIOMETRIC) {
            return ACT_CANCEL;
        }
        if (kind == KIND_NFC) {
            return ACT_STOP;
        }
        if (isCapture(kind)) {
            return fgsRunning ? ACT_KEEP_FGS : ACT_STOP;
        }
        if (kind == KIND_LOCATION) {
            return (backgroundGranted || fgsRunning)
                ? ACT_CONTINUE : ACT_PAUSE;
        }
        return ACT_CONTINUE;
    }

    /**
     * Process-death restore: capture, prompt and NFC never
     * auto-restart; location / bluetooth may with the grant.
     */
    static int restoreAction(int kind, boolean wasActive,
                             int permState,
                             boolean focusRegranted) {
        if (!wasActive) {
            return ACT_CONTINUE;
        }
        if (kind == KIND_LOCATION) {
            return (permState == PERM_GRANTED
                    || permState == PERM_LIMITED)
                ? ACT_RESTART : ACT_USER_ACTION;
        }
        if (kind == KIND_BLUETOOTH) {
            return permState == PERM_GRANTED
                ? ACT_RESTART : ACT_USER_ACTION;
        }
        if (kind == KIND_AUDIO_PLAYBACK) {
            return focusRegranted ? ACT_RESTART : ACT_USER_ACTION;
        }
        return ACT_USER_ACTION;
    }

    /** Stale-generation callback gate (generation 0 = local). */
    static boolean callbackIsStale(int generation, int current) {
        return generation != 0 && generation != current;
    }

    /** Deterministic capped backoff, same numbers as YEV/C. */
    static int backoffMs(int consecutiveFailures) {
        int attempt = consecutiveFailures;
        if (attempt < 1) {
            attempt = 1;
        }
        if (attempt > 6) {
            attempt = 6;
        }
        int delay = 250;
        for (int i = 1; i < attempt; i++) {
            delay *= 2;
        }
        if (delay > 8000) {
            delay = 8000;
        }
        return delay + (attempt * 137) % 250;
    }

    /** Error taxonomy over unified outcomes (ADP_* + HS_*). */
    static int outcomeCategory(int outcome) {
        switch (outcome) {
            case 1: return CAT_NONE;          // OK
            case 3: return CAT_USER;          // CANCELLED
            case 2: return CAT_PERMISSION;    // DENIED
            case 4:                           // UNAVAILABLE
            case 12: return CAT_HARDWARE;     // INTERRUPTED
            case 5: return CAT_CONFIG;        // INVALID
            case 6:                           // BUSY
            case 10:                          // TIMEOUT
            case 8:                           // NOT_READY
            case 11:                          // STALE_CALLBACK
            case 14: return CAT_TRANSIENT;    // CONFLICT
            case 9: return CAT_SECURITY;      // LOCKED_OUT
            default: return CAT_FATAL;
        }
    }

    static boolean errorRetryable(int category, int outcome) {
        if (category == CAT_TRANSIENT) {
            return true;
        }
        return category == CAT_HARDWARE && outcome == 12;
    }
}
