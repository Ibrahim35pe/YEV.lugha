# Closure batch 63 — language/library/engine quality

Base `426234e`, 118 std units (no new), no push until ارفع, no app sent.
Phone: تطبيق خارجي works; new paths host-proven only.

- **A language/compiler:** generic type aliases with bounds/where
  (transparent expansion, cycle/arity diagnostics), `for` pattern
  destructuring (exhaustive, E103 otherwise), `subst_type` Array arm,
  struct literals inside delimiters in conditions. Detail:
  docs/closure63-a.md.
- **B libraries (toml/yaml/xml/markdown/template/smtp):** Arabic/
  multi-byte byte-slice traps closed across all six (the remainder
  closure62-a named for std); YAML explicit core tags on quoted
  scalars; template checked arithmetic, exact Int sum, float //,%,
  negative exponents; SMTP SIZE saturation. Detail:
  docs/closure63-b.md.
- **C graphics/text/UI:** atan2 milli-degree accuracy, rotated/
  sheared fillRect analytic coverage, remaining bidi mirror
  families, Hangul extended jamo clusters; graphics3d sin fold,
  atan/atan2 extremes, vec angle, scaled inverse/decompose.
  Detail: docs/closure63-c.md.
- **D runtime/Android:** TalkBack AccessibilityNodeInfo API 21-29
  crash (obtain), hardware volume keys + gamepad A/B, complete
  configChanges set, BLE scan neverForLocation + capped legacy
  location for bluetooth-only apps. App copies re-synced. Detail:
  docs/closure63-d.md.

Verification merged sequentially: fresh release yevc,
check_closure63_{a,b,c,d} 0 failures, cargo fmt clean, clippy
--all-targets -D warnings clean, cargo test --release 164/164.
Pre-existing: check_closure51_c 2, 50_c 1.
Remainders: alias construction names underlying type, @derive
Ord/Hash absent, fn params not patterns, self-host parity for
batch-63 compiler items, float literal correct rounding,
formless-Arabic glyph fallback.
