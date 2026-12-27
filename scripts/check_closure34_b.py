#!/usr/bin/env python3
"""Closure batch 34 track B: yev.device / yev.media (20.14).

Ibrahim explicitly confirmed the device/media track.
Verifies: the unified 17-interface catalog + permission
broker + lifecycle forcing in std/device_adapters.yev, the
AudioRecorder state machine, picker/clipboard/notification
decisions, GIF decode/encode in std/media.yev against PIL
as independent oracle (both directions, interlaced,
transparency, animation info, malformed inputs), and the
Android adapter surface compiling against android.jar.
Hardware proof remains the deferred device stage.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure34-b"
CHECKS = 0
FAILURES = []


def check(label, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def run(cmd, timeout=300):
    env = dict(os.environ)
    env.setdefault("TMPDIR", str(ROOT / "target" / "check-tmp"))
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, cwd=ROOT, env=env)


def main():
    TMP.mkdir(parents=True, exist_ok=True)
    check("yevc binary exists", YEVC.exists(), str(YEVC))

    # ---- GIF fixtures from PIL (independent oracle) ----
    from PIL import Image
    # Many-colour image forces LZW code-size growth.
    img = Image.new("RGB", (64, 48))
    px = img.load()
    for y in range(48):
        for x in range(64):
            px[x, y] = ((x * 4) % 256, (y * 5) % 256,
                        ((x + y) * 3) % 256)
    img.save(TMP / "pil.gif")
    img.save(TMP / "pil_interlaced.gif", interlace=True)
    # Transparent + animated.
    f1 = Image.new("RGBA", (8, 8), (255, 0, 0, 255))
    f2 = Image.new("RGBA", (8, 8), (0, 0, 255, 0))
    f1.save(TMP / "pil_anim.gif", save_all=True,
            append_images=[f2], duration=120, loop=3,
            transparency=0)
    # Expected first-frame pixels of pil.gif via PIL decode.
    dec = Image.open(TMP / "pil.gif").convert("RGB")
    expected = [dec.getpixel((x, y))
                for y in range(48) for x in range(64)]
    exp_sum = sum((r << 16) | (g << 8) | b
                  for r, g, b in expected)
    dec_i = Image.open(TMP / "pil_interlaced.gif") \
        .convert("RGB")
    exp_i = sum((r << 16) | (g << 8) | b
                for y in range(48) for x in range(64)
                for r, g, b in [dec_i.getpixel((x, y))])

    probe = TMP / "probe.yev"
    probe.write_text(f'''
import "{ROOT}/std/device_adapters.yev";
import "{ROOT}/std/media.yev";

fn canvas_sum(c: &GfxCanvas) -> Int {{
    var s = 0;
    var y = 0;
    while y < c.height() {{
        var x = 0;
        while x < c.width() {{
            s = s + c.get_pixel(x, y);
            x = x + 1;
        }}
        y = y + 1;
    }}
    return s;
}}

fn main() -> Int {{
    // Catalog completeness: 17 named interfaces.
    var named = 0;
    var k = 1;
    while k <= DM34_INTERFACE_COUNT {{
        if dm34_interface_name(k).len() > 0 {{
            named = named + 1;
        }}
        k = k + 1;
    }}
    println(named);
    println(dm34_interface_name(DM34_AUDIO_RECORDER));
    println(dm34_permission(DM34_CAMERA_CAPTURE));
    println(dm34_permission_for_sdk(DM34_NOTIFICATIONS, 32).len());
    println(dm34_permission_for_sdk(DM34_NOTIFICATIONS, 33));
    println(dm34_background_fgs_type(DM34_AUDIO_PLAYER));
    println(dm34_sensitive(DM34_LOCATION));
    println(dm34_sensitive(DM34_IMAGE_DECODE));
    // Broker: ready / rationale / request / settings /
    // no-hardware-never-prompts / background capture /
    // undeclared / limited.
    println(dm34_decide(DM34_CAMERA_CAPTURE, 34, true, true,
        ADP_PERM_GRANTED, true, false, true, true).action);
    println(dm34_decide(DM34_CAMERA_CAPTURE, 34, true, true,
        ADP_PERM_UNKNOWN, true, false, true, false).action);
    println(dm34_decide(DM34_CAMERA_CAPTURE, 34, true, true,
        ADP_PERM_UNKNOWN, true, false, true, true).action);
    println(dm34_decide(DM34_CAMERA_CAPTURE, 34, true, true,
        ADP_PERM_DENIED_FOREVER, true, false, true,
        true).action);
    println(dm34_decide(DM34_CAMERA_CAPTURE, 34, false, true,
        ADP_PERM_UNKNOWN, true, false, true, true).outcome);
    println(dm34_decide(DM34_CAMERA_CAPTURE, 34, true, true,
        ADP_PERM_GRANTED, false, false, true, true).outcome);
    println(dm34_decide(DM34_CAMERA_CAPTURE, 34, true, true,
        ADP_PERM_GRANTED, false, true, true, true).outcome);
    println(dm34_decide(DM34_CAMERA_CAPTURE, 34, true, true,
        ADP_PERM_UNKNOWN, true, false, false, true).outcome);
    println(dm34_decide(DM34_LOCATION, 34, true, true,
        ADP_PERM_LIMITED, true, false, true, true).action);
    println(dm34_decide(DM34_IMAGE_DECODE, 34, true, true,
        ADP_PERM_UNKNOWN, false, false, false, false).outcome);
    println(dm34_decide(99, 34, true, true, ADP_PERM_GRANTED,
        true, false, true, true).outcome);
    // Lifecycle forcing.
    println(dm34_lifecycle_action(DM34_AUDIO_PLAYER,
        DM34_LIFE_BACKGROUND, false));
    println(dm34_lifecycle_action(DM34_AUDIO_PLAYER,
        DM34_LIFE_BACKGROUND, true));
    println(dm34_lifecycle_action(DM34_CAMERA_CAPTURE,
        DM34_LIFE_BACKGROUND, false));
    println(dm34_lifecycle_action(DM34_SENSORS,
        DM34_LIFE_PERMISSION_REVOKED, false));
    println(dm34_lifecycle_action(DM34_VIDEO_PLAYER,
        DM34_LIFE_LOW_MEMORY, false));
    // Manifest least privilege + over-declaration.
    var kinds: List<Int> = [DM34_VIDEO_ENCODER,
        DM34_AUDIO_PLAYER, DM34_NOTIFICATIONS];
    let perms = dm34_manifest_permissions(&kinds, 34);
    println(perms.len());
    var declared: List<String> = [
        "android.permission.CAMERA",
        "android.permission.RECORD_AUDIO",
        "android.permission.POST_NOTIFICATIONS",
        "android.permission.INTERNET"];
    println(dm34_overdeclared_count(&declared, &kinds, 34));
    // Recorder machine.
    var rec = dm34_recorder_new(44100, 1, 5000, 0);
    println(dm34_recorder_start(&mut rec, 1000));
    println(dm34_recorder_tick(&mut rec, 2000, 40000));
    println(rec.peak);
    println(dm34_recorder_pause(&mut rec, 3000));
    println(dm34_recorder_elapsed_ms(&rec, 9000));
    println(dm34_recorder_resume(&mut rec, 10000));
    println(dm34_recorder_tick(&mut rec, 13500, 100));
    println(rec.auto_stopped);
    println(rec.state);
    println(dm34_recorder_start(&mut rec, 20000));
    println(rec.rejected);
    var rec2 = dm34_recorder_new(8000, 2, 0, 32000);
    dm34_recorder_start(&mut rec2, 0);
    println(dm34_recorder_bytes(&rec2, 1000));
    println(dm34_recorder_tick(&mut rec2, 1000, 10));
    println(rec2.auto_stopped);
    var rec3 = dm34_recorder_new(44100, 1, 0, 0);
    dm34_recorder_start(&mut rec3, 0);
    println(dm34_recorder_cancel(&mut rec3));
    println(rec3.state);
    // Picker / clipboard / notifications / formats.
    println(dm34_picker_strategy(34, false, false));
    println(dm34_picker_strategy(30, false, false));
    println(dm34_picker_strategy(34, false, true));
    println(dm34_picker_validate(3, 0, 0, false));
    println(dm34_picker_validate(3, 4, 0, false));
    println(dm34_picker_validate(3, 2, 1, false));
    println(dm34_picker_validate(3, 2, 1, true));
    println(dm34_clipboard_may_read(34, true, false));
    println(dm34_clipboard_may_read(34, true, true));
    println(dm34_clipboard_expired(true, 61000, 0));
    println(dm34_clipboard_expired(false, 999999, 0));
    println(dm34_notification_decide(34, ADP_PERM_UNKNOWN,
        false, false, 1000).action);
    println(dm34_notification_decide(34, ADP_PERM_GRANTED,
        true, false, 1000).action);
    println(dm34_notification_decide(32, ADP_PERM_UNKNOWN,
        false, false, 1000).outcome);
    println(dm34_image_format_supported(&"GIF", true));
    println(dm34_image_format_supported(&"webp", false));
    println(dm34_image_format_supported(&"ppm", true));
    var verdicts: List<Int> = [ADP_CAP_READY,
        ADP_CAP_LIMITED_READY, ADP_CAP_NEEDS_PERMISSION,
        ADP_CAP_NO_HARDWARE];
    let summary = dm34_capability_summary(&verdicts);
    println(summary.ready + summary.limited * 10
        + summary.needs_permission * 100
        + summary.unavailable * 1000);
    // GIF decode vs PIL.
    match media_gif_load(&"{TMP}/pil.gif") {{
        Some(c) => {{
            println(c.width());
            println(c.height());
            println(canvas_sum(&c));
            println(media_gif_save(&c, &"{TMP}/yev.gif"));
        }},
        None => {{ println(0 - 1); }}
    }};
    match media_gif_load(&"{TMP}/pil_interlaced.gif") {{
        Some(c) => {{ println(canvas_sum(&c)); }},
        None => {{ println(0 - 1); }}
    }};
    match read_file(&"{TMP}/pil_anim.gif") {{
        Ok(data) => {{
            let info = media_gif_info(&data);
            println(info.ok);
            println(info.frames);
            println(info.loop_count);
            println(info.first_delay_ms);
        }},
        Err(e) => {{ println(0 - 1); }}
    }};
    println(media_gif_info(&"not a gif at all......").ok);
    match media_gif_decode(&"GIF89a") {{
        Some(c) => {{ println(false); }},
        None => {{ println(true); }}
    }};
    // Exact-palette round trip.
    var small = gfx_canvas_new(4, 3, gfx_rgb(10, 20, 30));
    small.set_pixel(1, 1, gfx_rgb(200, 100, 50));
    small.set_pixel(3, 2, gfx_rgb(1, 2, 3));
    let encoded = media_gif_encode(&small);
    println(encoded.len() > 0);
    match media_gif_decode(&encoded) {{
        Some(c) => {{
            println(canvas_sum(&c) == canvas_sum(&small));
        }},
        None => {{ println(false); }}
    }};
    return 0;
}}
''')
    out = TMP / "probe"
    built = run([str(YEVC), "build", str(probe), "-o", str(out)])
    check("probe builds", built.returncode == 0,
          built.stderr[:600])
    lines = []
    if built.returncode == 0:
        ran = run([str(out)])
        check("probe runs", ran.returncode == 0,
              ran.stderr[:400])
        lines = ran.stdout.strip().splitlines()
    expected_lines = [
        "17", "AudioRecorder.start/stop",
        "android.permission.CAMERA", "0",
        "android.permission.POST_NOTIFICATIONS",
        "mediaPlayback", "true", "false",
        "0",   # ACT_READY
        "1",   # SHOW_RATIONALE
        "2",   # REQUEST
        "3",   # OPEN_SETTINGS
        "4",   # UNAVAILABLE (no hardware)
        "8",   # NOT_READY (background capture)
        "1",   # OK (FGS camera)
        "5",   # INVALID (undeclared)
        "4",   # USE_LIMITED
        "1",   # OK (decode needs no permission)
        "5",   # INVALID (unknown interface)
        "1",   # PAUSE playback on background
        "0",   # CONTINUE with FGS
        "2",   # STOP camera on background
        "3",   # RELEASE on revoke
        "1",   # PAUSE on low memory
        "3",   # CAMERA+RECORD_AUDIO+POST_NOTIFICATIONS
        "1",   # INTERNET over-declared
        "true", "true", "32767", "true", "2000", "true",
        "false", "true", "3", "false", "1",
        "32000", "false", "true", "true", "4",
        "1", "2", "2", "3", "5", "5", "1",
        "false", "true", "true", "false",
        "2", "4", "1", "true", "false", "false", "1111",
        "64", "48", str(exp_sum), "true", str(exp_i),
        "true", "2", "3", "120", "false", "true",
        "true", "true",
    ]
    check("probe line count", len(lines) == len(expected_lines),
          f"{len(lines)} vs {len(expected_lines)}: {lines}")
    for i, (got, want) in enumerate(
            zip(lines, expected_lines)):
        check(f"probe[{i}] == {want}", got == want, f"got {got}")

    # PIL reads the YEV-encoded GIF identically.
    yev_gif = TMP / "yev.gif"
    if yev_gif.exists():
        back = Image.open(yev_gif).convert("RGB")
        back_sum = sum((r << 16) | (g << 8) | b
                       for y in range(back.height)
                       for x in range(back.width)
                       for r, g, b in [back.getpixel((x, y))])
        check("PIL decodes YEV GIF to same pixels",
              back_sum == exp_sum, f"{back_sum} vs {exp_sum}")
        check("YEV GIF size", back.size == (64, 48))
    else:
        check("YEV GIF written", False)

    # ---- Android adapter compiles ----
    javac = Path.home() / "Android/jdk-17.0.21.1+2/bin/javac"
    sdk_jar = Path.home() / \
        "Android/sdk/platforms/android-34/android.jar"
    if javac.exists() and sdk_jar.exists():
        out_dir = TMP / "javac"
        out_dir.mkdir(exist_ok=True)
        built = run([str(javac), "-cp", str(sdk_jar), "-d",
                     str(out_dir),
                     str(ROOT / "android/java/com/yev/tasks"
                         "/YevHardwareSessions.java"),
                     str(ROOT / "android/java/com/yev/tasks"
                         "/YevSessionPolicy.java")])
        check("Android device/media adapter compiles",
              built.returncode == 0, built.stderr[:600])
        src = (ROOT / "android/java/com/yev/tasks"
               "/YevHardwareSessions.java").read_text()
        for needle in ["playPcm", "openMedia", "seekMedia",
                       "prepareVideoRecording",
                       "startVideoRecording",
                       "mediaPickerIntent", "clipboardWrite",
                       "clipboardRead", "vibrate",
                       "startSensor", "deviceInfo",
                       "startCameraPreview", "startAudio",
                       "startBiometric", "startBluetoothScan",
                       "startNfcReader", "startLocation"]:
            check(f"adapter has {needle}", needle in src)
    else:
        check("Android SDK present for javac check", False)

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
