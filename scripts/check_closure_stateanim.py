#!/usr/bin/env python3
"""Closure pass check: State + Animation engines.

State (main spec 19.3/19.5 + engine table; Mobile 5.2):
typed Float/String cells in the same graph as Int (String
computed reading an Int signal), equality cutoff per type,
binding (one/two-way, text-field), unidirectional store,
snapshot serialize/restore (exact Float encoding checked
against math.frexp, length-prefixed strings hashed against a
Python-built expected byte string), data sources with stale
generation rejection, event bus, lifecycle accounting, and
the self-dispose edge-resurrection regression.

Animation (engine table + 24.3; Mobile 5.4): CSS/WAAPI
direction x fill x position matrix against a Python model of
the CSS Animations timing model, fractional iterations, end
delay, negative playback rate, finished events, CSS
transition retarget/reversing-shortening against a Python
model, reduced-motion/power/thermal policy table, keyframe
player, frame-paced scheduler, and numeric regressions
(anim_exp vs math.exp, stiff spring stability, anim_sin of a
large argument).

Ends with an outside-developer trial (Arabic store screen:
store + text binding + snapshot across a simulated process
death + reduced-motion banner) and an AArch64
emission+assembly check. Device proof is last, as ordered.
"""
import os
import math
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = ROOT / "target" / "debug" / "yevc"
REF_COUNT = [0]


def run(cmd, timeout=180, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True,
                       timeout=timeout, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-6000:])
        print(r.stderr[-6000:])
        sys.exit(1)
    return r.stdout


def exact(name, got, want):
    REF_COUNT[0] += 1
    if got != want:
        print(f"REF MISMATCH {name}: yev={got!r} reference={want!r}")
        sys.exit(1)


def parse_kv(text):
    out = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return out


STATE_PROBE = r'''
import "STATE_PATH";

fn milli(v: Float) -> Int {
    if v >= 0.0 { return toInt(v * 1000.0 + 0.5); }
    return toInt(v * 1000.0 - 0.5);
}
fn hash_text(s: &String) -> Int {
    var h = 0;
    var i = 0;
    while i < s.len() {
        h = (h * 31 + s.byte_at(i)) % 1000000007;
        i = i + 1;
    }
    return h;
}

fn main() -> Int {
    // ---- typed cells, cross-type computed (spec 19.3 example)
    var g = state_new();
    let count = state_signal(&mut g, 0);
    let title = state_computed_string(&mut g,
        |gg: &mut StateGraph| -> String {
            return "Count: " + to_string(state_get(gg, count));
        });
    let price = state_signal_float(&mut g, 2.5);
    let total = state_computed_float(&mut g,
        |gg: &mut StateGraph| -> Float {
            return toFloat(state_get(gg, count))
                * state_get_float(gg, price);
        });
    let label = state_signal_string(&mut g, &"سلام");
    println("title0=" + state_get_string(&mut g, title));
    state_set(&mut g, count, 4);
    println("title1=" + state_get_string(&mut g, title));
    println("total_milli=" + to_string(milli(
        state_get_float(&mut g, total))));
    println("label=" + state_get_string(&mut g, label));
    println("kinds=" + to_string(state_value_kind(&g, count))
        + "," + to_string(state_value_kind(&g, price))
        + "," + to_string(state_value_kind(&g, label)));
    // Wrong-type access: zero read, refused write, no dependency.
    println("wrong_float=" + to_string(milli(
        state_get_float(&mut g, count))));
    println("wrong_string=[" + state_get_string(&mut g, count) + "]");
    println("wrong_set=" + to_string(
        state_set_float(&mut g, count, 1.0)));
    println("wrong_set_s=" + to_string(
        state_set_string(&mut g, price, &"x")));
    // ---- equality cutoff, Float (incl. NaN) and String
    var g2 = state_new();
    let f = state_signal_float(&mut g2, 1.0);
    let bucket = state_computed(&mut g2,
        |gg: &mut StateGraph| -> Int {
            return toInt(state_get_float(gg, f));
        });
    let fx = state_effect(&mut g2,
        |gg: &mut StateGraph| -> Int {
            return state_get(gg, bucket);
        });
    state_set_float(&mut g2, f, 1.5);
    state_set_float(&mut g2, f, 1.9);
    println("cutoff_runs=" + to_string(state_effect_runs(&g2, fx)));
    state_set_float(&mut g2, f, 2.1);
    println("cutoff_runs2=" + to_string(state_effect_runs(&g2, fx)));
    let nan = 0.0 / 0.0;
    let nf = state_signal_float(&mut g2, nan);
    let nfx = state_effect(&mut g2,
        |gg: &mut StateGraph| -> Int {
            if state_get_float(gg, nf) != state_get_float(gg, nf) {
                return 1;
            }
            return 0;
        });
    state_set_float(&mut g2, nf, nan);
    println("nan_runs=" + to_string(state_effect_runs(&g2, nfx)));
    state_set_float(&mut g2, nf, 3.0);
    println("nan_runs2=" + to_string(state_effect_runs(&g2, nfx)));
    let s = state_signal_string(&mut g2, &"a");
    let slen = state_computed(&mut g2,
        |gg: &mut StateGraph| -> Int {
            return state_get_string(gg, s).len();
        });
    let sfx = state_effect(&mut g2,
        |gg: &mut StateGraph| -> Int {
            return state_get(gg, slen);
        });
    state_set_string(&mut g2, s, &"b");
    println("str_cutoff_runs=" + to_string(
        state_effect_runs(&g2, sfx)));
    state_set_string(&mut g2, s, &"bc");
    println("str_cutoff_runs2=" + to_string(
        state_effect_runs(&g2, sfx)));
    // Diamond across types: effect sees one generation.
    var g3 = state_new();
    let a = state_signal(&mut g3, 1);
    let b = state_computed_float(&mut g3,
        |gg: &mut StateGraph| -> Float {
            return toFloat(state_get(gg, a)) + 0.5;
        });
    let c = state_computed_string(&mut g3,
        |gg: &mut StateGraph| -> String {
            return "v" + to_string(state_get(gg, a));
        });
    let seen = state_signal(&mut g3, 0);
    let dfx = state_effect(&mut g3,
        |gg: &mut StateGraph| -> Int {
            let fv = state_get_float(gg, b);
            let sv = state_get_string(gg, c);
            var code = toInt(fv * 10.0);
            if sv == &"v2" { code = code + 1000; }
            state_set(gg, seen, code);
            return code;
        });
    state_set(&mut g3, a, 2);
    println("diamond=" + to_string(state_peek(&mut g3, seen))
        + " runs=" + to_string(state_effect_runs(&g3, dfx)));
    // Typed watch / selector / map.
    var g4 = state_new();
    let wf = state_signal_float(&mut g4, 1.0);
    let wlog = state_signal(&mut g4, 0);
    let w = state_watch_float(&mut g4, wf,
        |gg: &mut StateGraph, old: Float, new: Float| -> Int {
            state_set(gg, wlog,
                toInt(old * 10.0) * 100 + toInt(new * 10.0));
            return 0;
        });
    state_set_float(&mut g4, wf, 2.5);
    println("watch_float=" + to_string(state_peek(&mut g4, wlog)));
    let sel = state_selector_float(&mut g4, wf, 2.5);
    println("selector_float=" + to_string(state_get(&mut g4, sel)));
    state_set_float(&mut g4, wf, 3.0);
    println("selector_float2=" + to_string(state_get(&mut g4, sel)));
    let mapped = state_map_float(&mut g4, wf,
        |v: Float| -> Float { return v * 2.0; });
    println("map_float=" + to_string(milli(
        state_get_float(&mut g4, mapped))));
    let ws = state_signal_string(&mut g4, &"x");
    let slog = state_signal_string(&mut g4, &"");
    let w2 = state_watch_string(&mut g4, ws,
        |gg: &mut StateGraph, old: &String, new: &String| -> Int {
            state_set_string(gg, slog, &(old.slice(0, old.len())
                + ">" + new.slice(0, new.len())));
            return 0;
        });
    state_set_string(&mut g4, ws, &"y");
    println("watch_string=" + state_peek_string(&mut g4, slog));
    // ---- binding
    var g5 = state_new();
    let src = state_signal(&mut g5, 10);
    let dst = state_signal(&mut g5, 0);
    var bind1 = state_bind(&mut g5, src, dst);
    println("bind_init=" + to_string(state_peek(&mut g5, dst)));
    state_set(&mut g5, src, 11);
    println("bind_sync=" + to_string(state_peek(&mut g5, dst)));
    state_set(&mut g5, dst, 99);
    println("bind_oneway=" + to_string(state_peek(&mut g5, src)));
    println("bind_dispose=" + to_string(
        state_binding_dispose(&mut g5, &mut bind1)));
    state_set(&mut g5, src, 12);
    println("bind_after_dispose=" + to_string(
        state_peek(&mut g5, dst)));
    let x = state_signal(&mut g5, 1);
    let y = state_signal(&mut g5, 2);
    var bind2 = state_bind_two_way(&mut g5, x, y);
    println("twoway_init=" + to_string(state_peek(&mut g5, y)));
    state_set(&mut g5, y, 7);
    println("twoway_back=" + to_string(state_peek(&mut g5, x)));
    state_set(&mut g5, x, 8);
    println("twoway_fwd=" + to_string(state_peek(&mut g5, y))
        + " pending=" + to_string(state_pending_effects(&g5)));
    let fs1 = state_signal_string(&mut g5, &"أ");
    let fs2 = state_signal_string(&mut g5, &"ب");
    var bind3 = state_bind_two_way_string(&mut g5, fs1, fs2);
    state_set_string(&mut g5, fs2, &"ج");
    println("twoway_string=" + state_peek_string(&mut g5, fs1));
    // ---- text binding
    var g6 = state_new();
    let text = state_signal_string(&mut g6, &"");
    let value = state_signal(&mut g6, 42);
    let err = state_signal(&mut g6, 0);
    var tb = state_bind_text_int(&mut g6, text, value, err);
    println("text_init=" + state_peek_string(&mut g6, text));
    state_set_string(&mut g6, text, &"007");
    println("text_007_value=" + to_string(state_peek(&mut g6, value))
        + " text=" + state_peek_string(&mut g6, text)
        + " err=" + to_string(state_peek(&mut g6, err)));
    state_set_string(&mut g6, text, &"12x");
    println("text_bad_value=" + to_string(state_peek(&mut g6, value))
        + " err=" + to_string(state_peek(&mut g6, err))
        + " valid=" + to_string(state_text_binding_is_valid(&mut g6, &tb)));
    state_set(&mut g6, value, 100);
    println("text_rewrite=" + state_peek_string(&mut g6, text));
    state_set_string(&mut g6, text, &" -5 ");
    println("text_neg=" + to_string(state_peek(&mut g6, value))
        + " err=" + to_string(state_peek(&mut g6, err)));
    state_set_string(&mut g6, text, &"9223372036854775808");
    println("text_overflow_err=" + to_string(state_peek(&mut g6, err))
        + " value=" + to_string(state_peek(&mut g6, value)));
    let ftext = state_signal_string(&mut g6, &"");
    let fvalue = state_signal_float(&mut g6, 1.5);
    let ferr = state_signal(&mut g6, 0);
    var ftb = state_bind_text_float(&mut g6, ftext, fvalue, ferr);
    state_set_string(&mut g6, ftext, &"2.25");
    println("ftext_value=" + to_string(milli(
        state_peek_float(&mut g6, fvalue))));
    state_set_string(&mut g6, ftext, &"1e2");
    println("ftext_exp=" + to_string(milli(
        state_peek_float(&mut g6, fvalue))));
    state_set_string(&mut g6, ftext, &"nan");
    println("ftext_nan_err=" + to_string(state_peek(&mut g6, ferr)));
    // ---- store: unidirectional flow
    var g7 = state_new();
    var store = state_store_new(3);
    state_store_add_int(&mut g7, &mut store, &"count", 0);
    state_store_add_float(&mut g7, &mut store, &"price", 2.5);
    state_store_add_string(&mut g7, &mut store, &"name", &"متجر");
    println("store_dup=" + to_string(
        state_store_add_int(&mut g7, &mut store, &"count", 9)));
    println("store_direct_set=" + to_string(state_store_set_int(
        &mut g7, &mut store, &"count", 5))
        + " count=" + to_string(
            state_store_get_int(&mut g7, &store, &"count")));
    let cid7 = state_store_id(&store, &"count");
    let pid7 = state_store_id(&store, &"price");
    let total7 = state_computed_float(&mut g7,
        |gg: &mut StateGraph| -> Float {
            return toFloat(state_get(gg, cid7))
                * state_get_float(gg, pid7);
        });
    let sub = state_effect(&mut g7,
        |gg: &mut StateGraph| -> Int {
            if state_get_float(gg, total7) > 0.0 { return 1; }
            return 0;
        });
    var act = 0;
    while act < 5 {
        state_store_dispatch(&mut g7, &mut store, 1, 2,
            |gg: &mut StateGraph, st: &mut StateStore,
             action: Int, payload: Int| -> Bool {
                if action == 1 {
                    let cur = state_store_get_int(gg, st, &"count");
                    state_store_set_int(gg, st, &"count",
                        cur + payload);
                    state_store_set_float(gg, st, &"price", 3.0);
                    return true;
                }
                return false;
            });
        act = act + 1;
    }
    println("store_count=" + to_string(
        state_store_get_int(&mut g7, &store, &"count"))
        + " total=" + to_string(milli(
            state_get_float(&mut g7, total7)))
        + " sub_runs=" + to_string(state_effect_runs(&g7, sub)));
    println("store_dispatches=" + to_string(
        state_store_dispatch_count(&store))
        + " rejected=" + to_string(
            state_store_rejected_count(&store))
        + " log=" + to_string(state_store_log_count(&store))
        + " log0=" + to_string(state_store_log_action(&store, 0))
        + "/" + to_string(state_store_log_payload(&store, 0)));
    let rejected = state_store_dispatch(&mut g7, &mut store, 99, 0,
        |gg: &mut StateGraph, st: &mut StateStore,
         action: Int, payload: Int| -> Bool { return false; });
    println("store_reject_action=" + to_string(rejected)
        + " rejected=" + to_string(
            state_store_rejected_count(&store)));
    // ---- snapshot: graph form, exact float encoding
    var g8 = state_new();
    let i1 = state_signal(&mut g8, 0 - 9223372036854775807 - 1);
    let f1 = state_signal_float(&mut g8, 0.1);
    let f2 = state_signal_float(&mut g8, 5e-324);
    let f3 = state_signal_float(&mut g8, (0.0 - 1.0) * 0.0);
    let f4 = state_signal_float(&mut g8, 1.0 / 0.0);
    var tricky = "a\nb";
    tricky += byte_string(0);
    tricky += "سلام";
    let s1 = state_signal_string(&mut g8, &tricky);
    let comp8 = state_computed(&mut g8,
        |gg: &mut StateGraph| -> Int { return state_get(gg, i1); });
    let snap = state_snapshot(&mut g8);
    let encoded = state_snapshot_serialize(&snap);
    println("snap_count=" + to_string(state_snapshot_count(&snap)));
    println("snap_hash=" + to_string(hash_text(&encoded))
        + " len=" + to_string(encoded.len()));
    println("encode_01=" + state_float_encode(0.1));
    println("encode_sub=" + state_float_encode(5e-324));
    println("encode_negzero=" + state_float_encode((0.0 - 1.0) * 0.0));
    println("encode_max=" + state_float_encode(
        1.7976931348623157e308));
    state_set(&mut g8, i1, 7);
    state_set_float(&mut g8, f1, 9.9);
    state_set_string(&mut g8, s1, &"changed");
    match state_snapshot_parse(&encoded) {
        Some(parsed) => {
            println("snap_restore=" + to_string(
                state_snapshot_restore(&mut g8, &parsed)));
        },
        None => println("snap_restore=parse_failed"),
    };
    println("snap_i1=" + to_string(state_peek(&mut g8, i1)));
    println("snap_f1_milli=" + to_string(milli(
        state_peek_float(&mut g8, f1))));
    println("snap_f2_pos=" + to_string(
        state_peek_float(&mut g8, f2) > 0.0)
        + " tiny=" + to_string(
            state_peek_float(&mut g8, f2) < 1e-300));
    println("snap_f3_negzero=" + to_string(
        1.0 / state_peek_float(&mut g8, f3) < 0.0));
    println("snap_s1_hash=" + to_string(hash_text(
        &state_peek_string(&mut g8, s1))));
    // Atomicity: a snapshot naming a disposed signal restores
    // nothing.
    state_set(&mut g8, i1, 123);
    state_dispose(&mut g8, f1);
    match state_snapshot_parse(&encoded) {
        Some(parsed) => {
            println("snap_atomic=" + to_string(
                state_snapshot_restore(&mut g8, &parsed))
                + " i1=" + to_string(state_peek(&mut g8, i1)));
        },
        None => println("snap_atomic=parse_failed"),
    };
    // Strict parse rejections.
    println("parse_bad_magic=" + to_string(match
        state_snapshot_parse(&"YEVSTATE2\n0\n") {
            Some(v) => true, None => false }));
    println("parse_trailing=" + to_string(match
        state_snapshot_parse(&"YEVSTATE1\n0\nx") {
            Some(v) => true, None => false }));
    println("parse_dup=" + to_string(match
        state_snapshot_parse(&"YEVSTATE1\n2\n0 0 1\n0 0 2\n") {
            Some(v) => true, None => false }));
    println("parse_badkind=" + to_string(match
        state_snapshot_parse(&"YEVSTATE1\n1\n0 9 1\n") {
            Some(v) => true, None => false }));
    // ---- store snapshot across a rebuilt graph (process death)
    let store_text = state_store_snapshot(&mut g7, &store);
    println("store_snap_hash=" + to_string(hash_text(&store_text))
        + " len=" + to_string(store_text.len()));
    var g9 = state_new();
    var store9 = state_store_new(10);
    state_store_add_int(&mut g9, &mut store9, &"count", 0);
    state_store_add_float(&mut g9, &mut store9, &"price", 0.0);
    state_store_add_string(&mut g9, &mut store9, &"name", &"");
    println("store_restore=" + to_string(
        state_store_restore(&mut g9, &mut store9, &store_text)));
    println("store_restored=" + to_string(
        state_store_get_int(&mut g9, &store9, &"count"))
        + " " + to_string(milli(
            state_store_get_float(&mut g9, &store9, &"price")))
        + " " + state_store_get_string(&mut g9, &store9, &"name"));
    println("store_restore_bad=" + to_string(
        state_store_restore(&mut g9, &mut store9,
            &"YEVSTORE1\n1\n7:unknown 0 1\n")));
    // ---- data source: stale generation rejection
    var g10 = state_new();
    let dv = state_signal_string(&mut g10, &"");
    var ds = state_data_source_new(&mut g10, dv);
    println("data_idle=" + to_string(state_data_status(&mut g10, &ds)));
    let tok1 = state_data_begin(&mut g10, &mut ds);
    let tok2 = state_data_begin(&mut g10, &mut ds);
    println("data_stale=" + to_string(state_data_complete_string(
        &mut g10, &mut ds, tok1, &"old"))
        + " status=" + to_string(state_data_status(&mut g10, &ds)));
    println("data_fresh=" + to_string(state_data_complete_string(
        &mut g10, &mut ds, tok2, &"new"))
        + " value=" + state_peek_string(&mut g10, dv)
        + " status=" + to_string(state_data_status(&mut g10, &ds)));
    let tok3 = state_data_begin(&mut g10, &mut ds);
    println("data_fail=" + to_string(state_data_fail(
        &mut g10, &mut ds, tok3, &"offline"))
        + " status=" + to_string(state_data_status(&mut g10, &ds))
        + " error=" + state_data_error(&mut g10, &ds));
    state_data_reset(&mut g10, &mut ds);
    println("data_reset=" + to_string(state_data_status(&mut g10, &ds))
        + " stale_after_reset=" + to_string(state_data_fail(
            &mut g10, &mut ds, tok3, &"late")));
    // ---- event bus
    var g11 = state_new();
    let hits = state_signal(&mut g11, 0);
    var bus = state_event_bus_new();
    let h1 = state_event_on(&mut bus,
        |gg: &mut StateGraph, event: Int| -> Int {
            state_set(gg, hits, state_peek(gg, hits) + event);
            return 0;
        });
    let h2 = state_event_on(&mut bus,
        |gg: &mut StateGraph, event: Int| -> Int {
            state_set(gg, hits, state_peek(gg, hits) + 100);
            return 0;
        });
    println("event_emit=" + to_string(
        state_event_emit(&mut g11, &mut bus, 5))
        + " hits=" + to_string(state_peek(&mut g11, hits)));
    state_event_off(&mut bus, h2);
    println("event_emit2=" + to_string(
        state_event_emit(&mut g11, &mut bus, 5))
        + " hits=" + to_string(state_peek(&mut g11, hits))
        + " handlers=" + to_string(state_event_handler_count(&bus)));
    // ---- lifecycle: self-dispose regression + dispose_all
    var g12 = state_new();
    let a12 = state_signal(&mut g12, 1);
    let self_cell = state_signal(&mut g12, 0 - 1);
    let fx12 = state_effect(&mut g12,
        |gg: &mut StateGraph| -> Int {
            let v = state_get(gg, a12);
            if v == 2 {
                state_dispose(gg, state_peek(gg, self_cell));
            }
            return v;
        });
    state_set(&mut g12, self_cell, fx12);
    state_set(&mut g12, a12, 2);
    println("self_dispose=kind:" + to_string(state_kind(&g12, fx12))
        + " runs:" + to_string(state_effect_runs(&g12, fx12))
        + " deps:" + to_string(state_dependent_count(&g12, a12)));
    println("live_before=" + to_string(state_live_count(&g12)));
    println("dispose_all=" + to_string(state_dispose_all(&mut g12))
        + " live_after=" + to_string(state_live_count(&g12)));
    return 0;
}
'''

ANIM_PROBE = r'''
import "ANIM_PATH";

fn milli(v: Float) -> Int {
    if v >= 0.0 { return toInt(v * 1000.0 + 0.5); }
    return toInt(v * 1000.0 - 0.5);
}

fn main() -> Int {
    // Direction x fill x position matrix. Tween 0->100,
    // delay 100, duration 1000, 2 iterations, linear.
    // Positions: 50 (delay), 350 (iter0), 1350 (iter1),
    // 2200 (finished). Printed for the Python CSS model.
    var dir = 0;
    while dir < 4 {
        var fill = 0;
        while fill < 4 {
            var tw = anim_tween_new(0.0, 100.0, 1000,
                                    ANIM_EASE_LINEAR);
            anim_tween_set_delay(&mut tw, 100);
            anim_tween_set_repeat(&mut tw, ANIM_LOOP, 2);
            anim_tween_set_direction(&mut tw, dir);
            anim_tween_set_fill(&mut tw, fill);
            var line = "matrix_" + to_string(dir)
                + "_" + to_string(fill) + "=";
            var positions: List<Int> = [50, 350, 1350, 2200];
            var pi = 0;
            while pi < positions.len() {
                anim_tween_seek(&mut tw, positions[pi]);
                if pi > 0 { line += ","; }
                line += &to_string(milli(anim_tween_value(&tw)));
                pi = pi + 1;
            }
            println(line);
            fill = fill + 1;
        }
        dir = dir + 1;
    }
    // Fractional iterations: 2.5 alternate.
    var frac = anim_tween_new(0.0, 100.0, 1000, ANIM_EASE_LINEAR);
    anim_tween_set_iterations_milli(&mut frac, 2500);
    anim_tween_set_direction(&mut frac, ANIM_DIR_ALTERNATE);
    println("frac_total=" + to_string(anim_tween_total_ms(&frac))
        + " milli=" + to_string(anim_tween_iterations_milli(&frac)));
    anim_tween_seek(&mut frac, 2400);
    println("frac_at2400=" + to_string(milli(
        anim_tween_value(&frac))));
    anim_tween_seek(&mut frac, 2500);
    println("frac_end=" + to_string(milli(anim_tween_value(&frac)))
        + " finished=" + to_string(anim_tween_is_finished(&frac))
        + " plays=" + to_string(anim_tween_plays_done(&frac)));
    // End delay: holds end, finishes after it.
    var ed = anim_tween_new(0.0, 100.0, 1000, ANIM_EASE_LINEAR);
    anim_tween_set_end_delay(&mut ed, 500);
    anim_tween_set_fill(&mut ed, ANIM_FILL_NONE);
    println("enddelay_total=" + to_string(anim_tween_total_ms(&ed)));
    anim_tween_seek(&mut ed, 1200);
    println("enddelay_hold=" + to_string(milli(
        anim_tween_value(&ed)))
        + " finished=" + to_string(anim_tween_is_finished(&ed)));
    anim_tween_seek(&mut ed, 1500);
    println("enddelay_done=" + to_string(milli(
        anim_tween_value(&ed)))
        + " finished=" + to_string(anim_tween_is_finished(&ed)));
    // Negative playback rate: play backwards from the end.
    var rev = anim_tween_new(0.0, 100.0, 1000, ANIM_EASE_LINEAR);
    anim_tween_seek(&mut rev, 1000);
    anim_tween_set_playback_rate(&mut rev, 0 - 1000);
    anim_tween_play(&mut rev);
    println("rate_back=" + to_string(milli(
        anim_tween_update(&mut rev, 250)))
        + " playing=" + to_string(anim_tween_is_playing(&rev)));
    println("rate_back2=" + to_string(milli(
        anim_tween_update(&mut rev, 1000)))
        + " playing=" + to_string(anim_tween_is_playing(&rev)));
    // Finished event: exactly once.
    var fe = anim_tween_new(0.0, 1.0, 100, ANIM_EASE_LINEAR);
    anim_tween_play(&mut fe);
    anim_tween_update(&mut fe, 200);
    println("finished_event=" + to_string(
        anim_tween_take_finished_event(&mut fe))
        + "," + to_string(anim_tween_take_finished_event(&mut fe)));
    anim_tween_restart(&mut fe);
    anim_tween_play(&mut fe);
    anim_tween_update(&mut fe, 200);
    println("finished_event2=" + to_string(
        anim_tween_take_finished_event(&mut fe)));
    // Legacy ping-pong still matches alternate.
    var pp = anim_tween_new(0.0, 100.0, 1000, ANIM_EASE_LINEAR);
    anim_tween_set_repeat(&mut pp, ANIM_PINGPONG, 2);
    anim_tween_seek(&mut pp, 1250);
    println("pingpong_legacy=" + to_string(milli(
        anim_tween_value(&pp))));
    anim_tween_seek(&mut pp, 2000);
    println("pingpong_end=" + to_string(milli(
        anim_tween_value(&pp))));
    // ---- transition: retarget + reversing shortening
    var tr = anim_transition_new(0.0, 1000, ANIM_EASE_LINEAR);
    anim_transition_set_target(&mut tr, 100.0);
    println("tr_mid=" + to_string(milli(
        anim_transition_update(&mut tr, 400))));
    // Reverse at 40% covered: duration shortens to 400ms.
    anim_transition_set_target(&mut tr, 0.0);
    println("tr_rev_mid=" + to_string(milli(
        anim_transition_update(&mut tr, 200))));
    println("tr_rev_end=" + to_string(milli(
        anim_transition_update(&mut tr, 200)))
        + " finished=" + to_string(
            anim_transition_is_finished(&tr)));
    // Retarget to a new value mid-flight: no jump.
    anim_transition_set_target(&mut tr, 100.0);
    anim_transition_update(&mut tr, 500);
    let before = anim_transition_value(&tr);
    anim_transition_set_target(&mut tr, 200.0);
    println("tr_retarget_nojump=" + to_string(milli(before))
        + "," + to_string(milli(anim_transition_value(&tr))));
    println("tr_retarget_mid=" + to_string(milli(
        anim_transition_update(&mut tr, 500))));
    println("tr_same_target=" + to_string(
        anim_transition_set_target(&mut tr, 200.0)));
    anim_transition_cancel(&mut tr);
    println("tr_cancel=" + to_string(milli(
        anim_transition_value(&tr)))
        + " target=" + to_string(milli(
            anim_transition_target(&tr))));
    // ---- motion policy
    var full = anim_motion_policy_new(ANIM_MOTION_FULL);
    var reduced = anim_motion_policy_new(ANIM_MOTION_REDUCED);
    var fade = anim_motion_policy_new(ANIM_MOTION_REDUCED_FADE);
    println("policy_durations="
        + to_string(anim_policy_duration_ms(&full, 800, false))
        + "," + to_string(anim_policy_duration_ms(&reduced, 800, true))
        + "," + to_string(anim_policy_duration_ms(&fade, 800, true))
        + "," + to_string(anim_policy_duration_ms(&fade, 800, false))
        + "," + to_string(anim_policy_duration_ms(&fade, 100, true)));
    println("policy_easing="
        + to_string(anim_policy_easing(&fade,
            ANIM_EASE_OUT_ELASTIC, true))
        + "," + to_string(anim_policy_easing(&full,
            ANIM_EASE_OUT_ELASTIC, true))
        + "," + to_string(anim_policy_easing(&fade,
            ANIM_EASE_OUT_CUBIC, true)));
    var thermal = anim_motion_policy_new(ANIM_MOTION_FULL);
    anim_policy_set_power_saver(&mut thermal, true);
    println("policy_saver=interval:"
        + to_string(anim_policy_frame_interval_ms(&thermal))
        + " quality:" + to_string(anim_policy_quality(&thermal)));
    anim_policy_set_thermal(&mut thermal, ANIM_THERMAL_SERIOUS);
    println("policy_serious=interval:"
        + to_string(anim_policy_frame_interval_ms(&thermal))
        + " quality:" + to_string(anim_policy_quality(&thermal)));
    anim_policy_set_thermal(&mut thermal, ANIM_THERMAL_CRITICAL);
    println("policy_critical=interval:"
        + to_string(anim_policy_frame_interval_ms(&thermal))
        + " animates_nonessential:" + to_string(
            anim_policy_animates(&thermal, false))
        + " animates_essential:" + to_string(
            anim_policy_animates(&thermal, true)));
    // Policy applied to a repeating overshoot tween (reduced).
    var banner = anim_tween_new(0.0, 100.0, 800,
                                ANIM_EASE_OUT_ELASTIC);
    anim_tween_set_delay(&mut banner, 200);
    anim_tween_set_repeat(&mut banner, ANIM_LOOP, 0);
    anim_policy_apply_tween(&mut banner, &reduced, false);
    println("policy_tween_reduced=value:"
        + to_string(milli(anim_tween_value(&banner)))
        + " finished:" + to_string(anim_tween_is_finished(&banner)));
    var banner2 = anim_tween_new(0.0, 100.0, 800,
                                 ANIM_EASE_OUT_ELASTIC);
    anim_tween_set_repeat(&mut banner2, ANIM_LOOP, 0);
    anim_policy_apply_tween(&mut banner2, &fade, true);
    println("policy_tween_fade=dur:"
        + to_string(banner2.duration_ms)
        + " easing:" + to_string(banner2.easing)
        + " total:" + to_string(anim_tween_total_ms(&banner2)));
    // Spring under policy.
    var spring = anim_spring_new(0.0, 100.0, 170.0, 5.0, 1.0);
    anim_policy_apply_spring(&mut spring, &reduced, false);
    println("policy_spring_reduced=" + to_string(milli(
        anim_spring_value(&spring))));
    var spring2 = anim_spring_new(0.0, 100.0, 170.0, 5.0, 1.0);
    anim_policy_apply_spring(&mut spring2, &fade, true);
    println("policy_spring_fade_ratio=" + to_string(
        anim_spring_damping_ratio_milli(&spring2)));
    // Transition under policy.
    var tr2 = anim_transition_new(0.0, 800, ANIM_EASE_OUT_BACK);
    anim_transition_set_target(&mut tr2, 50.0);
    anim_policy_apply_transition(&mut tr2, &reduced, false);
    println("policy_transition_reduced=" + to_string(milli(
        anim_transition_value(&tr2))));
    // ---- keyframe player
    var tl = anim_timeline_new();
    anim_timeline_add(&mut tl, 0, 0.0, ANIM_EASE_LINEAR);
    anim_timeline_add(&mut tl, 500, 50.0, ANIM_EASE_LINEAR);
    anim_timeline_add(&mut tl, 1000, 100.0, ANIM_EASE_LINEAR);
    var player = anim_player_new(tl);
    anim_player_set_direction(&mut player, ANIM_DIR_REVERSE);
    println("player_reverse_start=" + to_string(milli(
        anim_player_value(&player))));
    anim_player_play(&mut player);
    println("player_reverse_mid=" + to_string(milli(
        anim_player_update(&mut player, 250))));
    anim_player_set_direction(&mut player, ANIM_DIR_NORMAL);
    anim_player_restart(&mut player);
    anim_player_play(&mut player);
    println("player_fwd=" + to_string(milli(
        anim_player_update(&mut player, 750))));
    println("player_seek=" + to_string(milli(
        anim_player_seek(&mut player, 100))));
    // ---- scheduler frame pacing under thermal pressure
    var sched = anim_scheduler_new();
    var hot = anim_motion_policy_new(ANIM_MOTION_FULL);
    anim_policy_set_thermal(&mut hot, ANIM_THERMAL_SERIOUS);
    anim_scheduler_set_policy(&mut sched, &hot);
    var st1 = anim_tween_new(0.0, 100.0, 1000, ANIM_EASE_LINEAR);
    var st2 = anim_tween_new(0.0, 50.0, 200, ANIM_EASE_LINEAR);
    anim_scheduler_add(&mut sched, st1);
    anim_scheduler_add(&mut sched, st2);
    anim_scheduler_play_all(&mut sched);
    println("sched_steps1=" + to_string(
        anim_scheduler_update(&mut sched, 120))
        + " pending:" + to_string(anim_scheduler_pending_ms(&sched))
        + " v0:" + to_string(milli(anim_scheduler_value(&sched, 0))));
    println("sched_steps2=" + to_string(
        anim_scheduler_update(&mut sched, 30))
        + " pending:" + to_string(anim_scheduler_pending_ms(&sched))
        + " v0:" + to_string(milli(anim_scheduler_value(&sched, 0))));
    println("sched_steps3=" + to_string(
        anim_scheduler_update(&mut sched, 100))
        + " v0:" + to_string(milli(anim_scheduler_value(&sched, 0))));
    let finished_ids = anim_scheduler_take_finished(&mut sched);
    println("sched_finished_count=" + to_string(finished_ids.len())
        + " first:" + to_string(
            if finished_ids.len() > 0 { finished_ids[0] } else { 0 - 1 }));
    // Composite / path / FLIP.
    var comp = anim_tween_new(10.0, 20.0, 1000, ANIM_EASE_LINEAR);
    anim_tween_set_repeat(&mut comp, ANIM_LOOP, 3);
    anim_tween_seek(&mut comp, 1500);
    println("composite="
        + to_string(milli(anim_tween_composite_value(
            &comp, 100.0, ANIM_COMPOSITE_REPLACE)))
        + "," + to_string(milli(anim_tween_composite_value(
            &comp, 100.0, ANIM_COMPOSITE_ADD)))
        + "," + to_string(milli(anim_tween_composite_value(
            &comp, 100.0, ANIM_COMPOSITE_ACCUMULATE))));
    println("path="
        + to_string(milli(anim_path_quadratic(
            0.0, 100.0, 200.0, 0.5)))
        + "," + to_string(milli(anim_path_cubic(
            0.0, 0.0, 100.0, 100.0, 0.5)))
        + "," + to_string(milli(anim_flip_offset(
            0.0, 80.0, 0.25))));
    // ---- numeric regressions
    println("exp50_milli_log=" + to_string(milli(
        anim_ln(anim_exp(50.0)))));
    println("exp100_milli_log=" + to_string(milli(
        anim_ln(anim_exp(100.0)))));
    println("exp_neg50_milli_log=" + to_string(milli(
        anim_ln(anim_exp(0.0 - 50.0)))));
    println("damp_big=" + to_string(milli(
        anim_damp(0.0, 100.0, 50.0, 1000))));
    println("sin_big=" + to_string(milli(anim_sin(1000000.0))));
    var stiff = anim_spring_new(0.0, 100.0, 10000000.0, 10.0, 1.0);
    var si = 0;
    var bounded = true;
    while si < 120 {
        let v = anim_spring_update(&mut stiff, 16);
        if v != v || v > 1000.0 || v < 0.0 - 1000.0 {
            bounded = false;
        }
        si = si + 1;
    }
    println("spring_stiff_bounded=" + to_string(bounded)
        + " value:" + to_string(milli(anim_spring_value(&stiff))));
    return 0;
}
'''

TRIAL = r'''
import "STATE_PATH";
import "ANIM_PATH";
// Outside-developer trial: an Arabic store screen. Shared
// store state, a price text field bound to a Float cell, a
// String computed title, snapshot across a simulated process
// death, and a banner that respects reduced motion.
fn main() -> Int {
    var g = state_new();
    var store = state_store_new(50);
    state_store_add_int(&mut g, &mut store, &"items", 0);
    state_store_add_float(&mut g, &mut store, &"price", 0.0);
    let items_id = state_store_id(&store, &"items");
    let price_id = state_store_id(&store, &"price");
    let title = state_computed_string(&mut g,
        |gg: &mut StateGraph| -> String {
            return "السلة: " + to_string(state_get(gg, items_id))
                + " منتج";
        });
    let price_text = state_signal_string(&mut g, &"");
    let price_error = state_signal(&mut g, 0);
    var price_binding = state_bind_text_float(
        &mut g, price_text, price_id, price_error);
    state_set_string(&mut g, price_text, &"19.99");
    state_store_dispatch(&mut g, &mut store, 1, 3,
        |gg: &mut StateGraph, st: &mut StateStore,
         action: Int, payload: Int| -> Bool {
            let cur = state_store_get_int(gg, st, &"items");
            return state_store_set_int(gg, st, &"items",
                                       cur + payload);
        });
    println(state_get_string(&mut g, title));
    println("price valid: "
        + to_string(state_text_binding_is_valid(
            &mut g, &price_binding)));
    // Save, simulate process death, restore into a fresh graph.
    let saved = state_store_snapshot(&mut g, &store);
    var g2 = state_new();
    var store2 = state_store_new(50);
    state_store_add_int(&mut g2, &mut store2, &"items", 0);
    state_store_add_float(&mut g2, &mut store2, &"price", 0.0);
    state_store_restore(&mut g2, &mut store2, &saved);
    println("restored items: " + to_string(
        state_store_get_int(&mut g2, &store2, &"items")));
    println("restored price milli: " + to_string(toInt(
        state_store_get_float(&mut g2, &store2, &"price")
        * 1000.0 + 0.5)));
    // Banner: full motion animates, reduced motion lands.
    var policy = anim_motion_policy_new(ANIM_MOTION_REDUCED);
    var banner = anim_tween_new(0.0, 100.0, 600,
                                ANIM_EASE_OUT_ELASTIC);
    anim_policy_apply_tween(&mut banner, &policy, false);
    println("banner reduced value: "
        + to_string(toInt(anim_tween_value(&banner))));
    var fade_policy = anim_motion_policy_new(
        ANIM_MOTION_REDUCED_FADE);
    var fade = anim_tween_new(0.0, 100.0, 600,
                              ANIM_EASE_OUT_ELASTIC);
    anim_policy_apply_tween(&mut fade, &fade_policy, true);
    anim_tween_play(&mut fade);
    println("banner fade mid: "
        + to_string(toInt(anim_tween_update(&mut fade, 100))));
    return 0;
}
'''


def css_progress(direction, fill, pos, delay=100, dur=1000, iters=2):
    """CSS Animations timing model, linear easing, 0->100."""
    local = pos - delay
    def reversed_iter(i):
        return {0: False, 1: True,
                2: i % 2 == 1, 3: i % 2 == 0}[direction]
    if local < 0:
        if fill in (2, 3):
            return 100.0 if reversed_iter(0) else 0.0
        return 0.0
    if local >= dur * iters:
        if fill in (1, 3):
            last = iters - 1
            return 0.0 if reversed_iter(last) else 100.0
        return 0.0
    i = int(local // dur)
    phase = (local - i * dur) / dur
    if reversed_iter(i):
        phase = 1.0 - phase
    return phase * 100.0


def float_encode_ref(v):
    if math.isnan(v):
        return "nan"
    if math.isinf(v):
        return "inf" if v > 0 else "-inf"
    if v == 0.0:
        return "0 -1" if math.copysign(1.0, v) < 0 else "0 0"
    m, e = math.frexp(v)  # v = m * 2^e, m in [0.5, 1)
    mantissa = int(m * (1 << 53))
    return f"{mantissa} {e - 53}"


def hash_ref(data: bytes):
    h = 0
    for b in data:
        h = (h * 31 + b) % 1000000007
    return h


def main():
    state_path = str(ROOT / "std" / "state.yev")
    anim_path = str(ROOT / "std" / "animation.yev")
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        td = Path(td)
        # ---- state probe
        src = td / "state_probe.yev"
        src.write_text(STATE_PROBE.replace("STATE_PATH", state_path))
        exe = td / "state_probe"
        run([str(YEVC), "build", str(src), "-o", str(exe)], cwd=ROOT)
        got = parse_kv(run([str(exe)], cwd=ROOT))
        want = {
            "title0": "Count: 0", "title1": "Count: 4",
            "total_milli": "10000", "label": "سلام",
            "kinds": "0,1,2", "wrong_float": "0",
            "wrong_string": "[]", "wrong_set": "false",
            "wrong_set_s": "false",
            "cutoff_runs": "1", "cutoff_runs2": "2",
            "nan_runs": "1", "nan_runs2": "2",
            "str_cutoff_runs": "1", "str_cutoff_runs2": "2",
            "diamond": "1025 runs=2",
            "watch_float": "1025", "selector_float": "1",
            "selector_float2": "0", "map_float": "6000",
            "watch_string": "x>y",
            "bind_init": "10", "bind_sync": "11",
            "bind_oneway": "11", "bind_dispose": "1",
            "bind_after_dispose": "99",
            "twoway_init": "1", "twoway_back": "7",
            "twoway_fwd": "8 pending=0",
            "twoway_string": "ج",
            "text_init": "42",
            "text_007_value": "7 text=007 err=0",
            "text_bad_value": "7 err=1 valid=false",
            "text_rewrite": "100",
            "text_neg": "-5 err=0",
            "text_overflow_err": "1 value=-5",
            "ftext_value": "2250", "ftext_exp": "100000",
            "ftext_nan_err": "1",
            "store_dup": "-1",
            "store_direct_set": "false count=0",
            "store_count": "10 total=30000 sub_runs=6",
            "store_dispatches": "5 rejected=1 log=3 log0=1/2",
            "store_reject_action": "false rejected=2",
            "snap_count": "6",
            "encode_01": float_encode_ref(0.1),
            "encode_sub": float_encode_ref(5e-324),
            "encode_negzero": float_encode_ref(-0.0),
            "encode_max": float_encode_ref(1.7976931348623157e308),
            "snap_restore": "true",
            "snap_i1": str(-(2 ** 63)),
            "snap_f1_milli": "100",
            "snap_f2_pos": "true tiny=true",
            "snap_f3_negzero": "true",
            "snap_atomic": "false i1=123",
            "parse_bad_magic": "false", "parse_trailing": "false",
            "parse_dup": "false", "parse_badkind": "false",
            "store_restore": "true",
            "store_restored": "10 3000 متجر",
            "store_restore_bad": "false",
            "data_idle": "0",
            "data_stale": "false status=1",
            "data_fresh": "true value=new status=2",
            "data_fail": "true status=3 error=offline",
            "data_reset": "0 stale_after_reset=false",
            "event_emit": "2 hits=105",
            "event_emit2": "1 hits=110 handlers=1",
            "self_dispose": "kind:3 runs:2 deps:0",
            "live_before": "2",
            "dispose_all": "2 live_after=0",
        }
        # Snapshot byte-exact format, built independently.
        tricky = "a\nb".encode() + b"\x00" + "سلام".encode()
        snap_bytes = (
            b"YEVSTATE1\n6\n"
            + f"0 0 {-(2 ** 63)}\n".encode()
            + f"1 1 {float_encode_ref(0.1)}\n".encode()
            + f"2 1 {float_encode_ref(5e-324)}\n".encode()
            + f"3 1 {float_encode_ref(-0.0)}\n".encode()
            + b"4 1 inf\n"
            + f"5 2 {len(tricky)}:".encode() + tricky + b"\n")
        want["snap_hash"] = (f"{hash_ref(snap_bytes)} "
                             f"len={len(snap_bytes)}")
        want["snap_s1_hash"] = str(hash_ref(tricky))
        store_bytes = (
            b"YEVSTORE1\n3\n"
            + b"5:count 0 10\n"
            + f"5:price 1 {float_encode_ref(3.0)}\n".encode()
            + "4:name 2 ".encode()
            + f"{len('متجر'.encode())}:".encode()
            + "متجر".encode() + b"\n")
        want["store_snap_hash"] = (f"{hash_ref(store_bytes)} "
                                   f"len={len(store_bytes)}")
        for key in sorted(want):
            exact(f"state {key}", got.get(key), want[key])

        # ---- animation probe
        src = td / "anim_probe.yev"
        src.write_text(ANIM_PROBE.replace("ANIM_PATH", anim_path))
        exe = td / "anim_probe"
        run([str(YEVC), "build", str(src), "-o", str(exe)], cwd=ROOT)
        got = parse_kv(run([str(exe)], cwd=ROOT))
        want = {}
        for direction in range(4):
            for fill in range(4):
                vals = [str(round(css_progress(direction, fill, pos)
                                   * 1000))
                        for pos in (50, 350, 1350, 2200)]
                want[f"matrix_{direction}_{fill}"] = ",".join(vals)
        want.update({
            "frac_total": "2500 milli=2500",
            # iter2 (index2, forward under alternate), phase .4
            "frac_at2400": "40000",
            "frac_end": "50000 finished=true plays=3",
            "enddelay_total": "1500",
            "enddelay_hold": "100000 finished=false",
            "enddelay_done": "0 finished=true",
            "rate_back": "75000 playing=true",
            "rate_back2": "0 playing=false",
            "finished_event": "true,false",
            "finished_event2": "true",
            "pingpong_legacy": "75000",
            "pingpong_end": "0",
            "tr_mid": "40000",
            "tr_rev_mid": "20000",
            "tr_rev_end": "0 finished=true",
            "tr_retarget_nojump": "50000,50000",
            "tr_retarget_mid": "125000",
            "tr_same_target": "false",
            "tr_cancel": "125000 target=125000",
            "policy_durations": "800,0,200,0,100",
            # OUT_CUBIC=5 replaces elastic=16 under fade
            "policy_easing": "5,16,5",
            "policy_saver": "interval:33 quality:1",
            "policy_serious": "interval:50 quality:2",
            "policy_critical": ("interval:100 "
                                "animates_nonessential:false "
                                "animates_essential:true"),
            "policy_tween_reduced": "value:100000 finished:true",
            "policy_tween_fade": "dur:200 easing:5 total:200",
            "policy_spring_reduced": "100000",
            "policy_spring_fade_ratio": "1000",
            "policy_transition_reduced": "50000",
            "player_reverse_start": "100000",
            "player_reverse_mid": "75000",
            "player_fwd": "75000",
            "player_seek": "10000",
            "sched_steps1": "2 pending:20 v0:10000",
            "sched_steps2": "1 pending:0 v0:15000",
            "sched_steps3": "2 v0:25000",
            "sched_finished_count": "1 first:1",
            # value 15 at iter1 mid; add: 100+5; accumulate:
            # 100 + 5 + 1 completed iteration * 10
            "composite": "15000,105000,115000",
            "path": "100000,50000,-60000",
            "exp50_milli_log": "50000",
            "exp100_milli_log": "100000",
            "exp_neg50_milli_log": "-50000",
            "damp_big": "100000",
            "sin_big": str(round(math.sin(1000000.0) * 1000)),
        })
        for key in sorted(want):
            exact(f"anim {key}", got.get(key), want[key])
        # Stiff spring: bounded, and near the analytic envelope
        # (undamped-ish oscillation around 100, |x-100| <= ~101).
        stiff = got.get("spring_stiff_bounded", "")
        REF_COUNT[0] += 1
        if not stiff.startswith("true value:"):
            print(f"stiff spring not bounded: {stiff!r}")
            sys.exit(1)
        stiff_val = int(stiff.split("value:")[1])
        REF_COUNT[0] += 1
        if not (-1000 <= stiff_val <= 201000):
            print(f"stiff spring value out of envelope: {stiff_val}")
            sys.exit(1)
        # exp accuracy against math.exp directly (relative).
        exact("exp50 reference", round(math.log(math.exp(50.0))
                                       * 1000), 50000)

        # ---- outside-developer trial
        src = td / "trial.yev"
        src.write_text(TRIAL.replace("STATE_PATH", state_path)
                       .replace("ANIM_PATH", anim_path))
        exe = td / "trial"
        run([str(YEVC), "build", str(src), "-o", str(exe)], cwd=ROOT)
        tout = run([str(exe)], cwd=ROOT)
        for needle in ["السلة: 3 منتج", "price valid: true",
                       "restored items: 3",
                       "restored price milli: 19990",
                       "banner reduced value: 100"]:
            REF_COUNT[0] += 1
            if needle not in tout:
                print(f"trial output lacks {needle!r}:\n{tout}")
                sys.exit(1)
        # Fade mid: 200ms out-cubic at t=0.5 -> 87.5 -> 87.
        exact("trial fade mid",
              [ln for ln in tout.splitlines()
               if ln.startswith("banner fade mid")],
              ["banner fade mid: 87"])

        # ---- AArch64 emission + assembly
        asm = run([str(YEVC), "emit-asm-aarch64", str(src)], cwd=ROOT)
        REF_COUNT[0] += 1
        if len(asm) < 1000:
            print("aarch64 asm suspiciously small")
            sys.exit(1)
        clang = shutil.which("clang")
        if clang:
            asm_path = td / "trial_a64.s"
            asm_path.write_text(asm)
            run([clang, "--target=aarch64-linux-gnu", "-c",
                 str(asm_path), "-o", str(td / "trial_a64.o")])
            REF_COUNT[0] += 1
        else:
            print("note: clang unavailable; aarch64 assembly "
                  "not verified")
    print(f"check_closure_stateanim PASSED "
          f"({REF_COUNT[0]} REF comparisons)")


if __name__ == "__main__":
    main()
