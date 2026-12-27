#!/usr/bin/env python3
"""Closure batch 31 track A checks: Graphics 3D audit.

Verifies docs/closure31-a.md claims: the enumeration table,
the counter definitions it cites, the pre-existing surfaces
it credits, and the additions made in this batch (coloured
directional/point/spot lights, shadowed scene render,
orthographic scene render, unproject/screen-ray, scene and
graph management, OBJ face vt/vn resolution with vertex
splitting) against analytic expectations computed here.
Sequential; scratch under target/check-tmp.
"""
import math
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure31-a"
CHECKS = 0
FAILURES = []


def check(label, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def run_program(name, src):
    d = TMP / name
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    main = d / "main.yev"
    main.write_text(src)
    env = dict(os.environ)
    env["TMPDIR"] = str(ROOT / "target" / "check-tmp")
    return subprocess.run([str(YEVC), "run", str(main)],
                          capture_output=True, text=True,
                          timeout=600, env=env)


def expect_lines(name, src, want):
    r = run_program(name, src)
    got = r.stdout.strip().splitlines()
    check(name, r.returncode == 0 and got == want,
          f"rc={r.returncode} got={got} want={want} "
          f"err={r.stderr[:800]!r}")


IMP = f'import "{ROOT}/std/graphics3d.yev";\n'

# ---- static / document claims ----
doc = (ROOT / "docs" / "closure31-a.md").read_text()
rows = [ln for ln in doc.splitlines()
        if ln.startswith("| G") and ln[3:5].strip().isdigit()]
check("enumeration rows >= 40", len(rows) >= 40, str(len(rows)))
for needle in ["complete except deferred device proof",
               "118 std units", "5 libraries",
               "30 complete except deferred device proof",
               "0/31", "GPU/window presentation",
               "no standalone game engine"]:
    check(f"doc states {needle!r}", needle in doc)
audit30 = (ROOT / "docs" / "closure30-audit.md").read_text()
check("closure30 counter cited accurately",
      "118 std" in audit30 and "Graphics 3D" in audit30)
g3 = (ROOT / "std" / "graphics3d.yev").read_text()
for sym in ["g3_scene_render_depth", "g3_graph_render_depth",
            "g3_render_textured", "g3_shadow_map_build",
            "g3_skin_mesh", "g3_animation_sample",
            "g3_obj_parse", "g3_frustum_from_vp",
            "g3_ray_pick", "g3_mesh_vertex_normals",
            "g3_light_directional", "g3_light_point",
            "g3_light_spot", "g3_shade_lights",
            "g3_scene_render_lights",
            "g3_scene_render_shadowed",
            "g3_scene_render_ortho", "g3_unproject",
            "g3_screen_ray", "g3_scene_remove",
            "g3_scene_clear", "g3_graph_find_node",
            "g3_obj_parse_full", "g3_obj_export_uv"]:
    check(f"symbol {sym}", f"fn {sym}(" in g3)
units = list((ROOT / "std").glob("*.yev"))
check("118 std units, none added", len(units) == 118,
      str(len(units)))
gfx = (ROOT / "std" / "gfx.yev").read_text()
for sym in ["createShader", "loadTexture", "setTransform",
            "beginFrame", "endFrame", "drawLine", "drawRect",
            "drawCircle", "drawPath", "drawImage", "drawText"]:
    check(f"20.13 function {sym}", f"fn {sym}(" in gfx)

# ---- analytic light expectations (independent formula) ----
def shade(base, ambient, lights):
    """lights: (color, scale, diff, spec) precomputed."""
    out = []
    for shift in (16, 8, 0):
        b = (base >> shift & 255) / 255.0
        v = b * ambient
        for color, scale, diff, spec in lights:
            lc = (color >> shift & 255) / 255.0
            v += lc * scale * (b * diff + 0.04 * spec)
        out.append(int(min(1.0, max(0.0, v)) * 255 + 0.5))
    return (out[0] << 16) | (out[1] << 8) | out[2]

WHITE = 0xFFFFFF
exp_dir = shade(WHITE, 0.0, [(WHITE, 1.0, 1.0, 1.0)])
exp_ambient = shade(WHITE, 0.15, [(WHITE, 1.0, 0.0, 0.0)])
exp_point = shade(WHITE, 0.0, [(0xFF0000, 0.25, 1.0, 1.0)])
exp_point_inv = shade(WHITE, 0.0, [(WHITE, 0.5, 1.0, 1.0)])
exp_shadow_half = shade(WHITE, 0.15, [(WHITE, 0.5, 1.0, 1.0)])
# spot cone midpoint: cosang midway between cos(10), cos(20)
# gives smoothstep(0.5)=0.5; att range 4 at d=2 is 0.25.
exp_spot_mid = shade(WHITE, 0.0, [(WHITE, 0.125, 1.0, 1.0)])

expect_lines("lights", IMP + """
fn main() -> Int {
    var mat = g3_material_new(16777215);
    mat.roughness_mille = 1000;
    let n = g3_vec(0.0, 0.0, 1.0);
    let origin = g3_vec_zero();
    let view = g3_vec(0.0, 0.0, 1.0);
    var lights: List<G3Light> = [];
    lights.push(g3_light_directional(
        g3_vec(0.0, 0.0, 1.0), 16777215, 1000));
    println(g3_shade_lights(&mat, &n, &origin, &view,
                            &lights, 0, 1.0));
    var perp: List<G3Light> = [];
    perp.push(g3_light_directional(
        g3_vec(1.0, 0.0, 0.0), 16777215, 1000));
    println(g3_shade_lights(&mat, &n, &origin, &view,
                            &perp, 150, 1.0));
    var point: List<G3Light> = [];
    point.push(g3_light_point(
        g3_vec(0.0, 0.0, 2.0), 16711680, 1000, 4.0));
    println(g3_shade_lights(&mat, &n, &origin, &view,
                            &point, 0, 1.0));
    var inv: List<G3Light> = [];
    inv.push(g3_light_point(
        g3_vec(0.0, 0.0, 1.0), 16777215, 1000, 0.0));
    println(g3_shade_lights(&mat, &n, &origin, &view,
                            &inv, 0, 1.0));
    // Beyond range: no contribution, ambient only.
    var far: List<G3Light> = [];
    far.push(g3_light_point(
        g3_vec(0.0, 0.0, 9.0), 16777215, 1000, 4.0));
    println(g3_shade_lights(&mat, &n, &origin, &view,
                            &far, 150, 1.0));
    // Spot aimed away: cone 0.
    var away: List<G3Light> = [];
    away.push(g3_light_spot(
        g3_vec(0.0, 0.0, 2.0), g3_vec(0.0, 0.0, 1.0),
        16777215, 1000, 4.0, 10.0, 20.0));
    println(g3_shade_lights(&mat, &n, &origin, &view,
                            &away, 150, 1.0));
    // Shadow factor halves the directional term.
    println(g3_shade_lights(&mat, &n, &origin, &view,
                            &lights, 150, 0.5));
    println(g3_shade_lights(&mat, &n, &origin, &view,
                            &lights, 150, 0.0));
    // Two lights add: dir white + red point.
    var both: List<G3Light> = [];
    both.push(g3_light_directional(
        g3_vec(0.0, 0.0, 1.0), 0, 1000));
    both.push(g3_light_point(
        g3_vec(0.0, 0.0, 2.0), 16711680, 1000, 4.0));
    println(g3_shade_lights(&mat, &n, &origin, &view,
                            &both, 0, 1.0));
    return 0;
}
""", [str(exp_dir), str(exp_ambient), str(exp_point),
      str(exp_point_inv), str(exp_ambient),
      str(exp_ambient), str(exp_shadow_half),
      str(exp_ambient), str(exp_point)])

# Spot cone midpoint, constructed geometrically in YEV:
# light at origin travelling -Z, point at distance 2 at
# angle acos(mid cos) from -Z, normal facing the light.
mid_cos = (math.cos(math.radians(10))
           + math.cos(math.radians(20))) / 2
mid_sin = math.sqrt(1 - mid_cos * mid_cos)
expect_lines("spot-cone", IMP + f"""
fn main() -> Int {{
    var mat = g3_material_new(16777215);
    mat.roughness_mille = 1000;
    let point = g3_vec({2 * mid_sin:.12f}, 0.0,
                       {0 - 2 * mid_cos:.12f});
    let n = g3_vec_normalize(
        &g3_vec_scale(&point, 0.0 - 1.0));
    var lights: List<G3Light> = [];
    lights.push(g3_light_spot(
        g3_vec_zero(), g3_vec(0.0, 0.0, 0.0 - 1.0),
        16777215, 1000, 4.0, 10.0, 20.0));
    println(g3_shade_lights(&mat, &n, &point, &n,
                            &lights, 0, 1.0));
    return 0;
}}
""", [str(exp_spot_mid)])

expect_lines("scene-renders", IMP + """
fn count_not(canvas: &GfxCanvas, bg: Int) -> Int {
    var n = 0;
    var i = 0;
    while i < canvas.pixels.len() {
        if canvas.pixels[i] != bg { n = n + 1; }
        i = i + 1;
    }
    return n;
}
fn main() -> Int {
    let camera = g3_camera_new(
        g3_vec(0.0, 0.0, 6.0), g3_vec_zero());
    var scene = g3_scene_new(
        camera, g3_vec(0.0, 0.0, 1.0), 0);
    g3_scene_add(&mut scene, g3_cube(2.0),
                 g3_material_new(16777215));
    var near_light: List<G3Light> = [];
    near_light.push(g3_light_point(
        g3_vec(0.0, 0.0, 2.0), 16777215, 1000, 0.0));
    var canvas = gfx_canvas_new(64, 64, 0);
    let drawn = g3_scene_render_lights(
        &mut canvas, &scene, &near_light, 0);
    println(drawn > 0);
    println(count_not(&canvas, 0) > 100);
    let bright = canvas.pixels[32 * 64 + 32] & 255;
    var far_light: List<G3Light> = [];
    far_light.push(g3_light_point(
        g3_vec(0.0, 0.0, 60.0), 16777215, 1000, 0.0));
    var canvas2 = gfx_canvas_new(64, 64, 0);
    g3_scene_render_lights(
        &mut canvas2, &scene, &far_light, 0);
    let dim = canvas2.pixels[32 * 64 + 32] & 255;
    println(bright > dim + 50);
    // Ortho: depth does not change screen size.
    var oc = gfx_canvas_new(64, 64, 0);
    g3_scene_render_ortho(&mut oc, &scene, 2.0);
    let near_count = count_not(&oc, 0);
    var scene_far = g3_scene_new(
        camera, g3_vec(0.0, 0.0, 1.0), 0);
    let moved = g3_mesh_transform(
        &g3_cube(2.0),
        &g3_mat_translation(0.0, 0.0, 0.0 - 10.0));
    g3_scene_add(&mut scene_far, moved,
                 g3_material_new(16777215));
    var oc2 = gfx_canvas_new(64, 64, 0);
    g3_scene_render_ortho(&mut oc2, &scene_far, 2.0);
    println(near_count > 500);
    println(count_not(&oc2, 0) == near_count);
    // Perspective shrinks the same moved cube.
    var pc = gfx_canvas_new(64, 64, 0);
    g3_scene_render_depth(&mut pc, &scene_far);
    println(count_not(&pc, 0) < near_count / 2);
    // Scene management.
    println(g3_scene_mesh_count(&scene));
    println(g3_scene_remove(&mut scene, 0));
    println(g3_scene_remove(&mut scene, 0));
    g3_scene_add(&mut scene, g3_cube(1.0),
                 g3_material_new(255));
    g3_scene_clear(&mut scene);
    println(g3_scene_mesh_count(&scene));
    // Graph find.
    var graph = g3_graph_new();
    g3_graph_add_node(&mut graph, &"root", 0 - 1,
        g3_vec_zero(), g3_vec_zero(),
        g3_vec(1.0, 1.0, 1.0));
    g3_graph_add_node(&mut graph, &"arm", 0,
        g3_vec(1.0, 0.0, 0.0), g3_vec_zero(),
        g3_vec(1.0, 1.0, 1.0));
    println(g3_graph_find_node(&graph, &"arm"));
    println(g3_graph_find_node(&graph, &"leg"));
    return 0;
}
""", ["true", "true", "true", "true", "true", "true",
      "1", "true", "false", "0", "1", "-1"])

expect_lines("shadowed-scene", IMP + """
fn dark_count(canvas: &GfxCanvas) -> Int {
    var n = 0;
    var i = 0;
    while i < canvas.pixels.len() {
        let p = canvas.pixels[i];
        if p != 0 && (p & 255) < 60 { n = n + 1; }
        i = i + 1;
    }
    return n;
}
fn main() -> Int {
    // Tiled ground at y=-1, cube hovering above its centre,
    // light straight overhead: the cube shadow must darken
    // ground tiles in the shadowed render only.
    let camera = g3_camera_new(
        g3_vec(0.0, 4.0, 9.0), g3_vec(0.0, 0.0 - 1.0, 0.0));
    var scene = g3_scene_new(
        camera, g3_vec(0.0, 1.0, 0.0), 0);
    var gx = 0 - 3;
    while gx < 3 {
        var gz = 0 - 3;
        while gz < 3 {
            let tile = g3_mesh_transform(
                &g3_plane(1.0, 16777215),
                &g3_mat_translation(
                    toFloat(gx) + 0.5, 0.0 - 1.0,
                    toFloat(gz) + 0.5));
            g3_scene_add(&mut scene, tile,
                         g3_material_new(16777215));
            gz = gz + 1;
        }
        gx = gx + 1;
    }
    let cube = g3_mesh_transform(
        &g3_cube(1.6),
        &g3_mat_translation(0.0, 0.6, 0.0));
    g3_scene_add(&mut scene, cube,
                 g3_material_new(16777215));
    var lights: List<G3Light> = [];
    lights.push(g3_light_directional(
        g3_vec(0.0, 1.0, 0.0), 16777215, 1000));
    var plain = gfx_canvas_new(96, 96, 0);
    g3_scene_render_lights(&mut plain, &scene, &lights, 100);
    var shadowed = gfx_canvas_new(96, 96, 0);
    let drawn = g3_scene_render_shadowed(
        &mut shadowed, &scene, &lights, 100, 256, 0.01);
    println(drawn > 0);
    println(dark_count(&shadowed) > dark_count(&plain) + 20);
    return 0;
}
""", ["true", "true"])

expect_lines("unproject-ray", IMP + """
fn milli(v: Float) -> Int {
    return toInt(v * 1000.0 + 0.5);
}
fn main() -> Int {
    let camera = g3_camera_new(
        g3_vec(0.0, 0.0, 6.0), g3_vec_zero());
    let point = g3_vec(0.5, 0.0 - 0.25, 0.0);
    let proj = g3_project(&camera, 200, 200, &point);
    println(proj.visible);
    let back = g3_unproject(
        &camera, 200, 200, proj.x, proj.y,
        toFloat(proj.depth_milli) / 1000.0);
    println(back.ok);
    let err = g3_vec_distance(&back.point, &point);
    println(milli(err) < 150);
    let reproj = g3_project(&camera, 200, 200, &back.point);
    println(reproj.x == proj.x && reproj.y == proj.y);
    // Centre ray goes down -Z and picks the cube;
    // corner ray misses it.
    let ray = g3_screen_ray(&camera, 200, 200, 100, 100);
    println(ray.ok);
    println(milli(0.0 - ray.direction.z) > 990);
    let hit = g3_ray_pick(
        &g3_cube(2.0), &ray.origin, &ray.direction);
    println(hit.hit);
    let corner = g3_screen_ray(&camera, 200, 200, 2, 2);
    let miss = g3_ray_pick(
        &g3_cube(2.0), &corner.origin, &corner.direction);
    println(miss.hit);
    let bad = g3_unproject(&camera, 1, 200, 0, 0, 0.0);
    println(bad.ok);
    return 0;
}
""", ["true", "true", "true", "true", "true", "true",
      "true", "false", "false"])

expect_lines("obj-full", IMP + """
fn main() -> Int {
    // Shared positions, different vt per face: vertices split.
    let obj = "v -1 -1 0\\nv 1 -1 0\\nv 1 1 0\\nv -1 1 0\\n"
        + "vt 0 0\\nvt 1 0\\nvt 1 1\\nvt 0 0\\nvt 1 1\\nvt 0 1\\n"
        + "vn 0 0 1\\n"
        + "f 1/1/1 2/2/1 3/3/1\\nf 1/4/1 3/5/1 4/6/1\\n";
    let parsed = g3_obj_parse_full(&obj, 16777215);
    println(parsed.ok);
    println(parsed.has_uvs);
    println(parsed.has_normals);
    println(parsed.mesh.vertices.len());
    println(parsed.uvs.len());
    println(parsed.normals.len());
    // Second face's first corner is a split copy of v1
    // carrying vt 4 = (0,0); third corner carries (0,1).
    println(toInt(parsed.uvs[5 * 2 + 1] * 1000.0 + 0.5));
    // Negative indices and v//vn form.
    let obj2 = "v 0 0 0\\nv 1 0 0\\nv 0 1 0\\nvn 0 0 1\\n"
        + "f -3//-1 -2//-1 -1//-1\\n";
    let p2 = g3_obj_parse_full(&obj2, 255);
    println(p2.ok);
    println(p2.has_uvs);
    println(p2.has_normals);
    println(p2.mesh.vertices.len());
    // Out-of-range texcoord index is an error, not silence.
    let obj3 = "v 0 0 0\\nv 1 0 0\\nv 0 1 0\\nvt 0 0\\n"
        + "f 1/1 2/2 3/1\\n";
    let p3 = g3_obj_parse_full(&obj3, 255);
    println(p3.ok);
    // Textured render straight from the parsed OBJ.
    var texture = gfx_canvas_new(2, 2, 16711680);
    texture.pixels[1] = 255;
    texture.pixels[2] = 65280;
    texture.pixels[3] = 16777215;
    var uv_copy: List<Float> = [];
    var ui = 0;
    while ui < parsed.uvs.len() {
        uv_copy.push(parsed.uvs[ui]);
        ui = ui + 1;
    }
    let textured = G3TexturedMesh {
        mesh: g3_mesh_merge(&parsed.mesh, &g3_mesh_new()),
        uvs: uv_copy,
        texture: texture
    };
    // Export with UVs round-trips.
    let exported = g3_obj_export_uv(
        &textured.mesh, &textured.uvs);
    let again = g3_obj_parse_full(&exported, 16777215);
    println(again.ok);
    println(again.has_uvs);
    println(again.mesh.vertices.len());
    let camera = g3_camera_new(
        g3_vec(0.0, 0.0, 4.0), g3_vec_zero());
    var canvas = gfx_canvas_new(64, 64, 0);
    let drawn = g3_render_textured(
        &mut canvas, &textured, &camera, false, false);
    println(drawn);
    var colours: List<Int> = [];
    var i = 0;
    while i < canvas.pixels.len() {
        let p = canvas.pixels[i] & 16777215;
        if p != 0 {
            var seen = false;
            var j = 0;
            while j < colours.len() {
                if colours[j] == p { seen = true; }
                j = j + 1;
            }
            if !seen { colours.push(p); }
        }
        i = i + 1;
    }
    println(colours.len() >= 3);
    return 0;
}
""", ["true", "true", "true", "6", "12", "6", "1000",
      "true", "false", "true", "3", "false",
      "true", "true", "6", "2", "true"])

# M8 performance measurement (software path, this machine;
# device GPU frame rates are deferred device proof). No
# fps claim: the number is printed, only completion and a
# generous sanity bound are asserted.
r = run_program("perf-measure", IMP + """
fn main() -> Int {
    let camera = g3_camera_new(
        g3_vec(0.0, 0.0, 6.0), g3_vec_zero());
    var scene = g3_scene_new(
        camera, g3_vec(1.0, 1.0, 1.0), 0);
    g3_scene_add(&mut scene, g3_sphere(1.5, 48, 32, 16777215),
                 g3_material_new(16777215));
    var lights: List<G3Light> = [];
    lights.push(g3_light_directional(
        g3_vec(1.0, 1.0, 1.0), 16777215, 1000));
    lights.push(g3_light_point(
        g3_vec(0.0 - 3.0, 2.0, 3.0), 16711680, 800, 0.0));
    var canvas = gfx_canvas_new(128, 128, 0);
    let start = monotonic_ms();
    var frame = 0;
    var drawn = 0;
    while frame < 10 {
        drawn = g3_scene_render_lights(
            &mut canvas, &scene, &lights, 100);
        frame = frame + 1;
    }
    println(drawn);
    println(monotonic_ms() - start);
    return 0;
}
""")
lines = r.stdout.strip().splitlines()
ok = (r.returncode == 0 and len(lines) == 2
      and lines[0].isdigit() and int(lines[0]) > 0
      and lines[1].isdigit() and int(lines[1]) < 60000)
check("perf measure: 10 frames 128x128 sphere, 2 lights",
      ok, f"rc={r.returncode} out={lines} "
          f"err={r.stderr[:400]!r}")
if ok:
    print(f"       measured {lines[1]} ms for 10 frames "
          f"({int(lines[1]) / 10:.1f} ms/frame, software)")

# Existing example still runs unchanged.
r = subprocess.run(
    [str(YEVC), "run",
     str(ROOT / "examples" / "std" / "graphics3d.yev")],
    capture_output=True, text=True, timeout=600,
    env={**os.environ,
         "TMPDIR": str(ROOT / "target" / "check-tmp")})
check("examples/std/graphics3d.yev runs",
      r.returncode == 0 and len(r.stdout.strip()) > 0,
      r.stderr[:400])

print(f"{CHECKS - len(FAILURES)}/{CHECKS} passed")
if FAILURES:
    raise SystemExit(1)
