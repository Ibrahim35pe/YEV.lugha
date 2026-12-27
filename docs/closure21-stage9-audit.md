# Closure batch 21 track E — stage 9 audit (before batch 21)

Base `e815c2f` (closure batch 20 merged), branch
`closure21-e`, worktree `~/workspace/yev-wt21e`.
Audit only in this document; the test-tooling tails it
names as T1–T6 are closed in `docs/closure21-e.md`.
Additions only, no new std units, no push. Blocked
tracks untouched (`yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media` — note `std/media.yev` is the
blocked unit; `std/media_session.yev` below is a
different, stage-9 unit). Phone/device proof last.

Sources, exhaustively: `docs/closure-stage9.md` (the
stage-9 scope and first classification),
`docs/closure9-stages.md` (stage 9 remainders),
`docs/closure12-stage9.md`, `docs/closure15-c.md`
(stage 9 sections), `docs/closure20-c.md` (stage 9 /
stages 9–11 sections), plus the stage-9 sections of
batches 16–19 (`closure16-c`, `closure17-c`,
`closure18-d`, `closure19-c`), which supersede the
earlier remainder lists where they close an item
(target dev-dependencies and CLI `dep/feature`,
renamed dependencies, dev-dependency test resolution,
workspace-inherited dev-dependencies, formatter
comment claims). An item is listed as remaining only
if no later batch closed it.

Counters at base, unchanged by this audit: **118 std
units, 5 libraries complete in full here, 30 complete
except deferred device proof, chapters 0/31 in the
documents' full sense, no stage 1–13 fully closed.**
Stage 9 is not closed; this audit counts exactly why.

## Components (15) and classification

Stage-9 scope from `closure-stage9.md` is 13
components; batches 15/20 added two stage-9-scoped
surfaces (Studio lockfile UI, test tooling), counted
here so the list is exhaustive.

### (1) Complete in full here — 8

The deepen9 remainders for these were closed in
`closure-stage9.md` and no later batch named a new
remainder for any of them. Declared limits are part
of the design, not remainders, and are restated so
"complete" is not read as more than it is:

1. **encoding** (`std/encoding.yev`) — base85/ascii85
   (`z`), quoted-printable, byte-exact vs Python.
2. **hash** (`std/hash.yev`) — SHA-512/224, SHA-512/256,
   BLAKE2s keyed/variable-length; MD5/SHA-1
   interoperability only, by design.
3. **random** (`std/random.yev`) — seed-from-string,
   state export/import, clone. Not cryptographically
   secure, by declaration.
4. **decimal** (`std/decimal.yev`) — exp/ln/log10 in
   decimal arithmetic, exact fma. Finite-only, no
   negative zero, by declaration.
5. **url** (`std/url.yev`) — DNS hostname validation,
   WHATWG normalisation for special schemes.
6. **toml** (`std/toml.yev`) — TOML 1.1 escapes,
   optional seconds, structured datetimes. Integers
   fit `Int`, by declaration.
7. **xml** (`std/xml.yev`) — namespace resolution,
   XPath subset. DTD entities rejected by design.
8. **ini** (`std/ini.yev`) — configparser options
   surface, full Unicode key lower-casing.

### (2) Complete except device/external proof — 4

Decision/state logic complete and tested here; what
remains needs a device, a real window, or hosting:

9. **biometric** (`std/biometric.yev`) — policies,
   persistence, decision, authenticator-set validity.
   Remaining: D1.
10. **photo** (`std/photo.yev`) — albums/favourites,
    EXIF model, DMS/haversine. Remaining: D2.
11. **media_session** (`std/media_session.yev`) —
    pitch/crossfade model, session persistence.
    Remaining: D3.
12. **Studio lockfile UI** (batch 15) — `/api/packages`
    parses real `yev.lock` v2 merged with manifest
    requirements, verified over HTTP against the real
    Studio binary. Remaining: D4.

### (3) Remainders closable here — 3

13. **formatter** (`src/fmt.rs`) — canonicalizations
    print as written (locked in batch 15);
    intra-expression comments stay in place (batch 12,
    extended 16–20 through binding/name/variant/
    declaration-name claims). Remaining: F1–F6.
14. **package manager** (`src/tools.rs` et al.) —
    multi-version graph incl. 0.0.x classes, `cfg(...)`
    target dependencies, feature unification incl.
    `dep/feature`/weak/implicit, renamed dependencies,
    dev-dependencies resolving in `yevc test` builds
    (incl. workspace-inherited). Remaining: P1–P4,
    plus the external D5.
15. **test tooling** (`yevc test`, stages 9/11 scope
    per batch 20; discovery/coverage from stage 7) —
    program/unit/property discovery, `--list`,
    `--filter`, coverage incl. generic/async/
    reference-returning bodies and tail lines
    (batch 16), JUnit report (batch 20). Remaining
    before batch 21: T1–T6.

## Exact remaining count BEFORE batch 21

**21 remaining items** across the 7 components that
are not class (1): **16 closable here** and
**5 device/external/hosted**. Itemised, each counted
once:

Closable here (16):

- F1. Formatter: exact intra-pattern comment placement
  is not reconstructed (patterns carry no spans); the
  comment renders immediately after the pattern
  (batches 16–20, still the named limit).
- F2. Formatter: a comment after the last
  sub-expression of a construct prints as that
  construct's trailing comment (batch 12).
- F3. Formatter: a comment inside a type
  (`List</* c */ Int>`) prints before the value/body
  that follows it, inside the same construct
  (batch 12).
- F4. Formatter: a comment after an untyped lambda's
  closing pipe is not claimed (batch 15).
- F5. Formatter: the class type-parameter comment
  claim is skipped when the parent takes type
  arguments (batch 20).
- F6. Formatter: member-level (struct field / enum
  variant / class member) trailing attachment is not
  bounded by the next member (batch 12; later batches
  bounded binding/name/variant claims but did not
  claim this one).
- P1. Packages: dev-dependencies are not written to
  `yev.lock`; a registry dev-dependency re-resolves
  by requirement each test run (batches 18–20).
- P2. Packages: plain-importing two versions of one
  package collides on declaration names; aliasing one
  import is the workaround (batches 12–20).
- P3. Packages: a dependency declared for two
  host-matching targets with incompatible
  requirements resolves as two versions and the import
  is ambiguous (loader refuses by name) rather than a
  manifest error (batch 12).
- P4. Packages: no build-dependencies
  (`[target.*.dev-dependencies]` exists since
  batch 16; build-dependencies were never added).
- T1. Test tooling: JUnit report counts every
  non-pass as a `<failure>`; build/timeout/read/
  harness/spawn cases are not distinguished as
  `<error>` (batch 20 shipped `errors="0"` always).
- T2. Test tooling: coverage has text/JSON reports
  only; no LCOV tracefile for CI coverage services.
- T3. Test tooling: per-test timeout is settable only
  via `YEV_TEST_TIMEOUT_MS`; no `--timeout-ms` flag.
- T4. Test tooling: `--filter` is substring-only; no
  exact-name matching, so `test_ok` also selects
  `test_ok_extra`.
- T5. Test tooling: near-miss `test_*`/`prop_*`
  functions (async, generic, with parameters, wrong
  return type) are silently not discovered, and unit
  tests in a `tests/` file with a sibling `.expected`
  are silently not run; `--list` shows neither.
- T6. Test tooling: `--list` combined with
  `--coverage*` is silently accepted though nothing
  runs (the `--junit` combination is refused), and
  the `cmd_test` doc comment still claims
  generic/async/tail lines are not counted by
  coverage, superseded in batch 16.

Device/external/hosted (5):

- D1. Biometric OS adapters (prompt / keystore
  CryptoObject) and phone proof — final phone stage.
- D2. Photo gallery/picker adapters and phone proof.
- D3. Media-session OS session/route adapters and
  phone proof.
- D4. Studio lockfile UI real-window/device proof
  (logic verified over HTTP here).
- D5. Hosted public registry instance (external
  hosting; the local registry, signing, accounts and
  transparency surfaces exist — a public hosted
  instance does not).

## What batch 21 does to this count

Track E closes T1–T6 (see `docs/closure21-e.md`),
moving test tooling to class (1) within its
stage-9/11 scope. After batch 21 the stage-9
remaining count is **15 items: 10 closable here**
(F1–F6, P1–P4) **and 5 device/external/hosted**
(D1–D5). No other component changes class, and the
global counters (118 units, 5 full, 30 except device
proof, chapters 0/31, no stage closed) are unchanged:
closing test-tooling tails does not close stage 9.
