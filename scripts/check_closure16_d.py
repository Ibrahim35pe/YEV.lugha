#!/usr/bin/env python3
"""Closure batch 16 track D checks (stages 12-13 + audit).

Independent references: NSEC3 hash/base32hex via hashlib +
base64.b32hexencode, early-data/PSK/ECN/pacing arithmetic in
Python, tile bounds via math, EXDATE merge via set algebra,
DASH expansion expected strings, complementary filter float,
BLE AD bytes built with struct. Also asserts no new std
units (118) -- additions went into existing units only.
"""
import base64, hashlib, math, os, struct, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
YEVC = next((c for c in (ROOT/"target/release/yevc",
    ROOT.parent/"yev/target/release/yevc") if c.exists()), None)
CHECKS=[]
def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))
def main():
    check("no new std units (118)",
          len(list((ROOT/"std").glob("*.yev")))==118)
    if YEVC is None:
        check("yevc found", False); return 1
    parent = None if os.environ.get("TMPDIR") else str(
        ROOT/"target/check-tmp")
    if parent: Path(parent).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as td:
        exe = str(Path(td)/"prog")
        r = subprocess.run([str(YEVC),"build",
            str(ROOT/"examples/closure16_d.yev"),"-o",exe],
            capture_output=True,text=True)
        check("example builds", r.returncode==0, r.stderr[-500:])
        if r.returncode: return 1
        out = subprocess.run([exe],capture_output=True,
            text=True).stdout.strip().splitlines()
    check("example lines >=35", len(out)>=35, repr(out))
    if len(out)<35: return 1
    # QUIC early_data / PSK / ECN / pacing (Python reference)
    check("early_data client ext", out[0]=="002a0000")
    check("early_data ticket ext",
          out[1]==struct.pack(">HHI",42,4,16384).hex())
    check("early_data parse ticket", out[2]=="16384")
    check("early_data parse wrong form refused", out[3]=="-1")
    check("psk obfuscated age wraps",
          out[4]==str((1000+4294967000)%2**32))
    check("psk age within tolerance", out[5]=="true")
    check("psk age stale refused", out[6]=="false")
    check("ecn ack valid", out[7]=="true")
    check("ecn ack decrease refused", out[8]=="false")
    check("ecn ack sum>acked refused", out[9]=="false")
    check("pacing delay ceil",
          out[10]==str(math.ceil(1200*8_000_000/10_000_000)))
    # DNS NSEC3 (hashlib reference)
    salt=bytes([170,187])
    h=hashlib.sha1(b"\x07example\x03com\x00"+salt).digest()
    for _ in range(10): h=hashlib.sha1(h+salt).digest()
    check("nsec3 hash", out[11]==h.hex(), out[11])
    check("nsec3 base32hex owner",
          out[12]==base64.b32hexencode(h).decode().rstrip("="))
    check("nsec3param rdata",
          out[13]==(bytes([1,1])+struct.pack(">H",10)
                    +bytes([2])+salt).hex())
    check("nsec3 rdata",
          out[14]==(bytes([1,0])+struct.pack(">H",10)
                    +bytes([2])+salt+bytes([20])+h
                    +bytes([0,2,64,1])).hex())
    # maps tile pyramid / bounds / MVT
    check("tile parent/child", out[15]=="2" and out[16]=="5")
    check("tile west bound", out[17]=="-180000")
    north=math.degrees(math.atan(math.sinh(math.pi)))
    check("tile north bound milli",
          abs(int(out[18])-round(north*1000))<=1, out[18])
    check("mvt x at west edge", out[19]=="0")
    check("mvt x outside refused", out[20]=="-1")
    # contacts EXDATE/RDATE merge (set reference)
    merged=sorted({300,100,200,400}-{200})
    check("exdate/rdate merge",
          out[21]==str(len(merged)) and out[22]==str(merged[0])
          and out[23]==str(merged[2]))
    # video DASH template
    check("dash template expand",
          out[24]=="seg-v1-0007-12345.m4s$")
    check("dash unknown tag verbatim", out[25]=="$Foo$/42")
    # sensors Android ids + complementary filter
    check("android sensor type ids",
          out[26]=="4" and out[27]=="19" and out[28]=="-1")
    expect=0.98*(10.0+20.0*0.1)+0.02*13.0
    check("complementary filter",
          abs(int(out[29])-round(expect*1000))<=1, out[29])
    # Android BLE AD structures (struct reference)
    ad=(bytes([2,1,6])+bytes([5,3])
        +struct.pack("<HH",6157,6158)+bytes([4,9])+b"YEV")
    check("ble ad encode", out[30]==ad.hex(), out[30])
    check("ble ad find name", out[31]=="YEV")
    check("ble ad find uuids",
          out[32]==struct.pack("<HH",6157,6158).hex())
    check("ble ad truncated invalid", out[33]=="false")
    check("ble ad oversize refused", out[34]=="0")
    print(f"\n{sum(CHECKS)}/{len(CHECKS)} checks passed")
    return 0 if all(CHECKS) else 1
if __name__=="__main__":
    sys.exit(main())
