# Deepen wave 12 — networking completion (track 1)

Scope: the wave-11 networking remainders — **IPv6 and hostname
resolution in the runtime primitives, UDP options and the
unconnected data path, TCP/UDP surface to the document
requirements** (`docs/DEEPEN11_WAVE.md` §1/§3, SPEC_COVERAGE
Network engine + §20.7 `yev.net`, both PARTIAL) — implemented
natively (Stage-0 checker / YIR / LSP, x86-64 syscall runtime,
x86-64 libc runtime, AArch64 runtime) plus a typed std surface
in YEV itself (`std/net.yev`, the 81st std unit).

Standard applied: the FULL requirement in both spec documents
plus competitor parity (Go `net`, Rust `std::net`, Python
`socket`). Unmet items are split into **(a) closable here, not
yet done** and **(b) externally blocked**. Nothing here is
classified complete-in-full: the primitives below are complete
to their declared signatures, but the Network engine and
`yev.net` (20.7) remain **PARTIAL** for the reasons enumerated
at the end. The 0-of-31-chapters / 0-engines-complete counter
does not change.

## Requirement enumeration

From the documents and the wave-11 remainder list:

1. Resolve hostnames (not only IPv4 literals) in dial/connect
   primitives; dial IPv4 and IPv6; listen IPv6 / dual-stack.
2. UDP: unconnected `send_to`/`recv_from` data path, broadcast,
   multicast, UDP socket options.
3. TCP/UDP surface: connect/accept timeouts, separate read/write
   timeouts, keepalive/nodelay, peer/local address, shutdown
   halves, buffers, reuse options, TTL.
4. Typed errors instead of only Bool/-1/""; absolute deadlines;
   cancellation of a blocked receive.
5. `yev.net` typed surface in std (dial/listen/conn types,
   host:port handling, retry/backoff).
6. Platform-resolver integration (wave-11 DNS remainder (b):
   "platform resolver integration and IPv6 limits in runtime").

## What was completed

### 44 new builtins (checker + YIR + LSP + 3 runtimes)

One shared signature table (`NET12_BUILTINS` in
`src/checker.rs`) drives checker validation, YIR lowering and
the YIR runtime whitelist; LSP completion/hover carry all 44.

- Resolution/address: `net_resolve`, `net_parse_ip`,
  `net_last_error`, `net_error_string`, `net_hostname`.
- TCP: `tcp_connect_timeout`, `tcp_listen_addr`, `tcp_listen6`,
  `tcp_accept_timeout`, `tcp_peer_host/port`,
  `tcp_local_host/port`, `tcp_recv_n`, `tcp_shutdown`,
  `tcp_set_read_timeout`, `tcp_set_write_timeout`,
  `tcp_set_nodelay`/`tcp_get_nodelay`,
  `tcp_set_keepalive`/`tcp_get_keepalive`,
  `tcp_set_keepalive_params`.
- UDP: `udp_bind_addr`, `udp_bind6`, `udp_bind_reuse_addr`,
  `udp_local_host`, `udp_disconnect`, `udp_peek`,
  `udp_set_read_timeout`, `udp_set_write_timeout`,
  `udp_set_broadcast`/`udp_get_broadcast`,
  `udp_set_ttl`/`udp_get_ttl`, `udp_set_multicast_ttl`,
  `udp_set_multicast_loop`, `udp_join_multicast`,
  `udp_leave_multicast`.
- Generic options: `sock_set_recv_buffer`/`sock_get_recv_buffer`,
  `sock_set_send_buffer`/`sock_get_send_buffer`,
  `sock_set_reuse_addr`/`sock_get_reuse_addr`.

Failures record the positive errno for `net_last_error()`;
`net_error_string` renders it (x86-64:
`ECONNREFUSED (111): connection refused`; AArch64:
`errno 111: <strerror>` — a declared platform difference).

### Resolver (x86-64, in assembly; AArch64 via libc)

The x86-64 runtimes resolve without libc: strict IPv4 parser,
IPv6 parser (`::` compression, embedded IPv4 tail, `[brackets]`,
numeric `%scope`), RFC 5952 formatter, `localhost` special
case, `/etc/hosts` parser, and DNS AAAA+A queries to the
`/etc/resolv.conf` nameservers over connected UDP (random query
ID, ID/QR/rcode validation, CNAME chase up to 3 hops, dedup,
family filtering with IPv4-mapped mapping/unwrapping).
AArch64 uses the platform resolver (`getaddrinfo`/`freeaddrinfo`,
`inet_pton`/`inet_ntop`), which also covers NSS.

### Declared semantic changes to existing primitives

Additions only, with these explicit, justified changes:

- `tcp_connect`, `udp_connect`, `udp_send_to` now accept IPv4
  literals, IPv6 literals (bracketed or not, numeric zone),
  `localhost`, `/etc/hosts` names and DNS names. Dial tries
  resolved addresses sequentially until one connects (fallback,
  not parallel Happy Eyeballs racing).
- `tcp_listen(port)` is now dual-stack any (IPv4 fallback if
  IPv6 is unavailable). `tcp_listen6` is IPv6-only;
  `tcp_listen_addr("::", p)` is IPv6-only, `""` is dual-stack.
- `udp_bind(port)` stays IPv4 any (wave-11 shape, deliberately:
  a dual-stack socket's mapped-IPv4 `connect` is intercepted by
  some sandbox/NAT layers — observed here, where the peer was
  rewritten to the egress gateway — so changing it would break
  working wave-11 programs in such environments). Dual-stack
  UDP is explicit: `udp_bind_addr("", p)`; `udp_bind6` and
  `udp_bind_addr("::", p)` are IPv6-only.
- UDP connect/send-to resolve in the socket's own family: an
  IPv4 target on an IPv6 socket is mapped to
  `::ffff:a.b.c.d`; a mapped target on an IPv4 socket is
  unwrapped. Peer/local host formatting unwraps mapped
  addresses to dotted IPv4; `net_parse_ip`/`net_resolve`
  preserve the RFC 5952 mapped form.
- IPv4 literals with leading zeros are now rejected
  (`010.0.0.1`), harmonising x86-64 with AArch64 `inet_pton`;
  previously x86-64 accepted them as decimal. A dotted-quad
  lookalike that fails parsing (`999.1.1.1`) is never sent to
  DNS as a hostname, so wildcard resolvers cannot invent an
  answer for it.
- `tcp_listen` validates the port range instead of truncating.

### std surface (YEV itself)

- `std/net.yev` (new, 81st unit): `NetError`, `NetHostPort`,
  `TcpConn`, `TcpListener`, `UdpConn`, `UdpPacket`;
  `net_resolve_host`, canonical/IP-family helpers,
  `net_split_host_port` / `net_join_host_port` / `net_parse_port`,
  `net_backoff_ms`; `tcp_dial`, `tcp_dial_retry` (exponential
  backoff + jitter), send/recv/recv_n/recv_exact/recv_all,
  shutdown, timeouts, nodelay, keepalive, peer/local;
  `udp_dial` (socket family from first resolved address),
  `udp_listen_on` (optional reuse), send/send_to/recv/recv_from/
  peek/connect/disconnect, timeouts, broadcast, TTL, multicast.
- `std/http.yev`: appended
  `http_client_roundtrip_timeout(host, port, request, timeout_ms)`;
  existing HTTP client functions gain hostname/IPv6/bracket
  support through the new `tcp_connect` with no API change.

### Defect fixed en route

At wave-11 HEAD, `tcp_close` under `--linker=cc` segfaulted:
`yev_rt_tcp_connect/send/recv/close` landed in `.rodata` in
`runtime/yev_rt.s` (a `.section.rodata` with no following
`.text`). Fixed by restoring `.text`; verified no `R yev_rt_*`
symbols remain in the test binary.

## Verification

`scripts/check_deepen12_net.py` — **327 checks passed**:
address parsing/canonicalisation and invalid-argument probes on
both x86-64 runtimes; external DNS reported/verified when
available; real Python TCP peers on IPv4, IPv6, bracketed IPv6,
`localhost` fallback to an IPv4-only server, and an
`/etc/hosts` hostname; refused-connection errno 111; connect
timeout to a silent address; YEV dual-stack server serving
Python IPv4+IPv6 clients; UDP dual-stack receive, IPv6-only
bind, connected v6 and v4, disconnect/reconnect, peek, reuse
bind, broadcast delivery, multicast join/leave, separate UDP
read timeout; an outside-developer trial using only
`std/net.yev` plus the HTTP timeout round-trip over IPv6;
checker negatives; LSP hover/completion for all 44 builtins;
AArch64 symbol emission assembled with
`clang --target=aarch64-linux-gnu -c`.

Environment-blocked inside that run (reported as notes, not
passes): explicit-address UDP `sendto()` is refused with
`EPERM` in this sandbox (connected UDP verified instead), and
multicast delivery did not arrive here (join/leave verified).

Also run: `cargo fmt --check` clean; `cargo test` 78/78;
`cargo clippy --all-targets` shows only 2 pre-existing
warnings in untouched files (`src/main.rs`, `src/assembler.rs`).
Existing checks re-run green: `check_deepen11_runtime`
261 checks, `check_deepen11_dns` 78 REF comparisons,
`check_tls` 22/22, `check_tls12` 57/57, `check_tls_server`
(HTTPS registry 10/10), `check_http2` 125 checks 0 failures.

## Remaining

### (a) Closable here, not yet done

- Self-host compiler/checker parity for the 44 new builtins and
  the new resolver semantics; the self-host embedded runtime
  still has the older TCP/UDP behaviour.
- Fully typed `NetworkError`/throws-style errors; today the
  surface is fd/Bool/String plus `net_last_error()`, with
  `NetError` only in `std/net.yev`.
- Absolute deadlines in addition to relative timeouts.
- Parallel Happy Eyeballs racing (dial is sequential fallback).
- Cancellation of a blocked UDP receive from another task (TCP
  shutdown-read wake exists; no typed UDP cancellation API).
- Resolver completeness on x86-64: search domains/`ndots`, NSS
  modules beyond `/etc/hosts` + DNS, DNSSEC validation in the
  runtime resolver, getaddrinfo sorting/policy parity,
  service-name resolution, IDNA/punycode.
- Multicast interface selection, source-specific multicast,
  IPv6 multicast interface setting (join/leave currently use
  the kernel-default interface).
- Scatter/gather and batched `sendmmsg`/`recvmmsg`; UDP
  truncation detection (`MSG_TRUNC` reporting).
- TCP `SO_REUSEPORT`, explicit V6ONLY setter, more
  keepalive/TCP-info options.
- Async integration of sockets with YEV async/actors/select
  beyond blocking fds + timeouts/shutdown.
- Permission Broker integration for network access on mobile.

### (b) Externally blocked

- AArch64/Android execution proof (emission + clang assembly
  verified here; no qemu/device in this sandbox).
- Explicit-address UDP `sendto` data-path proof in this
  sandbox (`EPERM`; connected path verified).
- Multicast delivery proof in this sandbox (join/leave
  verified; delivery timed out, as in Python probes).
- Real-device/mobile network behaviour; iOS/macOS/Windows
  runtimes.
- Any guarantee about external DNS availability beyond the
  system resolver configuration.
