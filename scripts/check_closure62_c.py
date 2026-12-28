#!/usr/bin/env python3
"""Closure batch 62, track C (graphics/text/UI) oracle checks.

Host-only: builds a probe with yevc and asserts the exact
numeric/pixel values the batch fixed. No phone proof is
claimed; the app on Ibrahim's phone is the device check.

Defects pinned here (before -> after):
  * Arabic segment split at formless letters: U+0620 /
    U+0750 between two behs broke the shaped segment, so
    each beh drew isolated while measurement shaped
    initial/final; ink ran to x=47 for a 32px measured
    width drawn at x=10 (5px past the box). Ink now ends
    at x=40, inside the measured box.
  * Thick-line cap quantization: the projection parameter
    was per-mille of the segment, so on a 3000px width-3
    line the pixel 2px past the endpoint still read
    t == 1000 (inside) and painted full ink, round and
    butt caps alike. Axial position is now milli-pixels.
  * Triangle AA edge length floored to whole pixels
    inflated signed distances by len/floor(len): the
    pixel at sd 0.224px on a sqrt(20) edge read alpha
    191 instead of the exact-coverage 185.
  * drawCircle under a rotated non-uniform scale drew an
    axis-aligned ellipse from the column lengths:
    scale(2,1)+rotate(45) at r=10 left the major-axis
    pixel empty and inked a pixel outside the true
    ellipse. The general case inverse-maps pixel centres.
  * Bidi mirroring missed relations/brackets: <=, >=,
    fullwidth </>, ceil/floor, CJK white lenticular
    brackets kept their LTR glyph in RTL text, so an
    Arabic inequality read backwards.
  * Transformed bitmap inverse mapping used the inverse
    transform's whole-pixel translation, shifting a
    45-degree-rotated bitmap by 0.43 source pixels: a
    one-texel black column painted two destination
    pixels wide. Mapping is now relative to the exact
    transformed origin (same fix inside drawCircle).
  * Chart geometry truncated: data [2,3] in a 100dp plot
    rendered the first bar 66dp tall where
    mui_chart_bar_height reports 67; line points and pie
    boundaries truncated the same way. All rounded now,
    pie sweeps are differences of rounded cumulative
    boundaries so slices meet and sum to a full turn.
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
    mui = (ROOT / "std/mobile_ui.yev").read_text()
    for sig in (
        "fn gfx_draw_text_direct(canvas: &mut GfxCanvas, x: Int, y: Int,",
        "fn gfx_segment_dist_mille(px: Int, py: Int, x0: Int, y0: Int,",
        "fn gfx_line_cov_mille(x: Int, y: Int, x0: Int, y0: Int,",
        "fn gfx_fill_triangle_aa(canvas: &mut GfxCanvas, x0: Int, y0: Int,",
        "fn drawCircle(ctx: &mut GfxContext, cx: Int, cy: Int,",
        "fn gfx_bidi_mirror(cp: Int) -> Int",
        "fn mui_render_chart(app: &MuiApp, id: Int, canvas: &mut GfxCanvas,",
    ):
        check(sig in gfx or sig in mui, f"signature kept: {sig}")
    check("closure62-c" in gfx and "closure62-c" in mui,
          "marker closure62-c")
    check(YEVC.exists(), f"yevc missing at {YEVC}")

    probe = r'''
import "std/gfx.yev";
import "std/mobile_ui.yev";
fn kv(k: &String, v: Int) -> Unit {
    println(k + "=" + gfx_int_to_string(v));
}
fn ink_maxx(c: &GfxCanvas) -> Int {
    var maxx = 0 - 1; var y = 0;
    while y < c.h {
        var x = 0;
        while x < c.w {
            if gfx_red_of(c.pixels[y * c.w + x]) < 255
                && x > maxx {
                maxx = x;
            }
            x = x + 1;
        }
        y = y + 1;
    }
    return maxx;
}
fn main() -> Int {
    // Formless Arabic letter between behs: measured width
    // and drawn ink must agree, neighbours joined.
    let t1 = "\u{628}\u{620}\u{628}";
    kv(&"ar_measure", gfx_measure_text_milli(&t1, 2000));
    var c = gfx_canvas_new(120, 60, GFX_WHITE);
    kv(&"ar_draw_ret",
       gfx_draw_text_milli(&mut c, 10, 10, &t1, GFX_BLACK, 2000));
    kv(&"ar_ink_maxx", ink_maxx(&c));
    let t2 = "\u{628}\u{750}\u{628}";
    var c2 = gfx_canvas_new(120, 60, GFX_WHITE);
    let _ = gfx_draw_text_milli(&mut c2, 10, 10, &t2,
                                GFX_BLACK, 2000);
    kv(&"ar2_ink_maxx", ink_maxx(&c2));
    // Long thick line: cap ends at the endpoint.
    var lc = gfx_canvas_new(3010, 21, GFX_WHITE);
    gfx_draw_line_thick_aa(&mut lc, 0, 10, 3000, 10,
                           GFX_BLACK, 255, 3);
    kv(&"line_x3001", 255 - gfx_red_of(lc.pixels[10 * 3010 + 3001]));
    kv(&"line_x3002", 255 - gfx_red_of(lc.pixels[10 * 3010 + 3002]));
    var bc = gfx_canvas_new(3010, 21, GFX_WHITE);
    var bp = gfx_path_new();
    gfx_path_move_to(&mut bp, 0, 10);
    gfx_path_line_to(&mut bp, 3000, 10);
    var paint = gfx_paint_stroke(GFX_BLACK, 3);
    gfx_stroke_path_aa(&mut bc, &bp, &paint);
    kv(&"butt_x3000", 255 - gfx_red_of(bc.pixels[10 * 3010 + 3000]));
    kv(&"butt_x3001", 255 - gfx_red_of(bc.pixels[10 * 3010 + 3001]));
    // Triangle AA exact edge distance.
    var tc = gfx_canvas_new(20, 20, GFX_WHITE);
    gfx_fill_triangle_aa(&mut tc, 0, 0, 4, 2, 0, 10,
                         GFX_BLACK, 255);
    kv(&"tri_2_1", 255 - gfx_red_of(tc.pixels[1 * 20 + 2]));
    kv(&"tri_3_1", 255 - gfx_red_of(tc.pixels[1 * 20 + 3]));
    // Rotated non-uniform circle: major axis is diagonal.
    var ctx = gfx_context_new(61, 61, GFX_WHITE);
    ctx.transform = gfx_transform_compose(
        &gfx_transform_rotate(45000),
        &gfx_transform_scale(2000, 1000));
    ctx.transform.tx = 30;
    ctx.transform.ty = 30;
    ctx.paint = gfx_paint_new(GFX_BLACK);
    drawCircle(&mut ctx, 0, 0, 10);
    kv(&"circ_diag13", 255 - gfx_red_of(ctx.canvas.pixels[43 * 61 + 43]));
    kv(&"circ_diag_neg", 255 - gfx_red_of(ctx.canvas.pixels[16 * 61 + 16]));
    kv(&"circ_right19", 255 - gfx_red_of(ctx.canvas.pixels[30 * 61 + 49]));
    kv(&"circ_up19", 255 - gfx_red_of(ctx.canvas.pixels[11 * 61 + 30]));
    // Bidi mirror relations/brackets.
    kv(&"mirror_le", gfx_bidi_mirror(8804));
    kv(&"mirror_ge", gfx_bidi_mirror(8805));
    kv(&"mirror_fw_lt", gfx_bidi_mirror(65308));
    kv(&"mirror_301a", gfx_bidi_mirror(12314));
    kv(&"mirror_ceil", gfx_bidi_mirror(8968));
    println("le_visual=" + gfx_bidi_visual_text(
        &"\u{645} \u{2264} \u{646}"));
    // Rotated bitmap: one-texel column stays one pixel.
    var bmp = gfx_bitmap_new(40, 40, GFX_WHITE, 255);
    var by = 0;
    while by < 40 {
        bmp.canvas.pixels[by * 40 + 20] = GFX_BLACK;
        by = by + 1;
    }
    var bcanvas = gfx_canvas_new(80, 80, GFX_WHITE);
    var tr = gfx_transform_rotate(45000);
    tr.tx = 30;
    tr.ty = 30;
    let _ok = gfx_draw_bitmap_transformed(
        &mut bcanvas, &bmp, &tr, 255, GFX_FILTER_NEAREST);
    kv(&"bmp_black_43_44",
       255 - gfx_red_of(bcanvas.pixels[44 * 80 + 43]));
    kv(&"bmp_black_44_44",
       255 - gfx_red_of(bcanvas.pixels[44 * 80 + 44]));
    kv(&"bmp_black_42_45",
       255 - gfx_red_of(bcanvas.pixels[45 * 80 + 42]));
    kv(&"bmp_black_43_45",
       255 - gfx_red_of(bcanvas.pixels[45 * 80 + 43]));
    // Chart bar rendered height matches the API.
    var app = mui_app_new(200, 200);
    let root = mui_root(&app);
    mui_set_padding(&mut app, root, 0);
    let ch = mui_chart(&mut app, root, &"ch", MUI_CHART_BAR);
    var data: List<Int> = [2, 3];
    mui_chart_set_data(&mut app, ch, &data);
    mui_set_pref_size(&mut app, ch, 100, 116);
    mui_layout(&mut app);
    kv(&"bar_height_api", mui_chart_bar_height(&app, ch, 0, 100));
    var cv = gfx_canvas_new(200, 200, GFX_WHITE);
    mui_render(&mut app, &mut cv);
    let col = mui_chart_color(&app, 0);
    var top = 9999; var bot = 0 - 1; var yy = 0;
    while yy < 200 {
        var xx = 0;
        while xx < 100 {
            if cv.pixels[yy * 200 + xx] == col {
                if yy < top { top = yy; }
                if yy > bot { bot = yy; }
            }
            xx = xx + 1;
        }
        yy = yy + 1;
    }
    kv(&"bar_top_px", top);
    kv(&"bar_rendered_h", bot - top + 1);
    println("CLOSURE62C DONE");
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "probe62c.yev"
        exe = pathlib.Path(td) / "probe62c"
        src.write_text(probe.replace(
            'import "std/', f'import "{ROOT}/std/'))
        build = subprocess.run(
            [str(YEVC), "build", str(src), "-o", str(exe)],
            capture_output=True, text=True)
        check(build.returncode == 0,
              f"probe build: {build.stdout} {build.stderr}")
        run = subprocess.run([str(exe)], capture_output=True,
                             text=True, timeout=120)
        check(run.returncode == 0, f"probe run: {run.stderr}")
        out = run.stdout
    check("CLOSURE62C DONE" in out, "probe finished")
    got = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            got[k] = v
    expect = {
        # Ink inside the measured box (was maxx 47).
        "ar_measure": "32",
        "ar_draw_ret": "32",
        "ar_ink_maxx": "40",
        "ar2_ink_maxx": "40",
        # Round cap: 1px past centre full, 2px past empty
        # (was full at 2px). Butt cap ends at the plane.
        "line_x3001": "255",
        "line_x3002": "0",
        "butt_x3000": "255",
        "butt_x3001": "0",
        # Exact coverage 724/276 per-mille (was 191/64).
        "tri_2_1": "185",
        "tri_3_1": "70",
        # Tilted ellipse: diagonal major axis inked,
        # axis pixels outside it empty (was 0 / 128).
        "circ_diag13": "255",
        "circ_diag_neg": "255",
        "circ_right19": "0",
        "circ_up19": "0",
        "mirror_le": "8805",
        "mirror_ge": "8804",
        "mirror_fw_lt": "65310",
        "mirror_301a": "12315",
        "mirror_ceil": "8969",
        "le_visual": "ن ≥ م",
        # Exact mapping: black only at (44,44) / (43,45).
        "bmp_black_43_44": "0",
        "bmp_black_44_44": "255",
        "bmp_black_42_45": "0",
        "bmp_black_43_45": "255",
        # Rendered bar height equals the API (was 66).
        "bar_height_api": "67",
        "bar_top_px": "41",
        "bar_rendered_h": "67",
    }
    for k, v in expect.items():
        check(got.get(k) == v,
              f"{k}: got {got.get(k)!r} want {v!r}")
    print("closure62-c OK")


if __name__ == "__main__":
    main()
