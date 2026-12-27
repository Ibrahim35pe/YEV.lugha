# Closure batch 27 track C — Stage 11 tails

Base `4a0bfea` (closure batch 26 merged), branch
`closure27-c`, worktree `~/workspace/yev-wt27c`, backup
bundle
`~/workspace/backups-2026-12-27-yev-closure27c/yev-4a0bfea.bundle`.
Additions only, no new std units (still 118), no push.
Blocked tracks untouched (`yev.net` runtime UTS #46 /
DNSSEC, `yev.device`, `yev.media`); the `Int128` /
`Float16` face of self-host parity stays counted in
stage 5. Phone/device proof last.

Count: Stage 11 closable-here remainders **6 before →
0 after** (the six named in `docs/closure26-audit.md`).
Global counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed** — closing Stage
11's closable-here items does not close Stage 11,
whose blocked/external/device items remain.

Evidence: `scripts/check_closure27_c.py`, outside trial
`examples/closure27_c.yev`. Verification counts are
recorded at the end of this document.

## The six remainders

### 1. Runtime NSS

The x86-64 resolver no longer hardcodes hosts→DNS. It
reads the `hosts:` line of `/etc/nsswitch.conf`
(normalized by the new `net_nss_hosts()` builtin; the
glibc default `dns [!UNAVAIL=return] files` when no
line is configured) and walks the modules in order
with glibc action semantics: default SUCCESS=return,
others continue; explicit and negated
`[STATUS=action]` clauses override; a
SUCCESS=continue module accumulates into the result
(deduplicated). Implemented modules: `files` and
`compat` (`/etc/hosts`), `dns` (the existing
search-domain resolver, with `/etc/hosts` leakage
suppressed for search candidates so module order is
honest), `myhostname` (local hostname / first label →
loopback), and `mdns`, `mdns4`, `mdns6`,
`mdns_minimal`, `mdns4_minimal`, `mdns6_minimal`
(one-shot RFC 6762 query to 224.0.0.251 /
ff02::fb:5353, QU bit, answers and additionals
parsed, name must match; the `_minimal` forms answer
only `.local`). `localhost` remains a runtime special
case before NSS (RFC 6761). On AArch64 the platform
`getaddrinfo` already provides NSS dispatch;
`net_nss_hosts()` reports the same normalized line.

Still named, not claimed: modules that need an
external daemon or database (`resolve` /
systemd-resolved, `nis`, `ldap`, `sss`, `winbind`,
`hesiod`, `db`, unknown names) report UNAVAIL, so
their configured action decides — they are not
implemented. mDNS delivery needs a responder on the
link; the query path is implemented but no responder
proof exists in this sandbox (explicit-address UDP
sendto is EPERM here), so mDNS is code-complete,
network-unproven. The `dns` module collapses
NXDOMAIN and timeout into NOTFOUND.

### 2. getaddrinfo sorting

Every multi-address resolver result is sorted by the
RFC 6724 destination-address selection rules: usable,
scope match, label match, precedence, scope, common
prefix length, then original order (stable). The
default label/precedence/scope table is implemented
(loopback, global, IPv4-mapped, 6to4, Teredo, ULA,
compat, site-local, link-local, multicast scope,
unspecified unusable), `/etc/gai.conf`
`label`/`precedence`/`scopev4` overrides are reloaded
per sort (longest-prefix match, later rule wins
ties), and the source address for each destination
comes from a UDP-connect probe (no packet sent).
New builtin `net_sort_addresses(list)` sorts literal
addresses the same way (`""` + EINVAL on a bad
token). `std/net.yev` mirrors the policy in pure YEV:
`net_address_class`, `net_parse_gai_conf`,
`net_address_class_with_rules`,
`net_sort_addresses_policy` (no source probe),
`net_sort_address_list`, `net_nss_modules`,
`net_resolve_nss`.

Still named: deprecated / home-address flags are not
exposed by the entry list, so those RFC 6724 rules
cannot fire. On AArch64, resolver sorting is libc
`getaddrinfo` (with gai.conf); the
`net_sort_addresses` builtin there applies the
default policy table without gai.conf overrides or
the source probe.

### 3. Unbound-socket V6ONLY

New builtins `sock_open(family, kind)` (family
4/6 or 2/10, kind 1 stream / 2 datagram) returns an
unbound, unconnected socket, so `IPV6_V6ONLY`,
reuseport, buffers and friends are settable before
bind/connect; `sock_bind(fd, host, port)` (empty host
= any address of the socket family; a failed bind
leaves the fd open and its options intact),
`sock_listen(fd, backlog)`, and
`sock_connect(fd, host, port)` (resolves in the
socket family, tries each address on that fd,
records failed attempts). std surface: `NetSocket`,
`net_sock_open/bind/listen/connect/close`,
`net_sock_set_v6only`, `tcp_listen_v6only`,
`udp_bind_v6only`. Verified live: a v6only listener
accepts `::1` and refuses `127.0.0.1` (ECONNREFUSED);
a dual-stack listener accepts IPv4.

### 4. Batch recv senders

New builtin `udp_recv_batch_from(fd, count, max)`
returns binary-safe `hostlen:host port len:data;`
records for every datagram in the `recvmmsg` batch
(the old `udp_recv_batch` recorded only the last
sender; it is unchanged, and the recorded peer is
still the last sender). std: `net_decode_batch_from`,
`udp_conn_recv_batch_from` → `List<UdpPacket>`.
Verified with two connected-UDP senders whose source
ports and payloads (including `;`, `:` and spaces)
round-trip.

### 5. Happy Eyeballs error aggregation

New builtin `net_connect_errors()` returns every
failed attempt of the most recent dial as
`addr port errno;` records, in failure order.
Recorded by Happy Eyeballs (immediate start failure,
poll/SO_ERROR failure, and still-connecting attempts
at deadline/poll error), the sequential dial,
`tcp_connect_start`, and `sock_connect`. A successful
dial keeps the attempts that failed before the
winner; `net_clear_error()` clears the aggregation.
std: `net_connect_attempts()` →
`List<NetConnectAttempt>` with `net_error_string`
messages. Still named: the aggregation is
process-global, like the existing `net_last_error`,
not per-task.

### 6. Self-host builtin parity

The eight new net builtins are in the self-host
checker/compiler signature tables, and the embedded
runtime in `selfhost/compiler.yev` carries the same
closure27 block as the x86-64 runtimes (its
`yev_w13_str` shim absorbs the String layout
difference) plus the resolver/dial patches, so
self-host-compiled programs resolve, sort, bind and
aggregate identically — differentially tested
byte-identical stdout against Stage 0.

The RTTI family was the remaining parity gap:
`class_parent_name`, `class_ancestors`, `class_depth`,
`class_is_abstract`, `class_is_final`,
`class_is_sealed`, `class_fields`, `class_methods`,
`class_traits`, `class_subclasses`, `class_metadata`
were missing from the self-host checker, compiler and
the shared langtools fragment (parser/checker/
compiler); only `class_name` existed. All twelve now
work in all three, with dynamic dispatch on the
hidden class id, mirroring Stage 0
`Checker::class_rtti` (ancestors include self,
methods root-to-leaf deduplicated with properties by
name, traits deduplicated, direct subclasses in
declaration order, the `key=value;...` metadata
record). Differentially tested identical to Stage 0;
the self checker rejects RTTI on non-class values
(E102), as Stage 0 does.

AArch64: the eight symbols are implemented over libc
(`getaddrinfo` NSS/sorting, unbound sockets,
`recvmmsg` batch-from, connect-error aggregation in
the sequential/Happy Eyeballs/`tcp_connect_start`
paths) and assemble with clang; execution remains
device/emulator-blocked, not claimed.

## Verification

Sequential, in this worktree:

- `scripts/check_closure27_c.py` — **87/87** (builtins,
  std surface, live loopback v6only/dual-stack/batch/
  aggregation, checker rejections, LSP hover/completion,
  example, AArch64 assembly + symbols, self-host
  checker/compiler differential for RTTI and the net
  builtins, byte-identical stdout vs Stage 0).
- `scripts/check_closure12_stage4.py` — **72/72**
  (inheritance/RTTI regression).
- `scripts/check_deepen13_net.py` — all checks up to
  its self-host AArch64 emission step pass; that step
  fails on the pre-existing `lock inc` call-depth
  guard in the embedded runtime, which the AArch64
  translator does not support at base `4a0bfea`
  either (verified in the base tree; not introduced
  here, and not part of Stage 11).
- `cargo test --release` — pass (145 passed in the
  final suite, 0 failed).
- `cargo fmt --check` — clean.
