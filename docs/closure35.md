# Closure batch 35 — Android crash fix + external review verification

## Crash root cause (app exited immediately on tap)
Two load-time defects, either fatal:
1. `YevActivity` had no `System.loadLibrary("yev")`; native
   methods were unbound when `nativeOsSettings` was first
   called. Fixed with a static initializer.
2. AArch64 runtime referenced glibc-only `__errno_location`
   (bionic: `__errno`) and `stdin/stdout/stderr` variables
   (bionic only from API 23; before that `&__sF[0..2]`).
   With BIND_NOW every symbol resolves at dlopen, so
   libyev.so failed to load at all. Fixed with weak
   references + `yev_rt_errno_location` wrapper + stdio
   init picking whichever surface exists.
   `scripts/build_android_app.py` now audits undefined
   symbols against API-21 bionic stubs and fails the build
   on any missing name (both ABIs pass).

APK v1.2.1 (versionCode 3): `~/workspace/your_files/yev-app.apk`,
sha256 `ff2e41febe317e28005fcf0d9460794cb20211b02dbe4fc1dbd36b605a9fde39`.
Host self-test 89/89. Not yet device-verified (Ibrahim's phone
is the proof).

## External review (20 items, verified in code first)
1. Manifest provider unclosed — fixed batch 34 (well-formed,
   distinct authorities; check_closure35).
2. `yev_rt_string_from` overwrites LR — not real now: saves
   x29/x30 on entry.
3. `__errno_location` absent bionic — REAL, root cause above.
4. `list_bounds` clobbers `list_set` value (x2) — REAL,
   fixed: bounds uses x9 scratch.
5. >8 args stack offset — REAL (caller side): gen_call
   loaded args sp-relative after `sub sp, stack_bytes`
   with no compensation, so every arg load read too low.
   Fixed with sp_adjust in slot addressing. Callee side
   `[x29, 16+idx*8]` was correct.
6. AArch64 cond branch ±1MiB — mostly fixed batch 34
   (`widen_rt_cond_branches`); residual REAL: invert()
   lacked cs/cc (unsigned overflow branches). Fixed.
7. Frame cap 720x1280 — REAL (crop, not just blur):
   layout used true panel density on the capped canvas,
   drawing only the top-left corner. Fixed: frame renders
   at effective density (fw/screen_dp), cap raised to
   1080x1920, bilinear upscale replaces nearest-neighbour.
8. Arabic input UTF-8 vs codepoint — app path fixed
   batch 34; residual REAL in std/ui (ASCII-only +
   byte backspace) fixed here; system IME still has no
   InputConnection (in-app Arabic keyboard is the path).
9. Arabic-Indic digits — text engine batch 34 (outline font).
10. No bidi — fixed batch 34 (UAX #9 in std/gfx.yev).
11. Text measure mismatch — batch 34 outline engine;
    residual mobile_ui byte-slice trim fixed here.
12. Dot-matrix Latin/thin Arabic — fixed batch 34.
13. `allow(dead_code)` hides 54 — REAL: crate-level allow in
    src/main.rs:1; 53-54 warnings when forced. Not yet
    cleaned (reported honestly, not hidden further).
14. Examples unformatted — REAL (117/141): all formatted,
    now 0 unformatted; CI checks it.
15. 81/118 incomplete — REAL by strict counter (5 full +
    32 except device); many of the 81 are blocked on
    device/external/governance, not missing code.
16. secure_storage at-rest — PARTIAL: std unit plaintext
    (stated honestly); Android bridge has real AES-256-GCM
    Keystore for the Tasks backup; no generic/iOS adapter.
17. Zip no DEFLATE — not real: DEFLATE exists
    (zip_build_deflated/zip_parse_full); stale header fixed.
18. TLS localhost/IPv4 only — not real in code (DNS+IPv6
    dial); stale comment fixed; live proof loopback-only.
19. `yevc mobile` no APK/AAB — REAL for yevc mobile itself;
    scripts build signed APK/AAB; stale doc line fixed.
20. Bridge tied to com.yev.tasks — REAL: shim/JNI/manifest
    hardcoded; generic path is build_android.py
    (NativeActivity). Generalising is future work.

CI workflow added (.github/workflows/ci.yml): fmt, clippy
-D warnings, cargo test, examples formatted.

Verification: cargo test --release 148/148, fmt clean,
clippy clean, check_closure35 0 failures, host app 89/89,
symbol audit both ABIs, APK signed/aligned by build script.
