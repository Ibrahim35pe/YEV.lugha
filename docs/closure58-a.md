# Closure batch 58 track A — language/compiler quality

Audit of annotations, type inference, function values,
trait-method annotations and tagged equality, with every
candidate reproduced against the base compiler (9c79b0f)
before fixing. Additions only; no new std units; no push,
no app.

## Defects found and fixed

1. **Annotations on a local function were a parse error**
   (parser/formatter; the remainder carried since
   closure56-a). `@must_use fn`, `@deprecated("…") fn` and
   `@allow(deprecated) fn` inside a block failed with
   "expected expression, found `@`", although the same
   annotations work on top-level functions and methods.
   They now parse, enforce (per overload; a deprecated
   local is usable inside an `@allow(deprecated)` local),
   and round-trip through the formatter — which initially
   dropped them silently. An annotation before anything
   else in a block is a clean E205 naming the rule, and
   `@derive`/unknown annotations on a local get the same
   diagnostics as on a top-level function.
2. **Sibling type inference was missing** (checker/YIR).
   Expected-type propagation covered arguments, returns,
   fields and later match arms / list elements, but
   `x == Option::None`, `xs == []` (either order),
   `if c { Option::None } else { Option::Some(1) }`
   (either order), a first match arm or list element of
   `Option::None`/`[]`, nested forms, and
   `Option::None ?? 7` all drew "cannot infer …; annotate
   the type", plus a leaked secondary `unknown name
   $coalesce`. The checker now passes the sibling's type
   as the expected type for exactly the hint-needing
   forms (`Option::None`, `Result::Ok`/`Err`, empty list,
   and compounds containing them), YIR mirrors it for
   if/match/equality (a String payload otherwise printed
   as a pointer integer), and internal `$…` names never
   leak in diagnostics.
3. **A function name was not a value without an expected
   `fn` type** (checker/YIR). `let f = inc;` drew
   "unknown name `inc`" (leaking `$local$0$inc` for a
   local function), although `apply(inc, x)`, a list of
   function names under an annotation, and an annotated
   binding all worked. A single non-generic declaration
   now fixes the type in both checker and lowering;
   overloaded and generic names get that diagnostic by
   name instead of "unknown name".
4. **`@must_use`/`@deprecated` on a trait method governed
   only `dyn`/bound dispatch** (checker). A concrete call
   whose implementation carried no annotation could
   discard the result or use a deprecated method freely,
   for required and default methods alike. Concrete
   calls now enforce the trait declaration's annotation;
   when the implementation is also annotated, its own
   record is the one reported (no double diagnostic).
5. **`Option<String>` equality segfaulted** (YIR).
   `tagged_eq` compared payloads when only the left tag
   matched, so `Some("x") == None` string-compared
   None's empty payload slot; `Ok(..) == Err(..)` had the
   same shape. Payloads now compare only when the tags
   are equal.

## Audited, not defects

- Evaluation order: plain and named arguments (parameter
  order), binary operands, index/field compound
  assignment (place evaluated once), short-circuit and
  coalesce laziness.
- Closure capture per loop iteration; move/borrow
  checking (moves in loops/branches, mutate-while-
  borrowed, returning a borrow); match exhaustiveness,
  range/or/tuple/at patterns; operator precedence and
  comparison chaining diagnostics; literal forms,
  escapes, ranges; generic bounds; `dyn` dispatch;
  extension methods on primitives; operator overloads
  (`<` alone does not derive `<=`/`>` — each is its own
  method, as documented); defer capture timing;
  generator early return; variadic/spread restrictions
  (clean E205); default-parameter constant rule (E205).

## Limits / remainders

- `Result::Ok(1) == Result::Err("e")` still needs an
  annotation: neither side fixes both type parameters.
- `for ch in "…"` still iterates UTF-8 bytes as `Int`;
  changing the element type to `Char` would break
  existing programs, so it is named here rather than
  changed under additions-only.
- Assigning through a `&mut Int`/`&mut String` parameter
  (`x += 1`, `s += "!"`) is still rejected as assigning
  to an immutable binding; a scalar borrow is a copy by
  design (guide ch. 5), and `&mut` list/struct mutation
  through methods/fields works.
- Method values (`let f = p.get;`) are still not
  supported; the diagnostic names the missing field.
- Self-host parity remainder: the self-hosted compiler
  does not yet implement local-function annotations,
  sibling inference, bare function-name values, or
  trait-annotation enforcement on concrete calls.

## Verification

- `scripts/check_closure58_a.py`: structural checks plus
  a probe (annotated locals incl. forward/sibling calls,
  per-overload `@must_use`, `@allow(deprecated)`;
  sibling inference for Int/String payloads in
  equality/if/match/list/coalesce; cross-variant
  Option/Result equality; function-name values;
  trait-annotation concrete calls) built and run plain
  and `--opt` with identical exact output, YIR and
  x86-64/AArch64 emission, formatter round-trip
  (annotations kept, idempotent, formatted form runs
  identically), and 11 diagnostic cases asserted with no
  internal name leaking. Example:
  `examples/closure58_a.yev`.
- Relevant existing checks and `cargo fmt` results are
  recorded in the batch report.
