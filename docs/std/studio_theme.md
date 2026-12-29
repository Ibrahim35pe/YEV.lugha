# `std/studio_theme.yev`

Studio shared design theme (written in YEV).

One token set for the Studio live preview and the phone
renderer (std/studio_ui.yev): the preview CSS in
studio/src/ui.html uses these exact values, and the
phone engine reads them from here, so what the
developer sees in the preview is what the APK draws.
Dark is the authored identity; light is the settings
toggle variant. Palette is deliberately saturated with
strong card/background separation: the previous muted
navy read faded on the phone, especially after the old
low-resolution frame was bilinear-upscaled. Per-app
accent colours live in std/studio_ui.yev identity.

## Status

**(1) complete in full here** — component `studio_theme`; audit basis: shared preview/phone design tokens in YEV; host-tested example (studio fix). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/studio_theme.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/studio_theme.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/studio_theme.yev (see docs/std/studio_theme.md).
// Build and run: yevc run examples/std/studio_theme.yev
// Expected stdout:
// dark-bg=11
// accent=52
// radius=18
import "../../std/studio_theme.yev";

fn main() -> Int {
    println("dark-bg=" + to_string(gfx_red_of(theme_bg_top(true))));
    println("accent=" + to_string(gfx_red_of(theme_accent())));
    println("radius=" + to_string(theme_radius_card()));
    return 0;
}
```

Output:

```output
dark-bg=11
accent=52
radius=18
```

## Functions

34 top-level functions. Methods on the types above are documented by their declarations in `std/studio_theme.yev` and by `yevc doc std/studio_theme.yev`.

```text
fn theme_bg_top(dark: Bool) -> Int
fn theme_bg_mid(dark: Bool) -> Int
fn theme_bg_bottom(dark: Bool) -> Int
fn theme_text(dark: Bool) -> Int
fn theme_muted(dark: Bool) -> Int
fn theme_faint(dark: Bool) -> Int
fn theme_card(dark: Bool) -> Int
fn theme_button(dark: Bool) -> Int
fn theme_field(dark: Bool) -> Int
fn theme_row(dark: Bool) -> Int
fn theme_border(dark: Bool) -> Int
fn theme_nav_bg(dark: Bool) -> Int
fn theme_primary_from() -> Int
fn theme_primary_to() -> Int
fn theme_accent() -> Int
fn theme_selected_bg(dark: Bool) -> Int
fn theme_track(dark: Bool) -> Int
fn theme_radius_card() -> Int
fn theme_radius_button() -> Int
fn theme_palette_count() -> Int
fn theme_palette_name(palette: Int) -> String
fn theme_pal_bg_top(palette: Int, dark: Bool) -> Int
fn theme_pal_bg_mid(palette: Int, dark: Bool) -> Int
fn theme_pal_bg_bottom(palette: Int, dark: Bool) -> Int
fn theme_pal_primary_from(palette: Int) -> Int
fn theme_pal_primary_to(palette: Int) -> Int
fn theme_pal_accent(palette: Int) -> Int
fn theme_pal_card(palette: Int, dark: Bool) -> Int
fn theme_pal_border(palette: Int, dark: Bool) -> Int
fn theme_pal_selected_bg(palette: Int, dark: Bool) -> Int
fn theme_pal_nav_bg(palette: Int, dark: Bool) -> Int
fn theme_pal_track(palette: Int, dark: Bool) -> Int
fn theme_pal_text(palette: Int, dark: Bool) -> Int
fn theme_pal_muted(palette: Int, dark: Bool) -> Int
```
