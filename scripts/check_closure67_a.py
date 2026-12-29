#!/usr/bin/env python3
r"""Closure67-a: compiler/self-host parity + Studio i18n.

Closes the named remainders from docs/closure66-a.md,
each reproduced against the base (53191db) self-hosted
tools before fixing:

1. Overloaded values in the syntactic contexts the
   self-hosted tools still rejected while Stage 0
   accepted them: field/index assignment, an overloaded
   callee selected by its other arguments, a generic
   callee bound by other arguments or by the expected
   return type, nested/unspaced generic annotations,
   closure return/tail, block tail, variant-constructor
   payloads, closure-parameter annotations, and
   fn-field/index/paren callees. Root causes included
   lt_encode_type passing `-` through (an overloaded
   declaration with an fn-type parameter mangled to a
   name containing `->`), byte scans counting the `>`
   of `->` as an angle bracket, the overload call pass
   skipping its own arguments, and lt_unify not
   descending into fn types.
2. `super.method` as a value: Stage 0 now reports the
   real E102 (it said "no field"), and the self-hosted
   checker/compiler reject it too (checker accepted).
3. Variadic trait/interface methods, trait-impl
   methods and actor handlers: clean E205 in Stage 0
   and all self-hosted tools (Stage 0 gave a parse
   error / nonsense mismatch; self-host accepted).
4. Checker: a block-bodied closure without a written
   return type takes it from its `return` statements.
5. Studio UI language: selectable English/Arabic
   (in-page selector persisted in localStorage,
   `?lang=` override, `--lang`/`YEV_STUDIO_LANG`
   server default), full string tables, RTL Arabic /
   LTR English. Verified below in both modes.

Sequential only. Stale-yevc gate: if
target/release/yevc is missing or older than the Rust
sources, it is rebuilt first (a stale compiler once
kept fixes out of the shipped binary); set YEVC to
override. The full self-host fixed-point re-run
(byte-identical asm1/asm2) is recorded in
docs/closure67-a.md; it is not part of this script. Honest remainders are in
docs/closure67-a.md.
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok, detail=""):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)
        if detail:
            print(detail[-2000:])


def run(cmd, timeout=900, env=None):
    return subprocess.run(cmd, capture_output=True,
                          text=True, timeout=timeout,
                          env=env)


for tool in ("parser", "checker", "compiler"):
    text = (ROOT / "selfhost" / f"{tool}.yev").read_text()
    check(f"selfhost {tool} Closure67-a markers",
          text.count("Closure67-a") >= 10)

# ---- stale-yevc gate ---------------------------------
YEVC = os.environ.get("YEVC", "")
if not YEVC or not pathlib.Path(YEVC).is_file():
    cand = ROOT / "target" / "release" / "yevc"
    stale = not cand.is_file()
    if not stale:
        built = cand.stat().st_mtime
        sources = list((ROOT / "src").rglob("*.rs"))
        sources.append(ROOT / "Cargo.toml")
        stale = any(p.stat().st_mtime > built
                    for p in sources)
    if stale:
        cargo = shutil.which("cargo") or str(
            pathlib.Path.home() / ".cargo" / "bin"
            / "cargo")
        print("building fresh release yevc "
              "(stale-yevc gate)")
        r = run([cargo, "build", "--release"],
                timeout=1800)
        check("fresh release yevc builds",
              r.returncode == 0, r.stdout + r.stderr)
    YEVC = str(cand)
if not pathlib.Path(YEVC).is_file():
    print("FAIL - yevc not built")
    sys.exit(1)

EXPECTED_EXAMPLE = (
    "2\nhi?\n3\n4\n5\n6\n7\n8\n9\n10\n11\n12\n13\n14\n")

PRE = """fn pick(x: Int) -> Int { return x + 1; }
fn pick(x: String) -> String { return x + "?"; }
struct H { f: fn(Int) -> Int }
struct Box<T> { value: T }
"""

PARITY = [
    ("overloaded_callee", PRE + """fn apply(f: fn(Int) -> Int, x: Int) -> Int {
    return f(x); }
fn apply(f: fn(String) -> String, x: String)
    -> String { return f(x); }
fn main() -> Int {
    println(to_string(apply(pick, 1)));
    println(apply(pick, "hi"));
    return 0; }
""", "2\nhi?\n"),
    ("generic_callee", PRE + """fn apply<T>(f: fn(T) -> T, x: T) -> T {
    return f(x); }
fn id<T>(f: fn(T) -> T) -> fn(T) -> T { return f; }
fn main() -> Int {
    println(to_string(apply(pick, 1)));
    let g: fn(Int) -> Int = id(pick);
    println(to_string(g(2)));
    return 0; }
""", "2\n3\n"),
    ("assign_contexts", PRE + """fn main() -> Int {
    var h = H { f: pick };
    h.f = pick;
    println(to_string(h.f(1)));
    var fs: List<fn(Int) -> Int> = [pick];
    fs[0] = pick;
    println(to_string(fs[0](2)));
    return 0; }
""", "2\n3\n"),
    ("nested_unspaced", PRE + """fn main() -> Int {
    let a: List<List<fn(Int) -> Int>> = [[pick]];
    println(to_string(a[0][0](1)));
    let b:Box<fn(Int)->Int>=Box{value:pick};
    println(to_string(b.value(2)));
    let c: List<List<fn(Int)->Int>>=[[pick]];
    println(to_string(c[0][0](3)));
    return 0; }
""", "2\n3\n4\n"),
    ("closure_block", PRE + """fn main() -> Int {
    let m = || -> fn(Int) -> Int { return pick; };
    println(to_string(m()(1)));
    let m2: fn() -> fn(Int) -> Int = || {
        return pick; };
    println(to_string(m2()(2)));
    let b: fn(Int) -> Int = { let x = 1; pick };
    println(to_string(b(3)));
    let call_it = |f: fn(Int) -> Int| -> Int {
        return f(4); };
    println(to_string(call_it(pick)));
    return 0; }
""", "2\n3\n4\n5\n"),
    ("variant_payload", PRE + """fn make() -> Option<fn(Int) -> Int> {
    return Option::Some(pick); }
fn take(o: Result<fn(Int) -> Int, String>) -> Int {
    return match o {
        Result::Ok(f) => f(2),
        Result::Err(e) => 0 }; }
fn main() -> Int {
    let f: fn(Int) -> Int = match make() {
        Option::Some(g) => g,
        Option::None => pick };
    println(to_string(f(1)));
    let r: Result<fn(Int) -> Int, String> =
        Result::Ok(pick);
    println(to_string(take(r)));
    return 0; }
""", "2\n3\n"),
    ("callable_callees", PRE + """struct G { g: fn(fn(Int) -> Int) -> Int }
fn main() -> Int {
    let h = G { g: |f: fn(Int) -> Int| -> Int {
        return f(1); } };
    println(to_string(h.g(pick)));
    let gs: List<fn(fn(Int) -> Int) -> Int> =
        [|f: fn(Int) -> Int| -> Int {
            return f(2); }];
    println(to_string(gs[0](pick)));
    let g: fn(fn(Int) -> Int) -> Int =
        |f: fn(Int) -> Int| -> Int { return f(3); };
    println(to_string((g)(pick)));
    return 0; }
""", "2\n3\n4\n"),
    ("derive_ord_hash", """@derive(Ord, Hash, Eq)
struct S { n: Int }
fn main() -> Int {
    let a = S { n: 1 };
    let b = S { n: 2 };
    println(to_string(a.cmp(&b)));
    println(to_string(a.hash() == a.hash()));
    return 0; }
""", "-1\ntrue\n"),
    ("must_use_nontracking", """@must_use fn make() -> Int { return 1; }
fn main() -> Int {
    let (a, b) = (make(), 2);
    println(to_string(a + b));
    let c = match Option::Some(make()) {
        Option::Some(v) => v,
        Option::None => 0 };
    println(to_string(c));
    return 0; }
""", "3\n1\n"),
]

# Rejected by Stage 0 and all self-hosted tools.
NEGATIVE_LT = [
    ("variadic_trait",
     "trait T { fn go(self: &Self, xs: Int...)"
     " -> Int; }\n"
     "fn main() -> Int { return 0; }\n", "E205"),
    ("variadic_interface",
     "interface T { fn go(self: &Self, xs: Int...)"
     " -> Int; }\n"
     "fn main() -> Int { return 0; }\n", "E205"),
    ("variadic_actor",
     "actor A { fn go(xs: Int...) -> Int"
     " { return xs.len(); } }\n"
     "fn main() -> Int { return 0; }\n", "E205"),
    # @derive(Ord/Hash) were E205 remainders in batch 67;
    # closure68-a implemented them, so they are positive
    # parity cases above now, not negatives.
    ("fn_param_pattern",
     "fn add((a, b): (Int, Int)) -> Int"
     " { return a + b; }\n"
     "fn main() -> Int { return 0; }\n", "E002"),
    ("ambiguous_callee", PRE + """fn apply(f: fn(Int) -> Int, x: Int) -> Int {
    return f(x); }
fn apply(f: fn(String) -> String, x: Int)
    -> String { return f("x"); }
fn main() -> Int {
    println(to_string(apply(pick, 1)));
    return 0; }
""", "E102"),
    ("generic_unbound", PRE + """fn id<T>(f: fn(T) -> T) -> fn(T) -> T {
    return f; }
fn main() -> Int {
    let g = id(pick);
    println(to_string(g(1)));
    return 0; }
""", "E102"),
    ("discarded_value", PRE + """fn main() -> Int { pick; return 0; }
""", "E102"),
    ("sibling_inference", PRE + """fn main() -> Int {
    let fs = [pick, pick];
    println(to_string(fs[0](1)));
    return 0; }
""", "E102"),
]

# Rejected by Stage 0, self-host checker and compiler
# (parser is syntax-only for these).
NEGATIVE_CORE = [
    ("super_bound_value",
     "class A { fn speak(self: &Self) -> Int"
     " { return 1; } }\n"
     "class B extends A {"
     " fn get(self: &Self) -> Int"
     " { let f = super.speak; return f(); } }\n"
     "fn main() -> Int { return 0; }\n", "E102"),
    ("const_fn_value", PRE + """const F: fn(Int) -> Int = pick;
fn main() -> Int { return 0; }
""", "E102"),
    ("default_param_fn_value", PRE + """fn g(f: fn(Int) -> Int = pick) -> Int {
    return f(1); }
fn main() -> Int { return g(); }
""", "E205"),
]

with tempfile.TemporaryDirectory() as td:
    tmp = pathlib.Path(td)
    example = ROOT / "examples" / "closure67_a.yev"
    for label, opt in (("plain", []),
                       ("--opt", ["--opt"])):
        exe = tmp / ("example"
                     + label.replace("-", "_"))
        r = run([YEVC, "build", str(example),
                 "-o", str(exe)] + opt)
        check(f"example builds {label}",
              r.returncode == 0, r.stdout + r.stderr)
        if r.returncode == 0:
            r = run([str(exe)])
            check(f"example output {label}",
                  r.returncode == 0
                  and r.stdout == EXPECTED_EXAMPLE,
                  r.stdout + r.stderr)
    for emit in ("emit-yir", "emit-asm",
                 "emit-asm-aarch64"):
        r = run([YEVC, emit, str(example)])
        check(f"{emit} example",
              r.returncode == 0 and len(r.stdout) > 100,
              r.stderr)
    r = run([YEVC, "fmt", str(example)])
    check("fmt example", r.returncode == 0, r.stderr)
    formatted = tmp / "fmt_out.yev"
    formatted.write_text(r.stdout)
    r2 = run([YEVC, "fmt", str(formatted)])
    check("fmt idempotent (example)",
          r2.stdout == r.stdout, r2.stdout + r2.stderr)

    # Self-hosted tools, built sequentially.
    tools = {}
    for tool in ("parser", "checker", "compiler"):
        exe = tmp / f"sh-{tool}"
        r = run([YEVC, "build",
                 str(ROOT / "selfhost" / f"{tool}.yev"),
                 "-o", str(exe)])
        check(f"selfhost {tool} builds",
              r.returncode == 0, r.stdout + r.stderr)
        tools[tool] = str(exe)

    def selfhost_run(f):
        rcomp = run([tools["compiler"], str(f)])
        if rcomp.returncode != 0:
            return "<compile failed>", rcomp.stderr
        asm = tmp / (f.stem + ".s")
        asm.write_text(rcomp.stdout)
        exe = tmp / (f.stem + "_sh")
        ra = run([YEVC, "assemble", str(asm),
                  "-o", str(exe)])
        if ra.returncode != 0:
            return "<assemble failed>", ra.stderr
        return run([str(exe)]).stdout, ""

    rp = run([tools["parser"], str(example),
              "--compact"])
    rc = run([tools["checker"], str(example)])
    check("example parser+checker accept",
          rp.returncode == 0 and rc.returncode == 0,
          rp.stderr + rc.stdout + rc.stderr)
    out_sh, err = selfhost_run(example)
    check("example selfhost output matches",
          out_sh == EXPECTED_EXAMPLE,
          f"selfhost={out_sh!r} err={err[-500:]!r}")

    for name, src, expected in PARITY:
        f = tmp / f"par_{name}.yev"
        f.write_text(src)
        r0 = run([YEVC, "check", str(f)])
        rp = run([tools["parser"], str(f), "--compact"])
        rc = run([tools["checker"], str(f)])
        check(f"parity {name} accept",
              r0.returncode == 0 and rp.returncode == 0
              and rc.returncode == 0,
              r0.stdout + r0.stderr + rp.stderr
              + rc.stdout + rc.stderr)
        exe0 = tmp / f"par_{name}_stage0"
        r = run([YEVC, "build", str(f), "-o", str(exe0)])
        out0 = run([str(exe0)]).stdout \
            if r.returncode == 0 else "<build failed>"
        out_sh, err = selfhost_run(f)
        check(f"parity {name} outputs match",
              out0 == expected and out_sh == expected,
              f"stage0={out0!r} selfhost={out_sh!r} "
              f"expected={expected!r} err={err[-500:]!r}")

    for name, src, code in NEGATIVE_LT:
        f = tmp / f"neglt_{name}.yev"
        f.write_text(src)
        r0 = run([YEVC, "check", str(f)])
        rp = run([tools["parser"], str(f), "--compact"])
        rc = run([tools["checker"], str(f)])
        rcomp = run([tools["compiler"], str(f)])
        check(f"negative {name} rejected by all ({code})",
              r0.returncode != 0 and rp.returncode != 0
              and rc.returncode != 0
              and rcomp.returncode != 0
              and code in (r0.stdout + r0.stderr)
              and code in (rc.stdout + rc.stderr),
              f"stage0={r0.returncode} "
              f"parser={rp.returncode} "
              f"checker={rc.returncode} "
              f"compiler={rcomp.returncode}\n"
              + r0.stdout + r0.stderr + rp.stderr
              + rc.stdout + rc.stderr
              + rcomp.stderr[-500:])

    for name, src, code in NEGATIVE_CORE:
        f = tmp / f"neg_{name}.yev"
        f.write_text(src)
        r0 = run([YEVC, "check", str(f)])
        rc = run([tools["checker"], str(f)])
        rcomp = run([tools["compiler"], str(f)])
        check(f"negative {name} rejected ({code})",
              r0.returncode != 0 and rc.returncode != 0
              and rcomp.returncode != 0
              and code in (r0.stdout + r0.stderr)
              and code in (rc.stdout + rc.stderr),
              f"stage0={r0.returncode} "
              f"checker={rc.returncode} "
              f"compiler={rcomp.returncode}\n"
              + r0.stdout + r0.stderr + rc.stdout
              + rc.stderr + rcomp.stderr[-500:])

    # ---- Studio UI language, both modes --------------
    ui = (ROOT / "studio" / "src" / "ui.html").read_text()
    lib = (ROOT / "studio" / "src" / "lib.rs").read_text()
    main_rs = (ROOT / "studio" / "src"
               / "main.rs").read_text()
    check("studio selector + persistence + server default",
          'id="ui-lang"' in ui
          and "yev-studio-lang" in ui
          and "with_ui_lang" in lib
          and "--lang" in main_rs
          and "YEV_STUDIO_LANG" in main_rs
          and '<html lang="ar" dir="rtl">' in ui)
    node = shutil.which("node")
    if node:
        for i, script in enumerate(
                re.findall(r"<script>(.*?)</script>",
                           ui, re.S)):
            sf = tmp / f"ui{i}.js"
            sf.write_text(script)
            r = run([node, "--check", str(sf)])
            check(f"studio script {i} parses",
                  r.returncode == 0, r.stderr)
        # Simulate applyLanguage in both modes with a
        # fake DOM built from the real data-i18n attrs.
        attrs = re.findall(
            r'data-i18n(?:-(title|aria|placeholder))?'
            r'="([A-Za-z0-9_]+)"', ui)
        used = sorted({k for _, k in attrs})
        start = ui.index("const STRINGS")
        end = ui.index("const editor")
        block = ui[start:end]
        sim = tmp / "studio_sim.js"
        sim.write_text("""
const usedKeys = %s;
const elements = usedKeys.map(k => ({
  dataset: {i18n: k}, textContent: "",
  title: "", placeholder: "",
  setAttribute(n, v) { this[n] = v; },
  getAttribute(n) {
    return n === "data-i18n" ? this.dataset.i18n
      : this[n]; },
}));
const byAttr = {
  "[data-i18n]": elements,
  "[data-i18n-title]": [],
  "[data-i18n-aria]": [],
  "[data-i18n-placeholder]": [],
};
const store = {};
global.localStorage = {
  getItem: k => store[k] ?? null,
  setItem: (k, v) => { store[k] = v; },
};
global.location = {search: ""};
global.window = {location: global.location};
global.document = {
  documentElement: {lang: "ar", dir: "rtl"},
  title: "",
  querySelectorAll: sel => byAttr[sel] || [],
  getElementById: id => id === "ui-lang"
    ? {value: ""} : null,
};
%s
const out = {};
out.arKeys = Object.keys(STRINGS.ar).sort();
out.enKeys = Object.keys(STRINGS.en).sort();
out.usedMissing = usedKeys.filter(
  k => !(k in STRINGS.ar) || !(k in STRINGS.en));
applyLanguage("en");
out.en = {lang: document.documentElement.lang,
          dir: document.documentElement.dir,
          title: document.title,
          stored: store["yev-studio-lang"],
          sample: elements.find(
            e => e.dataset.i18n === "run")
            ?.textContent};
applyLanguage("ar");
out.ar = {lang: document.documentElement.lang,
          dir: document.documentElement.dir,
          title: document.title,
          stored: store["yev-studio-lang"],
          sample: elements.find(
            e => e.dataset.i18n === "run")
            ?.textContent};
out.initialStored = initialLanguage();
location.search = "?lang=en";
out.initialUrl = initialLanguage();
console.log(JSON.stringify(out));
""" % (json.dumps(used), block))
        r = run([node, str(sim)])
        ok = r.returncode == 0
        detail = r.stderr
        if ok:
            out = json.loads(r.stdout)
            ok = (
                out["arKeys"] == out["enKeys"]
                and len(out["arKeys"]) >= 150
                and out["usedMissing"] == []
                and out["en"]["lang"] == "en"
                and out["en"]["dir"] == "ltr"
                and out["en"]["stored"] == "en"
                and out["ar"]["lang"] == "ar"
                and out["ar"]["dir"] == "rtl"
                and out["ar"]["stored"] == "ar"
                and out["en"]["sample"]
                != out["ar"]["sample"]
                and out["en"]["title"]
                != out["ar"]["title"]
                and out["initialStored"] == "ar"
                and out["initialUrl"] == "en")
            detail = json.dumps(out, ensure_ascii=False)
        check("studio both language modes (node DOM sim)",
              ok, detail)
    else:
        check("studio both language modes (node DOM sim)",
              False, "node not found")

print(f"{'FAIL' if fails else 'PASS'} closure67-a "
      f"({len(fails)} failure(s))")
sys.exit(1 if fails else 0)
