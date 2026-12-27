# `std/regex_bytes.yev`

YEV standard library: byte-mode regular expressions
(written in YEV) -- closure stage 11.

This is the true byte mode the wave-11/12 remainder list
named (Rust `(?-u)` / `regex::bytes`, Python `re` on
bytes): pattern and text are raw bytes 0..255, `.` is one
byte, classes hold byte ranges, \d\w\s\b are the ASCII
definitions, and invalid UTF-8 is ordinary data -- a
pattern byte 0xFF matches text byte 0xFF. The Unicode
engine stays in std/regex.yev; nothing here changes it.

Engine: Thompson NFA + Pike VM, leftmost-first (Perl /
Python) capture semantics, linear time in text x states,
no backtracking. Backreferences, lookaround, possessive
quantifiers and atomic groups are refused by name (RE2 /
Rust parity), never silently approximated.

Syntax: literals, `.`, classes [a-z] [^...] with POSIX
[:alpha:] etc. and \d\w\s\D\W\S inside, escapes
\xHH \n \r \t \f \v \a \0 \ooo \\ and punctuation,
anchors ^ $ \A \z \b \B, alternation, groups (...),
(?:...), (?P<name>...) / (?<name>...), inline flags
(?i) (?m) (?s) (?x) and scoped (?i:...), greedy and lazy
quantifiers * + ? {m} {m,} {m,n} (each with optional lazy
`?`), and (?#comment). `$` matches at end of text or
before a final newline (Python), or before any newline
under (?m); \z is strict end. Spans are byte offsets,
end exclusive. An invalid pattern compiles to ok=false
with a named error, never to an empty matcher.

## Status

**(3) not yet complete in the documents' full sense** — component `regex_bytes`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/regex_bytes.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/regex_bytes.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/regex_bytes.yev (see docs/std/regex_bytes.md).
// Build and run: yevc run examples/std/regex_bytes.yev
// Expected stdout:
// matches=2
// first=id
import "../../std/regex_bytes.yev";

fn main() -> Int {
    let re = rb_compile(&"(\\w+)=(-?\\d+)");
    let matches = rb_find_all(&re, &"id=42 temp=-7");
    println("matches=" + to_string(matches.len()));
    println("first=" + rb_group(&matches[0], &"id=42 temp=-7", 1));
    return 0;
}
```

Output:

```output
matches=2
first=id
```

## Types

- `struct RegexBytes`
- `struct RbMatch`
- `struct RbParser`
- `struct RbFrag`
- `struct RbEscape`
- `struct RbThread`

## Constants

`RB_CHAR`, `RB_SPLIT`, `RB_JMP`, `RB_SAVE`, `RB_ASSERT`, `RB_MATCH`, `RB_ANY`, `RB_A_BOL`, `RB_A_EOL`, `RB_A_BOT`, `RB_A_EOT`, `RB_A_WORDB`, `RB_A_NWORDB`, `RB_A_WORD_START`, `RB_A_WORD_END`, `RB_A_WORD_START_HALF`, `RB_A_WORD_END_HALF`

## Functions

61 top-level functions. Methods on the types above are documented by their declarations in `std/regex_bytes.yev` and by `yevc doc std/regex_bytes.yev`.

```text
fn rb_is_digit(b: Int) -> Bool
fn rb_is_word(b: Int) -> Bool
fn rb_is_space(b: Int) -> Bool
fn rb_fold(b: Int) -> Int
fn rb_hex_val(b: Int) -> Int
fn rb_copy_str(s: &String) -> String
fn rb_copy_ints(xs: &List<Int>) -> List<Int>
fn rb_new_state(p: &mut RbParser, kind: Int, arg: Int) -> Int
fn rb_patch(p: &mut RbParser, outs: &List<Int>, target: Int) -> Unit
fn rb_copy_nested(xs: &List<List<Int>>) -> List<List<Int>>
fn rb_copy_strings(xs: &List<String>) -> List<String>
fn rb_frag_value(f: &RbFrag) -> RbFrag
fn rb_match_value(m: &RbMatch) -> RbMatch
fn rb_frag(start: Int, outs: List<Int>) -> RbFrag
fn rb_single_out(state: Int) -> List<Int>
fn rb_clone_frag(p: &mut RbParser, frag: &RbFrag) -> RbFrag
fn rb_peek(p: &RbParser) -> Int
fn rb_peek_at(p: &RbParser, off: Int) -> Int
fn rb_fail(p: &mut RbParser, message: &String) -> RbFrag
fn rb_skip_x(p: &mut RbParser) -> Unit
fn rb_class_add(p: &RbParser, lows: &mut List<Int>, highs: &mut List<Int>, lo: Int, hi: Int) -> Unit
fn rb_class_add_set(p: &RbParser, lows: &mut List<Int>, highs: &mut List<Int>, which: Int, negated: Bool) -> Unit
fn rb_posix_ranges(name: &String) -> List<Int>
fn rb_parse_escape(p: &mut RbParser, in_class: Bool) -> RbEscape
fn rb_char_frag(p: &mut RbParser, lows: List<Int>, highs: List<Int>) -> RbFrag
fn rb_literal_frag(p: &mut RbParser, b: Int) -> RbFrag
fn rb_assert_frag(p: &mut RbParser, which: Int) -> RbFrag
fn rb_parse_class(p: &mut RbParser) -> RbFrag
fn rb_apply_flags(p: &mut RbParser, flags: &String, negate: Bool) -> Bool
fn rb_empty_frag(p: &mut RbParser) -> RbFrag
fn rb_parse_atom(p: &mut RbParser) -> RbFrag
fn rb_group_name_ok(name: &String) -> Bool
fn rb_parse_group(p: &mut RbParser) -> RbFrag
fn rb_optional(p: &mut RbParser, frag: &RbFrag, greedy: Bool) -> RbFrag
fn rb_star(p: &mut RbParser, frag: &RbFrag, greedy: Bool) -> RbFrag
fn rb_plus(p: &mut RbParser, frag: &RbFrag, greedy: Bool) -> RbFrag
fn rb_concat_frag(p: &mut RbParser, a: &RbFrag, b: &RbFrag) -> RbFrag
fn rb_parse_repeat(p: &mut RbParser) -> RbFrag
fn rb_parse_concat(p: &mut RbParser) -> RbFrag
fn rb_parse_alt(p: &mut RbParser) -> RbFrag
fn rb_compile(pattern: &String) -> RegexBytes
fn rb_compile_flags(pattern: &String, flags: &String) -> RegexBytes
fn rb_assert_holds(re: &RegexBytes, which: Int, text: &String, pos: Int) -> Bool
fn rb_class_holds(re: &RegexBytes, state: Int, b: Int) -> Bool
fn rb_add_thread(re: &RegexBytes, threads: &mut List<RbThread>, seen: &mut List<Bool>, pc: Int, caps: &List<Int>, text: &String, pos: Int) -> Unit
fn rb_no_match() -> RbMatch
fn rb_search_from(re: &RegexBytes, text: &String, from: Int, anchored: Bool) -> RbMatch
fn rb_search(re: &RegexBytes, text: &String) -> RbMatch
fn rb_match_at(re: &RegexBytes, text: &String, from: Int) -> RbMatch
fn rb_full_match(re: &RegexBytes, text: &String) -> RbMatch
fn rb_is_full_match(re: &RegexBytes, text: &String) -> Bool
fn rb_group(m: &RbMatch, text: &String, index: Int) -> String
fn rb_group_span(m: &RbMatch, index: Int) -> (Int, Int)
fn rb_group_index(re: &RegexBytes, name: &String) -> Int
fn rb_group_named(re: &RegexBytes, m: &RbMatch, text: &String, name: &String) -> String
fn rb_find_all(re: &RegexBytes, text: &String) -> List<RbMatch>
fn rb_expand_replacement(re: &RegexBytes, m: &RbMatch, text: &String, repl: &String) -> String
fn rb_replace_count(re: &RegexBytes, text: &String, repl: &String, max_count: Int) -> String
fn rb_replace(re: &RegexBytes, text: &String, repl: &String) -> String
fn rb_split(re: &RegexBytes, text: &String) -> List<String>
fn rb_escape(bytes: &String) -> String
```
