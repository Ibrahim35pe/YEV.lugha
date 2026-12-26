# Closure batch 19 track C — stages 8–11 remainders

Base `d252129` (closure batch 18 merged), branch
`closure19-c`, worktree `~/workspace/yev-wt19c`.
Additions only, **no new std units**; local commit, no
push. Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) not attempted — `std/device.yev`,
`std/media.yev` and the blocked yev.net runtime surface
are untouched. Phone/device proof last, as ordered.

Evidence: `scripts/check_closure19_c.sh` —
**93/93** (cloud h2c against the YEV HTTP/2 server
plus a raw-socket preface capture; formatter placement
+ idempotence + run-the-output; workspace dev-deps in
real `yevc test` builds; Turkic regex folding; kv
string ops; Android standby matrix; Studio match_size
over HTTP against the real Studio binary). Example:
`examples/closure19_c.yev` imports the touched units
together and runs.

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This batch closes
named remainders inside stages 8–11; it does not close
any stage, and no library is reclassified upward on
this evidence.

## Stage 8 — cloud h2c prior knowledge

The batch-18 remainder ("plain-HTTP h2c still not
offered") is closed. A plain-HTTP client with
`cloud_set_http2(client, true)` now speaks h2c prior
knowledge: the client connection preface goes out
immediately on the TCP connection, pooled/reused and
stale-retried (idempotent only) exactly like the TLS
h2 path, `last_alpn` reports `"h2c"`, and `:scheme`
is `http`. There is deliberately no HTTP/1.1 Upgrade
dance and no fallback — the preface bytes are already
sent, so an HTTP/1.1-only peer fails the request by
name instead of being silently downgraded. Without
keep-alive it is one connection per request, closed
after. TLS behaviour is unchanged (ALPN negotiation,
mandatory CA verification, mTLS identity, ALPN
fallback on the open connection from batch 18).

Verified live: two keep-alive GETs against the YEV
HTTP/2 server, `pool_opened=1`, `pool_reused=1`,
`last_alpn=h2c`; a raw Python socket peer receives
`PRI * HTTP/2.0` as the first bytes and its HTTP/1.1
answer fails the request (no fallback).

Honest limits unchanged: pooled h2/h2c requests are
sequential (no concurrent multiplexing), live
mTLS+h2 still untested.

## Stage 9 — formatter name and variant comments

Comments between a name and its punctuation stay
there, extending the batch-18 binding claim to the
remaining name forms: struct/special/class/actor
fields (`x /* c */: Int`), function/trait/lambda
parameters (`a /* c */: Int`, variadic included),
struct-literal fields and named arguments
(`x /* c */: 1`), and constants
(`const K /* c */: Int`). A comment after the colon
keeps its place too — the claim is guarded by the
colon appearing in the code between the comment and
the following type/value, the same mechanism as the
binding claims. Enum variant comments stay before
the comma (`A /* c */,`, `B(Int) /* c */,`) instead
of relocating after it as trailing comments; the
claim is guarded by the variant's own punctuation
following the comment, so a comment after the comma
or inside a payload before a payload comma is not
claimed there, and the already-formatted form is
idempotent. Unit test in `src/fmt.rs`. Exact
intra-pattern placement remains the named limit
(patterns carry no spans).

## Stage 9 — packages: workspace-inherited dev-dependencies

The batch-18 remainder ("workspace-inherited
dev-dependencies (`workspace = true` in
`[dev-dependencies]`) are not recorded") is closed.
Plain and host-matching
`[target.*.dev-dependencies]` declarations with
`{ workspace = true }` are recorded at parse time
(they used to be recorded with requirement `*` and
no path, so a test import fell through to the
registry) and resolved in `load_workspace` against
the root `[workspace.dependencies]`: the root
requirement, the root-relative path (made absolute)
and a root rename (`alias = { package = "real",
... }`) are inherited into the dev lists, with the
same named refusals as normal inheritance (undeclared
at the root, member/root rename conflict). Resolution
in `yevc test` builds, invisibility to normal builds
and exclusion from the graph resolver/lockfile are
the batch-18 dev-dependency semantics, unchanged.

Verified with a real workspace: renamed path
dev-dependency inherited and imported by alias in
tests, invisible to a normal build, root requirement
`^2.0.0` against helper 1.2.0 refused by name while
`^1.0.0` passes, undeclared-at-root refused by name,
and target dev-dependency inheritance. Unit test in
`src/tools.rs`.

Named remainders: dev-dependencies are still not
written to `yev.lock` (a registry dev-dependency
re-resolves by requirement each test run), and
plain-importing two versions of one package still
collides on declaration names (pre-existing,
closure12).

## Stage 10 — regex Turkish/Azeri locale folding

The batch-18 remainder ("locale (Turkish/Azeri)
folding inside regex itself") is closed.
`regex_compile_locale(pattern, ci, locale)` accepts
`"tr"`/`"az"` (optional region/script suffix, e.g.
`"tr-TR"`) for Turkish/Azeri folding —
CaseFolding.txt status T: `I` ↔ `ı` (U+0131) and
`İ` (U+0130) ↔ `i`, and the default `I`/`i` pairing
does not apply. It holds in literal atoms, character
classes (including negated classes, fold-closed
before negation), ASCII mode `(?a)` (Turkic `I` does
not fold to `i` there either), and full folding
(`İ` folds to plain `i`, not `i` + combining dot,
in both directions; `ß`/`SS` full folding is
unchanged). `""`/`"root"`/`"und"` select the default
Unicode folding; any other locale is refused
(`None`) rather than silently folded by the wrong
rules. Case-sensitive compilation is unaffected.

Mixed byte/Unicode NFA, POSIX tag DFA and worst-case
search shape remain named remainders.

## Stage 10 — kv string operations

Redis-parity string commands the unit did not have,
all under the store lock as one crash-atomic rewrite
and expiry-aware at the caller's `now_ms` (a live key
keeps its TTL; an expired key is absent and its TTL
never survives into the new value):

- `kv_append_at(path, key, suffix, now_ms)` — APPEND;
  returns the new byte length, creates absent/expired.
- `kv_strlen_at(path, key, now_ms)` — STRLEN.
- `kv_get_range_at(path, key, start, end, now_ms)` —
  GETRANGE: inclusive, negative indices from the end,
  clamped, empty/inverted/absent gives `""`.
- `kv_set_range_at(path, key, offset, value, now_ms)`
  — SETRANGE: zero-byte padding past the end (the
  store format escapes NUL, so padding round-trips),
  empty value is a no-op that creates nothing,
  negative offset or a result over 16 MiB refused.
- `kv_incr_by_float_at(path, key, delta, now_ms)` —
  INCRBYFLOAT: absent counts as 0, exact round-trip
  storage; a non-numeric stored value, non-finite
  delta or non-finite result returns `None` with the
  store unchanged.

TTL-reserved keys and contended locks fail
(`-1`/`""`/`None`) with the store unchanged.

## Stages 10–11 — Android standby/background decisions

`std/android_decisions.yev` gains
`and11_background_decide(sdk, bucket,
user_restricted, battery_exempt, user_initiated)`
for the background-work access family: the app
standby bucket (UsageStatsManager constants 10/20/
30/40/45/50, RESTRICTED from SDK 31), the user's
per-app background restriction, and the
battery-optimization exemption. Outcomes are
run-now / defer / user-initiated-only / blocked,
with the bucket's published JobScheduler periodic
floor (active 15 min, working set 4 h, frequent
8 h, rare/restricted/never no periodic job) and
expedited-job allowance. A user restriction blocks
scheduled work at every bucket and is not overridden
by an exemption; an exemption lifts the rare
deferral but never the restricted bucket; before
SDK 28 there are no buckets (Doze only); an unknown
bucket defers rather than guessing the app may run.
Decision layer only; device proof remains last.

## Stage 11 — Studio match_size

The designer session gains a `match_size` mutating op
(undo/redo cover it, refused ops roll back whole):
same-parent widgets (at least two) take the first
named widget's width, height or both, positions
untouched. Mixed parents, a single widget, an unknown
name and an unknown dimension are refused, as
align/distribute/group refuse. The UI gains a
match-size button (selected widget is the reference,
siblings follow). Verified over HTTP against the
real Studio binary plus a unit test in
`studio/src/designer.rs`. Real window/device proof
stays last.

## Regression

- `cargo build --release` and Studio
  `cargo build --release` clean; `cargo fmt --check`
  clean in both crates; `cargo test --release`
  **124 passed** (incl. new formatter name-comment
  test and workspace dev-dependency assertions);
  Studio `cargo test --release` **20 passed** (incl.
  match_size).
- `scripts/check_closure19_c.sh` — **93/93**.
- `scripts/check_closure18_stage811.py` — **87/87**;
  `scripts/check_closure17_c.py` — **60/60**.
- `scripts/check_deepen11_regex.py` — one reference
  mismatch, the batch-18 superseded full-fold case
  (`(?i)ß` on `SS`), unchanged.
- Std unit count verified 118 before commit; no new
  file under `std/`.
