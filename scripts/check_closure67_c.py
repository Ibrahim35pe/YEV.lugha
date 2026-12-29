#!/usr/bin/env python3
"""Closure batch 67, track C (graphics/text/UI) oracle checks.

Host-only: builds a probe with yevc and asserts the exact
numeric/pixel values the batch fixed. No phone proof is
claimed; the app on Ibrahim's phone is the device check.

Defects pinned here (before -> after):
  * anim_lerp_color_oklab interpolated per-mille-rounded
    OKLab coordinates: ~38% of sampled midpoints were a
    full LSB off (red 29 against the exact 30).
  * a11y_apca_meets compared the rounded per-mille Lc:
    rgb(4,228,179) on black is Lc -74.99995, rounds to
    -75000 milli and passed the 75 guidance.
  * Selected tab label/icon: primary on the
    primary_container pill measured 4.24:1 light /
    4.07:1 dark, under AA 4.5:1 for the 12dp caption,
    and mui_theme_contrast_ok never audited the pair.
    on_primary_container is 8.49:1 in both themes.
  * A clickable avatar (profile-button pattern) measured
    40x40dp, under the 48dp touch token; it now measures
    48x48 with the disc centred at its own size. A plain
    avatar still measures 40.
  * Arabic Extended-C marks U+10EFD..U+10EFF broke
    joining, classed strong R, split from their cluster
    and charged a '?' advance; they are transparent,
    NSM, clustered and zero-advance.
  * The remaining Unicode Mn/Me combining marks (681)
    and Mc spacing marks (244) split from their base,
    read as strong/neutral bidi letters and charged a
    '?' advance; the tables now cover the exact sets.
    Remaining virama/halanta/killer signs (Malayalam,
    Tibetan, Myanmar asat, astral Indic, Kharoshthi)
    ended conjunct clusters early.
  * Bidi classes: semicolon was CS (UAX #9: ON, so
    "1;2" in Arabic text resolved as one number),
    vulgar fractions were EN (ON), superscript/
    subscript digits were neutral (EN), number sign /
    degree / primes / script currency signs were
    neutral (ET), fraction slash and small/fullwidth
    separators were neutral (CS), superscript plus/
    minus were neutral (ES), invisible operators were
    neutral with a '?' advance (BN), Syriac Malayalam
    letters were neutral (AL), Hanifi Rohingya and
    Rumi digits classed as letters (AN), and CJK
    extensions G..I past U+2FFFF were neutral (L).
  * Bidi mirroring missed the supplemental math
    relation pairs (semidirect products, wiggly
    fences, U+2A79..U+2AFA less/precedes/subset
    families): they kept their LTR glyph in RTL text.
  * Eased gradient sampling rounded the local fraction
    and the smoothstep to per-mille before the channel:
    a 16-per-mille segment at 13 read 232 against the
    exact smoothstep channel 231.
  * Rounded-rect shadow falloff rounded the smoothstep
    to per-mille before the alpha: a blur-4 corner
    pixel read red 233 against the exact 232.
  * Resample upscale weights floored the tent centre to
    milli-texels: a 2-texel strip drawn 37px wide read
    8 at pixel 13 against the exact tent average 9.
  * Glyph advances truncated to milli-pixels ('?' is
    5337.6 milli-px at scale 1000 and read 5337),
    biasing every measured width and drawn origin left
    a fraction per glyph; advances and kerns now round
    to the nearest milli-pixel.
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
    mui = (ROOT / "std/mobile_ui.yev").read_text()
    anim = (ROOT / "std/animation.yev").read_text()
    a11y = (ROOT / "std/accessibility.yev").read_text()
    for sig in (
        "fn gfx_bidi_mirror(cp: Int) -> Int",
        "fn gfx_is_combining_mark(cp: Int) -> Bool",
        "fn gfx_is_spacing_mark(cp: Int) -> Bool",
        "fn gfx_is_virama(cp: Int) -> Bool",
        "fn gfx_gradient_sample_smooth(g: &GfxGradient,",
        "fn gfx_resample_weights(i: Int, dw: Int, sw: Int)",
        "fn anim_lerp_color_oklab(c1: Int, c2: Int, t_in: Float)",
        "fn anim_oklab_milli(color: Int, component: Int) -> Int",
        "fn a11y_apca_lc_milli(text_color: Int, bg_color: Int)",
        "fn a11y_apca_meets(text_color: Int, bg_color: Int,",
    ):
        check(sig in gfx or sig in anim or sig in a11y,
              f"signature kept: {sig}")
    check("fn mui_measure(app: &MuiApp, id: Int, avail_w: Int,"
          in mui, "mui signature kept")
    check("closure67-c" in gfx and "closure67-c" in mui
          and "closure67-c" in anim
          and "closure67-c" in a11y,
          "marker closure67-c")
    check(len(list((ROOT / "std").glob("*.yev"))) == 162,
          "162 std units (44 added after closure69)")
    check(YEVC.exists(), f"yevc missing at {YEVC}")

    probe = r'''
import "std/gfx.yev";
import "std/mobile_ui.yev";
import "std/animation.yev";
import "std/accessibility.yev";
fn kv(k: &String, v: Int) -> Unit {
    println(k + "=" + gfx_int_to_string(v));
}
fn main() -> Int {
    // OKLab exact midpoint (was red 29, exact 30).
    kv(&"oklab_lerp", anim_lerp_color_oklab(
        gfx_rgb(28, 244, 77), gfx_rgb(46, 228, 51), 0.0849));
    kv(&"oklab_exact", gfx_rgb(30, 243, 75));
    kv(&"oklab_red_L", anim_oklab_milli(16711680, 0));
    // APCA boundary: exact Lc -74.99995 must not meet 75,
    // milli reporting unchanged; black/white anchors.
    kv(&"apca_milli", a11y_apca_lc_milli(
        gfx_rgb(4, 228, 179), 0));
    kv(&"apca_meets", if a11y_apca_meets(
        gfx_rgb(4, 228, 179), 0, 16000, false) { 1 } else { 0 });
    kv(&"apca_bow", a11y_apca_lc_milli(0, 16777215));
    kv(&"apca_wob", a11y_apca_lc_milli(16777215, 0));
    kv(&"apca_bow_meets", if a11y_apca_meets(
        0, 16777215, 16000, false) { 1 } else { 0 });
    // Selected tab contrast, both themes (was 4236/4074).
    var app = mui_app_new(360, 640);
    let root = mui_root(&app);
    let tab = mui_tab(&mut app, root, &"Home", MUI_ICON_NONE);
    mui_set_selected(&mut app, tab, true);
    kv(&"tab_contrast_light", a11y_contrast_milli(
        mui_resolved_fg(&app, tab),
        mui_resolved_bg(&app, tab)));
    kv(&"tab_aa_light", if a11y_meets_aa(
        mui_resolved_fg(&app, tab),
        mui_resolved_bg(&app, tab), false) { 1 } else { 0 });
    mui_set_dark_mode(&mut app, true);
    kv(&"tab_contrast_dark", a11y_contrast_milli(
        mui_resolved_fg(&app, tab),
        mui_resolved_bg(&app, tab)));
    kv(&"theme_ok_dark", if mui_theme_contrast_ok(&app)
        { 1 } else { 0 });
    mui_set_dark_mode(&mut app, false);
    kv(&"theme_ok_light", if mui_theme_contrast_ok(&app)
        { 1 } else { 0 });
    // Clickable avatar touch floor; plain avatar unchanged.
    let av = mui_avatar(&mut app, root, &"AB", &"Profile");
    mui_set_clickable(&mut app, av, true);
    let m = mui_measure(&app, av, 360, 640);
    kv(&"avatar_click_w", m.0);
    kv(&"avatar_click_h", m.1);
    kv(&"avatar_role", mui_role_of(&app, av));
    let plain = mui_avatar(&mut app, root, &"CD", &"Other");
    kv(&"avatar_plain_w", mui_measure(&app, plain, 360, 640).0);
    // Arabic Extended-C mark: transparent, NSM, clustered,
    // zero advance, neighbours shape joined.
    kv(&"extc_joining", gfx_arabic_joining(69373));
    kv(&"extc_bidi", gfx_bidi_class(69373));
    kv(&"extc_advance", gfx_text_cp_advance_milli(69373, 1000));
    kv(&"extc_cluster",
       gfx_text_cluster_end(&[1576, 69373, 1576], 0));
    let shaped = gfx_arabic_shape_cps(&[1576, 69373, 1576]);
    kv(&"extc_shape_first", shaped[0]);
    kv(&"extc_shape_last", shaped[2]);
    // Remaining marks join their cluster, class NSM (5),
    // zero advance: Syriac alaph, Cyrillic combining,
    // kana voiced, half mark, Coptic, Kharoshthi virama
    // pulls its consonant in, Brahmi virama likewise.
    kv(&"cluster_syriac_alaph",
       gfx_text_cluster_end(&[1808, 1809], 0));
    kv(&"bidi_cyrillic_mark", gfx_bidi_class(11744));
    kv(&"advance_cyrillic_mark",
       gfx_text_cp_advance_milli(11744, 1000));
    kv(&"cluster_kana_voiced",
       gfx_text_cluster_end(&[12354, 12441], 0));
    kv(&"bidi_half_mark", gfx_bidi_class(65056));
    kv(&"bidi_coptic_mark", gfx_bidi_class(11503));
    kv(&"cluster_kharoshthi_virama",
       gfx_text_cluster_end(&[68100, 68159, 68100], 0));
    kv(&"cluster_brahmi_virama",
       gfx_text_cluster_end(&[69696, 69702, 69696], 0));
    kv(&"cluster_malayalam_virama",
       gfx_text_cluster_end(&[3333, 3387, 3333], 0));
    // Spacing mark leftover: Devanagari U+093B clusters.
    kv(&"cluster_devanagari_mc",
       gfx_text_cluster_end(&[2325, 2363], 0));
    kv(&"advance_devanagari_mc",
       gfx_text_cp_advance_milli(2363, 1000));
    // Bidi classes: ON=7 CS=10 EN=3 ET=8 ES=9 BN=11
    // AL=2 AN=4 L=0.
    kv(&"bidi_semicolon", gfx_bidi_class(59));
    kv(&"bidi_fraction", gfx_bidi_class(189));
    kv(&"bidi_sup_digit", gfx_bidi_class(8308));
    kv(&"bidi_sub_digit", gfx_bidi_class(8322));
    kv(&"bidi_hash", gfx_bidi_class(35));
    kv(&"bidi_degree", gfx_bidi_class(176));
    kv(&"bidi_prime", gfx_bidi_class(8242));
    kv(&"bidi_fraction_slash", gfx_bidi_class(8260));
    kv(&"bidi_sup_plus", gfx_bidi_class(8314));
    kv(&"bidi_invisible_times", gfx_bidi_class(8290));
    kv(&"advance_invisible_times",
       gfx_text_cp_advance_milli(8290, 1000));
    kv(&"bidi_syriac_malayalam", gfx_bidi_class(2144));
    kv(&"bidi_hanifi_digit", gfx_bidi_class(68912));
    kv(&"bidi_rumi_digit", gfx_bidi_class(69216));
    kv(&"bidi_cjk_ext_g", gfx_bidi_class(196608));
    kv(&"bidi_arabic_digit", gfx_bidi_class(1633));
    kv(&"bidi_latin", gfx_bidi_class(97));
    // Supplemental mirror pairs; arrow stays.
    kv(&"mirror_10877", gfx_bidi_mirror(10877));
    kv(&"mirror_10878", gfx_bidi_mirror(10878));
    kv(&"mirror_8905", gfx_bidi_mirror(8905));
    kv(&"mirror_10712", gfx_bidi_mirror(10712));
    kv(&"mirror_10927", gfx_bidi_mirror(10927));
    kv(&"mirror_10962", gfx_bidi_mirror(10962));
    kv(&"mirror_10210", gfx_bidi_mirror(10210));
    kv(&"mirror_arrow", gfx_bidi_mirror(8592));
    // Eased gradient exact smoothstep (was 232).
    var g = gfx_gradient_linear(0, 0, 100, 0);
    gfx_gradient_add_stop(&mut g, 0, GFX_BLACK, 255);
    gfx_gradient_add_stop(&mut g, 16, GFX_WHITE, 255);
    kv(&"grad_smooth_13",
       gfx_red_of(gfx_gradient_sample_smooth(&g, 13).0));
    kv(&"grad_plain_13",
       gfx_red_of(gfx_gradient_sample(&g, 13).0));
    kv(&"grad_smooth_0",
       gfx_red_of(gfx_gradient_sample_smooth(&g, 0).0));
    kv(&"grad_smooth_16",
       gfx_red_of(gfx_gradient_sample_smooth(&g, 16).0));
    // Shadow exact falloff (was red 233 at this corner).
    var c = gfx_canvas_new(60, 60, GFX_WHITE);
    gfx_draw_rounded_rect_shadow(&mut c, 10, 10, 40, 40, 12,
                                 0, 0, 4, GFX_BLACK, 255);
    kv(&"shadow_corner", gfx_red_of(c.pixels[8 * 60 + 20]));
    kv(&"shadow_inside", gfx_red_of(c.pixels[30 * 60 + 30]));
    kv(&"shadow_outside", gfx_red_of(c.pixels[0]));
    // Resample exact tent centre (was 8 at pixel 13).
    var bmp = gfx_bitmap_new(2, 1, GFX_BLACK, 255);
    bmp.canvas.pixels[1] = gfx_rgb(37, 37, 37);
    var dst = gfx_canvas_new(37, 1, GFX_WHITE);
    drawImage(&mut dst, &bmp, 0, 0, 37, 1, 255,
              GFX_FILTER_BILINEAR, GFX_WRAP_CLAMP);
    kv(&"resample_px13", gfx_red_of(dst.pixels[13]));
    kv(&"resample_px0", gfx_red_of(dst.pixels[0]));
    kv(&"resample_px36", gfx_red_of(dst.pixels[36]));
    // Advance rounding: '?' 5337.6 -> 5338 milli-px.
    kv(&"advance_q", gfx_text_cp_advance_milli(63, 1000));
    kv(&"advance_space", gfx_text_cp_advance_milli(32, 1000));
    // Arabic shaping sanity: beh+alef still shapes.
    let shaped2 = gfx_arabic_shape_cps(&[1576, 1604, 1575]);
    kv(&"shape_len", shaped2.len());
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "probe.yev"
        out = pathlib.Path(td) / "probe"
        # Probe imports are repo-relative; build from ROOT.
        src.write_text(probe.replace(
            'import "std/', f'import "{ROOT}/std/'))
        build = subprocess.run(
            [str(YEVC), "build", str(src), "-o", str(out)],
            capture_output=True, text=True)
        check(build.returncode == 0,
              f"probe build: {build.stdout} {build.stderr}")
        run = subprocess.run([str(out)], check=True,
                             capture_output=True, text=True)
    got = {}
    for line in run.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            got[k.strip()] = v.strip()
    expect = {
        "oklab_lerp": str((30 << 16) | (243 << 8) | 75),
        "oklab_exact": str((30 << 16) | (243 << 8) | 75),
        "oklab_red_L": "628",
        "apca_milli": "-75000",
        "apca_meets": "0",
        "apca_bow": "106041",
        "apca_wob": "-107885",
        "apca_bow_meets": "1",
        "tab_contrast_light": "8490",
        "tab_aa_light": "1",
        "tab_contrast_dark": "8490",
        "theme_ok_dark": "1",
        "theme_ok_light": "1",
        "avatar_click_w": "48",
        "avatar_click_h": "48",
        "avatar_role": "2",
        "avatar_plain_w": "40",
        "extc_joining": "3",
        "extc_bidi": "5",
        "extc_advance": "0",
        "extc_cluster": "2",
        "extc_shape_first": "65169",
        "extc_shape_last": "65168",
        "cluster_syriac_alaph": "2",
        "bidi_cyrillic_mark": "5",
        "advance_cyrillic_mark": "0",
        "cluster_kana_voiced": "2",
        "bidi_half_mark": "5",
        "bidi_coptic_mark": "5",
        "cluster_kharoshthi_virama": "3",
        "cluster_brahmi_virama": "3",
        "cluster_malayalam_virama": "3",
        "cluster_devanagari_mc": "2",
        "advance_devanagari_mc": "2486",  # glyph present since world-font expansion; was 0 with no glyph
        "bidi_semicolon": "7",
        "bidi_fraction": "7",
        "bidi_sup_digit": "3",
        "bidi_sub_digit": "3",
        "bidi_hash": "8",
        "bidi_degree": "8",
        "bidi_prime": "8",
        "bidi_fraction_slash": "10",
        "bidi_sup_plus": "9",
        "bidi_invisible_times": "11",
        "advance_invisible_times": "0",
        "bidi_syriac_malayalam": "2",
        "bidi_hanifi_digit": "4",
        "bidi_rumi_digit": "4",
        "bidi_cjk_ext_g": "0",
        "bidi_arabic_digit": "4",
        "bidi_latin": "0",
        "mirror_10877": "10878",
        "mirror_10878": "10877",
        "mirror_8905": "8906",
        "mirror_10712": "10713",
        "mirror_10927": "10928",
        "mirror_10962": "10961",
        "mirror_10210": "10211",
        "mirror_arrow": "8592",
        "grad_smooth_13": "231",
        "grad_plain_13": "207",
        "grad_smooth_0": "0",
        "grad_smooth_16": "255",
        "shadow_corner": "232",
        "shadow_inside": "0",
        "shadow_outside": "255",
        "resample_px13": "9",
        "resample_px0": "0",
        "resample_px36": "37",
        "advance_q": "5338",
        "advance_space": "2669",
        "shape_len": "2",
    }
    for k, v in expect.items():
        check(got.get(k) == v,
              f"{k}: got {got.get(k)!r} want {v!r}")
    print("closure67-c OK")


if __name__ == "__main__":
    main()
