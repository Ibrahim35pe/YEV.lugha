# Wave 7 engines: graphics3d / resource / plugin completion

Standard (Ibrahim, 2026-12-25): real completeness over breadth —
finish components to a defensible complete bar, nothing just for
show. This wave touches **three** units only
(`std/graphics3d.yev`, `std/resource.yev`, `std/plugin.yev`),
chosen because each is a named engine in Draft 0.2 §18
(Graphics 3D, Resource, Plugin; §17 plugin/dynamic modules,
§20.14 `yev.media` neighbour, §24 plugin isolation) not yet
brought to declared criteria in waves 3–6 (vision/audio/ml,
geo/game/server, animation/accessibility/localization,
state/navigation/observability), whose remaining gaps are
closable in pure YEV here and verifiable against independent
references. No new std units (79 total).

## Where the criteria come from

- **Spec documents.** Draft 0.2 §18 names the Graphics 3D,
  Resource and Plugin engines; §17 requires plugin/dynamic
  module support, §24 requires least-privilege plugin
  isolation. A GPU/window backend, an OS resource system and a
  code sandbox cannot be completed here and are classified as
  gaps, not claimed.
- **Parity bar.** What a developer expects from the equivalent
  library in a competing ecosystem, scoped to a pure-YEV,
  dependency-free, deterministic library: glm/three.js math +
  a correct CPU rasteriser for graphics3d; an asset bundle
  (Android resources / zip-manifest practice: variants,
  manifest, fingerprint, traversal-safe extraction) for
  resource; VS Code-style extension manifests + semver.org /
  npm range semantics for plugin.
- **Every criterion is tested** in
  `tests/wave7_engines/engines7_test.yev` (148 checks:
  graphics3d 58, resource 52, plugin 38) and
  `scripts/check_engines7.py` (51 REF verifications against
  Python `math` analytic geometry/trig/refraction, numpy
  compose+inverse, `hashlib`/`base64` reconstruction of the
  whole `.yres` text/manifest/fingerprint from the format
  spec, `fnmatch`, the official semver.org regex, and npm's
  documented range semantics over 54 cases), plus the
  outside-developer example
  `examples/graphics_resource_plugin.yev` and all-std
  coexistence (79 modules).
- Additions only: existing APIs and behaviour are preserved,
  except the documented defect fixes below.

## Defects found and fixed (verified before fixing)

- Graphics3d: the cylinder was wound **inward** (signed volume
  −6.123 for r=1,h=2; the renderer drew 44 back faces instead
  of 12 front faces and flat shading lit the inside of the far
  wall). `g3_mat_look_at` with up parallel to the ±X view
  direction produced a zero up row (singular view matrix).
  `g3_sin` reduced large arguments by repeated subtraction of
  2π (accumulated rotation angles effectively hang; NaN/inf
  unhandled). Perspective parameters that were NaN slipped
  past every clamp. Hand-built meshes with out-of-range
  indices panicked the renderer/picker/normal query instead of
  being rejected.
- Resource: `resource_merge` deleted the base entry **before**
  validating the overlay entry, so an invalid overlay silently
  destroyed data. `resource_diff_changed` trusted the stored
  fingerprint, missing hand-mutated data with a stale sha256.
  A bundle whose line endings were converted to CRLF was
  rejected even though the line splitter tolerated CR.
  Serialising an invalid hand-built bundle (duplicate names,
  stale fingerprint, …) produced text `resource_parse` then
  rejected, with no signal at write time. Counts accepted
  leading zeros (one bundle, many spellings); there was no
  whole-bundle size cap (4096 × 16 MiB); entry names could
  contain NUL.
- Plugin: duplicate `name=`/`version=` manifest fields were
  silently overwritten (last won). The `@entry` check was a
  substring search, so `fn entry(` inside a **comment**
  counted as a declaration. Versions accepted leading zeros
  (`01.02.003`, invalid semver) and unbounded components that
  **overflowed** `plugin_version_parts` (panic). Range
  satisfaction only knew `^`, `~`, `>=`, `=`.

## std/graphics3d.yev — math, meshes, CPU renderer

Pre-existing: Vec3/Mat4 algebra, perspective camera, cube/
pyramid/sphere/cylinder, bounds, Möller–Trumbore picking,
painter's-algorithm renderer with backface culling.

| Area | Criterion |
|---|---|
| Trig | O(1) range reduction (sin(1e6) matches libm), NaN/absurd → 0; `atan`/`atan2`/`asin`/`acos` |
| Vectors | Angle, project/reject, clamp-length, move-towards, slerp, Rodrigues rotation, Snell refraction with total-internal-reflection signal |
| Quaternions | Axis-angle, multiply/inverse/conjugate, rotate, shortest-arc slerp, to/from Mat4, Euler (Z then Y then X, matching compose) |
| Matrices | Transpose, determinant, general inverse (Gauss-Jordan, partial pivoting, singular refused), ortho, asymmetric frustum, TRS compose, decompose (mirror reported), normal matrix (inverse-transpose) |
| Meshes | Validity predicate guarding every query/render; signed volume, surface area, volume centroid, smooth vertex normals, merge, flip winding; plane/cone/torus primitives, all outward-wound (positive signed volume, analytic-volume checked) |
| Culling | Gribb–Hartmann frustum planes; point/sphere/AABB (p-vertex) tests; AABB expand/union/transform/closest-point |
| Ray queries | Ray-sphere, ray-AABB (slab), ray-plane, barycentric coordinates (in addition to triangle picking) |
| Renderer | `g3_render_depth`: per-pixel z-buffer with perspective-correct depth (intersecting triangles resolve correctly — painter order cannot), Sutherland–Hodgman near/far clipping in view space (geometry crossing the near plane draws its visible part instead of being dropped whole), optional backface culling |

## std/resource.yev — .yres asset bundles

Pre-existing: YEVRES1 format with per-entry SHA-256 and
whole-bundle checksum, strict parser, add/get/remove/verify,
diff/merge, per-kind totals.

| Area | Criterion |
|---|---|
| Validation | `resource_validate` detailed first-error (naming the entry); `resource_serialize` returns `""` for an invalid bundle, `resource_serialize_checked` the Option form; canonical counts (no leading zeros); NUL names rejected; 256 MiB whole-bundle cap on add/merge/parse/validate |
| Atomicity | Merge/upsert validate before touching the existing entry and restore on failure — a rejected replacement never loses data |
| Lookup | Sorted names, prefix listing, glob matching (`*`/`?`, iterative star-backtracking, fnmatch-checked), size-of, largest entry |
| Manifest | Deterministic sorted manifest (base64 names) and order-independent bundle fingerprint = SHA-256 of the manifest |
| Variants | Locale variants `name@ar-EG` → `name@ar` → `name`, with `AR_eg`-style normalisation |
| Extraction | `resource_extract_all` validates **all** names as safe relative paths (no `..`/`.`/empty components, no backslash/NUL/absolute) before writing anything — an unsafe bundle writes nothing |
| Interop | CRLF-converted bundles verify (entry fingerprints still pin every payload); whole format reconstructed byte-for-byte by a Python hashlib/base64 oracle |

## std/plugin.yev — manifests, permissions, semver

Pre-existing: manifest parsing/validation, capability
registry, permission allow-list, per-plugin call quota,
handler binding, basic version compare/ranges, dependency
requirement check.

| Area | Criterion |
|---|---|
| Semver | Strict semver.org 2.0.0: no leading zeros, prerelease/build grammar, §11 precedence (the published alpha→rc→release chain), build metadata ignored. Deliberate deviation: components capped at 9 digits so parsing cannot overflow |
| Ranges | Full npm grammar: comparators, wildcards/partials (`1.2.x`, `>1.2`, `<=1.2`), tilde, caret (incl. 0.x rules), hyphen ranges with partial endpoints, space-AND sets, `\|\|` unions, npm prerelease gating; `plugin_range_valid` |
| Manifest | Duplicate fields refused; `@entry` must be a valid identifier declared on a code line (comments stripped); `@depends capability@range` with duplicate-capability refusal |
| Dependencies | Unmet-dependency listing, dependents (who breaks if this unloads), topological load order (earliest-loaded tie-break), cycle detection naming the members |
| Lifecycle | `plugin_upgrade`: strictly-newer version only, permission/capability conflicts refused with registry unchanged, calls/quota/enabled preserved, handlers for dropped capabilities removed, kept capabilities keep theirs |
| Permissions | Grant only what was requested **and** host-allowed; revoke; implication (`storage-write` ⇒ `storage-read`) |
| Accounting | Per-capability call counts, calls-remaining, quota reset; deterministic sorted registry snapshot |

## Classification after implementation

Verified by `scripts/check_engines7.py`: 148 checks in
`tests/wave7_engines/engines7_test.yev` (graphics3d 58,
resource 52, plugin 38), 51 REF values matched against
independent references (Python `math`, numpy, `hashlib`/
`base64`, `fnmatch`, semver.org regex, npm range table), the
outside-developer example, extract-all side effects on disk,
and all-std coexistence (79 modules). Related existing checks
re-run green: `check_engines.py` (1295 checks),
`check_deepen.py`, `check_complete.py` (engines2 resource/
plugin suites), `check_engines6.py`, `cargo test` 59/59.

- **std/graphics3d.yev: complete by the criteria above;
  partial against the full spec Graphics 3D engine.** Named
  gaps: CPU renderer only (no GPU, no window, no textures/
  materials/lighting beyond flat ambient+diffuse, no
  anti-aliasing, no shadow mapping), depth buffer is
  micro-unit Int (not Float), no scene graph/animation/
  skinning, sphere poles have duplicated vertices (degenerate
  fan triangles), no mesh file loaders (OBJ/glTF).
- **std/resource.yev: complete by the criteria above; partial
  against the full spec Resource engine.** Named gaps: no
  compression (payloads are base64, ~33% overhead; `std/zip`
  is the compressed container), no density/screen-size
  variants (locale only), no streaming/lazy loading (whole
  bundle in memory), extract-all cannot create directories
  (no mkdir builtin — target subdirectories must exist), the
  256 MiB total cap is enforced in code but not exercised by
  a test (would need a >256 MiB fixture), no signing (SHA-256
  fingerprints are integrity, not authenticity).
- **std/plugin.yev: complete by the criteria above; partial
  against the full spec Plugin engine.** Named gaps: plugin
  source is still **not executed** (no runtime compiler or
  sandbox — the host binds handler functions; code isolation
  is not claimed, §24 least-privilege is enforced only at
  manifest/permission/quota level), `@depends` ranges are
  single tokens (no spaces, so no `>=a <b` sets in a
  manifest), no lifecycle hooks (init/shutdown), no
  hot-reload file watching, dependency versions are checked
  against loaded plugins only (no registry fetching).

These three units are complete **by the scoped criteria in
this document** and verified against external references. They
do not make the spec's Graphics 3D/Resource/Plugin engines
complete in the documents' full sense, and all other
engines/libraries are unchanged this wave, still partial.
Total std units: 79 (unchanged; no new units added).
