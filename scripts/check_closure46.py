#!/usr/bin/env python3
"""Closure46: تطبيق خارجي v1.0.2 opened and rendered on device,
then ANR ("لا يستجيب"), buttons dead.

Root cause: bridge_thread held g.mutex across render_locked()
and then called push_sensor_capabilities()/push_adapter_facts()
(closure44 deferred probe) while still holding it. Both helpers
lock g.mutex themselves; the mutex is non-recursive
(PTHREAD_MUTEX_DEFAULT), so the bridge thread self-deadlocked
right after posting the first frame. Input was never drained
(dead buttons) and every main-thread callback/JNI entry then
blocked on the mutex forever (ANR).

Fix: probe after pthread_mutex_unlock. Hardening: Java
pushOsSettings dedups unchanged tuples (it fires per insets
dispatch) and yevA11yChanged returns early when accessibility
is off instead of posting to the main looper per redraw.
"""
import pathlib
import re
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


for rel in ("android/yev_android_bridge.c",
            "apps/external/android/yev_android_bridge.c"):
    src = (ROOT / rel).read_text()
    m = re.search(r"static void\* bridge_thread.*?\n\}\n", src, re.S)
    body = m.group(0) if m else ""
    unlock = body.find("pthread_mutex_unlock(&g.mutex);")
    probe = body.find("push_sensor_capabilities();")
    check(rel + " bridge_thread found", bool(body))
    check(rel + " probe after unlock (no self-deadlock)",
          0 <= unlock < probe)
    check(rel + " probe gated by do_probe",
          "int do_probe = 0;" in body and "if (do_probe)" in body)

for rel in ("android/java/com/yev/tasks/YevActivity.java",
            "apps/external/android/java/com/yev/external-app/"
            "YevActivity.java"):
    src = (ROOT / rel).read_text()
    check(rel + " os-settings dedup",
          "lastOsSettings" in src
          and "Arrays.equals(lastOsSettings" in src)
    check(rel + " a11yChanged early-out when off",
          "public void yevA11yChanged() {\n"
          "        // closure46" in src)

apk = ROOT / "apps/external/build/android/external-app.apk"
if apk.exists():
    z = zipfile.ZipFile(apk)
    dex = z.read("classes.dex")
    check("APK dex has os-settings dedup",
          b"lastOsSettings" in dex)
    libs = [n for n in z.namelist() if n.endswith("libyev.so")]
    check("APK has libyev.so", bool(libs))
else:
    check("APK exists", False)

print("failures:", len(fails))
sys.exit(1 if fails else 0)
