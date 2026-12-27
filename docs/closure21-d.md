# Closure batch 21 track D — stage 9 only

Branch `closure21-d` from `e815c2f`, worktree
`~/workspace/yev-wt21d`. **No new std units** (118 before
and after, asserted by the check): every std addition was
appended to an existing unit — insertions only in std
files. Blocked items untouched: `yev.net` runtime UTS
#46/DNSSEC, `std/device.yev`, `std/media.yev`. Phone/device
proof last; this is decision logic only and no hardware,
prompt, gallery or playback is claimed. Local commit only,
no push.

Verification: `scripts/check_closure21_d.py` **77/77**
(sequential, scratch under `target/check-tmp`) with
independent Python oracles (next-action/access-action/
export tables, eviction by sorted `taken_at`,
supported-action bit arithmetic, queue progress by integer
division) + outside-developer example
`examples/closure21_d.yev` importing biometric, photo and
media_session together + Studio `/api/packages` over HTTP
against the real Studio binary built from this tree.
Studio unit tests `packages_*` 2/2, `cargo fmt` clean.
Regression: `check_closure_stage9.py` **66/66**;
`check_closure16_c.py` 79/81 — the two failures
(`trace still names methods as not traced`,
`cloud h2 does not pool`) are in areas this track does not
touch (no trace/cloud file in the diff) and are reported,
not hidden.

## Closed remainders

- **biometric** (`std/biometric.yev`): next-action decision
  (`bio_next_action` — prompt / enroll / wait / fallback /
  retry-later / unavailable from the availability verdict
  plus fallback permission; none-enrolled outranks the
  fallback because enrolment is the step that changes the
  verdict), policy-to-authenticator-mask construction
  (`bio_policy_authenticator_mask` — strong+fallback
  presents as 6, weak+fallback is surfaced as
  unpresentable `-1` here instead of failing at OS
  prompt-build time, unknown operation `-1`),
  confirmation recommendation for passive modalities
  (face/iris), cooldown remaining (lockout remainder vs
  advisory backoff, never stacked), and prompt
  deadline/expiry with the exact boundary
  `bio_prompt_result` honours. Remainder: OS prompt /
  enrolment / credential adapters + device proof only.
- **photo** (`std/photo.yev`): access-action decision
  (request / manage-limited / request-full / open-settings
  for permanent denial; invalid access refused),
  selection pruning of dangling/duplicate entries (refused
  untouched under no access, so a held selection is not
  destroyed), library reconciliation against the id set
  the adapter now reports (limited-access re-pick;
  blank/duplicate reports refused whole, empty set removes
  all), oldest-first eviction *plan* to a byte quota
  (negative quota plans nothing), and export format
  decision (copy / lossless transcode into PNG / lossy
  re-encode gated on caller consent / refused, incl. RAW
  targets). Remainder: gallery/picker/codec adapters +
  device proof only.
- **media_session** (`std/media_session.yev`):
  supported-actions mask and `msess_can_command` as pure
  queries that mutate nothing and never increment
  `rejected_commands`, agreeing with the lock view
  (no play while playing, no next at the end of the active
  order, nothing in ERROR/idle/stopped), upcoming-ids
  preview in active order (shuffle-aware, repeat-one
  previews current once, repeat-all wraps the cycle),
  audibility (playing and effective volume above zero —
  ducked counts, muted does not), queue total and
  whole-queue progress. Remainder: OS media-session /
  decoder / lock-screen adapters + device proof only.
- **Studio package viewer** (`studio/src/studio.rs`,
  `studio/src/ui.html`): renamed dependencies
  (`alias = { package = "real", ... }`) now annotate their
  real lock row with the alias kept for display (`alias →
  real` in the UI) instead of reappearing as a phantom
  unlocked row; `[build-dependencies]` and
  `[target.*.dev/build-dependencies]` are labelled
  distinctly (`build` / `target-dev` / `target-build`,
  trailing section comments tolerated); the strongest
  requirement kind wins when a package is required several
  ways and all its aliases are shown; sha256/signer pins
  apply regardless of lockfile line order, and orphan,
  conflicting-duplicate and malformed member/dependency/
  pin lines are diagnostics instead of silent drops; the
  UI remembers the last manifest and last lockfile pasted
  this session and sends both, so the merged annotated
  table is reachable from the UI, not only the API.
  Remainder: the viewer still fetches and verifies
  nothing — integrity checking stays with
  `yevc build`/`doctor` by design; real-window proof last.

## Counter (unchanged, audited not inflated)

(1) complete in full here = **5** (collections, time,
data/json, localization, text). (2) logic complete except
adapter/device = **30 named** (biometric/photo/
media_session re-verified above as decision logic;
Studio package viewer is a tool surface, not a std
library, and moves no counter). Chapters complete in the
documents' full sense: **0/31**. Std units: **118**.
No stage 1–13 fully closed yet.
