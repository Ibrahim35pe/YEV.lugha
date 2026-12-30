# `std/log.yev`

YEV standard library: yev.log (spec chapter 20.15, testing
and observability; Mobile Extensions 11.2 diagnostic logs).

The catalog surface, pinned to this language (spec ch.20:
signatures are preliminary and are pinned here):

Logger.trace/debug/info/warn/error(message) -> Bool
Metrics.counter(name, delta)   -> Int   (new total)
Metrics.gauge(name, value)     -> Int   (value set)
Metrics.histogram(name, value) -> Bool  (observed)
Trace.start(name) -> Int, Trace.span(name) -> Int,
Trace.end(span) -> Bool
"secrets and sensitive data must be hidden from logs"

Pinning decisions, stated plainly:
* Logger/Metrics/Trace are values the program owns (no
hidden global registry): a Logger carries its tag,
minimum level, bounded ring buffer, context fields,
registered secrets and sink. That keeps tests and
libraries from fighting over process-wide state, the
failure mode of global-logger designs.
* The five catalog levels are methods; fatal is a sixth
level above error for completeness. Each returns
whether the entry was recorded (false = filtered by
level), so a dropped log is never silent.
* Metrics.counter/gauge/histogram are recording calls on
a Metrics registry (counter adds, gauge sets, histogram
observes into default buckets unless buckets were set
first). Values are Int (counts, milliseconds, bytes);
averages/quantiles come back per-mille to stay exact.
Labelled variants exist for every kind.
* Trace.start begins a span (a root when none is open),
Trace.span begins a child of the currently open span,
Trace.end closes by id. Ids are W3C-shaped; a default
Trace seeds from the OS CSPRNG, Trace::seeded is the
deterministic form for tests/replays.
* Redaction is automatic (see std/observability.yev):
sensitive-named fields/attributes/labels are stored as
"***", free text is scrubbed before storage, and a
caller can additionally register exact secret values
with redact_value() so every occurrence is replaced
wherever it appears. Nothing unscrubbed reaches the
buffer, a sink, or an export.

Sinks: buffer only, stderr (the Logger::new default, like
a console logger), stdout, or append-to-file. A sink
failure never loses the buffered entry and never aborts
the program; it is counted in sink_errors().

Diagnostics (Mobile 11.2): capture() is consent-gated and
strict-scrubbed (phone numbers too), export is local only,
and nothing in this unit sends anything over a network:
remote crash/usage reporting is opt-in product policy
built on top of export_local(), never a stdlib default.

Effect / errors / cost / permissions (ch.20 general rule):
logging writes to the chosen sink under the process's own
permissions (stderr/stdout/file append); metrics and
tracing are in-memory only. Errors are reported as Bool /
counters, never panics. Cost is O(message + fields) per
entry plus the scrub scan; the ring buffer is bounded by
capacity (default 1024, oldest evicted and counted).

## Status

**(2) complete except deferred device/platform proof** — component `log/test`; audit basis: closure16-d (2) list #21. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/log.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/log.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/log.yev (see docs/std/log.md).
// Build and run: yevc run examples/std/log.yev
// Expected stdout:
// level=INFO
// parsed=2
// sensitive=true
// scrubbed=token=[redacted] done
import "../../std/log.yev";

fn main() -> Int {
    println("level=" + log_level_name(2));
    println("parsed=" + to_string(log_parse_level(&"info")));
    println("sensitive=" + to_string(log_key_sensitive(&"password")));
    println("scrubbed=" + log_scrub(&"token=abc123 done"));
    return 0;
}
```

Output:

```output
level=INFO
parsed=2
sensitive=true
scrubbed=token=[redacted] done
```

## Types

- `struct Logger`
- `struct Metrics`
- `struct Trace`
- `struct Diagnostics`

## Constants

`LOG_TRACE`, `LOG_DEBUG`, `LOG_INFO`, `LOG_WARN`, `LOG_ERROR`, `LOG_FATAL`, `LOG_SINK_BUFFER`, `LOG_SINK_STDERR`, `LOG_SINK_STDOUT`, `LOG_SINK_FILE`

## Functions

11 top-level functions. Methods on the types above are documented by their declarations in `std/log.yev` and by `yevc doc std/log.yev`.

```text
fn log_slice_boundary(data: &String, at: Int) -> Bool
fn log_byte_slice(data: &String, start: Int, end: Int) -> String
fn log_join_pieces(parts: List<String>) -> String
fn log_level_name(level: Int) -> String
fn log_parse_level(name: &String) -> Int
fn log_scrub(text: &String) -> String
fn log_scrub_strict(text: &String) -> String
fn log_key_sensitive(key: &String) -> Bool
fn log_replace_all(text: &String, secret: &String, replacement: &String) -> String
fn empty_log_names() -> List<String>
fn log_crash_report(logger: &Logger, trace: &Trace, error: &String) -> String
```
