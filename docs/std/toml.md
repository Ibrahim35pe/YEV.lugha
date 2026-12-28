# `std/toml.yev`

YEV standard library: TOML parser and serializer (written in YEV).

Implements TOML 1.1 (a superset of 1.0): key/value pairs, dotted keys, [tables],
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
* Integers must fit in Int in toml_parse (tomllib accepts
arbitrary size); closure21-c's toml_parse_with_bigints
keeps overflow integers exactly as TOML_BIGINT.
* Nesting depth is capped at 128.
* Inline tables follow TOML 1.1: newlines, comments and a
trailing comma are allowed between pairs (a key and its
value still sit on one line), as are the 1.1 `\e` / `\xHH`
escapes and optional seconds in times. Python's tomllib
(1.0) rejects those forms.
* The serializer emits a canonical layout (scalars/arrays first,
then sub-tables, then arrays of tables); comments and original
formatting are not preserved.

## Status

**(3) not yet complete in the documents' full sense** — component `toml`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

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
- `struct TomlBigIntDivMod`
- `struct TomlBigIntRatio`
- `struct TomlPowModStream`

## Constants

`TOML_STRING`, `TOML_INTEGER`, `TOML_FLOAT`, `TOML_BOOL`, `TOML_ARRAY`, `TOML_TABLE`, `TOML_DATETIME`, `TOML_BIGINT`

## Functions

167 top-level functions. Methods on the types above are documented by their declarations in `std/toml.yev` and by `yevc doc std/toml.yev`.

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
fn toml_parse_with_bigints(src: &String) -> Result<TomlValue, String>
fn toml_parse_impl(src: &String, allow_bigint: Bool) -> Result<TomlValue, String>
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
fn toml_decimal_mul_add(digits: &String, base: Int, add: Int) -> String
fn toml_digits_to_decimal_string(digits: &String, base: Int, negative: Bool) -> String
fn toml_integer_overflow_digits(p: &mut TomlParser, digits: &String, base: Int, negative: Bool) -> TomlValue
fn toml_bigint_canonical_ok(s: &String) -> Bool
fn toml_bigint(text: &String) -> Option<TomlValue>
fn toml_as_bigint_string(v: &TomlValue) -> Option<String>
fn toml_bigint_fits_int(v: &TomlValue) -> Bool
fn toml_integer_compare(a: &TomlValue, b: &TomlValue) -> Option<Int>
fn toml_bigint_parts(v: &TomlValue) -> Option<String>
fn toml_bigint_from_canonical(text: &String) -> TomlValue
fn toml_mag_strip(digits: &String) -> String
fn toml_mag_cmp(a: &String, b: &String) -> Int
fn toml_mag_add(a: &String, b: &String) -> String
fn toml_mag_sub(a: &String, b: &String) -> String
fn toml_mag_mul(a: &String, b: &String) -> String
fn toml_mag_divmod(a: &String, b: &String) -> List<String>
fn toml_signed_split(text: &String) -> List<String>
fn toml_signed_join(negative: Bool, magnitude: &String) -> String
fn toml_bigint_neg(a: &TomlValue) -> Option<TomlValue>
fn toml_bigint_abs(a: &TomlValue) -> Option<TomlValue>
fn toml_bigint_add(a: &TomlValue, b: &TomlValue) -> Option<TomlValue>
fn toml_bigint_sub(a: &TomlValue, b: &TomlValue) -> Option<TomlValue>
fn toml_bigint_mul(a: &TomlValue, b: &TomlValue) -> Option<TomlValue>
fn toml_bigint_divmod(a: &TomlValue, b: &TomlValue) -> Option<TomlBigIntDivMod>
fn toml_bigint_mod(a: &TomlValue, b: &TomlValue) -> Option<TomlValue>
fn toml_bigint_div(a: &TomlValue, b: &TomlValue) -> Option<TomlValue>
fn toml_bigint_pow(a: &TomlValue, n: Int) -> Option<TomlValue>
fn toml_bigint_gcd(a: &TomlValue, b: &TomlValue) -> Option<TomlValue>
fn toml_bigint_digits_of(v: &TomlValue) -> Int
fn toml_bigint_mul_capped(a: &TomlValue, b: &TomlValue, max_digits: Int) -> Option<TomlValue>
fn toml_bigint_pow_ext(a: &TomlValue, n: Int, max_digits: Int) -> Option<TomlValue>
fn toml_bigint_pow_big(a: &TomlValue, exponent: &TomlValue, max_digits: Int) -> Option<TomlValue>
fn toml_bigint_one() -> TomlValue
fn toml_bigint_zero_value() -> TomlValue
fn toml_bigint_mod_inverse(a: &TomlValue, modulus: &TomlValue) -> Option<TomlValue>
fn toml_mag_to_bits(magnitude: &String) -> List<Int>
fn toml_mag_mul_small(magnitude: &String, m: Int) -> String
fn toml_mag_add_small(magnitude: &String, add: Int) -> String
fn toml_bigint_bit_length(a: &TomlValue) -> Option<Int>
fn toml_bigint_pow_mod(a: &TomlValue, exponent: &TomlValue, modulus: &TomlValue) -> Option<TomlValue>
fn toml_bigint_pow_mod_int(a: &TomlValue, n: Int, modulus: &TomlValue) -> Option<TomlValue>
fn toml_bigint_shl_ext(a: &TomlValue, n: Int, max_digits: Int) -> Option<TomlValue>
fn toml_bigint_shl(a: &TomlValue, n: Int) -> Option<TomlValue>
fn toml_bigint_shr(a: &TomlValue, n: Int) -> Option<TomlValue>
fn toml_bigint_shl_big(a: &TomlValue, count: &TomlValue, max_digits: Int) -> Option<TomlValue>
fn toml_bigint_shr_big(a: &TomlValue, count: &TomlValue) -> Option<TomlValue>
fn toml_bigint_twos_bits(text: &String, width: Int) -> List<Int>
fn toml_bigint_from_twos_bits(bits: &List<Int>) -> TomlValue
fn toml_bigint_bitwise(a: &TomlValue, b: &TomlValue, op: Int) -> Option<TomlValue>
fn toml_bigint_and(a: &TomlValue, b: &TomlValue) -> Option<TomlValue>
fn toml_bigint_or(a: &TomlValue, b: &TomlValue) -> Option<TomlValue>
fn toml_bigint_xor(a: &TomlValue, b: &TomlValue) -> Option<TomlValue>
fn toml_bigint_not(a: &TomlValue) -> Option<TomlValue>
fn toml_bigint_lcm(a: &TomlValue, b: &TomlValue) -> Option<TomlValue>
fn toml_bigint_isqrt(a: &TomlValue) -> Option<TomlValue>
fn toml_bigint_factorial_ext(n: Int, max_digits: Int) -> Option<TomlValue>
fn toml_bigint_to_string_base(a: &TomlValue, base: Int) -> Option<String>
fn toml_bigint_from_string_base(text: &String, base: Int) -> Option<TomlValue>
fn toml_bigint_bit_count(a: &TomlValue) -> Option<Int>
fn toml_bigint_is_integer(a: &TomlValue) -> Bool
fn toml_bigint_real(a: &TomlValue) -> Option<TomlValue>
fn toml_bigint_conjugate(a: &TomlValue) -> Option<TomlValue>
fn toml_bigint_numerator(a: &TomlValue) -> Option<TomlValue>
fn toml_bigint_imag(a: &TomlValue) -> Option<TomlValue>
fn toml_bigint_denominator(a: &TomlValue) -> Option<TomlValue>
fn toml_bigint_as_integer_ratio(a: &TomlValue) -> Option<TomlBigIntRatio>
fn toml_bigint_byte_order_ok(order: &String) -> Bool
fn toml_bigint_to_bytes_ext(a: &TomlValue, length: Int, order: &String, signed: Bool, max_bytes: Int) -> Option<List<Int>>
fn toml_bigint_to_bytes(a: &TomlValue, length: Int, order: &String, signed: Bool) -> Option<List<Int>>
fn toml_bigint_to_bytes_minimal(a: &TomlValue, order: &String, signed: Bool) -> Option<List<Int>>
fn toml_bigint_from_bytes_ext(bytes: &List<Int>, order: &String, signed: Bool, max_bytes: Int) -> Option<TomlValue>
fn toml_bigint_from_bytes(bytes: &List<Int>, order: &String, signed: Bool) -> Option<TomlValue>
fn toml_bigint_to_byte_string_ext(a: &TomlValue, length: Int, order: &String, signed: Bool, max_bytes: Int) -> Option<String>
fn toml_bigint_to_byte_string(a: &TomlValue, length: Int, order: &String, signed: Bool) -> Option<String>
fn toml_bigint_from_byte_string_ext(text: &String, order: &String, signed: Bool, max_bytes: Int) -> Option<TomlValue>
fn toml_bigint_from_byte_string(text: &String, order: &String, signed: Bool) -> Option<TomlValue>
fn toml_bigint_digit_cap_ok(max_digits: Int) -> Bool
fn toml_bigint_mul_ext(a: &TomlValue, b: &TomlValue, max_digits: Int) -> Option<TomlValue>
fn toml_bigint_pow_capped(a: &TomlValue, n: Int, max_digits: Int) -> Option<TomlValue>
fn toml_bigint_pow_big_capped(a: &TomlValue, exponent: &TomlValue, max_digits: Int) -> Option<TomlValue>
fn toml_bigint_shl_capped(a: &TomlValue, n: Int, max_digits: Int) -> Option<TomlValue>
fn toml_bigint_shl_big_capped(a: &TomlValue, count: &TomlValue, max_digits: Int) -> Option<TomlValue>
fn toml_bigint_factorial_capped(n: Int, max_digits: Int) -> Option<TomlValue>
fn toml_bigint_factorial(n: Int) -> Option<TomlValue>
fn toml_bigint_mul_mod(a: &TomlValue, b: &TomlValue, modulus: &TomlValue) -> Option<TomlValue>
fn toml_bigint_pow_mod_ext(a: &TomlValue, exponent: &TomlValue, modulus: &TomlValue, max_exp_digits: Int) -> Option<TomlValue>
fn toml_bigint_step_cap_ok(max_steps: Int) -> Bool
fn toml_bigint_gcd_ext(a: &TomlValue, b: &TomlValue, max_steps: Int) -> Option<TomlValue>
fn toml_bigint_lcm_ext(a: &TomlValue, b: &TomlValue, max_steps: Int) -> Option<TomlValue>
fn toml_bigint_mod_inverse_ext(a: &TomlValue, modulus: &TomlValue, max_steps: Int) -> Option<TomlValue>
fn toml_bigint_isqrt_ext(a: &TomlValue, max_steps: Int) -> Option<TomlValue>
fn toml_bigint_canonical(text: &String) -> Option<TomlValue>
fn toml_bigint_pow_mod_stream_new(a: &TomlValue, negative_exponent: Bool, modulus: &TomlValue) -> Option<TomlPowModStream>
fn toml_bigint_pow_mod_stream_update( stream: &mut TomlPowModStream, chunk: &String) -> Bool
fn toml_bigint_pow_mod_stream_finish( stream: &TomlPowModStream) -> Option<TomlValue>
fn toml_bigint_pow_mod_text(a: &TomlValue, exponent_text: &String, modulus: &TomlValue) -> Option<TomlValue>
fn toml_bigint_pow_mod_capped(a: &TomlValue, exponent: &TomlValue, modulus: &TomlValue, max_exp_digits: Int) -> Option<TomlValue>
fn toml_bigint_from_bytes_unbounded(bytes: &List<Int>, order: &String, signed: Bool) -> Option<TomlValue>
fn toml_bigint_from_byte_string_unbounded( text: &String, order: &String, signed: Bool) -> Option<TomlValue>
fn toml_bigint_to_bytes_minimal_unbounded( a: &TomlValue, order: &String, signed: Bool) -> Option<List<Int>>
```
