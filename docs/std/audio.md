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
std/media_session.yev). Codecs: FLAC encode/decode,
AAC-LC decode (ADTS/ADIF/MP4), MPEG audio Layer
I/II/III decode including free-format streams and
CRC verification (audio_mpeg_info reports layer,
free-format and CRC-protected frames). This layer
makes and inspects the samples. (std/media.yev has a broader
media toolkit; this package is the focused audio one.)

Volume/gain arguments are per-mille (1000 = unity) and are
clamped to 0..2000 unless stated; sample values always clamp
to the 16-bit range instead of wrapping.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, the example below imports:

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

## Constants

`AUDIO_WAVE_SINE`, `AUDIO_WAVE_SQUARE`, `AUDIO_WAVE_SAW`, `AUDIO_WAVE_TRIANGLE`, `AUDIO_WAVE_NOISE`, `AUDIO_SAMPLE_MAX`, `AUDIO_SAMPLE_MIN`, `AUDIO_FILTER_LOWPASS`, `AUDIO_FILTER_HIGHPASS`

## Functions

80 top-level functions. Methods on the types above are documented by their declarations in `std/audio.yev` and by `yevc doc std/audio.yev`.

```text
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
```
