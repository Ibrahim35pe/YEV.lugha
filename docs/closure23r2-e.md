# YEV closure batch 23 round 2 track E — decimal context, hash streaming (2026-12-26, local only)

Scope: the decimal and hash remainders named in
`docs/closure23-d.md`, plus a fresh audit of both units
against Python's `decimal`/`hashlib` surface. Additions
only — appended surfaces in the existing std units
(`std/decimal.yev` +1898 lines, `std/hash.yev` +1977
lines, both pure appends), no new units, blocked tracks
untouched, nothing pushed. Every strict entry point keeps
its exact previous behaviour (`decimalx_parse` still
rejects `sNaN`, the exact Decimal/DecimalX operations and
the one-shot hash registry, keyed BLAKE2 registry, HMAC
registry and 1 MiB one-shot SHAKE cap are unchanged); each
closure is an explicit opt-in surface.

Verification: `scripts/check_closure23r2_e.py` — 498
checks against independent oracles (Python `decimal`
Context with traps off, `hashlib`/`hmac`, a from-spec
Python Keccak sponge for cSHAKE/TupleHash/ParallelHash, a
from-spec Python SipHash anchored to the published
SipHash-2-4 vector). Outside trial:
`examples/closure23r2_e.yev` (output cross-checked against
`hashlib`). Regression: `scripts/check_closure23_d.py`
still passes 138/138. No Rust changes in this track.

## Remainders before → after

- **decimal** — before: no context object (precision/Emin
  passed per call; Emax overflow, subnormal rounding,
  `next_plus`/`next_minus`/`next_toward`, `max_mag`/
  `min_mag`, `to_integral_exact` and radix/class reporting
  had no surface). After: `DecimalContext` (precision,
  rounding, Emin, Emax, clamp, capitals;
  `decimal_context_default`/`_new`/`_clone`, Etiny/Etop)
  with the full Context operation set — plus/minus/abs/
  apply, create_decimal, add/sub/mul/div/divide_int/fma,
  sqrt/exp/ln/log10, power (integral and fractional
  exponents), quantize, remainder/remainder_near,
  max/min/max_mag/min_mag, next_plus/next_minus/
  next_toward, rotate/shift/scaleb, normalize, logb,
  to_integral_exact/value, logical_and/or/xor/invert,
  compare/compare_signal/compare_total/compare_total_mag,
  number_class, normal/subnormal/canonical reporting,
  scientific and engineering notation. Overflow answers
  signed Infinity, underflow rounds through the
  subnormals to a signed zero at Etiny, quantize and the
  remainder family answer NaN where Python signals
  InvalidOperation — Python semantics with traps off,
  coefficient-for-coefficient. Default-context wrappers
  (`decimalx_next_plus`, `decimalx_max_mag`,
  `decimalx_remainder`, `decimalx_rotate`,
  `decimalx_scaleb_ext`, `decimalx_number_class`, …)
  mirror Python's Decimal methods. Audit tails also
  closed: `as_tuple`, `as_integer_ratio`, `from_float`
  (exact binary value), `conjugate`, `real`/`imag`,
  `same_quantum`, `adjusted`, `radix`. Context addition
  over a huge exponent gap (1E+999999 + 1) uses a
  guard-digit window with a sticky flag instead of
  materialising the gap.
- **hash** — before: incremental hashers existed only for
  SHA-256 (SHAKE had streaming squeeze, not absorb);
  BLAKE2 salt/person, TupleHash/ParallelHash and SipHash
  had no surface. After: `HashStream`, a true streaming
  hasher for every fixed-length registry hash (md5, sha1,
  sha224/256/384/512, sha512224/256, sha3-224/256/384/512,
  blake2b, blake2s) — full blocks compress as they arrive,
  only a partial block is buffered, `hash_stream_final`
  is non-consuming, `hash_stream_clone` forks, weak
  hashes stay behind `allow_weak`. Full BLAKE2 parameter
  set (`Blake2Params`: digest length, key, salt, person,
  fanout, depth, leaf size, node offset/depth, inner
  size, last-node) one-shot and streaming, plus
  salt/person convenience forms. TupleHash128/256 and
  the XOF forms (SP 800-185), with an item-at-a-time
  builder; ParallelHash128/256 and XOF forms, one-shot
  and streaming (blocks leaf-hashed as they fill).
  SipHash-2-4 and SipHash-1-3, 64- and 128-bit output,
  one-shot and streaming. SHAKE/cSHAKE absorb streaming
  (`shake128/256_stream_new`, `cshake128/256_stream_new`)
  and incremental HMAC and KMAC streams.
- **scrypt/Argon2** — checked against the documents:
  they are required, and they already exist where the
  documents put them, in `std/security.yev`
  (`scrypt`, `argon2id`, PHC password hashing;
  `docs/closure-security.md`, `docs/SPEC_COVERAGE.md`
  §20.9). Declared, not duplicated in the hash unit.

## Classification per unit

- **(1) complete here**: decimal, hash — every remainder
  named in closure23-d for these units is closed, with
  the honest remainders below. This does not close
  stage 9 as a whole, and spec chapters remain 0/31 in
  the documents' full sense.
- **(2) complete except device proof**: none in this
  track.
- **(3) remainders closable here, named**:
  - decimal: context precision is capped at 10000 and
    |Emin|/|Emax| at 1000000 (Python allows far larger);
    exact intermediates are materialised, so context
    add/sub/fma answer None past 200000 coefficient
    digits in total, context mul past 10^7 digit-pairs,
    and `as_integer_ratio` past exponent −100000;
    windowed addition with two sticky tails falls back
    to the exact path; fractional-exponent power and
    exp/ln/log10 are accurate to guard precision
    (work capped at 1000 digits), not correctly rounded
    like libmpdec; traps/flags are not modelled — the
    surface is traps-off semantics throughout; the
    pre-existing parse exponent cap (1000000) stands, so
    a subnormal literal like `1E-1000026` is built by
    stepping/scaling, not parsed.
  - hash: the non-registry checksums (crc32/crc32c,
    fnv1a, adler32) remain one-shot only;
    ParallelHash stream finalisation is consuming
    (finalise once); Keccak squeeze calls cap at
    1 MiB per call and TupleHash/ParallelHash/KMAC
    output at 64 MiB; BLAKE2b node_offset is bounded by
    the signed Int (< 2^63) and depth follows hashlib
    (1..255); SipHash rounds cap at 16.
