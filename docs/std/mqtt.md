# `std/mqtt.yev`

YEV MQTT engine (written in YEV): MQTT 3.1.1 (OASIS) client
over the TCP syscalls -- real wire format, not a stub.

Codec layer: remaining-length varint, UTF-8 string fields,
CONNECT (clean session, keep-alive, username/password, last
will), CONNACK, PUBLISH at QoS 0/1/2 with DUP/RETAIN,
PUBACK/PUBREC/PUBREL/PUBCOMP, SUBSCRIBE/SUBACK,
UNSUBSCRIBE/UNSUBACK, PINGREQ/PINGRESP, DISCONNECT, topic
filter validation and matching ("+"/"#").

Connection layer: mqtt_connect runs the CONNECT/CONNACK
handshake; mqtt_publish completes the QoS 1 (PUBACK) and QoS 2
(PUBREC -> PUBREL -> PUBCOMP) flows; mqtt_subscribe waits for
SUBACK; mqtt_recv_message answers inbound QoS 1 with PUBACK
and QoS 2 with PUBREC/PUBCOMP. Publishes that arrive while
waiting for an acknowledgement are queued in the connection's
inbox and delivered by the next mqtt_recv_message, never
dropped.

MQTT 5.0 lives in std/mqtt5.yev (client) and
std/mqtt_broker.yev (broker), built on this codec; this file
keeps the 3.1.1 API and behaviour unchanged. Honest limits
here: no TLS (mqtts:// needs a TLS stack this runtime does
not have), and
no background keep-alive thread -- the caller must call
mqtt_ping within the negotiated keep-alive interval, exactly
as with any single-threaded client. tcp_connect only reaches
"localhost" or a dotted IPv4 literal (see std/dns.yev).

## Status

**(3) not yet complete in the documents' full sense** — component `mqtt`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/mqtt.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/mqtt.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/mqtt.yev (see docs/std/mqtt.md).
// Build and run: yevc run examples/std/mqtt.yev
// Expected stdout:
// topic_ok=true
// filter_ok=true
// wildcard_publish=false
import "../../std/mqtt.yev";

fn main() -> Int {
    println("topic_ok=" + to_string(mqtt_validate_publish_topic(&"sensors/temperature")));
    println("filter_ok=" + to_string(mqtt_validate_topic_filter(&"sensors/+")));
    println("wildcard_publish=" + to_string(mqtt_validate_publish_topic(&"sensors/+")));
    return 0;
}
```

Output:

```output
topic_ok=true
filter_ok=true
wildcard_publish=false
```

## Types

- `struct MqttPacket`
- `struct MqttConnectOptions`
- `struct MqttConnack`
- `struct MqttMessage`
- `struct MqttParsedPublish`
- `struct MqttSuback`
- `struct MqttConn`
- `struct MqttConnectResult`
- `struct MqttRecvResult`

## Constants

`MQTT_CONNECT`, `MQTT_CONNACK`, `MQTT_PUBLISH`, `MQTT_PUBACK`, `MQTT_PUBREC`, `MQTT_PUBREL`, `MQTT_PUBCOMP`, `MQTT_SUBSCRIBE`, `MQTT_SUBACK`, `MQTT_UNSUBSCRIBE`, `MQTT_UNSUBACK`, `MQTT_PINGREQ`, `MQTT_PINGRESP`, `MQTT_DISCONNECT`, `MQTT_AUTH`, `MQTT_MAX_REMAINING`, `MQTT_MAX_PACKET`

## Functions

49 top-level functions. Methods on the types above are documented by their declarations in `std/mqtt.yev` and by `yevc doc std/mqtt.yev`.

```text
fn mqtt_join_pieces(parts: &List<String>) -> String
fn mqtt_u16be(value: Int) -> String
fn mqtt_read_u16(data: &String, offset: Int) -> Int
fn mqtt_encode_remaining_length(value: Int) -> String
fn mqtt_decode_remaining_length(data: &String, offset: Int) -> (Int, Int)
fn mqtt_utf8_valid(s: &String) -> Bool
fn mqtt_encode_utf8_field(s: &String) -> String
fn mqtt_read_utf8_field(data: &String, offset: Int) -> (String, Int)
fn mqtt_validate_publish_topic(topic: &String) -> Bool
fn mqtt_validate_topic_filter(filter: &String) -> Bool
fn mqtt_split_levels(topic: &String) -> List<String>
fn mqtt_topic_matches(filter: &String, topic: &String) -> Bool
fn mqtt_packet_incomplete() -> MqttPacket
fn mqtt_packet_error(message: &String) -> MqttPacket
fn mqtt_packet_type_name(packet_type: Int) -> String
fn mqtt_flags_valid(packet_type: Int, flags: Int) -> Bool
fn mqtt_build_packet(packet_type: Int, flags: Int, body: &String) -> String
fn mqtt_decode_packet(data: &String) -> MqttPacket
fn mqtt_connect_options(client_id: &String) -> MqttConnectOptions
fn mqtt_connect_packet(options: &MqttConnectOptions) -> String
fn mqtt_connack_return_name(return_code: Int) -> String
fn mqtt_parse_connack(packet: &MqttPacket) -> MqttConnack
fn mqtt_clone_message(message: &MqttMessage) -> MqttMessage
fn mqtt_empty_message() -> MqttMessage
fn mqtt_publish_packet(topic: &String, payload: &String, qos: Int, retain: Bool, dup: Bool, packet_id: Int) -> String
fn mqtt_parse_publish(packet: &MqttPacket) -> MqttParsedPublish
fn mqtt_ack_packet(packet_type: Int, packet_id: Int) -> String
fn mqtt_parse_packet_id(packet: &MqttPacket) -> Int
fn mqtt_subscribe_packet(packet_id: Int, filters: &List<String>, qoses: &List<Int>) -> String
fn mqtt_unsubscribe_packet(packet_id: Int, filters: &List<String>) -> String
fn mqtt_parse_suback(packet: &MqttPacket) -> MqttSuback
fn mqtt_pingreq_packet() -> String
fn mqtt_pingresp_packet() -> String
fn mqtt_disconnect_packet() -> String
fn mqtt_dead_conn() -> MqttConn
fn mqtt_conn_allocate_id(conn: &mut MqttConn) -> Int
fn mqtt_conn_send_raw(conn: &mut MqttConn, bytes: &String) -> Bool
fn mqtt_conn_recv_packet(conn: &mut MqttConn) -> MqttPacket
fn mqtt_conn_queue_publish(conn: &mut MqttConn, packet: &MqttPacket) -> Bool
fn mqtt_conn_wait_ack(conn: &mut MqttConn, want_type: Int, want_id: Int) -> Bool
fn mqtt_connect(host: &String, port: Int, options: &MqttConnectOptions) -> MqttConnectResult
fn mqtt_publish(conn: &mut MqttConn, topic: &String, payload: &String, qos: Int, retain: Bool) -> Bool
fn mqtt_subscribe_many(conn: &mut MqttConn, filters: &List<String>, qoses: &List<Int>) -> List<Int>
fn mqtt_subscribe(conn: &mut MqttConn, filter: &String, qos: Int) -> Int
fn mqtt_unsubscribe(conn: &mut MqttConn, filter: &String) -> Bool
fn mqtt_recv_message(conn: &mut MqttConn) -> MqttRecvResult
fn mqtt_ping(conn: &mut MqttConn) -> Bool
fn mqtt_disconnect(conn: &mut MqttConn) -> Unit
fn mqtt_conn_close(conn: &mut MqttConn) -> Unit
```
