#!/usr/bin/env python3
"""Self-hosted compiler (selfhost/compiler.yev) checks.

Builds the self-hosted compiler with Stage 0 (yevc), then for each
positive program: compiles it with the self-hosted compiler,
assembles/links the emitted x86-64 assembly with as+ld, runs it,
and compares stdout/stderr/exit code against the same program
built by Stage 0 (differential testing). Negative programs must
be rejected. Finally the fixed-point check: the self-hosted
compiler compiles its own source, the result is assembled and
compiles the same source again, and the two assembly outputs
must be byte-identical.

Run from the repository root:
    python3 tests/engines/selfhost_spec_check.py
"""

import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
YEVC = os.path.join(ROOT, "target", "debug", "yevc")

POSITIVE = [
    "tests/engines/selfhost_spec_strings.yev",
    "tests/engines/selfhost_spec_lists.yev",
    "tests/engines/selfhost_spec_struct_enum.yev",
    "tests/engines/selfhost_spec_option_result.yev",
    "tests/engines/selfhost_spec_control.yev",
    "tests/engines/selfhost_spec_builtins.yev",
    "examples/hello.yev",
    "examples/fibonacci.yev",
    "examples/ownership.yev",
    "tests/acceptance/valid/01_hello.yev",
    "tests/acceptance/valid/02_arithmetic.yev",
    "tests/acceptance/valid/03_control.yev",
    "tests/acceptance/valid/04_struct_enum_match.yev",
    "tests/acceptance/valid/05_option_result.yev",
    "tests/acceptance/valid/06_ownership_list.yev",
]

# (program, stderr substring, stage0_also_rejects)
NEGATIVE = [
    ("tests/engines/selfhost_spec_neg_type.yev",
     "type mismatch", True),
    ("tests/engines/selfhost_spec_neg_unknown.yev",
     "unknown name", True),
    ("tests/engines/selfhost_spec_neg_qualified.yev",
     "qualified variant pattern", True),
    # Float is valid Stage 0 YEV but outside the self-hosted
    # compiler's subset; it must say so, not miscompile.
    ("tests/engines/selfhost_spec_neg_float.yev",
     "compiler subset", False),
]

ENV = dict(os.environ, YEV_SELFHOST_SPEC_X="env-value")
ARGS = ["spec-arg"]
STDIN = "typed line\n"

failures = []


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=180, **kw)


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name +
          ((" -- " + detail) if detail and not ok else ""))
    if not ok:
        failures.append(name)


def assemble(asm, out, tmp):
    obj = out + ".o"
    r = run(["as", asm, "-o", obj])
    if r.returncode != 0:
        return r
    return run(["ld", obj, "-o", out])


def main():
    if not os.path.exists(YEVC):
        r = run(["cargo", "build"], cwd=ROOT)
        if r.returncode != 0:
            print(r.stdout, r.stderr)
            return 1
    tmp = tempfile.mkdtemp(prefix="yev-selfhost-spec-")
    compiler1 = os.path.join(tmp, "compiler1")
    r = run([YEVC, "build", "selfhost/compiler.yev", "-o", compiler1],
            cwd=ROOT)
    check("stage0 builds selfhost/compiler.yev", r.returncode == 0,
          r.stderr)
    if r.returncode != 0:
        return 1

    for rel in POSITIVE:
        name = os.path.basename(rel)
        src = os.path.join(ROOT, rel)
        asm = os.path.join(tmp, name + ".s")
        exe = os.path.join(tmp, name + ".bin")
        r = run([compiler1, src, asm], cwd=ROOT)
        if r.returncode != 0:
            check(name + " selfhost compiles", False, r.stderr)
            continue
        r = assemble(asm, exe, tmp)
        if r.returncode != 0:
            check(name + " assembles/links", False, r.stderr)
            continue
        got = run([exe] + ARGS, env=ENV, input=STDIN)
        ref_exe = os.path.join(tmp, name + ".ref")
        r = run([YEVC, "build", rel, "-o", ref_exe], cwd=ROOT)
        if r.returncode != 0:
            check(name + " stage0 builds", False, r.stderr)
            continue
        want = run([ref_exe] + ARGS, env=ENV, input=STDIN)
        check(name + " matches stage0",
              (got.stdout, got.stderr, got.returncode) ==
              (want.stdout, want.stderr, want.returncode),
              "got %r/%r/%d want %r/%r/%d" % (
                  got.stdout, got.stderr, got.returncode,
                  want.stdout, want.stderr, want.returncode))

    for rel, needle, stage0_rejects in NEGATIVE:
        name = os.path.basename(rel)
        src = os.path.join(ROOT, rel)
        r = run([compiler1, src, os.path.join(tmp, name + ".s")],
                cwd=ROOT)
        check(name + " rejected by selfhost compiler",
              r.returncode != 0 and needle in r.stderr,
              "rc=%d stderr=%r" % (r.returncode, r.stderr))
        if stage0_rejects:
            r = run([YEVC, "check", rel], cwd=ROOT)
            check(name + " also rejected by stage0",
                  r.returncode != 0, "rc=%d" % r.returncode)

    # Fixed point: compiler1 -> compiler2.s -> compiler2 ->
    # compiler3.s; compiler2.s and compiler3.s must be identical.
    src = os.path.join(ROOT, "selfhost", "compiler.yev")
    asm2 = os.path.join(tmp, "compiler2.s")
    asm3 = os.path.join(tmp, "compiler3.s")
    exe2 = os.path.join(tmp, "compiler2")
    r = run([compiler1, src, asm2], cwd=ROOT)
    check("selfhost compiler compiles its own source",
          r.returncode == 0, r.stderr)
    if r.returncode == 0:
        r = assemble(asm2, exe2, tmp)
        check("compiler2 assembles/links", r.returncode == 0,
              r.stderr)
    if r.returncode == 0:
        r = run([exe2, src, asm3], cwd=ROOT)
        check("compiler2 compiles the same source",
              r.returncode == 0, r.stderr)
        if r.returncode == 0:
            with open(asm2, "rb") as f:
                a = f.read()
            with open(asm3, "rb") as f:
                b = f.read()
            check("fixed point: compiler2.s == compiler3.s "
                  "(%d bytes)" % len(a), a == b)
        # compiler2 must also compile and run a feature program.
        feat = os.path.join(
            ROOT, "tests/engines/selfhost_spec_struct_enum.yev")
        fasm = os.path.join(tmp, "feat2.s")
        fexe = os.path.join(tmp, "feat2.bin")
        r = run([exe2, feat, fasm], cwd=ROOT)
        ok = r.returncode == 0
        if ok:
            r = assemble(fasm, fexe, tmp)
            ok = r.returncode == 0
        if ok:
            got = run([fexe], env=ENV, input=STDIN)
            ok = got.returncode == 0 and "45" in got.stdout
        check("compiler2 compiles+runs struct/enum program", ok)

    print()
    if failures:
        print("FAILED: %d check(s): %s" % (len(failures), failures))
        return 1
    print("ALL SELFHOST SPEC CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
