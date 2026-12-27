#!/usr/bin/env python3
"""Batch 32 track E: exact recount after 6 approved server items.

Asserts docs/closure32-audit.md stage table, that the 6 items
are named in closure31-d, counter strings, candidate evidence.
No code built or run.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
passed = failed = 0


def check(name, ok):
    global passed, failed
    if ok:
        passed += 1
        print(f"ok   {name}")
    else:
        failed += 1
        print(f"FAIL {name}")


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


audit = read("docs/closure32-audit.md")
rows = {}
for line in audit.splitlines():
    m = re.match(r"\| (\d+) \| (\d+) \| (\d+) \|", line)
    if m:
        rows[int(m.group(1))] = (int(m.group(2)), int(m.group(3)))
check("table stages 1-13", sorted(rows) == list(range(1, 14)))
check("table exact", rows == {1: (4, 4), 2: (0, 0), 3: (0, 0), 4: (1, 1),
      5: (1, 1), 6: (0, 0), 7: (0, 0), 8: (0, 0), 9: (0, 0), 10: (0, 0),
      11: (0, 0), 12: (0, 0), 13: (0, 0)})
check("totals 6/6/0", sum(v[0] for v in rows.values()) == 6
      and sum(v[1] for v in rows.values()) == 6
      and sum(v[0] - v[1] for v in rows.values()) == 0)
check("zero stages", [s for s, v in sorted(rows.items()) if v[0] == 0]
      == [2, 3, 6, 7, 8, 9, 10, 11, 12, 13])
check("counter 118/5/31/0-31", all(s in audit for s in
      ["118 std units", "5 complete in full here",
       "31 complete", "chapters 0/31", "no stage 1–13 fully"]))
d = read("docs/closure31-d.md")
for s in ["graceful shutdown", "statistics for the TLS/concurrent",
          "total request deadline", "streaming over TLS/HTTP/2",
          "per-peer rate", "automatic `Date` emission"]:
    check(f"31-d names: {s}", s in d)
check("server stays (3) governance", "Server stays **(3) partial**" in audit
      and "governance gates" in audit)
check("plugin tail evidence", "isolated plugins are self-contained"
      in read("docs/closure27-b.md"))
check("cloud tail evidence", "Cloud batch is one attempt round"
      in read("docs/closure27-e.md"))
check("debugger tail evidence", "stay unsettable" in read("docs/closure27-e.md"))
check("game matchmaking evidence", "matchmaking" in read("docs/closure28-d.md"))
check("audio tail evidence", "Layer I/II" in read("docs/closure29-a.md"))
check("geo 0 closable evidence", "Closable here" in read("docs/closure31-b.md"))
check("vision evidence", "Closable-here logic remainders"
      in read("docs/closure31-c.md"))
check("118 std units on disk", len(list((ROOT / "std").glob("*.yev"))) == 118)
check("candidates ranked", all(s in audit for s in
      ["**Plugin**", "**Cloud**", "**Debugger**", "**Game**",
       "**Audio/Media**", "**Server**", "**Geo**", "**Vision**"]))
print(f"\n{passed}/{passed + failed} passed")
raise SystemExit(1 if failed else 0)
