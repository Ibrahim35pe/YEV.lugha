#!/usr/bin/env python3
"""Closure56-b: std libraries completeness/quality pass.

Audit areas deliberately different from batches 48-55
(gfx/mobile_ui text; glob/ini/validation/url/datetime/
markdown; observability/animation/resource/audio/vision/
ai; websocket/zip/http/smtp/json; server/random/testkit/
proptest/graphics3d/ml; geo/regex_bytes/bluetooth_nfc/
video; csv/toml/yaml/xml/encoding/decimal/diff/template/
time/sort/text/localization/mqtt/math; accessibility/
collections/compiler_runtime/concurrent/debugger/
generator/hot_reload/state/sort_parallel/backoff):
contacts_calendar, location (GPX import), gpu, haptics,
game, kv, core, io paths, biometric, media_session,
sensors and maps, checked against Python oracles
(datetime weekday, pathlib PurePosixPath parent, slippy-map
tile edges) and the units' own documented contracts. Each
candidate was verified in code and by running it before
any fix. Additions only, no new units:

1. contacts_calendar: cc_event_add subtracted end-start
   before the sane-range check, so INT_MIN..INT_MAX
   trapped instead of being refused; cc_weekday added 3
   before reducing (trap at INT_MAX); cc_civil_from_days
   trapped on the +719468 shift; a far-future occurrence
   window overflowed n * step. Range check first, reduce
   first, clamp/saturate.
2. location: GPX import accepted <ele>999999</ele> (a fix
   loc_fix_is_valid rejects, so re-export returned ""),
   junk after the elevation number, "<trkptfoo" as a
   track point and "xlat=" as lat. All refused now;
   imported fixes satisfy loc_fix_is_valid. Also
   loc_fix_decision overflowed on an invalid current fix,
   loc_format_micro_deg trapped on INT_MIN, loc_age_ms /
   loc_next_due_ms trapped at clock extremes, and
   infinite displacement / geofence radius passed
   validation.
3. gpu: gpu_quality_step multiplied a huge EMA by 5 at
   quality 0 (trap), gpu_scaled_dimension multiplied
   pixels by 1000 (trap), unknown tiers counted down
   from 999 and gpu_tier_failed shifted by a forged tier.
4. haptics: hap_pattern_active_ms did not saturate like
   total_ms, total_ms trapped downward, pattern_repeat
   multiplied segments by INT_MAX, and playing/deciding
   at INT_MAX trapped on now - last_play / now + total.
5. game: game_rand_range trapped on INT_MIN..INT_MAX and
   a 32-bit draw could never reach the upper part of a
   wider range (narrow-range sequence unchanged);
   healing at INT_MAX hp, score at INT_MAX, and a
   negative-radius circle inventing overlap.
6. kv: kv_int_strict_ok blessed INT_MIN and long digit
   runs that kv_parse_int_strict then trapped on;
   kv_cache_expiry computed now + INT_MIN for no-expiry.
7. core: a forged Any map whose keys outnumber its items
   trapped any_map_get and lied in any_map_len/has.
8. io: path_parent("//a") gave "/" instead of the POSIX
   "//" root pathlib keeps.
9. biometric: token expiry / lockout trapped near
   INT_MAX, a token was spendable before it was issued,
   and remaining-ms multiplied far-future seconds.
10. media_session: repeat-all cycle sum trapped on two
    INT_MAX durations; progress could exceed 1000 or go
    negative for a forged position.
11. sensors: sens_median3 silently returned a sample for
    NaN input instead of propagating NaN like
    sens_median_of.
12. maps: maps_fit_zoom doubled an INT_MAX padding.

Checks: fixes present in source, 118 std units with
example + doc page each, and a probe program exercising
each fix (plus tile-edge/median/GPX-roundtrip behaviour
found correct) compiles and prints the exact expected
output (yevc in target/, ../yev/target/, or PATH; static
checks still run without it).
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


def has(path, *needles):
    text = (ROOT / path).read_text()
    return all(n in text for n in needles)


for unit in ("contacts_calendar", "location", "gpu",
             "haptics", "game", "kv", "core", "io",
             "biometric", "media_session", "sensors",
             "maps"):
    check("closure56-b fix in " + unit,
          has("std/%s.yev" % unit, "closure56-b"))

std = sorted((ROOT / "std").glob("*.yev"))
check("118 std units", len(std) == 118)
check("every unit has example + doc page",
      all((ROOT / "examples/std" / (p.stem + ".yev")).exists()
          and (ROOT / "docs/std" / (p.stem + ".md")).exists()
          for p in std))

PROBE = """
import "{root}/std/contacts_calendar.yev";
import "{root}/std/location.yev";
import "{root}/std/gpu.yev";
import "{root}/std/haptics.yev";
import "{root}/std/game.yev";
import "{root}/std/kv.yev";
import "{root}/std/core.yev";
import "{root}/std/io.yev";
import "{root}/std/biometric.yev";
import "{root}/std/media_session.yev";
import "{root}/std/sensors.yev";
import "{root}/std/maps.yev";
fn main() -> Int {{
    let minv = 0 - 9223372036854775807 - 1;
    let maxv = 9223372036854775807;
    var cal = cc_calendar_new();
    println("cc_add_extreme=" + to_string(cc_event_add(
        &mut cal, &"x", minv, maxv, 0, 0, 1, 0, 0)));
    let daily = cc_event_add(&mut cal, &"d", 0, 60, 0,
                             CC_RECUR_DAILY, 1, 0, 0);
    println("cc_daily_id=" + to_string(daily)
        + " occ_far=" + to_string(cc_event_occurrences(
            &cal.events[0], maxv - 1000, maxv).len())
        + " occ_near=" + to_string(cc_event_occurrences(
            &cal.events[0], 0, 4320).len()));
    println("cc_weekday_max=" + to_string(cc_weekday(maxv))
        + " weekday_epoch=" + to_string(cc_weekday(0))
        + " weekday_2026_12_25=" + to_string(cc_weekday(
            cc_days_from_civil(2026, 12, 25))));
    println("cc_civil_max_year=" + to_string(
        cc_civil_from_days(maxv).year > 0));
    let gpx_bad_ele = loc_track_from_gpx(
        &"<trkpt lat=\\"30\\" lon=\\"31\\"><ele>999999</ele></trkpt>");
    let gpx_junk_ele = loc_track_from_gpx(
        &"<trkpt lat=\\"30\\" lon=\\"31\\"><ele>12abc</ele></trkpt>");
    let gpx_foo = loc_track_from_gpx(
        &"<trkptfoo lat=\\"30\\" lon=\\"31\\"/>");
    let gpx_xlat = loc_track_from_gpx(
        &"<trkpt xlat=\\"30\\" lon=\\"31\\"></trkpt>");
    println("gpx_refused=" + to_string(gpx_bad_ele.ok)
        + "/" + to_string(gpx_junk_ele.ok)
        + "/" + to_string(gpx_foo.ok)
        + "/" + to_string(gpx_xlat.ok));
    let gpx_good = loc_track_from_gpx(
        &"<gpx><trk><trkseg><trkpt lat=\\"30.5\\" lon=\\"31.25\\"><ele> 100 </ele></trkpt></trkseg></trk></gpx>");
    println("gpx_good=" + to_string(gpx_good.ok)
        + " valid=" + to_string(
            loc_fix_is_valid(&gpx_good.fixes[0]))
        + " reexport=" + to_string(
            loc_track_to_gpx(&gpx_good.fixes, &"t").len() > 0));
    println("micro_min=" + loc_format_micro_deg(minv)
        + " micro_plain=" + loc_format_micro_deg(0 - 1500000));
    let cand = loc_fix_new(30.0, 31.0, 10.0, 0.0, false,
                           0.0 - 1.0, 0.0 - 1.0, maxv,
                           LOC_PROVIDER_GPS, false);
    let cur = loc_fix_new(30.0, 31.0, 10.0, 0.0, false,
                          0.0 - 1.0, 0.0 - 1.0, 0 - 100,
                          LOC_PROVIDER_GPS, false);
    println("loc_decision_invalid_current=" + to_string(
        loc_fix_decision(&cand, &cur, true, maxv, 0, false)));
    let req_inf = loc_request_new(1000, 0, 1.0 / 0.0,
                                  LOC_PRIORITY_BALANCED, 0);
    let geo_inf = loc_geofence_new(&"g", 30.0, 31.0,
                                   1.0 / 0.0, 0.0, 0);
    println("loc_inf_valid=" + to_string(
        loc_request_is_valid(&req_inf)) + "/"
        + to_string(loc_geofence_is_valid(&geo_inf)));
    var delivery = loc_delivery_new();
    delivery.has_last = true;
    delivery.last_time_ms = maxv;
    let req = loc_request_new(1000, 0, 0.0,
                              LOC_PRIORITY_BALANCED, 0);
    println("loc_next_due_max=" + to_string(
        loc_next_due_ms(&req, &delivery)));
    println("gpu_step_huge_ema=" + to_string(
        gpu_quality_step(0, 3, maxv, 60, 0, false, 999))
        + " step_up=" + to_string(
            gpu_quality_step(0, 3, 1000, 60, 0, false, 999))
        + " scaled_max=" + to_string(
            gpu_scaled_dimension(maxv, 3))
        + " scaled_plain=" + to_string(
            gpu_scaled_dimension(1920, 2))
        + " fallback_999=" + to_string(gpu_fallback_next(999)));
    var hap = hap_pattern_new(&"x");
    hap_pattern_add(&mut hap, maxv, 50, 50);
    hap_pattern_add(&mut hap, maxv, 50, 50);
    var hap_neg = hap_pattern_new(&"y");
    hap_pattern_add(&mut hap_neg, minv, 50, 50);
    hap_pattern_add(&mut hap_neg, minv, 50, 50);
    println("hap_active_max=" + to_string(
        hap_pattern_active_ms(&hap))
        + " total_min=" + to_string(
            hap_pattern_total_ms(&hap_neg))
        + " repeat_huge=" + to_string(hap_pattern_repeat(
            &hap_preset(&"double-tap"), maxv, 0).segments.len())
        + " preset_total=" + to_string(
            hap_pattern_total_ms(&hap_preset(&"tap"))));
    var engine = hap_engine_new();
    hap_report_hardware(&mut engine, true, true);
    println("hap_decide_max=" + to_string(hap_decide(
        &engine, &hap_preset(&"tap"),
        HAP_CATEGORY_FEEDBACK, maxv)));
    var world = game_world_new(100.0, 100.0);
    game_world_seed(&mut world, 42);
    let wide = game_rand_range(&mut world, minv, maxv);
    println("game_wide_in_range=" + to_string(
        wide >= minv && wide < maxv));
    var w1 = game_world_new(100.0, 100.0);
    var w2 = game_world_new(100.0, 100.0);
    game_world_seed(&mut w1, 7);
    game_world_seed(&mut w2, 7);
    let roll1 = game_rand_range(&mut w1, 0, 1000000);
    println("game_narrow_deterministic=" + to_string(
        roll1 == game_rand_range(&mut w2, 0, 1000000)
        && roll1 >= 0 && roll1 < 1000000));
    let hero = game_spawn(&mut world, 1, 0.0, 0.0, 0.0,
                          0.0, 1.0, 1.0, maxv);
    println("game_heal_max=" + to_string(
        game_damage(&mut world, hero, 0 - 1))
        + " circle_neg=" + to_string(game_circle_overlap(
            0.0, 0.0, 0.0 - 5.0, 3.0, 0.0, 0.0))
        + " circle_plain=" + to_string(game_circle_overlap(
            0.0, 0.0, 2.0, 3.0, 0.0, 2.0)));
    world.score = maxv;
    println("game_score_max=" + to_string(
        game_add_score(&mut world, 1)));
    println("kv_parse_min=" + to_string(
        kv_int_strict_ok(&"-9223372036854775808")) + "/"
        + to_string(kv_parse_int_strict(
            &"-9223372036854775808"))
        + " ok_huge=" + to_string(kv_int_strict_ok(
            &"99999999999999999999999"))
        + " expiry_neg=" + to_string(
            kv_cache_expiry(minv, 0 - 1)));
    var forged = any_map(&["a", "b"], &[any_int(1)]);
    forged.keys.push("c");
    var forged_get = "none";
    match any_map_get(&forged, &"c") {{
        Some(v) => {{ forged_get = "some"; }},
        None => {{ forged_get = "none"; }},
    }};
    println("any_forged_get=" + forged_get
        + " len=" + to_string(any_map_len(&forged))
        + " has_c=" + to_string(any_map_has(&forged, &"c"))
        + " has_a=" + to_string(any_map_has(&forged, &"a")));
    var parent_dslash = "none";
    match path_parent(&path_new(&"//a")) {{
        Some(p) => {{ parent_dslash = path_text(&p); }},
        None => {{ parent_dslash = "none"; }},
    }};
    var parent_plain = "none";
    match path_parent(&path_new(&"/a/b")) {{
        Some(p) => {{ parent_plain = path_text(&p); }},
        None => {{ parent_plain = "none"; }},
    }};
    println("io_parent=" + parent_dslash + "/" + parent_plain);
    var bio = bio_engine_new();
    bio_report_device(&mut bio, BIO_KIND_FINGERPRINT,
                      BIO_STRENGTH_STRONG, true, true, 1, 1);
    bio_begin_prompt(&mut bio, &"unlock",
                     BIO_STRENGTH_STRONG, maxv - 10);
    let bio_tok = bio_prompt_result(
        &mut bio, BIO_OUTCOME_SUCCESS, maxv - 10);
    println("bio_token_at_max=" + to_string(bio_tok)
        + " valid_before_issue=" + to_string(
            bio_token_valid(&bio, bio_tok, &"unlock", 0))
        + " remaining_ms=" + to_string(
            bio_token_remaining_ms(&bio, bio_tok, minv)));
    var sess = msess_new();
    msess_add_item(&mut sess, 1, &"a", &"", maxv);
    msess_add_item(&mut sess, 2, &"b", &"", maxv);
    msess_set_repeat(&mut sess, MSESS_REPEAT_ALL);
    msess_prepare(&mut sess);
    msess_play(&mut sess);
    msess_seek(&mut sess, maxv - 1);
    println("msess_tick_huge=" + to_string(
        msess_tick(&mut sess, 10))
        + " pos=" + to_string(sess.position_ms)
        + " cur=" + to_string(sess.current)
        + " progress=" + to_string(msess_progress_milli(&sess)));
    println("sens_median_nan=" + to_string(
        sens_median3(0.0 / 0.0, 1.0, 2.0))
        + " median_plain=" + to_string(
            sens_median3(1.0, 100.0, 2.0)));
    println("maps_padding_huge=" + to_string(maps_fit_zoom(
        30.0, 30.01, 31.0, 31.1, 1000, 1000, maxv))
        + " tile_x_180=" + to_string(maps_tile_x(180.0, 2))
        + " tile_x_neg180=" + to_string(
            maps_tile_x(0.0 - 180.0, 2))
        + " tile_y_top=" + to_string(
            maps_tile_y(85.05112878, 2))
        + " tile_y_bottom=" + to_string(
            maps_tile_y(0.0 - 85.05112878, 2)));
    return 0;
}}
"""

EXPECTED = [
    "cc_add_extreme=-6",
    "cc_daily_id=1 occ_far=0 occ_near=3",
    "cc_weekday_max=3 weekday_epoch=3 weekday_2026_12_25=4",
    "cc_civil_max_year=true",
    "gpx_refused=false/false/false/false",
    "gpx_good=true valid=true reexport=true",
    "micro_min=-9223372036854.775808 micro_plain=-1.500000",
    "loc_decision_invalid_current=1",
    "loc_inf_valid=false/false",
    "loc_next_due_max=9223372036854775807",
    "gpu_step_huge_ema=0 step_up=1 scaled_max=9223372036854775807 scaled_plain=1632 fallback_999=0",
    "hap_active_max=9223372036854775807 total_min=-9223372036854775808 repeat_huge=0 preset_total=30",
    "hap_decide_max=0",
    "game_wide_in_range=true",
    "game_narrow_deterministic=true",
    "game_heal_max=9223372036854775807 circle_neg=false circle_plain=true",
    "game_score_max=9223372036854775807",
    "kv_parse_min=true/-9223372036854775808 ok_huge=false expiry_neg=-1",
    "any_forged_get=none len=1 has_c=false has_a=true",
    "io_parent=////a",
    "bio_token_at_max=1 valid_before_issue=false remaining_ms=0",
    "msess_tick_huge=true pos=9 cur=1 progress=0",
    "sens_median_nan=NaN median_plain=2",
    "maps_padding_huge=-1 tile_x_180=3 tile_x_neg180=0 tile_y_top=0 tile_y_bottom=3",
]

yevc = None
for cand in (ROOT / "target/release/yevc",
             ROOT / "target/debug/yevc",
             ROOT.parent / "yev/target/release/yevc",
             ROOT.parent / "yev/target/debug/yevc"):
    if cand.exists() and os.access(cand, os.X_OK):
        yevc = str(cand)
        break
if yevc is None:
    yevc = shutil.which("yevc")

if yevc is None:
    print("skip - no yevc binary found for probe run")
else:
    with tempfile.TemporaryDirectory() as td:
        probe = pathlib.Path(td) / "probe56b.yev"
        probe.write_text(PROBE.format(root=ROOT))
        r = subprocess.run([yevc, "run", str(probe)],
                           capture_output=True, text=True,
                           timeout=300)
        got = r.stdout.rstrip("\n").splitlines()
        check("probe compiles and runs", r.returncode == 0)
        if got != EXPECTED:
            print("expected:", EXPECTED)
            print("got:     ", got)
            print("stderr:  ", r.stderr[:500])
        check("probe output exact (%d lines)" % len(EXPECTED),
              got == EXPECTED)

print("failures:", len(fails))
sys.exit(1 if fails else 0)
