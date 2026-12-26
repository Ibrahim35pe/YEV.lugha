# `std/markdown.yev`

YEV standard library: Markdown to HTML (written in YEV).

A documented subset of CommonMark plus the common GitHub
extensions, written in YEV. Supported:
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
footnote references, and :emoji: shortcodes (common set).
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
* Tabs are expanded to spaces (4-column stops) up front,
including inside code blocks.
* Link reference definitions inside list items are not
collected (top level and blockquotes are).
* Emphasis matching is a simplified delimiter search, not the
full CommonMark delimiter-stack algorithm; pathological
nesting such as "*a **b* c**" may differ.
* Emoji shortcodes cover a common subset, not GitHub's full
table; unknown names stay literal.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, the example below imports:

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

59 top-level functions. Methods on the types above are documented by their declarations in `std/markdown.yev` and by `yevc doc std/markdown.yev`.

```text
fn md_join_pieces(parts: &List<String>) -> String
fn md_escape_html(s: &String) -> String
fn md_escape_attr(s: &String) -> String
fn md_trim(s: &String) -> String
fn md_lower_ascii(s: &String) -> String
fn md_int_to_string(n: Int) -> String
fn md_slug(text: &String) -> String
fn md_unique_slug(ctx: &mut MdCtx, text: &String) -> String
fn md_is_punct(b: Int) -> Bool
fn md_is_alnum(b: Int) -> Bool
fn md_codepoint_string(cp: Int) -> String
fn md_decode_entity(body: &String) -> String
fn md_entity_len(s: &String, at: Int) -> Int
fn md_normalize_ref(id: &String) -> String
fn md_ref_lookup(ctx: &MdCtx, id: &String) -> Int
fn md_find_bracket_close(s: &String, open: Int) -> Int
fn md_unescape(s: &String) -> String
fn md_parse_link_target(s: &String, at: Int, url: &mut List<String>, title: &mut List<String>) -> Int
fn md_render_link(ctx: &mut MdCtx, s: &String, open: Int, is_image: Bool, out: &mut List<String>) -> Int
fn md_find_em_close(s: &String, from: Int, delim: Int, count: Int) -> Int
fn md_autolink_at(s: &String, at: Int) -> Int
fn md_emoji(name: &String) -> String
fn md_footnote_index(ctx: &MdCtx, id: &String) -> Int
fn md_heading_attrs(text: &String, id_out: &mut List<String>, class_out: &mut List<String>) -> String
fn md_contains_text(haystack: &String, needle: &String) -> Bool
fn md_inline(ctx: &mut MdCtx, s: &String) -> String
fn md_inline_plain(ctx: &mut MdCtx, s: &String) -> String
fn md_line_indent(line: &String) -> Int
fn md_line_blank(line: &String) -> Bool
fn md_dedent(line: &String, count: Int) -> String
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
fn md_is_html_block_start(line: &String) -> Bool
fn md_alert_kind(quote_lines: &List<String>) -> String
fn md_is_def_marker(line: &String) -> Bool
fn md_render_def_list(ctx: &mut MdCtx, lines: &List<String>, pos: &mut List<Int>) -> String
fn md_blocks(ctx: &mut MdCtx, lines: &List<String>, tight: Bool) -> String
fn md_paragraph_interrupted(line: &String) -> Bool
fn md_render_table(ctx: &mut MdCtx, lines: &List<String>, pos: &mut List<Int>) -> String
fn md_render_list(ctx: &mut MdCtx, lines: &List<String>, pos: &mut List<Int>) -> String
fn md_collect_refs(ctx: &mut MdCtx, lines: &mut List<String>) -> Unit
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
