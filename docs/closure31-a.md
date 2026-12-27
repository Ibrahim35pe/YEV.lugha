# Closure batch 31 track A — Graphics 3D enumeration audit

Base `53ae557` (closure batch 30 merged), branch
`closure31-a`, worktree `~/workspace/yev-wt31a`. No push.
Blocked content untouched (`yev.net` UTS #46/DNSSEC,
`yev.device`/`yev.media`, `selfhost/`).

This is the per-component enumeration audit that
`docs/closure30-audit.md` named as the honest way to move
the counter for Graphics 3D: it was (3) partial because
"the engine has never been re-enumerated item-by-item
against chapter 18 since batch 16, so promoting it on
stage-tail evidence alone would be assertion, not audit."

Counter definitions (`docs/CLOSURE_PASS.md`): (1) complete
in full here — every document item implemented and tested
on this machine; (2) complete except deferred device
proof — logic complete and tested here, only the platform
adapter / phone proof deferred to the last stage;
(3) partial — named remainders closable here remain.
Before this batch: 118 std units, 5 libraries complete in
full here, 30 complete except deferred device proof,
chapters 0/31 in the documents' full sense, Graphics 3D
in (3).

## What the documents actually require

Both PDFs were read in full for graphics content
(`YEV_Specification_Draft_0_2_AR.pdf`,
`YEV_Mobile_Extensions_Specification_0_1_AR.pdf`). The
Graphics 3D surface is named in exactly these places:

- Spec ch. 18 engine table: "YEV Graphics 3D Engine —
  scenes, camera, materials, lighting, and Mesh" (P2).
  Ch. 18 intro: an engine is a core component that
  coordinates a complex service and offers a stable API.
- Spec 20.13 `yev.graphics`: 14 types (Canvas, Path,
  Paint, Brush, Shader, Texture, Bitmap, Mesh, Material,
  Camera, Scene, Transform, Color, Gradient) and 11
  functions (drawLine, drawRect, drawCircle, drawPath,
  drawImage, drawText, createShader, loadTexture,
  setTransform, beginFrame, endFrame), with the note
  "the first release starts with 2D drawing; 3D is
  treated as a later independent stage."
- Spec ch. 18 Rendering Engine row: 2D drawing, GPU
  acceleration, layer compositing (P1) — the presentation
  neighbour of Graphics 3D.
- Spec ch. 27 roadmap M8 (advanced engines): 2D/3D
  graphics, media, network, advanced storage, with
  "independent performance, compatibility and security
  measurements" as the transition criterion.
- Mobile 5.4 Animation & Graphics Engine: UI transitions,
  component motion, 2D graphics and app-UI effects, using
  the GPU when needed; not designed as a standalone game
  engine; must respect reduced-motion settings and
  power/thermal limits and allow quality degradation
  under resource pressure.
- Mobile 1.4 out of scope: creating a standalone game
  engine is excluded (graphics/audio/touch may be used in
  phone apps only). [declared]

There is no other 3D requirement in either document: no
shader language, no named file format, no physics, no
game loop is specified. Sub-surfaces below (light kinds,
shadow consumption, ortho camera, OBJ vt/vn) are the
reasonable content of the five ch. 18 words — scenes,
camera, materials, lighting, Mesh — audited so the
promotion is not assertion.

## Enumeration (47 items)

Status: done = implemented and tested here; device =
logic/policy here, platform adapter or phone proof
deferred; declared = by design in the documents.

| # | Requirement (source) | Status | Evidence |
|---|---|---|---|
| G1 | Scenes (ch. 18) | done | `G3Scene`/`g3_scene_*` in `std/graphics3d.yev`: flat scene + scene graph `G3Graph` with parent TRS, shared-depth render, transparent pass, AA; remove/clear/find added this batch |
| G2 | Camera (ch. 18) | done | `G3Camera` perspective (fov/near/far/up), look-at, project; ortho scene render + unproject + screen ray added this batch |
| G3 | Materials (ch. 18) | done | `G3Material` colour/roughness/metalness/emissive/opacity, all consumed by the depth/lights renderers (batch 20 + this batch) |
| G4 | Lighting (ch. 18) | done | Flat + Blinn-Phong shading, shadow map; coloured directional/point/spot lights, ambient control and shadowed scene render added this batch |
| G5 | Mesh (ch. 18) | done | `G3Mesh`, primitives (cube/pyramid/sphere/cylinder/cone/torus/plane), merge/flip/transform, bounds, volume/area/centroid, vertex normals, frustum culling, ray picking, OBJ import/export; OBJ vt/vn resolution added this batch |
| G6 | Stable API (ch. 18 intro) | done | 184 top-level functions in `std/graphics3d.yev`, documented in `docs/std/graphics3d.md` with a runnable example; additions only this batch, no signature changed |
| G7 | P2 priority, later stage (ch. 18/20.13) | declared | Scheduling note in the documents, not work owed |
| G8 | Canvas (20.13) | done | `GfxCanvas` in `std/gfx.yev` (already (2) via `yev.graphics`) |
| G9 | Path (20.13) | done | `GfxPath` + flatten/fill/stroke in `std/gfx.yev` |
| G10 | Paint (20.13) | done | `GfxPaint` in `std/gfx.yev` |
| G11 | Brush (20.13) | done | `GfxBrush` solid/gradient in `std/gfx.yev` |
| G12 | Shader (20.13) | done | `GfxShader`/`createShader` procedural 2D shaders in `std/gfx.yev`; GPU shader compilation is G35/device |
| G13 | Texture (20.13) | done | `loadTexture`, bitmap sampling, `G3TexturedMesh` perspective-correct textured rasterizer |
| G14 | Bitmap (20.13) | done | `GfxBitmap` in `std/gfx.yev` |
| G15 | Mesh type (20.13) | done | = G5 |
| G16 | Material type (20.13) | done | = G3 |
| G17 | Camera type (20.13) | done | = G2 |
| G18 | Scene type (20.13) | done | = G1 |
| G19 | Transform (20.13) | done | `Mat4` compose/decompose/inverse/normal matrix + `GfxTransform` 2D |
| G20 | Color (20.13) | done | `GfxColor` RGB/RGBA/HSL/hex in `std/gfx.yev` |
| G21 | Gradient (20.13) | done | `GfxGradient` linear/radial multi-stop in `std/gfx.yev` |
| G22 | drawLine (20.13) | done | `drawLine` in `std/gfx.yev` |
| G23 | drawRect (20.13) | done | `drawRect` in `std/gfx.yev` |
| G24 | drawCircle (20.13) | done | `drawCircle` in `std/gfx.yev` |
| G25 | drawPath (20.13) | done | `drawPath` in `std/gfx.yev` |
| G26 | drawImage (20.13) | done | `drawImage` in `std/gfx.yev` |
| G27 | drawText (20.13) | done | `drawText` incl. Arabic shaping in `std/gfx.yev` |
| G28 | createShader (20.13) | done | `createShader` in `std/gfx.yev` |
| G29 | loadTexture (20.13) | done | `loadTexture` in `std/gfx.yev` |
| G30 | setTransform (20.13) | done | `setTransform` on `GfxContext` in `std/gfx.yev` |
| G31 | beginFrame (20.13) | done | `beginFrame` in `std/gfx.yev` |
| G32 | endFrame (20.13) | done | `endFrame` in `std/gfx.yev` |
| G33 | First release 2D, 3D later stage (20.13) | declared | Both halves exist now; the note is scheduling |
| G34 | 2D drawing (Rendering row) | done | `std/gfx.yev` software renderer, PPM in/out (Rendering already (2)) |
| G35 | GPU acceleration (Rendering row) | device | `std/gpu.yev` decision layer (tiers, fallback, adaptive quality) tested here; GLES/Vulkan renderer + GPU/window presentation is the device stage |
| G36 | Layer compositing (Rendering row) | done | `GfxLayer`/`gfx_composite_layers` in `std/gfx.yev` |
| G37 | UI transitions/2D/effects (mobile 5.4) | done | `std/animation.yev` + `std/gfx.yev` (Animation already (2)) |
| G38 | GPU when needed (mobile 5.4) | device | = G35 |
| G39 | Not a game engine (mobile 5.4) | declared | Scope limit honoured: no game loop/physics built |
| G40 | Respect reduced motion (mobile 5.4) | done | `anim_motion_policy_*` in `std/animation.yev`; device setting signal is device proof |
| G41 | Power/thermal limits (mobile 5.4) | done | Motion policy + `gpu_adapt` thermal/battery inputs in `std/gpu.yev`; real device signals deferred |
| G42 | Quality degradation (mobile 5.4) | done | `gpu_quality_step`/`gpu_adapt` hysteresis in `std/gpu.yev`; AA is opt-in, software path always available |
| G43 | No standalone game engine (mobile 1.4) | declared | Out of scope in the document itself |
| G44 | 2D/3D advanced engines (M8) | done | G1–G6 + G34 |
| G45 | Independent performance measurements (M8) | done | Software-path measurement in `scripts/check_closure31_a.py` (printed ms/frame, no fps claim); device GPU frame rates are device proof |
| G46 | Independent compatibility measurements (M8) | done | Analytic comparisons in the check script + existing suites (`check_engines7`, closure 19/20 graphics checks, wave7/deepen/spec engine tests) |
| G47 | Independent security measurements (M8) | done | Fail-closed parsing/rendering audited here: invalid meshes, out-of-range OBJ indices (incl. vt/vn now), degenerate camera/light parameters all refuse or clamp, never panic or read out of range |

## Sub-surface audit of the five ch. 18 words

Found closable here and closed this batch (additions only
in `std/graphics3d.yev`, +21 functions, 163 → 184):

1. **Lighting was one white directional light** with a
   fixed ambient (0.25 flat / 0.15 Blinn-Phong) and no
   colour, intensity, point or spot source. Closed:
   `G3Light` with `g3_light_directional`/`g3_light_point`/
   `g3_light_spot`, `g3_shade_lights` (coloured lights,
   intensity, range attenuation `(1-d/range)^2` or
   `1/(1+d*d)`, spot cone smoothstep, caller ambient),
   `g3_render_lights_into`, `g3_scene_render_lights`
   (shared depth, opaque first, transparent
   back-to-front). Verified against an independent Python
   implementation of the documented formula.
2. **The shadow map was never consumed by a scene
   renderer** (standalone build + factor query only).
   Closed: `g3_scene_render_shadowed` builds one map from
   all scene meshes under the first directional light and
   applies the PCF factor per triangle (flat shading).
   Verified: overhead light + hovering cube darkens tiled
   ground only in the shadowed render.
3. **Camera was perspective-only with no inverse.**
   Closed: `g3_scene_render_ortho` (parallel projection,
   verified depth-invariant screen size where perspective
   shrinks), `g3_unproject` (round-trip with `g3_project`)
   and `g3_screen_ray` (centre ray picks the cube, corner
   ray misses).
4. **OBJ face vt/vn indices were parsed then discarded**:
   `g3_obj_parse` returns the raw vt/vn lists, so a
   textured OBJ whose face indices differ from vertex
   order could not be built, and out-of-range vt/vn
   indices were silently ignored. Closed:
   `g3_obj_parse_full` resolves every v/vt/vn corner
   (negative relative indices, `v//vn` form), splits
   vertices where one position carries different uv/normal
   pairs, validates every index, returns per-vertex
   uvs/normals aligned for `G3TexturedMesh`;
   `g3_obj_export_uv` round-trips. Old `g3_obj_parse`
   behaviour untouched.
5. **Scene/graph had no management surface.** Closed:
   `g3_scene_remove`, `g3_scene_clear`,
   `g3_graph_find_node`.

Already present and credited, not rebuilt: painter +
depth + textured rasterizers with near/far clipping,
backface culling, transparency sorting, 2x2 AA, scene
graph world matrices, keyframe animation sampling,
linear-blend skinning, frustum culling, ray
sphere/bounds/plane/pick, quaternions, matrix
inverse/ortho/frustum/compose/decompose/normal matrix,
mesh validity/volume/area/centroid/vertex-normals/merge/
flip, six primitives, OBJ v/vt/vn/f parsing with polygon
fan triangulation.

Named sub-limits that remain, honestly: shading is flat
per triangle (vertex normals exist for callers; no
Gouraud/per-pixel interpolation in the scene renderers),
shadow factor is per-triangle at the centroid, textured
rendering is unlit and double-sided, keyframe euler
angles lerp (no quaternion track), OBJ `usemtl`/`mtllib`
materials are accepted and ignored (no MTL parser — the
documents name no file format at all, so this is beyond
the enumerated surface, recorded here so it is not
hidden). None of these is a document item; they are
quality tails of a software renderer, of the same kind
the (2) components carry.

## Remaining, by name

- **Device**: GPU/window presentation — GLES/Vulkan
  renderer consuming the same mesh/camera/material types,
  GPU shader compilation, real frame presentation on
  Android/iOS, device reduced-motion/thermal/power
  signals, device GPU performance measurement. The
  decision/policy logic for all of these is implemented
  and tested here (`std/gpu.yev`, `std/animation.yev`).
- **Declared**: no standalone game engine (mobile 1.4 /
  5.4); P2/later-stage scheduling notes.
- **Blocked**: none. This component touches no blocked
  track.
- **Closable here**: none found in this enumeration
  after the five closures above.

## Classification verdict

Graphics 3D moves from (3) partial to **(2) complete
except deferred device proof**: every enumerated
document item is implemented and tested here, and the
only remainder is the GPU/window platform adapter and
phone proof, which is exactly what (2) means. It is not
(1): GPU presentation is a document item (G35/G38) that
cannot be completed on this machine.

Counter after this batch, if the parent accepts the
promotion: 118 std units (none added), 5 libraries
complete in full here, **31 complete except deferred
device proof** (30 + Graphics 3D), chapters still 0/31
(ch. 18 and 20 remain partial while other (3) components
remain), no stage 1–13 fully closed. This track does not
edit the counter documents; the recount belongs to the
audit track.

## Verification

`scripts/check_closure31_a.py`: enumeration/document
claims, symbol presence, 118 units, analytic light
comparisons (directional/point/spot/attenuation/cone/
shadow factor/two-light sum), scene/ortho/shadowed
renders, unproject/screen-ray round-trip and picking,
OBJ vt/vn splitting/validation/round-trip/textured
render, M8 software performance measurement, existing
example still runs. **53/53 passed** with the worktree
`yevc` release build (software sphere render measured
roughly 0.4–1.3 s/frame at 128x128 under varying machine
load — a measurement, not an fps claim).
`docs/std/graphics3d.md` regenerated for this unit with
the generator's own page function (184 functions). The
full `scripts/gen_std_docs.py` run is broken at base —
118 units but only 103 examples, it dies on
`examples/std/android_decisions.yev` — a pre-existing
docs-track remainder, not touched here. No push.
