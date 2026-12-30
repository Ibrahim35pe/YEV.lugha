# `std/cat2_travel.yev`

cat2: travel domain library (written in YEV, category sweep group2).
Public name: `travel` (closure70-b alias; the file
and API keep their historical `cat2_travel` names for
compatibility -- import `std/cat2_travel.yev`).
Itinerary legs, connections, budget, currency conversion, check-in
window. Money is integer cents; times are epoch milliseconds.
No network here: callers fetch rates/schedules via std/api_client.

## Status

**(3) not yet complete in the documents' full sense** — component `travel`; audit basis: category-sweep group 2; live provider/device proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat2_travel.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/cat2_travel.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cat2_travel.yev (see docs/std/cat2_travel.md).
// Build and run: yevc run examples/std/cat2_travel.yev
// Expected stdout:
// valid=true
// layover=120
// connection=true
// total_cents=50000
// cheapest=0
import "../../std/cat2_travel.yev";
fn main() -> Int {
    var legs: List<Cat2Leg> = [];
    legs.push(cat2_travel_leg_new(&"CAI", &"DXB", 0, 14400000, 20000, &"USD"));
    legs.push(cat2_travel_leg_new(&"DXB", &"SIN", 21600000, 50400000, 30000, &"USD"));
    println("valid=" + to_string(cat2_travel_leg_valid(&legs[0])));
    println("layover=" + to_string(cat2_travel_layover_minutes(&legs[0], &legs[1])));
    println("connection=" + to_string(cat2_travel_connection_ok(&legs[0], &legs[1], 60)));
    println("total_cents=" + to_string(cat2_travel_total_cents(&legs, &"USD")));
    println("cheapest=" + to_string(cat2_travel_cheapest_index(&legs)));
    return 0;
}
```

Output:

```output
valid=true
layover=120
connection=true
total_cents=50000
cheapest=0
```

## Types

- `struct Cat2Leg`

## Functions

12 top-level functions. Methods on the types above are documented by their declarations in `std/cat2_travel.yev` and by `yevc doc std/cat2_travel.yev`.

```text
fn cat2_travel_leg_new(from_city: &String, to_city: &String, depart_ms: Int, arrive_ms: Int, price_cents: Int, currency: &String) -> Cat2Leg
fn cat2_travel_leg_valid(leg: &Cat2Leg) -> Bool
fn cat2_travel_leg_minutes(leg: &Cat2Leg) -> Int
fn cat2_travel_layover_minutes(a: &Cat2Leg, b: &Cat2Leg) -> Int
fn cat2_travel_connection_ok(a: &Cat2Leg, b: &Cat2Leg, min_layover_min: Int) -> Bool
fn cat2_travel_total_cents(legs: &List<Cat2Leg>, currency: &String) -> Int
fn cat2_travel_total_minutes(legs: &List<Cat2Leg>) -> Int
fn cat2_travel_cheapest_index(legs: &List<Cat2Leg>) -> Int
fn cat2_travel_convert_cents(cents: Int, rate_milli: Int) -> Int
fn cat2_travel_checkin_open(depart_ms: Int, now_ms: Int) -> Bool
fn cat2_travel_trip_days(start_ms: Int, end_ms: Int) -> Int
fn cat2_travel_budget_left_cents(budget_cents: Int, spent_cents: Int) -> Int
```
