#!/usr/bin/env python3
"""Closure63-d: runtime/Android quality, round 15.

Verified defects fixed (see docs/closure63-d.md):
1. AccessibilityNodeInfo constructors are public only
   from API 30: TalkBack crashed (NoSuchMethodError)
   on API 21-29. obtain() is the all-API factory.
   shouldShowRequestPermissionRationale (API 23+) was
   named unguarded at minSdk 21.
2. Hardware volume keys were consumed (handled=1)
   and mapped nowhere: dead in-app. Routed to the
   shim AudioManager adjustment; gamepad A/B now
   activate/back like DPAD_CENTER/BACK.
3. configChanges lacked colorMode|grammaticalGender|
   fontWeightAdjustment (bold-text toggle recreated
   the activity instead of firing the OS-settings
   push that reads it).
4. Bluetooth-only apps could never receive BLE scan
   results (pre-31 location gate; API 31+ scan
   without neverForLocation still needs fine
   location). Manifest now asserts neverForLocation
   and emits legacy fine location capped at 30,
   only when no location permission is declared.
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


def read(rel):
    return (ROOT / rel).read_text()


bridge = read("android/yev_android_bridge.c")
logic = read("android/yev_android_logic.h")
activity = read("android/java/com/yev/tasks/YevActivity.java")
a11y = read("android/java/com/yev/tasks/YevA11yTree.java")
launcher = read("android/java/com/yev/tasks/YevLauncher.java")
hw = read("android/java/com/yev/tasks/YevHardwareSessions.java")
mobile = read("src/mobile_tools.rs")

check("a11y node info via obtain, not API30 ctor",
      "AccessibilityNodeInfo.obtain(a11yHost)" in activity
      and "AccessibilityNodeInfo.obtain(a11yHost," in activity
      and "new AccessibilityNodeInfo(a11yHost" not in activity)
check("rationale call guarded to API 23+",
      "Build.VERSION.SDK_INT >= 23" in activity
      and "shouldShowRequestPermissionRationale" in activity)
check("volume keys mapped in logic, routed by bridge",
      "yev_key_volume_adjust" in logic
      and "yev_key_volume_adjust(keycode)" in bridge
      and "yevAdjustVolume" in bridge
      and "yevAdjustVolume" in activity
      and "adjustSuggestedStreamVolume" in activity
      and "key volume adjust mapping"
          in read("android/tests/test_android_logic.c"))
check("gamepad a/b activate and back",
      "key gamepad a b activate and back"
          in read("android/tests/test_android_logic.c")
      and "AKEYCODE_BUTTON_A" in bridge
      and "AKEYCODE_BUTTON_B" in bridge)
check("configChanges complete flag set",
      "smallestScreenSize|colorMode|grammaticalGender"
      "|fontWeightAdjustment" in mobile
      and "colorMode|grammaticalGender|fontWeightAdjustment"
          in read("apps/external/android/AndroidManifest.xml")
      and "colorMode|grammaticalGender|fontWeightAdjustment"
          in read("apps/external/android/AndroidManifest.xml")
      and "colorMode|grammaticalGender|fontWeightAdjustment"
          in read("android/app/AndroidManifest.xml"))
check("bluetooth scan location honesty",
      "neverForLocation" in mobile
      and "closure63d_bluetooth_scan_location_and_config_changes"
          in mobile)


# App copies stay in template sync with the sources.
def transform(src, app_id, scheme, display):
    jni = app_id.replace("_", "_1").replace(".", "_")
    out = src
    for a, b in [
        ("Java_com_yev_tasks_", f"Java_{jni}_"),
        ("com/yev/tasks", app_id.replace(".", "/")),
        ("com.yev.tasks", app_id),
        ("yevtasks://app", f"{scheme}://app"),
        ("yev_tasks_backup", f"{scheme}_backup"),
        ("yev_tasks_state.txt", "yev_state.txt"),
        ("yev-tasks.txt", f"{scheme}.txt"),
        ("yev_tasks.yev", "main.yev"),
        ('"/tasks/open"', '"/open"'),
        ('"/tasks/done"', '"/done"'),
        ('"/tasks"', '"/"'),
        ("إشعارات التذكير مفعّلة", "Notifications are on"),
        ("المتبقية", "Open"),
        ("المنجزة", "Done"),
        ("مشاركة المهام", "Share"),
        ("مشاركة ملف", "Share file"),
        ("تطبيق خارجي", display),
    ]:
        out = out.replace(a, b)
    return out


for name, app_id, scheme, display in (
        ("external-app", "com.yev.external", "external-app", "تطبيق خارجي"),
        ("external-app", "com.yev.external", "external-app",
         "تطبيق خارجي")):
    pkg = app_id.replace(".", "/")
    pairs = [
        ("android/yev_android_bridge.c",
         f"apps/{name}/android/yev_android_bridge.c"),
        ("android/yev_android_logic.h",
         f"apps/{name}/android/yev_android_logic.h"),
    ]
    for f in ("YevActivity.java", "YevA11yTree.java",
              "YevFileProvider.java", "YevShareProvider.java",
              "YevHardwareSessions.java", "YevLauncher.java",
              "YevSessionPolicy.java"):
        pairs.append(
            (f"android/java/com/yev/tasks/{f}",
             f"apps/{name}/android/java/{pkg}/{f}"))
    for src_rel, dst_rel in pairs:
        check(f"{dst_rel} in template sync",
              transform(read(src_rel), app_id, scheme,
                        display) == read(dst_rel))


def find_tool(name, extra_globs):
    found = shutil.which(name)
    if found:
        return pathlib.Path(found)
    home = pathlib.Path.home()
    for pattern in extra_globs:
        for cand in sorted(home.glob(pattern),
                           reverse=True):
            if cand.is_file():
                return cand
    return None


with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    # Host logic test (incl. os-change cases) passes.
    exe = str(tmp / "test_android_logic")
    build = subprocess.run(
        ["gcc", "-Wall", "-Wextra", "-Werror", "-O1",
         "-o", exe, str(ROOT / "android/tests/"
                        "test_android_logic.c")],
        capture_output=True, text=True)
    check("host logic test compiles", build.returncode == 0)
    if build.returncode == 0:
        run = subprocess.run([exe], capture_output=True,
                             text=True)
        check("host logic test passes",
              run.returncode == 0
              and "ANDROID LOGIC HOST TEST PASSED"
              in run.stdout)
        for line in run.stdout.splitlines():
            if "CHECKS" in line or "os " in line:
                print("   " + line)

    javac = find_tool("javac",
                      ["Android/jdk-*/bin/javac"])
    java = find_tool("java", ["Android/jdk-*/bin/java"])
    sdk = pathlib.Path.home() / "Android/sdk"
    android_jar = sdk / "platforms/android-34/android.jar"
    if javac and android_jar.exists():
        classes = tmp / "classes"
        classes.mkdir()
        sources = [str(p) for p in sorted(
            (ROOT / "android/java/com/yev/tasks")
            .glob("*.java"))]
        build = subprocess.run(
            [str(javac), "-encoding", "UTF-8",
             "-cp", str(android_jar),
             "-d", str(classes)] + sources,
            capture_output=True, text=True)
        check("java shim compiles vs android-34",
              build.returncode == 0)
        if build.returncode != 0:
            print(build.stderr[-2000:])
        # Pure-Java host tests (a11y bounds, policy).
        host_classes = tmp / "host-classes"
        host_classes.mkdir()
        build = subprocess.run(
            [str(javac), "-encoding", "UTF-8",
             "-d", str(host_classes),
             str(ROOT / "android/java/com/yev/tasks/"
                 "YevA11yTree.java"),
             str(ROOT / "android/java/com/yev/tasks/"
                 "YevSessionPolicy.java"),
             str(ROOT / "android/tests/"
                 "YevA11yTreeTest.java"),
             str(ROOT / "android/tests/"
                 "YevSessionPolicyTest.java")],
            capture_output=True, text=True)
        check("java host tests compile",
              build.returncode == 0)
        if build.returncode == 0 and java:
            for cls, marker in (
                    ("com.yev.tasks.YevA11yTreeTest",
                     "A11Y TREE HOST TEST PASSED"),
                    ("com.yev.tasks.YevSessionPolicyTest",
                     "SESSION POLICY JAVA TEST PASSED")):
                run = subprocess.run(
                    [str(java), "-cp", str(host_classes),
                     cls],
                    capture_output=True, text=True)
                check(f"{cls} passes",
                      run.returncode == 0
                      and marker in run.stdout)
                for line in run.stdout.splitlines():
                    if "CHECKS" in line:
                        print("   " + line)
    else:
        print("note: javac/android.jar not found; "
              "javac check skipped")

    # Bridge compiles with NDK clang, both ABIs, API 21.
    ndk_bin = None
    ndk_root = sdk / "ndk"
    if ndk_root.is_dir():
        for cand in sorted(ndk_root.glob(
                "*/toolchains/llvm/prebuilt/*/bin"),
                reverse=True):
            ndk_bin = cand
            break
    if ndk_bin is not None:
        for abi in ("aarch64", "x86_64"):
            clang = ndk_bin / f"{abi}-linux-android21-clang"
            build = subprocess.run(
                [str(clang), "-O2", "-Wall", "-Wextra",
                 "-Werror", "-fstack-protector-strong",
                 "-D_FORTIFY_SOURCE=2", "-c",
                 str(ROOT / "android/yev_android_bridge.c"),
                 "-o", str(tmp / f"bridge-{abi}.o")],
                capture_output=True, text=True)
            check(f"bridge compiles {abi} API21 -Werror",
                  build.returncode == 0)
            if build.returncode != 0:
                print(build.stderr[-2000:])
    else:
        print("note: NDK not found; bridge compile skipped")

    # Theme resources link (values vs values-night).
    aapt2 = None
    bt = sdk / "build-tools"
    if bt.is_dir():
        for cand in sorted(bt.glob("*/aapt2"),
                           reverse=True):
            aapt2 = cand
            break
    if aapt2 and android_jar.exists():
        compiled = tmp / "compiled-res"
        compiled.mkdir()
        res_files = [str(p) for p in sorted(
            (ROOT / "apps/external/android/res")
            .rglob("*.xml"))]
        build = subprocess.run(
            [str(aapt2), "compile", "-o", str(compiled)]
            + res_files,
            capture_output=True, text=True)
        check("aapt2 compile external-app res",
              build.returncode == 0)
        if build.returncode == 0:
            flat = [str(p) for p in sorted(
                compiled.glob("*.flat"))]
            build = subprocess.run(
                [str(aapt2), "link", "-o",
                 str(tmp / "c63.apk"), "-I",
                 str(android_jar), "--manifest",
                 str(ROOT / "apps/external/android/"
                     "AndroidManifest.xml"),
                 "--min-sdk-version", "21",
                 "--target-sdk-version", "34"] + flat,
                capture_output=True, text=True)
            check("aapt2 link external-app manifest+res",
                  build.returncode == 0)
            if build.returncode != 0:
                print(build.stderr[-2000:])
            else:
                dump = subprocess.run(
                    [str(aapt2), "dump", "resources",
                     str(tmp / "c63.apk")],
                    capture_output=True, text=True)
                check("YevTheme has night variant",
                      "style/YevTheme" in dump.stdout
                      and "(night) (style)" in dump.stdout)
    else:
        print("note: aapt2 not found; res link skipped")

print(f"closure63-d checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
