# `std/datetime.yev`

YEV standard library: date/time (written in YEV), UTC only.

Conversion between Unix epoch milliseconds and civil date/time
uses the well-known days-from-civil algorithm (Howard Hinnant),
exact integer math with floor division, so dates before 1970 and
far-future dates work too. There is no timezone database and no
leap-second handling: every value is UTC, and dt_parse_iso
converts explicit +/-HH:MM offsets to UTC. Formatting pads the
year to 4 digits (years outside 0..9999 print unpadded with a
sign where negative; parsing accepts 4-digit years only).

## Status

**(1) complete in full here** — component `time`; audit basis: closure16-d ch.20 (1); closure-time.md. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/datetime.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/datetime.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/datetime.yev (see docs/std/datetime.md).
// Build and run: yevc run examples/std/datetime.yev
// Expected stdout:
// leap_2024=true
// feb_2024=29
// epoch_year=1970
// roundtrip=0
import "../../std/datetime.yev";

fn main() -> Int {
    println("leap_2024=" + to_string(dt_is_leap(2024)));
    println("feb_2024=" + to_string(dt_days_in_month(2024, 2)));
    let epoch = dt_from_unix_ms(0);
    println("epoch_year=" + to_string(epoch.year));
    println("roundtrip=" + to_string(dt_to_unix_ms(&epoch)));
    return 0;
}
```

Output:

```output
leap_2024=true
feb_2024=29
epoch_year=1970
roundtrip=0
```

## Types

- `struct DateTime`

## Functions

63 top-level functions. Methods on the types above are documented by their declarations in `std/datetime.yev` and by `yevc doc std/datetime.yev`.

```text
fn dt_floor_div(a: Int, b: Int) -> Int
fn dt_floor_mod(a: Int, b: Int) -> Int
fn dt_is_leap(year: Int) -> Bool
fn dt_days_in_month(year: Int, month: Int) -> Int
fn dt_is_valid(dt: &DateTime) -> Bool
fn dt_days_from_civil(year: Int, month: Int, day: Int) -> Int
fn dt_civil_from_days(days: Int) -> (Int, Int, Int)
fn dt_from_unix_ms(ms: Int) -> DateTime
fn dt_to_unix_ms(dt: &DateTime) -> Int
fn dt_now_utc() -> DateTime
fn dt_day_of_week(dt: &DateTime) -> Int
fn dt_day_of_year(dt: &DateTime) -> Int
fn dt_add_ms(dt: &DateTime, delta_ms: Int) -> DateTime
fn dt_add_days(dt: &DateTime, days: Int) -> DateTime
fn dt_diff_ms(a: &DateTime, b: &DateTime) -> Int
fn dt_pad(value: Int, width: Int) -> String
fn dt_format_date(dt: &DateTime) -> String
fn dt_format_time(dt: &DateTime) -> String
fn dt_format_iso(dt: &DateTime) -> String
fn dt_weekday_name(dt: &DateTime) -> String
fn dt_read_fixed(s: &String, pos: Int, count: Int) -> (Int, Bool)
fn dt_parse_iso(s: &String) -> Option<DateTime>
fn dt_add_months(dt: &DateTime, months: Int) -> DateTime
fn dt_add_years(dt: &DateTime, years: Int) -> DateTime
fn dt_compare(a: &DateTime, b: &DateTime) -> Int
fn dt_clone(dt: &DateTime) -> DateTime
fn dt_equal(a: &DateTime, b: &DateTime) -> Bool
fn dt_start_of_day(dt: &DateTime) -> DateTime
fn dt_end_of_day(dt: &DateTime) -> DateTime
fn dt_days_between(a: &DateTime, b: &DateTime) -> Int
fn dt_quarter(dt: &DateTime) -> Int
fn dt_month_name(dt: &DateTime) -> String
fn dt_is_weekend(dt: &DateTime) -> Bool
fn dt_is_business_day(dt: &DateTime) -> Bool
fn dt_add_business_days(dt: &DateTime, n: Int) -> DateTime
fn dt_business_days_between(a: &DateTime, b: &DateTime) -> Int
fn dt_iso_week_date(dt: &DateTime) -> (Int, Int, Int)
fn dt_age_years(birth: &DateTime, on: &DateTime) -> Int
fn dt_next_weekday(dt: &DateTime, weekday: Int) -> DateTime
fn dt_format_rfc2822(dt: &DateTime) -> String
fn dt_parse_date(s: &String) -> Option<DateTime>
fn dt_to_unix_seconds(dt: &DateTime) -> Int
fn dt_from_unix_seconds(seconds: Int) -> DateTime
fn dt_to_ordinal(dt: &DateTime) -> Int
fn dt_from_ordinal(ordinal: Int) -> DateTime
fn dt_iso_weeks_in_year(year: Int) -> Int
fn dt_add_seconds(dt: &DateTime, seconds: Int) -> DateTime
fn dt_add_minutes(dt: &DateTime, minutes: Int) -> DateTime
fn dt_add_hours(dt: &DateTime, hours: Int) -> DateTime
fn dt_days_in_year(year: Int) -> Int
fn dt_start_of_month(dt: &DateTime) -> DateTime
fn dt_end_of_month(dt: &DateTime) -> DateTime
fn dt_start_of_year(dt: &DateTime) -> DateTime
fn dt_min(a: &DateTime, b: &DateTime) -> DateTime
fn dt_max(a: &DateTime, b: &DateTime) -> DateTime
fn dt_month_from_name(name: &String) -> Int
fn dt_is_weekday_name(name: &String) -> Bool
fn dt_parse_uint_token(token: &String) -> (Int, Bool)
fn dt_zone_offset_minutes(zone: &String) -> (Int, Bool)
fn dt_parse_rfc2822(s: &String) -> Option<DateTime>
fn dt_strftime(dt: &DateTime, format: &String) -> String
fn dt_format_duration_ms(ms: Int) -> String
fn dt_parse_duration_ms(s: &String) -> Option<Int>
```
