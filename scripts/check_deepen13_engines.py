#!/usr/bin/env python3
"""Deepen wave 13 engines check: video + sensors.

Full-document standard: every requirement of both spec
documents for these two engines that is closable in this
environment is exercised here; the externally blocked rest
(real codec/decoder, DRM license servers, sensor hardware,
device tests) is enumerated in docs/deepen13-engines.md,
not claimed.

Independent Python references: heading via cross products,
quaternion slerp, trig, Magnus dew point, absolute humidity,
HRV (statistics), barometric altitude, fusion convergence.
"""
import math
import os
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = ROOT / "target" / "debug" / "yevc"

YEV_PROGRAM = r'''
import "std/video.yev";
import "std/sensors.yev";

struct Counter { passed: Int }
fn check(c: &mut Counter, cond: Bool, name: &String) -> Unit {
    if cond {
        c.passed = c.passed + 1;
    } else {
        println("FAIL: " + name);
    }
}
fn check_int(c: &mut Counter, got: Int, want: Int,
             name: &String) -> Unit {
    if got == want {
        c.passed = c.passed + 1;
    } else {
        println("FAIL: " + name + " got=" + to_string(got)
            + " want=" + to_string(want));
    }
}
fn check_str(c: &mut Counter, got: &String, want: &String,
             name: &String) -> Unit {
    if got == want {
        c.passed = c.passed + 1;
    } else {
        println("FAIL: " + name + " got=" + got
            + " want=" + want);
    }
}
fn near(a: Float, b: Float, eps: Float) -> Bool {
    var d = a - b;
    if d < 0.0 { d = 0.0 - d; }
    return d <= eps;
}
fn is_nan(x: Float) -> Bool { return x != x; }

fn video_defects(c: &mut Counter) -> Unit {
    // Multi-loop advance counts every loop crossed.
    var p = vid_player_new(1000, true);
    vid_player_play(&mut p);
    vid_seek(&mut p, 900);
    check_int(c, vid_advance(&mut p, 2500), 400, &"loop pos");
    check_int(c, p.ended_count, 3, &"loop ended count");
    // Absurd timecode fields refuse instead of overflowing.
    check_int(c, vid_parse_timecode(
        &"99999999999999999999:00:00"), 0 - 1,
        &"timecode overflow refused");
    check_int(c, vid_parse_timecode(&"01:02:03.004"), 3723004,
        &"timecode still parses");
    // Size estimates saturate instead of overflowing.
    let cfg = vid_config_new(1920, 1080, 30, 200000,
                             VID_CODEC_H264, VID_CONTAINER_MP4,
                             true);
    check(c, vid_estimated_bytes(&cfg, 1000000000000000) > 0,
          &"estimated bytes saturates");
    check(c, vid_max_duration_for_space(
        &cfg, 9000000000000000000) > 0, &"max duration saturates");
    check_int(c, vid_recommended_bitrate_kbps(
        100000, 100000, 30, VID_CODEC_H264), 0 - 1,
        &"recommended bitrate bounds");
    // Backwards clock on stop/tick/cancel is invalid, not
    // silently zero-duration.
    var r = vid_recorder_new(cfg, 0, 0);
    check_int(c, vid_start(&mut r, 1000, true, true,
                           100000000), VID_OK, &"rec start");
    check_int(c, vid_tick(&mut r, 0 - 5, 100), VID_INVALID,
              &"tick backwards invalid");
    check_int(c, vid_stop(&mut r, 500, VID_OK).outcome,
              VID_INVALID, &"stop backwards invalid");
    check_int(c, r.state, VID_STATE_RECORDING,
              &"still recording after invalid stop");
    check_int(c, vid_cancel(&mut r, 500), VID_INVALID,
              &"cancel backwards invalid");
    check_int(c, vid_stop(&mut r, 3000, VID_OK).duration_ms,
              2000, &"stop ok after invalid attempts");
    check_int(c, vid_frame_at(10000000000000000, 30), 0 - 1,
              &"frame_at bounds");
}

fn video_session_checks(c: &mut Counter) -> Unit {
    var s = vid_session_new();
    check_int(c, vid_session_play(&mut s), VID_NOT_READY,
              &"play idle refused");
    check_int(c, vid_session_open(&mut s, false), VID_OK,
              &"open");
    check_int(c, s.state, VID_PLAY_LOADING, &"loading");
    check_int(c, vid_session_prepared(&mut s, 0), VID_INVALID,
              &"vod zero duration invalid");
    check_int(c, vid_session_play(&mut s), VID_OK,
              &"autoplay intent");
    check_int(c, vid_session_prepared(&mut s, 60000), VID_OK,
              &"prepared");
    check_int(c, s.state, VID_PLAY_PLAYING, &"autoplay playing");
    check_int(c, vid_session_buffering(&mut s, true), VID_OK,
              &"buffering start");
    check_int(c, vid_session_pause(&mut s), VID_OK,
              &"pause in buffering");
    check_int(c, vid_session_buffering(&mut s, false),
              VID_NOT_READY, &"buffer end after pause refused");
    check_int(c, vid_session_play(&mut s), VID_OK, &"resume");
    check_int(c, vid_session_seek_begin(&mut s, 90000), VID_OK,
              &"seek clamps");
    check_int(c, s.position_ms, 60000, &"seek clamped pos");
    check_int(c, vid_session_seek_end(&mut s), VID_OK,
              &"seek end");
    check_int(c, s.state, VID_PLAY_ENDED, &"seek to end ended");
    check_int(c, vid_session_play(&mut s), VID_OK,
              &"replay from ended");
    check_int(c, s.position_ms, 0, &"replay rewinds");
    check_int(c, vid_session_ended(&mut s), VID_OK, &"ended");
    check_int(c, vid_session_release(&mut s), VID_OK,
              &"release");
    check_int(c, vid_session_open(&mut s, false), VID_NOT_READY,
              &"released is terminal");
    check(c, s.rejected >= 3, &"rejections counted");
    // Live: zero duration prepares, ended refused.
    var live = vid_session_new();
    vid_session_open(&mut live, true);
    vid_session_play(&mut live);
    check_int(c, vid_session_prepared(&mut live, 0), VID_OK,
              &"live prepared");
    check_int(c, vid_session_ended(&mut live), VID_NOT_READY,
              &"live cannot end");
    check_str(c, &vid_play_state_name(VID_PLAY_BUFFERING),
              &"buffering", &"state name");
}

fn video_buffer_abr_checks(c: &mut Counter) -> Unit {
    var b = vid_buffer_new();
    check_int(c, vid_buffer_add(&mut b, 0, 10000), VID_OK,
              &"buffer add");
    vid_buffer_add(&mut b, 20000, 30000);
    check_int(c, b.ranges.len(), 2, &"buffer two ranges");
    check_int(c, vid_buffer_ahead_ms(&b, 15000), 0,
              &"buffer gap ahead zero");
    vid_buffer_add(&mut b, 9000, 21000);
    check_int(c, b.ranges.len(), 1, &"buffer merged");
    check_int(c, vid_buffer_ahead_ms(&b, 5000), 25000,
              &"buffer ahead merged");
    check_int(c, vid_buffer_total_ms(&b), 30000,
              &"buffer total");
    check_int(c, vid_buffer_add(&mut b, 5000, 5000),
              VID_INVALID, &"buffer empty range invalid");
    vid_buffer_discard_before(&mut b, 12000);
    check_int(c, vid_buffer_ahead_ms(&b, 12000), 18000,
              &"buffer discard splits");
    check_int(c, vid_buffer_health(0, 30000), VID_BUFFER_EMPTY,
              &"health empty");
    check_int(c, vid_buffer_health(1000, 30000),
              VID_BUFFER_CRITICAL, &"health critical");
    check_int(c, vid_buffer_health(30000, 30000),
              VID_BUFFER_FULL, &"health full");
    check_int(c, vid_stall_in_ms(10000, 500, 1000), 20000,
              &"stall prediction");
    check_int(c, vid_stall_in_ms(10000, 1000, 1000), 0 - 1,
              &"stall never");
    check_int(c, vid_stall_in_ms(10000, 500, 0), 0 - 2,
              &"stall invalid");
    let lc = vid_load_control_new(2500, 5000, 30000);
    check(c, !vid_should_start_playback(&lc, 1000, false),
          &"load control waits");
    check(c, vid_should_start_playback(&lc, 2500, false),
          &"load control starts");
    check(c, vid_should_rebuffer(&lc, 1000, true, false),
          &"load control rebuffer");
    check(c, !vid_should_keep_loading(&lc, 30000),
          &"load control full");

    var bw = vid_bandwidth_new(0);
    check_int(c, vid_bandwidth_sample(&mut bw, 1000000, 1000),
              VID_OK, &"bandwidth sample");
    check_int(c, bw.estimate_kbps, 8000, &"bandwidth first");
    vid_bandwidth_sample(&mut bw, 500000, 1000);
    check_int(c, bw.estimate_kbps, 7000, &"bandwidth ewma");
    check_int(c, vid_bandwidth_sample(&mut bw, 0, 1000),
              VID_INVALID, &"bandwidth invalid sample");

    let ladder: List<VidRendition> = [
        vid_rendition_new(400, 640, 360, 30, VID_CODEC_H264),
        vid_rendition_new(800, 854, 480, 30, VID_CODEC_H264),
        vid_rendition_new(1500, 1280, 720, 30, VID_CODEC_H264),
        vid_rendition_new(3000, 1920, 1080, 30, VID_CODEC_H264),
        vid_rendition_new(6000, 3840, 2160, 30, VID_CODEC_H264)
    ];
    check_str(c, &vid_ladder_problem(&ladder), &"",
              &"ladder valid");
    // 2000 kbps estimate, 80% safety -> 1600 budget -> 720p.
    check_int(c, vid_abr_select(&ladder, 2000, 800, 0, 0), 2,
              &"abr select");
    check_int(c, vid_abr_select(&ladder, 20000, 800, 720, 0), 2,
              &"abr height cap");
    check_int(c, vid_abr_select(&ladder, 20000, 800, 0, 1000), 1,
              &"abr bitrate cap");
    check_int(c, vid_abr_select(&ladder, 100, 800, 0, 0), 0,
              &"abr floor");
    check_int(c, vid_abr_select_by_buffer(&ladder, 30000, 0), 4,
              &"abr buffer deep");
    check_int(c, vid_abr_select_by_buffer(&ladder, 0, 0), 0,
              &"abr buffer empty");
    check_int(c, vid_abr_switch_decision(
        &ladder, 2, 3, 20000, 1000, 10000), 2,
        &"abr dwell blocks upgrade");
    check_int(c, vid_abr_switch_decision(
        &ladder, 2, 3, 20000, 20000, 10000), 3,
        &"abr upgrade after dwell");
    check_int(c, vid_abr_switch_decision(
        &ladder, 3, 1, 0, 0, 10000), 1,
        &"abr downgrade immediate");
    check_int(c, vid_abr_switch_decision(
        &ladder, 1, 3, 1000, 20000, 10000), 1,
        &"abr shallow buffer blocks upgrade");
    let standard = vid_standard_ladder(1080, VID_CODEC_H264);
    check_int(c, standard.len(), 6, &"standard ladder rungs");
    check_int(c, standard[5].height, 1080,
              &"standard ladder top");
    check_str(c, &vid_quality_label(720), &"720p",
              &"quality label");
    let bad_ladder: List<VidRendition> = [
        vid_rendition_new(800, 640, 360, 30, VID_CODEC_H264),
        vid_rendition_new(400, 640, 360, 30, VID_CODEC_H264)
    ];
    check(c, vid_ladder_problem(&bad_ladder).len() > 0,
          &"ladder unsorted refused");
    check_int(c, vid_abr_select(&bad_ladder, 2000, 800, 0, 0),
              0 - 1, &"abr bad ladder");
}

fn video_manifest_checks(c: &mut Counter) -> Unit {
    let master_text = "#EXTM3U\n#EXT-X-VERSION:6\n"
        + "#EXT-X-STREAM-INF:BANDWIDTH=2500000,"
        + "AVERAGE-BANDWIDTH=2000000,RESOLUTION=1280x720,"
        + "CODECS=\"avc1.64001f,mp4a.40.2\",AUDIO=\"aud\","
        + "SUBTITLES=\"subs\"\nhi.m3u8\n"
        + "#EXT-X-STREAM-INF:BANDWIDTH=800000,"
        + "RESOLUTION=640x360\nlow.m3u8\n";
    let master = vid_hls_master_parse(&master_text);
    check(c, master.ok, &"hls master ok");
    check_int(c, master.version, 6, &"hls version");
    check_int(c, master.variants.len(), 2, &"hls variants");
    check_int(c, master.variants[0].bitrate_kbps, 2500,
              &"hls bandwidth not average");
    check_str(c, &master.variants[0].codecs,
              &"avc1.64001f,mp4a.40.2", &"hls codecs quoted");
    check_str(c, &master.variants[0].audio_group, &"aud",
              &"hls audio group");
    let ladder = vid_hls_ladder(&master);
    check_int(c, ladder.len(), 2, &"hls ladder");
    check_int(c, ladder[0].bitrate_kbps, 800,
              &"hls ladder sorted");
    check(c, !vid_hls_master_parse(&"not a playlist").ok,
          &"hls master garbage refused");
    check(c, !vid_hls_master_parse(
        &"#EXTM3U\n#EXT-X-STREAM-INF:RESOLUTION=640x360\nx.m3u8\n").ok,
        &"hls variant without bandwidth refused");

    let media_text = "#EXTM3U\n#EXT-X-TARGETDURATION:6\n"
        + "#EXT-X-MEDIA-SEQUENCE:42\n"
        + "#EXT-X-KEY:METHOD=AES-128,URI=\"key.bin\"\n"
        + "#EXT-X-MAP:URI=\"init.mp4\"\n"
        + "#EXTINF:6.0,\nseg42.ts\n"
        + "#EXT-X-DISCONTINUITY\n"
        + "#EXTINF:6.0,\nseg43.ts\n"
        + "#EXTINF:4.5,\nseg44.ts\n"
        + "#EXT-X-ENDLIST\n";
    let media = vid_hls_media_parse(&media_text);
    check(c, media.ok, &"hls media ok");
    check_int(c, media.segments.len(), 3, &"hls segments");
    check_int(c, media.total_duration_ms, 16500,
              &"hls total duration");
    check_int(c, media.segments[0].sequence, 42,
              &"hls sequence");
    check(c, media.segments[1].discontinuity,
          &"hls discontinuity");
    check(c, !media.is_live, &"hls vod");
    check(c, media.encrypted, &"hls encrypted");
    check(c, media.has_init_segment, &"hls init segment");
    check_int(c, vid_hls_segment_at(&media, 7000), 1,
              &"hls segment at");
    check_int(c, vid_hls_segment_at(&media, 16500), 0 - 1,
              &"hls segment past end");
    let live_media = vid_hls_media_parse(
        &"#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXTINF:4,\na.ts\n");
    check(c, live_media.ok && live_media.is_live,
          &"hls live");
    check(c, !vid_hls_media_parse(
        &"#EXTM3U\norphan.ts\n").ok,
        &"hls segment without extinf refused");
    check_int(c, vid_live_seekable_start(100000, 30000), 70000,
              &"live dvr start");
    check_int(c, vid_live_catchup_speed_milli(45000, 10000),
              1250, &"live catchup fast");
    check_int(c, vid_live_catchup_speed_milli(10000, 10000),
              1000, &"live catchup normal");

    let dash_text = "<MPD type=\"static\" "
        + "mediaPresentationDuration=\"PT1H2M3.5S\">"
        + "<Period><AdaptationSet mimeType=\"video/mp4\">"
        + "<SegmentTemplate timescale=\"1000\" duration=\"2000\"/>"
        + "<Representation id=\"v1\" bandwidth=\"800000\" "
        + "width=\"640\" height=\"360\" codecs=\"avc1.4d401f\"/>"
        + "<Representation id=\"v2\" bandwidth=\"2500000\" "
        + "width=\"1280\" height=\"720\" codecs=\"avc1.64001f\"/>"
        + "</AdaptationSet></Period></MPD>";
    let dash = vid_dash_parse(&dash_text);
    check(c, dash.ok, &"dash ok");
    check_int(c, dash.duration_ms, 3723500, &"dash duration");
    check_int(c, dash.segment_duration_ms, 2000,
              &"dash segment duration");
    check_int(c, dash.representations.len(), 2,
              &"dash representations");
    check_str(c, &dash.representations[1].id, &"v2",
              &"dash representation id");
    check(c, !dash.is_live, &"dash vod");
    check(c, !vid_dash_parse(&"<html></html>").ok,
          &"dash garbage refused");
    check_int(c, vid_parse_iso8601_duration_ms(&"PT90S"), 90000,
              &"iso8601 seconds");
    check_int(c, vid_parse_iso8601_duration_ms(&"P1D"), 0 - 1,
              &"iso8601 days refused honestly");
}

fn video_subtitle_checks(c: &mut Counter) -> Unit {
    let subs_text = "WEBVTT - title\n\nNOTE a comment\nmore note\n\n"
        + "intro\n00:00:01.000 --> 00:00:03.500\nHello world\n"
        + "second line\n\n"
        + "00:00:03.000 --> 00:00:05.000 align:center\n"
        + "Overlapping\n\n"
        + "00:01:00.000 --> 00:01:02.000\nLater\n";
    let subs = vid_vtt_parse(&subs_text);
    check(c, subs.ok, &"vtt ok");
    check_int(c, subs.cues.len(), 3, &"vtt cues");
    check_str(c, &subs.cues[0].id, &"intro", &"vtt cue id");
    check_int(c, vid_cues_at(&subs, 3200).len(), 2,
              &"vtt overlap active");
    check_int(c, vid_cues_at(&subs, 10000).len(), 0,
              &"vtt gap");
    check_int(c, vid_next_cue(&subs, 5000), 2, &"vtt next cue");
    check_str(c, &vid_subtitles_problem(&subs, 120000, true),
              &"", &"vtt valid overlap allowed");
    check(c, vid_subtitles_problem(&subs, 120000, false).len() > 0,
          &"vtt overlap refused when strict");
    check(c, vid_subtitles_problem(&subs, 30000, true).len() > 0,
          &"vtt past media refused");
    check(c, !vid_vtt_parse(&"no header\n").ok,
          &"vtt header required");
    check(c, !vid_vtt_parse(
        &"WEBVTT\n\n00:00:05.000 --> 00:00:05.000\nZero\n").ok,
        &"vtt zero cue refused");
    let shifted = vid_subtitles_shift(&subs, 0 - 2000);
    check_int(c, shifted.cues[0].start_ms, 0,
              &"subtitle shift clamps");
    check_int(c, shifted.cues[0].end_ms, 1500,
              &"subtitle shift end");
    let srt_text = vid_format_srt(&subs);
    check(c, srt_text.contains(&"00:00:01,000 --> 00:00:03,500"),
          &"srt format");
    let roundtrip = vid_srt_parse(&srt_text);
    check(c, roundtrip.ok, &"srt roundtrip ok");
    check_int(c, roundtrip.cues.len(), 3, &"srt roundtrip cues");
    check_int(c, roundtrip.cues[2].start_ms, 60000,
              &"srt roundtrip timing");
    let vtt_roundtrip = vid_vtt_parse(&vid_format_vtt(&subs));
    check(c, vtt_roundtrip.ok
        && vtt_roundtrip.cues.len() == 3, &"vtt roundtrip");
    check_int(c, vid_cue_chars_per_second(&subs.cues[2]),
              2, &"cue chars per second");

    let tracks: List<VidTrack> = [
        vid_track_new(VID_TRACK_AUDIO, &"en", &"English",
                      true, false, false, 2, 128),
        vid_track_new(VID_TRACK_AUDIO, &"ar-EG", &"Arabic",
                      false, false, false, 2, 128),
        vid_track_new(VID_TRACK_SUBTITLE, &"ar", &"Arabic subs",
                      false, false, false, 0, 0),
        vid_track_new(VID_TRACK_SUBTITLE, &"ar", &"Arabic SDH",
                      false, false, true, 0, 0),
        vid_track_new(VID_TRACK_SUBTITLE, &"en", &"Forced",
                      false, true, false, 0, 0)
    ];
    check_int(c, vid_select_track(
        &tracks, VID_TRACK_AUDIO, &"ar", false), 1,
        &"track language primary match");
    check_int(c, vid_select_track(
        &tracks, VID_TRACK_AUDIO, &"fr", false), 0,
        &"track default fallback");
    check_int(c, vid_select_track(
        &tracks, VID_TRACK_SUBTITLE, &"ar", true), 3,
        &"track sdh preferred");
    check_int(c, vid_select_track(
        &tracks, VID_TRACK_SUBTITLE, &"ar", false), 2,
        &"track plain subtitle");
    check_int(c, vid_select_track(
        &tracks, VID_TRACK_SUBTITLE, &"fr", false), 4,
        &"track forced fallback");
    check(c, vid_language_matches(&"ar-EG", &"ar"),
          &"language match");
    check(c, !vid_language_matches(&"ar", &"en"),
          &"language mismatch");
}

fn video_decision_checks(c: &mut Counter) -> Unit {
    check_int(c, vid_pip_decision(true, true, VID_PLAY_PLAYING),
              VID_DECISION_ALLOW, &"pip allow");
    check_int(c, vid_pip_decision(false, true, VID_PLAY_PLAYING),
              VID_DECISION_DENY_UNSUPPORTED, &"pip unsupported");
    check_int(c, vid_pip_decision(true, false, VID_PLAY_PLAYING),
              VID_DECISION_DENY_PERMISSION, &"pip permission");
    check_int(c, vid_pip_decision(true, true, VID_PLAY_IDLE),
              VID_DECISION_DENY_NOT_PLAYING, &"pip idle denied");
    check_int(c, vid_pip_aspect_milli(1920, 1080), 1777,
              &"pip aspect");
    check_int(c, vid_pip_aspect_milli(100, 1000), 418,
              &"pip aspect clamped low");
    check_int(c, vid_pip_aspect_milli(4000, 100), 2390,
              &"pip aspect clamped high");
    check_int(c, vid_background_decision(
        true, true, false, VID_PLAY_PLAYING),
        VID_DECISION_DENY_PERMISSION,
        &"background needs notification");
    check_int(c, vid_background_decision(
        true, false, true, VID_PLAY_PLAYING),
        VID_DECISION_DENY_POLICY, &"background policy");
    check_int(c, vid_background_action(
        VID_DECISION_ALLOW, VID_DECISION_ALLOW, true),
        VID_LIFECYCLE_ENTER_PIP, &"home enters pip");
    check_int(c, vid_background_action(
        VID_DECISION_DENY_UNSUPPORTED, VID_DECISION_ALLOW,
        true), VID_LIFECYCLE_KEEP_PLAYING,
        &"background keeps playing");
    check_int(c, vid_background_action(
        VID_DECISION_DENY_UNSUPPORTED,
        VID_DECISION_DENY_POLICY, true), VID_LIFECYCLE_PAUSE,
        &"background pauses");
    check_int(c, vid_memory_pressure_max_buffer_ms(30000, true),
              7500, &"memory pressure severe");
    check_int(c, vid_memory_pressure_max_buffer_ms(30000, false),
              15000, &"memory pressure mild");

    let policy = VidDrmPolicy {
        scheme: VID_DRM_WIDEVINE,
        min_level: VID_DRM_LEVEL_HARDWARE,
        requires_hdcp: true, max_height_software: 480,
        license_expires_at_ms: 0
    };
    check_int(c, vid_drm_decision(&policy, true,
        VID_DRM_LEVEL_HARDWARE, true, 1080, 0), VID_DRM_PLAY,
        &"drm hardware plays");
    check_int(c, vid_drm_decision(&policy, true,
        VID_DRM_LEVEL_SOFTWARE, true, 1080, 0),
        VID_DRM_PLAY_DOWNGRADED, &"drm software downgraded");
    check_int(c, vid_drm_max_height(&policy,
        VID_DRM_PLAY_DOWNGRADED), 480, &"drm height cap");
    check_int(c, vid_drm_decision(&policy, true,
        VID_DRM_LEVEL_SOFTWARE, true, 360, 0), VID_DRM_PLAY,
        &"drm software sd plays");
    check_int(c, vid_drm_decision(&policy, false,
        VID_DRM_LEVEL_HARDWARE, true, 1080, 0),
        VID_DRM_DENY_NO_SCHEME, &"drm no scheme");
    check_int(c, vid_drm_decision(&policy, true,
        VID_DRM_LEVEL_HARDWARE, false, 1080, 0),
        VID_DRM_DENY_HDCP, &"drm hdcp required");
    let expiring = VidDrmPolicy {
        scheme: VID_DRM_FAIRPLAY, min_level: 1,
        requires_hdcp: false, max_height_software: 0,
        license_expires_at_ms: 10000
    };
    check_int(c, vid_drm_decision(&expiring, true, 2, true,
        720, 20000), VID_DRM_DENY_LICENSE_EXPIRED,
        &"drm license expired");
    check(c, vid_drm_should_renew(10000, 9000, 2000),
          &"drm renew window");
    check(c, !vid_drm_should_renew(10000, 1000, 2000),
          &"drm renew not yet");
    check_str(c, &vid_drm_scheme_name(VID_DRM_WIDEVINE),
              &"widevine", &"drm name");

    check_int(c, vid_download_decision(
        1000, 2000, true, false, 0, 0),
        VID_DOWNLOAD_DENY_METERED, &"download metered");
    check_int(c, vid_download_decision(
        3000, 2000, false, false, 0, 0),
        VID_DOWNLOAD_DENY_SPACE, &"download space");
    check_int(c, vid_download_decision(
        1000, 2000, false, false, 5000, 6000),
        VID_DOWNLOAD_DENY_EXPIRED, &"download expired");
    check_int(c, vid_download_decision(
        1000, 2000, false, false, 0, 0),
        VID_DOWNLOAD_ALLOW, &"download allow");
}

fn video_queue_trickplay_checks(c: &mut Counter) -> Unit {
    var q = vid_queue_new();
    check_int(c, vid_queue_add(&mut q, &"a", &"A", 60000),
              VID_OK, &"queue add");
    vid_queue_add(&mut q, &"b", &"B", 30000);
    vid_queue_add(&mut q, &"c", &"C", 45000);
    check_int(c, vid_queue_add(&mut q, &"a", &"dup", 1),
              VID_INVALID, &"queue duplicate refused");
    check_int(c, vid_queue_total_duration_ms(&q), 135000,
              &"queue total");
    check_int(c, vid_queue_next(&mut q, false), 1,
              &"queue next");
    check_int(c, vid_queue_previous(&mut q, 1000), 0,
              &"queue previous");
    vid_queue_next(&mut q, false);
    check_int(c, vid_queue_previous(&mut q, 10000), 1,
              &"queue previous restarts item");
    q.current = 2;
    check_int(c, vid_queue_next(&mut q, false), 0 - 1,
              &"queue ends repeat off");
    q.repeat_mode = VID_REPEAT_ALL;
    check_int(c, vid_queue_next(&mut q, false), 0,
              &"queue repeat all wraps");
    q.repeat_mode = VID_REPEAT_ONE;
    check_int(c, vid_queue_next(&mut q, false), 0,
              &"queue repeat one stays");
    check_int(c, vid_queue_next(&mut q, true), 1,
              &"queue repeat one user skips");
    q.repeat_mode = VID_REPEAT_OFF;
    vid_queue_set_shuffle(&mut q, true, 42);
    check_int(c, q.shuffle_order.len(), 3, &"shuffle size");
    check_int(c, q.shuffle_order[0], q.current,
              &"shuffle current first");
    var seen_sum = q.shuffle_order[0] + q.shuffle_order[1]
        + q.shuffle_order[2];
    check_int(c, seen_sum, 3, &"shuffle is permutation");
    vid_queue_set_shuffle(&mut q, false, 0);
    check_int(c, vid_queue_move(&mut q, 0, 2), VID_OK,
              &"queue move");
    check_str(c, &q.items[2].id, &"a", &"queue moved item");
    check_int(c, vid_queue_remove(&mut q, 2), VID_OK,
              &"queue remove");
    check_int(c, q.items.len(), 2, &"queue shrunk");

    let keyframes: List<Int> = [0, 10000, 20000, 30000];
    check_int(c, vid_seek_resolve(&keyframes, 17000,
        VID_SEEK_KEYFRAME_BEFORE, 40000), 10000,
        &"seek keyframe before");
    check_int(c, vid_seek_resolve(&keyframes, 17000,
        VID_SEEK_KEYFRAME_NEAREST, 40000), 20000,
        &"seek keyframe nearest");
    check_int(c, vid_seek_resolve(&keyframes, 17000,
        VID_SEEK_EXACT, 40000), 17000, &"seek exact");
    check_int(c, vid_seek_resolve(&keyframes, 99999,
        VID_SEEK_EXACT, 40000), 40000, &"seek clamp duration");
    check_int(c, vid_position_to_fraction_milli(30000, 60000),
              500, &"seek fraction");
    check_int(c, vid_fraction_milli_to_position(250, 60000),
              15000, &"seek fraction inverse");
    check_int(c, vid_tap_seek_step_ms(1), 10000, &"tap seek 1");
    check_int(c, vid_tap_seek_step_ms(5), 30000, &"tap seek cap");

    let plan = vid_storyboard_plan(600000, 10000, 5, 4, 160, 90);
    check_int(c, plan.count, 60, &"storyboard count");
    let tile = vid_storyboard_tile(&plan, 125000);
    check_int(c, tile.index, 12, &"storyboard index");
    check_int(c, tile.x, 320, &"storyboard x");
    check_int(c, tile.y, 180, &"storyboard y");
    let tile2 = vid_storyboard_tile(&plan, 590000);
    check_int(c, tile2.sheet, 2, &"storyboard sheet");
    check_int(c, vid_storyboard_tile(&plan, 999999).index, 59,
              &"storyboard clamp");

    let ranges: List<VidSkipRange> = [
        VidSkipRange { start_ms: 0, end_ms: 90000,
                       kind: VID_SKIP_INTRO },
        VidSkipRange { start_ms: 540000, end_ms: 600000,
                       kind: VID_SKIP_CREDITS }
    ];
    check(c, vid_skip_range_valid(&ranges[0], 600000),
          &"skip range valid");
    check_int(c, vid_skip_range_at(&ranges, 30000), 0,
              &"skip intro offered");
    check_int(c, vid_skip_range_at(&ranges, 300000), 0 - 1,
              &"skip none mid");
    check_int(c, vid_ab_loop_target(10000, 20000, 20000), 10000,
              &"ab loop jumps");
    check_int(c, vid_ab_loop_target(10000, 20000, 15000), 15000,
              &"ab loop inside");

    let contain = vid_display_rect(1920, 1080, 1000, 1000,
                                   VID_FIT_CONTAIN);
    check_int(c, contain.width, 1000, &"contain width");
    check_int(c, contain.height, 562, &"contain height");
    check_int(c, contain.y, 219, &"contain y");
    let cover = vid_display_rect(1920, 1080, 1000, 1000,
                                 VID_FIT_COVER);
    check_int(c, cover.height, 1000, &"cover height");
    check_int(c, cover.width, 1777, &"cover width");
    check_int(c, vid_effective_width(1920, 1080, 90), 1080,
              &"rotation swaps width");
    check(c, vid_rotation_is_valid(270), &"rotation valid");
    check(c, !vid_rotation_is_valid(45), &"rotation invalid");
}

fn video_recovery_checks(c: &mut Counter) -> Unit {
    check(c, vid_error_is_retryable(VID_ERROR_NETWORK),
          &"network retryable");
    check(c, !vid_error_is_retryable(VID_ERROR_DRM),
          &"drm not retryable");
    check(c, !vid_error_is_retryable(VID_ERROR_SOURCE),
          &"source not retryable");
    check_int(c, vid_retry_delay_ms(0, 1000, 8000, 0), 1000,
              &"backoff base");
    check(c, vid_retry_delay_ms(1, 1000, 8000, 0) >= 2000
        && vid_retry_delay_ms(1, 1000, 8000, 0) <= 2500,
        &"backoff doubles with jitter");
    check(c, vid_retry_delay_ms(10, 1000, 8000, 7) >= 8000
        && vid_retry_delay_ms(10, 1000, 8000, 7) <= 10000,
        &"backoff capped");
    check_int(c, vid_retry_delay_ms(0 - 1, 1000, 8000, 0), 0 - 1,
              &"backoff invalid");

    var s = vid_session_new();
    vid_session_open(&mut s, false);
    vid_session_play(&mut s);
    vid_session_prepared(&mut s, 60000);
    s.position_ms = 30000;
    var rec = vid_recovery_new(3);
    check_int(c, vid_session_error(&mut s, &mut rec,
        VID_ERROR_NETWORK), VID_RECOVER_RETRY,
        &"recovery first retry");
    check_int(c, rec.resume_position_ms, 30000,
              &"recovery resume position");
    check_int(c, s.state, VID_PLAY_ERROR, &"session error state");
    check_int(c, vid_session_error(&mut s, &mut rec,
        VID_ERROR_NETWORK), VID_RECOVER_RETRY_DOWNGRADED,
        &"recovery downgrades");
    check_int(c, vid_session_error(&mut s, &mut rec,
        VID_ERROR_DECODER), VID_RECOVER_RETRY_DOWNGRADED,
        &"recovery decoder downgrades");
    check_int(c, vid_session_error(&mut s, &mut rec,
        VID_ERROR_NETWORK), VID_RECOVER_GIVE_UP,
        &"recovery exhausted");
    vid_recovery_reset(&mut rec);
    check_int(c, rec.attempts, 0, &"recovery reset");
    check_int(c, vid_session_error(&mut s, &mut rec,
        VID_ERROR_DRM), VID_RECOVER_GIVE_UP,
        &"recovery drm gives up");
    check(c, vid_stall_is_fatal(30000, 30000), &"stall fatal");
    check(c, !vid_stall_is_fatal(1000, 30000), &"stall not yet");

    var qoe = vid_qoe_new();
    qoe.startup_ms = 800;
    qoe.watch_ms = 600000;
    qoe.rebuffer_ms = 3000;
    qoe.dropped_frames = 10;
    qoe.total_frames = 18000;
    check_int(c, vid_qoe_rebuffer_ratio_milli(&qoe), 4,
              &"qoe rebuffer ratio");
    check(c, vid_qoe_is_healthy(&qoe), &"qoe healthy");
    qoe.rebuffer_ms = 60000;
    check(c, !vid_qoe_is_healthy(&qoe), &"qoe unhealthy");
}

fn sensors_defects(c: &mut Counter) -> Unit {
    check(c, sens_is_inf(sens_ln(1.0 / 0.0)), &"ln inf");
    check(c, sens_is_inf(sens_exp(1000.0)), &"exp huge inf");
    check(c, sens_exp(0.0 - 1000.0) == 0.0, &"exp tiny zero");
    check(c, sens_is_inf(sens_pow(0.0, 0.0 - 1.0)),
          &"pow zero negative inf");
    check(c, sens_pow(5.0, 0.0) == 1.0, &"pow zero exponent");
    let zero = sens_reading_new(1, 0.0, 0.0, 0.0, 0, 3);
    check(c, is_nan(sens_pitch_deg(&zero)), &"pitch zero nan");
    check(c, is_nan(sens_roll_deg(&zero)), &"roll zero nan");
    var shake = sens_shake_detector_new(0.0 - 5.0, 1000, 1);
    check(c, !sens_shake_update(&mut shake,
        &sens_reading_new(1, 0.0, 0.0, 9.80665, 0, 3)),
        &"shake negative threshold inert");
    // NaN must not poison filter state.
    var lp = sens_lowpass_new(500);
    sens_lowpass_apply(&mut lp,
        &sens_reading_new(1, 0.0, 0.0, 9.80665, 0, 3));
    sens_lowpass_apply(&mut lp,
        &sens_reading_new(1, 0.0 / 0.0, 0.0, 0.0, 20, 3));
    let after = sens_lowpass_apply(&mut lp,
        &sens_reading_new(1, 0.0, 0.0, 9.80665, 40, 3));
    check(c, near(after.z, 9.80665, 0.001),
          &"lowpass survives nan");
    var ma = sens_moving_average_new(2);
    sens_moving_average_apply(&mut ma,
        &sens_reading_new(1, 2.0, 0.0, 0.0, 0, 3));
    sens_moving_average_apply(&mut ma,
        &sens_reading_new(1, 0.0 / 0.0, 0.0, 0.0, 20, 3));
    let avg = sens_moving_average_apply(&mut ma,
        &sens_reading_new(1, 4.0, 0.0, 0.0, 40, 3));
    check(c, near(avg.x, 3.0, 0.001), &"moving avg survives nan");
    check(c, is_nan(sens_median_of(&[1.0, 0.0 / 0.0, 3.0])),
          &"median nan honest");
    check(c, !sens_is_outlier(&[1.0, 2.0, 3.0], 100.0, 0),
          &"outlier k zero inert");
    check(c, is_nan(sens_complementary_pitch(
        0.0 / 0.0, 1.0, 2.0, 100, 500)),
        &"complementary nan honest");
    // Registry rejects resolution beyond range.
    let bad = sens_info_new(SENS_TYPE_ACCELEROMETER, &"accel",
                            true, 10.0, 20.0, 5, 100);
    check(c, !sens_info_is_valid(&bad),
          &"resolution beyond range invalid");
    let step_det = sens_info_new(SENS_TYPE_STEP_DETECTOR,
                                 &"steps", true, 1.0, 1.0, 0, 10);
    check(c, sens_info_is_valid(&step_det),
          &"new sensor type valid");
    check_str(c, &sens_type_name(SENS_TYPE_SIGNIFICANT_MOTION),
              &"significant-motion", &"new type name");
    check(c, sens_requires_permission(SENS_TYPE_STEP_DETECTOR),
          &"step detector permission");
    check(c, sens_is_scalar(SENS_TYPE_TILT_DETECTOR),
          &"tilt detector scalar");
}

fn sensors_orientation_checks(c: &mut Counter) -> Unit {
    let flat = sens_reading_new(1, 0.0, 0.0, 9.80665, 0, 3);
    let mag_n = sens_reading_new(3, 0.0, 20.0, 0.0 - 40.0, 0, 3);
    let mag_e = sens_reading_new(3, 0.0 - 20.0, 0.0,
                                 0.0 - 40.0, 0, 3);
    let mag_s = sens_reading_new(3, 0.0, 0.0 - 20.0,
                                 0.0 - 40.0, 0, 3);
    let mag_w = sens_reading_new(3, 20.0, 0.0, 0.0 - 40.0, 0, 3);
    check(c, near(sens_heading_deg(&flat, &mag_n), 0.0, 0.01),
          &"heading north");
    check(c, near(sens_heading_deg(&flat, &mag_e), 90.0, 0.01),
          &"heading east");
    check(c, near(sens_heading_deg(&flat, &mag_s), 180.0, 0.01),
          &"heading south");
    check(c, near(sens_heading_deg(&flat, &mag_w), 270.0, 0.01),
          &"heading west");
    check(c, is_nan(sens_heading_deg(
        &sens_reading_new(1, 0.0, 0.0, 0.0, 0, 3), &mag_n)),
        &"heading free fall nan");
    check(c, near(sens_true_heading_deg(350.0, 20.0), 10.0,
                  0.001), &"true heading declination");
    check(c, near(sens_magnetic_inclination_deg(&flat, &mag_n),
                  63.435, 0.01), &"inclination");
    check_str(c, &sens_cardinal_name(45.0), &"NE", &"cardinal");
    check_str(c, &sens_cardinal_name(359.0), &"N",
              &"cardinal wrap");
    check(c, near(sens_heading_mean_deg(&[350.0, 10.0]), 0.0,
                  0.01), &"heading circular mean");
    let orientation = sens_orientation(&flat, &mag_e);
    check(c, orientation.ok, &"orientation ok");
    check(c, near(orientation.azimuth_deg, 90.0, 0.01),
          &"orientation azimuth");
    check(c, near(orientation.pitch_deg, 0.0, 0.01),
          &"orientation pitch flat");
    check(c, near(sens_remap_azimuth_deg(90.0, 90), 0.0, 0.001),
          &"remap landscape");
    check(c, is_nan(sens_remap_azimuth_deg(90.0, 45)),
          &"remap invalid rotation");

    // Quaternion algebra.
    let yaw90 = sens_quat_from_axis_angle(
        &sens_vec(0.0, 0.0, 1.0), 90.0);
    let rotated = sens_quat_rotate(&yaw90,
                                   &sens_vec(1.0, 0.0, 0.0));
    check(c, near(rotated.x, 0.0, 0.001)
        && near(rotated.y, 1.0, 0.001), &"quat rotate yaw");
    let half = sens_quat_slerp(&sens_quat_identity(), &yaw90,
                               500);
    let half_orientation = sens_quat_to_orientation(&half);
    check(c, near(half_orientation.azimuth_deg, 45.0, 0.01),
          &"slerp halfway");
    check(c, near(sens_quat_angle_between_deg(
        &sens_quat_identity(), &yaw90), 90.0, 0.01),
        &"quat angle between");
    let from_rv = sens_quat_from_rotation_vector(
        &sens_reading_new(11, 0.0, 0.0, 0.70710678, 0, 3));
    check(c, near(sens_quat_angle_between_deg(
        &sens_quat_identity(), &from_rv), 90.0, 0.01),
        &"rotation vector to quat");
    check(c, !sens_quat_is_valid(&sens_quat_from_rotation_vector(
        &sens_reading_new(11, 2.0, 0.0, 0.0, 0, 3))),
        &"rotation vector invalid");
    // Gyro integration: 90 deg/s about z for one second.
    var q = sens_quat_identity();
    let gyro = sens_reading_new(2, 0.0, 0.0, 1.5707963, 0, 3);
    var i = 0;
    while i < 10 {
        q = sens_gyro_integrate(&q, &gyro, 100);
        i = i + 1;
    }
    check(c, near(sens_quat_to_orientation(&q).azimuth_deg,
                  90.0, 1.0), &"gyro integration yaw");
    // Vector math.
    check(c, near(sens_vec_angle_deg(&sens_vec(1.0, 0.0, 0.0),
        &sens_vec(0.0, 1.0, 0.0)), 90.0, 0.01),
        &"vector angle");
    let cross = sens_vec_cross(&sens_vec(1.0, 0.0, 0.0),
                               &sens_vec(0.0, 1.0, 0.0));
    check(c, near(cross.z, 1.0, 0.001), &"cross product");
    check(c, near(sens_sin(1.0), 0.84147098, 0.0001),
          &"sin value");
    check(c, near(sens_cos(1.0), 0.54030231, 0.0001),
          &"cos value");
    check(c, is_nan(sens_sin(1.0 / 0.0)), &"sin inf nan");
}

fn sensors_fusion_calibration_checks(c: &mut Counter) -> Unit {
    // Mahony converges to the accelerometer pitch.
    var fusion = sens_fusion_new(2000, 50);
    let still_gyro = sens_reading_new(2, 0.0, 0.0, 0.0, 0, 3);
    let tilted = sens_reading_new(1, 0.0 - 4.903325, 0.0,
                                  8.492819, 0, 3);
    var i = 0;
    while i < 500 {
        sens_fusion_update(&mut fusion, &still_gyro, &tilted, 10);
        i = i + 1;
    }
    let fused = sens_fusion_orientation(&fusion);
    check(c, near(fused.pitch_deg, 30.0, 1.0),
          &"fusion converges pitch");
    check(c, near(fused.roll_deg, 0.0, 1.0),
          &"fusion roll stays");
    check_int(c, fusion.updates, 500, &"fusion updates counted");
    // Hard linear acceleration: gyro-only, no chase.
    var fusion2 = sens_fusion_new(2000, 50);
    let falling = sens_reading_new(1, 0.0, 0.0, 0.0, 0, 3);
    sens_fusion_update(&mut fusion2, &still_gyro, &falling, 100);
    check(c, near(sens_fusion_orientation(&fusion2).pitch_deg,
                  0.0, 0.01), &"fusion ignores free fall accel");
    check_int(c, sens_fusion_update(&mut fusion2, &still_gyro,
        &falling, 0), SENS_INVALID, &"fusion dt invalid");
    check(c, near(sens_drift_deg_per_minute(2.0, 120000), 1.0,
                  0.001), &"drift rate");

    // Gyro bias from still samples only.
    var bias = sens_gyro_bias_new();
    let flat = sens_reading_new(1, 0.0, 0.0, 9.80665, 0, 3);
    check_int(c, sens_gyro_bias_add(&mut bias,
        &sens_reading_new(2, 0.01, 0.0 - 0.02, 0.03, 0, 3),
        &flat), SENS_OK, &"bias sample");
    check_int(c, sens_gyro_bias_add(&mut bias,
        &sens_reading_new(2, 1.0, 1.0, 1.0, 0, 3),
        &sens_reading_new(1, 0.0, 0.0, 20.0, 0, 3)),
        SENS_INVALID, &"bias moving refused");
    let bias_value = sens_gyro_bias_value(&bias);
    check(c, near(bias_value.x, 0.01, 0.0001), &"bias value");
    let corrected = sens_apply_bias(
        &sens_reading_new(18, 0.01, 0.0 - 0.02, 0.03, 0, 3),
        &bias_value);
    check(c, near(corrected.x, 0.0, 0.0001),
          &"uncalibrated minus bias");

    // Magnetometer hard-iron calibration.
    let mag_cal = sens_mag_calibrate(
        &sens_vec(0.0 - 50.0, 0.0 - 40.0, 0.0 - 60.0),
        &sens_vec(30.0, 40.0, 20.0));
    check(c, mag_cal.ok, &"mag calibration ok");
    check(c, near(mag_cal.offset.x, 0.0 - 10.0, 0.001),
          &"mag offset");
    check(c, near(mag_cal.field_ut, 40.0, 0.001),
          &"mag field estimate");
    let centred = sens_mag_calibrate_apply(&mag_cal,
        &sens_reading_new(3, 0.0 - 10.0, 0.0, 0.0 - 20.0,
                          0, 3));
    check(c, near(centred.x, 0.0, 0.001)
        && near(centred.z, 0.0, 0.001), &"mag centred");
    check(c, !sens_mag_calibrate(&sens_vec(0.0, 0.0, 0.0),
        &sens_vec(5.0, 5.0, 5.0)).ok,
        &"mag tiny sweep refused");
    check(c, sens_field_strength_plausible(
        &sens_reading_new(3, 0.0, 20.0, 0.0 - 40.0, 0, 3)),
        &"field plausible");
    check(c, !sens_field_strength_plausible(
        &sens_reading_new(3, 0.0, 200.0, 0.0, 0, 3)),
        &"field implausible near magnet");

    // Six-position accelerometer calibration.
    let accel_cal = sens_accel_calibrate(
        9.9, 0.0 - 9.7133, 9.80665, 0.0 - 9.80665,
        9.80665, 0.0 - 9.80665);
    check(c, accel_cal.ok, &"accel calibration ok");
    check(c, near(accel_cal.offset.x, 0.09335, 0.001),
          &"accel offset");
    check(c, !sens_accel_calibrate(1.0, 0.0 - 1.0, 1.0,
        0.0 - 1.0, 1.0, 0.0 - 1.0).ok,
        &"accel bad positions refused");
    check(c, sens_calibration_is_valid(
        &sens_calibration_new(0.0, 0.0, 0.0, 1000)),
        &"calibration valid");
    check(c, !sens_calibration_is_valid(
        &sens_calibration_new(0.0, 0.0, 0.0, 0)),
        &"calibration zero scale invalid");

    // Accuracy-change events + recalibration decision.
    var tracker = sens_accuracy_tracker_new();
    check(c, sens_accuracy_update(&mut tracker,
        SENS_ACCURACY_HIGH, 0), &"accuracy first event");
    check(c, !sens_accuracy_update(&mut tracker,
        SENS_ACCURACY_HIGH, 100), &"accuracy no change");
    check(c, sens_accuracy_update(&mut tracker,
        SENS_ACCURACY_LOW, 200), &"accuracy change event");
    check_int(c, tracker.changes, 1, &"accuracy changes");
    check(c, sens_needs_recalibration(
        SENS_TYPE_MAGNETOMETER, SENS_ACCURACY_LOW),
        &"mag low accuracy recalibrate");
    check(c, !sens_needs_recalibration(
        SENS_TYPE_ACCELEROMETER, SENS_ACCURACY_LOW),
        &"accel low accuracy ok");
}

fn sensors_sampling_activity_checks(c: &mut Counter) -> Unit {
    check_int(c, sens_category(SENS_TYPE_GYROSCOPE),
              SENS_CATEGORY_MOTION, &"category motion");
    check_int(c, sens_category(SENS_TYPE_BAROMETER),
              SENS_CATEGORY_ENVIRONMENT, &"category environment");
    check_int(c, sens_category(SENS_TYPE_HEART_RATE),
              SENS_CATEGORY_BODY, &"category body");
    check_int(c, sens_permission_decision(
        SENS_TYPE_HEART_RATE, SENS_PERM_DENIED), SENS_DENIED,
        &"permission denied");
    check_int(c, sens_permission_decision(
        SENS_TYPE_HEART_RATE, SENS_PERM_LIMITED), SENS_OK,
        &"permission limited proceeds");
    check_int(c, sens_permission_decision(
        SENS_TYPE_ACCELEROMETER, SENS_PERM_DENIED), SENS_OK,
        &"permission not needed");

    let plan = sens_batch_plan_new(20, 200, 100, false);
    check_int(c, sens_batch_capacity(&plan), 10,
              &"batch capacity latency");
    check_int(c, sens_batch_wakeups_per_hour(&plan), 18000,
              &"batch wakeups");
    check(c, !sens_batch_should_flush(&plan, 5, 100),
          &"batch holds");
    check(c, sens_batch_should_flush(&plan, 5, 200),
          &"batch latency flush");
    check(c, sens_batch_should_flush(&plan, 100, 0),
          &"batch fifo flush");
    let no_batch = sens_batch_plan_new(20, 0, 100, false);
    check_int(c, sens_batch_capacity(&no_batch), 1,
              &"batch disabled capacity");
    check_int(c, sens_background_decision(
        SENS_TYPE_ACCELEROMETER, false, true), SENS_NOT_READY,
        &"background stream pauses");
    check_int(c, sens_background_decision(
        SENS_TYPE_ACCELEROMETER, true, true), SENS_OK,
        &"background wakeup runs");
    check_int(c, sens_background_decision(
        SENS_TYPE_SIGNIFICANT_MOTION, false, true), SENS_OK,
        &"background significant motion");
    check_int(c, sens_period_for_rate_milli_hz(50000, 5), 20,
              &"period for 50hz");
    check_int(c, sens_period_for_rate_milli_hz(1000000, 5), 5,
              &"period clamped to hardware");

    let timing = sens_timing_stats(&[0, 20, 40, 100, 120], 20);
    check(c, timing.ok, &"timing ok");
    check_int(c, timing.max_gap_ms, 60, &"timing max gap");
    check_int(c, timing.dropped_estimate, 2, &"timing dropped");
    check_int(c, timing.mean_period_ms_milli, 30000,
              &"timing mean period");
    check(c, !sens_timing_stats(&[0, 50, 40], 20).ok,
          &"timing out of order invalid");
    var decimator = sens_decimator_new(3);
    var kept = 0;
    var i = 0;
    while i < 9 {
        if sens_decimator_accept(&mut decimator) {
            kept = kept + 1;
        }
        i = i + 1;
    }
    check_int(c, kept, 3, &"decimator keeps third");
    let interpolated = sens_interpolate(
        &sens_reading_new(1, 0.0, 0.0, 0.0, 0, 3),
        &sens_reading_new(1, 10.0, 20.0, 30.0, 100, 3), 50);
    check(c, near(interpolated.x, 5.0, 0.001)
        && near(interpolated.z, 15.0, 0.001),
        &"interpolation midpoint");
    check(c, sens_timestamp_is_monotonic(100, 100),
          &"timestamp equal ok");
    check(c, !sens_timestamp_is_monotonic(100, 99),
          &"timestamp backwards");

    // Step detector: peaks with refractory.
    var detector = sens_step_detector_new(2.0, 250);
    let rest = sens_reading_new(1, 0.0, 0.0, 9.80665, 0, 3);
    check(c, !sens_step_detector_update(&mut detector, &rest),
          &"step detector rest");
    check(c, sens_step_detector_update(&mut detector,
        &sens_reading_new(1, 0.0, 0.0, 13.0, 500, 3)),
        &"step detector step");
    check(c, !sens_step_detector_update(&mut detector,
        &sens_reading_new(1, 0.0, 0.0, 13.5, 550, 3)),
        &"step detector same peak");
    sens_step_detector_update(&mut detector,
        &sens_reading_new(1, 0.0, 0.0, 9.80665, 600, 3));
    check(c, !sens_step_detector_update(&mut detector,
        &sens_reading_new(1, 0.0, 0.0, 13.0, 650, 3)),
        &"step detector refractory");
    sens_step_detector_update(&mut detector,
        &sens_reading_new(1, 0.0, 0.0, 9.80665, 700, 3));
    check(c, sens_step_detector_update(&mut detector,
        &sens_reading_new(1, 0.0, 0.0, 13.0, 1000, 3)),
        &"step detector second step");
    check_int(c, detector.steps, 2, &"step detector count");

    var motion = sens_significant_motion_new(1.0);
    check(c, !sens_significant_motion_update(&mut motion, &rest),
          &"significant motion rest");
    check(c, sens_significant_motion_update(&mut motion,
        &sens_reading_new(1, 0.0, 0.0, 12.0, 1000, 3)),
        &"significant motion fires");
    check(c, !sens_significant_motion_update(&mut motion,
        &sens_reading_new(1, 0.0, 0.0, 12.0, 2000, 3)),
        &"significant motion one-shot");
    sens_significant_motion_rearm(&mut motion);
    check(c, sens_significant_motion_update(&mut motion,
        &sens_reading_new(1, 0.0, 0.0, 12.0, 3000, 3)),
        &"significant motion rearmed");

    check_int(c, sens_classify_activity(0.05, 0, 0).kind,
              SENS_ACTIVITY_STILL, &"activity still");
    check_int(c, sens_classify_activity(1.5, 110, 1400).kind,
              SENS_ACTIVITY_WALKING, &"activity walking");
    check_int(c, sens_classify_activity(3.0, 170, 3500).kind,
              SENS_ACTIVITY_RUNNING, &"activity running");
    check_int(c, sens_classify_activity(0.8, 0, 20000).kind,
              SENS_ACTIVITY_VEHICLE, &"activity vehicle");
    check_int(c, sens_classify_activity(0.8, 0, 5000).kind,
              SENS_ACTIVITY_CYCLING, &"activity cycling");
    var step_times: List<Int> = [];
    i = 0;
    while i <= 10 {
        step_times.push(i * 500);
        i = i + 1;
    }
    check_int(c, sens_cadence_spm(&step_times, 10000), 120,
              &"cadence");
    check_int(c, sens_stride_length_mm(1750, false), 726,
              &"stride from height");
    check_int(c, sens_distance_from_steps_mm(1000, 726), 726000,
              &"distance from steps");
    check_int(c, sens_floors_from_altitude_change(9.5), 3,
              &"floors climbed");

    check_int(c, sens_device_orientation(
        &sens_reading_new(1, 0.0, 9.80665, 0.0, 0, 3)),
        SENS_ORIENT_PORTRAIT, &"orientation portrait");
    check_int(c, sens_device_orientation(
        &sens_reading_new(1, 0.0, 0.0, 9.80665, 0, 3)),
        SENS_ORIENT_FACE_UP, &"orientation face up");
    check_int(c, sens_device_orientation(
        &sens_reading_new(1, 0.0, 0.0, 0.0 - 9.80665, 0, 3)),
        SENS_ORIENT_FACE_DOWN, &"orientation face down");
    check_int(c, sens_device_orientation(
        &sens_reading_new(1, 5.0, 5.0, 5.0, 0, 3)), 0,
        &"orientation diagonal unknown");
    check_int(c, sens_screen_rotation_decision(
        0, SENS_ORIENT_LANDSCAPE_LEFT, 500), 90,
        &"screen rotates landscape");
    check_int(c, sens_screen_rotation_decision(
        90, SENS_ORIENT_FACE_UP, 5000), 90,
        &"screen flat keeps rotation");
    check_int(c, sens_screen_rotation_decision(
        0, SENS_ORIENT_LANDSCAPE_LEFT, 100), 0,
        &"screen hysteresis");
}

fn sensors_filter_env_checks(c: &mut Counter) -> Unit {
    // High-pass removes DC.
    var hp = sens_highpass_new(900);
    var i = 0;
    var hp_out = sens_reading_new(1, 0.0, 0.0, 0.0, 0, 3);
    while i < 50 {
        hp_out = sens_highpass_apply(&mut hp,
            &sens_reading_new(1, 0.0, 0.0, 9.80665, i * 20, 3));
        i = i + 1;
    }
    check(c, near(hp_out.z, 0.0, 0.001), &"highpass dc removed");
    // Kalman converges and smooths.
    var kalman = sens_kalman_new(10, 100);
    var estimate = 0.0;
    i = 0;
    while i < 100 {
        estimate = sens_kalman_update(&mut kalman, 1013.0);
        i = i + 1;
    }
    check(c, near(estimate, 1013.0, 0.01), &"kalman converges");
    check(c, near(sens_kalman_update(&mut kalman, 0.0 / 0.0),
                  1013.0, 0.01), &"kalman nan ignored");
    // Biquad DC gain is 1.
    var biquad = sens_biquad_lowpass_new(100.0, 5.0);
    check(c, biquad.valid, &"biquad valid");
    var filtered = 0.0;
    i = 0;
    while i < 500 {
        filtered = sens_biquad_apply(&mut biquad, 1.0);
        i = i + 1;
    }
    check(c, near(filtered, 1.0, 0.001), &"biquad dc gain");
    check(c, !sens_biquad_lowpass_new(100.0, 60.0).valid,
          &"biquad above nyquist refused");
    // Gravity separation.
    var separator = sens_gravity_separator_new(100);
    var gravity = sens_reading_new(9, 0.0, 0.0, 0.0, 0, 3);
    var linear = sens_reading_new(10, 0.0, 0.0, 0.0, 0, 3);
    i = 0;
    while i < 200 {
        let reading = sens_reading_new(1, 0.0, 0.0, 9.80665,
                                       i * 20, 3);
        gravity = sens_gravity_estimate(&mut separator,
                                        &reading);
        linear = sens_linear_acceleration(&mut separator,
                                          &reading);
        i = i + 1;
    }
    check(c, near(gravity.z, 9.80665, 0.01),
          &"gravity estimate");
    check(c, near(linear.z, 0.0, 0.01),
          &"linear acceleration rest");
    // Median window kills spikes.
    var median = sens_median_window_new(5);
    sens_median_window_apply(&mut median, 10.0);
    sens_median_window_apply(&mut median, 10.0);
    sens_median_window_apply(&mut median, 100.0);
    sens_median_window_apply(&mut median, 10.0);
    check(c, near(sens_median_window_apply(&mut median, 10.0),
                  10.0, 0.001), &"median window spike");

    check(c, near(sens_dew_point_c(25.0, 50.0), 13.84, 0.05),
          &"dew point");
    check(c, near(sens_dew_point_c(25.0, 100.0), 25.0, 0.05),
          &"dew point saturated");
    check(c, is_nan(sens_dew_point_c(25.0, 0.0)),
          &"dew point zero humidity nan");
    check(c, sens_absolute_humidity_g_m3(25.0, 50.0) > 10.0
        && sens_absolute_humidity_g_m3(25.0, 50.0) < 12.0,
        &"absolute humidity range");
    check(c, near(sens_pressure_trend_hpa_per_hour(
        1013.0, 1015.0, 3600000), 2.0, 0.001),
        &"pressure trend slope");
    check_int(c, sens_pressure_trend_class(2.0),
              SENS_PRESSURE_RISING, &"pressure rising");
    check_int(c, sens_pressure_trend_class(0.0 - 2.0),
              SENS_PRESSURE_FALLING, &"pressure falling");
    check_int(c, sens_brightness_for_lux_milli(0.0), 50,
              &"brightness dark floor");
    check_int(c, sens_brightness_for_lux_milli(100.0), 550,
              &"brightness indoor");
    check_int(c, sens_brightness_for_lux_milli(10000.0), 1000,
              &"brightness sunlight");
    var proximity = sens_proximity_new();
    check(c, sens_proximity_update(&mut proximity, 1.0, 3.0, 5.0),
          &"proximity near");
    check(c, sens_proximity_update(&mut proximity, 4.0, 3.0, 5.0),
          &"proximity hysteresis holds");
    check(c, !sens_proximity_update(&mut proximity, 6.0, 3.0, 5.0),
          &"proximity far");
    check_int(c, proximity.changes, 2, &"proximity changes");

    check_int(c, sens_heart_rate_zone(150.0, 200.0), 3,
              &"heart rate zone");
    check_int(c, sens_max_heart_rate_estimate(30), 190,
              &"max heart rate estimate");
    let rr: List<Float> = [800.0, 820.0, 790.0, 810.0, 800.0];
    check(c, sens_hrv_rmssd_ms(&rr) > 20.0
        && sens_hrv_rmssd_ms(&rr) < 30.0, &"hrv rmssd range");
    check(c, sens_hrv_sdnn_ms(&rr) > 5.0
        && sens_hrv_sdnn_ms(&rr) < 20.0, &"hrv sdnn range");
    check(c, is_nan(sens_hrv_rmssd_ms(&[800.0])),
          &"hrv single nan");

    var stats = sens_stats_new();
    sens_stats_add(&mut stats, 2.0);
    sens_stats_add(&mut stats, 4.0);
    sens_stats_add(&mut stats, 4.0);
    sens_stats_add(&mut stats, 4.0);
    sens_stats_add(&mut stats, 5.0);
    sens_stats_add(&mut stats, 5.0);
    sens_stats_add(&mut stats, 7.0);
    sens_stats_add(&mut stats, 9.0);
    check(c, near(stats.mean, 5.0, 0.001), &"stats mean");
    check(c, near(sens_stats_stddev(&stats), 2.0, 0.001),
          &"stats stddev");
    check(c, near(stats.min_value, 2.0, 0.001)
        && near(stats.max_value, 9.0, 0.001), &"stats range");

    // Subscription manager + background pause + power.
    var reg = sens_registry_new();
    sens_register(&mut reg, sens_info_new(
        SENS_TYPE_ACCELEROMETER, &"accel", true, 40.0, 0.01,
        5, 500));
    sens_register(&mut reg, sens_info_new(
        SENS_TYPE_SIGNIFICANT_MOTION, &"motion", true, 1.0, 1.0,
        0, 10));
    var manager = sens_manager_new();
    let sub1 = sens_subscribe(&reg, SENS_TYPE_ACCELEROMETER,
                              20, true);
    check_int(c, sens_manager_add(&mut manager,
        sub1.subscription), SENS_OK, &"manager add");
    check_int(c, sens_manager_add(&mut manager,
        sub1.subscription), SENS_INVALID,
        &"manager duplicate refused");
    let sub2 = sens_subscribe(&reg,
        SENS_TYPE_SIGNIFICANT_MOTION, 0, true);
    sens_manager_add(&mut manager, sub2.subscription);
    check_int(c, sens_manager_active_count(&manager), 2,
              &"manager active");
    check(c, sens_manager_total_power_ma_milli(&manager, &reg)
        > 0, &"manager power estimate");
    check_int(c, sens_manager_pause_background(&mut manager), 1,
              &"manager background pause");
    check_int(c, sens_manager_active_count(&manager), 1,
              &"manager wakeup survives");
}

fn print_refs() -> Unit {
    // Tilted heading for the Python cross-product reference.
    let accel = sens_reading_new(1, 1.5, 0.0 - 2.0, 9.4, 0, 3);
    let mag = sens_reading_new(3, 12.0, 18.0, 0.0 - 35.0, 0, 3);
    println("REF heading_tilted="
        + to_string(toInt(sens_heading_deg(&accel, &mag)
            * 1000.0)));
    println("REF inclination="
        + to_string(toInt(sens_magnetic_inclination_deg(
            &accel, &mag) * 1000.0)));
    let yaw90 = sens_quat_from_axis_angle(
        &sens_vec(0.0, 0.0, 1.0), 90.0);
    let half = sens_quat_slerp(&sens_quat_identity(), &yaw90,
                               250);
    println("REF slerp_quarter_yaw="
        + to_string(toInt(sens_quat_to_orientation(&half)
            .azimuth_deg * 1000.0)));
    println("REF sin1=" + to_string(toInt(sens_sin(1.0)
        * 1000000.0)));
    println("REF cos1=" + to_string(toInt(sens_cos(1.0)
        * 1000000.0)));
    println("REF asin_half=" + to_string(toInt(
        sens_asin(0.5) * 1000000.0)));
    println("REF dew=" + to_string(toInt(
        sens_dew_point_c(30.0, 65.0) * 1000.0)));
    println("REF abs_humidity=" + to_string(toInt(
        sens_absolute_humidity_g_m3(30.0, 65.0) * 1000.0)));
    let rr: List<Float> = [800.0, 820.0, 790.0, 810.0, 800.0,
                           780.0, 805.0];
    println("REF rmssd=" + to_string(toInt(
        sens_hrv_rmssd_ms(&rr) * 1000.0)));
    println("REF sdnn=" + to_string(toInt(
        sens_hrv_sdnn_ms(&rr) * 1000.0)));
    println("REF altitude=" + to_string(toInt(
        sens_altitude_from_pressure_hpa(900.0, 1013.25)
            * 1000.0)));
    var fusion = sens_fusion_new(2000, 50);
    let gyro = sens_reading_new(2, 0.0, 0.0, 0.0, 0, 3);
    let tilted = sens_reading_new(1, 0.0 - 4.903325, 0.0,
                                  8.492819, 0, 3);
    var i = 0;
    while i < 500 {
        sens_fusion_update(&mut fusion, &gyro, &tilted, 10);
        i = i + 1;
    }
    println("REF fusion_pitch=" + to_string(toInt(
        sens_fusion_orientation(&fusion).pitch_deg * 1000.0)));
    let mean_heading = sens_heading_mean_deg(
        &[350.0, 355.0, 5.0, 10.0]);
    println("REF heading_mean=" + to_string(toInt(
        mean_heading * 1000.0)));
}

fn outside_trial(c: &mut Counter) -> Unit {
    // A developer building a streaming player with a compass
    // overlay: parse the master playlist, pick quality from a
    // bandwidth estimate, load Arabic subtitles, enter PiP on
    // Home, and show heading from accel+magnetometer.
    let master_text = "#EXTM3U\n"
        + "#EXT-X-STREAM-INF:BANDWIDTH=800000,"
        + "RESOLUTION=640x360\nlow.m3u8\n"
        + "#EXT-X-STREAM-INF:BANDWIDTH=2500000,"
        + "RESOLUTION=1280x720\nhi.m3u8\n"
        + "#EXT-X-STREAM-INF:BANDWIDTH=6000000,"
        + "RESOLUTION=1920x1080\nuhd.m3u8\n";
    let master = vid_hls_master_parse(&master_text);
    check(c, master.ok, &"trial master");
    let ladder = vid_hls_ladder(&master);
    var bw = vid_bandwidth_new(0);
    vid_bandwidth_sample(&mut bw, 400000, 1000);
    let chosen = vid_abr_select(&ladder, bw.estimate_kbps,
                                800, 1080, 0);
    check_int(c, ladder[chosen].height, 720,
              &"trial quality 720p");
    var session = vid_session_new();
    vid_session_open(&mut session, false);
    vid_session_play(&mut session);
    vid_session_prepared(&mut session, 3600000);
    let subs_text = "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\n"
        + "مرحبا بالعالم\n";
    let subs = vid_vtt_parse(&subs_text);
    check(c, subs.ok, &"trial subtitles");
    check_int(c, vid_cues_at(&subs, 2000).len(), 1,
              &"trial cue showing");
    let pip = vid_pip_decision(true, true, session.state);
    check_int(c, vid_background_action(pip,
        VID_DECISION_DENY_POLICY, true), VID_LIFECYCLE_ENTER_PIP,
        &"trial pip on home");
    let heading = sens_heading_deg(
        &sens_reading_new(1, 0.0, 0.0, 9.80665, 0, 3),
        &sens_reading_new(3, 0.0 - 20.0, 0.0, 0.0 - 40.0,
                          0, 3));
    check_str(c, &sens_cardinal_name(heading), &"E",
              &"trial compass east");
    println("outside trial ok");
}

fn main() -> Int {
    var c = Counter { passed: 0 };
    video_defects(&mut c);
    video_session_checks(&mut c);
    video_buffer_abr_checks(&mut c);
    video_manifest_checks(&mut c);
    video_subtitle_checks(&mut c);
    video_decision_checks(&mut c);
    video_queue_trickplay_checks(&mut c);
    video_recovery_checks(&mut c);
    sensors_defects(&mut c);
    sensors_orientation_checks(&mut c);
    sensors_fusion_calibration_checks(&mut c);
    sensors_sampling_activity_checks(&mut c);
    sensors_filter_env_checks(&mut c);
    outside_trial(&mut c);
    print_refs();
    println("checks passed: " + to_string(c.passed));
    return 0;
}
'''


def run(cmd, cwd=None, env=None):
    proc = subprocess.run(cmd, cwd=cwd, env=env,
                          capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr, file=sys.stderr)
        raise SystemExit(f"command failed: {cmd}")
    return proc.stdout


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" \
        + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env)

    probe = ROOT / ".deepen13_probe.yev"
    try:
        probe.write_text(YEV_PROGRAM)
        with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
            exe = Path(td) / "deepen13"
            run([str(YEVC), "build", str(probe), "-o", str(exe)],
                cwd=ROOT)
            out = run([str(exe)])
    finally:
        probe.unlink(missing_ok=True)
    print(out)
    assert "FAIL:" not in out, "YEV checks failed"
    assert "outside trial ok" in out
    yev_checks = int(out.split("checks passed:")[1].split()[0])
    assert yev_checks >= 150, yev_checks

    refs = {}
    for line in out.splitlines():
        if line.startswith("REF "):
            k, _, v = line[4:].partition("=")
            refs[k] = int(v)
    ref_count = 0

    # --- heading/inclination via cross products (independent) ---
    def cross(a, b):
        return (a[1] * b[2] - a[2] * b[1],
                a[2] * b[0] - a[0] * b[2],
                a[0] * b[1] - a[1] * b[0])

    def normalize(v):
        n = math.sqrt(sum(x * x for x in v))
        return tuple(x / n for x in v)

    accel = (1.5, -2.0, 9.4)
    mag = (12.0, 18.0, -35.0)
    a = normalize(accel)
    h = normalize(cross(mag, a))
    m = cross(a, h)
    heading = math.degrees(math.atan2(h[1], m[1])) % 360
    assert abs(refs["heading_tilted"] - heading * 1000) <= 50, \
        (refs["heading_tilted"], heading)
    e = normalize(mag)
    inclination = math.degrees(math.asin(
        -sum(x * y for x, y in zip(e, a))))
    assert abs(refs["inclination"] - inclination * 1000) <= 50
    ref_count += 2

    # --- slerp quarter of a 90-degree yaw is 22.5 degrees ---
    assert abs(refs["slerp_quarter_yaw"] - 22500) <= 50
    ref_count += 1

    # --- trig vs math ---
    assert abs(refs["sin1"] - math.sin(1.0) * 1e6) <= 10
    assert abs(refs["cos1"] - math.cos(1.0) * 1e6) <= 10
    assert abs(refs["asin_half"] - math.asin(0.5) * 1e6) <= 10
    ref_count += 3

    # --- Magnus dew point + absolute humidity ---
    temp, rh = 30.0, 65.0
    alpha = math.log(rh / 100.0) + 17.27 * temp / (237.7 + temp)
    dew = 237.7 * alpha / (17.27 - alpha)
    assert abs(refs["dew"] - dew * 1000) <= 50, (refs["dew"], dew)
    saturation = 6.112 * math.exp(17.67 * temp / (temp + 243.5))
    abs_humidity = 216.7 * (rh / 100.0 * saturation) \
        / (temp + 273.15)
    assert abs(refs["abs_humidity"] - abs_humidity * 1000) <= 50
    ref_count += 2

    # --- HRV vs statistics ---
    rr = [800.0, 820.0, 790.0, 810.0, 800.0, 780.0, 805.0]
    diffs = [rr[i] - rr[i - 1] for i in range(1, len(rr))]
    rmssd = math.sqrt(sum(d * d for d in diffs) / len(diffs))
    assert abs(refs["rmssd"] - rmssd * 1000) <= 10
    sdnn = statistics.pstdev(rr)
    assert abs(refs["sdnn"] - sdnn * 1000) <= 10
    ref_count += 2

    # --- barometric altitude (standard atmosphere) ---
    altitude = 44330.0 * (1.0 - (900.0 / 1013.25) ** 0.1903)
    assert abs(refs["altitude"] - altitude * 1000) <= 1000
    ref_count += 1

    # --- Mahony fusion converges to the true 30-degree pitch ---
    assert abs(refs["fusion_pitch"] - 30000) <= 1000, \
        refs["fusion_pitch"]
    ref_count += 1

    # --- circular heading mean ---
    angles = [math.radians(x) for x in (350, 355, 5, 10)]
    mean_heading = math.degrees(math.atan2(
        sum(math.sin(x) for x in angles),
        sum(math.cos(x) for x in angles))) % 360
    diff = abs(refs["heading_mean"] - mean_heading * 1000)
    assert min(diff, 360000 - diff) <= 50
    ref_count += 1

    print(f"yev checks: {yev_checks}, python REF verifications: "
          f"{ref_count}")
    print("CHECK DEEPEN13 ENGINES PASSED")


if __name__ == "__main__":
    main()
