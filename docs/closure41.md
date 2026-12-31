# Closure batch 41 — GC signal handler restorer (engine)

Ibrahim: both تطبيق خارجي v1.2.7 and hello still exit
immediately on SM-A315F/API 30.

## Audits (parallel, evidence-based)
- Java/JNI: no fatal contract defect in source or either
  shipped APK (names, signatures, subclassing, onCreate
  order, providers, dex all correct).
- Packaging: exonerated (signing, alignment, ABI, SDK,
  all strong undefined symbols resolvable at API 30,
  identical bridge code in both APKs).
- Native startup: fatal found below.

## Root cause
AArch64 `yev_gc_install_handler` installed the SIGUSR2
stop-the-world handler with flags `0x10000004`
(SA_SIGINFO|SA_RESTART) and a NULL restorer. The x86-64
twin uses `0x14000004` (adds SA_RESTORER) plus a restorer
trampoline; `yev_recover_install` in the same AArch64
file also sets SA_RESTORER + restorer. Without it a
parked thread has no rt_sigreturn trampoline to return
through. First GC collection during startup (bridge
thread renders first frame, main thread parks) kills the
app on device; host tests and Unicorn emulation never
park a real thread, so they never saw it. Engine/runtime
fault, not the app.

## Fixes
- `yev_gc_stw_restorer` trampoline (rt_sigreturn, 139),
  flags `0x14000004`, restorer field set. Verified in
  shipped lib disassembly (`mov x8,#0x8b; svc`).
- `-mno-outline-atomics` for arm64 in
  scripts/build_android_app.py and src/mobile_tools.rs:
  no compiler-rt cpu-features probing constructor at
  dlopen on device.
- scripts/check_closure41.py regression checks.

## Deliverables
- تطبيق خارجي v1.2.8 vc10 (same key, installs over v1.2.7),
  sha256 748adff3…
- hello40 rebuilt with fixed lib/dex, sha256 6f283d29…
- Screenshot: host-rendered, not device capture.
Phone verdict pending Ibrahim. Not pushed.
Verification: cargo test --release 153/153, fmt clean,
clippy --all-targets -D warnings clean,
check_closure41/40 0 failures, symbol/JNI audits pass.
