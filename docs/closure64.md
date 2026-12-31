# Closure batch 64 — language/library/engine quality

Base `219b411`, 118 std units (no new), no push until ارفع, no app sent.
Phone: تطبيق خارجي works; new paths host-proven only.
Priority this batch (Ibrahim): compiler development/missing things,
self-host parity first.

- **A language/compiler + self-host parity:** alias construction/
  qualification/patterns (struct/enum/Option/Result/scalar/generic/
  class), exact decimal→Float16 literals (no double rounding),
  compile-time const evaluation (trapping const = E102 at origin,
  block/match bindings), Array generic inference. Self-host parser/
  checker/compiler brought to parity for generic aliases, for-patterns,
  delimited struct literals, alias construction/patterns, qualified/
  nested variant patterns, Float16 literals, const bindings/traps —
  16 parity probes through both compilers, stdout compared.
  Detail: docs/closure64-a.md.
- **B libraries (glob/encoding/json/decimal/geo/collections/hash):**
  Arabic byte-slice traps closed in five units, decimal quantize
  INT_MIN/MAX, geo exact fmod/atan2/inf honesty, WKT/GeoJSON invalid
  input refused. Collections/hash audited clean. Detail:
  docs/closure64-b.md.
- **C graphics/text/UI:** exact HSL/HSV rationals, U+0677 no longer
  shapes into a different letter, WCAG contrast thresholds on
  unrounded ratio, composition gaps, Indic/Tibetan/Myanmar mark
  tables (virama clusters), MUI min-wins-over-max, circle kappa.
  Detail: docs/closure64-c.md.
- **D runtime/Android:** locale honesty (crash dialog/TalkBack state
  Arabic only for Arabic locales), HardwareSessions permission truth
  (step detector, BLE connect, biometric strong, playPcm validate),
  background_location alone refused by name at generation/init,
  system-navigation keys, share-provider MIME list. App copies
  re-synced. Detail: docs/closure64-d.md.

Verification merged sequentially: fresh release yevc,
check_closure64_{a,b,c,d} 0 failures, cargo fmt clean, clippy
--release --all-targets -D warnings clean, cargo test --release
165/165. Pre-existing: check_closure51_c 2, 50_c 1.
Remainders: @derive Ord/Hash absent (trait-design decision), fn
params not patterns, bound method values rejected by self-host
compiler, joint exhaustiveness approximated in self-host, self-host
fixed point not re-verified (large-file compile slowness pre-existing;
no evidence of regression), formless-Arabic glyph fallback, geo
sin/cos past 1e15 NaN.
