#!/usr/bin/env python3
"""Build the YEV Tasks Android app: signed APK (+ AAB).

The app is written only in YEV (android/app/yev_tasks.yev) and
adapted by android/yev_android_bridge.c. This script is the
reproducible release path (mobile spec 13.1 / 13.4):

  yevc emit-asm-aarch64 / emit-asm   (YEV -> native, per ABI)
  NDK clang -shared                  (libyev.so per ABI)
  javac + d8                         (toolchain Java shim dex:
                                      accessibility provider,
                                      warm intents, pickers —
                                      the app stays pure YEV)
  aapt2 compile + link               (resources, manifest, icon)
  zipalign + apksigner               (signed APK, verified)
  bundletool build-bundle/validate   (AAB for store channels,
                                      when bundletool is present)

ABIs: arm64-v8a (devices) and x86_64 (emulators). Reproducible:
fixed zip timestamps, stripped native libs, no build paths or
dates embedded; two runs from the same tree produce identical
APK bytes (checked by scripts/check_deepen10_android.py).

Usage:
  build_android_app.py [--out-dir DIR] [--version-code N]
                       [--version-name X] [--keystore PATH]
                       [--no-aab]
Signing reuses android/debug.keystore (stable debug key,
password "android"); pass --keystore / $YEV_KEYSTORE with your
own key for release. Requires Android SDK/NDK under ~/Android
(override with ANDROID_HOME) and a built yevc (cargo build).

Stale-yevc gate (closure39-a): yevc embeds runtime/*.s via
include_str!, so an APK built with a yevc older than the
runtime/codegen sources silently ships the pre-fix runtime
(the Dec 27 APK carried the string_from LR overwrite that
closure36-f had already fixed in source). This script
refuses to build when any runtime/*.s or src/codegen*.rs is
not older than the yevc binary, and asserts the emitted
arm64 asm contains the fixed string_from (seq in x21, no
`str x0, [sp, #8]` LR-slot collision).
"""
import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_DIR = os.path.join(ROOT, "android", "app")
YEVC = os.environ.get(
    "YEVC",
    os.path.join(os.environ.get("CARGO_TARGET_DIR",
                                os.path.join(ROOT, "target")),
                 "debug", "yevc"))
ANDROID = os.environ.get("ANDROID_HOME",
                         os.path.expanduser("~/Android/sdk"))
NDK_BIN = os.path.join(
    ANDROID, "ndk/26.3.11579264/toolchains/llvm/prebuilt/"
             "linux-x86_64/bin")
BUILD_TOOLS = os.path.join(ANDROID, "build-tools/34.0.0")
ANDROID_JAR = os.path.join(ANDROID, "platforms/android-34/android.jar")
JDK = os.path.expanduser("~/Android/jdk-17.0.21.1+2")
KEYTOOL = os.path.join(JDK, "bin", "keytool")
JAVA = os.path.join(JDK, "bin", "java")
DEFAULT_KEYSTORE = os.path.join(ROOT, "android", "debug.keystore")
FIXED_DATE = (1980, 1, 1, 0, 0, 0)

# abi -> (yevc emit command, clang target prefix)
ABIS = {
    "arm64-v8a": ("emit-asm-aarch64", "aarch64-linux-android21-clang"),
    "x86_64": ("emit-asm", "x86_64-linux-android21-clang"),
}


def run(cmd, **kw):
    shown = " ".join(cmd)
    print("+", shown if len(shown) < 300 else shown[:300] + " ...")
    env = dict(os.environ)
    env["ZERO_AR_DATE"] = "1"
    env["SOURCE_DATE_EPOCH"] = "0"
    if os.path.isdir(JDK):
        env["JAVA_HOME"] = JDK
        env["PATH"] = os.path.join(JDK, "bin") + ":" + env.get("PATH", "")
    subprocess.run(cmd, check=True, env=env, **kw)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def runtime_source_paths(root=ROOT):
    """Sources yevc embeds / is generated from: a yevc older
    than any of these may embed a stale runtime."""
    paths = sorted(glob.glob(os.path.join(root, "runtime", "*.s")))
    paths += sorted(glob.glob(os.path.join(root, "src",
                                           "codegen*.rs")))
    return paths


def assert_yevc_fresh(yevc=YEVC, root=ROOT):
    """Refuse a stale yevc (closure39-a): the binary must be
    strictly newer than every runtime/*.s and
    src/codegen*.rs, else the APK embeds whatever runtime
    that binary was built with, fixed or not."""
    if not os.path.isfile(yevc):
        raise SystemExit(
            f"error: yevc not found: {yevc} (run: cargo build)")
    yevc_mtime = os.path.getmtime(yevc)
    sources = runtime_source_paths(root)
    if not sources:
        raise SystemExit(
            f"error: no runtime/*.s or src/codegen*.rs under "
            f"{root}; cannot verify yevc freshness, refusing "
            f"to build an APK from an unverified binary")
    stale = [p for p in sources
             if os.path.getmtime(p) >= yevc_mtime]
    if stale:
        rel = [os.path.relpath(p, root) for p in stale]
        raise SystemExit(
            "error: stale yevc: "
            f"{yevc} is not newer than {rel}; it embeds the "
            "runtime from when it was built, so this APK "
            "could ship a pre-fix runtime (closure39-a). "
            "Rebuild first: cargo build")
    print(f"yevc freshness ok: {yevc} newer than "
          f"{len(sources)} runtime/codegen sources")


# The pre-fix string_from stored the seq pointer at [sp, 8],
# the saved-x30 (LR) slot; `ret` jumped into the heap object.
_LR_COLLISION = re.compile(r"\bstr\s+x0,\s*\[sp,\s*#?8\]")


def string_from_body(asm_text):
    """The yev_rt_string_from body of emitted asm, or None."""
    start = asm_text.find("\nyev_rt_string_from:")
    if start < 0:
        if asm_text.startswith("yev_rt_string_from:"):
            start = -1
        else:
            return None
    body = asm_text[start + 1:]
    end = body.find("\n    .globl ")
    if end >= 0:
        body = body[:end]
    return body


def assert_fixed_string_from(asm_text, abi):
    """Assert emitted arm64 asm carries the closure36-f
    string_from fix, whatever binary produced it: frame
    `stp x29, x30, [sp, -48]!`, seq kept in callee-saved
    x21, and no `str x0, [sp, #8]` LR overwrite."""
    if abi != "arm64-v8a":
        return
    body = string_from_body(asm_text)
    problems = []
    if body is None:
        problems.append("yev_rt_string_from missing")
    else:
        if "stp x29, x30, [sp, -48]!" not in body:
            problems.append(
                "missing `stp x29, x30, [sp, -48]!` frame")
        if "mov x21, x0" not in body:
            problems.append("seq pointer not kept in x21 "
                            "(missing `mov x21, x0`)")
        if _LR_COLLISION.search(body):
            problems.append(
                "`str x0, [sp, #8]` overwrites saved LR (x30)")
    if problems:
        raise SystemExit(
            f"error: emitted {abi} asm has the pre-fix "
            f"yev_rt_string_from ({'; '.join(problems)}); "
            "the yevc that emitted it embeds a stale "
            "runtime (closure39-a). Rebuild first: "
            "cargo build")
    print(f"string_from audit {abi}: fixed pattern present "
          "(stp -48 frame, seq in x21, no LR collision)")


def bundletool_cmd():
    """Command prefix for bundletool, or None if unavailable.

    $BUNDLETOOL_JAR may point at the standalone fat jar. The
    bundletool in a Gradle cache is a library jar (no main
    manifest), so it is run by main class with the cache on the
    classpath."""
    jar = os.environ.get("BUNDLETOOL_JAR")
    if jar and os.path.isfile(jar):
        return [JAVA, "-jar", jar]
    cache = os.path.expanduser(
        "~/.gradle/caches/modules-2/files-2.1")
    found = sorted(glob.glob(os.path.join(
        cache, "com.android.tools.build/bundletool/*/*/"
               "bundletool-*.jar")))
    if not found:
        return None
    jars = [j for j in sorted(glob.glob(
        os.path.join(cache, "**", "*.jar"), recursive=True))
        if "sources" not in j]
    return [JAVA, "-cp", ":".join(jars),
            "com.android.tools.build.bundletool.BundleToolMain"]


def ensure_keystore(path):
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        print(f"reusing keystore: {path}")
        return
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    print(f"generating stable debug keystore: {path}")
    run([KEYTOOL, "-genkeypair", "-keystore", path,
         "-storepass", "android", "-keypass", "android",
         "-alias", "androiddebugkey", "-keyalg", "RSA",
         "-keysize", "2048", "-validity", "10000",
         "-dname", "CN=YEV Debug,O=YEV,C=EG"])


def audit_undefined_symbols(abi, lib):
    """Fail the build if libyev.so references a symbol absent
    from the API-21 bionic stubs. BIND_NOW resolves every
    symbol at dlopen, so one glibc-only name (the closure35
    crash: __errno_location) makes the app exit on tap
    before any YEV code runs. Weak symbols are exempt."""
    triple = {"arm64-v8a": "aarch64-linux-android",
              "x86_64": "x86_64-linux-android"}[abi]
    stub_dir = os.path.join(
        ANDROID, "ndk/26.3.11579264/toolchains/llvm/prebuilt/"
        "linux-x86_64/sysroot/usr/lib", triple, "21")
    nm = os.path.join(NDK_BIN, "llvm-nm")
    avail = set()
    for name in ("libc.so", "liblog.so", "libandroid.so",
                 "libdl.so", "libm.so"):
        out = subprocess.run([nm, "-D", os.path.join(stub_dir, name)],
                             capture_output=True, text=True)
        for line in out.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 3:
                avail.add(parts[2].split("@")[0])
    out = subprocess.run([nm, "-D", lib],
                         capture_output=True, text=True, check=True)
    missing = []
    for line in out.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == "U":
            sym = parts[1].split("@")[0]
            if sym not in avail:
                missing.append(sym)
    if missing:
        raise SystemExit(
            f"{abi}: undefined symbols absent from API-21 "
            f"bionic (app would fail to load): {missing}")
    print(f"symbol audit {abi}: all undefined symbols exist "
          f"at API 21")
    # closure36-f audits: 16 KiB LOAD alignment (16 KiB
    # page devices refuse 4 KiB-aligned libraries) and the
    # exact JNI/NativeActivity exports the Java shim and
    # framework resolve by name.
    readelf = os.path.join(NDK_BIN, "llvm-readelf")
    out = subprocess.run([readelf, "-l", lib],
                         capture_output=True, text=True,
                         check=True).stdout
    for line in out.splitlines():
        parts = line.split()
        if parts and parts[0] == "LOAD":
            align = int(parts[-1], 16)
            if align < 16384:
                raise SystemExit(
                    f"{abi}: LOAD align {hex(align)} < 16 KiB "
                    f"(app would fail to load on 16 KiB-page "
                    f"devices)")
    out = subprocess.run([nm, "-D", "--defined-only", lib],
                         capture_output=True, text=True,
                         check=True).stdout
    exported = {line.split()[-1] for line in out.splitlines()
                if len(line.split()) >= 3}
    required = {
        "ANativeActivity_onCreate",
        "Java_com_yev_tasks_YevActivity_nativeWarmIntent",
        "Java_com_yev_tasks_YevActivity_nativePermissionResult",
        "Java_com_yev_tasks_YevActivity_nativeFileResult",
        "Java_com_yev_tasks_YevActivity_nativeOsSettings",
        "Java_com_yev_tasks_YevActivity_nativeA11yTree",
        "Java_com_yev_tasks_YevActivity_nativeA11yAction",
        "Java_com_yev_tasks_YevActivity_nativeExportText",
    }
    absent = sorted(required - exported)
    if absent:
        raise SystemExit(
            f"{abi}: missing JNI/NativeActivity exports "
            f"{absent} (UnsatisfiedLinkError on tap)")
    print(f"alignment+JNI audit {abi}: LOAD >= 16 KiB, "
          f"all {len(required)} exports present")


def build_native_libs(td):
    libs = {}
    src = os.path.join(APP_DIR, "yev_tasks.yev")
    bridge = os.path.join(ROOT, "android", "yev_android_bridge.c")
    for abi, (emit, clang) in ABIS.items():
        asm = os.path.join(td, f"yev-{abi}.s")
        with open(asm, "w") as f:
            subprocess.run([YEVC, emit, src], stdout=f, check=True)
        with open(asm) as f:
            assert_fixed_string_from(f.read(), abi)
        lib = os.path.join(td, abi, "libyev.so")
        os.makedirs(os.path.dirname(lib), exist_ok=True)
        # closure41: no outline atomics — the compiler-rt
        # cpu-features constructor probes ID registers /
        # ro.arch at dlopen on device; plain LL/SC atomics
        # need no load-time probing on Cortex-A55.
        extra = (["-mno-outline-atomics"]
                 if abi == "arm64-v8a" else [])
        run([os.path.join(NDK_BIN, clang), "-shared", "-O2",
             *extra,
             "-Wall", "-Wextra", "-Werror",
             "-fno-ident", "-Wdate-time",
             # The YEV runtime references its own writable
             # globals PC-relative; bind them locally so the
             # shared library links on x86_64 as well as arm64.
             "-Wl,-Bsymbolic",
             # 16 KiB page-size devices (Android 15+): LOAD
             # segments must be 16 KiB aligned or the library
             # fails to load and the app exits on tap.
             "-Wl,-z,max-page-size=16384",
             "-o", lib, asm, bridge, "-llog", "-landroid"])
        run([os.path.join(NDK_BIN, "llvm-strip"), "--strip-all", lib])
        audit_undefined_symbols(abi, lib)
        libs[abi] = lib
        print(f"native lib {abi}: {os.path.getsize(lib)} bytes")
    return libs


def build_dex(td):
    """Compile the toolchain Java shim to classes.dex.

    The shim (android/java/com/yev/tasks/) is embedder code,
    not app code: TalkBack's AccessibilityNodeProvider,
    onNewIntent and onActivityResult cannot be reached from
    native code. Deterministic inputs: sorted sources, no
    debug info, fixed d8 min-api."""
    java_dir = os.path.join(ROOT, "android", "java")
    sources = []
    for dirpath, _dirs, files in os.walk(java_dir):
        for name in sorted(files):
            if name.endswith(".java"):
                sources.append(os.path.join(dirpath, name))
    if not sources:
        print("error: no Java shim sources found", file=sys.stderr)
        sys.exit(2)
    javac = os.path.join(JDK, "bin", "javac")
    if not os.path.exists(javac):
        javac = shutil.which("javac") or "javac"
    classes = os.path.join(td, "shim-classes")
    os.makedirs(classes, exist_ok=True)
    run([javac, "-encoding", "UTF-8", "-source", "8",
         "-target", "8", "-g:none", "-cp", ANDROID_JAR,
         "-d", classes] + sources)
    class_files = []
    for dirpath, _dirs, files in os.walk(classes):
        for name in sorted(files):
            if name.endswith(".class"):
                class_files.append(os.path.join(dirpath, name))
    dex_dir = os.path.join(td, "dex")
    os.makedirs(dex_dir, exist_ok=True)
    run([os.path.join(BUILD_TOOLS, "d8"), "--lib", ANDROID_JAR,
         "--min-api", "21", "--output", dex_dir] + class_files)
    dex = os.path.join(dex_dir, "classes.dex")
    print(f"shim dex: {os.path.getsize(dex)} bytes")
    return dex


def compile_resources(td, proto=False):
    res_dir = os.path.join(APP_DIR, "res")
    flat = []
    for dirpath, _dirs, files in os.walk(res_dir):
        for name in sorted(files):
            if name.endswith(".xml"):
                flat.append(os.path.join(dirpath, name))
    compiled = os.path.join(td, "compiled-res" + ("-proto" if proto else ""))
    os.makedirs(compiled, exist_ok=True)
    # --proto-format is a link-time option; compile is shared.
    cmd = [os.path.join(BUILD_TOOLS, "aapt2"), "compile",
           "-o", compiled]
    cmd += flat
    run(cmd)
    return [os.path.join(compiled, n)
            for n in sorted(os.listdir(compiled))]


def link_apk(td, libs, dex, version_code, version_name, proto=False):
    with open(os.path.join(APP_DIR, "AndroidManifest.xml")) as f:
        manifest = f.read()
    manifest = re.sub(r'android:versionCode="[^"]*"',
                      f'android:versionCode="{version_code}"', manifest)
    manifest = re.sub(r'android:versionName="[^"]*"',
                      f'android:versionName="{version_name}"', manifest)
    manifest_path = os.path.join(td, "AndroidManifest.xml")
    with open(manifest_path, "w") as f:
        f.write(manifest)
    unsigned = os.path.join(td, "unsigned-proto.apk" if proto
                            else "unsigned.apk")
    cmd = [os.path.join(BUILD_TOOLS, "aapt2"), "link",
           "-o", unsigned, "-I", ANDROID_JAR,
           "--manifest", manifest_path,
           "--min-sdk-version", "21",
           "--target-sdk-version", "34",
           "--version-code", str(version_code),
           "--version-name", version_name]
    if proto:
        cmd.append("--proto-format")
    cmd += compile_resources(td, proto=proto)
    run(cmd)
    if not proto:
        with zipfile.ZipFile(unsigned, "a",
                             zipfile.ZIP_DEFLATED) as z:
            info = zipfile.ZipInfo("classes.dex",
                                   date_time=FIXED_DATE)
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            with open(dex, "rb") as f:
                z.writestr(info, f.read())
            for abi in sorted(libs):
                info = zipfile.ZipInfo(
                    f"lib/{abi}/libyev.so", date_time=FIXED_DATE)
                info.external_attr = 0o644 << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                with open(libs[abi], "rb") as f:
                    z.writestr(info, f.read())
    return unsigned


def build_aab(td, libs, dex, version_code, version_name, keystore,
              out_path):
    """Assemble an Android App Bundle with bundletool."""
    bundletool = bundletool_cmd()
    if not bundletool:
        print("note: bundletool not found; AAB skipped "
              "(set BUNDLETOOL_JAR)")
        return None
    proto_apk = link_apk(td, libs, dex, version_code,
                         version_name, proto=True)
    base = os.path.join(td, "bundle", "base")
    os.makedirs(os.path.join(base, "manifest"), exist_ok=True)
    with zipfile.ZipFile(proto_apk) as z:
        for name in z.namelist():
            if name == "AndroidManifest.xml":
                target = os.path.join(base, "manifest",
                                      "AndroidManifest.xml")
            elif name == "resources.pb":
                target = os.path.join(base, "resources.pb")
            elif name.startswith("res/"):
                target = os.path.join(base, name)
            else:
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as f:
                f.write(z.read(name))
    for abi, lib in libs.items():
        dest = os.path.join(base, "lib", abi, "libyev.so")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(lib, dest)
    dex_dest = os.path.join(base, "dex", "classes.dex")
    os.makedirs(os.path.dirname(dex_dest), exist_ok=True)
    shutil.copyfile(dex, dex_dest)
    module_zip = os.path.join(td, "base.zip")
    with zipfile.ZipFile(module_zip, "w",
                         zipfile.ZIP_DEFLATED) as z:
        for dirpath, _dirs, files in os.walk(base):
            for name in sorted(files):
                full = os.path.join(dirpath, name)
                rel = os.path.relpath(full, base)
                info = zipfile.ZipInfo(rel, date_time=FIXED_DATE)
                info.external_attr = 0o644 << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                with open(full, "rb") as f:
                    z.writestr(info, f.read())
    run(bundletool + ["build-bundle",
         f"--modules={module_zip}", f"--output={out_path}",
         "--overwrite"])
    run(bundletool + ["validate",
         f"--bundle={out_path}"])
    # Sign the bundle (jarsigner, same key as the APK).
    run([os.path.join(JDK, "bin", "jarsigner"),
         "-keystore", keystore, "-storepass", "android",
         "-keypass", "android", out_path, "androiddebugkey"])
    print(f"built AAB: {out_path} ({os.path.getsize(out_path)} bytes)")
    print(f"sha256: {sha256(out_path)}")
    return out_path


def write_sbom_and_privacy(out_dir, apk, version_code,
                             version_name):
    """Per-release SBOM (CycloneDX 1.5) + privacy report
    (closure stage 10). Components are the shipped files
    with SHA-256 hashes; the privacy report is derived from
    the manifest actually packaged, not hand-maintained."""
    components = []
    with zipfile.ZipFile(apk) as z:
        for name in sorted(z.namelist()):
            data = z.read(name)
            components.append({
                "type": "file",
                "name": name,
                "hashes": [{
                    "alg": "SHA-256",
                    "content": hashlib.sha256(data).hexdigest(),
                }],
                "properties": [{
                    "name": "yev:size-bytes",
                    "value": str(len(data)),
                }],
            })
    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "metadata": {
            "component": {
                "type": "application",
                "name": "com.yev.tasks",
                "version": version_name,
                "properties": [{
                    "name": "yev:version-code",
                    "value": str(version_code),
                }],
            },
        },
        "components": components,
    }
    sbom_path = os.path.join(out_dir, "yev-tasks.sbom.json")
    with open(sbom_path, "w") as f:
        json.dump(sbom, f, indent=2, sort_keys=True)
        f.write("\n")
    with open(os.path.join(APP_DIR, "AndroidManifest.xml")) as f:
        manifest = f.read()
    permissions = sorted(set(re.findall(
        r'uses-permission android:name="([^"]+)"', manifest)))
    features = sorted(set(re.findall(
        r'uses-feature android:name="([^"]+)"', manifest)))
    privacy = {
        "package": "com.yev.tasks",
        "versionName": version_name,
        "versionCode": version_code,
        "permissions": permissions,
        "optionalFeatures": features,
        "internetPermission":
            "android.permission.INTERNET" in permissions,
        "allowBackup": 'android:allowBackup="true"' in manifest,
        "cleartextTraffic":
            'android:usesCleartextTraffic="true"' in manifest,
        "dataCollection": "none: no INTERNET permission, "
                          "all state stays on device",
    }
    privacy_path = os.path.join(out_dir,
                                "yev-tasks.privacy.json")
    with open(privacy_path, "w") as f:
        json.dump(privacy, f, indent=2, sort_keys=True)
        f.write("\n")
    print(f"wrote SBOM: {sbom_path}")
    print(f"wrote privacy report: {privacy_path}")
    return sbom_path, privacy_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir",
                        default=os.path.join(APP_DIR, "build"))
    parser.add_argument("--version-code", type=int, default=1)
    parser.add_argument("--version-name", default="1.0.0")
    parser.add_argument("--keystore",
                        default=os.environ.get("YEV_KEYSTORE",
                                               DEFAULT_KEYSTORE))
    parser.add_argument("--no-aab", action="store_true")
    args = parser.parse_args()
    if args.version_code < 1:
        parser.error("--version-code must be >= 1")
    for tool in [YEVC, ANDROID_JAR,
                 os.path.join(BUILD_TOOLS, "aapt2"),
                 os.path.join(BUILD_TOOLS, "zipalign"),
                 os.path.join(BUILD_TOOLS, "apksigner")]:
        if not os.path.exists(tool):
            print(f"error: required tool not found: {tool}",
                  file=sys.stderr)
            return 2
    # closure39-a: never package an APK from a yevc older
    # than the runtime/codegen sources it embeds.
    assert_yevc_fresh()
    os.makedirs(args.out_dir, exist_ok=True)
    ensure_keystore(args.keystore)
    with tempfile.TemporaryDirectory() as td:
        libs = build_native_libs(td)
        dex = build_dex(td)
        unsigned = link_apk(td, libs, dex, args.version_code,
                            args.version_name)
        aligned = os.path.join(td, "aligned.apk")
        run([os.path.join(BUILD_TOOLS, "zipalign"),
             "-f", "4", unsigned, aligned])
        apk = os.path.join(args.out_dir, "yev-tasks.apk")
        run([os.path.join(BUILD_TOOLS, "apksigner"), "sign",
             "--ks", args.keystore, "--ks-pass", "pass:android",
             "--key-pass", "pass:android",
             "--out", apk, aligned])
        run([os.path.join(BUILD_TOOLS, "apksigner"), "verify",
             "--verbose", apk])
        # v4 signature sidecar; not part of the deliverable.
        idsig = apk + ".idsig"
        if os.path.exists(idsig):
            os.remove(idsig)
        print(f"built APK: {apk} ({os.path.getsize(apk)} bytes)")
        print(f"sha256: {sha256(apk)}")
        write_sbom_and_privacy(args.out_dir, apk,
                               args.version_code,
                               args.version_name)
        if not args.no_aab:
            build_aab(td, libs, dex, args.version_code,
                      args.version_name, args.keystore,
                      os.path.join(args.out_dir, "yev-tasks.aab"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
