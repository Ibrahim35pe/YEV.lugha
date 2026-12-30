# `std/ini.yev`

YEV standard library: INI configuration files (written in YEV).

Semantics follow Python's configparser with its defaults
(strict=True, allow_no_value=False), verified against it in
tests/auto2_std:
* A leading UTF-8 BOM is stripped (closure49-b; the files
Windows editors produce, configparser's utf-8-sig case).
* [section] headers; text after the closing ] is ignored, and
the section name is taken verbatim between the brackets
(so [ a] and [a ] are different sections). Section names are
case-sensitive; option keys are lower-cased (Unicode).
* key = value and key: value; the first delimiter splits, the
value is trimmed, empty values are allowed, a bare key with
no delimiter is an error, and options before any section
header are an error.
* Full-line comments start with ; or # (after indentation).
Inline comments are NOT stripped: "k = v ; x" keeps "; x".
* A line indented more than the previous option line continues
that option's value (joined with \n), even if it looks like
"other = x" or "[section]". Blank lines inside a continued
value become empty lines; comments do not break continuation.
* Duplicate sections and duplicate options are errors, except
[DEFAULT], which may repeat and merge. DEFAULT values are
visible in every section unless overridden there.
* ini_get returns the raw value (configparser with
interpolation=None); ini_get_interpolated applies
configparser's BasicInterpolation: %(name)s references
(looked up in the section, then DEFAULT, recursively) and
%% for a literal percent sign.

Documented limits/differences:
* Keys are lower-cased with full Unicode rules (closure
stage 9); section names and values are byte-preserved UTF-8.
closure21-c adds ini_parse_lenient (configparser
strict=False) and ini_format_with_options.
* Interpolation recursion is capped at depth 10 (configparser
caps at MAX_INTERPOLATION_DEPTH = 10 as well) and a missing
or malformed reference yields None instead of an exception.
* ini_format emits a canonical layout; comments and original
spacing are not preserved. Multi-line values are written as
indented continuation lines, so format/parse round-trips.
* Values containing \r are rejected by ini_set (the parser
treats \r\n and \n as line endings).

## Status

**(3) not yet complete in the documents' full sense** — component `ini`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/ini.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/ini.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/ini.yev (see docs/std/ini.md).
// Build and run: yevc run examples/std/ini.yev
// Expected stdout:
// name=yev
// port=8080
import "../../std/ini.yev";

fn main() -> Int {
    match ini_parse(&"[app]\nname = yev\nport = 8080\n") {
        Ok(config) => {
            println("name=" + ini_get_or(&config, &"app", &"name", &""));
            match ini_get_int(&config, &"app", &"port") {
                Some(port) => println("port=" + to_string(port)),
                None => println("port missing"),
            };
        },
        Err(e) => println("error=" + e),
    };
    return 0;
}
```

Output:

```output
name=yev
port=8080
```

## Types

- `struct Ini`
- `struct IniOptionsDoc`

## Functions

53 top-level functions. Methods on the types above are documented by their declarations in `std/ini.yev` and by `yevc doc std/ini.yev`.

```text
fn ini_join_pieces(parts: &List<String>) -> String
fn ini_is_space(b: Int) -> Bool
fn ini_trim(s: &String) -> String
fn ini_lower(s: &String) -> String
fn ini_int_to_string(n: Int) -> String
fn ini_clone(ini: &Ini) -> Ini
fn ini_new() -> Ini
fn ini_section_index(ini: &Ini, section: &String) -> Int
fn ini_entry_index(ini: &Ini, section_at: Int, key: &String) -> Int
fn ini_name_ok(name: &String, is_section: Bool) -> Bool
fn ini_set(ini: &mut Ini, section: &String, key: &String, value: &String) -> Bool
fn ini_indent_of(line: &String) -> Int
fn ini_parse(s: &String) -> Result<Ini, String>
fn ini_parse_lenient(s: &String) -> Result<Ini, String>
fn ini_parse_impl(s: &String, strict: Bool) -> Result<Ini, String>
fn ini_is_valid(s: &String) -> Bool
fn ini_sections(ini: &Ini) -> List<String>
fn ini_has_section(ini: &Ini, section: &String) -> Bool
fn ini_raw_get(ini: &Ini, section_at: Int, key: &String) -> Option<String>
fn ini_get(ini: &Ini, section: &String, key: &String) -> Option<String>
fn ini_get_or(ini: &Ini, section: &String, key: &String, fallback: &String) -> String
fn ini_has_option(ini: &Ini, section: &String, key: &String) -> Bool
fn ini_options(ini: &Ini, section: &String) -> List<String>
fn ini_defaults(ini: &Ini) -> List<String>
fn ini_entry_count(ini: &Ini) -> Int
fn ini_remove_option(ini: &mut Ini, section: &String, key: &String) -> Bool
fn ini_remove_section(ini: &mut Ini, section: &String) -> Bool
fn ini_codepoint_at(s: &String, i: Int) -> (Int, Int)
fn ini_nd_digit(cp: Int) -> Int
fn ini_is_unicode_space(cp: Int) -> Bool
fn ini_strip_underscores(t: &String) -> Option<String>
fn ini_normalize_number(s: &String) -> Option<String>
fn ini_parse_int_text(s: &String) -> Option<Int>
fn ini_get_int(ini: &Ini, section: &String, key: &String) -> Option<Int>
fn ini_parse_float_text(s: &String) -> Option<Float>
fn ini_get_float(ini: &Ini, section: &String, key: &String) -> Option<Float>
fn ini_get_bool(ini: &Ini, section: &String, key: &String) -> Option<Bool>
fn ini_interpolate(ini: &Ini, section: &String, value: &String, depth: Int) -> Option<String>
fn ini_get_interpolated(ini: &Ini, section: &String, key: &String) -> Option<String>
fn ini_format_section(ini: &Ini, section_at: Int, pieces: &mut List<String>) -> Unit
fn ini_format(ini: &Ini) -> String
fn ini_add_section(ini: &mut Ini, section: &String) -> Bool
fn ini_merge(ini: &mut Ini, other: &Ini) -> Int
fn ini_interpolate_extended(ini: &Ini, section: &String, value: &String, depth: Int) -> Option<String>
fn ini_get_extended(ini: &Ini, section: &String, key: &String) -> Option<String>
fn ini_parse_with_options(src: &String, delimiter: Int, comment: Int, inline_comment: Int, allow_no_value: Bool) -> Option<Ini>
fn ini_format_with_options(ini: &Ini, delimiter: Int, space_around: Bool) -> String
fn ini_options_doc_has_no_value(doc: &IniOptionsDoc, section: &String, key: &String) -> Bool
fn ini_options_doc_get(doc: &IniOptionsDoc, section: &String, key: &String) -> Option<String>
fn ini_parse_with_options_full(src: &String, delimiter: Int, comment: Int, inline_comment: Int, allow_no_value: Bool) -> Option<IniOptionsDoc>
fn ini_format_options_doc(doc: &IniOptionsDoc, delimiter: Int, space_around: Bool) -> String
fn ini_parse_with_options_doc(src: &String, delimiter: Int, comment: Int, inline_comment: Int, allow_no_value: Bool) -> Option<IniOptionsDoc>
fn ini_format_with_options_doc(doc: &IniOptionsDoc, delimiter: Int, space_around: Bool) -> String
```
