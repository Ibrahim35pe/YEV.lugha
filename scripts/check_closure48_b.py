#!/usr/bin/env python3
"""Closure48-b regression checks: text/writing quality in
std/gfx.yev + std/mobile_ui.yev.

Audit (rendered proof + ink bounding boxes at scale_milli
1200/2000/3000, measure vs draw return) found:

1. No kerning at all: AV/To/Wave carried the full advance
   sum, with a visible hole between slanted neighbours.
   gfx_kern_em tightens the classic Latin pairs; Arabic
   never kerns (joined strokes must stay touching), and
   measurement and drawing add the identical adjustment
   between the same adjacent glyphs, so measure = draw.
2. Decomposed Latin accents were silently dropped: the
   embedded subset has no combining-mark glyphs, so
   e + U+0301 drew a bare e. Base+mark now composes to the
   precomposed codepoint (Latin-1 in the current subset;
   Latin Extended pairs are tabled but only compose when
   the glyph is actually embedded, so nothing turns into
   '?'). Decomposed and precomposed now render identically.
3. Arabic vowel-mark stacking shared one counter above and
   below the baseline: a shadda above a letter pushed its
   kasra further below the line. Above/below stacks are
   independent now; kasra depth is unchanged by a shadda.
4. No hinting: the baseline sat at whatever fractional
   pixel the scale produced, so stem phase (and blur)
   varied by line and y. The baseline snaps to a whole
   raster pixel (half an output pixel at the public 2x
   supersampling); x advances stay fractional.
5. Anti-aliasing blended raw coverage in sRGB space, so
   thin stems/dots at UI sizes washed out. Coverage gets a
   gamma stem-darkening lift (0 and 255 unchanged).
6. mui_line_height was 1.4x the font size while the drawn
   line box is 1.495x: wrapped lines stepped closer than
   their ink box, descenders running into the next line's
   dots/ascenders, reserved height understating drawn
   height. Now 1.5x.
7. mui_text_height / mui_wrap_line_count counted words
   only, but the renderer hard-splits long words
   (mui_wrap_lines): a long word reserved one line and
   drew on several, capped/ellipsized in a too-short node.
   Counting now uses the renderer's own wrap.
8. mui_fit_text / mui_fit_text_tail / mui_wrap_lines cut
   by codepoint: they could strand a vowel mark, split a
   lam-alef across the cut (changing the letter's shape),
   or break a ZWJ sequence. All three now break only
   between clusters (gfx_ellipsize_milli /
   gfx_text_cluster_end).

Not fixed / honest limits: no OpenType kern/GPOS data in
the embedded subset (kerning is the hand table above, mark
positioning stays centred); Latin Extended precomposed
glyphs are absent from the subset, so those accents still
drop until a font-data regen; Arabic mark height is the
font's design height, not anchor-fitted per letter.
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


gfx = (ROOT / "std/gfx.yev").read_text()
mui = (ROOT / "std/mobile_ui.yev").read_text()
check("kern table + measure/draw both apply it",
      "fn gfx_kern_em" in gfx
      and gfx.count("gfx_kern_milli(") >= 3)
check("latin composition, glyph-guarded",
      "fn gfx_text_compose_cps" in gfx
      and "gfx_font_meta(out).len() == 0" in gfx)
check("independent above/below mark stacks",
      "mark_stack_above" in gfx and "mark_stack_below" in gfx)
check("baseline hinting snap",
      "+ 500) / 1000 * 1000" in gfx)
check("coverage stem darkening",
      "cov + cov * (255 - cov) / 510" in gfx)
check("mui line height 1.5x",
      "(mui_font_size(app, style) * 3 + 1) / 2" in mui)
check("mui counting uses renderer wrap",
      mui.count("mui_wrap_lines(app, text, style") >= 2)
check("mui fit/wrap cluster-safe",
      "gfx_ellipsize_milli(" in mui
      and mui.count("gfx_text_cluster_end") >= 2)

yevc = pathlib.Path(os.environ.get(
    "YEV_YEVC", ROOT / "target/release/yevc"))
if yevc.exists():
    prog = r'''
import "%s";
fn inkbox(text: &String, s: Int) -> String {
    let w = gfx_measure_text_milli(text, s);
    let h = gfx_text_height_milli(text, s);
    var c = gfx_canvas_new(w + 90, h + 90, GFX_WHITE);
    let ret = gfx_draw_text_milli(&mut c, 45, 45, text,
                                  GFX_BLACK, s);
    var miny = 99999;
    var maxy = 0 - 1;
    var maxx = 0 - 1;
    var y = 0;
    while y < c.h {
        var x = 0;
        while x < c.w {
            if c.pixels[y * c.w + x] != 16777215 {
                if y - 45 < miny { miny = y - 45; }
                if y - 45 > maxy { maxy = y - 45; }
                if x - 45 > maxx { maxx = x - 45; }
            }
            x = x + 1;
        }
        y = y + 1;
    }
    return gfx_int_to_string(w) + "/" + gfx_int_to_string(ret)
        + "/" + gfx_int_to_string(miny) + "/"
        + gfx_int_to_string(maxy) + "/"
        + gfx_int_to_string(maxx) + "/"
        + gfx_int_to_string(h);
}
fn main() -> Int {
    println("kern_av " + gfx_int_to_string(
        gfx_measure_text_milli(&"A", 3000)
        + gfx_measure_text_milli(&"V", 3000)
        - gfx_measure_text_milli(&"AV", 3000)));
    println("kern_to " + gfx_int_to_string(
        gfx_measure_text_milli(&"T", 3000)
        + gfx_measure_text_milli(&"o", 3000)
        - gfx_measure_text_milli(&"To", 3000)));
    println("kern_ar " + gfx_int_to_string(
        gfx_kern_em(1576, 1576) + gfx_kern_em(65, 1576)));
    println("av " + inkbox(&"AVATAR Wave To You", 3000));
    println("decomp " + inkbox(&"Cafe\u{301}", 3000));
    println("precomp " + inkbox(&"Café", 3000));
    println("arabic " + inkbox(&"أحمد إبراهيم", 3000));
    println("kasra " + inkbox(&"بِ", 3000));
    println("shadda_kasra " + inkbox(&"بِّ", 3000));
    println("mixed " + inkbox(&"YEV لغة 2026! AV", 2000));
    println("small " + inkbox(&"سلام Hello", 1200));
    var app = mui_app_new(400, 800);
    println("line_h " + gfx_int_to_string(
        mui_line_height(&app, MUI_TEXT_BODY)) + " "
        + gfx_int_to_string(
            mui_font_size(&app, MUI_TEXT_BODY)));
    let long_word = "كلمةطويلةجدالا تنكسر";
    println("wrap " + gfx_int_to_string(
        mui_wrap_line_count(&app, &long_word,
                            MUI_TEXT_BODY, 60)) + " "
        + gfx_int_to_string(mui_wrap_lines(
            &app, &long_word, MUI_TEXT_BODY, 60).len())
        + " " + gfx_int_to_string(mui_text_height(
            &app, &long_word, MUI_TEXT_BODY, 60)));
    let fit = mui_fit_text(&app, &"لا إله إلا الله محمد",
                           MUI_TEXT_BODY, 50);
    println("fit_w " + gfx_int_to_string(
        mui_text_width(&app, &fit, MUI_TEXT_BODY)));
    println("fit_end " + fit.slice(fit.len() - 3, fit.len()));
    let tail = mui_fit_text_tail(
        &app, &"بِسْمِ الله الرحمن", MUI_TEXT_BODY, 50);
    println("tail_w " + gfx_int_to_string(
        mui_text_width(&app, &tail, MUI_TEXT_BODY)));
    return 0;
}
''' % (ROOT / "std/mobile_ui.yev")
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "text48.yev"
        src.write_text(prog)
        out = pathlib.Path(td) / "text48"
        build = subprocess.run(
            [str(yevc), "build", str(src), "-o", str(out),
             "--opt"], capture_output=True, text=True)
        check("behavioural program builds", build.returncode == 0)
        if build.returncode == 0:
            run = subprocess.run([str(out)], capture_output=True,
                                 text=True)
            vals = {}
            for line in run.stdout.strip().splitlines():
                parts = line.split(" ", 1)
                if len(parts) == 2:
                    vals[parts[0]] = parts[1]
            check("AV kerns tighter than advance sum",
                  int(vals.get("kern_av", "0")) >= 2)
            check("To kerns tighter than advance sum",
                  int(vals.get("kern_to", "0")) >= 2)
            check("Arabic never kerns",
                  vals.get("kern_ar") == "0")
            for key in ("av", "decomp", "precomp", "arabic",
                        "kasra", "shadda_kasra", "mixed",
                        "small"):
                f = [int(v) for v in
                     vals.get(key, "0/0/0/0/0/0").split("/")]
                check(key + " measure = draw return",
                      f[0] == f[1] and f[0] > 0)
                check(key + " ink inside measured height",
                      f[2] >= 0 and f[3] < f[5])
            check("decomposed = precomposed rendering",
                  vals.get("decomp") == vals.get("precomp"))
            kasra = [int(v) for v in
                     vals.get("kasra", "0/0/0/0").split("/")]
            shadda = [int(v) for v in
                      vals.get("shadda_kasra",
                               "0/0/0/0").split("/")]
            check("shadda does not push kasra deeper",
                  kasra[3] == shadda[3] and shadda[2] < kasra[2])
            lh = [int(v) for v in
                  vals.get("line_h", "0 0").split()]
            check("mui line height is 1.5x font size",
                  lh[0] * 2 >= lh[1] * 3
                  and lh[0] * 2 <= lh[1] * 3 + 2)
            wrap = [int(v) for v in
                    vals.get("wrap", "0 0 0").split()]
            check("wrap count = renderer lines, height fits",
                  wrap[0] == wrap[1] and wrap[0] >= 2
                  and wrap[2] == wrap[0] * lh[0])
            check("fit width within budget, ends ellipsis",
                  int(vals.get("fit_w", "999")) <= 50
                  and vals.get("fit_end") == "…")
            check("tail width within budget",
                  int(vals.get("tail_w", "999")) <= 50)
else:
    check("yevc present for behavioural checks", False)

print("failures:", len(fails))
sys.exit(1 if fails else 0)
