# Closure batch 13 track D — stages 8–11 remainders

Base `484543d` (closure batch 12 merged), branch
`closure13-stage811`, worktree `~/workspace/yev-closure13-d`.
Additions only; local commit, no push. Blocked tracks
(yev.net runtime UTS #46/DNSSEC, yev.device/media) not
attempted. Phone/device proof last, as ordered.

Evidence: `scripts/check_closure13_stage811.py` — **55/55**
(formatter placement + idempotence + comment preservation +
run-the-output; SigV4 presign against an independent Python
reference; KEY/DH wire form against Python `struct`
packing; HyStart++ thresholds/scenarios from RFC 9406).
Example: `examples/closure13_stage811.yev` imports cloud,
dns_closure11 and quic_cc together and runs.

Counters unchanged: **5 libraries complete here, 29+
complete except deferred device proof, chapters 0/31 in the
documents' full sense, no stage 1–13 fully closed.** This
batch closes named remainders inside stages 8–11; it does
not close any stage. (Std unit count unchanged: additions
landed in existing units.)

## Stage 9 — formatter comment attachment

The three remainders named in `docs/closure12-stage9.md`
are closed:

- **Member-level trailing attachment is bounded by the
  next member** (struct/enum/class/trait/impl/actor,
  including `member_fn` methods): a same-line comment
  inside the next member no longer attaches to the previous
  one. `struct S { x: Int, y: /* why */ Int }` now keeps
  `/* why */` with `y` (it printed after `x` before).
  Struct members also claim leading comments before their
  line is built, so a special field's initializer cannot
  steal them.
- **A comment after the last sub-expression stays inside
  the brackets**: `compute(10, 20 /* sum */)`,
  `[1, 2 /* last */]`, `P { x: 1, y: 2 /* point */ }`,
  `xs[1 /* idx */]`, tuples, macro/generic/safe-nav calls
  and empty calls (`zero( /* none */)`). Line comments
  print there too, with the closing bracket on the next
  line. The parser now records the closing bracket as the
  end span of call/index/tuple/list/struct-literal/
  macro/generic/safe-nav expressions; synthetic
  expressions without an end span claim nothing.
- **A comment inside a type stays inside the type**:
  `List</* elem */ Int>`, `Result</* ok */ Int, String>`,
  `y: /* why */ Int` — every type position (fields,
  parameters, returns, let/const/alias, enum payloads,
  generic arguments, lambda types) renders through the
  comment-aware `ty_c`, sub-types claiming pending comments
  in source order like sub-expressions.

Remainders, honestly: a comment inside a pattern still
prints before the value/body that follows it (patterns
carry no spans); a comment after the last parameter
before `)` still relocates before the return type; long
expressions are still not wrapped except by the existing
bracket wrapping. Package remainders from batch 12
(renamed dependencies, `[target.*.dev-dependencies]`,
CLI `dep/feature` requests) were not attempted here.

## Stage 8 — cloud SigV4 presigned URLs

`cloud_sigv4_presigned_url` (full form: scheme, caller's
own query, payload hash or UNSIGNED-PAYLOAD, session
token, arbitrary signed headers with host required and
bound to the URL host) and
`cloud_sigv4_presigned_url_simple` (https, host-only).
Expiry is validated to the AWS 1..604800 s range; invalid
input returns `""`. `cloud_sigv4_presign_verify` is the
server side: credential scope, signed-header set, host
binding, expiry window against a caller epoch, and a
constant-time signature compare, each refusal named.
Verified byte-for-byte against an independent Python
SigV4 reference for both forms.

Remaining stage-8 gaps (unchanged from batch 12 except
presigned URLs): device sensors/display/input and phone
proof; cloud HTTP/2 in this client and mTLS client
certificates; debugger methods/generic/async wrapping,
multithreaded event stream, remote/device debugging, set
on match pattern bindings; LSP cross-file hierarchy and
pattern-binding hover types; Studio nested designer,
signing/build management, stop button; http TLS stays in
https.yev.

## Stages 10–11 — DNS KEY RR + DH key

The KEY RR codec named as the remainder in
`std/dns_closure11.yev`'s header now exists:
`dns11_key_rdata` / `dns11_key_parse_rdata`,
`dns11_key_build_message` / `dns11_key_parse_message`
(additional section only, class ANY, TTL 0, no
duplicates — the TKEY parser's placement rules), protocol
and algorithm registries (algorithm 2 = DH), and the
RFC 2539 DH public-key triple
(`dns11_dh_key_encode` / `dns11_dh_key_decode`:
length-prefixed prime/generator/public value, prime odd
and ≥ 3, generator and public value in [2, prime), exact
lengths). `dns11_tkey_dh_decide` pairs a TKEY
Diffie-Hellman request with its accompanying KEY RR:
owner must match the key name (BADNAME), algorithm must
be DH (BADALG), the triple must validate (BADKEY);
otherwise the new `DNS11_TKEY_ACT_DH_KEY_READY` action.
Deriving the shared secret (modular exponentiation over
the prime) and the GSS-API context remain the named
remainders — std exposes no bignum surface to do the
former honestly.

## Stages 10–11 — QUIC HyStart++

RFC 9406 delay-based slow-start exit in `std/quic_cc.yev`:
per-round minimum RTT over the first 8 samples, delay
threshold `clamp(last_min / 8, 4ms, 16ms)`, Conservative
Slow Start (growth ÷ 4) for up to 5 rounds, exit slow
start when the delay increase persists against the CSS
baseline or the CSS round cap is hit, resume normal slow
start when delay falls back. Rounds are delimited by
packet numbers the caller reports.
`quic13_cubic_on_ack_hystart` integrates it with the
CUBIC controller (CSS divides growth; exit pins
`ssthresh = cwnd`; past slow start it is exactly
`quic11_cubic_on_ack`). A real defect was found by the
check and fixed: zero-byte ACKs originally never fed
HyStart, so RTT samples on pure ACKs were lost.

Remaining QUIC gaps (unchanged): ECN marking in the
runtime socket surface, CUBIC/pacing/HyStart adoption as
the live connection loop's default (still NewReno),
0-RTT/v2 live proof. Regex remainders (mixed
byte/Unicode NFA, byte-mode captures in the dispatcher,
negated full-fold classes, POSIX tag DFA) and Android
hardware/IME/AAB/device proof were not attempted here.

## Regression

- `cargo test` 107/107 (includes the new formatter unit
  test `member_and_closing_comments_stay_in_place`).
- `scripts/check_closure13_stage811.py` 55/55.
- `scripts/check_closure12_stage9.py` and
  `scripts/check_deepen9_fmt.py`: one expectation each
  asserted the old relocation of a comment after the last
  argument/element to trailing position; both updated to
  the new in-place position (the batch-12 precedent), then
  re-run green — see the batch report for counts.
- Example `examples/closure13_stage811.yev` runs:
  presigned URL verifies, DH decision ready, HyStart
  enters CSS with divisor 4.
