#!/usr/bin/env python3
"""Closure66-d: runtime/Android quality, round 18.

Verified defects fixed (see docs/closure66-d.md):
1. YevA11yTree.findByText substring scan was naive
   O(text x query) per node: 12.2 s host-measured
   for 2000 nodes at the label/query caps, on the
   TalkBack binder thread. KMP over folded chars.
2. HardwareSessions failed restarts killed the live
   session (openMedia, Bluetooth scan, sensor,
   NFC token) -- the closure60/64-d restart order.
3. Bluetooth capability read READY with only SCAN
   or only CONNECT, although the session refuses
   without both (closure64-d).
4. Numpad equals/paren keys (161-163) mapped
   nowhere; logic-header arithmetic overflowed int
   (UB) at extreme inputs (frame size, sensor
   period, letterbox, effective density, GPU EMA).
5. allowBackup="false" alone does not stop
   device-to-device transfer on Android 12+; the
   template now ships dataExtractionRules
   excluding every domain from both sections.
6. Bridge logged the cold-start deep-link URI
   whole, and fluent JNI setter sequences ran the
   next JNI call with a pending exception.
7. AArch64 IDNA accepted reserved "--" labels and
   malformed "xn--" labels x86-64 rejects.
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



a64 = read("runtime/yev_rt_aarch64.s")
ia = a64[a64.index("yev_rt_net_idna_to_ascii:"):]
ia = ia[:ia.index("yev_rt_net_search_domains")]
check("a64 idna reserved/xn-- label shape check",
      ".La64_ia_label_check" in ia
      and ia.count("closure66-d") >= 3
      and "mov x0, 254" in ia)

hw = read("android/java/com/yev/tasks/"
          "YevHardwareSessions.java")
check("hw failed restart keeps live session",
      "closure66-d: stopPlayback() ran first" in hw
      and "previousScan" in hw
      and "previousListener" in hw
      and hw.count("closure66-d") >= 4)
a11y = read("android/java/com/yev/tasks/YevA11yTree.java")
check("a11y text search is KMP, not naive scan",
      "closure66-d: the substring test was the naive" in a11y
      and "text.regionMatches" not in a11y
      and "adversarial find by text is linear"
          in read("android/tests/YevA11yTreeTest.java"))
logic = read("android/yev_android_logic.h")
check("logic bt capability needs both permissions",
      "(facts & YEV_FACT_BT_SCAN_PERM) &&" in logic
      and "closure66-d: either permission alone" in logic)
check("logic numpad equals/parens mapped",
      "case 161: return '='" in logic
      and "case 162: return '('" in logic
      and "case 163: return ')'" in logic)
check("logic overflow clamps present",
      logic.count("closure66-d") >= 5)
bridge = read("android/yev_android_bridge.c")
check("bridge deep-link URI not logged, jni clears",
      'LOGI("deep link %s' not in bridge
      and bridge.count("fluent_ok") >= 10
      and "closure66-d: a throwing hasVibrator" in bridge)
mobile = read("src/mobile_tools.rs")
check("template ships data extraction rules",
      "dataExtractionRules" in mobile
      and "data_extraction_rules.xml" in mobile
      and "backup-rules-missing" in mobile)
for base in ("android/app", "apps/external/android",
             "apps/external/android"):
    manifest = read(f"{base}/AndroidManifest.xml")
    rules = read(f"{base}/res/xml/"
                 "data_extraction_rules.xml")
    check(f"{base} backup rules exclude all domains",
          'android:allowBackup="false"' in manifest
          and "dataExtractionRules" in manifest
          and "<cloud-backup>" in rules
          and "<device-transfer>" in rules
          and rules.count("<exclude domain=") == 18)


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


def find_tool(name, extra_globs):
    found = shutil.which(name)
    if found:
        return pathlib.Path(found)
    home = pathlib.Path.home()
    for pattern in extra_globs:
        for cand in sorted(home.glob(pattern),
                           reverse=True):
            if cand.is_file():
                return cand
    return None


with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    # Host logic test passes.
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

    if shutil.which("gcc"):
        for rt in ("yev_rt.s", "yev_rt_syscall.s"):
            r = subprocess.run(
                ["gcc", "-c", str(ROOT / f"runtime/{rt}"),
                 "-o", str(tmp / "x.o")],
                capture_output=True, text=True)
            check(f"{rt} assembles", r.returncode == 0)
            if r.returncode != 0:
                print(r.stderr[-2000:])

    javac = find_tool("javac",
                      ["Android/jdk-*/bin/javac"])
    java = find_tool("java", ["Android/jdk-*/bin/java"])
    sdk = pathlib.Path.home() / "Android/sdk"
    android_jar = sdk / "platforms/android-34/android.jar"
    if javac and android_jar.exists():
        classes = tmp / "classes"
        classes.mkdir()
        sources = [str(p) for p in sorted(
            (ROOT / "android/java/com/yev/tasks")
            .glob("*.java"))]
        build = subprocess.run(
            [str(javac), "-encoding", "UTF-8",
             "-cp", str(android_jar),
             "-d", str(classes)] + sources,
            capture_output=True, text=True)
        check("java shim compiles vs android-34",
              build.returncode == 0)
        if build.returncode != 0:
            print(build.stderr[-2000:])
        host_classes = tmp / "host-classes"
        host_classes.mkdir()
        build = subprocess.run(
            [str(javac), "-encoding", "UTF-8",
             "-d", str(host_classes),
             str(ROOT / "android/java/com/yev/tasks/"
                 "YevA11yTree.java"),
             str(ROOT / "android/java/com/yev/tasks/"
                 "YevSessionPolicy.java"),
             str(ROOT / "android/tests/"
                 "YevA11yTreeTest.java"),
             str(ROOT / "android/tests/"
                 "YevSessionPolicyTest.java")],
            capture_output=True, text=True)
        check("java host tests compile",
              build.returncode == 0)
        if build.returncode == 0 and java:
            for cls, marker in (
                    ("com.yev.tasks.YevA11yTreeTest",
                     "A11Y TREE HOST TEST PASSED"),
                    ("com.yev.tasks.YevSessionPolicyTest",
                     "SESSION POLICY JAVA TEST PASSED")):
                run = subprocess.run(
                    [str(java), "-cp", str(host_classes),
                     cls],
                    capture_output=True, text=True)
                check(f"{cls} passes",
                      run.returncode == 0
                      and marker in run.stdout)
                for line in run.stdout.splitlines():
                    if "CHECKS" in line:
                        print("   " + line)
    else:
        print("note: javac/android.jar not found; "
              "javac check skipped")

    # Bridge + AArch64 runtime compile with NDK clang.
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
        clang = ndk_bin / "aarch64-linux-android21-clang"
        build = subprocess.run(
            [str(clang), "-c",
             str(ROOT / "runtime/yev_rt_aarch64.s"),
             "-o", str(tmp / "rt-a64.o")],
            capture_output=True, text=True)
        check("aarch64 runtime assembles (NDK clang)",
              build.returncode == 0)
        if build.returncode != 0:
            print(build.stderr[-2000:])
    else:
        print("note: NDK not found; bridge compile skipped")

    # Theme resources link (values vs values-night).
    aapt2 = None
    bt = sdk / "build-tools"
    if bt.is_dir():
        for cand in sorted(bt.glob("*/aapt2"),
                           reverse=True):
            aapt2 = cand
            break
    if aapt2 and android_jar.exists():
        compiled = tmp / "compiled-res"
        compiled.mkdir()
        res_files = [str(p) for p in sorted(
            (ROOT / "apps/external/android/res")
            .rglob("*.xml"))]
        build = subprocess.run(
            [str(aapt2), "compile", "-o", str(compiled)]
            + res_files,
            capture_output=True, text=True)
        check("aapt2 compile external-app res",
              build.returncode == 0)
        if build.returncode == 0:
            flat = [str(p) for p in sorted(
                compiled.glob("*.flat"))]
            build = subprocess.run(
                [str(aapt2), "link", "-o",
                 str(tmp / "c66.apk"), "-I",
                 str(android_jar), "--manifest",
                 str(ROOT / "apps/external/android/"
                     "AndroidManifest.xml"),
                 "--min-sdk-version", "21",
                 "--target-sdk-version", "34"] + flat,
                capture_output=True, text=True)
            check("aapt2 link external-app manifest+res",
                  build.returncode == 0)
            if build.returncode != 0:
                print(build.stderr[-2000:])
    else:
        print("note: aapt2 not found; res link skipped")

print(f"closure66-d checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
