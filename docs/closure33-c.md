# Closure batch 33 track C — Game enumeration audit

Base `eb1518c` (closure batch 32 merged), branch
`closure33-c`, worktree `~/workspace/yev-wt33c`. No push.
Blocked content untouched (`yev.net` runtime UTS
#46/DNSSEC, `yev.device`/`yev.media`). Phone/device
proof last.

This is the per-component enumeration audit that
`docs/closure32-audit.md` named for Game: "(20.17):
never re-enumerated item-by-item since batch 16;
signaling/matchmaking is application work
(`closure28-d.md`), TURN sub-tails remain. Enumeration
audit first, promotion unknown."

Counter definitions (`docs/CLOSURE_PASS.md`): (1)
complete in full here — every document item implemented
and tested on this machine; (2) complete except
deferred device proof — logic complete and tested
here, only the platform adapter / phone proof deferred
to the last stage; (3) partial — named remainders
closable here remain. Before this batch: 118 std units,
5 libraries complete in full here,
31 complete except deferred device proof, chapters
0/31 in the documents'
full sense, Game in (3).

## What the documents actually require

Both PDFs were read in full for game content
(`YEV_Specification_Draft_0_2_AR.pdf`,
`YEV_Mobile_Extensions_Specification_0_1_AR.pdf`).
The Game surface is named in exactly these places:

- Spec 20.17 (future specialised packages): "`yev.ai`,
  `yev.ml`, `yev.game`, `yev.audio`, `yev.video`,
  `yev.geo`, `yev.vision`, `yev.server` and `yev.cloud`
  may be added. These packages do not enter the
  minimal standard library until proven need, API
  stability, and dependency, licensing and security
  policy are established." No type, function, physics,
  loop, format or protocol for `yev.game` is specified
  anywhere in either document.
- Spec ch. 20 intro: signatures are preliminary and
  need a firmer API specification before 1.0; every
  standard-library function must state its effect, its
  errors, its approximate cost and its permission
  requirements.
- Spec ch. 18: there is no Game engine row. The
  expectation note applies by analogy: naming a thing
  in the specification does not create it; it becomes
  YEV's own only after a defined API, implementation
  ownership, tests, documentation and independent
  maintenance.
- Spec 20.13 `yev.graphics` (Canvas … Scene, draw
  functions; 2D first, 3D a later stage), 20.14
  `yev.device`/`yev.media` (audio, camera, sensors,
  haptics, clipboard, share, notifications, biometrics,
  all under OS permissions and user consent) and 20.7
  `yev.net` are the named neighbours a game draws on.
- Mobile 1.4 out of scope: "creating a standalone
  game engine; graphics, audio and touch may be used
  in phone applications only." [declared]
- Mobile 5.4 Animation & Graphics Engine: UI
  transitions, component motion, 2D graphics and
  app-UI effects, GPU when needed; "not designed as a
  standalone game engine"; must respect reduced-motion
  settings and power/thermal limits and allow quality
  degradation under resource pressure.
- Mobile ch. 6 device engines (Audio, Sensors,
  Haptics …) with the permission broker: the hardware
  side of game input/feedback, adapter territory.

There is no other game requirement in either document:
no ECS, no physics model, no pathfinding, no replay
format, no netcode, no STUN/TURN/ICE is specified.
Sub-surfaces M16–M32 below are the reasonable content
of a 2D game core package — what `std/game.yev` has
grown since batch 16 — audited so the classification
is not assertion. M33–M38 name what is deliberately
not in the package and why.

## Enumeration (38 items)

Status: done = implemented and tested here; device =
logic/policy here, platform adapter or phone proof
deferred; governance = a policy decision for Ibrahim,
not code; declared = by design in the documents;
application = the game's own work, not the library's;
blocked = a track this batch must not attempt.

| # | Requirement (source) | Status | Evidence |
|---|---|---|---|
| M1 | `yev.game` may be added (20.17) | done | `std/game.yev`, 252 top-level functions, written in YEV, documented in `docs/std/game.md` (regenerated this batch; it was stale at 127) with a runnable example |
| M2 | Proven need before minimal-std entry (20.17) | governance | No recorded decision; the unit exists as a future package, not claimed minimal |
| M3 | API stability (20.17 + ch. 20 intro) | governance | Additions only this batch, no signature changed; the firmer pre-1.0 API specification is a document decision, not code |
| M4 | Dependency policy (20.17) | governance | Evidence: the unit imports only `std/hash.yev`, no external dependency; adopting the policy is the decision |
| M5 | Licensing policy (20.17) | governance | Repo is MIT; package-level licensing policy is the decision |
| M6 | Security policy (20.17) | governance | Evidence: fail-closed parsers/decoders, TURN MESSAGE-INTEGRITY + FINGERPRINT verification, token-checked hole punching; adopting the policy is the decision |
| M7 | Not in the minimal standard library until the gates (20.17) | declared | Honoured: Game is counted (3), never presented as minimal-std or finished |
| M8 | Effect/errors/cost/permissions stated (ch. 20 intro) | done | Unit header now states all four by surface (pure computation vs UDP socket; fail-closed errors; linear/quadratic/grid costs; no file/device access), section comments state the rest, page regenerated |
| M9 | Defined API, ownership, tests, docs, maintenance (ch. 18 note, by analogy) | done | Stable additive API, this audit + check script, generated reference page; no engine claim made |
| M10 | No standalone game engine (mobile 1.4) | declared | Honoured: a 2D core library for applications; no editor, asset pipeline or engine runtime is claimed |
| M11 | Graphics/audio/touch in phone apps only (mobile 1.4) | device | Logic here; presentation, playback and touch capture are platform adapters, phone proof last |
| M12 | Not a game engine; reduced motion, power/thermal, quality degradation (mobile 5.4) | done | `std/animation.yev` motion policy + `std/gpu.yev` adaptive quality (both already (2)); real device signals are device proof |
| M13 | Graphics neighbour (20.13) | done | `std/gfx.yev` + `std/graphics3d.yev`, already (2); ASCII renderer in-unit for terminals/tests |
| M14 | Device/media neighbour (20.14) | blocked | `yev.device`/`yev.media` track, not attempted in this batch |
| M15 | Network neighbour (20.7) | blocked | Game uses UDP only; `yev.net` runtime UTS #46/DNSSEC untouched |
| M16 | World, entities, score, tick, deterministic PRNG | done | `GameWorld`/`game_spawn`/`game_step` family, ids never reused, xorshift64 seeded per world |
| M17 | Fixed-timestep loop decoupled from frame rate | done | `game_run`/`game_run_timed` existed; accumulator with interpolation alpha and spiral-of-death drop accounting added this batch (`game_fixed_step_*`) |
| M18 | Collision queries | done | AABB/circle/point overlap, colliding pairs, spatial-grid broadphase with identical output |
| M19 | Physics response | done | Penetration/resolve, swept AABB, OBB SAT, rigid bodies with angular impulse, distance joints, rotating-body TOI/CCD |
| M20 | NPC steering | done | Reynolds seek/flee/arrive/pursue/evade/wander + boids |
| M21 | Tilemap movement and visibility | done | Tile collision move (no tunnelling), grid raycast DDA, Bresenham line of sight |
| M22 | Pathfinding | done | A*, weighted A* with cost, flow field + direction, flood fill |
| M23 | Camera, easing, sprite animation, timers | done | Camera follow/deadzone/clamp, 11 easing curves, loop/once/pingpong animation, repeating timers |
| M24 | World persistence | done | `YEVGAME1` serialize/deserialize, structural + numeric validation, unique ids; floats quantized to 9 decimals (named) |
| M25 | ECS | done | Generational handles, typed stores, join; value access, promised `game_ecs_despawn_from`, 3-way join and without-query added this batch |
| M26 | Deterministic input state | done | Button bitmask + axes, pressed/just-pressed; just-released edge and rescaling axis deadzone added this batch; hardware capture is device |
| M27 | Replay logs | done | Text v1, binary v2, multi-track v3 (1–16 players), info/frame-at; v3 merge added this batch (v2 merge already existed) |
| M28 | Netplay decision layer | done | Lockstep with input delay, prediction/rollback, input checksums; simulated-state checksum added this batch (`game_world_checksum`) |
| M29 | UDP transport | done | Bind/connect/send/send-to/recv/close, undecodable datagrams reported, loopback-verified; WAN proof is device/external |
| M30 | STUN binding client | done | RFC 5389 request/parse, XOR-MAPPED-ADDRESS v4+v6, FINGERPRINT, retransmission schedule |
| M31 | TURN relay client | done | RFC 5766 allocate/refresh/permission/channel/send/data; IPv6 peer addresses on encode added this batch (responses already parsed IPv6) |
| M32 | UDP hole punching | done | Candidate cycling, token probes/acks, keepalive, simultaneous-open verified |
| M33 | Signaling / matchmaking | application | Exchanging candidates, tokens and opponents is the game's service, as named since batch 16; a hosted service is external |
| M34 | ICE agent | closable tail | Not present: no candidate gathering, connectivity checks, nomination or consent freshness; STUN/TURN/hole-punch are the pieces below it |
| M35 | TURN over TCP/TLS, alternate-server handling | closable tail | Named since `closure28-d.md`; UDP only, alternate-server reported as error only |
| M36 | Touch/gamepad/haptics/audio/GPU presentation, vsync pacing, real NAT types | device | Adapters and phone/WAN proof, last stage; frame pacing here is best-effort, not vsync (named in code) |
| M37 | Editor, scene/asset formats, asset pipeline | declared | Out of scope with the standalone engine (mobile 1.4); no document item requires them |
| M38 | Server authority / anti-cheat | application | A hosted-service design, not a library surface; the state checksum (M28) is the library's contribution |

## Sub-surface audit: gaps found and closed this batch

Additions only in `std/game.yev` (+16 functions,
236 → 252; three TURN call sites widened from IPv4-only
to IPv4-or-IPv6 peer encoding, signatures unchanged),
plus the header cost/permission statement (M8) and the
regenerated reference page:

1. **TURN peers were IPv4-only on encode** — the named
   limit in `closure28-d.md`: CreatePermission,
   ChannelBind and Send indications refused an IPv6
   peer while responses already parsed IPv6 XOR
   addresses. Closed: `game_parse_ipv6_groups`
   (`::` compression once, embedded IPv4 tail, zone
   ids refused), `game_turn_xor_ipv6` (address XOR
   cookie‖transaction-id), `game_turn_xor_address`
   dispatch; the three call sites use it. Verified
   against `ipaddress`-computed XOR bytes and a
   from-spec Python TURN server on loopback that
   independently decodes the IPv6 peers and verifies
   MESSAGE-INTEGRITY.
2. **The ECS header promised a function that did not
   exist** — "despawning removes the entity from every
   store the caller registers through
   `game_ecs_despawn_from`", and stores had no value
   access (callers indexed the parallel lists by hand)
   and no 3-way or exclusion query. Closed:
   `game_ecs_despawn_from` (first call despawns in the
   world, later calls still clean their store),
   `game_ecs_get`, `game_ecs_join3`, `game_ecs_without`.
3. **Replay merge existed for v2 only** — two
   multi-track v3 logs could not be concatenated,
   though v2 logs could. Closed:
   `game_replay_binary_merge_multi`, refusing seed or
   player-count mismatch and corruption by returning
   "".
4. **No fixed-timestep accumulator** — the loop
   helpers ran fixed steps or paced frames, but
   nothing decoupled simulation rate from frame rate
   with interpolation alpha and a spiral-of-death
   clamp. Closed: `GameFixedStep` /
   `game_fixed_step_new` / `game_fixed_step_advance`
   (dropped time counted, sub-step remainder kept).
5. **Netplay checksummed inputs, not state** — the gap
   `game_net_frame_checksum`'s own comment names ("a
   real game checksums its simulated state"). Closed:
   `game_world_checksum`, FNV-1a 32 over the serialized
   world (9-decimal float quantization, named; not
   cryptographic), the value a lockstep game supplies
   through `game_net_local_input_checksummed`.
6. **Input edges were asymmetric** — just-pressed
   with no just-released, and raw axes with no
   deadzone. Closed: `game_input_just_released`,
   `game_input_axis_deadzone` (rescaling, clamped,
   NaN reads 0), `game_input_apply_deadzone`.

Already present and credited, not rebuilt: the whole
M16–M32 surface above (world/physics/steering/tilemap/
pathfinding/camera/persistence/ECS/replay/lockstep/
UDP/STUN/TURN/hole-punch), each with its earlier
batch's verification.

Named sub-limits that remain, honestly: serialized
floats and the state checksum quantize to 9 decimals;
replay axes quantize to milli-units; ECS generations
wrap at 2^20 (a wrapped handle can alias), stores are
linear-lookup and swap-remove changes tail order;
joints are distance-only (no revolute/pin joint); the
lockstep session is two-player (the replay format
already carries 16 tracks); CCD resolves at most a
bounded number of contact events per step; A* is
4-directional (the weighted form cuts no corners);
rendering beyond ASCII lives in `std/gfx.yev`. None of
these is a document item; they are quality tails of
the same kind the (2) components carry. The tails
that do block promotion are M34/M35 plus governance.

## Remaining, by name

- **Governance (20.17 gates)**: proven need, API
  stability, dependency policy, licensing policy,
  security policy — decisions for Ibrahim, exactly as
  server/geo/vision/package are held at (3). Code
  alone cannot promote Game past these.
- **Closable here**: an ICE agent (M34); TURN over
  TCP/TLS and alternate-server handling (M35); a
  >2-player lockstep session to match the 16-track
  replay. Real code work, bounded, no external data —
  the next Game batch if wanted.
- **Device/external**: touch/gamepad capture, haptics,
  audio playback, GPU/window presentation, vsync frame
  pacing, WAN NAT behaviour, phone proof — last.
- **Application/external**: signaling/matchmaking
  service, server authority/anti-cheat, editor/assets.
- **Blocked**: `yev.device`/`yev.media` neighbours,
  `yev.net` runtime UTS #46/DNSSEC — untouched.
- **Declared**: no standalone game engine (mobile
  1.4/5.4); not minimal-std until the 20.17 gates.

## Classification verdict

Game stays **(3) partial**. It is not (1): the 20.17
gates are document items that cannot be completed on
this machine. It is not (2): (2) allows only deferred
device proof, and Game's remainders are governance
decisions plus named closable-here tails (ICE, TURN
TCP/TLS/alternate-server, >2-player session) — the
same reason server, geo and vision stayed (3) in
batch 31, with closable tails on top. Promoting it
now would redefine the counter; refused.

Counter after this batch: 118 std units (none added),
5 libraries complete in full here,
31 complete except deferred device proof, chapters
still 0/31, no stage
1–13 fully closed. This track does not edit the
counter documents; the recount belongs to the audit
track.

## Verification

`scripts/check_closure33_c.py`: enumeration/document
claims, symbol presence, 118 units, reference-page
function count, IPv6 parse accept/reject table and
XOR bytes against Python `ipaddress`, ECS
get/join3/without/despawn-from sequence, accumulator
steps/alpha/drop accounting, state checksum against
an independently built serialized world + FNV-1a,
input release/deadzone values, v3 replay merge and
its three refusals, TURN IPv6 permission/channel/send
live against a from-spec Python server that decodes
the peers and verifies MESSAGE-INTEGRITY, existing
example still runs. **47/47 passed.**
`cargo test --release` **148/148 passed** (no Rust
changed; the compiler is the relevant regression
surface for a std-unit change). No push.
