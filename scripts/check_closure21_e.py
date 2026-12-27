#!/usr/bin/env python3
"""Closure batch 21 track E checks (stage 9 audit +
test-tooling tails, stages 9/11 scope).

- JUnit: build/timeout cases are <error>, assertion
  cases <failure>, counts split accordingly.
- --exact filter, --timeout-ms validation/precedence.
- --coverage-lcov tracefile (SF/DA/LF/LH), refusals.
- --list near-miss + .expected-shadowed unit tests,
  visible and not counted.
- Audit doc present with the before-batch21 count;
  example runs.

Blocked tracks untouched; no new std units. Scratch
under target/check-tmp.
"""
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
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


def run(args, env=None):
    e = dict(os.environ)
    if env:
        e.update(env)
    return subprocess.run(args, capture_output=True, text=True,
                          timeout=300, env=e)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def main():
    scratch = ROOT / "target" / "check-tmp"
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch) as td:
        proj = Path(td) / "proj"
        write(proj / "src/main.yev",
              "fn helper(x: Int) -> Int {\n"
              "    if x > 0 { return 1; } else { return 2; }\n"
              "}\n"
              "fn main() -> Int { println(helper(1)); return 0; }\n"
              "fn test_ok() -> Bool { return helper(1) == 1; }\n"
              "fn test_ok_extra() -> Bool { return true; }\n"
              "fn test_bad() -> Bool { return false; }\n"
              "async fn test_async() -> Bool { return true; }\n"
              "fn test_with_param(x: Int) -> Bool { return x > 0; }\n"
              "fn test_wrong_ret() -> Int { return 1; }\n")
        write(proj / "tests/prog.yev",
              "fn main() -> Int { println(\"hi\"); return 0; }\n"
              "fn test_shadowed() -> Bool { return true; }\n")
        write(proj / "tests/prog.expected", "hi\n")
        write(proj / "tests/broken.yev",
              "fn main() -> Int { return nope_undefined; }\n")
        write(proj / "tests/broken.expected", "\n")

        # --list: near-miss + shadowed visible, not counted
        r = run([str(YEVC), "test", str(proj), "--list"])
        check("list counts only runnable tests",
              "5 tests discovered" in r.stdout, r.stdout)
        check("list shows async near-miss",
              "test_async (not discovered: async" in r.stdout, r.stdout)
        check("list shows param near-miss",
              "test_with_param (not discovered: tests must take no parameters"
              in r.stdout, r.stdout)
        check("list shows wrong-return near-miss",
              "test_wrong_ret (not discovered: tests must return Bool"
              in r.stdout, r.stdout)
        check("list shows .expected-shadowed unit test",
              "test_shadowed (not run: file is a program test" in r.stdout,
              r.stdout)

        # --exact vs substring filter
        r = run([str(YEVC), "test", str(proj),
                 "--filter", "test_ok", "--exact"])
        check("exact filter runs one test",
              "1/1 tests passed" in r.stdout, r.stdout + r.stderr)
        r = run([str(YEVC), "test", str(proj), "--filter", "test_ok"])
        check("substring filter still runs both",
              "2/2 tests passed" in r.stdout, r.stdout + r.stderr)
        r = run([str(YEVC), "test", str(proj), "--exact"])
        check("exact without filter refused", r.returncode != 0,
              r.stdout + r.stderr)

        # JUnit error vs failure split (broken = build error)
        report = Path(td) / "report.xml"
        r = run([str(YEVC), "test", str(proj),
                 "--junit", str(report)])
        root = ET.parse(report).getroot()
        suite = root.find("testsuite")
        cases = {c.get("name"): c for c in suite.findall("testcase")}
        check("junit counts split failure/error",
              root.get("tests") == "5" and root.get("failures") == "1"
              and root.get("errors") == "1"
              and suite.get("errors") == "1",
              ET.tostring(root).decode()[:500])
        check("junit build case is <error>",
              cases["broken.yev"].find("error") is not None
              and cases["broken.yev"].find("failure") is None,
              ET.tostring(root).decode()[:500])
        check("junit assertion case is <failure>",
              cases["test_bad"].find("failure") is not None
              and cases["test_bad"].find("error") is None,
              ET.tostring(root).decode()[:500])

        # timeout: flag beats env; invalid refused
        slow = Path(td) / "slow"
        write(slow / "tests/slow.yev",
              "fn main() -> Int {\n"
              "    var i: Int = 0;\n"
              "    while i < 2000000000 { i = i + 1; }\n"
              "    println(i);\n"
              "    return 0;\n"
              "}\n")
        write(slow / "tests/slow.expected", "2000000000\n")
        r = run([str(YEVC), "test", str(slow), "--timeout-ms", "50"],
                env={"YEV_TEST_TIMEOUT_MS": "60000"})
        check("timeout-ms flag overrides env",
              r.returncode == 1 and "timeout after 50 ms" in r.stdout,
              r.stdout + r.stderr)
        r = run([str(YEVC), "test", str(slow), "--timeout-ms", "0"])
        check("timeout-ms zero refused", r.returncode != 0,
              r.stdout + r.stderr)
        r = run([str(YEVC), "test", str(slow), "--timeout-ms", "abc"])
        check("timeout-ms non-integer refused", r.returncode != 0,
              r.stdout + r.stderr)
        # timeout case is a JUnit error too
        treport = Path(td) / "timeout.xml"
        run([str(YEVC), "test", str(slow), "--timeout-ms", "50",
             "--junit", str(treport)])
        troot = ET.parse(treport).getroot()
        tcase = troot.find("testsuite").find("testcase")
        check("junit timeout case is <error>",
              troot.get("errors") == "1" and troot.get("failures") == "0"
              and tcase.find("error") is not None,
              ET.tostring(troot).decode()[:400])

        # coverage LCOV
        lcov = Path(td) / "cov.info"
        r = run([str(YEVC), "test", str(proj),
                 "--filter", "test_ok", "--exact",
                 "--coverage-lcov", str(lcov)])
        text = lcov.read_text() if lcov.exists() else ""
        check("lcov written with SF/DA/LF/LH records",
              r.returncode == 0 and "SF:" in text and "DA:" in text
              and "\nLF:" in text and "\nLH:" in text
              and "end_of_record" in text, text[:400])
        da = [ln for ln in text.splitlines() if ln.startswith("DA:")]
        lf = [ln for ln in text.splitlines() if ln.startswith("LF:")]
        lh = [ln for ln in text.splitlines() if ln.startswith("LH:")]
        check("lcov LF/LH agree with DA records",
              lf and int(lf[0][3:]) == len(da)
              and lh and int(lh[0][3:]) ==
              sum(1 for d in da if d.endswith(",1"))
              and 0 < int(lh[0][3:]) < len(da), text[:400])
        r = run([str(YEVC), "test", str(proj), "--list",
                 "--coverage-lcov", str(lcov)])
        check("lcov with --list refused", r.returncode != 0,
              r.stdout + r.stderr)
        r = run([str(YEVC), "test", str(proj), "--list", "--coverage"])
        check("coverage with --list refused", r.returncode != 0,
              r.stdout + r.stderr)
        r = run([str(YEVC), "test", str(proj),
                 "--filter", "test_ok", "--exact",
                 "--coverage-lcov", str(Path(td) / "nope" / "cov.info")])
        check("lcov unwritable is exit 2",
              r.returncode == 2 and "LCOV" in r.stderr,
              f"rc={r.returncode} {r.stdout} {r.stderr}")

        # audit doc + example
        audit = (ROOT / "docs" / "closure21-stage9-audit.md").read_text()
        check("audit doc states before-batch21 count",
              "21 remaining items" in audit
              and "16 closable here" in audit
              and "5 device/external/hosted" in audit, audit[:300])
        out = Path(td) / "example-bin"
        r = run([str(YEVC), "build",
                 str(ROOT / "examples" / "closure21_e.yev"),
                 "-o", str(out)])
        check("example builds", r.returncode == 0, r.stdout + r.stderr)
        if r.returncode == 0:
            r = run([str(out)])
            check("example runs with both unit tests true",
                  r.stdout.strip().endswith("true\ntrue"),
                  r.stdout + r.stderr)
        check("std unit count still 118",
              len(list((ROOT / "std").glob("*.yev"))) == 118)

    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
