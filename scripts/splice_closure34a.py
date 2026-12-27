#!/usr/bin/env python3
"""Splice the closure34a runtime block (hand-written
logic in runtime/closure34a.inc + generated tables from
scripts/gen_closure34a_tables.py) into the three copies
of the x86-64 runtime: runtime/yev_rt.s,
runtime/yev_rt_syscall.s and the embedded copy in
selfhost/compiler.yev (escaped parts.push chunks).

Markers:
  runtime files:  # ==== closure34a block begin ====
                  # ==== closure34a block end ====
  compiler.yev:   // ==== closure34a block begin ====
                  // ==== closure34a block end ====
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gen_closure34a_tables as gen  # noqa: E402

BEGIN = "# ==== closure34a block begin ===="
END = "# ==== closure34a block end ===="
SBEGIN = "// ==== closure34a block begin ===="
SEND = "// ==== closure34a block end ===="


def block_text():
    logic = (ROOT / "runtime" / "closure34a.inc").read_text()
    tables = gen.generate()
    return BEGIN + "\n" + logic + tables + END + "\n"


def splice(path, block, begin, end):
    text = path.read_text()
    i = text.find(begin)
    j = text.find(end)
    if i < 0 or j < 0:
        raise SystemExit(f"markers not found in {path}")
    j += len(end)
    if text[j:j + 1] == "\n":
        j += 1
    path.write_text(text[:i] + block + text[j:])


def selfhost_block(block):
    # Escape into parts.push("...") chunks of ~24KB.
    out = [SBEGIN]
    chunk = ""
    for line in block.splitlines(keepends=True):
        esc = (line.replace("\\", "\\\\").replace('"', '\\"')
               .replace("\n", "\\n"))
        if len(chunk) + len(esc) > 24000 and chunk:
            out.append(f'    parts.push("{chunk}");')
            chunk = ""
        chunk += esc
    if chunk:
        out.append(f'    parts.push("{chunk}");')
    out.append(SEND)
    return "\n".join(out) + "\n"


def main():
    block = block_text()
    check = "--check" in sys.argv
    targets = [
        (ROOT / "runtime" / "yev_rt.s", block, BEGIN, END),
        (ROOT / "runtime" / "yev_rt_syscall.s", block, BEGIN, END),
        (ROOT / "selfhost" / "compiler.yev",
         selfhost_block(block), SBEGIN, SEND),
    ]
    for path, blk, begin, end in targets:
        if check:
            text = path.read_text()
            i = text.find(begin)
            j = text.find(end)
            if i < 0 or j < 0:
                raise SystemExit(f"markers not found in {path}")
            current = text[i:j + len(end) + 1]
            if current != blk:
                raise SystemExit(f"{path} closure34a block stale")
            print(f"{path.name}: in sync")
        else:
            splice(path, blk, begin, end)
            print(f"spliced {path.name} ({len(blk)} bytes)")


if __name__ == "__main__":
    main()
