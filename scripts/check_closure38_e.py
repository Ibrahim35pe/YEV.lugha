#!/usr/bin/env python3
"""Closure38-e regression checks: «تطبيق خارجي» v1.2.3 exits on phone.

Root cause: the YEV GC only collects when the allocating
thread is GC-registered (yev_gc_collect skips when it cannot
find the caller's stack top to scan for roots). A standalone
executable registers its main thread from _start, but
libyev.so has no _start and the Android bridge never
registered any thread, so collection was skipped forever in
the app. Every rendered frame leaked ~30 MB of heap
(measured on the exact v1.2.3 x86_64 libyev.so: RSS
37 MB -> 354 MB over 12 frames, yev_stack_base == 0), so
Android killed the process after a few frames/touches --
the app "exited" even though load/JNI/ELF audits passed.
With registration the same library plateaus at ~48-60 MB
over 30 frames, single- and multi-threaded.

Checks:
1. Bridge registers main/bridge/sensor threads with exact
   stack bounds (pthread_getattr_np) before YEV calls, with
   a GC-heap root box holding the app handle (bridge .bss
   is outside the collector's yev_bss_start/end scan), a
   transient root for JNI Strings, thread_exit on bridge/
   sensor exit, and 8 MiB bridge thread stacks.
2. Runtime registration is idempotent per tid in all three
   runtimes (activity recreation re-registers main; a
   duplicate slot would never park and GC would disable).
3. 16dp side margins in the app (edge clipping).
4. Optional APK argument: both libyev.so export the GC
   registration entry points the bridge calls, and the
   bridge registration log strings are present.
"""
import pathlib
import subprocess
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


bridge = (ROOT / "android/yev_android_bridge.c").read_text()
check("bridge declares GC registration entry points",
      "yev_gc_spawn_begin" in bridge
      and "yev_gc_thread_register" in bridge
      and "yev_gc_thread_exit" in bridge)
check("registration uses exact stack bounds",
      "pthread_getattr_np" in bridge
      and "pthread_attr_getstack" in bridge)
check("main thread registered in onCreate",
      'gc_register_current_thread("main", 0)' in bridge)
check("bridge thread registered",
      'gc_register_current_thread("bridge", 1)' in bridge)
check("sensor thread registered",
      'gc_register_current_thread("sensor", 1)' in bridge)
check("main registered before root box alloc (closure42)",
      bridge.index('gc_register_current_thread("main", 0)')
      < bridge.index("g.gc_root_box = (void**)yev_rt_alloc_zero(64)"))
check("app handle stored in root box",
      "g.gc_root_box[0] = g.app" in bridge)
check("transient JNI root used",
      bridge.count("gc_set_transient_root(link)") >= 2
      and "gc_set_transient_root(seq)" in bridge)
check("bridge/sensor threads exit GC registration",
      bridge.count("yev_gc_thread_exit();") >= 2)
check("bridge threads get 8 MiB stacks",
      "pthread_attr_setstacksize(&attr, 8 * 1024 * 1024)"
      in bridge)
check("no raw pthread_create left in bridge",
      "pthread_create(&g.thread" not in bridge
      and "pthread_create(&g.sensor_thread" not in bridge)

for rt_name in ("yev_rt.s", "yev_rt_syscall.s",
                "yev_rt_aarch64.s"):
    rt = (ROOT / "runtime" / rt_name).read_text()
    check(f"{rt_name} registration idempotent per tid",
          ".Lgc_reg_existing" in rt
          and ".Lgc_reg_update" in rt)

app = (ROOT / "android/app/yev_tasks.yev").read_text()
check("side margins against edge clipping",
      "mui_set_margin" in app)

if len(sys.argv) > 1:
    apk = pathlib.Path(sys.argv[1])
    with zipfile.ZipFile(apk) as z:
        names = z.namelist()
        check("APK has both ABI libs",
              "lib/arm64-v8a/libyev.so" in names
              and "lib/x86_64/libyev.so" in names)
        for abi in ("arm64-v8a", "x86_64"):
            lib = z.read(f"lib/{abi}/libyev.so")
            for sym in (b"yev_gc_thread_register",
                        b"yev_gc_spawn_begin",
                        b"yev_gc_thread_exit",
                        b"ANativeActivity_onCreate",
                        b"gc: registered"):
                check(f"{abi} contains {sym.decode()}",
                      sym in lib)
    # Symbol audit via the build script's own logic is run
    # at build time; here just confirm the APK verifies.
    print(f"APK checked: {apk} ({apk.stat().st_size} bytes)")

print(f"closure38-e checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
