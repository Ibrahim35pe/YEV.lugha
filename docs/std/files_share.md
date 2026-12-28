# `std/files_share.yev`

YEV files + sharing engine (written in YEV): the platform-
independent model layer for an app sandbox (documents /
cache / temp / shared-inbox areas with quotas) and the share
sheet (targets, MIME matching, size limits, temporary URI
grants).

Honest scope: this does not touch a real filesystem and does
not show a real share sheet. The platform adapter performs
the actual file I/O and intent/activity presentation; this
layer decides what is allowed and keeps the accounting.
What IS real computation: path normalization with traversal
refusal, filename sanitization for incoming files, MIME
guessing/matching, per-area quota accounting, LRU eviction
planning for the cache, share-target eligibility, and
expiring read/write grants.

Rules enforced here:
* a path can never escape its area: ".." past the root,
absolute paths and control characters are refused.
* documents/inbox/temp refuse writes over quota; the cache
evicts least-recently-used entries to fit, and a single
file larger than the whole cache quota is refused.
* a share goes only to a target that declared it accepts
that MIME type and size; eligibility is listable first.
* URI grants expire, are revocable, and write grants are
only ever issued into inbox/temp -- never documents.

## Status

**(2) complete except deferred device/platform proof** — component `files_share`; audit basis: closure16-d (2) list #7. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/files_share.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/files_share.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/files_share.yev (see docs/std/files_share.md).
// Build and run: yevc run examples/std/files_share.yev
// Expected stdout:
// normalized=a/c.txt
// basename=intro.md
// extension=jpg
// safe=my file_.txt
import "../../std/files_share.yev";

fn main() -> Int {
    println("normalized=" + fsh_normalize_path(&"a/./b/../c.txt"));
    println("basename=" + fsh_basename(&"docs/guide/intro.md"));
    println("extension=" + fsh_extension(&"photo.JPG"));
    println("safe=" + fsh_sanitize_filename(&"my file?.txt"));
    return 0;
}
```

Output:

```output
normalized=a/c.txt
basename=intro.md
extension=jpg
safe=my file_.txt
```

## Types

- `struct FshFile`
- `struct FshStore`
- `struct FshTarget`
- `struct FshShareSheet`
- `struct FshGrant`
- `struct FshGrants`
- `struct FshPickerRequest`
- `struct FshAttachment`
- `struct FshSharePayload`
- `struct FshAttachmentResult`
- `struct FshShareResult`
- `struct FshStream`
- `struct FshBookmark`
- `struct FshBookmarks`
- `struct FshSymlink`
- `struct FshSymlinks`

## Constants

`FSH_AREA_DOCUMENTS`, `FSH_AREA_CACHE`, `FSH_AREA_TEMP`, `FSH_AREA_INBOX`, `FSH_OK`, `FSH_ERR_BAD_PATH`, `FSH_ERR_BAD_AREA`, `FSH_ERR_OVER_QUOTA`, `FSH_ERR_NOT_FOUND`, `FSH_ERR_BAD_MIME`, `FSH_ERR_BAD_INPUT`, `FSH_ERR_TARGET_REJECTS`, `FSH_ERR_TOO_BIG_FOR_TARGET`, `FSH_ERR_GRANT_DENIED`, `FSH_ERR_CANCELLED`, `FSH_ERR_UNAVAILABLE`, `FSH_ERR_DENIED`, `FSH_ERR_TOO_MANY`, `FSH_ERR_CONFLICT`, `FSH_ERR_INVALID_LINK`, `FSH_ERR_STREAM_STATE`, `FSH_PICKER_OPEN`, `FSH_PICKER_OPEN_MULTIPLE`, `FSH_PICKER_SAVE`, `FSH_SHARE_COMPLETED`, `FSH_SHARE_CANCELLED`, `FSH_SHARE_UNAVAILABLE`, `FSH_SHARE_FAILED`, `FSH_STREAM_OPEN`, `FSH_STREAM_PAUSED`, `FSH_STREAM_COMPLETED`, `FSH_STREAM_CANCELLED`, `FSH_STREAM_FAILED`, `FSH_MAX_PATH_LEN`, `FSH_MAX_NAME_LEN`, `FSH_MAX_TEXT_SHARE`, `FSH_MAX_ATTACHMENTS`, `FSH_MAX_FILE_SIZE`

## Functions

104 top-level functions. Methods on the types above are documented by their declarations in `std/files_share.yev` and by `yevc doc std/files_share.yev`.

```text
fn fsh_copy(s: &String) -> String
fn fsh_lower(s: &String) -> String
fn fsh_upper_ascii(s: &String) -> String
fn fsh_split(s: &String, sep: Int) -> List<String>
fn fsh_join(parts: &List<String>, sep: &String) -> String
fn fsh_normalize_path(path: &String) -> String
fn fsh_path_valid(path: &String) -> Bool
fn fsh_basename(path: &String) -> String
fn fsh_extension(name: &String) -> String
fn fsh_sanitize_filename(raw: &String) -> String
fn fsh_mime_valid(mime: &String) -> Bool
fn fsh_mime_for_name(name: &String) -> String
fn fsh_mime_matches(pattern: &String, mime: &String) -> Bool
fn fsh_mime_mismatch(name: &String, declared_mime: &String) -> Bool
fn fsh_clamp_quota(quota: Int) -> Int
fn fsh_store_new(documents_quota: Int, cache_quota: Int, temp_quota: Int, inbox_quota: Int) -> FshStore
fn fsh_area_valid(area: Int) -> Bool
fn fsh_file_index(store: &FshStore, area: Int, normalized_path: &String) -> Int
fn fsh_area_usage(store: &FshStore, area: Int) -> Int
fn fsh_area_file_count(store: &FshStore, area: Int) -> Int
fn fsh_put(store: &mut FshStore, area: Int, path: &String, size: Int, mime: &String, now: Int) -> Int
fn fsh_lru_cache_index(store: &FshStore, exclude_path: &String) -> Int
fn fsh_remove_at(store: &mut FshStore, at: Int) -> Unit
fn fsh_clone_file(f: &FshFile) -> FshFile
fn fsh_touch(store: &mut FshStore, area: Int, path: &String, now: Int) -> Int
fn fsh_exists(store: &FshStore, area: Int, path: &String) -> Bool
fn fsh_delete(store: &mut FshStore, area: Int, path: &String) -> Bool
fn fsh_clear_area(store: &mut FshStore, area: Int) -> Int
fn fsh_list_area(store: &FshStore, area: Int) -> List<String>
fn fsh_sheet_new() -> FshShareSheet
fn fsh_add_target(sheet: &mut FshShareSheet, id: &String, name: &String, patterns: &List<String>, max_bytes: Int) -> Int
fn fsh_target_index(sheet: &FshShareSheet, id: &String) -> Int
fn fsh_target_accepts(target: &FshTarget, mime: &String, size: Int) -> Int
fn fsh_eligible_targets(sheet: &FshShareSheet, mime: &String, size: Int) -> List<String>
fn fsh_check_share_file(store: &FshStore, sheet: &FshShareSheet, area: Int, path: &String, target_id: &String) -> Int
fn fsh_check_share_text(sheet: &FshShareSheet, text: &String, target_id: &String) -> Int
fn fsh_expiry(now: Int, ttl_seconds: Int) -> Int
fn fsh_grants_new() -> FshGrants
fn fsh_grant(grants: &mut FshGrants, store: &FshStore, target_id: &String, area: Int, path: &String, can_read: Bool, can_write: Bool, now: Int, ttl_seconds: Int) -> Int
fn fsh_grant_index(grants: &FshGrants, id: Int) -> Int
fn fsh_grant_allows(grants: &FshGrants, id: Int, target_id: &String, area: Int, path: &String, write: Bool, now: Int) -> Bool
fn fsh_revoke_grant(grants: &mut FshGrants, id: Int) -> Bool
fn fsh_prune_grants(grants: &mut FshGrants, now: Int) -> Int
fn fsh_area_name(area: Int) -> String
fn fsh_error_name(code: Int) -> String
fn fsh_chunk_count(size: Int, chunk_bytes: Int) -> Int
fn fsh_chunk_size(size: Int, chunk_bytes: Int, index: Int) -> Int
fn fsh_duplicate_candidates(store: &FshStore) -> List<String>
fn fsh_quota_milli(store: &FshStore, area: Int) -> Int
fn fsh_largest_file(store: &FshStore, area: Int) -> String
fn fsh_uti_for_mime(mime: &String) -> String
fn fsh_mime_for_uti(uti: &String) -> String
fn fsh_uti_conforms(child: &String, parent: &String) -> Bool
fn fsh_dirname(path: &String) -> String
fn fsh_join_path(dir: &String, name: &String) -> String
fn fsh_is_child(dir: &String, path: &String) -> Bool
fn fsh_path_strictly_safe(path: &String) -> Bool
fn fsh_area_backup_included(area: Int) -> Bool
fn fsh_area_persistent(area: Int) -> Bool
fn fsh_area_clear_on_launch(area: Int) -> Bool
fn fsh_cache_eviction_plan(store: &FshStore, incoming_size: Int, exclude_path: &String) -> List<String>
fn fsh_rename(store: &mut FshStore, area: Int, from: &String, to: &String, now: Int) -> Int
fn fsh_copy_check(store: &FshStore, from_area: Int, path: &String, to_area: Int, to_path: &String) -> Int
fn fsh_revoke_all_grants_for_target(grants: &mut FshGrants, target_id: &String, now: Int) -> Int
fn fsh_grant_allows_existing(grants: &FshGrants, store: &FshStore, id: Int, target_id: &String, area: Int, path: &String, write: Bool, now: Int) -> Bool
fn fsh_live_grant_count(grants: &FshGrants, now: Int) -> Int
fn fsh_picker_new(mode: Int, patterns: &List<String>, max_count: Int, max_bytes_each: Int) -> FshPickerRequest
fn fsh_picker_error(request: &FshPickerRequest) -> String
fn fsh_picker_validate_selection(request: &FshPickerRequest, mimes: &List<String>, sizes: &List<Int>) -> Int
fn fsh_save_suggested_name(raw_name: &String, mime: &String) -> String
fn fsh_payload_new(subject: &String, text: &String, url: &String) -> FshSharePayload
fn fsh_payload_add_attachment(payload: &mut FshSharePayload, name: &String, mime: &String, size: Int, area: Int, path: &String) -> Int
fn fsh_attachment_for_file(store: &FshStore, area: Int, path: &String) -> FshAttachmentResult
fn fsh_payload_total_bytes(payload: &FshSharePayload) -> Int
fn fsh_payload_error(payload: &FshSharePayload) -> String
fn fsh_check_share_payload(sheet: &FshShareSheet, payload: &FshSharePayload, target_id: &String) -> Int
fn fsh_payload_eligible_targets(sheet: &FshShareSheet, payload: &FshSharePayload) -> List<String>
fn fsh_share_result_valid(result: &FshShareResult) -> Bool
fn fsh_share_outcome_name(outcome: Int) -> String
fn fsh_link_host(url: &String) -> String
fn fsh_link_error(url: &String) -> String
fn fsh_contains(haystack: &String, needle: &String) -> Bool
fn fsh_link_allowed(url: &String, allowed_hosts: &List<String>) -> Bool
fn fsh_deep_link_route(url: &String, allowed_hosts: &List<String>) -> String
fn fsh_share_link(base: &String, id: &String) -> String
fn fsh_stream_new(total_bytes: Int, chunk_bytes: Int) -> FshStream
fn fsh_stream_next_chunk(stream: &FshStream) -> Int
fn fsh_stream_advance(stream: &mut FshStream, bytes: Int) -> Int
fn fsh_stream_pause(stream: &mut FshStream) -> Int
fn fsh_stream_resume(stream: &mut FshStream) -> Int
fn fsh_stream_cancel(stream: &mut FshStream) -> Int
fn fsh_stream_complete(stream: &mut FshStream) -> Int
fn fsh_stream_progress_milli(stream: &FshStream) -> Int
fn fsh_stream_state_name(state: Int) -> String
fn fsh_bookmarks_new() -> FshBookmarks
fn fsh_bookmark_issue(bookmarks: &mut FshBookmarks, store: &FshStore, target_id: &String, area: Int, path: &String, can_read: Bool, can_write: Bool, persistable: Bool, now: Int, ttl_seconds: Int) -> Int
fn fsh_bookmark_index(bookmarks: &FshBookmarks, id: Int) -> Int
fn fsh_bookmark_allows(bookmarks: &FshBookmarks, store: &FshStore, id: Int, target_id: &String, area: Int, path: &String, write: Bool, now: Int) -> Bool
fn fsh_bookmark_revoke(bookmarks: &mut FshBookmarks, id: Int) -> Bool
fn fsh_bookmark_revoke_all_for_target( bookmarks: &mut FshBookmarks, target_id: &String) -> Int
fn fsh_bookmark_prune(bookmarks: &mut FshBookmarks, now: Int) -> Int
fn fsh_symlinks_new() -> FshSymlinks
fn fsh_symlink_add(links: &mut FshSymlinks, path: &String, target: &String) -> Int
fn fsh_resolve_with_symlinks(links: &FshSymlinks, path: &String) -> String
```
