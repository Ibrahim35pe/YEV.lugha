# `std/live_api.yev`

YEV standard library: live API data inside the phone UI
(written in YEV), over std/api_client.yev +
std/studio_ui.yev.

The developer declares the binding in build_ui, next to
the screens that show the data:

ui_live_source(&mut app,
&"https://api.open-meteo.com/v1/forecast?...");
ui_live_field(&mut app, &"temp",
&"current.temperature_2m", &"1dp");
ui_add_label(&mut app, 32, 62, 180, 52, &"{temp}°");
ui_add_label(&mut app, 16, 500, 328, 24,
&"{live_status}");
ui_add_button(&mut app, 16, 518, 328, 48,
&"+ حدّث الطقس الآن");

On the phone, tapping the refresh button (any button
whose text contains the trigger, default "حدّث", or the
ui_live_button text) enters the loading state at once --
old values stay on screen, {live_status} says a fetch is
running -- and the bridge animation loop polls live_poll
below. The HTTPS request itself runs on a spawned task,
never on the touch/render path, so the UI does not freeze
behind the network; the result crosses back on a channel
and is applied to the {key} templates, then the
animation loop is stopped. A failed fetch (no network,
TLS error, non-200, bad JSON, missing field) lands in
the error state with the reason in {live_status} and a
toast; the previous values are kept, never blanked or
replaced with invented data. A fetch that produces no
answer within LIVE_TIMEOUT_MS is reported as timed out
and its late result is ignored by generation number.

This unit is opt-in: build_apk.py imports it only for
apps that call ui_live_source, so apps without live data
do not link the TLS stack. On Android the trust anchors
come from the system store directory (see
std/api_client.yev) and name resolution is the platform
resolver under tcp_connect; both need the INTERNET
permission, which the generated manifest already
declares. What only a real phone can prove: that the
spawned task, DNS, TLS and the CA directory all behave
on the device -- the host test
(studio/scripts/live_api_test.yev) proves the same code
path against the live Open-Meteo API on the host.

Field paths walk the JSON document with dots; a numeric
segment indexes an array ("daily.temperature_2m_max.0").
Formats: raw (string as-is, number with one decimal),
1dp / 2dp / 4dp, int, time_hm ("2026-12-29T19:15" ->
"19:15"), max1dp / min1dp (over the first 24 entries of
an array), wmo_ar (WMO weather code -> Arabic text) and
comfort_ar (object with temperature_2m +
relative_humidity_2m -> Arabic comfort text).

## Status

**(3) not yet complete in the documents' full sense** — component `network`; audit basis: new unit (2026-12-29); named remainders in its header remain. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/live_api.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/live_api.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/live_api.yev (see docs/std/live_api.md).
// Build and run: yevc run examples/std/live_api.yev
// Expected stdout:
// live state before=0
// canned temp label=21.3°
// canned condition=غائم جزئيًا
// missing field named=true
import "../../std/live_api.yev";

fn main() -> Int {
    var collected = studio_ui_new();
    ui_live_source(&mut collected, &"https://api.open-meteo.com/v1/forecast");
    ui_live_field(&mut collected, &"temp", &"current.temperature_2m", &"1dp");
    ui_live_field(&mut collected, &"condition", &"current.weather_code", &"wmo_ar");
    ui_screen(&mut collected, &"الرئيسية");
    ui_add_label(&mut collected, 32, 62, 180, 52, &"{temp}°");
    ui_add_label(&mut collected, 216, 72, 112, 30, &"{condition}");
    ui_add_button(&mut collected, 16, 518, 328, 48, &"+ حدّث الطقس الآن");
    var app = studio_android_create(&"تطبيق خارجي", collected, &"", 360, 640, 1000, 1, 1);
    println("live state before=" + to_string(app.live_state));
    // Offline: apply a canned response exactly as the
    // spawned fetch would deliver it. The full live path
    // (tap -> loading -> real HTTPS -> label) is exercised
    // by studio/scripts/live_api_test.yev.
    let problem = live_apply_json(
        &mut app,
        &(r#"{"current":{"temperature_2m":21.26,"# + r#""weather_code":2}}"#)
    );
    if problem.len() > 0 {
        println("apply failed: " + problem);
        return 1;
    }
    println("canned temp label=" + app.collected.texts[0]);
    println("canned condition=" + app.collected.texts[1]);
    let missing = live_apply_json(&mut app, &r#"{"current":{}}"#);
    println("missing field named=" + to_string(missing.len() > 0));
    return 0;
}
```

Output:

```output
live state before=0
canned temp label=21.3°
canned condition=غائم جزئيًا
missing field named=true
```

## Constants

`LIVE_TIMEOUT_MS`

## Functions

9 top-level functions. Methods on the types above are documented by their declarations in `std/live_api.yev` and by `yevc doc std/live_api.yev`.

```text
fn live_start(app: &mut StudioAndroidApp) -> Unit
fn live_json_at(doc: &Json, path: &String) -> Json
fn live_num(value: &Json) -> Float
fn live_wmo_ar(code: Int) -> String
fn live_comfort_ar(doc: &Json) -> String
fn live_format(value: &Json, format: &String) -> String
fn live_apply_json(app: &mut StudioAndroidApp, body: &String) -> String
fn live_finish_error(app: &mut StudioAndroidApp, reason: &String) -> Int
fn live_poll(app: &mut StudioAndroidApp) -> Int
```
