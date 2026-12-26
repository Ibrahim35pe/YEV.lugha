# YEV closure stage 9 (2026-12-26, overnight, local only)

Scope from `docs/CLOSURE_PASS.md` stage 9 + `docs/DEEPEN9_WAVE.md`
named remainders: biometric/photo/media_session decision
engines, formatter, package manager, and std
encoding/hash/random/decimal/url/toml/xml/ini. Enumerated
against both documents: Mobile Extensions (Media & Photo
Engine, Biometric Auth Engine — OS interface, no raw
biometrics in the app, secure fallback path; Media Session
Engine 9.3) and Specification Draft 0.2 (chapter 15 packages,
chapter 20 standard library). Additions only; phone proof
last; nothing pushed.

Verification: `scripts/check_closure_stage9.py` — 66 checks
against independent references (Python
base64/quopri/hashlib/decimal/configparser/tomllib, math,
ElementTree) plus real `yevc` package flows and formatter
idempotence/semantics. Outside trial:
`examples/stage9_closure.yev`.

## What was closed here

- **biometric**: per-operation policies (strength, token TTL,
  credential-fallback permission) with text persistence
  (encode/decode, malformed refused whole), policy decision,
  AndroidX authenticator-set validity (WEAK cannot combine).
- **photo**: albums/favourites validated against the library
  (add/remove/prune/toggle), EXIF field model beyond
  orientation (GPS microdegrees, altitude, camera, exposure)
  with validation, DMS conversion, GPS refs, haversine
  distance.
- **media_session**: playback-rate pitch model
  (12·log2(speed) semitones, resample ratio), crossfade
  runner over logical time (equal-power gains), session
  persistence encode/decode (queue/position/modes; restores
  paused, never auto-plays).
- **formatter**: line wrapping — formatted lines over 100
  columns with a call/list bracket break one argument per
  line, recursively; idempotent and semantics-preserving in
  the check. Canonicalizations and comment relocation from
  deepen9 remain as declared.
- **package manager**: hyphen ranges (`1.2.3 - 2.3.4`,
  partial upper bounds widen like npm), `||` alternation,
  dist-tags (`latest`/`stable`/`beta`/`nightly` resolved
  against registry channels, local and HTTP), 
  `[workspace.dependencies]` inheritance
  (`{ workspace = true }`), `[dev-dependencies]` parsed and
  excluded from normal builds, optional dependencies gated
  by `[features] default`.
- **encoding**: base85, ascii85 (with `z`), quoted-printable
  encode/decode — byte-exact vs Python.
- **hash**: SHA-512/224, SHA-512/256 (own IVs), MD5
  (interoperability only), BLAKE2s (keyed, variable length)
  — vs hashlib. SHA-3/SHAKE/BLAKE2b already existed.
- **random**: seed-from-string (FNV-1a + splitmix finaliser),
  state export/import continuing the exact sequence, clone.
  Still not cryptographically secure.
- **decimal**: `decimal_exp`/`decimal_ln`/`decimal_log10`
  computed in decimal arithmetic (reduction + series, guard
  precision, one final rounding — exact vs Python decimal at
  30 digits), exact `decimal_fma`.
- **url**: DNS hostname validation (LDH labels, all-numeric
  TLD refused), WHATWG normalisation for special schemes
  (backslash as slash, IDNA host, default-port removal,
  non-ASCII percent-encoding).
- **toml**: TOML 1.1 `\xHH`/`\e` escapes and optional
  seconds (`07:32`), structured datetime parts, epoch
  seconds for offset datetimes, `toml_stringify_checked`
  refusing invalid builder-made datetime text.
- **xml**: namespace resolution (scoped xmlns, shadowing,
  default namespace for elements only, `{uri}local` expanded
  names, find by expanded name) and an XPath subset (`/`,
  `//`, `*`, `[@attr='v']`, `[n]`).
- **ini**: configparser options surface (custom delimiter,
  comment/inline-comment prefixes, allow-no-value, strict
  duplicates) and full Unicode key lower-casing.

## Classification

- **(1) complete here**: encoding, hash, random, decimal,
  url, toml, xml, ini remainders named in deepen9 are closed
  to the criteria above. (The units as a whole keep their
  previously declared limits: random is not cryptographic,
  MD5/SHA-1 interoperability-only, decimal finite-only with
  no negative zero, TOML integers fit Int, XML DTD entities
  rejected by design.)
- **(2) complete except device proof**: biometric, photo,
  media_session decision logic — remaining is OS adapters
  (prompt/keystore CryptoObject, gallery/picker, OS media
  session/route) and phone proof, deferred to the final
  phone stage.
- **(3) remainders closable here, named**: formatter
  canonicalizations (`if let`→`match`, interpolation→concat,
  `interface`→`trait`) and intra-expression comment
  placement; package manager multiple versions of one
  package in a single graph, target-specific dependencies,
  feature unification beyond default, Studio lockfile UI;
  hosted public registry remains external. Spec chapters
  remain 0/31 complete in the documents' full sense.
