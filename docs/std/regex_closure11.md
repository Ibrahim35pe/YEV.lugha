# `std/regex_closure11.yev`

YEV standard library: closure batch 11 regex remainders
Public name: `regex_byte_mode` (closure70-b alias; the file
and API keep their historical `regex_closure11` names for
compatibility -- import `std/regex_closure11.yev`).
(written in YEV) -- stages 10-13.

Three named remainders from docs/closure-stage10.md,
closure-stage11.md and closure-stage1213.md are closed
here, additions only; std/regex.yev and
std/regex_bytes.yev keep their contracts:

1. True byte mode spelled (?-u). regex11_compile accepts
a leading flag group that turns Unicode off --
(?-u), (?i-u), (?-u:...) wrapping the whole pattern,
and the other inline flags alongside -- and routes
the pattern to the byte engine in std/regex.yev
(regex_bytes_*): pattern and text are raw bytes
0..255, '.' is one byte, \d\w\s\b are ASCII, invalid
UTF-8 is ordinary data. (?u) / no flag routes to the
Unicode engine. Closure25 closes the mixed-mode
remainder: a scoped (?-u:...) among Unicode atoms, a
bare (?-u) after pattern atoms, or (?u) re-enabling
Unicode inside byte mode now compiles to one mixed
byte/Unicode NFA (regex_compile_mixed in
std/regex.yev; Regex11.mixed, search over every byte
offset) instead of being refused. Byte-mode
captures are reported by regex11_captures since
closure16 (the byte NFA emits SAVE states);
std/regex_bytes.yev (rb_*) remains a separate byte
engine in its own unit because both units define a
RegexBytes struct and cannot be imported together --
that collision is pre-existing and named in
docs/closure11-stage1013.md.

2. Full case folding (CaseFolding.txt status F, the
ß = SS class). regex11_full_fold folds a whole string
(multi-codepoint folds for all 104 codepoints whose
full fold is longer than one codepoint, simple fold
otherwise) and returns byte-offset maps back to the
original text. regex11_full_fold_search rewrites the
pattern's literals/classes so a literal ß matches
SS/ss/ß/ẞ in the text and a literal ss matches ß,
matches case-insensitively over the folded text, and
maps match and capture spans back to original byte
offsets. Locale "tr"/"az" folds I to dotless ı and
İ to i (Turkic tailoring); other locales use the
default fold. Named limits: a negated class or an
intersection/nested class containing a multi-fold
codepoint is refused by name; '.' or a positive
class can match inside one fold expansion (the span
then rounds out to the whole original character);
(?-i) scopes are refused because full-fold search is
case-insensitive by definition.

3. POSIX submatch-longest captures. The Unicode engine
already finds the leftmost-longest span; its captures
follow priority order. regex11_posix_captures picks,
among all parses of the longest match at the
leftmost start, the one POSIX (IEEE Std 1003.1,
re_format(7)) specifies: each subexpression from
left to right matches the longest possible substring
subject to the whole match, a null submatch counting
longer than no submatch. (This is the standard's
rule; glibc is known to differ on some patterns.)
Closure25 replaces the exhaustive walk with a tag
DFA: determinized simulation keeping, per NFA state
and position, the Pareto frontier of tag-register
(capture) vectors, pruning only vectors another
vector dominates for every group -- exact, and
polynomial in text x states for the frontier sizes
ambiguous patterns actually produce. The walk
remains as regex11_posix_walk_at_budget, an oracle.
The step budget still applies: `complete` is false
when it was exhausted, so a truncated answer is
never presented as the POSIX answer.

## Status

**(3) not yet complete in the documents' full sense** — component `regex_closure11`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/regex_closure11.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/regex_closure11.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/regex_closure11.yev (see docs/std/regex_closure11.md).
// Build and run: yevc run examples/std/regex_closure11.yev
// Expected stdout:
// tr_turkic=true
// en_turkic=false
import "../../std/regex_closure11.yev";

fn main() -> Int {
    println("tr_turkic=" + to_string(regex11_is_turkic(&"tr")));
    println("en_turkic=" + to_string(regex11_is_turkic(&"en")));
    return 0;
}
```

Output:

```output
tr_turkic=true
en_turkic=false
```

## Types

- `struct Regex11`
- `struct Regex11Folded`
- `struct Regex11Rewrite`
- `struct Regex11FoldMatch`
- `struct Regex11Posix`
- `struct Regex11Walk`

## Functions

85 top-level functions. Methods on the types above are documented by their declarations in `std/regex_closure11.yev` and by `yevc doc std/regex_closure11.yev`.

```text
fn regex11_dummy_re() -> Regex
fn regex11_dummy_bre() -> RegexBytes
fn regex11_error(message: &String) -> Regex11
fn regex11_copy(s: &String) -> String
fn regex11_copy_strings(xs: &List<String>) -> List<String>
fn regex11_leading_flags(pattern: &String) -> (Int, String, Int)
fn regex11_flags_byte_mode(flags: &String) -> Bool
fn regex11_flags_without_u(flags: &String) -> String
fn regex11_contains_byte_flag(pattern: &String) -> Bool
fn regex11_mode_switches(pattern: &String) -> (Bool, Bool)
fn regex11_compile_mixed(pattern: &String) -> Regex11
fn regex11_compile(pattern: &String) -> Regex11
fn regex11_is_mixed(re: &Regex11) -> Bool
fn regex11_search(re: &Regex11, text: &String) -> (Int, Int)
fn regex11_full_match(re: &Regex11, text: &String) -> Bool
fn regex11_find_all(re: &Regex11, text: &String) -> List<Int>
fn regex11_group_count(re: &Regex11) -> Int
fn regex11_captures(re: &Regex11, text: &String) -> Option<List<Int>>
fn regex11_group_index(re: &Regex11, name: &String) -> Int
fn regex11_group_name(re: &Regex11, index: Int) -> String
fn regex11_capture_named(re: &Regex11, text: &String, name: &String) -> Option<(Int, Int)>
fn regex11_full_fold_table() -> List<Int>
fn regex11_multi_fold(cp: Int) -> String
fn regex11_is_turkic(locale: &String) -> Bool
fn regex11_fold_cp(cp: Int, locale: &String) -> String
fn regex11_full_fold_locale(text: &String, locale: &String) -> Regex11Folded
fn regex11_full_fold(text: &String) -> Regex11Folded
fn regex11_unfold_span(folded: &Regex11Folded, start: Int, end: Int) -> (Int, Int)
fn regex11_escape_literal(s: &String) -> String
fn regex11_hex_value(b: Int) -> Int
fn regex11_decode_escape_cp(pattern: &String, pos: Int) -> (Int, Int)
fn regex11_rewrite_error(message: &String) -> Regex11Rewrite
fn regex11_rewrite_class(pattern: &String, pos: Int, locale: &String) -> (Bool, String, Int, String)
fn regex11_rewrite_pattern(pattern: &String, locale: &String) -> Regex11Rewrite
fn regex11_full_fold_search_locale(pattern: &String, text: &String, locale: &String) -> Regex11FoldMatch
fn regex11_full_fold_search(pattern: &String, text: &String) -> Regex11FoldMatch
fn regex11_caps_better(a: &List<Int>, b: &List<Int>) -> Bool
fn regex11_walk_key(state: Int, pos: Int, caps: &List<Int>) -> String
fn regex11_walk(w: &mut Regex11Walk, state: Int, pos: Int, caps: &List<Int>) -> Unit
fn regex11_posix_walk_at_budget(re: &Regex, text: &String, start_pos: Int, budget: Int) -> Regex11Posix
fn regex11_caps_dominates(a: &List<Int>, b: &List<Int>, group_count: Int) -> Bool
fn regex11_posix_tdfa_at_budget(re: &Regex, text: &String, start_pos: Int, budget: Int) -> Regex11Posix
fn regex11_posix_captures_at_budget(re: &Regex, text: &String, start_pos: Int, budget: Int) -> Regex11Posix
fn regex11_posix_captures_at(re: &Regex, text: &String, start_pos: Int) -> Regex11Posix
fn regex11_posix_captures_from(re: &Regex, text: &String, any_start: Bool) -> Regex11Posix
fn regex11_posix_captures(re: &Regex, text: &String) -> Regex11Posix
fn regex11_posix_captures_any_start(re: &Regex, text: &String) -> Regex11Posix
fn regex11_posix_search(pattern: &String, text: &String) -> Regex11Posix
fn regex11_posix_search_mixed(pattern: &String, text: &String) -> Regex11Posix
fn regex_dummy_re() -> Regex
fn regex_dummy_bre() -> RegexBytes
fn regex_error(message: &String) -> Regex11
fn regex_copy(s: &String) -> String
fn regex_copy_strings(xs: &List<String>) -> List<String>
fn regex_leading_flags(pattern: &String) -> (Int, String, Int)
fn regex_flags_byte_mode(flags: &String) -> Bool
fn regex_flags_without_u(flags: &String) -> String
fn regex_contains_byte_flag(pattern: &String) -> Bool
fn regex_mode_switches(pattern: &String) -> (Bool, Bool)
fn regex_is_mixed(re: &Regex11) -> Bool
fn regex_capture_named( re: &Regex11, text: &String, name: &String ) -> Option<(Int, Int)>
fn regex_multi_fold(cp: Int) -> String
fn regex_is_turkic(locale: &String) -> Bool
fn regex_full_fold_locale(text: &String, locale: &String) -> Regex11Folded
fn regex_unfold_span( folded: &Regex11Folded, start: Int, end: Int) -> (Int, Int )
fn regex_escape_literal(s: &String) -> String
fn regex_decode_escape_cp(pattern: &String, pos: Int) -> (Int, Int)
fn regex_rewrite_error(message: &String) -> Regex11Rewrite
fn regex_rewrite_class( pattern: &String, pos: Int, locale: &String) -> (Bool, String, Int, String )
fn regex_rewrite_pattern( pattern: &String, locale: &String ) -> Regex11Rewrite
fn regex_full_fold_search_locale( pattern: &String, text: &String, locale: &String ) -> Regex11FoldMatch
fn regex_full_fold_search( pattern: &String, text: &String ) -> Regex11FoldMatch
fn regex_caps_better(a: &List<Int>, b: &List<Int>) -> Bool
fn regex_walk_key(state: Int, pos: Int, caps: &List<Int>) -> String
fn regex_walk( w: &mut Regex11Walk, state: Int, pos: Int, caps: &List<Int> ) -> Unit
fn regex_posix_walk_at_budget( re: &Regex, text: &String, start_pos: Int, budget: Int ) -> Regex11Posix
fn regex_caps_dominates( a: &List<Int>, b: &List<Int>, group_count: Int ) -> Bool
fn regex_posix_tdfa_at_budget( re: &Regex, text: &String, start_pos: Int, budget: Int ) -> Regex11Posix
fn regex_posix_captures_at_budget( re: &Regex, text: &String, start_pos: Int, budget: Int ) -> Regex11Posix
fn regex_posix_captures_at( re: &Regex, text: &String, start_pos: Int ) -> Regex11Posix
fn regex_posix_captures_from( re: &Regex, text: &String, any_start: Bool ) -> Regex11Posix
fn regex_posix_captures(re: &Regex, text: &String) -> Regex11Posix
fn regex_posix_captures_any_start( re: &Regex, text: &String ) -> Regex11Posix
fn regex_posix_search(pattern: &String, text: &String) -> Regex11Posix
fn regex_posix_search_mixed( pattern: &String, text: &String ) -> Regex11Posix
```
