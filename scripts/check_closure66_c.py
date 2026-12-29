#!/usr/bin/env python3
"""Closure batch 66, track C (graphics/text/UI) oracle checks.

Host-only: builds a probe with yevc and asserts the exact
numeric/pixel values the batch fixed. No phone proof is
claimed; the app on Ibrahim's phone is the device check.

Defects pinned here (before -> after):
  * Text coverage: cov = sum/4 truncated, then the
    stem-darkening term truncated again, so 1/4, 1/2, 3/4
    coverage read alpha 86/158/214 against the exact
    88/159/215 (partial reds on white 169/97/41 ->
    167/96/40). Every partial text pixel was too light.
  * gfx_draw_line_aa truncated cover_hi and gave cover_lo
    the remainder: at frac 500 the two half-covered
    pixels read red 127/128, both are exactly half
    covered and round to alpha 128 (red 127/127).
  * Canvas fill_gradient_v/h (and dithered twins) rounded
    row/(h-1) to per-mille before deriving channels: a
    7-row black-to-white gradient read 212 at row 5
    against the exact 212.5 -> 213.
  * drawCircle odd stroke width: ring centre rx - t/2
    truncated, shifting the ring half a pixel outward.
    r=10 t=3 read full ink at the rim pixel and none at
    the inner edge; both are exactly half covered
    (red 127). The clipped path was already exact.
  * blit_scaled corner-sampled: a 3-texel strip drawn
    1px wide picked texel 0 instead of its centre, and
    0/1 instead of 0/2 drawn 2px wide.
  * gfx_blit_scaled_smooth truncated each texel weight
    product (box/bilinear /1000, mixed /1000000): a
    13x11 -> 9x7 downscale read 201 at pixel 21 against
    the exact area average 202.
  * Bidi mirroring missed distinct-glyph pairs (Tibetan,
    Ogham, quill square brackets, white tortoise-shell,
    not-subset/normal-subgroup families, editorial
    brackets, ...): they kept their LTR glyph in RTL
    text. Self-mirroring glyphs (arrows) stay put.
  * SE-Asian combining/spacing marks (Balinese, Limbu,
    Buginese, Sundanese, Lepcha, Vedic, Syloti,
    Saurashtra, Kayah, Rejang, Javanese, Cham, Tai Viet,
    Meetei, Philippine scripts) and astral Glagolitic /
    Greek-musical / Bassa Vah / Toto marks split from
    their base, read as bidi neutrals and charged a '?'
    advance. Khmer coeng and kin were not viramas, so a
    conjunct cluster split before the subscript.
  * MUI image/canvas aspect heights truncated: 161dp
    wide read 120dp (4:3, exact 120.75 -> 121) and 90dp
    (16:9, exact 90.56 -> 91).
  * A clickable icon (the app-bar back-button pattern)
    measured 24x24dp, half the 48dp touch token, and
    exported as an image role; it now measures 48x48
    with the glyph centred at its own size and exports
    as a button. A plain icon still measures 24.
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
        "fn gfx_draw_line_aa(canvas: &mut GfxCanvas, x0: Int,",
        "fn gfx_bidi_mirror(cp: Int) -> Int",
        "fn gfx_is_combining_mark(cp: Int) -> Bool",
        "fn gfx_is_spacing_mark(cp: Int) -> Bool",
        "fn gfx_is_virama(cp: Int) -> Bool",
        "fn gfx_blit_scaled_smooth(canvas: &mut GfxCanvas,",
        "fn gfx_lerp_color_frac(c1: Int, c2: Int, num: Int,",
    ):
        check(sig in gfx, f"signature kept: {sig}")
    check("fn mui_measure(app: &MuiApp, id: Int, avail_w: Int,"
          in mui, "mui signature kept")
    check("closure66-c" in gfx and "closure66-c" in mui,
          "marker closure66-c")
    check(len(list((ROOT / "std").glob("*.yev"))) == 162,
          "162 std units (44 added after closure69)")
    check(YEVC.exists(), f"yevc missing at {YEVC}")

    probe = r'''
import "std/gfx.yev";
import "std/mobile_ui.yev";
fn kv(k: &String, v: Int) -> Unit {
    println(k + "=" + gfx_int_to_string(v));
}
fn main() -> Int {
    // Text partial-coverage reds on white: exact alphas
    // 88/159/215 -> reds 167/96/40 (was 169/97/41).
    var c = gfx_canvas_new(200, 60, GFX_WHITE);
    let _w = gfx_draw_text_milli(&mut c, 10, 10, &"Ag",
                                 GFX_BLACK, 2000);
    var seen: List<Int> = [];
    var i = 0;
    while i < c.pixels.len() {
        let r = gfx_red_of(c.pixels[i]);
        if r > 0 && r < 255 {
            var found = false;
            var j = 0;
            while j < seen.len() {
                if seen[j] == r { found = true; }
                j = j + 1;
            }
            if !found { seen.push(r); }
        }
        i = i + 1;
    }
    // Membership flags (order is scan order, not sorted).
    var has40 = 0; var has96 = 0; var has167 = 0;
    var has41 = 0; var has97 = 0; var has169 = 0;
    i = 0;
    while i < seen.len() {
        if seen[i] == 40 { has40 = 1; }
        if seen[i] == 96 { has96 = 1; }
        if seen[i] == 167 { has167 = 1; }
        if seen[i] == 41 { has41 = 1; }
        if seen[i] == 97 { has97 = 1; }
        if seen[i] == 169 { has169 = 1; }
        i = i + 1;
    }
    kv(&"text_red_40", has40);
    kv(&"text_red_96", has96);
    kv(&"text_red_167", has167);
    kv(&"text_red_41", has41);
    kv(&"text_red_97", has97);
    kv(&"text_red_169", has169);
    // Line AA at frac 500: both pixels half covered.
    var lc = gfx_canvas_new(10, 10, GFX_WHITE);
    gfx_draw_line_aa(&mut lc, 0, 0, 2, 1, GFX_BLACK);
    kv(&"line_1_0", gfx_red_of(lc.pixels[1]));
    kv(&"line_1_1", gfx_red_of(lc.pixels[11]));
    // Gradients: row/col 5 of 7, exact 212.5 -> 213.
    var gc = gfx_canvas_new(4, 7, GFX_WHITE);
    gc.fill_gradient_v(0, 0, 4, 7, GFX_BLACK, GFX_WHITE);
    kv(&"gradv_row5", gfx_red_of(gc.pixels[20]));
    kv(&"gradv_row0", gfx_red_of(gc.pixels[0]));
    kv(&"gradv_row6", gfx_red_of(gc.pixels[24]));
    var gc2 = gfx_canvas_new(7, 4, GFX_WHITE);
    gc2.fill_gradient_h(0, 0, 7, 4, GFX_BLACK, GFX_WHITE);
    kv(&"gradh_col5", gfx_red_of(gc2.pixels[5]));
    // Dithered twin: endpoints exact, row 5 averages the
    // exact 212.5 over the Bayer cell (sum 1487 / 7).
    var dc = gfx_canvas_new(7, 7, GFX_WHITE);
    dc.fill_gradient_v_dithered(0, 0, 7, 7, GFX_BLACK,
                                GFX_WHITE);
    kv(&"dith_row0", gfx_red_of(dc.pixels[0]));
    kv(&"dith_row6", gfx_red_of(dc.pixels[42]));
    var sum5 = 0;
    i = 0;
    while i < 7 {
        sum5 = sum5 + gfx_red_of(dc.pixels[35 + i]);
        i = i + 1;
    }
    kv(&"dith_row5_sum", sum5);
    // drawCircle r=10 t=3: rim and inner edge half
    // covered (red 127), outside untouched.
    var ctx = gfx_context_new(60, 60, GFX_WHITE);
    ctx.paint = gfx_paint_stroke(GFX_BLACK, 3);
    drawCircle(&mut ctx, 30, 30, 10);
    kv(&"circle_rim", gfx_red_of(ctx.canvas.pixels[1840]));
    kv(&"circle_inner", gfx_red_of(ctx.canvas.pixels[1837]));
    kv(&"circle_out", gfx_red_of(ctx.canvas.pixels[1841]));
    var ctx2 = gfx_context_new(60, 60, GFX_WHITE);
    ctx2.paint = gfx_paint_stroke(GFX_BLACK, 3);
    ctx2.paint.style = GFX_PAINT_FILL_STROKE;
    drawCircle(&mut ctx2, 30, 30, 10);
    kv(&"circle_fs_rim", gfx_red_of(ctx2.canvas.pixels[1840]));
    // blit_scaled centre sampling.
    var src = gfx_canvas_new(3, 1, GFX_BLACK);
    src.pixels[1] = GFX_WHITE;
    src.pixels[2] = GFX_RED;
    var dst = gfx_canvas_new(1, 1, GFX_BLUE);
    dst.blit_scaled(&src, 0, 0, 1, 1, 0 - 1);
    kv(&"blit_3to1", dst.pixels[0]);
    var dst2 = gfx_canvas_new(2, 1, GFX_BLUE);
    dst2.blit_scaled(&src, 0, 0, 2, 1, 0 - 1);
    kv(&"blit_3to2_0", dst2.pixels[0]);
    kv(&"blit_3to2_1", dst2.pixels[1]);
    // Smooth blit full weight products: 13x11 -> 9x7,
    // src[i] white iff (i+6)%7<3; pixel 21 exact 202
    // (truncated weights read 201).
    var s13 = gfx_canvas_new(13, 11, GFX_BLACK);
    i = 0;
    while i < 143 {
        if (i + 6) % 7 < 3 { s13.pixels[i] = GFX_WHITE; }
        i = i + 1;
    }
    var d9 = gfx_canvas_new(9, 7, GFX_BLUE);
    gfx_blit_scaled_smooth(&mut d9, &s13, 0, 0, 9, 7, 0 - 1);
    kv(&"smooth_13to9_px21", gfx_red_of(d9.pixels[21]));
    // Sanity: 3x3 centre-white -> 2x2 stays 28.
    var s3 = gfx_canvas_new(3, 3, GFX_BLACK);
    s3.pixels[4] = GFX_WHITE;
    var d2 = gfx_canvas_new(2, 2, GFX_BLUE);
    gfx_blit_scaled_smooth(&mut d2, &s3, 0, 0, 2, 2, 0 - 1);
    kv(&"smooth_3to2_00", gfx_red_of(d2.pixels[0]));
    kv(&"smooth_3to2_11", gfx_red_of(d2.pixels[3]));
    // Bidi mirroring distinct-glyph pairs; arrow is
    // self-mirroring and stays.
    kv(&"mirror_8261", gfx_bidi_mirror(8261));
    kv(&"mirror_8262", gfx_bidi_mirror(8262));
    kv(&"mirror_8836", gfx_bidi_mirror(8836));
    kv(&"mirror_12312", gfx_bidi_mirror(12312));
    kv(&"mirror_3898", gfx_bidi_mirror(3898));
    kv(&"mirror_5787", gfx_bidi_mirror(5787));
    kv(&"mirror_11861", gfx_bidi_mirror(11861));
    kv(&"mirror_arrow", gfx_bidi_mirror(8592));
    kv(&"mirror_paren", gfx_bidi_mirror(40));
    // SE-Asian / astral marks join their cluster, class
    // NSM (5), zero advance; Khmer coeng pulls the
    // subscript consonant in.
    kv(&"cluster_balinese",
       gfx_text_cluster_end(&[6917, 6966], 0));
    kv(&"bidi_balinese_mark", gfx_bidi_class(6966));
    kv(&"advance_balinese_mark",
       gfx_text_cp_advance_milli(6966, 1000));
    kv(&"cluster_glagolitic",
       gfx_text_cluster_end(&[97, 122880], 0));
    kv(&"bidi_glagolitic_mark", gfx_bidi_class(122880));
    kv(&"cluster_khmer_coeng",
       gfx_text_cluster_end(&[6035, 6098, 6035], 0));
    // Arabic shaping sanity: beh+alef still shapes.
    let shaped = gfx_arabic_shape_cps(&[1576, 1604, 1575]);
    kv(&"shape_len", shaped.len());
    // MUI aspect rounding at 161dp wide.
    var app = mui_app_new(360, 640);
    let root = mui_root(&app);
    let img = mui_image(&mut app, root, &"x", 0, 0);
    kv(&"img_161_h", mui_measure(&app, img, 161, 640).1);
    let can = mui_add(&mut app, root, MUI_CANVAS_NODE, &"");
    kv(&"canvas_161_h", mui_measure(&app, can, 161, 640).1);
    // Clickable icon touch floor + button role; plain
    // icon unchanged.
    let icon = mui_icon(&mut app, root, MUI_ICON_BACK,
                        &"Back");
    mui_set_clickable(&mut app, icon, true);
    let m = mui_measure(&app, icon, 360, 640);
    kv(&"icon_click_w", m.0);
    kv(&"icon_click_h", m.1);
    kv(&"icon_role", mui_role_of(&app, icon));
    let plain = mui_icon(&mut app, root, MUI_ICON_STAR,
                         &"Star");
    kv(&"icon_plain_w", mui_measure(&app, plain, 360, 640).0);
    kv(&"icon_plain_role", mui_role_of(&app, plain));
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "probe.yev"
        out = pathlib.Path(td) / "probe"
        # Probe imports are repo-relative; build from ROOT.
        src.write_text(probe.replace(
            'import "std/', f'import "{ROOT}/std/'))
        build = subprocess.run(
            [str(YEVC), "build", str(src), "-o", str(out)],
            capture_output=True, text=True)
        check(build.returncode == 0,
              f"probe build: {build.stdout} {build.stderr}")
        run = subprocess.run([str(out)], check=True,
                             capture_output=True, text=True)
    got = {}
    for line in run.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            got[k.strip()] = v.strip()
    expect = {
        "text_red_40": "1",
        "text_red_96": "1",
        "text_red_167": "1",
        "text_red_41": "0",
        "text_red_97": "0",
        "text_red_169": "0",
        "line_1_0": "127",
        "line_1_1": "127",
        "gradv_row5": "213",
        "gradv_row0": "0",
        "gradv_row6": "255",
        "gradh_col5": "213",
        "dith_row0": "0",
        "dith_row6": "255",
        "dith_row5_sum": "1487",
        "circle_rim": "127",
        "circle_inner": "127",
        "circle_out": "255",
        "circle_fs_rim": "127",
        "blit_3to1": "16777215",
        "blit_3to2_0": "0",
        "blit_3to2_1": "16711680",
        "smooth_13to9_px21": "202",
        "smooth_3to2_00": "28",
        "smooth_3to2_11": "28",
        "mirror_8261": "8262",
        "mirror_8262": "8261",
        "mirror_8836": "8837",
        "mirror_12312": "12313",
        "mirror_3898": "3899",
        "mirror_5787": "5788",
        "mirror_11861": "11862",
        "mirror_arrow": "8592",
        "mirror_paren": "41",
        "cluster_balinese": "2",
        "bidi_balinese_mark": "5",
        "advance_balinese_mark": "0",
        "cluster_glagolitic": "2",
        "bidi_glagolitic_mark": "5",
        "cluster_khmer_coeng": "3",
        "shape_len": "2",
        "img_161_h": "121",
        "canvas_161_h": "91",
        "icon_click_w": "48",
        "icon_click_h": "48",
        "icon_role": "2",
        "icon_plain_w": "24",
        "icon_plain_role": "5",
    }
    for k, v in expect.items():
        check(got.get(k) == v,
              f"{k}: got {got.get(k)!r} want {v!r}")
    print("closure66-c OK")


if __name__ == "__main__":
    main()
