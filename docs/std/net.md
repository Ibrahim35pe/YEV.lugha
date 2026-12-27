# `std/net.yev`

YEV network library (yev.net, spec 20.7; written in YEV).

Typed surface over the runtime socket builtins: hostname
resolution (IPv4/IPv6 literals, localhost, /etc/hosts and
DNSSEC-validating DNS with UTS #46 IDNA processing on
x86-64; the platform resolver on AArch64), TCP dial
with connect timeout and retry/backoff, dual-stack and
address-specific listeners, UDP connected and unconnected
datagrams with broadcast/multicast, socket options
(timeouts, Nagle, keepalive, buffers, TTL), shutdown
halves, peer/local addresses and errno reporting.

A failed dial/listen/bind returns a struct whose fd is -1;
net_last_error_info() then carries the errno and its text.
recv returns "" on EOF, timeout or error (the builtin
convention); net_last_error() distinguishes a timeout
(EAGAIN, 11) from a clean EOF (0 / unchanged) only when the
caller clears it first -- see tcp_conn_recv_exact for the
common read-until-N loop. TLS is std/tls.yev /
std/https.yev, on by default there with mandatory
certificate verification (spec 20.7); this unit is the
plain transport underneath.

## Status

**(3) not yet complete in the documents' full sense** — component `net`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/net.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/net.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/net.yev (see docs/std/net.md).
// Build and run: yevc run examples/std/net.yev
// Expected stdout:
// ipv4=true
// ipv6=true
// joined=127.0.0.1:8080
// backoff=800
import "../../std/net.yev";

fn main() -> Int {
    println("ipv4=" + to_string(net_is_ipv4(&"127.0.0.1")));
    println("ipv6=" + to_string(net_is_ipv6(&"::1")));
    println("joined=" + net_join_host_port(&"127.0.0.1", 8080));
    println("backoff=" + to_string(net_backoff_ms(3, 100, 10000)));
    return 0;
}
```

Output:

```output
ipv4=true
ipv6=true
joined=127.0.0.1:8080
backoff=800
```

## Types

- `struct NetError`
- `struct NetHostPort`
- `struct TcpConn`
- `struct TcpListener`
- `struct UdpConn`
- `struct UdpPacket`
- `enum NetErrorKind`
- `struct NetFailure`
- `struct NetPolicy`
- `struct NetCancel`
- `enum NetIoStatus`
- `struct NetIoResult`
- `struct UdpTruncPacket`
- `actor TcpListenerActor`
- `actor UdpConnActor`
- `struct NetGaiRule`
- `struct NetAddrClass`
- `struct NetSocket`
- `struct NetConnectAttempt`

## Functions

178 top-level functions. Methods on the types above are documented by their declarations in `std/net.yev` and by `yevc doc std/net.yev`.

```text
fn net_last_error_info() -> NetError
fn net_resolve_host(host: &String) -> List<String>
fn net_canonical_ip(host: &String) -> String
fn net_is_ipv4(host: &String) -> Bool
fn net_is_ipv6(host: &String) -> Bool
fn net_is_ip(host: &String) -> Bool
fn net_split_host_port(text: &String) -> NetHostPort
fn net_parse_port(text: &String) -> Int
fn net_join_host_port(host: &String, port: Int) -> String
fn net_backoff_ms(attempt: Int, base_ms: Int, cap_ms: Int) -> Int
fn tcp_dial(host: &String, port: Int, timeout_ms: Int) -> TcpConn
fn tcp_dial_retry(host: &String, port: Int, timeout_ms: Int, attempts: Int, base_ms: Int, cap_ms: Int) -> TcpConn
fn tcp_conn_ok(conn: &TcpConn) -> Bool
fn tcp_conn_send(conn: &TcpConn, data: &String) -> Bool
fn tcp_conn_recv(conn: &TcpConn) -> String
fn tcp_conn_recv_n(conn: &TcpConn, max_bytes: Int) -> String
fn tcp_conn_recv_exact(conn: &TcpConn, n: Int) -> String
fn tcp_conn_recv_all(conn: &TcpConn) -> String
fn tcp_conn_close(conn: &TcpConn) -> Bool
fn tcp_conn_shutdown(conn: &TcpConn, how: Int) -> Bool
fn tcp_conn_set_timeout(conn: &TcpConn, timeout_ms: Int) -> Bool
fn tcp_conn_set_read_timeout(conn: &TcpConn, timeout_ms: Int) -> Bool
fn tcp_conn_set_write_timeout(conn: &TcpConn, timeout_ms: Int) -> Bool
fn tcp_conn_set_nodelay(conn: &TcpConn, on: Bool) -> Bool
fn tcp_conn_set_keepalive(conn: &TcpConn, on: Bool) -> Bool
fn tcp_conn_peer_addr(conn: &TcpConn) -> String
fn tcp_conn_local_addr(conn: &TcpConn) -> String
fn tcp_listen_on(host: &String, port: Int) -> TcpListener
fn tcp_listen_any(port: Int) -> TcpListener
fn tcp_listener_ok(listener: &TcpListener) -> Bool
fn tcp_listener_accept(listener: &TcpListener, timeout_ms: Int) -> TcpConn
fn tcp_listener_accept_blocking(listener: &TcpListener) -> TcpConn
fn tcp_listener_local_addr(listener: &TcpListener) -> String
fn tcp_listener_port(listener: &TcpListener) -> Int
fn tcp_listener_close(listener: &TcpListener) -> Bool
fn udp_dial(host: &String, port: Int) -> UdpConn
fn udp_listen_on(host: &String, port: Int, reuse: Bool) -> UdpConn
fn udp_conn_ok(conn: &UdpConn) -> Bool
fn udp_conn_send(conn: &UdpConn, data: &String) -> Bool
fn udp_conn_send_to(conn: &UdpConn, host: &String, port: Int, data: &String) -> Bool
fn udp_conn_recv(conn: &UdpConn) -> String
fn udp_conn_recv_from(conn: &UdpConn) -> UdpPacket
fn udp_conn_peek(conn: &UdpConn) -> UdpPacket
fn udp_conn_connect(conn: &UdpConn, host: &String, port: Int) -> Bool
fn udp_conn_disconnect(conn: &UdpConn) -> Bool
fn udp_conn_set_timeout(conn: &UdpConn, timeout_ms: Int) -> Bool
fn udp_conn_set_read_timeout(conn: &UdpConn, timeout_ms: Int) -> Bool
fn udp_conn_set_write_timeout(conn: &UdpConn, timeout_ms: Int) -> Bool
fn udp_conn_set_broadcast(conn: &UdpConn, on: Bool) -> Bool
fn udp_conn_set_ttl(conn: &UdpConn, ttl: Int) -> Bool
fn udp_conn_join_multicast(conn: &UdpConn, group: &String) -> Bool
fn udp_conn_leave_multicast(conn: &UdpConn, group: &String) -> Bool
fn udp_conn_set_multicast_ttl(conn: &UdpConn, ttl: Int) -> Bool
fn udp_conn_set_multicast_loop(conn: &UdpConn, on: Bool) -> Bool
fn udp_conn_local_addr(conn: &UdpConn) -> String
fn udp_conn_peer_addr(conn: &UdpConn) -> String
fn udp_conn_close(conn: &UdpConn) -> Bool
fn net_error_kind(code: Int) -> NetErrorKind
fn net_error_kind_name(kind: NetErrorKind) -> String
fn net_failure(op: &String) -> NetFailure
fn net_failure_from_code(op: &String, code: Int) -> NetFailure
fn net_failure_ok(f: &NetFailure) -> Bool
fn tcp_dial_result(host: &String, port: Int, timeout_ms: Int) -> Result<TcpConn, NetFailure>
fn tcp_dial_happy(host: &String, port: Int, timeout_ms: Int, delay_ms: Int) -> TcpConn
fn tcp_dial_happy_result(host: &String, port: Int, timeout_ms: Int, delay_ms: Int) -> Result<TcpConn, NetFailure>
fn tcp_listen_result(host: &String, port: Int) -> Result<TcpListener, NetFailure>
fn tcp_accept_result(listener: &TcpListener, timeout_ms: Int) -> Result<TcpConn, NetFailure>
fn tcp_conn_send_result(conn: &TcpConn, data: &String) -> Result<Int, NetFailure>
fn tcp_conn_recv_result(conn: &TcpConn) -> Result<String, NetFailure>
fn udp_dial_result(host: &String, port: Int) -> Result<UdpConn, NetFailure>
fn udp_listen_result(host: &String, port: Int, reuse: Bool) -> Result<UdpConn, NetFailure>
fn net_resolve_result(host: &String) -> Result<List<String>, NetFailure>
fn net_deadline_after(ms: Int) -> Int
fn net_deadline_remaining(deadline_ms: Int) -> Int
fn net_deadline_expired(deadline_ms: Int) -> Bool
fn tcp_dial_deadline(host: &String, port: Int, deadline_ms: Int) -> TcpConn
fn tcp_dial_deadline_result(host: &String, port: Int, deadline_ms: Int) -> Result<TcpConn, NetFailure>
fn tcp_listener_accept_deadline(listener: &TcpListener, deadline_ms: Int) -> TcpConn
fn tcp_conn_set_read_deadline(conn: &TcpConn, deadline_ms: Int) -> Bool
fn tcp_conn_set_write_deadline(conn: &TcpConn, deadline_ms: Int) -> Bool
fn udp_conn_set_read_deadline(conn: &UdpConn, deadline_ms: Int) -> Bool
fn udp_conn_set_write_deadline(conn: &UdpConn, deadline_ms: Int) -> Bool
fn tcp_conn_recv_deadline(conn: &TcpConn, deadline_ms: Int) -> Result<String, NetFailure>
fn tcp_conn_recv_exact_deadline(conn: &TcpConn, n: Int, deadline_ms: Int) -> Result<String, NetFailure>
fn net_dnssec_status_name(status: Int) -> String
fn net_utf8_encode_cp(cp: Int) -> String
fn net_puny_adapt(delta: Int, numpoints: Int, first: Bool) -> Int
fn net_puny_digit_value(b: Int) -> Int
fn net_idna_label_to_unicode(label: &String) -> String
fn net_idna_to_unicode(host: &String) -> String
fn net_ndots() -> Int
fn net_search_domain_list() -> List<String>
fn net_candidates_for(host: &String, config: &String) -> List<String>
fn net_parse_service_port(text: &String, name: &String, proto: &String) -> Int
fn net_well_known_port(name: &String) -> Int
fn net_service_port(name: &String, proto: &String) -> Int
fn tcp_dial_service(host: &String, service: &String, timeout_ms: Int) -> Result<TcpConn, NetFailure>
fn net_ipv4_octets(ip: &String) -> List<Int>
fn net_ip_class(ip: &String) -> String
fn net_policy_default() -> NetPolicy
fn net_policy_loopback_only() -> NetPolicy
fn net_policy_no_private() -> NetPolicy
fn net_check_policy(host: &String, port: Int, policy: &NetPolicy) -> NetFailure
fn tcp_dial_policy(host: &String, port: Int, timeout_ms: Int, policy: &NetPolicy) -> Result<TcpConn, NetFailure>
fn net_cancel_new_token() -> NetCancel
fn net_cancel_signal_token(token: &NetCancel) -> Bool
fn net_cancel_close(token: &NetCancel) -> Bool
fn tcp_conn_poll(conn: &TcpConn, events: Int, timeout_ms: Int) -> Int
fn udp_conn_poll(conn: &UdpConn, events: Int, timeout_ms: Int) -> Int
fn tcp_conn_recv_cancellable(conn: &TcpConn, token: &NetCancel, timeout_ms: Int) -> NetIoResult
fn udp_conn_recv_cancellable(conn: &UdpConn, token: &NetCancel, timeout_ms: Int) -> NetIoResult
fn tcp_dial_start(host: &String, port: Int) -> TcpConn
fn tcp_conn_connect_result(conn: &TcpConn) -> Int
fn tcp_conn_wait_connected(conn: &TcpConn, timeout_ms: Int) -> NetFailure
fn tcp_conn_send_parts(conn: &TcpConn, parts: List<String>) -> Int
fn udp_conn_send_parts(conn: &UdpConn, parts: List<String>) -> Bool
fn udp_conn_send_batch(conn: &UdpConn, datagrams: List<String>) -> Int
fn net_decode_batch(encoded: &String) -> List<String>
fn udp_conn_recv_batch(conn: &UdpConn, count: Int, max_bytes: Int) -> List<String>
fn udp_conn_recv_trunc(conn: &UdpConn, max_bytes: Int) -> UdpTruncPacket
fn tcp_conn_set_nonblocking(conn: &TcpConn, on: Bool) -> Bool
fn udp_conn_set_nonblocking(conn: &UdpConn, on: Bool) -> Bool
fn tcp_listener_set_reuseport(listener: &TcpListener, on: Bool) -> Bool
fn tcp_listener_set_v6only(listener: &TcpListener, on: Bool) -> Bool
fn tcp_conn_set_linger(conn: &TcpConn, on: Bool, seconds: Int) -> Bool
fn tcp_conn_set_quickack(conn: &TcpConn, on: Bool) -> Bool
fn tcp_conn_set_cork(conn: &TcpConn, on: Bool) -> Bool
fn tcp_conn_info(conn: &TcpConn) -> String
fn net_tcp_info_value(info: &String, key: &String) -> Int
fn udp_conn_join_multicast_if(conn: &UdpConn, group: &String, iface: &String) -> Bool
fn udp_conn_leave_multicast_if(conn: &UdpConn, group: &String, iface: &String) -> Bool
fn udp_conn_join_source_multicast(conn: &UdpConn, group: &String, source: &String, iface: &String) -> Bool
fn udp_conn_leave_source_multicast(conn: &UdpConn, group: &String, source: &String, iface: &String) -> Bool
fn udp_conn_set_multicast_if(conn: &UdpConn, iface: &String) -> Bool
fn udp_conn_join_multicast6(conn: &UdpConn, group: &String, ifindex: Int) -> Bool
fn udp_conn_leave_multicast6(conn: &UdpConn, group: &String, ifindex: Int) -> Bool
fn udp_conn_shutdown(conn: &UdpConn, how: Int) -> Bool
async fn tcp_dial_async(host: String, port: Int, timeout_ms: Int) -> TcpConn
async fn tcp_dial_happy_async(host: String, port: Int, timeout_ms: Int) -> TcpConn
async fn tcp_accept_async(fd: Int, timeout_ms: Int) -> TcpConn
async fn tcp_recv_async(fd: Int) -> String
async fn udp_recv_async(fd: Int) -> String
fn tcp_recv_to_channel(fd: Int, ch: Channel<String>) -> Task<Unit>
fn udp_recv_to_channel(fd: Int, ch: Channel<String>) -> Task<Unit>
fn net_utf8_decode_all(text: &String) -> List<Int>
fn net_uts46_is_separator(cp: Int) -> Bool
fn net_uts46_fold(cp: Int) -> Int
fn net_uts46_is_rtl(cp: Int) -> Bool
fn net_uts46_is_letter(cp: Int) -> Bool
fn net_puny_encode_label(cps: &List<Int>) -> String
fn net_uts46_label_to_ascii(cps: &List<Int>, transitional: Bool) -> String
fn net_uts46_to_ascii(host: &String) -> String
fn net_uts46_to_ascii_mode(host: &String, transitional: Bool) -> String
fn net_nss_hosts_text() -> String
fn net_split_ws(text: &String) -> List<String>
fn net_nss_modules() -> List<String>
fn net_resolve_nss(host: &String) -> List<String>
fn net_sort_address_list(addresses: &List<String>) -> List<String>
fn net_parse_signed(text: &String) -> Int
fn net_parse_gai_conf(text: &String) -> List<NetGaiRule>
fn net_strip_comments(text: &String) -> String
fn net_gai_rules() -> List<NetGaiRule>
fn net_ip_bytes(ip: &String) -> List<Int>
fn net_address_class(ip: &String) -> NetAddrClass
fn net_prefix_matches(bytes: &List<Int>, rule: &NetGaiRule) -> Bool
fn net_address_class_with_rules( ip: &String, rules: &List<NetGaiRule>) -> NetAddrClass
fn net_sort_addresses_policy( addresses: &List<String>, gai_text: &String) -> List<String>
fn net_sock_open(family: Int, kind: Int) -> NetSocket
fn net_sock_bind(sock: &NetSocket, host: &String, port: Int) -> Bool
fn net_sock_listen(sock: &NetSocket, backlog: Int) -> Bool
fn net_sock_connect(sock: &NetSocket, host: &String, port: Int) -> Bool
fn net_sock_close(sock: &NetSocket) -> Bool
fn net_sock_set_v6only(sock: &NetSocket, on: Bool) -> Bool
fn tcp_listen_v6only(port: Int, v6only: Bool, reuse: Bool) -> TcpListener
fn udp_bind_v6only(port: Int, v6only: Bool, reuse: Bool) -> UdpConn
fn net_decode_batch_from(encoded: &String) -> List<UdpPacket>
fn udp_conn_recv_batch_from(conn: &UdpConn, count: Int, max_bytes: Int) -> List<UdpPacket>
fn net_connect_attempts() -> List<NetConnectAttempt>
```
