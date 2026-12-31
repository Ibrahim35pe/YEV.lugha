# Closure72-c — Studio mui preview layout engine + app proof

Base `7a5cc5d`, additions only, no commit/push/upload.
Scope: `studio/` + `scripts/check_closure72_c.py` + this doc;
`apps/` unchanged (ExternalApp re-verified, not modified).

## What changed

The closure71-c remainder — "mui preview is a static literal
extraction stacked in source order; it does not run the mui
layout engine (measure/arrange, rows/columns, scroll)" — is
closed as far as a static preview can close it. New
`studio/src/mui_preview.rs` (wired from `preview_json_computed`
in `studio/src/studio.rs`, module in `studio/src/lib.rs`):

- **Tree rebuild**: every mui constructor's parent argument,
  container nesting (column/row/stack/grid/scroll/wrap/card/
  form/list/tab-bar/safe-area/empty/loading/dialog/…), and
  layout setters (`mui_set_flex/flex_basis/flex_shrink/
  padding/gap/align/justify/pref_size/margin/min/max/columns/
  scroll/visible/enabled/checked/selected/icon/text_style/
  radius/aspect/background/color/colors/text/label/parent`,
  `mui_select_tab`, `mui_open/close`, `mui_add` by kind
  constant). Multi-line calls, field bindings
  (`app.name_id = mui_input(…)`), and literal string/int/bool
  variables resolve.
- **Measure/arrange mirroring `std/mobile_ui.yev`**: engine
  defaults (root column gap 8 stretch, row gap 8 centre,
  card/dialog padding 16, tokens appbar 56 / tabbar 64 /
  touch 48, typography line-height 1.5x), column stretch
  with fixed-size exceptions, row flex + RTL main-axis
  mirror, grid remainder columns + RTL mirror, wrap lines,
  stack alignment, scroll viewport clipping with
  `content_h`/`scroll_max`, lazy list, flex distribution,
  overflow shrink (scroll viewports shrink before fixed
  controls), safe insets, font scale, overlay placement
  (dialog centred, sheet bottom, drawer RTL side, toast)
  only when open. Coordinates scale onto the Studio
  360x640 canvas; theme keeps the app dp size.
- **Design-parity contract** (documented at the top of
  `mui_preview.rs`): branches are taken at the app's
  statically-known default state (struct-field/literal
  defaults — keyboard closed, no crash report, filter 0;
  unknown condition takes its first branch); loop bodies
  are row templates, literal bounds replicate
  (`while col < 4` → 4 chips); dynamic text keeps its
  measured box (`dynamic:true`, rendered `···`) instead of
  collapsing the layout; dynamic RTL with Arabic UI text
  previews RTL, dynamic dark previews light; bare
  `mui_tab`s under the root still group into the implicit
  bottom tab bar (closure71-c), while a real `mui_tab_bar`
  flows in column order at 64dp like the engine.
- **Theme/render**: full light/dark schemes value-for-value
  from `mui_color_scheme_light/dark` (incl.
  primary_container, surface_variant, error), `layout:
  "measure-arrange"`, node/dynamic/scroll counts in theme
  JSON; widgets gain `label`, `clipped`, `clip_top/bottom`,
  `dynamic`, `content_h`, `enabled`. `studio/src/ui.html`
  renders tab/tabbar/scroll/divider/avatar/badge/icon,
  wrapped labels, two-line fields (caption label + value),
  empty-state title+message, engine resolved colours
  (appbar/tabbar/card/field = surface — closure71-c drew
  the appbar primary, which the engine does not; button =
  primary; selected tab = primary_container pill;
  checkbox/switch/label transparent), and scroll
  clip-path. `ui_add_*` apps keep the studio identity.

Live probe (Studio `/api/preview`, host):
- `apps/external`: 16 widgets / 20 nodes, RTL, scroll
  content 209 / max 0 — appbar 0,0,360,56; input row
  flex 3:1 RTL (input x104 w240, إضافة x16 w80);
  tab bar in flow y208 h64, first tab selected at right;
  habit row + حذف inside scroll, empty state below it;
  switch + keyboard button at the bottom. No crash block,
  no keyboard rows (default state).
- `apps/external`: 25 widgets / 30 nodes, 8 category
  chips (2 rows × 4, w79), scroll content 168 / max 67
  with the empty state clipped by the viewport.
- Every `mui_` source under apps/examples/std/tests
  previewed without panic or out-of-canvas geometry.

## Screenshots (host-rendered, not device captures)

- `~/workspace/your_files/yev-studio-editor-b72.png` —
  Studio editor open on `apps/external` `screen_home`
  with the live phone preview large beside the code
  (headless Chromium against the local Studio server,
  host-rendered, visually verified).
- `~/workspace/your_files/yev-app-b72.png` — ExternalApp
  all-5-screens contact sheet via
  `studio/scripts/render_screens.py` (same studio_ui
  engine the APK uses).

## ExternalApp re-verification (unchanged code)

- `yevc build apps/external/src/main.yev` + run: exit 0,
  5 screens / 83 widgets, `فحوص: 14 · فشل: 0`, computed
  preview values as before (6 products, 100 units, 7300).
- `yevc mobile check apps/external`: 0 errors, same
  3 warnings (min_android 23, unknown store data-type
  mapping, generated manifest not committed).
- APK not rebuilt (app code unchanged since batch 71);
  phone install/feel still awaits Ibrahim's device.

## Verification

- `cargo test --manifest-path studio/Cargo.toml --
  --test-threads=1`: 32/32 (25 lib incl. 3 new
  `preview_mui_layout_*` tests + the 2 closure71-c mui
  tests unchanged and passing; 3+3+1 integration).
- `python3 scripts/check_closure72_c.py`: fails=0.
  It supersedes `check_closure71_c.py` for the mui
  preview contract: 71-c's static needles pointed into
  `studio.rs`, where the extraction used to live, and
  fail (11) now that it lives in `mui_preview.rs` with
  engine-true tab-bar flow. Integrator: swap the
  `closure71_c` gate in `scripts/run_checks.py` for
  `closure72_c` (run_checks is track-D scope, untouched
  here). ExternalApp/i18n needles are carried into 72-c.
- Clippy: no new warnings except needless-range-loop
  style notes in grid arrange (index needed for column
  geometry) and one `or_else` closure note.

## Honest remainders

- Still a static literal tree: it does not execute the
  app or evaluate runtime data; text widths are estimated
  per script (Arabic ~0.58em), not measured with the gfx
  font, so wrap points can differ by a line from the
  phone. Exact pixels remain `mui_render_to_ppm` / phone.
- One screen at a time is not modelled for mui apps with
  several builder functions: trees merge in source order
  (per-function env/bindings reset, so handlers do not
  mutate the design tree). Navigation-stack top screen
  and open overlays are honoured; closed dialogs/drawers
  are not shown.
- Percent-sign bidi placement in rendered labels is an
  engine text-shaping trait, unchanged here.
- Phone proof of the preview-vs-device design match and
  of ExternalApp remains external (Ibrahim's phone).

## Preview-design fix (Ibrahim complaint, same batch)

The first b72 screenshot showed a pale sketch: diagnostics
dimmed the whole canvas to 45% opacity, mui colours were
washed out, dynamic text rendered `···`, wrapped Arabic
overlapped the next widget (CSS 15px vs 14px measure,
0.58em Arabic width), panel titles drew over inner labels,
and ExternalApp had no tab bar at all (nav authored before
the first `ui_screen` was filtered out with screen `""`)
and previewed in fixed studio purple instead of its own
rose/orange identity. Fixed in `ui.html`/`studio.rs`/
`mui_preview.rs` only:

- No opacity wash ever; mui appbar/button/tab-selected are
  solid primary, cards/fields solid surface with shadow,
  labels full-strength; dynamic text is a solid content
  bar, never dots; Arabic measure 0.64em + 1.6 leading and
  mui CSS sizes match the measure, so no overlap (ExternalApp
  hint verified two clean lines).
- ui_add identity theme from the server mirrors
  `studio_identity_for` (name from the header comment,
  same hash/table): ExternalApp previews rose/orange on a
  tinted ground with hero motif, stat cards, orange
  progress, red checks (no strikethrough), gradient
  primary button, and a real icon tab bar on every screen
  (nav emitted once, screen `"*"`); panel titles no longer
  draw over inner labels.
- Phone fills the preview pane (default 540px, no 1x cap),
  fits the visible stage after the screen chips populate,
  and refits on stage resize so the tab bar is never
  clipped behind the bottom tools; computed-values badge
  is one short line (full values in its tooltip).
- Verified visually (host-rendered): ExternalApp home +
  products screens and ExternalApp mui preview in the running
  Studio; screenshot above is the ExternalApp proof.

## Preview app-only cleanup (Ibrahim, same batch)

Ibrahim rejected the text around/inside the preview: the
pane now shows the phone app only. Removed from
`studio/src/ui.html`: the preview head (title + widget
count + computed-values badge), the screen-name tab row
above the phone, the empty-state helper text, the
in-pane diagnostics box (diagnostics stay in the bottom
output/problems box), hover titles on preview widgets,
the media-error placeholder text, and the dynamic-text
placeholder bar (a dynamic widget with no known value
renders blank — no `...`/`···`/helper text anywhere in
the pane). Screen switching is the app's own bottom nav
plus a wordless dot row above the phone (one dot per
screen, active dot highlighted, `aria-label` only).
The freed head/tab height goes to the phone, which now
fills the pane from the top. Screenshot
`yev-studio-editor-b72.png` regenerated and visually
verified host-rendered: dots + large ExternalApp phone,
no other text in the preview pane. This supersedes the
badge/screen-chips/dynamic-bar details above.
