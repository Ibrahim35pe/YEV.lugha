#!/usr/bin/env python3
"""Closure batch 65, track C (graphics/text/UI) oracle checks.

Host-only: builds a probe with yevc and asserts the exact
numeric/pixel values the batch fixed. No phone proof is
claimed; the app on Ibrahim's phone is the device check.

Defects pinned here (before -> after):
  * Resample weights normalised to per-mille rounded to
    zero past ~2000 texels per footprint: a 3000x1 black
    bitmap drawn 1x1 painted nothing (white showed
    through), half-black/half-white read 255 not 128.
    Weights are per-million exact area fractions now.
  * Smoothstep truncated: 258 at t=333, exact 258.81.
  * Gradient local fraction rounded to per-mille before
    deriving channels: stops 6 apart, white->black at
    t=1 read 212 against exact 212.5 -> 213. Gamma
    blend/lerp double-rounded (squared average, then
    root): black at alpha 128 over 1/255 grey read 0
    against the exact root 0.71 -> 1.
  * Tag characters U+E0020..U+E007F were bidi neutrals
    with a '?' advance and split the subdivision-flag
    cluster after the black flag; the BN range held the
    variation-selector supplement instead, so a real VS
    (NSM) was classed BN.
  * Syriac/Thaana were bidi R, not AL (W2 never applied
    to following digits); NKo punctuation was strong R,
    not ON; the astral RTL scripts (Adlam, Phoenician,
    Hanifi Rohingya, Sogdian, Arabic mathematical, ...)
    were neutrals and drew in logical order.
  * Combining Diacritical Marks Extended/Supplement
    (U+1AB0.., U+1DC0..) split from their base letter
    with a '?' advance.
  * a11y_reflow_ok passed any content width whenever the
    effective width reached 320 (1000px at 400% zoom in a
    1280px viewport read as reflowing); scaled font size
    truncated; contrast suggest-fg compared blend steps,
    not colour distance (0xBBBBBB on 0x888888 darkened
    125/channel instead of lightening 49/channel).
  * Empty checkbox/radio measured 36dp wide and a
    one-letter tab 34dp, under the 48dp touch token.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
YEVC = pathlib.Path(os.environ.get(
    "YEVC", ROOT / "target" / "release" / "yevc"))


def check(cond, msg):
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)


def main():
    gfx = (ROOT / "std/gfx.yev").read_text()
    a11y = (ROOT / "std/accessibility.yev").read_text()
    mui = (ROOT / "std/mobile_ui.yev").read_text()
    for sig in (
        "fn gfx_resample_weights(i: Int, dw: Int, sw: Int)",
        "fn gfx_smoothstep_mille(t: Int) -> Int",
        "fn gfx_bidi_class(cp: Int) -> Int",
        "fn gfx_text_cluster_end(cps: &List<Int>, start: Int) -> Int",
        "fn gfx_is_combining_mark(cp: Int) -> Bool",
    ):
        check(sig in gfx, f"signature kept: {sig}")
    for sig in (
        "fn a11y_contrast_suggest_fg(fg: Int, bg: Int,",
        "fn a11y_scaled_font_size(settings: &A11ySettings,",
        "fn a11y_reflow_ok(content_width_px: Int,",
    ):
        check(sig in a11y, f"signature kept: {sig}")
    check("fn mui_measure(app: &MuiApp, id: Int, avail_w: Int,"
          in mui, "mui signature kept")
    check("closure65-c" in gfx and "closure65-c" in a11y
          and "closure65-c" in mui, "marker closure65-c")
    check(len(list((ROOT / "std").glob("*.yev"))) == 162,
          "162 std units (44 added after closure69)")
    check(YEVC.exists(), f"yevc missing at {YEVC}")

    probe = r'''
import "std/gfx.yev";
import "std/accessibility.yev";
import "std/mobile_ui.yev";
fn kv(k: &String, v: Int) -> Unit {
    println(k + "=" + gfx_int_to_string(v));
}
fn main() -> Int {
    // 3000x1 black drawn 1x1 over white: exact average
    // black (was white, nothing painted).
    var dst = gfx_canvas_new(1, 1, GFX_WHITE);
    let bmp = gfx_bitmap_new(3000, 1, GFX_BLACK, 255);
    drawImage(&mut dst, &bmp, 0, 0, 1, 1, 255,
              GFX_FILTER_BILINEAR, GFX_WRAP_CLAMP);
    kv(&"down3000_px", dst.pixels[0]);
    // Mixed-axis blit of the same strip to 1x2.
    var dst2 = gfx_canvas_new(1, 2, GFX_WHITE);
    let src2 = gfx_canvas_new(3000, 1, GFX_BLACK);
    gfx_blit_scaled_smooth(&mut dst2, &src2, 0, 0, 1, 2,
                           0 - 1);
    kv(&"blit_mixed_px", dst2.pixels[0]);
    // Half black / half white: exact 128 (was 255).
    var src3 = gfx_canvas_new(3000, 1, GFX_BLACK);
    var i = 1500;
    while i < 3000 {
        src3.pixels[i] = GFX_WHITE;
        i = i + 1;
    }
    let bmp3 = gfx_bitmap_from_canvas(src3);
    var dst3 = gfx_canvas_new(1, 1, GFX_WHITE);
    drawImage(&mut dst3, &bmp3, 0, 0, 1, 1, 255,
              GFX_FILTER_BILINEAR, GFX_WRAP_CLAMP);
    kv(&"down3000_half_r", gfx_red_of(dst3.pixels[0]));
    let wts = gfx_resample_weights(0, 1, 3000);
    kv(&"weights_len", wts.1.len());
    kv(&"weights_first", wts.1[0]);
    var wsum = 0;
    i = 0;
    while i < wts.1.len() {
        wsum = wsum + wts.1[i];
        i = i + 1;
    }
    kv(&"weights_sum", wsum);
    // Upscale tent unchanged in shape: 2 texels to 4px.
    var src4 = gfx_canvas_new(2, 1, GFX_BLACK);
    src4.pixels[1] = GFX_WHITE;
    let bmp4 = gfx_bitmap_from_canvas(src4);
    var dst4 = gfx_canvas_new(4, 1, GFX_WHITE);
    drawImage(&mut dst4, &bmp4, 0, 0, 4, 1, 255,
              GFX_FILTER_BILINEAR, GFX_WRAP_CLAMP);
    kv(&"up0", gfx_red_of(dst4.pixels[0]));
    kv(&"up1", gfx_red_of(dst4.pixels[1]));
    kv(&"up2", gfx_red_of(dst4.pixels[2]));
    kv(&"up3", gfx_red_of(dst4.pixels[3]));
    kv(&"gamma_blend", gfx_red_of(
        gfx_blend_gamma2(0x010101, 0, 128)));
    kv(&"gamma_lerp", gfx_red_of(
        gfx_lerp_color_gamma2(0, 0x010101, 250)));
    kv(&"gamma_mid", gfx_red_of(
        gfx_blend_gamma2(0, 0xFFFFFF, 128)));
    var grad = gfx_gradient_linear(0, 0, 100, 0);
    gfx_gradient_add_stop(&mut grad, 0, GFX_WHITE, 255);
    gfx_gradient_add_stop(&mut grad, 6, GFX_BLACK, 255);
    kv(&"grad_w6_t1",
       gfx_red_of(gfx_gradient_sample(&grad, 1).0));
    kv(&"grad_w6_t3",
       gfx_red_of(gfx_gradient_sample(&grad, 3).0));
    kv(&"grad_w6_t5",
       gfx_red_of(gfx_gradient_sample(&grad, 5).0));
    kv(&"smooth333", gfx_smoothstep_mille(333));
    kv(&"smooth250", gfx_smoothstep_mille(250));
    kv(&"smooth500", gfx_smoothstep_mille(500));
    kv(&"smooth1000", gfx_smoothstep_mille(1000));
    // England flag: black flag + tag sequence, one
    // cluster (was 1); tags BN (11) with zero advance
    // (was ON 7 / 5337); variation selector NSM (5,
    // was BN 11).
    let flag: List<Int> = [127988, 917607, 917602, 917605,
                           917614, 917607, 917631];
    kv(&"flag_cluster", gfx_text_cluster_end(&flag, 0));
    kv(&"bidi_tag", gfx_bidi_class(917607));
    kv(&"advance_tag",
       gfx_text_cp_advance_milli(917607, 1000));
    kv(&"bidi_vs", gfx_bidi_class(917760));
    kv(&"cluster_vs", gfx_text_cluster_end(&[97, 917760], 0));
    // Bidi: Syriac/Thaana AL=2 (was R=1), NKo comma
    // ON=7 (was R), Adlam/Phoenician R=1 (was ON),
    // Hanifi/Sogdian/Arabic-math AL=2 (was ON).
    kv(&"bidi_syriac", gfx_bidi_class(1808));
    kv(&"bidi_thaana", gfx_bidi_class(1920));
    kv(&"bidi_nko_comma", gfx_bidi_class(2040));
    kv(&"bidi_adlam", gfx_bidi_class(125184));
    kv(&"bidi_phoenician", gfx_bidi_class(67872));
    kv(&"bidi_hanifi", gfx_bidi_class(68864));
    kv(&"bidi_sogdian", gfx_bidi_class(69424));
    kv(&"bidi_arabic_math", gfx_bidi_class(126464));
    kv(&"bidi_hebrew", gfx_bidi_class(1488));
    kv(&"bidi_arabic", gfx_bidi_class(1576));
    // Diacritical extended/supplement marks join their
    // base (cluster was 1), NSM, zero advance.
    kv(&"cluster_1ab0", gfx_text_cluster_end(&[97, 6832], 0));
    kv(&"bidi_1ab0", gfx_bidi_class(6832));
    kv(&"advance_1ab0",
       gfx_text_cp_advance_milli(6832, 1000));
    kv(&"cluster_1dc0", gfx_text_cluster_end(&[97, 7616], 0));
    kv(&"bidi_1dc0", gfx_bidi_class(7616));
    // Arabic shaping sanity: beh-lam-alef still shapes.
    let shaped = gfx_arabic_shape_cps(&[1576, 1604, 1575]);
    kv(&"shape_len", shaped.len());
    kv(&"shape_beh", shaped[0]);
    // Reflow: 1000px in 1280 at 400% does not fit the
    // 320 effective width (was pass); 320 fits, 321 not.
    kv(&"reflow_wide",
       if a11y_reflow_ok(1000, 1280, 4000) { 1 } else { 0 });
    kv(&"reflow_fit",
       if a11y_reflow_ok(320, 1280, 4000) { 1 } else { 0 });
    kv(&"reflow_over",
       if a11y_reflow_ok(321, 1280, 4000) { 1 } else { 0 });
    var settings = a11y_settings_default();
    settings.text_scale_milli = 1500;
    kv(&"scaled_font",
       a11y_scaled_font_size(&settings, 12345));
    // Suggest: nearest by colour distance. 0xECECEC
    // (49/channel) not 0x3E3E3E (125/channel); the
    // closure64 edge suggestion is unchanged.
    kv(&"suggest_bbb", a11y_contrast_suggest_fg(
        0xBBBBBB, 0x888888, 3000));
    kv(&"suggest_bbb_meets", if a11y_contrast_at_least(
        a11y_contrast_suggest_fg(0xBBBBBB, 0x888888, 3000),
        0x888888, 3000) { 1 } else { 0 });
    kv(&"suggest_edge", a11y_contrast_suggest_fg(
        34176, 16777215, 4500));
    // Touch-target width floors (were 36/36/34).
    var app = mui_app_new(360, 640);
    let root = mui_root(&app);
    let chk = mui_checkbox(&mut app, root, &"", false);
    kv(&"chk_empty_w", mui_measure(&app, chk, 360, 640).0);
    kv(&"chk_empty_h", mui_measure(&app, chk, 360, 640).1);
    let rad = mui_radio(&mut app, root, &"", 1, false);
    kv(&"radio_empty_w", mui_measure(&app, rad, 360, 640).0);
    let bar = mui_tab_bar(&mut app, root);
    let tab = mui_tab(&mut app, bar, &"A", MUI_ICON_NONE);
    kv(&"tab_short_w", mui_measure(&app, tab, 360, 640).0);
    kv(&"theme_contrast",
       if mui_theme_contrast_ok(&app) { 1 } else { 0 });
    println("CLOSURE65C DONE");
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "probe65c.yev"
        exe = pathlib.Path(td) / "probe65c"
        src.write_text(probe.replace(
            'import "std/', f'import "{ROOT}/std/'))
        build = subprocess.run(
            [str(YEVC), "build", str(src), "-o", str(exe)],
            capture_output=True, text=True)
        check(build.returncode == 0,
              f"probe build: {build.stdout} {build.stderr}")
        run = subprocess.run([str(exe)], capture_output=True,
                             text=True, timeout=120)
        check(run.returncode == 0, f"probe run: {run.stderr}")
        out = run.stdout
    check("CLOSURE65C DONE" in out, "probe finished")
    got = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            got[k] = v
    expect = {
        "down3000_px": "0",
        "blit_mixed_px": "0",
        "down3000_half_r": "128",
        "weights_len": "3000",
        "weights_first": "333",
        "weights_sum": "999000",
        "up0": "0",
        "up1": "64",
        "up2": "191",
        "up3": "255",
        "gamma_blend": "1",
        "gamma_lerp": "1",
        "gamma_mid": "181",
        "grad_w6_t1": "213",
        "grad_w6_t3": "128",
        "grad_w6_t5": "43",
        "smooth333": "259",
        "smooth250": "156",
        "smooth500": "500",
        "smooth1000": "1000",
        "flag_cluster": "7",
        "bidi_tag": "11",
        "advance_tag": "0",
        "bidi_vs": "5",
        "cluster_vs": "2",
        "bidi_syriac": "2",
        "bidi_thaana": "2",
        "bidi_nko_comma": "7",
        "bidi_adlam": "1",
        "bidi_phoenician": "1",
        "bidi_hanifi": "2",
        "bidi_sogdian": "2",
        "bidi_arabic_math": "2",
        "bidi_hebrew": "1",
        "bidi_arabic": "2",
        "cluster_1ab0": "2",
        "bidi_1ab0": "5",
        "advance_1ab0": "0",
        "cluster_1dc0": "2",
        "bidi_1dc0": "5",
        "shape_len": "2",
        "shape_beh": "65169",
        "reflow_wide": "0",
        "reflow_fit": "1",
        "reflow_over": "0",
        "scaled_font": "18518",
        "suggest_bbb": "15527148",
        "suggest_bbb_meets": "1",
        "suggest_edge": "33920",
        "chk_empty_w": "48",
        "chk_empty_h": "48",
        "radio_empty_w": "48",
        "tab_short_w": "48",
        "theme_contrast": "1",
    }
    for k, v in expect.items():
        check(got.get(k) == v,
              f"{k}: got {got.get(k)!r} want {v!r}")
    print("closure65-c OK")


if __name__ == "__main__":
    main()
