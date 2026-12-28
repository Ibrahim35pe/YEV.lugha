#!/usr/bin/env python3
"""Closure41: GC STW handler restorer on AArch64.

Root cause: yev_gc_install_handler installed SIGUSR2 with
flags 0x10000004 (SA_SIGINFO|SA_RESTART) and a NULL
restorer. The x86-64 twin uses 0x14000004
(SA_SIGINFO|SA_RESTORER|SA_RESTART) plus a restorer
trampoline, as does yev_recover_install in the same file.
Without SA_RESTORER/restorer a parked thread has no
rt_sigreturn trampoline; first GC collection during
startup (bridge thread renders, main parks) kills the app
on device while host/emulation never parks a real thread.
Also: -mno-outline-atomics in both Android build paths so
dlopen runs no cpu-features probing constructor.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


rt = (ROOT / "runtime/yev_rt_aarch64.s").read_text()
seg = rt.split("yev_gc_install_handler:", 1)[1].split("svc 0", 1)[0]
check("gc restorer trampoline exists",
      "yev_gc_stw_restorer:\n    mov x8, 139\n    svc 0" in rt)
check("gc handler flags SA_SIGINFO|SA_RESTORER|SA_RESTART",
      "movk x9, 0x1400, lsl 16" in seg)
check("gc handler restorer field set",
      "yev_gc_stw_restorer" in seg and "str x9, [sp, 32]" in seg)
check("no outline atomics in build script",
      "-mno-outline-atomics" in
      (ROOT / "scripts/build_android_app.py").read_text())
check("no outline atomics in mobile_tools",
      "-mno-outline-atomics" in
      (ROOT / "src/mobile_tools.rs").read_text())
print(f"{len(fails)} failures")
sys.exit(1 if fails else 0)
