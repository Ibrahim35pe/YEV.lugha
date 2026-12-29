#!/usr/bin/env python3
"""Closure69-b: process execution (std/io.yev process_run).

No shell by default, exact argv, capture/inherit per
stream, stdin feed/null, env overlay/replace, cwd,
PATH resolution, timeout with process-group kill,
output caps with truncation, exit/signal reporting,
typed spawn errors. Verified with real programs
(/bin/echo, /bin/false, explicit sh -c, /bin/cat,
/bin/sleep, head) on BOTH x86-64 runtimes (syscall
default and --linker=cc libc), plus AArch64 assemble +
bionic undefined-symbol audit, plus a self-host
compiler probe (SKIP_SELFHOST=1 to skip that part).
Android phone proof remains pending by design.

yevc from YEV_YEVC, target/, ../yev/target/ or PATH.
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


def read(rel):
    return (ROOT / rel).read_text()


# ---- static wiring ----
check("162 std units (no new unit)",
      len(list((ROOT / "std").glob("*.yev"))) == 162)
check("checker builtin table",
      '"io_process_run"' in read("src/checker.rs")
      and '"SLSLSIII"' in read("src/checker.rs"))
check("yir known runtime symbol",
      "yev_rt_io_process_run" in read("src/yir.rs"))
check("lsp builtin + signature",
      "io_process_run" in read("src/lsp.rs"))
for rel in ("runtime/yev_rt_syscall.s", "runtime/yev_rt.s",
            "runtime/yev_rt_aarch64.s"):
    check("runtime symbol in " + rel,
          "yev_rt_io_process_run:" in read(rel))
    check("no shell path baked into " + rel,
          "/bin/sh" not in read(rel))
check("selfhost checker table",
      "io_process_run:SLSLSIII>D" in read("selfhost/checker.yev")
      and "proc_run:LSISL>D" in read("selfhost/checker.yev"))
check("selfhost compiler table + runtime",
      "io_process_run:SLSLSIII>D" in read("selfhost/compiler.yev")
      and "yev_rt_io_process_run" in read("selfhost/compiler.yev")
      and "proc_run:LSISL>D" in read("selfhost/compiler.yev")
      and "yev_rt_proc_run" in read("selfhost/compiler.yev"))
check("std API present",
      all(s in read("std/io.yev") for s in (
          "fn process_run(", "fn process_run_with(",
          "fn process_options_new(", "struct ProcessResult",
          "struct ProcessOptions", "closure69-b")))
check("build scripts refuse process exec",
      'name == "io_process_run" || name.starts_with("process_")'
      in read("src/main.rs"))
check("plugin sandbox refuses process exec",
      'name == "io_process_run"' in read("std/plugin.yev"))
check("docs + example present",
      (ROOT / "docs/closure69-b.md").exists()
      and (ROOT / "examples/closure69_b.yev").exists())

# ---- AArch64 assemble + bionic symbol audit ----
clang = shutil.which("clang")
if clang:
    with tempfile.TemporaryDirectory() as td:
        obj = pathlib.Path(td) / "rt_a64.o"
        r = subprocess.run(
            [clang, "--target=aarch64-linux-gnu", "-c",
             str(ROOT / "runtime/yev_rt_aarch64.s"),
             "-o", str(obj)],
            capture_output=True, text=True, timeout=300)
        check("aarch64 runtime assembles", r.returncode == 0)
        if r.returncode != 0:
            print(r.stderr[:2000])
        else:
            nm = shutil.which("nm")
            if nm:
                r = subprocess.run([nm, str(obj)],
                                   capture_output=True,
                                   text=True, timeout=60)
                undef = {line.split()[-1]
                         for line in r.stdout.splitlines()
                         if " U " in line}
                # Symbols the process block needs; every
                # one exists in bionic since API 21.
                need = {"fork", "execve", "pipe2", "poll",
                        "waitpid", "kill", "setsid", "dup2",
                        "chdir", "prctl", "sigaction",
                        "sigprocmask", "fcntl", "getpid",
                        "getppid", "_exit", "fflush"}
                check("aarch64 process symbols present",
                      need <= undef)
                glibc_only = {"execvpe", "posix_spawn",
                              "posix_spawnp", "gnu_get_libc_version",
                              "__libc_start_main", "backtrace",
                              "dlopen", "getauxval"}
                check("no glibc-only symbols",
                      not (undef & glibc_only))
                check("aarch64 process symbol defined",
                      " T yev_rt_io_process_run" in r.stdout)
else:
    print("skip - no clang for aarch64 assemble check")

# ---- live probe on both x86-64 runtimes ----
PROBE = r'''
import "{root}/std/io.yev";

fn exit_str(result: &ProcessResult) -> String {
    match result.exit_code {
        Some(code) => { return to_string(code); },
        None => { return "none"; },
    };
    return "none";
}

fn sig_str(result: &ProcessResult) -> String {
    match result.signal {
        Some(sig) => { return to_string(sig); },
        None => { return "none"; },
    };
    return "none";
}

fn trimmed(text: &String) -> String {
    var end = text.len();
    while end > 0 && text.byte_at(end - 1) == 10 {
        end = end - 1;
    }
    return text.slice(0, end);
}

fn main() -> Int {
    match process_run(&"/bin/echo", &["مرحبا", "; rm -rf /"]) {
        Ok(r) => {
            println("echo exit=" + &exit_str(&r)
                + " ok=" + &to_string(process_success(&r))
                + " out=" + &trimmed(&r.stdout));
        },
        Err(e) => { println("echo err=" + &io_error_kind(&e)); },
    };
    match process_run(&"/bin/false", &[]) {
        Ok(r) => {
            println("false exit=" + &exit_str(&r)
                + " ok=" + &to_string(process_success(&r)));
        },
        Err(e) => { println("false err=" + &io_error_kind(&e)); },
    };
    match process_run(&"/bin/sh", &["-c", "echo out-line; echo err-line >&2; exit 3"]) {
        Ok(r) => {
            println("sh exit=" + &exit_str(&r)
                + " out=" + &trimmed(&r.stdout)
                + " err=" + &trimmed(&r.stderr));
        },
        Err(e) => { println("sh err=" + &io_error_kind(&e)); },
    };
    var feed = process_options_new();
    feed.stdin_text = Option::Some("hello-stdin\n");
    match process_run_with(&"/bin/cat", &[], &feed) {
        Ok(r) => { println("cat out=" + &trimmed(&r.stdout)); },
        Err(e) => { println("cat err=" + &io_error_kind(&e)); },
    };
    var big = "abcd";
    while big.len() < 1048576 {
        big += big.slice(0, big.len());
    }
    var feed_big = process_options_new();
    feed_big.stdin_text = Option::Some(big.slice(0, big.len()));
    match process_run_with(&"/bin/cat", &[], &feed_big) {
        Ok(r) => {
            var sum = 0;
            var j = 0;
            while j < r.stdout.len() {
                sum = sum + r.stdout.byte_at(j);
                j = j + 1;
            }
            println("big-stdin len=" + &to_string(r.stdout.len())
                + " sum=" + &to_string(sum));
        },
        Err(e) => { println("big-stdin err=" + &io_error_kind(&e)); },
    };
    var overlay = process_options_new();
    overlay.env = ["FOO=bar"];
    match process_run_with(&"/bin/sh", &["-c", "echo \"$FOO|$HOME\""], &overlay) {
        Ok(r) => { println("env-overlay out=" + &trimmed(&r.stdout)); },
        Err(e) => { println("env-overlay err=" + &io_error_kind(&e)); },
    };
    var replace = process_options_new();
    replace.env = ["FOO=bar"];
    replace.env_replace = true;
    match process_run_with(&"/bin/sh", &["-c", "echo \"$FOO|$HOME\""], &replace) {
        Ok(r) => { println("env-replace out=" + &trimmed(&r.stdout)); },
        Err(e) => { println("env-replace err=" + &io_error_kind(&e)); },
    };
    var incwd = process_options_new();
    incwd.cwd = Option::Some("/tmp");
    match process_run_with(&"/bin/sh", &["-c", "pwd"], &incwd) {
        Ok(r) => { println("cwd out=" + &trimmed(&r.stdout)); },
        Err(e) => { println("cwd err=" + &io_error_kind(&e)); },
    };
    var badcwd = process_options_new();
    badcwd.cwd = Option::Some("/nonexistent/yev-no-such-dir");
    match process_run_with(&"/bin/echo", &["x"], &badcwd) {
        Ok(r) => { println("badcwd exit=" + &exit_str(&r)); },
        Err(e) => { println("badcwd err=" + &io_error_kind(&e)); },
    };
    match process_run(&"/nonexistent/yev-no-such-program", &[]) {
        Ok(r) => { println("missing exit=" + &exit_str(&r)); },
        Err(e) => { println("missing err=" + &io_error_kind(&e)); },
    };
    match process_run(&"echo", &["bare-ok"]) {
        Ok(r) => { println("bare out=" + &trimmed(&r.stdout)); },
        Err(e) => { println("bare err=" + &io_error_kind(&e)); },
    };
    match process_run(&"yev-no-such-program-69b", &[]) {
        Ok(r) => { println("bare-missing exit=" + &exit_str(&r)); },
        Err(e) => { println("bare-missing err=" + &io_error_kind(&e)); },
    };
    var relpath = process_options_new();
    relpath.env = ["PATH=relative/bin"];
    match process_run_with(&"echo", &["x"], &relpath) {
        Ok(r) => { println("relative-path out=" + &trimmed(&r.stdout)); },
        Err(e) => { println("relative-path err=" + &io_error_kind(&e)); },
    };
    var ovpath = process_options_new();
    ovpath.env = ["PATH=/bin"];
    match process_run_with(&"echo", &["overlay-path-ok"], &ovpath) {
        Ok(r) => { println("overlay-path out=" + &trimmed(&r.stdout)); },
        Err(e) => { println("overlay-path err=" + &io_error_kind(&e)); },
    };
    match process_run(&"/tmp", &[]) {
        Ok(r) => { println("dir exit=" + &exit_str(&r)); },
        Err(e) => { println("dir err=" + &io_error_kind(&e)); },
    };
    match process_run(&"{nonexec}", &[]) {
        Ok(r) => { println("nonexec exit=" + &exit_str(&r)); },
        Err(e) => { println("nonexec err=" + &io_error_kind(&e)); },
    };
    var slow = process_options_new();
    slow.timeout_ms = 200;
    slow.stdin_null = true;
    let t0 = monotonic_ms();
    match process_run_with(&"/bin/sleep", &["30"], &slow) {
        Ok(r) => {
            println("timeout timed_out=" + &to_string(r.timed_out)
                + " signal=" + &sig_str(&r)
                + " fast=" + &to_string(monotonic_ms() - t0 < 5000));
        },
        Err(e) => { println("timeout err=" + &io_error_kind(&e)); },
    };
    var grand = process_options_new();
    grand.timeout_ms = 300;
    grand.stdin_null = true;
    let t1 = monotonic_ms();
    match process_run_with(&"/bin/sh", &["-c", "sleep 30 & echo started; wait"], &grand) {
        Ok(r) => {
            println("grandchild timed_out=" + &to_string(r.timed_out)
                + " out=" + &trimmed(&r.stdout)
                + " fast=" + &to_string(monotonic_ms() - t1 < 5000));
        },
        Err(e) => { println("grandchild err=" + &io_error_kind(&e)); },
    };
    match process_run(&"/bin/sh", &["-c", "kill -9 $$"]) {
        Ok(r) => {
            println("signal sig=" + &sig_str(&r)
                + " exit=" + &exit_str(&r));
        },
        Err(e) => { println("signal err=" + &io_error_kind(&e)); },
    };
    match process_run(&"/bin/sh", &["-c", "head -c 5000000 /dev/zero"]) {
        Ok(r) => {
            println("large len=" + &to_string(r.stdout.len())
                + " trunc=" + &to_string(r.stdout_truncated)
                + " exit=" + &exit_str(&r));
        },
        Err(e) => { println("large err=" + &io_error_kind(&e)); },
    };
    var capped = process_options_new();
    capped.max_output = 100000;
    let t2 = monotonic_ms();
    match process_run_with(&"/bin/sh", &["-c", "head -c 5000000 /dev/zero"], &capped) {
        Ok(r) => {
            println("trunc len=" + &to_string(r.stdout.len())
                + " trunc=" + &to_string(r.stdout_truncated)
                + " fast=" + &to_string(monotonic_ms() - t2 < 5000));
        },
        Err(e) => { println("trunc err=" + &io_error_kind(&e)); },
    };
    var inherit = process_options_new();
    inherit.capture_stdout = false;
    match process_run_with(&"/bin/echo", &["inherited-marker"], &inherit) {
        Ok(r) => {
            println("inherit out_len=" + &to_string(r.stdout.len())
                + " exit=" + &exit_str(&r));
        },
        Err(e) => { println("inherit err=" + &io_error_kind(&e)); },
    };
    var nullin = process_options_new();
    nullin.stdin_null = true;
    match process_run_with(&"/bin/cat", &[], &nullin) {
        Ok(r) => {
            println("stdin-null out_len=" + &to_string(r.stdout.len())
                + " exit=" + &exit_str(&r));
        },
        Err(e) => { println("stdin-null err=" + &io_error_kind(&e)); },
    };
    match process_run(&"/bin/echo", &["", "x"]) {
        Ok(r) => { println("empty-arg out=[" + &trimmed(&r.stdout) + "]"); },
        Err(e) => { println("empty-arg err=" + &io_error_kind(&e)); },
    };
    var badenv = process_options_new();
    badenv.env = ["NOEQUALS"];
    match process_run_with(&"/bin/echo", &["x"], &badenv) {
        Ok(r) => { println("invalid-env exit=" + &exit_str(&r)); },
        Err(e) => { println("invalid-env err=" + &io_error_kind(&e)); },
    };
    var badtimeout = process_options_new();
    badtimeout.timeout_ms = 0 - 1;
    match process_run_with(&"/bin/echo", &["x"], &badtimeout) {
        Ok(r) => { println("invalid-timeout exit=" + &exit_str(&r)); },
        Err(e) => { println("invalid-timeout err=" + &io_error_kind(&e)); },
    };
    var badmax = process_options_new();
    badmax.max_output = 67108865;
    match process_run_with(&"/bin/echo", &["x"], &badmax) {
        Ok(r) => { println("invalid-max exit=" + &exit_str(&r)); },
        Err(e) => { println("invalid-max err=" + &io_error_kind(&e)); },
    };
    var nul_arg = "a";
    nul_arg += byte_string(0);
    nul_arg += "b";
    match process_run(&"/bin/echo", &[nul_arg.slice(0, nul_arg.len())]) {
        Ok(r) => { println("invalid-nul exit=" + &exit_str(&r)); },
        Err(e) => { println("invalid-nul err=" + &io_error_kind(&e)); },
    };
    return 0;
}
'''

EXPECTED = [
    "echo exit=0 ok=true out=مرحبا ; rm -rf /",
    "false exit=1 ok=false",
    "sh exit=3 out=out-line err=err-line",
    "cat out=hello-stdin",
    "big-stdin len=1048576 sum=103284736",
    "env-overlay out=bar|/home/tester",
    "env-replace out=bar|",
    "cwd out=/tmp",
    "badcwd err=NotFound",
    "missing err=NotFound",
    "bare out=bare-ok",
    "bare-missing err=NotFound",
    "relative-path err=NotFound",
    "overlay-path out=overlay-path-ok",
    "dir err=PermissionDenied",
    "nonexec err=PermissionDenied",
    "timeout timed_out=true signal=15 fast=true",
    "grandchild timed_out=true out=started fast=true",
    "signal sig=9 exit=none",
    "large len=5000000 trunc=false exit=0",
    "trunc len=100000 trunc=true fast=true",
    "inherited-marker",
    "inherit out_len=0 exit=0",
    "stdin-null out_len=0 exit=0",
    "empty-arg out=[ x]",
    "invalid-env err=InvalidInput",
    "invalid-timeout err=InvalidInput",
    "invalid-max err=InvalidInput",
    "invalid-nul err=InvalidInput",
]

yevc = os.environ.get("YEV_YEVC")
if not yevc:
    for cand in (ROOT / "target/release/yevc",
                 ROOT / "target/debug/yevc",
                 ROOT.parent / "yev/target/release/yevc"):
        if cand.exists() and os.access(cand, os.X_OK):
            yevc = str(cand)
            break
if not yevc:
    yevc = shutil.which("yevc")

if not yevc:
    print("skip - no yevc binary found for probe run")
else:
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        nonexec = td / "not-executable"
        nonexec.write_text("echo hi\n")
        nonexec.chmod(0o644)
        probe = td / "probe69b.yev"
        probe.write_text(PROBE.replace("{root}", str(ROOT))
                         .replace("{nonexec}", str(nonexec)))
        env = dict(os.environ)
        env["HOME"] = "/home/tester"
        env["PATH"] = "/usr/local/bin:/usr/bin:/bin"
        for label, extra in (("syscall", []),
                             ("libc", ["--linker=cc"])):
            exe = td / ("probe69b-" + label)
            r = subprocess.run(
                [yevc, "build", str(probe), "-o", str(exe)]
                + extra,
                capture_output=True, text=True, timeout=600,
                cwd=td, env=env)
            check("probe builds (%s runtime)" % label,
                  r.returncode == 0)
            if r.returncode != 0:
                print(r.stderr[-2000:])
                continue
            r = subprocess.run([str(exe)], capture_output=True,
                               text=True, timeout=120,
                               cwd=td, env=env,
                               input="must-not-be-consumed\n")
            got = r.stdout.rstrip("\n").splitlines()
            check("probe exits 0 (%s)" % label,
                  r.returncode == 0)
            if got != EXPECTED:
                for i, (g, e) in enumerate(
                        zip(got, EXPECTED)):
                    if g != e:
                        print("line %d got %r want %r"
                              % (i, g, e))
                print("got %d lines, want %d; stderr %r"
                      % (len(got), len(EXPECTED),
                         r.stderr[:500]))
            check("probe output exact (%s)" % label,
                  got == EXPECTED)
        # aarch64 codegen for the 8-arg builtin assembles
        if clang:
            r = subprocess.run(
                [yevc, "emit-asm-aarch64",
                 str(ROOT / "examples/closure69_b.yev")],
                capture_output=True, text=True, timeout=300,
                cwd=td, env=env)
            check("aarch64 emit-asm for example",
                  r.returncode == 0
                  and "yev_rt_io_process_run" in r.stdout)
            if r.returncode == 0:
                asm = td / "example_a64.s"
                asm.write_text(r.stdout)
                r = subprocess.run(
                    [clang, "--target=aarch64-linux-gnu",
                     "-c", str(asm), "-o",
                     str(td / "example_a64.o")],
                    capture_output=True, text=True,
                    timeout=300, cwd=td, env=env)
                check("aarch64 example assembles",
                      r.returncode == 0)
                if r.returncode != 0:
                    print(r.stderr[:2000])
        # example runs as documented
        r = subprocess.run(
            [yevc, "run", str(ROOT / "examples/closure69_b.yev")],
            capture_output=True, text=True, timeout=300,
            cwd=td, env=env)
        check("example runs", r.returncode == 0
              and "echo: مرحبا ; rm -rf /" in r.stdout
              and "timeout: timed_out=true" in r.stdout)

    # ---- self-host compiler parity ----
    if os.environ.get("SKIP_SELFHOST") == "1":
        print("skip - selfhost probe (SKIP_SELFHOST=1)")
    else:
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            comp = td / "selfhost-compiler"
            r = subprocess.run(
                [yevc, "build",
                 str(ROOT / "selfhost/compiler.yev"),
                 "-o", str(comp)],
                capture_output=True, text=True, timeout=900,
                cwd=td)
            check("selfhost compiler builds",
                  r.returncode == 0)
            if r.returncode != 0:
                print(r.stderr[-2000:])
            else:
                main = td / "main.yev"
                main.write_text(
                    'import "%s/std/io.yev";\n' % ROOT
                    + "fn main() -> Int {\n"
                    + '    match process_run(&"/bin/echo",'
                    + ' &["selfhost-ok", "; inert"]) {\n'
                    + "        Ok(r) => { print(r.stdout); },\n"
                    + '        Err(e) => { println("err="'
                    + " + &io_error_kind(&e)); },\n"
                    + "    };\n"
                    + "    var o = process_options_new();\n"
                    + "    o.timeout_ms = 200;\n"
                    + "    o.stdin_null = true;\n"
                    + '    match process_run_with(&"/bin/sleep",'
                    + ' &["30"], &o) {\n'
                    + '        Ok(r) => { println("timed_out="'
                    + " + &to_string(r.timed_out)); },\n"
                    + '        Err(e) => { println("err="'
                    + " + &io_error_kind(&e)); },\n"
                    + "    };\n"
                    + '    match proc_run(["/bin/echo",'
                    + ' "proc-ok"], &"", 0, &"", []) {\n'
                    + "        Ok(parts) => { print(parts[0]);"
                    + ' println("proc_exit=" + &parts[2]); },\n'
                    + '        Err(errno) => { println("err="'
                    + " + &to_string(errno)); },\n"
                    + "    };\n"
                    + '    match proc_run(["/nonexistent/yev-nope"],'
                    + ' &"", 0, &"", []) {\n'
                    + '        Ok(parts) => { println("unexpected"); },\n'
                    + '        Err(errno) => { println("missing="'
                    + " + &to_string(errno)); },\n"
                    + "    };\n"
                    + "    return 0;\n}\n")
                asm = td / "prog.s"
                r = subprocess.run(
                    [str(comp), str(main), str(asm)],
                    capture_output=True, text=True,
                    timeout=900, cwd=td)
                check("selfhost compiles process probe",
                      r.returncode == 0)
                if r.returncode != 0:
                    print(r.stderr[-2000:])
                else:
                    cc = shutil.which("cc") or shutil.which("gcc")
                    exe = td / "prog"
                    r = subprocess.run(
                        [cc, "-nostdlib", "-static", str(asm),
                         "-o", str(exe)],
                        capture_output=True, text=True,
                        timeout=300, cwd=td)
                    check("selfhost probe links",
                          r.returncode == 0)
                    if r.returncode != 0:
                        print(r.stderr[-2000:])
                    else:
                        r = subprocess.run(
                            [str(exe)], capture_output=True,
                            text=True, timeout=120, cwd=td)
                        check("selfhost probe runs process",
                              r.returncode == 0
                              and r.stdout ==
                              "selfhost-ok ; inert\n"
                              "timed_out=true\n"
                              "proc-ok\n"
                              "proc_exit=0\n"
                              "missing=2\n")
                        if r.stdout != ("selfhost-ok ; inert\n"
                                        "timed_out=true\n"
                                        "proc-ok\n"
                                        "proc_exit=0\n"
                                        "missing=2\n"):
                            print("selfhost stdout %r stderr %r"
                                  % (r.stdout, r.stderr[:500]))

print("FAILURES:", len(fails))
sys.exit(1 if fails else 0)
