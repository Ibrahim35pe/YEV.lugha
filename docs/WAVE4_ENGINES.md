# Wave 4 engines: geo / game / server completion

Standard (Ibrahim, 2026-12-25): real completeness over breadth —
finish components to a defensible complete bar, nothing just for
show. This wave touches **three** units only (`std/geo.yev`,
`std/game.yev`, `std/server.yev`), chosen because each is a named
§20.17 specialised package (`yev.geo`, `yev.game`, `yev.server`)
whose remaining gaps are closable in pure YEV in this environment
and verifiable against independent references. No new std units.

## Where the criteria come from

- **Spec documents.** Draft 0.2 §20.17 names `yev.geo`,
  `yev.game`, `yev.server` among specialised packages admitted
  only after need, API stability, dependency policy, licence and
  security are proven; an engine counts as YEV's only with a
  defined API, ownership, tests, documentation and independent
  maintenance. The Network engine (§18) implies real HTTP wire
  behaviour. Hardware/window/GPU/platform parts cannot be
  completed here and are classified as gaps, not claimed.
- **Parity bar.** What a developer expects from the equivalent
  library in a competing ecosystem, scoped to what a pure-YEV,
  dependency-free, deterministic library can honestly be:
  GeographicLib/geopy + turf.js core for geo; the logic layer of
  a 2D game framework (macroquad/raylib-style entities, physics
  response, steering, tilemaps, camera, animation timing) for
  game; Express/Fastify + Go `net/http` core HTTP behaviour for
  server.
- **Every criterion is tested** in
  `tests/wave4_engines/engines4_test.yev` and
  `scripts/check_engines4.py`, which verifies results against
  independent Python references, published known vectors
  (Vincenty's Flinders Peak–Buninyong example, Wikipedia geohash
  vectors), and real TCP sockets driven by Python `http.client`
  and raw sockets, plus the outside-developer example
  `examples/geo_game_server.yev`.
- Additions only: existing APIs and behaviour are preserved.
  Deliberate wire changes, both documented in the unit header:
  chunked request bodies are now decoded instead of answered
  501; HEAD/OPTIONS are answered instead of 405, and 405 now
  carries an Allow header. Keep-alive is honoured only when
  the client explicitly sends `Connection: keep-alive`:
  close-by-default is preserved because existing clients read
  responses to EOF and there is no read timeout to break the
  deadlock a default-keep-alive server would create with them
  (found by the packages2 socket test during this wave).
- One pre-existing defect was found and fixed in geo (and in
  the copy of the same helper added to game): `geo_sin` flipped
  the sign when folding angles below -90 degrees, so e.g.
  cos(179°) came out positive. `std/maps.yev` contains the
  same latent pattern in `maps_sin`; its current callers only
  pass latitudes and latitude+90°, which never reach the bad
  branch, and maps was outside this wave's scope, so it is
  recorded here rather than silently changed.

## std/geo.yev — geodesy and geography

Pre-existing: spherical haversine distance, initial bearing,
destination, midpoint, path length, nearest/radius filter,
bounding boxes (antimeridian-aware), coordinate formatting,
planar centroid, point-in-polygon.

| Area | Criterion |
|---|---|
| Ellipsoid | WGS84 Vincenty inverse (distance + initial/final azimuth, explicit convergence flag) and direct (destination + final azimuth); non-convergence near antipodal points reported, never silently wrong |
| Encoding | Geohash encode/decode/bounds/8 neighbours, precision 1..12, invalid input rejected |
| Coordinates | DMS formatting with hemisphere, parsing of decimal and DMS text (validating) |
| Great circle | Final bearing, signed cross-track and along-track distance, slerp interpolation, point-to-segment distance, great-circle intersection |
| Polygon | Spherical area and perimeter, spherical (vector-mean) centroid correct across the antimeridian |
| Rhumb | Rhumb-line distance, bearing, destination |
| Robustness | NaN/invalid input yields NaN or a documented invalid result, never a crash or invented 0 |

## std/game.yev — 2D game core

Pre-existing: entities/world, deterministic PRNG, fixed-step
integration with gravity and wall bounce, AABB/circle overlap,
collision queries, nearest/radius, ASCII render, 4-directional
A*, Bresenham line of sight.

| Area | Criterion |
|---|---|
| Physics response | AABB penetration MTV, positional separation + impulse resolution with restitution and immovable walls (momentum/energy behaviour verified), swept AABB time-of-impact with hit normal (no tunnelling) |
| Steering | Vector helpers, seek/flee/arrive/pursue/evade/wander (deterministic), boids separation/alignment/cohesion |
| Tilemap | Axis-separated move-and-collide against a solid tile grid (platformer standard), DDA grid raycast with distance/cell/normal |
| Pathfinding | Weighted 8-directional A* over per-cell costs with corner-cut prevention, BFS flow-field distances + flow direction, flood-fill region |
| Camera | World↔screen transforms with zoom, follow with deadzone and smoothing, clamp to world bounds |
| Timing | Easing functions (quad/cubic/quart/sine/bounce/back, in/out/in-out), sprite animation frame timing (loop/once/ping-pong), countdown timer/cooldown |
| Persistence | Whole-world text serialisation with a validating parser (round-trip exact for the stored fields) |
| Broadphase | Spatial-grid collision pairs identical to the brute-force pairs |
| Robustness | Degenerate input (zero sizes, empty world, invalid grid) never crashes |

## std/server.yev — HTTP server

Pre-existing: routing with `:param`/`*`, middleware, request
parsing with size limits, redirect/cookie/ETag/conditional/CORS,
single-range responses, sequential socket serving.

| Area | Criterion |
|---|---|
| Wire | Chunked request bodies decoded (extensions, trailers, size limits, malformed → 400); chunked response formatting; Keep-alive when the client explicitly sends `Connection: keep-alive` (close remains the default, preserving prior behaviour for read-to-EOF clients), with pipelined leftover handling and a per-connection request cap |
| Methods | HEAD answered from the GET handler with the body stripped on the wire; automatic OPTIONS; `Allow` header on 405 and OPTIONS |
| Request data | `application/x-www-form-urlencoded` fields (all values), query values (all), cookie parsing, Basic and Bearer auth parsing, URL encoding |
| Uploads | `multipart/form-data` parsing: text fields and file parts (name, filename, content type, bytes) |
| Static files | File serving with MIME table, index.html, percent-decoded path-traversal rejection, ETag/conditional and Range integration |
| Helpers | JSON string escaping, no-content/created responses, Server-Sent Events event formatting |
| Robustness | Malformed input yields 4xx or a documented empty result; header injection stays rejected |

## Classification after implementation

Verified by `scripts/check_engines4.py`: 248 checks in
`tests/wave4_engines/engines4_test.yev` (geo 71, game 111,
server 66), 31 REF values matched against independent Python
references and published vectors, 25 real-socket assertions,
the outside-developer example, and all-std coexistence
(74 modules). Related existing checks re-run green:
`check_engines.py`, `check_engines3.py`, `check_deep.py`,
`check_complete.py`, `tests/packages2/run_tests.py`,
`tests/deepen_pkg/run_all.py`, `tests/auto_pkg/run_all.py`.

- **std/geo.yev: complete by the criteria above; partial
  against the full spec §20.17 `yev.geo`.** Named gaps: no
  Karney-series geodesic (Vincenty non-convergence near
  antipodal points is reported, not solved), no map
  projections in this unit (Web Mercator tiles live in
  `std/maps.yev`; no UTM/transverse Mercator anywhere), no
  GeoJSON/WKT serialisation, no timezone or geocoding (those
  need data/services, not formulas).
- **std/game.yev: complete by the criteria above; partial
  against a full game engine.** Named gaps: no window, input,
  rendering, audio or asset pipeline in this unit (gfx/audio
  units are separate; there is still no real window/input
  backend in YEV), physics is AABB-only (no rotation, joints,
  or continuous solver; one resolve pass per call), no ECS,
  no networking/multiplayer, serialisation is text with
  9-decimal floats (exact only within that precision).
- **std/server.yev: complete by the criteria above; partial
  against the full spec Network/server engine.** Named gaps:
  sequential one-connection-at-a-time serving (no concurrency
  or async), no read timeout (an idle keep-alive or silent
  client blocks the server), no TLS in this unit, no HTTP/2,
  no gzip/content-encoding, no WebSocket upgrade handling
  here (`std/websocket.yev` is separate), keep-alive is
  opt-in per the compatibility note above, multi-range
  requests still get a full 200 as RFC 9110 permits.

These three units are complete **by the scoped criteria in
this document** and verified against external references and
real sockets. They do not make the spec's geo/game/server
engines complete in the documents' full sense, and all other
engines/libraries are unchanged this wave, still partial.
Total std units: 74 (unchanged; no new units added).
