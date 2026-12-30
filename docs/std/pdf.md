# `std/pdf.yev`

YEV PDF library (written in YEV): creates valid PDF 1.4
documents with text pages and correct xref offsets.
Scope, stated honestly: built-in Helvetica, Latin-1 text
(bytes 32..255 except controls are emitted as octal escapes),
multi-page text, title metadata (Arabic/non-ASCII titles
are stored as UTF-16BE hex strings and read back exact).
closure70-b adds a reader/probe: structure, page count,
title, xref-table validity, and text extraction from
uncompressed content streams.
closure71-b: extraction now decodes FlateDecode,
ASCII85Decode and ASCIIHexDecode stream filters (in
chain order, with PNG-predictor unfiltering), reads hex
strings as well as literal strings, honours ToUnicode
CMaps (bfchar/bfrange, tracked per font resource), and
pdf_render_compressed writes FlateDecode pages.
closure72-b: LZWDecode (EarlyChange 0 and 1) and
RunLengthDecode join the filter chain, and DecodeParms
predictors cover TIFF predictor 2 plus PNG predictors
for general /Colors and /BitsPerComponent layouts, not
only 1-component 8-bit. It still does not embed fonts
or shape Arabic page text inside PDF, does not
decrypt, and does not parse object streams or xref
streams (their text is skipped, never invented).

## Status

**(3) not yet complete in the documents' full sense** — component `pdf`; audit basis: PDF 1.4 text writer in YEV; reader/embedded fonts/Arabic shaping remain. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/pdf.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/pdf.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/pdf.yev (see docs/std/pdf.md).
// Build and run: yevc run examples/std/pdf.yev
// Expected stdout:
// pdf_valid=true
// pages=2
// title=تقرير YEV
// xref_valid=true
// text=Hello from YEV
// Second line (ok)
// Page two
// compressed_text=Hello from YEV
// Second line (ok)
// Page two
// lzw=hello
// runlength=aaaab
import "../../std/pdf.yev";

fn main() -> Int {
    var doc = pdf_new(&"تقرير YEV");
    pdf_add_page(&mut doc, &"Hello from YEV\nSecond line (ok)");
    pdf_add_page(&mut doc, &"Page two");
    let rendered = pdf_render(&doc);
    let info = pdf_probe(&rendered);
    println("pdf_valid=" + to_string(pdf_is_valid_header(&rendered)));
    println("pages=" + to_string(info.page_count));
    println("title=" + info.title);
    println("xref_valid=" + to_string(info.xref_valid));
    println("text=" + pdf_extract_text(&rendered));
    let packed = pdf_render_compressed(&doc);
    println("compressed_text=" + pdf_extract_text(&packed));
    // LZWDecode codes for "hello" (clear, h, e, l, l, o,
    // end-of-data), 9-bit MSB-first packed.
    let lzw = byte_string(128) + byte_string(26)
        + byte_string(12) + byte_string(166)
        + byte_string(195) + byte_string(97)
        + byte_string(190) + byte_string(2);
    match pdf_lzw_decode(&lzw, 1) {
        Some(text) => println("lzw=" + text),
        None => println("lzw=failed"),
    };
    // RunLengthDecode: repeat 'a' 4 times, copy "b", EOD.
    let rl = byte_string(253) + "a" + byte_string(0)
        + "b" + byte_string(128);
    match pdf_runlength_decode(&rl) {
        Some(text) => println("runlength=" + text),
        None => println("runlength=failed"),
    };
    return 0;
}
```

Output:

```output
pdf_valid=true
pages=2
title=تقرير YEV
xref_valid=true
text=Hello from YEV
Second line (ok)
Page two
compressed_text=Hello from YEV
Second line (ok)
Page two
lzw=hello
runlength=aaaab
```

## Types

- `struct PdfDoc`
- `struct PdfInfo`
- `struct PdfStream`
- `struct PdfCMap`

## Functions

46 top-level functions. Methods on the types above are documented by their declarations in `std/pdf.yev` and by `yevc doc std/pdf.yev`.

```text
fn pdf_new(title: &String) -> PdfDoc
fn pdf_add_page(doc: &mut PdfDoc, text: &String) -> Unit
fn pdf_escape(text: &String) -> String
fn pdf_pad10(n: Int) -> String
fn pdf_page_stream(text: &String) -> String
fn pdf_render(doc: &PdfDoc) -> String
fn pdf_render_compressed(doc: &PdfDoc) -> String
fn pdf_render_mode(doc: &PdfDoc, compress: Bool) -> String
fn pdf_is_valid_header(bytes: &String) -> Bool
fn pdf_find(data: &String, needle: &String, from: Int) -> Int
fn pdf_count_occurrences(data: &String, needle: &String) -> Int
fn pdf_parse_int_at(data: &String, at: Int) -> Int
fn pdf_utf8_encode_cp(cp: Int) -> String
fn pdf_utf8_decode_cps(text: &String) -> List<Int>
fn pdf_hex_digit(v: Int) -> String
fn pdf_title_object(title: &String) -> String
fn pdf_literal_end(data: &String, at: Int) -> Int
fn pdf_unescape(raw: &String) -> String
fn pdf_hex_value(b: Int) -> Int
fn pdf_decode_hex_body(body: &String) -> String
fn pdf_read_title(data: &String) -> String
fn pdf_xref_table_valid(data: &String) -> Bool
fn pdf_probe(data: &String) -> PdfInfo
fn pdf_byte_slice(data: &String, start: Int, end: Int) -> String
fn pdf_obj_id_before(data: &String, at: Int) -> Int
fn pdf_ascii85_decode(data: &String) -> Option<String>
fn pdf_asciihex_decode(data: &String) -> String
fn pdf_unpredict(data: &String, columns: Int) -> Option<String>
fn pdf_join_pieces(parts: &List<String>) -> String
fn pdf_lzw_decode(data: &String, early_change: Int) -> Option<String>
fn pdf_runlength_decode(data: &String) -> Option<String>
fn pdf_unpredict_ex(data: &String, predictor: Int, columns: Int, colors: Int, bits_per_component: Int) -> Option<String>
fn pdf_decode_stream(dict: &String, raw: &String) -> Option<String>
fn pdf_streams(data: &String) -> List<PdfStream>
fn pdf_hex_token_value(body: &String) -> Int
fn pdf_cmap_tokens(body: &String, from: Int, to: Int) -> List<String>
fn pdf_cmap_dst_text(hex: &String, bump: Int) -> String
fn pdf_parse_cmap(obj: Int, body: &String) -> PdfCMap
fn pdf_map_codes(raw: &String, cmap: &PdfCMap) -> String
fn pdf_font_cmaps(data: &String, cmaps: &List<PdfCMap>) -> (List<String>, List<Int>)
fn pdf_copy_ints(xs: &List<Int>) -> List<Int>
fn pdf_copy_strings(xs: &List<String>) -> List<String>
fn pdf_cmap_clone(c: &PdfCMap) -> PdfCMap
fn pdf_pick_cmap(cmaps: &List<PdfCMap>, font_name: &String, names: &List<String>, objs: &List<Int>) -> PdfCMap
fn pdf_extract_content(body: &String, cmaps: &List<PdfCMap>, names: &List<String>, objs: &List<Int>) -> String
fn pdf_extract_text(data: &String) -> String
```
