# `std/toml.yev`

YEV standard library: TOML parser and serializer (written in YEV).

Implements TOML 1.0: key/value pairs, dotted keys, [tables],
[[arrays of tables]], basic/literal strings (single- and
multi-line, with \u/\U escapes and line-ending backslash),
integers (decimal/hex/octal/binary, underscores), floats
(exponents, inf, nan), booleans, arrays (nested, comments,
trailing commas), inline tables, and RFC 3339 date/time values.
Redefinition rules are enforced: duplicate keys, redefined tables,
extending inline tables or dotted-key tables with headers, and
mixing static arrays with arrays of tables are all errors, as in
Python's tomllib (the reference for the tests).

Documented limits/differences:
* Date/time values keep their source text (kind TOML_DATETIME)
instead of becoming a structured datetime; the text is
range-validated (month/day incl. leap years, hour/minute/
second, offset).
* Integers must fit in Int (tomllib accepts arbitrary size).
* Nesting depth is capped at 128.
* Inline tables follow TOML 1.0: no newlines between braces
(newlines inside a nested array value are still allowed).
* The serializer emits a canonical layout (scalars/arrays first,
then sub-tables, then arrays of tables); comments and original
formatting are not preserved.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, the example below imports:

```text
import "../../std/toml.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/toml.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/toml.yev (see docs/std/toml.md).
// Build and run: yevc run examples/std/toml.yev
// Expected stdout:
// name = "yev"
// port = 8080
import "../../std/toml.yev";

fn main() -> Int {
    match toml_parse(&"name = \"yev\"\nport = 8080\n") {
        Ok(config) => println(toml_stringify(&config)),
        Err(e) => println("error=" + e),
    };
    return 0;
}
```

Output:

```output
name = "yev"
port = 8080
```

## Types

- `struct TomlValue`
- `struct TomlParser`
- `struct TomlDateTimeParts`

## Constants

`TOML_STRING`, `TOML_INTEGER`, `TOML_FLOAT`, `TOML_BOOL`, `TOML_ARRAY`, `TOML_TABLE`, `TOML_DATETIME`

## Functions

65 top-level functions. Methods on the types above are documented by their declarations in `std/toml.yev` and by `yevc doc std/toml.yev`.

```text
fn toml_make(kind: Int) -> TomlValue
fn toml_string(value: &String) -> TomlValue
fn toml_integer(value: Int) -> TomlValue
fn toml_float(value: Float) -> TomlValue
fn toml_bool(value: Bool) -> TomlValue
fn toml_array() -> TomlValue
fn toml_table() -> TomlValue
fn toml_clone(v: &TomlValue) -> TomlValue
fn toml_kind_name(kind: Int) -> String
fn toml_table_index(v: &TomlValue, key: &String) -> Int
fn toml_table_put(v: &mut TomlValue, key: &String, value: TomlValue) -> Bool
fn toml_array_push(v: &mut TomlValue, value: TomlValue) -> Bool
fn toml_get(v: &TomlValue, key: &String) -> Option<TomlValue>
fn toml_get_path(v: &TomlValue, path: &String) -> Option<TomlValue>
fn toml_keys(v: &TomlValue) -> List<String>
fn toml_as_string(v: &TomlValue) -> Option<String>
fn toml_as_int(v: &TomlValue) -> Option<Int>
fn toml_as_float(v: &TomlValue) -> Option<Float>
fn toml_as_bool(v: &TomlValue) -> Option<Bool>
fn toml_deep_equal(a: &TomlValue, b: &TomlValue) -> Bool
fn toml_parser_new(src: &String) -> TomlParser
fn toml_fail(p: &mut TomlParser, message: &String) -> Unit
fn toml_peek(p: &TomlParser) -> Int
fn toml_peek_at(p: &TomlParser, offset: Int) -> Int
fn toml_skip_ws(p: &mut TomlParser) -> Unit
fn toml_skip_ws_comments_newlines(p: &mut TomlParser) -> Unit
fn toml_expect_line_end(p: &mut TomlParser) -> Unit
fn toml_is_bare_key_byte(b: Int) -> Bool
fn toml_parse_key_segment(p: &mut TomlParser) -> String
fn toml_parse_key(p: &mut TomlParser) -> List<String>
fn toml_hex_value(b: Int) -> Int
fn toml_parse_escape(p: &mut TomlParser) -> String
fn toml_parse_string(p: &mut TomlParser) -> String
fn toml_clean_digits(s: &String, base: Int) -> String
fn toml_digits_value(digits: &String, base: Int, negative: Bool) -> Option<Int>
fn toml_is_leap(year: Int) -> Bool
fn toml_valid_date(year: Int, month: Int, day: Int) -> Bool
fn toml_fixed_int(s: &String, at: Int, count: Int) -> Int
fn toml_datetime_shape_ok(s: &String) -> Bool
fn toml_looks_like_datetime(s: &String) -> Bool
fn toml_parse_bare(p: &mut TomlParser, token: &String) -> TomlValue
fn toml_integer_overflow(p: &mut TomlParser) -> TomlValue
fn toml_parse_value(p: &mut TomlParser) -> TomlValue
fn toml_parse_array(p: &mut TomlParser) -> TomlValue
fn toml_parse_inline_table(p: &mut TomlParser) -> TomlValue
fn toml_insert_dotted(table: TomlValue, keys: &List<String>, idx: Int, value: TomlValue) -> (TomlValue, Bool)
fn toml_insert_at(root: TomlValue, path: &List<String>, idx: Int, keys: &List<String>, value: TomlValue) -> (TomlValue, Bool)
fn toml_define_header(root: TomlValue, path: &List<String>, idx: Int, is_array: Bool) -> (TomlValue, Bool)
fn toml_parse(src: &String) -> Result<TomlValue, String>
fn toml_is_valid(src: &String) -> Bool
fn toml_escape_string(s: &String) -> String
fn toml_format_key(key: &String) -> String
fn toml_format_float(f: Float) -> String
fn toml_format_value(v: &TomlValue) -> String
fn toml_is_array_of_tables(v: &TomlValue) -> Bool
fn toml_stringify_table(v: &TomlValue, path: &String, is_root: Bool) -> String
fn toml_stringify_element(v: &TomlValue, path: &String) -> String
fn toml_stringify(v: &TomlValue) -> String
fn toml_table_remove(v: &mut TomlValue, key: &String) -> Bool
fn toml_len(v: &TomlValue) -> Int
fn toml_array_get(v: &TomlValue, index: Int) -> Option<TomlValue>
fn toml_datetime_parts(text: &String) -> Option<TomlDateTimeParts>
fn toml_datetime_epoch_seconds(text: &String) -> Option<Int>
fn toml_value_valid(v: &TomlValue) -> Bool
fn toml_stringify_checked(v: &TomlValue) -> Option<String>
```
