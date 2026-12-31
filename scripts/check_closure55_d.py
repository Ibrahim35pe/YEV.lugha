#!/usr/bin/env python3
"""Closure55-d: runtime/Android quality, round 7.

Verified defects fixed (see docs/closure55-d.md):
1. AArch64 runtime never defined
   yev_rt_net_dnssec_last_status, a language builtin on
   every target: an Android program using it emitted a
   call to an undefined symbol. Now returns 4 ("off":
   platform resolver, no validation). Parity check:
   every checker builtin exists in both runtimes.
2. Spawned task threads had no signal alt stack, so a
   stack-overflow SIGSEGV there died with no crash
   record. Runtime weak hook + bridge per-thread
   altstack (TLS destructor releases it).
3. Bridge cross-thread flags (dirty, render_blocked,
   foreground, sensor pending, density, night,
   pending_probe) were plain ints written on main/JNI
   threads and read/cleared on the bridge thread:
   lost redraw / lost sensor refresh races. _Atomic
   now, sensor flags claimed with atomic_exchange.
   pending_size restore overwrote a newer resize;
   compare-exchange restore only if still empty.
4. A11y set-text oversized became "" and cleared the
   field with a success report (Java shim and native).
   Refused at both layers; null still clears.
5. handle_flags follow-up recursion could ping-pong
   share<->secure until stack overflow; depth-capped.
   Panic log %.*s int-precision truncation over-read.
6. Providers: duplicate projection columns crashed
   MatrixCursor. Deduped.
7. YevA11yTree cycle check was O(n^2) on the TalkBack
   binder thread; one marking pass now. Text cap no
   longer splits a surrogate pair.
8. mobile_tools strings.xml: app name starting with
   @string/... or ?attr/... was read by aapt2 as a
   resource reference (link failure or silent rename),
   padded names were trimmed, %-names failed compile.
   Quoted when needed + formatted="false" (verified
   against aapt2 compile+link when available).
"""
import pathlib
import re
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
activity = read("android/java/com/yev/tasks/YevActivity.java")
tree_java = read("android/java/com/yev/tasks/YevA11yTree.java")
fp = read("android/java/com/yev/tasks/YevFileProvider.java")
sp = read("android/java/com/yev/tasks/YevShareProvider.java")
a64 = read("runtime/yev_rt_aarch64.s")
x86 = read("runtime/yev_rt.s")
mobile = read("src/mobile_tools.rs")
checker = read("src/checker.rs")

# 1. Builtin parity: every yev_rt_* builtin the checker
# maps must be defined in both runtimes.
builtins = sorted(set(re.findall(r'"(yev_rt_[a-z0-9_]+)"',
                                 checker)))
check("checker builtins found", len(builtins) > 100)
for name, runtime in (("x86-64", x86), ("aarch64", a64)):
    defined = set(re.findall(r"^([a-zA-Z_][a-zA-Z0-9_]*):",
                             runtime, re.M))
    missing = [b for b in builtins if b not in defined]
    check(f"all builtins defined in {name} runtime",
          not missing)
    if missing:
        print("   missing:", ", ".join(missing))
check("aarch64 dnssec status is honest off (4)",
      "yev_rt_net_dnssec_last_status:\n    mov x0, 4" in a64)

# 2. Task-thread alt stack hook.
check("runtime weak thread-start hook called in task main",
      ".weak yev_rt_android_thread_start" in a64
      and "yev_rt_android_thread_start" in a64.split(
          ".La64_thread_main:")[1].split("yev_rt_spawn")[0])
check("bridge installs per-thread altstack with TLS release",
      "void yev_rt_android_thread_start(void)" in bridge
      and "pthread_key_create(&altstack_key" in bridge
      and "SS_DISABLE" in bridge)

# 3. Atomic cross-thread flags + pending_size CAS.
for field in ("dirty", "render_blocked", "foreground",
              "pending_sensor_refresh",
              "pending_sensor_stop", "density_milli",
              "night", "pending_probe"):
    check(f"g.{field} is _Atomic",
          f"_Atomic int {field};" in bridge
          and f"atomic_init(&g.{field}," in bridge)
check("sensor pending flags claimed atomically",
      "atomic_exchange(&g.pending_sensor_refresh, 0)"
      in bridge
      and "atomic_exchange(&g.pending_sensor_stop, 0)"
      in bridge)
check("pending_size restore cannot overwrite newer size",
      "atomic_compare_exchange_strong(\n"
      "                &g.pending_size, &expected, pending)"
      in bridge
      and "atomic_store(&g.pending_size, pending)"
      not in bridge)

# 4. A11y set-text oversized refused, not cleared.
check("native set-text oversized refused",
      "if (too_big) return JNI_FALSE;" in bridge)
check("shim set-text oversized refused",
      "closure55-d: an oversized set-text" in activity
      and "text.length() > FILE_MAX_BYTES\n"
          "                        ? \"\"" not in activity)

# 5. handle_flags depth cap + panic precision cap.
check("handle_flags follow-up depth capped",
      "static _Thread_local int depth;" in bridge
      and "if (depth >= 8)" in bridge)
check("panic log precision capped",
      "(int)(len > 512 ? 512 : len)" in bridge
      and '"yev panic: %.*s", (int)len' not in bridge)

# 6. Provider projection dedupe.
# Superseded by closure56-d: the O(n^2) kept.contains
# dedupe became a HashSet (seen.add) with a 128-column
# cap; same dedupe semantics, order preserved.
check("providers dedupe projection columns",
      "seen.add(column)" in fp
      and "seen.add(column)" in sp)

# 7. A11yTree O(n) cycle pass + surrogate-safe cap.
check("a11y cycle check is one marking pass",
      "java.util.Set<Integer> proven" in tree_java
      and "depth <= tree.nodes.size()" not in tree_java)
check("a11y text cap keeps surrogate pairs whole",
      "Character.isHighSurrogate" in tree_java)

# 8. strings.xml app-name safety.
check("android string value quoting",
      "fn android_string_value" in mobile
      and 'formatted=\\"false\\"' in mobile
      and "android_string_value(&cfg.display_name)"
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
    # Host logic test: compile + run (unchanged surface,
    # guards against collateral damage).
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

    # A11yTree behaviour: cycle detach, deep chain,
    # surrogate-safe cap, orphan/root linking intact.
    javac = shutil.which("javac")
    if not javac:
        candidate = (pathlib.Path.home()
                     / "Android/jdk-17.0.21.1+2/bin/javac")
        javac = str(candidate) if candidate.exists() else None
    if javac:
        test_src = pathlib.Path(tmp) / "TreeCheck55.java"
        test_src.write_text(
            "import com.yev.tasks.YevA11yTree;\n"
            "public class TreeCheck55 {\n"
            "  static void eq(long a, long b, String m) {\n"
            "    if (a != b) throw new AssertionError(m);\n"
            "  }\n"
            "  public static void main(String[] args) {\n"
            # A<->B cycle plus a child of A and a root.
            "    String enc =\n"
            "      \"0|1|0|15|a|||1|0|0|100|100|0|0\\n\"\n"
            "      + \"1|0|1|15|b|||1|0|0|100|100|0|0\\n\"\n"
            "      + \"2|0|2|2|kid|||1|0|0|10|10|0|0\\n\"\n"
            "      + \"3|3|3|2|self|||1|0|0|10|10|0|0\\n\"\n"
            "      + \"4|99|4|2|orphan|||1|0|0|10|10|0|0\\n\";\n"
            "    YevA11yTree t = YevA11yTree.parse(enc);\n"
            "    eq(t.size(), 5, \"all nodes kept\");\n"
            # Cycle broken: exactly one of 0/1 is root,\n"
            # the other its child; kid stays under 0.\n"
            "    int roots = (t.byIndex(0).parent < 0"
            " ? 1 : 0)\n"
            "        + (t.byIndex(1).parent < 0 ? 1 : 0);\n"
            "    eq(roots, 1, \"cycle broken once\");\n"
            "    eq(t.byIndex(2).parent, 0, \"kid linked\");\n"
            "    eq(t.byIndex(3).parent, -1, \"self detached\");\n"
            "    eq(t.byIndex(4).parent, -1,"
            " \"orphan detached\");\n"
            # Deep chain: 8000 nested nodes must parse\n"
            # fast (O(n), not O(n^2)) and link fully.\n"
            "    StringBuilder deep = new StringBuilder();\n"
            "    for (int i = 0; i < 8000; i++) {\n"
            "      deep.append(i).append('|')"
            ".append(i - 1)\n"
            "        .append(\"|0|15|n|||1|0|0|10|10|0|0\\n\");\n"
            "    }\n"
            "    long t0 = System.nanoTime();\n"
            "    YevA11yTree d = YevA11yTree.parse("
            "deep.toString());\n"
            "    long ms = (System.nanoTime() - t0)"
            " / 1000000;\n"
            "    eq(d.size(), 8000, \"deep size\");\n"
            "    eq(d.byIndex(7999).parent, 7998,"
            " \"deep linked\");\n"
            "    if (ms > 2000) throw new AssertionError("
            "\"deep parse slow: \" + ms);\n"
            "    System.out.println(\"deep parse ms=\" + ms);\n"
            # Surrogate pair at the cap boundary.\n"
            "    StringBuilder big = new StringBuilder();\n"
            "    for (int i = 0; i < 4095; i++)"
            " big.append('x');\n"
            "    big.append(\"\\uD83D\\uDE00\");\n"
            "    String enc2 = \"0|-1|0|15|\" + big\n"
            "        + \"|||1|0|0|10|10|0|0\\n\";\n"
            "    YevA11yTree s = YevA11yTree.parse(enc2);\n"
            "    eq(s.byIndex(0).label.length(), 4095,\n"
            "       \"surrogate not split\");\n"
            "    System.out.println(\"TREE55 CHECK PASSED\");\n"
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
                 "TreeCheck55"],
                capture_output=True, text=True)
            for line in run.stdout.splitlines():
                print("   " + line)
            check("a11y cycle/deep/surrogate behaviour",
                  run.returncode == 0
                  and "TREE55 CHECK PASSED" in run.stdout)
    else:
        print("note: javac not found; tree host test skipped")

    # aapt2: the generated strings.xml forms compile
    # and link for reference-looking / %-names.
    sdk = pathlib.Path.home() / "Android/sdk"
    aapt2 = None
    bt = sdk / "build-tools"
    if bt.is_dir():
        for cand in sorted(bt.glob("*/aapt2"), reverse=True):
            aapt2 = cand
            break
    android_jar = sdk / "platforms/android-34/android.jar"
    if aapt2 and android_jar.exists():
        res = pathlib.Path(tmp) / "res/values"
        res.mkdir(parents=True)
        manifest = pathlib.Path(tmp) / "AndroidManifest.xml"
        manifest.write_text(
            '<manifest xmlns:android='
            '"http://schemas.android.com/apk/res/android"'
            ' package="com.example.x"><application'
            ' android:label="@string/app_name"/></manifest>')
        for label, value in (
                ("percent name", "50% off %s sale"),
                ("reference name", '"@string/foo"'),
                ("padded name", '"  padded  "')):
            (res / "strings.xml").write_text(
                '<?xml version="1.0" encoding="utf-8"?>\n'
                "<resources>\n"
                '    <string name="app_name"'
                f' formatted="false">{value}</string>\n'
                "</resources>\n")
            compiled = str(pathlib.Path(tmp) / "compiled.zip")
            c = subprocess.run(
                [str(aapt2), "compile", "-o", compiled,
                 str(res / "strings.xml")],
                capture_output=True, text=True)
            link = subprocess.run(
                [str(aapt2), "link", "-o",
                 str(pathlib.Path(tmp) / "out.apk"),
                 "-I", str(android_jar),
                 "--manifest", str(manifest), compiled],
                capture_output=True, text=True)
            check(f"aapt2 compile+link {label}",
                  c.returncode == 0 and link.returncode == 0)
    else:
        print("note: aapt2/android.jar not found; "
              "strings.xml check skipped")

print(f"closure55-d checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
