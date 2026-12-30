# `std/animation.yev`

YEV animation engine (written in YEV): easing curves, tweens with
delay / repeat / ping-pong / speed, keyframe timelines, tween
sequences and parallel groups, and a spring integrator.

Time is explicit: nothing here reads a clock or owns a frame loop.
The caller (a future window backend, a game loop, or a test)
advances animations by calling anim_tween_update(tw, dt_ms) once
per frame with the elapsed milliseconds. That makes every result
deterministic and exactly testable. Values are Float; progress t
is 0.0..1.0 and is clamped before easing, but back/elastic easings
deliberately overshoot outside 0..1 in their OUTPUT.

Repeat modes: ANIM_ONCE plays once, ANIM_LOOP restarts from the
beginning, ANIM_PINGPONG alternates direction each play.
repeats_total counts total plays (1 = play once); 0 or negative
means repeat forever. A finished tween reports finished and holds
its end value (for ping-pong with an even play count that is the
start value).
Wave 5 (docs/WAVE5_ENGINES.md): complete Penner set, CSS
steps()/linear(), OKLab colour, WAAPI-style transport.
Closure pass (docs/closure-stateanim.md): CSS/WAAPI
direction + fill + end delay + fractional iterations +
negative playback rate, CSS-style transitions with
reversing shortening, a reduced-motion / power / thermal
policy (Mobile Extensions 5.4), a keyframe player and a
frame-paced scheduler. GPU/window presentation and the
device's own reduced-motion setting are device proof, last.

## Status

**(2) complete except deferred device/platform proof** — component `animation`; audit basis: closure16-d (2) list #14. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/animation.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/animation.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/animation.yev (see docs/std/animation.md).
// Build and run: yevc run examples/std/animation.yev
// Expected stdout:
// clamp=1
// lerp=25
// ease_name=linear
// ease_mid=0.5
import "../../std/animation.yev";

fn main() -> Int {
    println("clamp=" + to_string(anim_clamp01(1.5)));
    println("lerp=" + to_string(anim_lerp_int(0, 100, 0.25)));
    println("ease_name=" + anim_ease_name(0));
    println("ease_mid=" + to_string(anim_ease(0, 0.5)));
    return 0;
}
```

Output:

```output
clamp=1
lerp=25
ease_name=linear
ease_mid=0.5
```

## Types

- `struct AnimTween`
- `struct AnimKeyframe`
- `struct AnimTimeline`
- `struct AnimSequence`
- `struct AnimGroup`
- `struct AnimSpring`
- `struct AnimStop`
- `struct AnimLinearEasing`
- `struct AnimTransition`
- `struct AnimMotionPolicy`
- `struct AnimPlayer`
- `struct AnimScheduler`

## Constants

`ANIM_EASE_LINEAR`, `ANIM_EASE_IN_QUAD`, `ANIM_EASE_OUT_QUAD`, `ANIM_EASE_INOUT_QUAD`, `ANIM_EASE_IN_CUBIC`, `ANIM_EASE_OUT_CUBIC`, `ANIM_EASE_INOUT_CUBIC`, `ANIM_EASE_IN_SINE`, `ANIM_EASE_OUT_SINE`, `ANIM_EASE_INOUT_SINE`, `ANIM_EASE_IN_BACK`, `ANIM_EASE_OUT_BACK`, `ANIM_EASE_INOUT_BACK`, `ANIM_EASE_IN_BOUNCE`, `ANIM_EASE_OUT_BOUNCE`, `ANIM_EASE_INOUT_BOUNCE`, `ANIM_EASE_OUT_ELASTIC`, `ANIM_EASE_IN_CIRC`, `ANIM_EASE_OUT_CIRC`, `ANIM_EASE_INOUT_CIRC`, `ANIM_EASE_IN_EXPO`, `ANIM_EASE_OUT_EXPO`, `ANIM_EASE_INOUT_EXPO`, `ANIM_EASE_STEP_END`, `ANIM_EASE_STEP_START`, `ANIM_EASE_IN_QUART`, `ANIM_EASE_OUT_QUART`, `ANIM_EASE_INOUT_QUART`, `ANIM_EASE_IN_QUINT`, `ANIM_EASE_OUT_QUINT`, `ANIM_EASE_INOUT_QUINT`, `ANIM_EASE_IN_ELASTIC`, `ANIM_EASE_INOUT_ELASTIC`, `ANIM_ONCE`, `ANIM_LOOP`, `ANIM_PINGPONG`, `ANIM_DIR_NORMAL`, `ANIM_DIR_REVERSE`, `ANIM_DIR_ALTERNATE`, `ANIM_DIR_ALTERNATE_REVERSE`, `ANIM_FILL_NONE`, `ANIM_FILL_FORWARDS`, `ANIM_FILL_BACKWARDS`, `ANIM_FILL_BOTH`, `ANIM_PI`, `ANIM_BEZIER_EASE`, `ANIM_BEZIER_EASE_IN`, `ANIM_BEZIER_EASE_OUT`, `ANIM_BEZIER_EASE_IN_OUT`, `ANIM_BEZIER_SNAPPY`, `ANIM_JUMP_END`, `ANIM_JUMP_START`, `ANIM_JUMP_NONE`, `ANIM_JUMP_BOTH`, `ANIM_MOTION_FULL`, `ANIM_MOTION_REDUCED`, `ANIM_MOTION_REDUCED_FADE`, `ANIM_THERMAL_NONE`, `ANIM_THERMAL_FAIR`, `ANIM_THERMAL_SERIOUS`, `ANIM_THERMAL_CRITICAL`, `ANIM_COMPOSITE_REPLACE`, `ANIM_COMPOSITE_ADD`, `ANIM_COMPOSITE_ACCUMULATE`

## Functions

174 top-level functions. Methods on the types above are documented by their declarations in `std/animation.yev` and by `yevc doc std/animation.yev`.

```text
fn anim_clamp01(t: Float) -> Float
fn anim_abs_float(x: Float) -> Float
fn anim_sqrt(x: Float) -> Float
fn anim_trunc_float(v: Float) -> Float
fn anim_sin(x: Float) -> Float
fn anim_cos(x: Float) -> Float
fn anim_exp(x: Float) -> Float
fn anim_pow2(x: Float) -> Float
fn anim_ease_out_bounce(t: Float) -> Float
fn anim_ease(kind: Int, t_in: Float) -> Float
fn anim_ease_name(kind: Int) -> String
fn anim_lerp_float(a: Float, b: Float, t: Float) -> Float
fn anim_lerp_int(a: Int, b: Int, t_in: Float) -> Int
fn anim_lerp_color(c1: Int, c2: Int, t_in: Float) -> Int
fn anim_map_range(v: Float, in_lo: Float, in_hi: Float, out_lo: Float, out_hi: Float) -> Float
fn anim_smoothstep(edge0: Float, edge1: Float, x: Float) -> Float
fn anim_smootherstep(edge0: Float, edge1: Float, x: Float) -> Float
fn anim_tween_new(from_value: Float, to_value: Float, duration_ms: Int, easing: Int) -> AnimTween
fn anim_tween_set_delay(tw: &mut AnimTween, delay_ms: Int) -> Unit
fn anim_tween_set_repeat(tw: &mut AnimTween, mode: Int, total_plays: Int) -> Unit
fn anim_tween_set_iterations_milli(tw: &mut AnimTween, milli: Int) -> Unit
fn anim_tween_iterations_milli(tw: &AnimTween) -> Int
fn anim_tween_active_ms(tw: &AnimTween) -> Float
fn anim_tween_set_direction(tw: &mut AnimTween, direction: Int) -> Unit
fn anim_tween_direction(tw: &AnimTween) -> Int
fn anim_tween_set_fill(tw: &mut AnimTween, fill: Int) -> Unit
fn anim_tween_fill(tw: &AnimTween) -> Int
fn anim_tween_set_end_delay(tw: &mut AnimTween, end_delay_ms: Int) -> Unit
fn anim_tween_end_delay(tw: &AnimTween) -> Int
fn anim_tween_set_speed(tw: &mut AnimTween, speed_per_mille: Int) -> Unit
fn anim_tween_set_playback_rate(tw: &mut AnimTween, rate_per_mille: Int) -> Unit
fn anim_tween_playback_rate(tw: &AnimTween) -> Int
fn anim_tween_play(tw: &mut AnimTween) -> Unit
fn anim_tween_pause(tw: &mut AnimTween) -> Unit
fn anim_tween_restart(tw: &mut AnimTween) -> Unit
fn anim_tween_take_finished_event(tw: &mut AnimTween) -> Bool
fn anim_tween_seek(tw: &mut AnimTween, position_ms: Int) -> Unit
fn anim_tween_sync(tw: &mut AnimTween) -> Unit
fn anim_tween_play_reversed(tw: &AnimTween, play_index: Int) -> Bool
fn anim_tween_start_progress(tw: &AnimTween) -> Float
fn anim_tween_end_progress(tw: &AnimTween) -> Float
fn anim_tween_progress(tw: &AnimTween) -> Float
fn anim_tween_value(tw: &AnimTween) -> Float
fn anim_tween_update(tw: &mut AnimTween, dt_ms: Int) -> Float
fn anim_tween_is_playing(tw: &AnimTween) -> Bool
fn anim_tween_is_finished(tw: &AnimTween) -> Bool
fn anim_tween_plays_done(tw: &AnimTween) -> Int
fn anim_tween_remaining_ms(tw: &AnimTween) -> Int
fn anim_timeline_new() -> AnimTimeline
fn anim_timeline_add(tl: &mut AnimTimeline, time_ms: Int, value: Float, easing_to_next: Int) -> Unit
fn anim_timeline_count(tl: &AnimTimeline) -> Int
fn anim_timeline_duration(tl: &AnimTimeline) -> Int
fn anim_timeline_value_at(tl: &AnimTimeline, time_ms: Int) -> Float
fn anim_sequence_new() -> AnimSequence
fn anim_sequence_add(seq: &mut AnimSequence, tw: AnimTween) -> Unit
fn anim_sequence_count(seq: &AnimSequence) -> Int
fn anim_sequence_play(seq: &mut AnimSequence) -> Unit
fn anim_sequence_pause(seq: &mut AnimSequence) -> Unit
fn anim_sequence_is_finished(seq: &AnimSequence) -> Bool
fn anim_sequence_index(seq: &AnimSequence) -> Int
fn anim_sequence_update(seq: &mut AnimSequence, dt_ms: Int) -> Float
fn anim_group_new() -> AnimGroup
fn anim_group_add(group: &mut AnimGroup, tw: AnimTween) -> Unit
fn anim_group_count(group: &AnimGroup) -> Int
fn anim_group_play_all(group: &mut AnimGroup) -> Unit
fn anim_group_pause_all(group: &mut AnimGroup) -> Unit
fn anim_group_update(group: &mut AnimGroup, dt_ms: Int) -> Int
fn anim_group_value(group: &AnimGroup, index: Int) -> Float
fn anim_group_all_finished(group: &AnimGroup) -> Bool
fn anim_spring_new(value: Float, target: Float, stiffness: Float, damping: Float, mass: Float) -> AnimSpring
fn anim_spring_set_target(spring: &mut AnimSpring, target: Float) -> Unit
fn anim_spring_impulse(spring: &mut AnimSpring, delta_velocity: Float) -> Unit
fn anim_spring_update(spring: &mut AnimSpring, dt_ms: Int) -> Float
fn anim_spring_value(spring: &AnimSpring) -> Float
fn anim_spring_velocity(spring: &AnimSpring) -> Float
fn anim_spring_is_settled(spring: &AnimSpring, epsilon: Float) -> Bool
fn anim_spring_snap(spring: &mut AnimSpring) -> Unit
fn anim_bezier_axis(p1: Float, p2: Float, u: Float) -> Float
fn anim_bezier(x1: Float, y1: Float, x2: Float, y2: Float, t_in: Float) -> Float
fn anim_bezier_preset(preset: Int, t: Float) -> Float
fn anim_stagger_delay(index: Int, count: Int, base_ms: Int, step_ms: Int, origin: Int) -> Int
fn anim_group_stagger(group: &mut AnimGroup, base_ms: Int, step_ms: Int, origin: Int) -> Unit
fn anim_steps(count: Int, jump: Int, t_in: Float) -> Float
fn anim_linear_new() -> AnimLinearEasing
fn anim_linear_add(easing: &mut AnimLinearEasing, position: Float, value: Float) -> Unit
fn anim_linear_add_jump(easing: &mut AnimLinearEasing, position: Float, value: Float) -> Unit
fn anim_linear_count(easing: &AnimLinearEasing) -> Int
fn anim_linear_value(easing: &AnimLinearEasing, t_in: Float) -> Float
fn anim_clamp_float(v: Float, lo: Float, hi: Float) -> Float
fn anim_inverse_lerp(a: Float, b: Float, v: Float) -> Float
fn anim_lerp_angle_deg(a: Float, b: Float, t_in: Float) -> Float
fn anim_damp(current: Float, target: Float, lambda: Float, dt_ms: Int) -> Float
fn anim_cbrt(x: Float) -> Float
fn anim_srgb_to_linear(byte: Int) -> Float
fn anim_ln(x: Float) -> Float
fn anim_linear_to_srgb_byte(c_in: Float) -> Int
fn anim_oklab_component(color: Int, component: Int) -> Float
fn anim_oklab_milli(color: Int, component: Int) -> Int
fn anim_lerp_color_oklab(c1: Int, c2: Int, t_in: Float) -> Int
fn anim_tween_total_ms(tw: &AnimTween) -> Int
fn anim_tween_elapsed_ms(tw: &AnimTween) -> Int
fn anim_tween_finish(tw: &mut AnimTween) -> Float
fn anim_tween_cancel(tw: &mut AnimTween) -> Float
fn anim_tween_seek_fraction(tw: &mut AnimTween, fraction: Float) -> Float
fn anim_tween_fraction(tw: &AnimTween) -> Float
fn anim_timeline_clear(tl: &mut AnimTimeline) -> Unit
fn anim_timeline_remove(tl: &mut AnimTimeline, time_ms: Int) -> Bool
fn anim_timeline_value_loop(tl: &AnimTimeline, time_ms: Int) -> Float
fn anim_timeline_value_pingpong(tl: &AnimTimeline, time_ms: Int) -> Float
fn anim_sequence_total_ms(seq: &AnimSequence) -> Int
fn anim_sequence_restart(seq: &mut AnimSequence) -> Unit
fn anim_group_restart(group: &mut AnimGroup) -> Unit
fn anim_group_total_ms(group: &AnimGroup) -> Int
fn anim_spring_natural_millihz(spring: &AnimSpring) -> Int
fn anim_spring_damping_ratio_milli(spring: &AnimSpring) -> Int
fn anim_transition_new(value: Float, duration_ms: Int, easing: Int) -> AnimTransition
fn anim_transition_set_duration(tr: &mut AnimTransition, duration_ms: Int) -> Unit
fn anim_transition_set_delay(tr: &mut AnimTransition, delay_ms: Int) -> Unit
fn anim_transition_set_easing(tr: &mut AnimTransition, easing: Int) -> Unit
fn anim_transition_value(tr: &AnimTransition) -> Float
fn anim_transition_target(tr: &AnimTransition) -> Float
fn anim_transition_is_finished(tr: &AnimTransition) -> Bool
fn anim_transition_progress(tr: &AnimTransition) -> Float
fn anim_transition_set_target(tr: &mut AnimTransition, target: Float) -> Bool
fn anim_transition_update(tr: &mut AnimTransition, dt_ms: Int) -> Float
fn anim_transition_finish(tr: &mut AnimTransition) -> Float
fn anim_transition_cancel(tr: &mut AnimTransition) -> Float
fn anim_transition_value_int(tr: &AnimTransition) -> Int
fn anim_motion_policy_new(mode: Int) -> AnimMotionPolicy
fn anim_policy_set_mode(policy: &mut AnimMotionPolicy, mode: Int) -> Unit
fn anim_policy_set_power_saver(policy: &mut AnimMotionPolicy, enabled: Bool) -> Unit
fn anim_policy_set_thermal(policy: &mut AnimMotionPolicy, level: Int) -> Unit
fn anim_policy_mode(policy: &AnimMotionPolicy) -> Int
fn anim_policy_quality(policy: &AnimMotionPolicy) -> Int
fn anim_policy_frame_interval_ms( policy: &AnimMotionPolicy) -> Int
fn anim_policy_animates(policy: &AnimMotionPolicy, essential: Bool) -> Bool
fn anim_policy_duration_ms(policy: &AnimMotionPolicy, duration_ms: Int, essential: Bool) -> Int
fn anim_ease_is_reduced_unsafe(kind: Int) -> Bool
fn anim_policy_easing(policy: &AnimMotionPolicy, kind: Int, essential: Bool) -> Int
fn anim_policy_apply_tween(tw: &mut AnimTween, policy: &AnimMotionPolicy, essential: Bool) -> Unit
fn anim_policy_apply_group(group: &mut AnimGroup, policy: &AnimMotionPolicy, essential: Bool) -> Unit
fn anim_policy_apply_spring(spring: &mut AnimSpring, policy: &AnimMotionPolicy, essential: Bool) -> Unit
fn anim_policy_apply_transition(tr: &mut AnimTransition, policy: &AnimMotionPolicy, essential: Bool) -> Unit
fn anim_player_new(timeline: AnimTimeline) -> AnimPlayer
fn anim_player_play(player: &mut AnimPlayer) -> Unit
fn anim_player_pause(player: &mut AnimPlayer) -> Unit
fn anim_player_restart(player: &mut AnimPlayer) -> Unit
fn anim_player_set_repeat(player: &mut AnimPlayer, mode: Int, total_plays: Int) -> Unit
fn anim_player_set_direction(player: &mut AnimPlayer, direction: Int) -> Unit
fn anim_player_set_fill(player: &mut AnimPlayer, fill: Int) -> Unit
fn anim_player_set_delay(player: &mut AnimPlayer, delay_ms: Int) -> Unit
fn anim_player_set_speed(player: &mut AnimPlayer, speed_per_mille: Int) -> Unit
fn anim_player_seek(player: &mut AnimPlayer, position_ms: Int) -> Float
fn anim_player_value(player: &AnimPlayer) -> Float
fn anim_player_update(player: &mut AnimPlayer, dt_ms: Int) -> Float
fn anim_player_is_finished(player: &AnimPlayer) -> Bool
fn anim_player_is_playing(player: &AnimPlayer) -> Bool
fn anim_scheduler_new() -> AnimScheduler
fn anim_scheduler_set_policy(scheduler: &mut AnimScheduler, policy: &AnimMotionPolicy) -> Unit
fn anim_scheduler_frame_interval( scheduler: &AnimScheduler) -> Int
fn anim_scheduler_add(scheduler: &mut AnimScheduler, tw: AnimTween) -> Int
fn anim_scheduler_count(scheduler: &AnimScheduler) -> Int
fn anim_scheduler_play_all(scheduler: &mut AnimScheduler) -> Unit
fn anim_scheduler_pause_all( scheduler: &mut AnimScheduler) -> Unit
fn anim_scheduler_value(scheduler: &AnimScheduler, index: Int) -> Float
fn anim_scheduler_update(scheduler: &mut AnimScheduler, dt_ms: Int) -> Int
fn anim_scheduler_last_steps(scheduler: &AnimScheduler) -> Int
fn anim_scheduler_pending_ms(scheduler: &AnimScheduler) -> Int
fn anim_scheduler_take_finished( scheduler: &mut AnimScheduler) -> List<Int>
fn anim_scheduler_all_finished( scheduler: &AnimScheduler) -> Bool
fn anim_tween_composite_value(tw: &AnimTween, underlying: Float, composite: Int) -> Float
fn anim_path_quadratic(p0: Float, p1: Float, p2: Float, t_in: Float) -> Float
fn anim_path_cubic(p0: Float, p1: Float, p2: Float, p3: Float, t_in: Float) -> Float
fn anim_flip_offset(first: Float, last: Float, t_in: Float) -> Float
```
