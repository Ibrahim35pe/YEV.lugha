#!/usr/bin/env python3
"""Closure54-c: engines graphics/text/UI quality, continuing
batch53-c. Every fix was measured before/after (host, fresh
yevc release build from this worktree; no phone proof):

GFX (std/gfx.yev)
1. Gradient circle had a hard aliased rim (0 partial pixels);
   coverage now scales gradient alpha (112 partials).
2. Transformed bitmap bounded by texel centres: 2x2 at 2x
   covered 3x3=9px; extent bounds + pixel-centre inverse
   mapping cover 4x4=16px. drawImage sampled the corner:
   1x1 from black/red/white read black, centre reads red.
3. Hard path fill sampled pixel corners: 10x10 rect path
   filled 121px; pixel centres fill 100px.
4. Dirty bounds ignored stroke width (width-11 line/path
   reported height 1); negative rect/clip mirrored into
   positive geometry (200 ink px); both fixed.
5. Controls and soft hyphen measured/drew as glyphs
   ("a"+BEL 11 vs "a" 5, ink 38 vs 22): BN class, zero
   advance. Taken soft-hyphen wrap breaks emit '-'.
6. Clusters split Hangul LV+trailing jamo, Devanagari
   spacing marks and virama conjuncts; fullwidth digits
   were ON not EN. Empty-rect expand resurrected geometry.

MUI (std/mobile_ui.yev)
7. Disabled ancestor did not disable children: button in a
   disabled card was hit/focused/tapped and drawn full
   strength. mui_is_effectively_enabled everywhere
   (hit/focus/order/activate/key/render/semantics/a11y);
   mui_is_shown keeps scroll-clipped focused fields typing.
8. Navigation/DEL keys inserted codepoints into text;
   backspace deleted one codepoint (flag/marked Arabic).
9. Flex remainder went to last child (33/33/34); largest
   remainder gives 34/33/33 in column and row arrange.
10. App-bar trailing action erased the title (ink 0);
    leading/trailing insets are separate (LTR+RTL ink >800).
11. Lazy visible count ignored scroll phase; slider step
    could not reach max (0..100 step30 -> 90) and range
    shrink left value out of range; disabled radio/tab
    selectable; lifecycle events for missing/repeated
    nodes; tap_node on hidden node; diagonal swipe read
    as tap under per-axis slop.

UI (std/ui.yev)
12. Focus accepted missing/label/disabled widgets;
    activate toggled hidden/disabled widgets; hiding the
    focused widget kept focus. Ancestor-disabled
    switch/dropdown toggled. Navigation keys typed glyphs.
13. Open dropdown options were drawn but not clickable
    (click cleared focus, list stayed open); options are
    hit-testable, dismiss on outside click, flip above
    near the surface bottom, highlight the selection and
    wash when disabled (raw theme colours before).
14. Grid missing ids consumed a cell; slider knob painted
    half outside the widget at min/max; appear/disappear
    repeated events.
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
for name in ("gfx_transform_apply_milli", "gfx_is_spacing_mark",
             "gfx_is_virama", "gfx_wrap_line_string",
             "mui_is_effectively_enabled", "mui_is_shown",
             "ui_dropdown_option_at", "ui_dropdown_list_y",
             "ui_is_descendant_or_self"):
    check(f"new API {name}", name in gfx + mui + ui)
for sig in ("fn gfx_fill_circle_gradient(canvas: &mut GfxCanvas,",
            "fn gfx_draw_bitmap_transformed(canvas: &mut GfxCanvas,",
            "fn drawImage(canvas: &mut GfxCanvas, bitmap: &GfxBitmap,",
            "fn gfx_fill_path(canvas: &mut GfxCanvas, p: &GfxPath,",
            "fn gfx_context_clip_rect(ctx: &mut GfxContext, x: Int, y: Int,",
            "fn drawRect(ctx: &mut GfxContext, x: Int, y: Int,",
            "fn gfx_bidi_class(cp: Int) -> Int",
            "fn gfx_text_cluster_end(cps: &List<Int>, start: Int) -> Int",
            "fn gfx_wrap_text_milli(text: &String, max_w: Int,",
            "fn mui_set_focus(app: &mut MuiApp, id: Int) -> Unit",
            "fn mui_key(app: &mut MuiApp, key: Int) -> Unit",
            "fn mui_select_tab(app: &mut MuiApp, bar_id: Int, index: Int) -> Bool",
            "fn mui_lazy_visible_count(app: &MuiApp, id: Int) -> Int",
            "fn ui_set_focus(app: &mut UiApp, id: Int) -> Unit",
            "fn ui_activate(app: &mut UiApp, id: Int) -> Unit",
            "fn ui_pointer_down(app: &mut UiApp, x: Int, y: Int) -> Unit",
            "fn ui_pointer_up(app: &mut UiApp, x: Int, y: Int) -> Unit",
            "fn ui_dropdown_select(app: &mut UiApp, id: Int, index: Int) -> Int",
            "fn ui_render_extra(app: &UiApp, canvas: &mut GfxCanvas) -> Unit"):
    check(f"old signature kept: {sig[:44]}", sig in gfx + mui + ui)

PROBE = r'''
import "MUI_PATH";
import "UI_PATH";
fn kv(k: &String, v: Int) -> Unit { println(k + "=" + gfx_int_to_string(v)); }
fn kb(k: &String, v: Bool) -> Unit { kv(k, if v {1} else {0}); }
fn ink(c: &GfxCanvas, bg: Int) -> Int {
    var n = 0; var i = 0;
    while i < c.pixels.len() { if c.pixels[i] != bg { n = n + 1; } i = i + 1; }
    return n;
}
fn partials(c: &GfxCanvas, bg: Int, fg: Int) -> Int {
    var n = 0; var i = 0;
    while i < c.pixels.len() {
        if c.pixels[i] != bg && c.pixels[i] != fg { n = n + 1; }
        i = i + 1;
    }
    return n;
}
fn max_x_ink(c: &GfxCanvas, bg: Int) -> Int {
    var m = 0 - 1; var i = 0;
    while i < c.pixels.len() {
        if c.pixels[i] != bg { let x = i % c.w; if x > m { m = x; } }
        i = i + 1;
    }
    return m;
}
fn mui_events(app: &mut MuiApp, kind: Int) -> Int {
    var n = 0; var done = false;
    while !done {
        match mui_poll_event(app) {
            Some(ev) => { if ev.kind == kind { n = n + 1; } },
            None => { done = true; }
        };
    }
    return n;
}
fn ui_events(app: &mut UiApp, kind: Int) -> Int {
    var n = 0; var done = false;
    while !done {
        match ui_poll_event(app) {
            Some(ev) => { if ev.kind == kind { n = n + 1; } },
            None => { done = true; }
        };
    }
    return n;
}
fn main() -> Int {
    // GFX gradient circle
    var g = gfx_gradient_linear(0, 0, 100, 0);
    gfx_gradient_add_stop(&mut g, 0, gfx_rgb(0,0,0), 255);
    gfx_gradient_add_stop(&mut g, 1000, gfx_rgb(0,0,0), 255);
    var c = gfx_canvas_new(61, 61, gfx_rgb(255,255,255));
    gfx_fill_circle_gradient(&mut c, 30, 30, 20, &g);
    kv(&"gfx_grad_circle_ink", ink(&c, gfx_rgb(255,255,255)));
    kv(&"gfx_grad_circle_partials", partials(&c, gfx_rgb(255,255,255), gfx_rgb(0,0,0)));
    // transformed bitmap 2x2 at 2x
    var bmp = gfx_bitmap_new(2, 2, gfx_rgb(255,0,0), 255);
    bmp.canvas.pixels[1] = gfx_rgb(0,0,255);
    bmp.canvas.pixels[2] = gfx_rgb(0,255,0);
    bmp.canvas.pixels[3] = gfx_rgb(255,255,0);
    var c2 = gfx_canvas_new(10, 10, gfx_rgb(255,255,255));
    let ok = gfx_draw_bitmap_transformed(&mut c2, &bmp, &gfx_transform_scale(2000, 2000), 255, GFX_FILTER_NEAREST);
    kb(&"gfx_bitmap_transform_ok", ok);
    kv(&"gfx_bitmap_transform_ink", ink(&c2, gfx_rgb(255,255,255)));
    kv(&"gfx_bitmap_transform_maxx", max_x_ink(&c2, gfx_rgb(255,255,255)));
    kv(&"gfx_bitmap_transform_px3_0", c2.pixels[3]);
    kv(&"gfx_bitmap_transform_px0_3", c2.pixels[30]);
    // drawImage one pixel from 3x1 black/red/white, nearest
    var bmp3 = gfx_bitmap_new(3, 1, gfx_rgb(0,0,0), 255);
    bmp3.canvas.pixels[1] = gfx_rgb(255,0,0);
    bmp3.canvas.pixels[2] = gfx_rgb(255,255,255);
    var c3 = gfx_canvas_new(4, 4, gfx_rgb(0,255,0));
    drawImage(&mut c3, &bmp3, 0, 0, 1, 1, 255, GFX_FILTER_NEAREST, GFX_WRAP_CLAMP);
    kv(&"gfx_drawimage_1px", c3.pixels[0]);
    var c3b = gfx_canvas_new(4, 4, gfx_rgb(0,255,0));
    drawImage(&mut c3b, &bmp3, 0, 0, 1, 1, 255, GFX_FILTER_BILINEAR, GFX_WRAP_REPEAT);
    kv(&"gfx_drawimage_1px_repeat_bilinear", c3b.pixels[0]);
    // dirty bounds thick line/path/circle
    var ctx = gfx_context_new(120, 120, gfx_rgb(255,255,255));
    let _f = beginFrame(&mut ctx, 0);
    ctx.paint = gfx_paint_stroke(gfx_rgb(0,0,0), 11);
    drawLine(&mut ctx, 20, 50, 80, 50);
    kv(&"gfx_dirty_line_x", ctx.stats.dirty.x);
    kv(&"gfx_dirty_line_y", ctx.stats.dirty.y);
    kv(&"gfx_dirty_line_w", ctx.stats.dirty.w);
    kv(&"gfx_dirty_line_h", ctx.stats.dirty.h);
    var ctxp = gfx_context_new(120, 120, gfx_rgb(255,255,255));
    let _fp = beginFrame(&mut ctxp, 0);
    ctxp.paint = gfx_paint_stroke(gfx_rgb(0,0,0), 11);
    var path = gfx_path_new();
    gfx_path_move_to(&mut path, 20, 50);
    gfx_path_line_to(&mut path, 80, 50);
    drawPath(&mut ctxp, &path);
    kv(&"gfx_dirty_path_y", ctxp.stats.dirty.y);
    kv(&"gfx_dirty_path_h", ctxp.stats.dirty.h);
    var ctxc = gfx_context_new(120, 120, gfx_rgb(255,255,255));
    let _fc = beginFrame(&mut ctxc, 0);
    ctxc.paint = gfx_paint_stroke(gfx_rgb(0,0,0), 11);
    drawCircle(&mut ctxc, 60, 60, 20);
    kv(&"gfx_dirty_circle_x", ctxc.stats.dirty.x);
    kv(&"gfx_dirty_circle_w", ctxc.stats.dirty.w);
    // negative context rect / clip
    var ctxn = gfx_context_new(100, 100, gfx_rgb(255,255,255));
    ctxn.paint = gfx_paint_new(gfx_rgb(0,0,0));
    drawRect(&mut ctxn, 50, 50, 0 - 20, 0 - 10);
    kv(&"gfx_negative_rect_ink", ink(&ctxn.canvas, gfx_rgb(255,255,255)));
    var ctxclip = gfx_context_new(100, 100, gfx_rgb(255,255,255));
    gfx_context_clip_rect(&mut ctxclip, 50, 50, 0 - 20, 0 - 10);
    kv(&"gfx_negative_clip_x", ctxclip.clip.x);
    kv(&"gfx_negative_clip_w", ctxclip.clip.w);
    ctxclip.paint = gfx_paint_new(gfx_rgb(0,0,0));
    drawRect(&mut ctxclip, 0, 0, 100, 100);
    kv(&"gfx_negative_clip_ink", ink(&ctxclip.canvas, gfx_rgb(255,255,255)));
    // controls / soft hyphen
    var bell = "a"; bell += gfx_utf8_encode_one(7);
    var esc = "a"; esc += gfx_utf8_encode_one(27);
    var del = "a"; del += gfx_utf8_encode_one(127);
    var shy = "a"; shy += gfx_utf8_encode_one(173); shy += "b";
    kv(&"gfx_measure_a", gfx_measure_text_milli(&"a", 1000));
    kv(&"gfx_measure_a_bell", gfx_measure_text_milli(&bell, 1000));
    kv(&"gfx_measure_a_esc", gfx_measure_text_milli(&esc, 1000));
    kv(&"gfx_measure_a_del", gfx_measure_text_milli(&del, 1000));
    kv(&"gfx_measure_ab", gfx_measure_text_milli(&"ab", 1000));
    kv(&"gfx_measure_a_shy_b", gfx_measure_text_milli(&shy, 1000));
    var ctext = gfx_canvas_new(80, 30, gfx_rgb(255,255,255));
    let _tw = gfx_draw_text_milli(&mut ctext, 0, 0, &bell, gfx_rgb(0,0,0), 1000);
    var conly = gfx_canvas_new(80, 30, gfx_rgb(255,255,255));
    let _tw2 = gfx_draw_text_milli(&mut conly, 0, 0, &"a", gfx_rgb(0,0,0), 1000);
    kv(&"gfx_ink_a_bell", ink(&ctext, gfx_rgb(255,255,255)));
    kv(&"gfx_ink_a", ink(&conly, gfx_rgb(255,255,255)));
    // clusters / bidi
    kv(&"gfx_cluster_hangul_lv_t", gfx_text_cluster_end(&[44032, 4520], 0));
    kv(&"gfx_cluster_devanagari_mc", gfx_text_cluster_end(&[2325, 2366], 0));
    kv(&"gfx_cluster_virama", gfx_text_cluster_end(&[2325, 2381, 2325], 0));
    kv(&"gfx_bidi_fullwidth_digit", gfx_bidi_class(65296));
    kv(&"gfx_combining_mc_2366", if gfx_is_combining_mark(2366) {1} else {0});
    // rect helpers
    let er = gfx_rect_expand(&gfx_rect_new(10, 10, 0, 0), 5);
    kv(&"gfx_rect_expand_empty_w", er.w);
    let ir = gfx_rect_intersect(&gfx_rect_new(10, 20, 5, 5), &gfx_rect_new(30, 40, 5, 5));
    kv(&"gfx_rect_intersect_empty_x", ir.x);
    kv(&"gfx_rect_intersect_empty_y", ir.y);
    // hard path fill geometry
    var cpath = gfx_canvas_new(20, 20, gfx_rgb(255,255,255));
    var rectpath = gfx_path_new();
    gfx_path_move_to(&mut rectpath, 0, 0);
    gfx_path_line_to(&mut rectpath, 10, 0);
    gfx_path_line_to(&mut rectpath, 10, 10);
    gfx_path_line_to(&mut rectpath, 0, 10);
    gfx_path_close(&mut rectpath);
    gfx_fill_path(&mut cpath, &rectpath, gfx_rgb(0,0,0), 255, GFX_FILL_NONZERO);
    kv(&"gfx_fill_path_rect_ink", ink(&cpath, gfx_rgb(255,255,255)));

    // MUI ancestor disabled
    var app = mui_app_new(360, 640);
    let root = mui_root(&app);
    mui_set_padding(&mut app, root, 0); mui_set_gap(&mut app, root, 0);
    let card = mui_card(&mut app, root);
    let btn = mui_button(&mut app, card, &"Go");
    mui_set_enabled(&mut app, card, false);
    mui_layout(&mut app);
    let bx = mui_get_x(&app, btn) + mui_get_w(&app, btn) / 2;
    let by = mui_get_y(&app, btn) + mui_get_h(&app, btn) / 2;
    kv(&"mui_disabled_ancestor_hit", mui_hit_test(&app, bx, by));
    kv(&"mui_disabled_ancestor_btn", btn);
    mui_clear_events(&mut app);
    mui_tap(&mut app, bx, by);
    kv(&"mui_disabled_ancestor_taps", mui_events(&mut app, MUI_EVENT_TAP));
    mui_set_focus(&mut app, btn);
    kv(&"mui_disabled_ancestor_focus", mui_focused(&app));
    let order = mui_focus_order(&app);
    var in_order = 0; var oi = 0;
    while oi < order.len() { if order[oi] == btn { in_order = 1; } oi = oi + 1; }
    kv(&"mui_disabled_ancestor_focus_order", in_order);
    // MUI key nav + cluster backspace
    var app2 = mui_app_new(360, 640);
    let r2 = mui_root(&app2);
    let inp = mui_input(&mut app2, r2, &"n", &"");
    mui_layout(&mut app2);
    mui_set_focus(&mut app2, inp);
    mui_set_text(&mut app2, inp, &"a");
    mui_key(&mut app2, MUI_KEY_LEFT);
    let after_left = mui_get_text(&app2, inp);
    kv(&"mui_key_left_cps", gfx_utf8_decode(&after_left).len());
    if gfx_utf8_decode(&after_left).len() > 1 { kv(&"mui_key_left_last", gfx_utf8_decode(&after_left)[1]); }
    mui_key(&mut app2, 127);
    kv(&"mui_key_del_cps", gfx_utf8_decode(&mui_get_text(&app2, inp)).len());
    var flag = gfx_utf8_encode_one(127466); flag += gfx_utf8_encode_one(127468);
    mui_set_text(&mut app2, inp, &flag);
    mui_key(&mut app2, MUI_KEY_BACKSPACE);
    kv(&"mui_backspace_flag_cps", gfx_utf8_decode(&mui_get_text(&app2, inp)).len());
    var marked = gfx_utf8_encode_one(1576); marked += gfx_utf8_encode_one(1617); marked += gfx_utf8_encode_one(1614);
    mui_set_text(&mut app2, inp, &marked);
    mui_key(&mut app2, MUI_KEY_BACKSPACE);
    kv(&"mui_backspace_marks_cps", gfx_utf8_decode(&mui_get_text(&app2, inp)).len());
    // MUI flex remainder column/row/tab
    var app3 = mui_app_new(100, 100);
    let r3 = mui_root(&app3);
    mui_set_padding(&mut app3, r3, 0); mui_set_gap(&mut app3, r3, 0);
    let s1 = mui_spacer(&mut app3, r3, 1); let s2 = mui_spacer(&mut app3, r3, 1); let s3 = mui_spacer(&mut app3, r3, 1);
    mui_set_flex(&mut app3, s1, 1); mui_set_flex(&mut app3, s2, 1); mui_set_flex(&mut app3, s3, 1);
    mui_layout(&mut app3);
    kv(&"mui_flex_col_0", mui_get_h(&app3, s1));
    kv(&"mui_flex_col_1", mui_get_h(&app3, s2));
    kv(&"mui_flex_col_2", mui_get_h(&app3, s3));
    var app3b = mui_app_new(100, 100);
    let r3b = mui_root(&app3b);
    mui_set_padding(&mut app3b, r3b, 0); mui_set_gap(&mut app3b, r3b, 0);
    let row = mui_row(&mut app3b, r3b);
    mui_set_padding(&mut app3b, row, 0); mui_set_gap(&mut app3b, row, 0); mui_set_pref_size(&mut app3b, row, 100, 20);
    let q1 = mui_spacer(&mut app3b, row, 1); let q2 = mui_spacer(&mut app3b, row, 1); let q3 = mui_spacer(&mut app3b, row, 1);
    mui_set_flex(&mut app3b, q1, 1); mui_set_flex(&mut app3b, q2, 1); mui_set_flex(&mut app3b, q3, 1);
    mui_layout(&mut app3b);
    kv(&"mui_flex_row_0", mui_get_w(&app3b, q1));
    kv(&"mui_flex_row_1", mui_get_w(&app3b, q2));
    kv(&"mui_flex_row_2", mui_get_w(&app3b, q3));
    // MUI app bar trailing action title ink
    var app4 = mui_app_new(360, 200);
    let r4 = mui_root(&app4);
    mui_set_padding(&mut app4, r4, 0); mui_set_gap(&mut app4, r4, 0);
    let bar = mui_app_bar(&mut app4, r4, &"Settings and account");
    mui_set_padding(&mut app4, bar, 0); mui_set_gap(&mut app4, bar, 0);
    let sp = mui_spacer(&mut app4, bar, 1); mui_set_flex(&mut app4, sp, 1);
    let act = mui_button(&mut app4, bar, &"X"); mui_set_pref_size(&mut app4, act, 40, 40);
    mui_layout(&mut app4);
    kv(&"mui_appbar_action_x", mui_get_x(&app4, act));
    var canvas4 = gfx_canvas_new(360, 200, gfx_rgb(255,255,255));
    mui_render(&mut app4, &mut canvas4);
    var title_ink = 0; var yy = 0;
    while yy < 56 { var xx = 0; while xx < 280 {
        let p = canvas4.pixels[yy * 360 + xx];
        if gfx_red_of(p) < 90 && gfx_green_of(p) < 90 && gfx_blue_of(p) < 90 { title_ink = title_ink + 1; }
        xx = xx + 1;
    } yy = yy + 1; }
    kv(&"mui_appbar_trailing_title_ink", title_ink);
    // MUI lazy visible count phase
    var app5 = mui_app_new(360, 640);
    let r5 = mui_root(&app5);
    let lazy = mui_lazy_list(&mut app5, r5, &"l", 10, 100);
    mui_layout(&mut app5);
    let lat = mui_index(&app5, lazy);
    app5.nodes[lat].h = 100; app5.nodes[lat].scroll_y = 50;
    kv(&"mui_lazy_visible_phase", mui_lazy_visible_count(&app5, lazy));
    app5.nodes[lat].scroll_y = 0;
    kv(&"mui_lazy_visible_top", mui_lazy_visible_count(&app5, lazy));
    // MUI slider range/step
    var app6 = mui_app_new(360, 640);
    let r6 = mui_root(&app6);
    let slider = mui_slider(&mut app6, r6, &"s", 0, 100, 100);
    mui_set_range(&mut app6, slider, 0, 100, 30);
    kv(&"mui_slider_after_range_step", mui_get_value(&app6, slider));
    mui_set_value(&mut app6, slider, 100);
    kv(&"mui_slider_set_max_step30", mui_get_value(&app6, slider));
    mui_set_value(&mut app6, slider, 95);
    kv(&"mui_slider_set_95_step30", mui_get_value(&app6, slider));
    mui_set_range(&mut app6, slider, 0, 40, 1);
    kv(&"mui_slider_after_shrink_range", mui_get_value(&app6, slider));
    // MUI select/lifecycle guards
    var app7 = mui_app_new(360, 640);
    let r7 = mui_root(&app7);
    let radio = mui_radio(&mut app7, r7, &"a", 7, false);
    mui_set_enabled(&mut app7, radio, false);
    mui_select_radio(&mut app7, radio);
    kb(&"mui_select_disabled_radio", mui_get_checked(&app7, radio));
    let tabs = mui_tab_bar(&mut app7, r7);
    let tab1 = mui_tab(&mut app7, tabs, &"A", 0);
    let tab2 = mui_tab(&mut app7, tabs, &"B", 0);
    mui_set_enabled(&mut app7, tab2, false);
    mui_clear_events(&mut app7);
    kb(&"mui_select_disabled_tab_ok", mui_select_tab(&mut app7, tabs, 1));
    kv(&"mui_select_disabled_tab_index", mui_selected_tab(&app7, tabs));
    kv(&"mui_select_disabled_tab_events", mui_events(&mut app7, MUI_EVENT_SELECT));
    mui_clear_events(&mut app7);
    mui_appear(&mut app7, 9999);
    mui_disappear(&mut app7, 9999);
    kv(&"mui_lifecycle_missing_events", mui_event_count(&app7));
    mui_clear_events(&mut app7);
    mui_appear(&mut app7, tab1); mui_appear(&mut app7, tab1);
    kv(&"mui_appear_repeat_events", mui_events(&mut app7, MUI_EVENT_APPEAR));
    mui_clear_events(&mut app7);
    mui_disappear(&mut app7, tab1); mui_disappear(&mut app7, tab1);
    kv(&"mui_disappear_repeat_events", mui_events(&mut app7, MUI_EVENT_DISAPPEAR));
    // MUI tap_node hidden + diagonal swipe
    var app8 = mui_app_new(360, 640);
    let r8 = mui_root(&app8);
    let big = mui_button(&mut app8, r8, &"Big");
    mui_set_pref_size(&mut app8, big, 200, 200);
    mui_layout(&mut app8);
    mui_set_visible(&mut app8, big, false);
    kb(&"mui_tap_node_hidden", mui_tap_node(&mut app8, big));
    mui_set_visible(&mut app8, big, true);
    mui_layout(&mut app8);
    mui_clear_events(&mut app8);
    let cx8 = mui_get_x(&app8, big) + 20; let cy8 = mui_get_y(&app8, big) + 20;
    mui_touch_down(&mut app8, cx8, cy8);
    mui_touch_up(&mut app8, cx8 + 34, cy8 + 34);
    kv(&"mui_diagonal_swipe_events", mui_events(&mut app8, MUI_EVENT_SWIPE));
    mui_clear_events(&mut app8);
    mui_touch_down(&mut app8, cx8, cy8);
    mui_touch_up(&mut app8, cx8 + 34, cy8 + 34);
    kv(&"mui_diagonal_tap_events", mui_events(&mut app8, MUI_EVENT_TAP));

    // UI focus/activate guards
    var u = ui_app_new(300, 300);
    let label = ui_add_label(&mut u, 10, 10, 80, 20, &"L");
    ui_clear_events(&mut u);
    ui_set_focus(&mut u, 9999);
    kv(&"ui_focus_missing", ui_focused(&u));
    kv(&"ui_focus_missing_events", ui_events(&mut u, UI_EVENT_FOCUS));
    ui_set_focus(&mut u, label);
    kv(&"ui_focus_label", ui_focused(&u));
    let btnu = ui_add_button(&mut u, 10, 40, 80, 30, &"Go");
    ui_set_enabled(&mut u, btnu, false);
    ui_set_focus(&mut u, btnu);
    kv(&"ui_focus_disabled", ui_focused(&u));
    ui_clear_events(&mut u);
    ui_activate(&mut u, btnu);
    kv(&"ui_activate_disabled_events", ui_events(&mut u, UI_EVENT_CLICK));
    let check = ui_add_checkbox(&mut u, 10, 80, 100, 30, &"C", false);
    ui_set_visible(&mut u, check, false);
    ui_activate(&mut u, check);
    kb(&"ui_activate_hidden_checkbox", ui_get_checked(&u, check));
    ui_set_visible(&mut u, check, true);
    ui_set_focus(&mut u, check);
    ui_set_visible(&mut u, check, false);
    kv(&"ui_focus_after_hide", ui_focused(&u));
    ui_key(&mut u, UI_KEY_SPACE);
    kb(&"ui_key_hidden_checkbox", ui_get_checked(&u, check));
    // UI ancestor disabled switch/radio/dropdown + key insert
    var u2 = ui_app_new(300, 300);
    let panel = ui_add_panel(&mut u2, 0, 0, 200, 200);
    let sw = ui_add_switch(&mut u2, 10, 10, 120, 30, &"Wifi", false);
    ui_set_parent(&mut u2, sw, panel);
    let dd = ui_add_dropdown(&mut u2, 10, 50, 120, 30, &["red", "green", "blue"]);
    ui_set_parent(&mut u2, dd, panel);
    ui_set_enabled(&mut u2, panel, false);
    kb(&"ui_switch_ancestor_toggle", ui_switch_toggle(&mut u2, sw));
    kb(&"ui_switch_ancestor_checked", ui_get_checked(&u2, sw));
    kb(&"ui_dropdown_ancestor_toggle", ui_dropdown_toggle(&mut u2, dd));
    kb(&"ui_dropdown_ancestor_open", ui_dropdown_is_open(&u2, dd));
    let tf = ui_add_textfield(&mut u2, 10, 100, 160, 30, &"a", 0);
    ui_set_focus(&mut u2, tf);
    ui_key(&mut u2, UI_KEY_LEFT);
    let tftext = ui_get_text(&u2, tf);
    kv(&"ui_key_left_cps", gfx_utf8_decode(&tftext).len());
    if gfx_utf8_decode(&tftext).len() > 1 { kv(&"ui_key_left_last", gfx_utf8_decode(&tftext)[1]); }
    ui_key(&mut u2, UI_KEY_HOME);
    kv(&"ui_key_home_cps", gfx_utf8_decode(&ui_get_text(&u2, tf)).len());
    // UI dropdown option click
    var u3 = ui_app_new(300, 300);
    let dd3 = ui_add_dropdown(&mut u3, 10, 10, 120, 30, &["red", "green", "blue"]);
    ui_pointer_down(&mut u3, 20, 20); ui_pointer_up(&mut u3, 20, 20);
    kb(&"ui_dropdown_open_before_option", ui_dropdown_is_open(&u3, dd3));
    ui_pointer_down(&mut u3, 20, 85); ui_pointer_up(&mut u3, 20, 85);
    kv(&"ui_dropdown_option_value", ui_get_value(&u3, dd3));
    kb(&"ui_dropdown_open_after_option", ui_dropdown_is_open(&u3, dd3));
    kv(&"ui_dropdown_focus_after_option", ui_focused(&u3));
    // UI grid missing ids
    var u4 = ui_app_new(300, 300);
    let g1 = ui_add_button(&mut u4, 0, 0, 40, 20, &"1");
    let g2 = ui_add_button(&mut u4, 0, 0, 40, 20, &"2");
    ui_layout_grid(&mut u4, &[g1, 9999, g2], 10, 10, 2, 50, 30, 5);
    kv(&"ui_grid_g1_x", ui_get_x(&u4, g1)); kv(&"ui_grid_g1_y", ui_get_y(&u4, g1));
    kv(&"ui_grid_g2_x", ui_get_x(&u4, g2)); kv(&"ui_grid_g2_y", ui_get_y(&u4, g2));
    // UI disabled dropdown render field colour
    var u5 = ui_app_new(200, 100);
    let dd5 = ui_add_dropdown(&mut u5, 10, 10, 120, 30, &["red", "green"]);
    ui_set_enabled(&mut u5, dd5, false);
    var uc = gfx_canvas_new(200, 100, gfx_rgb(255,255,255));
    ui_render_extra(&u5, &mut uc);
    kv(&"ui_dropdown_disabled_field_px", uc.pixels[11 * 200 + 11]);
    kv(&"ui_dropdown_theme_field", u5.theme_field);
    kv(&"ui_dropdown_disabled_border_px", uc.pixels[10 * 200 + 10]);
    kv(&"ui_dropdown_theme_border", u5.theme_border);

    // soft-hyphen wrap: taken break emits '-', untaken invisible
    var shyword = "abcd"; shyword += gfx_utf8_encode_one(173); shyword += "efgh";
    let shylines = gfx_wrap_text_milli(&shyword, 30, 1000);
    kv(&"gfx_shy_wrap_lines", shylines.len());
    if shylines.len() > 0 {
        kb(&"gfx_shy_wrap_hyphen", shylines[0] == "abcd-");
        kv(&"gfx_shy_wrap_first_w", gfx_measure_text_milli(&shylines[0], 1000));
    }
    let shywide = gfx_wrap_text_milli(&shyword, 200, 1000);
    kv(&"gfx_shy_wide_lines", shywide.len());
    kv(&"gfx_shy_wide_w", gfx_measure_text_milli(&shyword, 1000));
    kv(&"gfx_plain_w", gfx_measure_text_milli(&"abcdefgh", 1000));
    // semantic state under disabled ancestor
    kb(&"mui_semantic_disabled_ancestor", mui_semantic_state(&app, btn) == "disabled");
    // app bar RTL trailing action title ink
    var app4r = mui_app_new(360, 200);
    mui_set_rtl(&mut app4r, true);
    let r4r = mui_root(&app4r);
    mui_set_padding(&mut app4r, r4r, 0); mui_set_gap(&mut app4r, r4r, 0);
    let barr = mui_app_bar(&mut app4r, r4r, &"Settings and account");
    mui_set_padding(&mut app4r, barr, 0); mui_set_gap(&mut app4r, barr, 0);
    let spr = mui_spacer(&mut app4r, barr, 1); mui_set_flex(&mut app4r, spr, 1);
    let actr = mui_button(&mut app4r, barr, &"X"); mui_set_pref_size(&mut app4r, actr, 40, 40);
    mui_layout(&mut app4r);
    kv(&"mui_appbar_rtl_action_x", mui_get_x(&app4r, actr));
    var canvas4r = gfx_canvas_new(360, 200, gfx_rgb(255,255,255));
    mui_render(&mut app4r, &mut canvas4r);
    var title_ink_r = 0; var yyr = 0;
    while yyr < 56 { var xxr = 60; while xxr < 340 {
        let pr = canvas4r.pixels[yyr * 360 + xxr];
        if gfx_red_of(pr) < 90 && gfx_green_of(pr) < 90 && gfx_blue_of(pr) < 90 { title_ink_r = title_ink_r + 1; }
        xxr = xxr + 1;
    } yyr = yyr + 1; }
    kv(&"mui_appbar_rtl_title_ink", title_ink_r);
    // UI slider knob stays inside widget at min/max
    var u6 = ui_app_new(200, 100);
    let sl6 = ui_add_slider(&mut u6, 20, 20, 100, 30, 0);
    var uc6 = gfx_canvas_new(200, 100, gfx_rgb(255,255,255));
    ui_render(&u6, &mut uc6);
    kv(&"ui_slider_min_left_px", uc6.pixels[35 * 200 + 19]);
    kv(&"ui_slider_bg_px", u6.theme_bg);
    ui_set_value(&mut u6, sl6, 100);
    var uc6b = gfx_canvas_new(200, 100, gfx_rgb(255,255,255));
    ui_render(&u6, &mut uc6b);
    kv(&"ui_slider_max_right_px", uc6b.pixels[35 * 200 + 120]);
    // UI dropdown flips above near bottom; option click works there
    var u7 = ui_app_new(300, 200);
    let dd7 = ui_add_dropdown(&mut u7, 10, 160, 120, 30, &["red", "green", "blue"]);
    ui_pointer_down(&mut u7, 20, 170); ui_pointer_up(&mut u7, 20, 170);
    kb(&"ui_dropdown_flip_open", ui_dropdown_is_open(&u7, dd7));
    ui_pointer_down(&mut u7, 20, 115); ui_pointer_up(&mut u7, 20, 115);
    kv(&"ui_dropdown_flip_value", ui_get_value(&u7, dd7));
    kb(&"ui_dropdown_flip_closed", !ui_dropdown_is_open(&u7, dd7));
    println("PROBE54C DONE");
    return 0;
}

'''
EXPECT = {
    "gfx_bitmap_transform_ok": 1,
    "gfx_bitmap_transform_ink": 16,
    "gfx_bitmap_transform_maxx": 3,
    "gfx_bitmap_transform_px3_0": 255,
    "gfx_bitmap_transform_px0_3": 65280,
    "gfx_drawimage_1px": 16711680,
    "gfx_drawimage_1px_repeat_bilinear": 16711680,
    "gfx_dirty_line_x": 15, "gfx_dirty_line_y": 45,
    "gfx_dirty_line_w": 71, "gfx_dirty_line_h": 11,
    "gfx_dirty_path_y": 44, "gfx_dirty_path_h": 13,
    "gfx_dirty_circle_x": 40, "gfx_dirty_circle_w": 41,
    "gfx_negative_rect_ink": 0,
    "gfx_negative_clip_x": 50, "gfx_negative_clip_w": 0,
    "gfx_negative_clip_ink": 0,
    "gfx_measure_a": 5, "gfx_measure_a_bell": 5,
    "gfx_measure_a_esc": 5, "gfx_measure_a_del": 5,
    "gfx_measure_ab": 11, "gfx_measure_a_shy_b": 11,
    "gfx_ink_a_bell": 22, "gfx_ink_a": 22,
    "gfx_cluster_hangul_lv_t": 2,
    "gfx_cluster_devanagari_mc": 2,
    "gfx_cluster_virama": 3,
    "gfx_bidi_fullwidth_digit": 3,
    "gfx_rect_expand_empty_w": 0,
    "gfx_rect_intersect_empty_x": 30,
    "gfx_rect_intersect_empty_y": 40,
    "gfx_fill_path_rect_ink": 100,
    "gfx_shy_wrap_lines": 2, "gfx_shy_wrap_hyphen": 1,
    "gfx_shy_wrap_first_w": 24,
    "gfx_shy_wide_lines": 1, "gfx_shy_wide_w": 39,
    "gfx_plain_w": 39,
    "mui_disabled_ancestor_hit": -1,
    "mui_disabled_ancestor_taps": 0,
    "mui_disabled_ancestor_focus": -1,
    "mui_disabled_ancestor_focus_order": 0,
    "mui_semantic_disabled_ancestor": 1,
    "mui_key_left_cps": 1, "mui_key_del_cps": 1,
    "mui_backspace_flag_cps": 0,
    "mui_backspace_marks_cps": 0,
    "mui_flex_col_0": 34, "mui_flex_col_1": 33,
    "mui_flex_col_2": 33,
    "mui_flex_row_0": 34, "mui_flex_row_1": 33,
    "mui_flex_row_2": 33,
    "mui_appbar_action_x": 320,
    "mui_appbar_rtl_action_x": 0,
    "mui_lazy_visible_phase": 2, "mui_lazy_visible_top": 1,
    "mui_slider_after_range_step": 100,
    "mui_slider_set_max_step30": 100,
    "mui_slider_set_95_step30": 90,
    "mui_slider_after_shrink_range": 40,
    "mui_select_disabled_radio": 0,
    "mui_select_disabled_tab_ok": 0,
    "mui_select_disabled_tab_index": -1,
    "mui_select_disabled_tab_events": 0,
    "mui_lifecycle_missing_events": 0,
    "mui_appear_repeat_events": 0,
    "mui_disappear_repeat_events": 1,
    "mui_tap_node_hidden": 0,
    "mui_diagonal_swipe_events": 1,
    "mui_diagonal_tap_events": 0,
    "ui_focus_missing": -1, "ui_focus_missing_events": 0,
    "ui_focus_label": -1, "ui_focus_disabled": -1,
    "ui_activate_disabled_events": 0,
    "ui_activate_hidden_checkbox": 0,
    "ui_focus_after_hide": -1,
    "ui_key_hidden_checkbox": 0,
    "ui_switch_ancestor_toggle": 0,
    "ui_switch_ancestor_checked": 0,
    "ui_dropdown_ancestor_toggle": 0,
    "ui_dropdown_ancestor_open": 0,
    "ui_key_left_cps": 1, "ui_key_home_cps": 1,
    "ui_dropdown_open_before_option": 1,
    "ui_dropdown_option_value": 1,
    "ui_dropdown_open_after_option": 0,
    "ui_dropdown_focus_after_option": 1,
    "ui_grid_g1_x": 10, "ui_grid_g1_y": 10,
    "ui_grid_g2_x": 65, "ui_grid_g2_y": 10,
    "ui_dropdown_disabled_field_px": 11776947,
    "ui_dropdown_theme_field": 16777215,
    # closure57-c darkened the light border for 3:1 contrast.
    "ui_dropdown_disabled_border_px": 7699332,
    "ui_dropdown_theme_border": 6583435,
    "ui_slider_min_left_px": 15659252,
    "ui_slider_bg_px": 15659252,
    "ui_slider_max_right_px": 15659252,
    "ui_dropdown_flip_open": 1,
    "ui_dropdown_flip_value": 1,
    "ui_dropdown_flip_closed": 1,
}
RANGES = {
    "gfx_grad_circle_ink": (1200, 1450),
    "gfx_grad_circle_partials": (50, 300),
    "mui_appbar_trailing_title_ink": (200, 100000),
    "mui_appbar_rtl_title_ink": (200, 100000),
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
        probe = pathlib.Path(td) / "probe54c.yev"
        probe.write_text(PROBE.replace(
            "MUI_PATH", str(ROOT / "std" / "mobile_ui.yev")).replace(
            "UI_PATH", str(ROOT / "std" / "ui.yev")))
        exe = pathlib.Path(td) / "probe54c"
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
            check("probe done", "PROBE54C DONE" in out)
            for k, want in EXPECT.items():
                check(f"{k} == {want}",
                      got.get(k, [None])[0] == want)
            for k, (lo, hi) in RANGES.items():
                v = got.get(k, [None])[0]
                check(f"{k} in [{lo},{hi}] (got {v})",
                      v is not None and lo <= v <= hi)
else:
    print("skip - yevc not built")

print(f"closure54-c checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
