#!/usr/bin/env python3
"""Closure58-d: runtime/Android quality, round 10.

Verified defects fixed (see docs/closure58-d.md):
1. Cold-start/pending deliveries in ANativeActivity_onCreate
   discarded their flag words (warm path honours them), and
   the intent URI was re-delivered on recreation
   (saved_state ignored), re-navigating the deep link after
   process-death restore.
2. Pre-API-33 notifications: request fabricated "granted",
   poll read the nonexistent POST_NOTIFICATIONS permission
   as not-asked. Now areNotificationsEnabled() (API 24+,
   AppOps OP_POST_NOTIFICATION on 21-23) is the truth;
   unknown syncs/delivers nothing.
3. YevActivity.yevAnnounce had no destroyed check and no
   cap; yevA11yChanged posted on a destroyed host;
   import/export OOM killed the process instead of a
   named outcome.
4. YevLauncher.proceed forwarded only extras: action,
   data URI, type, categories and URI-grant flags were
   dropped, losing an explicit VIEW/SEND addressed to it.
5. YevHardwareSessions: pre-31 BLE scan checked neither
   BLUETOOTH_ADMIN nor the location grant results need;
   vibrate() silently dropped length-mismatched
   amplitudes; activeKinds missed camera-opening /
   biometric / NFC; BiometricPrompt.Builder.build()
   threw uncaught.
6. mobile_tools template entry name was spliced raw into
   comments; a newline broke out of the shim's // line
   comment into Java code.
"""
import pathlib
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
launcher = read("android/java/com/yev/tasks/YevLauncher.java")
hw = read("android/java/com/yev/tasks/YevHardwareSessions.java")
mobile = read("src/mobile_tools.rs")

# 1. Cold flags + saved_state guard.
check("cold-start flags accumulated and handled",
      "int64_t cold_flags = 0;" in bridge
      and "if (cold_flags) handle_flags(cold_flags);"
      in bridge
      and "cold_flags |= _YEVyev__android__os__settings("
      in bridge
      and "cold_flags |=" in bridge)
check("intent URI not re-delivered on recreation",
      "char* uri = saved_state ? NULL" in bridge)

# 2. Pre-33 notification truth.
check("logic header pre33 decision present",
      "yev_notif_pre33_state" in logic
      and "yev_notif_pre33_result" in logic)
check("bridge reads areNotificationsEnabled + AppOps",
      '"areNotificationsEnabled"' in bridge
      and '"checkOpNoThrow"' in bridge
      and "yev_notif_pre33_result(enabled >= 0" in bridge
      and "yev_notif_pre33_state(enabled >= 0" in bridge)
pre33 = bridge.split("sdkVersion < 33) {", 1)[1] \
    .split("JNIEnv* env = jni_env();", 1)[0]
check("no fabricated pre33 grant remains",
      "permission__result(g.app, 1)" not in pre33
      and "permission__result(g.app,\n"
          "                                                   result)"
      in pre33)

# 3. Shim announce/a11y/OOM.
check("announce destroyed check + surrogate-safe cap",
      "if (destroyed || message == null" in activity
      and "text.charAt(end - 1)" in activity)
check("a11y change destroyed checks",
      "if (destroyed || a11yChangePending" in activity
      and "if (destroyed || a11yHost == null)" in activity)
check("import/export OOM named outcome",
      # closure61-d: export OOM got its own catch
      # (TOO_BIG, matching import) instead of the
      # combined IOException|Runtime|OOM catch.
      activity.count("catch (OutOfMemoryError e)") >= 2)

# 4. Launcher forwarding.
check("launcher forwards action/data/type/categories/grants",
      "intent.setAction(incoming.getAction())" in launcher
      and "intent.setDataAndType(incoming.getData(),"
      in launcher
      and "intent.addCategory(category)" in launcher
      and "FLAG_GRANT_READ_URI_PERMISSION" in launcher)

# 5. Hardware sessions.
check("pre31 BLE admin + location checks",
      "Manifest.permission\n                    .BLUETOOTH_ADMIN"
      in hw
      and "targetSdkVersion" in hw
      and "ACCESS_FINE_LOCATION" in hw)
check("vibrate amplitude mismatch refused",
      "amplitudes.length != patternMs.length" in hw)
check("activeKinds covers opening/biometric/nfc",
      "camera != null || cameraOpening" in hw
      and 'kinds.add("biometric")' in hw
      and 'kinds.add("nfc")' in hw)
check("biometric build guarded",
      "build() validation (title /" in hw)

# 6. mobile_tools entry name.
check("template entry name sanitised + unit test",
      "fn template_entry_name" in mobile
      and "closure58d_template_entry_name" in mobile
      and "let entry_name = template_entry_name(&cfg.entry);"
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

with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    # Host logic test (incl. pre33 cases) passes.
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
            if "CHECKS" in line or "pre33" in line:
                print("   " + line)

    # Whole Java shim compiles against android-34.
    sdk = pathlib.Path.home() / "Android/sdk"
    android_jar = sdk / "platforms/android-34/android.jar"
    if android_jar.exists():
        classes = tmp / "classes"
        classes.mkdir()
        sources = [str(p) for p in sorted(
            (ROOT / "android/java/com/yev/tasks")
            .glob("*.java"))]
        build = subprocess.run(
            ["javac", "-encoding", "UTF-8",
             "-cp", str(android_jar),
             "-d", str(classes)] + sources,
            capture_output=True, text=True)
        check("java shim compiles vs android-34",
              build.returncode == 0)
        if build.returncode != 0:
            print(build.stderr[-2000:])
    else:
        print("note: android.jar not found; "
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

print(f"closure58-d checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
