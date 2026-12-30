# `std/audio.yev`

YEV standard library: audio synthesis and WAV (written in YEV).

Samples are 16-bit PCM integers (-32768..32767) in an
AudioBuffer, interleaved by channel (L R L R ... for stereo).
Tones, melodies, mixing, gain, fades and an ADSR envelope are
pure functions producing new buffers; audio_wav_encode/decode
convert to and from real RIFF/WAVE bytes (16-bit PCM written;
8/16/24/32-bit PCM and 32-bit float read, incl.
WAVE_FORMAT_EXTENSIBLE, any channel count, extra chunks
skipped) that any player can open. Editing (trim, silence
trim, crossfade, pan, DC removal), DSP (biquad low/high-pass,
echo, compressor, limiter, resampling) and analysis (peak,
RMS, Goertzel probe, FFT magnitude spectrum, spectral
centroid, autocorrelation pitch, zero-crossing rate) complete
the wave-3 bar in docs/WAVE3_ENGINES.md. Closure stage 3 adds
the full RBJ biquad set (band-pass/notch/peaking/shelves),
Blackman windowed-sinc anti-aliased resampling, G.711
mu-law/A-law, Standard MIDI File read/write and MFCCs. There
is no audio device here: playback/recording/sessions/routing
are a platform backend's job (session policy model:
std/media_session.yev). Closure batch 10 stage 3 adds a
native FLAC encoder/decoder (fixed-predictor encode;
LPC/decorrelation decode, CRC-verified) and an MP3/AAC
decision layer that validates frame headers and reports
stream facts without claiming PCM decoding. Closure
batch 11 adds an LPC FLAC encoder with stereo
decorrelation search, partitioned Rice, wasted bits,
real STREAMINFO MD5 (+ verified decode) and Ogg-FLAC
encode/decode. Closure batch 28 adds AAC-LC PCM
decoding (ADTS/ADIF/MP4), batch 29 MP3 Layer III
PCM synthesis, and batch 33 MPEG Layer I/II
decoding, free-format streams and CRC verification
for all MPEG layers (docs/closure33-d.md). This layer
makes and inspects the samples. (std/media.yev has a broader
media toolkit; this package is the focused audio one.)

Volume/gain arguments are per-mille (1000 = unity) and are
clamped to 0..2000 unless stated; sample values always clamp
to the 16-bit range instead of wrapping.

## Status

**(3) not yet complete in the documents' full sense** — component `audio`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/audio.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/audio.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/audio.yev (see docs/std/audio.md).
// Build and run: yevc run examples/std/audio.yev
// Expected stdout:
// valid=true
// frames=800
// duration_ms=100
// clamp=32767
import "../../std/audio.yev";

fn main() -> Int {
    let tone = audio_tone(440.0, 100, 8000, 500, 0);
    println("valid=" + to_string(audio_is_valid(&tone)));
    println("frames=" + to_string(audio_frames(&tone)));
    println("duration_ms=" + to_string(audio_duration_ms(&tone)));
    println("clamp=" + to_string(audio_clamp_sample(99999)));
    return 0;
}
```

Output:

```output
valid=true
frames=800
duration_ms=100
clamp=32767
```

## Types

- `struct AudioBuffer`
- `struct AudioMidiNote`
- `struct AudioMidiFile`
- `struct AudioFlacInfo`
- `struct AudioCodecDecision`
- `struct AudioBitWriter`
- `struct AudioBitReader`
- `struct AudioFlacRice`
- `struct AudioFlacPlan`
- `struct AudioFlacSeekPoint`
- `struct AudioFlacPicture`
- `struct AudioFlacCueIndex`
- `struct AudioFlacCueTrack`
- `struct AudioFlacCuesheet`
- `struct AudioFlacBlocks`
- `struct AudioFrameIndex`
- `struct AudioMp4Info`
- `struct AudioAacInfo`
- `struct Audio28AacIcs`
- `struct Audio28AacChannel`
- `struct Audio28AacDecoder`
- `struct Audio28Mp4Aac`
- `struct AudioMp3SideInfo`
- `struct AudioMp4Gapless`
- `struct Audio28GaplessState`
- `struct AudioMp3Info`
- `struct Audio29Mp3Decoder`
- `struct Audio29Mp3Bits`
- `struct Audio29Mp3Granule`
- `struct Audio29Mp3Frame`
- `struct AudioMpegInfo`

## Constants

`AUDIO_WAVE_SINE`, `AUDIO_WAVE_SQUARE`, `AUDIO_WAVE_SAW`, `AUDIO_WAVE_TRIANGLE`, `AUDIO_WAVE_NOISE`, `AUDIO_SAMPLE_MAX`, `AUDIO_SAMPLE_MIN`, `AUDIO_FILTER_LOWPASS`, `AUDIO_FILTER_HIGHPASS`

## Functions

360 top-level functions. Methods on the types above are documented by their declarations in `std/audio.yev` and by `yevc doc std/audio.yev`.

```text
fn audio_slice_boundary(data: &String, at: Int) -> Bool
fn audio_byte_slice(data: &String, start: Int, end: Int) -> String
fn audio_buffer_new(sample_rate: Int, channels: Int) -> AudioBuffer
fn audio_is_valid(buf: &AudioBuffer) -> Bool
fn audio_frames(buf: &AudioBuffer) -> Int
fn audio_duration_ms(buf: &AudioBuffer) -> Int
fn audio_clamp_sample(v: Int) -> Int
fn audio_clone(buf: &AudioBuffer) -> AudioBuffer
fn audio_join_pieces(parts: List<String>) -> String
fn audio_sin(x: Float) -> Float
fn audio_sin_series(r: Float) -> Float
fn audio_wave_value(wave: Int, phase: Float) -> Float
fn audio_tone(frequency_hz: Float, duration_ms: Int, sample_rate: Int, volume_per_mille: Int, wave: Int) -> AudioBuffer
fn audio_silence(duration_ms: Int, sample_rate: Int, channels: Int) -> AudioBuffer
fn audio_note_freq(midi: Int) -> Float
fn audio_melody_note(midi: Int, note_ms: Int, sample_rate: Int, volume_per_mille: Int, wave: Int) -> AudioBuffer
fn audio_melody(notes: &List<Int>, note_ms: Int, sample_rate: Int, volume_per_mille: Int, wave: Int) -> AudioBuffer
fn audio_concat(a: &AudioBuffer, b: &AudioBuffer) -> AudioBuffer
fn audio_mix(a: &AudioBuffer, b: &AudioBuffer, gain_a_per_mille: Int, gain_b_per_mille: Int) -> AudioBuffer
fn audio_gain(buf: &AudioBuffer, gain_per_mille: Int) -> AudioBuffer
fn audio_envelope(buf: &AudioBuffer, attack_ms: Int, decay_ms: Int, sustain_per_mille: Int, release_ms: Int) -> AudioBuffer
fn audio_fade_in(buf: &AudioBuffer, fade_ms: Int) -> AudioBuffer
fn audio_fade_out(buf: &AudioBuffer, fade_ms: Int) -> AudioBuffer
fn audio_reverse(buf: &AudioBuffer) -> AudioBuffer
fn audio_peak(buf: &AudioBuffer) -> Int
fn audio_rms(buf: &AudioBuffer) -> Int
fn audio_normalize(buf: &AudioBuffer, target_per_mille: Int) -> AudioBuffer
fn audio_channel(buf: &AudioBuffer, channel: Int) -> AudioBuffer
fn audio_stereo(left: &AudioBuffer, right: &AudioBuffer) -> AudioBuffer
fn audio_u16le(v: Int) -> String
fn audio_u32le(v: Int) -> String
fn audio_read_u16le(data: &String, at: Int) -> Int
fn audio_read_u32le(data: &String, at: Int) -> Int
fn audio_tag_equals(data: &String, at: Int, tag: &String) -> Bool
fn audio_wav_encode(buf: &AudioBuffer) -> String
fn audio_mulaw_decode(byte: Int) -> Int
fn audio_alaw_decode(byte: Int) -> Int
fn audio_wav_decode(data: &String) -> Option<AudioBuffer>
fn audio_wav_save(path: &String, buf: &AudioBuffer) -> Bool
fn audio_wav_load(path: &String) -> Option<AudioBuffer>
fn audio_cos(x: Float) -> Float
fn audio_biquad(buf: &AudioBuffer, kind: Int, cutoff_hz: Float) -> AudioBuffer
fn audio_lowpass(buf: &AudioBuffer, cutoff_hz: Float) -> AudioBuffer
fn audio_highpass(buf: &AudioBuffer, cutoff_hz: Float) -> AudioBuffer
fn audio_echo(buf: &AudioBuffer, delay_ms: Int, decay_per_mille: Int, repeats: Int) -> AudioBuffer
fn audio_goertzel_magnitude(buf: &AudioBuffer, freq_hz: Float) -> Float
fn audio_dominant_frequency(buf: &AudioBuffer, candidates: &List<Float>) -> Float
fn audio_zero_crossing_milli(buf: &AudioBuffer) -> Int
fn audio_compress(buf: &AudioBuffer, threshold_per_mille: Int, ratio_x10: Int, attack_ms: Int, release_ms: Int, makeup_per_mille: Int) -> AudioBuffer
fn audio_limit(buf: &AudioBuffer, ceiling_per_mille: Int) -> AudioBuffer
fn audio_resample(buf: &AudioBuffer, new_sample_rate: Int) -> AudioBuffer
fn audio_trim(buf: &AudioBuffer, start_frame: Int, end_frame: Int) -> AudioBuffer
fn audio_trim_silence(buf: &AudioBuffer, threshold: Int) -> AudioBuffer
fn audio_crossfade(a: &AudioBuffer, b: &AudioBuffer, fade_frames: Int) -> AudioBuffer
fn audio_pan(buf: &AudioBuffer, pan_per_mille: Int) -> AudioBuffer
fn audio_dc_remove(buf: &AudioBuffer) -> AudioBuffer
fn audio_sqrt_float(x: Float) -> Float
fn audio_fft_magnitudes(buf: &AudioBuffer, size: Int) -> List<Float>
fn audio_spectral_centroid(buf: &AudioBuffer, size: Int) -> Float
fn audio_pitch_hz(buf: &AudioBuffer, min_hz: Float, max_hz: Float) -> Float
fn audio_ln(x: Float) -> Float
fn audio_exp(x: Float) -> Float
fn audio_biquad_rbj(buf: &AudioBuffer, kind: Int, freq_hz: Float, q: Float, gain_db: Float) -> AudioBuffer
fn audio_bandpass(buf: &AudioBuffer, freq_hz: Float, q: Float) -> AudioBuffer
fn audio_notch(buf: &AudioBuffer, freq_hz: Float, q: Float) -> AudioBuffer
fn audio_peaking(buf: &AudioBuffer, freq_hz: Float, q: Float, gain_db: Float) -> AudioBuffer
fn audio_low_shelf(buf: &AudioBuffer, freq_hz: Float, q: Float, gain_db: Float) -> AudioBuffer
fn audio_high_shelf(buf: &AudioBuffer, freq_hz: Float, q: Float, gain_db: Float) -> AudioBuffer
fn audio_resample_sinc(buf: &AudioBuffer, new_sample_rate: Int, half_width: Int) -> AudioBuffer
fn audio_mulaw_encode_sample(sample: Int) -> Int
fn audio_mulaw_decode_sample(code: Int) -> Int
fn audio_alaw_encode_sample(sample: Int) -> Int
fn audio_alaw_decode_sample(code: Int) -> Int
fn audio_g711_encode(buf: &AudioBuffer, law: Int) -> String
fn audio_g711_decode(data: &String, law: Int, sample_rate: Int, channels: Int) -> AudioBuffer
fn audio_midi_vlq(value: Int) -> String
fn audio_u16be(v: Int) -> String
fn audio_u32be(v: Int) -> String
fn audio_midi_encode(notes: &List<AudioMidiNote>, tempo_bpm: Int) -> String
fn audio_read_u16be(data: &String, at: Int) -> Int
fn audio_read_u32be(data: &String, at: Int) -> Int
fn audio_midi_decode(data: &String) -> Option<AudioMidiFile>
fn audio_empty_floats() -> List<Float>
fn audio_mfcc(buf: &AudioBuffer, fft_size: Int, filters: Int, count: Int) -> List<Float>
fn audio_bw_new() -> AudioBitWriter
fn audio_bw_write(bw: &mut AudioBitWriter, value: Int, bits: Int) -> Unit
fn audio_bw_write_signed(bw: &mut AudioBitWriter, value: Int, bits: Int) -> Unit
fn audio_bw_unary(bw: &mut AudioBitWriter, quotient: Int) -> Unit
fn audio_bw_align(bw: &mut AudioBitWriter) -> Unit
fn audio_bytes_to_string(bytes: &List<Int>) -> String
fn audio_br_read(br: &mut AudioBitReader, bits: Int) -> Int
fn audio_br_read_signed(br: &mut AudioBitReader, bits: Int) -> Int
fn audio_br_unary(br: &mut AudioBitReader) -> Int
fn audio_br_align(br: &mut AudioBitReader) -> Unit
fn audio_crc8(data: &String, start: Int, len: Int) -> Int
fn audio_crc8_bytes(bytes: &List<Int>) -> Int
fn audio_crc16(data: &String, start: Int, len: Int) -> Int
fn audio_crc16_bytes(bytes: &List<Int>) -> Int
fn audio_flac_write_coded_number(bw: &mut AudioBitWriter, value: Int) -> Unit
fn audio_flac_skip_coded_number( br: &mut AudioBitReader) -> Bool
fn audio_flac_fixed_residual(samples: &List<Int>, order: Int) -> List<Int>
fn audio_flac_zigzag(v: Int) -> Int
fn audio_flac_best_rice(residual: &List<Int>, raw_bps: Int) -> List<Int>
fn audio_flac_write_residual(bw: &mut AudioBitWriter, residual: &List<Int>, param: Int) -> Unit
fn audio_flac_write_subframe(bw: &mut AudioBitWriter, samples: &List<Int>) -> Unit
fn audio_flac_encode(buf: &AudioBuffer) -> String
fn audio_flac_info(data: &String) -> AudioFlacInfo
fn audio_flac_read_residual(br: &mut AudioBitReader, blocksize: Int, order: Int, out: &mut List<Int>) -> Bool
fn audio_flac_read_subframe(br: &mut AudioBitReader, blocksize: Int, bps: Int, out: &mut List<Int>) -> Bool
fn audio_flac_to_16(v: Int, bps: Int) -> Int
fn audio_flac_decode(data: &String) -> Option<AudioBuffer>
fn audio_decision_unknown(reason: Int) -> AudioCodecDecision
fn audio_mp3_bitrate(version: Int, index: Int) -> Int
fn audio_mp3_inspect(data: &String) -> AudioCodecDecision
fn audio_aac_adts_inspect(data: &String) -> AudioCodecDecision
fn audio_codec_decide(data: &String) -> AudioCodecDecision
fn audio_md5_left_rotate(x: Int, s: Int) -> Int
fn audio_md5_bytes(bytes: &List<Int>) -> List<Int>
fn audio_flac_pcm_md5(buf: &AudioBuffer) -> List<Int>
fn audio_bytes_hex(bytes: &List<Int>) -> String
fn audio_flac_empty_ints() -> List<Int>
fn audio_flac_empty_rice() -> AudioFlacRice
fn audio_flac_best_partitioned_rice( residual: &List<Int>, blocksize: Int, order: Int) -> AudioFlacRice
fn audio_flac_write_partitioned_residual( bw: &mut AudioBitWriter, residual: &List<Int>, blocksize: Int, order: Int, rice: &AudioFlacRice) -> Unit
fn audio_flac_wasted_bits(samples: &List<Int>, bps: Int) -> Int
fn audio_round_float(x: Float) -> Int
fn audio_flac_apodization_windows() -> List<String>
fn audio_flac_apodization_window(kind: Int, i: Int, n: Int) -> Float
fn audio_flac_plan_subframe_windows( samples: &List<Int>, bps: Int, search: Bool) -> AudioFlacPlan
fn audio_flac_plan_subframe_mode( samples: &List<Int>, bps: Int, mode: Int) -> AudioFlacPlan
fn audio_flac_plan_subframe(samples: &List<Int>, bps: Int) -> AudioFlacPlan
fn audio_flac_write_plan(bw: &mut AudioBitWriter, samples: &List<Int>, bps: Int, plan: &AudioFlacPlan) -> Unit
fn audio_flac_encode_parts_mode(buf: &AudioBuffer, search: Bool) -> List<String>
fn audio_flac_encode_parts_block(buf: &AudioBuffer, mode: Int, blocksize: Int) -> List<String>
fn audio_flac_encode_parts(buf: &AudioBuffer) -> List<String>
fn audio_flac_encode_lpc_mode(buf: &AudioBuffer, search: Bool) -> String
fn audio_flac_encode_lpc(buf: &AudioBuffer) -> String
fn audio_flac_encode_lpc_apodization( buf: &AudioBuffer) -> String
fn audio_flac_exhaustive_blocksizes() -> List<Int>
fn audio_flac_encode_exhaustive( buf: &AudioBuffer) -> String
fn audio_flac_streaminfo_md5(data: &String) -> List<Int>
fn audio_flac_decode_verified(data: &String) -> Option<AudioBuffer>
fn audio_ogg_crc32(bytes: &List<Int>) -> Int
fn audio_ogg_page(packet: &String, header_type: Int, granule: Int, serial: Int, sequence: Int) -> String
fn audio_flac_encode_ogg_mode(buf: &AudioBuffer, search: Bool) -> String
fn audio_flac_encode_ogg_parts(buf: &AudioBuffer, parts: List<String>, blocksize: Int) -> String
fn audio_flac_encode_ogg(buf: &AudioBuffer) -> String
fn audio_flac_encode_ogg_apodization( buf: &AudioBuffer) -> String
fn audio_flac_encode_ogg_exhaustive( buf: &AudioBuffer) -> String
fn audio_flac_decode_ogg(data: &String) -> Option<AudioBuffer>
fn audio_flac_blocks(data: &String) -> AudioFlacBlocks
fn audio_flac_be32(data: &String, at: Int) -> Int
fn audio_flac_be64(data: &String, at: Int) -> Int
fn audio_flac_seektable(data: &String) -> List<AudioFlacSeekPoint>
fn audio_flac_pictures(data: &String) -> List<AudioFlacPicture>
fn audio_flac_cuesheet(data: &String) -> Option<AudioFlacCuesheet>
fn audio_flac_put_be32(pieces: &mut List<String>, value: Int) -> Unit
fn audio_flac_put_be64(pieces: &mut List<String>, value: Int) -> Unit
fn audio_flac_block_bytes(kind: Int, body: &String, last: Bool) -> String
fn audio_flac_with_metadata( data: &String, seekpoints: &List<AudioFlacSeekPoint>, cuesheet: Option<AudioFlacCuesheet>, pictures: &List<AudioFlacPicture>) -> String
fn audio_flac_libflac_blocksizes() -> List<Int>
fn audio_flac_encode_libflac_search( buf: &AudioBuffer) -> String
fn audio_flac_encode_ogg_libflac_search( buf: &AudioBuffer) -> String
fn audio27_index_unknown(format: Int, reason: Int) -> AudioFrameIndex
fn audio27_copy_ints(xs: &List<Int>) -> List<Int>
fn audio27_index_copy(index: &AudioFrameIndex) -> AudioFrameIndex
fn audio_frame_index_trimmed_samples( index: &AudioFrameIndex) -> Int
fn audio_mp3_frame_index(data: &String) -> AudioFrameIndex
fn audio_aac_adts_frame_index(data: &String) -> AudioFrameIndex
fn audio_codec_frame_index(data: &String) -> AudioFrameIndex
fn audio27_u32be(data: &String, at: Int) -> Int
fn audio27_u16be(data: &String, at: Int) -> Int
fn audio27_box_type(data: &String, at: Int) -> String
fn audio27_descriptor_len(data: &String, pos: Int, end: Int) -> List<Int>
fn audio27_mp4_esds(data: &String, start: Int, end: Int, info: &mut AudioMp4Info) -> Unit
fn audio27_mp4_stsd(data: &String, start: Int, end: Int, info: &mut AudioMp4Info) -> Unit
fn audio27_mp4_walk(data: &String, start: Int, end: Int, depth: Int, info: &mut AudioMp4Info) -> Unit
fn audio27_mp4_copy(info: &AudioMp4Info) -> AudioMp4Info
fn audio_mp4_inspect(data: &String) -> AudioMp4Info
fn audio28_aac_sf_codes() -> List<Int>
fn audio28_aac_sf_bits() -> List<Int>
fn audio28_aac_codes1() -> List<Int>
fn audio28_aac_bits1() -> List<Int>
fn audio28_aac_codes2() -> List<Int>
fn audio28_aac_bits2() -> List<Int>
fn audio28_aac_codes3() -> List<Int>
fn audio28_aac_bits3() -> List<Int>
fn audio28_aac_codes4() -> List<Int>
fn audio28_aac_bits4() -> List<Int>
fn audio28_aac_codes5() -> List<Int>
fn audio28_aac_bits5() -> List<Int>
fn audio28_aac_codes6() -> List<Int>
fn audio28_aac_bits6() -> List<Int>
fn audio28_aac_codes7() -> List<Int>
fn audio28_aac_bits7() -> List<Int>
fn audio28_aac_codes8() -> List<Int>
fn audio28_aac_bits8() -> List<Int>
fn audio28_aac_codes9() -> List<Int>
fn audio28_aac_bits9() -> List<Int>
fn audio28_aac_codes10() -> List<Int>
fn audio28_aac_bits10() -> List<Int>
fn audio28_aac_codes11() -> List<Int>
fn audio28_aac_bits11() -> List<Int>
fn audio28_aac_swb_long_0() -> List<Int>
fn audio28_aac_swb_long_1() -> List<Int>
fn audio28_aac_swb_long_2() -> List<Int>
fn audio28_aac_swb_long_3() -> List<Int>
fn audio28_aac_swb_long_4() -> List<Int>
fn audio28_aac_swb_long_5() -> List<Int>
fn audio28_aac_swb_long_6() -> List<Int>
fn audio28_aac_swb_long_7() -> List<Int>
fn audio28_aac_swb_long_8() -> List<Int>
fn audio28_aac_swb_long_9() -> List<Int>
fn audio28_aac_swb_long_10() -> List<Int>
fn audio28_aac_swb_long_11() -> List<Int>
fn audio28_aac_swb_long_12() -> List<Int>
fn audio28_aac_swb_short_0() -> List<Int>
fn audio28_aac_swb_short_1() -> List<Int>
fn audio28_aac_swb_short_2() -> List<Int>
fn audio28_aac_swb_short_3() -> List<Int>
fn audio28_aac_swb_short_4() -> List<Int>
fn audio28_aac_swb_short_5() -> List<Int>
fn audio28_aac_swb_short_6() -> List<Int>
fn audio28_aac_swb_short_7() -> List<Int>
fn audio28_aac_swb_short_8() -> List<Int>
fn audio28_aac_swb_short_9() -> List<Int>
fn audio28_aac_swb_short_10() -> List<Int>
fn audio28_aac_swb_short_11() -> List<Int>
fn audio28_aac_swb_short_12() -> List<Int>
fn audio28_aac_rates() -> List<Int>
fn audio28_aac_config_channels(config: Int) -> Int
fn audio28_aac_channel_order(config: Int) -> List<Int>
fn audio28_aac_swb(rate_idx: Int, short: Bool) -> List<Int>
fn audio28_aac_book_codes(book: Int) -> List<Int>
fn audio28_aac_book_bits(book: Int) -> List<Int>
fn audio28_bessel_i0(x: Float) -> Float
fn audio28_aac_half_window(shape: Int, n: Int) -> List<Float>
fn audio28_aac_decoder_new(rate_idx: Int, channels: Int, profile: Int) -> Audio28AacDecoder
fn audio28_aac_huff(dec: &Audio28AacDecoder, br: &mut AudioBitReader, book: Int) -> Int
fn audio28_aac_pow43(dec: &mut Audio28AacDecoder, q: Int) -> Float
fn audio28_aac_rand(dec: &mut Audio28AacDecoder) -> Float
fn audio28_aac_ics_empty() -> Audio28AacIcs
fn audio28_aac_parse_ics(dec: &mut Audio28AacDecoder, br: &mut AudioBitReader) -> Audio28AacIcs
fn audio28_aac_zeros24() -> List<Int>
fn audio28_aac_channel_empty() -> Audio28AacChannel
fn audio28_aac_zero_rows(rows: Int, cols: Int) -> List<List<Int>>
fn audio28_copy_floats(xs: &List<Float>) -> List<Float>
fn audio28_aac_channel_stream( dec: &mut Audio28AacDecoder, br: &mut AudioBitReader, common_window: Bool, shared_ics: &Audio28AacIcs) -> Audio28AacChannel
fn audio28_aac_tuple(dec: &Audio28AacDecoder, br: &mut AudioBitReader, cb: Int, idx: Int, coef: &mut List<Int>, k: Int) -> Unit
fn audio28_aac_escape(br: &mut AudioBitReader) -> Int
fn audio28_aac_dequant(dec: &mut Audio28AacDecoder, ch: &mut Audio28AacChannel, ics: &Audio28AacIcs) -> Unit
fn audio28_aac_pns(dec: &mut Audio28AacDecoder, ch: &mut Audio28AacChannel, ics: &Audio28AacIcs) -> Unit
fn audio28_aac_tns(dec: &Audio28AacDecoder, ch: &mut Audio28AacChannel, ics: &Audio28AacIcs) -> Unit
fn audio28_aac_imdct(dec: &Audio28AacDecoder, spec: &List<Float>, n: Int) -> List<Float>
fn audio28_aac_window(dec: &Audio28AacDecoder, shape: Int, n: Int) -> List<Float>
fn audio28_aac_synth(dec: &mut Audio28AacDecoder, ch_idx: Int, ch: &Audio28AacChannel, ics: &Audio28AacIcs) -> List<Int>
fn audio28_aac_ensure_channels( dec: &mut Audio28AacDecoder, channels: Int) -> Unit
fn audio28_aac_channel_ics(ch: &Audio28AacChannel) -> Audio28AacIcs
fn audio28_aac_cpe(dec: &mut Audio28AacDecoder, br: &mut AudioBitReader, first_ch: Int, out: &mut List<List<Int>>) -> Unit
fn audio28_aac_sce(dec: &mut Audio28AacDecoder, br: &mut AudioBitReader, first_ch: Int, out: &mut List<List<Int>>) -> Unit
fn audio28_aac_pce(dec: &mut Audio28AacDecoder, br: &mut AudioBitReader) -> Int
fn audio28_aac_raw_block(dec: &mut Audio28AacDecoder, br: &mut AudioBitReader, out: &mut List<List<Int>>) -> Int
fn audio28_aac_info_unknown(reason: Int) -> AudioAacInfo
fn audio28_id3v2_len(data: &String) -> Int
fn audio28_hex_value(byte: Int) -> Int
fn audio28_itunsmpb_fields(data: &String, start: Int) -> List<Int>
fn audio28_itunsmpb_search(data: &String) -> List<Int>
fn audio28_aac_append_frame( buf: &mut AudioBuffer, frame: &List<List<Int>>, channels: Int) -> Unit
fn audio28_aac_decode_adts(data: &String, buf: &mut AudioBuffer) -> AudioAacInfo
fn audio28_aac_decode_adif(data: &String, buf: &mut AudioBuffer) -> AudioAacInfo
fn audio28_aac_pce_body(dec: &mut Audio28AacDecoder, br: &mut AudioBitReader) -> Int
fn audio28_mp4_u32(data: &String, at: Int) -> Int
fn audio28_mp4_box_type(data: &String, at: Int) -> String
fn audio28_mp4_walk(data: &String, start: Int, end: Int, mp4: &mut Audio28Mp4Aac, depth: Int) -> Unit
fn audio28_mp4_esds(data: &String, start: Int, end: Int, mp4: &mut Audio28Mp4Aac) -> Unit
fn audio28_mp4_asc(data: &String, start: Int, end: Int, mp4: &mut Audio28Mp4Aac) -> Unit
fn audio28_mp4_parse(data: &String) -> Audio28Mp4Aac
fn audio28_aac_decode_mp4(data: &String, buf: &mut AudioBuffer) -> AudioAacInfo
fn audio28_aac_decode_any(data: &String, buf: &mut AudioBuffer) -> AudioAacInfo
fn audio_aac_decode(data: &String) -> Option<AudioBuffer>
fn audio_aac_info(data: &String) -> AudioAacInfo
fn audio_aac_decode_trimmed(data: &String) -> Option<AudioBuffer>
fn audio28_mp3_slen(scalefac_compress: Int, which: Int) -> Int
fn audio28_copy_int_rows(rows: &List<List<Int>>) -> List<List<Int>>
fn audio_mp3_side_info(data: &String) -> AudioMp3SideInfo
fn audio_mp3_imdct(spec: &List<Float>, block_type: Int) -> List<Float>
fn audio28_hex_field(text: &String, index: Int) -> Int
fn audio28_gapless_walk(data: &String, start: Int, end: Int, depth: Int, state: &mut Audio28GaplessState) -> Unit
fn audio_mp4_gapless(data: &String) -> AudioMp4Gapless
fn audio29_mp3_sfb(kind: Int, sr_idx: Int) -> List<Int>
fn audio29_mp3_huff_0() -> List<Int>
fn audio29_mp3_huff_1() -> List<Int>
fn audio29_mp3_huff_2() -> List<Int>
fn audio29_mp3_huff_3() -> List<Int>
fn audio29_mp3_huff_5() -> List<Int>
fn audio29_mp3_huff_6() -> List<Int>
fn audio29_mp3_huff_7() -> List<Int>
fn audio29_mp3_huff_8() -> List<Int>
fn audio29_mp3_huff_9() -> List<Int>
fn audio29_mp3_huff_10() -> List<Int>
fn audio29_mp3_huff_11() -> List<Int>
fn audio29_mp3_huff_12() -> List<Int>
fn audio29_mp3_huff_13() -> List<Int>
fn audio29_mp3_huff_15() -> List<Int>
fn audio29_mp3_huff_16() -> List<Int>
fn audio29_mp3_huff_24() -> List<Int>
fn audio29_mp3_huff_tabs() -> List<Int>
fn audio29_mp3_huff_index() -> List<Int>
fn audio29_mp3_linbits() -> List<Int>
fn audio29_mp3_quad_a() -> List<Int>
fn audio29_mp3_quad_b() -> List<Int>
fn audio29_mp3_synth_window() -> List<Float>
fn audio_mp3_info(data: &String) -> AudioMp3Info
fn audio29_mp3_decoder_new() -> Audio29Mp3Decoder
fn audio29_mp3_pow43(dec: &mut Audio29Mp3Decoder, x: Int) -> Float
fn audio29_mp3_peek(data: &List<Int>, br: &Audio29Mp3Bits, n: Int) -> Int
fn audio29_mp3_read(data: &List<Int>, br: &mut Audio29Mp3Bits, n: Int) -> Int
fn audio29_mp3_shr3(v: Int) -> Int
fn audio29_mp3_granule_empty() -> Audio29Mp3Granule
fn audio29_mp3_partitions(kind: Int) -> List<Int>
fn audio29_mp3_scalefactors( data: &List<Int>, br: &mut Audio29Mp3Bits, gr: &Audio29Mp3Granule, version: Int, intensity: Bool, channel: Int, ms_stereo: Bool, ist_pos: &mut List<Int>, ist_base: Int) -> List<Float>
fn audio29_mp3_huffman(dec: &mut Audio29Mp3Decoder, data: &List<Int>, br: &mut Audio29Mp3Bits, gr: &Audio29Mp3Granule, scf: &List<Float>, grbuf: &mut List<Float>, dst_base: Int, limit: Int) -> Unit
fn audio29_mp3_stereo(grbuf: &mut List<Float>, gr: &Audio29Mp3Granule, ist_pos: &mut List<Int>, ist_base: Int, version: Int, ms_stereo: Bool, intensity: Bool, right_compress: Int) -> Unit
fn audio29_mp3_reorder(grbuf: &mut List<Float>, base: Int, sfb: &List<Int>, sfb_base: Int) -> Unit
fn audio29_mp3_antialias(grbuf: &mut List<Float>, base: Int, nbands: Int) -> Unit
fn audio29_mp3_dct3_9(y: &mut List<Float>) -> Unit
fn audio29_mp3_imdct36(dec: &mut Audio29Mp3Decoder, grbuf: &mut List<Float>, base: Int, ovl_base: Int, window_kind: Int, nbands: Int) -> Unit
fn audio29_mp3_idct3(x0: Float, x1: Float, x2: Float, dst: &mut List<Float>) -> Unit
fn audio29_mp3_imdct12(dec: &mut Audio29Mp3Decoder, tmp: &List<Float>, w: Int, grbuf: &mut List<Float>, dst: Int, ovl: Int) -> Unit
fn audio29_mp3_imdct_short(dec: &mut Audio29Mp3Decoder, grbuf: &mut List<Float>, base: Int, ovl_base: Int, nbands: Int) -> Unit
fn audio29_mp3_imdct_granule( dec: &mut Audio29Mp3Decoder, grbuf: &mut List<Float>, base: Int, channel: Int, block_type: Int, n_long_bands: Int) -> Unit
fn audio29_mp3_dct_ii(grbuf: &mut List<Float>, base: Int) -> Unit
fn audio29_mp3_scale_pcm(sample: Float) -> Int
fn audio29_mp3_synth_pair(lins: &List<Float>, z: Int, out: &mut List<Int>, out_at: Int) -> Unit
fn audio29_mp3_synth(dec: &Audio29Mp3Decoder, grbuf: &List<Float>, step: Int, lins: &mut List<Float>, lins_base: Int, out: &mut List<Int>, out_base: Int) -> Unit
fn audio29_mp3_synth_granule( dec: &mut Audio29Mp3Decoder, grbuf: &mut List<Float>, out: &mut List<Int>) -> Unit
fn audio29_mp3_frame_failed(mode: Int, mode_ext: Int, main_data_begin: Int) -> Audio29Mp3Frame
fn audio29_mp3_parse_frame(data: &String, pos: Int, frame_len: Int, version: Int, rate_idx: Int, channels: Int) -> Audio29Mp3Frame
fn audio_mp3_decode(data: &String) -> Option<AudioBuffer>
fn audio_mp3_decode_trimmed(data: &String) -> Option<AudioBuffer>
fn audio33_mpeg_bitrate(version: Int, layer: Int, index: Int) -> Int
fn audio33_mpeg_rate(version: Int, rate_index: Int) -> Int
fn audio33_mpeg_samples(version: Int, layer: Int) -> Int
fn audio33_mpeg_frame_len(version: Int, layer: Int, bitrate: Int, rate: Int, padding: Int) -> Int
fn audio33_free_header_at(data: &String, pos: Int, version: Int, layer: Int, rate_index: Int, channel_mode: Int) -> Bool
fn audio33_stream_end(data: &String) -> Int
fn audio33_free_len(data: &String, pos: Int, version: Int, layer: Int, rate_index: Int, channel_mode: Int) -> Int
fn audio33_crc16_bits(data: &String, start_bit: Int, nbits: Int, crc_in: Int) -> Int
fn audio33_derived_bitrate(frame_len: Int, rate: Int, samples: Int) -> Int
fn audio33_l2_table(version: Int, rate: Int, bitrate: Int, channels: Int) -> Int
fn audio33_l2_sblimit(table: Int) -> Int
fn audio33_l2_alloc_width(table: Int, sb: Int) -> Int
fn audio33_l2_levels(table: Int, sb: Int, alloc: Int) -> Int
fn audio33_bound(mode: Int, mode_ext: Int) -> Int
fn audio33_read_bits(data: &String, pos_bit: Int, n: Int) -> Int
fn audio33_mpeg_crc_ok(data: &String, pos: Int, frame_len: Int) -> Bool
fn audio_mpeg_info(data: &String) -> AudioMpegInfo
fn audio33_scalefactor(index: Int) -> Float
fn audio33_mpeg12_decode(data: &String, index: &AudioFrameIndex) -> Option<AudioBuffer>
fn audio33_flush_pending(dec: &mut Audio29Mp3Decoder, pending: &mut List<Float>, buf: &mut AudioBuffer, channels: Int) -> Unit
```
