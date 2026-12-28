#!/usr/bin/env python3
"""Closure batch 61, track C (graphics/text/UI) oracle checks.

Host-only: builds a probe with yevc and asserts the exact
numeric/pixel values the batch fixed. No phone proof is
claimed; the app on Ibrahim's phone is the device check.

Defects pinned here (before -> after):
  * Bidi W7 ran before W5: in RTL text "abc 50%" the
    number became L before the percent sign could join it
    as ET, so the sign detached to the front of the phrase
    ("%abc 50" instead of "abc 50%"). Rules now run in
    UAX #9 order W2, W4, W5, W6, W7.
  * Kern base parity: the Latin Extended-A ranges for
    L/N/Z start on odd codepoints (capital is odd), but
    the even-capital rule mapped U+0139 (capital L-acute)
    to lowercase l and U+013A to L, so the L-Y kern was
    missed for the capital (measured 23px vs LY 22px at
    scale 2000) and wrongly applied to the lowercase.
  * Pie apex coverage: the signed distance at the apex is
    0, so the centre pixel read half coverage for any
    sweep (128 for a quarter pie, exact 64; 128 for an
    eighth, exact 32) and a small pie inked 11% over its
    area. The 3x3 apex neighbourhood is supersampled.
  * gfx_sin_milli at 1e5 fixed-point scale with
    truncating divisions was off by a full per-mille at
    1780 of 360000 milli-degree steps and non-monotonic
    in the first quadrant (992 at 82.518 degrees, 991 at
    82.519). Now 1e6 scale, rounded divisions, monotonic.
  * anim_sin Taylor at |r| near pi cancelled to -7.7e-7
    at sin(pi) and sine easings ended at 0.999999.
    Folded to [-pi/2, pi/2]; max error ~1e-9.
  * Spring semi-implicit Euler read 0.3441 at t=0.1s for
    stiffness 100/damping 10 against the exact 0.3403.
    The update is now the exact closed-form solution per
    damping regime.
  * Chart pie slice seams: alpha-over of adjacent slices
    composed two half-coverages to 75%, leaving a pale
    surface line along every boundary (boundary pixel
    (80,186,119) against the exact slice average
    (30,131,154)). Slices composite coverage-weighted.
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
    anim = (ROOT / "std/animation.yev").read_text()
    mui = (ROOT / "std/mobile_ui.yev").read_text()
    for sig in (
        "fn gfx_bidi_levels_flat(cps: &List<Int>,",
        "fn gfx_kern_base(cp: Int) -> Int",
        "fn gfx_fill_pie_aa(canvas: &mut GfxCanvas, cx: Int, cy: Int,",
        "fn gfx_sin_milli(milli_deg: Int) -> Int",
        "fn anim_sin(x: Float) -> Float",
        "fn anim_spring_update(spring: &mut AnimSpring, dt_ms: Int) -> Float",
        "fn mui_render_chart(app: &MuiApp, id: Int, canvas: &mut GfxCanvas,",
    ):
        check(sig in gfx or sig in anim or sig in mui,
              f"signature kept: {sig}")
    check("closure61-c" in gfx and "closure61-c" in anim
          and "closure61-c" in mui, "marker closure61-c")
    check(YEVC.exists(), f"yevc missing at {YEVC}")

    probe = r'''
import "std/gfx.yev";
import "std/animation.yev";
import "std/mobile_ui.yev";
fn kv(k: &String, v: Int) -> Unit {
    println(k + "=" + gfx_int_to_string(v));
}
fn ink(c: &GfxCanvas) -> Int {
    var total = 0; var i = 0;
    while i < c.pixels.len() {
        total = total + (255 - gfx_red_of(c.pixels[i]));
        i = i + 1;
    }
    return total;
}
fn main() -> Int {
    // Bidi ET trailing a number inside an LTR phrase in
    // RTL text stays attached to the number.
    println("pct_visual=" + gfx_bidi_visual_text(
        &"\u{5d0}\u{5d1} abc 50% \u{5d2}"));
    println("dollar_visual=" + gfx_bidi_visual_text(
        &"\u{5d0}\u{5d1} abc 1$ \u{5d2}"));
    // Kern parity for odd-capital ranges.
    kv(&"kern_LacuteY", gfx_kern_em(313, 89));
    kv(&"kern_lacuteY", gfx_kern_em(314, 89));
    kv(&"kern_base_323", gfx_kern_base(323));
    kv(&"kern_base_377", gfx_kern_base(377));
    kv(&"measure_LY", gfx_measure_text_milli(&"LY", 2000));
    kv(&"measure_LacuteY",
       gfx_measure_text_milli(&"\u{139}Y", 2000));
    // Pie apex coverage.
    var c = gfx_canvas_new(101, 101, GFX_WHITE);
    gfx_fill_pie_aa(&mut c, 50, 50, 40, 0, 90000,
                    GFX_BLACK, 255);
    kv(&"pie_quarter_ink255", ink(&c));
    kv(&"pie_centre", 255 - gfx_red_of(c.pixels[50 * 101 + 50]));
    var c8 = gfx_canvas_new(101, 101, GFX_WHITE);
    gfx_fill_pie_aa(&mut c8, 50, 50, 40, 0, 45000,
                    GFX_BLACK, 255);
    kv(&"pie_eighth_centre",
       255 - gfx_red_of(c8.pixels[50 * 101 + 50]));
    var cs = gfx_canvas_new(11, 11, GFX_WHITE);
    gfx_fill_pie_aa(&mut cs, 5, 5, 3, 0, 90000,
                    GFX_BLACK, 255);
    kv(&"pie_small_ink255", ink(&cs));
    // Integer sine: monotonic, correctly rounded spots.
    var mono = 1; var prev = gfx_sin_milli(0); var d = 1;
    while d <= 90000 {
        let s = gfx_sin_milli(d);
        if s < prev { mono = 0; }
        prev = s; d = d + 1;
    }
    kv(&"sin_mono_q1", mono);
    kv(&"sin_82518", gfx_sin_milli(82518));
    kv(&"sin_82519", gfx_sin_milli(82519));
    kv(&"sin_358940", gfx_sin_milli(358940));
    kv(&"sin_30000", gfx_sin_milli(30000));
    kv(&"cos_60000", gfx_cos_milli(60000));
    // Float sine endpoints and easing end.
    kv(&"anim_sin_pi_nano",
       toInt(anim_sin(ANIM_PI) * 1000000000.0));
    kv(&"ease_in_sine_1", toInt(anim_ease(8, 1.0) * 1000000.0));
    kv(&"ease_out_sine_1",
       toInt(anim_ease(9, 1.0) * 1000000.0));
    // Spring exact solution, all three regimes.
    var sp = anim_spring_new(0.0, 1.0, 100.0, 10.0, 1.0);
    kv(&"spring_100ms",
       toInt(anim_spring_update(&mut sp, 100) * 1000000.0));
    kv(&"spring_vel_100ms",
       toInt(anim_spring_velocity(&sp) * 1000000.0));
    var sp2 = anim_spring_new(0.0, 1.0, 100.0, 20.0, 1.0);
    kv(&"spring_crit_500ms",
       toInt(anim_spring_update(&mut sp2, 500) * 1000000.0));
    var sp3 = anim_spring_new(0.0, 1.0, 100.0, 30.0, 1.0);
    kv(&"spring_over_500ms",
       toInt(anim_spring_update(&mut sp3, 500) * 1000000.0));
    var sp4 = anim_spring_new(0.0, 100.0, 170.0, 20.0, 1.0);
    var peak = 0.0; var step = 0;
    while step < 300 {
        let v = anim_spring_update(&mut sp4, 16);
        if v > peak { peak = v; }
        step = step + 1;
    }
    kv(&"spring_peak_milli", toInt(peak * 1000.0));
    kv(&"spring_settled_milli",
       toInt(anim_spring_value(&sp4) * 1000.0));
    // Chart pie boundary pixel is the slice average, not
    // a pale surface seam.
    var app = mui_app_new(200, 200);
    let root = mui_root(&app);
    mui_set_padding(&mut app, root, 0);
    let ch = mui_chart(&mut app, root, &"ch", MUI_CHART_PIE);
    var data: List<Int> = [1, 1, 1, 1];
    mui_chart_set_data(&mut app, ch, &data);
    mui_layout(&mut app);
    var cv = gfx_canvas_new(200, 200, GFX_WHITE);
    mui_render(&mut app, &mut cv);
    kv(&"seam_px", cv.get_pixel(160, 90));
    kv(&"slice0_colour", mui_chart_color(&app, 0));
    kv(&"slice1_colour", mui_chart_color(&app, 1));
    println("CLOSURE61C DONE");
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "probe61c.yev"
        exe = pathlib.Path(td) / "probe61c"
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
    check("CLOSURE61C DONE" in out, "probe finished")
    got = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            got[k] = v
    expect = {
        # Hebrew letters reversed around the intact phrase.
        "pct_visual": "ג abc 50% בא",
        "dollar_visual": "ג abc 1$ בא",
        "kern_LacuteY": "-70",
        "kern_lacuteY": "0",
        "kern_base_323": "78",   # capital N-acute -> N
        "kern_base_377": "90",   # capital Z-acute -> Z
        "measure_LY": "22",
        "measure_LacuteY": "22",
        # Exact quarter ink is pi*1600/4*255 = 320442;
        # centre exact coverage is 255/4 = 64.
        "pie_quarter_ink255": "320599",
        "pie_centre": "64",
        # Supersampled eighth centre (exact 32, was 128).
        "pie_eighth_centre": "38",
        # Exact small ink pi*9/4*255 = 1802 (was 2004).
        "pie_small_ink255": "1940",
        "sin_mono_q1": "1",
        "sin_82518": "991",
        "sin_82519": "991",
        "sin_358940": "-18",
        "sin_30000": "500",
        "cos_60000": "500",
        "anim_sin_pi_nano": "0",
        "ease_in_sine_1": "1000000",
        "ease_out_sine_1": "1000000",
        # Closed-form damped oscillator values.
        "spring_100ms": "340299",
        "spring_vel_100ms": "5335071",
        "spring_crit_500ms": "959572",
        "spring_over_500ms": "826595",
        "spring_peak_milli": "102328",
        "spring_settled_milli": "100000",
        # Boundary pixel = average of slice colours
        # (37,99,235) and (22,163,74) -> (30,131,155).
        "seam_px": "1999771",
        "slice0_colour": "2450411",
        "slice1_colour": "1483594",
    }
    for k, v in expect.items():
        check(got.get(k) == v, f"{k}: got {got.get(k)!r} want {v!r}")
    print("closure61-c OK")


if __name__ == "__main__":
    main()
