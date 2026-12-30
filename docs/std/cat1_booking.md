# `std/cat1_booking.yev`

YEV standard library: cat1_booking (written in YEV).
Public name: `booking` (closure70-b alias; the file
and API keep their historical `cat1_booking` names for
compatibility -- import `std/cat1_booking.yev`).
Booking slots, cancellation refunds, delivery fees/ETA and
order-status transitions. Times are minutes from midnight
(or any common epoch) so overlap logic stays exact.
Added by category-sweep group1: no slot/booking/delivery
helpers existed in std before this unit.

## Status

**(3) not yet complete in the documents' full sense** — component `booking`; audit basis: category-sweep group 1; live provider/device proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat1_booking.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/cat1_booking.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cat1_booking.yev (see docs/std/cat1_booking.md).
// Build and run: yevc run examples/std/cat1_booking.yev
// Expected stdout:
// free=true
// earliest=600
// nights=3
// refund=10000
// eta=35
import "../../std/cat1_booking.yev";
fn main() -> Int {
    let starts = [540, 660];
    let ends = [600, 720];
    println("free=" + to_string(cat1_slot_free(600, 660, &starts, &ends)));
    println("earliest=" + to_string(cat1_earliest_slot(540, 780, 60, 30, &starts, &ends)));
    println("nights=" + to_string(cat1_nights(10, 13)));
    println("refund=" + to_string(cat1_cancellation_refund(10000, 72)));
    println("eta=" + to_string(cat1_delivery_eta_minutes(10.0, 30.0, 15)));
    return 0;
}
```

Output:

```output
free=true
earliest=600
nights=3
refund=10000
eta=35
```

## Functions

21 top-level functions. Methods on the types above are documented by their declarations in `std/cat1_booking.yev` and by `yevc doc std/cat1_booking.yev`.

```text
fn cat1_slots_overlap(a_start: Int, a_end: Int, b_start: Int, b_end: Int) -> Bool
fn cat1_slot_free(start: Int, end: Int, booked_starts: &List<Int>, booked_ends: &List<Int>) -> Bool
fn cat1_earliest_slot(window_start: Int, window_end: Int, duration: Int, step: Int, booked_starts: &List<Int>, booked_ends: &List<Int>) -> Int
fn cat1_nights(checkin_day: Int, checkout_day: Int) -> Int
fn cat1_stay_price(nightly_minor: Int, nights: Int, weekend_nights: Int, weekend_uplift_pct: Int) -> Int
fn cat1_cancellation_refund_pct(hours_before: Int) -> Int
fn cat1_cancellation_refund(amount_minor: Int, hours_before: Int) -> Int
fn cat1_delivery_fee(distance_km: Float, weight_kg: Float, base_minor: Int, included_km: Float, per_km_minor: Int, included_kg: Float, per_kg_minor: Int) -> Int
fn cat1_delivery_eta_minutes(distance_km: Float, avg_speed_kmh: Float, prep_minutes: Int) -> Int
fn cat1_order_transition_ok(from_status: Int, to_status: Int) -> Bool
fn cat1_order_status_name(status: Int) -> String
fn cat1_dynamic_price(base_minor: Int, occupancy_pct: Int) -> Int
fn cat1_group_discount_pct(guests: Int) -> Int
fn cat1_capacity_ok(already_booked: Int, requested: Int, capacity: Int) -> Bool
fn cat1_overbooking_limit(capacity: Int, no_show_pct: Int) -> Int
fn cat1_late_checkout_fee(hourly_minor: Int, minutes_late: Int, grace_minutes: Int) -> Int
fn cat1_delivery_zone(distance_km: Float) -> Int
fn cat1_surge_fee(fee_minor: Int, surge_pct: Int) -> Int
fn cat1_min_order_shortfall(subtotal_minor: Int, minimum_minor: Int) -> Int
fn cat1_time_window_ok(arrival_min: Int, window_start: Int, window_end: Int) -> Bool
fn cat1_route_nearest(start_lat: Float, start_lon: Float, lats: &List<Float>, lons: &List<Float>) -> List<Int>
```
