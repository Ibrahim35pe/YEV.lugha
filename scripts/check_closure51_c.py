#!/usr/bin/env python3
"""Closure51-c: engines graphics/text/UI quality, continuing
batch50-c. Every fix was measured before/after (host, yevc
release; no phone proof claimed):

GFX (std/gfx.yev)
1. Bidi script classes: only Latin/Greek/Cyrillic/Armenian were
   strong L and only Hebrew strong R, so Georgian/Hindi/Thai/
   Ethiopic/Khmer/Mongolian/Hangul-jamo/CJK-ext words were
   neutrals -- inside Arabic text they resolved RTL and drew
   reversed ("مرحبا აბგ عالم" flipped the Georgian word), and a
   Syriac/Thaana/NKo word inside Latin text drew in logical
   (backwards) order. Arabic Extended-B is now AL too.
2. Combining marks: Hebrew points were strong R, Indic/Thai
   vowel signs neutrals. gfx_is_combining_mark (major Mn/Me
   blocks) is now NSM class, zero advance, cluster-bound; a
   mark with no glyph is skipped instead of drawing a spacing
   '?' over its base. Clusters also keep CRLF and Hangul jamo
   syllables whole.
3. Tab stops: a fixed 4-space tab misaligned every column
   ("a\\tb" vs "aa\\tb" second columns at different x). Tabs now
   advance to the next 4-space stop in measure and draw.
4. Frame timing: gfx_should_render truncated 1000/60 to 16ms
   (rendered at 62.5fps on a 60Hz vsync; 144Hz read 6ms for
   6.94). Exact scaled comparison; fps rounds.

MUI (std/mobile_ui.yev)
5. Flex/grid distribution: remainder-to-the-last gave leftover
   2 over three equal growers as 0/0/2 and 101 over three 1fr
   tracks as 33/33/35. Largest-remainder now: 1/1/0, 34/34/33.
6. Fling: per-frame truncation + no tail landed a 1000dp/s
   fling at 169dp instead of the geometric 208dp (~19% short).
   Milli-dp accumulation at true 60fps plus analytic tail.
7. Pinch: the atan series diverged past 45 degrees (45deg read
   38.2, 80deg read -3326677 milli-degrees); exact CORDIC
   atan2 now, milli-pixel distances for scale (3px->2.83px
   read 666, now 943).
8. Editor: backspace/delete/move stepped one codepoint --
   deleting a flag left a lone regional indicator, Arabic
   vowel marks stripped one at a time, cursor sat inside
   clusters; word-left/right only knew the space ("hello,world"
   jumped to 0). Cluster steps + punctuation boundaries now.

UI (std/ui.yev)
9. Ancestor state: hiding/disabling a panel left children
   drawn (1440 differing px), hit-testable and focusable.
   ui_effectively_visible/enabled walk parents (cycle-safe).
10. Slider value and widget centring truncated (0.5% tap read
    0; odd leftover always lost the pixel); both round now.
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


gfx = (ROOT / "std" / "gfx.yev").read_text()
mui = (ROOT / "std" / "mobile_ui.yev").read_text()
ui = (ROOT / "std" / "ui.yev").read_text()
for name in ("gfx_is_combining_mark", "gfx_tab_advance_milli"):
    check(f"new gfx API {name}", name in gfx)
for name in ("mui_distribute", "mui_editor_cluster_start",
             "mui_editor_is_word_cp"):
    check(f"new mui API {name}", name in mui)
for name in ("ui_effectively_visible", "ui_effectively_enabled"):
    check(f"new ui API {name}", name in ui)
for sig in ("fn gfx_bidi_class(cp: Int) -> Int",
            "fn gfx_text_cluster_end(cps: &List<Int>, start: Int) -> Int",
            "fn gfx_should_render(stats: &GfxFrameStats, now_ms: Int,",
            "fn mui_flex_resolve(bases: &List<Int>, grows: &List<Int>,",
            "fn mui_grid_tracks(tracks: &List<Int>, available: Int,",
            "fn mui_fling_distance(velocity_dp_s: Int, friction_mille: Int) -> Int",
            "fn mui_pinch_recognize(x0: Int, y0: Int, x1: Int, y1: Int,",
            "fn mui_editor_backspace(ed: &mut MuiTextEditor) -> Unit",
            "fn ui_hit_test(app: &UiApp, x: Int, y: Int) -> Int"):
    check(f"old signature kept: {sig[:44]}", sig in gfx + mui + ui)

PROBE = r'''
import "MUI_PATH";
import "UI_PATH";
fn kv(k: &String, v: Int) -> Unit { println(k + "=" + gfx_int_to_string(v)); }
fn ks(k: &String, v: &String) -> Unit { println(k + "=" + v); }
fn main() -> Int {
    kv(&"bidi_georgian", gfx_bidi_class(4304));
    kv(&"bidi_devanagari", gfx_bidi_class(2325));
    kv(&"bidi_thai", gfx_bidi_class(3585));
    kv(&"bidi_syriac", gfx_bidi_class(1808));
    kv(&"bidi_thaana", gfx_bidi_class(1920));
    kv(&"bidi_nko", gfx_bidi_class(1984));
    kv(&"bidi_hebrew_point", gfx_bidi_class(1456));
    kv(&"bidi_malayalam", gfx_bidi_class(3333));
    kv(&"bidi_cjk_ext", gfx_bidi_class(131072));
    ks(&"vis_geo", &gfx_bidi_visual_text(&"مرحبا აბგ عالم"));
    ks(&"vis_hindi", &gfx_bidi_visual_text(&"مرحبا नमस्ते عالم"));
    ks(&"vis_syriac", &gfx_bidi_visual_text(&"abc ܫܠܡܐ def"));
    let crlf = gfx_utf8_decode(&"a\r\nb");
    kv(&"cluster_crlf", gfx_text_cluster_end(&crlf, 1));
    let jamo: List<Int> = [4352, 4449, 4520, 97];
    kv(&"cluster_jamo", gfx_text_cluster_end(&jamo, 0));
    let heb = gfx_utf8_decode(&"שָׁלוֹם");
    kv(&"cluster_hebrew", gfx_text_cluster_end(&heb, 0));
    kv(&"measure_pointed", gfx_measure_text_milli(&"שָׁלוֹם", 2000));
    kv(&"measure_plain", gfx_measure_text_milli(&"שלום", 2000));
    kv(&"tab_a_b", gfx_measure_text_milli(&"a\tb", 1000));
    kv(&"tab_aa_b", gfx_measure_text_milli(&"aa\tb", 1000));
    kv(&"tab_aaaaa_b", gfx_measure_text_milli(&"aaaaa\tb", 1000));
    var st = gfx_frame_stats_new(); st.last_begin_ms = 0;
    kv(&"render16_60", if gfx_should_render(&st, 16, 60, true) {1} else {0});
    kv(&"render17_60", if gfx_should_render(&st, 17, 60, true) {1} else {0});
    kv(&"render6_144", if gfx_should_render(&st, 6, 144, true) {1} else {0});
    kv(&"render7_144", if gfx_should_render(&st, 7, 144, true) {1} else {0});
    let f = mui_flex_resolve(&[0,0,0], &[1,1,1], &[1,1,1], 2, 0);
    kv(&"flex2_0", f[0]); kv(&"flex2_1", f[1]); kv(&"flex2_2", f[2]);
    let g = mui_grid_tracks(&[0-1,0-1,0-1], 101, 0);
    kv(&"grid101_0", g[0]); kv(&"grid101_1", g[1]); kv(&"grid101_2", g[2]);
    let f2 = mui_flex_resolve(&[100,100,100], &[0,0,0], &[1,1,1], 298, 0);
    kv(&"flexshrink_0", f2[0]); kv(&"flexshrink_2", f2[2]);
    kv(&"fling1000", mui_fling_distance(1000, 920));
    kv(&"fling2000", mui_fling_distance(2000, 920));
    kv(&"fling_neg", mui_fling_distance(0-1000, 920));
    let p = mui_pinch_recognize(0,0,100,0, 0,0,17,98);
    kv(&"pinch_rot80", p.rotation_milli_deg);
    let p2 = mui_pinch_recognize(0,0,100,0, 0,0,71,71);
    kv(&"pinch_rot45", p2.rotation_milli_deg);
    let p3 = mui_pinch_recognize(0,0,3,0, 0,0,2,2);
    kv(&"pinch_small_scale", p3.scale_mille);
    var ed = mui_editor_new(&"a🇪🇬");
    mui_editor_backspace(&mut ed); ks(&"ed_flag", &ed.text);
    var ed2 = mui_editor_new(&"بَّ");
    mui_editor_backspace(&mut ed2);
    kv(&"ed_cluster_len", gfx_utf8_decode(&ed2.text).len());
    var ed3 = mui_editor_new(&"hello,world");
    ed3.cursor = 11; ed3.anchor = 11;
    kv(&"ed_word_left_comma", mui_editor_word_left(&ed3));
    var ed4 = mui_editor_new(&"a🇪🇬b");
    ed4.cursor = 3; ed4.anchor = 3;
    mui_editor_move(&mut ed4, 0-1, false);
    kv(&"ed_move_left_cluster", ed4.cursor);
    var app = ui_app_new(200, 100);
    let panel = ui_add_panel(&mut app, 0, 0, 100, 50);
    let btn = ui_add_button(&mut app, 10, 10, 60, 24, &"Go");
    ui_set_parent(&mut app, btn, panel);
    ui_set_visible(&mut app, panel, false);
    kv(&"hit_hidden_panel_btn", ui_hit_test(&app, 20, 20));
    var ca = gfx_canvas_new(200, 100, GFX_WHITE);
    ui_render(&app, &mut ca);
    var empty = ui_app_new(200, 100);
    var cb = gfx_canvas_new(200, 100, GFX_WHITE);
    ui_render(&empty, &mut cb);
    var diff = 0; var i = 0;
    while i < ca.pixels.len() {
        if ca.pixels[i] != cb.pixels[i] { diff = diff + 1; }
        i = i + 1;
    }
    kv(&"hidden_render_diff", diff);
    var app2 = ui_app_new(1200, 100);
    let s = ui_add_slider(&mut app2, 0, 0, 1001, 20, 0);
    ui_slider_set_from_x(&mut app2, s, 5);
    kv(&"slider_inset", ui_get_value(&app2, s));
    ui_slider_set_from_x(&mut app2, s, 12);
    kv(&"slider_half", ui_get_value(&app2, s));
    ui_slider_set_from_x(&mut app2, s, 22);
    kv(&"slider_1p5", ui_get_value(&app2, s));
    var app3 = ui_app_new(200, 100);
    let b3 = ui_add_button(&mut app3, 0, 0, 10, 10, &"x");
    ui_center_widget(&mut app3, b3, 0, 0, 101, 101);
    kv(&"center_x", ui_get_x(&app3, b3));
    println("PROBE51C DONE");
    return 0;
}
'''

EXPECT = {
    "bidi_georgian": 0, "bidi_devanagari": 0, "bidi_thai": 0,
    # Syriac/Thaana are AL (2), not R (1) -- corrected in
    # closure65-c; this expectation pinned the wrong class.
    "bidi_syriac": 2, "bidi_thaana": 2, "bidi_nko": 1,
    "bidi_hebrew_point": 5, "bidi_malayalam": 0, "bidi_cjk_ext": 0,
    "cluster_crlf": 3, "cluster_jamo": 3, "cluster_hebrew": 3,
    "measure_pointed": 42, "measure_plain": 42,
    "tab_a_b": 16, "tab_aa_b": 27, "tab_aaaaa_b": 37,
    "render16_60": 0, "render17_60": 1,
    "render6_144": 0, "render7_144": 1,
    "flex2_0": 1, "flex2_1": 1, "flex2_2": 0,
    "grid101_0": 34, "grid101_1": 34, "grid101_2": 33,
    "flexshrink_0": 99, "flexshrink_2": 100,
    "fling1000": 208, "fling2000": 417, "fling_neg": -208,
    # 80159 is the true atan2(98, 17) = 80158.87
    # milli-deg (closure63-c); 80160 pinned the old
    # truncated-table CORDIC error.
    "pinch_rot80": 80159, "pinch_rot45": 45000,
    "pinch_small_scale": 943,
    "ed_cluster_len": 0, "ed_word_left_comma": 6,
    "ed_move_left_cluster": 1,
    "hit_hidden_panel_btn": -1, "hidden_render_diff": 0,
    # closure54-c inset the track by the knob radius (r=7 here,
    # travel=986), so the rounding taps moved +7px: dx=5 is
    # 0.51% -> 1, dx=15 is 1.52% -> 2; a tap inside the inset
    # (x=5) is the minimum. Batch70-d stale-probe fix.
    "slider_inset": 0, "slider_half": 1, "slider_1p5": 2, "center_x": 46,
}
TEXT_EXPECT = {
    "vis_geo": "ملاع აბგ ابحرم",
    "vis_hindi": "ملاع नमस्ते ابحرم",
    "vis_syriac": "abc ܐܡܠܫ def",
    "ed_flag": "a",
}


def find_yevc():
    env = os.environ.get("YEVC")
    cands = [env] if env else []
    cands += [ROOT / "target" / "release" / "yevc",
              ROOT / "target" / "debug" / "yevc"]
    for cand in cands:
        if cand and pathlib.Path(cand).exists():
            return str(cand)
    return None


yevc = find_yevc()
if yevc:
    with tempfile.TemporaryDirectory() as td:
        probe = pathlib.Path(td) / "probe51c.yev"
        probe.write_text(PROBE.replace(
            "MUI_PATH", str(ROOT / "std" / "mobile_ui.yev")).replace(
            "UI_PATH", str(ROOT / "std" / "ui.yev")))
        exe = pathlib.Path(td) / "probe51c"
        r = subprocess.run([yevc, "build", str(probe), "-o",
                            str(exe)], capture_output=True,
                           text=True)
        check("probe builds", r.returncode == 0)
        if r.returncode != 0:
            print(r.stdout, r.stderr)
        if r.returncode == 0:
            out = subprocess.run([str(exe)], capture_output=True,
                                 text=True).stdout
            got = {}
            text_got = {}
            for line in out.splitlines():
                if "=" in line:
                    k, v = line.rsplit("=", 1)
                    text_got[k.strip()] = v
                    try:
                        got.setdefault(k.strip(), []).append(int(v))
                    except ValueError:
                        pass
            check("probe done", "PROBE51C DONE" in out)
            for k, want in EXPECT.items():
                check(f"{k} == {want}",
                      got.get(k, [None])[0] == want)
            for k, want in TEXT_EXPECT.items():
                check(f"{k} == {want!r}",
                      text_got.get(k) == want)
else:
    check("yevc built (probe must not skip)", False)

print(f"closure51-c checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
