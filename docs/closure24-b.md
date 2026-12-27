# Closure batch 24 track B — packages/build sandbox

Base `afb4666` (closure batch 23 merged), branch
`closure24-b`, worktree `~/workspace/yev-wt24b`.
Additions only, **no new std units**; local commit,
no push. Blocked tracks (`yev.net` runtime
UTS #46/DNSSEC, `yev.device`/`yev.media`) not
attempted. Phone/device proof last, as ordered.

Evidence: `scripts/check_closure24_b.py` —
**31/31** against a local registry fixture
(dist-tag proof incl. the masked case, lock honour,
renamed aliases, check/lint/doc auto-run, sandbox
probe/plan, Studio viewer over HTTP). Example:
`examples/closure24_b.yev` (runs). `cargo test
--release` **145 passed**, `cargo fmt --check`
clean (root and studio), `cargo clippy --release`
6 warnings, none in new code; Studio
`cargo test --release` **23 passed**, clippy 2
pre-existing in designer. Regressions, sequential:
`check_closure23r2_b.py` **31/31**,
`check_closure23_b.py` **38/38**.

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This round
closes the four named remainders from
`docs/closure23r2-b.md` plus the audit tails
below; it does not close stage 9.

## Remaining before this round

From `docs/closure23r2-b.md`:

- The OS sandbox is Linux-only; macOS/Windows have
  no layer and are reported as unsandboxed.
- Landlock rights newer than the known ABI set
  (then ABI 6 scoped rights) are not handled.
- A dist-tag requirement beside a host-matching
  target requirement cannot be proven incompatible
  without a registry and keeps the old resolution
  behaviour.
- Checking an entry before its build script has
  run reports the missing generated file.

Plus, found by re-auditing packages / Studio
viewer / test tooling this round:

- A renamed dist-tag alias beside a ranged alias
  (`core1 = "^1.0.0"`, `core2 = { package =
  "core", version = "latest" }`) could not resolve
  as two versions: the partition needed two classed
  groups, and the loader's dist-tag requirement
  matched every candidate, so the import was
  ambiguous.
- The Studio package viewer did not surface the
  build-script trust surface (`[package] build`,
  `[build] permissions`/`include`), dropped
  `[workspace.dependencies]` rows, collapsed
  optional dev/build kinds to plain dev/build,
  lost the manifest requirement text behind a
  locked pin, and silently ignored unknown
  dependency-shaped lock keys.
- `yevc test --list --allow-build-scripts`
  silently approved build scripts nothing runs,
  unlike every other run-only `--list` flag.

## Landlock newer ABI rights handling

The known set is now ABI 10, each addition gated
on the probed ABI (an unknown right/flag would
`EINVAL`, so nothing is passed speculatively):

- **ABI 7** restrict-self logging flags:
  `LOG_NEW_EXEC_ON` is set, so denials by the
  exec'd script binary stay in the audit log (the
  default stops logging at exec, exactly when the
  untrusted code starts).
- **ABI 8** `LANDLOCK_RESTRICT_SELF_TSYNC`: the
  domain applies to every thread atomically, so a
  sibling thread cannot stay outside it. This
  machine (kernel 7.0, ABI 8) exercises both.
- **ABI 9** `LANDLOCK_ACCESS_FS_RESOLVE_UNIX`:
  handled always, granted nowhere except the
  output directory when `network` is declared, so
  a script cannot connect to a host pathname unix
  socket (abstract sockets were already scoped at
  ABI 6; the socket family is seccomp-denied
  without `network`).
- **ABI 10** quiet rules: the extended ruleset
  attribute (quiet fs/net/scoped fields) is passed
  at its full 48-byte layout, deliberately zero —
  quiet suppresses audit logging of denials, and a
  build script's denied accesses are what the log
  should keep.

A kernel reporting an ABI newer than the known set
still gets every known right handled, and the
remainder is reported, never claimed:
`$YEV_BUILD_SANDBOX` reads `landlock11~10+…`, the
approval/run-log description names the unhandled
rights, and the probe reports `landlock_known=10`
beside the probed ABI, platform and applied state.

## Dist-tag beside host target, proven via registry/lock

One alias declared more than once for this host by
one manifest in one host scope (plain + host
target, two host targets, dev/build forms) where
one requirement is a dist-tag is now proven
against the registry channel at resolution time.
If the channel resolves to a version the sibling
requirement rejects, resolution refuses by name —
alias, both requirements, channel and its current
version, and the rename remedy:

```
yevc: dependency `core` of `app` is declared more
than once for this host with incompatible
requirements: `latest` and `^1.0.0` both apply on
this host, and channel `latest` currently resolves
to 2.0.0 in the registry, which does not satisfy
`^1.0.0`; align the requirements, or rename one
declaration ...
```

This closes the masking case the old behaviour
allowed: `latest` plain + `^1.0.0` for linux in
one manifest beside another dependent's `^2.0.0`
previously partitioned into two versions and the
import was ambiguous. Two channels resolving to
different versions in one manifest refuse the same
way. Where proof is impossible the old behaviour
stands, honestly: a channel that cannot resolve at
all keeps the normal resolution error, and
optional/target-only scopes (not host-visible)
keep pinning as before.

The lock is the other proof source, in the
opposite direction: a lock pin satisfying every
sibling requirement is honoured instead of the
channel, exactly as resolution honours it, so a
locked graph stays reproducible when the channel
later moves past the sibling requirement. The
loader mirrors both rules when picking among graph
candidates: a dist-tag picks its channel version,
and a same-alias lock pin satisfying the ranged
sibling wins over a moved channel.

Renamed aliases are distinct declarations and are
never grouped (constraints now carry their alias):
`core1 = "^1.0.0"` beside `core2 = { package =
"core", version = "latest" }` resolves both
versions, which the partition and loader fixes
above make work end to end.

## Checking an entry before its build script ran

`yevc check|lint|doc <entry> --allow-build-scripts`
runs the build scripts first — dependency order,
sandbox, permission scan, exactly as build/test —
when generated output the entry needs does not
exist yet (`[build] include` files, or an explicit
`generated:` import in the entry or a plain file
it imports), then checks. Approval stays explicit;
nothing runs without it.

Without approval the error is now the clear form,
naming the package, script, every missing include
with its expected path, permissions, the sandbox
decision, and the exact remedy, instead of a
loader error at a synthetic appended-import line:

```
yevc: cannot check src/main.yev yet: package
`app` 0.1.0 declares build script `build.yev` and
generated output that does not exist:
yevc:   [build] include `generated.yev` (expected
at .../build/build-out/app-0.1.0/generated.yev)
yevc: re-run as `yevc check src/main.yev
--allow-build-scripts` to run the build script
first, or `yevc build ... --allow-build-scripts`,
only if you trust this code
```

A script that runs but does not produce a declared
include is named as such. Existing (possibly
stale) generated output is checked as it stands;
checking stays side-effect-free unless approval
was given and output was actually missing. The
loader's own missing-generated error (a
dependency's entry, publish paths) now also names
the package, script, `[build] include` membership
and remedy.

## macOS/Windows sandbox decision/reporting layer

The decision now lives in one place
(`sandbox_plan_for`) and every surface reports the
same thing: approval prompt, run log,
`$YEV_BUILD_SANDBOX` (`none-macos-not-applied` /
`none-windows-not-applied`, never a bare `none`
that reads like a Linux kernel without Landlock),
`yevc audit`, `yevc doctor` (a `build-sandbox`
check, warning where no layer is applied), and
the probe.

- **macOS decision:** a Seatbelt profile applied
  via `sandbox-exec`. The profile generator exists
  and is unit-tested (deny by default, writes to
  the output directory, reads of the output
  directory / script binary / storage-read trees,
  `/dev/null`/`urandom`/`zero`, network only when
  granted, path quoting that cannot break out of
  the profile). It is **not applied**: `sandbox-exec`
  is deprecated by Apple, its profile language is
  undocumented, and this machine cannot
  device-test it — shipping it untested would claim
  confinement that may not exist. The generated
  profile is the reviewed starting point for the
  macOS device stage.
- **Windows decision:** a Job Object (kill-on-close,
  CPU tied to the timeout, memory/process caps
  mirroring the Linux rlimits — the plan text is
  generated and reported) plus a restricted token /
  AppContainer for filesystem/network confinement.
  Also **not applied**, same reason: no Windows
  device here to prove token/ACL behaviour, and a
  half-applied token that fails open is worse than
  an honest "not applied". A Job Object alone
  confines resources, not paths, and the plan says
  so.

Until those device stages, macOS/Windows build
scripts get approval + cleared environment +
output directory + timeout + permission scan,
reported as exactly that everywhere. This is a
decision/reporting layer, not confinement, and is
not presented as more.

## Audit tails closed with it

- **Studio viewer:** the packages JSON now carries
  `build_script` (`script`, `permissions`,
  `include`, multi-line arrays included; include
  without a script and conflicting script
  declarations are diagnostics),
  `[workspace.dependencies]` rows (`kind:
  "workspace"`), optional dev/build and target
  forms keep both facts (`optional-dev`,
  `target-optional-build`, …), every row carries
  its manifest `requirement` text (kind-tagged when
  several declarations apply, so `latest` beside
  `^1.0.0` stays visible behind the pin), and an
  unknown dependency-shaped lock key is a
  diagnostic instead of silently dropped.
- **Test tooling:** `test --list
  --allow-build-scripts` refuses like the other
  run-only flags. Re-reading the remaining
  `cmd_test` flag combinations found no further
  closable tail (the closure21/22 classes hold).
- **Packages:** constraints carry their declared
  alias (above); `yevc audit`/`doctor` name the
  platform sandbox decision instead of implying a
  sandbox where none is applied.

## Remainders after this round, by name

- **Stage 9 packages** — the four closure23r2-b
  remainders are closed as far as this machine
  can close them. Named remainders: macOS Seatbelt
  and Windows Job Object/token layers are decided,
  generated and reported but **not applied** until
  device-tested on those platforms; Landlock ABIs
  newer than 10 will need their rights handled
  when they exist (reported as `landlockN~10`
  meanwhile); a dist-tag proof needs a resolvable
  channel (an unresolvable channel keeps the
  normal resolution error) and optional/target-only
  dist-tag declarations keep pinning unproven;
  checking uses existing generated output as it
  stands (staleness is `yevc build`'s job to
  regenerate).
- Blocked, untouched: `yev.net` runtime
  UTS #46/DNSSEC, `yev.device` / `yev.media`.
  Phone/device proof last.
