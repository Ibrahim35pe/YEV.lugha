# Closure 63-b — std libraries quality

Scope: 6 libraries not covered by the batch 59–62
library tracks — `toml`, `yaml`, `xml`, `markdown`,
`template`, `smtp` (excluding track C's
gfx/text/ui/animation/graphics3d). Method: differential
oracles (Python `tomllib` / PyYAML / `ElementTree` /
`email`, CommonMark/GFM expectations, Jinja/Python
arithmetic), the units' own documented contracts,
Arabic/UTF-8 edge cases, overflow/INT_MIN and
invalid-input acceptance. This closes the remainder
closure62-a named for the std tracks: prefix/byte
slices in std units that trap on multi-byte text.
Every defect below was verified by running it before
fixing. Additions only, no new units (still 118), no
app, no push.

## Fixed (6 libraries)

1. **toml** — any multi-byte character in a string
   trapped the parser: `"مرحبا" = "عالم"`, a literal
   or multi-line Arabic value, and serializing an
   Arabic key/value all died with "string slice is
   not on a UTF-8 character boundary", because string
   bytes were copied with `slice(pos, pos + 1)`.
   Bytes are copied with `byte_string(byte_at(...))`
   (identical bytes). The rest of the TOML matrix
   matched `tomllib` (underscores, leading zeros,
   DEL/control rejection in strings and comments,
   leap-second/offset rejection, duplicate/redefined
   tables, INT_MIN decimal; signed hex is invalid
   TOML and stays refused, TOML 1.1 inline-table and
   `\x` forms stay accepted as documented).
2. **yaml** — `a: مرحبا` trapped while
   `name: مرحبا` worked: the document-marker test
   `content.slice(0, 4) == "--- "` cut inside the
   first Arabic character whenever the bound landed
   mid-character. The same pattern in directive
   (`%YAML `/`%TAG `), tag-prefix and anchor-marker
   tests is now a byte-wise `yaml_bytes_eq_at`.
   Explicit core tags did not resolve quoted scalars:
   `!!int "12"`, `!!bool "true"`, `!!float "1.5"` and
   `!!null "~"` were errors (PyYAML resolves them);
   they resolve now, core-schema spellings only
   (`!!bool yes` stays an error). Dump/parse
   round-trips of tricky strings (Arabic, emoji,
   `yes`/`~`/`---`, controls, trailing spaces) and
   the core-schema typing matrix matched.
3. **xml** — Arabic text, attribute values, element
   names and character references (`&#x645;`) trapped
   the parser/serializer the same way as toml, in
   text, CDATA, comment, PI, attribute, entity/DTD
   expansion and escape paths; all byte copies are
   `byte_string` now, and prefix/search tests
   (`xml_starts_with`, markup find, `//` paths,
   `xmlns:`, the `]]>` escape check) are byte-wise.
   Arabic documents now parse, serialize, pretty
   print, and answer find/xpath/DTD-entity queries.
   Invalid character references, duplicate
   attributes, `--` in comments, `]]>` in text and
   attribute whitespace normalisation matched
   `ElementTree`; namespaces stay unresolved as
   documented.
4. **markdown** — an Arabic heading (`# مرحبا`)
   trapped rendering; byte copies in slug/inline
   paths and fixed-width prefix tests (autolink
   `http://`/`www.`, raw-HTML block starts, `$$`
   math, list-item body tags, inline comment/CDATA/PI
   scans) are byte-wise now. Arabic headings slug to
   Arabic anchors, tables/TOC/plain-text/links and
   bare autolinks around Arabic render correctly.
   Entities (`&#0;` → replacement), reference-label
   case folding (Σ/ς), task lists and link titles
   matched expectations.
5. **template** — `replace`/`split`/`startswith`/
   `endswith`/`find`/`in` and the for-tag ` in ` /
   ` if ` scans trapped on Arabic text (search-loop
   slices); they are byte-wise now. Int arithmetic
   trapped on overflow instead of reporting a
   template error: `INT_MAX + 1`, `INT_MIN - 1`,
   `INT_MAX * 2`, `-INT_MIN`, `INT_MIN|abs`, `2 ** 63`,
   `INT_MIN // -1` (and `INT_MIN % -1` is 0, as in
   Python). `sum` accumulated in Float, losing
   integers past 2^53 and trapping past Int::MAX; it
   is an exact checked Int sum now. `range(INT_MAX)`
   routed the bound through Float and trapped in
   `toInt`; Int arguments stay Int and the advance
   cannot overflow. Float `//`/`%` trapped whenever
   the quotient left the Int range (`1e300 % 7`);
   `%` is an exact fmod reduction (1.0 / 6.0 for
   ±1e300 % 7, matching Python), `**` guards its
   exponent before `toInt` (NaN/huge exponents
   trapped in the guard itself) and accepts negative
   integer exponents, and `round` no longer traps or
   loops on huge values/precisions.
6. **smtp** — an EHLO `SIZE` reply with a huge digit
   run trapped in `smtp_parse_int`; it saturates at
   Int::MAX. An address literal with non-ASCII
   (`a@[مرحبا]`) trapped slicing the five tag bytes
   instead of returning false; the `IPv6:` tag test
   is byte-wise. Address validation (quoted local
   parts, label rules, IPv4/IPv6 literals), reply
   parsing (bare `250`, multiline code mismatch),
   RFC 2047 Arabic header encoding and
   quoted-printable trailing-whitespace encoding
   matched the oracles.

## Audited, no defect found (documented semantics kept)

- **toml/yaml** — float literals are accumulated by
  repeated multiplication, so a template/YAML
  `1e100` is not the correctly rounded binary64
  (visible only through exact remainder probes);
  correctly-rounded decimal parsing is a larger
  change than this batch and was left as-is.
- **yaml** — `0b101` stays a string and `017` is 17
  (YAML 1.2 core schema, not PyYAML's 1.1 typing);
  duplicate keys and undefined aliases are errors.
- **xml** — unbound prefixes and `xmlns:xml` with a
  wrong URI are accepted, as documented (namespaces
  are not resolved).
- **markdown** — a pipe inside a code span in a
  table cell still splits the cell (GFM requires
  `\|` there).

## Verification

`scripts/check_closure63_b.py`: fix markers, 118
units, Python oracles (`tomllib`, PyYAML,
`ElementTree`, float/int arithmetic) and one probe
per unit asserting every fix plus Arabic behaviour —
**0 failures**, with yevc built fresh in this
worktree (`CARGO_TARGET_DIR=/tmp/yev63b-target cargo
build --release`). The six units'
`examples/std/*.yev` run clean. Existing checks:
`check_closure54_b` 0 failures, `check_closure62_b`
0 failures; `check_closure51_b` has the same single
pre-existing failure on the untouched base (stale
http SameSite expectation after batch 62), and
`check_closure_formats` has two pre-existing
markdown failures verified against the base file
(blockquote reference definition, front-matter
trailing newline). `docs/std/` pages for the five
units with new helpers were regenerated; the
regenerator's unrelated `gfx`/`kv`/index changes
were left for their tracks.
