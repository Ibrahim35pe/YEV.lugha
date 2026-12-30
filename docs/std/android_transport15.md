# `std/android_transport15.yev`

YEV standard library: Android GATT and hot-reload
Public name: `android_transport` (closure70-b alias; the file
and API keep their historical `android_transport15` names for
compatibility -- import `std/android_transport15.yev`).
transport decisions (written in YEV) -- closure
batch 15 track D, stages 12-13.

std/bluetooth_nfc.yev modelled the BLE manager
(scan, connection, bonding, MTU, per-characteristic
property checks) and std/hot_reload.yev the reload
decision (dev-only gate, auth, monotonic
generations, verify/rollback). The named remainders
were the transports: GATT connection operations and
hot-reload bundle delivery. This unit is the
transport decision layer both adapters consume,
additions only; phone proof is last, as ordered,
and no radio or socket is faked here.

1. GATT operation queue. Android's BluetoothGatt
allows exactly one outstanding operation; issuing
a second before the callback returns silently
drops work on real stacks. The queue therefore
serialises discover / read / write / CCCD
subscribe / MTU request / RSSI, validates each
enqueue against the BtnManager property checks,
splits long writes into MTU-3 chunks as separate
sequential operations (never a silent
truncation), stamps each active operation with a
deadline, and treats a timeout as a wedged stack:
the verdict is disconnect-and-reconnect, the
queue is cleared, and completions arriving after
a disconnect (stale connection epoch) are ignored
by name. Status 133 (the generic GATT_ERROR
Android returns for most transient failures)
retries the operation once; other failures fail
the operation and advance the queue. The
bring-up order is decided too: connect, request
MTU, discover services, then subscribe CCCDs --
and the CCCD value (notify 0x0001, indicate
0x0002, disable 0x0000) is chosen from the
characteristic properties, indicate preferred
only when notify is absent.

2. Permission decisions by SDK level: API 31+
BLUETOOTH_CONNECT for GATT and BLUETOOTH_SCAN
(neverForLocation) for scanning; API 29-30 fine
location for scans; API 23-28 coarse location.
The decision names the exact manifest
permissions to request, never a vague "bluetooth
permission".

3. Hot-reload transport framing. Length-prefixed
frames ("YHR1" magic, type, generation, sequence,
total chunks, payload length, FNV-1a checksum
over header+payload) with strict decode: bad
magic, unknown type, oversized payload or a
checksum mismatch rejects the frame whole. The
receiver tracks a chunk bitmap -- out-of-order
and duplicate chunks are safe, a resumed transfer
asks only for missing sequences, and the bundle
is complete only when every chunk arrived and
the whole-bundle checksum matches. Transport
admission runs the existing hr_decide gate with
loopback detection (127.0.0.1, ::1, localhost --
which is also what `adb forward` presents) and a
bundle size cap; a release build refuses before
any frame is accepted, exactly as the decision
layer requires. Authenticity remains the token /
loopback rule; checksums are integrity, and are
named as such.

## Status

**(2) complete except deferred device/platform proof** — component `android`; audit basis: closure16-d (2) list #30. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/android_transport15.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/android_transport15.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/android_transport15.yev (see docs/std/android_transport15.md).
// Build and run: yevc run examples/std/android_transport15.yev
// Expected stdout:
// next_id=1
// ops=0
import "../../std/android_transport15.yev";

fn main() -> Int {
    let queue = and15_gatt_queue_new();
    println("next_id=" + to_string(queue.next_id));
    println("ops=" + to_string(queue.ops.len()));
    return 0;
}
```

Output:

```output
next_id=1
ops=0
```

## Types

- `struct And15GattOp`
- `struct And15GattQueue`
- `struct And15GattNext`
- `struct And15GattComplete`
- `struct And15HrFrame`
- `struct And15HrReceiver`
- `struct And15HrTransportDecision`

## Constants

`AND15_GATT_DISCOVER`, `AND15_GATT_READ`, `AND15_GATT_WRITE`, `AND15_GATT_WRITE_NO_RESPONSE`, `AND15_GATT_SET_NOTIFY`, `AND15_GATT_REQUEST_MTU`, `AND15_GATT_READ_RSSI`, `AND15_GATT_OK`, `AND15_GATT_ERR_NOT_CONNECTED`, `AND15_GATT_ERR_NOT_DISCOVERED`, `AND15_GATT_ERR_QUEUE_FULL`, `AND15_GATT_ERR_BAD_OP`, `AND15_GATT_ERR_STALE_EPOCH`, `AND15_GATT_ERR_NO_ACTIVE`, `AND15_GATT_ACT_NONE`, `AND15_GATT_ACT_ISSUE`, `AND15_GATT_ACT_RETRY`, `AND15_GATT_ACT_DISCONNECT`, `AND15_GATT_QUEUE_MAX`, `AND15_GATT_OP_TIMEOUT_MS`, `AND15_GATT_STATUS_SUCCESS`, `AND15_GATT_STATUS_ERROR_133`, `AND15_HR_FRAME_HELLO`, `AND15_HR_FRAME_OFFER`, `AND15_HR_FRAME_CHUNK`, `AND15_HR_FRAME_ACK`, `AND15_HR_FRAME_NACK`, `AND15_HR_FRAME_APPLY`, `AND15_HR_FRAME_VERDICT`, `AND15_HR_MAX_FRAME_PAYLOAD`, `AND15_HR_MAX_BUNDLE_BYTES`, `AND15_HR_HEADER_BYTES`, `AND17_AD_UUID128_INCOMPLETE`, `AND17_AD_UUID128_COMPLETE`, `AND17_AD_TX_POWER`, `AND17_AD_MANUFACTURER`, `AND17_BLE_LEGACY_MAX`, `AND18_AD_SERVICE_DATA16`, `AND18_AD_NAME_SHORTENED`, `AND18_AD_NAME_COMPLETE`, `AND19_AD_UUID16_INCOMPLETE`, `AND19_AD_UUID16_COMPLETE`, `AND20_AD_UUID32_INCOMPLETE`, `AND20_AD_UUID32_COMPLETE`, `ANDROID_GATT_DISCOVER`, `ANDROID_GATT_READ`, `ANDROID_GATT_WRITE`, `ANDROID_GATT_WRITE_NO_RESPONSE`, `ANDROID_GATT_SET_NOTIFY`, `ANDROID_GATT_REQUEST_MTU`, `ANDROID_GATT_READ_RSSI`, `ANDROID_GATT_OK`, `ANDROID_GATT_ERR_NOT_CONNECTED`, `ANDROID_GATT_ERR_NOT_DISCOVERED`, `ANDROID_GATT_ERR_QUEUE_FULL`, `ANDROID_GATT_ERR_BAD_OP`, `ANDROID_GATT_ERR_STALE_EPOCH`, `ANDROID_GATT_ERR_NO_ACTIVE`, `ANDROID_GATT_ACT_NONE`, `ANDROID_GATT_ACT_ISSUE`, `ANDROID_GATT_ACT_RETRY`, `ANDROID_GATT_ACT_DISCONNECT`, `ANDROID_GATT_QUEUE_MAX`, `ANDROID_GATT_OP_TIMEOUT_MS`, `ANDROID_GATT_STATUS_SUCCESS`, `ANDROID_GATT_STATUS_ERROR_133`, `ANDROID_HR_FRAME_HELLO`, `ANDROID_HR_FRAME_OFFER`, `ANDROID_HR_FRAME_CHUNK`, `ANDROID_HR_FRAME_ACK`, `ANDROID_HR_FRAME_NACK`, `ANDROID_HR_FRAME_APPLY`, `ANDROID_HR_FRAME_VERDICT`, `ANDROID_HR_MAX_FRAME_PAYLOAD`, `ANDROID_HR_MAX_BUNDLE_BYTES`, `ANDROID_HR_HEADER_BYTES`, `ANDROID_AD_UUID128_INCOMPLETE`, `ANDROID_AD_UUID128_COMPLETE`, `ANDROID_AD_TX_POWER`, `ANDROID_AD_MANUFACTURER`, `ANDROID_BLE_LEGACY_MAX`, `ANDROID_AD_SERVICE_DATA16`, `ANDROID_AD_NAME_SHORTENED`, `ANDROID_AD_NAME_COMPLETE`, `ANDROID_AD_UUID16_INCOMPLETE`, `ANDROID_AD_UUID16_COMPLETE`, `ANDROID_AD_UUID32_INCOMPLETE`, `ANDROID_AD_UUID32_COMPLETE`

## Functions

100 top-level functions. Methods on the types above are documented by their declarations in `std/android_transport15.yev` and by `yevc doc std/android_transport15.yev`.

```text
fn and15_copy(s: &String) -> String
fn and15_gatt_queue_new() -> And15GattQueue
fn and15_gatt_connected(queue: &mut And15GattQueue) -> Unit
fn and15_gatt_disconnected(queue: &mut And15GattQueue) -> Int
fn and15_gatt_enqueue(queue: &mut And15GattQueue, kind: Int, uuid: &String, payload: &String, subscribe: Bool, mtu: Int) -> Int
fn and15_gatt_enqueue_write(queue: &mut And15GattQueue, mgr: &BtnManager, address: &String, uuid: &String, payload: &String, with_response: Bool) -> Int
fn and15_gatt_enqueue_read(queue: &mut And15GattQueue, mgr: &BtnManager, address: &String, uuid: &String) -> Int
fn and15_gatt_empty_op() -> And15GattOp
fn and15_clone_op(op: &And15GattOp) -> And15GattOp
fn and15_gatt_next(queue: &mut And15GattQueue, now_ms: Int) -> And15GattNext
fn and15_gatt_complete(queue: &mut And15GattQueue, op_id: Int, epoch: Int, status: Int, negotiated_mtu: Int) -> And15GattComplete
fn and15_gatt_check_timeout(queue: &mut And15GattQueue, now_ms: Int) -> And15GattComplete
fn and15_gatt_cccd_value(properties: Int, subscribe: Bool) -> Int
fn and15_gatt_bringup(queue: &mut And15GattQueue, requested_mtu: Int) -> Bool
fn and15_ble_permissions(sdk: Int, scanning: Bool) -> List<String>
fn and15_ble_scan_never_for_location(sdk: Int) -> Bool
fn and15_u32be(value: Int) -> String
fn and15_read_u32(data: &String, at: Int) -> Int
fn and15_hr_frame_encode(frame_type: Int, generation: Int, sequence: Int, total_chunks: Int, payload: &String) -> String
fn and15_hr_frame_bad(reason: &String) -> And15HrFrame
fn and15_hr_frame_decode(frame: &String) -> And15HrFrame
fn and15_hr_chunk_count(bundle_bytes: Int, chunk_payload: Int) -> Int
fn and15_hr_receiver_new(generation: Int, total_chunks: Int, total_bytes: Int, expected_checksum: Int) -> And15HrReceiver
fn and15_hr_receiver_accept( receiver: &mut And15HrReceiver, frame: &And15HrFrame) -> String
fn and15_hr_receiver_missing( receiver: &And15HrReceiver) -> List<Int>
fn and15_hr_receiver_bundle( receiver: &And15HrReceiver) -> String
fn and15_is_loopback_host(host: &String) -> Bool
fn and15_hr_transport_decide(debug_build: Bool, host: &String, token_ok: Bool, protocol_version: Int, change_kind: Int, schema_compat: Int, generation: Int, current_generation: Int, bundle_bytes: Int) -> And15HrTransportDecision
fn and15_hr_offer_completed(session: &mut HrSession, receiver: &And15HrReceiver, debug_build: Bool, host: &String, token_ok: Bool, change_kind: Int, schema_compat: Int, now_ms: Int) -> Int
fn and16_chr(b: Int) -> String
fn and16_ble_ad_encode(flags: Int, name: &String, uuid16: &List<Int>) -> String
fn and16_ble_ad_valid(data: &String) -> Bool
fn and16_ble_ad_find(data: &String, ad_type: Int) -> String
fn and17_ble_ad_structure(ad_type: Int, payload: &String) -> String
fn and17_ble_ad_manufacturer(company_id: Int, payload: &String) -> String
fn and17_ble_ad_company_id(payload: &String) -> Int
fn and17_ble_ad_uuid128(uuids: &List<String>, complete: Bool) -> String
fn and17_ble_ad_uuid128_first(payload: &String) -> String
fn and17_ble_ad_tx_power(dbm: Int) -> String
fn and17_ble_ad_tx_power_value(payload: &String) -> Int
fn and17_ble_split_decision( structures: &List<String>) -> Int
fn and18_ble_ad_service_data16(uuid16: Int, payload: &String) -> String
fn and18_ble_service_data_uuid(payload: &String) -> Int
fn and18_ble_service_data_body(payload: &String) -> String
fn and18_scan_match(ad: &String, service_uuid16: Int, name_prefix: &String, company_id: Int) -> Bool
fn and19_ble_ad_uuid16_list(uuids: &List<Int>, complete: Bool) -> String
fn and19_ble_conn_params_valid(interval_units: Int, latency: Int, timeout_units: Int) -> Bool
fn and19_scan_params_valid(window_units: Int, interval_units: Int) -> Bool
fn and20_ble_ad_uuid32_list(uuids: &List<Int>, complete: Bool) -> String
fn and20_ble_ad_uuid32_count(ad: &String) -> Int
fn android_copy(s: &String) -> String
fn android_gatt_queue_new() -> And15GattQueue
fn android_gatt_connected(queue: &mut And15GattQueue) -> Unit
fn android_gatt_disconnected(queue: &mut And15GattQueue) -> Int
fn android_gatt_enqueue( queue: &mut And15GattQueue, kind: Int, uuid: &String, payload: &String, subscribe: Bool, mtu: Int ) -> Int
fn android_gatt_enqueue_write( queue: &mut And15GattQueue, mgr: &BtnManager, address: &String, uuid: &String, payload: &String, with_response: Bool ) -> Int
fn android_gatt_enqueue_read( queue: &mut And15GattQueue, mgr: &BtnManager, address: &String, uuid: &String ) -> Int
fn android_gatt_empty_op() -> And15GattOp
fn android_clone_op(op: &And15GattOp) -> And15GattOp
fn android_gatt_next( queue: &mut And15GattQueue, now_ms: Int ) -> And15GattNext
fn android_gatt_complete( queue: &mut And15GattQueue, op_id: Int, epoch: Int, status: Int, negotiated_mtu: Int ) -> And15GattComplete
fn android_gatt_check_timeout( queue: &mut And15GattQueue, now_ms: Int ) -> And15GattComplete
fn android_gatt_cccd_value(properties: Int, subscribe: Bool) -> Int
fn android_gatt_bringup( queue: &mut And15GattQueue, requested_mtu: Int ) -> Bool
fn android_ble_permissions(sdk: Int, scanning: Bool) -> List<String>
fn android_ble_scan_never_for_location(sdk: Int) -> Bool
fn android_u32be(value: Int) -> String
fn android_read_u32(data: &String, at: Int) -> Int
fn android_hr_frame_encode( frame_type: Int, generation: Int, sequence: Int, total_chunks: Int, payload: &String ) -> String
fn android_hr_frame_bad(reason: &String) -> And15HrFrame
fn android_hr_frame_decode(frame: &String) -> And15HrFrame
fn android_hr_chunk_count(bundle_bytes: Int, chunk_payload: Int) -> Int
fn android_hr_receiver_new( generation: Int, total_chunks: Int, total_bytes: Int, expected_checksum: Int ) -> And15HrReceiver
fn android_hr_receiver_accept( receiver: &mut And15HrReceiver, frame: &And15HrFrame ) -> String
fn android_hr_receiver_missing(receiver: &And15HrReceiver) -> List<Int>
fn android_hr_receiver_bundle(receiver: &And15HrReceiver) -> String
fn android_is_loopback_host(host: &String) -> Bool
fn android_hr_transport_decide( debug_build: Bool, host: &String, token_ok: Bool, protocol_version: Int, change_kind: Int, schema_compat: Int, generation: Int, current_generation: Int, bundle_bytes: Int ) -> And15HrTransportDecision
fn android_hr_offer_completed( session: &mut HrSession, receiver: &And15HrReceiver, debug_build: Bool, host: &String, token_ok: Bool, change_kind: Int, schema_compat: Int, now_ms: Int ) -> Int
fn android_chr(b: Int) -> String
fn android_ble_ad_encode( flags: Int, name: &String, uuid16: &List<Int> ) -> String
fn android_ble_ad_valid(data: &String) -> Bool
fn android_ble_ad_find(data: &String, ad_type: Int) -> String
fn android_ble_ad_structure(ad_type: Int, payload: &String) -> String
fn android_ble_ad_manufacturer( company_id: Int, payload: &String ) -> String
fn android_ble_ad_company_id(payload: &String) -> Int
fn android_ble_ad_uuid128(uuids: &List<String>, complete: Bool) -> String
fn android_ble_ad_uuid128_first(payload: &String) -> String
fn android_ble_ad_tx_power(dbm: Int) -> String
fn android_ble_ad_tx_power_value(payload: &String) -> Int
fn android_ble_split_decision(structures: &List<String>) -> Int
fn android_ble_ad_service_data16(uuid16: Int, payload: &String) -> String
fn android_ble_service_data_uuid(payload: &String) -> Int
fn android_ble_service_data_body(payload: &String) -> String
fn android_scan_match( ad: &String, service_uuid16: Int, name_prefix: &String, company_id: Int ) -> Bool
fn android_ble_ad_uuid16_list(uuids: &List<Int>, complete: Bool) -> String
fn android_ble_conn_params_valid( interval_units: Int, latency: Int, timeout_units: Int ) -> Bool
fn android_scan_params_valid( window_units: Int, interval_units: Int ) -> Bool
fn android_ble_ad_uuid32_list(uuids: &List<Int>, complete: Bool) -> String
fn android_ble_ad_uuid32_count(ad: &String) -> Int
```
