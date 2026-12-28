#!/usr/bin/env python3
"""Closure38-a checks: frame / density / safe-area clipping.

Device state: app v1.2.3 works, clipping/cropping remains.
Verified-in-code root causes fixed here:

1. mui flex_shrink was stored but never applied: a column
   taller than the safe area (360x800dp phone, landscape,
   split-screen, in-app keyboard open) placed its last
   children below the screen; a row wider than the screen
   (8 keyboard buttons x 64dp min + gaps = 568dp) placed
   its last children off the side (probe: kb7 x=-208,
   toggle bottom 803 in a 784dp safe area).
2. Tasks list was a fixed 34% of screen height; now flex.
3. Effective frame density used the width axis only and
   mui density clamped to 750..4000, cropping the bottom
   by a pixel on common panels and ~44% on low-density
   large displays.
4. Edge-to-edge disabled adjustResize but the IME inset
   was not reported, so the system keyboard covered the
   bottom controls; safe_b was also clamped to 200dp.
   No cutout mode: system letterboxing in landscape.
5. Bridge: torn pending resize (two plain ints), density
   ANY/NONE unguarded, px->dp truncation, bilinear edge
   extrapolation past 0..255, 32-bit background fill into
   a possible RGB_565 buffer, unknown buffer formats
   written as RGBA, resize-race frame stretched to the
   new buffer aspect instead of letterboxed.
6. Long single-line labels drew past their node; text
   nodes reserved wrapped height but drew one line.

Evidence: host C logic test, panel calculations below,
structural checks, and (when yevc is built) a behavioural
YEV probe of the layout/text fixes.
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


def frame_size(w, h):
    while w > 1920 or h > 1920 or w * h > 1080 * 1920:
        w, h = w * 3 // 4, h * 3 // 4
    return max(w, 1), max(h, 1)


def px_to_dp(px, density):
    return (px * 1000 + density // 2) // density


def eff_density(fw, fh, w_dp, h_dp):
    return min((fw * 1000 + w_dp // 2) // w_dp,
               (fh * 1000 + h_dp // 2) // h_dp)


# Panel calculations: frame cap, dp size, effective
# density, and proof the dp layout fits inside the frame
# on both axes (extent <= frame) at that density.
panels = [
    # (win_w, win_h, density_milli, frame, dp)
    (1080, 2400, 2625, (810, 1800), (411, 914)),
    (1080, 2400, 3000, (810, 1800), (360, 800)),
    (1440, 3120, 3500, (810, 1755), (411, 891)),
    (720, 1600, 2000, (720, 1600), (360, 800)),
    (2400, 1080, 2625, (1800, 810), (914, 411)),
]
for win_w, win_h, dens, want_frame, want_dp in panels:
    fw, fh = frame_size(win_w, win_h)
    w_dp, h_dp = px_to_dp(win_w, dens), px_to_dp(win_h, dens)
    eff = eff_density(fw, fh, w_dp, h_dp)
    extent_w = w_dp * eff / 1000
    extent_h = h_dp * eff / 1000
    print(f"panel {win_w}x{win_h}@{dens / 1000}: "
          f"dp={w_dp}x{h_dp} frame={fw}x{fh} "
          f"upscale={win_w / fw:.3f}x eff={eff} "
          f"extent={extent_w:.1f}x{extent_h:.1f}")
    check(f"panel {win_w}x{win_h}@{dens} frame/dp",
          (fw, fh) == want_frame and (w_dp, h_dp) == want_dp)
    check(f"panel {win_w}x{win_h}@{dens} layout fits frame",
          extent_w <= fw + 0.5 and extent_h <= fh + 0.5)
    check(f"panel {win_w}x{win_h}@{dens} aspect kept",
          abs(win_w / win_h - fw / fh) < 0.01)

# Low-density large display: effective density below the
# old 750 clamp must survive (3840dp wide, 1620px frame).
check("low-density effective density below old clamp",
      eff_density(1620, 911, 3840, 2160) == 422)

# Host C logic test (frame/density/letterbox/format).
with tempfile.TemporaryDirectory() as td:
    exe = pathlib.Path(td) / "test_android_logic"
    build = subprocess.run(
        ["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
         "-o", str(exe),
         str(ROOT / "android/tests/test_android_logic.c")],
        capture_output=True, text=True)
    check("host logic test builds", build.returncode == 0)
    if build.returncode == 0:
        run = subprocess.run([str(exe)], capture_output=True,
                             text=True)
        check("host logic test passes",
              run.returncode == 0
              and "ANDROID LOGIC HOST TEST PASSED" in run.stdout)
        for line in run.stdout.splitlines():
            if "frame " in line or "density" in line \
                    or "letterbox" in line:
                print("  " + line)

logic = (ROOT / "android/yev_android_logic.h").read_text()
for name in ("yev_frame_size", "yev_density_milli_from_dpi",
             "yev_px_to_dp", "yev_effective_density_milli",
             "yev_letterbox_rect", "yev_window_format_writable"):
    check(f"logic helper {name}", name in logic)

bridge = (ROOT / "android/yev_android_bridge.c").read_text()
check("bridge atomic pending size",
      "_Atomic int64_t pending_size" in bridge
      and "atomic_exchange(&g.pending_size" in bridge)
check("bridge letterbox blit",
      "yev_letterbox_rect(fw, fh" in bridge)
check("bridge buffer format guard",
      "buffer_writable(&buffer)" in bridge
      and "yev_window_format_writable" in bridge)
check("bridge bilinear edge clamp",
      "if (fy < 0) fy = 0;" in bridge
      and "if (fx < 0) fx = 0;" in bridge)
check("bridge density guard",
      "yev_density_milli_from_dpi(dpi)" in bridge)
check("bridge frame before lock kept",
      bridge.index("_YEVyev__android__frame(g.app, fw, fh)")
      < bridge.index("ANativeWindow_lock(g.window, &buffer, NULL)",
                      bridge.index("render_locked")))

java = (ROOT / "android/java/com/yev/tasks/YevActivity.java"
        ).read_text()
check("java IME+systemBars+cutout insets",
      "WindowInsets.Type.systemBars()" in java
      and "WindowInsets.Type.ime()" in java
      and "displayCutout()" in java)

manifest = (ROOT / "android/app/AndroidManifest.xml").read_text()
check("manifest cutout shortEdges",
      'windowLayoutInDisplayCutoutMode="shortEdges"' in manifest)

mui = (ROOT / "std/mobile_ui.yev").read_text()
check("mui overflow shrink implemented",
      "fn mui_shrink_overflow" in mui
      and mui.count("mui_shrink_overflow(app, &children") == 2)
check("mui cross-axis containment",
      "Cross-axis containment" in mui)
check("mui density clamp widened",
      "mui_clamp(density, 250, 8000)" in mui)
check("mui fit/wrap text",
      "fn mui_fit_text" in mui and "fn mui_wrap_lines" in mui)
check("mui safe rect bottom cap",
      "max_bottom" in mui)

app = (ROOT / "android/app/yev_tasks.yev").read_text()
check("app scroll flex", "mui_set_flex(&mut ui, scroll, 1)" in app)
check("app frame density min-axis",
      "mui_min(by_w, by_h)" in app)
check("app safe_b IME clamp",
      "mui_clamp(safe_b, 0, 800)" in app)

# Behavioural YEV probe when a compiler is available.
yevc = None
for cand in (os.environ.get("YEVC"),
             ROOT / "target/release/yevc",
             ROOT / "target/debug/yevc"):
    if cand and pathlib.Path(cand).exists():
        yevc = pathlib.Path(cand)
        break
if yevc:
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "probe38.yev"
        src.write_text(
            'import "%s";\n' % (ROOT / "std/mobile_ui.yev")
            + """
fn main() -> Int {
    var fails = 0;
    // 360x800dp, safe 24/16, RTL: keyboard row of 8.
    var app = mui_app_new(360, 800);
    mui_set_safe_insets(&mut app, 0, 24, 0, 16);
    mui_set_rtl(&mut app, true);
    let root = mui_root(&app);
    var i = 0;
    while i < 9 {
        let _b = mui_button(&mut app, root, &"زر");
        i = i + 1;
    }
    let krow = mui_row(&mut app, root);
    var keys: List<Int> = [];
    i = 0;
    while i < 8 {
        keys.push(mui_button(&mut app, krow, &"ا"));
        i = i + 1;
    }
    mui_layout(&mut app);
    i = 0;
    while i < 8 {
        if mui_get_x(&app, keys[i]) < 0
            || mui_get_x(&app, keys[i])
                + mui_get_w(&app, keys[i]) > 360
            || mui_get_y(&app, keys[i]) < 24
            || mui_get_y(&app, keys[i])
                + mui_get_h(&app, keys[i]) > 784 {
            fails = fails + 1;
        }
        i = i + 1;
    }
    let fitted = mui_fit_text(
        &app, &"مهمة طويلة جدا لا تتسع في السطر", MUI_TEXT_BODY, 80);
    if mui_text_width(&app, &fitted, MUI_TEXT_BODY) > 80 {
        fails = fails + 1;
    }
    let lines = mui_wrap_lines(
        &app, &"كلمات كثيرة تحتاج إلى التفاف على أسطر",
        MUI_TEXT_BODY, 100);
    if lines.len() < 2 {
        fails = fails + 1;
    }
    if fails == 0 {
        println("CLOSURE38A PROBE PASSED");
        return 0;
    }
    println("CLOSURE38A PROBE FAILED");
    return 1;
}
""")
        exe = pathlib.Path(td) / "probe38"
        cmd = [str(yevc), "build", str(src), "-o", str(exe)]
        if "release" in str(yevc):
            cmd.append("--opt")
        build = subprocess.run(cmd, capture_output=True, text=True)
        check("yev probe builds", build.returncode == 0)
        if build.returncode == 0:
            run = subprocess.run([str(exe)], capture_output=True,
                                 text=True)
            check("yev probe passes",
                  run.returncode == 0
                  and "CLOSURE38A PROBE PASSED" in run.stdout)
else:
    print("skip - yevc not built")

print(f"closure38-a checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
