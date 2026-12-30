# `std/video.yev`

YEV video engine (written in YEV): the platform-independent
model of phone video -- recording configuration and codec /
container rules, a recorder state machine with pause segments
and duration/size limits, a playback model, chapters, trimming
and export planning.

Honest scope: no encoder, decoder or media file lives here. The
platform adapter runs the real recorder/player and reports
explicit inputs (permission, free storage, timestamps, bytes
written, the OS outcome); this engine validates configuration,
tracks elapsed time across pauses, decides when a declared
limit forces a stop, and computes sizes/positions exactly.
Timestamps are logical milliseconds supplied by the caller, so
every behaviour is testable without a clock or a camera.

Rules enforced here:
* codec/container combinations that no player opens are
refused up front (VP9 in MP4, HEVC in WebM, ...), as are
odd dimensions for the block-based codecs.
* elapsed recording time excludes paused segments; a clock
that runs backwards is invalid input, not negative time.
* hitting the declared max duration or max bytes moves the
recorder to finalizing with a named outcome -- it never
silently keeps recording past the user's limit.
* playback position is clamped to the media, looping is
explicit and counted, and export refuses to upscale unless
the caller explicitly allows inventing pixels.

## Status

**(2) complete except deferred device/platform proof** — component `video`; audit basis: closure16-d (2) list #10. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/video.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/video.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/video.yev (see docs/std/video.md).
// Build and run: yevc run examples/std/video.yev
// Expected stdout:
// outcome=ok
// state=idle
// codec=h264
import "../../std/video.yev";

fn main() -> Int {
    println("outcome=" + vid_outcome_name(VID_OK));
    println("state=" + vid_state_name(0));
    println("codec=" + vid_codec_name(1));
    return 0;
}
```

Output:

```output
outcome=ok
state=idle
codec=h264
```

## Types

- `struct VidConfig`
- `struct VidRecorder`
- `struct VidResult`
- `struct VidPlayer`
- `struct VidChapter`
- `struct VidExportPlan`
- `struct VidDecimal`
- `struct VidSession`
- `struct VidRange`
- `struct VidBuffer`
- `struct VidLoadControl`
- `struct VidBandwidth`
- `struct VidRendition`
- `struct VidHlsVariant`
- `struct VidHlsMaster`
- `struct VidHlsSegment`
- `struct VidHlsMedia`
- `struct VidDashRepresentation`
- `struct VidDashManifest`
- `struct VidCue`
- `struct VidSubtitles`
- `struct VidTrack`
- `struct VidDrmPolicy`
- `struct VidQueueItem`
- `struct VidQueue`
- `struct VidStoryboard`
- `struct VidTileRect`
- `struct VidSkipRange`
- `struct VidRecovery`
- `struct VidRect`
- `struct VidQoe`
- `struct VidHlsKey`
- `struct VidByteRange`
- `struct Vid17TimelineEntry`
- `struct Vid18Box`

## Constants

`VID_OK`, `VID_DENIED`, `VID_CANCELLED`, `VID_UNAVAILABLE`, `VID_INVALID`, `VID_NOT_READY`, `VID_NO_SPACE`, `VID_LIMIT_REACHED`, `VID_ERROR`, `VID_CODEC_H264`, `VID_CODEC_HEVC`, `VID_CODEC_VP9`, `VID_CODEC_AV1`, `VID_CONTAINER_MP4`, `VID_CONTAINER_MOV`, `VID_CONTAINER_WEBM`, `VID_CONTAINER_MKV`, `VID_STATE_IDLE`, `VID_STATE_RECORDING`, `VID_STATE_PAUSED`, `VID_STATE_FINALIZING`, `VID_STATE_DONE`, `VID_STATE_FAILED`, `VID_STATE_CANCELLED`, `VID_PLAY_IDLE`, `VID_PLAY_LOADING`, `VID_PLAY_READY`, `VID_PLAY_PLAYING`, `VID_PLAY_PAUSED`, `VID_PLAY_BUFFERING`, `VID_PLAY_SEEKING`, `VID_PLAY_ENDED`, `VID_PLAY_ERROR`, `VID_PLAY_RELEASED`, `VID_BUFFER_EMPTY`, `VID_BUFFER_CRITICAL`, `VID_BUFFER_LOW`, `VID_BUFFER_HEALTHY`, `VID_BUFFER_FULL`, `VID_TRACK_AUDIO`, `VID_TRACK_SUBTITLE`, `VID_TRACK_VIDEO`, `VID_DECISION_ALLOW`, `VID_DECISION_DENY_UNSUPPORTED`, `VID_DECISION_DENY_PERMISSION`, `VID_DECISION_DENY_NOT_PLAYING`, `VID_DECISION_DENY_POLICY`, `VID_LIFECYCLE_KEEP_PLAYING`, `VID_LIFECYCLE_PAUSE`, `VID_LIFECYCLE_ENTER_PIP`, `VID_LIFECYCLE_RELEASE`, `VID_DRM_NONE`, `VID_DRM_WIDEVINE`, `VID_DRM_FAIRPLAY`, `VID_DRM_PLAYREADY`, `VID_DRM_CLEARKEY`, `VID_DRM_LEVEL_SOFTWARE`, `VID_DRM_LEVEL_HARDWARE`, `VID_DRM_PLAY`, `VID_DRM_PLAY_DOWNGRADED`, `VID_DRM_DENY_NO_SCHEME`, `VID_DRM_DENY_LEVEL`, `VID_DRM_DENY_HDCP`, `VID_DRM_DENY_LICENSE_EXPIRED`, `VID_REPEAT_OFF`, `VID_REPEAT_ONE`, `VID_REPEAT_ALL`, `VID_SEEK_EXACT`, `VID_SEEK_KEYFRAME_BEFORE`, `VID_SEEK_KEYFRAME_NEAREST`, `VID_SKIP_INTRO`, `VID_SKIP_CREDITS`, `VID_SKIP_RECAP`, `VID_ERROR_NETWORK`, `VID_ERROR_SOURCE`, `VID_ERROR_DECODER`, `VID_ERROR_DRM`, `VID_ERROR_RENDER`, `VID_ERROR_TIMEOUT`, `VID_RECOVER_RETRY`, `VID_RECOVER_RETRY_DOWNGRADED`, `VID_RECOVER_GIVE_UP`, `VID_FIT_CONTAIN`, `VID_FIT_COVER`, `VID_FIT_STRETCH`, `VID_DOWNLOAD_ALLOW`, `VID_DOWNLOAD_DENY_SPACE`, `VID_DOWNLOAD_DENY_METERED`, `VID_DOWNLOAD_DENY_EXPIRED`

## Functions

183 top-level functions. Methods on the types above are documented by their declarations in `std/video.yev` and by `yevc doc std/video.yev`.

```text
fn vid_slice_boundary(data: &String, at: Int) -> Bool
fn vid_byte_slice(data: &String, start: Int, end: Int) -> String
fn vid_join_pieces(parts: List<String>) -> String
fn vid_copy(s: &String) -> String
fn vid_is_blank(s: &String) -> Bool
fn vid_outcome_name(outcome: Int) -> String
fn vid_state_name(state: Int) -> String
fn vid_codec_name(codec: Int) -> String
fn vid_container_extension(container: Int) -> String
fn vid_config_new(width: Int, height: Int, fps: Int, bitrate_kbps: Int, codec: Int, container: Int, audio: Bool) -> VidConfig
fn vid_codec_container_ok(codec: Int, container: Int) -> Bool
fn vid_config_problem(c: &VidConfig) -> String
fn vid_config_is_valid(c: &VidConfig) -> Bool
fn vid_recommended_bitrate_kbps(width: Int, height: Int, fps: Int, codec: Int) -> Int
fn vid_estimated_bytes(c: &VidConfig, duration_ms: Int) -> Int
fn vid_max_duration_for_space(c: &VidConfig, free_bytes: Int) -> Int
fn vid_recorder_new(config: VidConfig, max_duration_ms: Int, max_bytes: Int) -> VidRecorder
fn vid_reject(r: &mut VidRecorder, outcome: Int) -> Int
fn vid_start(r: &mut VidRecorder, now_ms: Int, permission_granted: Bool, os_available: Bool, free_bytes: Int) -> Int
fn vid_elapsed_ms(r: &VidRecorder, now_ms: Int) -> Int
fn vid_pause(r: &mut VidRecorder, now_ms: Int) -> Int
fn vid_resume(r: &mut VidRecorder, now_ms: Int) -> Int
fn vid_tick(r: &mut VidRecorder, now_ms: Int, bytes_written_total: Int) -> Int
fn vid_remaining_ms(r: &VidRecorder, now_ms: Int) -> Int
fn vid_remaining_bytes(r: &VidRecorder) -> Int
fn vid_stop(r: &mut VidRecorder, now_ms: Int, os_outcome: Int) -> VidResult
fn vid_cancel(r: &mut VidRecorder, now_ms: Int) -> Int
fn vid_player_new(duration_ms: Int, looping: Bool) -> VidPlayer
fn vid_player_play(p: &mut VidPlayer) -> Int
fn vid_player_pause(p: &mut VidPlayer) -> Unit
fn vid_seek(p: &mut VidPlayer, position_ms: Int) -> Int
fn vid_set_speed(p: &mut VidPlayer, speed_milli: Int) -> Int
fn vid_advance(p: &mut VidPlayer, elapsed_real_ms: Int) -> Int
fn vid_set_buffered(p: &mut VidPlayer, buffered_ms: Int) -> Int
fn vid_buffered_percent(p: &VidPlayer) -> Int
fn vid_progress_milli(p: &VidPlayer) -> Int
fn vid_is_finished(p: &VidPlayer) -> Bool
fn vid_chapter_new(at_ms: Int, title: &String) -> VidChapter
fn vid_chapters_valid(chapters: &List<VidChapter>, duration_ms: Int) -> Bool
fn vid_chapter_at(chapters: &List<VidChapter>, position_ms: Int) -> Int
fn vid_trim_valid(duration_ms: Int, start_ms: Int, end_ms: Int) -> Bool
fn vid_trim_duration_ms(start_ms: Int, end_ms: Int) -> Int
fn vid_export_plan(source: &VidConfig, duration_ms: Int, target_w: Int, target_h: Int, target_fps: Int, codec: Int, container: Int, allow_upscale: Bool) -> VidExportPlan
fn vid_timecode(ms: Int) -> String
fn vid_pad2(v: Int) -> String
fn vid_pad3(v: Int) -> String
fn vid_parse_timecode(tc: &String) -> Int
fn vid_frame_at(ms: Int, fps: Int) -> Int
fn vid_frame_start_ms(frame: Int, fps: Int) -> Int
fn vid_lower(s: &String) -> String
fn vid_trim(s: &String) -> String
fn vid_index_of(haystack: &String, needle: &String, from: Int) -> Int
fn vid_lines(text: &String) -> List<String>
fn vid_parse_uint(s: &String) -> Int
fn vid_parse_decimal_milli(s: &String) -> VidDecimal
fn vid_clamp_int(value: Int, low: Int, high: Int) -> Int
fn vid_session_new() -> VidSession
fn vid_play_state_name(state: Int) -> String
fn vid_session_reject(s: &mut VidSession) -> Int
fn vid_session_move(s: &mut VidSession, state: Int) -> Int
fn vid_session_open(s: &mut VidSession, is_live: Bool) -> Int
fn vid_session_prepared(s: &mut VidSession, duration_ms: Int) -> Int
fn vid_session_play(s: &mut VidSession) -> Int
fn vid_session_pause(s: &mut VidSession) -> Int
fn vid_session_buffering(s: &mut VidSession, start: Bool) -> Int
fn vid_session_seek_begin(s: &mut VidSession, position_ms: Int) -> Int
fn vid_session_seek_end(s: &mut VidSession) -> Int
fn vid_session_ended(s: &mut VidSession) -> Int
fn vid_session_stop(s: &mut VidSession) -> Int
fn vid_session_release(s: &mut VidSession) -> Int
fn vid_session_is_active(s: &VidSession) -> Bool
fn vid_buffer_new() -> VidBuffer
fn vid_buffer_add(b: &mut VidBuffer, start_ms: Int, end_ms: Int) -> Int
fn vid_buffer_ahead_ms(b: &VidBuffer, position_ms: Int) -> Int
fn vid_buffer_total_ms(b: &VidBuffer) -> Int
fn vid_buffer_discard_before(b: &mut VidBuffer, position_ms: Int) -> Unit
fn vid_buffer_health(ahead_ms: Int, target_ms: Int) -> Int
fn vid_stall_in_ms(ahead_ms: Int, download_kbps: Int, playback_kbps: Int) -> Int
fn vid_load_control_new(min_start_ms: Int, rebuffer_ms: Int, max_buffer_ms: Int) -> VidLoadControl
fn vid_should_start_playback(lc: &VidLoadControl, ahead_ms: Int, at_end: Bool) -> Bool
fn vid_should_keep_loading(lc: &VidLoadControl, ahead_ms: Int) -> Bool
fn vid_should_rebuffer(lc: &VidLoadControl, ahead_ms: Int, playing: Bool, at_end: Bool) -> Bool
fn vid_bandwidth_new(initial_kbps: Int) -> VidBandwidth
fn vid_bandwidth_sample(bw: &mut VidBandwidth, bytes: Int, elapsed_ms: Int) -> Int
fn vid_rendition_new(bitrate_kbps: Int, width: Int, height: Int, fps: Int, codec: Int) -> VidRendition
fn vid_ladder_problem(ladder: &List<VidRendition>) -> String
fn vid_abr_select(ladder: &List<VidRendition>, estimate_kbps: Int, safety_milli: Int, max_height: Int, max_bitrate_kbps: Int) -> Int
fn vid_abr_select_by_buffer(ladder: &List<VidRendition>, ahead_ms: Int, max_height: Int) -> Int
fn vid_abr_switch_decision(ladder: &List<VidRendition>, current: Int, target: Int, ahead_ms: Int, since_switch_ms: Int, min_dwell_ms: Int) -> Int
fn vid_standard_ladder(source_height: Int, codec: Int) -> List<VidRendition>
fn vid_quality_label(height: Int) -> String
fn vid_hls_attr(line: &String, key: &String) -> String
fn vid_hls_header_ok(line: &String) -> Bool
fn vid_hls_master_parse(text: &String) -> VidHlsMaster
fn vid_hls_ladder(master: &VidHlsMaster) -> List<VidRendition>
fn vid_hls_media_parse(text: &String) -> VidHlsMedia
fn vid_hls_segment_at(media: &VidHlsMedia, position_ms: Int) -> Int
fn vid_live_seekable_start(live_edge_ms: Int, window_ms: Int) -> Int
fn vid_live_catchup_speed_milli(behind_ms: Int, target_latency_ms: Int) -> Int
fn vid_xml_attr(tag: &String, name: &String) -> String
fn vid_parse_iso8601_duration_ms(s: &String) -> Int
fn vid_dash_parse(text: &String) -> VidDashManifest
fn vid_parse_cue_time(s: &String) -> Int
fn vid_cue_timing(line: &String) -> VidCue
fn vid_vtt_parse(text: &String) -> VidSubtitles
fn vid_srt_parse(text: &String) -> VidSubtitles
fn vid_cues_at(subs: &VidSubtitles, position_ms: Int) -> List<VidCue>
fn vid_next_cue(subs: &VidSubtitles, position_ms: Int) -> Int
fn vid_subtitles_problem(subs: &VidSubtitles, duration_ms: Int, allow_overlap: Bool) -> String
fn vid_subtitles_shift(subs: &VidSubtitles, offset_ms: Int) -> VidSubtitles
fn vid_format_vtt(subs: &VidSubtitles) -> String
fn vid_format_srt(subs: &VidSubtitles) -> String
fn vid_srt_time(ms: Int) -> String
fn vid_cue_chars_per_second(cue: &VidCue) -> Int
fn vid_track_new(kind: Int, language: &String, label: &String, is_default: Bool, is_forced: Bool, is_sdh: Bool, channels: Int, bitrate_kbps: Int) -> VidTrack
fn vid_language_matches(track_language: &String, preferred: &String) -> Bool
fn vid_select_track(tracks: &List<VidTrack>, kind: Int, preferred_language: &String, want_sdh: Bool) -> Int
fn vid_decision_name(decision: Int) -> String
fn vid_pip_decision(platform_supports: Bool, permission_granted: Bool, session_state: Int) -> Int
fn vid_pip_aspect_milli(width: Int, height: Int) -> Int
fn vid_background_decision(platform_supports: Bool, policy_allows: Bool, notification_shown: Bool, session_state: Int) -> Int
fn vid_background_action(pip_decision: Int, background_decision: Int, user_left_via_home: Bool) -> Int
fn vid_memory_pressure_max_buffer_ms(current_max_ms: Int, severe: Bool) -> Int
fn vid_drm_scheme_name(scheme: Int) -> String
fn vid_drm_decision(policy: &VidDrmPolicy, device_supports_scheme: Bool, device_level: Int, hdcp_active: Bool, requested_height: Int, now_ms: Int) -> Int
fn vid_drm_max_height(policy: &VidDrmPolicy, decision: Int) -> Int
fn vid_drm_should_renew(expires_at_ms: Int, now_ms: Int, lead_ms: Int) -> Bool
fn vid_queue_new() -> VidQueue
fn vid_queue_add(q: &mut VidQueue, id: &String, title: &String, duration_ms: Int) -> Int
fn vid_queue_total_duration_ms(q: &VidQueue) -> Int
fn vid_queue_set_shuffle(q: &mut VidQueue, enabled: Bool, seed: Int) -> Unit
fn vid_queue_order_position(q: &VidQueue) -> Int
fn vid_queue_next(q: &mut VidQueue, user_requested: Bool) -> Int
fn vid_queue_previous(q: &mut VidQueue, position_ms: Int) -> Int
fn vid_queue_remove(q: &mut VidQueue, index: Int) -> Int
fn vid_queue_move(q: &mut VidQueue, from: Int, to: Int) -> Int
fn vid_seek_resolve(keyframes: &List<Int>, target_ms: Int, mode: Int, duration_ms: Int) -> Int
fn vid_position_to_fraction_milli(position_ms: Int, duration_ms: Int) -> Int
fn vid_fraction_milli_to_position(fraction_milli: Int, duration_ms: Int) -> Int
fn vid_tap_seek_step_ms(consecutive_taps: Int) -> Int
fn vid_storyboard_plan(duration_ms: Int, interval_ms: Int, cols: Int, rows: Int, tile_width: Int, tile_height: Int) -> VidStoryboard
fn vid_storyboard_tile(plan: &VidStoryboard, position_ms: Int) -> VidTileRect
fn vid_skip_range_valid(range: &VidSkipRange, duration_ms: Int) -> Bool
fn vid_skip_range_at(ranges: &List<VidSkipRange>, position_ms: Int) -> Int
fn vid_ab_loop_target(a_ms: Int, b_ms: Int, position_ms: Int) -> Int
fn vid_error_name(kind: Int) -> String
fn vid_error_is_retryable(kind: Int) -> Bool
fn vid_retry_delay_ms(attempt: Int, base_ms: Int, cap_ms: Int, seed: Int) -> Int
fn vid_recovery_new(max_attempts: Int) -> VidRecovery
fn vid_session_error(s: &mut VidSession, rec: &mut VidRecovery, error_kind: Int) -> Int
fn vid_recovery_reset(rec: &mut VidRecovery) -> Unit
fn vid_stall_is_fatal(buffering_for_ms: Int, limit_ms: Int) -> Bool
fn vid_display_rect(video_w: Int, video_h: Int, view_w: Int, view_h: Int, fit: Int) -> VidRect
fn vid_effective_width(width: Int, height: Int, rotation_deg: Int) -> Int
fn vid_effective_height(width: Int, height: Int, rotation_deg: Int) -> Int
fn vid_rotation_is_valid(rotation_deg: Int) -> Bool
fn vid_download_decision(estimated_bytes: Int, free_bytes: Int, metered: Bool, allow_metered: Bool, expires_at_ms: Int, now_ms: Int) -> Int
fn vid_qoe_new() -> VidQoe
fn vid_qoe_rebuffer_ratio_milli(q: &VidQoe) -> Int
fn vid_qoe_dropped_ratio_milli(q: &VidQoe) -> Int
fn vid_qoe_is_healthy(q: &VidQoe) -> Bool
fn vid_hls_key_bad() -> VidHlsKey
fn vid_hls_key_parse(line: &String) -> VidHlsKey
fn vid_byterange_bad() -> VidByteRange
fn vid_hls_byterange_parse(line: &String) -> VidByteRange
fn vid_byterange_resolve(range: &VidByteRange, previous_end: Int) -> (Int, Int)
fn vid_days_from_civil(year: Int, month: Int, day: Int) -> Int
fn vid_pdt_number(text: &String, start: Int, count: Int) -> Int
fn vid_hls_program_date_time_ms(line: &String) -> Int
fn vid16_pad(value: Int, width: Int) -> String
fn vid16_dash_template_expand(template: &String, representation: &String, number: Int, bandwidth: Int, time: Int) -> String
fn vid17_timeline_valid( entries: &List<Vid17TimelineEntry>, period_duration: Int) -> Bool
fn vid17_timeline_entry_count( entries: &List<Vid17TimelineEntry>, period_duration: Int, index: Int) -> Int
fn vid17_timeline_segment_count( entries: &List<Vid17TimelineEntry>, period_duration: Int) -> Int
fn vid17_timeline_segment_start( entries: &List<Vid17TimelineEntry>, period_duration: Int, number: Int) -> Int
fn vid18_box_bad() -> Vid18Box
fn vid18_u32be(data: &String, at: Int) -> Int
fn vid18_box_header(data: &String, offset: Int) -> Vid18Box
fn vid18_timeline_index_at_time( entries: &List<Vid17TimelineEntry>, period_duration: Int, t: Int) -> Int
fn vid19_box_walk(data: &String) -> List<Int>
fn vid19_ftyp_brand_supported(data: &String, brand: &String) -> Bool
fn vid20_child_box_count(data: &String, parent_type: &String) -> Int
fn vid20_mvhd(data: &String) -> List<Int>
```
