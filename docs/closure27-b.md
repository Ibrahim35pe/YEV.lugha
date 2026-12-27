# Closure batch 27 track B — stage 7 remainders

Base `4a0bfea` (closure batch 26 merged), branch
`closure27-b`, worktree `~/workspace/yev-wt27b`.
Additions only, no new std units, no push. Blocked
tracks untouched (`yev.net` runtime UTS #46/DNSSEC,
`yev.device`/`yev.media`). Phone/device proof last.

Stage 7 closable-here remainders: **5 before → 0
after** (the five named in `docs/closure26-audit.md`).
Counters otherwise unchanged: 118 std units, 5
libraries complete in full here, 30 complete except
deferred device proof, chapters 0/31 in the
documents' full sense, no stage 1–13 fully closed
(stage 7 still has the external hosted
registry/accounts item). Named tails below are
sub-surfaces of the closed items, not new stage-7
remainders; where a tail is a real limitation it is
stated as such.

Evidence: `scripts/check_closure27_b.py` — **46/46**,
outside-developer example `examples/closure27_b.yev`.
Regressions and `cargo test` are recorded at the end.

## Verified actual gaps first

Batches 10–11 had already closed the headline JPEG
surfaces (SOF11 decode/encode with DAC bounds,
hierarchical/differential decode, hierarchical
lossless + DCT encode, progressive arithmetic encode
with restarts), yet the audit kept listing the three
JPEG items as "media track, untouched". The real
remaining tails, verified in code, were:

- SOF11 encoder: single interleaved scan, 1×1
  sampling, one DAC table for all components.
- Hierarchical encoder: two levels, 4:4:4, no
  progressive differential (SOF6/SOF14) encoder, no
  subsampled encoder.
- Progressive arithmetic encoder: 4:4:4, 1 or 3
  components, one fixed scan script, default DAC
  conditioning only.
- Plugin runtime isolation: lexical sandbox audit
  only; plugin source was never executed.
- Contracts loop/invariant proving: the prover
  rejected every loop statement; class invariants
  were not proven.

## 1. JPEG SOF11 — sampled, multi-scan, per-component DAC

`media_jpeg_encode_lossless_arith_sampled`
(`std/media.yev`): per-component sampling factors
(plane layout as the decoder reports), one
interleaved scan or per-component scans, each
component its own predictor and point transform
(per-component scans) and its own DAC conditioning
table, restart intervals in both geometries
(interleaved restart must be a multiple of the
MCU-row length, per Annex H; refused otherwise).
Verified exact (maxdiff 0) for 2×2/1×1/1×1
per-component scans with predictors 1/2/4 and DAC
bounds (0,1)/(2,5)/(1,3), and interleaved with
restarts; marker/DAC segment analysis in Python.

## 2. JPEG hierarchical — multi-level, subsampled, progressive differential

- `media_jpeg_encode_hierarchical_lossless_levels`:
  exact hierarchical lossless with any level count
  (3-level arithmetic and 4-level Huffman verified
  exact on odd 37×29, DHP/EXP/frame order checked).
- `media_jpeg_encode_hierarchical_dct_sampled`:
  DHP + half-resolution progressive base frame
  (SOF2/SOF10, sampled) + EXP + progressive
  differential frame (**SOF6** Huffman / **SOF14**
  arithmetic), differential samples from the decoded
  base planes per component plane.
  `media_jpeg_encode_hierarchical_progressive_dct_planes`
  is the 4:4:4 form. Verified maxdiff ≤ 2 at
  quality 90, marker order DHP < base < EXP <
  differential.

## 3. JPEG progressive arithmetic — sampled, 4-component, custom script, DAC

`media_jpeg_encode_progressive_arithmetic_sampled`:
sampling factors, 1–4 components, a caller scan
script validated for stage progression (first scan
Ah=0, refinement Ah = previous Al with Al = Ah−1,
AC single-component, interleaved DC-only, every
coefficient ending at Al=0; invalid scripts
refused), restart intervals, and per-component DAC
DC (L/U) and AC (Kx) conditioning written and used
exactly as the decoder reads them. The Huffman
counterpart `media_jpeg_encode_progressive_huffman_sampled`
(SOF2) shares the frame builder; its AC scans are
first scans at Al=0 (DC may refine).
Pillow/libjpeg decodes both sampled outputs
(32×24) — libjpeg decodes neither SOF11 nor
hierarchical streams, so those are exact-checked
against YEV's decoder plus marker analysis, as in
batch 11. A geometry bug found while probing is
fixed in the new encoder: single-component scans
cover the plane block grid, not the MCU-padded grid
the interleaved DC scan uses.

## 4. Plugin runtime isolation

`yevc plugin-run <plugin.yev> --capability <cap>
[--input <s>] [--permissions a,b] [--timeout-ms n]
[--work-dir <dir>]` executes plugin source isolated
from the host:

- manifest (`@plugin`/`@capability`/`@permission`/
  `@entry`, the std/plugin.yev format) validated;
  the capability must be declared and every declared
  permission host-granted via `--permissions`;
- lexical sandbox audit over the source (imports,
  `main`, spawn/panic/assert/async/actor/await/
  macro/extern/unsafe and ungranted builtin families
  refused);
- entry `fn <entry>(argument: String) -> String`
  compiled into its own binary and run as a child
  process in the build-script OS sandbox (Linux
  Landlock/seccomp/namespaces where probed, reported
  on stderr; cleared environment; writes confined
  to a fresh output directory; reads confined there
  too unless `storage-read` was granted for the
  plugin's directory; network only with the
  `network` permission; wall-clock timeout killing
  the whole process group; 1 MiB output cap).
- Crash, timeout and refusals are named errors
  (exit 1); the host never crashes with the plugin.

`plugin_isolation_plan` in `std/plugin.yev` is the
host-side check (capability owned by an enabled
plugin, quota, declared permissions inside the
granted set) before invoking the runner. Verified:
real execution, ungranted-permission and
undeclared-capability refusal, audit refusal of
ungranted `read_file`, write confinement (escape
write fails, inside write succeeds), cleared host
environment, timeout kill, crash as named error.

Named tails: isolated plugins are self-contained
(no imports) with one entry per plugin; on
platforms without probed sandbox layers the run is
process isolation + audit + cleared environment +
timeout, reported as exactly that (macOS/Windows
sandbox layers remain the device stage, as for
build scripts); the writable output directory is
writable even without `storage-write` (the audit
refuses write builtins without the grant, the
sandbox confines where they can land).

## 5. Contracts loop/invariant proving

`yevc check --prove-contracts` (`src/contract_prove.rs`)
now proves loops Hoare-style:

- `while`/`loop`/`for` with `invariant` clauses:
  initiation, preservation over one iteration from
  an arbitrary invariant+condition state (normal,
  `continue`, `break`, `return` and outer-label
  exits all re-check the invariant), and `variant`
  non-negativity plus strict decrease.
- After the loop, modified variables are havoced
  and invariant + negated condition assumed, so
  `ensures` can use them; a loop without invariants
  havocs and assumes only the negated condition
  (break/return paths collected from the body).
- Class invariants are assumed on method entry and
  proven on every exit, with integer `self.field`
  places in the model (ancestors in the same program
  included).
- Verdicts are reported per kind
  (`ensures[i]`, `loop-invariant[i]`, `variant[0]`,
  `invariant[i]`); an `ensures` verdict is only
  `proven` when every loop/class obligation it
  relied on is proven, and a refuted obligation
  refutes the clause.

Verified: loop invariant+variant proven, `for`
invariant proven, false invariant refuted (exit 1),
no-invariant exit-condition proof, break/return in
loop, class invariant proven and violation refuted,
and the nonlinear `sum == i*(i-1)/2` invariant
honestly `unproven` (the relaxation does not decide
it; runtime checks remain). Named tails: overflow
still unmodelled and runtime checks retained, as
before; `for`-each loops, non-integer fields and
constructor (`new`/static) class-invariant proving
are outside the model and report `unproven` by name
where they carry clauses.

## Verification (sequential)

- `scripts/check_closure27_b.py`: **46/46**.
- Regressions: `check_closure11_jpeg` 38/38;
  `check_jpeg_decode`, `check_jpeg_progressive`,
  `check_jpeg_arith12` passed (YEVC=release binary);
  `check_closure18_stage47` 204/204;
  `check_closure19_b` 194/194.
  `check_closure10_stage2` 39/40 (only the studio
  binary, not built in this worktree);
  `check_closure17_b` 124/128 (only the four MQTT
  bridge markers, unrelated network surface);
  `check_closure_stage7` fails at its https-helper
  build (`Mutex` unknown in the generated helper,
  pre-existing at base, unrelated to this track).
- `cargo test --release`: **148 passed, 0 failed**
  (3 new contract-prover tests included).
- `cargo fmt --check`: clean.
