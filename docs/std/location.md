# `std/location.yev`

YEV location engine (written in YEV): the platform-independent
model of phone location -- fixes with accuracy, permission
levels with coarse fuzzing, fix-acceptance policy, delivery
throttling and geofences with hysteresis and dwell.

Honest scope: no GPS, network provider or OS location service
is touched here. The platform adapter feeds real fixes in
(provider, accuracy, timestamp, mock flag are its report) and
acts on the verdicts; this engine decides whether a fix is
valid, fresh, accurate enough, better than the last one, due
for delivery, or inside a geofence. Permission is an explicit
input and coarse permission really does degrade the coordinates
before the app sees them -- privacy is enforced in the model,
not promised in a comment.

Distances are haversine on a spherical Earth (mean radius
6371008.8 m), accurate to ~0.5%: right for geofences, delivery
displacement and plausibility, not for surveying. Timestamps
are logical milliseconds supplied by the caller.

## Adapter status

Adapter status (closure36-c): DECISION LAYER ONLY in std.
A real LocationManager subscription exists in
android/java/com/yev/tasks/YevHardwareSessions.java
(startLocation, compile-verified) but nothing instantiates
or calls it, the Tasks manifest declares no location
permission, and there is no generic YEV-facing location
channel yet; the C bridge only probes location/GPS
hardware and permission facts.

## Status

**(2) complete except deferred device/platform proof** — component `location`; audit basis: closure16-d (2) list #4. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/location.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/location.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/location.yev (see docs/std/location.md).
// Build and run: yevc run examples/std/location.yev
// Expected stdout:
// outcome=ok
// permission=fine
// provider=gps
// blank=true
import "../../std/location.yev";

fn main() -> Int {
    println("outcome=" + loc_outcome_name(LOC_OK));
    println("permission=" + loc_permission_name(LOC_PERM_FINE));
    println("provider=" + loc_provider_name(LOC_PROVIDER_GPS));
    println("blank=" + to_string(loc_is_blank(&" ")));
    return 0;
}
```

Output:

```output
outcome=ok
permission=fine
provider=gps
blank=true
```

## Types

- `struct LocFix`
- `struct LocPermResult`
- `struct LocRequest`
- `struct LocGeofence`
- `struct LocDelivery`
- `struct LocGpxResult`

## Constants

`LOC_OK`, `LOC_DENIED`, `LOC_UNAVAILABLE`, `LOC_INVALID`, `LOC_STALE`, `LOC_INACCURATE`, `LOC_MOCK_REJECTED`, `LOC_NOT_BETTER`, `LOC_PROVIDER_GPS`, `LOC_PROVIDER_NETWORK`, `LOC_PROVIDER_FUSED`, `LOC_PROVIDER_PASSIVE`, `LOC_PERM_NONE`, `LOC_PERM_COARSE`, `LOC_PERM_FINE`, `LOC_PERM_BACKGROUND`, `LOC_PRIORITY_HIGH`, `LOC_PRIORITY_BALANCED`, `LOC_PRIORITY_LOW`, `LOC_PRIORITY_PASSIVE`, `LOC_ACC_UNKNOWN`, `LOC_ACC_EXCELLENT`, `LOC_ACC_GOOD`, `LOC_ACC_FAIR`, `LOC_ACC_COARSE`, `LOC_ACC_POOR`, `LOC_GEO_NONE`, `LOC_GEO_ENTER`, `LOC_GEO_EXIT`, `LOC_GEO_DWELL`, `LOC_PI`, `LOC_EARTH_RADIUS_M`, `LOC_GEO_UNCERTAIN`, `LOC_GEO_CERTAIN_IN`, `LOC_GEO_CERTAIN_OUT`

## Functions

68 top-level functions. Methods on the types above are documented by their declarations in `std/location.yev` and by `yevc doc std/location.yev`.

```text
fn loc_copy(s: &String) -> String
fn loc_is_blank(s: &String) -> Bool
fn loc_outcome_name(outcome: Int) -> String
fn loc_permission_name(perm: Int) -> String
fn loc_provider_name(provider: Int) -> String
fn loc_is_nan(x: Float) -> Bool
fn loc_is_finite(x: Float) -> Bool
fn loc_abs(x: Float) -> Float
fn loc_sqrt(x: Float) -> Float
fn loc_ph_two_over_pi() -> List<Int>
fn loc_reduce_pi2_huge(x: Float) -> (Float, Int)
fn loc_sin_kernel67(x: Float) -> Float
fn loc_cos_kernel67(x: Float) -> Float
fn loc_sin_cos_huge(x: Float) -> (Float, Float)
fn loc_sin(x: Float) -> Float
fn loc_cos(x: Float) -> Float
fn loc_atan(x: Float) -> Float
fn loc_atan2(y: Float, x: Float) -> Float
fn loc_deg_to_rad(deg: Float) -> Float
fn loc_rad_to_deg(rad: Float) -> Float
fn loc_fmod_360(x: Float) -> Float
fn loc_normalize_lon(lon: Float) -> Float
fn loc_fix_new(lat: Float, lon: Float, accuracy_m: Float, altitude_m: Float, has_altitude: Bool, speed_mps: Float, bearing_deg: Float, time_ms: Int, provider: Int, is_mock: Bool) -> LocFix
fn loc_fix_is_valid(f: &LocFix) -> Bool
fn loc_age_ms(f: &LocFix, now_ms: Int) -> Int
fn loc_is_stale(f: &LocFix, now_ms: Int, max_age_ms: Int) -> Bool
fn loc_accuracy_class(accuracy_m: Float) -> Int
fn loc_distance_m(a: &LocFix, b: &LocFix) -> Float
fn loc_distance_to_m(f: &LocFix, lat: Float, lon: Float) -> Float
fn loc_bearing_deg(a: &LocFix, b: &LocFix) -> Float
fn loc_implied_speed_mps(a: &LocFix, b: &LocFix) -> Float
fn loc_is_plausible(a: &LocFix, b: &LocFix, max_speed_mps: Float) -> Bool
fn loc_fuzz_coarse(f: &LocFix) -> LocFix
fn loc_apply_permission(f: &LocFix, perm: Int) -> LocPermResult
fn loc_fix_decision(candidate: &LocFix, current: &LocFix, has_current: Bool, now_ms: Int, max_age_ms: Int, reject_mock: Bool) -> Int
fn loc_request_new(interval_ms: Int, min_interval_ms: Int, min_displacement_m: Float, priority: Int, max_updates: Int) -> LocRequest
fn loc_request_is_valid(req: &LocRequest) -> Bool
fn loc_request_check(req: &LocRequest, perm: Int, provider_available: Bool) -> Int
fn loc_should_deliver(req: &LocRequest, last: &LocFix, has_last: Bool, candidate: &LocFix) -> Bool
fn loc_geofence_new(id: &String, lat: Float, lon: Float, radius_m: Float, hysteresis_m: Float, dwell_ms: Int) -> LocGeofence
fn loc_geofence_is_valid(g: &LocGeofence) -> Bool
fn loc_geofence_certainty(g: &LocGeofence, fix: &LocFix) -> Int
fn loc_geofence_update(g: &mut LocGeofence, fix: &LocFix, now_ms: Int) -> Int
fn loc_geofence_event_name(event: Int) -> String
fn loc_smooth_fix(a: &LocFix, b: &LocFix) -> LocFix
fn loc_dead_reckon(fix: &LocFix, elapsed_ms: Int) -> LocFix
fn loc_track_length_m(fixes: &List<LocFix>) -> Float
fn loc_track_mean_speed_milli(fixes: &List<LocFix>) -> Int
fn loc_accuracy_class_name(class_code: Int) -> String
fn loc_priority_name(priority: Int) -> String
fn loc_priority_min_permission(priority: Int) -> Int
fn loc_request_check_background(req: &LocRequest, perm: Int, provider_available: Bool, needs_background: Bool) -> Int
fn loc_recommended_provider(priority: Int, gps_available: Bool, network_available: Bool) -> Int
fn loc_delivery_new() -> LocDelivery
fn loc_delivery_due(req: &LocRequest, state: &LocDelivery, candidate: &LocFix) -> Bool
fn loc_delivery_record(req: &LocRequest, state: &mut LocDelivery, candidate: &LocFix) -> Bool
fn loc_delivery_remaining(req: &LocRequest, state: &LocDelivery) -> Int
fn loc_next_due_ms(req: &LocRequest, state: &LocDelivery) -> Int
fn loc_pick_current(fixes: &List<LocFix>, perm: Int, now_ms: Int, max_age_ms: Int, max_accuracy_m: Float, reject_mock: Bool) -> Int
fn loc_midpoint(a: &LocFix, b: &LocFix) -> LocFix
fn loc_track_bounds_micro(fixes: &List<LocFix>) -> List<Int>
fn loc_geofences_update(fences: &mut List<LocGeofence>, fix: &LocFix, now_ms: Int) -> List<Int>
fn loc_format_micro_deg(micro: Int) -> String
fn loc_track_to_gpx(fixes: &List<LocFix>, name: &String) -> String
fn loc_gpx_find(text: &String, needle: &String, from: Int) -> Int
fn loc_gpx_parse_float(text: &String, pos: Int) -> (Float, Int)
fn loc_gpx_attribute(text: &String, from: Int, limit: Int, attr: &String) -> (Float, Bool)
fn loc_track_from_gpx(text: &String) -> LocGpxResult
```
