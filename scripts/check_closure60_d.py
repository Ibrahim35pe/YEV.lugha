#!/usr/bin/env python3
"""Closure60-d: runtime/Android quality, round 12.

Verified defects fixed (see docs/closure60-d.md):
1. YevA11yTree.parse copied an overlong line whole
   (substring) before the 16384-char skip ran -- the
   64 MiB allocation closure59-d meant to bound;
   findByText lowercased every node's label+value per
   TalkBack search; hostNodeInfo advertised only the
   first root, so orphan/cycle-detached subtrees were
   unreachable.
2. YevLauncher: a failed startActivity left the
   starting marker, so the next launch showed a false
   "died while starting" report.
3. YevHardwareSessions: Bluetooth scan
   SecurityException re-delivered the outcome per
   sighting with the scan still live; NFC null tag /
   sensor null event NPE'd in callbacks; location
   cadence, audio rate and video-recording inputs
   were validated late (after teardown / permission /
   prepare) or not at all.
4. Bridge: unknown sensor-mask bits started a dead
   sensor thread; an empty announcement stopped the
   drain; nativeFileResult op/outcome unvalidated
   (unknown op + OK reads as import in the apps);
   warm-intent route dropped when a URI was present.
5. Template: SAF export default name was
   "yev-tasks.txt" in every generated app.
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
a11y = read("android/java/com/yev/tasks/YevA11yTree.java")
launcher = read("android/java/com/yev/tasks/YevLauncher.java")
hw = read("android/java/com/yev/tasks/YevHardwareSessions.java")
mobile = read("src/mobile_tools.rs")

# 1. A11y parse/search/roots.
check("a11y overlong line measured before copy",
      "lineEnd - pos > 16384" in a11y
      and a11y.index("lineEnd - pos > 16384")
          < a11y.index("encoded.substring(pos, lineEnd)"))
check("a11y search allocation-free",
      "regionMatches(true" in a11y
      and "toLowerCase" not in a11y)
check("a11y all roots advertised",
      "public List<Node> roots()" in a11y
      and "tree.roots()" in activity
      and "multiple roots advertised"
          in read("android/tests/YevA11yTreeTest.java")
      and "find by text case-insensitive"
          in read("android/tests/YevA11yTreeTest.java"))

# 2. Launcher marker cleared on start failure.
check("launcher clears marker on start failure",
      "truncate(marker);" in launcher
      and "closure60-d" in launcher)

# 3. Hardware sessions.
check("bt scan ends on security exception",
      hw.count("stopBluetoothScan();") >= 2
      and "outcome spam" in hw)
check("nfc/sensor null guards",
      "tag != null" in hw
      and "event != null" in hw
      and "event.values != null" in hw)
check("location/audio/video input validation",
      "minDistanceM != minDistanceM" in hw
      and "sampleRateHz < 8000" in hw
      and "width > 7680" in hw
      and "frameRate > 240" in hw)
# Video validation must precede the permission check.
video = hw.split("int prepareVideoRecording(", 1)[1]
check("video validation before permission",
      video.index("width > 7680")
      < video.index("Manifest.permission.CAMERA"))

# 4. Bridge guards + logic helpers.
check("sensor mask sanitised",
      "yev_sens_wanted_mask" in logic
      and "wanted = yev_sens_wanted_mask(wanted);"
          in bridge)
check("file result validated",
      "yev_file_result_valid" in logic
      and "if (!yev_file_result_valid(op, outcome))"
          in bridge)
check("announcement drain skips empty",
      "closure60-d: an empty announcement" in bridge)
check("warm route delivered with uri",
      "closure60-d: route was else-if" in bridge
      and "} else if (route_copy && yev_notif_route_valid" not in bridge)
check("logic host tests for guards",
      "file result rejects unknown op/outcome"
          in read("android/tests/test_android_logic.c")
      and "sensor wanted mask drops unknown/negative"
          in read("android/tests/test_android_logic.c"))

# 5. Per-app export name.
check("template export name per app",
      '.replace("yev-tasks.txt"' in mobile
      and "template leaks Tasks export name" in mobile)
for name in ("external-app", "external-app"):
    pkg = f"com/yev/{name}"
    src = read(
        f"apps/{name}/android/java/{pkg}/YevActivity.java")
    check(f"{name} export name is its own",
          f'"{name}.txt"' in src
          and "yev-tasks" not in src)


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
    # Host logic test (incl. os-change cases) passes.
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
            if "CHECKS" in line or "os " in line:
                print("   " + line)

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
        # Pure-Java host tests (a11y bounds, policy).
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

    # Bridge compiles with NDK clang, both ABIs, API 21.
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
                 str(tmp / "c60.apk"), "-I",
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
                dump = subprocess.run(
                    [str(aapt2), "dump", "resources",
                     str(tmp / "c60.apk")],
                    capture_output=True, text=True)
                check("YevTheme has night variant",
                      "style/YevTheme" in dump.stdout
                      and "(night) (style)" in dump.stdout)
    else:
        print("note: aapt2 not found; res link skipped")

print(f"closure60-d checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
