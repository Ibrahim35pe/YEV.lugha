# Closure batch 9 — per-stage remainders audit + earliest-stage closures

Worktree `closure9-stages` from `f900fce`, additions only,
no push, phone proof last. Blocked tracks were not
attempted: `yev.net` runtime UTS #46 / DNSSEC in the
resolver, and `yev.device` / `yev.media` (20.14) beyond
what earlier batches already closed.

Evidence: `scripts/check_closure9_stages.py` **34/34**
(Snyder UPS reference in Python, RFC 6455 masked frames
from a raw socket, from-spec MQTT 5 packets, YEVB1 file
hand-written from the v1 layout) plus the outside trial
`examples/closure9_stages.yev`. Regressions:
`check_closure_stage4` 98/98; `check_closure_stage2`
78/79 — the one failure is the Studio binary not built
in this fresh worktree (`studio/target/` absent), not a
code failure; the other 78 checks pass.

## Closed in this batch (earliest stages first)

- **Stage 2 — async generators** (`std/generator.yev`):
  `gen_async_range` (delay between yields),
  `gen_async_map` / `gen_async_filter` / `gen_async_take`,
  `gen_async_collect`, all over `Stream` with bounded
  backpressure and cancellation-token close. Thread-backed
  like every YEV generator (named, not a coroutine).
- **Stage 4 — geo** (`std/geo.yev`): WGS84 UPS forward /
  inverse (`geo_ups_from_point`, `geo_point_from_ups`,
  k0 = 0.994, false easting/northing 2,000,000 m);
  GeoJSON altitude (`geo_geojson_parse_alt` with per-point
  altitudes, NaN where absent, 4-element positions refused
  by name; `geo_geojson_point_alt`); WKT EMPTY
  (`geo_wkt_parse_empty`, `geo_wkt_empty`). The original
  parsers keep their documented refusals.
- **Stage 4 — game ECS** (`std/game.yev`): entity
  spawn/despawn with generation-checked handles (stale
  handles detectable after slot recycling), typed
  component stores (`game_ecs_set/has/remove`), and
  two-store join in insertion order. Linear lookup, named.
- **Stage 4 — server WebSocket loop** (`std/server.yev`):
  `server_serve_websocket_n` — HTTP upgrade handshake,
  long-lived frame loop, fragmentation reassembly,
  ping→pong, close echo, protocol-error close (1002),
  handler replies (`Option<String>`), message cap and
  read timeout.
- **Stage 4 — MQTT broker** (`std/mqtt_broker.yev`):
  `config.offline_queue_max` bounds the per-session
  offline queue (0 = unbounded as before; drop-oldest
  when full, named policy); persistence format **YEVB2**
  stores each retained/queued message's MQTT 5 properties
  (publish-context property block), and YEVB1 files still
  load with empty properties.

## Per-stage remaining, by name (after this batch)

Counters unchanged: (1) complete here **5**, (2) complete
except device proof **29+**, chapters **0/31**, std units
**103**, no stage fully closed. Phone/device proof is
last for every stage and is not repeated below.

- **Stage 1 (foundation + wave 1)** — blocked:
  `yev.net` runtime UTS #46/DNSSEC, `yev.device/media`.
  Closable here: self-host parity tail (pkg: unresolved
  for the checker), runtime libc/AArch64 without GC,
  Compiler/Runtime decision-layer execution tail.
- **Stage 2** — TLS: constant-time audit (not honestly
  closable here), 0-RTT never sent by design. JPEG:
  SOF11, hierarchical/differential frames, progressive
  arithmetic encoder. LSP: on-type formatting, code lens,
  receiver-type inference beyond annotations. Studio:
  nested canvas designer (undo/save/load/live preview),
  Android/iOS signing/build management. Actors:
  `brutal_kill` (threads cannot be killed in YEV; named
  language limit), panic ends the process.
- **Stage 3** — registry: public hosted instance,
  self-service accounts/2FA/OAuth/trusted publishing
  (external). vision: SIFT/descriptors, FFT matching.
  audio: MP3/AAC/FLAC codecs. ml: GPU, general autograd,
  ONNX, large-scale performance.
- **Stage 4** — SQLite: WITHOUT ROWID, virtual tables,
  INSTEAD OF triggers, subqueries/aggregates in
  CHECK/WHEN/trigger expressions, expression/partial
  index maintenance, auto/incremental vacuum, UTF-16
  databases, `-shm` wal-index for a live concurrent
  connection, whole-image-in-memory storage. MQTT:
  broker TLS listener, bridging/clustering, enhanced
  AUTH through the TLS wrapper, single configured
  enhanced-auth method. Geo: Karney geodesic (Vincenty
  near-antipodal non-convergence reported), timezone /
  geocoding data and services. Game: networking /
  multiplayer, continuous time-of-impact for rotating
  bodies, binary replay format. Server: TLS/HTTP2 stay
  the separate https/http2 units. Inheritance:
  pattern-matching downcast, general RTTI beyond
  name/parent/ancestors, compile-time reflection
  same-file limit, async/by-value/associated virtual
  methods, separately-compiled vtable ABI, formatter
  prints `init` desugared.
- **Stage 5** — HTTP/2: 0-RTT early data, background
  reader thread, handler-level extended CONNECT.
  Self-host: full langtools parity tail (see stage 1),
  checker gradual-typing gaps, imported-body rechecking.
- **Stage 6** — SQLite `-shm` live maintenance (as
  stage 4), TLS P-521/Ed448 certificates, AIA fetching
  over https, live OCSP responder / outbound OCSP
  requests, constant-time audit.
- **Stage 7** — registry external items (as stage 3);
  JPEG SOF11/hierarchical/progressive-arithmetic;
  resource true disk streaming; plugin source sandbox;
  contracts across files, actor/lazy contracts, static
  prover; test discovery in `yevc test`, real coverage.
- **Stage 8** — device: disk usage (needs a `statvfs`
  builtin that does not exist; not faked). cloud: TLS in
  that client, pooling/keep-alive, wider SigV4 signed
  headers. Debugger: methods/generic/async wrapping,
  steps inside match/closures/defer, set on parameters
  and struct fields, multithreaded event stream, remote
  debugging. LSP: cross-file hierarchy, pattern-binding
  hover types. Studio: nested designer, signing/build
  management, stop button for a running program. http:
  chunked request bodies in the persistent reader.
- **Stage 9** — formatter canonicalizations
  (`if let`→`match`, interpolation→concat,
  `interface`→`trait`), intra-expression comment
  placement; package manager multiple versions of one
  package in one graph, target-specific dependencies,
  feature unification beyond default, Studio lockfile UI.
- **Stage 10** — Android hardware sessions behind the
  decision layer, hot-reload transport, GLES3/Vulkan
  viewer, IME, exact-alarm decision, AAB splits, MOB
  §14 items. regex: true byte mode `(?-u)`, full case
  folding/locale, POSIX submatch-longest, more `\p`
  binary properties, worst-case search shape. dns:
  TSIG running-digest/TKEY, DNSSEC algorithms
  1/3/6/12 + DS digest 3, DoH over HTTP/2, live
  recursive resolver from the root. sort: parallel sort,
  NaN sign without float bitcast.
- **Stage 11** — regex full/locale case folding inside
  regex itself, `\b{start}` and other binary properties,
  POSIX submatch, search performance; DNS deprecated
  algorithms (as stage 10); runtime DNSSEC/NSS/
  getaddrinfo ordering/V6ONLY/Happy Eyeballs error
  aggregation (blocked track, not attempted); Android
  hardware sessions, IME, hot-reload, GLES/Vulkan, AAB.
- **Stages 12–13** — QUIC live 0-RTT/v2 binding in the
  connection state machine, pacing/HyStart/CUBIC-BBR,
  multi-connection server, ECN; DNS live authoritative
  server applying UPDATE/IXFR, TSIG/TKEY for UPDATE,
  root recursion; full IdnaMappingTable embedding
  (blocked track); Android JNI session binding, GATT,
  hot-reload transport, GLES3/Vulkan.
