# Closure: `yev.data` / `yev.json` (spec chapter 20.8)

Classification (Ibrahim's categories): **(1) complete in full
here.** This component is pure logic — parsers, serializers,
schemas, a typed codec — closable and provable on this machine;
no phone/device proof is part of it, so nothing is deferred to
category (2), and no closable-here remainder is left in
category (3). Chapter 20 as a whole stays partial (other 20.x
libraries are separate components); this pass closes 20.8 only.

Evidence: `scripts/check_closure_data.py` — **122 REF
comparisons** against Python `json`/`csv`/`xml.etree` plus
explicit rejection assertions and an outside-developer trial
(derived `Order` encode/decode with Arabic text and an exact
2^53+1 id, typed CSV sales records, ragged-row rejection).
Regressions: `cargo test` 78/78, `check_deepen8_stdcore.py`
1221 REF, `check_deepen9_stdcore.py` 1022 REF,
`tests/meta/run_meta.py` ALL PASS, `cargo clippy` clean.

## Requirements enumerated from the documents

Chapter 20.8 lists exactly nine functions and one normative
sentence; chapter 20 adds a general rule for every stdlib
function; Mobile Extensions 4.5 adds serialization requirements.

| # | Requirement | Surface | Evidence |
|---|---|---|---|
| 1 | `parseJson(text)` | `parseJson(&String) -> Result<Json, String>` in `std/data.yev`, size/depth capped | REF vs Python `json`, 15 docs + 15 bad docs |
| 2 | `stringifyJson(value)` | `stringifyJson(&Json) -> Result<String, String>`, checked (NaN/Infinity/invalid UTF-8/duplicate keys are Err, never `null`/dropped) | REF + rejection checks |
| 3 | `encode<T>(value)` | `encode<T: DataEncode>(value: T) -> Result<List<Int>, String>`, versioned envelope bytes | derived `User`/`Order` round-trips, envelope tamper checks |
| 4 | `decode<T>(bytes)` | `decode<T: DataDecode>(&List<Int>) -> Result<T, String>`, strict envelope + strict fields | type/version/extra-field tamper rejected |
| 5 | `validate<T>(value, schema)` | `validate<T: DataEncode>(value: T, &DataSchema) -> Result<(), String>`; dynamic `data_validate`/`data_validate_all` for `Json` values | schema ok/extra/missing/range/allowed checks |
| 6 | `parseCsv(text)` | `parseCsv(&String) -> Result<List<List<String>>, String>` | REF vs Python `csv`, 7 docs |
| 7 | `writeCsv(rows)` | `writeCsv(&List<List<String>>) -> Result<String, String>` | REF vs Python `csv.writer`, 11 row sets |
| 8 | `parseXml(text)` | `parseXml(&String) -> Result<XmlNode, String>`, capped | REF vs ElementTree, 4 docs + 8 bad docs |
| 9 | `serialize<T>(value, format)` | `serialize<T: DataEncode>(value: T, &String) -> Result<String, String>` for `"json"`/`"csv"`/`"xml"`; symmetric `deserialize<T>` added | JSON/XML round-trips, CSV rows, unknown format Err |
| 10 | Reject non-conforming data instead of silently dropping fields | duplicate JSON keys Err; extra/missing/wrong-typed fields Err in derived decode and schema validation; ragged typed CSV Err; unknown enum variant Err; envelope/schema unknown fields Err | rejection checks throughout |
| 11 | Clear policy for extra fields | **Reject by default** everywhere (derived decode, schema `DATA_EXTRA_REJECT`, envelope, schema documents, typed CSV header). Opt-in allow exists only where a schema is explicit: `data_schema_extra_allow` | `schema_extra_rejected` + `schema_extra_allowed` |
| 12 | Ch.20: effect/errors/cost/permissions per function | documented in the `std/data.yev` header: pure, no I/O/network/permissions; errors are `Err(String)` with path/line, no panic on bad input; linear cost (object duplicate-key scan is O(k²) worst case for a flat k-key object, stated) | header + behavior checks |
| 13 | Mobile 4.5: explicit versioned schemas | `DataSchema` with name+version; export/import as strict JSON (`"$yev_schema":1`); envelope carries type name + schema version, mismatch is Err | schema round-trip, strict import, version tamper |
| 14 | Mobile 4.5: size/depth limits | catalog parsers cap 16 MiB / depth 200 (`DATA_MAX_BYTES`/`DATA_MAX_DEPTH`); `json_parse_limited`/`csv_parse_limited`/`xml_parse_limited` expose explicit limits; breach is Err, never truncation | limit checks |
| 15 | Mobile 4.5: safe untrusted data | strict UTF-8 (overlong/surrogate/out-of-range rejected) in JSON/CSV/XML; NUL rejected in CSV; XML DTD entities rejected; non-UTF-8 XML encoding declarations rejected instead of mis-decoded; lone surrogates, control chars, trailing garbage rejected | REF bad-doc + byte-level checks |
| 16 | Mobile 4.5: reflection limited/safe | codec is compile-time `@derive(Serialize, Deserialize)`; no runtime reflection is added or needed, so nothing to disable in production builds | derive probes; meta reflection tests unchanged |

## Design decisions (judged against the catalog)

- **Typed surface.** Generic bodies are checked generically in
  YEV, so `encode<T>` needs a bound: `T: DataEncode` /
  `T: DataDecode`. `@derive(Serialize, Deserialize)` generates
  the impls for structs, plain classes and enums (unit,
  single- and multi-payload variants). Field types: all integer
  widths, `UInt64`, `Float`/`Float32`, `Bool`, `String`,
  `Char`, `Unit`, `List<T>`, `Option<T>`, tuples, and named
  codec types (nested derived types, `Json`, `DataSchema`).
  `Result<...>`, references, function types and generic named
  types (e.g. `Box<Int>`) are derive diagnostics, not silent
  skips. Bare primitives have no codec impl — wrap them in a
  struct or use `Json`; the catalog's `encode<T>` is a typed
  record operation, and this is the honest boundary.
  Generic structs/enums cannot derive (pre-existing rule);
  generic classes are blocked and were not attempted.
- **Consuming encode.** `encode`/`serialize`/`validate` take
  the value by value, as the catalog notation writes them, and
  because borrowed non-Copy payloads cannot be extracted in
  current YEV. Clone first if the value is needed afterwards.
- **Envelope vs plain.** `encode`/`decode` use a versioned
  envelope `{"$yev":1,"type":Name,"version":V,"value":...}`
  (canonical JSON bytes) so type/version mismatches are
  detectable. Plain interchange without envelope is
  `serialize(v, "json")` / `deserialize::<T>(text, "json")`.
  Derived schema version is 1; hand-written codec impls may
  return any version. Type identity is the unqualified declared
  name — two same-named types from different modules share an
  envelope identity (documented limit).
- **Option policy.** An `Option` field may be absent or `null`
  (both `None`) or present with a value (`Some`); encode always
  emits the field. Nested `Option<Option<T>>` cannot
  distinguish `None` from `Some(None)` in JSON — inherent.
- **Exact integers.** JSON integer tokens keep their exact
  decimal text (`Json.exact`): `9007199254740993` and
  30-digit integers round-trip exactly instead of silently
  rounding through `Float`. `json_as_int` rejects values
  outside `Int` range. This added a field to the public `Json`
  struct; no in-repo code constructed `Json { ... }` literally
  outside `std/json.yev`, but external literal construction
  would need the new field — noted honestly.
- **CSV.** Plain `parseCsv`/`writeCsv` match Python `csv`
  (ragged rows parse). Strictness lives in the schema layer:
  `data_validate_csv` requires the header to name exactly the
  schema fields in order, uniform row width, and strictly
  typed cells (bool only `true`/`false`, exact ints, strict
  float grammar, empty optional cell = null, nested kinds
  rejected); `data_write_csv_records` validates records first.
  `serialize(v, "csv")` requires an array of arrays of scalars;
  null/nested cells are Err because a cell cannot hold them
  without loss.
- **XML.** `parseXml` is the document parser. Typed
  `serialize(v, "xml")` uses an explicit typed mapping
  (`<value type="int">42</value>`, objects as
  `<field name="k">`, arrays as `<item>`) so types round-trip
  losslessly; decode is strict (unknown type tags, extra
  attributes, duplicate fields, stray text, comments/PIs inside
  the mapping are Err). Strings/keys with XML-1.0-forbidden
  control characters are Err on encode, never stripped.
- **Legacy surfaces preserved.** `json_stringify` keeps its
  documented JavaScript-like behavior (NaN/Infinity → `null`);
  the catalog `stringifyJson` is the checked one.
  `json_object_put` still replaces (explicit builder semantics);
  parsing duplicate keys is what now rejects.
  `check_deepen8_stdcore.py` was updated to the new duplicate
  policy (Python accepts duplicates, last-wins; YEV rejects per
  20.8).

## Defects found by probing and fixed

1. Duplicate JSON keys silently dropped the first value.
2. Big JSON integers silently lost precision through `Float`.
3. NaN/Infinity stringified as `null` on the catalog path.
4. Invalid/overlong UTF-8 accepted by JSON, CSV and XML.
5. NUL byte accepted in CSV (parse and format).
6. XML `encoding="ISO-8859-1"` silently treated as UTF-8.
7. No catalog-named functions, no schema type, no typed codec,
   no `Serialize`/`Deserialize` derive existed.
8. `T::assoc()` through a trait bound did not compile
   (checker + YIR monomorphisation fixed) — required for
   `decode<T>`.
9. Generated derive code shared one span, colliding generic
   instantiations keyed by span (wrong `data_err` called,
   segfault); generated generic calls now get synthetic spans.

## Honest limits

- Self-host compiler does not implement the new derives or
  `T::assoc()` through bounds; Stage 0 is the compiler of
  record and its subset fixed point is unaffected.
- `@derive(Serialize, Deserialize)` requires importing
  `std/data.yev`; without it the errors name the unknown
  `Json`/`DataEncode` types.
- Schema range bounds are `Float`; exact integers far outside
  `Int` range compare through their `Float` view.
- `UInt64` schema upper bound is the `Float` 2^64.
