#!/usr/bin/env python3
"""Closure batch 60, track C (graphics/text/UI) oracle checks.

Host-only: builds a probe with yevc and asserts the exact
numeric/pixel values the batch fixed. No phone proof is
claimed; the app on Ibrahim's phone is the device check.

Defects pinned here (before -> after):
  * Wu AA line accumulated a truncated per-mille gradient:
    a 10000x3333 line ended 3px short of its endpoint
    (full ink at y=3330, none at y=3333) and sat 1.5px
    low at its midpoint. The intercept is now the exact
    rational per step.
  * Arabic letters outside the presentation-form table
    (U+0620, U+066E..U+06FF groups, all of Extended-B)
    had no joining type, so neighbours shaped isolated;
    U+075A/U+077A/U+077B/U+08AD/U+08C9 had the wrong type;
    U+0674 high hamza (a non-joining letter) was treated
    as a transparent zero-advance mark.
  * Bidi: Extended-B read as neutrals, U+0600/U+0601 and
    U+06DD were not AN (06DD/06DE were NSM, their AN/ON
    cases unreachable), U+06E5 read AL instead of NSM,
    and Extended Arabic-Indic digits were AN instead of
    EN (level 2 in an LTR paragraph instead of 0).
  * 3D angle/project/quaternion at extreme scales: dot
    and length products overflowed/underflowed, so
    parallel 1e200 and 1e-200 vectors both read 90
    degrees, projection read NaN/zero, and normalising
    (1e200,0,0,1e200) gave the zero quaternion.
  * MUI fling dropped its analytic tail when the 600
    frame cap stopped the loop: 1000dp/s at friction 999
    read 7522dp against the exact 16667dp.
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
    g3 = (ROOT / "std/graphics3d.yev").read_text()
    mui = (ROOT / "std/mobile_ui.yev").read_text()
    for sig in (
        "fn gfx_draw_line_aa(canvas: &mut GfxCanvas, x0: Int, y0: Int,",
        "fn gfx_arabic_joining(cp: Int) -> Int",
        "fn gfx_bidi_class(cp: Int) -> Int",
        "fn g3_vec_angle_deg(a: &Vec3, b: &Vec3) -> Float",
        "fn g3_quat_normalize(q: &G3Quat) -> G3Quat",
        "fn mui_fling_distance(velocity_dp_s: Int, friction_mille: Int) -> Int",
    ):
        check(sig in gfx or sig in g3 or sig in mui,
              f"signature kept: {sig}")
    for marker in ("closure60-c",):
        check(marker in gfx and marker in g3 and marker in mui,
              f"marker {marker} in gfx/g3/mui")
    check(YEVC.exists(), f"yevc missing at {YEVC}")

    probe = r'''
import "std/gfx.yev";
import "std/graphics3d.yev";
import "std/mobile_ui.yev";
fn kv(k: &String, v: Int) -> Unit {
    println(k + "=" + gfx_int_to_string(v));
}
fn forms(text: &String) -> String {
    let p = gfx_arabic_shape_pairs(&gfx_utf8_decode(text));
    var o = ""; var i = 0;
    while i < p.len() {
        o = o + gfx_int_to_string(p[i + 1]) + ",";
        i = i + 2;
    }
    return o;
}
fn levels(text: &String) -> String {
    let lv = gfx_bidi_levels(&gfx_utf8_decode(text), false);
    var o = ""; var i = 0;
    while i < lv.len() {
        o = o + gfx_int_to_string(lv[i]) + ",";
        i = i + 1;
    }
    return o;
}
fn main() -> Int {
    // Wu line: exact endpoints and midpoint.
    var c = gfx_canvas_new(10, 10, GFX_WHITE);
    gfx_draw_line_aa(&mut c, 0, 0, 3, 2, GFX_BLACK);
    kv(&"wu_end_y2", 255 - gfx_red_of(c.pixels[2 * 10 + 3]));
    kv(&"wu_end_y1", 255 - gfx_red_of(c.pixels[1 * 10 + 3]));
    var lc = gfx_canvas_new(3010, 1010, GFX_WHITE);
    gfx_draw_line_aa(&mut lc, 0, 0, 3000, 1000, GFX_BLACK);
    kv(&"wu_long_end", 255 - gfx_red_of(
        lc.pixels[1000 * 3010 + 3000]));
    kv(&"wu_long_end_below", 255 - gfx_red_of(
        lc.pixels[999 * 3010 + 3000]));
    kv(&"wu_long_mid", 255 - gfx_red_of(
        lc.pixels[500 * 3010 + 1500]));
    // Arabic joining: beh + X + beh forms.
    println("f_0672=" + forms(&"ب\u{672}ب"));
    println("f_0678=" + forms(&"ب\u{678}ب"));
    println("f_0620=" + forms(&"ب\u{620}ب"));
    println("f_0870=" + forms(&"ب\u{870}ب"));
    println("f_06fa=" + forms(&"ب\u{6fa}ب"));
    println("f_0674=" + forms(&"ب\u{674}ب"));
    println("f_075a=" + forms(&"ب\u{75a}ب"));
    println("f_077a=" + forms(&"ب\u{77a}ب"));
    println("f_08ad=" + forms(&"ب\u{8ad}ب"));
    println("f_08c9=" + forms(&"ب\u{8c9}ب"));
    kv(&"measure_0674",
       gfx_measure_text_milli(&"\u{674}", 1000));
    // Bidi classes and levels.
    kv(&"bidi_0870", gfx_bidi_class(2160));
    kv(&"bidi_0600", gfx_bidi_class(1536));
    kv(&"bidi_06dd", gfx_bidi_class(1757));
    kv(&"bidi_06de", gfx_bidi_class(1758));
    kv(&"bidi_06e5", gfx_bidi_class(1765));
    kv(&"bidi_06f0", gfx_bidi_class(1776));
    kv(&"bidi_0660", gfx_bidi_class(1632));
    kv(&"bidi_0674", gfx_bidi_class(1652));
    println("levels_persian=" + levels(&"a \u{6f1}\u{6f2} b"));
    println("levels_arabic=" + levels(&"a \u{661}\u{662} b"));
    // 3D extremes.
    kv(&"angle_huge_par", toInt(g3_vec_angle_deg(
        &g3_vec(1.0e200, 0.0, 0.0),
        &g3_vec(1.0e200, 0.0, 0.0)) * 1000.0));
    kv(&"angle_tiny_par", toInt(g3_vec_angle_deg(
        &g3_vec(1.0e-200, 0.0, 0.0),
        &g3_vec(1.0e-200, 0.0, 0.0)) * 1000.0));
    // Rounded milli-degrees (closure63-c): the
    // atan2(|cross|, dot) angle is 44.999999999, which
    // truncated to 44999; the value is exact to 1e-9.
    kv(&"angle_huge_45", toInt(g3_vec_angle_deg(
        &g3_vec(1.0e200, 0.0, 0.0),
        &g3_vec(1.0e200, 1.0e200, 0.0)) * 1000.0 + 0.5));
    let q = G3Quat { x: 1.0e200, y: 0.0, z: 0.0, w: 1.0e200 };
    kv(&"quat_norm_huge_x",
       toInt(g3_quat_normalize(&q).x * 1000.0));
    let q2 = G3Quat { x: 1.0e-200, y: 0.0, z: 0.0, w: 1.0e-200 };
    kv(&"quat_norm_tiny_x",
       toInt(g3_quat_normalize(&q2).x * 1000.0));
    let rot = g3_quat_rotate(&q, &g3_vec(0.0, 1.0, 0.0));
    kv(&"quat_rot_huge_y", toInt(rot.y * 1000.0));
    kv(&"quat_rot_huge_z", toInt(rot.z * 1000.0));
    kv(&"quat_inv_huge_x",
       toInt(g3_quat_inverse(&q).x * 1.0e203));
    let proj = g3_vec_project(&g3_vec(1.0e200, 1.0e200, 0.0),
                              &g3_vec(1.0e200, 0.0, 0.0));
    kv(&"proj_huge_scaled", toInt(proj.x / 1.0e197));
    let proj2 = g3_vec_project(
        &g3_vec(3.0e-200, 4.0e-200, 0.0),
        &g3_vec(1.0e-200, 0.0, 0.0));
    kv(&"proj_tiny_scaled", toInt(proj2.x / 1.0e-203));
    // Fling tail.
    kv(&"fling_920", mui_fling_distance(1000, 920));
    kv(&"fling_990", mui_fling_distance(1000, 990));
    kv(&"fling_999", mui_fling_distance(1000, 999));
    kv(&"fling_neg_999", mui_fling_distance(0 - 1000, 999));
    println("CLOSURE60C DONE");
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "probe60c.yev"
        exe = pathlib.Path(td) / "probe60c"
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
    check("CLOSURE60C DONE" in out, "probe finished")
    got = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            got[k] = v
    expect = {
        "wu_end_y2": "255",
        "wu_end_y1": "0",
        "wu_long_end": "255",
        "wu_long_end_below": "0",
        "wu_long_mid": "255",
        # initial, final, isolated (right-joining X)
        "f_0672": "2,1,0,",
        "f_0870": "2,1,0,",
        "f_075a": "2,1,0,",
        # initial, medial, final (dual-joining X)
        "f_0678": "2,3,1,",
        "f_0620": "2,3,1,",
        "f_06fa": "2,3,1,",
        "f_077a": "2,3,1,",
        # non-joining X breaks both sides
        "f_0674": "0,0,0,",
        "f_08ad": "0,0,0,",
        "f_08c9": "0,0,0,",
        "bidi_0870": "2",   # AL
        "bidi_0600": "4",   # AN
        "bidi_06dd": "4",   # AN
        "bidi_06de": "7",   # ON
        "bidi_06e5": "5",   # NSM
        "bidi_06f0": "3",   # EN
        "bidi_0660": "4",   # AN
        "bidi_0674": "2",   # AL
        "levels_persian": "0,0,0,0,0,0,",
        "levels_arabic": "0,0,2,2,0,0,",
        "angle_huge_par": "0",
        "angle_tiny_par": "0",
        "angle_huge_45": "45000",
        "quat_norm_huge_x": "707",
        "quat_norm_tiny_x": "707",
        "quat_rot_huge_y": "0",
        "quat_rot_huge_z": "1000",
        "quat_inv_huge_x": "-500",
        "proj_huge_scaled": "1000",
        "proj_tiny_scaled": "3000",
        "fling_920": "208",
        "fling_990": "1667",
        "fling_999": "16667",
        "fling_neg_999": "-16667",
    }
    for k, v in expect.items():
        check(got.get(k) == v, f"{k}: got {got.get(k)!r} want {v!r}")
    check(int(got.get("measure_0674", "0")) > 0,
          "high hamza has a real advance")
    print("closure60-c OK")


if __name__ == "__main__":
    main()
