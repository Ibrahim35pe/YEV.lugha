# Closure 69-b — process execution

YEV can now run an external program and wait for it.
Before this batch there was no process-exec builtin at
all (`execve`/`posix_spawn`/`yev_rt_process` appeared
nowhere in the compiler, runtime, std or self-host
compiler).

## Surface

No new std unit (still 118): the API lives at the end
of `std/io.yev`, next to the other OS facilities.

```yev
import "../std/io.yev";

match process_run(&"/bin/echo", &["مرحبا", "; rm -rf /"]) {
    Ok(result) => {
        print(result.stdout);          // مرحبا ; rm -rf /
        println(to_string(process_success(&result)));
    },
    Err(error) => println(io_error_to_string(&error)),
};
```

- `process_run(program, args)` — capture stdout and
  stderr separately, inherit stdin/environment/cwd, no
  timeout, 16 MiB cap per captured stream.
- `process_run_with(program, args, &options)` with
  `ProcessOptions` from `process_options_new()`:
  `stdin_text: Option<String>`, `stdin_null`,
  `capture_stdout`, `capture_stderr`,
  `env: List<String>` (`"NAME=value"` entries),
  `env_replace`, `cwd: Option<String>`, `timeout_ms`,
  `max_output`.
- `ProcessResult`: `exit_code: Option<Int>`,
  `signal: Option<Int>`, `timed_out`, `stdout`,
  `stderr`, `stdout_truncated`, `stderr_truncated`.
  Exactly one of `exit_code`/`signal` is `Some` for a
  program that ran (the one exception is a parent that
  had `SIGCHLD` ignored, where the kernel discards the
  status: both are `None` rather than hanging).
- `process_success(&result)` — exited 0 and did not
  time out.

Underneath is one new builtin, in the existing
`IO_BUILTINS` table shape so checker/YIR/LSP wiring is
the same as every other `io_*` facility:

```
io_process_run(program, args, stdin_text, env_entries,
               cwd, timeout_ms, max_output, flags)
    -> Result<List<String>, Int>
```

`Ok([header, stdout, stderr])`, header
`"<exit> <signal> <timed_out> <stdout_trunc>
<stderr_trunc>"`; `Err(errno)` when the program could
not be started. Flags: 1 capture stdout, 2 capture
stderr, 4 feed stdin, 8 stdin `/dev/null`, 16 env
replaces (else overlays), 32 cwd set. Returning the
streams as separate list elements keeps captured output
binary-safe: no length-prefixed slicing of arbitrary
bytes, so invalid UTF-8 output cannot trap.

## Semantics and safety

- **No shell, ever.** `program` is `execve`d directly
  and `args` is the exact argv tail. Shell
  metacharacters in an argument are inert data. A shell
  runs only when named explicitly
  (`process_run(&"/bin/sh", &["-c", "..."])`).
- **PATH resolution** for a bare name (no `/`) happens
  in `std/io.yev` before spawning, against the `PATH`
  from `options.env` if it sets one, else the process
  `PATH`, else `/usr/local/bin:/usr/bin:/bin`. Only
  absolute PATH entries are searched — an empty or
  relative entry would make resolution depend on the
  working directory, so it is skipped (a deliberate
  difference from `execvp`). A candidate must be a
  regular file with an execute bit; no match is
  `IoError::NotFound` without spawning. A name with `/`
  is passed to `execve` exactly as given, relative to
  `options.cwd` when set.
- **Start failures are typed errors, never fake exit
  codes.** The child reports its pre-exec errno (bad
  cwd, missing file, permission) over a `CLOEXEC` pipe;
  EOF on that pipe means exec succeeded. A program that
  ran and exited 127 is distinguishable from one that
  never started.
- **Capture/inherit per stream**, stdin inherit / feed /
  `/dev/null`. Feeding and capturing are multiplexed
  with `poll`, so a child filling its stdout pipe while
  still consuming stdin cannot deadlock the parent.
- **Output caps.** Each captured stream is capped at
  `max_output` (default 16 MiB, hard limit 64 MiB).
  Exceeding the cap truncates the stream to exactly the
  cap, sets its `*_truncated` flag, and `SIGKILL`s the
  child's process group — output size and runtime stay
  bounded even against `yes`-style spewing.
- **Timeout.** `timeout_ms` (0 = none, max 2^31-1): on
  expiry the child's whole process group gets `SIGTERM`,
  then `SIGKILL` after a 200 ms grace (repeated every
  second until reaped), and `timed_out` is true. This
  also covers a grandchild that keeps a captured pipe
  open after the child itself exited.
- **Process group / lifetime.** The child calls
  `setsid` (own session and group, so group kill
  reaches grandchildren), `PR_SET_PDEATHSIG=SIGTERM`
  (with a getppid re-check for the parent-died race),
  unblocks all signals, and resets `SIGPIPE` to
  `SIG_DFL` (the YEV runtime ignores it; an exec'd
  program must see the normal disposition). Trade-off:
  terminal job control is not provided — Ctrl-C does
  not reach an inherit-mode child through the
  foreground group.
- **Fork safety.** Between fork and exec the child
  issues raw syscalls only (x86-64) or
  async-signal-safe libc wrappers (AArch64): no
  allocation, no locks. That is what makes fork safe
  while other runtime threads run. All pipe fds are
  `O_CLOEXEC` and forced above fd 2 before fork, so
  `dup2` onto 0/1/2 is safe even when the parent had a
  std fd closed. Parent pipe ends are nonblocking; the
  child's ends stay blocking (separate open file
  descriptions). Writes to a dead child's stdin get
  `EPIPE`, never `SIGPIPE` death.
- **Caps, validated in std and again in the runtime**
  (`InvalidInput`/`EINVAL`/`E2BIG`): program/cwd
  ≤ 4096 bytes, ≤ 1024 args and ≤ 1024 env entries,
  each ≤ 131072 bytes, argv+env ≤ 1 MiB total,
  `stdin_text` ≤ 64 MiB. A NUL byte in program, an arg,
  an env entry or cwd is rejected, never silently
  truncated to a different value. Env entries must be
  `NAME=value` with a non-empty name. Unknown flag bits
  and feed+null stdin together are `EINVAL`.
- **Sandboxes refuse it.** Build scripts and the plugin
  sandbox always refuse `io_process_run` and every
  `process_*` wrapper, under any permission grant (the
  check runs before the `io_` → storage-write rule
  would misclassify it). Landlock execute confinement
  remains the second line of defence for build scripts.

## Runtime paths

One x86-64 assembly implementation, shared verbatim by
the syscall runtime (`runtime/yev_rt_syscall.s`), the
libc runtime (`runtime/yev_rt.s`, `--linker=cc`) and
the self-host compiler's generated runtime
(`selfhost/compiler.yev`; only the String/List layout
shims differ). The self-host checker and compiler
builtin tables carry `io_process_run:SLSLSIII>D`, so a
self-host-compiled program gets the same builtin.

AArch64 (`runtime/yev_rt_aarch64.s`) is a twin with the
same frame layout and semantics over libc calls that
exist in bionic since API 21 (`fork`, `execve`,
`pipe2`, `poll`, `waitpid`, `kill`, `setsid`, `dup2`,
`chdir`, `prctl`, `sigaction`, `sigprocmask`, `fcntl`)
— no glibc-only symbols. It is assemble-verified with
`clang --target=aarch64-linux-gnu` and its undefined
symbols audited by the check script.

## Verification

`scripts/check_closure69_b.py` (0 failures) runs, on
both x86-64 runtimes: `/bin/echo` with Arabic and
shell-metacharacter arguments, `/bin/false`, explicit
`sh -c` with separate stdout/stderr and exit 3, stdin
feeding (small and 1 MiB, multiplexed), env
overlay/replace, cwd and bad cwd, missing binary,
bare-name PATH resolution (including relative-PATH
refusal), directory and non-executable program,
timeout of `sleep` and of a grandchild-holding shell,
signal reporting (`kill -9 $$`), 5 MB captured output,
truncation at the cap, inherit mode, stdin `/dev/null`,
empty-string argv, and the validation errors. It also
assembles the AArch64 runtime, audits its undefined
symbols, and (unless `SKIP_SELFHOST=1`) builds the
self-host compiler and runs a process probe compiled
by it.

Example: `examples/closure69_b.yev`.

## Honest remainders

- **Android phone proof pending.** The AArch64 code is
  assemble-verified and bionic-symbol-audited here, but
  no phone has run it. Android may also refuse `exec`
  from an app sandbox (SELinux/W^X); that would surface
  as the typed `Err`, and only a device run can settle
  which programs an app may start.
- No streaming/async form: `process_run` waits for
  completion (bounded by timeout/output caps when set).
  A spawn-and-poll handle API is future work, not
  silently approximated here.
- No terminal job control (see above), no
  `argv[0]` override distinct from `program`, and PATH
  resolution is a parent-side check, so a file removed
  between resolution and exec reports the spawn `Err`
  (`ENOENT`) instead of falling through to the next
  PATH entry.
