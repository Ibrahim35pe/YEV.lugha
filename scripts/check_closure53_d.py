#!/usr/bin/env python3
"""Closure53-d: runtime/Android quality, round 5.

Verified defects fixed (see docs/closure53-d.md):
1. Bridge window/input-queue lifecycle: replaced window
   released twice (created-replacement + destroyed),
   destroy without window-destroyed leaked the acquire
   ref, replaced input queue never detached from the
   looper before the framework freed it.
2. Permission state raced across threads (plain ints);
   secure backup rename not directory-fsynced, managed
   plaintext byte[] copies not overwritten, restore
   GetByteArrayRegion exception handed uninitialised
   heap to YEV as restored state.
3. Input: empty motion event read pointer 0; held
   BACK/ENTER/TAB auto-repeat navigated repeatedly.
4. AArch64 spawn ignored pthread_attr_setstacksize
   failure (silent 1 MiB stack).
5. Java shim: import zero-read delivery missed the
   destroyed guard; share-file name/symlink rules;
   a11y cache stale after TalkBack off->on and forced
   tree regeneration on every TalkBack query.
6. YevA11yTree: duplicate indices, parent cycles,
   unclamped bounds (Rect overflow), O(n^2) byIndex,
   default-locale search. Providers ignored projection;
   YevFileProvider accepted NUL/control names.
7. HardwareSessions: stale camera/location/biometric/
   bluetooth/NFC/sensor callbacks clobbered or delivered
   against new sessions; location provider-existence
   crash + coarse-grant GPS fallback; unguarded
   AudioTrack pause/resume, MediaPlayer IllegalState,
   clipboard binder-size crash, vibrate/sensor/video/
   picker argument crashes.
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
java = read("android/java/com/yev/tasks/YevActivity.java")
tree = read("android/java/com/yev/tasks/YevA11yTree.java")
hw = read("android/java/com/yev/tasks/"
          "YevHardwareSessions.java")
fp = read("android/java/com/yev/tasks/YevFileProvider.java")
sp = read("android/java/com/yev/tasks/YevShareProvider.java")
a64 = read("runtime/yev_rt_aarch64.s")

# 1. Window / input-queue lifecycle exactly-once.
check("window destroyed releases only live window",
      "int was_live = g.window == window;" in bridge
      and "if (was_live) ANativeWindow_release(window);"
      in bridge)
check("destroy releases live window",
      "ANativeWindow* live_window = g.window;" in bridge
      and "if (live_window) ANativeWindow_release(live_window);"
      in bridge)
created = bridge.split(
    "static void on_input_queue_created")[1].split(
    "static void on_input_queue_destroyed")[0]
check("replaced input queue detached under input_mutex",
      "AInputQueue_detachLooper(g.input_queue);" in created
      and created.index("pthread_mutex_lock(&g.input_mutex);")
      < created.index("AInputQueue_detachLooper"))

# 2. Permission atomics + secure storage.
check("permission state atomic",
      "_Atomic int pending_permission;" in bridge
      and "_Atomic int perm_known_code;" in bridge
      and "atomic_init(&g.pending_permission, 0);" in bridge)
check("secure backup directory fsync after rename",
      "O_RDONLY | O_DIRECTORY" in bridge)
check("secure plaintext copies overwritten",
      bridge.count("closure53-d: the Java byte[]") == 1
      and "overwrite the managed plaintext copy" in bridge)
check("restore copy exception fails closed",
      "int copy_failed = jni_clear_exception(env);" in bridge)

# 3. Input guards.
check("empty motion event guarded",
      "AMotionEvent_getPointerCount(event) == 0" in bridge)
check("held BACK/ENTER/TAB repeat ignored",
      "AKeyEvent_getRepeatCount(event) > 0" in bridge)

# 4. AArch64 spawn stack size checked.
check("aarch64 setstacksize checked",
      "b.ne .La64_spawn_attr_fail" in a64
      and ".La64_spawn_attr_fail:" in a64)

# 5. Java shim.
check("import zero-read delivery guarded",
      "nativeFileResult(1,\n                            OUTCOME_NOT_FOUND"
      not in java
      and java.count("deliverFileResult(1,") >= 5)
check("share-file canonical containment",
      "getCanonicalFile()" in java
      and 'name.contains("..")' not in java)
check("a11y cache invalidated even when off + TTL",
      java.index("cachedTree = null;")
      < java.index("if (!accessibilityEnabled()) {\n"
                     "            return;\n        }\n"
                     "        runOnUiThread")
      and "now - cachedTreeAtMs > 250" in java
      and "tree(true).root()" not in java)

# 6. A11yTree + providers.
check("a11y tree dup/cycle/clamp/index/locale",
      "byIndexMap" in tree
      # closure55-d: the O(n^2) per-node ancestor walk
      # ("boolean cycle = false;") became one O(n)
      # marking pass; same detach semantics, host-tested
      # below and in check_closure55_d.py.
      and "java.util.Set<Integer> proven" in tree
      and "clamp(node.x, -100000, 100000)" in tree
      # closure60-d: locale-independent regionMatches
      # replaced Locale.ROOT lowercasing (allocations)
      and "regionMatches(true" in tree
      and "tree.nodes.size() >= 8192" in tree)
check("providers honour projection",
      # closure54-d sanitises empty/null projections
      # before the same default-columns fallback.
      "kept.isEmpty() ? null" in fp
      and "kept.isEmpty() ? null" in sp)
check("file provider rejects control names",
      "c < 32 || c == 127" in fp
      and "name.length() > 255" in fp)

# 7. HardwareSessions stale-callback + argument guards.
check("camera stale disconnect/error guarded",
      hw.count("generation\n                                    "
               "!= cameraGeneration") == 3)
check("preview session failure closes session",
      "session.close();\n                                "
      "if (captureSession == session)" in hw)
check("location provider existence + coarse fallback",
      "boolean fineGranted" in hw
      and "catch (IllegalArgumentException e) {\n"
          "            provider = null;" in hw
      and "locationListener == self[0]" in hw)
check("biometric identity guard",
      hw.count("biometricCancel == mine[0]") == 4  # +54-d catch
      and "prompt.authenticate(mine[0], executor," in hw)
check("bluetooth/nfc/sensor stale guards",
      "scanCallback != scanSelf[0]" in hw
      and "nfcSession == session" in hw
      and "sensorListener == sensorSelf[0]" in hw)
check("playback/clipboard/vibrate/sensor/video guards",
      "audioTrack.pause();" in hw
      and hw.count("catch (IllegalStateException ignored)")
      >= 4
      and "text.length() > 512 * 1024" in hw
      and "patternMs.length > 1000" in hw
      and "delayUs < 0 ? 200000 : delayUs" in hw
      and "catch (RuntimeException e) {\n"
          "            // Too-short recording" in hw
      and "if (cap > 1)" in hw)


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
            ("android/java/com/yev/tasks/YevA11yTree.java",
             f"apps/{name}/android/java/{pkg}/"
             "YevA11yTree.java"),
            ("android/java/com/yev/tasks/"
             "YevFileProvider.java",
             f"apps/{name}/android/java/{pkg}/"
             "YevFileProvider.java"),
            ("android/java/com/yev/tasks/"
             "YevShareProvider.java",
             f"apps/{name}/android/java/{pkg}/"
             "YevShareProvider.java")):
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

    # A11yTree host behaviour: duplicate index, parent
    # cycle, bounds clamp (pure Java, no Android imports).
    javac = shutil.which("javac")
    if not javac:
        candidate = (pathlib.Path.home()
                     / "Android/jdk-17.0.21.1+2/bin/javac")
        javac = str(candidate) if candidate.exists() else None
    if javac:
        test_src = pathlib.Path(tmp) / "TreeCheck.java"
        test_src.write_text(
            "import com.yev.tasks.YevA11yTree;\n"
            "public class TreeCheck {\n"
            "  static void eq(long a, long b, String m) {\n"
            "    if (a != b) throw new AssertionError(m);\n"
            "  }\n"
            "  public static void main(String[] args) {\n"
            "    String enc =\n"
            "      \"0|-1|0|15|root|| |1|0|0|100|100|0|0\\n\"\n"
            "      + \"1|2|1|2|a|||1|0|0|10|10|0|0\\n\"\n"
            "      + \"2|1|2|2|b|||1|0|0|10|10|0|0\\n\"\n"
            "      + \"1|0|3|2|dup|||1|0|0|10|10|0|0\\n\"\n"
            "      + \"3|0|4|2|big|||1|2147483000|0|"
            "2147483000|10|0|0\\n\";\n"
            "    YevA11yTree t = YevA11yTree.parse(enc);\n"
            "    eq(t.size(), 4, \"dup skipped\");\n"
            "    eq(t.byIndex(1).parent, -1, \"cycle cut\");\n"
            "    eq(t.byIndex(3).x, 100000, \"x clamped\");\n"
            "    eq(t.byIndex(3).w, 100000, \"w clamped\");\n"
            "    System.out.println(\"TREE CHECK PASSED\");\n"
            "  }\n"
            "}\n")
        classes = pathlib.Path(tmp) / "classes"
        classes.mkdir()
        built = subprocess.run(
            [javac, "-encoding", "UTF-8", "-d", str(classes),
             str(ROOT / "android/java/com/yev/tasks/"
                 "YevA11yTree.java"),
             str(test_src)],
            capture_output=True, text=True)
        check("a11y tree host test compiles",
              built.returncode == 0)
        if built.returncode == 0:
            java_bin = str(pathlib.Path(javac).parent
                           / "java")
            run = subprocess.run(
                [java_bin, "-cp", str(classes), "TreeCheck"],
                capture_output=True, text=True)
            check("a11y tree dup/cycle/clamp behaviour",
                  run.returncode == 0
                  and "TREE CHECK PASSED" in run.stdout)
    else:
        print("note: javac not found; tree host test skipped")

print(f"closure53-d checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
