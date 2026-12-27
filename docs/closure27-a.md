# Closure batch 27-a — Stage 2 remainders

Stage 2 closable-here remainders from
`docs/closure26-audit.md`: **5 before, 1 after** this
batch. No new std units; blocked tracks (`yev.net`
UTS #46/DNSSEC, `yev.device`/`yev.media`, Stage 1
self-host content) untouched; device/phone proof last.

Check: `python3 scripts/check_closure27_a.py`
Example: `yevc run examples/closure27_a.yev`

## Closed

### Actor panic ends the process → recovered

A panic (or recoverable runtime failure such as division
by zero) inside an actor handler no longer exits the
process. The runtime gained *recover controls*
(`runtime/yev_rt.s`, `runtime/yev_rt_syscall.s`,
`runtime/yev_rt_aarch64.s`): a setjmp/longjmp-style armed
return point per actor/supervised child, with the panic
message recorded (truncated to 127 bytes). The actor loop
recovers, closes the mailbox, closes the in-flight ask
reply and every queued ask reply (askers wake and panic
naming the stopped actor, the existing ask semantics),
drops queued tells, and `join` yields the state as the
handler left it — partially mutated, not a snapshot.
`handle.failure_message()` returns the panic message,
`"brutal_kill"`, or `""` while alive/after a graceful
stop.

Supervision rides the same mechanism: a panicking child
reports `ChildExit::Failed("panic: <message>")` and
restarts under the usual rules; a GenActor handler panic
is a crash (`Failed`), so under supervision it restarts
with fresh state and the mailbox survives.

Limits, named: `exit()` is still process-wide; a panic in
a plain spawned thread that is not an actor/supervised
child still ends the process; OOM and sanitizer failures
stay fatal (heap/process state cannot be trusted);
destructors/defers in abandoned frames do not run, and a
Mutex held by the dying handler is not released.

### Actor `brutal_kill`

`handle.brutal_kill() -> Bool` and
`child_spec_brutal_kill(id, start, restart)` (Erlang
`shutdown = brutal_kill`). Termination is preemptive at
safepoints — loop iterations, function entries, an
interrupted `sleep_ms`, and an idle mailbox wait (via
mailbox close) — never inside runtime critical sections.
SIGUSR1 is reserved by the runtime as the wake signal,
analogous to SIGUSR2 for GC. A handler blocked in a
channel send/recv, a socket/file syscall, or foreign code
is killed when that call returns and the next safepoint
runs; this avoids stranding channel ticket queues. The
supervisor waits at most 5000 ms for a brutal-killed
child's exit before counting it timed out. State after a
kill is whatever the handler had mutated, and the
abandoned-frame caveats above apply.

### Markdown emoji shortcode subset → full table

`std/markdown.yev` now carries a generated packed table
of **4362 shortcodes**: every Unicode 15.1
fully-qualified and component emoji (3782) under its
snake_case Unicode name (`:grinning_face:`,
`:waving_hand_medium_skin_tone:`, `:flag_united_states:`,
`:keycap_hash:`), plus a curated GitHub-style alias layer
(`:+1:`, `:tada:`, `:white_check_mark:`, country-code
flags and `:flag-us:` forms, …) that preserves every
alias and glyph of the previous hand-written subset
exactly. `scripts/gen_markdown_emoji.py` regenerates the
table from Unicode `emoji-test.txt` and asserts every
alias glyph is a real RGI emoji. Lookup is binary search
over packed name/glyph strings; no new std unit.

Tails: GitHub custom image emoji (`:shipit:` and the
like) have no Unicode glyph and stay literal, as do
unknown names; emoji newer than Unicode 15.1 are absent
until the generator is re-run against newer Unicode data;
GitHub aliases beyond the curated layer are not claimed.

### TLS AES S-box / GHASH constant-time at source level

Already implemented for Stage 6 in closure batch 26-a
(branchless GF(2^8) inversion S-box/inverse S-box,
mask-selected `crypto_gf_xtime`/`crypto_gf_mul`, GHASH
with fixed 128×16 mask-selected accumulation/reduction,
no secret-indexed table lookup in encryption, decryption,
or key expansion). This batch re-verifies it for Stage 2:
the check script source-audits that no secret path indexes
`sbox[...]`/`inv_sbox[...]` by state/temp, proves all
256 S-box bytes round-trip through the inverse, and runs
the FIPS 197 AES vector and the SP 800-38D GCM test
case 2 vector. Remaining branches are on public values
(key length/rounds, word position, AAD/ciphertext
lengths). Codegen/hardware constant-time (what the
compiler and CPU do with the branchless source) remains
out of scope, as declared in closure26-a.

## Remaining tail (1)

### Official CommonMark suite proof

The official CommonMark `spec.txt`/`spec.json` is not in
this repo and no local copy exists in the environment, so
the full 652-example official-file run could not be
executed here and is **not claimed**. What this batch
does prove: an embedded corpus of 347 CommonMark 0.31
spec examples across every section, 344 of which pass
exactly; the 3 named differences are list-looseness
propagation into a nested list (`* foo / * bar / baz`)
and full-reference link precedence in
`[foo][bar][baz]`. Genuine bugs the corpus exposed were
fixed in this batch (quote escaping, paragraph
continuation indentation, blockquote blank-line/lazy
rules, HTML block type 6/7 starts, inline tag validation,
comment/CDATA/PI inline, multiline link reference
definitions, reference labels after whitespace, nested
links, href percent-encoding and entity decoding, more
named entities, numeric-entity clamping, code-span line
folding, list sibling indentation and looseness). The
corpus covers (thematic breaks, ATX/setext
headings, indented/fenced code, HTML blocks, link
reference definitions, paragraphs, blockquotes, lists,
backslash escapes, entities, code spans, emphasis,
links, reference links, images, autolinks, raw HTML,
hard/soft breaks) runs through `md_to_html` in the check
script, with YEV's heading `id="..."` attributes
normalized away. The same script parses and runs the
full official suite when it is supplied:

```
COMMONMARK_SPEC=/path/to/spec.txt python3 scripts/check_closure27_a.py
```

Cases where a documented YEV extension intentionally
differs from CommonMark are excluded from the embedded
corpus and will show as differences in a full official
run: GFM bare autolinks, tables, strikethrough, task
lists, emoji shortcodes, math/highlight/sub/superscript,
heading ids/attributes, footnotes, definition lists,
GitHub alerts, and tab expansion to 4-column stops up
front (including inside code blocks). The simplified
emphasis delimiter search (not the full delimiter-stack
algorithm) and uncollected link reference definitions
inside list items also remain documented differences in
`docs/std/markdown.md`.

This is the one Stage 2 closable-here remainder left:
supplying the official suite file closes the proof; any
genuine (non-extension) failures it exposes are fixable
here.

## Other named tails

- Self-host parity: the new actor handle methods
  (`brutal_kill`, `failure_message`) and the supervision
  recover builtins are Stage 0 surface; self-host content
  was not touched (blocked track), so compiling these
  programs with the self-host tools is a Stage 5 tail.
  Existing actor programs are unaffected.
- AArch64 recover controls are implemented in
  `runtime/yev_rt_aarch64.s` but only assemble-verified
  where the existing checks allow; on-device proof is
  last, per the standing order.
- The declared Stage 2 item `0-RTT` is unchanged.
