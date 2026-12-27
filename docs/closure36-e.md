# Closure batch 36 track E — self-host scope (item 28) + recount

Base `c5775af` (batch 35b), branch `closure36-e`, isolated
worktree `~/workspace/yev-wt36e`. No push. No new std units.

## What self-host actually is, verified in code

| file | lines | bytes | role |
|---|---|---|---|
| `selfhost/lexer.yev` | 351 | 12748 | standalone token printer, no imports, 10 fns; not used by the other tools (each carries its own lexer) |
| `selfhost/parser.yev` | 43306 | 1660416 | grammar → S-expression AST; imports `../std/https.yev` |
| `selfhost/checker.yev` | 51721 | 1993327 | semantic checker (names/types/mutability/exhaustiveness/ownership subset); imports https |
| `selfhost/compiler.yev` | 61240 | 3389360 | large-subset compiler → x86-64 assembly text; imports https |

The compiler's import closure is 10 files / 4745687 bytes
(compiler + https/tls/x509/crypto/hash/encoding/http/http2/
concurrent). Parser/checker/compiler share a copied
langtools (`lt_*`, 243 fns each) token-desugar fragment;
that duplication is why each file is megabytes.

Honest scope: it is **not the full language** and not a
full self-hosting toolchain.

- `compiler.yev` compiles a large subset (its header lists
  it; anything else is a named subset error, never silent).
  The header's old "not supported" list is stale in places
  (dyn/associated types/Array/generic classes now arrive
  via the lt desugar, batch 32), but named remainders stay
  named: heterogeneous/generic-owner `dyn` Self-argument
  panics by name in self-host where Stage 0 layout-puns;
  generic associated function on a concrete type is E101
  vs Stage 0 E102 (both reject); `assoc_generic_owner_bound`
  is a superset accept. See `docs/closure32-c.md`.
- It emits **assembly text only**, x86-64 (plus a
  `--aarch64` text translator with no fixed-point proof).
  It has no assembler, linker, YIR, optimizer, formatter,
  LSP, or package manager of its own; registry fetch is
  the imported std https stack.
- Stage 0 (Rust, `src/`, ~5.2 MB) still builds the gen-1
  self-host binaries. Self-hosting here means: the subset
  compiler, written in YEV, compiles its own source
  (plus its https import closure) — not that YEV no
  longer needs the Rust compiler to bootstrap.

## The fixed-point claim, exactly

"Byte-identical fixed point" means **assembly text** —
not byte-identical binaries:

1. gen-1 = `yevc build selfhost/compiler.yev` (Stage 0,
   own assembler/linker by default, no cc).
2. gen-1 compiles `selfhost/compiler.yev` → `gen1.s`.
3. `gen1.s` is assembled/linked → gen-2.
4. gen-2 compiles the same source → `gen2.s`.
5. Claim: `gen1.s == gen2.s` byte for byte.

Gen-1 and gen-2 binaries are not claimed identical (they
were produced by different assemblers/codegen paths), and
the proof covers the subset the compiler itself uses,
not every YEV program. Last full proof before this track:
batch 34-a, 21253017 bytes gen-2 assembly
(`docs/closure34-a.md`, via `check_closure32_b.py`).
This track re-ran it: gen-1 produced 21251694 bytes
(sha256 22d06b53c9a7224d1a8aec2738839ec571a190029cd549642cf0dd30e489eab2);
gen-2 was assembled with `yevc assemble` (no cc) and
recompiled the same source to byte-identical assembly
(21251694 bytes, same sha256) — fixed point re-proven
here, with no cc anywhere in the chain.

## cc dependency: where it was, and removal

Before this track, step 3 required external `cc
-nostdlib -static` (or `as`+`ld`): `compiler.yev`'s header
and `selfhost/README.md` said so plainly, because `yevc`
exposed no CLI to assemble arbitrary `.s` files even
though its assembler/linker existed internally
(`src/assembler.rs`, used by `yevc build` by default;
`cc` in Stage 0 is only behind `--linker=cc`).

Now: **`yevc assemble <file.s> -o <output> [--entry
<label>]`** assembles YEV-dialect x86-64 assembly and
links a static ELF with YEV's own assembler + linker
(entry defaults to `_start`). Assembling real self-host
output exposed assembler gaps Stage 0 codegen never
emits, all fixed in `src/assembler.rs`:

- `rep`/`repe`/`repne` prefixes + string ops
  (`movsb` etc.; self-host runtime copies with
  `rep movsb`, 15 sites in a hello-world output);
- three-operand `imul reg, reg, imm`;
- `ucomisd`/`ucomiss`, `roundss`;
- `.ascii`, `.quad`/`.long`/`.word` immediates, `.skip`;
- `not`, extended byte registers `r8b`–`r15b`;
- `push`/`pop` memory (and `push` immediate),
  `call`/`jmp` memory, `jmp` register;
- `mov dword ptr [mem], imm` now encodes a 4-byte store
  (no REX.W) instead of the qword store closure34-a
  named as a mis-encode.

Proof without cc: gen-1 compiled `examples/hello.yev`,
`examples/fibonacci.yev`, and `selfhost/lexer.yev` to
assembly (~1 MB each, runtime included); `yevc assemble`
linked all three; hello prints `Hello, YEV`, fib prints
`55`. The same path assembled the 21251694-byte gen-1 output
into a working gen-2 compiler (4.5 MB; the cc-linked
equivalent is 4.2 MB and took 1.52 s wall / 1.09 s CPU),
and gen-2's hello-world assembly is byte-identical to
gen-1's.

Remaining cc-shaped limits, honestly: `yevc assemble`
covers the dialect YEV emits (x86-64, `_start`, static
ELF, no libc, no dynamic linking, `.quad <label>` needs
an absolute-64 fixup the assembler does not have and is
rejected). AArch64 self-host output still needs an
external assembler (`clang` per `selfhost/README.md`).

## Measured self-compile time

Machine: shared VM, 1.5 CPU / 6 GiB cell, other batch-36
tracks running in parallel — wall times are contention-
inflated, CPU times are the intrinsic measure. Timeouts
were explicit on every run.

- Stage 0 builds (release yevc, no cc): lexer 0.17 s,
  parser 10.39 s, checker 10.80 s, compiler 14.35 s wall.
  Binaries: 309920 / 5762200 / 6377928 / 8095000 bytes.
- gen-1 on small inputs: hello 0.04 s CPU, fibonacci
  0.03 s CPU, `lexer.yev` (12748 bytes) 0.18 s CPU.
- gen-1 compiles `compiler.yev` (+ https closure,
  4745687 bytes in): **1246.11 s wall / 908.15 s CPU**,
  peak RSS 950628 KB, output 21251694 bytes of assembly.
  That is ~15 CPU-minutes single-threaded to self-compile.
- gen-2 (assembled by `yevc assemble`, no cc) compiles
  the same source: **551.07 s wall / 323.92 s CPU**, peak
  RSS 464712 KB, byte-identical output. The self-compiled
  compiler is ~2.8x cheaper in CPU and ~2x lighter in RSS
  than the Stage 0-built gen-1 on this workload — Stage 0
  codegen carries checks/drops the subset compiler does
  not emit for its own source. Either way, self-compile
  is minutes, not seconds.
  Two earlier attempts under
  full parallel load timed out at 1800 s wall (339.8 s
  CPU consumed, still in meta/lt expansion, no output
  file yet) and 900 s wall (284.2 s CPU) — i.e. intrinsic
  cost is minutes of single-thread CPU (RSS ~173 MB at that point, still growing), scaling far worse than linearly
  from the lexer data point. The hot path is the lt
  token-desugar passes over the merged multi-megabyte
  source in `meta_expand_program`, before codegen even
  starts streaming output.

Optimization done here: the link step (cc → `yevc
assemble`; assembling the
  21 MB gen-1 output is sub-second CPU once the gaps
  above were fixed, vs cc 1.09 s CPU) and the assembler gaps above.
Optimizing the lt passes themselves was **not** done: it
is the shared fragment in three files, any change needs
differential + fixed-point re-proof, and doing it blind
without a profiler on this shared VM risked breaking
the fixed point for an unmeasured gain. That is the
named next step for self-compile speed, not a claim.

## Exact recount after batch 35

- **118 std units** (counted in tree; none added in
  batches 34/35 or here), **5 complete in full here**
  (collections, time, data/json, localization, text),
  **32 complete except deferred device proof** (the 30
  named in `docs/closure30-audit.md` + Graphics 3D,
  batch 31 + Plugin, batch 33), **chapters 0/31**, no
  stage fully closed in the documents' full sense.
  118 − 5 − 32 = **81** not complete by this strict
  counter, matching batch 35 item 15's own arithmetic.
  The counter counts components, not std units (split
  units like `dns_*` ×7 are one component), so 81 is
  not "81 broken libraries".
- **stages 1-13: 0 closable-here** true remainders
  (since batch 32; unchanged by 33/34/35 — Plugin
  promotion, UTS #46/DNSSEC, device/media, text engine,
  Android crash fix, and the batch-35 quality pass moved
  no stage count). Declared, device, external, hosted,
  and governance items remain per stage; 0 closable-here
  is not a closed stage and not component completeness.
- No promotion/demotion in 34/35, by the tracks' own
  statements: batch 34-a/b explicitly left yev.net and
  device/media reclassification to a future enumeration
  audit (they are candidates, not (2) yet); text was
  already (1), Android already (2); batch 35 fixes
  (loadLibrary, bionic symbols, list_bounds, >8 args,
  cs/cc widening, frame crop, Arabic residuals,
  examples formatted) repair (2)/(3) components without
  re-enumerating any. secure_storage stays (2) by its
  stated design: at-rest encryption is the platform
  keystore adapter (deferred device proof), the std
  unit is the policy model and says so in its header.

## Verification

- `cargo fmt --check` clean; `cargo clippy --release --
  -D warnings` clean; `cargo test --release` 148/148.
- Fixed point re-proven cc-free (above): gen-1 and gen-2
  assembly byte-identical, 21251694 bytes, sha256
  22d06b53c9a7224d1a8aec2738839ec571a190029cd549642cf0dd30e489eab2.
- `scripts/check_closure36_e.py`: 0 failures (26 checks,
  incl. assembling and running a program via `yevc
  assemble` with no cc).
- No push.
