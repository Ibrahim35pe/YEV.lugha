# Closure batch 42 — main-thread stack bounds, GC scan validation

Ibrahim screenshot: تطبيق خارجي v1.2.8 still closed due to
error on SM-A315F/API 30, Android suggesting clear cache.

## Audits (parallel, evidence-based)
- Build/APK: shipped lib byte-identical to head rebuild,
  all prior fixes present in disassembly, ELF/dex/manifest
  clean. No load-time fatal.
- GC/signal: sigaction/flags/restorer/ucontext/futex/
  seccomp all correct. Remaining: unvalidated stack-scan
  bounds, invisible roots.
- Bridge/Java: highest candidate below.

## Root-cause candidate (engine/bridge, not the app)
`gc_register_current_thread` called
`pthread_getattr_np(pthread_self(), …)` for the main
thread inside `ANativeActivity_onCreate`, before app
creation. Bionic answers non-main threads from pthread
state, but for the main thread it reads/parses
`/proc/self/maps` itself and SIGABRTs if that fails —
Chromium avoids exactly this call on Android's main
thread for that reason. The return-value check cannot
catch an internal abort. Introduced with GC thread
registration (closure38-e); every version since inherits
it. Logcat signature: `ANativeActivity_onCreate entered`
then abort in libc, never `gc: registered main thread`.

## Fixes
- Bridge derives the main thread's stack top by parsing
  `/proc/self/maps` itself (mapping containing a stack
  address; graceful NULL on failure, never abort).
  `pthread_getattr_np` only for bridge-created threads.
- Collector validates every stack-scan bound in all
  three runtimes (aarch64 + both x86-64): nonzero,
  saved_sp < stack_top, span ≤ 32 MiB (real stacks are
  8 MiB). Implausible bounds — e.g. a thread parked on
  an alternate signal stack far from its registered top
  — abort the cycle (resume world, skip sweep) instead
  of walking unmapped memory. Parked saved_sp aligned
  down to 8 before scanning.
- Spawn protocol: spawner calls `yev_gc_spawn_begin`
  before `pthread_create`, `yev_gc_spawn_abort` on
  failure; child registration completes the spawn.
  Main registers before the root-box allocation and
  re-registers with the box.

## Deliverables
- تطبيق خارجي v1.2.9 vc11 (same key, installs over v1.2.8).
- Screenshot: host-rendered, not device capture.
Phone verdict pending Ibrahim. Not pushed.
