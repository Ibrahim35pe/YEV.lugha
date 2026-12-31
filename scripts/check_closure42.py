#!/usr/bin/env python3
"""Closure42: main-thread stack bounds + GC scan validation.

Root-cause candidates for تطبيق خارجي still exiting on tap
(SM-A315F/API 30) after closure41:
1. gc_register_current_thread called pthread_getattr_np
   on the main thread; bionic's main-thread path reads
   /proc/self/maps itself and SIGABRTs on read/parse
   failure (Chromium avoids the call for this reason).
   The bridge now parses the maps itself (graceful
   failure) and only uses pthread_getattr_np off-main.
2. The collector scanned [saved_sp, stack_top) blindly;
   a thread parked on an alternate signal stack would
   walk unmapped memory. All three runtimes now validate
   bounds (nonzero, sp < top, span <= 32 MiB) and abort
   the cycle (resume + skip sweep) on implausible bounds.
3. Spawn protocol: spawner announces before pthread_create,
   abort on failure; main registers before first alloc.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


bridge = (ROOT / "android/yev_android_bridge.c").read_text()
check("main thread never pthread_getattr_np",
      "gettid() != getpid()" in bridge
      and bridge.index("gettid() != getpid()")
      < bridge.index("pthread_getattr_np(pthread_self()"))
check("maps parse for stack top",
      'fopen("/proc/self/maps", "r")' in bridge)
check("spawner announces before create",
      bridge.index("yev_gc_spawn_begin();\n    int result")
      < bridge.index("pthread_create(thread, &attr"))
check("spawn abort on create failure",
      "if (result != 0) yev_gc_spawn_abort();" in bridge)
check("main registers before box alloc",
      bridge.index('gc_register_current_thread("main", 0);')
      < bridge.index("g.gc_root_box = (void**)yev_rt_alloc_zero"))
for fn in ["runtime/yev_rt_aarch64.s", "runtime/yev_rt.s",
           "runtime/yev_rt_syscall.s"]:
    rt = (ROOT / fn).read_text()
    check(f"{fn} validates scan bounds",
          ".Lgc_bad_bounds:" in rt and ".Lgc_val_loop:" in rt)
print(f"{len(fails)} failures")
sys.exit(1 if fails else 0)
