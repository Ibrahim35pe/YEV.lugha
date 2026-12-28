#!/usr/bin/env python3
r"""Closure57-a: language/compiler quality.

Every defect below was reproduced against the base compiler
(f2f1999) before fixing:

1. `for x in xs` rejected every non-Copy element type
   (`List<String>`, `List<struct>`, `List<List<Int>>`,
   `Array<String, N>`, `List<fn(..)>`, generic `List<T>`
   even for `T = Int`) with E201 "for-each element must be
   Copy in this version", although the guide says `for`
   iterates lists and an index read of the same element
   already deep-clones it. For-each now clones the element
   each iteration exactly like an index read (shared
   class/fn/dyn handles keep identity), so the body owns
   its copy and the collection stays reusable. Mutating
   the iterated collection is still E202 (closure52-a).
2. Reading a class/fn handle out of a collection shared
   the owner's box but the binding dropped (freed) it:
   `let p = xs[0]; } println(xs[0].x)` segfaulted, as did
   passing `xs[0]` to an owned parameter and reusing the
   list, and a class destructor ran on the shared copy.
   Shared handles are now tracked in YIR (`shared_temps`):
   a binding to one does not drop it, and class/fn/dyn
   boxes are never freed by a drop (the box leaks instead
   of dangling; destructors still run for owned locals).
3. `@derive(Clone, Eq, Debug)` only supported primitive
   `Option`/`Result` payloads and primitive enum payloads:
   `Option<String>`, `Option<List<Int>>`, `Result<String,
   List<Int>>`, enum `Note(String)` and `Array<Int, 3>`
   fields all drew E205 (Array/dyn leaked generated-code
   E101 "has no method clone/eq/debug" instead). Derive
   now recurses through Option/Result/enum payloads and
   treats `Array<T, N>` as a fixed-length list for
   Clone/Eq/Debug/Default; `dyn` draws the clean E205.

Audited, not defects: defer order/loop/break, closure
capture-copy semantics, macro precedence, pure
enforcement, tailrec, contracts on early return, match
or-pattern binding types, formatter round-trip of 38
constructs, plain vs --opt arithmetic/float identities.
Declared remainders: annotations on a local function
(`@must_use fn` in a block) are still a parse error
(closure56-a remainder); a class destructor can still run
an extra time when a shared handle is passed to an owned
parameter (no refcounting; the box itself no longer
dangles); self-host parity for for-each non-Copy,
shared-handle drops and derive heap payloads.
"""
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


# --- structural ---
checker = (ROOT / "src" / "checker.rs").read_text()
yir = (ROOT / "src" / "yir.rs").read_text()
parser = (ROOT / "src" / "parser.rs").read_text()
check("foreach copy restriction gone",
      "for-each element must be Copy" not in checker)
check("shared temps tracked", "shared_temps" in yir)
check("foreach clones element", "non-Copy elements are deep-cloned" in yir)
check("derive array parts", "fn array_parts" in parser)
check("derive dyn clean", "fn is_dyn" in parser)
check("enum payload gate gone", "only Int/Float/Bool payloads" not in parser)
del checker, yir, parser

YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.exists():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure57-a structural")
    sys.exit(1 if fails else 0)

PROBE = r'''
@derive(Clone, Eq, Debug, Default)
struct Inner { x: Int, s: String }
@derive(Clone, Eq, Debug)
struct Bag {
    o: Option<String>,
    r: Result<String, List<Int>>,
    a: Array<Int, 3>,
    inner: Option<Inner>,
    nested: List<Option<String>>
}
@derive(Clone, Eq, Debug, Default)
enum Event {
    Note(String),
    Scores(List<Int>),
    Wrap(Option<Inner>),
    Pair(String, Int),
    Idle
}
class Counter { x: Int, s: String }
fn take_counter(c: Counter) -> Int { return c.x; }
fn call_fn(f: fn(Int) -> Int) -> Int { return f(1); }
fn count_all<T>(xs: &List<T>) -> Int {
    var t = 0;
    for x in xs { t += 1; }
    return t;
}
fn first_text(xs: &List<String>) -> String {
    for x in xs { return x; }
    return "";
}
fn main() -> Int {
    // for-each non-Copy: String, struct, list, Array, generic
    let names = ["a", "b"];
    for name in names { println(name); }
    println(names[1]);
    let inners = [Inner { x: 1, s: "one" }, Inner { x: 2, s: "two" }];
    for inner in inners { println(to_string(inner.x) + inner.s); }
    println(inners[0].s);
    var grid = [[1, 2], [3]];
    for row in grid {
        var copy = row;
        copy.push(99);
        println(to_string(copy.len()));
    }
    println(to_string(grid[0].len()));
    let arr: Array<String, 2> = ["x", "y"];
    for item in arr { println(item); }
    println(to_string(count_all(&names)));
    println(to_string(count_all(&[1, 2, 3])));
    println(first_text(&names));
    println(names[0]);
    // break/continue/return inside non-Copy for-each
    for name in names {
        if name == "a" { continue; }
        println("kept " + name);
        break;
    }
    // shared class handle: index, param, for-each, reuse
    var counters = [Counter { x: 1, s: "a" }, Counter { x: 2, s: "b" }];
    if true {
        var first = counters[0];
        first.x = 99;
        println(to_string(first.x) + first.s);
    }
    println(to_string(counters[0].x) + counters[0].s);
    println(to_string(take_counter(counters[1])));
    println(to_string(counters[1].x) + counters[1].s);
    for counter in counters { println(to_string(counter.x) + counter.s); }
    println(to_string(counters[0].x) + counters[0].s);
    // shared closure handle: capture state persists
    var fns: List<fn(Int) -> Int> = [];
    var count = 0;
    fns.push(|step: Int| -> Int { count += step; return count; });
    println(to_string(fns[0](1)));
    if true {
        let f = fns[0];
        println(to_string(f(1)));
    }
    println(to_string(call_fn(fns[0])));
    for f in fns { println(to_string(f(1))); }
    println(to_string(fns[0](1)));
    // derive heap payloads
    let bag = Bag {
        o: Option::Some("hi"),
        r: Result::Err([1, 2]),
        a: [4, 5, 6],
        inner: Option::Some(Inner { x: 7, s: "in" }),
        nested: [Option::Some("n"), Option::None]
    };
    var bag_copy = bag.clone();
    println(bag_copy.debug());
    println(to_string(bag == bag_copy));
    bag_copy.a[0] = 40;
    println(to_string(bag == bag_copy));
    println(to_string(bag.a[0]));
    println(Inner::default().debug());
    let event = Event::Wrap(Option::Some(Inner { x: 3, s: "e" }));
    println(event.debug());
    println(to_string(event == event.clone()));
    println(Event::Note("hello").debug());
    println(Event::Scores([8, 9]).debug());
    println(Event::Pair("p", 5).debug());
    println(to_string(Event::Note("a") == Event::Note("a")));
    println(to_string(Event::Note("a") == Event::Note("b")));
    println(Event::default().debug());
    return 0;
}
'''
EXPECTED = """a
b
b
1one
2two
one
3
2
2
x
y
2
3
a
a
kept b
99a
99a
2
2b
99a
2b
99a
1
2
3
4
5
Bag { o: Some("hi"), r: Err([1, 2]), a: [4, 5, 6], inner: Some(Inner { x: 7, s: "in" }), nested: [Some("n"), None] }
true
false
4
Inner { x: 0, s: "" }
Wrap(Some(Inner { x: 3, s: "e" }))
true
Note("hello")
Scores([8, 9])
Pair("p", 5)
true
false
Note("")
"""

DIAGNOSTICS = [
    ("mutate iterated non-copy collection",
     "fn main() -> Int { var xs = [\"a\"]; "
     "for x in xs { xs.push(x); } return 0; }",
     "while it is borrowed by `for loop over xs`", 1),
    ("derive dyn clean E205",
     "trait G { fn g(self: &Self) -> String; } "
     "@derive(Clone) struct S { g: dyn G } "
     "fn main() -> Int { return 0; }",
     "`@derive(Clone)` does not support field `g`", 1),
    ("derive fn debug clean E205",
     "@derive(Debug) struct S { f: fn(Int) -> Int } "
     "fn main() -> Int { return 0; }",
     "`@derive(Debug)` does not support field `f`", 1),
]


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120, **kw)


with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    probe = tmp / "probe.yev"
    probe.write_text(PROBE)
    for opt in ([], ["--opt"]):
        tag = "opt" if opt else "plain"
        exe = tmp / f"probe_{tag}"
        r = run([str(YEVC), "build", str(probe), "-o", str(exe)] + opt)
        check(f"probe builds {tag}", r.returncode == 0)
        if r.returncode == 0:
            r = run([str(exe)])
            check(f"probe output {tag}",
                  r.returncode == 0 and r.stdout == EXPECTED)
            if r.stdout != EXPECTED:
                print("got:\n" + r.stdout)
        for emit in ("emit-yir", "emit-asm", "emit-asm-aarch64"):
            r = run([str(YEVC), emit, str(probe)] + opt)
            check(f"probe {emit} {tag}", r.returncode == 0 and len(r.stdout) > 0)
    # formatter round-trip keeps the probe working
    r = run([str(YEVC), "fmt", str(probe)])
    check("fmt probe", r.returncode == 0)
    formatted = tmp / "probe_fmt.yev"
    formatted.write_text(r.stdout)
    r2 = run([str(YEVC), "fmt", str(formatted)])
    check("fmt idempotent", r2.stdout == r.stdout)
    exe = tmp / "probe_fmt"
    r = run([str(YEVC), "build", str(formatted), "-o", str(exe)])
    check("formatted builds", r.returncode == 0)
    if r.returncode == 0:
        r = run([str(exe)])
        check("formatted output", r.stdout == EXPECTED)
    # diagnostics
    for name, src, needle, count in DIAGNOSTICS:
        f = tmp / "diag.yev"
        f.write_text(src)
        r = run([str(YEVC), "check", str(f)])
        out = r.stderr + r.stdout
        check(f"diagnostic: {name}",
              r.returncode != 0 and out.count(needle) == count)

# the shipped example
example = ROOT / "examples" / "closure57_a.yev"
r = run([str(YEVC), "check", str(example)])
check("example checks", r.returncode == 0)

print(f"{'FAIL' if fails else 'PASS'} closure57-a ({len(fails)} failures)")
sys.exit(1 if fails else 0)
