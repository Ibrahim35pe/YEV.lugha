#!/usr/bin/env python3
"""Closure batch 63, track C (graphics/text/UI) oracle checks.

Host-only: builds a probe with yevc and asserts the exact
numeric/pixel values the batch fixed. No phone proof is
claimed; the app on Ibrahim's phone is the device check.

Defects pinned here (before -> after):
  * gfx_atan2_milli_deg truncated its CORDIC table and
    shift divisions: atan2(52681, 84998) read 31786
    against the true 31790.26 (error up to 4.3
    milli-degrees over the circle). Nano-degree table
    with rounded divisions: 31790, within half a
    milli-degree everywhere sampled.
  * Rotated/sheared context fillRect inverse-mapped the
    pixel corner at full alpha: a 20x10 rect at 45
    degrees inked 203 hard pixels for 200px of area,
    shifted half a pixel north-west. Analytic coverage
    at the pixel centre: ink 198.93px, edge pixel
    (29,10) half-covered, (44,24) empty.
  * Bidi mirroring missed the remaining relation
    families (not-less, precedes, square-image, curly
    logic): U+228F/U+22D6/U+226E kept their LTR glyph
    in RTL text. Pairs are Bidi_Mirroring_Glyph values.
  * Hangul extended jamo (L-ext U+A960, V-ext U+D7B0,
    T-ext U+D7FB) split one syllable into three
    clusters; the main block already joined.
  * g3_sin never folded to [-pi/2, pi/2]: sin(pi) and
    cos(pi/2) read 7.7e-7, shearing every 90-degree
    rotation matrix. Both read 0 now.
  * g3_atan squared its argument in the half-angle
    reduction: atan(1e200) read 0, atan(inf) NaN, and
    atan2(1e200, 1) / atan2(1, 1e-200) read 0 instead
    of pi/2; atan2(inf, inf) read 0 instead of pi/4.
  * g3_vec_angle_deg used acos(dot): (1,0,0) vs
    (1,1e-8,0) read 0 degrees instead of 5.73e-7.
    atan2(|cross|, dot) reads 573 nano-degrees.
  * g3_mat_inverse's absolute 1e-12 pivot test called
    diag(1e-13) singular and returned identity (the
    normal matrix of a tiny model too). Row-scaled
    pivoting inverts it (m00 = 1e13); a truly singular
    matrix still reports ok=false.
  * g3_mat_decompose squared column components plainly:
    a 1e200 column read scale inf and rotation 0.
    Scaled lengths read 1e200 and rotation identity.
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
    for sig in (
        "fn gfx_atan2_milli_deg(y: Int, x: Int) -> Int",
        "fn gfx_context_fill_rect(ctx: &mut GfxContext, x: Int, y: Int,",
        "fn gfx_bidi_mirror(cp: Int) -> Int",
        "fn gfx_text_cluster_end(cps: &List<Int>, start: Int) -> Int",
        "fn g3_sin(x: Float) -> Float",
        "fn g3_atan(x: Float) -> Float",
        "fn g3_atan2(y: Float, x: Float) -> Float",
        "fn g3_vec_angle_deg(a: &Vec3, b: &Vec3) -> Float",
        "fn g3_mat_inverse(m: &Mat4) -> G3MatInverse",
        "fn g3_mat_decompose(m: &Mat4) -> G3Decomposed",
    ):
        check(sig in gfx or sig in g3, f"signature kept: {sig}")
    check("closure63-c" in gfx and "closure63-c" in g3,
          "marker closure63-c")
    check(YEVC.exists(), f"yevc missing at {YEVC}")

    probe = r'''
import "std/gfx.yev";
import "std/graphics3d.yev";
fn kv(k: &String, v: Int) -> Unit {
    println(k + "=" + gfx_int_to_string(v));
}
fn micro(v: Float) -> Int {
    if v >= 0.0 { return toInt(v * 1000000.0 + 0.5); }
    return 0 - toInt((0.0 - v) * 1000000.0 + 0.5);
}
fn main() -> Int {
    kv(&"atan2_big", gfx_atan2_milli_deg(52681, 84998));
    kv(&"atan2_1_3", gfx_atan2_milli_deg(1, 3));
    kv(&"atan2_3_1", gfx_atan2_milli_deg(3, 1));
    kv(&"atan2_neg", gfx_atan2_milli_deg(0 - 52681, 0 - 84998));
    // Rotated rect: analytic coverage, ink near area.
    var ctx = gfx_context_new(61, 61, GFX_WHITE);
    ctx.transform = gfx_transform_rotate(45000);
    ctx.transform.tx = 30;
    ctx.transform.ty = 10;
    ctx.paint = gfx_paint_new(GFX_BLACK);
    drawRect(&mut ctx, 0, 0, 20, 10);
    var ink = 0; var yy = 0;
    while yy < 61 {
        var xx = 0;
        while xx < 61 {
            ink = ink + (255
                - gfx_red_of(ctx.canvas.pixels[yy * 61 + xx]));
            xx = xx + 1;
        }
        yy = yy + 1;
    }
    kv(&"rot_rect_ink_x100", ink * 100 / 255);
    kv(&"rot_px_29_10",
       255 - gfx_red_of(ctx.canvas.pixels[10 * 61 + 29]));
    kv(&"rot_px_44_24",
       255 - gfx_red_of(ctx.canvas.pixels[24 * 61 + 44]));
    // Bidi mirror relation families, both directions.
    kv(&"mirror_226e", gfx_bidi_mirror(8814));
    kv(&"mirror_226f", gfx_bidi_mirror(8815));
    kv(&"mirror_227a", gfx_bidi_mirror(8826));
    kv(&"mirror_227b", gfx_bidi_mirror(8827));
    kv(&"mirror_228f", gfx_bidi_mirror(8847));
    kv(&"mirror_2290", gfx_bidi_mirror(8848));
    kv(&"mirror_22d6", gfx_bidi_mirror(8918));
    kv(&"mirror_22d7", gfx_bidi_mirror(8919));
    kv(&"mirror_22ea", gfx_bidi_mirror(8938));
    kv(&"mirror_22eb", gfx_bidi_mirror(8939));
    // Hangul extended jamo joins like the main block.
    var cps: List<Int> = [43360, 55216, 55291, 97];
    kv(&"hangul_ext_end", gfx_text_cluster_end(&cps, 0));
    var cps2: List<Int> = [4352, 4448, 4520, 97];
    kv(&"hangul_std_end", gfx_text_cluster_end(&cps2, 0));
    // 3D sine fold.
    kv(&"sin_pi_micro", micro(g3_sin(G3_PI)));
    kv(&"cos_90_micro", micro(g3_cos(G3_PI / 2.0)));
    kv(&"sin_neg_pi_micro", micro(g3_sin(0.0 - G3_PI)));
    kv(&"sin_2p5_micro", micro(g3_sin(2.5)));
    // atan / atan2 at extreme arguments.
    kv(&"atan_huge_micro", micro(g3_atan(1.0e200)));
    kv(&"atan_inf_micro", micro(g3_atan(1.0 / 0.0)));
    kv(&"atan2_huge_micro", micro(g3_atan2(1.0e200, 1.0)));
    kv(&"atan2_tinyx_micro", micro(g3_atan2(1.0, 1.0e-200)));
    kv(&"atan2_inf_inf_micro",
       micro(g3_atan2(1.0 / 0.0, 1.0 / 0.0)));
    kv(&"atan2_inf_neginf_micro",
       micro(g3_atan2(1.0 / 0.0, 0.0 - 1.0 / 0.0)));
    // Small angle between vectors.
    let a = g3_vec(1.0, 0.0, 0.0);
    let b = g3_vec(1.0, 0.00000001, 0.0);
    kv(&"angle_tiny_nano",
       toInt(g3_vec_angle_deg(&a, &b) * 1000000000.0 + 0.5));
    let b2 = g3_vec(1.0, 0.000001, 0.0);
    kv(&"angle_1e6_nano",
       toInt(g3_vec_angle_deg(&a, &b2) * 1000000000.0 + 0.5));
    let b3 = g3_vec(0.0 - 1.0, 0.0, 0.0);
    kv(&"angle_180_micro", micro(g3_vec_angle_deg(&a, &b3)));
    // Inverse at tiny scale; singular still rejected.
    let m = g3_mat_scaling(0.0000000000001,
                           0.0000000000001,
                           0.0000000000001);
    let inv = g3_mat_inverse(&m);
    kv(&"inv_small_ok", if inv.ok { 1 } else { 0 });
    kv(&"inv_small_m00_e12",
       toInt(inv.mat.m00 / 1000000000000.0 + 0.5));
    let m2 = g3_mat_scaling(0.0000000000001, 1.0, 1.0);
    let inv2 = g3_mat_inverse(&m2);
    kv(&"inv_mixed_ok", if inv2.ok { 1 } else { 0 });
    kv(&"inv_mixed_m11_micro", micro(inv2.mat.m11));
    let sing = g3_mat_inverse(&g3_mat_scaling(1.0, 0.0, 1.0));
    kv(&"inv_singular_ok", if sing.ok { 1 } else { 0 });
    // Decompose at huge scale; mirror still detected.
    let d = g3_mat_decompose(
        &g3_mat_scaling(1.0e200, 2.0, 3.0));
    kv(&"decomp_scale_inf",
       if d.scale.x > 1.7976931348623157e308 { 1 } else { 0 });
    kv(&"decomp_rot_m00_micro", micro(d.rotation.m00));
    kv(&"decomp_sy_micro", micro(d.scale.y));
    let d2 = g3_mat_decompose(
        &g3_mat_scaling(0.0 - 2.0, 3.0, 4.0));
    kv(&"decomp_mirrored", if d2.mirrored { 1 } else { 0 });
    kv(&"decomp_sx_micro", micro(d2.scale.x));
    println("CLOSURE63C DONE");
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "probe63c.yev"
        exe = pathlib.Path(td) / "probe63c"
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
    check("CLOSURE63C DONE" in out, "probe finished")
    got = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            got[k] = v
    expect = {
        # True 31790.26 (was 31786).
        "atan2_big": "31790",
        "atan2_1_3": "18435",
        "atan2_3_1": "71565",
        "atan2_neg": "-148210",
        # Ink 198.93px for 200px area (was 203 hard);
        # edge pixel half-covered, outside pixel empty.
        "rot_rect_ink_x100": "19893",
        "rot_px_29_10": "128",
        "rot_px_44_24": "0",
        "mirror_226e": "8815",
        "mirror_226f": "8814",
        "mirror_227a": "8827",
        "mirror_227b": "8826",
        "mirror_228f": "8848",
        "mirror_2290": "8847",
        "mirror_22d6": "8919",
        "mirror_22d7": "8918",
        "mirror_22ea": "8939",
        "mirror_22eb": "8938",
        # One syllable cluster (was 1).
        "hangul_ext_end": "3",
        "hangul_std_end": "3",
        # Folded sine (was 1 micro = 7.7e-7).
        "sin_pi_micro": "0",
        "cos_90_micro": "0",
        "sin_neg_pi_micro": "0",
        "sin_2p5_micro": "598472",
        # pi/2 = 1570796 micro (was 0 / NaN).
        "atan_huge_micro": "1570796",
        "atan_inf_micro": "1570796",
        "atan2_huge_micro": "1570796",
        "atan2_tinyx_micro": "1570796",
        # pi/4 and 3pi/4 (was 0).
        "atan2_inf_inf_micro": "785398",
        "atan2_inf_neginf_micro": "2356194",
        # 5.73e-7 deg = 573 nano (was 0); 1e-6 exact.
        "angle_tiny_nano": "573",
        "angle_1e6_nano": "57296",
        "angle_180_micro": "180000000",
        # diag(1e-13) inverts to 1e13 (was ok=false).
        "inv_small_ok": "1",
        "inv_small_m00_e12": "10",
        "inv_mixed_ok": "1",
        "inv_mixed_m11_micro": "1000000",
        "inv_singular_ok": "0",
        # Huge column: finite scale, identity rotation
        # (was inf / 0).
        "decomp_scale_inf": "0",
        "decomp_rot_m00_micro": "1000000",
        "decomp_sy_micro": "2000000",
        "decomp_mirrored": "1",
        "decomp_sx_micro": "-2000000",
    }
    for k, v in expect.items():
        check(got.get(k) == v,
              f"{k}: got {got.get(k)!r} want {v!r}")
    print("closure63-c OK")


if __name__ == "__main__":
    main()
