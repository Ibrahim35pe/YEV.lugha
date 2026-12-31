# Closure batch 66 — compiler/self-host parity, fixed point

Base `1009b33`, 118 std units (no new), no push until ارفع, no app sent.
Phone: تطبيق خارجي works; new paths host-proven only.
Priority (Ibrahim): full compiler in YEV itself — "كل حاجه بلغتنا".

- **A self-host compiler/checker/parser parity + fixed point:**
  **fixed point byte-identical** — gen1 (Stage 0-built) and gen2
  (self-built) both compile `selfhost/compiler.yev` to the same
  22,293,052-byte assembly, SHA-256
  `1dc9b28b91908302362f7a892bbb25b01ecc8fedd61451f571a2461ea10cc1e0`,
  `cmp` identical, no source changed after the run. Overloaded
  bound/associated/free function values resolve by expected fn type
  in all three tools; trait/dyn/class-virtual/generic bound values
  probe-covered; actor handler bound values (ask/tell/stop/…);
  `@must_use` through callable values; variadic callable values
  rejected E102; checker fn-type alias callable; class-before-actor
  spawn field bug fixed. Detail: docs/closure66-a.md.
- **B libraries (math/ini/zip/maps/pluscode/location):** Payne–Hanek
  sin/cos/tan for huge arguments (was NaN past 1e17, wrong at
  1.4e17; now few-ulp to 1.8e308 vs Python), ini Unicode-whitespace
  trim/indent, zip Arabic-name slice trap + reserved names, maps
  exact fmod-360/atan2(inf,inf)/Arabic slice traps, pluscode
  infinite-loop normalize, location GPX trap. Detail:
  docs/closure66-b.md. Merge: check_closure65_b math expectation
  updated (sin(1e30) now a real value, not NaN).
- **C graphics/text/UI:** text coverage alpha exact, line AA pair,
  gradient exact fractions, odd-width circle stroke ring, blit
  centre sampling + smooth weight exactness, bidi mirroring pairs,
  SE-Asian/astral mark clusters, MUI aspect heights, clickable-icon
  48dp touch floor. Detail: docs/closure66-c.md.
- **D runtime/Android:** TalkBack findByText KMP (12.2s→linear),
  HardwareSessions failed-restart keeps live session, Bluetooth
  SCAN+CONNECT truth, numpad keys, int-overflow UB clamps,
  data_extraction_rules (D2D transfer exclusion), JNI
  pending-exception refusal, A64 IDNA reserved/malformed labels.
  App copies re-synced. Detail: docs/closure66-d.md.

Verification merged sequentially: check_closure66_{a,b,c,d} and
check_closure65_b 0 failures; fmt/clippy/cargo test in final commit
notes. Pre-existing: check_closure51_c 2, 50_c 1.
Remainders: overloaded-value resolution syntactic contexts;
formless-Arabic glyph fallback (font data); geo/maps/location sin
past 1e15 NaN; A64 IDNA non-ASCII; std BT-capability mirror;
no phone proof for new paths.
