# `std/observability.yev`

YEV observability engine (written in YEV): structured logging
with levels and a bounded ring buffer, counters / gauges /
histograms with Prometheus text export, tracing spans with a
rendered tree, health checks, and a crash-report composer.

Time is explicit where it matters: *_at functions take a
millisecond timestamp so tests and replays are deterministic;
the plain variants stamp with time_ms(). Nothing here opens a
socket or writes a file -- exporters return strings the caller
can print, store, or ship. Metric values are Int (counts,
milliseconds, bytes); averages come back per-mille to stay
exact.

Wave 6 (declared criteria in docs/WAVE6_ENGINES.md): labelled
metric series with HELP text and name validation, Prometheus
histogram_quantile interpolation, exact summaries, counter
rate with reset correction, rolling-window stats and EWMA;
structured log fields with context, per-tag levels, redaction,
logfmt/JSON-lines export and ISO-8601 timestamps; W3C

Closure pass (yev.log, spec 20.15 + Mobile 11.2): redaction is
automatic, not opt-in only. Sensitive-named fields/attributes/
label values are stored as "***" and free text (messages, span
names/status, health details, crash errors, HELP text) passes
through obs_redact_text before storage, so a secret does not sit
in the ring buffer or any export. obs_tracer_new seeds from the
OS CSPRNG (the seeded form stays for deterministic tests), and
metric arithmetic saturates instead of overflowing.
traceparent propagation, span kinds/events/status, baggage and
OTLP/JSON export; health-check staleness with liveness vs
readiness; threshold alerts with hysteresis and for-duration.

## Status

**(2) complete except deferred device/platform proof** — component `observability`; audit basis: closure16-d (2) list #28. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/observability.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/observability.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/observability.yev (see docs/std/observability.md).
// Build and run: yevc run examples/std/observability.yev
// Expected stdout:
// level=INFO
// parsed=3
// escaped=a\"b
import "../../std/observability.yev";

fn main() -> Int {
    println("level=" + obs_level_name(2));
    println("parsed=" + to_string(obs_parse_level(&"warn")));
    println("escaped=" + obs_json_escape(&"a\"b"));
    return 0;
}
```

Output:

```output
level=INFO
parsed=3
escaped=a\"b
```

## Types

- `struct ObsLogEntry`
- `struct ObsLogger`
- `struct ObsMetrics`
- `struct ObsSpan`
- `struct ObsTracer`
- `struct ObsHealth`
- `struct ObsTraceParent`
- `struct ObsBaggage`
- `struct ObsRate`
- `struct ObsWindow`
- `struct ObsEwma`
- `struct ObsAlert`
- `struct ObsCrashGroups`
- `struct ObsBreadcrumbs`
- `struct ObsSendPolicy`
- `struct ObsFloatMetrics`
- `struct ObsTypedAttrs`
- `struct ObsRotation`

## Constants

`OBS_TRACE`, `OBS_DEBUG`, `OBS_INFO`, `OBS_WARN`, `OBS_ERROR`, `OBS_FATAL`, `OBS_METRIC_COUNTER`, `OBS_METRIC_GAUGE`, `OBS_METRIC_HISTOGRAM`, `OBS_METRIC_SUMMARY`, `OBS_SPAN_KIND_INTERNAL`, `OBS_SPAN_KIND_SERVER`, `OBS_SPAN_KIND_CLIENT`, `OBS_SPAN_KIND_PRODUCER`, `OBS_SPAN_KIND_CONSUMER`, `OBS_HEALTH_LIVENESS`, `OBS_HEALTH_READINESS`, `OBS_ALERT_INACTIVE`, `OBS_ALERT_PENDING`, `OBS_ALERT_FIRING`, `OBS_SPAN_OK`, `OBS_SPAN_ERROR`, `OBS_SPAN_UNSET`, `OBS_SEND_ALLOW`, `OBS_SEND_NO_CONSENT`, `OBS_SEND_NOT_DECLARED`, `OBS_SEND_RATE_LIMITED`, `OBS_SEND_BACKOFF`, `OBS_FRAME_OK`, `OBS_FRAME_LATE`, `OBS_FRAME_JANK`, `OBS_FRAME_FROZEN`, `OBS_NATIVE_NEGATIVE`, `OBS_NATIVE_ZERO`

## Functions

231 top-level functions. Methods on the types above are documented by their declarations in `std/observability.yev` and by `yevc doc std/observability.yev`.

```text
fn obs_slice_boundary(data: &String, at: Int) -> Bool
fn obs_byte_slice(data: &String, start: Int, end: Int) -> String
fn obs_level_name(level: Int) -> String
fn obs_level_name_lower(level: Int) -> String
fn obs_parse_level(name: &String) -> Int
fn obs_sat_add(a: Int, b: Int) -> Int
fn obs_sat_mul1000(a: Int) -> Int
fn obs_sat_mul_frac(diff: Int, frac: Int) -> Int
fn obs_int_to_string(n: Int) -> String
fn obs_join_pieces(parts: List<String>) -> String
fn obs_json_escape(s: &String) -> String
fn obs_lower_byte(b: Int) -> Int
fn obs_is_alpha(b: Int) -> Bool
fn obs_is_digit(b: Int) -> Bool
fn obs_is_word_byte(b: Int) -> Bool
fn obs_lower(s: &String) -> String
fn obs_segment_sensitive(seg: &String) -> Bool
fn obs_key_sensitive(key: &String) -> Bool
fn obs_redact_value(key: &String, value: &String) -> String
fn obs_starts_ci(s: &String, at: Int, word: &String) -> Bool
fn obs_find_ci(s: &String, from: Int, needle: &String) -> Int
fn obs_is_space(b: Int) -> Bool
fn obs_bare_value_end(s: &String, at: Int) -> Int
fn obs_quoted_value_end(s: &String, at: Int) -> Int
fn obs_luhn_ok(digits: &String) -> Bool
fn obs_redact_text_mode(s: &String, strict: Bool) -> String
fn obs_redact_text(s: &String) -> String
fn obs_redact_text_strict(s: &String) -> String
fn obs_logger_new(min_level: Int, capacity: Int) -> ObsLogger
fn obs_logger_set_level(logger: &mut ObsLogger, min_level: Int) -> Unit
fn obs_logger_effective_level(logger: &ObsLogger, tag: &String) -> Int
fn obs_logger_set_tag_level(logger: &mut ObsLogger, tag: &String, level: Int) -> Unit
fn obs_logger_clear_tag_level(logger: &mut ObsLogger, tag: &String) -> Bool
fn obs_logger_set_context(logger: &mut ObsLogger, names: &List<String>, values: &List<String>) -> Unit
fn obs_logger_add_context(logger: &mut ObsLogger, key: &String, value: &String) -> Unit
fn obs_logger_redact(logger: &mut ObsLogger, key: &String) -> Unit
fn obs_is_redacted(logger: &ObsLogger, key: &String) -> Bool
fn obs_merge_fields(logger: &ObsLogger, names: &List<String>, values: &List<String>, out_names: &mut List<String>, out_values: &mut List<String>) -> Unit
fn obs_field_put(logger: &ObsLogger, key: &String, value: &String, out_names: &mut List<String>, out_values: &mut List<String>) -> Unit
fn obs_log_fields_at(logger: &mut ObsLogger, ts_ms: Int, level: Int, tag: &String, message: &String, field_names: &List<String>, field_values: &List<String>) -> Bool
fn obs_log_at(logger: &mut ObsLogger, ts_ms: Int, level: Int, tag: &String, message: &String) -> Bool
fn obs_log(logger: &mut ObsLogger, level: Int, tag: &String, message: &String) -> Bool
fn obs_log_trace(logger: &mut ObsLogger, tag: &String, message: &String) -> Bool
fn obs_log_debug(logger: &mut ObsLogger, tag: &String, message: &String) -> Bool
fn obs_log_info(logger: &mut ObsLogger, tag: &String, message: &String) -> Bool
fn obs_log_warn(logger: &mut ObsLogger, tag: &String, message: &String) -> Bool
fn obs_log_error(logger: &mut ObsLogger, tag: &String, message: &String) -> Bool
fn obs_log_count(logger: &ObsLogger) -> Int
fn obs_log_dropped(logger: &ObsLogger) -> Int
fn obs_log_filtered(logger: &ObsLogger) -> Int
fn obs_log_count_level(logger: &ObsLogger, level: Int) -> Int
fn obs_log_line(logger: &ObsLogger, index: Int) -> String
fn obs_log_json(logger: &ObsLogger, index: Int) -> String
fn obs_log_dump(logger: &ObsLogger) -> String
fn obs_log_clear(logger: &mut ObsLogger) -> Unit
fn obs_metrics_new() -> ObsMetrics
fn obs_metric_name_valid(name: &String) -> Bool
fn obs_label_name_valid(name: &String) -> Bool
fn obs_str_cmp(a: &String, b: &String) -> Int
fn obs_sort_labels(names: &List<String>, values: &List<String>, out_names: &mut List<String>, out_values: &mut List<String>) -> Bool
fn obs_labels_equal(a_names: &List<String>, a_values: &List<String>, b_names: &List<String>, b_values: &List<String>) -> Bool
fn obs_metric_index(m: &ObsMetrics, name: &String) -> Int
fn obs_metric_index_labels(m: &ObsMetrics, name: &String, label_names: &List<String>, label_values: &List<String>) -> Int
fn obs_metric_ensure_labels(m: &mut ObsMetrics, name: &String, kind: Int, label_names: &List<String>, label_values: &List<String>) -> Int
fn obs_metric_ensure(m: &mut ObsMetrics, name: &String, kind: Int) -> Int
fn obs_counter_add_labels(m: &mut ObsMetrics, name: &String, delta: Int, label_names: &List<String>, label_values: &List<String>) -> Int
fn obs_counter_add(m: &mut ObsMetrics, name: &String, delta: Int) -> Int
fn obs_counter_inc(m: &mut ObsMetrics, name: &String) -> Int
fn obs_gauge_set_labels(m: &mut ObsMetrics, name: &String, value: Int, label_names: &List<String>, label_values: &List<String>) -> Int
fn obs_gauge_set(m: &mut ObsMetrics, name: &String, value: Int) -> Int
fn obs_gauge_add_labels(m: &mut ObsMetrics, name: &String, delta: Int, label_names: &List<String>, label_values: &List<String>) -> Int
fn obs_gauge_add(m: &mut ObsMetrics, name: &String, delta: Int) -> Int
fn obs_histogram_new_labels(m: &mut ObsMetrics, name: &String, bounds: &List<Int>, label_names: &List<String>, label_values: &List<String>) -> Bool
fn obs_histogram_new(m: &mut ObsMetrics, name: &String, bounds: &List<Int>) -> Unit
fn obs_histogram_observe_labels(m: &mut ObsMetrics, name: &String, value: Int, label_names: &List<String>, label_values: &List<String>) -> Bool
fn obs_histogram_observe(m: &mut ObsMetrics, name: &String, value: Int) -> Unit
fn obs_summary_new_labels(m: &mut ObsMetrics, name: &String, quantiles_milli: &List<Int>, label_names: &List<String>, label_values: &List<String>) -> Bool
fn obs_summary_new(m: &mut ObsMetrics, name: &String, quantiles_milli: &List<Int>) -> Bool
fn obs_summary_observe_labels(m: &mut ObsMetrics, name: &String, value: Int, label_names: &List<String>, label_values: &List<String>) -> Bool
fn obs_summary_observe(m: &mut ObsMetrics, name: &String, value: Int) -> Bool
fn obs_sorted_copy(xs: &List<Int>) -> List<Int>
fn obs_summary_quantile_milli(m: &ObsMetrics, name: &String, p_milli: Int) -> Int
fn obs_histogram_quantile_milli(m: &ObsMetrics, name: &String, p_milli: Int) -> Int
fn obs_metric_value(m: &ObsMetrics, name: &String) -> Int
fn obs_metric_value_labels(m: &ObsMetrics, name: &String, label_names: &List<String>, label_values: &List<String>) -> Int
fn obs_metric_kind(m: &ObsMetrics, name: &String) -> Int
fn obs_metric_series_count(m: &ObsMetrics) -> Int
fn obs_metric_help(m: &mut ObsMetrics, name: &String, help: &String) -> Bool
fn obs_histogram_count(m: &ObsMetrics, name: &String) -> Int
fn obs_histogram_sum(m: &ObsMetrics, name: &String) -> Int
fn obs_histogram_min(m: &ObsMetrics, name: &String) -> Int
fn obs_histogram_max(m: &ObsMetrics, name: &String) -> Int
fn obs_histogram_avg_milli(m: &ObsMetrics, name: &String) -> Int
fn obs_histogram_percentile(m: &ObsMetrics, name: &String, p_in: Int) -> Int
fn obs_metric_names(m: &ObsMetrics) -> List<String>
fn obs_prom_escape(s: &String) -> String
fn obs_labels_text(m: &ObsMetrics, at: Int, extra_name: &String, extra_value: &String) -> String
fn obs_format_milli_decimal(milli: Int) -> String
fn obs_metric_kind_name(kind: Int) -> String
fn obs_metrics_prometheus(m: &ObsMetrics) -> String
fn obs_prom_series(m: &ObsMetrics, at: Int, pieces: &mut List<String>) -> Unit
fn obs_summary_quantile_at(m: &ObsMetrics, at: Int, p_milli: Int) -> Int
fn obs_rng_next(tracer: &mut ObsTracer) -> Int
fn obs_hex32(value: Int) -> String
fn obs_new_span_id(tracer: &mut ObsTracer) -> String
fn obs_new_trace_id(tracer: &mut ObsTracer) -> String
fn obs_tracer_new_seeded(seed: Int) -> ObsTracer
fn obs_tracer_new() -> ObsTracer
fn obs_tracer_trace_id(tracer: &ObsTracer) -> String
fn obs_span_start_at(tracer: &mut ObsTracer, name: &String, ts_ms: Int) -> Int
fn obs_span_start_remote_at(tracer: &mut ObsTracer, name: &String, ts_ms: Int, traceparent: &String) -> Int
fn obs_span_start(tracer: &mut ObsTracer, name: &String) -> Int
fn obs_span_set_attr(tracer: &mut ObsTracer, id: Int, key: &String, value: &String) -> Bool
fn obs_span_attr(tracer: &ObsTracer, id: Int, key: &String) -> Option<String>
fn obs_span_end_at(tracer: &mut ObsTracer, id: Int, ts_ms: Int, status: Int) -> Bool
fn obs_span_end(tracer: &mut ObsTracer, id: Int, status: Int) -> Bool
fn obs_span_duration(tracer: &ObsTracer, id: Int) -> Int
fn obs_span_count(tracer: &ObsTracer) -> Int
fn obs_open_span_count(tracer: &ObsTracer) -> Int
fn obs_current_span(tracer: &ObsTracer) -> Int
fn obs_trace_render(tracer: &ObsTracer) -> String
fn obs_render_span(tracer: &ObsTracer, id: Int, depth: Int, pieces: &mut List<String>) -> Unit
fn obs_health_new() -> ObsHealth
fn obs_health_set_at(health: &mut ObsHealth, name: &String, ok: Bool, detail: &String, kind: Int, ts_ms: Int, ttl_ms: Int) -> Unit
fn obs_health_set(health: &mut ObsHealth, name: &String, ok: Bool, detail: &String) -> Unit
fn obs_health_status(health: &ObsHealth) -> String
fn obs_health_render(health: &ObsHealth) -> String
fn obs_crash_report(logger: &ObsLogger, tracer: &ObsTracer, error_message: &String, ts_ms: Int) -> String
fn obs_error_rate_milli(errors: Int, total: Int) -> Int
fn obs_burn_rate_milli(errors: Int, total: Int, slo_milli: Int) -> Int
fn obs_should_sample(trace_id: &String, rate_milli: Int) -> Bool
fn obs_span_percentile_ms(tracer: &ObsTracer, name: &String, percent: Int) -> Int
fn obs_severity_number(level: Int) -> Int
fn obs_pad2(n: Int) -> String
fn obs_pad3(n: Int) -> String
fn obs_floor_div(a: Int, b: Int) -> Int
fn obs_format_ts_iso(ts_ms: Int) -> String
fn obs_logfmt_value(value: &String) -> String
fn obs_log_logfmt(logger: &ObsLogger, index: Int) -> String
fn obs_log_dump_json(logger: &ObsLogger) -> String
fn obs_log_count_tag(logger: &ObsLogger, tag: &String) -> Int
fn obs_contains(haystack: &String, needle: &String) -> Bool
fn obs_log_search(logger: &ObsLogger, needle: &String) -> Int
fn obs_log_field(logger: &ObsLogger, index: Int, key: &String) -> Option<String>
fn obs_is_hex(s: &String) -> Bool
fn obs_lower_hex(s: &String) -> String
fn obs_hex_value2(s: &String) -> Int
fn obs_traceparent_parse(header: &String) -> ObsTraceParent
fn obs_traceparent_format(trace_id: &String, span_id: &String, sampled: Bool) -> String
fn obs_span_traceparent(tracer: &ObsTracer, id: Int) -> String
fn obs_span_id_hex(tracer: &ObsTracer, id: Int) -> String
fn obs_span_set_kind(tracer: &mut ObsTracer, id: Int, kind: Int) -> Bool
fn obs_span_set_status(tracer: &mut ObsTracer, id: Int, status: Int, description: &String) -> Bool
fn obs_span_add_event_at(tracer: &mut ObsTracer, id: Int, name: &String, ts_ms: Int, attr_key: &String, attr_value: &String) -> Bool
fn obs_span_event_count(tracer: &ObsTracer, id: Int) -> Int
fn obs_sampler_decision(parent_sampled: Int, trace_id: &String, rate_milli: Int) -> Bool
fn obs_baggage_parse(header: &String) -> ObsBaggage
fn obs_percent_decode(s: &String) -> String
fn obs_percent_encode_baggage(s: &String) -> String
fn obs_baggage_format(names: &List<String>, values: &List<String>) -> String
fn obs_trace_otlp_json(tracer: &ObsTracer, service_name: &String) -> String
fn obs_rate_new() -> ObsRate
fn obs_rate_push(rate: &mut ObsRate, ts_ms: Int, value: Int) -> Bool
fn obs_rate_increase(rate: &ObsRate, now_ms: Int, window_ms: Int) -> Int
fn obs_rate_per_sec_milli(rate: &ObsRate, now_ms: Int, window_ms: Int) -> Int
fn obs_window_new() -> ObsWindow
fn obs_window_push(window: &mut ObsWindow, ts_ms: Int, value: Int) -> Unit
fn obs_window_prune(window: &mut ObsWindow, now_ms: Int, window_ms: Int) -> Int
fn obs_window_count(window: &ObsWindow) -> Int
fn obs_window_mean_milli(window: &ObsWindow) -> Int
fn obs_window_min(window: &ObsWindow) -> Int
fn obs_window_max(window: &ObsWindow) -> Int
fn obs_isqrt(n: Int) -> Int
fn obs_window_stddev_milli(window: &ObsWindow) -> Int
fn obs_window_percentile(window: &ObsWindow, percent: Int) -> Int
fn obs_ewma_new(alpha_milli: Int) -> ObsEwma
fn obs_ewma_update(ewma: &mut ObsEwma, value: Int) -> Int
fn obs_ewma_value_milli(ewma: &ObsEwma) -> Int
fn obs_health_is_stale(health: &ObsHealth, index: Int, now_ms: Int) -> Bool
fn obs_health_status_kind(health: &ObsHealth, kind: Int, now_ms: Int) -> String
fn obs_health_status_at(health: &ObsHealth, now_ms: Int) -> String
fn obs_health_http_status(health: &ObsHealth, now_ms: Int) -> Int
fn obs_health_json(health: &ObsHealth, now_ms: Int) -> String
fn obs_alert_new(threshold: Int, hysteresis: Int, for_ms: Int) -> ObsAlert
fn obs_alert_evaluate(alert: &mut ObsAlert, ts_ms: Int, value: Int) -> Int
fn obs_alert_state_name(state: Int) -> String
fn obs_crash_normalise(text: &String) -> String
fn obs_crash_fingerprint(error: &String, frames: &List<String>) -> String
fn obs_pow2(n: Int) -> Int
fn obs_crash_groups_new() -> ObsCrashGroups
fn obs_crash_record(groups: &mut ObsCrashGroups, fingerprint: &String, ts_ms: Int) -> Int
fn obs_crash_group_count(groups: &ObsCrashGroups) -> Int
fn obs_breadcrumbs_new(capacity: Int) -> ObsBreadcrumbs
fn obs_breadcrumb_add(crumbs: &mut ObsBreadcrumbs, category: &String, message: &String) -> Unit
fn obs_breadcrumbs_render(crumbs: &ObsBreadcrumbs) -> String
fn obs_send_policy_new(consent: Bool, declared: Bool, max_per_hour: Int) -> ObsSendPolicy
fn obs_send_decision(policy: &ObsSendPolicy, now_ms: Int) -> Int
fn obs_send_record(policy: &mut ObsSendPolicy, success: Bool, now_ms: Int) -> Unit
fn obs_anonymous_session(seed: &String, day_bucket: Int) -> String
fn obs_retention_keep(report_ms: Int, now_ms: Int, max_age_ms: Int, rank_newest: Int, min_keep: Int) -> Bool
fn obs_frame_class(frame_us: Int, budget_us: Int) -> Int
fn obs_jank_rate_milli(frames_us: &List<Int>, budget_us: Int) -> Int
fn obs_float_metrics_new() -> ObsFloatMetrics
fn obs_float_finite(x: Float) -> Bool
fn obs_float_index(m: &ObsFloatMetrics, name: &String) -> Int
fn obs_float_ensure(m: &mut ObsFloatMetrics, name: &String, kind: Int) -> Int
fn obs_float_counter_add(m: &mut ObsFloatMetrics, name: &String, delta: Float) -> Bool
fn obs_float_gauge_set(m: &mut ObsFloatMetrics, name: &String, value: Float) -> Bool
fn obs_float_value(m: &ObsFloatMetrics, name: &String) -> Float
fn obs_float_exemplar(m: &mut ObsFloatMetrics, name: &String, trace_id: &String, value: Float, ts_ms: Int) -> Bool
fn obs_format_float(x: Float) -> String
fn obs_float_prometheus(m: &ObsFloatMetrics) -> String
fn obs_native_bucket(schema: Int, value: Float) -> Int
fn obs_typed_attrs_new() -> ObsTypedAttrs
fn obs_attr_put(attrs: &mut ObsTypedAttrs, name: &String, kind: Int, text: &String, int_value: Int, bool_value: Bool, double_value: Float) -> Unit
fn obs_attr_string(attrs: &mut ObsTypedAttrs, name: &String, value: &String) -> Unit
fn obs_attr_int(attrs: &mut ObsTypedAttrs, name: &String, value: Int) -> Unit
fn obs_attr_bool(attrs: &mut ObsTypedAttrs, name: &String, value: Bool) -> Unit
fn obs_attr_double(attrs: &mut ObsTypedAttrs, name: &String, value: Float) -> Unit
fn obs_typed_attrs_otlp_json(attrs: &ObsTypedAttrs) -> String
fn obs_pb_varint(out: &mut List<Int>, value: Int) -> Unit
fn obs_pb_tag(out: &mut List<Int>, field: Int, wire: Int) -> Unit
fn obs_pb_bytes_field(out: &mut List<Int>, field: Int, data: &List<Int>) -> Unit
fn obs_pb_string_field(out: &mut List<Int>, field: Int, text: &String) -> Unit
fn obs_pb_varint_field(out: &mut List<Int>, field: Int, value: Int) -> Unit
fn obs_otlp_metric_gauge_int(name: &String, value: Int, ts_ms: Int) -> List<Int>
fn obs_log_sample_keep(level: Int, tag: &String, sequence: Int, one_in_n: Int) -> Bool
fn obs_rotation_new(max_bytes: Int, keep: Int) -> ObsRotation
fn obs_rotation_write(rot: &mut ObsRotation, record_bytes: Int) -> Bool
fn obs_rotation_file_name(base: &String, index: Int) -> String
fn obs_burn_rate_firing(fast_errors: Int, fast_total: Int, slow_errors: Int, slow_total: Int, budget_milli: Int, burn_threshold_milli: Int) -> Bool
```
