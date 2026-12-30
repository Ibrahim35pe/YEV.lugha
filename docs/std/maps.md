# `std/maps.yev`

YEV maps engine (written in YEV): the platform-independent
model of a phone map -- Web Mercator tile mathematics, camera
state, markers with grid clustering, encoded polylines, route
summaries and offline-region estimation.

Honest scope: no map tiles are fetched, no map is rendered and
no routing service is called here. The platform adapter owns
the real map view and tile source; this engine computes the
exact tile coordinates, zoom-to-fit, clustering, polyline
encoding (the standard Google encoded-polyline format, byte for
byte) and offline download size that the adapter and UI need,
so those decisions are testable without a network or a screen.
Attribution is a required field of the map model: a map without
a data-source attribution is invalid, not merely impolite.

Coordinates are decimal degrees; latitude for Mercator purposes
is clamped to +-85.05112878 (where the projection ends), zoom
levels are 0..22. Distances are haversine on a spherical Earth
(~0.5%), ETAs use declared per-mode speeds -- planning numbers,
not live traffic.

## Status

**(2) complete except deferred device/platform proof** — component `maps`; audit basis: closure16-d (2) list #8. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/maps.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/maps.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/maps.yev (see docs/std/maps.md).
// Build and run: yevc run examples/std/maps.yev
// Expected stdout:
// outcome=ok
// clamp=1
// blank=true
import "../../std/maps.yev";

fn main() -> Int {
    println("outcome=" + maps_outcome_name(MAPS_OK));
    println("clamp=" + to_string(maps_clamp(2.5, 0.0, 1.0)));
    println("blank=" + to_string(maps_is_blank(&"")));
    return 0;
}
```

Output:

```output
outcome=ok
clamp=1
blank=true
```

## Types

- `struct MapsPoint`
- `struct MapsCamera`
- `struct MapsMarker`
- `struct MapsMap`
- `struct MapsBBox`
- `struct MapsPolylineResult`
- `struct MapsRouteStep`
- `struct MapsOfflineEstimate`
- `struct MapsDecodeValue`
- `struct MapsCircle`
- `struct MapsOverlayStyle`
- `struct MapsCluster`
- `struct MapsScaleBar`
- `struct MapsGestures`
- `struct MapsTileProvider`
- `struct MapsOfflinePack`
- `struct MapsRouteSummary`
- `struct MapsNearestOnPath`
- `struct MapsGeohashCell`
- `struct MapsParseNumber`

## Constants

`MAPS_OK`, `MAPS_DENIED`, `MAPS_UNAVAILABLE`, `MAPS_INVALID`, `MAPS_DUPLICATE`, `MAPS_NOT_FOUND`, `MAPS_TOO_LARGE`, `MAPS_MODE_WALK`, `MAPS_MODE_BIKE`, `MAPS_MODE_DRIVE`, `MAPS_MODE_TRANSIT`, `MAPS_MIN_ZOOM`, `MAPS_MAX_ZOOM`, `MAPS_TILE_PX`, `MAPS_AVG_TILE_BYTES`, `MAPS_MAX_OFFLINE_BYTES`, `MAPS_PI`, `MAPS_EARTH_RADIUS_M`, `MAPS_MAX_MERCATOR_LAT`, `MAPS_TYPE_NORMAL`, `MAPS_TYPE_SATELLITE`, `MAPS_TYPE_TERRAIN`, `MAPS_TYPE_HYBRID`, `MAPS_TYPE_NONE`, `MAPS_PERM_GRANTED`, `MAPS_PERM_LIMITED`, `MAPS_PERM_DENIED`, `MAPS_PERM_DENIED_FOREVER`, `MAPS_PERM_UNAVAILABLE`, `MAPS_PACK_PLANNED`, `MAPS_PACK_DOWNLOADING`, `MAPS_PACK_PAUSED`, `MAPS_PACK_COMPLETE`, `MAPS_PACK_FAILED`, `MAPS_PACK_EXPIRED`

## Functions

169 top-level functions. Methods on the types above are documented by their declarations in `std/maps.yev` and by `yevc doc std/maps.yev`.

```text
fn maps_slice_boundary(data: &String, at: Int) -> Bool
fn maps_byte_slice(data: &String, start: Int, end: Int) -> String
fn maps_join_pieces(parts: List<String>) -> String
fn maps_copy(s: &String) -> String
fn maps_is_blank(s: &String) -> Bool
fn maps_outcome_name(outcome: Int) -> String
fn maps_is_nan(x: Float) -> Bool
fn maps_is_finite(x: Float) -> Bool
fn maps_abs(x: Float) -> Float
fn maps_clamp(x: Float, lo: Float, hi: Float) -> Float
fn maps_fmod_360(x: Float) -> Float
fn maps_bytes_eq_at(text: &String, at: Int, needle: &String) -> Bool
fn maps_sqrt(x: Float) -> Float
fn maps_ph_two_over_pi() -> List<Int>
fn maps_reduce_pi2_huge(x: Float) -> (Float, Int)
fn maps_sin_kernel67(x: Float) -> Float
fn maps_cos_kernel67(x: Float) -> Float
fn maps_sin_cos_huge(x: Float) -> (Float, Float)
fn maps_sin(x: Float) -> Float
fn maps_cos(x: Float) -> Float
fn maps_atan(x: Float) -> Float
fn maps_atan2(y: Float, x: Float) -> Float
fn maps_ln(x: Float) -> Float
fn maps_log2(x: Float) -> Float
fn maps_exp(x: Float) -> Float
fn maps_sinh(x: Float) -> Float
fn maps_deg_to_rad(deg: Float) -> Float
fn maps_rad_to_deg(rad: Float) -> Float
fn maps_normalize_lon(lon: Float) -> Float
fn maps_point(lat: Float, lon: Float) -> MapsPoint
fn maps_point_is_valid(p: &MapsPoint) -> Bool
fn maps_distance_m(a: &MapsPoint, b: &MapsPoint) -> Float
fn maps_tiles_per_side(zoom: Int) -> Int
fn maps_zoom_is_valid(zoom: Int) -> Bool
fn maps_tile_x(lon: Float, zoom: Int) -> Int
fn maps_mercator_y_fraction(lat: Float) -> Float
fn maps_tile_y(lat: Float, zoom: Int) -> Int
fn maps_tile_lon(x: Int, zoom: Int) -> Float
fn maps_tile_lat(y: Int, zoom: Int) -> Float
fn maps_meters_per_pixel(lat: Float, zoom: Int) -> Float
fn maps_fit_zoom(min_lat: Float, max_lat: Float, min_lon: Float, max_lon: Float, viewport_w_px: Int, viewport_h_px: Int, padding_px: Int) -> Int
fn maps_camera_new(lat: Float, lon: Float, zoom: Float, bearing_deg: Float, tilt_deg: Float) -> MapsCamera
fn maps_camera_is_valid(c: &MapsCamera) -> Bool
fn maps_camera_clamp(c: &MapsCamera) -> MapsCamera
fn maps_visible_bbox(c: &MapsCamera, viewport_w_px: Int, viewport_h_px: Int) -> MapsBBox
fn maps_bbox_is_valid(box: &MapsBBox) -> Bool
fn maps_bbox_contains(box: &MapsBBox, p: &MapsPoint) -> Bool
fn maps_map_new(attribution: &String) -> MapsMap
fn maps_map_is_valid(m: &MapsMap) -> Bool
fn maps_marker_new(id: &String, title: &String, lat: Float, lon: Float) -> MapsMarker
fn maps_find_marker(m: &MapsMap, id: &String) -> Int
fn maps_add_marker(m: &mut MapsMap, marker: MapsMarker) -> Int
fn maps_remove_marker(m: &mut MapsMap, id: &String) -> Int
fn maps_marker_count(m: &MapsMap) -> Int
fn maps_markers_in_bbox(m: &MapsMap, box: &MapsBBox) -> List<String>
fn maps_nearest_marker(m: &MapsMap, lat: Float, lon: Float) -> String
fn maps_cluster_sizes(m: &MapsMap, zoom: Int, cell_px: Int) -> List<Int>
fn maps_cluster_count(m: &MapsMap, zoom: Int, cell_px: Int) -> Int
fn maps_round_e5(degrees: Float) -> Int
fn maps_encode_value(value: Int) -> String
fn maps_polyline_encode(points: &List<MapsPoint>) -> String
fn maps_decode_value(s: &String, at: Int) -> MapsDecodeValue
fn maps_polyline_decode(s: &String) -> MapsPolylineResult
fn maps_path_length_m(points: &List<MapsPoint>) -> Float
fn maps_route_step_new(distance_m: Int, duration_s: Int, instruction: &String) -> MapsRouteStep
fn maps_route_steps_valid(steps: &List<MapsRouteStep>) -> Bool
fn maps_saturating_add(a: Int, b: Int) -> Int
fn maps_route_total_distance_m(steps: &List<MapsRouteStep>) -> Int
fn maps_route_total_duration_s(steps: &List<MapsRouteStep>) -> Int
fn maps_mode_speed_milli_mps(mode: Int) -> Int
fn maps_eta_seconds(distance_m: Int, mode: Int) -> Int
fn maps_tile_count_at_zoom(min_lat: Float, max_lat: Float, min_lon: Float, max_lon: Float, zoom: Int) -> Int
fn maps_offline_estimate(min_lat: Float, max_lat: Float, min_lon: Float, max_lon: Float, min_zoom: Int, max_zoom: Int) -> MapsOfflineEstimate
fn maps_quadkey(tile_x: Int, tile_y: Int, zoom: Int) -> String
fn maps_tile_neighbors(tile_x: Int, tile_y: Int, zoom: Int) -> List<Int>
fn maps_simplify_path(points: &List<MapsPoint>, tolerance_m: Float) -> List<MapsPoint>
fn maps_point_segment_m(p: &MapsPoint, a: &MapsPoint, b: &MapsPoint) -> Float
fn maps_saturating_mul_cap(a: Int, b: Int) -> Int
fn maps_meters_per_pixel_zoom(lat: Float, zoom: Float) -> Float
fn maps_tan(x: Float) -> Float
fn maps_asin(x: Float) -> Float
fn maps_acos(x: Float) -> Float
fn maps_normalize_bearing(deg: Float) -> Float
fn maps_bearing_deg(a: &MapsPoint, b: &MapsPoint) -> Float
fn maps_final_bearing_deg(a: &MapsPoint, b: &MapsPoint) -> Float
fn maps_destination(a: &MapsPoint, bearing_deg: Float, distance_m: Float) -> MapsPoint
fn maps_midpoint(a: &MapsPoint, b: &MapsPoint) -> MapsPoint
fn maps_cross_track_m(p: &MapsPoint, a: &MapsPoint, b: &MapsPoint) -> Float
fn maps_along_track_m(p: &MapsPoint, a: &MapsPoint, b: &MapsPoint) -> Float
fn maps_rhumb_bearing_deg(a: &MapsPoint, b: &MapsPoint) -> Float
fn maps_rhumb_distance_m(a: &MapsPoint, b: &MapsPoint) -> Float
fn maps_interpolate(a: &MapsPoint, b: &MapsPoint, fraction_milli: Int) -> MapsPoint
fn maps_bbox_of_points(points: &List<MapsPoint>) -> MapsBBox
fn maps_bbox_center(box: &MapsBBox) -> MapsPoint
fn maps_bbox_expand_m(box: &MapsBBox, metres: Float) -> MapsBBox
fn maps_bbox_intersects(a: &MapsBBox, b: &MapsBBox) -> Bool
fn maps_polygon_perimeter_m(points: &List<MapsPoint>) -> Float
fn maps_polygon_area_m2(points: &List<MapsPoint>) -> Float
fn maps_point_in_polygon(p: &MapsPoint, points: &List<MapsPoint>) -> Bool
fn maps_circle_is_valid(c: &MapsCircle) -> Bool
fn maps_circle_contains(c: &MapsCircle, p: &MapsPoint) -> Bool
fn maps_circles_intersect(a: &MapsCircle, b: &MapsCircle) -> Bool
fn maps_circle_bbox(c: &MapsCircle) -> MapsBBox
fn maps_overlay_style_is_valid(s: &MapsOverlayStyle) -> Bool
fn maps_polyline_overlay_is_valid(points: &List<MapsPoint>, style: &MapsOverlayStyle) -> Bool
fn maps_polygon_overlay_is_valid(points: &List<MapsPoint>, style: &MapsOverlayStyle) -> Bool
fn maps_clusters(m: &MapsMap, zoom: Int, cell_px: Int) -> List<MapsCluster>
fn maps_move_marker(m: &mut MapsMap, id: &String, lat: Float, lon: Float) -> Int
fn maps_markers_by_distance(m: &MapsMap, lat: Float, lon: Float) -> List<String>
fn maps_camera_interpolate(a: &MapsCamera, b: &MapsCamera, fraction_milli: Int) -> MapsCamera
fn maps_camera_for_bbox(box: &MapsBBox, viewport_w_px: Int, viewport_h_px: Int, padding_px: Int) -> MapsCamera
fn maps_zoom_for_radius(lat: Float, radius_m: Float, viewport_px: Int) -> Int
fn maps_scale_bar(lat: Float, zoom: Float, max_width_px: Int) -> MapsScaleBar
fn maps_type_name(map_type: Int) -> String
fn maps_location_layer_decision(permission: Int, provider_available: Bool) -> Int
fn maps_location_is_coarse(permission: Int) -> Bool
fn maps_place_pick_decision(permission: Int, picked: &MapsPoint, anchor: &MapsPoint, radius_m: Float) -> Int
fn maps_service_decision(provider_available: Bool, has_api_key: Bool, online: Bool) -> Int
fn maps_count_occurrences(s: &String, needle: &String) -> Int
fn maps_tile_provider_problem(p: &MapsTileProvider) -> String
fn maps_replace_all(s: &String, needle: &String, replacement: &String) -> String
fn maps_codepoint_string(s: &String, index: Int) -> String
fn maps_codepoint_count(s: &String) -> Int
fn maps_tile_url(p: &MapsTileProvider, tile_x: Int, tile_y: Int, zoom: Int) -> String
fn maps_pack_new(estimate: &MapsOfflineEstimate, now_ms: Int, ttl_ms: Int) -> MapsOfflinePack
fn maps_pack_start(pack: &mut MapsOfflinePack, now_ms: Int, metered: Bool, metered_allowed: Bool) -> Int
fn maps_pack_progress(pack: &mut MapsOfflinePack, tiles_done: Int) -> Int
fn maps_pack_pause(pack: &mut MapsOfflinePack) -> Int
fn maps_pack_fail(pack: &mut MapsOfflinePack) -> Int
fn maps_pack_is_usable(pack: &MapsOfflinePack, now_ms: Int) -> Bool
fn maps_pack_progress_milli(pack: &MapsOfflinePack) -> Int
fn maps_mode_name(mode: Int) -> String
fn maps_waypoints_valid(points: &List<MapsPoint>) -> Bool
fn maps_route_summary(steps: &List<MapsRouteStep>, mode: Int, depart_ms: Int) -> MapsRouteSummary
fn maps_nearest_on_path(p: &MapsPoint, points: &List<MapsPoint>) -> MapsNearestOnPath
fn maps_format_fixed(value: Float, decimals: Int) -> String
fn maps_format_point(p: &MapsPoint) -> String
fn maps_format_dms(value: Float, is_lat: Bool) -> String
fn maps_geohash_encode(p: &MapsPoint, precision: Int) -> String
fn maps_geohash_decode(hash: &String) -> MapsGeohashCell
fn maps_geojson_point(p: &MapsPoint) -> String
fn maps_geojson_positions(points: &List<MapsPoint>) -> String
fn maps_geojson_linestring(points: &List<MapsPoint>) -> String
fn maps_geojson_polygon(points: &List<MapsPoint>) -> String
fn maps_parse_number(s: &String, at: Int) -> MapsParseNumber
fn maps_geojson_parse_points(text: &String) -> MapsPolylineResult
fn maps_plus_code_alphabet() -> String
fn maps_plus_code_value(b: Int) -> Int
fn maps_plus_code_encode(point: &MapsPoint, code_length: Int) -> String
fn maps_plus_code_is_valid(code: &String) -> Bool
fn maps_plus_code_decode(code: &String) -> MapsPoint
fn maps16_tile_parent_x(x: Int, zoom: Int) -> Int
fn maps16_tile_child_x(x: Int, zoom: Int, east: Bool) -> Int
fn maps16_tile_bounds_west(x: Int, zoom: Int) -> Float
fn maps16_tile_bounds_east(x: Int, zoom: Int) -> Float
fn maps16_tile_bounds_north(y: Int, zoom: Int) -> Float
fn maps16_tile_bounds_south(y: Int, zoom: Int) -> Float
fn maps16_mvt_x_milli(lon: Float, x: Int, zoom: Int, extent: Int) -> Int
fn maps17_mvt_y_milli(lat: Float, y: Int, zoom: Int, extent: Int) -> Int
fn maps17_tile_contains(lat: Float, lon: Float, x: Int, y: Int, zoom: Int) -> Bool
fn maps17_tile_centre_lon(x: Int, zoom: Int) -> Float
fn maps17_tile_centre_lat(y: Int, zoom: Int) -> Float
fn maps18_quadkey_decode(key: &String) -> List<Int>
fn maps18_tile_neighbour_x(x: Int, zoom: Int, dx: Int) -> Int
fn maps18_tile_neighbour_y(y: Int, zoom: Int, dy: Int) -> Int
fn maps18_scale_denominator(lat: Float, zoom: Int, dpi: Int) -> Float
fn maps19_rhumb_destination(a: &MapsPoint, bearing_deg: Float, distance_m: Float) -> MapsPoint
fn maps20_great_circle_intersection( a: &MapsPoint, bearing_a_deg: Float, b: &MapsPoint, bearing_b_deg: Float) -> MapsPoint
fn maps20_antipode(a: &MapsPoint) -> MapsPoint
```
