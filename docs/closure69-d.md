# Closure 69-d — phone-vs-preview design parity

Ibrahim's screenshots: the phone app's design differs from the
Studio preview's design/colors/icons/text. Rule for this track:
the engine/UI must render the same design the developer creates.
Fixes are in the language/engine (`std/mobile_ui.yev`), the
Android shim copies, and the app copies — `studio/` untouched.

Principle: MUI rendering is one YEV code path on both hosts
(same layout, same gfx outline font, no platform font, colors
`0xRRGGBB` opaque). Parity therefore breaks only where (a) the
host inputs differ, or (b) the engine itself made layout depend
on an input it should not depend on. Both classes were audited.

## Verified divergences fixed

### 1. Layout depended on density (engine bug)
`mui_render_scale_milli` rounded the font size to whole px
first (`dp_to_px(font_size) * 115`), and `mui_font_size` rounds
sp to whole dp. Text size relative to the dp layout therefore
varied with density — and the phone renders at the capped
frame's *effective* density (e.g. 1969 milli on a 1080x2400
panel), which no preview would guess.

Before (same scene, 360x800, RTL, safe 24/16; only density varies):

| density | body text w | title w | caption w | button box |
|---|---|---|---|---|
| 750 | 159dp | 137dp | 69dp | 140dp wide |
| 1000 | 151dp | 133dp | 69dp | 135dp |
| 1969 (phone eff.) | 153dp | 132dp | 71dp | 137dp |
| 2000 | 151dp | 133dp | 70dp | 135dp |
| 2625 | 152dp | 134dp | 70dp | 136dp |

Fix: scale is now proportional with no intermediate rounding,
`base_sp * font_scale_milli * density_milli * 115 / 1_000_000`.
After: body 151dp and title 133dp at every density 750–3500,
caption 69–70dp (final 1dp rounding), all layout boxes
identical. Font-scale steps are also exact now (body at
fs 850/1150/1300: 128/174/196dp vs 130/173/194 before).

### 2. `mui_app_new` defaults are not phone defaults
Defaults: density 1000, font scale 1000, LTR, light theme,
zero insets. The external-app trace (ui 360x640 density 1000
rtl=false vs app 360x800 density 2000 rtl=true) is exactly
this: placeholder/default inputs vs real phone inputs. A
preview building with `mui_app_new` alone shows a different
design whenever the phone is RTL/dark/inset/font-scaled/
another size (in the probe scene: first icon x=16 vs x=320
mirrored, content y offset by the 24dp top inset, 640 vs
800dp height).

Fix (additions): canonical `MuiHostInputs` +
`mui_host_inputs_phone(w,h,density,rtl,system_dark)` (system
theme seeded like the bridge) + `mui_apply_host_inputs` +
`mui_app_new_with_inputs`. One tuple, applied in one order
(high contrast after theme), for preview and phone alike.
App placeholder `ui` is now sized from the create facts, not
`mui_app_new(360, 640)`.

### 3. Unknown icon drew a fake dot
`mui_set_icon` stored any int; the renderer drew a filled
circle for unknown kinds (137px of ink in the probe) — a
glyph only one host would show. Valid kinds are
`MUI_ICON_NONE..MUI_ICON_CLOCK` (0..13: none, home, search,
settings, back, close, check, heart, star, person, menu,
add, calendar, clock). Unknown now becomes `MUI_ICON_NONE`
and draws nothing on every host. Harness verifies kinds
1..13 each draw distinct ink.

### 4. OS bold-text reported but never applied
The shim sends bit 32 (`fontWeightAdjustment >= 300`); no app
consumed it, so the phone ignored a system text setting.
Engine: `MuiApp.bold_text` + `mui_set_bold_text` +
`mui_effective_weight` (raise to >=700) applied at every
measure/fit/wrap/draw entry point, so ink and layout widen
together. The three apps now pass bit 32 through.

### 5. High-contrast scheme duplicated per app
Each app carried a private copy of the 13-color override —
drift waiting to happen vs preview. One engine copy:
`mui_apply_high_contrast` (identical colors); apps call it.

### 6. Two density sources in the shim
Bridge seeds layout dp from `AConfiguration` densityDpi;
Java converted insets and a11y bounds with
`DisplayMetrics.density`, which can differ after a
display-size change — insets landed in a different dp space
than the layout. Java now uses `Configuration.densityDpi`
(the same fact the bridge reads), DisplayMetrics only as
fallback. All three Java copies re-synced.

## Audited, already correct (harness/static-verified)

- Color order: canvas/PPM are R,G,B of `0xRRGGBB`; bridge
  blit writes BGRA bytes B,G,R,A, RGBA bytes R,G,B,A,
  RGB565 packed 5/6/5, alpha forced `0xFF` (canvas is
  opaque; node opacity is blended in-engine). Sampled
  button pixel == `scheme.primary` in canvas and PPM.
- Text measurement: same gfx engine both hosts; measure,
  fit, wrap and draw share `mui_render_scale_milli` and
  effective weight.
- RTL: row/drawer/back-icon mirroring from `app.rtl` only.
- Safe area/keyboard: `mui_safe_rect` = screen minus
  insets, bottom = max(safe_b, keyboard_h if visible),
  capped to leave >=96dp of content.
- Letterbox: bridge centers the frame, bars filled with
  the frame's corner pixel; in-frame effective-density
  strip is <=1px of background at right/bottom.

## The exact input contract (for Studio preview)

To match the phone, preview must build/refresh the MUI app
through `MuiHostInputs` with the phone's real tuple:

| input | phone source | clamps / notes |
|---|---|---|
| screen_w/h_dp | `px_to_dp(window_px, density)` rounded half-up | create placeholder is 360x640 until first resize — never preview that; use post-resize dp |
| density_milli | `(dpi*1000+80)/160`, dpi = AConfiguration densityDpi, accepted 72..960 else 1000 | MUI clamps 250..8000. Layout dp is density-invariant after this batch; density only sets pixel sharpness |
| font_scale_milli | `round(config.fontScale*1000)` | app accepts 500..3000 (else keeps previous); MUI clamps 800..2000 |
| rtl | `config.getLayoutDirection() == RTL` | seeded at create; OS bit 128 change-only override while running |
| theme | manual LIGHT/DARK (`mui_set_dark_mode`), seeded `dark = system_dark`, persisted manual choice wins on restore | system_dark = uiMode night YES; OS bit 64 genuine change overrides even a manual toggle (closure59-d design). No-manual-choice apps: `MUI_THEME_SYSTEM` |
| safe_l/t/r/b (dp) | pxToDp of per-side max(systemBars, displayCutout, IME) on API 30+; pre-30 systemWindowInsets max cutout, IME shrinks the window instead (adjustResize) | app clamps l/t/r 0..200, b 0..800. IME is folded into safe_b; apps do not set `keyboard_h` |
| keyboard_h/visible | not set by current apps (see safe_b) | engine: bottom inset = max(safe_b, keyboard_h) when visible |
| high_contrast | OS bit 1 (high_text_contrast / UiModeManager contrast > 0) | apply after theme |
| bold_text | OS bit 32 (fontWeightAdjustment >= 300, API 31+) | raises weights to >=700 |
| orientation | dp swap via resize; OS re-pushes rotated insets | do NOT call `mui_rotate` after applying inputs (double-rotates insets) |
| time | phone ticks `mui_tick(16)` per frame | static preview at t=0 differs for toast expiry/loading animation; pass same elapsed time |
| state | pressed/focus/scroll/drafts are app state, not host inputs | a phone screenshot after a tap can show pressed color/focus ring a fresh preview won't |

Other OS bits: reduced motion (2) affects toast duration
only; color inversion (16) is applied by the compositor to
the whole surface — preview cannot match it and the engine
must not counteract it; a11y bits (4/8) have no visual
effect. App-level layout rules also read the inputs (e.g.
compact mode when `screen_h - safe_t - safe_b < 560` hides
secondary controls) — preview must run the app's own build
function with the tuple, not a re-implementation.

Pixel-exact phone match (sharpness): the bridge caps the
frame (`yev_frame_size`: while dim > 1920 or pixels >
1080*1920, scale 3/4 per axis; 1080x2400 -> 810x1800) and
bilinear-upscales 1.333x to the window; the app renders at
effective density `min(frame_w/screen_w_dp,
frame_h/screen_h_dp)` (rounded milli) during the frame.
Preview at full density is sharper with identical layout.
RGB565 window buffers (rare; bridge re-requests RGBA_8888
only for unwritable formats) quantize colors to 5/6/5 bits.

## Verification

`scripts/check_closure69_d.py` — 0 failures (74 probe
checks: density invariance of boxes/text/scheme, inputs ==
manual setters, SYSTEM theme both ways, high-contrast
colors, bold measure+layout, keyboard safe rect, RTL
mirror, 13 distinct icon glyphs, unknown icon zero ink,
canvas+PPM color order; static: bridge channel order, Java
density source x3, app engine-helper use x3, frame-cap
math). `tests/mobile/mobile_ui_test.yev`: 323 checks, ALL
CHECKS PASSED.

Pre-existing, not this batch: the three app self-test mains
crash with `string slice is not on a UTF-8 character
boundary` after 42 ok-lines — identical on base 448c7b1
with the same yeVC, ok-lines byte-identical before/after.

## Remainders

- Phone proof pending: no app sent, no phone claim. The
  Java density-source change and bold-text path need a
  real device (display-size change, bold text on).
- Frame-cap upscale blur (1.333x at 1080x2400) remains by
  design (perf); raising the cap is a perf decision, not
  parity of layout/colors/text.
- Studio side must adopt `MuiHostInputs` with the tuple
  above (not edited here, per instructions).
- Caption-width 1dp rounding across densities remains
  (final px->dp rounding; boxes unaffected in probe).
- `mui_render_text_scale` (integer px/7) is not used by
  the render path; left as-is for API compatibility.
