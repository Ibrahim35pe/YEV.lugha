# `std/geo.yev`

YEV standard library: geography (written in YEV).

Coordinates are decimal degrees (latitude -90..90, longitude
-180..180). Distances use the haversine formula on a spherical
Earth (mean radius 6371.0088 km), so results are accurate to
about 0.5% -- right for "how far / which is nearest / what is in
range", not a substitute for geodesic (WGS84 ellipsoid) surveying.

Policies, stated once: latitude is CLAMPED into [-90, 90] and
longitude WRAPPED into [-180, 180) by geo_point; NaN coordinates
stay NaN and every distance/bearing from them is NaN (never a
silently invented 0). Bearing is initial bearing, degrees
clockwise from north, in [0, 360).

## Status

**(3) not yet complete in the documents' full sense** — component `geo`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/geo.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/geo.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/geo.yev (see docs/std/geo.md).
// Build and run: yevc run examples/std/geo.yev
// Expected stdout:
// distance_km=true
// bearing_northwest=true
import "../../std/geo.yev";

fn main() -> Int {
    let cairo = geo_point(30.0444, 31.2357);
    let alex = geo_point(31.2001, 29.9187);
    println("distance_km=" + to_string(geo_distance_km(&cairo, &alex) > 170.0));
    println("bearing_northwest=" + to_string(geo_bearing_deg(&cairo, &alex) > 270.0));
    return 0;
}
```

Output:

```output
distance_km=true
bearing_northwest=true
```

## Types

- `struct GeoPoint`
- `struct GeoBBox`
- `struct GeoGeodesic`
- `struct GeoDirect`
- `struct GeoKarneyEval`
- `struct GeoHashCell`
- `struct GeoCoordParse`
- `struct GeoPointParse`
- `struct GeoIntersection`
- `struct GeoCentroid`
- `struct GeoUtm`
- `struct GeoGeometry`
- `struct GeoUps`
- `struct GeoGeometryAlt`
- `struct GeoTimezoneAnchor`
- `struct GeoTimezoneCandidate`
- `struct GeoTimezoneDecision`
- `struct GeoTimezonePolygon`
- `struct GeoTimezonePolygonDecision`
- `struct GeoPlace`
- `struct GeoGeocodeResult`
- `struct GeoGeometrySet`
- `struct GeoJsonSpan`
- `struct GeoCoordScan`
- `struct GeoGeometrySetAlt`
- `struct GeoAltStrip`

## Constants

`GEO_PI`, `GEO_EARTH_RADIUS_KM`, `GEO_EARTH_RADIUS_M`, `GEO_WGS84_A_M`, `GEO_WGS84_F`, `GEO_LN2`, `GEO_GEOHASH_ALPHABET`

## Functions

193 top-level functions. Methods on the types above are documented by their declarations in `std/geo.yev` and by `yevc doc std/geo.yev`.

```text
fn geo_slice_boundary(data: &String, at: Int) -> Bool
fn geo_byte_slice(data: &String, start: Int, end: Int) -> String
fn geo_join_pieces(parts: List<String>) -> String
fn geo_is_nan(x: Float) -> Bool
fn geo_abs(x: Float) -> Float
fn geo_is_inf(x: Float) -> Bool
fn geo_trunc_float(x: Float) -> Float
fn geo_bytes_eq_at(text: &String, at: Int, needle: &String) -> Bool
fn geo_fmod_360(x: Float) -> Float
fn geo_clamp(x: Float, lo: Float, hi: Float) -> Float
fn geo_sqrt(x: Float) -> Float
fn geo_reduce_angle(x: Float) -> Float
fn geo_ph_two_over_pi() -> List<Int>
fn geo_reduce_pi2_huge(x: Float) -> (Float, Int)
fn geo_sin_kernel67(x: Float) -> Float
fn geo_cos_kernel67(x: Float) -> Float
fn geo_sin_cos_huge(x: Float) -> (Float, Float)
fn geo_sin(x: Float) -> Float
fn geo_cos(x: Float) -> Float
fn geo_atan(x: Float) -> Float
fn geo_atan2(y: Float, x: Float) -> Float
fn geo_asin(x: Float) -> Float
fn geo_acos(x: Float) -> Float
fn geo_deg_to_rad(deg: Float) -> Float
fn geo_rad_to_deg(rad: Float) -> Float
fn geo_clamp_lat(lat: Float) -> Float
fn geo_normalize_lon(lon: Float) -> Float
fn geo_point(lat: Float, lon: Float) -> GeoPoint
fn geo_is_valid(p: &GeoPoint) -> Bool
fn geo_lon_delta(a: Float, b: Float) -> Float
fn geo_haversine_km(a: &GeoPoint, b: &GeoPoint) -> Float
fn geo_distance_km(a: &GeoPoint, b: &GeoPoint) -> Float
fn geo_distance_m(a: &GeoPoint, b: &GeoPoint) -> Float
fn geo_bearing_deg(a: &GeoPoint, b: &GeoPoint) -> Float
fn geo_destination(from: &GeoPoint, bearing_deg: Float, distance_km: Float) -> GeoPoint
fn geo_midpoint(a: &GeoPoint, b: &GeoPoint) -> GeoPoint
fn geo_path_length_km(points: &List<GeoPoint>) -> Float
fn geo_nearest(points: &List<GeoPoint>, target: &GeoPoint) -> Int
fn geo_within_radius(center: &GeoPoint, p: &GeoPoint, radius_km: Float) -> Bool
fn geo_filter_radius(points: &List<GeoPoint>, center: &GeoPoint, radius_km: Float) -> List<Int>
fn geo_bbox_around(center: &GeoPoint, radius_km: Float) -> GeoBBox
fn geo_bbox_contains(box: &GeoBBox, p: &GeoPoint) -> Bool
fn geo_format_coord(x: Float) -> String
fn geo_point_to_string(p: &GeoPoint) -> String
fn geo_centroid(points: &List<GeoPoint>) -> GeoPoint
fn geo_point_in_polygon(p: &GeoPoint, polygon: &List<GeoPoint>) -> Bool
fn geo_bbox_union(a: &GeoBBox, b: &GeoBBox) -> GeoBBox
fn geo_bbox_of(points: &List<GeoPoint>) -> GeoBBox
fn geo_tan(x: Float) -> Float
fn geo_ln(x: Float) -> Float
fn geo_bearing_normalize(deg: Float) -> Float
fn geo_geodesic_inverse(a: &GeoPoint, b: &GeoPoint) -> GeoGeodesic
fn geo_geodesic_direct(from: &GeoPoint, bearing_deg: Float, distance_m: Float) -> GeoDirect
fn geo_karney_gl(i: Int) -> (Float, Float)
fn geo_karney_integrand(kind: Int, sigma: Float, k2: Float, cos_alpha0: Float) -> Float
fn geo_karney_quad(kind: Int, from: Float, to: Float, k2: Float, cos_alpha0: Float) -> Float
fn geo_wrap_pi(x: Float) -> Float
fn geo_floor_float(x: Float) -> Float
fn geo_karney_omega12(sin_alpha0: Float, sigma1: Float, sigma2: Float) -> Float
fn geo_karney_eval(lat1: Float, alpha1: Float, sigma12: Float) -> GeoKarneyEval
fn geo_karney_direct(from: &GeoPoint, bearing_deg: Float, distance_m: Float) -> GeoDirect
fn geo_karney_shoot(lat1: Float, beta2_target: Float, lambda12_target: Float, alpha1_start: Float, sigma12_start: Float) -> (Bool, Float, Float, Float)
fn geo_karney_inverse(a: &GeoPoint, b: &GeoPoint) -> GeoGeodesic
fn geo_geohash_encode(p: &GeoPoint, precision: Int) -> String
fn geo_geohash_decode(hash: &String) -> GeoHashCell
fn geo_geohash_neighbors(hash: &String) -> List<String>
fn geo_pad2(value: Int) -> String
fn geo_format_dms(value: Float, is_lat: Bool) -> String
fn geo_parse_coord(text: &String, is_lat: Bool) -> GeoCoordParse
fn geo_parse_point(text: &String) -> GeoPointParse
fn geo_final_bearing_deg(a: &GeoPoint, b: &GeoPoint) -> Float
fn geo_cross_track_km(a: &GeoPoint, b: &GeoPoint, p: &GeoPoint) -> Float
fn geo_along_track_km(a: &GeoPoint, b: &GeoPoint, p: &GeoPoint) -> Float
fn geo_interpolate(a: &GeoPoint, b: &GeoPoint, f: Float) -> GeoPoint
fn geo_closest_on_segment(a: &GeoPoint, b: &GeoPoint, p: &GeoPoint) -> GeoPoint
fn geo_point_segment_km(a: &GeoPoint, b: &GeoPoint, p: &GeoPoint) -> Float
fn geo_unit_vector(p: &GeoPoint, out: &mut List<Float>) -> Unit
fn geo_great_circle_intersection(a: &GeoPoint, b: &GeoPoint, c: &GeoPoint, d: &GeoPoint) -> GeoIntersection
fn geo_polygon_area_km2(polygon: &List<GeoPoint>) -> Float
fn geo_polygon_perimeter_km(polygon: &List<GeoPoint>) -> Float
fn geo_spherical_centroid(points: &List<GeoPoint>) -> GeoCentroid
fn geo_rhumb_delta_psi(lat1_rad: Float, lat2_rad: Float) -> Float
fn geo_rhumb_distance_km(a: &GeoPoint, b: &GeoPoint) -> Float
fn geo_rhumb_bearing_deg(a: &GeoPoint, b: &GeoPoint) -> Float
fn geo_rhumb_destination(from: &GeoPoint, bearing_deg: Float, distance_km: Float) -> GeoPoint
fn geo_utm_zone(lat: Float, lon: Float) -> Int
fn geo_utm_from_point(p: &GeoPoint) -> GeoUtm
fn geo_point_from_utm(zone: Int, north: Bool, easting_m: Float, northing_m: Float) -> GeoPoint
fn geo_geometry_error(message: &String) -> GeoGeometry
fn geo_json_escape(s: &String) -> String
fn geo_geojson_point(p: &GeoPoint) -> String
fn geo_geojson_line(points: &List<GeoPoint>) -> String
fn geo_geojson_polygon(rings: &List<List<GeoPoint> >) -> String
fn geo_geojson_feature(geometry_json: &String, name: &String) -> String
fn geo_scan_numbers(text: &String, from: Int) -> List<Float>
fn geo_find_substring(text: &String, needle: &String) -> Int
fn geo_geojson_parse(text: &String) -> GeoGeometry
fn geo_wkt_point(p: &GeoPoint) -> String
fn geo_wkt_line(points: &List<GeoPoint>) -> String
fn geo_wkt_polygon(rings: &List<List<GeoPoint> >) -> String
fn geo_wkt_parse(text: &String) -> GeoGeometry
fn geo_exp(x: Float) -> Float
fn geo_pow_pos(base: Float, exponent: Float) -> Float
fn geo_ups_from_point(p: &GeoPoint) -> GeoUps
fn geo_point_from_ups(north: Bool, easting_m: Float, northing_m: Float) -> GeoPoint
fn geo_geojson_point_alt(p: &GeoPoint, altitude_m: Float) -> String
fn geo_geojson_parse_alt(text: &String) -> GeoGeometryAlt
fn geo_wkt_parse_empty(text: &String) -> GeoGeometry
fn geo_wkt_empty(kind: &String) -> String
fn geo_timezone_nautical_offset(lon: Float) -> Int
fn geo_timezone_nautical(lon: Float) -> String
fn geo_timezone_candidates(p: &GeoPoint, radius_km: Float, max: Int) -> List<GeoTimezoneCandidate>
fn geo_timezone_decide(p: &GeoPoint) -> GeoTimezoneDecision
fn geo_timezone_anchor_count() -> Int
fn geo_timezone_anchors() -> List<GeoTimezoneAnchor>
fn geo_unwrap_lon_near(lon: Float, near: Float) -> Float
fn geo_point_in_ring(p: &GeoPoint, ring: &List<GeoPoint>) -> Bool
fn geo_point_in_timezone_polygon( p: &GeoPoint, polygon: &GeoTimezonePolygon) -> Bool
fn geo_timezone_polygon_border_km( p: &GeoPoint, polygon: &GeoTimezonePolygon) -> Float
fn geo_copy_tz_polygon_decision( d: &GeoTimezonePolygonDecision) -> GeoTimezonePolygonDecision
fn geo_timezone_decide_polygons( p: &GeoPoint, polygons: &List<GeoTimezonePolygon>) -> GeoTimezonePolygonDecision
fn geo_timezone_decide_polygons_eps( p: &GeoPoint, polygons: &List<GeoTimezonePolygon>, border_epsilon_km: Float) -> GeoTimezonePolygonDecision
fn geo_geocode_error(message: &String) -> GeoGeocodeResult
fn geo_reverse_geocode(p: &GeoPoint, places: &List<GeoPlace>, max_distance_km: Float) -> GeoGeocodeResult
fn geo_ascii_lower(text: &String) -> String
fn geo_geocode(name: &String, places: &List<GeoPlace>) -> GeoGeocodeResult
fn geo_geometry_set_error(message: &String) -> GeoGeometrySet
fn geo_copy_geometry(g: &GeoGeometry) -> GeoGeometry
fn geo_copy_geometry_set(s: &GeoGeometrySet) -> GeoGeometrySet
fn geo_copy_geometries(list: &List<GeoGeometry>) -> List<GeoGeometry>
fn geo_json_span_error() -> GeoJsonSpan
fn geo_json_skip_ws(text: &String, from: Int) -> Int
fn geo_json_string_end(text: &String, from: Int) -> Int
fn geo_json_hex_value(b: Int) -> Int
fn geo_codepoint_string(cp_in: Int) -> String
fn geo_json_string_value(text: &String, from: Int) -> String
fn geo_json_value_end(text: &String, from: Int) -> Int
fn geo_json_top_member(text: &String, key: &String) -> GeoJsonSpan
fn geo_json_array_elements(text: &String, span: &GeoJsonSpan) -> List<GeoJsonSpan>
fn geo_json_type_of(text: &String) -> String
fn geo_json_foreign_json(text: &String, known: &List<String>) -> String
fn geo_json_member_text(text: &String, key: &String) -> String
fn geo_coord_scan_error(message: &String) -> GeoCoordScan
fn geo_scan_coordinates(text: &String, span: &GeoJsonSpan, want_depth: Int) -> GeoCoordScan
fn geo_slice_points(points: &List<GeoPoint>, from: Int, to: Int) -> List<GeoPoint>
fn geo_geojson_parse_any_inner(text: &String) -> GeoGeometrySet
fn geo_geojson_parse_any(text: &String) -> GeoGeometrySet
fn geo_geometry_rings(g: &GeoGeometry) -> List<List<GeoPoint> >
fn geo_geojson_geometry(g: &GeoGeometry) -> String
fn geo_geojson_position(p: &GeoPoint) -> String
fn geo_geojson_positions(points: &List<GeoPoint>) -> String
fn geo_geojson_geometry_set_inner( s: &GeoGeometrySet) -> String
fn geo_geojson_geometry_set(s: &GeoGeometrySet) -> String
fn geo_ascii_upper(text: &String) -> String
fn geo_trim_ws(text: &String) -> String
fn geo_scan_wkt_body(text: &String, from: Int, want_depth: Int) -> GeoCoordScan
fn geo_wkt_collection_members(text: &String, from: Int) -> List<String>
fn geo_wkt_parse_any(text: &String) -> GeoGeometrySet
fn geo_wkt_positions(points: &List<GeoPoint>) -> String
fn geo_wkt_geometry_set(s: &GeoGeometrySet) -> String
fn geo_point_on_segment_deg(p: &GeoPoint, a: &GeoPoint, b: &GeoPoint) -> Bool
fn geo_point_on_ring_boundary(p: &GeoPoint, ring: &List<GeoPoint>) -> Bool
fn geo_geometry_contains_point(g: &GeoGeometry, p: &GeoPoint) -> Bool
fn geo_geometry_set_contains_point(s: &GeoGeometrySet, p: &GeoPoint) -> Bool
fn geo_geometry_area_km2(g: &GeoGeometry) -> Float
fn geo_geometry_set_area_km2(s: &GeoGeometrySet) -> Float
fn geo_geometry_perimeter_km(g: &GeoGeometry) -> Float
fn geo_geometry_set_perimeter_km(s: &GeoGeometrySet) -> Float
fn geo_set_alt_error(message: &String) -> GeoGeometrySetAlt
fn geo_geometry_set_points_into( s: &GeoGeometrySet, out: &mut List<GeoPoint>) -> Unit
fn geo_geometry_set_all_points(s: &GeoGeometrySet) -> List<GeoPoint>
fn geo_nan_list(count: Int) -> List<Float>
fn geo_number_token_end(text: &String, from: Int) -> Int
fn geo_number_token_value(text: &String, from: Int, to: Int) -> Float
fn geo_alt_strip_error(message: &String) -> GeoAltStrip
fn geo_strip_coordinates(text: &String, span: &GeoJsonSpan, want_depth: Int, altitudes: &mut List<Float>) -> GeoAltStrip
fn geo_geojson_strip_alt(text: &String, altitudes: &mut List<Float>) -> GeoAltStrip
fn geo_geojson_parse_any_alt(text: &String) -> GeoGeometrySetAlt
fn geo_geojson_position_alt( p: &GeoPoint, altitudes: &List<Float>, cursor: &mut List<Int>) -> String
fn geo_geojson_positions_alt( points: &List<GeoPoint>, altitudes: &List<Float>, cursor: &mut List<Int>) -> String
fn geo_geojson_geometry_set_alt_inner( s: &GeoGeometrySet, altitudes: &List<Float>, cursor: &mut List<Int>) -> String
fn geo_geojson_geometry_set_alt( s: &GeoGeometrySet, altitudes: &List<Float>) -> String
fn geo_is_letter(b: Int) -> Bool
fn geo_is_space(b: Int) -> Bool
fn geo_wkt_parse_any_dim(text: &String) -> GeoGeometrySetAlt
fn geo_wkt_position_dim( p: &GeoPoint, altitudes: &List<Float>, measures: &List<Float>, dimension: &String, cursor: &mut List<Int>) -> String
fn geo_wkt_positions_dim( points: &List<GeoPoint>, altitudes: &List<Float>, measures: &List<Float>, dimension: &String, cursor: &mut List<Int>) -> String
fn geo_wkt_marker(dimension: &String) -> String
fn geo_wkt_geometry_set_dim_inner( s: &GeoGeometrySet, altitudes: &List<Float>, measures: &List<Float>, dimension: &String, cursor: &mut List<Int>) -> String
fn geo_wkt_geometry_set_dim( s: &GeoGeometrySet, altitudes: &List<Float>, measures: &List<Float>, dimension: &String, srid: Int) -> String
fn geo_bbox_of_wrapped(points: &List<GeoPoint>) -> GeoBBox
fn geo_bbox_lon_width(box: &GeoBBox) -> Float
fn geo_bbox_union_wrapped(a: &GeoBBox, b: &GeoBBox) -> GeoBBox
```
