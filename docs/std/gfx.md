# `std/gfx.yev`

YEV graphics engine (written in YEV): a software framebuffer /
canvas with 2D primitives, a 5x7 bitmap font, and real PPM image
export/import. This is the rendering core a future window backend
would present; there is no OS window here -- pixels live in memory
and leave the process as PPM files (gfx_save_ppm) or byte strings
(gfx_ppm_bytes) that any image viewer can open.

Colours are packed 24-bit RGB in one Int: 0xRRGGBB. The value -1
is reserved as "transparent" for blitting and as the out-of-bounds
result of get_pixel; it is never a stored colour (set_pixel and
friends mask colours to 24 bits, so -1 would become white -- pass
real colours, use gfx_blend for alpha).

Coordinates: (0, 0) is the top-left pixel, x grows right, y grows
down. Every drawing operation clips silently to the canvas, so
partially or fully off-screen shapes are safe no-ops. Canvas size
is capped (see gfx_canvas_new) so a bogus size cannot try to
allocate unbounded memory: invalid sizes give an empty 0x0 canvas
on which everything is a no-op and PPM export returns false / "".

## Status

**(2) complete except deferred device/platform proof** — component `graphics`; audit basis: closure16-d (2) list #16. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/gfx.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/gfx.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/gfx.yev (see docs/std/gfx.md).
// Build and run: yevc run examples/std/gfx.yev
// Expected stdout:
// red=255
// green=128
// canvas=4x3
import "../../std/gfx.yev";

fn main() -> Int {
    let color = gfx_rgb(255, 128, 0);
    println("red=" + to_string(gfx_red_of(color)));
    println("green=" + to_string(gfx_green_of(color)));
    var canvas = gfx_canvas_new(4, 3, color);
    println("canvas=" + to_string(canvas.w) + "x" + to_string(canvas.h));
    return 0;
}
```

Output:

```output
red=255
green=128
canvas=4x3
```

## Types

- `struct GfxTextCacheEntry`
- `struct GfxTextCache`
- `struct GfxCanvas`
- `struct GfxPpmScan`
- `struct GfxColor`
- `struct GfxTransform`
- `struct GfxPath`
- `struct GfxPaint`
- `struct GfxGradient`
- `struct GfxBrush`
- `struct GfxShader`
- `struct GfxBitmap`
- `struct GfxImageCache`
- `struct GfxRect`
- `struct GfxLayer`
- `struct GfxFrameStats`
- `struct GfxContext`

## Constants

`GFX_BLACK`, `GFX_WHITE`, `GFX_RED`, `GFX_GREEN`, `GFX_BLUE`, `GFX_YELLOW`, `GFX_CYAN`, `GFX_MAGENTA`, `GFX_GRAY`, `GFX_DARK_GRAY`, `GFX_LIGHT_GRAY`, `GFX_ORANGE`, `GFX_PURPLE`, `GFX_TRANSPARENT`, `GFX_MAX_SIDE`, `GFX_MAX_PIXELS`, `GFX_TEXT_CACHE_MAX`, `GFX_FONT_W`, `GFX_FONT_H`, `GFX_FONT_ADVANCE`, `GFX_FONT_LINE`, `GFX_AR_ISO`, `GFX_AR_FINAL`, `GFX_AR_INITIAL`, `GFX_AR_MEDIAL`, `GFX_AR_JOIN_NONE`, `GFX_AR_JOIN_RIGHT`, `GFX_AR_JOIN_DUAL`, `GFX_AR_JOIN_TRANSPARENT`, `GFX_PATH_MOVE`, `GFX_PATH_LINE`, `GFX_PATH_QUAD`, `GFX_PATH_CUBIC`, `GFX_PATH_CLOSE`, `GFX_FILL_NONZERO`, `GFX_FILL_EVEN_ODD`, `GFX_CAP_BUTT`, `GFX_CAP_SQUARE`, `GFX_CAP_ROUND`, `GFX_JOIN_MITER`, `GFX_JOIN_BEVEL`, `GFX_JOIN_ROUND`, `GFX_PAINT_FILL`, `GFX_PAINT_STROKE`, `GFX_PAINT_FILL_STROKE`, `GFX_GRADIENT_LINEAR`, `GFX_GRADIENT_RADIAL`, `GFX_BRUSH_SOLID`, `GFX_BRUSH_GRADIENT`, `GFX_SHADER_SOLID`, `GFX_SHADER_LINEAR`, `GFX_SHADER_RADIAL`, `GFX_SHADER_CHECKER`, `GFX_SHADER_STRIPES`, `GFX_WRAP_CLAMP`, `GFX_WRAP_REPEAT`, `GFX_WRAP_MIRROR`, `GFX_FILTER_NEAREST`, `GFX_FILTER_BILINEAR`, `GFX_BLEND_NORMAL`, `GFX_BLEND_MULTIPLY`, `GFX_BLEND_SCREEN`, `GFX_BLEND_ADD`, `GFX_BLEND_OVERLAY`, `GFX_BLEND_DARKEN`, `GFX_BLEND_LIGHTEN`, `GFX_BD_L`, `GFX_BD_R`, `GFX_BD_AL`, `GFX_BD_EN`, `GFX_BD_AN`, `GFX_BD_NSM`, `GFX_BD_WS`, `GFX_BD_ON`, `GFX_BD_ET`, `GFX_BD_ES`, `GFX_BD_CS`, `GFX_BD_BN`

## Functions

285 top-level functions. Methods on the types above are documented by their declarations in `std/gfx.yev` and by `yevc doc std/gfx.yev`.

```text
fn gfx_clamp_byte(v: Int) -> Int
fn gfx_rgb(r: Int, g: Int, b: Int) -> Int
fn gfx_red_of(c: Int) -> Int
fn gfx_green_of(c: Int) -> Int
fn gfx_blue_of(c: Int) -> Int
fn gfx_round_div(n: Int, d: Int) -> Int
fn gfx_alpha_mul(a: Int, b: Int) -> Int
fn gfx_composite_alpha(src_a: Int, dst_a: Int) -> Int
fn gfx_lerp_byte(a: Int, b: Int, t: Int) -> Int
fn gfx_premultiply(color: Int, alpha: Int) -> Int
fn gfx_unpremultiply(premul: Int, alpha: Int) -> Int
fn gfx_blend_premul(dst: Int, premul_src: Int, alpha: Int) -> Int
fn gfx_dither_bayer4(x: Int, y: Int) -> Int
fn gfx_lerp_byte_dithered(a: Int, b: Int, t: Int, x: Int, y: Int) -> Int
fn gfx_lerp_color_dithered(c1: Int, c2: Int, t: Int, x: Int, y: Int) -> Int
fn gfx_blend(dst: Int, src: Int, alpha: Int) -> Int
fn gfx_lerp_color(c1: Int, c2: Int, t: Int) -> Int
fn gfx_lerp_color_frac(c1: Int, c2: Int, num: Int, den: Int) -> Int
fn gfx_lerp_byte_dithered_frac(a: Int, b: Int, num: Int, den: Int, x: Int, y: Int) -> Int
fn gfx_lerp_color_dithered_frac(c1: Int, c2: Int, num: Int, den: Int, x: Int, y: Int) -> Int
fn gfx_shade(c: Int, amount: Int) -> Int
fn gfx_text_cache_new() -> GfxTextCache
fn gfx_canvas_new(w: Int, h: Int, bg: Int) -> GfxCanvas
fn gfx_canvas_ensure_size(canvas: &mut GfxCanvas, w: Int, h: Int, bg: Int) -> Bool
fn gfx_text_cache_stats(canvas: &GfxCanvas) -> (Int, Int, Int)
fn gfx_canvas_clear_text_cache(canvas: &mut GfxCanvas) -> Unit
fn gfx_canvas_take_text_cache( canvas: &mut GfxCanvas) -> GfxTextCache
fn gfx_canvas_set_text_cache(canvas: &mut GfxCanvas, cache: GfxTextCache) -> Unit
fn gfx_isqrt(n: Int) -> Int
fn gfx_font_bits(code: Int) -> Int
fn gfx_text_width(text: &String, scale: Int) -> Int
fn gfx_text_height(text: &String, scale: Int) -> Int
fn gfx_join_pieces(parts: List<String>) -> String
fn gfx_int_to_string(n: Int) -> String
fn gfx_ppm_bytes(canvas: &GfxCanvas) -> String
fn gfx_save_ppm(canvas: &GfxCanvas, path: &String) -> Bool
fn gfx_ppm_skip_ws(data: &String, pos: Int) -> Int
fn gfx_ppm_read_uint(data: &String, pos: Int) -> (Int, GfxPpmScan)
fn gfx_ppm_scale(value: Int, maxval: Int) -> Int
fn gfx_parse_ppm(data: &String) -> Option<GfxCanvas>
fn gfx_load_ppm(path: &String) -> Option<GfxCanvas>
fn gfx_utf8_decode(s: &String) -> List<Int>
fn gfx_utf8_encode_one(cp: Int) -> String
fn gfx_arabic_ext_table() -> List<Int>
fn gfx_arabic_ext_lookup(cp: Int) -> Int
fn gfx_arabic_joining(cp: Int) -> Int
fn gfx_arabic_form_base(cp: Int) -> Int
fn gfx_arabic_form_cp(cp: Int, form: Int) -> Int
fn gfx_arabic_is_alef(cp: Int) -> Bool
fn gfx_arabic_lam_alef(alef_cp: Int, final_form: Bool) -> Int
fn gfx_arabic_shape_pairs(cps: &List<Int>) -> List<Int>
fn gfx_arabic_shape_cps(cps: &List<Int>) -> List<Int>
fn gfx_arabic_shape(text: &String) -> String
fn gfx_arabic_visual(text: &String) -> String
fn gfx_arabic_text_width(text: &String, scale: Int) -> Int
fn gfx_ar_line(canvas: &mut GfxCanvas, x0: Int, y0: Int, x1: Int, y1: Int, color: Int, scale: Int) -> Unit
fn gfx_ar_circle(canvas: &mut GfxCanvas, cx: Int, cy: Int, r: Int, color: Int, scale: Int) -> Unit
fn gfx_ar_dot(canvas: &mut GfxCanvas, x: Int, y: Int, color: Int, scale: Int) -> Unit
fn gfx_ar_dots(canvas: &mut GfxCanvas, cx: Int, y: Int, count: Int, color: Int, scale: Int) -> Unit
fn gfx_ar_draw_glyph(canvas: &mut GfxCanvas, x: Int, y: Int, cp: Int, form: Int, color: Int, scale: Int) -> Unit
fn gfx_arabic_text_height(scale: Int) -> Int
fn gfx_draw_arabic(canvas: &mut GfxCanvas, x: Int, y: Int, text: &String, color: Int, scale: Int) -> Int
fn gfx_div_round(n: Int, d: Int) -> Int
fn gfx_clamp_int(v: Int, lo: Int, hi: Int) -> Int
fn gfx_sin_milli(milli_deg: Int) -> Int
fn gfx_cos_milli(milli_deg: Int) -> Int
fn gfx_color_rgb(r: Int, g: Int, b: Int) -> GfxColor
fn gfx_color_rgba(r: Int, g: Int, b: Int, a: Int) -> GfxColor
fn gfx_color_packed(c: &GfxColor) -> Int
fn gfx_color_from_packed(packed: Int, alpha: Int) -> GfxColor
fn gfx_color_with_alpha(c: &GfxColor, alpha: Int) -> GfxColor
fn gfx_color_over(c: &GfxColor, dst_packed: Int) -> Int
fn gfx_hex_digit(b: Int) -> Int
fn gfx_color_parse_hex(text: &String) -> Option<GfxColor>
fn gfx_hex_byte(v: Int) -> String
fn gfx_color_to_hex(c: &GfxColor) -> String
fn gfx_color_hsl(h_milli_deg: Int, s_mille: Int, l_mille: Int) -> GfxColor
fn gfx_abs_mille(v: Int) -> Int
fn gfx_color_to_hsl(c: &GfxColor) -> (Int, Int, Int)
fn gfx_color_hsv(h_milli_deg: Int, s_mille: Int, v_mille: Int) -> GfxColor
fn gfx_color_to_hsv(c: &GfxColor) -> (Int, Int, Int)
fn gfx_hsl_exact(c: Int) -> (Float, Float, Float)
fn gfx_hsl_channel_byte(v: Float) -> Int
fn gfx_lerp_color_hsl(c1: Int, c2: Int, t: Int) -> Int
fn gfx_transform_identity() -> GfxTransform
fn gfx_transform_translate(tx: Int, ty: Int) -> GfxTransform
fn gfx_transform_scale(sx_mille: Int, sy_mille: Int) -> GfxTransform
fn gfx_transform_rotate(milli_deg: Int) -> GfxTransform
fn gfx_transform_apply(t: &GfxTransform, x: Int, y: Int) -> (Int, Int)
fn gfx_transform_apply_milli(t: &GfxTransform, x_milli: Int, y_milli: Int) -> (Int, Int)
fn gfx_transform_compose(outer: &GfxTransform, inner: &GfxTransform) -> GfxTransform
fn gfx_transform_determinant_mille(t: &GfxTransform) -> Int
fn gfx_transform_invert(t: &GfxTransform) -> Option<GfxTransform>
fn gfx_path_new() -> GfxPath
fn gfx_path_move_to(p: &mut GfxPath, x: Int, y: Int) -> Unit
fn gfx_path_line_to(p: &mut GfxPath, x: Int, y: Int) -> Unit
fn gfx_path_quad_to(p: &mut GfxPath, cx: Int, cy: Int, x: Int, y: Int) -> Unit
fn gfx_path_cubic_to(p: &mut GfxPath, c1x: Int, c1y: Int, c2x: Int, c2y: Int, x: Int, y: Int) -> Unit
fn gfx_path_close(p: &mut GfxPath) -> Unit
fn gfx_path_rect(p: &mut GfxPath, x: Int, y: Int, w: Int, h: Int) -> Unit
fn gfx_path_circle(p: &mut GfxPath, cx: Int, cy: Int, r: Int) -> Unit
fn gfx_path_curve_steps(poly_len: Int) -> Int
fn gfx_path_flatten(p: &GfxPath) -> (List<Int>, List<Int>)
fn gfx_path_bounds(p: &GfxPath) -> (Int, Int, Int, Int)
fn gfx_path_length(p: &GfxPath) -> Int
fn gfx_path_contains_flat(pts: &List<Int>, starts: &List<Int>, x_mille: Int, y_mille: Int, rule: Int) -> Bool
fn gfx_path_contains_flat_cov(pts: &List<Int>, starts: &List<Int>, x_mille: Int, y_mille: Int, rule: Int, on_edge_inside: Bool) -> Bool
fn gfx_path_contains(p: &GfxPath, x: Int, y: Int, rule: Int) -> Bool
fn gfx_min_int(a: Int, b: Int) -> Int
fn gfx_max_int(a: Int, b: Int) -> Int
fn gfx_fill_path(canvas: &mut GfxCanvas, p: &GfxPath, color: Int, alpha: Int, rule: Int) -> Unit
fn gfx_fill_path_aa(canvas: &mut GfxCanvas, p: &GfxPath, color: Int, alpha: Int, rule: Int) -> Unit
fn gfx_paint_new(color: Int) -> GfxPaint
fn gfx_paint_stroke(color: Int, width: Int) -> GfxPaint
fn gfx_stroke_path_mask(canvas: &mut GfxCanvas, p: &GfxPath, paint: &GfxPaint) -> Unit
fn gfx_stroke_path(canvas: &mut GfxCanvas, p: &GfxPath, paint: &GfxPaint) -> Unit
fn gfx_stamp(canvas: &mut GfxCanvas, x: Int, y: Int, width: Int, paint: &GfxPaint) -> Unit
fn gfx_draw_line_alpha(canvas: &mut GfxCanvas, x0: Int, y0: Int, x1: Int, y1: Int, color: Int, alpha: Int, thickness: Int) -> Unit
fn gfx_floor_div_mille(v: Int) -> Int
fn gfx_draw_line_aa(canvas: &mut GfxCanvas, x0: Int, y0: Int, x1: Int, y1: Int, color: Int) -> Unit
fn gfx_atan2_milli_deg(y: Int, x: Int) -> Int
fn gfx_cov_blend_clipped(canvas: &mut GfxCanvas, x: Int, y: Int, color: Int, cov_mille: Int, alpha: Int, clip_x: Int, clip_y: Int, clip_w: Int, clip_h: Int) -> Unit
fn gfx_segment_dist_mille(px: Int, py: Int, x0: Int, y0: Int, x1: Int, y1: Int, round_caps: Bool) -> Int
fn gfx_line_cov_mille(x: Int, y: Int, x0: Int, y0: Int, x1: Int, y1: Int, width_mille: Int, round_caps: Bool) -> Int
fn gfx_draw_line_thick_aa_clipped(canvas: &mut GfxCanvas, x0: Int, y0: Int, x1: Int, y1: Int, color: Int, alpha: Int, width: Int, clip_x: Int, clip_y: Int, clip_w: Int, clip_h: Int) -> Unit
fn gfx_draw_line_thick_aa(canvas: &mut GfxCanvas, x0: Int, y0: Int, x1: Int, y1: Int, color: Int, alpha: Int, width: Int) -> Unit
fn gfx_cov_stamp_line(buf: &mut List<Int>, bw: Int, bh: Int, ox: Int, oy: Int, x0: Int, y0: Int, x1: Int, y1: Int, width_mille: Int, round_caps: Bool) -> Unit
fn gfx_stroke_path_aa_clipped(canvas: &mut GfxCanvas, p: &GfxPath, paint: &GfxPaint, clip_x: Int, clip_y: Int, clip_w: Int, clip_h: Int) -> Unit
fn gfx_stroke_path_aa(canvas: &mut GfxCanvas, p: &GfxPath, paint: &GfxPaint) -> Unit
fn gfx_norm_milli_deg(a: Int) -> Int
fn gfx_draw_arc_aa(canvas: &mut GfxCanvas, cx: Int, cy: Int, r: Int, start_milli_deg: Int, sweep_milli_deg: Int, color: Int, alpha: Int, thickness: Int) -> Unit
fn gfx_fill_pie_aa(canvas: &mut GfxCanvas, cx: Int, cy: Int, r: Int, start_milli_deg: Int, sweep_milli_deg: Int, color: Int, alpha: Int) -> Unit
fn gfx_ellipse_sd_mille(dx: Int, dy: Int, rx: Int, ry: Int) -> Int
fn gfx_draw_ellipse_aa(canvas: &mut GfxCanvas, cx: Int, cy: Int, rx: Int, ry: Int, color: Int, alpha: Int) -> Unit
fn gfx_rounded_rect_radius_mille(w: Int, h: Int, radius: Int) -> Int
fn gfx_rounded_rect_sd_mille(px: Int, py: Int, x: Int, y: Int, w: Int, h: Int, r_mille: Int) -> Int
fn gfx_rounded_rect_coverage_mille(px: Int, py: Int, x: Int, y: Int, w: Int, h: Int, radius: Int) -> Int
fn gfx_corner_band(r_mille: Int, y_from_edge: Int, r: Int) -> (Int, Int)
fn gfx_blend_span(canvas: &mut GfxCanvas, yy: Int, x0: Int, x1: Int, color: Int, alpha: Int) -> Unit
fn gfx_fill_rounded_rect(canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, radius: Int, color: Int, alpha: Int) -> Unit
fn gfx_stroke_rounded_rect_alpha(canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, radius: Int, color: Int, thickness: Int, alpha: Int) -> Unit
fn gfx_stroke_rounded_rect(canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, radius: Int, color: Int, thickness: Int) -> Unit
fn gfx_cov_alpha(cov_mille: Int, alpha: Int) -> Int
fn gfx_fill_circle_aa(canvas: &mut GfxCanvas, cx: Int, cy: Int, r: Int, color: Int, alpha: Int) -> Unit
fn gfx_draw_circle_aa(canvas: &mut GfxCanvas, cx: Int, cy: Int, r: Int, color: Int, alpha: Int) -> Unit
fn gfx_fill_ellipse_aa(canvas: &mut GfxCanvas, cx: Int, cy: Int, rx: Int, ry: Int, color: Int, alpha: Int) -> Unit
fn gfx_fill_triangle_aa(canvas: &mut GfxCanvas, x0: Int, y0: Int, x1: Int, y1: Int, x2: Int, y2: Int, color: Int, alpha: Int) -> Unit
fn gfx_blit_scaled_smooth(canvas: &mut GfxCanvas, src: &GfxCanvas, dx: Int, dy: Int, dw: Int, dh: Int, transparent: Int) -> Unit
fn gfx_smoothstep_mille(t: Int) -> Int
fn gfx_draw_rounded_rect_shadow(canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, radius: Int, dx: Int, dy: Int, blur: Int, color: Int, alpha: Int) -> Unit
fn gfx_draw_rounded_rect_shadow_ring( canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, radius: Int, dx: Int, dy: Int, blur: Int, color: Int, alpha: Int) -> Unit
fn gfx_shadow_impl(canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, radius: Int, dx: Int, dy: Int, blur: Int, color: Int, alpha: Int, ring_only: Bool) -> Unit
fn gfx_draw_elevation_shadow(canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, radius: Int, elevation: Int, color: Int) -> Unit
fn gfx_draw_arc(canvas: &mut GfxCanvas, cx: Int, cy: Int, r: Int, start_milli_deg: Int, sweep_milli_deg: Int, color: Int, thickness: Int) -> Unit
fn gfx_fill_pie(canvas: &mut GfxCanvas, cx: Int, cy: Int, r: Int, start_milli_deg: Int, sweep_milli_deg: Int, color: Int, alpha: Int) -> Unit
fn gfx_gradient_linear(x0: Int, y0: Int, x1: Int, y1: Int) -> GfxGradient
fn gfx_gradient_radial(cx: Int, cy: Int, radius: Int) -> GfxGradient
fn gfx_gradient_add_stop(g: &mut GfxGradient, pos_mille: Int, color: Int, alpha: Int) -> Unit
fn gfx_gradient_sample_eased(g: &GfxGradient, t_mille: Int, smooth: Bool) -> (Int, Int)
fn gfx_gradient_sample(g: &GfxGradient, t_mille: Int) -> (Int, Int)
fn gfx_gradient_sample_smooth(g: &GfxGradient, t_mille: Int) -> (Int, Int)
fn gfx_gradient_t_at(g: &GfxGradient, x: Int, y: Int) -> Int
fn gfx_gradient_t_at_pixel(g: &GfxGradient, x: Int, y: Int) -> Int
fn gfx_fill_rect_gradient(canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, g: &GfxGradient) -> Unit
fn gfx_fill_circle_gradient(canvas: &mut GfxCanvas, cx: Int, cy: Int, r: Int, g: &GfxGradient) -> Unit
fn gfx_fill_rounded_rect_gradient(canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, radius: Int, g: &GfxGradient) -> Unit
fn gfx_brush_solid(color: Int, alpha: Int) -> GfxBrush
fn gfx_brush_gradient(g: GfxGradient) -> GfxBrush
fn gfx_brush_sample(b: &GfxBrush, x: Int, y: Int) -> (Int, Int)
fn gfx_brush_sample_pixel(b: &GfxBrush, x: Int, y: Int) -> (Int, Int)
fn gfx_fill_rect_brush(canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, b: &GfxBrush) -> Unit
fn createShader(kind: Int, color_a: Int, color_b: Int, cell: Int) -> GfxShader
fn gfx_shader_sample(s: &GfxShader, x: Int, y: Int) -> (Int, Int)
fn gfx_shader_sample_pixel(s: &GfxShader, x: Int, y: Int) -> (Int, Int)
fn gfx_floor_div(a: Int, b: Int) -> Int
fn gfx_fill_rect_shader(canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, s: &GfxShader) -> Unit
fn gfx_bitmap_from_canvas(canvas: GfxCanvas) -> GfxBitmap
fn gfx_bitmap_new(w: Int, h: Int, color: Int, alpha: Int) -> GfxBitmap
fn loadTexture(path: &String) -> Option<GfxBitmap>
fn gfx_wrap_coord(v: Int, size: Int, wrap: Int) -> Int
fn gfx_bitmap_sample(b: &GfxBitmap, u_mille: Int, v_mille: Int, wrap: Int, filter: Int) -> (Int, Int)
fn gfx_resample_weights(i: Int, dw: Int, sw: Int) -> (Int, List<Int>)
fn drawImage(canvas: &mut GfxCanvas, bitmap: &GfxBitmap, dx: Int, dy: Int, dw: Int, dh: Int, opacity: Int, filter: Int, wrap: Int) -> Unit
fn gfx_draw_bitmap_transformed(canvas: &mut GfxCanvas, bitmap: &GfxBitmap, transform: &GfxTransform, opacity: Int, filter: Int) -> Bool
fn gfx_image_cache_new(capacity: Int) -> GfxImageCache
fn gfx_image_cache_index(cache: &GfxImageCache, key: &String) -> Int
fn gfx_image_cache_get(cache: &mut GfxImageCache, key: &String) -> Int
fn gfx_image_cache_put(cache: &mut GfxImageCache, key: &String, bitmap: GfxBitmap) -> Unit
fn gfx_rect_new(x: Int, y: Int, w: Int, h: Int) -> GfxRect
fn gfx_rect_is_empty(r: &GfxRect) -> Bool
fn gfx_rect_area(r: &GfxRect) -> Int
fn gfx_rect_union(a: &GfxRect, b: &GfxRect) -> GfxRect
fn gfx_rect_intersect(a: &GfxRect, b: &GfxRect) -> GfxRect
fn gfx_rect_contains(r: &GfxRect, x: Int, y: Int) -> Bool
fn gfx_rect_expand(r: &GfxRect, amount: Int) -> GfxRect
fn gfx_blend_mode_channel(dst: Int, src: Int, mode: Int) -> Int
fn gfx_blend_mode_color(dst: Int, src: Int, mode: Int) -> Int
fn gfx_isqrt_round(n: Int) -> Int
fn gfx_isqrt_round_div(n: Int, d: Int) -> Int
fn gfx_blend_gamma2(dst: Int, src: Int, alpha: Int) -> Int
fn gfx_lerp_color_gamma2(c1: Int, c2: Int, t: Int) -> Int
fn gfx_layer_new(canvas: GfxCanvas, x: Int, y: Int) -> GfxLayer
fn gfx_composite_layer(dst: &mut GfxCanvas, layer: &GfxLayer) -> Unit
fn gfx_composite_layers(dst: &mut GfxCanvas, layers: &List<GfxLayer>) -> Unit
fn gfx_frame_stats_new() -> GfxFrameStats
fn gfx_should_render(stats: &GfxFrameStats, now_ms: Int, vsync_hz: Int, dirty: Bool) -> Bool
fn gfx_frame_fps_mille(stats: &GfxFrameStats) -> Int
fn gfx_context_new(w: Int, h: Int, bg: Int) -> GfxContext
fn gfx_context_save(ctx: &mut GfxContext) -> Unit
fn gfx_context_restore(ctx: &mut GfxContext) -> Bool
fn setTransform(ctx: &mut GfxContext, transform: GfxTransform) -> Unit
fn gfx_context_translate(ctx: &mut GfxContext, tx: Int, ty: Int) -> Unit
fn gfx_context_scale(ctx: &mut GfxContext, sx_mille: Int, sy_mille: Int) -> Unit
fn gfx_context_rotate(ctx: &mut GfxContext, milli_deg: Int) -> Unit
fn gfx_context_clip_rect(ctx: &mut GfxContext, x: Int, y: Int, w: Int, h: Int) -> Unit
fn gfx_context_note_draw(ctx: &mut GfxContext, bounds: &GfxRect) -> Unit
fn beginFrame(ctx: &mut GfxContext, now_ms: Int) -> Bool
fn endFrame(ctx: &mut GfxContext, now_ms: Int) -> Int
fn gfx_context_pixel(ctx: &mut GfxContext, x: Int, y: Int, color: Int, alpha: Int) -> Unit
fn gfx_context_fill_rect(ctx: &mut GfxContext, x: Int, y: Int, w: Int, h: Int, color: Int, alpha: Int) -> Unit
fn drawLine(ctx: &mut GfxContext, x0: Int, y0: Int, x1: Int, y1: Int) -> Unit
fn drawRect(ctx: &mut GfxContext, x: Int, y: Int, w: Int, h: Int) -> Unit
fn drawCircle(ctx: &mut GfxContext, cx: Int, cy: Int, r: Int) -> Unit
fn drawPath(ctx: &mut GfxContext, path: &GfxPath) -> Unit
fn gfx_font_data() -> String
fn gfx_font_meta(cp: Int) -> List<Int>
fn gfx_text_is_arabic(cp: Int) -> Bool
fn gfx_arabic_scale_for(scale: Int) -> Int
fn gfx_is_spacing_mark(cp: Int) -> Bool
fn gfx_is_virama(cp: Int) -> Bool
fn gfx_is_combining_mark(cp: Int) -> Bool
fn gfx_bidi_class(cp: Int) -> Int
fn gfx_text_base_rtl_cps(cps: &List<Int>) -> Bool
fn gfx_text_base_rtl(text: &String) -> Bool
fn gfx_bidi_levels_flat(cps: &List<Int>, base_rtl: Bool) -> List<Int>
fn gfx_bidi_first_strong_rtl(cps: &List<Int>, start: Int, end: Int) -> Bool
fn gfx_bidi_levels_range(cps: &List<Int>, start: Int, end: Int, base_rtl: Bool, base_level: Int, levels: &mut List<Int>) -> Unit
fn gfx_bidi_levels(cps: &List<Int>, base_rtl: Bool) -> List<Int>
fn gfx_bidi_visual_order(cps: &List<Int>, base_rtl: Bool) -> List<Int>
fn gfx_bidi_mirror(cp: Int) -> Int
fn gfx_bidi_visual_text(text: &String) -> String
fn gfx_font_read_uint(data: &String, pos: Int) -> List<Int>
fn gfx_font_read_int(data: &String, pos: Int) -> List<Int>
fn gfx_is_hangul_syllable(cp: Int) -> Bool
fn gfx_font_has_glyph(cp: Int) -> Bool
fn gfx_hangul_place(out: &mut List<Int>, jamo_cp: Int, x0: Int, y0: Int, x1: Int, y1: Int, uniform: Bool) -> Int
fn gfx_hangul_outline(cp: Int) -> List<Int>
fn gfx_font_outline(cp: Int) -> List<Int>
fn gfx_font_advance_milli(cp: Int, scale_milli: Int) -> Int
fn gfx_text_cp_advance_milli(cp: Int, scale_milli: Int) -> Int
fn gfx_tab_advance_milli(pos_milli: Int, scale_milli: Int) -> Int
fn gfx_kern_base(cp: Int) -> Int
fn gfx_kern_em(prev_in: Int, cur_in: Int) -> Int
fn gfx_kern_milli(prev: Int, cur: Int, scale_milli: Int) -> Int
fn gfx_compose_pair(base: Int, mark_in: Int) -> Int
fn gfx_text_compose_cps(cps: &List<Int>) -> List<Int>
fn gfx_text_line_width_milli(cps: &List<Int>, scale_milli: Int) -> Int
fn gfx_measure_text_milli(text: &String, scale_milli: Int) -> Int
fn gfx_measure_text_unicode(text: &String, scale: Int) -> Int
fn gfx_text_height_milli(text: &String, scale_milli: Int) -> Int
fn gfx_text_height_unicode(text: &String, scale: Int) -> Int
fn gfx_ceil_div1000(v: Int) -> Int
fn gfx_font_draw_glyph(canvas: &mut GfxCanvas, origin_milli_x: Int, baseline_milli_y: Int, cp: Int, color: Int, scale_milli: Int) -> Unit
fn gfx_arabic_is_segment_letter(cp: Int) -> Bool
fn gfx_draw_text_direct(canvas: &mut GfxCanvas, x: Int, y: Int, text: &String, color: Int, scale_milli: Int) -> Int
fn gfx_text_cache_blit(canvas: &mut GfxCanvas, idx: Int, x: Int, y: Int, color: Int, clip_x: Int, clip_y: Int, clip_w: Int, clip_h: Int) -> Unit
fn gfx_draw_text_milli_clipped(canvas: &mut GfxCanvas, x: Int, y: Int, text: &String, color: Int, scale_milli: Int, clip_x: Int, clip_y: Int, clip_w: Int, clip_h: Int) -> Int
fn gfx_draw_text_milli(canvas: &mut GfxCanvas, x: Int, y: Int, text: &String, color: Int, scale_milli: Int) -> Int
fn gfx_draw_text_milli_clipped_alpha( canvas: &mut GfxCanvas, x: Int, y: Int, text: &String, color: Int, alpha: Int, scale_milli: Int, clip_x: Int, clip_y: Int, clip_w: Int, clip_h: Int) -> Int
fn gfx_draw_text_unicode(canvas: &mut GfxCanvas, x: Int, y: Int, text: &String, color: Int, scale: Int) -> Int
fn gfx_weight_dx_milli(scale_milli: Int, weight: Int) -> Int
fn gfx_measure_text_milli_weighted(text: &String, scale_milli: Int, weight: Int) -> Int
fn gfx_draw_text_milli_weighted_clipped( canvas: &mut GfxCanvas, x: Int, y: Int, text: &String, color: Int, scale_milli: Int, weight: Int, clip_x: Int, clip_y: Int, clip_w: Int, clip_h: Int) -> Int
fn gfx_draw_text_milli_weighted(canvas: &mut GfxCanvas, x: Int, y: Int, text: &String, color: Int, scale_milli: Int, weight: Int) -> Int
fn gfx_cps_to_string(cps: &List<Int>, start: Int, end: Int) -> String
fn gfx_is_break_space(cp: Int) -> Bool
fn gfx_is_prepend(cp: Int) -> Bool
fn gfx_is_gcb_control(cp: Int) -> Bool
fn gfx_text_cluster_end(cps: &List<Int>, start: Int) -> Int
fn gfx_wrap_line_string(cps: &List<Int>, start: Int, end: Int, broken: Bool) -> String
fn gfx_ellipsize_milli(text: &String, max_w: Int, scale_milli: Int) -> String
fn gfx_wrap_text_milli(text: &String, max_w: Int, scale_milli: Int) -> List<String>
fn drawText(ctx: &mut GfxContext, x: Int, y: Int, text: &String, scale: Int) -> Unit
fn gfx_canvas_diff_rect(a: &GfxCanvas, b: &GfxCanvas) -> GfxRect
fn gfx_canvas_equal(a: &GfxCanvas, b: &GfxCanvas) -> Bool
```
