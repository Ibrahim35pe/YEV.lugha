# `std/qrcode.yev`

YEV standard library: QR Code encoder (ISO/IEC 18004),
written in YEV.

Why: every large ecosystem ships QR generation (qrcode
in Python/JS, ZXing in Java, go-qrcode, segno) because
login codes, payment codes, Wi-Fi sharing and otpauth://
enrolment (std/cat4_auth.yev already builds those URIs)
all need one. YEV had zero QR code in std/, so an app
could build a TOTP enrolment URI but not show it.

Scope: byte mode (UTF-8 text, Arabic included),
versions 1-10 auto-selected, error-correction levels
L/M/Q/H, all 8 masks evaluated with the standard
penalty rules, Reed-Solomon over GF(256). Rendering to
terminal text, SVG and PBM. Decoding is out of scope
(that needs a camera/image pipeline; see std/vision).

Capacity at version 10: 271 bytes (L), 213 (M),
151 (Q), 119 (H). Longer input is an error, never a
silently truncated code.

## Status

**(3) not yet complete in the documents' full sense** — component `encoding`; audit basis: new unit (2026-12-29); named remainders in its header remain. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/qrcode.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/qrcode.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/qrcode.yev (see
// docs/std/qrcode.md). Build and run:
// yevc run examples/std/qrcode.yev
// Expected stdout:
// ok=true
// version=4
// size=33
// svg_len=8429
import "../../std/qrcode.yev";

fn main() -> Int {
    let qr = qr_encode_text(
        &"otpauth://totp/YEV:ibrahim?secret=JBSWY3DPEHPK3PXP&issuer=YEV",
        QR_EC_M
    );
    println("ok=" + to_string(qr.ok));
    println("version=" + to_string(qr.version));
    println("size=" + to_string(qr.size));
    println("svg_len=" + to_string(qr_render_svg(&qr, 4, 4).len()));
    return 0;
}
```

Output:

```output
ok=true
version=4
size=33
svg_len=8429
```

## Types

- `struct QrCode`
- `struct QrBits`
- `struct QrMatrix`

## Constants

`QR_EC_L`, `QR_EC_M`, `QR_EC_Q`, `QR_EC_H`

## Functions

34 top-level functions. Methods on the types above are documented by their declarations in `std/qrcode.yev` and by `yevc doc std/qrcode.yev`.

```text
fn qr_total_codewords(version: Int) -> Int
fn qr_ec_per_block(version: Int, ec_level: Int) -> Int
fn qr_num_blocks(version: Int, ec_level: Int) -> Int
fn qr_data_codewords(version: Int, ec_level: Int) -> Int
fn qr_remainder_bits(version: Int) -> Int
fn qr_alignment_centers(version: Int) -> List<Int>
fn qr_capacity(version: Int, ec_level: Int) -> Int
fn qr_gf_mul(a: Int, b: Int) -> Int
fn qr_rs_generator(degree: Int) -> List<Int>
fn qr_rs_remainder(data: &List<Int>, generator: &List<Int>) -> List<Int>
fn qr_bits_push(bits: & mut QrBits, value: Int, width: Int) -> Unit
fn qr_build_codewords(data: &List<Int>, version: Int, ec_level: Int) -> List<Int>
fn qr_matrix_new(version: Int) -> QrMatrix
fn qr_set(matrix: & mut QrMatrix, x: Int, y: Int, dark: Bool) -> Unit
fn qr_draw_function_patterns(matrix: & mut QrMatrix, version: Int) -> Unit
fn qr_draw_finder(matrix: & mut QrMatrix, cx: Int, cy: Int) -> Unit
fn qr_draw_alignment(matrix: & mut QrMatrix, cx: Int, cy: Int) -> Unit
fn qr_format_bits(ec_level: Int, mask: Int) -> Int
fn qr_draw_format(matrix: & mut QrMatrix, ec_level: Int, mask: Int) -> Unit
fn qr_get_bit(value: Int, index: Int) -> Bool
fn qr_draw_version(matrix: & mut QrMatrix, version: Int) -> Unit
fn qr_mask_bit(mask: Int, x: Int, y: Int) -> Bool
fn qr_place_data(matrix: & mut QrMatrix, codewords: &List<Int>, version: Int, mask: Int) -> Unit
fn qr_penalty(matrix: &QrMatrix) -> Int
fn qr_module_at(matrix: &QrMatrix, line: Int, at: Int, is_row: Bool) -> Int
fn qr_run_penalty(matrix: &QrMatrix, line: Int, is_row: Bool) -> Int
fn qr_finder_like_penalty(matrix: &QrMatrix, line: Int, is_row: Bool) -> Int
fn qr_encode_bytes(data: &List<Int>, ec_level: Int) -> QrCode
fn qr_clone_modules(modules: &List<Int>) -> List<Int>
fn qr_encode_text(text: &String, ec_level: Int) -> QrCode
fn qr_module(qr: &QrCode, x: Int, y: Int) -> Bool
fn qr_render_terminal(qr: &QrCode, quiet: Int) -> String
fn qr_render_svg(qr: &QrCode, scale: Int, quiet: Int) -> String
fn qr_render_pbm(qr: &QrCode, quiet: Int) -> String
```
