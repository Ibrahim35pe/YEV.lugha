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
    private AudioRecord audioRecord;
    private LocationListener locationListener;
    private ScanCallback scanCallback;
    private CancellationSignal biometricCancel;
    private AudioTrack audioTrack;
    private MediaPlayer mediaPlayer;
    private MediaRecorder videoRecorder;
    private SensorEventListener sensorListener;
    private int sensorType = -1;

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


    // ---- Audio playback (AudioPlayer, section 20.14) ----

    interface PlaybackCallback {
        void onOutcome(int outcome);
    }

    /** Play PCM16 mono samples through AudioTrack. */
    int playPcm(short[] samples, int sampleRateHz,
                PlaybackCallback callback) {
        if (samples == null || samples.length == 0
                || sampleRateHz < 8000
                || sampleRateHz > 192000) {
            return OUT_ERROR;
        }
        stopPlayback();
        int minBuffer = AudioTrack.getMinBufferSize(
                sampleRateHz, AudioFormat.CHANNEL_OUT_MONO,
                AudioFormat.ENCODING_PCM_16BIT);
        if (minBuffer <= 0) {
            return OUT_UNAVAILABLE;
        }
        try {
            audioTrack = new AudioTrack.Builder()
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
        } catch (IllegalArgumentException
                | UnsupportedOperationException e) {
            audioTrack = null;
            return OUT_ERROR;
        }
        if (audioTrack.getState()
                != AudioTrack.STATE_INITIALIZED) {
            audioTrack.release();
            audioTrack = null;
            return OUT_ERROR;
        }
        audioTrack.write(samples, 0, samples.length);
        audioTrack.setNotificationMarkerPosition(
                samples.length);
        audioTrack.setPlaybackPositionUpdateListener(
                new AudioTrack
                        .OnPlaybackPositionUpdateListener() {
                    @Override
                    public void onMarkerReached(
                            AudioTrack track) {
                        callback.onOutcome(OUT_OK);
                    }

                    @Override
                    public void onPeriodicNotification(
                            AudioTrack track) {
                    }
                }, mainHandler);
        audioTrack.play();
        return OUT_OK;
    }

    void pausePlayback() {
        if (audioTrack != null) {
            audioTrack.pause();
        }
        if (mediaPlayer != null) {
            try {
                mediaPlayer.pause();
            } catch (IllegalStateException ignored) {
            }
        }
    }

    void resumePlayback() {
        if (audioTrack != null) {
            audioTrack.play();
        }
        if (mediaPlayer != null) {
            try {
                mediaPlayer.start();
            } catch (IllegalStateException ignored) {
            }
        }
    }

    void stopPlayback() {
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
    }

    // ---- File playback (VideoPlayer/AudioPlayer) ----

    int openMedia(Uri uri, Surface surface,
                  PlaybackCallback callback) {
        if (uri == null) {
            return OUT_ERROR;
        }
        stopPlayback();
        mediaPlayer = new MediaPlayer();
        try {
            mediaPlayer.setDataSource(activity, uri);
            if (surface != null) {
                mediaPlayer.setSurface(surface);
            }
            mediaPlayer.setAudioAttributes(
                    new AudioAttributes.Builder()
                            .setUsage(AudioAttributes
                                    .USAGE_MEDIA)
                            .setContentType(AudioAttributes
                                    .CONTENT_TYPE_MOVIE)
                            .build());
            mediaPlayer.setOnPreparedListener(mp -> {
                mp.start();
                callback.onOutcome(OUT_OK);
            });
            mediaPlayer.setOnCompletionListener(
                    mp -> callback.onOutcome(OUT_OK));
            mediaPlayer.setOnErrorListener((mp, what, extra) -> {
                callback.onOutcome(OUT_ERROR);
                return true;
            });
            mediaPlayer.prepareAsync();
            return OUT_OK;
        } catch (java.io.IOException
                | IllegalArgumentException
                | SecurityException e) {
            stopPlayback();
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
        if (!granted(Manifest.permission.CAMERA)
                || !granted(Manifest.permission
                        .RECORD_AUDIO)) {
            return OUT_PERMISSION_DENIED;
        }
        if (videoRecorder != null) {
            return OUT_BUSY;
        }
        if (outputPath == null
                || width <= 0 || height <= 0) {
            return OUT_ERROR;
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
                | IllegalStateException e) {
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
        return videoRecorder == null ? null
                : videoRecorder.getSurface();
    }

    int stopVideoRecording() {
        if (videoRecorder == null) {
            return OUT_OK;
        }
        int outcome = OUT_OK;
        try {
            videoRecorder.stop();
        } catch (IllegalStateException e) {
            // Too-short recording: file is invalid, named.
            outcome = OUT_ERROR;
        }
        videoRecorder.release();
        videoRecorder = null;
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
                intent.putExtra(
                        MediaStore.EXTRA_PICK_IMAGES_MAX,
                        Math.min(maxItems, cap));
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
        ClipData clip = ClipData.newPlainText(label, text);
        if (sensitive && Build.VERSION.SDK_INT >= 33) {
            android.os.PersistableBundle extras =
                    new android.os.PersistableBundle();
            extras.putBoolean(
                    "android.content.extra.IS_SENSITIVE",
                    true);
            clip.getDescription().setExtras(extras);
        }
        manager.setPrimaryClip(clip);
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
        ClipData clip = manager.getPrimaryClip();
        if (clip == null || clip.getItemCount() == 0) {
            return null;
        }
        CharSequence text = clip.getItemAt(0)
                .coerceToText(activity);
        return text == null ? null : text.toString();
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
        if (amplitudes != null
                && amplitudes.length == patternMs.length
                && vibrator.hasAmplitudeControl()) {
            vibrator.vibrate(VibrationEffect.createWaveform(
                    patternMs, amplitudes, -1));
        } else {
            vibrator.vibrate(VibrationEffect.createWaveform(
                    patternMs, -1));
        }
        return OUT_OK;
    }

    void cancelVibration() {
        Vibrator vibrator = (Vibrator) activity
                .getSystemService(Context.VIBRATOR_SERVICE);
        if (vibrator != null) {
            vibrator.cancel();
        }
    }

    interface SensorCallback {
        void onSample(float[] values, long timestampNs);

        void onOutcome(int outcome);
    }

    int startSensor(int type, int delayUs,
                    SensorCallback callback) {
        SensorManager manager = (SensorManager) activity
                .getSystemService(Context.SENSOR_SERVICE);
        if (manager == null) {
            return OUT_UNAVAILABLE;
        }
        Sensor sensor = manager.getDefaultSensor(type);
        if (sensor == null) {
            return OUT_UNAVAILABLE;
        }
        stopSensor();
        sensorType = type;
        sensorListener = new SensorEventListener() {
            @Override
            public void onSensorChanged(SensorEvent event) {
                callback.onSample(event.values.clone(),
                        event.timestamp);
            }

            @Override
            public void onAccuracyChanged(Sensor s,
                                          int accuracy) {
            }
        };
        boolean ok = manager.registerListener(sensorListener,
                sensor, delayUs, mainHandler);
        if (!ok) {
            sensorListener = null;
            sensorType = -1;
            return OUT_ERROR;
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
        if (audioTrack != null || mediaPlayer != null) {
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
