# `std/xml.yev`

YEV standard library: XML parser and serializer (written in YEV).

Parses a well-formed XML 1.0 document into a tree that preserves
mixed content order: element, text, CDATA, comment and processing
instruction nodes. The XML declaration and a DOCTYPE without an
internal subset are accepted and dropped (the declaration's
encoding is not transcoded: input is treated as UTF-8 bytes).
Entity references are limited to the five predefined ones plus
numeric character references; DTD-defined entities are rejected
by xml_parse, which makes entity-expansion ("billion laughs")
attacks impossible by construction. closure21-c adds the opt-in
xml_parse_dtd surface for internal entities under a hard
expansion budget (external/parameter entities still refused).

Validation performed (all errors carry a line number): matching
start/end tags, one root element, quoted attribute values,
duplicate attributes, no '<' in text or attribute values, no
"]]>" in text, no "--" inside comments, valid names (letters,
'_' and ':' start; digits, '-' and '.' continue; non-ASCII bytes
are accepted as name characters), character references to valid
XML characters only (no NUL, no surrogates, <= U+10FFFF, no
control characters except tab/newline/carriage-return), and a
nesting depth cap of 256.

Closure pass (yev.data, spec 20.8): the input must be valid
UTF-8 and a declared encoding other than UTF-8/US-ASCII is
rejected instead of being silently treated as UTF-8 (which
produced mojibake); transcode before parsing. xml_parse_limited
adds explicit size/depth caps for untrusted input.

Namespaces are not resolved: "ns:tag" is a name with a colon, and
xmlns attributes are ordinary attributes (like ElementTree with
namespace processing off). Attribute values get XML whitespace
normalisation for literal tab/newline (to space); character
references are preserved as the referenced character.

## Status

**(3) not yet complete in the documents' full sense** — component `xml`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/xml.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/xml.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/xml.yev (see docs/std/xml.md).
// Build and run: yevc run examples/std/xml.yev
// Expected stdout:
// xml=<app name="yev"><version>1</version></app>
// text=1
import "../../std/xml.yev";

fn main() -> Int {
    match xml_parse(&"<app name=\"yev\"><version>1</version></app>") {
        Ok(node) => {
            println("xml=" + xml_serialize(&node));
            println("text=" + xml_text_content(&node));
        },
        Err(e) => println("error=" + e),
    };
    return 0;
}
```

Output:

```output
xml=<app name="yev"><version>1</version></app>
text=1
```

## Types

- `struct XmlNode`
- `struct XmlParser`
- `struct XmlNamespace`
- `struct XmlMarkupState`
- `struct XmlRefScan`
- `struct XmlDtdTokens`
- `struct XmlDoctypeInfo`
- `struct XmlDtdDocument`
- `struct XmlAttDefault`
- `struct XmlDoctypeScan`
- `struct XmlExactState`
- `struct XmlContentModel`
- `struct XmlElementDecl`
- `struct XmlAttDecl`
- `struct XmlValidatedDocument`
- `struct XmlR2Subset`
- `struct XmlDeclarationInfo`
- `struct XmlC24Deferred`
- `struct XmlC24ModelInfo`
- `struct XmlC24Tokens`
- `struct XmlC24Cursor`
- `struct XmlC24Summary`
- `struct XmlC24DefaultState`

## Constants

`XML_ELEMENT`, `XML_TEXT`, `XML_CDATA`, `XML_COMMENT`, `XML_PI`

## Functions

205 top-level functions. Methods on the types above are documented by their declarations in `std/xml.yev` and by `yevc doc std/xml.yev`.

```text
fn xml_make(kind: Int) -> XmlNode
fn xml_element(name: &String) -> XmlNode
fn xml_text_node(text: &String) -> XmlNode
fn xml_clone(node: &XmlNode) -> XmlNode
fn xml_set_attr(node: &mut XmlNode, name: &String, value: &String) -> Bool
fn xml_attr(node: &XmlNode, name: &String) -> Option<String>
fn xml_append_child(node: &mut XmlNode, child: XmlNode) -> Bool
fn xml_text_content(node: &XmlNode) -> String
fn xml_child_elements(node: &XmlNode) -> List<XmlNode>
fn xml_find_all(node: &XmlNode, name: &String) -> List<XmlNode>
fn xml_find_all_into(node: &XmlNode, name: &String, out: &mut List<XmlNode>) -> Unit
fn xml_first_child(node: &XmlNode, name: &String) -> Option<XmlNode>
fn xml_escape_text(s: &String) -> String
fn xml_escape_attr(s: &String) -> String
fn xml_serialize(node: &XmlNode) -> String
fn xml_parser_new(src: &String) -> XmlParser
fn xml_utf8_valid(s: &String) -> Bool
fn xml_fail(p: &mut XmlParser, message: &String) -> Unit
fn xml_peek(p: &XmlParser) -> Int
fn xml_peek_at(p: &XmlParser, offset: Int) -> Int
fn xml_bytes_eq_at(s: &String, at: Int, prefix: &String) -> Bool
fn xml_starts_with(p: &XmlParser, prefix: &String) -> Bool
fn xml_is_ws(b: Int) -> Bool
fn xml_skip_ws(p: &mut XmlParser) -> Int
fn xml_is_name_start(b: Int) -> Bool
fn xml_is_name_char(b: Int) -> Bool
fn xml_parse_name(p: &mut XmlParser) -> String
fn xml_valid_char(cp: Int) -> Bool
fn xml_codepoint_string(cp: Int) -> String
fn xml_parse_reference(p: &mut XmlParser) -> String
fn xml_parse_text(p: &mut XmlParser) -> String
fn xml_parse_comment(p: &mut XmlParser) -> XmlNode
fn xml_parse_pi(p: &mut XmlParser) -> XmlNode
fn xml_parse_cdata(p: &mut XmlParser) -> XmlNode
fn xml_parse_attr_value(p: &mut XmlParser) -> String
fn xml_parse_element(p: &mut XmlParser) -> XmlNode
fn xml_skip_doctype(p: &mut XmlParser) -> Unit
fn xml_declaration_ok(body: &String) -> Bool
fn xml_parse(src: &String) -> Result<XmlNode, String>
fn xml_parse_limited(src: &String, max_bytes: Int, max_depth: Int) -> Result<XmlNode, String>
fn xml_parse_dtd(src: &String) -> Result<XmlNode, String>
fn xml_parse_dtd_limited(src: &String, max_bytes: Int, max_depth: Int, max_expanded: Int) -> Result<XmlNode, String>
fn xml_parse_impl(src: &String, max_bytes: Int, max_depth: Int, allow_dtd: Bool, max_expanded: Int) -> Result<XmlNode, String>
fn xml_is_valid(src: &String) -> Bool
fn xml_remove_attr(node: &mut XmlNode, name: &String) -> Bool
fn xml_path_step_ok(step: &String) -> Bool
fn xml_find_path_into(node: &XmlNode, steps: &List<String>, at: Int, out: &mut List<XmlNode>) -> Unit
fn xml_find_path(node: &XmlNode, path: &String) -> List<XmlNode>
fn xml_node_serializable(node: &XmlNode) -> Bool
fn xml_serialize_checked(node: &XmlNode) -> Option<String>
fn xml_pretty_at(node: &XmlNode, depth: Int) -> String
fn xml_serialize_pretty(node: &XmlNode) -> String
fn xml_scope_lookup(scope: &List<XmlNamespace>, prefix: &String) -> Option<String>
fn xml_scope_extend(scope: &List<XmlNamespace>, node: &XmlNode) -> List<XmlNamespace>
fn xml_split_qname(name: &String) -> List<String>
fn xml_expanded_name(node: &XmlNode, inherited: &List<XmlNamespace>) -> Option<String>
fn xml_find_expanded_into(node: &XmlNode, uri: &String, local: &String, scope: &List<XmlNamespace>, out: &mut List<XmlNode>) -> Unit
fn xml_find_expanded(root: &XmlNode, uri: &String, local: &String) -> List<XmlNode>
fn xml_descendants_into(node: &XmlNode, out: &mut List<XmlNode>) -> Unit
fn xml_xpath_step_matches(node: &XmlNode, name: &String) -> Bool
fn xml_xpath(root: &XmlNode, expr: &String) -> List<XmlNode>
fn xml_entity_index(p: &XmlParser, name: &String) -> Int
fn xml_expand_entity(p: &mut XmlParser, name: &String) -> String
fn xml_parse_entity_value(p: &mut XmlParser) -> String
fn xml_skip_dtd_decl(p: &mut XmlParser) -> Unit
fn xml_parse_entity_decl(p: &mut XmlParser) -> Unit
fn xml_parse_dtd_subset(p: &mut XmlParser) -> Unit
fn xml_markup_fail(st: &mut XmlMarkupState, message: &String) -> Unit
fn xml_markup_index(st: &XmlMarkupState, name: &String) -> Int
fn xml_markup_starts(text: &String, at: Int, prefix: &String) -> Bool
fn xml_markup_find(text: &String, needle: &String, from: Int) -> Int
fn xml_markup_scan_ref(text: &String, at: Int) -> XmlRefScan
fn xml_markup_is_predefined(name: &String) -> Bool
fn xml_markup_predefined_text(name: &String) -> String
fn xml_markup_char_ref(body: &String) -> String
fn xml_markup_escape_attr(text: &String) -> String
fn xml_markup_on_stack(stack: &List<String>, name: &String) -> Bool
fn xml_markup_attr_entity(st: &mut XmlMarkupState, name: &String, stack: &List<String>) -> String
fn xml_markup_expand(st: &mut XmlMarkupState, text: &String, stack: &List<String>) -> String
fn xml_dtd_tokenize(body: &String) -> XmlDtdTokens
fn xml_dtd_name_ok(name: &String) -> Bool
fn xml_dtd_peek(t: &XmlDtdTokens) -> String
fn xml_dtd_peek_kind(t: &XmlDtdTokens) -> Int
fn xml_dtd_take_name(t: &mut XmlDtdTokens) -> Bool
fn xml_dtd_take_punct(t: &mut XmlDtdTokens, punct: &String) -> Bool
fn xml_dtd_opt_quantifier(t: &mut XmlDtdTokens) -> Unit
fn xml_dtd_content_group(t: &mut XmlDtdTokens) -> Unit
fn xml_dtd_validate_element(body: &String) -> Bool
fn xml_dtd_validate_attlist(body: &String) -> Bool
fn xml_dtd_validate_notation(body: &String) -> Bool
fn xml_markup_store_value(st: &mut XmlMarkupState, raw: &String) -> String
fn xml_markup_entity_decl(st: &mut XmlMarkupState, body: &String) -> Unit
fn xml_validate_dtd_declaration(decl: &String) -> Bool
fn xml_parse_dtd_markup(src: &String) -> Result<XmlNode, String>
fn xml_parse_dtd_markup_limited(src: &String, max_bytes: Int, max_depth: Int, max_expanded: Int) -> Result<XmlNode, String>
fn xml_doctype_info_empty() -> XmlDoctypeInfo
fn xml_doctype_info_clone(info: &XmlDoctypeInfo) -> XmlDoctypeInfo
fn xml_doctype_scan(src: &String) -> XmlDoctypeScan
fn xml_doctype_info(src: &String) -> XmlDoctypeInfo
fn xml_default_entity_expand(st: &mut XmlMarkupState, name: &String, stack: &List<String>, limit: Int) -> String
fn xml_resolve_att_default(st: &mut XmlMarkupState, raw: &String, tokenized: Bool, limit: Int) -> String
fn xml_attlist_defaults(st: &mut XmlMarkupState, body: &String, defaults: &mut List<XmlAttDefault>, limit: Int) -> Unit
fn xml_exact_fail(st: &mut XmlExactState, message: &String) -> Unit
fn xml_exact_add(st: &XmlExactState, a: Int, b: Int) -> Int
fn xml_exact_index(st: &XmlExactState, name: &String) -> Int
fn xml_exact_escaped_len_byte(b: Int) -> Int
fn xml_exact_escaped_len_text(text: &String) -> Int
fn xml_exact_entity_attr_size(st: &mut XmlExactState, name: &String, stack: &List<String>) -> Int
fn xml_exact_scan_markup(st: &mut XmlExactState, text: &String, stack: &List<String>, count_literals: Bool) -> Int
fn xml_exact_entity_markup_size(st: &mut XmlExactState, name: &String, stack: &List<String>) -> Int
fn xml_att_defaults_applied_bytes(node: &XmlNode, defaults: &List<XmlAttDefault>, limit: Int) -> Int
fn xml_apply_att_defaults(node: &mut XmlNode, defaults: &List<XmlAttDefault>) -> Unit
fn xml_parse_dtd_document(src: &String) -> Result<XmlDtdDocument, String>
fn xml_parse_dtd_document_limited(src: &String, max_bytes: Int, max_depth: Int, max_expanded: Int) -> Result<XmlDtdDocument, String>
fn xml_parse_dtd_defaults(src: &String) -> Result<XmlNode, String>
fn xml_parse_dtd_defaults_limited(src: &String, max_bytes: Int, max_depth: Int, max_expanded: Int) -> Result<XmlNode, String>
fn xml_r2_subset_new(mode: Int, limit: Int) -> XmlR2Subset
fn xml_r2_clone_strings(list: &List<String>) -> List<String>
fn xml_r2_contains(list: &List<String>, name: &String) -> Bool
fn xml_r2_pe_ref_in_body(body: &String, in_quotes: Bool) -> Bool
fn xml_r2_parse_model(t: &mut XmlDtdTokens) -> XmlContentModel
fn xml_r2_collect_element(sub: &mut XmlR2Subset, body: &String) -> Unit
fn xml_r2_collect_attlist(st: &mut XmlMarkupState, sub: &mut XmlR2Subset, body: &String) -> Unit
fn xml_r2_pe_decl(st: &mut XmlMarkupState, sub: &mut XmlR2Subset, body: &String) -> Unit
fn xml_r2_text_entity_decl(st: &mut XmlMarkupState, body: &String) -> Unit
fn xml_r2_process_subset(st: &mut XmlMarkupState, sub: &mut XmlR2Subset, text: &String, depth: Int) -> Unit
fn xml_r2_exact_entity_text_size(st: &mut XmlExactState, name: &String, stack: &List<String>) -> Int
fn xml_r2_exact_scan_text(st: &mut XmlExactState, text: &String, stack: &List<String>) -> Int
fn xml_r2_escape_stored(value: &String) -> String
fn xml_r2_collapse_spaces(value: &String) -> String
fn xml_r2_normalize_tokenized(node: &mut XmlNode, sub: &XmlR2Subset) -> Unit
fn xml_r2_element_decl_index(sub: &XmlR2Subset, name: &String) -> Int
fn xml_r2_att_decl_index(sub: &XmlR2Subset, element: &String, attr: &String) -> Int
fn xml_r2_nmtoken_ok(token: &String) -> Bool
fn xml_r2_split_spaces(value: &String) -> List<String>
fn xml_r2_add_position(list: &mut List<Int>, pos: Int) -> Unit
fn xml_r2_clone_positions(list: &List<Int>) -> List<Int>
fn xml_r2_model_atom_positions(model: &XmlContentModel, kids: &List<String>, pos: Int) -> List<Int>
fn xml_r2_model_positions(model: &XmlContentModel, kids: &List<String>, pos: Int) -> List<Int>
fn xml_r2_model_matches(model: &XmlContentModel, kids: &List<String>) -> Bool
fn xml_r2_check_attr_value(sub: &XmlR2Subset, element: &String, attr: &String, type_name: &String, values: &List<String>, value: &String, ids: &mut List<String>, idrefs: &mut List<String>, errors: &mut List<String>) -> Unit
fn xml_r2_validate_element(node: &XmlNode, sub: &XmlR2Subset, ids: &mut List<String>, idrefs: &mut List<String>, errors: &mut List<String>) -> Unit
fn xml_r2_validity_errors(root: &XmlNode, doctype: &XmlDoctypeInfo, sub: &XmlR2Subset) -> List<String>
fn xml_r2_parse(src: &String, max_bytes: Int, max_depth: Int, mode: Int, max_expanded: Int) -> Result<XmlValidatedDocument, String>
fn xml_r2_as_document( result: Result<XmlValidatedDocument, String>) -> Result<XmlDtdDocument, String>
fn xml_parse_dtd_exact(src: &String) -> Result<XmlDtdDocument, String>
fn xml_parse_dtd_exact_limited(src: &String, max_bytes: Int, max_depth: Int, max_expanded: Int) -> Result<XmlDtdDocument, String>
fn xml_parse_dtd_markup_exact(src: &String) -> Result<XmlDtdDocument, String>
fn xml_parse_dtd_markup_exact_limited(src: &String, max_bytes: Int, max_depth: Int, max_expanded: Int) -> Result<XmlDtdDocument, String>
fn xml_parse_dtd_pe(src: &String) -> Result<XmlDtdDocument, String>
fn xml_parse_dtd_pe_limited(src: &String, max_bytes: Int, max_depth: Int, max_expanded: Int) -> Result<XmlDtdDocument, String>
fn xml_parse_dtd_validate(src: &String) -> Result<XmlValidatedDocument, String>
fn xml_parse_dtd_validate_limited(src: &String, max_bytes: Int, max_depth: Int, max_expanded: Int) -> Result<XmlValidatedDocument, String>
fn xml_parse_dtd_validated(src: &String) -> Result<XmlDtdDocument, String>
fn xml_parse_dtd_validated_limited(src: &String, max_bytes: Int, max_depth: Int, max_expanded: Int) -> Result<XmlDtdDocument, String>
fn xml_dtd_validity_errors(src: &String) -> List<String>
fn xml_is_dtd_valid(src: &String) -> Bool
fn xml_declaration_info(src: &String) -> XmlDeclarationInfo
fn xml_language_id_ok(value: &String) -> Bool
fn xml_c24_ncname_ok(name: &String) -> Bool
fn xml_c24_standalone_errors(src: &String, doctype: &XmlDoctypeInfo) -> List<String>
fn xml_c24_union_into(out: &mut List<Int>, add: &List<Int>) -> Unit
fn xml_c24_model_info(model: &XmlContentModel, leaf_names: &mut List<String>, follow: &mut List<List<Int>>) -> XmlC24ModelInfo
fn xml_c24_model_ambiguous_name(model: &XmlContentModel) -> String
fn xml_content_model_deterministic(model_text: &String) -> Bool
fn xml_c24_tokenize(body: &String) -> XmlC24Tokens
fn xml_c24_cursor(body: &String) -> XmlC24Cursor
fn xml_c24_take(c: &mut XmlC24Cursor, kind: Int, text: &String, ws_req: Int) -> Bool
fn xml_c24_peek_is(c: &XmlC24Cursor, kind: Int, text: &String) -> Bool
fn xml_c24_opt_quantifier(c: &mut XmlC24Cursor) -> Unit
fn xml_c24_ws_group(c: &mut XmlC24Cursor, ws_req: Int) -> Unit
fn xml_c24_ws_name_list(c: &mut XmlC24Cursor) -> Unit
fn xml_c24_decl_ws_ok(kind: &String, body: &String) -> Bool
fn xml_c24_summary_empty() -> XmlC24Summary
fn xml_c24_summary_byte(b: Int) -> XmlC24Summary
fn xml_c24_summary_compose(a: &XmlC24Summary, b: &XmlC24Summary, cap: Int) -> XmlC24Summary
fn xml_c24_summary_text(text: &String, cap: Int) -> XmlC24Summary
fn xml_c24_default_fail(st: &mut XmlC24DefaultState, message: &String) -> Unit
fn xml_c24_entity_summary(st: &mut XmlC24DefaultState, name: &String, stack: &List<String>) -> XmlC24Summary
fn xml_c24_default_summary(st: &mut XmlC24DefaultState, raw: &String) -> XmlC24Summary
fn xml_c24_emitted(st: &XmlC24DefaultState) -> Int
fn xml_c24_tok_alive_bits(st: &XmlC24DefaultState) -> String
fn xml_c24_cmp_byte(st: &mut XmlC24DefaultState, b: Int) -> Unit
fn xml_c24_feed_byte(st: &mut XmlC24DefaultState, b: Int) -> Unit
fn xml_c24_feed_text(st: &mut XmlC24DefaultState, text: &String) -> Unit
fn xml_c24_feed_entity(st: &mut XmlC24DefaultState, name: &String, stack: &List<String>) -> Unit
fn xml_c24_feed_raw(st: &mut XmlC24DefaultState, raw: &String) -> Unit
fn xml_c24_default_state(st: &XmlMarkupState, cap: Int) -> XmlC24DefaultState
fn xml_c24_default_value(st: &mut XmlMarkupState, sub: &mut XmlR2Subset, element: &String, attr: &String, type_name: &String, raw: &String, defer_ok: Bool) -> String
fn xml_c24_default_needed(node: &XmlNode, sub: &XmlR2Subset, deferred: &XmlC24Deferred) -> Bool
fn xml_c24_apply_needed(node: &XmlNode, deferred: &XmlC24Deferred) -> Bool
fn xml_c24_fixed_values(node: &XmlNode, deferred: &XmlC24Deferred, out: &mut List<String>) -> Unit
fn xml_c24_collapse(value: &String) -> String
fn xml_c24_fixed_equal(st: &XmlMarkupState, deferred: &XmlC24Deferred, instance: &String) -> Bool
fn xml_c24_deferred_fixed_state(sub: &XmlR2Subset, element: &String, attr: &String, present: &String) -> Int
fn xml_c24_deferred_legal(st: &XmlMarkupState, sub: &XmlR2Subset, deferred: &XmlC24Deferred) -> Int
fn xml_c24_resolve_deferred(st: &mut XmlMarkupState, sub: &mut XmlR2Subset, root: &XmlNode) -> Unit
fn xml_c24_deferred_legality(sub: &XmlR2Subset, element: &String, attr: &String, type_name: &String, values: &List<String>, errors: &mut List<String>) -> Bool
fn xml_c24_unparsed_decl(st: &mut XmlMarkupState, sub: &mut XmlR2Subset, body: &String) -> Bool
fn xml_parse_dtd_strict(src: &String) -> Result<XmlValidatedDocument, String>
fn xml_parse_dtd_strict_limited(src: &String, max_bytes: Int, max_depth: Int, max_expanded: Int) -> Result<XmlValidatedDocument, String>
fn xml_parse_dtd_strict_validated(src: &String) -> Result<XmlDtdDocument, String>
fn xml_parse_dtd_strict_validated_limited(src: &String, max_bytes: Int, max_depth: Int, max_expanded: Int) -> Result<XmlDtdDocument, String>
fn xml_dtd_strict_validity_errors(src: &String) -> List<String>
fn xml_is_dtd_strict_valid(src: &String) -> Bool
```
