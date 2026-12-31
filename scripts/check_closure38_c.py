#!/usr/bin/env python3
"""Closure38 track C checks: mobile_ui layout/RTL/button clipping.

Found by rendering «تطبيق خارجي» frames (1080x1920, 1080x2400,
720x1600) and auditing node rects + edge ink:
1. Root column overflow at 360x640dp: tool row 2 and the
   keyboard toggle were below the bottom edge; the sensors
   button clipped 9dp past the left edge (RTL row overflow).
2. Arabic keyboard: 8 keys x 64dp minimum ran 208dp off-screen
   and rows 2-5 were below the fold at both heights.
3. No side margins: summary/input/checkbox/switch/buttons sat
   on the screen edges; summary ink touched the right edge.
4. RTL mirroring missing in render: checkbox/radio/switch box
   and track on the left, input label/hint/value left-aligned,
   menu/dialog/status text left-aligned.
5. Long text overflowed its box: task rows, note buttons,
   toast (fixed 48dp, text wider than the toast), app-bar
   title, tabs, empty state.
6. Scroll viewport did not clip: a partly visible row painted
   over the controls below and was tappable there.
7. Input fixed 240dp in its row, leaving a dead trailing gap.

Fixes checked here: row proportional shrink, column scroll-
viewport shrink, align clamp, text fit/ellipsis + word wrap,
toast wrap height, RTL render mirroring, scroll clip +
hit-test viewport, app 16dp margins / input flex / compact
mode hiding secondary controls while the keyboard is open.
The app host self-test must still pass (89/89 on track C;
92/92 merged with closure38-a's 3 clipping checks).
"""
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


mui = (ROOT / "std/mobile_ui.yev").read_text()
check("row proportional shrink", "shrink" in mui
      and "widths[i] * target / fixed" in mui)
check("column scroll shrink", "Scroll/LazyList children are viewports"
      in mui)
check("align clamp", "clamped" in mui
      and "if size > extent" in mui)
check("text fit/ellipsis", "fn mui_fit_text(" in mui
      and "fn mui_fit_text_tail(" in mui)
check("word wrap", "fn mui_wrap_line_count(" in mui
      and "fn mui_draw_wrapped(" in mui)
check("toast wrap height", "Long toasts wrap" in mui)
check("rtl checkbox/switch mirror", "let box_x = if app.rtl" in mui
      and "let track_x = if app.rtl" in mui)
check("scroll clip snapshot", "Clip children to the viewport" in mui)
check("hit-test viewport", "fn mui_point_in_viewports(" in mui)

app_src = (ROOT / "android/app/yev_tasks.yev").read_text()
check("app 16dp margins", app_src.count("16, 0, 16") >= 8)
check("app input flex", "mui_set_flex(&mut ui, app.input_id, 1)"
      in app_src)
check("app compact mode", "let compact = app.keyboard_open" in app_src)

yevc = ROOT / "target/release/yevc"
if not yevc.exists():
    yevc = ROOT / "target/debug/yevc"

PROG = r'''
import "MUI_PATH";

fn within(app: &MuiApp, w: Int, h: Int) -> Bool {
    var i = 0;
    while i < app.nodes.len() {
        let n = &app.nodes[i];
        if n.visible && n.w > 0 && n.kind != MUI_SCROLL {
            // Scroll children below the viewport are clipped by
            // design; everything else must be on screen.
            var in_scroll = false;
            var cur = n.parent;
            while cur >= 0 {
                let cat = mui_index(app, cur);
                if cat < 0 { cur = 0 - 1; }
                else {
                    if app.nodes[cat].kind == MUI_SCROLL {
                        in_scroll = true;
                    }
                    cur = app.nodes[cat].parent;
                }
            }
            if !in_scroll && (n.x < 0 || n.y < 0
                || n.x + n.w > w || n.y + n.h > h) {
                println("OUT kind=" + to_string(n.kind)
                    + " x=" + to_string(n.x)
                    + " y=" + to_string(n.y)
                    + " w=" + to_string(n.w)
                    + " h=" + to_string(n.h));
                return false;
            }
        }
        i = i + 1;
    }
    return true;
}

fn scene(w: Int, h: Int, kb: Bool) -> Bool {
    var app = mui_app_new(w, h);
    mui_set_density_milli(&mut app, 3000);
    mui_set_rtl(&mut app, true);
    let root = mui_root(&app);
    let _bar = mui_app_bar(&mut app, root, &"تطبيق خارجي");
    let summary = mui_text(&mut app, root,
        &"المتبقية: 500  المنجزة: 499  التقدم: 99%");
    mui_set_margin(&mut app, summary, 16, 0, 16, 0);
    let row = mui_row(&mut app, root);
    mui_set_margin(&mut app, row, 16, 0, 16, 0);
    let input = mui_input(&mut app, row, &"مهمة جديدة",
                          &"اكتب المهمة هنا");
    mui_set_flex(&mut app, input, 1);
    let _add = mui_button(&mut app, row, &"إضافة");
    let tabs = mui_tab_bar(&mut app, root);
    let _t0 = mui_tab(&mut app, tabs, &"الكل", MUI_ICON_HOME);
    let _t1 = mui_tab(&mut app, tabs, &"المتبقية", MUI_ICON_CLOCK);
    let _t2 = mui_tab(&mut app, tabs, &"المنجزة", MUI_ICON_CHECK);
    let _t3 = mui_tab(&mut app, tabs, &"ملاحظات", MUI_ICON_STAR);
    let scroll = mui_scroll(&mut app, root);
    mui_set_margin(&mut app, scroll, 16, 0, 16, 0);
    mui_set_pref_size(&mut app, scroll, 0, h * 34 / 100);
    var i = 0;
    while i < 12 {
        let _r = mui_checkbox(&mut app, scroll,
            &"مهمة طويلة جدًا يجب ألا تخرج عن حدود الشاشة أبدًا",
            i % 2 == 0);
        i = i + 1;
    }
    if kb {
        var r = 0;
        while r < 5 {
            let krow = mui_row(&mut app, root);
            mui_set_margin(&mut app, krow, 16, 0, 16,
                           if r == 4 { 16 } else { 0 });
            mui_set_gap(&mut app, krow, 4);
            var col = 0;
            while col < 8 {
                let _k = mui_button(&mut app, krow, &"ا");
                col = col + 1;
            }
            r = r + 1;
        }
    } else {
        let sw = mui_switch(&mut app, root, &"الوضع الليلي", false);
        mui_set_margin(&mut app, sw, 16, 0, 16, 0);
        let notify = mui_button(&mut app, root,
                                &"تفعيل إشعارات التذكير");
        mui_set_margin(&mut app, notify, 16, 0, 16, 0);
        let tools = mui_row(&mut app, root);
        mui_set_margin(&mut app, tools, 16, 0, 16, 0);
        let _a = mui_button(&mut app, tools, &"نسخة سرية");
        let _b = mui_button(&mut app, tools, &"استعادة سرية");
        let _c = mui_button(&mut app, tools,
                            &"المستشعرات: متوقفة");
        let toggle = mui_button(&mut app, root,
                                &"لوحة المفاتيح العربية");
        mui_set_margin(&mut app, toggle, 16, 0, 16, 16);
    }
    mui_layout(&mut app);
    return within(&app, w, h);
}

fn main() -> Int {
    var ok = true;
    if !scene(360, 640, false) { ok = false; println("FAIL 640"); }
    if !scene(360, 800, false) { ok = false; println("FAIL 800"); }
    if !scene(360, 640, true) { ok = false; println("FAIL kb640"); }
    if !scene(360, 800, true) { ok = false; println("FAIL kb800"); }
    if !scene(320, 640, false) { ok = false; println("FAIL 320"); }

    // Text fitting / wrapping primitives.
    var app = mui_app_new(360, 640);
    mui_set_rtl(&mut app, true);
    let fitted = mui_fit_text(&app,
        &"ملاحظة: ملاحظاتك ومهامك تُحفظ على جهازك فقط (اضغط للحذف)",
        MUI_TEXT_BUTTON, 320);
    if mui_text_width(&app, &fitted, MUI_TEXT_BUTTON) > 320 {
        ok = false; println("FAIL fit width");
    }
    let lines = mui_wrap_line_count(&app,
        &"سنرسل تذكيرًا بالمهام غير المنجزة فقط، بلا أي بيانات أخرى",
        MUI_TEXT_BODY, 296);
    if lines < 2 { ok = false; println("FAIL wrap lines"); }

    // Toast grows taller than 48dp for long text.
    let root = mui_root(&app);
    let toast = mui_toast(&mut app, root);
    mui_show_toast(&mut app, toast,
        &"سنرسل تذكيرًا بالمهام غير المنجزة فقط، بلا أي بيانات أخرى",
        2500);
    mui_layout(&mut app);
    if mui_get_h(&app, toast) <= 48
        || mui_get_x(&app, toast) < 16
        || mui_get_x(&app, toast) + mui_get_w(&app, toast) > 344 {
        ok = false; println("FAIL toast rect");
    }

    // Scroll clip: render, then the band below the viewport
    // must still be background (no row spill), and a tap in
    // the spill band must not hit the partly visible row.
    var app2 = mui_app_new(360, 640);
    mui_set_rtl(&mut app2, true);
    let root2 = mui_root(&app2);
    let scroll = mui_scroll(&mut app2, root2);
    mui_set_pref_size(&mut app2, scroll, 0, 100);
    var i = 0;
    while i < 6 {
        let _r = mui_checkbox(&mut app2, scroll,
                              &"مهمة للقص", i == 2);
        i = i + 1;
    }
    var canvas = gfx_canvas_new(360, 640, 0);
    mui_render(&mut app2, &mut canvas);
    let bg = app2.scheme.background;
    var spill = 0;
    var y = 104;
    while y < 150 {
        var x = 0;
        while x < 360 {
            if canvas.pixels[y * 360 + x] != bg {
                spill = spill + 1;
            }
            x = x + 1;
        }
        y = y + 1;
    }
    if spill != 0 {
        ok = false;
        println("FAIL scroll spill " + to_string(spill));
    }
    // Row 2 spans y=96..144, viewport ends at 100: tapping at
    // y=120 (spill band) must not activate it.
    let hit = mui_hit_test(&app2, 180, 120);
    if hit >= 0 {
        ok = false; println("FAIL spill hit");
    }
    if ok { println("CLOSURE38C PROG PASS"); return 0; }
    return 1;
}
'''

if yevc.exists():
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "probe38c.yev"
        src.write_text(PROG.replace(
            "MUI_PATH", str(ROOT / "std/mobile_ui.yev")))
        out = pathlib.Path(td) / "probe38c"
        build = subprocess.run(
            [str(yevc), "build", str(src), "-o", str(out), "--opt"],
            capture_output=True, text=True)
        check("probe builds", build.returncode == 0)
        if build.returncode == 0:
            run = subprocess.run([str(out)], capture_output=True,
                                 text=True)
            check("layout probe passes",
                  "CLOSURE38C PROG PASS" in run.stdout)
            if "CLOSURE38C PROG PASS" not in run.stdout:
                print(run.stdout)
        # App host self-test must still pass (92 merged checks).
        host = pathlib.Path(td) / "yev_tasks_host"
        build = subprocess.run(
            [str(yevc), "build",
             str(ROOT / "android/app/yev_tasks.yev"),
             "-o", str(host), "--opt"],
            capture_output=True, text=True)
        check("app host builds", build.returncode == 0)
        if build.returncode == 0:
            run = subprocess.run([str(host)], capture_output=True,
                                 text=True)
            check("app host self-test 92/92",
                  "CHECKS passed=92 failed=0" in run.stdout)
            if "failed=0" not in run.stdout:
                print(run.stdout[-2000:])
else:
    print("skip - yevc not built")

print(f"closure38_c checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
