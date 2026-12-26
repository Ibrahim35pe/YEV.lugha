# Closure batch 18 track E — stages 12-13 + language/compiler remainders

Branch `closure18-e` from `00f1775` (118 units).
**No new std units** (118 before and after, asserted
by the check): every std addition was appended to an
existing unit — insertions only in std files. The
only deletions are three checker lines restructured
to add the type-parameter arm beside the named-type
arm, same behaviour for named types. Blocked items
untouched: `yev.net` runtime UTS #46/DNSSEC in the
resolver, `yev.device/media`. Device proof last;
local commit only, no push.

Verification: `scripts/check_closure18_stage1213.py`
**79/79** (sequential, scratch under
`target/check-tmp`) with independent Python
references (ECDSA P-384 verified with pure-Python
curve arithmetic over reconstructed RFC 4034 signed
data, DS digest via hashlib, Mercator scale math,
BYHOUR/BYMINUTE/BYSECOND set algebra, ISO-BMFF box
bytes, BLE AD bytes, QUIC arithmetic) + outside-
developer example `examples/closure18_stage1213.yev`
importing all seven touched units together and
exercising the language change. Regression results
in the commit message / report.

## Closed remainders

- **Language/compiler** (`src/checker.rs`): operator
  dispatch through a generic trait bound — the
  closure17-e named remainder. Inside
  `fn f<T: Ops>(v: &T)`, `v + v`, `-v`, `v == w`
  and `acc += v` now mean the bound trait's
  `add`/`neg`/`eq` methods, exactly as the explicit
  method call already worked; `check_method`'s
  existing bound path validates the call and
  monomorphisation resolves the concrete
  implementation in YIR, so no new dispatch exists.
  Root cause of the first attempt failing:
  `resolve_type_clone_params` only resolves `Self`
  inside an impl, so the bound signature builder
  intercepts `Self`/`&Self` itself. Still refused
  (checked): operator on an unbounded `T`, and
  operator through `dyn Trait` (returning `Self`
  through dyn is unsized; that remainder stands).
  Index `get`/`set` through a bound and self-host
  parity for bound operators also remain named.
- **QUIC** (`std/quic_live15.yev`, stays (3)): ACK
  ECN counts built from received marks (RFC 9000
  13.4, bogus marks refused whole), CE congestion
  response factor (halve on new CE, RFC 9002
  7.3.2), live-default controller selection
  (BBR on >=1% loss or >=256 KiB BDP, CUBIC
  otherwise), HyStart++ delay exit test
  (RFC 9406), pacing token-bucket refill. Still
  (3): live connection loop adopting these in
  `std/quic.yev` (additions-only forbids rewiring),
  ECN marking on a live socket (runtime surface).
- **DNS signing** (`std/dns_signing14.yev`): alg 14
  ECDSAP384SHA384 zone signing (RFC 6605) — batch
  17 believed no P-384 primitive existed, but
  `std/crypto.yev` has had P-384 key derivation +
  RFC 6979 ECDSA-SHA384 since closure stage 6, so
  the key/RRSIG/DS trio closes exactly as alg 13
  did (scalar outside [1,n-1] refused, X||Y 96-byte
  DNSKEY, r||s 96-byte low-s signature, DS digest
  type 2/4 only). Still: alg 16 Ed448 — no Ed448
  signing primitive in std (X448 is key agreement)
  and none is claimed; Kerberos stack for TKEY.
- **maps** (stays (2)): quadkey decode (inverse of
  `maps_quadkey`), tile neighbours (x wraps at the
  antimeridian, y refuses beyond the poles), scale
  denominator. Remainder: tile fetch/render
  adapter + device proof only.
- **contacts_calendar** (stays (2)): BYHOUR/
  BYMINUTE/BYSECOND expansion (RFC 5545 cross
  product for one day, sorted, de-duplicated,
  leap second 60 allowed, empty lists refused
  because absent means "from DTSTART", which only
  the caller knows) + strict time-list parse.
  Remainder: adapter read/write + device proof.
- **video** (stays (2)): ISO-BMFF box header parse
  (32-bit size, largesize, size==0 to EOF, uuid
  extended type; truncated/oversized refused
  whole) and timeline index-at-time (inverse of
  `vid17_timeline_segment_start`). Remainder:
  codec/player adapter + device proof only.
- **sensors** (stays (2)): Android reporting-mode
  vocabulary, registration coherence (one-shot/
  special-trigger never batch, batched latency
  needs a FIFO, background one-shot needs wake-up),
  FIFO flush decision, wake-up-required decision.
  Remainder: hardware adapter + device proof.
- **Android adapters** (`std/android_transport15.yev`,
  stays (2)): BLE service data AD 0x16 encode/
  decode and scan-filter matching (UUID in 16-bit
  list or service data, name prefix, manufacturer
  company id; malformed AD never matches).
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
