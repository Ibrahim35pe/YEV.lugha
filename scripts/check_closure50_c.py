#!/usr/bin/env python3
"""Closure50-c: engines graphics/text/UI quality (colours,
graphics, Arabic writing), continuing batch48/49-c. Every fix
was measured before/after on rendered pixels or layout values
(host, yevc release; phone responsiveness of the new AA paths
remains unproven until an app built on them is tried on a
device):

GFX
1. AA arc/pie/path-fill/thick-line/stroke-path/ellipse-outline
   (all measured 0 partial pixels before; arc ink 344 vs true
   283+ caps, quarter pie 730 vs 707). Analytic coverage:
   arc ink 290 (= pi*r*t + round caps), quarter pie 707,
   1% pie slice ink 31. gfx_draw_arc/gfx_fill_pie delegate.
2. Alpha single-blend: thick line / stroke path at alpha 128
   measured centre 7/255 (stamp overlap compounding), now
   127 including joins. Context drawLine/drawRect/drawCircle/
   drawPath: AA, clip-honouring (path stroke painted at x=50
   under a 30px clip before), corner = edge alpha, ellipse
   under non-uniform scale.
3. Adaptive curve flattening (fixed 24 steps put chords
   1.3px off a 1000px cubic; now 126 pts, length 1996/2000)
   and fill_path flattening once instead of per pixel.
4. Bitmap: bilinear on 1xN strips (255 -> 128 at midpoint);
   drawImage area-weighted downscale (8x8 checker at 4x4:
   white -> true 128) + bilinear upscale, premultiplied.
5. Gradient pixel-centre sampling (0..100 fill: 0/252 ->
   1/254). Colour: #RGBA hex, HSV + exact roundtrip, HSL
   shortest-arc lerp (red->blue midpoint magenta, not mud).
6. Bidi: LRM/RLM/ALM/WJ classes, '+' is ES, UAX#9 W7
   (embedded "abc 123" keeps order inside Arabic). Wrap
   breaks after hyphen/slash/Arabic punctuation/ZWSP, tab
   whitespace. Clusters: skin tone, VS16, flag pair, keycap.
7. Font coverage 680 -> 1477 glyphs: Arabic signs/ligatures
   (Allah/basmala), Latin Extended-A, Hebrew, Greek,
   Cyrillic, punctuation/currency/arrows/math/geometric.
   (Ruble/double-arrow/ballot-x/star codepoints are absent
   from the source fonts and remain missing.)
8. Synthetic bold: weight 900 vs 400 was 0 differing pixels;
   now thickens and measures wider by the drawn offset.

MUI
9. dp edge conversion: adjacent 10dp tiles at density 2625
   left a 1px white seam; edge-difference spans share edges.
10. Group opacity for every kind (button at opacity 0
    painted 9356 primary px; now 0, nested composes).
11. Progress indeterminate clipped to track (spilled
    2208px left over a sweep); slider thumb inset by its
    radius (spilled both ends), tap mapping matches.
12. Charts: exact pie wedges ([98,1,1] slices 14152/0/0 ->
    small slices ~115px each), slot remainder distributed,
    rounded bars, AA line, negative values on a zero
    baseline, bar height rounded (54 -> 55).
13. Icons AA strokes, back arrow mirrors in RTL, real
    5-point star. Avatar ellipse (non-square spilled).
    App-bar title avoids leading children in RTL too.
    Elevation strip fades at its ends. Scroll/root clip
    restores all four spill sides incl. shadows.
14. Wrap/fit decisions in pixels (sub-dp rounding could
    overflow a box by 1px); mui_draw_wrapped uses the same
    wrap as the measure pass.
"""
import os
import re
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
for name in ("gfx_draw_arc_aa", "gfx_fill_pie_aa",
             "gfx_fill_path_aa", "gfx_draw_line_thick_aa",
             "gfx_stroke_path_aa", "gfx_draw_ellipse_aa",
             "gfx_atan2_milli_deg", "gfx_color_hsv",
             "gfx_color_to_hsv", "gfx_lerp_color_hsl",
             "gfx_gradient_t_at_pixel", "gfx_resample_weights",
             "gfx_measure_text_milli_weighted",
             "gfx_draw_text_milli_weighted",
             "gfx_path_curve_steps", "gfx_path_contains_flat"):
    check(f"new gfx API {name}", name in gfx)
for name in ("mui_dp_edge_px", "mui_text_width_weighted",
             "mui_wrap_lines_weighted", "mui_fit_text_weighted",
             "mui_draw_wrapped_weighted", "mui_chart_min",
             "mui_render_node_inner", "mui_text_fits_px"):
    check(f"new mui API {name}", name in mui)
for sig in ("fn gfx_draw_arc(canvas: &mut GfxCanvas, cx: Int, cy: Int, r: Int,",
            "fn gfx_fill_pie(canvas: &mut GfxCanvas, cx: Int, cy: Int, r: Int,",
            "fn gfx_gradient_t_at(g: &GfxGradient, x: Int, y: Int) -> Int",
            "fn drawImage(canvas: &mut GfxCanvas, bitmap: &GfxBitmap, dx: Int,",
            "fn mui_text_width(app: &MuiApp, text: &String, style: Int) -> Int",
            "fn mui_wrap_lines(app: &MuiApp, text: &String, style: Int,",
            "fn mui_render_node(app: &MuiApp, id: Int, canvas: &mut GfxCanvas,"):
    check(f"old signature kept: {sig[:44]}", sig in gfx + mui)
# Batch70-d: the embedded font later grew past the 1477 glyphs
# of batch50 (3619 at batch70), so assert coverage never drops
# below the batch50 floor instead of an exact stale count.
_m = re.search(r"(\d+) glyphs,", gfx)
check("font glyph count >= 1477",
      _m is not None and int(_m.group(1)) >= 1477)
check("app bar RTL lead avoidance",
      "Title sits after any leading action children" in mui
      and "in both directions (closure50-c" in mui)
check("scroll clip four sides", "all four sides (the old" in mui)

PROBE = r'''
import "MUI_PATH";
fn kv(k: &String, v: Int) -> Unit { println(k + "=" + gfx_int_to_string(v)); }
fn ks(k: &String, v: &String) -> Unit { println(k + "=" + v); }
fn ink(c: &GfxCanvas) -> Int { var s=0; var i=0; while i<c.pixels.len() { s=s+(255-gfx_red_of(c.pixels[i])); i=i+1; } return s; }
fn partial(c: &GfxCanvas) -> Int { var s=0; var i=0; while i<c.pixels.len() { let p=c.pixels[i]; if p!=0 && p!=16777215 { s=s+1; } i=i+1; } return s; }
fn count_color(c: &GfxCanvas, col: Int) -> Int { var s=0; var i=0; while i<c.pixels.len() { if c.pixels[i]==col { s=s+1; } i=i+1; } return s; }
fn main() -> Int {
    var a1=gfx_canvas_new(81,81,GFX_WHITE); gfx_draw_arc(&mut a1,40,40,30,0,180000,GFX_BLACK,3);
    kv(&"arc_ink255", ink(&a1)/255); kv(&"arc_partial", partial(&a1));
    var p1=gfx_canvas_new(81,81,GFX_WHITE); gfx_fill_pie(&mut p1,40,40,30,0-90000,90000,GFX_BLACK,255);
    kv(&"pie_quarter_ink255", ink(&p1)/255); kv(&"pie_quarter_partial", partial(&p1));
    var path=gfx_path_new(); gfx_path_move_to(&mut path,10,70); gfx_path_cubic_to(&mut path,10,10,70,10,70,70); gfx_path_close(&mut path);
    var p2=gfx_canvas_new(81,81,GFX_WHITE); gfx_fill_path_aa(&mut p2,&path,GFX_BLACK,255,GFX_FILL_NONZERO);
    kv(&"path_aa_partial", partial(&p2));
    var l1=gfx_canvas_new(60,30,GFX_WHITE); gfx_draw_line_alpha(&mut l1,5,15,54,15,GFX_BLACK,128,5);
    kv(&"thick_alpha_centre", gfx_red_of(l1.get_pixel(30,15)));
    var paint=gfx_paint_stroke(GFX_BLACK,5); paint.alpha=128;
    var sp=gfx_path_new(); gfx_path_move_to(&mut sp,5,15); gfx_path_line_to(&mut sp,30,15); gfx_path_line_to(&mut sp,30,25);
    var l2=gfx_canvas_new(60,30,GFX_WHITE); gfx_stroke_path(&mut l2,&sp,&paint);
    kv(&"stroke_alpha_centre", gfx_red_of(l2.get_pixel(20,15)));
    kv(&"stroke_alpha_join", gfx_red_of(l2.get_pixel(30,15)));
    var l3=gfx_canvas_new(60,30,GFX_WHITE); gfx_stroke_path_aa(&mut l3,&sp,&paint);
    kv(&"stroke_aa_centre", gfx_red_of(l3.get_pixel(20,15)));
    kv(&"stroke_aa_partial", partial(&l3));
    kv(&"atan2_3_7", gfx_atan2_milli_deg(3,7));
    var maxerr=0; var r=0;
    while r<=255 { var g=0; while g<=255 { var b=0; while b<=255 {
        let col=gfx_color_rgb(r,g,b); let hsv=gfx_color_to_hsv(&col);
        let back=gfx_color_hsv(hsv.0,hsv.1,hsv.2);
        var er=back.r-r; if er<0 {er=0-er;} if er>maxerr {maxerr=er;}
        var eg=back.g-g; if eg<0 {eg=0-eg;} if eg>maxerr {maxerr=eg;}
        var eb=back.b-b; if eb<0 {eb=0-eb;} if eb>maxerr {maxerr=eb;}
        b=b+17; } g=g+17; } r=r+17; }
    kv(&"hsv_rt_maxerr", maxerr);
    kv(&"hsl_lerp_red_blue_mid", gfx_lerp_color_hsl(GFX_RED,GFX_BLUE,500));
    match gfx_color_parse_hex(&"#f008") { Some(c) => { kv(&"hex4_r",c.r); kv(&"hex4_a",c.a); }, None => kv(&"hex4_a",0-1) };
    var big=gfx_path_new(); gfx_path_move_to(&mut big,0,1000); gfx_path_cubic_to(&mut big,0,0,1000,0,1000,1000);
    let flat=gfx_path_flatten(&big); kv(&"big_curve_pts", flat.0.len()/2);
    kv(&"big_curve_len", gfx_path_length(&big));
    // gradient pixel centres
    var gg=gfx_gradient_linear(0,0,100,0); gfx_gradient_add_stop(&mut gg,0,GFX_BLACK,255); gfx_gradient_add_stop(&mut gg,1000,GFX_WHITE,255);
    var gc=gfx_canvas_new(100,4,GFX_WHITE); gfx_fill_rect_gradient(&mut gc,0,0,100,4,&gg);
    kv(&"grad_first", gfx_red_of(gc.get_pixel(0,0))); kv(&"grad_last", gfx_red_of(gc.get_pixel(99,0)));
    // bitmap / drawImage
    var bm=gfx_bitmap_new(1,2,GFX_BLACK,255); bm.canvas.set_pixel(0,1,GFX_WHITE);
    let smp=gfx_bitmap_sample(&bm,0,500,GFX_WRAP_CLAMP,GFX_FILTER_BILINEAR);
    kv(&"bitmap_1x2_mid",gfx_red_of(smp.0));
    var chk=gfx_bitmap_new(8,8,GFX_BLACK,255); var yy=0;
    while yy<8 { var x=0; while x<8 { if (x+yy)%2==0 { chk.canvas.set_pixel(x,yy,GFX_WHITE); } x=x+1; } yy=yy+1; }
    var dc=gfx_canvas_new(4,4,GFX_RED); drawImage(&mut dc,&chk,0,0,4,4,255,GFX_FILTER_BILINEAR,GFX_WRAP_CLAMP);
    kv(&"drawimage_checker0",gfx_red_of(dc.get_pixel(0,0)));
    kv(&"drawimage_checker3",gfx_red_of(dc.get_pixel(3,3)));
    // context clip / alpha / ellipse
    var ctx=gfx_context_new(80,40,GFX_WHITE);
    ctx.paint=gfx_paint_stroke(GFX_BLACK,5); ctx.paint.alpha=128;
    gfx_context_clip_rect(&mut ctx,0,0,30,40);
    var cpath=gfx_path_new(); gfx_path_move_to(&mut cpath,5,20); gfx_path_line_to(&mut cpath,70,20);
    drawPath(&mut ctx,&cpath);
    kv(&"ctx_path_clip_x50",gfx_red_of(ctx.canvas.get_pixel(50,20)));
    kv(&"ctx_path_centre",gfx_red_of(ctx.canvas.get_pixel(15,20)));
    var ctx2=gfx_context_new(60,60,GFX_WHITE);
    ctx2.paint=gfx_paint_stroke(GFX_BLACK,3); ctx2.paint.alpha=128;
    drawRect(&mut ctx2,10,10,40,40);
    kv(&"ctx_rect_corner",gfx_red_of(ctx2.canvas.get_pixel(10,10)));
    kv(&"ctx_rect_edge",gfx_red_of(ctx2.canvas.get_pixel(30,10)));
    var ctx3=gfx_context_new(100,60,GFX_WHITE);
    ctx3.paint=gfx_paint_new(GFX_BLACK);
    gfx_context_scale(&mut ctx3,2000,1000);
    drawCircle(&mut ctx3,25,30,10);
    kv(&"ctx_ellipse_wide",ctx3.canvas.get_pixel(68,30));
    kv(&"ctx_ellipse_tall_out",ctx3.canvas.get_pixel(50,48));
    // bidi / wrap / cluster / font
    kv(&"bd_lrm",gfx_bidi_class(8206)); kv(&"bd_rlm",gfx_bidi_class(8207));
    kv(&"bd_alm",gfx_bidi_class(1564)); kv(&"bd_wj",gfx_bidi_class(8288));
    kv(&"bd_plus",gfx_bidi_class(43));
    let txt="مرحبا abc 123 عالم";
    let cps=gfx_utf8_decode(&txt);
    let order=gfx_bidi_visual_order(&cps,true);
    var vis=""; var i=0;
    while i<order.len() { vis += gfx_utf8_encode_one(cps[order[i]]); i=i+1; }
    ks(&"bidi_w7_visual", &vis);
    let lines=gfx_wrap_text_milli(&"hello-world-again-today",60,1840);
    ks(&"wrap_hyphen_first",&lines[0]);
    let lines2=gfx_wrap_text_milli(&"example/path/to/file",80,1840);
    ks(&"wrap_slash_first",&lines2[0]);
    var c1: List<Int> = [97,127997]; kv(&"cluster_skin",gfx_text_cluster_end(&c1,0));
    var c2: List<Int> = [10084,65039]; kv(&"cluster_vs16",gfx_text_cluster_end(&c2,0));
    var c3: List<Int> = [127462,127463,97]; kv(&"cluster_flag",gfx_text_cluster_end(&c3,0));
    var c4: List<Int> = [49,65039,8419]; kv(&"cluster_keycap",gfx_text_cluster_end(&c4,0));
    var probes: List<Int> = [1536,1542,1757,1765,65010,65021,256,287,304,350,945,969,1072,1103,8208,8224,8240,171,187,8361,8596,9679,9675,9632,9650,9829,1488,1513];
    var missing=0; i=0;
    while i<probes.len() { if gfx_font_meta(probes[i]).len()==0 { missing=missing+1; } i=i+1; }
    kv(&"font_missing",missing);
    kv(&"measure_400",gfx_measure_text_milli_weighted(&"مرحبا Hello",1840,400));
    kv(&"measure_900",gfx_measure_text_milli_weighted(&"مرحبا Hello",1840,900));
    // mui dp seams
    var app=mui_app_new(200,100); mui_set_density_milli(&mut app,2625);
    var cv=gfx_canvas_new(100,10,GFX_WHITE);
    mui_fill_dp(&app,&mut cv,0,0,10,4,GFX_BLACK);
    mui_fill_dp(&app,&mut cv,10,0,10,4,GFX_BLACK);
    mui_fill_dp(&app,&mut cv,20,0,10,4,GFX_BLACK);
    var gaps=0; var x=0; while x<79 { if cv.get_pixel(x,0)==GFX_WHITE { gaps=gaps+1; } x=x+1; }
    kv(&"tile_gaps",gaps);
    // opacity + bold
    var app2=mui_app_new(200,200); let r2=mui_root(&app2); let col2=mui_column(&mut app2,r2);
    let btn=mui_button(&mut app2,col2,&"Hi"); mui_set_opacity(&mut app2,btn,0); mui_layout(&mut app2);
    var cv0=gfx_canvas_new(200,200,GFX_WHITE); mui_render(&mut app2,&mut cv0);
    kv(&"opacity0_primary_px", count_color(&cv0, app2.scheme.primary));
    mui_set_opacity(&mut app2,btn,255);
    var cv255=gfx_canvas_new(200,200,GFX_WHITE); mui_render(&mut app2,&mut cv255);
    kv(&"opacity255_primary_px", count_color(&cv255, app2.scheme.primary));
    var app3=mui_app_new(200,200); let r3=mui_root(&app3); let col3=mui_column(&mut app3,r3);
    let t1=mui_text(&mut app3,col3,&"مرحبا Hello"); mui_set_font(&mut app3,t1,0,900,MUI_TEXT_BODY);
    mui_layout(&mut app3);
    var cvb=gfx_canvas_new(200,200,GFX_WHITE); mui_render(&mut app3,&mut cvb);
    mui_set_font(&mut app3,t1,0,400,MUI_TEXT_BODY);
    var cvn=gfx_canvas_new(200,200,GFX_WHITE); mui_render(&mut app3,&mut cvn);
    var diff=0; i=0; while i<cvb.pixels.len() { if cvb.pixels[i]!=cvn.pixels[i] { diff=diff+1; } i=i+1; }
    kv(&"bold_diff_px",diff);
    // progress / slider spill
    var app4=mui_app_new(200,200); let r4=mui_root(&app4); mui_set_padding(&mut app4,r4,20);
    let col4=mui_column(&mut app4,r4); mui_set_padding(&mut app4,col4,0);
    let pr=mui_progress(&mut app4,col4,&"p",0); mui_set_indeterminate(&mut app4,pr,true);
    let sl=mui_slider(&mut app4,col4,&"s",0,100,0);
    mui_layout(&mut app4);
    var spill=0; var t=0;
    while t<60 { mui_tick(&mut app4,29);
        var cv4=gfx_canvas_new(200,200,GFX_WHITE); mui_render(&mut app4,&mut cv4);
        yy=mui_get_y(&app4,pr); while yy<mui_get_y(&app4,pr)+mui_get_h(&app4,pr) {
            x=0; while x<mui_get_x(&app4,pr) { if cv4.get_pixel(x,yy)==app4.scheme.primary { spill=spill+1; } x=x+1; }
            x=mui_get_x(&app4,pr)+mui_get_w(&app4,pr); while x<200 { if cv4.get_pixel(x,yy)==app4.scheme.primary { spill=spill+1; } x=x+1; }
            yy=yy+1; }
        t=t+1; }
    kv(&"prog_spill_total",spill);
    var cv5=gfx_canvas_new(200,200,GFX_WHITE); mui_render(&mut app4,&mut cv5);
    var sleft=0; yy=0; while yy<200 { x=0; while x<mui_get_x(&app4,sl) { if cv5.get_pixel(x,yy)==app4.scheme.primary { sleft=sleft+1; } x=x+1; } yy=yy+1; }
    kv(&"slider_min_spill",sleft);
    mui_set_value(&mut app4,sl,100);
    var cv6=gfx_canvas_new(200,200,GFX_WHITE); mui_render(&mut app4,&mut cv6);
    var sright=0; yy=0; while yy<200 { x=mui_get_x(&app4,sl)+mui_get_w(&app4,sl); while x<200 { if cv6.get_pixel(x,yy)==app4.scheme.primary { sright=sright+1; } x=x+1; } yy=yy+1; }
    kv(&"slider_max_spill",sright);
    // chart pie / bars / negative
    var app7=mui_app_new(200,200); let r7=mui_root(&app7); mui_set_padding(&mut app7,r7,0);
    let col7=mui_column(&mut app7,r7); mui_set_padding(&mut app7,col7,0);
    let ch=mui_chart(&mut app7,col7,&"ch",MUI_CHART_PIE);
    var d7: List<Int> = [98,1,1]; mui_chart_set_data(&mut app7,ch,&d7); mui_layout(&mut app7);
    var cv7=gfx_canvas_new(200,200,GFX_WHITE); mui_render(&mut app7,&mut cv7);
    kv(&"pie_slice1_px",count_color(&cv7,mui_chart_color(&app7,1)));
    kv(&"pie_slice2_px",count_color(&cv7,mui_chart_color(&app7,2)));
    var dbar: List<Int> = [1,3]; mui_chart_set_data(&mut app7,ch,&dbar);
    kv(&"bar_h_rounded",mui_chart_bar_height(&app7,ch,0,164));
    var dneg: List<Int> = [0-5,10]; mui_chart_set_data(&mut app7,ch,&dneg);
    kv(&"chart_min",mui_chart_min(&app7,ch));
    var app8=mui_app_new(200,200); let r8=mui_root(&app8); mui_set_padding(&mut app8,r8,0);
    let col8=mui_column(&mut app8,r8); mui_set_padding(&mut app8,col8,0);
    let ch8=mui_chart(&mut app8,col8,&"ch",MUI_CHART_BAR);
    mui_chart_set_data(&mut app8,ch8,&dneg); mui_layout(&mut app8);
    var cv8=gfx_canvas_new(200,200,GFX_WHITE); mui_render(&mut app8,&mut cv8);
    kv(&"neg_bar_px",count_color(&cv8,mui_chart_color(&app8,0)));
    // icons / avatar
    var app9=mui_app_new(100,100);
    var ic=gfx_canvas_new(48,48,GFX_WHITE); mui_draw_icon(&app9,&mut ic,MUI_ICON_BACK,0,0,48,GFX_BLACK);
    mui_set_rtl(&mut app9,true);
    var ic2=gfx_canvas_new(48,48,GFX_WHITE); mui_draw_icon(&app9,&mut ic2,MUI_ICON_BACK,0,0,48,GFX_BLACK);
    diff=0; i=0; while i<ic.pixels.len() { if ic.pixels[i]!=ic2.pixels[i] { diff=diff+1; } i=i+1; }
    kv(&"back_rtl_diff_px",diff); kv(&"back_partial",partial(&ic));
    mui_set_rtl(&mut app9,false);
    var st=gfx_canvas_new(48,48,GFX_WHITE); mui_draw_icon(&app9,&mut st,MUI_ICON_STAR,0,0,48,GFX_BLACK);
    kv(&"star_partial",partial(&st));
    kv(&"star_bottom_centre",st.get_pixel(24,45));
    var app10=mui_app_new(200,100); let r10=mui_root(&app10); mui_set_padding(&mut app10,r10,0);
    let col10=mui_column(&mut app10,r10); mui_set_padding(&mut app10,col10,0);
    let av=mui_avatar(&mut app10,col10,&"اب",&"avatar");
    mui_set_pref_size(&mut app10,av,80,40); mui_layout(&mut app10);
    var cv10=gfx_canvas_new(200,100,GFX_WHITE); mui_render(&mut app10,&mut cv10);
    var aspill=0; yy=mui_get_y(&app10,av)+mui_get_h(&app10,av)+2;
    while yy<100 { x=0; while x<200 {
        if cv10.get_pixel(x,yy)!=app10.scheme.background { aspill=aspill+1; }
        x=x+1; } yy=yy+1; }
    kv(&"avatar_spill_below2",aspill);
    println("PROBE50C DONE"); return 0;
}
'''

EXPECT = {
    "arc_ink255": 290, "pie_quarter_ink255": 707,
    "thick_alpha_centre": 127, "stroke_alpha_centre": 127,
    "stroke_alpha_join": 127, "stroke_aa_centre": 127,
    "hsv_rt_maxerr": 0, "hsl_lerp_red_blue_mid": 16711935,
    "hex4_r": 255, "hex4_a": 136, "big_curve_len": 2000,  # exact; was 1996 before closure52-c milli-px accumulation
    "grad_first": 1, "grad_last": 254, "bitmap_1x2_mid": 128,
    "drawimage_checker0": 128, "drawimage_checker3": 128,
    "ctx_path_clip_x50": 255, "ctx_path_centre": 127,
    "ctx_rect_corner": 127, "ctx_rect_edge": 127,
    "ctx_ellipse_wide": 0, "ctx_ellipse_tall_out": 16777215,
    "bd_lrm": 0, "bd_rlm": 1, "bd_alm": 2, "bd_wj": 11,
    "bd_plus": 9, "cluster_skin": 2, "cluster_vs16": 2,
    "cluster_flag": 2, "cluster_keycap": 3, "font_missing": 0,
    "tile_gaps": 0, "opacity0_primary_px": 0,
    "prog_spill_total": 0, "slider_min_spill": 0,
    "slider_max_spill": 0, "bar_h_rounded": 55,
    "chart_min": -5, "star_bottom_centre": 16777215,
    "avatar_spill_below2": 0,
}
MINIMUM = {"arc_partial": 50, "pie_quarter_partial": 50,
           "path_aa_partial": 50, "stroke_aa_partial": 50,
           "big_curve_pts": 100, "bold_diff_px": 100,
           "opacity255_primary_px": 100, "pie_slice1_px": 50,
           "pie_slice2_px": 50, "neg_bar_px": 500,
           "back_rtl_diff_px": 100, "back_partial": 50,
           "star_partial": 50}
TEXT_EXPECT = {"bidi_w7_visual": "ملاع abc 123 ابحرم",
               "wrap_hyphen_first": "hello-",
               "wrap_slash_first": "example/"}


def find_yevc():
    env = os.environ.get("YEVC")
    cands = [env] if env else []
    cands += [ROOT / "target" / "release" / "yevc",
              ROOT / "target" / "debug" / "yevc"]
    for cand in cands:
        if cand and pathlib.Path(cand).exists():
            return str(cand)
    return None


yevc = find_yevc()
if yevc:
    with tempfile.TemporaryDirectory() as td:
        probe = pathlib.Path(td) / "probe50c.yev"
        probe.write_text(PROBE.replace(
            "MUI_PATH", str(ROOT / "std" / "mobile_ui.yev")))
        exe = pathlib.Path(td) / "probe50c"
        r = subprocess.run([yevc, "build", str(probe), "-o",
                            str(exe)], capture_output=True,
                           text=True)
        check("probe builds", r.returncode == 0)
        if r.returncode == 0:
            out = subprocess.run([str(exe)], capture_output=True,
                                 text=True).stdout
            got = {}
            text_got = {}
            for line in out.splitlines():
                if "=" in line:
                    k, v = line.rsplit("=", 1)
                    text_got[k.strip()] = v
                    try:
                        got.setdefault(k.strip(), []).append(int(v))
                    except ValueError:
                        pass
            check("probe done", "PROBE50C DONE" in out)
            for k, want in EXPECT.items():
                check(f"{k} == {want}",
                      got.get(k, [None])[0] == want)
            for k, want in MINIMUM.items():
                check(f"{k} >= {want}",
                      got.get(k, [0])[0] >= want)
            for k, want in TEXT_EXPECT.items():
                check(f"{k} == {want!r}",
                      text_got.get(k) == want)
            check("measure_900 > measure_400",
                  got.get("measure_900", [0])[0]
                  > got.get("measure_400", [0])[0])
            check("atan2(3,7) within 0.05deg",
                  abs(got.get("atan2_3_7", [0])[0] - 23199) <= 50)
else:
    check("yevc built (probe must not skip)", False)

print(f"closure50-c checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
