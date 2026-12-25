# Deepen wave 13 track 3 — QUIC transport for DoQ + multicast operation

Units touched: new `std/quic.yev` (5,946 lines), `std/dns.yev`
(DoQ transport, mDNS multicast operation, IXFR, UPDATE;
+1,246/−3), new `scripts/check_deepen13_quic.py`, this file.
Work in the wave-13 QUIC worktree only; not pushed. Ibrahim
confirmed continuing despite the execution-risk check.

Standard applied (Ibrahim, 2026-12-25): complete each
component ENTIRELY against both spec documents plus
competitor parity; remaining items split into **(a) closable
here, not yet done** and **(b) externally blocked / by
design**. Classification up front, honestly:

- **QUIC transport (`std/quic.yev`): PARTIAL.** A working
  QUIC v1 client+server with TLS 1.3 packet protection,
  streams, flow control, loss recovery, Retry, Version
  Negotiation, key update, DATAGRAM, and a migration
  decision layer, proven against an independent Python
  endpoint in both directions. Not yet competitor-complete:
  no 0-RTT/PSK resumption, no QUIC v2, x25519 key share
  only, one connection per server socket, NewReno without
  pacing (see (a) list).
- **DNS-over-QUIC (RFC 9250): transport closed, PARTIAL
  overall.** DoQ is no longer message-layer only: client
  and server run end to end over real UDP loopback with
  mandatory certificate verification, one stream per query,
  ID 0, padding, stream-reset error naming. Remaining DoQ
  items are the QUIC (a) items above plus 0-RTT policy.
- **mDNS multicast operation (RFC 6762/6763): PARTIAL.**
  Responder/querier over real multicast sockets (join,
  TTL 255, loop, announce/goodbye, QU-bit unicast replies,
  browsing cache with TTL expiry and goodbye removal,
  conflict renaming and probe decision). In this sandbox
  explicit-address `sendto` is refused with `EPERM`, so
  multicast *sending* fails here with that named error and
  the querier's unicast fallback answers instead; multicast
  delivery on a real LAN is (b).
- **DNS IXFR (RFC 1995) + UPDATE (RFC 2136): closed as
  enumerated, PARTIAL overall** (no authoritative zone
  server applying them, no TSIG/TKEY for UPDATE, no
  self-replication).
- **Regex byte mode: not done** — still (a), untouched this
  track (QUIC took the time; IXFR/UPDATE were the optional
  items closed instead).

Verification: `scripts/check_deepen13_quic.py` —
**112 checks, all passing**, against references that share
no code with the YEV implementation:

- A from-scratch Python QUIC v1 endpoint (own AES-GCM and
  ChaCha20-Poly1305, HKDF via `hashlib`/`hmac`, own X25519,
  own ECDSA P-256 sign/verify; primitives checked against
  FIPS-197, RFC 8439, RFC 7748 vectors) interoperating over
  real UDP loopback in both directions: YEV client ↔ Python
  server and Python client ↔ YEV server, across all three
  TLS 1.3 suites (AES-128-GCM, AES-256-GCM,
  ChaCha20-Poly1305), 8 KiB echo streams, DATAGRAM both
  ways, key update initiated by each side, Retry required
  by each side (integrity tag verified by the peer),
  Version Negotiation both ways, small flow-control windows
  (client stops at the window, `MAX_DATA`/`MAX_STREAM_DATA`
  unblock it), and induced loss (withheld handshake flight
  forcing a client PTO probe; withheld ACKs forcing stream
  retransmission) with completion afterwards.
- RFC 9000/9001 wire vectors recomputed in Python and
  compared byte-for-byte: varints, packet-number
  reconstruction (RFC 9000 App. A.3), transport parameters
  (including duplicate and server-only rejection), frame
  encodings, Initial keys (RFC 9001 App. A published
  values), protected packet bytes, Retry packet, Version
  Negotiation packet, stateless-reset token/detection,
  migration decision table, RTT/PTO/loss-delay arithmetic,
  congestion-controller arithmetic.
- YEV↔YEV DoQ with ECDSA and RSA server certificates,
  NXDOMAIN, wrong-CA rejection, wrong-ALPN rejection.
- mDNS: real multicast socket open/join/announce/query;
  here the send is refused `EPERM (1)` by name and the
  unicast fallback answers (`via="unicast-fallback"` is
  reported, not hidden); cache add/lookup/goodbye/expire,
  instance renaming, probe decision.
- IXFR/UPDATE wire formats built independently in Python
  and compared byte-for-byte, live IXFR-over-TCP delta
  exchange, live UPDATE-over-UDP, apply semantics including
  apex SOA protection on delete-all.

Regression checks, all passing after this track:
`check_deepen12_regexdns.py` (1826 REF comparisons),
`check_deepen11_dns.py` (78), `check_deepen11_regex.py`
(402), `check_deepen12_net.py` (327).

Two interoperability bugs were caught by the independent
reference before they could hide behind YEV↔YEV agreement,
and fixed: the QUIC v1 Initial salt and the Retry integrity
key had transposed bytes in the first draft (both endpoints
agreed with each other, neither would have talked to a real
peer). Three more were caught by interop tests: packets too
short for the header-protection sample (PING/ACK-only) now
pad; SOA RDATA 32-bit expire timer was truncated to 16 bits;
the raw DNS parser now accepts the empty RDATA that UPDATE
prerequisites/deletions carry.

## QUIC enumeration vs RFCs

RFC 9000 (transport): long/short headers, varints, packet
numbers and reconstruction, connection IDs (issue/retire,
active limit), transport parameters (encode/decode/validate,
duplicate rejection, server-only enforcement, grease/unknown
ignored, preferred address codec), all frame types including
ACK-ECN, RESET_STREAM, STOP_SENDING, NEW_TOKEN,
MAX_STREAMS/STREAMS_BLOCKED, PATH_CHALLENGE/RESPONSE,
CONNECTION_CLOSE (transport and application), HANDSHAKE_DONE,
DATAGRAM (RFC 9221); stream state machine with reassembly,
FIN, reset; connection and stream flow control with
replenishment on consumption; stream limits; idle timeout;
server anti-amplification (3× before address validation);
Retry with token; Version Negotiation; stateless reset
token/detection/packet; spin bit; coalesced datagrams;
duplicate packet suppression; buffered packets awaiting
keys; migration decision layer (`quic_migration_decide`:
keep/challenge/switch/abandon/reject-disabled/wait, NAT
rebinding suspicion) plus PATH_CHALLENGE validation in the
connection. Client Initial datagrams padded to 1,200 bytes;
server drops smaller client Initials and DCIDs under 8
bytes.

RFC 9001 (TLS): Initial keys from the v1 salt, Handshake and
1-RTT keys via `quic key`/`quic iv`/`quic hp` labels, header
protection (AES-ECB and ChaCha20 masks), AEAD for all three
TLS 1.3 suites, Retry integrity tag, key update (initiate
and respond, next/previous receive keys), `quic_transport_
parameters` extension (0x39), ALPN mandatory, empty legacy
session ID, HelloRetryRequest with cookie both directions,
transport-parameter CID validation (original DCID, initial
SCID, retry SCID), mandatory server certificate verification
(no skip-verify mode exists), optional client certificates,
NewSessionTicket capture. CertificateVerify and Finished
verified by the Python peer independently.

RFC 9002 (recovery): RTT estimator, PTO with exponential
backoff and probes, packet-threshold and time-threshold loss
detection, ACK ranges, CRYPTO/stream retransmission of lost
ranges, NewReno congestion control (initial window, slow
start, avoidance, loss halving; persistent-congestion
collapse approximated).

RFC 9368/9369 (version negotiation / QUIC v2): v2 recognized
in Version Negotiation; no v2 packet protection or
negotiation yet — (a).

Competitor parity reference points: Go `quic-go`, Rust
`quinn`+`rustls`, Python `aioquic`. Against them YEV now has
the same core shape (client/server, streams, datagrams, key
update, Retry, migration decision) but lacks 0-RTT, session
resumption, v2, pacing/CUBIC/BBR, ECN, multi-connection
server demultiplexing, and their years of interop-matrix
hardening. That is exactly the PARTIAL classification.

API shape: blocking calls over `quic_pump` (timers advance
while the application calls pump/API functions — documented,
not hidden). `quic_client_connect`, `quic_server_accept`,
`quic_stream_open/send/recv`, `quic_accept_stream`,
`quic_stream_reset/stop_sending`, `quic_send_datagram/
recv_datagram`, `quic_key_update`, `quic_migrate`,
`quic_close`, stats/identity getters.

Sandbox socket reality, handled by name: explicit-address
UDP `sendto` returns `EPERM` here even on loopback, so QUIC
sending tries `udp_send_to` first and on `EPERM` connects
the socket and uses connected send (unconnected operation
is preserved where the environment permits). In
connected-socket mode migration is reported unavailable by
name rather than faked.

## DoQ / mDNS / IXFR / UPDATE enumeration

RFC 9250: ALPN `doq`, ID 0, two-byte length framing, one
client-initiated bidirectional stream per query, query
padding to 128 bytes in `dns_doq_query_once`, response
validation against the query, malformed stream reset with
`DOQ_PROTOCOL_ERROR`, error-code naming, server answers from
a record set (NXDOMAIN vs NODATA), multiple queries over one
connection. Mandatory certificate verification inherited
from the QUIC client; wrong CA and wrong ALPN proven
rejected.

RFC 6762/6763 operation layer: multicast open (reuse-address
bind, join 224.0.0.251/ff02::fb, TTL 255, loop on), announce
and TTL-0 goodbye, querier with named errors and unicast
fallback (`via` says which path answered, multicast
error/errno preserved even when fallback succeeds), responder
(announce on entry, QU-bit/legacy-port unicast replies,
multicast responses otherwise, goodbye on exit, counters),
browsing cache (TTL expiry, goodbye removal), conflict
handling (instance renaming `Printer` → `Printer (2)`,
probe tie-break decision).

RFC 1995: IXFR query (zone question, client SOA with serial
in authority), response parse (single SOA = up to date,
AXFR-style full zone, delta sequences with deleted/added),
live IXFR over TCP until closing SOA.

RFC 2136: UPDATE build/parse (opcode 5, zone/prerequisite/
update sections), prerequisite encodings (RRset exists/absent,
name in use/not in use, value-dependent RR exists), operation
encodings (add, delete RRset, delete RR, delete all), apply
to a record set with apex SOA/NS protection, live UPDATE
over UDP returning the response rcode.

## Remaining

**(a) closable here, not yet done:**

- 0-RTT and PSK session-resumption handshake (tickets are
  captured only); DoQ 0-RTT policy on top of it.
- QUIC v2 packet protection and version negotiation
  (RFC 9369/9368), including v2 salt/labels/Retry constants.
- Regex byte mode (wave-11 leftover, untouched this track).
- Pacing, HyStart, fuller persistent-congestion handling;
  CUBIC/BBR parity.
- Multi-connection server demultiplexing on one socket;
  stateless-reset responses for unknown CIDs in the server
  loop (helpers exist, not wired into accept).
- Migration data path where sockets permit (preferred
  address adoption, full path validation timing); ECN socket
  surface (counts are always zero today).
- x25519-only key share: secp256r1/secp384r1 shares.
- Draining-period completion on close (abbreviated today);
  stream/connection limit replenishment policy tuning.
- DNS: authoritative server applying IXFR/UPDATE from a
  zone, UPDATE authentication (TSIG/TKEY), self-replication,
  and the other pre-existing DNS (a) items from waves 11/12.
- Self-host compiler parity for the new units.

**(b) externally blocked / by design:**

- Multicast sending/delivery proof in this sandbox:
  explicit-address `sendto` is `EPERM` here; join/leave/TTL/
  loop succeed, send is refused by name, unicast fallback is
  proven. Real-LAN mDNS and interface selection need a real
  network/device.
- Public-Internet DoQ server interop (no external server
  reachable from here); platform resolver/mDNSResponder
  integration.
- AArch64/Android/iOS execution proof of the new code.
- Backreferences/lookaround in regex remain by-design
  exclusions (RE2 parity), unchanged.
