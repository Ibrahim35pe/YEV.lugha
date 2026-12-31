# Closure batch 38 track E (2026-12-28) — «تطبيق خارجي» still exits

Ibrahim installed v1.2.3: the app still exits on the phone,
and edge clipping remains. Batches 35–37 fixed real load /
LR / hang defects, but none of them was this one.

## Root cause (measured on the exact shipped library)

The YEV GC only collects when the allocating thread is
GC-registered: `yev_gc_collect` skips collection when it
cannot find the caller's stack top, because it cannot scan
that stack for roots. A standalone executable registers its
main thread from `_start` (`yev_gc_init_main`, with
`yev_stack_base` set by the entry code). `libyev.so` has no
`_start`, and the Android bridge never registered any
thread — so in the app, collection was skipped **forever**
and every allocation leaked into the bump heap.

Measured by dlopen-ing the exact v1.2.3 x86_64 `libyev.so`
from the shipped APK (Android symbols stubbed) and calling
the bridge sequence create/lifecycle/os_settings/resize/
frame(810x1800):

- `yev_stack_base == 0` in the .so.
- RSS 37 MB after frame 1, +~29.5 MB per frame,
  354 MB after 12 frames, unbounded.

On the phone the bridge renders on window creation, resize,
redraw, content-rect, focus, insets/os-settings, resume and
every touch move, so the heap grows by tens of MB per
second of use until Android's low-memory killer terminates
the process — the app "exits". Batch 37 made frames
complete quickly, which is why v1.2.2 hung black while
v1.2.3 exits.

With thread registration (the fix below) the same library
plateaus: ~60 MB over 30 frames single-threaded, ~48 MB
with a separate render thread + main-thread a11y calls,
and the rebuilt v1.2.4 library ~44 MB over 30 frames
including triple re-registration of the main thread.

## Fix

1. **Bridge** (`android/yev_android_bridge.c`, also the
   `yevc mobile` template via include_str): register the
   main, bridge and sensor threads with the GC using exact
   stack bounds (`pthread_getattr_np` +
   `pthread_attr_getstack`, both API 21), before the first
   YEV allocation. A GC-heap root box holds the app handle
   (bridge `.bss` is outside the collector's
   `yev_bss_start/end` scan) plus a transient slot for
   Strings handed in from JNI threads; those Strings are
   now created under the bridge mutex. Bridge/sensor
   threads call `yev_gc_thread_exit` on exit and get
   8 MiB stacks (bionic pthread default is 1 MiB, far below
   the host/main stack YEV call chains are exercised on).
   Registration is logged (`gc: registered main thread
   stack=...`) so logcat proves it on device.
2. **Runtime** (all three): `yev_gc_register_locked` is
   idempotent per tid. Activity recreation re-registers the
   main thread; a duplicate slot for one tid would never
   park (the SIGUSR2 handler parks the first match), so
   the collector would time out and disable GC permanently.
3. **Clipping** (`android/app/yev_tasks.yev`): root padding
   16dp. With no root padding, checkbox/switch strokes and
   full-width buttons sat flush on the panel edge, clipped
   by half their stroke. Screenshot-verified inset now.

## Audit (hypotheses ruled out on the v1.2.3 APK)

- Dex: `YevActivity.<clinit>` calls
  `System.loadLibrary("yev")`; native method signatures in
  dex match the 7 JNI exports; manifest package/activity
  exported/`android.app.lib_name=yev`/providers/minSdk 21/
  targetSdk 34 all correct (aapt2 badging).
- ELF both ABIs: DT_NEEDED liblog/libandroid/libdl/libc
  only, BIND_NOW, no DT_TEXTREL, no PT_TLS, LOAD align
  16 KiB, relocations RELATIVE/GLOB_DAT/JUMP_SLOT only,
  init_array 2 entries, non-weak undefined symbols all in
  API-21 bionic (none libm-only), weak `__errno`/
  `__errno_location`/stdio resolve legally.
- Raw syscalls (arm64 runtime): futex, clock_gettime,
  sched_yield, tgkill, rt_sigaction/rt_sigreturn, getpid,
  gettid, munmap, mremap, mmap, madvise, getrandom — all
  in the Android app seccomp allowlist.
- Exit paths: `yev_rt_die` -> `exit(101)` on panic/OOM/
  depth; first allocation mmaps a 1 GiB chunk + 32 MiB
  granule table (virtual only). No abort/exit reachable in
  normal startup; the observed exit is the memory kill
  above, not a load failure (v1.2.2 reached a black frame).
- Stack: host self-test passes at 256 KiB stack limit, but
  bridge threads now get 8 MiB regardless (above).
- Font data: folded literal chain, 78,948 bytes unchanged
  (batch 37); frame renders correctly on host and in
  arm64 emulation (create/lifecycle/os/resize return 1).

## Verification

- Host self-test 89/89; cargo test --release 150/150.
- `scripts/check_closure38_e.py` (new) 0 failures, with and
  without the APK argument; `check_closure36.py` on the
  new APK 0 failures; build symbol/alignment/JNI audits
  pass both ABIs.
- Unicorn AArch64 on the new arm64 `libyev.so`: double
  registration + create/lifecycle/os_settings/resize OK.
- APK v1.2.4 (versionCode 6), same signing cert as v1.2.3
  (716cff71…), installs over it:
  `~/workspace/your_files/yev-app.apk`,
  sha256 `83cfb0bf935cdcf4e830f677a9aa46230782c216ff9307c6cf882f4c90db8c5c`,
  1,135,466 B. v1.2.3 backed up as
  `yev-app-v1.2.3-backup.apk`. Screenshot
  `yev-app-screenshot.png` is the host mui_render frame,
  not a device capture; phone verdict pending Ibrahim.
  Counter unchanged. No push until Ibrahim says ارفع.
