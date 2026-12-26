# Closure batch 20, track B — stages 4–7 remainders

Worktree `yev-wt20b`, branch `closure20-b`, from
`c18a24f` (closure batch 19 merged). **No new std
units** (still 118). Additions only; existing entry
points keep their behaviour (the original GeoJSON/WKT
parsers still refuse Multi* by name, the painter scene
renderer still draws in insertion order,
`g3_render_depth` is the same core with a fresh buffer
and mesh colours). Local commit only, **no push**.
Blocked tracks not attempted: `yev.net` runtime
UTS #46/DNSSEC, `yev.device` / `yev.media`.
Phone/device proof remains last.

Evidence: `scripts/check_closure20_b.py` **57/57**,
sequential, scratch under `target/check-tmp`, with
Python `json` and a from-formula spherical area as the
geo references, from-spec Python STUN packets plus a
live Python STUN server on loopback (first request
dropped to prove retransmission), and pixel-channel
assertions for the renderer — plus the outside trial
`examples/closure20_b.yev`. `cargo test --release`
**125 passed, 0 failed**, `cargo fmt --check` clean,
`cargo clippy --release` 8 warnings, all pre-existing
(no Rust changed in this batch). Regressions,
sequential: `scripts/check_closure19_b.py` **194/194**,
`scripts/check_closure16_b.py` **73/73**,
`scripts/check_closure11_stage59.py` **36/36**.

Counters unchanged: complete here **5**, complete
except device proof **30 by name**, spec chapters
**0/31**, std units **118**, no stage fully closed.
This batch closes named remainders inside stages
4–7; it does not close a stage, and no component is
reclassified without the evidence below.

## Stage 4 — geo: complete GeoJSON / WKT geometry types

`std/geo.yev` previously parsed only Point /
LineString / Polygon (plus WKT EMPTY for those). Now
complete against RFC 7946 and ISO 19125:

- `geo_geojson_parse_any`: MultiPoint,
  MultiLineString, MultiPolygon, GeometryCollection
  (nestable), Feature (null geometry kept),
  FeatureCollection. Member lookup is top-level only,
  so a `"type"` inside properties cannot be mistaken
  for the geometry's type. Empty coordinates arrays
  parse as empty sets.
- `geo_wkt_parse_any`: MULTIPOINT (both spellings),
  MULTILINESTRING, MULTIPOLYGON, GEOMETRYCOLLECTION
  (nestable), and EMPTY for each multi/collection
  type.
- `GeoGeometrySet` preserves nesting (`sets` for
  collection members / a Feature's geometry / a
  FeatureCollection's features; `geometries` for
  Multi* parts) instead of flattening.
- Serializers both ways (`geo_geojson_geometry_set`,
  `geo_wkt_geometry_set`); Feature properties are not
  preserved on parse (geometry only, serializer emits
  `{}`) — named in the code, not silently implied.
  Positions must be exactly `[lon, lat]`; altitude is
  refused by name, consistent with the original parser.
- `geo_geometry_contains_point` /
  `geo_geometry_set_contains_point`: polygon holes
  (strictly inside a hole is out, hole boundary is
  in — the covers reading), line/point containment,
  antimeridian-unwrapped rings.
- `geo_geometry_area_km2` / set area (exterior minus
  holes) and perimeter (rings / line length).

Geo polygon/gazetteer *data* and services remain
external, as named in batch 19.

## Stage 4 — game: STUN Binding client (NAT discovery)

NAT traversal was named application work beside the
UDP transport. The discovery half is a wire protocol,
so it closes in `std/game.yev`: RFC 5389 Binding
request encoding, response parsing
(XOR-MAPPED-ADDRESS IPv4 and IPv6 with RFC 5952
compression, MAPPED-ADDRESS fallback, ERROR-CODE,
SOFTWARE), FINGERPRINT verification when present
(must be last), transaction-id matching, unknown
comprehension-required attributes refused by name,
comprehension-optional ignored, and
`game_stun_query` — retransmitting query over the
peer's existing UDP transport (an unconnected
transport is connected to the server for the query so
the kernel filters other senders, then disconnected;
recorded peer fields untouched). Verified against
from-spec packets (the RFC 5769 example addresses)
and a live loopback server that drops the first
request: the retransmission is byte-identical.

Still application work, named: TURN relay allocation,
hole-punch orchestration between two peers, and
matchmaking. STUN reports the mapped address; what
the game does with it is the game's.

## Stage 7 — graphics3d: shared-depth scene/graph, opacity

Named limits closed in `std/graphics3d.yev`:
`g3_scene_render` occluded by draw order,
`g3_graph_render` gave every node a fresh depth
buffer, and `G3Material.opacity` / roughness /
metalness were consumed by no scene renderer.

- `g3_scene_render_depth` / `g3_graph_render_depth`:
  one shared depth buffer across all meshes/nodes;
  opaque first (occlusion independent of insertion
  order, verified both orders give the identical
  centre pixel), then transparent meshes
  back-to-front by centroid distance, per-triangle
  back-to-front sorting inside a transparent mesh,
  alpha blending, depth test without depth write.
  Opacity 0 draws nothing.
- Material shading is Blinn-Phong
  (`g3_shade_blinn_phong`), so roughness, metalness,
  emissive and opacity all take effect.
- `g3_render_depth_into` /
  `g3_render_material_depth_into` expose the shared
  buffer; `g3_scene_render_depth_aa` is the 2x2
  supersampled variant. `g3_render_depth` and
  `g3_rasterize_triangle` delegate to the same core
  (legacy centre pixel and counts unchanged, checked);
  the painter entry points are untouched.

GPU/window presentation remains the device stage.

## Stage 7 — plugin sandbox audit hardening

The lexical sandbox audit now also refuses `assert` /
`assert_eq` / `assert_ne` (panics the host, like
`panic`) and `async` / `actor` / `await` (starts work
the call quota cannot bound, like `spawn`). Mentions
in comments/strings remain allowed; granted-permission
code is unaffected. Runtime isolation of plugin
source remains the named gap: handlers are host
functions, and this audit is load-time enforcement for
hosts that compile/run plugin source themselves.

## Audit notes (no code change, evidence only)

- SQLite FTS index DML (segment format), `-shm`
  wal-index live maintenance (shared-memory locking
  semantics; the writer still refuses when a live
  connection holds it), and whole-image storage stay
  as named in batch 19 — none is honestly closable
  here without inventing a format or racing a live
  connection.
- MQTT clustering and bridge PLUS binding
  auto-derivation (needs the TLS peer certificate
  surfaced through the mqtt5 connect callback),
  HTTP/2 0-RTT (never sent by design), registry
  hosted instance/accounts, JPEG
  SOF11/hierarchical/progressive-arithmetic (media
  track), contracts loop/invariant proving, and
  inheritance self-host parity / separately-compiled
  vtable ABI remain as named.

## Remainders after this batch, by name

- **Stage 4** — SQLite: FTS index DML, `-shm`
  wal-index, whole-image storage; snapshot view
  materialisation and the recursive-CTE row cap as
  named model limits. MQTT: clustering; bridge PLUS
  binding data operator-supplied. Game: TURN,
  hole-punch orchestration, matchmaking
  (application). Geo: polygon/gazetteer data and
  services (external); Feature properties not
  preserved by the geometry parser. Inheritance:
  self-host parity, separately-compiled vtable ABI.
- **Stage 5** — HTTP/2 0-RTT (never sent by design);
  self-host langtools parity tail, checker
  gradual-typing gaps, imported-body rechecking.
- **Stage 6** — SQLite `-shm` live maintenance;
  constant-time audit beyond fixed comparisons;
  Ed448 is TLS 1.3-only.
- **Stage 7** — registry hosted instance/accounts
  (external); JPEG SOF11/hierarchical/
  progressive-arithmetic (media track, untouched);
  plugin runtime isolation; contracts proving for
  loops/invariants (overflow unmodelled, runtime
  checks retained).
- Blocked, untouched: `yev.net` runtime UTS #46/DNSSEC,
  `yev.device` / `yev.media`. Phone/device proof last.
