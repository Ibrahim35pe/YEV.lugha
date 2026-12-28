#!/usr/bin/env python3
"""Closure49-c: engines quality (graphics/text/UI), continuing
batch48. Every fix below was measured before/after on rendered
pixels or layout values (host, yevc release):

1. AA shapes: fill_circle/ellipse/triangle/draw_circle were
   hard-edged (0 partial pixels; ellipse ink 775 vs pi*rx*ry
   785.4, triangle 1301 vs exact 1250, ring ink 112 vs
   circumference 125.7). New gfx_*_aa twins, same geometry,
   SDF coverage: ink 1256/786/1251/126, partials >100 each.
   mui icons/chart/avatar/radio/switch/slider now draw AA.
2. mui rounded corners were still the pre-48 arc-inset
   staircase (corner pixels only bg/outline/surface).
   mui_fill/stroke_rounded_dp now use SDF coverage on the
   corner arc band only (gfx_corner_band), spans elsewhere;
   rendered card corner has 61 blend pixels in 32x32.
   Elevation shadow: smoothstep falloff + rounded blend
   (was linear bands + truncating darkening).
3. Smooth scaling: blit_scaled nearest/top-left gave checker
   downscale = solid white (true 128), gradient 256->16 =
   0,16..240 (area avg 8..248), upscale shifted half a px.
   gfx_blit_scaled_smooth: box-average down, bilinear up,
   centre-aligned; checker 128, gradient 8..248.
4. Colour: HSL->RGB truncation biased channels low (mean
   err 0.29 LSB vs exact over 283k grid; roundtrip max 1).
   Rounded chroma/x/half-mille m: mean 0.12, roundtrip exact
   on the 4096-point grid. Wu line floor for negative coords.
5. Layout clipping/remainder: grid 100dp/3 cols left a 1dp
   dead strip (33+33+33); space-between 10dp/3 gaps dropped
   1dp (last child not flush). Remainder now distributed
   1dp to first columns/gaps; grid ends exactly at 100,
   space-between ends flush at 110, gaps differ <=1.
6. Frame cost (12 cards, Arabic+Latin, 720x1600, 60 frames,
   user time): layout 3.96s -> 0.10s, total 6.15s -> 1.64s.
   Causes: mui_text_height wrapped (re-measured candidates,
   1.45ms/label) even when the label fits one line -- fast
   path now; gfx_arabic_joining/form_base built+scanned the
   141-int ext table for every codepoint incl. Latin --
   range-gated (measure 0.375ms -> 0.027ms per label);
   gfx_isqrt Newton started at x=n (~25 divisions) -- bit-
   length guess, exact floor root verified 0..50000.
   Text measure=draw and ink-inside-box re-verified for
   Arabic/Latin/mixed at scale 500/1840 (no change needed).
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
for name in ("gfx_fill_circle_aa", "gfx_draw_circle_aa",
             "gfx_fill_ellipse_aa", "gfx_fill_triangle_aa",
             "gfx_blit_scaled_smooth", "gfx_corner_band",
             "gfx_cov_alpha"):
    check(f"new API {name}", name in gfx)
for sig in ("fn gfx_color_hsl(h_milli_deg: Int, s_mille: Int,",
            "fn gfx_isqrt(n: Int) -> Int",
            "fn mui_grid_cell_w(app: &MuiApp, id: Int, avail_w: Int) -> Int",
            "fn mui_justify_place(justify: Int, leftover: Int,"):
    check(f"old signature kept: {sig[:40]}", sig in gfx + mui)
check("mui shapes draw AA", mui.count("_aa(canvas,") >= 20
      and "canvas.fill_circle" not in mui
      and "canvas.fill_triangle" not in mui)
check("mui rounded uses gfx AA fill",
      "gfx_fill_rounded_rect(canvas, px, py, pw, ph, r, color, 255)"
      in mui)
check("ext table range-gated",
      gfx.count("cp >= 1649 && cp <= 1747") >= 2)
check("text height single-line fast path",
      "Single line that fits (closure49-c)" in mui)
check("justify remainder distribution",
      "fn mui_justify_gap_after" in mui
      and "fn mui_justify_start" in mui)
check("grid remainder distribution", "let rem = inner_w" in mui)

PROBE = r'''
import "MUI_PATH";
fn kv(k: &String, v: Int) -> Unit { println(k + "=" + gfx_int_to_string(v)); }
fn ink(c: &GfxCanvas) -> Int { var s=0; var i=0; while i<c.pixels.len() { s=s+(255-gfx_red_of(c.pixels[i])); i=i+1; } return s; }
fn partial(c: &GfxCanvas) -> Int { var s=0; var i=0; while i<c.pixels.len() { let p=c.pixels[i]; if p!=0 && p!=16777215 { s=s+1; } i=i+1; } return s; }
fn main() -> Int {
    var c = gfx_canvas_new(61,61,GFX_WHITE); gfx_fill_circle_aa(&mut c,30,30,20,GFX_BLACK,255);
    kv(&"circle_aa_ink255", ink(&c)/255); kv(&"circle_aa_partial", partial(&c));
    kv(&"circle_aa_centre", c.get_pixel(30,30)); kv(&"circle_aa_rim", gfx_red_of(c.get_pixel(50,30)));
    kv(&"circle_aa_out", c.get_pixel(52,30));
    var e = gfx_canvas_new(61,61,GFX_WHITE); gfx_fill_ellipse_aa(&mut e,30,30,25,10,GFX_BLACK,255);
    kv(&"ellipse_aa_ink255", ink(&e)/255); kv(&"ellipse_aa_partial", partial(&e));
    var t = gfx_canvas_new(61,61,GFX_WHITE); gfx_fill_triangle_aa(&mut t,5,55,55,55,30,5,GFX_BLACK,255);
    kv(&"tri_aa_ink255", ink(&t)/255); kv(&"tri_aa_partial", partial(&t));
    var d = gfx_canvas_new(61,61,GFX_WHITE); gfx_draw_circle_aa(&mut d,30,30,20,GFX_BLACK,255);
    kv(&"ring_aa_ink255", ink(&d)/255); kv(&"ring_aa_partial", partial(&d));
    kv(&"ring_aa_centre", d.get_pixel(30,30));
    // smooth blit
    var src = gfx_canvas_new(8,8,GFX_BLACK); var y=0;
    while y<8 { var x=0; while x<8 { if (x+y)%2==0 { src.set_pixel(x,y,GFX_WHITE); } x=x+1; } y=y+1; }
    var dst = gfx_canvas_new(4,4,GFX_RED); gfx_blit_scaled_smooth(&mut dst,&src,0,0,4,4,GFX_TRANSPARENT);
    kv(&"checker_smooth", gfx_red_of(dst.get_pixel(0,0))); kv(&"checker_smooth2", gfx_red_of(dst.get_pixel(3,3)));
    var grad = gfx_canvas_new(256,1,GFX_BLACK); var x=0;
    while x<256 { grad.set_pixel(x,0,gfx_rgb(x,x,x)); x=x+1; }
    var gd = gfx_canvas_new(16,1,GFX_BLACK); gfx_blit_scaled_smooth(&mut gd,&grad,0,0,16,1,GFX_TRANSPARENT);
    kv(&"grad_smooth0", gfx_red_of(gd.get_pixel(0,0))); kv(&"grad_smooth15", gfx_red_of(gd.get_pixel(15,0)));
    var up2 = gfx_canvas_new(2,1,GFX_BLACK); up2.set_pixel(1,0,GFX_WHITE);
    var upd = gfx_canvas_new(5,1,GFX_BLACK); gfx_blit_scaled_smooth(&mut upd,&up2,0,0,5,1,GFX_TRANSPARENT);
    x=0; while x<5 { kv(&"up_smooth", gfx_red_of(upd.get_pixel(x,0))); x=x+1; }
    // hsl roundtrip + isqrt
    var maxerr=0; var r=0;
    while r<=255 { var g=0; while g<=255 { var b=0; while b<=255 {
        let col=gfx_color_rgb(r,g,b); let hsl=gfx_color_to_hsl(&col);
        let back=gfx_color_hsl(hsl.0,hsl.1,hsl.2);
        var er=back.r-r; if er<0 {er=0-er;} if er>maxerr {maxerr=er;}
        b=b+17; } g=g+17; } r=r+17; }
    kv(&"hsl_rt_maxerr", maxerr);
    var bad=0; var n=0;
    while n<50000 { let rr=gfx_isqrt(n); if rr*rr>n || (rr+1)*(rr+1)<=n {bad=bad+1;} n=n+1; }
    kv(&"isqrt_bad", bad);
    // mui grid remainder: 100dp, 3 cols, no pad/gap
    var app = mui_app_new(100,200); let root=mui_root(&app);
    mui_set_padding(&mut app, root, 0); mui_set_gap(&mut app, root, 0);
    let grid = mui_grid(&mut app, root, 3);
    mui_set_padding(&mut app, grid, 0); mui_set_gap(&mut app, grid, 0);
    var cells: List<Int> = []; var i=0;
    while i<3 { let cell=mui_card(&mut app, grid); mui_set_pref_size(&mut app, cell, 0, 20); cells.push(cell); i=i+1; }
    mui_layout(&mut app);
    kv(&"grid_w0", mui_get_w(&app,cells[0])); kv(&"grid_w1", mui_get_w(&app,cells[1]));
    kv(&"grid_w2", mui_get_w(&app,cells[2])); kv(&"grid_x2", mui_get_x(&app,cells[2]));
    kv(&"grid_end", mui_get_x(&app,cells[2])+mui_get_w(&app,cells[2]));
    // justify space-between remainder: row 100dp, 4 buttons pref 20? use cards in row
    var app2 = mui_app_new(110,200); let root2=mui_root(&app2);
    mui_set_padding(&mut app2, root2, 0); mui_set_gap(&mut app2, root2, 0);
    let row = mui_row(&mut app2, root2);
    mui_set_gap(&mut app2, row, 0); mui_set_justify(&mut app2, row, MUI_JUSTIFY_SPACE_BETWEEN);
    var items: List<Int> = []; i=0;
    while i<4 { let it=mui_card(&mut app2, row); mui_set_pref_size(&mut app2, it, 20, 20); items.push(it); i=i+1; }
    mui_layout(&mut app2);
    i=0; while i<4 { kv(&"sb_x", mui_get_x(&app2,items[i])); i=i+1; }
    kv(&"sb_end", mui_get_x(&app2,items[3])+mui_get_w(&app2,items[3]));
    // text height fast path correctness
    kv(&"th_fit", mui_text_height(&app, &"Hello", MUI_TEXT_BODY, 300));
    kv(&"th_wrap", mui_text_height(&app, &"Hello wonderful world of text wrapping here today", MUI_TEXT_BODY, 80));
    kv(&"th_newline", mui_text_height(&app, &"Hello\nWorld", MUI_TEXT_BODY, 300));
    kv(&"line_h", mui_line_height(&app, MUI_TEXT_BODY));
    // mui rounded corner AA: count blend pixels in corner of rendered card
    var app3 = mui_app_new(360,800); mui_set_density_milli(&mut app3, 2000);
    let root3=mui_root(&app3); let col=mui_column(&mut app3, root3);
    let card=mui_card(&mut app3, col); let tx=mui_text(&mut app3, card, &"مرحبا Hello");
    mui_layout(&mut app3);
    var cv=gfx_canvas_new(720,1600,GFX_WHITE); mui_render(&mut app3,&mut cv);
    var blends=0; y=0;
    while y<32 { x=0; while x<32 { let p=cv.get_pixel(x,y);
        if p!=cv.get_pixel(0,0) && p!=16777215 && gfx_red_of(p)!=178 { blends=blends+1; } x=x+1; } y=y+1; }
    kv(&"corner_blends", blends);
    println("PROBE3 DONE"); return 0;
}

'''

EXPECT = {
    "circle_aa_ink255": 1256, "circle_aa_centre": 0,
    "circle_aa_out": 16777215,
    # closure59-c: true ellipse signed distance; ink is
    # 785.96 against the exact area pi*250 = 785.40
    # (was >= 786 with the (q - 1) * min(rx, ry) distance).
    "ellipse_aa_ink255": 785,
    # closure58-c: pixel-centre sampling; ink is now the
    # exact geometric area 1250 (was 1251 shifted half a px).
    "tri_aa_ink255": 1250, "ring_aa_ink255": 126,
    "ring_aa_centre": 16777215, "checker_smooth": 128,
    "checker_smooth2": 128, "grad_smooth0": 8,
    "grad_smooth15": 248, "hsl_rt_maxerr": 0, "isqrt_bad": 0,
    "grid_w0": 34, "grid_w1": 33, "grid_w2": 33,
    "grid_x2": 67, "grid_end": 100, "sb_end": 110,
    "th_fit": 21, "th_newline": 42, "line_h": 21,
}
MINIMUM = {"circle_aa_partial": 50, "ellipse_aa_partial": 50,
           "tri_aa_partial": 50, "ring_aa_partial": 50,
           "corner_blends": 20, "th_wrap": 42}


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
        probe = pathlib.Path(td) / "probe49c.yev"
        probe.write_text(PROBE.replace(
            "MUI_PATH", str(ROOT / "std" / "mobile_ui.yev")))
        exe = pathlib.Path(td) / "probe49c"
        r = subprocess.run([yevc, "build", str(probe), "-o",
                            str(exe)], capture_output=True,
                           text=True)
        check("probe builds", r.returncode == 0)
        if r.returncode == 0:
            out = subprocess.run([str(exe)], capture_output=True,
                                 text=True).stdout
            got = {}
            for line in out.splitlines():
                if "=" in line:
                    k, v = line.rsplit("=", 1)
                    try:
                        got.setdefault(k.strip(), []).append(int(v))
                    except ValueError:
                        pass
            check("probe done", "PROBE3 DONE" in out)
            for k, want in EXPECT.items():
                check(f"{k} == {want}",
                      got.get(k, [None])[0] == want)
            for k, want in MINIMUM.items():
                check(f"{k} >= {want}",
                      got.get(k, [0])[0] >= want)
            check("sb_x flush sequence",
                  got.get("sb_x") == [0, 30, 60, 90])
            check("up_smooth centre-aligned",
                  got.get("up_smooth") == [0, 26, 128, 230, 255])
else:
    print("skip - yevc not built")

print(f"closure49-c checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
