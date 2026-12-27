# Closure batch 34 track A — yev.net runtime UTS #46 + DNSSEC

Ibrahim explicitly confirmed this previously blocked work:
UTS #46 IDNA processing in the runtime resolver path and
DNSSEC validation in the resolver. Base `f2ace2c`, branch
`closure34-a`. Additions only; no new std units (118 units
unchanged); no push.

## Named remainders found

In `docs/CLOSURE_PASS.md` and the closure audits the item
was carried as blocked: “yev.net runtime (UTS #46/DNSSEC)”.
Probing the base tree showed exactly what that meant:

- Runtime IDNA (wave 13) was a declared UTS #46 subset:
  ASCII + Latin-1/Greek/Cyrillic simple lowercasing and LDH
  validation, no mapping table, no bidi/joiner/context
  rules, no A-label spoof validation — and the resolver
  only applied it when a non-ASCII byte was present, so
  pure-ASCII names were never validated or case-folded by
  it. Examples at base: `ＡＢＣ.com` encoded to a punycode
  label instead of `abc.com`, `☃.com` was accepted,
  `xn--a-ecp.ru` (spoofed A-label) was accepted.
- The runtime resolver (wave 12) sent plain UDP DNS: no
  EDNS, no DO/CD bits, no DS/RRSIG/NSEC/NSEC3 validation,
  no trust anchor. `std/dns.yev` already contained
  extensive DNSSEC validation logic in YEV, but it was not
  wired into the dial/resolve path and had no built-in
  root anchor, so `net_resolve`/dial trusted whatever the
  nameserver returned.

## What was implemented

One hand-written x86-64 assembly block,
`runtime/closure34a.inc`, spliced verbatim into
`runtime/yev_rt.s`, `runtime/yev_rt_syscall.s`, and the
self-host compiler's embedded runtime in
`selfhost/compiler.yev` by `scripts/splice_closure34a.py`
(`--check` verifies all three copies are in sync).
Generated tables come from
`scripts/gen_closure34a_tables.py` (Python `idna` package
tables + `unicodedata`; root-anchor DS verified against
`/usr/share/dns/root.ds`).

### UTS #46 in the resolver path

- `yev_w34_idna_encode` is full UTS #46 **nontransitional**
  processing: complete mapping table, IDNA2008 derived
  properties (PVALID/CONTEXTJ/CONTEXTO), joining types,
  bidi classes and RFC 5893 bidi rules, CONTEXTJ/CONTEXTO
  rules, combining classes, NFC decomposition/composition
  (Hangul algorithmic), STD3 rules on.
- One declared deviation, kept for resolver compatibility:
  underscore is accepted in labels (service names such as
  `_dmarc.example.com`), as the wave-12 resolver always
  allowed. Everything else follows the oracle.
- A-labels (`xn--…`) are punycode-decoded; the U-label
  must be NFC, valid, contain non-ASCII, and re-encode
  byte-identically, so spoofed A-labels are rejected.
- Empty labels rejected; a single trailing root dot is
  preserved; bare `.` rejected; label cap 63, total cap
  254 including trailing dot.
- The resolver now runs UTS #46 encode for **every** host
  name, including pure ASCII, before any DNS query;
  `net_idna_to_ascii` calls the same code.

### DNSSEC validation in the resolver

- `yev_w12_dns_resolve` is now a wrapper: the plain
  wave-12 body is renamed `yev_w12_dns_resolve_plain`, and
  by default resolution goes through the validating stub
  `yev_w34_dns_resolve_validated`. Search-domain
  candidates use the same path.
- Queries carry EDNS (UDP size 4096, DO=1) and CD=1; the
  upstream AD bit is never trusted. Random query ID,
  question/ID matching, connected UDP with up to 3 sends,
  TCP fallback on the TC bit, response cap 65,535 bytes.
- Chain of trust walked from the built-in root anchor
  (IANA KSK-2017 tag 20326 and KSK-2024 tag 38696, DS
  digest type 2) label by label: DS at each zone cut is
  validated with the parent zone's keys, the child DNSKEY
  RRset must contain a DS-matched key that self-signs the
  RRset, then that zone's keys validate the next cut or
  the final answer.
- RRSIG validation: canonical RRset ordering and rdata
  (RFC 4034 §6.3 name compression rules for NS/CNAME/PTR/
  DNAME/SOA/MX/SRV/RRSIG/NSEC), signer = zone, labels /
  wildcard substitution, inception/expiration with 300 s
  skew (serial arithmetic), key-tag matching.
- Algorithms 5, 7 (RSA-SHA1), 8 (RSA-SHA256), 10
  (RSA-SHA512), 13 (ECDSA P-256/SHA256), 14 (ECDSA
  P-384/SHA384), 15 (Ed25519), implemented in assembly:
  SHA-1/256/384/512, a 5120-bit bignum (modmul/modexp),
  Jacobian EC arithmetic, extended twisted-Edwards
  arithmetic. DS digest types 1 (SHA1), 2 (SHA256),
  4 (SHA384).
- Denial of existence: NSEC (exact NODATA, covering,
  empty non-terminal, closest encloser, wildcard) and
  NSEC3 (iterated salted SHA1, base32hex owners,
  closest-encloser/next-closer/wildcard proofs, opt-out),
  plus wildcard answer proofs. CNAME and DNAME chasing
  (max 8 hops) revalidates each target; once a hop is
  proven insecure the final status stays insecure.
- Fail-closed: bogus or indeterminate data returns **no
  addresses**, even if the other address family validated.
  A proven insecure delegation (no DS, or NSEC3 opt-out)
  resolves normally and is reported as insecure.
- New builtin `net_dnssec_last_status()` (checker, LSP,
  YIR whitelist) and `net_dnssec_status_name()` in
  `std/net.yev`: 0 none, 1 secure, 2 insecure, 3 bogus,
  4 off.
- Overrides (read once from the environment):
  `YEV_DNSSEC=off` selects the plain wave-12 stub;
  `YEV_DNS_NAMESERVER="ip[:port]"` / `"[v6]:port"`
  replaces the `/etc/resolv.conf` server list;
  `YEV_DNSSEC_ANCHOR="zone=tag,alg,digest,hex[;…]"`
  replaces the root anchor. Malformed override values
  fail closed (status 3) instead of falling back.
- `/etc/hosts`, `localhost`, and IP literals are not DNS
  and are not validated. Resolver state is process-global
  BSS, as before; resolution is not thread-safe.

## Verification

`scripts/check_closure34a.py` (self-contained, no external
network; crafted signed zones served on loopback,
OpenSSL-generated keys):

- **45/45 checks passed**, including:
  - runtime copies in sync (libc/syscall/self-host);
  - 21/21 UTS #46 named vectors through a YEV program;
  - UTS #46 differential vs Python `idna`
    (`uts46=True, std3_rules=True`): **14,994 cases,
    0 mismatches** (deterministic sample; a larger manual
    run during development covered 86,960 cases, also
    0 mismatches);
  - signature vectors from OpenSSL for algorithms
    5, 8, 10, 13, 14, 15: valid=1, tampered=0;
    unsupported algorithm returns -1;
  - outside-developer example `examples/closure34_a.yev`
    in own-linker mode: secure A+AAAA, CNAME, wildcard,
    DS delegation to an Ed25519 subzone, proven-insecure
    delegation, secure NXDOMAIN, and an Arabic U-label
    (`مثال.test`) resolved through its A-label;
  - DNAME ancestor, invalid U-label failing before DNS,
    `YEV_DNSSEC=off` status 4, malformed anchor and
    malformed nameserver failing closed;
  - `delv` (BIND 9.18) independently validating the same
    crafted zone (“fully validated”);
  - tamper modes all bogus/fail-closed: flipped signature
    byte, substituted A record, expired RRSIG, flipped
    DS digest;
  - RSA-signed zone, ECDSA P-384 zone, and an NSEC3
    opt-out zone (secure answer/CNAME/wildcard/NXDOMAIN,
    opt-out delegation reported insecure);
  - TCP fallback on TC bit; example also built and run
    with `--linker=cc` (libc runtime).

Also verified on the final tree: `cargo fmt --check`
clean, `cargo test --release` **148/148**,
`scripts/check_closure_stage11.py` **139/139**, and
`scripts/check_closure32_b.py` **234/234** including the
self-host fixed point byte-identical (21,253,017 bytes
gen-2 assembly), which proves the embedded runtime copy
assembles and links through the self-host path.
`scripts/check_deepen13_net.py` fails at its AArch64
self-compiler step on a pre-existing unsupported
`lock inc` in the embedded runtime (present at base
`f2ace2c`, unrelated to this block).

Bugs found by this testing and fixed: bignum remainder/
modadd/modsub precision overflow at limb boundaries,
ECDSA/Ed25519 scalar clobbering by point-op temporaries,
a swapped `bn_to_bytes` argument in `modexp_bn`, Ed25519
hash input overwriting the signed-data buffer, the DS
child name being clobbered by response parsing
(`tmpa` aliasing), RRSIG time comparison not
sign-extending the serial difference (expired signatures
were accepted), and `nsec3_params` losing the record
pointer across a `memcpy` (all NSEC3 proofs were bogus).

## Honest remainders

- **AArch64 parity**: the AArch64 runtime still uses the
  platform `getaddrinfo`; UTS #46/DNSSEC there is only
  available via the portable `std/net_idna.yev` /
  `std/dns.yev` surfaces. x86-64 (libc, syscall, and
  self-host embedded) is the validated path.
- Unsupported DS algorithm/digest at a delegation fails
  closed (bogus) rather than being proven insecure as
  RFC 4035 §5.2 allows for unsupported-only DS sets.
- The DNSKEY revoked flag is not checked; the SEP flag
  is not required for a DS-matched key (DS match is
  sufficient). No RFC 5011 automated trust-anchor
  rollover: the root anchor is static (KSK-2017 +
  KSK-2024) with the environment override as the update
  mechanism.
- Search-domain semantics: a bogus candidate returns no
  addresses and the existing search logic may try the
  next candidate; bogus is not terminal across candidates.
- With a custom subtree anchor, a CNAME/DNAME target
  outside the anchor zone fails closed (bogus); with the
  default root anchor this cannot happen.
- Caps, all fail-closed: 256 records/response, 16 keys,
  16 DS records, 60,000-byte signed data, NSEC3
  iterations > 150 (DS query → insecure, other qtypes →
  bogus, per RFC 9276 practice), RSA modulus 128–512
  bytes. No response cache; RRSIG original-TTL vs record
  TTL mismatch is not checked (cache-style tolerance).
- YEV's own assembler mis-encodes
  `mov dword ptr [mem], imm` as a qword store (found via
  this work); the closure34a block avoids that form.
  Fixing the assembler itself is outside this track.
- Counter unchanged: 118 std units, no promotion claimed
  here — whether yev.net now counts as complete except
  device proof is for the parent audit to decide.
  Phone/device proof remains last.
