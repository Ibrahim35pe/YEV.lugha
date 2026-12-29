package com.yev.tasks;

import android.app.Activity;
import android.app.NativeActivity;
import android.app.UiModeManager;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.graphics.Insets;
import android.graphics.Rect;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.graphics.Color;
import android.os.Handler;
import android.os.Looper;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.view.KeyEvent;
import android.view.SurfaceView;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
import android.view.inputmethod.InputConnectionWrapper;
import android.view.inputmethod.InputMethodManager;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityManager;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityNodeProvider;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.List;

/**
 * Toolchain-internal Android embedder shim — the same role
 * FlutterActivity plays for Dart. The app developer writes
 * only YEV; this class exists because three platform surfaces
 * cannot be reached from native code alone:
 *
 *   1. AccessibilityNodeProvider must be subclassed for
 *      TalkBack to see the custom-drawn YEV UI as a virtual
 *      view hierarchy (name/role/value/state/actions/focus).
 *   2. NativeActivity never forwards onNewIntent, so warm
 *      deep links, notification taps and incoming shares
 *      would be lost.
 *   3. onActivityResult / onRequestPermissionsResult have no
 *      native delivery either (file pickers, permission).
 *
 * Everything else (rendering, input, sensors, keystore,
 * notifications, haptics) stays in the C bridge. Text is
 * rendered by the YEV outline-font engine into the canvas
 * pixels the bridge blits (Arabic shaping, bidi ordering and
 * anti-aliasing in std/gfx.yev, closure34-d); there is no
 * platform Paint/StaticLayout text layer, so on-device text
 * looks exactly like the headless rendering. This shim
 * contains no app logic: it forwards platform events to
 * native code and renders the YEV semantic tree to the
 * accessibility framework.
 */
public class YevActivity extends NativeActivity {
    static {
        // Load libyev.so through this class's classloader at
        // class-init time. Relying on NativeActivity's
        // meta-data load alone left the native methods below
        // unbound on device (UnsatisfiedLinkError at the first
        // nativeOsSettings call, app exits on tap).
        System.loadLibrary("yev");
    }

    // Must match the request code the C bridge passes to
    // requestPermissions (yev_android_bridge.c).
    private static final int REQUEST_NOTIFICATION = 1001;
    private static final int REQUEST_IMPORT = 2001;
    private static final int REQUEST_EXPORT = 2002;
    // SAF import cap: mirrors YEV_FILE_MAX_BYTES in
    // yev_android_logic.h (16 MiB, raised from 256 KiB
    // in closure36-a; see the header for the rationale).
    private static final int FILE_MAX_BYTES = 16777216;
    // Outcome codes mirror yev_android_logic.h.
    private static final int OUTCOME_OK = 0;
    private static final int OUTCOME_NOT_FOUND = 3;
    private static final int OUTCOME_TOO_BIG = 8;
    private static final int OUTCOME_GRANT_DENIED = 9;
    private static final int OUTCOME_UNAVAILABLE = 11;
    private static final int OUTCOME_CANCELLED = 20;
    // OS-settings bits mirror yev_tasks.yev YEV_OS_*.
    private static final int OS_HIGH_CONTRAST = 1;
    private static final int OS_REDUCED_MOTION = 2;
    private static final int OS_TOUCH_EXPLORATION = 4;
    private static final int OS_A11Y_ENABLED = 8;
    private static final int OS_COLOR_INVERSION = 16;
    private static final int OS_BOLD_TEXT = 32;
    // closure59-d: system dark / RTL while running (the
    // closure58-d named remainder). Dark and RTL were
    // seeded only at create (bridge read_configuration),
    // and configChanges includes uiMode|locale|
    // layoutDirection, so flipping the system theme or
    // language while the app ran never reached YEV: the
    // canvas kept the create-time theme/direction until
    // process restart. The bits ride the existing
    // OS-settings push (forced fresh on
    // onConfigurationChanged and onResume, so a change
    // made in Settings while paused also lands); each
    // app applies them only when the system value
    // actually changes, so routine insets pushes never
    // override the user's own dark toggle.
    private static final int OS_SYSTEM_DARK = 64;
    private static final int OS_SYSTEM_RTL = 128;

    // closure51-d: set in onDestroy; worker-thread and
    // runOnUiThread callbacks of a destroyed instance
    // must not deliver into the recreated instance or
    // start activities from a dead activity.
    private volatile boolean destroyed;
    private View a11yHost;
    private volatile YevA11yTree cachedTree;
    private volatile long cachedTreeAtMs;
    // closure61-d: invalidation generation. A parse
    // racing yevA11yChanged wrote its (pre-change) tree
    // back over the invalidation, serving the stale
    // tree until the TTL expired.
    private volatile int cachedTreeGeneration;
    private boolean a11yChangePending;
    private int lastInsetL;
    private int lastInsetT;
    private int lastInsetR;
    private int lastInsetB;
    // closure46: last OS-settings tuple actually sent native.
    // pushOsSettings fires on every insets dispatch (each
    // keyboard-animation frame); an unchanged tuple must not
    // re-enter native code on the main thread and contend
    // for the bridge mutex behind a rendering frame.
    private int[] lastOsSettings;
    // closure50-d: cached OS-settings bits + when they were
    // read. pushOsSettings computed the tuple (three
    // Settings provider IPCs + AccessibilityManager calls)
    // BEFORE the unchanged-tuple dedup, and it runs on
    // every insets dispatch -- each keyboard-animation
    // frame on the main thread. Insets change per frame;
    // these bits change when the user flips a system
    // setting, so reuse them for a second between reads
    // (forced fresh on create/resume/config-change).
    private int cachedOsBits;
    private long cachedOsBitsAtMs = -1;
    // IME editor bridge: NativeActivity has no
    // InputConnection, so ANativeActivity_showSoftInput
    // had no editor to attach to and the keyboard never
    // appeared (and Arabic commit text could not reach
    // native code at all). A real 1x1 transparent EditText
    // owns the IME composing region; its changes are
    // diffed (YevImeDiff) and forwarded as delete+insert
    // deltas. The visible field stays the YEV-drawn one.
    private EditText imeEditor;
    private String imeLastSent = "";
    private boolean imeSyncing;
    private final Handler mainHandler =
        new Handler(Looper.getMainLooper());
    private Runnable pendingInsetsPush;
    private int lastImeBottomPx;

    // ---- native entry points (yev_android_bridge.c) ----
    private native void nativeWarmIntent(String uri,
                                         String route,
                                         String sharedText);
    private native void nativePermissionResult(int code);
    private native void nativeFileResult(int op, int outcome,
                                         String text);
    private native void nativeOsSettings(int fontScaleMilli,
                                         int safeL, int safeT,
                                         int safeR, int safeB,
                                         int osBits);
    private native String nativeA11yTree();
    private native boolean nativeA11yAction(int index,
                                            int androidAction,
                                            String arg);
    private native String nativeExportText();
    private native void nativeTextDelta(int deleteCodepoints,
                                        String insert);
    // Embedded media state (YevMedia -> bridge -> YEV).
    native void nativeMediaEvent(int id, int state,
                                 int positionMs,
                                 int durationMs);
    private YevMedia media;

    // Called from native code on YEV_FLAG_MEDIA with the
    // queued std/media_player.yev commands.
    public void yevMediaCommand(String commands) {
        if (media == null) {
            media = new YevMedia(this);
        }
        media.command(commands);
    }
    private native void nativeImeKey(int code);

    // Crash self-report (closure43): the user cannot read
    // logcat. An uncaught Java exception is recorded in the
    // same <files>/yev_crash.txt the native bridge writes
    // (signal=0 stage=12 msg=...); the YEV app shows it on
    // the next launch with a dismiss button. Installed
    // before super.onCreate so shim/startup failures count.
    // closure51-d: install once per process. Every
    // onCreate (each rotation/recreation) used to wrap
    // the previous handler again -- the chain grew
    // without bound, every link wrote the crash file,
    // and each link captured its Activity (getFilesDir),
    // leaking every destroyed instance for the life of
    // the process. The one handler uses the application
    // context, which outlives any activity legitimately.
    private static boolean crashReporterInstalled;

    private void installCrashReporter() {
        synchronized (YevActivity.class) {
            if (crashReporterInstalled) {
                return;
            }
            crashReporterInstalled = true;
        }
        final android.content.Context appContext =
                getApplicationContext();
        final Thread.UncaughtExceptionHandler previous =
                Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler(
                new Thread.UncaughtExceptionHandler() {
                    @Override
                    public void uncaughtException(
                            Thread thread, Throwable error) {
                        try {
                            String message = error.getClass()
                                    .getSimpleName()
                                    + ": "
                                    + String.valueOf(
                                            error.getMessage());
                            message = message
                                    .replace('\n', ' ')
                                    .replace('\r', ' ');
                            if (message.length() > 160) {
                                message = message
                                        .substring(0, 160);
                            }
                            String record = "YEVCrash1"
                                    + " signal=0 stage=12 msg="
                                    + message + "\n";
                            File file = new File(
                                    appContext.getFilesDir(),
                                    "yev_crash.txt");
                            FileOutputStream out =
                                    new FileOutputStream(file);
                            try {
                                out.write(record.getBytes(
                                        "UTF-8"));
                                out.getFD().sync();
                            } finally {
                                out.close();
                            }
                        } catch (Throwable ignored) {
                            // Never mask the original crash.
                        }
                        if (previous != null) {
                            previous.uncaughtException(
                                    thread, error);
                        }
                    }
                });
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        installCrashReporter();
        super.onCreate(savedInstanceState);
        installEdgeToEdge();
        installImeEditor();
        installAccessibilityHost();
        installInsetsListener();
        pushOsSettings(true);
        // Cold-start extras (notification route, shared text).
        // The data URI itself is read by the C bridge at
        // startup; forwarding it again is idempotent. Guarded
        // by savedInstanceState so a rotation does not
        // re-import shared text.
        if (savedInstanceState == null) {
            forwardIntent(getIntent(), false);
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        // Warm deep link / notification tap / share: the path
        // NativeActivity alone cannot deliver.
        forwardIntent(intent, true);
    }

    @Override
    protected void onDestroy() {
        destroyed = true;
        if (media != null) {
            media.releaseAll();
            media = null;
        }
        super.onDestroy();
    }

    @Override
    public void onConfigurationChanged(Configuration config) {
        super.onConfigurationChanged(config);
        pushOsSettings(true);
    }

    @Override
    protected void onPause() {
        if (media != null) {
            media.onPause();
        }
        super.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        // Font scale / contrast / motion settings may have
        // changed in system Settings while we were paused.
        pushOsSettings(true);
    }

    @Override
    public void onRequestPermissionsResult(int requestCode,
                                           String[] permissions,
                                           int[] grantResults) {
        super.onRequestPermissionsResult(requestCode,
                                         permissions,
                                         grantResults);
        // closure56-d: the request code was not checked,
        // so any other permission request's result was
        // forwarded as the notification-permission
        // outcome, consuming the pending request and
        // fabricating a grant/denial the user never gave
        // for notifications.
        if (requestCode != REQUEST_NOTIFICATION) {
            return;
        }
        // Classification is the hardware-session policy
        // mirror (YevSessionPolicy, host-tested): granted /
        // denied-with-rationale / denied-forever; an empty
        // grant array means the request was interrupted and
        // nothing is forwarded (not a denial).
        boolean present = grantResults != null
            && grantResults.length > 0;
        boolean granted = present && grantResults[0]
            == PackageManager.PERMISSION_GRANTED;
        // closure63-d: shouldShowRequestPermission-
        // Rationale is API 23+ (minSdk 21; lint NewApi).
        // The only requester is the API 33+ notification
        // prompt, but the callback must not name a
        // method that does not exist on API 21-22.
        boolean rationale = permissions != null
            && permissions.length > 0
            && Build.VERSION.SDK_INT >= 23
            && shouldShowRequestPermissionRationale(
                permissions[0]);
        int code = YevSessionPolicy.permissionResultCode(
            granted, rationale, present);
        if (code >= 0) {
            nativePermissionResult(code);
        }
    }

    @Override
    protected void onActivityResult(int requestCode,
                                    int resultCode,
                                    Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQUEST_IMPORT) {
            handleImportResult(resultCode, data);
        } else if (requestCode == REQUEST_EXPORT) {
            handleExportResult(resultCode, data);
        }
    }

    // ---- IME editor bridge ----

    private void installImeEditor() {
        EditText editor = new EditText(this) {
            @Override
            public InputConnection onCreateInputConnection(
                    EditorInfo outAttrs) {
                InputConnection base =
                    super.onCreateInputConnection(outAttrs);
                if (base == null) {
                    return null;
                }
                return new InputConnectionWrapper(base,
                                                  true) {
                    @Override
                    public boolean deleteSurroundingText(
                            int beforeLength,
                            int afterLength) {
                        // Editor empty but the YEV draft
                        // is not: backspace must delete in
                        // YEV, not vanish into the empty
                        // editor.
                        if (beforeLength > 0
                                && getText().length() == 0) {
                            nativeTextDelta(beforeLength,
                                            "");
                            return true;
                        }
                        return super.deleteSurroundingText(
                            beforeLength, afterLength);
                    }

                    @Override
                    public boolean sendKeyEvent(
                            KeyEvent event) {
                        if (event.getAction()
                                == KeyEvent.ACTION_DOWN
                                && event.getKeyCode()
                                    == KeyEvent.KEYCODE_DEL
                                && getText().length() == 0) {
                            nativeTextDelta(1, "");
                            return true;
                        }
                        if (event.getAction()
                                == KeyEvent.ACTION_DOWN
                                && (event.getKeyCode()
                                        == KeyEvent
                                            .KEYCODE_ENTER
                                    || event.getKeyCode()
                                        == KeyEvent
                                            .KEYCODE_NUMPAD_ENTER)) {
                            nativeImeKey(66);
                            return true;
                        }
                        return super.sendKeyEvent(event);
                    }
                };
            }

            @Override
            protected void onSelectionChanged(int selStart,
                                              int selEnd) {
                super.onSelectionChanged(selStart, selEnd);
                // The YEV draft model appends at the end;
                // keep the editor cursor there so deltas
                // always apply at the same place.
                int len = getText().length();
                if (selStart != len || selEnd != len) {
                    setSelection(len);
                }
            }
        };
        editor.setLayoutParams(new FrameLayout.LayoutParams(
            1, 1));
        editor.setAlpha(0.0f);
        editor.setBackgroundColor(Color.TRANSPARENT);
        editor.setTextColor(Color.TRANSPARENT);
        editor.setCursorVisible(false);
        editor.setFocusable(true);
        editor.setFocusableInTouchMode(true);
        editor.setClickable(false);
        editor.setLongClickable(false);
        editor.setImportantForAccessibility(
            View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        editor.setInputType(InputType.TYPE_CLASS_TEXT
            | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        editor.setImeOptions(EditorInfo.IME_ACTION_DONE
            | EditorInfo.IME_FLAG_NO_EXTRACT_UI
            | EditorInfo.IME_FLAG_NO_FULLSCREEN);
        editor.setOnEditorActionListener(
            new android.widget.TextView
                .OnEditorActionListener() {
                @Override
                public boolean onEditorAction(
                        android.widget.TextView view,
                        int actionId, KeyEvent event) {
                    if (actionId
                            == EditorInfo.IME_ACTION_DONE) {
                        nativeImeKey(66);
                        return true;
                    }
                    return false;
                }
            });
        editor.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s,
                                          int start,
                                          int count,
                                          int after) {
            }

            @Override
            public void onTextChanged(CharSequence s,
                                      int start, int before,
                                      int count) {
            }

            @Override
            public void afterTextChanged(Editable s) {
                if (imeSyncing || destroyed) {
                    return;
                }
                String now = s.toString();
                int[] d = YevImeDiff.diff(imeLastSent, now);
                imeLastSent = now;
                String insert = now.substring(d[1], d[2]);
                if (d[0] > 0 || insert.length() > 0) {
                    nativeTextDelta(d[0], insert);
                }
            }
        });
        imeEditor = editor;
        addContentView(editor,
                       new FrameLayout.LayoutParams(1, 1));
    }

    // Called from native code (any thread) on
    // YEV_FLAG_SHOW_KEYBOARD.
    public void yevShowKeyboard() {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (destroyed || imeEditor == null) {
                    return;
                }
                imeEditor.requestFocus();
                InputMethodManager imm =
                    (InputMethodManager) getSystemService(
                        Context.INPUT_METHOD_SERVICE);
                if (imm == null) {
                    return;
                }
                boolean shown = imm.showSoftInput(
                    imeEditor,
                    InputMethodManager.SHOW_IMPLICIT);
                if (!shown) {
                    // Window focus may not have settled on
                    // the first tap; retry once shortly.
                    imeEditor.postDelayed(new Runnable() {
                        @Override
                        public void run() {
                            if (destroyed) {
                                return;
                            }
                            imeEditor.requestFocus();
                            InputMethodManager retry =
                                (InputMethodManager)
                                    getSystemService(
                                        Context
                                            .INPUT_METHOD_SERVICE);
                            if (retry != null) {
                                retry.showSoftInput(
                                    imeEditor,
                                    InputMethodManager
                                        .SHOW_IMPLICIT);
                            }
                        }
                    }, 80);
                }
            }
        });
    }

    // Called from native code (any thread) on
    // YEV_FLAG_HIDE_KEYBOARD.
    public void yevHideKeyboard() {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (imeEditor == null) {
                    return;
                }
                InputMethodManager imm =
                    (InputMethodManager) getSystemService(
                        Context.INPUT_METHOD_SERVICE);
                if (imm != null) {
                    imm.hideSoftInputFromWindow(
                        imeEditor.getWindowToken(), 0);
                }
                imeEditor.clearFocus();
                // Next field starts from an empty editor;
                // the YEV draft keeps its text and typing
                // appends to it (backspace on the empty
                // editor deletes in YEV, see the input
                // connection wrapper).
                imeSyncing = true;
                imeEditor.setText("");
                imeLastSent = "";
                imeSyncing = false;
            }
        });
    }

    // ---- intent forwarding ----

    private void forwardIntent(Intent intent, boolean warm) {
        if (intent == null) {
            return;
        }
        String uri = null;
        if (warm && intent.getData() != null) {
            uri = intent.getData().toString();
            // closure52-d: sender-controlled length; the
            // native cap (closure51-d) runs after this
            // string exists, so drop an absurd URI here
            // instead of handing megabytes to JNI.
            if (uri.length() > 100000) {
                uri = null;
            }
        }
        // closure51-d: extras are sender-controlled. A
        // yev_route of the wrong type throws
        // ClassCastException from getStringExtra, and a
        // malformed parcel throws BadParcelableException
        // on unparcel -- either crashed the app on a
        // forged deep link/share. Treat unreadable extras
        // as absent.
        String route = null;
        String shared = null;
        try {
            route = intent.getStringExtra("yev_route");
            // closure54-d: route was the one sender-
            // controlled string with no Java-side cap; a
            // multi-megabyte extra was copied whole into
            // JNI before the native 256-byte cap ran.
            if (route != null && route.length() > 1024) {
                route = null;
            }
            if (Intent.ACTION_SEND.equals(intent.getAction())
                    && intent.getType() != null
                    && intent.getType().startsWith("text/")) {
                CharSequence text = intent
                    .getCharSequenceExtra(Intent.EXTRA_TEXT);
                // closure52-d: check length BEFORE toString
                // copies it. A sender could attach a
                // multi-megabyte EXTRA_TEXT and OOM the
                // shim before the native cap ever ran.
                if (text != null && text.length() <= 100000) {
                    shared = text.toString();
                }
            }
        } catch (RuntimeException e) {
            route = null;
            shared = null;
        }
        if (uri != null || route != null || shared != null) {
            nativeWarmIntent(uri, route, shared);
        }
    }

    // ---- called from native code (any thread) ----

    // Closure45 (phone crash report stage=12): sending an
    // accessibility event while accessibility is OFF throws
    // IllegalStateException("Accessibility off. Did you
    // forget to check that?") from AccessibilityManager and
    // kills the app on devices with no a11y service running
    // (Ibrahim's Samsung SM-A315F). Every event send and
    // announcement must check isEnabled() first and swallow
    // the race where it turns off between check and send.
    private boolean accessibilityEnabled() {
        try {
            AccessibilityManager manager =
                (AccessibilityManager) getSystemService(
                    Context.ACCESSIBILITY_SERVICE);
            return manager != null && manager.isEnabled();
        } catch (RuntimeException e) {
            return false;
        }
    }

    private void sendA11yEventUnchecked(AccessibilityEvent event) {
        if (a11yHost == null || !accessibilityEnabled()) {
            event.recycle();
            return;
        }
        try {
            a11yHost.sendAccessibilityEventUnchecked(event);
        } catch (IllegalStateException e) {
            // Accessibility turned off between check and send.
            try {
                event.recycle();
            } catch (RuntimeException ignored) {
            }
        }
    }

    public void yevAnnounce(final String message) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                // closure58-d: the one shim callback with
                // no destroyed check (closure51-d added
                // them elsewhere): a queued announcement
                // ran on a destroyed instance and spoke
                // through its detached host. And the text
                // was uncapped -- the native copy allows
                // 64 MiB, so a huge announcement was
                // parcelled whole to the a11y service.
                // Cap like the share/clipboard paths,
                // keeping a surrogate pair whole
                // (closure57-d).
                if (destroyed || message == null
                        || !accessibilityEnabled()) {
                    return;
                }
                String text = message;
                if (text.length() > 512 * 1024) {
                    int end = 512 * 1024;
                    if (Character.isHighSurrogate(
                            text.charAt(end - 1))) {
                        end--;
                    }
                    text = text.substring(0, end);
                }
                View host = a11yHost != null ? a11yHost
                    : getWindow().getDecorView();
                try {
                    host.announceForAccessibility(text);
                } catch (RuntimeException e) {
                    // Accessibility off (IllegalState), or
                    // closure68-d: the capped text is
                    // still 512K chars -- over 1 MiB
                    // parcelled UTF-16, past the binder
                    // transaction limit -- so the a11y IPC
                    // itself throws
                    // TransactionTooLargeException. Only
                    // IllegalState was caught, so a huge
                    // announcement crashed the app on the
                    // main thread instead of going unsaid.
                }
            }
        });
    }

    public void yevA11yChanged() {
        // closure53-d: invalidate the cache even when no
        // a11y service is running. closure46 skipped it
        // with the event post, so turning TalkBack on
        // after changes made while it was off served the
        // stale tree until the next redraw. The volatile
        // write is free; only the post is skipped.
        cachedTreeGeneration++;
        cachedTree = null;
        if (!accessibilityEnabled()) {
            return;
        }
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                // closure58-d: a queued change notice
                // from a destroyed instance posted the
                // delayed event on its detached host.
                if (destroyed || a11yChangePending
                        || a11yHost == null) {
                    return;
                }
                a11yChangePending = true;
                // Coalesce bursts (typing, sensor readouts)
                // into one content-changed event.
                a11yHost.postDelayed(new Runnable() {
                    @Override
                    public void run() {
                        a11yChangePending = false;
                        if (destroyed || a11yHost == null) {
                            return;
                        }
                        AccessibilityEvent event =
                            AccessibilityEvent.obtain(
                                AccessibilityEvent
                                    .TYPE_WINDOW_CONTENT_CHANGED);
                        event.setContentChangeTypes(
                            AccessibilityEvent
                                .CONTENT_CHANGE_TYPE_SUBTREE);
                        event.setSource(a11yHost);
                        sendA11yEventUnchecked(event);
                    }
                }, 50);
            }
        });
    }

    public void yevShareText(final String text) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (destroyed) {
                    return;
                }
                // closure54-d: an oversized share text
                // throws TransactionTooLargeException from
                // startActivity (binder limit) and crashed
                // the app; refuse with the named outcome,
                // like the clipboard cap in closure53-d.
                if (text == null || text.length() > 512 * 1024) {
                    nativeFileResult(3, OUTCOME_UNAVAILABLE, "");
                    return;
                }
                Intent send = new Intent(Intent.ACTION_SEND);
                send.setType("text/plain");
                send.putExtra(Intent.EXTRA_SUBJECT, "مهامي");
                send.putExtra(Intent.EXTRA_TEXT, text);
                try {
                    startActivity(Intent.createChooser(
                        send, "مشاركة المهام"));
                } catch (RuntimeException e) {
                    // ActivityNotFound, Security, binder size.
                    nativeFileResult(3, OUTCOME_UNAVAILABLE, "");
                }
            }
        });
    }

    /** Share a binary file from the app-private share
     * directory through YevFileProvider (closure stage 10):
     * the receiver gets a per-URI read grant, never a raw
     * file:// path. name must be a plain file name. */
    public void yevShareFile(final String name,
                             final String mimeType) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (destroyed) {
                    return;
                }
                // closure53-d: ".." substring rejected
                // legit names ("a..b.txt") while backslash,
                // control characters and a symlink inside
                // share/ pointing outside all passed --
                // the provider then refused the receiver,
                // or a crafted name reached a file the
                // share plan never named. Same rules as
                // YevFileProvider: plain name, canonical
                // containment in the share directory.
                boolean badName = name == null
                    || name.length() == 0
                    || name.length() > 255
                    || name.contains("/")
                    || name.contains("\\")
                    || name.equals(".")
                    || name.equals("..");
                if (!badName) {
                    for (int i = 0; i < name.length(); i++) {
                        char c = name.charAt(i);
                        if (c < 32 || c == 127) {
                            badName = true;
                            break;
                        }
                    }
                }
                java.io.File file = null;
                if (!badName) {
                    try {
                        java.io.File dir = new java.io.File(
                            getFilesDir(), "share")
                            .getCanonicalFile();
                        file = new java.io.File(dir, name)
                            .getCanonicalFile();
                        if (!file.getPath().startsWith(
                                dir.getPath()
                                + java.io.File.separator)
                                || !file.isFile()) {
                            file = null;
                        }
                    } catch (java.io.IOException e) {
                        file = null;
                    }
                }
                if (file == null) {
                    nativeFileResult(3,
                        OUTCOME_NOT_FOUND, "");
                    return;
                }
                android.net.Uri uri = new android.net.Uri
                    .Builder()
                    .scheme("content")
                    .authority(
                        "com.yev.tasks.fileprovider")
                    .appendPath(name)
                    .build();
                Intent send = new Intent(Intent.ACTION_SEND);
                send.setType(mimeType == null
                    ? "application/octet-stream" : mimeType);
                send.putExtra(Intent.EXTRA_STREAM, uri);
                send.addFlags(
                    Intent.FLAG_GRANT_READ_URI_PERMISSION);
                try {
                    startActivity(Intent.createChooser(
                        send, "مشاركة ملف"));
                } catch (RuntimeException e) {
                    nativeFileResult(3,
                        OUTCOME_UNAVAILABLE, "");
                }
            }
        });
    }

    /** closure63-d: hardware volume keys, routed by
     * the bridge (NativeActivity input bypasses
     * Activity.onKeyDown's default volume handling,
     * and the bridge consumes every event, so the
     * keys did nothing in-app). direction: +1 raise,
     * -1 lower, 2 toggle mute (ADJUST_TOGGLE_MUTE is
     * API 23+; below that mute is left to the system
     * UI the raise/lower path already shows). */
    public void yevAdjustVolume(final int direction) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (destroyed) {
                    return;
                }
                try {
                    android.media.AudioManager audio =
                        (android.media.AudioManager)
                            getSystemService(
                                Context.AUDIO_SERVICE);
                    if (audio == null) {
                        return;
                    }
                    int adjust;
                    if (direction > 0 && direction != 2) {
                        adjust = android.media.AudioManager
                            .ADJUST_RAISE;
                    } else if (direction < 0) {
                        adjust = android.media.AudioManager
                            .ADJUST_LOWER;
                    } else if (direction == 2
                            && Build.VERSION.SDK_INT >= 23) {
                        adjust = android.media.AudioManager
                            .ADJUST_TOGGLE_MUTE;
                    } else {
                        return;
                    }
                    audio.adjustSuggestedStreamVolume(
                        adjust,
                        android.media.AudioManager
                            .USE_DEFAULT_STREAM_TYPE,
                        android.media.AudioManager
                            .FLAG_SHOW_UI);
                } catch (RuntimeException e) {
                    // Volume is best-effort; never crash
                    // the app for a hardware key.
                }
            }
        });
    }

    public void yevPickFile() {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (destroyed) {
                    return;
                }
                Intent pick = new Intent(
                    Intent.ACTION_OPEN_DOCUMENT);
                pick.addCategory(Intent.CATEGORY_OPENABLE);
                pick.setType("text/plain");
                try {
                    startActivityForResult(pick, REQUEST_IMPORT);
                } catch (RuntimeException e) {
                    nativeFileResult(1, OUTCOME_UNAVAILABLE, "");
                }
            }
        });
    }

    public void yevCreateFile() {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (destroyed) {
                    return;
                }
                Intent create = new Intent(
                    Intent.ACTION_CREATE_DOCUMENT);
                create.addCategory(Intent.CATEGORY_OPENABLE);
                create.setType("text/plain");
                create.putExtra(Intent.EXTRA_TITLE,
                                "yev-tasks.txt");
                try {
                    startActivityForResult(create,
                                           REQUEST_EXPORT);
                } catch (RuntimeException e) {
                    nativeFileResult(2, OUTCOME_UNAVAILABLE, "");
                }
            }
        });
    }

    // ---- file picker results (scoped storage, no
    //      storage permission; the grant is per-URI) ----

    // closure52-d: every worker delivery goes through
    // here. Only the success paths checked `destroyed`;
    // error paths called native from a destroyed instance
    // (the native stale-activity guard caught the
    // recreated case, but a dead instance should not call
    // native at all -- closure51-d's intent).
    private void deliverFileResult(int op, int outcome,
                                   String text) {
        if (!destroyed) {
            nativeFileResult(op, outcome, text);
        }
    }

    private void handleImportResult(int resultCode,
                                    final Intent data) {
        if (resultCode != Activity.RESULT_OK || data == null
                || data.getData() == null) {
            deliverFileResult(1, OUTCOME_CANCELLED, "");
            return;
        }
        // closure49-d: SAF reads (up to 16 MiB, possibly a
        // slow/cloud provider) ran on the main thread in
        // onActivityResult: an ANR waiting to happen. Read on
        // a worker thread; nativeFileResult serialises YEV
        // access under the bridge mutex from any thread.
        Thread worker = new Thread(new Runnable() {
            @Override
            public void run() {
                importFromUri(data.getData());
            }
        }, "yev-import");
        // A slow provider must not keep the process alive
        // after destroy (non-daemon threads block JVM exit).
        worker.setDaemon(true);
        worker.start();
    }

    private void importFromUri(Uri uri) {
        InputStream in = null;
        try {
            in = getContentResolver().openInputStream(uri);
            if (in == null) {
                deliverFileResult(1, OUTCOME_NOT_FOUND, "");
                return;
            }
            ByteArrayOutputStream out =
                new ByteArrayOutputStream();
            byte[] buffer = new byte[8192];
            int total = 0;
            int read;
            int zeroReads = 0;
            // closure51-d: read()==0 is not EOF (some
            // providers return it transiently); the old
            // while(>0) silently truncated the import
            // there. Tolerate a few, then fail named
            // instead of spinning on a broken provider.
            while ((read = in.read(buffer)) >= 0) {
                if (read == 0) {
                    if (++zeroReads > 100) {
                        // closure53-d: the one worker
                        // delivery closure52-d's
                        // destroyed-guard missed.
                        deliverFileResult(1,
                            OUTCOME_NOT_FOUND, "");
                        return;
                    }
                    continue;
                }
                zeroReads = 0;
                total += read;
                if (total > FILE_MAX_BYTES) {
                    deliverFileResult(1, OUTCOME_TOO_BIG, "");
                    return;
                }
                out.write(buffer, 0, read);
            }
            deliverFileResult(1, OUTCOME_OK,
                              out.toString("UTF-8"));
        } catch (SecurityException e) {
            deliverFileResult(1, OUTCOME_GRANT_DENIED, "");
        } catch (IOException e) {
            deliverFileResult(1, OUTCOME_NOT_FOUND, "");
        } catch (RuntimeException e) {
            // closure54-d: a misbehaving provider throwing
            // a RuntimeException killed the worker thread
            // uncaught -- process death, no outcome.
            deliverFileResult(1, OUTCOME_NOT_FOUND, "");
        } catch (OutOfMemoryError e) {
            // closure58-d: a 16 MiB import plus its String
            // copy can OOM a low-memory device; that
            // killed the process instead of delivering
            // the named too-big outcome.
            deliverFileResult(1, OUTCOME_TOO_BIG, "");
        } finally {
            if (in != null) {
                try {
                    in.close();
                } catch (IOException ignored) {
                }
            }
        }
    }

    private void handleExportResult(int resultCode,
                                    final Intent data) {
        if (resultCode != Activity.RESULT_OK || data == null
                || data.getData() == null) {
            deliverFileResult(2, OUTCOME_CANCELLED, "");
            return;
        }
        // closure49-d: same main-thread I/O hazard as import.
        Thread worker = new Thread(new Runnable() {
            @Override
            public void run() {
                exportToUri(data.getData());
            }
        }, "yev-export");
        worker.setDaemon(true);
        worker.start();
    }

    private void exportToUri(Uri uri) {
        // closure52-d: fetch the text BEFORE opening the
        // destination. openOutputStream(uri, "wt")
        // truncates the user's chosen file immediately;
        // the old order then called nativeExportText, so
        // a destroyed/stale instance (native returns "")
        // or a native failure left the file emptied and
        // still reported success.
        if (destroyed) {
            return;
        }
        String text = nativeExportText();
        if (text == null || destroyed) {
            deliverFileResult(2, OUTCOME_NOT_FOUND, "");
            return;
        }
        // closure68-d: encode BEFORE opening the
        // destination. closure52-d moved the text fetch
        // ahead of the truncating open, but getBytes
        // still ran after it: an export large enough to
        // OOM the encode left the user's chosen file
        // emptied and then reported TOO_BIG -- the
        // previous export was destroyed by a failure
        // that touched nothing yet. Encoding first
        // keeps the old file intact on that path.
        byte[] bytes;
        try {
            bytes = text.getBytes("UTF-8");
        } catch (OutOfMemoryError e) {
            deliverFileResult(2, OUTCOME_TOO_BIG, "");
            return;
        } catch (java.io.UnsupportedEncodingException e) {
            deliverFileResult(2, OUTCOME_NOT_FOUND, "");
            return;
        }
        OutputStream out = null;
        int outcome = OUTCOME_OK;
        try {
            out = getContentResolver()
                .openOutputStream(uri, "wt");
            if (out == null) {
                deliverFileResult(2, OUTCOME_NOT_FOUND, "");
                return;
            }
            out.write(bytes);
            out.flush();
        } catch (SecurityException e) {
            outcome = OUTCOME_GRANT_DENIED;
        } catch (OutOfMemoryError e) {
            // closure61-d: export OOM read as NOT_FOUND
            // while import OOM (closure58-d) reads as
            // TOO_BIG; same failure, same name.
            outcome = OUTCOME_TOO_BIG;
        } catch (IOException | RuntimeException e) {
            // closure58-d: a huge export can OOM; name it
            // instead of killing the process mid-export.
            // (closure68-d moved the encode itself ahead
            // of the truncating open, above.)
            outcome = OUTCOME_NOT_FOUND;
        } finally {
            if (out != null) {
                try {
                    out.close();
                } catch (IOException e) {
                    // closure54-d: success was reported
                    // before close; for cloud providers
                    // the upload happens at close, so a
                    // close failure meant a lost export
                    // reported as OK.
                    if (outcome == OUTCOME_OK) {
                        outcome = OUTCOME_NOT_FOUND;
                    }
                }
            }
        }
        deliverFileResult(2, outcome, "");
    }

    // ---- edge-to-edge + safe-area insets + OS settings ----

    private void installEdgeToEdge() {
        // The YEV surface fills the window; YEV layout then
        // respects the safe-area insets we report, instead of
        // the framework silently shrinking the surface.
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
        } else {
            getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                    | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
        }
    }

    private void installInsetsListener() {
        getWindow().getDecorView()
            .setOnApplyWindowInsetsListener(
                new View.OnApplyWindowInsetsListener() {
                    @Override
                    public WindowInsets onApplyWindowInsets(
                            View view, WindowInsets insets) {
                        if (Build.VERSION.SDK_INT >= 30) {
                            // closure38-a: edge-to-edge
                            // (decorFitsSystemWindows=false)
                            // disables adjustResize, so the
                            // IME inset must be reported as
                            // part of the safe area or the
                            // system keyboard covers the
                            // bottom controls. getInsets()
                            // takes the per-side maximum of
                            // system bars, display cutout
                            // (notch/punch-hole) and IME.
                            Insets safe = insets.getInsets(
                                WindowInsets.Type.systemBars()
                                    | WindowInsets.Type
                                          .displayCutout()
                                    | WindowInsets.Type.ime());
                            lastInsetL = safe.left;
                            lastInsetT = safe.top;
                            lastInsetR = safe.right;
                            lastInsetB = safe.bottom;
                            // Keyboard animation dispatches
                            // insets every frame; pushing
                            // each one re-entered native
                            // code and redrew the whole
                            // frame per animation step --
                            // the typing lag. Coalesce IME
                            // inset changes and push once
                            // when they settle; the final
                            // layout is identical.
                            int imeBottom = insets.getInsets(
                                WindowInsets.Type.ime())
                                .bottom;
                            if (imeBottom > 0
                                    && imeBottom
                                        != lastImeBottomPx) {
                                lastImeBottomPx = imeBottom;
                                if (pendingInsetsPush
                                        != null) {
                                    mainHandler
                                        .removeCallbacks(
                                            pendingInsetsPush);
                                }
                                pendingInsetsPush =
                                    new Runnable() {
                                        @Override
                                        public void run() {
                                            pendingInsetsPush =
                                                null;
                                            if (!destroyed) {
                                                pushOsSettings(
                                                    false);
                                            }
                                        }
                                    };
                                mainHandler.postDelayed(
                                    pendingInsetsPush, 120);
                            } else {
                                lastImeBottomPx = imeBottom;
                                if (pendingInsetsPush
                                        != null) {
                                    mainHandler
                                        .removeCallbacks(
                                            pendingInsetsPush);
                                    pendingInsetsPush = null;
                                }
                                pushOsSettings(false);
                            }
                            return insets;
                        }
                        lastInsetL = insets
                            .getSystemWindowInsetLeft();
                        lastInsetT = insets
                            .getSystemWindowInsetTop();
                        lastInsetR = insets
                            .getSystemWindowInsetRight();
                        lastInsetB = insets
                            .getSystemWindowInsetBottom();
                        if (Build.VERSION.SDK_INT >= 28
                                && insets.getDisplayCutout()
                                    != null) {
                            lastInsetL = Math.max(lastInsetL,
                                insets.getDisplayCutout()
                                    .getSafeInsetLeft());
                            lastInsetT = Math.max(lastInsetT,
                                insets.getDisplayCutout()
                                    .getSafeInsetTop());
                            lastInsetR = Math.max(lastInsetR,
                                insets.getDisplayCutout()
                                    .getSafeInsetRight());
                            lastInsetB = Math.max(lastInsetB,
                                insets.getDisplayCutout()
                                    .getSafeInsetBottom());
                        }
                        pushOsSettings(false);
                        return insets;
                    }
                });
    }

    // closure69-d: ONE density source. The bridge seeds
    // layout dp from AConfiguration densityDpi; this shim
    // converted insets/a11y bounds with DisplayMetrics
    // .density, which can differ after a display-size
    // change, so insets landed in a different dp space
    // than the layout they inset. Configuration
    // .densityDpi is the same fact the bridge reads.
    private float density() {
        int dpi = getResources().getConfiguration()
            .densityDpi;
        if (dpi > 0 && dpi != Configuration
                .DENSITY_DPI_UNDEFINED) {
            return dpi / 160.0f;
        }
        float density = getResources().getDisplayMetrics()
            .density;
        return density > 0 ? density : 1.0f;
    }

    private int pxToDp(int px) {
        return Math.round(px / density());
    }

    private void pushOsSettings(boolean forceBits) {
        Configuration config =
            getResources().getConfiguration();
        int fontScaleMilli =
            Math.round(config.fontScale * 1000.0f);
        long nowMs = android.os.SystemClock.elapsedRealtime();
        if (!forceBits && cachedOsBitsAtMs >= 0
                && nowMs - cachedOsBitsAtMs < 1000) {
            int[] tuple = {fontScaleMilli, pxToDp(lastInsetL),
                           pxToDp(lastInsetT), pxToDp(lastInsetR),
                           pxToDp(lastInsetB), cachedOsBits};
            if (lastOsSettings != null
                    && java.util.Arrays.equals(lastOsSettings,
                                              tuple)) {
                return;
            }
            lastOsSettings = tuple;
            nativeOsSettings(tuple[0], tuple[1], tuple[2],
                             tuple[3], tuple[4], tuple[5]);
            return;
        }
        int bits = 0;
        try {
            if (Settings.Secure.getInt(getContentResolver(),
                    "high_text_contrast_enabled", 0) != 0) {
                bits |= OS_HIGH_CONTRAST;
            }
            if (Settings.Secure.getInt(getContentResolver(),
                    "accessibility_display_inversion_enabled",
                    0) != 0) {
                bits |= OS_COLOR_INVERSION;
            }
            float animator = Settings.Global.getFloat(
                getContentResolver(),
                Settings.Global.ANIMATOR_DURATION_SCALE, 1.0f);
            if (animator == 0.0f) {
                bits |= OS_REDUCED_MOTION;
            }
        } catch (Exception ignored) {
            // Settings unreadable: report defaults, not a crash.
        }
        if (Build.VERSION.SDK_INT >= 34) {
            UiModeManager uiMode = (UiModeManager)
                getSystemService(UI_MODE_SERVICE);
            if (uiMode != null && uiMode.getContrast() > 0.0f) {
                bits |= OS_HIGH_CONTRAST;
            }
        }
        if (Build.VERSION.SDK_INT >= 31
                && config.fontWeightAdjustment >= 300) {
            bits |= OS_BOLD_TEXT;
        }
        // closure59-d: same night fact the bridge seeds
        // at create (AConfiguration uiMode night == YES;
        // undefined reads as not-dark on both sides, so
        // the first push is never a spurious change that
        // would override a persisted dark choice).
        // Layout direction is the platform's own RTL
        // truth for the current locale (API 17+;
        // minSdk 21).
        if ((config.uiMode
                & Configuration.UI_MODE_NIGHT_MASK)
                == Configuration.UI_MODE_NIGHT_YES) {
            bits |= OS_SYSTEM_DARK;
        }
        if (config.getLayoutDirection()
                == View.LAYOUT_DIRECTION_RTL) {
            bits |= OS_SYSTEM_RTL;
        }
        AccessibilityManager a11y = (AccessibilityManager)
            getSystemService(ACCESSIBILITY_SERVICE);
        if (a11y != null) {
            if (a11y.isEnabled()) {
                bits |= OS_A11Y_ENABLED;
            }
            if (a11y.isTouchExplorationEnabled()) {
                bits |= OS_TOUCH_EXPLORATION;
            }
        }
        cachedOsBits = bits;
        cachedOsBitsAtMs = nowMs;
        int[] tuple = {fontScaleMilli, pxToDp(lastInsetL),
                       pxToDp(lastInsetT), pxToDp(lastInsetR),
                       pxToDp(lastInsetB), bits};
        if (lastOsSettings != null
                && java.util.Arrays.equals(lastOsSettings,
                                          tuple)) {
            return;
        }
        lastOsSettings = tuple;
        nativeOsSettings(tuple[0], tuple[1], tuple[2],
                         tuple[3], tuple[4], tuple[5]);
    }

    // ---- TalkBack virtual hierarchy ----

    private void installAccessibilityHost() {
        View decor = getWindow().getDecorView();
        View surface = findSurfaceView(decor);
        a11yHost = surface != null ? surface : decor;
        a11yHost.setImportantForAccessibility(
            View.IMPORTANT_FOR_ACCESSIBILITY_YES);
        a11yHost.setFocusable(true);
        a11yHost.setContentDescription("مهامي");
        a11yHost.setAccessibilityDelegate(
            new View.AccessibilityDelegate() {
                @Override
                public AccessibilityNodeProvider
                        getAccessibilityNodeProvider(View host) {
                    return new YevNodeProvider();
                }
            });
    }

    private View findSurfaceView(View view) {
        if (view instanceof SurfaceView) {
            return view;
        }
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) {
                View found = findSurfaceView(group.getChildAt(i));
                if (found != null) {
                    return found;
                }
            }
        }
        return null;
    }

    private YevA11yTree tree(boolean refresh) {
        // closure53-d: findFocus/hostNodeInfo/findByText
        // forced a refresh on EVERY TalkBack query: each
        // regenerated the whole tree in YEV under the
        // bridge mutex on a binder thread, contending
        // with rendering/input (jank behind a frame).
        // Serve the cache within a short TTL; redraws
        // invalidate it immediately (yevA11yChanged, now
        // also while a11y is off), so the TTL only bounds
        // changes that produced no redraw flag.
        YevA11yTree tree = cachedTree;
        long now = android.os.SystemClock.elapsedRealtime();
        if (refresh || tree == null
                || now - cachedTreeAtMs > 250) {
            int generation = cachedTreeGeneration;
            tree = YevA11yTree.parse(nativeA11yTree());
            // closure61-d: cache only if no invalidation
            // landed during the parse, and stamp the
            // time the tree was actually produced (the
            // pre-parse stamp made a slow parse expire
            // immediately and re-run on the next query).
            if (generation == cachedTreeGeneration) {
                cachedTree = tree;
                cachedTreeAtMs = android.os.SystemClock
                    .elapsedRealtime();
            }
        }
        return tree;
    }

    private final class YevNodeProvider
            extends AccessibilityNodeProvider {
        @Override
        public AccessibilityNodeInfo createAccessibilityNodeInfo(
                int virtualViewId) {
            if (virtualViewId
                    == AccessibilityNodeProvider.HOST_VIEW_ID) {
                return hostNodeInfo();
            }
            YevA11yTree tree = tree(false);
            YevA11yTree.Node node = tree.byIndex(virtualViewId);
            if (node == null) {
                tree = tree(true);
                node = tree.byIndex(virtualViewId);
            }
            if (node == null) {
                return null;
            }
            return nodeInfo(tree, node);
        }

        @Override
        public boolean performAction(int virtualViewId,
                                     int action,
                                     Bundle arguments) {
            if (virtualViewId
                    == AccessibilityNodeProvider.HOST_VIEW_ID) {
                // Actions addressed to the host land on the
                // root semantic node.
                YevA11yTree.Node root = tree(false).root();
                if (root == null) {
                    return false;
                }
                virtualViewId = root.index;
            }
            String arg = null;
            if (action == AccessibilityNodeInfo
                    .AccessibilityAction.ACTION_SET_TEXT.getId()
                    && arguments != null) {
                // closure52-d: arguments are supplied by the
                // accessibility service (another process):
                // unparcel can throw BadParcelableException,
                // and an unbounded set-text was copied whole
                // before the native cap. Guard + cap first,
                // like forwardIntent (closure51-d).
                try {
                    CharSequence text = arguments
                        .getCharSequence(AccessibilityNodeInfo
                            .ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE);
                    // closure55-d: an oversized set-text
                    // became "" and cleared the field,
                    // reported as success. Refuse it
                    // (null text still clears, per the
                    // platform contract).
                    if (text != null
                            && text.length() > FILE_MAX_BYTES) {
                        return false;
                    }
                    arg = text == null ? ""
                        : text.toString();
                } catch (RuntimeException e) {
                    return false;
                }
            }
            boolean ok = nativeA11yAction(virtualViewId, action,
                                          arg);
            if (ok) {
                cachedTree = null;
                sendVirtualEvent(virtualViewId, action);
                yevA11yChanged();
            }
            return ok;
        }

        @Override
        public AccessibilityNodeInfo findFocus(int focus) {
            YevA11yTree tree = tree(false);
            int index = focus
                    == AccessibilityNodeInfo.FOCUS_ACCESSIBILITY
                ? tree.accessibilityFocusedIndex()
                : tree.inputFocusedIndex();
            if (index < 0) {
                return null;
            }
            YevA11yTree.Node node = tree.byIndex(index);
            return node == null ? null : nodeInfo(tree, node);
        }

        @Override
        public List<AccessibilityNodeInfo>
                findAccessibilityNodeInfosByText(
                        String text, int virtualViewId) {
            YevA11yTree tree = tree(false);
            // closure61-d: honour the subtree scope the
            // service asked about (HOST_VIEW_ID = -1 is
            // the whole tree).
            List<Integer> indices =
                tree.findByText(text, virtualViewId);
            java.util.ArrayList<AccessibilityNodeInfo> out =
                new java.util.ArrayList<AccessibilityNodeInfo>();
            for (int i = 0; i < indices.size(); i++) {
                YevA11yTree.Node node =
                    tree.byIndex(indices.get(i).intValue());
                if (node != null) {
                    out.add(nodeInfo(tree, node));
                }
            }
            return out;
        }
    }

    private void sendVirtualEvent(int virtualViewId,
                                  int action) {
        if (a11yHost == null) {
            return;
        }
        int type;
        if (action == YevA11yTree.ACTION_CLICK) {
            type = AccessibilityEvent.TYPE_VIEW_CLICKED;
        } else if (action == YevA11yTree.ACTION_LONG_CLICK) {
            type = AccessibilityEvent.TYPE_VIEW_LONG_CLICKED;
        } else if (action
                == YevA11yTree.ACTION_ACCESSIBILITY_FOCUS) {
            type = AccessibilityEvent
                .TYPE_VIEW_ACCESSIBILITY_FOCUSED;
        } else if (action == YevA11yTree.ACTION_SET_TEXT) {
            type = AccessibilityEvent.TYPE_VIEW_TEXT_CHANGED;
        } else if (action == YevA11yTree.ACTION_SCROLL_FORWARD
                || action
                    == YevA11yTree.ACTION_SCROLL_BACKWARD) {
            type = AccessibilityEvent.TYPE_VIEW_SCROLLED;
        } else {
            return;
        }
        AccessibilityEvent event = AccessibilityEvent.obtain(type);
        event.setSource(a11yHost, virtualViewId);
        event.setPackageName(getPackageName());
        sendA11yEventUnchecked(event);
    }

    private AccessibilityNodeInfo hostNodeInfo() {
        // closure63-d: the AccessibilityNodeInfo
        // constructors are public only from API 30
        // (api-versions.xml; lint NewApi): on API
        // 21-29 every TalkBack query threw
        // NoSuchMethodError. obtain() is the public
        // factory on every supported API.
        AccessibilityNodeInfo info =
            AccessibilityNodeInfo.obtain(a11yHost);
        info.setPackageName(getPackageName());
        info.setClassName("android.view.View");
        info.setContentDescription("مهامي");
        info.setVisibleToUser(true);
        Rect bounds = new Rect();
        a11yHost.getGlobalVisibleRect(bounds);
        info.setBoundsInScreen(bounds);
        info.setBoundsInParent(bounds);
        YevA11yTree tree = tree(false);
        // closure60-d: advertise every root (orphans /
        // cycle members detached by parse are roots
        // too); adding only the first made later
        // subtrees unreachable to TalkBack.
        java.util.List<YevA11yTree.Node> roots = tree.roots();
        for (int i = 0; i < roots.size(); i++) {
            info.addChild(a11yHost, roots.get(i).index);
        }
        return info;
    }

    private AccessibilityNodeInfo nodeInfo(YevA11yTree tree,
                                           YevA11yTree.Node node) {
        AccessibilityNodeInfo info =
            AccessibilityNodeInfo.obtain(a11yHost,
                                         node.index);
        info.setPackageName(getPackageName());
        info.setClassName(
            YevA11yTree.classNameForRole(node.role));
        info.setViewIdResourceName(
            getPackageName() + ":id/yev_" + node.muiId);
        info.setVisibleToUser(true);
        info.setEnabled(node.has(YevA11yTree.STATE_ENABLED));
        info.setFocusable(node.has(YevA11yTree.STATE_FOCUSABLE));
        info.setFocused(
            node.has(YevA11yTree.STATE_INPUT_FOCUSED));
        info.setAccessibilityFocused(
            node.has(YevA11yTree.STATE_A11Y_FOCUSED));
        info.setClickable(node.has(YevA11yTree.STATE_CLICKABLE));
        info.setLongClickable(
            node.has(YevA11yTree.STATE_LONG_CLICKABLE));
        info.setCheckable(node.has(YevA11yTree.STATE_CHECKABLE));
        info.setChecked(node.has(YevA11yTree.STATE_CHECKED));
        info.setSelected(node.has(YevA11yTree.STATE_SELECTED));
        info.setEditable(node.has(YevA11yTree.STATE_EDITABLE));
        info.setPassword(node.has(YevA11yTree.STATE_PASSWORD));
        info.setScrollable(
            node.has(YevA11yTree.STATE_SCROLLABLE));
        if (Build.VERSION.SDK_INT >= 28) {
            info.setHeading(node.has(YevA11yTree.STATE_HEADING));
        }
        info.setLiveRegion(node.live);
        if (node.has(YevA11yTree.STATE_INVALID)) {
            info.setContentInvalid(true);
            if (node.hint.length() > 0) {
                info.setError(node.hint);
            }
        }
        // Name / value / hint, by role, so TalkBack speaks
        // each element once with its state.
        if (node.role == YevA11yTree.ROLE_TEXTFIELD) {
            info.setText(node.value);
            info.setContentDescription(node.label);
            if (Build.VERSION.SDK_INT >= 26) {
                info.setHintText(node.hint.length() > 0
                    ? node.hint : node.label);
            }
        } else if (node.role == YevA11yTree.ROLE_TEXT
                || node.role == YevA11yTree.ROLE_HEADING
                || node.role == YevA11yTree.ROLE_ALERT) {
            info.setText(node.value.length() > 0
                ? node.label + " " + node.value : node.label);
        } else {
            info.setContentDescription(node.label);
            if (node.value.length() > 0) {
                info.setText(node.value);
            }
            if (Build.VERSION.SDK_INT >= 26
                    && node.hint.length() > 0
                    && !node.has(YevA11yTree.STATE_INVALID)) {
                info.setHintText(node.hint);
            }
        }
        if (Build.VERSION.SDK_INT >= 30) {
            // closure61-d: one host-tested mapping, now
            // including expanded/required (previously
            // parsed then dropped).
            String state =
                YevA11yTree.stateDescriptionFor(node);
            if (state != null) {
                info.setStateDescription(state);
            }
        }
        if (node.hasRange) {
            // TalkBack announces slider/progress position
            // from RangeInfo (closure stage 10).
            // Slider/progress range for TalkBack (stage 11):
            // spoken as a percentage/value, adjustable via
            // the standard scroll actions.
            info.setRangeInfo(
                AccessibilityNodeInfo.RangeInfo.obtain(
                    AccessibilityNodeInfo.RangeInfo
                        .RANGE_TYPE_INT,
                    node.rangeMin, node.rangeMax,
                    node.rangeCurrent));
        }
        if (node.role == YevA11yTree.ROLE_LIST) {
            info.setCollectionInfo(
                AccessibilityNodeInfo.CollectionInfo.obtain(
                    node.children.size(), 1, false));
        }
        // Bounds: YEV dp -> screen px via density + host offset.
        float density = density();
        int left = Math.round(node.x * density);
        int top = Math.round(node.y * density);
        int right = Math.round((node.x + node.w) * density);
        int bottom = Math.round((node.y + node.h) * density);
        info.setBoundsInParent(
            new Rect(left, top, right, bottom));
        int[] hostLocation = new int[2];
        a11yHost.getLocationOnScreen(hostLocation);
        info.setBoundsInScreen(new Rect(
            left + hostLocation[0], top + hostLocation[1],
            right + hostLocation[0],
            bottom + hostLocation[1]));
        if (node.parent < 0) {
            info.setParent(a11yHost);
        } else {
            info.setParent(a11yHost, node.parent);
        }
        for (int i = 0; i < node.children.size(); i++) {
            info.addChild(a11yHost,
                          node.children.get(i).intValue());
        }
        List<Integer> actions = YevA11yTree.actionsFor(node);
        for (int i = 0; i < actions.size(); i++) {
            info.addAction(new AccessibilityNodeInfo
                .AccessibilityAction(
                    actions.get(i).intValue(), null));
        }
        return info;
    }
}
