#!/usr/bin/env python3
"""Closure57-d: runtime/Android quality, round 9.

Verified defects fixed (see docs/closure57-d.md):
1. JNI modified UTF-8 was passed through untranscoded:
   shared/imported/set-text emoji entered YEV as CESU-8
   surrogate bytes (ED A0 BD ED B8 80) its strict UTF-8
   decoders reject, NUL as C0 80; YEV emoji/NUL left via
   NewStringUTF truncated/non-conforming. Pure transcoder
   in the logic header, exact lengths plumbed through
   warm intent/file/a11y/share/announce/export/pending.
2. check_permission returned -1 for both DENIED and JNI
   failure; the poll treated denial as unknown, so a
   grant revoked in Settings never synced. Unknown is -2.
   Activity.checkSelfPermission is API 23+ (minSdk 21):
   bridge and YevHardwareSessions.granted() now use
   PackageManager.checkPermission pre-23.
3. "".repeat(huge) looped count times copying 0 bytes in
   all three runtimes (verified hang, timeout 124).
4. mobile_tools xml_comment("---") -> "- --" still held
   the illegal "--"; xml_escape kept U+FFFE/U+FFFF,
   invalid XML 1.0 characters aapt2 rejects.
5. clipboardRead cap could split a surrogate pair;
   provider projection loop hashed the whole caller
   array after the 128 cap was full; YevA11yTree.parse
   split the whole encoded tree before its node cap.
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
hw = read("android/java/com/yev/tasks/YevHardwareSessions.java")
a11y = read("android/java/com/yev/tasks/YevA11yTree.java")
fp = read("android/java/com/yev/tasks/YevFileProvider.java")
sp = read("android/java/com/yev/tasks/YevShareProvider.java")
a64 = read("runtime/yev_rt_aarch64.s")
x86 = read("runtime/yev_rt.s")
syscall = read("runtime/yev_rt_syscall.s")
mobile = read("src/mobile_tools.rs")

# 1. Transcoder + bridge plumbing.
check("logic header transcoder present",
      "yev_utf8_to_modified_utf8" in logic
      and "yev_modified_utf8_to_utf8_inplace" in logic)
check("bridge transcodes inbound jstrings",
      "yev_modified_utf8_to_utf8_inplace(" in bridge
      and "jstring_dup_capped_len" in bridge)
check("bridge transcodes outbound via jstring_from_utf8",
      "jstring_from_utf8(env, copy, len)" in bridge
      and "call_activity_string_len" in bridge)
check("pending slots carry lengths",
      "pending_shared_len" in bridge
      and "pending_uri_len" in bridge)

# 2. Permission unknown vs denied + pre-23 fallback.
check("check_permission unknown is -2, poll syncs denial",
      "return -2;" in bridge and "if (check < -1) return;" in bridge)
check("bridge pre-23 PackageManager.checkPermission",
      "sdkVersion >= 23" in bridge
      and '"checkPermission"' in bridge)
check("hardware sessions pre-23 granted fallback",
      "SDK_INT < 23" in hw
      and ".checkPermission(permission," in hw)

# 3. Empty repeat, all three runtimes.
check("aarch64 empty repeat does not loop",
      "cbz x0, .La64_rep_done" in a64)
for name, rt in (("x86-64", x86), ("syscall", syscall)):
    check(f"{name} empty repeat does not loop",
          "cmp qword ptr [rbx + 8], 0\n    je .Lw4_rep_done"
          in rt)

# 4. mobile_tools XML fixes.
check("xml_comment repeats until no -- remains",
      'while text.contains("--")' in mobile)
check("xml_escape drops U+FFFE/U+FFFF",
      "'\\u{fffe}' | '\\u{ffff}'" in mobile
      and "closure57d_xml_comment_and_escape" in mobile)

# 5. Shim caps.
check("clipboard cap keeps surrogate pair whole",
      "isHighSurrogate(\n                    text.charAt(end - 1))"
      in hw)
for name, src in (("file", fp), ("share", sp)):
    check(f"{name} provider stops at projection cap",
          "if (kept.size() >= 128) {\n                    break;"
          in src)
check("a11y parse walks lines without full split",
      'encoded.split' not in a11y
      and "encoded.indexOf('\\n', pos)" in a11y)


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
    # Host logic test (incl. transcoder cases) passes.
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

    # UBSan probe: round-trip emoji+NUL+Arabic, lone
    # surrogate, invalid bytes, cap refusal.
    probe = tmp / "probe57.c"
    probe.write_text(
        '#include <stdio.h>\n#include <string.h>\n'
        '#include "yev_android_logic.h"\n'
        'int main(void) {\n'
        '  const char std_text[] = "a\\xF0\\x9F\\x98\\x80\\x00z";\n'
        '  char buf[64];\n'
        '  int64_t need = yev_utf8_to_modified_utf8(\n'
        '      std_text, 7, NULL, 0);\n'
        '  if (need != 10) return 1;\n'
        '  if (yev_utf8_to_modified_utf8(std_text, 7, buf,\n'
        '      sizeof(buf)) != 10) return 2;\n'
        '  if (memcmp(buf, "a\\xED\\xA0\\xBD\\xED\\xB8\\x80"\n'
        '      "\\xC0\\x80z", 10) != 0) return 3;\n'
        '  int64_t back =\n'
        '      yev_modified_utf8_to_utf8_inplace(buf, 10);\n'
        '  if (back != 7 || memcmp(buf, std_text, 7) != 0)\n'
        '      return 4;\n'
        '  printf("PROBE57 PASSED\\n");\n'
        '  return 0;\n}\n')
    exe2 = str(tmp / "probe57")
    build = subprocess.run(
        ["gcc", "-Wall", "-Wextra", "-Werror", "-O1",
         "-fsanitize=undefined", "-fno-sanitize-recover=all",
         "-I", str(ROOT / "android"), "-o", exe2,
         str(probe)], capture_output=True, text=True)
    check("transcoder probe compiles (UBSan)",
          build.returncode == 0)
    if build.returncode == 0:
        run = subprocess.run([exe2], capture_output=True,
                             text=True)
        check("transcoder round-trip behaviour",
              run.returncode == 0
              and "PROBE57 PASSED" in run.stdout)

    # A11yTree host test still passes with line walking,
    # including a tree past the 8192-node cap.
    classes = tmp / "classes"
    classes.mkdir()
    build = subprocess.run(
        ["javac", "-encoding", "UTF-8", "-d", str(classes),
         str(ROOT / "android/java/com/yev/tasks/"
             "YevA11yTree.java"),
         str(ROOT / "android/tests/YevA11yTreeTest.java")],
        capture_output=True, text=True)
    check("a11y host test compiles", build.returncode == 0)
    if build.returncode == 0:
        run = subprocess.run(
            ["java", "-cp", str(classes),
             "com.yev.tasks.YevA11yTreeTest"],
            capture_output=True, text=True)
        check("a11y host test passes",
              run.returncode == 0 and "FAIL" not in run.stdout)
        for line in run.stdout.splitlines():
            if "passed" in line or "PASSED" in line:
                print("   " + line)

    # aapt2: a manifest comment in the fixed xml_comment
    # form ("a- - -b" for input "a---b") links; the old
    # "- --" form is not well-formed XML.
    sdk = pathlib.Path.home() / "Android/sdk"
    bt = sdk / "build-tools"
    aapt2 = None
    if bt.is_dir():
        for cand in sorted(bt.glob("*/aapt2"), reverse=True):
            aapt2 = cand
            break
    android_jar = sdk / "platforms/android-34/android.jar"
    if aapt2 and android_jar.exists():
        manifest = tmp / "AndroidManifest.xml"
        manifest.write_text(
            '<manifest xmlns:android='
            '"http://schemas.android.com/apk/res/android"'
            ' package="com.example.x">'
            '<!-- reason: a- - -b -->'
            '<application android:label="x"/></manifest>')
        link = subprocess.run(
            [str(aapt2), "link", "-o", str(tmp / "out.apk"),
             "-I", str(android_jar),
             "--manifest", str(manifest)],
            capture_output=True, text=True)
        check("aapt2 links fixed xml_comment form",
              link.returncode == 0)
    else:
        print("note: aapt2/android.jar not found; "
              "manifest comment check skipped")

print(f"closure57-d checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
