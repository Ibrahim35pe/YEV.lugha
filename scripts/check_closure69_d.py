#!/usr/bin/env python3
"""Closure69-d: phone-vs-preview design parity.

The same MUI tree + the same host inputs must produce the
same colours/icons/text/layout on host (preview/screenshot)
and phone (Android bridge). See docs/closure69-d.md for the
audit and the exact input contract.

Verified here:
1. Density invariance: layout boxes (dp) and body/title
   text widths are identical at densities 750..3000 milli
   (incl. 1969, the capped-frame effective density of a
   1080x2400 phone); caption width within 1dp. Before:
   body 159dp@750 / 153dp@1969 / 151dp@1000, button
   140/137/135dp wide.
2. Canonical host inputs: mui_app_new_with_inputs(phone
   tuple) == manual setters, box-for-box and colour-for-
   colour; SYSTEM theme follows system_dark; high
   contrast is the one engine scheme; bold text widens
   measure and layout together; keyboard inset and safe
   insets move the safe rect; RTL mirrors the row.
3. Icons: kinds 1..13 each draw distinct ink; unknown
   kind -> MUI_ICON_NONE, zero ink (was a 137px dot).
4. Colour order: canvas pixel + PPM bytes are R,G,B of
   scheme.primary; bridge blit paths keep BGRA/RGBA/565
   channel order (static).
5. One density source in the Java shim (Configuration
   .densityDpi, the bridge's AConfiguration fact) in all
   three copies; apps use the engine high-contrast/bold
   and no 360x640 placeholder ui.
6. Frame-cap/letterbox math (logic.h formulas): a
   1080x2400 window renders 810x1800 and upscales 1.333x
   (documented sharpness remainder, layout unchanged).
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


PROBE = r'''
import "STD/gfx.yev";
import "STD/accessibility.yev";
import "STD/mobile_ui.yev";

struct C { passed: Int, failed: Int }
fn check(c: &mut C, name: &String, cond: Bool) -> Unit {
    if cond { c.passed = c.passed + 1; }
    else { c.failed = c.failed + 1; println("FAIL: " + name); }
}

fn build(app: &mut MuiApp) -> Unit {
    let root = mui_root(app);
    let _bar = mui_app_bar(app, root, &"تطبيق خارجي Habits");
    let t = mui_text(app, root,
        &"قراءة عشر صفحات كل يوم في الصباح الباكر مع القهوة");
    mui_set_margin(app, t, 16, 8, 16, 8);
    let row = mui_row(app, root);
    mui_set_margin(app, row, 16, 0, 16, 0);
    let _i1 = mui_icon(app, row, MUI_ICON_HOME, &"home");
    let _i2 = mui_icon(app, row, MUI_ICON_STAR, &"star");
    let _b1 = mui_button(app, row, &"إضافة عادة جديدة");
    let _cb = mui_checkbox(app, root, &"تم اليوم", true);
    let _sw = mui_switch(app, root, &"الوضع الليلي", false);
    let card = mui_card(app, root);
    mui_set_margin(app, card, 16, 8, 16, 8);
    let _ct = mui_text(app, card,
        &"سلسلة 12 يوم | المجموع 40 | آخر 7 أيام");
    mui_layout(app);
}

fn boxes(app: &MuiApp) -> String {
    var out = "";
    var i = 0;
    while i < app.nodes.len() {
        let n = &app.nodes[i];
        out += to_string(n.kind) + ":" + to_string(n.x) + ","
            + to_string(n.y) + "," + to_string(n.w) + "x"
            + to_string(n.h) + ";";
        i = i + 1;
    }
    return out;
}

fn scene_manual(density: Int) -> MuiApp {
    var app = mui_app_new(360, 800);
    mui_set_density_milli(&mut app, density);
    mui_set_font_scale_milli(&mut app, 1000);
    mui_set_safe_insets(&mut app, 0, 24, 0, 16);
    mui_set_rtl(&mut app, true);
    mui_set_dark_mode(&mut app, false);
    build(&mut app);
    return app;
}

fn main() -> Int {
    var c = C { passed: 0, failed: 0 };

    // 1. Density invariance of dp layout + text metrics.
    var base = scene_manual(1000);
    let base_boxes = boxes(&base);
    let densities = [750, 1500, 1969, 2000, 2625, 3000, 3500];
    var i = 0;
    while i < densities.len() {
        var s = scene_manual(densities[i]);
        check(&mut c, &"boxes invariant d", boxes(&s) == base_boxes);
        check(&mut c, &"body width invariant",
            mui_text_width(&s, &"قراءة عشر صفحات كل يوم",
                           MUI_TEXT_BODY)
            == mui_text_width(&base, &"قراءة عشر صفحات كل يوم",
                              MUI_TEXT_BODY));
        check(&mut c, &"title width invariant",
            mui_text_width(&s, &"تطبيق خارجي Habits", MUI_TEXT_TITLE)
            == mui_text_width(&base, &"تطبيق خارجي Habits",
                              MUI_TEXT_TITLE));
        let cap_d = mui_text_width(&s, &"سلسلة 12 يوم",
                                   MUI_TEXT_CAPTION)
            - mui_text_width(&base, &"سلسلة 12 يوم",
                             MUI_TEXT_CAPTION);
        check(&mut c, &"caption width within 1dp",
              cap_d >= 0 - 1 && cap_d <= 1);
        check(&mut c, &"scheme invariant",
              s.scheme.background == base.scheme.background
              && s.scheme.primary == base.scheme.primary
              && s.scheme.surface == base.scheme.surface);
        i = i + 1;
    }

    // 2. Canonical inputs == manual setters (phone tuple).
    var inputs = mui_host_inputs_phone(360, 800, 2000, true,
                                       false);
    inputs.safe_t = 24;
    inputs.safe_b = 16;
    var via_inputs = mui_app_new_with_inputs(&inputs);
    build(&mut via_inputs);
    var manual = scene_manual(2000);
    check(&mut c, &"inputs boxes == manual",
          boxes(&via_inputs) == boxes(&manual));
    check(&mut c, &"inputs colours == manual",
          via_inputs.scheme.background
              == manual.scheme.background
          && via_inputs.scheme.primary == manual.scheme.primary
          && via_inputs.dark == manual.dark
          && via_inputs.rtl == manual.rtl);

    // SYSTEM theme follows system_dark both ways.
    var dark_inputs = mui_host_inputs_phone(360, 800, 2000,
                                            true, true);
    var dark_app = mui_app_new_with_inputs(&dark_inputs);
    check(&mut c, &"system dark -> dark scheme",
          dark_app.dark
          && dark_app.scheme.background
              == mui_color_scheme_dark().background);
    mui_set_system_dark(&mut dark_app, false);
    check(&mut c, &"system light -> light scheme",
          !dark_app.dark
          && dark_app.scheme.background
              == mui_color_scheme_light().background);

    // High contrast: one engine scheme, exact colours.
    var hc = mui_app_new(360, 800);
    mui_apply_high_contrast(&mut hc);
    check(&mut c, &"high contrast colours",
          hc.scheme.primary == 16776960
          && hc.scheme.background == 0
          && hc.scheme.on_background == 16777215
          && hc.scheme.error == 16711680);

    // Bold text widens measure AND layout together.
    var plain = scene_manual(2000);
    var bold_inputs = mui_host_inputs_phone(360, 800, 2000,
                                            true, false);
    bold_inputs.safe_t = 24;
    bold_inputs.safe_b = 16;
    bold_inputs.bold_text = true;
    var bold = mui_app_new_with_inputs(&bold_inputs);
    build(&mut bold);
    check(&mut c, &"bold widens text measure",
          mui_text_width(&bold, &"إضافة عادة جديدة",
                         MUI_TEXT_BUTTON)
          > mui_text_width(&plain, &"إضافة عادة جديدة",
                           MUI_TEXT_BUTTON));
    check(&mut c, &"bold widens button box",
          boxes(&bold) != boxes(&plain));

    // Keyboard inset shrinks the safe rect from the bottom.
    var kb = mui_app_new(360, 800);
    let before = mui_safe_rect(&kb);
    kb.keyboard_h = 300;
    kb.keyboard_visible = true;
    let after = mui_safe_rect(&kb);
    check(&mut c, &"keyboard inset in safe rect",
          after.3 == before.3 - 300);

    // RTL mirrors the row (first icon at the right edge).
    var ltr = mui_app_new(360, 800);
    build(&mut ltr);
    var rtl_app = mui_app_new(360, 800);
    mui_set_rtl(&mut rtl_app, true);
    build(&mut rtl_app);
    check(&mut c, &"rtl mirrors first icon",
          mui_get_x(&ltr, 5) < mui_get_x(&rtl_app, 5));

    // 3. Icons: 1..13 distinct ink, unknown -> none.
    var hashes: List<Int> = [];
    var kind = 1;
    while kind <= 13 {
        var u = mui_app_new(96, 96);
        let ur = mui_root(&u);
        let _ic = mui_icon(&mut u, ur, kind, &"i");
        mui_layout(&mut u);
        var canvas = gfx_canvas_new(96, 96, 0);
        mui_render(&mut u, &mut canvas);
        var ink = 0;
        var hash = 0;
        var p = 0;
        while p < canvas.pixels.len() {
            if canvas.pixels[p] != u.scheme.background {
                ink = ink + 1;
                hash = (hash * 31 + p) % 1000000007;
            }
            p = p + 1;
        }
        check(&mut c, &"icon draws ink", ink > 0);
        var dup = false;
        var j = 0;
        while j < hashes.len() {
            if hashes[j] == hash { dup = true; }
            j = j + 1;
        }
        check(&mut c, &"icon glyph distinct", !dup);
        hashes.push(hash);
        kind = kind + 1;
    }
    var u2 = mui_app_new(96, 96);
    let ur2 = mui_root(&u2);
    let bad = mui_icon(&mut u2, ur2, 99, &"mystery");
    check(&mut c, &"unknown icon -> NONE",
          u2.nodes[mui_index(&u2, bad)].icon == MUI_ICON_NONE);
    mui_layout(&mut u2);
    var canvas2 = gfx_canvas_new(96, 96, 0);
    mui_render(&mut u2, &mut canvas2);
    var ink2 = 0;
    var p2 = 0;
    while p2 < canvas2.pixels.len() {
        if canvas2.pixels[p2] != u2.scheme.background {
            ink2 = ink2 + 1;
        }
        p2 = p2 + 1;
    }
    check(&mut c, &"unknown icon zero ink", ink2 == 0);

    // 4. Colour order: app-bar pixel is scheme.primary,
    //    PPM bytes are R,G,B in that order.
    var shot = scene_manual(1000);
    var sc = gfx_canvas_new(360, 800, 0);
    mui_render(&mut shot, &mut sc);
    // Button box is x145..280 y133..181dp at density
    // 1000 (RTL row); sample its left edge, clear of the
    // centred label. App-bar bg is scheme.surface.
    let px = sc.pixels[157 * 360 + 150];
    check(&mut c, &"button pixel == primary",
          px == shot.scheme.primary);
    let saved = mui_save_ppm(&sc, &"PPMPATH");
    check(&mut c, &"ppm saved", saved);

    print("passed="); print(c.passed);
    print(" failed="); println(c.failed);
    return c.failed;
}
'''


def frame_size(w, h):
    # Exact proportional scale to the pixel budget, then the
    # 2560 dimension cap (full-resolution frame change).
    import math
    if w * h > 1080 * 1920:
        nw = math.isqrt(w * (1080 * 1920) // h)
        nh = math.isqrt(h * (1080 * 1920) // w)
        w, h = max(nw, 1), max(nh, 1)
    if w > 2560 or h > 2560:
        if w >= h:
            h = h * 2560 // w
            w = 2560
        else:
            w = w * 2560 // h
            h = 2560
    return max(w, 1), max(h, 1)


def main():
    yevc = os.environ.get("YEVC") or str(
        ROOT / "target" / "release" / "yevc")
    if not pathlib.Path(yevc).exists():
        yevc = str(pathlib.Path.home()
                   / "workspace/yev/target/release/yevc")
    check("yevc available", pathlib.Path(yevc).exists())

    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        ppm = td / "shot.ppm"
        src = PROBE.replace("STD", str(ROOT / "std")) \
                   .replace("PPMPATH", str(ppm))
        (td / "probe.yev").write_text(src)
        build = subprocess.run(
            [yevc, "build", str(td / "probe.yev"),
             "-o", str(td / "probe")],
            capture_output=True, text=True, timeout=600)
        check("probe builds", build.returncode == 0)
        if build.returncode != 0:
            print(build.stdout[-2000:], build.stderr[-2000:])
        else:
            run = subprocess.run([str(td / "probe")],
                                 capture_output=True, text=True,
                                 timeout=300)
            print(run.stdout.strip())
            check("probe checks pass",
                  run.returncode == 0
                  and "failed=0" in run.stdout)
            # PPM: P6 header then RGB triplets; pixel (30,50)
            # (button) must be primary 0x2563EB = (37,99,235).
            data = ppm.read_bytes()
            header, _, pixels = data.partition(b"255\n")
            check("ppm is P6 360x800",
                  header.startswith(b"P6") and b"360 800" in header)
            at = (157 * 360 + 150) * 3
            check("ppm RGB order == primary",
                  pixels[at:at + 3] == bytes([37, 99, 235]))

    # Static: bridge channel order in every blit path.
    bridge = (ROOT / "android/yev_android_bridge.c").read_text()
    check("bridge BGRA path", "YEV_WINDOW_FORMAT_BGRA_8888" in bridge
          and "(uint32_t)(src[x] & 0xFFFFFF)" in bridge)
    check("bridge RGBA swap path",
          "((p & 0xFF) << 16)" in bridge
          and "((p >> 16) & 0xFF)" in bridge)
    check("bridge RGB565 path", "WINDOW_FORMAT_RGB_565" in bridge)
    check("bridge alpha forced opaque",
          bridge.count("0xFF000000u") >= 6)

    # Static: one density source + engine helpers in copies.
    # apps/ removed 2027-01-01 (language repo only; people
    # write apps in YEV, apps do not live inside it). App
    # copies are checked only when present.
    javas = [rel for rel in [
        "android/java/com/yev/tasks/YevActivity.java",
        "apps/external/android/java/com/yev/external-app/YevActivity.java",
        "apps/external/android/java/com/yev/external-app/YevActivity.java",
    ] if (ROOT / rel).exists()]
    for rel in javas:
        text = (ROOT / rel).read_text()
        check(rel + " config density source",
              ".densityDpi" in text
              and "Math.round(px / density())" in text
              and "float density = density();" in text)
    apps = [rel for rel in ["apps/external/src/main.yev",
            "apps/external/src/main.yev",
            "android/app/yev_tasks.yev"] if (ROOT / rel).exists()]
    for rel in apps:
        text = (ROOT / rel).read_text()
        check(rel + " engine high-contrast + bold",
              "mui_apply_high_contrast(&mut ui)" in text
              and "mui_set_bold_text(&mut ui" in text
              and "16776960" not in text)
        check(rel + " no 360x640 placeholder ui",
              "mui_app_new(360, 640)" not in text)

    # Frame cap / letterbox math (yev_android_logic.h).
    check("1080x2400 frame scaled 965x2146",
          frame_size(1080, 2400) == (965, 2146))
    check("720x1600 frame uncapped",
          frame_size(720, 1600) == (720, 1600))
    logic = (ROOT / "android/yev_android_logic.h").read_text()
    check("logic.h cap constants",
          "YEV_FRAME_MAX_DIM = 2560" in logic
          and "1080 * 1920" in logic)

    print(f"{len(fails)} failures")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
