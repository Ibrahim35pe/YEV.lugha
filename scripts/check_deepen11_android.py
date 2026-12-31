#!/usr/bin/env python3
"""Deepen wave 11 Android check: accessibility + hardware.

Verifies, without a device (none is available here, and none
is claimed):
  1. YEV app logic on the host through the exact adapter
     entry points, including wave-11 OS settings, semantic
     tree/actions/announcements, share/import/export, secure
     payload, sensors, permission rationale/revocation;
  2. pure C adapter logic on the host (sensor/haptic/
     notification/a11y mapping + policy), -Werror clean;
  3. pure Java semantic-tree parser on the host JVM;
  4. C bridge compiles warning-free for both ABIs;
  5. signed APK + AAB built twice are reproducible (APK
     byte-identical, AAB contents identical), with the
     toolchain shim dex in both;
  6. APK metadata: launchable shim activity, exact
     least-privilege permissions (no INTERNET), optional
     sensor features, Arabic label, ABIs, v2+v3 signing;
  7. native libraries: ELF machine, JNI + YEV adapter
     exports, system-only imports;
  8. dex contains the accessibility provider shim and its
     native methods.
On-device behaviour (TalkBack, sensors, Keystore, pickers)
is NOT verified by this script.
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
ANDROID_JAR = ANDROID / "platforms" / "android-34" / "android.jar"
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


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env["PATH"]
    if not YEVC.exists():
        run(["cargo", "build"], cwd=ROOT, env=env)
    javac = JDK / "bin" / "javac"
    java = JDK / "bin" / "java"
    if not javac.exists():
        javac = Path("javac")
        java = Path("java")

    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        td = Path(td)

        # 1. Host YEV app logic.
        exe = td / "yev_tasks_host"
        run([str(YEVC), "build",
             str(ROOT / "android/app/yev_tasks.yev"), "-o", str(exe)])
        out = run([str(exe)])
        m = re.search(r"CHECKS passed=(\d+) failed=0", out)
        check("host app logic checks pass", m is not None, out[-500:])
        host_checks = int(m.group(1))
        check("host checks >= 79", host_checks >= 79,
              f"got {host_checks}")
        for needle in ("os font scale applied",
                       "os safe insets applied",
                       "high contrast scheme applied",
                       "a11y click adds task",
                       "announcement queued for adapter",
                       "import adds parsed tasks",
                       "secure restore replaces state",
                       "shake detected once",
                       "permission rationale shown before prompt",
                       "permission revocation synced"):
            check(f"host covers: {needle}", needle in out)

        # 2. Pure C adapter logic on the host.
        logic_exe = td / "test_android_logic"
        run(["cc", "-Wall", "-Wextra", "-Werror", "-O2",
             "-o", str(logic_exe),
             str(ROOT / "android/tests/test_android_logic.c")])
        out = run([str(logic_exe)])
        m = re.search(r"CHECKS passed=(\d+) failed=0", out)
        check("C adapter logic host checks pass", m is not None)
        logic_checks = int(m.group(1))
        check("C logic checks >= 29", logic_checks >= 29)

        # 3. Pure Java semantic-tree parser on the host JVM.
        classes = td / "java-test"
        classes.mkdir()
        run([str(javac), "-encoding", "UTF-8", "-d", str(classes),
             str(ROOT / "android/java/com/yev/tasks/YevA11yTree.java"),
             str(ROOT / "android/tests/YevA11yTreeTest.java")])
        out = run([str(java), "-cp", str(classes),
                   "com.yev.tasks.YevA11yTreeTest"])
        m = re.search(r"CHECKS passed=(\d+) failed=0", out)
        check("Java a11y tree host checks pass", m is not None)
        java_checks = int(m.group(1))
        check("Java a11y checks >= 17", java_checks >= 17)

        # 4. Bridge compiles warning-free for both ABIs.
        for abi, clang in (
                ("arm64-v8a", "aarch64-linux-android21-clang"),
                ("x86_64", "x86_64-linux-android21-clang")):
            run([str(NDK_BIN / clang), "-c", "-O2",
                 "-Wall", "-Wextra", "-Werror",
                 "-o", str(td / f"bridge-{abi}.o"),
                 str(ROOT / "android/yev_android_bridge.c")])
            check(f"bridge -Wall -Wextra -Werror clean ({abi})",
                  True)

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
                  contents(aab1) ==
                  contents(builds[1] / "yev-tasks.aab"))

        # 6. APK metadata.
        badging = run([str(BUILD_TOOLS / "aapt2"), "dump",
                       "badging", str(apk1)])
        check("package id", "name='com.yev.tasks'" in badging)
        check("launchable shim activity",
              "launchable-activity: "
              "name='com.yev.tasks.YevActivity'" in badging)
        check("min/target SDK", "sdkVersion:'21'" in badging
              and "targetSdkVersion:'34'" in badging)
        check("arabic label", "application-label-ar:'تطبيق خارجي'"
              in badging)
        check("ABIs arm64-v8a + x86_64",
              "native-code: 'arm64-v8a' 'x86_64'" in badging)
        check("sensor features optional",
              "uses-feature-not-required: "
              "name='android.hardware.sensor.accelerometer'"
              in badging)
        perms = run([str(BUILD_TOOLS / "aapt2"), "dump",
                     "permissions", str(apk1)])
        found = sorted(re.findall(r"uses-permission: name='([^']+)'",
                                  perms))
        check("exact least-privilege permission set",
              found == ["android.permission.POST_NOTIFICATIONS",
                        "android.permission.VIBRATE"], str(found))
        check("no INTERNET permission",
              "INTERNET" not in perms)
        verify = run([str(BUILD_TOOLS / "apksigner"), "verify",
                      "--verbose", str(apk1)])
        check("APK signature v2+v3 verified",
              "Verified using v2 scheme (APK Signature Scheme v2): true"
              in verify
              and "Verified using v3 scheme (APK Signature Scheme v3): true"
              in verify)

        # 7. Native libraries + dex.
        with zipfile.ZipFile(apk1) as z:
            names = z.namelist()
            check("APK contains shim dex",
                  "classes.dex" in names, str(names))
            check("APK contains both ABI libs",
                  "lib/arm64-v8a/libyev.so" in names
                  and "lib/x86_64/libyev.so" in names)
            dex = td / "classes.dex"
            dex.write_bytes(z.read("classes.dex"))
            for abi, machine in (("arm64-v8a", "AArch64"),
                                 ("x86_64", "Advanced Micro Devices X86-64")):
                lib = td / f"libyev-{abi}.so"
                lib.write_bytes(z.read(f"lib/{abi}/libyev.so"))
                header = run([str(NDK_BIN / "llvm-readelf"),
                              "-h", str(lib)])
                check(f"{abi} ELF machine", machine in header)
                dyn = run([str(NDK_BIN / "llvm-readelf"),
                           "--dyn-syms", "-W", str(lib)])
                for symbol in (
                        "ANativeActivity_onCreate",
                        "Java_com_yev_tasks_YevActivity_"
                        "nativeWarmIntent",
                        "Java_com_yev_tasks_YevActivity_"
                        "nativeA11yTree",
                        "Java_com_yev_tasks_YevActivity_"
                        "nativeA11yAction",
                        "Java_com_yev_tasks_YevActivity_"
                        "nativeOsSettings",
                        "_YEVyev__android__a11y__tree",
                        "_YEVyev__android__sensor__event",
                        "_YEVyev__android__secure__payload",
                        "_YEVyev__android__os__settings"):
                    check(f"{abi} exports {symbol}",
                          symbol in dyn)
                needed = run([str(NDK_BIN / "llvm-readelf"),
                              "-d", str(lib)])
                libs = sorted(re.findall(
                    r"Shared library: \[([^\]]+)\]", needed))
                check(f"{abi} imports only system libs",
                      set(libs) <= {"liblog.so", "libandroid.so",
                                    "libc.so", "libm.so",
                                    "libdl.so"}, str(libs))
                check(f"{abi} uses ASensorManager",
                      "ASensorManager_getInstance" in dyn
                      and "ASensorEventQueue_getEvents" in dyn)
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
        dexdump = run([str(BUILD_TOOLS / "dexdump"), str(dex)])
        for needle in ("Lcom/yev/tasks/YevActivity;",
                       "Lcom/yev/tasks/YevActivity$YevNodeProvider;",
                       "Lcom/yev/tasks/YevA11yTree;",
                       "nativeWarmIntent", "nativeA11yAction"):
            check(f"dex contains {needle}", needle in dexdump)

        # Source contracts.
        manifest = (ROOT / "android/app/AndroidManifest.xml").read_text()
        check("manifest shim activity + hasCode",
              'android:name="com.yev.tasks.YevActivity"' in manifest
              and 'android:hasCode="true"' in manifest)
        check("manifest share intent + fontScale config",
              "android.intent.action.SEND" in manifest
              and "fontScale" in manifest)
        check("manifest no INTERNET",
              "android.permission.INTERNET" not in manifest)
        bridge = (ROOT / "android/yev_android_bridge.c").read_text()
        for needle in ("ASensorManager_createEventQueue",
                        "AndroidKeyStore",
                        "AES/GCM/NoPadding",
                        "createWaveform",
                        "yev_notif_route_valid",
                        "yevAnnounce"):
            check(f"bridge implements {needle}",
                  needle in bridge)
        shim = (ROOT / "android/java/com/yev/tasks/"
                "YevActivity.java").read_text()
        for needle in ("AccessibilityNodeProvider",
                       "onNewIntent",
                       "onActivityResult",
                       "onRequestPermissionsResult",
                       "ACTION_OPEN_DOCUMENT",
                       "ACTION_CREATE_DOCUMENT",
                       "announceForAccessibility",
                       "setOnApplyWindowInsetsListener"):
            check(f"shim implements {needle}", needle in shim)

        print(f"\nAPK: {apk1.stat().st_size} bytes "
              f"sha256={sha256(apk1)}")
        if aab1.exists():
            print(f"AAB: {aab1.stat().st_size} bytes "
                  f"sha256={sha256(aab1)}")
        print(f"host checks: YEV {host_checks}, "
              f"C logic {logic_checks}, Java a11y {java_checks}")
    print(f"\nDEEPEN11 ANDROID CHECK PASSED ({passed} checks; "
          "on-device run NOT verified — no device/emulator here)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
