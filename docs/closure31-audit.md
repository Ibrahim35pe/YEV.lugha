# Closure batch 31 — enumeration audits, counter recount

Base `53ae557` (batch 30 merged). Four components
re-enumerated item-by-item against both spec documents
(the step `closure30-audit.md` said would move the
counter honestly). Blocked untouched: `yev.net` runtime
UTS #46/DNSSEC, `yev.device`/`yev.media`, self-host
content. Phone/device proof last. No push.

## Counter before → after, by name

- Before: 118 std units, **5 complete in full here**
  (collections, time, data/json, localization, text),
  **30 complete except deferred device proof**,
  chapters 0/31, no stage 1–13 fully closed.
- After: 118 units (no new), **5 complete in full**,
  **31 complete except deferred device proof** —
  **Graphics 3D promoted (3) → (2)** — chapters 0/31,
  no stage fully closed in documents' full sense.

## Tracks

- **A Graphics3D** (`closure31-a.md`, 47 items, 53/53):
  documents name it only in ch.18 engine row, 20.13,
  Rendering, M8, mobile 5.4/1.4. Five closable gaps
  closed (multi-light colour/point/spot, shadowed scene
  render, ortho/unproject/screen-ray, OBJ vt/vn full
  parse+export, scene/graph management; 163→184 fns).
  Remaining is GPU/window presentation + device
  signals/perf — deferred device proof, so (2) is
  genuine, not redefinition. Not (1).
- **B geo** (`closure31-b.md`, 47 rows, 68/68): no geo
  API in documents; `yev.geo` is a §20.17 future package
  behind 5 governance gates. Three gaps closed
  (GeoJSON altitude full type set, WKT Z/M/ZM + EWKT
  SRID, antimeridian bboxes; 180 fns). Stays (3):
  external data/services + unsettled gates are not
  device proof.
- **C vision** (`closure31-c.md`, 32 items, 30/30):
  `yev.vision` named once, §20.17 future package, 5
  gates; no vision engine/function list. Gaps closed
  (thumbnails, redact/pixelate, JPEG/PNG metadata
  strip, HOG; 148 fns). Stays (3): governance gates,
  trained models/OCR/face detection external, blocked
  device/media remainders.
- **D server** (`closure31-d.md`, S1–S10, 87/87):
  §20.17 future package + §17.3/ch.18/20.7/25 surfaces.
  Wire/resource gaps closed (request/header validation,
  TE/Expect/framing, gzip q, ETag weak/list, multi-range,
  addr/IPv6 bind, timeouts, stats/access log, graceful
  shutdown, CORS, rate limit, streaming, Date). Stays
  (3): named closable tails remain (TLS/concurrent
  shutdown+stats, slow-drip deadline, streaming TLS/h2,
  per-peer router limiting, auto Date) + governance.

Stage table unchanged from batch 30: stages
2,3,6,7,8,9,10,11,12,13 = 0 closable-here; stage 1
(4), stage 4 (1), stage 5 (1) all blocked self-host;
unblocked closable 0.

Verification merged sequentially: cargo test --release
148/148, fmt clean, clippy 10 pre-existing warnings,
checks a 53/53, b 68/68, c 30/30, d 87/87.
