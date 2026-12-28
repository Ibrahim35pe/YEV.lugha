# Closure batch 38-a — frame / density / safe-area clipping

Device state: app v1.2.3 works; clipping/cropping remains.
Audit of `android/yev_android_bridge.c`,
`android/yev_android_logic.h`, the Java shim insets, the
manifest, `std/mobile_ui.yev` layout/render and the tasks
app. Every item below was verified in code (probe numbers
are from the real `mui_layout` at 360x800dp, safe insets
24 top / 16 bottom, RTL) before fixing. Additions only;
no feature removed.

## Real, fixed

1. **Column/row overflow clipped children off-screen.**
   `flex_shrink` was stored (setter, copy) but never applied
   in `mui_arrange_column`/`mui_arrange_row`. At
   360x800dp (1080x2400@3.0, 720x1600@2.0) the keyboard
   toggle bottom was 803 in a 784dp safe area; with the
   in-app keyboard open, 8 buttons x 64dp minimum + gaps
   = 568dp in a 360dp row put the last key at x=-208
   (only ~5 keys visible) and lower rows below the screen.
   Same class: landscape, split-screen, large font scale,
   tools row third button at x=-9. Fix:
   `mui_shrink_overflow` (proportional to
   `flex_shrink * size`, floors 24dp tall / 32dp wide /
   min-size, `flex_shrink=0` opts out) in both arrange
   passes, cross-axis containment in `mui_align_place`,
   and the tasks list is now `flex=1` instead of a fixed
   34% of screen height. After: all 34 keys inside
   0..360 x 24..784 (host check in `yev_tasks.yev`).
2. **Effective frame density cropped.** `yev_android_frame`
   used the width axis only: at 1080x2400@2.625
   (411x914dp, frame 810x1800) the layout extent was
   1800.6px in an 1800px frame. Now min(width, height)
   density, rounded (`yev_effective_density_milli`).
   `mui_set_density_milli` clamped 750..4000: a
   low-density 3840dp-wide display capped to a 1620px
   frame needs 422 milli and was cropped ~44% right/
   bottom. Clamp widened to 250..8000.
3. **System keyboard covered bottom controls.**
   Edge-to-edge (`decorFitsSystemWindows=false`) disables
   `adjustResize`, but the insets listener reported only
   system bars + cutout, and `safe_b` was clamped to
   200dp (IME is ~300dp). API 30+ now reports
   `systemBars | displayCutout | ime` insets; `safe_b`
   clamp raised to 800; `mui_safe_rect` caps the bottom
   inset so >=96dp of content remains.
4. **Cutout letterboxing.** No
   `windowLayoutInDisplayCutoutMode`: default mode can
   letterbox away from the notch in landscape. Both
   manifests now use `shortEdges`; YEV layout respects
   the reported safe insets.
5. **Bridge geometry races and unsafe writes.**
   - Pending resize was two plain ints written on the main
     thread and read/cleared on the bridge thread: a torn
     read (new height + old width after rotation) left a
     wrong-aspect layout cropping until the next event.
     Now one `_Atomic int64_t` packed size.
   - `AConfiguration_getDensity` ANY (0xFFFE)/NONE fed
     straight into density (65534dpi -> layout of a few
     dp). Guarded (`yev_density_milli_from_dpi`).
   - px->dp truncation biased touch/layout down up to
     1dp; now rounded, matching mui and the Java shim.
   - Bilinear upscale: negative sample position at the
     top/left edge truncated toward zero, leaving a
     negative weight that extrapolated channels past
     0..255 into the neighbouring channel. Sample
     position and channels are clamped.
   - Window-creation background always wrote 32-bit
     pixels, overflowing an RGB_565 buffer if geometry
     was not applied; unknown buffer formats were written
     as RGBA (overflow/scramble). Buffers are validated
     (bits, size, stride >= width, known format:
     RGBA/RGBX 8888, RGB_565, BGRA_8888) before any
     write; unwritable buffers re-request RGBA_8888.
   - Resize/rotation race stretched the old-aspect frame
     to the new buffer; now letterboxed
     (`yev_letterbox_rect`, bars filled with the frame
     corner colour) and redrawn.
6. **Text clipping.** Long single-line labels (task title
   in a checkbox row, buttons in shrunk rows, tabs,
   switch, app-bar title) drew past their node to the
   canvas edge. Now ellipsized to the node width
   (`mui_fit_text`, codepoint-safe). Text nodes reserved
   wrapped height in measure but drew one unwrapped
   line; now drawn wrapped (`mui_wrap_lines`), capped at
   the node height with an ellipsis.

## Panel calculations (host-tested)

| panel | dp | frame | upscale | eff. density |
|---|---|---|---|---|
| 1080x2400 @2.625 | 411x914 | 810x1800 | 1.333x | 1969 |
| 1080x2400 @3.0 | 360x800 | 810x1800 | 1.333x | 2250 |
| 1440x3120 @3.5 | 411x891 | 810x1755 | 1.778x | 1970 |
| 720x1600 @2.0 | 360x800 | 720x1600 | 1.000x | 2000 |
| 2400x1080 @2.625 | 914x411 | 1800x810 | 1.333x | 1969 |

The frame cap scales both axes by the same 3/4 steps, so
it trades sharpness, never field of view; layout extent
at the effective density fits inside the frame on both
axes for every panel above.

## Checked, not real / not changed

- ANativeWindow stride is in pixels and was already used
  correctly; `setBuffersGeometry(0,0,RGBA_8888)` matches
  the window size (no fixed-geometry letterbox).
- No `maxAspectRatio`/`resizeableActivity` letterboxing
  at targetSdk 34; `configChanges` already covers
  orientation/screenSize/density/smallestScreenSize.
- Java `DisplayMetrics.density` and bridge
  `AConfiguration` densityDpi/160 are the same value, so
  safe-inset dp and layout dp agree.
- Frame cap size itself (max dim 1920, max 1080x1920
  pixels) kept: raising it to fill the pixel budget
  would cost ~14-20% more render time per frame on
  device for sharpness only.
- Gesture insets (`mandatorySystemGestures`) not added:
  visual safe area is system bars + cutout + IME.

## Named remainders

- Scroll/lazy-list children are only skipped when fully
  outside the viewport; a partially scrolled row still
  draws over the viewport edge (later siblings repaint
  the bottom, the tab bar above is not repainted). A
  proper fix needs a clip rect in `GfxCanvas`
  (struct-literal and direct-pixel-write audit in
  `std/gfx.yev`), left for a gfx-scoped batch.
- Device proof pending: install the next APK and check
  keyboard rows, system keyboard, landscape/notch.

## Verification

- `scripts/check_closure38_a.py`: 0 failures (panel
  calculations, host C logic test, structural checks,
  behavioural YEV probe with `YEVC` set).
- Host logic test: 89/89 (15 new geometry checks).
- `yev_tasks` host test: 92/92 (3 new closure38 checks).
- `mobile_ui_test`: 323/323, `.expected` updated.
- Bridge compiles with NDK clang
  `-Wall -Wextra -Werror` (aarch64, API 21); Java shim
  compiles against android-34 `android.jar`.
- `cargo fmt --check` clean; `cargo test` 150/150.
- `check_closure37.py` still 0 failures (pending-resize
  assertion updated to the atomic mechanism).
- No push.
