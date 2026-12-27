# `std/mqtt5.yev`

YEV MQTT 5.0 engine (written in YEV): client + wire codec,
built on the MQTT 3.1.1 codec in std/mqtt.yev. The broker
is std/mqtt_broker.yev. Real wire format over TCP syscalls.

Completion criteria (declared before implementation, from
OASIS MQTT 5.0 and competitor-client parity -- paho-mqtt,
MQTT.js, HiveMQ MQTT Client):
* CONNECT/CONNACK properties: session expiry, receive
maximum, maximum packet size, topic alias maximum,
request problem/response information, assigned client
identifier, server keep alive, maximum QoS, retain /
wildcard / subscription-identifier / shared-subscription
availability, response information, server reference,
authentication method/data, user properties.
* Properties with context validation on every packet that
carries them (CONNECT, CONNACK, PUBLISH, will,
SUBSCRIBE, SUBACK, UNSUBSCRIBE, UNSUBACK, PUBACK,
PUBREC, PUBREL, PUBCOMP, DISCONNECT, AUTH), including
duplicate-identifier rejection (user property and, in
deliveries, subscription identifier may repeat).
* Reason codes on CONNACK, PUBACK/PUBREC/PUBREL/PUBCOMP,
SUBACK, UNSUBACK, DISCONNECT and AUTH, validated per
packet, with reason strings and user properties.
* PUBLISH properties: payload format indicator, message
expiry interval, content type, response topic,
correlation data, topic alias (both directions, with
the negotiated maxima enforced), user properties;
subscription identifiers on deliveries.
* Subscription options: QoS, No Local, Retain As
Published, Retain Handling; shared subscription syntax
$share/<group>/<filter>; subscription identifiers.
* Request/response (response topic + correlation data,
Request Response Information -> Response Information).
* Enhanced authentication: AUTH packet, challenge /
continue (0x18) during CONNECT, re-authentication
(0x19) after CONNECT, callback-driven responses.
* Session expiry, clean start, will delay interval,
message expiry, receive-maximum flow-control window
(synchronous and async publish), maximum packet size
enforcement both directions, server DISCONNECT handling.
* QoS 0/1/2 flows exactly as 3.1.1, with v5 acks.

Honest limits: no background keep-alive thread (call
mqtt5_ping within the negotiated interval, as with any
single-threaded client); tcp_connect reaches "localhost"
or a dotted IPv4 literal only (see std/dns.yev). TLS
(mqtts://), automatic reconnect and a disk-persisted
offline queue are in the closure-stage-4 section at the
end of this unit.

## Status

**(3) not yet complete in the documents' full sense** — component `mqtt5`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/mqtt5.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/mqtt5.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/mqtt5.yev (see docs/std/mqtt5.md).
// Build and run: yevc run examples/std/mqtt5.yev
// Expected stdout:
// reason=success
// empty=true
// u32=70000
import "../../std/mqtt5.yev";

fn main() -> Int {
    println("reason=" + mqtt5_reason_name(0));
    var props = mqtt5_properties();
    println("empty=" + to_string(mqtt5_properties_is_empty(&props)));
    println("u32=" + to_string(mqtt5_read_u32(&mqtt5_u32be(70000), 0)));
    return 0;
}
```

Output:

```output
reason=success
empty=true
u32=70000
```

## Types

- `struct Mqtt5UserProperty`
- `struct Mqtt5Properties`
- `struct Mqtt5DecodedProperties`
- `struct Mqtt5SharedFilter`
- `struct Mqtt5ConnectOptions`
- `struct Mqtt5ParsedConnect`
- `struct Mqtt5Connack`
- `struct Mqtt5PublishOptions`
- `struct Mqtt5Message`
- `struct Mqtt5ParsedPublish`
- `struct Mqtt5Ack`
- `struct Mqtt5Subscription`
- `struct Mqtt5ParsedSubscribe`
- `struct Mqtt5Suback`
- `struct Mqtt5ParsedUnsubscribe`
- `struct Mqtt5Unsuback`
- `struct Mqtt5Disconnect`
- `struct Mqtt5Auth`
- `struct Mqtt5Alias`
- `struct Mqtt5Inflight`
- `struct Mqtt5CompletedAck`
- `struct Mqtt5Conn`
- `struct Mqtt5ConnectResult`
- `struct Mqtt5RecvResult`
- `struct Mqtt5QueuedPublish`
- `struct Mqtt5Outbox`
- `struct Mqtt5Session`
- `struct Mqtt5SessionPublish`
- `struct Mqtt5TlsConn`
- `struct Mqtt5TlsResult`

## Constants

`MQTT5_PROP_PAYLOAD_FORMAT`, `MQTT5_PROP_MESSAGE_EXPIRY`, `MQTT5_PROP_CONTENT_TYPE`, `MQTT5_PROP_RESPONSE_TOPIC`, `MQTT5_PROP_CORRELATION_DATA`, `MQTT5_PROP_SUBSCRIPTION_ID`, `MQTT5_PROP_SESSION_EXPIRY`, `MQTT5_PROP_ASSIGNED_CLIENT_ID`, `MQTT5_PROP_SERVER_KEEP_ALIVE`, `MQTT5_PROP_AUTH_METHOD`, `MQTT5_PROP_AUTH_DATA`, `MQTT5_PROP_REQUEST_PROBLEM_INFO`, `MQTT5_PROP_WILL_DELAY`, `MQTT5_PROP_REQUEST_RESPONSE_INFO`, `MQTT5_PROP_RESPONSE_INFORMATION`, `MQTT5_PROP_SERVER_REFERENCE`, `MQTT5_PROP_REASON_STRING`, `MQTT5_PROP_RECEIVE_MAXIMUM`, `MQTT5_PROP_TOPIC_ALIAS_MAXIMUM`, `MQTT5_PROP_TOPIC_ALIAS`, `MQTT5_PROP_MAXIMUM_QOS`, `MQTT5_PROP_RETAIN_AVAILABLE`, `MQTT5_PROP_USER_PROPERTY`, `MQTT5_PROP_MAXIMUM_PACKET_SIZE`, `MQTT5_PROP_WILDCARD_AVAILABLE`, `MQTT5_PROP_SUBSCRIPTION_ID_AVAILABLE`, `MQTT5_PROP_SHARED_AVAILABLE`, `MQTT5_CTX_CONNECT`, `MQTT5_CTX_CONNACK`, `MQTT5_CTX_PUBLISH`, `MQTT5_CTX_WILL`, `MQTT5_CTX_SUBSCRIBE`, `MQTT5_CTX_SUBACK`, `MQTT5_CTX_UNSUBSCRIBE`, `MQTT5_CTX_UNSUBACK`, `MQTT5_CTX_PUBACK`, `MQTT5_CTX_PUBREC`, `MQTT5_CTX_PUBREL`, `MQTT5_CTX_PUBCOMP`, `MQTT5_CTX_DISCONNECT`, `MQTT5_CTX_AUTH`, `MQTT5_REASON_SUCCESS`, `MQTT5_REASON_DISCONNECT_WITH_WILL`, `MQTT5_REASON_NO_MATCHING_SUBSCRIBERS`, `MQTT5_REASON_NO_SUBSCRIPTION_EXISTED`, `MQTT5_REASON_CONTINUE_AUTH`, `MQTT5_REASON_REAUTHENTICATE`, `MQTT5_REASON_UNSPECIFIED`, `MQTT5_REASON_MALFORMED_PACKET`, `MQTT5_REASON_PROTOCOL_ERROR`, `MQTT5_REASON_IMPLEMENTATION_SPECIFIC`, `MQTT5_REASON_UNSUPPORTED_PROTOCOL_VERSION`, `MQTT5_REASON_CLIENT_ID_NOT_VALID`, `MQTT5_REASON_BAD_USERNAME_OR_PASSWORD`, `MQTT5_REASON_NOT_AUTHORIZED`, `MQTT5_REASON_SERVER_UNAVAILABLE`, `MQTT5_REASON_SERVER_BUSY`, `MQTT5_REASON_BANNED`, `MQTT5_REASON_SERVER_SHUTTING_DOWN`, `MQTT5_REASON_BAD_AUTH_METHOD`, `MQTT5_REASON_KEEP_ALIVE_TIMEOUT`, `MQTT5_REASON_SESSION_TAKEN_OVER`, `MQTT5_REASON_TOPIC_FILTER_INVALID`, `MQTT5_REASON_TOPIC_NAME_INVALID`, `MQTT5_REASON_PACKET_ID_IN_USE`, `MQTT5_REASON_PACKET_ID_NOT_FOUND`, `MQTT5_REASON_RECEIVE_MAXIMUM_EXCEEDED`, `MQTT5_REASON_TOPIC_ALIAS_INVALID`, `MQTT5_REASON_PACKET_TOO_LARGE`, `MQTT5_REASON_MESSAGE_RATE_TOO_HIGH`, `MQTT5_REASON_QUOTA_EXCEEDED`, `MQTT5_REASON_ADMINISTRATIVE_ACTION`, `MQTT5_REASON_PAYLOAD_FORMAT_INVALID`, `MQTT5_REASON_RETAIN_NOT_SUPPORTED`, `MQTT5_REASON_QOS_NOT_SUPPORTED`, `MQTT5_REASON_USE_ANOTHER_SERVER`, `MQTT5_REASON_SERVER_MOVED`, `MQTT5_REASON_SHARED_NOT_SUPPORTED`, `MQTT5_REASON_CONNECTION_RATE_EXCEEDED`, `MQTT5_REASON_MAXIMUM_CONNECT_TIME`, `MQTT5_REASON_SUBSCRIPTION_ID_NOT_SUPPORTED`, `MQTT5_REASON_WILDCARD_NOT_SUPPORTED`

## Functions

116 top-level functions. Methods on the types above are documented by their declarations in `std/mqtt5.yev` and by `yevc doc std/mqtt5.yev`.

```text
fn mqtt5_reason_name(code: Int) -> String
fn mqtt5_reason_valid(context: Int, code: Int) -> Bool
fn mqtt5_properties() -> Mqtt5Properties
fn mqtt5_clone_properties( props: &Mqtt5Properties) -> Mqtt5Properties
fn mqtt5_properties_is_empty(props: &Mqtt5Properties) -> Bool
fn mqtt5_user_property(props: &Mqtt5Properties, key: &String) -> String
fn mqtt5_property_allowed(context: Int, id: Int) -> Bool
fn mqtt5_u32be(value: Int) -> String
fn mqtt5_read_u32(data: &String, offset: Int) -> Int
fn mqtt5_encode_binary_field(data: &String) -> String
fn mqtt5_read_binary_field(data: &String, offset: Int) -> (String, Int)
fn mqtt5_encode_properties(props: &Mqtt5Properties, context: Int) -> String
fn mqtt5_properties_error( message: &String) -> Mqtt5DecodedProperties
fn mqtt5_decode_properties(data: &String, offset: Int, context: Int) -> Mqtt5DecodedProperties
fn mqtt5_shared_filter_bad() -> Mqtt5SharedFilter
fn mqtt5_parse_shared_filter(filter: &String) -> Mqtt5SharedFilter
fn mqtt5_validate_subscribe_filter(filter: &String) -> Bool
fn mqtt5_filter_has_wildcard(filter: &String) -> Bool
fn mqtt5_connect_options( client_id: &String) -> Mqtt5ConnectOptions
fn mqtt5_clone_connect_options( options: &Mqtt5ConnectOptions) -> Mqtt5ConnectOptions
fn mqtt5_connect_packet( options: &Mqtt5ConnectOptions) -> String
fn mqtt5_connect_error( message: &String) -> Mqtt5ParsedConnect
fn mqtt5_parse_connect( packet: &MqttPacket) -> Mqtt5ParsedConnect
fn mqtt5_connack_packet(session_present: Bool, reason: Int, props: &Mqtt5Properties) -> String
fn mqtt5_parse_connack(packet: &MqttPacket) -> Mqtt5Connack
fn mqtt5_publish_options(qos: Int) -> Mqtt5PublishOptions
fn mqtt5_empty_message() -> Mqtt5Message
fn mqtt5_clone_message( message: &Mqtt5Message) -> Mqtt5Message
fn mqtt5_publish_packet(topic: &String, payload: &String, options: &Mqtt5PublishOptions) -> String
fn mqtt5_parse_publish( packet: &MqttPacket) -> Mqtt5ParsedPublish
fn mqtt5_ack_context(packet_type: Int) -> Int
fn mqtt5_ack_packet(packet_type: Int, packet_id: Int, reason: Int, props: &Mqtt5Properties) -> String
fn mqtt5_parse_ack(packet: &MqttPacket) -> Mqtt5Ack
fn mqtt5_subscription(filter: &String, qos: Int) -> Mqtt5Subscription
fn mqtt5_subscription_options_byte( sub: &Mqtt5Subscription) -> Int
fn mqtt5_subscribe_packet(packet_id: Int, subs: &List<Mqtt5Subscription>, props: &Mqtt5Properties) -> String
fn mqtt5_parse_subscribe( packet: &MqttPacket) -> Mqtt5ParsedSubscribe
fn mqtt5_suback_packet(packet_id: Int, reasons: &List<Int>, props: &Mqtt5Properties) -> String
fn mqtt5_parse_suback(packet: &MqttPacket) -> Mqtt5Suback
fn mqtt5_unsubscribe_packet(packet_id: Int, filters: &List<String>, props: &Mqtt5Properties) -> String
fn mqtt5_parse_unsubscribe( packet: &MqttPacket) -> Mqtt5ParsedUnsubscribe
fn mqtt5_unsuback_packet(packet_id: Int, reasons: &List<Int>, props: &Mqtt5Properties) -> String
fn mqtt5_parse_unsuback(packet: &MqttPacket) -> Mqtt5Unsuback
fn mqtt5_disconnect_packet(reason: Int, props: &Mqtt5Properties) -> String
fn mqtt5_parse_disconnect( packet: &MqttPacket) -> Mqtt5Disconnect
fn mqtt5_auth_packet(reason: Int, props: &Mqtt5Properties) -> String
fn mqtt5_parse_auth(packet: &MqttPacket) -> Mqtt5Auth
fn mqtt5_dead_conn() -> Mqtt5Conn
fn mqtt5_clone_conn(conn: &Mqtt5Conn) -> Mqtt5Conn
fn mqtt5_conn_allocate_id(conn: &mut Mqtt5Conn) -> Int
fn mqtt5_conn_is_tls(conn: &Mqtt5Conn) -> Bool
fn mqtt5_conn_alpn(conn: &Mqtt5Conn) -> String
fn mqtt5_conn_buffered(conn: &Mqtt5Conn) -> Bool
fn mqtt5_conn_send_raw(conn: &mut Mqtt5Conn, bytes: &String) -> Bool
fn mqtt5_conn_close_socket(conn: &mut Mqtt5Conn) -> Unit
fn mqtt5_conn_fail(conn: &mut Mqtt5Conn, reason: Int, message: &String) -> Bool
fn mqtt5_conn_recv_packet(conn: &mut Mqtt5Conn) -> MqttPacket
fn mqtt5_alias_lookup(aliases: &List<Mqtt5Alias>, alias: Int) -> String
fn mqtt5_alias_register(aliases: &mut List<Mqtt5Alias>, alias: Int, topic: &String) -> Unit
fn mqtt5_conn_queue_publish(conn: &mut Mqtt5Conn, packet: &MqttPacket) -> Bool
fn mqtt5_conn_complete_ack(conn: &mut Mqtt5Conn, ack: &Mqtt5Ack) -> Unit
fn mqtt5_conn_handle_background(conn: &mut Mqtt5Conn, packet: &MqttPacket) -> Int
fn mqtt5_wait_ack(conn: &mut Mqtt5Conn, packet_id: Int) -> Bool
fn mqtt5_connect_handshake(conn_in: Mqtt5Conn, options: &Mqtt5ConnectOptions, has_callback: Bool, callback: fn(String, String) -> String) -> Mqtt5ConnectResult
fn mqtt5_connect_impl(host: &String, port: Int, options: &Mqtt5ConnectOptions, has_callback: Bool, callback: fn(String, String) -> String) -> Mqtt5ConnectResult
fn mqtt5_connect_tls_config_impl( host: &String, port: Int, server_name: &String, config: &TlsClientConfig, options: &Mqtt5ConnectOptions, has_callback: Bool, callback: fn(String, String) -> String) -> Mqtt5ConnectResult
fn mqtt5_connect_tls_config(host: &String, port: Int, server_name: &String, config: &TlsClientConfig, options: &Mqtt5ConnectOptions) -> Mqtt5ConnectResult
fn mqtt5_connect_tls_full(host: &String, port: Int, server_name: &String, ca_pem: &String, options: &Mqtt5ConnectOptions) -> Mqtt5ConnectResult
fn mqtt5_connect_tls_with_auth_binding( host: &String, port: Int, server_name: &String, config: &TlsClientConfig, options: &Mqtt5ConnectOptions, callback: fn(String, String, String) -> String) -> Mqtt5ConnectResult
fn mqtt5_connect_tls_with_auth(host: &String, port: Int, server_name: &String, config: &TlsClientConfig, options: &Mqtt5ConnectOptions, callback: fn(String, String) -> String) -> Mqtt5ConnectResult
fn mqtt5_connect(host: &String, port: Int, options: &Mqtt5ConnectOptions) -> Mqtt5ConnectResult
fn mqtt5_connect_with_auth(host: &String, port: Int, options: &Mqtt5ConnectOptions, callback: fn(String, String) -> String) -> Mqtt5ConnectResult
fn mqtt5_publish_async(conn: &mut Mqtt5Conn, topic: &String, payload: &String, options: &Mqtt5PublishOptions) -> Int
fn mqtt5_publish(conn: &mut Mqtt5Conn, topic: &String, payload: &String, options: &Mqtt5PublishOptions) -> Bool
fn mqtt5_publish_simple(conn: &mut Mqtt5Conn, topic: &String, payload: &String, qos: Int, retain: Bool) -> Bool
fn mqtt5_publish_request(conn: &mut Mqtt5Conn, topic: &String, payload: &String, response_topic: &String, correlation_data: &String, qos: Int) -> Bool
fn mqtt5_subscribe_many(conn: &mut Mqtt5Conn, subs: &List<Mqtt5Subscription>, props: &Mqtt5Properties) -> List<Int>
fn mqtt5_subscribe_options(conn: &mut Mqtt5Conn, sub: &Mqtt5Subscription, props: &Mqtt5Properties) -> Int
fn mqtt5_subscribe(conn: &mut Mqtt5Conn, filter: &String, qos: Int) -> Int
fn mqtt5_unsubscribe_many(conn: &mut Mqtt5Conn, filters: &List<String>, props: &Mqtt5Properties) -> List<Int>
fn mqtt5_unsubscribe(conn: &mut Mqtt5Conn, filter: &String) -> Int
fn mqtt5_inbox_pop(conn: &mut Mqtt5Conn) -> Mqtt5Message
fn mqtt5_recv_message(conn: &mut Mqtt5Conn) -> Mqtt5RecvResult
fn mqtt5_ping(conn: &mut Mqtt5Conn) -> Bool
fn mqtt5_reauthenticate_impl(conn: &mut Mqtt5Conn, method: &String, data: &String, has_callback: Bool, callback: fn(String, String) -> String) -> Bool
fn mqtt5_reauthenticate(conn: &mut Mqtt5Conn, method: &String, data: &String, callback: fn(String, String) -> String) -> Bool
fn mqtt5_disconnect_reason(conn: &mut Mqtt5Conn, reason: Int, props: &Mqtt5Properties) -> Bool
fn mqtt5_disconnect(conn: &mut Mqtt5Conn) -> Unit
fn mqtt5_conn_close(conn: &mut Mqtt5Conn) -> Unit
fn mqtt5_clone_queued( item: &Mqtt5QueuedPublish) -> Mqtt5QueuedPublish
fn mqtt5_u32be_string(value: Int) -> String
fn mqtt5_outbox_encode( items: &List<Mqtt5QueuedPublish>) -> String
fn mqtt5_outbox_decode(data: &String) -> Mqtt5Outbox
fn mqtt5_outbox_save(path: &String, items: &List<Mqtt5QueuedPublish>) -> Bool
fn mqtt5_outbox_load(path: &String) -> Mqtt5Outbox
fn mqtt5_session_new(host: &String, port: Int, options: &Mqtt5ConnectOptions, queue_path: &String) -> Mqtt5Session
fn mqtt5_backoff_ms(base_delay_ms: Int, max_delay_ms: Int, attempt: Int) -> Int
fn mqtt5_session_persist(session: &Mqtt5Session) -> Bool
fn mqtt5_session_flush(session: &mut Mqtt5Session) -> Bool
fn mqtt5_session_connect(session: &mut Mqtt5Session) -> Bool
fn mqtt5_session_publish(session: &mut Mqtt5Session, topic: &String, payload: &String, qos: Int, retain: Bool) -> Mqtt5SessionPublish
fn mqtt5_session_subscribe(session: &mut Mqtt5Session, filter: &String, qos: Int) -> Int
fn mqtt5_session_recv(session: &mut Mqtt5Session) -> Mqtt5RecvResult
fn mqtt5_session_disconnect(session: &mut Mqtt5Session) -> Unit
fn mqtt5_tls_dead() -> Mqtt5TlsConn
fn mqtt5_tls_send(conn: &mut Mqtt5TlsConn, packet: &String) -> Bool
fn mqtt5_tls_recv_packet(conn: &mut Mqtt5TlsConn) -> MqttPacket
fn mqtt5_connect_tls(host: &String, port: Int, server_name: &String, ca_pem: &String, options: &Mqtt5ConnectOptions) -> Mqtt5TlsResult
fn mqtt5_tls_allocate_id(conn: &mut Mqtt5TlsConn) -> Int
fn mqtt5_tls_handle_background(conn: &mut Mqtt5TlsConn, packet: &MqttPacket) -> Int
fn mqtt5_tls_wait_ack(conn: &mut Mqtt5TlsConn, packet_id: Int, qos: Int) -> Bool
fn mqtt5_tls_publish(conn: &mut Mqtt5TlsConn, topic: &String, payload: &String, qos: Int, retain: Bool) -> Bool
fn mqtt5_tls_subscribe(conn: &mut Mqtt5TlsConn, filter: &String, qos: Int) -> Int
fn mqtt5_tls_recv_message(conn: &mut Mqtt5TlsConn) -> Mqtt5RecvResult
fn mqtt5_tls_ping(conn: &mut Mqtt5TlsConn) -> Bool
fn mqtt5_tls_disconnect(conn: &mut Mqtt5TlsConn) -> Unit
```
