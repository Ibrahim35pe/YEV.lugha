# YEV class inheritance

الوراثة في YEV: وراثة مفردة بـ`extends`، وتركيب سلوكي بـ
`implements` (traits/interfaces)، وإرسال ديناميكي حقيقي، و`super`،
و`abstract`/`final`/`sealed`، ورؤية `pub`/`protected`/`private`،
وتحويل صاعد (upcast) بلا تقطيع، وتحويل نازل مفحوص فقط.

Single inheritance per Specification Draft 0.2 chapter 9: one
`extends` parent, traits/interfaces for behavioral composition,
composition as the default pattern for new behavior.

## Syntax

```yev
trait Drawable {
    fn draw(self: &Self) -> String;
}

abstract class Shape implements Drawable {
    protected name: String,
    private id: Int = 1,

    pub fn label(self: &Self) -> String { return f"{self.name}#{self.id}"; }
    abstract fn area(self: &Self) -> Int;
    abstract fn draw(self: &Self) -> String;
    pub final fn describe(self: &Self) -> String {
        return f"{self.label()} area={self.area()} {self.draw()}";
    }
}

final class Square extends Shape {
    pub side: Int,

    pub fn new(name: String, side: Int) -> Square {
        return Square { name: name, side: side };
    }
    override fn area(self: &Self) -> Int { return self.side * self.side; }
    override fn draw(self: &Self) -> String { return "[square]"; }
}
```

- Class modifiers: `abstract`, `final`, `sealed` (not combined:
  `abstract`+`final` and `sealed`+`final` are rejected, E002).
- `extends Parent` — exactly one parent class. A second parent
  (comma or repeated `extends`) is E002. Extending a struct,
  enum, trait or unknown name is E101 with guidance; extending
  a `final` class, self-extension and inheritance cycles are
  E102.
- `implements Trait, ...` — each trait must exist (E101) and be
  satisfied (below).
- Member visibility: `pub`, `protected`, `private`. Extended-
  class fields default to `private` (spec chapter 9); methods
  and properties default to `pub`. A plain `class Name { ... }`
  with no inheritance-era forms keeps its historical behavior
  exactly (fields public by default, struct+impl desugaring),
  and may still be extended by an extended subclass.
- Member modifiers: `abstract`, `final`, `override`, in the
  class body or in an inherent `impl` block. Modifiers in a
  trait `impl` block are E002.
- Abstract methods end with `;`: `abstract fn area(self: &Self) -> Int;`
  Abstract properties: `abstract get area -> Int;`,
  `abstract set area(v: Int);`
- Field defaults: `private id: Int = 1`. A field with a default
  may be omitted from a struct literal; `Square {}` is valid
  when every field has a default.
- The new keywords are contextual: a field may still be named
  e.g. `final: Int`, and a local variable named `super` shadows
  the `super` form.

## Semantics

### Layout and initialization order

A class that participates in a hierarchy (has a parent or a
subclass) is laid out as a hidden `$vtable` class-id slot
followed by ancestor fields root-to-leaf, then its own fields
in declaration order. A standalone class keeps its historical
layout with no `$vtable` slot. The hidden slot cannot be named
in source.

Construction is by struct literal (usually inside an associated
constructor such as `Square::new`) initializing inherited and
own fields together. Initializers and field defaults evaluate
in flattened root-to-leaf declaration order — base fields
before derived fields — regardless of the order written in the
literal. `super(args);` as the first statement of a subclass
associated constructor chains to the parent's `new(args)` and
supplies the inherited fields the literal omits (closure
stage 1, `docs/closure-langtools.md`). Constructors/
destructors in the specification's full sense remain a named
gap (below).

Field shadowing an inherited field, and field/method/property
name collisions anywhere in the chain, are E101.

### Method resolution and dynamic dispatch

Resolution order is total under single inheritance: the static
class first, then each ancestor. A borrowed-receiver method
(`self: &Self` / `self: &mut Self`) is virtual: calling it
through a base-class value or reference selects the override
for the object's actual class. Dispatch is whole-program
closed-world: YIR loads the hidden class id and branches to
the nearest concrete implementation for each concrete subclass
in the static class's subtree (semantically a vtable; not a
separately-compiled function-pointer vtable ABI). A slot with
one possible implementation, a `final` method, and a private
method call directly.

`super.method(...)`, `super.field`, `super.property` and
`super::associated(...)` start lookup at the parent class and
call it directly, bypassing the override. `super` alone is not
a value (E102); `super` inside a closure is E102 (call the
parent method outside the closure and capture the result).

Associated functions (no `self`, e.g. constructors) are
inherited and freely shadowed by a subclass — each subclass
may define its own `new`. Marking one `override` is E102.
Owning-receiver (`self: Self`) and `async` methods can be
virtual and override (closure batch 15): dispatch selects the
override by dynamic class id, the full subclass layout is
preserved (no slicing), and an async receiver is deep-copied
before crossing to the spawned thread, so mutations inside
the method affect the copy. Associated functions still
cannot be virtual. Calling an owning/async parent method
through `super` remains restricted (`super` borrows).

### Override rules

- Overriding an ancestor method/property requires `override`;
  `override` with no ancestor declaration is E102.
- Overriding a `final` method/property is E102.
- The signature must match exactly except the receiver class:
  same receiver kind (`&Self` vs `&mut Self`), same parameter
  types after `self`, same return type (invariant — no
  covariant returns), same async effect (E102 on mismatch).
- An override may widen visibility, never narrow it (E104).
- A private ancestor method is not a virtual slot: a same-named
  derived method is a separate method and never captures
  dispatch through the ancestor.

### Abstract, final, sealed

- `abstract` and `sealed` classes cannot be instantiated
  (E102). Abstract methods/properties may only be declared in
  an abstract/sealed class, must take a borrowed receiver, and
  cannot be `private`, `async`, or associated (E102).
- A concrete subclass must implement every abstract
  method/property in its chain, or itself be declared
  `abstract` to defer (E102 otherwise). Multi-level deferral
  works: abstract grandchild, concrete great-grandchild.
- `sealed`: direct subclasses may only be declared in the same
  source file as the sealed class (E102 across files, including
  imports). Same-file subclasses are ordinary classes.
- `final` class cannot be extended; `final` method/property
  cannot be overridden (E102).

### Visibility

- `private`: only inside methods of the declaring class.
- `protected`: inside the declaring class or a subclass.
- `pub`: everywhere. YEV has no module/file privacy; free
  functions are outside every class.
- Checked for field reads/writes, property get/set, method
  calls, associated functions, struct-literal initialization
  and struct-pattern binding (E104). In particular a protected
  inherited field is initialized inside a subclass constructor,
  not from outside code, and a private parent field is not
  reachable from a subclass even via `super`.

### Upcasting and subtyping

A subclass value may be used where an ancestor is expected —
the same heap box viewed as the ancestor, no slicing, dynamic
type and dispatch preserved:

- value upcast (moves ownership as usual): `let a: Animal = dog;`
- reference upcasts: `&Dog -> &Animal`, `&mut Dog -> &mut Animal`,
  `&mut Dog -> &Animal`; borrow checking tracks the original root.
- in every position: binding, assignment, argument, return,
  struct field, `Option::Some`/`Result::Ok`/`Err` payload with
  an expected ancestor type.
- least-upper-bound inference: `[dog, cat]` is `List<Animal>`
  without annotation; `if`/`match` branches of sibling classes
  infer their common ancestor. Reference LUB downgrades `&mut`
  to `&` when needed.
- Containers are invariant: `List<Dog>` is not `List<Animal>`
  (pushing a `Cat` through the alias would corrupt it), E102.
- No implicit downcast (E102).

Ownership soundness is unchanged: upcasting a non-Copy value
moves it (use-after-move is E201), a base reference blocks
moving/mutating the owner while borrowed (E202), and a
`&mut Animal` virtual call mutates the derived object.
Dropping a derived object through an ancestor static type uses
the existing shallow box drop; derived extra heap fields may
leak conservatively, exactly as heap fields already do. There
is no use-after-free or double-free path.

### Checked downcast and dynamic type

There is no unchecked downcast. Three builtins inspect the
dynamic class (the target must be related to the static type —
subclass, same, or ancestor — else E102):

```yev
downcast::<Dog>(animal) -> Result<Dog, Animal>  // consumes;
    // Err returns the original value, ownership preserved
is_a::<Dog>(&animal) -> Bool                    // borrows
class_name(&animal) -> String                   // borrows,
    // dynamic class name
```

`is_a` is true for subclasses of the target and false for
siblings; `downcast` to an intermediate class works.

### Traits and interfaces

- `implements T` is satisfied by `impl T for Class`, by an
  impl inherited from an ancestor, or — for an abstract/sealed
  class — by declaring each trait method `abstract` with a
  matching signature and deferring to concrete subclasses,
  which implement them with `override`. A concrete subclass
  then satisfies trait bounds; the abstract class type itself
  also satisfies them (every concrete instance implements the
  methods).
- A trait implemented for an ancestor satisfies subclass trait
  bounds, and a trait method call dispatches dynamically to a
  subclass override.
- `interface` remains an alias form for `trait`.

### Properties

Computed properties (`get`/`set`) are virtual like methods:
inherited, overridable with `override`, `final`, `abstract`,
visibility-checked, and `super.prop` reads/writes the parent
implementation directly. Getter/setter types must agree across
the whole chain.

### Imports, tools, self-host

A parent class may live in an imported file; subclasses,
overrides and dispatch work across files (sealed subclasses
may not). `yevc fmt` prints plain and extended classes,
impl-block modifiers and `@derive` faithfully and
idempotently (docs/deepen9-fmt.md); `yevc doc` documents
parent/implements/members; `yevc inspect` counts `classes`;
the LSP reports class symbols (kind 5) with field/method/
property children and completes the new keywords/builtins.
AArch64 assembly emission works for dispatch programs through
the same YIR (no device execution claim).

The YEV-written self-host parser (`selfhost/parser.yev`)
parses the full inheritance syntax into a structured form
(`(extends Parent)`, `(implements T)`, `(member MODS NODE)`,
`(abstract-fn ...)`, field defaults). Since wave 5
(`docs/SELFHOST5_WAVE.md`) the self-hosted checker validates
inheritance semantics and the self-hosted compiler executes
inheritance programs with Stage-0-identical behaviour
(differential corpus `tests/selfhost5/`, byte-identical fixed
point preserved). Closure batch 32 track B
(`docs/closure32-b.md`) closed the remaining parity
surfaces: virtual properties, generic classes and extending
generic instantiations, `@derive` on extended classes,
`super(...)` chaining, imported parents, `init(...)`
initializers, pattern-matching downcast with sealed
exhaustiveness, by-value and async virtual methods,
virtual associated methods, the full RTTI set and the
stable ABI v1 `class_id` value (identical numbers,
including generic instances).

## Diagnostics

No new diagnostic codes. Frozen-code mapping: E001 invalid
character (e.g. naming `$vtable`), E002 syntax/form (multiple
parents, generic class, modifiers in trait impl), E101 unknown
or duplicate name (unknown/struct/enum/trait parent, field
shadowing/collisions), E102 type/inheritance rule (final,
abstract obligation, override, cycle, sealed cross-file,
container invariance, implicit/unrelated downcast, `super`
misuse), E104 visibility (private/protected access, override
narrowing), E201 moved value, E202 borrow conflict, E205
metaprogramming (unknown `@derive`, derive on abstract/sealed).

## Completeness criteria and classification

Declared criteria for this track, each covered by
`scripts/check_inheritance.py` (acceptance programs run native
with exact stdout; rejection programs assert exact code and
message fragment):

1. Multi-level (3+) inheritance; override dispatch through base
   value, `&Base`, `&mut Base`, and heterogeneous `List<Base>`.
2. `super` method/field/property/associated bypass.
3. Abstract instantiation rejected; abstract deferral across
   levels; sealed same-file accepted / cross-file rejected;
   final class/method/property enforced.
4. Field inheritance, defaults, root-to-leaf initialization
   order proven by side effects.
5. Upcast in all positions + LUB inference; container
   invariance; no implicit downcast.
6. Interface/trait + inheritance together, including abstract
   deferral and trait-method dispatch to overrides.
7. Visibility private/protected/pub, widening vs narrowing.
8. Override signature/receiver/async/by-value/associated rules;
   cycles, self-extension, wrong-kind parents, collisions.
9. Ownership/borrowing soundness around upcast and downcast.
10. Checked `downcast`/`is_a`/`class_name` dynamic-type rules.
11. Virtual/abstract/final properties.
12. Plain-class compatibility, including extending a plain class.
13. Imported parent across files.
14. Formatter/doc/inspect/AArch64-emit basics; self-host parser
    awareness + checker/compiler subset rejection (superseded
    by wave 5: checker validation + compiler execution, see
    `docs/SELFHOST5_WAVE.md`).
15. Outside-developer trial: `examples/inheritance.yev`
    (shapes + employees) compiles and runs native.

**Classification: complete by these declared criteria.**
Chapter 9 and the language overall remain **partial** in the
documents' full sense: 77 `std/` units, 0 of 31 spec chapters
and 0 engines/libraries complete in the full sense (28 chapters
partial, 3 documentary) — the counts do not change.

## Named gaps

- Generic classes, extending a generic class, `@derive` on
  extended/generic classes and `super(...)` chaining are
  implemented (closure stage 1, `docs/closure-langtools.md`)
  with self-host parity (closure batch 32 track B).
- Constructors/destructors in the specification's full sense
  (RAII `drop`); `init(...)` initializers (closure stage 4,
  desugaring to `fn new(...) -> Self`), associated
  constructors + `super(...)` + field defaults are the
  mechanism. The formatter preserves the written `init`
  form (closure batch 12), in classes and inherent impls.
- Container covariance is intentionally absent (invariance).
- No boxed trait-object type beyond class upcasting.
- Compile-time reflection sees inherited fields only when the
  whole chain is in the same file (existing reflection limit).
- Runtime reflection (closure stage 4 + batch 12):
  `is_a`/`downcast`, `class_name`/`class_parent_name`/
  `class_ancestors`, and RTTI over the dynamic class —
  `class_depth`, `class_is_abstract`/`class_is_final`/
  `class_is_sealed`, `class_fields`, `class_methods`,
  `class_traits`, `class_subclasses`, `class_metadata`.
  Pattern-matching downcast: `Dog(d)`, `Dog`,
  `Dog { breed, .. }` against a related class scrutinee
  (match/if-let/let-else/guard/or/nested/borrowed;
  sealed scrutinees are exhaustive when every direct
  subclass is covered). Self-host parity for the batch-12
  surface, including struct-pattern `let ... else`, landed
  in closure batch 32 track B.
- Covariant return types are allowed on overrides;
  abstract associated functions are virtual associated
  methods (closure batch 18), and async/by-value virtual
  dispatch is supported (closure batch 15) — all with
  self-host parity since closure batch 32 track B.
- Dispatch is class-id branching over the stable
  separately-compiled vtable ABI v1 below; there is no
  dynamic loading of class hierarchies at runtime.
- Multiple class inheritance: absent by design (spec chapter 9).

## Separately-compiled vtable ABI v1 (closure batch 28)

The object layout and dispatch identity are stable across
separate compilations, so a hierarchy compiled in one unit
dispatches correctly when linked with another:

- A class in a hierarchy stores its class id in slot 0
  (the hidden `$vtable` slot), followed by fields flattened
  root-to-leaf in declaration order. A parent layout is a
  prefix of every subclass layout.
- The class id is deterministic: FNV-1a 64-bit over
  `yev-class-v1\0<name>`, folded to a positive 63-bit
  integer, never 0 (0 marks a standalone class). It does
  not depend on declaration or import order. Two classes
  in one program whose ids collide are rejected (E102).
  `class_id(x)` returns the dynamic class's id.
- A `dyn Trait` box is `[value, method slots...]` with
  method slots in the trait's declaration order (self
  methods only), each slot a function pointer taking the
  concrete value as its first argument.
- Virtual dispatch compares slot 0 against the stable ids
  of the concrete subclasses; because the ids are stable,
  the comparison table compiled in one unit matches objects
  constructed in another. The YEV-written compiler keeps an
  internal type index in slot 0 for its own dispatch
  comparisons and returns the stable id from `class_id`
  through a per-dynamic-class mapping, so the observable
  value is identical; linking objects between the two
  compilers (different runtimes) is not a supported
  surface.
