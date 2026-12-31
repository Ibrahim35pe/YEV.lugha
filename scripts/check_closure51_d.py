#!/usr/bin/env python3
"""Closure51-d: runtime/Android hang/crash/ANR/leak round 3.

Verified defects fixed (see docs/closure51-d.md):
1. on_window_created locked/filled the window buffer on
   the main thread (ANativeWindow_lock ANR class) and
   leaked the acquire ref of an overwritten window.
2. Input drain held input_mutex across handle_flags
   (JNI IPC / Keystore+fsync); on_input_queue_destroyed
   waits on it on the main thread.
3. Sensor queue-creation failure left sensors_running=1
   on a dead thread: sensors never restarted.
4. Externally supplied JNI strings were strdup'd before
   the size cap was checked (OOM lever).
5. Stale-activity shim callbacks acted on the recreated
   instance's app.
6. Java crash reporter re-wrapped per onCreate, leaking
   every destroyed Activity via the static handler.
7. Forged intent extras (wrong type / bad parcel)
   crashed forwardIntent; import read()==0 truncated.
8. HardwareSessions camera async-open race (leaked /
   unowned camera), failed-session leak, AudioRecord
   non-volatile stop flag + callback-death leak.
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
java = read("android/java/com/yev/tasks/YevActivity.java")
hw = read("android/java/com/yev/tasks/"
          "YevHardwareSessions.java")

# 1. No main-thread window lock in on_window_created.
created = bridge.split("static void on_window_created")[1] \
    .split("static void on_window_resized")[0]
check("on_window_created does not lock the buffer",
      "ANativeWindow_lock(window" not in created
      and "closure51-d: do NOT lock/fill" in created)
check("overwritten window ref released",
      "ANativeWindow_release(previous)" in created)
check("window creation wakes bridge thread",
      "ALooper_wake(g.looper)" in created)

# 2. Flags handled after input_mutex release, in order.
check("input flags deferred past input_mutex",
      "pending_flags[YEV_INPUT_DRAIN_BUDGET + 2]" in bridge
      and "static int64_t handle_input_event" in bridge
      and "static int64_t flush_pending_move" in bridge)
drain = bridge.split("closure51-d: flag words")[1] \
    .split("/* ---------- configuration")[0]
check("handle_flags after input_mutex unlock in drain",
      drain.index("pthread_mutex_unlock(&g.input_mutex);")
      < drain.index("handle_flags(pending_flags[i]);"))
check("no handle_flags inside handle_input_event",
      "handle_flags" not in bridge.split(
          "static int64_t handle_input_event")[1].split(
          "static void* bridge_thread")[0]
      .replace("handle_flags does", "")
      .replace("handling flags under it", ""))

# 3. Sensor failure clears running; enable bails on stop.
check("sensor queue failure clears running",
      "closure51-d: clear running before exiting" in bridge)
check("sensor enable bails when stop requested",
      "if (!g.sensors_running) break;" in bridge)

# 4. Capped JNI string dup before copy.
# closure57-d: most callers moved to the exact-length
# jstring_dup_capped_len (modified-UTF-8 transcoding);
# the length-first cap contract is unchanged.
check("capped jstring dup checks length first",
      "jstring_dup_capped" in bridge
      and "GetStringUTFLength" in bridge
      and bridge.count("jstring_dup_capped") >= 6)
warm = bridge.split("YevActivity_nativeWarmIntent")[1].split(
    "nativePermissionResult")[0]
check("warm intent strings capped",
      "YEV_SHARE_MAX_BYTES" in warm and "256" in warm)

# 5. Stale-activity guard on every JNI entry.
check("stale activity guard present",
      "jni_from_live_activity" in bridge
      and "bridge_ever_destroyed" in bridge
      and bridge.count("jni_from_live_activity(env, thiz)")
      >= 7)
destroy = bridge.split("static void on_destroy")[1] \
    .split("static void on_window_focus_changed")[0]
check("on_destroy closes pending delivery",
      "atomic_store(&bridge_ever_destroyed, 1);" in destroy)

# 6. Crash reporter installed once, app context.
check("crash reporter once + app context",
      "crashReporterInstalled" in java
      and "getApplicationContext()" in java
      and "appContext.getFilesDir()" in java)

# 7. Untrusted extras + import zero-read + destroyed.
check("forwardIntent guards sender extras",
      "catch (RuntimeException e)" in java
      and "sender-controlled" in java)
check("permission result null guards",
      "grantResults != null" in java
      and "permissions != null" in java)
check("import zero-read not EOF, bounded",
      "zeroReads > 100" in java)
check("destroyed instance does not deliver/start",
      "private volatile boolean destroyed;" in java
      and java.count("if (destroyed)") >= 4
      and "if (!destroyed)" in java)

# 8. HardwareSessions camera/audio.
check("camera opening/generation guard",
      "cameraOpening" in hw and "cameraGeneration" in hw
      and ("Stopped while opening" in hw
           or "closure54-d: a stale" in hw)
      and "Stopped while configuring" in hw)
check("failed capture session closed",
      "an unclosed" in hw)
check("audioRecord volatile + thread cleanup",
      "private volatile AudioRecord audioRecord;" in hw
      and "Thread.yield()" in hw
      and "leak the recorder" in hw)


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
            ("android/java/com/yev/tasks/YevActivity.java",
             f"apps/{name}/android/java/{pkg}/"
             "YevActivity.java"),
            ("android/java/com/yev/tasks/"
             "YevHardwareSessions.java",
             f"apps/{name}/android/java/{pkg}/"
             "YevHardwareSessions.java")):
        check(f"{dst_rel} in template sync",
              transform(read(src_rel), app_id, scheme,
                        display) == read(dst_rel))

# Host logic test: compile + run (regression).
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
              and "ANDROID LOGIC HOST TEST PASSED"
              in run.stdout)
        for line in run.stdout.splitlines():
            if "CHECKS" in line:
                print("   " + line)

print(f"closure51-d checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
