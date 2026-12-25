# YEV deepening wave 13, track 4 — self-host HTTPS/Ed25519, `pkg:` resolution in the checker, match exhaustiveness in the compiler

Date: 2026-12-25. Scope: the remaining self-host items named
by the wave-12 document that this track was assigned —
(1) HTTPS registry fetching in the YEV-written compiler,
(2) Ed25519 package signature verification in the
YEV-written compiler, (3) `pkg:` resolution in the self
checker, and (4) match exhaustiveness inside the self
compiler. Enabling work, each differentially tested:
pairwise `meta_join` (import inlining was quadratic and
OOMed on the std https import graph), f-string holes under
hygiene renaming (any import broke `f"{x}"`), and the
`os_random` / `tcp_connect_timeout` builtins in the self
tools, which std/crypto and std/http need.

Generic classes, extending generics, `@derive` on extended
classes, `super(...)` chaining, YAML/Markdown/Template and
the docs/examples track were blocked for this track and
were not attempted.

**Classification: partial.** The self-host component is not
complete in the documents' full sense, and no spec chapter
is claimed complete; the count stays 0/31. The wave-13
surface below is implemented and differentially tested as
described, but the remaining-requirements enumeration at
the end still has closable-here items (chiefly hostname
resolution depth, IPv6 registry authorities, canonical-path
depth, lock digest/signer checks, checker
gradual-typing/imported-body gaps, AArch64 execution proof,
and broader differential corpora), so "complete" would be
an overclaim.

## Declared completion criteria

1. `import "pkg:name"` against an `https://` registry in
   the self compiler and self checker fetches the version
   index, package metadata and files over TLS using the
   existing std implementation (`std/https.yev`, imported
   into `selfhost/compiler.yev` and `selfhost/checker.yev`),
   with mandatory certificate-chain and hostname
   verification and no skip-verify mode anywhere. Trust
   anchors come from `$YEV_REGISTRY_CA_FILE` or the same
   system CA bundle candidates Stage 0 uses, with Stage 0's
   diagnostics when the override is missing or no bundle
   exists. Redirects follow Stage 0's rules (at most 3,
   same-scheme or relative; https→http downgrade refused).
   Downloaded files are hash-verified, the signature (when
   present) is verified before staging, and the verified
   cache serves `YEV_OFFLINE=1` exactly as in wave 12.
   Named exceptions are listed under Remaining
   requirements (dial-host resolution depth, IPv6
   authorities).
2. Published packages carrying `signing-alg` /
   `signing-public-key` / `signature` metadata are verified
   in the self compiler and self checker with strict
   RFC 8032 Ed25519 (canonical point encodings, small-order
   rejection for the public key and R, S < L, cofactorless
   `[S]B = R + [H]A`) over Stage 0's canonical payload,
   with Stage 0's diagnostics for partial signatures,
   unsupported algorithms, malformed hex, and verification
   failure. The signature policy environment
   (`YEV_REQUIRE_SIGNATURE`, `YEV_TRUSTED_PUBLIC_KEYS`) is
   honoured identically. This closes the wave-12 named
   refusal of signed packages.
3. `import "pkg:name"` in the self checker resolves through
   the same resolver as the self compiler (copied section,
   kept in sync by comment), so path/workspace/registry/
   yanked/lock/vendor/HTTP/HTTPS resolution, cycle
   detection, tamper and signature refusal are all E101 in
   the checker too, and package declarations are visible to
   name checking. This closes the wave-12 gradual-`pkg:`
   gap.
4. Match exhaustiveness is checked in the self compiler
   (E103), mirroring `checker.yev`'s pattern summaries:
   Option/Result/enum variant coverage, Bool literals,
   integer/Char interval coverage (UInt64 sign-bit flip,
   Char surrogate-gap jump, open/closed bounds), struct and
   tuple catchall only when every field/element pattern is
   a catchall, or-patterns and `@` bindings, and guarded
   arms never counting as coverage. This closes the
   wave-12 named gap where the self compiler alone accepted
   a non-exhaustive match.
5. The byte-identical fixed point is preserved with the
   std https graph inlined into `compiler.yev`'s own
   compilation: the self compiler compiles its own source
   to identical bytes across generations, and the
   second-generation compiler fetches a signed package over
   HTTPS, rejects a non-exhaustive match, and emits
   AArch64.
6. Differential verification against Stage 0 (behavior and
   exit codes) in `scripts/check_deepen13_selfhost.py`,
   against a local Python HTTPS registry peer with
   openssl-generated certificates (no public network),
   plus `cargo test` and the wave 8–12 self-host checks.
   The wave-12 check's expectations were updated where
   wave 13 closed its named limits; its coverage is
   unchanged.

## What was built

### HTTPS fetch in the self compiler and checker

`selfhost/compiler.yev` and `selfhost/checker.yev` import
`../std/https.yev`; the import graph
(encoding/hash/crypto/x509/http/tls/https) inlines through
the existing meta preprocessor. There is no name collision
between the self tools' top-level names and the std graph.
`pkg_http_get` now takes the scheme: for https it loads the
CA bundle once per resolve (`pkg_registry_ca`, cached in
`Meta`), resolves the dial host (`pkg_dial_host`: localhost,
IPv4 literals, and `/etc/hosts` IPv4 entries; SNI and
hostname verification always use the registry hostname),
and calls `https_get_raw` from std, whose TLS client
verifies the certificate chain and hostname mandatorily.
Response parsing, chunked decoding, size caps, redirect
handling, hash verification, staging and the verified
cache are the shared wave-12 path; the signature check now
runs on the downloaded metadata before staging, so a forged
package is refused before it can enter the cache, and the
cached copy is re-verified on every resolve.

Two enabling fixes were required before the https graph
could be inlined at all:

- `meta_join` in `compiler.yev` and `checker.yev` was a
  left-fold string concatenation, quadratic in the number
  of parts; importing `std/https.yev` OOM-killed the self
  compiler. It is now a pairwise join with identical output
  bytes.
- `mt_fstring` in `compiler.yev`, `checker.yev` and
  `parser.yev` copied f-string tokens verbatim unless a
  macro/reflection hole was present, skipping hygiene
  renaming: with any import in the file, `f"{x}"` named a
  local that the preprocessor had renamed, and the self
  compiler rejected its own source once it imported std.
  Holes are now processed whenever renaming is active.

### Ed25519 signature verification

std has no Ed25519 in `std/crypto.yev`, but `std/dns.yev`
carries a strict RFC 8032 verifier for DNSSEC algorithm 15.
That verifier was adapted into the resolver section as
`pkg_ed25519_verify` (renamed `pkg_ed_*` helpers over the
same field arithmetic), together with
`pkg_signature_payload` (Stage 0's canonical payload: header
lines plus sorted `"{sha256} {size} {path}"` lines) and
`pkg_check_signature`, which mirrors Stage 0's diagnostics
for partial/unsupported/malformed signature metadata,
missing file list or entry hash, and verification failure
(including the signer SHA-256 fingerprint). The
`YEV_REQUIRE_SIGNATURE` / `YEV_TRUSTED_PUBLIC_KEYS` policy
checks from wave 12 now run against the verified signer.

### `pkg:` resolution in the self checker

The resolver section of `compiler.yev` (~4,100 lines after
the wave-13 additions) is copied into `checker.yev` before
its `main`, with a keep-in-sync comment; the checker has no
module system to share it otherwise (the same reason its
lexer/parser code is copied). `checker_resolve_pkg` builds a
resolver `Meta` carrying the checker's seen/pin/CA state
across imports, and `register_program` resolves `pkg:`
imports to the package entry file, registers its
declarations, and detects import cycles (relative and
`pkg:` alike) with E101. The gradual `unknown_import` path
for `pkg:` is gone.

### Match exhaustiveness in the self compiler

`compile_match` collects a pattern summary per unguarded
arm (scanned from the pattern source span after the pattern
has compiled, so it is already validated) and
`match_check_exhaustive` applies the checker's coverage
rules over the scrutinee type: variant sets for
Option/Result/enums, Bool literals, interval coverage for
integer/Char scrutinees, catchall requirements elsewhere,
skipping type parameters and unclassifiable scrutinees.
The diagnostic matches the checker:
``non-exhaustive match: missing `None` `` (E103).

### `os_random` / `tcp_connect_timeout` builtins

The std https graph needs two builtins the self tools did
not have. Both were added to the compiler (dispatch plus
runtime assembly) and checker (typing), differentially
against Stage 0:

- `os_random(n: Int) -> String`: getrandom(2) loop with
  EINTR retry; `n <= 0`, `n > 1048576`, or failure returns
  `""`, as in Stage 0.
- `tcp_connect_timeout(&host, port, timeout_ms) -> Int`:
  nonblocking connect with poll on EINPROGRESS,
  SO_ERROR check, and O_NONBLOCK cleared before returning
  the fd; invalid port/timeout or any failure returns -1.
  (Stage 0 additionally requires a string literal host,
  E102; the self compiler accepts any `&String`, borrow
  erased — a known leniency, not a behavior difference for
  valid programs.)

AArch64 translation covers the new syscalls: getrandom
318→278, poll→ppoll (timespec built on the virtual stack),
getsockopt 55→209, fcntl 72→25. A program using both
builtins emits AArch64 that assembles with clang.

## Verification

`scripts/check_deepen13_selfhost.py` (local HTTPS peer:
Python `ThreadingHTTPServer` wrapped in TLS, certificates
from openssl; packages signed with a pure-Python RFC 8032
signer checked against the RFC test vector; no public
network):

- builtins: `os_random` lengths incl. 0/negative/oversize,
  `tcp_connect_timeout` failure modes, arity/type/
  redefinition rejection — identical to Stage 0;
- f-string holes with an import, incl. a Char hole;
- exhaustiveness: valid Option/Result/enum/Bool, Int/Byte/
  Char ranges across the surrogate gap, UInt64 intervals,
  struct/tuple catchall, or-patterns, `@` bindings —
  identical stdout; invalid missing-variant/Bool/range-gap/
  Char-gap/Byte/struct-refutable/tuple-refutable/String/
  guarded-arm/or-pattern — rejected by Stage 0, checker
  (E103) and compiler;
- checker `pkg:` resolution: path dependency accepted with
  declarations visible (unknown package name rejected),
  missing package, cycle, registry range, yanked exclusion
  and exact-yanked refusal, file tamper — all rejected by
  the checker now, not gradual;
- Ed25519: valid signed package accepted by Stage 0, self
  compiler and checker with identical stdout; trusted-key
  policy accepted, untrusted key and
  require-signature-on-unsigned refused; forged, partial,
  unsupported-algorithm, malformed-hex, small-order-key and
  S ≥ L signatures refused by all three;
- HTTPS: signed-package fetch (version selection) by self
  compiler, checker and Stage 0 against the same registry;
  offline verified-cache reuse; IP-literal authority with
  IP SAN; untrusted CA rejected by compiler and checker;
  missing `YEV_REGISTRY_CA_FILE` diagnostic; wrong-hostname
  certificate rejected; https→http downgrade redirect
  refused; relative redirect followed; forged signature
  served over HTTPS refused before caching;
- AArch64 emission for the new builtins assembles with
  clang;
- fixed point: gen-1 compiles `compiler.yev`, gen-2 links
  and compiles it byte-identically (**7,998,106 bytes**,
  up from wave 12's 5,450,169 because the std https graph
  is inlined), gen-2 fetches a signed package over HTTPS,
  rejects a non-exhaustive match, and emits AArch64 that
  assembles.

Regression: wave 8 (476/476), wave 9 (428/428), wave 10
(279/279), wave 11 (187/187) and wave 12 (171/171 with
`SKIP_FIXED_POINT=1`; its fixed point is subsumed by the
wave-13 one) self-host checks, and `cargo test` (78/78).
No Rust code was changed in this track.

## Remaining requirements

### Closable here

- Dial-host resolution depth: the self tools resolve
  localhost, IPv4 literals and `/etc/hosts` entries only;
  other registry hostnames get a clear E101 diagnostic
  naming Stage 0's OS resolver. A DNS-based resolver (the
  self compiler has no `net_resolve` builtin; std/dns.yev
  is the obvious building block) would close this.
- IPv6 registry authorities (`https://[::1]:port`) are
  refused with a clear diagnostic; the TCP runtime is
  IPv4-only.
- Canonical-path depth, lockfile digest/signer full
  verification, and the other wave-12 resolver exceptions
  that were not in this track's scope.
- Checker gradual-typing and imported-body gaps (bodies of
  imported files are not rechecked; unknown types are
  compatible with everything; trait bounds checked for
  existence, not satisfaction). Package entry bodies are
  now registered but still not body-checked.
- Parser integer overflow: a pattern bound above
  `9223372036854775807` with a `u64` suffix (e.g.
  `9223372036854775808u64..`) crashes `parser.yev` with an
  integer-overflow panic (101) while Stage 0, the checker
  and the compiler accept it. Found while writing the
  wave-13 exhaustiveness cases; the check splits UInt64
  coverage at 100 instead. Pre-existing, named here.
- The resolver section exists in two copies
  (`compiler.yev`, `checker.yev`) that must be kept in
  sync by hand; a shared-module mechanism would remove the
  duplication.
- Broader differential corpora (the std library compiled
  by the self compiler wholesale, fuzzed pattern matrices,
  larger package graphs).

### Externally blocked here

- AArch64 link/execute proof: no qemu-aarch64, cross
  linker, or AArch64 hardware on this machine; emission is
  proven only to assemble with clang.
- A public hosted registry: fetching from one is
  implemented and proven against a local peer, but no
  public registry exists to fetch from.
- iOS/macOS targets (need macOS/Xcode).
- Generic classes and the YAML/Markdown/Template tracks
  remain blocked pending Ibrahim's explicit confirmation;
  they were not attempted.
