#!/usr/bin/env python3
"""Closure44: تطبيق خارجي crashed on phone; crash banner never
showed because it rendered inside the crashing startup path.
Fixes: pure-Java YevLauncher shows previous crash before any
native load + starting marker, sensor/adapter probing deferred
until after first frame, io_watch_open x19 clobber fixed.
No emulator/KVM on this VM: other AI's emulator claim is
unverifiable here; packaging + shipped-lib audits exonerated
load path, six named defects verified fixed in shipped lib.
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


launcher = (ROOT / "android/java/com/yev/tasks/YevLauncher.java").read_text()
check("launcher loads no native code",
      "System.loadLibrary" not in launcher)
check("launcher reads crash record", "yev_crash.txt" in launcher)
check("launcher starting marker", "yev_starting.txt" in launcher)
check("launcher Arabic dialog", "تقرير عطل" in launcher)

tools = (ROOT / "src/mobile_tools.rs").read_text()
check("manifest launcher activity", "YevLauncher" in tools)
check("shim templates include launcher",
      tools.count("YevLauncher.java") >= 2)

bridge = (ROOT / "android/yev_android_bridge.c").read_text()
check("probing deferred pending_probe", "pending_probe = 1" in bridge)
check("probe runs after first frame",
      "crash_first_frame_done && g.pending_probe" in bridge)
check("marker cleared after first frame",
      "yev_starting.txt" in bridge and "unlink(marker)" in bridge)
check("first-frame flag reset per creation",
      "crash_first_frame_done = 0" in bridge)

rt = (ROOT / "runtime/yev_rt_aarch64.s").read_text()
seg = rt.split("yev_rt_io_watch_open:")[1].split("yev_rt_io_watch_close")[0]
check("io_watch_open errno slot not saved-x19",
      "str x0, [sp, 32]" in seg and "str x0, [sp, 16]" not in seg)

apk = ROOT / "apps/external/build/android/external-app.apk"
if apk.exists():
    z = zipfile.ZipFile(apk)
    dex = z.read("classes.dex")
    lib = z.read("lib/arm64-v8a/libyev.so")
    check("APK dex has launcher", b"YevLauncher" in dex)
    check("APK dex+lib have marker",
          b"yev_starting.txt" in dex and b"yev_starting.txt" in lib)
else:
    check("APK exists", False)

print(f"{len(fails)} failures")
sys.exit(1 if fails else 0)
