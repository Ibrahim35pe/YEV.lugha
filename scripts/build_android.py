#!/usr/bin/env python3
"""M6: build a YEV Android APK (arm64-v8a, NativeActivity, no Java code).
Usage: build_android.py <file.yev> <output.apk>
           [--version-code N] [--version-name X] [--keystore PATH]
Requires Android SDK/NDK under ~/Android (override with ANDROID_HOME).

Signing uses a stable debug keystore kept in the project at
android/debug.keystore (generated once, then reused, so every build
has the same signature and installs over the previous one; it is
git-ignored). Override with --keystore or $YEV_KEYSTORE. This is a
debug key with the well-known password "android" -- use your own
keystore for release builds.
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Prefer an explicitly built yevc (e.g. CARGO_TARGET_DIR), else the
# in-tree debug build.
YEVC = os.environ.get(
    "YEVC",
    os.path.join(
        os.environ.get("CARGO_TARGET_DIR", os.path.join(ROOT, "target")),
        "debug",
        "yevc",
    ),
)
ANDROID = os.environ.get("ANDROID_HOME", os.path.expanduser("~/Android/sdk"))
NDK_BIN = os.path.join(
    ANDROID, "ndk/26.3.11579264/toolchains/llvm/prebuilt/linux-x86_64/bin"
)
CLANG = os.path.join(NDK_BIN, "aarch64-linux-android21-clang")
BUILD_TOOLS = os.path.join(ANDROID, "build-tools/34.0.0")
ANDROID_JAR = os.path.join(ANDROID, "platforms/android-34/android.jar")
KEYTOOL = os.path.expanduser("~/Android/jdk-17.0.21.1+2/bin/keytool")
DEFAULT_KEYSTORE = os.path.join(ROOT, "android", "debug.keystore")


def run(cmd):
    print("+", " ".join(cmd))
    env = dict(os.environ)
    jdk = os.path.expanduser("~/Android/jdk-17.0.21.1+2")
    if os.path.isdir(jdk):
        env["JAVA_HOME"] = jdk
        env["PATH"] = os.path.join(jdk, "bin") + ":" + env.get("PATH", "")
    subprocess.run(cmd, check=True, env=env)


def ensure_keystore(path):
    """Generate the debug keystore once; reuse it on later builds."""
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        print(f"reusing keystore: {path}")
        return
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    print(f"generating stable debug keystore: {path}")
    run([
        KEYTOOL, "-genkeypair", "-keystore", path,
        "-storepass", "android", "-keypass", "android",
        "-alias", "androiddebugkey", "-keyalg", "RSA", "-keysize", "2048",
        "-validity", "10000", "-dname", "CN=YEV Debug,O=YEV,C=EG",
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", help="YEV source file")
    parser.add_argument("output", help="output .apk path")
    parser.add_argument("--version-code", type=int, default=1)
    parser.add_argument("--version-name", default="0.1.0")
    parser.add_argument(
        "--keystore",
        default=os.environ.get("YEV_KEYSTORE", DEFAULT_KEYSTORE),
        help="signing keystore (default: android/debug.keystore, kept across builds)",
    )
    args = parser.parse_args()
    if args.version_code < 1:
        parser.error("--version-code must be >= 1")
    src, output = args.src, os.path.abspath(args.output)
    if not os.path.isfile(src):
        print(f"error: source file not found: {src}", file=sys.stderr)
        return 2
    if not os.path.isfile(YEVC):
        print(f"error: yevc not found at {YEVC} (build it first: cargo build)",
              file=sys.stderr)
        return 2
    for tool in [CLANG, os.path.join(BUILD_TOOLS, "aapt2"),
                 os.path.join(BUILD_TOOLS, "zipalign"),
                 os.path.join(BUILD_TOOLS, "apksigner"), ANDROID_JAR]:
        if not os.path.exists(tool):
            print(f"error: Android tool not found: {tool} "
                  f"(set ANDROID_HOME)", file=sys.stderr)
            return 2
    ensure_keystore(args.keystore)
    with tempfile.TemporaryDirectory() as td:
        asm = os.path.join(td, "yev.s")
        with open(asm, "w") as f:
            subprocess.run([YEVC, "emit-asm-aarch64", src], stdout=f, check=True)
        lib = os.path.join(td, "libyev.so")
        run([
            CLANG, "-shared", "-o", lib, asm,
            os.path.join(ROOT, "android/yev_android_bridge.s"),
            "-llog", "-landroid",
        ])
        # aapt2's --version-code/--version-name do not override the
        # manifest attributes, so inject the requested values into a
        # temporary copy of the manifest.
        with open(os.path.join(ROOT, "android/AndroidManifest.xml")) as f:
            manifest = f.read()
        manifest = re.sub(r'android:versionCode="[^"]*"',
                          f'android:versionCode="{args.version_code}"', manifest)
        manifest = re.sub(r'android:versionName="[^"]*"',
                          f'android:versionName="{args.version_name}"', manifest)
        manifest_path = os.path.join(td, "AndroidManifest.xml")
        with open(manifest_path, "w") as f:
            f.write(manifest)
        unsigned = os.path.join(td, "unsigned.apk")
        run([
            os.path.join(BUILD_TOOLS, "aapt2"), "link",
            "-o", unsigned,
            "-I", ANDROID_JAR,
            "--manifest", manifest_path,
            "--min-sdk-version", "21",
            "--target-sdk-version", "34",
            "--version-code", str(args.version_code),
            "--version-name", args.version_name,
        ])
        with zipfile.ZipFile(unsigned, "a") as z:
            z.write(lib, "lib/arm64-v8a/libyev.so")
        aligned = os.path.join(td, "aligned.apk")
        run([os.path.join(BUILD_TOOLS, "zipalign"), "-f", "4", unsigned, aligned])
        run([
            os.path.join(BUILD_TOOLS, "apksigner"), "sign",
            "--ks", args.keystore, "--ks-pass", "pass:android",
            "--key-pass", "pass:android",
            "--out", output, aligned,
        ])
        run([os.path.join(BUILD_TOOLS, "apksigner"), "verify", output])
    print(f"built: {output} ({os.path.getsize(output)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
