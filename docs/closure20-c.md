# Closure batch 20 track C — stages 8–11 remainders

Base `c18a24f` (closure batch 19 merged), branch
`closure20-c`, worktree `~/workspace/yev-wt20c`.
Additions only, **no new std units**; local commit, no
push. Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) not attempted — `std/device.yev`,
`std/media.yev` and the blocked yev.net runtime surface
are untouched. Phone/device proof last, as ordered.

Evidence: `scripts/check_closure20_c.py` —
**83/83** (S3 multipart against a local server that
independently verifies every SigV4 signature;
formatter placement + idempotence + run-the-output;
JUnit XML parsed back; kv/Android/regex probe;
Studio align/distribute over HTTP against the real
Studio binary). Example: `examples/closure20_c.yev`
imports the touched units together and runs.

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This batch closes
named remainders inside stages 8–11; it does not close
any stage, and no library is reclassified upward on
this evidence.

## Stage 8 — cloud S3 multipart upload

`cloud_part_count`/`cloud_part_size` were only a plan;
`cloud_s3_multipart_upload(client, creds, path, data,
part_bytes, amz_date, date_stamp)` now executes it:
CreateMultipartUpload, UploadPart per part,
CompleteMultipartUpload, and AbortMultipartUpload on
any failure after initiation (best effort, named in
the error either way). Every request is SigV4-signed
(service `s3`) and sent through `cloud_request_full`,
so TLS/mTLS/pooling/h2/h2c and retries apply
unchanged; redirects are not followed (they would
invalidate the signature). S3 limits are refused by
name: empty data, parts under 5 MiB (except a
single-part upload), over 5 GiB, over 10000 parts,
malformed/mismatched dates, incomplete credentials.
A part without an ETag and a 200-with-`<Error>`
complete both fail and abort. `cloud_s3_multipart_abort`
is public for caller-managed uploads;
`cloud_xml_tag_text`/`cloud_xml_escape` are the flat
XML helpers (entity-decoding, not a general parser).

A real defect was fixed on the way:
`cloud_headers_valid` refused spaces in header
values, so an `Authorization` header could never be
sent through `cloud_request_full` at all; values now
allow spaces/tabs and refuse controls/DEL/non-ASCII
(header injection stays impossible). Signing builds
the canonical query from raw pairs, so an UploadId
containing `&` is encoded once, not twice.

Verified live against a local HTTP server that
recomputes each SigV4 signature from the received
headers/body (all four requests verify), checks part
sizes (5 MiB + 3 bytes) and the complete XML, and
fails part 2 to prove the abort is sent. Honest
limits unchanged: pooled h2/h2c requests are
sequential (no concurrent multiplexing), live
mTLS+h2 still untested, no real S3 endpoint was
contacted (no credentials/hosting here).

## Stage 9 — formatter declaration-name comments

Comments between a declaration name/header and its
punctuation stay there, extending the batch-18/19
binding/name claims to declarations: `fn f /* c */
(a)`, `fn g /* c */ <T>(...)`, trait methods, `struct
P /* c */ {`, `struct Q<T /* c */> {`, enum, trait,
impl, class, actor, `type X /* c */ = Int;`, trait
associated types with and without defaults, and
`macro m /* c */ (v) => ...`. Each claim is guarded
by the header punctuation following the comment in
the source, so a comment inside the body, parameter
list or type arguments is not stolen; the
class type-parameter claim is skipped when the
parent takes type arguments (their closing `>` would
be mistaken for it). Unit test in `src/fmt.rs`.
Trait associated types and methods now render
interleaved as written (rendering all associated
types first relocated an earlier method's comments
onto a later type). Exact intra-pattern placement
remains the named limit (patterns carry no spans).

## Stages 9/11 — test tooling: JUnit report

`yevc test --junit <path>` additionally writes a
JUnit XML report for CI: one testcase per test run
(program, unit, property, missing-`.expected`),
classname = test file, failure message and elapsed
time included, XML-escaped (control characters XML
1.0 cannot carry are dropped). `--junit` with
`--list` is refused (nothing runs), a no-tests run
still writes an empty report, and an unwritable
report path is exit 2, never silently dropped.
Unit test in `src/main.rs`.

Named remainders: dev-dependencies are still not
written to `yev.lock`, and plain-importing two
versions of one package still collides on
declaration names (pre-existing, closure12).

## Stage 10 — regex byte-mode boundary assertions

The Unicode engine has had UTS #18 `\b{start}`,
`\b{end}`, `\b{start-half}`, `\b{end-half}` since
wave 11/12; the byte engines did not. Both now do,
with ASCII word bytes and the same semantics
(start = `!before && after`, end = `before &&
!after`, start-half = `!before`, end-half =
`!after`): `std/regex_bytes.yev` (`rb_*`) and the
byte parser inside `std/regex.yev`, so the
`(?-u)` dispatcher route (`regex11_*`) agrees.
Unknown boundary names are bad patterns, never a
plain `\b`. `\Z` (absolute end) is accepted in both
byte engines for parity with the Unicode engine.

Mixed byte/Unicode NFA, POSIX tag DFA and worst-case
search shape remain named remainders.

## Stage 10 — kv GETDEL / SET options / MSETNX / MGET

The remaining Redis string commands, expiry-aware at
the caller's `now_ms` under the store lock as one
crash-atomic rewrite:

- `kv_get_del_at(path, key, now_ms)` — GETDEL;
  an expired key's stale entry and TTL are purged
  by the same rewrite.
- `kv_set_options_at(path, key, value, condition,
  ttl_ms, keep_ttl, get_old, now_ms)` — SET with
  `nx`/`xx`, expiry, KEEPTTL (conflicting with an
  explicit ttl is refused, as Redis refuses it)
  and GET. `ok=false` is a refused call (bad
  condition/ttl/conflict, reserved key, contended
  lock); `applied=false` is the condition refusing
  the write with the store unchanged.
- `kv_mset_nx_at(path, pairs, now_ms)` — MSETNX,
  all-or-none: any live key, duplicate batch key
  or reserved key refuses the whole batch.
- `kv_mget_at(path, keys, now_ms)` — MGET over one
  store snapshot, `None` where absent/expired.

## Stages 10–11 — Android FGS background-start decisions

`and11_fgs_decide` decides type/permission;
`and11_fgs_start_decide(sdk, app_visible, exemption,
fgs_type)` decides whether the service may be
started from the app's current state: no restriction
before SDK 26; SDK 26–30 background start via
`startForegroundService` with the ~5 s
`startForeground` deadline; SDK 31+ background start
blocked without an exemption (visible window, user
interaction, exact alarm, high-priority FCM,
companion device, device/profile owner,
BOOT_COMPLETED), with SDK 35 forbidding
BOOT_COMPLETED for dataSync/camera/mediaPlayback/
phoneCall/mediaProjection/microphone. An unknown
exemption string is refused by name. Decision layer
only; device proof remains last.

## Stage 11 — Studio align/distribute UI parity + handler fix

The designer ops already supported align
right/bottom/center_x/center_y and distribute, but
the UI only exposed align-left/top. Buttons and
wiring for all six align edges and distribute x/y
(siblings of the selected widget, server refusals
unchanged) are now served. The batch-19 match-size
click handler was also spliced inside `designOp`
(registering a fresh listener on every designer op);
it now registers once, beside the other designer
handlers. Verified: served UI contains the buttons/
wiring and the handler placement, align-right/
center_y/distribute and the distribute refusal run
over HTTP against the real Studio binary. Real
window/device proof stays last.

## Regression

- `cargo build --release` and Studio
  `cargo build --release` clean; `cargo fmt --check`
  clean in both crates; `cargo test --release`
  **127 passed** (incl. new formatter declaration-name
  and JUnit tests); Studio `cargo test --release`
  **20 passed**; clippy 8 pre-existing warnings, none
  in new code.
- `scripts/check_closure20_c.py` — **83/83**.
- `scripts/check_closure19_c.py` — **93/93**;
  `scripts/check_closure18_stage811.py` — **87/87**;
  `scripts/check_closure17_c.py` — **60/60**;
  `scripts/check_closure12_stage8.py` — **48/48**.
- `scripts/check_deepen11_regex.py` — one reference
  mismatch, the batch-18 superseded full-fold case
  (`(?i)ß` on `SS`), unchanged.
- Std unit count verified 118 before commit; no new
  file under `std/`.
