# `std/emoji.yev`

Emoji and icon drawing (written in YEV).

The text engine's font table has no emoji glyphs, so an
emoji inside a label used to render as "?". This unit
draws the common emoji as vector shapes on a gfx canvas
instead -- no external font, no image assets, no other
language. About 150 common codepoints are drawn as
recognisable shapes (faces, hands, hearts, weather,
objects, food, animals, transport, status symbols);
emoji_has lists exactly those. Unknown emoji report
false from emoji_draw and are removed by emoji_strip,
so they never show as "?". Skin-tone modifiers,
variation selectors and ZWJ sequences are handled: a
sequence draws its first component once.

## Status

**(1) complete in full here** — component `emoji`; audit basis: vector emoji/icon drawing in YEV; host-tested example (studio fix). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/emoji.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/emoji.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/emoji.yev (see docs/std/emoji.md).
// Build and run: yevc run examples/std/emoji.yev
// Expected stdout:
// fire=true
// drawn=true
// stripped-len=6
import "../../std/emoji.yev";

fn main() -> Int {
    println("fire=" + to_string(emoji_has(128293)));
    var canvas = gfx_canvas_new(64, 64, 0);
    println("drawn=" + to_string(
        emoji_draw(&mut canvas, 128293, 32, 32, 48)));
    println("stripped-len=" + to_string(emoji_strip(&"hello 🔥").len()));
    return 0;
}
```

Output:

```output
fire=true
drawn=true
stripped-len=6
```

## Functions

21 top-level functions. Methods on the types above are documented by their declarations in `std/emoji.yev` and by `yevc doc std/emoji.yev`.

```text
fn emoji_has(cp: Int) -> Bool
fn emoji_is_emoji(cp: Int) -> Bool
fn emoji_is_modifier(cp: Int) -> Bool
fn emoji_all(text: &String) -> List<Int>
fn emoji_first(text: &String) -> Int
fn emoji_strip(text: &String) -> String
fn emoji_disc(canvas: &mut GfxCanvas, cx: Int, cy: Int, r: Int, color: Int) -> Unit
fn emoji_line(canvas: &mut GfxCanvas, x0: Int, y0: Int, x1: Int, y1: Int, color: Int, t: Int) -> Unit
fn emoji_rect(canvas: &mut GfxCanvas, x: Int, y: Int, w: Int, h: Int, r: Int, color: Int) -> Unit
fn emoji_tri(canvas: &mut GfxCanvas, x0: Int, y0: Int, x1: Int, y1: Int, x2: Int, y2: Int, color: Int) -> Unit
fn emoji_arc(canvas: &mut GfxCanvas, cx: Int, cy: Int, r: Int, color: Int, t: Int) -> Unit
fn emoji_heart(canvas: &mut GfxCanvas, cx: Int, cy: Int, s: Int, color: Int, t: Int) -> Unit
fn emoji_star(canvas: &mut GfxCanvas, cx: Int, cy: Int, s: Int, color: Int, t: Int) -> Unit
fn emoji_check(canvas: &mut GfxCanvas, cx: Int, cy: Int, s: Int, color: Int, t: Int) -> Unit
fn emoji_cross(canvas: &mut GfxCanvas, cx: Int, cy: Int, s: Int, color: Int, t: Int) -> Unit
fn emoji_doc(canvas: &mut GfxCanvas, cx: Int, cy: Int, s: Int, paper: Int, line_col: Int, t: Int) -> Unit
fn emoji_face(canvas: &mut GfxCanvas, cx: Int, cy: Int, s: Int, skin: Int) -> Unit
fn emoji_eyes(canvas: &mut GfxCanvas, cx: Int, cy: Int, s: Int, color: Int) -> Unit
fn emoji_smile(canvas: &mut GfxCanvas, cx: Int, cy: Int, s: Int, color: Int, t: Int) -> Unit
fn emoji_frown(canvas: &mut GfxCanvas, cx: Int, cy: Int, s: Int, color: Int, t: Int) -> Unit
fn emoji_draw(canvas: &mut GfxCanvas, cp: Int, cx: Int, cy: Int, size: Int) -> Bool
```
