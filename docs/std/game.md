# `std/game.yev`

YEV standard library: 2D game core (written in YEV).

A GameWorld owns entities (axis-aligned boxes with position,
velocity, hit points and a kind tag), a score, a tick counter
and a deterministic PRNG. The loop helpers call your update
function once per fixed timestep; rendering is deliberately not
here (std/gfx.yev draws, game_render_ascii gives a text view
for terminals and tests) and neither is input -- the update
function reads whatever input source the game has.

Coordinates: x right, y DOWN (screen convention), units are
whatever the game says (pixels, tiles, metres). Entity x/y is
the top-left corner; w/h are its size. Gravity (units/s^2,
default 0) pulls +y. Entities bounce off the world bounds:
position is clamped inside and the velocity component flips,
scaled by the world's restitution (0 = stop at the wall,
1 = perfectly elastic; default 1). Set world.bounce = false
for worlds where leaving the bounds is allowed (the caller
then despawns or wraps entities itself).

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, the example below imports:

```text
import "../../std/game.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/game.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/game.yev (see docs/std/game.md).
// Build and run: yevc run examples/std/game.yev
// Expected stdout:
// alive=true
// roll=2
import "../../std/game.yev";

fn main() -> Int {
    var world = game_world_new(800.0, 600.0);
    game_world_seed(&mut world, 42);
    let id = game_spawn(&mut world, 1, 10.0, 20.0, 1.0, 0.0, 16.0, 16.0, 3);
    println("alive=" + to_string(game_is_alive(&world, id)));
    println("roll=" + to_string(game_rand_range(&mut world, 1, 6)));
    return 0;
}
```

Output:

```output
alive=true
roll=2
```

## Types

- `struct GameEntity`
- `struct GameWorld`
- `struct GameVec`
- `struct GameSweep`
- `struct GameTileMove`
- `struct GameRayHit`
- `struct GameCamera`
- `struct GameRect`
- `struct GameAnim`
- `struct GameTimer`
- `struct GameParseInt`
- `struct GameParseFloat`
- `struct GameLoad`
- `struct GameObb`
- `struct GameSat`
- `struct GameBody`
- `struct GameJoint`
- `struct GameInput`
- `struct GameReplay`

## Constants

`GAME_KIND_PLAYER`, `GAME_KIND_ENEMY`, `GAME_KIND_PICKUP`, `GAME_KIND_WALL`, `GAME_KIND_PROJECTILE`, `GAME_KIND_CUSTOM`, `GAME_PI`, `GAME_EASE_LINEAR`, `GAME_EASE_QUAD_IN`, `GAME_EASE_QUAD_OUT`, `GAME_EASE_QUAD_IN_OUT`, `GAME_EASE_CUBIC_IN`, `GAME_EASE_CUBIC_OUT`, `GAME_EASE_CUBIC_IN_OUT`, `GAME_EASE_QUART_OUT`, `GAME_EASE_SINE_IN_OUT`, `GAME_EASE_BACK_OUT`, `GAME_EASE_BOUNCE_OUT`, `GAME_ANIM_LOOP`, `GAME_ANIM_ONCE`, `GAME_ANIM_PINGPONG`, `GAME_BUTTON_LEFT`, `GAME_BUTTON_RIGHT`, `GAME_BUTTON_UP`, `GAME_BUTTON_DOWN`, `GAME_BUTTON_JUMP`, `GAME_BUTTON_ACTION`, `GAME_BUTTON_PAUSE`

## Functions

127 top-level functions. Methods on the types above are documented by their declarations in `std/game.yev` and by `yevc doc std/game.yev`.

```text
fn game_world_new(width: Float, height: Float) -> GameWorld
fn game_world_seed(world: &mut GameWorld, seed: Int) -> Unit
fn game_rand_next(world: &mut GameWorld) -> Int
fn game_rand_range(world: &mut GameWorld, lo: Int, hi: Int) -> Int
fn game_rand_float(world: &mut GameWorld) -> Float
fn game_spawn(world: &mut GameWorld, kind: Int, x: Float, y: Float, vx: Float, vy: Float, w: Float, h: Float, hp: Int) -> Int
fn game_index_of(world: &GameWorld, id: Int) -> Int
fn game_copy_entity(e: &GameEntity) -> GameEntity
fn game_get(world: &GameWorld, id: Int) -> Option<GameEntity>
fn game_is_alive(world: &GameWorld, id: Int) -> Bool
fn game_alive_count(world: &GameWorld) -> Int
fn game_count_kind(world: &GameWorld, kind: Int) -> Int
fn game_kill(world: &mut GameWorld, id: Int) -> Bool
fn game_compact(world: &mut GameWorld) -> Int
fn game_set_velocity(world: &mut GameWorld, id: Int, vx: Float, vy: Float) -> Bool
fn game_apply_impulse(world: &mut GameWorld, id: Int, dvx: Float, dvy: Float) -> Bool
fn game_teleport(world: &mut GameWorld, id: Int, x: Float, y: Float) -> Bool
fn game_set_score_value(world: &mut GameWorld, id: Int, value: Int) -> Bool
fn game_damage(world: &mut GameWorld, id: Int, amount: Int) -> Int
fn game_add_score(world: &mut GameWorld, points: Int) -> Int
fn game_collect(world: &mut GameWorld, id: Int) -> Int
fn game_aabb_overlap(a: &GameEntity, b: &GameEntity) -> Bool
fn game_point_in_entity(e: &GameEntity, x: Float, y: Float) -> Bool
fn game_circle_overlap(ax: Float, ay: Float, ar: Float, bx: Float, by: Float, br: Float) -> Bool
fn game_colliding_with(world: &GameWorld, id: Int, kind: Int) -> List<Int>
fn game_colliding_pairs(world: &GameWorld) -> List<Int>
fn game_center_x(e: &GameEntity) -> Float
fn game_center_y(e: &GameEntity) -> Float
fn game_nearest(world: &GameWorld, x: Float, y: Float, kind: Int) -> Int
fn game_in_radius(world: &GameWorld, x: Float, y: Float, radius: Float) -> List<Int>
fn game_step(world: &mut GameWorld, dt: Float) -> Unit
fn game_step_n(world: &mut GameWorld, steps: Int, dt: Float) -> Unit
fn game_run(world: &mut GameWorld, max_ticks: Int, dt: Float, update: fn(&mut GameWorld, Int) -> Bool) -> Int
fn game_run_timed(world: &mut GameWorld, max_frames: Int, fps: Int, update: fn(&mut GameWorld, Int) -> Bool) -> Int
fn game_stop(world: &mut GameWorld) -> Unit
fn game_kind_char(kind: Int) -> String
fn game_render_ascii(world: &GameWorld, cols: Int, rows: Int) -> String
fn game_join_pieces(parts: List<String>) -> String
fn game_astar(grid: &List<Int>, width: Int, height: Int, start: Int, goal: Int) -> List<Int>
fn game_line_of_sight(grid: &List<Int>, width: Int, height: Int, x0: Int, y0: Int, x1: Int, y1: Int) -> Bool
fn game_abs(x: Float) -> Float
fn game_is_nan(x: Float) -> Bool
fn game_clamp(x: Float, lo: Float, hi: Float) -> Float
fn game_floor_int(x: Float) -> Int
fn game_sqrt(x: Float) -> Float
fn game_reduce_angle(x: Float) -> Float
fn game_sin(x: Float) -> Float
fn game_cos(x: Float) -> Float
fn game_atan(x: Float) -> Float
fn game_atan2(y: Float, x: Float) -> Float
fn game_vec(x: Float, y: Float) -> GameVec
fn game_vec_add(a: &GameVec, b: &GameVec) -> GameVec
fn game_vec_sub(a: &GameVec, b: &GameVec) -> GameVec
fn game_vec_scale(a: &GameVec, s: Float) -> GameVec
fn game_vec_dot(a: &GameVec, b: &GameVec) -> Float
fn game_vec_length_sq(a: &GameVec) -> Float
fn game_vec_length(a: &GameVec) -> Float
fn game_vec_normalized(a: &GameVec) -> GameVec
fn game_vec_clamp_length(a: &GameVec, max_length: Float) -> GameVec
fn game_vec_distance(a: &GameVec, b: &GameVec) -> Float
fn game_vec_angle_deg(a: &GameVec) -> Float
fn game_vec_from_angle_deg(degrees: Float, length: Float) -> GameVec
fn game_entity_center(e: &GameEntity) -> GameVec
fn game_entity_velocity(e: &GameEntity) -> GameVec
fn game_aabb_penetration(a: &GameEntity, b: &GameEntity) -> GameVec
fn game_entity_mass(e: &GameEntity) -> Float
fn game_resolve_collisions(world: &mut GameWorld, restitution: Float) -> Int
fn game_swept_aabb(mover: &GameEntity, dx: Float, dy: Float, target: &GameEntity) -> GameSweep
fn game_steer_toward(pos: &GameVec, vel: &GameVec, desired: &GameVec, max_force: Float) -> GameVec
fn game_steer_seek(pos: &GameVec, vel: &GameVec, target: &GameVec, max_speed: Float, max_force: Float) -> GameVec
fn game_steer_flee(pos: &GameVec, vel: &GameVec, threat: &GameVec, max_speed: Float, max_force: Float, panic_radius: Float) -> GameVec
fn game_steer_arrive(pos: &GameVec, vel: &GameVec, target: &GameVec, max_speed: Float, max_force: Float, slow_radius: Float) -> GameVec
fn game_steer_pursue(pos: &GameVec, vel: &GameVec, target_pos: &GameVec, target_vel: &GameVec, max_speed: Float, max_force: Float) -> GameVec
fn game_steer_evade(pos: &GameVec, vel: &GameVec, threat_pos: &GameVec, threat_vel: &GameVec, max_speed: Float, max_force: Float, panic_radius: Float) -> GameVec
fn game_steer_wander(world: &mut GameWorld, pos: &GameVec, vel: &GameVec, max_speed: Float, max_force: Float, circle_distance: Float, circle_radius: Float) -> GameVec
fn game_boids(world: &GameWorld, id: Int, perception_radius: Float, separation_weight: Float, alignment_weight: Float, cohesion_weight: Float, max_speed: Float, max_force: Float) -> GameVec
fn game_tile_solid(grid: &List<Int>, width: Int, height: Int, tx: Int, ty: Int) -> Bool
fn game_tile_move(grid: &List<Int>, width: Int, height: Int, tile_size: Float, x: Float, y: Float, w: Float, h: Float, dx: Float, dy: Float) -> GameTileMove
fn game_grid_raycast(grid: &List<Int>, width: Int, height: Int, tile_size: Float, origin_x: Float, origin_y: Float, dir_x: Float, dir_y: Float, max_distance: Float) -> GameRayHit
fn game_astar_weighted(costs: &List<Float>, width: Int, height: Int, start: Int, goal: Int) -> List<Int>
fn game_astar_weighted_cost(costs: &List<Float>, width: Int, height: Int, start: Int, goal: Int) -> Float
fn game_flow_field(grid: &List<Int>, width: Int, height: Int, goal: Int) -> List<Int>
fn game_flow_direction(field: &List<Int>, width: Int, height: Int, cell: Int) -> GameVec
fn game_flood_fill(grid: &List<Int>, width: Int, height: Int, start: Int) -> List<Int>
fn game_camera_new(x: Float, y: Float, zoom: Float, viewport_w: Float, viewport_h: Float) -> GameCamera
fn game_camera_world_to_screen(cam: &GameCamera, wx: Float, wy: Float) -> GameVec
fn game_camera_screen_to_world(cam: &GameCamera, sx: Float, sy: Float) -> GameVec
fn game_camera_visible_rect(cam: &GameCamera) -> GameRect
fn game_camera_follow(cam: &mut GameCamera, target_x: Float, target_y: Float, deadzone_w: Float, deadzone_h: Float, smoothing: Float) -> Unit
fn game_camera_clamp_to_world(cam: &mut GameCamera, world_w: Float, world_h: Float) -> Unit
fn game_ease(kind: Int, t: Float) -> Float
fn game_ease_lerp(kind: Int, from: Float, to: Float, t: Float) -> Float
fn game_anim_new(frame_count: Int, fps: Float, mode: Int) -> GameAnim
fn game_anim_frame(anim: &GameAnim, time_s: Float) -> Int
fn game_anim_finished(anim: &GameAnim, time_s: Float) -> Bool
fn game_anim_duration(anim: &GameAnim) -> Float
fn game_timer_new(duration: Float, repeat: Bool) -> GameTimer
fn game_timer_update(timer: &mut GameTimer, dt: Float) -> Bool
fn game_timer_progress(timer: &GameTimer) -> Float
fn game_timer_remaining(timer: &GameTimer) -> Float
fn game_timer_reset(timer: &mut GameTimer) -> Unit
fn game_format_float9(value: Float) -> String
fn game_world_serialize(world: &GameWorld) -> String
fn game_parse_int_token(token: &String) -> GameParseInt
fn game_parse_float_token(token: &String) -> GameParseFloat
fn game_split_words(line: &String) -> List<String>
fn game_load_fail() -> GameLoad
fn game_world_deserialize(text: &String) -> GameLoad
fn game_colliding_pairs_grid(world: &GameWorld, cell_size: Float) -> List<Int>
fn game_obb(cx: Float, cy: Float, hw: Float, hh: Float, angle_deg: Float) -> GameObb
fn game_obb_corners(o: &GameObb) -> List<GameVec>
fn game_obb_axis(o: &GameObb, which: Int) -> GameVec
fn game_project_radius(o: &GameObb, axis: &GameVec) -> Float
fn game_obb_sat(a: &GameObb, b: &GameObb) -> GameSat
fn game_obb_contains_point(o: &GameObb, px: Float, py: Float) -> Bool
fn game_body_new(x: Float, y: Float, hw: Float, hh: Float, mass: Float) -> GameBody
fn game_body_inertia(b: &GameBody) -> Float
fn game_body_obb(b: &GameBody) -> GameObb
fn game_body_apply_impulse(body: &mut GameBody, jx: Float, jy: Float, rx: Float, ry: Float) -> Unit
fn game_body_step(bodies: &mut List<GameBody>, dt: Float, gravity: Float) -> Int
fn game_solve_distance_joints(bodies: &mut List<GameBody>, joints: &List<GameJoint>, iterations: Int) -> Float
fn game_input_new() -> GameInput
fn game_input_pressed(input: &GameInput, button: Int) -> Bool
fn game_input_just_pressed(now: &GameInput, before: &GameInput, button: Int) -> Bool
fn game_input_from_buttons(buttons: Int) -> GameInput
fn game_replay_encode(frames: &List<GameInput>) -> String
fn game_replay_decode(text: &String) -> GameReplay
```

## Closure batch 12: rotating TOI/CCD, multi-track replay

`game_body_toi(a, b, dt) -> GameToi` finds the earliest
contact of two oriented boxes under constant linear +
angular velocity (signed Euclidean separation, Lipschitz
subdivision + bisection; no tunnelling, grazing included).
`game_bodies_step_ccd(bodies, dt, gravity)` advances to
each earliest pairwise TOI, resolves the contact with the
same impulse model as `game_body_step`, and repeats (max
8 events). `game_replay_encode_multi` /
`game_replay_decode_multi` are the multi-track binary
replay `YEVREPLAY3` (one RLE track per player, 1–16);
`game_replay_binary_info`, `game_replay_binary_frame_at`
and `game_replay_binary_merge` read/merge v2 and v3 logs.
