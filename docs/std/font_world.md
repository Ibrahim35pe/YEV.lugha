# `std/font_world.yev`

YEV standard library: world-script text coverage
(written in YEV), over the embedded outline font in
std/gfx.yev.

The embedded font now carries, beside Arabic and Latin:
* Hindi -- Devanagari block + Extended (Noto Sans
Devanagari), with spacing vowel signs advancing and
the i-matra reordered before its cluster. Conjuncts
without a ligature glyph show the visible virama;
there is no OpenType GSUB shaping.
* Thai -- Thai block (Noto Sans Thai); above/below
marks are zero-advance over their base, preposed
vowels are spacing as typed. Line breaking can split
between clusters (Thai has no word spaces), so wrap
long Thai text with care.
* Chinese -- the 1299 han Unihan rates kFrequency 1-3
(the most common characters) + fullwidth forms, from
Noto Sans CJK. Rarer han fall back to '?'.
* Japanese -- hiragana, katakana (incl. phonetic
extensions), CJK symbols, and the han subset above
plus common kanji. Kanji outside the subset fall
back to '?'.
* Korean -- every hangul syllable, composed at draw
time from the 67 embedded jamo outlines (initial,
vowel, final boxes), plus compatibility jamo. The
composition is a faithful layout approximation, not
the font's own precomposed syllable glyphs.

Embedding those subsets costs roughly 0.35 MB of packed
outline data in binaries that link the text engine --
far less than the megabytes a full CJK font would add
to every APK, and no font file is needed at runtime.
Use world_missing_cps / world_coverage_milli to check a
text honestly before shipping it: a missing codepoint
is reported, never silently substituted.

## Status

**(3) not yet complete in the documents' full sense** — component `text`; audit basis: new unit (2026-12-29); named remainders in its header remain. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/font_world.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/font_world.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/font_world.yev (see docs/std/font_world.md).
// Build and run: yevc run examples/std/font_world.yev
// Expected stdout:
// devanagari coverage=1000 missing=0
// thai coverage=1000 missing=0
// han coverage=1000 missing=0
// kana coverage=1000 missing=0
// hangul coverage=1000 missing=0
// runs=2
// dominant=arabic
// ready=true
// greek=greek
// tamil=tamil
// rtl=true
// base_dir=rtl
import "../../std/font_world.yev";

fn report(script: Int) -> Int {
    let sample = world_sample(script);
    println(world_script_name(script) + " coverage=" + to_string(world_coverage_milli(&sample))
        + " missing=" + to_string(world_missing_cps(&sample).len()));
    return 0;
}

fn main() -> Int {
    report(WORLD_SCRIPT_DEVANAGARI);
    report(WORLD_SCRIPT_THAI);
    report(WORLD_SCRIPT_HAN);
    report(WORLD_SCRIPT_KANA);
    report(WORLD_SCRIPT_HANGUL);
    let mixed = "مرحبا world";
    println("runs=" + to_string(world_runs(&mixed).len()));
    println("dominant=" + world_script_name(
        world_dominant_script(&mixed)));
    println("ready=" + to_string(world_text_ready(&mixed)));
    println("greek=" + world_script_name(
        world_script_of(945)));
    println("tamil=" + world_script_name(
        world_script_of(2965)));
    println("rtl=" + to_string(world_is_rtl(&"123 مرحبا")));
    println("base_dir=" + if world_base_direction(
            &"مرحبا world") == WORLD_DIR_RTL {
        "rtl"
    } else { "ltr" });
    return 0;
}
```

Output:

```output
devanagari coverage=1000 missing=0
thai coverage=1000 missing=0
han coverage=1000 missing=0
kana coverage=1000 missing=0
hangul coverage=1000 missing=0
runs=2
dominant=arabic
ready=true
greek=greek
tamil=tamil
rtl=true
base_dir=rtl
```

## Types

- `struct WorldRun`

## Constants

`WORLD_SCRIPT_OTHER`, `WORLD_SCRIPT_ARABIC`, `WORLD_SCRIPT_LATIN`, `WORLD_SCRIPT_DEVANAGARI`, `WORLD_SCRIPT_THAI`, `WORLD_SCRIPT_HAN`, `WORLD_SCRIPT_KANA`, `WORLD_SCRIPT_HANGUL`, `WORLD_SCRIPT_HEBREW`, `WORLD_SCRIPT_GREEK`, `WORLD_SCRIPT_CYRILLIC`, `WORLD_SCRIPT_ARMENIAN`, `WORLD_SCRIPT_GEORGIAN`, `WORLD_SCRIPT_BENGALI`, `WORLD_SCRIPT_GURMUKHI`, `WORLD_SCRIPT_GUJARATI`, `WORLD_SCRIPT_TAMIL`, `WORLD_SCRIPT_TELUGU`, `WORLD_SCRIPT_KANNADA`, `WORLD_SCRIPT_MALAYALAM`, `WORLD_SCRIPT_SINHALA`, `WORLD_SCRIPT_LAO`, `WORLD_SCRIPT_TIBETAN`, `WORLD_SCRIPT_MYANMAR`, `WORLD_SCRIPT_ETHIOPIC`, `WORLD_SCRIPT_KHMER`, `WORLD_DIR_NEUTRAL`, `WORLD_DIR_LTR`, `WORLD_DIR_RTL`

## Functions

11 top-level functions. Methods on the types above are documented by their declarations in `std/font_world.yev` and by `yevc doc std/font_world.yev`.

```text
fn world_script_of(cp: Int) -> Int
fn world_script_name(script: Int) -> String
fn world_missing_cps(text: &String) -> List<Int>
fn world_coverage_milli(text: &String) -> Int
fn world_sample(script: Int) -> String
fn world_runs(text: &String) -> List<WorldRun>
fn world_dominant_script(text: &String) -> Int
fn world_text_ready(text: &String) -> Bool
fn world_script_direction(script: Int) -> Int
fn world_base_direction(text: &String) -> Int
fn world_is_rtl(text: &String) -> Bool
```
