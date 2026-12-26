# Closure batch 17 track C — stages 8–11 remainders

Base `7d03e19` (closure batch 16 merged counters), branch
`closure17-c`, worktree `~/workspace/yev-wt17-c`.
Additions only, **no new std units**; local commit, no push.
Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) not attempted — `std/device.yev`,
`std/media.yev` and the blocked yev.net runtime surface are
untouched. Phone/device proof last, as ordered.

Evidence: `scripts/check_closure17_c.py` — ****60/60****
(cloud pooled h2 live against `https_serve_dynamic` with
this script as IPC host, plus HTTP/1.1 ALPN fallback
against a Python ssl server; trace/profile method counts
incl. recursion and early return; formatter comment
placement + idempotence + run-the-output; renamed
packages against a local registry; byte-mode named regex
groups against Python `re` on bytes; kv expiry-aware
conditional writes; Android runtime-permission matrix;
Studio duplicate/align/distribute over HTTP against the
real Studio binary). Example: `examples/closure17_c.yev`
imports the touched units together and runs.

Counters unchanged: **118 std units, 5 libraries complete
in full here, 29+ complete except deferred device proof,
chapters 0/31 in the documents' full sense, no stage 1–13
fully closed.** This batch closes named remainders inside
stages 8–11; it does not close any stage, and no library is
reclassified upward on this evidence.

## Stage 8 — cloud pooled HTTP/2

The batch-16 remainder ("no pooled h2 reuse") is closed:
with `cloud_set_http2(client, true)` **and**
`cloud_set_keep_alive(client, true)`, an h2-negotiated
connection is kept in the pool (`pooled_h2`) and reused
across requests; `pool_opened`/`pool_reused` count h2
connections exactly like HTTP/1.1 ones. Mandatory CA
verification and the mTLS identity apply through the same
`cloud_tls_config`; request headers mirror
`cloud_build_request` (authority, api key, HMAC signing,
content type, caller headers; connection-specific headers
dropped, authorization/cookie never-indexed). A pooled
connection the peer dropped (closed/GOAWAY before the
request, or a failed request on a reused connection) is
replaced, with a single fresh retry for idempotent
methods only — a non-idempotent request is never
replayed. A GOAWAY after a response drops the pool for
the next request. A server negotiating `http/1.1` (or no
ALPN) falls back to the one-shot HTTP/1.1 attempt; any
other ALPN is refused by name. Without keep-alive, h2
stays one connection per request (batch-16 behaviour).

Honest limits: requests are sequential on the pooled
connection (no concurrent multiplexing from this client);
the ALPN-fallback path reconnects rather than speaking
HTTP/1.1 on the already-open connection; live mTLS+h2 is
still not tested (`https_serve_dynamic` does not require
a client certificate); plain-HTTP h2c is still not
offered.

Verified live: two GETs over one connection
(`pool_opened=1`, `pool_reused=1`, both requests reached
the IPC host in order); fallback against a Python ssl
server offering only `http/1.1`.

Note: `scripts/check_closure16_c.py` asserted
`pool_opened=0` for an h2 client **with keep-alive on**,
and its fallback server accepted a single connection;
both expectations are superseded by this batch (pooling
is what keep-alive now means for h2, and the fallback
reconnects). Its trace check likewise asserted methods
are named not-traced, superseded by trace/profile
methods above. All other batch-16 checks stand (see
Regression).

## Stage 8 — debugger: trace/profile methods

Trace/profile no longer skip methods. Impl and class
methods instrument in place under `Owner::method`: an
enter event with rendered arguments, then a **deferred**
exit event. Defer runs on every return path (early
return and tail expression alike), so enter/exit pair
exactly and call counts / inclusive times in
`yevc trace` and `yevc profile` (incl. `--json`) are
correct for recursive methods too. Debug mode is
unchanged (enter + line events, host reconciliation).

Named remainders, honestly: a method exit carries no
return value (a defer cannot see it); generic/async/
reference-returning/generator/variadic methods stay
skipped by name in trace/profile, as in debug;
per-thread identity in events is still missing; `self`
and reference parameters are still not settable in
debug. Device debugging stays with the final phone
stage.

Verified: trace of `Counter::add` (2 calls, one early
return) and recursive `Counter::fact` (4 calls, max
depth 5 incl. `main`), profile `--json` summary counts.

## Stage 9 — formatter comment tails

- A comment inside a tuple let-pattern stays with the
  pattern: `let (a, b) /* first */ = p;` (it used to
  relocate before the value).
- A comment inside a type-parameter list stays inside
  the angle brackets: `fn generic<T /* type */>(v: T)`
  (it used to relocate before the first parameter). The
  claim is guarded by a `>` in the code between the
  comment and the parameter list, so a comment before
  the first parameter itself is not stolen.

Exact intra-pattern placement is still not reconstructed
(patterns carry no spans) — the comment renders
immediately after the pattern, as in batch 16.
Idempotent and run-the-output verified; unit tests in
`src/fmt.rs`.

## Stage 9 — packages: renamed dependencies

The batch-16 named remainder is closed:
`alias = { package = "real", version = "..." }` (also
with `path`, `optional`, `features`, target and
dev-dependency sections, and workspace inheritance).

- The alias is the declared name: `[features]`
  `dep:alias`, CLI `--features alias/feature`, and
  `import "pkg:alias"` all name the alias.
- Resolution, the registry, lock pins and `yev.lock`
  use the real package name, so two aliases of one
  package at different requirements resolve as two
  versions of the real package (verified: lock carries
  `lib 1.0.0` and `lib 2.0.0`, no alias names).
- Path dependencies are declared under the alias and
  the local package must carry the real name; workspace
  members match by real name. A rename declared in
  `[workspace.dependencies]` is inherited by members; a
  member-side rename to a different package conflicts
  by name.
- `yevc update`/`outdated`/`remove` are rename-aware:
  registry queries and lock lines use the real name,
  `update` rewrites only the `version` value inside the
  inline table (package/features/optional preserved),
  and removing one alias keeps the real package's lock
  lines while another alias still needs it.
- An invalid real name is refused by name at parse.

Named remainders: plain-importing two versions of one
package still collides on declaration names (pre-existing,
closure12); dev-dependencies are still parsed/validated/
host-selected only, with no test-build resolution.

Verified against a local registry: alias import of v1
with v2 also resolved, renamed path dependency,
optional renamed dependency via `dep:alias`, invalid
name refusal; unit test in `src/tools.rs`.

## Stage 10 — regex byte-mode named groups

The batch-16 remainder ("named-group lookup in byte mode
(index only)") is closed. The byte parser records capture
names (`(?<name>...)` and `(?P<name>...)`); names are
ASCII identifiers (letter/underscore first), duplicates
and malformed names (incl. lookbehind/backreference
shapes) are refused, and a `{m,n}` re-parse reuses the
recorded slot/name. New API, mirroring the Unicode
engine: `regex_bytes_group_index` / `_group_name` /
`_capture_named`, and through the dispatcher
`regex11_group_index` / `_group_name` /
`_capture_named` (both modes; unknown/empty name is
-1/`""`/`None`, a non-participating group is `None`).

Verified against Python `re` on bytes: named spans,
index/name round-trip, duplicate/invalid refusal,
repeated group, alternation non-participation, Unicode
route. Named remainders unchanged: mixed byte/Unicode
NFA, negated full-fold classes, POSIX tag DFA,
worst-case search shape.

## Stage 10 — kv expiry-aware conditional writes

`kv_compare_and_swap` / `kv_apply_batch_if` consult the
raw latest value (no clock in their signatures), so an
expired-but-unpurged key still counted as present. The
new `kv_compare_and_swap_at(..., now_ms)` and
`kv_apply_batch_if_at(..., now_ms)` check expectations
against `kv_get_at` under the store lock: an expired key
matches an absent expectation and never a value
expectation (Redis WATCH/MULTI parity). Successful
puts clear TTL, deletes remove it; failed expectation,
duplicate expectation key, TTL-reserved key, contended
lock or write failure returns false with the store
unchanged — same contract as the raw forms.

Verified: raw CAS still sees the expired value,
expiry-aware CAS refuses the value expectation and
accepts the absent one, conditional batch applies once
and refuses when stale.

## Stages 10–11 — Android runtime-permission decisions

`std/android_decisions.yev` gains
`and11_runtime_permission_decide(sdk, capability,
declared, granted, can_request, foreground_granted)` in
the same decision-layer style (bridge supplies facts; no
OS prompt, no device), covering the remaining dangerous
families: camera/microphone/contacts/calendar/sms/phone
and coarse/fine location (install-time before SDK 23,
runtime from 23); background location (follows
foreground before 29, separate permission from 29,
foreground-first incremental request from 30);
Bluetooth connect/scan/advertise (install-time
`BLUETOOTH`/`BLUETOOTH_ADMIN` before 31, runtime
`BLUETOOTH_*` from 31); activity recognition (none
before 29, runtime from 29); nearby Wi-Fi (fine location
before 33, `NEARBY_WIFI_DEVICES` from 33); body sensors
(runtime from 23) and background body sensors (separate
from 33, foreground first). Outcomes distinguish
can-use, must-request, permanently-denied fallback,
manifest-missing, foreground-first and unknown
capability; permission strings mirror the Android SDK.

Verified with a table-driven matrix in the check
script. Device proof remains last; decision layer only.

## Stage 11 — Studio duplicate / align / distribute

The designer session gains three mutating ops (undo/redo
cover them like every op, refused ops roll back whole):

- `duplicate`: deep-copies the selected subtree beside
  the original (same parent, offset 16,16), every copied
  widget under a fresh unique name (`name_copy`,
  `name_copy2`, ...).
- `align`: same-parent widgets to the group's
  left/right/top/bottom/center_x/center_y.
- `distribute`: at least three same-parent widgets with
  equal gaps along x/y, first and last staying put.

Mixed parents are refused (coordinates are
parent-relative, so aligning across parents would lie),
as are unknown names/edges/axes. The UI gains duplicate
and align-left/align-top buttons (align applies to the
selected widget's siblings).

Verified: served UI contains the buttons/logic;
duplicate/align/distribute and refusals over HTTP
against the real Studio binary; unit test in
`studio/src/designer.rs`. Real window/device proof
stays last.

## Regression

- `cargo build --release` and Studio
  `cargo build --release` clean; `cargo fmt --check`
  clean in both crates; `cargo test --release`
  **115 passed** (incl. new formatter and renamed-
  dependency unit tests); Studio `cargo test --release`
  **18 passed** (incl. duplicate/align/distribute).
- `scripts/check_closure17_c.py` — **60/60**.
- `scripts/check_closure15_c.py` — **35/35**;
  `scripts/check_deepen11_regex.py` — passed (402
  reference comparisons).
- `scripts/check_closure16_c.py` — all checks pass
  except the two superseded expectations named above
  (trace methods not-traced; cloud h2 does-not-pool,
  whose single-connection fallback server then cannot
  serve the reconnect). Its regex/kv/decisions/Studio/
  example sections were re-run separately: 53/53.
- Std unit count verified 118 before commit; no new
  file under `std/`.
