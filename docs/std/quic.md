# `std/quic.yev`

YEV standard library: QUIC version 1 transport (written
in YEV), RFC 9000 (transport), RFC 9001 (TLS 1.3 key
schedule and packet protection), RFC 9002 (loss recovery
and congestion control), RFC 9221 (unreliable datagrams),
RFC 9368 (compatible version negotiation parameters),
RFC 9369 version 2 recognised in Version Negotiation but
not negotiated (see docs/deepen13-quic.md).

This is the transport DNS-over-QUIC (RFC 9250, in
std/dns.yev) runs over, and a general client/server QUIC:
long/short header packets with header protection, Initial
/ Handshake / 1-RTT packet number spaces, TLS 1.3
handshake in CRYPTO frames with mandatory certificate
verification (no skip-verify mode anywhere, as in
std/tls.yev), streams with flow control, ACK ranges, loss
detection (packet + time threshold), PTO probes, RTT
estimation, NewReno-style congestion control, Retry
address validation, Version Negotiation, stateless reset
tokens, connection-ID issuance/retirement, key update,
idle timeout, anti-amplification limits, DATAGRAM frames,
and a path-validation / connection-migration decision
layer.

Honest limits (enumerated in docs/deepen13-quic.md): no
0-RTT and no PSK resumption handshake (NewSessionTicket
messages are captured and exposed, not yet usable), no
QUIC v2 negotiation, x25519 key share only (the TLS
stack's groups), one connection per UDP socket on the
server side, and migration needs an unconnected socket: where the
environment refuses explicit-address sendto (EPERM, as in
this sandbox) the connection falls back to a connected
UDP socket and migration is reported unavailable by name
rather than faked. Congestion control is NewReno without
pacing or HyStart. Closure batch 26 adopted the
RFC 9002 decisions in this live loop: packet/time-
threshold loss with a loss timer in the pump, one
congestion response per recovery period, persistent-
congestion collapse over the exact lost span, and ECN
marking/counting on the live socket (ECT(0) out via
IP_TOS/IPV6_TCLASS, received codepoints counted per
packet-number space into ACK_ECN, CE increase as a
congestion event). Everything else above is exercised
against
an independent Python QUIC peer in
scripts/check_deepen13_quic.py.

## Status

**(3) not yet complete in the documents' full sense** — component `quic`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/quic.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/quic.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/quic.yev (see docs/std/quic.md).
// Build and run: yevc run examples/std/quic.yev
// Expected stdout:
// varint_len=4
// roundtrip=16384
// error=NO_ERROR
import "../../std/quic.yev";

fn main() -> Int {
    let encoded = quic_encode_varint(16384);
    let decoded = quic_read_varint(&encoded, 0);
    println("varint_len=" + to_string(quic_varint_len(16384)));
    println("roundtrip=" + to_string(decoded.value));
    println("error=" + quic_error_name(0));
    return 0;
}
```

Output:

```output
varint_len=4
roundtrip=16384
error=NO_ERROR
```

## Types

- `struct QuicVarint`
- `struct QuicTransportParams`
- `struct QuicParamsResult`
- `struct QuicPreferredAddress`
- `struct QuicFrame`
- `struct QuicFramesResult`
- `struct QuicKeys`
- `struct QuicInitialKeys`
- `struct QuicPacketHeader`
- `struct QuicProtected`
- `struct QuicUnprotected`
- `struct QuicRtt`
- `struct QuicCongestion`
- `struct QuicPathDecision`
- `struct QuicExtension`
- `struct QuicEeResult`
- `struct QuicStream`
- `struct QuicSentPacket`
- `struct QuicCryptoBuffer`
- `struct QuicPnSpace`
- `struct QuicClientConfig`
- `struct QuicServerConfig`
- `struct QuicConn`
- `struct QuicTokenResult`
- `struct QuicStats`
- `struct QuicStreamRead`
- `struct QuicEarlyDataOffer`
- `struct QuicEarlyDataDecision`
- `struct QuicReplayCache`

## Constants

`QUIC_VERSION_1`, `QUIC_VERSION_2`, `QUIC_LEVEL_INITIAL`, `QUIC_LEVEL_HANDSHAKE`, `QUIC_LEVEL_APPLICATION`, `QUIC_PACKET_INITIAL`, `QUIC_PACKET_ZERO_RTT`, `QUIC_PACKET_HANDSHAKE`, `QUIC_PACKET_RETRY`, `QUIC_NO_ERROR`, `QUIC_INTERNAL_ERROR`, `QUIC_CONNECTION_REFUSED`, `QUIC_FLOW_CONTROL_ERROR`, `QUIC_STREAM_LIMIT_ERROR`, `QUIC_STREAM_STATE_ERROR`, `QUIC_FINAL_SIZE_ERROR`, `QUIC_FRAME_ENCODING_ERROR`, `QUIC_TRANSPORT_PARAMETER_ERROR`, `QUIC_CONNECTION_ID_LIMIT_ERROR`, `QUIC_PROTOCOL_VIOLATION`, `QUIC_INVALID_TOKEN`, `QUIC_APPLICATION_ERROR`, `QUIC_CRYPTO_BUFFER_EXCEEDED`, `QUIC_KEY_UPDATE_ERROR`, `QUIC_AEAD_LIMIT_REACHED`, `QUIC_NO_VIABLE_PATH`, `QUIC_CRYPTO_ERROR_BASE`, `QUIC_FRAME_PADDING`, `QUIC_FRAME_PING`, `QUIC_FRAME_ACK`, `QUIC_FRAME_ACK_ECN`, `QUIC_FRAME_RESET_STREAM`, `QUIC_FRAME_STOP_SENDING`, `QUIC_FRAME_CRYPTO`, `QUIC_FRAME_NEW_TOKEN`, `QUIC_FRAME_STREAM_BASE`, `QUIC_FRAME_MAX_DATA`, `QUIC_FRAME_MAX_STREAM_DATA`, `QUIC_FRAME_MAX_STREAMS_BIDI`, `QUIC_FRAME_MAX_STREAMS_UNI`, `QUIC_FRAME_DATA_BLOCKED`, `QUIC_FRAME_STREAM_DATA_BLOCKED`, `QUIC_FRAME_STREAMS_BLOCKED_BIDI`, `QUIC_FRAME_STREAMS_BLOCKED_UNI`, `QUIC_FRAME_NEW_CONNECTION_ID`, `QUIC_FRAME_RETIRE_CONNECTION_ID`, `QUIC_FRAME_PATH_CHALLENGE`, `QUIC_FRAME_PATH_RESPONSE`, `QUIC_FRAME_CONNECTION_CLOSE`, `QUIC_FRAME_CONNECTION_CLOSE_APP`, `QUIC_FRAME_HANDSHAKE_DONE`, `QUIC_FRAME_DATAGRAM`, `QUIC_FRAME_DATAGRAM_LEN`, `QUIC_PATH_KEEP`, `QUIC_PATH_CHALLENGE`, `QUIC_PATH_SWITCH`, `QUIC_PATH_ABANDON`, `QUIC_PATH_REJECT_DISABLED`, `QUIC_PATH_WAIT`, `QUIC_STATE_HANDSHAKE`, `QUIC_STATE_ESTABLISHED`, `QUIC_STATE_CLOSING`, `QUIC_STATE_CLOSED`, `QUIC_EARLY_REJECT`, `QUIC_EARLY_ACCEPT`

## Functions

163 top-level functions. Methods on the types above are documented by their declarations in `std/quic.yev` and by `yevc doc std/quic.yev`.

```text
fn quic_error_name(code: Int) -> String
fn quic_varint_len(value: Int) -> Int
fn quic_push_varint(out: &mut List<Int>, value: Int) -> Unit
fn quic_encode_varint(value: Int) -> List<Int>
fn quic_read_varint(bytes: &List<Int>, at: Int) -> QuicVarint
fn quic_pn_len(largest_acked: Int, pn: Int) -> Int
fn quic_decode_pn(largest_received: Int, truncated: Int, pn_len: Int) -> Int
fn quic_clone_ints(values: &List<Int>) -> List<Int>
fn quic_clone_string(text: &String) -> String
fn quic_clone_list_of_lists(values: &List<List<Int>>) -> List<List<Int>>
fn quic_default_transport_params() -> QuicTransportParams
fn quic_clone_params(params: &QuicTransportParams) -> QuicTransportParams
fn quic_push_param_varint(out: &mut List<Int>, id: Int, value: Int) -> Unit
fn quic_push_param_bytes(out: &mut List<Int>, id: Int, value: &List<Int>) -> Unit
fn quic_encode_transport_params( params: &QuicTransportParams) -> List<Int>
fn quic_params_error(problem: &String) -> QuicParamsResult
fn quic_decode_transport_params(bytes: &List<Int>, from_server: Bool) -> QuicParamsResult
fn quic_encode_preferred_address( address: &QuicPreferredAddress) -> List<Int>
fn quic_decode_preferred_address(bytes: &List<Int>) -> QuicPreferredAddress
fn quic_interval_add(ranges: &mut List<Int>, start: Int, end: Int) -> Unit
fn quic_interval_contains(ranges: &List<Int>, value: Int) -> Bool
fn quic_interval_contiguous(ranges: &List<Int>, base: Int) -> Int
fn quic_interval_total(ranges: &List<Int>) -> Int
fn quic_frame(kind: Int) -> QuicFrame
fn quic_clone_frame(frame: &QuicFrame) -> QuicFrame
fn quic_frame_ack_eliciting(kind: Int) -> Bool
fn quic_frame_allowed_in_level(kind: Int, level: Int) -> Bool
fn quic_encode_frame(frame: &QuicFrame) -> List<Int>
fn quic_frames_error(problem: &String) -> QuicFramesResult
fn quic_decode_frames(bytes: &List<Int>) -> QuicFramesResult
fn quic_empty_keys() -> QuicKeys
fn quic_keys_ready(keys: &QuicKeys) -> Bool
fn quic_clone_keys(keys: &QuicKeys) -> QuicKeys
fn quic_keys_from_secret(secret: &List<Int>, suite: Int) -> QuicKeys
fn quic_next_secret(secret: &List<Int>, suite: Int) -> List<Int>
fn quic_initial_keys(dcid: &List<Int>) -> QuicInitialKeys
fn quic_hp_mask(keys: &QuicKeys, sample: &List<Int>) -> List<Int>
fn quic_header_error(problem: &String) -> QuicPacketHeader
fn quic_parse_long_header(bytes: &List<Int>) -> QuicPacketHeader
fn quic_build_long_header(packet_type: Int, version: Int, dcid: &List<Int>, scid: &List<Int>, token: &List<Int>, length: Int) -> List<Int>
fn quic_build_short_header(dcid: &List<Int>, spin: Bool, key_phase: Bool) -> List<Int>
fn quic_protect_packet(keys: &QuicKeys, header: &List<Int>, pn: Int, pn_len: Int, plaintext: &List<Int>) -> QuicProtected
fn quic_unprotect_error(problem: &String) -> QuicUnprotected
fn quic_unprotect_packet(keys: &QuicKeys, packet: &List<Int>, pn_offset: Int, largest_received: Int) -> QuicUnprotected
fn quic_retry_tag(original_dcid: &List<Int>, retry_without_tag: &List<Int>) -> List<Int>
fn quic_build_retry(original_dcid: &List<Int>, dcid: &List<Int>, scid: &List<Int>, token: &List<Int>) -> List<Int>
fn quic_verify_retry(original_dcid: &List<Int>, packet: &List<Int>) -> Bool
fn quic_build_version_negotiation(dcid: &List<Int>, scid: &List<Int>, versions: &List<Int>) -> List<Int>
fn quic_parse_version_negotiation(packet: &List<Int>) -> List<Int>
fn quic_stateless_reset_token(static_key: &List<Int>, cid: &List<Int>) -> List<Int>
fn quic_is_stateless_reset(packet: &List<Int>, tokens: &List<List<Int>>) -> Bool
fn quic_build_stateless_reset(cid: &List<Int>, token: &List<Int>, total_len: Int) -> List<Int>
fn quic_rtt_new() -> QuicRtt
fn quic_rtt_sample(rtt: &mut QuicRtt, latest_ms: Int, ack_delay_ms: Int) -> Unit
fn quic_pto_ms(rtt: &QuicRtt, max_ack_delay_ms: Int) -> Int
fn quic_loss_delay_ms(rtt: &QuicRtt) -> Int
fn quic_congestion_new(max_datagram: Int) -> QuicCongestion
fn quic_cc_on_ack(cc: &mut QuicCongestion, acked_bytes: Int) -> Unit
fn quic_cc_on_loss(cc: &mut QuicCongestion, persistent: Bool) -> Unit
fn quic_congestion_event(conn: &mut QuicConn, sent_ms: Int, persistent: Bool) -> Bool
fn quic_is_persistent_congestion(conn: &QuicConn, first_loss_ms: Int, last_loss_ms: Int) -> Bool
fn quic_migration_decide(peer_disabled: Bool, is_server: Bool, validated: Bool, challenge_age_ms: Int, validation_timeout_ms: Int, same_address: Bool, spinning_nat_suspected: Bool) -> QuicPathDecision
fn quic_build_client_hello(random: &List<Int>, public_key: &List<Int>, server_name: &String, alpn: &String, suites: &List<Int>, params: &QuicTransportParams, cookie: &List<Int>) -> List<Int>
fn quic_find_extension(message: &List<Int>, wanted: Int) -> QuicExtension
fn quic_build_encrypted_extensions(has_sni: Bool, alpn: &String, params: &QuicTransportParams) -> List<Int>
fn quic_clone_ee_result(result: &QuicEeResult) -> QuicEeResult
fn quic_parse_encrypted_extensions(message: &List<Int>, offered_alpn: &String) -> QuicEeResult
fn quic_new_stream(id: Int, send_window: Int, recv_window: Int) -> QuicStream
fn quic_stream_is_bidi(id: Int) -> Bool
fn quic_stream_initiator_is_client(id: Int) -> Bool
fn quic_new_crypto_buffer() -> QuicCryptoBuffer
fn quic_clone_crypto_buffer(buffer: &QuicCryptoBuffer) -> QuicCryptoBuffer
fn quic_clone_stream(stream: &QuicStream) -> QuicStream
fn quic_new_pn_space() -> QuicPnSpace
fn quic_client_config(ca_pem: &String, alpn: &String) -> QuicClientConfig
fn quic_server_config(cert_chain_pem: &String, private_key_pem: &String, alpn: &String) -> QuicServerConfig
fn quic_random_bytes(count: Int) -> List<Int>
fn quic_ecn_enable(conn: &mut QuicConn) -> Bool
fn quic_new_conn(fd: Int, is_server: Bool, local_params: &QuicTransportParams, max_datagram: Int, timeout_ms: Int) -> QuicConn
fn quic_conn_failed(conn: &QuicConn) -> Bool
fn quic_fail(conn: &mut QuicConn, problem: &String) -> Unit
fn quic_stream_send_limit(conn: &QuicConn, id: Int) -> Int
fn quic_stream_recv_limit(conn: &QuicConn, id: Int) -> Int
fn quic_find_stream(conn: &QuicConn, id: Int) -> Int
fn quic_send_raw(conn: &mut QuicConn, packet: &List<Int>) -> Bool
fn quic_level_packet_type(level: Int) -> Int
fn quic_send_packet(conn: &mut QuicConn, level: Int, frames: &List<QuicFrame>, respect_cwnd: Bool, record_crypto_offset: Int, record_crypto_len: Int, record_stream_id: Int, record_stream_offset: Int, record_stream_len: Int, record_stream_fin: Bool) -> Bool
fn quic_ack_frame(conn: &QuicConn, level: Int) -> QuicFrame
fn quic_flush_ack(conn: &mut QuicConn, level: Int) -> Bool
fn quic_flush_crypto(conn: &mut QuicConn, level: Int) -> Bool
fn quic_queue_crypto(conn: &mut QuicConn, level: Int, data: &List<Int>) -> Unit
fn quic_flush_stream(conn: &mut QuicConn, index: Int) -> Bool
fn quic_flush_pending(conn: &mut QuicConn) -> Bool
fn quic_flush_all(conn: &mut QuicConn) -> Unit
fn quic_declare_lost(conn: &mut QuicConn, level: Int, packet: &QuicSentPacket) -> Unit
fn quic_detect_loss(conn: &mut QuicConn, level: Int) -> Bool
fn quic_process_ack(conn: &mut QuicConn, level: Int, frame: &QuicFrame) -> String
fn quic_ensure_stream(conn: &mut QuicConn, id: Int) -> Int
fn quic_process_frame(conn: &mut QuicConn, level: Int, frame: &QuicFrame) -> String
fn quic_discard_space(conn: &mut QuicConn, level: Int) -> Unit
fn quic_apply_peer_params(conn: &mut QuicConn) -> Unit
fn quic_next_crypto_message(conn: &mut QuicConn, level: Int) -> List<Int>
fn quic_crypto_message_ready(conn: &QuicConn, level: Int) -> Bool
fn quic_derive_handshake_keys(conn: &mut QuicConn, shared: &List<Int>, suite: Int) -> Unit
fn quic_derive_application_keys(conn: &mut QuicConn, suite: Int) -> Unit
fn quic_client_tls_advance(conn: &mut QuicConn) -> Unit
fn quic_server_tls_advance(conn: &mut QuicConn) -> Unit
fn quic_tls_advance(conn: &mut QuicConn) -> Unit
fn quic_replay_buffered(conn: &mut QuicConn) -> Unit
fn quic_process_packet(conn: &mut QuicConn, packet: &List<Int>, level_hint: Int) -> Bool
fn quic_rotate_send_keys(conn: &mut QuicConn) -> Unit
fn quic_key_update(conn: &mut QuicConn) -> Bool
fn quic_send_close(conn: &mut QuicConn, code: Int, reason: &String) -> Unit
fn quic_process_datagram(conn: &mut QuicConn, datagram: &List<Int>) -> Unit
fn quic_handle_retry(conn: &mut QuicConn, packet: &List<Int>, header: &QuicPacketHeader) -> Unit
fn quic_effective_idle_timeout(conn: &QuicConn) -> Int
fn quic_pto_deadline(conn: &QuicConn) -> Int
fn quic_loss_deadline(conn: &QuicConn) -> Int
fn quic_pump(conn: &mut QuicConn, wait_ms: Int) -> Bool
fn quic_pump_until(conn: &mut QuicConn, deadline_ms: Int) -> Unit
fn quic_client_connect(host: &String, port: Int, server_name: &String, config: &QuicClientConfig) -> Result<QuicConn, String>
fn quic_make_retry_token(secret: &String, host: &String, port: Int, odcid: &List<Int>) -> List<Int>
fn quic_check_retry_token(secret: &String, host: &String, port: Int, token: &List<Int>) -> QuicTokenResult
fn quic_server_accept(port: Int, config: &QuicServerConfig) -> Result<QuicConn, String>
fn quic_alpn(conn: &QuicConn) -> String
fn quic_suite_name(conn: &QuicConn) -> String
fn quic_peer_identity(conn: &QuicConn) -> String
fn quic_conn_error(conn: &QuicConn) -> String
fn quic_is_established(conn: &QuicConn) -> Bool
fn quic_handshake_confirmed(conn: &QuicConn) -> Bool
fn quic_stats(conn: &QuicConn) -> QuicStats
fn quic_stream_open(conn: &mut QuicConn, bidi: Bool) -> Int
fn quic_stream_send(conn: &mut QuicConn, id: Int, data: &String, fin: Bool, timeout_ms: Int) -> Bool
fn quic_stream_recv(conn: &mut QuicConn, id: Int, timeout_ms: Int) -> QuicStreamRead
fn quic_accept_stream(conn: &mut QuicConn, timeout_ms: Int) -> Int
fn quic_stream_reset(conn: &mut QuicConn, id: Int, error_code: Int) -> Bool
fn quic_stream_stop_sending(conn: &mut QuicConn, id: Int, error_code: Int) -> Bool
fn quic_send_datagram(conn: &mut QuicConn, data: &String) -> Bool
fn quic_recv_datagram(conn: &mut QuicConn, timeout_ms: Int) -> String
fn quic_migrate(conn: &mut QuicConn, host: &String, port: Int) -> String
fn quic_path_validated(conn: &QuicConn) -> Bool
fn quic_close(conn: &mut QuicConn, error_code: Int, reason: &String) -> Unit
fn quic_wire_packet_type(version: Int, packet_type: Int) -> Int
fn quic_logical_packet_type(version: Int, wire_type: Int) -> Int
fn quic_version_supported(version: Int) -> Bool
fn quic_supported_versions() -> List<Int>
fn quic_choose_version(peer_versions: &List<Int>) -> Int
fn quic_version_choice_ok(chosen: Int, peer_versions: &List<Int>) -> Bool
fn quic_keys_from_secret_version(secret: &List<Int>, suite: Int, version: Int) -> QuicKeys
fn quic_next_secret_version(secret: &List<Int>, suite: Int, version: Int) -> List<Int>
fn quic_initial_keys_version(dcid: &List<Int>, version: Int) -> QuicInitialKeys
fn quic_retry_tag_version(original_dcid: &List<Int>, retry_without_tag: &List<Int>, version: Int) -> List<Int>
fn quic_build_retry_version(original_dcid: &List<Int>, dcid: &List<Int>, scid: &List<Int>, token: &List<Int>, version: Int) -> List<Int>
fn quic_verify_retry_version(original_dcid: &List<Int>, packet: &List<Int>, version: Int) -> Bool
fn quic_early_secret(psk: &List<Int>, suite: Int) -> List<Int>
fn quic_early_traffic_secret(psk: &List<Int>, suite: Int, client_hello_hash: &List<Int>) -> List<Int>
fn quic_zero_rtt_keys(psk: &List<Int>, suite: Int, client_hello_hash: &List<Int>, version: Int) -> QuicKeys
fn quic_early_data_decide(offer: &QuicEarlyDataOffer) -> QuicEarlyDataDecision
fn quic_replay_cache_new(capacity: Int) -> QuicReplayCache
fn quic_replay_fingerprint(ticket: &List<Int>, client_random: &List<Int>) -> String
fn quic_replay_cache_seen(cache: &QuicReplayCache, fingerprint: &String, now_ms: Int) -> Bool
fn quic_replay_cache_full(cache: &QuicReplayCache, now_ms: Int) -> Bool
fn quic_replay_cache_record(cache: &mut QuicReplayCache, fingerprint: &String, now_ms: Int, window_ms: Int) -> Bool
```
