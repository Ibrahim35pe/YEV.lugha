#!/usr/bin/env python3
"""Deepen wave 12 Android check: adapter + hot reload + GPU
decision layers.

Verifies, without a device (none is available here, and none
is claimed):
  1. YEV decision units (std/device_adapters.yev,
     std/hot_reload.yev, std/gpu.yev) on the host, including
     an outside-developer trial flow (opt into camera+location,
     permission flow, capture session, revocation; dev hot
     reload with rollback; GPU tier/fallback/adaptive quality);
  2. YEV app logic through the exact adapter entry points,
     including wave-12 adapter-facts recording;
  3. pure C decision logic on the host (same codes as YEV),
     -Werror clean;
  4. C bridge compiles warning-free for both ABIs, with and
     without the dev-only YEV_HOT_RELOAD_DEV gate;
  5. signed APK + AAB built twice are reproducible;
  6. manifest permission audit: exact least-privilege set
     (POST_NOTIFICATIONS + VIBRATE), no INTERNET, none of
     CAMERA / ACCESS_*_LOCATION / RECORD_AUDIO /
     USE_BIOMETRIC (the app opts into no adapter), optional
     camera/location/mic/biometric features;
  7. native libraries: adapter-facts export present, system-
     only imports, and NO hot-reload transport/decision symbol
     or string in the shipped (release) library.
On-device behaviour (camera, GPS, mic, biometric prompt,
GPU rendering, reload on a phone) is NOT verified here.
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
import "std/device_adapters.yev";
import "std/hot_reload.yev";
import "std/gpu.yev";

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

fn adapter_checks(c: &mut Counter) -> Unit {
    // Permission/feature tables.
    check(c, adp_permission(ADP_CAMERA, 0)
        == "android.permission.CAMERA", &"camera permission");
    check(c, adp_permission(ADP_LOCATION, ADP_LOC_BACKGROUND)
        == "android.permission.ACCESS_BACKGROUND_LOCATION",
        &"background location permission");
    check(c, adp_permission(ADP_AUDIO_PLAYBACK, 0) == "",
          &"playback needs no permission");
    check(c, adp_feature(ADP_BIOMETRIC, 1)
        == "android.hardware.biometrics.face", &"face feature");
    check_int(c, adp_min_sdk(ADP_BIOMETRIC), 28,
              &"biometric min sdk 28");
    check(c, !adp_permission_is_runtime(ADP_BIOMETRIC, 34)
        && adp_permission_is_runtime(ADP_CAMERA, 34)
        && !adp_permission_is_runtime(ADP_CAMERA, 22),
        &"runtime permission classification");

    // Permission flow: moment-of-need only.
    check_int(c, adp_perm_flow_next(ADP_PERM_UNKNOWN, false,
        false, false, false), ADP_ACT_ASK_LATER,
        &"no passive prompt");
    check_int(c, adp_perm_flow_next(ADP_PERM_UNKNOWN, false,
        false, false, true), ADP_ACT_REQUEST, &"first ask");
    check_int(c, adp_perm_flow_next(ADP_PERM_DENIED, true,
        true, false, true), ADP_ACT_SHOW_RATIONALE,
        &"rationale before re-request");
    check_int(c, adp_perm_flow_next(ADP_PERM_DENIED_FOREVER,
        false, true, false, true), ADP_ACT_OPEN_SETTINGS,
        &"denied forever -> settings");
    check_int(c, adp_perm_flow_next(ADP_PERM_LIMITED, false,
        true, true, true), ADP_ACT_USE_LIMITED,
        &"limited grant used");
    check_int(c, adp_perm_flow_next(ADP_PERM_GRANTED, false,
        true, false, false), ADP_ACT_READY, &"granted ready");

    // Capability: hardware/SDK/OS before permission.
    check_int(c, adp_capability(ADP_CAMERA, 34, false, true,
        ADP_PERM_UNKNOWN), ADP_CAP_NO_HARDWARE,
        &"no camera hardware, no prompt");
    check_int(c, adp_capability(ADP_BIOMETRIC, 27, true, true,
        ADP_PERM_GRANTED), ADP_CAP_UNSUPPORTED_SDK,
        &"biometric sdk gate");
    check_int(c, adp_capability(ADP_LOCATION, 34, true, false,
        ADP_PERM_GRANTED), ADP_CAP_OS_DISABLED,
        &"provider off is os-disabled");
    check_int(c, adp_capability(ADP_LOCATION, 34, true, true,
        ADP_PERM_LIMITED), ADP_CAP_LIMITED_READY,
        &"limited location ready");
    check_int(c, adp_capability(ADP_BIOMETRIC, 34, true, true,
        ADP_PERM_UNKNOWN), ADP_CAP_READY,
        &"biometric needs no runtime permission");

    // Error mapping.
    check_int(c, adp_camera2_error(1), ADP_BUSY, &"cam in use");
    check_int(c, adp_camera2_error(3), ADP_DENIED,
              &"cam disabled by policy");
    check_int(c, adp_camera2_error(99), ADP_ERROR,
              &"cam unknown is error");
    check_int(c, adp_biometric_error(7), ADP_LOCKED_OUT,
              &"bio lockout");
    check_int(c, adp_biometric_error(9), ADP_LOCKED_OUT,
              &"bio permanent lockout");
    check_int(c, adp_biometric_error(11), ADP_NOT_READY,
              &"bio none enrolled");
    check_int(c, adp_biometric_error(10), ADP_CANCELLED,
              &"bio user cancel");
    check_int(c, adp_audio_error(0 - 3), ADP_NOT_READY,
              &"audio invalid operation");
    check_int(c, adp_location_outcome(ADP_PERM_DENIED, true,
        true), ADP_DENIED, &"location denied distinct");
    check_int(c, adp_location_outcome(ADP_PERM_GRANTED, false,
        true), ADP_UNAVAILABLE, &"location provider off");

    // Privacy gates.
    check_int(c, adp_location_precision(ADP_PERM_LIMITED, true),
              1, &"precision capped by limited grant");
    check_int(c, adp_location_precision(ADP_PERM_GRANTED, true),
              2, &"fine precision with fine grant");
    check(c, adp_background_location_may_request(34,
        ADP_PERM_GRANTED, ADP_PERM_UNKNOWN)
        && !adp_background_location_may_request(34,
            ADP_PERM_UNKNOWN, ADP_PERM_UNKNOWN),
        &"background after foreground only");
    check(c, adp_capture_may_start(ADP_PERM_GRANTED, true,
              false)
        && !adp_capture_may_start(ADP_PERM_GRANTED, false,
              false)
        && adp_capture_may_start(ADP_PERM_GRANTED, false, true),
        &"capture foreground gate");
    check(c, adp_biometric_binding_ok(2, true, true)
        && !adp_biometric_binding_ok(2, false, true)
        && !adp_biometric_binding_ok(1, true, true)
        && adp_biometric_binding_ok(1, false, false),
        &"sensitive biometric strong+crypto");

    // Session machine + revocation.
    var cam = adp_session_new(ADP_CAMERA);
    check_int(c, adp_session_event(&mut cam, ADP_EV_OPEN,
        ADP_CAP_NEEDS_PERMISSION), 0 - 1,
        &"open without capability rejected");
    check_int(c, cam.state, ADP_SESS_IDLE,
              &"rejected open changes nothing");
    check_int(c, adp_session_event(&mut cam, ADP_EV_OPEN,
        ADP_CAP_READY), ADP_SESS_OPENING, &"open");
    check_int(c, adp_session_event(&mut cam, ADP_EV_OPENED,
        ADP_CAP_READY), ADP_SESS_ACTIVE, &"opened");
    check_int(c, adp_session_event(&mut cam, ADP_EV_PAUSE,
        ADP_CAP_READY), ADP_SESS_PAUSED, &"pause");
    check_int(c, adp_session_event(&mut cam, ADP_EV_RESUME,
        ADP_CAP_READY), ADP_SESS_ACTIVE, &"resume");
    check(c, adp_revocation_forces_stop(&mut cam,
              ADP_PERM_DENIED),
          &"revocation stops active capture");
    check_int(c, cam.state, ADP_SESS_ERROR,
              &"revoked session in error");
    check_int(c, adp_session_event(&mut cam, ADP_EV_RESET,
        ADP_CAP_READY), ADP_SESS_IDLE, &"reset after error");
    var bio = adp_session_new(ADP_BIOMETRIC);
    let _o1 = adp_session_event(&mut bio, ADP_EV_OPEN,
                                ADP_CAP_READY);
    let _o2 = adp_session_event(&mut bio, ADP_EV_OPENED,
                                ADP_CAP_READY);
    check_int(c, adp_session_event(&mut bio, ADP_EV_PAUSE,
        ADP_CAP_READY), 0 - 1, &"biometric prompt cannot pause");

    // Manifest planning: least privilege.
    var none: List<Int> = [];
    check_int(c, adp_manifest_permissions(&none, 0).len(), 0,
              &"opt into none declares none");
    var some: List<Int> = [ADP_CAMERA, ADP_LOCATION,
                           ADP_AUDIO_PLAYBACK];
    let perms = adp_manifest_permissions(&some, ADP_LOC_FINE);
    check_int(c, perms.len(), 2, &"two permissions planned");
    check(c, perms[0] == "android.permission.CAMERA"
        && perms[1]
            == "android.permission.ACCESS_FINE_LOCATION",
        &"planned permissions exact");
    var declared: List<String> = [
        "android.permission.CAMERA",
        "android.permission.INTERNET"];
    check_int(c, adp_overdeclared_count(&declared, &some,
              ADP_LOC_FINE), 1,
              &"over-declared INTERNET flagged");
}

fn hot_reload_checks(c: &mut Counter) -> Unit {
    check_int(c, hr_decide(false, true, true, 1,
        HR_CHANGE_CODE, 0, 2, 1), HR_REFUSE_RELEASE,
        &"release refuses reload");
    check_int(c, hr_decide(true, false, false, 1,
        HR_CHANGE_CODE, 0, 2, 1), HR_REFUSE_UNAUTH,
        &"unauthenticated refused");
    check_int(c, hr_decide(true, true, false, 99,
        HR_CHANGE_CODE, 0, 2, 1), HR_REFUSE_PROTOCOL,
        &"protocol mismatch refused");
    check_int(c, hr_decide(true, true, false, 1,
        HR_CHANGE_CODE, 0, 1, 1), HR_REFUSE_STALE,
        &"stale generation refused");
    check_int(c, hr_decide(true, true, false, 1,
        HR_CHANGE_NATIVE, 0, 2, 1), HR_RESTART_REQUIRED,
        &"native change needs restart");
    check_int(c, hr_decide(true, true, false, 1,
        HR_CHANGE_MANIFEST, 0, 2, 1), HR_RESTART_REQUIRED,
        &"manifest change needs restart");
    check_int(c, hr_decide(true, true, false, 1,
        HR_CHANGE_STATE_SCHEMA, HR_SCHEMA_BREAKING, 2, 1),
        HR_REFUSE_SCHEMA, &"breaking schema refused");
    check_int(c, hr_decide(true, false, true, 1,
        HR_CHANGE_CODE, 0, 2, 1), HR_APPLY,
        &"token-authenticated apply");

    // State preservation snapshot round-trip + tamper refusal.
    let snap = hr_snapshot_make(3, 7, &"tab=1;draft=hi");
    let parsed = hr_snapshot_parse(&snap);
    check(c, parsed.ok && parsed.schema_version == 3
        && parsed.generation == 7
        && parsed.body == "tab=1;draft=hi",
        &"snapshot round-trip");
    let tampered = snap.slice(0, snap.len() - 1) + "0";
    check(c, !hr_snapshot_parse(&tampered).ok
        || hr_snapshot_parse(&tampered).body != parsed.body
        || snap == tampered, &"tampered snapshot not trusted");
    check(c, !hr_snapshot_parse(&"garbage").ok,
          &"garbage snapshot refused whole");
    check_int(c, hr_schema_compat(3, 3), HR_SCHEMA_SAME,
              &"schema same");
    check_int(c, hr_schema_compat(2, 3), HR_SCHEMA_ADDITIVE,
              &"schema additive forward");
    check_int(c, hr_schema_compat(4, 3), HR_SCHEMA_BREAKING,
              &"newer snapshot into older code refused");

    // Session: apply -> health -> keep; apply -> crash ->
    // rollback + quarantine; fixed higher generation applies.
    var s = hr_session_new(1);
    check_int(c, hr_offer(&mut s, true, true, false, 1,
        HR_CHANGE_CODE, 0, 2, 1000), HR_APPLY, &"offer gen2");
    check_int(c, hr_verify(&mut s, false, false, 2000),
              HR_WAIT, &"verify waits for health");
    check_int(c, hr_verify(&mut s, false, true, 3000),
              HR_KEEP, &"healthy reload kept");
    check_int(c, s.current_generation, 2, &"gen2 current");
    check_int(c, hr_offer(&mut s, true, true, false, 1,
        HR_CHANGE_CODE, 0, 3, 10000), HR_APPLY, &"offer gen3");
    check_int(c, hr_verify(&mut s, true, false, 11000),
              HR_ROLLBACK, &"crash rolls back");
    check_int(c, s.current_generation, 2,
              &"rolled back to last good");
    check(c, hr_ack_rollback(&mut s), &"rollback ack");
    check_int(c, hr_offer(&mut s, true, true, false, 1,
        HR_CHANGE_CODE, 0, 3, 20000), HR_REFUSE_STALE,
        &"quarantined generation refused");
    check_int(c, hr_offer(&mut s, true, true, false, 1,
        HR_CHANGE_CODE, 0, 4, 21000), HR_APPLY,
        &"fixed gen4 applies");
    check_int(c, hr_verify(&mut s, false, false,
        21000 + HR_VERIFY_WINDOW_MS), HR_ROLLBACK,
        &"unproven health rolls back at window end");
}

fn gpu_checks(c: &mut Counter) -> Unit {
    check_int(c, gpu_tier_from_facts(3200, 13, 4096),
              GPU_VULKAN, &"vulkan tier");
    check_int(c, gpu_tier_from_facts(3200, 13, 1024),
              GPU_GLES3, &"low ram stays gles3");
    check_int(c, gpu_tier_from_facts(2000, 0, 4096),
              GPU_GLES2, &"gles2 tier");
    check_int(c, gpu_tier_from_facts(0, 0, 4096),
              GPU_SOFTWARE, &"software tier");
    check_int(c, gpu_frame_budget_us(60), 16666, &"60hz budget");
    check_int(c, gpu_frame_budget_us(120), 8333, &"120hz budget");
    check_int(c, gpu_jank_class(16000, 60), 0, &"in budget");
    check_int(c, gpu_jank_class(34000, 60), 2, &"dropped frame");
    check_int(c, gpu_texture_bytes(8192, 8192, GPU_GLES2),
              2048 * 2048 * 4, &"texture clamped to tier cap");
    check_int(c, gpu_scaled_dimension(1080, 1), 756,
              &"render scale dimension");

    // Session: fallback chain skips failed tiers, quality
    // adapts down under thermal pressure, EMA/jank accounting.
    let device = gpu_device_new(3200, 13, 4096, 60);
    var g = gpu_session_new(&device);
    check_int(c, g.tier, GPU_VULKAN, &"session starts vulkan");
    check_int(c, gpu_tier_failed(&mut g), GPU_GLES3,
              &"fallback to gles3");
    check_int(c, gpu_tier_failed(&mut g), GPU_GLES2,
              &"fallback to gles2");
    check_int(c, gpu_tier_failed(&mut g), GPU_SOFTWARE,
              &"fallback to software");
    check_int(c, gpu_tier_failed(&mut g), GPU_SOFTWARE,
              &"software terminal");
    check_int(c, g.fallbacks, 3, &"three fallbacks counted");
    var g2 = gpu_session_new(&device);
    var i = 0;
    while i < 16 {
        let _cls = gpu_record_frame(&mut g2, 8000);
        i = i + 1;
    }
    check_int(c, g2.ema_frame_us, 8000, &"ema steady state");
    check_int(c, g2.jank_over + g2.jank_dropped
              + g2.jank_severe, 0, &"no jank at 8ms/60hz");
    let _drop = gpu_record_frame(&mut g2, 50000);
    check_int(c, g2.jank_dropped, 1, &"dropped frame counted");
    g2.quality = 3;
    check_int(c, gpu_adapt(&mut g2, GPU_THERMAL_MODERATE,
              false), 0 - 1, &"thermal steps quality down");
    check_int(c, g2.quality, 2, &"quality lowered");
    check_int(c, gpu_adapt(&mut g2, GPU_THERMAL_NONE, false),
              0, &"cooldown holds quality");
}

fn main() -> Int {
    var c = Counter { passed: 0, failed: 0 };
    adapter_checks(&mut c);
    hot_reload_checks(&mut c);
    gpu_checks(&mut c);
    print("CHECKS passed=");
    print(c.passed);
    print(" failed=");
    println(c.failed);
    if c.failed == 0 {
        println("DEEPEN12 DECISION LAYER YEV TEST PASSED");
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

        # 1. YEV decision units.
        prog = ROOT / ".deepen12_probe.yev"
        try:
            prog.write_text(YEV_PROGRAM)
            exe = td / "deepen12_decision_test"
            run([str(YEVC), "build", str(prog), "-o", str(exe)],
                cwd=ROOT)
        finally:
            prog.unlink(missing_ok=True)
        out = run([str(exe)])
        m = re.search(r"CHECKS passed=(\d+) failed=0", out)
        check("YEV decision-layer checks pass", m is not None,
              out[-800:])
        yev_checks = int(m.group(1))
        check("YEV decision checks >= 60", yev_checks >= 60,
              f"got {yev_checks}")

        # 2. Host YEV app logic (wave-12 facts entry point).
        app_exe = td / "yev_tasks_host"
        run([str(YEVC), "build",
             str(ROOT / "android/app/yev_tasks.yev"),
             "-o", str(app_exe)])
        out = run([str(app_exe)])
        m = re.search(r"CHECKS passed=(\d+) failed=0", out)
        check("host app logic checks pass", m is not None,
              out[-500:])
        host_checks = int(m.group(1))
        check("host checks >= 81", host_checks >= 81,
              f"got {host_checks}")
        for needle in ("adapter facts recorded",
                       "no adapter permission bit implied",
                       "shake detected once",
                       "permission revocation synced"):
            check(f"host covers: {needle}", needle in out)

        # 3. Pure C decision logic on the host.
        logic_exe = td / "test_android_logic"
        run(["cc", "-Wall", "-Wextra", "-Werror", "-O2",
             "-o", str(logic_exe),
             str(ROOT / "android/tests/test_android_logic.c")])
        out = run([str(logic_exe)])
        m = re.search(r"CHECKS passed=(\d+) failed=0", out)
        check("C decision logic host checks pass", m is not None)
        logic_checks = int(m.group(1))
        check("C logic checks >= 59", logic_checks >= 59,
              f"got {logic_checks}")
        for needle in ("perm flow: denied-forever",
                       "privacy: sensitive biometric",
                       "hot reload: release build refuses",
                       "gpu quality: down fast"):
            check(f"C covers: {needle}", needle in out)

        # 4. Bridge compiles for both ABIs, release + dev gate.
        for abi, clang in (
                ("arm64-v8a", "aarch64-linux-android21-clang"),
                ("x86_64", "x86_64-linux-android21-clang")):
            run([str(NDK_BIN / clang), "-c", "-O2",
                 "-Wall", "-Wextra", "-Werror",
                 "-o", str(td / f"bridge-{abi}.o"),
                 str(ROOT / "android/yev_android_bridge.c")])
            check(f"bridge -Werror clean ({abi})", True)
        run([str(NDK_BIN / "aarch64-linux-android21-clang"),
             "-c", "-O2", "-Wall", "-Wextra", "-Werror",
             "-DYEV_HOT_RELOAD_DEV",
             "-o", str(td / "bridge-dev.o"),
             str(ROOT / "android/yev_android_bridge.c")])
        check("bridge dev hot-reload gate compiles", True)

        # 5. Reproducible APK + AAB (two full builds).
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

        # 6. Manifest permission audit.
        perms = run([str(BUILD_TOOLS / "aapt2"), "dump",
                     "permissions", str(apk1)])
        found = sorted(re.findall(
            r"uses-permission: name='([^']+)'", perms))
        check("exact least-privilege permission set",
              found == ["android.permission.POST_NOTIFICATIONS",
                        "android.permission.VIBRATE"], str(found))
        for forbidden in ("INTERNET", "CAMERA", "LOCATION",
                          "RECORD_AUDIO", "USE_BIOMETRIC",
                          "USE_FINGERPRINT"):
            check(f"no {forbidden} permission",
                  forbidden not in perms)
        badging = run([str(BUILD_TOOLS / "aapt2"), "dump",
                       "badging", str(apk1)])
        for feature in ("android.hardware.camera.any",
                        "android.hardware.location.gps",
                        "android.hardware.microphone",
                        "android.hardware.fingerprint",
                        "android.hardware.biometrics.face"):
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

        # 7. Native libraries: facts export, no reload in release.
        with zipfile.ZipFile(apk1) as z:
            names = z.namelist()
            check("APK contains both ABI libs + dex",
                  "lib/arm64-v8a/libyev.so" in names
                  and "lib/x86_64/libyev.so" in names
                  and "classes.dex" in names)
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
                check(f"{abi} no hot-reload string in release",
                      b"hot reload" not in data.lower()
                      and b"hot_reload" not in data.lower())
                needed = run([str(NDK_BIN / "llvm-readelf"),
                              "-d", str(lib)])
                libs = sorted(re.findall(
                    r"Shared library: \[([^\]]+)\]", needed))
                check(f"{abi} imports only system libs",
                      set(libs) <= {"liblog.so", "libandroid.so",
                                    "libc.so", "libm.so",
                                    "libdl.so"}, str(libs))
                check(f"{abi} probes hasSystemFeature",
                      "hasSystemFeature" in data.decode(
                          "utf-8", "ignore"))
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
        for needle in ("push_adapter_facts",
                       "yev_adapter_permission",
                       "YEV_HOT_RELOAD_DEV",
                       "reqGlEsVersion"):
            check(f"bridge implements {needle}",
                  needle in bridge)
        check("bridge starts no biometric/camera session",
              "BiometricPrompt" not in bridge
              and "CameraManager" not in bridge
              and "AudioRecord" not in bridge)
        adapters = (ROOT / "std/device_adapters.yev").read_text()
        check("no raw biometric data rule stated",
              "NO raw biometric data" in adapters)

        print(f"\nAPK: {apk1.stat().st_size} bytes "
              f"sha256={sha256(apk1)}")
        if aab1.exists():
            print(f"AAB: {aab1.stat().st_size} bytes "
                  f"sha256={sha256(aab1)}")
        print(f"host checks: YEV decision {yev_checks}, "
              f"YEV app {host_checks}, C logic {logic_checks}")
    print(f"\nDEEPEN12 ANDROID CHECK PASSED ({passed} checks; "
          "on-device run NOT verified — no device/emulator here)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
