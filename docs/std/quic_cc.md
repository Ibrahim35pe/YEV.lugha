# `std/quic_cc.yev`

YEV standard library: QUIC congestion control,
pacing, ECN and multi-connection serving (written in
YEV) -- closure batch 11, stages 10-13.

std/quic.yev's header names its limits: "one connection
per UDP socket on the server side, ECN counts always
zero (no socket surface) ... Congestion control is
NewReno without pacing or HyStart". This unit closes
the closable parts, additions only:

1. CUBIC (RFC 9438) as an alternative controller:
W_cubic(t) = C (t - K)^3 + W_max with C = 0.4,
beta = 0.7, K = cubert(W_max (1 - beta) / C),
fast convergence, TCP-friendly region estimate,
slow start until ssthresh, one response per
recovery period, persistent-congestion collapse.
Window arithmetic is in segments internally
(cwnd / max_datagram) as the RFC specifies, bytes
at the surface. HyStart is not claimed.

2. Pacing (RFC 9002 section 7.7): rate =
1.25 * cwnd / smoothed_rtt, token bucket with a
bounded burst; quic11_pacer_wait_ms tells the
sender how long to wait before the next datagram
instead of bursting a whole window into the path.

3. ECN decision layer (RFC 9000 13.4, RFC 9002 7.3):
validation state machine (unknown -> testing ->
capable / failed), ACK ECN count validation
(monotonic, not more than acked), CE increase as
exactly one congestion event, bleaching detection
(ECT sent, counts stay zero -> failed, stop
marking). Marking itself needs a socket surface
the runtime does not expose (IP_TOS /
IPV6_TCLASS), so this is the decision layer the
task specifies; the counts it consumes already
arrive in ACK_ECN frames (std/quic.yev parses
them) and the decision it returns is what a
marking surface would apply. Named remainder:
runtime ECN marking/reading.

4. Multi-connection server: a demultiplexing table
(route by destination connection ID, including
issued CIDs; Initial creates a slot subject to
global and per-address caps; unknown version ->
Version Negotiation; unknown short-header CID ->
stateless-reset candidate; undersized Initial and
malformed datagrams dropped by name) plus a server
loop that owns ONE UDP socket and pumps many
QuicConn state machines over it, creating
connections from Initial packets with the same
Retry / version-negotiation / amplification rules
as quic_server_accept. Connections never own the
socket: closing a slot does not close the fd, and
send_connected fallback (the sandbox EPERM path)
is refused for shared sockets because a connected
socket would steal other connections' datagrams --
where sendto is refused the multi server reports
it by name instead of faking service.

## Status

**(3) not yet complete in the documents' full sense** — component `quic_cc`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/quic_cc.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/quic_cc.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/quic_cc.yev (see docs/std/quic_cc.md).
// Build and run: yevc run examples/std/quic_cc.yev
// Expected stdout:
// cuberoot27=3
import "../../std/quic_cc.yev";

fn main() -> Int {
    println("cuberoot27=" + to_string(quic11_cuberoot(27.0)));
    return 0;
}
```

Output:

```output
cuberoot27=3
```

## Types

- `struct Quic11Cubic`
- `struct Quic11Pacer`
- `struct Quic11Ecn`
- `struct Quic11SlotInfo`
- `struct Quic11Route`
- `struct Quic11MultiServer`
- `struct Quic13HyStart`

## Constants

`QUIC11_ECN_UNKNOWN`, `QUIC11_ECN_TESTING`, `QUIC11_ECN_CAPABLE`, `QUIC11_ECN_FAILED`, `QUIC11_ECN_NOT_ECT`, `QUIC11_ECN_ECT1`, `QUIC11_ECN_ECT0`, `QUIC11_ECN_CE`, `QUIC11_ECN_ACT_NONE`, `QUIC11_ECN_ACT_CONGESTION`, `QUIC11_ECN_ACT_VALIDATION_FAILED`, `QUIC11_ECN_ACT_BLEACHING`, `QUIC11_ROUTE_EXISTING`, `QUIC11_ROUTE_NEW_INITIAL`, `QUIC11_ROUTE_VERSION_NEGOTIATION`, `QUIC11_ROUTE_RETRY`, `QUIC11_ROUTE_DROP_MALFORMED`, `QUIC11_ROUTE_DROP_TOO_SMALL`, `QUIC11_ROUTE_DROP_CAPACITY`, `QUIC11_ROUTE_DROP_PER_ADDRESS`, `QUIC11_ROUTE_STATELESS_RESET`, `QUIC11_ROUTE_DROP_UNKNOWN`, `QUIC13_HYSTART_N_RTT_SAMPLE`, `QUIC13_HYSTART_MIN_THRESH_MS`, `QUIC13_HYSTART_MAX_THRESH_MS`, `QUIC13_HYSTART_CSS_GROWTH_DIVISOR`, `QUIC13_HYSTART_CSS_ROUNDS`, `QUIC13_HYSTART_INF_MS`, `QUIC13_HYSTART_ACT_NONE`, `QUIC13_HYSTART_ACT_ENTER_CSS`, `QUIC13_HYSTART_ACT_EXIT_CSS`, `QUIC13_HYSTART_ACT_EXIT_SLOW_START`

## Functions

40 top-level functions. Methods on the types above are documented by their declarations in `std/quic_cc.yev` and by `yevc doc std/quic_cc.yev`.

```text
fn quic11_copy(s: &String) -> String
fn quic11_clone_ints(xs: &List<Int>) -> List<Int>
fn quic11_cuberoot(x: Float) -> Float
fn quic11_cubic_new(max_datagram: Int) -> Quic11Cubic
fn quic11_cubic_k_ms(cc: &Quic11Cubic) -> Float
fn quic11_cubic_target(cc: &Quic11Cubic, now_ms: Int) -> Int
fn quic11_cubic_friendly(cc: &Quic11Cubic) -> Int
fn quic11_cubic_on_ack(cc: &mut Quic11Cubic, acked_bytes: Int, now_ms: Int) -> Unit
fn quic11_cubic_on_loss(cc: &mut Quic11Cubic, loss_time_ms: Int, now_ms: Int, persistent: Bool) -> Bool
fn quic11_pacing_rate(cwnd: Int, smoothed_rtt_ms: Int) -> Float
fn quic11_pacer_new(cwnd: Int, smoothed_rtt_ms: Int, max_datagram: Int, now_ms: Int) -> Quic11Pacer
fn quic11_pacer_update(pacer: &mut Quic11Pacer, cwnd: Int, smoothed_rtt_ms: Int, max_datagram: Int) -> Unit
fn quic11_pacer_refill(pacer: &mut Quic11Pacer, now_ms: Int) -> Unit
fn quic11_pacer_wait_ms(pacer: &mut Quic11Pacer, bytes: Int, now_ms: Int) -> Int
fn quic11_pacer_on_send(pacer: &mut Quic11Pacer, bytes: Int, now_ms: Int) -> Unit
fn quic11_ecn_new() -> Quic11Ecn
fn quic11_ecn_mark(ecn: &Quic11Ecn) -> Int
fn quic11_ecn_on_send(ecn: &mut Quic11Ecn, mark: Int) -> Unit
fn quic11_ecn_on_ack(ecn: &mut Quic11Ecn, ecn0: Int, ecn1: Int, ce: Int, acked_delta: Int) -> Int
fn quic11_route_result(action: Int, slot: Int, reason: &String) -> Quic11Route
fn quic11_cid_equal(a: &List<Int>, b: &List<Int>, b_offset: Int) -> Bool
fn quic11_find_slot(slots: &List<Quic11SlotInfo>, dcid: &List<Int>) -> Int
fn quic11_route(slots: &List<Quic11SlotInfo>, datagram: &List<Int>, peer_host: &String, peer_port: Int, max_conns: Int, max_per_address: Int, require_retry: Bool, retry_token_ok: Bool) -> Quic11Route
fn quic11_expired_slots(slots: &List<Quic11SlotInfo>, now_ms: Int, idle_ms: Int) -> List<Int>
fn quic11_multi_listen(port: Int, config: &QuicServerConfig, max_conns: Int, max_per_address: Int) -> Result<Quic11MultiServer, String>
fn quic11_send_to_peer(server: &Quic11MultiServer, peer_host: &String, peer_port: Int, data: &String) -> Bool
fn quic11_multi_conn_count( server: &Quic11MultiServer) -> Int
fn quic11_multi_established_count( server: &Quic11MultiServer) -> Int
fn quic11_multi_create( server: &mut Quic11MultiServer, datagram: &List<Int>, peer_host: &String, peer_port: Int) -> Int
fn quic11_multi_sync_slot( server: &mut Quic11MultiServer, slot: Int) -> Unit
fn quic11_multi_pump(server: &mut Quic11MultiServer, wait_ms: Int) -> Int
fn quic11_multi_close( server: &mut Quic11MultiServer) -> Unit
fn quic11_multi_readable_stream( server: &Quic11MultiServer, slot: Int) -> Int
fn quic11_multi_stream_recv( server: &mut Quic11MultiServer, slot: Int, stream_id: Int) -> QuicStreamRead
fn quic11_multi_stream_send( server: &mut Quic11MultiServer, slot: Int, stream_id: Int, data: &String, fin: Bool) -> Bool
fn quic13_hystart_new(window_end: Int) -> Quic13HyStart
fn quic13_hystart_thresh_ms(last_round_min_ms: Int) -> Int
fn quic13_hystart_growth_divisor(hs: &Quic13HyStart) -> Int
fn quic13_hystart_on_ack(hs: &mut Quic13HyStart, rtt_sample_ms: Int, largest_acked: Int, last_sent_packet: Int) -> Int
fn quic13_cubic_on_ack_hystart(cc: &mut Quic11Cubic, hs: &mut Quic13HyStart, acked_bytes: Int, now_ms: Int, rtt_sample_ms: Int, largest_acked: Int, last_sent_packet: Int) -> Int
```
