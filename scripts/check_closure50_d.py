#!/usr/bin/env python3
"""Closure50-d: runtime/Android engine robustness, round 2.

Verified defects fixed (see docs/closure50-d.md):
1. on_pause/on_stop/on_destroy joined the sensor thread on
   the main thread (ANR behind the bridge mutex; double
   pthread_join racing a bridge-thread refresh).
2. g.mutex held across ANativeWindow_lock/blit/post: a
   blocked lock froze lifecycle/a11y/JNI and prevented
   on_window_destroyed from abandoning the surface.
3. Unbounded input drain + sensor callback: an event flood
   starved rendering and the bridge running check, so
   on_destroy's join blocked the main thread.
4. Concurrent secure backup/restore (handle_flags runs on
   several threads) raced the same fixed .tmp file.
5. Main-thread whole-buffer per-pixel fill in
   on_window_created; letterbox bars likewise.
6. Java pushOsSettings did Settings-provider IPCs before
   its unchanged-tuple dedup, on every insets frame.
7. mobile_tools collectors recursed through symlinked
   dirs unbounded: a symlink cycle hung the build.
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

# 1. Sensor stop deferred; only bridge joins/starts.
check("sensor stop requested, not joined, on pause/stop",
      bridge.count("request_sensor_stop();") >= 3
      and "yev_sensor_lifecycle_decide(" in bridge
      and "yev_sensor_lifecycle_decide(" in logic)
pause = bridge.split("static void on_pause")[1].split("}")[0]
stop = bridge.split("static void on_stop")[1].split("}")[0]
check("on_pause/on_stop do not join sensors",
      "stop_sensors" not in pause and "stop_sensors" not in stop)
check("bridge exit reaps sensor thread",
      "reap the sensor thread here" in bridge)
check("refresh restarts a stopping sensor thread",
      "g.sensor_thread_started && g.sensors_running" in bridge)

# 2. Render releases mutex around window lock/blit.
render = bridge.split("static void render_locked(void) {")[1] \
    .split("/* ---------- input")[0]
check("frame rooted in slot 2 while unlocked",
      "g.gc_root_box[2] = frame;" in render
      and "g.gc_root_box[2] = NULL;" in render)
check("window ref-held across unlocked blit",
      "ANativeWindow_acquire(window);" in render
      and "ANativeWindow_release(window);" in render)
check("mutex released before ANativeWindow_lock",
      render.index("pthread_mutex_unlock(&g.mutex);")
      < render.index("ANativeWindow_lock(window"))
check("dirty/blocked applied only for live window",
      "if (g.window == window)" in render)
check("lock failure retries on heartbeat",
      "want_blocked = 1;" in render and "!posted" in render)

# 3. Bounded drains + backlog poll.
check("input drain bounded with backlog",
      "YEV_INPUT_DRAIN_BUDGET" in bridge
      and "g.input_backlog = 1;" in bridge
      and "YEV_INPUT_DRAIN_BUDGET" in logic)
check("sensor callback bounded",
      "YEV_SENSOR_DRAIN_BUDGET" in bridge
      and "YEV_SENSOR_DRAIN_BUDGET" in logic)
check("poll immediate on input backlog (policy)",
      "if (input_backlog) return 0;" in logic)

# 4. Secure mutex; follow-up flags after release.
check("secure backup/restore serialised",
      "pthread_mutex_lock(&g.secure_mutex);" in bridge
      and "secure_backup_write_locked" in bridge
      and "secure_restore_read_locked" in bridge
      and "pthread_mutex_init(&g.secure_mutex" in bridge)
restore_wrap = bridge.split(
    "static int secure_restore_read(void) {")[1].split("}")[0]
check("restore flags handled after secure_mutex release",
      restore_wrap.index("pthread_mutex_unlock(&g.secure_mutex);")
      < restore_wrap.index("handle_flags(flags);"))

# 5. Fast solid fill; no per-pixel whole-buffer main fill.
check("packed-pixel row fill",
      "closure50-d: the old" in bridge
      # closure51-d removed the main-thread whole-buffer
      # fill in on_window_created entirely (ANativeWindow_
      # lock ANR); buffer_fill_rect remains for letterbox.
      and "buffer_fill_rect(&buffer, 0, 0," in bridge
      and "closure51-d: do NOT lock/fill" in bridge)

# 6. Java OS-bits cache.
check("OS bits cached between insets frames",
      "cachedOsBitsAtMs" in java
      and "pushOsSettings(false)" in java
      and "pushOsSettings(true)" in java)

# 7. mobile_tools collectors.
check("collectors skip symlinked dirs, depth-capped",
      "fn is_real_dir" in mobile
      and "collect_source_files_depth" in mobile
      and "collect_files_depth" in mobile
      and "collectors_do_not_follow_symlink_cycles" in mobile)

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
            if "closure50" in line or "backlog" in line \
                    or "drain" in line or "lifecycle decide" \
                    in line or "CHECKS" in line:
                print("   " + line)

print(f"closure50-d checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
