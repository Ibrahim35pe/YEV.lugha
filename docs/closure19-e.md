# Closure batch 19 track E — bound operators complete

Branch `closure19-e` from `d252129`. **No new std
units** (118 before and after, asserted by the check).
Blocked items untouched: `yev.net` runtime UTS #46/
DNSSEC, `yev.device/media`. Local commit only, no push.

Verification: `scripts/check_closure19_e.sh` **55/55**
(sequential, scratch under `target/closure19-e-tmp`):
differential accept cases with byte-identical stdout
under Stage 0 and the self-host compiler, self-host
parser/checker accept, reject cases, the
outside-developer example `examples/closure19_e.yev`,
and the fixed point — gen-1 compiles
`selfhost/compiler.yev`, gen-2 recompiles it to
byte-identical assembly (**14,126,418 bytes**) and
compiles/runs a bound-operator program. Regression:
`cargo test` 123/123, `cargo fmt` clean,
`scripts/check_closure17_a.py` 68/68.

## Closed remainders

- **Stage 0 index through a bound** (`src/checker.rs`):
  the closure18-e named remainder. Inside
  `fn f<T: Grid>(g: &T)`, `g[i]` is the bound trait's
  `get`, `g[i] = v` its `set` (receiver `&mut Self`,
  index/value types from the bound signature, so
  String keys work), and `g[i] op= v` the get/set pair,
  exactly as explicit method calls already worked;
  `check_method`'s bound path validates reads and
  monomorphisation resolves the concrete implementation
  in YIR. Still refused (checked): index/operator on an
  unbounded `T`, operator through `dyn Trait`, wrong
  index type through a bound.
- **Stage 0 index defects found on the way**
  (`src/yir.rs`, `src/checker.rs`): index `get` in
  value position (`let x = g[1];`) fell through to the
  list runtime and segfaulted — the borrowed path
  dispatched, the value path did not; compound through
  a user index with a non-Copy key (`g["b"] += v`)
  reused the key temp after `get` dropped it, so `set`
  read freed memory (wrong field or segfault) — the
  store now gets a clone made before the load; the
  checker/YIR type guess for an index read now returns
  the `get` return type (concrete and bound), so an
  operator on the result (`g["a"] + g["b"]`) dispatches.
- **Self-host parity for bound operators** (shared lt
  fragment in `selfhost/parser.yev`, `checker.yev`,
  `compiler.yev`, kept byte-identical): the other
  closure18-e named remainder. `lt_pass_operators` now
  resolves an operator method through a trait bound on
  the type parameter (or `Self` in a trait) in scope at
  the operator — bound scopes collected once per pass,
  function parameters shadow type parameters — so
  binary, unary (`neg`/`not`/`bitnot`), ordering,
  index `get`, and compound assignment in a generic
  body rewrite to the bound trait's method call before
  the core compiler instantiates the body. Multiple
  bounds (`T: A + B`) and generic-class type-parameter
  bounds work; `lt_infer_type` guesses bound `get` and
  bound method-call return types (`Self` substituted).
- **Self-host operator parity beyond bounds** (same
  fragment): bit/shift operators (`& | ^ << >>` →
  `bitand`/`bitor`/`bitxor`/`shl`/`shr`, Stage 0
  precedence `| ^ & == cmp shift add mul`) and unary
  `~` rewrite for concrete and bound receivers; index
  assignment `g[i] = v` is a `set` call (previously the
  `get` rewrite fired in place position, producing
  `g.get(i) = v`); compound assignment `acc op= v`
  through an operator method and compound through an
  index `g[i] op= v` (get/set pair, index and RHS
  evaluated once into temporaries, element operator
  method when the element type has one) rewrite for
  concrete and bound receivers.

## Counter (unchanged, audited not inflated)

(1) complete in full here = **5** (collections, time,
data/json, localization, text). (2) logic complete
except adapter/device = **30 named**. Chapters
complete in the documents' full sense: **0/31**. Std
units: **118**. No stage 1-13 fully closed yet.

## Named remainders

- Operator/index through `dyn Trait` (returning `Self`
  through dyn is unsized; index `get`/`set` through
  dyn not attempted), and self-host `dyn` generally
  (unknown type there today).
- Self-host unused generic templates are not checked
  (a no-bound operator in a never-instantiated generic
  body is accepted; instantiated bodies reject) — the
  same pre-existing gap as explicit bound method calls.
- Generic-impl type-parameter bounds
  (`impl<T: Ops> ... for Box<T>`) have no lt bound
  scope; operators on `T` inside such an impl body do
  not rewrite in the self-host tools.
- Compound assignment place base is evaluated for both
  the read and the write in the lt rewrite (pure
  name/field chains in practice; index places use
  temporaries for index and RHS).
