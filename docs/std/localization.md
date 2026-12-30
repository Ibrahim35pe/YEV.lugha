# `std/localization.yev`

YEV localization engine (yev.localization, spec 20.16 +
chapter 18 Localization Engine + 24.4): message catalogs with
locale fallback, named/indexed placeholders, ICU MessageFormat
(plural/select/selectordinal/offset/number/date), CLDR plural
categories (cardinal integer and fractional, ordinal), locale
number/decimal/percent/currency/compact formatting and parsing,
date/time formatting with month/weekday names, relative time,
list formatting, locale negotiation, text direction, the full
UAX #9 bidirectional algorithm, Hijri (Umm al-Qura and tabular)
and Persian calendars, gender selection, catalog import/export
and validation, pseudo-localization, and the current locale.

Locale data is embedded CLDR data (std/locdata.yev, generated
from ICU by scripts/gen_locdata.py) for 105 supported locales:
94 languages plus regional overrides. Tags are BCP-47:
"ar", "ar-EG", "zh-Hans-CN", "ar-EG-u-nu-latn" (underscores
also accepted). Lookup falls back ar-EG -> ar -> default locale
-> the key itself, so a missing translation is visible, never a
crash. Plural entries live under key + "." + category, e.g.
"files.few"; {count} inside them is replaced by the formatted
number. Arabic plural rules follow CLDR: 0 zero, 1 one, 2 two,
n%100 in 3..10 few, n%100 in 11..99 many, else other.

Arabic text shaping (contextual presentation forms and
lam-alef ligatures) lives in the renderer, std/gfx.yev
(gfx_arabic_shape), and accessible labels / announcements in
std/accessibility.yev; this unit provides direction, bidi
levels/visual order, isolates and mirroring for mixed text.

Effects/errors/cost/permissions (chapter 20 preamble): every
function here is pure computation over its arguments and the
embedded data -- no I/O, no permissions -- except
loc_current_locale, which reads the LC_ALL/LC_MESSAGES/LANG
environment variables. Invalid input is reported by value
(Option::None, "", or the key itself), never by trapping.
Cost is linear in the text length plus one embedded-record
lookup per call.

## Status

**(1) complete in full here** — component `localization`; audit basis: closure16-d ch.20 (1); closure-localization.md. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/localization.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/localization.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/localization.yev (see docs/std/localization.md).
// Build and run: yevc run examples/std/localization.yev
// Expected stdout:
// arabic_rtl=true
// english_rtl=false
// contains_rtl=true
import "../../std/localization.yev";

fn main() -> Int {
    println("arabic_rtl=" + to_string(loc_is_rtl_locale(&"ar-EG")));
    println("english_rtl=" + to_string(loc_is_rtl_locale(&"en-US")));
    println("contains_rtl=" + to_string(loc_contains_rtl(&"hello ا")));
    return 0;
}
```

Output:

```output
arabic_rtl=true
english_rtl=false
contains_rtl=true
```

## Types

- `struct LocCatalog`
- `struct LocLocale`
- `struct LocMfParser`

## Constants

`LOC_DIR_LTR`, `LOC_DIR_RTL`, `LOC_PLURAL_ZERO`, `LOC_PLURAL_ONE`, `LOC_PLURAL_TWO`, `LOC_PLURAL_FEW`, `LOC_PLURAL_MANY`, `LOC_PLURAL_OTHER`, `LOC_BIDI_L`, `LOC_BIDI_R`, `LOC_BIDI_AL`, `LOC_BIDI_EN`, `LOC_BIDI_AN`, `LOC_BIDI_ES`, `LOC_BIDI_ET`, `LOC_BIDI_CS`, `LOC_BIDI_NSM`, `LOC_BIDI_B`, `LOC_BIDI_S`, `LOC_BIDI_WS`, `LOC_BIDI_ON`, `LOC_BIDI_LRE`, `LOC_BIDI_RLE`, `LOC_BIDI_LRO`, `LOC_BIDI_RLO`, `LOC_BIDI_PDF`, `LOC_BIDI_LRI`, `LOC_BIDI_RLI`, `LOC_BIDI_FSI`, `LOC_BIDI_PDI`, `LOC_BIDI_BN`, `LOC_DATE_ISO`, `LOC_DATE_LONG`, `LOC_DATE_MEDIUM`, `LOC_DATE_SHORT`, `LOC_DATE_FULL`, `LOC_TIME_SHORT`, `LOC_TIME_MEDIUM`, `LOC_GENDER_OTHER`, `LOC_GENDER_FEMALE`, `LOC_GENDER_MALE`

## Functions

188 top-level functions. Methods on the types above are documented by their declarations in `std/localization.yev` and by `yevc doc std/localization.yev`.

```text
fn loc_utf8_decode(s: &String) -> List<Int>
fn loc_is_continuation(b: Int) -> Bool
fn loc_utf8_encode_one(cp: Int) -> String
fn loc_join_pieces(parts: List<String>) -> String
fn loc_utf8_encode(codepoints: &List<Int>) -> String
fn loc_codepoint_count(s: &String) -> Int
fn loc_is_arabic_codepoint(cp: Int) -> Bool
fn loc_char_direction(cp: Int) -> Int
fn loc_first_strong_direction(s: &String) -> Int
fn loc_contains_rtl(s: &String) -> Bool
fn loc_wrap_isolate(s: &String) -> String
fn loc_add_direction_mark(s: &String, rtl: Bool) -> String
fn loc_mirror_brackets(s: &String) -> String
fn loc_visual_order(s: &String, base_rtl: Bool) -> String
fn loc_language_of(locale: &String) -> String
fn loc_subtags(locale: &String) -> List<String>
fn loc_is_alpha(s: &String) -> Bool
fn loc_is_digit_str(s: &String) -> Bool
fn loc_script_of(locale: &String) -> String
fn loc_title(s: &String) -> String
fn loc_region_of(locale: &String) -> String
fn loc_is_valid_tag(locale: &String) -> Bool
fn loc_lower(s: &String) -> String
fn loc_upper(s: &String) -> String
fn loc_is_rtl_locale(locale: &String) -> Bool
fn loc_direction(locale: &String) -> Int
fn loc_split_on(s: &String, sep: Int) -> List<String>
fn loc_parse_small_int(s: &String) -> Int
fn loc_numbering_digit_base(system: &String) -> Int
fn loc_tag_parts(locale: &String) -> (String, String, String)
fn loc_locale_parse(locale: &String) -> LocLocale
fn loc_is_supported(locale: &String) -> Bool
fn loc_resolve_locale(locale: &String) -> String
fn loc_supported_locales() -> List<String>
fn loc_field(loc: &LocLocale, index: Int) -> String
fn loc_subfield(loc: &LocLocale, index: Int, sub: Int) -> String
fn loc_starts_with(s: &String, prefix: &String) -> Bool
fn loc_ends_with(s: &String, suffix: &String) -> Bool
fn loc_byte_slice(s: &String, start: Int, end: Int) -> String
fn loc_apply_pattern(pattern: &String, number: &String, symbol: &String) -> String
fn loc_fallback_chain(locale: &String, default_locale: &String) -> List<String>
fn loc_chain_strip(chain: &mut List<String>, locale: &String) -> Unit
fn loc_normalize_tag(locale: &String) -> String
fn loc_chain_push(chain: &mut List<String>, tag: &String) -> Unit
fn loc_new(default_locale: &String) -> LocCatalog
fn loc_add(cat: &mut LocCatalog, locale: &String, key: &String, text: &String) -> Unit
fn loc_entry_count(cat: &LocCatalog) -> Int
fn loc_lookup_exact(cat: &LocCatalog, tag: &String, key: &String) -> Option<String>
fn loc_tr(cat: &LocCatalog, locale: &String, key: &String) -> String
fn loc_has(cat: &LocCatalog, locale: &String, key: &String) -> Bool
fn loc_format(template: &String, names: &List<String>, values: &List<String>) -> String
fn loc_tr_args(cat: &LocCatalog, locale: &String, key: &String, names: &List<String>, values: &List<String>) -> String
fn loc_tr_indexed(cat: &LocCatalog, locale: &String, key: &String, values: &List<String>) -> String
fn loc_abs_saturating(n: Int) -> Int
fn loc_int_to_string(n: Int) -> String
fn loc_plural_category(locale: &String, n: Int) -> Int
fn loc_ordinal_category(locale: &String, n: Int) -> Int
fn loc_plural_category_decimal(locale: &String, scaled: Int, scale_digits: Int) -> Int
fn loc_plural_decimal(cat: &LocCatalog, locale: &String, key: &String, scaled: Int, scale_digits: Int) -> String
fn loc_plural_category_name(category: Int) -> String
fn loc_plural(cat: &LocCatalog, locale: &String, key: &String, n: Int) -> String
fn loc_digit_base(locale: &String) -> Int
fn loc_digits(locale: &String, s: &String) -> String
fn loc_digits_base(base: Int, s: &String) -> String
fn loc_digits_to_ascii(s: &String) -> String
fn loc_group_separator(locale: &String) -> String
fn loc_uses_comma_decimal(lang: &String) -> Bool
fn loc_decimal_separator(locale: &String) -> String
fn loc_uses_indian_grouping(locale: &String) -> Bool
fn loc_format_int(locale: &String, n: Int) -> String
fn loc_group_digits(loc: &LocLocale, raw: &String) -> String
fn loc_format_int_data(loc: &LocLocale, n: Int) -> String
fn loc_format_decimal(locale: &String, value: Float, places_in: Int) -> String
fn loc_format_decimal_data(loc: &LocLocale, value: Float, places_in: Int) -> String
fn loc_format_percent(locale: &String, per_mille: Int) -> String
fn loc_format_percent_fraction(locale: &String, fraction: Float, places: Int) -> String
fn loc_format_currency(locale: &String, minor_units: Int, symbol: &String) -> String
fn loc_month_name(locale: &String, month: Int) -> String
fn loc_weekday_name(locale: &String, weekday: Int) -> String
fn loc_weekday_short_name(locale: &String, weekday: Int) -> String
fn loc_weekday_narrow_name(locale: &String, weekday: Int) -> String
fn loc_relative_unit_ar(unit: Int, category: Int) -> String
fn loc_relative_unit_en(unit: Int, count: Int) -> String
fn loc_relative_time(locale: &String, offset_seconds: Int) -> String
fn loc_relative_time_unit(locale: &String, count: Int, unit: Int) -> String
fn loc_relative_now(locale: &String) -> String
fn loc_relative_day_word(locale: &String, offset_days: Int) -> String
fn loc_format_list(locale: &String, items: &List<String>) -> String
fn loc_list_template(template: &String, items: &List<String>) -> String
fn loc_format_list_cldr(locale: &String, items: &List<String>) -> String
fn loc_bidi_class(cp: Int) -> Int
fn loc_bidi_class_name(cls: Int) -> String
fn loc_bidi_base_level(s: &String) -> Int
fn loc_bidi_fsi_strong(cps: &List<Int>, from: Int) -> Int
fn loc_bidi_least_greater(level: Int, odd: Bool) -> Int
fn loc_bidi_is_strong(cls: Int) -> Bool
fn loc_bidi_resolve(cps: &List<Int>, base_level: Int) -> List<Int>
fn loc_bidi_bracket_pair(cp: Int) -> Int
fn loc_bidi_is_close_bracket(cp: Int) -> Bool
fn loc_bidi_brackets(cps: &List<Int>, idx: &List<Int>, types: &mut List<Int>, embedding_dir: Int) -> Unit
fn loc_bidi_levels(s: &String, base_rtl: Bool) -> List<Int>
fn loc_bidi_levels_auto(s: &String) -> List<Int>
fn loc_bidi_mirror(cp: Int) -> Int
fn loc_bidi_visual(s: &String, base_rtl: Bool) -> String
fn loc_bidi_visual_auto(s: &String) -> String
fn loc_currency_exponent(code: &String) -> Int
fn loc_currency_is_known(code: &String) -> Bool
fn loc_currency_symbol(code: &String) -> String
fn loc_format_currency_code(locale: &String, minor_units: Int, code: &String) -> String
fn loc_format_compact(locale: &String, n: Int) -> String
fn loc_compact_render(loc: &LocLocale, locale: &String, magnitude: Int, coeff: Float, places: Int, base_index: Int, negative: Bool) -> String
fn loc_is_space_cp(cp: Int) -> Bool
fn loc_parse_decimal(locale: &String, text: &String) -> Option<Float>
fn loc_parse_int(locale: &String, text: &String) -> Option<Int>
fn loc_trim_spaces(s: &String) -> String
fn loc_q_milli(params: &String) -> Int
fn loc_negotiate(available: &List<String>, accept_language: &String, default_locale: &String) -> String
fn loc_negotiate_default(available: &List<String>, default_locale: &String) -> String
fn loc_remove(cat: &mut LocCatalog, locale: &String, key: &String) -> Bool
fn loc_catalog_locales(cat: &LocCatalog) -> List<String>
fn loc_catalog_keys(cat: &LocCatalog, locale: &String) -> List<String>
fn loc_missing_keys(cat: &LocCatalog, locale: &String, reference_locale: &String) -> List<String>
fn loc_coverage_milli(cat: &LocCatalog, locale: &String, reference_locale: &String) -> Int
fn loc_mf_lookup(parser: &LocMfParser, name: &String) -> Option<String>
fn loc_mf_skip_spaces(parser: &mut LocMfParser) -> Unit
fn loc_mf_read_word(parser: &mut LocMfParser) -> String
fn loc_mf_parse_message(parser: &mut LocMfParser, stop_at_brace: Bool, pound: &String, has_pound: Bool) -> String
fn loc_mf_parse_argument(parser: &mut LocMfParser, pound: &String, has_pound: Bool) -> String
fn loc_mf_parse_scaled(text: &String) -> Option<(Int, Int)>
fn loc_mf_pound_text(locale: &String, scaled: Int, scale_digits: Int, offset: Int) -> String
fn loc_mf_format_typed(locale: &String, kind: &String, style: &String, raw_value: &String) -> String
fn loc_message_format(locale: &String, template: &String, names: &List<String>, values: &List<String>) -> String
fn loc_tr_message(cat: &LocCatalog, locale: &String, key: &String, names: &List<String>, values: &List<String>) -> String
fn loc_is_leap_year(year: Int) -> Bool
fn loc_days_in_month(year: Int, month: Int) -> Int
fn loc_is_valid_date(year: Int, month: Int, day: Int) -> Bool
fn loc_weekday_of_date(year: Int, month: Int, day: Int) -> Int
fn loc_month_short_name(locale: &String, month: Int) -> String
fn loc_pad2(n: Int) -> String
fn loc_pad4(n: Int) -> String
fn loc_format_date(locale: &String, year: Int, month: Int, day: Int, style: Int) -> String
fn loc_render_date(loc: &LocLocale, pattern: &String, year: Int, month: Int, day: Int) -> String
fn loc_format_time(locale: &String, hour: Int, minute: Int, second: Int, style: Int) -> String
fn loc_format_datetime(locale: &String, year: Int, month: Int, day: Int, hour: Int, minute: Int, second: Int, date_style: Int, time_style: Int) -> String
fn loc_days_from_civil(year: Int, month: Int, day: Int) -> Int
fn loc_civil_from_days(z_in: Int) -> (Int, Int, Int)
fn loc_hijri_umalqura_month_length(year: Int, month: Int) -> Int
fn loc_hijri_tabular_month_length(year: Int, month: Int) -> Int
fn loc_hijri_month_length(year: Int, month: Int, umalqura: Bool) -> Int
fn loc_is_valid_hijri_date(year: Int, month: Int, day: Int, umalqura: Bool) -> Bool
fn loc_hijri_to_epoch_day(year: Int, month: Int, day: Int, umalqura: Bool) -> Int
fn loc_epoch_day_to_hijri(epoch_day: Int, umalqura: Bool) -> (Int, Int, Int)
fn loc_gregorian_to_hijri(year: Int, month: Int, day: Int, umalqura: Bool) -> (Int, Int, Int)
fn loc_hijri_to_gregorian(year: Int, month: Int, day: Int, umalqura: Bool) -> (Int, Int, Int)
fn loc_hijri_month_name(language: &String, month: Int) -> String
fn loc_format_hijri_date(locale: &String, year: Int, month: Int, day: Int, style: Int, umalqura: Bool) -> String
fn loc_persian_year_start(year: Int) -> (Int, Int)
fn loc_gregorian_to_persian(year: Int, month: Int, day: Int) -> (Int, Int, Int)
fn loc_persian_to_gregorian(year: Int, month: Int, day: Int) -> (Int, Int, Int)
fn loc_is_valid_persian_date(year: Int, month: Int, day: Int) -> Bool
fn loc_current_locale() -> String
fn loc_parse_posix_locale(value: &String) -> String
fn loc_tr_current(cat: &LocCatalog, key: &String) -> String
fn loc_direction_current() -> Int
fn loc_gender_name(gender: Int) -> String
fn loc_tr_gender(cat: &LocCatalog, locale: &String, key: &String, gender: Int) -> String
fn loc_catalog_export(cat: &LocCatalog, locale: &String) -> String
fn loc_catalog_escape(text: &String) -> String
fn loc_catalog_unescape(text: &String) -> String
fn loc_catalog_import(cat: &mut LocCatalog, locale: &String, text: &String) -> Int
fn loc_template_placeholders(template: &String) -> List<String>
fn loc_catalog_validate(cat: &LocCatalog, reference_locale: &String, locale: &String) -> List<String>
fn loc_has_exact(cat: &LocCatalog, locale: &String, key: &String) -> Bool
fn loc_plural_base_key(key: &String) -> String
fn loc_is_plural_entry_key(key: &String) -> Bool
fn loc_plural_categories(locale: &String) -> List<String>
fn loc_pseudo_localize(text: &String) -> String
fn loc_pseudo_localize_rtl(text: &String) -> String
fn loc_text_expansion_milli(locale: &String) -> Int
fn loc_language_display_name(locale: &String, in_locale: &String) -> String
fn loc_locale_display_name(locale: &String, in_locale: &String) -> String
fn loc_first_day_of_week(locale: &String) -> Int
fn loc_is_weekend(locale: &String, weekday: Int) -> Bool
fn loc_script_of_text(text: &String) -> String
fn loc_script_of_codepoint(cp: Int) -> String
fn loc_font_fallback_chain(text: &String) -> List<String>
fn loc_grapheme_count(text: &String) -> Int
fn loc_contains_emoji(text: &String) -> Bool
```
