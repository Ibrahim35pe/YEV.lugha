# Closure 36-f — Android tap-crash: real root cause

APK v1.2.1 still exited immediately on tap after the
closure35 load fixes. Those fixes were real but not the
fatal defect on arm64.

## Root cause (proven by emulation)

`yev_rt_string_from` in `runtime/yev_rt_aarch64.s` stored
the allocated seq pointer at `[sp, 8]`:

```asm
stp x29, x30, [sp, -32]!   ; saved LR lives at [sp, 8]
...
bl  yev_rt_alloc_zero
str x0, [sp, 8]            ; overwrites saved x30 (LR)
...
ldp x29, x30, [sp], 32     ; x30 = heap seq pointer
ret                        ; jumps into the heap object
```

The first call on Android is the state-path string in
`ANativeActivity_onCreate`, before `android_create`, so
the process died the instant the app was tapped. The
x86-64 twin keeps the pointer in `r13`, which is why the
host self-test (89/89) and the x86_64 `libyev.so` from
the shipped APK both ran create/osSettings/lifecycle/
resize/frame/a11y cleanly while the phone crashed.

Evidence: Unicorn AArch64 emulation of the exact
arm64 `libyev.so` extracted from v1.2.1 (relocations
applied, libc/Android imports stubbed) — execution
reached `yev_rt_string_from`, returned to
`0x100000010` (the GC-heap seq object, chunk base + 16)
and faulted executing heap bytes. A whole-app asm audit
found exactly one saved-LR-slot write in the entire
generated arm64 program: this one.

Fix: keep the seq in callee-saved `x21` (frame 48),
mirroring `yev_rt_string_concat`.

## Ruled out (checked in the shipped v1.2.1 APK)

- `classes.dex` contains `System.loadLibrary("yev")` in
  `YevActivity.<clinit>`, `YevActivity`, `nativeOsSettings`.
- Manifest: package `com.yev.tasks`, activity exported,
  `android.app.lib_name=yev`, minSdk 21, targetSdk 34.
- All 7 `Java_com_yev_tasks_YevActivity_*` JNI exports +
  `ANativeActivity_onCreate` present; no `JNI_OnLoad`
  needed (name-mangled binding verified).
- DT_NEEDED: liblog/libandroid/libdl/libc only.
- Non-weak undefined symbols: all present in API-21
  bionic stubs (both ABIs). Weak undefined
  (`__errno_location`, `stdin/stdout/stderr` on arm64)
  resolve to 0 where absent — legal, not the crash.
- No copy relocations; GLOB_DAT/JUMP_SLOT only.

## Additional hardening in v1.2.2

- `-Wl,-z,max-page-size=16384`: LOAD alignment was
  0x1000; 16 KiB-page devices (Android 15+) refuse such
  libraries. Now 16384 on both ABIs, build-audited.
- `android:extractNativeLibs="true"` declared explicitly
  (native libs are deflated in the APK).
- Bridge logs `ANativeActivity_onCreate entered` before
  any YEV call, so a future tap-crash is diagnosable
  from logcat.
- Build script now audits LOAD alignment + required
  JNI/NativeActivity exports per ABI, on top of the
  existing undefined-symbol audit.
- `scripts/check_closure36.py`: saved-LR-slot audit of
  the arm64 runtime, build/manifest/dex guards, and a
  full APK audit (dex contents, alignment, DT_NEEDED,
  JNI exports, undefined-vs-bionic). It fails the old
  v1.2.1 APK (alignment) and passes v1.2.2 (0 failures).

## Verification

- Emulation of the new arm64 `libyev.so`:
  `yev_rt_string_from` returns normally;
  `android_create`, `os_settings`, `lifecycle` (start/
  resume), `resize` all return; `frame` progresses
  through canvas/glyph rendering (GC-heavy under
  emulation, no fault).
- Host x86_64 exact-APK library: create/osSettings/
  lifecycle/resize/frame(1080x1920)/a11y all pass;
  screenshot `yev-app-screenshot.png` is that real frame.
- APK v1.2.2 (versionCode 4), signed with the same key
  as v1.2.1 (cert SHA-256 716cff71…), apksigner v2/v3
  verified, symbol+alignment+JNI audits pass both ABIs.
  sha256 `542695eee89bd9bdc6dd7e87fd366805cb5fab8416228f810d2d3cfb0c555580`.
  v1.2.1 backed up as `yev-app-v1.2.1-backup.apk`.
- Not yet device-verified: Ibrahim's phone is the proof.
