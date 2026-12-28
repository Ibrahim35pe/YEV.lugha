# Closure batch 37 (2026-12-27) — black screen + severe hang

Ibrahim installed v1.2.2: black screen only, severe hang.

## Root cause (measured on host, same code path)

The outline-font table in `std/gfx.yev` was five functions,
each concatenating ~200 string literals, joined by a runtime
concatenation — and `gfx_font_outline` called it for **every
glyph drawn**. String `+` copies the growing string, so the
chain is quadratic: `gfx_font_data()` + one outline measured
~15 ms per glyph on this host (2000 iterations: 31 s). One
Arabic text line: 238 ms. A full 810x1800 frame: ~2.3 s on
the host, several times that on the phone. The bridge made
it visible as black: `render_locked` locked the
ANativeWindow **before** generating the frame, so the
compositor had no buffer to show; `onNativeWindowRedrawNeeded`
rendered synchronously on the main thread and resize blocked
it on the render mutex.

## Fixes

1. **Compiler** (`src/yir.rs`): a `+` chain of string literals
   folds into one static `ConstStr` at compile time. This is
   the general fix — embedded data tables written as literal
   chunks are static data, not runtime work.
2. **Font data** (`std/gfx.yev`, `scripts/gen_font_data.py`):
   one `gfx_font_data()` literal chain (parenthesised groups
   of 100, under the 512 operator-chain cap); the five
   `gfx_font_data_N` helpers and their runtime join are gone.
   Data bytes unchanged (78,948).
3. **Text rasterizer**: supersampling 4x -> 2x (16 -> 4
   coverage samples per output pixel; still clean AA at UI
   sizes, screenshot-verified) and the downsample loop uses
   direct pixel indexing instead of per-pixel method calls.
4. **Bridge** (`android/yev_android_bridge.c`): frame is
   generated before `ANativeWindow_lock`; redraw-needed only
   marks dirty and wakes the bridge thread; resize is recorded
   as pending and applied by the bridge thread (main thread
   never blocks on the render mutex); window creation posts a
   plain background immediately so first frame is never black.

## Measured after

- Arabic text line at phone scale: 238 ms -> ~8 ms (host).
- Full 810x1800 frame: ~2.3 s -> ~70 ms (host).
- Host self-test (89 checks): 6.5 s -> 2.6 s, 89/89.
- `scripts/check_closure37.py`: 0 failures;
  `check_closure36.py` on the new APK: 0 failures.
- cargo test --release 150/150, fmt clean, clippy
  --all-targets -D warnings clean.

APK v1.2.3 (versionCode 5), same signing key, installs over
v1.2.2. Screenshot is the mui_render path, not a device
capture; phone verdict pending Ibrahim. Counter unchanged:
118 units, stages 1-13 zero closable-here. No push until
Ibrahim says ارفع.
