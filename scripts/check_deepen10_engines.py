#!/usr/bin/env python3
"""Deepen wave 10 engines check: camera + location + haptics.

Full-document standard: every requirement of both spec
documents for these three engines that is closable in this
environment is exercised here; the externally blocked rest
(real Android/iOS adapters, device tests) is enumerated in
docs/deepen10-engines.md, not claimed.

Runs a YEV program (assertions + outside-developer trial) and
verifies reference values independently in Python: haversine /
bearing / midpoint (math), EV / FOV / hyperfocal / DOF (math),
size selection (brute force), waveform amplitude conversion,
orientation table, delivery-state simulation.
"""
import math
import os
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

YEV_PROGRAM = r'''
import "std/camera.yev";
import "std/location.yev";
import "std/haptics.yev";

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
fn near(a: Float, b: Float, eps: Float) -> Bool {
    var d = a - b;
    if d < 0.0 { d = 0.0 - d; }
    return d <= eps;
}
fn fix(lat: Float, lon: Float, acc: Float, t: Int,
       prov: Int) -> LocFix {
    return loc_fix_new(lat, lon, acc, 0.0, false, 0.0 - 1.0,
                       0.0 - 1.0, t, prov, false);
}

fn camera_checks(c: &mut Counter) -> Unit {
    var s = cam_session_new();
    check(c, cam_session_invariant_ok(&s), &"invariant closed");
    cam_add_device(&mut s, cam_device_new(&"back", CAM_LENS_BACK,
        4032, 3024, 60, true, 500, 10000, 0 - 4000, 4000));
    cam_add_device(&mut s, cam_device_new(&"front",
        CAM_LENS_FRONT, 1920, 1080, 30, false, 1000, 2000,
        0 - 1000, 1000));
    check_int(c, cam_lens_count(&s, CAM_LENS_BACK), 1,
              &"lens count");
    // absurd device records refused
    check(c, !cam_add_device(&mut s, cam_device_new(&"huge",
        CAM_LENS_EXTERNAL, 100001, 100, 30, false, 1000, 2000,
        0 - 1000, 1000)), &"absurd sensor refused");
    check(c, !cam_add_device(&mut s, cam_device_new(&"fast",
        CAM_LENS_EXTERNAL, 1920, 1080, 100000, false, 1000,
        2000, 0 - 1000, 1000)), &"absurd fps refused");

    cam_open(&mut s, &"back", true, true);
    cam_configure(&mut s, 1920, 1080, 30, CAM_MODE_PHOTO);
    cam_start_preview(&mut s);
    cam_set_exposure(&mut s, 3500);
    cam_set_zoom(&mut s, 8000);
    // DEFECT: exposure carried unclamped onto narrower device
    check_int(c, cam_switch_lens(&mut s, CAM_LENS_FRONT, true,
              true), CAM_OK, &"switch front");
    check_int(c, s.exposure_milli, 1000, &"exposure clamped");
    check_int(c, s.zoom_milli, 2000, &"zoom clamped");
    check(c, cam_session_invariant_ok(&s), &"invariant front");
    // DEFECT: same-lens switch reported OK without permission
    check_int(c, cam_switch_lens(&mut s, CAM_LENS_FRONT, false,
              true), CAM_DENIED, &"same lens no perm denied");
    check_int(c, cam_switch_lens(&mut s, CAM_LENS_FRONT, true,
              false), CAM_UNAVAILABLE, &"same lens unavailable");
    check_int(c, cam_switch_lens(&mut s, CAM_LENS_FRONT, true,
              true), CAM_OK, &"same lens ok");
    // close resets controls
    cam_close(&mut s);
    check_int(c, s.zoom_milli, 1000, &"close resets zoom");
    check_int(c, s.exposure_milli, 0, &"close resets exposure");
    check(c, cam_session_invariant_ok(&s), &"invariant closed2");
    // remove device (external unplug) only while closed
    check(c, cam_remove_device(&mut s, &"front"),
          &"remove front");
    check_int(c, cam_device_count(&s), 1, &"count after remove");
    check(c, !cam_remove_device(&mut s, &"front"),
          &"remove missing false");

    // overflow-safe pure calculations (used to panic)
    check_int(c, cam_zoom_crop_width(9223372036854775807, 1000),
              9223372036854775807, &"zoom crop saturates");
    check_int(c, cam_megapixels_milli(100000000, 100000000),
              10000000000000, &"megapixels big exact");
    check_int(c, cam_raw_frame_bytes(100000, 100000, 4),
              40000000000, &"raw bytes big exact");
    check_int(c, cam_gcd(0 - 9223372036854775807 - 1, 2), 2,
              &"gcd i64 min");
    check_int(c, cam_preview_crop(100000000, 100000000,
              100000000, 99999999).h, 99999999,
              &"preview crop huge no panic");
    check(c, cam_log2(0.0 / 0.0) == 0.0 - 1000.0, &"log2 nan");
    // optics references printed for Python
    println("REF ev=" + to_string(cam_ev100_milli(280, 250)));
    println("REF ev2=" + to_string(cam_ev100_milli(140, 60)));
    println("REF fov=" + to_string(cam_fov_milli_deg(240, 360)));
    println("REF fov2=" + to_string(cam_fov_milli_deg(135, 72)));
    println("REF hyper=" + to_string(cam_hyperfocal_mm(240, 800,
            29)));
    let dof = cam_dof_limits_mm(240, 800, 29, 2000);
    println("REF dof=" + to_string(dof[0]) + ","
        + to_string(dof[1]));
    let dof_inf = cam_dof_limits_mm(240, 800, 29, 100000);
    check_int(c, dof_inf[1], 0 - 1, &"dof far infinity");
    check(c, dof[0] > 0 && dof[0] < 2000 && dof[1] > 2000,
          &"dof brackets focus");

    // quality presets capped by device, even dimensions
    let back = cam_device_new(&"b", CAM_LENS_BACK, 4032, 3024,
        60, true, 500, 10000, 0 - 4000, 4000);
    let q = cam_quality_size(&back, CAM_QUALITY_HIGH);
    check_int(c, q.width, 1920, &"quality high w");
    check_int(c, q.height, 1080, &"quality high h");
    let small = cam_device_new(&"f", CAM_LENS_FRONT, 1280, 720,
        30, false, 1000, 2000, 0 - 1000, 1000);
    let q2 = cam_quality_size(&small, CAM_QUALITY_ULTRA);
    check_int(c, q2.width, 1280, &"quality ultra capped w");
    check_int(c, q2.height, 720, &"quality ultra capped h");
    check_int(c, cam_quality_size(&back, 99).width, 0,
              &"quality unknown 0");
    check_int(c, cam_even_down(1919), 1918, &"even down");
    check_int(c, cam_frame_interval_milli_ms(30), 33333,
              &"frame interval 30");
    check_int(c, cam_frame_interval_milli_ms(0), 0 - 1,
              &"frame interval bad");

    // size selection vs brute-force reference (printed)
    var sizes: List<CamSize> = [cam_size(640, 480),
        cam_size(1280, 720), cam_size(1920, 1080),
        cam_size(3840, 2160), cam_size(4032, 3024)];
    println("REF choose1=" + to_string(cam_choose_size(&sizes,
            1600, 900, 4032, 3024)));
    println("REF choose2=" + to_string(cam_choose_size(&sizes,
            8000, 8000, 4032, 3024)));
    println("REF choose3=" + to_string(cam_choose_size(&sizes,
            100, 100, 1000, 1000)));
    check_int(c, cam_choose_size(&sizes, 100, 100, 10, 10),
              0 - 1, &"choose none fits");

    // orientation table printed for Python
    var sensor = 0;
    while sensor < 360 {
        var dev = 0;
        while dev < 360 {
            println("REF rot" + to_string(sensor) + "_"
                + to_string(dev) + "="
                + to_string(cam_output_rotation(sensor, dev,
                    CAM_LENS_BACK)) + ","
                + to_string(cam_output_rotation(sensor, dev,
                    CAM_LENS_FRONT)));
            dev = dev + 90;
        }
        sensor = sensor + 90;
    }
    check_int(c, cam_output_rotation(45, 0, CAM_LENS_BACK),
              0 - 1, &"rotation non-90 refused");
    check(c, cam_preview_mirrored(CAM_LENS_FRONT),
          &"front preview mirrored");
    check(c, !cam_capture_mirrored(CAM_LENS_FRONT),
          &"front capture not mirrored");

    // video recording lifecycle (was: VIDEO mode, no recording)
    var v = cam_session_new();
    cam_add_device(&mut v, cam_device_new(&"back", CAM_LENS_BACK,
        4032, 3024, 60, true, 500, 10000, 0 - 4000, 4000));
    cam_open(&mut v, &"back", true, true);
    cam_configure(&mut v, 1920, 1080, 30, CAM_MODE_VIDEO);
    cam_start_preview(&mut v);
    var rec = cam_recording_new();
    check_int(c, cam_recording_begin(&v, &mut rec, 1000),
              CAM_OK, &"rec begin");
    check_int(c, cam_recording_begin(&v, &mut rec, 1100),
              CAM_BUSY, &"rec double begin busy");
    check_int(c, cam_recording_pause(&mut rec, 4000), CAM_OK,
              &"rec pause");
    check_int(c, cam_recording_elapsed_ms(&rec, 9000), 3000,
              &"rec paused time frozen");
    check_int(c, cam_recording_resume(&mut rec, 10000), CAM_OK,
              &"rec resume");
    check_int(c, cam_recording_finish(&mut rec, CAM_OK,
              15000000, 13000), CAM_OK, &"rec finish");
    check_int(c, rec.last_duration_ms, 6000,
              &"rec duration excludes pause");
    check_int(c, rec.recordings, 1, &"rec counted");
    check_int(c, cam_recording_bitrate_bps(&rec), 20000000,
              &"rec bitrate");
    // success with no bytes / no duration is an error
    cam_recording_begin(&v, &mut rec, 20000);
    check_int(c, cam_recording_finish(&mut rec, CAM_OK, 0,
              21000), CAM_ERROR, &"rec empty success error");
    check_int(c, rec.recordings, 1, &"rec error not counted");
    cam_recording_begin(&v, &mut rec, 30000);
    check_int(c, cam_recording_finish(&mut rec, CAM_CANCELLED,
              5000, 31000), CAM_CANCELLED, &"rec cancelled");
    // manual controls + burst plan
    let manual = cam_manual_new(400, 250, 5500, 280);
    check(c, cam_manual_is_valid(&manual, 100, 6400),
          &"manual valid");
    check(c, !cam_manual_is_valid(&cam_manual_new(50, 250, 5500,
          280), 100, 6400), &"manual iso below range");
    check(c, !cam_manual_is_valid(&cam_manual_new(400, 250, 1000,
          280), 100, 6400), &"manual wb out of range");
    println("REF manual_ev=" + to_string(
        cam_manual_ev_milli(&manual)));
    let burst = cam_burst_plan(10, 100, 3000000);
    check_int(c, burst.span_ms, 900, &"burst span");
    check_int(c, burst.estimated_bytes, 30000000,
              &"burst bytes");
    check_int(c, cam_burst_plan(0, 100, 100).frames, 0 - 1,
              &"burst invalid");
    // photo mode cannot record
    cam_configure(&mut v, 1920, 1080, 30, CAM_MODE_PHOTO);
    check_int(c, cam_recording_begin(&v, &mut rec, 40000),
              CAM_NOT_READY, &"rec photo mode refused");
}

fn location_checks(c: &mut Counter) -> Unit {
    // validity: NaN/inf/absurd fields (used to pass)
    let nan_speed = loc_fix_new(30.0, 31.0, 10.0, 0.0, false,
        0.0 / 0.0, 90.0, 1000, LOC_PROVIDER_GPS, false);
    check(c, !loc_fix_is_valid(&nan_speed), &"nan speed invalid");
    let nan_bearing = loc_fix_new(30.0, 31.0, 10.0, 0.0, false,
        5.0, 0.0 / 0.0, 1000, LOC_PROVIDER_GPS, false);
    check(c, !loc_fix_is_valid(&nan_bearing),
          &"nan bearing invalid");
    let inf_acc = fix(30.0, 31.0, 1.0 / 0.0, 1000,
                      LOC_PROVIDER_GPS);
    check(c, !loc_fix_is_valid(&inf_acc), &"inf accuracy invalid");
    let fast = loc_fix_new(30.0, 31.0, 10.0, 0.0, false,
        100000.0, 90.0, 1000, LOC_PROVIDER_GPS, false);
    check(c, !loc_fix_is_valid(&fast), &"absurd speed invalid");
    check(c, loc_is_nan(loc_sin(100000000000000000000.0)),
          &"sin huge nan not panic");
    check(c, loc_is_nan(loc_normalize_lon(
        100000000000000000000.0)), &"normalize huge nan");

    // permission application: invalid fix is not LOC_OK
    let bad = fix(999.0, 31.0, 10.0, 1000, LOC_PROVIDER_GPS);
    check_int(c, loc_apply_permission(&bad, LOC_PERM_FINE).outcome,
              LOC_INVALID, &"fine invalid outcome");
    check(c, loc_apply_permission(&bad, LOC_PERM_FINE).fix.lat
          == 0.0, &"invalid fix zeroed");
    check_int(c, loc_apply_permission(&bad, LOC_PERM_NONE).outcome,
              LOC_DENIED, &"no perm denial first");
    check_int(c, loc_apply_permission(&bad, 99).outcome,
              LOC_DENIED, &"unknown perm denied");

    // acceptance: unknown-accuracy honesty
    let cur = fix(30.0, 31.0, 10.0, 100000, LOC_PROVIDER_GPS);
    let unknown_newer = fix(30.0, 31.0, 0.0 - 1.0, 101000,
                            LOC_PROVIDER_GPS);
    check_int(c, loc_fix_decision(&unknown_newer, &cur, true,
              101000, 0, false), LOC_NOT_BETTER,
              &"unknown acc not better");
    let cur_unknown = fix(30.0, 31.0, 0.0 - 1.0, 100000,
                          LOC_PROVIDER_GPS);
    let known = fix(30.0, 31.0, 500.0, 100000,
                    LOC_PROVIDER_GPS);
    check_int(c, loc_fix_decision(&known, &cur_unknown, true,
              100000, 0, false), LOC_OK,
              &"known beats unknown current");

    // request checks: invalid permission, background separation
    let req = loc_request_new(10000, 5000, 25.0,
                              LOC_PRIORITY_BALANCED, 3);
    check_int(c, loc_request_check(&req, 99, true), LOC_INVALID,
              &"request perm 99 invalid");
    check_int(c, loc_request_check_background(&req, LOC_PERM_FINE,
              true, true), LOC_DENIED,
              &"background needs background perm");
    check_int(c, loc_request_check_background(&req,
              LOC_PERM_BACKGROUND, true, true), LOC_OK,
              &"background perm ok");
    check_int(c, loc_priority_min_permission(LOC_PRIORITY_HIGH),
              LOC_PERM_FINE, &"high needs fine");
    check_int(c, loc_recommended_provider(LOC_PRIORITY_HIGH,
              false, true), LOC_PROVIDER_FUSED,
              &"high no gps fused");
    check_int(c, loc_recommended_provider(LOC_PRIORITY_HIGH,
              false, false), 0 - 1, &"high nothing available");
    check_int(c, loc_recommended_provider(LOC_PRIORITY_PASSIVE,
              false, false), LOC_PROVIDER_PASSIVE,
              &"passive always passive");

    // delivery state: interval + displacement + max_updates
    var state = loc_delivery_new();
    check_int(c, loc_delivery_remaining(&req, &state), 3,
              &"delivery remaining 3");
    let f0 = fix(30.0, 31.0, 5.0, 0, LOC_PROVIDER_GPS);
    check(c, loc_delivery_record(&req, &mut state, &f0),
          &"delivery first");
    // 6s later, moved ~11m (< 25m): not due
    let f1 = fix(30.0001, 31.0, 5.0, 6000, LOC_PROVIDER_GPS);
    check(c, !loc_delivery_record(&req, &mut state, &f1),
          &"delivery too still");
    // 6s later, moved ~111m (>= 2x25): due before cadence
    let f2 = fix(30.001, 31.0, 5.0, 6000, LOC_PROVIDER_GPS);
    check(c, loc_delivery_record(&req, &mut state, &f2),
          &"delivery big move early");
    // before fastest interval: never due
    let f3 = fix(30.01, 31.0, 5.0, 8000, LOC_PROVIDER_GPS);
    check(c, !loc_delivery_record(&req, &mut state, &f3),
          &"delivery fastest interval");
    let f4 = fix(30.01, 31.0, 5.0, 20000, LOC_PROVIDER_GPS);
    check(c, loc_delivery_record(&req, &mut state, &f4),
          &"delivery third");
    check(c, state.exhausted, &"delivery exhausted at max");
    check_int(c, loc_delivery_remaining(&req, &state), 0,
              &"delivery remaining 0");
    let f5 = fix(30.02, 31.0, 5.0, 40000, LOC_PROVIDER_GPS);
    check(c, !loc_delivery_record(&req, &mut state, &f5),
          &"delivery after max refused");
    check_int(c, loc_next_due_ms(&req, &state), 0 - 1,
              &"next due exhausted");
    println("REF delivery=" + to_string(state.delivered));

    // geofence certainty: sloppy fix cannot enter a small fence
    var fence = loc_geofence_new(&"home", 30.0, 31.0, 100.0,
                                 20.0, 60000);
    let sloppy = fix(30.0, 31.0, 5000.0, 1000,
                     LOC_PROVIDER_NETWORK);
    check_int(c, loc_geofence_certainty(&fence, &sloppy),
              LOC_GEO_UNCERTAIN, &"sloppy uncertain");
    check_int(c, loc_geofence_update(&mut fence, &sloppy, 1000),
              LOC_GEO_NONE, &"sloppy no enter");
    check(c, !fence.known, &"uncertain does not mark known");
    let precise = fix(30.0, 31.0, 5.0, 2000, LOC_PROVIDER_GPS);
    check_int(c, loc_geofence_update(&mut fence, &precise, 2000),
              LOC_GEO_ENTER, &"precise enters");
    // sloppy far fix cannot force exit either
    let sloppy_far = fix(31.0, 31.0, 500000.0, 3000,
                         LOC_PROVIDER_NETWORK);
    check_int(c, loc_geofence_update(&mut fence, &sloppy_far,
              3000), LOC_GEO_NONE, &"sloppy no exit");
    check(c, fence.inside, &"still inside after sloppy far");
    let far = fix(31.0, 31.0, 5.0, 4000, LOC_PROVIDER_GPS);
    check_int(c, loc_geofence_update(&mut fence, &far, 4000),
              LOC_GEO_EXIT, &"precise exits");
    // unknown accuracy is uncertain
    let noacc = fix(30.0, 31.0, 0.0, 5000, LOC_PROVIDER_GPS);
    check_int(c, loc_geofence_certainty(&fence, &noacc),
              LOC_GEO_UNCERTAIN, &"unknown acc uncertain");

    // multi-fence evaluation
    var fences: List<LocGeofence> = [
        loc_geofence_new(&"a", 30.0, 31.0, 1000.0, 100.0, 0),
        loc_geofence_new(&"b", 31.0, 32.0, 1000.0, 100.0, 0)];
    let events = loc_geofences_update(&mut fences, &precise,
                                       6000);
    check_int(c, events[0], LOC_GEO_ENTER, &"multi fence a");
    check_int(c, events[1], LOC_GEO_NONE, &"multi fence b");

    // smooth across antimeridian (used to average to lon 0)
    let west = fix(0.0, 179.9, 10.0, 1000, LOC_PROVIDER_GPS);
    let east = fix(0.0, 0.0 - 179.9, 10.0, 2000,
                   LOC_PROVIDER_GPS);
    let smoothed = loc_smooth_fix(&west, &east);
    check(c, near(loc_abs(smoothed.lon), 180.0, 0.001),
          &"smooth antimeridian at 180");
    println("REF smooth_lon_milli="
        + to_string(toInt(loc_abs(smoothed.lon) * 1000.0)));
    // dead reckoning: invalid bearing returns input; accuracy grows
    let dr_bad = loc_fix_new(30.0, 31.0, 10.0, 0.0, false, 10.0,
                             0.0 / 0.0, 1000, LOC_PROVIDER_GPS,
                             false);
    check(c, loc_dead_reckon(&dr_bad, 60000).lat == 30.0,
          &"dead reckon nan bearing unchanged");
    let dr = loc_fix_new(30.0, 31.0, 10.0, 0.0, false, 10.0,
                         0.0, 1000, LOC_PROVIDER_GPS, false);
    let reckoned = loc_dead_reckon(&dr, 10000);
    check(c, near(reckoned.accuracy_m, 15.0, 0.001),
          &"dead reckon accuracy grows 5pct");
    println("REF reckon_lat_micro="
        + to_string(toInt(reckoned.lat * 1000000.0)));

    // current-fix selection
    var fixes: List<LocFix> = [
        fix(30.0, 31.0, 500.0, 100000, LOC_PROVIDER_NETWORK),
        fix(30.001, 31.0, 5.0, 99000, LOC_PROVIDER_GPS),
        fix(999.0, 31.0, 1.0, 100000, LOC_PROVIDER_GPS)];
    check_int(c, loc_pick_current(&fixes, LOC_PERM_FINE, 100000,
              60000, 0.0, true), 1, &"pick best current");
    check_int(c, loc_pick_current(&fixes, LOC_PERM_NONE, 100000,
              60000, 0.0, true), 0 - 1, &"pick no perm none");
    check_int(c, loc_pick_current(&fixes, LOC_PERM_FINE, 100000,
              60000, 2.0, true), 0 - 1,
              &"pick accuracy ceiling none");

    // distance / bearing / midpoint references for Python
    let cairo = fix(30.0444, 31.2357, 5.0, 0, LOC_PROVIDER_GPS);
    let alex = fix(31.2001, 29.9187, 5.0, 0, LOC_PROVIDER_GPS);
    println("REF dist=" + to_string(toInt(
        loc_distance_m(&cairo, &alex))));
    println("REF bearing=" + to_string(toInt(
        loc_bearing_deg(&cairo, &alex) * 1000.0)));
    let mid = loc_midpoint(&west, &east);
    println("REF mid_lon_milli=" + to_string(toInt(
        loc_abs(mid.lon) * 1000.0)));
    check(c, near(mid.lat, 0.0, 0.001), &"midpoint lat");
    // track bounds across antimeridian: shortest arc
    var track: List<LocFix> = [west, east];
    let bounds = loc_track_bounds_micro(&track);
    check_int(c, bounds.len(), 4, &"bounds len");
    println("REF bounds=" + to_string(bounds[1]) + ","
        + to_string(bounds[3]));
    var no_fixes: List<LocFix> = [];
    check_int(c, loc_track_bounds_micro(&no_fixes).len(), 0,
              &"bounds empty");
    // invalid track length is NaN, mean speed -1
    var bad_track: List<LocFix> = [cairo, bad];
    check(c, loc_is_nan(loc_track_length_m(&bad_track)),
          &"track invalid nan");
    check_int(c, loc_track_mean_speed_milli(&bad_track), 0 - 1,
              &"track invalid mean -1");
    check(c, loc_accuracy_class_name(LOC_ACC_GOOD) == "good",
          &"accuracy class name");
    check(c, loc_priority_name(LOC_PRIORITY_HIGH) == "high",
          &"priority name");
    // GPX export exact formatting
    var gpx_track: List<LocFix> = [cairo, alex];
    let gpx = loc_track_to_gpx(&gpx_track, &"trip");
    println("REF gpx=" + gpx);
    check(c, loc_track_to_gpx(&gpx_track, &"a<b").len() == 0,
          &"gpx xml name refused");
    check(c, loc_track_to_gpx(&bad_track, &"x").len() == 0,
          &"gpx invalid track refused");
}

fn haptics_checks(c: &mut Counter) -> Unit {
    var e = hap_engine_new();
    hap_report_hardware(&mut e, true, true);
    let tap = hap_preset(&"tap");
    hap_play(&mut e, &tap, HAP_CATEGORY_FEEDBACK, 1000);
    // DEFECT: alarm preemption defeated by minimum interval
    let err = hap_preset(&"error");
    check_int(c, hap_decide(&e, &err, HAP_CATEGORY_ALARM, 1010),
              HAP_PLAY, &"alarm preempts inside min interval");
    // regressed clock never plays
    check_int(c, hap_decide(&e, &tap, HAP_CATEGORY_FEEDBACK, 0),
              HAP_SUPPRESS_RATE_LIMITED, &"regressed clock");
    check(c, !hap_is_playing(&e, 0), &"not playing in past");
    var fresh = hap_engine_new();
    check(c, !hap_is_playing(&fresh, 0 - 500000),
          &"fresh engine not playing");
    check_int(c, hap_plays_in_window(&e, 0), 0,
              &"window excludes future plays");
    // hardware loss / user disable / silent stop current play
    var e2 = hap_engine_new();
    hap_report_hardware(&mut e2, true, true);
    hap_play(&mut e2, &err, HAP_CATEGORY_NOTIFICATION, 5000);
    check(c, hap_is_playing(&e2, 5100), &"playing before hw loss");
    hap_report_hardware(&mut e2, false, false);
    check(c, !hap_is_playing(&e2, 5100),
          &"hw loss stops playing");
    hap_report_hardware(&mut e2, true, true);
    hap_play(&mut e2, &err, HAP_CATEGORY_NOTIFICATION, 6000);
    hap_set_silent(&mut e2, true, false);
    check(c, !hap_is_playing(&e2, 6100),
          &"silent stops notification");
    hap_set_silent(&mut e2, false, false);
    hap_play(&mut e2, &err, HAP_CATEGORY_ALARM, 7000);
    hap_set_silent(&mut e2, true, true);
    check(c, hap_is_playing(&e2, 7100),
          &"alarm through silent keeps playing");
    hap_set_user(&mut e2, false, 100);
    check(c, !hap_is_playing(&e2, 7100),
          &"user disable stops playing");

    // concat refused whole, not truncated at 64
    var big = hap_pattern_new(&"big");
    var i = 0;
    while i < 40 {
        hap_pattern_add(&mut big, 10, 50, 50);
        i = i + 1;
    }
    let joined = hap_pattern_concat(&big, &big, 10);
    check(c, !hap_pattern_valid(&joined),
          &"concat overflow refused whole");
    check_int(c, joined.segments.len(), 0, &"concat empty");
    // scale keeps segments alive at tiny percent
    let scaled = hap_pattern_scale(&tap, 1);
    check_int(c, scaled.segments[0].intensity, 1,
              &"scale 1pct keeps segment");
    check(c, hap_pattern_valid(&scaled), &"scale 1pct valid");
    check(c, !hap_pattern_valid(&hap_pattern_scale(&tap, 0)),
          &"scale 0pct honestly invalid");
    // energy / amplitude on invalid patterns
    var bad = hap_pattern_new(&"bad");
    hap_pattern_add(&mut bad, 0 - 100, 50, 50);
    check_int(c, hap_pattern_energy(&bad), 0 - 1,
              &"energy invalid -1");
    check_int(c, hap_amplitude_at(&bad, 0), 0,
              &"amplitude invalid 0");
    // compile normalises pause sharpness so pauses merge
    var p = hap_pattern_new(&"p");
    hap_pattern_add(&mut p, 30, 0, 90);
    hap_pattern_add_pause(&mut p, 50);
    hap_pattern_add(&mut p, 30, 60, 80);
    let timeline = hap_compile(&p, 100, true);
    check_int(c, timeline.len(), 2, &"pauses merge in compile");
    check_int(c, timeline[0].duration_ms, 80,
              &"merged pause duration");

    // new presets valid + names complete
    let names = hap_preset_names();
    check_int(c, names.len(), 11, &"preset count");
    var all_valid = true;
    var n = 0;
    while n < names.len() {
        if !hap_pattern_valid(&hap_preset(&names[n])) {
            all_valid = false;
        }
        n = n + 1;
    }
    check(c, all_valid, &"all presets valid");

    // waveform round-trip (Android timings/amplitudes)
    let wave = hap_pattern_to_waveform(&err);
    println("REF wave_amp=" + to_string(wave.amplitudes[0])
        + "," + to_string(wave.amplitudes[1]));
    let back = hap_waveform_to_pattern(&"error", &wave);
    check(c, hap_pattern_valid(&back), &"waveform back valid");
    check_int(c, back.segments[0].intensity, 100,
              &"waveform intensity roundtrip");
    check_int(c, hap_pattern_total_ms(&back),
              hap_pattern_total_ms(&err), &"waveform total");
    var mismatched = HapWaveform { timings_ms: [10, 20],
                                   amplitudes: [255] };
    check(c, !hap_pattern_valid(
        &hap_waveform_to_pattern(&"x", &mismatched)),
        &"waveform mismatched refused");
    check(c, hap_repeat_index_valid(3, 0 - 1),
          &"repeat index once");
    check(c, hap_repeat_index_valid(3, 2), &"repeat index 2");
    check(c, !hap_repeat_index_valid(3, 3),
          &"repeat index out of range");

    // repeat with bounds
    let repeated = hap_pattern_repeat(&tap, 3, 50);
    check_int(c, hap_pattern_total_ms(&repeated), 190,
              &"repeat total");
    check(c, !hap_pattern_valid(&hap_pattern_repeat(&err, 100,
          10)), &"repeat overflow refused");
    // envelope samples
    let samples = hap_envelope_samples(&err, 50);
    println("REF envelope=" + to_string(samples.len()) + ","
        + to_string(samples[0]) + "," + to_string(samples[2]));
    check(c, hap_pattern_same_shape(&tap, &hap_preset(&"tap")),
          &"same shape");
    check(c, !hap_pattern_same_shape(&tap, &err),
          &"different shape");
    check(c, hap_category_name(HAP_CATEGORY_ALARM) == "alarm",
          &"category name");
    // pacing queries
    var e3 = hap_engine_new();
    hap_report_hardware(&mut e3, true, true);
    hap_play(&mut e3, &err, HAP_CATEGORY_FEEDBACK, 10000);
    check_int(c, hap_next_allowed_ms(&e3, 10100), 10400,
              &"next allowed after busy");
    check_int(c, hap_plays_remaining(&e3, 10100), 19,
              &"plays remaining");
    // serialisation round-trip + malformed refusal
    let text = hap_pattern_serialize(&err);
    println("REF hap_text=" + text);
    let parsed = hap_pattern_parse(&text);
    check(c, hap_pattern_same_shape(&parsed, &err),
          &"serialize roundtrip shape");
    check(c, parsed.name == "error", &"serialize name");
    check(c, !hap_pattern_valid(&hap_pattern_parse(
          &"x|10,50")), &"parse malformed refused");
    check(c, !hap_pattern_valid(&hap_pattern_parse(
          &"x|10,500,50")), &"parse out of range refused");
    check(c, hap_pattern_serialize(&bad).len() == 0,
          &"serialize invalid empty");
}

fn outside_trial(c: &mut Counter) -> Unit {
    // A developer flow using only public APIs, as an app would:
    // open camera, pick quality, record; get current location
    // under coarse permission, watch a geofence; buzz on enter.
    var s = cam_session_new();
    cam_add_device(&mut s, cam_device_new(&"back", CAM_LENS_BACK,
        4032, 3024, 60, true, 500, 10000, 0 - 4000, 4000));
    check_int(c, cam_open(&mut s, &"back", true, true), CAM_OK,
              &"trial open");
    let size = cam_quality_size(&s.devices[0],
                                CAM_QUALITY_HIGH);
    cam_configure(&mut s, size.width, size.height, 30,
                  CAM_MODE_VIDEO);
    cam_start_preview(&mut s);
    var rec = cam_recording_new();
    cam_recording_begin(&s, &mut rec, 0);
    check_int(c, cam_recording_finish(&mut rec, CAM_OK, 8000000,
              4000), CAM_OK, &"trial recorded");
    cam_close(&mut s);

    var fixes: List<LocFix> = [
        fix(30.0444, 31.2357, 8.0, 100000, LOC_PROVIDER_GPS)];
    let at = loc_pick_current(&fixes, LOC_PERM_COARSE, 100000,
                              30000, 0.0, true);
    check_int(c, at, 0, &"trial pick");
    let visible = loc_apply_permission(&fixes[at],
                                       LOC_PERM_COARSE);
    check(c, visible.fix.accuracy_m >= 1000.0,
          &"trial coarse accuracy degraded");
    var fence = loc_geofence_new(&"home", 30.0444, 31.2357,
                                 500.0, 50.0, 0);
    check_int(c, loc_geofence_update(&mut fence, &fixes[at],
              100000), LOC_GEO_ENTER, &"trial geofence enter");

    var e = hap_engine_new();
    hap_report_hardware(&mut e, true, false);
    let events = hap_play_preset(&mut e, &"success",
                                 HAP_CATEGORY_NOTIFICATION,
                                 100000);
    check(c, events.len() > 0, &"trial buzz timeline");
    println("outside trial ok");
}

fn main() -> Int {
    var c = Counter { passed: 0 };
    camera_checks(&mut c);
    location_checks(&mut c);
    haptics_checks(&mut c);
    outside_trial(&mut c);
    println("checks passed: " + to_string(c.passed));
    return 0;
}
'''


def run(cmd, cwd=None, env=None):
    result = subprocess.run(cmd, cwd=cwd, env=env,
                            capture_output=True, text=True)
    if result.returncode != 0:
        print(" ".join(map(str, cmd)))
        print(result.stdout)
        print(result.stderr, file=sys.stderr)
        sys.exit(1)
    return result.stdout


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env)

    probe = ROOT / ".deepen10_probe.yev"
    try:
        probe.write_text(YEV_PROGRAM)
        with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
            exe = Path(td) / "deepen10"
            run([str(YEVC), "build", str(probe), "-o", str(exe)],
                cwd=ROOT)
            out = run([str(exe)])
    finally:
        probe.unlink(missing_ok=True)
    print(out)
    assert "FAIL:" not in out, "YEV checks failed"
    assert "outside trial ok" in out
    yev_checks = int(out.split("checks passed:")[1].split()[0])
    assert yev_checks >= 100, yev_checks

    refs = {}
    for line in out.splitlines():
        if line.startswith("REF "):
            k, _, v = line[4:].partition("=")
            refs[k] = v
    ref_count = 0

    # --- camera optics vs math
    ev = math.log2(2.8 ** 2 * 250) * 1000
    assert abs(int(refs["ev"]) - round(ev)) <= 2, refs["ev"]
    ev2 = math.log2(1.4 ** 2 * 60) * 1000
    assert abs(int(refs["ev2"]) - round(ev2)) <= 2, refs["ev2"]
    fov = math.degrees(2 * math.atan(36.0 / (2 * 24.0))) * 1000
    assert abs(int(refs["fov"]) - round(fov)) <= 2, refs["fov"]
    fov2 = math.degrees(2 * math.atan(7.2 / (2 * 13.5))) * 1000
    assert abs(int(refs["fov2"]) - round(fov2)) <= 2, refs["fov2"]
    hyper = 24.0 ** 2 / (8.0 * 0.029) + 24.0
    assert abs(int(refs["hyper"]) - round(hyper)) <= 1, refs["hyper"]
    f_mm, h, s = 24.0, hyper, 2000.0
    near = s * (h - f_mm) / (h + s - 2 * f_mm)
    far = s * (h - f_mm) / (h - s)
    got_near, got_far = map(int, refs["dof"].split(","))
    assert abs(got_near - round(near)) <= 2, (got_near, near)
    assert abs(got_far - round(far)) <= 2, (got_far, far)
    ref_count += 6

    # --- size selection vs brute force
    sizes = [(640, 480), (1280, 720), (1920, 1080),
             (3840, 2160), (4032, 3024)]

    def choose(tw, th, mw, mh):
        target = tw * th
        fits = [(w * h, i) for i, (w, h) in enumerate(sizes)
                if w <= mw and h <= mh]
        above = [(a, i) for a, i in fits if a >= target]
        if above:
            return min(above)[1]
        below = [(a, i) for a, i in fits if a < target]
        return max(below)[1] if below else -1

    assert int(refs["choose1"]) == choose(1600, 900, 4032, 3024)
    assert int(refs["choose2"]) == choose(8000, 8000, 4032, 3024)
    assert int(refs["choose3"]) == choose(100, 100, 1000, 1000)
    ref_count += 3

    # --- orientation table (CameraX/AVFoundation convention)
    for sensor in range(0, 360, 90):
        for dev in range(0, 360, 90):
            back = (sensor - dev) % 360
            front = (sensor + dev) % 360
            want = f"{back},{front}"
            assert refs[f"rot{sensor}_{dev}"] == want, (
                sensor, dev, refs[f"rot{sensor}_{dev}"], want)
            ref_count += 1

    # --- location vs haversine/bearing references
    radius = 6371008.8
    lat1, lon1 = math.radians(30.0444), math.radians(31.2357)
    lat2, lon2 = math.radians(31.2001), math.radians(29.9187)
    dlat, dlon = lat2 - lat1, lon2 - lon1
    hav = (math.sin(dlat / 2) ** 2
           + math.cos(lat1) * math.cos(lat2)
           * math.sin(dlon / 2) ** 2)
    dist = radius * 2 * math.atan2(math.sqrt(hav),
                                   math.sqrt(1 - hav))
    assert abs(int(refs["dist"]) - dist) <= 2, (refs["dist"], dist)
    y = math.sin(dlon) * math.cos(lat2)
    x = (math.cos(lat1) * math.sin(lat2)
         - math.sin(lat1) * math.cos(lat2) * math.cos(dlon))
    bearing = math.degrees(math.atan2(y, x)) % 360
    assert abs(int(refs["bearing"]) - bearing * 1000) <= 2000, (
        refs["bearing"], bearing)
    # antimeridian midpoint/smooth/bounds all sit at 180
    assert int(refs["mid_lon_milli"]) == 180000, refs["mid_lon_milli"]
    assert int(refs["smooth_lon_milli"]) == 180000
    lo, hi = map(int, refs["bounds"].split(","))
    assert lo == 179900000 and hi == -179900000, refs["bounds"]
    # dead reckoning 100 m north from lat 30
    want_lat = 30.0 + math.degrees(100.0 / radius)
    assert abs(int(refs["reckon_lat_micro"])
               - want_lat * 1e6) <= 2, refs["reckon_lat_micro"]
    assert int(refs["delivery"]) == 3
    ref_count += 7

    # --- haptics waveform amplitude conversion (0..100 -> 0..255)
    amp0, amp1 = map(int, refs["wave_amp"].split(","))
    assert amp0 == 100 * 255 // 100 == 255
    assert amp1 == 0
    # envelope of "error" (80@100,60@0,80@100,60@0,120@100)
    # sampled every 50 ms: t=0,50,100,... 400/50 = 8 samples
    seg = [(80, 100), (60, 0), (80, 100), (60, 0), (120, 100)]
    samples = []
    t = 0
    while t < sum(d for d, _ in seg):
        cursor = 0
        for d, inten in seg:
            if t < cursor + d:
                samples.append(inten)
                break
            cursor += d
        t += 50
    got = list(map(int, refs["envelope"].split(",")))
    assert got == [len(samples), samples[0], samples[2]], (
        got, samples)
    ref_count += 3

    manual_ev = (math.log2(2.8 ** 2 * 250)
                 + math.log2(400 / 100)) * 1000
    assert abs(int(refs["manual_ev"]) - round(manual_ev)) <= 3
    assert refs["hap_text"] == (
        "error|80,100,30;60,0,0;80,100,30;60,0,0;120,100,30"), \
        refs["hap_text"]
    assert 'lat="30.044400" lon="31.235700"' in refs["gpx"]
    assert 'lat="31.200100" lon="29.918700"' in refs["gpx"]
    assert refs["gpx"].startswith('<?xml version="1.0"')
    ref_count += 5

    print(f"yev checks: {yev_checks}, python REF verifications: "
          f"{ref_count}")
    print("CHECK DEEPEN10 ENGINES PASSED")


if __name__ == "__main__":
    main()
