package com.yev.tasks;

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
import android.media.MediaRecorder;
import android.nfc.NfcAdapter;
import android.nfc.Tag;
import android.os.Build;
import android.os.CancellationSignal;
import android.os.Handler;
import android.os.Looper;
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
    private AudioRecord audioRecord;
    private LocationListener locationListener;
    private ScanCallback scanCallback;
    private CancellationSignal biometricCancel;

    YevHardwareSessions(Activity activity) {
        this.activity = activity;
    }

    private boolean granted(String permission) {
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
        if (!granted(Manifest.permission.CAMERA)) {
            return OUT_PERMISSION_DENIED;
        }
        if (camera != null) {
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
            manager.openCamera(chosen,
                    new CameraDevice.StateCallback() {
                        @Override
                        public void onOpened(
                                CameraDevice device) {
                            camera = device;
                            createPreviewSession(
                                    surface, callback);
                        }

                        @Override
                        public void onDisconnected(
                                CameraDevice device) {
                            device.close();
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
                            if (camera == device) {
                                camera = null;
                            }
                            callback.onOutcome(OUT_ERROR);
                        }
                    }, mainHandler);
            return OUT_OK;
        } catch (CameraAccessException | SecurityException e) {
            return OUT_ERROR;
        }
    }

    private void createPreviewSession(Surface surface,
                                      CameraCallback callback) {
        try {
            camera.createCaptureSession(
                    Collections.singletonList(surface),
                    new CameraCaptureSession.StateCallback() {
                        @Override
                        public void onConfigured(
                                CameraCaptureSession session) {
                            captureSession = session;
                            try {
                                CaptureRequest.Builder builder =
                                        camera.createCaptureRequest(
                                                CameraDevice
                                                        .TEMPLATE_PREVIEW);
                                builder.addTarget(surface);
                                session.setRepeatingRequest(
                                        builder.build(),
                                        null, mainHandler);
                                callback.onOutcome(OUT_OK);
                            } catch (CameraAccessException e) {
                                callback.onOutcome(OUT_ERROR);
                            }
                        }

                        @Override
                        public void onConfigureFailed(
                                CameraCaptureSession session) {
                            callback.onOutcome(OUT_ERROR);
                        }
                    }, mainHandler);
        } catch (CameraAccessException | SecurityException e) {
            callback.onOutcome(OUT_ERROR);
        }
    }

    void stopCamera() {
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

    int startLocation(long minTimeMs, float minDistanceM,
                      boolean precise,
                      LocationCallback callback) {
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
        String provider = precise
                && manager.isProviderEnabled(
                        LocationManager.GPS_PROVIDER)
                ? LocationManager.GPS_PROVIDER
                : LocationManager.NETWORK_PROVIDER;
        if (!manager.isProviderEnabled(provider)) {
            return OUT_UNAVAILABLE;
        }
        stopLocation();
        locationListener = new LocationListener() {
            @Override
            public void onLocationChanged(Location location) {
                callback.onLocation(location.getLatitude(),
                        location.getLongitude(),
                        location.getAccuracy(),
                        location.getTime());
            }

            @Override
            public void onProviderDisabled(String p) {
                callback.onOutcome(OUT_UNAVAILABLE);
            }
        };
        try {
            manager.requestLocationUpdates(provider,
                    minTimeMs, minDistanceM,
                    locationListener, Looper.getMainLooper());
            return OUT_OK;
        } catch (SecurityException | IllegalArgumentException e) {
            locationListener = null;
            return OUT_ERROR;
        }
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
            recorder.startRecording();
            while (audioRecord == recorder) {
                int read = recorder.read(buffer, 0,
                        buffer.length);
                if (read > 0) {
                    callback.onSamples(buffer, read);
                } else if (read < 0) {
                    break;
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
        if (biometricAvailability() != OUT_OK) {
            return OUT_UNAVAILABLE;
        }
        Executor executor = activity.getMainExecutor();
        BiometricPrompt prompt = new BiometricPrompt.Builder(
                activity)
                .setTitle(title)
                .setSubtitle(subtitle)
                .setNegativeButton(negativeText, executor,
                        (dialog, which) -> callback
                                .onOutcome(OUT_CANCELLED))
                .build();
        biometricCancel = new CancellationSignal();
        prompt.authenticate(biometricCancel, executor,
                new BiometricPrompt.AuthenticationCallback() {
                    @Override
                    public void onAuthenticationSucceeded(
                            BiometricPrompt
                                    .AuthenticationResult r) {
                        // Result only: no CryptoObject, no
                        // biometric data crosses the bridge.
                        callback.onOutcome(OUT_OK);
                    }

                    @Override
                    public void onAuthenticationError(
                            int errorCode, CharSequence err) {
                        callback.onOutcome(
                                errorCode == BiometricPrompt
                                        .BIOMETRIC_ERROR_USER_CANCELED
                                        || errorCode
                                        == BiometricPrompt
                                        .BIOMETRIC_ERROR_CANCELED
                                        ? OUT_CANCELLED
                                        : OUT_ERROR);
                    }
                });
        return OUT_OK;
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
        if (Build.VERSION.SDK_INT >= 31
                && !granted(Manifest.permission
                        .BLUETOOTH_SCAN)) {
            return OUT_PERMISSION_DENIED;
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
        stopBluetoothScan();
        scanCallback = new ScanCallback() {
            @Override
            public void onScanResult(int type,
                                     ScanResult result) {
                callback.onSighting(
                        result.getDevice().getAddress(),
                        result.getRssi());
            }

            @Override
            public void onScanFailed(int errorCode) {
                callback.onOutcome(OUT_ERROR);
            }
        };
        try {
            scanner.startScan(scanCallback);
            return OUT_OK;
        } catch (SecurityException e) {
            scanCallback = null;
            return OUT_PERMISSION_DENIED;
        }
    }

    void stopBluetoothScan() {
        if (scanCallback == null) {
            return;
        }
        BluetoothManager manager = (BluetoothManager)
                activity.getSystemService(
                        Context.BLUETOOTH_SERVICE);
        BluetoothAdapter adapter = manager == null
                ? null : manager.getAdapter();
        if (adapter != null
                && adapter.getBluetoothLeScanner() != null) {
            try {
                adapter.getBluetoothLeScanner()
                        .stopScan(scanCallback);
            } catch (SecurityException ignored) {
                // Permission revoked mid-scan; nothing to stop.
            }
        }
        scanCallback = null;
    }

    // ---- NFC reader mode ----

    interface NfcCallback {
        void onTag(String[] techList);

        void onOutcome(int outcome);
    }

    int startNfcReader(NfcCallback callback) {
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
        adapter.enableReaderMode(activity,
                (Tag tag) -> callback.onTag(tag.getTechList()),
                flags, null);
        return OUT_OK;
    }

    void stopNfcReader() {
        NfcAdapter adapter =
                NfcAdapter.getDefaultAdapter(activity);
        if (adapter != null) {
            adapter.disableReaderMode(activity);
        }
    }

    /** Release every session (lifecycle DESTROY). */
    void stopAll() {
        stopCamera();
        stopLocation();
        stopAudio();
        cancelBiometric();
        stopBluetoothScan();
        stopNfcReader();
    }

    /** Kinds with a live session, for diagnostics. */
    List<String> activeKinds() {
        java.util.ArrayList<String> kinds =
                new java.util.ArrayList<>();
        if (camera != null) {
            kinds.add("camera");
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
        return kinds;
    }
}
