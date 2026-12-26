#!/usr/bin/env python3
"""Deepening wave 9, formatter track: real-completeness proof.

Declared criteria (docs/deepen9-fmt.md):
  1. No metaprogramming refusal: annotations/@derive, macros,
     reflection, named/default arguments, contract clauses,
     loop/class invariants and actors format as written, as do
     generators, plain/inheritance classes, impl modifiers and
     properties, and `loop`.
  2. Comment preservation with positions (line/block/doc,
     trailing, end-of-block, blank-line separation).
  3. Arabic identifiers/strings/comments.
  4. Idempotence over examples/*.yev + selfhost/*.yev +
     std/*.yev + tests/meta/valid/*.yev + crafted edge cases.
  5. Semantic preservation: corpus files that build and run
     standalone produce identical stdout/exit code after
     formatting; non-building files are counted, not skipped.
  6. Outside trial: messy meta program, `fmt -w`, `--check`,
     run, second `-w` is a no-op.
  7. Invalid metaprogramming is still rejected and `fmt -w`
     leaves the file untouched.

No mocks: every assertion runs the real `yevc fmt` / `build`
and executes the compiled programs.
"""
import collections
import concurrent.futures
import glob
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

CHECKS = 0
FAILURES = []


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if not cond:
        FAILURES.append(label)
        print(f"  FAIL {label} {detail}")


def run(cmd, timeout=60):
    try:
        # errors="replace": a corpus program may print binary
        # bytes; that must not crash the whole check.
        p = subprocess.run(cmd, capture_output=True, text=True,
                           errors="replace",
                           timeout=timeout, stdin=subprocess.DEVNULL)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return "timeout", "", ""


def extract_comments(src):
    """Comment texts (normalized), ignoring markers in strings,
    interpolated strings and character literals."""
    comments = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c == '"' or (c == "f" and i + 1 < n and src[i + 1] == '"'):
            if c == "f":
                i += 1
            i += 1
            while i < n and src[i] not in '"\n':
                if src[i] == "\\":
                    i += 1
                i += 1
            i += 1
        elif c == "'" and i + 2 < n and (
                src[i + 2] == "'" or (src[i + 1] == "\\" and i + 3 < n and src[i + 3] == "'")):
            i += 4 if src[i + 1] == "\\" else 3
        elif src.startswith("//", i):
            j = src.find("\n", i)
            j = n if j < 0 else j
            comments.append(src[i:j].rstrip())
            i = j
        elif src.startswith("/*", i):
            j = src.find("*/", i)
            j = n if j < 0 else j + 2
            text = src[i:j]
            comments.append("\n".join(line.strip() for line in text.splitlines()))
            i = j
        else:
            i += 1
    return collections.Counter(comments)


def fmt_text(src, tmp, name="case.yev"):
    path = os.path.join(tmp, name)
    with open(path, "w") as fh:
        fh.write(src)
    return run([YEVC, "fmt", path])


def build_and_run(src_path, out_path, run_timeout=6):
    rc, _so, se = run([YEVC, "build", src_path, "-o", out_path], timeout=90)
    if rc != 0:
        return ("buildfail", se.strip()[:200])
    rc, so, _se = run([out_path], timeout=run_timeout)
    if rc == "timeout":
        return ("timeout",)
    return (rc, so)


# ---------------------------------------------------------------- corpus

def corpus_one(path, tmp):
    rel = os.path.relpath(path, ROOT)
    with open(path) as fh:
        source = fh.read()
    rc, once, se = run([YEVC, "fmt", path])
    if rc != 0:
        return (rel, "fmt-fail", se.strip()[:200])
    tmpfile = os.path.join(tmp, "sweep_" + rel.replace("/", "_"))
    with open(tmpfile, "w") as fh:
        fh.write(once)
    rc2, twice, se2 = run([YEVC, "fmt", tmpfile])
    if rc2 != 0 or twice != once:
        return (rel, "not-idempotent", se2.strip()[:200])
    if extract_comments(source) != extract_comments(once):
        return (rel, "comments-changed",
                f"{extract_comments(source)} != {extract_comments(once)}")
    # Semantic preservation: formatted copy beside the original
    # so relative imports resolve.
    fd, fpath = tempfile.mkstemp(dir=os.path.dirname(path),
                                 prefix=".deepen9_fmt_", suffix=".yev")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(once)
        orig = build_and_run(path, os.path.join(tmp, "orig_" + rel.replace("/", "_")))
        if orig[0] == "buildfail":
            return (rel, "buildfail", orig[1])
        fmted = build_and_run(fpath, os.path.join(tmp, "fmt_" + rel.replace("/", "_")))
        if fmted[0] == "buildfail":
            return (rel, "formatted-buildfail", fmted[1])
        if orig[0] == "timeout":
            return (rel, "timeout", "")
        if orig != fmted:
            again = build_and_run(path, os.path.join(tmp, "again_" + rel.replace("/", "_")))
            if again != orig:
                return (rel, "nondeterministic", f"{orig} vs {again}")
            return (rel, "semantics-changed", f"orig={orig} fmt={fmted}")
        return (rel, "ran-identical", "")
    finally:
        os.unlink(fpath)


def corpus(tmp):
    print("== corpus: examples + selfhost + std + meta ==")
    files = sorted(glob.glob(os.path.join(ROOT, "examples/*.yev"))
                   + glob.glob(os.path.join(ROOT, "selfhost/*.yev"))
                   + glob.glob(os.path.join(ROOT, "std/*.yev"))
                   + glob.glob(os.path.join(ROOT, "tests/meta/valid/*.yev")))
    counts = collections.Counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for rel, status, detail in pool.map(lambda p: corpus_one(p, tmp), files):
            counts[status] += 1
            check(status in ("ran-identical", "buildfail", "timeout",
                             "nondeterministic"),
                  f"{rel}: {status}", detail)
    print(f"  corpus: {len(files)} files = " +
          ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    check(counts["fmt-fail"] == 0, "no corpus file refused/failed fmt")
    check(counts["not-idempotent"] == 0, "corpus idempotent")
    check(counts["comments-changed"] == 0, "corpus comments preserved")
    check(counts["ran-identical"] >= 25,
          f"semantic corpus ran ({counts['ran-identical']} programs)")
    return len(files), counts


# ---------------------------------------------------------------- crafted

# (name, source, expected stdout, [formatted substrings])
CRAFTED = [
    ("derive_struct_messy",
     "@derive(Debug,Eq,Clone,Default)\nstruct User{name:String,age:Int}\n"
     "fn main()->Int{let u=User{name:\"ib\",age:30};println(u.debug());"
     "println(u.eq(&u.clone()));println(User::default().debug());return 0;}\n",
     "User { name: ib, age: 30 }\ntrue\nUser { name: , age: 0 }\n",
     ["@derive(Debug, Eq, Clone, Default)\nstruct User {"]),
    ("derive_enum_class",
     "@derive(Debug, Eq, Clone, Default)\nenum Shape { Circle(Int), Square }\n"
     "@derive(Debug, Default)\nclass Counter { value: Int\n"
     "    fn inc(self: &mut Self) -> Unit { self.value += 1; }\n}\n"
     "fn main() -> Int { println(Shape::Circle(5).debug());"
     " var c = Counter::default(); c.inc(); println(c.debug()); return 0; }\n",
     "Circle(5)\nCounter { value: 1 }\n",
     ["class Counter {", "@derive(Debug, Default)"]),
    ("macros_reflection",
     "macro twice(x) => x + x;\nmacro greet(name) => \"hi \" + name;\n"
     "struct Point { x: Int, y: Int }\n"
     "fn main() -> Int { println(twice!(21)); println(greet!(\"yev\"));"
     " println(field_names!(Point)[1]); println(field_count!(Point));"
     " println(has_field!(Point, \"y\")); println(type_name!(Point)); return 0; }\n",
     "42\nhi yev\ny\n2\ntrue\nPoint\n",
     ["macro twice(x) => x + x;", "println(twice!(21));"]),
    ("named_default",
     "fn greet(name: String, punct: String = \"!\", times: Int = 1) -> String {\n"
     "    var out = \"\"; var i = 0;\n"
     "    while i < times { out += name + punct; i += 1; }\n"
     "    return out;\n}\n"
     "fn main() -> Int { println(greet(\"hi\"));"
     " println(greet(punct: \"?\", name: \"yo\", times: 2)); return 0; }\n",
     "hi!\nyo?yo?\n",
     ["fn greet(name: String, punct: String = \"!\", times: Int = 1) -> String {",
      "greet(punct: \"?\", name: \"yo\", times: 2)"]),
    ("annotations",
     "@deprecated(\"use greet instead\")\n"
     "fn old_greet(name: String) -> String { return \"hi \" + name; }\n"
     "@allow(deprecated)\nfn legacy() -> String { return old_greet(\"legacy\"); }\n"
     "@must_use\nfn compute(x: Int) -> Int { return x * 2; }\n"
     "@deprecated(\"old const\")\nconst OLD: Int = 1;\n"
     "fn main() -> Int { println(legacy()); println(compute(21)); return 0; }\n",
     "hi legacy\n42\n",
     ["@deprecated(\"use greet instead\")", "@allow(deprecated)", "@must_use",
      "@deprecated(\"old const\")\nconst OLD: Int = 1;"]),
    ("contracts",
     "fn withdraw(balance: Int, amount: Int) -> Int\n"
     "    requires amount > 0\n"
     "    ensures result == old(balance) - amount\n"
     "{\n    return balance - amount;\n}\n"
     "fn main() -> Int { println(withdraw(100, 30)); return 0; }\n",
     "70\n",
     ["    requires amount > 0\n    ensures result == old(balance) - amount {"]),
    ("trait_contract",
     "trait Greeter {\n"
     "    fn greet(self: &Self, name: String) -> String requires name.len() > 0;\n}\n"
     "struct Hi { }\n"
     "impl Greeter for Hi {\n"
     "    fn greet(self: &Self, name: String) -> String { return \"hi \" + name; }\n}\n"
     "fn main() -> Int { let h = Hi {}; println(h.greet(\"yev\")); return 0; }\n",
     "hi yev\n",
     ["requires name.len() > 0;"]),
    ("class_invariant_abstract",
     "abstract class Account {\n"
     "    protected balance: Int = 0,\n"
     "    invariant self.balance >= 0\n"
     "    pub fn get(self: &Self) -> Int { return self.balance; }\n"
     "    abstract fn kind(self: &Self) -> String;\n}\n"
     "class Savings extends Account {\n"
     "    pub fn new(start: Int) -> Savings { return Savings { balance: start }; }\n"
     "    override fn kind(self: &Self) -> String { return \"savings\"; }\n"
     "    pub fn deposit(self: &mut Self, amount: Int) -> Unit\n"
     "        requires amount > 0\n"
     "    { self.balance += amount; }\n}\n"
     "fn main() -> Int { var s = Savings::new(10); s.deposit(5);"
     " println(s.get()); println(s.kind()); return 0; }\n",
     "15\nsavings\n",
     ["invariant self.balance >= 0", "abstract fn kind(self: &Self) -> String;",
      "override fn kind", "requires amount > 0 {"]),
    ("loop_clauses",
     "fn main() -> Int {\n"
     "    var i = 0; var sum = 0;\n"
     "    while i < 5 invariant sum == i * (i - 1) / 2 variant 5 - i"
     " { sum += i; i += 1; }\n"
     "    println(sum);\n"
     "    var j = 0;\n"
     "    outer: loop invariant j >= 0 { j += 1; if j >= 3 { break outer; } }\n"
     "    println(j);\n"
     "    for k in 0..3 invariant k >= 0 { println(k); }\n"
     "    return 0;\n}\n",
     "10\n3\n0\n1\n2\n",
     ["        invariant sum == i * (i - 1) / 2\n        variant 5 - i {",
      "outer: loop\n        invariant j >= 0 {"]),
    ("actor_generic",
     "actor Store<T> {\n"
     "    value: T,\n"
     "    fn put(self: &mut Self, v: T) -> Unit { self.value = v; }\n"
     "    fn echo(self: &Self, v: T) -> T { return v; }\n"
     "}\n"
     "fn main() -> Int {\n"
     "    let (store, done) = Store::spawn(8, 1);\n"
     "    store.put(41);\n"
     "    println(store.echo(41) + 1);\n"
     "    store.stop();\n"
     "    println(done.join().value);\n"
     "    return 0;\n}\n",
     "42\n41\n",
     ["actor Store<T> {"]),
    ("generators",
     "generator fn squares(n: Int) -> Int\n"
     "    requires n >= 0\n"
     "    ensures result.len() == n\n"
     "{\n    var i = 0;\n    while i < n { yield i * i; i += 1; }\n}\n"
     "generator fn more() -> Int { yield from squares(3); yield 100; }\n"
     "lazy generator fn count(n: Int) -> Int {\n"
     "    var i = 0;\n    while i < n { yield i; i += 1; }\n}\n"
     "fn main() -> Int {\n"
     "    println(squares(4)[3]);\n"
     "    println(more().len());\n"
     "    var g = count(3);\n"
     "    println(match g.next() { Some(n) => n, None => 0 - 1 });\n"
     "    println(match g.next() { Some(n) => n, None => 0 - 1 });\n"
     "    return 0;\n}\n",
     "9\n4\n0\n1\n",
     ["generator fn squares", "yield from squares(3);", "lazy generator fn count"]),
    ("plain_class_impl_mods_property",
     "class Counter { value: Int\n"
     "    fn inc(self: &mut Self) -> Unit { self.value += 1; }\n"
     "    get doubled -> Int { return self.value * 2; }\n}\n"
     "class P { x: Int }\n"
     "impl P {\n"
     "    private fn getx(self: &Self) -> Int { return self.x; }\n"
     "    pub fn show(self: &Self) -> Int { return self.getx(); }\n"
     "    get tripled -> Int { return self.x * 3; }\n"
     "    set scaled(v: Int) { self.x = v; }\n"
     "}\n"
     "fn main() -> Int {\n"
     "    var c = Counter { value: 1 }; c.inc();\n"
     "    println(c.value); println(c.doubled);\n"
     "    var p = P { x: 3 };\n"
     "    println(p.show()); println(p.tripled);\n"
     "    p.scaled = 10; println(p.x);\n"
     "    return 0;\n}\n",
     "2\n4\n3\n9\n10\n",
     ["class Counter {", "    get doubled -> Int {",
      "    private fn getx", "    pub fn show", "    set scaled(v: Int) {"]),
    ("arabic",
     "// تعليق عربي قبل الدالة\n"
     "macro ضعف(x) => x + x;\n"
     "/// توثيق الجمع\n"
     "fn جمع(أ: Int, ب: Int) -> Int { return أ + ب; } // جمع عددين\n"
     "fn main() -> Int {\n"
     "    let الاسم = \"سلام // ليس تعليق\";\n"
     "    println(الاسم);\n"
     "    println(جمع(20, 22));\n"
     "    println(ضعف!(21));\n"
     "    println('ع');\n"
     "    return 0;\n}\n",
     "سلام // ليس تعليق\n42\n42\nع\n",
     ["macro ضعف(x) => x + x;", "/// توثيق الجمع", "} // جمع عددين"]),
    ("comments_positions",
     "/// Doc for f.\n/// Second line.\n"
     "fn f() -> Int { return 1; } // after f\n"
     "fn main() -> Int {\n"
     "    println(f()); // trailing\n"
     "\n"
     "    /* block\n"
     "       indented\n"
     "         more */\n"
     "    let x = 1 + /* mid */ 2;\n"
     "    println(x);\n"
     "    // last in block\n"
     "    return 0;\n"
     "}\n"
     "fn empty() -> Unit {\n"
     "    // inside empty\n"
     "}\n",
     "1\n3\n",
     ["/// Doc for f.\n/// Second line.\nfn f()",
      "} // after f",
      "    println(f()); // trailing\n\n    /* block\n    indented\n      more */",
      "    let x = 1 + /* mid */ 2;",
      "    // last in block\n    return 0;",
      "fn empty() -> Unit {\n    // inside empty\n}"]),
    ("strings_floats",
     "macro twice(x) => x + x;\n"
     "fn main() -> Int {\n"
     "    println(\"// not /* comment */\");\n"
     "    println(f\"v={twice!(2)} // tail\");\n"
     "    println(\"a\\u{1}b\");\n"
     "    println(5e-324);\n"
     "    println(1.5);\n"
     "    println('/');\n"
     "    return 0;\n}\n",
     "// not /* comment */\nv=4 // tail\na\x01b\n4.940656e-324\n1.5\n/\n",
     ["println(5e-324);", 'println("a\\u{1}b");']),
    # Closure10 stage 9: if let / while let are preserved as
    # written instead of canonicalized to match (this case
    # previously expected the desugaring).
    ("if_let_preserved",
     "fn main() -> Int {\n"
     "    let v: Option<Int> = Option::Some(3);\n"
     "    if let Some(n) = v { println(n); } else { println(0); }\n"
     "    var w: Option<Int> = Option::Some(4);\n"
     "    while let Some(n) = w { println(n); w = Option::None; }\n"
     "    return 0;\n}\n",
     "3\n4\n",
     ["if let Some(n) = v {", "while let Some(n) = w {"]),
    ("match_select_comments",
     "fn main() -> Int {\n"
     "    let v: Option<Int> = Option::Some(3);\n"
     "    println(match v {\n"
     "        // some arm\n"
     "        Some(n) => n, // the value\n"
     "        None => 0,\n"
     "        // end of match\n"
     "    });\n"
     "    return 0;\n}\n",
     "3\n",
     ["        // some arm\n        Some(n) => n, // the value",
      "        // end of match\n    });"]),
    ("list_element_comments",
     "fn main() -> Int {\n"
     "    let bad = [\n"
     "        \"80\",  // index 0\n"
     "        \"ff\",  // index 127\n"
     "        \"40\",  // truncated\n"
     "    ];\n"
     "    println(bad.len());\n"
     "    return 0;\n}\n",
     "3\n",
     ["let bad = [\"80\", // index 0\n        \"ff\", // index 127\n        \"40\" // truncated\n        ];"]),
    ("generic_default_named",
     "fn pick<T>(value: T, fallback: Int = 7) -> Int { return fallback; }\n"
     "fn main() -> Int {\n"
     "    println(pick(1));\n"
     "    println(pick(\"s\", fallback: 9));\n"
     "    return 0;\n}\n",
     "7\n9\n",
     ["fn pick<T>(value: T, fallback: Int = 7) -> Int {"]),
]


def crafted(tmp):
    print("== crafted edge cases ==")
    for name, src, expected, substrings in CRAFTED:
        rc, once, se = fmt_text(src, tmp, name + ".yev")
        check(rc == 0, f"{name}: formats", se.strip()[:200])
        if rc != 0:
            continue
        rc2, twice, se2 = fmt_text(once, tmp, name + "_fmt.yev")
        check(rc2 == 0 and twice == once, f"{name}: idempotent", se2.strip()[:200])
        check(extract_comments(src) == extract_comments(once),
              f"{name}: comments preserved")
        for sub in substrings:
            check(sub in once, f"{name}: formatted contains {sub!r}",
                  f"formatted:\n{once}")
        orig_path = os.path.join(tmp, name + ".yev")
        fmt_path = os.path.join(tmp, name + "_fmt.yev")
        orig = build_and_run(orig_path, os.path.join(tmp, name + "_orig"))
        fmted = build_and_run(fmt_path, os.path.join(tmp, name + "_fmtbin"))
        check(orig == fmted, f"{name}: runs identically",
              f"orig={orig} fmt={fmted}")
        if expected is not None:
            check(orig == (0, expected), f"{name}: expected stdout",
                  f"got {orig!r} want {(0, expected)!r}")


# ---------------------------------------------------------------- outside

MESSY = """// متجر صغير — outside trial
@derive(Debug,Eq,Clone,Default)
struct Item{name:String,price:Int}
macro total(a,b)=>a+b;
@must_use
fn checkout(item:&Item,count:Int=1)->Int requires count>0 ensures result>=0
{return total!(item.price*count,0);}
actor Till{total:Int,
fn add(self:&mut Self,amount:Int)->Unit{self.total+=amount;}
fn get(self:&Self)->Int{return self.total;}}
fn main()->Int{
let apple=Item{name:"تفاح",price:30};
println(apple.debug());
println(checkout(&apple,count:3));
let (till,done)=Till::spawn(8,0);
till.add(checkout(&apple,count:3));
println(till.get());
till.stop();
println(done.join().total);
return 0;}
"""


def outside_trial(tmp):
    print("== outside trial: fmt -w / --check / run ==")
    path = os.path.join(tmp, "shop.yev")
    with open(path, "w") as fh:
        fh.write(MESSY)
    before = build_and_run(path, os.path.join(tmp, "shop_before"))
    check(before[0] == 0, "messy program runs before fmt", str(before))
    rc, _so, se = run([YEVC, "fmt", "--check", path])
    check(rc == 1, "fmt --check reports messy file unformatted")
    rc, _so, se = run([YEVC, "fmt", "-w", path])
    check(rc == 0, "fmt -w succeeds on meta program", se.strip()[:200])
    with open(path) as fh:
        formatted = fh.read()
    check("@derive(Debug, Eq, Clone, Default)" in formatted
          and "actor Till {" in formatted
          and "checkout(&apple, count: 3)" in formatted,
          "formatted program keeps meta forms as written", formatted)
    rc, _so, _se = run([YEVC, "fmt", "--check", path])
    check(rc == 0, "fmt --check passes after fmt -w")
    rc, _so, _se = run([YEVC, "fmt", "-w", path])
    with open(path) as fh:
        check(rc == 0 and fh.read() == formatted, "second fmt -w is a no-op")
    after = build_and_run(path, os.path.join(tmp, "shop_after"))
    check(after == before, "program output unchanged by fmt -w",
          f"before={before} after={after}")
    print("  formatted outside-trial program:")
    for line in formatted.splitlines():
        print(f"    {line}")


INVALID = [
    ("unknown_macro", "fn main() -> Int { println(nope!(1)); return 0; }\n"),
    ("bad_derive", "@derive(Nope)\nstruct P { x: Int }\nfn main() -> Int { return 0; }\n"),
    ("unknown_annotation", "@nope\nfn main() -> Int { return 0; }\n"),
    ("bad_named_arg",
     "fn f(a: Int) -> Int { return a; }\n"
     "fn main() -> Int { println(f(b: 1)); return 0; }\n"),
    ("duplicate_macro",
     "macro m(x) => x;\nmacro m(x) => x;\nfn main() -> Int { return 0; }\n"),
    # @derive on an extended class is supported since
    # closure stage 1; an unknown derive there still rejects.
    ("derive_unknown_on_extended",
     "class A { pub x: Int }\n@derive(Nope)\nclass B extends A { pub y: Int }\n"
     "fn main() -> Int { return 0; }\n"),
]


def invalid(tmp):
    print("== invalid metaprogramming still rejected ==")
    for name, src in INVALID:
        path = os.path.join(tmp, name + ".yev")
        with open(path, "w") as fh:
            fh.write(src)
        rc, _so, se = run([YEVC, "fmt", path])
        check(rc != 0, f"{name}: fmt rejects", se.strip()[:160])
        rc, _so, _se = run([YEVC, "fmt", "-w", path])
        with open(path) as fh:
            check(rc != 0 and fh.read() == src,
                  f"{name}: fmt -w leaves file untouched")


def main():
    if not os.path.exists(YEVC):
        print(f"yevc not built at {YEVC}; run cargo build first")
        return 1
    with tempfile.TemporaryDirectory(prefix="yev-deepen9-fmt-", dir=_check_tmp_parent()) as tmp:
        corpus(tmp)
        crafted(tmp)
        outside_trial(tmp)
        invalid(tmp)
    print(f"\n{CHECKS} checks, {len(FAILURES)} failures")
    for failure in FAILURES:
        print(f"  FAILED: {failure}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
