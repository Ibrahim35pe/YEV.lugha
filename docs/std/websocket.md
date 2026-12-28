# `std/websocket.yev`

YEV WebSocket engine (written in YEV): RFC 6455 over the TCP
syscalls. Real opening handshake (Sec-WebSocket-Accept is
base64(SHA-1(key + GUID))), real framing with masking, the
7/16/64-bit length forms, fragmentation reassembly, ping/pong
and the close handshake -- on both the server and client side.

Direction rules from RFC 6455 section 5.1 are enforced at the
connection layer: a server rejects unmasked client frames, a
client rejects masked server frames. Text messages are checked
for UTF-8 validity once reassembled (close code 1007).
Limits are explicit: one frame payload and one reassembled
message are each capped at 16 MiB, the handshake header block
at 64 KiB. No TLS (wss://) and no extensions: a peer offering
Sec-WebSocket-Extensions gets none negotiated back, which the
RFC allows -- it must then speak plain RFC 6455.

tcp_connect only reaches "localhost" or a dotted IPv4 literal
(see std/dns.yev to resolve a name first).

## Status

**(3) not yet complete in the documents' full sense** — component `websocket`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/websocket.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/websocket.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/websocket.yev (see docs/std/websocket.md).
// Build and run: yevc run examples/std/websocket.yev
// Expected stdout:
// key_valid=true
// accept_len=28
// opcode=true
import "../../std/websocket.yev";

fn main() -> Int {
    let key = ws_make_client_key(42);
    println("key_valid=" + to_string(ws_is_valid_client_key(&key)));
    println("accept_len=" + to_string(ws_accept_key(&key).len()));
    println("opcode=" + to_string(ws_opcode_valid(1)));
    return 0;
}
```

Output:

```output
key_valid=true
accept_len=28
opcode=true
```

## Types

- `struct WsFrame`
- `struct WsConn`
- `struct WsHandshakeResult`
- `struct WsMessage`
- `struct WsHeaderRead`
- `struct WsFrameEx`
- `struct WsConnEx`
- `struct WsHandshakeResultEx`

## Constants

`WS_OP_CONTINUATION`, `WS_OP_TEXT`, `WS_OP_BINARY`, `WS_OP_CLOSE`, `WS_OP_PING`, `WS_OP_PONG`, `WS_CLOSE_NORMAL`, `WS_CLOSE_GOING_AWAY`, `WS_CLOSE_PROTOCOL`, `WS_CLOSE_UNSUPPORTED`, `WS_CLOSE_INVALID_DATA`, `WS_CLOSE_TOO_BIG`, `WS_MAX_PAYLOAD`, `WS_MAX_HEADER`

## Functions

63 top-level functions. Methods on the types above are documented by their declarations in `std/websocket.yev` and by `yevc doc std/websocket.yev`.

```text
fn ws_is_valid_client_key(key: &String) -> Bool
fn ws_accept_key(key: &String) -> String
fn ws_make_client_key(seed: Int) -> String
fn ws_no_crlf(s: &String) -> Bool
fn ws_client_handshake_request(host: &String, path: &String, key: &String) -> String
fn ws_handshake_response(key: &String) -> String
fn ws_header_has_token(value: &String, token: &String) -> Bool
fn ws_parse_client_key(request: &String) -> String
fn ws_verify_server_handshake(response: &String, key: &String) -> Bool
fn ws_opcode_valid(opcode: Int) -> Bool
fn ws_is_control(opcode: Int) -> Bool
fn ws_encode_frame(fin: Bool, opcode: Int, payload: &String, mask_key: Int) -> String
fn ws_frame_incomplete() -> WsFrame
fn ws_frame_error(message: &String) -> WsFrame
fn ws_close_code_wire_valid(code: Int) -> Bool
fn ws_decode_frame(data: &String) -> WsFrame
fn ws_close_payload(code: Int, reason: &String) -> String
fn ws_close_code(payload: &String) -> Int
fn ws_close_reason(payload: &String) -> String
fn ws_dead_conn() -> WsConn
fn ws_message_error(message: &String) -> WsMessage
fn ws_conn_send_frame(conn: &mut WsConn, fin: Bool, opcode: Int, payload: &String) -> Bool
fn ws_conn_send_text(conn: &mut WsConn, payload: &String) -> Bool
fn ws_conn_send_binary(conn: &mut WsConn, payload: &String) -> Bool
fn ws_conn_send_ping(conn: &mut WsConn, payload: &String) -> Bool
fn ws_conn_close(conn: &mut WsConn, code: Int, reason: &String) -> Unit
fn ws_conn_fail(conn: &mut WsConn, code: Int, message: &String) -> WsMessage
fn ws_conn_recv_message(conn: &mut WsConn) -> WsMessage
fn ws_read_headers(fd: Int) -> WsHeaderRead
fn ws_server_accept(client: Int) -> WsHandshakeResult
fn ws_client_connect(host: &String, port: Int, path: &String, key: &String) -> WsHandshakeResult
fn ws_serve_once_n(port: Int, handler: fn(String) -> String, max_messages: Int) -> Bool
fn ws_serve_once(port: Int, handler: fn(String) -> String) -> Bool
fn ws_close_code_valid(code: Int) -> Bool
fn ws_validate_subprotocol(name: &String) -> Bool
fn ws_split_header_list(value: &String) -> List<String>
fn ws_parse_subprotocols(value: &String) -> List<String>
fn ws_select_subprotocol(offered: &List<String>, supported: &List<String>) -> String
fn ws_parse_extensions(value: &String) -> List<String>
fn ws_extensions_include(value: &String, extension: &String) -> Bool
fn ws_permessage_deflate_in(headers: &String) -> Bool
fn ws_client_handshake_request_ex( host: &String, path: &String, key: &String, subprotocols: &List<String>, offer_permessage_deflate: Bool) -> String
fn ws_handshake_response_ex(key: &String, subprotocol: &String, permessage_deflate: Bool) -> String
fn ws_frame_ex_incomplete() -> WsFrameEx
fn ws_frame_ex_error(message: &String) -> WsFrameEx
fn ws_encode_frame_ex(fin: Bool, rsv1: Bool, opcode: Int, payload: &String, mask_key: Int) -> String
fn ws_decode_frame_ex(data: &String) -> WsFrameEx
fn ws_pmd_compress(payload: &String) -> String
fn ws_pmd_decompress(payload: &String) -> Option<String>
fn ws_dead_conn_ex() -> WsConnEx
fn ws_server_accept_ex(client: Int, supported: &List<String>, allow_permessage_deflate: Bool) -> WsHandshakeResultEx
fn ws_client_connect_ex(host: &String, port: Int, path: &String, key: &String, subprotocols: &List<String>, offer_permessage_deflate: Bool) -> WsHandshakeResultEx
fn ws_trim(s: &String) -> String
fn ws_conn_ex_send_frame(conn: &mut WsConnEx, fin: Bool, rsv1: Bool, opcode: Int, payload: &String) -> Bool
fn ws_conn_ex_send_message(conn: &mut WsConnEx, opcode: Int, payload: &String) -> Bool
fn ws_conn_ex_send_text(conn: &mut WsConnEx, payload: &String) -> Bool
fn ws_conn_ex_send_binary(conn: &mut WsConnEx, payload: &String) -> Bool
fn ws_conn_ex_send_ping(conn: &mut WsConnEx, payload: &String) -> Bool
fn ws_conn_ex_close(conn: &mut WsConnEx, code: Int, reason: &String) -> Unit
fn ws_conn_ex_fail(conn: &mut WsConnEx, code: Int, message: &String) -> WsMessage
fn ws_conn_ex_recv_message(conn: &mut WsConnEx) -> WsMessage
fn ws_conn_send_fragmented(conn: &mut WsConn, opcode: Int, payload: &String, fragment_size: Int) -> Bool
fn ws_conn_send_pong(conn: &mut WsConn, payload: &String) -> Bool
```
