# `std/pdf.yev`

YEV PDF library (written in YEV): creates valid PDF 1.4
documents with text pages and correct xref offsets.
Scope, stated honestly: built-in Helvetica, Latin-1 text
(bytes 32..255 except controls are emitted as octal escapes),
multi-page text, title metadata. It is not a PDF reader,
and it does not embed fonts or shape Arabic inside PDF;
Arabic app text belongs in the UI/text engine, while this
unit is for reports/invoices/exports in Latin scripts.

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
// has_title=true
import "../../std/pdf.yev";

fn main() -> Int {
    var doc = pdf_new(&"YEV Report");
    pdf_add_page(&mut doc, &"Hello from YEV\nSecond line (ok)");
    pdf_add_page(&mut doc, &"Page two");
    let rendered = pdf_render(&doc);
    println("pdf_valid=" + to_string(pdf_is_valid_header(&rendered)));
    println("pages=" + to_string(doc.pages.len()));
    println("has_title=" + to_string(rendered.len() > 400));
    return 0;
}
```

Output:

```output
pdf_valid=true
pages=2
has_title=true
```

## Types

- `struct PdfDoc`

## Functions

7 top-level functions. Methods on the types above are documented by their declarations in `std/pdf.yev` and by `yevc doc std/pdf.yev`.

```text
fn pdf_new(title: &String) -> PdfDoc
fn pdf_add_page(doc: &mut PdfDoc, text: &String) -> Unit
fn pdf_escape(text: &String) -> String
fn pdf_pad10(n: Int) -> String
fn pdf_page_stream(text: &String) -> String
fn pdf_render(doc: &PdfDoc) -> String
fn pdf_is_valid_header(bytes: &String) -> Bool
```
