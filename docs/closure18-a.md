# Closure batch 18 track A: self-host fixed point

The Stage 0-built self-host compiler could not compile
`selfhost/parser.yev` / `selfhost/compiler.yev`: it
segfaulted under memory pressure (reproduced twice,
rc -11 at ~125-138 s, peak RSS ~1.1-1.5 GiB) and, when
it survived, died with "cannot infer empty list type"
in the merged program. The fixed point last proven at
closure10 broke in closure12-14, when the merged
program (the self-host source plus its `std/https.yev`
import tree) gained forms the self-host compiler did
not handle, and the whole-program passes' allocation
churn grew past what the arena survives under load.

Root causes, each fixed properly (no std changes, no
new units):

- **Match arm inference** (`selfhost/compiler.yev`):
  arms did not propagate the first non-Unit arm's type
  as the expected type of later arms, so
  `match o { Some(v) => v, None => [] }` in an
  unannotated let (`std/x509` `x509_ocsp_sign`,
  closure13) failed empty-list inference. Stage 0
  infers from the first arm; an empty-list first arm
  still needs annotation, and that reject is kept.
- **Generic call inference** (`selfhost/compiler.yev`):
  `compile_generic_call` never bound type parameters
  from the expected return type before compiling
  arguments (the post-argument unify read `ctx.want`
  after argument compilation had overwritten it), so
  `mutex_new((n, []))` in a typed field
  (`std/concurrent`, closure13/14) failed the same
  way. It now pre-binds like `compile_generic_assoc`
  already did.
- **`Task<T>.is_done`** (compiler + checker + the
  shared lt fragment in all three tools): the
  non-consuming completion poll Stage 0 gained in
  closure12 (`std/http2` background close) was
  missing from the self-host tools.
- **Arena churn in the shared meta/lt fragment**
  (parser/checker/compiler copies kept in sync):
  `lt_apply_edits` copied the whole ~414k-token merged
  list on every no-change pass; `lt_pass_generic`
  copied it upfront; `lt_resolve_whole` tokenized the
  merged program twice; stub recovery re-tokenized it
  once per import to recompute identical
  named-argument names; `lt_named_arg_names` copied
  its context stack on every closing bracket. All are
  now allocation-free on the no-change path or hoisted
  to once, with identical results.

Verification (`scripts/check_closure18_selfhost.py`,
sequential, disk TMPDIR under `target/`): differential
cases for match/generic empty-list inference and
`Task.is_done` against Stage 0 (byte-identical stdout,
parser/checker accept), the empty-list-first-arm
reject kept, then the fixed point: gen-1 compiles
`selfhost/compiler.yev`, gen-2 links and recompiles it
to byte-identical assembly (14,056,048 bytes), and
gen-2 compiles and runs a program using both
inference forms. `selfhost/parser.yev` also compiles
cleanly now (200 s, peak RSS 647 MiB, was segfault at
~1.1-1.5 GiB). Regression:
`scripts/check_closure17_a.py` 68/68.

Counters unchanged: no new std units; nothing
promoted. Blocked tracks untouched: yev.net runtime
UTS #46/DNSSEC, yev.device/media.
