# Closure batch 14 track — stages 8–11 remainders

Base `bce66c0` (closure batch 13 merged), branch
`closure14-stage811`, worktree
`~/workspace/yev-closure14-stage811`. Additions only;
local commit, no push. Blocked tracks (yev.net runtime
UTS #46/DNSSEC, yev.device/media) not attempted.
Phone/device proof last, as ordered.

Evidence: `scripts/check_closure14_stage811.py` —
**59/59** (live mTLS against a Python `ssl` server
requiring a client certificate, openssl-generated
CA/server/client; formatter placement + idempotence +
comment preservation + run-the-output; DH derivation
against Python's built-in `pow`; kv CAS against a model
plus a flock-contended store). Example:
`examples/closure14_stage811.yev` imports cloud,
dns_closure11 and kv together and runs.

Counters unchanged: **112 std units, 5 libraries
complete here, 29+ complete except deferred device
proof, chapters 0/31 in the documents' full sense, no
stage 1–13 fully closed.** This batch closes named
remainders inside stages 8–11; it does not close any
stage. (Additions landed in existing units.)

## Stage 8 — cloud mTLS client certificates

The mTLS remainder from `docs/closure12-stage8.md` /
`docs/closure13-stage811.md` is closed. `CloudClient`
gains `client_cert_pem` / `client_key_pem`;
`cloud_set_client_cert`, `cloud_clear_client_cert`,
`cloud_set_mtls` (CA + identity in one step) and
`cloud_client_from_url_mtls` configure them. Both
connect paths (one-shot `cloud_attempt_ex` and pooled
`cloud_pool_connect`) build their TLS config through
one `cloud_tls_config` helper, so the identity is
presented on either; changing identity drops any pooled
connection, so a pooled session never carries the old
identity. An incomplete cert/key pair is refused by
name at configuration time, and again at connect time
if the fields were set directly. Verification stays
mandatory against the caller-supplied CA; there is no
skip-verify and no silent downgrade to anonymous.

Verified live: pooled (2 requests, 1 connection,
`pool_reused=1`) and one-shot requests against a server
with `CERT_REQUIRED`; the server saw CN `yev-client` on
both connections; a client with no certificate fails
the handshake; half pairs are refused at set, URL and
connect time.

Remaining stage-8 gaps: device sensors/display/input
and phone proof; cloud HTTP/2 in this client (https.yev
owns h2); debugger methods/generic/async wrapping,
multithreaded event stream, remote/device debugging,
set on match pattern bindings; LSP cross-file hierarchy
and pattern-binding hover types; Studio nested
designer, signing/build management, stop button; http
TLS stays in https.yev.

## Stage 9 — formatter last-parameter comment

The remainder named in `docs/closure13-stage811.md` —
a comment after the last parameter before `)` relocated
before the return type — is closed:
`fn add(a: Int, b: Int /* last */) -> Int` now keeps
`/* last */` inside the parameter list. The AST records
no closing-paren span, so the formatter keeps the source
lines and tells the two positions apart by the code
between the comment and the return type (`)->` inside,
`->` after the paren): a comment after `)` still prints
before the return type, as before. Covered: plain and
async-postfix functions, empty parameter lists
(`fn zero( /* none */)`), line comments (closing paren
on the next line), trait methods, typed lambdas
(`|x: Int /* ex */|`) and fn types
(`fn(Int /* arg */) -> Int`).

Remainders, honestly: a comment inside a pattern still
prints before the value/body that follows it (patterns
carry no spans); a comment before a parameter-list comma
still relocates before the return type; an untyped
lambda's last-parameter comment still relocates before
the body (its body span is synthetic); long expressions
are still not wrapped except by the existing bracket
wrapping. Package remainders from batch 12 (renamed
dependencies, `[target.*.dev-dependencies]`, CLI
`dep/feature` requests) were not attempted here.

## Stages 10–11 — DNS DH shared-secret derivation

The remainder named in `std/dns_closure11.yev` —
deriving the TKEY DH shared secret — is closed:
`dns11_dh_public_value` (generator^private mod prime),
`dns11_dh_shared_secret` (peer^private mod prime) and
`dns11_dh_shared_from_key` (from a decoded RFC 2539
KEY triple). Montgomery multiplication (CIOS) over
15-bit limbs, square-and-multiply over the exponent
bits. Prime and exponent are capped at 256 bytes
(2048 bits) and refused by name beyond that; the prime
must be odd and ≥ 3, the base (generator or peer public
value) must lie in [2, prime − 2] — prime − 1 has
order 2 and is refused — and the private exponent must
be ≥ 2. Results are padded to the prime's byte length,
leading zeros kept, as DH secrets are fixed-width.
Honest limits: not constant-time (exponent bits
branch), so not for use where a timing side channel on
the private exponent matters; choosing a strong group
remains the caller's duty. The GSS-API context remains
the named remainder.

Verified against Python's built-in `pow`: a generated
1024-bit prime with 512-bit exponents (shared secret
and own public value byte-for-byte), a two-byte prime
whose secret needs a leading zero byte, and the named
refusals (peer 1, peer prime − 1, even prime, exponent
1, oversize prime). The check caught a real defect
before delivery: limb-to-bytes conversion emitted the
secret byte-reversed for multi-byte primes.

## Stages 10–11 — kv atomic compare-and-swap

Competitor parity (Redis WATCH/MULTI, bbolt update
transactions): `kv_compare_and_swap(path, key,
expected, new_value)` with `Option` expected/new
(`None` expected = absent, `None` new = delete) and
`kv_get_or_put` (atomic setdefault returning the stored
value). Read, comparison and write happen under the
existing store lock, so no other process can
interleave; a contended lock fails fast, as with the
other mutators. A successful put clears any persistent
TTL (kv_put semantics); a successful delete removes the
TTL record too; TTL-reserved keys are refused.

Verified against a Python model (create, stale-create,
stale-update, update, delete, delete-absent, empty
value) and with the store lock held by the check
process via flock: CAS fails fast and leaves the value
untouched, then succeeds after release.

Regex remainders (mixed byte/Unicode NFA, byte-mode
captures in the dispatcher, negated full-fold classes,
POSIX tag DFA), QUIC remainders (ECN runtime surface,
CUBIC/pacing/HyStart as the live default, 0-RTT/v2 live
proof) and Android hardware/IME/AAB/device proof were
not attempted here.

## Regression

- `cargo test` 109/109 (includes the new formatter unit
  test `last_parameter_comments_stay_inside_parens`).
- `scripts/check_closure14_stage811.py` 59/59.
- `scripts/check_closure13_stage811.py` 55/55.
- `scripts/check_deepen9_fmt.py` 342 checks, 0 failures.
- Example `examples/closure14_stage811.yev` runs: half
  pair refused, mTLS configured, DH sides agree on the
  secret, CAS create/stale/update sequence.
