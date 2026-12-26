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

Honest limits: no TLS listener (client TLS is in
std/mqtt5.yev), no clustering (bridging: closure batch 12), offline queue
unbounded, authentication is a single
configured method with a static challenge/expected
response (the AUTH packet flow is real; plugging in a
SCRAM verifier is application code).

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, the example below imports:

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
    var client = mqtt_broker_new_client(1, 0 - 1);
    println("config_copied=" + to_string(mqtt_broker_clone_config(&config).maximum_packet_size == config.maximum_packet_size));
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

- `struct MqttBrokerConfig`
- `struct MqttBrokerSubscription`
- `struct MqttBrokerQueued`
- `struct MqttBrokerRetained`
- `struct MqttBrokerInflight`
- `struct MqttBrokerClient`
- `struct MqttBrokerSharedCounter`
- `struct MqttBrokerState`
- `struct MqttBrokerEvent`
- `struct MqttBrokerCandidate`
- `struct MqttBrokerPersistCursor`

## Functions

42 top-level functions. Methods on the types above are documented by their declarations in `std/mqtt_broker.yev` and by `yevc doc std/mqtt_broker.yev`.

```text
fn mqtt_broker_config() -> MqttBrokerConfig
fn mqtt_broker_clone_config( config: &MqttBrokerConfig) -> MqttBrokerConfig
fn mqtt_broker_new_client(gen: Int, fd: Int) -> MqttBrokerClient
fn mqtt_broker_clone_queued( message: &MqttBrokerQueued) -> MqttBrokerQueued
fn mqtt_broker_clone_subscription( sub: &MqttBrokerSubscription) -> MqttBrokerSubscription
fn mqtt_broker_clone_retained( retained: &MqttBrokerRetained) -> MqttBrokerRetained
fn mqtt_broker_client_index(state: &MqttBrokerState, gen: Int) -> Int
fn mqtt_broker_send(state: &mut MqttBrokerState, idx: Int, bytes: &String) -> Bool
fn mqtt_broker_allocate_id(state: &mut MqttBrokerState, idx: Int) -> Int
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
fn mqtt_broker_core(events: Channel<MqttBrokerEvent>, config: MqttBrokerConfig) -> Int
fn mqtt_broker_serve(port: Int, config: &MqttBrokerConfig) -> Int
fn mqtt_broker_clone_strings( values: &List<String>) -> List<String>
fn mqtt_broker_split_rule(rule: &String) -> List<String>
fn mqtt_broker_acl_allows(rules: &List<String>, username: &String, topic: &String, is_publish: Bool) -> Bool
fn mqtt_broker_publish_sys(state: &mut MqttBrokerState) -> Unit
fn mqtt_broker_persist_field(value: &String) -> String
fn mqtt_broker_persist_encode( state: &MqttBrokerState) -> String
fn mqtt_broker_save_persistence( state: &mut MqttBrokerState) -> Unit
fn mqtt_broker_persist_u32( cursor: &mut MqttBrokerPersistCursor) -> Int
fn mqtt_broker_persist_string( cursor: &mut MqttBrokerPersistCursor) -> String
fn mqtt_broker_persist_byte( cursor: &mut MqttBrokerPersistCursor) -> Int
fn mqtt_broker_load_persistence( state: &mut MqttBrokerState) -> Unit
```

## Closure batch 12: bridging

`MqttBridgeConfig` + `MqttBridgeRule` (direction
in/out/both, wildcard filter on the remainder after the
source prefix, local/remote prefixes, QoS cap, retain
mode) with a pure decision layer
(`mqtt_bridge_validate`, `mqtt_bridge_decide`,
`mqtt_bridge_decide_all`, loop/hop prevention via the
`yev-bridge` user property) and an execution layer
(`mqtt_bridge_run_n`, `mqtt_bridge_serve`) that connects
to both brokers, forwards with properties preserved,
queues QoS 1/2 boundedly while a side is down,
reconnects with backoff and resubscribes, and publishes
retained `$SYS/bridge/<id>/state` notifications.
Clustering remains a named remainder.
