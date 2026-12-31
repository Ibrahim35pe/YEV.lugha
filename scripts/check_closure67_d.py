#!/usr/bin/env python3
"""Closure67-d: runtime/Android quality, round 19.

Verified defects fixed (see docs/closure67-d.md):
1. HardwareSessions failed restarts still killed the
   live session in startLocation, playPcm (construct/
   write/marker after stop) and openMedia (async
   prepare failure after stop); biometric terminal
   callbacks delivered stale/double outcomes and
   mapped NEGATIVE_BUTTON to OUT_ERROR.
2. Capability truth: biometric/NFC READY assumed the
   install-time grant; pre-31 Bluetooth READY ignored
   the location gate on scan results. New fact bits
   probed by the bridge.
3. Logic header: yev_px_to_dp quotient wrapped at
   extremes; legacy Yiddish "ji" laid out LTR.
4. Template: Java-reserved app-id segments
   (com.example.class) generated an uncompilable
   shim package; --version-code above the store
   maximum failed late in aapt2.
5. AArch64 IDNA: xn-- shape check accepted
   incomplete/control/hyphen-edged punycode x86-64
   rejects; the encoding is now decoded and the
   decoded label sanity-checked.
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


hw = read("android/java/com/yev/tasks/"
          "YevHardwareSessions.java")
check("hw location restart restores live listener",
      "closure67-d: stopLocation() ran before" in hw
      and "locationListener = previousListener" in hw
      and "manager.removeUpdates(previousListener)"
          in hw)
check("hw playPcm builds new track before stop",
      "closure67-d: closure64-d moved only the" in hw
      and hw.index("AudioTrack track;")
          < hw.index("stopPlayback();\n        audioTrack = track;"))
check("hw openMedia prepares pending before replace",
      "pendingMediaPlayer" in hw
      and "mediaPauseRequested" in hw
      and hw.count("closure67-d") >= 5)
check("hw biometric single delivery + negative=cancel",
      "deliverBiometric" in hw
      and "errorCode == 13" in hw
      and "delivered[0] || biometricCancel != mine[0]"
          in hw)

logic = read("android/yev_android_logic.h")
check("logic capability needs declared perm facts",
      "YEV_FACT_BIOMETRIC_PERM = 32768" in logic
      and "YEV_FACT_NFC_PERM = 65536" in logic
      and logic.count("closure67-d") >= 5)
check("logic px_to_dp clamps, ji is RTL",
      "closure67-d: the quotient was cast to int" in logic
      and "(a == 'j' && b == 'i')" in logic)
bridge = read("android/yev_android_bridge.c")
check("bridge probes biometric/nfc perm facts",
      "YEV_FACT_BIOMETRIC_PERM" in bridge
      and "YEV_FACT_NFC_PERM" in bridge)

mobile = read("src/mobile_tools.rs")
check("template rejects java-reserved id segments",
      "JAVA_RESERVED_SEGMENTS" in mobile
      and '"class"' in mobile
      and "closure67-d" in mobile)
check("template caps version code at store maximum",
      mobile.count("2_100_000_000") >= 2
      and "2100000000" in mobile)

a64 = read("runtime/yev_rt_aarch64.s")
ia = a64[a64.index("yev_rt_net_idna_to_ascii:"):]
ia = ia[:ia.index("yev_rt_net_search_domains")]
check("a64 idna punycode decode present",
      ".La64_ia_pd_decode" in ia
      and "b.hs .La64_ia_pd_decode" in ia
      and ia.count("closure67-d") >= 2)


# The decode algorithm transcribed into the AArch64
# label check, mirrored here and run against the
# x86-64 oracle cases (valid A-labels must pass;
# incomplete/control/hyphen-edged encodings fail;
# "n3h" snowman stays accepted -- the declared
# derived-property remainder).
def _adapt(delta, numpoints, first):
    delta = delta // 700 if first else delta // 2
    delta += delta // numpoints
    k = 0
    while delta > 455:
        delta //= 35
        k += 36
    return k + 36 * delta // (delta + 38)


def _digit(c):
    if "a" <= c <= "z":
        return ord(c) - 97
    if "A" <= c <= "Z":
        return ord(c) - 65
    if "0" <= c <= "9":
        return ord(c) - 48 + 26
    return -1


def puny_check(enc):
    if len(enc) < 3:
        return False
    last = enc.rfind("-")
    basic_len = last if last >= 0 else 0
    idx = basic_len + 1 if last >= 0 else 0
    out = [ord(c.lower()) for c in enc[:basic_len]]
    i = 0
    n = 128
    bias = 72
    while idx < len(enc):
        oldi = i
        w = 1
        k = 36
        while True:
            if idx >= len(enc):
                return False
            d = _digit(enc[idx])
            idx += 1
            if d < 0:
                return False
            t = 1 if k <= bias else (
                26 if k >= bias + 26 else k - bias)
            if w > 100_000_000:
                return False
            i += d * w
            if i > 200_000_000:
                return False
            if d < t:
                break
            w *= 36 - t
            k += 36
        out_len1 = len(out) + 1
        bias = _adapt(i - oldi, out_len1, oldi == 0)
        if i // out_len1 > 0x10FFFF:
            return False
        n += i // out_len1
        i %= out_len1
        out.insert(i, n)
        i += 1
    if not out or not any(c >= 128 for c in out):
        return False
    if out[0] == 45 or out[-1] == 45:
        return False
    for c in out:
        if c < 128:
            if not (chr(c).isascii()
                    and (chr(c).isalnum() or c == 45)):
                return False
        elif (c < 0xA0 or 0xD800 <= c <= 0xDFFF
              or c > 0x10FFFF or c == 0xFFFD
              or 0xFDD0 <= c <= 0xFDEF
              or (c & 0xFFFF) >= 0xFFFE
              or 0xE000 <= c <= 0xF8FF
              or 0xF0000 <= c <= 0xFFFFD
              or 0x100000 <= c <= 0x10FFFD):
            return False
    return True


check("punycode decode oracle cases",
      all(puny_check(e) for e in (
          "9ca", "fiq228c", "fa-hia", "bcher-kva",
          "BCHER-KVA", "9CA", "mnchen-3ya", "mgbh0fb",
          "wgv71a119e", "3e0b707e", "a-bcher-p2a",
          "n3h"))  # snowman: declared remainder
      and not any(puny_check(e) for e in (
          "abc", "aaa", "zzzz", "999", "a-b", "a--b",
          "bcher--kva", "aa", "aaaa")))

# Runtime symbol parity: x86 libc == syscall; AArch64
# differs only by the declared set.
def _syms(rel):
    return set(re.findall(r"^\s*\.globl\s+(\S+)",
                          read(rel), re.M))


_x = _syms("runtime/yev_rt.s")
check("runtime symbol parity declared set only",
      _x == _syms("runtime/yev_rt_syscall.s")
      and _x - _syms("runtime/yev_rt_aarch64.s") == {
          "yev_w12_dns_resolve", "yev_w34_idna_encode",
          "yev_w34_verify_signature"}
      and _syms("runtime/yev_rt_aarch64.s") - _x == {
          "yev_rt_errno_location", "yev_rt_stderr_var",
          "yev_rt_stdin_var", "yev_rt_stdout_var"})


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
                 str(tmp / "c67.apk"), "-I",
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

print(f"closure67-d checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
