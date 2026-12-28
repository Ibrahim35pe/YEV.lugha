# Closure 60-b — std libraries completeness/correctness

Scope: 7 libraries not covered by the batch 48–59
library tracks — `hash`, `x509`, `contracts`,
`files_share`, `plugin`, `android_decisions`,
`secure_files_adapter`. Method: differential oracles
(Python `hashlib`/`ipaddress`/`datetime`/`unicodedata`,
RFC 5280/4291/7693, the npm semver range grammar,
Windows reserved-name rules), the units' own documented
contracts, Arabic/UTF-8 edge cases, overflow/INT_MAX,
invalid-input acceptance and round-trips. Every defect
below was verified by running it before fixing.
Additions only, no new units (still 118).

## Fixed (7 libraries)

1. **hash** — the OpenSSL/hashlib spellings
   `blake2b512` / `blake2s256` (from `BLAKE2b-512`) did
   not resolve by name, although the analogous
   `sha512256` did; they now resolve in the algorithm,
   digest-by-name and keyed registries. The digest
   surface itself matched `hashlib` everywhere probed:
   Arabic text, block-boundary lengths (55–1000) for
   SHA-2/SHA-3/MD5/SHA-1/BLAKE2, keyed BLAKE2, tree
   parameters, PBKDF2/HKDF/HMAC (incl. Arabic
   password/salt), CRC/Adler combine, SipHash-2-4
   reference vectors, streaming splits.
2. **x509** — validity-time parsing accepted Feb 29 in
   common years, Feb 31 and Apr 31 (rolling silently
   into the next month, shifting a validity window)
   and zone offsets `+99:00` / `+00:60`.
   `x509_ipv6_text` trapped on a non-16-byte address
   (e.g. the `[]` an unparseable literal yields).
   Leading-zero IPv4 octets (`01.2.3.4`, octal in some
   parsers) were accepted while the RFC 4291 embedded
   form `::ffff:1.2.3.4` was refused. The OID encoder
   pushed the first subidentifier as a single byte —
   1079 for `2.999`, a continuation-bit byte for
   `2.48`..`2.175` — and accepted non-canonical
   `01.2`; it is base-128 now.
3. **contracts** — `contract_require_len_between`
   counted bytes, so a 5-letter Arabic name measured
   10 and failed a 5..5 length contract; it counts
   codepoints now (invalid bytes one each).
   `contract_is_blank` knew only ASCII space, so a
   clause named with NBSP / U+2003 / U+3000 was not
   blank; it follows Unicode White_Space now (ZWSP
   still is not whitespace). The linear prover matched
   hand-checked verdicts on 45 cases (abs/min/max/
   clamp, implication, disjunction, gcd refutation).
4. **files_share** — grant and bookmark expiry trapped
   (`now + ttl`) at `now` near INT_MAX; expiry
   saturates. Filename sanitization missed the
   reserved `CON .txt` (Windows strips trailing spaces
   from the stem), `COM0`/`LPT0` and
   `CONIN$`/`CONOUT$`. Share-link validation accepted
   ports above 65535 and port 0, and host labels
   starting or ending with a hyphen (`a.-b.com`,
   `example-.com`); labels are now 1–63 bytes with
   alphanumeric ends.
5. **plugin** — the npm range grammar refused
   whitespace after an operator (`>= 1.2.3`, `~ 1.2`)
   and a leading `v` (`v1.2.3`, `=v1.2.3`, hyphen
   bounds). An invalid range such as `1.2.3 ||`
   reported `plugin_range_valid=false` yet still
   satisfied 1.2.3 through its one good set; an invalid
   range now satisfies nothing. Semver precedence,
   prerelease gating and the partial/caret/tilde/
   hyphen expansions matched npm on the probed matrix.
6. **android_decisions** — a visible-password field
   allowed suggestions and learning, and TYPE_NULL
   (class 0) got suggestions; both are now treated as
   non-learning. The IME manifest fragment did not
   XML-escape the service class/label, so a quote
   broke out of the attribute and injected arbitrary
   manifest attributes. Language-split choice was
   case-sensitive (`ar-eg` device vs `ar-EG` split,
   `ar_EG` likewise) and never fell back to a
   same-language region split (`pt-PT` for `pt-BR`);
   BCP 47 matching is case-insensitive now with that
   fallback. IME UTF-16 offsets over Arabic/emoji and
   density buckets were correct.
7. **secure_files_adapter** — FileProvider authority
   validation refused hyphens although it claims LDH
   labels (`com.my-app.fileprovider` was rejected),
   while labels could start with a digit/underscore
   or exceed 63 bytes; labels now start with a letter,
   are 1–63 LDH/underscore bytes, and do not end in a
   hyphen. A share plan accepted `attachment_count`
   below 1. Arabic share paths percent-encode
   correctly.

## Audited, no defect found (documented semantics kept)

- **hash** — see (1); weak-algorithm gating, XOF
  length refusal and invalid byte-list refusal were
  correct.
- **plugin** — manifest/permission/quota paths and
  the semver invalid-form matrix (leading zeros,
  empty identifiers, build metadata) behaved as
  documented.
- **files_share** — quota/LRU eviction, grant
  expiry/revocation boundaries, chunk arithmetic at
  INT_MAX, symlink loop refusal and traversal refusal
  were correct.

## Verification

`scripts/check_closure60_b.py` (sequential): source
markers, 118 units with example + doc page each,
Python oracles, and one probe per unit asserting every
fix plus Arabic behaviour — **0 failures**. The seven
units' `examples/std/*.yev` run clean.
`check_closure33_a` (plugin) passes 38/38 and
`check_closure11_stage1013` passes 123/123.
`check_closure10_stage69` passes 26/28 with the same
two pkg-graph failures on the untouched base tree
(pre-existing, unrelated to these units). New helper
functions (`contract_codepoint_len`, `fsh_expiry`,
`and11_xml_escape_attr`, `and11_locale_lower`,
`x509_oid_pow10`) mean `docs/std/*.md` regeneration is
due at merge, as in prior batches; no doc pages were
edited here.
