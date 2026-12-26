#!/usr/bin/env python3
"""Deepen wave 9 engines check: biometric + photo + media_session.

Runs a YEV program (assertions + an outside-developer trial
flow) and verifies reference values independently in Python:
EXIF orientation transforms (mirror-then-rotate composition),
equal-power crossfade gains (math.cos/sin), luma statistics,
lockout escalation, fit-size planning (fractions), and tick
completion arithmetic.
"""
import math
import os
import subprocess
import sys
import tempfile
from fractions import Fraction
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

YEV_PROGRAM = r'''
import "std/biometric.yev";
import "std/photo.yev";
import "std/media_session.yev";

struct Counter { passed: Int }
fn check(c: &mut Counter, cond: Bool, name: &String) -> Unit {
    if cond {
        c.passed = c.passed + 1;
    } else {
        println("FAIL: " + name);
    }
}
fn check_int(c: &mut Counter, got: Int, want: Int,
             name: &String) -> Unit {
    if got == want {
        c.passed = c.passed + 1;
    } else {
        println("FAIL: " + name + " got=" + to_string(got)
            + " want=" + to_string(want));
    }
}

fn bio_checks(c: &mut Counter) -> Unit {
    // lockout escalation reference values
    var n = 0;
    while n <= 8 {
        println("REF lockout" + to_string(n) + "="
            + to_string(bio_lockout_duration(n)));
        n = n + 1;
    }
    check_int(c, bio_lockout_duration(0), 0, &"lockout 0");
    check_int(c, bio_lockout_duration(0 - 3), 0, &"lockout neg");

    // inconsistent device reports refused whole
    var e = bio_engine_new();
    check_int(c, bio_report_device(&mut e, BIO_KIND_NONE,
        BIO_STRENGTH_STRONG, false, true, 3, 1), 0 - 1,
        &"report kind none + strong refused");
    check_int(c, bio_report_device(&mut e, BIO_KIND_FINGERPRINT,
        BIO_STRENGTH_STRONG, false, false, 0, 1), 0 - 1,
        &"report strength without hardware refused");
    check_int(c, bio_report_device(&mut e, BIO_KIND_FINGERPRINT,
        BIO_STRENGTH_NONE, true, true, 1, 1), 0 - 1,
        &"report enrolled without strength refused");
    check_int(c, bio_availability(&e, BIO_STRENGTH_STRONG, 0),
        BIO_ERR_NO_HARDWARE, &"refused reports change nothing");
    check_int(c, bio_report_device(&mut e, BIO_KIND_FINGERPRINT,
        BIO_STRENGTH_STRONG, true, true, 2, 7), 0,
        &"consistent report accepted");

    // enrollment change DURING a prompt: success mints no token
    check_int(c, bio_begin_prompt(&mut e, &"pay",
        BIO_STRENGTH_STRONG, 100), BIO_AVAILABLE, &"begin pay");
    bio_report_device(&mut e, BIO_KIND_FINGERPRINT,
        BIO_STRENGTH_STRONG, true, true, 3, 8);
    check_int(c, bio_prompt_result(&mut e, BIO_OUTCOME_SUCCESS,
        101), 0, &"no token after mid-prompt enrollment change");
    // strength downgrade during a prompt: no token
    bio_begin_prompt(&mut e, &"pay", BIO_STRENGTH_STRONG, 200);
    bio_report_device(&mut e, BIO_KIND_FACE, BIO_STRENGTH_WEAK,
        true, true, 1, 8);
    check_int(c, bio_prompt_result(&mut e, BIO_OUTCOME_SUCCESS,
        201), 0, &"no token after mid-prompt downgrade");
    bio_report_device(&mut e, BIO_KIND_FINGERPRINT,
        BIO_STRENGTH_STRONG, true, true, 2, 8);

    // unknown verdict clears the prompt, counts no failure
    bio_begin_prompt(&mut e, &"pay", BIO_STRENGTH_STRONG, 300);
    check_int(c, bio_prompt_result(&mut e, 99, 301), 0,
        &"unknown verdict no token");
    check_int(c, bio_attempts_remaining(&e), BIO_MAX_ATTEMPTS,
        &"unknown verdict counts no failure");
    check_int(c, bio_begin_prompt(&mut e, &"pay",
        BIO_STRENGTH_STRONG, 302), BIO_AVAILABLE,
        &"prompt not wedged after unknown verdict");
    check(c, bio_cancel_prompt(&mut e), &"cancel prompt");
    check(c, !bio_cancel_prompt(&mut e), &"cancel idle prompt");

    // regressed clock / stale verdict: no token
    bio_begin_prompt(&mut e, &"pay", BIO_STRENGTH_STRONG, 1000);
    check_int(c, bio_prompt_result(&mut e, BIO_OUTCOME_SUCCESS,
        5), 0, &"time-travel verdict no token");
    bio_begin_prompt(&mut e, &"pay", BIO_STRENGTH_STRONG, 1000);
    check_int(c, bio_prompt_result(&mut e, BIO_OUTCOME_SUCCESS,
        1000 + BIO_PROMPT_TIMEOUT_SECONDS + 1), 0,
        &"stale verdict no token");

    // token expiry boundary is one convention everywhere:
    // valid through expires_at, dead after it.
    bio_begin_prompt(&mut e, &"pay", BIO_STRENGTH_STRONG, 2000);
    let tok = bio_prompt_result(&mut e, BIO_OUTCOME_SUCCESS, 2000);
    check(c, tok > 0, &"token issued");
    let expiry = 2000 + BIO_TOKEN_TTL_SECONDS;
    check(c, bio_token_valid(&e, tok, &"pay", expiry),
        &"valid at expiry");
    check_int(c, bio_live_token_count(&e, expiry), 1,
        &"live at expiry");
    check_int(c, bio_token_remaining(&e, tok, expiry), 0,
        &"remaining 0 at expiry");
    check_int(c, bio_token_remaining_ms(&e, tok, 2000),
        BIO_TOKEN_TTL_SECONDS * 1000, &"remaining ms");
    check(c, !bio_token_valid(&e, tok, &"pay", expiry + 1),
        &"dead after expiry");
    check_int(c, bio_live_token_count(&e, expiry + 1), 0,
        &"not live after expiry");
    check(c, bio_consume_token(&mut e, tok, &"pay", expiry),
        &"spendable at expiry");

    // credential unlock clears lockout and escalation
    var e2 = bio_engine_new();
    bio_report_device(&mut e2, BIO_KIND_FINGERPRINT,
        BIO_STRENGTH_STRONG, true, true, 1, 1);
    var t = 0;
    var round = 0;
    while round < BIO_MAX_ATTEMPTS {
        bio_begin_prompt(&mut e2, &"op", BIO_STRENGTH_STRONG, t);
        bio_prompt_result(&mut e2, BIO_OUTCOME_NOT_RECOGNIZED, t);
        t = t + 1;
        round = round + 1;
    }
    check_int(c, bio_availability(&e2, BIO_STRENGTH_STRONG, t),
        BIO_ERR_LOCKED_OUT, &"locked out at limit");
    bio_credential_unlock(&mut e2);
    check_int(c, bio_availability(&e2, BIO_STRENGTH_STRONG, t),
        BIO_AVAILABLE, &"credential unlock clears lockout");
    check_int(c, bio_attempts_remaining(&e2), BIO_MAX_ATTEMPTS,
        &"credential unlock resets attempts");
    // next lockout starts at base duration again
    bio_begin_prompt(&mut e2, &"op", BIO_STRENGTH_STRONG, t);
    bio_prompt_result(&mut e2, BIO_OUTCOME_LOCKOUT, t);
    check_int(c, bio_lockout_remaining(&e2, t),
        BIO_LOCKOUT_BASE_SECONDS, &"escalation reset by credential");
}

fn photo_checks(c: &mut Counter) -> Unit {
    // EXIF rotation/mirror/point references for Python
    var o = 1;
    while o <= 8 {
        let p = photo_orient_point(o, 4, 3, 1, 2);
        println("REF orient" + to_string(o) + "="
            + to_string(photo_rotation_deg(o)) + ","
            + to_string(photo_is_mirrored(o)) + ","
            + to_string(p[0]) + "," + to_string(p[1]) + ","
            + to_string(p[2]) + "," + to_string(p[3]));
        o = o + 1;
    }
    check_int(c, photo_rotation_deg(5), 270, &"rotation 5");
    check_int(c, photo_rotation_deg(7), 90, &"rotation 7");
    // inverse round-trips every point of a 5x4 image, all
    // orientations
    var round_trips = 0;
    o = 1;
    while o <= 8 {
        var y = 0;
        while y < 4 {
            var x = 0;
            while x < 5 {
                let d = photo_orient_point(o, 5, 4, x, y);
                let back = photo_orient_inverse_point(o, 5, 4,
                                                      d[0], d[1]);
                if back.len() == 2 && back[0] == x
                    && back[1] == y {
                    round_trips = round_trips + 1;
                }
                x = x + 1;
            }
            y = y + 1;
        }
        o = o + 1;
    }
    check_int(c, round_trips, 8 * 5 * 4, &"orient round trips");
    check_int(c, photo_orient_inverse_point(6, 5, 4, 4, 0).len(),
        0, &"inverse rejects out-of-display point");
    check_int(c, photo_orient_inverse_point(9, 5, 4, 0, 0).len(),
        0, &"inverse rejects bad orientation");

    // validation
    check(c, !photo_is_valid(&photo_meta_new(&"b", 10, 10, 1, 1,
        0, 0, &"", [])), &"zero bytes invalid");
    check(c, !photo_is_valid(&photo_meta_new(&"b",
        PHOTO_MAX_DIMENSION + 1, 10, 1, 1, 10, 0, &"", [])),
        &"absurd dimension invalid");
    let tagged = photo_meta_new(&"b", 10, 10, 1, 1, 10, 0, &"",
        ["trip", " ", "trip", "family"]);
    check_int(c, tagged.tags.len(), 2, &"tags normalised");
    check(c, !photo_has_tag(&tagged, &" "), &"blank tag no match");

    // estimate floor + monotonicity
    check_int(c, photo_estimate_bytes(1, 1, PHOTO_FORMAT_JPEG, 50),
        1, &"estimate never zero");
    check(c, photo_estimate_bytes(100, 100, PHOTO_FORMAT_JPEG, 90)
        > photo_estimate_bytes(100, 100, PHOTO_FORMAT_JPEG, 10),
        &"estimate monotone in quality");
    check_int(c, photo_estimate_bytes(100000000, 100000000,
        PHOTO_FORMAT_RAW, 100), 0 - 1, &"estimate overflow refused");

    // fit planning references for Python
    let f1 = photo_fit_size(4032, 3024, 800, 800, false);
    let f2 = photo_fit_size(1000, 333, 100, 100, false);
    let f3 = photo_fit_size(333, 1000, 100, 100, true);
    println("REF fit=" + to_string(f1.width) + "x"
        + to_string(f1.height) + "," + to_string(f2.width) + "x"
        + to_string(f2.height) + "," + to_string(f3.width) + "x"
        + to_string(f3.height));
    check_int(c, photo_fit_size(1000000000, 10, 10, 10,
        false).width, 0, &"fit overflow refused");

    // access rules: no access = no selection
    var lib = photo_library_new(PHOTO_ACCESS_FULL);
    check_int(c, photo_add(&mut lib, photo_meta_new(&"a", 100, 80,
        PHOTO_FORMAT_JPEG, 1, 1000, 10, &"h1", [])), PHOTO_OK,
        &"add a");
    photo_library_set_access(&mut lib, PHOTO_ACCESS_NONE);
    var sel = photo_selection_new(5);
    check_int(c, photo_select(&mut sel, &lib, &"a"), PHOTO_DENIED,
        &"select denied with no access");
    photo_library_set_access(&mut lib, PHOTO_ACCESS_LIMITED);
    check_int(c, photo_select(&mut sel, &lib, &"a"), PHOTO_OK,
        &"select ok with limited access");

    // picker: broken adapter reports are invalid, never success
    check_int(c, photo_picker_finish(99, PHOTO_OK, 2, 5).outcome,
        PHOTO_INVALID, &"picker access 99 invalid");
    check_int(c, photo_picker_finish(0 - 1, PHOTO_OK, 2, 5).outcome,
        PHOTO_INVALID, &"picker access -1 invalid");
    check_int(c, photo_picker_finish(PHOTO_ACCESS_FULL,
        PHOTO_CANCELLED, 0 - 1, 5).outcome, PHOTO_INVALID,
        &"picker negative picks invalid");

    // luma references for Python (bytes 0,8,9,100,246,247,255,128)
    var gray = "";
    gray = gray + byte_string(0) + byte_string(8)
        + byte_string(9) + byte_string(100)
        + byte_string(246) + byte_string(247)
        + byte_string(255) + byte_string(128);
    let hist = photo_luma_histogram(&gray);
    var hist_str = "";
    var i = 0;
    while i < 16 {
        if i > 0 { hist_str = hist_str + ","; }
        hist_str = hist_str + to_string(hist[i]);
        i = i + 1;
    }
    println("REF hist=" + hist_str);
    println("REF mean_luma=" + to_string(photo_mean_luma(&gray)));
    let clip = photo_clipping_milli(&gray);
    println("REF clip=" + to_string(clip[0]) + ","
        + to_string(clip[1]));
}

fn msess_checks(c: &mut Counter) -> Unit {
    // crossfade references for Python
    var p = 0;
    while p <= 1000 {
        let g = msess_crossfade_gains_milli(p);
        println("REF xfade" + to_string(p) + "="
            + to_string(g[0]) + "," + to_string(g[1]));
        p = p + 250;
    }

    // sub-ms tick fractions accumulate exactly
    var s = msess_new();
    msess_add_item(&mut s, 1, &"x", &"a", 60000);
    msess_prepare(&mut s);
    msess_set_speed(&mut s, 250);
    msess_play(&mut s);
    var i = 0;
    while i < 1000 { msess_tick(&mut s, 1); i = i + 1; }
    check_int(c, s.position_ms, 250, &"1000x1ms at 0.25x = 250ms");
    i = 0;
    while i < 3 { msess_tick(&mut s, 1); i = i + 1; }
    check_int(c, s.position_ms, 250, &"fraction carried, not lost");
    msess_tick(&mut s, 1);
    check_int(c, s.position_ms, 251, &"fourth 1ms tick lands");

    // repeat-all huge tick completes the exact count
    var r = msess_new();
    msess_add_item(&mut r, 1, &"a", &"x", 10);
    msess_add_item(&mut r, 2, &"b", &"x", 10);
    msess_prepare(&mut r);
    msess_set_repeat(&mut r, MSESS_REPEAT_ALL);
    msess_play(&mut r);
    msess_tick(&mut r, 1000000);
    check_int(c, r.completed_items, 100000,
        &"repeat-all exact completions");
    check_int(c, r.position_ms, 0, &"repeat-all lands on boundary");
    println("REF repeat_all_completed="
        + to_string(r.completed_items));
    // repeat-all with a mid-item start and uneven durations
    var r2 = msess_new();
    msess_add_item(&mut r2, 1, &"a", &"x", 30);
    msess_add_item(&mut r2, 2, &"b", &"x", 70);
    msess_prepare(&mut r2);
    msess_set_repeat(&mut r2, MSESS_REPEAT_ALL);
    msess_play(&mut r2);
    msess_tick(&mut r2, 100000 + 45);
    // 45ms into cycle 1001: item a done, 15ms into b... total
    // elapsed 100045 = 1000 cycles (100000) + 45
    check_int(c, r2.completed_items, 2001,
        &"repeat-all uneven completions");
    check_int(c, r2.current, 1, &"repeat-all uneven current");
    check_int(c, r2.position_ms, 15, &"repeat-all uneven position");

    // nested interruptions upgrade to the strongest kind
    var q = msess_new();
    msess_add_item(&mut q, 1, &"one", &"a", 60000);
    msess_prepare(&mut q);
    msess_play(&mut q);
    msess_interrupt_begin(&mut q, MSESS_INTERRUPT_DUCK);
    check_int(c, q.state, MSESS_PLAYING, &"duck keeps playing");
    msess_set_volume(&mut q, 4);
    check_int(c, msess_effective_volume(&q), 1,
        &"duck rounds, never silently mutes");
    msess_interrupt_begin(&mut q, MSESS_INTERRUPT_TRANSIENT);
    check_int(c, q.state, MSESS_PAUSED,
        &"transient during duck pauses");
    msess_interrupt_end(&mut q);
    check_int(c, q.state, MSESS_PAUSED, &"still nested, still paused");
    msess_interrupt_end(&mut q);
    check_int(c, q.state, MSESS_PLAYING,
        &"transient upgrade auto-resumes");
    // transient then permanent: no auto-resume
    msess_interrupt_begin(&mut q, MSESS_INTERRUPT_TRANSIENT);
    msess_interrupt_begin(&mut q, MSESS_INTERRUPT_PERMANENT);
    msess_interrupt_end(&mut q);
    msess_interrupt_end(&mut q);
    check_int(c, q.state, MSESS_PAUSED,
        &"permanent upgrade never auto-resumes");

    // remove current while ENDED lands in PREPARED
    var e = msess_new();
    msess_add_item(&mut e, 1, &"one", &"a", 1000);
    msess_add_item(&mut e, 2, &"two", &"a", 1000);
    msess_prepare(&mut e);
    msess_play(&mut e);
    msess_tick(&mut e, 2000);
    check_int(c, e.state, MSESS_ENDED, &"queue ended");
    msess_remove_item(&mut e, 2);
    check_int(c, e.state, MSESS_PREPARED,
        &"remove ended current -> prepared");
    check_int(c, e.current, 0, &"remove ended current index");

    // clear queue is a full reset
    msess_fail(&mut e, 42);
    msess_clear_queue(&mut e);
    check_int(c, e.state, MSESS_IDLE, &"clear -> idle");
    check_int(c, e.error_code, 0, &"clear drops stale error");
    var f = msess_new();
    msess_add_item(&mut f, 1, &"one", &"a", 1000);
    check(c, !msess_fail(&mut f, 0), &"fail without code refused");
    check_int(c, f.state, MSESS_IDLE, &"refused fail keeps state");

    // move item preserves current identity and shuffle order
    var m = msess_new();
    msess_add_item(&mut m, 1, &"one", &"a", 1000);
    msess_add_item(&mut m, 2, &"two", &"a", 1000);
    msess_add_item(&mut m, 3, &"three", &"a", 1000);
    msess_add_item(&mut m, 4, &"four", &"a", 1000);
    msess_prepare(&mut m);
    msess_select(&mut m, 3);
    msess_set_shuffle(&mut m, true, 7);
    check(c, msess_move_item(&mut m, 1, 3), &"move 1 to end");
    check_int(c, m.queue[3].id, 1, &"moved item at end");
    check_int(c, m.queue[m.current].id, 3,
        &"current identity preserved by move");
    check_int(c, m.shuffle_order.len(), 4, &"shuffle order kept");
    var seen = 0;
    i = 0;
    while i < 4 {
        var j = 0;
        while j < 4 {
            if m.shuffle_order[j] == i { seen = seen + 1; }
            j = j + 1;
        }
        i = i + 1;
    }
    check_int(c, seen, 4, &"shuffle still a permutation");
    check(c, !msess_move_item(&mut m, 99, 0), &"move unknown refused");
    check(c, !msess_move_item(&mut m, 1, 9), &"move out of range refused");

    // lock view agrees with next/previous under shuffle:
    // find a seed whose shuffle ends on a non-last index
    var seed = 1;
    var found = false;
    while seed < 200 && !found {
        var sh = msess_new();
        msess_add_item(&mut sh, 1, &"one", &"a", 60000);
        msess_add_item(&mut sh, 2, &"two", &"a", 60000);
        msess_add_item(&mut sh, 3, &"three", &"a", 60000);
        msess_prepare(&mut sh);
        msess_play(&mut sh);
        msess_set_shuffle(&mut sh, true, seed);
        msess_next(&mut sh);
        msess_next(&mut sh);
        if sh.current != 2 {
            found = true;
            let lv = msess_lock_view(&sh);
            check(c, !lv.can_next,
                &"lock can_next false at shuffle end");
            check(c, !msess_next(&mut sh),
                &"next refused at shuffle end");
            check(c, lv.can_previous,
                &"lock can_previous true at shuffle end");
        }
        seed = seed + 1;
    }
    check(c, found, &"shuffle-end seed found");

    // items added during shuffle join after the current item
    var ad = msess_new();
    msess_add_item(&mut ad, 1, &"one", &"a", 1000);
    msess_add_item(&mut ad, 2, &"two", &"a", 1000);
    msess_add_item(&mut ad, 3, &"three", &"a", 1000);
    msess_prepare(&mut ad);
    msess_play(&mut ad);
    msess_set_shuffle(&mut ad, true, 42);
    msess_add_item(&mut ad, 4, &"four", &"a", 1000);
    check_int(c, ad.shuffle_order.len(), 4, &"shuffle grew");
    check_int(c, ad.shuffle_order[0], ad.current,
        &"current still first in shuffle");
}

fn outside_trial(c: &mut Counter) -> Unit {
    // A developer flow: limited photo access, pick + select,
    // biometric-gated share, media session with an interruption.
    var lib = photo_library_new(PHOTO_ACCESS_LIMITED);
    photo_add(&mut lib, photo_meta_new(&"img1", 4032, 3024,
        PHOTO_FORMAT_JPEG, 6, 3500000, 1000, &"hash-1", ["trip"]));
    photo_add(&mut lib, photo_meta_new(&"img2", 1920, 1080,
        PHOTO_FORMAT_HEIC, 1, 900000, 2000, &"hash-2", []));
    let picked = photo_picker_finish(PHOTO_ACCESS_LIMITED,
                                     PHOTO_OK, 1, 10);
    check_int(c, picked.outcome, PHOTO_OK, &"trial picker ok");
    var sel = photo_selection_new(10);
    check_int(c, photo_select(&mut sel, &lib, &"img1"), PHOTO_OK,
        &"trial select");
    let thumb = photo_thumbnail_size(&lib.photos[0], 800, 800);
    check_int(c, thumb.width, 600, &"trial thumb w");
    check_int(c, thumb.height, 800, &"trial thumb h");

    var bio = bio_engine_new();
    bio_report_device(&mut bio, BIO_KIND_FINGERPRINT,
        BIO_STRENGTH_STRONG, true, true, 2, 3);
    check_int(c, bio_begin_prompt(&mut bio, &"share-photos",
        BIO_STRENGTH_STRONG, 5000), BIO_AVAILABLE, &"trial prompt");
    let token = bio_prompt_result(&mut bio, BIO_OUTCOME_SUCCESS,
                                  5001);
    check(c, bio_consume_token(&mut bio, token, &"share-photos",
        5002), &"trial token spends once");
    check(c, !bio_consume_token(&mut bio, token, &"share-photos",
        5003), &"trial token cannot replay");

    var s = msess_new();
    msess_add_item(&mut s, 1, &"Song One", &"Artist", 180000);
    msess_add_item(&mut s, 2, &"Song Two", &"Artist", 200000);
    msess_prepare(&mut s);
    msess_remote_command(&mut s, MSESS_CMD_PLAY);
    msess_tick(&mut s, 30000);
    msess_interrupt_begin(&mut s, MSESS_INTERRUPT_DUCK);
    msess_interrupt_begin(&mut s, MSESS_INTERRUPT_TRANSIENT);
    check_int(c, s.state, MSESS_PAUSED, &"trial call pauses music");
    msess_interrupt_end(&mut s);
    msess_interrupt_end(&mut s);
    check_int(c, s.state, MSESS_PLAYING, &"trial music resumes");
    msess_set_hide_metadata(&mut s, true);
    let view = msess_lock_view(&s);
    check(c, view.visible && view.title == "Media",
        &"trial lock view hides metadata");
    println("outside trial ok");
}

fn main() -> Int {
    var c = Counter { passed: 0 };
    bio_checks(&mut c);
    photo_checks(&mut c);
    msess_checks(&mut c);
    outside_trial(&mut c);
    println("checks passed: " + to_string(c.passed));
    return 0;
}
'''


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-3000:])
        print(r.stderr[-3000:])
        sys.exit(1)
    return r.stdout


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env)

    probe = ROOT / ".deepen9_probe.yev"
    try:
        probe.write_text(YEV_PROGRAM)
        with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
            exe = Path(td) / "deepen9"
            run([str(YEVC), "build", str(probe), "-o", str(exe)],
                cwd=ROOT)
            out = run([str(exe)])
    finally:
        probe.unlink(missing_ok=True)
    print(out)
    assert "FAIL:" not in out, "YEV checks failed"
    assert "outside trial ok" in out
    yev_checks = int(out.split("checks passed:")[1].split()[0])
    assert yev_checks >= 80, yev_checks

    refs = {}
    for line in out.splitlines():
        if line.startswith("REF "):
            k, _, v = line[4:].partition("=")
            refs[k] = v
    ref_count = 0

    # --- lockout escalation: 0 for n<=0, else min(30*2^(n-1), 1800)
    for n in range(9):
        want = 0 if n == 0 else min(30 * 2 ** (n - 1), 1800)
        assert int(refs[f"lockout{n}"]) == want, (n, refs)
        ref_count += 1

    # --- EXIF orientation: independent transform from the EXIF
    # definition (mirror horizontal first if mirrored, then
    # rotate clockwise). Stored 4x3, point (1,2).
    def orient_ref(orientation, w, h, x, y):
        mirrored = orientation in (2, 4, 5, 7)
        deg = {1: 0, 2: 0, 3: 180, 4: 180,
               5: 270, 6: 90, 7: 90, 8: 270}[orientation]
        if mirrored:
            x = w - 1 - x
        if deg == 0:
            return deg, mirrored, x, y, w, h
        if deg == 180:
            return deg, mirrored, w - 1 - x, h - 1 - y, w, h
        if deg == 90:  # clockwise: (x,y) -> (h-1-y, x)
            return deg, mirrored, h - 1 - y, x, h, w
        # 270 clockwise: (x,y) -> (y, w-1-x)
        return deg, mirrored, y, w - 1 - x, h, w

    for o in range(1, 9):
        deg, mirrored, dx, dy, dw, dh = orient_ref(o, 4, 3, 1, 2)
        want = f"{deg},{str(mirrored).lower()},{dx},{dy},{dw},{dh}"
        assert refs[f"orient{o}"] == want, (o, refs[f"orient{o}"], want)
        ref_count += 1

    # --- fit planning vs exact fractions (floor, inside box)
    def fit_ref(w, h, mw, mh, upscale):
        if not upscale and w <= mw and h <= mh:
            return w, h
        scale = min(Fraction(mw, w), Fraction(mh, h))
        return max(1, int(w * scale)), max(1, int(h * scale))

    want_fit = ",".join(
        f"{a}x{b}" for a, b in [
            fit_ref(4032, 3024, 800, 800, False),
            fit_ref(1000, 333, 100, 100, False),
            fit_ref(333, 1000, 100, 100, True),
        ])
    assert refs["fit"] == want_fit, (refs["fit"], want_fit)
    ref_count += 1

    # --- luma statistics on the same bytes
    gray = bytes([0, 8, 9, 100, 246, 247, 255, 128])
    hist = [0] * 16
    for b in gray:
        hist[b // 16] += 1
    assert refs["hist"] == ",".join(map(str, hist)), refs["hist"]
    assert int(refs["mean_luma"]) == sum(gray) // len(gray)
    black = sum(1 for b in gray if b <= 8) * 1000 // len(gray)
    white = sum(1 for b in gray if b >= 247) * 1000 // len(gray)
    assert refs["clip"] == f"{black},{white}", refs["clip"]
    ref_count += 3

    # --- equal-power crossfade vs math.cos/sin
    for p in range(0, 1001, 250):
        angle = p / 1000 * math.pi / 2
        want_out = round(math.cos(angle) * 1000)
        want_in = round(math.sin(angle) * 1000)
        got_out, got_in = map(int, refs[f"xfade{p}"].split(","))
        assert abs(got_out - want_out) <= 1, (p, got_out, want_out)
        assert abs(got_in - want_in) <= 1, (p, got_in, want_in)
        # constant power
        assert abs(got_out ** 2 + got_in ** 2 - 1000 ** 2) < 3000
        ref_count += 1

    # --- repeat-all tick arithmetic
    assert int(refs["repeat_all_completed"]) == 1000000 // 10
    ref_count += 1

    print(f"yev checks: {yev_checks}, python REF verifications: "
          f"{ref_count}")
    print("CHECK DEEPEN9 ENGINES PASSED")


if __name__ == "__main__":
    main()
