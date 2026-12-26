# Closure: YAML / Markdown / Template

Verdict: **classification (3) for all three units** — the
previously blocked completeness work is implemented and verified
against independent references, but each unit still has named
residuals that are closable here, listed at the end. Nothing is
blocked by execution risk any more; Ibrahim confirmed this track
by name. No device proof is involved (pure computation), so (2)
does not apply.

Spec basis: neither YEV specification PDF names a YAML, Markdown
or template library (the only "template" in Draft 0.2 is the text
`format(template, values)` function, covered by the text
closure). `docs/SPEC_COVERAGE.md` listed "YAML/Markdown/Template
completeness" as blocked pending Ibrahim's confirmation. The bar
is therefore competitor parity: YAML 1.2 + PyYAML's 1.1 type
tags, CommonMark + GFM + common extensions, Jinja2 semantics.

Evidence: `scripts/check_closure_formats.py` — **158 reference
comparisons, all passing**, against PyYAML 6.0.1, Python
commonmark, and Jinja2 3.1.6 (autoescape + loopcontrols), plus
an outside-developer trial (YAML config → Markdown body with a
footnote → template page, Arabic throughout). Existing
`tests/auto2_std` still passes in full (239 checks); two
expectations were updated where the old behaviour was the gap
itself (directives/`!!timestamp` were "invalid documents";
`truncate` now follows Jinja's leeway semantics).

## YAML (`std/yaml.yev`)

Already present: block/flow styles, plain/single/double/block
scalars, core-schema typing, anchors/aliases/merge keys,
explicit keys, non-string keys, multi-document streams,
canonical emitter with round-trip quoting.

Added in this pass:

- Directives: `%YAML` (1.x accepted, other majors rejected),
  `%TAG` handle registration with duplicate-handle rejection,
  reserved directives ignored per spec, directives must be
  followed by `---`. Anchors and handles are per-document
  (an alias into a previous document is now an error — a real
  defect fixed).
- Tags preserved: local `!tag`, verbatim `!<...>`, and
  `%TAG`-expanded tags are kept on the value (`YamlValue.tag`,
  `yaml_tag`/`yaml_tagged`) and re-emitted by `yaml_dump` /
  `yaml_dump_flow`, like go-yaml's Node API. Core tags
  `!!str/!!int/!!float/!!bool/!!null/!!seq/!!map` force and
  validate the kind (a mismatched core tag is an error — the
  prefix-length check that let `!!int hello` through as a
  retained tag was a real defect, fixed).
- YAML 1.1 type tags: `!!binary` (base64 decoded to a byte
  string, re-encoded on dump), `!!timestamp` (validated ISO
  text, kept as a tagged string — there is no timestamp kind),
  `!!set` (sequence of keys), `!!omap` (mapping, duplicates
  rejected), `!!pairs` (sequence of single-pair mappings).
- Single-pair flow mappings in flow sequences (`[a: b, c]`),
  complex explicit keys on following indented lines
  (`?` alone), null keys (`: value`), tags on nested blocks
  and block scalars (`key: !custom` + indented mapping,
  `--- !!map`).

Verified: emitter output re-parsed by PyYAML equals the
expected value for every case (binary/set/omap/pairs/timestamp
included), dump→parse round-trip equality inside YEV, 13
invalid documents rejected, multi-document stream with a
directive-headed third document.

Residuals (3): recursive anchor structures are an error (the
value tree cannot cycle; go-yaml's Node can), plain-scalar
multiline complex keys beyond the explicit-`?` form, and full
official YAML test-suite compliance is unproven — verification
is against PyYAML on the enumerated surface, not the suite.
Intentional core-schema differences stay: `yes/no/on/off` are
strings, `0777` is decimal, plain timestamps are strings,
duplicate keys are an error (PyYAML keeps the last).

## Markdown (`std/markdown.yev`)

Already present: ATX/setext headings with GitHub ids,
paragraphs, thematic breaks, fenced/indented code, blockquotes,
nested tight/loose lists, task lists, GFM tables, link
reference definitions, raw HTML blocks, code spans,
emphasis/strong, strikethrough, links/images/autolinks,
entities, hard breaks, escaped variant, headings/links/slug/
plain-text extraction.

Added in this pass:

- Footnotes: `[^id]` references (numbered by first use,
  duplicate references suffixed), definitions with indented
  continuations, collected `<section class="footnotes">` with
  backrefs.
- Definition lists (`Term` / `: definition`, multiple
  definitions and terms).
- GitHub alerts (`> [!NOTE|TIP|IMPORTANT|WARNING|CAUTION]`).
- Math: `$inline$`, `\(inline\)`, `$$display$$` blocks —
  content escaped into `math` span/div classes for
  KaTeX/MathJax; not typeset here.
- `==highlight==`, `~subscript~`, `^superscript^`, `:emoji:`
  shortcodes (common subset, unknown names stay literal).
- Heading attributes `{#id .class}` (ATX and setext;
  `md_headings` agrees).
- Link reference definitions inside blockquotes are collected
  (and removed from the quote).
- HTML blocks use the CommonMark end conditions:
  script/pre/style/textarea to their closing tag, comments to
  `-->`, `<?` to `?>`, declarations to `>`, CDATA to `]]>`.
- Numeric/named entities are decoded (`&#169;` → ©) instead of
  passed through (a real defect vs CommonMark, fixed).
- `md_toc` (nested TOC HTML) and `md_split_front_matter`
  (opt-in; `md_to_html` does not strip front matter implicitly).

Verified: exact HTML equality with Python commonmark on the
CommonMark subset (after stripping YEV heading ids), expected
fragments for every extension, TOC/front-matter checks.

Residuals (3): emphasis is a simplified delimiter search, not
the full CommonMark delimiter-stack algorithm (pathological
nesting such as `*a **b* c**` differs); link reference
definitions inside list items are not collected; emoji
shortcodes cover a common subset, not GitHub's full table;
tabs are expanded up front including inside code blocks; full
official CommonMark spec-suite compliance is unproven.

## Template (`std/template.yev`)

Already present: output with autoescaping and `|safe`,
whitespace control, comments, if/elif/else, for/else with
`loop.index/index0/first/last/length`, set, include,
extends/block/`super()`, raw, expressions with arithmetic/
comparisons/logic/`in`/tests, a first filter set, strict mode.
Templates still cannot execute code, call host functions, or
read files — only the context, the fixed filters/tests/methods,
and the named templates passed in.

Added in this pass:

- Macros with positional/keyword arguments, defaults,
  `varargs`/`kwargs`; `{% call %}` with `caller(...)`;
  `{% import "x" as ns %}` and `{% from "x" import m as n %}`,
  with/without context.
- `namespace(...)` objects and `{% set ns.attr = ... %}`
  (persists across loop iterations).
- Loop controls `{% break %}`/`{% continue %}` (Jinja
  loopcontrols), tuple unpacking (`for k, v in ...`),
  filtered iteration (`for i in xs if cond`), and
  `loop.revindex/revindex0/previtem/nextitem/depth/depth0/
  cycle(...)/changed(...)`.
- Block capture `{% set x %}...{% endset %}`, filter blocks,
  `{% with a = 1 %}`.
- Inline conditional (`a if cond else b`), `~` concatenation,
  keyword arguments in calls and filters, `range`/`dict`
  globals, and a fixed method set (string
  upper/lower/title/capitalize/strip/lstrip/rstrip/split/
  rsplit/join/replace/startswith/endswith/find/format, mapping
  keys/values/items/get, list index/count). Unary minus now
  binds looser than filters (`-5 | abs` is `(-5) | abs`, as in
  Jinja — a real defect, fixed).
- Tests: odd/even/divisibleby/eq/ne/lt/le/gt/ge/in/lower/
  upper/sameas/escaped/sequence, with arguments.
- Filters: sort/unique/groupby/map/select/reject/selectattr/
  rejectattr/sum/min/max/batch/slice/dictsort/items/attr,
  wordcount/wordwrap/center/indent/striptags/urlize,
  tojson (json.dumps separators), filesizeformat, format,
  xmlattr, forceescape, abs, round; join gains `attribute`,
  replace gains `count`, truncate gains Jinja
  killwords/end/leeway semantics.
- `tpl_render_opts` with Jinja `trim_blocks`/`lstrip_blocks`
  (`{%+ ... %}` opts out per tag).

Verified: 31 templates + 4 named-template cases + both
whitespace options rendered identically by Jinja2 with the same
context (modulo the documented boolean spelling), covering
every addition above.

Residuals (3): no custom filters/tests or host functions (by
design — the safety boundary), no `{% do %}`, no
cycler/joiner/lipsum globals, namespace mutation through a
macro argument does not write back to the caller, method set is
a fixed subset (no arbitrary attribute calls), case filters are
ASCII-only. Documented differences stay: booleans render
`true/false`, `none` renders empty, printing a list/mapping is
an error.

## Classification summary

| Unit | Class | Why not (1) |
|---|---|---|
| `std/yaml.yev` | (3) | recursive anchors, full test-suite proof |
| `std/markdown.yev` | (3) | delimiter-stack emphasis, list-item ref defs, full emoji table, spec-suite proof |
| `std/template.yev` | (3) | do/cycler/joiner/lipsum, namespace-through-macro write-back, method subset |

No part was blocked by execution risk in this pass.
