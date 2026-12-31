#!/usr/bin/env python3
"""Closure45: phone crash report YEVCrash1 signal=0 stage=12
msg=IllegalStateException: Accessibility off. Did you forget
to check that? Sending accessibility events while no a11y
service runs kills the app (external spec item 10). Fix:
accessibilityEnabled() guard (AccessibilityManager.isEnabled)
before every sendAccessibilityEventUnchecked and
announceForAccessibility, plus IllegalStateException catch
for the check/send race, in template + تطبيق خارجي copy.
"""
import pathlib
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


for rel in ("android/java/com/yev/tasks/YevActivity.java",
            "apps/external/android/java/com/yev/external-app/"
            "YevActivity.java"):
    src = (ROOT / rel).read_text()
    check(rel + " isEnabled guard",
          "manager.isEnabled()" in src
          and "accessibilityEnabled()" in src)
    check(rel + " single guarded unchecked send",
          src.count("a11yHost.sendAccessibilityEventUnchecked")
          == 1
          and src.count("sendA11yEventUnchecked(event)") == 2)
    check(rel + " announce guarded + caught",
          "if (!accessibilityEnabled())" in src
          and "catch (IllegalStateException e)" in src)

apk = ROOT / "apps/external/build/android/external-app.apk"
if apk.exists():
    z = zipfile.ZipFile(apk)
    dex = z.read("classes.dex")
    check("APK dex has accessibilityEnabled guard",
          b"accessibilityEnabled" in dex)
    check("APK dex has launcher", b"YevLauncher" in dex)
else:
    check("APK exists", False)

print("failures:", len(fails))
sys.exit(1 if fails else 0)
