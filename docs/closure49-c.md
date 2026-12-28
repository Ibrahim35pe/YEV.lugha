# Closure batch 49-c — engines quality (graphics/text/UI)

Continuing batch 48. Audit of `std/gfx.yev` + `std/mobile_ui.yev`
with rendered/measured evidence before each fix; additions only,
old signatures kept. Check: `scripts/check_closure49_c.py`.

## Findings -> fixes

1. **Hard-edged shapes.** fill_circle/ellipse/triangle and
   draw_circle had zero partial-coverage pixels (ellipse ink
   775 vs π·rx·ry=785.4, triangle 1301 vs exact 1250, ring
   112 vs circumference 125.7). Added `gfx_fill_circle_aa`,
   `gfx_draw_circle_aa` (annulus coverage; a triangular
   profile integrated to 35, measured and corrected),
   `gfx_fill_ellipse_aa`, `gfx_fill_triangle_aa` — same
   geometry, SDF coverage, span interiors. Ink now
   1256/786/1251/126. mui icons, chart pie/line, avatar,
   radio, switch, slider shapes draw AA.
2. **UI corners still staircase.** mui rounded fill/stroke
   used the pre-48 arc-inset spans; a rendered card corner
   contained only background/outline/surface pixels. Now
   SDF coverage on the corner arc band only
   (`gfx_corner_band`, also used by `gfx_fill_rounded_rect`),
   spans elsewhere — 61 blend pixels in the corner 32×32.
   Elevation shadow: smoothstep falloff, rounded blend
   (was linear bands + truncating darkening).
3. **Scaled blit aliasing.** Nearest/top-left sampling:
   checker downscale = solid white (true 128), gradient
   256→16 read 0,16,…,240 (area averages 8,…,248), upscale
   shifted half a pixel. `gfx_blit_scaled_smooth`:
   area-weighted box downscale, bilinear upscale,
   centre-aligned, transparent-key renormalised.
4. **Colour accuracy.** HSL→RGB truncation: mean error
   0.29 LSB vs exact over a 283k grid, roundtrip max 1.
   Rounded chroma/secondary/half-mille offset: mean 0.12,
   roundtrip exact on the 4096-point grid. Wu AA line now
   floors (negative coordinates were one pixel off).
5. **Layout remainder loss.** Grid 100dp/3 cols = 33+33+33
   (1dp dead strip); space-between 10dp/3 gaps dropped 1dp
   (last child not flush). Remainder distributed 1dp to the
   first columns/gaps (space-around over half-slots);
   grid ends exactly at 100, space-between flush, gaps
   differ by ≤1dp. RTL mirrored.
6. **Frame cost.** 12 cards, Arabic+Latin, 720×1600,
   60 frames, host user time: layout 3.96s→0.10s, total
   6.15s→1.64s (~102→27ms/frame). Causes fixed:
   `mui_text_height` wrapped/re-measured even when a label
   fits one line (1.45ms/label) — single-line fast path,
   and `mui_measure` reuses its measured width;
   `gfx_arabic_joining`/`gfx_arabic_form_base` built and
   scanned the 141-int ext table for every codepoint
   including Latin — range-gated to U+0671..U+06D3
   (measure 0.375→0.027ms/label); `gfx_isqrt` Newton
   started at x=n (~25 divisions) — bit-length guess,
   exact floor root verified.

## Verified, no change needed

Text measure = draw return and ink inside the measured box
for Arabic, Latin, mixed Arabic+digits, at scale_milli
500/1840; ellipsize/wrap lines measure within budget;
HSL samples exact; gradient/rounded/shadow from batch 48
unchanged in behaviour (band optimisation only).

## Limits

Phone responsiveness of the new AA rendering is unproven
until Ibrahim tries an app built on it (host numbers above).
`blit_scaled` (nearest) kept for pixel-art/exact sampling;
smooth variant is opt-in. AA shape defaults unchanged for
existing callers outside mui.

## Stale expectations elsewhere (merge-time updates)

Two pre-existing checks encode the old defects and now fail
by design; they are outside this track's file scope:
- `tests/mobile/mobile_ui_test.yev` grid: cell w 114 / x 122
  assumed the 2dp dead strip; correct is 115 / 123 (cells
  115+115+114 + gaps fill 360 exactly). 321/323 pass.
- `scripts/check_closure48_c.py` "progress pill corner"
  expected background at (1,1) of an r=4 pill; that pixel
  centre is inside the true circle (dist 3.54 < 4), the old
  staircase cut it. 43/44 pass.
