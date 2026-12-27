# `std/media_session.yev`

YEV media session engine (written in YEV): the
platform-independent playback session -- queue, play/pause/
stop/seek, repeat and deterministic shuffle, interruptions,
output routes and the lock-screen view, all as explicit state.

Honest scope: this is the decision/model layer. It decodes no
audio, talks to no OS media session and renders no lock
screen; a platform adapter feeds real events in (elapsed time,
interruption begin/end, output disconnected) and acts on the
state this layer returns. Time is logical milliseconds supplied
by the caller through msess_tick, so behaviour is fully
deterministic and testable. Invalid commands change nothing,
return false and are counted in rejected_commands.

## Status

**(3) not yet complete in the documents' full sense** — component `media_session`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/media_session.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/media_session.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/media_session.yev (see docs/std/media_session.md).
// Build and run: yevc run examples/std/media_session.yev
// Expected stdout:
// state=idle
// playing=false
// has_current=false
import "../../std/media_session.yev";

fn main() -> Int {
    var session = msess_new();
    println("state=" + msess_state_name(MSESS_IDLE));
    println("playing=" + to_string(msess_is_playing(&session)));
    println("has_current=" + to_string(msess_has_current(&session)));
    return 0;
}
```

Output:

```output
state=idle
playing=false
has_current=false
```

## Types

- `struct MsessItem`
- `struct MsessSession`
- `struct MsessLockView`
- `struct MsessCrossfade`

## Constants

`MSESS_IDLE`, `MSESS_PREPARED`, `MSESS_PLAYING`, `MSESS_PAUSED`, `MSESS_BUFFERING`, `MSESS_STOPPED`, `MSESS_ENDED`, `MSESS_ERROR`, `MSESS_REPEAT_OFF`, `MSESS_REPEAT_ALL`, `MSESS_REPEAT_ONE`, `MSESS_OUTPUT_SPEAKER`, `MSESS_OUTPUT_HEADPHONES`, `MSESS_OUTPUT_BLUETOOTH`, `MSESS_OUTPUT_HDMI`, `MSESS_OUTPUT_UNKNOWN`, `MSESS_INTERRUPT_TRANSIENT`, `MSESS_INTERRUPT_PERMANENT`, `MSESS_INTERRUPT_DUCK`, `MSESS_CMD_PLAY`, `MSESS_CMD_PAUSE`, `MSESS_CMD_TOGGLE`, `MSESS_CMD_NEXT`, `MSESS_CMD_PREVIOUS`, `MSESS_CMD_FORWARD_10S`, `MSESS_CMD_BACK_10S`, `MSESS_CMD_STOP`, `MSESS_ACT_PLAY`, `MSESS_ACT_PAUSE`, `MSESS_ACT_STOP`, `MSESS_ACT_SEEK`, `MSESS_ACT_NEXT`, `MSESS_ACT_PREVIOUS`, `MSESS_ACT_FORWARD`, `MSESS_ACT_BACK`

## Functions

71 top-level functions. Methods on the types above are documented by their declarations in `std/media_session.yev` and by `yevc doc std/media_session.yev`.

```text
fn msess_state_name(state: Int) -> String
fn msess_output_name(output: Int) -> String
fn msess_copy(s: &String) -> String
fn msess_is_blank(s: &String) -> Bool
fn msess_new() -> MsessSession
fn msess_reject(s: &mut MsessSession) -> Bool
fn msess_has_current(s: &MsessSession) -> Bool
fn msess_duration_ms(s: &MsessSession) -> Int
fn msess_is_playing(s: &MsessSession) -> Bool
fn msess_progress_milli(s: &MsessSession) -> Int
fn msess_remaining_ms(s: &MsessSession) -> Int
fn msess_item_index(s: &MsessSession, id: Int) -> Int
fn msess_add_item(s: &mut MsessSession, id: Int, title: &String, artist: &String, duration_ms: Int) -> Bool
fn msess_remove_item(s: &mut MsessSession, id: Int) -> Bool
fn msess_clear_queue(s: &mut MsessSession) -> Bool
fn msess_move_item(s: &mut MsessSession, id: Int, to_index: Int) -> Bool
fn msess_select(s: &mut MsessSession, id: Int) -> Bool
fn msess_rng_next(s: &mut MsessSession) -> Int
fn msess_rebuild_shuffle(s: &mut MsessSession) -> Unit
fn msess_set_shuffle(s: &mut MsessSession, enabled: Bool, seed: Int) -> Bool
fn msess_order_position(s: &MsessSession) -> Int
fn msess_prepare(s: &mut MsessSession) -> Bool
fn msess_play(s: &mut MsessSession) -> Bool
fn msess_pause(s: &mut MsessSession) -> Bool
fn msess_stop(s: &mut MsessSession) -> Bool
fn msess_seek(s: &mut MsessSession, position_ms: Int) -> Bool
fn msess_set_speed(s: &mut MsessSession, speed_milli: Int) -> Bool
fn msess_set_volume(s: &mut MsessSession, percent: Int) -> Bool
fn msess_set_muted(s: &mut MsessSession, muted: Bool) -> Bool
fn msess_effective_volume(s: &MsessSession) -> Int
fn msess_set_repeat(s: &mut MsessSession, mode: Int) -> Bool
fn msess_set_buffering(s: &mut MsessSession, buffering: Bool) -> Bool
fn msess_step(s: &mut MsessSession, direction: Int, manual: Bool) -> Bool
fn msess_next(s: &mut MsessSession) -> Bool
fn msess_previous(s: &mut MsessSession) -> Bool
fn msess_complete_current(s: &mut MsessSession) -> Unit
fn msess_tick(s: &mut MsessSession, elapsed_ms: Int) -> Bool
fn msess_interrupt_begin(s: &mut MsessSession, kind: Int) -> Bool
fn msess_interrupt_end(s: &mut MsessSession) -> Bool
fn msess_set_output(s: &mut MsessSession, output: Int) -> Bool
fn msess_output_disconnected(s: &mut MsessSession, output: Int) -> Bool
fn msess_fail(s: &mut MsessSession, error_code: Int) -> Bool
fn msess_reset(s: &mut MsessSession) -> Bool
fn msess_remote_command(s: &mut MsessSession, command: Int) -> Bool
fn msess_lock_view(s: &MsessSession) -> MsessLockView
fn msess_set_hide_metadata(s: &mut MsessSession, hide: Bool) -> Bool
fn msess_queue_remaining_ms(s: &MsessSession) -> Int
fn msess_crossfade_gains_milli(progress_milli: Int) -> List<Int>
fn msess_sin(x: Float) -> Float
fn msess_cos(x: Float) -> Float
fn msess_sleep_timer_ms(s: &MsessSession, minutes: Int) -> Int
fn msess_ln(x: Float) -> Float
fn photo_sqrt_msess(x: Float) -> Float
fn msess_pitch_shift_milli_semitones(speed_milli: Int) -> Int
fn msess_resample_ratio_milli(speed_milli: Int) -> Int
fn msess_crossfade_start(from_id: Int, to_id: Int, duration_ms: Int) -> Option<MsessCrossfade>
fn msess_crossfade_advance(fade: &mut MsessCrossfade, elapsed_ms: Int) -> List<Int>
fn msess_escape_field(s: &String) -> String
fn msess_unescape_field(s: &String) -> Option<String>
fn msess_encode(s: &MsessSession) -> String
fn msess_parse_int(text: &String) -> Int
fn msess_split_fields(line: &String) -> List<String>
fn msess_decode(text: &String) -> Option<MsessSession>
fn msess_supported_actions(s: &MsessSession) -> Int
fn msess_can_command(s: &MsessSession, command: Int) -> Bool
fn msess_upcoming_ids(s: &MsessSession, max_count: Int) -> List<Int>
fn msess_is_audible(s: &MsessSession) -> Bool
fn msess_queue_total_ms(s: &MsessSession) -> Int
fn msess_queue_progress_milli(s: &MsessSession) -> Int
fn msess_seek_target_ms(s: &MsessSession, delta_ms: Int) -> Int
fn msess_seek_would_complete(s: &MsessSession, delta_ms: Int) -> Bool
```
