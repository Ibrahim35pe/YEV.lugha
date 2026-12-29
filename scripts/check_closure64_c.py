#!/usr/bin/env python3
"""Closure batch 64, track C (graphics/text/UI) oracle checks.

Host-only: builds a probe with yevc and asserts the exact
numeric/pixel values the batch fixed. No phone proof is
claimed; the app on Ibrahim's phone is the device check.

Defects pinned here (before -> after):
  * HSL/HSV rounded chroma to whole per-mille before
    deriving channels: hsl(0,111,777) read r=205 against
    the exact 204, hsv(0,37,259) g=63 against 64. Exact
    rational channels, rounded once (half-up at ties).
  * U+0677 is right-joining with only an isolated form,
    so base+final shaped to U+FBDE, ARABIC LETTER VE -- a
    different letter. It keeps its own codepoint final.
  * WCAG thresholds compared the rounded per-mille
    ratio: 0x008580 on white (true 4.49995:1) read AA
    and suggest-fg left it unchanged; 0x24A5A5 (2.99983)
    read large-text AA. Unrounded comparison now.
  * Composition missed embedded glyphs: Cyrillic
    breve/diaeresis/macron letters, Greek upsilon-hook
    and dialytika-tonos, = + U+0338 (not-equal), and the
    U+0340/U+0341 tone marks dropped their accent.
  * Indic/Tibetan/Myanmar marks were missing from the
    combining/spacing tables, including every virama
    except Devanagari's: Bengali/Tamil/Myanmar conjunct
    clusters ended before the virama, which read as a
    strong-L bidi letter with a full '?' advance.
    Kaithi prepend signs split from their number too
    (codepoint corrected in closure68-c).
  * MUI min size lost to max size: min 100x80 with max
    50x40 measured 50x40. Min wins, as in CSS, in both
    measure and flex arrange.
  * Path circle kappa 552/1000 put the 45-degree point
    of an r=10000 circle 1.5px inside the rim; six-digit
    kappa lands it on the rim (7071,7071).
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
        "fn gfx_color_hsl(h_milli_deg: Int, s_mille: Int,",
        "fn gfx_color_hsv(h_milli_deg: Int, s_mille: Int,",
        "fn gfx_arabic_shape_cps(cps: &List<Int>) -> List<Int>",
        "fn gfx_compose_pair(base: Int, mark_in: Int) -> Int",
        "fn gfx_text_cluster_end(cps: &List<Int>, start: Int) -> Int",
        "fn gfx_path_circle(p: &mut GfxPath, cx: Int, cy: Int, r: Int)",
    ):
        check(sig in gfx, f"signature kept: {sig}")
    check("fn a11y_meets_aa(fg: Int, bg: Int, large_text: Bool)"
          in a11y, "a11y signature kept")
    check("closure64-c" in gfx and "closure64-c" in a11y
          and "closure64-c" in mui, "marker closure64-c")
    check(YEVC.exists(), f"yevc missing at {YEVC}")

    probe = r'''
import "std/gfx.yev";
import "std/accessibility.yev";
import "std/mobile_ui.yev";
fn kv(k: &String, v: Int) -> Unit {
    println(k + "=" + gfx_int_to_string(v));
}
fn main() -> Int {
    let hsl = gfx_color_hsl(0, 111, 777);
    kv(&"hsl_r", hsl.r);
    kv(&"hsl_g", hsl.g);
    kv(&"hsl_b", hsl.b);
    // Exact .5 tie rounds half-up: 229.5 -> 230.
    kv(&"hsl_tie_r", gfx_color_hsl(22640, 200, 875).r);
    kv(&"hsl_red", gfx_color_packed(
        &gfx_color_hsl(0, 1000, 500)));
    kv(&"hsl_grey", gfx_color_packed(
        &gfx_color_hsl(123000, 0, 500)));
    let hsv = gfx_color_hsv(0, 37, 259);
    kv(&"hsv_r", hsv.r);
    kv(&"hsv_g", hsv.g);
    kv(&"hsv_blue", gfx_color_packed(
        &gfx_color_hsv(240000, 1000, 1000)));
    // U+0677 final keeps its own codepoint (was 64478, VE).
    let shaped = gfx_arabic_shape_cps(&[1576, 1655]);
    kv(&"shape_beh", shaped[0]);
    kv(&"shape_0677_final", shaped[1]);
    kv(&"shape_0677_iso", gfx_arabic_shape_cps(&[1655])[0]);
    kv(&"form_cp_final", gfx_arabic_form_cp(1655, 1));
    // Contrast thresholds on the unrounded ratio.
    kv(&"contrast_milli", a11y_contrast_milli(34176, 16777215));
    kv(&"meets_aa_edge",
       if a11y_meets_aa(34176, 16777215, false) { 1 } else { 0 });
    kv(&"meets_aaa_large_edge",
       if a11y_meets_aaa(34176, 16777215, true) { 1 } else { 0 });
    kv(&"large_milli", a11y_contrast_milli(2401701, 16777215));
    kv(&"meets_large_edge",
       if a11y_meets_aa(2401701, 16777215, true) { 1 } else { 0 });
    kv(&"meets_non_text_edge",
       if a11y_meets_non_text(2401701, 16777215) { 1 } else { 0 });
    let sug = a11y_contrast_suggest_fg(34176, 16777215, 4500);
    kv(&"suggest", sug);
    kv(&"suggest_meets",
       if a11y_meets_aa(sug, 16777215, false) { 1 } else { 0 });
    kv(&"bw_milli", a11y_contrast_milli(0, 16777215));
    kv(&"grey76_aa",
       if a11y_meets_aa(7763574, 16777215, false) { 1 } else { 0 });
    kv(&"grey77_aa",
       if a11y_meets_aa(7829367, 16777215, false) { 1 } else { 0 });
    // Composition: Cyrillic, Greek, overlay, tone marks.
    kv(&"comp_a_breve", gfx_compose_pair(1040, 774));
    kv(&"comp_a_diaer", gfx_compose_pair(1072, 776));
    kv(&"comp_u_short", gfx_compose_pair(1091, 774));
    kv(&"comp_u_macron", gfx_compose_pair(1059, 772));
    kv(&"comp_ghe_acute", gfx_compose_pair(1043, 769));
    kv(&"comp_schwa_diaer", gfx_compose_pair(1240, 776));
    kv(&"comp_neq", gfx_compose_pair(61, 824));
    kv(&"comp_nident", gfx_compose_pair(8801, 824));
    kv(&"comp_tone_grave", gfx_compose_pair(65, 832));
    kv(&"comp_tone_acute", gfx_compose_pair(945, 833));
    kv(&"comp_iota_dt", gfx_compose_pair(953, 836));
    kv(&"comp_ups_hook", gfx_compose_pair(978, 776));
    kv(&"comp_none", gfx_compose_pair(65, 807));
    // Virama conjuncts and marks join their cluster.
    kv(&"cluster_bengali",
       gfx_text_cluster_end(&[2453, 2509, 2453, 97], 0));
    kv(&"cluster_tamil",
       gfx_text_cluster_end(&[2965, 3021, 2965, 97], 0));
    kv(&"cluster_myanmar",
       gfx_text_cluster_end(&[4096, 4153, 4096, 97], 0));
    kv(&"cluster_deva",
       gfx_text_cluster_end(&[2325, 2381, 2325, 97], 0));
    kv(&"cluster_tibetan_sub",
       gfx_text_cluster_end(&[3904, 3984, 97], 0));
    kv(&"cluster_bengali_mc",
       gfx_text_cluster_end(&[2453, 2434, 97], 0));
    kv(&"bidi_virama", gfx_bidi_class(2509));
    kv(&"advance_virama", gfx_text_cp_advance_milli(2509, 2000));
    kv(&"cluster_prepend_kaithi",
       gfx_text_cluster_end(&[69821, 49, 97], 0));
    kv(&"cluster_prepend_joiner",
       gfx_text_cluster_end(&[69837, 69734, 97], 0));
    // MUI min wins over max, measure and flex arrange.
    var app = mui_app_new(360, 640);
    let root = mui_column(&mut app, 0 - 1);
    let t = mui_text(&mut app, root, &"hi");
    mui_set_min_size(&mut app, t, 100, 80);
    mui_set_max_size(&mut app, t, 50, 40);
    let m = mui_measure(&app, t, 360, 640);
    kv(&"mui_minmax_w", m.0);
    kv(&"mui_minmax_h", m.1);
    var app2 = mui_app_new(200, 640);
    let root2 = mui_root(&app2);
    let a = mui_text(&mut app2, root2, &"a");
    let b = mui_text(&mut app2, root2, &"b");
    mui_set_flex(&mut app2, a, 1);
    mui_set_flex(&mut app2, b, 1);
    mui_set_min_size(&mut app2, a, 0, 150);
    mui_set_max_size(&mut app2, a, 0, 60);
    mui_layout(&mut app2);
    kv(&"mui_flex_minmax_h", mui_get_h(&app2, a));
    // Circle kappa: 45-degree flattened point on the rim.
    var p = gfx_path_new();
    gfx_path_circle(&mut p, 0, 0, 10000);
    let flat = gfx_path_flatten(&p);
    kv(&"circle_45_x", flat.0[256]);
    kv(&"circle_45_y", flat.0[257]);
    println("CLOSURE64C DONE");
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "probe64c.yev"
        exe = pathlib.Path(td) / "probe64c"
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
    check("CLOSURE64C DONE" in out, "probe finished")
    got = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            got[k] = v
    expect = {
        # Exact HSL/HSV (was 205 / 63).
        "hsl_r": "204",
        "hsl_g": "192",
        "hsl_b": "192",
        "hsl_tie_r": "230",
        "hsl_red": "16711680",
        "hsl_grey": "8421504",
        "hsv_r": "66",
        "hsv_g": "64",
        "hsv_blue": "255",
        # Beh initial; U+0677 final is itself, not VE.
        "shape_beh": "65169",
        "shape_0677_final": "1655",
        "shape_0677_iso": "64477",
        "form_cp_final": "1655",
        # Rounded reporting unchanged, thresholds exact.
        "contrast_milli": "4500",
        "meets_aa_edge": "0",
        "meets_aaa_large_edge": "0",
        "large_milli": "3000",
        "meets_large_edge": "0",
        "meets_non_text_edge": "0",
        "suggest": "33920",
        "suggest_meets": "1",
        "bw_milli": "21000",
        "grey76_aa": "1",
        "grey77_aa": "0",
        # Composition (all were -1).
        "comp_a_breve": "1232",
        "comp_a_diaer": "1235",
        "comp_u_short": "1118",
        "comp_u_macron": "1262",
        "comp_ghe_acute": "1027",
        "comp_schwa_diaer": "1242",
        "comp_neq": "8800",
        "comp_nident": "8802",
        "comp_tone_grave": "192",
        "comp_tone_acute": "940",
        "comp_iota_dt": "912",
        "comp_ups_hook": "980",
        "comp_none": "-1",
        # Conjuncts are one cluster (were 1); virama is
        # NSM (5) with zero advance (was L / 10675).
        "cluster_bengali": "3",
        "cluster_tamil": "3",
        "cluster_myanmar": "3",
        "cluster_deva": "3",
        "cluster_tibetan_sub": "2",
        "cluster_bengali_mc": "2",
        "bidi_virama": "5",
        "advance_virama": "0",
        # 69821, corrected in closure68-c (was 69757).
        "cluster_prepend_kaithi": "2",
        "cluster_prepend_joiner": "2",
        # Min wins over max (was 50x40; flex was 60).
        "mui_minmax_w": "100",
        "mui_minmax_h": "80",
        "mui_flex_minmax_h": "150",
        # On the rim (was 7070,7070: radius 9998.5).
        "circle_45_x": "7071",
        "circle_45_y": "7071",
    }
    for k, v in expect.items():
        check(got.get(k) == v,
              f"{k}: got {got.get(k)!r} want {v!r}")
    print("closure64-c OK")


if __name__ == "__main__":
    main()
