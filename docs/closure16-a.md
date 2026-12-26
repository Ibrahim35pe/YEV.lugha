# Closure batch 16 track A — stages 1–3 remainders

Worktree `yev-closure16-a`, branch `closure16-a`, from
`34bf7cc`. Additions only; nothing pushed; phone/device
proof stays last. Blocked tracks were not attempted:
`yev.net` runtime UTS #46 / DNSSEC in the resolver, and
`yev.device` / `yev.media` (`std/media.yev` untouched, so
the JPEG remainders named in batch 11 — progressive
differential encoder, subsampled hierarchical encoder —
stay named there; no external SOF11/hierarchical
reference exists in the local tools either).

Evidence: `scripts/check_closure16_a.py` (**34/34**;
PyYAML recursive identity and multiline keys, CommonMark
exact HTML for the list-definition and tab cases, Jinja2
exact renders for cycler/joiner/do/namespace/case, NumPy
references for the new ONNX ops from hand-encoded
protobuf, LSP hover over JSON-RPC) plus the
outside-developer example `examples/closure16_a.yev`.
Regressions: `cargo test --release` 111/111 (new LSP
expected-return and registry UI/install unit tests),
studio `cargo test` 13 unit + 3 integration + 1 signing,
`cargo fmt --check` clean for the main crate (studio
`designer.rs` was already unformatted at base and was
left untouched), clippy clean in touched files (3
pre-existing warnings in untouched files),
`check_closure_formats` 158/158,
`check_closure15_a` 90/90. Prior-batch assertions
that named these remainders were updated to the new
behaviour: Resize antialias in
`check_closure13_stage123`/`check_closure14_stage123`,
and the unknown-op example in `check_closure15_a`
(ConvTranspose exists now).

## Stage 1 — audit, no code change

As in batches 13–15: stage-1 closable items were closed
by batches 9–10; what remains named is blocked
(`yev.net`, `yev.device/media`) or the self-host parity
tail from `docs/closure10-selfhost.md` — compiler-core
work with fixed-point consequences, not closable
honestly as a side item. No stage-1 claim is made.

## Formats — YAML / Markdown / Template

All three were classification (3) in
`docs/closure-formats.md`; each named residual that is
closable here is now closed, and the remaining items are
named per unit below. None is reclassified (1): the
official-suite proof item remains for YAML/Markdown, and
Template keeps documented differences.

### YAML (`std/yaml.yev`)

- **Recursive/shared anchors** (the named residual):
  `yaml_parse_graph` returns a node graph
  (`YamlGraph`/`YamlGraphNode`, items/keys as node ids)
  where an alias is the anchored node's id again, so
  `&a {self: *a}` is represented exactly. Merge keys
  expand during conversion (explicit keys win, recursive
  merge sources included), `yaml_graph_is_recursive`
  detects cycles, `yaml_graph_to_value` expands shared
  anchors to copies and refuses recursive ones by name,
  and `yaml_graph_dump` re-emits shared/recursive nodes
  once with an anchor and as aliases afterwards
  (re-parses to the same shape). The tree API is
  unchanged: recursion is still a named error there,
  never a silent misread. Verified against PyYAML's
  recursive identity (`doc["self"] is doc`).
- **Multiline plain complex keys**: an explicit key
  folds deeper-indented continuation lines
  (`? a long` / `  key here` / `: value`), flow/quoted
  keys continue until complete, and block-scalar keys
  (`? |`) parse. Verified against PyYAML.

Remainders: full official YAML test-suite compliance is
still unproven (verification is against PyYAML on the
enumerated surface). Intentional core-schema differences
stay.

### Markdown (`std/markdown.yev`)

- **Reference definitions in list items** (named
  residual): collected as an item's first content
  (`- [id]: /url`), as a block inside an item after a
  blank line, and inside blockquote lists; a definition
  continuing a paragraph inside an item stays paragraph
  text, exactly as CommonMark renders it. Collected
  lines are replaced by a sentinel that preserves the
  block prefix, so list looseness and quote structure do
  not change. Footnote definitions collect the same way.
- **Tabs**: expanded only in block indentation (leading
  space, quote/list markers); tabs inside fenced and
  indented code, code spans and paragraph text are
  preserved byte for byte, as CommonMark emits them.

Remainders: emphasis is still a simplified delimiter
search, not the full CommonMark delimiter-stack
algorithm; emoji shortcodes cover a common subset, not
GitHub's full table (no gemoji source in this
environment); full official CommonMark spec-suite
compliance is unproven.

### Template (`std/template.yev`)

Every residual named in `docs/closure-formats.md` is
closed:

- `{% do %}` evaluates and discards, with write-back for
  the Jinja idiom `{% do xs.append(x) %}` /
  `extend` / mapping `update` (values clone on lookup,
  so the binding is updated in its frame).
- `cycler` / `joiner` / `lipsum` globals with Jinja
  semantics (`next()` returns the current item, then
  advances; `reset()`; joiner yields "" first; lipsum is
  deterministic where Jinja's is random, `html` wraps in
  `<p>` and marks safe).
- **Namespace mutation through a macro argument writes
  back**: namespaces (and cyclers/joiners) carry an
  identity whose mutable state lives in the render
  context, so `{% set ns.n = ns.n + 1 %}` inside a macro
  is visible to the caller.
- **Custom filters/tests** as expressions, not host
  code: `tpl_render_custom` takes definitions
  (`tpl_custom_def(name, expr)`) evaluated over
  `value`/`args`/`kwargs`; built-in names win, unknown
  names still error by name, recursion is capped. The
  safety boundary is unchanged — no host functions.
- **Case filters** map ASCII, Latin-1/Extended-A, Greek
  and Cyrillic code points (simple 1:1 mapping), verified
  byte-identical to Jinja2 on the check strings.

Remainders: the method set is still a fixed subset (no
arbitrary attribute calls, by design), full Unicode case
mapping beyond the simple ranges above (ß → SS is a full
mapping and stays ß), and the documented differences
(booleans `true/false`, `none` empty, printing a
list/mapping is an error).

## Stage 2 — LSP expected-return inference; Studio drag

- **Generic method/function parameters infer from an
  expected return type** (named in batches 11/13/14/15):
  `generic_call_return_expected` unifies the return
  pattern against the expected type for parameters the
  arguments do not bind (`empty_box<T>() -> Box<T>` in a
  `Box<Point>` position binds T=Point); argument
  bindings win and a conflict stays unknown.
  `infer_expr_type_expected` threads the expected type
  through call arguments (parameter types, with
  expected-bound parameters substituted), struct-literal
  fields, list/tuple elements and if arms. Unit-tested
  in `src/lsp.rs`; hover over the nested generic chain
  verified over JSON-RPC.
- **Studio drag reparenting** (named remainder): dropping
  a widget on a panel moves it into the deepest panel
  under the pointer (never itself or a descendant),
  dropping outside every panel moves it to the root, and
  the absolute position is preserved by converting to
  the new parent's coordinates. It goes through the
  existing validated server-side `reparent` op, so the
  decision layer's rules (panel-only children, unique
  names, no descendant cycles) still decide.

Named remainders: TLS constant-time audit, 0-RTT (never
sent by design), actor limits (`brutal_kill`, panic ends
the process). Studio signing/build management and the
stop button were closed in batch 15.

## Stage 3 — ml ONNX tail; registry web UI + installs

### ml (`std/ml.yev`)

ONNX op tail closed additively: ConvTranspose (group,
strides, pads, dilations, output_padding, bias;
auto_pad SAME_* refused by name), NonMaxSuppression
(iou/score thresholds, max boxes per class,
center_point_box; greedy by descending score, ties
lower index), GatherND and ScatterND (batch_dims;
reduction none/add/mul/max/min), OneHot (axis,
out-of-range and negative indices), RoiAlign (avg/max,
sampling_ratio, spatial_scale, half_pixel /
output_half_pixel), and Resize **antialias** (batch
13/14 refusal): on downscale the linear/cubic kernel
support widens by in/out per axis and weights
renormalise; nearest+antialias is refused by name.
Verified against NumPy references; unknown ops still
fail closed (code 3).

Remainders: GPU, higher derivatives, full ONNX
(control flow/subgraphs, string/sequence tensors,
external data), phone proof last. Vision and audio
remainders are unchanged from batch 15 (camera /
playback device sessions last; MP3/AAC PCM decoding is
still a decision layer, not claimed).

### Registry (`src/tools.rs`)

Two closable remainders from `docs/REGISTRY.md`:

- **Web UI**: `GET /ui` (search/browse) and
  `GET /ui/packages/{name}` (versions with yank marks,
  channels, owners, advisories, downloads/installs,
  install command) over the same data the JSON routes
  serve; read-only, every interpolated value
  HTML-escaped, blocked packages hidden/refused exactly
  as in search.
- **Completed-install counts**:
  `POST /packages/{name}/{version}/installed` records a
  client report sent only after fetch+verify+install,
  counted separately from `downloads` (metadata/file
  requests) in `.registry/installs.json` and exposed in
  the package index, search results and the web UI.
  Yanked versions refuse (410), unknown versions 404.
  It is a client report like every registry's install
  ping — rate-limited per IP and per credential, not
  proof against a determined inflator; that limit is
  named in the code.

Remainders: hosted public instance, mail delivery
wiring, independent witness operation, OAuth/trusted
publishing, external advisory sync — external/operator
items, unchanged.

## Counters

Unchanged, honestly: chapters **0/31** complete in the
documents' full sense, **5** libraries complete in
full here, **29+** complete except deferred device
proof, **112** std units (no new unit), and no stage
1–13 fully closed. No component is reclassified this
batch: YAML/Markdown/Template remain (3) with the
smaller named remainders above, because the
official-suite proof (YAML/Markdown) and documented
differences (Template) still stand. Registry hosted
instance / accounts (external) and phone/device proof
remain last/external.
