#!/usr/bin/env python3
"""Closure batch 12 track B checks: stage 9 remainders.

Formatter: the declared canonicalizations from
docs/deepen9-fmt.md stay preserved as written (if let /
while let chains, pattern let-else, guard let, interpolated
strings incl. nesting, `interface` incl. generic), and
intra-expression comments stay inside the expression
(block comments inline, line comments inline with the
expression continuing on the next line), including comments
inside interpolation holes, which formatting used to drop.
A pattern let-else followed by another statement formats
idempotently (no invented blank line).

Packages: the multi-version graph (0.0.x patch classes,
transitive two-version loader picks, lock pins), target
dependencies (`cfg(...)` expressions, optional target deps,
feature requests unioned over normal + target declarations,
target deps of published packages) and feature unification
(per-version when several versions resolve, across
dependents, `dep/feature`, weak `dep?/feature`, implicit
optional-dependency features).

Blocked tracks (yev.net runtime UTS #46/DNSSEC,
yev.device/media) are not attempted.
"""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
CHECKS = 0
FAILURES = []


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def tmp_parent():
    if os.environ.get("TMPDIR"):
        return None
    parent = ROOT / "target" / "check-tmp"
    parent.mkdir(parents=True, exist_ok=True)
    return str(parent)


def run(cmd, env=None, timeout=300):
    full = dict(os.environ)
    for var in ("YEV_REGISTRY", "YEV_OFFLINE", "YEV_REQUIRE_SIGNATURE"):
        full.pop(var, None)
    full.update(env or {})
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, env=full)


def fmt_once(tmp, source, name="sample.yev"):
    src = tmp / name
    src.write_text(source)
    r = run([str(YEVC), "fmt", str(src)])
    return r, r.stdout


def check_fmt(tmp, source, kept, label, expected_out=None, name="sample.yev"):
    r, formatted = fmt_once(tmp, source, name)
    missing = [text for text in kept if text not in formatted]
    check(r.returncode == 0 and not missing, label,
          f"missing {missing}\n{formatted}{r.stderr}")
    r2, again = fmt_once(tmp, formatted, "again.yev")
    check(r2.returncode == 0 and again == formatted,
          f"{label}: idempotent", again + r2.stderr)
    # Comment multiset is preserved.
    comments = lambda text: sorted(re.findall(r"//[^\n]*|/\*.*?\*/", text, re.S))
    check(comments(source) == comments(formatted),
          f"{label}: comment multiset preserved",
          f"{comments(source)} vs {comments(formatted)}")
    if expected_out is not None:
        src = tmp / name
        src.write_text(formatted)
        exe = tmp / "sample"
        r = run([str(YEVC), "build", str(src), "-o", str(exe)])
        out = run([str(exe)]) if r.returncode == 0 else None
        check(out is not None and out.stdout == expected_out,
              f"{label}: formatted program runs identically",
              (out.stdout if out else r.stdout + r.stderr))


def fmt_section(tmp):
    check_fmt(tmp, '''
interface Show<T> {
    fn show(self: &Self, value: T) -> String;
}
fn main() -> Int {
    let a: Option<Int> = Option::Some(3);
    let b: Option<Int> = Option::Some(4);
    if let Some(x) = a && let Some(y) = b && x < y {
        println(x + y);
    }
    var cur: Option<Int> = Option::Some(2);
    while let Some(v) = cur && v > 0 {
        println(v);
        cur = Option::None;
    }
    guard let g = a else { return 1; };
    var Some(w) = b else { return 2; };
    println(g + w);
    println(f"nested {f"inner {x0()}"} esc={{x}} arabic نص");
    return 0;
}
fn x0() -> Int { return 5; }
''', ["interface Show<T>", "if let Some(x) = a && let Some(y) = b && x < y",
      "while let Some(v) = cur && v > 0", "guard let g = a else",
      "var Some(w) = b else",
      'f"nested {f"inner {x0()}"} esc={{x}} arabic نص"'],
        "fmt preserves if-let/interpolation/interface forms",
        expected_out="7\n2\n7\nnested inner 5 esc={x} arabic نص\n")

    check_fmt(tmp, "fn main() -> Int { let a = 1; let b = /* c */ 2; "
                   "println(a + b); return 0; }\n",
              ["let b = /* c */ 2;"],
              "fmt same-line intra-expression comment not stolen "
              "as previous trailing comment",
              expected_out="3\n")

    check_fmt(tmp, '''
struct Point { x: Int, y: Int }
fn add(a: Int, /* second */ b: Int) -> Int {
    return a /* lhs */ + b;
}
fn main() -> Int {
    let p = Point { x: /* px */ 3, y: 4 };
    let xs = [1, /* two */ 2, 3];
    let v = match p.x {
        n if /* guard */ n > 0 => /* three */ 30,
        _ => 0,
    };
    if /* cond */ p.x > 0 && /* also */ p.y > 0 {
        println(p.x + p.y);
    }
    let opt: Option<Int> = Option::Some(5);
    if let Some(n) = /* scrut */ opt {
        println(n);
    }
    let f = |x: Int, /* y */ y: Int| -> Int { return x + y; };
    println(f"v={/* hole */ v}");
    println(add(p.x, xs[1]) + f(1, 2));
    return 0;
}
''', ["fn add(a: Int, /* second */ b: Int)", "return a + /* lhs */ b;",
      "Point { x: /* px */ 3, y: 4 }", "[1, /* two */ 2, 3]",
      "n if /* guard */ n > 0 => /* three */ 30,",
      "if /* cond */ p.x > 0 && /* also */ p.y > 0",
      "if let Some(n) = /* scrut */ opt",
      "|x: Int, /* y */ y: Int|", 'f"v={/* hole */ v}"'],
        "fmt keeps intra-expression block comments in place",
        expected_out="7\n5\nv=30\n8\n")

    check_fmt(tmp, '''
fn compute(a: Int, b: Int) -> Int { return a * 10 + b; }
fn main() -> Int {
    let xs = [
        1, // one
        2, // two
        3,
    ];
    let v = compute(
        // first arg
        xs[0],
        xs[1] // second arg
    );
    if v > 0 // positive
        && xs[2] > 0 {
        println(v);
    }
    println(xs[0] + xs[1] + xs[2]);
    return 0;
}
''', ["let xs = [1, // one\n        2, // two\n        3];",
      "compute(// first arg\n        xs[0], xs[1] // second arg\n        );",
      "if v > 0 && // positive\n        xs[2] > 0 {"],
        "fmt keeps intra-expression line comments in place",
        expected_out="12\n6\n")


# -------------------------------------------------------- package manager
def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def make_lib(base, name, version, body, deps="", extra=""):
    write(base / "yev.toml",
          f'[package]\nname = "{name}"\nversion = "{version}"\n'
          f'entry = "src/lib.yev"\n\n[dependencies]\n{deps}{extra}')
    write(base / "src/lib.yev", body)


def make_app(base, deps, main, extra=""):
    write(base / "yev.toml",
          '[package]\nname = "app"\nversion = "0.1.0"\n'
          f'entry = "src/main.yev"\n\n[dependencies]\n{deps}{extra}')
    write(base / "src/main.yev", main)
    if (base / "yev.lock").exists():
        (base / "yev.lock").unlink()


def publish(tmp, env, name, version, body, deps="", extra=""):
    lib = tmp / "lib"
    make_lib(lib, name, version, body, deps=deps, extra=extra)
    r = run([str(YEVC), "publish", str(lib), str(tmp / "registry")], env=env)
    if r.returncode != 0:
        raise RuntimeError(f"publish {name} {version}: {r.stdout}{r.stderr}")


def build_app(app, env, *args):
    r = run([str(YEVC), "build", str(app), *args], env=env)
    out = run([str(app / "build/app")]) if r.returncode == 0 else None
    lock = (app / "yev.lock").read_text() if (app / "yev.lock").exists() else ""
    return r, out, lock


def pkg_section(tmp):
    registry = tmp / "registry"
    env = {"YEV_REGISTRY": str(registry)}
    app = tmp / "app"
    host = "linux" if sys.platform.startswith("linux") else "macos"
    other = "windows" if host != "windows" else "linux"

    # --- multiple versions: 0.0.x patch classes + transitive
    for version, value in (("0.0.3", 3), ("0.0.4", 4)):
        publish(tmp, env, "tiny", version,
                f"fn tiny_val() -> Int {{ return {value}; }}\n")
    publish(tmp, env, "tinytop", "1.0.0",
            'import "pkg:tiny";\n'
            "fn tinytop_val() -> Int { return 40 + tiny_val(); }\n",
            deps='tiny = "^0.0.3"\n')
    make_app(app, 'tinytop = "1.0.0"\ntiny = "^0.0.4"\n',
             'import "pkg:tinytop";\nimport "pkg:tiny" as t4;\n'
             "fn main() -> Int { println(tinytop_val()); "
             "println(t4::tiny_val()); return 0; }\n")
    r, out, lock = build_app(app, env)
    check(out is not None and out.stdout == "43\n4\n"
          and 'dependency = "tiny 0.0.3 ' in lock
          and 'dependency = "tiny 0.0.4 ' in lock,
          "pkg multiple versions: 0.0.3 and 0.0.4 side by side",
          r.stdout + r.stderr + lock)
    r = run([str(YEVC), "build", str(app), "--locked"], env=env)
    check(r.returncode == 0, "pkg --locked with 0.0.x versions",
          r.stdout + r.stderr)

    for version, value in (("1.0.0", 1), ("2.0.0", 2)):
        publish(tmp, env, "core", version,
                f"fn core_val() -> Int {{ return {value}; }}\n")
    for version, base in (("1.0.0", 10), ("2.0.0", 20)):
        publish(tmp, env, "wrap", version,
                'import "pkg:core";\n'
                f"fn wrap_val() -> Int {{ return {base} + core_val(); }}\n",
                deps=f'core = "^{version}"\n')
    publish(tmp, env, "wrapmid", "1.0.0",
            'import "pkg:wrap";\n'
            "fn wrapmid_val() -> Int { return wrap_val(); }\n",
            deps='wrap = "^1.0.0"\n')
    make_app(app, 'wrapmid = "1.0.0"\nwrap = "^2.0.0"\n',
             'import "pkg:wrapmid";\nimport "pkg:wrap" as w2;\n'
             "fn main() -> Int { println(wrapmid_val()); "
             "println(w2::wrap_val()); return 0; }\n")
    r, out, lock = build_app(app, env)
    check(out is not None and out.stdout == "11\n22\n"
          and 'dependency = "core 1.0.0 ' in lock
          and 'dependency = "core 2.0.0 ' in lock
          and 'dependency = "wrap 1.0.0 ' in lock
          and 'dependency = "wrap 2.0.0 ' in lock,
          "pkg multi-version graph: transitive core 1.x and 2.x, "
          "loader picks per importer", r.stdout + r.stderr + lock)

    # --- feature unification per resolved version
    publish(tmp, env, "opta", "1.0.0", "fn opta_val() -> Int { return 10; }\n")
    publish(tmp, env, "optb", "1.0.0", "fn optb_val() -> Int { return 20; }\n")
    publish(tmp, env, "helper", "1.0.0",
            'import "pkg:opta";\n'
            "fn helper_val() -> Int { return opta_val(); }\n",
            deps='opta = { version = "^1.0.0", optional = true }\n',
            extra='\n[features]\ndefault = []\na = ["dep:opta"]\n')
    publish(tmp, env, "helper", "2.0.0",
            'import "pkg:optb";\n'
            "fn helper_val() -> Int { return optb_val(); }\n",
            deps='optb = { version = "^1.0.0", optional = true }\n',
            extra='\n[features]\ndefault = []\nb = ["dep:optb"]\n')
    publish(tmp, env, "helpermid", "1.0.0",
            'import "pkg:helper";\n'
            "fn helpermid_val() -> Int { return helper_val(); }\n",
            deps='helper = { version = "^1.0.0", features = ["a"] }\n')
    make_app(app, 'helpermid = "1.0.0"\n'
                  'helper = { version = "^2.0.0", features = ["b"] }\n',
             'import "pkg:helpermid";\nimport "pkg:helper" as h2;\n'
             "fn main() -> Int { println(helpermid_val()); "
             "println(h2::helper_val()); return 0; }\n")
    r, out, lock = build_app(app, env)
    check(out is not None and out.stdout == "10\n20\n"
          and 'dependency = "opta 1.0.0 ' in lock
          and 'dependency = "optb 1.0.0 ' in lock,
          "pkg feature unification is per resolved version "
          "(a on helper 1.x, b on helper 2.x)",
          r.stdout + r.stderr + lock)

    # --- dep/feature, weak dep?/feature, implicit features
    publish(tmp, env, "deep", "1.0.0", "fn deep_val() -> Int { return 7; }\n")
    publish(tmp, env, "optlib", "1.0.0",
            'import "pkg:deep";\n'
            "fn opt_val() -> Int { return deep_val(); }\n",
            deps='deep = { version = "^1.0.0", optional = true }\n',
            extra='\n[features]\ndefault = []\nextra = ["dep:deep"]\n')
    publish(tmp, env, "featlib", "1.0.0",
            'import "pkg:optlib";\n'
            "fn feat_val() -> Int { return opt_val(); }\n",
            deps='optlib = { version = "^1.0.0", optional = true }\n',
            extra='\n[features]\ndefault = []\n'
                  'extra = ["optlib/extra"]\n'
                  'weakonly = ["optlib?/extra"]\n')
    make_app(app, 'featlib = { version = "^1.0.0", features = ["extra"] }\n',
             'import "pkg:featlib";\n'
             "fn main() -> Int { println(feat_val()); return 0; }\n")
    r, out, lock = build_app(app, env)
    check(out is not None and out.stdout == "7\n"
          and 'dependency = "optlib 1.0.0 ' in lock
          and 'dependency = "deep 1.0.0 ' in lock,
          "pkg dep/feature enables the optional dep and its feature",
          r.stdout + r.stderr + lock)
    make_app(app, 'featlib = { version = "^1.0.0", features = ["weakonly"] }\n',
             "fn main() -> Int { println(0); return 0; }\n")
    r = run([str(YEVC), "lock", str(app)], env=env)
    lock = (app / "yev.lock").read_text() if (app / "yev.lock").exists() else ""
    check(r.returncode == 0 and "optlib" not in lock and "deep" not in lock,
          "pkg weak dep?/feature alone enables nothing",
          r.stdout + r.stderr + lock)
    make_app(app, 'featlib = { version = "^1.0.0", '
                  'features = ["weakonly", "optlib"] }\n',
             'import "pkg:featlib";\n'
             "fn main() -> Int { println(feat_val()); return 0; }\n")
    r, out, lock = build_app(app, env)
    check(out is not None and out.stdout == "7\n"
          and 'dependency = "deep 1.0.0 ' in lock,
          "pkg implicit optional-dep feature + weak dep?/feature "
          "applies once enabled", r.stdout + r.stderr + lock)
    # Root default feature carrying dep/feature.
    make_app(app, 'optlib = { version = "^1.0.0", optional = true }\n',
             'import "pkg:optlib";\n'
             "fn main() -> Int { println(opt_val()); return 0; }\n",
             extra='\n[features]\ndefault = ["optlib/extra"]\n')
    r, out, lock = build_app(app, env)
    check(out is not None and out.stdout == "7\n"
          and 'dependency = "deep 1.0.0 ' in lock,
          "pkg root default dep/feature reaches the graph",
          r.stdout + r.stderr + lock)
    make_app(app, "", "fn main() -> Int { return 0; }\n",
             extra='\n[features]\nextra = ["nosuch/extra"]\n')
    r = run([str(YEVC), "build", str(app), "--features", "extra"], env=env)
    check(r.returncode != 0 and "nosuch" in r.stderr,
          "pkg dep/feature naming a non-dependency refused by name",
          r.stdout + r.stderr)

    # --- feature unification across dependents (same version)
    publish(tmp, env, "o1", "1.0.0", "fn o1_val() -> Int { return 1; }\n")
    publish(tmp, env, "o2", "1.0.0", "fn o2_val() -> Int { return 2; }\n")
    publish(tmp, env, "feat2", "1.0.0",
            'import "pkg:o1";\nimport "pkg:o2";\n'
            "fn feat2_val() -> Int { return o1_val() + o2_val(); }\n",
            deps='o1 = { version = "^1.0.0", optional = true }\n'
                 'o2 = { version = "^1.0.0", optional = true }\n',
            extra='\n[features]\ndefault = []\n'
                  'f1 = ["dep:o1"]\nf2 = ["dep:o2"]\n')
    for mid, feature in (("mid1", "f1"), ("mid2", "f2")):
        publish(tmp, env, mid, "1.0.0",
                'import "pkg:feat2";\n'
                f"fn {mid}_val() -> Int {{ return feat2_val(); }}\n",
                deps=f'feat2 = {{ version = "^1.0.0", features = ["{feature}"] }}\n')
    make_app(app, 'mid1 = "1.0.0"\nmid2 = "1.0.0"\n',
             'import "pkg:mid1";\n'
             "fn main() -> Int { println(mid1_val()); return 0; }\n")
    r, out, lock = build_app(app, env)
    check(out is not None and out.stdout == "3\n"
          and 'dependency = "o1 1.0.0 ' in lock
          and 'dependency = "o2 1.0.0 ' in lock,
          "pkg feature unification unions across dependents",
          r.stdout + r.stderr + lock)

    # --- target dependencies: cfg expressions
    publish(tmp, env, "tlib", "1.0.0", "fn tlib_val() -> Int { return 5; }\n")
    make_app(app, "",
             'import "pkg:tlib";\n'
             "fn main() -> Int { println(tlib_val()); return 0; }\n",
             extra=f"\n[target.'cfg(all(target_os = \"{host}\", "
                   f"not(target_os = \"{other}\")))'.dependencies]\n"
                   'tlib = "^1.0.0"\n'
                   f"\n[target.'cfg(target_os = \"{other}\")'.dependencies]\n"
                   'nosuchpkg = "^1.0.0"\n')
    r, out, lock = build_app(app, env)
    check(out is not None and out.stdout == "5\n",
          "pkg target cfg(...) expression matches host, other ignored",
          r.stdout + r.stderr + lock)
    make_app(app, "", "fn main() -> Int { return 0; }\n",
             extra="\n[target.'cfg(plan9)'.dependencies]\ntlib = \"^1.0.0\"\n")
    r = run([str(YEVC), "lock", str(app)], env=env)
    check(r.returncode != 0 and "plan9" in r.stderr,
          "pkg unknown cfg predicate refused by name",
          r.stdout + r.stderr)
    make_app(app, "", "fn main() -> Int { return 0; }\n",
             extra="\n[target.plan9.dependencies]\ntlib = \"^1.0.0\"\n")
    r = run([str(YEVC), "lock", str(app)], env=env)
    check(r.returncode != 0 and "unknown target" in r.stderr,
          "pkg unknown plain target still refused by name",
          r.stdout + r.stderr)

    # --- optional target dependency behind a feature
    make_app(app, "", "fn main() -> Int { println(0); return 0; }\n",
             extra=f"\n[target.{host}.dependencies]\n"
                   'tlib = { version = "^1.0.0", optional = true }\n'
                   '\n[features]\nwitht = ["dep:tlib"]\n')
    r = run([str(YEVC), "lock", str(app)], env=env)
    lock = (app / "yev.lock").read_text() if (app / "yev.lock").exists() else ""
    check(r.returncode == 0 and "tlib" not in lock,
          "pkg optional target dep stays out without its feature",
          r.stdout + r.stderr + lock)
    make_app(app, "",
             'import "pkg:tlib";\n'
             "fn main() -> Int { println(tlib_val()); return 0; }\n",
             extra=f"\n[target.{host}.dependencies]\n"
                   'tlib = { version = "^1.0.0", optional = true }\n'
                   '\n[features]\nwitht = ["dep:tlib"]\n')
    r, out, lock = build_app(app, env, "--features", "witht")
    check(out is not None and out.stdout == "5\n"
          and 'dependency = "tlib 1.0.0 ' in lock,
          "pkg optional target dep joins when its feature is enabled",
          r.stdout + r.stderr + lock)

    # --- feature requests union over normal + target declarations
    make_app(app, 'helper = { version = "^1.0.0", default-features = false }\n',
             'import "pkg:helper";\n'
             "fn main() -> Int { println(helper_val()); return 0; }\n",
             extra=f"\n[target.{host}.dependencies]\n"
                   'helper = { version = "^1.0.0", features = ["a"] }\n')
    r, out, lock = build_app(app, env)
    check(out is not None and out.stdout == "10\n"
          and 'dependency = "opta 1.0.0 ' in lock,
          "pkg target declaration's features unify with the "
          "normal declaration", r.stdout + r.stderr + lock)
    publish(tmp, env, "dopt", "1.0.0", "fn dopt_val() -> Int { return 11; }\n")
    publish(tmp, env, "dlib", "1.0.0",
            'import "pkg:dopt";\n'
            "fn dlib_val() -> Int { return dopt_val(); }\n",
            deps='dopt = { version = "^1.0.0", optional = true }\n',
            extra='\n[features]\ndefault = ["dep:dopt"]\n')
    make_app(app, 'dlib = "^1.0.0"\n',
             'import "pkg:dlib";\n'
             "fn main() -> Int { println(dlib_val()); return 0; }\n",
             extra=f"\n[target.{host}.dependencies]\n"
                   'dlib = { version = "^1.0.0", default-features = false }\n')
    r, out, lock = build_app(app, env)
    check(out is not None and out.stdout == "11\n"
          and 'dependency = "dopt 1.0.0 ' in lock,
          "pkg plain declaration allows default features despite "
          "target default-features = false", r.stdout + r.stderr + lock)

    # --- target dependency of a published package
    publish(tmp, env, "tpub", "1.0.0",
            'import "pkg:tlib";\n'
            "fn tpub_val() -> Int { return tlib_val() + 1; }\n",
            extra=f"\n[target.{host}.dependencies]\ntlib = \"^1.0.0\"\n")
    make_app(app, 'tpub = "^1.0.0"\n',
             'import "pkg:tpub";\n'
             "fn main() -> Int { println(tpub_val()); return 0; }\n")
    r, out, lock = build_app(app, env)
    check(out is not None and out.stdout == "6\n"
          and 'dependency = "tlib 1.0.0 ' in lock,
          "pkg published package's target dep resolves",
          r.stdout + r.stderr + lock)


def main():
    if not YEVC.exists():
        print("yevc binary missing; run cargo build first")
        return 2
    with tempfile.TemporaryDirectory(prefix="yev-closure12-stage9-",
                                     dir=tmp_parent()) as td:
        tmp = Path(td)
        fmt_section(tmp)
        pkg_section(tmp)
    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("failures:", "; ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
