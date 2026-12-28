#!/usr/bin/env python3
"""Closure38-b regression checks: text measure/render clipping.

Audit (rendered proof at scale_milli 1000/2000/3500, ink
bounding box vs the measured box, tight-canvas comparison)
found real clipping in std/gfx.yev:

1. Measured height 11 units with the baseline at 7 put ink
   outside the box: hamza-alef/accented capitals/lam-alef
   madda above the top, final yeh below the bottom. Any
   caller allocating or clipping to the measured height cut
   the letters. Now 13 units, baseline at 8.5, height
   rounded up at fractional scales, exact milli line step.
2. Uniform 3-unit supersampling pad cropped four stacked
   vowel marks exactly at the coverage edge (ink touching
   the edge at every scale). Asymmetric pads now: top 4
   units, bottom/sides 2.
3. Glyph scanline filled ceil(left)..ceil(right), shifting
   ink up to one supersample pixel right past the measured
   width (f, _, tatweel). Centre sampling now, like y.
4. ZWJ between Arabic letters: measurement counted joined
   forms, drawing shaped each letter isolated (BN level
   split the bidi run; segment detection stopped at the
   ZWJ) -- ink ~30% wider than measured. BN inherits the
   previous level and ZWJ/ZWNJ stay in the segment.
5. Context drawText ignored ctx.clip (noted bounds only).
   gfx_draw_text_milli_clipped honours it.
6. draw_text_bg sized its background with the 7-unit bitmap
   height while drawing unicode text; legacy gfx_draw_arabic
   ink spilled above y and below its 16-unit cell.
7. No measured wrap/ellipsis existed, so fitting text to a
   box meant overflow or character-count trimming.
   gfx_wrap_text_milli / gfx_ellipsize_milli fit by measured
   width and break only between clusters.

Not real / not fixed: bidi line width and lam-alef advance
already matched drawing; ellipsis glyph itself fits; side
bearing ink (f/j/_) may overhang the advance box by ~1px,
which is normal typography and the pad keeps uncropped;
Latin combining marks are absent from the embedded font
subset (generator range), so they render as nothing rather
than clipped -- adding them is a font-data regen, not a
clipping fix.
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
check("baseline 8.5 units in 13-unit line box",
      "17 * scale_milli / 2" in gfx
      and "lines * 13 * scale_milli + 999" in gfx)
check("exact milli line step", "cy_milli + 13 * scale_milli" in gfx)
check("asymmetric supersample pads",
      "let pad_top = 4 * scale_milli / 1000 + 2;" in gfx
      and "let pad_x = 2 * scale_milli / 1000 + 2;" in gfx)
check("glyph centre sampling in x",
      "gfx_ceil_div1000(cross[a] - 500)" in gfx)
check("BN inherits previous bidi level",
      "classes[i] == GFX_BD_NSM || classes[i] == GFX_BD_BN" in gfx)
check("ZWJ/ZWNJ stay in Arabic segment",
      "line[expect] == 8205" in gfx)
check("clipped text entry point + drawText honours clip",
      "fn gfx_draw_text_milli_clipped" in gfx
      and "ctx.clip.x, ctx.clip.y, ctx.clip.w, ctx.clip.h" in gfx)
check("draw_text_bg uses unicode height",
      "gfx_text_height_unicode(text, scale)\n                           + 2 * pad" in gfx)
check("legacy arabic height helper",
      "fn gfx_arabic_text_height" in gfx)
check("measured wrap/ellipsis helpers",
      "fn gfx_wrap_text_milli" in gfx
      and "fn gfx_ellipsize_milli" in gfx
      and "fn gfx_text_cluster_end" in gfx)

yevc = pathlib.Path(os.environ.get(
    "YEV_YEVC", ROOT / "target/release/yevc"))
if yevc.exists():
    prog = r'''
import "%s";
fn probe(text: &String, s: Int) -> String {
    let w = gfx_measure_text_milli(text, s);
    let h = gfx_text_height_milli(text, s);
    var c = gfx_canvas_new(w + 90, h + 90, GFX_WHITE);
    let ret = gfx_draw_text_milli(&mut c, 45, 45, text,
                                  GFX_BLACK, s);
    var outside = 0;
    var miny = 99999;
    var maxx = 0 - 1;
    var y = 0;
    while y < c.h {
        var x = 0;
        while x < c.w {
            if c.pixels[y * c.w + x] != 16777215 {
                if x < 45 || x >= 45 + w || y < 45
                    || y >= 45 + h {
                    outside = outside + 1;
                }
                if y - 45 < miny { miny = y - 45; }
                if x - 45 > maxx { maxx = x - 45; }
            }
            x = x + 1;
        }
        y = y + 1;
    }
    return gfx_int_to_string(outside) + "/"
        + gfx_int_to_string(miny) + "/"
        + gfx_int_to_string(maxx) + "/"
        + gfx_int_to_string(w) + "/"
        + gfx_int_to_string(ret);
}
fn main() -> Int {
    let texts: List<String> = [
        "أحمد إبراهيم", "ÀÉÎÕÛ $100", "بِسْمِ ٱللَّهِ",
        "لا إله إلا الله", "ييي في عليّ", "السعر 123 ريال",
        "YEV لغة 2026!", "سطر أول\nسطر ثانٍ gy", "Hello World"
    ];
    let scales: List<Int> = [1000, 2000, 3500];
    var si = 0;
    while si < scales.len() {
        var i = 0;
        while i < texts.len() {
            println("probe " + probe(&texts[i], scales[si]));
            i = i + 1;
        }
        si = si + 1;
    }
    println("stack4 " + probe(&"ب\u{651}\u{64e}\u{653}\u{670}",
                              3500));
    println("zwj_eq " + gfx_int_to_string(
        gfx_measure_text_milli(&"ب\u{200d}ب", 3000)
        - gfx_measure_text_milli(&"بب", 3000)));
    println("zwj " + probe(&"ب\u{200d}ب", 3000));
    println("height " + gfx_int_to_string(
        gfx_text_height_milli(&"x", 1000)) + " "
        + gfx_int_to_string(gfx_text_height_milli(&"x", 500))
        + " " + gfx_int_to_string(
            gfx_text_height_milli(&"x\ny", 2000)));
    var ctx = gfx_context_new(300, 100, GFX_WHITE);
    gfx_context_clip_rect(&mut ctx, 0, 0, 30, 10);
    drawText(&mut ctx, 0, 0, &"Hello World سلام", 3);
    var cmaxx = 0 - 1;
    var cmaxy = 0 - 1;
    var y = 0;
    while y < ctx.canvas.h {
        var x = 0;
        while x < ctx.canvas.w {
            if ctx.canvas.pixels[y * ctx.canvas.w + x]
                != 16777215 {
                if x > cmaxx { cmaxx = x; }
                if y > cmaxy { cmaxy = y; }
            }
            x = x + 1;
        }
        y = y + 1;
    }
    println("clip " + gfx_int_to_string(cmaxx) + " "
        + gfx_int_to_string(cmaxy));
    let lines = gfx_wrap_text_milli(
        &"نص طويل جدا يفيض عن الصندوق المتاح للعرض", 120, 2000);
    var widest = 0;
    var i = 0;
    while i < lines.len() {
        let lw = gfx_measure_text_milli(&lines[i], 2000);
        if lw > widest { widest = lw; }
        i = i + 1;
    }
    println("wrap " + gfx_int_to_string(lines.len()) + " "
        + gfx_int_to_string(widest));
    let e = gfx_ellipsize_milli(
        &"نص طويل جدا يفيض عن الصندوق المتاح", 100, 2000);
    println("ellip " + gfx_int_to_string(
        gfx_measure_text_milli(&e, 2000)) + " "
        + gfx_int_to_string(e.len()));
    var lc = gfx_canvas_new(400, 200, GFX_WHITE);
    let _ = gfx_draw_arabic(&mut lc, 50, 50, &"آيّ شمس",
                            GFX_BLACK, 3);
    var lminy = 99999;
    var lmaxy = 0 - 1;
    y = 0;
    while y < lc.h {
        var x = 0;
        while x < lc.w {
            if lc.pixels[y * lc.w + x] != 16777215 {
                if y - 50 < lminy { lminy = y - 50; }
                if y - 50 > lmaxy { lmaxy = y - 50; }
            }
            x = x + 1;
        }
        y = y + 1;
    }
    println("legacy " + gfx_int_to_string(lminy) + " "
        + gfx_int_to_string(lmaxy) + " "
        + gfx_int_to_string(gfx_arabic_text_height(3)));
    return 0;
}
''' % (ROOT / "std/gfx.yev")
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "clip.yev"
        src.write_text(prog)
        out = pathlib.Path(td) / "clip"
        build = subprocess.run(
            [str(yevc), "build", str(src), "-o", str(out), "--opt"],
            capture_output=True, text=True)
        check("behavioural program builds", build.returncode == 0)
        if build.returncode == 0:
            run = subprocess.run([str(out)], capture_output=True,
                                 text=True)
            lines = run.stdout.strip().splitlines()
            probes = [ln.split()[1] for ln in lines
                      if ln.startswith("probe ")]
            check("27 sample renders present", len(probes) == 27)
            check("no ink outside measured box (common text)",
                  all(p.split("/")[0] == "0" for p in probes))
            check("draw return == measure",
                  all(p.split("/")[3] == p.split("/")[4]
                      for p in probes))
            stack = [ln.split()[1] for ln in lines
                     if ln.startswith("stack4 ")][0].split("/")
            # 4 stacked marks rise above the box but must not
            # touch the coverage edge (pad_top = 16 at 3500).
            check("stacked marks uncropped by coverage pad",
                  -16 < int(stack[1]) < 0)
            check("ZWJ measure == joined measure",
                  "zwj_eq 0" in lines)
            zwj = [ln.split()[1] for ln in lines
                   if ln.startswith("zwj ")][0].split("/")
            check("ZWJ ink inside measured width",
                  zwj[0] == "0" and int(zwj[2]) < int(zwj[3]))
            check("height 13 / ceil at 500 / two lines",
                  "height 13 7 52" in lines)
            clip = [ln.split()[1:] for ln in lines
                    if ln.startswith("clip ")][0]
            check("context clip honoured",
                  int(clip[0]) < 30 and int(clip[1]) < 10)
            wrap = [ln.split()[1:] for ln in lines
                    if ln.startswith("wrap ")][0]
            check("wrap lines fit measured width",
                  int(wrap[0]) >= 3 and int(wrap[1]) <= 120)
            ellip = [ln.split()[1:] for ln in lines
                     if ln.startswith("ellip ")][0]
            check("ellipsis fits measured width",
                  int(ellip[0]) <= 100 and int(ellip[1]) > 3)
            legacy = [ln.split()[1:] for ln in lines
                      if ln.startswith("legacy ")][0]
            check("legacy arabic ink inside its height",
                  int(legacy[0]) >= 0
                  and int(legacy[1]) < int(legacy[2]))
else:
    print("skip - yevc not built")

print(f"closure38-b checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
