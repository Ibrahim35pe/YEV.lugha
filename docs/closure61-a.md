# Closure batch 61 track A — language/compiler quality

Audit of string slicing, debug rendering, diagnostics and
the formatter, with every candidate reproduced against the
base compiler (d26c812) before fixing. Additions only; no
new std units; no push, no app.

## Defects found and fixed

1. **`String.slice` manufactured invalid UTF-8**
   (runtime, all three). The guide says strings are UTF-8,
   but slice took arbitrary byte bounds:
   `"héllo".slice(0, 2)` printed the raw bytes `h\xc3`.
   A bound inside a multi-byte character now traps with
   "string slice is not on a UTF-8 character boundary",
   like an out-of-range bound; bounds on character
   boundaries keep their exact byte meaning, so existing
   correct programs are unchanged. Out-of-range `slice`
   and `byte_at` also reported "list index out of bounds";
   they now report "string index out of bounds".
2. **Debug rendering printed String/Char content raw**
   (parser derive + YIR `debug_render` + runtime).
   `@derive(Debug)` rendered a string field unquoted and
   unescaped (`s: a"b` then a literal newline), so an
   empty string was indistinguishable from a missing
   field and a quote/comma/newline broke the rendering;
   `debug_render` quoted strings but still printed
   quote/backslash/newline raw inside them, and a `Char`
   rendered as the bare character. Both paths now render
   quoted and escaped — `"a\"b\nc"`, `'\n'`, `'\''`,
   control bytes as `\u{XX}` — through one shared runtime
   escape (`yev_rt_string_escape_debug`, all three
   runtimes); the derive renders String/Char fields
   through `debug_render`, so nested
   Option/Result/list/tuple payloads match too.
   Stale expectations in `scripts/check_closure57_a.py`
   (unquoted derive output) were updated; no other
   existing check changed.
3. **An out-of-range literal gained the internal default
   suffix** (parser). `9223372036854775808` was reported
   as `` `9223372036854775808i64` ``, although the user
   wrote no suffix. The diagnostic (expression and
   pattern forms) now shows the literal as written; an
   explicit suffix (`128i8`) still shows.
4. **The formatter was not idempotent after a multi-line
   trailing block comment** (fmt). A statement ending
   with `/* multi` … `line */` gained an invented blank
   line after it on the second format, because the
   previous-end tracking stopped at the statement's own
   end line. `take_trailing` now returns the last taken
   comment's end line and block formatting advances past
   it.
5. **`@derive(Serialize)`/`Deserialize` without the
   std/data import leaked generated names** (checker).
   The errors were bare "unknown type `Json`" /
   "unknown type `DataSchema`" with no hint where they
   come from. The diagnostic now names `std/data.yev`
   and that the derive needs it imported.

## Audited, not defects

- Match exhaustiveness (enum/Bool/guarded), or-pattern
  binding consistency, trait bounds/default/missing/extra
  methods, duplicate definitions, unknown-field/name
  suggestions, named/default arguments, overloads,
  `?`/`??`, f-strings (nested, escaped braces), defer
  order, contracts, `pure`, generics inference, derive
  over heap/generic payloads, channel close/recv, lint
  unused/unreachable, and formatter round-trip with
  execution over 38 constructs — all behaved as
  documented.

## Limits / remainders

- `String.upper`/`lower`/`trim` stay ASCII-only
  (`"straße".upper()` keeps `ß`); full case folding and
  Unicode trimming are the catalogued `std/text`
  operations, and changing the builtins would change
  existing programs' output.
- Float `to_string` stays `%g`-style lossy
  (`1.0/3.0` → `0.333333`); no round-trip guarantee is
  documented for it.
- Deep recursion with large frames can still exhaust the
  8 MiB stack before the 60000 call-depth guard (a
  tail-recursive function segfaulted at depth 60000
  where a small-frame one traps cleanly): the guard
  counts calls, not stack bytes, and the counter is
  shared across threads. A sound fix needs a per-thread
  stack-floor check in all three runtimes; named here
  rather than half-done.
- `@derive(Ord)`/`Hash` still do not exist (clean E205
  naming the supported derives); generic type aliases
  (`type Box<T> = List<T>`) and `for (a, b) in …`
  destructuring are still parse errors.
- Self-host parity remainder: the self-hosted compiler
  does not yet implement the slice boundary trap, debug
  escaping, the literal-diagnostic fix, the formatter
  trailing-comment fix, or the derive import hint (on
  top of the closure60-a parity list).

## Verification

- `scripts/check_closure61_a.py`: structural checks plus
  a probe (slice on character boundaries, derive Debug
  and `debug_render` quoting/escaping incl. nested,
  Char, control bytes and UTF-8 passthrough) built and
  run plain and `--opt` with identical exact output, YIR
  and x86-64/AArch64 emission, formatter round-trip
  (probe and the trailing multi-line comment case,
  idempotent, formatted form runs identically), 5 runtime
  trap cases, 4 diagnostic cases and clean cases asserted
  with no internal name leaking. Example:
  `examples/closure61_a.yev`.
- `scripts/check_closure57_a.py` passes with the updated
  derive expectations above.
- `cargo fmt`, clippy and `cargo test --release` are
  recorded in the batch report.
