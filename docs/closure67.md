# Closure batch 67 — compiler/self-host, Studio language option

Base `53191db`, 118 std units (no new), no push until ارفع, no app sent.
Phone: تطبيق خارجي works; new paths host-proven only.
Priority (Ibrahim): full compiler in YEV itself — "كل حاجه بلغتنا";
Studio language selectable English/Arabic, not Arabic only.

- **A compiler/self-host parity + Studio language:** overloaded/
  generic values in field/index assignment, callee selection by other
  args/expected return, nested generics `List<List<fn(Int)->Int>>`,
  closure/block tails, variant payloads — fn-type mangling (`->` in
  names) and byte-scan angle counting fixed in parser/checker/compiler;
  `super.method` value clean E102; variadic trait/actor signatures
  clean E205; checker closure-return inference. **Fixed point
  byte-identical** (22,453,768 B asm, SHA-256 679181d1…). **Studio:**
  العربية/English selector, persisted (`yev-studio-lang`), `?lang=`,
  `--lang en` / `YEV_STUDIO_LANG`, 166 symmetric keys, RTL/LTR,
  Arabic default. Detail: docs/closure67-a.md.
- **B libraries (geo/maps/location/proptest/random):** Payne–Hanek
  sin/cos in geo/maps/location (NaN past 1e15, sign flip fixed),
  deg_to_rad overflow, normalize_lon exact; random ln/sqrt/gamma
  hangs; proptest full-range shrink traps, negative cases reporting
  PASS, failure-DB `|`/newline loss (Arabic) percent-escaped.
  Detail: docs/closure67-b.md. Note: check_closure64_b geo probe
  expecting NaN superseded.
- **C graphics/text/UI:** selected-tab contrast 4.24:1→8.49:1 (AA),
  APCA exact compare, clickable avatar 48dp floor, Arabic
  Extended-C marks joining/NSM, exact Mn/Me/Mc + virama sets, bidi
  class corrections (semicolon, fractions, ET/CS/BN families),
  OKLab/gradient/shadow/resample/glyph exact rounding.
  Detail: docs/closure67-c.md.
- **D runtime/Android:** HardwareSessions restart order (location/
  playPcm/openMedia keep live session on failure), biometric
  single-delivery, biometric/NFC permission truth, px_to_dp clamp,
  Yiddish RTL, Java-reserved app-id + version-code cap refusals,
  AArch64 IDNA punycode decode validation. App copies re-synced.
  Detail: docs/closure67-d.md.

Verification merged sequentially: check_closure67_{a,b,c,d} 0
failures, cargo fmt --check clean, clippy `--release --all-targets
-D warnings` clean, cargo test --release 166/166.
Pre-existing: check_closure51_c 2, 50_c 1; deepen8-studio 126/127
(LSP rename, untouched); studio clippy 2 pre-existing in designer.rs.
Remainders: @derive(Ord/Hash) + fn param patterns (trait design);
overloaded values need syntactic expected fn type (parity);
formless-Arabic glyph fallback (font data); A64 IDNA non-ASCII
encoding (UTS #46 in std/net.yev covers); std capability mirrors;
no phone proof for new paths.
