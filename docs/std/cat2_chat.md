# `std/cat2_chat.yev`

cat2: chat domain library (written in YEV, category sweep group2).
Messages, unread counts, presence and typing expiry, ordering and
previews. Transport is the caller's job (std/websocket, std/mqtt).

## Status

**(3) not yet complete in the documents' full sense** — component `chat`; audit basis: category-sweep group 2; live provider/device proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat2_chat.yev";
```

Adjust the path to where your file lives.

## Example

No runnable example yet: `examples/std/cat2_chat.yev` does not exist. The signatures below are extracted from the source; add an example there and regenerate with `python3 scripts/gen_std_docs.py`.

## Types

- `struct Cat2Msg`

## Functions

15 top-level functions. Methods on the types above are documented by their declarations in `std/cat2_chat.yev` and by `yevc doc std/cat2_chat.yev`.

```text
fn cat2_chat_copy(s: &String) -> String
fn cat2_chat_msg_new(id: Int, room: &String, sender: &String, body: &String, sent_ms: Int) -> Cat2Msg
fn cat2_chat_msg_valid(msg: &Cat2Msg) -> Bool
fn cat2_chat_clone(msg: &Cat2Msg) -> Cat2Msg
fn cat2_chat_unread_count(msgs: &List<Cat2Msg>, room: &String, me: &String) -> Int
fn cat2_chat_mark_room_read(msgs: &List<Cat2Msg>, room: &String, me: &String) -> List<Cat2Msg>
fn cat2_chat_dedupe_by_id(msgs: &List<Cat2Msg>) -> List<Cat2Msg>
fn cat2_chat_sorted(msgs: &List<Cat2Msg>) -> List<Cat2Msg>
fn cat2_chat_is_online(last_seen_ms: Int, now_ms: Int) -> Bool
fn cat2_chat_typing_active(typing_since_ms: Int, now_ms: Int) -> Bool
fn cat2_chat_preview(body: &String, max_bytes: Int) -> String
fn cat2_chat_hex_digit(v: Int) -> String
fn cat2_chat_wire_encode(body: &String) -> String
fn cat2_chat_hex_value(b: Int) -> Int
fn cat2_chat_wire_decode(wire: &String) -> String
```
