# `std/photo.yev`

YEV photo engine (written in YEV): the platform-independent
model of a phone photo library -- photo metadata, EXIF
orientation, size estimation, thumbnail/crop planning, a
library with explicit access levels, bounded selection and
picker outcomes.

Honest scope: this layer holds metadata, not pixels, and does
not read the device gallery. The platform adapter enumerates
real photos into PhotoMeta records (after the OS grants full or
limited access), runs the real picker and decodes/encodes the
real files; this engine validates records, plans sizes, keeps
the collection consistent and records picker outcomes. Access
level, picker result and file sizes are explicit inputs --
nothing here pretends to have seen the user's photos.

Rules enforced here:
* with no access, nothing is added or read as a library;
limited access (the user picked a subset) is a distinct,
visible state, never silently upgraded to full.
* duplicate ids and duplicate content hashes are refused, so
importing the same photo twice cannot double-count storage.
* selection is bounded by a declared maximum; exceeding it is
a named outcome, not a silent drop.
* a picker that reports success with zero picks is a
cancellation, and more picks than the declared maximum is
an invalid result, not a clamp.

## Status

**(3) not yet complete in the documents' full sense** — component `photo`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/photo.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/photo.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/photo.yev (see docs/std/photo.md).
// Build and run: yevc run examples/std/photo.yev
// Expected stdout:
// outcome=ok
// access=limited
// format=jpeg
// extension=jpg
import "../../std/photo.yev";

fn main() -> Int {
    println("outcome=" + photo_outcome_name(1));
    println("access=" + photo_access_name(1));
    println("format=" + photo_format_name(1));
    println("extension=" + photo_format_extension(1));
    return 0;
}
```

Output:

```output
outcome=ok
access=limited
format=jpeg
extension=jpg
```

## Types

- `struct PhotoMeta`
- `struct PhotoSize`
- `struct PhotoRect`
- `struct PhotoLibrary`
- `struct PhotoSelection`
- `struct PhotoPickResult`
- `struct PhotoAlbum`
- `struct PhotoExif`

## Constants

`PHOTO_OK`, `PHOTO_DENIED`, `PHOTO_CANCELLED`, `PHOTO_UNAVAILABLE`, `PHOTO_INVALID`, `PHOTO_DUPLICATE`, `PHOTO_LIMIT`, `PHOTO_NOT_FOUND`, `PHOTO_FORMAT_JPEG`, `PHOTO_FORMAT_PNG`, `PHOTO_FORMAT_HEIC`, `PHOTO_FORMAT_RAW`, `PHOTO_FORMAT_WEBP`, `PHOTO_ACCESS_NONE`, `PHOTO_ACCESS_LIMITED`, `PHOTO_ACCESS_FULL`, `PHOTO_MAX_DIMENSION`, `PHOTO_ACTION_NONE`, `PHOTO_ACTION_REQUEST`, `PHOTO_ACTION_MANAGE_LIMITED`, `PHOTO_ACTION_REQUEST_FULL`, `PHOTO_ACTION_OPEN_SETTINGS`, `PHOTO_EXPORT_COPY`, `PHOTO_EXPORT_TRANSCODE_LOSSLESS`, `PHOTO_EXPORT_TRANSCODE_LOSSY`, `PHOTO_EXPORT_REFUSED`

## Functions

81 top-level functions. Methods on the types above are documented by their declarations in `std/photo.yev` and by `yevc doc std/photo.yev`.

```text
fn photo_copy(s: &String) -> String
fn photo_is_blank(s: &String) -> Bool
fn photo_outcome_name(outcome: Int) -> String
fn photo_access_name(access: Int) -> String
fn photo_format_name(format: Int) -> String
fn photo_format_extension(format: Int) -> String
fn photo_format_is_lossless(format: Int) -> Bool
fn photo_meta_new(id: &String, width: Int, height: Int, format: Int, orientation: Int, bytes: Int, taken_at: Int, hash: &String, tags: List<String>) -> PhotoMeta
fn photo_is_valid(m: &PhotoMeta) -> Bool
fn photo_effective_size(m: &PhotoMeta) -> PhotoSize
fn photo_rotation_deg(orientation: Int) -> Int
fn photo_is_mirrored(orientation: Int) -> Bool
fn photo_megapixels_milli(width: Int, height: Int) -> Int
fn photo_aspect_milli(width: Int, height: Int) -> Int
fn photo_is_portrait(m: &PhotoMeta) -> Bool
fn photo_has_tag(m: &PhotoMeta, tag: &String) -> Bool
fn photo_estimate_bytes(width: Int, height: Int, format: Int, quality: Int) -> Int
fn photo_fit_size(width: Int, height: Int, max_w: Int, max_h: Int, allow_upscale: Bool) -> PhotoSize
fn photo_thumbnail_size(m: &PhotoMeta, max_w: Int, max_h: Int) -> PhotoSize
fn photo_scaled_size(width: Int, height: Int, scale_milli: Int) -> PhotoSize
fn photo_crop_clamp(width: Int, height: Int, x: Int, y: Int, w: Int, h: Int) -> PhotoRect
fn photo_library_new(access: Int) -> PhotoLibrary
fn photo_library_set_access(lib: &mut PhotoLibrary, access: Int) -> Bool
fn photo_can_read_all(lib: &PhotoLibrary) -> Bool
fn photo_access_readable(lib: &PhotoLibrary) -> Bool
fn photo_add_saturating(a: Int, b: Int) -> Int
fn photo_find(lib: &PhotoLibrary, id: &String) -> Int
fn photo_find_hash(lib: &PhotoLibrary, hash: &String) -> Int
fn photo_add(lib: &mut PhotoLibrary, meta: PhotoMeta) -> Int
fn photo_remove(lib: &mut PhotoLibrary, id: &String) -> Int
fn photo_count(lib: &PhotoLibrary) -> Int
fn photo_total_bytes(lib: &PhotoLibrary) -> Int
fn photo_average_bytes(lib: &PhotoLibrary) -> Int
fn photo_ids_by_tag(lib: &PhotoLibrary, tag: &String) -> List<String>
fn photo_ids_by_format(lib: &PhotoLibrary, format: Int) -> List<String>
fn photo_sorted_ids(lib: &PhotoLibrary, by_time: Bool) -> List<String>
fn photo_newest_id(lib: &PhotoLibrary) -> String
fn photo_count_in_range(lib: &PhotoLibrary, from: Int, to: Int) -> Int
fn photo_selection_new(max: Int) -> PhotoSelection
fn photo_selection_contains(sel: &PhotoSelection, id: &String) -> Bool
fn photo_select(sel: &mut PhotoSelection, lib: &PhotoLibrary, id: &String) -> Int
fn photo_deselect(sel: &mut PhotoSelection, id: &String) -> Int
fn photo_selection_count(sel: &PhotoSelection) -> Int
fn photo_selection_is_full(sel: &PhotoSelection) -> Bool
fn photo_selection_bytes(sel: &PhotoSelection, lib: &PhotoLibrary) -> Int
fn photo_selection_clear(sel: &mut PhotoSelection) -> Unit
fn photo_picker_finish(access: Int, os_outcome: Int, picked_count: Int, max_pick: Int) -> PhotoPickResult
fn photo_luma_histogram(gray: &String) -> List<Int>
fn photo_mean_luma(gray: &String) -> Int
fn photo_clipping_milli(gray: &String) -> List<Int>
fn photo_orient_point(orientation: Int, w: Int, h: Int, x: Int, y: Int) -> List<Int>
fn photo_orient_inverse_point(orientation: Int, w: Int, h: Int, dx: Int, dy: Int) -> List<Int>
fn photo_album_new(name: &String) -> Option<PhotoAlbum>
fn photo_album_contains(album: &PhotoAlbum, id: &String) -> Bool
fn photo_album_add(album: &mut PhotoAlbum, lib: &PhotoLibrary, id: &String) -> Int
fn photo_album_remove(album: &mut PhotoAlbum, id: &String) -> Int
fn photo_album_prune(album: &mut PhotoAlbum, lib: &PhotoLibrary) -> Int
fn photo_favourites_new() -> PhotoAlbum
fn photo_toggle_favourite(album: &mut PhotoAlbum, lib: &PhotoLibrary, id: &String) -> Bool
fn photo_exif_valid(e: &PhotoExif) -> Bool
fn photo_dms_to_microdeg(degrees: Int, minutes_milli: Int, seconds_milli: Int) -> Int
fn photo_microdeg_to_dms(microdeg: Int) -> List<Int>
fn photo_gps_ref_lat(microdeg: Int) -> String
fn photo_gps_ref_lon(microdeg: Int) -> String
fn photo_gps_distance_m(lat1: Int, lon1: Int, lat2: Int, lon2: Int) -> Int
fn photo_sin(x: Float) -> Float
fn photo_cos(x: Float) -> Float
fn photo_sqrt(x: Float) -> Float
fn photo_atan2(y: Float, x: Float) -> Float
fn photo_atan(x: Float) -> Float
fn photo_access_action(access: Int, want_full: Bool, permanently_denied: Bool) -> Int
fn photo_access_action_name(action: Int) -> String
fn photo_selection_prune(sel: &mut PhotoSelection, lib: &PhotoLibrary) -> Int
fn photo_library_retain(lib: &mut PhotoLibrary, ids: &List<String>) -> Int
fn photo_kept_exceeds_quota(lib: &PhotoLibrary, order: &List<Int>, from: Int, quota_bytes: Int) -> Bool
fn photo_evict_plan(lib: &PhotoLibrary, quota_bytes: Int) -> List<String>
fn photo_format_known(format: Int) -> Bool
fn photo_export_decision(format: Int, target_format: Int, allow_lossy: Bool) -> Int
fn photo_selection_remaining(sel: &PhotoSelection) -> Int
fn photo_picker_max_pick(sel: &PhotoSelection) -> Int
fn photo_picker_should_open(sel: &PhotoSelection, access: Int) -> Bool
```
