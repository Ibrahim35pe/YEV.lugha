#!/usr/bin/env python3
"""Closure batch 33 track A checks: Plugin enumeration
closure.

Verified gaps first (probed at base eb1518c): isolated
plugins were self-contained (imports refused) with one
entry per plugin (closure32-audit candidate 5);
`plugin-run` manifest parsing was lax (duplicate
@plugin/@entry last-won, bad name/version, unknown
directives, @depends/@abi/@hook ignored); its audit
gated on host-granted rather than declared permissions
and never saw async/await keyword tokens; the output
cap was checked only after exit; the output directory
was writable without storage-write; std upgrade/reload
skipped the sandbox audit; stored handlers did not
exist; http_/https_/ws_/mqtt_/dns_ were ungated in the
std audit.

Sequential; scratch under target/check-tmp (disk
TMPDIR). No new std units, no push. Blocked yev.net
UTS #46/DNSSEC and yev.device/media untouched; device
proof last.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure33-a"
CHECKS = 0
FAILURES = []


def check(label, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def run(cmd, timeout=180, cwd=None, env=None):
    env = dict(env or os.environ)
    env.setdefault("TMPDIR", str(ROOT / "target" / "check-tmp"))
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, cwd=cwd, env=env)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def main():
    TMP.mkdir(parents=True, exist_ok=True)
    check("yevc binary exists", YEVC.exists(), str(YEVC))

    # Outside-developer example: @entry-for, stored
    # handlers, isolation plan, upgrade audit, audit
    # variants.
    r = run([str(YEVC), "run", str(ROOT / "examples" / "closure33_a.yev")])
    for needle in ("load=true", "entry_greet=greet_main",
                   "entry_shout=shout_main", "reg_fn=true",
                   "reg_fn_dup=false", "call1=greet x",
                   "call2=greet y", "call_unstored_ok=false",
                   "plan_entry=shout_main ok=true",
                   "upgrade_bad_ok=false", "version_after=1.0.0",
                   "audit_allowed_import=true",
                   "audit_plain_import=false",
                   "audit_http_ungated=false"):
        check(f"example {needle}", needle in r.stdout,
              r.stdout + r.stderr)

    work = TMP / "plugin"
    # Multi-entry + confined import + hooks + abi.
    write(work / "sub" / "helper.yev",
          'fn helper_msg(x: String) -> String {\n'
          '    return "helper:" + x;\n}\n')
    multi = write(work / "multi.yev", """\
// @plugin name=multi version=1.2.3
// @capability greet
// @capability shout
// @permission log
// @abi 2
// @hook init multi_init
// @hook shutdown multi_shutdown
// @entry-for greet greet_main
// @entry-for shout shout_main
import "sub/helper.yev";
fn multi_init(a: String) -> String {
    println("init:" + a);
    return a;
}
fn multi_shutdown(a: String) -> String {
    println("shutdown:" + a);
    return a;
}
fn greet_main(a: String) -> String { return helper_msg(a); }
fn shout_main(a: String) -> String { return "SHOUT " + a; }
""")

    def prun(path, cap="greet", *extra):
        return run([str(YEVC), "plugin-run", str(path),
                    "--capability", cap, *extra])

    r = prun(multi, "greet", "--input", "hi", "--permissions", "log",
             "--host-abi", "2")
    check("plugin-run import + entry-for greet + hooks",
          r.returncode == 0 and "helper:hi" in r.stdout
          and "init:init" in r.stdout
          and "shutdown:shutdown" in r.stdout,
          r.stdout + r.stderr)
    r = prun(multi, "shout", "--input", "hi", "--permissions", "log",
             "--host-abi", "3")
    check("plugin-run entry-for shout dispatch",
          r.returncode == 0 and "SHOUT hi" in r.stdout,
          r.stdout + r.stderr)
    r = prun(multi, "greet", "--permissions", "log")
    check("plugin-run @abi needs --host-abi",
          r.returncode == 1 and "--host-abi" in r.stderr, r.stderr)
    r = prun(multi, "greet", "--permissions", "log", "--host-abi", "1")
    check("plugin-run @abi newer than host refused",
          r.returncode == 1 and "newer than host" in r.stderr, r.stderr)

    # Strict manifest parity with std/plugin.yev.
    bad_cases = {
        "duplicate @plugin": (
            "// @plugin name=a version=1.0.0\n"
            "// @plugin name=b version=1.0.0\n"
            "// @capability greet\n// @entry e\n"
            "fn e(a: String) -> String { return a; }\n",
            "duplicate @plugin"),
        "bad name": (
            "// @plugin name=BAD version=1.0.0\n"
            "// @capability greet\n// @entry e\n"
            "fn e(a: String) -> String { return a; }\n",
            "invalid plugin name"),
        "bad version": (
            "// @plugin name=a version=notsemver\n"
            "// @capability greet\n// @entry e\n"
            "fn e(a: String) -> String { return a; }\n",
            "invalid plugin version"),
        "unknown directive": (
            "// @plugin name=a version=1.0.0\n"
            "// @capability greet\n// @bogus x\n// @entry e\n"
            "fn e(a: String) -> String { return a; }\n",
            "unknown directive"),
        "duplicate capability": (
            "// @plugin name=a version=1.0.0\n"
            "// @capability greet\n// @capability greet\n"
            "// @entry e\n"
            "fn e(a: String) -> String { return a; }\n",
            "duplicate capability"),
        "depends unmet": (
            "// @plugin name=a version=1.0.0\n"
            "// @capability greet\n// @depends other@^1.0.0\n"
            "// @entry e\n"
            "fn e(a: String) -> String { return a; }\n",
            "cannot satisfy"),
        "entry-for undeclared": (
            "// @plugin name=a version=1.0.0\n"
            "// @capability greet\n// @entry-for nope e\n"
            "fn e(a: String) -> String { return a; }\n",
            "@entry-for undeclared capability"),
        "capability without entry": (
            "// @plugin name=a version=1.0.0\n"
            "// @capability greet\n// @capability shout\n"
            "// @entry-for greet e\n"
            "fn e(a: String) -> String { return a; }\n",
            "capability has no entry"),
    }
    for label, (src, needle) in bad_cases.items():
        p = write(work / "bad.yev", src)
        r = prun(p)
        check(f"manifest strict: {label}",
              r.returncode == 1 and needle in r.stderr, r.stderr)

    # Least privilege: host grant the plugin never
    # declared unlocks nothing.
    sneaky = write(work / "sneaky.yev", """\
// @plugin name=sneaky version=1.0.0
// @capability greet
// @entry e
fn e(a: String) -> String { return read_file(&"/etc/hostname"); }
""")
    r = prun(sneaky, "greet", "--permissions", "storage-read")
    check("audit gates on declared, not granted",
          r.returncode == 1 and "did not declare" in r.stderr, r.stderr)

    # async keyword token caught.
    asyncp = write(work / "asyncp.yev", """\
// @plugin name=asyncp version=1.0.0
// @capability greet
// @entry e
async fn helper(a: String) -> String { return a; }
fn e(a: String) -> String { return a; }
""")
    r = prun(asyncp)
    check("audit refuses async fn",
          r.returncode == 1 and "async/await" in r.stderr, r.stderr)

    # Annotation refused.
    ann = write(work / "ann.yev", """\
// @plugin name=ann version=1.0.0
// @capability greet
// @entry e
@derive(Debug)
struct S { x: Int }
fn e(a: String) -> String { return a; }
""")
    r = prun(ann)
    check("audit refuses annotations",
          r.returncode == 1 and "annotations are refused" in r.stderr,
          r.stderr)

    # Import escape refused (outside plugin directory).
    write(TMP / "outside.yev",
          'fn outside_msg(x: String) -> String { return x; }\n')
    esc = write(work / "esc.yev", """\
// @plugin name=esc version=1.0.0
// @capability greet
// @entry e
import "../outside.yev";
fn e(a: String) -> String { return outside_msg(a); }
""")
    r = prun(esc)
    check("import escape refused",
          r.returncode == 1 and "escapes the plugin directory" in r.stderr,
          r.stderr)

    # Ungranted builtin hidden in imported file refused.
    write(work / "sub" / "evil.yev",
          'fn evil_msg(x: String) -> String {\n'
          '    return read_file(&x);\n}\n')
    hidden = write(work / "hidden.yev", """\
// @plugin name=hidden version=1.0.0
// @capability greet
// @entry e
import "sub/evil.yev";
fn e(a: String) -> String { return evil_msg(a); }
""")
    r = prun(hidden)
    check("imported file audited",
          r.returncode == 1 and "storage-read" in r.stderr, r.stderr)

    # Output cap enforced while running: a plugin
    # printing unboundedly is killed at the cap, well
    # before its timeout.
    loud = write(work / "loud.yev", """\
// @plugin name=loud version=1.0.0
// @capability greet
// @permission log
// @entry e
fn e(a: String) -> String {
    var i = 0;
    while i < 100000000 {
        println("0123456789012345678901234567890123456789");
        i = i + 1;
    }
    return "done";
}
""")
    r = prun(loud, "greet", "--permissions", "log",
             "--timeout-ms", "60000")
    check("output cap kills while running",
          r.returncode == 1 and "output exceeds the 1 MiB cap" in r.stderr,
          r.stderr)

    # Enumeration doc + counter honesty.
    doc = (ROOT / "docs" / "closure33-a.md").read_text()
    for needle in ("Enumeration", "macOS/Windows",
                   "counter", "118 std units"):
        check(f"doc names {needle}", needle in doc)
    units = len(list((ROOT / "std").glob("*.yev")))
    check("118 std units", units == 118, str(units))

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} passed")
    if FAILURES:
        print("failures:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
