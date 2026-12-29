package com.yev.hisabati;

import android.Manifest;
import android.app.Activity;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothManager;
import android.bluetooth.le.BluetoothLeScanner;
import android.bluetooth.le.ScanCallback;
import android.bluetooth.le.ScanResult;
import android.content.Context;
import android.content.pm.PackageManager;
import android.hardware.biometrics.BiometricManager;
import android.hardware.biometrics.BiometricPrompt;
import android.hardware.camera2.CameraAccessException;
import android.hardware.camera2.CameraCaptureSession;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraDevice;
import android.hardware.camera2.CameraManager;
import android.hardware.camera2.CaptureRequest;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.AudioAttributes;
import android.media.AudioManager;
import android.media.AudioTrack;
import android.media.MediaPlayer;
import android.media.MediaRecorder;
import android.nfc.NfcAdapter;
import android.nfc.Tag;
import android.os.Build;
import android.os.CancellationSignal;
import android.os.Handler;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.net.Uri;
import android.os.Looper;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.provider.MediaStore;
import android.view.Surface;

import java.util.Collections;
import java.util.List;
import java.util.concurrent.Executor;

/**
 * Real hardware sessions behind the decision layer
 * (std/hardware_sessions.yev / YevSessionPolicy), closure
 * stages 12-13. Embedder code: the app developer writes
 * only YEV. Every entry point re-checks the runtime
 * permission itself and fails closed with a named outcome
 * code (the HS_* categories) instead of throwing
 * SecurityException across the bridge. No session here
 * stores biometric data of any kind: the biometric prompt
 * reports only success / error, exactly like the decision
 * layer requires. This file adds no manifest permissions;
 * the embedder declares only what its YEV program uses
 * (hs_manifest_permissions computes that set).
 *
 * Device proof is the final phone stage; this code is
 * compile-verified against android.jar (API 34) in
 * scripts/check_closure_stage1213.py.
 *
 * Wiring status (closure36-c, stated plainly): NOTHING
 * instantiates or calls this class yet -- YevActivity and
 * the C bridge do not reference it, and the Tasks manifest
 * declares none of the camera/location/biometric/bluetooth/
 * NFC permissions these sessions need. The wired hardware
 * paths in the shipped app are the C bridge's NDK sensors,
 * Vibrator haptics and Keystore storage. This class is the
 * compile-verified adapter awaiting a generic YEV-facing
 * channel; do not read its presence as a working feature.
 */
final class YevHardwareSessions {
    // Outcome codes mirror hs_outcome_name in
    // std/hardware_sessions.yev.
    static final int OUT_OK = 0;
    static final int OUT_PERMISSION_DENIED = 1;
    static final int OUT_UNAVAILABLE = 2;
    static final int OUT_BUSY = 3;
    static final int OUT_ERROR = 4;
    static final int OUT_CANCELLED = 5;

    private final Activity activity;
    private final Handler mainHandler =
            new Handler(Looper.getMainLooper());

    private CameraDevice camera;
    private CameraCaptureSession captureSession;
    // closure51-d: openCamera is async; camera stays null
    // until onOpened, so a second start opened a second
    // device (leaking one), and stopCamera during the
    // open did nothing -- onOpened then started a preview
    // nobody owned (camera left on). cameraGeneration
    // invalidates callbacks from a stopped/superseded
    // open; cameraOpening makes start report BUSY.
    private boolean cameraOpening;
    private int cameraGeneration;
    // closure51-d: written by stopAudio, read by the
    // record thread's loop; without volatile the thread
    // could spin forever on a stale reference.
    private volatile AudioRecord audioRecord;
    private LocationListener locationListener;
    private ScanCallback scanCallback;
    private CancellationSignal biometricCancel;
    private AudioTrack audioTrack;
    private MediaPlayer mediaPlayer;
    // closure67-d: a media player still preparing
    // (openMedia). The live playback keeps playing
    // until the pending one is prepared; only then
    // does it replace it. stopPlayback releases both.
    private MediaPlayer pendingMediaPlayer;
    // closure67-d: pause requested while a pending
    // player prepares; honoured at promotion instead
    // of starting over the caller's pause.
    private boolean mediaPauseRequested;
    // closure52-d: playback callbacks (marker/prepared/
    // completion/error) captured the caller's callback
    // with no identity check. Stopping or superseding a
    // playback did not invalidate them: a queued prepared
    // listener called mp.start() on a released player
    // (IllegalStateException crash), and a stale marker/
    // completion delivered OUT_OK for the new playback.
    // playbackGeneration invalidates superseded callbacks,
    // like cameraGeneration (closure51-d).
    private int playbackGeneration;
    private MediaRecorder videoRecorder;
    private SensorEventListener sensorListener;
    // closure53-d: identity token for the live NFC
    // reader callback (stale tag deliveries after stop /
    // restart were indistinguishable without one).
    private Object nfcSession;
    private int sensorType = -1;

    YevHardwareSessions(Activity activity) {
        this.activity = activity;
    }

    private boolean granted(String permission) {
        // closure57-d: Activity.checkSelfPermission is
        // API 23+ and minSdk is 21 (closure56-d guarded
        // the other newer APIs but missed this one, which
        // every session entry point calls first):
        // NoSuchMethodError instead of an outcome on
        // API 21-22. PackageManager.checkPermission is
        // the pre-23 path (install-time grants there).
        if (Build.VERSION.SDK_INT < 23) {
            return activity.getPackageManager()
                    .checkPermission(permission,
                            activity.getPackageName())
                    == PackageManager.PERMISSION_GRANTED;
        }
        return activity.checkSelfPermission(permission)
                == PackageManager.PERMISSION_GRANTED;
    }

    // ---- Camera2 preview session ----

    interface CameraCallback {
        void onOutcome(int outcome);
    }

    /**
     * Open the first back-facing camera and start a preview
     * repeating request on {@code surface}. The caller owns
     * the surface lifecycle; stopCamera() releases both.
     */
    int startCameraPreview(Surface surface,
                           CameraCallback callback) {
        // closure59-d: a null surface/callback was only
        // discovered asynchronously (after the camera
        // opened, or as an NPE in a callback on the main
        // handler). Refuse before touching hardware,
        // like the other entry points' input checks.
        if (surface == null || callback == null) {
            return OUT_ERROR;
        }
        if (!granted(Manifest.permission.CAMERA)) {
            return OUT_PERMISSION_DENIED;
        }
        if (camera != null || cameraOpening) {
            return OUT_BUSY;
        }
        CameraManager manager = (CameraManager)
                activity.getSystemService(
                        Context.CAMERA_SERVICE);
        if (manager == null) {
            return OUT_UNAVAILABLE;
        }
        try {
            String chosen = null;
            for (String id : manager.getCameraIdList()) {
                CameraCharacteristics chars =
                        manager.getCameraCharacteristics(id);
                Integer facing = chars.get(
                        CameraCharacteristics.LENS_FACING);
                if (facing != null && facing
                        == CameraCharacteristics
                                .LENS_FACING_BACK) {
                    chosen = id;
                    break;
                }
                if (chosen == null) {
                    chosen = id;
                }
            }
            if (chosen == null) {
                return OUT_UNAVAILABLE;
            }
            cameraOpening = true;
            final int generation = ++cameraGeneration;
            manager.openCamera(chosen,
                    new CameraDevice.StateCallback() {
                        @Override
                        public void onOpened(
                                CameraDevice device) {
                            if (generation
                                    != cameraGeneration) {
                                // closure54-d: a stale
                                // open cleared cameraOpening
                                // for the NEW open in
                                // progress (the disconnect/
                                // error paths were guarded
                                // in closure53-d, onOpened
                                // was not): the BUSY guard
                                // fell and a third open raced.
                                device.close();
                                return;
                            }
                            cameraOpening = false;
                            camera = device;
                            createPreviewSession(
                                    surface, callback);
                        }

                        @Override
                        public void onDisconnected(
                                CameraDevice device) {
                            device.close();
                            // closure56-d: the capture
                            // session of a disconnected /
                            // errored device stayed assigned
                            // and open (pipeline leak; a
                            // later stop closed the stale
                            // session, not the live one).
                            if (camera == device
                                    && captureSession != null) {
                                captureSession.close();
                                captureSession = null;
                            }
                            // closure53-d: a stale device's
                            // disconnect cleared cameraOpening
                            // for a NEW open in progress (the
                            // BUSY guard fell, a third open
                            // raced) and delivered OUT_ERROR
                            // to the old caller as if current.
                            if (generation
                                    != cameraGeneration) {
                                return;
                            }
                            cameraOpening = false;
                            if (camera == device) {
                                camera = null;
                            }
                            callback.onOutcome(OUT_ERROR);
                        }

                        @Override
                        public void onError(
                                CameraDevice device,
                                int error) {
                            device.close();
                            if (camera == device
                                    && captureSession != null) {
                                captureSession.close();
                                captureSession = null;
                            }
                            if (generation
                                    != cameraGeneration) {
                                return;
                            }
                            cameraOpening = false;
                            if (camera == device) {
                                camera = null;
                            }
                            callback.onOutcome(OUT_ERROR);
                        }
                    }, mainHandler);
            return OUT_OK;
        } catch (CameraAccessException | SecurityException e) {
            cameraOpening = false;
            return OUT_ERROR;
        }
    }

    private void createPreviewSession(Surface surface,
                                      CameraCallback callback) {
        final CameraDevice device = camera;
        if (device == null) {
            callback.onOutcome(OUT_ERROR);
            return;
        }
        try {
            device.createCaptureSession(
                    Collections.singletonList(surface),
                    new CameraCaptureSession.StateCallback() {
                        @Override
                        public void onConfigured(
                                CameraCaptureSession session) {
                            if (camera != device) {
                                // Stopped while configuring:
                                // do not start a preview
                                // nobody owns.
                                session.close();
                                return;
                            }
                            captureSession = session;
                            try {
                                CaptureRequest.Builder builder =
                                        device.createCaptureRequest(
                                                CameraDevice
                                                        .TEMPLATE_PREVIEW);
                                builder.addTarget(surface);
                                session.setRepeatingRequest(
                                        builder.build(),
                                        null, mainHandler);
                                callback.onOutcome(OUT_OK);
                            } catch (CameraAccessException
                                    | IllegalStateException
                                    | IllegalArgumentException e) {
                                // closure53-d: the configured
                                // session stayed assigned and
                                // open after a failed repeating
                                // request: camera held, preview
                                // dead, start reported BUSY
                                // until an explicit stop.
                                // closure54-d: the camera
                                // itself also stayed assigned,
                                // so a retry after the error
                                // outcome still hit BUSY.
                                session.close();
                                if (captureSession == session) {
                                    captureSession = null;
                                }
                                if (camera == device) {
                                    camera = null;
                                    device.close();
                                }
                                callback.onOutcome(OUT_ERROR);
                            }
                        }

                        @Override
                        public void onConfigureFailed(
                                CameraCaptureSession session) {
                            // closure51-d: an unclosed
                            // failed session leaks the
                            // camera pipeline.
                            session.close();
                            // closure53-d: stale failure for
                            // a superseded device delivered
                            // OUT_ERROR against the new
                            // preview.
                            if (camera == device) {
                                // closure54-d: release the
                                // camera too, or retry after
                                // the error hits BUSY.
                                camera = null;
                                device.close();
                                callback.onOutcome(OUT_ERROR);
                            }
                        }
                    }, mainHandler);
        } catch (CameraAccessException | SecurityException
                | IllegalArgumentException e) {
            // closure54-d: a null/invalid surface throws
            // IllegalArgumentException from
            // createCaptureSession; and the camera stayed
            // assigned, so retry hit BUSY.
            if (camera == device) {
                camera = null;
                device.close();
            }
            callback.onOutcome(OUT_ERROR);
        }
    }

    void stopCamera() {
        cameraGeneration++;
        cameraOpening = false;
        if (captureSession != null) {
            captureSession.close();
            captureSession = null;
        }
        if (camera != null) {
            camera.close();
            camera = null;
        }
    }

    // ---- Location subscription ----

    interface LocationCallback {
        void onLocation(double latitude, double longitude,
                        float accuracyMeters, long timeMs);

        void onOutcome(int outcome);
    }

    private static boolean providerEnabled(
            LocationManager manager, String provider) {
        try {
            return manager.isProviderEnabled(provider);
        } catch (IllegalArgumentException e) {
            return false;
        }
    }

    int startLocation(long minTimeMs, float minDistanceM,
                      boolean precise,
                      LocationCallback callback) {
        // closure60-d: negative/NaN cadence values were
        // passed to requestLocationUpdates, whose
        // IllegalArgumentException surfaced as OUT_ERROR
        // only after stopLocation() had already torn
        // down the live subscription below -- a bad
        // restart killed a working session. Validate
        // before touching anything (same order as the
        // closure59-d null checks).
        if (callback == null || minTimeMs < 0
                || minDistanceM < 0
                || minDistanceM != minDistanceM
                || minDistanceM == Float.POSITIVE_INFINITY) {
            return OUT_ERROR;
        }
        String permission = precise
                ? Manifest.permission.ACCESS_FINE_LOCATION
                : Manifest.permission.ACCESS_COARSE_LOCATION;
        if (!granted(permission)
                && !granted(Manifest.permission
                        .ACCESS_COARSE_LOCATION)) {
            return OUT_PERMISSION_DENIED;
        }
        LocationManager manager = (LocationManager)
                activity.getSystemService(
                        Context.LOCATION_SERVICE);
        if (manager == null) {
            return OUT_UNAVAILABLE;
        }
        // closure53-d: isProviderEnabled throws
        // IllegalArgumentException for a provider the
        // device does not have (GPS-only / network-only
        // hardware) -- uncaught, it crashed the caller
        // instead of returning OUT_UNAVAILABLE. And a
        // precise request with only the coarse grant
        // picked GPS, then died on SecurityException
        // instead of falling back to network.
        boolean fineGranted = granted(Manifest.permission
                .ACCESS_FINE_LOCATION);
        // closure65-d: isProviderEnabled throws for a
        // provider the device does not have, and the
        // single try around the whole chain meant a
        // missing GPS provider aborted the selection
        // before the network fallback was ever tried
        // (closure53-d meant to add that fallback).
        // Ask per provider; a missing one is simply
        // not enabled.
        String provider = null;
        if (precise && fineGranted
                && providerEnabled(manager,
                        LocationManager.GPS_PROVIDER)) {
            provider = LocationManager.GPS_PROVIDER;
        } else if (providerEnabled(manager,
                LocationManager.NETWORK_PROVIDER)) {
            provider = LocationManager.NETWORK_PROVIDER;
        } else if (fineGranted
                && providerEnabled(manager,
                        LocationManager.GPS_PROVIDER)) {
            provider = LocationManager.GPS_PROVIDER;
        }
        if (provider == null) {
            return OUT_UNAVAILABLE;
        }
        // closure67-d: stopLocation() ran before
        // requestLocationUpdates, so a restart the
        // framework refused (provider vanished or
        // permission revoked between the checks above
        // and the request) killed the live subscription
        // and then reported OUT_ERROR -- the
        // closure60/64/66-d restart order, still present
        // here. Request the new subscription first; on
        // failure restore the old listener as live (it
        // was never removed), on success remove it.
        final LocationListener previousListener =
            locationListener;
        final LocationListener[] self =
            new LocationListener[1];
        self[0] = new LocationListener() {
            @Override
            public void onLocationChanged(Location location) {
                // closure53-d: queued fixes from a stopped
                // / replaced subscription delivered as if
                // current.
                // closure61-d: a null fix NPE'd here (the
                // NFC/sensor callbacks were guarded in
                // closure60-d, this one was not).
                if (location != null
                        && locationListener == self[0]) {
                    callback.onLocation(
                            location.getLatitude(),
                            location.getLongitude(),
                            // closure54-d: no accuracy
                            // estimate read as 0 m (a
                            // perfect fix); -1 = unknown.
                            location.hasAccuracy()
                                ? location.getAccuracy()
                                : -1.0f,
                            location.getTime());
                }
            }

            @Override
            public void onProviderDisabled(String p) {
                if (locationListener == self[0]) {
                    callback.onOutcome(OUT_UNAVAILABLE);
                }
            }

            // closure61-d: LocationListener's default
            // methods exist only on newer Android (the
            // android-34 jar shows defaults; onProvider-
            // Enabled/onStatusChanged are API 1 interface
            // methods with no default on API 21-29, and
            // minSdk is 21). Implementing only the two
            // methods above meant the framework calling
            // either of these threw AbstractMethodError
            // in the app process on older devices.
            // Implement the whole interface explicitly.
            @Override
            public void onProviderEnabled(String p) {
                if (locationListener == self[0]) {
                    callback.onOutcome(OUT_OK);
                }
            }

            @Override
            public void onStatusChanged(String provider,
                                        int status,
                                        android.os.Bundle extras) {
                // Deprecated transient status; provider
                // enable/disable above is the signal.
            }

            @Override
            public void onLocationChanged(
                    java.util.List<Location> locations) {
                if (locations != null) {
                    for (Location location : locations) {
                        onLocationChanged(location);
                    }
                }
            }

            @Override
            public void onFlushComplete(int requestCode) {
            }
        };
        locationListener = self[0];
        try {
            manager.requestLocationUpdates(provider,
                    minTimeMs, minDistanceM,
                    locationListener, Looper.getMainLooper());
        } catch (SecurityException | IllegalArgumentException e) {
            locationListener = previousListener;
            return OUT_ERROR;
        }
        if (previousListener != null
                && previousListener != self[0]) {
            manager.removeUpdates(previousListener);
        }
        return OUT_OK;
    }

    void stopLocation() {
        if (locationListener != null) {
            LocationManager manager = (LocationManager)
                    activity.getSystemService(
                            Context.LOCATION_SERVICE);
            if (manager != null) {
                manager.removeUpdates(locationListener);
            }
            locationListener = null;
        }
    }

    // ---- AudioRecord stream ----

    interface AudioCallback {
        /** PCM16 mono samples; the array is reused. */
        void onSamples(short[] samples, int count);
    }

    /**
     * Start recording PCM16 mono at {@code sampleRateHz} on
     * a dedicated thread. stopAudio() ends the stream.
     */
    int startAudio(int sampleRateHz, AudioCallback callback) {
        // closure60-d: an out-of-range rate read as
        // OUT_UNAVAILABLE (getMinBufferSize error)
        // instead of the caller error playPcm already
        // names OUT_ERROR for the same range.
        if (callback == null || sampleRateHz < 8000
                || sampleRateHz > 192000) {
            return OUT_ERROR;
        }
        if (!granted(Manifest.permission.RECORD_AUDIO)) {
            return OUT_PERMISSION_DENIED;
        }
        if (audioRecord != null) {
            return OUT_BUSY;
        }
        int minBuffer = AudioRecord.getMinBufferSize(
                sampleRateHz, AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT);
        if (minBuffer <= 0) {
            return OUT_UNAVAILABLE;
        }
        try {
            audioRecord = new AudioRecord(
                    MediaRecorder.AudioSource.MIC,
                    sampleRateHz, AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT,
                    minBuffer * 2);
        } catch (SecurityException | IllegalArgumentException e) {
            audioRecord = null;
            return OUT_ERROR;
        }
        if (audioRecord.getState()
                != AudioRecord.STATE_INITIALIZED) {
            audioRecord.release();
            audioRecord = null;
            return OUT_ERROR;
        }
        final AudioRecord recorder = audioRecord;
        Thread thread = new Thread(() -> {
            short[] buffer = new short[minBuffer];
            try {
                recorder.startRecording();
                while (audioRecord == recorder) {
                    int read = recorder.read(buffer, 0,
                            buffer.length);
                    if (read > 0 && audioRecord == recorder) {
                        // closure54-d: a read returning
                        // after stop/restart delivered
                        // stale samples as live.
                        callback.onSamples(buffer, read);
                    } else if (read < 0) {
                        break;
                    } else {
                        // closure51-d: read()==0 in a
                        // tight loop burns a core.
                        Thread.yield();
                    }
                }
            } catch (RuntimeException e) {
                // closure51-d: startRecording/callback
                // failure used to kill this thread and
                // leak the recorder still recording.
            } finally {
                if (audioRecord == recorder) {
                    audioRecord = null;
                    try {
                        recorder.stop();
                    } catch (IllegalStateException ignored) {
                    }
                    recorder.release();
                }
            }
        }, "yev-audio-record");
        thread.setDaemon(true);
        thread.start();
        return OUT_OK;
    }

    void stopAudio() {
        AudioRecord recorder = audioRecord;
        audioRecord = null;
        if (recorder != null) {
            try {
                recorder.stop();
            } catch (IllegalStateException ignored) {
                // Already stopped; release below still runs.
            }
            recorder.release();
        }
    }

    // ---- Biometric prompt (result only, no data) ----

    interface BiometricCallback {
        void onOutcome(int outcome);
    }

    int biometricAvailability() {
        // closure56-d: BiometricManager is API 29+
        // (BiometricPrompt 28, getMainExecutor 28) and
        // minSdk is 21: unguarded, this threw
        // NoClassDefFoundError on API 21-28 instead of
        // returning an outcome. startBiometric gates on
        // this, so one guard covers both.
        if (Build.VERSION.SDK_INT < 29) {
            return OUT_UNAVAILABLE;
        }
        BiometricManager manager = (BiometricManager)
                activity.getSystemService(
                        Context.BIOMETRIC_SERVICE);
        if (manager == null) {
            return OUT_UNAVAILABLE;
        }
        int result = Build.VERSION.SDK_INT >= 30
                ? manager.canAuthenticate(
                        BiometricManager.Authenticators
                                .BIOMETRIC_STRONG)
                : manager.canAuthenticate();
        return result == BiometricManager.BIOMETRIC_SUCCESS
                ? OUT_OK : OUT_UNAVAILABLE;
    }

    int startBiometric(String title, String subtitle,
                       String negativeText,
                       BiometricCallback callback) {
        // closure52-d: a second start overwrote
        // biometricCancel, leaving the first prompt
        // uncancellable with both callbacks live; empty
        // title/negative text makes Builder.build() throw
        // IllegalArgumentException instead of an outcome.
        if (biometricCancel != null) {
            return OUT_BUSY;
        }
        if (title == null || title.isEmpty()
                || negativeText == null
                || negativeText.isEmpty()
                || callback == null) {
            return OUT_ERROR;
        }
        if (biometricAvailability() != OUT_OK) {
            return OUT_UNAVAILABLE;
        }
        Executor executor = activity.getMainExecutor();
        // closure53-d: callbacks cleared biometricCancel
        // unconditionally. Cancel -> start a new prompt
        // -> the OLD prompt's error callback then nulled
        // the NEW prompt's signal: uncancellable, and a
        // further start was allowed over it. Only the
        // owning prompt may clear its own signal.
        final CancellationSignal[] mine =
            new CancellationSignal[1];
        // closure67-d: every terminal path delivered
        // unconditionally. A prompt cancelled and
        // replaced still delivered its stale error to
        // the old caller (every other session drops
        // stale callbacks by identity), and the
        // negative button plus a following
        // BIOMETRIC_ERROR_NEGATIVE_BUTTON could each
        // deliver -- the second as OUT_ERROR, although
        // the logic header maps 13 to CANCELLED. One
        // delivery per prompt, only while it is the
        // live one; cancelBiometric() therefore
        // delivers nothing, like the other stop* calls.
        final boolean[] delivered = new boolean[1];
        BiometricPrompt prompt;
        try {
            BiometricPrompt.Builder builder =
                    new BiometricPrompt.Builder(activity)
                    .setTitle(title)
                    .setSubtitle(subtitle);
            // closure64-d: availability checks
            // BIOMETRIC_STRONG (API 30+) but the prompt
            // defaulted to BIOMETRIC_WEAK, so a weak
            // face unlock satisfied a session the
            // decision layer believed was strong-only.
            // setAllowedAuthenticators is API 30+
            // (api-versions.xml); below that
            // canAuthenticate() has no strength split.
            if (Build.VERSION.SDK_INT >= 30) {
                builder.setAllowedAuthenticators(
                        BiometricManager.Authenticators
                                .BIOMETRIC_STRONG);
            }
            prompt = builder
                    .setNegativeButton(negativeText, executor,
                            (dialog, which) -> {
                                deliverBiometric(callback,
                                        mine, delivered,
                                        OUT_CANCELLED);
                            })
                    .build();
        } catch (RuntimeException e) {
            // closure58-d: build() validation (title /
            // negative-text limits) threw uncaught --
            // only authenticate() was guarded
            // (closure54-d).
            return OUT_ERROR;
        }
        mine[0] = new CancellationSignal();
        biometricCancel = mine[0];
        try {
        prompt.authenticate(mine[0], executor,
                new BiometricPrompt.AuthenticationCallback() {
                    @Override
                    public void onAuthenticationSucceeded(
                            BiometricPrompt
                                    .AuthenticationResult r) {
                        // Result only: no CryptoObject, no
                        // biometric data crosses the bridge.
                        deliverBiometric(callback, mine,
                                delivered, OUT_OK);
                    }

                    @Override
                    public void onAuthenticationError(
                            int errorCode, CharSequence err) {
                        deliverBiometric(callback, mine,
                                delivered,
                                errorCode == BiometricPrompt
                                        .BIOMETRIC_ERROR_USER_CANCELED
                                        || errorCode
                                        == BiometricPrompt
                                        .BIOMETRIC_ERROR_CANCELED
                                        // 13 = NEGATIVE_BUTTON
                                        // (no public framework
                                        // constant; the logic
                                        // header maps it to
                                        // CANCELLED)
                                        || errorCode == 13
                                        ? OUT_CANCELLED
                                        : OUT_ERROR);
                    }
                });
        } catch (RuntimeException e) {
            // closure54-d: authenticate() throwing (bad
            // title length, activity state) left
            // biometricCancel set: BUSY forever, no prompt.
            if (biometricCancel == mine[0]) {
                biometricCancel = null;
            }
            return OUT_ERROR;
        }
        return OUT_OK;
    }

    // closure67-d: single-delivery gate (see
    // startBiometric). Only the live prompt delivers,
    // and only once.
    private void deliverBiometric(
            BiometricCallback callback,
            CancellationSignal[] mine,
            boolean[] delivered, int outcome) {
        if (delivered[0] || biometricCancel != mine[0]) {
            return;
        }
        delivered[0] = true;
        biometricCancel = null;
        callback.onOutcome(outcome);
    }

    void cancelBiometric() {
        if (biometricCancel != null) {
            biometricCancel.cancel();
            biometricCancel = null;
        }
    }

    // ---- Bluetooth LE scan ----

    interface BluetoothCallback {
        void onSighting(String address, int rssi);

        void onOutcome(int outcome);
    }

    int startBluetoothScan(BluetoothCallback callback) {
        if (callback == null) {
            return OUT_ERROR;
        }
        if (Build.VERSION.SDK_INT >= 31
                && !granted(Manifest.permission
                        .BLUETOOTH_SCAN)) {
            return OUT_PERMISSION_DENIED;
        }
        // closure64-d: onSighting delivers the device
        // address, which needs BLUETOOTH_CONNECT from
        // API 31 (closure52-d caught the callback
        // SecurityException) -- but that was only
        // discovered on the first sighting. With SCAN
        // granted and CONNECT denied the scan started,
        // reported OUT_OK, and ran indefinitely
        // sighting nothing it could report. The
        // session contract cannot be honoured without
        // CONNECT, so refuse up front, like SCAN.
        if (Build.VERSION.SDK_INT >= 31
                && !granted(Manifest.permission
                        .BLUETOOTH_CONNECT)) {
            return OUT_PERMISSION_DENIED;
        }
        if (Build.VERSION.SDK_INT < 31) {
            // closure58-d: pre-31 BLE scan also needs
            // BLUETOOTH_ADMIN declared, and scan RESULTS
            // are only delivered with a location grant
            // (ACCESS_FINE_LOCATION for targetSdk 29+,
            // coarse suffices below that). Neither was
            // checked: the scan started, reported OUT_OK
            // and silently never sighted anything.
            if (!granted(Manifest.permission
                    .BLUETOOTH_ADMIN)) {
                return OUT_PERMISSION_DENIED;
            }
            // closure64-d: pre-31 getAddress() needs
            // BLUETOOTH itself (the CONNECT analogue
            // above); ADMIN alone started a scan whose
            // sightings could never be reported.
            if (!granted(Manifest.permission
                    .BLUETOOTH)) {
                return OUT_PERMISSION_DENIED;
            }
            int target = activity.getApplicationInfo()
                    .targetSdkVersion;
            boolean location = target >= 29
                ? granted(Manifest.permission
                        .ACCESS_FINE_LOCATION)
                : granted(Manifest.permission
                        .ACCESS_FINE_LOCATION)
                    || granted(Manifest.permission
                        .ACCESS_COARSE_LOCATION);
            if (!location) {
                return OUT_PERMISSION_DENIED;
            }
        }
        BluetoothManager manager = (BluetoothManager)
                activity.getSystemService(
                        Context.BLUETOOTH_SERVICE);
        BluetoothAdapter adapter = manager == null
                ? null : manager.getAdapter();
        if (adapter == null || !adapter.isEnabled()) {
            return OUT_UNAVAILABLE;
        }
        BluetoothLeScanner scanner =
                adapter.getBluetoothLeScanner();
        if (scanner == null) {
            return OUT_UNAVAILABLE;
        }
        // closure66-d: the live scan was stopped before
        // startScan, so a restart the radio refused
        // (permission revoked / Bluetooth off between
        // the checks above and here) killed a working
        // scan and reported the failure -- the
        // closure60-d/64-d restart order. Start the new
        // scan first; only then stop the old one. The
        // old callback stays the live one until the new
        // scan is actually running, so its sightings
        // keep delivering and a failed restart changes
        // nothing.
        final ScanCallback previousScan = scanCallback;
        final ScanCallback[] scanSelf = new ScanCallback[1];
        scanSelf[0] = new ScanCallback() {
            @Override
            public void onScanResult(int type,
                                     ScanResult result) {
                // closure53-d: queued results from a
                // stopped/replaced scan delivered as
                // current sightings.
                if (scanCallback != scanSelf[0]) {
                    return;
                }
                // closure52-d: getAddress() needs
                // BLUETOOTH_CONNECT on API 31+, which this
                // start path never checked (only SCAN): a
                // scan-only grant crashed in the callback.
                try {
                    if (result == null
                            || result.getDevice() == null) {
                        return;
                    }
                    callback.onSighting(
                            result.getDevice().getAddress(),
                            result.getRssi());
                } catch (SecurityException e) {
                    // closure60-d: the scan stayed live, so
                    // every later sighting re-delivered
                    // OUT_PERMISSION_DENIED (outcome spam)
                    // while activeKinds kept reporting a
                    // working scan that could never report
                    // an address. End the session, deliver
                    // once.
                    stopBluetoothScan();
                    callback.onOutcome(
                            OUT_PERMISSION_DENIED);
                }
            }

            @Override
            public void onScanFailed(int errorCode) {
                if (scanCallback == scanSelf[0]) {
                    // closure54-d: the dead scan stayed
                    // registered as live (activeKinds lied,
                    // stop tried to stop a failed scan).
                    scanCallback = null;
                    callback.onOutcome(OUT_ERROR);
                }
            }
        };
        try {
            scanner.startScan(scanSelf[0]);
        } catch (SecurityException e) {
            return OUT_PERMISSION_DENIED;
        } catch (IllegalStateException e) {
            // Bluetooth turned off between the isEnabled
            // check and startScan.
            return OUT_UNAVAILABLE;
        }
        scanCallback = scanSelf[0];
        if (previousScan != null
                && previousScan != scanSelf[0]) {
            stopScanCallback(previousScan);
        }
        return OUT_OK;
    }

    // closure66-d: stop one named scan (the replaced
    // one above) without touching the live field.
    private void stopScanCallback(ScanCallback target) {
        BluetoothManager manager = (BluetoothManager)
                activity.getSystemService(
                        Context.BLUETOOTH_SERVICE);
        BluetoothAdapter adapter = manager == null
                ? null : manager.getAdapter();
        if (adapter != null
                && adapter.getBluetoothLeScanner() != null) {
            try {
                adapter.getBluetoothLeScanner()
                        .stopScan(target);
            } catch (SecurityException
                    | IllegalStateException ignored) {
                // Permission revoked / Bluetooth off
                // mid-scan; nothing to stop.
            }
        }
    }

    void stopBluetoothScan() {
        if (scanCallback == null) {
            return;
        }
        stopScanCallback(scanCallback);
        scanCallback = null;
    }

    // ---- NFC reader mode ----

    interface NfcCallback {
        void onTag(String[] techList);

        void onOutcome(int outcome);
    }

    int startNfcReader(NfcCallback callback) {
        if (callback == null) {
            return OUT_ERROR;
        }
        // closure59-d: NFC was the one session that
        // never checked its permission; an undeclared
        // NFC permission surfaced as OUT_ERROR from
        // enableReaderMode's SecurityException instead
        // of the permission truth every other session
        // reports.
        if (!granted(Manifest.permission.NFC)) {
            return OUT_PERMISSION_DENIED;
        }
        NfcAdapter adapter =
                NfcAdapter.getDefaultAdapter(activity);
        if (adapter == null || !adapter.isEnabled()) {
            return OUT_UNAVAILABLE;
        }
        int flags = NfcAdapter.FLAG_READER_NFC_A
                | NfcAdapter.FLAG_READER_NFC_B
                | NfcAdapter.FLAG_READER_NFC_F
                | NfcAdapter.FLAG_READER_NFC_V
                | NfcAdapter.FLAG_READER_SKIP_NDEF_CHECK;
        final Object session = new Object();
        // closure66-d: the session token was replaced
        // before enableReaderMode, so a failed restart
        // (activity not resumed, permission gone)
        // gated off the still-registered old callback
        // -- its tags were dropped as stale while
        // activeKinds reported the new session live,
        // then the catch nulled the token and reported
        // idle with reader mode still enabled.
        // closure68-d: assigning only after
        // enableReaderMode returned (closure66-d's
        // order) dropped the opposite race: the
        // ReaderCallback runs on a binder thread, so a
        // tag already in the field could be delivered
        // before the assignment and was gated off as
        // stale -- the first read of every session
        // could silently vanish. Assign before enabling
        // (the closure67-d location order) and restore
        // the previous token if enabling fails, so a
        // failed restart still leaves the old session
        // exactly as it was.
        final Object previousSession = nfcSession;
        nfcSession = session;
        try {
            adapter.enableReaderMode(activity,
                    (Tag tag) -> {
                        // closure53-d: a tag queued before
                        // stop/restart delivered to the old
                        // callback as a live read.
                        if (nfcSession == session
                                && tag != null) {
                            // closure60-d: a null tag NPE'd
                            // in the reader callback.
                            callback.onTag(
                                    tag.getTechList());
                        }
                    },
                    flags, null);
        } catch (IllegalStateException
                | SecurityException e) {
            // Activity not resumed: enableReaderMode
            // throws instead of returning an outcome.
            // closure54-d: SecurityException when the NFC
            // permission is not declared, likewise.
            // closure68-d: restore the previous session
            // token (see above); the old reader callback
            // is still the registered one.
            nfcSession = previousSession;
            return OUT_ERROR;
        }
        return OUT_OK;
    }

    void stopNfcReader() {
        nfcSession = null;
        NfcAdapter adapter =
                NfcAdapter.getDefaultAdapter(activity);
        if (adapter != null) {
            try {
                adapter.disableReaderMode(activity);
            } catch (IllegalStateException
                    | SecurityException ignored) {
                // Already disabled / not resumed / no
                // NFC permission declared (closure54-d).
            }
        }
    }


    // ---- Audio playback (AudioPlayer, section 20.14) ----

    interface PlaybackCallback {
        void onOutcome(int outcome);
    }

    /** Play PCM16 mono samples through AudioTrack. */
    int playPcm(short[] samples, int sampleRateHz,
                PlaybackCallback callback) {
        if (callback == null
                || samples == null || samples.length == 0
                || samples.length > 64 * 1024 * 1024
                || sampleRateHz < 8000
                || sampleRateHz > 192000) {
            // closure54-d: samples.length * 2 below
            // overflowed int for a huge array.
            return OUT_ERROR;
        }
        // closure64-d: stopPlayback() ran before the
        // buffer check, so a restart the device could
        // not serve killed the live playback and then
        // reported UNAVAILABLE (the closure60-d
        // location order, still present here).
        // Validate first; only a servable restart
        // replaces the current playback.
        int minBuffer = AudioTrack.getMinBufferSize(
                sampleRateHz, AudioFormat.CHANNEL_OUT_MONO,
                AudioFormat.ENCODING_PCM_16BIT);
        if (minBuffer <= 0) {
            return OUT_UNAVAILABLE;
        }
        // closure67-d: closure64-d moved only the
        // buffer check ahead of stopPlayback(); the
        // track construction, state check, write and
        // marker setup still ran after it, so a restart
        // failing at any of those killed the live
        // playback and then reported OUT_ERROR. Build
        // and load the new track first; only a servable
        // restart replaces the current playback.
        AudioTrack track;
        try {
            // closure56-d: AudioTrack.Builder is API 23+
            // and minSdk is 21; the deprecated constructor
            // is the pre-23 path (same static mode).
            if (Build.VERSION.SDK_INT < 23) {
                track = new AudioTrack(
                        AudioManager.STREAM_MUSIC,
                        sampleRateHz,
                        AudioFormat.CHANNEL_OUT_MONO,
                        AudioFormat.ENCODING_PCM_16BIT,
                        Math.max(minBuffer,
                                samples.length * 2),
                        AudioTrack.MODE_STATIC);
            } else {
            track = new AudioTrack.Builder()
                    .setAudioAttributes(
                            new AudioAttributes.Builder()
                                    .setUsage(AudioAttributes
                                            .USAGE_MEDIA)
                                            .setContentType(
                                            AudioAttributes
                                                    .CONTENT_TYPE_MUSIC)
                                            .build())
                    .setAudioFormat(new AudioFormat.Builder()
                            .setSampleRate(sampleRateHz)
                            .setChannelMask(AudioFormat
                                    .CHANNEL_OUT_MONO)
                            .setEncoding(AudioFormat
                                    .ENCODING_PCM_16BIT)
                            .build())
                    .setBufferSizeInBytes(Math.max(minBuffer,
                            samples.length * 2))
                    .setTransferMode(AudioTrack.MODE_STATIC)
                    .build();
            }
        } catch (IllegalArgumentException
                | UnsupportedOperationException e) {
            return OUT_ERROR;
        }
        if (track.getState()
                != AudioTrack.STATE_INITIALIZED) {
            track.release();
            return OUT_ERROR;
        }
        // closure52-d: write() can accept fewer samples
        // than given (or return an error code); the marker
        // was still set at samples.length, so it never
        // fired, no outcome was ever delivered, and the
        // track sat held until the next stop.
        int written = track.write(samples, 0,
                                  samples.length);
        if (written != samples.length) {
            track.release();
            return OUT_ERROR;
        }
        // closure54-d: a failed marker meant no outcome
        // was ever delivered and the track sat held.
        if (track.setNotificationMarkerPosition(
                samples.length) != AudioTrack.SUCCESS) {
            track.release();
            return OUT_ERROR;
        }
        stopPlayback();
        audioTrack = track;
        final int generation = playbackGeneration;
        track.setPlaybackPositionUpdateListener(
                new AudioTrack
                        .OnPlaybackPositionUpdateListener() {
                    @Override
                    public void onMarkerReached(
                            AudioTrack reached) {
                        if (generation == playbackGeneration
                                && audioTrack == track) {
                            callback.onOutcome(OUT_OK);
                        }
                    }

                    @Override
                    public void onPeriodicNotification(
                            AudioTrack track) {
                    }
                }, mainHandler);
        try {
            track.play();
        } catch (IllegalStateException e) {
            stopPlayback();
            return OUT_ERROR;
        }
        return OUT_OK;
    }

    void pausePlayback() {
        if (mediaPlayer != null
                || pendingMediaPlayer != null) {
            mediaPauseRequested = true;
        }
        if (audioTrack != null) {
            try {
                audioTrack.pause();
            } catch (IllegalStateException ignored) {
                // closure53-d: pause on a stopped /
                // uninitialised track threw, unlike the
                // guarded MediaPlayer path below.
            }
        }
        if (mediaPlayer != null) {
            try {
                mediaPlayer.pause();
            } catch (IllegalStateException ignored) {
            }
        }
    }

    void resumePlayback() {
        mediaPauseRequested = false;
        if (audioTrack != null) {
            try {
                audioTrack.play();
            } catch (IllegalStateException ignored) {
            }
        }
        if (mediaPlayer != null) {
            try {
                mediaPlayer.start();
            } catch (IllegalStateException ignored) {
            }
        }
    }

    void stopPlayback() {
        mediaPauseRequested = false;
        playbackGeneration++;
        if (audioTrack != null) {
            try {
                audioTrack.stop();
            } catch (IllegalStateException ignored) {
            }
            audioTrack.release();
            audioTrack = null;
        }
        if (mediaPlayer != null) {
            mediaPlayer.release();
            mediaPlayer = null;
        }
        if (pendingMediaPlayer != null) {
            pendingMediaPlayer.release();
            pendingMediaPlayer = null;
        }
    }

    // ---- File playback (VideoPlayer/AudioPlayer) ----

    int openMedia(Uri uri, Surface surface,
                  PlaybackCallback callback) {
        if (uri == null || callback == null) {
            return OUT_ERROR;
        }
        // closure66-d: stopPlayback() ran first, so a
        // restart whose source could not be opened
        // (bad URI, revoked grant, dead surface) killed
        // the live playback and then reported OUT_ERROR
        // -- the closure60-d location / closure64-d
        // playPcm order, still present here. Configure
        // the new player first; only a servable restart
        // replaces the current playback.
        MediaPlayer player = new MediaPlayer();
        try {
            player.setDataSource(activity, uri);
            if (surface != null) {
                player.setSurface(surface);
            }
            player.setAudioAttributes(
                    new AudioAttributes.Builder()
                            .setUsage(AudioAttributes
                                    .USAGE_MEDIA)
                                    .setContentType(AudioAttributes
                                    .CONTENT_TYPE_MOVIE)
                            .build());
            // closure67-d: closure66-d configured the
            // new player before stopping the old, but
            // prepareAsync failure (unreachable host,
            // unsupported codec, grant revoked after
            // setDataSource) still landed after the old
            // playback was stopped: a failed restart
            // silenced a working player and reported
            // OUT_ERROR. The new player now prepares as
            // pendingMediaPlayer while the live playback
            // keeps playing; it replaces it only once
            // prepared. A superseded pending player is
            // released and its callbacks gated by
            // identity (closure52-d).
            if (pendingMediaPlayer != null) {
                pendingMediaPlayer.release();
            }
            mediaPauseRequested = false;
            pendingMediaPlayer = player;
            final int generation = playbackGeneration;
            player.setOnPreparedListener(mp -> {
                if (generation != playbackGeneration
                        || pendingMediaPlayer != player) {
                    return;
                }
                pendingMediaPlayer = null;
                boolean paused = mediaPauseRequested;
                stopPlayback();
                mediaPauseRequested = paused;
                mediaPlayer = player;
                final int liveGeneration =
                    playbackGeneration;
                player.setOnCompletionListener(done -> {
                    if (liveGeneration
                            == playbackGeneration
                            && mediaPlayer == player) {
                        callback.onOutcome(OUT_OK);
                    }
                });
                player.setOnErrorListener(
                        (failed, what, extra) -> {
                    if (liveGeneration
                            == playbackGeneration
                            && mediaPlayer == player) {
                        callback.onOutcome(OUT_ERROR);
                    }
                    return true;
                });
                if (!paused) {
                    try {
                        mp.start();
                    } catch (IllegalStateException e) {
                        callback.onOutcome(OUT_ERROR);
                        return;
                    }
                }
                callback.onOutcome(OUT_OK);
            });
            player.setOnErrorListener((mp, what, extra) -> {
                if (pendingMediaPlayer == player) {
                    // Prepare failed: the live playback
                    // was never touched.
                    pendingMediaPlayer = null;
                    player.release();
                    callback.onOutcome(OUT_ERROR);
                }
                return true;
            });
            player.prepareAsync();
            return OUT_OK;
        } catch (java.io.IOException
                | IllegalArgumentException
                | IllegalStateException
                | SecurityException e) {
            // closure53-d: setDataSource/prepareAsync
            // IllegalStateException (player in error
            // state from a bad source) crashed instead
            // of returning an outcome.
            // closure66-d/67-d: release only the new
            // player; the live playback it would have
            // replaced is still playing.
            if (pendingMediaPlayer == player) {
                pendingMediaPlayer = null;
            }
            player.release();
            return OUT_ERROR;
        }
    }

    int seekMedia(int positionMs) {
        if (mediaPlayer == null || positionMs < 0) {
            return OUT_ERROR;
        }
        try {
            mediaPlayer.seekTo(positionMs);
            return OUT_OK;
        } catch (IllegalStateException e) {
            return OUT_ERROR;
        }
    }

    int mediaPositionMs() {
        if (mediaPlayer == null) {
            return -1;
        }
        try {
            return mediaPlayer.getCurrentPosition();
        } catch (IllegalStateException e) {
            return -1;
        }
    }

    int mediaDurationMs() {
        if (mediaPlayer == null) {
            return -1;
        }
        try {
            return mediaPlayer.getDuration();
        } catch (IllegalStateException e) {
            return -1;
        }
    }

    // ---- Video encode (VideoEncoder / Camera video) ----

    int prepareVideoRecording(
                            String outputPath,
                            int width, int height,
                            int bitRate, int frameRate) {
        // closure60-d: caller errors were checked only
        // after permission/BUSY, so a null path with no
        // grant read as PERMISSION_DENIED and an absurd
        // size/rate reached MediaRecorder.prepare()
        // (native allocation attempt) instead of a named
        // outcome. Validate first, with caps far above
        // any phone encoder.
        if (outputPath == null || outputPath.isEmpty()
                || width <= 0 || width > 7680
                || height <= 0 || height > 4320
                || bitRate <= 0 || bitRate > 100000000
                || frameRate <= 0 || frameRate > 240) {
            return OUT_ERROR;
        }
        if (!granted(Manifest.permission.CAMERA)
                || !granted(Manifest.permission
                        .RECORD_AUDIO)) {
            return OUT_PERMISSION_DENIED;
        }
        if (videoRecorder != null) {
            return OUT_BUSY;
        }
        // MediaRecorder(Context) is API 31+; the no-arg
        // constructor is the pre-31 path (closure40: the
        // unguarded call threw NoSuchMethodError on API 30).
        videoRecorder = Build.VERSION.SDK_INT >= 31
            ? new MediaRecorder(activity)
            : new MediaRecorder();
        try {
            videoRecorder.setAudioSource(
                    MediaRecorder.AudioSource.MIC);
            videoRecorder.setVideoSource(
                    MediaRecorder.VideoSource.SURFACE);
            videoRecorder.setOutputFormat(
                    MediaRecorder.OutputFormat.MPEG_4);
            videoRecorder.setOutputFile(outputPath);
            videoRecorder.setVideoSize(width, height);
            videoRecorder.setVideoFrameRate(frameRate);
            videoRecorder.setVideoEncodingBitRate(bitRate);
            videoRecorder.setVideoEncoder(
                    MediaRecorder.VideoEncoder.H264);
            videoRecorder.setAudioEncoder(
                    MediaRecorder.AudioEncoder.AAC);
            videoRecorder.prepare();
            // Caller now targets videoRecorderSurface()
            // from the camera session, then calls
            // startVideoRecording().
            return OUT_OK;
        } catch (java.io.IOException
                | IllegalStateException
                | IllegalArgumentException e) {
            // IllegalArgumentException: bad size/rate/path
            // values from set* -- an outcome, not a crash.
            stopVideoRecording();
            return OUT_ERROR;
        }
    }

    int startVideoRecording() {
        if (videoRecorder == null) {
            return OUT_ERROR;
        }
        try {
            videoRecorder.start();
            return OUT_OK;
        } catch (IllegalStateException e) {
            return OUT_ERROR;
        }
    }

    Surface videoRecorderSurface() {
        if (videoRecorder == null) {
            return null;
        }
        try {
            return videoRecorder.getSurface();
        } catch (IllegalStateException e) {
            // closure53-d: getSurface before prepare /
            // after stop throws instead of returning null.
            return null;
        }
    }

    int stopVideoRecording() {
        if (videoRecorder == null) {
            return OUT_OK;
        }
        int outcome = OUT_OK;
        try {
            videoRecorder.stop();
        } catch (RuntimeException e) {
            // Too-short recording: file is invalid, named.
            // closure53-d: non-IllegalState failures also
            // leaked the recorder (release never ran and
            // the field stayed non-null: BUSY forever).
            outcome = OUT_ERROR;
        } finally {
            videoRecorder.release();
            videoRecorder = null;
        }
        return outcome;
    }

    // ---- Media picker / share / clipboard ----

    /** System photo picker intent (API 33+), SAF below. */
    Intent mediaPickerIntent(boolean allowVideo,
                             int maxItems) {
        if (Build.VERSION.SDK_INT >= 33) {
            Intent intent = new Intent(
                    MediaStore.ACTION_PICK_IMAGES);
            if (allowVideo) {
                intent.setType("*/*");
                intent.putExtra(Intent.EXTRA_MIME_TYPES,
                        new String[] {"image/*", "video/*"});
            }
            if (maxItems > 1) {
                int cap = MediaStore
                        .getPickImagesMaxLimit();
                // closure53-d: EXTRA_PICK_IMAGES_MAX must
                // be > 1; a device cap of 1 made the
                // picker throw on launch.
                if (cap > 1) {
                    intent.putExtra(
                            MediaStore
                                    .EXTRA_PICK_IMAGES_MAX,
                            Math.min(maxItems, cap));
                }
            }
            return intent;
        }
        Intent intent = new Intent(
                Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType(allowVideo ? "*/*" : "image/*");
        if (allowVideo) {
            intent.putExtra(Intent.EXTRA_MIME_TYPES,
                    new String[] {"image/*", "video/*"});
        }
        if (maxItems > 1) {
            intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE,
                    true);
        }
        return intent;
    }

    int clipboardWrite(String label, String text,
                       boolean sensitive) {
        ClipboardManager manager = (ClipboardManager)
                activity.getSystemService(
                        Context.CLIPBOARD_SERVICE);
        if (manager == null || text == null) {
            return OUT_UNAVAILABLE;
        }
        // closure53-d: an oversized clip throws
        // TransactionTooLargeException from
        // setPrimaryClip (binder limit ~1 MiB) and
        // crashed the caller; refuse with an outcome.
        if (text.length() > 512 * 1024) {
            return OUT_ERROR;
        }
        ClipData clip = ClipData.newPlainText(label, text);
        if (sensitive && Build.VERSION.SDK_INT >= 33) {
            android.os.PersistableBundle extras =
                    new android.os.PersistableBundle();
            extras.putBoolean(
                    "android.content.extra.IS_SENSITIVE",
                    true);
            clip.getDescription().setExtras(extras);
        }
        try {
            manager.setPrimaryClip(clip);
        } catch (RuntimeException e) {
            return OUT_ERROR;
        }
        return OUT_OK;
    }

    /** Null when empty or unreadable (focus rules apply). */
    String clipboardRead() {
        ClipboardManager manager = (ClipboardManager)
                activity.getSystemService(
                        Context.CLIPBOARD_SERVICE);
        if (manager == null || !manager.hasPrimaryClip()) {
            return null;
        }
        ClipData clip;
        CharSequence text;
        try {
            clip = manager.getPrimaryClip();
            if (clip == null || clip.getItemCount() == 0) {
                return null;
            }
            // closure54-d: coerceToText can load a URI
            // item and throw (grant gone, provider dead);
            // that crashed the caller instead of null.
            // closure68-d: worse, coerceToText on a URI
            // item opens the provider and reads the whole
            // stream into memory on the calling thread
            // BEFORE the 512K cap below ever runs -- a
            // clip pointing at a multi-megabyte (or
            // slow/cloud) text file was an unbounded
            // load and an ANR/OOM lever for any app that
            // can set the clipboard. Read only the text
            // the clip itself carries (plain or HTML);
            // a URI/intent-only clip has no clipboard
            // text to paste and reads as null.
            ClipData.Item item = clip.getItemAt(0);
            text = item.getText();
            if (text == null) {
                text = item.getHtmlText();
            }
        } catch (RuntimeException e) {
            return null;
        }
        if (text == null) {
            return null;
        }
        // closure53-d: another app's clip was copied
        // whole with no cap (multi-megabyte toString).
        if (text.length() > 512 * 1024) {
            int end = 512 * 1024;
            // closure57-d: the cap could split a
            // surrogate pair (same defect closure55-d
            // fixed in the a11y text cap), leaving a lone
            // surrogate to be pasted/spoken as garbage.
            if (Character.isHighSurrogate(
                    text.charAt(end - 1))) {
                end--;
            }
            text = text.subSequence(0, end);
        }
        return text.toString();
    }

    // ---- Haptics / sensors / device info ----

    int vibrate(long[] patternMs, int[] amplitudes) {
        Vibrator vibrator = (Vibrator) activity
                .getSystemService(Context.VIBRATOR_SERVICE);
        if (vibrator == null || !vibrator.hasVibrator()
                || patternMs == null
                || patternMs.length == 0) {
            return OUT_UNAVAILABLE;
        }
        // closure52-d: createWaveform throws
        // IllegalArgumentException on negative timings or
        // amplitudes outside 0..255; caller-supplied
        // patterns must yield an outcome, not a crash.
        // closure53-d: unbounded pattern length/timings
        // overflowed createWaveform's internal sums.
        if (patternMs.length > 1000) {
            return OUT_ERROR;
        }
        for (long timing : patternMs) {
            if (timing < 0 || timing > 60000) {
                return OUT_ERROR;
            }
        }
        if (amplitudes != null) {
            // closure58-d: a length-mismatched amplitude
            // array was silently dropped and the pattern
            // played at default amplitude with OUT_OK;
            // name the caller error instead.
            if (amplitudes.length != patternMs.length) {
                return OUT_ERROR;
            }
            for (int amplitude : amplitudes) {
                if (amplitude < 0 || amplitude > 255) {
                    return OUT_ERROR;
                }
            }
        }
        try {
            // closure56-d: VibrationEffect /
            // hasAmplitudeControl / vibrate(effect) are
            // API 26+ and minSdk is 21; the deprecated
            // pattern call is the pre-26 path (amplitudes
            // have no pre-26 equivalent and are dropped,
            // timings are honoured).
            if (Build.VERSION.SDK_INT < 26) {
                vibrator.vibrate(patternMs, -1);
            } else if (amplitudes != null
                    && amplitudes.length == patternMs.length
                    && vibrator.hasAmplitudeControl()) {
                vibrator.vibrate(VibrationEffect
                        .createWaveform(patternMs, amplitudes,
                                        -1));
            } else {
                vibrator.vibrate(VibrationEffect
                        .createWaveform(patternMs, -1));
            }
        } catch (IllegalArgumentException
                | SecurityException e) {
            // closure54-d: VIBRATE not declared throws
            // SecurityException, not an outcome.
            return OUT_ERROR;
        }
        return OUT_OK;
    }

    void cancelVibration() {
        Vibrator vibrator = (Vibrator) activity
                .getSystemService(Context.VIBRATOR_SERVICE);
        if (vibrator != null) {
            try {
                vibrator.cancel();
            } catch (SecurityException ignored) {
            }
        }
    }

    interface SensorCallback {
        void onSample(float[] values, long timestampNs);

        void onOutcome(int outcome);
    }

    int startSensor(int type, int delayUs,
                    SensorCallback callback) {
        if (callback == null) {
            return OUT_ERROR;
        }
        // closure59-d: permission-gated sensors reported
        // OUT_ERROR (registerListener SecurityException)
        // instead of OUT_PERMISSION_DENIED. Heart rate
        // needs BODY_SENSORS; step counter needs
        // ACTIVITY_RECOGNITION from API 29 (before that
        // it needed no permission, so do not refuse it
        // for a permission that did not exist).
        if (type == Sensor.TYPE_HEART_RATE
                && !granted(Manifest.permission
                        .BODY_SENSORS)) {
            return OUT_PERMISSION_DENIED;
        }
        // closure64-d: TYPE_STEP_DETECTOR needs the
        // same ACTIVITY_RECOGNITION grant from API 29
        // (motion-sensors guide: step counter AND step
        // detector); only the counter was checked, so
        // the detector registered, reported OUT_OK and
        // silently never delivered a step.
        if ((type == Sensor.TYPE_STEP_COUNTER
                || type == Sensor.TYPE_STEP_DETECTOR)
                && Build.VERSION.SDK_INT >= 29
                && !granted("android.permission"
                        + ".ACTIVITY_RECOGNITION")) {
            return OUT_PERMISSION_DENIED;
        }
        SensorManager manager = (SensorManager) activity
                .getSystemService(Context.SENSOR_SERVICE);
        if (manager == null) {
            return OUT_UNAVAILABLE;
        }
        Sensor sensor = manager.getDefaultSensor(type);
        if (sensor == null) {
            return OUT_UNAVAILABLE;
        }
        // closure66-d: stopSensor() ran before
        // registerListener, so a restart the framework
        // refused (registerListener false /
        // SecurityException for a gated sensor) killed
        // the live subscription and reported OUT_ERROR
        // -- the closure60-d/64-d restart order.
        // Register the new listener first; only then
        // unregister the old one. The old listener
        // stays live until the new registration
        // succeeds, so a failed restart changes
        // nothing.
        final SensorEventListener previousListener =
            sensorListener;
        final SensorEventListener[] sensorSelf =
            new SensorEventListener[1];
        sensorSelf[0] = new SensorEventListener() {
            @Override
            public void onSensorChanged(SensorEvent event) {
                // closure53-d: queued samples from a
                // stopped/replaced listener delivered as
                // current.
                if (sensorListener == sensorSelf[0]
                        && event != null
                        && event.values != null) {
                    // closure60-d: a null event/values
                    // NPE'd on the main handler.
                    callback.onSample(event.values.clone(),
                            event.timestamp);
                }
            }

            @Override
            public void onAccuracyChanged(Sensor s,
                                          int accuracy) {
            }
        };
        // closure53-d: a negative delay other than the
        // SENSOR_DELAY_* constants (-1..-3) is out of
        // contract for registerListener; clamp to normal.
        int delay = delayUs < 0 && delayUs > -4
            ? delayUs : (delayUs < 0 ? 200000 : delayUs);
        boolean ok;
        try {
            ok = manager.registerListener(sensorSelf[0],
                    sensor, delay, mainHandler);
        } catch (SecurityException e) {
            // closure54-d: permission-gated sensors
            // (heart rate) throw instead of returning
            // false when the grant is missing.
            ok = false;
        }
        if (!ok) {
            return OUT_ERROR;
        }
        sensorListener = sensorSelf[0];
        sensorType = type;
        if (previousListener != null
                && previousListener != sensorSelf[0]) {
            manager.unregisterListener(previousListener);
        }
        return OUT_OK;
    }

    void stopSensor() {
        if (sensorListener != null) {
            SensorManager manager = (SensorManager) activity
                    .getSystemService(Context.SENSOR_SERVICE);
            if (manager != null) {
                manager.unregisterListener(sensorListener);
            }
            sensorListener = null;
            sensorType = -1;
        }
    }

    /** device.info facts; no identifiers, no serial. */
    java.util.Map<String, String> deviceInfo() {
        java.util.HashMap<String, String> info =
                new java.util.HashMap<>();
        info.put("manufacturer", Build.MANUFACTURER);
        info.put("model", Build.MODEL);
        info.put("sdk", Integer.toString(
                Build.VERSION.SDK_INT));
        info.put("release", Build.VERSION.RELEASE);
        info.put("abi", Build.SUPPORTED_ABIS.length > 0
                ? Build.SUPPORTED_ABIS[0] : "");
        PackageManager pm = activity.getPackageManager();
        info.put("has_camera", Boolean.toString(pm
                .hasSystemFeature(
                        PackageManager.FEATURE_CAMERA_ANY)));
        info.put("has_microphone", Boolean.toString(pm
                .hasSystemFeature(
                        PackageManager.FEATURE_MICROPHONE)));
        info.put("has_bluetooth_le", Boolean.toString(pm
                .hasSystemFeature(PackageManager
                        .FEATURE_BLUETOOTH_LE)));
        info.put("has_nfc", Boolean.toString(pm
                .hasSystemFeature(
                        PackageManager.FEATURE_NFC)));
        info.put("has_fingerprint", Boolean.toString(pm
                .hasSystemFeature(PackageManager
                        .FEATURE_FINGERPRINT)));
        AudioManager audio = (AudioManager) activity
                .getSystemService(Context.AUDIO_SERVICE);
        if (audio != null) {
            info.put("output_sample_rate", audio
                    .getProperty(AudioManager
                            .PROPERTY_OUTPUT_SAMPLE_RATE));
        }
        return info;
    }

    /** Release every session (lifecycle DESTROY). */
    void stopAll() {
        stopCamera();
        stopLocation();
        stopAudio();
        cancelBiometric();
        stopBluetoothScan();
        stopNfcReader();
        stopPlayback();
        stopVideoRecording();
        stopSensor();
        cancelVibration();
    }

    /** Kinds with a live session, for diagnostics. */
    List<String> activeKinds() {
        java.util.ArrayList<String> kinds =
                new java.util.ArrayList<>();
        // closure58-d: an opening camera, a live
        // biometric prompt and an NFC reader session
        // were missing, so diagnostics reported idle
        // while hardware was held.
        if (camera != null || cameraOpening) {
            kinds.add("camera");
        }
        if (biometricCancel != null) {
            kinds.add("biometric");
        }
        if (nfcSession != null) {
            kinds.add("nfc");
        }
        if (locationListener != null) {
            kinds.add("location");
        }
        if (audioRecord != null) {
            kinds.add("audio_record");
        }
        if (scanCallback != null) {
            kinds.add("bluetooth");
        }
        if (audioTrack != null || mediaPlayer != null
                || pendingMediaPlayer != null) {
            kinds.add("audio_playback");
        }
        if (videoRecorder != null) {
            kinds.add("video_record");
        }
        if (sensorListener != null) {
            kinds.add("sensors");
        }
        return kinds;
    }
}
