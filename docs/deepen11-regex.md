# Deepen wave 11 — regex Unicode (replacement track)

Unit touched: `std/regex.yev` only, plus this file and
`scripts/check_deepen11_regex.py`. Nothing pushed; work left
uncommitted in the detached wave-11 worktree. The blocked
tracks (generic classes, YAML/Markdown/Template,
docs/examples) were not attempted.

Standard applied (Ibrahim, 2026-12-25): the FULL requirement
in both spec documents plus competitor parity — not a
self-declared subset. Regex is not named in either document;
it sits under `yev.text` (spec 20.2, text handling, whose
length is defined by Unicode) and the mobile document's
requirement for unified Unicode handling with Arabic RTL and
mixed text. Competitor target: Python `re`, Rust `regex`,
Go `regexp` (RE2). Unmet items are split into **(a) closable
here, not yet done** and **(b) externally blocked / by
design**. The unit is **PARTIAL**, not complete-in-full: the
wave-10 Unicode gap is closed, but the (a) list below is
real.

Verification: `scripts/check_deepen11_regex.py` — 402 REF
comparisons. References are independent of the YEV code:
Python `re` for leftmost-first spans and capture groups
(randomised corpus over Arabic/Greek/astral/digit/space
pools), brute-force `re.fullmatch` over substrings for
leftmost-longest spans, Python `unicodedata` 15.0.0 for the
embedded tables (all 1,114,112 codepoints: the only
category differences are 627 codepoints unassigned in
Unicode 15.0 and assigned in the embedded 15.1.0 tables;
fold pairs agree with `str.casefold` wherever that is a
single codepoint), hand-computed expectations for the
declared divergences and for invalid UTF-8, and an
outside-developer trial (Arabic log parse, word iterator,
number masking by replacement function, Arabic key=value
split, multi-pattern search). Existing suites re-run:
`check_deepen10_std` (328 REF), `tests/deepen_std`
(551 checks), `cargo test` 78/78, `check_engines5`
(all-std coexistence, 80 modules). All passed.

## std/regex.yev — PARTIAL

Met now (wave 11 additions; wave-10 surface preserved):

- **Codepoint semantics.** Matching is by Unicode
  codepoint, not byte: `.` consumes one whole codepoint
  (Arabic letter, combining mark, astral character),
  literals and class ranges hold codepoints above 255
  (`[α-ω]`, `[\u0600-\u06FF]`, astral ranges), nested
  classes and `&&` intersection work over codepoint range
  sets, negated classes match any other codepoint
  including newline. Spans and captures remain **byte
  offsets** into the original text, so slicing with a span
  yields the matched substring exactly as before.
- **Predefined classes are Unicode.** `\d` = category Nd
  (Arabic-Indic, Extended Arabic-Indic, Devanagari,
  fullwidth digits match; superscript two and Roman
  numerals do not). `\s` = White_Space property (NBSP,
  U+2003, U+202F, U+3000, NEL match; U+001C does not).
  `\w` = UTS #18 word set (Alphabetic + Mark + Nd + Pc +
  Join_Control), the Rust `regex` definition: Arabic
  letters and vowel marks, combining marks, undertie and
  ZWNJ are word characters; superscript two is not.
  Negations `\D \W \S` are exact complements. `(?a)`
  selects ASCII-only `\d/\w/\s/\b` and ASCII folding
  (Python `re.ASCII`); `(?u)` restores Unicode.
- **`\b` / `\B`** use the same word set in the current
  mode, evaluated on the codepoints before/after the
  position: `\bسلام\b` finds the Arabic word, and there
  is no boundary between a letter and its vowel mark.
- **Case-insensitivity** is Unicode simple case folding,
  for literals and classes, closure before negation
  (`(?i)[^k]` excludes the Kelvin sign too): sigma /
  Sigma / final sigma equate, `k` matches Kelvin sign,
  `s` matches long s, `ß` matches `ẞ` but never `SS`,
  dotted capital I (U+0130) matches only itself. Arabic
  has no case, so `(?i)` leaves Arabic unchanged and
  presentation forms are not folded to standard letters.
- **Embedded Unicode data with version and source:**
  general-category ranges for all 30 categories, the
  Alphabetic and White_Space properties, the UTS #18 word
  ranges, and simple case-folding pairs, generated from
  the Unicode Character Database **15.1.0** files
  `UnicodeData.txt`, `DerivedCoreProperties.txt`,
  `PropList.txt`, `CaseFolding.txt`.
  `regex_unicode_version()` returns `"15.1.0"`;
  `regex_is_unicode_word_cp` / `_digit_cp` / `_space_cp`
  expose the predicates.
- **`\p{...}` / `\P{...}`** (Rust/Go parity; Python has
  none): general category by short (`Lu`), major (`L`) or
  long (`Uppercase_Letter`) name, plus `Alphabetic`,
  `White_Space`, `Any`, inside and outside classes.
  Unknown names are invalid patterns, never empty classes.
- **Invalid UTF-8 is explicit.** A pattern that is not
  strictly valid UTF-8 (overlong, surrogate, truncated)
  compiles to `None`. In the text, each invalid byte is
  one pseudo-codepoint unit: `.`, negated classes and
  `\D/\W/\S` match it; literals and positive classes
  never do; it is non-word for `\b`; spans count its one
  byte, so replace/split preserve invalid bytes outside
  matches byte for byte. `regex_is_valid_utf8` checks
  strictly. (Go substitutes U+FFFD, conflating an invalid
  byte with a real replacement character; Rust `&str`
  cannot hold invalid UTF-8 at all.)
- **Leftmost-first mode** (`regex_compile_first`,
  `regex_compile_options`): alternation order and
  greedy/lazy quantifiers decide the span and captures,
  as in Python/Rust, via Pike-VM thread cutting. The
  default remains leftmost-longest; lazy quantifiers now
  reverse split priority in both modes (capture order in
  longest mode, span in first mode).
- **`regex_split_with_captures`** (Python `re.split`
  form: pieces with capture groups inserted; a
  non-participating group is `""`, where Python uses
  `None`), **`regex_split_limit`** (Rust `splitn`),
  **`regex_replace_limit`** (Python `re.sub` count).
- **Find iterator** (`regex_find_iter`,
  `regex_find_next`, `regex_find_next_captures`): lazy,
  one match at a time, empty matches advance one
  codepoint, exhaustion is sticky.
- **Replacement by function** (`regex_replace_all_fn`,
  `regex_replace_first_fn`): the closure receives the
  flattened capture byte spans and the text; its return
  value is inserted literally.
- **Multi-pattern set** (`regex_set_compile` /
  `_first` / `_mode`, `regex_set_matches`,
  `regex_set_is_match`, `regex_set_search`,
  `regex_set_len`): Rust `RegexSet`-style; best match is
  declared as leftmost, then longest, then lowest pattern
  index. An invalid member pattern makes the whole set
  `None`; an empty set matches nothing.
- Also: `\u{...}` / `\x{...}` braced escapes, negated
  POSIX classes `[[:^alpha:]]` (POSIX definitions stay
  ASCII, as in Rust/Go), verbose mode skips
  Pattern_White_Space (White_Space except NBSP, UTS #18),
  `regex_escape` passes non-ASCII codepoints through
  whole, word-search helpers use the Unicode word set.
- Engine guarantees kept: Thompson NFA / Pike VM, linear
  time in text × pattern, no catastrophic backtracking
  (verified on `(س+)+$`), hostile-pattern caps (states,
  repeat counts, nesting depth), invalid patterns compile
  to `None`.

Declared divergences between the competitors, and the
choice made here:

| Behaviour | Python `re` | Rust `regex` | Go RE2 | YEV |
|---|---|---|---|---|
| `\w` combining mark | no | yes | ASCII only | yes (Rust) |
| `\w` superscript ² | yes | no | no | no (Rust) |
| `\s` U+001C | yes | no | no | no (Rust) |
| `\d/\w/\s` default | Unicode | Unicode | ASCII | Unicode |
| `(?i)i` vs İ/ı | matches | no | no | no (simple fold) |
| `$` before final `\n` | yes | no | no | no |
| `\p{...}` | none | yes | yes | categories only |
| invalid UTF-8 text | n/a (`str`) | n/a (`&str`) | U+FFFD | pseudo-unit |
| default span | leftmost-first | leftmost-first | leftmost-first | leftmost-longest, first mode opt-in |

Behaviour changes from wave 10 (additions-only API; the
semantics change is the wave-10 named gap being closed):
`.` and classes now consume codepoints, so a pattern that
relied on matching individual UTF-8 bytes (e.g. `.` twice
for one Arabic letter, or a class of continuation bytes)
matches differently; `\d/\w/\s/\b` and `(?i)` are Unicode
instead of ASCII (`(?a)` restores the ASCII definitions,
but not byte matching); a pattern containing invalid
UTF-8 bytes is now invalid instead of matching those
bytes literally; lazy quantifiers affect capture priority
in longest mode. ASCII patterns on ASCII text are
unchanged. `Regex` gained fields (`leftmost_first`,
`word_ranges`); external struct literals need them (none
exist in this repo).

Unmet (a) closable here, not yet done:

- `\p{...}` script and other property names
  (`\p{Arabic}`, `\p{Emoji}`, `gc=`/`sc=` forms) — only
  general categories, Alphabetic, White_Space and Any are
  embedded; the rest are invalid patterns today.
- True byte mode (Rust `(?-u)` / `regex::bytes`): matching
  arbitrary invalid bytes literally, byte classes. Here
  `(?-u)` means ASCII definitions over codepoints.
- Full case folding (multi-codepoint: `ß` = `SS`,
  `ﬀ` = `ff`) and Turkic/locale folding; simple folding
  only. Normalisation-insensitive matching (precomposed
  vs combining sequences) is not offered.
- Grapheme-cluster matching: `.` is one codepoint, not
  one grapheme (spec 20.2 declares a grapheme interface
  for text length; regex does not use it).
- `\b{start}` / `\b{end}` and other UTS #18 boundary
  assertions; Unicode capture-group names (ASCII only);
  empty class `[]` / `[^]`; CRLF mode `(?R)`; a
  `$`-before-trailing-newline option distinguishing
  `\Z` from `\z` (both are absolute end here).
- POSIX submatch-longest capture semantics in longest
  mode (captures follow priority order among longest
  paths, as declared in the unit header).
- Performance shape: search simulates per start position
  (O(text² × states) worst case); a single-pass Pike scan
  would fix it. Compiling `\w`/`\p{...}` rebuilds and
  encodes the embedded range tables each time, and
  `{m,n}` re-parses its atom per copy, so large repeats
  of Unicode classes are compile-time expensive (bounded
  by the state cap).
- Set API has no captures or find-all iterator across the
  set; replacement-by-function has no count limit;
  the find iterator has no start-offset constructor.

Unmet (b) externally blocked / by design:

- Backreferences, lookaround, possessive quantifiers and
  atomic groups: excluded by design, matching RE2/Rust
  `regex` and its linear-time guarantee. A gap against
  Python `re`/PCRE only.
- Nothing in the Unicode work itself is externally
  blocked: the tables are embedded, so no platform or
  runtime primitive is missing. Updating the embedded
  data past UCD 15.1.0 is a regeneration step, not a
  blocker.

## Numbers

- `check_deepen11_regex.py`: 402 REF comparisons, all
  passing (randomised first-mode vs Python `re`,
  randomised longest-mode vs brute-force reference,
  curated Unicode/divergence cases, invalid-UTF-8 cases,
  table verification over all codepoints, iterator /
  split-captures / replacement-function / set cases,
  outside-developer trial).
- Changed: `std/regex.yev` (2086 → ~4750 lines, of which
  ~2600 are the embedded UCD 15.1.0 tables), new
  `scripts/check_deepen11_regex.py`, this file. No
  compiler/runtime changes; nothing pushed, nothing
  committed.
