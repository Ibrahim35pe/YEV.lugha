# `std/quic_live15.yev`

YEV standard library: QUIC live 0-RTT / version-2
Public name: `quic_live` (closure70-b alias; the file
and API keep their historical `quic_live15` names for
compatibility -- import `std/quic_live15.yev`).
binding (written in YEV) -- closure batch 15 track D,
stages 12-13.

std/quic.yev already had the cryptography and the
decisions: version-2 packet-type rotation, Initial
salts, "quicv2" HKDF labels, Retry tags (RFC 9369),
compatible version negotiation (RFC 9368), 0-RTT early
keys, the fail-closed acceptance decision and the
anti-replay cache. What was named unmet is the binding
of those pieces into the connection state machine:
the live QuicConn still negotiated version 1 only and
dropped 0-RTT packets on sight. This unit is that
binding, additions only (std/quic.yev is untouched):

1. Version binding. quic15_bind_version chooses the
version from the peer's advertised list with the
RFC 9368 downgrade check, stamps it on the
QuicConn, and installs the version-correct Initial
keys for this endpoint's direction. Long headers
are built and parsed with the wire packet type of
the bound version (the v1 helpers in std/quic.yev
read the raw type bits, which under v2 would call
an Initial a 0-RTT packet and a Retry a Handshake).
Version Negotiation and Retry packets are built,
parsed and verified for the bound version.

2. 0-RTT in the application packet-number space.
RFC 9000 12.3: 0-RTT and 1-RTT share one PN space.
Early packets therefore draw packet numbers from
conn.spaces[QUIC_LEVEL_APPLICATION], are recorded
there for ACK/loss accounting, and received early
packets mark that same space (duplicate detection,
largest-received, ACK pending). Early stream data
lands in the connection's real stream table through
quic_process_frame, under the remembered transport
parameters installed at offer/accept time -- not in
a side buffer that later has to be reconciled.

3. The early-data lifecycle as state, not advice:
offered -> accepted | rejected -> discarded.
Rejection queues every early stream range for
1-RTT retransmission (send_lost), clears FIN-sent,
removes the early sent-packet records and their
congestion accounting, and destroys the early keys.
Acceptance keeps the data as sent; keys are
discarded once the handshake confirms
(quic15_discard_early). Frame types that may not
appear in 0-RTT (ACK, CRYPTO, NEW_TOKEN,
HANDSHAKE_DONE -- RFC 9000 12.4 table 3) are
refused on send and reject the whole packet on
receive, before any frame is applied. The
max_early_data_size budget is enforced on STREAM
payload bytes in both directions.

4. Server acceptance runs the existing decision plus
the anti-replay cache as one step: a fingerprint
is recorded only on acceptance, a full cache
rejects, and a replayed (ticket, ClientHello
random) pair rejects even if everything else is
in order.

Honest scope: this binds packets to a QuicConn; it
does not replace the TLS handshake driver inside
std/quic.yev (PSK resumption in the ClientHello and
the early_data extension remain the caller's TLS
layer, which supplies the PSK, suite and ClientHello
transcript hash here). Sending returns the protected
packet for the caller's datagram path (coalescing an
Initial and a 0-RTT packet into one datagram is then
a plain concatenation, as RFC 9000 12.2 allows);
quic15_send_early_datagram does send on the
connection's socket when one is bound. Phone/device
proof is last, as ordered.

## Status

**(3) not yet complete in the documents' full sense** — component `quic_live15`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/quic_live15.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/quic_live15.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/quic_live15.yev (see docs/std/quic_live15.md).
// Build and run: yevc run examples/std/quic_live15.yev
// Expected stdout:
// padding_early=true
// ack_early=false
import "../../std/quic_live15.yev";

fn main() -> Int {
    println("padding_early=" + to_string(quic15_frame_allowed_early(QUIC_FRAME_PADDING)));
    println("ack_early=" + to_string(quic15_frame_allowed_early(QUIC_FRAME_ACK)));
    return 0;
}
```

Output:

```output
padding_early=true
ack_early=false
```

## Types

- `struct Quic15Binding`
- `struct Quic15PacketResult`
- `struct Quic15RecvResult`
- `struct Quic17PskOffer`

## Constants

`QUIC15_EARLY_NONE`, `QUIC15_EARLY_OFFERED`, `QUIC15_EARLY_ACCEPTED`, `QUIC15_EARLY_REJECTED`, `QUIC15_EARLY_DISCARDED`, `QUIC17_EXT_PRE_SHARED_KEY`, `QUIC17_EXT_EARLY_DATA`, `QUIC17_EXT_PSK_MODES`, `QUIC17_PSK_DHE_KE`, `QUIC18_CC_CUBIC`, `QUIC18_CC_BBR`, `QUIC19_CLOCK_GRANULARITY_US`, `QUIC20_PACKET_THRESHOLD`, `QUIC20_PERSISTENT_THRESHOLD`, `QUIC_EARLY_NONE`, `QUIC_EARLY_OFFERED`, `QUIC_EARLY_ACCEPTED`, `QUIC_EARLY_REJECTED`, `QUIC_EARLY_DISCARDED`, `QUIC_EXT_PRE_SHARED_KEY`, `QUIC_EXT_EARLY_DATA`, `QUIC_EXT_PSK_MODES`, `QUIC_PSK_DHE_KE`, `QUIC_CC_CUBIC`, `QUIC_CC_BBR`, `QUIC_CLOCK_GRANULARITY_US`, `QUIC_PACKET_THRESHOLD`, `QUIC_PERSISTENT_THRESHOLD`

## Functions

106 top-level functions. Methods on the types above are documented by their declarations in `std/quic_live15.yev` and by `yevc doc std/quic_live15.yev`.

```text
fn quic15_binding_new(replay_capacity: Int) -> Quic15Binding
fn quic15_copy(s: &String) -> String
fn quic15_install_initial_keys(conn: &mut QuicConn, binding: &Quic15Binding, dcid: &List<Int>) -> Bool
fn quic15_bind_chosen(conn: &mut QuicConn, binding: &mut Quic15Binding, version: Int, dcid: &List<Int>) -> Bool
fn quic15_bind_version(conn: &mut QuicConn, binding: &mut Quic15Binding, peer_versions: &List<Int>, dcid: &List<Int>) -> Int
fn quic15_long_header(logical_type: Int, version: Int, dcid: &List<Int>, scid: &List<Int>, token: &List<Int>, length: Int) -> List<Int>
fn quic15_parse_long_header(bytes: &List<Int>) -> QuicPacketHeader
fn quic15_build_version_negotiation(dcid: &List<Int>, scid: &List<Int>) -> List<Int>
fn quic15_version_negotiation_choice( binding: &Quic15Binding, packet: &List<Int>) -> Int
fn quic15_build_retry(binding: &Quic15Binding, original_dcid: &List<Int>, dcid: &List<Int>, scid: &List<Int>, token: &List<Int>) -> List<Int>
fn quic15_verify_retry(binding: &Quic15Binding, original_dcid: &List<Int>, packet: &List<Int>) -> Bool
fn quic15_frame_allowed_early(kind: Int) -> Bool
fn quic15_install_remembered(conn: &mut QuicConn, binding: &mut Quic15Binding, max_data: Int, max_stream_data: Int, max_streams_bidi: Int, max_streams_uni: Int) -> Unit
fn quic15_client_offer_early(conn: &mut QuicConn, binding: &mut Quic15Binding, psk: &List<Int>, suite: Int, client_hello_hash: &List<Int>, ticket_version: Int, max_early_data: Int, remembered_max_data: Int, remembered_max_stream_data: Int, remembered_max_streams_bidi: Int, remembered_max_streams_uni: Int) -> QuicEarlyDataDecision
fn quic15_server_accept_early(conn: &mut QuicConn, binding: &mut Quic15Binding, offer: &QuicEarlyDataOffer, psk: &List<Int>, suite: Int, client_hello_hash: &List<Int>, ticket: &List<Int>, client_random: &List<Int>, now_ms: Int, remembered_max_stream_data: Int, remembered_max_streams_uni: Int) -> QuicEarlyDataDecision
fn quic15_packet_fail(reason: &String) -> Quic15PacketResult
fn quic15_protect_long(conn: &mut QuicConn, binding: &Quic15Binding, logical_type: Int, space: Int, keys: &QuicKeys, frames: &List<QuicFrame>, record_stream_id: Int, record_stream_offset: Int, record_stream_len: Int, record_stream_fin: Bool) -> Quic15PacketResult
fn quic15_send_early_stream(conn: &mut QuicConn, binding: &mut Quic15Binding, stream_id: Int, data: &List<Int>, fin: Bool) -> Quic15PacketResult
fn quic15_send_early_frames(conn: &mut QuicConn, binding: &mut Quic15Binding, frames: &List<QuicFrame>) -> Quic15PacketResult
fn quic15_send_early_datagram(conn: &mut QuicConn, binding: &mut Quic15Binding, stream_id: Int, data: &List<Int>, fin: Bool) -> Quic15PacketResult
fn quic15_recv_fail(reason: &String) -> Quic15RecvResult
fn quic15_recv_early_packet(conn: &mut QuicConn, binding: &mut Quic15Binding, packet: &List<Int>) -> Quic15RecvResult
fn quic15_client_early_verdict(conn: &mut QuicConn, binding: &mut Quic15Binding, accepted: Bool) -> Bool
fn quic15_discard_early(binding: &mut Quic15Binding) -> Unit
fn quic15_next_app_secret(binding: &Quic15Binding, secret: &List<Int>, suite: Int) -> List<Int>
fn quic15_send_initial_crypto(conn: &mut QuicConn, binding: &mut Quic15Binding, crypto_data: &List<Int>) -> Quic15PacketResult
fn quic15_recv_initial_packet(conn: &mut QuicConn, binding: &mut Quic15Binding, packet: &List<Int>) -> Quic15RecvResult
fn quic16_chr(b: Int) -> String
fn quic16_early_data_ext_client() -> String
fn quic16_early_data_ext_ticket(max_early: Int) -> String
fn quic16_early_data_ext_parse(ext: &String, is_ticket: Bool) -> Int
fn quic16_psk_obfuscated_age(age_ms: Int, age_add: Int) -> Int
fn quic16_psk_age_within(obfuscated: Int, age_add: Int, server_age_ms: Int, tolerance_ms: Int) -> Bool
fn quic16_ecn_ack_valid(prev0: Int, prev1: Int, prevce: Int, ect0: Int, ect1: Int, ce: Int, acked: Int) -> Bool
fn quic16_pacing_delay_us(bytes: Int, rate_bps: Int) -> Int
fn quic17_hello_ext_len_at(hello: &List<Int>) -> Int
fn quic17_hello_ext_position(hello: &List<Int>, wanted: Int) -> Int
fn quic17_psk_client_hello(base: &List<Int>, identity: &List<Int>, psk: &List<Int>, suite: Int, is_resumption: Bool, obfuscated_age: Int, offer_early_data: Bool) -> List<Int>
fn quic17_psk_offer_bad(error: &String) -> Quic17PskOffer
fn quic17_psk_offer_parse(hello: &List<Int>, suite: Int) -> Quic17PskOffer
fn quic17_psk_binder_valid(hello: &List<Int>, psk: &List<Int>, suite: Int, is_resumption: Bool) -> Bool
fn quic17_psk_selected_ext(index: Int) -> List<Int>
fn quic17_psk_selected_parse(ext: &List<Int>) -> Int
fn quic17_ee_early_data_state(ee: &List<Int>) -> Int
fn quic18_ecn_counts(marks: &List<Int>) -> List<Int>
fn quic18_ce_response_factor_milli(prev_ce: Int, new_ce: Int) -> Int
fn quic18_cc_select(loss_ppm: Int, rtt_us: Int, bw_bps: Int) -> Int
fn quic18_hystart_exit(rtt_min_us: Int, rtt_cur_us: Int) -> Int
fn quic18_pacing_tokens(current: Int, capacity: Int, rate_bps: Int, elapsed_us: Int) -> Int
fn quic19_ack_delay_decode(encoded: Int, exponent: Int) -> Int
fn quic19_rtt_update(smoothed_us: Int, var_us: Int, min_us: Int, latest_us: Int, ack_delay_us: Int, max_ack_delay_us: Int, handshake_confirmed: Bool) -> List<Int>
fn quic19_pto_us(smoothed_us: Int, var_us: Int, max_ack_delay_us: Int, backoff: Int) -> Int
fn quic20_loss_delay_us(latest_us: Int, smoothed_us: Int) -> Int
fn quic20_packet_lost(packet_number: Int, largest_acked: Int, sent_us: Int, now_us: Int, latest_us: Int, smoothed_us: Int) -> Int
fn quic20_persistent_congestion_us( smoothed_us: Int, var_us: Int, max_ack_delay_us: Int) -> Int
fn quic20_is_persistent_congestion( first_loss_us: Int, last_loss_us: Int, smoothed_us: Int, var_us: Int, max_ack_delay_us: Int) -> Int
fn quic_binding_new(replay_capacity: Int) -> Quic15Binding
fn quic_install_initial_keys( conn: &mut QuicConn, binding: &Quic15Binding, dcid: &List<Int> ) -> Bool
fn quic_bind_chosen( conn: &mut QuicConn, binding: &mut Quic15Binding, version: Int, dcid: &List<Int> ) -> Bool
fn quic_bind_version( conn: &mut QuicConn, binding: &mut Quic15Binding, peer_versions: &List<Int>, dcid: &List<Int> ) -> Int
fn quic_long_header( logical_type: Int, version: Int, dcid: &List<Int>, scid: &List<Int>, token: &List<Int>, length: Int ) -> List<Int>
fn quic_version_negotiation_choice( binding: &Quic15Binding, packet: &List<Int> ) -> Int
fn quic_frame_allowed_early(kind: Int) -> Bool
fn quic_install_remembered( conn: &mut QuicConn, binding: &mut Quic15Binding, max_data: Int, max_stream_data: Int, max_streams_bidi: Int, max_streams_uni: Int ) -> Unit
fn quic_client_offer_early( conn: &mut QuicConn, binding: &mut Quic15Binding, psk: &List<Int>, suite: Int, client_hello_hash: &List<Int>, ticket_version: Int, max_early_data: Int, remembered_max_data: Int, remembered_max_stream_data: Int, remembered_max_streams_bidi: Int, remembered_max_streams_uni: Int ) -> QuicEarlyDataDecision
fn quic_server_accept_early( conn: &mut QuicConn, binding: &mut Quic15Binding, offer: &QuicEarlyDataOffer, psk: &List<Int>, suite: Int, client_hello_hash: &List<Int>, ticket: &List<Int>, client_random: &List<Int>, now_ms: Int, remembered_max_stream_data: Int, remembered_max_streams_uni: Int ) -> QuicEarlyDataDecision
fn quic_packet_fail(reason: &String) -> Quic15PacketResult
fn quic_protect_long( conn: &mut QuicConn, binding: &Quic15Binding, logical_type: Int, space: Int, keys: &QuicKeys, frames: &List<QuicFrame>, record_stream_id: Int, record_stream_offset: Int, record_stream_len: Int, record_stream_fin: Bool ) -> Quic15PacketResult
fn quic_send_early_stream( conn: &mut QuicConn, binding: &mut Quic15Binding, stream_id: Int, data: &List<Int>, fin: Bool ) -> Quic15PacketResult
fn quic_send_early_frames( conn: &mut QuicConn, binding: &mut Quic15Binding, frames: &List<QuicFrame> ) -> Quic15PacketResult
fn quic_send_early_datagram( conn: &mut QuicConn, binding: &mut Quic15Binding, stream_id: Int, data: &List<Int>, fin: Bool ) -> Quic15PacketResult
fn quic_recv_fail(reason: &String) -> Quic15RecvResult
fn quic_recv_early_packet( conn: &mut QuicConn, binding: &mut Quic15Binding, packet: &List<Int> ) -> Quic15RecvResult
fn quic_client_early_verdict( conn: &mut QuicConn, binding: &mut Quic15Binding, accepted: Bool ) -> Bool
fn quic_discard_early(binding: &mut Quic15Binding) -> Unit
fn quic_next_app_secret( binding: &Quic15Binding, secret: &List<Int>, suite: Int ) -> List<Int>
fn quic_send_initial_crypto( conn: &mut QuicConn, binding: &mut Quic15Binding, crypto_data: &List<Int> ) -> Quic15PacketResult
fn quic_recv_initial_packet( conn: &mut QuicConn, binding: &mut Quic15Binding, packet: &List<Int> ) -> Quic15RecvResult
fn quic_chr(b: Int) -> String
fn quic_early_data_ext_client() -> String
fn quic_early_data_ext_ticket(max_early: Int) -> String
fn quic_early_data_ext_parse(ext: &String, is_ticket: Bool) -> Int
fn quic_psk_obfuscated_age(age_ms: Int, age_add: Int) -> Int
fn quic_psk_age_within( obfuscated: Int, age_add: Int, server_age_ms: Int, tolerance_ms: Int ) -> Bool
fn quic_ecn_ack_valid( prev0: Int, prev1: Int, prevce: Int, ect0: Int, ect1: Int, ce: Int, acked: Int ) -> Bool
fn quic_pacing_delay_us(bytes: Int, rate_bps: Int) -> Int
fn quic_hello_ext_len_at(hello: &List<Int>) -> Int
fn quic_hello_ext_position(hello: &List<Int>, wanted: Int) -> Int
fn quic_psk_client_hello( base: &List<Int>, identity: &List<Int>, psk: &List<Int>, suite: Int, is_resumption: Bool, obfuscated_age: Int, offer_early_data: Bool ) -> List<Int>
fn quic_psk_offer_bad(error: &String) -> Quic17PskOffer
fn quic_psk_offer_parse(hello: &List<Int>, suite: Int) -> Quic17PskOffer
fn quic_psk_binder_valid( hello: &List<Int>, psk: &List<Int>, suite: Int, is_resumption: Bool ) -> Bool
fn quic_psk_selected_ext(index: Int) -> List<Int>
fn quic_psk_selected_parse(ext: &List<Int>) -> Int
fn quic_ee_early_data_state(ee: &List<Int>) -> Int
fn quic_ecn_counts(marks: &List<Int>) -> List<Int>
fn quic_ce_response_factor_milli(prev_ce: Int, new_ce: Int) -> Int
fn quic_cc_select(loss_ppm: Int, rtt_us: Int, bw_bps: Int) -> Int
fn quic_hystart_exit(rtt_min_us: Int, rtt_cur_us: Int) -> Int
fn quic_pacing_tokens( current: Int, capacity: Int, rate_bps: Int, elapsed_us: Int ) -> Int
fn quic_ack_delay_decode(encoded: Int, exponent: Int) -> Int
fn quic_rtt_update( smoothed_us: Int, var_us: Int, min_us: Int, latest_us: Int, ack_delay_us: Int, max_ack_delay_us: Int, handshake_confirmed: Bool ) -> List<Int>
fn quic_pto_us( smoothed_us: Int, var_us: Int, max_ack_delay_us: Int, backoff: Int ) -> Int
fn quic_loss_delay_us(latest_us: Int, smoothed_us: Int) -> Int
fn quic_packet_lost( packet_number: Int, largest_acked: Int, sent_us: Int, now_us: Int, latest_us: Int, smoothed_us: Int ) -> Int
fn quic_persistent_congestion_us( smoothed_us: Int, var_us: Int, max_ack_delay_us: Int ) -> Int
```
