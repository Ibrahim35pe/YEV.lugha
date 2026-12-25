# Deepen wave 13, track 2: networking remainders

Closes the wave-12 (a) remainder list for the Network
engine / `yev.net` (docs/deepen12-net.md) as far as this
environment allows. Classification stays **PARTIAL** for
both the engine and the library in the documents' full
sense (0 of 31 spec chapters / 0 engines complete); what
changed is that every named wave-12 networking remainder
now has a working, tested implementation or a named,
classified gap below.

Check: `scripts/check_deepen13_net.py` — **301 checks**
(real Python peers on IPv4/IPv6 loopback, both x86-64
runtimes, self-host differential, LSP, AArch64 assembly).
Regression: `scripts/check_deepen12_net.py` — 327 checks,
unchanged. Self-host fixed point re-verified by
`scripts/check_deepen12_selfhost.py`.

## Requirement enumeration

From the spec documents (Network engine, §20.7 `yev.net`,
mobile Permission Broker), the wave-12 remainder list, and
competitor parity (Go `net`, Rust `std::net`/tokio,
Python `socket`):

| Requirement | State |
|---|---|
| Self-host checker/compiler/runtime parity for net builtins | Done: all 103 (18 older + 44 wave-12 + 41 wave-13) in self checker (arity/type, redefinition rejected), self compiler (generic lowering), embedded runtime (wave-12+13 blocks adapted to self String/List layouts); differential vs Stage 0 identical stdout; AArch64 translator covers the runtime (poll→ppoll shim, 16 new syscall mappings) and clang-assembles |
| Typed errors | Done: `NetErrorKind`/`NetFailure` + `Result<_, NetFailure>` forms for dial/listen/accept/send/recv/resolve in `std/net.yev`; EOF vs timeout vs refused distinguished (error slot cleared before recv; `tcp_recv`/`tcp_send` now record errno) |
| Absolute deadlines | Done: `tcp_connect_deadline` (overall bound), `tcp_accept_deadline`, `sock_set_read/write_deadline`, std `net_deadline_after/remaining/expired`, recv-exact with deadline; `time_ms()` epoch |
| Parallel Happy Eyeballs (RFC 8305) | Done: `tcp_connect_happy(host, port, timeout, delay)` interleaves families, staggered attempts, first success wins, losers closed, winner blocking; deadline dial uses it with 250 ms stagger |
| Search domains / ndots | Done (x86-64 resolver): `/etc/resolv.conf` `search`/`domain`/`options ndots`, glibc candidate order, `net_search_domains()` exposes config, std candidate helper |
| IDNA / punycode | Done (x86-64): resolver encodes non-ASCII hosts, `net_idna_to_ascii` builtin, std `net_idna_to_unicode` decode; declared subset below |
| Async/actor integration | Done: `tcp_dial_async`/`tcp_dial_happy_async`/`tcp_accept_async`/`tcp_recv_async`/`udp_recv_async`, channel producers for `select`, `TcpListenerActor`/`UdpConnActor`, nonblocking `tcp_connect_start`+`sock_connect_result`+poll |
| Cancellation of blocked receive | Done: `net_cancel_new/signal` eventfd + `sock_poll_cancel`; std cancellable TCP/UDP recv returning Cancelled/Timeout/Data/Eof/Failed |
| Scatter/gather | Done: `tcp_send_parts` (writev, partial-write loop), `udp_send_parts` (sendmsg, one datagram), `List<String>` builtin kind |
| Batched datagrams | Done: `udp_send_batch` (sendmmsg), `udp_recv_batch` (recvmmsg, binary-safe `len:data;` encoding, std decoder) |
| UDP truncation detection | Done: `udp_recv_trunc` + `udp_last_datagram_len` (MSG_TRUNC), std `UdpTruncPacket` |
| SO_REUSEPORT / V6ONLY / linger / quickack / cork | Done: get/set builtins (kernel rule: V6ONLY settable only pre-bind; `tcp_listen6`/`udp_bind6` remain the bound forms) |
| TCP info | Done: `tcp_info` key=value (state, rtt, mss, cwnd, retrans, byte counters), std parser |
| Multicast interface/source, IPv6 multicast | Done: join/leave with interface (address, hostname, or interface name), source-specific join/leave, set outgoing interface (v4 address/name, v6 index), IPv6 join/leave with ifindex |
| Service-name resolution | Done (std): `/etc/services` parser + well-known table, `tcp_dial_service` |
| Permission policy (mobile broker shape) | Done (std): `NetPolicy` (loopback/private/public/multicast + port range), every resolved address checked before dial, IP classification; real OS broker is (b) |
| Poll / nonblocking / family | Done: `sock_poll` mask semantics, nonblocking get/set, `sock_family` |

## What was built

- **41 new builtins** in the shared signature table
  (`src/checker.rs`), YIR lowering/whitelist, LSP
  completion/hover; new `List<String>` argument kind.
- **x86-64 runtimes** (syscall + libc, shared asm):
  Happy Eyeballs racing, deadlines, poll/cancel eventfd,
  IDNA encoder (strict UTF-8, RFC 3492 punycode, simple
  case folding), search-domain resolver wiring,
  writev/sendmsg/sendmmsg/recvmmsg, MSG_TRUNC, options,
  tcp_info, multicast selection. Resolver now IDNA-encodes
  and applies search domains for every host argument.
- **AArch64 runtime** (libc): same 41 symbols over libc;
  clang-assembles. Non-ASCII IDNA is the declared gap
  there (ASCII validation only; `getaddrinfo` without
  `AI_IDN` does not encode).
- **std/net.yev** (+~1400 lines, additions only): typed
  errors/results, deadlines, Happy Eyeballs, IDNA decode,
  search candidates, service names, IP class + policy,
  poll/cancel, parts/batch/truncation, options/tcp_info,
  multicast wrappers, async fns, channel producers,
  listener/UDP actors.
- **Self-host**: packed signature table (103 builtins) in
  checker and compiler; embedded runtime carries the
  wave-12+13 blocks adapted to self-host layouts with
  shims, replacing the IPv4-only TCP/UDP; AArch64
  translator comment lines, poll→ppoll timespec shim, and
  syscall mappings for poll/writev/fcntl/shutdown/
  getsockopt/uname/sendmsg/ioctl/eventfd2/recvmmsg/
  sendmmsg/getrandom/lseek/brk/madvise/getpeername.

## Remaining (a) — closable here, not yet closed

- Full UTS #46 IDNA: mapping table (e.g. ß→ss is
  deliberately not done; current behavior is IDNA2008-like),
  bidi/joiner/context rules, full case folding beyond
  ASCII/Latin-1/Greek/Cyrillic ranges.
- AArch64 non-ASCII IDNA encoding (port the punycode
  encoder or encode in std before dialing there).
- DNSSEC validation; NSS modules beyond files+DNS on
  x86-64; exact getaddrinfo address-sorting/policy parity.
- `sock_set_v6only` pre-bind use needs an unbound-socket
  builtin (today only bound forms exist, which already
  choose the mode).
- Batched receive records only the last sender; per-
  datagram sender list is not exposed.
- Happy Eyeballs: no per-attempt connect-error aggregation
  (last errno only), no RFC 8305 address sorting beyond
  resolver order + family interleave.

## Remaining (b) — externally blocked

- AArch64/Android execution (assembly verified only),
  real-device/mobile network behavior, iOS/macOS/Windows
  runtimes, the real mobile OS Permission Broker.
- Explicit-address UDP `sendto` and multicast *delivery*
  proof in this sandbox (EPERM / dropped; join/leave and
  connected paths verified, delivery reported ENV-BLOCKED
  by the wave-12 check).
- Guarantees about external DNS availability.

## Classification

Network engine: **PARTIAL**. `yev.net` (`std/net.yev`):
**PARTIAL**. The wave-12 remainder list is closed except
for the (a)/(b) items above; neither component is claimed
complete in the documents' full sense.
