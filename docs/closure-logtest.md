# Closure: `yev.log` + `yev.test` (spec chapter 20.15)

Classification (Ibrahim's categories): **(2) complete except
device proof.** Every catalog function of chapter 20.15 is
implemented for real on this machine — structured logging
with automatic secret redaction, metrics, tracing, a test
runner with assertions/snapshots/property tests/fuzzing/
benchmarks/mocks/fakes/fixtures — proven against Python
references. What remains is category (2) only: executing
the AArch64 runtime on a device/emulator (the example
assembles cleanly here; no qemu/device in this
environment) and the mobile diagnostic/crash-report
integration on a real phone (consent-gated capture and
local export are implemented and tested here; the system
share sheet / store crash pipeline is device work). No
closable-here remainder is left in category (3) for 20.15.
Chapter 20 as a whole stays partial; this pass closes
20.15 only. Coverage-guided fuzzing and UI/device test
engines belong to chapter 23 / Mobile 11 tooling, not to
the 20.15 catalog, and are named under Limits.

Evidence: `scripts/check_closure_logtest.py` — **127 REF
comparisons** against Python references (hand-written
redaction/key tables, Prometheus `histogram_quantile`
interpolation, `statistics` for benchmark stats,
`json.loads` for log/OTLP/diagnostics exports, brute-force
shrink minimum) plus 40 checks: logger filtering/eviction/
sinks, registered-secret scrubbing, INT_MIN gauge and
saturating counter, trace parent/child/durations/
traceparent/remote continuation, diagnostics consent,
runner outcomes (green/red/empty/duplicate/filter),
snapshot create/missing/mismatch/near/traversal-refusal,
property determinism, fuzz finding and minimising a
planted bug with exact seed replay, mock/fake/fixture
behaviour, an outside-developer trial
(`examples/log_test_catalog.yev`, Arabic store service +
its own tests + committed snapshot), a `yevc test` runner
trial, a panic-expectation file (exit 101 + stderr), a
`--linker=cc` libc-runtime rerun, and AArch64 emit +
`clang --target=aarch64-linux-gnu` assembly. Regressions:
`cargo test` 81/81, `cargo clippy` clean,
`check_engines6.py` PASS (observability 74 checks, all 94
std modules coexist), `check_contracts7.py` 65/65,
`check_closure_core.py` 241, `check_mobile.py` PASS,
`yevc fmt --check` clean on both new units and the example.

## Requirements enumerated from the documents

Chapter 20.15 (main spec, p. 42) lists thirteen test
functions, five Logger levels, three Metrics kinds, three
Trace operations, and one rule: secrets and sensitive data
must be hidden from logs. Chapter 20 adds a general rule
for every stdlib function (effect/errors/cost/permissions,
stated in both unit headers). Chapter 23 adds test kinds
and performance-measurement method disclosure; the Mobile
Extensions document adds diagnostic logs (11.2: levels,
automatic hiding of sensitive values, trace identifiers,
local report export, remote sending only opt-in and
declared, never containing secrets), `Diagnostics.capture`
under a consent policy, the Snapshot Tester diff-threshold
idea, and the Fuzzer's random-input role. Signatures are
preliminary in the spec and are pinned in the unit headers;
the pinning decisions are recorded in the table.

| # | Requirement | Surface | Evidence |
|---|---|---|---|
| 1 | `Logger.trace/debug/info/warn/error` | Methods on owned `Logger` value (`std/log.yev`), plus `fatal`, `*_fields`, per-tag levels, context, child loggers, ring buffer with eviction/filter counters, stderr/stdout/file/buffer sinks; returns recorded-or-filtered | REF filtering/eviction/sink checks; file sink + export scrubbed on disk |
| 2 | `Metrics.counter/gauge/histogram` | Recording calls on `Metrics` registry, labelled variants, HELP, Prometheus exposition, interpolated quantile; Int values, per-mille averages | REF vs Python Prometheus quantile formula, bucket cumulatives, INT_MIN, saturation |
| 3 | `Trace.start/span/end` | `Trace` value: root/child spans, attrs, events, status, W3C traceparent + remote continuation, render tree, OTLP/JSON export; entropy-seeded ids, seeded form for tests | REF durations, traceparent shape, OTLP parsed by `json.loads`, fresh ids differ |
| 4 | Hide secrets/sensitive data from logs | Automatic: sensitive-named fields/attrs/labels/baggage stored `***` (segment/camelCase-aware); free text scrubbed before storage (assignments incl. JSON, Bearer/Basic, URL passwords, JWT, PEM, email, Luhn card); `redact_value` registers exact secrets | REF 24-case redaction table + 18-case key table, exports/sinks checked secret-free |
| 5 | Mobile 11.2 diagnostic logs | Levels, automatic hiding, trace ids, local export (`export_local`), remote never a stdlib default (`remote_enabled() == false`), `Diagnostics.capture` consent-gated + strict scrub (phones too), drops counted | REF consent drop/capture/export checks |
| 6 | `test(name, body)`, `suite(name, body)` | `suite` creates `TestContext`; `test` groups assertions; duplicate names and assertion-free tests fail; empty/skip-only suites not green; `YEV_TEST_FILTER` filtering; report + exit code | REF green/red/empty/filter outcomes |
| 7 | `assertTrue/assertFalse/assertEqual` | Context-pinned forms + methods; generic scalar/String `assertEqual`, typed Int/String/Bool/list variants, `assertNear` (NaN always fails) | REF counts incl. NaN suite |
| 8 | `assertThrows(operation)` | Operation returning `Result<T, E>` (YEV "throws" pinning, as in `yev.io`); `assertOk/assertSome/assertNone` companions. Panic expectation is runner-level (exit 101), never faked in-process | REF throws/ok/none; panic file exit+stderr check |
| 9 | `assertSnapshot(value)` | Golden file per name under `snapshot_dir`; missing = failure, creation/rewrite only in update mode (`YEV_UPDATE_SNAPSHOTS=1`); name traversal refused; `assertSnapshotNear` line-similarity threshold | REF exact/missing/near/traversal + update-mode create-then-pass |
| 10 | `propertyTest(generator, body)` | Seeded deterministic generation, seed+case replay; typed Int/String/List helpers shrink via `std/proptest.yev` | REF shrink to brute-force minimum 10, seed in report |
| 11 | `fuzz(target)` | Seeded mutation fuzzing: corpus checked first, dictionary/splice/repeat mutations, bounded pool, failing input minimised, escaped report, exact replay | REF planted `null` bug found at a fixed case, minimised to `null`, replay identical |
| 12 | `benchmark(name, body)` | Warmup + batch calibration on monotonic clock, 7 samples, min/median/mean/p95/max ns/op, ops/sec, checksum, method stated in report (ch.23.3) | REF stats vs Python `statistics`; live median/checksum |
| 13 | `mock<T>()`, `fake<T>()` | Typed test doubles (no runtime interface generation in YEV, stated): recording stub with queued returns, strict unexpected-call counting, call/arg verification; working in-memory keyed fake store with call log | REF queue order, strict, verify, fake CRUD |
| 14 | `fixture(name, setup)` | Fresh value per run, teardown always runs (incl. after failed assertions); shared form sets up once, explicit close | REF setup/teardown counts |
| 15 | Ch.20 effect/errors/cost/permissions | Stated in both headers; errors as Bool/counters, no panics from library code; snapshot/file-sink permissions are the process's own | headers + sink-failure check |
| 16 | Ch.23 / Mobile 11 test kinds | Unit/integration/snapshot/property/fuzz/benchmark kinds are the catalog above; UI, lifecycle, device, ABI-compat, sanitizer and energy tests are tooling/platform work outside 20.15, named in Limits | this table; no claim made for them here |

## What was there before, and defects found by probing

Before this pass there was no `yev.log`/`yev.test` surface:
no `Logger`/`Metrics`/`Trace` types, none of the thirteen
catalog test functions, no snapshot files, no fuzzing, no
benchmark, no mock/fake/fixture. `std/observability.yev`,
`std/testkit.yev` and `std/proptest.yev` existed as engines
under other names. Probing them against the documents
showed real defects, all fixed here:

- **Secrets stored in plaintext**: log fields named
  `Password`/`apiToken`, span attribute `authorization`,
  metric label values, baggage members, health details and
  crash-report errors were stored and exported verbatim;
  redaction was exact-key opt-in only, and the message
  itself was never scrubbed (`token: abc123` leaked).
  Now automatic at every storage point (see row 4).
- **Identical trace ids**: `obs_tracer_new()` used a fixed
  seed, so every process emitted the same trace id. It now
  seeds from the OS CSPRNG; the seeded form remains for
  deterministic tests.
- **Overflow aborts**: Prometheus export of an INT_MIN
  gauge crashed the process (`0 - INT_MIN`); counter/gauge/
  histogram sums and quantile arithmetic could overflow.
  Formatting is INT_MIN-safe and metric arithmetic
  saturates.
- **Wall-clock test timing**: `testkit_eventually` and
  `testkit_time_ms` used the wall clock (the defect class
  fixed for `yev.time`); both are monotonic now.
- **LCG low-bit cycle**: `testkit_rng_range(rng, 0, 8)`
  repeated with period 8 (`3,0,1,6,7,4,5,2`), starving
  fuzz mutation choices — a planted dictionary-token bug
  was not found in 500 iterations. The RNG output now
  passes through a xorshift mix; seeds still replay
  exactly, and the planted bug is found and minimised.
- **AArch64 assembly failure**: Char conversion emitted
  `cmp x0, 55296`, which does not assemble (cmp immediates
  encode 0..4095). The surrogate bounds are loaded into a
  register, as the neighbouring range checks already did.
  Found by assembling the example, which imports `yev.core`
  through `yev.test`.

The pre-existing redaction helpers in `std/mobile.yev`
(`mob_redact`) and `std/secure_storage.yev`
(`sec_redact_log_line`) also leak (JSON-quoted passwords,
`Authorization: Bearer` leaving the token, colon-form
assignments); they belong to the mobile/secure-storage
components, were not touched here, and `yev.log` does not
depend on them. Their closure passes should adopt the
`obs_redact_text` scrubber.

## Limits, named

- **(2) Device proof**: AArch64 execution and on-phone
  diagnostics/share-sheet integration are deferred to the
  phone stage, as with every closure so far.
- **Coverage-guided fuzzing** needs compiler
  instrumentation (ch.23 tooling); `fuzz` here is seeded
  mutation fuzzing with a survivor pool, and says so.
- **UI/lifecycle/device/energy tests** (Mobile 11.1) and
  ABI/sanitizer/reproducible-build tests (ch.23.1) are
  platform/tooling components, not 20.15 library surface.
- **In-process preemption**: a test body that hangs hangs
  the suite; per-file timeouts belong to `yevc test`
  (`YEV_TEST_TIMEOUT_MS`). Parallel test execution is
  likewise a runner concern, not claimed here.
- **Redaction is a safety net, not a parser**: a secret
  written as prose ("the password is hunter2"), split
  across fields, or encoded is not recognised; registered
  exact values (`redact_value`) cover known secrets.
  Phone numbers are scrubbed only in strict/diagnostics
  mode, so timestamps and ids survive ordinary logs.
- **Benchmark clock resolution** is milliseconds, made
  honest by batching each sample to ~20ms and stating the
  batch size; bodies faster than the batch cap report the
  resolution bound, not zero.
- **Mock/fake are typed doubles**, not generated proxies
  for arbitrary traits; a trait-shaped double is written
  by hand using them for recording/storage.
