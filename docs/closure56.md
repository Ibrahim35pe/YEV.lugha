# Closure batch 56 — language/library/engine quality

Base `1fe6223`, 118 std units (no new), no push until ارفع, no app sent.
Phone: تطبيق خارجي works; new paths host-proven only.

- **A compiler:** local functions now hoisted as guide claimed —
  sibling/mutual/forward/nested calls, local overloads by type,
  modifiers on locals, binding shadowing, contract companions.
  Self-host parity named remainder.
- **B libraries:** 12 units — contacts_calendar/location/GPX/gpu/
  haptics/game/kv/core/io/biometric/media_session/sensors/maps
  overflow traps, invalid-input acceptance, round-trip breaks fixed.
- **C graphics/text/UI:** drawImage alpha weight sum, draw_rect
  thickness clamp, bidi classes/W4/mirroring, grapheme clusters,
  CR/LF breaks; MUI padding/RTL align/menu/tooltip/tab heights;
  UI text containment, narrow slider, cluster-safe textfield.
- **D runtime/Android:** list_resize/push overflow heap corruption,
  realloc memcpy, AArch64 sleep EINTR-only, px_to_dp UB, sensor
  rate rebase, Java API guards min21, camera/provider/permission
  fixes, strings.xml apostrophe/backslash quoting.

Verification merged sequentially: fresh yevc, check_closure56_{a,b,c,d}
0 failures, cargo fmt clean, clippy `--all-targets -D warnings` clean,
cargo test --release 158/158.
