# Closure batch 40 — engine or app? Engine (runtime GC roots)

Ibrahim: v1.2.6 still won't work; is the fault in the
engine or the app itself?

## Bisect evidence
- Minimal hello (all 28 bridge entry points, same build
  path, byte-identical dex) and تطبيق خارجي both start and render
  under Unicorn AArch64 emulation of the real arm64
  libyev.so, including fresh/valid/corrupt/garbage/old
  saved state. Sequential native startup is sound.
- Packaging audit: no load-time fatal for SM-A315F/API 30
  (ABI, 16KiB LOAD, symbols at API 21, signing v1+v2+v3,
  providers, dex loadLibrary all clean).
- Saved-state parser defensive; corrupt state recovers.

## Root cause found (proven defect in shipped binary)
AArch64 `yev_rt_alloc_zero` spilled only x0-x19/x29/x30.
A heap object held only in x20-x28 across an allocating
call — `string_from`/`string_concat` seq in x21,
`read_file` buffer in x20 — was invisible to the GC stack
scan and could be swept in the second alloc, then written
through dangling. First frame allocates >16MiB, so a
collect lands during startup every launch. The x86-64 twin
spills every callee-saved register; host tests cannot see
this. **Engine/runtime fault, not تطبيق خارجي app code.**

## Fixes
- alloc_zero + free spill x20-x28 (272-byte frame);
  verified in shipped lib disassembly
  (`stp x20,x21,[sp,#0xb0]` … `str x28,[sp,#0xf0]`).
- Bridge clears dirty before render_locked (redraw kept).
- MediaRecorder(Context) API-31 guarded (API 30 path).
- scripts/check_closure40.py regression checks.

## Deliverable
APK v1.2.7 vc9 (same key, installs over v1.2.6),
sha256 e223318e…; hello bisect APK com.yev.hello40 also
ready: teal screen on device proves shared path.
Verification: cargo test --release 153/153, fmt clean,
clippy -D warnings clean, check_closure40/39 0 failures.
Phone verdict pending Ibrahim. Not pushed.
