# Closure batch 32 track A — Stage 1 self-host parity

Base `9ac2347` (batch 31 merged), branch `closure32-a`,
worktree `yev-wt32a`. Ibrahim approved the six blocked
items on 2026-12-27; this track closes the four Stage 1
self-host remainders named in `closure30-audit.md` /
`closure31-audit.md`. No push; committed locally for his
“ارفع”. Phone/device proof last, none claimed here.

Counter unchanged, honestly: **118 std units** (none
added), **5 libraries complete in full here**,
**31 complete except deferred device proof**,
**chapters 0/31** in the documents' full sense, no
stage 1–13 fully closed in that sense. What moves is
the named-remainder table: Stage 1's four closable-here
items are closed here (below). Stage 4 inheritance
self-host parity (1) and the Stage 5 self-host parity
umbrella (1) are separate tracks/items and remain;
trait inheritance / `dyn` upcast stays with that
umbrella. Blocked `yev.net` UTS #46/DNSSEC and
`yev.device`/`yev.media` are untouched by this track.

## The four items, closed

1. **Self-host `dyn Trait` tails.** The shared lt
   fragment (identical in `selfhost/parser.yev`,
   `checker.yev`, `compiler.yev`) now generates a
   wrapper per dyn *instantiation*, not per trait:
   generic traits (`dyn Getter<Int>` vs
   `dyn Getter<String>` are distinct wrappers, wrong
   type arguments do not coerce), generic trait methods
   (the declaration is accepted and removed in lt;
   dispatchable methods work through dyn, calling the
   generic method through dyn is E205 with Stage 0
   wording), top-level `Self` / `&Self` / `&mut Self`
   parameters and `Self` returns (extraction closures
   per concrete type coerced in the file; a Self return
   rewraps through a generated maker function, so
   expansion is finite), associated-type binding
   (`dyn Iter<Item = Int>`) and associated-type default
   (`dyn Iter` with `type Item = Int`), and untyped
   coercion through tuple, `Option`, `Result`, `Array`
   and `List` containers. Methods that cannot dispatch
   through dyn — generic, `Self` nested in another
   type, unbound associated type — are excluded from
   the wrapper and rejected E205 at the call, naming
   the fix, instead of rejecting the whole trait.
   One named divergence: a `Self` argument whose
   concrete type differs from the receiver's panics by
   name in the self-host tools (“dyn Trait Self
   argument has a different concrete type”, exit 101);
   Stage 0 unwraps the box unchecked. Same-concrete
   dispatch, the defined case, is byte-identical.
2. **Self-host unused generic templates unchecked.**
   New `lt_pass_generic_check` runs before
   unknown-generic removal in both desugar loops: inside
   a generic body (fn/type/impl bound scopes, trait
   parent chain, Clone/Default core rule) an operator,
   method call, field access, index, unary operator,
   compound assignment, unknown local annotation type,
   or `println` on a parameter its bounds do not
   declare is rejected with Stage 0 codes/wording, even
   when the template is never instantiated. Bound
   bodies, `List<T>` operations, equality/ordering on
   an unbounded parameter, and concrete operations
   inside a generic body stay accepted.
3. **Compound-assignment place base evaluated twice.**
   `lt_place_purify` hoists the impure parts of a place
   (call/struct-literal base, calls inside index
   suffixes) into temporaries; the rewrite prepares the
   place once, reads the old value, evaluates the RHS,
   then stores — Stage 0 order. `hs[pick()].x += v`,
   `gs[pick()][0] += v` and the call-result base
   `mk().x += v` (previously rejected by the self-host
   tools, accepted by Stage 0) now run `pick`/`mk`
   exactly once, byte-identical to Stage 0.
4. **Operator-method overload choice by table entry.**
   Compound, binary and index get/set overloads are now
   chosen by argument type in both implementations:
   Stage 0 (`src/checker.rs`, `src/yir.rs`:
   `method_sig_for_args`, key-aware YIR method calls,
   index set chosen by index+value, binary `wants_ref`
   from the matching overload — Stage 0 had the same
   defect for compound/index-set) and the lt fragment
   (typed overload choice for compound operator, index
   get/set and element operator). Both declaration
   orders run identically.

## Verification

`scripts/check_closure32_a.py` (sequential, scratch
under `target/check-tmp/closure32-a`): differential
accept cases byte-identical under Stage 0 and the
self-host compiler with parser/checker accepting;
reject cases refused by Stage 0 and the self-host
tools with the named fragment; the outside-developer
example `examples/closure32_a.yev` under both; then
the self-host fixed point (gen-1 compiles
`selfhost/compiler.yev`, gen-2 recompiles it to
byte-identical assembly and runs the example).
Counts and the fixed-point size are recorded in the
commit message from the actual run.

Merge note: parallel batch-32 tracks touch the same
shared lt fragment (Stage 5 dyn/assoc/inheritance
work especially); expect textual conflicts there on
merge, resolved by keeping both tracks' passes.
