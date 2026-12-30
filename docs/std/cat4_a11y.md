# `std/cat4_a11y.yev`

YEV category-sweep group 4 (accessibility): UTF-8-safe
Public name: `accessibility_text` (closure70-b alias; the file
and API keep their historical `cat4_a11y` names for
compatibility -- import `std/cat4_a11y.yev`).
replacements for the byte-slicing text helpers in
std/accessibility.yev, plus colour-vision-deficiency
simulation (the capability Chrome DevTools / Stark /
axe-style tooling offers designers).

Why this file exists (measured, group4 sweep 2026-12-29):
a11y_find_by_label, a11y_contains_text and
a11y_lower_text advance one BYTE at a time and slice
there, so any Arabic (2-byte) label traps the process
with "string slice is not on a UTF-8 character
boundary" (exit 101). That also breaks
a11y_label_is_secret / a11y_scrub_text /
a11y_safe_value on Arabic text, i.e. exactly the
Arabic-first screens YEV targets. The functions below
compare and copy BYTES (byte_at / byte_string) and
never slice inside a character, so Arabic, emoji and
mixed text are safe. Existing std files are untouched;
callers opt in by importing this unit.

## Status

**(3) not yet complete in the documents' full sense** — component `accessibility`; audit basis: category-sweep group 4; live provider/device proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat4_a11y.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/cat4_a11y.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cat4_a11y.yev (see docs/std/cat4_a11y.md).
// Build and run: yevc run examples/std/cat4_a11y.yev
// Expected stdout:
// found=true
// contains=true
// is_secret_label=true
// scrubbed=token=*** ok
import "../../std/cat4_a11y.yev";
fn main() -> Int {
    var tree = a11y_new();
    let root = a11y_add(&mut tree, 0 - 1, A11Y_ROLE_MAIN, &"الرئيسية");
    let btn = a11y_add(&mut tree, root, A11Y_ROLE_BUTTON, &"حفظ التغييرات");
    println("found=" + to_string(cat4_find_by_label(&tree, &"حفظ") == btn));
    println("contains=" + to_string(cat4_contains(&"مرحبا بالعالم", &"بالعالم")));
    println("is_secret_label=" + to_string(cat4_label_is_secret(&"Password")));
    println("scrubbed=" + cat4_scrub_text(&"token=abc123 ok"));
    return 0;
}
```

Output:

```output
found=true
contains=true
is_secret_label=true
scrubbed=token=*** ok
```

## Constants

`CAT4_CVD_PROTANOPIA`, `CAT4_CVD_DEUTERANOPIA`, `CAT4_CVD_TRITANOPIA`

## Functions

14 top-level functions. Methods on the types above are documented by their declarations in `std/cat4_a11y.yev` and by `yevc doc std/cat4_a11y.yev`.

```text
fn cat4_index_of(s: &String, needle: &String) -> Int
fn cat4_contains(s: &String, needle: &String) -> Bool
fn cat4_index_of_from(s: &String, needle: &String, from: Int) -> Int
fn cat4_lower_text(s: &String) -> String
fn cat4_find_by_label(tree: &A11yTree, needle: &String) -> Int
fn cat4_label_is_secret(label: &String) -> Bool
fn cat4_mask_range(text: &String, start: Int, end: Int) -> String
fn cat4_scrub_text(text: &String) -> String
fn cat4_announce(tree: & mut A11yTree, message: &String, assertive: Bool) -> Unit
fn cat4_safe_value(tree: &A11yTree, id: Int) -> String
fn cat4_cvd_channel(v: Float) -> Int
fn cat4_simulate_cvd(color: Int, kind: Int) -> Int
fn cat4_cvd_distance(a: Int, b: Int, kind: Int) -> Int
fn cat4_cvd_confusable(a: Int, b: Int, kind: Int, threshold: Int) -> Bool
```
