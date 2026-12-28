#!/usr/bin/env python3
"""Closure batch 57, track C (graphics/text/UI) oracle checks.

Host-only: builds a probe with the fresh yevc and asserts the
exact numeric/pixel values the batch fixed. No phone proof is
claimed; the app on Ibrahim's phone is the device check.

Defects pinned here (before -> after):
  * bidi isolates were BN: "abc <RLI>م!<PDI>def" drew م!
    (logical order); now !م, and an LRI phrase inside Arabic
    keeps its trailing punctuation after the Latin.
  * grapheme cluster ate a combining mark / ZWJ after a
    control (LF+mark was one cluster); GB4/GB5 break now.
  * ellipsize stopped at the first overflowing candidate;
    lam-alef makes "لا…" narrower than "ل…", so a budget
    the ligature fits returned a bare "…".
  * accented Latin did not kern: ÁV 26px vs AV 24px.
  * narrow rounded-rect fill double-blended the centre
    column (63 vs 127); mui narrow stroke likewise (53
    vs the single-coverage 106).
  * ellipse stroke stamped t rings: alpha-128 measured
    69/255 darkest instead of ~127.
  * grid/scroll/wrap align+justify were stored but ignored;
    navigation-stack measure included hidden screens.
  * slider Left in RTL decreased the value; radio/tab/
    picker had no arrow keys; pasted tab/newline stole
    focus / vanished in mui_type_text.
  * canvas-node composite aliased on downscale (checker
    board read solid black, not 128 grey).
  * chart yellow 1.92:1 and ui borders 2.71:1/2.60:1 sat
    under the 3:1 non-text floor.
  * ui Escape left an open dropdown drawn with no focus.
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
    # Public signatures preserved (additions only).
    for sig in (
        "fn gfx_bidi_levels(cps: &List<Int>, base_rtl: Bool)"
        " -> List<Int>",
        "fn gfx_kern_em(prev_in: Int, cur_in: Int) -> Int",
        "fn gfx_text_cluster_end(cps: &List<Int>, start: Int)"
        " -> Int",
        "fn mui_type_text(app: &mut MuiApp, text: &String)"
        " -> Unit",
    ):
        check(sig in gfx or sig in mui, f"signature kept: {sig}")
    for marker in ("gfx_bidi_levels_range", "gfx_kern_base",
                   "closure57-c"):
        check(marker in gfx, f"gfx marker {marker}")
    check("gfx_blit_scaled_smooth(\n                    canvas,"
          " &reg.canvases[i]," in mui, "canvas composite smooth")
    check("gfx_rgb(217, 119, 6)" in mui, "chart amber-600")
    check("gfx_rgb(100, 116, 139)" in ui, "ui light border")
    check("gfx_rgb(148, 163, 184)" in ui, "ui dark border")
    check(YEVC.exists(), f"yevc missing at {YEVC}")

    probe = r'''
import "std/mobile_ui.yev";
import "std/ui.yev";
fn kv(k: &String, v: Int) -> Unit {
    println(k + "=" + gfx_int_to_string(v));
}
fn kvs(k: &String, v: &String) -> Unit {
    println(k + "=" + v);
}
fn join_ints(xs: &List<Int>) -> String {
    var out = "";
    var i = 0;
    while i < xs.len() {
        out = out + gfx_int_to_string(xs[i]) + ",";
        i = i + 1;
    }
    return out;
}
fn main() -> Int {
    // Bidi isolates.
    var iso1: List<Int> = [97, 98, 99, 32, 8295, 1605, 33,
                           8297, 100, 101, 102];
    kvs(&"iso1_levels", &join_ints(&gfx_bidi_levels(&iso1, false)));
    kvs(&"iso1_order",
        &join_ints(&gfx_bidi_visual_order(&iso1, false)));
    let iso1_text = gfx_cps_to_string(&iso1, 0, iso1.len());
    kvs(&"iso1_visual", &gfx_bidi_visual_text(&iso1_text));
    var iso3: List<Int> = [1605, 32, 8294, 97, 98, 99, 33,
                           8297, 32, 1605];
    kvs(&"iso3_levels", &join_ints(&gfx_bidi_levels(&iso3, true)));
    kvs(&"iso3_order",
        &join_ints(&gfx_bidi_visual_order(&iso3, true)));
    // FSI: Arabic first strong behaves as RLI.
    var fsi: List<Int> = [97, 32, 8296, 1605, 33, 8297, 98];
    kvs(&"fsi_levels", &join_ints(&gfx_bidi_levels(&fsi, false)));
    // FSI: Latin first strong behaves as LRI inside RTL.
    var fsi2: List<Int> = [1605, 32, 8296, 97, 33, 8297, 32, 1605];
    kvs(&"fsi2_levels", &join_ints(&gfx_bidi_levels(&fsi2, true)));
    // Unclosed RLI runs to the end.
    var unc: List<Int> = [97, 32, 8295, 1605, 33];
    kvs(&"unc_levels", &join_ints(&gfx_bidi_levels(&unc, false)));
    kvs(&"unc_order",
        &join_ints(&gfx_bidi_visual_order(&unc, false)));
    // Base direction skips isolate content.
    var based: List<Int> = [8295, 1605, 8297, 97, 98, 99];
    kv(&"base_rtl_isolate_first",
       if gfx_text_base_rtl_cps(&based) { 1 } else { 0 });
    // Clusters after controls.
    var cl1: List<Int> = [10, 769, 97];
    kv(&"cluster_lf_mark", gfx_text_cluster_end(&cl1, 0));
    var cl2: List<Int> = [10, 8205, 97];
    kv(&"cluster_lf_zwj", gfx_text_cluster_end(&cl2, 0));
    var cl3: List<Int> = [7, 769, 97];
    kv(&"cluster_bel_mark", gfx_text_cluster_end(&cl3, 0));
    var cl4: List<Int> = [97, 769, 98];
    kv(&"cluster_a_mark", gfx_text_cluster_end(&cl4, 0));
    var cl5: List<Int> = [13, 10, 97];
    kv(&"cluster_crlf", gfx_text_cluster_end(&cl5, 0));
    // Ellipsize across the lam-alef shrink.
    kv(&"meas_lam_ell", gfx_measure_text_milli(&"ل…", 500));
    kv(&"meas_lamalef_ell", gfx_measure_text_milli(&"لا…", 500));
    kvs(&"ellipsize_lamalef",
        &gfx_ellipsize_milli(&"لالالالا", 7, 500));
    // Wrap hard-split: "لالا" in 4px at scale 500; the
    // lam-alef ligature (لا, 4px) fits where lam (5px)
    // alone does not, so lines are لا / لا, not ل / الا.
    let wrapped = gfx_wrap_text_milli(&"لالا", 4, 500);
    kv(&"wrap_lamalef_lines", wrapped.len());
    if wrapped.len() > 0 {
        kvs(&"wrap_lamalef_first", &wrapped[0]);
    }
    // Kerning of accented Latin.
    kv(&"kern_AV", gfx_kern_em(65, 86));
    kv(&"kern_AacuteV", gfx_kern_em(193, 86));
    kv(&"kern_r_acute_v", gfx_kern_em(341, 46));
    kv(&"kern_arabic", gfx_kern_em(1605, 1605));
    kv(&"meas_AV", gfx_measure_text_milli(&"AV", 2000));
    kv(&"meas_AacuteV", gfx_measure_text_milli(&"ÁV", 2000));
    // Narrow rounded-rect fill: single blend everywhere.
    var c1 = gfx_canvas_new(20, 20, gfx_rgb(255, 255, 255));
    gfx_fill_rounded_rect(&mut c1, 5, 5, 3, 10, 2,
                          gfx_rgb(0, 0, 0), 128);
    kv(&"rr_narrow_topmid", gfx_red_of(c1.pixels[5 * 20 + 6]));
    kv(&"rr_narrow_mid", gfx_red_of(c1.pixels[10 * 20 + 6]));
    // Ellipse stroke: one annulus blend.
    var ctx = gfx_context_new(120, 80, gfx_rgb(255, 255, 255));
    gfx_context_scale(&mut ctx, 2000, 1000);
    ctx.paint = gfx_paint_stroke(gfx_rgb(0, 0, 0), 3);
    ctx.paint.alpha = 128;
    drawCircle(&mut ctx, 30, 40, 10);
    var darkest = 255;
    var yy = 0;
    while yy < 80 {
        var xx = 0;
        while xx < 120 {
            let r = gfx_red_of(ctx.canvas.pixels[yy * 120 + xx]);
            if r < darkest { darkest = r; }
            xx = xx + 1;
        }
        yy = yy + 1;
    }
    kv(&"ellipse_stroke_darkest", darkest);
    // Thick circle stroke stays inside its clip.
    var ctx3 = gfx_context_new(60, 60, gfx_rgb(255, 255, 255));
    ctx3.clip = gfx_rect_new(10, 10, 40, 40);
    ctx3.paint = gfx_paint_stroke(gfx_rgb(0, 0, 0), 21);
    drawCircle(&mut ctx3, 30, 30, 10);
    kv(&"clip_outside_px", gfx_red_of(ctx3.canvas.pixels[5 * 60 + 30]));
    // Grid align/stretch.
    var app = mui_app_new(360, 640);
    let root = mui_root(&app);
    let grid = mui_grid(&mut app, root, 2);
    let ga = mui_text(&mut app, grid, &"a");
    mui_set_pref_size(&mut app, ga, 0, 20);
    let gb = mui_text(&mut app, grid, &"b");
    mui_set_pref_size(&mut app, gb, 0, 60);
    mui_layout(&mut app);
    kv(&"grid_stretch_a_h", mui_get_h(&app, ga));
    kv(&"grid_stretch_a_w", mui_get_w(&app, ga));
    mui_set_align(&mut app, grid, MUI_ALIGN_CENTER);
    mui_layout(&mut app);
    kv(&"grid_center_a_y", mui_get_y(&app, ga));
    kv(&"grid_center_a_h", mui_get_h(&app, ga));
    // Navigation stack measure: top screen only.
    var app2 = mui_app_new(360, 640);
    let root2 = mui_root(&app2);
    let nav = mui_navigation_stack(&mut app2, root2);
    let big = mui_text(&mut app2, nav, &"big");
    mui_set_pref_size(&mut app2, big, 200, 300);
    let small = mui_text(&mut app2, nav, &"small");
    mui_set_pref_size(&mut app2, small, 100, 50);
    let nm = mui_measure(&app2, nav, 0, 0);
    kv(&"nav_measure_w", nm.0);
    kv(&"nav_measure_h", nm.1);
    // Scroll align.
    var app3 = mui_app_new(360, 640);
    let root3 = mui_root(&app3);
    let scroll = mui_scroll(&mut app3, root3);
    mui_set_align(&mut app3, scroll, MUI_ALIGN_CENTER);
    let st = mui_text(&mut app3, scroll, &"hi");
    mui_layout(&mut app3);
    kv(&"scroll_center_x", mui_get_x(&app3, st));
    kv(&"scroll_center_w", mui_get_w(&app3, st));
    // Wrap justify/align.
    var app4 = mui_app_new(360, 640);
    let root4 = mui_root(&app4);
    let wrap = mui_wrap(&mut app4, root4);
    mui_set_justify(&mut app4, wrap, MUI_JUSTIFY_CENTER);
    mui_set_align(&mut app4, wrap, MUI_ALIGN_CENTER);
    let chip1 = mui_button(&mut app4, wrap, &"x");
    mui_set_pref_size(&mut app4, chip1, 60, 40);
    let chip2 = mui_button(&mut app4, wrap, &"y");
    mui_set_pref_size(&mut app4, chip2, 60, 80);
    mui_layout(&mut app4);
    kv(&"wrap_center_chip1_x", mui_get_x(&app4, chip1));
    kv(&"wrap_center_chip1_y", mui_get_y(&app4, chip1));
    kv(&"wrap_center_chip2_x", mui_get_x(&app4, chip2));
    // Slider RTL arrows.
    var app5 = mui_app_new(360, 640);
    mui_set_rtl(&mut app5, true);
    let root5 = mui_root(&app5);
    let slider = mui_slider(&mut app5, root5, &"s", 0, 100, 50);
    mui_layout(&mut app5);
    mui_set_focus(&mut app5, slider);
    mui_key(&mut app5, MUI_KEY_LEFT);
    kv(&"slider_rtl_left", mui_get_value(&app5, slider));
    mui_key(&mut app5, MUI_KEY_RIGHT);
    kv(&"slider_rtl_right", mui_get_value(&app5, slider));
    // Radio arrows.
    var app6 = mui_app_new(360, 640);
    let root6 = mui_root(&app6);
    let r1 = mui_radio(&mut app6, root6, &"one", 7, true);
    let r2 = mui_radio(&mut app6, root6, &"two", 7, false);
    let r3 = mui_radio(&mut app6, root6, &"three", 7, false);
    mui_layout(&mut app6);
    mui_set_focus(&mut app6, r1);
    mui_key(&mut app6, MUI_KEY_DOWN);
    kv(&"radio_down_focus_r2",
       if mui_focused(&app6) == r2 { 1 } else { 0 });
    kv(&"radio_down_checked_r2",
       if mui_get_checked(&app6, r2) { 1 } else { 0 });
    mui_key(&mut app6, MUI_KEY_DOWN);
    mui_key(&mut app6, MUI_KEY_DOWN);
    kv(&"radio_wrap_focus_r1",
       if mui_focused(&app6) == r1 { 1 } else { 0 });
    kv(&"radio_r3_unchecked",
       if mui_get_checked(&app6, r3) { 0 } else { 1 });
    // Tab arrows.
    var app7 = mui_app_new(360, 640);
    let root7 = mui_root(&app7);
    let bar = mui_tab_bar(&mut app7, root7);
    let t1 = mui_tab(&mut app7, bar, &"A", MUI_ICON_NONE);
    let t2 = mui_tab(&mut app7, bar, &"B", MUI_ICON_NONE);
    mui_layout(&mut app7);
    mui_set_focus(&mut app7, t1);
    mui_key(&mut app7, MUI_KEY_RIGHT);
    kv(&"tab_right_focus_t2",
       if mui_focused(&app7) == t2 { 1 } else { 0 });
    kv(&"tab_right_selected_t2",
       if mui_get_selected(&app7, t2) { 1 } else { 0 });
    // Picker arrows.
    var app8 = mui_app_new(360, 640);
    let root8 = mui_root(&app8);
    let picker = mui_picker(&mut app8, root8, &"p");
    mui_picker_set_options(&mut app8, picker, 3);
    mui_layout(&mut app8);
    mui_set_focus(&mut app8, picker);
    mui_key(&mut app8, MUI_KEY_DOWN);
    kv(&"picker_down", mui_get_value(&app8, picker));
    mui_key(&mut app8, MUI_KEY_DOWN);
    mui_key(&mut app8, MUI_KEY_DOWN);
    kv(&"picker_down_clamp", mui_get_value(&app8, picker));
    // Paste into a textarea keeps newline/tab and focus.
    var app9 = mui_app_new(360, 640);
    let root9 = mui_root(&app9);
    let ta = mui_textarea(&mut app9, root9, &"note", &"");
    let btn = mui_button(&mut app9, root9, &"go");
    mui_layout(&mut app9);
    mui_set_focus(&mut app9, ta);
    mui_type_text(&mut app9, &"a\nb\tc");
    kvs(&"paste_textarea", &mui_get_text(&app9, ta));
    kv(&"paste_focus_kept",
       if mui_focused(&app9) == ta { 1 } else { 0 });
    kv(&"paste_btn_not_focused",
       if mui_focused(&app9) == btn { 0 } else { 1 });
    // Paste into a single-line field strips controls.
    var app10 = mui_app_new(360, 640);
    let root10 = mui_root(&app10);
    let inp = mui_input(&mut app10, root10, &"name", &"");
    mui_layout(&mut app10);
    mui_set_focus(&mut app10, inp);
    mui_type_text(&mut app10, &"x\ny\tz");
    kvs(&"paste_input", &mui_get_text(&app10, inp));
    // Canvas node downscale averages.
    var app11 = mui_app_new(360, 640);
    let root11 = mui_root(&app11);
    let node = mui_canvas_node(&mut app11, root11, &"c", 2, 2);
    var reg = mui_canvas_registry_new();
    let _ = mui_canvas_attach(&mut reg, node, 8, 8, gfx_rgb(255, 255, 255));
    let ci = mui_canvas_index(&reg, node);
    var py = 0;
    while py < 8 {
        var px = 0;
        while px < 8 {
            let col = if (px + py) % 2 == 0 {
                gfx_rgb(0, 0, 0)
            } else {
                gfx_rgb(255, 255, 255)
            };
            reg.canvases[ci].set_pixel(px, py, col);
            px = px + 1;
        }
        py = py + 1;
    }
    mui_layout(&mut app11);
    var screen = gfx_canvas_new(360, 640, gfx_rgb(255, 255, 255));
    let drawn = mui_canvas_composite(&app11, &reg, &mut screen);
    kv(&"canvas_drawn", drawn);
    kv(&"canvas_px00", gfx_red_of(screen.pixels[0]));
    kv(&"canvas_px11", gfx_red_of(screen.pixels[360 + 1]));
    // Mui narrow stroke single coverage.
    var c4 = gfx_canvas_new(40, 30, gfx_rgb(255, 255, 255));
    mui_stroke_rounded_dp(&app11, &mut c4, 5, 5, 3, 10, 2,
                          gfx_rgb(0, 0, 0), 1);
    kv(&"mui_stroke_narrow_topleft",
       gfx_red_of(c4.pixels[5 * 40 + 5]));
    kv(&"mui_stroke_narrow_topmid",
       gfx_red_of(c4.pixels[5 * 40 + 6]));
    // Contrast floors.
    kv(&"chart_yellow_light_contrast",
       a11y_contrast_milli(mui_chart_color(&app11, 2),
                           gfx_rgb(255, 255, 255)));
    var uiapp = ui_app_new(360, 640);
    ui_theme_light(&mut uiapp);
    kv(&"ui_border_light_contrast",
       a11y_contrast_milli(uiapp.theme_border,
                           uiapp.theme_panel));
    kv(&"ui_border_light_bg_contrast",
       a11y_contrast_milli(uiapp.theme_border,
                           uiapp.theme_bg));
    ui_theme_dark(&mut uiapp);
    kv(&"ui_border_dark_contrast",
       a11y_contrast_milli(uiapp.theme_border,
                           uiapp.theme_panel));
    // Ui dropdown Escape.
    var ui2 = ui_app_new(360, 640);
    var opts: List<String> = ["a", "b", "c"];
    let dd = ui_add_dropdown(&mut ui2, 10, 10, 160, 40, &opts);
    ui_set_focus(&mut ui2, dd);
    ui_key(&mut ui2, UI_KEY_SPACE);
    kv(&"ui_dd_open", if ui_dropdown_is_open(&ui2, dd) { 1 } else { 0 });
    ui_key(&mut ui2, UI_KEY_ESCAPE);
    kv(&"ui_dd_open_after_escape",
       if ui_dropdown_is_open(&ui2, dd) { 1 } else { 0 });
    kv(&"ui_dd_focus_after_escape",
       if ui2.focus_id == dd { 1 } else { 0 });
    // Ui radio arrows.
    var ui3 = ui_app_new(360, 640);
    let panel = ui_add_panel(&mut ui3, 0, 0, 300, 200);
    let ur1 = ui_add_radio(&mut ui3, 10, 10, 120, 30, &"one",
                           panel);
    let ur2 = ui_add_radio(&mut ui3, 10, 50, 120, 30, &"two",
                           panel);
    ui_set_focus(&mut ui3, ur1);
    ui_key(&mut ui3, UI_KEY_DOWN);
    kv(&"ui_radio_down_focus",
       if ui3.focus_id == ur2 { 1 } else { 0 });
    kv(&"ui_radio_down_selected",
       if ui_radio_selected(&ui3, panel) == ur2 { 1 } else { 0 });
    println("CLOSURE57C DONE");
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "probe57c.yev"
        exe = pathlib.Path(td) / "probe57c"
        # Imports resolve from the repo root.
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
    check("CLOSURE57C DONE" in out, "probe finished")
    got = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            got[k] = v
    expect = {
        "iso1_levels": "0,0,0,0,0,1,1,0,0,0,0,",
        "iso1_order": "0,1,2,3,4,6,5,7,8,9,10,",
        "iso1_visual": "abc !مdef",
        "iso3_levels": "1,1,1,2,2,2,2,1,1,1,",
        "iso3_order": "9,8,7,3,4,5,6,2,1,0,",
        "fsi_levels": "0,0,0,1,1,0,0,",
        "fsi2_levels": "1,1,1,2,2,1,1,1,",
        "unc_levels": "0,0,0,1,1,",
        "unc_order": "0,1,2,4,3,",
        "base_rtl_isolate_first": "0",
        "cluster_lf_mark": "1",
        "cluster_lf_zwj": "1",
        "cluster_bel_mark": "1",
        "cluster_a_mark": "2",
        "cluster_crlf": "2",
        "meas_lam_ell": "8",
        "meas_lamalef_ell": "7",
        "ellipsize_lamalef": "لا…",
        "wrap_lamalef_lines": "2",
        "wrap_lamalef_first": "لا",
        "kern_AV": "-80",
        "kern_AacuteV": "-80",
        "kern_r_acute_v": "-40",
        "kern_arabic": "0",
        "meas_AV": "24",
        "meas_AacuteV": "24",
        "rr_narrow_topmid": "127",
        "rr_narrow_mid": "127",
        "ellipse_stroke_darkest": "127",
        "clip_outside_px": "255",
        "grid_stretch_a_h": "60",
        "grid_stretch_a_w": "176",
        "grid_center_a_y": "20",
        "grid_center_a_h": "20",
        "nav_measure_w": "100",
        "nav_measure_h": "50",
        "scroll_center_x": "174",
        "scroll_center_w": "12",
        "wrap_center_chip1_x": "116",
        "wrap_center_chip1_y": "20",
        "wrap_center_chip2_x": "184",
        "slider_rtl_left": "51",
        "slider_rtl_right": "50",
        "radio_down_focus_r2": "1",
        "radio_down_checked_r2": "1",
        "radio_wrap_focus_r1": "1",
        "radio_r3_unchecked": "1",
        "tab_right_focus_t2": "1",
        "tab_right_selected_t2": "1",
        "picker_down": "1",
        "picker_down_clamp": "2",
        "paste_focus_kept": "1",
        "paste_btn_not_focused": "1",
        "paste_input": "xyz",
        "canvas_drawn": "1",
        "canvas_px00": "128",
        "canvas_px11": "128",
        "mui_stroke_narrow_topleft": "106",
        "mui_stroke_narrow_topmid": "0",
        "ui_dd_open": "1",
        "ui_dd_open_after_escape": "0",
        "ui_dd_focus_after_escape": "1",
        "ui_radio_down_focus": "1",
        "ui_radio_down_selected": "1",
    }
    for k, v in expect.items():
        check(got.get(k) == v, f"{k}: got {got.get(k)!r} want {v!r}")
    # Paste kept the newline and tab verbatim (multi-line
    # value, so assert on the raw output).
    check("paste_textarea=a\nb\tc\n" in out,
          "textarea paste keeps newline/tab")
    for k in ("chart_yellow_light_contrast",
              "ui_border_light_contrast",
              "ui_border_light_bg_contrast",
              "ui_border_dark_contrast"):
        check(int(got.get(k, "0")) >= 3000,
              f"{k} >= 3000, got {got.get(k)}")
    print("closure57-c OK",
          {k: got[k] for k in (
              "iso1_visual", "ellipsize_lamalef",
              "ellipse_stroke_darkest", "canvas_px00",
              "chart_yellow_light_contrast",
              "ui_border_light_contrast")})


if __name__ == "__main__":
    main()
