#!/usr/bin/env python3
"""Closure batch 58, track C (graphics/text/UI) oracle checks.

Host-only: builds a probe with yevc and asserts the exact
numeric/pixel values the batch fixed. No phone proof is
claimed; the app on Ibrahim's phone is the device check.

Defects pinned here (before -> after):
  * FILL_STROKE double-blended its border: alpha-128 rect /
    circle / path read 63 at the edge against 127 inside;
    a stroke thicker than the diameter double-blended the
    whole disc. Union coverage now blends once.
  * triangle AA sampled signed distance at the pixel corner,
    shifting it half a pixel: the fully-inside corner pixel
    read 127 instead of opaque; ink 801.2 -> 800.1 (exact
    area 800).
  * Unicode break spaces (em space etc.) were not break
    opportunities: gfx/ui wrap hard-split "hello<em>world"
    mid-word, mui_words glued the words, editor word-jump
    crossed the space. NBSP stays no-break.
  * wheel fallback scrolled the focused list behind an open
    modal dialog.
  * chart max/min clamped through zero (all-negative chart
    reported max 0, also to screen readers), sum dropped
    negatives, negative palette index fell through to the
    last colour.
  * a11y reading order chained rows pairwise (centres
    0/9/18, tol 10 read A,C,B instead of A,B,C); a label of
    one NBSP/em-space/ZWSP was not blank; the >80 label
    limit counted UTF-8 bytes, flagging Arabic at 41 chars.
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
    ui = (ROOT / "std/ui.yev").read_text()
    a11y = (ROOT / "std/accessibility.yev").read_text()
    # Public signatures preserved (additions only).
    for sig in (
        "fn gfx_fill_triangle_aa(canvas: &mut GfxCanvas, x0: Int, y0: Int,",
        "fn gfx_wrap_text_milli(text: &String, max_w: Int,",
        "fn mui_chart_max(app: &MuiApp, id: Int) -> Int",
        "fn mui_wheel(app: &mut MuiApp, x: Int, y: Int, delta_dp: Int) -> Int",
        "fn a11y_reading_order(tree: &A11yTree, rtl: Bool,",
    ):
        check(sig in gfx or sig in mui or sig in a11y,
              f"signature kept: {sig}")
    for marker in ("gfx_is_break_space", "closure58-c"):
        check(marker in gfx, f"gfx marker {marker}")
    check("gfx_is_break_space" in ui, "ui uses break spaces")
    check(YEVC.exists(), f"yevc missing at {YEVC}")

    probe = r'''
import "std/mobile_ui.yev";
import "std/ui.yev";
import "std/accessibility.yev";
fn kv(k: &String, v: Int) -> Unit {
    println(k + "=" + gfx_int_to_string(v));
}
fn kvs(k: &String, v: &String) -> Unit { println(k + "=" + v); }
fn join(xs: &List<Int>) -> String {
    var o = ""; var i = 0;
    while i < xs.len() {
        o = o + gfx_int_to_string(xs[i]) + ","; i = i + 1;
    }
    return o;
}
fn ink(canvas: &GfxCanvas) -> Int {
    var total = 0; var i = 0;
    while i < canvas.pixels.len() {
        total = total + (255 - gfx_red_of(canvas.pixels[i]));
        i = i + 1;
    }
    return total;
}
fn main() -> Int {
    // FILL_STROKE union: rect / circle / path at alpha 128.
    var ctx = gfx_context_new(60, 60, GFX_WHITE);
    ctx.paint = gfx_paint_new(GFX_BLACK);
    ctx.paint.alpha = 128;
    ctx.paint.style = GFX_PAINT_FILL_STROKE;
    ctx.paint.stroke_width = 4;
    drawRect(&mut ctx, 10, 10, 40, 40);
    kv(&"rect_interior", gfx_red_of(ctx.canvas.pixels[30 * 60 + 30]));
    kv(&"rect_edge", gfx_red_of(ctx.canvas.pixels[11 * 60 + 30]));
    kv(&"rect_corner", gfx_red_of(ctx.canvas.pixels[11 * 60 + 11]));
    kv(&"rect_outside", gfx_red_of(ctx.canvas.pixels[9 * 60 + 30]));
    var ctx2 = gfx_context_new(80, 80, GFX_WHITE);
    ctx2.paint = gfx_paint_new(GFX_BLACK);
    ctx2.paint.alpha = 128;
    ctx2.paint.style = GFX_PAINT_FILL_STROKE;
    ctx2.paint.stroke_width = 6;
    drawCircle(&mut ctx2, 40, 40, 30);
    kv(&"circle_centre", gfx_red_of(ctx2.canvas.pixels[40 * 80 + 40]));
    kv(&"circle_rim", gfx_red_of(ctx2.canvas.pixels[40 * 80 + 68]));
    // Ellipse (non-uniform scale) fill+stroke.
    var ctxe = gfx_context_new(100, 80, GFX_WHITE);
    gfx_context_scale(&mut ctxe, 1500, 1000);
    ctxe.paint = gfx_paint_new(GFX_BLACK);
    ctxe.paint.alpha = 128;
    ctxe.paint.style = GFX_PAINT_FILL_STROKE;
    ctxe.paint.stroke_width = 6;
    drawCircle(&mut ctxe, 30, 40, 20);
    kv(&"ellipse_centre", gfx_red_of(ctxe.canvas.pixels[40 * 100 + 45]));
    kv(&"ellipse_rim", gfx_red_of(ctxe.canvas.pixels[40 * 100 + 72]));
    // Thick stroke wider than the diameter.
    var ctx4 = gfx_context_new(60, 60, GFX_WHITE);
    ctx4.paint = gfx_paint_new(GFX_BLACK);
    ctx4.paint.alpha = 128;
    ctx4.paint.style = GFX_PAINT_FILL_STROKE;
    ctx4.paint.stroke_width = 20;
    drawCircle(&mut ctx4, 30, 30, 5);
    kv(&"thick_centre", gfx_red_of(ctx4.canvas.pixels[30 * 60 + 30]));
    kv(&"thick_r8", gfx_red_of(ctx4.canvas.pixels[30 * 60 + 38]));
    kv(&"thick_r12", gfx_red_of(ctx4.canvas.pixels[30 * 60 + 42]));
    // Path fill+stroke: border band and stroke outside extent.
    var ctx3 = gfx_context_new(60, 60, GFX_WHITE);
    ctx3.paint = gfx_paint_new(GFX_BLACK);
    ctx3.paint.alpha = 128;
    ctx3.paint.style = GFX_PAINT_FILL_STROKE;
    ctx3.paint.stroke_width = 4;
    var p = gfx_path_new();
    gfx_path_move_to(&mut p, 10, 10);
    gfx_path_line_to(&mut p, 50, 10);
    gfx_path_line_to(&mut p, 50, 50);
    gfx_path_line_to(&mut p, 10, 50);
    gfx_path_close(&mut p);
    drawPath(&mut ctx3, &p);
    kv(&"path_interior", gfx_red_of(ctx3.canvas.pixels[30 * 60 + 30]));
    kv(&"path_edge", gfx_red_of(ctx3.canvas.pixels[11 * 60 + 30]));
    kv(&"path_outside_stroke",
       gfx_red_of(ctx3.canvas.pixels[9 * 60 + 30]));
    // Triangle AA pixel-centre sampling.
    var c1 = gfx_canvas_new(60, 60, GFX_WHITE);
    gfx_fill_triangle_aa(&mut c1, 10, 10, 50, 10, 10, 50,
                         GFX_BLACK, 255);
    kv(&"tri_ink_milli", ink(&c1) * 1000 / 255);
    kv(&"tri_topleft", gfx_red_of(c1.pixels[10 * 60 + 10]));
    kv(&"tri_above", gfx_red_of(c1.pixels[9 * 60 + 30]));
    // Unicode break spaces in wrap / words / editor.
    let lines = gfx_wrap_text_milli(
        &"hello\u{2003}world again", 40, 1000);
    kv(&"wrap_em_lines", lines.len());
    kvs(&"wrap_em_first", &lines[0]);
    kvs(&"wrap_em_second", &lines[1]);
    // NBSP is no-break: still hard-splits as one word.
    let nbsp = gfx_wrap_text_milli(
        &"hello\u{a0}world again", 40, 1000);
    kvs(&"wrap_nbsp_first", &nbsp[0]);
    let ulines = ui_wrap_text(&"hello\tworld again", 8);
    kvs(&"ui_wrap_tab_first", &ulines[0]);
    kvs(&"ui_wrap_tab_second", &ulines[1]);
    let ulines2 = ui_wrap_text(&"hello\u{2003}world again", 8);
    kvs(&"ui_wrap_em_first", &ulines2[0]);
    kv(&"mui_words_em", mui_words(&"hello\u{2003}world").len());
    var ed = mui_editor_new(&"hello\u{2003}world");
    kv(&"editor_word_left", mui_editor_word_left(&ed));
    // Wheel behind a modal must not scroll; inside it may.
    var app = mui_app_new(360, 640);
    let root = mui_root(&app);
    let col = mui_column(&mut app, root);
    let scr = mui_scroll(&mut app, col);
    mui_set_pref_size(&mut app, scr, 360, 200);
    let inner = mui_column(&mut app, scr);
    var i = 0;
    while i < 30 {
        let b = mui_button(&mut app, inner, &"x");
        mui_set_pref_size(&mut app, b, 200, 48);
        i = i + 1;
    }
    let dlg = mui_dialog(&mut app, root, &"d");
    mui_layout(&mut app);
    mui_set_focus(&mut app, scr);
    mui_open(&mut app, dlg);
    mui_layout(&mut app);
    kv(&"wheel_modal_target", mui_wheel(&mut app, 10, 600, 50));
    kv(&"wheel_modal_scroll", mui_get_scroll(&app, scr));
    // Chart data queries are true values; scale keeps zero.
    var app2 = mui_app_new(360, 640);
    let root2 = mui_root(&app2);
    let chart = mui_chart(&mut app2, root2, &"c", 0);
    var dneg: List<Int> = [0 - 10, 0 - 5];
    mui_chart_set_data(&mut app2, chart, &dneg);
    kv(&"chart_max_neg", mui_chart_max(&app2, chart));
    kv(&"chart_min_neg", mui_chart_min(&app2, chart));
    kv(&"chart_sum_neg", mui_chart_sum(&app2, chart));
    kv(&"chart_bar_neg", mui_chart_bar_height(&app2, chart, 0, 100));
    kvs(&"chart_semantic", &mui_semantic_value(&app2, chart));
    var dpos: List<Int> = [5, 10];
    mui_chart_set_data(&mut app2, chart, &dpos);
    kv(&"chart_min_pos", mui_chart_min(&app2, chart));
    kv(&"chart_bar_pos", mui_chart_bar_height(&app2, chart, 0, 100));
    kv(&"chart_color_m2_eq_4",
       if mui_chart_color(&app2, 0 - 2)
           == mui_chart_color(&app2, 4) { 1 } else { 0 });
    // A11y reading order row grouping + RTL row.
    var tree = a11y_new();
    let a = a11y_add(&mut tree, 0 - 1, A11Y_ROLE_BUTTON, &"A");
    let b = a11y_add(&mut tree, 0 - 1, A11Y_ROLE_BUTTON, &"B");
    let c = a11y_add(&mut tree, 0 - 1, A11Y_ROLE_BUTTON, &"C");
    a11y_set_bounds(&mut tree, a, 0, 0, 40, 20);
    a11y_set_bounds(&mut tree, b, 100, 9, 40, 20);
    a11y_set_bounds(&mut tree, c, 50, 18, 40, 20);
    kvs(&"reading_order",
        &join(&a11y_reading_order(&tree, false, 10)));
    kvs(&"reading_order_rtl",
        &join(&a11y_reading_order(&tree, true, 10)));
    // Blank labels and character-count length.
    kv(&"blank_nbsp",
       if a11y_label_is_blank(&"\u{a0}") { 1 } else { 0 });
    kv(&"blank_emspace",
       if a11y_label_is_blank(&"\u{2003}") { 1 } else { 0 });
    kv(&"blank_zwsp",
       if a11y_label_is_blank(&"\u{200b}") { 1 } else { 0 });
    kv(&"blank_arabic",
       if a11y_label_is_blank(&"زر") { 1 } else { 0 });
    var tree2 = a11y_new();
    var long_ar = "";
    i = 0;
    while i < 50 { long_ar = long_ar + "ب"; i = i + 1; }
    let btn = a11y_add(&mut tree2, 0 - 1, A11Y_ROLE_BUTTON,
                       &long_ar);
    kv(&"ar50_label_issue", a11y_label_issue(&tree2, btn));
    var long_ar81 = "";
    i = 0;
    while i < 81 { long_ar81 = long_ar81 + "ب"; i = i + 1; }
    let btn2 = a11y_add(&mut tree2, 0 - 1, A11Y_ROLE_BUTTON,
                        &long_ar81);
    kv(&"ar81_label_issue", a11y_label_issue(&tree2, btn2));
    println("CLOSURE58C DONE");
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "probe58c.yev"
        exe = pathlib.Path(td) / "probe58c"
        src.write_text(probe.replace(
            'import "std/', f'import "{ROOT}/std/'))
        build = subprocess.run(
            [str(YEVC), "build", str(src), "-o", str(exe)],
            capture_output=True, text=True)
        check(build.returncode == 0,
              f"probe build: {build.stdout} {build.stderr}")
        run = subprocess.run([str(exe)], capture_output=True,
                             text=True)
        check(run.returncode == 0, f"probe run: {run.stderr}")
        out = run.stdout
    check("CLOSURE58C DONE" in out, "probe finished")
    got = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            got[k] = v
    expect = {
        "rect_interior": "127",
        "rect_edge": "127",
        "rect_corner": "127",
        "rect_outside": "255",
        "circle_centre": "127",
        "circle_rim": "127",
        "ellipse_centre": "127",
        "ellipse_rim": "127",
        "thick_centre": "127",
        "thick_r8": "127",
        "thick_r12": "255",
        "path_interior": "127",
        "path_edge": "127",
        "path_outside_stroke": "127",
        "tri_topleft": "0",
        "tri_above": "255",
        "wrap_em_lines": "3",
        "wrap_em_first": "hello",
        "wrap_em_second": "world",
        "ui_wrap_tab_first": "hello",
        "ui_wrap_tab_second": "world",
        "ui_wrap_em_first": "hello",
        "mui_words_em": "2",
        "editor_word_left": "6",
        "wheel_modal_target": "-1",
        "wheel_modal_scroll": "0",
        "chart_max_neg": "-5",
        "chart_min_neg": "-10",
        "chart_sum_neg": "-15",
        "chart_bar_neg": "100",
        "chart_semantic": "chart, 2 values, max -5",
        "chart_min_pos": "5",
        "chart_bar_pos": "50",
        "chart_color_m2_eq_4": "1",
        "reading_order": "0,1,2,",
        "reading_order_rtl": "1,0,2,",
        "blank_nbsp": "1",
        "blank_emspace": "1",
        "blank_zwsp": "1",
        "blank_arabic": "0",
        "ar50_label_issue": "0",
        "ar81_label_issue": "3",
    }
    for k, v in expect.items():
        check(got.get(k) == v, f"{k}: got {got.get(k)!r} want {v!r}")
    # NBSP word stays glued (hard split), unlike break spaces.
    check(got.get("wrap_nbsp_first", "").startswith("hello"),
          f"nbsp glued: {got.get('wrap_nbsp_first')!r}")
    check(got.get("wrap_nbsp_first") != "hello",
          "nbsp must not break at the space")
    # Triangle ink is the exact geometric area (800).
    tri = int(got.get("tri_ink_milli", "0"))
    check(795000 <= tri <= 805000, f"tri ink {tri}")
    print("closure58-c OK",
          {k: got[k] for k in (
              "rect_edge", "tri_ink_milli", "wrap_em_first",
              "wheel_modal_scroll", "chart_max_neg",
              "reading_order")})


if __name__ == "__main__":
    main()
