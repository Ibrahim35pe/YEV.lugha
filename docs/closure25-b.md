# Closure batch 25 track B — stage 6 bignum/scalar constant-time tail

Base `484f556` (closure batch 24 merged), branch
`closure25-b`, worktree `~/workspace/yev-wt25b`.
Additions only (no new std units, 118), no push. Blocked
tracks untouched (`yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media`). Phone/device proof last.

Evidence: `scripts/check_closure25_b.py` — **49/49**
against independent Python references (pow() for modexp /
inverse, pure-Python affine EC for P-256/384/521 public
keys, ECDH and ECDSA verification, RFC 8032 vectors plus
the verification equation for Ed25519/Ed448, a pure-Python
RFC 7748 ladder for X448, RSA-2048 PSS/PKCS#1 decoding via
`pow(sig, e, n)`, and a source audit of every secret entry
point) plus the outside trial `examples/closure25_b.yev`
(fmt-clean). Regression: `scripts/check_tls.py` **22/22**.
No Rust changes (cargo fmt not applicable; `cargo` is not
on PATH in this worktree). Counters unchanged: **118 std
units, 5 complete in full here, 30 complete except device
proof, chapters 0/31, no stage closed.**

## Remaining BEFORE this track (stage 6 constant-time)

From `docs/closure24-stage-audit.md` / `closure24-e.md`:
stage 6 had 2 named closable-here remainders — live `-shm`
maintenance (track A territory, untouched here) and
"constant-time audit beyond fixed comparisons", narrowed
by 24-e to **bignum / scalar-multiplication timing
(double-and-add in RSA/EC paths) and any codegen-level
side-channel guarantee**. The audit for this track found
the secret surfaces behind that one named item:

- RSA private exponentiation (direct, CRT, PKCS#1, PSS,
  generic CRT) via variable-time square-and-multiply over
  Knuth-division modmul, Garner recombination, and an
  early-exit signature check.
- ECDSA signing (P-256 SHA-256 + hash variants, P-384,
  P-521): `[k]G` double-and-add with exceptional-case
  branches, Fermat inversion of secret `k` and `z`,
  `r`/`s` arithmetic and low-s branch; RFC 6979 candidate
  generation with early-exit range checks and trimmed
  conversions.
- ECDH / public-key derivation (P-256/384/521) and the
  TLS server's EC private-key cross-check, same scalar
  multiplication; private-key range checks via `cmp`.
- Ed25519 signing/public key: scalar loop branching on
  secret bits, scalar reduction via bignum division,
  `S = r + k·a` via variable-time modmul; `fe_freeze`
  early-exiting on carry (also under X25519).
- Ed448 signing/public key: variable-time field
  multiplication (Solinas loop + conditional subtraction),
  branching scalar loop, hash-to-scalar division.
- X448: Montgomery ladder in shape, but conditional swaps
  branched on the secret bit and field arithmetic was the
  variable-time bignum.
- X25519 was already a mask-swap ladder; only the shared
  `fe_freeze` early exit and sign branch touched it.
- Verification paths (RSA/ECDSA/EdDSA/DNSSEC in
  `std/dns.yev`) use public scalars/exponents and were
  already correctly variable-time; DNSSEC zone signing
  (`std/dns_signing14.yev`) goes through `ed25519_sign`.

## What was implemented

Appended to `std/crypto.yev` (existing variable-time forms
preserved for public inputs), secret call sites rewired:

- **Fixed-limb Montgomery core**: mask select, branchless
  zero/ge/eq bits, fixed byte↔limb conversions, Montgomery
  multiplication (final conditional subtraction over the
  full n+1-limb candidate, so moduli well below R such as
  P-521 work), add/sub mod, bit-serial reduction of
  oversized secret inputs, `modexp_ct` / `modinv_prime_ct`
  / `modmul_ct` / `modadd_ct` / `modsub_ct` /
  `reduce_ct` with public bit counts — every bit squares
  and multiplies, the secret bit only selects. Even
  moduli are refused (`None`), never a variable-time
  fallback. Context setup touches only the public modulus.
- **NIST EC**: complete projective addition
  (Renes–Costello–Batina add-2015-rcb, one formula for
  doubling / distinct / inverse / identity) in Montgomery
  form; double-and-add-always scalar multiplication at
  fixed curve bit count (256/384/521); mask-selected
  affine conversion. ECDSA sign attempts, ECDH, public
  keys, private-key range checks, and the TLS server EC
  cross-check (`std/tls.yev`) all run on it; low-s is a
  mask select.
- **RSA**: direct and CRT signing (PSS/PKCS#1, SHA-256 and
  hash variants via the generic CRT path) on `modexp_ct`
  at modulus/prime bit counts, Garner recombination in
  fixed-limb arithmetic, fault-check verification also
  constant-time with mask equality. Direct and CRT
  signatures are byte-identical in the check.
- **Ed25519**: double-and-add-always over the already
  complete extended-coordinate addition, fixed-limb scalar
  reduction, `S` via CT modmul/modadd. `fe_freeze` now
  runs fixed eight rounds with branchless quotient/borrow
  (also fixes the X25519 ladder's shared early exit);
  encode sign bit is arithmetic.
- **Ed448**: projective addition in Montgomery form,
  double-and-add-always at 448 fixed bits, CT encode
  (inversion + mask-free sign bit), hash-to-scalar and
  `S` on CT reduction/modmul/modadd.
- **X448**: ladder rewritten on fixed 28-limb Montgomery
  field arithmetic with mask conditional swaps and CT
  final inversion.
- **RFC 6979** (all three variants): fixed-limb private
  key / digest conversions, CT digest reduction, CT
  candidate range check.

## Remaining AFTER this track, by name

- **Bignum/scalar constant-time timing: 0 closable-here
  items.** Every secret bignum/scalar surface found in
  the audit now runs fixed-limb, mask-selected,
  division-free arithmetic at source level, and the check
  script's source audit pins the secret entry points
  against regression to the variable-time forms.
- **Stage 6 overall**: the other named remainder, live
  `-shm` wal-index maintenance beside a live foreign
  SQLite connection, is untouched by this track (24-e
  narrowed it; it is not claimed here). Ed448 TLS
  1.3-only stays [declared]. Stage 6 is therefore not
  closed by this track alone.
- **Not closable here / declared, honestly named**:
  codegen- and hardware-level constant-time (the Stage-0
  compiler, runtime, division instruction, and caches
  have not been audited — this is a source-level
  guarantee); validity/retry outcome branches (bad
  private key, ECDSA `r`/`s == 0`, RFC 6979 candidate
  rejection) branch on the outcome itself, as any
  implementation must; AES S-box table lookups and
  bit-serial GHASH are not constant-time — outside the
  bignum/scalar tail, they belong to the stage-2 TLS
  constant-time audit item and are named in the
  `std/crypto.yev` header, not silently dropped.
- Blocked, untouched: `yev.net` runtime UTS #46/DNSSEC,
  `yev.device`/`yev.media`. Phone/device proof last.
