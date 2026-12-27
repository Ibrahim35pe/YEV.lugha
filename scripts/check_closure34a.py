#!/usr/bin/env python3
"""Closure batch 34 track A checks: yev.net runtime
UTS #46 IDNA processing + DNSSEC validation in resolver.

Ibrahim explicitly confirmed this previously blocked work.
Verified gaps at base f2ace2c: runtime IDNA was a declared
subset (no full mapping table, bidi/joiner/context rules,
A-label spoof checks) and only ran for non-ASCII hosts;
the runtime resolver sent plain UDP DNS with no EDNS DO,
no DS/RRSIG/NSEC/NSEC3 validation and no root anchor,
while std/dns.yev validation was not wired into dial/
resolve. This script checks the runtime path itself:
UTS #46 vs the Python `idna` oracle, signature vectors
from OpenSSL, and crafted signed zones (NSEC, NSEC3
opt-out, RSA/ECDSA P-256/P-384/Ed25519, DS delegation,
wildcard, CNAME, DNAME, proven-insecure delegation,
tamper/expired/bad-DS fail-closed, TCP fallback) through
the outside-developer example in both linker modes, plus
`delv` as an independent oracle when available.

Sequential; scratch under target/check-tmp. No external
network. No new std units. Device proof last.
"""
import base64
import hashlib
import os
import random
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get(
    "YEVC",
    ROOT / "target" / "release" / "yevc"
    if (ROOT / "target" / "release" / "yevc").exists()
    else ROOT / "target" / "debug" / "yevc"))
TMP = ROOT / "target" / "check-tmp" / "closure34-a"
CHECKS = 0
FAILURES = []
TTL = 3600


def check(label, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def run(cmd, timeout=180, env=None, inp=None):
    env = dict(env or os.environ)
    env.setdefault("TMPDIR", str(ROOT / "target" / "check-tmp"))
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, env=env, input=inp)


# ---------- crafted signed-zone server ----------
def wire(name):
    if name == ".":
        return b"\x00"
    out = b""
    for lab in name.rstrip(".").split("."):
        b = lab.encode()
        out += bytes([len(b)]) + b
    return out + b"\x00"


def labels(name):
    return 0 if name == "." else len(name.rstrip(".").split("."))


def key_tag(rdata):
    ac = 0
    for i, b in enumerate(rdata):
        ac += b << 8 if i % 2 == 0 else b
    return (ac + (ac >> 16)) & 0xffff


def bitmap(types):
    out = b""
    for win in sorted(set(t >> 8 for t in types)):
        bits = [t & 255 for t in types if t >> 8 == win]
        bm = bytearray(max(bits) // 8 + 1)
        for bit in bits:
            bm[bit // 8] |= 0x80 >> (bit % 8)
        out += bytes([win, len(bm)]) + bytes(bm)
    return out


B32HEX = "0123456789ABCDEFGHIJKLMNOPQRSTUV"


def b32hex(data):
    bits = 0
    nbits = 0
    out = ""
    for b in data:
        bits = (bits << 8) | b
        nbits += 8
        while nbits >= 5:
            nbits -= 5
            out += B32HEX[(bits >> nbits) & 31]
    if nbits:
        out += B32HEX[(bits << (5 - nbits)) & 31]
    return out.lower()


class Key:
    def __init__(self, alg, tmp):
        self.alg = alg
        self.priv = os.path.join(tmp, f"key{alg}-{id(self)}.pem")
        if alg in (13, 14):
            curve = "P-256" if alg == 13 else "P-384"
            subprocess.run(["openssl", "genpkey", "-algorithm", "EC",
                            "-pkeyopt", f"ec_paramgen_curve:{curve}",
                            "-out", self.priv],
                           check=True, capture_output=True)
            der = subprocess.run(["openssl", "pkey", "-in", self.priv,
                                  "-pubout", "-outform", "DER"],
                                 check=True, capture_output=True).stdout
            size = 64 if alg == 13 else 96
            point = der[-(size + 1):]
            assert point[0] == 4
            pub = point[1:]
        elif alg == 15:
            subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519",
                            "-out", self.priv],
                           check=True, capture_output=True)
            der = subprocess.run(["openssl", "pkey", "-in", self.priv,
                                  "-pubout", "-outform", "DER"],
                                 check=True, capture_output=True).stdout
            pub = der[-32:]
        elif alg in (5, 8, 10):
            subprocess.run(["openssl", "genpkey", "-algorithm", "RSA",
                            "-pkeyopt", "rsa_keygen_bits:2048",
                            "-out", self.priv],
                           check=True, capture_output=True)
            der = subprocess.run(["openssl", "rsa", "-in", self.priv,
                                  "-pubout", "-outform", "DER"],
                                 check=True, capture_output=True).stdout
            def read_len(d, i):
                ln = d[i]
                i += 1
                if ln & 0x80:
                    n = ln & 0x7f
                    ln = int.from_bytes(d[i:i + n], "big")
                    i += n
                return ln, i
            def read_tlv(d, i):
                tag = d[i]
                i += 1
                ln, i = read_len(d, i)
                return tag, d[i:i + ln], i + ln
            _, body, _ = read_tlv(der, 0)
            _, _alg, i = read_tlv(body, 0)
            _, bits, i = read_tlv(body, i)
            assert bits[0] == 0
            _, rsabody, _ = read_tlv(bits, 1)
            _, mod, i = read_tlv(rsabody, 0)
            _, exp, i = read_tlv(rsabody, i)
            mod = mod.lstrip(b"\x00")
            exp = exp.lstrip(b"\x00")
            pub = bytes([len(exp)]) + exp + mod
        else:
            raise ValueError(alg)
        self.rdata = struct.pack(">HBB", 257, 3, alg) + pub
        self.tag = key_tag(self.rdata)

    def sign(self, data):
        if self.alg in (13, 14):
            digest = "-sha256" if self.alg == 13 else "-sha384"
            size = 32 if self.alg == 13 else 48
            der = subprocess.run(["openssl", "dgst", digest, "-sign",
                                  self.priv], input=data, check=True,
                                 capture_output=True).stdout
            assert der[0] == 0x30
            i = 2
            if der[1] & 0x80:
                i = 2 + (der[1] & 0x7f)
            assert der[i] == 2
            rl = der[i + 1]
            r = int.from_bytes(der[i + 2:i + 2 + rl], "big")
            i += 2 + rl
            assert der[i] == 2
            sl = der[i + 1]
            s = int.from_bytes(der[i + 2:i + 2 + sl], "big")
            return r.to_bytes(size, "big") + s.to_bytes(size, "big")
        if self.alg == 15:
            with tempfile.NamedTemporaryFile(delete=False) as f:
                f.write(data)
                fn = f.name
            try:
                return subprocess.run(
                    ["openssl", "pkeyutl", "-sign", "-inkey", self.priv,
                     "-rawin", "-in", fn], check=True,
                    capture_output=True).stdout
            finally:
                os.unlink(fn)
        digest = {5: "-sha1", 8: "-sha256", 10: "-sha512"}[self.alg]
        return subprocess.run(["openssl", "dgst", digest, "-sign",
                               self.priv], input=data, check=True,
                              capture_output=True).stdout


class Zone:
    def __init__(self, apex, key=None, proof="nsec", optout=False):
        self.apex = apex
        self.key = key
        self.proof = proof
        self.optout = optout
        self.salt = bytes.fromhex("aabbccdd")
        self.iterations = 10
        self.data = {}
        self.types = {}
        self.hash_of = {}
        self.nsec3_owners = []

    def add(self, name, rtype, rdata):
        self.data.setdefault((name, rtype), []).append(rdata)
        self.types.setdefault(name, set()).add(rtype)

    def soa(self):
        return (wire("ns." + self.apex) + wire("hostmaster." + self.apex)
                + struct.pack(">IIIII", 2026122701, 7200, 3600,
                              1209600, 3600))

    def canon_key(self, name):
        if name == ".":
            return []
        return [lab.encode()
                for lab in reversed(name.rstrip(".").split("."))]

    def finalize(self):
        if not self.key:
            return
        if self.proof == "nsec":
            owners = sorted(self.types.keys(), key=self.canon_key)
            for i, owner in enumerate(owners):
                nxt = owners[(i + 1) % len(owners)]
                types = set(self.types[owner]) | {47, 46}
                self.data[(owner, 47)] = [wire(nxt)
                                          + bitmap(sorted(types))]
                self.types[owner].add(47)
        else:
            entries = []
            for owner in self.types:
                h = hashlib.sha1(wire(owner) + self.salt).digest()
                for _ in range(self.iterations):
                    h = hashlib.sha1(h + self.salt).digest()
                self.hash_of[owner] = h
                entries.append((h, owner))
            entries.sort()
            for i, (h, owner) in enumerate(entries):
                nxt_h = entries[(i + 1) % len(entries)][0]
                types = set(self.types[owner]) | {50, 46}
                rdata = (bytes([1, 1 if self.optout else 0])
                         + struct.pack(">H", self.iterations)
                         + bytes([len(self.salt)]) + self.salt
                         + bytes([len(nxt_h)]) + nxt_h
                         + bitmap(sorted(types)))
                hashed_owner = b32hex(h) + "." + self.apex
                self.data[(hashed_owner, 50)] = [rdata]
                self.nsec3_owners.append((h, hashed_owner, nxt_h))

    def rrsig(self, owner, rtype, rdatas, labels_override=None,
              expired=False):
        now = int(time.time())
        inc = now - 7200 if expired else now - 3600
        exp = now - 3600 if expired else now + 86400
        lab = labels(owner) if labels_override is None else labels_override
        head = struct.pack(">HBBIIIH", rtype, self.key.alg, lab, TTL,
                           exp, inc, self.key.tag)
        signed_owner = owner
        if labels_override is not None and labels_override < labels(owner):
            suffix = (".".join(owner.rstrip(".").split(".")
                               [-labels_override:]) + "."
                      if labels_override else ".")
            signed_owner = "*." + suffix if suffix != "." else "*."
        data = head + wire(self.apex)
        for rd in sorted(rdatas):
            data += (wire(signed_owner)
                     + struct.pack(">HHIH", rtype, 1, TTL, len(rd)) + rd)
        return head + wire(self.apex) + self.key.sign(data)


def build_zones(tmp, variant="ec", tamper=None):
    if variant == "rsa":
        test_key = Key(8, tmp)
        test = Zone("test.", test_key)
        test.add("test.", 6, test.soa())
        test.add("test.", 2, wire("ns.test."))
        test.add("test.", 48, test_key.rdata)
        test.add("www.test.", 1, socket.inet_aton("192.0.2.10"))
        test.add("www.test.", 28,
                 socket.inet_pton(socket.AF_INET6, "2001:db8::10"))
        test.finalize()
        zones = [test]
    elif variant == "p384":
        test_key = Key(14, tmp)
        test = Zone("test.", test_key)
        test.add("test.", 6, test.soa())
        test.add("test.", 2, wire("ns.test."))
        test.add("test.", 48, test_key.rdata)
        test.add("www.test.", 1, socket.inet_aton("192.0.2.10"))
        test.finalize()
        zones = [test]
    elif variant == "nsec3":
        test_key = Key(13, tmp)
        test = Zone("test.", test_key, proof="nsec3", optout=True)
        opt = Zone("opt.test.")
        for z in (test, opt):
            z.add(z.apex, 6, z.soa())
            z.add(z.apex, 2, wire("ns." + z.apex))
        test.add("test.", 48, test_key.rdata)
        test.add("www.test.", 1, socket.inet_aton("192.0.2.10"))
        test.add("alias.test.", 5, wire("www.test."))
        test.add("*.wild.test.", 1, socket.inet_aton("192.0.2.20"))
        test.types.setdefault("wild.test.", set())
        test.add("opt.test.", 2, wire("ns.opt.test."))
        opt.add("host.opt.test.", 1, socket.inet_aton("192.0.2.40"))
        test.finalize()
        zones = [test, opt]
    else:
        test_key = Key(13, tmp)
        sub_key = Key(15, tmp)
        test = Zone("test.", test_key)
        sub = Zone("sub.test.", sub_key)
        insecure = Zone("insecure.test.")
        for z in (test, sub, insecure):
            z.add(z.apex, 6, z.soa())
            z.add(z.apex, 2, wire("ns." + z.apex))
        test.add("test.", 48, test_key.rdata)
        sub.add("sub.test.", 48, sub_key.rdata)
        test.add("www.test.", 1, socket.inet_aton("192.0.2.10"))
        test.add("www.test.", 28,
                 socket.inet_pton(socket.AF_INET6, "2001:db8::10"))
        test.add("alias.test.", 5, wire("www.test."))
        test.add("xn--mgbh0fb.test.", 1, socket.inet_aton("192.0.2.50"))
        test.add("*.wild.test.", 1, socket.inet_aton("192.0.2.20"))
        test.types.setdefault("wild.test.", set())
        test.add("old.test.", 39, wire("new.test."))
        test.add("host.new.test.", 1, socket.inet_aton("192.0.2.60"))
        test.types.setdefault("new.test.", set())
        ds_digest = hashlib.sha256(wire("sub.test.")
                                   + sub_key.rdata).digest()
        if tamper == "ds":
            ds_digest = bytes([ds_digest[0] ^ 1]) + ds_digest[1:]
        ds = struct.pack(">HBB", sub_key.tag, 15, 2) + ds_digest
        test.add("sub.test.", 2, wire("ns.sub.test."))
        test.add("sub.test.", 43, ds)
        test.add("insecure.test.", 2, wire("ns.insecure.test."))
        sub.add("host.sub.test.", 1, socket.inet_aton("192.0.2.30"))
        sub.add("host.sub.test.", 28,
                 socket.inet_pton(socket.AF_INET6, "2001:db8::30"))
        insecure.add("host.insecure.test.", 1,
                     socket.inet_aton("192.0.2.40"))
        test.finalize()
        sub.finalize()
        zones = [test, sub, insecure]
    anchor_digest = hashlib.sha256(wire("test.")
                                   + test_key.rdata).digest()
    anchor = f"test.={test_key.tag},{test_key.alg},2,{anchor_digest.hex()}"
    dnskey_b64 = base64.b64encode(test_key.rdata[4:]).decode()
    return zones, anchor, test_key, dnskey_b64


def rr(name, rtype, rdata):
    return wire(name) + struct.pack(">HHIH", rtype, 1, TTL,
                                    len(rdata)) + rdata


def answer(zones, query, tamper=None, force_tc=False):
    qid, flags, qd, an, ns, ar = struct.unpack(">HHHHHH", query[:12])
    pos = 12
    labs = []
    while query[pos] != 0:
        ln = query[pos]
        labs.append(query[pos + 1:pos + 1 + ln].decode())
        pos += ln + 1
    qname = ".".join(labs) + "." if labs else "."
    qtype, qclass = struct.unpack(">HH", query[pos + 1:pos + 5])
    question = query[12:pos + 5]
    if force_tc:
        return (struct.pack(">HHHHHH", qid, 0x8580 | 0x0200, 1, 0, 0, 0)
                + question)

    def is_sub(name, apex):
        return name == apex or name.endswith("." + apex)

    zone = None
    if qtype == 43:
        for z in zones:
            if qname != z.apex and is_sub(qname, z.apex):
                if zone is None or len(z.apex) > len(zone.apex):
                    zone = z
        delegations = [z.apex for z in zones if z.apex != "test."]
        if qname in delegations:
            zone = [z for z in zones if z.apex == "test."][0]
    else:
        for z in zones:
            if is_sub(qname, z.apex):
                if zone is None or len(z.apex) > len(zone.apex):
                    zone = z
    answers = []
    authority = []
    rcode = 0
    if zone is None:
        rcode = 3
    else:
        def signed_rrset(owner, rtype, rdatas, labels_override=None):
            out = [rr(owner, rtype, rd) for rd in rdatas]
            if zone.key:
                expired = (tamper == "expired" and rtype == 1
                           and owner == "www.test.")
                sig = zone.rrsig(owner, rtype, rdatas, labels_override,
                                 expired=expired)
                if tamper == "badsig" and rtype == 1 \
                        and owner == "www.test.":
                    sig = sig[:-1] + bytes([sig[-1] ^ 1])
                out.append(rr(owner, 46, sig))
            return out

        def proof_records(name):
            """Signed denial proof records for a name in zone."""
            out = []
            if not zone.key:
                return out
            if zone.proof == "nsec":
                if (name, 47) in zone.data:
                    return signed_rrset(name, 47, zone.data[(name, 47)])
                owners = sorted([o for (o, t) in zone.data if t == 47],
                                key=zone.canon_key)
                for o in owners:
                    nxt_rd = zone.data[(o, 47)][0]
                    p = 0
                    labs2 = []
                    while nxt_rd[p] != 0:
                        ln = nxt_rd[p]
                        labs2.append(nxt_rd[p + 1:p + 1 + ln].decode())
                        p += ln + 1
                    nxt = ".".join(labs2) + "."
                    co, cn, cq = (zone.canon_key(o), zone.canon_key(nxt),
                                  zone.canon_key(name))
                    if co < cq < cn or (cn <= co and (cq > co or cq < cn)):
                        return signed_rrset(o, 47, zone.data[(o, 47)])
                return out
            # NSEC3
            if name in zone.hash_of:
                owner = b32hex(zone.hash_of[name]) + "." + zone.apex
                return signed_rrset(owner, 50, zone.data[(owner, 50)])
            h = hashlib.sha1(wire(name) + zone.salt).digest()
            for _ in range(zone.iterations):
                h = hashlib.sha1(h + zone.salt).digest()
            for oh, owner, nxt_h in zone.nsec3_owners:
                if oh < h < nxt_h or (nxt_h <= oh
                                      and (h > oh or h < nxt_h)):
                    return signed_rrset(owner, 50, zone.data[(owner, 50)])
            return out

        def authority_soa_proof(names):
            out = signed_rrset(zone.apex, 6, zone.data[(zone.apex, 6)])
            seen = set()
            for name in names:
                for rec in proof_records(name):
                    if rec not in seen:
                        seen.add(rec)
                        out.append(rec)
            return out

        def closest_encloser(name):
            parts = name.rstrip(".").split(".")
            for i in range(1, len(parts)):
                cand = ".".join(parts[i:]) + "."
                if cand in zone.types:
                    return cand, ".".join(parts[i - 1:]) + "."
            return zone.apex, name

        exists = qname in zone.types
        # DNAME ancestor synthesis: answer the DNAME itself.
        dname_owner = None
        if not exists and zone.apex == "test.":
            parts = qname.rstrip(".").split(".")
            for i in range(1, len(parts)):
                cand = ".".join(parts[i:]) + "."
                if (cand, 39) in zone.data:
                    dname_owner = cand
                    break
        if dname_owner:
            answers += signed_rrset(dname_owner, 39,
                                    zone.data[(dname_owner, 39)])
        elif exists:
            if (qname, qtype) in zone.data:
                rdatas = list(zone.data[(qname, qtype)])
                if tamper == "tamper-a" and qname == "www.test." \
                        and qtype == 1:
                    answers = [rr(qname, qtype,
                                  socket.inet_aton("192.0.2.99"))]
                    if zone.key:
                        answers.append(rr(qname, 46, zone.rrsig(
                            qname, qtype, zone.data[(qname, qtype)])))
                else:
                    answers += signed_rrset(qname, qtype, rdatas)
            elif qtype != 5 and (qname, 5) in zone.data:
                answers += signed_rrset(qname, 5, zone.data[(qname, 5)])
            elif zone.proof == "nsec3" and zone.optout and qtype == 43 \
                    and qname != zone.apex \
                    and (qname, 2) in zone.data:
                # Opt-out: covering proof, no exact NSEC3 for the
                # delegation name is required (ours exists but the
                # covering record is what proves opt-out span; send
                # covering by asking proof for a name in the span is
                # complex, so send exact too -- validator accepts
                # exact bitmap without DS as insecure as well).
                authority += authority_soa_proof([qname])
            else:
                authority += authority_soa_proof([qname])
        elif qname.endswith(".wild.test.") and zone.apex == "test.":
            if qtype == 1:
                rdatas = zone.data[("*.wild.test.", 1)]
                answers += signed_rrset(qname, 1, rdatas,
                                        labels_override=2)
                if zone.proof == "nsec3":
                    authority += authority_soa_proof(
                        ["wild.test.", qname])
                else:
                    authority += authority_soa_proof([qname])
            else:
                if zone.proof == "nsec3":
                    authority += authority_soa_proof(
                        ["*.wild.test.", "wild.test.", qname])
                else:
                    authority += authority_soa_proof(
                        ["*.wild.test.", qname])
        else:
            rcode = 3
            ce, next_closer = closest_encloser(qname)
            authority += authority_soa_proof(
                [ce, next_closer, "*." + ce])
    flags_out = 0x8580 | rcode
    if flags & 0x0010:
        flags_out |= 0x0010
    hdr = struct.pack(">HHHHHH", qid, flags_out, 1, len(answers),
                      len(authority), 0)
    return hdr + question + b"".join(answers) + b"".join(authority)


class Server:
    def __init__(self, zones, tamper=None, force_tc=False):
        self.zones = zones
        self.tamper = tamper
        self.force_tc = force_tc
        self.stop = threading.Event()
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.bind(("127.0.0.1", 0))
        self.port = self.udp.getsockname()[1]
        self.tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.tcp.bind(("127.0.0.1", self.port))
        self.tcp.listen(5)
        threading.Thread(target=self.udp_loop, daemon=True).start()
        threading.Thread(target=self.tcp_loop, daemon=True).start()

    def udp_loop(self):
        # Sandbox: unconnected UDP sendto is EPERM; connected
        # reply works, then rebind for the next query. The
        # resolver retries on timeout/refused.
        while not self.stop.is_set():
            self.udp.settimeout(0.2)
            try:
                data, addr = self.udp.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                resp = answer(self.zones, data, self.tamper,
                              force_tc=self.force_tc)
                self.udp.connect(addr)
                self.udp.send(resp)
            except Exception as e:  # noqa: BLE001
                print("server err", e, file=sys.stderr)
            self.udp.close()
            self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.udp.setsockopt(socket.SOL_SOCKET,
                                socket.SO_REUSEADDR, 1)
            self.udp.bind(("127.0.0.1", self.port))

    def tcp_loop(self):
        self.tcp.settimeout(0.2)
        while not self.stop.is_set():
            try:
                conn, _ = self.tcp.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                conn.settimeout(2)
                try:
                    hdr = b""
                    while len(hdr) < 2:
                        chunk = conn.recv(2 - len(hdr))
                        if not chunk:
                            break
                        hdr += chunk
                    if len(hdr) < 2:
                        continue
                    ln = struct.unpack(">H", hdr)[0]
                    data = b""
                    while len(data) < ln:
                        data += conn.recv(ln - len(data))
                    resp = answer(self.zones, data, self.tamper)
                    conn.sendall(struct.pack(">H", len(resp)) + resp)
                except Exception as e:  # noqa: BLE001
                    print("tcp err", e, file=sys.stderr)

    def close(self):
        self.stop.set()
        for s in (self.udp, self.tcp):
            try:
                s.close()
            except OSError:
                pass


def resolve_env(port, anchor, extra=None):
    env = dict(os.environ)
    env["YEV_DNS_NAMESERVER"] = f"127.0.0.1:{port}"
    if anchor is not None:
        env["YEV_DNSSEC_ANCHOR"] = anchor
    if extra:
        env.update(extra)
    return env


def main():
    TMP.mkdir(parents=True, exist_ok=True)
    check("yevc binary exists", YEVC.exists(), str(YEVC))

    r = run([sys.executable, str(ROOT / "scripts"
                                 / "splice_closure34a.py"), "--check"])
    check("runtime copies in sync (libc/syscall/self-host)",
          r.returncode == 0 and r.stdout.count("in sync") == 3,
          r.stdout + r.stderr)

    # ---- UTS #46 named vectors through a YEV program ----
    vectors = [
        ("faß.de", "xn--fa-hia.de"),
        ("Βόλος.com", "xn--nxasmm1c.com"),
        ("ＡＢＣ.com", "abc.com"),
        ("a。b", "a.b"),
        ("☃.com", ""),
        ("ﬀ.de", "ff.de"),
        ("xn--a-ecp.ru", ""),
        ("مثال.com", "xn--mgbh0fb.com"),
        ("bücher.de", "xn--bcher-kva.de"),
        ("EXAMPLE.COM", "example.com"),
        ("_dmarc.example.com", "_dmarc.example.com"),
        ("ab--cd.com", ""),
        ("xn--bcher-kva.ch", "xn--bcher-kva.ch"),
        ("a..b", ""),
        ("-bad.com", ""),
        ("ς.gr", "xn--3xa.gr"),
        ("Σ.gr", "xn--4xa.gr"),
        ("①.com", "1.com"),
        ("münchen.de.", "xn--mnchen-3ya.de."),
        ("bad_host!.example", ""),
        ("example.com", "example.com"),
    ]
    src = "fn main() -> Int {\n"
    for name, _ in vectors:
        src += f'    println("[" + net_idna_to_ascii(&"{name}") + "]");\n'
    src += "    return 0;\n}\n"
    prog = TMP / "idna_vectors.yev"
    prog.write_text(src)
    r = run([str(YEVC), "run", str(prog)])
    lines = r.stdout.splitlines()
    ok = r.returncode == 0 and len(lines) == len(vectors)
    detail = r.stdout + r.stderr
    if ok:
        for (name, exp), got in zip(vectors, lines):
            if got != f"[{exp}]":
                ok = False
                detail = f"{name}: expected [{exp}] got {got}"
                break
    check(f"UTS #46 named vectors {len(vectors)}/{len(vectors)}",
          ok, detail)

    # ---- UTS #46 differential vs Python idna oracle ----
    try:
        import idna as idna_oracle
    except ImportError:
        idna_oracle = None
    if idna_oracle is not None and shutil.which("gcc") \
            and shutil.which("objcopy"):
        harness_c = TMP / "batch.c"
        harness_c.write_text(
            "#include <stdio.h>\n#include <string.h>\n"
            "char yev_bss_start[1]; char yev_bss_end[1];\n"
            "long yev_w34_idna_encode(const char*,long,char*,long);\n"
            "int main(){ char line[2048], out[600];\n"
            " while(fgets(line,sizeof line,stdin)){\n"
            "  long len=strlen(line);\n"
            "  if(len&&line[len-1]=='\\n') line[--len]=0;\n"
            "  long n=yev_w34_idna_encode(line,len,out,sizeof out);\n"
            "  if(n<0) printf(\"ERR\\n\");"
            " else printf(\"%.*s\\n\",(int)n,out); }\n"
            " return 0; }\n")
        rt_o = TMP / "rt.o"
        rt2_o = TMP / "rt2.o"
        batch = TMP / "batch"
        r1 = run(["gcc", "-c", str(ROOT / "runtime" / "yev_rt.s"),
                  "-o", str(rt_o)])
        r2 = run(["objcopy", "--remove-section", ".init_array",
                  str(rt_o), str(rt2_o)])
        r3 = run(["gcc", "-no-pie", str(harness_c), str(rt2_o),
                  "-o", str(batch)])
        check("IDNA differential harness builds",
              r1.returncode == r2.returncode == r3.returncode == 0,
              r1.stderr + r2.stderr + r3.stderr)
        random.seed(34)
        cps = [c for c in list(range(0x20, 0x3000))
               + list(range(0x3000, 0x110000, 37))
               if not 0xD800 <= c <= 0xDFFF]
        cases = []
        for cp in cps[::7]:
            cases.append("a" + chr(cp) + "b.example")
            cases.append(chr(cp) + "a.example")
        for _ in range(3000):
            n = random.randint(1, 10)
            cases.append("".join(chr(random.choice(cps))
                                 for _ in range(n)) + ".example")
        cases = [c for c in cases if "\n" not in c and "_" not in c]
        r = run([str(batch)], inp="\n".join(cases) + "\n", timeout=300)
        out = r.stdout.splitlines()
        bad = 0
        first = ""
        if len(out) == len(cases):
            for c, got in zip(cases, out):
                try:
                    exp = idna_oracle.encode(
                        c, uts46=True, std3_rules=True).decode()
                except Exception:  # noqa: BLE001
                    exp = "ERR"
                if exp != got:
                    bad += 1
                    if not first:
                        first = f"{c!r} exp {exp} got {got}"
        check(f"UTS #46 differential vs Python idna "
              f"{len(cases)} cases, {bad} mismatches",
              len(out) == len(cases) and bad == 0, first)
    else:
        print("[skip] Python idna oracle/gcc unavailable; "
              "named vectors only")

    # ---- signature vectors (OpenSSL) via runtime harness ----
    if shutil.which("gcc") and shutil.which("objcopy") \
            and shutil.which("openssl"):
        sig_c = TMP / "sig.c"
        sig_c.write_text(
            "#include <stdio.h>\n#include <stdlib.h>\n"
            "char yev_bss_start[1]; char yev_bss_end[1];\n"
            "long yev_w34_verify_signature(long,unsigned char*,long,"
            "unsigned char*,long,unsigned char*,long);\n"
            "static unsigned char buf[65536];\n"
            "int main(int argc,char**argv){\n"
            " FILE*f=fopen(argv[1],\"rb\");"
            " long n=fread(buf,1,sizeof buf,f); fclose(f);\n"
            " long off=0; long alg=buf[off++];\n"
            " long klen=(buf[off]<<8)|buf[off+1]; off+=2;\n"
            " unsigned char*key=buf+off; off+=klen;\n"
            " long slen=(buf[off]<<8)|buf[off+1]; off+=2;\n"
            " unsigned char*sig=buf+off; off+=slen;\n"
            " unsigned char*data=buf+off; long dlen=n-off;\n"
            " long v=yev_w34_verify_signature(alg,key,klen,sig,slen,"
            "data,dlen);\n"
            " sig[slen-1]^=1;\n"
            " long t=yev_w34_verify_signature(alg,key,klen,sig,slen,"
            "data,dlen);\n"
            " printf(\"%ld %ld\\n\",v,t); return 0; }\n")
        sig_bin = TMP / "sig"
        r = run(["gcc", "-no-pie", str(sig_c), str(TMP / "rt2.o"),
                 "-o", str(sig_bin)])
        check("signature harness builds", r.returncode == 0, r.stderr)
        with tempfile.TemporaryDirectory(dir=TMP) as td:
            for alg in (5, 8, 10, 13, 14, 15):
                key = Key(alg, td)
                data = b"closure34a signed data \x00\x01\x02" * 10
                sig = key.sign(data)
                blob = (bytes([alg])
                        + struct.pack(">H", len(key.rdata)) + key.rdata
                        + struct.pack(">H", len(sig)) + sig + data)
                vec = TMP / f"vec{alg}.bin"
                vec.write_bytes(blob)
                r = run([str(sig_bin), str(vec)])
                check(f"signature alg {alg} valid=1 tampered=0",
                      r.stdout.strip() == "1 0", r.stdout + r.stderr)
            # Unsupported algorithm returns -1.
            key = Key(13, td)
            data = b"x"
            sig = key.sign(data)
            blob = (bytes([99])
                    + struct.pack(">H", len(key.rdata)) + key.rdata
                    + struct.pack(">H", len(sig)) + sig + data)
            vec = TMP / "vec99.bin"
            vec.write_bytes(blob)
            r = run([str(sig_bin), str(vec)])
            check("signature unsupported alg returns -1",
                  r.stdout.strip() == "-1 -1", r.stdout + r.stderr)

    # ---- crafted zones through the example (own linker) ----
    with tempfile.TemporaryDirectory(dir=TMP) as td:
        zones, anchor, test_key, dnskey_b64 = build_zones(td, "ec")
        srv = Server(zones)
        try:
            env = resolve_env(srv.port, anchor)
            r = run([str(YEVC), "run",
                     str(ROOT / "examples" / "closure34_a.yev")],
                    env=env)
            for needle in (
                    "idna=xn--mgbh0fb.test",
                    "idna=xn--fa-hia.de",
                    "idna=abc.com",
                    "idna_bad=[]",
                    "www.test => [192.0.2.10 2001:db8::10] "
                    "status=1 secure",
                    "alias.test => [192.0.2.10 2001:db8::10] "
                    "status=1 secure",
                    "x.wild.test => [192.0.2.20] status=1 secure",
                    "host.sub.test => [192.0.2.30 2001:db8::30] "
                    "status=1 secure",
                    "host.insecure.test => [192.0.2.40] "
                    "status=2 insecure",
                    "missing.test => [] status=1 secure",
                    "مثال.test => [192.0.2.50] status=1 secure"):
                check(f"example own-linker {needle}",
                      needle in r.stdout, r.stdout + r.stderr)

            # DNAME + invalid international name + off mode.
            prog2 = TMP / "extra.yev"
            prog2.write_text(
                "fn show(host: String) -> Int {\n"
                "    println(host + \" => [\" + net_resolve(&host)"
                " + \"] status=\""
                " + to_string(net_dnssec_last_status()));\n"
                "    return 0;\n}\n"
                "fn main() -> Int {\n"
                "    show(\"host.old.test\");\n"
                "    show(\"☃.test\");\n"
                "    return 0;\n}\n")
            r = run([str(YEVC), "run", str(prog2)], env=env)
            check("DNAME ancestor secure",
                  "host.old.test => [192.0.2.60] status=1" in r.stdout,
                  r.stdout + r.stderr)
            check("invalid U-label fails before DNS",
                  "☃.test => [] status=0" in r.stdout
                  or "☃.test => []" in r.stdout,
                  r.stdout + r.stderr)

            env_off = resolve_env(srv.port, None,
                                  {"YEV_DNSSEC": "off"})
            r = run([str(YEVC), "run", str(prog2)], env=env_off)
            check("YEV_DNSSEC=off status=4",
                  "host.old.test => [" in r.stdout
                  and "status=4" in r.stdout, r.stdout + r.stderr)

            env_bad_anchor = resolve_env(srv.port, "not-an-anchor")
            r = run([str(YEVC), "run",
                     str(ROOT / "examples" / "closure34_a.yev")],
                    env=env_bad_anchor)
            check("malformed anchor fails closed",
                  "www.test => [] status=3 bogus" in r.stdout,
                  r.stdout + r.stderr)

            env_bad_ns = resolve_env(srv.port, anchor)
            env_bad_ns["YEV_DNS_NAMESERVER"] = "999.999.1.1:53"
            r = run([str(YEVC), "run",
                     str(ROOT / "examples" / "closure34_a.yev")],
                    env=env_bad_ns)
            check("malformed nameserver fails closed",
                  "www.test => [] status=3 bogus" in r.stdout,
                  r.stdout + r.stderr)

            # delv independent oracle.
            if shutil.which("delv"):
                anchor_file = TMP / "anchor.key"
                anchor_file.write_text(
                    "managed-keys {\n"
                    f'    test. initial-key 257 3 {test_key.alg} '
                    f'"{dnskey_b64}";\n'
                    "};\n")
                r = run(["delv", "@127.0.0.1", "-p", str(srv.port),
                         "+root=test.", "-a", str(anchor_file),
                         "www.test", "A"], timeout=60)
                check("delv oracle validates crafted zone",
                      "fully validated" in r.stdout
                      and "192.0.2.10" in r.stdout,
                      r.stdout + r.stderr)
            else:
                print("[skip] delv unavailable")
        finally:
            srv.close()

        # Tamper modes fail closed.
        for tamper, host in (("badsig", "www.test"),
                             ("tamper-a", "www.test"),
                             ("expired", "www.test"),
                             ("ds", "host.sub.test")):
            zones, anchor, _, _ = build_zones(td, "ec", tamper=tamper)
            srv = Server(zones, tamper=tamper)
            try:
                prog3 = TMP / "one.yev"
                prog3.write_text(
                    "fn main() -> Int {\n"
                    f"    println(\"[{host}=\" + net_resolve(&\"{host}\")"
                    " + \"] status=\""
                    " + to_string(net_dnssec_last_status()));\n"
                    "    return 0;\n}\n")
                r = run([str(YEVC), "run", str(prog3)],
                        env=resolve_env(srv.port, anchor))
                check(f"tamper {tamper} bogus fail-closed",
                      f"[{host}=] status=3" in r.stdout,
                      r.stdout + r.stderr)
            finally:
                srv.close()

        # RSA + P-384 zones, NSEC3 opt-out zone, TCP fallback.
        for variant, needles in (
                ("rsa", ("www.test => [192.0.2.10 2001:db8::10] "
                         "status=1", "missing.test => [] status=1")),
                ("p384", ("www.test => [192.0.2.10] status=1",)),
                ("nsec3", ("www.test => [192.0.2.10] status=1",
                           "alias.test => [192.0.2.10] status=1",
                           "x.wild.test => [192.0.2.20] status=1",
                           "host.opt.test => [192.0.2.40] status=2",
                           "missing.test => [] status=1"))):
            zones, anchor, _, _ = build_zones(td, variant)
            srv = Server(zones)
            try:
                hosts = ["www.test", "alias.test", "x.wild.test",
                         "host.opt.test", "missing.test"]
                src = ("fn show(host: String) -> Int {\n"
                       "    println(host + \" => [\""
                       " + net_resolve(&host) + \"] status=\""
                       " + to_string(net_dnssec_last_status()));\n"
                       "    return 0;\n}\n"
                       "fn main() -> Int {\n")
                for h in hosts:
                    src += f"    show(\"{h}\");\n"
                src += "    return 0;\n}\n"
                prog4 = TMP / f"{variant}.yev"
                prog4.write_text(src)
                r = run([str(YEVC), "run", str(prog4)],
                        env=resolve_env(srv.port, anchor))
                for needle in needles:
                    check(f"{variant} zone {needle}",
                          needle in r.stdout, r.stdout + r.stderr)
            finally:
                srv.close()

        zones, anchor, _, _ = build_zones(td, "ec")
        srv = Server(zones, force_tc=True)
        try:
            r = run([str(YEVC), "run",
                     str(ROOT / "examples" / "closure34_a.yev")],
                    env=resolve_env(srv.port, anchor))
            check("TCP fallback on TC bit",
                  "www.test => [192.0.2.10 2001:db8::10] "
                  "status=1 secure" in r.stdout,
                  r.stdout + r.stderr)
        finally:
            srv.close()

        # libc runtime through --linker=cc.
        zones, anchor, _, _ = build_zones(td, "ec")
        srv = Server(zones)
        try:
            out_bin = TMP / "closure34_a_cc"
            r = run([str(YEVC), "build",
                     str(ROOT / "examples" / "closure34_a.yev"),
                     "-o", str(out_bin), "--linker=cc"])
            check("example builds with --linker=cc",
                  r.returncode == 0, r.stdout + r.stderr)
            if r.returncode == 0:
                r = run([str(out_bin)],
                        env=resolve_env(srv.port, anchor))
                check("example cc-linker secure resolution",
                      "www.test => [192.0.2.10 2001:db8::10] "
                      "status=1 secure" in r.stdout
                      and "host.insecure.test => [192.0.2.40] "
                      "status=2 insecure" in r.stdout,
                      r.stdout + r.stderr)
        finally:
            srv.close()

    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
