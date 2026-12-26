# Closure batch 17 track D — stages 12-13 remainders

Branch `closure17-d` from `7d03e19` (118 units).
**No new std units** (118 before and after, asserted
by the check): every addition was appended to an
existing unit — `git diff` is insertions only, zero
deletions in existing files. Blocked items untouched:
`yev.net` runtime UTS #46/DNSSEC in the resolver,
`yev.device/media`. Device proof last; local commit
only, no push.

Verification: `scripts/check_closure17_d.py`
**72/72** with independent Python references (TLS 1.3
PSK binder recomputed via HKDF-Expand-Label/HMAC,
ECDSA P-256 verified with pure-Python curve arithmetic
over reconstructed RFC 4034 signed data, an RSA-2048
key generated in the check whose RRSIG verifies via
`pow()` PKCS#1 v1.5, DER/GSS bytes, Mercator math,
BYSETPOS set algebra, SegmentTimeline arithmetic, BLE
AD bytes) + outside-developer example
`examples/closure17_d.yev` importing all nine touched
units together. Regression: `check_closure16_d.py`
33/33, `cargo fmt --check` clean, `cargo test` pass
(113 in the final suite, exit 0).

## Closed remainders (appended to existing units)

- **QUIC** (`std/quic_live15.yev`): PSK resumption in
  the handshake messages — the batch-16 remainder.
  `quic17_psk_client_hello` extends a
  `quic_build_client_hello` base with
  psk_key_exchange_modes (psk_dhe_ke only, RFC 9001
  4.6), empty early_data when offered, and
  pre_shared_key last with a real binder
  (`tls_psk_binder` over the partial hello, age
  patched in first). Strict server parse (single
  identity, binder = suite hash length, extension
  last, psk_ke refused, duplicates malformed),
  constant-time binder verification, ServerHello
  selected_identity encode/parse, EncryptedExtensions
  early_data acceptance state. Still (3): the live
  connection loop in `std/quic.yev` adopting this
  (additions-only forbids rewiring
  `quic_client_tls_advance`/`quic_server_tls_advance`
  in a closure track), ECN marking on a live socket
  (runtime surface), HyStart++/CUBIC/BBR as the live
  default controller.
- **DNS signing** (`std/dns_signing14.yev`): RSA/ECDSA
  private-key zone signing, the named remainder.
  Alg 13 ECDSAP256SHA256 (key from caller scalar
  rejected outside [1,n-1], DNSKEY X||Y, RRSIG r||s
  fixed-width low-s) and alg 8 RSASHA256 (CRT
  components, modulus >= 2048 bits and verified
  p*q, RFC 3110 DNSKEY form incl. long-exponent
  encoding, PKCS#1 v1.5 signature), both over the
  shared canonical signed-data reconstruction with
  the Ed25519 signer's RRset discipline. Still:
  alg 14/16 (P-384/Ed448) — no such primitive in
  `std/crypto.yev`.
- **DNS transport** (`std/dns_root15.yev`): the loop
  schedule around root recursion — capped exponential
  per-query timeout with clamped caller jitter, total
  deadline derived from the query budget, EDNS UDP
  payload sizing (512/1232/4096) and TC/oversize
  TCP-fallback decision. Sockets stay the caller's.
- **DNS GSS** (`std/dns_update15.yev`): GSS-API token
  framing — InitialContextToken wrap/strict unwrap,
  Kerberos 5 / SPNEGO mechanism OIDs, DER definite
  lengths (indefinite/over-long refused), unknown
  mechanisms refused by name. Still: the Kerberos
  stack itself (KDC, ticket decryption, MIC) — not
  claimed.
- **maps** (stays (2)): MVT y transform (the
  asymmetric half batch 16 left), tile containment
  with world-edge clamping, tile centre (Mercator
  latitude midpoint). Remainder: platform adapter
  tile fetch/render + device proof only.
- **contacts_calendar** (stays (2)): BYSETPOS
  (RFC 5545) — the parser refused it whole; selection
  semantics + strict value-list parse now close.
  Remainder: adapter read/write + device proof only.
- **video** (stays (2)): DASH SegmentTimeline
  arithmetic (t/d/r entries, r=-1 bounded by next t
  or period end, segment count/start in timescale
  units, malformed timelines refused whole).
  Remainder: codec/player adapter + device proof only.
- **sensors** (stays (2)): Android SENSOR_DELAY_*
  presets, effective period clamped to the sensor's
  min/max delay, FIFO batching decision + achievable
  report latency. Remainder: hardware adapter +
  device proof only.
- **Android adapters** (`std/android_transport15.yev`,
  stays (2)): BLE manufacturer data (0xFF), 128-bit
  UUID lists (little-endian wire reversal), TX power
  AD, advertising/scan-response split decision
  (refuse whole, never truncate). Remainder: real
  BluetoothGatt/hot-reload socket adapters + device
  proof only.

## Counter (unchanged, audited not inflated)

(1) complete in full here = **5** (collections, time,
data/json, localization, text). (2) logic complete
except adapter/device = **29 named + Android = 30
named** (maps/contacts/video/sensors/Android
re-verified above; QUIC/DNS stay (3) with the
remainders named above, narrowed but not closed).
Chapters complete in the documents' full sense:
**0/31**. Std units: **118**. No stage 1-13 fully
closed yet.
