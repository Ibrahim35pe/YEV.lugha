# `std/graphics3d.yev`

YEV graphics 3D engine (written in YEV): vectors, 4x4 matrices,
perspective camera, triangle meshes, and a software renderer
(backface culling, painter's-algorithm depth sort, flat
shading) drawing onto the std/gfx.yev canvas.

This is a CPU renderer: no GPU, no window. It exists so 3D
scenes can be built, transformed and rendered to pixels/PPM in
pure YEV today; a future GPU backend would consume the same
mesh/camera types. Conventions: right-handed coordinates, Y up,
camera looks down -Z in view space, matrices are row-major
and transform column vectors (v' = M * v).
Angles are degrees at the API surface.

Mesh winding: triangles are counter-clockwise when viewed from
the front (outside) face; the renderer culls back faces by
screen-space signed area, so inward-wound triangles disappear
(pass wireframe=true to see every edge regardless).

## Status

**(2) complete except deferred device/platform proof** — component `graphics3d`; audit basis: closure31-audit: promoted (3)->(2). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/graphics3d.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/graphics3d.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/graphics3d.yev (see docs/std/graphics3d.md).
// Build and run: yevc run examples/std/graphics3d.yev
// Expected stdout:
// sum=5,7,9
// rad=true
import "../../std/graphics3d.yev";

fn main() -> Int {
    let a = g3_vec(1.0, 2.0, 3.0);
    let b = g3_vec(4.0, 5.0, 6.0);
    let sum = g3_vec_add(&a, &b);
    println("sum=" + to_string(sum.x) + "," + to_string(sum.y) + "," + to_string(sum.z));
    println("rad=" + to_string(g3_deg_to_rad(180.0) > 3.14));
    return 0;
}
```

Output:

```output
sum=5,7,9
rad=true
```

## Types

- `struct Vec3`
- `struct Mat4`
- `struct G3Mesh`
- `struct G3Camera`
- `struct G3Projected`
- `struct G3Bounds`
- `struct G3Hit`
- `struct G3Quat`
- `struct G3MatInverse`
- `struct G3Decomposed`
- `struct G3Plane`
- `struct G3Frustum`
- `struct G3Barycentric`
- `struct G3ScreenVert`
- `struct G3Material`
- `struct G3Scene`
- `struct G3ObjResult`
- `struct G3TexturedMesh`
- `struct G3ClipVert`
- `struct G3Node`
- `struct G3Graph`
- `struct G3Keyframe`
- `struct G3Animation`
- `struct G3ShadowMap`
- `struct G3Light`
- `struct G3Unproject`
- `struct G3Ray`
- `struct G3ObjFull`

## Constants

`G3_PI`

## Functions

187 top-level functions. Methods on the types above are documented by their declarations in `std/graphics3d.yev` and by `yevc doc std/graphics3d.yev`.

```text
fn g3_slice_boundary(data: &String, at: Int) -> Bool
fn g3_byte_slice(data: &String, start: Int, end: Int) -> String
fn g3_join_pieces(parts: List<String>) -> String
fn g3_sin(x: Float) -> Float
fn g3_cos(x: Float) -> Float
fn g3_tan(x: Float) -> Float
fn g3_sqrt(x: Float) -> Float
fn g3_deg_to_rad(deg: Float) -> Float
fn g3_rad_to_deg(rad: Float) -> Float
fn g3_abs_float(x: Float) -> Float
fn g3_vec(x: Float, y: Float, z: Float) -> Vec3
fn g3_vec_zero() -> Vec3
fn g3_vec_add(a: &Vec3, b: &Vec3) -> Vec3
fn g3_vec_sub(a: &Vec3, b: &Vec3) -> Vec3
fn g3_vec_scale(a: &Vec3, s: Float) -> Vec3
fn g3_vec_negate(a: &Vec3) -> Vec3
fn g3_vec_dot(a: &Vec3, b: &Vec3) -> Float
fn g3_vec_cross(a: &Vec3, b: &Vec3) -> Vec3
fn g3_vec_length_squared(a: &Vec3) -> Float
fn g3_vec_length(a: &Vec3) -> Float
fn g3_vec_normalize(a: &Vec3) -> Vec3
fn g3_vec_distance(a: &Vec3, b: &Vec3) -> Float
fn g3_vec_lerp(a: &Vec3, b: &Vec3, t: Float) -> Vec3
fn g3_vec_reflect(d: &Vec3, n: &Vec3) -> Vec3
fn g3_mat_new(m00: Float, m01: Float, m02: Float, m03: Float, m10: Float, m11: Float, m12: Float, m13: Float, m20: Float, m21: Float, m22: Float, m23: Float, m30: Float, m31: Float, m32: Float, m33: Float) -> Mat4
fn g3_mat_identity() -> Mat4
fn g3_mat_get(mat: &Mat4, row: Int, col: Int) -> Float
fn g3_mat_multiply(a: &Mat4, b: &Mat4) -> Mat4
fn g3_mat_translation(x: Float, y: Float, z: Float) -> Mat4
fn g3_mat_scaling(x: Float, y: Float, z: Float) -> Mat4
fn g3_mat_rotation_x(deg: Float) -> Mat4
fn g3_mat_rotation_y(deg: Float) -> Mat4
fn g3_mat_rotation_z(deg: Float) -> Mat4
fn g3_mat_perspective(fov_y_deg: Float, aspect: Float, near: Float, far: Float) -> Mat4
fn g3_mat_look_at(eye: &Vec3, target: &Vec3, up: &Vec3) -> Mat4
fn g3_mat_transform_point(mat: &Mat4, p: &Vec3) -> Vec3
fn g3_mat_transform_direction(mat: &Mat4, d: &Vec3) -> Vec3
fn g3_mesh_new() -> G3Mesh
fn g3_mesh_add_vertex(mesh: &mut G3Mesh, v: Vec3) -> Int
fn g3_mesh_add_triangle(mesh: &mut G3Mesh, a: Int, b: Int, c: Int, color: Int) -> Bool
fn g3_mesh_add_face(mesh: &mut G3Mesh, a: Vec3, b: Vec3, c: Vec3, color: Int) -> Bool
fn g3_mesh_vertex_count(mesh: &G3Mesh) -> Int
fn g3_mesh_triangle_count(mesh: &G3Mesh) -> Int
fn g3_cube(size: Float) -> G3Mesh
fn g3_pyramid(size: Float, height: Float) -> G3Mesh
fn g3_mesh_transform(mesh: &G3Mesh, mat: &Mat4) -> G3Mesh
fn g3_mesh_face_normal(mesh: &G3Mesh, t: Int) -> Vec3
fn g3_camera_new(eye: Vec3, target: Vec3) -> G3Camera
fn g3_view_projection(camera: &G3Camera, aspect: Float) -> Mat4
fn g3_project(camera: &G3Camera, canvas_w: Int, canvas_h: Int, point: &Vec3) -> G3Projected
fn g3_round_to_int(v: Float) -> Int
fn g3_shade_color(color: Int, normal: &Vec3, light_dir: &Vec3) -> Int
fn g3_render(canvas: &mut GfxCanvas, mesh: &G3Mesh, camera: &G3Camera, light_dir: &Vec3, wireframe: Bool) -> Int
fn g3_clamp_segments(n: Int, lo: Int, hi: Int) -> Int
fn g3_sphere(radius: Float, segments_in: Int, rings_in: Int, color: Int) -> G3Mesh
fn g3_cylinder(radius: Float, height: Float, segments_in: Int, capped: Bool, color: Int) -> G3Mesh
fn g3_mesh_bounds(mesh: &G3Mesh) -> G3Bounds
fn g3_ray_pick(mesh: &G3Mesh, origin: &Vec3, direction: &Vec3) -> G3Hit
fn g3_atan(x: Float) -> Float
fn g3_atan2(y: Float, x: Float) -> Float
fn g3_clamp_unit(x: Float) -> Float
fn g3_acos(x: Float) -> Float
fn g3_asin(x: Float) -> Float
fn g3_vec_angle_deg(a: &Vec3, b: &Vec3) -> Float
fn g3_vec_project(a: &Vec3, b: &Vec3) -> Vec3
fn g3_vec_reject(a: &Vec3, b: &Vec3) -> Vec3
fn g3_vec_clamp_length(a: &Vec3, max_len: Float) -> Vec3
fn g3_vec_move_towards(a: &Vec3, b: &Vec3, max_delta: Float) -> Vec3
fn g3_vec_slerp(a: &Vec3, b: &Vec3, t: Float) -> Vec3
fn g3_vec_rotate_axis(v: &Vec3, axis: &Vec3, deg: Float) -> Vec3
fn g3_vec_refract(d: &Vec3, n: &Vec3, eta: Float) -> Vec3
fn g3_quat_identity() -> G3Quat
fn g3_quat_axis_angle(axis: &Vec3, deg: Float) -> G3Quat
fn g3_quat_length(q: &G3Quat) -> Float
fn g3_quat_normalize(q: &G3Quat) -> G3Quat
fn g3_quat_conjugate(q: &G3Quat) -> G3Quat
fn g3_quat_inverse(q: &G3Quat) -> G3Quat
fn g3_quat_multiply(a: &G3Quat, b: &G3Quat) -> G3Quat
fn g3_quat_rotate(q: &G3Quat, v: &Vec3) -> Vec3
fn g3_quat_dot(a: &G3Quat, b: &G3Quat) -> Float
fn g3_quat_slerp(a: &G3Quat, b: &G3Quat, t: Float) -> G3Quat
fn g3_quat_to_mat4(q: &G3Quat) -> Mat4
fn g3_quat_from_mat4(m: &Mat4) -> G3Quat
fn g3_quat_from_euler_deg(x_deg: Float, y_deg: Float, z_deg: Float) -> G3Quat
fn g3_mat_transpose(m: &Mat4) -> Mat4
fn g3_det3(a: Float, b: Float, c: Float, d: Float, e: Float, f: Float, g: Float, h: Float, i: Float) -> Float
fn g3_mat_determinant(m: &Mat4) -> Float
fn g3_mat_inverse(m: &Mat4) -> G3MatInverse
fn g3_mat_set(m: &Mat4, row: Int, col: Int, value: Float) -> Mat4
fn g3_mat_swap_rows(m: &Mat4, r1: Int, r2: Int) -> Mat4
fn g3_mat_ortho(left: Float, right: Float, bottom: Float, top: Float, near: Float, far: Float) -> Mat4
fn g3_mat_frustum(left: Float, right: Float, bottom: Float, top: Float, near: Float, far: Float) -> Mat4
fn g3_mat_compose(translation: &Vec3, euler_deg: &Vec3, scale: &Vec3) -> Mat4
fn g3_mat_decompose(m: &Mat4) -> G3Decomposed
fn g3_mat_normal_matrix(m: &Mat4) -> Mat4
fn g3_mesh_valid(mesh: &G3Mesh) -> Bool
fn g3_mesh_signed_volume(mesh: &G3Mesh) -> Float
fn g3_triangle_area(a: &Vec3, b: &Vec3, c: &Vec3) -> Float
fn g3_mesh_surface_area(mesh: &G3Mesh) -> Float
fn g3_mesh_centroid(mesh: &G3Mesh) -> Vec3
fn g3_mesh_vertex_normals(mesh: &G3Mesh) -> List<Vec3>
fn g3_mesh_merge(a: &G3Mesh, b: &G3Mesh) -> G3Mesh
fn g3_mesh_flip_winding(mesh: &G3Mesh) -> G3Mesh
fn g3_plane(size: Float, color: Int) -> G3Mesh
fn g3_cone(radius: Float, height: Float, segments_in: Int, color: Int) -> G3Mesh
fn g3_torus(ring_radius: Float, tube_radius: Float, segments_in: Int, rings_in: Int, color: Int) -> G3Mesh
fn g3_bounds_from_point(p: &Vec3) -> G3Bounds
fn g3_bounds_expand_point(b: &G3Bounds, p: &Vec3) -> G3Bounds
fn g3_bounds_union(a: &G3Bounds, b: &G3Bounds) -> G3Bounds
fn g3_bounds_center(b: &G3Bounds) -> Vec3
fn g3_bounds_size(b: &G3Bounds) -> Vec3
fn g3_bounds_contains_point(b: &G3Bounds, p: &Vec3) -> Bool
fn g3_bounds_intersects(a: &G3Bounds, b: &G3Bounds) -> Bool
fn g3_bounds_transform(b: &G3Bounds, m: &Mat4) -> G3Bounds
fn g3_bounds_closest_point(b: &G3Bounds, p: &Vec3) -> Vec3
fn g3_bounds_intersects_sphere(b: &G3Bounds, centre: &Vec3, radius: Float) -> Bool
fn g3_plane_from_coeffs(a: Float, b: Float, c: Float, d: Float) -> G3Plane
fn g3_frustum_from_vp(vp: &Mat4) -> G3Frustum
fn g3_frustum_contains_point(f: &G3Frustum, p: &Vec3) -> Bool
fn g3_frustum_intersects_sphere(f: &G3Frustum, centre: &Vec3, radius: Float) -> Bool
fn g3_frustum_intersects_bounds(f: &G3Frustum, b: &G3Bounds) -> Bool
fn g3_ray_sphere(origin: &Vec3, direction: &Vec3, centre: &Vec3, radius: Float) -> Float
fn g3_ray_bounds(origin: &Vec3, direction: &Vec3, b: &G3Bounds) -> Float
fn g3_ray_plane(origin: &Vec3, direction: &Vec3, plane: &G3Plane) -> Float
fn g3_barycentric(p: &Vec3, a: &Vec3, b: &Vec3, c: &Vec3) -> G3Barycentric
fn g3_floor_int(v: Float) -> Int
fn g3_clip_plane_value(p: &Vec3, plane_id: Int, near: Float, far: Float) -> Float
fn g3_clip_polygon(poly: &List<Vec3>, plane_id: Int, near: Float, far: Float) -> List<Vec3>
fn g3_render_depth(canvas: &mut GfxCanvas, mesh: &G3Mesh, camera: &G3Camera, light_dir: &Vec3, cull_backfaces: Bool) -> Int
fn g3_rasterize_triangle(canvas: &mut GfxCanvas, depth_buf: &mut List<Int>, w: Int, h: Int, a: &G3ScreenVert, b: &G3ScreenVert, c: &G3ScreenVert, color: Int, cull_backfaces: Bool) -> Int
fn g3_material_new(color: Int) -> G3Material
fn g3_mesh_with_material(mesh: &G3Mesh, material: &G3Material) -> G3Mesh
fn g3_scene_new(camera: G3Camera, light_dir: Vec3, background: Int) -> G3Scene
fn g3_scene_add(scene: &mut G3Scene, mesh: G3Mesh, material: G3Material) -> Int
fn g3_scene_mesh_count(scene: &G3Scene) -> Int
fn g3_scene_triangle_count(scene: &G3Scene) -> Int
fn g3_scene_render(canvas: &mut GfxCanvas, scene: &G3Scene, wireframe: Bool) -> Int
fn g3_parse_float(text: &String) -> Float
fn g3_parse_int(text: &String) -> Int
fn g3_words(line: &String) -> List<String>
fn g3_obj_parse(text: &String, color: Int) -> G3ObjResult
fn g3_float_text(value: Float) -> String
fn g3_obj_export(mesh: &G3Mesh) -> String
fn g3_texture_sample(texture: &GfxCanvas, u: Float, v: Float, bilinear: Bool, wrap: Bool) -> Int
fn g3_clip_textured_polygon(poly: &List<G3ClipVert>, plane_id: Int, near: Float, far: Float) -> List<G3ClipVert>
fn g3_render_textured(canvas: &mut GfxCanvas, textured: &G3TexturedMesh, camera: &G3Camera, bilinear: Bool, wrap: Bool) -> Int
fn g3_graph_new() -> G3Graph
fn g3_graph_add_node(graph: &mut G3Graph, name: &String, parent: Int, translation: Vec3, euler_deg: Vec3, scale: Vec3) -> Int
fn g3_graph_attach(graph: &mut G3Graph, node: Int, mesh: G3Mesh, material: G3Material) -> Bool
fn g3_graph_world_matrix(graph: &G3Graph, node: Int) -> Mat4
fn g3_graph_render(canvas: &mut GfxCanvas, graph: &G3Graph, camera: &G3Camera, light_dir: &Vec3, background: Int) -> Int
fn g3_animation_sample(anim: &G3Animation, time: Float, repeat: Bool) -> G3Keyframe
fn g3_skin_mesh(mesh: &G3Mesh, bone_indices: &List<Int>, bone_weights: &List<Float>, influences: Int, bones: &List<Mat4>) -> G3Mesh
fn g3_shade_blinn_phong(material: &G3Material, normal: &Vec3, light_dir: &Vec3, view_dir: &Vec3) -> Int
fn g3_shadow_map_build(mesh: &G3Mesh, light_dir: &Vec3, center: &Vec3, radius: Float, size: Int) -> G3ShadowMap
fn g3_shadow_factor(map: &G3ShadowMap, point: &Vec3, bias: Float) -> Float
fn g3_scene_render_aa(canvas: &mut GfxCanvas, scene: &G3Scene, wireframe: Bool) -> Int
fn g3_depth_buffer_new(w: Int, h: Int) -> List<Int>
fn g3_rasterize_triangle_alpha(canvas: &mut GfxCanvas, depth_buf: &mut List<Int>, w: Int, h: Int, a: &G3ScreenVert, b: &G3ScreenVert, c: &G3ScreenVert, color: Int, cull_backfaces: Bool, opacity: Int, write_depth: Bool) -> Int
fn g3_render_depth_core(canvas: &mut GfxCanvas, depth_buf: &mut List<Int>, mesh: &G3Mesh, material: &G3Material, use_material: Bool, camera: &G3Camera, light_dir: &Vec3, cull_backfaces: Bool, opacity: Int) -> Int
fn g3_render_depth_into(canvas: &mut GfxCanvas, depth_buf: &mut List<Int>, mesh: &G3Mesh, camera: &G3Camera, light_dir: &Vec3, cull_backfaces: Bool) -> Int
fn g3_render_material_depth_into(canvas: &mut GfxCanvas, depth_buf: &mut List<Int>, mesh: &G3Mesh, material: &G3Material, camera: &G3Camera, light_dir: &Vec3, cull_backfaces: Bool) -> Int
fn g3_mesh_eye_distance_sq(mesh: &G3Mesh, eye: &Vec3) -> Float
fn g3_scene_render_depth(canvas: &mut GfxCanvas, scene: &G3Scene) -> Int
fn g3_graph_render_depth(canvas: &mut GfxCanvas, graph: &G3Graph, camera: &G3Camera, light_dir: &Vec3, background: Int) -> Int
fn g3_scene_render_depth_aa(canvas: &mut GfxCanvas, scene: &G3Scene) -> Int
fn g3_light_directional(to_light: Vec3, color: Int, intensity_mille: Int) -> G3Light
fn g3_light_point(position: Vec3, color: Int, intensity_mille: Int, range: Float) -> G3Light
fn g3_light_spot(position: Vec3, direction: Vec3, color: Int, intensity_mille: Int, range: Float, inner_deg: Float, outer_deg: Float) -> G3Light
fn g3_clamp01(v: Float) -> Float
fn g3_shade_lights(material: &G3Material, normal: &Vec3, point: &Vec3, view_dir: &Vec3, lights: &List<G3Light>, ambient_mille: Int, shadow_factor: Float) -> Int
fn g3_render_lights_core(canvas: &mut GfxCanvas, depth_buf: &mut List<Int>, mesh: &G3Mesh, material: &G3Material, camera: &G3Camera, lights: &List<G3Light>, ambient_mille: Int, ortho_half_height: Float, shadow: &G3ShadowMap, use_shadow: Bool, shadow_bias: Float) -> Int
fn g3_no_shadow() -> G3ShadowMap
fn g3_render_lights_into(canvas: &mut GfxCanvas, depth_buf: &mut List<Int>, mesh: &G3Mesh, material: &G3Material, camera: &G3Camera, lights: &List<G3Light>, ambient_mille: Int) -> Int
fn g3_scene_render_lights_impl(canvas: &mut GfxCanvas, scene: &G3Scene, lights: &List<G3Light>, ambient_mille: Int, ortho_half_height: Float, shadow: &G3ShadowMap, use_shadow: Bool, shadow_bias: Float) -> Int
fn g3_scene_render_lights(canvas: &mut GfxCanvas, scene: &G3Scene, lights: &List<G3Light>, ambient_mille: Int) -> Int
fn g3_scene_render_ortho(canvas: &mut GfxCanvas, scene: &G3Scene, half_height: Float) -> Int
fn g3_scene_render_shadowed(canvas: &mut GfxCanvas, scene: &G3Scene, lights: &List<G3Light>, ambient_mille: Int, shadow_size: Int, shadow_bias: Float) -> Int
fn g3_unproject(camera: &G3Camera, canvas_w: Int, canvas_h: Int, px: Int, py: Int, ndc_z: Float) -> G3Unproject
fn g3_screen_ray(camera: &G3Camera, canvas_w: Int, canvas_h: Int, px: Int, py: Int) -> G3Ray
fn g3_scene_remove(scene: &mut G3Scene, index: Int) -> Bool
fn g3_scene_clear(scene: &mut G3Scene) -> Unit
fn g3_graph_find_node(graph: &G3Graph, name: &String) -> Int
fn g3_obj_full_error(message: String) -> G3ObjFull
fn g3_obj_resolve(index: Int, count: Int) -> Int
fn g3_obj_parse_full(text: &String, color: Int) -> G3ObjFull
fn g3_obj_export_uv(mesh: &G3Mesh, uvs: &List<Float>) -> String
```
