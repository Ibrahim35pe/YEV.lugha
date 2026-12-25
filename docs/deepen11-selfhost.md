# YEV deepening wave 11, track 3 — self-host completion: derive, annotations, macros, reflection, imports, numeric family, new runtime builtins

Date: 2026-12-25. Scope: **execution in the YEV-written
parser/checker/compiler** of the remaining self-host surface
named by the wave-10 document — `@derive(Debug, Eq, Clone,
Default)`, annotations (`@deprecated`, `@allow(deprecated)`,
`@must_use`), macros with hygiene, compile-time reflection
(`field_names!`, `field_count!`, `has_field!`,
`variant_names!`, `variant_count!`, `type_name!`), imports in
the self compiler including cross-file derive/annotations,
and the numeric family (`Float`, `Float32`, `Int8`, `Int16`,
`Int32`, `Byte`, `UInt16`, `UInt32`, `UInt64`, `Char`) —
plus self-host parity for the new runtime builtins being
added in parallel (`udp_*`, `tcp_set_timeout`,
`udp_set_timeout`, `rename_file`, `fsync_file`, `fsync_dir`,
`file_try_lock`, `file_unlock`).

Generic classes, extending generics, `@derive` on extended
classes, `super(...)` chaining, YAML/Markdown/Template and
the docs/examples track were blocked for this track and were
not attempted. Plain `@derive` on a non-extended
struct/enum/class is implemented.

**Classification: partial.** The self-host component is not
complete in the documents' full sense, and no spec chapter
is claimed complete; the count stays 0/31. The wave-11
surface above is implemented and differentially tested as
described below, but the remaining-requirements enumeration
at the end of this document still has closable-here items
(chiefly `pkg:` import resolution in the self compiler,
checker gradual-typing/imported-body gaps, AArch64 emission
from the self compiler, and broader differential corpora),
so "complete" would be an overclaim.

## Declared completion criteria

1. Derive/annotations/macros/reflection execute in all
   three self tools with Stage 0 behavior: generated
   `debug`/`eq`/`clone`/`default` for plain struct/enum/
   class, deprecated/must-use enforcement with E205
   (free/generic/method/associated/const/property, declaring
   owner for inherited methods, `@allow(deprecated)` and
   self-recursion exemptions, discarded-result detection
   including `defer`), hygienic macro expansion (template-
   bound `let`/`var`/pattern/closure/`for`/select/label
   names renamed, arguments substituted parenthesized,
   depth cap 64), and the six reflection forms with
   same-file visibility.
2. Imports in the self compiler: relative imports inlined
   once per file (diamond deduplication, cycle and
   unreadable-import E101), each file meta-expanded
   separately so cross-file derive impls and
   deprecated/must-use metadata cross files while macros
   and reflection stay same-file, matching Stage 0.
3. Numeric family executes with Stage 0 behavior: suffixed
   literals (decimal/hex/binary/octal, underscores, signed
   minima written directly), checked arithmetic at every
   width, conversions (`toInt8` … `toChar`) with
   truncation/range/surrogate rules, `wrapping_*` /
   `saturating_*` / `checked_*` methods, `abs`/`min`/`max`,
   float classification, `Type::MAX`/`MIN`/`MIN_POSITIVE`/
   `EPSILON`/`INFINITY`/`NEG_INFINITY`/`NAN` (including
   alias owners `Int64`/`UInt8`/`Float64`), exact Stage 0
   float formatting, range patterns and `for` over integer
   types, printing/`to_string`/f-string/list-`contains`
   for every scalar type, and E001/E101/E102 rejection
   parity for the invalid forms in the corpus.
4. New runtime builtins have the exact assigned signatures
   in checker and compiler, runtime symbols follow the
   `yev_rt_<name>` convention, and the self-compiled
   programs exercise UDP bind/connect/send/recv/peer/local
   port/close, timeouts, rename, fsync and file locking.
5. Differential corpus, regressions and fixed point:
   `scripts/check_deepen11_selfhost.py` runs valid programs
   byte-identical (stdout/stderr/exit) to Stage 0 through
   parser, checker, compiler and linker, invalid programs
   rejected by Stage 0, the self checker with the frozen
   E-code, and the self compiler; named divergences and
   self-only builtin cases are asserted as such, not hidden;
   and the byte-identical self-host fixed point with a
   gen-2 compiler compiling and running a
   derive+macro+reflection+annotation+numeric program.
   Stale subset cases in the wave-8/9/10 scripts that this
   wave makes valid are converted to valid cases and named.

## Design

A shared YEV-written token preprocessor (copied into
`parser.yev`, `checker.yev` and `compiler.yev`, because
each tool is standalone and the fixed point is single-file)
mirrors Stage 0's parser expansion: it tokenizes preserving
raw text and line/col, validates and strips annotations,
records macros and struct/enum/class fields/variants,
generates derive `impl` source, emits annotation metadata
as synthetic `__yev_meta...` string constants (deferred to
top level so annotated methods stay valid), expands macro
and reflection invocations (including inside f-strings)
with hygiene, and — compiler only — inlines relative
imports after expanding each file separately. Files with no
meta constructs pass through byte-identical; the
needs-expansion scan is byte-compare only (no per-token
slices), which matters for self-compilation memory.

A shared numeric helper (also copied into all three tools)
decodes literals exactly: canonical scalar types and
aliases, radix/decimal/float/char/byte literals with suffix
and range validation, signed-minimum magnitudes, and
correctly-rounded decimal-to-binary float conversion
(base-2^16 big integers, subnormals, ties-to-even) without
using `Float` in the compiler source. Representation is
one 8-byte slot: signed integers sign-extended, unsigned
and `Char` zero-extended, `Float` as binary64 bits,
`Float32` as binary32 bits in the low half.

The compiler gained scalar type ids, checked
arithmetic/comparison/bitwise/shift codegen per width,
conversion codegen (including UInt64↔float high-bit
rounding and float→integer truncation bounds), scalar
builtin methods, associated constants, scalar
printing/`to_string`/f-string/list-`contains`, generalized
range patterns and `for`, annotation enforcement with
discarded-result tracking, and runtime assembly for
unsigned/float/Char printing, exact float formatting,
fmod, float list-contains, conversion-overflow panic, and
the new UDP/timeout/file builtins.

Self-compilation memory: the Stage 0-built compiler has a
1 GiB allocator arena, and the enlarged compiler source
initially OOMed compiling itself. The fix is streaming
output: when an output path is given, `compile_program`
flushes assembly parts to the file as it goes and
`compile_fn` appends its parts directly instead of
materializing and joining the whole program text; the
runtime assembly text is chunked into large literals
instead of one `parts.push` per line; the meta
needs-expansion scan allocates nothing per token. Output
bytes are unchanged (the fixed point below is
byte-identical, and the wave-8/9/10 corpora still pass).

## Verification (2026-12-25)

- `scripts/check_deepen11_selfhost.py`: **190/190 checks
  passed**, including the fixed point: gen-1 (Stage
  0-built self compiler) compiles `selfhost/compiler.yev`,
  gen-2 links, gen-2 recompiles it **byte-identical
  (4,510,841 bytes)**, and gen-2 compiles and runs the
  wave-11 program (`Reading { raw: 0, ratio: 0 }`, `2`,
  `42`, `44`, `4`, `a`, `b`).
- Regressions with `SKIP_FIXED_POINT=1`:
  wave 8 **476/476**, wave 9 **428/428**, wave 10
  **279/279**. Stale subset cases converted to valid:
  wave 10 float/derive/macro/reflection/import, wave 8
  float-async, wave 9 float.
- `cargo test`: **78/78 passed**.
- `tests/meta/valid/01`–`07` check and run byte-identical
  to Stage 0 through the self checker/compiler;
  `tests/meta/invalid/01`–`12` reject in both, E205 where
  Stage 0 gives E205.

## Divergences and unverified semantics

- **Char range patterns and Char `for`** are required by
  the task and the numeric documentation, and the self
  tools implement them (`'a'..='c'` pattern and loop run
  correctly). Stage 0 in this tree rejects both (E002 for
  the pattern, E102 for the loop). The wave-11 script
  asserts these as named divergences, not parity. If
  Stage 0 gains them, the cases convert to ordinary valid
  differential cases.
- **Bitwise compound assignment** (`<<=`, `>>=`, `&=`,
  `|=`, `^=`) is rejected by Stage 0 (E002) and now also
  rejected by all three self tools; `+= -= *= /= %=` work
  as before.
- **New runtime builtins are self-only verified.** The
  parallel Stage 0 implementation was not present in this
  tree, so signatures are exact as assigned but semantics
  are inferred from Stage 0 TCP/file conventions:
  `udp_bind` returns fd or -1 (port 0 = ephemeral),
  host must be `localhost` or strict dotted IPv4,
  send/recv are single datagrams up to 4096 bytes, recv
  records the peer for `udp_peer_host`/`udp_peer_port`
  (empty/-1 before any recv), timeouts set both receive
  and send socket timeouts in milliseconds (negative
  rejected, zero = no timeout), `file_try_lock` opens/
  creates and takes a nonblocking exclusive flock
  returning a handle or -1, `file_unlock` unlocks and
  closes. These need differential testing once the
  parallel track merges.
- **`udp_send_to` in this sandbox**: unconnected
  `sendto` to loopback returns EPERM here (Python sockets
  too); connected UDP send/recv works and is asserted.
  The script accepts either the real sendto success path
  or the named sandbox-blocked path.

## Remaining requirements

### (a) Closable here, not done

- `pkg:` import resolution in the self compiler (path
  dependencies/workspaces/lock pins/registry/vendor);
  currently left for the existing subset diagnostic.
  Checker treats `pkg:` imports gradually.
- Checker gradual-typing gaps from earlier waves and
  rechecking imported bodies (cross-file derive/annotation
  use from the main file works; imported bodies are
  registered, not rechecked).
- AArch64 emission from the self compiler.
- Broader differential corpora: every numeric boundary at
  every width, float-formatting corpus, derive unsupported
  shapes, annotation/must-use in more positions, macro
  hygiene shapes, reflection inheritance/generics, import
  transitive/diamond/cycle cases beyond the script, and
  parenthesized/macro place assignment.
- Smaller generator/property approximations carried from
  earlier waves.
- Differential testing of the new runtime builtins
  against the parallel Stage 0 implementation after merge
  (semantics above are inferred until then).

### (b) Externally blocked / not attempted

- Generic classes, extending generics, `@derive` on
  extended classes, `super(...)` chaining.
- YAML/Markdown/Template; docs/examples track.
- iOS self-host execution; real hardware adapters; public
  hosted registry; AArch64 execution proof on this
  machine.
- Unconnected UDP `sendto` success proof in this sandbox
  (EPERM; connected UDP is proven).
