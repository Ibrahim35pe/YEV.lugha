# Closure batch 19 track D — stages 12-13

Branch `closure19-d` from `d252129` (118 units).
**No new std units** (118 before and after, asserted
by the check): every std addition was appended to an
existing unit — insertions only in std files (550
insertions, 0 deletions). Blocked items untouched:
`yev.net` runtime UTS #46/DNSSEC in the resolver,
`yev.device/media`. Device proof last; local commit
only, no push.

Verification: `scripts/check_closure19_d.sh`
**78/78** (sequential, scratch under
`target/check-tmp`) with independent Python oracles
(RFC 9002 RTT/PTO arithmetic, RFC 1982 serial
differences, RFC 2308/8767 cache rules, spherical
rhumb destination via `math`, RFC 5545 duration
grammar, ISO-BMFF box bytes via `struct`, BLE AD
bytes + Core-spec parameter ranges) + outside-
developer example `examples/closure19_stage1213.yev`
importing all eight touched units together.
Regression: `check_closure18_stage1213.py` **79/79**.

## Closed remainders

- **QUIC** (`std/quic_live15.yev`, stays (3)): the
  RFC 9002 §5.3 RTT estimator (first sample,
  min tracking, ack-delay subtraction only after
  handshake confirmation and capped at
  max_ack_delay, never below min_rtt), PTO
  (§6.2.1: smoothed + max(4·var, 1 ms granularity)
  + max_ack_delay, doubled per expiry), and ACK
  Delay field decoding (RFC 9000 §19.3, exponent
  > 20 refused). Still (3): live connection loop
  adopting these in `std/quic.yev` (additions-only
  forbids rewiring), ECN marking on a live socket
  (runtime surface).
- **DNS signing** (`std/dns_signing14.yev`): RRSIG
  inception/expiration validity in RFC 4034 §3.1.5
  serial-number arithmetic (RFC 1982) — windows
  wrapping past 2^32 decide correctly, empty/
  backwards windows refused as malformed. Still:
  alg 16 Ed448 (no Ed448 signing primitive in std;
  X448 is key agreement), Kerberos stack for TKEY.
- **DNS resolver decision** (`std/dns_root15.yev`):
  RFC 2308 negative-cache TTL (min of SOA TTL and
  SOA MINIMUM, caller cap) and the RFC 8767
  serve-stale decision (only inside the stale
  window, only on upstream failure or ≥1800 ms
  client wait; fresh data is not stale). DNSSEC
  validation in the resolver stays blocked.
- **maps** (stays (2)): rhumb-line destination —
  the inverse of the existing rhumb bearing/
  distance pair, with pole-crossing reflection and
  the q-factor limit on east-west rhumbs.
  Remainder: tile fetch/render adapter + device
  proof only.
- **contacts_calendar** (stays (2)): exact RFC 5545
  dur-value in seconds (strict grammar: weeks
  alone, components in order, none repeated, bare
  `P`/`T` refused — the existing minute parser
  rounds seconds up for reminders and stays) plus
  canonical duration formatting that round-trips.
  Remainder: adapter read/write + device proof.
- **video** (stays (2)): whole-file top-level box
  walk over `vid18_box_header` (trailing garbage
  refused whole, never a partial count) and ftyp
  major/compatible brand support. Remainder:
  codec/player adapter + device proof only.
- **sensors** (stays (2)): step-counter delta with
  reboot detection (a decrease is steps since
  boot, not a negative delta) and the event gate
  (accuracy floor incl. Android −1 no-contact,
  stale/future timestamps dropped). Remainder:
  hardware adapter + device proof.
- **Android adapters** (`std/android_transport15.yev`,
  stays (2)): BLE 16-bit service UUID list AD
  0x02/0x03 encode (duplicates and >14 UUIDs
  refused), connection-parameter validity (Core
  spec ranges + supervision timeout must exceed
  twice the effective interval), scan window/
  interval validity. Remainder: real
  BluetoothGatt/hot-reload socket adapters +
  device proof only.

## Counter (unchanged, audited not inflated)

(1) complete in full here = **5** (collections,
time, data/json, localization, text). (2) logic
complete except adapter/device = **30 named**
(maps/contacts/video/sensors/Android re-verified
above; QUIC/DNS stay (3) with the remainders named
above, narrowed but not closed). Chapters complete
in the documents' full sense: **0/31**. Std units:
**118**. No stage 1-13 fully closed yet.
