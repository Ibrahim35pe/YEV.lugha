# `std/markdown.yev`

YEV standard library: Markdown to HTML (written in YEV).

CommonMark (651/652 official 0.31.2 examples, batch 28)
plus the common GitHub extensions, written in YEV.
Supported:
* Blocks: ATX and setext headings (with GitHub-style id
anchors, duplicates suffixed -1, -2, ...), paragraphs,
thematic breaks, fenced code (``` / ~~~, language class),
indented code, blockquotes (nested, lazy continuation),
ordered/unordered lists (nested, tight/loose, start
number), task list items, GFM tables with alignment, link
reference definitions (also inside blockquotes), footnotes
([^id] with a collected section), definition lists,
GitHub alerts (> [!NOTE] ...), $$ math blocks, heading
attributes ({#id .class}), and raw HTML blocks with the
CommonMark end conditions (script/pre/style/textarea,
comments, processing instructions, declarations, CDATA).
* Inline: code spans, emphasis/strong (*/_ and **/__,
intraword underscores stay literal), strikethrough (~~),
inline/reference/shortcut links and images with titles,
autolinks (<https://...>, <mail@example.com>) and bare
GFM autolinks (http://, https://, www.), backslash escapes,
entity references, hard breaks (two trailing spaces or
backslash-newline), raw inline HTML, ==highlight==,
~subscript~, ^superscript^, $inline math$ (and \(...\)),
footnote references, and :emoji: shortcodes (all of
Unicode 15.1 plus a GitHub alias layer).
Math content is escaped, not typeset; wrap the emitted
span/div classes with KaTeX/MathJax on the page.
* md_to_html passes raw HTML through, like CommonMark;
md_to_html_escaped escapes it instead, for untrusted input.
Neither sanitizes link destinations: a javascript: URL in
the source stays in the output, so sanitize separately when
rendering untrusted Markdown.
* md_headings, md_links, md_slug and md_plain_text expose the
document structure without rendering.

Documented limits/differences:
* Tabs expand to 4-column stops only in block indentation
(leading space, quote/list markers); tabs inside code
blocks, code spans and paragraph text are preserved, as
in CommonMark.
* Link reference and footnote definitions are collected at
top level, in blockquotes, and in list items (first line
of an item or a block after a blank line); a definition
continuing a paragraph inside an item stays paragraph
text, as in CommonMark.
* Emphasis/strong (* and _) use the CommonMark
delimiter-stack algorithm (flanking rules, rule of 3),
so pathological nesting such as "*a **b* c**" matches
the reference. Flanking classification is by code
point (batch 19): Unicode whitespace (Zs + tab/LF/FF/CR)
and punctuation (categories P/S) per the CommonMark
definitions, tables from Unicode 15.0.
Strikethrough (~~), highlight (==), subscript (~)
and superscript (^) resolve in the same delimiter
stack (batch 20): flanking rules decide open/close,
a closer matches the nearest same-character opener
of the same run length, and delimiters between a
matched pair stay literal, so crossing spans such
as "*a ~~b* c~~" nest the way the stack dictates
instead of producing crossed tags. Runs longer
than the marker (~~~, ===, ^^) stay literal.
* Emoji shortcodes cover all of Unicode 15.1 plus GitHub
aliases; GitHub custom image emoji and unknown names
stay literal.
* Conformance (batch 28): 651/652 official CommonMark
0.31.2 examples pass exactly (tests/commonmark-0.31.2/,
scripts/check_closure28_a.py); the sole difference is
example 611, the GFM bare-autolink extension above.

## Status

**(3) not yet complete in the documents' full sense** — component `markdown`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/markdown.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/markdown.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/markdown.yev (see docs/std/markdown.md).
// Build and run: yevc run examples/std/markdown.yev
// Expected stdout:
// <h1 id="hello-yev">Hello YEV</h1>
// <p>Some <strong>bold</strong> text.</p>
//
// slug=hello-yev-world
import "../../std/markdown.yev";

fn main() -> Int {
    println(md_to_html(&"# Hello YEV\n\nSome **bold** text.\n"));
    println("slug=" + md_slug(&"Hello, YEV World!"));
    return 0;
}
```

Output:

```output
<h1 id="hello-yev">Hello YEV</h1>
<p>Some <strong>bold</strong> text.</p>

slug=hello-yev-world
```

## Types

- `struct MdHeading`
- `struct MdLink`
- `struct MdCtx`
- `struct MdItem`
- `struct MdFrontMatter`

## Functions

87 top-level functions. Methods on the types above are documented by their declarations in `std/markdown.yev` and by `yevc doc std/markdown.yev`.

```text
fn md_join_pieces(parts: &List<String>) -> String
fn md_escape_html(s: &String) -> String
fn md_escape_attr(s: &String) -> String
fn md_trim(s: &String) -> String
fn md_lower_ascii(s: &String) -> String
fn md_int_to_string(n: Int) -> String
fn md_slug_lower_cp(cp: Int) -> Int
fn md_slug_encode_cp(cp: Int) -> String
fn md_slug(text: &String) -> String
fn md_unique_slug(ctx: &mut MdCtx, text: &String) -> String
fn md_is_punct(b: Int) -> Bool
fn md_is_alnum(b: Int) -> Bool
fn md_cp_is_unicode_ws(cp: Int) -> Bool
fn md_cp_is_punct(cp: Int) -> Bool
fn md_cp_at(s: &String, i: Int) -> Int
fn md_cp_before(s: &String, i: Int) -> Int
fn md_codepoint_string(cp: Int) -> String
fn md_decode_entity(body: &String) -> String
fn md_entity_len(s: &String, at: Int) -> Int
fn md_fold_cp(cp: Int) -> String
fn md_normalize_ref(id: &String) -> String
fn md_ref_lookup(ctx: &MdCtx, id: &String) -> Int
fn md_find_bracket_close(s: &String, open: Int) -> Int
fn md_unescape(s: &String) -> String
fn md_parse_link_target(s: &String, at: Int, url: &mut List<String>, title: &mut List<String>) -> Int
fn md_decode_entities(s: &String) -> String
fn md_encode_href(s: &String) -> String
fn md_ref_label_at(s: &String, at: Int) -> Int
fn md_render_link(ctx: &mut MdCtx, s: &String, open: Int, is_image: Bool, out: &mut List<String>) -> Int
fn md_find_em_close(s: &String, from: Int, delim: Int, count: Int) -> Int
fn md_autolink_at(s: &String, at: Int) -> Int
fn md_emoji_count() -> Int
fn md_emoji_names() -> String
fn md_emoji_name_offsets() -> String
fn md_emoji_glyphs() -> String
fn md_emoji_glyph_offsets() -> String
fn md_emoji_offset(table: &String, i: Int) -> Int
fn md_emoji_cmp(a: &String, b: &String) -> Int
fn md_emoji(name: &String) -> String
fn md_footnote_index(ctx: &MdCtx, id: &String) -> Int
fn md_heading_attrs(text: &String, id_out: &mut List<String>, class_out: &mut List<String>) -> String
fn md_bytes_eq_at(s: &String, at: Int, prefix: &String) -> Bool
fn md_contains_text(haystack: &String, needle: &String) -> Bool
fn md_node_html(kinds: &mut List<Int>, texts: &mut List<String>, dchars: &mut List<Int>, dcounts: &mut List<Int>, dopen: &mut List<Bool>, dclose: &mut List<Bool>, html: &String) -> Unit
fn md_node_insert(kinds: &mut List<Int>, texts: &mut List<String>, dchars: &mut List<Int>, dcounts: &mut List<Int>, dopen: &mut List<Bool>, dclose: &mut List<Bool>, at: Int, html: &String) -> Unit
fn md_process_emphasis(kinds: &mut List<Int>, texts: &mut List<String>, dchars: &mut List<Int>, dcounts: &mut List<Int>, dopen: &mut List<Bool>, dclose: &mut List<Bool>) -> Unit
fn md_is_valid_tag(inner: &String) -> Bool
fn md_inline(ctx: &mut MdCtx, s: &String) -> String
fn md_inline_plain(ctx: &mut MdCtx, s: &String) -> String
fn md_line_indent(line: &String) -> Int
fn md_line_blank(line: &String) -> Bool
fn md_dedent(line: &String, count: Int) -> String
fn md_expand_prefix_tabs(line: &String) -> String
fn md_preprocess(s: &String) -> List<String>
fn md_fence(line: &String, ch: &mut List<Int>, info: &mut List<String>) -> Int
fn md_atx_heading(line: &String, level: &mut List<Int>) -> String
fn md_is_thematic_break(line: &String) -> Bool
fn md_setext_level(line: &String) -> Int
fn md_quote_content(line: &String) -> String
fn md_is_quote_line(line: &String) -> Bool
fn md_list_marker(line: &String, kind: &mut List<Int>, marker: &mut List<Int>, start_num: &mut List<Int>, content_indent: &mut List<Int>) -> Int
fn md_split_table_row(line: &String) -> List<String>
fn md_table_alignments(line: &String) -> List<Int>
fn md_contains_pipe(line: &String) -> Bool
fn md_html_tag_name(content: &String) -> String
fn md_is_block_tag(name: &String) -> Bool
fn md_is_lone_tag(content: &String) -> Bool
fn md_is_html_block_start(line: &String) -> Bool
fn md_alert_kind(quote_lines: &List<String>) -> String
fn md_is_def_marker(line: &String) -> Bool
fn md_render_def_list(ctx: &mut MdCtx, lines: &List<String>, pos: &mut List<Int>) -> String
fn md_is_refdef_sentinel(line: &String) -> Bool
fn md_blocks(ctx: &mut MdCtx, lines: &List<String>, tight: Bool) -> String
fn md_paragraph_interrupted(line: &String) -> Bool
fn md_render_table(ctx: &mut MdCtx, lines: &List<String>, pos: &mut List<Int>) -> String
fn md_render_list(ctx: &mut MdCtx, lines: &List<String>, pos: &mut List<Int>) -> String
fn md_collect_refs(ctx: &mut MdCtx, lines: &mut List<String>) -> Unit
fn md_refdef_replacement(line: &String) -> String
fn md_new_ctx(escape_raw: Bool) -> MdCtx
fn md_render(s: &String, escape_raw: Bool) -> String
fn md_to_html(s: &String) -> String
fn md_to_html_escaped(s: &String) -> String
fn md_headings(s: &String) -> List<MdHeading>
fn md_links(s: &String) -> List<MdLink>
fn md_plain_text(s: &String) -> String
fn md_split_front_matter(s: &String) -> MdFrontMatter
fn md_toc(s: &String, max_level: Int) -> String
```
