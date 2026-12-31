#!/usr/bin/env python3
"""Closure batch 34 track D: text engine audit + upgrade.

Verifies the modern text path (std/gfx.yev outline-font engine,
std/ui + std/mobile_ui routing): Arabic contextual shaping and
lam-alef, UAX #9 bidi visual order for mixed Arabic/English/
numbers, measurement (marks zero-width, lam-alef one glyph),
embedded outline coverage (marks, presentation forms, Latin-1,
Arabic-Indic digits), anti-aliased connected rendering, widget
labels rendering Arabic instead of '?', codepoint-safe wrap,
and a full app-style proof render (mobile_ui + ui) written as
PNG. Sequential; scratch under target/check-tmp.

Usage: check_closure34_d.py [--proof-out PATH]
"""
import os
import struct
import subprocess
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure34-d"
CHECKS = 0
FAILURES = []


def check(label, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def run_program(name, src):
    d = TMP / name
    d.mkdir(parents=True, exist_ok=True)
    main = d / "main.yev"
    main.write_text(src)
    env = dict(os.environ)
    env["TMPDIR"] = str(ROOT / "target" / "check-tmp")
    return subprocess.run([str(YEVC), "run", str(main)],
                          capture_output=True, text=True,
                          timeout=600, env=env)


def expect_lines(name, src, want):
    r = run_program(name, src)
    got = [l.strip() for l in r.stdout.strip().splitlines()]
    check(name, r.returncode == 0 and got == want,
          f"rc={r.returncode} got={got} want={want} "
          f"err={r.stderr[:600]!r}")


GFX = f'import "{ROOT}/std/gfx.yev";'
UI = f'import "{ROOT}/std/ui.yev";'
MUI = f'import "{ROOT}/std/mobile_ui.yev";'


def main():
    proof_out = TMP / "yev-text-proof.png"
    if "--proof-out" in sys.argv:
        proof_out = Path(sys.argv[sys.argv.index("--proof-out") + 1])
    TMP.mkdir(parents=True, exist_ok=True)

    # --- shaping: initial/medial/final, lam-alef, marks ---
    expect_lines("shaping", GFX + """
fn show(cps: &List<Int>) -> Unit {
    var i = 0;
    while i < cps.len() {
        print(cps[i]);
        print(" ");
        i = i + 1;
    }
    println("");
}
fn main() -> Int {
    show(&gfx_arabic_shape_cps(&gfx_utf8_decode(&"بسم")));
    show(&gfx_arabic_shape_cps(&gfx_utf8_decode(&"سلام")));
    show(&gfx_arabic_shape_cps(&gfx_utf8_decode(&"لا")));
    show(&gfx_arabic_shape_cps(&gfx_utf8_decode(&"كتاب")));
    show(&gfx_arabic_shape_cps(&gfx_utf8_decode(&"بَسم")));
    return 0;
}
""", [
        # ب initial, س medial, م final (presentation forms B)
        "65169 65204 65250",
        # س initial, lam-alef final ligature, م isolated
        "65203 65276 65249",
        # lam-alef single ligature glyph
        "65275",
        # ك initial, ت medial, ا final, ب isolated
        "65243 65176 65166 65167",
        # mark keeps its codepoint, joining unaffected
        "65169 1614 65204 65250",
    ])

    # --- bidi visual order (UAX #9) ---
    expect_lines("bidi", GFX + """
fn main() -> Int {
    println(gfx_bidi_visual_text(&"مرحبا Hello 123"));
    println(gfx_bidi_visual_text(&"Hello مرحبا 123"));
    println(gfx_bidi_visual_text(&"YEV لغة برمجة 2026 نظيفة"));
    println(gfx_bidi_visual_text(&"السعر (25) جنيه"));
    println(gfx_text_base_rtl(&"مرحبا Hello"));
    println(gfx_text_base_rtl(&"Hello مرحبا"));
    return 0;
}
""", [
        "123 Hello ابحرم",
        "Hello 123 ابحرم",
        "YEV ةفيظن 2026 ةجمرب ةغل",
        "هينج (25) رعسلا",
        "true",
        "false",
    ])

    # --- measurement + font coverage ---
    expect_lines("measure+coverage", GFX + """
fn main() -> Int {
    println(gfx_measure_text_unicode(&"بسم", 4));
    println(gfx_measure_text_unicode(&"بَسم", 4));
    println(gfx_measure_text_unicode(&"لا", 4));
    println(gfx_measure_text_unicode(&"ل‌ا", 4));
    println(gfx_font_meta(1614).len());
    println(gfx_font_outline(1614).len() > 0);
    println(gfx_font_outline(65275).len() > 0);
    println(gfx_font_outline(233).len() > 0);
    println(gfx_font_outline(1635).len() > 0);
    println(gfx_font_outline(8364).len() > 0);
    println(gfx_measure_text_unicode(&"مرحبا", 4)
        > gfx_measure_text_unicode(&"مرحبا", 2));
    return 0;
}
""", ["56", "56", "20", "32", "3", "true", "true", "true",
      "true", "true", "true"])

    # --- rendering: connected, anti-aliased, not '?' ---
    expect_lines("render", GFX + """
fn ink(cv: &GfxCanvas, bg: Int) -> Int {
    var n = 0;
    var y = 0;
    while y < cv.h {
        var x = 0;
        while x < cv.w {
            if cv.get_pixel(x, y) != bg {
                n = n + 1;
            }
            x = x + 1;
        }
        y = y + 1;
    }
    return n;
}
fn aa_levels(cv: &GfxCanvas, bg: Int, fg: Int) -> Int {
    var seen: List<Int> = [];
    var y = 0;
    while y < cv.h {
        var x = 0;
        while x < cv.w {
            let p = cv.get_pixel(x, y);
            if p != bg && p != fg {
                var found = false;
                var i = 0;
                while i < seen.len() {
                    if seen[i] == p {
                        found = true;
                    }
                    i = i + 1;
                }
                if !found {
                    seen.push(p);
                }
            }
            x = x + 1;
        }
        y = y + 1;
    }
    return seen.len();
}
fn main() -> Int {
    let bg = gfx_rgb(248, 249, 252);
    let fg = gfx_rgb(20, 24, 40);
    var cv = gfx_canvas_new(500, 120, bg);
    let w = gfx_draw_text_unicode(&mut cv, 20, 20,
        &"مرحبا بالعالم", fg, 5);
    println(w > 150);
    println(ink(&cv, bg) > 800);
    // closure38-d: batch 37 cut text supersampling to 2x
    // for frame time, so coverage has at most 3 intermediate
    // blend levels (1/4, 2/4, 3/4); > 1 still proves AA.
    println(aa_levels(&cv, bg, fg) > 1);
    var q = gfx_canvas_new(500, 120, bg);
    let _ = gfx_draw_text_unicode(&mut q, 20, 20,
        &"???????????", fg, 5);
    var diff = 0;
    var y = 0;
    while y < 120 {
        var x = 0;
        while x < 500 {
            if cv.get_pixel(x, y) != q.get_pixel(x, y) {
                diff = diff + 1;
            }
            x = x + 1;
        }
        y = y + 1;
    }
    println(diff > 800);
    return 0;
}
""", ["true", "true", "true", "true"])

    # --- ui widgets + wrap + mobile measure ---
    expect_lines("widgets", GFX + UI + MUI + """
fn main() -> Int {
    var ui = ui_app_new(400, 200);
    let b = ui_add_button(&mut ui, 50, 50, 300, 80, &"تأكيد");
    ui_set_text_scale(&mut ui, b, 3);
    var cv = gfx_canvas_new(400, 200, GFX_WHITE);
    ui_render(&ui, &mut cv);
    var ink = 0;
    var y = 60;
    while y < 120 {
        var x = 60;
        while x < 340 {
            let p = cv.get_pixel(x, y);
            if p != ui.theme_button && p != ui.theme_border {
                ink = ink + 1;
            }
            x = x + 1;
        }
        y = y + 1;
    }
    println(ink > 200);
    let lines = ui_wrap_text(&"مرحبا بالعالم أهلا وسهلا", 6);
    println(lines.len());
    println(lines[0]);
    var app = mui_app_new(390, 700);
    mui_set_density_milli(&mut app, 2000);
    let mw = mui_text_width(&app, &"مرحبا Hello", MUI_TEXT_BODY);
    println(mw > 40);
    return 0;
}
""", ["true", "4", "مرحبا", "true"])

    # --- proof render through the real app path ---
    proof_src = GFX + UI + MUI + """
fn main() -> Int {
    var app = mui_app_new(390, 700);
    mui_set_density_milli(&mut app, 2000);
    mui_set_rtl(&mut app, true);
    let root = mui_root(&app);
    mui_set_padding(&mut app, root, 20);
    mui_set_gap(&mut app, root, 14);
    let _bar = mui_app_bar(&mut app, root, &"تطبيق خارجي اليومية");
    let _t1 = mui_text_styled(&mut app, root,
        &"مرحبا بالعالم Hello YEV 123", MUI_TEXT_TITLE);
    let _t2 = mui_text(&mut app, root,
        &"السلام عليكم، لا إله إلا الله");
    let _t3 = mui_text(&mut app, root,
        &"YEV لغة برمجة نظيفة 2026");
    let _t4 = mui_text(&mut app, root,
        &"السعر ١٢٣٫٤٥ جنيه (خصم 25%)");
    let _t5 = mui_text(&mut app, root,
        &"بِسْمِ اللهِ الرَّحْمٰنِ الرَّحِيمِ");
    let row = mui_row(&mut app, root);
    mui_set_gap(&mut app, row, 12);
    let _b1 = mui_button(&mut app, row, &"إضافة");
    let _b2 = mui_button(&mut app, row, &"حذف");
    let _b3 = mui_button(&mut app, row, &"Save");
    let input = mui_input(&mut app, root, &"مهمة جديدة", &"");
    mui_set_text(&mut app, input, &"شراء كتاب YEV الجديد");
    let _c1 = mui_checkbox(&mut app, root,
        &"إنجاز المهمة الأولى", true);
    let _c2 = mui_checkbox(&mut app, root,
        &"مراجعة الكود Review", false);
    mui_layout(&mut app);
    var canvas = gfx_canvas_new(780, 1400, GFX_WHITE);
    mui_render(&mut app, &mut canvas);
    var ui = ui_app_new(780, 1400);
    let _p = ui_add_panel(&mut ui, 40, 1080, 700, 260);
    let _l = ui_add_label(&mut ui, 70, 1140, 640, 60,
                          &"نص عربي متصل Clean text 42");
    let _btn = ui_add_button(&mut ui, 470, 1220, 220, 64,
                             &"تأكيد");
    let _btn2 = ui_add_button(&mut ui, 90, 1220, 220, 64,
                              &"Cancel");
    ui_set_text_scale(&mut ui, _l, 3);
    ui_set_text_scale(&mut ui, _btn, 3);
    ui_set_text_scale(&mut ui, _btn2, 3);
    ui_render_widget(&ui, 0, &mut canvas);
    ui_render_widget(&ui, 1, &mut canvas);
    ui_render_widget(&ui, 2, &mut canvas);
    ui_render_widget(&ui, 3, &mut canvas);
    if gfx_save_ppm(&canvas, &"PROOF_PPM") {
        println("proof ok");
    }
    return 0;
}
""".replace("PROOF_PPM", str(TMP / "proof.ppm"))
    r = run_program("proof", proof_src)
    check("proof renders", r.returncode == 0
          and "proof ok" in r.stdout,
          f"rc={r.returncode} err={r.stderr[:400]!r}")
    ppm = TMP / "proof.ppm"
    if ppm.exists():
        w, h, rgb = read_ppm(ppm)
        check("proof size", (w, h) == (780, 1400), f"{w}x{h}")
        colors = set()
        ink = 0
        for i in range(0, len(rgb), 3):
            px = rgb[i:i + 3]
            colors.add(px)
            if px[0] < 100 and px[1] < 100 and px[2] < 120:
                ink += 1
        check("proof ink", ink > 8000, f"ink={ink}")
        # 2x supersampling (batch 37): 27 colours measured
        # at closure38-d, down from >60 at the old rate.
        check("proof anti-aliased colours", len(colors) > 20,
              f"colours={len(colors)}")
        proof_out.parent.mkdir(parents=True, exist_ok=True)
        write_png(proof_out, w, h, rgb)
        check("proof png written", proof_out.exists()
              and proof_out.stat().st_size > 10000,
              str(proof_out))
        print(f"proof: {proof_out}")

    print(f"checks: {CHECKS}, failures: {len(FAILURES)}")
    return 1 if FAILURES else 0


def read_ppm(path):
    data = path.read_bytes()
    parts = data.split(b"\n", 3)
    assert parts[0] == b"P6"
    w, h = (int(v) for v in parts[1].split())
    return w, h, parts[3][:w * h * 3]


def write_png(path, w, h, rgb):
    def chunk(tag, payload):
        c = struct.pack(">I", len(payload)) + tag + payload
        return c + struct.pack(">I", zlib.crc32(tag + payload)
                               & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + rgb[y * w * 3:(y + 1) * w * 3]
                   for y in range(h))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2,
                                        0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 6))
           + chunk(b"IEND", b""))
    path.write_bytes(png)


if __name__ == "__main__":
    sys.exit(main())
