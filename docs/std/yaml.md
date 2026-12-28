# `std/yaml.yev`

YEV standard library: YAML parser and emitter (written in YEV).

A documented subset of YAML 1.2 (core schema), verified against
PyYAML where the two agree (tests/auto2_std). Supported:
* Block mappings and sequences by indentation (spaces only),
including sequences at the same indent as their mapping key,
sequences of mappings ("- name: x"), nested sequences
("- - item"), and explicit keys ("? key" / ": value").
* Flow sequences/mappings ([a, b], {k: v}), nested, spanning
multiple lines; flow mapping values may be omitted ({k}).
* Plain, single-quoted ('' escape) and double-quoted scalars
(escapes \" \\ \n \t \r \0 \a \b \v \f \e \/ \xXX \uXXXX
\UXXXXXXXX), multi-line plain folding and multi-line quoted
folding, and literal/folded block scalars (|, >) with
chomping (+/-) and explicit indentation indicators.
* Core-schema typing of plain scalars: null (~, null, empty),
true/false, decimal/0x/0o integers with underscores, floats
(including 1e6, .5, 5., .inf, -.inf, .nan). Quoted scalars
are always strings.
* Anchors (&a), aliases (*a), merge keys (<<: *a and
<<: [*a, *b]; explicit keys win), core tags
(!!str/!!int/!!float/!!bool/!!null/!!seq/!!map), the
YAML 1.1 type tags !!binary (decoded to a byte string),
!!timestamp (kept as its ISO text), !!set (a sequence of
keys), !!omap (a mapping) and !!pairs (a sequence of
single-pair mappings), comments, directives (%YAML,
%TAG with handle expansion, reserved directives ignored
as the spec requires), and multi-document streams
(--- / ...) via yaml_parse_all. Anchors do not cross
document boundaries.
* Non-core tags (!local, !<verbatim>, %TAG handles) are
preserved on the value (YamlValue.tag, expanded form)
and re-emitted by yaml_dump, like go-yaml's Node API;
the underlying value is still parsed normally.
* Non-string mapping keys (integers, booleans, flow
collections) are preserved as YamlValue keys.
* yaml_dump emits canonical block style; strings that would
re-parse as another type are quoted, so dump/parse
round-trips. Collection keys use the explicit
"? key" / ": value" form. Anchors are expanded, not
preserved.

Documented limits/differences:
* YAML 1.2 core schema, not YAML 1.1: yes/no/on/off are plain
strings, 0777 is decimal 777 (not octal), 0o17 is 17,
sexagesimal numbers (12:34:56) and timestamps (2026-12-25)
are strings. PyYAML (1.1) resolves those differently.
* Duplicate mapping keys are an error (PyYAML keeps the last).
* Recursive anchor structures are errors in the tree API
(yaml_parse), never silent misreads; yaml_parse_graph
returns a node graph where aliases are references, so
recursive and shared structures are represented exactly
(yaml_graph_dump re-emits them with anchors).
!!timestamp values are
validated as ISO dates/times but stay strings (there is
no timestamp kind); plain timestamps stay strings too.
* Integers must fit in Int; nesting depth is capped at 128.
* Tab characters may not be used for indentation.

## Status

**(3) not yet complete in the documents' full sense** — component `yaml`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/yaml.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/yaml.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/yaml.yev (see docs/std/yaml.md).
// Build and run: yevc run examples/std/yaml.yev
// Expected stdout:
// name: yev
// port: 8080
import "../../std/yaml.yev";

fn main() -> Int {
    match yaml_parse(&"name: yev\nport: 8080\n") {
        Ok(value) => println(yaml_dump(&value)),
        Err(e) => println("error=" + e),
    };
    return 0;
}
```

Output:

```output
name: yev
port: 8080
```

## Types

- `struct YamlValue`
- `struct YamlParser`
- `struct YamlFlow`
- `struct YamlGraphNode`
- `struct YamlGraph`
- `struct YamlGraphBuilder`

## Constants

`YAML_NULL`, `YAML_BOOL`, `YAML_INT`, `YAML_FLOAT`, `YAML_STRING`, `YAML_SEQ`, `YAML_MAP`, `YAML_ALIAS`

## Functions

113 top-level functions. Methods on the types above are documented by their declarations in `std/yaml.yev` and by `yevc doc std/yaml.yev`.

```text
fn yaml_make(kind: Int) -> YamlValue
fn yaml_null() -> YamlValue
fn yaml_bool(value: Bool) -> YamlValue
fn yaml_int(value: Int) -> YamlValue
fn yaml_float(value: Float) -> YamlValue
fn yaml_string(value: &String) -> YamlValue
fn yaml_seq() -> YamlValue
fn yaml_map() -> YamlValue
fn yaml_tagged(value: &YamlValue, tag: &String) -> YamlValue
fn yaml_tag(v: &YamlValue) -> String
fn yaml_clone(v: &YamlValue) -> YamlValue
fn yaml_kind_name(kind: Int) -> String
fn yaml_is_null(v: &YamlValue) -> Bool
fn yaml_join_pieces(parts: &List<String>) -> String
fn yaml_is_space(b: Int) -> Bool
fn yaml_trim(s: &String) -> String
fn yaml_int_to_string(n: Int) -> String
fn yaml_is_nan(x: Float) -> Bool
fn yaml_float_to_string(x: Float) -> String
fn yaml_codepoint_string(cp: Int) -> String
fn yaml_equals(a: &YamlValue, b: &YamlValue) -> Bool
fn yaml_map_index(v: &YamlValue, key: &YamlValue) -> Int
fn yaml_map_put(v: &mut YamlValue, key: &String, value: YamlValue) -> Bool
fn yaml_seq_push(v: &mut YamlValue, value: YamlValue) -> Bool
fn yaml_get(v: &YamlValue, key: &String) -> Option<YamlValue>
fn yaml_parse_index_text(s: &String) -> Int
fn yaml_get_path(v: &YamlValue, path: &String) -> Option<YamlValue>
fn yaml_keys(v: &YamlValue) -> List<String>
fn yaml_as_string(v: &YamlValue) -> Option<String>
fn yaml_as_int(v: &YamlValue) -> Option<Int>
fn yaml_as_float(v: &YamlValue) -> Option<Float>
fn yaml_as_bool(v: &YamlValue) -> Option<Bool>
fn yaml_lower_ascii(s: &String) -> String
fn yaml_digit_value(b: Int, radix: Int) -> Int
fn yaml_parse_int_radix(body: &String, radix: Int, negative: Bool) -> Option<Int>
fn yaml_resolve_int(text: &String) -> Option<Int>
fn yaml_resolve_float(text: &String) -> Option<Float>
fn yaml_resolve_plain(text: &String) -> YamlValue
fn yaml_plain_resolves_non_string(text: &String) -> Bool
fn yaml_split_lines(s: &String) -> List<String>
fn yaml_line_indent(line: &String) -> Int
fn yaml_quote_opens(text: &String, at: Int) -> Bool
fn yaml_strip_comment(text: &String) -> String
fn yaml_line_content(line: &String) -> String
fn yaml_bytes_eq_at(s: &String, at: Int, prefix: &String) -> Bool
fn yaml_is_doc_marker(content: &String) -> Bool
fn yaml_peek(p: &mut YamlParser) -> Int
fn yaml_anchor_set(p: &mut YamlParser, name: &String, value: &YamlValue) -> Unit
fn yaml_anchor_get(p: &YamlParser, name: &String) -> Option<YamlValue>
fn yaml_anchor_marker(name: &String) -> String
fn yaml_mark_anchor(value: &YamlValue, name: &String) -> YamlValue
fn yaml_alias_node(name: &String) -> YamlValue
fn yaml_name_char(b: Int) -> Bool
fn yaml_flow_skip(f: &mut YamlFlow) -> Unit
fn yaml_parse_single_quoted(p: &mut YamlParser, f: &mut YamlFlow) -> YamlValue
fn yaml_hex_digit(b: Int) -> Int
fn yaml_parse_double_quoted(p: &mut YamlParser, f: &mut YamlFlow) -> YamlValue
fn yaml_plain_first_ok(text: &String) -> Bool
fn yaml_validate_plain(p: &mut YamlParser, text: &String) -> Bool
fn yaml_merge_into(target: &mut YamlValue, source: &YamlValue) -> Bool
fn yaml_apply_merge(p: &mut YamlParser, target: &mut YamlValue, value: &YamlValue) -> Unit
fn yaml_is_merge_key(key: &YamlValue) -> Bool
fn yaml_map_insert(p: &mut YamlParser, map: &mut YamlValue, merges: &mut List<YamlValue>, key: YamlValue, value: YamlValue) -> Unit
fn yaml_finish_map(p: &mut YamlParser, map: &mut YamlValue, merges: &List<YamlValue>) -> Unit
fn yaml_expand_tag(p: &mut YamlParser, raw: &String) -> String
fn yaml_b64_value(b: Int) -> Int
fn yaml_b64_decode(p: &mut YamlParser, text: &String) -> String
fn yaml_b64_encode(text: &String) -> String
fn yaml_is_timestamp_text(text: &String) -> Bool
fn yaml_apply_tag(p: &mut YamlParser, raw: &String, value: &YamlValue) -> YamlValue
fn yaml_apply_tag_inner(p: &mut YamlParser, raw: &String, value: &YamlValue) -> YamlValue
fn yaml_tag_text(tag: &String) -> String
fn yaml_parse_flow_value(p: &mut YamlParser, f: &mut YamlFlow, in_flow: Bool, depth: Int) -> YamlValue
fn yaml_parse_flow_key(p: &mut YamlParser, f: &mut YamlFlow, depth: Int) -> YamlValue
fn yaml_parse_inline(p: &mut YamlParser, text: &String, depth: Int) -> YamlValue
fn yaml_find_key_colon(content: &String) -> Int
fn yaml_is_seq_entry(content: &String) -> Bool
fn yaml_block_header(rest: &String) -> Int
fn yaml_parse_block_scalar(p: &mut YamlParser, parent_indent: Int, header: Int) -> YamlValue
fn yaml_text_incomplete(text: &String) -> Bool
fn yaml_split_prefixes(p: &mut YamlParser, rest: &String, anchor: &mut List<String>, tag: &mut List<String>) -> String
fn yaml_parse_value_rest(p: &mut YamlParser, rest: &String, parent_indent: Int, cont_indent: Int, allow_same_seq: Bool, depth: Int) -> YamlValue
fn yaml_nested_or_null(p: &mut YamlParser, parent_indent: Int, allow_same_seq: Bool, depth: Int) -> YamlValue
fn yaml_parse_mapping(p: &mut YamlParser, indent: Int, depth: Int) -> YamlValue
fn yaml_parse_sequence(p: &mut YamlParser, indent: Int, depth: Int) -> YamlValue
fn yaml_parse_node(p: &mut YamlParser, indent: Int, depth: Int) -> YamlValue
fn yaml_parse_all(s: &String) -> Result<List<YamlValue>, String>
fn yaml_parse_all_mode(s: &String, graph: Bool) -> Result<List<YamlValue>, String>
fn yaml_parse(s: &String) -> Result<YamlValue, String>
fn yaml_is_valid(s: &String) -> Bool
fn yaml_double_quote(s: &String) -> String
fn yaml_plain_safe(s: &String, in_flow: Bool) -> Bool
fn yaml_scalar_text(v: &YamlValue, in_flow: Bool) -> String
fn yaml_flow_text(v: &YamlValue) -> String
fn yaml_is_block_collection(v: &YamlValue) -> Bool
fn yaml_spaces(n: Int) -> String
fn yaml_clone_lines(lines: &List<String>) -> List<String>
fn yaml_dump_lines(v: &YamlValue, indent: Int) -> List<String>
fn yaml_dump(v: &YamlValue) -> String
fn yaml_dump_all(docs: &List<YamlValue>) -> String
fn yaml_dump_flow(v: &YamlValue) -> String
fn yaml_graph_clone_node(n: &YamlGraphNode) -> YamlGraphNode
fn yaml_graph_anchor_id(b: &YamlGraphBuilder, name: &String) -> Int
fn yaml_graph_convert(b: &mut YamlGraphBuilder, v: &YamlValue) -> Int
fn yaml_graph_key_equals(g: &YamlGraph, a: Int, b: Int, depth: Int) -> Bool
fn yaml_parse_graph(s: &String) -> Result<YamlGraph, String>
fn yaml_graph_node(g: &YamlGraph, id: Int) -> Option<YamlGraphNode>
fn yaml_graph_has_cycle_from(g: &YamlGraph, id: Int, path: &mut List<Int>) -> Bool
fn yaml_graph_is_recursive(g: &YamlGraph) -> Bool
fn yaml_graph_expand(g: &YamlGraph, id: Int, path: &mut List<Int>, error: &mut List<String>) -> YamlValue
fn yaml_graph_to_value(g: &YamlGraph) -> Result<YamlValue, String>
fn yaml_graph_flow(g: &YamlGraph, id: Int, counts: &List<Int>, emitted: &mut List<Bool>) -> String
fn yaml_graph_dump(g: &YamlGraph) -> String
```
