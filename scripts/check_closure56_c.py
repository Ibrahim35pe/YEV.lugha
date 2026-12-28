#!/usr/bin/env python3
"""Closure56-c: colors/graphics/text/layout/RTL quality,
continuing batch55-c. Every fix was measured before/after
with a probe built by a fresh yevc from this worktree
(host only, no phone proof):

GFX (std/gfx.yev)
1. drawImage bilinear+clamp divided alpha by a fixed 1e6
   while per-mille resample weights can sum to 999: an
   opaque 3x3 drawn at 1x1 over white left 0x010101.
   Alpha now divides by the actual weight sum.
2. GfxCanvas.draw_rect used raw thickness for its inward
   edges: draw_rect(10,10,20,10,t=15) painted to y=24.
   Thickness clamps to the rect (filled when it covers).
3. Bidi: NBSP/NNBSP are CS not WS/neutral (digit groups
   around NBSP reversed in RTL text), Unicode spaces are
   WS, Arabic per-mille/per-ten-thousand ET, comma CS,
   semicolon/question AL, decimal/thousands AN, root/
   verse/sajdah ON; W4 ES joins EN only (Arabic-Indic
   range hyphen became AN and stayed logical); fullwidth
   white and small brackets mirror.
4. Clusters: a+ZWNJ+mark split the mark, virama/ZWJ
   pulled following whitespace in, Hangul L+L / V+T /
   LVT+T split (GB6-GB8).
5. A lone CR joined lines in measure/height/draw/wrap
   ("a\\rb" measured one line wider than either half);
   CR, LF and CRLF now each break once, in gfx, mui
   text height/words and ui_wrap_text alike.

MUI (std/mobile_ui.yev)
6. Stack/overlay/gesture padding ignored in measure and
   arrange (padded stack measured as its bare child,
   child arranged at the corner over the padding);
   safe-area/keyboard-avoidance padding likewise.
7. Column/stack ALIGN_START/END stayed physical in RTL
   (start hugged the left); start/end are logical.
8. Menu/context-menu/tooltip anchored physical-left in
   RTL, a tooltip flipped below its anchor ran past the
   bottom (52 on a 50dp screen), and an overlay wider
   than the screen overflowed the right edge.
9. mui_fit_text_tail compared dp-rounded widths: at
   density 2625 the kept tail measured 132px in a 131px
   budget. Pixel-exact fit, like mui_fit_text.
10. Tab/tab-bar/navigation-bar token height 64 clipped
    the 36dp caption line under a 24dp icon at font
    scale 2.0; height grows to 76, exact at scale 1.0.

UI (std/ui.yev)
11. Button/checkbox/panel/label/progress text painted
    past the widget (136 ink px outside an 80px button,
    checkbox label to x=163 in a box ending at 90);
    labels ellipsize/clip to the box. Checkbox box
    itself could exceed a small widget.
12. Narrow slider kept knob r=7 in a 10px widget: knob
    ink from x=45 in a box starting at 50 and every tap
    set value 0 (negative travel). Radius caps by width
    in render and ui_slider_set_from_x alike.
13. Textfield tail trimming cut by codepoint, starting
    the shown tail on a vowel mark / alef half of a
    lam-alef / half a flag; trimming is by cluster.
    Switch/radio focus outline drawn in render_extra.
14. Virtual-list labels painted past the list width
    (x=123 in a 50px list) and partial rows could ink
    outside the viewport; labels fit and clip.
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
for name in ("ui_draw_fitted_text",
             "ui_draw_centered_fitted_text"):
    check(f"new API {name}", name in gfx + mui + ui)
check("textfield trims by cluster",
      "Trimming is by cluster" in ui)
for sig in ("fn drawImage(canvas: &mut GfxCanvas, bitmap: &GfxBitmap, dx: Int,",
            "fn gfx_bidi_class(cp: Int) -> Int",
            "fn gfx_bidi_mirror(cp: Int) -> Int",
            "fn gfx_text_cluster_end(cps: &List<Int>, start: Int) -> Int",
            "fn gfx_measure_text_milli(text: &String,",
            "fn gfx_wrap_text_milli(text: &String, max_w: Int,",
            "fn mui_measure(app: &MuiApp, id: Int, avail_w: Int,",
            "fn mui_arrange_stack(app: &mut MuiApp, id: Int, x: Int, y: Int,",
            "fn mui_fit_text_tail(app: &MuiApp, text: &String, style: Int,",
            "fn mui_layout(app: &mut MuiApp) -> Unit",
            "fn ui_slider_set_from_x(app: &mut UiApp, id: Int, x: Int) -> Unit",
            "fn ui_render_widget(app: &UiApp, at: Int,",
            "fn ui_render_extra(app: &UiApp, canvas: &mut GfxCanvas) -> Unit",
            "fn ui_wrap_text(text: &String, max_chars: Int) -> List<String>",
            "fn ui_vlist_render(vl: &UiVirtualList, canvas: &mut GfxCanvas,"):
    check(f"old signature kept: {sig[:44]}", sig in gfx + mui + ui)

PROBE = r'''
import "MUI_PATH";
import "UI_PATH";
fn kv(k: &String, v: Int) -> Unit { println(k + "=" + gfx_int_to_string(v)); }
fn ks(k: &String, v: &String) -> Unit { println(k + "=" + v); }
fn ink_box(c: &GfxCanvas, bg: Int) -> (Int, Int, Int, Int, Int) {
    var minx = 9999; var miny = 9999; var maxx = 0 - 1; var maxy = 0 - 1; var n = 0;
    var i = 0;
    while i < c.pixels.len() {
        if c.pixels[i] != bg {
            let x = i % c.w; let y = i / c.w; n = n + 1;
            if x < minx { minx = x; } if x > maxx { maxx = x; }
            if y < miny { miny = y; } if y > maxy { maxy = y; }
        }
        i = i + 1;
    }
    return (minx, miny, maxx, maxy, n);
}
fn main() -> Int {
    var bmp = gfx_bitmap_new(3, 3, gfx_rgb(0,0,0), 255);
    var c1 = gfx_canvas_new(1, 1, gfx_rgb(255,255,255));
    drawImage(&mut c1, &bmp, 0, 0, 1, 1, 255, GFX_FILTER_BILINEAR, GFX_WRAP_CLAMP);
    kv(&"drawimage_opaque_px", c1.pixels[0]);
    var c2 = gfx_canvas_new(60, 60, gfx_rgb(255,255,255));
    c2.draw_rect(10, 10, 20, 10, gfx_rgb(0,0,0), 15);
    let b2 = ink_box(&c2, gfx_rgb(255,255,255));
    kv(&"drawrect_maxx", b2.2); kv(&"drawrect_maxy", b2.3); kv(&"drawrect_ink", b2.4);
    kv(&"bidi_nbsp", gfx_bidi_class(160));
    kv(&"bidi_nnbsp", gfx_bidi_class(8239));
    kv(&"bidi_ar_permille", gfx_bidi_class(1545));
    kv(&"bidi_em_space", gfx_bidi_class(8195));
    kv(&"bidi_ar_comma", gfx_bidi_class(1548));
    kv(&"bidi_ar_question", gfx_bidi_class(1567));
    kv(&"bidi_ar_decimal", gfx_bidi_class(1643));
    kv(&"bidi_cs_const", GFX_BD_CS); kv(&"bidi_et_const", GFX_BD_ET);
    kv(&"bidi_ws_const", GFX_BD_WS); kv(&"bidi_al_const", GFX_BD_AL);
    kv(&"bidi_an_const", GFX_BD_AN);
    kv(&"mirror_ff5f", gfx_bidi_mirror(65375));
    kv(&"mirror_fe59", gfx_bidi_mirror(65113));
    let cps1: List<Int> = [1575, 49, 160, 48, 48, 48];
    let ord1 = gfx_bidi_visual_order(&cps1, true);
    var s1 = ""; var i = 0;
    while i < ord1.len() { s1 += gfx_int_to_string(ord1[i]) + ","; i = i + 1; }
    ks(&"nbsp_order", &s1);
    let cps2: List<Int> = [1633, 45, 1634];
    let ord2 = gfx_bidi_visual_order(&cps2, true);
    var s2 = ""; i = 0;
    while i < ord2.len() { s2 += gfx_int_to_string(ord2[i]) + ","; i = i + 1; }
    ks(&"an_es_order", &s2);
    kv(&"cluster_zwnj_mark", gfx_text_cluster_end(&[97, 8204, 769], 0));
    kv(&"cluster_virama_space", gfx_text_cluster_end(&[2325, 2381, 32, 97], 0));
    kv(&"cluster_zwj_space", gfx_text_cluster_end(&[97, 8205, 32, 98], 0));
    kv(&"cluster_hangul_vt", gfx_text_cluster_end(&[4449, 4520], 0));
    kv(&"cluster_hangul_ll", gfx_text_cluster_end(&[4352, 4352], 0));
    kv(&"cluster_hangul_lvt_t", gfx_text_cluster_end(&[44033, 4520], 0));
    let cr_lines = gfx_wrap_text_milli(&"a\rb", 1000, 1000);
    kv(&"cr_wrap_count", cr_lines.len());
    if cr_lines.len() > 0 { ks(&"cr_wrap_first", &cr_lines[0]); }
    let crlf_lines = gfx_wrap_text_milli(&"a\r\nb", 1000, 1000);
    kv(&"crlf_wrap_count", crlf_lines.len());
    kv(&"cr_measure", gfx_measure_text_milli(&"a\rb", 1000));
    kv(&"a_measure", gfx_measure_text_milli(&"a", 1000));
    kv(&"cr_height", gfx_text_height_milli(&"a\rb", 1000));
    kv(&"crlf_height", gfx_text_height_milli(&"a\r\nb", 1000));
    // MUI stack padding
    var app = mui_app_new(200, 200);
    let root = mui_root(&app);
    mui_set_padding(&mut app, root, 0); mui_set_gap(&mut app, root, 0);
    let stack = mui_stack(&mut app, root);
    mui_set_padding(&mut app, stack, 20);
    let st = mui_text(&mut app, stack, &"hello");
    mui_set_pref_size(&mut app, st, 50, 20);
    let sm = mui_measure(&app, stack, 0, 0);
    kv(&"stack_measure_w", sm.0); kv(&"stack_measure_h", sm.1);
    mui_layout(&mut app);
    kv(&"stack_child_x", mui_get_x(&app, st)); kv(&"stack_child_y", mui_get_y(&app, st));
    kv(&"stack_child_w", mui_get_w(&app, st));
    kv(&"mui_cr_height", mui_text_height(&app, &"a\rb", MUI_TEXT_BODY, 0));
    kv(&"mui_body_line", mui_line_height(&app, MUI_TEXT_BODY));
    // MUI column RTL logical align
    var app2 = mui_app_new(200, 200);
    mui_set_rtl(&mut app2, true);
    let root2 = mui_root(&app2);
    mui_set_padding(&mut app2, root2, 0); mui_set_gap(&mut app2, root2, 0);
    mui_set_align(&mut app2, root2, MUI_ALIGN_START);
    let t2 = mui_text(&mut app2, root2, &"hi");
    mui_set_pref_size(&mut app2, t2, 50, 20);
    mui_layout(&mut app2);
    kv(&"rtl_align_start_x", mui_get_x(&app2, t2));
    mui_set_align(&mut app2, root2, MUI_ALIGN_END);
    mui_layout(&mut app2);
    kv(&"rtl_align_end_x", mui_get_x(&app2, t2));
    // MUI tab bar font scale 2
    var app3 = mui_app_new(360, 640);
    mui_set_font_scale_milli(&mut app3, 2000);
    let root3 = mui_root(&app3);
    let bar = mui_tab_bar(&mut app3, root3);
    let tab = mui_tab(&mut app3, bar, &"Home", MUI_ICON_HOME);
    kv(&"tabbar_h_fs2", mui_measure(&app3, bar, 360, 0).1);
    kv(&"tab_h_fs2", mui_measure(&app3, tab, 0, 0).1);
    var app3b = mui_app_new(360, 640);
    let root3b = mui_root(&app3b);
    let bar3b = mui_tab_bar(&mut app3b, root3b);
    kv(&"tabbar_h_fs1", mui_measure(&app3b, bar3b, 360, 0).1);
    // MUI menu RTL anchor (button x=260 w=80, menu w=220 -> x=120)
    var app5 = mui_app_new(360, 640);
    mui_set_rtl(&mut app5, true);
    let root5 = mui_root(&app5);
    mui_set_padding(&mut app5, root5, 0); mui_set_gap(&mut app5, root5, 0);
    mui_set_align(&mut app5, root5, MUI_ALIGN_CENTER);
    let btn5 = mui_button(&mut app5, root5, &"menu");
    mui_set_pref_size(&mut app5, btn5, 80, 40);
    mui_set_margin(&mut app5, btn5, 240, 0, 0, 0);
    let menu = mui_menu(&mut app5, root5, &"m");
    let mi = mui_menu_item(&mut app5, menu, &"item");
    mui_layout(&mut app5);
    mui_open_menu(&mut app5, menu, btn5);
    mui_layout(&mut app5);
    kv(&"rtl_menu_btn_x", mui_get_x(&app5, btn5));
    kv(&"rtl_menu_x", mui_get_x(&app5, menu));
    kv(&"rtl_menu_w", mui_get_w(&app5, menu));
    // MUI tooltip bottom clamp on a 50dp screen
    var app6 = mui_app_new(200, 50);
    let root6 = mui_root(&app6);
    mui_set_padding(&mut app6, root6, 0); mui_set_gap(&mut app6, root6, 0);
    let anchor = mui_button(&mut app6, root6, &"x");
    mui_set_pref_size(&mut app6, anchor, 50, 20);
    let tip = mui_tooltip(&mut app6, root6, &"hello");
    mui_tooltip_anchor(&mut app6, tip, anchor);
    mui_set_visible(&mut app6, tip, true);
    mui_layout(&mut app6);
    kv(&"tip_bottom", mui_get_y(&app6, tip) + mui_get_h(&app6, tip));
    // MUI fit tail pixel-exact at fractional density
    var app7 = mui_app_new(360, 640);
    mui_set_density_milli(&mut app7, 2625);
    let shown = mui_fit_text_tail(&app7, &"hello world this is a long value 123456789", MUI_TEXT_BODY, 50);
    let px = gfx_measure_text_milli(&shown, mui_render_scale_milli(&app7, MUI_TEXT_BODY));
    let budget = mui_dp_to_px(&app7, 50);
    kv(&"tail_overflow", if px > budget { 1 } else { 0 });
    // UI button long label ink outside box
    var ui = ui_app_new(400, 200);
    let ub = ui_add_button(&mut ui, 50, 10, 80, 30, &"a very long button label here");
    var c3 = gfx_canvas_new(400, 100, gfx_rgb(255,255,255));
    ui_render(&ui, &mut c3);
    var outside = 0; i = 0;
    while i < c3.pixels.len() {
        let x = i % 400; let y = i / 400;
        if c3.pixels[i] != gfx_rgb(238,240,244) && (x < 50 || x >= 130 || y < 10 || y >= 40) { outside = outside + 1; }
        i = i + 1;
    }
    kv(&"ui_button_ink_outside", outside);
    var ui2 = ui_app_new(400, 200);
    let uc = ui_add_checkbox(&mut ui2, 10, 10, 80, 24, &"a very long checkbox label here", false);
    var c4 = gfx_canvas_new(400, 100, gfx_rgb(255,255,255));
    ui_render(&ui2, &mut c4);
    let b4 = ink_box(&c4, gfx_rgb(238,240,244));
    kv(&"ui_checkbox_maxx", b4.2);
    // UI slider narrow
    var ui4 = ui_app_new(400, 200);
    let usl = ui_add_slider(&mut ui4, 50, 10, 10, 30, 100);
    var c6 = gfx_canvas_new(400, 100, gfx_rgb(255,255,255));
    ui_render(&ui4, &mut c6);
    let b6 = ink_box(&c6, gfx_rgb(238,240,244));
    kv(&"ui_slider_minx", b6.0); kv(&"ui_slider_maxx", b6.2);
    ui_slider_set_from_x(&mut ui4, usl, 59);
    kv(&"ui_slider_narrow_value", ui_get_value(&ui4, usl));
    kv(&"ui_cr_wrap_count", ui_wrap_text(&"a\rb", 10).len());
    kv(&"ui_crlf_wrap_count", ui_wrap_text(&"a\r\nb", 10).len());
    // vlist label overflow
    var heights: List<Int> = [20, 20, 20, 20];
    var vl = ui_vlist_new(&heights, 40, 1);
    var labels: List<String> = ["a very long row label here", "b", "c", "d"];
    var c7 = gfx_canvas_new(200, 100, gfx_rgb(255,255,255));
    let drawn = ui_vlist_render(&vl, &mut c7, 10, 10, 50, &labels, gfx_rgb(0,0,0), gfx_rgb(255,255,255), gfx_rgb(255,255,255));
    kv(&"vlist_drawn", drawn);
    let b7 = ink_box(&c7, gfx_rgb(255,255,255));
    kv(&"vlist_ink_maxx", b7.2); kv(&"vlist_ink_maxy", b7.3);
    println("PROBE56C DONE");
    return 0;
}
'''

EXPECT = {
    "drawimage_opaque_px": 0,
    "drawrect_maxx": 29, "drawrect_maxy": 19, "drawrect_ink": 200,
    "bidi_nbsp": 10, "bidi_nnbsp": 10, "bidi_ar_permille": 8,
    "bidi_em_space": 6, "bidi_ar_comma": 10,
    "mirror_ff5f": 65376, "mirror_fe59": 65114,
    "cluster_zwnj_mark": 3, "cluster_virama_space": 2,
    "cluster_zwj_space": 2, "cluster_hangul_vt": 2,
    "cluster_hangul_ll": 2, "cluster_hangul_lvt_t": 2,
    "cr_wrap_count": 2, "crlf_wrap_count": 2,
    "cr_measure": 5, "a_measure": 5,
    "cr_height": 26, "crlf_height": 26,
    "stack_measure_w": 90, "stack_measure_h": 60,
    "stack_child_x": 20, "stack_child_y": 20,
    "stack_child_w": 160,
    "rtl_align_start_x": 150, "rtl_align_end_x": 0,
    "tabbar_h_fs2": 76, "tab_h_fs2": 76, "tabbar_h_fs1": 64,
    "rtl_menu_btn_x": 260, "rtl_menu_x": 120, "rtl_menu_w": 220,
    "tail_overflow": 0,
    "ui_button_ink_outside": 0,
    "ui_slider_minx": 50, "ui_slider_maxx": 59,
    "ui_slider_narrow_value": 100,
    "ui_cr_wrap_count": 2, "ui_crlf_wrap_count": 2,
    "vlist_drawn": 2,
}
RANGES = {
    "ui_checkbox_maxx": (0, 89),
    "tip_bottom": (0, 50),
    "vlist_ink_maxx": (0, 59),
    "vlist_ink_maxy": (0, 49),
}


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
        probe = pathlib.Path(td) / "probe56c.yev"
        probe.write_text(PROBE.replace(
            "MUI_PATH", str(ROOT / "std" / "mobile_ui.yev")).replace(
            "UI_PATH", str(ROOT / "std" / "ui.yev")))
        exe = pathlib.Path(td) / "probe56c"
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
            check("probe done", "PROBE56C DONE" in out)
            check("nbsp digit groups stay in order",
                  "nbsp_order=1,2,3,4,5,0," in out)
            check("arabic-indic range reverses",
                  "an_es_order=2,1,0," in out)
            check("cr wrap first line", "cr_wrap_first=a" in out)
            check("bidi classes match constants",
                  got.get("bidi_nbsp") == got.get("bidi_cs_const")
                  and got.get("bidi_ar_permille")
                  == got.get("bidi_et_const")
                  and got.get("bidi_em_space")
                  == got.get("bidi_ws_const")
                  and got.get("bidi_ar_question")
                  == got.get("bidi_al_const")
                  and got.get("bidi_ar_decimal")
                  == got.get("bidi_an_const"))
            check("mui cr height is two lines",
                  got.get("mui_cr_height", [0])[0]
                  == 2 * got.get("mui_body_line", [0])[0])
            for k, want in EXPECT.items():
                check(f"{k} == {want}",
                      got.get(k, [None])[0] == want)
            for k, (lo, hi) in RANGES.items():
                v = got.get(k, [None])[0]
                check(f"{k} in [{lo},{hi}] (got {v})",
                      v is not None and lo <= v <= hi)
else:
    print("skip - yevc not built")

print(f"closure56-c checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
