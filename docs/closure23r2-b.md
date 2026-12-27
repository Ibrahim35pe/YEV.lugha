# Closure batch 23 round 2 track B — stage 9 packages

Base `43a194b` (closure batch 23 merged), branch
`closure23r2-b`, worktree `~/workspace/yev-wt23r2b`.
Additions only, **no new std units**; local commit,
no push. Blocked tracks (`yev.net` runtime
UTS #46/DNSSEC, `yev.device`/`yev.media`) not
attempted. Phone/device proof last, as ordered.

Evidence: `scripts/check_closure23r2_b.py` —
**31/31** against a local registry fixture
(host-target manifest errors, generated include
wiring incl. a dependency package's, permission
scan over plain imports, sandbox confinement).
Example: `examples/closure23r2_b.yev` (runs).
`cargo test --release` **142 passed**,
`cargo fmt --check` clean,
`cargo clippy --release` 6 warnings, none in new
code. Regressions, sequential:
`check_closure23_b.py` **38/38**,
`check_closure22_e.py` **44/44**,
`check_closure20_b.py` **57/57**.

Counters unchanged: **118 std units, 5 libraries
complete in full here, 30 complete except deferred
device proof, chapters 0/31 in the documents' full
sense, no stage 1–13 fully closed.** This round
closes the four package items below; it does not
close stage 9.

## Remaining before this round

From `docs/closure23-stage9-audit.md` (P5) and
`docs/closure23-b.md` (build-script remainders):

- P5. A dependency declared for two host-matching
  targets with incompatible requirements resolved
  as two versions and the import was ambiguous
  (loader refused by name) rather than a manifest
  error.
- The build-script permission scan covered the
  script and imported build packages' entries, not
  plain file imports a build package makes.
- Generated build output had no automatic include
  wiring beyond `$YEV_BUILD_OUT_DIR` + a file-path
  import into `build/build-out/<name>-<version>/`.
- Build scripts had no OS-level sandbox: approval
  + cleared environment + output directory +
  timeout + static permission gate only.

## P5: incompatible host-matching declarations are a manifest error

One alias declared more than once for this host —
under two host-matching targets
(`[target.linux.dependencies]` and
`[target.unix.dependencies]` on a Linux host, the
`cfg(unix)` form included), or plainly and under a
host-matching target — with requirements no single
version can satisfy now refuses at manifest parse
time, naming the package, the alias, both sections
and both requirements:

```
yevc: yev.toml: package `app`: dependency `core`
is declared more than once for this host with
incompatible requirements:
[target.linux.dependencies] `^1.0.0` and
[target.unix.dependencies] `^2.0.0` both apply on
this host, so no single version of `core` can
satisfy both; align the requirements, or rename
one declaration ...
```

Compatibility is interval intersection over semver
order, alternative by alternative (`||`), not
string equality: `^1.0.0` plain with
`>=1.2.0 <1.5.0` for linux and `^1.0.0` for unix
still unify to one version in the intersection
(1.4.0 in the check fixture), exactly as cargo
unifies them. A dist-tag requirement (`latest`, …)
is never provably incompatible without a registry,
so it does not refuse here. Declarations for
targets that do not match this host are untouched:
a windows-only `^2.0.0` beside a linux `^1.0.0`
still pins both majors, one per platform. The
check re-runs after workspace inheritance (a
linux declaration inheriting `^1.0.0` from the
root against a unix `^2.0.0` is refused once the
root requirement is known) and in manifest
validation, so lock/build/test/publish/audit all
see the same error before any resolution.

Audit tails closed with it: a renamed alias
declared for two host-matching targets at
incompatible requirements refuses by alias; two
host-matching target declarations naming different
path trees for one alias refuse by name (the
loader can only load one tree); a second
host-matching dev/build declaration — already a
duplicate error — now names the host-matching
target instead of reading as a plain duplicate.

## Permission scan covers plain file imports

The scan now walks every file whose code will run
in the script: the script, every imported build
package's entry, and every plain file import
reachable from any of those (plain, alias, names
and re-export forms, cfg-matching only), every
`generated:` import, and the generated files a
build package's `[build] include` wires into its
entry. A build package hiding `net_hostname()` one
plain import deep in its own tree is refused
without the `network` permission, naming the
helper file; declaring the permission allows it.

Two scan holes found by the same audit are closed
with it: identifiers are lexed, not
character-scanned, so a gated call inside an
f-string expression (`f"{net_hostname()}"`) is
seen; and the std wrapper families over the socket
builtins (`http_`, `https_`, `ws_`, `mqtt_`,
`dns_`) gate as `network`, and `io_copy_file` as
`storage-read`, so importing bundled std/http does
not ungate the call it wraps.

The one exclusion is the language's own bundled
standard library — the `std/` tree beside the
`yevc` executable (or one/two levels above it in a
build tree). It is not package code and its units
legitimately name the builtins they wrap. A `std/`
directory inside the script's package or a build
package is package code and is scanned; a copied
std tree elsewhere is scanned too, being
indistinguishable from package code. The sandbox
below is the enforcement behind the scan either
way.

## Generated-output include wiring

A package declares the generated files its entry
uses, and they are wired in automatically:

```toml
[package]
build = "build.yev"

[build]
permissions = ["env"]
include = ["generated.yev"]
```

```yev
// src/main.yev — no import of a build/ path
fn main() -> Int {
    println(generated_val());
    return 0;
}
```

The loader appends one `import "generated:<file>";`
per include to the entry in memory — appended, not
prepended, so the entry's own line numbers do not
move; the import scan, macro/contract seeds and
plain bindings see them exactly as if written.
This applies however the entry is loaded: the
package's own build/test (build scripts run first,
with approval), or a consumer importing the
package (the dependency's script runs, with
approval, before the consumer compiles; a package
with `[build] include` publishes and its generated
declarations reach the consumer). It never applies
while compiling a build script itself.

The same surface is available explicitly in any
file of the package, in plain, alias, names and
re-export forms:

```yev
import "generated:generated.yev";
import "generated:generated.yev" as gen;
// gen::generated_val()
```

`generated:<file>` resolves inside the importing
package's `build/build-out/<name>-<version>/`;
`..`, an absolute path and a symlink out of the
output directory refuse by name, and a missing
generated file names the remedy (run the build
script first). `[build] include` without a build
script, an include escaping the output directory,
and a duplicated include refuse at parse time, so
`lock` sees the same error as `build`. `yevc
audit` surfaces the include list beside the build
script and its permissions. One honest edge:
checking/linting an entry (or publishing) before
the build script has ever run reports the missing
generated file, exactly as an explicit import of
it would; `build`/`test` run the script first and
are unaffected.

## OS-level sandbox for build scripts

On Linux — the platform closable and verifiable
here — the script process now gets, between fork
and exec:

- **Landlock** (kernel permitting): writes
  confined to the output directory; execute
  confined to the script binary itself, so the
  script cannot exec a shell or another program
  (this is what covers `execve`, which a seccomp
  filter installed before the script's own exec
  cannot deny); reads confined to the output
  directory, the script binary and
  `/dev/null`/`urandom`/`zero`, plus — only with
  the `storage-read` permission — the package tree
  and its build packages' trees; TCP bind/connect
  denied unless `network` is granted (net rights,
  ABI 4+); signalling processes outside the
  sandbox and abstract unix sockets denied (scoped
  rights, ABI 6+).
- **Seccomp**: the privilege/escape syscall
  families denied with EPERM (mount and the mount
  API, ptrace, module loading, bpf, keyring,
  io_uring, the setuid family, capset,
  setsid/setpgid, unshare/setns, pivot_root/chroot,
  reboot, swapon, clock setting, Landlock/seccomp
  themselves, …), and the whole socket family
  unless `network` is granted. `clone` stays
  allowed for the runtime's threads.
- **Namespaces** (unprivileged namespaces
  permitting): user/mount/IPC/UTS, with the
  caller's uid/gid mapped to root inside so
  generated files are owned by the caller outside,
  mount propagation private, and a network
  namespace — no network at all — unless `network`
  is granted.
- `no_new_privs`, resource limits (CPU tied to
  the timeout, generated-file size, open files,
  core dumps off, address space), its own
  session/process group, and the whole group is
  killed when the script ends or times out, so a
  spawned helper cannot outlive the build step
  (setsid/setpgid are denied, so it stays in the
  group).

What the machine actually offers is probed in a
throwaway child (`yevc __build-sandbox-probe`
tries Landlock, namespaces and seccomp for real)
and reported by name in the approval prompt, the
run log, `yevc audit` and `$YEV_BUILD_SANDBOX`
(e.g. `landlock8+seccomp+namespaces` on this
machine, kernel 7.0). A layer the probe found
available that then fails to install aborts the
spawn — fail closed, never silently less confined
than reported. A layer the probe found unavailable
is named as absent. On non-Linux platforms none of
this exists here: the sandbox is approval +
cleared environment + output directory + timeout +
permission scan, and it is reported as exactly
that. Approval remains a trust decision either
way: the sandbox confines the script, it does not
make untrusted code safe to approve.

Behaviour change, deliberate: with `storage-read`
granted, reads are now confined to the package
trees in the sandbox — a script that read arbitrary
system files under that permission is refused by
the kernel, where before only the static scan
gated the builtin. Writes were already meant to be
output-directory-only (the default grant says so);
that is now enforced, `/tmp` included.

## Remainders after this round, by name

- **Stage 9 packages** — P5 and the three
  build-script remainders from closure23-b are
  closed. Named remainders: the OS sandbox is
  Linux-only here (macOS/Windows have no layer in
  this round and are reported as unsandboxed);
  Landlock rights newer than the known ABI set
  are not handled; a dist-tag requirement beside a
  host-matching target requirement cannot be
  proven incompatible without a registry and keeps
  the old resolution behaviour; checking an entry
  before its build script has run reports the
  missing generated file (above).
- Blocked, untouched: `yev.net` runtime
  UTS #46/DNSSEC, `yev.device` / `yev.media`.
  Phone/device proof last.
