#!/usr/bin/env python3
"""Closure40 regression checks: engine-vs-app bisect verdict.

Root cause (batch40): AArch64 yev_rt_alloc_zero spilled only
x0-x19/x29/x30, so a heap object held only in x20-x28 across
an allocating call (string_from/concat seq in x21, read_file
buffer in x20) was invisible to the GC stack scan and could
be swept in the second alloc, then written through dangling.
First frame allocates >16MiB, so a collect lands during
startup every launch. Engine/runtime fault, not the app:
saved-state parser, packaging, dex and manifest audited
clean; minimal-app bisect shares the same runtime path.

Checks:
1. alloc_zero and free spill x20-x28 (272-byte frame).
2. Bridge clears dirty before render_locked (redraw kept).
3. MediaRecorder(Context) API-31 guarded.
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
for fn in ("yev_rt_alloc_zero:", "yev_rt_free:"):
    body = rt.split(fn, 1)[1].split("\n    .globl", 1)[0]
    check(f"{fn} spills x20-x28",
          all(t in body for t in (
              "stp x20, x21, [sp, 176]",
              "stp x22, x23, [sp, 192]",
              "stp x24, x25, [sp, 208]",
              "stp x26, x27, [sp, 224]",
              "str x28, [sp, 240]",
              "sub sp, sp, 272",
              "add sp, sp, 272")))
bridge = (ROOT / "android/yev_android_bridge.c").read_text()
i = bridge.find("int should_render")
seg = bridge[i:i + 600]
check("dirty cleared before render_locked",
      0 <= seg.find("g.dirty = 0;") < seg.find("render_locked();"))
java = (ROOT / "android/java/com/yev/tasks/"
        "YevHardwareSessions.java").read_text()
check("MediaRecorder(Context) API31-guarded",
      "Build.VERSION.SDK_INT >= 31" in java
      and "new MediaRecorder()" in java)
print(f"{len(fails)} failures")
sys.exit(1 if fails else 0)
