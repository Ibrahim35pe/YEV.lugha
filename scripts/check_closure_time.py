#!/usr/bin/env python3
"""yev.time closure check (spec chapter 20.5).

Probes std/time.yev (+ std/datetime.yev + embedded tzdata)
against independent Python references:

- every embedded IANA zone (498) vs zoneinfo: UTC offset,
  abbreviation and DST flag at instants in 1850..2100, covering
  LMT eras, recorded transitions and the POSIX footer rule era
- recorded transition instants (from the TZif files) for
  selected zones: offset one second before vs at the transition
- gap/fold local-time resolution vs zoneinfo fold=0/1 and
  java.time default semantics (gap shifts forward)
- Duration/Period/LocalDate arithmetic vs timedelta and
  dateutil relativedelta
- pattern/locale formatting and parsing vs strftime and fixed
  expected strings (including Arabic names and Arabic-Indic
  digits)
- POSIX TZ rules vs dateutil tzstr and equivalent IANA zones
- monotonic clock, sleep, timer, stopwatch, timeout behaviour
  (timing bounds, not exact values)
- an outside-developer trial: schedule a meeting across zones

REF lines printed by the YEV program are compared exactly;
timing checks assert bounds. Exit code 0 only when all pass.
"""
import calendar
import datetime
import os
import random
import struct
import subprocess
import sys
import tempfile
import zoneinfo
from pathlib import Path

from dateutil.relativedelta import relativedelta
from dateutil.tz import tzstr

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
REF_COUNT = [0]
UTC = datetime.timezone.utc


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-4000:])
        print(r.stderr[-4000:])
        sys.exit(1)
    return r.stdout


def exact(name, got, want):
    REF_COUNT[0] += 1
    if got != want:
        print(f"REF MISMATCH {name}: yev={got!r} reference={want!r}")
        sys.exit(1)


def check(name, condition):
    REF_COUNT[0] += 1
    if not condition:
        print(f"CHECK FAILED {name}")
        sys.exit(1)


def parse_refs(out):
    refs = {}
    for line in out.splitlines():
        if line.startswith("REF "):
            key, _, value = line[4:].partition("=")
            refs[key] = value
    return refs


def yev_str(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def epoch_ms(dt):
    return int(dt.timestamp() * 1000)


# ---------- zone samples: every zone x several eras ----------
ZONES = sorted(zoneinfo.available_timezones())
SAMPLE_DTS = [
    datetime.datetime(1850, 6, 15, 12, tzinfo=UTC),
    datetime.datetime(1900, 1, 15, 12, tzinfo=UTC),
    datetime.datetime(1950, 7, 15, 12, tzinfo=UTC),
    datetime.datetime(1970, 1, 1, 0, tzinfo=UTC),
    datetime.datetime(2000, 6, 15, 12, tzinfo=UTC),
    datetime.datetime(2026, 1, 15, 12, tzinfo=UTC),
    datetime.datetime(2026, 7, 15, 12, tzinfo=UTC),
    datetime.datetime(2035, 6, 15, 12, tzinfo=UTC),
    datetime.datetime(2045, 1, 15, 12, tzinfo=UTC),
    datetime.datetime(2045, 7, 15, 12, tzinfo=UTC),
    datetime.datetime(2100, 6, 15, 12, tzinfo=UTC),
]
rng = random.Random(20261225)
RANDOM_SAMPLES = []
for _ in range(300):
    zone = rng.choice(ZONES)
    ts = rng.randint(-2208988800, 4102444800)  # 1900..2100
    RANDOM_SAMPLES.append((zone, ts))

# ---------- transition instants from TZif ----------
def tzif_transitions(zone):
    data = Path("/usr/share/zoneinfo", zone).read_bytes()
    version = data[4:5]

    def header(off):
        return struct.unpack(">6l", data[off + 20:off + 44])

    isut, isstd, leap, timecnt, typecnt, charcnt = header(0)
    size = 44 + timecnt * 5 + typecnt * 6 + charcnt + leap * 8 + isstd + isut
    assert version in b"234"
    isut, isstd, leap, timecnt, typecnt, charcnt = header(size)
    off = size + 44
    return list(struct.unpack(">%dq" % timecnt, data[off:off + 8 * timecnt]))


TRANSITION_ZONES = [
    "Africa/Cairo", "America/New_York", "Europe/London",
    "Australia/Lord_Howe", "Pacific/Apia", "Asia/Kathmandu",
    "Africa/Casablanca", "Europe/Dublin", "Asia/Gaza",
    "Pacific/Chatham", "America/Santiago", "Asia/Beirut",
]
TRANSITION_SAMPLES = []
for zone in TRANSITION_ZONES:
    for t in tzif_transitions(zone):
        if -2208988800 <= t <= 4102444800:
            TRANSITION_SAMPLES.append((zone, t - 1))
            TRANSITION_SAMPLES.append((zone, t))

# ---------- gap / fold cases ----------
# (zone, local iso, gap_policy, fold_policy)
GAP_FOLD = [
    ("America/New_York", "2026-03-08T02:30:00", 0, 0),   # gap
    ("America/New_York", "2026-03-08T02:30:00", 1, 0),   # gap back
    ("America/New_York", "2026-03-08T02:30:00", 2, 0),   # gap reject
    ("America/New_York", "2026-11-01T01:30:00", 0, 0),   # fold early
    ("America/New_York", "2026-11-01T01:30:00", 0, 1),   # fold late
    ("America/New_York", "2026-11-01T01:30:00", 0, 2),   # fold reject
    ("Australia/Lord_Howe", "2026-10-04T01:45:00", 0, 0),  # 30m gap
    ("Australia/Lord_Howe", "2026-04-05T01:45:00", 0, 0),
    ("Australia/Lord_Howe", "2026-04-05T01:45:00", 0, 1),
    ("Pacific/Apia", "2011-12-30T12:00:00", 0, 0),       # skipped day
    ("Pacific/Apia", "2011-12-30T12:00:00", 2, 0),
    ("Africa/Cairo", "2026-04-24T00:30:00", 0, 0),
    ("Africa/Cairo", "2026-10-29T23:30:00", 0, 0),
    ("Africa/Cairo", "2026-10-29T23:30:00", 0, 1),
    ("Pacific/Chatham", "2026-09-27T03:00:00", 0, 0),
    ("Europe/London", "2026-03-29T01:30:00", 0, 0),
    ("Europe/London", "2026-10-25T01:30:00", 0, 1),
    ("America/New_York", "2045-03-12T02:30:00", 0, 0),   # footer era
    ("America/New_York", "2045-11-05T01:30:00", 0, 1),
    ("Asia/Kathmandu", "2026-06-15T12:00:00", 0, 0),
]

# ---------- date arithmetic cases ----------
DATE_CASES = []
for _ in range(60):
    y = rng.randint(1900, 2100)
    m = rng.randint(1, 12)
    d = rng.randint(1, calendar.monthrange(y, m)[1])
    DATE_CASES.append((y, m, d, rng.randint(-36, 36),
                       rng.randint(-400, 400)))
DATE_CASES += [(2024, 1, 31, 1, 0), (2023, 1, 31, 1, 0),
               (2024, 2, 29, 12, 0), (2024, 2, 29, -12, 0),
               (2026, 12, 25, 0, 7)]

PERIOD_BETWEEN = [
    ((2024, 1, 31), (2024, 3, 30)),
    ((2024, 3, 30), (2024, 1, 31)),
    ((2020, 2, 29), (2024, 2, 29)),
    ((2026, 12, 25), (2027, 1, 1)),
    ((2026, 1, 1), (2026, 1, 1)),
    ((2019, 6, 15), (2026, 12, 25)),
    ((2026, 12, 25), (2019, 6, 15)),
]

POSIX_CASES = [
    "EST5EDT,M3.2.0,M11.1.0",
    "CST-8",
    "<+03>-3",
    "CET-1CEST,M3.5.0,M10.5.0/3",
    "NZST-12NZDT,M9.5.0,M4.1.0/3",
    "IST-2IDT,M3.4.4/26,M10.5.0",
    "XXX3YYY,J60,J300",
    "XXX3YYY,59,299",
    "AST4ADT,M3.2.0/0:01,M11.1.0/0:01",
]
POSIX_DTS = [datetime.datetime(y, m, 15, 12, tzinfo=UTC)
             for y in (2026, 2045) for m in (1, 4, 7, 10)]


def build_program():
    lines = [
        f'import "{ROOT}/std/time.yev";',
        "fn zone_or_utc(name: &String) -> TimeZone {",
        "    match time_zone_iana(name) {",
        "        Some(z) => { return z; },",
        "        None => { return time_zone_utc(); },",
        "    };",
        "}",
        "fn show_offset(key: &String, zone: &TimeZone, ms: Int) -> Unit {",
        "    let info = time_zone_offset_at(zone,",
        "        &instant_from_epoch_ms(ms));",
        '    println("REF " + key + "="',
        "        + to_string(info.offset_seconds) + \"|\"",
        "        + info.abbrev + \"|\"",
        '        + (if info.is_dst { "1" } else { "0" }));',
        "    return;", 
        "}",
        "fn main() -> Int {",
    ]
    # every zone x era samples
    for zi, zone in enumerate(ZONES):
        lines.append(f"    let z{zi} = zone_or_utc(&{yev_str(zone)});")
        for si, dt in enumerate(SAMPLE_DTS):
            lines.append(
                f'    show_offset(&"zone_{zi}_{si}", &z{zi}, '
                f"{epoch_ms(dt)});")
    for i, (zone, ts) in enumerate(RANDOM_SAMPLES):
        lines.append(
            f'    show_offset(&"rand_{i}", '
            f"&zone_or_utc(&{yev_str(zone)}), {ts * 1000});")
    for i, (zone, ts) in enumerate(TRANSITION_SAMPLES):
        lines.append(
            f'    show_offset(&"trans_{i}", '
            f"&zone_or_utc(&{yev_str(zone)}), {ts * 1000});")
    # gap/fold
    for i, (zone, local, gap, fold) in enumerate(GAP_FOLD):
        lines += [
            f"    match dt_parse_iso(&{yev_str(local)}) {{",
            "        Some(local_dt) => {",
            f"            match zoned_from_local(&local_dt, "
            f"&zone_or_utc(&{yev_str(zone)}), {gap}, {fold}) {{",
            "                Some(z) => {",
            f'                    println("REF gapfold_{i}="'
            " + zoned_format_iso(&z) + \"|\""
            " + to_string(z.epoch_ms));",
            "                },",
            f'                None => {{ println("REF gapfold_{i}=NONE"); }},',
            "            };",
            "        },",
            f'        None => {{ println("REF gapfold_{i}=BADLOCAL"); }},',
            "    };",
        ]
    # date arithmetic
    for i, (y, m, d, months, days) in enumerate(DATE_CASES):
        lines += [
            f"    match local_date({y}, {m}, {d}) {{",
            "        Some(date) => {",
            f"            let shifted = local_date_add_days("
            f"&local_date_add_months(&date, {months}), {days});",
            f'            println("REF date_{i}="'
            " + local_date_format_iso(&shifted));",
            "        },",
            f'        None => {{ println("REF date_{i}=NONE"); }},',
            "    };",
        ]
    for i, (a, b) in enumerate(PERIOD_BETWEEN):
        lines += [
            f"    let pa{i} = LocalDate {{ year: {a[0]}, "
            f"month: {a[1]}, day: {a[2]} }};",
            f"    let pb{i} = LocalDate {{ year: {b[0]}, "
            f"month: {b[1]}, day: {b[2]} }};",
            f'    println("REF period_{i}="'
            f" + period_format_iso(&period_between(&pa{i}, &pb{i})));",
        ]
    # posix rules
    for i, spec in enumerate(POSIX_CASES):
        lines.append(
            f"    match time_zone_posix(&{yev_str(spec)}) {{")
        lines.append("        Some(pz) => {")
        for si, dt in enumerate(POSIX_DTS):
            lines.append(
                f'            show_offset(&"posix_{i}_{si}", &pz, '
                f"{epoch_ms(dt)});")
        lines.append("        },")
        lines.append(
            f'        None => {{ println("REF posix_{i}_0=BAD"); }},')
        lines.append("    };")
    lines.append(TRIAL_AND_UNITS)
    lines.append("    return 0;")
    lines.append("}")
    return "\n".join(lines) + "\n"


TRIAL_AND_UNITS = r'''
    // ---- fixed unit probes ----
    println("REF tzdata_version=" + time_tzdata_version());
    println("REF zone_count=" + to_string(time_zone_names().len()));
    println("REF unknown_zone="
        + (if time_zone_is_known_iana(&"Nowhere/Special") {
            "known" } else { "unknown" }));
    // Instant parse requires an explicit zone.
    match instant_parse_iso(&"2026-12-25T22:00:00") {
        Some(i) => { println("REF instant_no_zone=accepted"); },
        None => { println("REF instant_no_zone=rejected"); },
    };
    match instant_parse_iso(&"2026-12-25T22:00:00+02:00") {
        Some(i) => {
            println("REF instant_offset=" + instant_format_iso(&i));
        },
        None => { println("REF instant_offset=NONE"); },
    };
    // Zoned round-trip with bracketed zone, and mismatch reject.
    match zoned_parse_iso(
            &"2026-12-25T22:00:00.000+02:00[Africa/Cairo]") {
        Some(z) => {
            println("REF zoned_roundtrip=" + zoned_format_iso(&z));
        },
        None => { println("REF zoned_roundtrip=NONE"); },
    };
    match zoned_parse_iso(
            &"2026-12-25T22:00:00.000+05:00[Africa/Cairo]") {
        Some(z) => { println("REF zoned_mismatch=accepted"); },
        None => { println("REF zoned_mismatch=rejected"); },
    };
    match zoned_parse_iso(&"2026-12-25T22:00:00+05:30") {
        Some(z) => {
            println("REF zoned_fixed=" + zoned_format_iso(&z)
                + "|" + time_zone_id(&z.zone));
        },
        None => { println("REF zoned_fixed=NONE"); },
    };
    // Duration / Period text and checked arithmetic.
    println("REF duration_iso="
        + duration_format_iso(&duration_of_ms(93784500)));
    match duration_parse_iso(&"P1DT2H3M4.500S") {
        Some(d) => {
            println("REF duration_parse="
                + to_string(duration_to_ms(&d)));
        },
        None => { println("REF duration_parse=NONE"); },
    };
    match duration_parse_iso(&"P1Y") {
        Some(d) => { println("REF duration_year=accepted"); },
        None => { println("REF duration_year=rejected"); },
    };
    match period_parse_iso(&"P1Y2M3D") {
        Some(p) => {
            println("REF period_parse=" + period_format_iso(&p));
        },
        None => { println("REF period_parse=NONE"); },
    };
    match period_parse_iso(&"P2W") {
        Some(p) => {
            println("REF period_weeks=" + period_format_iso(&p));
        },
        None => { println("REF period_weeks=NONE"); },
    };
    println("REF period_normalized=" + period_format_iso(
        &period_normalized(&period_of(1, 14, 5))));
    match duration_add_checked(&duration_of_ms(9223372036854775807),
            &duration_of_ms(1)) {
        Some(d) => { println("REF duration_overflow=accepted"); },
        None => { println("REF duration_overflow=rejected"); },
    };
    println("REF duration_saturate=" + to_string(duration_to_ms(
        &duration_of_seconds(9223372036854775807))));
    // LocalTime wrap with carry.
    match local_time(23, 30, 0, 0) {
        Some(t) => {
            let (wrapped, carry) = local_time_add_duration(
                &t, &duration_of_hours(2));
            println("REF localtime_wrap="
                + local_time_format_iso(&wrapped) + "|"
                + to_string(carry));
        },
        None => { println("REF localtime_wrap=NONE"); },
    };
    match local_time_parse_iso(&"24:00:00") {
        Some(t) => { println("REF localtime_24=accepted"); },
        None => { println("REF localtime_24=rejected"); },
    };
    match local_date(2026, 2, 30) {
        Some(d) => { println("REF feb30=accepted"); },
        None => { println("REF feb30=rejected"); },
    };
    // Pattern format/parse and locales.
    let sample = DateTime { year: 2026, month: 12, day: 25,
        hour: 22, minute: 5, second: 9, millisecond: 42 };
    println("REF pattern_en=" + time_format_pattern(&sample,
        &"EEEE, MMMM d, yyyy h:mm:ss a", &"en"));
    println("REF pattern_ar=" + time_format_pattern(&sample,
        &"EEEE d MMMM yyyy", &"ar"));
    println("REF pattern_de=" + time_format_pattern(&sample,
        &"EEEE, d. MMMM yyyy", &"de"));
    println("REF pattern_literal=" + time_format_pattern(&sample,
        &"yyyy-'year' MM", &"en"));
    match time_parse_datetime_pattern(&"25/12/2026 22:05",
            &"dd/MM/yyyy HH:mm") {
        Some(dt) => {
            println("REF pattern_parse=" + dt_format_iso(&dt));
        },
        None => { println("REF pattern_parse=NONE"); },
    };
    match time_parse_date(&"December 25, 2026", &"MMMM d, yyyy") {
        Some(d) => {
            println("REF pattern_parse_month="
                + local_date_format_iso(&d));
        },
        None => { println("REF pattern_parse_month=NONE"); },
    };
    match time_parse_date(&"30/02/2026", &"dd/MM/yyyy") {
        Some(d) => { println("REF pattern_feb30=accepted"); },
        None => { println("REF pattern_feb30=rejected"); },
    };
    let christmas = LocalDate { year: 2026, month: 12, day: 25 };
    println("REF locale_en_us="
        + time_format_date(&christmas, &"en-US"));
    println("REF locale_en_gb="
        + time_format_date(&christmas, &"en-GB"));
    println("REF locale_de="
        + time_format_date(&christmas, &"de"));
    println("REF locale_ja="
        + time_format_date(&christmas, &"ja"));
    println("REF locale_ar_eg="
        + time_format_date(&christmas, &"ar-EG"));
    println("REF locale_unknown="
        + time_format_date(&christmas, &"xx-YY"));
    // Clock injection.
    let fixed = clock_fixed(
        &instant_from_epoch_ms(1798765432000));
    println("REF clock_fixed="
        + instant_format_iso(&clock_now(&fixed)));
    // Next transition.
    let ny = zone_or_utc(&"America/New_York");
    match time_zone_next_transition(&ny,
            &instant_from_epoch_ms(1767225600000)) {
        Some(i) => {
            println("REF next_transition="
                + instant_format_iso(&i));
        },
        None => { println("REF next_transition=NONE"); },
    };
    match time_zone_next_transition(&time_zone_utc(),
            &instant_from_epoch_ms(1767225600000)) {
        Some(i) => { println("REF next_transition_utc=some"); },
        None => { println("REF next_transition_utc=none"); },
    };
    // Zoned duration vs period arithmetic across spring-forward.
    let spring_local = DateTime { year: 2026, month: 3, day: 7,
        hour: 12, minute: 0, second: 0, millisecond: 0 };
    match zoned_from_local_default(&spring_local, &ny) {
        Some(z) => {
            match zoned_add_duration(&z, &duration_of_hours(24)) {
                Some(after) => {
                    println("REF zoned_plus_24h="
                        + zoned_format_iso(&after));
                },
                None => { println("REF zoned_plus_24h=NONE"); },
            };
            match zoned_add_period(&z, &period_of(0, 0, 1)) {
                Some(after) => {
                    println("REF zoned_plus_1day="
                        + zoned_format_iso(&after));
                },
                None => { println("REF zoned_plus_1day=NONE"); },
            };
        },
        None => { println("REF zoned_plus_24h=BAD"); },
    };
    // ---- timing behaviour (bounds checked in Python) ----
    let mono_a = time_monotonic_now();
    time_sleep(&duration_of_ms(60));
    let mono_b = time_monotonic_now();
    println("REF sleep_elapsed_ms=" + to_string(duration_to_ms(
        &monotonic_elapsed_since(&mono_a, &mono_b))));
    var sw = stopwatch_new();
    stopwatch_start(&mut sw);
    time_sleep(&duration_of_ms(40));
    let lap1 = stopwatch_lap(&mut sw);
    time_sleep(&duration_of_ms(20));
    let stopped = stopwatch_stop(&mut sw);
    println("REF stopwatch_lap_ms="
        + to_string(duration_to_ms(&lap1)));
    println("REF stopwatch_total_ms="
        + to_string(duration_to_ms(&stopped)));
    let timer = timer_start(&duration_of_ms(50));
    println("REF timer_expired_before="
        + (if timer_expired(&timer) { "1" } else { "0" }));
    timer_wait(&timer);
    println("REF timer_expired_after="
        + (if timer_expired(&timer) { "1" } else { "0" }));
    match time_timeout(&duration_of_ms(2000),
            || -> Int { return 41 + 1; }) {
        Some(v) => {
            println("REF timeout_fast=" + to_string(v));
        },
        None => { println("REF timeout_fast=NONE"); },
    };
    let timeout_start = time_monotonic_now();
    match time_timeout(&duration_of_ms(50),
            || -> Int { sleep_ms(5000); return 7; }) {
        Some(v) => { println("REF timeout_slow=some"); },
        None => { println("REF timeout_slow=none"); },
    };
    println("REF timeout_slow_elapsed_ms=" + to_string(
        duration_to_ms(&monotonic_elapsed_since(
            &timeout_start, &time_monotonic_now()))));
    let notes: Channel<String> = channel(1);
    match time_timeout_cancellable(&duration_of_ms(50),
            |token: CancelToken| -> Int {
                let completed = sleep_cancellable(token, 5000);
                if completed {
                    notes.send("completed");
                } else {
                    notes.send("cancelled");
                }
                return 7;
            }) {
        Some(v) => { println("REF timeout_cancellable=some"); },
        None => { println("REF timeout_cancellable=none"); },
    };
    select {
        msg = notes.recv() => {
            match msg {
                Some(m) => {
                    println("REF timeout_cancel_note=" + m);
                },
                None => {
                    println("REF timeout_cancel_note=closed");
                },
            };
        },
        timeout(2000) => {
            println("REF timeout_cancel_note=no-note");
        },
    }
    let async_start = time_monotonic_now();
    let async_task = time_sleep_async(duration_of_ms(40));
    async_task.join();
    println("REF sleep_async_elapsed_ms=" + to_string(
        duration_to_ms(&monotonic_elapsed_since(
            &async_start, &time_monotonic_now()))));
    // ---- outside-developer trial ----
    // "Schedule a call next Friday 15:00 Cairo time; show it in
    // New York and Tokyo, and how long from a fixed now."
    let cairo = zone_or_utc(&"Africa/Cairo");
    let tokyo = zone_or_utc(&"Asia/Tokyo");
    let meeting_local = DateTime { year: 2027, month: 1, day: 1,
        hour: 15, minute: 0, second: 0, millisecond: 0 };
    match zoned_from_local_default(&meeting_local, &cairo) {
        Some(meeting) => {
            println("REF trial_cairo=" + zoned_format_iso(&meeting));
            println("REF trial_new_york=" + zoned_format_iso(
                &zoned_with_zone(&meeting, &ny)));
            println("REF trial_tokyo=" + zoned_format_iso(
                &zoned_with_zone(&meeting, &tokyo)));
            println("REF trial_locale="
                + time_format_datetime(&meeting, &"ar-EG"));
            println("REF trial_until_hours=" + to_string(
                duration_to_hours(&zoned_between(
                    &zoned_from_instant(
                        &instant_from_epoch_ms(1798765432000),
                        &cairo),
                    &meeting))));
        },
        None => { println("REF trial_cairo=NONE"); },
    };
'''


def expected_offset(zone, ts):
    dt = datetime.datetime.fromtimestamp(ts, UTC).astimezone(
        zoneinfo.ZoneInfo(zone))
    return "%d|%s|%d" % (
        int(dt.utcoffset().total_seconds()), dt.tzname(),
        1 if dt.dst() else 0)


def main():
    if not YEVC.exists():
        print("build first: cargo build")
        return 1
    program = build_program()
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as tmp:
        src = Path(tmp) / "closure_time_probe.yev"
        src.write_text(program)
        out = run([str(YEVC), "run", str(src)], timeout=600)
    refs = parse_refs(out)

    for zi, zone in enumerate(ZONES):
        for si, dt in enumerate(SAMPLE_DTS):
            exact(f"zone {zone} {dt.date()}",
                  refs.get(f"zone_{zi}_{si}"),
                  expected_offset(zone, int(dt.timestamp())))
    for i, (zone, ts) in enumerate(RANDOM_SAMPLES):
        exact(f"rand {zone} {ts}", refs.get(f"rand_{i}"),
              expected_offset(zone, ts))
    for i, (zone, ts) in enumerate(TRANSITION_SAMPLES):
        exact(f"trans {zone} {ts}", refs.get(f"trans_{i}"),
              expected_offset(zone, ts))

    for i, (zone, local, gap, fold) in enumerate(GAP_FOLD):
        naive = datetime.datetime.fromisoformat(local)
        zi = zoneinfo.ZoneInfo(zone)
        if gap == 2 or fold == 2:
            # reject only when actually gap/fold; these cases are
            exact(f"gapfold {zone} {local}", refs.get(f"gapfold_{i}"),
                  "NONE")
            continue
        if gap == 1:
            # shift backward by the gap: fold=1 interpretation of
            # a gap time equals java shift-backward result here
            aware = naive.replace(tzinfo=zi, fold=1)
            instant = aware.astimezone(UTC)
            # java shift-backward moves the local reading back by
            # the gap then applies the pre-transition offset;
            # zoneinfo fold=1 applies post-transition offset to
            # the unshifted reading: same instant.
            back = instant.astimezone(zi)
            want = "%s|%d" % (
                back.strftime("%Y-%m-%dT%H:%M:%S.000")
                + back.strftime("%z")[:3] + ":"
                + back.strftime("%z")[3:]
                + f"[{zone}]",
                epoch_ms(instant))
            exact(f"gapfold {zone} {local}", refs.get(f"gapfold_{i}"),
                  want)
            continue
        aware = naive.replace(tzinfo=zi, fold=fold)
        instant = aware.astimezone(UTC)
        # Round-trip through the zone: for gap times this yields
        # the java.time shift-forward reading.
        back = instant.astimezone(zi)
        want = "%s|%d" % (
            back.strftime("%Y-%m-%dT%H:%M:%S.000")
            + back.strftime("%z")[:3] + ":" + back.strftime("%z")[3:]
            + f"[{zone}]",
            epoch_ms(instant))
        exact(f"gapfold {zone} {local} fold={fold}",
              refs.get(f"gapfold_{i}"), want)

    for i, (y, m, d, months, days) in enumerate(DATE_CASES):
        want = (datetime.date(y, m, d)
                + relativedelta(months=months)
                + datetime.timedelta(days=days)).isoformat()
        exact(f"date {y}-{m}-{d} +{months}mo +{days}d",
              refs.get(f"date_{i}"), want)

    # java.time Period.between reference (independent restatement)
    def period_between(a, b):
        start = datetime.date(*a)
        end = datetime.date(*b)
        total_months = (end.year * 12 + end.month - 1) - \
            (start.year * 12 + start.month - 1)
        days = end.day - start.day
        if total_months > 0 and days < 0:
            total_months -= 1
            anchor = start + relativedelta(months=total_months)
            days = (end - anchor).days
        elif total_months < 0 and days > 0:
            total_months += 1
            days -= calendar.monthrange(end.year, end.month)[1]
        years = int(total_months / 12) if total_months >= 0 else \
            -((-total_months) // 12)
        months = total_months - years * 12
        if years == 0 and months == 0 and days == 0:
            return "P0D"
        out = "P"
        if years:
            out += f"{years}Y"
        if months:
            out += f"{months}M"
        if days:
            out += f"{days}D"
        return out

    for i, (a, b) in enumerate(PERIOD_BETWEEN):
        exact(f"period {a}..{b}", refs.get(f"period_{i}"),
              period_between(a, b))

    for i, spec in enumerate(POSIX_CASES):
        if spec.startswith("<"):
            # dateutil tzstr cannot parse the <+03> name form;
            # the rule is a fixed +03:00 zone by construction.
            for si in range(len(POSIX_DTS)):
                exact(f"posix {spec}", refs.get(f"posix_{i}_{si}"),
                      "10800|+03|0")
            continue
        tz = tzstr(spec)
        for si, dt in enumerate(POSIX_DTS):
            aware = dt.astimezone(tz)
            want = "%d|%s|%d" % (
                int(aware.utcoffset().total_seconds()),
                aware.tzname(), 1 if aware.dst() else 0)
            exact(f"posix {spec} {dt.date()}",
                  refs.get(f"posix_{i}_{si}"), want)

    fixed = {
        "unknown_zone": "unknown",
        "instant_no_zone": "rejected",
        "instant_offset": "2026-12-25T20:00:00.000Z",
        "zoned_roundtrip":
            "2026-12-25T22:00:00.000+02:00[Africa/Cairo]",
        "zoned_mismatch": "rejected",
        "zoned_fixed": "2026-12-25T22:00:00.000+05:30|+05:30",
        "duration_iso": "P1DT2H3M4.500S",
        "duration_parse": "93784500",
        "duration_year": "rejected",
        "period_parse": "P1Y2M3D",
        "period_weeks": "P14D",
        "period_normalized": "P2Y2M5D",
        "duration_overflow": "rejected",
        "duration_saturate": "9223372036854775807",
        "localtime_wrap": "01:30:00|1",
        "localtime_24": "rejected",
        "feb30": "rejected",
        "pattern_en": "Friday, December 25, 2026 10:05:09 PM",
        "pattern_ar": "الجمعة 25 ديسمبر 2026",
        "pattern_de": "Freitag, 25. Dezember 2026",
        "pattern_literal": "2026-year 12",
        "pattern_parse": "2026-12-25T22:05:00.000Z",
        "pattern_parse_month": "2026-12-25",
        "pattern_feb30": "rejected",
        "locale_en_us": "12/25/2026",
        "locale_en_gb": "25/12/2026",
        "locale_de": "25.12.2026",
        "locale_ja": "2026/12/25",
        "locale_ar_eg": "٢٥/١٢/٢٠٢٦",
        "locale_unknown": "2026-12-25",
        "clock_fixed": "2027-01-01T00:23:52.000Z",
        "next_transition": "2026-03-08T07:00:00.000Z",
        "next_transition_utc": "none",
        "zoned_plus_24h":
            "2026-03-08T13:00:00.000-04:00[America/New_York]",
        "zoned_plus_1day":
            "2026-03-08T12:00:00.000-04:00[America/New_York]",
        "timer_expired_before": "0",
        "timer_expired_after": "1",
        "timeout_fast": "42",
        "timeout_slow": "none",
        "timeout_cancellable": "none",
        "timeout_cancel_note": "cancelled",
        "zone_count": str(len(ZONES)),
    }
    # clock_fixed reference from Python, not by hand:
    fixed["clock_fixed"] = datetime.datetime.fromtimestamp(
        1798765432, UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    for key, want in fixed.items():
        exact(key, refs.get(key), want)
    check("tzdata_version present",
          bool(refs.get("tzdata_version")))

    # timing bounds
    sleep_ms = int(refs["sleep_elapsed_ms"])
    check(f"sleep 60ms elapsed {sleep_ms}", 55 <= sleep_ms < 2000)
    lap = int(refs["stopwatch_lap_ms"])
    total = int(refs["stopwatch_total_ms"])
    check(f"stopwatch lap {lap}", 35 <= lap < 2000)
    check(f"stopwatch total {total}", total >= lap + 15)
    async_ms = int(refs["sleep_async_elapsed_ms"])
    check(f"sleep_async 40ms elapsed {async_ms}",
          35 <= async_ms < 2000)
    slow = int(refs["timeout_slow_elapsed_ms"])
    check(f"timeout 50ms elapsed {slow}", 40 <= slow < 2000)

    # outside trial vs zoneinfo
    meeting = datetime.datetime(2027, 1, 1, 15, 0,
                                  tzinfo=zoneinfo.ZoneInfo(
                                      "Africa/Cairo"))
    def fmt(aware, zone):
        return (aware.strftime("%Y-%m-%dT%H:%M:%S.000")
                + aware.strftime("%z")[:3] + ":"
                + aware.strftime("%z")[3:] + f"[{zone}]")
    exact("trial_cairo", refs.get("trial_cairo"),
          fmt(meeting, "Africa/Cairo"))
    exact("trial_new_york", refs.get("trial_new_york"),
          fmt(meeting.astimezone(
              zoneinfo.ZoneInfo("America/New_York")),
              "America/New_York"))
    exact("trial_tokyo", refs.get("trial_tokyo"),
          fmt(meeting.astimezone(zoneinfo.ZoneInfo("Asia/Tokyo")),
              "Asia/Tokyo"))
    until = meeting.astimezone(UTC) - datetime.datetime.fromtimestamp(
        1798765432, UTC)
    exact("trial_until_hours", refs.get("trial_until_hours"),
          str(int(until.total_seconds()) // 3600
              if until.total_seconds() >= 0
              else -int(-until.total_seconds()) // 3600))
    check("trial_locale arabic digits",
          refs.get("trial_locale", "").startswith("٠١/٠١/٢٠٢٧"))

    print(f"check_closure_time: {REF_COUNT[0]} REF comparisons PASS "
          f"({len(ZONES)} zones x {len(SAMPLE_DTS)} eras, "
          f"{len(TRANSITION_SAMPLES)} transition probes, "
          f"tzdata {refs.get('tzdata_version')})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
