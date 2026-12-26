#!/usr/bin/env python3
"""M7 packages/tools: import modules, fmt idempotent, lint, new/build/test."""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = os.path.join(ROOT, "target", "debug", "yevc")


def run(cmd, expect=0):
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode == expect, f"{cmd}: {r.stdout} {r.stderr}"
    return r.stdout


def main():
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        # multi-module import
        with open(os.path.join(td, "math.yev"), "w") as f:
            f.write("fn double(x: Int) -> Int { return x * 2; }\n")
        main_yev = os.path.join(td, "main.yev")
        with open(main_yev, "w") as f:
            f.write('import "math.yev";\nfn main() -> Int { println(double(21)); return 0; }\n')
        app = os.path.join(td, "app")
        run([YEVC, "build", main_yev, "-o", app])
        assert run([app]).strip() == "42"
        print("[ok] multi-module import builds and runs (42)")

        # fmt idempotent + still checks, on every example and the lexer
        for rel in ["examples/hello.yev", "examples/fibonacci.yev",
                    "examples/ownership.yev", "selfhost/lexer.yev"]:
            src = os.path.join(ROOT, rel)
            once = run([YEVC, "fmt", src])
            tmp = os.path.join(td, "fmt.yev")
            with open(tmp, "w") as f:
                f.write(once)
            run([YEVC, "check", tmp])
            twice = run([YEVC, "fmt", tmp])
            assert once == twice, rel
        print("[ok] fmt idempotent and formatted code still checks")

        # lint warnings
        lint_yev = os.path.join(td, "lint.yev")
        with open(lint_yev, "w") as f:
            f.write("fn unused_fn() -> Int { return 1; }\n"
                    "fn main() -> Int { let x = 5; return 0; }\n")
        out = run([YEVC, "lint", lint_yev], expect=1)
        assert "unused function" in out and "unused variable" in out, out
        print("[ok] lint reports unused function/variable")

        # project: new -> build -> run -> test -> lockfile
        proj = os.path.join(td, "demo")
        run([YEVC, "new", proj])
        run([YEVC, "build", proj])
        assert run([os.path.join(proj, "build", "demo")]).strip() == "Hello, YEV"
        assert os.path.exists(os.path.join(proj, "yev.lock"))
        out = run([YEVC, "test", proj])
        assert "1/1 tests passed" in out, out
        print("[ok] yevc new/build/test + yev.lock")
    print("\nM7 CHECK PASSED (local packages/tools; no registry yet)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
