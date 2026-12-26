# `std/template.yev`

YEV standard library: safe template engine (written in YEV).

A Jinja-style template engine with no code execution: templates
can only read the context value they are given, apply a fixed
set of filters, and use if/for/set/include/extends/block.
There is no way to call host functions, read files, or reach
anything outside the context and the named templates passed in.

Syntax:
{{ expr }}            output, HTML-escaped by default
{{ expr | safe }}     output without escaping
{{- expr -}}          whitespace control on either side
{# comment #}
{% if expr %}...{% elif expr %}...{% else %}...{% endif %}
{% for item in expr %}...{% else %}...{% endfor %}
loop.index / index0 / first / last / length are defined
{% set name = expr %}  {% set ns.attr = expr %} (namespace)
{% set name %}...{% endset %}  block capture
{% include "name" %}  render a named template in this scope
{% extends "name" %} {% block title %}...{% endblock %}
{{ super() }} inside a block renders the parent block
{% raw %}...{% endraw %}
{% macro name(a, b=1) %}...{% endmacro %}  {{ name(1) }}
{% call(x) name() %}...{% endcall %}  caller(x) in the macro
{% import "name" as ns %}  {% from "name" import m as n %}
{% filter upper %}...{% endfilter %}
{% with a = 1 %}...{% endwith %}
{% break %} / {% continue %} inside for (loopcontrols)
{% for k, v in pairs if cond %} tuple unpacking + filter
loop.revindex/revindex0/previtem/nextitem/depth and
loop.cycle(...)/loop.changed(...) are defined

Expressions: string/int/float/true/false/none literals, names,
dotted and indexed access (a.b, a[0], a["k"], a.0), list and
mapping literals, arithmetic (+ - * / // % **), ~ string
concatenation, comparisons, and/or/not, `in`, inline if
(a if cond else b), macro/namespace/range/dict calls and a
fixed set of string/list/mapping methods (upper, split, join,
keys, values, items, get, ...), tests (defined, undefined,
none, string, number, boolean, list, mapping, iterable,
sequence, odd, even, divisibleby, eq/ne/lt/le/gt/ge, in,
lower, upper), parentheses, and filters: safe, escape (e),
forceescape, upper, lower, title, capitalize, trim, length
(count), default(value, boolean), join(sep, attribute), first,
last, reverse, replace(old, new, count), truncate(n, killwords,
end, leeway), wordwrap, wordcount, center, indent, striptags,
urlencode, urlize, int(base), float, string, list, abs, round,
sort, unique, groupby, map, select, reject, selectattr,
rejectattr, sum, min, max, batch, slice, dictsort, items, attr,
tojson, filesizeformat, format, xmlattr. Keyword arguments are
supported in calls and filters. String + string concatenates,
list + list concatenates, / is float division, // floor.

Undefined names render as empty, are falsy, and iterate as
empty (Jinja's default Undefined); arithmetic or attribute
access on them is an error. tpl_render_strict makes any use of
an undefined name an error instead.

Documented limits/differences from Jinja:
* Booleans render as true/false, none renders as empty.
* Printing a list or mapping directly is an error (use join
or iterate it); there is no repr().
* No custom filters/tests or host functions (by design), no
cycler/joiner/lipsum globals, and no {% do %} statement.
* In a child template, top-level {% set %} runs before the
parent renders; other top-level output is ignored.
* Case filters are ASCII-only; string iteration in for loops
is by Unicode code point. Include/extends nesting is
capped at depth 32, expression nesting at 128.
tpl_render_opts adds trim_blocks/lstrip_blocks whitespace
options ({%+ ... %} opts out per tag).

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, the example below imports:

```text
import "../../std/template.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/template.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/template.yev (see docs/std/template.md).
// Build and run: yevc run examples/std/template.yev
// Expected stdout:
// Hello YEV!
import "../../std/template.yev";

fn main() -> Int {
    var context = tpl_map();
    tpl_map_put(&mut context, &"name", tpl_string(&"YEV"));
    match tpl_render(&"Hello {{ name }}!", &context) {
        Ok(text) => println(text),
        Err(e) => println("error=" + e),
    };
    return 0;
}
```

Output:

```output
Hello YEV!
```

## Types

- `struct TplValue`
- `struct TplFile`
- `struct TplToken`
- `struct TplNode`
- `struct TplNodeParser`
- `struct TplBlockLevel`
- `struct TplBlockChain`
- `struct TplMacro`
- `struct TplRenderCtx`
- `struct TplExprParser`

## Constants

`TPL_NULL`, `TPL_BOOL`, `TPL_INT`, `TPL_FLOAT`, `TPL_STRING`, `TPL_LIST`, `TPL_MAP`, `TPL_UNDEFINED`, `TPL_MACRO`, `TPL_NAMESPACE`, `TPL_BUILTIN`, `TPL_NODE_TEXT`, `TPL_NODE_OUTPUT`, `TPL_NODE_IF`, `TPL_NODE_FOR`, `TPL_NODE_SET`, `TPL_NODE_INCLUDE`, `TPL_NODE_EXTENDS`, `TPL_NODE_BLOCK`, `TPL_NODE_MACRO`, `TPL_NODE_CALL`, `TPL_NODE_FILTER`, `TPL_NODE_WITH`, `TPL_NODE_BREAK`, `TPL_NODE_CONTINUE`, `TPL_NODE_IMPORT`, `TPL_NODE_FROM`

## Functions

102 top-level functions. Methods on the types above are documented by their declarations in `std/template.yev` and by `yevc doc std/template.yev`.

```text
fn tpl_make(kind: Int) -> TplValue
fn tpl_null() -> TplValue
fn tpl_bool(value: Bool) -> TplValue
fn tpl_int(value: Int) -> TplValue
fn tpl_float(value: Float) -> TplValue
fn tpl_string(value: &String) -> TplValue
fn tpl_list() -> TplValue
fn tpl_map() -> TplValue
fn tpl_clone(v: &TplValue) -> TplValue
fn tpl_map_index(v: &TplValue, key: &String) -> Int
fn tpl_map_put(v: &mut TplValue, key: &String, value: TplValue) -> Bool
fn tpl_list_push(v: &mut TplValue, value: TplValue) -> Bool
fn tpl_from_strings(values: &List<String>) -> TplValue
fn tpl_from_ints(values: &List<Int>) -> TplValue
fn tpl_kind_name(kind: Int) -> String
fn tpl_join_pieces(parts: &List<String>) -> String
fn tpl_trim(s: &String) -> String
fn tpl_escape_html(s: &String) -> String
fn tpl_int_to_string(n: Int) -> String
fn tpl_is_nan(x: Float) -> Bool
fn tpl_float_to_string(x: Float) -> String
fn tpl_truthy(v: &TplValue) -> Bool
fn tpl_equals(a: &TplValue, b: &TplValue) -> Bool
fn tpl_clone_node(node: &TplNode) -> TplNode
fn tpl_clone_nodes(nodes: &List<TplNode>) -> List<TplNode>
fn tpl_line_at(s: &String, at: Int) -> Int
fn tpl_trim_text_left(s: &String) -> String
fn tpl_trim_text_right(s: &String) -> String
fn tpl_clone_tokens(tokens: &List<TplToken>) -> List<TplToken>
fn tpl_tokenize(source: &String, error: &mut List<String>) -> List<TplToken>
fn tpl_tag_word(text: &String) -> String
fn tpl_tag_rest(text: &String) -> String
fn tpl_is_ident(text: &String) -> Bool
fn tpl_parse_string_literal(text: &String) -> Option<String>
fn tpl_parse_nodes(p: &mut TplNodeParser, stop_words: &List<String>) -> List<TplNode>
fn tpl_attach_else(node: &TplNode, body: &List<TplNode>) -> TplNode
fn tpl_deepest_else(node: &TplNode) -> List<TplNode>
fn tpl_parse_template(source: &String, error: &mut List<String>) -> List<TplNode>
fn tpl_expr_error(ctx: &mut TplRenderCtx, p: &TplExprParser, message: String) -> Unit
fn tpl_undefined(name: &String) -> TplValue
fn tpl_lookup(frames: &List<TplValue>, name: &String) -> TplValue
fn tpl_codepoint_len(s: &String, at: Int) -> Int
fn tpl_string_chars(s: &String) -> List<String>
fn tpl_stringify(ctx: &mut TplRenderCtx, p: &TplExprParser, v: &TplValue) -> String
fn tpl_as_float(v: &TplValue) -> Float
fn tpl_is_number(v: &TplValue) -> Bool
fn tpl_skip_ws(p: &mut TplExprParser) -> Unit
fn tpl_peek_word(p: &TplExprParser) -> String
fn tpl_consume_word(p: &mut TplExprParser, word: &String) -> Bool
fn tpl_case_map(s: &String, mode: Int) -> String
fn tpl_parse_number_text(s: &String) -> Option<Float>
fn tpl_urlencode(s: &String) -> String
fn tpl_filter_arg(args: &List<TplValue>, arg_names: &List<String>, pos: Int, name: &String) -> Int
fn tpl_attr_path(value: &TplValue, path: &String) -> TplValue
fn tpl_compare_values(a: &TplValue, b: &TplValue, case_sensitive: Bool) -> Int
fn tpl_sorted_items(items: &List<TplValue>, attribute: &String, reverse: Bool, case_sensitive: Bool) -> List<TplValue>
fn tpl_json_escape(s: &String) -> String
fn tpl_to_json(value: &TplValue, indent: Int, level: Int) -> String
fn tpl_split_words(text: &String) -> List<String>
fn tpl_apply_test(ctx: &mut TplRenderCtx, p: &TplExprParser, value: &TplValue, test: &String, args: &List<TplValue>) -> Bool
fn tpl_apply_filter(ctx: &mut TplRenderCtx, p: &TplExprParser, value: &TplValue, name: &String, args: &List<TplValue>, arg_names: &List<String>) -> TplValue
fn tpl_parse_primary(ctx: &mut TplRenderCtx, frames: &mut List<TplValue>, p: &mut TplExprParser) -> TplValue
fn tpl_get_attr(ctx: &mut TplRenderCtx, p: &TplExprParser, value: &TplValue, attr: &String) -> TplValue
fn tpl_call_builtin(ctx: &mut TplRenderCtx, p: &TplExprParser, value: &TplValue, args: &List<TplValue>, arg_names: &List<String>) -> TplValue
fn tpl_get_index(ctx: &mut TplRenderCtx, p: &TplExprParser, value: &TplValue, index: &TplValue) -> TplValue
fn tpl_parse_postfix(ctx: &mut TplRenderCtx, frames: &mut List<TplValue>, p: &mut TplExprParser) -> TplValue
fn tpl_parse_call_args(ctx: &mut TplRenderCtx, frames: &mut List<TplValue>, p: &mut TplExprParser, args: &mut List<TplValue>, arg_names: &mut List<String>) -> Unit
fn tpl_arith(ctx: &mut TplRenderCtx, p: &TplExprParser, op: &String, a: &TplValue, b: &TplValue) -> TplValue
fn tpl_parse_power(ctx: &mut TplRenderCtx, frames: &mut List<TplValue>, p: &mut TplExprParser) -> TplValue
fn tpl_parse_unary(ctx: &mut TplRenderCtx, frames: &mut List<TplValue>, p: &mut TplExprParser) -> TplValue
fn tpl_parse_mul(ctx: &mut TplRenderCtx, frames: &mut List<TplValue>, p: &mut TplExprParser) -> TplValue
fn tpl_parse_add(ctx: &mut TplRenderCtx, frames: &mut List<TplValue>, p: &mut TplExprParser) -> TplValue
fn tpl_compare(ctx: &mut TplRenderCtx, p: &TplExprParser, op: &String, a: &TplValue, b: &TplValue) -> TplValue
fn tpl_parse_comparison(ctx: &mut TplRenderCtx, frames: &mut List<TplValue>, p: &mut TplExprParser) -> TplValue
fn tpl_parse_not(ctx: &mut TplRenderCtx, frames: &mut List<TplValue>, p: &mut TplExprParser) -> TplValue
fn tpl_parse_and(ctx: &mut TplRenderCtx, frames: &mut List<TplValue>, p: &mut TplExprParser) -> TplValue
fn tpl_parse_expr(ctx: &mut TplRenderCtx, frames: &mut List<TplValue>, p: &mut TplExprParser) -> TplValue
fn tpl_eval(ctx: &mut TplRenderCtx, frames: &mut List<TplValue>, text: &String, line: Int) -> TplValue
fn tpl_clone_frames(frames: &List<TplValue>) -> List<TplValue>
fn tpl_clone_chains(chains: &List<TplBlockChain>) -> List<TplBlockChain>
fn tpl_split_top(text: &String) -> List<String>
fn tpl_clone_macro(m: &TplMacro) -> TplMacro
fn tpl_register_macro(ctx: &mut TplRenderCtx, name: &String, params_text: &String, body: &List<TplNode>, frames: &List<TplValue>) -> TplValue
fn tpl_find_macro(ctx: &TplRenderCtx, id: &String) -> Int
fn tpl_call_macro(ctx: &mut TplRenderCtx, frames: &List<TplValue>, p: &TplExprParser, macro_value: &TplValue, args: &List<TplValue>, arg_names: &List<String>) -> TplValue
fn tpl_import_macros(ctx: &mut TplRenderCtx, frames: &List<TplValue>, name: &String, with_context: Bool, line: Int) -> TplValue
fn tpl_bind(frames: &mut List<TplValue>, name: &String, value: TplValue) -> Unit
fn tpl_render_nodes(ctx: &mut TplRenderCtx, frames: &mut List<TplValue>, nodes: &List<TplNode>) -> String
fn tpl_render_block_level(ctx: &mut TplRenderCtx, frames: &mut List<TplValue>, chain_at: Int, level: Int) -> String
fn tpl_find_template(ctx: &TplRenderCtx, name: &String) -> Option<String>
fn tpl_collect_blocks(nodes: &List<TplNode>, chains: &mut List<TplBlockChain>) -> Unit
fn tpl_apply_whitespace_options(source: &String, trim_blocks: Bool, lstrip_blocks: Bool) -> String
fn tpl_render_source(ctx: &mut TplRenderCtx, frames: &mut List<TplValue>, source: &String, chains: &List<TplBlockChain>) -> String
fn tpl_render_include(ctx: &mut TplRenderCtx, frames: &mut List<TplValue>, name: &String, line: Int) -> String
fn tpl_render_internal(source: &String, context: &TplValue, templates: &List<TplFile>, autoescape: Bool, strict: Bool, trim_blocks: Bool, lstrip_blocks: Bool) -> Result<String, String>
fn tpl_render(source: &String, context: &TplValue) -> Result<String, String>
fn tpl_render_unescaped(source: &String, context: &TplValue) -> Result<String, String>
fn tpl_render_strict(source: &String, context: &TplValue) -> Result<String, String>
fn tpl_render_with(source: &String, context: &TplValue, templates: &List<TplFile>) -> Result<String, String>
fn tpl_render_named(name: &String, context: &TplValue, templates: &List<TplFile>) -> Result<String, String>
fn tpl_is_valid(source: &String) -> Bool
fn tpl_render_opts(source: &String, context: &TplValue, templates: &List<TplFile>, autoescape: Bool, strict: Bool, trim_blocks: Bool, lstrip_blocks: Bool) -> Result<String, String>
```
