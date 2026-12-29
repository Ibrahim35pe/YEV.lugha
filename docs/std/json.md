# `std/json.yev`

YEV data engine: JSON parse / stringify / build / access
(written in YEV).

The flat helpers at the end of this file (json_get_string,
json_get_int, json_get_bool, json_get_float, json_has_key) parse
the document with the full parser below and read a top-level
object key. (They used to search for the literal text "\"key\":",
which matched keys inside strings and nested objects, ignored
escapes, and could not tell a missing key from a wrong type.)

## Status

**(1) complete in full here** — component `data/json`; audit basis: closure16-d ch.20 (1); closure-data.md. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/json.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/json.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/json.yev (see docs/std/json.md).
// Build and run: yevc run examples/std/json.yev
// Expected stdout:
// json={"name":"yev","tags":[1,2]}
// built="hello"
import "../../std/json.yev";

fn main() -> Int {
    match json_parse(&"{\"name\": \"yev\", \"tags\": [1, 2]}") {
        Ok(value) => println("json=" + json_stringify(&value)),
        Err(e) => println("error=" + e),
    };
    println("built=" + json_stringify(&json_string(&"hello")));
    return 0;
}
```

Output:

```output
json={"name":"yev","tags":[1,2]}
built="hello"
```

## Types

- `struct Json`
- `struct JsonParser`

## Constants

`JSON_NULL`, `JSON_BOOL`, `JSON_NUMBER`, `JSON_STRING`, `JSON_ARRAY`, `JSON_OBJECT`

## Functions

118 top-level functions. Methods on the types above are documented by their declarations in `std/json.yev` and by `yevc doc std/json.yev`.

```text
fn json_null() -> Json
fn json_bool(value: Bool) -> Json
fn json_number(value: Float) -> Json
fn json_int(value: Int) -> Json
fn json_bigint(text: &String) -> Option<Json>
fn json_exact_int_text(j: &Json) -> Option<String>
fn json_string(value: &String) -> Json
fn json_array() -> Json
fn json_object() -> Json
fn json_clone(j: &Json) -> Json
fn json_array_push(j: &mut Json, value: Json) -> Unit
fn json_object_put(j: &mut Json, key: &String, value: Json) -> Unit
fn json_kind(j: &Json) -> Int
fn json_is_null(j: &Json) -> Bool
fn json_is_bool(j: &Json) -> Bool
fn json_is_number(j: &Json) -> Bool
fn json_is_string(j: &Json) -> Bool
fn json_is_array(j: &Json) -> Bool
fn json_is_object(j: &Json) -> Bool
fn json_as_bool(j: &Json) -> Option<Bool>
fn json_as_number(j: &Json) -> Option<Float>
fn json_as_string(j: &Json) -> Option<String>
fn json_array_len(j: &Json) -> Int
fn json_array_get(j: &Json, index: Int) -> Option<Json>
fn json_object_len(j: &Json) -> Int
fn json_object_index(j: &Json, key: &String) -> Int
fn json_object_has(j: &Json, key: &String) -> Bool
fn json_object_get(j: &Json, key: &String) -> Option<Json>
fn json_object_keys(j: &Json) -> List<String>
fn json_object_get_string(j: &Json, key: &String) -> Option<String>
fn json_object_get_number(j: &Json, key: &String) -> Option<Float>
fn json_object_get_bool(j: &Json, key: &String) -> Option<Bool>
fn json_byte_string(b: Int) -> String
fn json_codepoint_string(cp: Int) -> String
fn json_int_to_string(n: Int) -> String
fn json_is_nan(x: Float) -> Bool
fn json_float_to_string(x: Float) -> String
fn json_join_pieces(parts: List<String>) -> String
fn json_big_trim(a: List<Int>) -> List<Int>
fn json_big_from_int(n: Int) -> List<Int>
fn json_big_from_digits(digits: &String) -> List<Int>
fn json_big_mul_small(a: &List<Int>, m: Int) -> List<Int>
fn json_big_mul_pow(a: &List<Int>, base: Int, chunk: Int, chunk_exp: Int, exp: Int) -> List<Int>
fn json_big_cmp(a: &List<Int>, b: &List<Int>) -> Int
fn json_big_decimal(a: &List<Int>) -> String
fn json_float_decompose(ax: Float) -> (Int, Int)
fn json_float_from_parts(m: Int, k: Int) -> Float
fn json_decimal_cmp(digits: &String, e10: Int, sticky: Bool, p: Int, q: Int) -> Int
fn json_decimal_to_float(digits_in: &String, e10_in: Int, sticky: Bool) -> Float
fn json_float_exact_digits(ax: Float) -> (String, Int)
fn json_digit_list(digits: &String) -> List<Int>
fn json_digit_string(ds: &List<Int>) -> String
fn json_round_digits(digits: &String, dec_exp: Int, p: Int) -> (String, Int, Bool)
fn json_digits_add_one(digits: &String) -> String
fn json_digits_sub_one(digits: &String) -> String
fn json_render_digits(digits_in: &String, dec_exp: Int, negative: Bool) -> String
fn json_float_exact_string(x: Float) -> String
fn json_escape(s: &String) -> String
fn json_quote(s: &String) -> String
fn json_stringify_into(j: &Json, pieces: &mut List<String>) -> Unit
fn json_stringify(j: &Json) -> String
fn json_parser_peek(p: &mut JsonParser) -> Int
fn json_skip_ws(p: &mut JsonParser) -> Unit
fn json_hex_digit(b: Int) -> Int
fn json_parse_hex4(p: &mut JsonParser) -> Int
fn json_parse_string(p: &mut JsonParser) -> String
fn json_number_value(token: &String) -> Float
fn json_parse_number(p: &mut JsonParser) -> Json
fn json_bytes_eq_at(text: &String, at: Int, needle: &String) -> Bool
fn json_parse_value(p: &mut JsonParser, depth: Int) -> Json
fn json_utf8_valid(s: &String) -> Bool
fn json_parse(s: &String) -> Result<Json, String>
fn json_parse_limited(s: &String, max_bytes: Int, max_depth: Int) -> Result<Json, String>
fn json_validate(s: &String) -> Bool
fn json_flat_root(json: &String) -> Json
fn json_has_key(json: &String, key: &String) -> Bool
fn json_get_string(json: &String, key: &String) -> String
fn json_get_int(json: &String, key: &String) -> Int
fn json_get_bool(json: &String, key: &String) -> Option<Bool>
fn json_get_float(json: &String, key: &String) -> Option<Float>
fn json_deep_equal(a: &Json, b: &Json) -> Bool
fn json_object_remove(j: &mut Json, key: &String) -> Bool
fn json_array_remove(j: &mut Json, index: Int) -> Option<Json>
fn json_array_insert(j: &mut Json, index: Int, value: Json) -> Bool
fn json_merge_patch(target: &Json, patch: &Json) -> Json
fn json_pointer_get(j: &Json, pointer: &String) -> Option<Json>
fn json_depth(j: &Json) -> Int
fn json_node_count(j: &Json) -> Int
fn json_compare_keys(a: &String, b: &String) -> Int
fn json_canonical_into(j: &Json, pieces: &mut List<String>) -> Unit
fn json_canonical(j: &Json) -> String
fn json_indent_text(spaces: Int) -> String
fn json_pretty_into(j: &Json, indent: Int, level: Int, pieces: &mut List<String>) -> Unit
fn json_pretty(j: &Json, indent: Int) -> String
fn json_from_int_list(xs: &List<Int>) -> Json
fn json_to_int_list(j: &Json) -> Option<List<Int> >
fn json_pointer_tokens(pointer: &String) -> Option<List<String>>
fn json_patch_array_index(token: &String, allow_dash: Bool, len: Int) -> Int
fn json_patch_set(node: Json, tokens: &List<String>, idx: Int, value: Json, mode: Int) -> (Json, Bool)
fn json_patch_remove(node: Json, tokens: &List<String>, idx: Int) -> (Json, Json, Bool)
fn json_patch_tokens_prefix(prefix: &List<String>, tokens: &List<String>) -> Bool
fn json_patch_apply(doc: &Json, patch: &Json) -> Option<Json>
fn json_as_int(j: &Json) -> Option<Int>
fn json_object_get_int(j: &Json, key: &String) -> Option<Int>
fn json_pointer_set(j: &Json, pointer: &String, value: Json) -> Option<Json>
fn json_ndjson_parse(text: &String) -> Result<List<Json>, String>
fn json_ndjson_stringify(values: &List<Json>) -> String
fn json_check_serializable(j: &Json, path: &String) -> String
fn json_stringify_checked(j: &Json) -> Result<String, String>
fn json_canonical_checked(j: &Json) -> Result<String, String>
fn json_jcs_utf16_units(s: &String) -> List<Int>
fn json_jcs_compare_keys(a: &String, b: &String) -> Int
fn json_jcs_number(x: Float) -> String
fn json_jcs_quote(s: &String) -> String
fn json_jcs_into(j: &Json, pieces: &mut List<String>) -> Unit
fn json_canonical_jcs(j: &Json) -> String
fn json_jcs_numbers_finite(j: &Json) -> Bool
fn json_canonical_jcs_checked(j: &Json) -> Result<String, String>
```
