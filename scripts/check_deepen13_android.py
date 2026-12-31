#!/usr/bin/env python3
"""Deepen wave 13 Android check: hardware-session layer.

Verifies, without a device (none is available here, and none
is claimed):
  1. YEV hardware-session unit (std/hardware_sessions.yev on
     std/device_adapters.yev) on the host: camera capture,
     location updates, audio record/playback, biometric
     prompt, bluetooth and NFC session decisions, permission
     flows/sequencing per SDK, lifecycle interruption and
     recovery, stale-callback generations, resource
     arbitration, error taxonomy, manifest planning -- plus
     an outside-developer trial flow;
  2. YEV app logic through the adapter entry points,
     including wave-13 bluetooth/NFC fact recording;
  3. pure C mirror on the host (same codes), -Werror clean;
  4. pure-Java policy mirror on the JVM (host test);
  5. C bridge compiles warning-free for both ABIs;
  6. signed APK + AAB built twice are reproducible;
  7. manifest permission audit: exact least-privilege set
     (POST_NOTIFICATIONS + VIBRATE), no INTERNET and none of
     CAMERA / ACCESS_*_LOCATION / RECORD_AUDIO /
     USE_BIOMETRIC / BLUETOOTH* / NFC (the app opts into no
     session), optional bluetooth/NFC features present;
  8. native libraries: adapter-facts export, system-only
     imports, no hot-reload symbol/string in release; dex
     contains the session-policy mirror.
On-device behaviour (real camera/GPS/mic/prompt/radio/tag
sessions) is NOT verified here: no device/emulator exists
in this environment.
"""
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = ROOT / "target" / "debug" / "yevc"
ANDROID = Path(os.environ.get("ANDROID_HOME",
                              Path.home() / "Android" / "sdk"))
BUILD_TOOLS = ANDROID / "build-tools" / "34.0.0"
NDK_BIN = (ANDROID / "ndk" / "26.3.11579264" / "toolchains" /
           "llvm" / "prebuilt" / "linux-x86_64" / "bin")
JDK = Path.home() / "Android" / "jdk-17.0.21.1+2"

passed = 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"[ok] {name}")
    else:
        print(f"[FAIL] {name} {detail}")
        sys.exit(1)


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-3000:])
        print(r.stderr[-3000:])
        sys.exit(1)
    return r.stdout + r.stderr


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


YEV_PROGRAM = r'''
import "std/hardware_sessions.yev";

struct Counter { passed: Int, failed: Int }
fn check(c: &mut Counter, cond: Bool, name: &String) -> Unit {
    if cond {
        c.passed = c.passed + 1;
    } else {
        c.failed = c.failed + 1;
        println("FAIL: " + name);
    }
}
fn check_int(c: &mut Counter, got: Int, want: Int,
             name: &String) -> Unit {
    if got == want {
        c.passed = c.passed + 1;
    } else {
        c.failed = c.failed + 1;
        println("FAIL: " + name + " got=" + to_string(got)
            + " want=" + to_string(want));
    }
}

fn permission_checks(c: &mut Counter) -> Unit {
    check(c, hs_permission(HS_BLUETOOTH, HS_BT_SCAN, 34)
        == "android.permission.BLUETOOTH_SCAN", &"bt scan perm");
    check(c, hs_permission(HS_BLUETOOTH, HS_BT_CONNECT, 34)
        == "android.permission.BLUETOOTH_CONNECT",
        &"bt connect perm");
    check(c, hs_permission(HS_BLUETOOTH, HS_BT_SCAN, 30)
        == "android.permission.BLUETOOTH", &"bt legacy perm");
    check(c, hs_permission(HS_BLUETOOTH, HS_BT_CONNECT, 30)
        == "android.permission.BLUETOOTH_ADMIN",
        &"bt legacy admin perm");
    check(c, hs_permission(HS_NFC, 0, 34)
        == "android.permission.NFC", &"nfc perm");
    check(c, hs_permission_is_runtime(HS_BLUETOOTH, HS_BT_SCAN,
              34)
        && !hs_permission_is_runtime(HS_BLUETOOTH, HS_BT_SCAN,
              30)
        && !hs_permission_is_runtime(HS_NFC, 0, 34)
        && hs_permission_is_runtime(HS_CAMERA, 0, 34),
        &"runtime classification per sdk");
    check(c, !hs_permission_sequence_ok(HS_BLUETOOTH,
              HS_BT_SCAN, 30, ADP_PERM_UNKNOWN, 0)
        && hs_permission_sequence_ok(HS_BLUETOOTH, HS_BT_SCAN,
              30, ADP_PERM_LIMITED, 0),
        &"legacy bt scan needs location");
    check(c, !hs_permission_sequence_ok(HS_CAMERA, 1, 34,
              ADP_PERM_GRANTED, ADP_PERM_DENIED)
        && hs_permission_sequence_ok(HS_CAMERA, 1, 34,
              ADP_PERM_GRANTED, ADP_PERM_GRANTED),
        &"video needs camera and mic");
    check(c, !hs_permission_sequence_ok(HS_LOCATION,
              ADP_LOC_BACKGROUND, 34, ADP_PERM_UNKNOWN,
              ADP_PERM_UNKNOWN)
        && hs_permission_sequence_ok(HS_LOCATION,
              ADP_LOC_BACKGROUND, 34, ADP_PERM_GRANTED,
              ADP_PERM_UNKNOWN),
        &"background location after foreground");
    check_int(c, hs_perm_result_state(true, false, true),
              ADP_PERM_GRANTED, &"perm result granted");
    check_int(c, hs_perm_result_state(false, true, true),
              ADP_PERM_DENIED, &"perm result denied rationale");
    check_int(c, hs_perm_result_state(false, false, true),
              ADP_PERM_DENIED_FOREVER, &"perm result forever");
    check_int(c, hs_perm_result_state(false, false, false),
              ADP_PERM_CANCELLED, &"perm result interrupted");
    check_int(c, hs_capability_from_facts(HS_NFC, 34,
              ADP_FACT_NFC_HW, true), ADP_CAP_READY,
              &"nfc capability from facts");
    check_int(c, hs_capability_from_facts(HS_BLUETOOTH, 34,
              ADP_FACT_BLUETOOTH_HW, true),
              ADP_CAP_NEEDS_PERMISSION, &"bt needs permission");
    check_int(c, hs_capability_from_facts(HS_BLUETOOTH, 34,
              ADP_FACT_BLUETOOTH_HW | ADP_FACT_BT_SCAN_PERM,
              true), ADP_CAP_READY, &"bt ready with grant");
    check_int(c, hs_capability_from_facts(HS_LOCATION, 34,
              ADP_FACT_LOCATION_HW | ADP_FACT_COARSE_PERM, true),
              ADP_CAP_LIMITED_READY, &"coarse location limited");
    check_int(c, hs_capability_from_facts(HS_CAMERA, 34, 0,
              true), ADP_CAP_NO_HARDWARE,
              &"no camera hardware no prompt");
}

fn session_checks(c: &mut Counter) -> Unit {
    var cam = hs_session_new(HS_CAMERA, 0);
    check_int(c, hs_session_event(&mut cam, HS_EV_OPEN,
        ADP_CAP_NEEDS_PERMISSION, 0, 100), 0 - 1,
        &"open without capability rejected");
    check_int(c, cam.state, HS_IDLE,
              &"rejected open changes nothing");
    check_int(c, hs_session_event(&mut cam, HS_EV_OPEN,
        ADP_CAP_READY, 0, 100), HS_OPENING, &"open");
    check_int(c, cam.generation, 1, &"generation increments");
    check_int(c, hs_session_event(&mut cam, HS_EV_OPENED,
        ADP_CAP_READY, 99, 110), 0 - 2,
        &"stale opened callback rejected");
    check_int(c, cam.stale_callbacks, 1, &"stale counted");
    check_int(c, cam.state, HS_OPENING,
              &"stale callback changes nothing");
    check_int(c, hs_session_event(&mut cam, HS_EV_OPENED,
        ADP_CAP_READY, cam.generation, 120), HS_ACTIVE,
        &"opened current generation");
    check_int(c, hs_session_event(&mut cam, HS_EV_START_WORK,
        ADP_CAP_READY, 0, 130), 0 - 1,
        &"work before configure rejected");
    cam.config_ok = true;
    check_int(c, hs_session_event(&mut cam, HS_EV_START_WORK,
        ADP_CAP_READY, 0, 140), HS_ACTIVE, &"capture work");
    check_int(c, hs_interrupt(&mut cam, HS_INT_OTHER_APP, 200),
              HS_INTERRUPTED, &"interrupted by other app");
    check_int(c, hs_session_event(&mut cam, HS_EV_RECOVER,
        ADP_CAP_READY, 0, 300), HS_RECOVERING, &"recovering");
    check_int(c, hs_session_event(&mut cam, HS_EV_RECOVERED,
        ADP_CAP_READY, cam.generation, 400), HS_ACTIVE,
        &"recovered");
    check_int(c, cam.recoveries, 1, &"recovery counted");

    var bio = hs_session_new(HS_BIOMETRIC, 0);
    let _b1 = hs_session_event(&mut bio, HS_EV_OPEN,
                               ADP_CAP_READY, 0, 0);
    let _b2 = hs_session_event(&mut bio, HS_EV_OPENED,
                               ADP_CAP_READY, bio.generation, 1);
    check_int(c, hs_session_event(&mut bio, HS_EV_PAUSE,
        ADP_CAP_READY, 0, 2), 0 - 1, &"prompt cannot pause");
    check_int(c, hs_interrupt(&mut bio, HS_INT_LIFECYCLE, 3),
              HS_ERROR, &"prompt interruption cancels");
    check_int(c, bio.last_outcome, HS_CANCELLED,
              &"prompt interrupted outcome cancelled");

    var scan = hs_session_new(HS_BLUETOOTH, 30000);
    let _s1 = hs_session_event(&mut scan, HS_EV_OPEN,
                               ADP_CAP_READY, 0, 1000);
    let _s2 = hs_session_event(&mut scan, HS_EV_OPENED,
                               ADP_CAP_READY, scan.generation,
                               1100);
    check(c, !hs_check_deadline(&mut scan, 20000),
          &"scan inside window");
    check(c, hs_check_deadline(&mut scan, 31000),
          &"scan deadline fires");
    check_int(c, scan.last_outcome, HS_TIMEOUT,
              &"scan deadline timeout outcome");

    check(c, hs_conflicts(HS_CAMERA, HS_CAMERA)
        && !hs_conflicts(HS_CAMERA, HS_AUDIO_RECORD)
        && !hs_conflicts(HS_LOCATION, HS_LOCATION)
        && hs_conflicts(HS_BIOMETRIC, HS_CAMERA)
        && !hs_conflicts(HS_BLUETOOTH, HS_NFC),
        &"conflict matrix");
    check_int(c, hs_arbitrate(HS_LOCATION, HS_ACTIVE,
        HS_LOCATION, 1, 1), HS_ARB_MERGE, &"location merges");
    check_int(c, hs_arbitrate(HS_CAMERA, HS_ACTIVE, HS_CAMERA,
        1, 2), HS_ARB_PREEMPT, &"higher priority preempts");
    check_int(c, hs_arbitrate(HS_BIOMETRIC, HS_ACTIVE,
        HS_CAMERA, 1, 9), HS_ARB_DENY_BUSY,
        &"prompt never preempted");
    check_int(c, hs_arbitrate(HS_NFC, HS_ACTIVE, HS_NFC, 1, 9),
              HS_ARB_DENY_BUSY, &"tag exchange never preempted");
    check_int(c, hs_backoff_ms(1), 387, &"backoff attempt 1");
    check(c, hs_backoff_ms(99) <= 8250, &"backoff capped");
    check(c, hs_may_recover(HS_CAMERA, HS_INT_OTHER_APP,
              ADP_PERM_GRANTED, true, false, true)
        && !hs_may_recover(HS_CAMERA, HS_INT_PERM_REVOKED,
              ADP_PERM_GRANTED, true, false, true)
        && !hs_may_recover(HS_BIOMETRIC, HS_INT_LIFECYCLE,
              ADP_PERM_GRANTED, true, false, true)
        && !hs_may_recover(HS_NFC, HS_INT_TAG_LOST,
              ADP_PERM_GRANTED, false, false, true),
        &"may-recover gates");
}

fn lifecycle_checks(c: &mut Counter) -> Unit {
    check_int(c, hs_lifecycle_action(HS_CAMERA, HS_LC_PAUSE,
        HS_ACTIVE, false, false), HS_ACT_STOP,
        &"camera stops in background");
    check_int(c, hs_lifecycle_action(HS_AUDIO_RECORD,
        HS_LC_PAUSE, HS_ACTIVE, true, false), HS_ACT_KEEP_FGS,
        &"mic keeps matching fgs");
    check_int(c, hs_lifecycle_action(HS_BIOMETRIC, HS_LC_PAUSE,
        HS_ACTIVE, false, false), HS_ACT_CANCEL,
        &"prompt cancelled in background");
    check_int(c, hs_lifecycle_action(HS_NFC, HS_LC_PAUSE,
        HS_ACTIVE, false, false), HS_ACT_STOP,
        &"nfc stops in background");
    check_int(c, hs_lifecycle_action(HS_LOCATION, HS_LC_STOP,
        HS_ACTIVE, false, false), HS_ACT_PAUSE,
        &"location pauses without bg grant");
    check_int(c, hs_lifecycle_action(HS_LOCATION, HS_LC_STOP,
        HS_ACTIVE, false, true), HS_ACT_CONTINUE,
        &"location continues with bg grant");
    check_int(c, hs_lifecycle_action(HS_AUDIO_PLAYBACK,
        HS_LC_PAUSE, HS_ACTIVE, false, false), HS_ACT_CONTINUE,
        &"playback may continue");
    check_int(c, hs_lifecycle_action(HS_BLUETOOTH,
        HS_LC_DESTROY, HS_ACTIVE, false, false), HS_ACT_STOP,
        &"destroy stops bluetooth");
    check_int(c, hs_lifecycle_action(HS_CAMERA,
        HS_LC_CONFIG_CHANGE, HS_ACTIVE, false, false),
        HS_ACT_RECONFIGURE, &"config change reconfigures camera");
    check_int(c, hs_lifecycle_action(HS_CAMERA, HS_LC_RESUME,
        HS_INTERRUPTED, false, false), HS_ACT_RESTART,
        &"resume restarts interrupted");
    check_int(c, hs_restore_action(HS_CAMERA, true,
        ADP_PERM_GRANTED, true), HS_ACT_USER_ACTION,
        &"restore never auto camera");
    check_int(c, hs_restore_action(HS_AUDIO_RECORD, true,
        ADP_PERM_GRANTED, true), HS_ACT_USER_ACTION,
        &"restore never auto mic");
    check_int(c, hs_restore_action(HS_BIOMETRIC, true,
        ADP_PERM_GRANTED, true), HS_ACT_USER_ACTION,
        &"restore never auto prompt");
    check_int(c, hs_restore_action(HS_NFC, true,
        ADP_PERM_GRANTED, true), HS_ACT_USER_ACTION,
        &"restore never auto nfc");
    check_int(c, hs_restore_action(HS_LOCATION, true,
        ADP_PERM_LIMITED, false), HS_ACT_RESTART,
        &"restore location with grant");
    check_int(c, hs_restore_action(HS_BLUETOOTH, true,
        ADP_PERM_DENIED, false), HS_ACT_USER_ACTION,
        &"restore bluetooth needs grant");
    check_int(c, hs_restore_action(HS_AUDIO_PLAYBACK, true,
        ADP_PERM_GRANTED, false), HS_ACT_USER_ACTION,
        &"restore playback needs focus");
}

fn kind_checks(c: &mut Counter) -> Unit {
    // Camera.
    check_int(c, hs_camera_config_outcome(1920, 1080, 30,
        3840, 2160, 60, HS_CAM_FMT_JPEG, false, false), HS_OK,
        &"camera config ok");
    check_int(c, hs_camera_config_outcome(9999, 1080, 30,
        3840, 2160, 60, HS_CAM_FMT_JPEG, false, false),
        HS_INVALID, &"camera config over max refused");
    check_int(c, hs_camera_config_outcome(1920, 1080, 30,
        3840, 2160, 60, HS_CAM_FMT_JPEG, true, false),
        HS_INVALID, &"flash without hardware refused");
    check(c, hs_camera_zoom_ok(2000, 1000, 4000)
        && !hs_camera_zoom_ok(9000, 1000, 4000), &"zoom range");
    check_int(c, hs_camera_work_transition(HS_CAM_WORK_PREVIEW,
        HS_EV_START_WORK), HS_CAM_WORK_CAPTURING,
        &"preview to capturing");
    check_int(c, hs_camera_work_transition(
        HS_CAM_WORK_PROCESSING, HS_EV_START_WORK), 0 - 1,
        &"capture while processing busy");
    check_int(c, hs_camera_capture_failure(1), HS_CANCELLED,
              &"capture flushed cancelled");
    check_int(c, hs_camera_capture_failure(0), HS_ERROR_OUT,
              &"capture failure error");

    // Location.
    check_int(c, hs_location_config_outcome(1000, 500, 0, 0,
        0, 1, false, false), HS_OK, &"location config ok");
    check_int(c, hs_location_config_outcome(1000, 2000, 0, 0,
        0, 1, false, false), HS_INVALID,
        &"min interval over interval refused");
    check_int(c, hs_location_config_outcome(1000, 500, 0, 0,
        0, 1, true, false), HS_DENIED,
        &"background config needs grant");
    check_int(c, hs_location_fix_decision(100000, 99000, 5,
        50, 2, false, false, 90000, 1000, 5000, 1000),
        HS_FIX_ACCEPT, &"fix accepted");
    check_int(c, hs_location_fix_decision(100000, 99000, 5,
        50, 0, false, false, 90000, 1000, 5000, 1000),
        HS_FIX_NO_PRECISION, &"fix no precision");
    check_int(c, hs_location_fix_decision(100000, 99000, 5,
        50, 2, true, false, 90000, 1000, 5000, 1000),
        HS_FIX_MOCK, &"mock fix rejected");
    check_int(c, hs_location_fix_decision(100000, 60000, 5,
        50, 2, false, false, 0, 1000, 5000, 1000),
        HS_FIX_STALE, &"stale fix rejected");
    check_int(c, hs_location_fix_decision(100000, 99000, 500,
        50, 2, false, false, 90000, 1000, 5000, 1000),
        HS_FIX_INACCURATE, &"inaccurate fix rejected");
    check_int(c, hs_location_fix_decision(100000, 90500, 5,
        50, 2, false, false, 90000, 1000, 5000, 1000),
        HS_FIX_THROTTLED, &"throttled fix");
    check_int(c, hs_location_provider_status(2), HS_OK,
              &"provider available");
    check_int(c, hs_location_provider_status(0), HS_UNAVAILABLE,
              &"provider out of service");
    check_int(c, hs_location_provider_status(99), HS_ERROR_OUT,
              &"provider unknown error");

    // Audio record / playback.
    check_int(c, hs_audio_config_outcome(44100, 2, 16, 4096,
        2048), HS_OK, &"audio config ok");
    check_int(c, hs_audio_config_outcome(12345, 2, 16, 4096,
        2048), HS_INVALID, &"audio rate refused");
    check_int(c, hs_audio_config_outcome(44100, 2, 16, 1024,
        2048), HS_INVALID, &"audio buffer too small");
    check_int(c, hs_audio_bytes(48000, 1, 16, 1000), 96000,
              &"audio bytes per second");
    check(c, hs_recording_cap_reached(1000, 1000, 0, 0)
        && !hs_recording_cap_reached(999, 1000, 0, 0),
        &"recording cap");
    check_int(c, hs_playback_focus_action(HS_FOCUS_LOSS_DUCK,
        true, true), HS_PLAY_DUCK, &"focus duck");
    check_int(c, hs_playback_focus_action(HS_FOCUS_LOSS,
        true, true), HS_PLAY_STOP, &"focus loss stops");
    check_int(c, hs_playback_focus_action(HS_FOCUS_GAIN,
        true, true), HS_PLAY_RESUME, &"focus gain resumes");
    check_int(c, hs_playback_position_clamp(99999, 60000),
              60000, &"position clamped");

    // Biometric.
    check_int(c, hs_biometric_config_outcome(2, 2, true, true,
        true, true), HS_INVALID,
        &"negative button plus credential invalid");
    check_int(c, hs_biometric_config_outcome(2, 2, true, true,
        true, false), HS_OK, &"strong crypto prompt ok");
    check_int(c, hs_biometric_config_outcome(1, 2, true, true,
        true, false), HS_NOT_READY, &"weak for strong refused");
    check_int(c, hs_biometric_config_outcome(2, 2, false,
        true, true, false), HS_DENIED,
        &"sensitive without crypto denied");
    check_int(c, hs_biometric_may_prompt(1000, 2000, false,
        true), HS_LOCKED_OUT, &"prompt lockout window");
    check_int(c, hs_biometric_may_prompt(3000, 2000, false,
        false), HS_NOT_READY, &"prompt none enrolled");
    check(c, hs_biometric_enrollment_valid(3, 3)
        && !hs_biometric_enrollment_valid(3, 4),
        &"enrollment change invalidates");

    // Bluetooth.
    check_int(c, hs_bt_scan_may_start(true, ADP_PERM_GRANTED,
        0, 0, 10000), HS_OK, &"bt scan ok");
    check_int(c, hs_bt_scan_may_start(false, ADP_PERM_GRANTED,
        0, 0, 10000), HS_UNAVAILABLE, &"bt adapter off");
    check_int(c, hs_bt_scan_may_start(true, ADP_PERM_GRANTED,
        5, 10000, 10000), HS_BUSY, &"bt scan throttled");
    check_int(c, hs_bt_scan_may_start(true, ADP_PERM_GRANTED,
        0, 0, 60000), HS_INVALID, &"bt scan window capped");
    check(c, hs_bt_sighting_accept(0 - 60, 0 - 80, false, 0,
              1000, 5000)
        && !hs_bt_sighting_accept(0, 0 - 80, false, 0, 1000,
              5000)
        && !hs_bt_sighting_accept(0 - 60, 0 - 80, true, 900,
              1000, 5000),
        &"bt sighting acceptance");
    check_int(c, hs_bt_mtu_clamp(9999), 517, &"mtu clamped");
    check_int(c, hs_bt_gatt_may(true, 2, 8), HS_DENIED,
              &"gatt write without property denied");
    check_int(c, hs_bt_gatt_may(false, 10, 2), HS_NOT_READY,
              &"gatt while disconnected");
    check_int(c, hs_bt_scan_failure(6), HS_BUSY,
              &"scan too frequent busy");
    check_int(c, hs_bt_gatt_status(8), HS_TIMEOUT,
              &"gatt timeout");
    check_int(c, hs_bt_gatt_status(133), HS_ERROR_OUT,
              &"gatt generic error");
    check_int(c, hs_bt_reconnect_decision(1, true,
        ADP_PERM_GRANTED, true), HS_REC_RETRY_BACKOFF,
        &"bonded reconnect backoff");
    check_int(c, hs_bt_reconnect_decision(99, true,
        ADP_PERM_GRANTED, true), HS_REC_GIVE_UP,
        &"reconnect gives up");

    // NFC.
    check_int(c, hs_nfc_may_start(true, true, true), HS_OK,
              &"nfc reader foreground ok");
    check_int(c, hs_nfc_may_start(true, false, true), HS_DENIED,
              &"nfc reader background denied");
    check_int(c, hs_nfc_may_start(false, true, true),
              HS_UNAVAILABLE, &"nfc adapter off");
    check_int(c, hs_nfc_tag_decision(true, true, true, 100,
        101), HS_INVALID, &"nfc write over capacity");
    check_int(c, hs_nfc_tag_decision(true, true, false, 100,
        10), HS_DENIED, &"nfc read-only tag");
    check_int(c, hs_nfc_tag_decision(false, false, true, 100,
        10), HS_NOT_READY, &"nfc no tag");
    check_int(c, hs_nfc_error(1), HS_INTERRUPTED_OUT,
              &"nfc tag lost interrupted");
}

fn taxonomy_manifest_checks(c: &mut Counter) -> Unit {
    check_int(c, hs_outcome_category(HS_DENIED),
              HS_CAT_PERMISSION, &"denied is permission");
    check_int(c, hs_outcome_category(HS_LOCKED_OUT),
              HS_CAT_SECURITY, &"lockout is security");
    check_int(c, hs_outcome_category(HS_INVALID), HS_CAT_CONFIG,
              &"invalid is config");
    check_int(c, hs_outcome_category(99), HS_CAT_FATAL,
              &"unknown outcome fatal");
    check(c, hs_error_retryable(HS_CAT_TRANSIENT, HS_BUSY)
        && !hs_error_retryable(HS_CAT_FATAL, HS_ERROR_OUT)
        && !hs_error_retryable(HS_CAT_PERMISSION, HS_DENIED),
        &"retryable only transient");
    check_int(c, hs_recovery_decision(HS_CAT_PERMISSION,
        HS_DENIED, 1), HS_REC_SETTINGS,
        &"permission recovery settings");
    check_int(c, hs_recovery_decision(HS_CAT_TRANSIENT,
        HS_BUSY, 1), HS_REC_RETRY_NOW, &"transient retry now");
    check_int(c, hs_recovery_decision(HS_CAT_TRANSIENT,
        HS_BUSY, 99), HS_REC_GIVE_UP, &"recovery cap gives up");
    check_int(c, hs_security_exception_outcome(), HS_DENIED,
              &"security exception denied");

    var none: List<Int> = [];
    check_int(c, hs_manifest_permissions(&none, 0, 0, 34).len(),
              0, &"opt into none declares none");
    var kinds: List<Int> = [HS_CAMERA, HS_LOCATION,
                            HS_BLUETOOTH, HS_NFC,
                            HS_AUDIO_PLAYBACK];
    let perms = hs_manifest_permissions(&kinds,
                                        ADP_LOC_BACKGROUND, 3,
                                        34);
    check_int(c, perms.len(), 6, &"manifest permission count");
    check(c, perms[0] == "android.permission.CAMERA"
        && perms[1]
            == "android.permission.ACCESS_FINE_LOCATION"
        && perms[2]
            == "android.permission.ACCESS_BACKGROUND_LOCATION"
        && perms[3] == "android.permission.BLUETOOTH_SCAN"
        && perms[4] == "android.permission.BLUETOOTH_CONNECT"
        && perms[5] == "android.permission.NFC",
        &"manifest permissions exact");
    var declared: List<String> = [
        "android.permission.CAMERA",
        "android.permission.INTERNET"];
    check_int(c, hs_overdeclared_count(&declared, &kinds,
              ADP_LOC_BACKGROUND, 3, 34), 1,
              &"overdeclared internet flagged");
    let feats = hs_manifest_features(&kinds, ADP_LOC_FINE);
    check(c, feats.len() >= 4, &"manifest features planned");
}

// Outside-developer trial: an app opts into camera+location,
// asks at the moment of need, captures, is interrupted by
// backgrounding, recovers in the foreground, then the user
// revokes the permission and capture must stop at once.
fn outside_trial(c: &mut Counter) -> Unit {
    var kinds: List<Int> = [HS_CAMERA, HS_LOCATION];
    let perms = hs_manifest_permissions(&kinds, ADP_LOC_FINE,
                                        0, 34);
    check_int(c, perms.len(), 2, &"trial declares two perms");
    check_int(c, adp_perm_flow_next(ADP_PERM_UNKNOWN, false,
        false, false, false), ADP_ACT_ASK_LATER,
        &"trial no passive prompt");
    check_int(c, adp_perm_flow_next(ADP_PERM_UNKNOWN, false,
        false, false, true), ADP_ACT_REQUEST,
        &"trial asks at need");
    let granted = hs_perm_result_state(true, false, true);
    check_int(c, granted, ADP_PERM_GRANTED, &"trial granted");
    var cam = hs_session_new(HS_CAMERA, 0);
    cam.config_ok = hs_camera_config_outcome(1920, 1080, 30,
        3840, 2160, 60, HS_CAM_FMT_JPEG, false, true) == HS_OK;
    let cap = hs_capability_from_facts(HS_CAMERA, 34,
        ADP_FACT_CAMERA_HW | ADP_FACT_CAMERA_PERM, true);
    check_int(c, hs_session_event(&mut cam, HS_EV_OPEN, cap,
        0, 1000), HS_OPENING, &"trial camera opens");
    check_int(c, hs_session_event(&mut cam, HS_EV_OPENED, cap,
        cam.generation, 1100), HS_ACTIVE, &"trial preview");
    check_int(c, hs_session_event(&mut cam, HS_EV_START_WORK,
        cap, 0, 1200), HS_ACTIVE, &"trial capture");
    check_int(c, hs_lifecycle_action(HS_CAMERA, HS_LC_PAUSE,
        cam.state, false, false), HS_ACT_STOP,
        &"trial background stops camera");
    check_int(c, hs_interrupt(&mut cam, HS_INT_LIFECYCLE, 2000),
              HS_INTERRUPTED, &"trial interrupted");
    check(c, hs_may_recover(HS_CAMERA, HS_INT_LIFECYCLE,
              granted, true, false, true),
          &"trial may recover in foreground");
    let _r1 = hs_session_event(&mut cam, HS_EV_RECOVER, cap,
                               0, 3000);
    check_int(c, hs_session_event(&mut cam, HS_EV_RECOVERED,
        cap, cam.generation, 3100), HS_ACTIVE,
        &"trial recovered");
    var adp = adp_session_new(ADP_CAMERA);
    let _a1 = adp_session_event(&mut adp, ADP_EV_OPEN,
                                ADP_CAP_READY);
    let _a2 = adp_session_event(&mut adp, ADP_EV_OPENED,
                                ADP_CAP_READY);
    check(c, adp_revocation_forces_stop(&mut adp,
              ADP_PERM_DENIED),
          &"trial revocation stops capture");
}

fn main() -> Int {
    var c = Counter { passed: 0, failed: 0 };
    permission_checks(&mut c);
    session_checks(&mut c);
    lifecycle_checks(&mut c);
    kind_checks(&mut c);
    taxonomy_manifest_checks(&mut c);
    outside_trial(&mut c);
    print("CHECKS passed=");
    print(c.passed);
    print(" failed=");
    println(c.failed);
    if c.failed == 0 {
        println("DEEPEN13 SESSION LAYER YEV TEST PASSED");
        return 0;
    }
    return 1;
}
'''


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env["PATH"]
    if not YEVC.exists():
        run(["cargo", "build"], cwd=ROOT, env=env)

    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        td = Path(td)

        # 1. YEV hardware-session unit.
        prog = ROOT / ".deepen13_probe.yev"
        try:
            prog.write_text(YEV_PROGRAM)
            exe = td / "deepen13_session_test"
            run([str(YEVC), "build", str(prog), "-o", str(exe)],
                cwd=ROOT)
        finally:
            prog.unlink(missing_ok=True)
        out = run([str(exe)])
        m = re.search(r"CHECKS passed=(\d+) failed=0", out)
        check("YEV hardware-session checks pass", m is not None,
              out[-800:])
        yev_checks = int(m.group(1))
        check("YEV session checks >= 110", yev_checks >= 110,
              f"got {yev_checks}")

        # 2. Host YEV app logic (wave-13 facts).
        app_exe = td / "yev_tasks_host"
        run([str(YEVC), "build",
             str(ROOT / "android/app/yev_tasks.yev"),
             "-o", str(app_exe)])
        out = run([str(app_exe)])
        m = re.search(r"CHECKS passed=(\d+) failed=0", out)
        check("host app logic checks pass", m is not None,
              out[-500:])
        host_checks = int(m.group(1))
        check("host checks >= 83", host_checks >= 83,
              f"got {host_checks}")
        for needle in ("bluetooth nfc facts recorded",
                       "no bluetooth permission bit implied",
                       "adapter facts recorded",
                       "no adapter permission bit implied"):
            check(f"host covers: {needle}", needle in out)

        # 3. Pure C mirror on the host.
        logic_exe = td / "test_android_logic"
        run(["cc", "-Wall", "-Wextra", "-Werror", "-O2",
             "-o", str(logic_exe),
             str(ROOT / "android/tests/test_android_logic.c")])
        out = run([str(logic_exe)])
        m = re.search(r"CHECKS passed=(\d+) failed=0", out)
        check("C session logic host checks pass", m is not None)
        logic_checks = int(m.group(1))
        check("C logic checks >= 73", logic_checks >= 73,
              f"got {logic_checks}")
        for needle in ("hs lifecycle matrix",
                       "hs stale callback gate",
                       "hs bluetooth/nfc gates",
                       "hs error taxonomy + recovery"):
            check(f"C covers: {needle}", needle in out)

        # 4. Pure-Java policy mirror on the JVM.
        javac = JDK / "bin" / "javac"
        java = JDK / "bin" / "java"
        if not javac.exists():
            javac = Path("javac")
            java = Path("java")
        classes = td / "java-classes"
        classes.mkdir()
        run([str(javac), "-d", str(classes),
             str(ROOT / "android/java/com/yev/tasks"
                 / "YevSessionPolicy.java"),
             str(ROOT / "android/tests"
                 / "YevSessionPolicyTest.java")])
        out = run([str(java), "-cp", str(classes),
                   "com.yev.tasks.YevSessionPolicyTest"])
        m = re.search(r"CHECKS passed=(\d+) failed=0", out)
        check("Java session policy checks pass", m is not None,
              out[-500:])
        java_checks = int(m.group(1))
        check("Java policy checks >= 10", java_checks >= 10,
              f"got {java_checks}")

        # 5. Bridge compiles for both ABIs.
        for abi, clang in (
                ("arm64-v8a", "aarch64-linux-android21-clang"),
                ("x86_64", "x86_64-linux-android21-clang")):
            run([str(NDK_BIN / clang), "-c", "-O2",
                 "-Wall", "-Wextra", "-Werror",
                 "-o", str(td / f"bridge-{abi}.o"),
                 str(ROOT / "android/yev_android_bridge.c")])
            check(f"bridge -Werror clean ({abi})", True)

        # 6. Reproducible APK + AAB (two full builds).
        builds = []
        for i in (1, 2):
            out_dir = td / f"build{i}"
            run([sys.executable,
                 str(ROOT / "scripts/build_android_app.py"),
                 "--out-dir", str(out_dir)])
            builds.append(out_dir)
        apk1 = builds[0] / "yev-tasks.apk"
        apk2 = builds[1] / "yev-tasks.apk"
        check("APK reproducible (identical sha256)",
              sha256(apk1) == sha256(apk2),
              f"{sha256(apk1)} vs {sha256(apk2)}")
        aab1 = builds[0] / "yev-tasks.aab"
        check("AAB built", aab1.exists())
        if aab1.exists() and (builds[1] / "yev-tasks.aab").exists():
            def contents(p):
                with zipfile.ZipFile(p) as z:
                    return {n: hashlib.sha256(z.read(n)).hexdigest()
                            for n in z.namelist()
                            if not n.startswith("META-INF/")}
            check("AAB contents reproducible",
                  contents(aab1) == contents(
                      builds[1] / "yev-tasks.aab"))

        # 7. Manifest permission audit.
        perms = run([str(BUILD_TOOLS / "aapt2"), "dump",
                     "permissions", str(apk1)])
        found = sorted(re.findall(
            r"uses-permission: name='([^']+)'", perms))
        check("exact least-privilege permission set",
              found == ["android.permission.POST_NOTIFICATIONS",
                        "android.permission.VIBRATE"], str(found))
        for forbidden in ("INTERNET", "CAMERA", "LOCATION",
                          "RECORD_AUDIO", "USE_BIOMETRIC",
                          "USE_FINGERPRINT", "BLUETOOTH",
                          "android.permission.NFC"):
            check(f"no {forbidden} permission",
                  forbidden not in perms)
        badging = run([str(BUILD_TOOLS / "aapt2"), "dump",
                       "badging", str(apk1)])
        for feature in ("android.hardware.camera.any",
                        "android.hardware.location.gps",
                        "android.hardware.microphone",
                        "android.hardware.fingerprint",
                        "android.hardware.biometrics.face",
                        "android.hardware.bluetooth",
                        "android.hardware.bluetooth_le",
                        "android.hardware.nfc"):
            check(f"optional feature {feature}",
                  f"uses-feature-not-required: name='{feature}'"
                  in badging)
        check("arabic label + ABIs",
              "application-label-ar:'تطبيق خارجي'" in badging
              and "native-code: 'arm64-v8a' 'x86_64'" in badging)
        verify = run([str(BUILD_TOOLS / "apksigner"), "verify",
                      "--verbose", str(apk1)])
        check("APK signature v2+v3 verified",
              "Verified using v2 scheme (APK Signature Scheme v2): true"
              in verify
              and "Verified using v3 scheme (APK Signature Scheme v3): true"
              in verify)

        # 8. Native libraries + dex.
        with zipfile.ZipFile(apk1) as z:
            names = z.namelist()
            check("APK contains both ABI libs + dex",
                  "lib/arm64-v8a/libyev.so" in names
                  and "lib/x86_64/libyev.so" in names
                  and "classes.dex" in names)
            dex = z.read("classes.dex")
            check("dex contains session policy mirror",
                  b"YevSessionPolicy" in dex)
            for abi, machine in (
                    ("arm64-v8a", "AArch64"),
                    ("x86_64", "Advanced Micro Devices X86-64")):
                lib = td / f"libyev-{abi}.so"
                data = z.read(f"lib/{abi}/libyev.so")
                lib.write_bytes(data)
                header = run([str(NDK_BIN / "llvm-readelf"),
                              "-h", str(lib)])
                check(f"{abi} ELF machine", machine in header)
                dyn = run([str(NDK_BIN / "llvm-readelf"),
                           "--dyn-syms", "-W", str(lib)])
                check(f"{abi} exports adapter facts entry",
                      "_YEVyev__android__adapter__facts" in dyn)
                check(f"{abi} no hot-reload symbol in release",
                      "hot_reload" not in dyn
                      and "yev_hr_" not in dyn)
                check(f"{abi} probes bluetooth/nfc features",
                      "android.hardware.bluetooth_le"
                      in data.decode("utf-8", "ignore")
                      and "android.hardware.nfc"
                      in data.decode("utf-8", "ignore"))
                needed = run([str(NDK_BIN / "llvm-readelf"),
                              "-d", str(lib)])
                libs = sorted(re.findall(
                    r"Shared library: \[([^\]]+)\]", needed))
                check(f"{abi} imports only system libs",
                      set(libs) <= {"liblog.so", "libandroid.so",
                                    "libc.so", "libm.so",
                                    "libdl.so"}, str(libs))
        if aab1.exists():
            with zipfile.ZipFile(aab1) as z:
                names = z.namelist()
            for required in ("BundleConfig.pb",
                             "base/manifest/AndroidManifest.xml",
                             "base/dex/classes.dex",
                             "base/lib/arm64-v8a/libyev.so",
                             "base/lib/x86_64/libyev.so"):
                check(f"AAB contains {required}",
                      required in names, str(names))

        # Source contracts.
        bridge = (ROOT / "android/yev_android_bridge.c").read_text()
        check("bridge probes bluetooth/nfc facts",
              "YEV_FACT_BLUETOOTH_HW" in bridge
              and "YEV_FACT_NFC_HW" in bridge
              and "yev_hs_permission" in bridge)
        check("bridge starts no hardware session",
              "BiometricPrompt" not in bridge
              and "CameraManager" not in bridge
              and "AudioRecord" not in bridge
              and "BluetoothAdapter" not in bridge
              and "NfcAdapter" not in bridge)
        sessions = (ROOT / "std/hardware_sessions.yev").read_text()
        check("no raw biometric data rule stated",
              "NO raw biometric data" in sessions)
        check("session unit covers all seven kinds",
              all(k in sessions for k in (
                  "HS_CAMERA", "HS_LOCATION", "HS_AUDIO_RECORD",
                  "HS_BIOMETRIC", "HS_AUDIO_PLAYBACK",
                  "HS_BLUETOOTH", "HS_NFC")))
        manifest = (ROOT / "android/app"
                    / "AndroidManifest.xml").read_text()
        check("manifest declares no session permission",
              "uses-permission android:name="
              "\"android.permission.BLUETOOTH" not in manifest
              and "uses-permission android:name="
              "\"android.permission.NFC" not in manifest
              and "INTERNET" not in manifest.split("-->")[-1])

        print(f"\nAPK: {apk1.stat().st_size} bytes "
              f"sha256={sha256(apk1)}")
        if aab1.exists():
            print(f"AAB: {aab1.stat().st_size} bytes "
                  f"sha256={sha256(aab1)}")
        print(f"host checks: YEV session {yev_checks}, "
              f"YEV app {host_checks}, C logic {logic_checks}, "
              f"Java policy {java_checks}")
    print(f"\nDEEPEN13 ANDROID CHECK PASSED ({passed} checks; "
          "on-device run NOT verified — no device/emulator here)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
