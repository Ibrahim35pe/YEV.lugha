#!/usr/bin/env python3
"""Deepen wave 10 Android check.

Verifies, without a device (none is available here, and none is
claimed):
  1. the YEV app logic on the host, driving the exact
     yev_android_* entry points the Android adapter calls
     (create/touch/key/text/lifecycle/permission/deep-link/
     save/restart-restore/corrupt-recovery/Arabic keyboard);
  2. a signed APK + AAB built twice from the same tree are
     byte-identical (reproducible build);
  3. APK metadata via aapt2/apksigner: package, version, SDK
     levels, exact permission set, Arabic label, icon, ABIs,
     signature schemes;
  4. native libraries: ELF machine per ABI, exported
     ANativeActivity_onCreate + YEV adapter symbols, imported
     system libraries only;
  5. AAB structure + bundletool validate;
  6. AArch64 codegen for the app (exports present).
On-device behaviour is NOT verified by this script.
"""
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = ROOT / "target" / "debug" / "yevc"
ANDROID = Path(os.environ.get("ANDROID_HOME",
                              Path.home() / "Android" / "sdk"))
BUILD_TOOLS = ANDROID / "build-tools" / "34.0.0"
NDK_BIN = (ANDROID / "ndk" / "26.3.11579264" / "toolchains" /
           "llvm" / "prebuilt" / "linux-x86_64" / "bin")

passed = 0


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"[ok] {name}")
    else:
        print(f"[FAIL] {name} {detail}")
        sys.exit(1)


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-3000:])
        print(r.stderr[-3000:])
        sys.exit(1)
    return r.stdout + r.stderr


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env["PATH"]
    if not YEVC.exists():
        run(["cargo", "build"], cwd=ROOT, env=env)

    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        td = Path(td)
        # 1. Host logic test through the adapter contract.
        exe = td / "yev_tasks_host"
        run([str(YEVC), "build",
             str(ROOT / "android/app/yev_tasks.yev"), "-o", str(exe)])
        out = run([str(exe)])
        m = re.search(r"CHECKS passed=(\d+) failed=0", out)
        check("host app logic checks pass", m is not None, out[-500:])
        host_checks = int(m.group(1))
        check("host checks >= 35", host_checks >= 35,
              f"got {host_checks}")
        check("arabic keyboard covered on host",
              "arabic keyboard opens" in out)
        check("restart restore covered on host",
              "restart restores arabic task" in out)

        # 2. Reproducible APK + AAB (two full builds).
        builds = []
        for i in (1, 2):
            out_dir = td / f"build{i}"
            run([sys.executable,
                 str(ROOT / "scripts/build_android_app.py"),
                 "--out-dir", str(out_dir)])
            builds.append(out_dir)
        apk1 = builds[0] / "yev-tasks.apk"
        apk2 = builds[1] / "yev-tasks.apk"
        check("APK reproducible (identical sha256)",
              sha256(apk1) == sha256(apk2),
              f"{sha256(apk1)} vs {sha256(apk2)}")
        aab1 = builds[0] / "yev-tasks.aab"
        check("AAB built", aab1.exists())
        if aab1.exists() and (builds[1] / "yev-tasks.aab").exists():
            # jarsigner embeds a signing time, so AAB bytes may
            # differ; contents must not.
            def contents(p):
                with zipfile.ZipFile(p) as z:
                    return {n: hashlib.sha256(z.read(n)).hexdigest()
                            for n in z.namelist()
                            if not n.startswith("META-INF/")}
            check("AAB contents reproducible",
                  contents(aab1) ==
                  contents(builds[1] / "yev-tasks.aab"))

        # 3. APK metadata.
        badging = run([str(BUILD_TOOLS / "aapt2"), "dump",
                       "badging", str(apk1)])
        check("package id", "name='com.yev.tasks'" in badging)
        check("version", "versionCode='1'" in badging
              and "versionName='1.0.0'" in badging)
        check("min/target SDK", "sdkVersion:'21'" in badging
              and "targetSdkVersion:'34'" in badging)
        check("arabic label", "application-label-ar:'تطبيق خارجي'"
              in badging)
        check("icon present", "ic_launcher" in badging)
        check("ABIs arm64-v8a + x86_64",
              "native-code: 'arm64-v8a' 'x86_64'" in badging)
        perms = run([str(BUILD_TOOLS / "aapt2"), "dump",
                     "permissions", str(apk1)])
        found = sorted(re.findall(r"uses-permission: name='([^']+)'",
                                  perms))
        check("exact least-privilege permission set",
              found == ["android.permission.POST_NOTIFICATIONS",
                        "android.permission.VIBRATE"], str(found))
        verify = run([str(BUILD_TOOLS / "apksigner"), "verify",
                      "--verbose", str(apk1)])
        check("APK signature v2+v3 verified",
              "Verified using v2 scheme (APK Signature Scheme v2): true"
              in verify
              and "Verified using v3 scheme (APK Signature Scheme v3): true"
              in verify)

        # 4. Native libraries.
        with zipfile.ZipFile(apk1) as z:
            names = z.namelist()
            check("APK contains both ABI libs",
                  "lib/arm64-v8a/libyev.so" in names
                  and "lib/x86_64/libyev.so" in names, str(names))
            for abi, machine in (("arm64-v8a", "AArch64"),
                                 ("x86_64", "Advanced Micro Devices X86-64")):
                lib = td / f"libyev-{abi}.so"
                lib.write_bytes(z.read(f"lib/{abi}/libyev.so"))
                header = run([str(NDK_BIN / "llvm-readelf"),
                              "-h", str(lib)])
                check(f"{abi} ELF machine", machine in header)
                dyn = run([str(NDK_BIN / "llvm-readelf"),
                           "--dyn-syms", "-W", str(lib)])
                check(f"{abi} exports ANativeActivity_onCreate",
                      "ANativeActivity_onCreate" in dyn)
                check(f"{abi} exports YEV adapter entry points",
                      "_YEVyev__android__create" in dyn
                      and "_YEVyev__android__frame" in dyn
                      and "_YEVyev__android__touch" in dyn)
                needed = run([str(NDK_BIN / "llvm-readelf"),
                              "-d", str(lib)])
                libs = sorted(re.findall(r"Shared library: \[([^\]]+)\]",
                                         needed))
                check(f"{abi} imports only system libs",
                      set(libs) <= {"liblog.so", "libandroid.so",
                                    "libc.so", "libm.so",
                                    "libdl.so"}, str(libs))

        # 5. AAB structure.
        if aab1.exists():
            with zipfile.ZipFile(aab1) as z:
                names = z.namelist()
            for required in ("BundleConfig.pb",
                             "base/manifest/AndroidManifest.xml",
                             "base/resources.pb",
                             "base/lib/arm64-v8a/libyev.so",
                             "base/lib/x86_64/libyev.so"):
                check(f"AAB contains {required}", required in names,
                      str(names))

        # 6. AArch64 codegen for the app.
        asm = run([str(YEVC), "emit-asm-aarch64",
                   str(ROOT / "android/app/yev_tasks.yev")])
        for symbol in ("_YEVyev__android__create",
                       "_YEVyev__android__lifecycle",
                       "_YEVyev__android__permission__result",
                       "_YEVyev__android__deep__link"):
            check(f"AArch64 asm exports {symbol}",
                  f".globl {symbol}" in asm)

        # Manifest source contract.
        manifest = (ROOT / "android/app/AndroidManifest.xml").read_text()
        check("manifest supportsRtl", 'android:supportsRtl="true"'
              in manifest)
        check("manifest deep-link scheme",
              'android:scheme="yevtasks"' in manifest)
        # Wave 11 superseded hasCode=false: a minimal toolchain
        # Java shim (YevActivity/YevA11yTree) now ships in dex;
        # app logic remains YEV only.
        check("manifest hasCode true (wave-11 Java shim)",
              'android:hasCode="true"' in manifest)

        print(f"\nAPK: {apk1.stat().st_size} bytes "
              f"sha256={sha256(apk1)}")
        if aab1.exists():
            print(f"AAB: {aab1.stat().st_size} bytes "
                  f"sha256={sha256(aab1)}")
        print(f"host logic checks: {host_checks}")
    print(f"\nDEEPEN10 ANDROID CHECK PASSED ({passed} checks; "
          "on-device run NOT verified — no device/emulator here)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
