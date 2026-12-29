# Closure batch 67, track B (libraries)

Base `53191db`, branch `closure67-b`, worktree
`~/workspace/yev-wt67b`. No push, no app. 118 std units,
additions only, no new units.

Units audited: `geo`, `maps`, `location` (the sin
remainder closure66-b named), plus `proptest`, `random`,
`sort_parallel` and `tzdata`, none of them in the batch
63–66 library tracks' lists. Differential oracles:
Python `math`, `random`/`zoneinfo` semantics, `sorted()`.
Every defect below was reproduced by running it (trap,
hang or wrong value) before fixing.

## Causes and fixes

1. **geo / maps / location** — `geo_sin`/`maps_sin`/
   `loc_sin` and their cosines returned NaN past `1e15`
   (the closure66-b remainder) and were already wrong
   by ~4e-5 at `1e12`, because `turns * 2pi` rounds at
   ulp(|x|). Each unit now carries the Payne–Hanek
   reduction std/math gained in closure66-b (duplicated
   per unit, as each is self-contained), used past
   `1e6`; it pins quadrant and residue to `2^-75` for
   every finite Float, `1.7976931348623157e308`
   included, verified against Python `math.sin`/`cos`
   scaled by `1e12` at `1e12`, `1e16`, `1e30`, `-1e30`
   and the Float maximum. Cosine uses the quadrant
   directly there — `sin(x + pi/2)` loses the shift.
   Infinity still returns NaN, like Python.
   `maps_sin(-3)` and `loc_sin(-3)` were **positive**:
   the fold on `[-pi, -pi/2)` flipped the sign although
   `sin(r) == sin(-pi - r)` (geo recorded and fixed
   this in wave 4; maps/location never got it), so
   bearings/distances for southern/western angles were
   mirrored. `*_deg_to_rad(1e308)` returned `inf`
   (`deg * pi` overflows before the division; Python
   `math.radians(1e308)` is finite) — precomputed
   factor now, as math closure65-b. `loc_normalize_lon`
   returned NaN past `1e15` by its documented cap
   (closure66-b remainder); exact `loc_fmod_360` gives
   `16` for `1e30`, matching `math.fmod` and maps/geo.
2. **random** — `rng_ln(0)`, `rng_ln(-1)` and
   `rng_ln(inf)` looped forever in range reduction
   (`0 * 2` and `inf / 2` never move), and
   `rng_sqrt(inf)` likewise; that hung
   `rng_poisson(inf)` and any triangular sample whose
   span overflowed (`-1e308..1e308`, where Python's
   `random.triangular` returns `-inf`). IEEE results
   now (`-inf`/`NaN`/`inf`), Poisson(inf) saturates at
   `Int::MAX` like the large-lambda path, and the
   triangular overflowed-span path uses halved spans
   and sqrt factors so the sample stays in `[low,
   high]`. `rng_pow_positive(0, 0)` was `0` (Python:
   `1`), negative/NaN/inf bases hung in `rng_ln`;
   `rng_gamma(inf, beta)` spun in Marsaglia–Tsang
   (`d = inf`, `c = 0`) and now returns `inf`, its mean.
3. **proptest** — `prop_int_edges(Int::MIN, Int::MAX)`
   trapped on `lo + (hi - lo) / 2`, `prop_int_edges`
   at `hi == Int::MIN + 1` on `hi - 2`, and shrinking
   `Int::MIN` in the full range trapped on
   `failing - passing` (all five shrink loops shared
   the pattern); overflow-free midpoint/adjacency
   helpers now. `prop_run_int_guided` with
   `buckets <= 0` trapped on `seen[0]`, a full-range
   `[lo, hi)` trapped computing the bucket, and
   mutation near `Int::MAX` trapped on `base + delta`.
   Negative `cases` in the stateful/guided/record
   runners reported **PASS** with `cases_run < 0`
   (other runners give up); mismatched record
   `lows`/`highs` trapped on `highs[i]`, empty record
   fields passed vacuously, `command_kinds <= 0`
   generated only the invalid command `0`, and
   `max_commands`/`max_len == Int::MAX` trapped on
   `+ 1`. `prop_gen_string` with an empty alphabet
   trapped on `chars[0]`; `prop_gen_float` over an
   overflowed span produced inf/NaN cases instead of
   values in range. The failure database silently
   **lost** any failure whose name or counterexample
   contained `|` or a newline — save returned `true`,
   load returned nothing — which a string property
   over an alphabet containing `|` emits by design,
   Arabic names included; name/counterexample are now
   percent-escaped (`%`, `|`, LF, CR; plain old lines
   load unchanged) and round-trip exactly. Its int
   parser trapped on long digit runs in a hand-edited
   DB; it saturates now and parses `Int::MIN` exactly.

`sort_parallel` and `tzdata` were audited with no
defect found: parallel int/string sorts with
`Int::MIN`/`Int::MAX` and Arabic strings, stable
argsort (`[2,1,2,1]` → `1302`), chunk plans, and
tzdata `2026e` with 498 zones matching Python
`zoneinfo` on this system (probes in the check script).

## Verification

- Fresh release `yevc` built in the worktree first
  (`cargo build --release`, 7m18s), verification run
  sequentially after it.
- `python3 scripts/check_closure67_b.py` — 0 failures
  (fix markers, 118 units, Python oracles, one exact-
  output probe per audited unit).
- Regression: `scripts/check_closure66_b.py` — 0
  failures. `scripts/check_closure64_b.py` — 1 failure,
  its geo probe expecting `NaN` for `geo_sin(1e30)`;
  that expectation is superseded by fix 1 above, which
  is the remainder closure66-b named for this batch
  (got `0.009331`, matching Python).
- Std examples for touched units, run sequentially,
  all exit 0: `geo_game_server`, `contracts_proptest`,
  `stage7_closure`, `closure16_c` (sort_parallel),
  `closure21_c` (random), `stage1013_closure11`.

## Honest remainders

- The Payne–Hanek table is now duplicated in four
  units (math, geo, maps, location) because each unit
  is self-contained by design; a shared trig unit
  would be a new std unit, which this batch forbids.
- `rng_sqrt` of a negative still returns `0` (its
  long-standing caller contract), not NaN.
- Failure-DB lines written before this batch whose
  name/counterexample literally contain `%7C`/`%0A`/
  `%0D`/`%25` now decode those sequences on load.
- Phone/device proof unchanged; nothing here was
  phone-tested.
