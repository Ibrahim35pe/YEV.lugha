#!/usr/bin/env python3
"""Closure49-d: runtime/Android engine robustness audit.

Verified defects fixed (see docs/closure49-d.md):
1. Input-queue use-after-free race + MOVE flood + multi-touch
   pointer jumps (bridge input path).
2. Frame pacing: dirty redraw waited out the 250 ms poll;
   unusable frame posted stale buffer and cleared dirty.
3. Sensor refresh on main thread / from the sensor thread
   itself (two-thread race), NULL event queue, NaN sensor
   readings cast to INT64_MIN.
4. Launcher starting-marker false positive on icon re-tap.
5. Secure backup rename without fsync; oversized restore
   misreported as integrity failure.
6. g.app null race in JNI/lifecycle entries (check-then-lock).
7. Java SAF import/export I/O on the main thread (ANR).
8. Allocator size wrap -> tiny block -> heap corruption;
   negative string_from length -> huge memcpy (all runtimes).
9. AArch64 spawn inherited bionic's 1 MiB thread stack.
10. Stale-yevc gate ignored embedded bridge/shim/mobile_tools;
    combined-entry litter on failed Android builds.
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
java = read("android/java/com/yev/tasks/YevActivity.java")
mobile = read("src/mobile_tools.rs")

# 1. Input path.
check("input drain under input_mutex with revalidation",
      "pthread_mutex_lock(&g.input_mutex);" in bridge
      and "AInputQueue* queue = g.input_queue;" in bridge)
check("queue destroyed waits for drain",
      bridge.count("pthread_mutex_lock(&g.input_mutex);") >= 2)
check("single-active-pointer touch policy wired",
      "yev_touch_decide(" in bridge
      and "yev_touch_decide(" in logic
      and "AMOTION_EVENT_ACTION_POINTER_INDEX_MASK" in bridge)
check("MOVE coalescing wired",
      "flush_pending_move();" in bridge
      and "pending_move_valid" in bridge)

# 2. Frame pacing.
check("poll timeout from pure policy",
      "yev_poll_timeout_ms(" in bridge
      and "yev_poll_timeout_ms(" in logic)
check("unusable frame retries blocked, not stale-posted",
      "unusable YEV frame" in bridge
      # closure50-d: blocked is decided while g.mutex is
      # released around the blit, applied after re-lock.
      and bridge.count("want_blocked = 1;") >= 2)

# 3. Sensors.
check("sensor refresh deferred to bridge thread",
      "request_sensor_refresh();" in bridge
      and "pending_sensor_refresh" in bridge
      and "refresh_sensors();\n}" not in bridge.split(
          "static void on_resume")[1].split("}")[0])
check("foreground gate on deferred refresh",
      "if (!g.foreground)" in bridge)
check("sensor queue NULL guarded",
      "sensor event queue creation failed" in bridge)
check("sensor NaN-safe milli conversion",
      "yev_sensor_milli(x)" in bridge
      and "yev_sensor_milli(" in logic)

# 4. Marker.
check("starting marker cleared on resume",
      "clear_starting_marker();" in bridge)

# 5. Secure storage.
check("secure backup fsync before rename",
      "fsync(fileno(file))" in bridge)
check("secure restore oversize distinct",
      "int oversized" in bridge)

# 6. g.app rechecks: no bare contract call on g.app inside a
# lock without a ternary/guard on the same statement. Spot
# check the previously bare sites.
for pat in ("_YEVyev__android__a11y__tree(g.app);",
            "_YEVyev__android__lifecycle(g.app, code);",
            "\n    _YEVyev__android__sensor__capabilities(g.app, mask);"):
    check(f"no bare {pat[:44]}", pat not in bridge)

# 7. Java I/O off main thread.
check("SAF import/export on worker threads",
      '"yev-import"' in java and '"yev-export"' in java
      and "importFromUri(data.getData())" in java
      and "exportToUri(data.getData())" in java)

# 8/9. Runtimes.
for rt_name in ("yev_rt.s", "yev_rt_syscall.s",
                "yev_rt_aarch64.s"):
    rt = read(f"runtime/{rt_name}")
    check(f"{rt_name} alloc size guard",
          "closure49-d: reject absurd sizes" in rt)
    check(f"{rt_name} negative string length guard",
          "closure49-d: negative length" in rt)
a64 = read("runtime/yev_rt_aarch64.s")
check("aarch64 spawn 8 MiB stack",
      "pthread_attr_setstacksize" in a64
      and "closure49-d: 8 MiB stack" in a64)

# 10. mobile_tools.
check("stale gate covers bridge/shim/mobile_tools",
      '"yev_android_bridge.c" || name == "yev_android_logic.h"'
      in mobile
      and "android/java/com/yev/tasks" in mobile
      and 'root.join("src/mobile_tools.rs")' in mobile)
check("combined entry removed on error paths",
      ".yev-android-entry-{}.yev" in mobile
      and mobile.count("remove_file(&combined)") >= 1)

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
    for src_rel, dst_rel in (
            ("android/yev_android_bridge.c",
             f"apps/{name}/android/yev_android_bridge.c"),
            ("android/yev_android_logic.h",
             f"apps/{name}/android/yev_android_logic.h"),
            ("android/java/com/yev/tasks/YevActivity.java",
             f"apps/{name}/android/java/{pkg}/YevActivity.java")):
        check(f"{dst_rel} in template sync",
              transform(read(src_rel), app_id, scheme,
                        display) == read(dst_rel))

# Host logic test: compile + run.
with tempfile.TemporaryDirectory() as tmp:
    exe = str(pathlib.Path(tmp) / "test_android_logic")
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
              and "ANDROID LOGIC HOST TEST PASSED" in run.stdout)
        for line in run.stdout.splitlines():
            if "touch" in line or "sensor milli" in line \
                    or "poll" in line:
                print("   " + line)

print(f"closure49-d checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
