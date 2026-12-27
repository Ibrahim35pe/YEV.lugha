# Closure batch 22 track E — stage 9 audit recount + Studio/test tails

Base `8962177` (closure batch 21 merged), branch
`closure22-e`, worktree `~/workspace/yev-wt22e`.
Additions only, **no new std units** (118 before and
after, asserted by the check), local commit, no push.
Blocked tracks (`yev.net` runtime UTS #46/DNSSEC,
`yev.device/media`) not attempted. Phone/device proof
last, as ordered; everything below is decision logic
and supplied-bytes verification, no hardware claimed.

`docs/closure22-stage9-audit.md` is the exact recount
before batch 22, from the closure21 a–e remainders
plus carried/discovered items, each counted once:
**52 remaining items — 47 closable here (43 true
remainders + 4 [declared] by-design limits) and 5
device/external/hosted (D1–D5)**, grouped formatter 7,
packages 9, plain-import 5, format-units 16, Studio 2,
device-decision 3, test 5. This track closes **10 of
the 43 true remainders** (S1–S2, V1–V3, T1–T5),
leaving stage 9 at **42 remaining: 37 closable here**
(33 true remainders + 4 declared limits, owned by the
other batch-22 tracks) **and 5 device/external/hosted**.

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** Stage 9 is not
closed and no library is reclassified upward.

Evidence: `scripts/check_closure22_e.py` — **44/44**
(audit count/group assertions; Studio `/api/packages`
over HTTP against the real binary with Python oracles
for the package digest and a pure-Python RFC 8032
Ed25519 signer; example exact output; test-flag
refusals and `=` forms). Example:
`examples/closure22_e.yev` imports biometric, photo and
media_session together, runs, and its `test_*`
functions are discoverable by `yevc test`.

## S1 — Studio viewer integrity verification

The viewer still fetches nothing — that stays by
design. What it now does is verify bytes the user
supplies: `POST /api/packages` accepts
`"verify": [{name, version, entry, manifest, signature,
files: [{path, content | content_base64}]}]` beside the
manifest/lock text. For each bundle the package digest
is recomputed exactly as `yevc` computes it (SHA-256
over the canonical payload: name/version/entry/
entry-hash/per-file sha256+size+path) and compared with
the lockfile `dependency-sha256` pin and entry-hash
pin; a supplied Ed25519 signature is verified against
the `dependency-signer` pin over the same payload; a
supplied package manifest must agree on name/version.
The row gains `integrity`, `digest`, `entry_hash` and
`signer_fingerprint` fields, with verdicts `verified`
(sha256+signer), `verified-unsigned`, `sha256-only`
(signer pin but no signature supplied), `mismatch`,
`signature-invalid`, `no-pin`, `error` (manifest
disagreement, entry file missing), and `not-provided`
for rows with no bundle — never a silent ok. Duplicate
bundles, bundles matching no row, unsafe/duplicate
file paths and oversize bundles are diagnostics or
request errors, never silent drops. The UI remembers a
pasted `{"verify": [...]}` bundle this session like the
manifest/lockfile, sends all three, renders the verdict
per package (✓/~/✗ with the signer fingerprint), and
reports integrity failures in the status line.

## S2 — dev-dependency lock pins in the viewer

`dev-dependency` / `dev-dependency-sha256` /
`dev-dependency-signer` lock lines (added to `yev.lock`
in batch 21-b) now parse as dev rows with their pins,
instead of being invisible in the viewer.

## V1–V3 — device-decision tails (logic only)

- **biometric**: `bio_prompt_config_error` /
  `bio_prompt_config_valid` / `..._error_name` — the
  AndroidX PromptInfo rules decided before the OS
  prompt builder: non-blank title required,
  negative-button text required exactly when the
  device credential is not allowed and forbidden when
  it is, blank-but-present optional text refused.
- **photo**: `photo_selection_remaining` (-1 unbounded,
  never below 0), `photo_picker_max_pick` (the same
  value named for the picker call site, so the picker
  cannot over-report), `photo_picker_should_open`
  (access vocabulary + slots left).
- **media_session**: `msess_seek_target_ms` — where a
  relative seek lands, -1 exactly when `msess_seek`
  would reject, clamped exactly as it clamps, mutating
  nothing and never incrementing `rejected_commands` —
  plus `msess_seek_would_complete`.

Remainders for the three units: OS adapters + device
proof only (D1–D3). Studio remainder: real-window proof
(D4). Fetching packages in the viewer remains
by-design absent.

## T1–T5 — test-tooling tails

- `--list` now also refuses `--timeout-ms`, `--offline`
  and `--no-default-features` (nothing runs), completing
  the combination refusals batch 21-e started.
- `--filter ""` / `--filter=` is refused (substring
  would match everything, `--exact` nothing).
- Duplicate value flags (`--filter`, `--junit`,
  `--coverage-lcov`, `--timeout-ms`) are refused instead
  of silently last-wins.
- `--junit` and `--coverage-lcov` pointing at the same
  path are refused instead of overwriting each other.
- Value flags accept `--flag=value` (parity with
  `--features=`); empty report paths are refused. The
  dead duplicate timeout computation in `cmd_test` is
  removed.

## Regression

- `scripts/check_closure22_e.py` — **44/44**.
- `cargo test --release` — **132 passed**;
  Studio `cargo test --release` — **22 passed** (incl.
  new `packages_verify_bundles_and_dev_pins`);
  `cargo fmt --check` clean in both crates; clippy
  warnings are the pre-existing 7 (yevc) + 2 (Studio),
  none in new code.
- Regressions: `scripts/check_closure21_e.py` **24/24**,
  `scripts/check_closure21_d.py` **77/77**.
- Std unit count verified 118; no new file under
  `std/`; blocked units untouched; std additions are
  insertions appended to existing units only.
