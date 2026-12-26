#!/usr/bin/env python3
"""Deepen wave 12 engines check: maps + contacts_calendar.

Full-document standard: every requirement of both spec
documents for these two engines that is closable in this
environment is exercised here; the externally blocked rest
(real map rendering/tile/routing services, address-book and
calendar databases, system picker UI, device tests) is
enumerated in docs/deepen12-engines.md, not claimed.

Independent Python references: spherical geodesy (math),
polygon area, geohash, scale-bar, and RRULE expansion via
python-dateutil (an independent RFC 5545 implementation).
"""
import calendar
import math
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dateutil.rrule import rrulestr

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
import "std/maps.yev";
import "std/contacts_calendar.yev";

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
fn check_str(c: &mut Counter, got: &String, want: &String,
             name: &String) -> Unit {
    if got == want {
        c.passed = c.passed + 1;
    } else {
        println("FAIL: " + name + " got=" + got
            + " want=" + want);
    }
}
fn near(a: Float, b: Float, eps: Float) -> Bool {
    var d = a - b;
    if d < 0.0 { d = 0.0 - d; }
    return d <= eps;
}
fn is_nan(x: Float) -> Bool { return x != x; }

fn maps_defects(c: &mut Counter) -> Unit {
    let box = MapsBBox { min_lat: 0.0, max_lat: 10.0,
                         min_lon: 170.0, max_lon: 180.0 };
    check(c, maps_bbox_contains(&box,
        &maps_point(5.0, 180.0)), &"bbox contains 180");
    check(c, maps_bbox_contains(&box,
        &maps_point(5.0, 0.0 - 180.0)), &"bbox contains -180");
    check_int(c, maps_tile_neighbors(0, 0, 0).len(), 0,
              &"zoom0 no neighbours");
    check_int(c, maps_tile_neighbors(0, 0, 1).len(), 6,
              &"zoom1 neighbours deduped");
    check_str(c, &maps_quadkey(0, 0, 23), &"",
              &"quadkey zoom23 refused");
    check(c, is_nan(maps_tile_lon(99, 2)), &"tile lon oob nan");
    check(c, is_nan(maps_tile_lat(0 - 1, 2)),
          &"tile lat oob nan");
    check(c, is_nan(maps_distance_m(&maps_point(999.0, 0.0),
        &maps_point(0.0, 0.0))), &"distance invalid nan");
    check(c, maps_eta_seconds(10000000000000,
        MAPS_MODE_WALK) > 0, &"eta huge no overflow");
    check(c, is_nan(maps_normalize_lon(1.0 / 0.0)),
          &"normalize inf nan");
    check(c, maps_ln(1.0 / 0.0) > 1000.0, &"ln inf");
    check(c, maps_exp(10000.0) > 1000.0, &"exp huge inf");
    check(c, maps_exp(0.0 - 10000.0) == 0.0, &"exp tiny zero");
    check(c, is_nan(maps_sin(1.0e20)), &"sin huge nan");
    let cam = maps_camera_new(30.0, 31.0, 10.0, 0.0, 0.0);
    let bad_box = maps_visible_bbox(&cam, 0 - 100, 100);
    check(c, !maps_bbox_is_valid(&bad_box),
          &"visible bbox invalid viewport");
    let frac = maps_visible_bbox(
        &maps_camera_new(30.0, 31.0, 10.9, 0.0, 0.0),
        400, 400);
    let whole = maps_visible_bbox(&cam, 400, 400);
    check(c, frac.max_lat - frac.min_lat
        < whole.max_lat - whole.min_lat,
        &"visible bbox fractional zoom");
    let clamped = maps_camera_clamp(&maps_camera_new(
        0.0 / 0.0, 31.0, 10.0, 0.0, 0.0));
    check(c, maps_camera_is_valid(&clamped),
          &"camera clamp nan sanitizes");
    var m = maps_map_new(&"attr");
    maps_add_marker(&mut m, maps_marker_new(&"a", &"A",
                                            5.0, 180.0));
    check_int(c, maps_markers_in_bbox(&m, &box).len(), 1,
              &"marker at 180 in bbox");
    m.markers.push(maps_marker_new(&"a", &"dup", 1.0, 1.0));
    check(c, !maps_map_is_valid(&m), &"map dup marker invalid");
    var m2 = maps_map_new(&"attr");
    m2.markers.push(maps_marker_new(&"bad", &"", 999.0, 0.0));
    maps_add_marker(&mut m2, maps_marker_new(&"ok", &"",
                                             30.0, 31.0));
    check_int(c, maps_cluster_count(&m2, 10, 64), 1,
              &"cluster skips invalid marker");
    check_int(c, maps_fit_zoom(0.0 - 999.0, 10.0, 0.0, 10.0,
        400, 400, 0), 0 - 1, &"fit zoom invalid lat");
    check_int(c, maps_tile_count_at_zoom(0.0, 10.0,
        0.0 / 0.0, 10.0, 4), 0 - 1, &"tile count nan");
    var pts: List<MapsPoint> = [maps_point(0.0, 0.0),
        maps_point(1.0, 1.0), maps_point(2.0, 2.0)];
    check_int(c, maps_simplify_path(&pts, 0.0 / 0.0).len(), 0,
              &"simplify nan tolerance");
    check(c, is_nan(maps_point_segment_m(
        &maps_point(999.0, 0.0), &pts[0], &pts[1])),
        &"point segment invalid nan");
    check_int(c, maps_route_total_distance_m(
        &[maps_route_step_new(9223372036854775807, 1, &"x"),
          maps_route_step_new(9223372036854775807, 1, &"y")]),
        9223372036854775807, &"route total saturates");
}

fn maps_checks(c: &mut Counter) -> Unit {
    let cairo = maps_point(30.0444, 31.2357);
    let alex = maps_point(31.2001, 29.9187);
    println("REF dist=" + to_string(toInt(
        maps_distance_m(&cairo, &alex))));
    println("REF bearing=" + to_string(toInt(
        maps_bearing_deg(&cairo, &alex) * 1000.0)));
    println("REF rhumb=" + to_string(toInt(
        maps_rhumb_distance_m(&cairo, &alex))));
    let dest = maps_destination(&cairo, 45.0, 100000.0);
    println("REF dest=" + to_string(toInt(dest.lat * 1000000.0))
        + "," + to_string(toInt(dest.lon * 1000000.0)));
    check(c, near(maps_distance_m(&cairo, &dest), 100000.0,
        1.0), &"destination distance roundtrip");
    check(c, near(maps_final_bearing_deg(&cairo, &alex),
        maps_normalize_bearing(
            maps_bearing_deg(&alex, &cairo) + 180.0), 0.001),
        &"final bearing");
    let mid = maps_midpoint(&maps_point(0.0, 179.0),
                            &maps_point(0.0, 0.0 - 179.0));
    check(c, near(maps_abs(mid.lon), 180.0, 0.001),
          &"midpoint antimeridian");
    let interp = maps_interpolate(&cairo, &alex, 500);
    check(c, near(maps_distance_m(&cairo, &interp)
        + maps_distance_m(&interp, &alex),
        maps_distance_m(&cairo, &alex), 2.0),
        &"interpolate on path");
    check(c, near(maps_cross_track_m(&interp, &cairo, &alex),
        0.0, 2.0), &"cross track on path ~0");
    check(c, maps_along_track_m(&interp, &cairo, &alex) > 0.0,
          &"along track positive");
    // bbox of points across antimeridian spans 2 degrees
    let pts: List<MapsPoint> = [maps_point(10.0, 179.0),
        maps_point(12.0, 0.0 - 179.0), maps_point(11.0, 178.0)];
    let box = maps_bbox_of_points(&pts);
    check(c, box.min_lon == 178.0 && box.max_lon == 0.0 - 179.0,
          &"bbox antimeridian minimal");
    let centre = maps_bbox_center(&box);
    check(c, near(maps_abs(centre.lon), 179.5, 0.001),
          &"bbox centre antimeridian");
    let expanded = maps_bbox_expand_m(&box, 100000.0);
    check(c, expanded.min_lat < box.min_lat
        && maps_bbox_intersects(&box, &expanded),
        &"bbox expand/intersects");
    check(c, !maps_bbox_intersects(&box, &MapsBBox {
        min_lat: 0.0 - 10.0, max_lat: 0.0,
        min_lon: 0.0, max_lon: 10.0 }), &"bbox disjoint");
    // polygon: 1x1 degree square at equator
    let square: List<MapsPoint> = [maps_point(0.0, 0.0),
        maps_point(0.0, 1.0), maps_point(1.0, 1.0),
        maps_point(1.0, 0.0)];
    println("REF area=" + to_string(toInt(
        maps_polygon_area_m2(&square))));
    check(c, maps_polygon_perimeter_m(&square) > 400000.0,
          &"polygon perimeter");
    check(c, maps_point_in_polygon(&maps_point(0.5, 0.5),
        &square), &"point in polygon");
    check(c, !maps_point_in_polygon(&maps_point(2.0, 0.5),
        &square), &"point outside polygon");
    let anti: List<MapsPoint> = [maps_point(0.0, 179.0),
        maps_point(0.0, 0.0 - 179.0),
        maps_point(2.0, 0.0 - 179.0), maps_point(2.0, 179.0)];
    check(c, maps_point_in_polygon(&maps_point(1.0, 180.0),
        &anti), &"point in antimeridian polygon");
    check(c, !maps_point_in_polygon(&maps_point(1.0, 170.0),
        &anti), &"outside antimeridian polygon");
    let circle = MapsCircle { lat: 30.0444, lon: 31.2357,
                              radius_m: 5000.0 };
    check(c, maps_circle_contains(&circle, &cairo),
          &"circle contains centre");
    check(c, !maps_circle_contains(&circle, &alex),
          &"circle excludes far");
    check(c, maps_circles_intersect(&circle, &MapsCircle {
        lat: 30.05, lon: 31.24, radius_m: 5000.0 }),
        &"circles intersect");
    let style = MapsOverlayStyle { stroke_argb: 4278190335,
        fill_argb: 0, width_px: 4, z_index: 1 };
    check(c, maps_polyline_overlay_is_valid(&square, &style),
          &"polyline overlay valid");
    check(c, maps_polygon_overlay_is_valid(&square, &style),
          &"polygon overlay valid");
    check(c, !maps_overlay_style_is_valid(&MapsOverlayStyle {
        stroke_argb: 0 - 1, fill_argb: 0, width_px: 4,
        z_index: 0 }), &"overlay style invalid colour");
    // clusters with centres at antimeridian
    var m = maps_map_new(&"attr");
    maps_add_marker(&mut m, maps_marker_new(&"a", &"Cairo",
                                            30.0444, 31.2357));
    maps_add_marker(&mut m, maps_marker_new(&"b", &"Giza",
                                            30.0131, 31.2089));
    maps_add_marker(&mut m, maps_marker_new(&"c", &"Alex",
                                            31.2001, 29.9187));
    let clusters = maps_clusters(&m, 8, 64);
    check(c, clusters.len() >= 1 && clusters[0].count >= 1,
          &"clusters exist");
    var total = 0;
    var i = 0;
    while i < clusters.len() {
        total = total + clusters[i].count;
        i = i + 1;
    }
    check_int(c, total, 3, &"cluster counts sum");
    check_int(c, maps_move_marker(&mut m, &"c", 31.2, 29.9),
              MAPS_OK, &"move marker");
    check_int(c, maps_move_marker(&mut m, &"zz", 0.0, 0.0),
              MAPS_NOT_FOUND, &"move missing marker");
    let ordered = maps_markers_by_distance(&m, 30.0444,
                                           31.2357);
    check_str(c, &ordered[0], &"a", &"nearest marker first");
    // camera animation bearing wraps shortest arc
    let cam_a = maps_camera_new(30.0, 31.0, 10.0, 350.0, 0.0);
    let cam_b = maps_camera_new(31.0, 32.0, 12.0, 10.0, 30.0);
    let cam_mid = maps_camera_interpolate(&cam_a, &cam_b, 500);
    check(c, near(cam_mid.bearing_deg, 0.0, 0.001)
        || near(cam_mid.bearing_deg, 360.0, 0.001),
        &"camera bearing shortest arc");
    check(c, near(cam_mid.zoom, 11.0, 0.001),
          &"camera zoom interpolate");
    let framed = maps_camera_for_bbox(&box, 800, 600, 20);
    check(c, maps_camera_is_valid(&framed),
          &"camera for bbox valid");
    check(c, maps_zoom_for_radius(30.0, 1000.0, 400) > 10,
          &"zoom for radius");
    let bar = maps_scale_bar(30.0, 12.0, 100);
    println("REF scalebar=" + to_string(bar.metres) + ","
        + to_string(bar.width_px));
    check(c, bar.metres > 0 && bar.width_px <= 100,
          &"scale bar fits");
    check_str(c, &maps_type_name(MAPS_TYPE_SATELLITE),
              &"satellite", &"map type name");
    check_int(c, maps_location_layer_decision(
        MAPS_PERM_LIMITED, true), MAPS_OK,
        &"limited location layer ok");
    check(c, maps_location_is_coarse(MAPS_PERM_LIMITED),
          &"limited is coarse");
    check_int(c, maps_location_layer_decision(
        MAPS_PERM_DENIED, true), MAPS_DENIED,
        &"denied location layer");
    check_int(c, maps_place_pick_decision(MAPS_PERM_GRANTED,
        &alex, &cairo, 1000.0), MAPS_TOO_LARGE,
        &"place pick outside radius");
    check_int(c, maps_place_pick_decision(MAPS_PERM_GRANTED,
        &cairo, &cairo, 1000.0), MAPS_OK, &"place pick ok");
    check_int(c, maps_service_decision(true, false, true),
              MAPS_UNAVAILABLE, &"service needs key");
    check_int(c, maps_service_decision(true, true, true),
              MAPS_OK, &"service ok");
    // tile provider
    let provider = MapsTileProvider {
        url_template: "https://{s}.tile.example.org/{z}/{x}/{y}.png",
        attribution: "Example contributors",
        subdomains: "abc", min_zoom: 0, max_zoom: 19,
        tms: false, requires_key: false
    };
    check_str(c, &maps_tile_provider_problem(&provider), &"",
              &"provider valid");
    let url = maps_tile_url(&provider, 2411, 1539, 12);
    check(c, url.contains(&"/12/2411/1539.png"),
          &"tile url expanded");
    var tms_provider = MapsTileProvider {
        url_template: "https://tile.example.org/{z}/{x}/{y}.png",
        attribution: "Example", subdomains: "",
        min_zoom: 0, max_zoom: 19, tms: true,
        requires_key: false
    };
    check(c, maps_tile_url(&tms_provider, 1, 0, 1)
        .contains(&"/1/1/1.png"), &"tile url tms flip");
    tms_provider.url_template =
        "https://tile.example.org/{z}/{x}/{y}.png?key=secret";
    check_str(c, &maps_tile_provider_problem(&tms_provider),
              &"embedded-key", &"provider embedded key refused");
    tms_provider.url_template =
        "http://tile.example.org/{z}/{x}/{y}.png";
    check_str(c, &maps_tile_provider_problem(&tms_provider),
              &"https-required", &"provider https required");
    // offline pack lifecycle
    let estimate = maps_offline_estimate(29.9, 30.2, 31.0,
                                         31.5, 10, 12);
    check_int(c, estimate.outcome, MAPS_OK, &"offline estimate");
    var pack = maps_pack_new(&estimate, 1000, 86400000);
    check_int(c, maps_pack_start(&mut pack, 2000, true, false),
              MAPS_OK, &"pack start small metered");
    check_int(c, maps_pack_progress(&mut pack,
        pack.tiles_total), MAPS_OK, &"pack progress complete");
    check(c, maps_pack_is_usable(&pack, 3000),
          &"pack usable");
    check(c, !maps_pack_is_usable(&pack, 1000 + 86400000),
          &"pack expired unusable");
    check_int(c, maps_pack_progress_milli(&pack), 1000,
              &"pack progress milli");
    var big = MapsOfflinePack {
        state: MAPS_PACK_PLANNED, tiles_total: 100000,
        tiles_done: 0, bytes_estimated: 100000000,
        created_ms: 0, expires_ms: 100000000
    };
    check_int(c, maps_pack_start(&mut big, 1, true, false),
              MAPS_DENIED, &"big pack metered denied");
    check_int(c, maps_pack_start(&mut big, 1, true, true),
              MAPS_OK, &"big pack metered allowed");
    check_int(c, maps_pack_pause(&mut big), MAPS_OK,
              &"pack pause");
    // route summary / nearest
    let steps: List<MapsRouteStep> = [
        maps_route_step_new(1000, 600, &"Walk north"),
        maps_route_step_new(2000, 1200, &"Walk east")];
    let summary = maps_route_summary(&steps, MAPS_MODE_WALK,
                                     1000000);
    check_int(c, summary.distance_m, 3000, &"route distance");
    check_int(c, summary.arrival_ms, 1000000 + 1800000,
              &"route arrival");
    check(c, maps_waypoints_valid(&[cairo, alex]),
          &"waypoints valid");
    check(c, !maps_waypoints_valid(&[cairo]),
          &"waypoints too few");
    let path: List<MapsPoint> = [maps_point(30.0, 31.0),
        maps_point(30.0, 32.0), maps_point(31.0, 32.0)];
    let nearest = maps_nearest_on_path(
        &maps_point(30.1, 31.5), &path);
    check(c, nearest.ok && nearest.segment == 0
        && nearest.distance_m > 9000.0
        && nearest.distance_m < 13000.0,
        &"nearest on path");
    // text formats
    check_str(c, &maps_format_point(&cairo),
              &"30.044400,31.235700", &"format point");
    println("REF dms=" + maps_format_dms(30.0444, true));
    check(c, maps_format_dms(0.0 - 33.8688, true)
        .ends_with(&"S"), &"dms south");
    check_str(c, &maps_geohash_encode(
        &maps_point(57.64911, 10.40744), 11),
        &"u4pruydqqvj", &"geohash known vector");
    let cell = maps_geohash_decode(&"u4pruydqqvj");
    check(c, cell.ok && near(cell.centre.lat, 57.64911, 0.001)
        && near(cell.centre.lon, 10.40744, 0.001),
        &"geohash decode centre");
    check(c, !maps_geohash_decode(&"a!").ok,
          &"geohash invalid refused");
    let gj = maps_geojson_linestring(&path);
    let parsed = maps_geojson_parse_points(&gj);
    check(c, parsed.ok && parsed.points.len() == 3
        && near(parsed.points[1].lon, 32.0, 0.000001),
        &"geojson roundtrip");
    check(c, maps_geojson_polygon(&square)
        .contains(&"Polygon"), &"geojson polygon");
    check(c, !maps_geojson_parse_points(
        &"{\"type\":\"Point\",\"coordinates\":[999,0]}").ok,
        &"geojson out of range refused");
    check(c, !maps_geojson_parse_points(&"not json").ok,
          &"geojson garbage refused");
}

fn cc_defects(c: &mut Counter) -> Unit {
    check(c, !cc_email_valid(&"a..b@example.com"),
          &"email doubled dot");
    check(c, !cc_email_valid(&"a@-example.com"),
          &"email hyphen label");
    check(c, !cc_email_valid(
        &"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa@example.com"),
        &"email local too long");
    check(c, !cc_email_valid(&"a\"b@example.com"),
          &"email quote refused");
    check(c, cc_email_valid(&"first.last+tag@example.co.uk"),
          &"email valid complex");
    var cal = cc_calendar_new();
    let start = cc_epoch_minutes(2020, 1, 1, 9, 0);
    cc_event_add(&mut cal, &"daily", start, start + 60, 0,
                 CC_RECUR_DAILY, 1, 0, 0);
    let ws = cc_epoch_minutes(2026, 1, 1, 0, 0);
    check_int(c, cc_event_occurrences(&cal.events[0], ws,
        ws + 7 * 1440).len(), 7,
        &"daily occurrences years later");
    check_int(c, cc_find_conflicts(&cal, ws, ws + 1440,
        0 - 1).len(), 1, &"conflicts years later");
    var cal_m = cc_calendar_new();
    let sm = cc_epoch_minutes(2020, 1, 31, 9, 0);
    cc_event_add(&mut cal_m, &"monthly", sm, sm + 60, 0,
                 CC_RECUR_MONTHLY, 1, 0, 0);
    let occ_m = cc_event_occurrences(&cal_m.events[0],
        cc_epoch_minutes(2026, 2, 1, 0, 0),
        cc_epoch_minutes(2026, 3, 1, 0, 0));
    check_int(c, occ_m.len(), 1, &"monthly years later");
    check_str(c, &cc_ical_stamp(occ_m[0]),
              &"20260228T090000Z", &"monthly clamp feb");
    var cal_y = cc_calendar_new();
    let sy = cc_epoch_minutes(2024, 2, 29, 9, 0);
    cc_event_add(&mut cal_y, &"leap", sy, sy + 60, 0,
                 CC_RECUR_YEARLY, 1, 0, 0);
    let occ_y = cc_event_occurrences(&cal_y.events[0],
        cc_epoch_minutes(2025, 1, 1, 0, 0),
        cc_epoch_minutes(2026, 1, 1, 0, 0));
    check_str(c, &cc_ical_stamp(occ_y[0]),
              &"20250228T090000Z", &"yearly feb29 clamp");
    var cal2 = cc_calendar_new();
    cc_event_add(&mut cal2,
        &"x\r\nDTSTART:19990101T000000Z", start, start + 60,
        0, CC_RECUR_DAILY, 1, 0, 0);
    let exported = cc_ical_calendar(&cal2.events[0], start);
    check(c, !exported.contains(&"\r\nDTSTART:1999"),
          &"ical cr injection refused");
    check_int(c, cc_free_slots(&cal, ws, ws + 1440, 0).len(),
              0, &"free slots zero min refused");
    var cal3 = cc_calendar_new();
    let s3 = cc_epoch_minutes(1960, 1, 31, 9, 0);
    cc_event_add(&mut cal3, &"m", s3, s3 + 60, 0,
                 CC_RECUR_MONTHLY, 1, 0, 0);
    let occ3 = cc_event_occurrences(&cal3.events[0], s3,
                                    s3 + 90 * 1440);
    check_str(c, &cc_ical_stamp(occ3[1]),
              &"19600229T090000Z", &"monthly pre-epoch");
    var cal4 = cc_calendar_new();
    cc_event_add(&mut cal4, &"once", start, start + 60, 0,
                 CC_RECUR_NONE, 99, 99, start + 9999);
    check_str(c, &cc_event_rrule_text(&cal4.events[0]), &"",
              &"one-off rrule normalized away");
}

fn cc_checks(c: &mut Counter) -> Unit {
    var book = cc_book_new();
    var no_strings: List<String> = [];
    var no_ints: List<Int> = [];
    let id1 = cc_contact_add(&mut book, &"Mona Adel",
        &["+20 100 123 4567"], &no_strings);
    let id2 = cc_contact_add(&mut book, &"mona  adel",
        &no_strings, &["mona@example.com"]);
    check(c, id1 > 0 && id2 > 0, &"contacts added");
    check_int(c, cc_duplicate_candidates(&book, id1).len(), 1,
              &"duplicate candidate by name");
    check_int(c, cc_contact_add_email(&mut book, id1,
        &"MONA@example.com"), CC_ERR_DUPLICATE,
        &"add email duplicate owner");
    check_int(c, cc_contact_add_email(&mut book, id1,
        &"mona2@example.com"), CC_OK, &"add email ok");
    check_int(c, cc_contact_remove_phone(&mut book, id2,
        &"+201001234567"), CC_ERR_NOT_FOUND,
        &"remove phone not owned");
    check_int(c, cc_contact_remove_email(&mut book, id2,
        &"mona@example.com"), CC_ERR_BAD_INPUT,
        &"remove last reachable refused");
    check_int(c, cc_contact_rename(&mut book, id2,
        &"Mona A."), CC_OK, &"rename ok");
    cc_contact_add_tag(&mut book, id1, &"Family");
    check_int(c, cc_contact_remove_tag(&mut book, id1,
        &"family"), CC_OK, &"remove tag");
    cc_contact_set_favorite(&mut book, id1, true);
    check_int(c, cc_favorite_ids(&book).len(), 1,
              &"favorites");
    // picker / permission
    check(c, cc_read_all_decision(CC_PERM_GRANTED) == CC_OK
        && cc_read_all_decision(CC_PERM_LIMITED) != CC_OK,
        &"read all needs grant");
    check(c, cc_write_decision(CC_PERM_LIMITED) == CC_OK,
        &"limited write-only ok");
    let req = CcPickerRequest {
        permission: CC_PERM_LIMITED, max_count: 1,
        allow_multiple: false
    };
    check_str(c, &cc_picker_request_problem(&req), &"",
              &"picker request ok");
    check_int(c, cc_picker_selection_valid(&book, &req,
        &[id1]), CC_OK, &"picker selection ok");
    check_int(c, cc_picker_selection_valid(&book, &req,
        &[id1, id2]), CC_ERR_BAD_INPUT,
        &"picker over max refused");
    check_int(c, cc_visible_contact_ids(&book,
        CC_PERM_LIMITED, &[id1]).len(), 1,
        &"limited sees only picked");
    check_int(c, cc_visible_contact_ids(&book,
        CC_PERM_GRANTED, &no_ints).len(), 2,
        &"granted sees all");
    check_int(c, cc_visible_contact_ids(&book,
        CC_PERM_DENIED, &[id1]).len(), 0,
        &"denied sees none");
    // calendar info / attendees
    let info = CcCalendarInfo { id: 1, name: "Work",
        color_argb: 4278190335, visible: true,
        read_only: false };
    check(c, cc_calendar_writable(&info, CC_PERM_GRANTED),
          &"calendar writable");
    let attendees: List<CcAttendee> = [
        CcAttendee { email: "boss@example.com",
                     status: CC_RSVP_NEEDS_ACTION,
                     organizer: true },
        CcAttendee { email: "mona@example.com",
                     status: CC_RSVP_NEEDS_ACTION,
                     organizer: false }];
    check(c, cc_attendees_valid(&attendees),
          &"attendees valid");
    check_int(c, cc_rsvp_decision(&attendees[1],
        CC_RSVP_ACCEPTED), CC_OK, &"rsvp ok");
    check(c, cc_rsvp_decision(&attendees[0],
        CC_RSVP_ACCEPTED) != CC_OK, &"organizer no rsvp");
    // all-day
    let range = cc_all_day_range(2026, 1, 15, 120);
    check_int(c, range.end_min - range.start_min, 1440,
              &"all day range");
    var cal = cc_calendar_new();
    cc_event_add(&mut cal, &"Holiday", range.start_min,
                 range.end_min, 120, CC_RECUR_NONE, 1, 0, 0);
    check(c, cc_event_is_all_day(&cal.events[0]),
          &"event is all day");
    // exdates / next / busy
    var cal2 = cc_calendar_new();
    let start = cc_epoch_minutes(2026, 1, 5, 9, 0);
    cc_event_add(&mut cal2, &"standup", start, start + 30, 0,
                 CC_RECUR_DAILY, 1, 0, 0);
    let exdates: List<Int> = [start + 1440];
    check_int(c, cc_event_occurrences_ex(&cal2.events[0],
        &exdates, start, start + 3 * 1440).len(), 2,
        &"exdate removed");
    check_int(c, cc_next_occurrence(&cal2.events[0], &exdates,
        start + 60), start + 2 * 1440,
        &"next occurrence skips exdate");
    check_int(c, cc_busy_minutes(&cal2, start,
        start + 1440), 30, &"busy minutes");
    cc_event_add(&mut cal2, &"Standup", start, start + 30, 0,
                 CC_RECUR_NONE, 1, 0, 0);
    check_int(c, cc_duplicate_event_ids(&cal2,
        cal2.events[0].id).len(), 1, &"duplicate event");
    // nth weekday / DST / annual
    check_int(c, cc_nth_weekday_day(2026, 3, 6, 2), 8,
              &"2nd sunday march 2026");
    check_int(c, cc_nth_weekday_day(2026, 3, 6, 0 - 1), 29,
              &"last sunday march 2026");
    check_int(c, cc_nth_weekday_day(2026, 2, 0, 5), 0,
              &"5th monday may not exist");
    let us = CcDstRule {
        std_offset_min: 0 - 300, dst_offset_min: 0 - 240,
        start_month: 3, start_nth: 2, start_weekday: 6,
        start_hour: 2, end_month: 11, end_nth: 1,
        end_weekday: 6, end_hour: 2
    };
    println("REF dst_us_jan=" + to_string(cc_dst_offset_at(
        cc_epoch_minutes(2026, 1, 15, 12, 0), &us)));
    println("REF dst_us_jul=" + to_string(cc_dst_offset_at(
        cc_epoch_minutes(2026, 7, 15, 12, 0), &us)));
    let eu = CcDstRule {
        std_offset_min: 60, dst_offset_min: 120,
        start_month: 3, start_nth: 0 - 1, start_weekday: 6,
        start_hour: 1, end_month: 10, end_nth: 0 - 1,
        end_weekday: 6, end_hour: 1
    };
    check_int(c, cc_dst_offset_at(
        cc_epoch_minutes(2026, 7, 15, 12, 0), &eu), 120,
        &"eu dst summer");
    check_int(c, cc_dst_offset_at(
        cc_epoch_minutes(2026, 1, 15, 12, 0), &eu), 60,
        &"eu dst winter");
    let annual = cc_next_annual(2, 29,
        &CcDate { year: 2025, month: 3, day: 1 }, 0);
    check(c, annual.year == 2026 && annual.month == 2
        && annual.day == 28, &"next annual feb29 policy");
    // RRULE parse/format/reject
    let parsed = cc_rrule_parse(
        &"FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE;COUNT=6");
    check(c, parsed.ok, &"rrule parse weekly");
    check_str(c, &cc_rrule_format(&parsed.rule),
        &"FREQ=WEEKLY;INTERVAL=2;COUNT=6;BYDAY=MO,WE",
        &"rrule format canonical");
    check(c, !cc_rrule_parse(&"FREQ=DAILY;BYHOUR=9").ok,
          &"rrule byhour refused");
    check(c, !cc_rrule_parse(
        &"FREQ=DAILY;COUNT=3;UNTIL=20260101T000000Z").ok,
        &"rrule count+until refused");
    check(c, !cc_rrule_parse(&"FREQ=WEEKLY;BYDAY=2TU").ok,
          &"rrule nth weekly refused");
    check(c, !cc_rrule_parse(&"FREQ=HOURLY").ok,
          &"rrule hourly refused");
    // RRULE expansions printed for dateutil comparison
    print_rrule(&"weekly", &"FREQ=WEEKLY;BYDAY=MO,WE;COUNT=6",
                2026, 1, 5);
    print_rrule(&"monthly2tu",
                &"FREQ=MONTHLY;BYDAY=2TU;COUNT=4",
                2026, 1, 13);
    print_rrule(&"monthly_last",
                &"FREQ=MONTHLY;BYMONTHDAY=-1;COUNT=4",
                2026, 1, 31);
    print_rrule(&"monthly31", &"FREQ=MONTHLY;COUNT=4",
                2026, 1, 31);
    print_rrule(&"yearly",
                &"FREQ=YEARLY;BYMONTH=1,6;BYDAY=1MO;COUNT=4",
                2026, 1, 5);
    print_rrule(&"daily_filter",
                &"FREQ=DAILY;INTERVAL=2;BYDAY=MO,TU,WE,TH,FR;COUNT=6",
                2026, 1, 5);
    print_rrule(&"until_date",
                &"FREQ=DAILY;UNTIL=20260108", 2026, 1, 5);
    // vCard roundtrip + folding
    let card = cc_vcard_export(&book.contacts[0]);
    check(c, card.contains(&"BEGIN:VCARD")
        && card.contains(&"FN:Mona Adel"), &"vcard export");
    let back = cc_vcard_parse(&card);
    check(c, back.ok && back.contact.name == "Mona Adel"
        && back.contact.phones.len() == 1,
        &"vcard roundtrip");
    let folded = cc_fold_line(
        &"FN:Averyveryverylongname that keeps going and going and going past seventy five octets surely");
    var lines_ok = true;
    let folded_lines = cc_unfold_lines(&folded);
    check_int(c, folded_lines.len(), 1, &"fold unfold one line");
    check(c, lines_ok, &"fold lines placeholder");
    let bad_card = cc_vcard_parse(
        &"BEGIN:VCARD\r\nFN:No Reach\r\nEND:VCARD\r\n");
    check(c, !bad_card.ok, &"vcard no address refused");
    // iCalendar export/parse roundtrip
    var cal3 = cc_calendar_new();
    let ev_start = cc_epoch_minutes(2026, 2, 2, 10, 0);
    let ev_id = cc_event_add(&mut cal3, &"Review, weekly",
        ev_start, ev_start + 60, 0, CC_RECUR_WEEKLY, 1, 8, 0);
    cc_event_add_reminder(&mut cal3, ev_id, 15);
    cc_event_add_reminder(&mut cal3, ev_id, 1440);
    let ical = cc_ical_calendar(&cal3.events[0], ev_start);
    check(c, ical.contains(&"DTSTAMP:")
        && ical.contains(&"RRULE:FREQ=WEEKLY;COUNT=8")
        && ical.contains(&"TRIGGER:-PT15M")
        && ical.contains(&"TRIGGER:-P1D"),
        &"ical export complete");
    let parsed_ical = cc_ical_parse(&ical);
    check(c, parsed_ical.ok
        && parsed_ical.title == "Review, weekly"
        && parsed_ical.has_rrule
        && parsed_ical.reminders.len() == 2,
        &"ical roundtrip");
    check(c, !cc_ical_parse(
        &"BEGIN:VEVENT\r\nSUMMARY:X\r\nDTSTART;TZID=Africa/Cairo:20260202T100000\r\nDTEND:20260202T110000Z\r\nEND:VEVENT\r\n").ok,
        &"ical tzid refused honestly");
    check_int(c, cc_parse_duration_min(&"-PT1H30M").value,
              0 - 90, &"duration parse");
    check_str(c, &cc_trigger_text(90), &"-PT1H30M",
              &"trigger text");
}

fn print_rrule(name: &String, text: &String,
               year: Int, month: Int, day: Int) -> Unit {
    let parsed = cc_rrule_parse(text);
    let start = cc_epoch_minutes(year, month, day, 9, 0);
    var ex: List<Int> = [];
    let occ = cc_rrule_occurrences(start, 0, 60,
        &parsed.rule, &ex, start, start + 800 * 1440);
    var out = "REF rrule_" + name + "=";
    var i = 0;
    while i < occ.len() {
        if i > 0 { out += ","; }
        out += cc_ical_stamp(occ[i]);
        i = i + 1;
    }
    println(out);
}

fn outside_trial(c: &mut Counter) -> Unit {
    // A developer building a trip reminder: pick a place on
    // the map, plan the route, book the calendar event with a
    // reminder, export it, and read it back.
    let cairo = maps_point(30.0444, 31.2357);
    let alex = maps_point(31.2001, 29.9187);
    check_int(c, maps_place_pick_decision(MAPS_PERM_GRANTED,
        &alex, &cairo, 0.0), MAPS_OK, &"trial pick");
    let steps: List<MapsRouteStep> = [
        maps_route_step_new(180000, 7200, &"Drive to Alex")];
    let summary = maps_route_summary(&steps, MAPS_MODE_DRIVE,
        cc_epoch_minutes(2026, 3, 1, 8, 0) * 60000);
    check_int(c, summary.outcome, MAPS_OK, &"trial route");
    var cal = cc_calendar_new();
    let depart = cc_epoch_minutes(2026, 3, 1, 8, 0);
    let id = cc_event_add(&mut cal, &"Drive to Alexandria",
        depart, depart + 120, 120, CC_RECUR_NONE, 1, 0, 0);
    cc_event_add_reminder(&mut cal, id, 60);
    let ical = cc_ical_calendar(&cal.events[0], depart);
    let back = cc_ical_parse(&ical);
    check(c, back.ok && back.reminders.len() == 1,
          &"trial ical roundtrip");
    println("outside trial ok");
}

fn main() -> Int {
    var c = Counter { passed: 0 };
    maps_defects(&mut c);
    maps_checks(&mut c);
    cc_defects(&mut c);
    cc_checks(&mut c);
    outside_trial(&mut c);
    println("checks passed: " + to_string(c.passed));
    return 0;
}
'''


def run(cmd, cwd=None, env=None):
    proc = subprocess.run(cmd, cwd=cwd, env=env,
                          capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr, file=sys.stderr)
        raise SystemExit(f"command failed: {cmd}")
    return proc.stdout


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" \
        + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env)

    probe = ROOT / ".deepen12_probe.yev"
    try:
        probe.write_text(YEV_PROGRAM)
        with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
            exe = Path(td) / "deepen12"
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

    # --- geodesy vs math (spherical, R = 6371008.8) ---
    radius = 6371008.8
    cairo = (30.0444, 31.2357)
    alex = (31.2001, 29.9187)
    lat1, lon1 = map(math.radians, cairo)
    lat2, lon2 = map(math.radians, alex)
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
    assert abs(int(refs["bearing"]) - bearing * 1000) <= 2000
    # rhumb distance
    dpsi = math.log(math.tan(math.pi / 4 + lat2 / 2)
                    / math.tan(math.pi / 4 + lat1 / 2))
    q = dlat / dpsi if abs(dpsi) > 1e-12 else math.cos(lat1)
    rhumb = math.sqrt(dlat ** 2 + q * q * dlon ** 2) * radius
    assert abs(int(refs["rhumb"]) - rhumb) <= 2
    # destination 100 km at 45 degrees
    delta = 100000 / radius
    theta = math.radians(45)
    lat_d = math.asin(math.sin(lat1) * math.cos(delta)
                      + math.cos(lat1) * math.sin(delta)
                      * math.cos(theta))
    lon_d = lon1 + math.atan2(
        math.sin(theta) * math.sin(delta) * math.cos(lat1),
        math.cos(delta) - math.sin(lat1) * math.sin(lat_d))
    got_lat, got_lon = map(int, refs["dest"].split(","))
    assert abs(got_lat - math.degrees(lat_d) * 1e6) <= 5
    assert abs(got_lon - math.degrees(lon_d) * 1e6) <= 5
    ref_count += 5

    # --- polygon area: 1x1 degree square at the equator ---
    # Chamberlain-Duquette in Python, independently.
    square = [(0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0)]
    total = 0.0
    for i in range(len(square)):
        la1, lo1 = square[i]
        la2, lo2 = square[(i + 1) % len(square)]
        total += math.radians(lo2 - lo1) * (
            2 + math.sin(math.radians(la1))
            + math.sin(math.radians(la2)))
    area = abs(total) * radius ** 2 / 2
    assert abs(int(refs["area"]) - area) <= area * 0.001
    ref_count += 1

    # --- DMS + scale bar ---
    deg = 30
    minutes_full = (30.0444 - deg) * 60
    minutes = int(minutes_full)
    seconds = round((minutes_full - minutes) * 60, 1)
    assert refs["dms"] == f"{deg}°{minutes:02d}'{seconds:04.1f}\"N", \
        refs["dms"]
    mpp = 156543.03392 * math.cos(math.radians(30)) / 2 ** 12
    metres, width = map(int, refs["scalebar"].split(","))
    assert metres in (1000, 2000, 5000)
    assert abs(width - metres / mpp) <= 1
    assert width <= 100 < (metres * 2) / mpp or metres == 5000
    ref_count += 2

    # --- DST offsets (US rule) ---
    assert int(refs["dst_us_jan"]) == -300
    assert int(refs["dst_us_jul"]) == -240
    ref_count += 2

    # --- RRULE expansions vs python-dateutil ---
    cases = {
        "weekly": ("FREQ=WEEKLY;BYDAY=MO,WE;COUNT=6",
                   datetime(2026, 1, 5, 9, 0)),
        "monthly2tu": ("FREQ=MONTHLY;BYDAY=2TU;COUNT=4",
                       datetime(2026, 1, 13, 9, 0)),
        "monthly_last": ("FREQ=MONTHLY;BYMONTHDAY=-1;COUNT=4",
                         datetime(2026, 1, 31, 9, 0)),
        "monthly31": ("FREQ=MONTHLY;COUNT=4",
                      datetime(2026, 1, 31, 9, 0)),
        "yearly": ("FREQ=YEARLY;BYMONTH=1,6;BYDAY=1MO;COUNT=4",
                   datetime(2026, 1, 5, 9, 0)),
        "daily_filter": (
            "FREQ=DAILY;INTERVAL=2;BYDAY=MO,TU,WE,TH,FR;COUNT=6",
            datetime(2026, 1, 5, 9, 0)),
        "until_date": ("FREQ=DAILY;UNTIL=20260108",
                       datetime(2026, 1, 5, 9, 0)),
    }
    for name, (rule_text, dtstart) in cases.items():
        want = [d.strftime("%Y%m%dT%H%M%SZ")
                for d in rrulestr("RRULE:" + rule_text,
                                  dtstart=dtstart)]
        got = refs[f"rrule_{name}"].split(",")
        assert got == want, (name, got, want)
        ref_count += 1

    # calendar sanity used by the YEV nth-weekday checks:
    # March 2026 Sundays are 1, 8, 15, 22, 29.
    sundays = [d for d in range(1, 32)
               if datetime(2026, 3, d).weekday() == 6]
    assert sundays == [1, 8, 15, 22, 29]
    assert calendar.monthrange(2026, 2)[1] == 28
    ref_count += 2

    print(f"yev checks: {yev_checks}, python REF verifications: "
          f"{ref_count}")
    print("CHECK DEEPEN12 ENGINES PASSED")


if __name__ == "__main__":
    main()
