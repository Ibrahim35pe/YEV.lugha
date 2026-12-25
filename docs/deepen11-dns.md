# Deepen wave 11 — DNS completion (`std/dns.yev`)

Classification: **PARTIAL** (honest). The wave-10 unmet (a)
list for DNS is closed except the items named under
"Unmet (a)" below; the wave-10 unmet (b) UDP/timeout items
are implemented against the parallel runtime track's
builtins and become testable at merge (see "Merge
dependencies"). Nothing here is claimed complete against
the full documents: `yev.net` 20.7 as a whole (HttpClient,
WebSocket, Socket, …) is other units' scope.

Evidence: `scripts/check_deepen11_dns.py` — independent
Python signer/authoritative peers (own wire codec, own
ECDSA/RSA/Ed25519/P-384 signing, own NSEC/NSEC3 chains),
local TCP/DoT/DoH peers, REF comparisons against Python
references. Pre-merge run: **PASSED, 76 REF comparisons**
(UDP section stripped, UDP checks reported skipped).
Post-merge run of the same script is the UDP evidence and
must be run after the runtime track lands.

## Document requirements

- Spec 20.7 `yev.net`: `resolveHost(name)` —
  `dns_resolve_host` (system nameservers + search domains
  from `/etc/resolv.conf`, policy resolver, A+AAAA), plus
  `dns_lookup_host` (Go `LookupHost` shape, CNAME-chasing).
- Network Engine (spec ch. 17 table): the wire codec,
  resolver, server-side builder and one-shot servers below.
- Mobile 7.3: timeouts (UDP receive deadline, TCP socket
  timeout — runtime track), retry with exponential backoff
  and jitter (`dns_backoff_ms`, OS-CSPRNG jitter sample),
  multi-server failover, search domains with `ndots`,
  TLS by default for the encrypted transports with
  mandatory certificate verification and no skip-verify
  mode (DoT/DoH refuse empty trust anchors).
- Competitor parity target: Go `net` resolver, dnspython,
  Rust hickory/trust-dns.

## Met now (wave 11 additions; wave-10 surface unchanged)

Wire / records:

- Raw layer: `dns_parse_message_raw` keeps raw +
  canonical (RFC 4034 §6.3) RDATA per record, canonical
  owner wire, structured EDNS options; two OPT records or
  malformed EDNS options are errors. Presentation parser
  gained DNAME, NSEC3, NSEC3PARAM, TLSA, SMIMEA, SSHFP,
  CDS, CDNSKEY formatting; type/rcode registries extended
  (NAPTR…URI, TA/DLV, BADCOOKIE…), `dns_type_from_name`
  incl. `TYPE123` form.
- Structured decoders: `dns_parse_ds`, `dns_parse_dnskey`
  (flags/SEP/revoked/key tag), `dns_parse_rrsig`,
  `dns_parse_nsec`, `dns_parse_nsec3` (opt-out flag),
  type-bitmap parse/build, `dns_parse_svcb` (structured
  SvcParams: mandatory/alpn/no-default-alpn/port/
  ipv4hint/ech/ipv6hint/dohpath text, strictly-increasing
  key and value-shape validation), EDNS option
  builders/parsers (NSID, ECS RFC 7871 build+parse,
  COOKIE, PADDING), `dns_build_query_edns`.
- Builders/server: RDATA builders (A, AAAA with full IPv6
  text parsing, name, MX, SRV, TXT, SOA, CAA),
  `dns_make_record`, `dns_build_message`,
  `dns_build_response` (id/opcode/RD/CD echo, EDNS OPT
  answer with extended rcode, TC truncation to a byte
  budget), `dns_build_error_response`,
  `dns_serve_once_tcp`, `dns_serve_once_udp` (runtime
  track).
- Canonical ordering `dns_wire_compare` (RFC 4034 §6.1),
  label/wire helpers, base32hex encode/decode.

DNSSEC validation (RFC 4035 §5, RFC 6840, RFC 5155):

- Algorithms verified: **5 RSASHA1, 7 RSASHA1-NSEC3-SHA1,
  8 RSASHA256, 10 RSASHA512** (own PKCS#1 v1.5 over
  `crypto_bn`, modulus ≥ 1024 bits), **13 ECDSAP256SHA256**
  (`std/crypto.yev`), **14 ECDSAP384SHA384** (new Jacobian
  P-384 over `crypto_bn`, ~0.5 s/verify on this VM),
  **15 ED25519** (new RFC 8032 verification over the
  Curve25519 field ops, small-order rejection, ~0.12 s).
  DS digest types **1 SHA-1, 2 SHA-256, 4 SHA-384**;
  key-tag computation; DS↔DNSKEY matching.
- `dns_validate_rrset`: canonical signed data with
  wildcard owner reconstruction, RDATA canonical ordering
  and de-duplication, signer/zone/key-tag/algorithm
  matching, revoked/protocol checks, RRSIG validity window
  with serial-number arithmetic. Outcomes are exactly
  `secure` / `bogus` / `insecure` / `indeterminate`;
  unsupported algorithms yield `indeterminate`, never a
  guessed verdict.
- Denial of existence: NSEC NXDOMAIN (covering +
  wildcard-covering, closest-encloser derivation), NODATA,
  wildcard NODATA, empty non-terminal, no-DS at delegation;
  NSEC3 closest-encloser proof (NXDOMAIN/NODATA/wildcard),
  opt-out spans → `insecure`, inconsistent parameters →
  `bogus`, iterations > 150 → `insecure` (RFC 9276),
  SHA-1 iterated hashing with salt. Only RRSIG-validated
  NSEC/NSEC3 records are used as proof.
- Chain validation: `dns_resolve_validated_tcp` — trust
  anchor (DS or DNSKEY form), zone-cut walk (DS validated
  by parent keys, DNSKEY matched to DS and self-signed),
  proven no-DS/opt-out delegation → `insecure`, answer
  RRset validation, wildcard existence proof, CNAME/DNAME
  recursion (depth-capped), NXDOMAIN/NODATA denial
  validation, human-readable chain log. The `server` must
  answer for every zone on the path (recursive resolver
  with CD=1 or authoritative for the subtree); iterative
  recursion from the root is not done (below).

Transports / resolver:

- TCP: `dns_resolve_tcp_ex` (EDNS 1232, RD/CD/DO control,
  cryptographic query ID via `os_random`), policy resolver
  over TCP (`dns_resolve_policy_tcp`: search candidates,
  server rotation, SERVFAIL/REFUSED failover, NXDOMAIN
  next-candidate, backoff+jitter sleeps).
- UDP (runtime track, marked section): connected-socket
  query with receive deadline, mismatched-packet ignoring
  until deadline, **TC-bit fallback to TCP**,
  `dns_resolve_policy` (full mobile-7.3 policy over UDP),
  TCP/UDP socket timeouts (`dns_resolve_tcp_timeout`).
- DoT (RFC 7858): `dns_resolve_dot` over `std/tls.yev`,
  ALPN `dot` required (server not selecting it is
  rejected), mandatory verification against caller trust
  anchors, length-prefixed framing, id/question validation.
- DoH (RFC 8484): `dns_resolve_doh` GET (`?dns=`
  base64url, no padding) and POST
  (`application/dns-message`), query ID 0, status +
  Content-Type enforcement, chunked bodies, mandatory
  verification, ALPN `http/1.1`. Pure helpers
  `dns_doh_get_path` / `dns_doh_build_request` /
  `dns_doh_parse_response` are offline-testable.
- AXFR (RFC 5936): `dns_axfr` over TCP, multi-message
  stream until closing SOA, per-message id/question/rcode
  validation.
- Lookup surface: `dns_lookup_records`, `dns_lookup_host`,
  `dns_resolve_host`, `dns_lookup_text` (MX/SRV/TXT/NS/…),
  `dns_lookup_addr`, `dns_lookup_svcb`.

## Unmet (a) — closable here, not done

- DNSSEC algorithms **16 ED448** (needs SHAKE256 + Ed448
  field arithmetic), 1 RSAMD5, 3/6 DSA, 12 GOST, 252–254
  private/indirect; DS digest type 3 (GOST). All yield
  `indeterminate` today.
- Iterative (recursive-from-root) resolution with
  delegation following, glue handling, QNAME minimisation
  (RFC 9156), and root-anchor management; the validator is
  a stub against one server.
- TSIG (RFC 8945) signing/verification, hence signed AXFR;
  IXFR client; DNS UPDATE (RFC 2136) client/server.
- DoH over HTTP/2 (RFC 8484 allows it; `std/http2.yev` is
  a server engine here) and DoQ (RFC 9250, needs QUIC).
- mDNS / DNS-SD (RFC 6762/6763) — closable once UDP lands,
  not implemented.
- DNAME target synthesis in the validator is simplified
  (recurses on the target zone name, not the synthesized
  owner); wildcard proof for NSEC3 answers covers the
  closest-encloser form only.
- Response rate limiting / amplification defences on the
  one-shot servers; they are building blocks, not a
  production authoritative server (no zone file loading,
  no notify, no catalog zones).
- EDNS Client Subnet *policy* (when to send ECS), EDE
  (RFC 8914) generation on the server side, DNS Cookies
  server secret management (option codec exists).
- `dns_resolve_host` uses TCP policy pre-merge; switching
  it to the UDP policy is a one-line merge-time change.

## Unmet (b) — externally blocked

- Platform resolver integration beyond `resolv.conf`
  parsing (nsswitch, mDNSResponder, Android `DnsResolver`,
  Windows DNS API) is platform work.
- Dialing by hostname for DoT/DoH/TCP/UDP servers:
  `tcp_connect` (and presumably `udp_connect`) accept
  `localhost` or a dotted IPv4 literal, so a DoT/DoH
  endpoint given as a name must be resolved first with this
  unit; IPv6-literal dialing depends on the runtime.
- Anything requiring a public resolver/zone is untested
  here by design: all peers are local fixtures.

## Merge dependencies (runtime track)

The section between `// WAVE11-RUNTIME-BEGIN` and
`// WAVE11-RUNTIME-END` in `std/dns.yev` calls exactly:
`udp_bind(port)`, `udp_connect(fd, host, port)`,
`udp_send(fd, data)`, `udp_send_to(fd, host, port, data)`,
`udp_recv(fd)`, `udp_recv_from(fd)`, `udp_peer_host(fd)`,
`udp_peer_port(fd)`, `udp_close(fd)`, `udp_local_port(fd)`,
`tcp_set_timeout(fd, ms)`, `udp_set_timeout(fd, ms)` —
Int/String/Bool conventions mirroring `tcp_*`, recv
returning `""` on timeout. Every call is isolated in a
`dns_rt_*` wrapper, so a signature adjustment at merge
touches one place. Until merge, **any program importing
`std/dns.yev` fails to compile** on the unknown builtins
(verified: wave-10 `check_deepen10_std.py` fails with
exactly those 12 unknown-function errors and nothing
else); `check_deepen11_dns.py` strips the marked section
for its pre-merge checks and must be re-run post-merge —
that run covers UDP resolve, TC→TCP fallback, policy
timeout/retry, TCP timeout, and `dns_serve_once_udp`.

Import graph: `dns.yev` now imports `tls.yev` and
`http.yev` (DoT/DoH). No cycle (`https.yev` does not
import `dns.yev`); name collisions avoided by the `dns_`
prefix. Cost: importing `dns` now compiles the TLS stack.
