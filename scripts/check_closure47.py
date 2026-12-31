#!/usr/bin/env python3
"""Closure47: new app تطبيق خارجي (com.yev.external v1.0.0 vc1), a
brand-new Arabic RTL habit tracker at Ibrahim's order (not
تطبيق خارجي, not تطبيق خارجي), scaffolded with `yevc mobile init` and
built with `yevc mobile build` from apps/external/.

Checks: full yev_android_* contract identical to تطبيق خارجي,
generated bridge identical to تطبيق خارجي modulo app name (so
batch45 a11y guard + batch46 deadlock fix are present),
yev.toml android-only / vibration-only / habits privacy,
manifest VIBRATE only, YEVEXTERNAL1 checksummed persistence,
seeded examples, streak/week logic, host self-test present,
APK dex/lib markers.
"""
import pathlib
import re
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = ROOT / "apps" / "external-app"
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


main = (APP / "src" / "main.yev").read_text()
his = (ROOT / "apps" / "external-app" / "src" / "main.yev").read_text()


def entry_points(text):
    return sorted(re.findall(r"^fn (yev_android_\w+)", text, re.M))


check("entry points identical to external-app (30)",
      entry_points(main) == entry_points(his)
      and len(entry_points(main)) == 30)
check("habit domain present",
      all(s in main for s in (
          "ada_streak", "ada_week", "ada_toggle_today",
          "ada_delete_habit", "YEVEXTERNAL1", "time_ms()",
          "قراءة عشر صفحات", "المشي ثلاثين دقيقة",
          "شرب الماء")))
check("no finance leftovers",
      all(s not in main for s in (
          "his_", "HisabatiApp", "kinds", "amount_draft")))
check("crash self-report + a11y + frame cache",
      all(s in main for s in (
          "ada_read_crash_report", "yev_android_a11y_tree",
          "frame_caches", "mui_render_over")))

toml = (APP / "yev.toml").read_text()
check("yev.toml version/platforms/min_android",
      'version = "1.0.0"' in toml
      and 'platforms = ["android"]' in toml
      and "min_android = 21" in toml)
check("yev.toml vibration only, habits privacy",
      "vibration =" in toml
      and "internet" not in toml
      and "notifications" not in toml
      and "account_email" not in toml
      and "app_usage" not in toml
      and "habits =" in toml)

manifest = (APP / "android" / "AndroidManifest.xml").read_text()
check("manifest VIBRATE only",
      "android.permission.VIBRATE" in manifest
      and "INTERNET" not in manifest
      and "POST_NOTIFICATIONS" not in manifest)

bridge = (APP / "android" / "yev_android_bridge.c").read_text()
his_bridge = (ROOT / "apps" / "external-app" / "android"
              / "yev_android_bridge.c").read_text()
norm = lambda t, a, b: t.replace(a, "APP").replace(b, "APP")
check("bridge identical to external-app modulo name",
      norm(bridge, "external-app", "تطبيق خارجي")
      == norm(his_bridge, "external-app", "تطبيق خارجي"))
check("batch46 do_probe fix in bridge",
      "int do_probe = 0;" in bridge)
java = (APP / "android" / "java" / "com" / "yev" / "external-app"
        / "YevActivity.java").read_text()
check("batch45 a11y guard + batch46 dedup in Java",
      "accessibilityEnabled()" in java
      and "lastOsSettings" in java)

apk = APP / "build" / "android" / "external-app.apk"
if apk.exists():
    z = zipfile.ZipFile(apk)
    dex = z.read("classes.dex")
    check("APK dex loadLibrary + a11y guard + dedup",
          b"loadLibrary" in dex
          and b"accessibilityEnabled" in dex
          and b"lastOsSettings" in dex)
    libs = [n for n in z.namelist() if n.endswith("libyev.so")]
    check("APK has libyev.so (arm64 + x86_64)", len(libs) == 2)
    lib = z.read("lib/arm64-v8a/libyev.so")
    check("APK lib carries external-app domain",
          "YEVEXTERNAL1".encode() in lib
          and "قراءة عشر صفحات".encode() in lib)
else:
    check("APK exists", False)

print("failures:", len(fails))
sys.exit(1 if fails else 0)
