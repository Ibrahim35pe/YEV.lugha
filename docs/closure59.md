# Closure batch 59 — language/library/engine quality

Base `1c9a21e`, 118 std units (no new), no push until ارفع, no app sent.
Phone: تطبيق خارجي works; new paths host-proven only.

- **A compiler:** nested variant patterns (`Option::Some(Option::Some(v))`,
  struct/literal/range payloads, nested if/while-let, let-else, pattern
  `guard let`) — payloads were binding-names only, now recursive
  `Vec<Pattern>` with guarded payload evaluation; complementary sibling
  inference (`Result::Ok(1) == Result::Err("e")`, generic enum
  constructors, phantom struct literals) merged across checker and YIR;
  method/associated/constructor values (`let f = p.get;`, `P::of`,
  `Option::Some`) with direct-call dispatch semantics. Named remainders
  + self-host parity in docs/closure59-a.md.
- **B libraries (7 audited + glob fuzz clean):** csv delimiter validity
  and numeric-field shapes (Arabic-Indic digits); datetime INT_MIN
  traps, ISO minute/comma fractions, age time-of-day; diff GNU
  no-newline split; ini greedy header/bracketed sections; math
  cosh/sinh(710), remainder -0, erf cancellation; sort invalid-UTF-8
  codepoints, NaN argsort order; zip invalid DOS dates, duplicates,
  local/central cross-check, 65535-entry archives.
- **C graphics/text/UI:** path-fill edge ink bias (diamond 3220→3200
  exact); ellipse true signed distance (outline 188.9→144.6px);
  Arabic Supplement/Extended-A joining and NSM/AN classes; animation
  step-start, huge-angle hang, sqrt/cbrt(inf); graphics3d length
  overflow/underflow; touch-target 44pt floor at small text scale.
- **D runtime/Android:** system dark/RTL change while running (batch58
  remainder) applied on genuine change only, manual/persisted choice
  preserved; light/night `YevTheme` pair instead of fixed dark theme;
  notification already-granted permission recording; a11y parse line
  caps; hardware-session null/permission honesty. App copies re-synced.

Verification merged sequentially: fresh release yevc,
check_closure59_{a,b,c,d} 0 failures, cargo fmt clean, clippy
`--all-targets -D warnings` clean, cargo test --release 161/161.
docs/std regenerated (118 units). Pre-existing on base:
check_closure51_c 2 failures, check_closure50_c 1.
