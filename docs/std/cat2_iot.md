# `std/cat2_iot.yev`

cat2: IoT domain library (written in YEV, category sweep group2).
Public name: `iot` (closure70-b alias; the file
and API keep their historical `cat2_iot` names for
compatibility -- import `std/cat2_iot.yev`).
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

Runnable as `yevc run examples/std/cat2_iot.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cat2_iot.yev (see docs/std/cat2_iot.md).
// Build and run: yevc run examples/std/cat2_iot.yev
// Expected stdout:
// stale=true
// topic=devices/d1/telemetry/temp
// average=22
// alert=1
import "../../std/cat2_iot.yev";
fn main() -> Int {
    let dev = cat2_iot_device_new(&"d1", &"Sensor", &"temp", 1000, 80);
    println("stale=" + to_string(cat2_iot_device_stale(&dev, 100000, 60000)));
    println("topic=" + cat2_iot_telemetry_topic(&"d1", &"temp"));
    var readings: List<Cat2Reading> = [];
    readings.push(Cat2Reading { device_id: "d1", metric: "temp", value: 20.0, at_ms: 1000 });
    readings.push(Cat2Reading { device_id: "d1", metric: "temp", value: 24.0, at_ms: 2000 });
    println("average=" + to_string(cat2_iot_average(&readings, &"temp")));
    println("alert=" + to_string(cat2_iot_alert_level(&"temp", 45.0)));
    return 0;
}
```

Output:

```output
stale=true
topic=devices/d1/telemetry/temp
average=22
alert=1
```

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
