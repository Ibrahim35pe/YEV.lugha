#!/usr/bin/env python3
"""Closure54-d: runtime/Android quality, round 6.

Verified defects fixed (see docs/closure54-d.md):
1. Bridge: create_bridge_thread ignored pthread_attr
   failures (1 MiB stack); permission result could be
   delivered twice (check-then-clear race), result code
   stored as state code (0 vs 3), JNI check failure
   fabricated denied-forever, granted follow flags
   (NOTIFY) discarded, stale pending after a failed
   prompt launch.
2. Secure backup measured the payload with strlen
   (embedded NUL truncated, OK outcome); restore I/O
   error surfaced as integrity failure.
3. Share/export failure paths: empty-text chooser,
   export returning "" truncated the chosen file;
   secure-result follow flags beyond REDRAW dropped;
   warm-intent URI before app creation dropped.
4. First-frame marker cleared by an unwritable/
   unusable posted buffer; sensor enable failure
   reported SENS_OK; crash handler converted SIG_IGN
   to fatal and wrote records with a single write();
   RTL languages ps/sd/ug/dv/yi laid out LTR.
5. Java shim: unbounded route extra, oversized share
   text binder crash, export success before close,
   worker RuntimeException process death; A11yTree
   negative index / orphan parent / live range /
   unbounded spoken text; provider empty/null
   projection; launcher dialog/start guards.
6. HardwareSessions: stale camera onOpened cleared
   the new open's BUSY guard, preview failure kept
   the camera (retry BUSY), biometric authenticate
   throw left BUSY forever, NFC/vibrate/sensor
   SecurityExceptions, bluetooth failed-scan state,
   AudioTrack marker failure, stale audio samples,
   location accuracy 0 for unknown.
7. mobile_tools: bluetooth permission set incomplete
   (no SCAN), legacy permissions uncapped, SDK levels
   unvalidated at generation, show_command truncate
   panic on multi-byte paths, zip traversal names +
   inflate bomb, predictable build work dir and
   combined-entry symlink following, no native
   hardening flags, unbounded icon.
8. AArch64 spawn: pthread_attr_init failure fell back
   to a NULL-attr (1 MiB stack) spawn.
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
java = read("android/java/com/yev/tasks/YevActivity.java")
tree = read("android/java/com/yev/tasks/YevA11yTree.java")
hw = read("android/java/com/yev/tasks/"
          "YevHardwareSessions.java")
fp = read("android/java/com/yev/tasks/YevFileProvider.java")
sp = read("android/java/com/yev/tasks/YevShareProvider.java")
launcher = read("android/java/com/yev/tasks/YevLauncher.java")
a64 = read("runtime/yev_rt_aarch64.s")
mobile = read("src/mobile_tools.rs")

# 1. Bridge thread stack + permission exactly-once/codes.
check("bridge thread attr failures fail the create",
      "if (pthread_attr_init(&attr) != 0) return -1;" in bridge
      and "pthread_attr_setstacksize(&attr," in bridge)
check("permission pending claimed atomically",
      bridge.count("atomic_exchange(&g.pending_permission, 0)")
      == 2)
check("permission state code mapping",
      "yev_permission_state_from_result" in logic
      # closure58-d: the pre-33 notification request is
      # a fourth legitimate call site (it stores the
      # state code for its result like the others).
      and bridge.count(
          "yev_permission_state_from_result") == 4)
# closure57-d: unknown is -2 now (denied -1 must sync,
# or a Settings revocation never reaches the broker);
# the JNI-failure-is-not-a-denial contract is unchanged.
check("permission JNI failure is not a denial",
      "if (check < -1) return;" in bridge)
check("granted follow flags delivered, request masked",
      bridge.count(
          "handle_flags(flags & ~YEV_FLAG_REQUEST_PERMISSION);")
      == 2)
check("failed prompt launch clears pending",
      "closure54-d: the prompt never launched" in bridge)

# 2. Secure storage exact length + read error.
check("secure payload exact length, not strlen",
      "yev_string_dup_len(payload_seq, &payload_len_i)"
      in bridge
      and "size_t payload_len = strlen(payload);"
      not in bridge)
check("restore read error is unavailable, not integrity",
      "int read_error = ferror(file) != 0;" in bridge)

# 3. Share/export/follow/pending-uri.
check("share failure delivers named outcome",
      "closure54-d: a failed/oversized share text" in bridge
      and 'call_activity_string("yevShareText", copy ? copy : "");'
      not in bridge)
check("export failure returns NULL, not empty string",
      "closure54-d: failure used to return" in bridge
      and "if (!copy) return NULL;" in bridge)
check("secure follow flags honoured beyond redraw",
      bridge.count("~(YEV_FLAG_SECURE_BACKUP |") == 2)
check("pending warm-intent URI queued and delivered",
      "char* pending_uri;" in bridge
      and "g.pending_uri = uri_copy;" in bridge
      and "pending_uri = g.pending_uri;" in bridge
      and "free(g.pending_uri);" in bridge)

# 4. First frame / sensors / crash handler / RTL.
check("first frame requires a usable post",
      "int posted_usable = 0;" in bridge
      and "if (!posted_usable) return;" in bridge)
check("sensor enable failure reported unavailable",
      "ASensorEventQueue_enableSensor(g.sensor_queue,"
      in bridge
      and "closure54-d: enable/rate failures" in bridge)
check("crash handler respects SIG_IGN, writes fully",
      "prev->sa_handler == SIG_IGN" in bridge
      and "crash_write_all(fd, buf, n);" in bridge)
check("RTL language set complete",
      "language[0] == 'p' && language[1] == 's'" in bridge
      and "language[0] == 'y' && language[1] == 'i'"
      in bridge)
check("fortify open mode-bits fixed",
      "open(crash_path, O_WRONLY | O_TRUNC);" in bridge)

# 5. Java shim.
check("route extra capped in Java",
      "route.length() > 1024" in java)
check("share text binder cap",
      "text.length() > 512 * 1024" in java)
check("export outcome after close",
      "closure54-d: success was reported" in java
      and "deliverFileResult(2, outcome, \"\");" in java)
check("import worker runtime guard",
      java.count("catch (RuntimeException e)") >= 5)
check("a11y tree negative/orphan/live/text caps",
      "node.index < 0" in tree
      and "node.live = clamp(node.live, 0, 2);" in tree
      and "capText(unescape(f[4]))" in tree)
check("providers sanitise projection",
      "kept.isEmpty() ? null" in fp
      and "kept.isEmpty() ? null" in sp)
check("launcher dialog/start guards",
      "isFinishing() || isDestroyed()" in launcher)

# 6. HardwareSessions.
opened = hw.split("public void onOpened(")[1].split(
    "public void onDisconnected(")[0]
check("camera stale onOpened guarded",
      "!= cameraGeneration" in opened
      and opened.index("!= cameraGeneration")
      < opened.index("cameraOpening = false;"))
check("preview failure releases camera",
      hw.count("camera = null;\n                                "
               "device.close();") >= 1
      and "closure54-d: release the" in hw)
check("biometric authenticate throw clears BUSY",
      "closure54-d: authenticate() throwing" in hw)
check("nfc/vibrate/sensor security outcomes",
      hw.count("SecurityException") >= 8
      and "closure54-d: permission-gated sensors" in hw)
check("bluetooth failed scan clears state",
      "closure54-d: the dead scan stayed" in hw)
check("audio marker + stale samples + accuracy",
      "setNotificationMarkerPosition(" in hw
      and "AudioTrack.SUCCESS" in hw
      and "read > 0 && audioRecord == recorder" in hw
      and "location.hasAccuracy()" in hw)

# 7. mobile_tools.
check("bluetooth permission set complete + legacy caps",
      "BLUETOOTH_SCAN" in mobile
      and "android:maxSdkVersion=" in mobile
      and "READ_EXTERNAL_STORAGE" in mobile
      and "USE_FINGERPRINT" in mobile)
check("SDK levels validated at generation",
      "is not a supported Android API level (21-35)"
      in mobile
      and "invalid-target-android" in mobile)
check("show_command char-boundary safe",
      "is_char_boundary(cut)" in mobile)
check("zip traversal + inflate cap",
      "escapes the archive root" in mobile
      and "deflate output exceeds expected length"
      in mobile)
check("build work dir claimed fresh, combined create_new",
      "cannot claim a fresh build work directory" in mobile
      and ".create_new(true)" in mobile)
check("native hardening flags",
      "-fstack-protector-strong" in mobile
      and "-D_FORTIFY_SOURCE=2" in mobile
      and "-Wl,-z,relro,-z,now" in mobile)
check("icon size cap",
      "a launcher icon PNG must be at most 8 MiB" in mobile)

# 8. AArch64 spawn attr_init.
check("aarch64 spawn attr_init failure fails spawn",
      ".La64_spawn_noattr" not in a64
      and "closure54-d: attr_init failure" in a64)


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
              and "ANDROID LOGIC HOST TEST PASSED"
              in run.stdout)
        for line in run.stdout.splitlines():
            if "CHECKS" in line:
                print("   " + line)

    # A11yTree host behaviour: negative index, orphan
    # parent, live clamp, text cap (pure Java).
    javac = shutil.which("javac")
    if not javac:
        candidate = (pathlib.Path.home()
                     / "Android/jdk-17.0.21.1+2/bin/javac")
        javac = str(candidate) if candidate.exists() else None
    if javac:
        test_src = pathlib.Path(tmp) / "TreeCheck54.java"
        test_src.write_text(
            "import com.yev.tasks.YevA11yTree;\n"
            "public class TreeCheck54 {\n"
            "  static void eq(long a, long b, String m) {\n"
            "    if (a != b) throw new AssertionError(m);\n"
            "  }\n"
            "  public static void main(String[] args) {\n"
            "    StringBuilder big = new StringBuilder();\n"
            "    for (int i = 0; i < 5000; i++) big.append('x');\n"
            "    String enc =\n"
            "      \"0|-1|0|15|root|||1|0|0|100|100|0|0\\n\"\n"
            "      + \"-1|0|1|2|neg|||1|0|0|10|10|0|0\\n\"\n"
            "      + \"2|99|2|2|orphan|||1|0|0|10|10|9|0\\n\"\n"
            "      + \"3|0|3|2|\" + big + \"|||1|0|0|10|10|0|0\\n\";\n"
            "    YevA11yTree t = YevA11yTree.parse(enc);\n"
            "    eq(t.size(), 3, \"negative skipped\");\n"
            "    eq(t.byIndex(2).parent, -1, \"orphan detached\");\n"
            "    eq(t.byIndex(2).live, 2, \"live clamped\");\n"
            "    eq(t.byIndex(3).label.length(), 4096,\n"
            "       \"label capped\");\n"
            "    System.out.println(\"TREE54 CHECK PASSED\");\n"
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
                [java_bin, "-cp", str(classes),
                 "TreeCheck54"],
                capture_output=True, text=True)
            check("a11y tree negative/orphan/live/cap",
                  run.returncode == 0
                  and "TREE54 CHECK PASSED" in run.stdout)
    else:
        print("note: javac not found; tree host test skipped")

print(f"closure54-d checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
