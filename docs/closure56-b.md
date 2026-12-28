# Closure 56-b — std libraries completeness/quality

Scope: 118 std units, audit areas deliberately different from
batches 48–55 (gfx/mobile_ui text; glob/ini/validation/url/
datetime/markdown; observability/animation/resource/audio/
vision/ai; websocket/zip/http/smtp/json; server/random/
testkit/proptest/graphics3d/ml; geo/regex_bytes/
bluetooth_nfc/video; csv/toml/yaml/xml/encoding/decimal/
diff/template/time/sort/text/localization/mqtt/math;
accessibility/collections/compiler_runtime/concurrent/
debugger/generator/hot_reload/state/sort_parallel/backoff).
Method: differential probes against Python oracles (datetime
weekday, pathlib `PurePosixPath` parent, slippy-map tile
edges) and the units' own documented contracts over
contacts_calendar, location, gpu, haptics, game, kv, core,
io, biometric, media_session, sensors and maps. Each
candidate was verified in code and by running it before any
fix. Additions only, no new units, no app, no push.

## Fixed (12 libraries)

1. **contacts_calendar** — `cc_event_add` subtracted
   `end - start` before the sane-range check, so an
   INT_MIN..INT_MAX event trapped instead of being refused
   (`-CC_ERR_BAD_TIME`); `cc_weekday` added 3 before
   reducing (trap at INT_MAX, weekday is 3);
   `cc_civil_from_days` trapped on its +719468 shift; a
   far-future occurrence window overflowed `n * step`.
   Range check first, reduce first, clamp/saturate.
2. **location** — GPX import accepted `<ele>999999</ele>`
   (a fix `loc_fix_is_valid` rejects, so re-export
   returned `""` — breaking the documented round-trip),
   junk after the elevation number (`12abc`), `<trkptfoo`
   as a track point, and `xlat=` as the lat attribute. All
   refused now; whitespace around the elevation is
   accepted. Also `loc_fix_decision` overflowed on an
   invalid current fix (a valid candidate now wins),
   `loc_format_micro_deg(INT_MIN)` trapped negating,
   `loc_age_ms`/`loc_next_due_ms` trapped at clock
   extremes, and infinite displacement / geofence radius
   passed validation.
3. **gpu** — `gpu_quality_step` multiplied a huge EMA by 5
   at quality 0 (the down-step needs quality > 0, so it
   trapped); `gpu_scaled_dimension` multiplied pixels by
   1000 (trap at INT_MAX, now exact divide-first);
   unknown tiers counted down from 999 and
   `gpu_tier_failed` shifted by a forged tier.
4. **haptics** — `hap_pattern_active_ms` did not saturate
   like `hap_pattern_total_ms`, total trapped downward
   (two INT_MIN durations), `hap_pattern_repeat`
   multiplied segments by INT_MAX, and deciding/playing
   at INT_MAX trapped on `now - last_play_ms` (fresh
   engine starts at -1000000) and `now + total`.
5. **game** — `game_rand_range(INT_MIN, INT_MAX)` trapped
   on `hi - lo`, and a 32-bit draw could never reach the
   upper part of a range wider than 2^32. Wider-than-half
   ranges use rejection on the raw draw (exactly uniform),
   other wide ranges the full 64-bit draw modulo width;
   the narrow-range sequence is unchanged (replays
   match). Healing at INT_MAX hp and score at INT_MAX
   trapped; a negative-radius circle invented overlap by
   squaring.
6. **kv** — `kv_int_strict_ok` blessed
   `"-9223372036854775808"` and long digit runs that
   `kv_parse_int_strict` then trapped on; the ok-check
   now range-checks and the parser accumulates
   negatively so INT_MIN parses. `kv_cache_expiry`
   computed `now + INT_MIN` for a no-expiry ttl.
7. **core** — a forged `Any` map whose keys outnumber its
   items trapped `any_map_get` (index out of bounds) and
   lied in `any_map_len`/`any_map_has`; paired entries
   only now.
8. **io** — `path_parent("//a")` gave `"/"` instead of
   the POSIX `"//"` root pathlib keeps
   (`PurePosixPath("//a").parent == "//"`); three or more
   separators still collapse to `"/"`.
9. **biometric** — token expiry and lockout trapped near
   INT_MAX instead of saturating; a token was spendable
   *before* it was issued (regressed/different clock) in
   consume/valid/live-count/remaining; remaining-ms
   multiplied far-future seconds by 1000.
10. **media_session** — the repeat-all cycle sum trapped
    on two INT_MAX durations even though no whole cycle
    can fit in the tick; progress could exceed 1000 or
    go negative for a forged position.
11. **sensors** — `sens_median3` silently returned a
    sample for NaN input instead of propagating NaN like
    `sens_median_of`.
12. **maps** — `maps_fit_zoom` doubled an INT_MAX padding
    and trapped instead of refusing the box.

## Audited, no defect found (documented semantics kept)

- **maps / sensors** — tile edges match the slippy-map
  reference (lon 180 → last column, -180 → 0, Mercator
  latitude limits → first/last row, pinned in the check
  probe); `sens_median_of` already propagates NaN.
- **location** — haversine/bearing/midpoint antimeridian
  handling, geofence certainty, delivery throttling and
  coarse fuzzing were already hardened; only the GPX
  import and clock-extreme paths above were open.
- **Remaining units**: examples and doc pages exist for
  118/118 (checked). This pass did not re-probe every
  protocol state machine behaviourally.

## Honest limits

- Saturation caps absurd clocks/durations at INT_MAX
  rather than rejecting them; a token issued at
  INT_MAX-10 expires at INT_MAX, and a far-future daily
  occurrence window beyond the representable range
  returns no occurrences instead of trapping.
  Monthly/yearly windows beyond ±4×10^12 minutes
  (~7.6 million years) return empty.
- `game_rand_range` for widths above 2^32 keeps modulo
  bias (negligible at 64-bit draws, as before at 32-bit);
  only coverage and the trap are fixed. The
  wider-than-half rejection path is exactly uniform.
- GPX elevation is bounded to the valid-fix altitude
  range (-1000..30000 m); a real track above 30 km is
  refused whole, matching `loc_fix_is_valid`.

## Verify

`python3 scripts/check_closure56_b.py` — static checks
plus a probe asserting every fix with exact output
(24 lines), 0 failures (yevc from `../yev/target/release`,
std imported from this worktree; the compiler is
unchanged in this track). The 12 touched units' examples
run clean. Existing suites, sequentially:
`tests/engines3/device_secure_test.yev` 377/377,
`tests/engines3/device_media_test.yev` 475/475,
`tests/deepen_pkg/deepen_pkg_test.yev` 197/197, and
`tests/packages2/packages2.yev` 119 passed / 1 failed —
the same single db-order failure on the untouched base
1fe6223 (verified in a pristine worktree), not from this
track.
