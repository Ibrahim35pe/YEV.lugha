#!/usr/bin/env python3
"""Closure pass check: yev.ui (20.12) + yev.graphics (20.13) +
UI/Layout/Rendering/Input engines (spec ch. 18/19, Mobile 3.2/5.1).

Enumerates every catalog component/type/function/property/event,
probes the implementation, and compares against independent Python
references (math/colorsys/matrix geometry/flexbox algorithm/text
operations). Ends with an outside-developer trial that builds an
Arabic notes app scene with only the catalog surface and renders
it to a real PPM image, verified pixel-wise in Python.

Window/GPU/device proof is deferred to the phone stage by design;
everything here is the logic/decision layer on this machine.
"""
import colorsys
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = ROOT / "target" / "debug" / "yevc"
REF = [0]


def run(cmd, timeout=180, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True,
                       timeout=timeout, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-6000:])
        print(r.stderr[-6000:])
        sys.exit(1)
    return r.stdout


def exact(name, got, want):
    REF[0] += 1
    if got != want:
        print(f"REF MISMATCH {name}: yev={got!r} reference={want!r}")
        sys.exit(1)


def near(name, got, want, tol):
    REF[0] += 1
    if abs(got - want) > tol:
        print(f"REF MISMATCH {name}: yev={got!r} reference={want!r} "
              f"tol={tol}")
        sys.exit(1)


PROBE = r'''
import "MUI_PATH";
import "G3_PATH";

fn kv(k: &String, v: Int) -> Unit {
    println(k + "=" + to_string(v));
}
fn kvs(k: &String, v: &String) -> Unit {
    println(k + "=" + v);
}

fn main() -> Int {
    // ---- trig ----
    var deg = 0;
    while deg < 360 {
        kv(&("sin_" + to_string(deg)), gfx_sin_milli(deg * 1000));
        kv(&("cos_" + to_string(deg)), gfx_cos_milli(deg * 1000));
        deg = deg + 15;
    }
    // ---- color ----
    match gfx_color_parse_hex(&"#1e88e5") {
        Some(c) => {
            kv(&"hex_r", c.r);
            kv(&"hex_g", c.g);
            kv(&"hex_b", c.b);
            kvs(&"hex_roundtrip", &gfx_color_to_hex(&c));
        },
        None => kv(&"hex_r", 0 - 1),
    };
    match gfx_color_parse_hex(&"#zzz") {
        Some(c) => kv(&"hex_bad", 1),
        None => kv(&"hex_bad", 0),
    };
    let hsl = gfx_color_hsl(210000, 800, 500);
    kv(&"hsl_r", hsl.r);
    kv(&"hsl_g", hsl.g);
    kv(&"hsl_b", hsl.b);
    let back = gfx_color_to_hsl(&hsl);
    kv(&"hsl_back_h", back.0);
    kv(&"hsl_back_s", back.1);
    kv(&"hsl_back_l", back.2);
    // ---- transform ----
    let t = gfx_transform_compose(
        &gfx_transform_translate(10, 20),
        &gfx_transform_compose(&gfx_transform_rotate(90000),
                               &gfx_transform_scale(2000, 500)));
    let p = gfx_transform_apply(&t, 10, 10);
    kv(&"tf_x", p.0);
    kv(&"tf_y", p.1);
    match gfx_transform_invert(&t) {
        Some(inv) => {
            let q = gfx_transform_apply(&inv, p.0, p.1);
            kv(&"tf_inv_x", q.0);
            kv(&"tf_inv_y", q.1);
        },
        None => kv(&"tf_inv_x", 0 - 999),
    };
    match gfx_transform_invert(&gfx_transform_scale(0, 1000)) {
        Some(inv) => kv(&"tf_singular", 1),
        None => kv(&"tf_singular", 0),
    };
    // ---- path ----
    var path = gfx_path_new();
    gfx_path_move_to(&mut path, 0, 0);
    gfx_path_line_to(&mut path, 100, 0);
    gfx_path_line_to(&mut path, 100, 50);
    gfx_path_line_to(&mut path, 0, 50);
    gfx_path_close(&mut path);
    let bounds = gfx_path_bounds(&path);
    kv(&"path_bx", bounds.0);
    kv(&"path_by", bounds.1);
    kv(&"path_bw", bounds.2);
    kv(&"path_bh", bounds.3);
    kv(&"path_len", gfx_path_length(&path));
    kv(&"path_in", if gfx_path_contains(&path, 50, 25,
                                        GFX_FILL_NONZERO) { 1 }
        else { 0 });
    kv(&"path_out", if gfx_path_contains(&path, 150, 25,
                                         GFX_FILL_NONZERO) { 1 }
        else { 0 });
    // Donut: outer + inner same winding.
    var donut = gfx_path_new();
    gfx_path_rect(&mut donut, 0, 0, 100, 100);
    gfx_path_rect(&mut donut, 25, 25, 50, 50);
    kv(&"donut_nonzero", if gfx_path_contains(&donut, 50, 50,
                                              GFX_FILL_NONZERO) { 1 }
        else { 0 });
    kv(&"donut_evenodd", if gfx_path_contains(&donut, 50, 50,
                                              GFX_FILL_EVEN_ODD) { 1 }
        else { 0 });
    kv(&"donut_ring", if gfx_path_contains(&donut, 10, 10,
                                           GFX_FILL_EVEN_ODD) { 1 }
        else { 0 });
    var curve = gfx_path_new();
    gfx_path_move_to(&mut curve, 0, 0);
    gfx_path_cubic_to(&mut curve, 0, 100, 100, 100, 100, 0);
    kv(&"curve_len", gfx_path_length(&curve));
    // ---- gradient / brush / shader ----
    var grad = gfx_gradient_linear(0, 0, 100, 0);
    gfx_gradient_add_stop(&mut grad, 1000, GFX_BLUE, 255);
    gfx_gradient_add_stop(&mut grad, 0, GFX_RED, 255);
    gfx_gradient_add_stop(&mut grad, 500, GFX_GREEN, 128);
    let s0 = gfx_gradient_sample(&grad, 0);
    let s1 = gfx_gradient_sample(&grad, 250);
    let s2 = gfx_gradient_sample(&grad, 1000);
    kv(&"grad_0", s0.0);
    kv(&"grad_250", s1.0);
    kv(&"grad_250_a", s1.1);
    kv(&"grad_1000", s2.0);
    kv(&"grad_t", gfx_gradient_t_at(&grad, 25, 999));
    var radial = gfx_gradient_radial(50, 50, 50);
    kv(&"radial_t", gfx_gradient_t_at(&radial, 80, 90));
    let shader = createShader(GFX_SHADER_CHECKER, GFX_BLACK,
                              GFX_WHITE, 10);
    kv(&"checker_00", gfx_shader_sample(&shader, 5, 5).0);
    kv(&"checker_10", gfx_shader_sample(&shader, 15, 5).0);
    kv(&"checker_neg", gfx_shader_sample(&shader, 0 - 5, 5).0);
    // ---- bitmap sampling ----
    var bmp_canvas = gfx_canvas_new(2, 2, GFX_BLACK);
    bmp_canvas.set_pixel(0, 0, GFX_RED);
    bmp_canvas.set_pixel(1, 0, GFX_GREEN);
    bmp_canvas.set_pixel(0, 1, GFX_BLUE);
    bmp_canvas.set_pixel(1, 1, GFX_WHITE);
    let bmp = gfx_bitmap_from_canvas(bmp_canvas);
    kv(&"bmp_nearest", gfx_bitmap_sample(&bmp, 0, 0, GFX_WRAP_CLAMP,
                                         GFX_FILTER_NEAREST).0);
    kv(&"bmp_bilinear", gfx_bitmap_sample(&bmp, 500, 500,
                                          GFX_WRAP_CLAMP,
                                          GFX_FILTER_BILINEAR).0);
    kv(&"bmp_repeat", gfx_bitmap_sample(&bmp, 2000, 0,
                                        GFX_WRAP_REPEAT,
                                        GFX_FILTER_NEAREST).0);
    kv(&"bmp_mirror", gfx_bitmap_sample(&bmp, 2000, 0,
                                        GFX_WRAP_MIRROR,
                                        GFX_FILTER_NEAREST).0);
    kv(&"bmp_clamp", gfx_bitmap_sample(&bmp, 5000, 0, GFX_WRAP_CLAMP,
                                       GFX_FILTER_NEAREST).0);
    // ---- context, clip, frame ----
    var ctx = gfx_context_new(100, 80, GFX_WHITE);
    kv(&"frame_begin", if beginFrame(&mut ctx, 0) { 1 } else { 0 });
    kv(&"frame_rebegin", if beginFrame(&mut ctx, 1) { 1 } else { 0 });
    ctx.paint = gfx_paint_new(GFX_RED);
    drawRect(&mut ctx, 10, 10, 20, 10);
    gfx_context_save(&mut ctx);
    gfx_context_clip_rect(&mut ctx, 0, 0, 15, 80);
    ctx.paint = gfx_paint_new(GFX_BLUE);
    drawRect(&mut ctx, 10, 30, 20, 10);
    let restored = gfx_context_restore(&mut ctx);
    kv(&"ctx_restore", if restored { 1 } else { 0 });
    kv(&"ctx_px_red", ctx.canvas.get_pixel(15, 15));
    kv(&"ctx_px_clip_in", ctx.canvas.get_pixel(12, 35));
    kv(&"ctx_px_clip_out", ctx.canvas.get_pixel(20, 35));
    kv(&"frame_dur", endFrame(&mut ctx, 40));
    kv(&"frame_calls", ctx.stats.draw_calls);
    kv(&"frame_dropped", ctx.stats.dropped);
    kv(&"frame_dirty_w", ctx.stats.dirty.w);
    kv(&"should_render_dirty",
       if gfx_should_render(&ctx.stats, 100, 60, true) { 1 }
       else { 0 });
    kv(&"should_render_clean",
       if gfx_should_render(&ctx.stats, 100, 60, false) { 1 }
       else { 0 });
    // Rotated rect via setTransform.
    var ctx2 = gfx_context_new(100, 100, GFX_WHITE);
    setTransform(&mut ctx2, gfx_transform_compose(
        &gfx_transform_translate(50, 50),
        &gfx_transform_rotate(45000)));
    ctx2.paint = gfx_paint_new(GFX_BLACK);
    drawRect(&mut ctx2, 0 - 20, 0 - 5, 40, 10);
    kv(&"rot_centre", ctx2.canvas.get_pixel(50, 50));
    kv(&"rot_corner", ctx2.canvas.get_pixel(5, 5));
    // AA line coverage.
    var aa = gfx_canvas_new(20, 20, GFX_WHITE);
    gfx_draw_line_aa(&mut aa, 0, 0, 19, 10, GFX_BLACK);
    kv(&"aa_start", aa.get_pixel(0, 0));
    var dark = 0;
    var yy = 0;
    while yy < 20 {
        var xx = 0;
        while xx < 20 {
            if aa.get_pixel(xx, yy) != GFX_WHITE {
                dark = dark + 1;
            }
            xx = xx + 1;
        }
        yy = yy + 1;
    }
    kv(&"aa_dark", dark);
    // Layers + blend modes.
    var base = gfx_canvas_new(4, 4, gfx_rgb(100, 150, 200));
    var layer_canvas = gfx_canvas_new(4, 4, gfx_rgb(200, 100, 50));
    var layer = gfx_layer_new(layer_canvas, 0, 0);
    layer.blend = GFX_BLEND_MULTIPLY;
    gfx_composite_layer(&mut base, &layer);
    kv(&"blend_multiply", base.get_pixel(0, 0));
    var base2 = gfx_canvas_new(4, 4, gfx_rgb(100, 150, 200));
    var layer2 = gfx_layer_new(gfx_canvas_new(4, 4,
                                              gfx_rgb(200, 100, 50)),
                               0, 0);
    layer2.blend = GFX_BLEND_SCREEN;
    layer2.opacity = 128;
    gfx_composite_layer(&mut base2, &layer2);
    kv(&"blend_screen_half", base2.get_pixel(0, 0));
    // Image cache LRU.
    var cache = gfx_image_cache_new(2);
    gfx_image_cache_put(&mut cache, &"a",
                        gfx_bitmap_new(2, 2, GFX_RED, 255));
    gfx_image_cache_put(&mut cache, &"b",
                        gfx_bitmap_new(2, 2, GFX_GREEN, 255));
    kv(&"cache_get_a", gfx_image_cache_get(&mut cache, &"a"));
    gfx_image_cache_put(&mut cache, &"c",
                        gfx_bitmap_new(2, 2, GFX_BLUE, 255));
    kv(&"cache_b_evicted", gfx_image_cache_index(&cache, &"b"));
    kv(&"cache_hits", cache.hits);
    kv(&"cache_misses", cache.misses);
    // Huge shapes are bounded by the canvas (closure defect).
    var huge = gfx_canvas_new(32, 32, GFX_BLACK);
    huge.fill_circle(16, 16, 100000000, GFX_RED);
    huge.fill_triangle(0 - 1000000, 0, 1000000, 0, 0, 1000000,
                       GFX_GREEN);
    kv(&"huge_px", huge.get_pixel(16, 16));
    // drawImage + transformed.
    var img = gfx_canvas_new(40, 40, GFX_WHITE);
    drawImage(&mut img, &bmp, 0, 0, 40, 40, 255,
              GFX_FILTER_NEAREST, GFX_WRAP_CLAMP);
    kv(&"img_tl", img.get_pixel(2, 2));
    kv(&"img_br", img.get_pixel(38, 38));
    // Text measure: Arabic counts codepoints.
    kv(&"text_measure_ar", gfx_measure_text_unicode(&"سلام", 1));
    kv(&"text_measure_en", gfx_measure_text_unicode(&"abcd", 1));
    return 0;
}
'''

PROBE2 = r'''
import "MUI_PATH";

fn kv(k: &String, v: Int) -> Unit {
    println(k + "=" + to_string(v));
}
fn kvs(k: &String, v: &String) -> Unit {
    println(k + "=" + v);
}
fn drain(app: &mut MuiApp, prefix: &String) -> Unit {
    var kinds = "";
    var first = true;
    while true {
        match mui_poll_event(app) {
            Some(ev) => {
                if !first {
                    kinds += ",";
                }
                kinds += to_string(ev.kind);
                first = false;
            },
            None => {
                kvs(prefix, &kinds);
                return;
            },
        };
    }
}

fn main() -> Int {
    // ---- catalog kinds exist with names ----
    var app = mui_app_new(360, 640);
    let root = mui_root(&app);
    let scr = mui_screen(&mut app, root, &"Home");
    let comp = mui_component(&mut app, scr, &"Card2");
    let sec = mui_secure_field(&mut app, scr, &"Password", &"");
    let rg = mui_radio_group(&mut app, scr, &"Size", 7);
    let r1 = mui_radio_group_add(&mut app, rg, &"S", true);
    let r2 = mui_radio_group_add(&mut app, rg, &"L", false);
    let table = mui_table(&mut app, scr, 3);
    var ci = 0;
    while ci < 7 {
        let _cell = mui_table_cell(&mut app, table, &"x");
        ci = ci + 1;
    }
    let nav = mui_navigation_stack(&mut app, scr);
    let nav_a = mui_screen(&mut app, 0 - 1, &"A");
    let nav_b = mui_screen(&mut app, 0 - 1, &"B");
    mui_clear_events(&mut app);
    let _p1 = mui_nav_push(&mut app, nav, nav_a);
    let _p2 = mui_nav_push(&mut app, nav, nav_b);
    kv(&"nav_depth", mui_nav_depth(&app, nav));
    kv(&"nav_top_is_b", if mui_nav_top(&app, nav) == nav_b { 1 }
        else { 0 });
    drain(&mut app, &"nav_events");
    kv(&"nav_pop", if mui_nav_pop(&mut app, nav) { 1 } else { 0 });
    kv(&"nav_depth_after", mui_nav_depth(&app, nav));
    kv(&"nav_pop_root", if mui_nav_pop(&mut app, nav) { 1 } else { 0 });
    let tabs = mui_tab_view(&mut app, scr);
    let lv = mui_list_view(&mut app, scr);
    let cnv = mui_canvas_node(&mut app, scr, &"Chart", 200, 100);
    let flow = mui_wrap(&mut app, scr);
    ci = 0;
    while ci < 6 {
        let chip = mui_button(&mut app, flow, &"Chip");
        mui_set_pref_size(&mut app, chip, 100, 40);
        ci = ci + 1;
    }
    let _sp = mui_spacer(&mut app, scr, 12);
    let _dv = mui_divider(&mut app, scr);
    let _rt = mui_rich_text(&mut app, scr, &"Rich");
    let _lb = mui_label_node(&mut app, scr, &"Label");
    let _st = mui_selectable_text(&mut app, scr, &"Select me");
    let picker = mui_picker(&mut app, scr, &"Fruit");
    mui_picker_set_options(&mut app, picker, 3);
    kv(&"picker_ok", if mui_picker_select(&mut app, picker, 2) { 1 }
        else { 0 });
    kv(&"picker_bad", if mui_picker_select(&mut app, picker, 9) { 1 }
        else { 0 });
    kv(&"picker_value", mui_get_value(&app, picker));
    let _ga = mui_gesture_area(&mut app, scr, &"Swipe");
    let drag_src = mui_drag_area(&mut app, scr, &"Drag me");
    let drop_zone = mui_drop_zone(&mut app, scr, &"Drop here");
    let _cm = mui_context_menu(&mut app, 0 - 1);
    let _tt = mui_tooltip(&mut app, 0 - 1, &"Hint");
    let _route = mui_route(&mut app, scr, &"/home");
    let _panel = mui_panel(&mut app, scr);
    let _coll = mui_collection(&mut app, scr, 2);
    let _sb = mui_status_bar(&mut app, scr, &"9:41");
    let _ka = mui_keyboard_avoidance(&mut app, scr);
    let _win = mui_window(&mut app, scr, &"Win");
    let _vid = mui_video_node(&mut app, scr, &"Video", 320, 180);
    let _map = mui_map_view(&mut app, scr, &"Map", 320, 200);
    let sheet = mui_sheet(&mut app, 0 - 1, &"Sheet");
    kvs(&"kind_screen", &mui_kind_name(MUI_SCREEN));
    kvs(&"kind_secure", &mui_kind_name(MUI_SECURE_FIELD));
    kvs(&"kind_table", &mui_kind_name(MUI_TABLE));
    kvs(&"kind_navstack", &mui_kind_name(MUI_NAVIGATION_STACK));
    kvs(&"kind_canvas", &mui_kind_name(MUI_CANVAS_NODE));
    kv(&"table_rows", mui_table_rows(&app, table));
    kv(&"radio_selected", mui_selected_radio(&app, 7));
    kv(&"radio_r1", r1);
    kv(&"radio_r2", r2);
    // Style properties: margin/min/max/aspect.
    mui_set_margin(&mut app, sec, 16, 8, 16, 8);
    mui_set_min_size(&mut app, cnv, 0, 150);
    let aspect_node = mui_canvas_node(&mut app, scr, &"Wide", 200, 0);
    mui_set_aspect_ratio(&mut app, aspect_node, 2000);
    mui_layout(&mut app);
    kv(&"sec_x", mui_get_x(&app, sec));
    kv(&"sec_w", mui_get_w(&app, sec));
    kv(&"canvas_h_min", mui_get_h(&app, cnv));
    kv(&"aspect_h", mui_get_h(&app, aspect_node));
    kv(&"wrap_h", mui_get_h(&app, flow));
    kv(&"comp_exists", if mui_exists(&app, comp) { 1 } else { 0 });
    kv(&"tabs_exists", if mui_exists(&app, tabs) { 1 } else { 0 });
    kv(&"lv_exists", if mui_exists(&app, lv) { 1 } else { 0 });
    // Sheet opens as modal and traps focus.
    let sheet_btn = mui_button(&mut app, sheet, &"Done");
    mui_open(&mut app, sheet);
    kv(&"sheet_focus", mui_focused(&app));
    kv(&"sheet_btn", sheet_btn);
    mui_focus_next(&mut app);
    kv(&"sheet_focus_trapped", mui_focused(&app));
    mui_close(&mut app, sheet);
    // ---- lifecycle ----
    var lc = mui_lifecycle_new();
    kv(&"lc_resume_early",
       if mui_lifecycle_move(&mut lc, MUI_LIFECYCLE_RESUMED) { 1 }
       else { 0 });
    let _a = mui_lifecycle_move(&mut lc, MUI_LIFECYCLE_STARTED);
    let _b = mui_lifecycle_move(&mut lc, MUI_LIFECYCLE_RESUMED);
    let _c = mui_lifecycle_move(&mut lc, MUI_LIFECYCLE_PAUSED);
    let _d = mui_lifecycle_move(&mut lc, MUI_LIFECYCLE_STOPPED);
    let _e = mui_lifecycle_move(&mut lc, MUI_LIFECYCLE_DESTROYED);
    kv(&"lc_state", lc.state);
    kv(&"lc_transitions", lc.transitions);
    kv(&"lc_resurrect",
       if mui_lifecycle_move(&mut lc, MUI_LIFECYCLE_STARTED) { 1 }
       else { 0 });
    // ---- high contrast + render mode decision ----
    mui_set_high_contrast(&mut app, true);
    kv(&"hc_bg", app.scheme.background);
    kv(&"hc_fg", app.scheme.on_background);
    kv(&"hc_contrast_ok", if mui_theme_contrast_ok(&app) { 1 }
        else { 0 });
    mui_set_high_contrast(&mut app, false);
    kv(&"mode_secure", mui_render_mode_for(MUI_SECURE_FIELD, true,
                                           false));
    kv(&"mode_canvas", mui_render_mode_for(MUI_CANVAS_NODE, false,
                                           false));
    kv(&"mode_button_a11y", mui_render_mode_for(MUI_BUTTON, true,
                                                false));
    kv(&"mode_button_pixels", mui_render_mode_for(MUI_BUTTON, true,
                                                  true));
    // ---- input: Arabic typing, editor, slider RTL ----
    var app2 = mui_app_new(360, 640);
    let root2 = mui_root(&app2);
    let field = mui_input(&mut app2, root2, &"Name", &"");
    mui_layout(&mut app2);
    mui_set_focus(&mut app2, field);
    mui_type_text(&mut app2, &"ab سلام");
    kvs(&"typed", &mui_get_text(&app2, field));
    mui_key(&mut app2, MUI_KEY_BACKSPACE);
    kvs(&"typed_bs", &mui_get_text(&app2, field));
    mui_set_focus(&mut app2, 9999);
    kv(&"ghost_focus", mui_focused(&app2));
    var ed = mui_editor_new(&"hello world");
    mui_editor_move(&mut ed, 0 - 5, false);
    mui_editor_insert(&mut ed, &"big ");
    kvs(&"editor_text", &ed.text);
    kv(&"editor_cursor", ed.cursor);
    kv(&"editor_word_left", mui_editor_word_left(&ed));
    ed.anchor = 0;
    ed.cursor = 5;
    kvs(&"editor_selected", &mui_editor_selected_text(&ed));
    mui_editor_backspace(&mut ed);
    kvs(&"editor_after_del", &ed.text);
    var app3 = mui_app_new(360, 640);
    mui_set_rtl(&mut app3, true);
    let root3 = mui_root(&app3);
    let sl = mui_slider(&mut app3, root3, &"Vol", 0, 100, 0);
    mui_layout(&mut app3);
    mui_slider_set_from_x(&mut app3, sl,
                          mui_get_x(&app3, sl) + mui_get_w(&app3, sl)
                              - 1);
    kv(&"slider_rtl_right", mui_get_value(&app3, sl));
    mui_slider_set_from_x(&mut app3, sl, mui_get_x(&app3, sl));
    kv(&"slider_rtl_left", mui_get_value(&app3, sl));
    // ---- pinch / drag / wheel / shortcut / controller ----
    let pinch = mui_pinch_recognize(0, 0, 100, 0, 0, 0, 200, 0);
    kv(&"pinch_scale", pinch.scale_mille);
    kv(&"pinch_rot0", pinch.rotation_milli_deg);
    let pinch2 = mui_pinch_recognize(0, 0, 100, 0, 0, 0, 0, 100);
    kv(&"pinch_rot90", pinch2.rotation_milli_deg);
    var app4 = mui_app_new(360, 640);
    let root4 = mui_root(&app4);
    let src = mui_drag_area(&mut app4, root4, &"Item");
    mui_set_pref_size(&mut app4, src, 100, 60);
    let zone = mui_drop_zone(&mut app4, root4, &"Zone");
    mui_set_pref_size(&mut app4, zone, 200, 100);
    let scroll = mui_scroll_view(&mut app4, root4);
    mui_set_pref_size(&mut app4, scroll, 360, 200);
    ci = 0;
    while ci < 20 {
        let _row = mui_text(&mut app4, scroll, &"Row");
        ci = ci + 1;
    }
    mui_layout(&mut app4);
    mui_clear_events(&mut app4);
    var session = mui_drag_start(&mut app4, src, 10, 10);
    let zone_cx = mui_get_x(&app4, zone) + mui_get_w(&app4, zone) / 2;
    let zone_cy = mui_get_y(&app4, zone) + mui_get_h(&app4, zone) / 2;
    let dropped = mui_drag_drop(&mut app4, &mut session, zone_cx,
                                zone_cy);
    kv(&"drop_target_is_zone", if dropped == zone { 1 } else { 0 });
    drain(&mut app4, &"drag_events");
    let wheel_target = mui_wheel(&mut app4, 180,
                                 mui_get_y(&app4, scroll) + 50, 120);
    kv(&"wheel_target_is_scroll",
       if wheel_target == scroll { 1 } else { 0 });
    kv(&"wheel_scroll", mui_get_scroll(&app4, scroll));
    var shortcuts: List<MuiShortcut> = [];
    shortcuts.push(MuiShortcut {
        modifiers: MUI_MOD_CTRL, key: 115, action: 42
    });
    kv(&"shortcut_hit", mui_shortcut_match(&shortcuts, MUI_MOD_CTRL,
                                           115));
    kv(&"shortcut_miss", mui_shortcut_match(&shortcuts, MUI_MOD_ALT,
                                            115));
    // Directional focus + controller.
    var app5 = mui_app_new(360, 640);
    let root5 = mui_root(&app5);
    let row5 = mui_row(&mut app5, root5);
    let b_left = mui_button(&mut app5, row5, &"Left");
    let b_right = mui_button(&mut app5, row5, &"Right");
    mui_layout(&mut app5);
    mui_set_focus(&mut app5, b_left);
    kv(&"focus_right", mui_focus_direction(&mut app5, MUI_PAD_RIGHT));
    kv(&"b_right", b_right);
    kv(&"pad_left", mui_controller_button(&mut app5, MUI_PAD_LEFT));
    kv(&"b_left", b_left);
    // ---- flex / grid solvers ----
    let sizes = mui_flex_resolve(&[100, 100, 100], &[1, 2, 0],
                                 &[1, 1, 1], 600, 0);
    kv(&"flex_grow_0", sizes[0]);
    kv(&"flex_grow_1", sizes[1]);
    kv(&"flex_grow_2", sizes[2]);
    let shrunk = mui_flex_resolve(&[200, 100], &[0, 0], &[1, 1],
                                  240, 0);
    kv(&"flex_shrink_0", shrunk[0]);
    kv(&"flex_shrink_1", shrunk[1]);
    let tracks = mui_grid_tracks(&[80, 0 - 1, 0 - 2], 380, 10);
    kv(&"track_0", tracks[0]);
    kv(&"track_1", tracks[1]);
    kv(&"track_2", tracks[2]);
    // ---- reconciliation ----
    var old: List<MuiDesc> = [];
    old.push(mui_desc(&"root", MUI_COLUMN, &"", 0 - 1));
    old.push(mui_desc(&"title", MUI_TEXT, &"Hello", 0));
    old.push(mui_desc(&"btn", MUI_BUTTON, &"Go", 0));
    old.push(mui_desc(&"gone", MUI_TEXT, &"Old", 0));
    var new: List<MuiDesc> = [];
    new.push(mui_desc(&"root", MUI_COLUMN, &"", 0 - 1));
    new.push(mui_desc(&"title", MUI_TEXT, &"Hello!", 0));
    new.push(mui_desc(&"btn", MUI_BUTTON, &"Go", 0));
    new.push(mui_desc(&"fresh", MUI_TEXT, &"New", 0));
    let patches = mui_reconcile(&old, &new);
    kv(&"patch_count", patches.len());
    var ops = "";
    ci = 0;
    while ci < patches.len() {
        if ci > 0 {
            ops += ",";
        }
        ops += to_string(patches[ci].op) + ":" + patches[ci].key;
        ci = ci + 1;
    }
    kvs(&"patch_ops", &ops);
    let same = mui_reconcile(&old, &old);
    kv(&"patch_same_count", same.len());
    // ---- fling ----
    kv(&"fling_dist", mui_fling_distance(1000, 920));
    kv(&"fling_rest", mui_fling_rest_offset(0, 1000, 300));
    kv(&"overscroll", mui_overscroll(0 - 30, 300));
    return 0;
}
'''

OUTSIDE = r'''
import "MUI_PATH";

// Outside-developer trial: an Arabic notes app built only with the
// catalog surface, rendered to a real PPM image.
fn main() -> Int {
    var app = mui_app_new(390, 844);
    mui_set_rtl(&mut app, true);
    mui_set_density_milli(&mut app, 2000);
    let root = mui_root(&app);
    let bar = mui_app_bar(&mut app, root, &"ملاحظاتي");
    let _add = mui_icon(&mut app, bar, MUI_ICON_ADD, &"Add");
    let search = mui_search_field(&mut app, root, &"ابحث");
    mui_set_margin(&mut app, search, 16, 12, 16, 12);
    let list = mui_list_view(&mut app, root);
    mui_set_flex(&mut app, list, 1);
    let titles: List<String> = ["قائمة التسوق", "أفكار المشروع",
        "موعد الطبيب", "وصفة الكشري"];
    var i = 0;
    while i < titles.len() {
        let card = mui_card(&mut app, list);
        mui_set_margin(&mut app, card, 16, 6, 16, 6);
        mui_set_radius(&mut app, card, 16);
        mui_set_border(&mut app, card, 1, gfx_rgb(203, 213, 225));
        mui_set_shadow(&mut app, card, 0, 2, GFX_BLACK);
        let _t = mui_text_styled(&mut app, card, &titles[i],
                                 MUI_TEXT_TITLE);
        let _s = mui_text(&mut app, card, &"اليوم");
        i = i + 1;
    }
    let fab = mui_button(&mut app, root, &"ملاحظة جديدة");
    mui_set_margin(&mut app, fab, 16, 12, 16, 16);
    mui_set_radius(&mut app, fab, 24);
    mui_layout(&mut app);
    var canvas = gfx_canvas_new(mui_dp_to_px(&app, app.screen_w),
                                mui_dp_to_px(&app, app.screen_h),
                                app.scheme.background);
    mui_render(&mut app, &mut canvas);
    let ok = mui_save_ppm(&canvas, &"OUT_PATH");
    println("outside_saved=" + to_string(ok));
    println("outside_w=" + to_string(canvas.w));
    println("outside_h=" + to_string(canvas.h));
    println("outside_nodes=" + to_string(mui_node_count(&app)));
    return 0;
}
'''


def parse_kv(out):
    data = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            data[k.strip()] = v.rstrip()
    return data


def build_probe(td, name, source):
    src = Path(td) / f"{name}.yev"
    src.write_text(source
                   .replace("MUI_PATH", str(ROOT / "std/mobile_ui.yev"))
                   .replace("G3_PATH", str(ROOT / "std/graphics3d.yev")))
    exe = Path(td) / name
    run([str(YEVC), "build", str(src), "-o", str(exe)])
    return parse_kv(run([str(exe)], timeout=60))


def lerp_color(c1, c2, t_mille):
    # closure48-a: rounded to nearest, half away from start.
    def ch(a, b):
        n = (b - a) * t_mille
        return a + (n + 500) // 1000 if n >= 0 else \
            a - ((-n + 500) // 1000)
    r = ch((c1 >> 16) & 255, (c2 >> 16) & 255)
    g = ch((c1 >> 8) & 255, (c2 >> 8) & 255)
    b = ch(c1 & 255, c2 & 255)
    return (r << 16) | (g << 8) | b


def blend(dst, src, alpha):
    def ch(d, s):
        return (s * alpha + d * (255 - alpha) + 127) // 255
    return (ch((dst >> 16) & 255, (src >> 16) & 255) << 16) \
        | (ch((dst >> 8) & 255, (src >> 8) & 255) << 8) \
        | ch(dst & 255, src & 255)


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env, timeout=600)
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        d = build_probe(td, "probe_gfx", PROBE)
        # trig vs math
        for deg in range(0, 360, 15):
            near(f"sin{deg}", int(d[f"sin_{deg}"]),
                 round(math.sin(math.radians(deg)) * 1000), 2)
            near(f"cos{deg}", int(d[f"cos_{deg}"]),
                 round(math.cos(math.radians(deg)) * 1000), 2)
        exact("hex_r", int(d["hex_r"]), 0x1e)
        exact("hex_g", int(d["hex_g"]), 0x88)
        exact("hex_b", int(d["hex_b"]), 0xe5)
        exact("hex_roundtrip", d["hex_roundtrip"], "#1e88e5")
        exact("hex_bad", int(d["hex_bad"]), 0)
        r, g, b = colorsys.hls_to_rgb(210 / 360, 0.5, 0.8)
        near("hsl_r", int(d["hsl_r"]), round(r * 255), 2)
        near("hsl_g", int(d["hsl_g"]), round(g * 255), 2)
        near("hsl_b", int(d["hsl_b"]), round(b * 255), 2)
        near("hsl_back_h", int(d["hsl_back_h"]), 210000, 3000)
        near("hsl_back_s", int(d["hsl_back_s"]), 800, 30)
        near("hsl_back_l", int(d["hsl_back_l"]), 500, 30)
        # transform: T(10,20) * R(90) * S(2,0.5) applied to (10,10)
        # scale -> (20,5); rotate90 cw -> (-5,20); translate -> (5,40)
        exact("tf_x", int(d["tf_x"]), 5)
        exact("tf_y", int(d["tf_y"]), 40)
        near("tf_inv_x", int(d["tf_inv_x"]), 10, 1)
        near("tf_inv_y", int(d["tf_inv_y"]), 10, 1)
        exact("tf_singular", int(d["tf_singular"]), 0)
        exact("path_bw", int(d["path_bw"]), 100)
        exact("path_bh", int(d["path_bh"]), 50)
        exact("path_len", int(d["path_len"]), 300)
        exact("path_in", int(d["path_in"]), 1)
        exact("path_out", int(d["path_out"]), 0)
        exact("donut_nonzero", int(d["donut_nonzero"]), 1)
        exact("donut_evenodd", int(d["donut_evenodd"]), 0)
        exact("donut_ring", int(d["donut_ring"]), 1)
        # cubic length via numeric integration
        pts = []
        for i in range(1001):
            t = i / 1000
            u = 1 - t
            x = 3 * u * t * t * 100 + t ** 3 * 100
            y = 3 * u * u * t * 100 + 3 * u * t * t * 100
            pts.append((x, y))
        length = sum(math.hypot(pts[i][0] - pts[i - 1][0],
                                pts[i][1] - pts[i - 1][1])
                     for i in range(1, len(pts)))
        near("curve_len", int(d["curve_len"]), length, 3)
        exact("grad_0", int(d["grad_0"]), 0xFF0000)
        # closure48-a premultiplied sample: red a=255 -> green
        # a=128 at local 500 gives (170, 85, 0), alpha 191.
        exact("grad_250", int(d["grad_250"]), 0xAA5500)
        exact("grad_250_a", int(d["grad_250_a"]), 191)
        exact("grad_1000", int(d["grad_1000"]), 0x0000FF)
        exact("grad_t", int(d["grad_t"]), 250)
        exact("radial_t", int(d["radial_t"]),
              int(math.hypot(30, 40)) * 1000 // 50)
        exact("checker_00", int(d["checker_00"]), 0)
        exact("checker_10", int(d["checker_10"]), 0xFFFFFF)
        exact("checker_neg", int(d["checker_neg"]), 0xFFFFFF)
        exact("bmp_nearest", int(d["bmp_nearest"]), 0xFF0000)
        # closure48-a: exact opaque average 127.5 rounds to 128.
        exact("bmp_bilinear", int(d["bmp_bilinear"]), 0x808080)
        exact("bmp_repeat", int(d["bmp_repeat"]), 0xFF0000)
        exact("bmp_mirror", int(d["bmp_mirror"]), 0xFF0000)
        exact("bmp_clamp", int(d["bmp_clamp"]), 0x00FF00)
        exact("frame_begin", int(d["frame_begin"]), 1)
        exact("frame_rebegin", int(d["frame_rebegin"]), 0)
        exact("ctx_restore", int(d["ctx_restore"]), 1)
        exact("ctx_px_red", int(d["ctx_px_red"]), 0xFF0000)
        exact("ctx_px_clip_in", int(d["ctx_px_clip_in"]), 0x0000FF)
        exact("ctx_px_clip_out", int(d["ctx_px_clip_out"]), 0xFFFFFF)
        exact("frame_dur", int(d["frame_dur"]), 40)
        exact("frame_calls", int(d["frame_calls"]), 2)
        exact("frame_dropped", int(d["frame_dropped"]), 1)
        exact("should_render_dirty", int(d["should_render_dirty"]), 1)
        exact("should_render_clean", int(d["should_render_clean"]), 0)
        exact("rot_centre", int(d["rot_centre"]), 0)
        exact("rot_corner", int(d["rot_corner"]), 0xFFFFFF)
        exact("aa_start", int(d["aa_start"]), 0)
        # Wu line: ~2 pixels per column over 20 columns, minus ends
        near("aa_dark", int(d["aa_dark"]), 38, 6)
        mult = ((100 * 200 // 255) << 16) | ((150 * 100 // 255) << 8) \
            | (200 * 50 // 255)
        exact("blend_multiply", int(d["blend_multiply"]), mult)
        screen = ((255 - 155 * 55 // 255) << 16) \
            | ((255 - 105 * 155 // 255) << 8) \
            | (255 - 55 * 205 // 255)
        exact("blend_screen_half", int(d["blend_screen_half"]),
              blend(0x6496C8, screen, 128))
        exact("cache_get_a", int(d["cache_get_a"]), 1)
        exact("cache_b_evicted", int(d["cache_b_evicted"]), -1)
        exact("cache_hits", int(d["cache_hits"]), 1)
        exact("cache_misses", int(d["cache_misses"]), 0)
        exact("huge_px", int(d["huge_px"]), 0x00FF00)
        exact("img_tl", int(d["img_tl"]), 0xFF0000)
        exact("img_br", int(d["img_br"]), 0xFFFFFF)
        exact("text_measure_ar", int(d["text_measure_ar"]), 4 * 8 - 1)
        exact("text_measure_en", int(d["text_measure_en"]), 4 * 6 - 1)

        m = build_probe(td, "probe_mui", PROBE2)
        exact("nav_depth", int(m["nav_depth"]), 2)
        exact("nav_top_is_b", int(m["nav_top_is_b"]), 1)
        # appear A, disappear A, appear B = 17,18,17
        exact("nav_events", m["nav_events"], "17,18,17")
        exact("nav_pop", int(m["nav_pop"]), 1)
        exact("nav_depth_after", int(m["nav_depth_after"]), 1)
        exact("nav_pop_root", int(m["nav_pop_root"]), 0)
        exact("kind_screen", m["kind_screen"], "Screen")
        exact("kind_secure", m["kind_secure"], "SecureField")
        exact("kind_table", m["kind_table"], "Table")
        exact("kind_navstack", m["kind_navstack"], "NavigationStack")
        exact("kind_canvas", m["kind_canvas"], "Canvas")
        exact("table_rows", int(m["table_rows"]), 3)
        exact("radio_selected", int(m["radio_selected"]),
              int(m["radio_r1"]))
        exact("picker_ok", int(m["picker_ok"]), 1)
        exact("picker_bad", int(m["picker_bad"]), 0)
        exact("picker_value", int(m["picker_value"]), 2)
        exact("sec_x", int(m["sec_x"]), 16)
        exact("sec_w", int(m["sec_w"]), 360 - 32)
        exact("canvas_h_min", int(m["canvas_h_min"]), 150)
        exact("aspect_h", int(m["aspect_h"]), 100)
        exact("wrap_h", int(m["wrap_h"]), 88)
        exact("sheet_focus", int(m["sheet_focus"]),
              int(m["sheet_btn"]))
        exact("sheet_focus_trapped", int(m["sheet_focus_trapped"]),
              int(m["sheet_btn"]))
        exact("lc_resume_early", int(m["lc_resume_early"]), 0)
        exact("lc_state", int(m["lc_state"]), 5)
        exact("lc_transitions", int(m["lc_transitions"]), 5)
        exact("lc_resurrect", int(m["lc_resurrect"]), 0)
        exact("hc_bg", int(m["hc_bg"]), 0xFFFFFF)
        exact("hc_fg", int(m["hc_fg"]), 0)
        exact("hc_contrast_ok", int(m["hc_contrast_ok"]), 1)
        exact("mode_secure", int(m["mode_secure"]), 0)
        exact("mode_canvas", int(m["mode_canvas"]), 1)
        exact("mode_button_a11y", int(m["mode_button_a11y"]), 0)
        exact("mode_button_pixels", int(m["mode_button_pixels"]), 1)
        exact("typed", m["typed"], "ab سلام")
        exact("typed_bs", m["typed_bs"], "ab سلا")
        exact("ghost_focus", int(m["ghost_focus"]) >= 0, True)
        exact("editor_text", m["editor_text"], "hello big world")
        exact("editor_cursor", int(m["editor_cursor"]), 10)
        exact("editor_word_left", int(m["editor_word_left"]), 6)
        exact("editor_selected", m["editor_selected"], "hello")
        exact("editor_after_del", m["editor_after_del"],
              " big world")
        exact("slider_rtl_right", int(m["slider_rtl_right"]), 0)
        exact("slider_rtl_left", int(m["slider_rtl_left"]), 100)
        exact("pinch_scale", int(m["pinch_scale"]), 2000)
        exact("pinch_rot0", int(m["pinch_rot0"]), 0)
        exact("pinch_rot90", int(m["pinch_rot90"]), 90000)
        exact("drop_target_is_zone",
              int(m["drop_target_is_zone"]), 1)
        # drag_start=19, drag=20, drop=21
        exact("drag_events", m["drag_events"], "19,20,21")
        exact("wheel_target_is_scroll",
              int(m["wheel_target_is_scroll"]), 1)
        near("wheel_scroll", int(m["wheel_scroll"]), 120, 1)
        exact("shortcut_hit", int(m["shortcut_hit"]), 42)
        exact("shortcut_miss", int(m["shortcut_miss"]), -1)
        exact("focus_right", int(m["focus_right"]),
              int(m["b_right"]))
        exact("pad_left", int(m["pad_left"]), int(m["b_left"]))
        exact("flex_grow_0", int(m["flex_grow_0"]), 200)
        exact("flex_grow_1", int(m["flex_grow_1"]), 300)
        exact("flex_grow_2", int(m["flex_grow_2"]), 100)
        exact("flex_shrink_0", int(m["flex_shrink_0"]), 160)
        exact("flex_shrink_1", int(m["flex_shrink_1"]), 80)
        exact("track_0", int(m["track_0"]), 80)
        exact("track_1", int(m["track_1"]), 93)
        exact("track_2", int(m["track_2"]), 187)
        exact("patch_count", int(m["patch_count"]), 3)
        exact("patch_ops", m["patch_ops"],
              "3:title,1:fresh,2:gone")
        exact("patch_same_count", int(m["patch_same_count"]), 0)
        # fling model in Python (same physics, independent code)
        v, dist, frames = 1000, 0, 0
        while abs(v) > 10 and frames < 600:
            dist += int(v * 16 / 1000)
            v = int(v * 920 / 1000)
            frames += 1
        exact("fling_dist", int(m["fling_dist"]), dist)
        exact("fling_rest", int(m["fling_rest"]), min(dist, 300))
        exact("overscroll", int(m["overscroll"]), -30)

        # Outside trial: Arabic notes app -> real PPM image.
        out_ppm = str(Path(td) / "notes.ppm")
        src = Path(td) / "outside.yev"
        src.write_text(OUTSIDE
                       .replace("MUI_PATH",
                                str(ROOT / "std/mobile_ui.yev"))
                       .replace("OUT_PATH", out_ppm))
        exe = Path(td) / "outside"
        run([str(YEVC), "build", str(src), "-o", str(exe)])
        o = parse_kv(run([str(exe)], timeout=60))
        exact("outside_saved", o["outside_saved"], "true")
        exact("outside_w", int(o["outside_w"]), 780)
        exact("outside_h", int(o["outside_h"]), 1688)
        data = Path(out_ppm).read_bytes()
        header, _, raster = data.partition(b"255\n")
        exact("ppm_header", header, b"P6\n780 1688\n")
        exact("ppm_raster_len", len(raster), 780 * 1688 * 3)
        colors = set()
        non_bg = 0
        bg = bytes([248, 250, 252])
        for i in range(0, len(raster), 3 * 37):
            px = raster[i:i + 3]
            colors.add(px)
            if px != bg:
                non_bg += 1
        REF[0] += 1
        if len(colors) < 8 or non_bg < 100:
            print(f"REF MISMATCH outside scene too blank: "
                  f"{len(colors)} colors, {non_bg} non-bg samples")
            sys.exit(1)
        print(f"outside trial: Arabic notes scene rendered "
              f"780x1688 PPM, {len(colors)} sampled colors, "
              f"{non_bg} non-background samples")
    print(f"check_closure_ui: {REF[0]} REF comparisons PASS")


if __name__ == "__main__":
    main()
