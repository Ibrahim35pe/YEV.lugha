# `std/process.yev`

YEV standard library: yev.process (written in YEV).

Run an external program and capture what it did:

import "process.yev";   // path relative to your file

match process_run(["yevc", "check", "main.yev"]) {
Result::Ok(out) => {
println(out.stdout);
eprintln(out.stderr);
println(out.exit_code);
},
Result::Err(e) => println(e.message),
};

With stdin, a deadline, a working directory and extra
environment variables:

var opts = process_options();
opts.stdin_text = "input for the child";
opts.timeout_ms = 5000;
opts.cwd = "/tmp";
opts.extra_env = ["KEY=value"];
let result = process_run_with(["cat"], &opts);

Semantics, pinned:
* No shell is ever involved. argv is handed to
execve exactly as written, so an argument containing
spaces, quotes or ';' is one argument, never code.
* A program name without '/' is looked up in PATH
(opts.search_path, default true); no match is
Err(errno 2), and a same-named file in the current
directory is NOT run unless PATH says so. A name
with '/' is used as written. With search_path
false the name is used as written too.
* stdout and stderr are captured separately and in
full (up to 128 MiB each; past that the child is
killed and the result is Err(errno 27)). Both are
drained while stdin is fed, so a chatty child
cannot deadlock the parent.
* exit_code is the child's code 0..255, or -1 when
the child died by signal; then signal holds the
signal number (otherwise 0).
* timeout_ms 0 (the default) means no deadline. A
deadline kills the child's whole process group
with SIGKILL; timed_out is then true and whatever
output was captured before the kill is kept.
* A program that cannot be started at all (missing,
not executable, bad cwd, ...) is Err(ProcessError)
with the real OS errno -- never a fake exit code.
A program that ran and exited 127 is Ok with
exit_code 127. The two are never confused.
* The child inherits this process's environment;
extra_env entries "KEY=value" are merged over it.
The child runs in its own session with stdin,
stdout and stderr connected to pipes; every other
inherited file descriptor is closed before exec.
* Build scripts and isolated plugins cannot use
this unit: yevc refuses proc_run/process_run by
name there. Ordinary programs are unrestricted --
running a program you named is the point.

The one runtime builtin under this unit is proc_run
(see src/checker.rs); everything above it is YEV.

## Status

**(2) complete except deferred device/platform proof** — component `process`; audit basis: external process capture (stdout/stderr/exit/stdin/timeout); aarch64 runtime assembled, device proof remains (language fix). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/process.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/process.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/process.yev (see docs/std/process.md).
// Build and run: yevc run examples/std/process.yev
// Expected stdout:
// echo-out=hello from echo
// echo-code=0
// err-code=7
// err-text=oops
// stdin-back=fed in
// missing-errno=2
import "../../std/process.yev";

fn main() -> Int {
    match process_run(["echo", "hello from echo"]) {
        Result::Ok(out) => {
            print("echo-out=" + out.stdout);
            println("echo-code=" + to_string(out.exit_code));
        },
        Result::Err(e) => println(e.message),
    };
    match process_run(["/bin/sh", "-c", "echo oops >&2; exit 7"]) {
        Result::Ok(out) => {
            println("err-code=" + to_string(out.exit_code));
            print("err-text=" + out.stderr);
        },
        Result::Err(e) => println(e.message),
    };
    var opts = process_options();
    opts.stdin_text = "fed in";
    opts.timeout_ms = 5000;
    match process_run_with(["cat"], &opts) {
        Result::Ok(out) => println("stdin-back=" + out.stdout),
        Result::Err(e) => println(e.message),
    };
    match process_run(["yevc-no-such-program-xyz"]) {
        Result::Ok(out) => println("unexpected"),
        Result::Err(e) => {
            println("missing-errno=" + to_string(e.errno));
        },
    };
    return 0;
}
```

Output:

```output
echo-out=hello from echo
echo-code=0
err-code=7
err-text=oops
stdin-back=fed in
missing-errno=2
```

## Types

- `struct ProcessOptions`
- `struct ProcessOutput`
- `struct ProcessError`

## Functions

9 top-level functions. Methods on the types above are documented by their declarations in `std/process.yev` and by `yevc doc std/process.yev`.

```text
fn process_options() -> ProcessOptions
fn process_success(output: &ProcessOutput) -> Bool
fn process_status_text(output: &ProcessOutput) -> String
fn process_error_message(errno: Int, program: &String) -> String
fn process_parse_int(text: &String) -> Int
fn process_contains_byte(text: &String, byte: Int) -> Bool
fn process_resolve(program: &String) -> Option<String>
fn process_run(argv: List<String>) -> Result<ProcessOutput, ProcessError>
fn process_run_with(argv: List<String>, options: &ProcessOptions) -> Result<ProcessOutput, ProcessError>
```
