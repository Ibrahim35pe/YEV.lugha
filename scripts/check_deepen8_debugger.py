#!/usr/bin/env python3
"""Deepening wave 8, debugger track: real-completeness proof.

Everything here runs real compiled YEV programs through the
real `yevc debug` / `trace` / `profile` commands (scripted REPL
sessions over stdin, exactly as a developer at a terminal
would drive them) plus a compiled program using the extended
std/debugger.yev. No mocks: every asserted value was produced
by executing the instrumented native binary.

Declared criteria (docs/deepen8-debugger.md):
  1. breakpoints by function and by line, conditional
     breakpoints, ignore counts, enable/disable/delete, hit
     counts in `info breakpoints`
  2. step (into), next (over), finish (out, return value shown),
     continue, quit; EOF on REPL stdin runs to completion
  3. frame inspection: stack/backtrace with args and current
     line per frame, up/down/frame selection, locals, args,
     print <var> with real rendered values (scalars, String,
     struct fields, List, Option, tuple)
  4. watchpoints pause on value change with old -> new
  5. set variable on mutable Int/Bool/String locals changes
     real program behaviour
  6. source listing around the paused line
  7. trace/profile carry arguments and return values (human
     and --json)
  8. std/debugger.yev: frames/backtrace, conditional
     breakpoints, ignore, delete, watchpoints
  9. previous debugger behaviour still works (break outer,
     stack, step into inner, initial pause, quit)
"""
import json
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

APP = """\
struct Point { x: Int, label: String }
fn add(a: Int, b: Int) -> Int {
    let sum = a + b;
    return sum;
}
fn total_upto(n: Int) -> Int {
    var total = 0;
    var i = 1;
    while i <= n {
        total = add(total, i);
        i = i + 1;
    }
    return total;
}
fn main() -> Int {
    var p = Point { x: 7, label: "pt" };
    var xs = [10, 20, 30];
    var name = "bob";
    var maybe: Option<Int> = Option::Some(9);
    var pair = (3, "a");
    let result = total_upto(4);
    println(result);
    println(p.x);
    println(xs.len());
    println(name);
    return 0;
}
"""
# APP lines (1-based): add=2..5 (sum=3, return=4), total_upto=6..14
# (total=7, i=8, while=9, total=add=10, i=i+1=11, return=13),
# main=15..27 (p=16, xs=17, name=18, maybe=19, pair=20, result=21)

FIB = """\
fn fib(n: Int) -> Int {
    if n < 2 {
        return n;
    }
    let a = fib(n - 1);
    let b = fib(n - 2);
    return a + b;
}
fn main() -> Int {
    println(fib(5));
    return 0;
}
"""


def run(cmd, stdin=None, expect=0):
    r = subprocess.run(cmd, capture_output=True, text=True,
                       input=stdin, timeout=120)
    assert (r.returncode == 0) == (expect == 0), (
        f"{cmd} exit {r.returncode}:\n{r.stdout}{r.stderr}")
    return r


def debug(prog, script, *flags):
    return run([YEVC, "debug", prog, *flags], stdin=script).stdout


def main():
    # Always build: a stale target/debug/yevc would silently test
    # the previous wave's debugger.
    env = dict(os.environ)
    env["PATH"] = os.path.expanduser("~/.cargo/bin") + ":" + env["PATH"]
    subprocess.run(["cargo", "build"], cwd=ROOT, env=env, check=True,
                   capture_output=True, text=True, timeout=600)

    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        app = os.path.join(td, "app.yev")
        open(app, "w").write(APP)
        fib = os.path.join(td, "fib.yev")
        open(fib, "w").write(FIB)

        # ---- 9. previous behaviour (tools e2e shape) ----
        prog = os.path.join(td, "prog.yev")
        open(prog, "w").write(
            "fn inner(n: Int) -> Int { return n + 1; }\n"
            "fn outer(n: Int) -> Int { return inner(n) * 2; }\n"
            "fn main() -> Int { println(outer(20)); return 0; }\n")
        out = debug(prog, "stack\nstep\nnext\ncontinue\n",
                    "--break", "outer")
        assert "paused at outer" in out, out
        assert "#0 main" in out and "#1 outer" in out, out
        assert "paused at inner" in out, out  # step into
        assert "42" in out and "program exited ok" in out, out
        out = debug(prog, "break inner\ncontinue\nquit\n")
        assert "paused at main" in out, out  # initial pause
        assert "breakpoint set at inner" in out, out
        assert "paused at inner" in out, out
        assert "yev-debug: quit" in out, out
        print("[ok] compat: break/stack/step/next/continue/quit, "
              "initial pause")

        # ---- 1+2+3. outside-developer session ----
        # A developer hunting a wrong total: break on the loop
        # line, inspect locals, step into add, look at frames,
        # finish out, then let it run.
        script = (
            "locals\n"          # at line 10 first hit: total=0 i=1
            "print total\n"
            "step\n"            # into add (enter pause, args shown)
            "args\n"
            "step\n"            # line 3: let sum
            "next\n"            # line 4: return sum (sum now visible)
            "print sum\n"
            "finish\n"          # exit add, return value shown
            "continue\n"        # line 10 again (i=2)
            "stack\n"
            "down\n"            # select main frame
            "print p\n"         # struct rendering from main locals
            "print xs\n"
            "print maybe\n"
            "print pair\n"
            "print name\n"
            "up\n"
            "list\n"
            "continue\n"        # i=3
            "continue\n"        # i=4
            "continue\n"        # runs out
        )
        out = debug(app, script, "--break", "10")
        assert "paused at total_upto" in out and "breakpoint 1" in out, out
        assert "total=0" in out and "i=1" in out, out
        assert "total = 0" in out, out
        assert "> add(a=0, b=1)" in out, out
        assert "args of add: a=0, b=1" in out, out
        assert "sum = 1" in out, out
        assert "return value = 1" in out, out
        assert "#0 main" in out and "#1 total_upto(n=4)" in out, out
        assert 'p = Point{x=7, label="pt"}' in out, out
        assert "xs = [10, 20, 30]" in out, out
        assert "maybe = Some(9)" in out, out
        assert 'pair = (3, "a")' in out, out
        assert 'name = "bob"' in out, out
        assert "=> 10:" in out, out  # source listing marker
        assert "\n  10\n" in out or "\n10\n" in out, out  # result
        assert "program exited ok" in out, out
        print("[ok] session: line bp, locals/print (struct/list/"
              "option/tuple/string), step/next/finish, frames, list")

        # ---- 1. conditional breakpoint ----
        out = debug(app,
                    "break 10 if i == 3\ncontinue\nprint total\n"
                    "print i\ncontinue\n")
        assert out.count("— breakpoint 1") == 1, out
        assert "total = 3" in out and "i = 3" in out, out
        print("[ok] conditional breakpoint fires only when i == 3")

        # ---- 1. ignore / disable / delete / info ----
        out = debug(app,
                    "ignore 1 2\ncontinue\nprint i\n"
                    "info breakpoints\ndisable 1\ncontinue\n",
                    "--break", "10")
        # first pause i=1, ignore next 2 hits -> pause at i=4
        assert "i = 4" in out, out
        assert "hits=4" in out, out
        assert "breakpoint 1 disabled" in out, out
        assert out.count("— breakpoint 1") == 2, out
        out = debug(app, "delete 1\ncontinue\n", "--break", "10")
        assert "breakpoint 1 deleted" in out, out
        # only the first hit paused; after delete it never does
        assert out.count("— breakpoint 1") == 1, out
        assert "program exited ok" in out, out
        print("[ok] ignore count, disable, delete, info breakpoints")

        # ---- 4. watchpoint ----
        out = debug(app,
                    "watch total\ncontinue\ncontinue\ncontinue\n"
                    "continue\ncontinue\n",
                    "--break", "7")
        for change in ("watchpoint total: 0 -> 1",
                       "watchpoint total: 1 -> 3",
                       "watchpoint total: 3 -> 6",
                       "watchpoint total: 6 -> 10"):
            assert change in out, (change, out)
        print("[ok] watchpoint pauses on each total change")

        # ---- 5. set variable changes real behaviour ----
        out = debug(app, "set total 100\ncontinue\n", "--break", "10")
        assert "total = 100 (applies on resume)" in out, out
        assert "< total_upto = 110" in out, out  # 100+1+2+3+4
        # set refuses non-mutable / unknown vars, honestly
        out = debug(app, "set n 9\nset nope 1\ncontinue\n",
                    "--break", "10")
        assert "not a mutable Int/Bool/String local" in out, out
        print("[ok] set variable: total=100 -> program prints 110; "
              "invalid sets refused")

        # ---- 3. recursion backtrace + frame selection ----
        out = debug(fib,
                    "break 3 if n == 0\ncontinue\nstack\n"
                    "frame 1\nprint n\ncontinue\n")
        assert "paused at fib" in out, out
        assert "#0 main" in out and "fib(n=5)" in out, out
        assert "fib(n=0)" in out, out
        assert "n = 5" in out, out  # frame 1 is fib(5)
        assert "\n  5\n" in out, out  # fib(5) printed
        print("[ok] recursion: backtrace with args, frame selection")

        # ---- 7. trace/profile with args and returns ----
        out = run([YEVC, "trace", app]).stdout
        assert "> total_upto(n=4)" in out, out
        assert "> add(a=3, b=3)" in out, out
        assert "< add = 6" in out, out
        assert "< total_upto = 10" in out, out
        assert "function coverage: 3/3" in out, out
        trace = json.loads(run([YEVC, "trace", app, "--json"]).stdout)
        enters = [e for e in trace["events"] if e["event"] == "enter"]
        exits = [e for e in trace["events"] if e["event"] == "exit"]
        assert any(e["fn"] == "add" and e["args"] == {"a": "3", "b": "3"}
                   for e in enters), trace
        assert any(e["fn"] == "total_upto" and e["return"] == "10"
                   for e in exits), trace
        out = run([YEVC, "profile", app]).stdout
        assert "profile summary" in out and "add: 4 calls" in out, out
        print("[ok] trace/profile: args + return values, human and JSON")

        # ---- string escaping survives the marker protocol ----
        esc = os.path.join(td, "esc.yev")
        open(esc, "w").write(
            'fn show(s: String) -> String { return s; }\n'
            'fn main() -> Int { println(show("a\\tb\\nc")); '
            'return 0; }\n')
        out = run([YEVC, "trace", esc]).stdout
        assert 'show(s="a\tb\nc")' in out, repr(out)
        assert '< show = "a\tb\nc"' in out, repr(out)
        print("[ok] tab/newline in string args round-trip escaped")

        # ---- 8. std/debugger.yev extensions, compiled ----
        std_prog = os.path.join(td, "std_dbg.yev")
        open(std_prog, "w").write(f'''\
import "{ROOT}/std/debugger.yev";
fn inner(dbg: &mut Debugger) -> Int {{
    dbg_enter(dbg, &"inner", &"x=1");
    let bt = dbg_backtrace(dbg);
    println(bt);
    dbg_exit(dbg, &"inner", &"ret=2");
    return 2;
}}
fn main() -> Int {{
    var dbg = debugger_new(100);
    dbg_enter(&mut dbg, &"main", &"");
    println(inner(&mut dbg));
    println(dbg_depth(&dbg));
    println(dbg_exit(&mut dbg, &"nope", &""));
    dbg_breakpoint_if(&mut dbg, &"loop", &"i", &">=", &"3");
    var i = 0;
    var fired = 0;
    while i < 5 {{
        if dbg_hit_if(&mut dbg, &"loop", &to_string(i)) {{
            fired = fired + 1;
        }}
        i = i + 1;
    }}
    println(fired);
    println(dbg_hits(&dbg, &"loop"));
    dbg_breakpoint(&mut dbg, &"skipme");
    dbg_ignore(&mut dbg, &"skipme", 2);
    println(dbg_hit(&mut dbg, &"skipme"));
    println(dbg_hit(&mut dbg, &"skipme"));
    println(dbg_hit(&mut dbg, &"skipme"));
    println(dbg_delete_breakpoint(&mut dbg, &"skipme"));
    println(dbg_hit(&mut dbg, &"skipme"));
    var total = 0;
    var triggers = 0;
    var j = 0;
    while j < 4 {{
        total = total + j;
        if dbg_watchpoint_int(&mut dbg, &"total", total) {{
            triggers = triggers + 1;
        }}
        j = j + 1;
    }}
    println(triggers);
    println(dbg_watchpoint_triggers(&dbg, &"total"));
    println(dbg_trace_filtered(&dbg, &"watchpoint"));
    return 0;
}}
''')
        binary = os.path.join(td, "std_dbg")
        run([YEVC, "build", std_prog, "-o", binary])
        out = run([binary]).stdout
        assert "#0 main\n#1 inner(x=1)" in out, out
        lines = [l for l in out.splitlines() if l.strip()]
        # after backtrace: inner ret 2, depth 1, mismatch false,
        # fired 2 (i=3,4), hits 5, ignore: false false true,
        # delete true, hit-after-delete false,
        # watchpoint triggers 3 (total 0 -> 1 -> 3 -> 6)
        tail = lines[2:]
        assert tail[:12] == ["2", "1", "false", "2", "5",
                             "false", "false", "true", "true",
                             "false", "3", "3"], out
        assert "watchpoint total 0 -> 1" in out, out
        assert "watchpoint total 1 -> 3" in out, out
        assert "watchpoint total 3 -> 6" in out, out
        print("[ok] std/debugger.yev: backtrace, conditional, "
              "ignore, delete, watchpoints")


        # ---- robustness: match/for/for-each/if-else/closure,
        # ---- Bool+String set, panic exit status, imports ----
        edge = os.path.join(td, "edge.yev")
        open(edge, "w").write(
            "fn classify(n: Int) -> String {\n"
            "    match n { 0 => { return \"zero\"; },"
            " _ => { return \"other\"; } };\n"
            "    return \"?\";\n"
            "}\n"
            "fn main() -> Int {\n"
            "    var flag = false;\n"
            "    var word = \"before\";\n"
            "    var xs = [1, 2, 3];\n"
            "    var sum = 0;\n"
            "    for x in xs { sum = sum + x; }\n"
            "    for i in 0..3 { sum = sum + i; }\n"
            "    if sum > 5 { println(classify(0)); }"
            " else if sum > 2 { println(classify(1)); }"
            " else { println(\"small\"); }\n"
            "    let double = |v: Int| -> Int { return v * 2; };\n"
            "    println(double(sum));\n"
            "    println(flag);\n"
            "    println(word);\n"
            "    return 0;\n"
            "}\n")
        out = debug(edge,
                    "print sum\nset flag true\nset word after\n"
                    "step\nprint double\ncontinue\n",
                    "--break", "13")
        assert "sum = 9" in out, out
        assert "double = ?" in out, out  # closure: honest unknown
        assert "  18\n" in out and "  true\n" in out, out
        assert "  after\n" in out, out
        print("[ok] robustness: match/for/foreach/if-else/closure, "
              "Bool+String set")

        panic_prog = os.path.join(td, "panic.yev")
        open(panic_prog, "w").write(
            "fn boom() -> Int { panic(&\"kaboom\"); return 0; }\n"
            "fn main() -> Int { println(boom()); return 0; }\n")
        r = run([YEVC, "debug", panic_prog, "--break", "boom"],
                stdin="continue\n", expect=1)
        assert "paused at boom" in r.stdout, r.stdout
        assert "program exited with" in r.stdout, r.stdout
        print("[ok] panicking program: pause, then honest exit status")

        lib = os.path.join(td, "lib.yev")
        open(lib, "w").write(
            "fn helper(n: Int) -> Int {\n"
            "    let doubled = n * 2;\n"
            "    return doubled;\n"
            "}\n")
        uses = os.path.join(td, "uses.yev")
        open(uses, "w").write(
            'import "lib.yev";\n'
            "fn main() -> Int { println(helper(21)); return 0; }\n")
        out = debug(uses, "print doubled\ncontinue\n",
                    "--all", "--break", "helper")
        assert "paused at helper" in out, out
        out = debug(uses, "step\nstep\nprint doubled\ncontinue\n",
                    "--all", "--break", "helper")
        assert "doubled = 42" in out, out
        assert "lib.yev:3" in out, out
        print("[ok] --all: imported functions debuggable, file:line shown")

    print("check_deepen8_debugger: ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
