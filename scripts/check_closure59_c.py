#!/usr/bin/env python3
"""Closure batch 59, track C (graphics/text/UI) oracle checks.

Host-only: builds a probe with yevc and asserts the exact
numeric/pixel values the batch fixed. No phone proof is
claimed; the app on Ibrahim's phone is the device check.

Defects pinned here (before -> after):
  * path fill counted samples exactly on an edge as inside,
    biasing ink by half a sample along the edge: a diamond
    of exact area 3200 inked 3220 (4x4 AA) / 3280 (hard).
    Coverage sampling now uses the winding tie-break;
    hit-testing still counts on-edge as inside.
  * ellipse signed distance was (q - 1) * min(rx, ry), exact
    only on the minor axis: a 30x15 outline inked 188.9px
    against its 145.3px perimeter and a pixel 1px outside
    the major-axis side read half coverage. True distance
    (q - 1) / |grad q| now drives outline, fill and the
    drawCircle annulus/union/clipped passes.
  * Arabic Supplement / Extended-A letters had no joining
    type, so neighbours shaped isolated; Extended-A marks
    and U+0674 broke joining and were strong AL in bidi
    instead of NSM; U+08E2 was NSM instead of AN.
  * step-start read 0 at t = 0 while steps(1, jump-start)
    read 1; lerp_angle reduced by repeated subtraction and
    hung on accumulated rotations (3.6e11 degrees).
  * 3D length overflowed/underflowed: normalising
    (1e200, 1e200, 0) hung in sqrt(inf), (1e-200, 0, 0)
    normalised to zero. Length is component-scaled now;
    sqrt/cbrt of inf return inf instead of looping.
  * the 44pt minimum touch target shrank to 22pt at 0.5x
    text scale.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
YEVC = pathlib.Path(os.environ.get(
    "YEVC", ROOT / "target" / "release" / "yevc"))


def check(cond, msg):
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)


def main():
    gfx = (ROOT / "std/gfx.yev").read_text()
    anim = (ROOT / "std/animation.yev").read_text()
    g3 = (ROOT / "std/graphics3d.yev").read_text()
    a11y = (ROOT / "std/accessibility.yev").read_text()
    # Public signatures preserved (additions only).
    for sig in (
        "fn gfx_path_contains_flat(pts: &List<Int>, starts: &List<Int>,",
        "fn gfx_draw_ellipse_aa(canvas: &mut GfxCanvas, cx: Int,",
        "fn gfx_arabic_joining(cp: Int) -> Int",
        "fn anim_lerp_angle_deg(a: Float, b: Float, t_in: Float) -> Float",
        "fn g3_vec_length(a: &Vec3) -> Float",
        "fn a11y_min_touch_target_milli(settings: &A11ySettings) -> Int",
    ):
        check(sig in gfx or sig in anim or sig in g3 or sig in a11y,
              f"signature kept: {sig}")
    for marker in ("gfx_path_contains_flat_cov",
                   "gfx_ellipse_sd_mille", "closure59-c"):
        check(marker in gfx, f"gfx marker {marker}")
    check(YEVC.exists(), f"yevc missing at {YEVC}")

    probe = r'''
import "std/gfx.yev";
import "std/animation.yev";
import "std/graphics3d.yev";
import "std/accessibility.yev";
fn kv(k: &String, v: Int) -> Unit {
    println(k + "=" + gfx_int_to_string(v));
}
fn ink(canvas: &GfxCanvas) -> Int {
    var total = 0; var i = 0;
    while i < canvas.pixels.len() {
        total = total + (255 - gfx_red_of(canvas.pixels[i]));
        i = i + 1;
    }
    return total * 1000 / 255;
}
fn forms(text: &String) -> String {
    let p = gfx_arabic_shape_pairs(&gfx_utf8_decode(text));
    var o = ""; var i = 0;
    while i < p.len() {
        o = o + gfx_int_to_string(p[i + 1]) + ",";
        i = i + 2;
    }
    return o;
}
fn main() -> Int {
    // Diamond path: exact area 3200 (diagonals 80 x 80).
    var p = gfx_path_new();
    gfx_path_move_to(&mut p, 50, 10);
    gfx_path_line_to(&mut p, 90, 50);
    gfx_path_line_to(&mut p, 50, 90);
    gfx_path_line_to(&mut p, 10, 50);
    gfx_path_close(&mut p);
    var c1 = gfx_canvas_new(100, 100, GFX_WHITE);
    gfx_fill_path_aa(&mut c1, &p, GFX_BLACK, 255,
                     GFX_FILL_NONZERO);
    kv(&"diamond_aa_ink", ink(&c1));
    var c2 = gfx_canvas_new(100, 100, GFX_WHITE);
    gfx_fill_path(&mut c2, &p, GFX_BLACK, 255,
                  GFX_FILL_NONZERO);
    kv(&"diamond_hard_ink", ink(&c2));
    // Hit-testing still counts on-edge as inside.
    kv(&"contains_edge",
       if gfx_path_contains(&p, 70, 30, GFX_FILL_NONZERO)
       { 1 } else { 0 });
    kv(&"contains_outside",
       if gfx_path_contains(&p, 95, 50, GFX_FILL_NONZERO)
       { 1 } else { 0 });
    // Ellipse outline 30x15: perimeter 145.3px.
    var c3 = gfx_canvas_new(100, 100, GFX_WHITE);
    gfx_draw_ellipse_aa(&mut c3, 50, 50, 30, 15,
                        GFX_BLACK, 255);
    kv(&"ellipse_outline_ink", ink(&c3));
    kv(&"ellipse_side_out1",
       gfx_red_of(c3.pixels[50 * 100 + 81]));
    kv(&"ellipse_top_out1",
       gfx_red_of(c3.pixels[34 * 100 + 50]));
    kv(&"ellipse_side_rim",
       gfx_red_of(c3.pixels[50 * 100 + 80]));
    // Ellipse fill 30x15: exact area pi*450 = 1413.7px.
    var c4 = gfx_canvas_new(120, 100, GFX_WHITE);
    gfx_fill_ellipse_aa(&mut c4, 60, 50, 30, 15,
                        GFX_BLACK, 255);
    kv(&"ellipse_fill_ink", ink(&c4));
    // drawCircle under non-uniform scale (ellipse 45x30
    // stroke annulus, alpha 128: rim reads ~127 once).
    var ctx = gfx_context_new(140, 100, GFX_WHITE);
    gfx_context_scale(&mut ctx, 1500, 1000);
    ctx.paint = gfx_paint_new(GFX_BLACK);
    ctx.paint.alpha = 128;
    ctx.paint.style = GFX_PAINT_STROKE;
    ctx.paint.stroke_width = 4;
    drawCircle(&mut ctx, 40, 50, 30);
    kv(&"ctx_ellipse_side",
       gfx_red_of(ctx.canvas.pixels[50 * 140 + 104]));
    kv(&"ctx_ellipse_outside",
       gfx_red_of(ctx.canvas.pixels[50 * 140 + 107]));
    // Arabic joining: beh + X + beh forms.
    println("supp_forms=" + forms(&"ب\u{750}ب"));
    println("exta_forms=" + forms(&"ب\u{8a0}ب"));
    println("exta_reh_forms=" + forms(&"ب\u{8aa}ب"));
    println("mark_forms=" + forms(&"ب\u{8ca}ب"));
    println("hamza_forms=" + forms(&"ب\u{674}ب"));
    kv(&"bidi_08ca", gfx_bidi_class(2250));
    kv(&"bidi_08e2", gfx_bidi_class(2274));
    kv(&"bidi_0674", gfx_bidi_class(1652));
    // Animation: step-start and huge accumulated angles.
    kv(&"step_start_0",
       toInt(anim_ease(ANIM_EASE_STEP_START, 0.0) * 1000.0));
    kv(&"steps1_start_0",
       toInt(anim_steps(1, ANIM_JUMP_START, 0.0) * 1000.0));
    kv(&"step_end_0",
       toInt(anim_ease(ANIM_EASE_STEP_END, 0.0) * 1000.0));
    kv(&"angle_huge", toInt(
        anim_lerp_angle_deg(0.0, 360000000010.0, 0.5)
        * 1000.0));
    kv(&"angle_wrap", toInt(
        anim_lerp_angle_deg(350.0, 10.0, 0.5) * 1000.0));
    kv(&"angle_neg_huge", toInt(
        anim_lerp_angle_deg(0.0 - 360000000350.0, 10.0, 1.0)
        * 1000.0));
    // 3D length/normalize at extreme scales.
    let v = g3_vec(1.0e200, 1.0e200, 0.0);
    let n = g3_vec_normalize(&v);
    kv(&"g3_norm_huge", toInt(n.x * 1000.0));
    let v2 = g3_vec(1.0e-200, 0.0, 0.0);
    let n2 = g3_vec_normalize(&v2);
    kv(&"g3_norm_tiny", toInt(n2.x * 1000.0));
    kv(&"g3_len_345", toInt(
        g3_vec_length(&g3_vec(3.0, 4.0, 0.0)) * 1000.0));
    kv(&"anim_sqrt_inf",
       if anim_sqrt(1.0 / 0.0) > 1.0e308 { 1 } else { 0 });
    // Touch-target floor.
    var s = a11y_settings_default();
    s.text_scale_milli = 500;
    kv(&"touch_half", a11y_min_touch_target_milli(&s));
    s.text_scale_milli = 1000;
    kv(&"touch_1x", a11y_min_touch_target_milli(&s));
    s.text_scale_milli = 2000;
    kv(&"touch_2x", a11y_min_touch_target_milli(&s));
    println("CLOSURE59C DONE");
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "probe59c.yev"
        exe = pathlib.Path(td) / "probe59c"
        src.write_text(probe.replace(
            'import "std/', f'import "{ROOT}/std/'))
        build = subprocess.run(
            [str(YEVC), "build", str(src), "-o", str(exe)],
            capture_output=True, text=True)
        check(build.returncode == 0,
              f"probe build: {build.stdout} {build.stderr}")
        run = subprocess.run([str(exe)], capture_output=True,
                             text=True, timeout=60)
        check(run.returncode == 0, f"probe run: {run.stderr}")
        out = run.stdout
    check("CLOSURE59C DONE" in out, "probe finished")
    got = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            got[k] = v
    expect = {
        "contains_edge": "1",
        "contains_outside": "0",
        "ellipse_side_out1": "255",
        "ellipse_top_out1": "255",
        "ellipse_side_rim": "0",
        "ctx_ellipse_outside": "255",
        # initial, medial, final
        "supp_forms": "2,3,1,",
        "exta_forms": "2,3,1,",
        # initial, final, isolated (reh is right-joining)
        "exta_reh_forms": "2,1,0,",
        "mark_forms": "2,0,1,",
        # closure60-c correction: U+0674 is a non-joining
        # letter (Lo/U), not a transparent mark.
        "hamza_forms": "0,0,0,",
        "bidi_08ca": "5",
        "bidi_08e2": "4",
        "bidi_0674": "2",  # AL, closure60-c correction
        "step_start_0": "1000",
        "steps1_start_0": "1000",
        "step_end_0": "0",
        "angle_huge": "5000",
        "angle_wrap": "0",
        "angle_neg_huge": "10000",
        "g3_norm_huge": "707",
        "g3_norm_tiny": "1000",
        "g3_len_345": "5000",
        "anim_sqrt_inf": "1",
        "touch_half": "44000",
        "touch_1x": "44000",
        "touch_2x": "88000",
    }
    for k, v in expect.items():
        check(got.get(k) == v, f"{k}: got {got.get(k)!r} want {v!r}")
    # Exact-area ink (milli-px), tolerance for AA rounding.
    for k, lo, hi in (
        ("diamond_aa_ink", 3195000, 3205000),
        ("diamond_hard_ink", 3195000, 3205000),
        ("ellipse_outline_ink", 140000, 150000),
        ("ellipse_fill_ink", 1408000, 1420000),
    ):
        val = int(got.get(k, "0"))
        check(lo <= val <= hi, f"{k}: got {val} want {lo}..{hi}")
    # Alpha-128 ellipse stroke rim blends once (~127).
    side = int(got.get("ctx_ellipse_side", "0"))
    check(120 <= side <= 135, f"ctx_ellipse_side {side}")
    print("closure59-c OK",
          {k: got[k] for k in (
              "diamond_aa_ink", "ellipse_outline_ink",
              "supp_forms", "step_start_0", "angle_huge",
              "g3_norm_huge", "touch_half")})


if __name__ == "__main__":
    main()
