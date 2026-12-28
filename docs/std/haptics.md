# `std/haptics.yev`

YEV haptics engine (written in YEV): the platform-
independent model layer for vibration / haptic feedback --
pattern definition and validation, timeline compilation with
intensity scaling, play/suppress policy (user setting, silent
mode, hardware capability) and rate limiting.

Honest scope: this does not drive a vibrator motor. The
platform adapter reports hardware facts (vibrator present,
amplitude control supported) and plays the compiled timeline
this layer returns. What IS real computation: pattern
validation, preset patterns as data, merging/scaling segments
into a timeline, energy estimation, priority preemption and
a rolling-window rate limiter.

Rules enforced here:
* a pattern is bounded: segment count, per-segment and
total duration, intensity/sharpness ranges -- an unbounded
buzz is refused, never truncated silently.
* user-disabled haptics and silent mode suppress feedback
with an explicit reason; only alarm-category patterns may
play through silent mode, and only if the user allowed it.
* without amplitude control, intensities quantize to on/off
in the compiled timeline -- the caller sees exactly what
the hardware will do, not a pretend gradient.
* plays are rate-limited (minimum interval + per-minute
cap) so a buggy loop cannot vibrate the phone to death.

Adapter status (closure36-c): DECISION/MODEL LAYER in
std, with one real wired path: the Tasks app bridge
(android/yev_android_bridge.c haptic_tick) plays preset
patterns on the real Vibrator, honouring user settings
and silent mode, for that app only. There is no generic
std API that drives a motor; the Java vibrate() in
YevHardwareSessions.java is compile-verified but uncalled.

## Adapter status

Adapter status (closure36-c): DECISION/MODEL LAYER in
std, with one real wired path: the Tasks app bridge
(android/yev_android_bridge.c haptic_tick) plays preset
patterns on the real Vibrator, honouring user settings
and silent mode, for that app only. There is no generic
std API that drives a motor; the Java vibrate() in
YevHardwareSessions.java is compile-verified but uncalled.

## Status

**(2) complete except deferred device/platform proof** — component `haptics`; audit basis: closure16-d (2) list #5. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/haptics.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/haptics.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/haptics.yev (see docs/std/haptics.md).
// Build and run: yevc run examples/std/haptics.yev
// Expected stdout:
// total_ms=130
// valid=true
import "../../std/haptics.yev";

fn main() -> Int {
    var pattern = hap_pattern_new(&"tap");
    hap_pattern_add(&mut pattern, 50, 80, 50);
    hap_pattern_add_pause(&mut pattern, 30);
    hap_pattern_add(&mut pattern, 50, 40, 50);
    println("total_ms=" + to_string(hap_pattern_total_ms(&pattern)));
    println("valid=" + to_string(hap_pattern_valid(&pattern)));
    return 0;
}
```

Output:

```output
total_ms=130
valid=true
```

## Types

- `struct HapSegment`
- `struct HapPattern`
- `struct HapEvent`
- `struct HapEngine`
- `struct HapWaveform`
- `struct HapAhapNumber`
- `struct HapAhapText`
- `struct HapAhapValue`

## Constants

`HAP_CATEGORY_FEEDBACK`, `HAP_CATEGORY_NOTIFICATION`, `HAP_CATEGORY_ALARM`, `HAP_PLAY`, `HAP_SUPPRESS_DISABLED`, `HAP_SUPPRESS_SILENT`, `HAP_SUPPRESS_NO_HARDWARE`, `HAP_SUPPRESS_RATE_LIMITED`, `HAP_SUPPRESS_BUSY`, `HAP_SUPPRESS_BAD_PATTERN`, `HAP_SUPPRESS_BAD_CATEGORY`, `HAP_MAX_SEGMENTS`, `HAP_MAX_SEGMENT_MS`, `HAP_MAX_PAUSE_MS`, `HAP_MAX_TOTAL_MS`, `HAP_MIN_INTERVAL_MS`, `HAP_MAX_PLAYS_PER_MINUTE`

## Functions

62 top-level functions. Methods on the types above are documented by their declarations in `std/haptics.yev` and by `yevc doc std/haptics.yev`.

```text
fn hap_copy(s: &String) -> String
fn hap_segment(duration_ms: Int, intensity: Int, sharpness: Int) -> HapSegment
fn hap_pattern_new(name: &String) -> HapPattern
fn hap_pattern_add(pattern: &mut HapPattern, duration_ms: Int, intensity: Int, sharpness: Int) -> Bool
fn hap_pattern_add_pause(pattern: &mut HapPattern, duration_ms: Int) -> Bool
fn hap_pattern_total_ms(pattern: &HapPattern) -> Int
fn hap_pattern_active_ms(pattern: &HapPattern) -> Int
fn hap_pattern_error(pattern: &HapPattern) -> String
fn hap_pattern_valid(pattern: &HapPattern) -> Bool
fn hap_pattern_energy(pattern: &HapPattern) -> Int
fn hap_preset(name: &String) -> HapPattern
fn hap_preset_names() -> List<String>
fn hap_compile(pattern: &HapPattern, user_percent: Int, amplitude_control: Bool) -> List<HapEvent>
fn hap_engine_new() -> HapEngine
fn hap_stop_current(engine: &mut HapEngine) -> Unit
fn hap_report_hardware(engine: &mut HapEngine, has_vibrator: Bool, amplitude_control: Bool) -> Unit
fn hap_set_user(engine: &mut HapEngine, enabled: Bool, percent: Int) -> Bool
fn hap_set_silent(engine: &mut HapEngine, silent: Bool, alarm_through_silent: Bool) -> Unit
fn hap_is_playing(engine: &HapEngine, now_ms: Int) -> Bool
fn hap_cancel(engine: &mut HapEngine, now_ms: Int) -> Bool
fn hap_age_in_window(now_ms: Int, then_ms: Int, window_ms: Int) -> Bool
fn hap_plays_in_window(engine: &HapEngine, now_ms: Int) -> Int
fn hap_decide(engine: &HapEngine, pattern: &HapPattern, category: Int, now_ms: Int) -> Int
fn hap_play(engine: &mut HapEngine, pattern: &HapPattern, category: Int, now_ms: Int) -> List<HapEvent>
fn hap_play_preset(engine: &mut HapEngine, name: &String, category: Int, now_ms: Int) -> List<HapEvent>
fn hap_verdict_name(code: Int) -> String
fn hap_pattern_scale(pattern: &HapPattern, percent: Int) -> HapPattern
fn hap_pattern_concat(a: &HapPattern, b: &HapPattern, gap_ms: Int) -> HapPattern
fn hap_amplitude_at(pattern: &HapPattern, t_ms: Int) -> Int
fn hap_pattern_to_waveform(pattern: &HapPattern) -> HapWaveform
fn hap_waveform_to_pattern(name: &String, waveform: &HapWaveform) -> HapPattern
fn hap_pattern_repeat(pattern: &HapPattern, times: Int, gap_ms: Int) -> HapPattern
fn hap_repeat_index_valid(segment_count: Int, repeat_index: Int) -> Bool
fn hap_category_name(category: Int) -> String
fn hap_plays_remaining(engine: &HapEngine, now_ms: Int) -> Int
fn hap_next_allowed_ms(engine: &HapEngine, now_ms: Int) -> Int
fn hap_envelope_samples(pattern: &HapPattern, step_ms: Int) -> List<Int>
fn hap_pattern_same_shape(a: &HapPattern, b: &HapPattern) -> Bool
fn hap_pattern_serialize(pattern: &HapPattern) -> String
fn hap_parse_int(s: &String, start: Int, stop: Int) -> Int
fn hap_pattern_parse(text: &String) -> HapPattern
fn hap_ahap_pad(value: Int, width: Int) -> String
fn hap_ahap_seconds(ms: Int) -> String
fn hap_ahap_fraction(percent: Int) -> String
fn hap_pattern_to_ahap(pattern: &HapPattern) -> String
fn hap_ahap_get(obj: &Json, key: &String) -> HapAhapValue
fn hap_ahap_get_number(obj: &Json, key: &String) -> HapAhapNumber
fn hap_ahap_get_text(obj: &Json, key: &String) -> HapAhapText
fn hap_ahap_keys_subset(obj: &Json, allowed: &List<String>) -> Bool
fn hap_ahap_parameter_known(id: &String) -> Bool
fn hap_ahap_parameter_range_ok(id: &String, value: Float) -> Bool
fn hap_ahap_event_type_known(kind: &String) -> Bool
fn hap_ahap_event_error(event: &Json) -> String
fn hap_ahap_curve_error(curve: &Json) -> String
fn hap_ahap_error(text: &String) -> String
fn hap_ahap_valid(text: &String) -> Bool
fn hap_ahap_event_count(text: &String) -> Int
fn hap_ahap_parameter_value(event: &Json, id: &String, fallback: Float) -> Float
fn hap_ahap_to_pattern(text: &String) -> HapPattern
fn hap_ahap_representable(text: &String) -> Bool
fn hap_ahap_curve_value_at(curve: &Json, at_seconds: Float, fallback: Float) -> Float
fn hap_ahap_to_pattern_sampled(text: &String, step_ms: Int) -> HapPattern
```
