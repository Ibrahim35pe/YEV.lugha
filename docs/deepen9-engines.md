# YEV deepen wave 9 — engines track (biometric / photo / media_session)

Three engines brought to **declared completion criteria** below.
"Complete by criteria" means complete against this list only.
It does **not** change the honest counter: **0 of 31 spec
chapters and 0 engines/libraries are complete in the full sense
of the two specification documents** (`docs/SPEC_COVERAGE.md`).
All three are decision/state engines: no real device adapters
exist here, OS outcomes are explicit inputs, and nothing below
claims hardware, OS-prompt, gallery, decoder or lock-screen
behaviour on a real phone. Android/AArch64 remain build-only;
iOS needs macOS/Xcode.

Competitor parity references: AndroidX `BiometricManager` /
`BiometricPrompt` and iOS `LocalAuthentication` (biometric);
EXIF orientation definitions, iOS Photos limited access and
Android Photo Picker / MediaStore (photo); Android
`MediaSession` / Media3 ExoPlayer, AVPlayer and MPRIS
(media_session).

Verification: `python3 scripts/check_deepen9_engines.py`
(YEV assertions + independent Python references + an
outside-developer trial flow), plus the existing
`check_engines.py` and `check_deepen.py` suites that cover
these units.

## std/biometric.yev — criteria

Hard rule, unchanged: the engine **never sees, stores or
compares raw biometric data** — no template, sample or
embedding type exists in the file. Only OS-reported counts,
flags, an enrollment version and prompt verdicts cross the
boundary.

1. Availability distinguishes no-hardware / hardware
   unavailable / none-enrolled / too-weak / locked-out /
   bad-input, and a STRONG operation is refused up front on a
   weak-only device.
2. Device reports are internally consistent or refused whole
   (kind/strength/hardware/enrolled combinations that cannot
   exist change nothing and return -1).
3. One prompt at a time, bound to a named operation, the
   required strength and the enrollment version **at prompt
   start**. If enrollment, strength or hardware state changes
   mid-prompt, a success verdict issues **no token** (the
   "new finger added while the phone was unlocked" hole,
   including mid-prompt).
4. Prompt verdicts: NOT_RECOGNIZED counts toward lockout,
   cancel/fallback do not, an OS LOCKOUT verdict locks
   immediately, an unknown verdict clears the prompt without
   counting (never wedges the engine), and a verdict with a
   regressed clock or after the prompt timeout issues no
   token. `bio_cancel_prompt` abandons a prompt explicitly.
5. Lockout escalates 30s doubling, capped at 1800s;
   `bio_lockout_duration(<=0)` is 0. A platform-credential
   success reported via `bio_credential_unlock` clears
   lockout, failure count and escalation (the real fallback
   path on both platforms).
6. Tokens are single-use, operation-bound, enrollment-bound,
   and expire after the TTL; every token query
   (valid/consume/remaining/live-count/prune) uses the same
   expiry boundary (valid through `expires_at`, dead after).
   Enrollment change or lockout revokes outstanding tokens;
   token ids are never reused.
7. Fallback recommendation, backoff pacing and names cover
   every code.

Remaining gaps (partial in the documents' sense): no OS
adapter/prompt, no cryptographic binding of the token to a
keystore key (Android `CryptoObject` / iOS Secure Enclave),
no per-operation policy persistence, strength classes are the
two AndroidX classes only.

## std/photo.yev — criteria

Metadata/planning layer only: no pixels are decoded here
(JPEG decode lives in the jpeg units), no gallery is read.

1. EXIF orientation 1..8 is exact and self-consistent:
   effective size, mirrored flag, rotation (mirror-then-rotate
   clockwise convention: 5 = mirror + 270°, 7 = mirror + 90°),
   stored→display point mapping and the new display→stored
   inverse mapping round-trip for every orientation and point.
2. Metadata validation rejects blank ids, non-positive or
   absurd dimensions, unknown format/orientation, zero or
   negative byte counts and negative timestamps. Tags are
   normalised at construction (blanks dropped, duplicates
   removed).
3. Size estimation is monotone in quality and pixels, never
   returns 0 for a valid image, and refuses invalid inputs;
   fit/thumbnail/scale/crop planning stays inside its box,
   never upscales unless allowed, and empty crops stay empty.
   Absurd dimensions cannot overflow the integer math.
4. Library: no access = no adds, no removes, no selection;
   limited access is a distinct visible state, never silently
   upgraded; duplicate id and duplicate content hash are
   refused; queries (tag/format/sorted/newest/range/totals)
   are stable and exact.
5. Selection is bounded by a declared maximum with distinct
   duplicate/limit/not-found/denied outcomes.
6. Picker outcomes are normalised honestly: success with zero
   picks is a cancellation, success without access is a
   denial, over-max picks are invalid, and an out-of-range
   access level or negative pick count is invalid input, never
   a fake success.
7. Luma histogram/mean/clipping agree with a Python reference
   on the same bytes.

Remaining gaps: no albums/favourites model, no GPS/EXIF
field model beyond orientation, no real picker/gallery
adapter, no thumbnail decoding, estimates are planning
figures, not encoder promises.

## std/media_session.yev — criteria

Playback decision layer only: no decoding, no OS media
session, no rendered lock screen. Logical time via
`msess_tick`.

1. Queue: add (duplicate/blank/non-positive refused), remove
   (current-item removal lands in a consistent state,
   including from ENDED), clear (full reset incl. error and
   interruption state), select, and the new `msess_move_item`
   reorder preserving current-item identity and shuffle order.
2. Transport state machine: prepare/play/pause/stop/seek
   (clamped, seek-to-end completes), next/previous (3s
   restart convention), repeat off/all/one (manual skip is
   never trapped by repeat-one), buffering only interrupts
   playback.
3. Time: tick advances only while PLAYING, leftover carries
   across items, sub-millisecond speed fractions accumulate
   instead of being truncated away (1000 x 1ms ticks at 0.25x
   advance exactly 250ms), and repeat-one / repeat-all /
   shuffle cycles are counted arithmetically — a huge tick
   over tiny items completes the exact number of items, never
   a loop-guard-truncated count.
4. Shuffle is a deterministic seeded permutation with the
   current item first; items added during shuffle join at a
   shuffled position after the current item, not always last.
5. Interruptions: transient/permanent pause and remember,
   duck keeps playing at 20% volume (rounded, never silently
   zero for audible volume); nested interruptions upgrade to
   the strongest kind (duck then transient pauses; transient
   then permanent never auto-resumes); auto-resume only for
   transient when the user did not pause meanwhile. Output
   disconnect auto-pauses to speaker.
6. Lock-screen view never leaks hidden metadata and its
   can-next/can-previous agree with what next/previous will
   actually do, including under shuffle. Remote commands map
   to the same transport. `msess_fail` requires a real error
   code.
7. Queue-remaining, equal-power crossfade gains
   (out^2 + in^2 ~= 1000^2, checked against Python `math`)
   and the sleep-timer helper are exact.

Remaining gaps: no gapless/crossfade execution (gains only),
no playback-rate pitch model, no OS session/route adapter,
no position persistence across process death.
