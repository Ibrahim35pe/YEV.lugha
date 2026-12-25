#!/usr/bin/env python3
"""M0 specification consistency check for YEV.

Verifies the frozen M0 deliverables exist and agree with each other:
documents, grammar, examples, and acceptance tests with .expected files.
This is a spec check, not a compiler.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
failures = []


def check(cond, message):
    print(("PASS " if cond else "FAIL ") + message)
    if not cond:
        failures.append(message)


docs = ["README.md", "docs/M0_SPEC.md", "docs/GRAMMAR.ebnf", "docs/YIR.md",
        "docs/ABI.md", "docs/DECISIONS.md", "docs/ROADMAP.md",
        "docs/YEV_Specification_Draft_0_2_AR.pdf"]
for rel in docs:
    check((ROOT / rel).is_file(), f"exists {rel}")

spec = (ROOT / "docs/M0_SPEC.md").read_text(encoding="utf-8")
for needle in ["Rust", "x86_64-unknown-linux-gnu", "E201", "E301", "لا `null`"]:
    check(needle in spec, f"M0_SPEC mentions {needle!r}")

grammar = (ROOT / "docs/GRAMMAR.ebnf").read_text(encoding="utf-8")
for kw in ["fn", "struct", "enum", "match", "while", "for"]:
    check(f'"{kw}"' in grammar, f"grammar defines {kw}")

reserved_later = ["class", "interface", "trait", "async", "await", "actor",
                  "import", "module", "pub", "unsafe", "throws", "try"]

# Only the original M0 examples are held to the M0 MVP subset; later
# examples (mobile_reference, tls_echo, jpeg_decode, vision_audio_ml,
# numeric, contracts_generators) legitimately use post-M0 features such
# as `import`/`class`, deferred only for the M0 subset.
m0_examples = {"hello.yev", "fibonacci.yev", "ownership.yev"}
yev_files = sorted(p for p in ROOT.glob("examples/*.yev")
                   if p.name in m0_examples) + \
    sorted(ROOT.glob("tests/acceptance/**/*.yev"))
check(len(yev_files) >= 12, f"at least 12 .yev files (found {len(yev_files)})")

for path in yev_files:
    text = path.read_text(encoding="utf-8")
    rel = path.relative_to(ROOT)
    bad = [kw for kw in reserved_later
           if re.search(rf"(?<![A-Za-z0-9_]){kw}(?![A-Za-z0-9_])", text)]
    check(not bad, f"{rel} uses no deferred keywords {bad or ''}")
    check(text.count("{") == text.count("}"), f"{rel} balanced braces")

for kind in ["valid", "invalid"]:
    tests = sorted((ROOT / "tests/acceptance" / kind).glob("*.yev"))
    check(len(tests) >= 6, f"{kind}: at least 6 tests (found {len(tests)})")
    for path in tests:
        expected = path.with_suffix(".expected")
        check(expected.is_file(), f"{path.name} has .expected")
        if expected.is_file():
            body = expected.read_text(encoding="utf-8")
            if kind == "valid":
                check(body.startswith("exit: 0"), f"{path.name} expects exit 0")
                check("fn main() -> Int" in path.read_text(encoding="utf-8"),
                      f"{path.name} defines main")
            else:
                check(re.fullmatch(r"error: E\d{3}\n", body) is not None,
                      f"{path.name} expects one error code")

print()
if failures:
    print(f"M0 CHECK FAILED: {len(failures)} failure(s)")
    sys.exit(1)
print("M0 CHECK PASSED")
