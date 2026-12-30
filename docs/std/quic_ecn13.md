# `std/quic_ecn13.yev`

YEV standard library: QUIC ECN marking encoding
(written in YEV) -- closure batch 13, stages 12-13.

Batch 11 built the ECN validation decision layer and
batch 12 bound it into the send gate, which returns the
exact codepoint to mark per datagram. The named
remainder was "ECN marking in the runtime
(IP_TOS/IPV6_TCLASS)": the runtime exposes no
setsockopt/sendmsg surface for it, and additions-only
forbids rewiring the runtime/checker/selfhost in a
closure track. This unit closes everything about
marking that is closable in YEV itself, exactly, so the
only remaining step is the runtime call:

1. The TOS / Traffic Class byte: DSCP in the high six
bits, ECN codepoint in the low two (RFC 3168 5).
Marking preserves DSCP; reading splits them back.
A sender must never originate CE (RFC 9000 13.4:
endpoints MUST NOT set CE on packets they send), so
asking to mark CE is an error here, not a byte.

2. Marking a raw IP header in place: IPv4 header with
the TOS byte replaced and the header checksum
recomputed (RFC 791), IPv6 header with the Traffic
Class ECN bits replaced (RFC 8200; no checksum).
This is the real marking for raw/TUN-style paths
that hand the stack a finished header.

3. The sendmsg/recvmsg control-message encoding a
runtime surface would consume: cmsghdr for
IPPROTO_IP/IP_TOS and IPPROTO_IPV6/IPV6_TCLASS on
Linux (cmsg_len, level, type, int payload, 8-byte
alignment), and parsing a received control buffer
back to the ECN codepoint the peer's packet carried
(the IP_RECVTOS / IPV6_RECVTCLASS side). When the
runtime gains udp_sendmsg_ecn / udp_recvmsg_ecn,
these are the exact bytes it passes and returns;
until then that runtime surface is the named
remainder, stated plainly rather than faked with a
setsockopt this tree does not have.

## Status

**(3) not yet complete in the documents' full sense** — component `quic_ecn13`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/quic_ecn13.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/quic_ecn13.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/quic_ecn13.yev (see docs/std/quic_ecn13.md).
// Build and run: yevc run examples/std/quic_ecn13.yev
// Expected stdout:
// tos=2
// ce_sendable=false
import "../../std/quic_ecn13.yev";

fn main() -> Int {
    println("tos=" + to_string(quic13_ecn_tos_byte(0, QUIC13_ECN_ECT0)));
    println("ce_sendable=" + to_string(quic13_ecn_mark_sendable(QUIC13_ECN_CE)));
    return 0;
}
```

Output:

```output
tos=2
ce_sendable=false
```

## Types

- `struct Quic26EcnDatagram`

## Constants

`QUIC13_ECN_NOT_ECT`, `QUIC13_ECN_ECT1`, `QUIC13_ECN_ECT0`, `QUIC13_ECN_CE`, `QUIC13_IPPROTO_IP`, `QUIC13_IP_TOS`, `QUIC13_IP_RECVTOS`, `QUIC13_IPPROTO_IPV6`, `QUIC13_IPV6_TCLASS`, `QUIC13_IPV6_RECVTCLASS`, `QUIC_ECN_NOT_ECT`, `QUIC_ECN_ECT1`, `QUIC_ECN_ECT0`, `QUIC_ECN_CE`, `QUIC_IPPROTO_IP`, `QUIC_IP_TOS`, `QUIC_IP_RECVTOS`, `QUIC_IPPROTO_IPV6`, `QUIC_IPV6_TCLASS`, `QUIC_IPV6_RECVTCLASS`

## Functions

50 top-level functions. Methods on the types above are documented by their declarations in `std/quic_ecn13.yev` and by `yevc doc std/quic_ecn13.yev`.

```text
fn quic26_slice_boundary(data: &String, at: Int) -> Bool
fn quic26_byte_slice(data: &String, start: Int, end: Int) -> String
fn quic26_join_pieces(parts: List<String>) -> String
fn quic13_copy(s: &String) -> String
fn quic13_ecn_mark_sendable(mark: Int) -> Bool
fn quic13_ecn_tos_byte(dscp: Int, mark: Int) -> Int
fn quic13_ecn_of_tos_byte(tos: Int) -> Int
fn quic13_dscp_of_tos_byte(tos: Int) -> Int
fn quic13_ecn_remark_tos(tos: Int, mark: Int) -> Int
fn quic13_ipv4_checksum(header: &String) -> Int
fn quic13_ecn_mark_ipv4_header(header: &String, mark: Int) -> String
fn quic13_ecn_mark_ipv6_header(header: &String, mark: Int) -> String
fn quic13_ecn_of_ipv4_header(header: &String) -> Int
fn quic13_ecn_of_ipv6_header(header: &String) -> Int
fn quic13_u32le(value: Int) -> String
fn quic13_u64le(value: Int) -> String
fn quic13_read_u32le(data: &String, at: Int) -> Int
fn quic13_cmsg_int(level: Int, ctype: Int, value: Int) -> String
fn quic13_ecn_cmsg_ipv4(dscp: Int, mark: Int) -> String
fn quic13_ecn_cmsg_ipv6(dscp: Int, mark: Int) -> String
fn quic13_ecn_parse_cmsg(control: &String, is_ipv6: Bool) -> Int
fn quic13_ecn_cmsg_for_gate(gate_mark: Int, dscp: Int, is_ipv6: Bool) -> String
fn quic26_ecn_mark_socket(fd: Int, dscp: Int, mark: Int) -> Bool
fn quic26_ecn_socket_mark(fd: Int) -> Int
fn quic26_ecn_socket_dscp(fd: Int) -> Int
fn quic26_ecn_recv_enable(fd: Int) -> Bool
fn quic26_ecn_recv(fd: Int) -> Quic26EcnDatagram
fn quic_ecn_mark_sendable(mark: Int) -> Bool
fn quic_ecn_tos_byte(dscp: Int, mark: Int) -> Int
fn quic_ecn_of_tos_byte(tos: Int) -> Int
fn quic_dscp_of_tos_byte(tos: Int) -> Int
fn quic_ecn_remark_tos(tos: Int, mark: Int) -> Int
fn quic_ipv4_checksum(header: &String) -> Int
fn quic_ecn_mark_ipv4_header(header: &String, mark: Int) -> String
fn quic_ecn_mark_ipv6_header(header: &String, mark: Int) -> String
fn quic_ecn_of_ipv4_header(header: &String) -> Int
fn quic_ecn_of_ipv6_header(header: &String) -> Int
fn quic_u32le(value: Int) -> String
fn quic_u64le(value: Int) -> String
fn quic_read_u32le(data: &String, at: Int) -> Int
fn quic_cmsg_int(level: Int, ctype: Int, value: Int) -> String
fn quic_ecn_cmsg_ipv4(dscp: Int, mark: Int) -> String
fn quic_ecn_cmsg_ipv6(dscp: Int, mark: Int) -> String
fn quic_ecn_parse_cmsg(control: &String, is_ipv6: Bool) -> Int
fn quic_ecn_cmsg_for_gate( gate_mark: Int, dscp: Int, is_ipv6: Bool ) -> String
fn quic_ecn_mark_socket(fd: Int, dscp: Int, mark: Int) -> Bool
fn quic_ecn_socket_mark(fd: Int) -> Int
fn quic_ecn_socket_dscp(fd: Int) -> Int
fn quic_ecn_recv_enable(fd: Int) -> Bool
fn quic_ecn_recv(fd: Int) -> Quic26EcnDatagram
```
