#!/usr/bin/env python3
"""Self-host wave 9 track 2 check: actor execution in the
YEV-written parser/checker/compiler, differentially against
Stage 0 (docs/deepen9-selfhost.md).

Scope: actor declarations (plain and generic), tell/ask,
spawn/stop/is_stopped/mailbox_len/mailbox_capacity, final
state through join/await, extra inherent/trait methods on
the handle, plus the tuple support spawn rests on (types,
literals, .0/.1, destructuring, patterns).

Valid programs: byte-identical stdout/stderr/exit through
Stage 0 and the self compiler, accepted by self checker and
parser. Invalid programs: rejected by Stage 0, self checker
(frozen code) and self compiler. Subset: lazy generators,
CancelToken/cancellation, channels, Float, type aliases,
defer/guard and default/named arguments remain clear subset
rejections. Stage 0 defects asserted as such, not copied:
panic/exit inside a handler and an unjoined actor at main
return hang or are swallowed by Stage 0, and a generic actor
handle as a plain function parameter crashes Stage 0's YIR
lowering; the self compiler exits/runs correctly.
Byte-identical fixed point; gen-2 compiles and runs an
actor program.

Run:  python3 scripts/check_deepen9_selfhost.py
Env:  YEVC=/path/to/yevc  SKIP_FIXED_POINT=1
"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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


YEVC = Path(os.environ.get("YEVC", ROOT / "target/debug/yevc"))
FAILURES = []
CHECKS = 0


def check(name, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"ok {CHECKS} - {name}")
    else:
        print(f"FAIL {CHECKS} - {name} {detail}")
        FAILURES.append(name)


def run(cmd, timeout=120):
    try:
        r = subprocess.run([str(c) for c in cmd],
                           capture_output=True, text=True,
                           timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode() if isinstance(e.stdout, bytes) \
            else (e.stdout or "")
        err = e.stderr.decode() if isinstance(e.stderr, bytes) \
            else (e.stderr or "")
        return "timeout", out, err


class Harness:
    def __init__(self, tmp):
        self.tmp = Path(tmp)
        self.n = 0
        self.tools = {}
        for tool in ("parser", "checker", "compiler"):
            out = self.tmp / tool
            rc, _, err = run([YEVC, "build",
                              ROOT / f"selfhost/{tool}.yev",
                              "-o", out])
            if rc != 0:
                print(f"cannot build selfhost/{tool}.yev:\n{err}")
                sys.exit(1)
            self.tools[tool] = out

    def src(self, text):
        self.n += 1
        path = self.tmp / f"case{self.n}.yev"
        path.write_text(text)
        return path

    def build_self(self, path):
        asm = self.tmp / f"case{self.n}.s"
        rc, _, err = run([self.tools["compiler"], path, asm])
        if rc != 0:
            return None, err
        exe = self.tmp / f"case{self.n}_self"
        rc, _, err = run(["cc", "-nostdlib", "-static", asm,
                          "-o", exe])
        if rc != 0:
            return None, err
        return exe, ""

    def valid(self, name, text, expected_out):
        path = self.src(text)
        rc, out, err = run([self.tools["parser"], path,
                            "--compact"])
        check(f"{name}: parser accepts", rc == 0,
              err.strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker accepts", rc == 0,
              (out + err).strip()[:300])
        exe0 = self.tmp / f"case{self.n}_stage0"
        rc, _, err = run([YEVC, "build", path, "-o", exe0])
        check(f"{name}: stage0 builds", rc == 0,
              err.strip()[:300])
        if rc != 0:
            return
        rc0, out0, err0 = run([exe0], timeout=15)
        exe1, err = self.build_self(path)
        check(f"{name}: self compiler builds+links",
              exe1 is not None, err.strip()[:300])
        if exe1 is None:
            return
        rc1, out1, err1 = run([exe1], timeout=15)
        check(f"{name}: stdout expected", out1 == expected_out,
              f"got {out1!r} want {expected_out!r}")
        check(f"{name}: identical to stage0",
              (out1, err1, rc1) == (out0, err0, rc0),
              f"self {(out1, err1, rc1)!r} "
              f"stage0 {(out0, err0, rc0)!r}")

    def concurrent(self, name, text, expected_out, bound_s):
        # Two sleeping tasks must overlap: elapsed wall time
        # for the self-compiled program stays well under the
        # sequential bound (proof of real threads, not eager
        # or synchronous execution).
        path = self.src(text)
        exe1, err = self.build_self(path)
        check(f"{name}: self compiler builds+links",
              exe1 is not None, err.strip()[:300])
        if exe1 is None:
            return
        t0 = time.monotonic()
        rc1, out1, err1 = run([exe1], timeout=15)
        elapsed = time.monotonic() - t0
        check(f"{name}: stdout expected",
              (rc1, out1) == (0, expected_out),
              f"rc={rc1} out={out1!r} err={err1!r}")
        check(f"{name}: tasks overlap ({elapsed:.2f}s "
              f"< {bound_s}s)", elapsed < bound_s)

    def invalid(self, name, text, code=None):
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 rejects", rc != 0,
              (out + err).strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        ok = rc != 0 and (code is None or code in err)
        check(f"{name}: self checker rejects"
              + (f" {code}" if code else ""), ok,
              (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler rejects", rc != 0,
              err.strip()[:200])

    def subset(self, name, text, needle):
        # Stage 0 and self checker accept; self compiler
        # subset-rejects clearly.
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 accepts (subset limit)",
              rc == 0, (out + err).strip()[:300])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker accepts (subset limit)",
              rc == 0, (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler subset-rejects",
              rc != 0 and needle in err, err.strip()[:300])

    def subset_all(self, name, text):
        # Stage 0 accepts; self checker and self compiler
        # both reject clearly (feature outside the self-host
        # subset in both tools).
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 accepts (subset limit)",
              rc == 0, (out + err).strip()[:300])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker rejects (subset limit)",
              rc != 0, (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler rejects (subset limit)",
              rc != 0, err.strip()[:300])

    def gap(self, name, text):
        # Named gap: Stage 0 and self checker reject; the
        # self compiler alone accepts (ownership is checker
        # territory; defaults compile at literal sites only).
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 rejects (named gap)", rc != 0,
              (out + err).strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker rejects (named gap)",
              rc != 0, (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler accepts (named gap)",
              rc == 0, err.strip()[:200])

    def stage0_defect(self, name, text, want_rc, want_out,
                      want_err="", stage0_build_fails=False):
        # Named Stage 0 defect, not copied: Stage 0 hangs in
        # join or loses the exit code; the self compiler
        # exits promptly with the correct code/output.
        path = self.src(text)
        exe0 = self.tmp / f"case{self.n}_stage0"
        rc, out, err = run([YEVC, "build", path, "-o", exe0])
        if stage0_build_fails:
            check(f"{name}: stage0 build crashes (defect)",
                  rc != 0, (out + err).strip()[:200])
            rc = -1
        else:
            check(f"{name}: stage0 builds (defect)", rc == 0,
                  (out + err).strip()[:200])
        if rc == 0:
            rc0, out0, err0 = run([exe0], timeout=3)
            check(f"{name}: stage0 hangs/loses exit (defect)",
                  (rc0, out0, err0) != (want_rc, want_out,
                                         want_err),
                  f"stage0 {(rc0, out0, err0)!r}")
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker accepts (defect)",
              rc == 0, (out + err).strip()[:300])
        exe1, err = self.build_self(path)
        check(f"{name}: self compiler builds+links (defect)",
              exe1 is not None, err.strip()[:300])
        if exe1 is None:
            return
        rc1, out1, err1 = run([exe1], timeout=5)
        check(f"{name}: self exits correctly (defect)",
              (rc1, out1, err1) == (want_rc, want_out,
                                     want_err),
              f"self {(rc1, out1, err1)!r}")


def main():
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as tmp:
        h = Harness(tmp)

        # ---- parser S-expression forms ----
        path = h.src(
            "actor Counter { count: Int, "
            "fn inc(self: &mut Self, by: Int) -> Unit { "
            "self.count = self.count + by; } }\n"
            "actor Store<T> { value: T }\n"
            "fn main() -> Int { "
            "let (c, done) = Counter::spawn(4, 0); "
            "let p = (1, 2); println(p.0); return 0; }\n")
        rc, out, err = run([h.tools["parser"], path,
                            "--compact"])
        for frag in ("(actor Counter", "(field count Int)",
                     "(actor Store (type-params (T))",
                     "(let-tuple (names c done)",
                     "(qualified Counter spawn)"):
            check(f"parser form {frag}", rc == 0 and frag in out,
                  (out + err).strip()[:300])

        C = ("actor Counter { count: Int, "
             "fn inc(self: &mut Self, by: Int) -> Unit { "
             "self.count = self.count + by; } "
             "fn get(self: &Self) -> Int { "
             "return self.count; } } ")
        # ---- valid actors ----
        h.valid("counter", C +
                "fn main() -> Int { "
                "let (c, done) = Counter::spawn(4, 10); "
                "println(c.inc(5)); println(c.inc(7)); "
                "println(c.get()); "
                "println(c.mailbox_capacity()); "
                "println(c.stop()); println(c.stop()); "
                "println(c.is_stopped()); "
                "println(c.inc(1)); "
                "println(done.join().count); return 0; }",
                "true\ntrue\n22\n4\ntrue\nfalse\ntrue\n"
                "false\n22\n")
        h.valid("empty-actor",
                "actor E { fn ping(self: &Self) -> Int { "
                "return 1; } } fn main() -> Int { "
                "let (e, d) = E::spawn(1); println(e.ping()); "
                "e.stop(); d.join(); return 0; }", "1\n")
        h.valid("no-handlers",
                "actor E { x: Int } fn main() -> Int { "
                "let (e, d) = E::spawn(1, 9); e.stop(); "
                "println(d.join().x); return 0; }", "9\n")
        h.valid("ask-unit-tuple",
                "actor E { fn f(self: &Self) -> () { "
                "return (); } } fn main() -> Int { "
                "let (e, d) = E::spawn(1); let u = e.f(); "
                "println(1); e.stop(); d.join(); return 0; }",
                "1\n")
        h.valid("self-call", C +
                "fn main() -> Int { "
                "let (c, d) = Counter::spawn(4, 0); "
                "c.inc(3); println(c.get()); c.stop(); "
                "println(d.join().count); return 0; }",
                "3\n3\n")
        h.valid("handler-calls-handler",
                "actor C { n: Int, "
                "fn inc(self: &mut Self) -> Unit { "
                "self.n = self.n + 1; } "
                "fn twice(self: &mut Self) -> Unit { "
                "self.inc(); self.inc(); } "
                "fn get(self: &Self) -> Int { return self.n; } "
                "} fn main() -> Int { "
                "let (c, d) = C::spawn(4, 0); c.twice(); "
                "println(c.get()); c.stop(); "
                "println(d.join().n); return 0; }", "2\n2\n")
        h.valid("impl-extra",
                "actor C { n: Int, "
                "fn get(self: &Self) -> Int { return self.n; } "
                "} impl C { "
                "fn get2(self: Self) -> Int { "
                "return self.get() + 1; } "
                "fn make() -> Int { return 7; } } "
                "fn main() -> Int { "
                "let (c, d) = C::spawn(2, 4); "
                "println(c.get2()); println(C::make()); "
                "c.stop(); d.join(); return 0; }", "5\n7\n")
        h.valid("trait-impl",
                "trait G { fn g(self: Self) -> Int; } "
                "actor C { n: Int, "
                "fn get(self: &Self) -> Int { return self.n; } "
                "} impl G for C { "
                "fn g(self: Self) -> Int { "
                "return self.get() * 2; } } "
                "fn main() -> Int { "
                "let (c, d) = C::spawn(2, 4); "
                "println(c.g()); c.stop(); d.join(); "
                "return 0; }", "8\n")
        h.valid("generic-two-instantiations",
                "actor Store<T> { value: T, "
                "fn set(self: &mut Self, v: T) -> Unit { "
                "self.value = v; } "
                "fn echo(self: &Self, v: T) -> T { "
                "return v; } } "
                "fn main() -> Int { "
                "let (a, da) = Store::spawn(2, \"hi\"); "
                "let (b, db) = Store::spawn(2, 41); "
                "a.set(\"yo\"); b.set(42); "
                "println(a.echo(\"z\")); "
                "println(b.echo(7)); a.stop(); b.stop(); "
                "println(da.join().value); "
                "println(db.join().value); return 0; }",
                "z\n7\nyo\n42\n")
        h.valid("generic-two-params",
                "actor Pair<A, B> { a: A, b: B, "
                "fn set_a(self: &mut Self, v: A) -> Unit { "
                "self.a = v; } } "
                "fn main() -> Int { "
                "let (p, d) = Pair::spawn(2, 3, \"x\"); "
                "p.set_a(4); p.stop(); let s = d.join(); "
                "println(s.a); println(s.b); return 0; }",
                "4\nx\n")
        h.valid("generic-impl-extra",
                "actor S<T> { v: T, "
                "fn label(self: &Self) -> String { "
                "return \"lab\"; } } "
                "impl S { fn label2(self: Self) -> String { "
                "return self.label(); } } "
                "fn main() -> Int { "
                "let (s, d) = S::spawn(2, \"x\"); "
                "println(s.label2()); s.stop(); "
                "println(d.join().v); return 0; }",
                "lab\nx\n")
        h.valid("handle-in-struct", C +
                "struct H { c: Counter } "
                "fn main() -> Int { "
                "let (c, d) = Counter::spawn(2, 3); "
                "let h = H { c: c }; println(h.c.get()); "
                "c.stop(); d.join(); return 0; }", "3\n")
        h.valid("handle-list-option", C +
                "fn main() -> Int { "
                "let (c, d) = Counter::spawn(2, 3); "
                "let xs = [c, c]; println(xs[1].get()); "
                "let o: Option<Counter> = "
                "Option::Some(c); "
                "match o { Some(x) => println(x.get()), "
                "None => println(0), }; "
                "c.stop(); d.join(); return 0; }", "3\n3\n")
        h.valid("closure-capture", C +
                "fn main() -> Int { "
                "let (c, d) = Counter::spawn(4, 0); "
                "let f = || -> Int { c.inc(2); "
                "return c.get(); }; println(f()); "
                "c.stop(); d.join(); return 0; }", "2\n")
        h.valid("payloads",
                "struct P { x: Int } enum E { A(Int), B } "
                "actor C { total: Int, "
                "fn add(self: &mut Self, p: P, e: E, "
                "xs: List<Int>, t: (Int, String)) -> Unit { "
                "self.total = self.total + p.x + xs[0] + t.0; "
                "} fn get(self: &Self) -> Int { "
                "return self.total; } } "
                "fn main() -> Int { "
                "let (c, d) = C::spawn(2, 0); "
                "c.add(P { x: 1 }, E::A(9), [2, 3], "
                "(4, \"s\")); println(c.get()); "
                "c.stop(); d.join(); return 0; }", "7\n")
        h.valid("fn-task-handle-payload",
                "actor C { n: Int, "
                "fn get(self: &Self) -> Int { return self.n; } "
                "} async fn seven() -> Int { return 7; } "
                "actor D { fn run(self: &Self, "
                "f: fn(Int) -> Int, t: Task<Int>, c: C) "
                "-> Int { return f(t.join()) + c.get(); } } "
                "fn main() -> Int { "
                "let (c, dc) = C::spawn(2, 1); "
                "let (d, dd) = D::spawn(2); "
                "println(d.run(|x: Int| -> Int { "
                "return x * 2; }, seven(), c)); "
                "d.stop(); c.stop(); dd.join(); dc.join(); "
                "return 0; }", "15\n")
        h.valid("spawn-in-handler",
                "actor Inner { n: Int, "
                "fn get(self: &Self) -> Int { return self.n; } "
                "} actor Outer { "
                "fn go(self: &Self) -> Int { "
                "let (i, d) = Inner::spawn(2, 5); "
                "let v = i.get(); i.stop(); d.join(); "
                "return v; } } fn main() -> Int { "
                "let (o, d) = Outer::spawn(2); "
                "println(o.go()); o.stop(); d.join(); "
                "return 0; }", "5\n")
        h.valid("task-in-handler",
                "async fn f() -> Int { return 3; } "
                "actor C { fn go(self: &Self) -> Int { "
                "return f().join() + 1; } } "
                "fn main() -> Int { "
                "let (c, d) = C::spawn(2); "
                "println(c.go()); c.stop(); d.join(); "
                "return 0; }", "4\n")
        h.valid("recursive-handler",
                "actor C { fn fib(self: &Self, n: Int) "
                "-> Int { if n < 2 { return n; } "
                "return self.fib(n - 1) + self.fib(n - 2); } "
                "} fn main() -> Int { "
                "let (c, d) = C::spawn(2); "
                "println(c.fib(10)); c.stop(); d.join(); "
                "return 0; }", "55\n")
        h.valid("many-fields-params",
                "actor C { a: Int, b: Int, c: Int, d: Int, "
                "e: Int, f: Int, g: Int, h: Int, "
                "fn sum(self: &Self, x: Int, y: Int, z: Int, "
                "w: Int, v: Int, u: Int, t: Int, s: Int) "
                "-> Int { return self.a + self.b + self.c "
                "+ self.d + self.e + self.f + self.g + self.h "
                "+ x + y + z + w + v + u + t + s; } } "
                "fn main() -> Int { "
                "let (c, d) = C::spawn(2, 1, 2, 3, 4, 5, 6, "
                "7, 8); println(c.sum(1, 2, 3, 4, 5, 6, 7, "
                "8)); c.stop(); d.join(); return 0; }",
                "72\n")
        h.valid("async-main-await-done", C +
                "async fn main() -> Int { "
                "let (c, d) = Counter::spawn(2, 9); "
                "println(c.get()); c.stop(); "
                "println((await d).count); return 0; }",
                "9\n9\n")
        h.valid("generic-fn-handle", C +
                "fn id<T>(x: T) -> T { return x; } "
                "fn main() -> Int { "
                "let (c, d) = Counter::spawn(2, 6); "
                "println(id(c).get()); c.stop(); d.join(); "
                "return 0; }", "6\n")
        h.valid("handle-return", C +
                "fn give(c: Counter) -> Counter { return c; } "
                "fn main() -> Int { "
                "let (c, d) = Counter::spawn(2, 4); "
                "println(give(c).get()); c.stop(); d.join(); "
                "return 0; }", "4\n")
        h.valid("spawn-stored", C +
                "fn main() -> Int { "
                "let r = Counter::spawn(2, 8); "
                "println(r.0.get()); r.0.stop(); "
                "println(r.1.join().count); return 0; }",
                "8\n8\n")
        h.valid("final-state-write",
                "actor C { n: Int } fn main() -> Int { "
                "let (c, d) = C::spawn(2, 1); c.stop(); "
                "var s = d.join(); s.n = 9; println(s.n); "
                "return 0; }", "9\n")
        h.valid("eval-order",
                "fn side(x: Int) -> Int { println(x); "
                "return x; } " + C +
                "fn main() -> Int { "
                "let (c, d) = Counter::spawn(side(2), "
                "side(10)); c.inc(side(1)); "
                "println(c.get()); c.stop(); d.join(); "
                "return 0; }", "2\n10\n1\n11\n")
        h.valid("graceful-drain",
                "actor C { n: Int, "
                "fn inc(self: &mut Self) -> Unit { "
                "sleep_ms(50); self.n = self.n + 1; } } "
                "fn main() -> Int { "
                "let (c, d) = C::spawn(8, 0); "
                "c.inc(); c.inc(); c.inc(); "
                "println(c.stop()); println(d.join().n); "
                "return 0; }", "true\n3\n")
        h.valid("ask-before-stop",
                "actor C { n: Int, "
                "fn slow(self: &mut Self) -> Unit { "
                "sleep_ms(100); self.n = 5; } "
                "fn get(self: &Self) -> Int { return self.n; } "
                "} async fn ask(c: C) -> Int { "
                "return c.get(); } fn main() -> Int { "
                "let (c, d) = C::spawn(8, 0); c.slow(); "
                "let t = ask(c); sleep_ms(20); c.stop(); "
                "println(t.join()); println(d.join().n); "
                "return 0; }", "5\n5\n")
        h.valid("backpressure",
                "actor C { n: Int, "
                "fn inc(self: &mut Self) -> Unit { "
                "sleep_ms(30); self.n = self.n + 1; } "
                "fn get(self: &Self) -> Int { return self.n; } "
                "} fn main() -> Int { "
                "let (c, d) = C::spawn(1, 0); var i = 0; "
                "while i < 10 { c.inc(); i = i + 1; } "
                "println(c.get()); c.stop(); "
                "println(d.join().n); return 0; }",
                "10\n10\n")
        h.valid("multi-producer",
                "actor C { n: Int, "
                "fn inc(self: &mut Self) -> Unit { "
                "self.n = self.n + 1; } "
                "fn get(self: &Self) -> Int { return self.n; } "
                "} async fn prod(c: C, k: Int) -> Unit { "
                "var i = 0; while i < k { c.inc(); "
                "i = i + 1; } } fn main() -> Int { "
                "let (c, d) = C::spawn(4, 0); "
                "let a = prod(c, 250); let b = prod(c, 250); "
                "let e = prod(c, 250); let f = prod(c, 250); "
                "a.join(); b.join(); e.join(); f.join(); "
                "println(c.get()); c.stop(); d.join(); "
                "return 0; }", "1000\n")
        h.valid("mailbox-len",
                "actor C { fn slow(self: &Self) -> Unit { "
                "sleep_ms(200); } } fn main() -> Int { "
                "let (c, d) = C::spawn(8); "
                "c.slow(); c.slow(); c.slow(); sleep_ms(50); "
                "println(c.mailbox_len()); "
                "println(c.mailbox_capacity()); "
                "println(c.is_stopped()); c.stop(); d.join(); "
                "return 0; }", "2\n8\nfalse\n")
        h.valid("capacity-panic",
                "actor C { } fn main() -> Int { "
                "let (c, d) = C::spawn(0); return 0; }", "")
        h.valid("ask-stopped-panic",
                "actor C { fn get(self: &Self) -> Int { "
                "return 1; } } fn main() -> Int { "
                "let (c, d) = C::spawn(2); c.stop(); "
                "d.join(); println(c.get()); return 0; }", "")

        # ---- valid tuples ----
        h.valid("tuple-forms",
                "fn f(p: (Int, String)) -> (String, Int) { "
                "let (a, b) = p; return (b, a); } "
                "fn main() -> Int { let a = (5,); "
                "println(a.0); let u = (); "
                "match u { () => println(1), }; "
                "let r = f((2, \"x\")); println(r.0); "
                "println(r.1); let xs = [(1, 2), (3, 4)]; "
                "println(xs[1].0 + xs[1].1); return 0; }",
                "5\n1\nx\n2\n7\n")
        h.valid("tuple-assign",
                "fn main() -> Int { var q = (5, (6, 7)); "
                "q.0 += 1; q.1 .0 = 60; println(q.0); "
                "println(q.1 .0); println(q.1 .1); "
                "return 0; }", "6\n60\n7\n")
        h.valid("tuple-destructure",
                "fn main() -> Int { "
                "var (a, _, c) = (1, 2, 3); a = a + c; "
                "println(a); let (x, (y, z)) = (4, (5, 6)); "
                "println(x + y + z); return 0; }",
                "4\n15\n")
        h.valid("tuple-patterns",
                "fn main() -> Int { let p = (1, (2, 3)); "
                "match p { (a, (b, c)) if a > 0 => "
                "println(a + b + c), _ => println(0), }; "
                "if let (x, y) = (4, 5) { println(x + y); } "
                "match (3, 4) { t @ (m, n) => "
                "println(m + n + t.0), }; return 0; }",
                "6\n9\n10\n")
        h.valid("tuple-while-let",
                "fn main() -> Int { var i = 0; "
                "while let (a, b) = (i, i + 1) { "
                "println(a + b); i = i + 1; "
                "if i > 1 { break; } } return 0; }",
                "1\n3\n")
        h.valid("tuple-generic-inference",
                "fn id<T>(x: T) -> T { return x; } "
                "fn main() -> Int { let p = id((3, 4)); "
                "println(p.0 + p.1); return 0; }", "7\n")
        h.valid("tuple-in-struct-field",
                "struct S { p: (Int, Int) } "
                "fn main() -> Int { "
                "let s = S { p: (3, 4) }; "
                "println(s.p.0 + s.p.1); return 0; }", "7\n")

        # ---- invalid ----
        INV = [
            ("reserved-handler",
             "actor C { fn stop(self: &Self) -> Unit { } }",
             "E002"),
            ("duplicate-handler",
             "actor C { fn f(self: &Self) -> Int { "
             "return 1; } fn f(self: &Self) -> Int { "
             "return 2; } }", "E101"),
            ("duplicate-field",
             "actor C { x: Int, x: Int }", "E101"),
            ("self-field", "actor C { self: Int }", "E002"),
            ("no-receiver",
             "actor C { fn f(x: Int) -> Int { return x; } }",
             "E002"),
            ("owned-receiver",
             "actor C { fn f(self: Self) -> Int { "
             "return 1; } }", "E002"),
            ("borrowed-param",
             "actor C { fn f(self: &Self, x: &Int) -> Int "
             "{ return 1; } }", "E002"),
            ("async-handler",
             "actor C { async fn f(self: &Self) -> Int { "
             "return 1; } }", "E002"),
            ("generator-handler",
             "actor C { generator fn f(self: &Self) -> Int "
             "{ yield 1; } }", "E002"),
            ("contract-handler",
             "actor C { fn f(self: &Self) -> Int "
             "requires true { return 1; } }", "E002"),
            ("generic-handler",
             "actor C { fn f<T>(self: &Self, x: T) -> Int "
             "{ return 1; } }", None),
            ("never-handler",
             "actor C { fn f(self: &Self) -> Never { "
             "panic(&\"x\"); } }", None),
            ("bound-tparam",
             "trait T { } actor C<X: T> { v: X }", "E002"),
            ("duplicate-tparam",
             "actor C<T, T> { v: T }", None),
            ("self-tparam", "actor C<Self> { v: Int }",
             "E002"),
            ("own-name-tparam", "actor C<C> { v: Int }",
             "E002"),
            ("no-arrow",
             "actor C { fn f(self: &Self) { } }", "E002"),
            ("self-field-type", "actor C { x: Self }", None),
            ("self-param",
             "actor C { fn f(self: &Self, x: Self) -> Int "
             "{ return 1; } }", "E101"),
            ("pub-actor", "pub actor C { }", "E002"),
            ("impl-redefine-handler",
             "actor C { fn f(self: &Self) -> Int { "
             "return 1; } } impl C { "
             "fn f(self: Self) -> Int { return 2; } }",
             "E101"),
            ("impl-redefine-generated",
             "actor C { } impl C { "
             "fn stop(self: Self) -> Bool { return true; } }",
             "E101"),
            ("impl-before-redefine-generated",
             "impl C { fn stop(self: Self) -> Bool { "
             "return true; } } actor C { }", "E101"),
        ]
        for name, decl, code in INV:
            h.invalid(name, decl +
                      " fn main() -> Int { return 0; }", code)
        h.invalid("handle-field-access", C +
                  "fn main() -> Int { "
                  "let (c, d) = Counter::spawn(2, 1); "
                  "println(c.count); return 0; }", "E101")
        h.invalid("handle-literal",
                  "actor C { n: Int } fn main() -> Int { "
                  "let c = C { n: 1 }; return 0; }", "E101")
        h.invalid("phantom-spawn",
                  "actor C<T> { n: Int } fn main() -> Int { "
                  "let (c, d) = C::spawn(2, 1); return 0; }",
                  "E102")
        h.invalid("spawn-count",
                  "actor C { n: Int } fn main() -> Int { "
                  "let (c, d) = C::spawn(2); return 0; }",
                  "E102")
        h.invalid("spawn-type",
                  "actor C { n: Int } fn main() -> Int { "
                  "let (c, d) = C::spawn(2, \"x\"); "
                  "return 0; }", "E102")
        h.invalid("tell-type",
                  "actor C { fn f(self: &Self, x: Int) "
                  "-> Unit { } } fn main() -> Int { "
                  "let (c, d) = C::spawn(2); c.f(\"x\"); "
                  "return 0; }", "E102")
        h.invalid("unknown-handle-method",
                  "actor C { } fn main() -> Int { "
                  "let (c, d) = C::spawn(2); c.nope(); "
                  "return 0; }", "E101")
        h.invalid("tuple-index",
                  "fn main() -> Int { let p = (1, 2); "
                  "println(p.2); return 0; }", "E101")
        h.invalid("tuple-arity",
                  "fn main() -> Int { let (a, b, c) = (1, 2); "
                  "return 0; }", "E102")
        h.invalid("destructure-non-tuple",
                  "fn main() -> Int { let (a, b) = 5; "
                  "return 0; }", "E102")
        h.invalid("tuple-equality",
                  "fn main() -> Int { "
                  "println((1, 2) == (1, 2)); return 0; }",
                  "E102")
        h.invalid("tuple-print",
                  "fn main() -> Int { println((1, 2)); "
                  "return 0; }", "E102")
        h.invalid("handle-equality",
                  "actor C { } fn main() -> Int { "
                  "let (c, d) = C::spawn(2); "
                  "println(c == c); return 0; }", "E102")
        h.invalid("unit-from-empty-tuple",
                  "fn f() -> Unit { return (); } "
                  "fn main() -> Int { return 0; }", None)

        # ---- subset limits ----
        h.valid("lazy-generator-wave10",
                 "lazy generator fn g() -> Int { yield 1; } "
                 "fn main() -> Int {"
                 " for x in g() { println(x); }"
                 " return 0; }", "1\n")
        h.valid("cancel-token-wave10",
                 "fn main() -> Int { let t = cancel_token(); "
                 "println(t.is_cancelled()); return 0; }",
                 "false\n")
        h.valid("channel-wave10",
                 "async fn prod(ch: Channel<Int>) -> Unit { "
                 "ch.send(1); } fn main() -> Int { "
                 "let ch: Channel<Int> = channel(1); "
                 "let t = prod(ch); "
                 "match ch.recv() { Some(v) => println(v), "
                 "None => println(0), }; t.join(); "
                 "return 0; }", "1\n")
        h.valid("float-wave11",
                 "fn main() -> Int { let x = 1.5; "
                 "println(x); return 0; }", "1.5\n")
        h.valid("type-alias-wave10",
                 "type X = Int; fn main() -> Int { "
                 "let x: X = 1; println(x); return 0; }",
                 "1\n")
        h.valid("defer-wave10",
                     "fn main() -> Int { defer println(1); "
                     "println(2); return 0; }", "2\n1\n")
        h.valid("default-arg-wave10",
                     "fn f(x: Int = 5) -> Int { return x; } "
                     "fn main() -> Int { println(f()); "
                     "return 0; }", "5\n")
        h.valid("named-arg-wave10",
                     "fn f(x: Int, y: Int) -> Int { "
                     "return x - y; } fn main() -> Int { "
                     "println(f(y: 1, x: 10)); return 0; }",
                     "9\n")

        # ---- Stage 0 defects, not copied ----
        h.stage0_defect(
            "panic-in-ask-handler",
            "actor C { fn f(self: &Self) -> Int { "
            "panic(&\"boom\"); return 1; } } "
            "fn main() -> Int { "
            "let (c, d) = C::spawn(2); println(c.f()); "
            "return 0; }", 101, "", "yev panic: boom\n")
        h.stage0_defect(
            "panic-in-tell-handler",
            "actor C { fn f(self: &Self) -> Unit { "
            "panic(&\"boom\"); } } fn main() -> Int { "
            "let (c, d) = C::spawn(2); c.f(); "
            "sleep_ms(100); println(1); return 0; }",
            101, "", "yev panic: boom\n")
        h.stage0_defect(
            "exit-in-handler",
            "actor C { fn f(self: &Self) -> Unit { "
            "exit(7); } } fn main() -> Int { "
            "let (c, d) = C::spawn(2); c.f(); "
            "sleep_ms(500); println(1); return 0; }",
            7, "")
        h.stage0_defect(
            "unjoined-actor-main-returns",
            "actor C { fn f(self: &Self) -> Unit { "
            "sleep_ms(200); println(99); } } "
            "fn main() -> Int { "
            "let (c, d) = C::spawn(2); c.f(); println(1); "
            "return 0; }", 0, "1\n")
        h.stage0_defect(
            "generic-handle-param",
            "actor S<T> { v: T, "
            "fn label(self: &Self) -> String { "
            "return \"lab\"; } } "
            "fn take(s: S<String>) -> String { "
            "return s.label(); } fn main() -> Int { "
            "let (s, d) = S::spawn(2, \"hi\"); "
            "println(take(s)); println(s.label()); "
            "s.stop(); println(d.join().v); return 0; }",
            0, "lab\nlab\nhi\n", "",
            stage0_build_fails=True)

        # ---- fixed point ----
        if os.environ.get("SKIP_FIXED_POINT") == "1":
            print("fixed point skipped (SKIP_FIXED_POINT=1)")
        else:
            comp_src = ROOT / "selfhost/compiler.yev"
            asm_a = Path(tmp) / "gen1.s"
            rc, _, err = run([h.tools["compiler"], comp_src,
                              asm_a], timeout=300)
            check("fixed point: gen-1 compiles compiler.yev",
                  rc == 0, err.strip()[:300])
            gen2 = Path(tmp) / "compiler_gen2"
            rc, _, err = run(["cc", "-nostdlib", "-static",
                              asm_a, "-o", gen2], timeout=120)
            check("fixed point: gen-2 links", rc == 0,
                  err.strip()[:300])
            asm_b = Path(tmp) / "gen2.s"
            rc, _, err = run([gen2, comp_src, asm_b],
                              timeout=300)
            check("fixed point: gen-2 compiles compiler.yev",
                  rc == 0, err.strip()[:300])
            a = asm_a.read_bytes() if asm_a.exists() else b""
            b = asm_b.read_bytes() if asm_b.exists() else b""
            check(f"fixed point: byte-identical ({len(a)} "
                  f"bytes)", a == b and len(a) > 0,
                  f"gen1 {len(a)} gen2 {len(b)}")
            print(f"FIXED_POINT_BYTES={len(a)}")
            path = h.src(
                "actor Counter { count: Int, "
                "fn inc(self: &mut Self, by: Int) -> Unit { "
                "self.count = self.count + by; } "
                "fn get(self: &Self) -> Int { "
                "return self.count; } } "
                "fn main() -> Int { "
                "let (c, done) = Counter::spawn(4, 40); "
                "c.inc(2); println(c.get()); c.stop(); "
                "println(done.join().count); return 0; }")
            asm = Path(tmp) / "gen2_actor.s"
            rc, _, err = run([gen2, path, asm], timeout=60)
            check("gen-2 compiles actor program", rc == 0,
                  err.strip()[:300])
            exe = Path(tmp) / "gen2_actor"
            rc, _, err = run(["cc", "-nostdlib", "-static",
                              asm, "-o", exe], timeout=60)
            check("gen-2 actor program links", rc == 0,
                  err.strip()[:300])
            rc, out, err = run([exe], timeout=15)
            check("gen-2 actor program runs",
                  (rc, out) == (0, "42\n42\n"),
                  f"rc={rc} out={out!r} err={err!r}")

    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        sys.exit(1)
    print("CHECK DEEPEN9 SELFHOST PASSED")


if __name__ == "__main__":
    main()
