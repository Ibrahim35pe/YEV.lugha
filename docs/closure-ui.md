# Closure: `yev.ui` (20.12) + `yev.graphics` (20.13) +
UI/Layout/Rendering/Input engines (ch. 18/19, Mobile 3.2/5.1)

Classification (Ibrahim's categories): **(2) complete except
device proof** for all six components at the logic/decision
layer. Every catalog component, type, function, design property
and event in the documents is implemented and tested on this
machine; rendering produces real pixels (PPM images verified
byte-wise). What remains is category (2) only: a real OS window,
GPU acceleration, native platform element adapters, and
touch/pen/controller hardware — all deferred to the phone stage
by Ibrahim's order. No closable-here remainder is left in
category (3) for these components. Chapter 19/20 as wholes stay
partial (other sections/engines are separate closure items;
State/Animation remain blocked awaiting Ibrahim's explicit
confirmation, so state *binding* internals belong to that item —
the UI tree, lifecycle, reconciliation and input side are here).

Evidence: `scripts/check_closure_ui.py` — **188 REF
comparisons** against independent Python references (`math`,
`colorsys`, matrix geometry, numeric bezier integration, the CSS
flexbox/grid-track algorithms, Python string operations for the
text editor), plus an outside-developer trial: an Arabic RTL
notes app (app bar, search, cards with margin/radius/border/
shadow, button) built only with the catalog surface and rendered
at 2x density to a real 780x1688 PPM, verified in Python
(header, raster length, sampled colours, non-background
coverage) and visually inspected. Regressions: `cargo test`
81/81, `check_mobile.py` PASS (mobile_ui_test 315 checks),
`tests/engines/gfx_ui.yev` ALL CHECKS PASSED, gfx demos OK,
`all_std` coexistence OK, AArch64 emission + clang assembly OK
(execution is device proof, deferred).

## Requirements enumerated from the documents

### 20.12 `yev.ui` — components (28)
App (`MuiApp`), Screen, Component, Column, Row, Stack, Grid,
Text, Button, Icon, Image, TextField, SecureField, Checkbox,
Toggle (=Switch), RadioGroup, Slider, Progress, ListView, Table,
Dialog, Sheet, Menu, NavigationStack, TabView, ScrollView,
Canvas — all constructors in `std/mobile_ui.yev` (`mui_*`), each
measured/arranged/rendered/hit-tested/semantically described.
Ch. 19.2 adds Flow, Wrap, Spacer, Divider, RichText, Label,
SelectableText, Badge, Radio, Picker, Video, Chart, MapView,
Gesture, DragArea, DropZone, ContextMenu, Tooltip, TabBar,
Drawer, Route, Card, Panel, List, Collection, LazyList,
StatusBar, SafeArea, KeyboardAvoidance, Window, AppLifecycle —
also present. Mobile 5.1 adds TextArea, AppBar, NavigationBar,
BottomSheet, Toast, Date/TimePicker, SearchField, Form,
ValidationMessage, Avatar, Empty/LoadingState — pre-existing,
regression-tested.

### 20.12 — events (9) and design properties (17)
onTap, onLongPress, onChange, onSubmit, onFocus, onBlur
(pre-existing `MUI_EVENT_*` queue), onAppear/onDisappear (added:
navigation push/pop, `mui_appear`/`mui_disappear`, lifecycle
state machine with rejected invalid transitions).
Properties: padding, margin, width, height, minSize, maxSize,
alignment, spacing, background, border, radius, shadow,
opacity, font, color, accessibilityLabel — all setters, all
effective in measure (margin/min/max/aspect), arrange (margin
insets the box) and render (border/radius/shadow/opacity).

### 20.13 `yev.graphics` — types (14) and functions (11)
Canvas=`GfxCanvas`, Path=`GfxPath` (move/line/quad/cubic/close,
flatten, bounds, length, winding/even-odd contains, fill,
stroke with caps/joins/dashes), Paint=`GfxPaint`,
Brush=`GfxBrush` (solid/gradient), Shader=`GfxShader`
(solid/linear/radial/checker/stripes, CPU-evaluated),
Texture/Bitmap=`GfxBitmap` (nearest/bilinear, clamp/repeat/
mirror), Mesh=`G3Mesh`, Material=`G3Material` (added),
Camera=`G3Camera`, Scene=`G3Scene` (added), Transform=
`GfxTransform` (per-mille affine: compose/invert/apply),
Color=`GfxColor` (alpha, hex parse/format, HSL both ways),
Gradient=`GfxGradient` (multi-stop linear/radial).
Functions under their exact catalog names: `drawLine`,
`drawRect`, `drawCircle`, `drawPath`, `drawImage`, `drawText`,
`createShader`, `loadTexture`, `setTransform`, `beginFrame`,
`endFrame` — on `GfxContext` (transform/clip save-restore
stack, paint, frame accounting: draw calls, dirty union,
dropped-frame detection, vsync render decision).
Spec note honoured: 2D first; 3D is the later stage
(`std/graphics3d.yev`), completed here only to the catalog
type list (Material/Scene).

### Engines (ch. 18) and ch. 19 / Mobile 5.1
- **UI**: declarative description tree + keyed reconciliation
  (create/remove/update/move patches; identical trees patch
  zero — no full rebuild), lifecycle, native-vs-custom-drawn
  decision (Mobile 3.2: secure/text-entry/pickers stay native,
  canvas/chart/map custom, pixels override), theme
  light/dark/system/**high-contrast**, RTL layout+text
  alignment, responsive size classes, dynamic type, density.
- **Layout**: measure/arrange, column/row/stack/grid/flow/wrap,
  flex grow/**shrink/basis solver**, **grid track solver**
  (fixed + fr), margin/min/max/aspect constraints, safe area,
  keyboard avoidance, scroll/lazy virtualization (pre-existing
  sectioned list + virtual grid included).
- **Rendering**: software rasterizer (lines incl. Xiaolin Wu
  AA, circles, ellipses, triangles, rounded rects, arcs/pies,
  gradients, shaders, path fill/stroke, bitmap transform),
  **layer compositing** (normal/multiply/screen/add, opacity),
  **dirty-rectangle diff**, frame metrics + vsync decision,
  **LRU image cache** with hit/miss accounting, Arabic shaping
  renderer integrated into `drawText`.
- **Input**: touch (tap/long-press/swipe/fling), **pen/mouse**
  pointer events with pressure/tilt, hover + tooltip, **wheel**
  scrolling to the scrollable under the point, **multi-touch
  pinch/rotate recognition**, **drag-and-drop** sessions,
  **game controller** (spatial directional focus, A/B),
  keyboard with **modifiers/shortcuts**, codepoint text editor
  (cursor/selection/word movement), focus trap in modals,
  scroll fling physics + overscroll.

## Defects found by probing and fixed

- **Arabic typing was dropped**: `mui_type_text` fed UTF-8 bytes
  to a key handler that only accepted ASCII; backspace deleted
  one byte, corrupting Arabic into invalid UTF-8. Now
  codepoint-based end to end (typing, backspace, max_len,
  obscure dots, text measurement, rendering).
- **Focus escaped modals**: Tab from a dialog landed on
  background fields. Focus order now traps inside the top modal;
  focusing a nonexistent/invisible/disabled node is rejected
  (ghost focus), while scroll-clipped fields can still focus
  (they scroll into view).
- **Slider ignored RTL**: right edge gave maximum in RTL; track,
  fill and thumb now mirror, with rounded value mapping.
- **Unbounded raster work**: `fill_circle(r=100000000)` hung
  (>5s, billions of off-canvas pixels); fill circle/ellipse/
  triangle, gradients and scaled blit now clip scan boxes to
  the canvas — identical pixels, bounded work.
- **Modal scrim holes**: stepping 2dp left undimmed pixels at
  density > 1; now every physical pixel.
- **Arabic text 2x too tall** in UI rendering (16-unit glyph
  cell vs 7-unit ASCII font) and app-bar title drawn offscreen
  in RTL; scale mapping + RTL alignment fixed, verified
  visually on the rendered scene.
- Path length/flattening truncation lost ~3% on curves;
  rounding fixed (192 -> 200 vs numeric integration).

## Honest limits (named, not hidden)

- No OS window, GPU, or native element adapters here — the
  decision layer (`mui_render_mode_for`, injected input,
  presented canvas/dirty rect) is complete; platform adapters
  and device proof are the phone stage (category 2).
- Arabic rendering is the geometric shaped-stroke renderer,
  not a typographic font (no OpenType/kerning); mixed-direction
  text is run-based, not full UAX #9 bidi.
- Shaders are the fixed catalog kinds evaluated on CPU, not a
  programmable shader language; a GPU backend would compile
  the same kinds.
- Node opacity applies to the node's own box fill, not a
  whole-subtree offscreen pass; font family is carried for the
  backend (one bitmap family renders here), weight/style size
  do render.
- Path fill is O(bounds area x edges) — correct, not scanline-
  optimized; pinch rotation is exact for axis cases and
  ~1-degree accurate otherwise; 3D scene occlusion is
  per-mesh painter order.
- State/Animation engines remain blocked awaiting Ibrahim's
  explicit confirmation (separate closure items); Studio's
  interactive designer is a tools item — the preview path
  (render tree to image) is proven here.
