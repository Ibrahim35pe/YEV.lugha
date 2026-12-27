# YEV closure batch 24 track D — decimal signals/wide caps, hash streaming tails (2026-12-27, local only)

Scope: the decimal and hash remainders named in
`docs/closure23r2-e.md`. Additions only — appended
surfaces in the existing std units (`std/decimal.yev`,
`std/hash.yev`, both pure appends), no new units, blocked
tracks untouched, nothing pushed. Every strict entry
point keeps its exact previous behaviour (the strict
parsers keep the 1000000 exponent cap, `DecimalContext`
keeps precision 1..10000 and |Emin|/|Emax| <= 1000000,
the traps-off context operations, the 1 MiB squeeze cap,
the 64 MiB TupleHash/ParallelHash/KMAC output cap and
the SipHash 16-round cap are unchanged); each closure is
an explicit opt-in surface (`*_sig`, `*_wide`, `*_ext`).

Verification: `scripts/check_closure24_d.py` — 256
checks against independent oracles (Python `decimal`
Context flags/traps, `hashlib`/`binascii`/`zlib`, the
from-spec Python Keccak sponge and SipHash from
`scripts/check_closure23r2_e.py`). Outside trial:
`examples/closure24_d.yev`. Regression:
`scripts/check_closure23r2_e.py` still passes. No Rust
changes in this track.

## Remainders before → after

- **decimal traps/flags** — before: not modelled, traps-off
  semantics throughout. After: `DecimalSignalContext`
  (wide context + trap mask + flag mask over Python's
  nine signals: InvalidOperation, FloatOperation,
  DivisionByZero, Overflow, Underflow, Subnormal,
  Inexact, Rounded, Clamped) with the full `*_sig`
  operation set — plus/minus/abs/apply, create_decimal
  (string/int/float, the float form signalling
  FloatOperation), add/sub/mul/div/fma, sqrt/exp/ln/
  log10/power, quantize, remainder/remainder_near,
  divide_int, max/min/max_mag/min_mag, next_plus/
  next_minus/next_toward, rotate/shift/logical, scaleb,
  normalize, logb, to_integral_exact/value, compare/
  compare_signal. Flags match Python's Context
  operation for operation in the check (including
  Rounded-without-Inexact on dropped zeros, Subnormal
  without Underflow on exact subnormals, Clamped on
  exponent clamping and the finite/Infinity zero, and
  overflow answering the largest finite value under the
  directed rounding modes). A trapped signal answers
  None with the flags still set; the default, Basic and
  Extended trap presets mirror Python's. None with no
  new flags means an invalid context or a wide-cap
  refusal, so a trap is distinguishable from a cap.
- **decimal caps** — before: precision 10000,
  |Emin|/|Emax| 1000000, parse exponent 1000000, exact
  intermediates 200000 digits, multiplication 10^7
  digit-pairs, `as_integer_ratio` exponent -100000,
  transcendental work 1000 digits. After, on the wide
  surface: precision 100000, |Emin|/|Emax| 100000000,
  parse exponent 100000000 (a subnormal literal like
  `1E-1000026` parses directly), exact intermediates
  4000000 digits, multiplication 10^8 digit-pairs,
  quantize shifts to the parse cap (materialisation
  bounded by the intermediate cap), ratio exponent
  -1000000, transcendental work 5000 digits. Wide
  digit-string primitives assemble results by tree-joining
  pieces and divide on Int digit lists, so the raised
  caps are usable rather than quadratic.
- **windowed sticky fallback** — before: context addition
  with two sticky tails fell back to the exact path.
  After: the window is retried at the higher operand
  exponent, where one operand is exact and at most one
  sticky tail remains, so the guard-digit-plus-nudge
  construction rounds exactly without materialising the
  exponent gap (bounded by the wide intermediate cap).
- **correctly-rounded exp/ln/log10/power** — before:
  accurate to guard precision, work capped at 1000
  digits. After: a Ziv loop grows guard precision
  (30, 70, 150, ... to the 5000-digit work cap) until
  two successive levels finalize to the same context
  form with the guard tail clear of every rounding
  boundary; ln/log10 use a 6100-digit ln(10) constant
  instead of the original 200-digit one. Verified
  coefficient-for-coefficient against Python at
  precision 100 (and directed rounding at precision 50).
  Integer power is exact when the result fits the wide
  intermediate cap, guard-precision squaring beyond it.
- **hash checksum streaming** — before: crc32/crc32c/
  fnv1a/adler32 one-shot only. After: `ChecksumStream`
  for crc32, crc32c, fnv1a-32, fnv1a-64 and adler32
  (named constructors plus `checksum_stream_new(name)`),
  chunked update, non-consuming final, clone, reset,
  plus `crc32_combine`/`crc32c_combine`/`adler32_combine`
  (zlib semantics) and the missing one-shot hex/byte
  forms.
- **ParallelHash final/clone** — before: stream
  finalisation consuming. After:
  `parallelhash_stream_clone` and
  `parallelhash_stream_final_ext` (non-consuming:
  finalise midway, keep absorbing, finalise again),
  with wide stream constructors.
- **hash squeeze/output caps** — before: 1 MiB per
  squeeze call, 64 MiB TupleHash/ParallelHash/KMAC
  output. After, on the `*_wide` surface: 16 MiB per
  squeeze call (`hash_keccak_stream_squeeze_wide`,
  `hash_xof_stream_squeeze_wide`, plus keccak/xof stream
  clones) and 256 MiB one-shot output for SHAKE, cSHAKE,
  TupleHash, KMAC and ParallelHash (fixed and XOF
  forms, wide stream constructors carrying the encoded
  length).
- **SipHash rounds** — before: capped at 16. After:
  `siphash_stream_new_wide`/`siphash_digest_wide`/
  `siphash_hex_wide`/`siphash128_hex_wide` accept
  1..1024 rounds per phase; the stream is an ordinary
  `SipHashStream`, so update/clone/final are shared.

## Classification per unit

- **(1) complete here**: decimal, hash — every remainder
  named in closure23r2-e for these units is closed, with
  the honest remainders below. This does not close
  stage 9 as a whole, and spec chapters remain 0/31 in
  the documents' full sense.
- **(2) complete except device proof**: none in this
  track.
- **(3) remainders closable here, named**:
  - decimal: the wide caps are still caps (precision
    100000, |Emin|/|Emax| and parse exponent 100000000,
    intermediates 4000000 digits, multiplication 10^8
    digit-pairs, ratio exponent -1000000, transcendental
    work 5000 digits; Python's are far larger). The Ziv
    loop answers the last guard level when a true
    exp/ln/log10/power value lands within the final
    guard distance of a rounding boundary, so correct
    rounding is settled except for that pathological
    case, where libmpdec's exact boundary analysis is
    not replicated. High-precision transcendentals and
    sqrt are correct but slow in YEV digit-string
    arithmetic (precision 100 ln/log10/power is seconds;
    the 5000-digit work cap is an API bound, not a
    practical one). Rendering a wide-exponent value
    with the plain renderer materialises the exponent;
    the Python-style renderer is the safe form.
  - hash: wide outputs are materialised as byte lists,
    so memory bounds what a caller can actually request
    below the 256 MiB cap; BLAKE2b node_offset remains
    bounded by the signed Int (< 2^63) and depth follows
    hashlib (1..255), as before.
