# Wave 5 engines: animation / accessibility / localization completion

Standard (Ibrahim, 2026-12-25): real completeness over breadth —
finish components to a defensible complete bar, nothing just for
show. This wave touches **three** units only
(`std/animation.yev`, `std/accessibility.yev`,
`std/localization.yev`), chosen because each is a named engine
in Draft 0.2 §18 (Animation, Accessibility, Localization; §20.16
`yev.localization`, §24 accessibility) not yet brought to
declared criteria in waves 3–4 (vision/audio/ml, geo/game/server),
whose remaining gaps are closable in pure YEV here and verifiable
against independent references. No new std units (77 total).

## Where the criteria come from

- **Spec documents.** Draft 0.2 §18 names the Animation,
  Accessibility and Localization engines; §19 (declarative UI)
  implies animation/state/navigation/accessibility as the UI
  layer's engines, §24 requires accessibility, and the Mobile
  Extensions document assumes localized, accessible mobile UI.
  A window/screen-reader/platform backend cannot be completed
  here and is classified as a gap, not claimed.
- **Parity bar.** What a developer expects from the equivalent
  library in a competing ecosystem, scoped to a pure-YEV,
  dependency-free, deterministic library: CSS Easing Functions
  Level 1 + the Penner set + Web Animations transport + OKLab
  for animation; WAI-ARIA roles/states + WCAG 2.2 + the ARIA
  Authoring Practices modal pattern for accessibility; Unicode
  CLDR/ICU (plural rules, number/currency/compact formats,
  MessageFormat) + BCP-47/RFC 4647 for localization.
- **Every criterion is tested** in
  `tests/wave5_engines/engines5_test.yev` (233 checks) and
  `scripts/check_engines5.py` (249 REF verifications against
  independent Python formulas and Node's Intl/ICU), plus the
  outside-developer example
  `examples/animation_accessibility_localization.yev` and
  all-std coexistence (77 modules).
- Additions only: existing APIs and behaviour are preserved,
  except the documented defect fixes below.

## Defects found and fixed (verified before fixing)

- Animation: `anim_ease(NaN)` returned NaN (now progress 0);
  stagger-from-centre was asymmetric for even counts
  (100/0/100/200 ms, now 150/50/50/150); a spring update over
  10 s silently simulated only 10 s (substep now widens);
  negative/NaN spring stiffness/damping diverged (clamped to 0).
- Accessibility: focus stayed on a node that was disabled, made
  unfocusable, or hidden via an ancestor (focus now clears);
  `a11y_add` accepted bogus/self/future parents creating
  unreachable nodes (now becomes a root); a whitespace-only
  label passed the missing-label audit (now flagged).
- Localization: BCP-47 tags with scripts were mangled
  (`zh-Hans-CN` normalised to `zh-HANS-CN`, region `HANS-CN`);
  plural categories were wrong outside ar/en (fr 0, ru 5, ja 1);
  number formatting ignored locale separators (de-DE printed
  `1,234,567`).

## std/animation.yev — easing, tweens, springs

Pre-existing: 25 easings, tweens with delay/repeat/ping-pong/
speed, keyframe timelines, sequences, parallel groups, spring
integrator, cubic-bezier presets, stagger.

| Area | Criterion |
|---|---|
| Easing set | Complete Penner set: quart/quint and elastic in/in-out added (only out-elastic existed); endpoints exact, overshoot preserved |
| CSS easings | `steps(n, jump-end/start/none/both)` per CSS Easing L1 incl. invalid-n handling; `linear()` piecewise stops with overshoot and replacement |
| Interpolation | Shortest-path angle lerp, inverse lerp, frame-rate-independent `damp` (two half steps = one full step), OKLab colour lerp + published-coordinate exposure (naive sRGB lerp kept) |
| Transport | WAAPI-style finish/cancel/seek-by-fraction/fraction/total/elapsed; infinite finish ends the current play (documented, repeats become finite) |
| Composition | Timeline remove/clear and loop/ping-pong sampling at any (incl. negative) time; sequence/group totals and restart |
| Spring | Natural frequency and damping ratio (1000 = critical), parameter validation, long-dt correctness |
| Robustness | NaN progress → 0 everywhere; degenerate inputs documented, never crash |

## std/accessibility.yev — semantic tree, focus, WCAG

Pre-existing: 19 roles, tree/traversal/focus order, directional
focus, geometric reading order, announcements, WCAG contrast,
5-code audit.

| Area | Criterion |
|---|---|
| Roles/states | 29 more ARIA roles (landmarks, composite widgets, structure) with names/interactivity; tri-state mixed checkbox; tab/option/treeitem selected state in descriptions |
| Focus integrity | Focus never rests on a disabled/unfocusable/hidden node; modal focus trap (wrap inside a subtree), focus first/last, focus order within a subtree |
| Tree mutation | Remove subtree with stable ids (tombstones), reparent with cycle/removed rejection, parent validation on add |
| Navigation | Landmark and heading lists, position text ("2 of 3"), full description with position + hint, announcement clearing |
| Contrast tooling | Large-text classifier (18pt / 14pt bold), WCAG 1.4.11 non-text 3:1, alpha compositing, nearest-colour suggestion meeting a target ratio (#777777 → #767676 on white for AA; unreachable targets return the better extreme) |
| Audit | Whitespace labels, duplicate interactive sibling labels, multiple main landmarks, heading without level, slider/progress/meter/spinbutton without value, tab group without a selected tab; label required for dialog/menu/listbox/tree/grid/table/toolbar/radiogroup/tabpanel |

## std/localization.yev — CLDR localization

Pre-existing: catalogs with fallback, placeholders, ar/en
plurals, ar/en/fa number formats, month/weekday names, relative
time, list format, UAX #9 bidi.

| Area | Criterion |
|---|---|
| BCP-47 | Subtag parsing, canonical case (language/script/region), structural validation, script/region extraction, progressive-strip fallback chain |
| Plurals | CLDR cardinal rules for 67 languages (verified against ICU for 20 counts each incl. millions) + en/fr ordinals |
| Numbers | CLDR separators for 61 locales (dot/nbsp/narrow-nbsp grouping, comma decimals), Indian grouping, Bengali/Devanagari/Pashto digit sets, percent placement (prefix tr/eu, spaced de/fr/…) |
| Money/compact | ISO 4217 exponent + symbol + locale placement by code; compact notation (1.2K/12K/1M promotion, Arabic ألف/مليون) |
| Parsing | Locale decimal/integer parsing as the inverse of formatting, with rejection of garbage, double decimals, trailing group separators, fractions for int |
| Negotiation | Accept-Language parsing with q values, RFC 4647 lookup, same-language match, wildcard, q=0 exclusion |
| Catalog tools | Remove, locale/key listing, missing-keys work list, coverage per-mille |
| MessageFormat | ICU plural/select/selectordinal with =N exact matches, `#` locale-formatted, nesting, apostrophe quoting |
| Dates | Leap-aware validation, weekday from civil date, ISO/long/medium/short styles with locale digits and month names |

Deliberate deviations, preserved from before: `ar` with no
region and `ur` use Arabic-Indic/Extended digits where CLDR
defaults to Latin (YEV is Arabic-first; existing tests pin
this), and the Arabic percent sign is emitted without ICU's
trailing ALM mark. The check script normalises exactly these.

## Classification after implementation

Verified by `scripts/check_engines5.py`: 233 checks in
`tests/wave5_engines/engines5_test.yev` (animation 88,
accessibility 54, localization 91), 249 REF values matched
against independent Python references (Penner formulas, OKLab,
WCAG, brute-force contrast search, `datetime`) and Node
Intl/ICU (67 plural languages × 20 counts, 61 locales ×
number+percent, 8 currency cases, compact), the
outside-developer example, and all-std coexistence
(77 modules). Related existing checks re-run green:
`check_engines.py`, `check_deepen.py`, `check_spec.py`,
`check_mobile.py`, `check_auto.py`, `check_complete.py`,
`check_deep.py`, `check_engines4.py`.

- **std/animation.yev: complete by the criteria above; partial
  against the full spec Animation engine.** Named gaps: no
  frame loop/clock or window backend (time is explicit by
  design), no reverse playback (negative playbackRate), no
  completion callbacks (closures cannot be stored), no
  keyframe offsets/fill modes as a WAAPI `KeyframeEffect`
  object, colour interpolation is OKLab only (no HSL/HSV/LCH
  hue paths).
- **std/accessibility.yev: complete by the criteria above;
  partial against the full spec Accessibility engine.** Named
  gaps: no OS accessibility bridge (no window/screen reader in
  this layer), no expanded/pressed/current/busy/invalid/
  required/readonly states or value-range (min/max/now) fields
  (the node struct is unchanged for compatibility), no APCA
  (WCAG 3 draft) contrast, descriptions are English-only,
  audit is structural (it cannot judge label quality or
  reading-order semantics).
- **std/localization.yev: complete by the criteria above;
  partial against full CLDR/ICU.** Named gaps: fractional
  plural operands (counts are Int), ordinals beyond en/fr,
  month/weekday names beyond ar/en, compact suffixes beyond
  ar/en, MessageFormat offset/number/date argument types and
  choice format, no time-zone database or calendar systems
  beyond Gregorian, bidi class tables are range-based (see the
  unit header), digit-set deviations noted above.

These three units are complete **by the scoped criteria in
this document** and verified against external references. They
do not make the spec's Animation/Accessibility/Localization
engines complete in the documents' full sense, and all other
engines/libraries are unchanged this wave, still partial.
Total std units: 77 (unchanged; no new units added).
