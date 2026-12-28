#!/usr/bin/env python3
"""Closure55-c: colors/graphics/text/UI quality, continuing
batch54-c. Every fix was measured before/after with a probe
built by a fresh yevc from this worktree (host only, no
phone proof):

MUI (std/mobile_ui.yev)
1. Flex arrange ignored flex_basis/min/max: two flex
   children in 200dp arranged 100/100 with basis 50
   (CSS 125/75), max_h 60 (60/140) or min_h 150 (150/50).
   mui_flex_main_sizes resolves basis + grow with the CSS
   freeze/redistribute loop in column and row.
2. Grid content_h counted one trailing gap and only top
   padding (66 vs measured 68 at padding 10/gap 8);
   measure/arrange row heights now use the arranged
   remainder-column widths.
3. Fixed heights clipped dynamic type: badge 20 and
   tooltip 28 against a 36dp caption line at font scale
   2.0, status bar 24, app bar 56 against a 66dp title
   line. Heights grow with the line, exact at scale 1.0.
4. Aspect ran before min/max width and overwrote pref_h:
   min_w 100 on a 2:1 node measured 100x16, now 100x50.

GFX (std/gfx.yev)
5. Gradient brush/shader ignored their alpha (128 sampled
   255); degenerate ellipse (rx or ry 0) painted opaque
   at alpha 128 (centre 0, now the 127 blend).
6. Mixed-scale blit (down x, up y) point-sampled the
   down axis: 8x1 strip drawn 2x4 read 0/255 instead of
   area averages 64/255. Per-axis resample weights.
7. Indic/SE-Asian decimal digits were strong L, not EN;
   fullwidth/per-mille terminators and separators were
   neutral; CJK/fullwidth/math/ornamental bracket pairs
   did not mirror in RTL text.
8. Clusters split prepend+base (U+0600), virama+ZWJ+
   consonant, and left a trailing ZWJ behind.

UI (std/ui.yev)
9. hbox/vbox/grid consumed slots for hidden widgets;
   switch/radio labels painted past the widget box
   (ink to x=166 for an 80px switch, now <= 79).
"""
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
mui = (ROOT / "std" / "mobile_ui.yev").read_text()
ui = (ROOT / "std" / "ui.yev").read_text()
for name in ("mui_flex_main_sizes", "gfx_is_prepend"):
    check(f"new API {name}", name in gfx + mui + ui)
for sig in ("fn mui_arrange_column(app: &mut MuiApp, id: Int, x: Int, y: Int,",
            "fn mui_arrange_row(app: &mut MuiApp, id: Int, x: Int, y: Int,",
            "fn mui_measure(app: &MuiApp, id: Int, avail_w: Int,",
            "fn gfx_brush_sample(b: &GfxBrush, x: Int, y: Int) -> (Int, Int)",
            "fn gfx_shader_sample(s: &GfxShader, x: Int, y: Int) -> (Int, Int)",
            "fn gfx_fill_ellipse_aa(canvas: &mut GfxCanvas, cx: Int, cy: Int,",
            "fn gfx_blit_scaled_smooth(canvas: &mut GfxCanvas, src: &GfxCanvas,",
            "fn gfx_bidi_class(cp: Int) -> Int",
            "fn gfx_bidi_mirror(cp: Int) -> Int",
            "fn gfx_text_cluster_end(cps: &List<Int>, start: Int) -> Int",
            "fn ui_layout_hbox(app: &mut UiApp, ids: &List<Int>, x: Int, y: Int,",
            "fn ui_layout_grid(app: &mut UiApp, ids: &List<Int>, x: Int, y: Int,",
            "fn ui_render_extra(app: &UiApp, canvas: &mut GfxCanvas) -> Unit"):
    check(f"old signature kept: {sig[:44]}", sig in gfx + mui + ui)

PROBE = r'''
import "MUI_PATH";
import "UI_PATH";
import "TPL_PATH";
fn kv(k: &String, v: Int) -> Unit { println(k + "=" + gfx_int_to_string(v)); }
fn ks(k: &String, v: &String) -> Unit { println(k + "=" + v); }
fn ink(c: &GfxCanvas, bg: Int) -> Int {
    var n = 0; var i = 0;
    while i < c.pixels.len() { if c.pixels[i] != bg { n = n + 1; } i = i + 1; }
    return n;
}
fn main() -> Int {
    // MUI flex basis/min/max in column 200 tall
    var app = mui_app_new(200, 200);
    let root = mui_root(&app);
    mui_set_padding(&mut app, root, 0); mui_set_gap(&mut app, root, 0);
    let a = mui_text(&mut app, root, &"a");
    let b = mui_text(&mut app, root, &"b");
    mui_set_flex(&mut app, a, 1); mui_set_flex_basis(&mut app, a, 50);
    mui_set_flex(&mut app, b, 1);
    mui_layout(&mut app);
    kv(&"flex_basis_a_h", mui_get_h(&app, a));
    kv(&"flex_basis_b_h", mui_get_h(&app, b));
    // max clamp: a max 60, b should take 140
    var app2 = mui_app_new(200, 200);
    let root2 = mui_root(&app2);
    mui_set_padding(&mut app2, root2, 0); mui_set_gap(&mut app2, root2, 0);
    let a2 = mui_text(&mut app2, root2, &"a");
    let b2 = mui_text(&mut app2, root2, &"b");
    mui_set_flex(&mut app2, a2, 1); mui_set_max_size(&mut app2, a2, 0, 60);
    mui_set_flex(&mut app2, b2, 1);
    mui_layout(&mut app2);
    kv(&"flex_max_a_h", mui_get_h(&app2, a2));
    kv(&"flex_max_b_h", mui_get_h(&app2, b2));
    // min clamp: a min 150
    var app3 = mui_app_new(200, 200);
    let root3 = mui_root(&app3);
    mui_set_padding(&mut app3, root3, 0); mui_set_gap(&mut app3, root3, 0);
    let a3 = mui_text(&mut app3, root3, &"a");
    let b3 = mui_text(&mut app3, root3, &"b");
    mui_set_flex(&mut app3, a3, 1); mui_set_min_size(&mut app3, a3, 0, 150);
    mui_set_flex(&mut app3, b3, 1);
    mui_layout(&mut app3);
    kv(&"flex_min_a_h", mui_get_h(&app3, a3));
    kv(&"flex_min_b_h", mui_get_h(&app3, b3));
    // row basis
    var app4 = mui_app_new(200, 100);
    let root4 = mui_root(&app4);
    mui_set_padding(&mut app4, root4, 0); mui_set_gap(&mut app4, root4, 0);
    let row = mui_row(&mut app4, root4);
    mui_set_padding(&mut app4, row, 0); mui_set_gap(&mut app4, row, 0);
    mui_set_flex(&mut app4, row, 1);
    let a4 = mui_text(&mut app4, row, &"a");
    let b4 = mui_text(&mut app4, row, &"b");
    mui_set_flex(&mut app4, a4, 1); mui_set_flex_basis(&mut app4, a4, 50);
    mui_set_flex(&mut app4, b4, 1);
    mui_layout(&mut app4);
    kv(&"flex_row_basis_a_w", mui_get_w(&app4, a4));
    kv(&"flex_row_basis_b_w", mui_get_w(&app4, b4));
    // grid content_h vs measure: padding 10 gap 8, 2 cols, 3 children h=20
    var app5 = mui_app_new(200, 200);
    let root5 = mui_root(&app5);
    mui_set_padding(&mut app5, root5, 0); mui_set_gap(&mut app5, root5, 0);
    let grid = mui_grid(&mut app5, root5, 2);
    mui_set_padding(&mut app5, grid, 10); mui_set_gap(&mut app5, grid, 8);
    var gi = 0;
    while gi < 3 {
        let t = mui_text(&mut app5, grid, &"x");
        mui_set_pref_size(&mut app5, t, 50, 20);
        gi = gi + 1;
    }
    let gm = mui_measure(&app5, grid, 200, 0);
    kv(&"grid_measure_h", gm.1);
    mui_layout(&mut app5);
    kv(&"grid_content_h", mui_content_h(&app5, grid));
    kv(&"grid_h", mui_get_h(&app5, grid));
    // badge/tooltip/tab at font scale 2000
    var app6 = mui_app_new(360, 640);
    mui_set_font_scale_milli(&mut app6, 2000);
    let root6 = mui_root(&app6);
    let badge = mui_badge(&mut app6, root6, 9, &"n");
    let bm = mui_measure(&app6, badge, 0, 0);
    kv(&"badge_h_fs2", bm.1);
    kv(&"caption_line_h_fs2", mui_line_height(&app6, MUI_TEXT_CAPTION));
    let tip = mui_tooltip(&mut app6, root6, &"hello"); mui_set_visible(&mut app6, tip, true);
    let tm = mui_measure(&app6, tip, 0, 0);
    kv(&"tooltip_h_fs2", tm.1);
    kv(&"tooltip_w_fs2", tm.0);
    // aspect + min_w: image pref? text aspect 2000 (2:1) min_w 100 measured w?
    var app7 = mui_app_new(360, 640);
    let root7 = mui_root(&app7);
    let at7 = mui_text(&mut app7, root7, &"hello");
    mui_set_aspect_ratio(&mut app7, at7, 2000);
    mui_set_min_size(&mut app7, at7, 100, 0);
    let am = mui_measure(&app7, at7, 0, 0);
    kv(&"aspect_min_w", am.0);
    kv(&"aspect_min_h", am.1);
    let bar = mui_add(&mut app6, root6, MUI_APP_BAR, &"Title");
    kv(&"appbar_h_fs2", mui_measure(&app6, bar, 360, 0).1);
    let sbar = mui_add(&mut app6, root6, MUI_STATUS_BAR, &"9:41");
    kv(&"statusbar_h_fs2", mui_measure(&app6, sbar, 360, 0).1);
    // GFX brush/shader gradient alpha
    var grad = gfx_gradient_linear(0, 0, 100, 0);
    gfx_gradient_add_stop(&mut grad, 0, gfx_rgb(0,0,0), 255);
    gfx_gradient_add_stop(&mut grad, 1000, gfx_rgb(0,0,0), 255);
    var brush = gfx_brush_gradient(grad);
    brush.alpha = 128;
    let bs = gfx_brush_sample_pixel(&brush, 50, 0);
    kv(&"brush_grad_alpha", bs.1);
    var shader = createShader(GFX_SHADER_LINEAR, gfx_rgb(0,0,0), gfx_rgb(255,255,255), 10);
    shader.alpha = 128;
    let ss = gfx_shader_sample_pixel(&shader, 50, 0);
    kv(&"shader_grad_alpha", ss.1);
    // ellipse degenerate alpha
    var c1 = gfx_canvas_new(20, 40, gfx_rgb(255,255,255));
    gfx_fill_ellipse_aa(&mut c1, 10, 20, 0, 10, gfx_rgb(0,0,0), 128);
    kv(&"ellipse_degen_px", c1.pixels[20 * 20 + 10]);
    kv(&"ellipse_degen_ink", ink(&c1, gfx_rgb(255,255,255)));
    var c1b = gfx_canvas_new(20, 40, gfx_rgb(255,255,255));
    gfx_draw_ellipse_aa(&mut c1b, 10, 20, 10, 0, gfx_rgb(0,0,0), 128);
    kv(&"ellipse_outline_degen_px", c1b.pixels[20 * 20 + 10]);
    // blit mixed scale: 8x1 checker down x to 2, up y to 4
    var src = gfx_canvas_new(8, 1, gfx_rgb(0,0,0));
    var si = 3;
    while si < 8 { src.pixels[si] = gfx_rgb(255,255,255); si = si + 1; }
    var c2 = gfx_canvas_new(2, 4, gfx_rgb(255,0,0));
    gfx_blit_scaled_smooth(&mut c2, &src, 0, 0, 2, 4, 0 - 1);
    kv(&"blit_mixed_px00", c2.pixels[0]);
    kv(&"blit_mixed_px10", c2.pixels[1]);
    // bidi classes: Devanagari digit U+0966=2406, Thai digit 3664, Bengali 2534
    kv(&"bidi_dev_digit", gfx_bidi_class(2406));
    kv(&"bidi_thai_digit", gfx_bidi_class(3664));
    kv(&"bidi_bengali_digit", gfx_bidi_class(2534));
    kv(&"bidi_en_const", GFX_BD_EN);
    kv(&"mirror_27e8", gfx_bidi_mirror(10216));
    kv(&"mirror_300a", gfx_bidi_mirror(12298));
    kv(&"mirror_ff08", gfx_bidi_mirror(65288));
    // cluster trailing ZWJ, prepend U+0600
    kv(&"cluster_trailing_zwj", gfx_text_cluster_end(&[97, 8205], 0));
    kv(&"cluster_prepend", gfx_text_cluster_end(&[1536, 97], 0));
    kv(&"cluster_virama_zwj", gfx_text_cluster_end(&[2325, 2381, 8205, 2325], 0));
    // UI hidden in hbox/grid
    var ui = ui_app_new(400, 200);
    let u1 = ui_add_button(&mut ui, 0, 0, 50, 20, &"a");
    let u2 = ui_add_button(&mut ui, 0, 0, 50, 20, &"b");
    let u3 = ui_add_button(&mut ui, 0, 0, 50, 20, &"c");
    ui_set_visible(&mut ui, u2, false);
    ui_layout_hbox(&mut ui, &[u1, u2, u3], 0, 0, 10);
    kv(&"ui_hbox_hidden_u3_x", ui_get_x(&ui, u3));
    ui_layout_grid(&mut ui, &[u1, u2, u3], 0, 0, 2, 50, 20, 10);
    kv(&"ui_grid_hidden_u3_x", ui_get_x(&ui, u3));
    kv(&"ui_grid_hidden_u3_y", ui_get_y(&ui, u3));
    // switch label overflow ink beyond widget w=80
    var ui2 = ui_app_new(400, 100);
    let sw = ui_add_switch(&mut ui2, 0, 0, 80, 24, &"a very long switch label here", false);
    var c3 = gfx_canvas_new(400, 100, gfx_rgb(255,255,255));
    ui_render_extra(&ui2, &mut c3);
    var maxx = 0 - 1; var pi = 0;
    while pi < c3.pixels.len() {
        if c3.pixels[pi] != gfx_rgb(255,255,255) { let x = pi % 400; if x > maxx { maxx = x; } }
        pi = pi + 1;
    }
    kv(&"ui_switch_label_maxx", maxx);
    // template -inf / inf
    var ctx = tpl_map();
    tpl_map_put(&mut ctx, &"x", tpl_float(0.0 - 1.0 / 0.0));
    match tpl_render(&"{{ x }}", &ctx) {
        Ok(s) => { ks(&"tpl_neg_inf", &s); },
        Err(e) => { ks(&"tpl_neg_inf", &e); }
    };
    var ctx2 = tpl_map();
    tpl_map_put(&mut ctx2, &"x", tpl_float(1.0 / 0.0));
    match tpl_render(&"{{ x }}", &ctx2) {
        Ok(s) => { ks(&"tpl_pos_inf", &s); },
        Err(e) => { ks(&"tpl_pos_inf", &e); }
    };
    println("PROBE55C DONE");
    return 0;
}

'''
EXPECT = {
    "flex_basis_a_h": 125, "flex_basis_b_h": 75,
    "flex_max_a_h": 60, "flex_max_b_h": 140,
    "flex_min_a_h": 150, "flex_min_b_h": 50,
    "flex_row_basis_a_w": 125, "flex_row_basis_b_w": 75,
    "grid_measure_h": 68, "grid_content_h": 68, "grid_h": 68,
    "badge_h_fs2": 38, "caption_line_h_fs2": 36,
    "tooltip_h_fs2": 46, "aspect_min_w": 100,
    "aspect_min_h": 50, "appbar_h_fs2": 82,
    "statusbar_h_fs2": 42,
    "brush_grad_alpha": 128, "shader_grad_alpha": 128,
    "ellipse_degen_px": 8355711,
    "ellipse_outline_degen_px": 8355711,
    "blit_mixed_px00": 4210752, "blit_mixed_px10": 16777215,
    "bidi_dev_digit": 3, "bidi_thai_digit": 3,
    "bidi_bengali_digit": 3, "mirror_27e8": 10217,
    "mirror_300a": 12299, "mirror_ff08": 65289,
    "cluster_trailing_zwj": 2, "cluster_prepend": 2,
    "cluster_virama_zwj": 4,
    "ui_hbox_hidden_u3_x": 60, "ui_grid_hidden_u3_x": 60,
    "ui_grid_hidden_u3_y": 0,
}
RANGES = {"ui_switch_label_maxx": (0, 79)}


def find_yevc():
    env = os.environ.get("YEVC")
    cands = [env] if env else []
    cands += [ROOT / "target" / "release" / "yevc",
              ROOT.parent / "yev" / "target" / "release" / "yevc",
              ROOT / "target" / "debug" / "yevc"]
    for cand in cands:
        if cand and pathlib.Path(cand).exists():
            return str(cand)
    return None


yevc = find_yevc()
if yevc:
    with tempfile.TemporaryDirectory() as td:
        probe = pathlib.Path(td) / "probe55c.yev"
        probe.write_text(PROBE.replace(
            "MUI_PATH", str(ROOT / "std" / "mobile_ui.yev")).replace(
            "UI_PATH", str(ROOT / "std" / "ui.yev")).replace(
            "TPL_PATH", str(ROOT / "std" / "template.yev")))
        exe = pathlib.Path(td) / "probe55c"
        r = subprocess.run([yevc, "build", str(probe), "-o",
                            str(exe)], capture_output=True,
                           text=True)
        check("probe builds", r.returncode == 0)
        if r.returncode != 0:
            print(r.stdout, r.stderr)
        if r.returncode == 0:
            out = subprocess.run([str(exe)], capture_output=True,
                                 text=True).stdout
            got = {}
            for line in out.splitlines():
                if "=" in line:
                    k, v = line.rsplit("=", 1)
                    try:
                        got.setdefault(k.strip(),
                                       []).append(int(v))
                    except ValueError:
                        pass
            check("probe done", "PROBE55C DONE" in out)
            check("tpl -inf renders -inf",
                  "tpl_neg_inf=-inf" in out)
            for k, want in EXPECT.items():
                check(f"{k} == {want}",
                      got.get(k, [None])[0] == want)
            for k, (lo, hi) in RANGES.items():
                v = got.get(k, [None])[0]
                check(f"{k} in [{lo},{hi}] (got {v})",
                      v is not None and lo <= v <= hi)
else:
    print("skip - yevc not built")

print(f"closure55-c checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
