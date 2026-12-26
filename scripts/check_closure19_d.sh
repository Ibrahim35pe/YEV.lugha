#!/bin/sh
# Closure batch 19 track D checks (stages 12-13).
# Independent Python oracles: RFC 9002 RTT/PTO
# arithmetic, RFC 1982 serial differences, RFC 2308/
# 8767 cache rules, spherical rhumb destination via
# math, RFC 5545 duration grammar, ISO-BMFF box
# bytes, BLE AD bytes + Core-spec parameter ranges.
# Asserts no new std units (118). Sequential;
# scratch under target/check-tmp unless TMPDIR set.
exec python3 - "$@" <<'PYEOF'
import math, os, struct, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path.cwd()
if not (ROOT / "std").is_dir():
    ROOT = Path(__file__).resolve().parent.parent \
        if "__file__" in globals() else ROOT
YEVC = next((c for c in (ROOT/"target/release/yevc",
    ROOT.parent/"yev/target/release/yevc")
    if c.exists()), None)
CHECKS = []
def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))

def rtt(s, v, m, latest, delay, maxd, conf):
    if s == 0:
        return latest, latest // 2, latest
    m = min(m, latest) if m else latest
    adj = latest
    if conf and latest >= m + min(delay, maxd):
        adj = latest - min(delay, maxd)
    return (s * 7 // 8 + adj // 8,
            v * 3 // 4 + abs(s - adj) // 4, m)

def rhumb_micro(lat, lon, brg, dist):
    d = dist / 6371008.8
    th = math.radians(brg)
    lat1, lon1 = math.radians(lat), math.radians(lon)
    lat2 = lat1 + d * math.cos(th)
    dpsi = math.log(math.tan(lat2 / 2 + math.pi / 4)
                    / math.tan(lat1 / 2 + math.pi / 4))
    q = (lat2 - lat1) / dpsi if abs(dpsi) > 1e-12 \
        else math.cos(lat1)
    lon2 = lon1 + d * math.sin(th) / q
    def micro(x):
        return int(x * 1e6 + 0.5) if x >= 0 \
            else -int(-x * 1e6 + 0.5)
    return (micro(math.degrees(lat2)),
            micro((math.degrees(lon2) + 540) % 360 - 180))

def main():
    check("no new std units (118)",
          len(list((ROOT/"std").glob("*.yev"))) == 118)
    if YEVC is None:
        check("yevc found", False)
        return 1
    parent = os.environ.get("TMPDIR") or str(
        ROOT/"target/check-tmp")
    Path(parent).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as td:
        exe = str(Path(td)/"prog")
        r = subprocess.run([str(YEVC), "build",
            str(ROOT/"examples/closure19_stage1213.yev"),
            "-o", exe], capture_output=True, text=True)
        check("example builds", r.returncode == 0,
              r.stderr[-800:])
        if r.returncode:
            return 1
        out = subprocess.run([exe], capture_output=True,
            text=True).stdout.strip().splitlines()
        check("example lines >= 71", len(out) >= 71,
              repr(out))
        if len(out) < 71:
            return 1
        i = 0
        def eq(name, want):
            nonlocal i
            check(name, out[i] == str(want),
                  f"line {i}: {out[i]!r} != {want!r}")
            i += 1
        # QUIC.
        eq("ack delay decode", 100 << 3)
        eq("ack delay exponent refused", -1)
        a = rtt(0, 0, 0, 100000, 0, 25000, False)
        for j, name in enumerate(
                ("rtt first smoothed", "rtt first var",
                 "rtt first min")):
            eq(name, a[j])
        b = rtt(*a, 120000, 10000, 25000, True)
        for j, name in enumerate(
                ("rtt ack-delay smoothed", "rtt var",
                 "rtt min held")):
            eq(name, b[j])
        c = rtt(*b, 90000, 50000, 25000, True)
        for j, name in enumerate(
                ("rtt capped-delay smoothed",
                 "rtt var 2", "rtt min lowered")):
            eq(name, c[j])
        eq("rtt zero sample refused", 0)
        eq("pto", 100000 + max(4*50000, 1000) + 25000)
        eq("pto granularity+backoff",
           (100000 + 1000 + 25000) << 2)
        eq("pto no sample refused", -1)
        # DNS serial time.
        eq("rrsig window wraps",
           (1000 - 4294967200) % 2**32)
        eq("rrsig empty window refused", -1)
        eq("rrsig valid before wrap", 0)
        eq("rrsig valid after wrap", 0)
        eq("rrsig expired at expiration", 1)
        eq("rrsig not yet valid", -1)
        eq("rrsig malformed window", 2)
        # Resolver cache decisions.
        eq("negative ttl min", min(3600, 300))
        eq("negative ttl capped", 60)
        eq("negative ttl invalid", -1)
        eq("serve stale upstream failed", 1)
        eq("serve stale waited 1799", 0)
        eq("serve stale waited 1800", 1)
        eq("serve stale past window", 0)
        eq("serve stale fresh is not stale", 0)
        # Maps rhumb destination.
        lat, lon = rhumb_micro(30.0444, 31.2357, 45,
                               100000)
        eq("rhumb dest lat", lat)
        eq("rhumb dest lon", lon)
        lat, lon = rhumb_micro(0, 0, 90, 111195)
        eq("rhumb east lat", lat)
        eq("rhumb east lon", lon)
        eq("rhumb invalid point NaN", "true")
        # Contacts duration.
        eq("duration P1DT2H30M",
           86400 + 2*3600 + 30*60)
        eq("duration P2W", 2*604800)
        eq("duration -PT15M", -900)
        eq("duration PT0S", 0)
        eq("duration week+day refused", "false")
        eq("duration repeated refused", "false")
        eq("duration bare T refused", "false")
        eq("duration bare P refused", "false")
        eq("duration out of order refused", "false")
        eq("duration format", "P1DT2H30M")
        eq("duration format zero", "PT0S")
        eq("duration format negative", "-PT15M")
        eq("duration format day", "P1D")
        # Video boxes.
        ftyp = struct.pack(">I", 24) + b"ftypisom" \
            + struct.pack(">I", 512) + b"isomiso2"
        free = struct.pack(">I", 8) + b"free"
        mdat = struct.pack(">I", 0) + b"mdatpayload!"
        eq("box walk count", 3)
        eq("box walk bytes",
           len(ftyp) + len(free) + len(mdat))
        eq("box walk trailing garbage refused", 0)
        eq("box walk empty", 2)
        eq("ftyp compatible brand", "true")
        eq("ftyp absent brand", "false")
        eq("ftyp not first refused", "false")
        # Sensors.
        eq("step delta", 250); eq("step no reboot", 0)
        eq("step reboot delta", 30)
        eq("step reboot flagged", 1)
        eq("step negative refused", 0)
        eq("event accept", 1)
        eq("event stale dropped", 0)
        eq("event future dropped", 0)
        eq("event accuracy dropped", 2)
        eq("event invalid accuracy", -1)
        # Android BLE.
        ad = bytes([5, 3]) + struct.pack(
            "<HH", 0x180D, 0x180F)
        eq("uuid16 complete AD", ad.hex())
        eq("uuid16 incomplete AD",
           (bytes([5, 2]) + ad[2:]).hex())
        eq("uuid16 duplicate refused", 0)
        eq("conn params valid", "true")
        eq("conn params timeout too short", "false")
        eq("conn params interval too small", "false")
        eq("conn params timeout range", "false")
        eq("scan params valid", "true")
        eq("scan window above interval", "false")
        eq("scan window too small", "false")
    print(f"{sum(CHECKS)}/{len(CHECKS)} checks passed")
    return 0 if all(CHECKS) else 1
if __name__ == "__main__":
    sys.exit(main())
PYEOF
