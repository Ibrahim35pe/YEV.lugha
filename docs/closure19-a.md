# Closure batch 19 track A — stages 1–3 remainders

Worktree `yev-wt19a`, branch `closure19-a`, from
`d252129`. Additions only, **no new std units** (118 as
before), nothing pushed, phone/device proof stays last.
Blocked tracks were not attempted: `yev.net` runtime
UTS #46 / DNSSEC in the resolver, and `yev.device` /
`yev.media`.

Evidence: `scripts/check_closure19_a.py` (**64/64**;
commonmark.py exact HTML for 30 Unicode-flanking cases,
hand-encoded ONNX protobuf against Python/NumPy
references for control flow, string tensors and
comparison ops) plus the outside-developer example
`examples/closure19_a.yev`. Regressions run
sequentially with `TMPDIR` under `target/`:
`check_closure_formats` 158/158,
`check_closure18_stage123` 74/74, `check_closure16_a`
34/34, and the `examples/std/{ml,markdown}.yev`
programs build and run. No Rust changed, so no cargo
run this track; the `yevc` binary used was the merged
tree's release build (the check script falls back to
`../yev/target/release/yevc` when the worktree has no
binary of its own).

## Stage 1 — audit, no code change

As in batches 13–18: stage-1 closable items were closed
by batches 9–10; what remains named is blocked
(`yev.net`, `yev.device/media`) or the self-host parity
tail — compiler-core work with fixed-point consequences,
owned by the self-host track. No stage-1 claim is made.

## Stage 2 — Markdown Unicode flanking

The named remainder from `docs/closure18-b.md`
("flanking classification is byte-based … Unicode
punctuation adjacent to a delimiter is the residual")
is closed in `std/markdown.yev`: the delimiter-stack
pass now classifies the neighbouring **code point**
(decoded UTF-8, invalid bytes count as letters as
before) by the CommonMark definitions — Unicode
whitespace is category Zs plus tab/LF/FF/CR, and
punctuation is ASCII punctuation or general category
P/S. The P/S table (338 ranges) is generated from
Unicode 15.0 general categories, the data
commonmark.py uses. Cases such as `«*a*»`, `_a_،b`,
`x—*a*—y`, NBSP/ideographic-space neighbours and
`€*a*€` now match the reference exactly (30/30).

Named remainders: emoji shortcodes still cover a
common subset (no gemoji table in this environment),
strikethrough/highlight/sub/superscript keep the
simpler search, and full official CommonMark
spec-suite compliance is unproven. LSP, Studio, TLS
constant-time audit, 0-RTT (never sent by design) and
the actor limits (`brutal_kill`, panic ends the
process) are unchanged.

## Stage 3 — ML ONNX control flow + string tensors

The two named ONNX remainders from
`docs/closure18-b.md` ("control-flow subgraphs, string
tensors") are closed additively in `std/ml.yev`:

- **Control flow.** Subgraph attributes (`g`/`graphs`)
  are kept as raw GraphProto bytes on the node and
  parsed at execution. A subgraph runs in a child store
  cloned from the parent, so it captures outer tensors
  by name as ONNX specifies; declared outputs copy back
  positionally (numeric, string or sequence). `If`
  (both branches, captured tensors, string results,
  missing branch / unknown op fail closed), `Loop`
  (max-trip cap, entry condition, condition via `Less`,
  scan outputs stacked on a new leading axis, numeric
  **and string** loop-carried state, nested `If` in the
  body; iteration safety cap 1,000,000 → error 4, and a
  scan output with zero iterations is error 4 rather
  than an invented shape) and `Scan`
  (`num_scan_inputs`, `scan_input_axes`/legacy `axes`,
  input/output directions, output axes; numeric and
  string state/slices).
- **String tensors.** `string_data` (data_type 8)
  initializers and `Constant` values, element-count
  validation at parse (error 3 on mismatch, raw data
  refused), a string store beside the numeric/sequence
  stores, and `Identity`, `Concat`, `Gather`,
  `Reshape`, `Transpose`, `Squeeze`, `Unsqueeze`,
  `Flatten`, `Size`, `Shape`, `Equal` (broadcast) and
  `Cast` to/from string over them. Results carry the
  additive `strings`/`is_string` fields;
  `ml_onnx_run_with_strings` accepts string inputs.
  Unsupported ops on string tensors fail closed
  (error 3), malformed Cast input is error 4.
- **Comparison/logical ops** needed to write real
  control-flow conditions, previously absent: `Less`,
  `Greater`, `Equal`, `LessOrEqual`, `GreaterOrEqual`,
  `And`, `Or`, `Xor`, `Not`, `Where`, all with NumPy
  broadcasting, bool results as 1.0/0.0.

Remainders: GPU, higher derivatives, full ONNX
(training info, tensor-list attributes, sparse
tensors), Cast-to-string float formatting may differ
from a runtime in the last digits and a bool tensor
casts as `1`/`0` not `true`/`false` (the numeric store
does not track element type — shared with the existing
subset), external data inside subgraphs fails closed
(the caller-supplied files are not threaded into
subgraph parsing), phone proof last. Vision and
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
remainders above (official-suite proof still
outstanding), and ml remains (3) with training info /
tensor-list attributes / sparse tensors named.
