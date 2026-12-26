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

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, the example below imports:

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
- `struct GeoHashCell`
- `struct GeoCoordParse`
- `struct GeoPointParse`
- `struct GeoIntersection`
- `struct GeoCentroid`
- `struct GeoUtm`
- `struct GeoGeometry`

## Constants

`GEO_PI`, `GEO_EARTH_RADIUS_KM`, `GEO_EARTH_RADIUS_M`, `GEO_WGS84_A_M`, `GEO_WGS84_F`, `GEO_LN2`, `GEO_GEOHASH_ALPHABET`

## Functions

79 top-level functions. Methods on the types above are documented by their declarations in `std/geo.yev` and by `yevc doc std/geo.yev`.

```text
fn geo_is_nan(x: Float) -> Bool
fn geo_abs(x: Float) -> Float
fn geo_clamp(x: Float, lo: Float, hi: Float) -> Float
fn geo_sqrt(x: Float) -> Float
fn geo_reduce_angle(x: Float) -> Float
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
```
