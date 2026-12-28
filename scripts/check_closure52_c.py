#!/usr/bin/env python3
"""Closure52-c: engines graphics/text/UI quality, continuing
batch51-c. Every fix was measured before/after (host, yevc
release; no phone proof claimed):

GFX (std/gfx.yev)
1. UTF-8 decode accepted overlong/surrogate/out-of-range
   sequences: E0 80 80 -> U+0000, ED A0 80 -> surrogate
   U+D800, F4 90 80 80 -> U+110000, F0 80 80 80 -> U+0000.
   Strict second-byte ranges now; invalid bytes are U+FFFD.
2. Path flatten: a quad/cubic with no move had no subpath
   start (starts=0, first point mid-curve) and a line after
   close joined the previous subpath (starts=1). Implicit
   subpath starts at the current point now.
3. Path length rounded per segment: 100 diagonal (1,1) steps
   read 100 instead of 141. Milli-pixel accumulation.
4. Gradient hard stop: red->blue stops both at 500 sampled
   red at exactly 500; the later stop wins now (CSS).

MUI (std/mobile_ui.yev)
5. Reconcile: inserting one node at the front emitted MOVE
   patches for every existing node (4 patches for 1 insert)
   because parent/position were compared as raw indices;
   an update+reparent swallowed the move. Parent-key +
   surviving-order ranks now; update and move both emit.
6. Validator min/max_len counted UTF-8 bytes while insert
   counted codepoints: 5-letter مرحبا (10 bytes) passed
   min_len 6 and failed max_len 6. Codepoints now.
7. Email validation accepted .a@b.c, a.@b.c, a@.b.c, a@b..c.
8. mui_format_date printed year 999 as "999-01-02" (not ISO).
9. mui_fit_text_tail returned the ellipsis even when the
   ellipsis alone overflowed the field (24dp in a 1dp field).
10. Pager snap double-counted a past-halfway drag: offset
    350 on 200dp pages + forward fling skipped to page 3.
11. mui_wheel never used its documented focused-scrollable
    fallback (returned -1 outside any scrollable).

UI (std/ui.yev)
12. ui_wrap_text hard-split at exact codepoint counts,
    stranding Arabic vowel marks at line starts; cluster-
    safe splits now. A trailing newline lost its final
    empty line ("a\\n" -> 1 line, "\\n" -> 1).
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
for name in ("mui_pad4", "mui_desc_parent_same"):
    check(f"new mui API {name}", name in mui)
for sig in ("fn gfx_utf8_decode(s: &String) -> List<Int>",
            "fn gfx_path_flatten(p: &GfxPath) -> (List<Int>, List<Int>)",
            "fn gfx_path_length(p: &GfxPath) -> Int",
            "fn gfx_gradient_sample(g: &GfxGradient, t_mille: Int) -> (Int, Int)",
            "fn mui_reconcile(old: &List<MuiDesc>,",
            "fn mui_validate_field(app: &mut MuiApp, id: Int) -> Bool",
            "fn mui_email_valid(text: &String) -> Bool",
            "fn mui_format_date(year: Int, month: Int, day: Int) -> String",
            "fn mui_fit_text_tail(app: &MuiApp, text: &String, style: Int,",
            "fn mui_pager_snap(offset_dp: Int, page_width_dp: Int,",
            "fn mui_wheel(app: &mut MuiApp, x: Int, y: Int, delta_dp: Int) -> Int",
            "fn ui_wrap_text(text: &String, max_chars: Int) -> List<String>"):
    check(f"old signature kept: {sig[:44]}", sig in gfx + mui + ui)

PROBE = r'''
import "MUI_PATH";
import "UI_PATH";
fn kv(k: &String, v: Int) -> Unit { println(k + "=" + gfx_int_to_string(v)); }
fn ks(k: &String, v: &String) -> Unit { println(k + "=" + v); }
fn bytes4(a: Int, b: Int, c: Int, d: Int) -> String {
    var s = byte_string(a); s += byte_string(b);
    s += byte_string(c); if d >= 0 { s += byte_string(d); }
    return s;
}
fn first_cp(s: &String) -> Int { return gfx_utf8_decode(s)[0]; }
fn cp_count(s: &String) -> Int { return gfx_utf8_decode(s).len(); }
fn main() -> Int {
    kv(&"overlong3_first", first_cp(&bytes4(224,128,128,0-1)));
    kv(&"overlong3_count", cp_count(&bytes4(224,128,128,0-1)));
    kv(&"surrogate_first", first_cp(&bytes4(237,160,128,0-1)));
    kv(&"toobig_first", first_cp(&bytes4(244,144,128,128)));
    kv(&"overlong4_first", first_cp(&bytes4(240,128,128,128)));
    kv(&"valid_0800", first_cp(&bytes4(224,160,128,0-1)));
    kv(&"valid_d7ff", first_cp(&bytes4(237,159,191,0-1)));
    kv(&"valid_10000", first_cp(&bytes4(240,144,128,128)));
    kv(&"valid_max", first_cp(&bytes4(244,143,191,191)));
    var p = gfx_path_new(); gfx_path_move_to(&mut p, 0, 0);
    var i = 1; while i <= 100 { gfx_path_line_to(&mut p, i, i); i = i + 1; }
    kv(&"path_len_diag100", gfx_path_length(&p));
    var p2 = gfx_path_new(); gfx_path_quad_to(&mut p2, 50, 0, 100, 50);
    let f2 = gfx_path_flatten(&p2);
    kv(&"quad_nomove_starts", f2.1.len());
    kv(&"quad_first_x", f2.0[0]); kv(&"quad_first_y", f2.0[1]);
    var p3 = gfx_path_new();
    gfx_path_move_to(&mut p3, 0, 0); gfx_path_line_to(&mut p3, 10, 0);
    gfx_path_line_to(&mut p3, 10, 10); gfx_path_close(&mut p3);
    gfx_path_line_to(&mut p3, 20, 20); gfx_path_line_to(&mut p3, 30, 20);
    let f3 = gfx_path_flatten(&p3);
    kv(&"close_line_starts", f3.1.len());
    kv(&"close_line_len", gfx_path_length(&p3));
    var g = gfx_gradient_linear(0,0,100,0);
    gfx_gradient_add_stop(&mut g, 0, gfx_rgb(255,0,0), 255);
    gfx_gradient_add_stop(&mut g, 500, gfx_rgb(255,0,0), 255);
    gfx_gradient_add_stop(&mut g, 500, gfx_rgb(0,0,255), 255);
    gfx_gradient_add_stop(&mut g, 1000, gfx_rgb(0,0,255), 255);
    kv(&"grad_at500", gfx_gradient_sample(&g, 500).0);
    kv(&"grad_at499", gfx_gradient_sample(&g, 499).0);
    kv(&"grad_at501", gfx_gradient_sample(&g, 501).0);
    var old: List<MuiDesc> = [];
    old.push(mui_desc(&"a", 1, &"A", 0-1));
    old.push(mui_desc(&"b", 1, &"B", 0-1));
    old.push(mui_desc(&"c", 1, &"C", 0-1));
    var newd: List<MuiDesc> = [];
    newd.push(mui_desc(&"x", 1, &"X", 0-1));
    newd.push(mui_desc(&"a", 1, &"A", 0-1));
    newd.push(mui_desc(&"b", 1, &"B", 0-1));
    newd.push(mui_desc(&"c", 1, &"C", 0-1));
    kv(&"recon_insert_front", mui_reconcile(&old, &newd).len());
    var reord: List<MuiDesc> = [];
    reord.push(mui_desc(&"c", 1, &"C", 0-1));
    reord.push(mui_desc(&"a", 1, &"A", 0-1));
    reord.push(mui_desc(&"b", 1, &"B", 0-1));
    let rp = mui_reconcile(&old, &reord);
    var moves = 0; i = 0;
    while i < rp.len() { if rp[i].op == 4 { moves = moves + 1; } i = i + 1; }
    kv(&"recon_reorder_moves", moves);
    var old2: List<MuiDesc> = [];
    old2.push(mui_desc(&"root", 1, &"", 0-1));
    old2.push(mui_desc(&"a", 1, &"A", 0));
    var new2: List<MuiDesc> = [];
    new2.push(mui_desc(&"root", 1, &"", 0-1));
    new2.push(mui_desc(&"other", 1, &"", 0-1));
    new2.push(mui_desc(&"a", 1, &"A2", 1));
    kv(&"recon_upd_move", mui_reconcile(&old2, &new2).len());
    var app = mui_app_new(360, 640);
    let root = mui_root(&app);
    let inp = mui_input(&mut app, root, &"name", &"");
    mui_set_text(&mut app, inp, &"مرحبا");
    mui_set_validator(&mut app, inp, 0, 6, 0);
    kv(&"validate_arabic_min6", if mui_validate_field(&mut app, inp) {1} else {0});
    mui_set_validator(&mut app, inp, 0, 0, 6);
    kv(&"validate_arabic_max6", if mui_validate_field(&mut app, inp) {1} else {0});
    mui_set_validator(&mut app, inp, 0, 5, 5);
    kv(&"validate_arabic_5_5", if mui_validate_field(&mut app, inp) {1} else {0});
    kv(&"email_dotdot", if mui_email_valid(&"a@b..c") {1} else {0});
    kv(&"email_leaddot", if mui_email_valid(&".a@b.c") {1} else {0});
    kv(&"email_local_trail", if mui_email_valid(&"a.@b.c") {1} else {0});
    kv(&"email_domain_lead", if mui_email_valid(&"a@.b.c") {1} else {0});
    kv(&"email_ok", if mui_email_valid(&"first.last@example.com") {1} else {0});
    ks(&"date999", &mui_format_date(999, 1, 2));
    ks(&"date2026", &mui_format_date(2026, 12, 5));
    ks(&"fit_tail_tiny", &mui_fit_text_tail(&app, &"hello world", 2, 1));
    kv(&"pager_350_fling", mui_pager_snap(350, 200, 500, 5));
    kv(&"pager_250_fling", mui_pager_snap(250, 200, 500, 5));
    kv(&"pager_50_back", mui_pager_snap(50, 200, 0-500, 5));
    kv(&"pager_exact_fwd", mui_pager_snap(200, 200, 500, 5));
    kv(&"pager_exact_back", mui_pager_snap(200, 200, 0-500, 5));
    kv(&"pager_slow_350", mui_pager_snap(350, 200, 0, 5));
    var app2 = mui_app_new(360, 640);
    let root2 = mui_root(&app2);
    let scroll = mui_scroll(&mut app2, root2);
    mui_set_pref_size(&mut app2, scroll, 360, 200);
    i = 0;
    while i < 20 { let _r = mui_text(&mut app2, scroll, &"Row"); i = i + 1; }
    mui_layout(&mut app2);
    mui_set_focus(&mut app2, scroll);
    let wt = mui_wheel(&mut app2, 180, 600, 120);
    kv(&"wheel_focused_target", if wt == scroll {1} else {0});
    kv(&"wheel_focused_scroll", mui_get_scroll(&app2, scroll));
    let lines = ui_wrap_text(&"بَّبَّبَّ", 2);
    kv(&"wrap_mark_lines", lines.len());
    kv(&"wrap_mark_first_cps", gfx_utf8_decode(&lines[0]).len());
    kv(&"wrap_trail_nl", ui_wrap_text(&"a\n", 10).len());
    kv(&"wrap_only_nl", ui_wrap_text(&"\n", 10).len());
    kv(&"wrap_plain", ui_wrap_text(&"the quick brown fox jumps", 10).len());
    kv(&"wrap_hard", ui_wrap_text(&"abcdefghijklm nop", 5).len());
    println("PROBE52C DONE");
    return 0;
}
'''

EXPECT = {
    "overlong3_first": 65533, "overlong3_count": 3,
    "surrogate_first": 65533, "toobig_first": 65533,
    "overlong4_first": 65533,
    "valid_0800": 2048, "valid_d7ff": 55295,
    "valid_10000": 65536, "valid_max": 1114111,
    "path_len_diag100": 141,
    "quad_nomove_starts": 1, "quad_first_x": 0, "quad_first_y": 0,
    "close_line_starts": 2,
    # 10 + 10 + close diag 14.14 + 28.28 + 10 = 72.4 -> 72
    "close_line_len": 72,
    "grad_at500": 255, "grad_at499": 16711680, "grad_at501": 255,
    "recon_insert_front": 1, "recon_reorder_moves": 3,
    "recon_upd_move": 3,
    "validate_arabic_min6": 0, "validate_arabic_max6": 1,
    "validate_arabic_5_5": 1,
    "email_dotdot": 0, "email_leaddot": 0,
    "email_local_trail": 0, "email_domain_lead": 0,
    "email_ok": 1,
    "fit_tail_tiny": None,
    "pager_350_fling": 2, "pager_250_fling": 2,
    "pager_50_back": 0, "pager_exact_fwd": 2,
    "pager_exact_back": 0, "pager_slow_350": 2,
    "wheel_focused_target": 1, "wheel_focused_scroll": 120,
    "wrap_mark_lines": 3, "wrap_mark_first_cps": 3,
    "wrap_trail_nl": 2, "wrap_only_nl": 2,
    "wrap_plain": 3, "wrap_hard": 4,
}
TEXT_EXPECT = {
    "date999": "0999-01-02",
    "date2026": "2026-12-05",
    "fit_tail_tiny": "",
}


def find_yevc():
    env = os.environ.get("YEVC")
    cands = [env] if env else []
    cands += [ROOT / "target" / "release" / "yevc",
              ROOT.parent / "yev" / "target" / "release" / "yevc",
              ROOT / "target" / "debug" / "yevc"]
    for cand in cands:
        if cand and pathlib.Path(cand).exists():
            return str(cand)
    return None


yevc = find_yevc()
if yevc:
    with tempfile.TemporaryDirectory() as td:
        probe = pathlib.Path(td) / "probe52c.yev"
        probe.write_text(PROBE.replace(
            "MUI_PATH", str(ROOT / "std" / "mobile_ui.yev")).replace(
            "UI_PATH", str(ROOT / "std" / "ui.yev")))
        exe = pathlib.Path(td) / "probe52c"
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
            check("probe done", "PROBE52C DONE" in out)
            for k, want in EXPECT.items():
                if want is None:
                    continue
                check(f"{k} == {want}",
                      got.get(k, [None])[0] == want)
            for k, want in TEXT_EXPECT.items():
                check(f"{k} == {want!r}",
                      text_got.get(k) == want)
else:
    print("skip - yevc not built")

print(f"closure52-c checks: {len(fails)} failures")
sys.exit(1 if fails else 0)
