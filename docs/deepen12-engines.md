# YEV deepen wave 12 — engines track (maps / contacts+calendar)

Standard (Ibrahim, sharpened 2026-12-25): each stage completes
its thing **entirely** against both specification documents
plus competitor parity — not a self-declared subset. This
wave enumerated all four candidate engines (video, maps,
sensors, contacts_calendar) and finished the two closest to
full enumeration closure: **maps** and **contacts_calendar**,
whose remaining work was well-defined standards (Web
Mercator/geodesy/GeoJSON/geohash; RFC 5545 RRULE/iCalendar,
RFC 6350 vCard) closable and independently verifiable here.
Video (subtitles, streaming ABR, codecs) and sensors (fusion
breadth across 13 types) are named next below, untouched.

Honest counter unchanged: **0 of 31 spec chapters and 0
engines/libraries are complete in the full sense of the two
documents**, because both engines below still lack their real
platform adapter and on-device proof. Decision/state/
computation-layer complete ≠ document complete.

Sources: Mobile Extensions 0.1 ch.6 engine table (Maps:
display/markers/routes/choose a location, external provider
and keys/terms noted; Contacts & Calendar: read/create/
choose items when allowed, limited choice instead of blanket
permission), §6.1–6.2 permission broker, §11.1 test types,
ch.14 proposed APIs; main Specification Draft 0.2 ch.18
(Media/Device engines), §19.2 MapView/Video components,
§20.14 yev.media/yev.device, §20.17 yev.video/yev.geo.
Competitor parity: Google Maps/MapKit/MapLibre (markers,
clustering, overlays, camera, tile providers, offline packs,
place picking, directions decisions); Android
ContactsContract/CalendarContract, iOS Contacts/EventKit
(limited access, calendars, attendees/RSVP, all-day, alarms),
RFC 5545, RFC 6350, RFC 7946.

Verification: `python3 scripts/check_deepen12_engines.py` —
**158 YEV checks + 19 independent Python reference
verifications** (spherical geodesy/bearing/destination/
rhumb/polygon-area via `math`, DMS, scale bar, US DST, and
7 RRULE expansions compared occurrence-for-occurrence
against python-dateutil), plus an outside-developer trial
(pick place → route summary → calendar event + reminder →
iCalendar export → parse back). Existing checks re-run in
this copy: `check_engines.py` 1,295 checks PASS,
`check_deepen10_engines.py` 156+40 PASS,
`check_deepen11_engines.py` 209+27 PASS, `cargo test`
78/78 PASS.

## Defects found by probing (all reproduced, then fixed)

Maps: a bbox ending at lon 180 did not contain a point at
180 (normalization to −180); zoom-0 tile neighbours listed
the tile itself (4 of them), zoom-1 duplicated; quadkey/
neighbours accepted zoom 23 past the declared max 22;
`maps_tile_lon(99, 2)` returned 8730°; distance from an
invalid point (lat 999) returned a plausible number; ETA
overflow-panicked on large distances and route totals could
overflow; `maps_normalize_lon(inf)` panicked on conversion,
`maps_ln(inf)` looped forever, `maps_exp(10000)` looped,
`maps_sin(1e20)` panicked; visible bbox with a negative
viewport was inverted-but-plausible and fractional zoom was
truncated (area overstated up to 2×); camera clamp
propagated NaN; a map with duplicate/invalid markers was
"valid"; clustering counted invalid markers; fit-zoom/
tile-count/simplify/point-segment accepted NaN/out-of-range
input silently.

Contacts/calendar: **occurrence expansion counted its
1000-cap from the first occurrence, so a daily event created
in 2020 had no occurrences and no conflicts in 2026**
(skip-ahead arithmetic now, cap counts returned);
monthly recurrence used truncating division (pre-epoch
wrong); email validation accepted `a..b@`, `a@-host`,
65-char local parts and quote characters; a title containing
CR injected forged iCalendar properties (`\r\nDTSTART:…`)
into exports; free slots accepted min_duration ≤ 0;
recurrence fields on one-off events were stored as garbage
for exporters to reproduce; no yearly recurrence existed.

## std/maps.yev — requirement enumeration (1,178 → 2,810 lines, 64 → 134 fns)

| Requirement | State |
|---|---|
| Display a map (ch.6, MapView §19.2): camera (centre/zoom/bearing/tilt, clamp, animation interpolation with shortest-arc bearing, framing a bbox, zoom-for-radius, scale bar), map types, gestures model, attribution required | met (decision layer) |
| Markers: add/remove/move/nearest/by-distance/in-bbox, duplicate refusal, grid clustering with centroid centres (antimeridian-safe) | met |
| Routes: steps validation/totals (saturating), mode speeds/ETA (overflow-safe), route summary + arrival, waypoints cap, encoded polyline encode/decode, path length, simplification, nearest point on path, cross/along-track | met |
| Choose a location: place-pick decision (permission states incl. limited/coarse, anchor radius), my-location layer decision | met |
| Provider reality (ch.6 note): tile-provider model (https template {z}/{x}/{y}/{s}, attribution, zoom range, TMS flip, embedded-key refusal, deterministic subdomain rotation), service decision (provider/key/connectivity → UNAVAILABLE before any request), offline estimate + pack lifecycle (planned/download/pause/complete/fail/expire, metered-connection policy) | met |
| Geodesy (yev.geo parity): haversine, initial/final bearing, destination, midpoint, interpolation, rhumb bearing/distance, Mercator tiles/quadkey/neighbours, metres-per-pixel (fractional zoom), fit-zoom, visible bbox | met |
| Overlays: polygon perimeter/spherical area/point-in-polygon (antimeridian), circles, polyline/polygon overlay style validation | met |
| Interchange: GeoJSON Point/LineString/Polygon export + coordinates parse with range validation (RFC 7946), geohash encode/decode (known vector u4pruydqqvj), decimal/DMS formatting | met |
| Explicit outcomes with names (ok/denied/unavailable/invalid/duplicate/not-found/too-large) | met |
| Real map rendering, tile fetching/caching, provider SDK + API key + terms compliance | **unmet (b)** — provider account/key + device |
| Directions/geocoding/places services (live traffic, search) | **unmet (b)** — external service; request decisions and result math are met |
| Device tests on a real phone (§11.1), incl. gestures/rendering | **unmet (b)** |

Remaining (a) closable-here: none known in this enumeration.

## std/contacts_calendar.yev — requirement enumeration (1,148 → 3,074 lines, 51 → 109 fns)

| Requirement | State |
|---|---|
| Read/create/choose contacts (ch.6): validated add (phone E.164-normalized, strict email), add/remove phone/email/tag with last-reachable guard, rename, merge, delete, search (name/email/tag/phone digits, favorites first), duplicate candidates by normalized name, favorites | met |
| Limited choice instead of blanket permission (ch.6): permission states, read-all vs write-only decisions, picker request/selection validation, visible-ids guarantee (limited sees exactly the picked ids) | met |
| Calendar events: add/delete, reminders (sorted/deduped), conflicts, free slots, busy minutes, duplicate-event candidates, all-day ranges/detection, calendar info (colour/visible/read-only) + writable decision, attendees + RSVP rules | met |
| Recurrence: daily/weekly/monthly/**yearly** with interval/count/until, end-of-month clamping (simple series), EXDATE exceptions, next occurrence, skip-ahead expansion years later | met |
| RFC 5545 RRULE: parse/format (FREQ/INTERVAL/COUNT/UNTIL/BYDAY incl. nth-weekday 2TU/-1FR/BYMONTHDAY incl. negative/BYMONTH/WKST=MO), expansion with RFC skip-invalid-dates semantics, COUNT-before-EXDATE; unsupported parts (BYHOUR/BYSETPOS/FREQ=HOURLY, COUNT+UNTIL) refused whole | met, verified vs python-dateutil |
| Interchange: vCard export (UID/N/FN/TEL/EMAIL/CATEGORIES, 75-octet UTF-8-safe folding) + parse (unfold, unescape, N fallback, tel: URIs, validation); iCalendar export (VCALENDAR/DTSTAMP/RRULE/VALARM/all-day DATE) + parse (DTSTART/DTEND/DURATION/EXDATE/TRIGGER, CR-injection-proof escaping) | met |
| Time: civil-date arithmetic, weekday, nth/last weekday of month, DST transition computation from stated rules (US/EU/southern hemisphere), annual dates with Feb-29 policy, age | met |
| Explicit error outcomes with names | met |
| Real address-book/calendar database read/write, system picker UI, sync accounts (CardDAV/CalDAV/Google/iCloud) | **unmet (b)** — platform adapter + accounts + device |
| IANA timezone database (which rule a named zone follows, history); TZID in iCalendar is refused honestly rather than guessed | **unmet (b)** — external data; rule computation is met |
| Device tests on a real phone (§11.1) | **unmet (b)** |

Remaining (a) closable-here: none known in this enumeration.

## Classification

Both engines: **decision/state/computation layer complete
against the enumeration above; partial in the documents'
full sense** until real platform adapters exist and pass
device tests on a real phone. No silent stubs remain in
these files; every refusal is named.

## Named next (untouched this wave)

- **std/video.yev** (785 lines): recording/playback model
  exists; missing against the documents + parity: subtitles/
  captions (explicit in ch.6), streaming (HLS/DASH manifests,
  ABR ladder selection, buffer health), quality selection,
  PiP/background playback decisions, DRM decision layer,
  thumbnail/storyboard planning. Real codec/encoder is (b).
- **std/sensors.yev** (973 lines): registry/subscriptions/
  filters/step/shake/light/pressure exist; missing: compass
  heading from accelerometer+magnetometer, rotation-vector/
  quaternion orientation, gyro integration/drift, batching
  (FIFO latency), wake-up/significant-motion/step-detector
  semantics, calibration-accuracy change events. Real sensor
  hardware is (b).

No other trees touched; nothing pushed.
