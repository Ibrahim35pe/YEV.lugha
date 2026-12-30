# `std/maps_pluscode14.yev`

YEV standard library: Plus Code short codes --
shortening and nearest recovery (written in YEV) --
closure batch 14, stages 12-13.

std/maps.yev already had full Open Location Codes
(encode / decode / validate) and named the remainder:
"short-code recovery needs a reference locality".
This unit closes it, additions only, following the
published Open Location Code algorithm exactly:

* Validity, short and full classification with the
reference rules: exactly one separator at an even
position <= 8, padding only in full codes starting
at position 2/4/6 with nothing after the
separator, no single character after the
separator, and the first-pair range limits (first
latitude digit value <= 8, first longitude digit
value <= 17) that keep a full code on the Earth.
Lowercase input is accepted and normalised, as in
the reference implementations.
* Code-area bounds (south/west/north/east + digit
count) for a full code, and point containment.
* shorten: remove 8, 6, 4 or 2 leading digits --
as many as the reference locality allows, with
the reference safety factor: the Chebyshev range
from the code centre to the reference must be
under 0.3 * the precision of the digits removed.
A padded code, a short code, or a reference too
far away is refused ("") rather than guessed.
* recover_nearest: rebuild the missing prefix from
the reference locality, then shift by one prefix
precision step when the recovered centre is more
than half a step from the reference (never past
the poles; longitude wraps through re-encoding).
A full code recovers to itself.

Honest scope: this is the offline code mathematics
only, same as std/maps.yev -- no tiles, no rendering,
no locality database. The caller supplies the
reference locality (a town centre, the device's
coarse position); naming that locality in words is a
platform / data concern, not code mathematics.

## Status

**(2) complete except deferred device/platform proof** — component `maps`; audit basis: closure16-d (2) list #8. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/maps_pluscode14.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/maps_pluscode14.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/maps_pluscode14.yev (see docs/std/maps_pluscode14.md).
// Build and run: yevc run examples/std/maps_pluscode14.yev
// Expected stdout:
// valid=true
// separator=8
import "../../std/maps_pluscode14.yev";

fn main() -> Int {
    println("valid=" + to_string(maps14_plus_code_is_valid(&"8FW4V75V+8F")));
    println("separator=" + to_string(maps14_separator_at(&"8FW4V75V+8F")));
    return 0;
}
```

Output:

```output
valid=true
separator=8
```

## Types

- `struct Maps14CodeArea`

## Functions

32 top-level functions. Methods on the types above are documented by their declarations in `std/maps_pluscode14.yev` and by `yevc doc std/maps_pluscode14.yev`.

```text
fn maps14_slice_boundary(data: &String, at: Int) -> Bool
fn maps14_byte_slice(data: &String, start: Int, end: Int) -> String
fn maps14_join_pieces(parts: List<String>) -> String
fn maps14_upper(code: &String) -> String
fn maps14_separator_at(code: &String) -> Int
fn maps14_plus_code_is_valid(code_in: &String) -> Bool
fn maps14_plus_code_is_short(code: &String) -> Bool
fn maps14_plus_code_is_full(code: &String) -> Bool
fn maps14_plus_code_is_padded(code: &String) -> Bool
fn maps14_plus_code_length(code_in: &String) -> Int
fn maps14_bad_area() -> Maps14CodeArea
fn maps14_plus_code_area(code_in: &String) -> Maps14CodeArea
fn maps14_plus_code_contains(code: &String, point: &MapsPoint) -> Bool
fn maps14_abs(x: Float) -> Float
fn maps14_latitude_precision(length: Int) -> Float
fn maps14_plus_code_shorten(code_in: &String, reference: &MapsPoint) -> String
fn maps14_clip_lat(lat: Float) -> Float
fn maps14_normalize_lon(lon: Float) -> Float
fn maps14_plus_code_recover_nearest(code_in: &String, reference: &MapsPoint) -> String
fn maps_upper(code: &String) -> String
fn maps_separator_at(code: &String) -> Int
fn maps_plus_code_is_short(code: &String) -> Bool
fn maps_plus_code_is_full(code: &String) -> Bool
fn maps_plus_code_is_padded(code: &String) -> Bool
fn maps_plus_code_length(code_in: &String) -> Int
fn maps_bad_area() -> Maps14CodeArea
fn maps_plus_code_area(code_in: &String) -> Maps14CodeArea
fn maps_plus_code_contains(code: &String, point: &MapsPoint) -> Bool
fn maps_latitude_precision(length: Int) -> Float
fn maps_plus_code_shorten( code_in: &String, reference: &MapsPoint ) -> String
fn maps_clip_lat(lat: Float) -> Float
fn maps_plus_code_recover_nearest( code_in: &String, reference: &MapsPoint ) -> String
```
