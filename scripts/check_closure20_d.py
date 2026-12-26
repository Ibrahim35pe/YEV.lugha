#!/usr/bin/env python3
# Closure batch 20 track D checks (stages 12-13).
# Independent Python oracles: RFC 9002 threshold
# arithmetic, RFC 4034 wildcard label rules,
# cache-lifetime arithmetic, great-circle crossing
# by 3-D plane normals (not the YEV formula),
# datetime.isocalendar, ISO-BMFF mvhd bytes via
# struct, quaternion axis-angle via math, BLE AD
# bytes via struct. Asserts no new std units
# (118). Sequential; scratch under
# target/check-tmp unless TMPDIR is set.
import datetime
import math
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = next((c for c in (ROOT / "target/release/yevc",
                         ROOT.parent / "yev/target/release/yevc")
             if c.exists()), None)
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))


def micro(x):
    return int(x * 1e6 + 0.5) if x >= 0 else -int(-x * 1e6 + 0.5)


def vec(lat, lon):
    la, lo = math.radians(lat), math.radians(lon)
    return (math.cos(la) * math.cos(lo),
            math.cos(la) * math.sin(lo), math.sin(la))


def cross(u, v):
    return (u[1] * v[2] - u[2] * v[1],
            u[2] * v[0] - u[0] * v[2],
            u[0] * v[1] - u[1] * v[0])


def intersect_micro(a, brg_a, b, brg_b):
    # Plane normal of each great circle: point x
    # tangent, tangent from bearing in local ENU.
    def normal(p, brg):
        la, lo = math.radians(p[0]), math.radians(p[1])
        east = (-math.sin(lo), math.cos(lo), 0.0)
        north = (-math.sin(la) * math.cos(lo),
                 -math.sin(la) * math.sin(lo), math.cos(la))
        t = tuple(north[i] * math.cos(math.radians(brg))
                  + east[i] * math.sin(math.radians(brg))
                  for i in range(3))
        return cross(vec(*p), t)
    x = cross(normal(a, brg_a), normal(b, brg_b))
    norm = math.sqrt(sum(c * c for c in x))
    x = tuple(c / norm for c in x)
    # Pick the crossing on the stated bearings:
    # the one nearer both start points' hemisphere.
    mid = tuple(vec(*a)[i] + vec(*b)[i] for i in range(3))
    if sum(x[i] * mid[i] for i in range(3)) < 0:
        x = tuple(-c for c in x)
    lat = math.degrees(math.asin(x[2]))
    lon = math.degrees(math.atan2(x[1], x[0]))
    return micro(lat), micro(lon)


def main():
    check("no new std units (118)",
          len(list((ROOT / "std").glob("*.yev"))) == 118)
    if YEVC is None:
        check("yevc found", False)
        return 1
    parent = os.environ.get("TMPDIR") or str(
        ROOT / "target/check-tmp")
    Path(parent).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as td:
        exe = str(Path(td) / "prog")
        r = subprocess.run(
            [str(YEVC), "build",
             str(ROOT / "examples/closure20_stage1213.yev"),
             "-o", exe], capture_output=True, text=True)
        check("example builds", r.returncode == 0,
              r.stderr[-800:])
        if r.returncode:
            return 1
        out = subprocess.run([exe], capture_output=True,
                             text=True).stdout.strip().splitlines()
        check("example lines >= 89", len(out) >= 89,
              repr(out))
        if len(out) < 89:
            return 1
        i = 0

        def eq(name, want):
            nonlocal i
            check(name, out[i] == str(want),
                  f"line {i}: {out[i]!r} != {want!r}")
            i += 1

        # QUIC: loss delay 9/8 * max(latest, smoothed).
        eq("loss delay latest wins", 100000 * 9 // 8)
        eq("loss delay smoothed wins", 100000 * 9 // 8)
        eq("loss delay invalid", -1)
        eq("packet threshold lost", 1)
        eq("time threshold not yet", 0)
        eq("time threshold at boundary", 1)
        eq("largest acked not lost", 0)
        eq("beyond largest not lost", 0)
        eq("packet lost invalid clock", -1)
        pto = 100000 + max(4 * 50000, 1000) + 25000
        eq("persistent duration", pto * 3)
        eq("persistent span equal not over", 0)
        eq("persistent span over", 1)
        eq("persistent no sample invalid", -1)
        # DNS wildcard state / owner.
        eq("wildcard expanded state", 1)
        eq("wildcard owner", "*.example.com")
        eq("exact owner state", 0)
        eq("exact owner no wildcard", 0)
        eq("labels beyond owner malformed", -1)
        eq("deep wildcard owner", "*.example.com")
        eq("root exact state", 0)
        eq("root wildcard owner", "*.")
        # Cache lifetime.
        eq("remaining ttl", 3000)
        eq("remaining ttl at expiry", 0)
        eq("remaining ttl past expiry", 0)
        eq("remaining ttl invalid", -1)
        eq("entry fresh", 0)
        eq("entry stale at expiry", 1)
        eq("entry stale at window edge", 1)
        eq("entry past window", 2)
        eq("zero ttl never fresh", 1)
        eq("prefetch at tenth", 1)
        eq("prefetch before tenth", 0)
        eq("prefetch expired is not prefetch", 0)
        eq("prefetch zero ttl", 0)
        eq("prefetch invalid", -1)
        # Maps intersection (plane-normal oracle).
        lat, lon = intersect_micro((0, 0), 90, (10, 10), 180)
        eq("crossing lat", lat)
        eq("crossing lon", lon)
        lat, lon = intersect_micro((30.0444, 31.2357), 45,
                                   (31.2001, 29.9187), 90)
        eq("cairo crossing lat", lat)
        eq("cairo crossing lon", lon)
        eq("same great circle NaN", "true")
        eq("antipode lat", micro(-30.0444))
        eq("antipode lon", micro(31.2357 - 180))
        # Contacts ISO week dates.
        for name, date in (("2021-01-01", (2021, 1, 1)),
                           ("2025-12-29", (2025, 12, 29)),
                           ("2026-12-26", (2026, 12, 26))):
            iso = datetime.date(*date).isocalendar()
            eq(f"iso {name} year", iso[0])
            eq(f"iso {name} week", iso[1])
            eq(f"iso {name} weekday", iso[2])
        eq("iso invalid date", 0)
        eq("iso weeks 2020", 53)
        eq("iso weeks 2021", 52)
        d = datetime.date.fromisocalendar(2026, 1, 1)
        eq("from iso 2026-W01-1 year", d.year)
        eq("from iso 2026-W01-1 month", d.month)
        eq("from iso 2026-W01-1 day", d.day)
        d = datetime.date.fromisocalendar(2020, 53, 5)
        eq("from iso 2020-W53-5 year", d.year)
        eq("from iso 2020-W53-5 month", d.month)
        eq("from iso 2020-W53-5 day", d.day)
        eq("from iso week 53 of 52 refused", 0)
        # Video mvhd v0/v1 (struct oracle values).
        eq("moov child count", 2)
        eq("absent parent count", -1)
        creation = struct.unpack(
            ">I", struct.pack(">I", 3782844800))[0]
        eq("mvhd0 timescale", 600)
        eq("mvhd0 duration units", 54300)
        eq("mvhd0 duration ms", 54300 * 1000 // 600)
        eq("mvhd0 creation unix", creation - 2082844800)
        eq("mvhd1 timescale", 90000)
        eq("mvhd1 duration units", 8100000)
        eq("mvhd1 duration ms", 8100000 * 1000 // 90000)
        eq("mvhd1 creation unix", creation - 2082844800)
        eq("no moov refused", 0)
        eq("truncated child refused", -1)
        # Sensors delta rotation vector.
        eq("delta z90 x", 0)
        eq("delta z90 y", 0)
        eq("delta z90 z", micro(math.pi / 2))
        eq("from delta w", micro(math.cos(math.pi / 4)))
        eq("from delta z", micro(math.sin(math.pi / 4)))
        eq("delta x180 x", micro(math.pi))
        eq("zero delta identity", micro(1.0))
        eq("invalid quat NaN", "true")
        # Android BLE UUID32 AD.
        ad = bytes([9, 5]) + struct.pack(
            "<II", 0x12345678, 0x180D)
        eq("uuid32 complete AD", ad.hex())
        eq("uuid32 incomplete AD",
           (bytes([9, 4]) + ad[2:]).hex())
        eq("uuid32 duplicate refused", 0)
        eq("uuid32 eight exceeds packet", 0)
        eq("uuid32 count", 2)
        eq("uuid32 count duplicate refused", -1)
        eq("uuid32 count wrong type refused", -1)
        eq("uuid32 count truncated refused", -1)
    print(f"{sum(CHECKS)}/{len(CHECKS)} checks passed")
    return 0 if all(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
