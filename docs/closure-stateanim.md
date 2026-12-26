# Closure: State + Animation engines

Classification (Ibrahim's categories): **(2) complete except
device proof, for both engines.** Every document requirement
below is implemented and tested on this machine at the
decision/state layer. What remains is category (2) only:
real input components and process-death restore on a phone,
the device's own reduced-motion / battery-saver / thermal
signals feeding the policy, GPU/window presentation of the
animated values, and AArch64 execution (assembles cleanly
here; no device/emulator in this environment). No
closable-here remainder is left in category (3). Ibrahim
confirmed "كمل الكل" including these two previously
risk-blocked engines; device proof is last, as ordered.

Evidence: `scripts/check_closure_stateanim.py` — **146 REF
comparisons**: a Python model of the CSS Animations timing
model (direction × fill × position matrix), exact Float
snapshot encoding against `math.frexp`, snapshot/store
serialized bytes hashed against independently built Python
byte strings, transition reversing-shortening, policy table,
numeric regressions against `math.exp`/`math.sin`, an
outside-developer trial (Arabic store screen: store, price
text binding, snapshot across a simulated process death,
reduced-motion banner), and AArch64 emit +
`clang --target=aarch64-linux-gnu` assembly. Regressions:
`cargo test` 81/81, `check_engines5.py` PASS,
`check_engines6.py` PASS (77 REF, all-std coexistence).

## Requirements enumerated from the documents

Main spec: engine table (State: reactive state, computed
dependencies, selective update; Animation: motion,
transitions, time scheduling), §19.3 (state / computed /
binding for input components / event handlers; update only
the affected part; lifecycle tracking; do not retain
unneeded resources), §19.5 (fine-grained state updates, no
full-tree rebuild), §24.3 (reduced-motion settings), the
§19.3 example (`state count: Int`, `computed title: String`).
Mobile Extensions: §5.2 (screen + app state, data sources,
local / shared / derived state, unidirectional data flow,
bind state to UI preventing unnecessary updates), §5.4 (UI
transitions, component motion, 2D effects, GPU when needed,
respect reduced motion and power/thermal limits, degrade
quality under resource pressure), `App.saveState(key, value)`
(small non-secret restorable state), lifecycle save/restore.

### State (`std/state.yev`)

| # | Requirement | Surface | Evidence |
|---|---|---|---|
| 1 | Mutable state, computed, selective update | signals/computed/effects, three-state staleness, equality cutoff, batch, scopes, dispose (pre-existing, wave 6) | engines6 check; diamond/cutoff REF here |
| 2 | Typed cells incl. String computed over Int state (§19.3 example) | Float/String signals, computeds, effects in the **same graph** as Int: `state_signal_float/string`, `state_computed_float/string`, `state_effect_float/string`, get/peek/set/update per type, `state_value_kind`; wrong-type read = zero, write refused | cross-type title/total, cutoff incl. NaN→NaN no-op and String content cutoff, cross-type diamond one-generation |
| 3 | Binding for input components | `state_bind` / `_float` / `_string` (one-way), `state_bind_two_way*` (source wins at creation, equality no-op is the loop guard), dispose; text-field binding `state_bind_text_int/float` with error signal: invalid text sets error and leaves value, value writes rewrite text canonically unless text already parses to it ("007" not clobbered), strict parsers (trim, overflow-reject, no nan/inf) | binding sync/dispose, two-way both directions with empty pending queue, text valid/invalid/overflow/`1e2` REF |
| 4 | Local / shared / derived, unidirectional flow (Mobile 5.2) | local = scope/graph; derived = computed/selector/map (`state_map*`, `state_selector_float/string`, `state_watch_float/string`); shared = `StateStore`: named Int/Float/String cells, **dispatch-only mutation** (direct setters outside a reducer refused and counted, nested dispatch refused), one flush per dispatch, bounded action log, selector by name | store dispatch ×5 (subscriber runs once per dispatch), direct-set refusal, rejected action, log bound |
| 5 | Data sources; Empty/Loading states | `StateDataSource` over any typed cell: idle/loading/ready/error status + String error, generation token per load, stale completions/failures rejected, reset invalidates in-flight | stale token rejected, fresh completes, fail, reset-then-late rejected |
| 6 | Event handlers (§19.3) | `StateEventBus`: register/unregister, emit in registration order over a snapshot (mid-emit unregister/register semantics defined) | emit counts, handler removal |
| 7 | `App.saveState` + lifecycle restore | `state_snapshot` (live signals only; derived state re-evaluates), atomic validated batched restore, versioned serialization: Float exact as mantissa×2^exponent (subnormals, −0.0, inf, NaN), Strings length-prefixed raw bytes (newline/NUL/Arabic round-trip), strict parse (magic/trailing/duplicate/bad-kind rejected); named `state_store_snapshot/restore` survives graph rebuild (process death shape), counts as a dispatch | byte-exact hash vs Python-built format, `frexp` encoding REF, atomicity (disposed signal ⇒ nothing restored), rebuilt-graph restore |
| 8 | Lifecycle / no retained resources | dispose, scopes, cleanups, introspection (pre-existing) + `state_live_count`, `state_dispose_all`; self-dispose during a run no longer resurrects edges (defect below) | self-dispose regression, dispose-all counts |

### Animation (`std/animation.yev`)

| # | Requirement | Surface | Evidence |
|---|---|---|---|
| 1 | Motion, transitions, time scheduling (engine table) | easings/tweens/keyframes/sequences/groups/springs/bezier/steps/linear/OKLab (pre-existing, wave 5) + `AnimPlayer` (keyframe timeline through the full tween transport) + `AnimScheduler` (frame-paced, remainder carried, finished reported once by index) | player reverse/forward/seek, scheduler steps/pending/finished REF |
| 2 | Direction / fill (named remainder; CSS/WAAPI timing) | `ANIM_DIR_NORMAL/REVERSE/ALTERNATE/ALTERNATE_REVERSE`, `ANIM_FILL_NONE/FORWARDS/BACKWARDS/BOTH` (default BOTH = previous behaviour), end delay, fractional iterations (`anim_tween_set_iterations_milli`), negative/zero playback rate, finished event (`anim_tween_take_finished_event`, WAAPI onfinish), composite replace/add/accumulate, motion-path Bezier point, FLIP offset | 4×4 direction×fill matrix vs Python CSS model at 4 positions, 2.5-iteration alternate end, end-delay hold then fill-none, reverse playback, event exactly-once, legacy ping-pong = alternate |
| 3 | Transition (named remainder; Mobile 5.4 UI transitions) | `AnimTransition`: retarget from displayed value (no jump), CSS reversing shortening (duration ∝ distance covered), delay/easing, finish/cancel, int sampling | retarget/reverse/cancel REF vs hand-computed model |
| 4 | Reduced-motion policy (named remainder; §24.3, Mobile 5.4) | `AnimMotionPolicy`: FULL / REDUCED (end state instantly) / REDUCED_FADE (essential ≤200 ms, overshoot/bounce/elastic easings replaced with ease-out, repeats/stagger dropped); applied to tween, group, spring (snap / critically damped), transition | policy duration/easing table, applied tween/spring/transition REF |
| 5 | Power/thermal limits, quality degradation (Mobile 5.4) | power-saver + thermal levels → quality 0/1/2 and frame interval 16/33/50/100 ms; critical thermal stops non-essential animation; scheduler consumes the interval preserving total time | saver/serious/critical table, scheduler pacing under serious thermal |
| 6 | GPU / window presentation, device settings | **category (2)**: values are computed here; presenting them on a GPU/window and reading the OS reduced-motion/battery/thermal settings are device work | AArch64 assembly verified; no device proof claimed |

## Defects found by probing, fixed

- **State: self-disposing effect resurrected its dependency
  edges.** An effect that disposed itself during its run ended
  disposed but re-registered as a dependent of the signal it
  read (retained resources, §19.3) and its run was not
  counted. `state_run_observer` now detects disposal during
  the run, runs late-registered cleanups, and leaves the node
  detached.
- **State: snapshot parser poisoned by alternative tokens.**
  Trying `nan`/`-inf` before `inf` left the cursor error flag
  set, so any snapshot containing an infinity failed to parse
  once a further entry followed. A failed `expect` no longer
  poisons the cursor; callers decide.
- **Animation: `anim_exp` inaccurate beyond |x| ≈ 20**
  (exp(50) off 0.04%, exp(100) off 18%, exp(−50) off 14%),
  breaking `anim_damp` for large λ·dt. Replaced with range
  reduction (2^k · e^r, hi/lo ln2); now matches libm,
  overflow inf / underflow 0 / NaN preserved.
- **Animation: stiff spring diverged to NaN** (stiffness
  1e7 at 1 ms substeps). Substeps now adapt to
  √(k/m) + c/2m (h·rate ≤ 0.25, capped); the same spring
  stays bounded.
- **Animation: `anim_sin` of a large argument effectively
  hung** (subtractive range reduction, |x|/2π iterations).
  Reduction is arithmetic now; `anim_sin(1e6)` matches
  `math.sin` at milli precision.

## Design decisions

- **One heterogeneous graph**, not three parallel ones: a
  String computed reading an Int signal (the spec example)
  and one effect observing all types require shared
  dependency tracking. Node value kind is per-node; the Int
  API is unchanged.
- **Float equality** for the cutoff/setter no-op is
  `a == b || both NaN` (−0.0 == 0.0); **String equality** is
  by content. Snapshot encoding still preserves −0.0's sign.
- **Store mutation is dispatch-only by enforcement**, not
  convention: that is what "unidirectional" means here.
  Reducers validate before writing; a rejected action's
  writes stand (documented).
- **Snapshot stores signals only**; computeds/effects are
  derived. The serialized string is the `App.saveState`
  payload — where it persists (io/kv/secure storage) is the
  app's choice; secrets do not belong in it.
- **Fill default BOTH** preserves every existing tween's
  behaviour; direction defaults NORMAL, and legacy
  `ANIM_PINGPONG` remains the spelling of ALTERNATE when no
  direction is set. Underlying value for fill-none is
  `from_value` (there is no cascade here).
- **Reduced motion removes travel, not state change**: the
  end state always applies. Essential vs non-essential is
  the caller's declaration, as in platform guidance.
- Additions only: no existing function changed signature or
  semantics; `AnimTween`/`StateGraph` gained fields with
  constructor defaults (struct-literal construction outside
  the constructors would need the new fields — no such use
  exists in the repo).

## Honest limits

- Single-threaded graphs (unchanged): cross-thread state is
  channels/actors in the language, not shared graph mutation.
- Text-float parsing is decimal-arithmetic, not correctly
  rounded to the last ulp for long inputs (snapshot Float
  encoding *is* exact); `to_string(Float)` canonical text in
  float text binding is the runtime's 6-decimal form.
- Store action payloads are one Int (action + payload);
  richer payloads are modelled as several dispatches or
  cells, like struct fields.
- Scheduler/player/tween time is explicit (caller-driven),
  by design; vsync and the device frame clock are device
  proof.
- AArch64: assembly verified with clang, execution is
  device-blocked (category 2), as are real input components,
  process-death restore, OS motion/power/thermal signals and
  GPU presentation. No phone proof is claimed.
