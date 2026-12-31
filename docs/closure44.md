# Closure batch 44 — تطبيق خارجي crashed too; crash report unreachable

تطبيق خارجي v1.0.0 crashed instantly on Ibrahim's Samsung
SM-A315F (API 30), same as تطبيق خارجي. The batch-43 crash banner
never showed.

## Emulator claim — unverifiable here

The other AI claims six stacked defects and emulator proof
(old crashed, new worked). This VM has no emulator package,
no system image, and no /dev/kvm, so that run cannot be
reproduced here. Static audits instead:

- Packaging exonerated: manifest/dex/JNI/signing/alignment
  clean; every strong undefined symbol in the shipped arm64
  libyev.so exists in API-30 bionic; weak glibc names
  (__errno_location, stdin/stdout/stderr) are guarded.
- All six named defects (glibc symbols, missing
  loadLibrary, LR overwrite, >8-args offset, list_set
  clobber, cond-branch widening) verified FIXED in current
  code and in the shipped تطبيق خارجي binary disassembly. The
  fixes did reach the APK this time.
- Full runtime LR/register audit: one new minor defect,
  yev_rt_io_watch_open clobbered saved x19 on the
  inotify_add_watch error path. Fixed (48-byte frame,
  errno at [sp,32]).

## Why the crash banner never appeared

By construction: the record is written on launch N but
displayed on launch N+1 only inside the YEV app after the
entire startup (GC registration, create, UI rebuild, bridge
thread, window, first frame) posts a frame. A deterministic
early crash dies at the same point every launch, before any
frame, so the banner is unreachable forever. Crashes before
the native handler installs (loadLibrary/dlopen/providers)
record nothing at all.

## Fixes

1. Pure-Java YevLauncher is now the MAIN/LAUNCHER activity.
   It loads no native code, reads yev_crash.txt and the
   starting marker, and shows the previous crash reason in
   an Arabic Android dialog before YevActivity loads
   libyev. Manifest generation + shim templates updated in
   src/mobile_tools.rs.
2. Starting marker: launcher writes yev_starting.txt before
   starting YevActivity; bridge deletes it after the first
   posted frame. Marker present next launch with no crash
   record = died during load/early native startup.
3. Sensor/adapter JNI probing deferred until after the
   first posted frame (pending_probe on bridge thread);
   it sat between tap and first frame for an app that
   wants no sensors.
4. Handler hardening: bridge-thread alt stack, fatal
   signals blocked in sa_mask, crash_first_frame_done
   reset per creation.
5. io_watch_open x19 fix above.

## Deliverable

تطبيق خارجي v1.0.1 versionCode 2, same package/key, installs
over v1.0.0. Host self-test 70/70, cargo test --release
153/153, fmt/clippy clean, check_closure44 0 failures.
Screenshot host-rendered, not device capture. Phone
verdict pending Ibrahim: if it still crashes, the next
launch shows the recorded reason on screen for a
screenshot — that is the discriminator now.
