#!/usr/bin/env python3
"""Batch 30 track C: audit recount + counter reclassification.

Asserts docs/closure30-audit.md's stage table (post batch-30
A/B assumption) sums and zero-stage set, that batch-29 docs
agree, that code symbols cited exist, that the (1)=5 / (2)=30
named lists match closure16-d, and that partial-blocker
evidence strings exist. No code is built or run.
"""
import re
import sys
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


audit = read("docs/closure30-audit.md")

# --- stage table -------------------------------------------------------
rows = {}
for line in audit.splitlines():
    m = re.match(r"\| (\d+) \| (\d+) \| (\d+) \|", line)
    if m:
        rows[int(m.group(1))] = (int(m.group(2)), int(m.group(3)))
check("table has stages 1-13", sorted(rows) == list(range(1, 14)))
expected = {1: (4, 4), 2: (0, 0), 3: (0, 0), 4: (1, 1), 5: (1, 1),
            6: (0, 0), 7: (0, 0), 8: (0, 0), 9: (0, 0), 10: (0, 0),
            11: (0, 0), 12: (0, 0), 13: (0, 0)}
check("table counts exact (post A/B assumption)", rows == expected)
check("closable total 6", sum(v[0] for v in rows.values()) == 6)
check("blocked total 6", sum(v[1] for v in rows.values()) == 6)
check("unblocked closable 0",
      sum(v[0] - v[1] for v in rows.values()) == 0)
check("zero stages are 2,3,6,7,8,9,10,11,12,13",
      [s for s, v in sorted(rows.items()) if v[0] == 0]
      == [2, 3, 6, 7, 8, 9, 10, 11, 12, 13])
check("base state stated (8/6/2 at ba89c59)",
      "total 8 closable / 6 blocked" in audit)
check("counters unchanged stated",
      "118 std" in audit and "5 libraries complete in full here" in audit
      and "30 complete" in audit and "chapters 0/31" in audit
      and "no stage 1–13 fully closed" in audit)

# --- batch-29 docs agree ----------------------------------------------
cp = read("docs/CLOSURE_PASS.md")
b29 = cp.split("## Closure batch 29", 1)[1]
check("CLOSURE_PASS b29 zero stages",
      "stages 2,3,6,7,8,9,10,11,12,13 now 0 closable-here" in b29)
check("CLOSURE_PASS b29 blocked remainders",
      "blocked stage1 (4), stage4 inheritance parity (1)" in b29
      and "stage5 self-host umbrella (1)" in b29)
a = read("docs/closure29-a.md")
check("29-a stage3 1->0, tails named",
      "Stage 3\nclosable-here remainders go **1 → 0**" in a
      and "free-format streams" in a and "Layer I/II" in a
      and "CRC bytes are" in a)
b = read("docs/closure29-b.md")
check("29-b stage9 true 0, cap residue",
      "True remainders: **0** closable here" in b
      and "20000-digit work cap" in b)
c = read("docs/closure29-c.md")
check("29-c stage4 =1 blocked",
      "Stage 4 closable-here: **1**" in c
      and "Inheritance self-host parity — blocked" in c
      and "materialisation for mutation" in c)
d = read("docs/closure29-d.md")
check("29-d stage5 tails at base = bound assoc + upcast",
      "Bound associated-type constraints" in d
      and "`dyn B` to `dyn A` upcast" in d
      and "Self-host parity for all new syntax" in d
      and "Generic associated functions" in d)
check("29-audit stage1=4, counters",
      "| 1 | 4 | 4 |" in read("docs/closure29-audit.md"))

# --- partial-blocker evidence strings ----------------------------------
check("plugin no-imports tail", "isolated plugins are self-contained"
      in read("docs/closure27-b.md"))
check("prover overflow tail", "overflow\nstill unmodelled"
      in read("docs/closure27-b.md"))
check("cloud batch tail", "Cloud batch is one attempt round"
      in read("docs/closure27-e.md"))
check("debugger set tail", "Shared `&self`/`&param` fields stay unsettable"
      in read("docs/closure27-e.md"))
check("stage7 hosted excluded",
      "external hosted\nregistry/accounts item" in read("docs/closure27-b.md"))
check("commonmark diff 611", "example 611" in read("docs/closure28-a.md"))

# --- counter lists by name ---------------------------------------------
d16 = read("docs/closure16-d.md")
check("closure16-d (1)=5 (2)=30 named",
      "**(1) = 5, exactly:**" in d16
      and "**(2) = 29 named + Android = 30 named**" in d16)
one = ["yev.collections", "yev.time", "yev.data", "yev.localization",
       "yev.text"]
check("(1) five named in audit", all(x in audit for x in one)
      and "(1) Complete in full here: 5" in audit)
two = ["yev.math", "yev.core", "camera", "location", "haptics",
       "secure_storage", "files_share", "maps", "contacts_calendar",
       "video", "sensors", "yev.io", "State", "Animation", "yev.ui",
       "yev.graphics", "UI engine", "Layout", "Rendering", "Input",
       "yev.log", "yev.storage", "yev.security", "yev.concurrent",
       "Navigation", "Resource", "Accessibility", "Observability",
       "docs/examples", "Android"]
check("(2) thirty named in audit", len(two) == 30
      and all(x in audit for x in two)
      and "(2) Complete except deferred device proof: 30" in audit)
partial = ["Compiler", "Runtime", "Memory", "Package", "Build",
           "Diagnostics", "Native Bridge", "Network", "Media",
           "Graphics 3D", "Device", "Plugin", "ML", "Cloud",
           "Native Backend", "Assembler", "Linker", "ABI", "Debugger",
           "yev.net", "yev.device"]
check("partial components named", all(x in audit for x in partial))
check("no-inflation reasons stated",
      "inflation by redefinition" in audit
      and "double-count" in audit
      and "not deferred device proof" in audit)

# --- code spot-verification --------------------------------------------
def has(rel, needle):
    return needle in read(rel)


check("stage2 suite vendored 652",
      (ROOT / "tests/commonmark-0.31.2/spec.json").exists()
      and '"example": 652' in read("tests/commonmark-0.31.2/spec.json"))
check("stage3 AAC + MP3 decode exist",
      has("std/audio.yev", "fn audio_aac_decode")
      and has("std/audio.yev", "fn audio_mp3_decode"))
check("stage4 lazy reader exists", has("std/db.yev", "SqliteLazyDb"))
check("stage6 busy timeout + reader register + AES sbox",
      has("std/sqlite_write.yev", "sqlitew_set_busy_timeout")
      and has("std/sqlite_write.yev", "sqlitew_wal_reader_register")
      and has("std/crypto.yev", "crypto_aes_sbox_byte"))
check("stage7 JPEG sampled encoder + plugin + contracts",
      has("std/media.yev", "media_jpeg_encode_lossless_arith_sampled")
      and (ROOT / "std/plugin.yev").exists()
      and (ROOT / "std/contracts.yev").exists())
check("stage8 http2 open request + debug_render",
      has("std/http2.yev", "http2_client_open_request")
      and has("src/debugger.rs", "debug_render"))
check("stage9 decimal Ziv present",
      has("std/decimal.yev", "fn decimal_transcendental_ziv"))
check("stage10 regex units present",
      (ROOT / "std/regex.yev").exists()
      and (ROOT / "std/regex_bytes.yev").exists())
check("stage11 NSS present", has("std/net.yev", "net_nss_hosts"))
check("stage12/13 QUIC + DNS Ed448/TKEY",
      has("std/quic.yev", "quic_is_persistent_congestion")
      and has("std/dns.yev", "Ed448")
      and has("std/dns_closure11.yev", "TKEY"))
check("(1) component units exist",
      all((ROOT / f"std/{u}.yev").exists() for u in
          ["collections", "time", "data", "json", "localization",
           "locdata", "text", "text_unicode"]))
units = list((ROOT / "std").glob("*.yev"))
check("118 std units", len(units) == 118)
check("split units exist (dns_*/quic_*)",
      len(list((ROOT / "std").glob("dns_*.yev"))) >= 5
      and len(list((ROOT / "std").glob("quic_*.yev"))) >= 3)

print(f"\n{passed}/{passed + failed} checks passed")
sys.exit(1 if failed else 0)
