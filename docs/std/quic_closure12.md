# `std/quic_closure12.yev`

YEV standard library: QUIC congestion-control execution
Public name: `quic_congestion` (closure70-b alias; the file
and API keep their historical `quic_closure12` names for
compatibility -- import `std/quic_closure12.yev`).
layer (written in YEV) -- closure batch 12, stages 12-13.

Batch 11 (std/quic_cc.yev) closed CUBIC, the pacing token
bucket, the ECN validation decision layer and the
multi-connection server, and named the remainders:
HyStart, ECN marking in the runtime, and binding
CUBIC/pacing inside a live send loop (the connection
engine still defaults to NewReno). This unit closes the
closable parts, additions only:

1. HyStart++ (RFC 9406) slow-start exit: per-round
minimum-RTT tracking, eta = clamp(lastRoundMinRTT/8,
4ms, 16ms), entry into Conservative Slow Start (CSS)
after L=8 RTT samples in a round whose minimum rose
by at least eta, CSS window growth divided by 4,
exit back to slow start when the round minimum falls
below the CSS baseline + eta, and exit from slow
start (ssthresh = cwnd) after 5 CSS rounds. A round
here is one cwnd of newly acknowledged bytes (the
byte-counting equivalent of the RFC's packet round
boundary); that substitution is named, not hidden.

2. BBR (draft-ietf-ccwg-bbr, version 1 model): delivery
-rate estimation, windowed-max bandwidth filter over
the last 10 rounds, min-RTT filter with 10s expiry,
STARTUP (pacing gain 2.885, cwnd gain 2) with
full-pipe detection (bandwidth growth under 25% for
3 rounds), DRAIN (pacing gain 1/2.885) until inflight
reaches the BDP, PROBE_BW gain cycling
(1.25, 0.75, 1, 1, 1, 1, 1, 1) advancing once per
round, and PROBE_RTT (cwnd capped at 4 datagrams
for 200ms) when the min-RTT filter expires. BBR v1
does not respond to loss or CE marks by shrinking
the window; persistent congestion still collapses
to the minimum window. That is the algorithm, stated
plainly so nobody mistakes it for a missing branch.

3. Algorithm decision + unified execution: a
deterministic policy chooses NewReno / CUBIC / BBR
from path signals (queueing delay, loss rate, window
size, RTT), and Quic12Cc executes the chosen
controller together with HyStart++ (Reno/CUBIC slow
start), the batch-11 pacer and the batch-11 ECN
validator as one send gate: quic12_cc_send_gate
answers allowed / wait_ms / ECN mark / reason for
the next datagram, quic12_cc_on_send accounts it,
quic12_cc_on_ack consumes ACK + ECN counts (a CE
increase is exactly one congestion response for
Reno/CUBIC), quic12_cc_on_loss consumes loss. This
is the binding a live send loop calls per datagram;
std/quic.yev's internal NewReno remains the engine
default because additions-only forbids rewiring it,
and that boundary is named in the closure doc.

4. Multi-connection server execution wrapper over the
batch-11 server: one Quic12Cc per connection slot
(kept in sync across slot creation/reaping by peer
identity), gated stream sends, round-robin fairness
across readable slots, and idle-slot reporting.
ECN marking itself still needs a socket surface
(IP_TOS / IPV6_TCLASS) the runtime does not expose;
the gate returns the exact codepoint to apply and
the validator consumes the counts that already
arrive in ACK_ECN frames. Runtime marking remains
the named remainder -- it is not faked here.

## Status

**(3) not yet complete in the documents' full sense** — component `quic_closure12`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/quic_closure12.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/quic_closure12.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/quic_closure12.yev (see docs/std/quic_closure12.md).
// Build and run: yevc run examples/std/quic_closure12.yev
// Expected stdout:
// algo1=cubic
// algo2=bbr
import "../../std/quic_closure12.yev";

fn main() -> Int {
    println("algo1=" + quic12_algo_name(QUIC12_ALGO_CUBIC));
    println("algo2=" + quic12_algo_name(QUIC12_ALGO_BBR));
    return 0;
}
```

Output:

```output
algo1=cubic
algo2=bbr
```

## Types

- `struct Quic12HyStart`
- `struct Quic12HyStartResult`
- `struct Quic12Bbr`
- `struct Quic12Cc`
- `struct Quic12Gate`
- `struct Quic12AckResult`
- `struct Quic12MultiServer`
- `struct Quic12SendResult`

## Constants

`QUIC12_ALGO_RENO`, `QUIC12_ALGO_CUBIC`, `QUIC12_ALGO_BBR`, `QUIC12_HS_ACT_NONE`, `QUIC12_HS_ACT_ENTER_CSS`, `QUIC12_HS_ACT_EXIT_CSS`, `QUIC12_HS_ACT_EXIT_SLOW_START`, `QUIC12_HS_L`, `QUIC12_HS_CSS_ROUNDS`, `QUIC12_HS_CSS_GROWTH_DIVISOR`, `QUIC12_BBR_STARTUP`, `QUIC12_BBR_DRAIN`, `QUIC12_BBR_PROBE_BW`, `QUIC12_BBR_PROBE_RTT`, `QUIC12_GATE_OK`, `QUIC12_GATE_CWND`, `QUIC12_GATE_PACING`, `QUIC_ALGO_RENO`, `QUIC_ALGO_CUBIC`, `QUIC_ALGO_BBR`, `QUIC_HS_ACT_NONE`, `QUIC_HS_ACT_ENTER_CSS`, `QUIC_HS_ACT_EXIT_CSS`, `QUIC_HS_ACT_EXIT_SLOW_START`, `QUIC_HS_L`, `QUIC_HS_CSS_ROUNDS`, `QUIC_HS_CSS_GROWTH_DIVISOR`, `QUIC_BBR_STARTUP`, `QUIC_BBR_DRAIN`, `QUIC_BBR_PROBE_BW`, `QUIC_BBR_PROBE_RTT`, `QUIC_GATE_OK`, `QUIC_GATE_CWND`, `QUIC_GATE_PACING`

## Functions

72 top-level functions. Methods on the types above are documented by their declarations in `std/quic_closure12.yev` and by `yevc doc std/quic_closure12.yev`.

```text
fn quic12_copy(s: &String) -> String
fn quic12_algo_name(algo: Int) -> String
fn quic12_choose_cc(min_rtt_ms: Int, smoothed_rtt_ms: Int, loss_permille: Int, cwnd_bytes: Int) -> Int
fn quic12_choose_cc_reason(min_rtt_ms: Int, smoothed_rtt_ms: Int, loss_permille: Int, cwnd_bytes: Int) -> String
fn quic12_hystart_eta(last_round_min_rtt_ms: Int) -> Int
fn quic12_hystart_new(initial_cwnd: Int) -> Quic12HyStart
fn quic12_hystart_on_ack(hs: &mut Quic12HyStart, acked_bytes: Int, rtt_ms: Int, cwnd: Int) -> Quic12HyStartResult
fn quic12_bbr_state_name(state: Int) -> String
fn quic12_bbr_cycle_gain(index: Int) -> Float
fn quic12_bbr_new(max_datagram: Int, now_ms: Int) -> Quic12Bbr
fn quic12_bbr_bdp(bbr: &Quic12Bbr) -> Int
fn quic12_bbr_pacing_rate(bbr: &Quic12Bbr) -> Float
fn quic12_bbr_enter_probe_bw(bbr: &mut Quic12Bbr) -> Unit
fn quic12_bbr_on_ack(bbr: &mut Quic12Bbr, acked_bytes: Int, interval_ms: Int, rtt_ms: Int, inflight_bytes: Int, now_ms: Int) -> Unit
fn quic12_bbr_on_loss(bbr: &mut Quic12Bbr, persistent: Bool) -> Bool
fn quic12_cc_new(algo: Int, max_datagram: Int, now_ms: Int) -> Quic12Cc
fn quic12_cc_cwnd(cc: &Quic12Cc) -> Int
fn quic12_cc_ssthresh(cc: &Quic12Cc) -> Int
fn quic12_cc_pacing_rate(cc: &Quic12Cc) -> Float
fn quic12_cc_refresh_pacer(cc: &mut Quic12Cc) -> Unit
fn quic12_cc_send_gate(cc: &mut Quic12Cc, bytes: Int, now_ms: Int) -> Quic12Gate
fn quic12_cc_on_send(cc: &mut Quic12Cc, bytes: Int, mark: Int, now_ms: Int) -> Unit
fn quic12_cc_congestion_event(cc: &mut Quic12Cc, event_time_ms: Int, now_ms: Int, persistent: Bool) -> Bool
fn quic12_cc_on_ack(cc: &mut Quic12Cc, acked_bytes: Int, acked_packets: Int, rtt_ms: Int, interval_ms: Int, ecn0: Int, ecn1: Int, ce: Int, now_ms: Int) -> Quic12AckResult
fn quic12_cc_on_loss(cc: &mut Quic12Cc, lost_bytes: Int, loss_time_ms: Int, now_ms: Int, persistent: Bool) -> Bool
fn quic12_multi_listen(port: Int, config: &QuicServerConfig, max_conns: Int, max_per_address: Int, algo: Int) -> Result<Quic12MultiServer, String>
fn quic12_multi_sync_ccs(server: &mut Quic12MultiServer) -> Unit
fn quic12_multi_pump(server: &mut Quic12MultiServer, wait_ms: Int) -> Int
fn quic12_multi_conn_count(server: &Quic12MultiServer) -> Int
fn quic12_multi_established_count( server: &Quic12MultiServer) -> Int
fn quic12_round_robin(ready: &List<Bool>, cursor: Int) -> Int
fn quic12_multi_next_readable( server: &mut Quic12MultiServer) -> Int
fn quic12_multi_readable_stream( server: &Quic12MultiServer, slot: Int) -> Int
fn quic12_multi_stream_recv( server: &mut Quic12MultiServer, slot: Int, stream_id: Int) -> QuicStreamRead
fn quic12_multi_stream_send( server: &mut Quic12MultiServer, slot: Int, stream_id: Int, data: &String, fin: Bool, now_ms: Int) -> Quic12SendResult
fn quic12_multi_idle_slots(server: &Quic12MultiServer, now_ms: Int, idle_ms: Int) -> List<Int>
fn quic12_multi_close(server: &mut Quic12MultiServer) -> Unit
fn quic_copy(s: &String) -> String
fn quic_algo_name(algo: Int) -> String
fn quic_choose_cc( min_rtt_ms: Int, smoothed_rtt_ms: Int, loss_permille: Int, cwnd_bytes: Int ) -> Int
fn quic_choose_cc_reason( min_rtt_ms: Int, smoothed_rtt_ms: Int, loss_permille: Int, cwnd_bytes: Int ) -> String
fn quic_hystart_eta(last_round_min_rtt_ms: Int) -> Int
fn quic_hystart_new(initial_cwnd: Int) -> Quic12HyStart
fn quic_hystart_on_ack( hs: &mut Quic12HyStart, acked_bytes: Int, rtt_ms: Int, cwnd: Int ) -> Quic12HyStartResult
fn quic_bbr_state_name(state: Int) -> String
fn quic_bbr_cycle_gain(index: Int) -> Float
fn quic_bbr_new(max_datagram: Int, now_ms: Int) -> Quic12Bbr
fn quic_bbr_bdp(bbr: &Quic12Bbr) -> Int
fn quic_bbr_pacing_rate(bbr: &Quic12Bbr) -> Float
fn quic_bbr_enter_probe_bw(bbr: &mut Quic12Bbr) -> Unit
fn quic_bbr_on_ack( bbr: &mut Quic12Bbr, acked_bytes: Int, interval_ms: Int, rtt_ms: Int, inflight_bytes: Int, now_ms: Int ) -> Unit
fn quic_bbr_on_loss(bbr: &mut Quic12Bbr, persistent: Bool) -> Bool
fn quic_cc_new(algo: Int, max_datagram: Int, now_ms: Int) -> Quic12Cc
fn quic_cc_cwnd(cc: &Quic12Cc) -> Int
fn quic_cc_ssthresh(cc: &Quic12Cc) -> Int
fn quic_cc_pacing_rate(cc: &Quic12Cc) -> Float
fn quic_cc_refresh_pacer(cc: &mut Quic12Cc) -> Unit
fn quic_cc_send_gate( cc: &mut Quic12Cc, bytes: Int, now_ms: Int ) -> Quic12Gate
fn quic_cc_on_send( cc: &mut Quic12Cc, bytes: Int, mark: Int, now_ms: Int ) -> Unit
fn quic_cc_congestion_event( cc: &mut Quic12Cc, event_time_ms: Int, now_ms: Int, persistent: Bool ) -> Bool
fn quic_multi_listen( port: Int, config: &QuicServerConfig, max_conns: Int, max_per_address: Int, algo: Int ) -> Result<Quic12MultiServer, String>
fn quic_multi_sync_ccs(server: &mut Quic12MultiServer) -> Unit
fn quic_multi_pump(server: &mut Quic12MultiServer, wait_ms: Int) -> Int
fn quic_multi_conn_count(server: &Quic12MultiServer) -> Int
fn quic_multi_established_count(server: &Quic12MultiServer) -> Int
fn quic_round_robin(ready: &List<Bool>, cursor: Int) -> Int
fn quic_multi_next_readable(server: &mut Quic12MultiServer) -> Int
fn quic_multi_readable_stream( server: &Quic12MultiServer, slot: Int ) -> Int
fn quic_multi_stream_recv( server: &mut Quic12MultiServer, slot: Int, stream_id: Int ) -> QuicStreamRead
fn quic_multi_stream_send( server: &mut Quic12MultiServer, slot: Int, stream_id: Int, data: &String, fin: Bool, now_ms: Int ) -> Quic12SendResult
fn quic_multi_idle_slots( server: &Quic12MultiServer, now_ms: Int, idle_ms: Int ) -> List<Int>
fn quic_multi_close(server: &mut Quic12MultiServer) -> Unit
```
