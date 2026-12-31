# Closure batch 60 — language/library/engine quality

Base `77aac46`, 118 std units (no new), no push until ارفع, no app sent.
Phone: تطبيق خارجي works; new paths host-proven only.

- **A compiler:** bound builtin method values (`let f = xs.push;`,
  mutation visible in original), builtin function values (fixed-signature
  direct, polymorphic under expected fn type), async/owning-self method
  values, generic free fn under expected type, variadic binding clean
  diagnostic, `@must_use` follows bound values (E205 on discard).
  Remainders + self-host parity in docs/closure60-a.md.
- **B libraries (7 audited):** hash blake2 name spellings; x509 validity
  dates/offsets, IPv6 trap, IPv4 leading zeros, OID multi-byte first
  subidentifier; contracts codepoint length + Unicode blank (Arabic);
  files_share expiry saturation, Windows reserved names, share-link
  port/host validity; plugin npm range spaces/`v` prefix/empty `||`;
  android_decisions password IME suggestions, XML escaping, locale
  case/fallback; secure_files_adapter LDH authority labels.
- **C graphics/text/UI:** Wu AA line exact rational intercept (was 3px
  short); Arabic joining per ArabicShaping.txt whole block incl.
  Extended-B, U+0674 non-joining letter correction; bidi Extended-B
  AL/NSM, U+0600/0601 AN, Extended Arabic-Indic EN; graphics3d
  angle/project/quaternion at 1e±200 scales; MUI fling analytic tail
  under frame cap.
- **D runtime/Android:** a11y overlong-line copy before cap, allocation-
  free findByText, all TalkBack roots advertised; launcher marker on
  failed start; hardware-session guards (BT scan once, null NFC/sensor,
  location/audio/video validation); sensor wanted-mask, announcement
  drain, file-result gate, warm intent URI+route both delivered;
  SAF export name per-app instead of `yev-tasks.txt`. App copies
  re-synced.

Verification merged sequentially: fresh release yevc,
check_closure60_{a,b,c,d} 0 failures, cargo fmt clean, clippy
`--release --all-targets -D warnings` clean, cargo test --release
161/161. docs/std regenerated (118 units). Pre-existing on base:
check_closure51_c 2 failures, check_closure50_c 1.
