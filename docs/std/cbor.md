# `std/cbor.yev`

YEV standard library: CBOR (RFC 8949) encode / decode,
written in YEV.

Why: every large ecosystem ships CBOR (serde_cbor /
ciborium in Rust, cbor2 in Python, fxamacker/cbor in
Go, Jackson CBOR in Java) because WebAuthn/COSE,
CTAP2, COSE_Sign1 and many IoT protocols are built on
it. YEV had zero CBOR code in std/, which blocked
passkeys entirely (see std/webauthn.yev, built on
this file).

Value model: a tagged struct (same pattern as
std/json.yev). Map keys are full Cbor values, so COSE
integer-labelled maps ({1: 2, 3: -7, -1: 1, -2: h'..'})
work exactly, not just JSON-style string keys.

Encoding is always RFC 8949 section 4.2.1 core
deterministic: shortest-form integers/lengths, map
keys sorted (shorter encoded key first, then bytewise),
floats in the shortest of half/single/double that
round-trips exactly, no indefinite lengths. Two equal
values therefore encode to identical bytes, which is
what COSE/WebAuthn signature checks rely on when a
value must be re-encoded.

Decoding accepts definite and indefinite lengths and
all float widths, and rejects: trailing bytes (in
cbor_decode), reserved additional information,
truncated input, invalid UTF-8 in text strings,
duplicate map keys, nesting deeper than 128, and
simple values in the reserved range. Integers that do
not fit Int (signed 64-bit) decode to CBOR_BIGINT with
the magnitude kept as big-endian bytes, so the full
RFC 8949 Appendix A range (up to 2^64-1 and
-2^64) round-trips instead of overflowing.

## Status

**(3) not yet complete in the documents' full sense** — component `data/json`; audit basis: new unit (2026-12-29); named remainders in its header remain. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cbor.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/cbor.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cbor.yev (see docs/std/cbor.md).
// Build and run: yevc run examples/std/cbor.yev
// Expected stdout:
// hex=a3010203262001
// diag={1: 2, 3: -7, -1: 1}
// ok=true
import "../../std/cbor.yev";

fn main() -> Int {
    var cose = cbor_map();
    cbor_map_put(&mut cose, cbor_int(1), cbor_int(2));
    cbor_map_put(&mut cose, cbor_int(3), cbor_int(0 - 7));
    cbor_map_put(&mut cose, cbor_int(0 - 1), cbor_int(1));
    let encoded = cbor_encode(&cose);
    println("hex=" + cbor_hex(&encoded));
    let decoded = cbor_decode(&encoded);
    println("diag=" + cbor_diagnostic(&decoded.value));
    println("ok=" + to_string(decoded.ok));
    return 0;
}
```

Output:

```output
hex=a3010203262001
diag={1: 2, 3: -7, -1: 1}
ok=true
```

## Types

- `struct Cbor`
- `struct CborResult`
- `struct CborParser`

## Constants

`CBOR_INT`, `CBOR_BYTES`, `CBOR_TEXT`, `CBOR_ARRAY`, `CBOR_MAP`, `CBOR_TAG`, `CBOR_BOOL`, `CBOR_NULL`, `CBOR_FLOAT`, `CBOR_SIMPLE`, `CBOR_UNDEFINED`, `CBOR_BIGINT`

## Functions

50 top-level functions. Methods on the types above are documented by their declarations in `std/cbor.yev` and by `yevc doc std/cbor.yev`.

```text
fn cbor_blank(kind: Int) -> Cbor
fn cbor_int(value: Int) -> Cbor
fn cbor_bytes(value: &List<Int>) -> Cbor
fn cbor_text(value: &String) -> Cbor
fn cbor_array() -> Cbor
fn cbor_map() -> Cbor
fn cbor_bool(value: Bool) -> Cbor
fn cbor_null() -> Cbor
fn cbor_undefined() -> Cbor
fn cbor_float(value: Float) -> Cbor
fn cbor_simple(value: Int) -> Cbor
fn cbor_tagged(tag: Int, content: Cbor) -> Cbor
fn cbor_bigint(sign: Int, magnitude: &List<Int>) -> Cbor
fn cbor_array_push(array: & mut Cbor, value: Cbor) -> Unit
fn cbor_map_put(map: & mut Cbor, key: Cbor, value: Cbor) -> Unit
fn cbor_bytes_equal(a: &List<Int>, b: &List<Int>) -> Bool
fn cbor_map_get_int(map: &Cbor, key: Int) -> Option<Cbor>
fn cbor_map_get_text(map: &Cbor, key: &String) -> Option<Cbor>
fn cbor_clone(value: &Cbor) -> Cbor
fn cbor_equal(a: &Cbor, b: &Cbor) -> Bool
fn cbor_valid_utf8(bytes: &List<Int>) -> Bool
fn cbor_string_bytes(s: &String) -> List<Int>
fn cbor_bytes_string(bytes: &List<Int>) -> String
fn cbor_write_head(out: & mut List<Int>, major: Int, arg: Int) -> Unit
fn cbor_write_head_bytes(out: & mut List<Int>, major: Int, arg_be: &List<Int>) -> Unit
fn cbor_encode_int_into(out: & mut List<Int>, value: Int) -> Unit
fn cbor_bigint_fits_int(value: &Cbor) -> Bool
fn cbor_bigint_to_int(value: &Cbor) -> Int
fn cbor_float_to_half(value: Float) -> Int
fn cbor_half_to_float(half: Int) -> Float
fn cbor_float_to_single(value: Float) -> Int
fn cbor_single_to_float(single: Int) -> Float
fn cbor_encode_float_into(out: & mut List<Int>, value: Float) -> Unit
fn cbor_key_order(a: &List<Int>, b: &List<Int>) -> Int
fn cbor_encode_into(out: & mut List<Int>, value: &Cbor) -> Unit
fn cbor_encode(value: &Cbor) -> List<Int>
fn cbor_encode_checked(value: &Cbor) -> Option<List<Int>>
fn cbor_encodable(value: &Cbor) -> Bool
fn cbor_parser_fail(p: & mut CborParser, message: &String) -> Cbor
fn cbor_read_argument(p: & mut CborParser, info: Int, raw: & mut List<Int>) -> Int
fn cbor_decode_value(p: & mut CborParser, depth: Int) -> Cbor
fn cbor_bytes_add_one(bytes: &List<Int>) -> List<Int>
fn cbor_map_insert_checked(map: & mut Cbor, key: Cbor, value: Cbor) -> Bool
fn cbor_decode_indefinite_string(p: & mut CborParser, major: Int) -> Cbor
fn cbor_decode_simple(p: & mut CborParser, info: Int) -> Cbor
fn cbor_decode_prefix(data: &List<Int>) -> CborResult
fn cbor_decode(data: &List<Int>) -> CborResult
fn cbor_clone_bytes(data: &List<Int>) -> List<Int>
fn cbor_diagnostic(value: &Cbor) -> String
fn cbor_hex(bytes: &List<Int>) -> String
```
