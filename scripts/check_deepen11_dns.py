#!/usr/bin/env python3
"""Deepen wave 11, DNS completion track check.

Standard: complete entirely vs both spec PDFs (yev.net 20.7
resolveHost, Network Engine, mobile 7.3 timeouts/retry/
backoff/jitter/TLS-by-default) plus Go resolver / dnspython /
hickory parity. See docs/deepen11-dns.md for the met/unmet
enumeration; this script is the evidence.

Independence: every fixture is built by the Python signer /
authoritative peer below (own wire codec, own ECDSA/RSA/
Ed25519/P-384 signing, own NSEC/NSEC3 chains), never by the
YEV code under test. REF lines printed by YEV programs are
compared against Python-computed values.

Pre-merge vs post-merge: the UDP/timeout section of
std/dns.yev (between WAVE11-RUNTIME markers) needs runtime
builtins from the parallel runtime track. This script probes
for them; when absent it strips the marked section into a
temp copy and runs every non-UDP check (pre-merge mode, UDP
checks reported skipped); when present it runs the whole
file including UDP (post-merge mode). Run it again after the
runtime merge -- that run is the UDP evidence.
"""
import base64
import hashlib
import ipaddress
import os
import random
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = ROOT / "target" / "debug" / "yevc"
REF_COUNT = [0]
NOW = 1735689600  # 2025-01-01T00:00:00Z, fixed for fixtures
INCEPTION = NOW - 86400
EXPIRATION = NOW + 86400 * 30


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-8000:])
        print(r.stderr[-8000:])
        sys.exit(1)
    return r.stdout


def exact(name, got, want):
    REF_COUNT[0] += 1
    if got != want:
        print(f"REF MISMATCH {name}: yev={got!r} reference={want!r}")
        sys.exit(1)


def parse_refs(out):
    refs = {}
    for line in out.split("\n"):
        if line.startswith("REF "):
            key, _, value = line[4:].partition("=")
            refs[key] = value
        if line.startswith("FAIL:"):
            print("YEV CHECK FAILED:", line)
            sys.exit(1)
    return refs


def yev_str(s):
    out = []
    for ch in s:
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append("\\u{%x}" % ord(ch))
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


# ---------------------------------------------------------------- wire
def name_wire(name):
    if name in (".", ""):
        return b"\x00"
    out = b""
    for label in name.rstrip(".").split("."):
        raw = label.encode()
        out += bytes([len(raw)]) + raw
    return out + b"\x00"


def canon_wire(name):
    return name_wire(name.lower())


def parse_name(msg, off):
    labels = []
    jumped = False
    next_off = None
    while True:
        ln = msg[off]
        if ln == 0:
            if not jumped:
                next_off = off + 1
            break
        if ln & 0xC0 == 0xC0:
            target = ((ln & 0x3F) << 8) | msg[off + 1]
            if not jumped:
                next_off = off + 2
            jumped = True
            off = target
            continue
        labels.append(msg[off + 1:off + 1 + ln].decode("latin1"))
        off += 1 + ln
    return (".".join(labels) if labels else "."), next_off


def rr(name, rtype, ttl, rdata, rclass=1):
    return (name, rtype, rclass, ttl, rdata)


def rr_wire(record):
    name, rtype, rclass, ttl, rdata = record
    return (name_wire(name) + struct.pack(">HHIH", rtype, rclass,
                                         ttl, len(rdata)) + rdata)


def build_message(mid, flags, qname, qtype, answers=(),
                  authorities=(), additionals=(), edns=None):
    qd = 1 if qname else 0
    additionals = list(additionals)
    if edns is not None:
        bufsize, do_bit = edns
        additionals.append((".", 41, bufsize,
                            0x8000 if do_bit else 0, b""))
    out = struct.pack(">HHHHHH", mid, flags, qd, len(answers),
                      len(authorities), len(additionals))
    if qname:
        out += name_wire(qname) + struct.pack(">HH", qtype, 1)
    for record in list(answers) + list(authorities) + additionals:
        out += rr_wire(record)
    return out


def parse_question(msg):
    qname, off = parse_name(msg, 12)
    qtype, qclass = struct.unpack(">HH", msg[off:off + 4])
    return qname, qtype, qclass


def query_edns(msg):
    """(bufsize, do) of the query OPT, or None."""
    qd, an, ns, ar = struct.unpack(">HHHH", msg[4:12])
    off = 12
    for _ in range(qd):
        _, off = parse_name(msg, off)
        off += 4
    for _ in range(an + ns + ar):
        _, off = parse_name(msg, off)
        rtype, rclass, ttl, rdlen = struct.unpack(
            ">HHIH", msg[off:off + 10])
        off += 10
        if rtype == 41:
            return rclass, bool(ttl & 0x8000)
        off += rdlen
    return None


def canon_rdata(rtype, rdata, msg=None, off=None):
    """Canonical RDATA for fixtures (names already uncompressed
    in our constructed rdata, so lowercase name fields)."""
    # Fixtures construct rdata with uncompressed names; the
    # canonical form lowercases the name-bearing fields. We
    # rebuild per type from parsed fields where needed by the
    # signer, which passes already-canonical rdata. Identity
    # here is correct for our lowercase fixture names.
    return rdata


def canonical_order_key(name):
    labels = [] if name == "." else name.rstrip(".").lower().split(".")
    return [label.encode() for label in reversed(labels)]


# ---------------------------------------------------------------- crypto
def ec_sign(priv, curve, digest):
    p, n, gx, gy = curve
    e = int.from_bytes(digest, "big")
    k = int.from_bytes(hashlib.sha512(
        priv.to_bytes(48, "big") + digest).digest(), "big") % (n - 1) + 1
    def add(P, Q):
        if P is None:
            return Q
        if Q is None:
            return P
        x1, y1 = P
        x2, y2 = Q
        if x1 == x2 and (y1 + y2) % p == 0:
            return None
        if P == Q:
            m = (3 * x1 * x1 - 3) * pow(2 * y1, p - 2, p) % p
        else:
            m = (y2 - y1) * pow(x2 - x1, p - 2, p) % p
        x3 = (m * m - x1 - x2) % p
        return (x3, (m * (x1 - x3) - y1) % p)
    def mul(P, k):
        Q = None
        while k:
            if k & 1:
                Q = add(Q, P)
            P = add(P, P)
            k >>= 1
        return Q
    R = mul((gx, gy), k)
    r = R[0] % n
    s = pow(k, n - 2, n) * (e + r * priv) % n
    size = (n.bit_length() + 7) // 8
    return r.to_bytes(size, "big") + s.to_bytes(size, "big"), mul


P256 = (int("ffffffff00000001000000000000000000000000ffffffffffffffffffffffff", 16),
        int("ffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551", 16),
        int("6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296", 16),
        int("4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5", 16))
P384 = (int("fffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffeffffffff0000000000000000ffffffff", 16),
        int("ffffffffffffffffffffffffffffffffffffffffffffffffc7634d81f4372ddf581a0db248b0a77aecec196accc52973", 16),
        int("aa87ca22be8b05378eb1c71ef320ad746e1d3b628ba79b9859f741e082542a385502f25dbf55296c3a545e3872760ab7", 16),
        int("3617de4a96262c6f5d9e98bf9292dc29f8f41dbd289a147ce9da3113b5f0b8c00a60b1ce1d7e819d7a431d7c90ea0e5f", 16))


def ec_public(priv, curve):
    _, _, gx, gy = curve
    p = curve[0]
    def add(P, Q):
        if P is None:
            return Q
        if Q is None:
            return P
        x1, y1 = P
        x2, y2 = Q
        if x1 == x2 and (y1 + y2) % p == 0:
            return None
        if P == Q:
            m = (3 * x1 * x1 - 3) * pow(2 * y1, p - 2, p) % p
        else:
            m = (y2 - y1) * pow(x2 - x1, p - 2, p) % p
        x3 = (m * m - x1 - x2) % p
        return (x3, (m * (x1 - x3) - y1) % p)
    Q = None
    P = (gx, gy)
    k = priv
    while k:
        if k & 1:
            Q = add(Q, P)
        P = add(P, P)
        k >>= 1
    size = (curve[1].bit_length() + 7) // 8
    return Q[0].to_bytes(size, "big") + Q[1].to_bytes(size, "big")


class Key:
    def __init__(self, algorithm, public_key, signer, flags=257):
        self.algorithm = algorithm
        self.public_key = public_key
        self.signer = signer
        self.flags = flags
        self.dnskey_rdata = struct.pack(">HBB", flags, 3,
                                        algorithm) + public_key
        acc = 0
        for i, b in enumerate(self.dnskey_rdata):
            acc += (b << 8) if i % 2 == 0 else b
        acc += (acc >> 16) & 0xFFFF
        self.key_tag = acc & 0xFFFF

    def sign(self, data):
        return self.signer(data)

    def ds_rdata(self, owner, digest_type=2):
        digest_fn = {1: hashlib.sha1, 2: hashlib.sha256,
                     4: hashlib.sha384}[digest_type]
        digest = digest_fn(canon_wire(owner)
                           + self.dnskey_rdata).digest()
        return struct.pack(">HBB", self.key_tag, self.algorithm,
                           digest_type) + digest


def ecdsa_key(algorithm, priv):
    curve = P256 if algorithm == 13 else P384
    hash_fn = hashlib.sha256 if algorithm == 13 else hashlib.sha384
    return Key(algorithm, ec_public(priv, curve),
               lambda data: ec_sign(priv, curve,
                                    hash_fn(data).digest())[0])


def ed25519_key(seed):
    p = 2**255 - 19
    order = 2**252 + 27742317777372353535851937790883648493
    d = (-121665 * pow(121666, p - 2, p)) % p
    i_val = pow(2, (p - 1) // 4, p)
    by = 4 * pow(5, p - 2, p) % p
    bx = pow((by * by - 1) * pow(d * by * by + 1, p - 2, p),
             (p + 3) // 8, p)
    if (bx * bx - (by * by - 1) * pow(d * by * by + 1, p - 2, p)) % p != 0:
        bx = bx * i_val % p
    if bx & 1:
        bx = p - bx
    base = (bx, by)
    def add(P, Q):
        x1, y1 = P
        x2, y2 = Q
        t = d * x1 * x2 * y1 * y2 % p
        return ((x1 * y2 + x2 * y1) * pow(1 + t, p - 2, p) % p,
                (y1 * y2 + x1 * x2) * pow(1 - t, p - 2, p) % p)
    def mul(P, e):
        Q = (0, 1)
        while e:
            if e & 1:
                Q = add(Q, P)
            P = add(P, P)
            e >>= 1
        return Q
    def encode(P):
        x, y = P
        bits = [(y >> i) & 1 for i in range(255)] + [x & 1]
        return bytes(sum(bits[i * 8 + j] << j for j in range(8))
                     for i in range(32))
    h = hashlib.sha512(seed).digest()
    a = 2**254 + sum(2**i * ((h[i // 8] >> (i % 8)) & 1)
                     for i in range(3, 254))
    public = encode(mul(base, a))
    def sign(data):
        r = int.from_bytes(hashlib.sha512(h[32:] + data).digest(),
                           "little") % order
        r_enc = encode(mul(base, r))
        s = (r + int.from_bytes(
            hashlib.sha512(r_enc + public + data).digest(),
            "little") * a) % order
        return r_enc + s.to_bytes(32, "little")
    return Key(15, public, sign)


def rsa_key(algorithm, rng):
    def is_prob_prime(n):
        small = [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37]
        for prime in small:
            if n % prime == 0:
                return n == prime
        d = n - 1
        r = 0
        while d % 2 == 0:
            d //= 2
            r += 1
        for a in small + [41, 43, 47]:
            x = pow(a, d, n)
            if x in (1, n - 1):
                continue
            for _ in range(r - 1):
                x = x * x % n
                if x == n - 1:
                    break
            else:
                return False
        return True
    def gen_prime():
        while True:
            cand = rng.getrandbits(1024) | (1 << 1023) | 1
            if is_prob_prime(cand):
                return cand
    p, q = gen_prime(), gen_prime()
    n = p * q
    e = 65537
    d = pow(e, -1, (p - 1) * (q - 1))
    exp_bytes = e.to_bytes(3, "big")
    public = bytes([len(exp_bytes)]) + exp_bytes \
        + n.to_bytes(256, "big")
    prefixes = {
        5: (bytes.fromhex("3021300906052b0e03021a05000414"),
            hashlib.sha1),
        7: (bytes.fromhex("3021300906052b0e03021a05000414"),
            hashlib.sha1),
        8: (bytes.fromhex("3031300d060960864801650304020105000420"),
            hashlib.sha256),
        10: (bytes.fromhex("3051300d060960864801650304020305000440"),
             hashlib.sha512),
    }
    def sign(data):
        prefix, hash_fn = prefixes[algorithm]
        tail = prefix + hash_fn(data).digest()
        em = b"\x00\x01" + b"\xff" * (256 - len(tail) - 3) \
            + b"\x00" + tail
        return pow(int.from_bytes(em, "big"), d, n).to_bytes(
            256, "big")
    return Key(algorithm, public, sign)


# ---------------------------------------------------------------- zones
def bitmap(types):
    windows = {}
    for t in types:
        windows.setdefault(t // 256, bytearray(32))
        windows[t // 256][(t % 256) // 8] |= 128 >> (t % 8)
    out = b""
    for window in sorted(windows):
        data = bytes(windows[window]).rstrip(b"\x00")
        out += bytes([window, len(data)]) + data
    return out


def sign_rrset(owner, rtype, rdatas, key, zone, ttl=3600,
               inception=INCEPTION, expiration=EXPIRATION,
               labels=None, tamper=False):
    """Records for one RRset plus its RRSIG (canonical data
    built independently here)."""
    if labels is None:
        labels = len(owner.rstrip(".").split("."))
    head = struct.pack(">HBBIIIH", rtype, key.algorithm, labels,
                       ttl, expiration, inception, key.key_tag) \
        + canon_wire(zone)
    sign_owner = owner
    if labels < len(owner.rstrip(".").split(".")):
        suffix = ".".join(owner.rstrip(".").split(".")[-labels:]) \
            if labels else "."
        sign_owner = "*." + suffix if labels else "*"
    signed = head
    for rdata in sorted(set(rdatas)):
        signed += canon_wire(sign_owner) \
            + struct.pack(">HHIH", rtype, 1, ttl, len(rdata)) \
            + canon_rdata(rtype, rdata)
    signature = key.sign(signed)
    if tamper:
        signature = bytes([signature[0] ^ 1]) + signature[1:]
    records = [rr(owner, rtype, ttl, rdata) for rdata in rdatas]
    records.append(rr(owner, 46, ttl, head + signature))
    return records


class Zone:
    """Signed zone with NSEC chain; data: name -> {type: [rdata]}.
    Delegations: name -> {"ns": [...], "ds": rdata or None}."""

    def __init__(self, apex, key, data, delegations=None):
        self.apex = apex
        self.key = key
        self.data = data
        self.delegations = delegations or {}
        names = set(data) | set(self.delegations)
        # Empty non-terminals between apex and data names.
        for name in list(names):
            labels = name.rstrip(".").split(".")
            apex_labels = apex.rstrip(".").split(".")
            for cut in range(len(apex_labels) + 1, len(labels)):
                names.add(".".join(labels[-cut:]))
        self.names = sorted(names, key=canonical_order_key)
        self.nsec = {}
        for idx, name in enumerate(self.names):
            nxt = self.names[(idx + 1) % len(self.names)]
            types = set()
            if name in data:
                types |= set(data[name])
            if name in self.delegations:
                types.add(2)
                if self.delegations[name].get("ds"):
                    types.add(43)
            types |= {46, 47}
            self.nsec[name] = (nxt, bitmap(sorted(types)))

    def rrset(self, name, rtype):
        if rtype == 48 and name == self.apex:
            return sign_rrset(name, 48, [self.key.dnskey_rdata],
                              self.key, self.apex)
        if name in self.delegations and rtype == 43:
            ds = self.delegations[name].get("ds")
            if ds:
                return sign_rrset(name, 43, [ds], self.key,
                                  self.apex)
            return []
        if name in self.data and rtype in self.data[name]:
            rdatas = self.data[name][rtype]
            tamper = (name, rtype) in getattr(self, "tampered", set())
            expired = (name, rtype) in getattr(self, "expired", set())
            return sign_rrset(
                name, rtype, rdatas, self.key, self.apex,
                expiration=NOW - 3600 if expired else EXPIRATION,
                inception=NOW - 7200 if expired else INCEPTION,
                tamper=tamper)
        return []

    def nsec_records(self, name):
        nxt, bits = self.nsec[name]
        return sign_rrset(name, 47, [name_wire(nxt) + bits],
                          self.key, self.apex)

    def covering_nsec(self, qname):
        for name in self.names:
            nxt = self.nsec[name][0]
            if canonical_order_key(name) < canonical_order_key(qname) \
                    and (canonical_order_key(qname)
                         < canonical_order_key(nxt)
                         or canonical_order_key(nxt)
                         <= canonical_order_key(name)):
                return name
        # Wrap: last name covers names after it / before apex.
        return self.names[-1]

    def exists(self, qname):
        return qname in self.names

    def wildcard_for(self, qname):
        labels = qname.rstrip(".").split(".")
        for cut in range(1, len(labels)):
            candidate = "*." + ".".join(labels[cut:])
            if candidate in self.data:
                # Closest encloser must exist.
                if ".".join(labels[cut:]) in self.names:
                    return candidate
        return None

    def answer(self, qname, qtype):
        """(rcode, answers, authorities) authoritative answer."""
        qname = qname.lower()
        soa = self.rrset(self.apex, 6)
        if qname in self.delegations and qtype != 43:
            # Referral shape (validator fetches DS first, then
            # asks this server for the child zone directly).
            return 0, [], [rr(qname, 2, 3600, name_wire(ns))
                           for ns in
                           self.delegations[qname]["ns"]]
        if qname in self.data or qname == self.apex:
            records = self.rrset(qname, qtype)
            if records:
                return 0, records, []
            if qtype != 5 and 5 in self.data.get(qname, {}):
                return 0, self.rrset(qname, 5), []
            return 0, [], soa + self.nsec_records(qname)
        if qname in self.delegations:  # DS query at delegation
            records = self.rrset(qname, 43)
            if records:
                return 0, records, []
            return 0, [], soa + self.nsec_records(qname)
        if self.exists(qname):  # empty non-terminal
            return 0, [], soa + self.nsec_records(qname)
        wildcard = self.wildcard_for(qname)
        if wildcard:
            rdatas = self.data[wildcard].get(qtype)
            if rdatas:
                labels = len(wildcard.rstrip(".").split(".")) - 1
                records = sign_rrset(qname, qtype, rdatas,
                                     self.key, self.apex,
                                     labels=labels)
                authorities = self.nsec_records(
                    self.covering_nsec(qname))
                return 0, records, authorities
            return 0, [], soa + self.nsec_records(wildcard) \
                + self.nsec_records(self.covering_nsec(qname))
        # NXDOMAIN: covering NSEC + wildcard-covering NSEC.
        authorities = list(soa)
        authorities += self.nsec_records(self.covering_nsec(qname))
        labels = qname.rstrip(".").split(".")
        apex_labels = self.apex.rstrip(".").split(".")
        closest = self.apex
        for cut in range(len(labels) - 1, len(apex_labels) - 1, -1):
            candidate = ".".join(labels[-cut:]) if cut else "."
            if candidate in self.names:
                closest = candidate
                break
        wildcard_name = "*." + closest
        if wildcard_name not in self.data:
            authorities += self.nsec_records(
                self.covering_nsec(wildcard_name))
        return 3, [], authorities


class Nsec3Zone:
    """Signed zone with NSEC3 (opt-out) chain."""

    def __init__(self, apex, key, data, delegations=None,
                 salt=b"\xaa\xbb", iterations=5):
        self.apex = apex
        self.key = key
        self.data = data
        self.delegations = delegations or {}
        self.salt = salt
        self.iterations = iterations
        # Opt-out delegations (no DS) have no NSEC3 of their
        # own -- that is the point of opt-out (RFC 5155 9).
        names = set(data) | {name for name, delegation
                             in self.delegations.items()
                             if delegation.get("ds")}
        self.names = sorted(names, key=canonical_order_key)
        self.hashes = {name: self.hash_name(name)
                       for name in self.names}
        self.chain = sorted(self.hashes.items(),
                            key=lambda item: item[1])
        self.nsec3 = {}
        for idx, (name, hashed) in enumerate(self.chain):
            nxt = self.chain[(idx + 1) % len(self.chain)][1]
            types = set()
            if name in data:
                types |= set(data[name])
            if name in self.delegations:
                types.add(2)
                if self.delegations[name].get("ds"):
                    types.add(43)
            types |= {46, 50}
            owner = self.owner_name(hashed)
            rdata = bytes([1, 1]) + struct.pack(">H", iterations) \
                + bytes([len(salt)]) + salt \
                + bytes([len(nxt)]) + nxt + bitmap(sorted(types))
            self.nsec3[name] = (owner, rdata)

    def hash_name(self, name):
        hashed = hashlib.sha1(canon_wire(name) + self.salt).digest()
        for _ in range(self.iterations):
            hashed = hashlib.sha1(hashed + self.salt).digest()
        return hashed

    def owner_name(self, hashed):
        label = base64.b32hexencode(hashed).decode().rstrip("=")
        return label.lower() + "." + self.apex

    def rrset(self, name, rtype):
        if rtype == 48 and name == self.apex:
            return sign_rrset(name, 48, [self.key.dnskey_rdata],
                              self.key, self.apex)
        if name in self.data and rtype in self.data[name]:
            return sign_rrset(name, rtype, self.data[name][rtype],
                              self.key, self.apex)
        return []

    def nsec3_records(self, name):
        owner, rdata = self.nsec3[name]
        return sign_rrset(owner, 50, [rdata], self.key, self.apex)

    def covering(self, hashed):
        for idx, (name, owner_hash) in enumerate(self.chain):
            nxt = self.chain[(idx + 1) % len(self.chain)][1]
            if owner_hash < hashed and (hashed < nxt
                                        or nxt <= owner_hash):
                return name
        return self.chain[-1][0]

    def denial_records(self, qname):
        """Closest encloser + covering next-closer + wildcard
        covering NSEC3 records for a denial response."""
        labels = qname.rstrip(".").split(".")
        apex_labels = self.apex.rstrip(".").split(".")
        closest = self.apex
        for cut in range(len(labels), len(apex_labels) - 1, -1):
            candidate = ".".join(labels[-cut:])
            if candidate in self.hashes:
                closest = candidate
                break
        records = list(self.nsec3_records(closest))
        if closest != qname:
            closest_labels = closest.rstrip(".").split(".")
            next_closer = ".".join(
                labels[-(len(closest_labels) + 1):])
            records += self.nsec3_records(
                self.covering(self.hash_name(next_closer)))
            wildcard = "*." + closest
            records += self.nsec3_records(
                self.covering(self.hash_name(wildcard)))
        return records

    def answer(self, qname, qtype):
        qname = qname.lower()
        soa = self.rrset(self.apex, 6)
        if qname in self.data or qname == self.apex:
            records = self.rrset(qname, qtype)
            if records:
                return 0, records, []
            return 0, [], soa + self.nsec3_records(qname)
        if qname in self.delegations:
            if qtype == 43 and not self.delegations[qname].get("ds"):
                return 0, [], soa + self.denial_records(qname)
            return 0, [], [rr(qname, 2, 3600, name_wire(ns))
                           for ns in
                           self.delegations[qname]["ns"]]
        return 3, [], soa + self.denial_records(qname)


# ---------------------------------------------------------------- fixtures
def txt_rdata(*strings):
    return b"".join(bytes([len(s)]) + s.encode() for s in strings)


def svcb_rdata(priority, target, params):
    out = struct.pack(">H", priority) + name_wire(target)
    for key, value in sorted(params):
        out += struct.pack(">HH", key, len(value)) + value
    return out


def build_fixtures():
    rng = random.Random(20261225)
    keys = {
        "example": ecdsa_key(13, 0x11111111111111111111111111111111),
        "sub": ed25519_key(bytes(range(32, 64))),
        "n3": rsa_key(8, rng),
        "rsa5": rsa_key(5, rng),
        "rsa10": None,  # filled below reusing rsa5 material
        "p384": ecdsa_key(14, 0x22222222222222222222222222222222),
    }
    # Same RSA material for alg 10: rebuild Key with alg 10 and
    # a signer that uses SHA-512 (rsa_key generated fresh keys
    # per call, so construct from rsa5's public key is not
    # possible; generate its own).
    keys["rsa10"] = rsa_key(10, rng)
    sub_ds = keys["sub"].ds_rdata("sub.example", 2)
    example_data = {
        "example": {
            6: [name_wire("ns1.example")
                + name_wire("hostmaster.example")
                + struct.pack(">IIIII", 2026122501, 7200, 3600,
                              1209600, 3600)],
            2: [name_wire("ns1.example")],
            15: [struct.pack(">H", 10) + name_wire("mail.example")],
            16: [txt_rdata("v=spf1 -all")],
        },
        "www.example": {
            1: [socket.inet_aton("192.0.2.10")],
            28: [socket.inet_pton(socket.AF_INET6,
                                  "2001:db8::10")],
            16: [txt_rdata("hello", "world")],
            65: [svcb_rdata(1, "www.example", [
                (0, struct.pack(">HH", 1, 3)),
                (1, b"\x02h2\x08http/1.1"),
                (3, struct.pack(">H", 8443)),
                (4, socket.inet_aton("192.0.2.10")),
                (6, socket.inet_pton(socket.AF_INET6,
                                     "2001:db8::10")),
                (7, b"/dns-query{?dns}"),
            ])],
            257: [bytes([0, 5]) + b"issue" + b"ca.example"],
            52: [bytes([3, 1, 1]) + hashlib.sha256(
                b"cert").digest()],
        },
        "mail.example": {1: [socket.inet_aton("192.0.2.25")]},
        "_sip._tcp.example": {
            33: [struct.pack(">HHH", 10, 5, 5060)
                 + name_wire("sip.example")]},
        "sip.example": {1: [socket.inet_aton("192.0.2.60")]},
        "alias.example": {5: [name_wire("www.example")]},
        "extalias.example": {5: [name_wire("www.sub.example")]},
        "bad.example": {1: [socket.inet_aton("192.0.2.66")]},
        "old.example": {1: [socket.inet_aton("192.0.2.67")]},
        "*.wild.example": {1: [socket.inet_aton("192.0.2.99")]},
        "a.b.example": {1: [socket.inet_aton("192.0.2.70")]},
    }
    example = Zone("example", keys["example"], example_data,
                   delegations={
                       "sub.example": {"ns": ["ns1.sub.example"],
                                       "ds": sub_ds},
                       "plain.example": {
                           "ns": ["ns1.plain.example"],
                           "ds": None},
                   })
    example.tampered = {("bad.example", 1)}
    example.expired = {("old.example", 1)}
    sub = Zone("sub.example", keys["sub"], {
        "sub.example": {
            6: [name_wire("ns1.sub.example")
                + name_wire("hostmaster.sub.example")
                + struct.pack(">IIIII", 1, 7200, 3600,
                              1209600, 3600)],
            2: [name_wire("ns1.sub.example")],
        },
        "www.sub.example": {1: [socket.inet_aton("192.0.2.20")]},
    })
    plain = Zone("plain.example", keys["p384"], {
        "plain.example": {
            6: [name_wire("ns1.plain.example")
                + name_wire("hostmaster.plain.example")
                + struct.pack(">IIIII", 1, 7200, 3600,
                              1209600, 3600)],
            2: [name_wire("ns1.plain.example")],
        },
        "www.plain.example": {1: [socket.inet_aton("192.0.2.30")]},
    })
    n3 = Nsec3Zone("n3.example", keys["n3"], {
        "n3.example": {
            6: [name_wire("ns1.n3.example")
                + name_wire("hostmaster.n3.example")
                + struct.pack(">IIIII", 1, 7200, 3600,
                              1209600, 3600)],
            2: [name_wire("ns1.n3.example")],
        },
        "www.n3.example": {1: [socket.inet_aton("192.0.2.40")]},
    }, delegations={
        "opt.n3.example": {"ns": ["ns1.opt.n3.example"],
                           "ds": None},
    })
    return keys, {"example": example, "sub.example": sub,
                  "plain.example": plain, "n3.example": n3}


def authoritative_answer(zones, query):
    """Answer one query bytes -> response bytes."""
    mid = struct.unpack(">H", query[:2])[0]
    qname, qtype, _ = parse_question(query)
    qname_l = qname.lower()
    # Longest zone suffix wins, except DS at a delegation is
    # answered by the parent.
    zone = None
    for apex in sorted(zones, key=lambda a: -len(a)):
        if qname_l == apex or qname_l.endswith("." + apex):
            zone = zones[apex]
            break
    if zone is None:
        return build_message(mid, 0x8183, qname, qtype)
    if qtype == 43:
        for apex, candidate in zones.items():
            if qname_l in getattr(candidate, "delegations", {}):
                zone = candidate
                break
    rcode, answers, authorities = zone.answer(qname_l, qtype)
    flags = 0x8580 | rcode  # QR AA RD RA
    edns = query_edns(query)
    return build_message(mid, flags, qname, qtype, answers,
                         authorities,
                         edns=(1232, edns[1]) if edns else None)


class TcpDnsPeer(threading.Thread):
    """Threaded TCP DNS peer; handler(query)->response bytes
    or list of response bytes (AXFR)."""

    def __init__(self, handler, bind="127.0.0.1", port=0):
        super().__init__(daemon=True)
        self.handler = handler
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET,
                             socket.SO_REUSEADDR, 1)
        self.sock.bind((bind, port))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        self.queries = []

    def run(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self.serve, args=(conn,),
                             daemon=True).start()

    def serve(self, conn):
        try:
            buffer = b""
            while len(buffer) < 2:
                chunk = conn.recv(65536)
                if not chunk:
                    return
                buffer += chunk
            wanted = struct.unpack(">H", buffer[:2])[0]
            while len(buffer) < 2 + wanted:
                chunk = conn.recv(65536)
                if not chunk:
                    return
                buffer += chunk
            query = buffer[2:2 + wanted]
            self.queries.append(query)
            responses = self.handler(query)
            if isinstance(responses, bytes):
                responses = [responses]
            for response in responses:
                conn.sendall(struct.pack(">H", len(response))
                             + response)
        except OSError:
            pass
        finally:
            conn.close()


class UdpDnsPeer(threading.Thread):
    def __init__(self, handler):
        super().__init__(daemon=True)
        self.handler = handler
        self.sock = socket.socket(socket.AF_INET,
                                  socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.queries = []

    def run(self):
        while True:
            try:
                data, addr = self.sock.recvfrom(65536)
            except OSError:
                return
            self.queries.append(data)
            response = self.handler(data)
            if response:
                try:
                    self.sock.sendto(response, addr)
                except PermissionError:
                    # Sandbox refuses explicit-address sendto;
                    # connected send is the same wire behaviour
                    # for this one-shot peer, then rebind.
                    self.sock.connect(addr)
                    self.sock.send(response)
                    self.sock.close()
                    self.sock = socket.socket(
                        socket.AF_INET, socket.SOCK_DGRAM)
                    self.sock.setsockopt(
                        socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    self.sock.bind(("127.0.0.1", self.port))


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def make_certs(td):
    def openssl(*args):
        run(["openssl", *args], cwd=td)
    openssl("req", "-x509", "-newkey", "ec",
            "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
            "-keyout", "ca.key", "-out", "ca.pem", "-days", "2",
            "-subj", "/CN=YEV DNS Test CA")
    openssl("req", "-newkey", "ec",
            "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
            "-keyout", "server.key", "-out", "server.csr",
            "-subj", "/CN=localhost")
    Path(td, "ext.cnf").write_text(
        "subjectAltName=DNS:localhost,IP:127.0.0.1\n")
    openssl("x509", "-req", "-in", "server.csr", "-CA", "ca.pem",
            "-CAkey", "ca.key", "-CAcreateserial",
            "-out", "server.pem", "-days", "2",
            "-extfile", "ext.cnf")
    openssl("req", "-x509", "-newkey", "ec",
            "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
            "-keyout", "other-ca.key", "-out", "other-ca.pem",
            "-days", "2", "-subj", "/CN=Other CA")
    return (Path(td, "ca.pem").read_text(),
            Path(td, "other-ca.pem").read_text())


class TlsPeer(threading.Thread):
    """TLS peer with ALPN; handler(plaintext)->response bytes.
    Reads one framed DNS message (DoT) or one HTTP request
    (DoH, mode='http')."""

    def __init__(self, td, alpn, handler, mode="dot"):
        super().__init__(daemon=True)
        self.handler = handler
        self.mode = mode
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.load_cert_chain(str(Path(td, "server.pem")),
                                 str(Path(td, "server.key")))
        if alpn:
            self.ctx.set_alpn_protocols([alpn])
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET,
                             socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        self.negotiated = []

    def run(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self.serve, args=(conn,),
                             daemon=True).start()

    def serve(self, conn):
        try:
            tls = self.ctx.wrap_socket(conn, server_side=True)
            self.negotiated.append(tls.selected_alpn_protocol())
            if self.mode == "dot":
                buffer = b""
                while len(buffer) < 2:
                    chunk = tls.recv(65536)
                    if not chunk:
                        return
                    buffer += chunk
                wanted = struct.unpack(">H", buffer[:2])[0]
                while len(buffer) < 2 + wanted:
                    chunk = tls.recv(65536)
                    if not chunk:
                        return
                    buffer += chunk
                response = self.handler(buffer[2:2 + wanted])
                tls.sendall(struct.pack(">H", len(response))
                            + response)
            else:
                buffer = b""
                while b"\r\n\r\n" not in buffer:
                    chunk = tls.recv(65536)
                    if not chunk:
                        return
                    buffer += chunk
                head, _, body = buffer.partition(b"\r\n\r\n")
                length = 0
                for line in head.split(b"\r\n"):
                    if line.lower().startswith(b"content-length:"):
                        length = int(line.split(b":")[1])
                while len(body) < length:
                    chunk = tls.recv(65536)
                    if not chunk:
                        return
                    body += chunk
                response = self.handler(head + b"\r\n\r\n" + body)
                tls.sendall(response)
            tls.close()
        except (OSError, ssl.SSLError):
            pass


# ---------------------------------------------------------------- YEV progs
YEV_PRELUDE = r'''
struct Checks { passed: Int, failed: Int }
fn check(c: &mut Checks, name: &String, cond: Bool) -> Unit {
    if cond { c.passed = c.passed + 1; }
    else {
        c.failed = c.failed + 1;
        println("FAIL: " + name);
    }
}
fn ref(name: &String, value: &String) -> Unit {
    println("REF " + name + "=" + value);
}
fn unhex(s: &String) -> String {
    return match hex_decode_bytes(s) {
        Some(bytes) => crypto_string_of(&bytes),
        None => ""
    };
}
fn join_strs(xs: &List<String>, sep: &String) -> String {
    var out = "";
    var i = 0;
    while i < xs.len() {
        if i > 0 { out += sep; }
        out += xs[i].slice(0, xs[i].len());
        i = i + 1;
    }
    return out;
}
fn join_ints(xs: &List<Int>) -> String {
    var out = "";
    var i = 0;
    while i < xs.len() {
        if i > 0 { out += ","; }
        out += to_string(xs[i]);
        i = i + 1;
    }
    return out;
}
fn keys_of(message: &DnsRawMessage) -> List<DnsRawRecord> {
    return dns_raw_records_of_type(&message.additionals,
                                   DNS_TYPE_DNSKEY);
}
fn verdict_of(message: &DnsRawMessage, owner: &String,
               rtype: Int, now: Int) -> String {
    let bundle = dns_rrset_bundle(&message.answers,
        &dns_canonical_wire(owner), rtype);
    let verdict = dns_validate_rrset(&bundle.records,
        &bundle.rrsigs, &keys_of(message), now);
    return verdict.outcome.slice(0, verdict.outcome.len());
}
'''


def offline_program(import_path, fixtures):
    f = fixtures
    return f'import "{import_path}";\n' + YEV_PRELUDE + r'''
fn main() -> Int {
    var c = Checks { passed: 0, failed: 0 };
    let now = __NOW__;

    // Type registry parity.
    ref(&"type_nsec3", &dns_type_name(50));
    ref(&"type_from_name", &to_string(
        dns_type_from_name(&"https")));
    ref(&"type_from_generic", &to_string(
        dns_type_from_name(&"TYPE65280")));
    ref(&"rcode_badcookie", &dns_rcode_name(23));
    check(&mut c, &"alg supported set",
        dns_dnssec_algorithm_supported(5)
        && dns_dnssec_algorithm_supported(7)
        && dns_dnssec_algorithm_supported(8)
        && dns_dnssec_algorithm_supported(10)
        && dns_dnssec_algorithm_supported(13)
        && dns_dnssec_algorithm_supported(14)
        && dns_dnssec_algorithm_supported(15)
        && dns_dnssec_algorithm_supported(16)
        && !dns_dnssec_algorithm_supported(1));

    // Canonical ordering (RFC 4034 6.1 example order).
    let ordered = ["example", "a.example", "z.example",
                   "a.z.example", "b.a.z.example",
                   "b.z.example", "y.z.example"];
    var order_ok = true;
    var i = 0;
    while i + 1 < ordered.len() {
        if dns_wire_compare(&dns_canonical_wire(&ordered[i]),
                &dns_canonical_wire(&ordered[i + 1])) >= 0 {
            order_ok = false;
        }
        i = i + 1;
    }
    check(&mut c, &"canonical order", order_ok);

    // Raw parse with compression + canonical RDATA.
    let compressed = dns_parse_message_raw(
        &unhex(&"__COMPRESSED_HEX__"));
    check(&mut c, &"compressed parse", compressed.ok);
    ref(&"compressed_answer", &(compressed.answers[0].name
        + ":" + dns_hex(&compressed.answers[0].rdata_canonical)));
    ref(&"compressed_mx", &dns_hex(
        &compressed.answers[1].rdata_canonical));

    // Structured decoding.
    let svcb_msg = dns_parse_message_raw(&unhex(&"__SVCB_HEX__"));
    let svcb = dns_parse_svcb(&svcb_msg.answers[0]);
    check(&mut c, &"svcb parse", svcb.ok
        && svcb.priority == 1);
    var param_texts: List<String> = [];
    i = 0;
    while i < svcb.params.len() {
        param_texts.push(svcb.params[i].key_name + "="
            + svcb.params[i].value_text);
        i = i + 1;
    }
    ref(&"svcb_params", &join_strs(&param_texts, &"|"));
    let bad_svcb = dns_parse_message_raw(
        &unhex(&"__BAD_SVCB_HEX__"));
    check(&mut c, &"svcb out-of-order keys rejected",
        !dns_parse_svcb(&bad_svcb.answers[0]).ok);

    // Bitmap build/parse roundtrip.
    let bitmap = dns_build_type_bitmap(&[1, 2, 6, 46, 47, 257]);
    ref(&"bitmap", &dns_hex(&bitmap));
    ref(&"bitmap_types", &join_ints(
        &dns_parse_type_bitmap(&bitmap)));
    check(&mut c, &"bitmap malformed rejected",
        dns_parse_type_bitmap(&unhex(&"0000")).len() == 0);

    // EDNS options + ECS.
    var options: List<DnsEdnsOption> = [];
    options.push(dns_edns_option_nsid());
    options.push(dns_edns_option_ecs(1, 24, 0,
        &dns_ipv4_bytes(&"192.0.2.130")));
    options.push(dns_edns_option_padding(12));
    let query = dns_build_query_edns(4660, &"www.example", 1,
        true, true, 1232, true, &options);
    let parsed_query = dns_parse_message_raw(&query);
    check(&mut c, &"edns query parse", parsed_query.ok
        && parsed_query.edns_do
        && parsed_query.edns_udp_size == 1232
        && parsed_query.checking_disabled
        && parsed_query.edns_options.len() == 3);
    let ecs = dns_parse_ecs(&parsed_query.edns_options[1]);
    ref(&"ecs", &(ecs.address + "/" + to_string(ecs.source_prefix)
        + "/" + to_string(ecs.scope_prefix)));
    ref(&"edns_option_names", &(dns_edns_option_name(8) + ","
        + dns_edns_option_name(12) + ","
        + dns_edns_option_name(15)));

    // Builders + response truncation.
    var answers: List<DnsRawRecord> = [];
    answers.push(dns_make_record(&"www.example", 1, 300,
        &dns_rdata_a(&"192.0.2.10")));
    answers.push(dns_make_record(&"www.example", 16, 300,
        &dns_rdata_txt(&["hello", "world"])));
    let no_records: List<DnsRawRecord> = [];
    let response = dns_build_response(&query, 0, true, true,
        &answers, &no_records, &no_records, 0);
    let parsed_response = dns_parse_message_raw(&response);
    check(&mut c, &"build_response", parsed_response.ok
        && parsed_response.id == 4660
        && parsed_response.answers.len() == 2
        && parsed_response.edns_udp_size == 1232
        && parsed_response.edns_do);
    let truncated = dns_build_response(&query, 0, true, true,
        &answers, &no_records, &no_records, 40);
    let parsed_truncated = dns_parse_message_raw(&truncated);
    check(&mut c, &"build_response truncation",
        parsed_truncated.ok && parsed_truncated.truncated
        && parsed_truncated.answers.len() == 0);
    ref(&"ipv6_bytes", &dns_hex(
        &dns_rdata_aaaa(&"2001:db8::ffff:192.0.2.1")));
    check(&mut c, &"ipv6 invalid rejected",
        dns_rdata_aaaa(&"2001:::db8").len() == 0
        && dns_rdata_aaaa(&"12345::").len() == 0);

    // Search candidates + backoff (pure policy helpers).
    ref(&"candidates_ndots1", &join_strs(
        &dns_candidate_names(&"www", &["example", "corp"], 1),
        &"|"));
    ref(&"candidates_dotted", &join_strs(
        &dns_candidate_names(&"www.sub", &["example"], 1), &"|"));
    ref(&"candidates_absolute", &join_strs(
        &dns_candidate_names(&"www.example.", &["corp"], 1),
        &"|"));
    ref(&"backoff", &(to_string(dns_backoff_ms(0, 200, 5000,
            100, 37)) + "," + to_string(dns_backoff_ms(3, 200,
            5000, 100, 250)) + "," + to_string(
            dns_backoff_ms(10, 200, 5000, 0, 0))));

    // Base32hex + NSEC3 hash vs Python.
    ref(&"b32hex", &dns_base32hex_encode(
        &unhex(&"__B32_INPUT_HEX__")));
    ref(&"b32hex_roundtrip", &dns_hex(&dns_base32hex_decode(
        &"__B32_TEXT__")));
    ref(&"nsec3_hash", &dns_hex(&dns_nsec3_hash(
        &dns_canonical_wire(&"www.n3.example"),
        &unhex(&"aabb"), 5)));
    check(&mut c, &"nsec3 iteration cap",
        dns_nsec3_hash(&dns_canonical_wire(&"www.n3.example"),
            &unhex(&"aabb"), 151).len() == 0);

    // Key tag + DS digest vs Python.
    let dnskey_rdata = unhex(&"__EXAMPLE_DNSKEY_HEX__");
    ref(&"key_tag", &to_string(dns_key_tag(&dnskey_rdata)));
    ref(&"ds_digest_sha256", &dns_ds_digest_hex(
        &dns_canonical_wire(&"example"), &dnskey_rdata, 2));
    ref(&"ds_digest_sha1", &dns_ds_digest_hex(
        &dns_canonical_wire(&"example"), &dnskey_rdata, 1));
    ref(&"ds_digest_sha384", &dns_ds_digest_hex(
        &dns_canonical_wire(&"example"), &dnskey_rdata, 4));

    // Per-algorithm RRset validation: secure / tampered /
    // expired / unsupported.
    __ALG_CHECKS__
    let unsupported = dns_parse_message_raw(
        &unhex(&"__UNSUPPORTED_HEX__"));
    ref(&"alg16_verdict", &verdict_of(&unsupported,
        &"www.alg.example", 1, now));

    // Signed-data canonical bytes vs Python.
    let signed_msg = dns_parse_message_raw(
        &unhex(&"__ALG13_HEX__"));
    let bundle = dns_rrset_bundle(&signed_msg.answers,
        &dns_canonical_wire(&"www.alg.example"), 1);
    ref(&"signed_data", &dns_hex(&dns_signed_data(
        &bundle.records, &bundle.rrsigs[0])));

    // Denial proofs (NSEC + NSEC3) from fixture messages.
    __DENIAL_CHECKS__

    // DoH offline: request building + response parsing.
    let doh_query = dns_build_query_ex(0, &"www.example", 1,
        true, false, 1232, false);
    ref(&"doh_get_path", &dns_doh_get_path(&"/dns-query",
        &doh_query));
    let doh_ok = dns_doh_parse_response(
        &unhex(&"__DOH_OK_HEX__"), &"www.example", 1);
    check(&mut c, &"doh parse ok", doh_ok.ok
        && doh_ok.answers.len() == 1);
    let doh_chunked = dns_doh_parse_response(
        &unhex(&"__DOH_CHUNKED_HEX__"), &"www.example", 1);
    check(&mut c, &"doh parse chunked", doh_chunked.ok
        && doh_chunked.answers.len() == 1);
    let doh_404 = dns_doh_parse_response(
        &unhex(&"__DOH_404_HEX__"), &"www.example", 1);
    check(&mut c, &"doh 404 rejected", !doh_404.ok);
    let doh_bad_type = dns_doh_parse_response(
        &unhex(&"__DOH_BADTYPE_HEX__"), &"www.example", 1);
    check(&mut c, &"doh content-type rejected",
        !doh_bad_type.ok);

    println("OFFLINE passed=" + to_string(c.passed)
        + " failed=" + to_string(c.failed));
    if c.failed > 0 {
        return 1;
    }
    return 0;
}
'''.replace("__NOW__", str(NOW)) \
     .replace("__COMPRESSED_HEX__", f["compressed"]) \
     .replace("__SVCB_HEX__", f["svcb"]) \
     .replace("__BAD_SVCB_HEX__", f["bad_svcb"]) \
     .replace("__B32_INPUT_HEX__", f["b32_input"]) \
     .replace("__B32_TEXT__", f["b32_text"]) \
     .replace("__EXAMPLE_DNSKEY_HEX__", f["example_dnskey"]) \
     .replace("__UNSUPPORTED_HEX__", f["unsupported"]) \
     .replace("__ALG13_HEX__", f["alg13"]) \
     .replace("__DOH_OK_HEX__", f["doh_ok"]) \
     .replace("__DOH_CHUNKED_HEX__", f["doh_chunked"]) \
     .replace("__DOH_404_HEX__", f["doh_404"]) \
     .replace("__DOH_BADTYPE_HEX__", f["doh_badtype"]) \
     .replace("__ALG_CHECKS__", f["alg_checks"]) \
     .replace("__DENIAL_CHECKS__", f["denial_checks"])


def network_program(import_path, params):
    p = params
    return f'import "{import_path}";\n' + YEV_PRELUDE + r'''
fn serve_handler(query: String) -> String {
    var answers: List<DnsRawRecord> = [];
    answers.push(dns_make_record(&"served.example", 1, 60,
        &dns_rdata_a(&"192.0.2.55")));
    let no_records: List<DnsRawRecord> = [];
    return dns_build_response(&query, 0, true, false,
        &answers, &no_records, &no_records, 512);
}
fn outcome_of(result: &DnsValidatedResult) -> String {
    return result.outcome + ":" + result.reason;
}
fn main() -> Int {
    var c = Checks { passed: 0, failed: 0 };
    let now = __NOW__;
    let auth_port = __AUTH_PORT__;
    let server = "127.0.0.1";

    // Lookup surface.
    ref(&"lookup_host", &join_strs(
        &dns_lookup_host(&server, auth_port, &"www.example"),
        &"|"));
    ref(&"lookup_mx", &join_strs(&dns_lookup_text(&server,
        auth_port, &"example", DNS_TYPE_MX), &"|"));
    ref(&"lookup_srv", &join_strs(&dns_lookup_text(&server,
        auth_port, &"_sip._tcp.example", DNS_TYPE_SRV), &"|"));
    ref(&"lookup_txt", &join_strs(&dns_lookup_text(&server,
        auth_port, &"www.example", DNS_TYPE_TXT), &"|"));
    ref(&"reverse_name", &dns_reverse_name_ipv4(&"192.0.2.10"));
    let svcb = dns_lookup_svcb(&server, auth_port,
        &"www.example", DNS_TYPE_HTTPS);
    check(&mut c, &"lookup_svcb", svcb.len() == 1
        && svcb[0].ok && svcb[0].params.len() == 6);

    // Policy resolver: failover (127.0.0.2 SERVFAILs, then
    // 127.0.0.1 answers) and search-domain expansion.
    var config = dns_resolver_config(
        &["127.0.0.2", "127.0.0.1"]);
    config.port = auth_port;
    config.attempts = 2;
    config.backoff_base_ms = 10;
    config.jitter_ms = 0;
    let failover = dns_resolve_policy_tcp(&config,
        &"www.example", DNS_TYPE_A);
    check(&mut c, &"policy failover", failover.ok
        && failover.answers.len() >= 1);
    var search_config = dns_resolver_config(&["127.0.0.1"]);
    search_config.port = auth_port;
    search_config.search_domains = ["example"];
    search_config.attempts = 1;
    let searched = dns_resolve_policy_tcp(&search_config,
        &"www", DNS_TYPE_A);
    check(&mut c, &"policy search domain", searched.ok
        && searched.rcode == 0
        && &searched.question_name == &"www.example");

    // AXFR.
    let axfr = dns_axfr(&server, __AXFR_PORT__, &"example");
    ref(&"axfr", &(to_string(axfr.ok) + ":"
        + to_string(axfr.records.len()) + ":"
        + to_string(axfr.messages)));

    // Validating stub resolver from trust anchors.
    var anchor_ds: List<DnsRawRecord> = [];
    anchor_ds.push(dns_make_record(&"example", 43, 3600,
        &unhex(&"__EXAMPLE_DS_HEX__")));
    let no_keys: List<DnsRawRecord> = [];
    let anchor = DnsTrustAnchor {
        zone: "example", ds_records: anchor_ds,
        dnskey_records: dns_clone_records(&no_keys)
    };
    ref(&"validated_www", &outcome_of(
        &dns_resolve_validated_tcp(&server, auth_port,
            &"www.example", 1, &anchor, now)));
    let sub_result = dns_resolve_validated_tcp(&server,
        auth_port, &"www.sub.example", 1, &anchor, now);
    ref(&"validated_sub", &(outcome_of(&sub_result) + "|"
        + to_string(sub_result.chain.len())));
    ref(&"validated_plain_insecure", &outcome_of(
        &dns_resolve_validated_tcp(&server, auth_port,
            &"www.plain.example", 1, &anchor, now)));
    ref(&"validated_bad_bogus", &outcome_of(
        &dns_resolve_validated_tcp(&server, auth_port,
            &"bad.example", 1, &anchor, now)));
    ref(&"validated_old_bogus", &outcome_of(
        &dns_resolve_validated_tcp(&server, auth_port,
            &"old.example", 1, &anchor, now)));
    ref(&"validated_nxdomain", &outcome_of(
        &dns_resolve_validated_tcp(&server, auth_port,
            &"nosuch.example", 1, &anchor, now)));
    ref(&"validated_nodata", &outcome_of(
        &dns_resolve_validated_tcp(&server, auth_port,
            &"www.example", 15, &anchor, now)));
    ref(&"validated_wildcard", &outcome_of(
        &dns_resolve_validated_tcp(&server, auth_port,
            &"x.wild.example", 1, &anchor, now)));
    let cname_result = dns_resolve_validated_tcp(&server,
        auth_port, &"alias.example", 1, &anchor, now);
    ref(&"validated_cname", &outcome_of(&cname_result));
    let ext_result = dns_resolve_validated_tcp(&server,
        auth_port, &"extalias.example", 1, &anchor, now);
    ref(&"validated_ext_cname", &outcome_of(&ext_result));
    ref(&"validated_ds", &outcome_of(
        &dns_resolve_validated_tcp(&server, auth_port,
            &"sub.example", 43, &anchor, now)));
    var n3_ds: List<DnsRawRecord> = [];
    n3_ds.push(dns_make_record(&"n3.example", 43, 3600,
        &unhex(&"__N3_DS_HEX__")));
    let n3_anchor = DnsTrustAnchor {
        zone: "n3.example", ds_records: n3_ds,
        dnskey_records: dns_clone_records(&no_keys)
    };
    ref(&"validated_n3_www", &outcome_of(
        &dns_resolve_validated_tcp(&server, auth_port,
            &"www.n3.example", 1, &n3_anchor, now)));
    ref(&"validated_n3_nxdomain", &outcome_of(
        &dns_resolve_validated_tcp(&server, auth_port,
            &"nosuch.n3.example", 1, &n3_anchor, now)));
    ref(&"validated_n3_optout_insecure", &outcome_of(
        &dns_resolve_validated_tcp(&server, auth_port,
            &"www.opt.n3.example", 1, &n3_anchor, now)));
    ref(&"validated_outside_anchor", &outcome_of(
        &dns_resolve_validated_tcp(&server, auth_port,
            &"www.other.test", 1, &anchor, now)));

    // DoT: positive, wrong CA, no ALPN, empty CA.
    let ca_pem = __CA_PEM__;
    let other_ca_pem = __OTHER_CA_PEM__;
    let dot = dns_resolve_dot(&server, __DOT_PORT__,
        &"localhost", &ca_pem, &"www.example", 1);
    check(&mut c, &"dot ok", dot.ok
        && dot.answers.len() >= 1);
    let dot_wrong_ca = dns_resolve_dot(&server, __DOT_PORT__,
        &"localhost", &other_ca_pem, &"www.example", 1);
    check(&mut c, &"dot wrong ca rejected", !dot_wrong_ca.ok);
    let dot_no_alpn = dns_resolve_dot(&server,
        __DOT_NOALPN_PORT__, &"localhost", &ca_pem,
        &"www.example", 1);
    check(&mut c, &"dot no alpn rejected", !dot_no_alpn.ok);
    let dot_no_ca = dns_resolve_dot(&server, __DOT_PORT__,
        &"localhost", &"", &"www.example", 1);
    check(&mut c, &"dot empty ca rejected", !dot_no_ca.ok);

    // DoH GET + POST, wrong CA.
    let doh_get = dns_resolve_doh(&server, __DOH_PORT__,
        &"localhost", &ca_pem, &"/dns-query", &"localhost",
        &"GET", &"www.example", 1);
    check(&mut c, &"doh get ok", doh_get.ok
        && doh_get.answers.len() >= 1);
    let doh_post = dns_resolve_doh(&server, __DOH_PORT__,
        &"localhost", &ca_pem, &"/dns-query", &"localhost",
        &"POST", &"www.example", 1);
    check(&mut c, &"doh post ok", doh_post.ok
        && doh_post.answers.len() >= 1);
    let doh_wrong_ca = dns_resolve_doh(&server, __DOH_PORT__,
        &"localhost", &other_ca_pem, &"/dns-query",
        &"localhost", &"GET", &"www.example", 1);
    check(&mut c, &"doh wrong ca rejected", !doh_wrong_ca.ok);

    println("NETWORK passed=" + to_string(c.passed)
        + " failed=" + to_string(c.failed));
    if c.failed > 0 {
        return 1;
    }
    // One-shot TCP server (Python client connects).
    let served = dns_serve_once_tcp(__SERVE_PORT__,
                                    serve_handler);
    ref(&"serve_once_tcp", &to_string(served));
    return 0;
}
'''.replace("__NOW__", str(NOW)) \
     .replace("__AUTH_PORT__", str(p["auth_port"])) \
     .replace("__AXFR_PORT__", str(p["axfr_port"])) \
     .replace("__DOT_PORT__", str(p["dot_port"])) \
     .replace("__DOT_NOALPN_PORT__", str(p["dot_noalpn_port"])) \
     .replace("__DOH_PORT__", str(p["doh_port"])) \
     .replace("__SERVE_PORT__", str(p["serve_port"])) \
     .replace("__EXAMPLE_DS_HEX__", p["example_ds"]) \
     .replace("__N3_DS_HEX__", p["n3_ds"]) \
     .replace("__CA_PEM__", yev_str(p["ca_pem"])) \
     .replace("__OTHER_CA_PEM__", yev_str(p["other_ca_pem"]))


def udp_program(import_path, params):
    p = params
    return f'import "{import_path}";\n' + YEV_PRELUDE + r'''
fn serve_handler(query: String) -> String {
    var answers: List<DnsRawRecord> = [];
    answers.push(dns_make_record(&"served.example", 1, 60,
        &dns_rdata_a(&"192.0.2.56")));
    let no_records: List<DnsRawRecord> = [];
    return dns_build_response(&query, 0, true, false,
        &answers, &no_records, &no_records, 512);
}
fn main() -> Int {
    var c = Checks { passed: 0, failed: 0 };
    let server = "127.0.0.1";
    let udp = dns_resolve_udp(&server, __UDP_PORT__,
        &"www.example", 1, 2000, false);
    check(&mut c, &"udp resolve", udp.ok
        && udp.answers.len() >= 1);
    let tc = dns_resolve_udp_tcp(&server, __TC_PORT__,
        &"www.example", 1, 2000, false);
    check(&mut c, &"udp tc fallback to tcp", tc.ok
        && !tc.truncated && tc.answers.len() >= 1);
    var config = dns_resolver_config(&["127.0.0.1"]);
    config.port = __UDP_PORT__;
    config.timeout_ms = 300;
    config.attempts = 3;
    config.backoff_base_ms = 10;
    config.jitter_ms = 0;
    let started = time_ms();
    let policy = dns_resolve_policy(&config,
        &"slow.example", 1);
    let elapsed = time_ms() - started;
    check(&mut c, &"udp policy timeout+retry", policy.ok
        && policy.answers.len() >= 1 && elapsed < 5000);
    ref(&"udp_policy_elapsed_bucket",
        &to_string(elapsed / 1000));
    let tcp_timeout = dns_resolve_tcp_timeout(&server,
        __SLOW_TCP_PORT__, &"www.example", 1, 300);
    check(&mut c, &"tcp timeout honoured", !tcp_timeout.ok);
    println("UDP passed=" + to_string(c.passed)
        + " failed=" + to_string(c.failed));
    if c.failed > 0 {
        return 1;
    }
    let served = dns_serve_once_udp(__SERVE_UDP_PORT__,
                                    serve_handler);
    ref(&"serve_once_udp", &to_string(served));
    return 0;
}
'''.replace("__UDP_PORT__", str(p["udp_port"])) \
     .replace("__TC_PORT__", str(p["tc_port"])) \
     .replace("__SLOW_TCP_PORT__", str(p["slow_tcp_port"])) \
     .replace("__SERVE_UDP_PORT__", str(p["serve_udp_port"]))


# ---------------------------------------------------------------- main
def runtime_builtins_present(td):
    probe = td / "probe_runtime.yev"
    probe.write_text(r'''
fn probe() -> Int {
    let fd = udp_bind(0);
    let a = udp_connect(fd, &"127.0.0.1", 53);
    let b = udp_send(fd, &"x");
    let c = udp_send_to(fd, &"127.0.0.1", 53, &"x");
    let d = udp_recv(fd);
    let e = udp_recv_from(fd);
    let f = udp_peer_host(fd);
    let g = udp_peer_port(fd);
    let h = udp_local_port(fd);
    let i = tcp_set_timeout(fd, 100);
    let j = udp_set_timeout(fd, 100);
    let k = udp_close(fd);
    return g + h + d.len() + e.len() + f.len();
}
fn main() -> Int { return 0; }
''')
    r = subprocess.run([str(YEVC), "build", str(probe), "-o",
                        str(td / "probe_runtime")],
                       capture_output=True, text=True, cwd=ROOT)
    return r.returncode == 0


def dns_import_path(td, post_merge):
    if post_merge:
        return str(ROOT / "std" / "dns.yev")
    src = (ROOT / "std" / "dns.yev").read_text()
    begin = src.index("// WAVE11-RUNTIME-BEGIN")
    end = src.index("// WAVE11-RUNTIME-END") \
        + len("// WAVE11-RUNTIME-END")
    stripped = src[:begin] + src[end:]
    stripped = stripped.replace(
        'import "tls.yev";',
        f'import "{ROOT}/std/tls.yev";')
    stripped = stripped.replace(
        'import "http.yev";',
        f'import "{ROOT}/std/http.yev";')
    path = td / "dns_premerge.yev"
    path.write_text(stripped)
    return str(path)


def alg_fixture_message(key, tamper=False, expired=False):
    owner = "www.alg.example"
    zone = "alg.example"
    answers = sign_rrset(
        owner, 1, [socket.inet_aton("192.0.2.10")], key, zone,
        inception=NOW - 7200 if expired else INCEPTION,
        expiration=NOW - 3600 if expired else EXPIRATION,
        tamper=tamper)
    additionals = [rr(zone, 48, 3600, key.dnskey_rdata)]
    return build_message(0x1234, 0x8580, owner, 1, answers,
                         (), additionals)


def denial_fixture(zone, qname, qtype):
    rcode, answers, authorities = zone.answer(qname, qtype)
    additionals = [rr(zone.apex, 48, 3600,
                      zone.key.dnskey_rdata)]
    message = build_message(0x2222, 0x8580 | rcode, qname,
                            qtype, answers, authorities,
                            additionals)
    return message, rcode


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") \
        + ":" + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env)
    keys, zones = build_fixtures()
    example = zones["example"]
    n3 = zones["n3.example"]

    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td_name:
        td = Path(td_name)
        post_merge = runtime_builtins_present(td)
        mode = "post-merge" if post_merge else "pre-merge"
        print(f"check_deepen11_dns mode: {mode}"
              + ("" if post_merge else
                 " (UDP section stripped; UDP checks skipped,"
                 " rerun after runtime merge)"))
        import_path = dns_import_path(td, post_merge)

        # ---- offline fixtures ----
        # Compressed message: question www.example A; answer
        # owner = pointer to question; MX rdata name pointer
        # to "example" suffix inside question (offset 16).
        question = name_wire("www.example") \
            + struct.pack(">HH", 1, 1)
        compressed = struct.pack(">HHHHHH", 7, 0x8180, 1, 2, 0, 0) \
            + question \
            + b"\xc0\x0c" + struct.pack(">HHIH", 1, 1, 300, 4) \
            + socket.inet_aton("192.0.2.10") \
            + b"\xc0\x0c" + struct.pack(">HHIH", 15, 1, 300, 4) \
            + struct.pack(">H", 10) + b"\xc0\x10"
        svcb_answers = example.rrset("www.example", 65)
        svcb_msg = build_message(9, 0x8580, "www.example", 65,
                                 svcb_answers)
        bad_svcb_rdata = svcb_rdata(1, "www.example", [
            (3, struct.pack(">H", 8443)),
            (1, b"\x02h2"),
        ])
        # svcb_rdata sorts params; build out-of-order manually.
        bad_svcb_rdata = struct.pack(">H", 1) \
            + name_wire("www.example") \
            + struct.pack(">HH", 3, 2) + struct.pack(">H", 8443) \
            + struct.pack(">HH", 1, 3) + b"\x02h2"
        bad_svcb_msg = build_message(
            9, 0x8580, "www.example", 65,
            [rr("www.example", 65, 3600, bad_svcb_rdata)])
        alg_checks = []
        alg_messages = {}
        for alg, key in [(5, keys["rsa5"]), (8, keys["n3"]),
                         (10, keys["rsa10"]),
                         (13, keys["example"]),
                         (14, keys["p384"]),
                         (15, keys["sub"])]:
            good = alg_fixture_message(key)
            bad = alg_fixture_message(key, tamper=True)
            alg_messages[alg] = good
            alg_checks.append(f'''
    ref(&"alg{alg}_verdict", &verdict_of(
        &dns_parse_message_raw(&unhex(&"{good.hex()}")),
        &"www.alg.example", 1, now));
    ref(&"alg{alg}_tampered", &verdict_of(
        &dns_parse_message_raw(&unhex(&"{bad.hex()}")),
        &"www.alg.example", 1, now));''')
        expired13 = alg_fixture_message(keys["example"],
                                       expired=True)
        alg_checks.append(f'''
    ref(&"alg13_expired", &verdict_of(
        &dns_parse_message_raw(&unhex(&"{expired13.hex()}")),
        &"www.alg.example", 1, now));''')
        # Algorithm 16 with a fake key/signature (wave 12:
        # supported, so the verdict is bogus, not
        # indeterminate).
        fake_key = Key(16, b"\x01" * 57, lambda data: b"\x02" * 114)
        unsupported = alg_fixture_message(fake_key)
        denial_cases = [
            ("nsec_nxdomain", example, "nosuch.example", 1,
             "secure:nxdomain"),
            ("nsec_nodata", example, "www.example", 15,
             "secure:nodata"),
            ("nsec_no_ds", example, "plain.example", 43,
             "secure:no-ds"),
            ("nsec_wildcard_nodata", example, "x.wild.example",
             15, "secure:wildcard-nodata"),
            ("nsec_ent_nodata", example, "b.example", 16,
             "secure:nodata"),
            ("nsec3_nxdomain", n3, "nosuch.n3.example", 1,
             "secure:nxdomain"),
            ("nsec3_nodata", n3, "www.n3.example", 15,
             "secure:nodata"),
            ("nsec3_optout", n3, "opt.n3.example", 43,
             "insecure:opt-out-no-ds"),
        ]
        denial_checks = []
        for name, zone, qname, qtype, _want in denial_cases:
            message, rcode = denial_fixture(zone, qname, qtype)
            denial_checks.append(f'''
    let denial_{name} = dns_parse_message_raw(
        &unhex(&"{message.hex()}"));
    let verdict_{name} = dns_validate_denial(
        &denial_{name}.authorities, &keys_of(&denial_{name}),
        &dns_canonical_wire(&"{zone.apex}"),
        &dns_canonical_wire(&"{qname}"), {qtype}, {rcode},
        now);
    ref(&"denial_{name}", &(verdict_{name}.outcome + ":"
        + verdict_{name}.proof));''')
        # Bogus denial: flip a byte in the NXDOMAIN NSEC RRSIG.
        message, rcode = denial_fixture(example,
                                        "nosuch.example", 1)
        tampered = bytearray(message)
        tampered[-40] ^= 1
        denial_checks.append(f'''
    let denial_bogus = dns_parse_message_raw(
        &unhex(&"{bytes(tampered).hex()}"));
    let verdict_bogus = dns_validate_denial(
        &denial_bogus.authorities, &keys_of(&denial_bogus),
        &dns_canonical_wire(&"example"),
        &dns_canonical_wire(&"nosuch.example"), 1, 3, now);
    ref(&"denial_bogus", &verdict_bogus.outcome);''')
        # DoH offline responses.
        doh_body = build_message(
            0, 0x8180, "www.example", 1,
            [rr("www.example", 1, 300,
                socket.inet_aton("192.0.2.10"))])
        doh_ok = (b"HTTP/1.1 200 OK\r\nContent-Type: "
                  b"application/dns-message\r\nContent-Length: "
                  + str(len(doh_body)).encode()
                  + b"\r\n\r\n" + doh_body)
        chunk = ("%x\r\n" % len(doh_body)).encode() + doh_body \
            + b"\r\n0\r\n\r\n"
        doh_chunked = (b"HTTP/1.1 200 OK\r\nContent-Type: "
                       b"application/dns-message; charset=binary"
                       b"\r\nTransfer-Encoding: chunked\r\n\r\n"
                       + chunk)
        doh_404 = (b"HTTP/1.1 404 Not Found\r\nContent-Type: "
                   b"application/dns-message\r\n"
                   b"Content-Length: 0\r\n\r\n")
        doh_badtype = (b"HTTP/1.1 200 OK\r\nContent-Type: "
                       b"text/html\r\nContent-Length: "
                       + str(len(doh_body)).encode()
                       + b"\r\n\r\n" + doh_body)
        b32_input = bytes(range(20))
        fixtures = {
            "compressed": compressed.hex(),
            "svcb": svcb_msg.hex(),
            "bad_svcb": bad_svcb_msg.hex(),
            "b32_input": b32_input.hex(),
            "b32_text": base64.b32hexencode(b32_input)
                .decode().rstrip("=").lower(),
            "example_dnskey": keys["example"].dnskey_rdata.hex(),
            "unsupported": unsupported.hex(),
            "alg13": alg_messages[13].hex(),
            "doh_ok": doh_ok.hex(),
            "doh_chunked": doh_chunked.hex(),
            "doh_404": doh_404.hex(),
            "doh_badtype": doh_badtype.hex(),
            "alg_checks": "\n".join(alg_checks),
            "denial_checks": "\n".join(denial_checks),
        }
        src_path = td / "offline.yev"
        src_path.write_text(offline_program(import_path,
                                            fixtures))
        run([str(YEVC), "build", str(src_path), "-o",
             str(td / "offline")], cwd=ROOT)
        out = run([str(td / "offline")], cwd=ROOT)
        assert "OFFLINE" in out and "failed=0" in out, out[-3000:]
        refs = parse_refs(out)
        exact("type_nsec3", refs["type_nsec3"], "NSEC3")
        exact("type_from_name", refs["type_from_name"], "65")
        exact("type_from_generic", refs["type_from_generic"],
              "65280")
        exact("rcode_badcookie", refs["rcode_badcookie"],
              "BADCOOKIE")
        exact("compressed_answer", refs["compressed_answer"],
              "www.example:c000020a")
        exact("compressed_mx", refs["compressed_mx"],
              "000a" + canon_wire("example").hex())
        exact("svcb_params", refs["svcb_params"],
              "mandatory=alpn,port|alpn=h2,http/1.1|port=8443"
              "|ipv4hint=192.0.2.10|ipv6hint=2001:db8::10"
              "|dohpath=/dns-query{?dns}")
        exact("bitmap", refs["bitmap"],
              bitmap([1, 2, 6, 46, 47, 257]).hex())
        exact("bitmap_types", refs["bitmap_types"],
              "1,2,6,46,47,257")
        exact("ecs", refs["ecs"], "192.0.2.0/24/0")
        exact("edns_option_names", refs["edns_option_names"],
              "ECS,PADDING,EDE")
        exact("ipv6_bytes", refs["ipv6_bytes"],
              socket.inet_pton(socket.AF_INET6,
                               "2001:db8::ffff:192.0.2.1").hex())
        exact("candidates_ndots1", refs["candidates_ndots1"],
              "www.example|www.corp|www")
        exact("candidates_dotted", refs["candidates_dotted"],
              "www.sub|www.sub.example")
        exact("candidates_absolute", refs["candidates_absolute"],
              "www.example.")
        exact("backoff", refs["backoff"], "237,1648,5000")
        exact("b32hex", refs["b32hex"], fixtures["b32_text"])
        exact("b32hex_roundtrip", refs["b32hex_roundtrip"],
              b32_input.hex())
        exact("nsec3_hash", refs["nsec3_hash"],
              n3.hash_name("www.n3.example").hex())
        exact("key_tag", refs["key_tag"],
              str(keys["example"].key_tag))
        for digest_type, name in [(2, "sha256"), (1, "sha1"),
                                  (4, "sha384")]:
            ds = keys["example"].ds_rdata("example", digest_type)
            exact(f"ds_digest_{name}",
                  refs[f"ds_digest_{name}"], ds[4:].hex())
        for alg in (5, 8, 10, 13, 14, 15):
            exact(f"alg{alg}_verdict", refs[f"alg{alg}_verdict"],
                  "secure")
            exact(f"alg{alg}_tampered",
                  refs[f"alg{alg}_tampered"], "bogus")
        exact("alg13_expired", refs["alg13_expired"], "bogus")
        exact("alg16_verdict", refs["alg16_verdict"],
              "bogus")
        # Signed data reference: rebuild canonical bytes.
        key13 = keys["example"]
        head = struct.pack(">HBBIIIH", 1, 13, 3, 3600,
                           EXPIRATION, INCEPTION,
                           key13.key_tag) + canon_wire("alg.example")
        signed = head + canon_wire("www.alg.example") \
            + struct.pack(">HHIH", 1, 1, 3600, 4) \
            + socket.inet_aton("192.0.2.10")
        exact("signed_data", refs["signed_data"], signed.hex())
        for name, _zone, _qname, _qtype, want in denial_cases:
            exact(f"denial_{name}", refs[f"denial_{name}"], want)
        exact("denial_bogus", refs["denial_bogus"], "bogus")
        doh_query = build_message(0, 0x0100, "www.example", 1,
                                  edns=(1232, False))
        exact("doh_get_path", refs["doh_get_path"],
              "/dns-query?dns=" + base64.urlsafe_b64encode(
                  doh_query).decode().rstrip("="))

        # ---- network peers ----
        auth = TcpDnsPeer(
            lambda q: authoritative_answer(zones, q))
        auth.start()
        servfail = TcpDnsPeer(
            lambda q: build_message(
                struct.unpack(">H", q[:2])[0], 0x8182,
                parse_question(q)[0], parse_question(q)[1]),
            bind="127.0.0.2", port=auth.port)
        servfail.start()
        axfr_records = []
        axfr_records += example.rrset("example", 6)
        axfr_records += example.rrset("www.example", 1)
        axfr_records += example.rrset("mail.example", 1)
        soa = example.rrset("example", 6)
        def axfr_handler(query):
            mid = struct.unpack(">H", query[:2])[0]
            qname, qtype, _ = parse_question(query)
            return [
                build_message(mid, 0x8580, qname, qtype,
                              axfr_records[:2]),
                build_message(mid, 0x8580, qname, qtype,
                              axfr_records[2:] + soa),
            ]
        axfr_peer = TcpDnsPeer(axfr_handler)
        axfr_peer.start()
        ca_pem, other_ca_pem = make_certs(td)
        dot_peer = TlsPeer(td, "dot",
                           lambda q: authoritative_answer(
                               zones, q))
        dot_peer.start()
        dot_noalpn = TlsPeer(td, None,
                             lambda q: authoritative_answer(
                                 zones, q))
        dot_noalpn.start()
        def doh_handler(request):
            head, _, body = request.partition(b"\r\n\r\n")
            first = head.split(b"\r\n")[0].decode()
            if first.startswith("GET"):
                target = first.split(" ")[1]
                encoded = target.split("dns=")[1]
                query = base64.urlsafe_b64decode(
                    encoded + "=" * (-len(encoded) % 4))
            else:
                query = body
            response = authoritative_answer(zones, query)
            return (b"HTTP/1.1 200 OK\r\nContent-Type: "
                    b"application/dns-message\r\n"
                    b"Content-Length: "
                    + str(len(response)).encode()
                    + b"\r\nConnection: close\r\n\r\n" + response)
        doh_peer = TlsPeer(td, "http/1.1", doh_handler,
                           mode="http")
        doh_peer.start()
        serve_port = free_port()
        params = {
            "auth_port": auth.port,
            "axfr_port": axfr_peer.port,
            "dot_port": dot_peer.port,
            "dot_noalpn_port": dot_noalpn.port,
            "doh_port": doh_peer.port,
            "serve_port": serve_port,
            "example_ds": keys["example"].ds_rdata(
                "example", 2).hex(),
            "n3_ds": keys["n3"].ds_rdata("n3.example", 2).hex(),
            "ca_pem": ca_pem,
            "other_ca_pem": other_ca_pem,
        }
        net_path = td / "network.yev"
        net_path.write_text(network_program(import_path, params))
        run([str(YEVC), "build", str(net_path), "-o",
             str(td / "network")], cwd=ROOT)
        proc = subprocess.Popen([str(td / "network")],
                                stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT,
                                text=True, cwd=ROOT)
        # Client for dns_serve_once_tcp: retry until served.
        served_answer = None
        deadline = time.time() + 60
        query = build_message(0x3333, 0x0100, "served.example",
                              1, edns=(512, False))
        while time.time() < deadline and served_answer is None:
            try:
                with socket.create_connection(
                        ("127.0.0.1", serve_port), timeout=2) as s:
                    s.sendall(struct.pack(">H", len(query))
                              + query)
                    buffer = b""
                    while len(buffer) < 2:
                        chunk = s.recv(65536)
                        if not chunk:
                            break
                        buffer += chunk
                    if len(buffer) >= 2:
                        wanted = struct.unpack(
                            ">H", buffer[:2])[0]
                        while len(buffer) < 2 + wanted:
                            chunk = s.recv(65536)
                            if not chunk:
                                break
                            buffer += chunk
                        if len(buffer) >= 2 + wanted:
                            served_answer = buffer[2:2 + wanted]
            except OSError:
                time.sleep(0.2)
        out, _ = proc.communicate(timeout=120)
        if proc.returncode != 0:
            print(out[-8000:])
            sys.exit(1)
        assert "NETWORK" in out and "failed=0" in out, out[-3000:]
        refs = parse_refs(out)
        exact("lookup_host", refs["lookup_host"],
              "192.0.2.10|2001:db8::10")
        exact("lookup_mx", refs["lookup_mx"], "mail.example")
        exact("lookup_srv", refs["lookup_srv"],
              "10 5 5060 sip.example")
        exact("lookup_txt", refs["lookup_txt"], "helloworld")
        exact("reverse_name", refs["reverse_name"],
              "10.2.0.192.in-addr.arpa")
        exact("axfr", refs["axfr"],
              f"true:{len(axfr_records) + len(soa)}:2")
        for name, want in [
                ("validated_www", "secure"),
                ("validated_plain_insecure", "insecure"),
                ("validated_bad_bogus", "bogus"),
                ("validated_old_bogus", "bogus"),
                ("validated_nxdomain", "secure"),
                ("validated_nodata", "secure"),
                ("validated_wildcard", "secure"),
                ("validated_cname", None),
                ("validated_ext_cname", None),
                ("validated_ds", "secure"),
                ("validated_n3_www", "secure"),
                ("validated_n3_nxdomain", "secure"),
                ("validated_n3_optout_insecure", "insecure"),
                ("validated_outside_anchor", "indeterminate")]:
            if want is not None:
                exact(name + " [" + refs[name] + "]",
                      refs[name].split(":")[0], want)
        exact("validated_cname [" + refs["validated_cname"]
              + "]", refs["validated_cname"].split(":")[0],
              "secure")
        exact("validated_ext_cname ["
              + refs["validated_ext_cname"] + "]",
              refs["validated_ext_cname"].split(":")[0],
              "secure")
        sub_outcome = refs["validated_sub"].split(":")[0]
        chain_len = refs["validated_sub"].rsplit("|", 1)[1]
        exact("validated_sub", sub_outcome, "secure")
        exact("validated_sub_chain", int(chain_len) >= 3, True)
        exact("serve_once_tcp", refs["serve_once_tcp"], "true")
        exact("serve_answer_present", served_answer is not None,
              True)
        if served_answer:
            mid = struct.unpack(">H", served_answer[:2])[0]
            exact("serve_answer_id", mid, 0x3333)
            exact("serve_answer_ip",
                  socket.inet_aton("192.0.2.55") in served_answer,
                  True)
        exact("dot_alpn_negotiated",
              "dot" in dot_peer.negotiated, True)
        exact("doh_alpn_negotiated",
              "http/1.1" in doh_peer.negotiated, True)

        # ---- UDP (post-merge only) ----
        if post_merge:
            slow_state = {"count": 0}
            def udp_handler(query):
                qname, qtype, _ = parse_question(query)
                if qname.lower() == "slow.example":
                    slow_state["count"] += 1
                    if slow_state["count"] == 1:
                        return None  # drop: force timeout+retry
                    mid = struct.unpack(">H", query[:2])[0]
                    return build_message(
                        mid, 0x8180, qname, qtype,
                        [rr(qname, 1, 60,
                            socket.inet_aton("192.0.2.77"))])
                return authoritative_answer(zones, query)
            udp_peer = UdpDnsPeer(udp_handler)
            udp_peer.start()
            tc_port = free_port()
            def tc_udp_handler(query):
                mid = struct.unpack(">H", query[:2])[0]
                qname, qtype, _ = parse_question(query)
                return build_message(mid, 0x8380, qname, qtype)
            tc_udp = UdpDnsPeer(tc_udp_handler)
            # Rebind UDP peer to tc_port for same-port TCP peer.
            tc_udp.sock.close()
            tc_udp.sock = socket.socket(socket.AF_INET,
                                        socket.SOCK_DGRAM)
            tc_udp.sock.bind(("127.0.0.1", tc_port))
            tc_udp.port = tc_port
            tc_udp.start()
            tc_tcp = TcpDnsPeer(
                lambda q: authoritative_answer(zones, q),
                port=tc_port)
            tc_tcp.start()
            def slow_tcp_handler(query):
                time.sleep(2)
                return authoritative_answer(zones, query)
            slow_tcp = TcpDnsPeer(slow_tcp_handler)
            slow_tcp.start()
            serve_udp_port = free_port()
            udp_params = {
                "udp_port": udp_peer.port,
                "tc_port": tc_port,
                "slow_tcp_port": slow_tcp.port,
                "serve_udp_port": serve_udp_port,
            }
            udp_path = td / "udp.yev"
            udp_path.write_text(udp_program(import_path,
                                            udp_params))
            run([str(YEVC), "build", str(udp_path), "-o",
                 str(td / "udp")], cwd=ROOT)
            proc = subprocess.Popen([str(td / "udp")],
                                    stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT,
                                    text=True, cwd=ROOT)
            served_udp = None
            deadline = time.time() + 60
            query = build_message(0x4444, 0x0100,
                                  "served.example", 1)
            client = socket.socket(socket.AF_INET,
                                   socket.SOCK_DGRAM)
            client.settimeout(2)
            client.connect(("127.0.0.1", serve_udp_port))
            while time.time() < deadline and served_udp is None:
                try:
                    client.send(query)
                    data = client.recv(65536)
                    served_udp = data
                except OSError:
                    time.sleep(0.2)
            out, _ = proc.communicate(timeout=120)
            if proc.returncode != 0:
                print(out[-8000:])
                sys.exit(1)
            assert "UDP" in out and "failed=0" in out, out[-3000:]
            refs = parse_refs(out)
            exact("serve_once_udp", refs["serve_once_udp"],
                  "true")
            exact("serve_udp_answer",
                  served_udp is not None
                  and socket.inet_aton("192.0.2.56")
                  in served_udp, True)
        else:
            print("UDP checks skipped (pre-merge): udp resolve,"
                  " TC fallback, policy timeout/retry, tcp"
                  " timeout, serve_once_udp")
    print(f"check_deepen11_dns PASSED ({mode}, "
          f"{REF_COUNT[0]} REF comparisons)")


if __name__ == "__main__":
    main()
