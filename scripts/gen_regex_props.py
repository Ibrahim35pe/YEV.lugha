#!/usr/bin/env python3
"""Generate the binary-property ranges section of std/regex.yev.

Source: UCD 15.1.0 PropList.txt + DerivedCoreProperties.txt
as installed in /usr/share/unicode (same source and version
as the rest of regex.yev's embedded tables). Every binary
property in those files is emitted except Alphabetic and
White_Space (already embedded) and InCB (an enumerated
property, not binary). The generated section is committed
between the BEGIN/END GENERATED markers in std/regex.yev;
regenerate only as a library release, then re-run
scripts/check_closure15_c.py.
"""
import re
import sys
from pathlib import Path

UCD = Path("/usr/share/unicode")
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "std" / "regex.yev"
SKIP = {"Alphabetic", "White_Space", "InCB"}
# Short aliases (PropertyAliases.txt plus the obvious
# abbreviations Rust regex / Perl accept), normalized.
ALIASES = {
    "ASCII_Hex_Digit": ["ahex"],
    "Case_Ignorable": ["ci"],
    "Grapheme_Base": ["grbase"],
    "Grapheme_Extend": ["grextend"],
    "Grapheme_Link": ["grlink"],
    "Hex_Digit": ["hex"],
    "Join_Control": ["joinc"],
    "Lowercase": ["lower"],
    "Uppercase": ["upper"],
    "XID_Continue": ["xidc"],
    "XID_Start": ["xids"],
    "Default_Ignorable_Code_Point": ["di"],
    "Noncharacter_Code_Point": ["nchar"],
    "Pattern_White_Space": ["patws"],
    "Pattern_Syntax": ["patsyn"],
    "Regional_Indicator": ["ri"],
    "Variation_Selector": ["vs"],
}


def norm(name):
    return re.sub(r"[-_ ]", "", name).lower()


def parse(name):
    props = {}
    for raw in (UCD / name).read_text(encoding="utf-8").splitlines():
        line = raw.split("#")[0].strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split(";")]
        rng, value = parts[0], parts[1]
        if value in SKIP:
            continue
        if ".." in rng:
            lo, hi = rng.split("..")
        else:
            lo = hi = rng
        props.setdefault(value, []).append((int(lo, 16), int(hi, 16)))
    return props


def merge(ranges):
    out = []
    for lo, hi in sorted(ranges):
        if out and lo <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(out[-1][1], hi))
        else:
            out.append((lo, hi))
    return out


def main():
    props = {}
    for name in ("PropList.txt", "DerivedCoreProperties.txt"):
        for prop, ranges in parse(name).items():
            props.setdefault(prop, []).extend(ranges)
    lines = [
        "// BEGIN GENERATED binary properties (scripts/gen_regex_props.py)",
        "// Every binary property in UCD 15.1.0 PropList.txt and",
        "// DerivedCoreProperties.txt except Alphabetic/White_Space",
        "// (above) and InCB (enumerated, not binary).",
    ]
    keys = []
    for prop in sorted(props):
        ranges = merge(props[prop])
        fn = "regex_prop_" + norm(prop) + "_ranges"
        flat = []
        for lo, hi in ranges:
            flat.extend((lo, hi))
        lines.append(f"// {prop} ({len(ranges)} ranges).")
        lines.append(f"fn {fn}() -> List<Int> {{")
        for i in range(0, len(flat), 12):
            chunk = ", ".join(str(v) for v in flat[i:i + 12])
            prefix = "    return [" if i == 0 else "        "
            suffix = "];" if i + 12 >= len(flat) else ","
            lines.append(prefix + chunk + suffix)
        lines.append("}")
        keys.append((norm(prop), fn))
        for alias in ALIASES.get(prop, []):
            keys.append((alias, fn))
    lines.append("// Binary property ranges by normalized name")
    lines.append("// (lowercase, _/-/space removed); None if unknown.")
    lines.append("fn regex_binary_property_ranges(key: &String)")
    lines.append("        -> Option<List<Int>> {")
    for key, fn in sorted(keys):
        lines.append(f'    if &key == &"{key}" {{')
        lines.append(f"        return Option::Some({fn}());")
        lines.append("    }")
    lines.append("    return Option::None;")
    lines.append("}")
    lines.append("// END GENERATED binary properties")
    section = "\n".join(lines) + "\n"

    text = OUT.read_text()
    begin = "// BEGIN GENERATED binary properties"
    end = "// END GENERATED binary properties\n"
    if begin in text:
        head, rest = text.split(begin, 1)
        _, tail = rest.split(end, 1)
        text = head + section + tail
    else:
        anchor = "fn regex_unicode_property_ranges(name: &String)"
        assert anchor in text
        text = text.replace(anchor, section + anchor, 1)
    OUT.write_text(text)
    print(f"{len(props)} binary properties, "
          f"{sum(len(merge(v)) for v in props.values())} ranges")
    return 0


if __name__ == "__main__":
    sys.exit(main())
