# `std/sensors.yev`

YEV sensors engine (written in YEV): the platform-independent
model of phone sensors -- a capability registry, subscriptions
with honest sampling periods, reading validation, filters
(low-pass, moving average, calibration), step counting with
reboot detection, orientation from the accelerometer, shake and
free-fall detection, and light/pressure/proximity/heart-rate
interpretation.

Honest scope: no sensor hardware is read here. The platform
adapter enumerates the real sensors into SensInfo records
(present or not, range, resolution, fastest period, power),
asks the OS for body-sensor permission where required, and
feeds real readings in; this engine validates them against the
declared hardware limits and does the signal processing. A
sensor the device does not have is UNAVAILABLE, a reading past
the hardware range is invalid, and a requested period faster
than the hardware supports is clamped UP to the real period and
reported as such -- never silently pretended.

Units follow the platform convention: acceleration m/s^2,
angular velocity rad/s, magnetic field uT, pressure hPa, light
lux, proximity cm, heart rate bpm, step counter cumulative
steps since boot. Timestamps are logical milliseconds.

## Adapter status

Adapter status (closure36-c): DECISION/PROCESSING LAYER in
std, with one real wired path: the Tasks app bridge
(android/yev_android_bridge.c) reads the NDK ASensorManager
and feeds events into that app's yev_android_sensor_* entry
points. That contract is app-specific, not a generic std
API; the Java startSensor in YevHardwareSessions.java is
compile-verified but uncalled. Device proof is pending.

## Status

**(2) complete except deferred device/platform proof** — component `sensors`; audit basis: closure16-d (2) list #11. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/sensors.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/sensors.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/sensors.yev (see docs/std/sensors.md).
// Build and run: yevc run examples/std/sensors.yev
// Expected stdout:
// outcome=ok
// type=accelerometer
// permission=false
import "../../std/sensors.yev";

fn main() -> Int {
    println("outcome=" + sens_outcome_name(SENS_OK));
    println("type=" + sens_type_name(SENS_TYPE_ACCELEROMETER));
    println("permission=" + to_string(sens_requires_permission(SENS_TYPE_ACCELEROMETER)));
    return 0;
}
```

Output:

```output
outcome=ok
type=accelerometer
permission=false
```

## Types

- `struct SensInfo`
- `struct SensRegistry`
- `struct SensSubscription`
- `struct SensSubResult`
- `struct SensReading`
- `struct SensLowPass`
- `struct SensMovingAverage`
- `struct SensCalibration`
- `struct SensStepCounter`
- `struct SensShakeDetector`
- `struct SensVec`
- `struct SensRotationMatrix`
- `struct SensOrientation`
- `struct SensQuat`
- `struct SensGyroBias`
- `struct SensFusion`
- `struct SensMagCalibration`
- `struct SensAccelCalibration`
- `struct SensAccuracyTracker`
- `struct SensBatchPlan`
- `struct SensTimingStats`
- `struct SensDecimator`
- `struct SensStepDetector`
- `struct SensSignificantMotion`
- `struct SensActivity`
- `struct SensHighPass`
- `struct SensKalman`
- `struct SensBiquad`
- `struct SensGravitySeparator`
- `struct SensMedianWindow`
- `struct SensProximityState`
- `struct SensStats`
- `struct SensManager`

## Constants

`SENS_OK`, `SENS_DENIED`, `SENS_UNAVAILABLE`, `SENS_INVALID`, `SENS_NOT_READY`, `SENS_TYPE_ACCELEROMETER`, `SENS_TYPE_GYROSCOPE`, `SENS_TYPE_MAGNETOMETER`, `SENS_TYPE_BAROMETER`, `SENS_TYPE_LIGHT`, `SENS_TYPE_PROXIMITY`, `SENS_TYPE_STEP_COUNTER`, `SENS_TYPE_HEART_RATE`, `SENS_TYPE_GRAVITY`, `SENS_TYPE_LINEAR_ACCEL`, `SENS_TYPE_ROTATION`, `SENS_TYPE_HUMIDITY`, `SENS_TYPE_TEMPERATURE`, `SENS_TYPE_STEP_DETECTOR`, `SENS_TYPE_SIGNIFICANT_MOTION`, `SENS_TYPE_GAME_ROTATION`, `SENS_TYPE_GEOMAGNETIC_ROTATION`, `SENS_TYPE_GYRO_UNCALIBRATED`, `SENS_TYPE_MAG_UNCALIBRATED`, `SENS_TYPE_ACCEL_UNCALIBRATED`, `SENS_TYPE_STATIONARY_DETECT`, `SENS_TYPE_MOTION_DETECT`, `SENS_TYPE_TILT_DETECTOR`, `SENS_PERIOD_NORMAL_MS`, `SENS_PERIOD_UI_MS`, `SENS_PERIOD_GAME_MS`, `SENS_ACCURACY_UNRELIABLE`, `SENS_ACCURACY_LOW`, `SENS_ACCURACY_MEDIUM`, `SENS_ACCURACY_HIGH`, `SENS_LIGHT_DARK`, `SENS_LIGHT_DIM`, `SENS_LIGHT_INDOOR`, `SENS_LIGHT_BRIGHT`, `SENS_LIGHT_SUNLIGHT`, `SENS_GRAVITY_MPS2`, `SENS_PI`, `SENS_CATEGORY_MOTION`, `SENS_CATEGORY_ENVIRONMENT`, `SENS_CATEGORY_POSITION`, `SENS_CATEGORY_BODY`, `SENS_PERM_GRANTED`, `SENS_PERM_DENIED`, `SENS_PERM_DENIED_PERMANENT`, `SENS_PERM_LIMITED`, `SENS_PERM_UNAVAILABLE`, `SENS_PERM_NEEDS_SETTINGS`, `SENS_PERM_CANCELLED`, `SENS_ACTIVITY_UNKNOWN`, `SENS_ACTIVITY_STILL`, `SENS_ACTIVITY_WALKING`, `SENS_ACTIVITY_RUNNING`, `SENS_ACTIVITY_CYCLING`, `SENS_ACTIVITY_VEHICLE`, `SENS_ORIENT_PORTRAIT`, `SENS_ORIENT_PORTRAIT_REVERSE`, `SENS_ORIENT_LANDSCAPE_LEFT`, `SENS_ORIENT_LANDSCAPE_RIGHT`, `SENS_ORIENT_FACE_UP`, `SENS_ORIENT_FACE_DOWN`, `SENS_PRESSURE_FALLING`, `SENS_PRESSURE_STEADY`, `SENS_PRESSURE_RISING`, `SENS17_DELAY_FASTEST`, `SENS17_DELAY_GAME`, `SENS17_DELAY_UI`, `SENS17_DELAY_NORMAL`, `SENS18_REPORTING_CONTINUOUS`, `SENS18_REPORTING_ON_CHANGE`, `SENS18_REPORTING_ONE_SHOT`, `SENS18_REPORTING_SPECIAL_TRIGGER`

## Functions

190 top-level functions. Methods on the types above are documented by their declarations in `std/sensors.yev` and by `yevc doc std/sensors.yev`.

```text
fn sens_copy(s: &String) -> String
fn sens_is_blank(s: &String) -> Bool
fn sens_outcome_name(outcome: Int) -> String
fn sens_type_name(kind: Int) -> String
fn sens_requires_permission(kind: Int) -> Bool
fn sens_is_scalar(kind: Int) -> Bool
fn sens_is_nan(x: Float) -> Bool
fn sens_is_inf(x: Float) -> Bool
fn sens_abs(x: Float) -> Float
fn sens_sqrt(x: Float) -> Float
fn sens_atan(x: Float) -> Float
fn sens_atan2(y: Float, x: Float) -> Float
fn sens_ln(x: Float) -> Float
fn sens_exp(x: Float) -> Float
fn sens_pow(base: Float, exponent: Float) -> Float
fn sens_rad_to_deg(rad: Float) -> Float
fn sens_info_new(kind: Int, name: &String, present: Bool, max_range: Float, resolution: Float, min_period_ms: Int, power_ma_milli: Int) -> SensInfo
fn sens_info_is_valid(info: &SensInfo) -> Bool
fn sens_registry_new() -> SensRegistry
fn sens_find(reg: &SensRegistry, kind: Int) -> Int
fn sens_register(reg: &mut SensRegistry, info: SensInfo) -> Int
fn sens_is_available(reg: &SensRegistry, kind: Int) -> Bool
fn sens_available_count(reg: &SensRegistry) -> Int
fn sens_available_types(reg: &SensRegistry) -> List<Int>
fn sens_empty_subscription(kind: Int) -> SensSubscription
fn sens_subscribe(reg: &SensRegistry, kind: Int, period_ms: Int, permission_granted: Bool) -> SensSubResult
fn sens_unsubscribe(sub: &mut SensSubscription) -> Int
fn sens_rate_milli_hz(sub: &SensSubscription) -> Int
fn sens_power_estimate_ma_milli(info: &SensInfo, period_ms: Int) -> Int
fn sens_reading_new(kind: Int, x: Float, y: Float, z: Float, time_ms: Int, accuracy: Int) -> SensReading
fn sens_reading_is_valid(reg: &SensRegistry, r: &SensReading) -> Bool
fn sens_subscription_feed(reg: &SensRegistry, sub: &mut SensSubscription, r: &SensReading) -> Int
fn sens_magnitude(r: &SensReading) -> Float
fn sens_lowpass_new(alpha_milli: Int) -> SensLowPass
fn sens_lowpass_apply(f: &mut SensLowPass, r: &SensReading) -> SensReading
fn sens_lowpass_reset(f: &mut SensLowPass) -> Unit
fn sens_moving_average_new(window: Int) -> SensMovingAverage
fn sens_trim_front(values: &mut List<Float>, window: Int) -> Unit
fn sens_average(values: &List<Float>) -> Float
fn sens_moving_average_apply(f: &mut SensMovingAverage, r: &SensReading) -> SensReading
fn sens_calibration_new(offset_x: Float, offset_y: Float, offset_z: Float, scale_milli: Int) -> SensCalibration
fn sens_calibrate_apply(cal: &SensCalibration, r: &SensReading) -> SensReading
fn sens_step_counter_new() -> SensStepCounter
fn sens_step_update(sc: &mut SensStepCounter, raw: Int) -> Int
fn sens_pitch_deg(r: &SensReading) -> Float
fn sens_roll_deg(r: &SensReading) -> Float
fn sens_tilt_from_upright_deg(r: &SensReading) -> Float
fn sens_is_free_fall(r: &SensReading, threshold_mps2: Float) -> Bool
fn sens_is_at_rest(r: &SensReading, tolerance_mps2: Float) -> Bool
fn sens_shake_detector_new(threshold_mps2: Float, window_ms: Int, hits_needed: Int) -> SensShakeDetector
fn sens_shake_update(d: &mut SensShakeDetector, r: &SensReading) -> Bool
fn sens_light_class(lux: Float) -> Int
fn sens_light_class_name(level: Int) -> String
fn sens_altitude_from_pressure_hpa(pressure_hpa: Float, sea_level_hpa: Float) -> Float
fn sens_is_near(r: &SensReading, max_range_cm: Float) -> Bool
fn sens_heart_rate_plausible(bpm: Float) -> Bool
fn sens_median3(a: Float, b: Float, c: Float) -> Float
fn sens_complementary_pitch(prev_deg: Float, gyro_dps: Float, accel_pitch_deg: Float, dt_ms: Int, alpha_milli: Int) -> Float
fn sens_is_outlier(samples: &List<Float>, x: Float, k_milli: Int) -> Bool
fn sens_median_of(values: &List<Float>) -> Float
fn sens_alpha_for_tau(dt_ms: Int, tau_ms: Int) -> Int
fn sens_sin(x: Float) -> Float
fn sens_cos(x: Float) -> Float
fn sens_deg_to_rad(deg: Float) -> Float
fn sens_asin(x: Float) -> Float
fn sens_acos(x: Float) -> Float
fn sens_clamp_float(value: Float, low: Float, high: Float) -> Float
fn sens_normalize_deg(deg: Float) -> Float
fn sens_angle_diff_deg(a: Float, b: Float) -> Float
fn sens_vec(x: Float, y: Float, z: Float) -> SensVec
fn sens_vec_of(r: &SensReading) -> SensVec
fn sens_vec_dot(a: &SensVec, b: &SensVec) -> Float
fn sens_vec_cross(a: &SensVec, b: &SensVec) -> SensVec
fn sens_vec_norm(a: &SensVec) -> Float
fn sens_vec_normalize(a: &SensVec) -> SensVec
fn sens_vec_angle_deg(a: &SensVec, b: &SensVec) -> Float
fn sens_vec_is_valid(a: &SensVec) -> Bool
fn sens_heading_deg(accel: &SensReading, mag: &SensReading) -> Float
fn sens_true_heading_deg(magnetic_deg: Float, declination_deg: Float) -> Float
fn sens_magnetic_inclination_deg(accel: &SensReading, mag: &SensReading) -> Float
fn sens_cardinal_name(heading_deg: Float) -> String
fn sens_heading_mean_deg(headings: &List<Float>) -> Float
fn sens_rotation_matrix(accel: &SensReading, mag: &SensReading) -> SensRotationMatrix
fn sens_orientation_from_matrix( matrix: &SensRotationMatrix) -> SensOrientation
fn sens_orientation(accel: &SensReading, mag: &SensReading) -> SensOrientation
fn sens_remap_azimuth_deg(azimuth_deg: Float, display_rotation_deg: Int) -> Float
fn sens_quat_identity() -> SensQuat
fn sens_quat_norm(q: &SensQuat) -> Float
fn sens_quat_normalize(q: &SensQuat) -> SensQuat
fn sens_quat_is_valid(q: &SensQuat) -> Bool
fn sens_quat_multiply(a: &SensQuat, b: &SensQuat) -> SensQuat
fn sens_quat_conjugate(q: &SensQuat) -> SensQuat
fn sens_quat_from_axis_angle(axis: &SensVec, angle_deg: Float) -> SensQuat
fn sens_quat_from_rotation_vector(r: &SensReading) -> SensQuat
fn sens_quat_rotate(q: &SensQuat, v: &SensVec) -> SensVec
fn sens_quat_slerp(a: &SensQuat, b: &SensQuat, t_milli: Int) -> SensQuat
fn sens_quat_angle_between_deg(a: &SensQuat, b: &SensQuat) -> Float
fn sens_quat_to_orientation(q: &SensQuat) -> SensOrientation
fn sens_gyro_integrate(q: &SensQuat, gyro: &SensReading, dt_ms: Int) -> SensQuat
fn sens_gyro_bias_new() -> SensGyroBias
fn sens_gyro_bias_add(bias: &mut SensGyroBias, gyro: &SensReading, accel: &SensReading) -> Int
fn sens_gyro_bias_value(bias: &SensGyroBias) -> SensVec
fn sens_apply_bias(r: &SensReading, bias: &SensVec) -> SensReading
fn sens_fusion_new(kp_milli: Int, ki_milli: Int) -> SensFusion
fn sens_fusion_update(f: &mut SensFusion, gyro: &SensReading, accel: &SensReading, dt_ms: Int) -> Int
fn sens_fusion_orientation(f: &SensFusion) -> SensOrientation
fn sens_drift_deg_per_minute(angle_change_deg: Float, elapsed_ms: Int) -> Float
fn sens_mag_calibrate(min_v: &SensVec, max_v: &SensVec) -> SensMagCalibration
fn sens_mag_calibrate_apply(cal: &SensMagCalibration, r: &SensReading) -> SensReading
fn sens_field_strength_plausible(mag: &SensReading) -> Bool
fn sens_accel_calibrate(plus_x: Float, minus_x: Float, plus_y: Float, minus_y: Float, plus_z: Float, minus_z: Float) -> SensAccelCalibration
fn sens_calibration_is_valid(cal: &SensCalibration) -> Bool
fn sens_accuracy_tracker_new() -> SensAccuracyTracker
fn sens_accuracy_update(t: &mut SensAccuracyTracker, accuracy: Int, time_ms: Int) -> Bool
fn sens_needs_recalibration(kind: Int, accuracy: Int) -> Bool
fn sens_category(kind: Int) -> Int
fn sens_category_name(category: Int) -> String
fn sens_permission_decision(kind: Int, permission_state: Int) -> Int
fn sens_batch_plan_new(period_ms: Int, max_latency_ms: Int, fifo_size: Int, wake_up: Bool) -> SensBatchPlan
fn sens_batch_capacity(plan: &SensBatchPlan) -> Int
fn sens_batch_should_flush(plan: &SensBatchPlan, buffered: Int, oldest_age_ms: Int) -> Bool
fn sens_batch_wakeups_per_hour(plan: &SensBatchPlan) -> Int
fn sens_background_decision(kind: Int, wake_up: Bool, app_in_background: Bool) -> Int
fn sens_period_for_rate_milli_hz(rate_milli_hz: Int, min_period_ms: Int) -> Int
fn sens_timing_stats(timestamps: &List<Int>, requested_period_ms: Int) -> SensTimingStats
fn sens_decimator_new(keep_every: Int) -> SensDecimator
fn sens_decimator_accept(d: &mut SensDecimator) -> Bool
fn sens_interpolate(a: &SensReading, b: &SensReading, time_ms: Int) -> SensReading
fn sens_timestamp_is_monotonic(last_ms: Int, next_ms: Int) -> Bool
fn sens_step_detector_new(threshold_mps2: Float, refractory_ms: Int) -> SensStepDetector
fn sens_step_detector_update(d: &mut SensStepDetector, r: &SensReading) -> Bool
fn sens_significant_motion_new( threshold_mps2: Float) -> SensSignificantMotion
fn sens_significant_motion_update( s: &mut SensSignificantMotion, r: &SensReading) -> Bool
fn sens_significant_motion_rearm( s: &mut SensSignificantMotion) -> Unit
fn sens_activity_name(kind: Int) -> String
fn sens_classify_activity(accel_stddev_mps2: Float, cadence_spm: Int, speed_milli_mps: Int) -> SensActivity
fn sens_cadence_spm(step_times: &List<Int>, window_ms: Int) -> Int
fn sens_stride_length_mm(height_mm: Int, running: Bool) -> Int
fn sens_distance_from_steps_mm(steps: Int, stride_mm: Int) -> Int
fn sens_floors_from_altitude_change(change_m: Float) -> Int
fn sens_orientation_class_name(orientation: Int) -> String
fn sens_device_orientation(accel: &SensReading) -> Int
fn sens_screen_rotation_decision(current_deg: Int, orientation: Int, held_ms: Int) -> Int
fn sens_highpass_new(alpha_milli: Int) -> SensHighPass
fn sens_highpass_apply(f: &mut SensHighPass, r: &SensReading) -> SensReading
fn sens_kalman_new(process_noise_milli: Int, measurement_noise_milli: Int) -> SensKalman
fn sens_kalman_update(k: &mut SensKalman, measurement: Float) -> Float
fn sens_biquad_lowpass_new(sample_rate_hz: Float, cutoff_hz: Float) -> SensBiquad
fn sens_biquad_apply(f: &mut SensBiquad, value: Float) -> Float
fn sens_gravity_separator_new( alpha_milli: Int) -> SensGravitySeparator
fn sens_gravity_estimate(s: &mut SensGravitySeparator, r: &SensReading) -> SensReading
fn sens_linear_acceleration(s: &mut SensGravitySeparator, r: &SensReading) -> SensReading
fn sens_median_window_new(window: Int) -> SensMedianWindow
fn sens_median_window_apply(f: &mut SensMedianWindow, value: Float) -> Float
fn sens_dew_point_c(temperature_c: Float, humidity_percent: Float) -> Float
fn sens_absolute_humidity_g_m3(temperature_c: Float, humidity_percent: Float) -> Float
fn sens_pressure_trend_hpa_per_hour( first_hpa: Float, last_hpa: Float, elapsed_ms: Int) -> Float
fn sens_pressure_trend_class( slope_hpa_per_hour: Float) -> Int
fn sens_brightness_for_lux_milli(lux: Float) -> Int
fn sens_proximity_new() -> SensProximityState
fn sens_proximity_update(s: &mut SensProximityState, distance_cm: Float, near_cm: Float, far_cm: Float) -> Bool
fn sens_heart_rate_zone(bpm: Float, max_bpm: Float) -> Int
fn sens_max_heart_rate_estimate(age_years: Int) -> Int
fn sens_hrv_rmssd_ms(rr_ms: &List<Float>) -> Float
fn sens_hrv_sdnn_ms(rr_ms: &List<Float>) -> Float
fn sens_stats_new() -> SensStats
fn sens_stats_add(s: &mut SensStats, value: Float) -> Unit
fn sens_stats_variance(s: &SensStats) -> Float
fn sens_stats_stddev(s: &SensStats) -> Float
fn sens_manager_new() -> SensManager
fn sens_manager_add(m: &mut SensManager, sub: SensSubscription) -> Int
fn sens_manager_active_count(m: &SensManager) -> Int
fn sens_manager_pause_background(m: &mut SensManager) -> Int
fn sens_manager_total_power_ma_milli( m: &SensManager, reg: &SensRegistry) -> Int
fn sens_fft_magnitudes(samples: &List<Float>, hann_window: Bool) -> List<Float>
fn sens_dominant_frequency_millihz(samples: &List<Float>, sample_rate_hz: Int) -> Int
fn sens16_android_type_id(sens_type: Int) -> Int
fn sens16_complementary_deg(prev_deg: Float, gyro_dps: Float, dt_ms: Int, accel_deg: Float, alpha_milli: Int) -> Float
fn sens17_android_delay_us(preset: Int) -> Int
fn sens17_effective_period_us(requested_us: Int, min_delay_us: Int, max_delay_us: Int) -> Int
fn sens17_fifo_samples_needed(period_us: Int, latency_us: Int) -> Int
fn sens17_batching_decision(period_us: Int, latency_us: Int, fifo_capacity: Int) -> Int
fn sens17_effective_latency_us(period_us: Int, latency_us: Int, fifo_capacity: Int) -> Int
fn sens18_registration_valid(mode: Int, latency_us: Int, fifo_capacity: Int, wake_up: Bool, background: Bool) -> Bool
fn sens18_flush_decision(pending: Int, fifo_capacity: Int, elapsed_us: Int, latency_us: Int) -> Int
fn sens18_wake_up_required(mode: Int, latency_us: Int, background: Bool) -> Bool
fn sens19_step_delta(previous: Int, current: Int) -> List<Int>
fn sens19_event_decision(timestamp_ms: Int, now_ms: Int, max_age_ms: Int, accuracy: Int, min_accuracy: Int) -> Int
fn sens20_quat_delta_rotation_vector( a: &SensQuat, b: &SensQuat) -> SensVec
fn sens20_quat_from_delta_rotation_vector( v: &SensVec) -> SensQuat
```
