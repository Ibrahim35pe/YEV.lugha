# Closure batch 20 track A — stages 1–3 remainders

Worktree `yev-wt20a`, branch `closure20-a`, from
`c18a24f`. Additions only, **no new std units** (118 as
before), nothing pushed, phone/device proof stays last.
Blocked tracks were not attempted: `yev.net` runtime
UTS #46 / DNSSEC in the resolver, and `yev.device` /
`yev.media`.

Evidence: `scripts/check_closure20_a.py` (**36/36**;
exact HTML for 16 delimiter-stack cases, hand-encoded
ONNX protobuf against hand/NumPy-style references for
sparse tensors, attribute lists, external data in
subgraphs, training_info and Constant `value_*`) plus
the outside-developer example `examples/closure20_a.yev`
(sparse-initializer model prints `1 7 3 4`).
Regressions run sequentially with `TMPDIR` under
`target/`: `check_closure19_a` 64/64,
`check_closure18_stage123` 74/74,
`check_closure_formats` 158/158, `check_closure16_a`
34/34, and `examples/std/{markdown,ml}.yev` build and
run. No Rust changed; `cargo test --release` 125/125,
`cargo fmt --check` clean, clippy 8 pre-existing
warnings (same count as batch 19).

## Stage 1 — audit, no code change

As in batches 13–19: stage-1 closable items were closed
by batches 9–10; what remains named is blocked
(`yev.net`, `yev.device/media`) or the self-host parity
tail — compiler-core work with fixed-point consequences,
owned by the self-host track. No stage-1 claim is made.

## Stage 2 — Markdown delimiter stack completed

The named remainder from `docs/closure19-a.md`
("strikethrough/highlight/sub/superscript keep the
simpler search") is closed in `std/markdown.yev`:
`~~`, `==`, `~` and `^` now resolve in the **same
delimiter stack** as emphasis. Flanking (Unicode, batch
19) decides can-open/can-close, a closer matches the
nearest preceding opener of the same character **and
run length** (`~` subscript never pairs with `~~`
strikethrough), delimiters between a matched pair stay
literal, and over-long runs (`~~~`, `===`, `^^`, a lone
`=`) are literal text. Crossing spans therefore nest by
stack order instead of producing crossed tags:
`*a ~~b* c~~` → `<em>a ~~b</em> c~~`, and nesting works
both ways (`~~a ~~b~~ c~~`, `~~a *b* c~~`,
`*a ~~b~~ c*`). Code spans and backslash escapes are
unaffected, as before.

Named remainders: emoji shortcodes still cover a common
subset (no gemoji table in this environment) and full
official CommonMark spec-suite compliance is unproven.
LSP, Studio, TLS constant-time audit, 0-RTT (never sent
by design) and the actor limits (`brutal_kill`, panic
ends the process) are unchanged.

## Stage 3 — ML ONNX sparse / attribute lists / external-in-subgraph / training_info

The named ONNX remainders from `docs/closure19-a.md`
("training info, tensor-list attributes, sparse
tensors", "external data inside subgraphs fails
closed") are closed additively in `std/ml.yev`:

- **Sparse tensors.** `sparse_initializer` (GraphProto
  field 15, top graph and subgraphs) and Constant's
  `sparse_value` (AttributeProto field 22) are
  densified with validation: indices `[nnz]` for rank-1
  dense shapes and `[nnz, rank]` otherwise, every index
  an integer inside its dimension, duplicates keep the
  last value (`numpy_helper.to_array` semantics), string
  values refused, dense size capped at 64M elements.
  Violations are parse error 3, never a guess.
- **Attribute lists.** Tensor-list (field 10),
  sparse-tensor-list (field 23) and string-list
  (field 9, kind 5) attributes are parsed and kept on
  the node (`const_list_*`, `attr_string_lists`) instead
  of failing / being dropped; a node carrying them
  still executes.
- **External data inside subgraphs.** The caller's
  external files are kept on the model, threaded
  through the execution store (including clone into
  child stores), and passed to subgraph parsing, so an
  If/Loop/Scan branch initializer or Constant resolves
  them; without the file it still fails closed
  (run error 3).
- **training_info.** ModelProto field 10 entries are
  counted (`model.training_info_count`) and validated
  as well-formed protobuf (malformed → parse error 1);
  inference still runs the graph — training execution
  is not claimed.
- **Constant `value_*`.** `value_float`, `value_int`,
  `value_string` and the plural `value_floats` /
  `value_ints` / `value_strings` forms execute, beside
  the existing tensor / sparse forms.

Remainders: GPU, higher derivatives, training
execution itself, Cast-to-string float formatting may
differ from a runtime in the last digits and a bool
tensor casts as `1`/`0` not `true`/`false` (the numeric
store does not track element type — shared with the
existing subset), phone proof last. Vision and
audio/FLAC remainders are unchanged (camera/playback
device sessions last; MP3/AAC PCM decoding is still a
decision layer, not claimed; libFLAC-exact encoder
search not claimed). Registry remainders are
external/operator items (hosted instance, mail
delivery, independent witness, OAuth/trusted
publishing, advisory sync), unchanged.

## Counters

Unchanged, honestly: **5** libraries complete in full
here, **30** complete except deferred device proof,
chapters **0/31** complete in the documents' full
sense, **118** std units (no new unit), and no stage
1–13 fully closed. No component is reclassified this
batch: Markdown remains (3) with the smaller named
remainders above (emoji table, official-suite proof),
and ml remains (3) with GPU / higher derivatives /
training execution named. What moved is the named-
remainder list inside stages 2–3, not the counter.
