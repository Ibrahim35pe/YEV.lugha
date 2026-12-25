package com.yev.tasks;

/**
 * Host test for YevSessionPolicy (pure Java, no Android).
 * Run by scripts/check_deepen13_android.py.
 */
public final class YevSessionPolicyTest {
    private static int passed;
    private static int failed;

    private static void check(String name, boolean cond) {
        if (cond) {
            passed++;
            System.out.println("ok - " + name);
        } else {
            failed++;
            System.out.println("FAIL - " + name);
        }
    }

    public static void main(String[] args) {
        check("permission result codes",
            YevSessionPolicy.permissionResultCode(true, false, true) == 1
            && YevSessionPolicy.permissionResultCode(false, true, true) == 0
            && YevSessionPolicy.permissionResultCode(false, false, true) == 2
            && YevSessionPolicy.permissionResultCode(false, false, false) == -1);
        check("perm result states",
            YevSessionPolicy.permResultState(true, false, true)
                == YevSessionPolicy.PERM_GRANTED
            && YevSessionPolicy.permResultState(false, true, true)
                == YevSessionPolicy.PERM_DENIED
            && YevSessionPolicy.permResultState(false, false, true)
                == YevSessionPolicy.PERM_DENIED_FOREVER
            && YevSessionPolicy.permResultState(false, false, false)
                == YevSessionPolicy.PERM_CANCELLED);
        check("capture stops in background without FGS",
            YevSessionPolicy.lifecycleAction(
                YevSessionPolicy.KIND_CAMERA,
                YevSessionPolicy.LC_PAUSE,
                YevSessionPolicy.STATE_ACTIVE, false, false)
                == YevSessionPolicy.ACT_STOP
            && YevSessionPolicy.lifecycleAction(
                YevSessionPolicy.KIND_AUDIO_RECORD,
                YevSessionPolicy.LC_PAUSE,
                YevSessionPolicy.STATE_ACTIVE, true, false)
                == YevSessionPolicy.ACT_KEEP_FGS);
        check("biometric cancels, NFC stops on background",
            YevSessionPolicy.lifecycleAction(
                YevSessionPolicy.KIND_BIOMETRIC,
                YevSessionPolicy.LC_PAUSE,
                YevSessionPolicy.STATE_ACTIVE, false, false)
                == YevSessionPolicy.ACT_CANCEL
            && YevSessionPolicy.lifecycleAction(
                YevSessionPolicy.KIND_NFC,
                YevSessionPolicy.LC_PAUSE,
                YevSessionPolicy.STATE_ACTIVE, false, false)
                == YevSessionPolicy.ACT_STOP);
        check("location pauses without background grant",
            YevSessionPolicy.lifecycleAction(
                YevSessionPolicy.KIND_LOCATION,
                YevSessionPolicy.LC_STOP,
                YevSessionPolicy.STATE_ACTIVE, false, false)
                == YevSessionPolicy.ACT_PAUSE
            && YevSessionPolicy.lifecycleAction(
                YevSessionPolicy.KIND_LOCATION,
                YevSessionPolicy.LC_STOP,
                YevSessionPolicy.STATE_ACTIVE, false, true)
                == YevSessionPolicy.ACT_CONTINUE);
        check("destroy stops, config reconfigures camera only",
            YevSessionPolicy.lifecycleAction(
                YevSessionPolicy.KIND_BLUETOOTH,
                YevSessionPolicy.LC_DESTROY,
                YevSessionPolicy.STATE_ACTIVE, false, false)
                == YevSessionPolicy.ACT_STOP
            && YevSessionPolicy.lifecycleAction(
                YevSessionPolicy.KIND_CAMERA,
                YevSessionPolicy.LC_CONFIG_CHANGE,
                YevSessionPolicy.STATE_ACTIVE, false, false)
                == YevSessionPolicy.ACT_RECONFIGURE
            && YevSessionPolicy.lifecycleAction(
                YevSessionPolicy.KIND_LOCATION,
                YevSessionPolicy.LC_CONFIG_CHANGE,
                YevSessionPolicy.STATE_ACTIVE, false, false)
                == YevSessionPolicy.ACT_CONTINUE);
        check("restore never auto-restarts capture/prompt/NFC",
            YevSessionPolicy.restoreAction(
                YevSessionPolicy.KIND_CAMERA, true,
                YevSessionPolicy.PERM_GRANTED, true)
                == YevSessionPolicy.ACT_USER_ACTION
            && YevSessionPolicy.restoreAction(
                YevSessionPolicy.KIND_BIOMETRIC, true,
                YevSessionPolicy.PERM_GRANTED, true)
                == YevSessionPolicy.ACT_USER_ACTION
            && YevSessionPolicy.restoreAction(
                YevSessionPolicy.KIND_NFC, true,
                YevSessionPolicy.PERM_GRANTED, true)
                == YevSessionPolicy.ACT_USER_ACTION
            && YevSessionPolicy.restoreAction(
                YevSessionPolicy.KIND_LOCATION, true,
                YevSessionPolicy.PERM_LIMITED, false)
                == YevSessionPolicy.ACT_RESTART);
        check("stale callback gate",
            YevSessionPolicy.callbackIsStale(1, 2)
            && !YevSessionPolicy.callbackIsStale(2, 2)
            && !YevSessionPolicy.callbackIsStale(0, 2));
        check("backoff capped and deterministic",
            YevSessionPolicy.backoffMs(1) == 387
            && YevSessionPolicy.backoffMs(3) == 1161
            && YevSessionPolicy.backoffMs(99) <= 8250);
        check("error taxonomy",
            YevSessionPolicy.outcomeCategory(2)
                == YevSessionPolicy.CAT_PERMISSION
            && YevSessionPolicy.outcomeCategory(9)
                == YevSessionPolicy.CAT_SECURITY
            && YevSessionPolicy.outcomeCategory(99)
                == YevSessionPolicy.CAT_FATAL
            && YevSessionPolicy.errorRetryable(
                YevSessionPolicy.CAT_TRANSIENT, 6)
            && !YevSessionPolicy.errorRetryable(
                YevSessionPolicy.CAT_FATAL, 7));

        System.out.println("CHECKS passed=" + passed
            + " failed=" + failed);
        if (failed == 0) {
            System.out.println("SESSION POLICY JAVA TEST PASSED");
        } else {
            System.exit(1);
        }
    }
}
