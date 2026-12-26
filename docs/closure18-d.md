# Closure batch 18 track D — stages 8–11 remainders

Base `00f1775` (closure batch 17 merged), branch
`closure18-d`, worktree `~/workspace/yev-wt18d`.
Additions only, **no new std units**; local commit, no
push. Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) not attempted — `std/device.yev`,
`std/media.yev` and the blocked yev.net runtime surface
are untouched. Phone/device proof last, as ordered.

Evidence: `scripts/check_closure18_stage811.py` —
**87/87** (cloud ALPN fallback against a Python ssl
server counting connections; trace/debug sessions
against the real binary; formatter placement +
idempotence + run-the-output; dev-dependency test
builds against path/renamed/registry packages; regex
full folding against Python `str.casefold`; kv
rename/copy/conditional-expiry; Android special-access
matrix; Studio group/ungroup over HTTP against the
real Studio binary). Example:
`examples/closure18_d.yev` imports the touched units
together and runs.

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This batch closes
named remainders inside stages 8–11; it does not close
any stage, and no library is reclassified upward on
this evidence.

## Stage 8 — cloud ALPN fallback on the open connection

The batch-17 remainder ("the ALPN-fallback path
reconnects rather than speaking HTTP/1.1 on the
already-open connection") is closed. When a pooled
h2 attempt negotiates `http/1.1` (or no ALPN), the
connection becomes the pooled HTTP/1.1 connection
(`pooled_fresh`, so its first use counts as the open,
not a reuse) and the request is spoken on it; the
decline is remembered (`h2_declined`) so later
requests go straight to the pooled HTTP/1.1 path
instead of re-offering h2. `cloud_set_http2` resets
the decline (a peer may have been upgraded).
Mandatory CA verification and the mTLS identity are
unchanged; an unsupported ALPN is still refused by
name and closed.

Verified live: two keep-alive GETs against a Python
ssl server offering only `http/1.1` — exactly one TLS
connection server-side, both requests on it,
`pool_opened=1`, `pool_reused=1`, `last_alpn=http/1.1`,
`h2_declined=true`.

Honest limits unchanged: pooled h2 requests are
sequential (no concurrent multiplexing), live mTLS+h2
still untested, plain-HTTP h2c still not offered.

## Stage 8 — debugger: generic/async/variadic methods

The batch-17 remainder is closed: generic, async,
reference-returning and variadic methods instrument in
place in debug and trace/profile like plain methods.
In-place instrumentation needs no wrapper, so no
calling convention has to be reproduced: generic
values render as `<T>`, an async method's enter/line
events fire when its body runs, a variadic parameter
renders as its list (`xs=[1, 2, 3]`), and the deferred
exit pairs enter/exit in trace. (Reference-returning
methods are in fact rejected by the checker today, so
that arm of the old skip list was dead.) Generator
methods stay skipped by name: their body runs on the
generator thread across yields, so a debug wait there
would park the producer while the host waits for the
consumer. Per-thread identity in events and
`self`/reference-parameter `set` remain named
remainders; device debugging stays with the final
phone stage.

Verified: trace of generic + async + variadic methods
(enter/exit pairs, summary counts, output intact) and
a debug breakpoint inside the generic method.

## Stage 9 — formatter binding comments

A comment between a binding and its punctuation stays
there: `let x /* c */ = 1`, `var y /* c */: Int = 2`,
`for i /* c */ in 0..3`, `for v /* c */ in xs`,
`guard let x /* c */ = o else { … }`. These used to
relocate after the `=`/`:`/`in`, before the
type/value/iterable that followed. A comment after the
punctuation (`let z: /* c */ Int`, `for v in /* c */
xs`) keeps its place too — the claim is guarded by
the punctuation appearing in the code between the
comment and the following construct, the same
mechanism as the pattern/type-parameter claims.
Idempotent and run-the-output verified; unit test in
`src/fmt.rs`. Exact intra-pattern placement remains
the named limit (patterns carry no spans).

## Stage 9 — packages: dev-dependencies resolve in tests

The batch-16/17 remainder ("dev-dependencies are
parsed/validated/host-selected only, with no test-build
resolution") is closed. Dev-dependency paths are now
recorded at parse time (plain and host-matching
`[target.*.dev-dependencies]`, by alias — the path used
to be dropped, so `import "pkg:<dev-dep>"` fell
through to the registry), and `yevc test` builds
resolve dev-dependencies — path, renamed
(`alias = { package = "real", path = … }`, imported by
alias), and registry requirements (the declared
requirement picks the version) — in program tests and
in `src/` unit tests alike. A normal build does not
see them (verified: importing a dev-only package from
`src/main.yev` fails as before), and the graph
resolver/lockfile never include them, so a published
package's consumers are unaffected.

Named remainders: dev-dependencies are not written to
`yev.lock` (a registry dev-dependency re-resolves by
requirement each test run), workspace-inherited
dev-dependencies (`workspace = true` in
`[dev-dependencies]`) are not recorded, and
plain-importing two versions of one package still
collides on declaration names (pre-existing,
closure12).

## Stage 10 — regex full case folding

Case-insensitive literal atoms now fold fully
(CaseFolding.txt status F, Unicode 15.0, 104
codepoints), in both directions: a literal `ß` also
matches `ss`/`SS`/`Ss` and `ẞ`; the literal sequence
`ss` also matches `ß`; `ffi` matches `ﬃ`, `st`
matches `ﬅ`/`ﬆ`, `İ` matches `i` + combining dot
above, and the Greek ypogegrammeni series folds the
same way. A quantifier after a literal run binds to
its last literal only (`ss+` never merges), classes
stay single-codepoint (`[ß]` does not match `ss`, as
in Rust/Python), ASCII mode `(?a)` does not full-fold,
and case-sensitive matching is unchanged.

This is a named YEV extension: Python `re` and Rust
regex do simple folding only, so
`scripts/check_deepen11_regex.py` now reports exactly
one reference mismatch — `(?i)ß` on `SS`, formerly
`NONE`, now `0,2` — which is the feature, superseding
that expectation. Locale (Turkish/Azeri) folding
inside regex itself, mixed byte/Unicode NFA, POSIX
tag DFA and worst-case search shape remain named
remainders.

## Stage 10 — kv rename/copy/conditional expiry

Redis-parity key operations the unit did not have, all
under the store lock as one crash-atomic rewrite and
expiry-aware at the caller's `now_ms` (an expired
source is absent; an expired destination does not
block a no-replace operation):

- `kv_rename_at(path, from, to, replace, now_ms)` —
  RENAME / RENAMENX; TTL moves with the value, a
  replaced destination's old TTL never survives.
- `kv_copy_at(...)` — COPY with the same rules; the
  source keeps value and TTL.
- `kv_expire_at_if(path, key, expires_at_ms, mode,
  now_ms)` — EXPIRE `nx|xx|gt|lt|always` (no current
  expiry counts as infinite for gt/lt); an expiry at
  or before `now_ms` deletes the key when the
  condition holds.
- `kv_get_and_expire_at(path, key, ttl_ms, now_ms)` —
  GETEX: read and set expiry (`ttl_ms > 0`), persist
  (`== 0`), or leave (`< 0`) in one locked step.

TTL-reserved keys, missing/expired sources, same-key
rename/copy, unknown modes and contended locks return
false/`None` with the store unchanged.

## Stages 10–11 — Android special-access decisions

`std/android_decisions.yev` gains
`and11_special_access_decide(sdk, capability, declared,
granted)` and `and11_special_access_settings_action`
for the access families that are not runtime
permissions — the user grants them per app in Settings
(or a system consent dialog), and declaring the
permission is necessary but never sufficient: overlay
(`SYSTEM_ALERT_WINDOW`, Settings grant from SDK 23),
write-settings (23), all-files access (legacy storage
runtime permission before 30,
`MANAGE_EXTERNAL_STORAGE` Settings grant from 30),
install-unknown-apps (per-app from 26),
battery-optimization exemption (23), usage stats
(appop from 21), notification listener / accessibility
/ device admin (service/receiver declaration + user
enablement), VPN (consent dialog, no permission),
picture-in-picture (26+, appop), and full-screen
intent (declared auto-grant before 34, per-app
Settings grant from 34). A new action
`AND11_PERM_SETTINGS_GRANT` (6) distinguishes "send
the user to Settings" from a runtime request, and the
Settings intent strings mirror
`android.provider.Settings` exactly. Decision layer
only; device proof remains last.

## Stage 11 — Studio group/ungroup

The designer session gains two mutating ops (undo/redo
cover them, refused ops roll back whole):

- `group`: same-parent widgets (at least two) into a
  new panel at their bounding box — fresh name
  (`group`, `group2`, …) or a caller-supplied one —
  children rebased to the panel frame, sibling order
  and the first widget's slot preserved, absolute
  preview coordinates unchanged.
- `ungroup`: a panel's children take its slot in the
  parent, rebased by the panel offset. Non-panels and
  empty panels are refused (delete is the empty case).

Mixed parents are refused, as align/distribute do.
The UI gains group (selected widget with its siblings)
and ungroup buttons. Verified over HTTP against the
real Studio binary plus a unit test in
`studio/src/designer.rs`. Real window/device proof
stays last.

## Regression

- `cargo build --release` and Studio
  `cargo build --release` clean; `cargo fmt --check`
  clean in both crates; `cargo test --release`
  **120 passed** (incl. new formatter binding-comment
  test and dev-path assertions); Studio
  `cargo test --release` **19 passed** (incl.
  group/ungroup).
- `scripts/check_closure18_stage811.py` — **87/87**.
- `scripts/check_closure17_c.py` — **60/60**;
  `scripts/check_closure15_c.py` — **35/35**.
- `scripts/check_closure16_c.py` — 79/81; the two
  failures are the batch-17-superseded expectations
  named in `docs/closure17-c.md` (trace methods
  not-traced; cloud h2 does-not-pool), unchanged.
- `scripts/check_deepen11_regex.py` — one reference
  mismatch, the superseded full-fold case named above.
- Std unit count verified 118 before commit; no new
  file under `std/`.
