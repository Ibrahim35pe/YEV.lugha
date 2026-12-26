#!/usr/bin/env python3
"""Closure batch 18 track E checks (stages 12-13 +
language/compiler remainders).

Independent references: ECDSA P-384 verified with
pure-Python curve arithmetic over reconstructed
RFC 4034 signed data, DS digest via hashlib,
Mercator scale math, BYHOUR/BYMINUTE/BYSECOND set
algebra, ISO-BMFF box bytes via struct, BLE AD
bytes, QUIC ECN/CC/pacing arithmetic. Also asserts
no new std units (118) and that operator-through-
bound error cases still refuse (no bound, dyn).
Sequential; scratch under target/check-tmp unless
TMPDIR is set (disk, not tmpfs).
"""
import hashlib, math, os, struct, subprocess, sys
import tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
YEVC = next((c for c in (ROOT/"target/release/yevc",
    ROOT.parent/"yev/target/release/yevc")
    if c.exists()), None)
CHECKS = []
def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))

# --- P-384 pure Python ---
P = 2**384 - 2**128 - 2**96 + 2**32 - 1
N = int("FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF"
        "FFFFFFFFC7634D81F4372DDF581A0DB248B0A77AE"
        "CEC196ACCC52973", 16)
B = int("B3312FA7E23EE7E4988E056BE3F82D19181D9C6E"
        "FE8141120314088F5013875AC656398D8A2ED19D"
        "2A85C8EDD3EC2AEF", 16)
G = (int("AA87CA22BE8B05378EB1C71EF320AD746E1D3B"
         "628BA79B9859F741E082542A385502F25DBF552"
         "96C3A545E3872760AB7", 16),
     int("3617DE4A96262C6F5D9E98BF9292DC29F8F41DB"
         "D289A147CE9DA3113B5F0B8C00A60B1CE1D7E819"
         "D7A431D7C90EA0E5F", 16))
A = P - 3
def padd(p, q):
    if p is None: return q
    if q is None: return p
    x1, y1 = p; x2, y2 = q
    if x1 == x2 and (y1 + y2) % P == 0: return None
    if p == q:
        m = (3*x1*x1 + A) * pow(2*y1, -1, P) % P
    else:
        m = (y2 - y1) * pow(x2 - x1, -1, P) % P
    x3 = (m*m - x1 - x2) % P
    return x3, (m*(x1 - x3) - y1) % P
def pmul(k, p):
    r = None
    while k:
        if k & 1: r = padd(r, p)
        p = padd(p, p); k >>= 1
    return r
def ecdsa384_verify(pub, msg, sig):
    r = int.from_bytes(sig[:48], "big")
    s = int.from_bytes(sig[48:], "big")
    if not (1 <= r < N and 1 <= s < N): return False
    if s > N // 2: return False
    e = int.from_bytes(hashlib.sha384(msg).digest(),
                       "big") % N
    w = pow(s, -1, N)
    pt = padd(pmul(e*w % N, G), pmul(r*w % N, pub))
    return pt is not None and pt[0] % N == r

def build_run(td, name, src):
    prog = Path(td)/(name + ".yev")
    prog.write_text(src)
    exe = str(Path(td)/name)
    r = subprocess.run([str(YEVC), "build", str(prog),
                        "-o", exe], capture_output=True,
                       text=True)
    if r.returncode:
        return None, r.stderr
    out = subprocess.run([exe], capture_output=True,
                         text=True)
    return out.stdout.strip().splitlines(), out.stderr

def main():
    check("no new std units (118)",
          len(list((ROOT/"std").glob("*.yev"))) == 118)
    if YEVC is None:
        check("yevc found", False); return 1
    parent = None if os.environ.get("TMPDIR") else str(
        ROOT/"target/check-tmp")
    if parent: Path(parent).mkdir(parents=True,
                                  exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as td:
        exe = str(Path(td)/"prog")
        r = subprocess.run([str(YEVC), "build",
            str(ROOT/"examples/closure18_stage1213.yev"),
            "-o", exe], capture_output=True, text=True)
        check("example builds", r.returncode == 0,
              r.stderr[-800:])
        if r.returncode: return 1
        out = subprocess.run([exe], capture_output=True,
            text=True).stdout.strip().splitlines()
        check("example lines >= 71", len(out) >= 71,
              repr(out))
        if len(out) < 71: return 1
        i = 0
        def eq(name, want):
            nonlocal i
            check(name, out[i] == str(want),
                  f"line {i}: {out[i]!r} != {want!r}")
            i += 1
        # Generic-bound operators: twice/flipped/
        # same/accumulate on Vec2(3,4).
        eq("bound add x", 6); eq("bound add y", 8)
        eq("bound neg x", -3)
        eq("bound eq true", "true")
        eq("bound eq false", "false")
        eq("bound compound x", 6)
        eq("bound compound y", 8)
        # QUIC.
        marks = [2, 2, 1, 3, 0, 2, 3]
        eq("ecn ect0", marks.count(2))
        eq("ecn ect1", marks.count(1))
        eq("ecn ce", marks.count(3))
        eq("ecn bogus refused", 0)
        eq("ce halve", 500); eq("ce steady", 1000)
        eq("ce backwards invalid", -1)
        eq("cc cubic small bdp", 0)
        eq("cc bbr lossy", 1)
        eq("cc bbr large bdp", 1)
        eq("hystart stay", 0); eq("hystart exit", 1)
        eq("pacing refill", 100 + 8000000//8*500//1000000)
        eq("pacing capped", 1000)
        # DNS alg 14.
        eq("p384 key ok", "true"); eq("p384 alg", 14)
        priv = int.from_bytes(bytes(range(1, 49)),
                              "big")
        pub_pt = pmul(priv, G)
        pub = pub_pt[0].to_bytes(48, "big") \
            + pub_pt[1].to_bytes(48, "big")
        eq("p384 pubkey X||Y", pub.hex())
        rdata = struct.pack(">HBB", 256, 3, 14) + pub
        acc = 0
        for j, b in enumerate(rdata):
            acc += b << 8 if j % 2 == 0 else b
        acc += (acc >> 16) & 0xFFFF
        key_tag = acc & 0xFFFF
        eq("p384 key tag", key_tag)
        signer = b"\x07example\x03com\x00"
        head = struct.pack(">HBBIIIH", 1, 14, 3, 300,
                           1700604800, 1700000000,
                           key_tag)
        rrsig_len = 18 + len(signer) + 96
        eq("p384 rrsig len", rrsig_len)
        rrsig = bytes.fromhex(out[i]); i += 1
        check("p384 rrsig head+signer",
              rrsig[:18] == head
              and rrsig[18:18+len(signer)] == signer)
        owner = b"\x03www\x07example\x03com\x00"
        canonical_rr = owner + struct.pack(
            ">HHIH", 1, 1, 300, 4) + bytes([192,0,2,1])
        check("p384 rrsig verifies (Python)",
              ecdsa384_verify(pub_pt,
                  head + signer + canonical_rr,
                  rrsig[18+len(signer):]))
        ds = bytes.fromhex(out[i]); i += 1
        digest = hashlib.sha256(signer + rdata).digest()
        check("p384 DS sha256",
              ds == struct.pack(">HBB", key_tag, 14, 2)
              + digest, ds.hex())
        eq("DS sha1 refused", 0)
        # maps.
        eq("quadkey decode x", 3)
        eq("quadkey decode y", 5)
        eq("quadkey decode zoom", 3)
        eq("quadkey bogus refused", 0)
        eq("neighbour x wraps west", 7)
        eq("neighbour x wraps east", 0)
        eq("neighbour y pole refused", -1)
        eq("neighbour y south refused", -1)
        mpp = 156543.03392 * math.cos(0) / 2**10
        eq("scale denominator",
           int(mpp * 96 / 0.0254))
        # contacts BYHOUR/BYMINUTE/BYSECOND.
        times = sorted({1704067200 + h*3600 + m*60
                        for h in (9, 17)
                        for m in (30, 0)})
        eq("byhour count", len(times))
        eq("byhour first", times[0])
        eq("byhour last", times[-1])
        eq("byhour parse over max refused", 0)
        eq("bysecond empty refused", 0)
        # video boxes + timeline index.
        eq("ftyp ok", "true"); eq("ftyp size", 16)
        eq("ftyp header", 8); eq("ftyp type", "ftyp")
        eq("mdat size0 to eof", 8 + 8)
        eq("largesize", 24); eq("largesize header", 16)
        eq("truncated box refused", "false")
        eq("timeline idx 0", 0)
        eq("timeline idx 5999", 2)
        eq("timeline idx 6000", 3)
        eq("timeline idx 9999", 6)
        eq("timeline idx past end", -1)
        # sensors.
        eq("one-shot batched invalid", "false")
        eq("one-shot bg no wake invalid", "false")
        eq("continuous batched valid", "true")
        eq("flush fifo full", 2)
        eq("flush keep batching", 1)
        eq("flush unbatched", 0)
        eq("wake bg batched", "true")
        eq("wake bg unbatched continuous", "false")
        eq("wake fg one-shot", "false")
        # Android service data + scan filter.
        sd = bytes([3+6, 22, 0xAA, 0xFE]) + b"beacon"
        eq("service data AD", sd.hex())
        eq("service data uuid", 0xFEAA)
        eq("service data body", "beacon")
        eq("scan match uuid+name", "true")
        eq("scan match service-data uuid", "true")
        eq("scan mismatch uuid", "false")
        eq("scan mismatch name", "false")
        # Error cases: operator without bound, and
        # through dyn, still refuse with E102.
        src = ('trait Ops { fn add(self: &Self,'
               ' other: &Self) -> Self; }\n'
               'struct V { x: Int }\n'
               'impl Ops for V { fn add(self: &Self,'
               ' other: &Self) -> V {'
               ' return V { x: self.x + other.x }; } }\n'
               'fn f<T>(v: &T) -> T { return v + v; }\n'
               'fn main() -> Int { return 0; }\n')
        lines, err = build_run(td, "nobound", src)
        check("no-bound operator refused E102",
              lines is None and "E102" in err, err[-300:])
        src = src.replace("fn f<T>(v: &T) -> T"
                          " { return v + v; }",
                          "fn f(v: &dyn Ops) -> Int"
                          " { let c = v + v;"
                          " return 0; }")
        lines, err = build_run(td, "dynop", src)
        check("dyn operator still refused E102",
              lines is None and "E102" in err, err[-300:])
        # Bound operator equals explicit method call.
        src = ('trait Ops { fn add(self: &Self,'
               ' other: &Self) -> Self;'
               ' fn mul(self: &Self,'
               ' other: &Self) -> Self; }\n'
               'struct V { x: Int }\n'
               'impl Ops for V {'
               ' fn add(self: &Self, other: &Self)'
               ' -> V { return V { x: self.x'
               ' + other.x }; }'
               ' fn mul(self: &Self, other: &Self)'
               ' -> V { return V { x: self.x'
               ' * other.x }; } }\n'
               'fn f<T: Ops>(v: &T) -> T'
               ' { return v + v * v; }\n'
               'fn g<T: Ops>(v: &T) -> T'
               ' { return v.add(&v.mul(v)); }\n'
               'fn main() -> Int { let v = V { x: 5 };'
               ' println(f(&v).x); println(g(&v).x);'
               ' return 0; }\n')
        lines, err = build_run(td, "boundop", src)
        check("bound op = explicit method (30)",
              lines == ["30", "30"], repr(lines) + err)
    print(f"{sum(CHECKS)}/{len(CHECKS)} checks passed")
    return 0 if all(CHECKS) else 1
if __name__ == "__main__":
    sys.exit(main())
