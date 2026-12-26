# `std/encoding.yev`

YEV standard library: base64, hex and URL percent-encoding
(written in YEV).

Strings are byte strings here: byte_string(b) materialises any
single byte 0..255, so decoded binary data round-trips exactly,
including bytes that are not valid UTF-8 on their own.

Building output by concatenating one character at a time is O(n^2)
copied bytes and OOMs on large inputs with the current runtime
allocator, so encoders collect pieces and join them pairwise.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, the example below imports:

```text
import "../../std/encoding.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/encoding.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/encoding.yev (see docs/std/encoding.md).
// Build and run: yevc run examples/std/encoding.yev
// Expected stdout:
// base64=WUVW
// decoded=YEV
import "../../std/encoding.yev";

fn main() -> Int {
    let encoded = base64_encode(&"YEV");
    println("base64=" + encoded);
    match base64_decode(&encoded) {
        Some(text) => println("decoded=" + text),
        None => println("decode failed"),
    };
    return 0;
}
```

Output:

```output
base64=WUVW
decoded=YEV
```

## Functions

68 top-level functions. Methods on the types above are documented by their declarations in `std/encoding.yev` and by `yevc doc std/encoding.yev`.

```text
fn encoding_join_pieces(parts: List<String>) -> String
fn encoding_byte_string(b: Int) -> String
fn encoding_bytes_valid(bytes: &List<Int>) -> Bool
fn encoding_bytes_to_string(bytes: &List<Int>) -> Option<String>
fn base64_encode_bytes(bytes: &List<Int>) -> Option<String>
fn base64_encode(s: &String) -> String
fn encoding_b64_value(b: Int) -> Int
fn base64_decode_bytes(s: &String) -> Option<List<Int> >
fn base64_decode(s: &String) -> Option<String>
fn hex_encode_bytes(bytes: &List<Int>) -> Option<String>
fn hex_encode(s: &String) -> String
fn encoding_hex_value(b: Int) -> Int
fn hex_decode_bytes(s: &String) -> Option<List<Int> >
fn hex_decode(s: &String) -> Option<String>
fn encoding_url_unreserved(b: Int) -> Bool
fn url_encode_bytes(bytes: &List<Int>) -> Option<String>
fn url_encode(s: &String) -> String
fn url_decode_bytes(s: &String) -> Option<List<Int> >
fn url_decode(s: &String) -> Option<String>
fn base64_url_encode(s: &String) -> String
fn base64_url_decode(s: &String) -> Option<String>
fn base64_encode_no_pad(s: &String) -> String
fn base64_decode_no_pad(s: &String) -> Option<String>
fn base64_url_encode_no_pad(s: &String) -> String
fn base64_url_decode_no_pad(s: &String) -> Option<String>
fn base32_encode_bytes(bytes: &List<Int>) -> Option<String>
fn encoding_pow2(n: Int) -> Int
fn base32_encode(s: &String) -> String
fn encoding_b32_value(b: Int) -> Int
fn base32_decode_bytes(s: &String) -> Option<List<Int> >
fn base32_decode(s: &String) -> Option<String>
fn utf8_codepoints(s: &String) -> Option<List<Int> >
fn utf8_is_valid(s: &String) -> Bool
fn utf8_from_codepoints(cps: &List<Int>) -> Option<String>
fn form_url_encode(s: &String) -> String
fn form_url_decode(s: &String) -> Option<String>
fn encoding_rot13(s: &String) -> String
fn encoding_base58_alphabet() -> String
fn base58_encode_bytes(bytes: &List<Int>) -> Option<String>
fn base58_encode(s: &String) -> String
fn base58_decode_bytes(s: &String) -> Option<List<Int>>
fn base58_decode(s: &String) -> Option<String>
fn base32hex_encode_bytes(bytes: &List<Int>) -> Option<String>
fn base32hex_encode(s: &String) -> String
fn encoding_b32hex_value(b: Int) -> Int
fn base32hex_decode_bytes(s: &String) -> Option<List<Int> >
fn base32hex_decode(s: &String) -> Option<String>
fn base64_encode_mime(s: &String) -> String
fn base64_decode_mime(s: &String) -> Option<String>
fn utf8_decode_lossy(s: &String) -> String
fn utf16_encode_units(s: &String) -> Option<List<Int> >
fn utf16_decode_units(units: &List<Int>) -> Option<String>
fn utf16le_encode(s: &String) -> Option<String>
fn utf16be_encode(s: &String) -> Option<String>
fn utf16le_decode(s: &String) -> Option<String>
fn utf16be_decode(s: &String) -> Option<String>
fn encoding_b85_alphabet() -> String
fn base85_encode_bytes(bytes: &List<Int>) -> Option<String>
fn base85_encode(s: &String) -> String
fn encoding_b85_value(b: Int) -> Int
fn base85_decode_bytes(s: &String) -> Option<List<Int> >
fn base85_decode(s: &String) -> Option<String>
fn ascii85_encode_bytes(bytes: &List<Int>) -> Option<String>
fn ascii85_encode(s: &String) -> String
fn ascii85_decode_bytes(s: &String) -> Option<List<Int> >
fn ascii85_decode(s: &String) -> Option<String>
fn quoted_printable_encode(s: &String) -> String
fn quoted_printable_decode(s: &String) -> Option<String>
```
