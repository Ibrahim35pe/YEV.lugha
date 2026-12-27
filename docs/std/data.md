# `std/data.yev`

YEV standard library: yev.data / yev.json (spec chapter 20.8,
written in YEV).

The catalog surface, with the signatures this language can
actually give it (generics are monomorphised and checked
generically, so encode/decode/validate/serialize are bounded
by the DataEncode/DataDecode traits; `@derive(Serialize)` and
`@derive(Deserialize)` generate those impls for a struct, enum
or plain class -- see docs/closure-data.md):

parseJson(text)            -> Result<Json, String>
stringifyJson(value)       -> Result<String, String>
encode<T>(value)           -> Result<List<Int>, String>  (bytes)
decode<T>(bytes)           -> Result<T, String>
validate<T>(value, schema) -> Result<(), String>
parseCsv(text)             -> Result<List<List<String>>, String>
writeCsv(rows)             -> Result<String, String>
parseXml(text)             -> Result<XmlNode, String>
serialize<T>(value, format)-> Result<String, String>
deserialize<T>(text, format) -> Result<T, String>  (symmetric add)

encode/serialize/validate take ownership of the value (the
spec writes them by value; a borrowed value cannot yield its
non-Copy Option/enum payloads in this language). Clone first
when the value is needed afterwards.

Extra-field policy (the spec's one normative sentence for this
chapter: reject non-conforming data instead of silently
dropping fields, with a clear policy for extra fields):
* Typed decoding (@derive(Deserialize), decode, deserialize)
REJECTS unknown fields, missing required fields, wrong
types and duplicate keys. An Option field may be absent or
null; every other field must be present.
* Schema validation rejects extra object fields unless the
schema explicitly opts in with data_schema_extra_allow.
* The encode envelope and exported schemas are likewise
strict: unknown envelope/schema fields are an Err.
Nothing in this unit drops, truncates or coerces silently:
numbers keep exact integer text, NaN/Infinity cannot be
stringified, invalid UTF-8 and NUL bytes are rejected, and
untrusted input is bounded by DATA_MAX_BYTES / DATA_MAX_DEPTH
(mobile spec 4.5: explicit versioned schemas, size and depth
limits, safe handling of untrusted data).

Effect / errors / cost / permissions (spec chapter 20 general
rule, for every function in this unit): all functions are pure
(no I/O, no network, no ambient state), need no permissions,
and report failure as Result::Err(String) with a path or line
where one exists -- they never panic on bad input. Cost is
linear in the input/output size except object key lookup and
duplicate checks, which are linear in the number of keys of
that object (so a flat object with k keys costs O(k^2) worst
case), and schema validation, which is linear in the value
size times the schema size along each path.

## Status

**(1) complete in full here** — component `data/json`; audit basis: closure16-d ch.20 (1); closure-data.md. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/data.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/data.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/data.yev (see docs/std/data.md).
// Build and run: yevc run examples/std/data.yev
// Expected stdout:
// json={"name":"yev","version":1}
import "../../std/data.yev";

fn main() -> Int {
    match parseJson(&"{\"name\": \"yev\", \"version\": 1}") {
        Ok(value) => {
            match stringifyJson(&value) {
                Ok(text) => println("json=" + text),
                Err(e) => println("error=" + e),
            };
        },
        Err(e) => println("error=" + e),
    };
    return 0;
}
```

Output:

```output
json={"name":"yev","version":1}
```

## Types

- `struct DataField`
- `struct DataSchema`
- `trait DataEncode`
- `trait DataDecode`

## Constants

`DATA_MAX_BYTES`, `DATA_MAX_DEPTH`, `DATA_ENVELOPE_VERSION`, `DATA_SCHEMA_FORMAT`, `DATA_ANY`, `DATA_NULL`, `DATA_BOOL`, `DATA_INT`, `DATA_FLOAT`, `DATA_STRING`, `DATA_ARRAY`, `DATA_OBJECT`, `DATA_OPTION`, `DATA_TUPLE`, `DATA_ENUM`, `DATA_EXTRA_REJECT`, `DATA_EXTRA_ALLOW`

## Functions

80 top-level functions. Methods on the types above are documented by their declarations in `std/data.yev` and by `yevc doc std/data.yev`.

```text
fn data_schema_blank(kind: Int) -> DataSchema
fn data_schema_any() -> DataSchema
fn data_schema_null() -> DataSchema
fn data_schema_bool() -> DataSchema
fn data_schema_int() -> DataSchema
fn data_schema_float() -> DataSchema
fn data_schema_string() -> DataSchema
fn data_schema_array(item: DataSchema) -> DataSchema
fn data_schema_option(inner: DataSchema) -> DataSchema
fn data_schema_object(name: &String, version: Int) -> DataSchema
fn data_schema_clone(schema: &DataSchema) -> DataSchema
fn data_schema_field(schema: &DataSchema, name: &String, field_schema: DataSchema, required: Bool) -> DataSchema
fn data_schema_extra_allow(schema: &DataSchema) -> DataSchema
fn data_schema_range(schema: &DataSchema, min_value: Float, max_value: Float) -> DataSchema
fn data_schema_length(schema: &DataSchema, min_len: Int, max_len: Int) -> DataSchema
fn data_schema_allowed(schema: &DataSchema, values: &List<String>) -> DataSchema
fn data_kind_name(kind: Int) -> String
fn data_json_kind_name(j: &Json) -> String
fn data_schema_check(schema: &DataSchema) -> Result<(), String>
fn data_codepoint_len(s: &String) -> Int
fn data_check_length(schema: &DataSchema, len: Int, path: &String, errors: &mut List<String>) -> Unit
fn data_check_range(schema: &DataSchema, value: Float, path: &String, errors: &mut List<String>) -> Unit
fn data_validate_into(value: &Json, schema: &DataSchema, path: &String, errors: &mut List<String>) -> Unit
fn data_validate_all(value: &Json, schema: &DataSchema) -> List<String>
fn data_validate(value: &Json, schema: &DataSchema) -> Result<Json, String>
fn data_schema_to_json(schema: &DataSchema) -> Json
fn data_schema_kind_from_name(name: &String) -> Int
fn data_strict_keys(value: &Json, allowed: &List<String>, required: &List<String>, what: &String) -> Result<(), String>
fn data_schema_from_json(value: &Json) -> Result<DataSchema, String>
fn data_encode_int(value: Int) -> Result<Json, String>
fn data_encode_float(value: Float) -> Result<Json, String>
fn data_encode_bool(value: Bool) -> Result<Json, String>
fn data_encode_string(value: String) -> Result<Json, String>
fn data_encode_char(value: Char) -> Result<Json, String>
fn data_decode_int(value: &Json) -> Result<Int, String>
fn data_decode_int_range(value: &Json, lo: Int, hi: Int) -> Result<Int, String>
fn data_decode_float(value: &Json) -> Result<Float, String>
fn data_decode_bool(value: &Json) -> Result<Bool, String>
fn data_decode_string(value: &Json) -> Result<String, String>
fn data_decode_char(value: &Json) -> Result<Char, String>
fn data_object_check(value: &Json, allowed: &List<String>, type_name: &String) -> Result<(), String>
fn data_required_field(value: &Json, name: &String, type_name: &String) -> Result<Json, String>
fn data_optional_field(value: &Json, name: &String) -> Option<Json>
fn data_array_check(value: &Json, type_name: &String) -> Result<(), String>
fn data_tuple_check(value: &Json, count: Int) -> Result<(), String>
fn data_field_error(name: &String, error: String) -> String
fn data_string_to_bytes(text: &String) -> List<Int>
fn data_bytes_to_string(bytes: &List<Int>) -> Result<String, String>
fn parseJson(text: &String) -> Result<Json, String>
fn stringifyJson(value: &Json) -> Result<String, String>
fn parseCsv(text: &String) -> Result<List<List<String> >, String>
fn writeCsv(rows: &List<List<String> >) -> Result<String, String>
fn parseXml(text: &String) -> Result<XmlNode, String>
fn encode<T: DataEncode>(value: T) -> Result<List<Int>, String>
fn decode<T: DataDecode>(bytes: &List<Int>) -> Result<T, String>
fn validate<T: DataEncode>(value: T, schema: &DataSchema) -> Result<(), String>
fn data_csv_cell_to_json(cell: &String, schema: &DataSchema, where: &String) -> Result<Json, String>
fn data_validate_csv(rows: &List<List<String> >, schema: &DataSchema) -> Result<List<Json>, String>
fn data_csv_cell_from_json(value: &Json, schema: &DataSchema, where: &String) -> Result<String, String>
fn data_write_csv_records(records: &List<Json>, schema: &DataSchema) -> Result<String, String>
fn data_xml_text_ok(s: &String) -> Bool
fn data_json_to_xml(value: &Json) -> Result<XmlNode, String>
fn data_json_to_xml_inner(value: &Json) -> Result<XmlNode, String>
fn data_xml_element_children(node: &XmlNode) -> Result<List<XmlNode>, String>
fn data_xml_scalar_text(node: &XmlNode) -> Result<String, String>
fn data_xml_to_json(node: &XmlNode) -> Result<Json, String>
fn data_json_to_csv_rows(value: &Json) -> Result<List<List<String> >, String>
fn serialize<T: DataEncode>(value: T, format: &String) -> Result<String, String>
fn deserialize<T: DataDecode>(text: &String, format: &String) -> Result<T, String>
fn data_encode_uint64(value: UInt64) -> Result<Json, String>
fn data_decode_uint64(value: &Json) -> Result<UInt64, String>
fn data_decode_float32(value: &Json) -> Result<Float32, String>
fn data_schema_tuple() -> DataSchema
fn data_schema_enum(name: &String, version: Int) -> DataSchema
fn data_schema_unit_variant(schema: &DataSchema, name: &String) -> DataSchema
fn data_schema_variant(schema: &DataSchema, name: &String, payload: DataSchema) -> DataSchema
fn data_decode_unit(value: &Json) -> Result<(), String>
fn data_ok<T>(value: T) -> Result<T, String>
fn data_err<T>(error: String) -> Result<T, String>
fn data_json_array_reversed(value: Json) -> Json
```
