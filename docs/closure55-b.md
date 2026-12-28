# Closure 55-b — std libraries completeness/quality

Scope: 118 std units, audit areas deliberately different from
batches 48–54 (gfx/mobile_ui text; glob/ini/validation/url/
datetime/markdown; observability/animation/resource/audio/
vision/ai; websocket/zip/http/smtp/json; server/random/
testkit/proptest/graphics3d/ml; geo/regex_bytes/
bluetooth_nfc/video; csv/toml/yaml/xml/encoding/decimal/
diff/template/time/sort/text/localization/mqtt/math).
Method: differential probes against Python oracles (range,
saturating product, heapq/LRU order) and the units' own
documented contracts over accessibility, collections,
compiler_runtime, concurrent, debugger, generator,
hot_reload, navigation, state, sort_parallel, data and the
retry-backoff family. Each candidate was verified in code
and by running it before any fix. Additions only, no new
units, no app, no push.

## Fixed (13 libraries + 1 stale test)

1. **accessibility** — `a11y_scrub_text` computed its
   lowercase search view once per key, so after the first
   replacement the indices no longer matched the rebuilt
   text: `password=longsecretvalue password=secondsecret`
   scrubbed only the first secret and would have spoken
   the second. A 16-round cap also leaked the 17th
   occurrence, and `Authorization: Bearer <token>`
   scrubbed only the word "Bearer", leaving the token.
   The view is recomputed after every replacement, the
   cap is gone (search always advances), and the
   credential after a Bearer/Basic scheme word (4+
   characters, so "bearer of news" is untouched) is
   scrubbed first.
2. **collections** — `collections_mul_saturating(INT_MIN, 1)`
   trapped: its guard divided `INT_MIN` by `-1`. So
   `list_product_int([INT_MIN, 1])` died while
   `[1, INT_MIN]` worked. The exact case returns early;
   saturation results are unchanged.
3. **compiler_runtime** — `crt_cancel_subtree` capped
   propagation at 64 rounds, so a 100-deep chain listed
   child-first was only 64/100 cancelled and task 65
   stayed schedulable under a cancelled ancestor. The
   bound is now the task count (each progressing round
   cancels at least one more).
4. **concurrent** — `atomic_int_fetch_sub` negated its
   delta first, so `fetch_sub(INT_MIN)` trapped on
   `0 - INT_MIN` even when the result is representable
   (`-1 - INT_MIN = INT_MAX`). It subtracts directly.
5. **generator** — `gen_async_range` stepped without an
   overflow guard: a range ending near INT_MAX/INT_MIN
   with a larger step trapped the producer (and the
   program) after sending its last value. It stops
   instead, like `list_range_ints`.
6. **hot_reload** — `hr_parse_uint` overflowed on a
   malformed snapshot with a huge digit run
   (checksum/schema/generation) instead of rejecting it
   as a bad snapshot. Whole-or-nothing validation holds.
7. **debugger** — `dbg_parse_int` trapped on long digit
   runs and on `"-9223372036854775808"` (magnitude does
   not fit before negation); it accumulates negatively
   with a guard, and out-of-range input falls back to
   string comparison as designed. `dbg_format_float`
   trapped in `toInt` for NaN, infinity and large finite
   values, so watching such a float killed the program
   being debugged; NaN/infinity use the std/text
   spellings and large values render their whole part
   from the float's own digits (`1e18` →
   `1000000000000000000.000`).
8. **backoff family** (net, mqtt5, cloud, dns, mobile,
   supervision) — every exponential-backoff helper
   doubled past its cap, so a large base with cap
   INT_MAX (2^62 → INT_MAX) trapped; `delay + jitter`
   and `jitter bound + 1` overflowed at INT_MAX;
   mqtt5/dns looped `attempt` times for a zero base (a
   huge attempt hung); supervision's restart due time
   could overflow. All saturate at the cap/INT_MAX now;
   ordinary values are unchanged (800 ms at attempt 3
   from 100, cloud 802 with its deterministic jitter).
   biometric/hardware_sessions backoffs use fixed
   constants and were already safe.
9. **navigation (test only)** — snapshot restore
   revalidates every entry against the route table by
   design (a snapshot is untrusted on-disk input), but
   `tests/deepen_eng` restored into a route-less
   navigator and had failed 5 checks since that
   hardening landed (verified identical on base
   ca71e94). The test now re-registers the routes first
   — the real process-death flow — and passes 166/166.

## Audited, no defect found (documented semantics kept)

- **collections / sort_parallel / state** — heap pop
  order with duplicates, priority-queue tie order
  (insertion), LRU eviction after a get, deque both
  ends, stable parallel argsort with duplicate keys,
  and state history undo/redo all matched the Python/
  documented references (pinned in the check probe).
- **data** — a NaN/infinity `Json` number against a
  ranged float/int schema already errors (kind check),
  it does not slip through the range comparisons.
- **security / crypto** — HKDF/PBKDF2/scrypt/argon2id
  parameter validation already bounds iterations,
  lengths and memory before any work; no change.
- **Remaining units**: examples and doc pages exist for
  118/118 (checked). This pass did not re-probe every
  protocol state machine behaviourally.

## Honest limits

- The a11y auth-scheme scrub requires a 4+ character
  credential, so a 1–3 character Bearer token is not
  scrubbed by that pass (the key=value pass still
  applies where a key is present); this keeps ordinary
  prose ("bearer of news") intact.
- `dbg_format_float` beyond ~9e15 prints the float's own
  approximate trailing digits with `.000`, as any float
  formatter does at that magnitude; the 3-fraction-digit
  form is exact only below it.
- Backoff saturation caps delays at INT_MAX ms rather
  than rejecting absurd configurations; a caller asking
  for a 2^62 ms base still gets a (very long) delay,
  just not a crash. Supervision's saturated due time
  means such a restart effectively never fires.
- `crt_cancel_subtree` remains O(rounds × tasks) in the
  worst case (child-first chain); correctness no longer
  depends on list order or depth, speed still does.

## Verify

`python3 scripts/check_closure55_b.py` — static checks
plus a probe asserting every fix with exact output
(51 lines), 0 failures (yevc from `../yev/target/release`,
std imported from this worktree; the compiler is
unchanged in this track). The 13 touched units' examples
plus navigation run clean. Existing suites, sequentially:
`tests/engines2/debugger_test.yev` 46/46,
`tests/tools2/concurrent.yev` clean,
`tests/deepen_std/02_collections_sort.yev` 86/86,
`tests/deepen_pkg/deepen_pkg_test.yev` 197/197, and
`tests/deepen_eng/deepen_test.yev` 166/166 (161/166 on
base, the 5 navigation-restore checks fixed above).
