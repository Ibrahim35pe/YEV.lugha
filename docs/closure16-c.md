# Closure batch 16 track C — stages 8–11 remainders

Base `34bf7cc` (closure batch 15 merged counters), branch
`closure16-c`, worktree `~/workspace/yev-closure16-c`.
Additions only, **no new std units**; local commit, no push.
Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) not attempted — `std/device.yev`,
`std/media.yev` and the blocked yev.net runtime surface are
untouched. Phone/device proof last, as ordered.

Evidence: `scripts/check_closure16_c.py` — **81/81**
(formatter comment placement + wrapping + idempotence +
run-the-output; trace/debug/DAP sessions against the real
binary; package builds against a local registry; cloud
HTTP/2 live against `https_serve_dynamic` with this script
as IPC host, plus HTTP/1.1 ALPN fallback against a Python
ssl server; byte-mode regex captures against Python `re` on
bytes; kv conditional batch incl. contended flock; Android
decision matrix; Studio designer reparent over HTTP against
the real Studio binary). Example:
`examples/closure16_c.yev` imports the touched units
together and runs.

Counters unchanged: **118 std units, 5 libraries complete
in full here, 29+ complete except deferred device proof,
chapters 0/31 in the documents' full sense, no stage 1–13
fully closed.** This batch closes named remainders inside
stages 8–11; it does not close any stage, and no library is
reclassified upward on this evidence.

## Stage 8 — cloud HTTP/2

`std/cloud.yev` now speaks HTTP/2, opt-in via
`cloud_set_http2(client, true)`: TLS requests offer ALPN
`["h2", "http/1.1"]` and speak whichever the server
negotiates (no ALPN or `http/1.1` keeps the existing
HTTP/1.1 path; any other negotiated protocol is refused by
name). The h2 transport is `https.yev`'s
`https_request_via_h2`; mandatory CA verification and the
mTLS identity apply on both transports through the same
`cloud_tls_config`. `client.last_alpn` records what the
last `cloud_request`/`cloud_request_full` negotiated.

Honest limits: an h2 request uses one connection and closes
it — there is no pooled h2 reuse, and keep-alive pooling
stays HTTP/1.1 (pool counters do not move for h2, verified).
Plain-HTTP clients are unaffected (no h2c). Live mTLS+h2
was not tested (`https_serve_dynamic` does not require a
client certificate); mTLS itself is unchanged and was
verified live in batch 14.

Verified live: h2 request against `https_serve_dynamic`
(200, body, `last_alpn=h2`, request reached the IPC host);
fallback against a Python ssl server offering only
`http/1.1` (`last_alpn=http/1.1`, server saw the same).

## Stage 8 — debugger / DAP: methods, generic, async, pattern `set`

The batch-15 named remainders are closed:

- **Methods** (impl and non-generic class methods) are
  instrumented in place under their own name — no wrapper,
  so trait dispatch is untouched. Debug mode emits an enter
  event `Owner::method`, line events with locals, parameter
  shadow copies, and a settable registry entry; function
  breakpoints accept `Owner::method` or the bare name, in
  the REPL and in DAP `setFunctionBreakpoints`. The host
  frame stack reconciles the missing exit event by popping
  returned method frames when the caller resumes (shared by
  REPL and DAP hosts).
- **Generic free functions** wrap when every type parameter
  appears in some parameter type, so call-site type
  arguments infer; a type parameter appearing only in the
  return type remains skipped by name. Generic values render
  as `<T>` — concrete rendering is not claimed.
- **Async free functions** wrap with `await` inside the
  wrapper; enter/exit events bracket the await.
- **Pattern bindings** are settable: binding types are
  derived from the scrutinee type (plain, `Some`/`Ok`/`Err`,
  declared enum variants incl. generic substitution, tuple
  elements, struct fields, `@` bindings, or-patterns).
  Unknown bindings render `?` and are not settable — no
  guessed type. A mutable shadow declaration at the top of
  the arm body carries the `set`; the guard still sees the
  original binding, because it evaluates before the shadow.
- Coverage now instruments generic/async/reference-returning
  free-function bodies and method bodies in place.

Named remainders, honestly: trace/profile still skip
methods (enter without exit would corrupt call counts, and
the trace summary says so); recursive methods share one
frame name, so depth is the outer call's while locals track
the innermost execution; per-thread identity in events is
still missing; reference-returning, generator and variadic
functions remain skipped by name; `self` and reference
parameters are not settable. Device debugging stays with
the final phone stage.

Verified: trace of generic + async functions with the right
result; debug breakpoint on `Counter::add` with `set n 100`
changing the result; line breakpoint in a match arm with
the pattern binding in `locals` and `set v 40` changing the
result; DAP over loopback with a method function breakpoint
and `stackTrace` showing the method frame.

## Stage 9 — formatter comments and long lines

- A comment written before a comma stays before the comma:
  parameter lists (free, trait/interface, lambda), call
  arguments, list elements and struct-literal fields —
  `fn add(a: Int /* first */, b: Int)`,
  `[1 /* one */, 2]`. A comment after the comma still
  attaches to the next element.
- A comment inside a pattern is claimed by the pattern and
  rendered immediately after it: `Some(v) /* inner */ =>`,
  `if let Some(w) /* w */ = o`,
  `var Some(z) /* z */ = o else`. Patterns carry no spans,
  so exact intra-pattern placement is not reconstructed —
  that is the honest limit; the comment is no longer
  relocated into the arm body or before the scrutinee.
- Long lines with no bracket to wrap at now wrap at
  depth-0 spaced binary operators, greedy-packed to 100
  columns with a 4-space continuation indent; string/char
  literals and block comments are skipped, operators inside
  brackets are left to bracket wrapping. Token stream
  unchanged and idempotent (verified).

## Stage 9 — packages: target dev-dependencies, CLI `dep/feature`

- `[target.<name>.dev-dependencies]` (plain target or
  `cfg(...)`) parses and validates like
  `[target.*.dependencies]`: unknown targets and duplicates
  against plain `[dev-dependencies]` are refused by name; a
  host-matching target joins `dev_dependencies`, a
  non-matching one is validated and excluded. Scope,
  honestly: dev-dependencies are still parsed/validated/
  host-selected only — they are not resolved into normal
  builds, and no test-build resolution is claimed.
- CLI `--features dep/feature` and weak
  `--features dep?/feature` now expand with exactly the
  feature-member semantics (shared code path): strong
  enables an optional dependency and requests the feature,
  weak only records the request, unknown dependencies are
  refused by name. Verified against a local registry: the
  strong form builds and runs with the transitive optional
  dependency in the lockfile; the weak form alone enables
  nothing.
- Renamed dependencies (`package = "real"`) remain a named
  remainder: they touch resolution, the lockfile and import
  mapping, and were not attempted in this track.

## Stage 10 — regex byte-mode captures

The byte NFA now emits SAVE states for capturing groups,
with the same slot-reuse rule as the Unicode engine (a
`{m,n}` re-parse reuses the slot recorded for that `(`).
`regex_bytes_captures` / `regex_bytes_captures_at` run a
priority-order Pike VM with leftmost-longest semantics —
lower-priority threads are not cut on a match, the
highest-priority caps at each end position are kept, a
longer match replaces them — returning flattened
`[s0, e0, s1, e1, ...]` byte spans (`-1, -1` for a
non-participating group). `regex11_captures` routes byte
mode there and Unicode mode to `regex_captures`; an
uncompiled pattern returns `None`. The existing
longest-match simulation traverses SAVE states, so byte
search/full-match/find-all are unchanged.

Verified against Python `re` on bytes: simple groups,
repeated group `{2,3}` slot reuse, alternation with a
non-participating group, invalid UTF-8 in the text, the
Unicode route, and the invalid-pattern refusal. Named
remainders: named-group lookup in byte mode (index only),
mixed byte/Unicode NFA, negated full-fold classes, POSIX
tag DFA, worst-case search shape.

## Stage 10 — kv conditional multi-key batch

`kv_apply_batch_if(path, expected, puts, deletes)` is the
multi-key form of `kv_compare_and_swap`: under one store
lock every expectation (`KvExpectation`, `None` = absent)
must hold against the current raw latest value
(`kv_get_opt` semantics, like CAS — TTL expiry is not
consulted), then puts/deletes apply as the same
crash-atomic rewrite as `kv_apply_batch` (puts win over
deletes, puts clear TTL, deletes remove TTL). Any failed
expectation, duplicate expectation key, TTL-reserved key in
any list, contended lock or write failure returns false
with the store unchanged. Verified incl. stale/absent
expectations leaving every key untouched and a contended
flock held from Python failing fast.

## Stages 10–11 — Android decision layer

`std/android_decisions.yev` gains, in the same unit and
style (bridge supplies SDK level and grant/declaration
facts; no OS prompt, no device):

- **Notification permission**: no runtime permission before
  SDK 33; from 33 `POST_NOTIFICATIONS` must be declared and
  granted — decisions distinguish can-post, must-request,
  permanently-denied fallback, and manifest-missing.
- **Foreground-service types**: from SDK 34 the matching
  `FOREGROUND_SERVICE_<TYPE>` permission and a manifest
  `foregroundServiceType` declaration are required (a
  `|`-separated declaration list is accepted); unknown
  types, undeclared types and missing permissions are
  refused by named outcome; camera/microphone/location
  additionally require the runtime permission while-in-use.
  Type and permission strings mirror the Android SDK.
- **Media/photo access**: SDK 33 granular
  `READ_MEDIA_IMAGES`/`_VIDEO`/`_AUDIO`, SDK 34 partial
  access (`READ_MEDIA_VISUAL_USER_SELECTED`, visual kinds
  only) as a distinct limited state, photo picker needing
  no permission, and the pre-33 legacy rule.

Verified with a table-driven matrix in the check script.
Device proof remains last; this is decision layer only.

## Stages 10–11 — biometric / photo / media / mobile / sort / dns / LSP

Evidence only, no reclassification: the check script
exercises representative decision paths (biometric lockout
duration, photo limited-access naming, media-session
prepare/play/pause, mobile app validation) imported
together with the touched units. These remain decision/
state layers, complete except deferred device proof — not
"complete here", and the counter does not move.

Sort: the batch-15 remainder "parallel sort" is stale at
project level and is reclassified by evidence —
`std/sort_parallel.yev` already implements parallel stable
sort/argsort (closure batch 11); the check forces a small
threshold and verifies sorted output and argsort stability
on duplicate keys. `std/sort.yev` itself still does not own
a thread pool, and no counter moves.

DNS: no new code; GSS-API context remains token ferrying
only (no GSS stack exists) — named remainder, not closable
here. LSP: no new code; generic method parameters still do
not infer from the expected return type — named remainder.

## Stage 11 — Studio drag reparenting

The designer UI now reparents on drag: on pointer-up after
an actual move, the drop point is hit-tested against the
preview's absolute panel rects (deepest panel wins; the
dragged widget and its descendants are excluded, so a panel
can never be dropped into itself), dropping off every panel
unparents to the root, and coordinates are converted to the
new parent's frame before the `reparent` + `set` ops go to
the existing server decision layer (which still refuses
cycles and non-panel parents). Click/select and same-parent
moves keep the previous behaviour.

Verified: the served UI contains the drag-reparent logic;
`/api/designer` reparent into a panel, relative-coordinate
preview, cycle/non-panel refusal and unparent-to-root over
HTTP against the real Studio binary. Real window/device
proof stays last.

## Regression

- `cargo build --release` and `cargo build` clean;
  `cargo fmt --check` clean; `cargo test --release`
  **111 passed** (incl. the new formatter and package unit
  tests); Studio `cargo test --release` **17 passed**.
- `scripts/check_closure16_c.py` — **81/81**.
- `scripts/check_closure15_c.py` — **35/35**;
  `scripts/check_closure14_stage811.py` — **59/59**;
  `scripts/check_closure12_stage9.py` — **34/34**;
  `scripts/check_deepen11_regex.py` — passed (402 reference
  comparisons).
- `scripts/check_deepen8_debugger.py` stops at its known
  pre-existing failure (it asserts the old
  "not a mutable Int/Bool/String local" wording; Float was
  added to that message in closure batch 11) — unchanged
  from base, not introduced here. The checks before that
  assertion pass.
- `scripts/check_deepen9_fmt.py` — **356/357**; the one
  failure is `examples/closure12_stage4.yev`
  semantics-changed on the two threaded
  `MQTT BROKER READY` lines merging/reordering, which
  varies between runs of the unformatted original itself
  (verified) — threaded-print flake, not a formatter
  change.
- Std unit count verified 118 before commit; no new file
  under `std/`.
