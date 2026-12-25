#!/usr/bin/env python3
"""Mobile tools end-to-end proof (`yevc mobile ...`).

Real flow, no mocks, in a temporary directory:
  1. `mobile init` scaffolds yev.toml ([mobile] + permissions with
     reasons + privacy inventory), src/main.yev,
     android/AndroidManifest.xml, ios/Info.plist and
     ios/PrivacyInfo.xcprivacy; the entry still compiles with the
     normal project build.
  2. `mobile check` passes the scaffold, then refuses (exit 1,
     named finding codes): permission without a reason, cleartext
     http://, an embedded secret (value never echoed), sensitive
     data in a notification, a missing privacy inventory, invalid
     applicationId / BundleIdentifier, an unknown permission, and
     platform files that drift from the declarations.
  3. `mobile privacy` writes a JSON + text report from the
     declarations and refuses when the inventory is missing.
  4. `mobile release` writes a readiness report + CycloneDX SBOM
     and honestly reports NOT ready (no release keystore, no AAB
     bundler, macOS/Xcode + Apple Developer account for iOS, Play
     account) instead of claiming a build.
  5. `mobile android` / `mobile ios` regenerate platform files
     from yev.toml (declared permissions only, usage descriptions
     from the reasons) and refuse undeclared platforms.

Requires target/debug/yevc (cargo build first).
"""
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
YEVC = os.path.join(ROOT, "target", "debug", "yevc")


def run(cmd, td, expect=0):
    env = dict(os.environ)
    for var in ("YEV_REGISTRY", "YEV_REQUIRE_SIGNATURE",
                "YEV_TRUSTED_PUBLIC_KEYS", "YEV_SIGNING_KEY_FILE",
                "ANDROID_HOME", "ANDROID_SDK_ROOT",
                "YEV_ANDROID_KEYSTORE", "ANDROID_KEYSTORE"):
        env.pop(var, None)
    # Isolate HOME so a developer machine's ~/Android/sdk or signing
    # material cannot make the release report look ready.
    env["HOME"] = os.path.join(td, "home")
    os.makedirs(env["HOME"], exist_ok=True)
    r = subprocess.run(cmd, capture_output=True, text=True, env=env,
                       timeout=120)
    if expect is not None:
        assert r.returncode == expect, (
            f"{cmd} exit {r.returncode} (expected {expect}):\n"
            f"{r.stdout}{r.stderr}")
    return r


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def clone(td, src, name):
    dst = os.path.join(td, name)
    shutil.copytree(src, dst)
    return dst


def main():
    assert os.path.isfile(YEVC), "build first: cargo build"
    with tempfile.TemporaryDirectory() as td:
        # ---- 1. init ----
        app = os.path.join(td, "store")
        out = run([YEVC, "mobile", "init", app,
                   "--name", "متجر فازي",
                   "--id", "com.example.store",
                   "--permission",
                   "camera=Scan product barcodes you point at"], td).stdout
        assert "initialized mobile project" in out, out
        for rel in ("yev.toml", "src/main.yev",
                    "android/AndroidManifest.xml", "ios/Info.plist",
                    "ios/PrivacyInfo.xcprivacy"):
            assert os.path.isfile(os.path.join(app, rel)), rel
        toml = read(os.path.join(app, "yev.toml"))
        for needle in ("[mobile]", 'id = "com.example.store"',
                       'platforms = ["android", "ios"]',
                       "min_android = 24", 'min_ios = "15.0"',
                       "[mobile.permissions]", "[mobile.privacy]",
                       "camera = \"Scan product barcodes"):
            assert needle in toml, (needle, toml)
        manifest = read(os.path.join(app, "android/AndroidManifest.xml"))
        ET.fromstring(manifest)  # well-formed XML
        for perm in ("android.permission.INTERNET",
                     "android.permission.POST_NOTIFICATIONS",
                     "android.permission.CAMERA"):
            assert perm in manifest, perm
        for perm in ("RECORD_AUDIO", "ACCESS_FINE_LOCATION",
                     "READ_CONTACTS"):
            assert perm not in manifest, f"undeclared {perm} generated"
        assert 'package="com.example.store"' in manifest
        assert 'usesCleartextTraffic="false"' in manifest
        with open(os.path.join(app, "ios/Info.plist"), "rb") as f:
            plist = plistlib.load(f)
        assert plist["CFBundleIdentifier"] == "com.example.store"
        assert plist["CFBundleDisplayName"] == "متجر فازي"
        assert plist["NSCameraUsageDescription"] == \
            "Scan product barcodes you point at"
        assert "NSMicrophoneUsageDescription" not in plist
        assert plist["NSAppTransportSecurity"][
            "NSAllowsArbitraryLoads"] is False
        with open(os.path.join(app, "ios/PrivacyInfo.xcprivacy"),
                  "rb") as f:
            privacy_manifest = plistlib.load(f)
        assert privacy_manifest["NSPrivacyTracking"] is False
        collected = {d["NSPrivacyCollectedDataType"] for d in
                     privacy_manifest["NSPrivacyCollectedDataTypes"]}
        assert collected == {
            "NSPrivacyCollectedDataTypeEmailAddress",
            "NSPrivacyCollectedDataTypeProductInteraction"}, collected
        # The scaffold is a normal YEV project too.
        run([YEVC, "check", os.path.join(app, "src/main.yev")], td)
        run([YEVC, "build", app], td)
        print("[ok] mobile init: scaffold + platform files, builds")

        # init refusals
        bad = os.path.join(td, "bad-id")
        r = run([YEVC, "mobile", "init", bad, "--name", "X",
                 "--id", "com.example.my-app"], td, expect=1)
        assert "invalid id" in r.stderr, r.stderr
        assert not os.path.exists(os.path.join(bad, "yev.toml"))
        run([YEVC, "mobile", "init", os.path.join(td, "noid"),
             "--name", "X"], td, expect=2)
        run([YEVC, "mobile", "init", app, "--name", "Again",
             "--id", "com.example.again"], td, expect=1)
        run([YEVC, "mobile"], td, expect=2)
        run([YEVC, "mobile", "frobnicate", app], td, expect=2)
        help_out = run([YEVC, "--help"], td).stdout
        assert "yevc mobile init" in help_out and \
            "yevc mobile release" in help_out, help_out
        print("[ok] mobile init: invalid/missing id and re-init refused")

        # ---- 2. check passes the scaffold ----
        out = run([YEVC, "mobile", "check", app], td).stdout
        assert "0 errors" in out, out
        report = json.loads(run([YEVC, "mobile", "check", app,
                                 "--json"], td).stdout)
        assert report["errors"] == 0 and report["id"] == \
            "com.example.store", report
        print("[ok] mobile check: scaffold passes (text + JSON)")

        # ---- 3. privacy report ----
        out = run([YEVC, "mobile", "privacy", app], td).stdout
        assert "Privacy report" in out and "account_email" in out, out
        privacy = json.loads(read(os.path.join(
            app, "mobile/privacy.json")))
        assert os.path.isfile(os.path.join(app, "mobile/privacy.txt"))
        assert privacy["any_tracking"] is False
        assert privacy["any_data_shared"] is False
        perms = {p["name"]: p for p in privacy["permissions"]}
        assert perms["camera"]["ios_usage_key"] == \
            "NSCameraUsageDescription"
        assert perms["camera"]["android_permissions"] == \
            ["android.permission.CAMERA"]
        data = {d["type"]: d for d in privacy["data_collected"]}
        assert data["account_email"]["linked_to_identity"] is True
        assert data["app_usage"]["used_for_tracking"] is False
        assert "not legal advice" in privacy["disclaimer"]
        print("[ok] mobile privacy: JSON + text from declarations")

        # ---- 4. release readiness (honest NOT ready) ----
        r = run([YEVC, "mobile", "release", app], td, expect=1)
        assert "NOT ready" in r.stdout, r.stdout
        for needle in ("release signing keystore", "AAB",
                       "Google Play developer account",
                       "Apple Developer account", "SBOM"):
            assert needle in r.stdout, (needle, r.stdout)
        if sys.platform != "darwin":
            assert "macOS + Xcode" in r.stdout, r.stdout
        release = json.loads(read(os.path.join(
            app, "mobile/release.json")))
        assert os.path.isfile(os.path.join(app, "mobile/release.txt"))
        assert release["ready"] is False
        artifacts = {a["artifact"]: a for a in release["artifacts"]}
        assert set(artifacts) == {"Android APK",
                                  "Android AAB (Google Play)",
                                  "iOS archive", "iOS IPA"}, artifacts
        assert all(not a["ready"] and a["missing"]
                   for a in artifacts.values())
        sbom = json.loads(read(os.path.join(
            app, "mobile/sbom.cyclonedx.json")))
        assert sbom["bomFormat"] == "CycloneDX", sbom
        assert release["sbom"] == "mobile/sbom.cyclonedx.json"
        print("[ok] mobile release: NOT ready with named gaps + SBOM")

        # ---- 5. platform regeneration fixes drift ----
        drift = clone(td, app, "drift")
        manifest_path = os.path.join(drift, "android/AndroidManifest.xml")
        write(manifest_path, read(manifest_path).replace(
            "</manifest>",
            '    <uses-permission '
            'android:name="android.permission.RECORD_AUDIO" />\n'
            "</manifest>"))
        plist_path = os.path.join(drift, "ios/Info.plist")
        write(plist_path, read(plist_path).replace(
            "    <key>NSCameraUsageDescription</key>\n"
            "    <string>Scan product barcodes you point at</string>\n",
            ""))
        r = run([YEVC, "mobile", "check", drift], td, expect=1)
        assert "undeclared-permission" in r.stdout, r.stdout
        assert "missing-usage-description" in r.stdout, r.stdout
        run([YEVC, "mobile", "android", drift], td)
        run([YEVC, "mobile", "ios", drift], td)
        assert "RECORD_AUDIO" not in read(manifest_path)
        assert "NSCameraUsageDescription" in read(plist_path)
        run([YEVC, "mobile", "check", drift], td)
        print("[ok] mobile android/ios: regenerate, drift refused first")

        # ---- 6. check refusals, one defect at a time ----
        def defect(name, mutate, code):
            proj = clone(td, app, name)
            mutate(proj)
            r = run([YEVC, "mobile", "check", proj], td, expect=1)
            assert code in r.stdout, (name, code, r.stdout)
            return proj, r

        def no_reason(proj):
            p = os.path.join(proj, "yev.toml")
            write(p, read(p).replace(
                'camera = "Scan product barcodes you point at"',
                'camera = ""'))
        proj, _ = defect("no-reason", no_reason,
                         "permission-without-reason")
        run([YEVC, "mobile", "android", proj], td, expect=1)
        run([YEVC, "mobile", "privacy", proj], td, expect=1)

        def cleartext(proj):
            p = os.path.join(proj, "src/main.yev")
            write(p, read(p) +
                  '\nlet api = "http://api.insecure.test/v1";\n')
        defect("cleartext", cleartext, "cleartext-http")

        secret_value = "sk_live_1234567890abcdefXYZ"
        def embedded_secret(proj):
            p = os.path.join(proj, "src/main.yev")
            write(p, read(p) +
                  f'\nlet api_key = "{secret_value}";\n')
        _, r = defect("secret", embedded_secret, "embedded-secret")
        assert secret_value not in r.stdout + r.stderr, \
            "check must never echo the secret value"

        def sensitive_notif(proj):
            p = os.path.join(proj, "src/main.yev")
            write(p, read(p) +
                  '\nfn remind(code: String) -> Int { '
                  'notify_user("Your OTP is " + code); return 0; }\n')
        defect("notif", sensitive_notif, "sensitive-notification")

        def no_inventory(proj):
            p = os.path.join(proj, "yev.toml")
            text = read(p)
            write(p, text[:text.index("[mobile.privacy]")])
        proj, _ = defect("no-inventory", no_inventory,
                         "privacy-inventory-missing")
        run([YEVC, "mobile", "privacy", proj], td, expect=1)
        run([YEVC, "mobile", "ios", proj], td, expect=1)

        def bad_bundle(proj):
            p = os.path.join(proj, "yev.toml")
            write(p, read(p).replace(
                'bundle_id = "com.example.store"',
                'bundle_id = "com.example.my_store"'))
        defect("bad-bundle", bad_bundle, "invalid-bundle-id")

        def bad_app_id(proj):
            p = os.path.join(proj, "yev.toml")
            write(p, read(p).replace(
                'application_id = "com.example.store"',
                'application_id = "com.example.my-store"'))
        defect("bad-app-id", bad_app_id, "invalid-application-id")

        def unknown_perm(proj):
            p = os.path.join(proj, "yev.toml")
            write(p, read(p).replace(
                "[mobile.privacy]",
                'telepathy = "Read the user mind for convenience."\n'
                "\n[mobile.privacy]"))
        proj, _ = defect("unknown-perm", unknown_perm,
                         "unknown-permission")
        run([YEVC, "mobile", "android", proj], td, expect=1)
        print("[ok] mobile check: every defect refused with its code")

        # ---- 7. single-platform project ----
        droid = os.path.join(td, "droid")
        run([YEVC, "mobile", "init", droid, "--name", "Droid",
             "--id", "com.example.droid",
             "--platforms", "android"], td)
        assert os.path.isfile(os.path.join(
            droid, "android/AndroidManifest.xml"))
        assert not os.path.exists(os.path.join(droid, "ios"))
        run([YEVC, "mobile", "check", droid], td)
        r = run([YEVC, "mobile", "ios", droid], td, expect=1)
        assert "not declared" in r.stderr, r.stderr
        run([YEVC, "mobile", "release", droid], td, expect=1)
        release = json.loads(read(os.path.join(
            droid, "mobile/release.json")))
        assert {a["artifact"] for a in release["artifacts"]} == {
            "Android APK", "Android AAB (Google Play)"}
        print("[ok] android-only project: ios refused, scoped report")

    print("mobile_tools_e2e: all checks passed")


if __name__ == "__main__":
    main()
