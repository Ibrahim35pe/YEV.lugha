# `std/sound.yev`

YEV sound library (written in YEV): composition and
display analysis above std/audio.yev.

std/audio.yev owns synthesis primitives and codecs
(WAV/FLAC/MP3/AAC/MIDI); this unit adds what a music or
media app needs above them: chords and arpeggios from
MIDI notes, a tiny drum kit (kick/snare/hat synthesised
from pitch-drop sine and filtered noise), a step beat
sequencer, a melody-with-chords song builder, and the
waveform-peak / spectrum-bar reductions a player UI
draws. Everything is pure PCM in AudioBuffer; playback
itself is the platform adapter's job (Android bridge
FLAG_PLAY_TONE feeds these samples to AudioTrack).

Honest scope: no sampled instruments, no effects rack
beyond what audio.yev already has, mono composition
(stereo is audio_stereo in audio.yev).

## Status

**(3) not yet complete in the documents' full sense** — component `audio`; audit basis: media expansion: host-verified synthesis; device playback proof pending. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/sound.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/sound.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/sound.yev (see docs/std/sound.md).
// Build and run: yevc run examples/std/sound.yev
// Expected stdout:
// chord_ms=400
// beat_ms=640
// peaks=8
// note=C4
import "../../std/sound.yev";

fn main() -> Int {
    let triad: List<Int> = [60, 64, 67];
    let chord = snd_chord(&triad, 400, 8000, 700,
                          AUDIO_WAVE_SINE);
    println("chord_ms="
        + to_string(audio_duration_ms(&chord)));
    let steps: List<Int> = [1, 0, 2, 0];
    let beat = snd_beat(&steps, 160, 8000, 800);
    println("beat_ms="
        + to_string(audio_duration_ms(&beat)));
    println("peaks="
        + to_string(snd_waveform_peaks(&chord, 8).len()));
    println("note=" + snd_note_name(60));
    return 0;
}
```

Output:

```output
chord_ms=400
beat_ms=640
peaks=8
note=C4
```

## Constants

`SND_DRUM_KICK`, `SND_DRUM_SNARE`, `SND_DRUM_HAT`

## Functions

11 top-level functions. Methods on the types above are documented by their declarations in `std/sound.yev` and by `yevc doc std/sound.yev`.

```text
fn snd_abs(v: Int) -> Int
fn snd_chord(midis: &List<Int>, duration_ms: Int, sample_rate: Int, volume_per_mille: Int, wave: Int) -> AudioBuffer
fn snd_arpeggio(midis: &List<Int>, note_ms: Int, sample_rate: Int, volume_per_mille: Int, wave: Int) -> AudioBuffer
fn snd_drum(kind: Int, sample_rate: Int, volume_per_mille: Int) -> AudioBuffer
fn snd_beat(steps: &List<Int>, step_ms: Int, sample_rate: Int, volume_per_mille: Int) -> AudioBuffer
fn snd_song(melody: &List<Int>, chord_roots: &List<Int>, note_ms: Int, chord_ms: Int, sample_rate: Int, volume_per_mille: Int) -> AudioBuffer
fn snd_waveform_peaks(buf: &AudioBuffer, buckets: Int) -> List<Int>
fn snd_spectrum_bars(buf: &AudioBuffer, bars: Int) -> List<Int>
fn snd_note_name(midi: Int) -> String
fn snd_polish(buf: &AudioBuffer) -> AudioBuffer
fn snd_song_polished(melody: &List<Int>, chord_roots: &List<Int>, note_ms: Int, chord_ms: Int, sample_rate: Int, volume_per_mille: Int) -> AudioBuffer
```
