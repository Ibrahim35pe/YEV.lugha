#!/usr/bin/env python3
"""Closure59-d: runtime/Android quality, round 11.

Verified defects fixed (see docs/closure59-d.md):
1. System dark/RTL change while running (closure58-d
   named remainder): dark/RTL were seeded only at
   create and configChanges delivers uiMode/locale/
   layoutDirection without recreation, so flipping the
   system theme/language never reached YEV. New
   OS-settings bits 64/128 ride the existing push
   (forced fresh on config change + resume); each app
   (tasks/external-app/external-app + the default template)
   applies only on a genuine system change, so
   routine insets pushes never override the user's
   own dark toggle or a persisted choice.
2. The manifest theme was the fixed dark
   Theme.Material.NoActionBar: starting window and
   launcher crash dialog were dark in system light
   mode. Generated values/values-night YevTheme pair.
3. request_notification_permission's already-granted
   path was the one result delivery that did not
   record perm_known_code; a stale denied-forever
   code then swallowed a later revocation in the
   poll as "unchanged".
4. YevA11yTree.parse bounded only valid nodes: a
   malformed-line flood (native copy allows 64 MiB)
   was walked unbounded on the TalkBack binder
   thread, and overlong lines were split/unescaped
   before the spoken-text cap.
5. YevHardwareSessions: null surface/callback was
   discovered asynchronously or as a callback NPE;
   NFC and permission-gated sensors reported
   OUT_ERROR instead of OUT_PERMISSION_DENIED.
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
hw = read("android/java/com/yev/tasks/YevHardwareSessions.java")
mobile = read("src/mobile_tools.rs")
apps = {
    "tasks": read("android/app/yev_tasks.yev"),
    "external-app": read("apps/external/src/main.yev"),
    "external-app": read("apps/external/src/main.yev"),
}

# 1. System dark/RTL bits + apply-on-change.
check("shim reports system dark/rtl bits",
      "OS_SYSTEM_DARK = 64" in activity
      and "OS_SYSTEM_RTL = 128" in activity
      and "Configuration.UI_MODE_NIGHT_YES" in activity
      and "config.getLayoutDirection()" in activity
      and "View.LAYOUT_DIRECTION_RTL" in activity)
check("logic header os bits + decision",
      "YEV_OS_SYSTEM_DARK = 64" in logic
      and "YEV_OS_SYSTEM_RTL = 128" in logic
      and "YEV_OS_KNOWN_MASK = 255" in logic
      and "yev_os_system_change" in logic)
for name, src in apps.items():
    check(f"{name} apply-on-change dark/rtl",
          "const YEV_OS_SYSTEM_DARK: Int = 64;" in src
          and "const YEV_OS_SYSTEM_RTL: Int = 128;" in src
          and "system_dark: Bool," in src
          and "system_rtl: Bool," in src
          and "system_dark: system_dark != 0," in src
          and "system_rtl: rtl != 0," in src
          and "app.os_bits = os_bits & 255;" in src
          and "if sys_dark != app.system_dark {" in src
          and "app.dark = sys_dark;" in src
          and "if sys_rtl != app.system_rtl {" in src
          and "app.rtl = sys_rtl;" in src
          and "routine os push keeps manual dark" in src
          and "system dark off followed" in src
          and "system rtl off followed" in src
          and "system dark+rtl on followed" in src)
check("default template apply-on-change",
      "system_dark: Int," in mobile
      and "os_bits & 64" in mobile
      and "os_bits & 128" in mobile
      and "closure59d_system_dark_rtl_and_theme" in mobile)
check("configChanges delivers uiMode/locale/rtl",
      "uiMode|locale|layoutDirection" in mobile)

# 2. Light/night theme pair.
check("generated manifest uses YevTheme",
      mobile.count("@style/YevTheme") >= 2
      and "android/res/values/themes.xml" in mobile
      and "android/res/values-night/themes.xml" in mobile
      and "Theme.Material.Light.NoActionBar" in mobile)
for rel in ("android/app/AndroidManifest.xml",
            "apps/external/android/AndroidManifest.xml",
            "apps/external/android/AndroidManifest.xml"):
    check(f"{rel} YevTheme",
          "@style/YevTheme" in read(rel)
          and "Theme.Material.NoActionBar" not in read(rel))
for base in ("android/app", "apps/external/android",
             "apps/external/android"):
    check(f"{base} theme res pair",
          "Theme.Material.Light.NoActionBar"
          in read(f"{base}/res/values/themes.xml")
          and "Theme.Material.NoActionBar"
          in read(f"{base}/res/values-night/themes.xml")
          and "Light" not in
          read(f"{base}/res/values-night/themes.xml"))

# 3. perm_known_code recorded on already-granted path.
granted = bridge.split(
    'check_permission(env, "android.permission.'
    'POST_NOTIFICATIONS") == 0) {', 1)[1] \
    .split("handle_flags(flags & "
           "~YEV_FLAG_REQUEST_PERMISSION);", 1)[0]
check("already-granted records known state",
      "g.perm_known_code = 1;" in granted)

# 4. A11y parse bounds.
check("a11y parse line/line-length bounds",
      "++lines > 32768" in a11y
      and ("line.length() > 16384" in a11y
           or "lineEnd - pos > 16384" in a11y))
check("a11y host test bounds cases",
      "malformed flood bounded"
      in read("android/tests/YevA11yTreeTest.java")
      and "overlong line skipped"
      in read("android/tests/YevA11yTreeTest.java"))

# 5. Hardware sessions validation / permission truth.
check("hardware null surface/callback refused",
      hw.count("callback == null") >= 8
      and "surface == null || callback == null" in hw)
check("nfc + gated sensors permission truth",
      "granted(Manifest.permission.NFC)" in hw
      and "Sensor.TYPE_HEART_RATE" in hw
      and "BODY_SENSORS" in hw
      and "Sensor.TYPE_STEP_COUNTER" in hw
      and "ACTIVITY_RECOGNITION" in hw)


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
                 str(tmp / "c59.apk"), "-I",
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
                     str(tmp / "c59.apk")],
                    capture_output=True, text=True)
                check("YevTheme has night variant",
                      "style/YevTheme" in dump.stdout
                      and "(night) (style)" in dump.stdout)
    else:
        print("note: aapt2 not found; res link skipped")

print(f"closure59-d checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
