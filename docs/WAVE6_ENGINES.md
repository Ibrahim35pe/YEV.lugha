# Wave 6 engines: state / navigation / observability completion

Standard (Ibrahim, 2026-12-25): real completeness over breadth —
finish components to a defensible complete bar, nothing just for
show. This wave touches **three** units only (`std/state.yev`,
`std/navigation.yev`, `std/observability.yev`), chosen because
each is a named engine in Draft 0.2 §18 (State, Navigation,
Observability; §19 declarative UI implies state/navigation,
§20.15 `yev.log`, §23 analysis) not yet brought to declared
criteria in waves 3–5 (vision/audio/ml, geo/game/server,
animation/accessibility/localization), whose remaining gaps are
closable in pure YEV here and verifiable against independent
references. No new std units (78 total).

## Where the criteria come from

- **Spec documents.** Draft 0.2 §18 names the State, Navigation
  and Observability engines; §19 (declarative UI) implies
  state/navigation as the UI layer's engines, the Mobile
  Extensions document assumes deep links, per-tab stacks and
  process-death restore. An OS window/browser/history backend
  and a telemetry collector cannot be completed here and are
  classified as gaps, not claimed.
- **Parity bar.** What a developer expects from the equivalent
  library in a competing ecosystem, scoped to a pure-YEV,
  dependency-free, deterministic library: Solid/Vue/Preact
  signals (equality cutoff, cleanup, untrack, batch, scopes,
  watch, selectors) for state; React Router/Vue Router/Flutter
  Navigator + RFC 3986 (optional/constrained params, named
  wildcards, redirects, guards, back/forward, relative
  resolution, strict percent-coding) for navigation;
  OpenTelemetry + Prometheus (labelled series, HELP,
  histogram_quantile, summaries, W3C traceparent/baggage,
  OTLP/JSON, structured logging, health, alerting) for
  observability.
- **Every criterion is tested** in
  `tests/wave6_engines/engines6_test.yev` (236 checks) and
  `scripts/check_engines6.py` (77 REF verifications against a
  Python signals model, urllib `urljoin`, Python `re`, Node
  `encodeURIComponent`, a reimplemented Prometheus
  `histogram_quantile`, numpy percentiles, `datetime`,
  `statistics`, and `json` parsing of the exports), plus the
  outside-developer example
  `examples/state_navigation_observability.yev` and all-std
  coexistence (78 modules).
- Additions only: existing APIs and behaviour are preserved,
  except the documented defect fixes below.

## Defects found and fixed (verified before fixing)

- State: no equality cutoff — a computed that recomputed to the
  same value still re-ran downstream effects (parity 1→3 re-ran
  the effect). A self-triggering effect (writes a signal it
  reads) was silently truncated after 100,000 flush iterations
  with no error surface; writes during an observer's own run
  were lost entirely because its edges are detached while it
  runs, so the loop never even rescheduled. Writing a signal
  from inside a computed was silently allowed.
- Navigation: percent-encoded paths bypassed blocked-prefix
  guards and missed static routes (`/%61dmin/secret` and
  `/users/%2e%2e/admin/secret` both pushed past a `/admin`
  block via the wildcard); pushing `/users/7?tab=posts#top`
  silently dropped query and fragment from the stack; optional
  (`:id?`) and constrained (`:id([0-9]+)`) segments were
  accepted as literal parameter names and never matched as
  intended (`/n/abc` matched the digits route); an exact route
  lost to an empty-capture wildcard (`/files` vs `/files/*`)
  because the longer score always won.
- Observability: metrics had no labels (the core Prometheus
  dimension), no HELP text and no name validation; a counter
  add on an existing gauge silently mutated the gauge, and a
  labelled family could later acquire a second kind;
  re-creating a histogram kept stale min/max; the histogram
  percentile was only a bucket upper bound.

## std/state.yev — reactive signals

Pre-existing: signals, lazy memoised computeds with dynamic
dependency tracking, effects, batching, diamond glitch-freedom,
dispose, undo/redo history.

| Area | Criterion |
|---|---|
| Equality cutoff | Three-state staleness (clean/check/dirty) with per-node versions: an unchanged computed neither re-evaluates downstream computeds nor re-runs effects; a changed one propagates exactly once |
| Effect order | Flush in subscription order (breadth-first), nested writes queued FIFO into the same flush |
| Cleanup | `state_on_cleanup` / `state_effect_with_cleanup`: run once, in registration order, before re-run and on dispose |
| Untrack/batch | `state_untracked` suspends tracking (nestable); `state_batch(fn)` scoped batching with a result |
| Watch/selector | `state_watch` old/new only on real change; `state_selector` flips only |
| Scopes | `state_scope_*` ownership: dispose together newest-first, late adds disposed immediately |
| Runaway guard | Configurable flush limit; exceeding it drops the queue and counts `state_flush_errors` instead of hanging |
| Write discipline | Signal writes inside a computed are refused and counted; effect writes to their own dependencies reschedule correctly |
| Introspection | Version, run count, stale level, dep/dependent ids, kind stats |
| History | Edit coalescing inside a time window, `undo_n`/`redo_n` |

## std/navigation.yev — routes, stack, deep links

Pre-existing: `:param`/`*` routes with specificity precedence,
query/fragment parsing, percent coding, path normalisation,
stack with blocked-prefix guards and events, deep-link parsing,
per-tab stacks, URL building, stack snapshot/restore.

| Area | Criterion |
|---|---|
| Canonicalisation | Segments percent-decoded before normalise/match/guard: encoded paths cannot bypass guards or miss routes, `%2F` stays in-segment, Arabic segments have one canonical spelling |
| Route shapes | Optional `:id?` (any position, backtracking), constrained `:id([0-9]+)` (classes, `\d\w\s`, quantifiers, `{n,m}`; beats plain param), named wildcard `*rest`; invalid/duplicate params rejected |
| Redirects | Pattern redirects with parameter substitution, chains, query/fragment carry-over, loop detection (8 hops) |
| Guards | Global + per-route guard functions: allow / block / redirect, re-validated, loop-bounded |
| History | Back/forward stacks, `nav_go(delta)`, push clears forward, replace keeps it, pop-to moves entries to forward |
| Stack entries | Full URL (path+query+fragment) stored; snapshot format NAV2 (stack + forward + URLs), NAV1 still restores |
| Query | Multi-value access, parse/serialise roundtrip with `+` or `%20` |
| Strict coding | `nav_url_decode_strict` rejects bad escapes and invalid UTF-8 (overlong/surrogate/truncated); `nav_encode_component` is `encodeURIComponent` parity |
| Resolution | RFC 3986 §5.2 strict relative resolution incl. §5.2.4 dot-segment removal (trailing slashes preserved) |
| Deep links | Authority parsing: userinfo, lowercased scheme/host, port validation, IPv6, default-port omission on rebuild |
| Tabs | Reselect pops to root, per-tab clear |

Deliberate deviation: RFC 3986 strict resolution keeps
`http:g` as `http:g` and resolves `//g` to `http://g/`, where
Python's non-strict `urljoin` rewrites both; the check script
verifies the other 28 cases against `urljoin` and these two
against the RFC text.

## std/observability.yev — log, metrics, tracing, health

Pre-existing: leveled ring-buffer logger with JSON lines,
counters/gauges/histograms with Prometheus export, tracing
spans with a rendered tree, health checks, crash report,
error/burn rate, deterministic sampling, span percentiles.

| Area | Criterion |
|---|---|
| Labelled metrics | Series identity = name + sorted labels for counter/gauge/histogram/summary; label/name validation; one kind per family; HELP/TYPE once per family; label escaping |
| Quantiles | Prometheus `histogram_quantile` linear interpolation (+Inf bucket reports highest finite bound); exact summaries with stored observations and numpy-parity interpolation |
| Rate/window | Reset-corrected counter increase/rate over a window; rolling-window mean/min/max/stddev/percentile with pruning; EWMA |
| Structured logging | Fields with child-logger context and override, redaction at log time, per-tag levels, logfmt and JSON-lines export, ISO-8601 timestamps, OTel severity numbers, search/count-by-tag |
| Tracing | Deterministic W3C-shaped trace/span IDs, traceparent parse/format/validate (ff/zero ids invalid), remote-parent spans, span kind/events/status description, parent-based sampling, baggage parse/format, OTLP/JSON export |
| Health | Liveness vs readiness, check timestamps with TTL staleness, HTTP 200/503 mapping, JSON export |
| Alerts | Threshold alert with hysteresis band and for-duration pending→firing, fire/resolve counts |

## Classification after implementation

Verified by `scripts/check_engines6.py`: 236 checks in
`tests/wave6_engines/engines6_test.yev` (state 62, navigation
100, observability 74), 77 REF values matched against
independent references (Python signals model over a 200-step
LCG sequence, urllib `urljoin` 28 cases, Python `re` 6
constraint cases, Node `encodeURIComponent` 3 cases,
Prometheus quantile reimplementation, numpy summary
percentiles, `datetime` ISO-8601 incl. pre-epoch and leap day,
`statistics` window/EWMA/rate, `json` parsing of log/OTLP/
health exports), the outside-developer example, and all-std
coexistence (78 modules). Related existing checks re-run
green: `check_engines.py`, `check_deepen.py`,
`check_complete.py`, `check_spec.py` (after fixing a cycle-
counting regression the stale-state change introduced),
`check_deep.py`, `check_mobile.py`, `check_auto.py`,
`cargo test` 59/59.

- **std/state.yev: complete by the criteria above; partial
  against the full spec State engine.** Named gaps: Int cells
  only (Bool rides as 0/1; no Float/String/generic signals — a
  heterogeneous graph cannot be typed with one parameter),
  single-threaded graphs, no async effects/resources
  (Solid `createResource`), no error boundaries (a panicking
  computed/effect propagates), cleanup is per-observer rather
  than a full ownership tree (scopes are flat).
- **std/navigation.yev: complete by the criteria above;
  partial against the full spec Navigation engine.** Named
  gaps: no OS/browser history or window integration (deep
  links arrive as strings), no nested/layout routes or route
  data loaders, constraints are a segment-shape subset (no
  alternation/groups — `std/regex.yev` is the general engine),
  guards are synchronous, no scroll restoration or transition
  animation hooks, tab stacks have no snapshot format.
- **std/observability.yev: complete by the criteria above;
  partial against full OpenTelemetry/Prometheus.** Named gaps:
  Int metric values only (no Float samples, exemplars or
  native histograms), summary observations capped at 10,000
  stored (sum/count stay exact), span attributes/events are
  string-valued, no OTLP protobuf or collector transport
  (exporters return strings), no log sampling/rotation or
  file/socket sinks, alerting is a single-threshold state
  machine (no multi-window burn-rate alerts).

These three units are complete **by the scoped criteria in
this document** and verified against external references. They
do not make the spec's State/Navigation/Observability engines
complete in the documents' full sense, and all other
engines/libraries are unchanged this wave, still partial.
Total std units: 78 (unchanged; no new units added).
