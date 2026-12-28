# `std/glob.yev`

YEV standard library: glob / fnmatch pattern matching (written in
YEV).

glob_match follows Python's fnmatch.fnmatchcase: '*' matches any
run (including empty), '?' any single character, '[seq]' a
character class with ranges, '[!seq]' its negation, and a '[' that
does not form a valid class is a literal '['. Matching is over
Unicode codepoints (invalid UTF-8 bytes match as their byte value),
case-sensitive, and '/' has no special meaning in glob_match.

glob_match_path is the pathname variant (pathlib/wcmatch style):
'*', '?' and classes do not cross '/', and a whole '**' segment
matches zero or more path segments. A '**' inside a segment behaves
like '*'.

Extension over fnmatch: POSIX classes inside brackets, e.g.
'[[:alpha:]]', '[[:digit:]]', '[[:alnum:]]', '[[:space:]]',
'[[:upper:]]', '[[:lower:]]', '[[:punct:]]', '[[:xdigit:]]',
'[[:cntrl:]]', '[[:print:]]', '[[:graph:]]', '[[:blank:]]'
and the GNU classes '[[:word:]]' / '[[:ascii:]]' (ASCII
definitions), plus the GNU negated form '[[:^digit:]]' for
the complement of a class. Python's fnmatch treats those
literally.

Matching is a dynamic program over tokens x codepoints, so
adversarial patterns like "*a*a*a*b" stay polynomial instead of
exponential.

## Status

**(3) not yet complete in the documents' full sense** — component `glob`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/glob.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/glob.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/glob.yev (see docs/std/glob.md).
// Build and run: yevc run examples/std/glob.yev
// Expected stdout:
// match=true
// no_match=false
// question=true
import "../../std/glob.yev";

fn main() -> Int {
    println("match=" + to_string(glob_match(&"*.yev", &"main.yev")));
    println("no_match=" + to_string(glob_match(&"*.yev", &"main.rs")));
    println("question=" + to_string(glob_match(&"file?.txt", &"file1.txt")));
    return 0;
}
```

Output:

```output
match=true
no_match=false
question=true
```

## Types

- `struct GlobToken`

## Constants

`GLOB_TOKEN_LITERAL`, `GLOB_TOKEN_STAR`, `GLOB_TOKEN_QMARK`, `GLOB_TOKEN_CLASS`

## Functions

18 top-level functions. Methods on the types above are documented by their declarations in `std/glob.yev` and by `yevc doc std/glob.yev`.

```text
fn glob_token_literal(cp: Int) -> GlobToken
fn glob_token_clone(t: &GlobToken) -> GlobToken
fn glob_codepoints(s: &String) -> List<Int>
fn glob_is_continuation(b: Int) -> Bool
fn glob_posix_ranges(name: &String) -> List<Int>
fn glob_ranges_complement(ranges: &List<Int>) -> List<Int>
fn glob_codepoint_string(cp: Int) -> String
fn glob_parse_class(cps: &List<Int>, at: Int) -> (GlobToken, Int)
fn glob_tokenize(pattern: &String) -> List<GlobToken>
fn glob_token_matches(token: &GlobToken, cp: Int, slash_barrier: Bool) -> Bool
fn glob_tokens_match(tokens: &List<GlobToken>, text: &List<Int>, slash_barrier: Bool) -> Bool
fn glob_match(pattern: &String, name: &String) -> Bool
fn glob_filter(pattern: &String, names: &List<String>) -> List<String>
fn glob_escape(s: &String) -> String
fn glob_has_magic(pattern: &String) -> Bool
fn glob_split_path(path: &String) -> List<String>
fn glob_match_path(pattern: &String, path: &String) -> Bool
fn glob_filter_path(pattern: &String, paths: &List<String>) -> List<String>
```
