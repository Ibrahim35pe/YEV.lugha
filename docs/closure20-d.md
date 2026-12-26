# Closure batch 20 track D — stages 12-13

Branch `closure20-d` from `c18a24f` (118 units).
**No new std units** (118 before and after, asserted
by the check): every std addition was appended to an
existing unit — insertions only in std files (649
insertions, 0 deletions). Blocked items untouched:
`yev.net` runtime UTS #46/DNSSEC in the resolver,
`yev.device/media`. Device proof last; local commit
only, no push.

Verification: `scripts/check_closure20_d.py`
**92/92** (sequential, scratch under
`target/check-tmp`) with independent Python oracles
(RFC 9002 threshold arithmetic, RFC 4034 wildcard
label rules, cache-lifetime arithmetic, great-circle
crossing by 3-D plane normals — not the YEV formula,
`datetime.isocalendar`/`fromisocalendar`, ISO-BMFF
mvhd bytes via `struct`, quaternion axis-angle via
`math`, BLE AD bytes via `struct`) + outside-
developer example `examples/closure20_stage1213.yev`
importing all eight touched units together.
Regression: `check_closure19_d.sh` **78/78**.

## Closed remainders

- **QUIC** (`std/quic_live15.yev`, stays (3)): RFC
  9002 §6.1 loss detection — loss delay (9/8 of the
  larger of latest/smoothed RTT), packet-threshold
  (3) and time-threshold loss declaration (a packet
  at/beyond largest-acked is never declared lost
  here) — and §7.6 persistent congestion (duration
  = 3 × PTO; a loss span strictly exceeding it
  collapses cwnd). Still (3): live connection loop
  adopting these in `std/quic.yev` (additions-only
  forbids rewiring), ECN marking on a live socket
  (runtime surface).
- **DNS signing** (`std/dns_signing14.yev`): RRSIG
  wildcard state against an expanded owner (RFC
  4034 §3.1.3/§5.3.2 — Labels equal = exact, fewer =
  wildcard-expanded, more = malformed; literal
  wildcard owners and bad wire refused) plus
  reconstruction of the original wildcard owner
  (`*.example.com`, `*.` at the root). Still: alg
  16 Ed448 (no Ed448 signing primitive in std;
  X448 is key agreement), Kerberos stack for TKEY.
- **DNS resolver decision** (`std/dns_root15.yev`):
  cache-entry lifetime — remaining TTL floored at 0,
  fresh / stale-servable / past-window state, and
  the prefetch decision (background refresh once at
  most a tenth of the TTL remains; expired is the
  serve-stale path, not prefetch). DNSSEC
  validation in the resolver stays blocked.
- **maps** (stays (2)): great-circle intersection of
  two point+bearing paths (same great circle and
  ambiguous/antipodal crossings refused as NaN,
  verified against a plane-normal oracle) and the
  antipode. Remainder: tile fetch/render adapter +
  device proof only.
- **contacts_calendar** (stays (2)): ISO 8601 week
  dates both directions — date to [iso_year, week,
  weekday] (Thursday rule), weeks-in-ISO-year
  (52/53), and week-date back to calendar date
  (neighbouring calendar year results are the
  definition; week 53 of a 52-week year refused).
  Remainder: adapter read/write + device proof.
- **video** (stays (2)): moov/mvhd movie header
  (versions 0 and 1: timescale, duration units,
  exact duration_ms, 1904-epoch creation converted
  to Unix seconds, unset = -1; malformed/truncated/
  zero-timescale refused whole) and exact child-box
  tiling count for a top-level parent. Remainder:
  codec/player adapter + device proof only.
- **sensors** (stays (2)): delta rotation vector
  between orientations (axis × angle, radians,
  shortest arc, small-angle first-order form instead
  of dividing by ~0) and its exact inverse
  construction. Remainder: hardware adapter +
  device proof.
- **Android adapters** (`std/android_transport15.yev`,
  stays (2)): BLE 32-bit service UUID list AD
  0x04/0x05 encode (duplicates, out-of-range and
  >7 UUIDs refused — completes the 16/32/128 AD
  family) and whole-structure UUID32 count
  validation (length/type/tiling/duplicates).
  Remainder: real BluetoothGatt/hot-reload socket
  adapters + device proof only.

## Counter (unchanged, audited not inflated)

(1) complete in full here = **5** (collections,
time, data/json, localization, text). (2) logic
complete except adapter/device = **30 named**
(maps/contacts/video/sensors/Android re-verified
above; QUIC/DNS stay (3) with the remainders named
above, narrowed but not closed). Chapters complete
in the documents' full sense: **0/31**. Std units:
**118**. No stage 1-13 fully closed yet.
