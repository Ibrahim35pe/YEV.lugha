# Closure batch 36 track D — README evidence, unit status, device checklist

Base `c5775af` (batch 35b), branch `closure36-d`, worktree
`~/workspace/yev-wt36d`. Items 21 + 29 + 32. No push.

Counters unchanged, honestly: **118 std units, 5 components
complete in full here, 32 components complete except deferred
device/platform proof** (closure33-audit, closure35), chapters
0/31, no stage fully closed in the documents' full sense.
This track adds no unit and promotes nothing; it makes the
counter machine-checked and the public claims match evidence.

## Item 21 — README claims narrowed to evidence

README stays an English-only professional showcase (features
and what they do; no errors/limits section, per owner rule),
but claims that outran the code were narrowed:

- "static native executable — no libc" now scoped to native
  programs (Android runs over the platform bridge, stated in
  the Mobile section).
- Engines: "every engine … has its own standalone unit" was
  false for Layout/Rendering/Input (implemented in
  `ui`/`gfx`); now says so, other engines in their own units.
- Mobile: signed reproducible APK (AAB when bundletool is
  available) is built by `scripts/build_android_app.py`;
  `yevc mobile` is init/check/privacy/release/android tooling,
  not the packager (closure35 item 19). The app is "written
  in YEV over a small platform bridge", not "only in YEV".
- Quick Start: bare `yevc test` (needs a project dir) removed;
  `yevc fmt` now shows `-w`.
- Examples: "each one compiled and run" narrowed to what
  `check_closure_docs.py` actually does (compiles examples,
  runs std examples and compares output).
- Standard Library section now links the generated reference
  (`docs/std/`) and per-unit status (`docs/std/STATUS.md`).

Verified and left standing: 118 units, 105 locales
(`std/localization.yev`), 498 IANA zones
(`tzdata_zone_count()`), 165 Unicode scripts (counted in
`std/regex.yev` script table), self-hosting fixed point,
TLS/QUIC/DNSSEC/mDNS surfaces, registry features, LSP
capabilities, all README images and doc links present.

## Item 29 — generated unit-status table + generator check

- `docs/std-status.tsv` is the source data: one row per unit
  (118), status (1)/(2)/(3), component, audit basis. The (1)
  list is closure16-d ch. 20; the (2) list is closure16-d's
  named 30 plus Graphics3D (closure31-audit) and Plugin
  (closure33-audit) = 32.
- The audit counter counts **components, not unit files**:
  five (2) components have no unit file (UI engine, Layout,
  Rendering, Input, docs/examples) and several components
  span multiple units, so unit counts are (1)=10, (2)=35,
  (3)=73 while the component counter stays 5 / 32. Both are
  recorded in the TSV header; `docs/std/STATUS.md` (generated)
  reconciles them in the open instead of mixing the two
  (closure35's "81/118" mixed them).
- `scripts/gen_std_docs.py` now generates, from code + TSV:
  every `docs/std/<unit>.md` (header, status, example, types,
  signatures), the index with a status column, and
  `docs/std/STATUS.md`. Generation and `--check` **fail if
  counts differ**: units on disk vs TSV rows, unit counts per
  status vs header, component counts (+ declared non-unit
  components) vs audit totals. Proven by tampering a row
  (plugin (2)→(3)): check failed naming all three drifts;
  restored, check passes.
- The generator was previously broken: 15 units had no
  example and no page, and `--check` crashed with
  FileNotFoundError. Those 15 now have runnable examples in
  `examples/std/` (each compiled, run, output recorded, and
  `yevc fmt --check` clean), so all 118 units have a page and
  an example. The generator also handles a future missing
  example honestly instead of crashing.
- One real defect found and fixed: `std/android_transport15.yev`
  called `crypto_string_of` without importing `crypto.yev`, so
  importing the unit alone failed. Import added (additions
  only); its example now runs (`next_id=1`, `ops=0`).

## Item 32 — device acceptance checklist

`docs/DEVICE_ACCEPTANCE.md`: a per-run record block (date,
tester, device make/model, Android version/API, APK
versionName/versionCode, sha256, install source) and
pass/fail/n-a rows for install, open/first frame, core task
flow (Arabic input, bidi, tabs, delete), each capability the
reference app actually declares (notifications grant/deny,
haptics, sensors, cold/warm deep links, share in/out, SAF
picker, Keystore secure backup, TalkBack, rotation, dark
mode/font scale, offline), and data persistence (force-stop,
reboot, kill mid-edit, update install, Arabic text
round-trip). Camera/location/microphone/biometrics/Bluetooth/
NFC are listed as not in this app (no permission declared),
so they cannot be marked proven by this checklist.

## Verification

- `python3 scripts/gen_std_docs.py` → 118 units, 120 pages,
  status units (1)=10 (2)=35 (3)=73; `--check` OK.
- `python3 scripts/check_closure36_d.py` → 0 failures
  (generator freshness/counts, page+example per unit, STATUS
  rows, README count/assets/links/narrowed claims/English
  only, checklist coverage).
- All 15 new examples compiled and run with recorded stdout.
- Count-drift negative test above.
- `scripts/check_closure_docs.py` regression (1348 checks):
  its hardcoded unit count was stale (103) and it crashed
  decoding a binary example output; both fixed (118,
  `errors="replace"`). One in-scope failure was a stale
  `examples/std/mqtt_broker.yev` (old 2-arg signature, mangled
  formatting) — fixed to the current signature, verified
  running, page regenerated. The other 10 failures are
  pre-existing `examples/closure*.yev` programs (SQLite
  "cannot write database file" / "unknown mode", two
  timeouts) that also fail alone in a clean directory and
  are untouched by this track; not claimed green.
- No Rust code touched, so `cargo fmt` does not apply; new
  `.yev` examples are `yevc fmt --check` clean.
