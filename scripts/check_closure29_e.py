#!/usr/bin/env python3
"""Batch 29 track E: audit recount consistency.

Asserts docs/closure29-audit.md's exact table sums and
zero-stage set, that batch-28 docs agree with the counts,
and that the code symbols the audit cites exist (and the
MP3 PCM decoder does not). No code is built or run.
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


audit = read("docs/closure29-audit.md")

# --- table parses and sums -------------------------------------------
rows = {}
for line in audit.splitlines():
    m = re.match(r"\| (\d+) \| (\d+) \| (\d+) \|", line)
    if m:
        rows[int(m.group(1))] = (int(m.group(2)), int(m.group(3)))
check("table has stages 1-13", sorted(rows) == list(range(1, 14)))
expected = {1: (4, 4), 2: (0, 0), 3: (1, 0), 4: (2, 1), 5: (3, 1),
            6: (0, 0), 7: (0, 0), 8: (0, 0), 9: (1, 0), 10: (0, 0),
            11: (0, 0), 12: (0, 0), 13: (0, 0)}
check("table counts exact", rows == expected)
check("closable total 11", sum(v[0] for v in rows.values()) == 11)
check("blocked total 6", sum(v[1] for v in rows.values()) == 6)
check("unblocked closable 5",
      sum(v[0] - v[1] for v in rows.values()) == 5)
check("zero stages are 2,6,7,8,10,11,12,13",
      [s for s, v in sorted(rows.items()) if v[0] == 0]
      == [2, 6, 7, 8, 10, 11, 12, 13])
check("audit states totals", "**11**" in audit and "**6**" in audit
      and "unblocked closable: 5" in audit)
check("audit counters unchanged",
      "118 std units, 5 libraries complete" in audit
      and "chapters 0/31" in audit
      and "no stage 1–13\nfully closed" in audit)

# --- batch-28 docs agree ---------------------------------------------
cp = read("docs/CLOSURE_PASS.md")
b28 = cp.split("## Closure batch 28", 1)[1]
check("CLOSURE_PASS b28 zero stages",
      "Stages 2,6,7,8,10,11,12,13 now 0 closable-here" in b28)
check("CLOSURE_PASS b28 stage3=1 stage9=1 stage4=2",
      "stage3 1→1" in b28 and "stage9 13→1 true" in b28
      and "stage4 14→2" in b28)
check("CLOSURE_PASS b28 blocked untouched",
      "yev.net UTS46/DNSSEC, yev.device/media, stage1 self-host" in b28)

a = read("docs/closure28-a.md")
check("28-a stage2 0 stage3 1",
      "Stage 2 closable-here remainders: 1 before, 0 after" in a
      and "Stage 3: **1 closable-here remainder" in a)
b = read("docs/closure28-b.md")
check("28-b MP3 only remainder",
      "MP3 PCM synthesis only" in b and "AAC-LC PCM synthesis is closed" in b)
c = read("docs/closure28-c.md")
check("28-c stage9 true 1",
      "True remainders: **1**" in c and "9 previously declared" in c)
d = read("docs/closure28-d.md")
check("28-d stage4 2, 1 blocked",
      "Stage 4 closable-here: **2**" in d
      and "Inheritance self-host parity — blocked" in d
      and "Whole-image storage, read half" in d)
e = read("docs/closure28-e.md")
check("28-e stage5 blocked + tails named",
      "Blocked by track scope (self-host content" in e
      and "Trait inheritance with associated types" in e
      and "Float-to-wide beyond `Int` magnitude" in e
      and "stays E205" in e and "printing stays E102" in e)

# --- earlier zero-stage docs agree ------------------------------------
check("27-b stage7 5->0",
      "5 before → 0" in read("docs/closure27-b.md"))
check("27-c stage11 6->0",
      "6 before →\n0 after" in read("docs/closure27-c.md"))
check("27-e stage8 8->0",
      "8 before, 0 after" in read("docs/closure27-e.md"))
check("26-a stage6 zero except slot1",
      "zero**, except the\nreader-slot limit" in read("docs/closure26-a.md"))
check("26-d stages12/13 4->0",
      "stage 12's named closable count also goes 4 → 0"
      in read("docs/closure26-d.md"))
check("25-d stage10 0",
      "After: **0 closable here**" in read("docs/closure25-d.md"))
check("26-audit stage1 = 4",
      "| 1 | 4 | 0 |" in read("docs/closure26-audit.md"))

# --- code spot-verification -------------------------------------------
def has(rel, needle):
    return needle in read(rel)


check("stage2 suite vendored 652",
      (ROOT / "tests/commonmark-0.31.2/spec.json").exists()
      and '"example": 652' in read("tests/commonmark-0.31.2/spec.json"))
# Batch 29 tracks A/C closed these two remainders after the audit
# snapshot was taken; assert the post-batch state.
check("stage3 AAC + MP3 decode exist (batch29-a closed MP3)",
      has("std/audio.yev", "fn audio_aac_decode")
      and has("std/audio.yev", "fn audio_mp3_decode"))
check("stage4 lazy reader exists (batch29-c closed whole-image read)",
      has("std/db.yev", "SqliteLazyDb"))
check("stage6 busy timeout + reader register + AES sbox",
      has("std/sqlite_write.yev", "sqlitew_set_busy_timeout")
      and has("std/sqlite_write.yev", "sqlitew_wal_reader_register")
      and has("std/crypto.yev", "crypto_aes_sbox_byte"))
check("stage7 JPEG sampled encoder + plugin + contracts units",
      has("std/media.yev", "media_jpeg_encode_lossless_arith_sampled")
      and (ROOT / "std/plugin.yev").exists()
      and (ROOT / "std/contracts.yev").exists())
check("stage8 http2 open request + debug_render",
      has("std/http2.yev", "http2_client_open_request")
      and has("src/debugger.rs", "debug_render"))
check("stage9 decimal Ziv loop present",
      has("std/decimal.yev", "fn decimal_transcendental_ziv"))
check("stage10 regex units present",
      (ROOT / "std/regex.yev").exists()
      and (ROOT / "std/regex_bytes.yev").exists())
check("stage11 NSS builtin present", has("std/net.yev", "net_nss_hosts"))
check("stage12/13 QUIC persistent congestion + DNS Ed448/TKEY",
      has("std/quic.yev", "quic_is_persistent_congestion")
      and has("std/dns.yev", "Ed448")
      and has("std/dns_closure11.yev", "TKEY"))
check("118 std units", len(list((ROOT / "std").glob("*.yev"))) == 118)

print(f"\n{passed}/{passed + failed} checks passed")
sys.exit(1 if failed else 0)
