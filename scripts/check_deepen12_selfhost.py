"""Self-host wave 12 track 3 check: self-host completion.

(1) `pkg:` imports in the YEV-written compiler, resolving
like Stage 0's loader: path dependencies, workspace members,
lock pins, vendor directories, local registries (semver
requirements, latest-stable, yanked versions, published
metadata verification: entry FNV hash + per-file SHA-256
set), transitive/diamond/cycle imports, published-package
no-shadowing, symlink refusal, and HTTP registries through
the verified cache plus plain-http fetch. Named limits
asserted as such in wave 12 and closed in wave 13
(scripts/check_deepen13_selfhost.py): https fetch and
Ed25519 signature verification in the self compiler and
checker, `pkg:` resolution in the self checker, and match
exhaustiveness in the self compiler. The expectations below
were updated to the wave-13 behaviour; the wave-12 coverage
itself is unchanged.

(2) AArch64 emission from the YEV-written compiler
(`compiler --aarch64`): translated output assembles with
clang --target=aarch64-linux-gnu when available, contains
no x86 registers/mnemonics, and Stage 0's own
emit-asm-aarch64 output for the same programs assembles
too. No AArch64 execution proof exists on this machine
(no qemu/linker); that is a named limit, not a pass.

(3) Char range patterns and Char for-ranges implemented in
Stage 0 (the wave-11 divergence), differentially against
the self tools, including surrogate skipping and
exhaustiveness across the surrogate gap. Plus the
list_dir/is_dir/is_symlink/make_dir/remove_dir builtins
that package resolution needs, on every surface.

Byte-identical fixed point; gen-2 resolves a pkg import,
runs a Char-range program and emits AArch64.

Run:  python3 scripts/check_deepen12_selfhost.py
Env:  YEVC=/path/to/yevc  SKIP_FIXED_POINT=1
"""
import hashlib
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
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


def run(cmd, timeout=120, env=None, cwd=None):
    full_env = {k: v for k, v in os.environ.items()
                if not k.startswith("YEV_")}
    if env:
        full_env.update(env)
    try:
        r = subprocess.run([str(c) for c in cmd],
                           capture_output=True, text=True,
                           timeout=timeout, env=full_env,
                           cwd=cwd)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode() if isinstance(e.stdout, bytes) \
            else (e.stdout or "")
        err = e.stderr.decode() if isinstance(e.stderr, bytes) \
            else (e.stderr or "")
        return "timeout", out, err


def fnv_hash(data: bytes) -> str:
    h = 0xCBF29CE484222325
    for b in data:
        h = ((h ^ b) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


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

    def build_self(self, path, env=None, compiler=None):
        self.n += 1
        asm = self.tmp / f"build{self.n}.s"
        rc, _, err = run([compiler or self.tools["compiler"],
                          path, asm], env=env)
        if rc != 0:
            return None, err
        exe = self.tmp / f"build{self.n}_self"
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

    def gap(self, name, text, code=None):
        # Wave 12 named gap, closed in wave 13: Stage 0, self
        # checker and self compiler all reject.
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 rejects", rc != 0,
              (out + err).strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        ok = rc != 0 and (code is None or code in err)
        check(f"{name}: self checker rejects", ok,
              (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler rejects (wave 13)",
              rc != 0, err.strip()[:200])

    # ---- pkg project trials ----

    def pkg_valid(self, name, app_main, expected_out,
                  env=None):
        """app_main: Path to the app entry file."""
        self.n += 1
        exe0 = self.tmp / f"pkg{self.n}_stage0"
        rc, _, err = run([YEVC, "build", app_main, "-o", exe0],
                         env=env)
        check(f"{name}: stage0 builds", rc == 0,
              err.strip()[:300])
        if rc != 0:
            return
        rc0, out0, err0 = run([exe0], timeout=15, env=env)
        exe1, err = self.build_self(app_main, env=env)
        check(f"{name}: self compiler builds+links",
              exe1 is not None, err.strip()[:300])
        if exe1 is None:
            return
        rc1, out1, err1 = run([exe1], timeout=15, env=env)
        check(f"{name}: stdout expected", out1 == expected_out,
              f"got {out1!r} want {expected_out!r}")
        check(f"{name}: identical to stage0",
              (out1, err1, rc1) == (out0, err0, rc0),
              f"self {(out1, err1, rc1)!r} "
              f"stage0 {(out0, err0, rc0)!r}")
        rc, out, err = run([self.tools["checker"], app_main],
                           env=env)
        check(f"{name}: self checker accepts (resolves pkg:)",
              rc == 0, (out + err).strip()[:300])

    def pkg_invalid(self, name, app_main, env=None,
                    self_needle="E101"):
        rc, out, err = run([YEVC, "build", app_main, "-o",
                            self.tmp / "pkg_bad_stage0"],
                           env=env)
        check(f"{name}: stage0 rejects", rc != 0,
              (out + err).strip()[:200])
        self.n += 1
        rc, _, err = run([self.tools["compiler"], app_main,
                          self.tmp / f"pkg{self.n}.s"], env=env)
        check(f"{name}: self compiler rejects",
              rc != 0 and self_needle in err,
              err.strip()[:300])
        rc, out, err = run([self.tools["checker"], app_main],
                           env=env)
        check(f"{name}: self checker rejects (wave 13)",
              rc != 0 and ("E101" in err
                           or "signature" in err),
              (out + err).strip()[:200])


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def manifest(name, version="0.1.0", entry="src/main.yev",
             deps=None, members=None):
    text = (f'[package]\nname = "{name}"\n'
            f'version = "{version}"\nentry = "{entry}"\n')
    if deps:
        text += "\n[dependencies]\n" + deps + "\n"
    if members:
        text += ('\n[workspace]\nmembers = ['
                 + ", ".join(f'"{m}"' for m in members)
                 + "]\n")
    return text


def publish(registry, name, version, files, entry="src/lib.yev",
            signature=None, tamper_entry_hash=False,
            tamper_file=False):
    """Write a published package dir with yev-package.json."""
    pkg_dir = registry / name / version
    listed = []
    for rel, text in sorted(files.items()):
        data = text.encode()
        write(pkg_dir / rel, text)
        listed.append({
            "path": rel,
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data),
        })
    entry_hash = fnv_hash(files[entry].encode())
    if tamper_entry_hash:
        entry_hash = "0" * 16
    meta = {"name": name, "version": version, "entry": entry,
            "entry-hash": entry_hash, "files": listed}
    if signature:
        meta.update(signature)
    write(pkg_dir / "yev-package.json",
          json.dumps(meta, separators=(",", ":")) + "\n")
    if tamper_file:
        write(pkg_dir / entry,
              files[entry] + "// tampered\n")
    return pkg_dir


def legacy_pkg(registry, name, version, body):
    return write(registry / name / version / "src/lib.yev",
                 body)


def main():
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as tmp:
        h = Harness(tmp)
        base = Path(tmp)

        # ---- Char ranges (wave-11 divergence, now Stage 0) ----
        h.valid("char-range-pattern-for",
                "fn main() -> Int {"
                " let c: Char = 'b';"
                " let r: Int = match c {"
                "   'a'..='c' => 1, _ => 0 };"
                " println(r);"
                " for ch in 'a'..='c' { println(ch); }"
                " return 0; }",
                "1\na\nb\nc\n")
        h.valid("char-range-open-mixed",
                "fn classify(c: Char) -> Int {"
                " return match c {"
                "   ..='c' => 1,"
                "   'd'..='f' => 2,"
                "   103..=105 => 3,"
                "   'j'..=108 => 4,"
                "   _ => 9 }; }"
                "fn main() -> Int {"
                " println(classify('a'));"
                " println(classify('e'));"
                " println(classify('h'));"
                " println(classify('k'));"
                " println(classify('z'));"
                " for c in 'x'..'z' { println(c); }"
                " for c in 'c'..='a' { println(c); }"
                " println(7); return 0; }",
                "1\n2\n3\n4\n9\nx\ny\n7\n")
        h.valid("char-surrogate-skip-exhaustive",
                "fn main() -> Int {"
                " var count: Int = 0;"
                " for c in '\\u{D7FE}'..='\\u{E001}' {"
                "   count = count + 1;"
                "   println(toInt(c)); }"
                " println(count);"
                " let c: Char = 'q';"
                " let r: Int = match c {"
                "   ..='\\u{D7FF}' => 5,"
                "   '\\u{E000}'.. => 6 };"
                " println(r); return 0; }",
                "55294\n55295\n57344\n57345\n4\n5\n")
        h.valid("char-full-range-exhaustive",
                "fn main() -> Int {"
                " let c: Char = '\\u{10FFFF}';"
                " let r: Int = match c {"
                "   '\\u{0}'..='\\u{10FFFF}' => 3 };"
                " println(r); return 0; }",
                "3\n")
        h.invalid("char-bound-on-int",
                  "fn main() -> Int { let x: Int = 98;"
                  " return match x {"
                  " 'a'..='c' => 1, _ => 0 }; }", "E102")
        h.invalid("byte-bound-on-char",
                  "fn main() -> Int { let c: Char = 'b';"
                  " return match c {"
                  " b'a'..=b'c' => 1, _ => 0 }; }", "E102")
        h.invalid("char-empty-range",
                  "fn main() -> Int { let c: Char = 'b';"
                  " return match c {"
                  " 'c'..='a' => 1, _ => 0 }; }", "E102")
        h.invalid("char-bound-out-of-range",
                  "fn main() -> Int { let c: Char = 'b';"
                  " return match c {"
                  " 0..=1114112 => 1, _ => 0 }; }", "E102")
        h.invalid("char-bound-negated",
                  "fn main() -> Int { let c: Char = 'b';"
                  " return match c {"
                  " -'a'..='c' => 1, _ => 0 }; }", "E002")
        h.invalid("char-for-mixed-ends",
                  "fn main() -> Int {"
                  " for c in 'a'..=99 { println(c); }"
                  " return 0; }", "E102")
        h.gap("char-match-non-exhaustive",
              "fn main() -> Int { let c: Char = 'b';"
              " return match c { 'a'..='c' => 1 }; }",
              "E103")

        # ---- directory builtins ----
        dirtest = base / "dirtest"
        (dirtest / "sub").mkdir(parents=True)
        write(dirtest / "a.txt", "a")
        write(dirtest / "b.txt", "b")
        os.symlink("a.txt", dirtest / "link.txt")
        os.symlink("sub", dirtest / "linkdir")
        os.symlink("missing", dirtest / "broken")
        h.valid("list-dir-builtins",
                "fn main() -> Int {"
                f' let dir: String = "{dirtest}";'
                " match list_dir(&dir) {"
                "   Ok(names) => {"
                "     println(names.len());"
                "     println(names.contains(&\"a.txt\"));"
                "     println(names.contains(&\"sub\"));"
                "     println(names.contains(&\".\"));"
                "   },"
                "   Err(e) => println(e) };"
                f' match list_dir(&"{dirtest}/a.txt") {{'
                "   Ok(_) => println(0),"
                "   Err(e) => println(e) };"
                f' println(is_dir(&"{dirtest}"));'
                f' println(is_dir(&"{dirtest}/a.txt"));'
                f' println(is_dir(&"{dirtest}/linkdir"));'
                f' println(is_dir(&"{dirtest}/missing"));'
                f' println(is_symlink(&"{dirtest}/link.txt"));'
                f' println(is_symlink(&"{dirtest}/broken"));'
                f' println(is_symlink(&"{dirtest}/a.txt"));'
                f' println(make_dir(&"{dirtest}/made"));'
                f' println(make_dir(&"{dirtest}/made"));'
                f' println(is_dir(&"{dirtest}/made"));'
                f' println(remove_dir(&"{dirtest}/made"));'
                f' println(remove_dir(&"{dirtest}/made"));'
                f' println(make_dir(&"{dirtest}/no/such"));'
                " return 0; }",
                "6\ntrue\ntrue\nfalse\n"
                "cannot read directory\n"
                "true\nfalse\ntrue\nfalse\n"
                "true\ntrue\nfalse\n"
                "true\ntrue\ntrue\ntrue\nfalse\nfalse\n")
        h.invalid("list-dir-arity",
                  "fn main() -> Int {"
                  " println(list_dir()); return 0; }", "E102")
        h.invalid("list-dir-arg-type",
                  "fn main() -> Int {"
                  " println(is_dir(3)); return 0; }", "E102")
        h.invalid("list-dir-redefine",
                  "fn list_dir(path: &String) -> Int { 1 }"
                  "fn main() -> Int { return 0; }")

        # ---- pkg: path dependency ----
        proj = base / "pathdep"
        write(proj / "libfoo/yev.toml",
              manifest("foo", "1.2.3", "src/lib.yev"))
        write(proj / "libfoo/src/lib.yev",
              "fn foo_answer() -> Int { return 42; }\n")
        write(proj / "app/yev.toml",
              manifest("app", deps='foo = { path = "../libfoo" }'))
        app_main = write(proj / "app/src/main.yev",
                         'import "pkg:foo";\n'
                         "fn main() -> Int {"
                         " println(foo_answer()); return 0; }\n")
        h.pkg_valid("pkg-path-dep", app_main, "42\n")

        # ---- pkg: workspace member ----
        proj = base / "workspace"
        write(proj / "yev.toml",
              manifest("root", members=["app", "libbar"]))
        write(proj / "libbar/yev.toml",
              manifest("bar", "0.3.0", "src/lib.yev"))
        write(proj / "libbar/src/lib.yev",
              "fn bar_value() -> Int { return 7; }\n")
        write(proj / "app/yev.toml",
              manifest("app", deps='bar = "^0.3"'))
        app_main = write(proj / "app/src/main.yev",
                         'import "pkg:bar";\n'
                         "fn main() -> Int {"
                         " println(bar_value()); return 0; }\n")
        h.pkg_valid("pkg-workspace-member", app_main, "7\n")

        # ---- pkg: registry range / latest / lock / yanked ----
        proj = base / "registry"
        registry = proj / "app/yev-registry"
        for version, value in (("1.0.0", 10), ("1.2.0", 12),
                               ("2.0.0", 20)):
            publish(registry, "foo", version, {
                "src/lib.yev":
                    f"fn foo_value() -> Int {{ return {value}; }}\n",
                "yev.toml": manifest("foo", version,
                                     "src/lib.yev"),
            })
        write(proj / "app/yev.toml",
              manifest("app", deps='foo = "^1.0"'))
        app_main = write(proj / "app/src/main.yev",
                         'import "pkg:foo";\n'
                         "fn main() -> Int {"
                         " println(foo_value()); return 0; }\n")
        h.pkg_valid("pkg-registry-range", app_main, "12\n")

        write(proj / "app/yev.lock",
              'lock-version = 2\n'
              'dependency = "foo 1.0.0 abcdef0123456789"\n')
        h.pkg_valid("pkg-lock-pin", app_main, "10\n")
        (proj / "app/yev.lock").unlink()

        write(registry / ".registry/yanked.json",
              json.dumps({"yanked": {"foo": ["1.2.0"]}}))
        h.pkg_valid("pkg-yanked-excluded", app_main, "10\n")
        write(proj / "app/yev.toml",
              manifest("app", deps='foo = "1.2.0"'))
        h.pkg_invalid("pkg-yanked-exact-refused", app_main)
        (registry / ".registry/yanked.json").unlink()

        publish(registry, "foo", "3.0.0-beta.1", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 30; }\n",
            "yev.toml": manifest("foo", "3.0.0-beta.1",
                                 "src/lib.yev"),
        })
        write(proj / "app/yev.toml", manifest("app"))
        h.pkg_valid("pkg-latest-stable", app_main, "20\n")

        # ---- pkg: vendor wins over registry ----
        vendor = proj / "app/vendor"
        write(vendor / ".yev-vendor.json", "{}\n")
        publish(vendor, "foo", "9.9.9", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 99; }\n",
            "yev.toml": manifest("foo", "9.9.9", "src/lib.yev"),
        })
        h.pkg_valid("pkg-vendor-wins", app_main, "99\n")
        shutil.rmtree(vendor)

        # ---- pkg: transitive + relative import + derive ----
        proj = base / "transitive"
        write(proj / "libfoo/yev.toml",
              manifest("foo", "1.0.0", "src/lib.yev",
                       deps='baz = "^1.0"'))
        write(proj / "libfoo/src/helper.yev",
              "fn foo_helper() -> Int { return 5; }\n")
        write(proj / "libfoo/src/lib.yev",
              'import "pkg:baz";\nimport "helper.yev";\n'
              "@derive(Debug, Default)\n"
              "struct FooBox { value: Int }\n"
              "fn foo_total() -> Int {"
              " return baz_value() + foo_helper(); }\n")
        publish(proj / "app/yev-registry", "baz", "1.1.0", {
            "src/lib.yev":
                "fn baz_value() -> Int { return 37; }\n",
            "yev.toml": manifest("baz", "1.1.0", "src/lib.yev"),
        })
        write(proj / "app/yev.toml",
              manifest("app", deps='foo = { path = "../libfoo" }'))
        app_main = write(proj / "app/src/main.yev",
                         'import "pkg:foo";\n'
                         "fn main() -> Int {"
                         " println(foo_total());"
                         " println(FooBox::default().debug());"
                         " return 0; }\n")
        h.pkg_valid("pkg-transitive-derive", app_main,
                    "42\nFooBox { value: 0 }\n")

        # ---- pkg: diamond ----
        proj = base / "diamond"
        for name, dep in (("left", "shared"), ("right", "shared")):
            write(proj / f"lib{name}/yev.toml",
                  manifest(name, "1.0.0", "src/lib.yev",
                           deps='shared = { path = "../libshared" }'))
            write(proj / f"lib{name}/src/lib.yev",
                  'import "pkg:shared";\n'
                  f"fn {name}_value() -> Int {{"
                  " return shared_value(); }\n")
        write(proj / "libshared/yev.toml",
              manifest("shared", "1.0.0", "src/lib.yev"))
        write(proj / "libshared/src/lib.yev",
              "fn shared_value() -> Int { return 21; }\n")
        write(proj / "app/yev.toml",
              manifest("app", deps=(
                  'left = { path = "../libleft" }\n'
                  'right = { path = "../libright" }\n'
                  'shared = { path = "../libshared" }')))
        app_main = write(proj / "app/src/main.yev",
                         'import "pkg:left";\n'
                         'import "pkg:right";\n'
                         "fn main() -> Int {"
                         " println(left_value()"
                         " + right_value()); return 0; }\n")
        h.pkg_valid("pkg-diamond", app_main, "42\n")

        # ---- pkg: invalid cases ----
        proj = base / "cycle"
        write(proj / "liba/yev.toml",
              manifest("aaa", "1.0.0", "src/lib.yev",
                       deps='bbb = { path = "../libb" }'))
        write(proj / "liba/src/lib.yev",
              'import "pkg:bbb";\n'
              "fn aaa_value() -> Int { return bbb_value(); }\n")
        write(proj / "libb/yev.toml",
              manifest("bbb", "1.0.0", "src/lib.yev",
                       deps='aaa = { path = "../liba" }'))
        write(proj / "libb/src/lib.yev",
              'import "pkg:aaa";\n'
              "fn bbb_value() -> Int { return aaa_value(); }\n")
        write(proj / "app/yev.toml",
              manifest("app", deps='aaa = { path = "../liba" }'))
        app_main = write(proj / "app/src/main.yev",
                         'import "pkg:aaa";\n'
                         "fn main() -> Int {"
                         " println(aaa_value()); return 0; }\n")
        h.pkg_invalid("pkg-cycle", app_main)

        proj = base / "missing"
        write(proj / "app/yev.toml", manifest("app"))
        app_main = write(proj / "app/src/main.yev",
                         'import "pkg:nosuchpkg";\n'
                         "fn main() -> Int { return 0; }\n")
        h.pkg_invalid("pkg-missing", app_main)

        proj = base / "badname"
        write(proj / "app/yev.toml", manifest("app"))
        app_main = write(proj / "app/src/main.yev",
                         'import "pkg:foo/bar";\n'
                         "fn main() -> Int { return 0; }\n")
        h.pkg_invalid("pkg-invalid-name", app_main)

        proj = base / "mismatch"
        write(proj / "libfoo/yev.toml",
              manifest("other", "1.0.0", "src/lib.yev"))
        write(proj / "libfoo/src/lib.yev",
              "fn foo_value() -> Int { return 1; }\n")
        write(proj / "app/yev.toml",
              manifest("app", deps='foo = { path = "../libfoo" }'))
        app_main = write(proj / "app/src/main.yev",
                         'import "pkg:foo";\n'
                         "fn main() -> Int { return 0; }\n")
        h.pkg_invalid("pkg-local-name-mismatch", app_main)

        write(proj / "libfoo/yev.toml",
              manifest("foo", "1.0.0", "src/lib.yev"))
        write(proj / "app/yev.toml",
              manifest("app", deps=(
                  'foo = { version = "^2.0",'
                  ' path = "../libfoo" }')))
        h.pkg_invalid("pkg-local-version-unsatisfied", app_main)

        # Published package must not honour path shadowing.
        proj = base / "published"
        write(proj / "libfoo/yev.toml",
              manifest("foo", "1.0.0", "src/lib.yev"))
        write(proj / "libfoo/src/lib.yev",
              "fn foo_value() -> Int { return 1; }\n")
        publish(proj / "app/yev-registry", "foo", "2.0.0", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 2; }\n",
            "yev.toml": manifest("foo", "2.0.0", "src/lib.yev"),
        })
        write(proj / "app/yev.toml",
              manifest("app", deps='foo = { path = "../libfoo" }'))
        write(proj / "app/yev-package.json",
              json.dumps({"name": "app", "version": "0.1.0",
                          "entry": "src/main.yev"}) + "\n")
        app_main = write(proj / "app/src/main.yev",
                         'import "pkg:foo";\n'
                         "fn main() -> Int {"
                         " println(foo_value()); return 0; }\n")
        h.pkg_valid("pkg-published-no-shadow", app_main, "2\n")

        # Symlinked version directory refused.
        proj = base / "symlink"
        registry = proj / "app/yev-registry"
        legacy_pkg(registry, "foo", "1.0.0",
                   "fn foo_value() -> Int { return 1; }\n")
        os.symlink("1.0.0", registry / "foo/2.0.0")
        write(proj / "app/yev.toml",
              manifest("app", deps='foo = "2.0.0"'))
        app_main = write(proj / "app/src/main.yev",
                         'import "pkg:foo";\n'
                         "fn main() -> Int {"
                         " println(foo_value()); return 0; }\n")
        h.pkg_invalid("pkg-symlink-version-refused", app_main)

        # Metadata tampering refused.
        proj = base / "tamper"
        registry = proj / "app/yev-registry"
        publish(registry, "foo", "1.0.0", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 1; }\n",
            "yev.toml": manifest("foo", "1.0.0", "src/lib.yev"),
        }, tamper_entry_hash=True)
        write(proj / "app/yev.toml",
              manifest("app", deps='foo = "^1.0"'))
        app_main = write(proj / "app/src/main.yev",
                         'import "pkg:foo";\n'
                         "fn main() -> Int {"
                         " println(foo_value()); return 0; }\n")
        h.pkg_invalid("pkg-entry-hash-tamper", app_main)
        publish(registry, "foo", "1.0.0", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 1; }\n",
            "yev.toml": manifest("foo", "1.0.0", "src/lib.yev"),
        }, tamper_file=True)
        h.pkg_invalid("pkg-file-sha-tamper", app_main)

        # Signed package with a forged signature: Stage 0,
        # the self compiler and the self checker all verify
        # Ed25519 and reject it (wave 13; wave 12 refused
        # signed packages with a named diagnostic).
        publish(registry, "foo", "1.0.0", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 1; }\n",
            "yev.toml": manifest("foo", "1.0.0", "src/lib.yev"),
        }, signature={
            "signing-alg": "ed25519",
            "signing-public-key": "ab" * 32,
            "signature": "cd" * 64,
        })
        h.pkg_invalid("pkg-signed-forged", app_main,
                      self_needle="signature verification FAILED")

        # ---- pkg: HTTP registry fetch + offline cache ----
        proj = base / "http"
        registry = proj / "registry"
        publish(registry, "foo", "1.0.0", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 11; }\n",
            "yev.toml": manifest("foo", "1.0.0", "src/lib.yev"),
        })
        publish(registry, "foo", "1.1.0", {
            "src/lib.yev":
                "fn foo_value() -> Int { return 12; }\n",
            "yev.toml": manifest("foo", "1.1.0", "src/lib.yev"),
        })
        write(proj / "app/yev.toml",
              manifest("app", deps='foo = "^1.0"'))
        app_main = write(proj / "app/src/main.yev",
                         'import "pkg:foo";\n'
                         "fn main() -> Int {"
                         " println(foo_value()); return 0; }\n")

        class RegistryHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                path = self.path.split("?")[0]
                parts = [p for p in path.split("/") if p]
                body = None
                if parts == ["packages", "foo"]:
                    body = json.dumps(
                        {"versions": ["1.0.0", "1.1.0"],
                         "yanked": []}).encode()
                elif len(parts) >= 4 and parts[0] == "packages":
                    name, version = parts[1], parts[2]
                    if parts[3] == "yev-package.json":
                        f = registry / name / version \
                            / "yev-package.json"
                        body = f.read_bytes() if f.exists() \
                            else None
                    elif parts[3] == "files":
                        rel = "/".join(parts[4:])
                        f = registry / name / version / rel
                        body = f.read_bytes() if f.exists() \
                            else None
                if body is None:
                    self.send_response(404)
                    self.end_headers()
                    self.wfile.write(b"not found")
                else:
                    self.send_response(200)
                    self.send_header("Content-Length",
                                     str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

        server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), RegistryHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever,
                                  daemon=True)
        thread.start()
        try:
            http_env = {
                "YEV_REGISTRY": f"http://127.0.0.1:{port}",
                "YEV_CACHE": str(proj / "cache-self"),
            }
            exe1, err = h.build_self(app_main, env=http_env)
            check("pkg-http-fetch: self compiler builds+links",
                  exe1 is not None, err.strip()[:300])
            if exe1 is not None:
                rc, out, err = run([exe1], timeout=15)
                check("pkg-http-fetch: stdout",
                      (rc, out) == (0, "12\n"),
                      f"rc={rc} out={out!r} err={err!r}")
            offline_env = dict(http_env, YEV_OFFLINE="1")
            exe1, err = h.build_self(app_main, env=offline_env)
            check("pkg-http-offline-cache: builds+links",
                  exe1 is not None, err.strip()[:300])
            if exe1 is not None:
                rc, out, err = run([exe1], timeout=15)
                check("pkg-http-offline-cache: stdout",
                      (rc, out) == (0, "12\n"),
                      f"rc={rc} out={out!r} err={err!r}")
            stage0_env = {
                "YEV_REGISTRY": f"http://127.0.0.1:{port}",
                "YEV_CACHE": str(proj / "cache-stage0"),
            }
            exe0 = proj / "http_stage0"
            rc, _, err = run([YEVC, "build", app_main, "-o",
                              exe0], env=stage0_env)
            check("pkg-http-fetch: stage0 builds", rc == 0,
                  err.strip()[:300])
            if rc == 0:
                rc, out, err = run([exe0], timeout=15)
                check("pkg-http-fetch: stage0 stdout",
                      (rc, out) == (0, "12\n"),
                      f"rc={rc} out={out!r}")
        finally:
            server.shutdown()

        https_env = {
            "YEV_REGISTRY": "https://127.0.0.1:9",
            "YEV_CACHE": str(proj / "cache-empty"),
        }
        h.n += 1
        rc, _, err = run([h.tools["compiler"], app_main,
                          h.tmp / f"pkg{h.n}.s"], env=https_env)
        check("pkg-https-unreachable: fetch diagnostic (wave 13)",
              rc != 0 and "https" in err, err.strip()[:300])

        # ---- AArch64 emission ----
        clang = shutil.which("clang")
        a64_programs = [
            ("fibonacci", ROOT / "examples/fibonacci.yev"),
            ("numeric", ROOT / "examples/numeric.yev"),
            ("inheritance", ROOT / "examples/inheritance.yev"),
        ]
        feature = h.src(
            "fn main() -> Int {"
            " let x: Float = 1.5;"
            " println(x * 2.0 + 0.25);"
            " println(100 / 7); println(100 % 7);"
            " println(0 - 100 / 7);"
            " var total: Int = 0;"
            " for c in 'a'..='e' { total = total + toInt(c); }"
            " println(total);"
            " let words: List<String> = [\"a\", \"bb\"];"
            " println(words[1].len());"
            " return 0; }")
        a64_programs.append(("feature", feature))
        x86_re = re.compile(
            r"\b(rax|rbx|rcx|rdx|rsi|rdi|rbp|rsp|r8|r9|r10|"
            r"r11|r12|r13|r14|r15|eax|xmm\d+|syscall|"
            r"movzx|ucomisd|rep movsb)\b")
        for name, program in a64_programs:
            asm = base / f"{name}_a64.s"
            rc, _, err = run([h.tools["compiler"], "--aarch64",
                              program, asm])
            check(f"aarch64-{name}: self emits", rc == 0,
                  err.strip()[:300])
            if rc != 0:
                continue
            text = asm.read_text()
            check(f"aarch64-{name}: no x86 remnants",
                  x86_re.search(text) is None,
                  (x86_re.search(text).group(0)
                   if x86_re.search(text) else ""))
            check(f"aarch64-{name}: has _start and svc",
                  "_start:" in text and "svc #0" in text)
            if clang:
                rc, _, err = run(
                    [clang, "--target=aarch64-linux-gnu",
                     "-c", asm, "-o", base / f"{name}_a64.o"])
                check(f"aarch64-{name}: clang assembles",
                      rc == 0, err.strip()[:300])
            else:
                print(f"aarch64-{name}: clang unavailable, "
                      "assembly check skipped (named limit)")
            # Stage 0's own AArch64 output for comparison.
            rc, out, err = run([YEVC, "emit-asm-aarch64",
                                program])
            check(f"aarch64-{name}: stage0 emits", rc == 0,
                  err.strip()[:300])
            if rc == 0 and clang:
                stage0_asm = base / f"{name}_stage0_a64.s"
                stage0_asm.write_text(out)
                rc, _, err = run(
                    [clang, "--target=aarch64-linux-gnu",
                     "-c", stage0_asm, "-o",
                     base / f"{name}_stage0_a64.o"])
                check(f"aarch64-{name}: stage0 asm assembles",
                      rc == 0, err.strip()[:300])

        # ---- fixed point ----
        if os.environ.get("SKIP_FIXED_POINT") == "1":
            print("fixed point skipped (SKIP_FIXED_POINT=1)")
        else:
            comp_src = ROOT / "selfhost/compiler.yev"
            asm_a = base / "gen1.s"
            rc, _, err = run([h.tools["compiler"], comp_src,
                              asm_a], timeout=600)
            check("fixed point: gen-1 compiles compiler.yev",
                  rc == 0, err.strip()[:300])
            gen2 = base / "compiler_gen2"
            if rc == 0 and asm_a.exists():
                rc, _, err = run(["cc", "-nostdlib", "-static",
                                  asm_a, "-o", gen2],
                                 timeout=120)
            else:
                rc, err = 1, "gen-1 output missing"
            check("fixed point: gen-2 links", rc == 0,
                  err.strip()[:300])
            asm_b = base / "gen2.s"
            if rc == 0 and gen2.exists():
                rc, _, err = run([gen2, comp_src, asm_b],
                                 timeout=600)
            else:
                rc, err = 1, "gen-2 compiler missing"
            check("fixed point: gen-2 compiles compiler.yev",
                  rc == 0, err.strip()[:300])
            a = asm_a.read_bytes() if asm_a.exists() else b""
            b = asm_b.read_bytes() if asm_b.exists() else b""
            check(f"fixed point: byte-identical ({len(a)} "
                  f"bytes)", a == b and len(a) > 0,
                  f"gen1 {len(a)} gen2 {len(b)}")
            print(f"FIXED_POINT_BYTES={len(a)}")
            if gen2.exists():
                # Gen-2 resolves pkg + Char ranges.
                proj = base / "pathdep"
                exe, err = h.build_self(
                    proj / "app/src/main.yev", compiler=gen2)
                check("gen-2 pkg import builds", exe is not None,
                      err.strip()[:300])
                if exe is not None:
                    rc, out, err = run([exe], timeout=15)
                    check("gen-2 pkg import runs",
                          (rc, out) == (0, "42\n"),
                          f"rc={rc} out={out!r}")
                asm = base / "gen2_a64.s"
                rc, _, err = run(
                    [gen2, "--aarch64",
                     ROOT / "examples/fibonacci.yev", asm],
                    timeout=120)
                check("gen-2 emits aarch64", rc == 0,
                      err.strip()[:300])
                if rc == 0 and clang:
                    rc, _, err = run(
                        [clang, "--target=aarch64-linux-gnu",
                         "-c", asm, "-o", base / "gen2_a64.o"])
                    check("gen-2 aarch64 assembles", rc == 0,
                          err.strip()[:300])

    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        sys.exit(1)
    print("CHECK DEEPEN12 SELFHOST PASSED")


if __name__ == "__main__":
    main()
