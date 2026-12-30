# `std/time.yev`

YEV standard library: yev.time (specification chapter 20.5),
written in YEV on top of std/datetime.yev (UTC civil calendar)
and std/tzdata.yev (the full embedded IANA database).

The chapter's ten types and eight functions, and how they map:
Instant        wall-clock instant (epoch milliseconds)
MonotonicInstant  monotonic reading; only differences mean
anything. A different type from Instant, so wall
and monotonic time cannot be mixed by accident
(the chapter: "separate wall clock from the
monotonic clock").
LocalDate      calendar date with no zone
LocalTime      time of day with no zone
DateTime       UTC civil date/time (std/datetime.yev); a
date/time in an explicit zone is
ZonedDateTime, which always carries its zone,
offset and abbreviation ("state the time zone
explicitly").
Duration       exact signed millisecond span
Period         calendar span (years/months/days)
TimeZone       UTC, a fixed offset, an IANA zone from the
embedded database, or a POSIX TZ rule
Clock          system wall/monotonic, fixed, or offset clock
(injectable, so time-dependent code is testable)
Timer          monotonic countdown
Stopwatch      monotonic elapsed measurement with laps
now()          -> time_now() / clock_now()
monotonicNow() -> time_monotonic_now()
parseDate(text, format)   -> time_parse_date /
time_parse_datetime (pattern)
formatDate(date, locale)  -> time_format_date /
time_format_datetime (locale)
add(duration, to)         -> time_instant_add, zoned_add_*
between(start, end)       -> time_between, period_between
sleep(duration)           -> time_sleep (monotonic deadline)
timeout(duration, operation) -> time_timeout

Time model: POSIX time. Every day is 86400 seconds; there are no
leap seconds (like Python zoneinfo and java.time). Resolution is
one millisecond everywhere, matching the runtime clocks.
Calendar: proleptic Gregorian (ISO 8601), including year 0 and
negative years in arithmetic; text formats use 4-digit years
0000..9999 unless stated otherwise.

Effects, errors, cost, permissions (chapter 20 preamble), per
function group:
- Pure arithmetic/conversion/formatting/parsing: no effect, no
permission, O(1) except zone lookup (below) and pattern
formatting/parsing O(text length). Invalid input is reported
as Option::None (constructors, parsers, checked arithmetic);
nothing here panics on bad input and nothing silently
normalises an invalid date.
- Zone offset lookup: parses the zone's embedded record
(O(transitions) to parse, then binary search); no file or
network access, no permission. The database is embedded
(std/tzdata.yev), never read from the host, so results are
identical on every device. Updating it is a library release,
exactly like a tzdata package update.
- time_now / time_monotonic_now / clock reads: read the OS
clock (CLOCK_REALTIME / CLOCK_MONOTONIC), no permission.
Wall time can jump when the device clock is set; monotonic
time never jumps and is the only basis for deadlines,
timers and stopwatches here.
- time_sleep / timer_wait: block the calling thread until a
monotonic deadline; no permission. A negative duration
returns immediately. Signal interruption does not shorten
the sleep (the runtime resumes with the remaining span).
- time_timeout: runs the operation on a spawned thread and
waits up to the duration (monotonic). On timeout it returns
None; the operation is NOT cancelled (YEV has no forced
thread cancellation) and keeps running detached, its result
discarded. Cost: one thread spawn.
- time_zone_local: reads the TZ environment variable and, on
Linux, /etc/timezone; no other file access. Falls back to
UTC when neither names a known zone (documented, never a
guessed offset).

Overflow: Duration/Instant arithmetic that would overflow Int
is checked and returns Option::None in the *_checked forms;
the plain constructors saturate at the Int limits instead of
wrapping. Period arithmetic on dates clamps the day to the
target month (Jan 31 + 1 month = Feb 28/29), the java.time /
dateutil convention.

## Status

**(1) complete in full here** — component `time`; audit basis: closure16-d ch.20 (1); closure-time.md. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/time.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/time.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/time.yev (see docs/std/time.md).
// Build and run: yevc run examples/std/time.yev
// Expected stdout:
// seconds=5400
// ms=2000
// epoch=1000
import "../../std/time.yev";

fn main() -> Int {
    let span = duration_of_minutes(90);
    println("seconds=" + to_string(duration_to_seconds(&span)));
    println("ms=" + to_string(duration_to_ms(&duration_of_seconds(2))));
    println("epoch=" + to_string(instant_epoch_ms(&instant_from_epoch_ms(1000))));
    return 0;
}
```

Output:

```output
seconds=5400
ms=2000
epoch=1000
```

## Types

- `struct Instant`
- `struct MonotonicInstant`
- `struct LocalDate`
- `struct LocalTime`
- `struct Duration`
- `struct Period`
- `struct TimeZone`
- `struct TzOffsetInfo`
- `struct ZonedDateTime`
- `struct Clock`
- `struct Timer`
- `struct Stopwatch`
- `struct TzRuleSet`
- `struct PosixRule`

## Functions

174 top-level functions. Methods on the types above are documented by their declarations in `std/time.yev` and by `yevc doc std/time.yev`.

```text
fn time_slice_boundary(data: &String, at: Int) -> Bool
fn time_byte_slice(data: &String, start: Int, end: Int) -> String
fn time_join_pieces(parts: List<String>) -> String
fn time_int_max() -> Int
fn time_int_min() -> Int
fn time_checked_add(a: Int, b: Int) -> Option<Int>
fn time_checked_mul(a: Int, b: Int) -> Option<Int>
fn time_saturating_mul(a: Int, b: Int) -> Int
fn duration_zero() -> Duration
fn duration_of_ms(ms: Int) -> Duration
fn duration_of_seconds(seconds: Int) -> Duration
fn duration_of_minutes(minutes: Int) -> Duration
fn duration_of_hours(hours: Int) -> Duration
fn duration_of_days(days: Int) -> Duration
fn duration_of_weeks(weeks: Int) -> Duration
fn duration_of_seconds_checked(seconds: Int) -> Option<Duration>
fn duration_to_ms(d: &Duration) -> Int
fn duration_to_seconds(d: &Duration) -> Int
fn duration_to_minutes(d: &Duration) -> Int
fn duration_to_hours(d: &Duration) -> Int
fn duration_to_days(d: &Duration) -> Int
fn duration_is_zero(d: &Duration) -> Bool
fn duration_is_negative(d: &Duration) -> Bool
fn duration_is_positive(d: &Duration) -> Bool
fn duration_compare(a: &Duration, b: &Duration) -> Int
fn duration_add_checked(a: &Duration, b: &Duration) -> Option<Duration>
fn duration_sub_checked(a: &Duration, b: &Duration) -> Option<Duration>
fn duration_neg_checked(d: &Duration) -> Option<Duration>
fn duration_abs_checked(d: &Duration) -> Option<Duration>
fn duration_mul_checked(d: &Duration, factor: Int) -> Option<Duration>
fn duration_div_checked(d: &Duration, divisor: Int) -> Option<Duration>
fn duration_format_iso(d: &Duration) -> String
fn duration_parse_iso(s: &String) -> Option<Duration>
fn period_of(years: Int, months: Int, days: Int) -> Period
fn period_zero() -> Period
fn period_is_zero(p: &Period) -> Bool
fn period_is_negative(p: &Period) -> Bool
fn period_normalized(p: &Period) -> Period
fn period_negated(p: &Period) -> Period
fn period_plus(a: &Period, b: &Period) -> Period
fn period_minus(a: &Period, b: &Period) -> Period
fn period_multiplied_by(p: &Period, factor: Int) -> Period
fn period_format_iso(p: &Period) -> String
fn period_parse_iso(s: &String) -> Option<Period>
fn time_now() -> Instant
fn instant_from_epoch_ms(ms: Int) -> Instant
fn instant_from_epoch_seconds(seconds: Int) -> Instant
fn instant_epoch_ms(i: &Instant) -> Int
fn instant_epoch_seconds(i: &Instant) -> Int
fn instant_to_utc(i: &Instant) -> DateTime
fn instant_from_utc(dt: &DateTime) -> Instant
fn instant_compare(a: &Instant, b: &Instant) -> Int
fn instant_equal(a: &Instant, b: &Instant) -> Bool
fn instant_min(a: &Instant, b: &Instant) -> Instant
fn instant_max(a: &Instant, b: &Instant) -> Instant
fn time_instant_add(i: &Instant, d: &Duration) -> Option<Instant>
fn time_instant_sub(i: &Instant, d: &Duration) -> Option<Instant>
fn time_between(start: &Instant, end: &Instant) -> Duration
fn instant_format_iso(i: &Instant) -> String
fn instant_parse_iso(s: &String) -> Option<Instant>
fn time_monotonic_now() -> MonotonicInstant
fn monotonic_from_ms(ms: Int) -> MonotonicInstant
fn monotonic_elapsed_since(start: &MonotonicInstant, end: &MonotonicInstant) -> Duration
fn monotonic_add(m: &MonotonicInstant, d: &Duration) -> MonotonicInstant
fn monotonic_compare(a: &MonotonicInstant, b: &MonotonicInstant) -> Int
fn monotonic_deadline_passed(deadline: &MonotonicInstant) -> Bool
fn monotonic_remaining(deadline: &MonotonicInstant) -> Duration
fn local_date_is_valid(year: Int, month: Int, day: Int) -> Bool
fn local_date(year: Int, month: Int, day: Int) -> Option<LocalDate>
fn local_date_from_datetime(dt: &DateTime) -> LocalDate
fn local_date_at_start_of_day(d: &LocalDate) -> DateTime
fn local_date_at_time(d: &LocalDate, t: &LocalTime) -> DateTime
fn local_date_format_iso(d: &LocalDate) -> String
fn local_date_parse_iso(s: &String) -> Option<LocalDate>
fn local_date_add_days(d: &LocalDate, days: Int) -> LocalDate
fn local_date_add_months(d: &LocalDate, months: Int) -> LocalDate
fn local_date_add_years(d: &LocalDate, years: Int) -> LocalDate
fn local_date_add_period(d: &LocalDate, p: &Period) -> LocalDate
fn local_date_days_between(a: &LocalDate, b: &LocalDate) -> Int
fn local_date_compare(a: &LocalDate, b: &LocalDate) -> Int
fn local_date_day_of_week(d: &LocalDate) -> Int
fn local_date_day_of_year(d: &LocalDate) -> Int
fn local_date_is_leap_year(d: &LocalDate) -> Bool
fn local_date_length_of_month(d: &LocalDate) -> Int
fn period_between(start: &LocalDate, end: &LocalDate) -> Period
fn local_time_is_valid(hour: Int, minute: Int, second: Int, millisecond: Int) -> Bool
fn local_time(hour: Int, minute: Int, second: Int, millisecond: Int) -> Option<LocalTime>
fn local_time_midnight() -> LocalTime
fn local_time_from_datetime(dt: &DateTime) -> LocalTime
fn local_time_to_ms_of_day(t: &LocalTime) -> Int
fn local_time_from_ms_of_day(ms: Int) -> LocalTime
fn local_time_format_iso(t: &LocalTime) -> String
fn local_time_parse_iso(s: &String) -> Option<LocalTime>
fn local_time_compare(a: &LocalTime, b: &LocalTime) -> Int
fn local_time_add_duration(t: &LocalTime, d: &Duration) -> (LocalTime, Int)
fn local_time_between(a: &LocalTime, b: &LocalTime) -> Duration
fn time_zone_utc() -> TimeZone
fn time_zone_fixed_offset(offset_seconds: Int) -> Option<TimeZone>
fn time_format_offset(offset_seconds: Int) -> String
fn time_zone_iana(name: &String) -> Option<TimeZone>
fn time_zone_is_known_iana(name: &String) -> Bool
fn time_zone_names() -> List<String>
fn time_tzdata_version() -> String
fn time_zone_posix(spec: &String) -> Option<TimeZone>
fn time_zone_id(zone: &TimeZone) -> String
fn time_zone_local() -> TimeZone
fn time_split(s: &String, separator: Int) -> List<String>
fn time_parse_int_text(s: &String) -> Int
fn time_load_zone(zone: &TimeZone) -> TzRuleSet
fn time_posix_name(s: &String, pos: Int) -> (String, Int, Bool)
fn time_posix_offset(s: &String, pos: Int) -> (Int, Int, Bool)
fn time_posix_rule_day(s: &String, pos: Int) -> (Int, Int, Int, Int, Int, Int, Bool)
fn time_parse_posix(spec: &String) -> Option<PosixRule>
fn time_rule_day_number(kind: Int, month: Int, week: Int, weekday: Int, day: Int, year: Int) -> Int
fn time_posix_transition(rule: &PosixRule, year: Int, is_start: Bool) -> Int
fn time_posix_offset_at(rule: &PosixRule, epoch_seconds: Int) -> TzOffsetInfo
fn time_zone_offset_at_seconds(zone: &TimeZone, epoch_seconds: Int) -> TzOffsetInfo
fn time_offset_in_set(set: &TzRuleSet, epoch_seconds: Int) -> TzOffsetInfo
fn time_zone_offset_at(zone: &TimeZone, instant: &Instant) -> TzOffsetInfo
fn time_zone_is_dst_at(zone: &TimeZone, instant: &Instant) -> Bool
fn time_zone_next_transition(zone: &TimeZone, instant: &Instant) -> Option<Instant>
fn zoned_from_instant(instant: &Instant, zone: &TimeZone) -> ZonedDateTime
fn zoned_to_instant(z: &ZonedDateTime) -> Instant
fn zoned_with_zone(z: &ZonedDateTime, zone: &TimeZone) -> ZonedDateTime
fn time_today_in_zone(zone: &TimeZone) -> LocalDate
fn zoned_from_local(local: &DateTime, zone: &TimeZone, gap_policy: Int, fold_policy: Int) -> Option<ZonedDateTime>
fn zoned_from_local_default(local: &DateTime, zone: &TimeZone) -> Option<ZonedDateTime>
fn zoned_add_duration(z: &ZonedDateTime, d: &Duration) -> Option<ZonedDateTime>
fn zoned_add_period(z: &ZonedDateTime, p: &Period) -> Option<ZonedDateTime>
fn zoned_between(a: &ZonedDateTime, b: &ZonedDateTime) -> Duration
fn zoned_compare(a: &ZonedDateTime, b: &ZonedDateTime) -> Int
fn zoned_format_iso(z: &ZonedDateTime) -> String
fn zoned_parse_iso(s: &String) -> Option<ZonedDateTime>
fn time_written_offset_seconds(s: &String) -> Int
fn clock_system() -> Clock
fn clock_fixed(instant: &Instant) -> Clock
fn clock_offset(duration: &Duration) -> Clock
fn clock_now(clock: &Clock) -> Instant
fn clock_monotonic_now(clock: &Clock) -> MonotonicInstant
fn clock_now_in_zone(clock: &Clock, zone: &TimeZone) -> ZonedDateTime
fn timer_start(duration: &Duration) -> Timer
fn timer_remaining(timer: &Timer) -> Duration
fn timer_expired(timer: &Timer) -> Bool
fn timer_elapsed(timer: &Timer) -> Duration
fn timer_wait(timer: &Timer) -> Unit
fn timer_reset(timer: &mut Timer) -> Unit
fn stopwatch_new() -> Stopwatch
fn stopwatch_start(sw: &mut Stopwatch) -> Unit
fn stopwatch_stop(sw: &mut Stopwatch) -> Duration
fn stopwatch_resume(sw: &mut Stopwatch) -> Unit
fn stopwatch_reset(sw: &mut Stopwatch) -> Unit
fn stopwatch_elapsed(sw: &Stopwatch) -> Duration
fn stopwatch_is_running(sw: &Stopwatch) -> Bool
fn stopwatch_lap(sw: &mut Stopwatch) -> Duration
fn time_sleep(duration: &Duration) -> Unit
fn time_sleep_until(deadline: &MonotonicInstant) -> Unit
fn time_timeout<T>(duration: &Duration, operation: fn() -> T) -> Option<T>
fn time_month_name(month: Int, locale: &String) -> String
fn time_weekday_name(weekday: Int, locale: &String) -> String
fn time_nth_field(s: &String, index: Int) -> String
fn time_first_codepoints(s: &String, count: Int) -> String
fn time_bytes_eq_at(s: &String, at: Int, wanted: &String) -> Bool
fn time_locale_language(locale: &String) -> String
fn time_locale_is(locale: &String, wanted: &String) -> Bool
fn time_arabic_digits(s: &String) -> String
fn time_format_pattern(local: &DateTime, pattern: &String, locale: &String) -> String
fn time_format_pattern_zoned(local: &DateTime, pattern: &String, locale: &String, abbrev: &String, offset_seconds: Int, has_zone: Bool) -> String
fn zoned_format_pattern(z: &ZonedDateTime, pattern: &String, locale: &String) -> String
fn time_format_date(date: &LocalDate, locale: &String) -> String
fn time_format_datetime(z: &ZonedDateTime, locale: &String) -> String
fn time_parse_datetime_pattern(text: &String, pattern: &String) -> Option<DateTime>
fn time_parse_date(text: &String, format: &String) -> Option<LocalDate>
fn time_timeout_cancellable<T>(duration: &Duration, operation: fn(CancelToken) -> T) -> Option<T>
async fn time_sleep_async(duration: Duration) -> Unit
```
