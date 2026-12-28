# `std/regex.yev`

YEV standard library: regular expressions (written in YEV).

Engine: the pattern compiles to a Thompson NFA and matching
simulates all states in parallel (Pike VM for captures), so
match time is linear in text length x pattern size -- there
is no backtracking and no catastrophic exponential case
(unlike PCRE-style engines).

Unicode semantics (wave 11): matching is by Unicode
codepoint, not byte. '.' consumes one whole codepoint
(Arabic letter, combining mark, astral character), classes
and ranges hold codepoints above 255, and the predefined
classes are Unicode: \d is general category Nd, \s is the
White_Space property, and \w is the UTS #18 word set
(Alphabetic + Mark + Nd + Pc + Join_Control U+200C/U+200D),
which is the Rust `regex` definition. That differs from
Python `re`, whose \w excludes combining marks (so an
Arabic vowel mark is a word character here and in Rust,
not in Python) and includes Nl/No numerals; and from Go
RE2, whose \d/\w/\s are ASCII Perl classes. (?a) selects
ASCII-only \d/\w/\s/\b and ASCII case-insensitivity, like
Python re.ASCII; (?u) restores Unicode mode. \b/\B use the
same word set as \w in the current mode.
Case-insensitivity ((?i) or regex_compile_ci) uses Unicode
case folding: pattern "k" also matches "K" and the
Kelvin sign, Greek sigma matches Sigma and final sigma,
and literal atoms use full folding (closure18), so sharp
s also matches the two letters "ss"/"SS" and vice versa;
dotted capital I (U+0130) matches only itself
(Python re additionally equates it with i/I/dotless i).
Arabic script has no case, so (?i) leaves Arabic literals
and classes unchanged; presentation forms are not folded
to their standard letters.
Embedded Unicode data: general-category ranges for all 30
categories, the Alphabetic and White_Space properties, and
simple case-folding pairs, generated from the Unicode
Character Database 15.1.0 files UnicodeData.txt,
DerivedCoreProperties.txt, PropList.txt and
CaseFolding.txt (regex_unicode_version() returns "15.1.0").
\p{...} / \P{...} accept a general category (short "Lu",
major "L", or long "Uppercase_Letter"), "Alphabetic",
"White_Space" and "Any", inside and outside classes, like
Rust regex / Go regexp (Python re has no \p). Wave 12 adds
every Unicode script: \p{Arabic}, \p{sc=Arab},
\p{Script=Arabic}, \p{scx=...} (Script_Extensions) and
\p{gc=Lu} / \p{General_Category=Lu} forms, plus the emoji
binary properties (Emoji, Emoji_Presentation,
Emoji_Modifier, Emoji_Modifier_Base, Emoji_Component,
Extended_Pictographic), all from UCD 15.1.0 Scripts.txt /
ScriptExtensions.txt / emoji-data.txt. Closure15 adds
every remaining binary property in PropList.txt and
DerivedCoreProperties.txt (Uppercase, Lowercase, Cased,
Math, Hex_Digit, ID_Start, XID_Continue, Grapheme_Extend,
Dash, Quotation_Mark, Pattern_Syntax, ...; 54 properties,
scripts/gen_regex_props.py), the short aliases (Upper,
Lower, Hex, AHex, Join_C, XIDS, ...), ASCII and Assigned,
and the \p{Property=true/false} form. Unknown names are
invalid patterns, never silently empty. Names match
loosely (case, '_'/'-'/space ignored, UTS #18).
\X matches exactly one grapheme cluster (UAX #29
GB1-GB999 including GB9c Indic conjuncts and GB11 emoji
ZWJ sequences, UCD 15.1.0), including a CRLF pair and
newline clusters; it never splits a cluster to let the
rest of the pattern match. regex_grapheme_spans /
_count / _clusters / _len_at / regex_is_grapheme_boundary
expose the same segmentation (spec 20.2 grapheme length).
An invalid UTF-8 byte is its own one-byte cluster.

Spans and captures are BYTE offsets into the original text
(end exclusive), exactly as before wave 11, so slicing the
text with a span yields the matched substring. Search
starts only at codepoint boundaries.

Invalid UTF-8 is explicit, never silently reinterpreted:
a pattern that is not valid UTF-8 (overlong forms,
surrogates and truncated sequences included) compiles to
None. In the TEXT, each invalid byte is one pseudo-
codepoint unit: '.' and negated classes / \D / \W / \S
match it, positive classes and literals never do, it is a
non-word character for \b, and spans still count its one
byte, so replace/split preserve invalid bytes outside
matches byte for byte. regex_is_valid_utf8 checks a string
strictly when the caller wants to reject such text.
(Rust &str patterns/texts cannot hold invalid UTF-8 at
all; Go substitutes U+FFFD, which conflates an invalid
byte with a real replacement character -- this engine
does not.)

Search shape (closure25): regex_search and friends find
the leftmost start in one left-to-right pass simulating
all candidate starts together (smallest start kept per
state and position), then run the anchored simulation at
that start -- O(text x states), not the historical
simulate-from-every-start O(text^2 x states). Spans and
captures are exactly the anchored engine's.
Mixed byte/Unicode patterns (closure25):
regex_compile_mixed compiles (?-u) scopes to byte atoms
('.' one raw byte, ASCII \d\w\s\b, byte classes,
raw-byte literals) inside the same NFA as the Unicode
atoms around them, (?u) switching back; the dispatcher
in std/regex_closure11.yev routes mixed patterns there
and searches every byte offset. Plain regex_compile
keeps (?-u) as ASCII definitions over codepoints.

Match semantics: by default leftmost-longest (POSIX-like):
regex_search finds the earliest start, and for that start
the longest end; lazy quantifiers (*?, +?, ??, {m,n}?)
then only order capture priority among longest paths.
regex_compile_first / regex_compile_options select
leftmost-first (Perl/Python-like) semantics, where
alternation order and greedy/lazy quantifiers decide the
span itself, as in Python re and Rust regex. Capture
groups follow priority order in both modes.

Supported: literals (any codepoint), '.' (any codepoint
except newline; (?s) also newline), \X (one grapheme
cluster), character classes
[a-z] [^...] with codepoint ranges, escapes, nested
classes [a-z[0-9]], intersection [a-z&&[^e]], POSIX
classes [[:alpha:]] and negated [[:^alpha:]] (ASCII
definitions, as in Rust/Go), predefined \d \w \s \D \W
\S and \p{...} \P{...} (also inside [...] ), anchors ^ $
(start/end of the whole text; $ does not match before a
trailing newline, unlike Python; (?m) makes them line
anchors), \A \z \Z, word boundaries \b \B, alternation
|, capturing groups (...), named groups (?P<name>...) and
(?<name>...) with ASCII names, non-capturing (?:...),
inline flags (?i) (?s) (?m) (?x) (?a) (?u) and scoped
(?i:...) / (?i-m:...), comment groups (?#...), quantifiers
* + ? {m} {m,} {m,n} {,n} with optional lazy '?', escapes
\n \t \r \f \v \a \e \0, \xHH, \uHHHH, \UHHHHHHHH,
\u{...} / \x{...} and \<punct> as the literal character.
Not supported, by design like RE2/Rust regex:
backreferences, lookaround, possessive quantifiers,
atomic groups. Invalid patterns compile to None -- never
a crash, never a silently different pattern.

## Status

**(3) not yet complete in the documents' full sense** — component `regex`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/regex.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/regex.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/regex.yev (see docs/std/regex.md).
// Build and run: yevc run examples/std/regex.yev
// Expected stdout:
// match=true
// no_match=false
import "../../std/regex.yev";

fn main() -> Int {
    println("match=" + to_string(regex_match_str(&"^yev-[0-9]+$", &"yev-42")));
    println("no_match=" + to_string(regex_match_str(&"^yev-[0-9]+$", &"yev-x")));
    return 0;
}
```

Output:

```output
match=true
no_match=false
```

## Types

- `struct Regex`
- `struct RegexParser`
- `struct RegexFindIter`
- `struct RegexSet`
- `struct RegexBytes`
- `struct RegexBytesParser`

## Constants

`REGEX_CHAR`, `REGEX_ANY`, `REGEX_CLASS`, `REGEX_SPLIT`, `REGEX_ASSERT_START`, `REGEX_ASSERT_END`, `REGEX_MATCH`, `REGEX_EPSILON`, `REGEX_SAVE`, `REGEX_ASSERT_WORD`, `REGEX_GRAPHEME`, `REGEX_BYTE_CLASS`, `REGEX_MAX_STATES`, `REGEX_MAX_REPEAT`, `REGEX_MAX_DEPTH`, `REGEX_GCB_OTHER`, `REGEX_GCB_CR`, `REGEX_GCB_LF`, `REGEX_GCB_CONTROL`, `REGEX_GCB_EXTEND`, `REGEX_GCB_ZWJ`, `REGEX_GCB_RI`, `REGEX_GCB_PREPEND`, `REGEX_GCB_SPACING_MARK`, `REGEX_GCB_L`, `REGEX_GCB_V`, `REGEX_GCB_T`, `REGEX_GCB_LV`, `REGEX_GCB_LVT`

## Functions

304 top-level functions. Methods on the types above are documented by their declarations in `std/regex.yev` and by `yevc doc std/regex.yev`.

```text
fn regex_new_state(p: &mut RegexParser, kind: Int, ch: Int) -> Int
fn regex_patch(p: &mut RegexParser, outs: &List<Int>, target: Int) -> Unit
fn regex_copy_ints(xs: &List<Int>) -> List<Int>
fn regex_peek(p: &RegexParser) -> Int
fn regex_decode_cp(s: &String, at: Int) -> (Int, Int)
fn regex_is_valid_utf8(s: &String) -> Bool
fn regex_prev_cp(s: &String, pos: Int) -> Int
fn regex_unit_len(s: &String, at: Int) -> Int
fn regex_encode_cp(cp: Int) -> String
fn regex_ranges_contains(ranges: &List<Int>, cp: Int) -> Bool
fn regex_ranges_add(ranges: &mut List<Int>, add_lo: Int, add_hi: Int) -> Unit
fn regex_ranges_union_into(dst: &mut List<Int>, src: &List<Int>) -> Unit
fn regex_ranges_intersect(a: &List<Int>, b: &List<Int>) -> List<Int>
fn regex_ranges_negate(ranges: &List<Int>) -> List<Int>
fn regex_class_encode(p: &mut RegexParser, ranges: &List<Int>) -> Int
fn regex_class_bound(class_bytes: &String, at: Int) -> Int
fn regex_class_contains(class_bytes: &String, cp: Int) -> Bool
fn regex_unicode_version() -> String
fn regex_unicode_word_ranges() -> List<Int>
fn regex_unicode_digit_ranges() -> List<Int>
fn regex_unicode_space_ranges() -> List<Int>
fn regex_unicode_alphabetic_ranges() -> List<Int>
fn regex_unicode_fold_pairs() -> List<Int>
fn regex_unicode_ranges_Lu() -> List<Int>
fn regex_unicode_ranges_Ll() -> List<Int>
fn regex_unicode_ranges_Lt() -> List<Int>
fn regex_unicode_ranges_Lm() -> List<Int>
fn regex_unicode_ranges_Lo() -> List<Int>
fn regex_unicode_ranges_Mn() -> List<Int>
fn regex_unicode_ranges_Mc() -> List<Int>
fn regex_unicode_ranges_Me() -> List<Int>
fn regex_unicode_ranges_Nd() -> List<Int>
fn regex_unicode_ranges_Nl() -> List<Int>
fn regex_unicode_ranges_No() -> List<Int>
fn regex_unicode_ranges_Pc() -> List<Int>
fn regex_unicode_ranges_Pd() -> List<Int>
fn regex_unicode_ranges_Ps() -> List<Int>
fn regex_unicode_ranges_Pe() -> List<Int>
fn regex_unicode_ranges_Pi() -> List<Int>
fn regex_unicode_ranges_Pf() -> List<Int>
fn regex_unicode_ranges_Po() -> List<Int>
fn regex_unicode_ranges_Sm() -> List<Int>
fn regex_unicode_ranges_Sc() -> List<Int>
fn regex_unicode_ranges_Sk() -> List<Int>
fn regex_unicode_ranges_So() -> List<Int>
fn regex_unicode_ranges_Zs() -> List<Int>
fn regex_unicode_ranges_Zl() -> List<Int>
fn regex_unicode_ranges_Zp() -> List<Int>
fn regex_unicode_ranges_Cc() -> List<Int>
fn regex_unicode_ranges_Cf() -> List<Int>
fn regex_unicode_ranges_Cs() -> List<Int>
fn regex_unicode_ranges_Co() -> List<Int>
fn regex_unicode_ranges_Cn() -> List<Int>
fn regex_script_names() -> List<String>
fn regex_str_cmp(a: &String, b: &String) -> Int
fn regex_script_keys() -> List<String>
fn regex_script_key_indices() -> List<Int>
fn regex_script_index(key: &String) -> Int
fn regex_script_sc_chunk0(index: Int) -> List<Int>
fn regex_script_sc_chunk1(index: Int) -> List<Int>
fn regex_script_sc_chunk2(index: Int) -> List<Int>
fn regex_script_sc_chunk3(index: Int) -> List<Int>
fn regex_script_sc_chunk4(index: Int) -> List<Int>
fn regex_script_sc_chunk5(index: Int) -> List<Int>
fn regex_script_sc_chunk6(index: Int) -> List<Int>
fn regex_script_sc_chunk7(index: Int) -> List<Int>
fn regex_script_sc_by_index(index: Int) -> List<Int>
fn regex_script_scx_chunk0(index: Int) -> List<Int>
fn regex_script_scx_chunk1(index: Int) -> List<Int>
fn regex_script_scx_chunk2(index: Int) -> List<Int>
fn regex_script_scx_chunk3(index: Int) -> List<Int>
fn regex_script_scx_chunk4(index: Int) -> List<Int>
fn regex_script_scx_chunk5(index: Int) -> List<Int>
fn regex_script_scx_chunk6(index: Int) -> List<Int>
fn regex_script_scx_chunk7(index: Int) -> List<Int>
fn regex_script_scx_by_index(index: Int) -> List<Int>
fn regex_script_ranges(key: &String) -> Option<List<Int>>
fn regex_script_extensions_ranges(key: &String) -> Option<List<Int>>
fn regex_script_of_cp(cp: Int) -> String
fn regex_is_script_cp(cp: Int, name: &String) -> Bool
fn regex_unicode_emoji_ranges() -> List<Int>
fn regex_unicode_emoji_presentation_ranges() -> List<Int>
fn regex_unicode_emoji_modifier_ranges() -> List<Int>
fn regex_unicode_emoji_modifier_base_ranges() -> List<Int>
fn regex_unicode_emoji_component_ranges() -> List<Int>
fn regex_unicode_extended_pictographic_ranges() -> List<Int>
fn regex_gcb_extend_ranges() -> List<Int>
fn regex_gcb_spacing_mark_ranges() -> List<Int>
fn regex_gcb_control_ranges() -> List<Int>
fn regex_gcb_prepend_ranges() -> List<Int>
fn regex_gcb_l_ranges() -> List<Int>
fn regex_gcb_v_ranges() -> List<Int>
fn regex_gcb_t_ranges() -> List<Int>
fn regex_incb_consonant_ranges() -> List<Int>
fn regex_incb_linker_ranges() -> List<Int>
fn regex_incb_extend_ranges() -> List<Int>
fn regex_gcb_class(cp: Int) -> Int
fn regex_grapheme_no_break(cps: &List<Int>, classes: &List<Int>, start: Int, at: Int) -> Bool
fn regex_grapheme_len_at(text: &String, pos: Int) -> Int
fn regex_grapheme_spans(text: &String) -> List<Int>
fn regex_grapheme_count(text: &String) -> Int
fn regex_grapheme_clusters(text: &String) -> List<String>
fn regex_is_grapheme_boundary(text: &String, pos: Int) -> Bool
fn regex_prop_asciihexdigit_ranges() -> List<Int>
fn regex_prop_bidicontrol_ranges() -> List<Int>
fn regex_prop_caseignorable_ranges() -> List<Int>
fn regex_prop_cased_ranges() -> List<Int>
fn regex_prop_changeswhencasefolded_ranges() -> List<Int>
fn regex_prop_changeswhencasemapped_ranges() -> List<Int>
fn regex_prop_changeswhenlowercased_ranges() -> List<Int>
fn regex_prop_changeswhentitlecased_ranges() -> List<Int>
fn regex_prop_changeswhenuppercased_ranges() -> List<Int>
fn regex_prop_dash_ranges() -> List<Int>
fn regex_prop_defaultignorablecodepoint_ranges() -> List<Int>
fn regex_prop_deprecated_ranges() -> List<Int>
fn regex_prop_diacritic_ranges() -> List<Int>
fn regex_prop_extender_ranges() -> List<Int>
fn regex_prop_graphemebase_ranges() -> List<Int>
fn regex_prop_graphemeextend_ranges() -> List<Int>
fn regex_prop_graphemelink_ranges() -> List<Int>
fn regex_prop_hexdigit_ranges() -> List<Int>
fn regex_prop_hyphen_ranges() -> List<Int>
fn regex_prop_idsbinaryoperator_ranges() -> List<Int>
fn regex_prop_idstrinaryoperator_ranges() -> List<Int>
fn regex_prop_idsunaryoperator_ranges() -> List<Int>
fn regex_prop_idcompatmathcontinue_ranges() -> List<Int>
fn regex_prop_idcompatmathstart_ranges() -> List<Int>
fn regex_prop_idcontinue_ranges() -> List<Int>
fn regex_prop_idstart_ranges() -> List<Int>
fn regex_prop_ideographic_ranges() -> List<Int>
fn regex_prop_joincontrol_ranges() -> List<Int>
fn regex_prop_logicalorderexception_ranges() -> List<Int>
fn regex_prop_lowercase_ranges() -> List<Int>
fn regex_prop_math_ranges() -> List<Int>
fn regex_prop_noncharactercodepoint_ranges() -> List<Int>
fn regex_prop_otheralphabetic_ranges() -> List<Int>
fn regex_prop_otherdefaultignorablecodepoint_ranges() -> List<Int>
fn regex_prop_othergraphemeextend_ranges() -> List<Int>
fn regex_prop_otheridcontinue_ranges() -> List<Int>
fn regex_prop_otheridstart_ranges() -> List<Int>
fn regex_prop_otherlowercase_ranges() -> List<Int>
fn regex_prop_othermath_ranges() -> List<Int>
fn regex_prop_otheruppercase_ranges() -> List<Int>
fn regex_prop_patternsyntax_ranges() -> List<Int>
fn regex_prop_patternwhitespace_ranges() -> List<Int>
fn regex_prop_prependedconcatenationmark_ranges() -> List<Int>
fn regex_prop_quotationmark_ranges() -> List<Int>
fn regex_prop_radical_ranges() -> List<Int>
fn regex_prop_regionalindicator_ranges() -> List<Int>
fn regex_prop_sentenceterminal_ranges() -> List<Int>
fn regex_prop_softdotted_ranges() -> List<Int>
fn regex_prop_terminalpunctuation_ranges() -> List<Int>
fn regex_prop_unifiedideograph_ranges() -> List<Int>
fn regex_prop_uppercase_ranges() -> List<Int>
fn regex_prop_variationselector_ranges() -> List<Int>
fn regex_prop_xidcontinue_ranges() -> List<Int>
fn regex_prop_xidstart_ranges() -> List<Int>
fn regex_binary_property_ranges(key: &String) -> Option<List<Int>>
fn regex_unicode_property_ranges(name: &String) -> Option<List<Int>>
fn regex_fold_cp_locale(cp: Int, turkic: Bool) -> Int
fn regex_fold_cp(cp: Int) -> Int
fn regex_ranges_fold_close(ranges: &mut List<Int>, ascii: Bool, turkic: Bool) -> Unit
fn regex_ranges_turkic_close(ranges: &mut List<Int>) -> Unit
fn regex_predefined_ranges(code: Int, ascii: Bool) -> Option<List<Int>>
fn regex_literal_state(p: &mut RegexParser, cp: Int) -> Int
fn regex_full_fold_table() -> List<Int>
fn regex_full_fold(cp: Int) -> List<Int>
fn regex_full_fold_class(p: &mut RegexParser, cp: Int, fold: &List<Int>) -> Int
fn regex_literal_fragment(p: &mut RegexParser, cp: Int) -> (Int, List<Int>)
fn regex_full_fold_sequence(p: &mut RegexParser) -> (Int, List<Int>)
fn regex_is_unicode_word_cp(cp: Int) -> Bool
fn regex_is_unicode_digit_cp(cp: Int) -> Bool
fn regex_is_unicode_space_cp(cp: Int) -> Bool
fn regex_skip_verbose(p: &mut RegexParser) -> Unit
fn regex_hex_value(b: Int) -> Int
fn regex_parse_hex(p: &mut RegexParser, digits: Int) -> Int
fn regex_utf8_bytes(cp: Int) -> List<Int>
fn regex_parse_hex_braced(p: &mut RegexParser) -> Int
fn regex_parse_property(p: &mut RegexParser, negated: Bool) -> Option<List<Int>>
fn regex_is_valid_codepoint(cp: Int) -> Bool
fn regex_apply_flag(p: &mut RegexParser, flag: Int, enable: Bool) -> Bool
fn regex_parse_alt(p: &mut RegexParser) -> (Int, List<Int>)
fn regex_parse_concat(p: &mut RegexParser) -> (Int, List<Int>)
fn regex_apply_quantifier(p: &mut RegexParser, start: Int, outs: List<Int>, quant: Int, lazy: Bool) -> (Int, List<Int>)
fn regex_quantifier_at(p: &RegexParser) -> Bool
fn regex_parse_repeat(p: &mut RegexParser) -> (Int, List<Int>)
fn regex_epsilon_fragment(p: &mut RegexParser) -> (Int, List<Int>)
fn regex_parse_group(p: &mut RegexParser) -> (Int, List<Int>)
fn regex_assign_group(p: &mut RegexParser, group_pos: Int, name: &String) -> Int
fn regex_parse_atom(p: &mut RegexParser) -> (Int, List<Int>)
fn regex_posix_class_add(ranges: &mut List<Int>, name: &String) -> Bool
fn regex_class_escape(p: &mut RegexParser, ranges: &mut List<Int>, e: Int) -> Int
fn regex_parse_class_ranges(p: &mut RegexParser) -> List<Int>
fn regex_parse_class_ranges_ex(p: &mut RegexParser, allow_empty: Bool) -> List<Int>
fn regex_parse_class(p: &mut RegexParser) -> (Int, List<Int>)
fn regex_byte_bits_fold(bits: &mut List<Int>) -> Unit
fn regex_byte_class_state(p: &mut RegexParser, bits: &List<Int>) -> (Int, List<Int>)
fn regex_parse_byte_escape(p: &mut RegexParser) -> Int
fn regex_parse_byte_class_bits(p: &mut RegexParser, allow_empty: Bool) -> List<Int>
fn regex_parse_byte_atom(p: &mut RegexParser) -> (Int, List<Int>)
fn regex_compile(pattern: &String) -> Option<Regex>
fn regex_compile_ci(pattern: &String) -> Option<Regex>
fn regex_compile_mode(pattern: &String, ci: Bool) -> Option<Regex>
fn regex_compile_first(pattern: &String) -> Option<Regex>
fn regex_compile_options(pattern: &String, ci: Bool, leftmost_first: Bool) -> Option<Regex>
fn regex_compile_options_ex(pattern: &String, ci: Bool, leftmost_first: Bool, dollar_trailing_newline: Bool) -> Option<Regex>
fn regex_compile_locale(pattern: &String, ci: Bool, locale: &String) -> Option<Regex>
fn regex_compile_locale_inner(pattern: &String, ci: Bool, leftmost_first: Bool, dollar_trailing_newline: Bool, turkic: Bool) -> Option<Regex>
fn regex_compile_mixed(pattern: &String) -> Option<Regex>
fn regex_compile_mixed_options(pattern: &String, ci: Bool, leftmost_first: Bool) -> Option<Regex>
fn regex_compile_inner_ex(pattern: &String, ci: Bool, leftmost_first: Bool, dollar_trailing_newline: Bool, turkic: Bool, mixed: Bool) -> Option<Regex>
fn regex_is_valid(pattern: &String) -> Bool
fn regex_assertion_passes(re: &Regex, state: Int, text: &String, pos: Int) -> Bool
fn regex_add_state(re: &Regex, set: &mut List<Int>, seen: &mut List<Int>, generation: Int, state: Int, pos: Int, text: &String) -> Unit
fn regex_state_matches(re: &Regex, state: Int, cp: Int) -> Bool
fn regex_set_has_match(re: &Regex, set: &List<Int>) -> Bool
fn regex_simulate_from(re: &Regex, text: &String, start_pos: Int) -> Int
fn regex_consume_step(re: &Regex, state: Int, text: &String, pos: Int) -> Int
fn regex_leftmost_start_from(re: &Regex, text: &String, from: Int, any_start: Bool) -> (Int, Int)
fn regex_full_match(re: &Regex, text: &String) -> Bool
fn regex_search(re: &Regex, text: &String) -> Option<(Int, Int)>
fn regex_search_any_start(re: &Regex, text: &String) -> Option<(Int, Int)>
fn regex_find_all(re: &Regex, text: &String) -> List<Int>
fn regex_find_all_any_start(re: &Regex, text: &String) -> List<Int>
fn regex_replace_all(re: &Regex, text: &String, replacement: &String) -> String
fn regex_match_str(pattern: &String, text: &String) -> Bool
fn regex_search_str(pattern: &String, text: &String) -> Option<(Int, Int)>
fn regex_search_from(re: &Regex, text: &String, start: Int) -> Option<(Int, Int)>
fn regex_match_at(re: &Regex, text: &String, pos: Int) -> Option<Int>
fn regex_count_matches(re: &Regex, text: &String) -> Int
fn regex_find_all_strings(re: &Regex, text: &String) -> List<String>
fn regex_split(re: &Regex, text: &String) -> List<String>
fn regex_replace_first(re: &Regex, text: &String, replacement: &String) -> String
fn regex_escape(s: &String) -> String
fn regex_is_word_byte(b: Int) -> Bool
fn regex_search_word(pattern: &String, text: &String) -> Option<(Int, Int)>
fn regex_find_all_words(pattern: &String, text: &String) -> Option<List<String>>
fn regex_group_count(re: &Regex) -> Int
fn regex_group_name(re: &Regex, index: Int) -> String
fn regex_group_index(re: &Regex, name: &String) -> Int
fn regex_add_thread(re: &Regex, states: &mut List<Int>, caps_list: &mut List<List<Int>>, seen: &mut List<Int>, generation: Int, state: Int, caps: &List<Int>, pos: Int, text: &String) -> Unit
fn regex_captures_at(re: &Regex, text: &String, start_pos: Int) -> Option<List<Int>>
fn regex_captures_from(re: &Regex, text: &String, start: Int) -> Option<List<Int>>
fn regex_captures_any_start(re: &Regex, text: &String) -> Option<List<Int>>
fn regex_captures(re: &Regex, text: &String) -> Option<List<Int>>
fn regex_capture_strings(re: &Regex, text: &String) -> Option<List<String>>
fn regex_expand_replacement(re: &Regex, text: &String, s: Int, e: Int, replacement: &String) -> String
fn regex_clone(re: &Regex) -> Regex
fn regex_join_pieces(pieces: List<String>) -> String
fn regex_split_with_captures(re: &Regex, text: &String) -> List<String>
fn regex_find_iter(re: &Regex, text: &String) -> RegexFindIter
fn regex_find_next_captures(it: &mut RegexFindIter) -> Option<List<Int>>
fn regex_find_next(it: &mut RegexFindIter) -> Option<(Int, Int)>
fn regex_replace_all_fn(re: &Regex, text: &String, f: fn(&List<Int>, &String) -> String) -> String
fn regex_replace_first_fn(re: &Regex, text: &String, f: fn(&List<Int>, &String) -> String) -> String
fn regex_set_compile(patterns: &List<String>) -> Option<RegexSet>
fn regex_set_compile_first(patterns: &List<String>) -> Option<RegexSet>
fn regex_set_compile_mode(patterns: &List<String>, leftmost_first: Bool) -> Option<RegexSet>
fn regex_set_len(set: &RegexSet) -> Int
fn regex_set_matches(set: &RegexSet, text: &String) -> List<Int>
fn regex_set_is_match(set: &RegexSet, text: &String) -> Bool
fn regex_set_search(set: &RegexSet, text: &String) -> Option<(Int, Int, Int)>
fn regex_split_limit(re: &Regex, text: &String, max_pieces: Int) -> List<String>
fn regex_replace_limit(re: &Regex, text: &String, replacement: &String, limit: Int) -> String
fn regex_find_iter_from(re: &Regex, text: &String, start: Int) -> RegexFindIter
fn regex_replace_all_fn_limit(re: &Regex, text: &String, f: fn(&List<Int>, &String) -> String, limit: Int) -> String
fn regex_set_captures(set: &RegexSet, text: &String) -> Option<(Int, List<Int>)>
fn regex_set_find_all(set: &RegexSet, text: &String) -> List<Int>
fn regex_bytes_new_state(p: &mut RegexBytesParser, kind: Int, ch: Int) -> Int
fn regex_bytes_patch(p: &mut RegexBytesParser, outs: &List<Int>, target: Int) -> Unit
fn regex_bytes_peek(p: &RegexBytesParser) -> Int
fn regex_bytes_bitmap() -> List<Int>
fn regex_bytes_set_bit(bits: &mut List<Int>, b: Int) -> Unit
fn regex_bytes_bitmap_string(bits: &List<Int>) -> String
fn regex_bytes_class_state(p: &mut RegexBytesParser, bits: &List<Int>) -> (Int, List<Int>)
fn regex_bytes_perl_bits(kind: Int) -> List<Int>
fn regex_bytes_posix_bits(name: &String) -> List<Int>
fn regex_bytes_escape_value(p: &mut RegexBytesParser) -> Int
fn regex_bytes_parse_class(p: &mut RegexBytesParser) -> (Int, List<Int>)
fn regex_bytes_skip_verbose(p: &mut RegexBytesParser) -> Unit
fn regex_bytes_set_flag(p: &mut RegexBytesParser, flag: Int, enable: Bool) -> Bool
fn regex_bytes_parse_alt(p: &mut RegexBytesParser) -> (Int, List<Int>)
fn regex_bytes_parse_concat(p: &mut RegexBytesParser) -> (Int, List<Int>)
fn regex_bytes_apply_quantifier(p: &mut RegexBytesParser, start: Int, outs: &List<Int>, quant: Int) -> (Int, List<Int>)
fn regex_bytes_parse_repeat(p: &mut RegexBytesParser) -> (Int, List<Int>)
fn regex_bytes_parse_atom(p: &mut RegexBytesParser) -> (Int, List<Int>)
fn regex_bytes_parse_group(p: &mut RegexBytesParser) -> (Int, List<Int>)
fn regex_bytes_compile(pattern: &String) -> Option<RegexBytes>
fn regex_bytes_assertion_passes(re: &RegexBytes, state: Int, text: &String, pos: Int) -> Bool
fn regex_bytes_add_state(re: &RegexBytes, set: &mut List<Int>, seen: &mut List<Int>, generation: Int, state: Int, text: &String, pos: Int) -> Unit
fn regex_bytes_simulate_from(re: &RegexBytes, text: &String, start_pos: Int) -> Int
fn regex_bytes_leftmost_start_from(re: &RegexBytes, text: &String, from: Int) -> (Int, Int)
fn regex_bytes_search_from(re: &RegexBytes, text: &String, from: Int) -> Option<(Int, Int)>
fn regex_bytes_captures_from(re: &RegexBytes, text: &String, from: Int) -> Option<List<Int>>
fn regex_bytes_search(re: &RegexBytes, text: &String) -> Option<(Int, Int)>
fn regex_bytes_full_match(re: &RegexBytes, text: &String) -> Bool
fn regex_bytes_find_all(re: &RegexBytes, text: &String) -> List<Int>
fn regex_bytes_group_count(re: &RegexBytes) -> Int
fn regex_bytes_add_thread(re: &RegexBytes, states: &mut List<Int>, caps_list: &mut List<List<Int>>, seen: &mut List<Int>, generation: Int, state: Int, caps: &List<Int>, text: &String, pos: Int) -> Unit
fn regex_bytes_captures_at(re: &RegexBytes, text: &String, start_pos: Int) -> Option<List<Int>>
fn regex_bytes_captures(re: &RegexBytes, text: &String) -> Option<List<Int>>
fn regex_bytes_group_name(re: &RegexBytes, index: Int) -> String
fn regex_bytes_group_index(re: &RegexBytes, name: &String) -> Int
fn regex_bytes_capture_named(re: &RegexBytes, text: &String, name: &String) -> Option<(Int, Int)>
```
