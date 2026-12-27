# Closure batch 31 track B — geo enumeration audit

Base `53ae557` (closure batch 30 merged), branch
`closure31-b`, worktree `~/workspace/yev-wt31b`.
No push. Blocked content untouched (`yev.net` runtime
UTS #46/DNSSEC, `yev.device`/`yev.media`, `selfhost/`).
Phone/device proof last, as ordered.

Counters, unchanged by this track: **118 std units,
5 libraries complete in full here, 30 complete except
deferred device proof, chapters 0/31 in the documents'
full sense, no stage 1–13 fully closed.** Geo is
enumerated in full below and stays **(3) partial**;
the verdict section says exactly why it is neither
(1) nor (2), by name. Definitions are those of
`docs/CLOSURE_PASS.md`: (1) every document item
implemented and tested here; (2) logic complete and
tested here, only platform adapter/device proof
deferred; (3) named remainders remain.

## What the documents actually require of geo

This is the load-bearing finding, verified by extracting
both PDFs (`YEV_Specification_Draft_0_2_AR.pdf`,
`YEV_Mobile_Extensions_Specification_0_1_AR.pdf`) and
searching every geo/location/maps mention: **the
documents name no geo API at all.** `yev.geo` appears
once, in §20.17, as a *future* specialized package that
may be added and must not enter the minimal standard
library until need is proven and API stability and
dependency/licensing/security policy are settled. Every
other geo-adjacent requirement is about the Location
and Maps engines and the `location.current` device
interface — components already classified (2) — not
about a geography library. The large `std/geo.yev`
surface (geodesics, UTM/UPS, GeoJSON/WKT, timezone and
geocoding decision layers) is therefore built beyond
the documents; part B of the table audits it anyway,
because a component cannot be promoted on a surface
nobody enumerated (the batch-30 audit's reason for
refusing geo).

## Enumeration (47 rows: 24 document + 23 built surface)

Status key: **here** = implemented and tested on this
machine; **device** = platform adapter / real-device
proof deferred to the phone stage; **external** = data
or service outside this repository, named, not faked;
**declared** = a stated policy/gate, not work owed in
code; **closed-31** = a closable-here gap this batch
found failing and closed with code + tests.

### A. Document requirements

| # | Requirement (source) | Evidence | Status |
|---|---|---|---|
| A1 | `yev.geo` may be added as a future specialized package (§20.17) | `std/geo.yev` exists (180 functions after this batch) | here |
| A2 | Not in the minimal stdlib until need is proven (§20.17) | No such proof is recorded in the documents or closure docs | declared |
| A3 | API stability settled before minimal-stdlib entry (§20.17) | No stability declaration exists for the geo API | declared |
| A4 | Dependency policy settled (§20.17) | Geo unit is self-contained YEV, no imports; policy itself unrecorded | declared |
| A5 | Licensing policy settled (§20.17) | No geo-specific licence/policy record (repo MIT default only) | declared |
| A6 | Security policy settled (§20.17) | Parsers refuse malformed input by name; policy itself unrecorded | declared |
| A7 | `location.current` device interface (§20.14) | `std/location.yev` decision model (`loc_pick_current`, fix validity/age/accuracy); real provider is the adapter's | device |
| A8 | Device interfaces subject to system permissions and user consent (§20.14) | Permission levels + coarse fuzzing enforced in the model (`loc_apply_permission`); OS prompt is the adapter's | device |
| A9 | Least privilege: declare location capability, request at a suitable time with an understandable reason, importing a unit grants nothing (§24.1) | Importing `std/geo.yev`/`std/location.yev` touches no device; declaration/request UX is platform work | device |
| A10 | Device Engine covers camera/location/sensors (ch. 18, P2) | Location engine exists as decision logic; hardware sessions are the device stage | device |
| A11 | Location Engine: current location (Mobile ch. 6) | As A7 | device |
| A12 | Location Engine: updates (Mobile ch. 6) | Delivery throttling/due logic (`loc_delivery_due`, `loc_should_deliver`); OS update stream is the adapter's | device |
| A13 | Location Engine: required accuracy (Mobile ch. 6) | Accuracy classes + request validation (`loc_accuracy_class`, `loc_request_check`) | here (logic) |
| A14 | Location Engine: geofencing where the platform allows (Mobile ch. 6) | Geofences with hysteresis/dwell (`loc_geofence_update`); OS geofence registration is the adapter's | device |
| A15 | Foreground/background location permissions separate, requested when needed (Mobile ch. 6) | `LOC_PERM_BACKGROUND` distinct, background request check (`loc_request_check_background`); OS prompts deferred | device |
| A16 | Maps Engine: display maps (Mobile ch. 6) | Camera/tile mathematics in `std/maps.yev`; rendering + tile source are the adapter's | device |
| A17 | Maps Engine: markers (Mobile ch. 6) | Marker model, clustering, nearest (`maps_add_marker`, `maps_cluster_sizes`) | here (logic) |
| A18 | Maps Engine: routes (Mobile ch. 6) | Route summaries/ETA/polyline codec in `std/maps.yev`; a routing/traffic service is not in this repo | external |
| A19 | Maps Engine: pick a location (Mobile ch. 6) | Pick decision logic (`maps_place_pick_decision`); picker UI is the adapter's | device |
| A20 | Maps may depend on an external provider and its keys/terms (Mobile ch. 6) | Tile-provider model requires attribution (`maps_tile_url`, `maps_map_is_valid`); provider account/keys/tiles are outside | external |
| A21 | `Location.current(options)` returns coordinates, accuracy, age, permission state (Mobile ch. 14) | Fix model carries all four (`LocFix`, `loc_age_ms`, permission result) | here (logic) |
| A22 | Capability type: location permission granted is a checkable condition (Mobile ch. 5) | Permission is an explicit checked input everywhere in `std/location.yev` | here (logic) |
| A23 | Protect location metadata per user settings (Mobile media engine) | Coarse-permission fuzzing degrades coordinates before the app sees them; media-file metadata handling is the media track | device |
| A24 | Device tests for location on a real device (Mobile testing) | Not done; phone stage last by order | device |

### B. Built geo surface (beyond the documents, audited anyway)

| # | Surface | Evidence | Status |
|---|---|---|---|
| B1 | Coordinates, haversine distance, bearing, destination, midpoint, path length, nearest, radius filter | `geo_haversine_km` … `geo_filter_radius`; spherical ~0.5% stated in the unit header | here |
| B2 | Bounding boxes: around/contains/of/union | `geo_bbox_around`, `geo_bbox_contains`; **antimeridian `of`/`union` were wrong** (170/−170 set → 340° box; union of a crossing box dropped its wrapped part, verified failing) → `geo_bbox_of_wrapped`, `geo_bbox_union_wrapped`, `geo_bbox_lon_width` | closed-31 |
| B3 | Centroids (planar + spherical), point-in-polygon/ring with antimeridian unwrapping | `geo_centroid`, `geo_spherical_centroid`, `geo_point_in_ring` | here |
| B4 | WGS84 Vincenty inverse/direct, non-convergence reported, never faked | `geo_geodesic_inverse/direct` | here |
| B5 | Karney geodesic inverse/direct incl. antipodal | `geo_karney_inverse/direct`, checked vs independent mpmath oracle in batch 10 | here |
| B6 | Geohash encode/decode/neighbours (pole reflection, antimeridian wrap) | `geo_geohash_*` | here |
| B7 | DMS formatting and coordinate/point parsing | `geo_format_dms`, `geo_parse_coord`, `geo_parse_point` | here |
| B8 | Great-circle extras: final bearing, cross/along-track, interpolation, closest-on-segment, intersection | `geo_cross_track_km` … `geo_great_circle_intersection` | here |
| B9 | Spherical polygon area/perimeter | `geo_polygon_area_km2`, `geo_polygon_perimeter_km` | here |
| B10 | Rhumb-line distance/bearing/destination | `geo_rhumb_*` | here |
| B11 | UTM forward/inverse with Norway/Svalbard zone exceptions, latitude range refused by name | `geo_utm_from_point`, `geo_point_from_utm` | here |
| B12 | UPS polar forward/inverse | `geo_ups_from_point`, `geo_point_from_ups` | here |
| B13 | GeoJSON Point/LineString/Polygon encode/parse, Feature wrap | `geo_geojson_parse`, `geo_geojson_feature` | here |
| B14 | GeoJSON Multi*/GeometryCollection/Feature/FeatureCollection, properties/id/foreign members + bbox preserved verbatim | `geo_geojson_parse_any` (batches 20/28) | here |
| B15 | GeoJSON altitude on every position (RFC 7946 §3.1.1) | Was bare-geometry only (`geo_geojson_parse_alt`); `parse_any` refused a third element for Multi*/Feature/Collection, verified failing → `geo_geojson_parse_any_alt` + `geo_geojson_geometry_set_alt`, altitudes parallel to `geo_geometry_set_all_points`, NaN where absent, properties/id/foreign still verbatim, >3 elements refused by name | closed-31 |
| B16 | WKT simple/EMPTY/Multi*/GeometryCollection, both MULTIPOINT spellings | `geo_wkt_parse_any` (batch 20) | here |
| B17 | WKT Z/M/ZM markers + EWKT `SRID=n;` (ISO 19125 / PostGIS) | Was refused (`POINT Z`, `SRID=4326;POINT` verified failing) → `geo_wkt_parse_any_dim` + `geo_wkt_geometry_set_dim`; attached `POINTZ` accepted, conflicting markers and wrong ordinate counts refused by name, SRID reported not applied | closed-31 |
| B18 | Contains/area/perimeter over geometry sets (holes, covers reading) | `geo_geometry_set_contains_point` etc. | here |
| B19 | Timezone: nautical Etc/GMT bands, nearest-anchor decision with ambiguity, candidates | `geo_timezone_decide` over embedded tzdb zone.tab anchors; heuristic labelled, not a probability | here |
| B20 | Timezone from boundary polygons | Decision logic complete (`geo_timezone_decide_polygons`); the polygon dataset (timezone-boundary-builder grade, megabytes) is the caller's | external |
| B21 | Forward/reverse geocoding | Decision logic complete (`geo_geocode`, `geo_reverse_geocode`); no gazetteer dataset or service is embedded or claimed | external |
| B22 | Related: location engine (fixes, permissions, geofences, delivery, GPX in/out) | `std/location.yev`, already a (2) component; audited here only as geo-adjacent | device |
| B23 | Related: maps engine (Mercator/tiles/camera/markers/clustering/polyline/offline/quadkey/MVT, Plus Codes incl. short-code recovery) | `std/maps.yev` + `std/maps_pluscode14.yev`, already a (2) component; tiles/rendering/provider external | external |

Not required by either document and not claimed, so
not remainders: MGRS/Maidenhead/S2/H3 grid systems,
ellipsoidal polygon area (spherical area is the stated
surface, B9), CRS-to-CRS transformation (a non-4326
SRID is reported by B17; transforming needs a CRS
registry — external, below).

## Gaps closed this batch (3, additions only)

All in `std/geo.yev`, no new std units, every earlier
parser keeps its documented refusals (the check script
asserts `geo_geojson_parse_any` still refuses altitude
and `geo_wkt_parse_any` still refuses `POINT Z`):

1. **GeoJSON altitude for the full type set** (B15):
   `geo_geojson_parse_any_alt` /
   `geo_geojson_geometry_set_alt` /
   `geo_geometry_set_all_points`. Altitudes align with
   positions flattened in document order; a 2-element
   position gets NaN, never 0; Feature properties
   containing a `"coordinates"` member are not mistaken
   for geometry coordinates and stay verbatim.
2. **WKT dimension + EWKT** (B17):
   `geo_wkt_parse_any_dim` / `geo_wkt_geometry_set_dim`.
   Z/M/ZM separated or attached, on outer type and/or
   collection members; measures preserved separately
   from altitudes; serializer refuses to invent a
   missing/NaN required ordinate (returns `""`).
3. **Antimeridian bounding boxes** (B2):
   `geo_bbox_of_wrapped` (largest-empty-gap arc),
   `geo_bbox_union_wrapped` (narrower covering arc,
   full-longitude union normalised), `geo_bbox_lon_width`.

## Remaining, by name

- **Device** (phone stage last): real location
  provider/GPS and update stream (A7, A11, A12),
  OS permission prompts incl. background (A8, A9,
  A15), OS geofence registration (A14), map rendering
  and pick-location UI (A16, A19), location-metadata
  handling in media files (A23), real-device location
  tests (A24). The location/maps decision logic behind
  all of these is complete and tested here.
- **External** (data/services, not faked): map tile
  provider, keys and terms (A20, B23); routing/traffic
  service (A18); timezone boundary-polygon dataset
  (B20); gazetteer dataset/service (B21); CRS registry
  and transforms for non-4326 SRIDs (B17).
- **Declared**: the §20.17 gates — proven need, API
  stability, dependency/licensing/security policy
  (A2–A6) are product/policy decisions no code here
  can close; GeoJSON positions with >3 elements are
  refused by name; the haversine family is spherical
  (~0.5%) with Vincenty/Karney as the ellipsoidal
  surface; anchor-based timezone choice is a labelled
  heuristic with an ambiguity flag, not boundary truth.
- **Blocked**: none inside geo. The blocked tracks
  (`yev.net` UTS #46/DNSSEC, `yev.device`/`yev.media`,
  self-host) were not attempted.
- **Closable here**: no remaining document requirement
  and no remaining named built-surface gap found by
  this enumeration. That is not completeness — see
  the verdict.

## Verdict: geo stays (3) partial; counter unchanged

Not (1): device and external items above are document
requirements (A14, A16, A18, A20, A24), so not every
document item is implemented and tested here.
Not (2): (2) allows only deferred platform-adapter /
device proof. Geo's remainders include external data
and services (timezone polygons, gazetteer, map
provider/tiles, routing, CRS registry) and the
unsettled §20.17 policy gates — exactly the blockers
the batch-30 audit named ("geo (data/services
external)"). Promoting geo by redefining (2) to absorb
external data would be inflation by redefinition and
is refused, as in batch 30. The location and maps
engines remain (2) components in their own right;
geo does not inherit their classification.

What would move geo honestly: settling the §20.17
gates as recorded policy, plus either embedding /
licensing the external datasets (timezone polygons,
gazetteer) and a tile/routing provider arrangement, or
a counter definition change made openly by Ibrahim —
then re-auditing. Device proof alone cannot do it.

## Verification

`scripts/check_closure31_b.py` builds one YEV program
against `std/geo.yev` and checks it against independent
Python oracles: `json` round-trip of altitude GeoJSON
(coordinates, properties, id), hand-computed WKT/EWKT
strings re-parsed, brute-force largest-gap and
arc-union bounding boxes over seeded random sets,
known geohash/haversine vectors, old-parser refusals
unchanged, and this document's enumeration/verdict
strings. Sequential; scratch under
`target/check-tmp/closure31-b`. Result reported with
the commit.
