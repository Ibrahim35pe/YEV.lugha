# YEV closure batch 23 track E — stage 9 format-unit tails + audit (2026-12-26, local only)

Base `6084a04` (closure batch 22 merged), branch
`closure23-e`, worktree `~/workspace/yev-wt23e`.
Scope: the url / ini / random / encoding remainders named
in `docs/closure22-d.md`, plus the stage-9 recount in
`docs/closure23-stage9-audit.md` and its re-audit of the
Studio / test / device-decision surfaces. Additions only —
appended or parity surfaces in the existing std units, no
new units (118), blocked tracks untouched, nothing pushed.
Two behaviour changes are the point of the track and are
named as such below (IPv6 canonicalisation in the WHATWG
parser, old INI options parity); everything else keeps its
exact previous behaviour.

`docs/closure23-stage9-audit.md` is the exact recount
before batch 23, reconciling the closure22 a–e remainder
lists against the before-batch-22 audit: **38 remaining
items — 33 closable here (23 true remainders + 10
[declared] by-design limits) and 5 device/external/hosted
(D1–D5)**. The re-audit found one closable tail
closure22-e had not named — the Studio lock viewer does
not parse the `build-dependency` / `optional-dependency`
pin lines batch 22-b added in parallel (audit S1, not
closed here; it is another track's surface) — and no
further closable tail in the test tooling or the
biometric / photo / media_session decision units. This
track closes **6 of the 23 true remainders** (audit U9,
U10, U12, U13, U14, U15), leaving stage 9 at 32 items
after this track alone. Counters unchanged: **118 std
units, 5 libraries complete in full here, 30 complete
except deferred device proof, chapters 0/31 in the
documents' full sense, no stage 1–13 fully closed.**

Evidence: `scripts/check_closure23_e.py` — **498/498**
against independent oracles (Node's WHATWG `URL` for a
103-case resolve table and an 18-case IPv6 parse table,
re-verified live when Node is present; Python
`configparser`, including asserting its bare-continuation
crash; Python `base64` b85/a85 and `quopri`). Outside
trial: `examples/closure23_e.yev`. Regressions, sequential:
`scripts/check_closure22_d.py` passes **265/265** with its
one superseded assertion updated (it asserted a
continuation after a bare INI key is refused; this batch
models it — the committed script is unchanged and fails
exactly that one check); `scripts/check_closure21_c.py`
**145/145**; `scripts/check_closure_stage9.py` fails at
the same pre-existing registry dev-dependency lookup
closure22-d recorded, unrelated to these units.
`cargo test --release` **137 passed**, `cargo fmt --check`
clean, clippy 6 warnings, all pre-existing (no Rust
changes in this track).

## What was closed here

- **url — IPv6 canonical compression.**
  `url_whatwg_ipv6_canonical` serialises an IPv6 host the
  WHATWG way: lowercase hex, no leading zeros, the longest
  run of two or more zero groups (first on a tie)
  compressed to `::`, an IPv4 tail as two hex groups
  (`[::ffff:192.0.2.1]` → `[::ffff:c000:201]`).
  `url_whatwg_parse` now stores hosts in that form (file
  and authority forms alike) instead of as written; a zone
  id (`[fe80::1%25eth0]`) is refused, as WHATWG refuses
  it — the RFC 3986 `url_parse` still accepts it. A
  backslash in a special-scheme query now stays literal
  instead of becoming a slash.
- **url — base-URL WHATWG resolution.**
  `url_whatwg_resolve(base, ref)` /
  `url_whatwg_resolve_string` are the browser's
  `new URL(ref, base)`: absolute, scheme-relative
  (`//host/path`, backslash spellings for special
  schemes), absolute-path, relative-path with dot-segment
  removal, query-only, fragment-only and empty references;
  same-special-scheme references (`http:g` against an
  `http:` base resolves in the base directory, against an
  `https:` base it is a fresh authority); file drive
  letters (`c|/x`, `/c|/x`); credentials inherited for
  path/query/fragment references and reset by an
  authority reference; and the opaque-path rule (a
  `data:`/`mailto:` base accepts only a fragment or an
  absolute reference). None is the browser's throw,
  including for a base that does not parse.
- **ini — continuation after a bare key, modelled.**
  configparser crashes on `[s]\nbare\n    cont` (its value
  list is `None`); `ini_parse_with_options_full` now
  models it as the empty value list: the continuation
  lines become the value, blank lines before the first
  one become leading empty lines, comments do not break
  it, and the entry stops being a no-value entry, so the
  writer emits it as a valued key. A bare key with no
  continuation is unchanged.
- **ini — old options surfaces at parity.**
  `ini_parse_with_options` now parses exactly like the
  full form (continuation lines, modelled bare
  continuation) and returns its `Ini`; a bare key is still
  stored as an empty value there, since a plain `Ini`
  cannot record the distinction.
  `ini_parse_with_options_doc` /
  `ini_format_with_options_doc` give the old family the
  document forms, so bare keys round-trip bare under the
  old names too. `ini_format_with_options` on a plain
  `Ini` is unchanged.
- **random — original shuffle rollback-safe.**
  `rng_secure_shuffle_ints` snapshots the list before the
  first swap and restores it if the OS source fails
  mid-shuffle, so on `false` the list is exactly as it
  was; draws and swaps on the success path are unchanged,
  and the documented discard-on-false contract is gone.
  `rng_secure_shuffle_strings` is the strings form of the
  original shuffle with the same guarantee (previously
  only the atomic strings form existed). The atomic
  pre-draw forms are unchanged. The failure path still
  cannot be forced here without an OS that refuses
  getrandom; the snapshot/restore structure is what
  guarantees the untouched list, and on-phone behaviour
  belongs to the final phone stage.
- **encoding — streaming base85/ascii85/quoted-printable.**
  `ENCODING_STREAM_BASE85` / `ENCODING_STREAM_ASCII85` /
  `ENCODING_STREAM_QUOTED_PRINTABLE` join the existing
  `EncodingEncoder` / `EncodingDecoder` state machines:
  arbitrary chunk boundaries, only complete 4-byte /
  5-char groups emitted per update, the partial tail
  (2–4 chars, never 1) at finish, ascii85 `z` zero groups
  valid only at a group boundary, overflow groups
  refused, `=` an alphabet character rather than padding.
  Quoted-printable keeps the output column plus one held
  space/tab on encode (literal unless a newline or the
  end of the stream follows, soft wraps exactly as the
  one-shot form) and a held partial escape on decode
  (`=XX`, `=\n`, `=\r\n` split across chunks; a dangling
  or bad escape kills the stream). Concatenated chunked
  output equals the one-shot encoding, and chunked
  decoding of the Python-oracle text returns the payload.

## Classification per unit

- **(1) complete here**: url, ini, random, encoding —
  every remainder named in closure22-d for these units is
  closed. This does not close stage 9 as a whole, and
  spec chapters remain 0/31 in the documents' full sense.
- **(2) complete except device proof**: none in this
  track (the shuffle rollback's on-phone behaviour is
  part of the final phone stage, as before).
- **(3) remainders closable here, named**: none for these
  four units from the closure22-d list. The stage-9
  remainders that stand are the other groups in
  `docs/closure23-stage9-audit.md` (formatter, packages,
  plain imports, decimal/toml/xml/hash tails, and the
  Studio build/optional pin visibility S1), plus D1–D5
  device/external/hosted.
