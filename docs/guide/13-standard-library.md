# The standard library

The standard library is 162 units in `std/`, every one written in
YEV itself — from `core`, `text`, `collections`, `math`, `time`
(with the full embedded IANA database, 498 zones) and
`localization` (105 locales) to TLS 1.2/1.3, HTTP/2, QUIC, DNS,
MQTT, SQLite reading and writing, JPEG decoding, and the
application engines (UI, animation, navigation, state, media,
camera, location, sensors and more, whose platform-independent
decision logic is tested here and whose hardware adapters are
device-stage work).

Every unit has a reference page in [docs/std/](../std/README.md);
All 162 units have a runnable, output-verified example
in `examples/std/`. The catalogued packages
of spec chapter 20 (`yev.core` through `yev.localization`) state
each function's effect, errors, approximate cost and permission
requirements, in the unit header and its closure document.

```yev
import "../../std/math.yev";
import "../../std/text.yev";
fn main() -> Int {
    println("clamp=" + to_string(clamp(150, 0, 100)));
    println(trim(&"  مرحبا YEV  "));
    println("graphemes=" + to_string(grapheme_count(&"abc")));
    return 0;
}
```

```output
clamp=100
مرحبا YEV
graphemes=3
```

Start from the [index](../std/README.md), or run any unit's
example directly: `yevc run examples/std/math.yev`.
