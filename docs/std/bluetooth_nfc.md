# `std/bluetooth_nfc.yev`

YEV bluetooth + NFC engine (written in YEV): the platform-
independent decision/model layer for BLE scanning, connection
and GATT access, plus a real NDEF message codec and NFC tag
session model.

Honest scope: this does NOT talk to a Bluetooth radio or an NFC
controller. The platform adapter feeds real events in (adapter
state, scan sightings with RSSI, connection outcomes, tag
presence and the tag's raw NDEF bytes) and acts on the verdicts
returned here. What IS real computation: MAC address and RSSI
validation, scan de-duplication with strongest-signal tracking,
the connection/bonding state machines, MTU clamping, GATT
property checks before a read/write/notify is allowed, and the
NDEF encode/decode below (header flags, short/long record
lengths, URI prefix table, text-record language prefix), which
round-trips byte for byte.

Rules enforced here:
* scanning/connecting requires the adapter to be ON; an
unauthorized or unsupported adapter is a distinct verdict,
never a silent empty result.
* a write to a characteristic without the write property, or
while not connected, is refused before it reaches the radio.
* an NDEF message that is truncated, has inconsistent length
fields, or lacks the message-end flag is rejected whole.
* writing NDEF larger than the tag's capacity is refused.

Adapter status (closure36-c): DECISION LAYER + real NDEF
codec in std. Real BLE scan and NFC reader-mode sessions
exist in android/java/com/yev/tasks/
YevHardwareSessions.java (startBluetoothScan /
startNfcReader, compile-verified) but nothing instantiates
or calls them, the Tasks manifest declares no Bluetooth/
NFC permission, there is no GATT connection path in the
Java adapter, and no generic YEV-facing channel yet; the
C bridge only probes bluetooth/NFC hardware facts.

## Adapter status

Adapter status (closure36-c): DECISION LAYER + real NDEF
codec in std. Real BLE scan and NFC reader-mode sessions
exist in android/java/com/yev/tasks/
YevHardwareSessions.java (startBluetoothScan /
startNfcReader, compile-verified) but nothing instantiates
or calls them, the Tasks manifest declares no Bluetooth/
NFC permission, there is no GATT connection path in the
Java adapter, and no generic YEV-facing channel yet; the
C bridge only probes bluetooth/NFC hardware facts.

## Status

**(3) not yet complete in the documents' full sense** — component `bluetooth_nfc`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/bluetooth_nfc.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/bluetooth_nfc.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/bluetooth_nfc.yev (see docs/std/bluetooth_nfc.md).
// Build and run: yevc run examples/std/bluetooth_nfc.yev
// Expected stdout:
// address=AA:BB:CC:DD:EE:FF
// valid=true
// rssi=very-close
// mtu=517
import "../../std/bluetooth_nfc.yev";

fn main() -> Int {
    println("address=" + btn_normalize_address(&"aa:bb:cc:dd:ee:ff"));
    println("valid=" + to_string(btn_address_valid(&"AA:BB:CC:DD:EE:FF")));
    println("rssi=" + btn_signal_class(0 - 50));
    println("mtu=" + to_string(btn_clamp_mtu(10000)));
    return 0;
}
```

Output:

```output
address=AA:BB:CC:DD:EE:FF
valid=true
rssi=very-close
mtu=517
```

## Types

- `struct BtnCharacteristic`
- `struct BtnDevice`
- `struct BtnManager`
- `struct BtnNdefRecord`
- `struct BtnNdefResult`
- `struct BtnNfcSession`

## Constants

`BTN_ADAPTER_UNKNOWN`, `BTN_ADAPTER_OFF`, `BTN_ADAPTER_ON`, `BTN_ADAPTER_UNAUTHORIZED`, `BTN_ADAPTER_UNSUPPORTED`, `BTN_CONN_DISCOVERED`, `BTN_CONN_CONNECTING`, `BTN_CONN_CONNECTED`, `BTN_CONN_DISCONNECTING`, `BTN_CONN_DISCONNECTED`, `BTN_CONN_FAILED`, `BTN_BOND_NONE`, `BTN_BOND_BONDING`, `BTN_BOND_BONDED`, `BTN_BOND_FAILED`, `BTN_PROP_BROADCAST`, `BTN_PROP_READ`, `BTN_PROP_WRITE_NO_RESPONSE`, `BTN_PROP_WRITE`, `BTN_PROP_NOTIFY`, `BTN_PROP_INDICATE`, `BTN_OK`, `BTN_ERR_ADAPTER_OFF`, `BTN_ERR_UNAUTHORIZED`, `BTN_ERR_UNSUPPORTED`, `BTN_ERR_BAD_ADDRESS`, `BTN_ERR_BAD_RSSI`, `BTN_ERR_NOT_SCANNING`, `BTN_ERR_UNKNOWN_DEVICE`, `BTN_ERR_BAD_STATE`, `BTN_ERR_NO_PROPERTY`, `BTN_ERR_PAYLOAD_TOO_BIG`, `BTN_ERR_BAD_UUID`, `BTN_MTU_MIN`, `BTN_MTU_MAX`, `BTN_SCAN_MAX_DEVICES`, `BTN_TNF_EMPTY`, `BTN_TNF_WELL_KNOWN`, `BTN_TNF_MIME`, `BTN_TNF_ABSOLUTE_URI`, `BTN_TNF_EXTERNAL`, `BTN_TNF_UNKNOWN`, `BTN_TNF_UNCHANGED`, `BTN_NDEF_OK`, `BTN_NDEF_ERR_TRUNCATED`, `BTN_NDEF_ERR_BAD_TNF`, `BTN_NDEF_ERR_NO_MESSAGE_END`, `BTN_NDEF_ERR_TRAILING`, `BTN_NDEF_ERR_TOO_BIG`, `BTN_NDEF_ERR_BAD_RECORD`, `BTN_NFC_IDLE`, `BTN_NFC_POLLING`, `BTN_NFC_TAG_PRESENT`, `BTN_NFC_UNSUPPORTED`, `BTN_NFC_DISABLED`

## Functions

66 top-level functions. Methods on the types above are documented by their declarations in `std/bluetooth_nfc.yev` and by `yevc doc std/bluetooth_nfc.yev`.

```text
fn btn_copy(s: &String) -> String
fn btn_is_hex(b: Int) -> Bool
fn btn_hex_value(b: Int) -> Int
fn btn_normalize_address(address: &String) -> String
fn btn_upper_hex_digit(b: Int) -> String
fn btn_address_valid(address: &String) -> Bool
fn btn_rssi_valid(rssi: Int) -> Bool
fn btn_signal_class(rssi: Int) -> String
fn btn_uuid_valid(uuid: &String) -> Bool
fn btn_clamp_mtu(requested: Int) -> Int
fn btn_max_write_payload(mtu: Int) -> Int
fn btn_manager_new() -> BtnManager
fn btn_adapter_error(state: Int) -> Int
fn btn_set_adapter_state(mgr: &mut BtnManager, state: Int) -> Bool
fn btn_device_index(mgr: &BtnManager, address: &String) -> Int
fn btn_start_scan(mgr: &mut BtnManager, now: Int, timeout_seconds: Int) -> Int
fn btn_stop_scan(mgr: &mut BtnManager) -> Unit
fn btn_scan_expired(mgr: &mut BtnManager, now: Int) -> Bool
fn btn_record_sighting(mgr: &mut BtnManager, address: &String, name: &String, rssi: Int, now: Int) -> Int
fn btn_device_count(mgr: &BtnManager) -> Int
fn btn_strongest_device(mgr: &BtnManager) -> String
fn btn_prune_stale(mgr: &mut BtnManager, now: Int, max_age: Int) -> Int
fn btn_clone_device(d: &BtnDevice) -> BtnDevice
fn btn_connect(mgr: &mut BtnManager, address: &String) -> Int
fn btn_connection_result(mgr: &mut BtnManager, address: &String, connected: Bool) -> Int
fn btn_disconnect(mgr: &mut BtnManager, address: &String) -> Int
fn btn_conn_state(mgr: &BtnManager, address: &String) -> Int
fn btn_bond(mgr: &mut BtnManager, address: &String) -> Int
fn btn_bond_result(mgr: &mut BtnManager, address: &String, bonded: Bool) -> Int
fn btn_bond_state(mgr: &BtnManager, address: &String) -> Int
fn btn_set_mtu(mgr: &mut BtnManager, address: &String, mtu: Int) -> Int
fn btn_mtu(mgr: &BtnManager, address: &String) -> Int
fn btn_add_characteristic(mgr: &mut BtnManager, address: &String, uuid: &String, properties: Int) -> Int
fn btn_char_index(mgr: &BtnManager, at: Int, uuid: &String) -> Int
fn btn_has_property(properties: Int, bit: Int) -> Bool
fn btn_check_read(mgr: &BtnManager, address: &String, uuid: &String) -> Int
fn btn_check_write(mgr: &BtnManager, address: &String, uuid: &String, payload_bytes: Int, with_response: Bool) -> Int
fn btn_set_notify(mgr: &mut BtnManager, address: &String, uuid: &String, subscribe: Bool) -> Int
fn btn_error_name(code: Int) -> String
fn btn_bytes_of(s: &String) -> List<Int>
fn btn_string_of(bytes: &List<Int>) -> String
fn btn_byte_string(b: Int) -> String
fn btn_ndef_record_shape_ok(rec: &BtnNdefRecord) -> Bool
fn btn_ndef_encode(records: &List<BtnNdefRecord>) -> List<Int>
fn btn_ndef_encode_chunked(records: &List<BtnNdefRecord>, max_chunk: Int) -> List<Int>
fn btn_ndef_decode(bytes: &List<Int>) -> BtnNdefResult
fn btn_ndef_text_record(language: &String, text: &String) -> BtnNdefRecord
fn btn_ndef_text_value(rec: &BtnNdefRecord) -> String
fn btn_utf16_decode(bytes: &List<Int>) -> String
fn btn_ndef_text_language(rec: &BtnNdefRecord) -> String
fn btn_uri_prefix(code: Int) -> String
fn btn_ndef_uri_record(uri: &String) -> BtnNdefRecord
fn btn_ndef_uri_value(rec: &BtnNdefRecord) -> String
fn btn_nfc_new() -> BtnNfcSession
fn btn_nfc_set_availability(session: &mut BtnNfcSession, supported: Bool, enabled: Bool) -> Unit
fn btn_nfc_start_polling(session: &mut BtnNfcSession) -> Int
fn btn_nfc_tag_found(session: &mut BtnNfcSession, tag_id: &String, capacity_bytes: Int, writable: Bool) -> Int
fn btn_nfc_tag_lost(session: &mut BtnNfcSession) -> Unit
fn btn_nfc_stop(session: &mut BtnNfcSession) -> Unit
fn btn_nfc_read(session: &mut BtnNfcSession, bytes: &List<Int>) -> BtnNdefResult
fn btn_nfc_check_write(session: &BtnNfcSession, records: &List<BtnNdefRecord>) -> Int
fn btn_nfc_write(session: &mut BtnNfcSession, records: &List<BtnNdefRecord>) -> List<Int>
fn btn_crc16_ccitt(data: &List<Int>) -> Int
fn btn_ad_local_name(ad: &List<Int>) -> String
fn btn_ad_company_id(ad: &List<Int>) -> Int
fn btn_range_milli_m(rssi_dbm: Int, tx_power_dbm: Int, exponent_x10: Int) -> Int
```
