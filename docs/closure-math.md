# Closure pass — `yev.math` (spec ch20.4)

Method: enumerate every requirement of ch20.4 and the ch20 general
rule, verify each against an independent Python `math` reference
with edge cases (signed zeros, NaN, infinities, subnormals, Int
extremes, domain errors), fix real defects additions-only, and run
an outside-developer trial using only the catalogued API.
Verification: `scripts/check_closure_math.py` — **901 REF
comparisons against Python, all passing, max observed error
3 ulp** — plus ~14,000 in-program assertions (random range/
spread/endpoints, seeded-generator determinism).

Sources checked in full for math requirements:

- `YEV_Specification_Draft_0_2_AR.pdf` ch20 (general rule) and
  ch20.4 `yev.math` (the 27 catalogued functions below). Ch20
  states its signatures are preliminary and must be pinned down in
  a separate API specification before 1.0, and that every std
  function must state its effect, its errors, its approximate
  cost, and its permission requirements if any — the table below
  is that statement for `yev.math`.
- `YEV_Mobile_Extensions_Specification_0_1_AR.pdf`: searched in
  full; it contains **no** math/`yev.math` requirements (no
  `yev.math`, `randomInt`, `isFinite`, `lerp`, or `atan` mentions).
- Spec ch3.1 (std interfaces must not depend on undocumented
  random ordering): the randomness source and semantics of
  `random`/`random_int` and of the seeded generator are documented
  below and in the source headers.

Naming: YEV has no overloading, so where a catalogued function
applies to both numeric types the Int form keeps the plain name
and the Float form takes the `_float` suffix. `floor`/`ceil`/
`round`/`trunc`/`sqrt`/transcendentals are Float-only (the Int
forms are identities or covered by `math_isqrt`).

## Requirement-by-requirement evidence

All functions are pure and permission-free except `random` /
`randomInt`, which draw OS entropy (one syscall per draw, no
permission prompt). Float domain errors never abort: they follow
IEEE-754 (`NaN` / `±Infinity` results, matching Python `math`
values where Python returns a value; where Python raises
`ValueError`/`OverflowError`, YEV returns the IEEE result).
Int overflow saturates to `Int::MAX`/`Int::MIN` instead of
aborting or wrapping. Transcendentals are accurate to a few ulp
of libm on the probed domain (script enforces per-function ulp
bounds; observed maximum is printed), not correctly rounded —
ch20.4 states no accuracy bound, so the declared bound here is
the contract. `sin`/`cos`/`tan` range reduction is accurate to
`|x|` ≈ 1e16 and degrades gracefully beyond (no Payne–Hanek).

| Catalogued | YEV surface | Effect | Errors | Cost | Permissions |
|---|---|---|---|---|---|
| `abs` | `abs(Int)`, `abs_float(Float)` | Absolute value; `abs(Int::MIN)` saturates to `Int::MAX`; `abs_float(-0.0) = 0.0`, NaN propagates | none | O(1) | none |
| `min` | `min`, `min_float` | Smaller operand; NaN propagates; `min_float(-0.0, 0.0) = -0.0` | none | O(1) | none |
| `max` | `max`, `max_float` | Larger operand; NaN propagates; `max_float(-0.0, 0.0) = 0.0` | none | O(1) | none |
| `clamp` | `clamp`, `clamp_float` | Clamp into `[lo, hi]`; inverted bounds are swapped (documented policy); NaN propagates; in-bounds value returned unchanged (`-0.0` preserved) | none | O(1) | none |
| `sign` | `sign(Int) -> Int`, `sign_float(Float) -> Float` | `-1`/`0`/`1`; `sign_float(-0.0) = -0.0`, `sign_float(NaN) = NaN`, infinities give `±1.0` | none | O(1) | none |
| `floor` | `floor_float` | Round toward −∞ as Float; `floor_float(-0.0) = -0.0`; NaN/±∞ pass through; `|x| ≥ 2^63` unchanged | none | O(1) | none |
| `ceil` | `ceil_float` | Round toward +∞ as Float; `ceil_float(-0.5) = -0.0`; NaN/±∞ pass through | none | O(1) | none |
| `round` | `round_float` | Round half to even (Python `round()` / IEEE ties-to-even): `round_float(2.5) = 2`, `round_float(-0.5) = -0.0`; NaN/±∞ pass through | none | O(1) | none |
| `trunc` | `trunc_float` | Round toward zero; `trunc_float(-0.5) = -0.0`; NaN/±∞ pass through | none | O(1) | none |
| `sqrt` | `sqrt_float` | Square root, ≈1 ulp over the whole Float range incl. subnormals; `sqrt_float(-0.0) = -0.0`, `sqrt_float(+∞) = +∞` | negative input → `NaN` | Newton iteration, ≤ ~20 steps after power-of-4 normalisation (≤ ~1100 halvings at range extremes) | none |
| `pow` | `pow(Int, Int)`, `pow_float(Float, Int)`, `powf_float(Float, Float)` | Int power saturates (`pow(-2, 63) = Int::MIN` exact, `pow(0, 0) = 1`, negative exponent truncates toward zero — documented); Float forms follow IEEE 754 pow edge cases (`powf(1, NaN) = powf(NaN, 0) = 1`, `0` to a negative power is `±∞` by sign rules) | negative base with non-integer exponent → `NaN`; overflow → `±∞`, underflow → `0` | O(log \|exponent\|) multiplications; general `powf_float` is `exp(y·ln\|x\|)`, few-ulp for moderate exponents | none |
| `exp` | `exp_float` | `e^x`, few ulp incl. subnormal results (`exp_float(-745)` is the smallest subnormal) | overflow → `+∞`, underflow → `0`, NaN propagates | O(1) (range reduction + 20-term Taylor) | none |
| `ln` | `ln_float` | Natural log, ≈1 ulp for ordinary magnitudes | `ln_float(0) = -∞`; negative/NaN → `NaN`; `ln_float(+∞) = +∞` | atanh series ~21 terms after power-of-2 normalisation | none |
| `log10` | `log10_float` | Base-10 log via `ln` | as `ln` | as `ln` | none |
| `sin` | `sin_float` | Sine, radians; Cody–Waite reduction, few ulp to `|x|` ≈ 1e16; `sin_float(-0.0) = -0.0` | `sin_float(±∞) = NaN`; NaN propagates | O(1) (9-term kernel) | none |
| `cos` | `cos_float` | Cosine, radians; same reduction/accuracy as `sin` | `cos_float(±∞) = NaN`; NaN propagates | O(1) | none |
| `tan` | `tan_float` | Tangent as `sin/cos`; `tan_float(-0.0) = -0.0` | `tan_float(±∞) = NaN`; NaN propagates | O(1) | none |
| `asin` | `asin_float` | Arc sine in `[-π/2, π/2]`; `asin_float(-0.0) = -0.0` | `|x| > 1` → `NaN` | O(1) (via `atan2`) | none |
| `acos` | `acos_float` | Arc cosine in `[0, π]` | `|x| > 1` → `NaN` | O(1) (via `atan2`) | none |
| `atan2` | `atan2_float(y, x)` | Quadrant-correct arc tangent, IEEE signed-zero and infinity rules (`atan2_float(-0.0, -1) = -π`, `atan2_float(∞, ∞) = π/4`) | NaN operand → `NaN` | O(1) | none |
| `radians` | `radians_float` | Degrees → radians | overflow → `±∞`; NaN propagates | O(1) | none |
| `degrees` | `degrees_float` | Radians → degrees | overflow → `±∞`; NaN propagates | O(1) | none |
| `lerp` | `lerp_float(a, b, t)` | Linear interpolation, `t` outside `[0, 1]` extrapolates; endpoints exact (`t = 0 → a` even if `b = ∞`, `t = 1 → b`), `a = b` returns `a`, opposite-sign endpoints do not overflow (`lerp_float(1e308, -1e308, 0.5) = 0`) | NaN operand → `NaN` | O(1) | none |
| `random` | `random() -> Float` | Uniform Float in `[0.0, 1.0)`, 53 random bits, fresh OS CSPRNG bytes per call (no hidden global state; seeded/reproducible sequences are `std/random.yev` `rng_*`) | OS entropy unavailable → `NaN` (never a weaker fallback) | one OS entropy syscall per call — use seeded `rng_float01` for bulk draws | none (no prompt; OS entropy source) |
| `randomInt` | `random_int(min, max) -> Option<Int>` | Uniform Int in `[min, max]`, **both endpoints inclusive** (Python `randint` semantics), inverted bounds swapped, full Int range supported, unbiased rejection sampling (no modulo bias) | OS entropy unavailable → `None` | one OS entropy syscall per draw (rejection may repeat) | none (no prompt; OS entropy source) |
| `isFinite` | `math_is_finite(Float) -> Bool` | True iff not NaN and not ±∞ | none | O(1) | none |
| `isNaN` | `math_is_nan(Float) -> Bool` | True iff NaN | none | O(1) | none |

Beyond the catalogue, `std/math.yev` also provides (not required
by ch20.4, not counted toward closure): gcd/lcm/factorial/comb/
perm, deterministic Miller–Rabin `is_prime`, modular arithmetic,
`atan`, hyperbolic functions, `expm1`/`log1p`/`log2`/`cbrt`/
`hypot`/`copysign`/`fmod`/`remainder`, `gamma`/`lgamma`/`erf`/
`erfc`. Complex math, arbitrary precision and a wider
special-function library are **not in ch20.4** and do not block
closure of `yev.math` as catalogued; the same applies to
correctly-rounded transcendentals, for which ch20.4 states no
requirement (declared accuracy above is the contract).

## Defects found and fixed in this pass

- Missing catalogued surface: `sign_float`, `round_float`
  (only `round_half_even_float` existed), and zero-argument
  `random()` / `random_int(min, max)` (only the seeded
  `std/random.yev` generator existed). Added, additions-only.
- Signed zeros were lost: `floor_float(-0.0)`, `ceil_float(-0.0)`,
  `trunc_float(-0.0)`, `round_float(-0.4)` / `(-0.5)`,
  `min_float(-0.0, 0.0)`, `max_float(0.0, -0.0)`,
  `clamp_float(-0.0, 0.0, 1.0)`, `sin_float(-0.0)`,
  `tan_float(-0.0)`, `asin_float(-0.0)` (and `sinh`/`tanh`/
  `expm1` at `-0.0`) all returned `+0.0`. All now preserve the
  sign, verified bit-exactly against Python/IEEE semantics.
- `lerp_float(1e308, -1e308, 0.5)` returned `-Infinity` (the
  `b - a` overflow) and `lerp_float(3.0, Infinity, 0.0)` returned
  `NaN`; endpoints are now exact and opposite-sign endpoints use
  the convex-combination form (C++ `std::lerp` guarantees).
- `atan2_float(-0.0, -0.0)` returned `-0.0` instead of `-π`
  (found by this pass's check; the signed-zero x branch ignored
  the sign of a zero x).
- `exp_float(-745.0)` returned `0` instead of the smallest
  subnormal: the single `2^k` scaling underflowed before the
  multiplication. Scaling is now split in two halves.

## Verdict

Classification per Ibrahim's closure method (language itself
first, phone/device testing last):

- **(1) Complete in full here: 25 of 27 catalogued functions** —
  every non-random function above is implemented, documented
  (effect/errors/cost/permissions), and verified against Python
  in `scripts/check_closure_math.py`, including the
  outside-developer trial.
- **(2) Complete except device proof (deferred final phone
  phase): 2 of 27** — `random` and `randomInt`. Their logic is
  complete and verified here on x86-64 Linux (range, inclusive
  endpoints, spread, full Int range, inverted bounds), but they
  depend on the OS entropy path (`os_random` builtin /
  getrandom), whose AArch64/Android behaviour still needs the
  on-device proof in the final phone phase. This is a
  device-proof remainder only, not unfinished logic.
- **(3) Closable-here remainders: none.** Every ch20.4 and ch20
  general requirement is met and tested as tabulated; the
  previously noted gaps (few-ulp transcendentals, no complex /
  arbitrary-precision / wider special functions) are outside
  what ch20.4 catalogues and are declared above, not hidden.

Component verdict: **`yev.math` is closed — category (2)**
(logic complete here; only the `random`/`randomInt` OS-entropy
device proof is deferred to the final phone phase).
