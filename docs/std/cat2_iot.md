# `std/cat2_iot.yev`

cat2: IoT domain library (written in YEV, category sweep group2).
Device registry facts, telemetry validation/alerts and MQTT topic
naming. Transport is std/mqtt.yev; BLE decisions std/bluetooth_nfc.yev.

## Status

**(3) not yet complete in the documents' full sense** — component `iot`; audit basis: category-sweep group 2; live provider/device proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat2_iot.yev";
```

Adjust the path to where your file lives.

## Example

No runnable example yet: `examples/std/cat2_iot.yev` does not exist. The signatures below are extracted from the source; add an example there and regenerate with `python3 scripts/gen_std_docs.py`.

## Types

- `struct Cat2Device`
- `struct Cat2Reading`

## Functions

9 top-level functions. Methods on the types above are documented by their declarations in `std/cat2_iot.yev` and by `yevc doc std/cat2_iot.yev`.

```text
fn cat2_iot_copy(s: &String) -> String
fn cat2_iot_device_new(id: &String, name: &String, kind: &String, now_ms: Int, battery_pct: Int) -> Cat2Device
fn cat2_iot_device_stale(dev: &Cat2Device, now_ms: Int, threshold_ms: Int) -> Bool
fn cat2_iot_reading_valid(r: &Cat2Reading) -> Bool
fn cat2_iot_alert_level(metric: &String, value: Float) -> Int
fn cat2_iot_telemetry_topic(device_id: &String, metric: &String) -> String
fn cat2_iot_command_topic(device_id: &String, action: &String) -> String
fn cat2_iot_average(readings: &List<Cat2Reading>, metric: &String) -> Float
fn cat2_iot_alert_count(readings: &List<Cat2Reading>, min_level: Int) -> Int
```
