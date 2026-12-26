# Closure batch 15 track C — stages 8–11 remainders

Base `c79ff2a` (closure batch 14 merged), branch
`closure15-c`, worktree `~/workspace/yev-closure15-c`.
Additions only; local commit, no push. Blocked tracks
(yev.net runtime UTS #46/DNSSEC, yev.device/media) not
attempted. Phone/device proof last, as ordered.

Evidence: `scripts/check_closure15_c.py` — **35/35**
(multithreaded trace/debug sessions, remote DAP over a real
loopback TCP socket, Studio `/api/packages` over HTTP
against the real Studio binary, formatter preservation +
idempotence + run-the-output, regex binary properties
against the UCD 15.1 files, sort totalOrder against the
IEEE bit patterns). Example: `examples/closure15_c.yev`
imports regex, sort, math and collections together and
runs.

Counters unchanged: **114 std units, 5 libraries complete
here, 29+ complete except deferred device proof, chapters
0/31 in the documents' full sense, no stage 1–13 fully
closed.** This batch closes named remainders inside stages
8–11; it does not close any stage.

## Stage 8 — debugger multithreaded event stream / remote debugging decision

Before this batch, a program whose spawned threads called
wrapped functions corrupted the event stream: markers from
two threads interleaved on one line
(`@@YEVDBG@@ line main …@@YEVDBG@@ line work …`), both
threads raced reading the host command channel, and the
session hung. Now every marker emission — and, in debug
mode, the wait for the host's `go` — runs under a
token-channel lock spliced into the instrumented program
(a companion static `Channel<Int>` seeded with one token).
The lock is held only around the marker/wait pair, never
across user code, so nested events cannot deadlock. A
paused thread holds the lock, so other threads stop at
their next event: all-threads-stopped at event boundaries,
which is what DAP already reported. Trace/profile/coverage
markers are serialized the same way.

Decision, honestly: there is still no per-thread identity
in events (the language has no thread-id surface), so the
host stack is the serialized event order, not a per-thread
stack; a thread can still run non-instrumented code and
mutate shared state while another is paused, and program
`println` output can interleave with markers. Methods /
generic / async wrapping and set on match pattern bindings
remain named remainders.

Remote debugging: `yevc dap <file> --listen 127.0.0.1:<port>`
serves one DAP client over TCP. The bind is loopback-only
and a non-loopback address is refused by name before
building — a debug adapter can set variables and run the
program, so a routable bind would be a remote-code-execution
endpoint; another machine reaches it through an SSH tunnel,
the same posture as Studio. Device debugging stays with
the final phone stage. `--listen` on trace/debug/profile
is refused with a pointer to `dap`.

Verified: a 4-thread program (main + 3 spawns calling the
wrapped function) traces and debugs to completion with the
right result and no leaked/interleaved markers; a full DAP
session over a real socket (initialize, launch,
setBreakpoints, configurationDone, stopped, threads,
continue to terminated, program output, disconnect);
`0.0.0.0` refused.

## Stage 9 — formatter canonicalizations

The declared canonicalizations from `docs/deepen9-fmt.md`
(`if let`/`while let`/let-else/guard-let → `match`,
interpolation → concatenation, `interface` → `trait`,
postfix `async`, `defer expr;` → block) all print as
written since closure10/11; this batch locks the whole set
in one check (preserved, idempotent, formatted output runs
identically) and closes the last-parameter-comment
remainder named in `docs/closure14-stage811.md` for
untyped lambdas: `|x /* ex */| { … }` and
`|y /* why */| y + 2` now keep the comment inside the
pipes (a block body's span was the lambda's synthetic
opening `|`, and an expression body's code up to the body
was not recognized). A comment after the closing pipe is
still not claimed.

Remainders, honestly: a comment inside a pattern still
prints before the value/body that follows it (patterns
carry no spans); long expressions are still not wrapped
except by the existing bracket wrapping.

## Stage 9 — package Studio lockfile UI decision

The Studio package viewer only understood `[[package]]`
blocks — a format `yevc` never writes — so a real
`yev.lock` showed zero packages, and the UI only ever sent
manifest *or* lock text. Decision: the viewer parses the
real lockfile. `/api/packages` now reads `yev.lock` v2
(`dependency = "name version hash"` pins,
`dependency-sha256` / `dependency-signer` keyed by name or
`name@version`, workspace `member = "name version"` lines)
merged with manifest requirements
(`[dependencies]` / `[dev-dependencies]` /
`[target.*.dependencies]` kinds): one row per
name+version, so a multi-version graph stays visible with
each version's own checksum/signer; requirements the lock
does not cover stay visible marked `locked:false`;
unparseable lock text is a diagnostic instead of a silent
zero. `[[package]]` blocks are still accepted. The UI
detects a real lockfile (`lock-version` / `dependency =`)
and shows kind, short sha256, signed and unlocked markers.
Nothing is fetched or verified in the viewer; integrity
checking stays with `yevc build`/`doctor`. Renamed
dependencies and `[target.*.dev-dependencies]` resolution
in the package manager itself remain named remainders
(the viewer already labels target sections).

## Stages 10–11 — regex binary properties `\p`

Every binary property in UCD 15.1.0 `PropList.txt` and
`DerivedCoreProperties.txt` now resolves in `\p{...}` /
`\P{...}` (54 properties, 9,972 ranges, generated by
`scripts/gen_regex_props.py` into a marked section of
`std/regex.yev`): Uppercase, Lowercase, Cased,
Case_Ignorable, Math, Hex_Digit, ASCII_Hex_Digit,
ID_Start/Continue, XID_Start/Continue, Grapheme_Base /
Extend / Link, Dash, Hyphen, Quotation_Mark,
Terminal_Punctuation, Sentence_Terminal, Diacritic,
Extender, Ideographic, Unified_Ideograph, Radical,
Pattern_Syntax, Pattern_White_Space, Join_Control,
Bidi_Control, Deprecated, Variation_Selector,
Regional_Indicator, Noncharacter_Code_Point, the
Changes_When_* and Other_* families, and the rest.
Alphabetic/White_Space and the emoji properties were
already embedded; InCB is enumerated, not binary, and is
not claimed. Short aliases (Upper, Lower, Hex, AHex,
Join_C, CI, XIDS, XIDC, Gr_Base, …), `ASCII`, `Assigned`
(complement of Cn), and the `\p{Property=true/false}`
form (also t/f, yes/no, y/n) work inside and outside
character classes; unknown names and unknown truth values
are invalid patterns, never silently empty.

Verified against the UCD files themselves: a positive and
a negative sampled codepoint per property (126 cases in
the check probe) plus alias/truth-value/class cases.
Regex remainders unchanged: mixed byte/Unicode NFA,
byte-mode captures in the dispatcher, negated full-fold
classes, POSIX tag DFA, worst-case search shape.

## Stages 10–11 — sort NaN sign

The remainder was "NaN sign unobservable without a float
bitcast". The language now has the bitcast:
`float_bits(Float) -> Int` and `float_from_bits(Int) ->
Float` builtins (checker, YIR identity lowering — a Float
temp already holds its IEEE 754 pattern — LSP, and the
self-host checker/compiler/parser, so self-host parity is
kept). `sort_float_total_compare` and collections'
`compare_floats_total` are now the full IEEE 754
totalOrder including NaN sign and payload:
`-NaN < -inf < negative finite < -0.0 < +0.0 < positive
finite < +inf < +NaN`, NaNs of one sign ordered by payload
(reversed for negative NaNs). `copysign_float` sees the
NaN sign (`copysign(1, -NaN) == -1`, like Python). The
declared NaN-last policy of `sort_floats` /
`sort_cmp_floats_asc` is unchanged. Note `0.0 / 0.0` is a
negative NaN on x86 (the indefinite QNaN), so it now sorts
below `-inf` in totalOrder — the same result Rust's
`f64::total_cmp` gives for that value; two regression
expectations that assumed every NaN was `+NaN` were updated
(`check_closure_collections`, `check_deepen10_std`). No `Hashable for
Float`: `-0.0 == +0.0` with different patterns would break
the equal-values-hash-equally contract, now stated that
way instead of as a missing bitcast.

Verified against the exact bit patterns (positive/negative
NaN, payload extremes, signed zero, round-trip of 1.0)
and a mixed `sort_floats_total` ordering. Parallel sort
remains a named remainder (no thread-pool surface in the
unit).

## Regression

- `cargo test --release` 109/109; `cargo fmt --check`
  clean (studio: only pre-existing `designer.rs` diffs,
  untouched).
- `scripts/check_closure15_c.py` 35/35.
- `scripts/check_closure14_stage811.py` 59/59;
  `check_deepen11_regex` PASSED (402 REF);
  `check_closure_collections` PASS (259 REF);
  `check_closure_math` PASSED (901 REF);
  `check_deepen10_std` PASSED (328 REF);
  `check_deepen9_fmt` 348/349 (the one failure is
  `examples/closure12_stage4.yev` MQTT timing output
  differing between runs, not formatting).
- Studio unit test `packages_parse_real_lockfile_v2`
  passes (`cargo test --release --lib` 9/9).
- Example `examples/closure15_c.yev` runs: Uppercase/Math/
  Hex_Digit hits, `-NaN` below `-inf` in both totalOrder
  implementations, copysign NaN sign, total sort.
- Pre-existing, not from this batch:
  `scripts/check_deepen8_debugger.py` asserts the old
  "not a mutable Int/Bool/String local" wording (Float was
  added to that message in closure11); it fails at that
  assertion on the base too.
