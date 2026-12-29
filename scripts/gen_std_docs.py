#!/usr/bin/env python3
"""Generate docs/std/<unit>.md for every std/*.yev unit, plus the
unit-status table docs/std/STATUS.md.

Each page carries the unit's own header documentation (the leading
comment block, which states purpose, scope and honest limits), its
closure-audit status, a runnable example when one exists (embedded
verbatim from examples/std/<unit>.yev, with its expected stdout),
the public types, and every top-level function signature extracted
from the source. The index docs/std/README.md lists all units with
their status.

Status data lives in docs/std-status.tsv (one row per unit:
status (1) complete in full here, (2) complete except deferred
device/platform proof, or (3) not yet complete in the documents'
full sense; the component it belongs to; and the audit basis).
The audit counter counts components, not unit files, so the TSV
header records both the component totals and the expected unit
counts. Generation and --check both fail if the counts differ:
units on disk vs TSV rows, unit counts per status vs the header,
or component counts (plus the declared non-unit (2) components)
vs the audit totals.

Regenerate after changing a unit header, its public surface, its
example, or its status:  python3 scripts/gen_std_docs.py
Verify freshness without writing:  python3 scripts/gen_std_docs.py --check
(scripts/check_closure_docs.py runs the check and also extracts,
compiles and runs every embedded example.)
"""
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STD = ROOT / "std"
EXAMPLES = ROOT / "examples" / "std"
OUT = ROOT / "docs" / "std"
STATUS_TSV = ROOT / "docs" / "std-status.tsv"

STATUS_LABEL = {
    1: "(1) complete in full here",
    2: "(2) complete except deferred device/platform proof",
    3: "(3) not yet complete in the documents' full sense",
}


def load_status(units):
    """Read docs/std-status.tsv; fail (SystemExit) on any count drift."""
    header = {}
    rows = {}
    for line in STATUS_TSV.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            m = re.match(r"#\s*([a-z0-9_]+)=(\d+)\s*$", line)
            if m:
                header[m.group(1)] = int(m.group(2))
            continue
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) != 4:
            raise SystemExit(f"std-status.tsv: bad row {line!r}")
        unit, status, component, basis = parts
        if unit in rows:
            raise SystemExit(f"std-status.tsv: duplicate unit {unit}")
        if status not in ("1", "2", "3"):
            raise SystemExit(f"std-status.tsv: bad status for {unit}")
        rows[unit] = (int(status), component, basis)
    problems = []
    if sorted(rows) != units:
        problems.append(
            "units differ: on disk only "
            f"{sorted(set(units) - set(rows))}, in TSV only "
            f"{sorted(set(rows) - set(units))}")
    if header.get("audit_units") != len(units):
        problems.append(
            f"audit_units={header.get('audit_units')} != {len(units)} "
            "std units on disk")
    unit_counts = Counter(s for s, _, _ in rows.values())
    for status in (1, 2, 3):
        expected = header.get(f"expected_units_status{status}")
        if expected != unit_counts[status]:
            problems.append(
                f"status ({status}) units: TSV rows give "
                f"{unit_counts[status]}, header expects {expected}")
    components = {s: {c for st, c, _ in rows.values() if st == s}
                  for s in (1, 2)}
    if len(components[1]) != header.get("audit_components_complete"):
        problems.append(
            f"(1) components in TSV: {len(components[1])} != audit "
            f"total {header.get('audit_components_complete')}")
    except_device = (len(components[2])
                     + header.get("audit_nonunit_except_device", 0))
    if except_device != header.get("audit_components_except_device"):
        problems.append(
            f"(2) components: {len(components[2])} in TSV + "
            f"{header.get('audit_nonunit_except_device')} non-unit = "
            f"{except_device} != audit total "
            f"{header.get('audit_components_except_device')}")
    if problems:
        raise SystemExit("std status counts differ:\n  "
                         + "\n  ".join(problems)
                         + "\nUpdate docs/std-status.tsv (rows and "
                           "header together) from the closure audit.")
    return rows, header, unit_counts


def header_block(src):
    lines = []
    for line in src.splitlines():
        if line.startswith("//"):
            lines.append(line[2:].lstrip() if line != "//" else "")
        elif line.strip() == "" and not lines:
            continue
        else:
            break
    while lines and lines[-1] == "":
        lines.pop()
    return lines


def adapter_block(src):
    lines=[];on=False
    for line in src.splitlines():
        if line.startswith("// Adapter status"):
            on=True
        if on:
            if line.startswith("//"):
                lines.append(line[2:].lstrip() if line!="//" else "")
            else:
                break
    return lines


def signatures(src):
    sigs = []
    lines = src.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if re.match(r"^(pub )?(async )?(generator )?fn [A-Za-z_]", line):
            parts = [line.strip()]
            while "{" not in parts[-1] and not parts[-1].endswith(";") \
                    and i + 1 < len(lines):
                i += 1
                parts.append(lines[i].strip())
            sig = " ".join(parts)
            sig = sig[:sig.index("{")].strip() if "{" in sig else sig.rstrip(";")
            sigs.append(re.sub(r"\s+", " ", sig))
        i += 1
    return sigs


def type_names(src):
    return re.findall(
        r"^(?:pub )?(struct|enum|class|trait|interface|actor) ([A-Za-z_][A-Za-z0-9_]*)",
        src, re.M)


def const_names(src):
    return re.findall(r"^const ([A-Za-z_][A-Za-z0-9_]*)\s*:", src, re.M)


def example_and_output(unit):
    path = EXAMPLES / f"{unit}.yev"
    if not path.exists():
        return None, None
    text = path.read_text(encoding="utf-8")
    expected = []
    in_expected = False
    for line in text.splitlines():
        if line == "// Expected stdout:":
            in_expected = True
            continue
        if in_expected:
            if line.startswith("//"):
                expected.append(line[3:] if line.startswith("// ") else "")
            else:
                break
    return text.rstrip("\n"), "\n".join(expected)


def page(unit, status_row):
    src = (STD / f"{unit}.yev").read_text(encoding="utf-8")
    header = header_block(src)
    sigs = signatures(src)
    types = type_names(src)
    consts = const_names(src)
    example, output = example_and_output(unit)
    status, component, basis = status_row
    out = [f"# `std/{unit}.yev`", ""]
    out += header
    adapter = adapter_block(src)
    if adapter:
        out += ["", "## Adapter status", ""] + adapter
    out += ["", "## Status", "",
            f"**{STATUS_LABEL[status]}** — component "
            f"`{component}`; audit basis: {basis}. "
            "See [STATUS.md](STATUS.md) for all units and how the "
            "audit counter reconciles.", "",
            "## Use", "",
            "Import paths in YEV are relative to the importing file. "
            "From `examples/std/`, an example imports:", "",
            "```text", f'import "../../std/{unit}.yev";', "```", "",
            "Adjust the path to where your file lives.", ""]
    if example is not None:
        out += ["## Example", "",
                f"Runnable as `yevc run examples/std/{unit}.yev` "
                "(verified by `scripts/check_closure_docs.py`, which "
                "extracts this block, compiles it and compares stdout):",
                "", "```yev", example, "```", "", "Output:", "",
                "```output", output, "```", ""]
    else:
        out += ["## Example", "",
                f"No runnable example yet: `examples/std/{unit}.yev` "
                "does not exist. The signatures below are extracted "
                "from the source; add an example there and regenerate "
                "with `python3 scripts/gen_std_docs.py`.", ""]
    if types:
        out += ["## Types", ""]
        out += [f"- `{kind} {name}`" for kind, name in types]
        out += [""]
    if consts:
        out += ["## Constants", "",
                ", ".join(f"`{c}`" for c in consts), ""]
    out += ["## Functions", "",
            f"{len(sigs)} top-level functions. Methods on the types "
            "above are documented by their declarations in "
            f"`std/{unit}.yev` and by `yevc doc std/{unit}.yev`.",
            "", "```text"]
    out += sigs
    out += ["```", ""]
    return "\n".join(out)


def status_page(units, rows, header, unit_counts):
    out = ["# YEV standard library — unit status", "",
           "Generated by `scripts/gen_std_docs.py` from "
           "`docs/std-status.tsv`; do not edit by hand.", "",
           f"{len(units)} units in `std/`. Status per closure audit: "
           "**(1)** complete in full here, **(2)** complete except "
           "deferred device/platform proof, **(3)** not yet complete "
           "in the specification documents' full sense (named "
           "remainders, external services, or device proof remain).",
           "",
           "The audit counter counts components/libraries, not unit "
           f"files: **{header['audit_components_complete']} components "
           f"(1)** and **{header['audit_components_except_device']} "
           "components (2)**. Five (2) components have no unit file "
           "of their own — UI engine, Layout, Rendering, Input "
           "(implemented in `std/ui.yev` and `std/gfx.yev`) and "
           "docs/examples — and several components span more than "
           "one unit file, so the unit counts below "
           f"({unit_counts[1]} / {unit_counts[2]} / {unit_counts[3]}) "
           "differ from the component counter by design. "
           "`gen_std_docs.py --check` fails if either count drifts "
           "from `docs/std-status.tsv`.", "",
           "| Unit | Status | Component | Audit basis | Example |",
           "|---|---|---|---|---|"]
    for unit in units:
        status, component, basis = rows[unit]
        example = ("yes" if (EXAMPLES / f"{unit}.yev").exists()
                   else "no")
        out.append(f"| [`{unit}`]({unit}.md) | ({status}) "
                   f"| `{component}` | {basis} | {example} |")
    out.append("")
    return "\n".join(out)


def index(units, rows, header, unit_counts):
    with_example = sum(1 for u in units
                       if (EXAMPLES / f"{u}.yev").exists())
    out = ["# YEV standard library reference", "",
           f"{len(units)} units in `std/`, all written in YEV itself. "
           "Every unit has a page here with its purpose and honest "
           "scope (from the unit's own header), its closure-audit "
           "status, its public types and constants, and every "
           f"top-level function signature. {with_example} units "
           "also have a runnable example whose output is verified "
           "by `scripts/check_closure_docs.py`; the rest say so on "
           "their page. Pages are generated by "
           "`scripts/gen_std_docs.py`; do not edit them by hand — "
           "edit the unit header, the example in `examples/std/`, "
           "or `docs/std-status.tsv`, and regenerate.", "",
           f"Status counts by unit file: (1) complete in full here "
           f"— {unit_counts[1]}; (2) complete except deferred "
           f"device/platform proof — {unit_counts[2]}; (3) not yet "
           f"complete in the documents' full sense — "
           f"{unit_counts[3]}. The audit counter counts components "
           f"({header['audit_components_complete']} and "
           f"{header['audit_components_except_device']}); "
           "[STATUS.md](STATUS.md) reconciles the two "
           "and lists every unit.", "",
           "New to the language? Start with the "
           "[language guide](../guide/README.md).", "",
           "| Unit | Status | Functions | Purpose |",
           "|---|---:|---:|---|"]
    for unit in units:
        src = (STD / f"{unit}.yev").read_text(encoding="utf-8")
        header = header_block(src)
        purpose = header[0] if header else ""
        purpose = purpose.replace("|", "\\|")
        out.append(f"| [`{unit}`]({unit}.md) | ({rows[unit][0]}) "
                   f"| {len(signatures(src))} | {purpose} |")
    out.append("")
    return "\n".join(out)


def main():
    check = "--check" in sys.argv
    units = sorted(p.stem for p in STD.glob("*.yev"))
    rows, header, unit_counts = load_status(units)
    pages = {f"{u}.md": page(u, rows[u]) for u in units}
    pages["README.md"] = index(units, rows, header, unit_counts)
    pages["STATUS.md"] = status_page(units, rows, header, unit_counts)
    stale = []
    for name, content in pages.items():
        path = OUT / name
        if check:
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                stale.append(name)
        else:
            OUT.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
    extra = []
    if OUT.exists():
        extra = sorted(p.name for p in OUT.glob("*.md")
                       if p.name not in pages)
    if check and (stale or extra):
        print("stale std docs:", ", ".join(stale + extra))
        print("regenerate: python3 scripts/gen_std_docs.py")
        return 1
    print(f"gen_std_docs {'check OK' if check else 'wrote'}: "
          f"{len(units)} units, {len(pages)} pages, status units "
          f"(1)={unit_counts[1]} (2)={unit_counts[2]} "
          f"(3)={unit_counts[3]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
