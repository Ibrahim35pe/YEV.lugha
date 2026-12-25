# Deepen wave 12 track 2 — regex scripts/grapheme + DNS Ed448/TSIG/DoQ/mDNS

Units touched: `std/regex.yev`, `std/dns.yev`, new
`scripts/check_deepen12_regexdns.py`, this file, and two
expectation updates in the wave-11 checks for behaviour this
wave deliberately changed (`\p{Arabic}` and `\p{gc=Lu}` are
now valid patterns; DNSSEC algorithm 16 is now supported, so
the fake-key fixture verdict is `bogus`, not
`indeterminate`). Work in the wave-12 copy only; not pushed.

Standard applied (Ibrahim, 2026-12-25): complete each
component ENTIRELY against both spec documents plus
competitor parity; remaining items split into **(a) closable
here, not yet done** and **(b) externally blocked / by
design**. Both units remain **PARTIAL** overall: the wave-11
remainders assigned to this track are closed as enumerated
below, but the other wave-11 (a) items for these units are
still real and are re-listed so nothing is silently dropped.

Verification: `scripts/check_deepen12_regexdns.py` —
**1826 REF comparisons, all passing**. References are
independent of the YEV code: the UCD **15.1.0** files
(`Scripts.txt`, `ScriptExtensions.txt`,
`GraphemeBreakProperty.txt`, `GraphemeBreakTest.txt`,
`emoji-data.txt`, `DerivedCoreProperties.txt`,
`PropertyValueAliases.txt`) re-derived in Python — embedded
table range-count+checksums for all 165 script values
(sc and scx), grapheme/emoji/InCB tables, one full-match
pattern per script, and **all 1187 GraphemeBreakTest cases**
segmented and compared span by span; Python `hashlib`/`hmac`
for SHAKE256/MD5/HMAC and an own RFC 8945 TSIG
signer/verifier (YEV-signed bytes must byte-match the Python
signer; Python-signed messages must verify in YEV, all six
algorithms); an own RFC 8032 Ed448 signer plus an
OpenSSL-generated Ed448 vector embedded in the check; own
DNS wire builders for DoQ/mDNS byte comparisons; a local UDP
peer for mDNS unicast resolution and the one-shot mDNS
responder; outside-developer trials (Arabic script-run
extraction, grapheme-cluster reversal, DNS-SD browse).
Existing suites re-run: `check_deepen11_regex` (402 REF),
`check_deepen11_dns` (78 REF, post-merge),
`check_deepen10_std` (328 REF), `check_engines5`
(all-std coexistence, 80 modules), `cargo test` 78/78.
No Rust touched, so no `cargo fmt` needed.

Note on data provenance: Python `unicodedata` here is
15.0.0 and has no Script property; the script/grapheme
tables were generated from the system UCD 15.1.0 files in
`/usr/share/unicode`, matching the 15.1.0 tables embedded
in wave 11 (`regex_unicode_version()` still `"15.1.0"`).
The check re-derives from those files when present and
falls back to hand vectors for the major scripts when not.

## std/regex.yev — PARTIAL (script + grapheme remainders closed)

Met now (wave 12 additions; wave-11 surface preserved):

- **Every Unicode script in `\p{...}`.** All 165 script
  values of UCD 15.1.0 (163 listed in `Scripts.txt` plus
  `Unknown`, the complement per the file's `@missing`, and
  `Katakana_Or_Hiragana`/Hrkt = Hiragana ∪ Katakana):
  bare name (`\p{Arabic}`), ISO 15924 code (`\p{Arab}`),
  `\p{sc=Arabic}`, `\p{Script=Arabic}`,
  `\p{scx=...}` / `\p{Script_Extensions=...}` (true
  Script_Extensions sets from `ScriptExtensions.txt`, not
  an alias of sc), `\p{gc=Lu}` /
  `\p{General_Category=Lu}`, and `\p{^...}` negation.
  Loose matching (case, `_`/`-`/space ignored, spaces around
  `=`), inside and outside classes, with `&&` intersection.
  Unknown script/property names and `gc=` with a script
  value are invalid patterns, never empty classes.
  Arabic, Latin, Greek, Cyrillic, Hebrew, Han, Hiragana,
  Katakana, Devanagari, Common and Inherited are covered by
  hand vectors and by the per-script generated match.
- **Emoji binary properties**: `Emoji`,
  `Emoji_Presentation`, `Emoji_Modifier`,
  `Emoji_Modifier_Base`, `Emoji_Component`,
  `Extended_Pictographic` (emoji-data.txt 15.1.0) — the
  `\p{Emoji}` example named in the wave-11 remainder.
- **Grapheme clusters (UAX #29).** `\X` in a pattern
  matches exactly one grapheme cluster — a true
  variable-length NFA state, so it never splits a cluster
  to let the rest of the pattern match (unlike a regex
  expansion). Rules GB1–GB999 including GB3 CRLF, GB6–GB8
  Hangul jamo, GB9/9a/9b, **GB9c** Indic conjuncts
  (InCB Consonant/Linker/Extend from
  DerivedCoreProperties.txt) and **GB11** emoji ZWJ
  sequences (Extended_Pictographic), GB12/13 regional
  indicator pairs. All 1187 official GraphemeBreakTest
  cases pass. Segmentation API for spec 20.2's grapheme
  length: `regex_grapheme_spans`, `regex_grapheme_count`,
  `regex_grapheme_clusters`, `regex_grapheme_len_at`,
  `regex_is_grapheme_boundary`, plus `regex_script_of_cp`,
  `regex_is_script_cp`, `regex_script_names`.
  Simulation is now layered with per-thread byte positions
  (a `\X` thread jumps a cluster while other threads advance
  one codepoint; list order stays priority order), in both
  leftmost-longest and leftmost-first/captures modes.
  An invalid UTF-8 byte is its own one-byte cluster and
  forces a break on both sides; `\X` inside `[...]` is
  invalid, as in Perl.
- Behaviour changes: `\p{Arabic}`, `\p{gc=...}` and `\X`
  were invalid patterns before and are valid now (the
  wave-11 check expectations were updated accordingly).
  Everything else is additions-only.

Unmet (a) closable here, not yet done (from wave 11,
unchanged by this track):

- True byte mode (Rust `(?-u)` / `regex::bytes`).
- Full case folding (ß = SS) and Turkic/locale folding;
  normalisation-insensitive matching.
- `\b{start}` / `\b{end}` and other UTS #18 boundary
  assertions; Unicode capture-group names; empty class
  `[]` / `[^]`; CRLF mode `(?R)`; `$`-before-trailing-
  newline option distinguishing `\Z` from `\z`.
- Other binary properties beyond the emoji set and
  Alphabetic/White_Space (e.g. `Uppercase`, `ID_Start`,
  `Join_Control` as `\p` names) — generation is mechanical
  from the same UCD files, not done here.
- POSIX submatch-longest capture semantics; search
  performance shape O(text² × states) worst case;
  `\w`/`\p{...}` table rebuild per compile; set API
  captures/iterator; replacement-by-function count limit;
  find-iterator start offset. Grapheme lookback (GB9c/GB11)
  rescans the current cluster, so a pathological
  mega-cluster is quadratic in cluster length.

Unmet (b) externally blocked / by design:

- Backreferences, lookaround, possessive quantifiers,
  atomic groups: excluded by design (RE2/Rust parity,
  linear time). Nothing in the Unicode work is externally
  blocked; newer UCD data is a regeneration step.

## std/dns.yev — PARTIAL (Ed448/TSIG/DoQ/mDNS remainders)

Met now (wave 12 additions; wave-11 surface preserved):

- **Ed448 (DNSSEC algorithm 16, RFC 8080).**
  `dns_ed448_verify` plus dispatch in
  `dns_dnssec_verify_signature` and
  `dns_dnssec_algorithm_supported(16)`: SHAKE256
  (FIPS 202 Keccak-f[1600], `dns_shake256`) with
  dom4("SigEd448"‖0‖0), Curve448 field arithmetic over
  `crypto_bn` with Solinas reduction (2⁴⁴⁸ = 2²²⁴ + 1),
  canonical-encoding and small-order rejection, S < L,
  cofactorless equation. Verified against an own Python
  RFC 8032 signer, an OpenSSL-generated vector, and an
  end-to-end DNSSEC RRset fixture (`secure`, tampered
  `bogus`). ~0.7 s per verify on this VM, variable-time
  like the other verifiers. Algorithms now verified:
  5, 7, 8, 10, 13, 14, 15, **16**.
- **TSIG (RFC 8945) signing and verification.**
  `dns_tsig_sign` / `dns_tsig_sign_ex` / `dns_tsig_verify`
  / `dns_tsig_parse`: hmac-md5 (incl. the legacy
  `hmac-md5.sig-alg.reg.int` wire name; MD5 implemented in
  the unit), hmac-sha1/sha224/sha256/sha384/sha512;
  MAC over [prior-MAC size+MAC] ‖ message-without-TSIG
  (ARCOUNT decremented) ‖ TSIG variables, so request,
  response (prior = request MAC) and multi-message chains
  where every message carries a TSIG (signed AXFR shape)
  all work through one API. Verification reports
  BADSIG(16)/BADKEY(17)/BADTIME(18, MAC validity reported
  separately)/BADALG(21)/BADTRUNC(22), enforces the
  truncated-MAC floor (≥10 bytes and ≥ half the digest),
  class ANY/TTL 0, TSIG-last placement, uncompressed
  algorithm name, and surfaces signed error responses
  (error field + Other, e.g. BADTIME server time).
  YEV-signed bytes byte-match the independent Python
  signer for sha256 and md5; all six algorithms
  cross-verify.
- **DoQ message layer (RFC 9250).** Two-byte
  length-prefixed stream framing (`dns_doq_encode`,
  `dns_doq_decode_stream` with partial-trailing-frame
  handling and protocol-error reporting), Message ID 0
  enforcement, query construction with EDNS padding to a
  target length (`dns_doq_build_query`), response
  validation, ALPN `doq`, port 853, and the
  DOQ_* error-code registry.
- **mDNS / DNS-SD (RFC 6762/6763) codec and logic.**
  `.local` detection; query construction (ID 0, RD clear,
  QU bit, multiple questions); response/announcement
  construction (QR+AA, no question, cache-flush bit
  helpers); known-answer suppression (TTL ≥ half rule);
  probing (proposed records in authority) with the
  lexicographic simultaneous-probe tie-break;
  DNS-SD instance naming with presentation escaping and
  the `_services._dns-sd._udp` enumeration name;
  answer matching over multi-question queries with
  silence on no match; unicast `.local` resolution and a
  one-shot responder over the UDP runtime, both proven
  against a local peer. Supporting fix: `dns_encode_name`
  now parses RFC 1035 presentation escapes (`\.`, `\\`,
  `\ `, `\DDD`), the inverse of `dns_escape_label`, which
  DNS-SD instance names with spaces/dots require; plain
  unescaped names keep the previous strict validation.
  Also fixed: `dns_rcode_name` 17–22 were shifted by one
  against the RFC 6895 registry (now BADKEY/BADTIME/
  BADMODE/BADNAME/BADALG/BADTRUNC; 23 BADCOOKIE unchanged).

Unmet (a) closable here, not yet done:

- **QUIC transport for DoQ**: handshake, streams, flow
  control, congestion control, 0-RTT, connection migration
  — there is no QUIC engine in std at all; the message
  layer above is ready to run over one. This is the bulk
  of RFC 9250 in practice and is not claimed.
- **mDNS multicast operation**: group membership
  (224.0.0.251/ff02::fb), TTL 255, interface selection and
  multicast send/receive need runtime socket options that
  do not exist (`udp_*` has no setsockopt surface). Also
  not done: continuous browsing/cache with TTL expiry and
  goodbye handling, conflict-driven renaming loop, and
  DNS-SD subtype enumeration beyond the naming helpers.
  The check attempts multicast join+send and reports the
  environment result (here: explicit-address `sendto` is
  refused by the sandbox, EPERM, as in wave 11; connected
  UDP is the proven path).
- TSIG multi-message envelope where intermediate messages
  carry **no** TSIG (running-digest form, RFC 8945 5.3):
  only the TSIG-on-every-message chain is implemented.
  No TKEY negotiation.
- From wave 11, unchanged: DNSSEC algorithms 1/3/6/12 and
  252–254, DS digest type 3; iterative recursion from the
  root with QNAME minimisation; IXFR; DNS UPDATE;
  DoH over HTTP/2; DNAME synthesis simplification;
  response rate limiting; ECS policy; EDE generation;
  cookie secret management.

Unmet (b) externally blocked:

- Platform resolver integration (nsswitch, mDNSResponder,
  Android DnsResolver, Windows DNS API); hostname/IPv6
  dialing limits of the runtime primitives; anything
  requiring a public resolver/zone (all peers are local
  fixtures); multicast on a real LAN interface (needs both
  the runtime socket options above and a network that
  permits it — sandbox `sendto` is EPERM here).

## Numbers

- `check_deepen12_regexdns.py`: 1826 REF comparisons
  (165 scripts × sc/scx table checksums + per-script match,
  1187 GraphemeBreakTest cases, script/grapheme curated
  cases, SHAKE/MD5/HMAC, Ed448 ×3 signers, DNSSEC Ed448
  RRset, TSIG 6 algorithms + chaining/errors/truncation,
  DoQ framing/padding/validation, mDNS codec/logic/network,
  outside trials), all passing in ~28 s.
- Changed: `std/regex.yev` (4734 → 7203 lines, of which
  ~2000 are the generated UCD 15.1.0 script/grapheme/emoji
  tables), `std/dns.yev` (6663 → 8332 lines), new
  `scripts/check_deepen12_regexdns.py`, this file, and the
  two wave-11 check expectation updates named above.
  No compiler/runtime changes; nothing pushed.
