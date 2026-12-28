#!/usr/bin/env python3
"""Closure48-c: UI polish in the std/mobile_ui.yev template.

Palette/contrast (light outline 2.56:1 -> 3.78:1, lifted dark
surface, widened mui_theme_contrast_ok), rounded corners from
the design tokens, soft elevation shadows, button states
(pressed direction theme-aware, focus ring, readable disabled
container/label), pill switch/slider/progress/tab indicator,
and spacing defaults sourced from the tokens. Every app built
on the template benefits; no app code changes.

Builds a probe program against the worktree std and the
existing mobile_ui test suite, runs both sequentially.
"""
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TMP = ROOT / "target" / "check-tmp"
TMP.mkdir(parents=True, exist_ok=True)

PROBE = r'''
import "../../std/gfx.yev";
import "../../std/accessibility.yev";
import "../../std/mobile_ui.yev";

struct C { passed: Int, failed: Int }
fn check(c: &mut C, name: &String, cond: Bool) -> Unit {
    if cond {
        c.passed = c.passed + 1;
        print("ok - ");
        println(name);
    } else {
        c.failed = c.failed + 1;
        print("FAIL - ");
        println(name);
    }
}
fn chan_sum(col: Int) -> Int {
    return gfx_red_of(col) + gfx_green_of(col)
        + gfx_blue_of(col);
}

fn main() -> Int {
    var c = C { passed: 0, failed: 0 };

    // --- palette / contrast ---
    var app = mui_app_new(360, 640);
    check(&mut c, &"light contrast audit", mui_theme_contrast_ok(&app));
    check(&mut c, &"light outline lifted",
          app.scheme.outline == gfx_rgb(115, 133, 155));
    check(&mut c, &"light outline >= 3:1 on surface",
          a11y_contrast_milli(app.scheme.outline,
                              app.scheme.surface) >= 3000);
    check(&mut c, &"light primary unchanged (pinned)",
          app.scheme.primary == gfx_rgb(37, 99, 235));
    mui_set_dark_mode(&mut app, true);
    check(&mut c, &"dark contrast audit", mui_theme_contrast_ok(&app));
    check(&mut c, &"dark background unchanged (pinned)",
          app.scheme.background == gfx_rgb(2, 6, 23));
    check(&mut c, &"dark surface lifted",
          app.scheme.surface == gfx_rgb(24, 36, 60));
    check(&mut c, &"dark variant text AA on variant",
          a11y_contrast_milli(app.scheme.on_surface_variant,
                              app.scheme.surface_variant) >= 4500);
    check(&mut c, &"dark chart green lifted",
          mui_chart_color(&app, 1) == gfx_rgb(74, 222, 128));
    mui_set_dark_mode(&mut app, false);
    check(&mut c, &"light chart green unchanged",
          mui_chart_color(&app, 1) == gfx_rgb(22, 163, 74));

    // --- states: pressed direction, disabled contrast ---
    let light_pressed = mui_pressed_color(&app, app.scheme.primary);
    check(&mut c, &"light pressed darkens",
          chan_sum(light_pressed) < chan_sum(app.scheme.primary));
    mui_set_dark_mode(&mut app, true);
    let dark_pressed = mui_pressed_color(&app, app.scheme.primary);
    check(&mut c, &"dark pressed lightens",
          chan_sum(dark_pressed) > chan_sum(app.scheme.primary));
    check(&mut c, &"dark disabled label readable",
          a11y_contrast_milli(mui_disabled_label(&app),
                              mui_disabled_container(&app)) >= 3000);
    mui_set_dark_mode(&mut app, false);
    check(&mut c, &"light disabled label readable",
          a11y_contrast_milli(mui_disabled_label(&app),
                              mui_disabled_container(&app)) >= 3000);

    // --- radius / elevation defaults ---
    check(&mut c, &"button radius token",
          mui_default_radius_dp(&app, MUI_BUTTON, 48)
              == app.tokens.radius_md);
    check(&mut c, &"search field pill",
          mui_default_radius_dp(&app, MUI_SEARCH_FIELD, 48) == 24);
    check(&mut c, &"badge pill",
          mui_default_radius_dp(&app, MUI_BADGE, 20) == 10);
    check(&mut c, &"dialog elevation high",
          mui_elevation_level(MUI_DIALOG, true, false)
              == MUI_ELEVATION_HIGH);
    check(&mut c, &"pressed button elevation none",
          mui_elevation_level(MUI_BUTTON, true, true)
              == MUI_ELEVATION_NONE);
    check(&mut c, &"disabled button elevation none",
          mui_elevation_level(MUI_BUTTON, false, false)
              == MUI_ELEVATION_NONE);

    // --- spacing sourced from tokens ---
    var app2 = mui_app_new(360, 640);
    app2.tokens.space_md = 20;
    app2.tokens.space_sm = 14;
    let root2 = mui_root(&app2);
    mui_set_padding(&mut app2, root2, 16);
    let card2 = mui_card(&mut app2, root2);
    let text2 = mui_text(&mut app2, card2, &"Inside");
    let col2 = mui_column(&mut app2, root2);
    let t2a = mui_text(&mut app2, col2, &"One");
    let t2b = mui_text(&mut app2, col2, &"Two");
    mui_layout(&mut app2);
    check(&mut c, &"card padding from space_md token",
          mui_get_x(&app2, text2) - mui_get_x(&app2, card2) == 20);
    check(&mut c, &"column gap from space_sm token",
          mui_get_y(&app2, t2b) - mui_get_y(&app2, t2a)
              - mui_get_h(&app2, t2a) == 14);

    // --- rendered button: rounded, shadow, focus, pressed,
    //     disabled ---
    var app3 = mui_app_new(360, 640);
    let root3 = mui_root(&app3);
    mui_set_padding(&mut app3, root3, 16);
    let btn3 = mui_button(&mut app3, root3, &"Save");
    mui_layout(&mut app3);
    let bx = mui_get_x(&app3, btn3);
    let by = mui_get_y(&app3, btn3);
    let bw = mui_get_w(&app3, btn3);
    let bh = mui_get_h(&app3, btn3);
    var cv = gfx_canvas_new(360, 640, GFX_BLACK);
    mui_render(&mut app3, &mut cv);
    check(&mut c, &"button corner rounded (bg shows)",
          cv.get_pixel(bx + 1, by + 1) == app3.scheme.background);
    check(&mut c, &"button fill primary, no grey frame",
          cv.get_pixel(bx + 8, by + 8) == app3.scheme.primary);
    let shadow_px = cv.get_pixel(bx + bw / 2, by + bh + 1);
    check(&mut c, &"button elevation shadow below",
          shadow_px != app3.scheme.background
              && chan_sum(shadow_px)
                  < chan_sum(app3.scheme.background));
    mui_set_focus(&mut app3, btn3);
    var cvf = gfx_canvas_new(360, 640, GFX_BLACK);
    mui_render(&mut app3, &mut cvf);
    check(&mut c, &"focused button ring on_primary",
          cvf.get_pixel(bx + bw / 2, by) == app3.scheme.on_primary);
    mui_touch_down(&mut app3, bx + bw / 2, by + bh / 2);
    var cvp = gfx_canvas_new(360, 640, GFX_BLACK);
    mui_render(&mut app3, &mut cvp);
    check(&mut c, &"pressed button fill shaded",
          cvp.get_pixel(bx + 8, by + 8)
              == mui_pressed_color(&app3, app3.scheme.primary));
    mui_touch_up(&mut app3, bx + bw / 2, by + bh / 2);
    mui_set_enabled(&mut app3, btn3, false);
    var cvd = gfx_canvas_new(360, 640, GFX_BLACK);
    mui_render(&mut app3, &mut cvd);
    check(&mut c, &"disabled button container tint",
          cvd.get_pixel(bx + 8, by + 8)
              == mui_disabled_container(&app3));
    check(&mut c, &"disabled button casts no shadow",
          cvd.get_pixel(bx + bw / 2, by + bh + 1)
              == app3.scheme.background);

    // --- card / field / switch / progress / tab rendering ---
    var app4 = mui_app_new(360, 640);
    let root4 = mui_root(&app4);
    mui_set_padding(&mut app4, root4, 16);
    mui_set_gap(&mut app4, root4, 16);
    let card4 = mui_card(&mut app4, root4);
    let _ct = mui_text(&mut app4, card4, &"Card title");
    mui_set_pref_size(&mut app4, card4, 0, 96);
    let field4 = mui_input(&mut app4, root4, &"Name", &"Your name");
    let switch4 = mui_switch(&mut app4, root4, &"Wi-Fi", true);
    let prog4 = mui_progress(&mut app4, root4, &"Upload", 50);
    mui_set_pref_size(&mut app4, prog4, 0, 12);
    let bar4 = mui_tab_bar(&mut app4, root4);
    let tab4 = mui_tab(&mut app4, bar4, &"Home", MUI_ICON_NONE);
    mui_set_selected(&mut app4, tab4, true);
    mui_layout(&mut app4);
    var cv4 = gfx_canvas_new(360, 640, GFX_BLACK);
    mui_render(&mut app4, &mut cv4);
    let cx4 = mui_get_x(&app4, card4);
    let cy4 = mui_get_y(&app4, card4);
    check(&mut c, &"card corner rounded",
          cv4.get_pixel(cx4 + 1, cy4 + 1) == app4.scheme.background);
    check(&mut c, &"card interior surface",
          cv4.get_pixel(cx4 + 24, cy4 + 60) == app4.scheme.surface);
    check(&mut c, &"card elevation shadow",
          cv4.get_pixel(cx4 + 160, cy4 + mui_get_h(&app4, card4) + 1)
              != app4.scheme.background);
    let fx = mui_get_x(&app4, field4);
    let fy = mui_get_y(&app4, field4);
    check(&mut c, &"field corner rounded",
          cv4.get_pixel(fx + 1, fy + 1) == app4.scheme.background);
    check(&mut c, &"field border outline unfocused",
          cv4.get_pixel(fx + 160, fy) == app4.scheme.outline);
    let sx = mui_get_x(&app4, switch4);
    let sy = mui_get_y(&app4, switch4);
    let sh = mui_get_h(&app4, switch4);
    let tw4 = mui_get_w(&app4, tab4);
    let px4 = mui_get_x(&app4, prog4);
    let py4 = mui_get_y(&app4, prog4);
    let tx4 = mui_get_x(&app4, tab4);
    let ty4 = mui_get_y(&app4, tab4);
    mui_set_focus(&mut app4, field4);
    var cv4f = gfx_canvas_new(360, 640, GFX_BLACK);
    mui_render(&mut app4, &mut cv4f);
    // Focus opens the keyboard inset and re-layouts; read the
    // field position back from the rendered layout.
    let ffx = mui_get_x(&app4, field4);
    let ffy = mui_get_y(&app4, field4);
    check(&mut c, &"field border primary 2dp focused",
          cv4f.get_pixel(ffx + 160, ffy) == app4.scheme.primary
              && cv4f.get_pixel(ffx + 160, ffy + 1)
                  == app4.scheme.primary);
    check(&mut c, &"switch track pill corner",
          cv4.get_pixel(sx + 1, sy + (sh - 32) / 2 + 1)
              == app4.scheme.background);
    check(&mut c, &"switch track primary when on",
          cv4.get_pixel(sx + 8, sy + sh / 2) == app4.scheme.primary);
    // closure49-c: SDF AA corner; (1,1) of an r=4 pill is inside
    // the true circle, so it is pill ink/blend, not background
    // (the old staircase arc wrongly cut it).
    check(&mut c, &"progress pill corner",
          cv4.get_pixel(px4 + 1, py4 + 1) != app4.scheme.background);
    check(&mut c, &"progress fill primary",
          cv4.get_pixel(px4 + 20, py4 + 6) == app4.scheme.primary);
    check(&mut c, &"tab pill inset corner is bar surface",
          cv4.get_pixel(tx4 + 5, ty4 + 5) == app4.scheme.surface);
    check(&mut c, &"tab pill indicator container colour",
          cv4.get_pixel(tx4 + tw4 / 2, ty4 + 6)
              == app4.scheme.primary_container);
    let ppm_light = mui_render_to_ppm(&mut app4,
                            &"target/check-tmp/closure48c-light.ppm");
    check(&mut c, &"light scene ppm", ppm_light);
    mui_set_dark_mode(&mut app4, true);
    var cv4d = gfx_canvas_new(360, 640, GFX_WHITE);
    mui_render(&mut app4, &mut cv4d);
    check(&mut c, &"dark card surface lifted pixel",
          cv4d.get_pixel(cx4 + 24, cy4 + 60) == gfx_rgb(24, 36, 60));
    let ppm_dark = mui_render_to_ppm(&mut app4,
                            &"target/check-tmp/closure48c-dark.ppm");
    check(&mut c, &"dark scene ppm", ppm_dark);

    print("checks passed: ");
    println(c.passed);
    print("checks failed: ");
    println(c.failed);
    if c.failed > 0 {
        return 1;
    }
    println("ALL CHECKS PASSED");
    return 0;
}
'''


def find_yevc():
    env = os.environ.get("YEVC")
    cands = [env] if env else []
    cands += [
        ROOT / "target" / "debug" / "yevc",
        ROOT / "target" / "release" / "yevc",
        ROOT.parent / "yev" / "target" / "release" / "yevc",
        ROOT.parent / "yev" / "target" / "debug" / "yevc",
    ]
    for cand in cands:
        if cand and pathlib.Path(cand).exists():
            return str(cand)
    return None


def run(cmd):
    print("+", " ".join(map(str, cmd)))
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    sys.stdout.write(r.stdout)
    sys.stderr.write(r.stderr)
    return r.returncode


def main():
    yevc = find_yevc()
    if not yevc:
        print("FAIL - no yevc found (set YEVC or cargo build first)")
        return 1
    probe = TMP / "closure48c_probe.yev"
    probe.write_text(PROBE)
    exe = TMP / "closure48c_probe"
    if run([yevc, "build", str(probe), "-o", str(exe)]) != 0:
        return 1
    if run([str(exe)]) != 0:
        return 1
    # Existing suite must stay green (323 checks).
    test_exe = TMP / "mobile_ui_test"
    if run([yevc, "build", "tests/mobile/mobile_ui_test.yev",
            "-o", str(test_exe)]) != 0:
        return 1
    r = subprocess.run([str(test_exe)], cwd=ROOT,
                       capture_output=True, text=True)
    tail = r.stdout.strip().splitlines()[-3:]
    print("\n".join(tail))
    if r.returncode != 0 or "ALL CHECKS PASSED" not in r.stdout:
        print("FAIL - existing mobile_ui_test suite")
        return 1
    print("check_closure48_c: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
