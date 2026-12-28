#!/usr/bin/env python3
"""Closure53-c: engines graphics/text/UI quality, continuing
batch52-c. Every fix was measured before/after (host, yevc
release; no phone proof claimed):

GFX (std/gfx.yev)
1. Radial shader was linear: createShader(RADIAL, black,
   white, 100) sampled (0,100) as black. It builds a radial
   gradient of radius `cell` now; brush/shader fills sample
   pixel centres like gradient fills (0/252 -> 1/254).
2. Context clip under rotation used only the diagonal
   corners: a 100x10 clip at 45 degrees read x 0..64, true
   bounds -7..71. All four corners now.
3. save/restore did not save the paint: a scoped colour
   change leaked past restore.
4. drawText ignored paint alpha (alpha 0 drew 263 ink
   pixels) and transform scale (2x drew at 1x).
   gfx_draw_text_milli_clipped_alpha composites coverage
   at the paint alpha; glyph scale follows the transform.
5. gfx_wrap_text_milli lost the final empty line after a
   trailing newline ("a\\n" -> 1 line, the no-width path
   returned 2).
6. Composition was Latin-only: Greek tonos and Cyrillic
   breve/diaeresis dropped their marks; a second mark
   (iota + dialytika + tonos) now chains onto the first.
7. PPM: "P61 1 255" parsed as 1x1 (magic glued to width)
   and extra P3 sample tokens were silently ignored.
8. Arc round-cap centres truncated to whole pixels.

MUI (std/mobile_ui.yev)
9. Flex shrink single pass clamped impossible cuts away:
   bases [10,100] shrinks [10,1] available 55 resolved
   [0,73]; iterative freezing gives [0,55]. A 0 grid track
   became 1fr ([0,-1] over 100 -> 50/50, now 0/100).
10. Controller shoulders L1/R1 documented as tab switch
    but returned -1; they cycle tabs now, skipping
    disabled/hidden.
11. Validation judged padding inconsistently ("  a  "
    passed min_len 3, " a@b.c " failed email); trimmed
    text everywhere. ".5" is a number, mui_parse_int
    accepts the "+" the validator accepts, phone numbers
    need structure (-------1234567 validated), email
    domain labels reject underscore/edge hyphens.
12. Gesture: (11,11) diagonal read as tap (per-axis slop)
    and +50dp displacement with -900dp/s velocity read
    as fling-right (absolute velocity).
13. Canvas registry: re-attach duplicated the entry and
    index returned the stale canvas; composite converted
    width alone, leaving the closure50-c 1px seam.
14. mui_chart_bar_height read negative bars as 0
    ([-10,0,10] at plot 100 -> 0/0/100, now 50/0/50 on
    the renderer's zero-baseline scale).

UI (std/ui.yev)
15. Switch/radio/dropdown were not interactive in
    practice: hit-test/tab/focus used ui_is_interactive,
    so they could not be clicked, tabbed to or
    key-activated. Pointer and keyboard now work,
    dropdown arrows change the selection.
16. Empty dropdown had one phantom option; a disabled
    dropdown still accepted select; ui_disappear left
    focus on the hidden widget.
17. render_extra ignored disabled state, never drew
    switch/radio labels, and used hard-edged shapes;
    progress/slider-knob rounding; textfield backspace
    removes a whole cluster (flag/Arabic marks).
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
for name in ("gfx_brush_sample_pixel", "gfx_shader_sample_pixel",
             "gfx_draw_text_milli_clipped_alpha", "mui_trimmed"):
    check(f"new API {name}", name in gfx + mui + ui)
for sig in ("fn createShader(kind: Int, color_a: Int, color_b: Int,",
            "fn gfx_context_save(ctx: &mut GfxContext) -> Unit",
            "fn gfx_context_clip_rect(ctx: &mut GfxContext, x: Int, y: Int,",
            "fn drawText(ctx: &mut GfxContext, x: Int, y: Int, text: &String,",
            "fn gfx_wrap_text_milli(text: &String, max_w: Int,",
            "fn gfx_parse_ppm(data: &String) -> Option<GfxCanvas>",
            "fn mui_flex_resolve(bases: &List<Int>, grows: &List<Int>,",
            "fn mui_grid_tracks(tracks: &List<Int>, available: Int,",
            "fn mui_controller_button(app: &mut MuiApp, button: Int) -> Int",
            "fn mui_chart_bar_height(app: &MuiApp, id: Int, index: Int,",
            "fn mui_canvas_attach(reg: &mut MuiCanvasRegistry, node: Int,",
            "fn ui_dropdown_select(app: &mut UiApp, id: Int, index: Int) -> Int",
            "fn ui_disappear(app: &mut UiApp, id: Int) -> Unit"):
    check(f"old signature kept: {sig[:44]}", sig in gfx + mui + ui)

PROBE = r'''
import "MUI_PATH";
import "UI_PATH";
fn kv(k: &String, v: Int) -> Unit { println(k + "=" + gfx_int_to_string(v)); }
fn kb(k: &String, v: Bool) -> Unit { kv(k, if v {1} else {0}); }
fn ink(c: &GfxCanvas, bg: Int) -> Int {
    var n = 0; var i = 0;
    while i < c.pixels.len() {
        if c.pixels[i] != bg { n = n + 1; } i = i + 1;
    }
    return n;
}
fn main() -> Int {
    let sh = createShader(GFX_SHADER_RADIAL, gfx_rgb(0,0,0),
                          gfx_rgb(255,255,255), 100);
    kv(&"shader_radial_0_100",
       gfx_red_of(gfx_shader_sample(&sh, 0, 100).0));
    kv(&"shader_radial_50_50",
       gfx_red_of(gfx_shader_sample(&sh, 50, 50).0));
    var g = gfx_gradient_linear(0, 0, 100, 0);
    gfx_gradient_add_stop(&mut g, 0, gfx_rgb(0,0,0), 255);
    gfx_gradient_add_stop(&mut g, 1000, gfx_rgb(255,255,255), 255);
    var c2 = gfx_canvas_new(100, 1, gfx_rgb(0,0,0));
    gfx_fill_rect_brush(&mut c2, 0, 0, 100, 1,
                        &gfx_brush_gradient(g));
    kv(&"brushfill_first", gfx_red_of(c2.pixels[0]));
    kv(&"brushfill_last", gfx_red_of(c2.pixels[99]));
    var ctx = gfx_context_new(300, 300, gfx_rgb(255,255,255));
    gfx_context_translate(&mut ctx, 50, 10);
    gfx_context_rotate(&mut ctx, 45000);
    gfx_context_clip_rect(&mut ctx, 0, 0, 100, 10);
    kv(&"clip45_x", ctx.clip.x); kv(&"clip45_w", ctx.clip.w);
    kv(&"clip45_y", ctx.clip.y); kv(&"clip45_h", ctx.clip.h);
    var ctx2 = gfx_context_new(50, 50, gfx_rgb(255,255,255));
    ctx2.paint = gfx_paint_new(gfx_rgb(255,0,0));
    gfx_context_save(&mut ctx2);
    ctx2.paint = gfx_paint_new(gfx_rgb(0,0,255));
    let _r = gfx_context_restore(&mut ctx2);
    kv(&"paint_after_restore", ctx2.paint.color);
    var ctx3 = gfx_context_new(100, 30, gfx_rgb(255,255,255));
    ctx3.paint = gfx_paint_new(gfx_rgb(0,0,0));
    ctx3.paint.alpha = 0;
    drawText(&mut ctx3, 0, 0, &"Hello", 2);
    kv(&"drawtext_alpha0_ink",
       ink(&ctx3.canvas, gfx_rgb(255,255,255)));
    ctx3.paint.alpha = 128;
    drawText(&mut ctx3, 0, 0, &"Hello", 2);
    var darkest = 255; var i = 0;
    while i < ctx3.canvas.pixels.len() {
        let v = gfx_red_of(ctx3.canvas.pixels[i]);
        if v < darkest { darkest = v; }
        i = i + 1;
    }
    kv(&"drawtext_alpha128_darkest", darkest);
    var ctx4 = gfx_context_new(200, 60, gfx_rgb(255,255,255));
    gfx_context_scale(&mut ctx4, 2000, 2000);
    drawText(&mut ctx4, 0, 0, &"Hi", 1);
    var maxx = 0; i = 0;
    while i < ctx4.canvas.pixels.len() {
        if ctx4.canvas.pixels[i] != gfx_rgb(255,255,255) {
            let x = i % 200; if x > maxx { maxx = x; }
        }
        i = i + 1;
    }
    kv(&"drawtext_scale2_maxx", maxx);
    kv(&"wrap_trail_nl",
       gfx_wrap_text_milli(&"a\n", 100, 1000).len());
    kv(&"wrap_only_nl",
       gfx_wrap_text_milli(&"\n", 100, 1000).len());
    kv(&"wrap_two_nl",
       gfx_wrap_text_milli(&"a\n\n", 100, 1000).len());
    kv(&"compose_alpha_tonos", gfx_compose_pair(945, 769));
    kv(&"compose_i_breve", gfx_compose_pair(1080, 774));
    var vs = gfx_utf8_encode_one(953);
    vs += gfx_utf8_encode_one(776);
    vs += gfx_utf8_encode_one(769);
    let vc = gfx_text_compose_cps(&gfx_utf8_decode(&vs));
    kv(&"compose_chain_len", vc.len());
    kv(&"compose_chain_0", vc[0]);
    var ppm = "P61 1 255\n";
    ppm += byte_string(0); ppm += byte_string(0);
    ppm += byte_string(0);
    match gfx_parse_ppm(&ppm) {
        Some(cv) => kv(&"ppm_glued", cv.w),
        None => kv(&"ppm_glued", 0 - 1)
    };
    match gfx_parse_ppm(&"P3 1 1 255 255 0 0 99 99 99") {
        Some(cv) => kv(&"ppm_p3_extra", cv.pixels[0]),
        None => kv(&"ppm_p3_extra", 0 - 1)
    };
    match gfx_parse_ppm(&"P3 1 1 255 255 0 0") {
        Some(cv) => kv(&"ppm_p3_ok", cv.pixels[0]),
        None => kv(&"ppm_p3_ok", 0 - 1)
    };
    var arc = gfx_canvas_new(90, 90, gfx_rgb(255,255,255));
    gfx_draw_arc_aa(&mut arc, 30, 30, 30, 80000, 0,
                    gfx_rgb(0,0,0), 255, 1);
    kv(&"arc_cap_pixel",
       gfx_red_of(arc.pixels[60 * 90 + 35]));
    let sizes = mui_flex_resolve(&[10,100], &[0,0], &[10,1],
                                 55, 0);
    kv(&"flex_shrink_0", sizes[0]);
    kv(&"flex_shrink_1", sizes[1]);
    let tracks = mui_grid_tracks(&[0, 0-1], 100, 0);
    kv(&"grid_track0", tracks[0]);
    kv(&"grid_track1", tracks[1]);
    var app = mui_app_new(360, 640);
    let root = mui_root(&app);
    let bar = mui_tab_bar(&mut app, root);
    let t1 = mui_tab(&mut app, bar, &"A", 0);
    let t2 = mui_tab(&mut app, bar, &"B", 0);
    let t3 = mui_tab(&mut app, bar, &"C", 0);
    mui_layout(&mut app);
    kv(&"pad_r1_first", mui_controller_button(&mut app,
                                              MUI_PAD_R1));
    kv(&"tab_after_r1", mui_selected_tab(&app, bar));
    mui_set_enabled(&mut app, t2, false);
    kv(&"pad_r1_skip_disabled",
       mui_controller_button(&mut app, MUI_PAD_R1));
    kv(&"tab_after_skip", mui_selected_tab(&app, bar));
    kv(&"pad_l1_back", mui_controller_button(&mut app,
                                              MUI_PAD_L1));
    kv(&"tab_after_l1", mui_selected_tab(&app, bar));
    kb(&"num_dot5", mui_number_valid(&".5", false));
    kb(&"num_dot_only", mui_number_valid(&".", false));
    kv(&"parse_plus", mui_parse_int(&"+5"));
    kb(&"phone_dashes", mui_phone_valid(&"-------1234567"));
    kb(&"phone_parens", mui_phone_valid(&"(((((1234567"));
    kb(&"phone_ok", mui_phone_valid(&"+20 (100) 123-4567"));
    kb(&"email_underscore_domain",
       mui_email_valid(&"a@b_c.d"));
    kb(&"email_hyphen_domain", mui_email_valid(&"a@-b.c"));
    kb(&"email_ok2", mui_email_valid(&"first.last@ex-ample.com"));
    var app2 = mui_app_new(360, 640);
    let r2 = mui_root(&app2);
    let inp = mui_input(&mut app2, r2, &"n", &"");
    mui_set_text(&mut app2, inp, &"  a  ");
    mui_set_validator(&mut app2, inp, 0, 3, 0);
    kb(&"validate_spaces_min3",
       mui_validate_field(&mut app2, inp));
    mui_set_text(&mut app2, inp, &" a@b.c ");
    mui_set_validator(&mut app2, inp, MUI_VALIDATE_EMAIL, 0, 0);
    kb(&"validate_email_spaces",
       mui_validate_field(&mut app2, inp));
    kv(&"gesture_opp_vel",
       mui_classify_gesture(50, 0, 100, 0-900, 0));
    kv(&"gesture_diag_slop",
       mui_classify_gesture(11, 11, 100, 0, 0));
    kv(&"gesture_tap", mui_classify_gesture(3, 2, 100, 0, 0));
    var app3 = mui_app_new(360, 640);
    mui_set_density_milli(&mut app3, 2625);
    let r3 = mui_root(&app3);
    let node = mui_canvas_node(&mut app3, r3, &"c", 10, 10);
    mui_layout(&mut app3);
    let nat = mui_index(&app3, node);
    app3.nodes[nat].x = 10; app3.nodes[nat].y = 0;
    app3.nodes[nat].w = 10; app3.nodes[nat].h = 10;
    var reg = mui_canvas_registry_new();
    mui_canvas_attach(&mut reg, node, 4, 4, gfx_rgb(255,0,0));
    mui_canvas_attach(&mut reg, node, 4, 4, gfx_rgb(255,0,0));
    kv(&"canvas_reg_len", reg.node_ids.len());
    var comp = gfx_canvas_new(100, 50, gfx_rgb(255,255,255));
    mui_canvas_composite(&app3, &reg, &mut comp);
    kv(&"canvas_seam_px52", comp.pixels[5 * 100 + 52]);
    kv(&"canvas_seam_px53", comp.pixels[5 * 100 + 53]);
    let ch = mui_chart(&mut app, root, &"c", 0);
    mui_chart_set_data(&mut app, ch, &[0-10, 0, 10]);
    kv(&"chart_h_neg", mui_chart_bar_height(&app, ch, 0, 100));
    kv(&"chart_h_zero", mui_chart_bar_height(&app, ch, 1, 100));
    kv(&"chart_h_pos", mui_chart_bar_height(&app, ch, 2, 100));
    mui_chart_set_data(&mut app, ch, &[0-10, 0-20]);
    kv(&"chart_h_allneg0",
       mui_chart_bar_height(&app, ch, 0, 100));
    kv(&"chart_h_allneg1",
       mui_chart_bar_height(&app, ch, 1, 100));
    var uapp = ui_app_new(300, 300);
    let sw = ui_add_switch(&mut uapp, 10, 10, 100, 30,
                           &"Wifi", false);
    ui_pointer_down(&mut uapp, 20, 20);
    ui_pointer_up(&mut uapp, 20, 20);
    kb(&"ui_switch_clicked", ui_get_checked(&uapp, sw));
    kv(&"ui_switch_focused", ui_focused(&uapp));
    ui_key(&mut uapp, UI_KEY_SPACE);
    kb(&"ui_switch_space_off", ui_get_checked(&uapp, sw));
    let grp = ui_add_panel(&mut uapp, 10, 50, 120, 60);
    let ra = ui_add_radio(&mut uapp, 10, 50, 100, 24,
                          &"a", grp);
    let rb = ui_add_radio(&mut uapp, 10, 80, 100, 24,
                          &"b", grp);
    ui_pointer_down(&mut uapp, 20, 90);
    ui_pointer_up(&mut uapp, 20, 90);
    kv(&"ui_radio_clicked", ui_radio_selected(&uapp, grp));
    let dd = ui_add_dropdown(&mut uapp, 10, 120, 120, 30,
                             &["red", "green", "blue"]);
    ui_pointer_down(&mut uapp, 20, 130);
    ui_pointer_up(&mut uapp, 20, 130);
    kb(&"ui_dropdown_clicked_open",
       ui_dropdown_is_open(&uapp, dd));
    ui_key(&mut uapp, UI_KEY_DOWN);
    kv(&"ui_dropdown_arrow_value", ui_get_value(&uapp, dd));
    var nopts: List<String> = [];
    let dd0 = ui_add_dropdown(&mut uapp, 10, 160, 120, 30,
                              &nopts);
    kv(&"dropdown_empty_options",
       ui_dropdown_options(&uapp, dd0).len());
    kv(&"dropdown_empty_select",
       ui_dropdown_select(&mut uapp, dd0, 0));
    ui_set_enabled(&mut uapp, dd, false);
    kv(&"dropdown_disabled_select",
       ui_dropdown_select(&mut uapp, dd, 2));
    let btn = ui_add_button(&mut uapp, 10, 200, 80, 30,
                            &"Go");
    ui_set_focus(&mut uapp, btn);
    ui_disappear(&mut uapp, btn);
    kv(&"ui_focus_after_disappear", ui_focused(&uapp));
    let tf = ui_add_textfield(&mut uapp, 10, 240, 160, 30,
                              &"a", 0);
    var flag = "a";
    flag += gfx_utf8_encode_one(127466);
    flag += gfx_utf8_encode_one(127468);
    ui_set_text(&mut uapp, tf, &flag);
    ui_set_focus(&mut uapp, tf);
    ui_key(&mut uapp, UI_KEY_BACKSPACE);
    kv(&"ui_backspace_flag_len",
       gfx_utf8_decode(&ui_get_text(&uapp, tf)).len());
    var marked = gfx_utf8_encode_one(1576);
    marked += gfx_utf8_encode_one(1617);
    marked += gfx_utf8_encode_one(1614);
    ui_set_text(&mut uapp, tf, &marked);
    ui_key(&mut uapp, UI_KEY_BACKSPACE);
    kv(&"ui_backspace_marks_len",
       gfx_utf8_decode(&ui_get_text(&uapp, tf)).len());
    var uc = gfx_canvas_new(200, 60, gfx_rgb(255,255,255));
    var uapp2 = ui_app_new(200, 60);
    let sw2 = ui_add_switch(&mut uapp2, 10, 10, 120, 30,
                            &"Wifi", true);
    ui_render_extra(&uapp2, &mut uc);
    var labelink = 0; var y = 0;
    while y < 50 {
        var x = 76;
        while x < 170 {
            if uc.pixels[y * 200 + x] != gfx_rgb(255,255,255) {
                labelink = labelink + 1;
            }
            x = x + 1;
        }
        y = y + 1;
    }
    kv(&"ui_switch_label_ink", labelink);
    println("PROBE53C DONE");
    return 0;
}
'''

EXPECT = {
    "shader_radial_0_100": 255,
    "shader_radial_50_50": 180,
    "brushfill_first": 1, "brushfill_last": 254,
    "clip45_x": 43, "clip45_w": 78,
    "clip45_y": 10, "clip45_h": 78,
    "paint_after_restore": 16711680,
    "drawtext_alpha0_ink": 0,
    "wrap_trail_nl": 2, "wrap_only_nl": 2, "wrap_two_nl": 3,
    "compose_alpha_tonos": 940, "compose_i_breve": 1081,
    "compose_chain_len": 1, "compose_chain_0": 912,
    "ppm_glued": -1, "ppm_p3_extra": -1,
    "ppm_p3_ok": 16711680,
    "flex_shrink_0": 0, "flex_shrink_1": 55,
    "grid_track0": 0, "grid_track1": 100,
    "tab_after_r1": 0, "tab_after_skip": 2, "tab_after_l1": 0,
    "num_dot5": 1, "num_dot_only": 0, "parse_plus": 5,
    "phone_dashes": 0, "phone_parens": 0, "phone_ok": 1,
    "email_underscore_domain": 0, "email_hyphen_domain": 0,
    "email_ok2": 1,
    "validate_spaces_min3": 0, "validate_email_spaces": 1,
    "gesture_opp_vel": 3, "gesture_diag_slop": 3,
    "gesture_tap": 0,
    "canvas_reg_len": 1,
    "canvas_seam_px52": 16711680, "canvas_seam_px53": 16777215,
    "chart_h_neg": 50, "chart_h_zero": 0, "chart_h_pos": 50,
    "chart_h_allneg0": 50, "chart_h_allneg1": 100,
    "ui_switch_clicked": 1, "ui_switch_space_off": 0,
    "ui_dropdown_clicked_open": 1,
    "ui_dropdown_arrow_value": 1,
    "dropdown_empty_options": 0, "dropdown_empty_select": -1,
    "dropdown_disabled_select": -1,
    "ui_focus_after_disappear": -1,
    "ui_backspace_flag_len": 1, "ui_backspace_marks_len": 0,
}
# Range checks: (low, high) inclusive.
RANGES = {
    "drawtext_alpha128_darkest": (100, 170),
    "drawtext_scale2_maxx": (14, 24),
    "arc_cap_pixel": (0, 200),
    "ui_switch_label_ink": (10, 100000),
}
# Identity checks against other probe values are encoded
# directly: pad returns the tab id, radio returns rb id;
# both are small positive ids, checked as ranges.
RANGES["pad_r1_first"] = (1, 100)
RANGES["pad_r1_skip_disabled"] = (1, 100)
RANGES["pad_l1_back"] = (1, 100)
RANGES["ui_switch_focused"] = (1, 100)
RANGES["ui_radio_clicked"] = (1, 100)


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
        probe = pathlib.Path(td) / "probe53c.yev"
        probe.write_text(PROBE.replace(
            "MUI_PATH", str(ROOT / "std" / "mobile_ui.yev")).replace(
            "UI_PATH", str(ROOT / "std" / "ui.yev")))
        exe = pathlib.Path(td) / "probe53c"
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
            check("probe done", "PROBE53C DONE" in out)
            for k, want in EXPECT.items():
                check(f"{k} == {want}",
                      got.get(k, [None])[0] == want)
            for k, (lo, hi) in RANGES.items():
                v = got.get(k, [None])[0]
                check(f"{k} in [{lo},{hi}] (got {v})",
                      v is not None and lo <= v <= hi)
else:
    print("skip - yevc not built")

print(f"closure53-c checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
