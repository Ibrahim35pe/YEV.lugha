# `std/text.yev`

YEV standard library: yev.text (spec 20.2, written in YEV).

The catalogued surface (length, contains, startsWith/endsWith,
replace, split, join, trim, toUpper/toLower with locale,
normalize over UnicodeForm, parseInt/parseFloat returning
Result<_, ParseError>, format over Map<String, Any>, graphemes)
is implemented in full at the end of this file over the embedded
Unicode 15.1 tables in text_unicode.yev, together with UAX #29
word/sentence segmentation, full case folding, canonical and
compatibility equivalence, and UCA root (DUCET) collation. The
older byte-based helpers keep their documented semantics.
See docs/closure-text.md for the per-requirement evidence.

## Status

**(1) complete in full here** — component `text`; audit basis: closure16-d ch.20 (1); closure-text.md. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/text.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/text.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/text.yev (see docs/std/text.md).
// Build and run: yevc run examples/std/text.yev
// Expected stdout:
// trimmed=yev
// contains=true
// graphemes=3
// repeat=ababab
import "../../std/text.yev";

fn main() -> Int {
    println("trimmed=" + trim(&"  yev  "));
    println("contains=" + to_string(contains(&"hello yev", &"yev")));
    println("graphemes=" + to_string(grapheme_count(&"abc")));
    println("repeat=" + repeat(&"ab", 3));
    return 0;
}
```

Output:

```output
trimmed=yev
contains=true
graphemes=3
repeat=ababab
```

## Types

- `enum UnicodeForm`
- `struct TextCollationElements`
- `struct TextView`
- `struct ParseError`

## Constants

`PARSE_EMPTY`, `PARSE_INVALID`, `PARSE_OVERFLOW`, `PARSE_TRAILING`

## Functions

226 top-level functions. Methods on the types above are documented by their declarations in `std/text.yev` and by `yevc doc std/text.yev`.

```text
fn text_join_pieces(parts: List<String>) -> String
fn starts_with(s: &String, prefix: &String) -> Bool
fn ends_with(s: &String, suffix: &String) -> Bool
fn text_index_of_from(s: &String, needle: &String, start: Int) -> Int
fn index_of(s: &String, needle: &String) -> Int
fn contains(s: &String, needle: &String) -> Bool
fn repeat(s: &String, times: Int) -> String
fn count_byte(s: &String, b: Int) -> Int
fn text_is_space(b: Int) -> Bool
fn text_decode_codepoint(s: &String, at: Int) -> (Int, Int)
fn text_encode_codepoint(cp: Int) -> String
fn text_safe_byte_slice(s: &String, start: Int, end: Int) -> String
fn text_is_unicode_space(cp: Int) -> Bool
fn trim_start(s: &String) -> String
fn trim_end(s: &String) -> String
fn trim(s: &String) -> String
fn split(s: &String, sep: &String) -> List<String>
fn join(parts: &List<String>, sep: &String) -> String
fn upper(s: &String) -> String
fn lower(s: &String) -> String
fn replace(s: &String, from: &String, to: &String) -> String
fn parse_int(s: &String) -> Option<Int>
fn int_to_string(n: Int) -> String
fn parse_float(s: &String) -> Option<Float>
fn text_is_nan(x: Float) -> Bool
fn float_to_string(x: Float) -> String
fn text_big_trim(a: List<Int>) -> List<Int>
fn text_big_from_int(n: Int) -> List<Int>
fn text_big_from_digits(digits: &String) -> List<Int>
fn text_big_mul_small(a: &List<Int>, m: Int) -> List<Int>
fn text_big_mul_pow(a: &List<Int>, base: Int, chunk: Int, chunk_exp: Int, exp: Int) -> List<Int>
fn text_big_cmp(a: &List<Int>, b: &List<Int>) -> Int
fn text_big_decimal(a: &List<Int>) -> String
fn text_float_decompose(ax: Float) -> (Int, Int)
fn text_float_from_parts(m: Int, k: Int) -> Float
fn text_decimal_cmp(digits: &String, e10: Int, sticky: Bool, p: Int, q: Int) -> Int
fn text_decimal_to_float(digits_in: &String, e10_in: Int, sticky: Bool) -> Float
fn text_float_exact_digits(ax: Float) -> (String, Int)
fn text_digit_list(digits: &String) -> List<Int>
fn text_digit_string(ds: &List<Int>) -> String
fn text_round_digits(digits: &String, dec_exp: Int, p: Int) -> (String, Int, Bool)
fn text_digits_add_one(digits: &String) -> String
fn text_digits_sub_one(digits: &String) -> String
fn text_render_digits(digits_in: &String, dec_exp: Int, negative: Bool) -> String
fn text_float_exact_string(x: Float) -> String
fn float_to_string_exact(x: Float) -> String
fn text_codepoint_len(s: &String, at: Int) -> Int
fn text_codepoint_count(s: &String) -> Int
fn text_padding(need: Int, pad: &String) -> String
fn pad_start(s: &String, width: Int, pad: &String) -> String
fn pad_end(s: &String, width: Int, pad: &String) -> String
fn text_last_index_of(s: &String, needle: &String) -> Int
fn text_count_occurrences(s: &String, needle: &String) -> Int
fn text_split_lines(s: &String) -> List<String>
fn text_is_space_byte(b: Int) -> Bool
fn text_split_whitespace(s: &String) -> List<String>
fn text_word_count(s: &String) -> Int
fn text_upper_byte(b: Int) -> Int
fn text_lower_byte(b: Int) -> Int
fn text_capitalize(s: &String) -> String
fn text_title_case(s: &String) -> String
fn text_title_case_words(s: &String) -> String
fn text_swap_case(s: &String) -> String
fn text_is_digits(s: &String) -> Bool
fn text_is_alpha_str(s: &String) -> Bool
fn text_is_alnum_str(s: &String) -> Bool
fn text_is_lower_str(s: &String) -> Bool
fn text_is_upper_str(s: &String) -> Bool
fn text_strip_prefix(s: &String, prefix: &String) -> Option<String>
fn text_strip_suffix(s: &String, suffix: &String) -> Option<String>
fn text_common_prefix(a: &String, b: &String) -> String
fn text_center(s: &String, width: Int, pad: &String) -> String
fn text_reverse_codepoints(s: &String) -> String
fn text_slice_codepoints(s: &String, start: Int, end: Int) -> String
fn text_truncate_codepoints(s: &String, max_codepoints: Int, ellipsis: &String) -> String
fn text_codepoints(s: &String) -> List<Int>
fn text_levenshtein(a: &String, b: &String) -> Int
fn int_to_string_radix(n: Int, radix: Int) -> Option<String>
fn parse_int_radix(s: &String, radix: Int) -> Option<Int>
fn text_expand_tabs(s: &String, tabsize: Int) -> String
fn text_dedent(s: &String) -> String
fn text_wrap_words(s: &String, width: Int) -> List<String>
fn text_upper_codepoint(cp: Int) -> Int
fn text_lower_codepoint(cp: Int) -> Int
fn text_upper_unicode(s: &String) -> String
fn text_lower_unicode(s: &String) -> String
fn text_partition(s: &String, sep: &String) -> (String, String, String)
fn text_rpartition(s: &String, sep: &String) -> (String, String, String)
fn text_zfill(s: &String, width: Int) -> String
fn text_is_ascii(s: &String) -> Bool
fn text_b85_digit(c: Int) -> Int
fn text_table_byte(table: &String, i: Int) -> Int
fn text_table_u24(table: &String, at: Int) -> Int
fn text_table_u16(table: &String, at: Int) -> Int
fn text_table_records(table: &String, width: Int) -> Int
fn text_table_find(table: &String, width: Int, cp: Int) -> Int
fn text_range_class(table: &String, cp: Int) -> Int
fn text_seq_lookup(index: &String, data: &String, width: Int, cp: Int, out: &mut List<Int>) -> Bool
fn text_to_codepoints(s: &String) -> List<Int>
fn text_from_codepoints(cps: &List<Int>) -> String
fn unicode_form_name(form: UnicodeForm) -> String
fn unicode_form_parse(name: &String) -> Option<UnicodeForm>
fn text_ccc_with(table: &String, cp: Int) -> Int
fn text_decompose_one(index: &String, data: &String, cp: Int, compat: Bool, out: &mut List<Int>) -> Unit
fn text_decomposed(cps: &List<Int>, compat: Bool) -> List<Int>
fn text_composite_with(table: &String, starter: Int, cp: Int) -> Int
fn text_composed(cps: &List<Int>) -> List<Int>
fn text_normalize_cps(cps: &List<Int>, form: UnicodeForm) -> List<Int>
fn normalize(text: &String, form: UnicodeForm) -> String
fn text_is_normalized(text: &String, form: UnicodeForm) -> Bool
fn text_equal_canonical(a: &String, b: &String) -> Bool
fn text_equal_compat(a: &String, b: &String) -> Bool
fn text_locale_language(locale: &String) -> String
fn text_locale_is_turkic(lang: &String) -> Bool
fn text_cased_before(cps: &List<Int>, i: Int, cased: &String, ignorable: &String) -> Bool
fn text_cased_after(cps: &List<Int>, i: Int, cased: &String, ignorable: &String) -> Bool
fn text_is_soft_dotted(cp: Int) -> Bool
fn text_case_map_cps(cps: &List<Int>, mode: Int, lang: &String) -> List<Int>
fn toUpper(text: &String, locale: Option<String>) -> String
fn toLower(text: &String, locale: Option<String>) -> String
fn text_casefold(text: &String) -> String
fn text_casefold_locale(text: &String, locale: Option<String>) -> String
fn text_equal_casefold(a: &String, b: &String) -> Bool
fn text_capitalize_unicode(text: &String, locale: Option<String>) -> String
fn text_codepoint_offsets(s: &String) -> List<Int>
fn text_segments_at(s: &String, boundaries: &List<Int>) -> List<String>
fn text_grapheme_boundaries(s: &String) -> List<Int>
fn graphemes(text: &String) -> List<String>
fn grapheme_count(text: &String) -> Int
fn text_grapheme_at(text: &String, i: Int) -> Option<String>
fn text_slice_graphemes(text: &String, start: Int, end: Int) -> String
fn text_reverse_graphemes(text: &String) -> String
fn text_word_boundaries(s: &String) -> List<Int>
fn text_wb_sig_before(classes: &List<Int>, i: Int) -> Int
fn text_wb_sig_after(classes: &List<Int>, i: Int) -> Int
fn text_wb_ri_run(classes: &List<Int>, p: Int) -> Int
fn words(text: &String) -> List<String>
fn text_titlecase(text: &String, locale: Option<String>) -> String
fn text_sentence_boundaries(s: &String) -> List<Int>
fn text_sb_is_term(cls: Int) -> Bool
fn text_sb_sig_before(classes: &List<Int>, i: Int) -> Int
fn text_sb_aterm_upper_lower(classes: &List<Int>, i: Int) -> Bool
fn text_sb_term_chain(classes: &List<Int>, i: Int, mode: Int) -> Bool
fn text_sb_lookahead_lower(classes: &List<Int>, i: Int) -> Bool
fn sentences(text: &String) -> List<String>
fn text_collation_elements_new() -> TextCollationElements
fn text_collation_push(out: &mut TextCollationElements, primary: Int, secondary: Int, tertiary: Int, variable: Bool) -> Unit
fn text_collation_push_record(data: &String, index: &String, rec: Int, out: &mut TextCollationElements) -> Unit
fn text_collation_implicit(cp: Int, out: &mut TextCollationElements) -> Unit
fn text_collation_first_record(index: &String, cp: Int) -> Int
fn text_collation_match(index: &String, keys: &String, ccc_table: &String, rec: Int, cps: &List<Int>, start: Int) -> List<Int>
fn text_collation_elements_cps(cps: &List<Int>) -> TextCollationElements
fn text_collation_elements(text: &String) -> TextCollationElements
fn text_key_push_weight(bytes: &mut List<Int>, w: Int) -> Unit
fn text_collation_key(text: &String, strength: Int) -> String
fn text_key_compare(a: &String, b: &String) -> Int
fn text_collate_compare(a: &String, b: &String, strength: Int) -> Int
fn text_compare_codepoints(a: &String, b: &String) -> Int
fn length(text: &String) -> Int
fn length_bytes(text: &String) -> Int
fn length_codepoints(text: &String) -> Int
fn length_graphemes(text: &String) -> Int
fn startsWith(text: &String, prefix: &String) -> Bool
fn endsWith(text: &String, suffix: &String) -> Bool
fn text_codepoint_at(text: &String, i: Int) -> Option<Int>
fn text_byte_offset_of_codepoint(text: &String, i: Int) -> Int
fn text_codepoint_index_of_byte(text: &String, at: Int) -> Int
fn text_char_from_codepoint(cp: Int) -> Option<Char>
fn text_char_codepoint(c: Char) -> Int
fn text_view(text: &String, start: Int, end: Int) -> TextView
fn text_view_text(view: &TextView) -> String
fn text_view_length(view: &TextView) -> Int
fn text_all_in_ranges(text: &String, table: &String) -> Bool
fn text_is_alpha_unicode(text: &String) -> Bool
fn text_is_digit_unicode(text: &String) -> Bool
fn text_is_space_unicode(text: &String) -> Bool
fn text_is_lower_unicode(text: &String) -> Bool
fn text_is_upper_unicode(text: &String) -> Bool
fn text_general_category(cp: Int) -> String
fn text_contains_ignore_case(text: &String, part: &String) -> Bool
fn text_starts_with_ignore_case(text: &String, prefix: &String) -> Bool
fn text_ends_with_ignore_case(text: &String, suffix: &String) -> Bool
fn parse_error_name(kind: Int) -> String
fn text_parse_error(kind: Int, position: Int, message: &String) -> ParseError
fn parseInt(text: &String) -> Result<Int, ParseError>
fn parseFloat(text: &String) -> Result<Float, ParseError>
fn text_any_to_string(value: &Any) -> String
fn text_format_pad(rendered: &String, width: Int, align: Int, fill: &String) -> String
fn text_format_fixed(x: Float, precision: Int) -> String
fn text_decimal_parts(s: &String) -> (String, Int, Bool)
fn text_decimal_round_up(digits: &String, cut: Int) -> Bool
fn text_format_value(value: &Any, spec: &String) -> Option<String>
fn text_is_align(b: Int) -> Bool
fn text_format_scientific(x: Float, precision: Int, upper_case: Bool) -> String
fn text_format_general(x: Float, precision: Int, upper_case: Bool) -> String
fn text_format_impl(template: &String, values: &Map<String, Any>, checked: Bool) -> Result<String, ParseError>
fn format(template: &String, values: &Map<String, Any>) -> String
fn text_format_checked(template: &String, values: &Map<String, Any>) -> Result<String, ParseError>
fn text_collation_locale_primary(locale: &String) -> String
fn text_collation_tailored(text: &String, locale: &String) -> String
fn text_collation_key_locale(text: &String, strength: Int, locale: &String) -> String
fn text_collate_compare_locale(a: &String, b: &String, strength: Int, locale: &String) -> Int
fn text_char_count(s: &String) -> Int
fn text_is_valid_utf8(s: &String) -> Bool
fn text_chars(s: &String) -> List<Char>
fn text_char_at(s: &String, i: Int) -> Option<Char>
fn text_first_char(s: &String) -> Option<Char>
fn text_last_char(s: &String) -> Option<Char>
fn text_slice_chars(s: &String, start: Int, end: Int) -> String
fn text_reverse_chars(s: &String) -> String
fn text_char_offsets(s: &String) -> List<Int>
fn text_is_alef(cp: Int) -> Bool
fn text_is_arabic_transparent(cp: Int) -> Bool
fn text_cluster_boundaries(s: &String) -> List<Int>
fn text_clusters(s: &String) -> List<String>
fn text_cluster_count(s: &String) -> Int
fn text_cluster_at(s: &String, i: Int) -> Option<String>
fn text_first_cluster(s: &String) -> Option<String>
fn text_last_cluster(s: &String) -> Option<String>
fn text_norm_slice_index(v: Int, total: Int) -> Int
fn text_slice_clusters(s: &String, start: Int, end: Int) -> String
fn text_reverse_clusters(s: &String) -> String
fn text_byte_offset_of_cluster(s: &String, i: Int) -> Int
fn text_cluster_index_of_byte(s: &String, at: Int) -> Int
fn text_first_grapheme(s: &String) -> Option<String>
fn text_last_grapheme(s: &String) -> Option<String>
```
