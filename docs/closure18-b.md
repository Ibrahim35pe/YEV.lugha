# Closure batch 18 track B — stages 1–3 remainders

Worktree `yev-wt18b`, branch `closure18-b`, from
`00f1775`. Additions only, **no new std units** (118 as
before), nothing pushed, phone/device proof stays last.
Blocked tracks were not attempted: `yev.net` runtime
UTS #46 / DNSSEC in the resolver, and `yev.device` /
`yev.media`.

Evidence: `scripts/check_closure18_stage123.py`
(**74/74**; CommonMark reference for 44 emphasis cases,
Jinja2 for case filters across scripts, YAML explicit-key
round-trips, NumPy references for ONNX external data and
sequence ops from hand-encoded protobuf) plus the
outside-developer example
`examples/closure18_stage123.yev`. Regressions run
sequentially with `TMPDIR` under `target/`:
`check_closure_formats` 158/158 (its two complex-key
assertions updated to the new explicit dump form),
`check_closure16_a` 34/34, `check_closure14_stage123`
53/53. No Rust changed, so no cargo run this track; the
`yevc` binary used was the merged tree's release build.

## Stage 1 — audit, no code change

As in batches 13–16: stage-1 closable items were closed
by batches 9–10; what remains named is blocked
(`yev.net`, `yev.device/media`) or the self-host parity
tail — compiler-core work with fixed-point consequences,
owned by the self-host track. No stage-1 claim is made.

## Stage 2 — Markdown delimiter-stack emphasis

The named remainder from `docs/closure16-a.md`
("emphasis is still a simplified delimiter search, not
the full CommonMark delimiter-stack algorithm") is
closed in `std/markdown.yev`: `md_inline` now emits
delimiter-run nodes for `*`/`_` and
`md_process_emphasis` runs the spec algorithm — left/
right flanking, the `_` intraword rules, nearest-opener
matching with the rule of 3, `<em>`/`<strong>` wrapping,
and delimiter runs between a matched pair leaving the
stack as literal text. Pathological cases now match the
reference exactly (`*a **b* c**`, `**a *b** c*`,
`foo ______bar______ baz`, `****foo****`, …; 44/44
against commonmark.py). Other inline constructs (code
spans, links, images, raw HTML, entities) are opaque
nodes, so emphasis spanning a link works and emphasis
inside link text still resolves in its own pass.

Named remainders: flanking classification is byte-based
(ASCII whitespace/punctuation exact; a multibyte
character counts as a letter, so Unicode punctuation
adjacent to a delimiter is the residual), emoji
shortcodes still cover a common subset (no gemoji table
in this environment), strikethrough/highlight/sub/
superscript keep the simpler search, and full official
CommonMark spec-suite compliance is unproven. LSP
(on-type formatting and code lens already present),
Studio (undo/redo, drag reparenting, stop button,
build-plan already present), TLS constant-time audit,
0-RTT (never sent by design) and the actor limits
(`brutal_kill`, panic ends the process) are unchanged.

## Stage 3 — Template/YAML formats; ML ONNX tail

### Template (`std/template.yev`)

The named remainder ("full Unicode case mapping beyond
the simple ranges; ß → SS stays ß") is closed: case
filters now use full Unicode 15.0 mapping, the same data
Jinja2/Python use — simple 1:1 mappings for every script
as generated range tables (Armenian, Georgian incl.
Mtavruli, Cherokee, Deseret, Osage, Greek Extended,
Cyrillic Extended, fullwidth, circled, …), the full
mappings that expand (ß → SS, ﬀ–ﬆ ligatures, ŉ → ʼN,
ǰ → J + combining caron, ΐ/ΰ, և → ԵՒ, İ → i + combining
dot), final-sigma context in lower/capitalize, digraph
and Georgian titlecase in capitalize, and Jinja2's exact
title semantics (first character of each
`[-\s({[<]+`-separated segment uppercased, rest
lowercased). Verified byte-identical to Jinja2 on the
check strings (upper/lower/title/capitalize).

Remainders: the method set is still a fixed subset (no
arbitrary attribute calls, by design) and the documented
differences (booleans `true/false`, `none` empty,
printing a list/mapping is an error).

### YAML (`std/yaml.yev`)

Collection mapping keys (and keys over the 1024-char
implicit-key limit) now dump in the explicit form
`? [a, b]` / `: value`, as PyYAML dumps them, instead of
the non-portable implicit `[a, b]: v`; block values under
an explicit key dump as a block under `:`. Round-trip
(parse → dump → parse, `yaml_equals`) verified for
top-level, nested-in-sequence and long keys.

Remainder: full official YAML test-suite compliance is
still unproven (verification is against PyYAML on the
enumerated surface). Intentional core-schema differences
stay.

### ml (`std/ml.yev`)

Two named ONNX remainders closed additively:

- **External data.** `ml_onnx_parse_with_external(data,
  names, contents)` resolves external-data tensors
  (initializers and `Constant` attribute tensors) from
  file bytes the caller supplies, matched by the
  `location` name or its basename, honouring `offset`
  and `length`. The library fetches nothing from disk;
  `ml_onnx_parse` and a missing/wrong location fail
  closed with error 3, as before.
- **Sequence tensors.** `SequenceEmpty`,
  `SequenceConstruct`, `SequenceInsert` (optional
  position, negative counts from the end),
  `SequenceAt`, `SequenceLength`, `SequenceErase`,
  `SplitToSequence` (split sizes input or unit pieces,
  `axis`, `keepdims`) and `ConcatFromSequence` (`axis`,
  and `new_axis` stacking) run over a sequence store
  beside the tensor store. Out-of-range positions are
  error 4, missing sequences/tensors error 2, unknown
  ops still fail closed (code 3).

Remainders: GPU, higher derivatives, full ONNX
(control-flow subgraphs, string tensors, training info),
phone proof last. Vision and audio/FLAC remainders are
unchanged (camera/playback device sessions last; MP3/AAC
PCM decoding is still a decision layer, not claimed).
Registry remainders are external/operator items (hosted
instance, mail delivery, independent witness, OAuth/
trusted publishing, advisory sync), unchanged.

## Counters

Unchanged, honestly: **5** libraries complete in full
here, **30** complete except deferred device proof,
chapters **0/31** complete in the documents' full
sense, **118** std units (no new unit), and no stage
1–13 fully closed. No component is reclassified this
batch: Markdown/YAML/Template remain (3) with the
smaller named remainders above (official-suite proof
still outstanding), and ml remains (3) with control-flow
subgraphs and string tensors named.
