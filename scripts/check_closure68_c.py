#!/usr/bin/env python3
"""Closure batch 68, track C (graphics/text/UI) oracle checks.

Host-only: builds a probe with yevc and asserts the exact
numeric/pixel values the batch fixed. No phone proof is
claimed; the app on Ibrahim's phone is the device check.

Defects pinned here (before -> after):
  * gfx_is_prepend had the Kaithi number sign at 69757
    (unassigned; the sign is U+110BD = 69821), glued
    Sharada om/danda (70084/70085, not Prepend) to the
    next letter, and missed the Dives Akuru, Zanabazar,
    Soyombo, Masaram Gondi and Kawi prefixed signs, so
    each split from its base cluster.
  * Hangul T-extended jamo read U+D7FB..D7FF instead of
    U+D7CB..D7FB (55243..55291): almost every extended
    trailing jamo split from its syllable, while four
    unassigned codepoints joined as trailing jamo.
  * GCB Control breaks (UAX #29 GB4/GB5) only counted
    C0/C1: a combining mark after an LRM, ZWSP, BOM, ALM
    or soft hyphen joined the format character's cluster,
    and a Prepend glued itself to an LRM.
  * Halfwidth katakana voiced/semi-voiced marks
    U+FF9E/U+FF9F are GCB Extend but category Lm, so the
    Mn/Me/Mc tables never covered them and they split
    from their kana.
  * gfx_lerp_color_hsl interpolated per-mille-rounded
    HSL coordinates: ~23% of sampled midpoints were a
    full LSB off the exact HSL interpolation
    (rgb(194,107,48) -> rgb(249,14,199) at t=443 read
    green 31 against the exact 30).
  * a11y_range_milli truncated (2 of 3 read 666
    per-mille) and the spoken percent truncated again
    (66 percent for two thirds, exact 67).
  * The overdamped spring's slow root r1 = s - alpha
    cancelled catastrophically for alpha >> omega:
    stiffness 1, damping 2e8 read value 0 after 1e9 s
    against the exact 0.993.
  * Chart bar width truncated two-thirds of the slot:
    a 7dp slot drew a 4dp bar against the exact
    4.67 -> 5 (a 4dp slot drew 2 against 3).
  * mui_align_place returned a negative extent as a
    negative size under stretch and placed end-aligned
    children before the start edge.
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
        "fn gfx_text_cluster_end(cps: &List<Int>, start: Int)",
        "fn gfx_is_prepend(cp: Int) -> Bool",
        "fn gfx_lerp_color_hsl(c1: Int, c2: Int, t: Int)",
        "fn anim_spring_update(spring: &mut AnimSpring,",
        "fn a11y_range_milli(sem: &A11ySemantics, id: Int)",
    ):
        check(sig in gfx or sig in anim or sig in a11y,
              f"signature kept: {sig}")
    check("fn mui_align_place(align: Int, start: Int,"
          in mui, "mui signature kept")
    check("closure68-c" in gfx and "closure68-c" in mui
          and "closure68-c" in anim
          and "closure68-c" in a11y,
          "marker closure68-c")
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
    // Prepend set: real signs join, om/danda and the
    // unassigned 69757 do not (was 1/1/1/2/2/2).
    kv(&"cluster_kaithi_prepend",
       gfx_text_cluster_end(&[69821, 49], 0));
    kv(&"cluster_dives_prepend",
       gfx_text_cluster_end(&[71999, 97], 0));
    kv(&"cluster_kawi_prepend",
       gfx_text_cluster_end(&[73474, 97], 0));
    kv(&"cluster_sharada_om",
       gfx_text_cluster_end(&[70084, 97], 0));
    kv(&"cluster_sharada_danda",
       gfx_text_cluster_end(&[70085, 97], 0));
    kv(&"cluster_unassigned_69757",
       gfx_text_cluster_end(&[69757, 97], 0));
    kv(&"cluster_arabic_prepend_digit",
       gfx_text_cluster_end(&[1536, 49], 0));
    // Hangul extended T jamo (was 1/1/2).
    kv(&"cluster_lv_text",
       gfx_text_cluster_end(&[44032, 55243], 0));
    kv(&"cluster_v_text",
       gfx_text_cluster_end(&[4448, 55243], 0));
    kv(&"cluster_lvt_unassigned_t",
       gfx_text_cluster_end(&[44033, 55292], 0));
    kv(&"cluster_hangul_ext_lvt",
       gfx_text_cluster_end(&[4352, 55216, 55243], 0));
    // GCB Control breaks (was 2 for each pair).
    kv(&"cluster_lrm_mark",
       gfx_text_cluster_end(&[8206, 769], 0));
    kv(&"cluster_zwsp_mark",
       gfx_text_cluster_end(&[8203, 769], 0));
    kv(&"cluster_bom_mark",
       gfx_text_cluster_end(&[65279, 769], 0));
    kv(&"cluster_alm_mark",
       gfx_text_cluster_end(&[1564, 769], 0));
    kv(&"cluster_shy_mark",
       gfx_text_cluster_end(&[173, 769], 0));
    kv(&"cluster_prepend_lrm",
       gfx_text_cluster_end(&[1536, 8206], 0));
    kv(&"cluster_zwj_control",
       gfx_text_cluster_end(&[97, 8205, 8206], 0));
    kv(&"cluster_virama_control",
       gfx_text_cluster_end(&[2325, 2381, 8206], 0));
    // Halfwidth voiced marks join their kana (was 1).
    kv(&"cluster_halfwidth_voiced",
       gfx_text_cluster_end(&[65393, 65438], 0));
    kv(&"cluster_halfwidth_semi",
       gfx_text_cluster_end(&[65393, 65439], 0));
    // Cluster sanity: lam-alef and flag pair unchanged.
    kv(&"cluster_lam_alef",
       gfx_text_cluster_end(&[1604, 1575], 0));
    kv(&"cluster_ri_pair",
       gfx_text_cluster_end(&[127462, 127463], 0));
    // HSL lerp exact coordinates (green was 31).
    kv(&"hsl_lerp", gfx_lerp_color_hsl(
        gfx_rgb(194, 107, 48), gfx_rgb(249, 14, 199), 443));
    kv(&"hsl_lerp_exact", gfx_rgb(221, 30, 54));
    kv(&"hsl_endpoint0", gfx_lerp_color_hsl(
        gfx_rgb(194, 107, 48), gfx_rgb(249, 14, 199), 0));
    kv(&"hsl_endpoint1000", gfx_lerp_color_hsl(
        gfx_rgb(194, 107, 48), gfx_rgb(249, 14, 199), 1000));
    kv(&"hsl_red_blue",
       gfx_lerp_color_hsl(GFX_RED, GFX_BLUE, 500));
    kv(&"hsl_grey_red", gfx_lerp_color_hsl(
        gfx_rgb(128, 128, 128), GFX_RED, 500));
    // Range per-mille and spoken percent round (was
    // 666 and "66 percent").
    var sem = a11y_semantics_new();
    let _ = a11y_set_range(&mut sem, 0, 0, 3, 2);
    kv(&"range_milli", a11y_range_milli(&sem, 0));
    var tree = a11y_new();
    let node = a11y_add(&mut tree, 0 - 1, 1, &"Volume");
    println("describe="
        + a11y_describe_semantic(&tree, &sem, node));
    let _ = a11y_set_range(&mut sem, 0, 0, 3, 1);
    kv(&"range_third", a11y_range_milli(&sem, 0));
    let _ = a11y_set_range(&mut sem, 0, 0, 3, 3);
    kv(&"range_full", a11y_range_milli(&sem, 0));
    // Overdamped spring slow root (was 0); the normal
    // spring anchor from closure61-c is unchanged.
    var spring = anim_spring_new(
        0.0, 1.0, 1.0, 200000000.0, 1.0);
    kv(&"spring_milli", toInt(
        anim_spring_update(&mut spring, 1000000000000)
            * 1000.0 + 0.5));
    var spring2 = anim_spring_new(0.0, 1.0, 100.0, 10.0, 1.0);
    kv(&"spring_normal", toInt(
        anim_spring_update(&mut spring2, 100)
            * 1000.0 + 0.5));
    // Chart bar width rounds (ink was 4 and 2).
    var app = mui_app_new(360, 640);
    let root = mui_root(&app);
    let chart = mui_chart(&mut app, root, &"C", 0);
    mui_chart_set_data(&mut app, chart, &[10]);
    var canvas = gfx_canvas_new(200, 200, GFX_WHITE);
    mui_render_chart(&app, chart, &mut canvas, 0, 0, 23, 100);
    var ink = 0;
    var x = 0;
    while x < 23 {
        if canvas.pixels[50 * 200 + x] == app.scheme.primary {
            ink = ink + 1;
        }
        x = x + 1;
    }
    kv(&"chart_bar_ink_w", ink);
    var canvas2 = gfx_canvas_new(200, 200, GFX_WHITE);
    mui_render_chart(&app, chart, &mut canvas2, 0, 0, 20, 100);
    ink = 0;
    x = 0;
    while x < 20 {
        if canvas2.pixels[50 * 200 + x] == app.scheme.primary {
            ink = ink + 1;
        }
        x = x + 1;
    }
    kv(&"chart_bar4_ink_w", ink);
    // Negative extent is empty (stretch width was -5).
    let place = mui_align_place(
        MUI_ALIGN_STRETCH, 10, 0 - 5, 20);
    kv(&"align_stretch_neg_x", place.0);
    kv(&"align_stretch_neg_w", place.1);
    kv(&"align_center_neg_w", mui_align_place(
        MUI_ALIGN_CENTER, 10, 0 - 5, 20).1);
    kv(&"align_end_neg_x", mui_align_place(
        MUI_ALIGN_END, 10, 0 - 5, 20).0);
    kv(&"align_center_normal", mui_align_place(
        MUI_ALIGN_CENTER, 0, 101, 50).0);
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "probe.yev"
        out = pathlib.Path(td) / "probe"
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
        "cluster_kaithi_prepend": "2",
        "cluster_dives_prepend": "2",
        "cluster_kawi_prepend": "2",
        "cluster_sharada_om": "1",
        "cluster_sharada_danda": "1",
        "cluster_unassigned_69757": "1",
        "cluster_arabic_prepend_digit": "2",
        "cluster_lv_text": "2",
        "cluster_v_text": "2",
        "cluster_lvt_unassigned_t": "1",
        "cluster_hangul_ext_lvt": "3",
        "cluster_lrm_mark": "1",
        "cluster_zwsp_mark": "1",
        "cluster_bom_mark": "1",
        "cluster_alm_mark": "1",
        "cluster_shy_mark": "1",
        "cluster_prepend_lrm": "1",
        "cluster_zwj_control": "2",
        "cluster_virama_control": "2",
        "cluster_halfwidth_voiced": "2",
        "cluster_halfwidth_semi": "2",
        "cluster_lam_alef": "2",
        "cluster_ri_pair": "2",
        "hsl_lerp": str((221 << 16) | (30 << 8) | 54),
        "hsl_lerp_exact": str((221 << 16) | (30 << 8) | 54),
        "hsl_endpoint0": str((194 << 16) | (107 << 8) | 48),
        "hsl_endpoint1000": str((249 << 16) | (14 << 8) | 199),
        "hsl_red_blue": str((255 << 16) | 255),
        "hsl_grey_red": str((191 << 16) | (64 << 8) | 64),
        "range_milli": "667",
        "describe": "Volume, text, 67 percent",
        "range_third": "333",
        "range_full": "1000",
        "spring_milli": "993",
        "spring_normal": "340",
        "chart_bar_ink_w": "5",
        "chart_bar4_ink_w": "3",
        "align_stretch_neg_x": "10",
        "align_stretch_neg_w": "0",
        "align_center_neg_w": "0",
        "align_end_neg_x": "10",
        "align_center_normal": "25",
    }
    for k, v in expect.items():
        check(got.get(k) == v,
              f"{k}: got {got.get(k)!r} want {v!r}")
    print("closure68-c OK")


if __name__ == "__main__":
    main()
