# `std/xml.yev`

YEV standard library: XML parser and serializer (written in YEV).

Parses a well-formed XML 1.0 document into a tree that preserves
mixed content order: element, text, CDATA, comment and processing
instruction nodes. The XML declaration and a DOCTYPE without an
internal subset are accepted and dropped (the declaration's
encoding is not transcoded: input is treated as UTF-8 bytes).
Entity references are limited to the five predefined ones plus
numeric character references; DTD-defined entities are rejected,
which makes entity-expansion ("billion laughs") attacks
impossible by construction.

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

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, the example below imports:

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

## Constants

`XML_ELEMENT`, `XML_TEXT`, `XML_CDATA`, `XML_COMMENT`, `XML_PI`

## Functions

57 top-level functions. Methods on the types above are documented by their declarations in `std/xml.yev` and by `yevc doc std/xml.yev`.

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
```
