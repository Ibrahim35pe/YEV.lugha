#!/usr/bin/env python3
"""Closure48-a: graphics/colours quality in std/gfx.yev.

Verified-in-code defects fixed (API unchanged, additions only):
1. Gradients: gfx_lerp_color truncated toward zero, biasing
   darkening ramps up to 1 LSB and delaying the first step;
   gradient alpha/local-t truncated too; radial t used whole-pixel
   floor(sqrt), biasing rings low by up to a pixel of radius.
   Now one round-half-away rule + milli-pixel radial distance,
   plus Bayer-dithered gradient fills (banding) and smoothstep
   segment easing.
2. Alpha: gradient stops and bilinear texels interpolated in
   straight RGBA, so a transparent stop/texel's RGB fringed into
   visible pixels (red -> transparent-blue went purple). Now
   premultiplied interpolation/filtering with a single rounding;
   opacity multiplication rounded; premultiply/unpremultiply/
   blend_premul/composite_alpha helpers added. Blend modes
   multiply/screen truncated (darkening composites); now rounded,
   with overlay/darken/lighten added, plus opt-in gamma-2
   (approx. linear-light) blend/lerp.
3. Rounded rect: hard staircase corners (inset = r - isqrt(...)),
   radius floored to whole pixels. Now analytic SDF coverage at
   pixel centres, milli-pixel radius (odd pill = true 2.5px),
   AA stroke as outer-minus-inner coverage staying inside the
   box, and gradient-filled rounded rect.
4. Shadows: none in gfx (UI stamped a hard offset copy at fixed
   alpha 70). Now gfx_draw_rounded_rect_shadow (smoothstep SDF
   falloff over blur) + elevation preset.

Checks: structural (new API present, old signatures intact) and,
when yevc is built, a behavioural probe whose expected values are
computed independently below (float SDF / premultiplied math).
"""
import math
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


gfx = (ROOT / "std" / "gfx.yev").read_text()
for name in ("gfx_round_div", "gfx_alpha_mul", "gfx_composite_alpha",
             "gfx_lerp_byte", "gfx_premultiply", "gfx_unpremultiply",
             "gfx_blend_premul", "gfx_dither_bayer4",
             "gfx_lerp_color_dithered", "fill_gradient_v_dithered",
             "fill_gradient_h_dithered",
             "gfx_rounded_rect_coverage_mille",
             "gfx_stroke_rounded_rect_alpha",
             "gfx_smoothstep_mille", "gfx_draw_rounded_rect_shadow",
             "gfx_draw_elevation_shadow",
             "gfx_gradient_sample_smooth",
             "gfx_fill_rounded_rect_gradient",
             "GFX_BLEND_OVERLAY", "GFX_BLEND_DARKEN",
             "GFX_BLEND_LIGHTEN", "gfx_blend_gamma2",
             "gfx_lerp_color_gamma2"):
    check(f"new API {name}", name in gfx)
for sig in ("fn gfx_blend(dst: Int, src: Int, alpha: Int) -> Int",
            "fn gfx_lerp_color(c1: Int, c2: Int, t: Int) -> Int",
            "fn gfx_fill_rounded_rect(canvas: &mut GfxCanvas, x: Int, y: Int,",
            "fn gfx_stroke_rounded_rect(canvas: &mut GfxCanvas, x: Int, y: Int,",
            "fn gfx_gradient_sample(g: &GfxGradient, t_mille: Int) -> (Int, Int)",
            "fn gfx_gradient_t_at(g: &GfxGradient, x: Int, y: Int) -> Int"):
    check(f"old signature kept: {sig[:44]}", sig in gfx)
check("no truncating lerp left",
      "(gfx_red_of(c2) - gfx_red_of(c1)) * tt / 1000" not in gfx)
check("no straight-alpha gradient lerp left",
      "gfx_lerp_color(g.stops[i + 1]" not in gfx)

PROBE = r'''
import "GFX_PATH";

fn kv(k: &String, v: Int) -> Unit {
    println(k + "=" + gfx_int_to_string(v));
}

fn main() -> Int {
    // --- rounding / alpha core ---
    kv(&"lerp_mid", gfx_red_of(gfx_lerp_color(GFX_BLACK, GFX_WHITE, 500)));
    kv(&"lerp_mid_rev", gfx_red_of(gfx_lerp_color(GFX_WHITE, GFX_BLACK, 500)));
    kv(&"lerp_step", gfx_red_of(gfx_lerp_color(GFX_BLACK, GFX_WHITE, 2)));
    kv(&"lerp_step_rev", gfx_red_of(gfx_lerp_color(GFX_WHITE, GFX_BLACK, 2)));
    kv(&"alpha_mul_id", gfx_alpha_mul(255, 77));
    kv(&"alpha_mul_half", gfx_alpha_mul(128, 128));
    kv(&"composite_a", gfx_composite_alpha(128, 128));
    kv(&"premul_r", gfx_red_of(gfx_premultiply(GFX_RED, 128)));
    kv(&"unpremul_r", gfx_red_of(gfx_unpremultiply(
        gfx_premultiply(GFX_RED, 128), 128)));
    kv(&"unpremul_zero", gfx_unpremultiply(GFX_BLUE, 0));
    kv(&"blend_premul_r", gfx_red_of(gfx_blend_premul(
        GFX_BLACK, gfx_premultiply(GFX_RED, 128), 128)));
    // --- dither: 4x4 average of exact 127.5 ---
    var dsum = 0;
    var dy = 0;
    while dy < 4 {
        var dx = 0;
        while dx < 4 {
            dsum = dsum + gfx_red_of(gfx_lerp_color_dithered(
                GFX_BLACK, GFX_WHITE, 500, dx, dy));
            dx = dx + 1;
        }
        dy = dy + 1;
    }
    kv(&"dither_sum16", dsum);
    var dg = gfx_canvas_new(16, 256, GFX_BLACK);
    dg.fill_gradient_v_dithered(0, 0, 16, 256, GFX_BLACK, GFX_WHITE);
    kv(&"dither_top", dg.get_pixel(3, 0));
    kv(&"dither_bottom", dg.get_pixel(3, 255));
    var rowsum = 0;
    var cx = 0;
    while cx < 16 {
        rowsum = rowsum + gfx_red_of(dg.get_pixel(cx, 128));
        cx = cx + 1;
    }
    kv(&"dither_row128_sum", rowsum);
    // --- gradient premultiplied / easing / t_at ---
    var grad = gfx_gradient_linear(0, 0, 100, 0);
    gfx_gradient_add_stop(&mut grad, 0, GFX_RED, 255);
    gfx_gradient_add_stop(&mut grad, 1000, GFX_BLUE, 0);
    let mid = gfx_gradient_sample(&grad, 500);
    kv(&"grad_mid_r", gfx_red_of(mid.0));
    kv(&"grad_mid_b", gfx_blue_of(mid.0));
    kv(&"grad_mid_a", mid.1);
    let sm = gfx_gradient_sample_smooth(&grad, 250);
    kv(&"grad_smooth_a", sm.1);
    kv(&"smoothstep250", gfx_smoothstep_mille(250));
    kv(&"smoothstep0", gfx_smoothstep_mille(0));
    kv(&"smoothstep1000", gfx_smoothstep_mille(1000));
    var radial = gfx_gradient_radial(0, 0, 100);
    kv(&"radial_t_3040", gfx_gradient_t_at(&radial, 30, 40));
    kv(&"radial_t_1010", gfx_gradient_t_at(&radial, 10, 10));
    // --- rounded rect coverage / fill / stroke ---
    kv(&"cov_corner", gfx_rounded_rect_coverage_mille(10, 10, 10, 10, 40, 40, 10));
    kv(&"cov_edge16", gfx_rounded_rect_coverage_mille(16, 10, 10, 10, 40, 40, 10));
    kv(&"cov_edge16_mirror", gfx_rounded_rect_coverage_mille(43, 10, 10, 10, 40, 40, 10));
    kv(&"cov_edge16_bottom", gfx_rounded_rect_coverage_mille(16, 49, 10, 10, 40, 40, 10));
    kv(&"cov_interior", gfx_rounded_rect_coverage_mille(30, 30, 10, 10, 40, 40, 10));
    kv(&"cov_outside", gfx_rounded_rect_coverage_mille(9, 30, 10, 10, 40, 40, 10));
    kv(&"cov_pill_left", gfx_rounded_rect_coverage_mille(0, 2, 0, 0, 5, 5, 10));
    kv(&"cov_pill_corner", gfx_rounded_rect_coverage_mille(0, 0, 0, 0, 5, 5, 10));
    var cv = gfx_canvas_new(60, 60, GFX_WHITE);
    gfx_fill_rounded_rect(&mut cv, 10, 10, 40, 40, 10, GFX_BLACK, 255);
    kv(&"fill_corner", gfx_red_of(cv.get_pixel(10, 10)));
    kv(&"fill_edge16", gfx_red_of(cv.get_pixel(16, 10)));
    kv(&"fill_interior", gfx_red_of(cv.get_pixel(30, 30)));
    var sq = gfx_canvas_new(20, 20, GFX_WHITE);
    gfx_fill_rounded_rect(&mut sq, 2, 2, 10, 10, 0, GFX_BLACK, 255);
    kv(&"fill_r0_corner", sq.get_pixel(2, 2));
    kv(&"fill_r0_outside", sq.get_pixel(1, 2));
    var st = gfx_canvas_new(60, 60, GFX_WHITE);
    gfx_stroke_rounded_rect(&mut st, 10, 10, 40, 40, 10, GFX_BLACK, 2);
    kv(&"stroke_top", gfx_red_of(st.get_pixel(30, 10)));
    kv(&"stroke_top2", gfx_red_of(st.get_pixel(30, 11)));
    kv(&"stroke_inside", gfx_red_of(st.get_pixel(30, 12)));
    kv(&"stroke_corner_diag", gfx_red_of(st.get_pixel(13, 13)));
    kv(&"stroke_outside_box", gfx_red_of(st.get_pixel(9, 30)));
    // --- shadow ---
    var sh = gfx_canvas_new(80, 80, GFX_WHITE);
    gfx_draw_rounded_rect_shadow(&mut sh, 20, 20, 40, 40, 8, 0, 4, 8,
                                 GFX_BLACK, 100);
    kv(&"shadow_centre", gfx_red_of(sh.get_pixel(40, 44)));
    kv(&"shadow_below64", gfx_red_of(sh.get_pixel(40, 64)));
    kv(&"shadow_below67", gfx_red_of(sh.get_pixel(40, 67)));
    kv(&"shadow_below68", gfx_red_of(sh.get_pixel(40, 68)));
    kv(&"shadow_far", gfx_red_of(sh.get_pixel(40, 75)));
    var el0 = gfx_canvas_new(80, 80, GFX_WHITE);
    gfx_draw_elevation_shadow(&mut el0, 20, 20, 40, 40, 8, 0, GFX_BLACK);
    kv(&"elev0", el0.get_pixel(40, 65));
    var el8 = gfx_canvas_new(80, 80, GFX_WHITE);
    gfx_draw_elevation_shadow(&mut el8, 20, 20, 40, 40, 8, 8, GFX_BLACK);
    kv(&"elev8_below", gfx_red_of(el8.get_pixel(40, 63)));
    // --- rounded gradient ---
    var rg = gfx_canvas_new(60, 60, GFX_WHITE);
    var gg = gfx_gradient_linear(10, 10, 10, 50);
    gfx_gradient_add_stop(&mut gg, 0, GFX_RED, 255);
    gfx_gradient_add_stop(&mut gg, 1000, GFX_BLUE, 255);
    gfx_fill_rounded_rect_gradient(&mut rg, 10, 10, 40, 40, 10, &gg);
    kv(&"rgrad_corner", rg.get_pixel(10, 10));
    kv(&"rgrad_top_r", gfx_red_of(rg.get_pixel(30, 10)));
    kv(&"rgrad_bottom_b", gfx_blue_of(rg.get_pixel(30, 49)));
    // --- bitmap premultiplied bilinear ---
    var bmp = gfx_bitmap_new(2, 2, GFX_BLUE, 0);
    bmp.canvas.set_pixel(0, 0, GFX_RED);
    bmp.alphas[0] = 255;
    let bs = gfx_bitmap_sample(&bmp, 500, 500, GFX_WRAP_CLAMP,
                               GFX_FILTER_BILINEAR);
    kv(&"bmp_premul_r", gfx_red_of(bs.0));
    kv(&"bmp_premul_b", gfx_blue_of(bs.0));
    kv(&"bmp_premul_a", bs.1);
    // --- blend modes / gamma2 ---
    kv(&"multiply128", gfx_red_of(gfx_blend_mode_color(
        gfx_rgb(128, 0, 0), gfx_rgb(128, 0, 0), GFX_BLEND_MULTIPLY)));
    kv(&"screen128", gfx_red_of(gfx_blend_mode_color(
        gfx_rgb(128, 0, 0), gfx_rgb(128, 0, 0), GFX_BLEND_SCREEN)));
    kv(&"overlay", gfx_red_of(gfx_blend_mode_color(
        gfx_rgb(100, 0, 0), gfx_rgb(200, 0, 0), GFX_BLEND_OVERLAY)));
    kv(&"darken", gfx_red_of(gfx_blend_mode_color(
        gfx_rgb(100, 0, 0), gfx_rgb(200, 0, 0), GFX_BLEND_DARKEN)));
    kv(&"lighten", gfx_red_of(gfx_blend_mode_color(
        gfx_rgb(100, 0, 0), gfx_rgb(200, 0, 0), GFX_BLEND_LIGHTEN)));
    kv(&"gamma_blend", gfx_red_of(gfx_blend_gamma2(
        GFX_BLACK, GFX_WHITE, 128)));
    kv(&"gamma_lerp", gfx_red_of(gfx_lerp_color_gamma2(
        GFX_BLACK, GFX_WHITE, 500)));
    println("CLOSURE48A PROBE DONE");
    return 0;
}
'''


def coverage(px, py, x, y, w, h, r):
    """Independent float SDF coverage, per-mille."""
    r = min(r, min(w, h) / 2)
    qx = abs(px + 0.5 - (x + w / 2)) - (w / 2 - r)
    qy = abs(py + 0.5 - (y + h / 2)) - (h / 2 - r)
    if qx > 0 and qy > 0:
        sd = math.hypot(qx, qy) - r
    else:
        sd = max(qx, qy) - r
    return max(0.0, min(1.0, 0.5 - sd)) * 1000


yevc = None
for cand in (os.environ.get("YEVC"), ROOT / "target/release/yevc",
             ROOT / "target/debug/yevc"):
    if cand and pathlib.Path(cand).exists():
        yevc = pathlib.Path(cand)
        break
if yevc:
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "probe48a.yev"
        src.write_text(PROBE.replace("GFX_PATH",
                                     str(ROOT / "std/gfx.yev")))
        exe = pathlib.Path(td) / "probe48a"
        build = subprocess.run([str(yevc), "build", str(src), "-o",
                                str(exe)], capture_output=True,
                               text=True)
        check("yev probe builds", build.returncode == 0)
        if build.returncode != 0:
            print(build.stdout[-2000:], build.stderr[-2000:])
        else:
            run = subprocess.run([str(exe)], capture_output=True,
                                 text=True)
            check("yev probe runs",
                  run.returncode == 0
                  and "CLOSURE48A PROBE DONE" in run.stdout)
            d = {}
            for line in run.stdout.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    d[k.strip()] = int(v)

            def exact(k, want):
                check(f"{k} == {want} (got {d.get(k)})",
                      d.get(k) == want)

            def near(k, want, tol):
                check(f"{k} ~= {want} (got {d.get(k)})",
                      d.get(k) is not None
                      and abs(d[k] - want) <= tol)

            exact("lerp_mid", 128)
            exact("lerp_mid_rev", 127)
            exact("lerp_step", 1)
            exact("lerp_step_rev", 254)
            exact("alpha_mul_id", 77)
            exact("alpha_mul_half", 64)
            exact("composite_a", 192)
            exact("premul_r", 128)
            exact("unpremul_r", 255)
            exact("unpremul_zero", 0)
            exact("blend_premul_r", 128)
            exact("dither_sum16", 2040)  # avg exactly 127.5
            exact("dither_top", 0)
            exact("dither_bottom", 0xFFFFFF)
            # row 128 of 256: t=502, exact value 128.01, 16px avg
            near("dither_row128_sum", 16 * 128.01, 16)
            exact("grad_mid_r", 255)   # no purple fringe
            exact("grad_mid_b", 0)
            exact("grad_mid_a", 127)
            exact("smoothstep250", 156)
            exact("smoothstep0", 0)
            exact("smoothstep1000", 1000)
            # smooth alpha: lerp_byte(255,0,156) = 255-40 = 215
            exact("grad_smooth_a", 215)
            exact("radial_t_3040", 500)
            exact("radial_t_1010", 141)  # old whole-pixel: 140
            near("cov_corner", coverage(10, 10, 10, 10, 40, 40, 10), 2)
            near("cov_edge16", coverage(16, 10, 10, 10, 40, 40, 10), 2)
            exact("cov_edge16_mirror", d.get("cov_edge16"))
            exact("cov_edge16_bottom", d.get("cov_edge16"))
            exact("cov_interior", 1000)
            exact("cov_outside", 0)
            exact("cov_pill_left", 1000)
            near("cov_pill_corner", coverage(0, 0, 0, 0, 5, 5, 10), 2)
            exact("fill_corner", 255)
            cov = coverage(16, 10, 10, 10, 40, 40, 10) / 1000
            near("fill_edge16", 255 * (1 - cov), 2)
            exact("fill_interior", 0)
            exact("fill_r0_corner", 0)
            exact("fill_r0_outside", 0xFFFFFF)
            exact("stroke_top", 0)
            exact("stroke_top2", 0)
            exact("stroke_inside", 255)
            cov_o = coverage(13, 13, 10, 10, 40, 40, 10) / 1000
            cov_i = coverage(13, 13, 12, 12, 36, 36, 8) / 1000
            near("stroke_corner_diag",
                 255 * (1 - max(0.0, cov_o - cov_i)), 3)
            exact("stroke_outside_box", 255)
            exact("shadow_centre", 155)  # alpha 100 over white
            check("shadow falls off downward",
                  d["shadow_centre"] < d["shadow_below64"]
                  < d["shadow_below67"] <= d["shadow_below68"] == 255)
            exact("shadow_far", 255)
            exact("elev0", 0xFFFFFF)
            check("elev8 shadow visible below card",
                  d["elev8_below"] < 255)
            exact("rgrad_corner", 0xFFFFFF)
            exact("rgrad_top_r", 255)
            check("rgrad bottom mostly blue", d["rgrad_bottom_b"] > 240)
            exact("bmp_premul_r", 255)  # no blue fringe
            exact("bmp_premul_b", 0)
            exact("bmp_premul_a", 64)
            exact("multiply128", 64)
            exact("screen128", 192)
            exact("overlay", 157)
            exact("darken", 100)
            exact("lighten", 200)
            exact("gamma_blend", 181)
            exact("gamma_lerp", 180)
else:
    print("skip - yevc not built")

print(f"closure48-a checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
