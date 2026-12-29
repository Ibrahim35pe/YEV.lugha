# `std/media.yev`

YEV media engine (written in YEV): audio synthesis and analysis,
WAV encode/decode, BMP image encode/decode, and image operations
on the gfx canvas.

Audio is 16-bit PCM samples in List<Int> (range -32768..32767).
Tones (sine/square/saw/triangle/noise), ADSR envelopes, mixing,
fades and normalisation are pure functions over sample lists;
media_wav_encode/decode convert to/from real RIFF/WAVE bytes
(8-bit and 16-bit PCM, any channel count, extra chunks skipped)
that any player can open, and media_wav_save/load go through
files. There is no audio device here: playback is a platform
backend's job, this layer produces and inspects the samples.

Images ride on std/gfx.yev canvases. BMP is 24-bit uncompressed
(the universally readable variant); decoding also accepts
32-bit and top-down rows. Image ops return new canvases and
never mutate their input.

## Status

**(3) not yet complete in the documents' full sense** — component `media`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/media.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/media.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/media.yev (see docs/std/media.md).
// Build and run: yevc run examples/std/media.yev
// Expected stdout:
// samples=80
// silence=80
// clamp=-32768
import "../../std/media.yev";

fn main() -> Int {
    let tone = media_tone(440, 10, 8000, 500, 0);
    println("samples=" + to_string(tone.len()));
    println("silence=" + to_string(media_silence(10, 8000).len()));
    println("clamp=" + to_string(media_clamp_sample(0 - 99999)));
    return 0;
}
```

Output:

```output
samples=80
silence=80
clamp=-32768
```

## Types

- `struct WavData`
- `struct MediaBitWriter`
- `struct MediaBitReader`
- `struct MediaHuffman`
- `struct MediaPngImage`
- `struct MediaJpegBitWriter`
- `struct MediaJpegInfo`
- `struct MediaJpegImage`
- `struct MediaJpegHuff`
- `struct MediaJpegQuant`
- `struct MediaJpegBitReader`
- `struct MediaJpegArith`
- `struct MediaJpegDecoder`
- `struct MediaJpegMetadata`
- `struct MediaJpegLossless`
- `struct MediaJpegArithEnc`
- `struct MediaIccProfile`
- `struct MediaGifInfo`

## Constants

`MEDIA_WAVE_SINE`, `MEDIA_WAVE_SQUARE`, `MEDIA_WAVE_SAW`, `MEDIA_WAVE_TRIANGLE`, `MEDIA_WAVE_NOISE`, `MEDIA_SAMPLE_MAX`, `MEDIA_SAMPLE_MIN`

## Functions

269 top-level functions. Methods on the types above are documented by their declarations in `std/media.yev` and by `yevc doc std/media.yev`.

```text
fn media_join_pieces(parts: List<String>) -> String
fn media_slice_boundary(data: &String, at: Int) -> Bool
fn media_byte_slice(data: &String, start: Int, end: Int) -> String
fn media_clamp_sample(v: Int) -> Int
fn media_abs_int(v: Int) -> Int
fn media_sin(x: Float) -> Float
fn media_sqrt(x: Float) -> Float
fn media_tone(frequency_hz: Int, duration_ms: Int, sample_rate: Int, volume_per_mille: Int, wave_kind: Int) -> List<Int>
fn media_silence(duration_ms: Int, sample_rate: Int) -> List<Int>
fn media_concat(a: &List<Int>, b: &List<Int>) -> List<Int>
fn media_mix(a: &List<Int>, b: &List<Int>, gain_a_per_mille: Int, gain_b_per_mille: Int) -> List<Int>
fn media_gain(samples: &List<Int>, gain_per_mille: Int) -> List<Int>
fn media_envelope(samples: &List<Int>, attack_ms: Int, decay_ms: Int, sustain_per_mille: Int, release_ms: Int, sample_rate: Int) -> List<Int>
fn media_fade_in(samples: &List<Int>, fade_ms: Int, sample_rate: Int) -> List<Int>
fn media_fade_out(samples: &List<Int>, fade_ms: Int, sample_rate: Int) -> List<Int>
fn media_peak(samples: &List<Int>) -> Int
fn media_rms(samples: &List<Int>) -> Int
fn media_is_silent(samples: &List<Int>, threshold: Int) -> Bool
fn media_zero_crossings(samples: &List<Int>) -> Int
fn media_estimate_freq(samples: &List<Int>, sample_rate: Int) -> Int
fn media_normalize(samples: &List<Int>, target_peak: Int) -> List<Int>
fn media_duration_ms(wav: &WavData) -> Int
fn media_channel(wav: &WavData, channel: Int) -> List<Int>
fn media_stereo(left: &List<Int>, right: &List<Int>) -> List<Int>
fn media_u16le(v: Int) -> String
fn media_u32le(v: Int) -> String
fn media_read_u16le(data: &String, at: Int) -> Int
fn media_read_u32le(data: &String, at: Int) -> Int
fn media_tag_equals(data: &String, at: Int, tag: &String) -> Bool
fn media_wav_encode(samples: &List<Int>, sample_rate: Int, channels: Int) -> String
fn media_wav_decode(data: &String) -> Option<WavData>
fn media_wav_save(path: &String, samples: &List<Int>, sample_rate: Int, channels: Int) -> Bool
fn media_wav_load(path: &String) -> Option<WavData>
fn media_bmp_encode(canvas: &GfxCanvas) -> String
fn media_bmp_decode(data: &String) -> Option<GfxCanvas>
fn media_bmp_save(canvas: &GfxCanvas, path: &String) -> Bool
fn media_bmp_load(path: &String) -> Option<GfxCanvas>
fn media_image_grayscale(canvas: &GfxCanvas) -> GfxCanvas
fn media_image_invert(canvas: &GfxCanvas) -> GfxCanvas
fn media_image_brightness(canvas: &GfxCanvas, amount_per_mille: Int) -> GfxCanvas
fn media_image_flip_horizontal(canvas: &GfxCanvas) -> GfxCanvas
fn media_image_flip_vertical(canvas: &GfxCanvas) -> GfxCanvas
fn media_image_rotate90(canvas: &GfxCanvas) -> GfxCanvas
fn media_image_resize(canvas: &GfxCanvas, new_w: Int, new_h: Int) -> GfxCanvas
fn media_image_crop(canvas: &GfxCanvas, x0: Int, y0: Int, w: Int, h: Int) -> GfxCanvas
fn media_crc32(data: &String) -> Int
fn media_adler32(data: &String) -> Int
fn media_u32be(v: Int) -> String
fn media_png_chunk(kind: &String, data: &String) -> String
fn media_zlib_stored(raw: &String) -> String
fn media_png_encode(canvas: &GfxCanvas) -> String
fn media_png_save(canvas: &GfxCanvas, path: &String) -> Bool
fn media_copy_ints(values: &List<Int>) -> List<Int>
fn media_bw_new() -> MediaBitWriter
fn media_bw_bits(w: &mut MediaBitWriter, value: Int, count: Int) -> Unit
fn media_reverse_bits(value: Int, count: Int) -> Int
fn media_bw_code(w: &mut MediaBitWriter, code: Int, count: Int) -> Unit
fn media_bw_finish(w: &mut MediaBitWriter) -> String
fn media_huffman_codes(lengths: &List<Int>) -> List<Int>
fn media_fixed_lit_lengths() -> List<Int>
fn media_fixed_dist_lengths() -> List<Int>
fn media_length_symbol(length: Int) -> Int
fn media_length_base(symbol: Int) -> Int
fn media_length_extra_bits(symbol: Int) -> Int
fn media_dist_symbol(dist: Int) -> Int
fn media_dist_base(symbol: Int) -> Int
fn media_dist_extra_bits(symbol: Int) -> Int
fn media_deflate_hash(data: &String, at: Int) -> Int
fn media_deflate_compress(data: &String) -> String
fn media_br_new(data: &String) -> MediaBitReader
fn media_br_bits(r: &mut MediaBitReader, count: Int) -> Int
fn media_br_align_byte(r: &mut MediaBitReader) -> Unit
fn media_huffman_build(lengths: &List<Int>) -> MediaHuffman
fn media_huffman_decode(r: &mut MediaBitReader, h: &MediaHuffman) -> Int
fn media_inflate_block(r: &mut MediaBitReader, lit: &MediaHuffman, dist: &MediaHuffman, out: &mut List<Int>, max_out: Int) -> Bool
fn media_inflate_limited(data: &String, max_out: Int) -> Option<String>
fn media_inflate(data: &String) -> Option<String>
fn media_zlib_compress(raw: &String) -> String
fn media_zlib_decompress(data: &String) -> Option<String>
fn media_gzip_compress(raw: &String) -> String
fn media_gzip_member(data: &String, at: Int) -> (String, Int)
fn media_gzip_decompress(data: &String) -> Option<String>
fn media_png_paeth(a: Int, b: Int, c: Int) -> Int
fn media_png_filter_row(filter: Int, row: &List<Int>, prev: &List<Int>, bpp: Int) -> List<Int>
fn media_png_filter_score(filtered: &List<Int>) -> Int
fn media_png_encode_rows(w: Int, h: Int, color_type: Int, rows: &List<List<Int>>) -> String
fn media_png_encode_compressed(canvas: &GfxCanvas) -> String
fn media_png_encode_rgba(canvas: &GfxCanvas, alpha: &List<Int>) -> String
fn media_png_save_compressed(canvas: &GfxCanvas, path: &String) -> Bool
fn media_read_u32be(data: &String, at: Int) -> Int
fn media_png_channels(color_type: Int) -> Int
fn media_png_depth_ok(color_type: Int, depth: Int) -> Bool
fn media_png_sample(row: &List<Int>, index: Int, depth: Int) -> Int
fn media_png_scale(sample: Int, depth: Int) -> Int
fn media_png_decode(data: &String) -> Option<MediaPngImage>
fn media_png_decode_canvas(data: &String) -> Option<GfxCanvas>
fn media_png_load(path: &String) -> Option<MediaPngImage>
fn media_jpeg_zigzag() -> List<Int>
fn media_jpeg_quant_table(chroma: Bool, quality: Int) -> List<Int>
fn media_jpeg_huff_table(which: Int) -> (List<Int>, List<Int>)
fn media_jpeg_huff_codes(which: Int) -> (List<Int>, List<Int>)
fn media_jpeg_bw_new() -> MediaJpegBitWriter
fn media_jpeg_bw_bits(w: &mut MediaJpegBitWriter, code: Int, length: Int) -> Unit
fn media_jpeg_bw_finish(w: &mut MediaJpegBitWriter) -> String
fn media_jpeg_category(value: Int) -> Int
fn media_jpeg_bw_value(w: &mut MediaJpegBitWriter, value: Int, category: Int) -> Unit
fn media_jpeg_round(value: Float) -> Int
fn media_jpeg_clamp_byte(value: Int) -> Int
fn media_jpeg_cos_table() -> List<Float>
fn media_jpeg_dct_quantize(samples: &List<Int>, quant: &List<Int>, cos_table: &List<Float>) -> List<Int>
fn media_jpeg_encode_block(w: &mut MediaJpegBitWriter, coeffs: &List<Int>, dc_pred: Int, dc_codes: &List<Int>, dc_lengths: &List<Int>, ac_codes: &List<Int>, ac_lengths: &List<Int>) -> Int
fn media_jpeg_segment(marker: Int, payload: &String) -> String
fn media_jpeg_dqt_segment(table_id: Int, quant: &List<Int>) -> String
fn media_jpeg_dht_segment(class_and_id: Int, which: Int) -> String
fn media_jpeg_component_at(canvas: &GfxCanvas, x: Int, y: Int, component: Int) -> Int
fn media_jpeg_canvas_valid(canvas: &GfxCanvas) -> Bool
fn media_jpeg_encode(canvas: &GfxCanvas, quality: Int) -> String
fn media_jpeg_encode_gray(canvas: &GfxCanvas, quality: Int) -> String
fn media_jpeg_save(canvas: &GfxCanvas, path: &String, quality: Int) -> Bool
fn media_jpeg_save_gray(canvas: &GfxCanvas, path: &String, quality: Int) -> Bool
fn media_jpeg_info_error(message: &String) -> MediaJpegInfo
fn media_jpeg_clone_info(info: &MediaJpegInfo) -> MediaJpegInfo
fn media_jpeg_is_sof(marker: Int) -> Bool
fn media_jpeg_info(data: &String) -> MediaJpegInfo
fn media_jpeg_is_jpeg(data: &String) -> Bool
fn media_jpeg_huff_empty() -> MediaJpegHuff
fn media_jpeg_quant_empty() -> MediaJpegQuant
fn media_jpeg_huff_build(counts: &List<Int>, symbols: &List<Int>) -> MediaJpegHuff
fn media_jpeg_br_fail(r: &mut MediaJpegBitReader, message: &String) -> Unit
fn media_jpeg_br_fill(data: &String, r: &mut MediaJpegBitReader, want: Int) -> Unit
fn media_jpeg_br_bit(data: &String, r: &mut MediaJpegBitReader) -> Int
fn media_jpeg_br_bits(data: &String, r: &mut MediaJpegBitReader, count: Int) -> Int
fn media_jpeg_huff_decode(data: &String, r: &mut MediaJpegBitReader, table: &MediaJpegHuff) -> Int
fn media_jpeg_receive_extend(data: &String, r: &mut MediaJpegBitReader, size: Int) -> Int
fn media_jpeg_idct_block(dec: &mut MediaJpegDecoder, coeffs: &List<Int>, comp: Int, bx: Int, by: Int) -> Unit
fn media_jpeg_decode_block(data: &String, dec: &mut MediaJpegDecoder, r: &mut MediaJpegBitReader, comp: Int, bx: Int, by: Int) -> Bool
fn media_jpeg_take_marker(data: &String, r: &mut MediaJpegBitReader) -> Int
fn media_jpeg_decode_scan(data: &String, dec: &mut MediaJpegDecoder, r: &mut MediaJpegBitReader, scan_comps: &List<Int>) -> String
fn media_jpeg_coeff_at(dec: &MediaJpegDecoder, comp: Int, bx: Int, by: Int, k: Int) -> Int
fn media_jpeg_prog_refine_coeff(data: &String, dec: &mut MediaJpegDecoder, r: &mut MediaJpegBitReader, at: Int, al: Int) -> Unit
fn media_jpeg_prog_dc_first(data: &String, dec: &mut MediaJpegDecoder, r: &mut MediaJpegBitReader, comp: Int, bx: Int, by: Int, al: Int) -> Bool
fn media_jpeg_prog_dc_refine(data: &String, dec: &mut MediaJpegDecoder, r: &mut MediaJpegBitReader, comp: Int, bx: Int, by: Int, al: Int) -> Bool
fn media_jpeg_prog_ac_first(data: &String, dec: &mut MediaJpegDecoder, r: &mut MediaJpegBitReader, comp: Int, bx: Int, by: Int, ss: Int, se: Int, al: Int) -> Bool
fn media_jpeg_prog_ac_refine(data: &String, dec: &mut MediaJpegDecoder, r: &mut MediaJpegBitReader, comp: Int, bx: Int, by: Int, ss: Int, se: Int, al: Int) -> Bool
fn media_jpeg_arith_table() -> (List<Int>, List<Int>, List<Int>)
fn media_jpeg_arith_new(pos: Int) -> MediaJpegArith
fn media_jpeg_arith_fail(st: &mut MediaJpegArith, message: &String) -> Unit
fn media_jpeg_arith_byte(data: &String, st: &mut MediaJpegArith) -> Int
fn media_jpeg_arith_decode(data: &String, dec: &MediaJpegDecoder, st: &mut MediaJpegArith, kind: Int, index: Int) -> Int
fn media_jpeg_arith_dc_diff(data: &String, dec: &mut MediaJpegDecoder, st: &mut MediaJpegArith, comp: Int) -> Int
fn media_jpeg_arith_ac_value(data: &String, dec: &MediaJpegDecoder, st: &mut MediaJpegArith, comp: Int, k: Int, bin_in: Int, sign: Int) -> Int
fn media_jpeg_arith_block(data: &String, dec: &mut MediaJpegDecoder, st: &mut MediaJpegArith, comp: Int, bx: Int, by: Int) -> Bool
fn media_jpeg_arith_dc_first(data: &String, dec: &mut MediaJpegDecoder, st: &mut MediaJpegArith, comp: Int, bx: Int, by: Int, al: Int) -> Bool
fn media_jpeg_arith_dc_refine(data: &String, dec: &mut MediaJpegDecoder, st: &mut MediaJpegArith, comp: Int, bx: Int, by: Int, al: Int) -> Bool
fn media_jpeg_arith_ac_first(data: &String, dec: &mut MediaJpegDecoder, st: &mut MediaJpegArith, comp: Int, bx: Int, by: Int, ss: Int, se: Int, al: Int) -> Bool
fn media_jpeg_arith_ac_refine(data: &String, dec: &mut MediaJpegDecoder, st: &mut MediaJpegArith, comp: Int, bx: Int, by: Int, ss: Int, se: Int, al: Int) -> Bool
fn media_jpeg_arith_take_marker(data: &String, st: &mut MediaJpegArith) -> Int
fn media_jpeg_arith_reset(dec: &mut MediaJpegDecoder, st: &mut MediaJpegArith, scan_comps: &List<Int>, ss: Int, ah: Int) -> Unit
fn media_jpeg_decode_scan_arith(data: &String, dec: &mut MediaJpegDecoder, st: &mut MediaJpegArith, scan_comps: &List<Int>, ss: Int, se: Int, ah: Int, al: Int) -> String
fn media_jpeg_decode_scan_progressive(data: &String, dec: &mut MediaJpegDecoder, r: &mut MediaJpegBitReader, scan_comps: &List<Int>, ss: Int, se: Int, ah: Int, al: Int) -> String
fn media_jpeg_prog_render(dec: &mut MediaJpegDecoder) -> String
fn media_jpeg_sample_at(dec: &MediaJpegDecoder, comp: Int, x: Int, y: Int) -> Int
fn media_jpeg_ceil_div(a: Int, b: Int) -> Int
fn media_jpeg_clamp_sample(dec: &MediaJpegDecoder, value: Int) -> Int
fn media_jpeg_sample_to_byte(dec: &MediaJpegDecoder, value: Int) -> Int
fn media_jpeg_decode_result(data: &String) -> Result<MediaJpegImage, String>
fn media_jpeg_decode_result_inner(data: &String, allow_differential: Bool) -> Result<MediaJpegImage, String>
fn media_jpeg_decode(data: &String) -> Option<MediaJpegImage>
fn media_jpeg_decode_canvas(data: &String) -> Option<GfxCanvas>
fn media_jpeg_load(path: &String) -> Option<MediaJpegImage>
fn media_jpeg_clone_ints(values: &List<Int>) -> List<Int>
fn media_jpeg_metadata_error(message: &String) -> MediaJpegMetadata
fn media_jpeg_bytes_equal(data: &String, at: Int, text: &String) -> Bool
fn media_jpeg_exif_orientation(data: &String, seg: Int, seg_end: Int) -> Int
fn media_jpeg_metadata(data: &String) -> MediaJpegMetadata
fn media_jpeg_apply_orientation(canvas: &GfxCanvas, orientation: Int) -> GfxCanvas
fn media_jpeg_orient_image(image: MediaJpegImage, orientation: Int) -> MediaJpegImage
fn media_jpeg_decode_oriented(data: &String) -> Result<MediaJpegImage, String>
fn media_jpeg_predict(predictor: Int, ra: Int, rb: Int, rc: Int) -> Int
fn media_jpeg_lossless_scan(data: &String, dec: &mut MediaJpegLossless, pos: Int, scan_comps: &List<Int>, predictor: Int, point_transform: Int) -> (Int, Int, String)
fn media_jpeg_decode_lossless_result(data: &String) -> Result<MediaJpegImage, String>
fn media_jpeg_lossless_byte(value: Int, precision: Int) -> Int
fn media_jpeg_first_sof(data: &String) -> Int
fn media_jpeg_patch_dnl(data: &String) -> Option<String>
fn media_jpeg_lossless_dht_segment() -> String
fn media_jpeg_encode_lossless_planes(width: Int, height: Int, components: Int, precision: Int, predictor: Int, point_transform: Int, restart_interval: Int, samples: &List<Int>) -> String
fn media_jpeg_encode_lossless_ids(width: Int, height: Int, components: Int, precision: Int, predictor: Int, point_transform: Int, restart_interval: Int, samples: &List<Int>, ids: &List<Int>) -> String
fn media_jpeg_encode_lossless(canvas: &GfxCanvas, predictor: Int) -> String
fn media_jpeg_arith_enc_new() -> MediaJpegArithEnc
fn media_jpeg_arith_enc_emit(enc: &mut MediaJpegArithEnc, byte: Int) -> Unit
fn media_jpeg_arith_enc_emit_plus_one(enc: &mut MediaJpegArithEnc) -> Unit
fn media_jpeg_arith_enc_flush_stacked(enc: &mut MediaJpegArithEnc) -> Unit
fn media_jpeg_arith_encode(enc: &mut MediaJpegArithEnc, kind: Int, index: Int, value: Int) -> Unit
fn media_jpeg_arith_enc_finish(enc: &mut MediaJpegArithEnc) -> String
fn media_jpeg_arith_encode_dc_diff(enc: &mut MediaJpegArithEnc, tbl: Int, context: Int, diff: Int) -> Int
fn media_jpeg_arith_encode_ac_value(enc: &mut MediaJpegArithEnc, tbl: Int, bin_in: Int, k: Int, value: Int) -> Unit
fn media_jpeg_arith_encode_block(enc: &mut MediaJpegArithEnc, coeffs: &List<Int>, tbl: Int, dc_pred: Int, context: Int) -> (Int, Int)
fn media_jpeg_dct_quantize_prec(samples: &List<Int>, quant: &List<Int>, cos_table: &List<Float>, precision: Int) -> List<Int>
fn media_jpeg_dqt16_segment(table_id: Int, quant: &List<Int>) -> String
fn media_jpeg_encode_planes(width: Int, height: Int, components: Int, precision: Int, arithmetic: Bool, quality: Int, samples: &List<Int>) -> String
fn media_jpeg_encode_arithmetic(canvas: &GfxCanvas, quality: Int) -> String
fn media_icc_u32(profile: &String, at: Int) -> Int
fn media_icc_s15(profile: &String, at: Int) -> Float
fn media_icc_pow(base: Float, exponent: Float) -> Float
fn media_icc_error(message: &String) -> MediaIccProfile
fn media_icc_tag(profile: &String, signature: &String) -> Int
fn media_icc_xyz(profile: &String, signature: &String) -> (Float, Float, Float, Bool)
fn media_icc_trc_gamma(profile: &String, signature: &String) -> (Float, Bool)
fn media_icc_parse(profile: &String) -> MediaIccProfile
fn media_icc_srgb_encode(linear: Float) -> Int
fn media_icc_apply_to_srgb(canvas: &GfxCanvas, profile: &String) -> Result<GfxCanvas, String>
fn media_jpeg_decode_icc_srgb(data: &String) -> Result<MediaJpegImage, String>
fn media_jpeg_diff_category(diff: Int, bound_l: Int, bound_u: Int) -> Int
fn media_jpeg_arith_decode_bin(data: &String, st: &mut MediaJpegArith, index: Int, qe_table: &List<Int>, nl_table: &List<Int>, nm_table: &List<Int>) -> Int
fn media_jpeg_lossless_arith_context(da: Int, db: Int, bound_l: Int, bound_u: Int) -> (Int, Int)
fn media_jpeg_lossless_arith_diff_decode(data: &String, st: &mut MediaJpegArith, tbl: Int, da: Int, db: Int, bound_l: Int, bound_u: Int, qe_table: &List<Int>, nl_table: &List<Int>, nm_table: &List<Int>) -> Int
fn media_jpeg_lossless_arith_diff_encode(enc: &mut MediaJpegArithEnc, tbl: Int, da: Int, db: Int, diff: Int) -> Unit
fn media_jpeg_lossless_arith_diff_encode_dac(enc: &mut MediaJpegArithEnc, tbl: Int, da: Int, db: Int, diff: Int, bound_l: Int, bound_u: Int) -> Unit
fn media_jpeg_lossless_scan_arith(data: &String, dec: &mut MediaJpegLossless, pos: Int, scan_comps: &List<Int>, predictor: Int, point_transform: Int) -> (Int, Int, String)
fn media_jpeg_encode_lossless_arith_ids(width: Int, height: Int, components: Int, precision: Int, predictor: Int, point_transform: Int, restart_interval: Int, samples: &List<Int>, ids: &List<Int>) -> String
fn media_jpeg_encode_lossless_arith_ids_dac(width: Int, height: Int, components: Int, precision: Int, predictor: Int, point_transform: Int, restart_interval: Int, samples: &List<Int>, ids: &List<Int>, bound_l: Int, bound_u: Int) -> String
fn media_jpeg_encode_lossless_arith_planes(width: Int, height: Int, components: Int, precision: Int, predictor: Int, point_transform: Int, restart_interval: Int, samples: &List<Int>) -> String
fn media_jpeg_encode_lossless_arith_planes_dac(width: Int, height: Int, components: Int, precision: Int, predictor: Int, point_transform: Int, restart_interval: Int, samples: &List<Int>, bound_l: Int, bound_u: Int) -> String
fn media_jpeg_encode_lossless_arith(canvas: &GfxCanvas, predictor: Int) -> String
fn media_jpeg_trunc_shift(value: Int, al: Int) -> Int
fn media_jpeg_arith_encode_ac_first(enc: &mut MediaJpegArithEnc, coeffs: &List<Int>, tbl: Int, ss: Int, se: Int, al: Int) -> Unit
fn media_jpeg_arith_encode_ac_refine(enc: &mut MediaJpegArithEnc, coeffs: &List<Int>, tbl: Int, ss: Int, se: Int, al: Int) -> Unit
fn media_jpeg_encode_progressive_arithmetic_planes(width: Int, height: Int, components: Int, precision: Int, quality: Int, samples: &List<Int>) -> String
fn media_jpeg_encode_progressive_arithmetic(canvas: &GfxCanvas, quality: Int) -> String
fn media_jpeg_has_dhp(data: &String) -> Bool
fn media_jpeg_upsample_planes(planes: &List<Int>, components: Int, width: Int, height: Int, expand_h: Bool, expand_v: Bool) -> (List<Int>, Int, Int)
fn media_jpeg_decode_hierarchical_result(data: &String) -> Result<MediaJpegImage, String>
fn media_jpeg_encode_hierarchical_lossless_ids(width: Int, height: Int, components: Int, precision: Int, arithmetic: Bool, samples: &List<Int>, ids: &List<Int>) -> String
fn media_jpeg_lossless_scan_encode(width: Int, height: Int, components: Int, precision: Int, predictor: Int, samples: &List<Int>, arithmetic: Bool) -> String
fn media_jpeg_differential_scan_encode(width: Int, height: Int, components: Int, diffs_in: &List<Int>, arithmetic: Bool) -> String
fn media_jpeg_encode_hierarchical_lossless_planes(width: Int, height: Int, components: Int, precision: Int, arithmetic: Bool, samples: &List<Int>) -> String
fn media_jpeg_encode_hierarchical_lossless(canvas: &GfxCanvas, arithmetic: Bool) -> String
fn media_jpeg_encode_progressive_arithmetic_planes_restart(width: Int, height: Int, components: Int, precision: Int, quality: Int, samples: &List<Int>, restart_interval: Int) -> String
fn media_jpeg_encode_progressive_arithmetic_restart(canvas: &GfxCanvas, quality: Int, restart_interval: Int) -> String
fn media_jpeg_encode_hierarchical_dct_planes(width: Int, height: Int, components: Int, precision: Int, arithmetic: Bool, quality: Int, samples: &List<Int>) -> String
fn media_jpeg_encode_hierarchical_dct(canvas: &GfxCanvas, quality: Int, arithmetic: Bool) -> String
fn media_jpeg_sampled_geometry(width: Int, height: Int, components: Int, hs: &List<Int>, vs: &List<Int>) -> (List<Int>, List<Int>, List<Int>, Int, Int)
fn media_jpeg_samples_in_range(samples: &List<Int>, count: Int, precision: Int) -> Bool
fn media_jpeg_lossless_arith_sampled_scan(width: Int, height: Int, hs: &List<Int>, vs: &List<Int>, widths: &List<Int>, heights: &List<Int>, offsets: &List<Int>, hmax: Int, vmax: Int, precision: Int, scan_comps: &List<Int>, predictor: Int, point_transform: Int, bounds_l: &List<Int>, bounds_u: &List<Int>, restart_interval: Int, samples: &List<Int>) -> String
fn media_jpeg_encode_lossless_arith_sampled(width: Int, height: Int, components: Int, precision: Int, hs: &List<Int>, vs: &List<Int>, predictors: &List<Int>, points: &List<Int>, bounds_l: &List<Int>, bounds_u: &List<Int>, restart_interval: Int, interleaved: Bool, samples: &List<Int>) -> String
fn media_jpeg_arith_encode_dc_diff_dac(enc: &mut MediaJpegArithEnc, tbl: Int, context: Int, diff: Int, bound_l: Int, bound_u: Int) -> Int
fn media_jpeg_arith_encode_ac_value_dac(enc: &mut MediaJpegArithEnc, tbl: Int, bin_in: Int, k: Int, value: Int, kx: Int) -> Unit
fn media_jpeg_arith_encode_ac_first_dac(enc: &mut MediaJpegArithEnc, coeffs: &List<Int>, tbl: Int, ss: Int, se: Int, al: Int, kx: Int) -> Unit
fn media_jpeg_progressive_default_script(components: Int) -> List<Int>
fn media_jpeg_progressive_script_valid(components: Int, script: &List<Int>) -> Bool
fn media_jpeg_sampled_coeffs(width: Int, height: Int, components: Int, precision: Int, hs: &List<Int>, vs: &List<Int>, widths: &List<Int>, heights: &List<Int>, offsets: &List<Int>, hmax: Int, vmax: Int, quality: Int, samples: &List<Int>) -> (List<Int>, List<Int>, List<Int>, List<Int>)
fn media_jpeg_block_coeffs(all_coeffs: &List<Int>, coeff_offsets: &List<Int>, blocks_x: &List<Int>, comp: Int, bx: Int, by: Int) -> List<Int>
fn media_jpeg_progressive_frame(width: Int, height: Int, components: Int, precision: Int, hs: &List<Int>, vs: &List<Int>, quality: Int, samples: &List<Int>, script: &List<Int>, restart_interval: Int, arithmetic: Bool, differential: Bool, marker: Int, dc_l: &List<Int>, dc_u: &List<Int>, ac_k: &List<Int>) -> String
fn media_jpeg_encode_progressive_arithmetic_sampled(width: Int, height: Int, components: Int, precision: Int, hs: &List<Int>, vs: &List<Int>, quality: Int, samples: &List<Int>, script_in: &List<Int>, restart_interval: Int, dc_l: &List<Int>, dc_u: &List<Int>, ac_k: &List<Int>) -> String
fn media_jpeg_encode_progressive_huffman_sampled(width: Int, height: Int, components: Int, precision: Int, hs: &List<Int>, vs: &List<Int>, quality: Int, samples: &List<Int>, script_in: &List<Int>, restart_interval: Int) -> String
fn media_jpeg_encode_hierarchical_lossless_levels(width: Int, height: Int, components: Int, precision: Int, arithmetic: Bool, levels: Int, samples: &List<Int>) -> String
fn media_jpeg_encode_hierarchical_dct_sampled(width: Int, height: Int, components: Int, precision: Int, arithmetic: Bool, quality: Int, hs: &List<Int>, vs: &List<Int>, samples: &List<Int>) -> String
fn media_jpeg_encode_hierarchical_progressive_dct_planes(width: Int, height: Int, components: Int, precision: Int, arithmetic: Bool, quality: Int, samples: &List<Int>) -> String
fn media_gif_info_bad() -> MediaGifInfo
fn media_gif_is_gif(data: &String) -> Bool
fn media_gif_skip_blocks(data: &String, pos: Int) -> Int
fn media_gif_info(data: &String) -> MediaGifInfo
fn media_gif_lzw_decode(data: &String, pos: Int, min_code: Int, want: Int) -> List<Int>
fn media_gif_decode(data: &String) -> Option<GfxCanvas>
fn media_gif_load(path: &String) -> Option<GfxCanvas>
fn media_gif_lzw_encode(indices: &List<Int>, min_code: Int) -> String
fn media_byte_string(b: Int) -> String
fn media_gif_encode(canvas: &GfxCanvas) -> String
fn media_gif_save(canvas: &GfxCanvas, path: &String) -> Bool
```
