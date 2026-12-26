# Closure stage 5 — HTTP/2, accessibility, self-host

Order (Ibrahim): stage by stage, accuracy first, phone
proof last, save locally, no push. Worktree branch
`closure5-stage5` from `d35cdf2`. Classification:
**(1)** complete here, **(2)** complete except device /
external proof, **(3)** remainders closable here, named.

Evidence: `scripts/check_closure_stage5.py` (independent
references: curl/nghttp2 prior-knowledge and Upgrade
peers, a raw-socket Python HTTP/2 peer with libnghttp2
HPACK decoding, the APCA-W3 formula recomputed in
Python, Python base64url, Stage 0 differential for the
self-host tools, byte-identical fixed point) plus the
outside-developer trial `examples/stage5_closure.yev`.

## Requirements enumerated from both documents

Main spec Draft 0.2: §18 engine rows (Network:
HTTP/WebSocket/TLS; Accessibility: screen readers,
focus, contrast, UI semantics), §20.16
(`accessibleLabel`, `announceForAccessibility`, RTL),
§24.3 (semantic descriptions, roles, focus properties,
screen reader, zoom, contrast, reduced motion,
automated accessibility tests), §31.8 Bootstrap /
Self-hosting (Stage 1 compiler in YEV, Stage 2 self
build with conformance tests and no semantic
differences, Stage 3 reproducible bootstrap, Stage 4
stable native toolchain; never declare fully
self-hosted before it rebuilds itself and passes
conformance). Mobile Extensions 0.1: §5.5 Accessibility
(every visible element carries name/role/value/state;
screen reader, voice control, switch control, text
scaling, contrast, focus order, custom labels,
announced error states; tests on the semantics tree,
not pixels), §8 network (HTTP/HTTPS, streaming,
cancellation). DEEPEN5_WAVE named the stage-5
remainders: HTTP/2 (no server push, no Upgrade,
priority without scheduling, no socket timeouts),
accessibility (no OS bridge, missing states, no APCA,
English-only descriptions, structural audit), self-host
(properties and other subset exclusions; later waves
closed properties/async/actors/imports/packages, and
closure-langtools2 named the new parity remainder).

## HTTP/2 (`std/http2.yev`) — (2)

Additions only; defaults preserve prior behaviour
(push off, no timeout).

| Remainder | Implementation | Evidence |
|---|---|---|
| Server push | Opt-in `config.enable_push` (client advertises `SETTINGS_ENABLE_PUSH=1`; default 0 as before). Server: `http2_conn_send_push_promise` (parent must be open/half-closed-remote, GET only, peer push + max-concurrent respected, CONTINUATION fragmentation), `http2_conn_push_resource`, `http2_serve_connection_with_pushes` (promises before the parent response completes; silently skipped when the client disabled push). Client: PUSH_PROMISE validated (fresh even id, open parent, request headers, max-concurrent → RST REFUSED), `HTTP2_EVENT_PUSH_PROMISE` with `parent_stream_id`, promised response/DATA flow through the normal event pump | YEV↔YEV push end-to-end; disabled-client skip; curl/nghttp2 prior-knowledge against the push server |
| HTTP/1.1 Upgrade to h2c | Client `http2_client_connect_upgrade` (HTTP2-Settings base64url of the exact first SETTINGS payload, 101 + `Upgrade: h2c` required, stream 1 is the upgraded GET, non-101 is an error, never a fallback). Server `http2_server_accept_upgrade` (validates Connection/Upgrade/HTTP2-Settings, refuses bodies, applies upgrade settings, replies 101, stream 1 HEADERS event, then preface + SETTINGS verified as usual) | YEV↔YEV upgrade; curl `--http2` upgrade peer |
| Socket timeouts | `config.timeout_ms` applied with `tcp_set_timeout` on connect/accept/upgrade (cleartext and TLS fd); a timed-out read fails the connection with a named `timed out waiting for peer` error (EAGAIN/ETIMEDOUT distinguished from EOF) instead of blocking forever | Silent-peer test bounded at ~0.4 s |
| Priority scheduling | RFC 9218 `priority` field parse/format (`u=0..7`, `i`, unknown parameters ignored), applied from request/response headers; `PRIORITY_UPDATE` frame (0x10) send/receive incl. idle streams (recorded, applied when the stream opens) with `HTTP2_EVENT_PRIORITY_UPDATE`; `http2_schedule_order` (urgency, then weight, then id); `http2_conn_send_data_prioritized` (lower urgency first, non-incremental in order, incremental interleaved in slices) | Raw Python peer reads the PRIORITY_UPDATE frame and decodes the priority header with libnghttp2; prioritised batch order observed on the wire by a YEV server |
| Alt-Svc / coalescing | `http2_parse_alt_svc` (first h2/h2c entry, quoted authority, `ma`, `persist`, port validation), `http2_san_matches` (exact + one-label wildcard), `http2_can_coalesce` (same-IP caller check + SAN validity + port/Alt-Svc rule) | Pure table vs Python base64url and hand-computed cases |
| Extended CONNECT | `http2_conn_open_extended_connect` (`:protocol` tunnel stream; DATA both ways at the connection layer) | Raw peer decodes `:protocol: websocket` with libnghttp2, tunnel DATA both ways |

Remainder (2): device proof last (on-phone network),
0-RTT (needs TLS session-ticket early data end-to-end;
not claimed), a background reader thread (the caller
still drives the event pump; timeouts bound each read),
the convenience server handler still assembles a whole
request before running, so extended CONNECT is a
connection-layer tunnel API, not a handler tunnel API.
Connection coalescing is the decision logic; opening
the coalesced connection is the caller's existing
connect call.

## Accessibility (`std/accessibility.yev`) — (2)

The engine was already (2) from closure-engines1
(semantics store 1, voice/switch, extended audit,
Arabic descriptions). Stage 5 closes the remaining
decision-layer gaps:

| Remainder | Implementation | Evidence |
|---|---|---|
| Missing ARIA roles | 34 more roles (complementary, document, feed, figure, log, marquee, math, note, scrollbar, term, timer, tooltip, application, blockquote, caption, code, deletion, emphasis, insertion, paragraph, strong, subscript, superscript, time, gridcell, menuitemcheckbox/radio, rowgroup, tablist, treegrid, generic, presentation, definition, directory), EN + AR names, interactive set updated | Role-name table check |
| APCA contrast | APCA-W3 0.1.9 Lc (signed, per-mille) with own ln/exp/pow, guidance thresholds by size/weight. Named as draft guidance, not a WCAG 2.x requirement | Matches the Python APCA-W3 recomputation to ±2 milli-Lc |
| Missing states | Semantics store 2 (additive; store 1 unchanged): `aria-current` (token-validated), readonly, modal, multiline, orientation, sort, value-text (scrubbed), keyshortcuts, roledescription, controls/owns/labelled-by/flow-to, aria-hidden, atomic, relevant mask, autocomplete, tabindex; accessible-name precedence (labelled-by → label → hint, scrubbed); combined description | Pure checks incl. Arabic labelled-by name |
| Keyboard patterns | APG decision layer `a11y_key_action` for tab/radio/toolbar, menu/listbox, tree, slider/spinbutton/scrollbar, combobox, dialog, grid, button/link/checkbox/switch, with RTL horizontal flip; roving tabindex for composites | Key-action table incl. RTL |
| Live regions | Queue policy: assertive preempts pending polite, consecutive dedupe, cap 20 dropping oldest polite, secrets scrubbed before storage | Pure check (secret not stored) |
| WCAG 2.2 audit | Generic link text (EN/AR), aria-hidden focusable, positive tabindex, 2.5.8 target size 24px, redundant alt text, empty heading, missing autocomplete for name/email/phone/address fields (EN/AR, via accessible name); text-spacing (1.4.12) and reflow (1.4.10) decisions | Audit-code table |

Remainder (2): the OS screen-reader / voice-control /
switch bridges and on-phone proof, last as ordered.
The audit remains structural: it cannot judge label
quality or reading-order semantics.

## Self-host (`selfhost/*.yev`) — (3), defects fixed

Real defects found by probing, fixed in all copies:

- `parser.yev` crashed (integer overflow, exit 101) on
  `9223372036854775808u64` literals and range patterns —
  the remainder named in deepen13-selfhost. Root causes:
  magnitude extraction `(value << 16) | limb` overflowed
  checked arithmetic, and `int_to_string(INT_MIN)`
  negated the minimum. Both fixed (wrapping extraction,
  INT_MIN special case) in parser/checker/compiler.
- `checker.yev`/`compiler.yev` crashed on a UInt64
  range pattern (`9223372036854775808u64..`):
  `parse_int_text` accumulated the signed slot text
  with checked arithmetic. Now wrapping.
- RAII destructors were silently miscompiled: the self
  compiler accepted `fn drop(self: &mut Self)` and
  never ran it (Stage 0 prints the destructor's output;
  the self-compiled program did not). Checker and
  compiler now reject inherent `fn drop` with a clear
  subset diagnostic — never silent. Implementing RAII
  in the self compiler remains open below.

Differential corpus in the check script: valid
programs (u64 range/max, INT_MIN printing,
closures+generics, `examples/inheritance.yev`)
byte-identical stdout/exit vs Stage 0 through the self
compiler and accepted by parser+checker; invalid
programs rejected by all three; langtools forms
(generic classes, `Array<T,N>`, `dyn Trait`, associated
types, companion objects, multiple bounds, RAII,
`Float16`) accepted by Stage 0 and rejected by
checker+compiler with a clear diagnostic, never a
crash (101) and never silent acceptance. The
byte-identical fixed point is re-proven with the
changed compiler source, and gen-2 compiles and runs
the u64 program.

Remainder (3), closable here, named honestly — full
parity with the langtools2 surface in
`selfhost/parser.yev` + `checker.yev` + `compiler.yev`:
generic classes and extending generics, `@derive` on
extended/generic classes, `super(...)` chains,
overloading, lazy/static fields, companion objects,
associated types, `Array<T,N>`, boxed `dyn Trait`,
`Int128`/`UInt128`/`Float16`, multiple bounds, rich
imports (alias/grouped/re-export/conditional), RAII
destructors, generic-method turbofish. Each is a
wave-sized slice across three large files; this batch
fixed the crashes and the silent miscompile and
asserts clear rejection for the rest rather than
half-implementing one form inaccurately. Also open:
checker gradual-typing gaps and imported-body
rechecking (deepen13), DNS-based registry host
resolution in the self tools, IPv6 registry
authorities. Externally blocked: AArch64 link/execute
proof (emission assembles with clang in other checks;
no qemu/device here), iOS/macOS, a public hosted
registry. Chapter count unchanged: **0 of 31** spec
chapters complete in the documents' full sense;
§31.8 Stage 2 self-build holds for the self compiler's
subset, not the full language, so YEV is not declared
fully self-hosted.

## Final verification

- `scripts/check_closure_stage5.py`: **48/48 checks
  passed**, including the byte-identical fixed point
  (**9,123,912 bytes** of assembly) and gen-2
  compiling/running the u64 program. (An earlier run
  under parallel-batch CPU contention timed the
  fixed-point compile out at 900 s and flaked the
  scheduler server; timeouts were raised and the full
  run then passed clean — no code change was needed.)
- Regressions: `scripts/check_http2.py` **125 checks,
  0 failures**; `scripts/check_engines5.py` **PASSED**
  (animation 88, accessibility 54, localization 91,
  all-std coexistence 99 modules);
  `scripts/check_closure_engines1.py` **PASSED**
  (137 REF verifications).
- No Rust code changed, so `cargo test` was not
  re-run for this batch.
- Classification summary: HTTP/2 **(2)**,
  accessibility **(2)**, self-host **(3)** with the
  parity remainders named above. Std units unchanged
  at 99; spec chapters 0 of 31 complete in full.
  Phone proof last, as ordered. No push.
