# `std/mqtt_broker.yev`

YEV MQTT broker (written in YEV): MQTT 5.0 and 3.1.1 on
the same port, built on std/mqtt5.yev + std/mqtt.yev.

Completion criteria (declared before implementation, from
OASIS MQTT 5.0 and competitor-broker parity -- Mosquitto,
HiveMQ, EMQX):
* Both protocol versions, per-connection; v5 properties
and reason codes, v3.1.1 plain forms for v3 clients.
* Sessions: clean start, session expiry (with server
cap), session present, persistent subscriptions,
offline QoS 1/2 queueing with message expiry, inflight
requeue on disconnect, client-id takeover (DISCONNECT
0x8E to the old connection), assigned client identifier.
* Will: will properties, will delay interval interacting
with session expiry, DISCONNECT 0x04, no will on clean
DISCONNECT, will on ungraceful close / keep-alive
timeout (1.5x enforced) / protocol error.
* Retained messages with message expiry, retain
handling 0/1/2, Retain As Published, retain-available
negotiation (DISCONNECT 0x9A), empty-payload clearing.
* Subscriptions: wildcards, No Local, subscription
identifiers on deliveries, shared subscriptions with
round-robin group delivery, overlapping subscriptions
merged to one copy carrying all identifiers,
wildcard/shared/subscription-id availability
negotiation with SUBACK reason codes 0xA2/0x9E/0xA1.
* Flow control and limits: receive maximum advertised
and respected for deliveries, maximum packet size
advertised and enforced (DISCONNECT 0x95), topic alias
maximum advertised, aliases accepted and assigned in
both directions (DISCONNECT 0x94 on abuse), maximum
QoS negotiation (DISCONNECT 0x9F), server keep alive
override, request/response information.
* Authentication: user name/password, enhanced
authentication (AUTH challenge during CONNECT,
re-authentication after), bad-method / not-authorized
reason codes.
* QoS 0/1/2 both directions, QoS 2 duplicate suppression,
PUBACK/PUBREC 0x10 when no subscriber matches, payload
format validation (0x99), reason strings/user
properties forwarded on publishes.

Architecture: one core thread owns all broker state;
a reader thread per connection forwards socket bytes over
a channel, so no locks and no shared mutable state. The
core ticks every 50 ms for keep-alive, will delay, session
and message expiry.

TLS listener (closure batch 10): plain and TLS
listeners share one broker core/state (retained
messages, sessions, ACLs, persistence, $SYS), as in
Mosquitto dual listeners. ALPN defaults to "mqtt"
unless the caller's TlsServerConfig names another.
Each TLS connection is owned by an actor thread (the
only thread touching its TlsClient); the core sends
plaintext through a bounded per-client outbound channel
(1024 packets; overflow disconnects that client rather
than stalling the core). Optional mTLS is the passed
config's client_ca_pem / require_client_cert.

Clustering (closure batch 28): nodes link as MQTT
clients of each other (cluster_node_id/cluster_peers);
local publishes and retained messages replicate to
every peer, sessions (subscriptions + offline queue)
sync to peers so a client can resume on another
node, and a connect on one node takes over the same
client id on the others. Origin-only forwarding (a
node forwards only messages that originated on it)
prevents loops in a full mesh; there is no relay
through a third node when a direct link is down,
shared-subscription groups are per-node, and No
Local does not see through a cluster hop.

Honest limits: static enhanced-authentication
methods carry a fixed challenge/expected response,
and SCRAM-SHA-256 verifier records are built in
(closure batch 15, no channel binding, no SASLprep),
the TLS 1.2 session cache is
per-connection (resumption tickets still work with a
ticket_key), and a partial TLS record blocks that
connection's actor (outbound drain waits for the
record to complete).

## Status

**(3) not yet complete in the documents' full sense** — component `mqtt_broker`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/mqtt_broker.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/mqtt_broker.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/mqtt_broker.yev (see docs/std/mqtt_broker.md).
// Build and run: yevc run examples/std/mqtt_broker.yev
// Expected stdout:
// config_copied=true
// client_gen=1
import "../../std/mqtt_broker.yev";

fn main() -> Int {
    var config = mqtt_broker_config();
    let tls_out: Channel<MqttBrokerOutbound> = channel(1);
    var client = mqtt_broker_new_client(1, 0 - 1, false, tls_out);
    println("config_copied="
       
           
               
                   
                       
                           
                               
                                   
                                        + to_string(mqtt_broker_clone_config(&config).maximum_packet_size == config.maximum_packet_size));
    println("client_gen=" + to_string(client.gen));
    return 0;
}
```

Output:

```output
config_copied=true
client_gen=1
```

## Types

- `struct MqttBrokerAuthMethod`
- `struct MqttBrokerConfig`
- `struct MqttSaslprepResult`
- `struct MqttScramVerifier`
- `struct MqttScramAttrs`
- `struct MqttScramServer`
- `struct MqttScramResult`
- `struct MqttScramClientResult`
- `struct MqttBrokerSubscription`
- `struct MqttBrokerQueued`
- `struct MqttBrokerRetained`
- `struct MqttBrokerInflight`
- `struct MqttBrokerOutbound`
- `struct MqttBrokerClient`
- `struct MqttBrokerSharedCounter`
- `struct MqttBrokerState`
- `struct MqttBrokerEvent`
- `struct MqttBrokerCandidate`
- `struct MqttClusterCursor`
- `struct MqttBrokerPersistCursor`
- `struct MqttBridgeRule`
- `struct MqttBridgeConfig`
- `struct MqttBridgeDecision`
- `struct MqttBridgeQueued`
- `struct MqttBridgeStats`
- `struct MqttBridgeConn`

## Constants

`MQTT_SCRAM_METHOD`, `MQTT_SCRAM_PLUS_METHOD`, `MQTT_BRIDGE_IN`, `MQTT_BRIDGE_OUT`, `MQTT_BRIDGE_BOTH`, `MQTT_BRIDGE_RETAIN_PRESERVE`, `MQTT_BRIDGE_RETAIN_CLEAR`, `MQTT_BRIDGE_RETAIN_SET`, `MQTT_BRIDGE_DROP`, `MQTT_BRIDGE_FORWARD`

## Functions

132 top-level functions. Methods on the types above are documented by their declarations in `std/mqtt_broker.yev` and by `yevc doc std/mqtt_broker.yev`.

```text
fn mqtt_slice_boundary(data: &String, at: Int) -> Bool
fn mqtt_byte_slice(data: &String, start: Int, end: Int) -> String
fn mqttb_join_pieces(parts: List<String>) -> String
fn mqtt_broker_auth_method(method: &String, challenge: &String, expected_data: &String) -> MqttBrokerAuthMethod
fn mqtt_broker_clone_auth_methods( methods: &List<MqttBrokerAuthMethod>) -> List<MqttBrokerAuthMethod>
fn mqtt_broker_config() -> MqttBrokerConfig
fn mqtt_broker_clone_config( config: &MqttBrokerConfig) -> MqttBrokerConfig
fn mqtt_broker_effective_auth_methods( config: &MqttBrokerConfig) -> List<MqttBrokerAuthMethod>
fn mqtt_broker_auth_method_index( config: &MqttBrokerConfig, method: &String) -> Int
fn mqtt_saslprep_in_ranges(cp: Int, ranges: &String) -> Bool
fn mqtt_saslprep_parse_int(text: &String) -> Int
fn mqtt_saslprep_error(message: &String) -> MqttSaslprepResult
fn mqtt_saslprep(input: &String) -> MqttSaslprepResult
fn mqtt_scram_clone_verifier( v: &MqttScramVerifier) -> MqttScramVerifier
fn mqtt_scram_clone_verifiers( verifiers: &List<MqttScramVerifier>) -> List<MqttScramVerifier>
fn mqtt_scram_bytes_to_string( bytes: &List<Int>) -> String
fn mqtt_scram_b64(bytes: &List<Int>) -> String
fn mqtt_scram_unb64(text: &String) -> List<Int>
fn mqtt_scram_verifier(username: &String, password: &String, salt: &String, iterations: Int) -> MqttScramVerifier
fn mqtt_scram_escape_username(name: &String) -> String
fn mqtt_scram_unescape_username( name: &String) -> String
fn mqtt_scram_nonce_ok(nonce: &String) -> Bool
fn mqtt_scram_parse_attrs(text: &String) -> MqttScramAttrs
fn mqtt_scram_attr(attrs: &MqttScramAttrs, key: &String) -> String
fn mqtt_scram_ct_equal(a: &List<Int>, b: &List<Int>) -> Bool
fn mqtt_scram_server_error( message: &String) -> MqttScramServer
fn mqtt_scram_empty_server() -> MqttScramServer
fn mqtt_scram_channel_binding_b64( channel_binding_data: &String) -> String
fn mqtt_scram_is_method(method: &String) -> Bool
fn mqtt_scram_client_first_username( client_first: &String) -> String
fn mqtt_scram_server_first( verifier: &MqttScramVerifier, client_first: &String, server_nonce: &String) -> MqttScramServer
fn mqtt_scram_server_first_cb( verifier: &MqttScramVerifier, client_first: &String, server_nonce: &String, channel_binding_data: &String) -> MqttScramServer
fn mqtt_scram_server_final( server: &MqttScramServer, client_final: &String) -> MqttScramResult
fn mqtt_scram_client_first_bare( username: &String, client_nonce: &String) -> String
fn mqtt_scram_client_first(username: &String, client_nonce: &String) -> String
fn mqtt_scram_client_first_plus(username: &String, client_nonce: &String) -> String
fn mqtt_scram_client_final( password: &String, client_first_bare: &String, server_first: &String) -> MqttScramClientResult
fn mqtt_scram_client_final_cb( password: &String, client_first_bare: &String, server_first: &String, channel_binding_data: &String) -> MqttScramClientResult
fn mqtt_scram_client_verify( expected_server_final: &String, server_final: &String) -> Bool
fn mqtt_scram_fake_verifier( username: &String) -> MqttScramVerifier
fn mqtt_broker_scram_verifier_for( config: &MqttBrokerConfig, username: &String) -> MqttScramVerifier
fn mqtt_scram_server_nonce() -> String
fn mqtt_broker_new_client(gen: Int, fd: Int, is_tls: Bool, tls_out: Channel< MqttBrokerOutbound>) -> MqttBrokerClient
fn mqtt_broker_clone_queued( message: &MqttBrokerQueued) -> MqttBrokerQueued
fn mqtt_broker_clone_subscription( sub: &MqttBrokerSubscription) -> MqttBrokerSubscription
fn mqtt_broker_clone_retained( retained: &MqttBrokerRetained) -> MqttBrokerRetained
fn mqtt_broker_client_index(state: &MqttBrokerState, gen: Int) -> Int
fn mqtt_broker_send(state: &mut MqttBrokerState, idx: Int, bytes: &String) -> Bool
fn mqtt_broker_allocate_id(state: &mut MqttBrokerState, idx: Int) -> Int
fn mqtt_broker_offline_push(state: &mut MqttBrokerState, idx: Int, message: &MqttBrokerQueued) -> Unit
fn mqtt_broker_deliver_to(state: &mut MqttBrokerState, idx: Int, message: &MqttBrokerQueued) -> Unit
fn mqtt_broker_flush_pending(state: &mut MqttBrokerState, idx: Int) -> Unit
fn mqtt_broker_deliver(state: &mut MqttBrokerState, message: &MqttBrokerQueued) -> Int
fn mqtt_broker_publish_will(state: &mut MqttBrokerState, topic: &String, payload: &String, qos: Int, retain: Bool, will_props: &Mqtt5Properties, from_client_id: &String) -> Unit
fn mqtt_broker_store_retained(state: &mut MqttBrokerState, message: &MqttBrokerQueued) -> Unit
fn mqtt_broker_teardown(state: &mut MqttBrokerState, idx: Int, will_mode: Int) -> Unit
fn mqtt_broker_disconnect_client(state: &mut MqttBrokerState, idx: Int, reason: Int, will_mode: Int) -> Unit
fn mqtt_broker_session_index(state: &MqttBrokerState, client_id: &String, exclude_gen: Int) -> Int
fn mqtt_broker_establish(state: &mut MqttBrokerState, gen: Int) -> Unit
fn mqtt_broker_refuse_connect(state: &mut MqttBrokerState, idx: Int, version: Int, reason: Int) -> Unit
fn mqtt_broker_handle_connect(state: &mut MqttBrokerState, idx: Int, packet: &MqttPacket) -> Unit
fn mqtt_broker_handle_publish(state: &mut MqttBrokerState, start_idx: Int, packet: &MqttPacket) -> Unit
fn mqtt_broker_handle_subscribe(state: &mut MqttBrokerState, start_idx: Int, packet: &MqttPacket) -> Unit
fn mqtt_broker_handle_unsubscribe(state: &mut MqttBrokerState, idx: Int, packet: &MqttPacket) -> Unit
fn mqtt_broker_handle_ack(state: &mut MqttBrokerState, idx: Int, packet: &MqttPacket) -> Unit
fn mqtt_broker_handle_auth(state: &mut MqttBrokerState, idx: Int, packet: &MqttPacket) -> Unit
fn mqtt_broker_handle_packet(state: &mut MqttBrokerState, idx: Int, packet: &MqttPacket) -> Unit
fn mqtt_broker_process_broken(state: &mut MqttBrokerState) -> Unit
fn mqtt_broker_tick(state: &mut MqttBrokerState) -> Unit
fn mqtt_broker_handle_event(state: &mut MqttBrokerState, event: &MqttBrokerEvent) -> Unit
fn mqtt_broker_cluster_enabled( state: &MqttBrokerState) -> Bool
fn mqtt_broker_has_prefix(text: &String, prefix: &String) -> Bool
fn mqtt_broker_is_cluster_client( client_id: &String) -> Bool
fn mqtt_broker_cluster_forward( state: &mut MqttBrokerState, message: &MqttBrokerQueued) -> Unit
fn mqtt_broker_cluster_control( state: &mut MqttBrokerState, topic: &String, payload: &String) -> Unit
fn mqtt_cluster_enc_str(out: &String, value: &String) -> String
fn mqtt_cluster_enc_int(out: &String, value: Int) -> String
fn mqtt_cluster_dec_str( cursor: &mut MqttClusterCursor) -> String
fn mqtt_cluster_dec_int( cursor: &mut MqttClusterCursor) -> Int
fn mqtt_broker_cluster_sync_session( state: &mut MqttBrokerState, idx: Int) -> Unit
fn mqtt_broker_cluster_apply_session( state: &mut MqttBrokerState, payload: &String, origin: &String) -> Unit
fn mqtt_broker_cluster_handle_control( state: &mut MqttBrokerState, topic: &String, payload: &String, origin: &String) -> Unit
fn mqtt_broker_cluster_handle_inbound( state: &mut MqttBrokerState, message_in: &MqttBrokerQueued) -> Unit
fn mqtt_broker_cluster_link( node_id: String, peer: String, username: String, password: String, inbound: Channel<MqttBrokerQueued>, outbound: Channel<MqttBrokerQueued>) -> Int
fn mqtt_broker_core(events: Channel<MqttBrokerEvent>, config: MqttBrokerConfig, cluster_in: Channel<MqttBrokerQueued>, cluster_out: List< Channel<MqttBrokerQueued>>) -> Int
fn mqtt_broker_tls_actor(gen: Int, fd: Int, events: Channel<MqttBrokerEvent>, outbound: Channel< MqttBrokerOutbound>, tls_config: TlsServerConfig) -> Int
fn mqtt_broker_binding_from_cert_pem(pem: &String) -> String
fn mqtt_broker_serve_listeners(plain_port: Int, tls_port: Int, config: &MqttBrokerConfig, tls_config: &TlsServerConfig, has_tls: Bool) -> Int
fn mqtt_broker_serve(port: Int, config: &MqttBrokerConfig) -> Int
fn mqtt_broker_serve_tls(port: Int, config: &MqttBrokerConfig, tls_config: &TlsServerConfig) -> Int
fn mqtt_broker_serve_dual(plain_port: Int, tls_port: Int, config: &MqttBrokerConfig, tls_config: &TlsServerConfig) -> Int
fn mqtt_broker_clone_strings( values: &List<String>) -> List<String>
fn mqtt_broker_split_rule(rule: &String) -> List<String>
fn mqtt_broker_acl_allows(rules: &List<String>, username: &String, topic: &String, is_publish: Bool) -> Bool
fn mqtt_broker_publish_sys(state: &mut MqttBrokerState) -> Unit
fn mqtt_broker_persist_field(value: &String) -> String
fn mqtt_broker_persist_properties( props: &Mqtt5Properties) -> String
fn mqtt_broker_persist_decode_properties( field: &String) -> Mqtt5Properties
fn mqtt_broker_persist_encode( state: &MqttBrokerState) -> String
fn mqtt_broker_save_persistence( state: &mut MqttBrokerState) -> Unit
fn mqtt_broker_persist_u32( cursor: &mut MqttBrokerPersistCursor) -> Int
fn mqtt_broker_persist_string( cursor: &mut MqttBrokerPersistCursor) -> String
fn mqtt_broker_persist_byte( cursor: &mut MqttBrokerPersistCursor) -> Int
fn mqtt_broker_load_persistence( state: &mut MqttBrokerState) -> Unit
fn mqtt_bridge_rule(direction: Int, filter: &String, local_prefix: &String, remote_prefix: &String) -> MqttBridgeRule
fn mqtt_bridge_clone_rule(rule: &MqttBridgeRule) -> MqttBridgeRule
fn mqtt_bridge_config(id: &String, local_host: &String, local_port: Int, remote_host: &String, remote_port: Int) -> MqttBridgeConfig
fn mqtt_bridge_clone_config(config: &MqttBridgeConfig) -> MqttBridgeConfig
fn mqtt_bridge_side_username(config: &MqttBridgeConfig, direction: Int) -> String
fn mqtt_bridge_side_password(config: &MqttBridgeConfig, direction: Int) -> String
fn mqtt_bridge_side_is_tls(config: &MqttBridgeConfig, direction: Int) -> Bool
fn mqtt_bridge_side_auth_method( config: &MqttBridgeConfig, direction: Int) -> String
fn mqtt_bridge_side_auth_data( config: &MqttBridgeConfig, direction: Int) -> String
fn mqtt_bridge_side_auth_response( config: &MqttBridgeConfig, direction: Int) -> String
fn mqtt_bridge_side_channel_binding( config: &MqttBridgeConfig, direction: Int) -> String
fn mqtt_bridge_normalize_prefix(prefix: &String) -> String
fn mqtt_bridge_validate(config: &MqttBridgeConfig) -> String
fn mqtt_bridge_remainder(prefix: &String, topic: &String) -> String
fn mqtt_bridge_join(prefix: &String, remainder: &String) -> String
fn mqtt_bridge_subscription_filter(rule: &MqttBridgeRule, direction: Int) -> String
fn mqtt_bridge_path_contains(path: &String, id: &String) -> Bool
fn mqtt_bridge_path_hops(path: &String) -> Int
fn mqtt_bridge_drop(reason: &String) -> MqttBridgeDecision
fn mqtt_bridge_copy_decisions( decisions: &List<MqttBridgeDecision>) -> List<MqttBridgeDecision>
fn mqtt_bridge_decide_all(config: &MqttBridgeConfig, direction: Int, topic: &String, qos: Int, retain: Bool, origin_path: &String) -> List<MqttBridgeDecision>
fn mqtt_bridge_decide(config: &MqttBridgeConfig, direction: Int, topic: &String, qos: Int, retain: Bool, origin_path: &String) -> MqttBridgeDecision
fn mqtt_bridge_notify_topic(config: &MqttBridgeConfig) -> String
fn mqtt_bridge_connect_once(config: &MqttBridgeConfig, direction: Int, host: &String, port: Int, options_in: &Mqtt5ConnectOptions) -> Mqtt5ConnectResult
fn mqtt_bridge_connect_side(config: &MqttBridgeConfig, direction: Int) -> MqttBridgeConn
fn mqtt_bridge_forward_properties( message: &Mqtt5Message, origin_path: &String) -> Mqtt5Properties
fn mqtt_bridge_run_n(config_in: &MqttBridgeConfig, max_forwarded: Int, timeout_ms: Int) -> MqttBridgeStats
fn mqtt_bridge_serve(config: &MqttBridgeConfig) -> Int
```
