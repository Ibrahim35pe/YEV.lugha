#!/usr/bin/env python3
"""Closure52-d: runtime/Android quality, round 4.

Verified defects fixed (see docs/closure52-d.md):
1. Clone spawn (both x86-64 runtimes) never released the
   8 MiB task stack: every spawn/join leaked it (measured
   VmSize 5.5 GiB after 3000 spawn/joins). Child munmaps
   its own stack after publishing done; clone failure
   munmaps in the parent; guard page below the stack.
2. Crash handler in-handler flag was a plain global: a
   real crash concurrent with a handled ART implicit
   check died unrecorded (no record, no chaining) and
   the record could be cleared by the other thread.
   Atomic claim now; crash_install no longer rewrites
   the path or closes the fd under a racing handler.
3. Sensor thread had no alt stack (crash handler ran on
   the exhausted stack); cold-start deep-link URI was
   strdup'd unbounded; px_to_dp cast NaN/Inf/huge floats
   to int (UB); yev_string_dup trusted len unbounded.
4. Pending route/shared/OS slots accessed unlocked from
   shim/main threads (double-free / torn tuple races).
5. Java: export truncated the destination before fetching
   the text; shared-text/a11y set-text copied unbounded
   before native caps; worker error paths delivered from
   destroyed instances; launcher extras unparcel crashed
   it and its crash dialog leaked on rotation.
6. HardwareSessions: stale playback callbacks could
   start() a released MediaPlayer / deliver for a new
   playback; partial AudioTrack.write never delivered;
   second biometric start orphaned the first prompt;
   Bluetooth/NFC/vibrate/video argument/state exceptions
   crashed instead of returning outcomes.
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
launcher = read("android/java/com/yev/tasks/YevLauncher.java")
hw = read("android/java/com/yev/tasks/"
          "YevHardwareSessions.java")

# 1. Clone spawn stack release + guard, both x86 runtimes.
for rel in ("runtime/yev_rt.s", "runtime/yev_rt_syscall.s"):
    rt = read(rel)
    check(f"{rel} spawn stack munmap + guard",
          "8392704" in rt
          and ".Lw6_spawn_stack_fail" in rt
          and "mov r13, [rsp - 24]" in rt
          and "release our own stack" in rt
          and rt.count("mov rax, 11") >= 2)

# 2. Crash handler claim; install does not race handler.
check("crash handler atomic claim",
      "_Atomic int crash_claimed" in bridge
      and "crash_claim()" in bridge
      and "crash_in_handler" not in bridge)
check("crash_install keeps path/fd stable",
      "strcmp(crash_path, wanted)" in bridge
      and "if (crash_fd < 0)" in bridge)
check("crash_write_message claims",
      bridge.count("(void)crash_claim();") == 1)

# 3. Sensor altstack, capped cold URI, px clamp, dup cap.
check("sensor thread alt stack",
      "sensor_altstack" in bridge)
check("cold-start URI capped",
      "rejected oversized cold-start URI" in bridge)
check("px_to_dp finite clamp",
      "px != px" in bridge and "100000.0f" in bridge)
check("yev_string_dup capped",
      "seq->len > 64 * 1024 * 1024" in bridge)

# 4. Pending slots under mutex.
check("pending slots under mutex",
      bridge.count("closure52-d: the pending slots") == 1
      and "take the pending tuple/slots under the" in bridge
      and "pending slots freed under the mutex" in bridge)
warm = bridge.split("YevActivity_nativeWarmIntent")[1].split(
    "nativePermissionResult")[0]
check("warm intent rechecks app under lock",
      warm.index("pthread_mutex_lock(&g.mutex);")
      < warm.index("free(g.pending_route);"))

# 5. Java shim.
export = java.split("private void exportToUri")[1].split(
    "// ---- edge-to-edge")[0]
check("export fetches text before truncating",
      export.index("nativeExportText()")
      < export.index(".openOutputStream(uri"))
check("shared text length checked before copy",
      "text.length() <= 100000" in java
      and "uri.length() > 100000" in java)
check("worker delivery destroyed-guarded + daemon",
      "deliverFileResult" in java
      and java.count("worker.setDaemon(true);") == 2
      and "nativeFileResult(1, OUTCOME_NOT_FOUND" not in java
      and "nativeFileResult(2, OUTCOME_NOT_FOUND" not in java)
check("a11y set-text guarded + capped",
      "text.length() > FILE_MAX_BYTES" in java)
check("launcher extras guard + dialog dismiss + once",
      "catch (RuntimeException e)" in launcher
      and "crashDialog.dismiss()" in launcher
      and "if (proceeded)" in launcher)

# 6. HardwareSessions.
check("playback generation guard",
      "playbackGeneration" in hw
      and hw.count("generation == playbackGeneration") >= 3
      and "generation != playbackGeneration" in hw)
check("partial AudioTrack write is an error",
      "written != samples.length" in hw)
check("biometric busy + arg guard",
      "if (biometricCancel != null)" in hw
      and "negativeText.isEmpty()" in hw)
check("bluetooth/nfc/vibrate/video guards",
      "Bluetooth turned off between" in hw
      and "OUT_PERMISSION_DENIED" in hw
      and "Activity not resumed: enableReaderMode" in hw
      and "amplitude > 255" in hw
      # closure60-d widened the video guard with caps
      and "bitRate <= 0 || bitRate > 100000000" in hw)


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
             "YevHardwareSessions.java"),
            ("android/java/com/yev/tasks/YevLauncher.java",
             f"apps/{name}/android/java/{pkg}/"
             "YevLauncher.java")):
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
    # Both x86-64 runtimes assemble.
    for rel in ("runtime/yev_rt.s",
                "runtime/yev_rt_syscall.s"):
        asm = subprocess.run(
            ["gcc", "-c", str(ROOT / rel),
             "-o", str(pathlib.Path(tmp) / "rt.o")],
            capture_output=True, text=True)
        check(f"{rel} assembles", asm.returncode == 0)

print(f"closure52-d checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
