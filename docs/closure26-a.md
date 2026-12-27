# Closure batch 26 track A — stage 6/5 tails

Base `3bd8f89` (closure batch 25 merged), branch
`closure26-a`, worktree `~/workspace/yev-wt26a`, backup
bundle `~/workspace/backups-2026-12-27-yev26a/yev-3bd8f89.bundle`.
Additions only, no new std units (118), no push. Blocked
tracks untouched (`yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media`). Phone/device proof last.
Counters unchanged: 5 libraries complete in full here, 30
complete except deferred device proof, chapters 0/31, no
stage 1–13 fully closed.

## Remaining before

Stage 6, after batch 25 closed the main bodies of its 2
named remainders, still had named tails: SQLite lock waits
never blocked (contended commit/checkpoint failed fast, no
busy-timeout retry); a YEV reader handle registered no read
mark; AES S-box table lookups and bit-serial GHASH were not
constant-time; big-endian `-shm` was rebuilt rather than
maintained; AArch64 fd builtins assemble-verified only;
codegen/hardware constant-time out of reach here; Ed448
TLS 1.3-only `[declared]`.

Stage 5, after batch 25 track C, still had named tails:
`Int128`/`UInt128`/`Float16` absent from the self-host
tools; RAII destructors (`fn drop`) rejected by
checker/compiler; compiler `impl List`/std-core subset;
Array length through variables and Array equality unchecked;
associated types on generic owners unproven; `dyn Trait`
wrapper copyable where Stage 0 is move-only, generic
traits/methods and `Self` signatures E205; rich-import
visibility missing closure-parameter shadowing; compiler
accepting an unknown function in a never-instantiated
generic template; imported syntax errors at merged-program
position; lazy-field Serialize/Deserialize broken in Stage 0
itself and exposing the cache name in self-host.

## What was implemented

### Stage 6 — SQLite (`std/sqlite_write.yev`)

- **Busy timeout**: `sqlitew_set_busy_timeout(db, ms)` /
  `sqlitew_busy_timeout(db)` (default 0 = fail fast, as
  SQLite; negative refused by name). The `-shm` write,
  checkpoint and recover lock acquisitions now retry every
  1 ms until the deadline instead of refusing immediately.
- **WAL reader registration**:
  `sqlitew_wal_reader_register(db)` and
  `sqlitew_wal_reader_register_path(path, busy_ms)` claim a
  reader slot (2..5) by proving exclusivity then downgrading
  to the shared slot lock (fcntl replaces the lock type),
  hold the dead-man's-switch shared, and publish the read
  mark (`mx_frame`) at `96 + slot*4`.
  `sqlitew_wal_reader_release` closes the fd; the stale mark
  remains, as SQLite's does. POSIX locks are per-process:
  while registered, the same process must not open `-shm`
  by path (writer close would drop the reader locks) — write
  from another process or release first. Slot 1 (the
  empty-snapshot slot) is not claimed; four concurrent YEV
  readers is the limit of this surface.
- Verified beside live Python sqlite3: a foreign write lock
  held ~400 ms refuses a 0 ms insert by name and a 5000 ms
  insert waits and commits; while a YEV reader holds its
  mark, a foreign `wal_checkpoint(truncate)` (busy_timeout
  0) reports busy and succeeds after release; integrity
  check passes. (`examples/closure26_a_sqlite.yev`.)

### Stage 6 — AES/GHASH constant-time (`std/crypto.yev`)

Source-level, same scope as closure25-b (codegen/hardware
audit remains out of reach here):

- AES SubBytes/InvSubBytes and key expansion no longer index
  a table by secret state: `crypto_aes_sbox_byte` /
  `crypto_aes_inv_sbox_byte` compute the GF(2^8) inverse by
  fixed 8-step exponentiation with mask-selected multiplies
  and branchless zero handling, then the FIPS 197 affine
  transform (inverse affine rotations 1/3/6, constant
  `0x05`, verified for all 256 values against an oracle).
- `crypto_gf_xtime`/`crypto_gf_mul` are branchless
  (mask-selected reduction/accumulation).
- GHASH multiplication is fixed 128×16 work with
  mask-selected accumulation and reduction
  (`225 & (0 - lsb)`).
- FIPS 197 AES-128 vector and SP 800-38D AES-128-GCM test
  case 2 (zero key/IV/block) match byte-for-byte; decrypt
  round-trips. The public table constructors remain for
  compatibility but no secret path indexes them.

### Stage 5 — self-host langtools (shared fragment, all 3 tools)

- **Wide numerics**: `Int128`/`UInt128`/`Float16` desugar to
  generated `YevWideI128`/`YevWideU128` (four 32-bit limbs)
  and `YevWideF16 { v: Float }` with round-to-nearest-even
  half rounding after every operation. Suffixed literals
  (decimal/`0x`/`0b`/`0o`, underscores), `Int128::MAX/MIN`,
  `UInt128::MAX/MIN`, arithmetic/bitwise/shift/comparison/
  compound assignment, overflow/div-by-zero/shift panics
  with Stage 0 messages, decimal printing via
  `println`/`print`/`eprintln`/`to_string` routing, and
  `toInt128`/`toUInt128`/`toFloat16`/`toInt`/`toFloat`
  conversions. Differential vs Stage 0 including
  `MAX-1`, `MAX/3`, `MAX%7`, negation, shifts, fields,
  lists, function returns.
- **RAII destructors**: `fn drop` desugars to scope-exit
  drop calls in reverse declaration order, before `return`,
  before reassignment, and before `break`/`continue`;
  moved values (return/assignment/call argument/list
  element/field) drop at the receiver; `List`/`Array`/
  `Option`/containing-struct/enum payloads drop recursively
  (own destructor first, then fields). Explicit `.drop()`
  is E102 as in Stage 0. Note: Stage 0 itself leaks the
  destructor on `break`/`continue` iterations (probed);
  the self-host tools drop correctly — a named Stage 0
  defect, not replicated. Temporary values
  (`println(make().n)`) are not yet dropped by the
  self-host desugar.
- **Generic impl owners**: `impl Box<T>` and
  `impl Trait for Box<T>` strip owner type arguments;
  associated types on a generic owner become an inherent
  impl with associated references substituted, so direct
  method calls work. Using such an impl through a generic
  trait bound (`fn f<T: Iter>`) remains a named tail.
- **Array**: variable-length mismatch in initializer,
  assignment and call argument, and Array equality, are
  E102 as in Stage 0 (literal lengths already were).
- **`dyn Trait` move-only**: use after move of a
  `dyn`-annotated binding is E201 as in Stage 0.
- **Rich-import visibility**: closure parameters shadow
  unselected imported names; an unselected name actually
  called inside a closure is still E101.
- **Unknown generic**: an unknown free function inside a
  never-instantiated generic template is E101 in the
  compiler too (capitalised constructors exempt).
- **Lazy Serialize/Deserialize**: Stage 0 no longer puts
  the `$lazy$` cache in the schema, encoded form or
  accepted input, and reconstructs it empty so the
  initializer reruns; self-host derive generation likewise
  skips `__yev_lazy_*` in encode/schema/allowed-fields/
  decode and resets the cache to `[]`. Encoded form is
  `{"name":"y"}` in both, and the lazy value recomputes
  after decode.

### Stage 0 wide defects fixed (`src/yir.rs`, `src/checker.rs`)

Found by the differential probes, fixed rather than
replicated: `toInt128(7) + 1i128` fell through to a checked
pointer add and the assembler rejected the emitted
`Int128::MAX` comparison (conversion return types missing
from `guess_ty`); `Int128::MAX` segfaulted (truncated
`ConstInt` instead of boxed `[lo, hi]`); `UInt128::MAX`
printed the Int128 max (carried now as the all-ones bit
pattern); `Int128::MAX == x` was pointer equality
(associated constants now guess their type).
`toInt128(0.0 - 2.9)` in Stage 0 still produces
`18446744073709551614`; the self-host tools produce the
correct `-2`. Named Stage 0 defect, left for a Stage 0
track.

## Remaining after

Stage 6 closable-here named tails: **zero**, except the
reader-slot limit above (slot 1 not claimed; four YEV
readers). Still not closable here / declared / deferred:
codegen/hardware constant-time; AArch64 fd builtins
device-run (phone proof last); big-endian `-shm` rebuilt
when no reader is active — a live foreign connection on
this machine is native-endian, so a big-endian index can
only be stale foreign-file state and rebuild is the correct
action; Ed448 TLS 1.3-only `[declared]`.

Stage 5 named tails remaining: compiler `impl List` /
std-core subset (trait impls for builtin generic owners);
`dyn` generic traits, generic methods and `Self`-returning
methods (E205), `dyn` + associated types; associated-type
trait bounds on generic owners, trait inheritance with
associated types; drop temporaries and conditional-move /
shadowing precision in the drop and dyn move analyses;
Array checks in untyped/complex positions and non-direct
printing, imported `Array` shadowing; rich-visibility
scoped-shadowing precision (file-wide shadow list);
compiler imported-syntax exact line/column (file is named,
position is merged-program); wide numerics in
generic/derive/reflection contexts and duplicate generated
support when several imported files use wide types;
float-to-wide beyond `Int` magnitude. Stage 0 defects
named above (break/continue drop leak,
`toInt128(negative float)`).

## Verification

Sequential, memory-aware; self-host tools rebuilt with
Stage 0 into `target/wt26a/tools` after each batch of
edits. `scripts/check_closure26_a.py` — 32/32 (wide
differential, drop differential + break self-host assert,
generic impl/assoc, Array/dyn/rich/unknown rejects, lazy
serialize differential, AES/GHASH vectors + source audit,
SQLite busy-timeout and reader registration beside live
Python sqlite3). `examples/closure26_a.yev` runs under
Stage 0. Regressions: closure25-a 68/68, closure25-b
49/49, closure25-c 53/53, closure25-d 70, closure8
selfhost 131, closure9 selfhost 273 (incl. fragment
sync), closure10 selfhost 208, closure18 selfhost 46
including the byte-identical fixed point, sqlite_write
511+342, tls 22/22. `cargo test --release` 145/145,
`cargo fmt --check` clean.

No push. Commit on `closure26-a` only.
