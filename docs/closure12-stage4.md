# Closure batch 12 — track C, stage 4

Worktree `yev-closure12-c`, branch `closure12-stage4`,
from `6b55dcf` (closure batch 11 merged). Additions only,
local commit only, **no push**. Blocked tracks not
attempted: `yev.net` runtime UTS #46/DNSSEC, `yev.device`
/ `yev.media`. Phone/device proof remains last.

This batch closes the stage-4 items named for it:
inheritance pattern-matching downcast / RTTI / formatter
`init`, game binary replay (multi-track) + rotating-body
continuous time of impact, and the MQTT bridging
decision/execution layer. (Single-track binary replay
`YEVREPLAY2` and the game networking decision layer were
closed in batch 11 and are regression-verified by
`check_closure11_stage4`.)

Evidence: `scripts/check_closure12_stage4.py` **72/72** — exact-output inheritance program,
rejection diagnostics, formatter idempotence, rotating
TOI against an independent Python polygon-distance root
find, `YEVREPLAY3` encoded/decoded independently in
Python in both directions, bridge decision markers, live
forwarding between two YEV brokers, and reconnect +
queue flush against an independent Python MQTT 5.0 fake
remote broker that drops the bridge mid-run — plus the
outside trial `examples/closure12_stage4.yev`.
Regressions listed in the commit report.

Counters unchanged: complete here **5**, complete except
device proof **29+**, spec chapters **0/31**, std units
**103**, no stage fully closed.

## Inheritance (parser/checker/YIR/LSP/formatter)

- **Pattern-matching downcast.** Against a class
  scrutinee, `Dog(d)` / `Dog` tests the dynamic class
  and binds the value at the narrower type, and
  `Dog { breed, name, .. }` tests then binds the
  subclass's flattened fields (visibility checked as
  before). The target must be related to the static type
  (subclass, same, or ancestor), else E102 — the same
  rule as `downcast`. Works in `match`, `if let`,
  `let ... else` (the `Dog(d)` form), guards, or-patterns,
  nested tuple patterns, and through a borrowed scrutinee
  (bindings are `&Dog`). Field sub-pattern conditions run
  only inside the class-test branch, so a smaller sibling
  box is never read past its allocation. A **sealed**
  scrutinee is exhaustive when unguarded arms cover every
  direct subclass (a covered intermediate covers its
  subtree); otherwise E103 as before.
- **RTTI over the dynamic class**, selected by the hidden
  class id beside `class_name`/`class_parent_name`/
  `class_ancestors`: `class_depth(&v) -> Int`,
  `class_is_abstract` / `class_is_final` /
  `class_is_sealed(&v) -> Bool`, `class_fields(&v)`
  (`name:Type,...`, flattened root-to-leaf),
  `class_methods(&v)` (effective names, overrides once,
  properties by name), `class_traits(&v)` (implemented by
  the class or an ancestor), `class_subclasses(&v)`
  (direct, declaration order), and `class_metadata(&v)`
  (one `name=...;parent=...;depth=...;abstract=...;`
  `final=...;sealed=...;fields=...;methods=...;`
  `traits=...;subclasses=...` record). Non-class
  arguments are E102; the builtins are reserved, pure,
  and in LSP completions.
- **Formatter `init`.** `init(params) { ... }` is
  preserved as written (class and inherent impl, with
  visibility), idempotently, instead of printing the
  desugared `pub fn new(...) -> Self`. `pub init` in an
  inherent impl now parses (the modifier-follows check
  did not know `init`).

## Game (`std/game.yev`)

- **Rotating-body TOI.** `game_body_toi(a, b, dt)` finds
  the earliest contact of two oriented boxes under
  constant linear + angular velocity. Signed separation
  is the true Euclidean edge-to-edge distance when
  separated and minus SAT depth when overlapping; it is
  Lipschitz with constant the maximum relative
  surface-point speed, so interval subdivision with that
  bound cannot prune an interval containing contact —
  fast rotating bodies cannot tunnel, grazing contact
  included — and the crossing is refined by bisection.
  Returns hit, toi fraction/time, normal (a → b), contact
  point (average of closest corner-edge pairs, so a
  face-face contact lands at the face centre), depth and
  iteration count. Contact tolerance 1e-7 units.
- **CCD step.** `game_bodies_step_ccd(bodies, dt,
  gravity)` applies gravity once, then repeatedly
  advances to the earliest pairwise TOI and resolves
  that contact with the `game_body_step` impulse model
  (positional split, restitution, Coulomb friction), up
  to 8 contact events; any remainder beyond that is
  integrated with the discrete solver. Touching-and-
  separating contacts are stepped past, not recounted.
- **Multi-track binary replay `YEVREPLAY3`**: v2 layout
  plus a player-count byte (1–16) and one RLE track per
  player (`tracks[player][frame]`), for lockstep matches.
  Encode refuses mismatched track lengths / player counts
  (returns `""`); decode refuses bad magic/version/flags,
  truncation, trailing bytes, CRC mismatch, zero runs,
  run-sum mismatch, out-of-range axes and bad player
  counts by name. `game_replay_binary_info` (v2+v3 header
  + CRC), `game_replay_binary_frame_at` (one frame's
  inputs, walking runs without expanding the log) and
  `game_replay_binary_merge` (concatenate same-seed v2
  logs) complete the binary-replay surface.

## MQTT bridging (`std/mqtt_broker.yev`)

- **Decision layer (pure).** `MqttBridgeRule`:
  direction in (remote → local) / out / both, wildcard
  filter matched on the remainder after the source
  prefix, local/remote prefixes the remainder is
  re-rooted under, per-rule QoS cap, retain
  preserve/clear/set, enabled flag.
  `mqtt_bridge_validate` (id/host/port/rule shapes,
  duplicate rules, both-direction self-mapping loops),
  `mqtt_bridge_decide` / `mqtt_bridge_decide_all`
  (fan-out: one decision per matching rule) returning
  forward/drop with reason (`loop`, `hop-limit`,
  `no-rule`, `invalid`), destination topic, capped QoS,
  retain, and the updated origin path. Loop prevention:
  forwarded messages carry a `yev-bridge` user property
  listing crossed bridge ids; a bridge drops its own id
  or a path at `max_hops`. Subscription filters per rule
  and side are derived (`mqtt_bridge_subscription_filter`).
- **Execution layer.** `mqtt_bridge_run_n(config,
  max_forwarded, timeout_ms)` / `mqtt_bridge_serve`
  connect to both brokers as MQTT 5.0 clients
  (credentials, keep-alive, clean-start configurable),
  subscribe per rule with No Local + retain-as-published
  at the rule's QoS cap, forward with properties
  preserved (subscription identifiers and topic alias
  stripped, bridge path updated), queue QoS 1/2 forwards
  in a bounded per-side queue (drop-oldest, counted)
  while a side is down, reconnect with exponential
  backoff and resubscribe + flush, publish retained
  `$SYS/bridge/<id>/state` notifications (`1` online,
  will/`0` offline), and ping for keep-alive. Stats
  report forwarded in/out, loop/no-rule/invalid drops,
  queued/dropped-queue, and reconnects.

## Stage 4 remainders after this batch, by name

- SQLite: as in `docs/closure11-stage4.md` (FTS index
  DML, dbstat rows, subqueries/aggregates in
  CHECK/WHEN/trigger expressions, UTF-16, `-shm`
  wal-index, whole-image storage, complex-view OLD-row
  enumeration, INSERT OR / ON CONFLICT into views).
- MQTT: clustering (shared session/retained state
  between broker nodes — a bridge is not a cluster);
  enhanced authentication is a single configured method
  with a static challenge/expected response; bridge
  credentials are the same on both sides and the bridge
  client is plain TCP (TLS remote bridging would ride
  `mqtt5_connect_tls`, not wired here).
- Game: networking transport/NAT is application work
  over the decision layer; window/input hardware is
  device proof, last. CCD resolves at most 8 contact
  events per step before falling back to the discrete
  solver for the remainder.
- Server: WebSocket-over-TLS serving loop; HTTP/2
  server push from the router.
- Geo: timezone/geocoding data and services.
- Inheritance: self-host parity for pattern downcast /
  RTTI / formatter `init` (and the earlier reflection
  builtins); struct-pattern `let ... else` (use
  `Dog(d)`); compile-time reflection same-file limit;
  async/by-value/associated methods cannot be virtual;
  closed-world dispatch, no separately compiled vtable
  ABI; an abstract/sealed class `init` constructing
  itself is rejected. Multiple inheritance and container
  covariance absent by design (chapter 9).
