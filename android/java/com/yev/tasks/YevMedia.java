package com.yev.tasks;

import android.app.Activity;
import android.content.res.AssetFileDescriptor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Matrix;
import android.graphics.SurfaceTexture;
import android.media.AudioAttributes;
import android.media.MediaPlayer;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.view.Surface;
import android.view.TextureView;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.ImageView;

import java.io.File;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.HashMap;
import java.util.Map;

/**
 * Embedded-media overlay for std/media_player.yev.
 *
 * The YEV developer writes media_video/media_audio/
 * media_image and controls them from YEV; this shim is
 * only the platform surface every language needs: a
 * TextureView/ImageView placed over the native canvas at
 * the developer's rect, decoded by the phone's own codec
 * (MediaPlayer/MediaCodec) — the same arrangement as
 * Flutter's video_player over ExoPlayer/AVPlayer.
 * Commands arrive tab-separated from the bridge; state,
 * position and duration flow back through
 * YevActivity.nativeMediaEvent.
 */
final class YevMedia {
    static final int KIND_VIDEO = 1;
    static final int KIND_AUDIO = 2;
    static final int KIND_IMAGE = 3;
    static final int STATE_IDLE = 0;
    static final int STATE_LOADING = 1;
    static final int STATE_READY = 2;
    static final int STATE_PLAYING = 3;
    static final int STATE_PAUSED = 4;
    static final int STATE_ENDED = 5;
    static final int STATE_ERROR = 6;

    private final YevActivity activity;
    private final FrameLayout root;
    private final Handler handler =
            new Handler(Looper.getMainLooper());
    private final Map<Integer, Holder> holders =
            new HashMap<Integer, Holder>();

    private static final class Holder {
        int id;
        int kind;
        String source = "";
        int x = 16, y = 100, w = 328, h = 205;
        int volume = 800;
        boolean loop;
        boolean fullscreen;
        boolean wantPlay;
        boolean prepared;
        int pendingSeek = -1;
        int state = STATE_IDLE;
        TextureView texture;
        ImageView image;
        MediaPlayer player;
        Surface surface;
        Runnable ticker;
    }

    YevMedia(YevActivity activity) {
        this.activity = activity;
        root = new FrameLayout(activity);
        root.setLayoutParams(new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT));
        // Overlay must not steal touches from YEV controls
        // drawn around it; the app handles taps itself.
        root.setClickable(false);
        root.setFocusable(false);
        activity.addContentView(root,
                new FrameLayout.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT,
                        ViewGroup.LayoutParams.MATCH_PARENT));
        root.addOnLayoutChangeListener(
                new View.OnLayoutChangeListener() {
                    @Override
                    public void onLayoutChange(
                            View v, int l, int t, int r,
                            int b, int ol, int ot,
                            int or, int ob) {
                        for (Holder h : holders.values()) {
                            layout(h);
                        }
                    }
                });
    }

    void command(final String text) {
        if (text == null || text.length() == 0) {
            return;
        }
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                for (String line : text.split("\n")) {
                    if (line.length() > 0) {
                        apply(line);
                    }
                }
            }
        });
    }

    private void apply(String line) {
        String[] p = line.split("\t", 10);
        if (p.length < 10) {
            return;
        }
        try {
            int id = Integer.parseInt(p[0]);
            int kind = Integer.parseInt(p[1]);
            String action = p[2];
            int arg = Integer.parseInt(p[3]);
            Holder h = holders.get(id);
            if (h == null) {
                h = new Holder();
                h.id = id;
                holders.put(id, h);
            }
            h.kind = kind;
            h.x = Integer.parseInt(p[4]);
            h.y = Integer.parseInt(p[5]);
            h.w = Integer.parseInt(p[6]);
            h.h = Integer.parseInt(p[7]);
            h.volume = Integer.parseInt(p[8]);
            h.source = p[9];
            if ("open".equals(action)) {
                open(h);
            } else if ("play".equals(action)) {
                h.wantPlay = true;
                if (h.player == null
                        && h.kind != KIND_IMAGE) {
                    open(h);
                } else if (h.prepared
                        && h.player != null) {
                    h.player.start();
                    setState(h, STATE_PLAYING);
                }
            } else if ("pause".equals(action)) {
                h.wantPlay = false;
                if (h.player != null && h.prepared) {
                    h.player.pause();
                }
                setState(h, STATE_PAUSED);
            } else if ("seek".equals(action)) {
                if (h.player != null && h.prepared) {
                    h.player.seekTo(arg);
                } else {
                    h.pendingSeek = arg;
                }
                emit(h);
            } else if ("volume".equals(action)) {
                h.volume = arg;
                applyVolume(h);
            } else if ("speed".equals(action)) {
                if (h.player != null && h.prepared) {
                    try {
                        h.player.setPlaybackParams(
                                h.player.getPlaybackParams()
                                        .setSpeed(arg / 1000f));
                    } catch (Throwable ignored) {
                    }
                }
            } else if ("loop".equals(action)) {
                h.loop = arg != 0;
                if (h.player != null) {
                    h.player.setLooping(h.loop);
                }
            } else if ("fullscreen".equals(action)) {
                h.fullscreen = arg != 0;
                layout(h);
                setSystemBars(!h.fullscreen);
            } else if ("close".equals(action)) {
                close(h);
                holders.remove(id);
            }
        } catch (Throwable ignored) {
            // A malformed command must never crash the app.
        }
    }

    private void open(final Holder h) {
        closePlayer(h);
        h.prepared = false;
        setState(h, STATE_LOADING);
        if (h.kind == KIND_IMAGE) {
            ensureImageView(h);
            layout(h);
            loadImage(h);
            return;
        }
        if (h.kind == KIND_VIDEO) {
            ensureTextureView(h);
            layout(h);
        }
        final MediaPlayer player = new MediaPlayer();
        h.player = player;
        try {
            player.setAudioAttributes(
                    new AudioAttributes.Builder()
                            .setUsage(AudioAttributes
                                    .USAGE_MEDIA)
                            .setContentType(AudioAttributes
                                    .CONTENT_TYPE_MOVIE)
                            .build());
            setDataSource(h, player);
            player.setLooping(h.loop);
            applyVolume(h);
            if (h.surface != null) {
                player.setSurface(h.surface);
            }
            player.setOnPreparedListener(
                    new MediaPlayer.OnPreparedListener() {
                        @Override
                        public void onPrepared(
                                MediaPlayer mp) {
                            if (h.player != mp) {
                                return;
                            }
                            h.prepared = true;
                            if (h.pendingSeek >= 0) {
                                mp.seekTo(h.pendingSeek);
                                h.pendingSeek = -1;
                            }
                            fitVideo(h);
                            if (h.wantPlay) {
                                mp.start();
                                setState(h, STATE_PLAYING);
                            } else {
                                setState(h, STATE_READY);
                            }
                            startTicker(h);
                        }
                    });
            player.setOnCompletionListener(
                    new MediaPlayer.OnCompletionListener() {
                        @Override
                        public void onCompletion(
                                MediaPlayer mp) {
                            if (h.player == mp && !h.loop) {
                                h.wantPlay = false;
                                setState(h, STATE_ENDED);
                            }
                        }
                    });
            player.setOnErrorListener(
                    new MediaPlayer.OnErrorListener() {
                        @Override
                        public boolean onError(
                                MediaPlayer mp, int what,
                                int extra) {
                            if (h.player == mp) {
                                setState(h, STATE_ERROR);
                            }
                            return true;
                        }
                    });
            player.prepareAsync();
        } catch (Throwable e) {
            setState(h, STATE_ERROR);
        }
    }

    private void setDataSource(Holder h, MediaPlayer player)
            throws Exception {
        String src = h.source;
        if (src.startsWith("asset:")) {
            AssetFileDescriptor fd = activity.getAssets()
                    .openFd(src.substring(6));
            player.setDataSource(fd.getFileDescriptor(),
                    fd.getStartOffset(), fd.getLength());
            fd.close();
        } else if (src.startsWith("content://")) {
            player.setDataSource(activity, Uri.parse(src));
        } else {
            // http(s) URL or absolute file path: the
            // platform player handles both, with range
            // requests and buffering for streams.
            player.setDataSource(src);
        }
    }

    private void ensureTextureView(final Holder h) {
        if (h.texture != null) {
            return;
        }
        TextureView view = new TextureView(activity);
        view.setClickable(false);
        view.setFocusable(false);
        view.setSurfaceTextureListener(
                new TextureView.SurfaceTextureListener() {
                    @Override
                    public void onSurfaceTextureAvailable(
                            SurfaceTexture st, int w,
                            int height) {
                        h.surface = new Surface(st);
                        if (h.player != null) {
                            h.player.setSurface(h.surface);
                        }
                    }

                    @Override
                    public void onSurfaceTextureSizeChanged(
                            SurfaceTexture st, int w,
                            int height) {
                        fitVideo(h);
                    }

                    @Override
                    public boolean onSurfaceTextureDestroyed(
                            SurfaceTexture st) {
                        if (h.player != null) {
                            h.player.setSurface(null);
                        }
                        if (h.surface != null) {
                            h.surface.release();
                            h.surface = null;
                        }
                        return true;
                    }

                    @Override
                    public void onSurfaceTextureUpdated(
                            SurfaceTexture st) {
                    }
                });
        h.texture = view;
        root.addView(view);
    }

    private void ensureImageView(Holder h) {
        if (h.image != null) {
            return;
        }
        ImageView view = new ImageView(activity);
        view.setScaleType(ImageView.ScaleType.CENTER_CROP);
        view.setClickable(false);
        view.setFocusable(false);
        h.image = view;
        root.addView(view);
    }

    private void loadImage(final Holder h) {
        final String src = h.source;
        new Thread(new Runnable() {
            @Override
            public void run() {
                Bitmap bitmap = null;
                try {
                    InputStream in;
                    if (src.startsWith("http://")
                            || src.startsWith("https://")) {
                        HttpURLConnection conn =
                                (HttpURLConnection)
                                        new URL(src)
                                                .openConnection();
                        conn.setConnectTimeout(10000);
                        conn.setReadTimeout(15000);
                        in = conn.getInputStream();
                    } else if (src.startsWith("asset:")) {
                        in = activity.getAssets()
                                .open(src.substring(6));
                    } else if (src.startsWith(
                            "content://")) {
                        in = activity.getContentResolver()
                                .openInputStream(
                                        Uri.parse(src));
                    } else {
                        in = new java.io.FileInputStream(
                                new File(src));
                    }
                    bitmap = BitmapFactory.decodeStream(in);
                    in.close();
                } catch (Throwable ignored) {
                    bitmap = null;
                }
                final Bitmap shown = bitmap;
                activity.runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        if (shown != null
                                && h.image != null) {
                            h.image.setImageBitmap(shown);
                            setState(h, STATE_READY);
                        } else {
                            setState(h, STATE_ERROR);
                        }
                    }
                });
            }
        }).start();
    }

    private void layout(Holder h) {
        View view = h.kind == KIND_IMAGE
                ? (View) h.image : (View) h.texture;
        if (view == null) {
            return;
        }
        int rootW = root.getWidth();
        int rootH = root.getHeight();
        if (rootW <= 0 || rootH <= 0) {
            return;
        }
        FrameLayout.LayoutParams params;
        if (h.fullscreen) {
            params = new FrameLayout.LayoutParams(
                    rootW, rootH);
            params.leftMargin = 0;
            params.topMargin = 0;
        } else {
            // Design space is 360x640, like every YEV
            // Studio screen; scale to the real window.
            int w = h.w * rootW / 360;
            int height = h.h * rootH / 640;
            params = new FrameLayout.LayoutParams(w, height);
            params.leftMargin = h.x * rootW / 360;
            params.topMargin = h.y * rootH / 640;
        }
        view.setLayoutParams(params);
        fitVideo(h);
    }

    // Center-crop the video into its rect, like a
    // VideoView with scaleType centerCrop.
    private void fitVideo(Holder h) {
        if (h.texture == null || h.player == null
                || !h.prepared) {
            return;
        }
        int vw = h.player.getVideoWidth();
        int vh = h.player.getVideoHeight();
        int w = h.texture.getWidth();
        int height = h.texture.getHeight();
        if (vw <= 0 || vh <= 0 || w <= 0 || height <= 0) {
            return;
        }
        float scale = Math.max((float) w / vw,
                (float) height / vh);
        Matrix matrix = new Matrix();
        matrix.setScale(scale * vw / w,
                scale * vh / height, w / 2f, height / 2f);
        h.texture.setTransform(matrix);
    }

    private void applyVolume(Holder h) {
        if (h.player != null) {
            float v = Math.max(0, Math.min(1000, h.volume))
                    / 1000f;
            try {
                h.player.setVolume(v, v);
            } catch (Throwable ignored) {
            }
        }
    }

    private void setSystemBars(boolean visible) {
        try {
            View decor = activity.getWindow()
                    .getDecorView();
            if (visible) {
                decor.setSystemUiVisibility(
                        View.SYSTEM_UI_FLAG_VISIBLE);
            } else {
                decor.setSystemUiVisibility(
                        View.SYSTEM_UI_FLAG_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
            }
        } catch (Throwable ignored) {
        }
    }

    private void startTicker(final Holder h) {
        stopTicker(h);
        h.ticker = new Runnable() {
            @Override
            public void run() {
                if (h.player == null) {
                    return;
                }
                emit(h);
                handler.postDelayed(this, 250);
            }
        };
        handler.postDelayed(h.ticker, 250);
    }

    private void stopTicker(Holder h) {
        if (h.ticker != null) {
            handler.removeCallbacks(h.ticker);
            h.ticker = null;
        }
    }

    private void setState(Holder h, int state) {
        h.state = state;
        emit(h);
    }

    private void emit(Holder h) {
        int position = 0;
        int duration = 0;
        if (h.player != null && h.prepared) {
            try {
                position = h.player.getCurrentPosition();
                duration = h.player.getDuration();
            } catch (Throwable ignored) {
            }
        }
        activity.nativeMediaEvent(h.id, h.state,
                position, duration);
    }

    private void closePlayer(Holder h) {
        stopTicker(h);
        if (h.player != null) {
            try {
                h.player.release();
            } catch (Throwable ignored) {
            }
            h.player = null;
        }
        h.prepared = false;
    }

    private void close(Holder h) {
        closePlayer(h);
        if (h.texture != null) {
            root.removeView(h.texture);
            h.texture = null;
        }
        if (h.image != null) {
            root.removeView(h.image);
            h.image = null;
        }
        if (h.fullscreen) {
            setSystemBars(true);
            h.fullscreen = false;
        }
        h.state = STATE_IDLE;
        emit(h);
    }

    void onPause() {
        for (Holder h : holders.values()) {
            if (h.player != null && h.prepared
                    && h.state == STATE_PLAYING) {
                h.player.pause();
                setState(h, STATE_PAUSED);
            }
        }
    }

    void releaseAll() {
        for (Holder h : holders.values()) {
            closePlayer(h);
        }
        holders.clear();
    }
}
