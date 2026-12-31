#!/usr/bin/env python3
"""Closure65-d: runtime/Android quality, round 17.

Verified defects fixed (see docs/closure65-d.md):
1. String.slice(k, k) inside a multi-byte character
   trapped on all three runtimes, although an empty
   slice manufactures no content and cannot split a
   character. Non-empty interior bounds still trap.
2. AArch64 net_idna_to_ascii accepted 1024 bytes into
   a 592-byte stack buffer (stack overwrite) and
   accepted hyphen-edged labels x86-64 rejects; the
   input cap is now the x86-64 result cap (254).
3. HardwareSessions location: a missing GPS provider
   threw out of the whole provider chain, so the
   network fallback was never tried.
4. YevA11yTree.findByText scoped search walked every
   node's ancestor chain (O(n^2) on a deep tree) on
   the TalkBack binder thread; the subtree is now
   collected once.
5. Both share providers lacked getStreamTypes, so
   openTypedAssetFile (typed open by MIME) always
   failed although openFile/getType work.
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


for rt in ("yev_rt.s", "yev_rt_syscall.s",
           "yev_rt_aarch64.s"):
    text = read(f"runtime/{rt}")
    check(f"{rt} empty slice exempt, trap kept",
          "closure65-d: an empty slice" in text
          and "string slice is not on a UTF-8 "
              "character boundary" in text)

a64 = read("runtime/yev_rt_aarch64.s")
ia = a64[a64.index("yev_rt_net_idna_to_ascii:"):]
ia = ia[:ia.index("yev_rt_net_search_domains")]
check("a64 idna cap fits stack buffer, hyphen edges",
      "mov x0, 254" in ia
      and "mov x0, 1024" not in ia
      and ia.count("closure65-d") >= 3)

hw = read("android/java/com/yev/tasks/"
          "YevHardwareSessions.java")
check("location provider asked per-provider",
      "providerEnabled(manager," in hw
      and "private static boolean providerEnabled(" in hw)
a11y = read("android/java/com/yev/tasks/YevA11yTree.java")
check("a11y scoped search collects subtree once",
      "closure65-d: subtree membership" in a11y
      and "inSubtree" not in a11y
      and "deep chain scoped find by text"
          in read("android/tests/YevA11yTreeTest.java"))
for prov in ("YevFileProvider.java",
             "YevShareProvider.java"):
    text = read(f"android/java/com/yev/tasks/{prov}")
    check(f"{prov} advertises stream types",
          "getStreamTypes" in text
          and "streamTypesFor" in text)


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

    # Slice harness against the libc runtime: empty
    # interior slice succeeds, boundary slices keep
    # their meaning. (The trap path needs a registered
    # GC thread, so it is verified through yevc-built
    # programs, not this bare harness.)
    if shutil.which("gcc") and shutil.which("objcopy"):
        harness = tmp / "slice_harness.c"
        harness.write_text(
            "#include <stdio.h>\n"
            "char yev_bss_start[1];"
            " char yev_bss_end[1];\n"
            "typedef struct { char* ptr; long len;"
            " long cap; } Seq;\n"
            "Seq* yev_rt_string_from(const char*, long);\n"
            "Seq* yev_rt_string_slice(Seq*, long, long);\n"
            "int main(void){\n"
            " Seq* s = yev_rt_string_from("
            "\"\\xc3\\xa9x\", 3);\n"
            " Seq* e = yev_rt_string_slice(s, 1, 1);\n"
            " Seq* a = yev_rt_string_slice(s, 0, 2);\n"
            " Seq* b = yev_rt_string_slice(s, 2, 3);\n"
            " Seq* c = yev_rt_string_slice(s, 3, 3);\n"
            " printf(\"empty=%ld a=%ld b=%.*s c=%ld\\n\","
            " e->len, a->len, (int)b->len, b->ptr,"
            " c->len);\n"
            " return (e->len == 0 && a->len == 2"
            " && b->len == 1 && c->len == 0) ? 0 : 1;"
            " }\n")
        steps = [
            ["gcc", "-c", str(ROOT / "runtime/yev_rt.s"),
             "-o", str(tmp / "rt.o")],
            ["objcopy", "--remove-section", ".init_array",
             str(tmp / "rt.o"), str(tmp / "rt2.o")],
            ["gcc", "-no-pie", str(harness),
             str(tmp / "rt2.o"), "-o", str(tmp / "slice"),
             "-lpthread", "-ldl", "-lm"],
        ]
        ok = True
        for cmd in steps:
            r = subprocess.run(cmd, capture_output=True,
                               text=True)
            if r.returncode != 0:
                ok = False
                print(r.stderr[-2000:])
                break
        check("slice harness builds", ok)
        if ok:
            run = subprocess.run([str(tmp / "slice")],
                                 capture_output=True,
                                 text=True)
            check("empty interior slice succeeds",
                  run.returncode == 0
                  and "empty=0 a=2 b=x c=0" in run.stdout)
        # Both x86 runtimes and the AArch64 runtime
        # assemble (AArch64 via NDK clang when present).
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
                 str(tmp / "c65.apk"), "-I",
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

print(f"closure65-d checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
