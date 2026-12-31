#!/usr/bin/env python3
"""Closure56-d: runtime/Android quality, round 8.

Verified defects fixed (see docs/closure56-d.md):
1. list_resize(n >= 2^61): n*8 wrapped, realloc(0)
   succeeded, cap became n and the fill loop wrote
   through the heap (verified hang on host). Guarded
   above 2^39 elements in all three runtimes, like
   list_push cap doubling above 2^38.
2. realloc copied byte-at-a-time in all three
   runtimes: every list growth (megabyte frame pixel
   lists) was a multi-ms stall. memcpy now.
3. AArch64 sleep_ms looped on ANY nanosleep failure,
   copying the only-on-EINTR rem timespec back as the
   request. Retries only on EINTR, like x86-64.
4. HardwareSessions called API 23/26/28/29 surface
   unguarded (AudioTrack.Builder, VibrationEffect,
   BiometricManager/Prompt, getMainExecutor) with
   minSdk 21: NoClassDefFoundError instead of an
   outcome/fallback on API 21-28. Guarded with
   pre-API fallbacks where one exists.
5. Camera onDisconnected/onError left the capture
   session assigned and open (pipeline leak).
6. Provider projection dedupe was O(n^2) contains()
   on a caller-supplied array, unbounded columns.
   HashSet dedupe, capped at 128.
7. onRequestPermissionsResult did not check the
   request code: any other request's result was
   forwarded as the notification outcome.
8. yev_px_to_dp(INT_MIN) overflowed int before the
   int64 cast (UB). Sensor rate-limit dropped every
   event after a backwards sensor timestamp until
   the new clock epoch caught up; rebases now.
9. mobile_tools strings.xml: an apostrophe app name
   failed aapt2 compile, a backslash was silently
   eaten, interior newline/tab collapsed. Quoted
   when needed (verified aapt2 compile+link+dump).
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
hw = read("android/java/com/yev/tasks/YevHardwareSessions.java")
fp = read("android/java/com/yev/tasks/YevFileProvider.java")
sp = read("android/java/com/yev/tasks/YevShareProvider.java")
a64 = read("runtime/yev_rt_aarch64.s")
x86 = read("runtime/yev_rt.s")
syscall = read("runtime/yev_rt_syscall.s")
mobile = read("src/mobile_tools.rs")

# 1+2. Runtime guards + memcpy realloc, all three.
for name, rt in (("aarch64", a64), ("x86-64", x86),
                 ("syscall", syscall)):
    check(f"{name} list_resize overflow guard",
          "closure56-d: n*8 wrapped" in rt)
    check(f"{name} list_push cap guard",
          "closure56-d: cap doubling" in rt)
    check(f"{name} realloc uses memcpy",
          "closure56-d: byte-at-a-time" in rt
          and ".Lre_copy:" not in rt)
check("aarch64 realloc calls memcpy",
      "mov x2, x9\n    bl memcpy" in a64)
check("x86 realloc calls memcpy@PLT",
      "call memcpy@PLT" in x86.split("yev_rt_realloc:")[1]
      .split(".Lre_free:")[0])
check("syscall realloc calls yev_rt_memcpy",
      "call yev_rt_memcpy" in syscall
      .split("yev_rt_realloc:")[1].split(".Lre_free:")[0])

# 3. AArch64 sleep EINTR-only retry.
check("aarch64 sleep retries only on EINTR",
      "bl yev_rt_errno_location" in a64
      .split("yev_rt_sleep_ms:")[1].split("yev_rt_file_exists")[0]
      and "cmp w0, 4" in a64
      .split("yev_rt_sleep_ms:")[1].split("yev_rt_file_exists")[0])

# 4. HardwareSessions API guards.
check("biometric gated below API 29",
      "Build.VERSION.SDK_INT < 29" in hw)
check("playPcm pre-23 AudioTrack fallback",
      "Build.VERSION.SDK_INT < 23" in hw
      and "AudioManager.STREAM_MUSIC" in hw)
check("vibrate pre-26 pattern fallback",
      "Build.VERSION.SDK_INT < 26" in hw
      and "vibrator.vibrate(patternMs, -1)" in hw)

# 5. Camera session released on disconnect/error.
check("camera session closed on disconnect/error",
      hw.count("captureSession.close();\n"
               "                                captureSession = null;")
      >= 2)

# 6. Provider projection dedupe.
for name, src in (("file", fp), ("share", sp)):
    check(f"{name} provider HashSet dedupe + cap",
          "java.util.HashSet<String> seen" in src
          and "kept.size() < 128" in src
          and "!kept.contains(column)" not in src)

# 7. Permission request code.
check("permission result checks request code",
      "REQUEST_NOTIFICATION = 1001" in activity
      and "requestCode != REQUEST_NOTIFICATION" in activity)

# 8. Logic header fixes + bridge sensor gate.
check("px_to_dp INT_MIN cast order",
      "(-(int64_t)px)" in logic
      and "(int64_t)-px" not in logic)
check("sensor rate gate rebases backwards timestamps",
      "yev_sensor_rate_ok" in logic
      and "yev_sensor_rate_ok(" in bridge)

# 9. strings.xml quoting triggers.
check("android string value quotes apostrophe/backslash",
      "s.contains('\\'')" in mobile
      and "closure56d_android_string_value" in mobile)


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
    # Existing host logic test still passes.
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
            if "CHECKS" in line:
                print("   " + line)

    # Behaviour: px_to_dp(INT_MIN) under UBSan (the old
    # cast order was signed-overflow UB) and the sensor
    # rate gate (backwards timestamp rebases).
    probe = tmp / "probe56.c"
    probe.write_text(
        '#include <limits.h>\n#include <stdio.h>\n'
        '#include "yev_android_logic.h"\n'
        'int main(void) {\n'
        '  int v = yev_px_to_dp(INT_MIN, 1000);\n'
        '  if (v > -2000000000) return 1;\n'
        '  if (yev_px_to_dp(100, 2000) != 50) return 2;\n'
        '  if (yev_px_to_dp(-100, 2000) != -50) return 3;\n'
        '  if (!yev_sensor_rate_ok(0, 5)) return 4;\n'
        '  if (yev_sensor_rate_ok(1000000000LL,\n'
        '        1100000000LL)) return 5;\n'
        '  if (!yev_sensor_rate_ok(1000000000LL,\n'
        '        1200000000LL)) return 6;\n'
        '  if (!yev_sensor_rate_ok(3600000000000LL,\n'
        '        1000000LL)) return 7;\n'
        '  printf("PROBE56 PASSED px=%d\\n", v);\n'
        '  return 0;\n}\n')
    exe2 = str(tmp / "probe56")
    build = subprocess.run(
        ["gcc", "-Wall", "-Wextra", "-Werror", "-O1",
         "-fsanitize=undefined", "-fno-sanitize-recover=all",
         "-I", str(ROOT / "android"), "-o", exe2,
         str(probe)], capture_output=True, text=True)
    check("logic probe compiles (UBSan)",
          build.returncode == 0)
    if build.returncode == 0:
        run = subprocess.run([exe2], capture_output=True,
                             text=True)
        for line in run.stdout.splitlines():
            print("   " + line)
        check("px_to_dp INT_MIN + sensor rebase behaviour",
              run.returncode == 0
              and "PROBE56 PASSED" in run.stdout)

    # aapt2: apostrophe / backslash app names compile,
    # link and dump back literal.
    sdk = pathlib.Path.home() / "Android/sdk"
    aapt2 = None
    bt = sdk / "build-tools"
    if bt.is_dir():
        for cand in sorted(bt.glob("*/aapt2"), reverse=True):
            aapt2 = cand
            break
    android_jar = sdk / "platforms/android-34/android.jar"
    if aapt2 and android_jar.exists():
        res = tmp / "res/values"
        res.mkdir(parents=True)
        manifest = tmp / "AndroidManifest.xml"
        manifest.write_text(
            '<manifest xmlns:android='
            '"http://schemas.android.com/apk/res/android"'
            ' package="com.example.x"><application'
            ' android:label="@string/app_name"/></manifest>')
        for label, value, dumped in (
                ("apostrophe name", "\"Bob's App\"",
                 "Bob's App"),
                ("backslash name", '"C:\\\\path"',
                 "C:\\path")):
            (res / "strings.xml").write_text(
                '<?xml version="1.0" encoding="utf-8"?>\n'
                "<resources>\n"
                '    <string name="app_name"'
                f' formatted="false">{value}</string>\n'
                "</resources>\n")
            compiled = str(tmp / "compiled.zip")
            c = subprocess.run(
                [str(aapt2), "compile", "-o", compiled,
                 str(res / "strings.xml")],
                capture_output=True, text=True)
            link = subprocess.run(
                [str(aapt2), "link", "-o",
                 str(tmp / "out.apk"),
                 "-I", str(android_jar),
                 "--manifest", str(manifest), compiled],
                capture_output=True, text=True)
            dump = subprocess.run(
                [str(aapt2), "dump", "resources",
                 str(tmp / "out.apk")],
                capture_output=True, text=True)
            check(f"aapt2 compile+link+dump {label}",
                  c.returncode == 0 and link.returncode == 0
                  and dumped in dump.stdout)
    else:
        print("note: aapt2/android.jar not found; "
              "strings.xml check skipped")

print(f"closure56-d checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
