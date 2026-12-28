# Closure batch 50 track A — language/compiler quality

Audit of diagnostics, type checker, YIR/codegen (x86-64 +
AArch64 emission) and std-facing language features, centred
on the wide numeric types (`Int128`/`UInt128`/`Float16`)
that were added after the scalar family and missed many of
its registries and lowerings. Every candidate was reproduced
against the base compiler (2e0812f) before fixing.
Additions only; no new std units; no push.

## Defects found and fixed

1. **Checked conversions from 128 bits silently wrapped**
   (YIR). `toInt(2^64i128)` was `0`, `toByte(2^64 + 5)` was
   `5`, `toUInt64(-1i128)` was `u64::MAX`,
   `toChar(2^64 + 65)` was `'A'`. A signed target now needs
   the high word to be the sign extension of the low word
   (from `UInt128`, high word zero and low word in signed
   range); an unsigned/`Char` target needs a zero high word,
   then the existing checked `Convert` range-checks the low
   word (including the Char surrogate gap). All trap with
   `conversion overflow`, plain and `--opt`.
2. **`toFloat(-1i128)` was `0.0`; `toFloat16(2^70)` was `0`**
   (YIR). The Float path computed `hi_signed * 2^64 +
   lo_unsigned` in Float, cancelling catastrophically for
   negatives; the Float16 path converted only the low word.
   Conversion now goes through the magnitude as `UInt128`
   with the sign applied after, and Float16/Float32 narrow
   from that Float value.
3. **Numeric methods on wide types were broken** (YIR).
   `wrapping_*`/`saturating_*`/`checked_*`/`abs`/`min`/`max`
   on `Int128`/`UInt128` emitted scalar ops on the box
   pointer and failed to assemble (`cmp rax, <i128::MAX>`);
   on `Float16`, `abs()` panicked the compiler and
   `is_nan()` compared bit patterns (false for NaN). Both
   now have real lowerings with scalar-method semantics
   (checked division/reminder return `None` on zero and on
   `MIN / -1`, `abs(MIN)` panics, NaN ignored by min/max).
   A surrounding operator also mis-compiled —
   `a.wrapping_add(0i128) == a` was `false` — because
   `guess_ty` had no wide owner and the comparison fell
   through to a pointer compare.
4. **`Float16::MAX` did not exist** (checker/YIR). The full
   associated-constant set (`MAX`, `MIN`, `MIN_POSITIVE`,
   `EPSILON`, `INFINITY`, `NEG_INFINITY`, `NAN`) now matches
   `Float`/`Float32`.
5. **Match patterns on 128-bit scrutinees never matched**
   (parser/checker/YIR/fmt). Literal and range patterns
   compared the box pointer against the bound; a `UInt128`
   bound above `i128::MAX` was rejected as out of range
   (it is now stored as its bit pattern and keyed as `u128`
   in the parser, checker, formatter and lowering); a
   full-cover `Int128` match was reported non-exhaustive
   because interval coverage computed `end + 1` at
   `i128::MAX`. `UInt128` exhaustiveness uses an
   order-preserving sign-bit-flip key space, so
   `0u128..=u128::MAX` is exhaustive and
   `0u128..=i128::MAX` correctly is not.
6. **`for i in 1i128..=4i128` failed to assemble** (YIR).
   Range-loop compare/increment now run in 128 bits,
   including the inclusive top (`MAX-1..=MAX` iterates
   twice, no overflow increment).
7. **`@derive(Debug, Eq, Clone, Default)` broke on wide
   fields** (parser). Generated code called nonexistent
   `eq`/`debug`/`clone`/`default` on `Int128`/`UInt128`/
   `Float16`. Wide types are primitive for derive purposes;
   `Int128`/`UInt128` clone as a fresh box (`value + 0`),
   `Option`/`Result`/enum payloads clone their inner value
   instead of storing the `&T` binding.
8. **Wide types missing from registries** (checker/YIR/LSP).
   `struct Int128 {}` and `fn toInt128(...)` were accepted
   (the user function silently shadowed by the builtin);
   user `impl Int128` methods were unreachable (unknown
   type, then no dispatch owner); builtin-method collision
   checks did not cover wide owners. Reserved types,
   builtin functions, impl owners, collision list, self-type
   validation, `type_owner_name`, YIR dispatch/guess owners,
   checker guess types and LSP completion lists now include
   `Int128`/`UInt128`/`Float16` and their conversions.
9. **`--opt` miscompiled wide subtraction** (optimizer).
   A plain `Int` constant reused as a `UInt64` word (the
   low word of an `Int128` literal) was folded by its
   signed value, so `0i128 - 18446744073709551611i128`
   printed `5` under `--opt`. Constant folding now
   reinterprets the bit pattern at the operand type's width
   and signedness (`const_value_for`), in binary, wrapping,
   overflow and conversion folding.
10. **F-string holes with brace literals/comments died**
    (lexer/fmt). `f"{'}'}"`, `f"{'"'}"`, `f"{'\u{7d}'}"`,
    `f"{b'}'}"` and `f"{x /* } */}"` were "unterminated
    interpolated string": the hole scanner tracked only
    strings. It now also skips character/byte literals and
    block/line comments; the formatter's comment scanner
    likewise skips character literals of any escape form.

## Audited, not defects / kept semantics

- `Int128` <-> `UInt128` and negative-float -> `UInt128`
  conversions wrap modulo 2^128 (established by
  closure26/28/29 tests); unchanged.
- Float literal/range patterns (`1.5f16`, `1.5f32`, `1.5`)
  are rejected by design with a named diagnostic.
- `@derive(Default)` on a `Result<...>` field and enum
  derive with a `String` payload are rejected for every
  type, wide or not; unchanged.
- `@derive(Serialize/Deserialize)` on wide fields still
  needs the std data functions and has no lossless
  `Int128` JSON form; not changed here (std-facing design,
  not a silent miscompile: it fails with named errors).
- Self-host parity: the self-host compiler still truncates
  `toInt(Int128::MAX)` to `-1` where Stage 0 now traps
  (checked conversion, item 1), and does not yet know the
  wide numeric methods / `Float16` associated constants.
  `scripts/check_closure26_a.py`'s differential case now
  converts an in-range value; the parity gap is a declared
  remainder, not hidden.
- Option/List/tuple equality, `to_string`, f-string
  rendering, compound assignment and generic use of wide
  values already worked and are covered by the probe.

## Verification

- `scripts/check_closure50_a.py`: structural checks plus a
  behavioural probe (conversions, all numeric methods,
  Float16 constants, match/for/derive/impl, f-string holes)
  built and run in plain and `--opt` modes with identical
  output, x86-64/AArch64/YIR emission, 9 panic cases in
  both modes, 6 diagnostic cases, formatter round-trip.
- `check_closure50_a.py`: 266 checks, PASS (plain and
  `--opt` output identical; AArch64 emission checked, not
  executed on AArch64 hardware).
- Regression: `check_closure49_a.py` PASS,
  `check_closure26_a.py` 35/35 (wide differential, with the
  in-range conversion noted above).
- `cargo test --release`: 153 passed, 0 failed.
  `cargo fmt --check` clean. Fresh `cargo build --release`
  yevc used throughout (stale-yevc gate).
