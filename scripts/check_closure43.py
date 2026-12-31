#!/usr/bin/env python3
"""Closure43: new app تطبيق خارجي (com.yev.external) replaces
تطبيق خارجي at Ibrahim's order, built via `yevc mobile init` +
`yevc mobile build` from apps/external/.

Checks: app contract complete, no INTERNET permission,
generated bridge carries the batch37-42 fixes (it is
include_str! of android/yev_android_bridge.c, re-parameterised),
generated manifest has the closure38-a cutout mode (generator
fixed in src/mobile_tools.rs), persistence format versioned +
checksummed, host self-test present.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = ROOT / "apps" / "external-app"
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


main = (APP / "src" / "main.yev").read_text()
contract = [
    "yev_android_create", "yev_android_resize",
    "yev_android_lifecycle", "yev_android_touch",
    "yev_android_key", "yev_android_text",
    "yev_android_permission_result", "yev_android_deep_link",
    "yev_android_frame", "yev_android_state_info",
    "yev_android_os_settings", "yev_android_permission_state",
    "yev_android_a11y_tree", "yev_android_a11y_action",
    "yev_android_a11y_set_text",
    "yev_android_poll_announcement",
    "yev_android_haptic_pattern", "yev_android_share_text",
    "yev_android_file_result", "yev_android_shared_text",
    "yev_android_secure_payload", "yev_android_secure_restore",
    "yev_android_secure_result", "yev_android_sensors_wanted",
    "yev_android_sensor_capabilities",
    "yev_android_sensor_status", "yev_android_adapter_facts",
    "yev_android_sensor_event",
]
check("all 28 contract functions defined",
      all(f"fn {name}(" in main for name in contract))
check("imports std via relative path",
      'import "../../../std/mobile_ui.yev";' in main
      and 'import "../../../std/mobile.yev";' in main)
check("versioned checksummed persistence",
      "YEVHISAB1" in main and "mob_checksum" in main
      and "corrupt_recovered" in main)
check("host self-test present",
      "YEV EXTERNAL HOST TEST PASSED" in main)

toml = (APP / "yev.toml").read_text()
check("package id com.yev.external",
      'id = "com.yev.external"' in toml)
check("no internet permission declared",
      "internet" not in toml.split("[mobile.permissions]")[1]
      .split("[mobile.privacy]")[0])

manifest = (APP / "android" / "AndroidManifest.xml").read_text()
check("manifest package + label",
      'package="com.yev.external"' in manifest)
check("manifest has no INTERNET",
      "android.permission.INTERNET" not in manifest)
check("manifest cutout shortEdges (closure38-a parity)",
      'android:windowLayoutInDisplayCutoutMode="shortEdges"'
      in manifest)
gen = (ROOT / "src" / "mobile_tools.rs").read_text()
check("generator emits cutout mode",
      "windowLayoutInDisplayCutoutMode" in gen)
check("bridge template is include_str of fixed bridge",
      'include_str!("../android/yev_android_bridge.c")' in gen)

bridge = (APP / "android" / "yev_android_bridge.c").read_text()
for marker in ["current_stack_top", "yev_gc_spawn_begin",
               "closure37", "closure38", "closure39",
               "closure42"]:
    check(f"generated bridge carries {marker}",
          marker in bridge)
check("generated bridge JNI renamed to external-app",
      "Java_com_yev_hisabati_" in bridge
      and "Java_com_yev_tasks_" not in bridge)
# Crash self-report (addition): handler in bridge template,
# breadcrumbs, Java reporter, app banner + dismiss.
src_bridge = (ROOT / "android" / "yev_android_bridge.c").read_text()
for marker in ["crash_signal_handler", "crash_install",
               "YEV_STAGE_FIRST_FRAME",
               "crash_set_stage(YEV_STAGE_WINDOW",
               "crash_set_stage(YEV_STAGE_CREATE_APP",
               "sigaltstack", "SA_ONSTACK", "yev_crash.txt"]:
    check(f"bridge crash reporter: {marker}",
          marker in src_bridge and marker.split("(")[0] in bridge)
check("generated bridge has crash handler",
      "crash_signal_handler" in bridge)
logic = (ROOT / "android" / "yev_android_logic.h").read_text()
check("crash stages + formatter in logic header",
      "YEV_STAGE_FIRST_FRAME" in logic
      and "yev_crash_format" in logic)
java = (ROOT / "android" / "java" / "com" / "yev" / "tasks"
        / "YevActivity.java").read_text()
check("java uncaught-exception reporter",
      "installCrashReporter" in java
      and "yev_crash.txt" in java)
gen_java = (APP / "android" / "java" / "com" / "yev"
            / "external-app" / "YevActivity.java").read_text()
check("generated java has crash reporter",
      "installCrashReporter" in gen_java)
check("app crash banner + dismiss",
      "إخفاء تقرير العطل" in main
      and "his_read_crash_report" in main
      and "crash screenshot ppm rendered" in main)
print(f"{len(fails)} failures")
sys.exit(1 if fails else 0)
