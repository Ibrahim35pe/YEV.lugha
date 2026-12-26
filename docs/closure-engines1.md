# Closure: Navigation, Resource, Accessibility, Observability
# engines + Compiler/Runtime remainders (stage 1)

Classification (Ibrahim's categories): **Navigation (2),
Resource (2), Accessibility (2), Observability (2)** —
complete at the decision/state/computation layer here;
what remains is platform adapters and device proof, last
as ordered. **Compiler/Runtime (3)** — the decision layer
is closed in `std/compiler_runtime.yev`, but executing the
remaining passes/environments lives in the Rust compiler /
assembly runtime track, which the execution-risk check
blocks pending Ibrahim's explicit confirmation naming that
content (CLOSURE_PASS); it was not worked around. The
blocked remainders are named below, not hidden.

Evidence: `scripts/check_closure_engines1.py` — **137 REF
comparisons** against independent Python references
(redaction/trust/gesture/typed-value tables, media magic
bytes, variant matrix, LRU model, backoff, budget
remedies, preload order, crash fingerprint recomputed in
Python, frame classes, send decisions, compiler/runtime
policy tables), defect regressions, the outside-developer
trial `examples/engines_closure.yev` (Arabic store using
all five layers), and AArch64 emission + `clang` assembly.
Regressions: `cargo test` 81/81, `cargo clippy` clean,
`check_engines5.py` PASS, `check_engines6.py` PASS
(77 REF, all-std coexistence 97 modules),
`check_engines7.py` PASS (51 REF),
`check_closure_logtest.py` PASS (127 REF + 40 checks).
`yevc fmt --check` clean on the new unit and example
(pre-existing units were not fmt-clean at base and keep
their style).

## Requirements enumerated from both documents

Main spec: ch.5 (`.yres` defined resource), ch.16
(pipeline/YIR/optimisations/build profiles), ch.17
(Core/Runtime/environments), ch.18 engine rows
(Compiler, Runtime, Navigation, Resource, Accessibility,
Observability), ch.19.2 (NavigationStack/TabBar/Drawer/
Route/Sheet/Dialog), 19.4 (high contrast, RTL), 19.5
(image cache, lazy load), 20.15 (log/test, closed
earlier), 20.16 (`accessibleLabel`,
`announceForAccessibility`, closed earlier), 24.2 (no
secrets in logs/source), 24.3 (semantic descriptions,
roles, focus, screen reader, zoom, contrast, reduced
motion, automated a11y tests), ch.31 (native toolchain).
Mobile Extensions: ch.3 (Frontend/Mobile IR/Optimizer/
Native Backend/Platform Adapter/Mobile Runtime/
Packaging), 4.2 (macro limits), 4.3 (static analyser),
5.3 Navigation, 5.5 Accessibility, 8.3 (push/deep links,
validate parameters, no sensitive data on lock screen),
11 (Profiler, Memory Inspector, UI Test, Crash
Diagnostics), 11.2 (diagnostic logs), 15/15.1 (resource
budgets, never hide load failure or silently truncate).

### Navigation — (2)

| Requirement | Surface | Evidence |
|---|---|---|
| Hierarchical/tab/stack navigation (5.3, 19.2) | routes, tabs, stack, guards, redirects (existing) + sheet/dialog/drawer presentation stack with dismissible rules | REF presentation checks |
| Multi-step flow (5.3) | `NavFlow`: per-step validity, optional/skip, back, go-to without skipping required work, progress | REF flow table |
| Typed parameters/results (5.3) | `nav_value_typed` (strict Int/Bool/Float, no NaN), enum membership, `NavResultBox` exactly-once typed delivery | REF typed table |
| Deep/Universal/App Links per system verification (5.3, 8.3) | `nav_link_trust`: https allow-listed host (exact/subdomain only), OS-verified flag, custom scheme = untrusted, http unverified | REF trust table incl. evil-host |
| Back, gestures, history (5.3) | forward history (existing) + `nav_back_gesture_decision` predictive-back commit/cancel/ignore | REF gesture table |
| Save/restore after process death (5.3) | snapshot v2 (existing) now secret-redacted and **revalidated** on restore | REF defect regressions |
| Parameter validation, no sensitive data (8.3, 24.2) | `nav_redact_url/query`, userinfo password masked, open-redirect-safe `nav_safe_return_to` | REF redaction table |

Remainder (2): OS Universal/App Link association checks,
the platform gesture recogniser, and on-device proof.

### Resource — (2)

| Requirement | Surface | Evidence |
|---|---|---|
| `.yres` defined resource (ch.5) | bundle format, SHA-256 per entry + whole bundle, verified load (existing) | engines7 PASS |
| Images/fonts/audio, multi-density (ch.18) | `resource_detect_kind` magic bytes (PNG/JPEG/GIF/WebP/WAV/MP3/OGG/TTF/OTF/WOFF/WOFF2/PDF/JSON/text), declared-vs-detected agreement | REF detection |
| Density/theme/locale variants | `resource_select_variant`: locale exact→language→none, dark→light, smallest density ≥ requested else largest below | REF variant matrix |
| Computed image cache, lazy load (19.5) | byte-budget LRU with pinned entries + memory-pressure trim; lazy-loader state machine with surfaced errors and capped exponential backoff | REF LRU/backoff |
| Resource budget + remedies (15.1) | `resource_budget_evaluate` warn 80%/exceed, remedy downscale/trim-cache/schedule/lazy; preload plan by priority within budget | REF budget/preload |
| Never hide failure / truncate (15.1) | oversize cache entry refused, loader error retained, tampered bundle refused at extraction | REF regressions |

Remainder (2): platform asset catalogues (Android
resources/App Bundle splitting), GPU texture upload, and
on-device memory-pressure signals.

### Accessibility — (2)

| Requirement | Surface | Evidence |
|---|---|---|
| Name/role/value/state for every element (5.5, 24.3) | semantic tree (existing) + additive `A11ySemantics`: expanded/pressed/selected/invalid+error/required/busy/secure/range/described-by, full spoken description | REF semantics |
| Screen reader, custom labels (5.5) | descriptions EN/AR (existing), secret values masked, announcements scrubbed | REF defect regressions |
| Voice control (5.5) | `a11y_voice_matches` exact→prefix→substring over visible enabled interactive nodes, all matches for disambiguation | REF voice |
| Switch control (5.5) | `A11ySwitchScan` over focus order, clamped interval, wrap, select | REF scan |
| Text scaling, contrast, reduced motion (24.3, 19.4) | settings/scaled font/contrast audit (existing) | engines5 PASS |
| Focus order, announced errors (5.5) | focus trap/restore-to-opener, `a11y_announce_error` assertive + invalid marking | REF |
| Automated a11y tests on semantics, not pixels (5.5, 24.3) | audit (existing) + extended audit: label-in-name, interactive-without-role, image alt, target spacing, invalid-without-error | REF audit count |

Remainder (2): the OS screen reader / voice-control /
switch hardware bridges and on-phone proof.

### Observability — (2)

| Requirement | Surface | Evidence |
|---|---|---|
| Logs/metrics/tracing (ch.18, 20.15) | closed under 20.15 (`std/log.yev` + `std/observability.yev`) | closure_logtest PASS |
| Crash reports (ch.18, Mobile 11) | crash composer (existing) + stable fingerprint (normalise: redact, collapse digits, lowercase; FNV-1a+djb2), grouping with counts/first/last | REF fingerprint recomputed in Python |
| Breadcrumbs, anonymity (11.2) | redacted breadcrumb ring with drop count; rotating anonymous session id; retention decision | REF |
| Remote sending opt-in + declared, no secrets (11.2, 24.2) | `ObsSendPolicy` decision: consent → declared → backoff → rate limit; nothing here opens a socket | REF send table |
| Profiler (Mobile 11/15) | frame classification vs budget (ok/late/jank/frozen), jank rate | REF frame table |

Remainder (2): the system share sheet / store crash
pipeline and on-device proof. OTLP service-name secret
leak fixed (below).

### Compiler/Runtime — decision layer closed, engine (3) blocked

Closed here in `std/compiler_runtime.yev` (97th std unit):
the five build profiles as data (16.4) and reproducible-
build readiness; pipeline stage order/validity (16.1);
the optimisation plan per profile/target (16.3:
folding/propagation, dead code/store, devirtualisation,
escape/stack allocation, inlining within size limits,
unrolling/vectorisation, size, LTO, PGO only with locked
data) and the inlining decision; runtime environment
capability matrix and target selection (17.3:
NativeApp/Server/Embedded/WASM/Plugin, freestanding
trim); task scheduling with aging + deadline urgency,
structured cancellation of a subtree, scope completion,
LIFO cleanup order, budget check; macro policy (Mobile
4.2: no network, no secrets, bounded expansion, no
hidden dependencies); static-analyser finding severity
(4.3); dynamic-module load decision (ABI major +
signature + capability subset, least privilege);
canonical build-fingerprint material.

**Blocked remainder (3), execution-risk check** — the
Rust/assembly execution of: devirtualisation, escape
analysis/stack allocation, loop unrolling/vectorisation,
LTO, PGO and size optimisation in `src/opt.rs` (inlining,
folding, CSE, dead code/store already run); Profile/
Sanitized/Reproducible as real `yevc` modes; Embedded/
WASM/Plugin runtime environments, dynamic modules and a
scheduler in `runtime/`; self-hosting parity. These need
Ibrahim's explicit confirmation naming the
language/compiler/tools track; the policy layer above is
what they will consult, and no claim is made that they
run today.

## Defects found by probing, fixed

- **Navigation snapshot persisted secrets**: a pushed
  `?token=…` URL was stored verbatim in the on-disk
  snapshot. Snapshots and the safe current URL now mask
  sensitive query/fragment values; events already carried
  path only.
- **Deep-link userinfo password retained** and rebuilt
  into URLs. Parse keeps the user name, masks the
  password; rebuild masks even hand-built links.
- **Forged snapshot restore bypassed everything**:
  unknown routes, blocked prefixes and over-depth stacks
  restored as-is ("entries are trusted"). Restore now
  revalidates route+name, blocked prefixes, URL/path
  agreement and the depth cap, and redacts secrets. The
  wave-6 test now registers routes before restoring, as a
  real app does.
- **Password values spoken**: a text field labelled
  "Password" (or كلمة المرور) had its value in the
  screen-reader description, and announcements stored
  `token=…` verbatim. Values are masked/scrubbed,
  announcements scrubbed before storage.
- **OTLP service-name leak**: `obs_trace_otlp_json`
  exported the service name unredacted (span/event/attr
  redaction from the 20.15 pass did not cover it).
- **Windows resource paths**: `C:/evil`, `a:b` (ADS),
  `CON.txt` and trailing-dot components passed
  `resource_name_safe_path`. All refused now, plus
  control bytes.
- **Tampered bundle extracted silently**:
  `resource_extract_all` trusted stored fingerprints; it
  verifies the bundle first and writes nothing on failure.

## Limits, named

- Device proof for all four (2) engines is the last
  stage, as ordered; AArch64 here is emission + assembly
  only, no qemu/device in this environment.
- Redaction is a safety net keyed on sensitive names, not
  a parser; a secret under an innocuous name in free text
  can still pass, as in the 20.15 pass.
- Crash fingerprinting groups by normalised message +
  top 8 frames; symbolication is platform work.
- Compiler/Runtime execution remainders are (3) blocked
  above — not device proof, and not claimed.
