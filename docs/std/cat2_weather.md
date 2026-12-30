# `std/cat2_weather.yev`

cat2: weather domain library (written in YEV, category sweep group2).
Public name: `weather` (closure70-b alias; the file
and API keep their historical `cat2_weather` names for
compatibility -- import `std/cat2_weather.yev`).
WMO weather-code names (Arabic/English, as returned by Open-Meteo),
precipitation/severity classes, simple alerts and forecast aggregates.
Fetching is the caller's job via std/api_client (no secret key needed
for Open-Meteo).

## Status

**(3) not yet complete in the documents' full sense** — component `weather`; audit basis: category-sweep group 2; live provider/device proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat2_weather.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/cat2_weather.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cat2_weather.yev (see docs/std/cat2_weather.md).
// Build and run: yevc run examples/std/cat2_weather.yev
// Expected stdout:
// code0=صافٍ
// precip=true
// severity=2
// avg=24
// precip_days=2
import "../../std/cat2_weather.yev";
fn main() -> Int {
    println("code0=" + cat2_weather_code_name_ar(0));
    println("precip=" + to_string(cat2_weather_code_is_precip(63)));
    println("severity=" + to_string(cat2_weather_code_severity(95)));
    let temps = [20.0, 24.0, 28.0];
    println("avg=" + to_string(cat2_weather_avg(&temps)));
    println("precip_days=" + to_string(cat2_weather_precip_days(&[0, 63, 3, 95])));
    return 0;
}
```

Output:

```output
code0=صافٍ
precip=true
severity=2
avg=24
precip_days=2
```

## Functions

9 top-level functions. Methods on the types above are documented by their declarations in `std/cat2_weather.yev` and by `yevc doc std/cat2_weather.yev`.

```text
fn cat2_weather_code_name_ar(code: Int) -> String
fn cat2_weather_code_is_precip(code: Int) -> Bool
fn cat2_weather_code_severity(code: Int) -> Int
fn cat2_weather_alert_ar(temp_c: Float, wind_kmh: Float, code: Int) -> String
fn cat2_weather_feels_like_c(temp_c: Float, wind_kmh: Float, humidity_pct: Float) -> Float
fn cat2_weather_min(values: &List<Float>) -> Float
fn cat2_weather_max(values: &List<Float>) -> Float
fn cat2_weather_avg(values: &List<Float>) -> Float
fn cat2_weather_precip_days(codes: &List<Int>) -> Int
```
