#!/usr/bin/env python3
"""Deep-wave regression: language/generics/closures/platform/class/async,
std library, HTTP server, optimizer differential, self-hosting pieces."""
import os
import socket
import subprocess
import sys
import tempfile
import time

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


def build(src, out, extra=None):
    cmd = [YEVC, "build", src, "-o", out] + (extra or [])
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode == 0, f"{src}: {r.stdout}{r.stderr}"


def run_expected(src, expected_path, env=None, extra=None):
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        binary = os.path.join(td, "bin")
        build(src, binary, extra)
        full_env = dict(os.environ)
        full_env.update(env or {})
        r = subprocess.run([binary], capture_output=True, text=True, env=full_env, timeout=20)
        expected = open(expected_path).read()
        assert r.returncode == 0, f"{src} exit {r.returncode}: {r.stderr}"
        assert r.stdout == expected, f"{src}:\n{r.stdout!r}\n!=\n{expected!r}"
    print(f"[ok] {os.path.relpath(src, ROOT)}")


def main():
    deep = os.path.join(ROOT, "tests", "deep")
    for name in ["01_language", "02_generics", "03_closures", "06_class_async"]:
        run_expected(os.path.join(deep, f"{name}.yev"), os.path.join(deep, f"{name}.expected"))
        run_expected(
            os.path.join(deep, f"{name}.yev"),
            os.path.join(deep, f"{name}.expected"),
            extra=["--opt"],
        )
    run_expected(
        os.path.join(deep, "04_platform.yev"),
        os.path.join(deep, "04_platform.expected"),
        env={"YEV_TEST_VALUE": "from-env"},
    )
    run_expected(
        os.path.join(ROOT, "tests", "engines", "std_extended.yev"),
        os.path.join(ROOT, "tests", "engines", "std_extended.expected"),
    )

    # HTTP server written in YEV, real socket round-trip
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        binary = os.path.join(td, "http")
        build(os.path.join(deep, "05_http_server.yev"), binary)
        proc = subprocess.Popen([binary])
        try:
            deadline = time.time() + 5
            response = b""
            while time.time() < deadline:
                try:
                    with socket.create_connection(("127.0.0.1", 18741), timeout=2) as sock:
                        sock.sendall(b"GET /hello HTTP/1.1\r\nHost: localhost\r\n\r\n")
                        while True:
                            chunk = sock.recv(4096)
                            if not chunk:
                                break
                            response += chunk
                    break
                except OSError:
                    time.sleep(0.05)
            assert b"200 OK" in response, response
            assert b"Hello from YEV HTTP" in response, response
            assert proc.wait(timeout=5) == 0
        finally:
            if proc.poll() is None:
                proc.kill()
    print("[ok] HTTP server (std/http.yev) real socket round-trip")

    # Self-hosting pieces written in YEV
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        parser = os.path.join(td, "parser")
        build(os.path.join(ROOT, "selfhost", "parser.yev"), parser)
        r = subprocess.run(
            [parser, os.path.join(ROOT, "examples", "hello.yev")],
            capture_output=True, text=True, timeout=20,
        )
        assert r.returncode == 0 and "(fn main" in r.stdout, r.stdout + r.stderr
        compiler = os.path.join(td, "compiler")
        build(os.path.join(ROOT, "selfhost", "compiler.yev"), compiler)
        r = subprocess.run(
            [compiler, os.path.join(ROOT, "examples", "fibonacci.yev")],
            capture_output=True, text=True, timeout=20,
        )
        assert r.returncode == 0 and "_start" in r.stdout, r.stdout + r.stderr
        asm = os.path.join(td, "fib.s")
        open(asm, "w").write(r.stdout)
        fib = os.path.join(td, "fib")
        subprocess.run(["cc", "-nostdlib", "-static", asm, "-o", fib], check=True)
        r = subprocess.run([fib], capture_output=True, text=True, timeout=20)
        assert r.stdout.strip() == "55", r.stdout
    print("[ok] selfhost parser.yev + compiler.yev (fibonacci -> 55)")

    # Invalid programs for the new features must be rejected
    invalid = {
        "trait bound": """
            trait Show { fn show(self: &Self) -> String; }
            struct Plain { x: Int }
            fn render<T: Show>(v: &T) -> String { return v.show(); }
            fn main() -> Int { let p: Plain = Plain { x: 1 }; println(render(&p)); return 0; }
        """,
        "generic arity": """
            fn id<T>(x: T) -> T { return x; }
            fn main() -> Int { println(id::<Int, Int>(1)); return 0; }
        """,
        "closure type": """
            fn main() -> Int { let f: fn(Int) -> Int = |x: String| -> Int { return 1; }; println(f(1)); return 0; }
        """,
        "try mismatch": """
            fn f() -> Option<Int> { let x: Int = Result::Ok(1)?; return Option::Some(x); }
            fn main() -> Int { return 0; }
        """,
    }
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        for label, src in invalid.items():
            path = os.path.join(td, "bad.yev")
            open(path, "w").write(src)
            r = subprocess.run([YEVC, "check", path], capture_output=True, text=True)
            assert r.returncode != 0, f"invalid case accepted: {label}"
            print(f"[ok] invalid rejected: {label}")

    # Regression: moving a closure field out of a borrowed place
    # chain (r.hs[0].f through &mut) aliased the stored closure
    # box; dropping the extraction freed it and the second call
    # segfaulted. It must be rejected with E201.
    path = os.path.join(deep, "invalid_borrowed_closure_field.yev")
    r = subprocess.run([YEVC, "check", path], capture_output=True, text=True)
    assert r.returncode != 0 and "E201" in (r.stdout + r.stderr), \
        f"borrowed closure field move not rejected with E201: {r.stdout}{r.stderr}"
    print("[ok] invalid rejected: borrowed closure field move (E201)")

    print("\nDEEP CHECK PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
