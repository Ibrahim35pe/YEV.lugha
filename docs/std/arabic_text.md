# `std/arabic_text.yev`

YEV standard library: yev.arabic_text (written in YEV).

Safe Arabic / UTF-8 slicing and measuring, built on
std/text.yev (which already has the full Unicode
machinery: grapheme clusters per UAX #29, codepoint
slicing, normalization, collation). This unit is the
small, total-function surface a UI actually needs:

import "arabic_text.yev";  // path relative to your file

let title = "بِسْمِ ٱللَّهِ ٱلرَّحْمَـٰنِ";
utf8_safe_grapheme_count(&title)          // perceived chars
utf8_safe_slice_graphemes(&title, 0, 5)   // never splits
utf8_safe_truncate_graphemes(&title, 8, &"…")
utf8_safe_display_width(&title)           // terminal cells
arabic_strip_harakat(&title)              // remove vowel marks

Pinned semantics:
* Every function here is total: any Int index
(negative, past the end, start > end) is clamped
or answered with "" / None, never a panic. In
particular nothing here calls String.slice or
byte_at outside a verified boundary -- the raw
byte slice panics mid-character, which is exactly
the crash this unit exists to prevent.
* Grapheme indices count user-perceived characters:
a base letter plus its harakat/shadda is one
grapheme and is never cut apart. Negative grapheme
indices count from the end (Python-style).
* Byte ranges (utf8_safe_slice_bytes) snap inward
to codepoint boundaries, so the result is always
whole characters and never longer than asked.
* Invalid UTF-8 bytes are treated as single units
(the std/text.yev convention) and copied whole;
utf8_safe_is_valid / utf8_safe_sanitize are the
strict check and the U+FFFD repair when wanted.
(std/encoding.yev has the codec-level utf8_*
family; names here are utf8_safe_* to coexist.)
* The arabic_* transforms rebuild the string from
codepoints, so invalid UTF-8 bytes in the input
come back as the corresponding Latin-1 character;
sanitize first when the input is untrusted bytes.
* Display width is terminal cells: combining marks
and joiners are 0, East-Asian wide and emoji are
2, everything else (Arabic letters and digits
included) is 1, control characters and tab are 0.
It is a measuring aid, not a shaping engine: it
does not reorder bidi text or form ligatures.

## Status

**(1) complete in full here** — component `text`; audit basis: safe Arabic/UTF-8 slicing and measuring over std/text.yev; host-tested example (language fix). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/arabic_text.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/arabic_text.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/arabic_text.yev (see docs/std/arabic_text.md).
// Build and run: yevc run examples/std/arabic_text.yev
// Expected stdout:
// graphemes=12
// first=بِسْمِ
// last3=١٢٣
// stripped=بسم ٱلله ١٢٣
// digits=123
// truncated=بِسْمِ ٱ…
import "../../std/arabic_text.yev";

fn main() -> Int {
    let s = "بِسْمِ ٱللَّهِ ١٢٣";
    println("graphemes="
        + to_string(utf8_safe_grapheme_count(&s)));
    println("first=" + utf8_safe_slice_graphemes(&s, 0, 3));
    println("last3=" + utf8_safe_slice_graphemes(&s, 0 - 3, 999));
    println("stripped=" + arabic_strip_harakat(&s));
    println("digits=" + arabic_normalize_digits(&"١٢٣"));
    println("truncated="
        + utf8_safe_truncate_graphemes(&s, 6, &"…"));
    return 0;
}
```

Output:

```output
graphemes=12
first=بِسْمِ
last3=١٢٣
stripped=بسم ٱلله ١٢٣
digits=123
truncated=بِسْمِ ٱ…
```

## Types

- `struct TextMeasure`

## Functions

23 top-level functions. Methods on the types above are documented by their declarations in `std/arabic_text.yev` and by `yevc doc std/arabic_text.yev`.

```text
fn utf8_safe_measure(text: &String) -> TextMeasure
fn utf8_safe_byte_count(text: &String) -> Int
fn utf8_safe_codepoint_count(text: &String) -> Int
fn utf8_safe_grapheme_count(text: &String) -> Int
fn utf8_safe_norm_index(index: Int, count: Int) -> Int
fn utf8_safe_slice_graphemes(text: &String, start: Int, end: Int) -> String
fn utf8_safe_take_graphemes(text: &String, n: Int) -> String
fn utf8_safe_drop_graphemes(text: &String, n: Int) -> String
fn utf8_safe_grapheme_at(text: &String, index: Int) -> Option<String>
fn utf8_safe_slice_bytes(text: &String, start: Int, end: Int) -> String
fn utf8_safe_truncate_graphemes(text: &String, max_graphemes: Int, ellipsis: &String) -> String
fn utf8_safe_is_valid(text: &String) -> Bool
fn utf8_safe_sanitize(text: &String) -> String
fn utf8_safe_codepoint_width(cp: Int) -> Int
fn utf8_safe_display_width(text: &String) -> Int
fn utf8_safe_truncate_width(text: &String, max_width: Int, ellipsis: &String) -> String
fn arabic_is_arabic_codepoint(cp: Int) -> Bool
fn arabic_contains_arabic(text: &String) -> Bool
fn arabic_is_mostly_arabic(text: &String) -> Bool
fn arabic_strip_harakat(text: &String) -> String
fn arabic_strip_tatweel(text: &String) -> String
fn arabic_normalize_digits(text: &String) -> String
fn arabic_to_arabic_digits(text: &String) -> String
```
