# Closure batch 32 track B — stage 4 inheritance self-host parity

Base `9ac2347` (closure batch 31 merged), branch
`closure32-b`, worktree `~/workspace/yev-wt32b`.
No push. Ibrahim approved this previously blocked
self-host track for batch 32. Phone/device proof last,
as ordered; it does not block stage-code closure.

Counters, unchanged by this track: **118 std units,
5 libraries complete in full here, 31 complete except
deferred device proof, chapters 0/31 in the documents'
full sense, no stage 1–13 fully closed.** What changes
is the stage table: **stage 4 closable-here remainders
1 → 0** (the inheritance self-host parity item named in
`docs/closure30-audit.md`). Stage 4 is not thereby
"fully closed" in the documents' full sense — device,
external and declared items elsewhere in the stage
remain as the audit recorded them. The other blocked
self-host items (stage 1, stage 5 umbrella) belong to
sibling batch-32 tracks; this track claims nothing
about them.

## What was already at parity (verified, not rebuilt)

Differential probing against Stage 0 before any edit
showed the self-host parser/checker/compiler already
handled: basic inheritance and borrowed-receiver virtual
dispatch (wave 5), virtual/abstract/final properties with
`super.label`, generic classes, extending a concrete
generic instantiation, generic subclass extending a
generic, `@derive(Debug/Clone/Eq)` on extended classes,
`super(...)` constructor chaining, the full RTTI set
(`class_name`, `class_parent_name`, `class_ancestors`,
`class_depth`, `class_is_abstract/final/sealed`,
`class_fields`, `class_methods`, `class_traits`,
`class_subclasses`, `class_metadata` — byte-identical
output), inherited method overloading, contracts on
overrides, compile-time `field_names!` including
inherited fields, and imported parents with local
subclasses. `docs/INHERITANCE.md` still listed several
of these as self-host gaps; those stale bullets are
corrected in this track.

## The six genuine gaps, and how each closed

1. **`init(...)` initializers** were rejected
   (`expected ':', found '('`). Closed in the langtools
   desugar fragment (kept in sync across
   `selfhost/parser.yev`, `checker.yev`, `compiler.yev`):
   a member-position `init(params) { return Owner {...}; }`
   in a class/struct/record body or inherent impl
   desugars to `fn new(params) -> Owner`, so
   `super(...)` chaining, field defaults, contracts and
   default/named arguments flow through the existing
   passes, including inside generic class templates.
   Stage 0's form rules are enforced with its codes and
   messages: written return type only if the owner name
   or `Self` (E002), no `async`/generator `init` (E002),
   no `self` parameter (E002), no `abstract init();`
   (E002), no trait-impl `init` (E002), `override init()`
   rejected as an associated function (E102), `final
   init()` allowed, a field named `init` stays legal.

2. **Pattern-matching downcast** was rejected
   ("unknown variant" / "struct pattern cannot match").
   Checker and compiler now implement Stage 0 batch 12:
   `Dog(d)`, bare `Dog` and `Dog { breed, .. }` against a
   related class scrutinee test the dynamic class and
   bind the narrower type (borrowed scrutinee binds
   `&Dog`) or the flattened subclass fields with
   visibility checked (private field E104); unrelated
   target is E102 with Stage 0's message; exact-class
   and ancestor targets always match and are exhaustive;
   sealed scrutinees are exhaustive when unguarded arms
   cover every direct subclass, an intermediate class
   covering its subtree, otherwise E103. Works in
   `match`, `if let`, `let ... else` (both forms —
   compiler refutability is now decided from the pattern
   summary against the scrutinee type), guards,
   or-patterns, nested tuple patterns and `@` bindings.
   The compiler emits the class-id test **before** field
   sub-pattern tests, so a smaller sibling box is never
   read past its allocation (`Dog { breed: "lab", .. }`
   against a `Cat` is tested). Or-pattern alternatives
   binding the same name at different offsets
   (`B { y, .. } | C { y, .. }`) now materialise into a
   shared slot instead of subset-rejecting.

3. **By-value virtual methods** (`self: Self` override)
   were rejected. Validation in checker and compiler
   now allows owning-receiver abstract/override methods
   (receiver-kind and signature mismatches, final and
   visibility rules unchanged), and compiler dispatch
   branches on the dynamic class id for any receiver
   kind, preserving the full subclass layout (no
   slicing). `super` calling an owning method stays
   E104, as Stage 0.

4. **Async virtual methods** were rejected. Abstract
   and override `async fn v(self: Self)` now validate
   (async-effect mismatch E102; borrowed async receiver
   still refused), dispatch per dynamic class, and the
   receiver is deep-copied at its **dynamic** layout
   before crossing to the spawned thread, so mutations
   inside affect the copy and the original stays usable
   after `await a.v()` — including the direct
   (non-virtual) async method call, matching Stage 0.

5. **Virtual associated methods** were rejected
   (`abstract fn make() -> Shape;`). Abstract associated
   functions now oblige concrete subclasses to implement
   with `override` (missing mark E102, covariant return
   allowed, bad return E102, visibility narrowing E104,
   abstract redeclaration `override abstract` defers),
   dispatch by subclass name (`Circle::make()`), and
   calling through a class that has not implemented it —
   `Shape::make()` or `super::make()` — is refused with
   Stage 0's E102 message in checker and compiler.
   Concrete associated functions still shadow freely
   (`override` on one stays E102) and inherited concrete
   associated functions remain callable through a
   subclass. Abstract async associated functions work.

6. **`class_id(&v)`** was an unknown name. It now
   returns the stable separately-compiled vtable ABI v1
   id — FNV-1a 64-bit over `yev-class-v1\0<encoded
   name>`, folded to a positive 63-bit integer, never 0
   — with Stage 0's monomorphised encoded names
   recovered from the display form through its
   `type_code` encoding, so values are **identical** to
   Stage 0, including generic instances (`Box<Int>`,
   `Pair<Int, String>`, `Box<Box<Int>>`,
   `Box<List<Int>>` verified numerically). Honest
   boundary: the self-host compiler's hidden slot keeps
   its internal type index for its own dispatch
   comparisons; `class_id` maps the dynamic class to the
   stable value, so the observable result matches.
   Linking objects between the two compilers (different
   runtimes) is not a supported surface and is not
   claimed.

## Verification

`scripts/check_closure32_b.py` (new): builds the three
self-host tools with Stage 0 sequentially; 25 valid
programs (every surface above plus regression surfaces:
virtual properties, generic extending, `@derive` on
extended classes, RTTI, `super` method) run
byte-identically through Stage 0 and the self compiler
and are accepted by the self parser/checker; 16 invalid
programs are rejected by Stage 0, the self checker with
the frozen code, and the self compiler (init form
errors also by the self parser). Fixed point: gen-1
(Stage-0-built) compiler compiles
`selfhost/compiler.yev`, gen-2 recompiles it
byte-identically (16,576,219 bytes, verified), and
gen-2 compiles and runs a program using `init`,
virtual associated, async virtual, by-value virtual,
pattern downcast and `class_id` together
(output `9 3 12 2 true true`). The 227 differential
checks and the fixed point were verified in this
track; on this shared-CPU VM a single gen compile
takes minutes, hence the script's generous timeouts.

Regressions: `scripts/check_inheritance.py` 60/60;
`scripts/check_selfhost5.py` 264/264 checks before its
self-host-source accept section, which timed out at
its 120 s per-command limit under parallel sibling-track
load on this shared-CPU VM (load average ~3 on 1.5
CPUs; the same section's parser-on-own-source run was
still progressing, not failing, when stopped). That
section is therefore not claimed as re-verified here;
the fixed point above is the stronger self-host
evidence for the compiler, and the differential corpus
covers parser/checker acceptance. No Rust changed, so no cargo/fmt/clippy run
is owed by this track.

## Named remainders

- Stage 4's device/external/declared items are
  untouched and remain as the closure30/31 audits
  recorded them; phone proof stays last.
- Cross-compiler separately-compiled linking (above)
  is not a supported surface in either compiler pair.
- General self-host parity outside inheritance
  (stage 1 items, stage 5 umbrella) is sibling-track
  work, not claimed here.
