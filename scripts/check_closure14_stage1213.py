#!/usr/bin/env python3
"""Closure batch 14 (stages 12-13) checks.

Independent references share no code with the YEV
implementation: signed-zone records are parsed from
wire bytes with struct, every RRSIG is verified with a
pure-Python Ed25519 verifier (RFC 8032 curve math over
hashlib SHA-512) against canonical signed data rebuilt
in Python (RFC 4034 5.3.2), key tags and DS digests are
recomputed with hashlib, the NSEC chain order is
checked with a Python canonical-name comparator
(RFC 4034 6.1) including empty non-terminals, wildcard
and delegation handling, and Plus Code shorten/recover
is compared against a Python model of the published
Open Location Code algorithm plus its published Zurich
example. The outside-developer example is built and run.
"""
import hashlib
import math
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = Path(os.environ.get("YEVC", "/nonexistent/yevc"))
if not YEVC.exists():
    for candidate in (ROOT / "target" / "release" / "yevc",
                      ROOT / "target" / "debug" / "yevc",
                      ROOT.parent / "yev" / "target"
                      / "release" / "yevc"):
        if candidate.exists():
            YEVC = candidate
            break
CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} {name}"
          + (f" -- {detail}" if detail and not cond else ""))
    return cond


def tmp_parent():
    if os.environ.get("TMPDIR"):
        return None
    parent = ROOT / "target" / "check-tmp"
    parent.mkdir(parents=True, exist_ok=True)
    return str(parent)


# ---- independent DNS wire helpers ----

def enc_name(name):
    out = b""
    for label in name.rstrip(".").split("."):
        if label:
            out += bytes([len(label)]) + label.encode()
    return out + b"\x00"


def parse_name(msg, pos):
    labels = []
    while True:
        length = msg[pos]
        if length == 0:
            return ".".join(labels), pos + 1
        labels.append(
            msg[pos + 1:pos + 1 + length].decode(
                "latin-1"))
        pos += 1 + length


def parse_record(wire):
    name, pos = parse_name(wire, 0)
    rtype, rclass, ttl, rdlen = struct.unpack(
        ">HHIH", wire[pos:pos + 10])
    pos += 10
    rdata = wire[pos:pos + rdlen]
    assert pos + rdlen == len(wire), "trailing bytes"
    return {"name": name, "name_wire": wire[:pos - 10],
            "type": rtype, "class": rclass, "ttl": ttl,
            "rdata": rdata}


def canonical_key(name_wire):
    """RFC 4034 6.1 ordering key: labels from the root
    outward, each label compared as an unsigned byte
    string where a missing octet sorts first (Python
    bytes comparison already has that property)."""
    labels, pos = [], 0
    while name_wire[pos] != 0:
        length = name_wire[pos]
        labels.append(
            name_wire[pos + 1:pos + 1 + length].lower())
        pos += 1 + length
    return list(reversed(labels))


def key_tag(rdata):
    acc = 0
    for i, b in enumerate(rdata):
        acc += (b << 8) if i % 2 == 0 else b
    acc += (acc >> 16) & 0xFFFF
    return acc & 0xFFFF


def parse_bitmap(data):
    types, pos = [], 0
    while pos < len(data):
        window, length = data[pos], data[pos + 1]
        for i in range(length):
            byte = data[pos + 2 + i]
            for bit in range(8):
                if byte & (0x80 >> bit):
                    types.append(window * 256 + i * 8 + bit)
        pos += 2 + length
    return types


# ---- pure-Python Ed25519 verification (RFC 8032) ----

_Q = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _Q - 2, _Q)) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)


def _xrecover(y):
    xx = (y * y - 1) * pow(_D * y * y + 1, _Q - 2, _Q)
    x = pow(xx, (_Q + 3) // 8, _Q)
    if (x * x - xx) % _Q != 0:
        x = (x * _I) % _Q
    if x % 2 != 0:
        x = _Q - x
    return x


_By = (4 * pow(5, _Q - 2, _Q)) % _Q
_B = (_xrecover(_By), _By)


def _edwards(p, q):
    x1, y1 = p
    x2, y2 = q
    denom = pow(1 + _D * x1 * x2 * y1 * y2, _Q - 2, _Q)
    x3 = (x1 * y2 + x2 * y1) * denom % _Q
    denom = pow(1 - _D * x1 * x2 * y1 * y2, _Q - 2, _Q)
    y3 = (y1 * y2 + x1 * x2) * denom % _Q
    return x3, y3


def _scalarmult(p, e):
    if e == 0:
        return 0, 1
    q = _scalarmult(p, e // 2)
    q = _edwards(q, q)
    if e & 1:
        q = _edwards(q, p)
    return q


def _decode_point(data):
    y = int.from_bytes(data, "little") & ((1 << 255) - 1)
    sign = data[31] >> 7
    x = _xrecover(y)
    if x % 2 != sign:
        x = _Q - x
    return x, y


def ed25519_verify(public_key, message, signature):
    if len(public_key) != 32 or len(signature) != 64:
        return False
    r_point = _decode_point(signature[:32])
    a_point = _decode_point(public_key)
    s = int.from_bytes(signature[32:], "little")
    if s >= _L:
        return False
    h = int.from_bytes(
        hashlib.sha512(signature[:32] + public_key
                       + message).digest(), "little")
    return _scalarmult(_B, s) == _edwards(
        r_point, _scalarmult(a_point, h))


# ---- independent Open Location Code model ----

OLC_ALPHABET = "23456789CFGHJMPQRVWX"
OLC_RESOLUTIONS = [20.0, 1.0, 0.05, 0.0025, 0.000125]


def olc_encode(lat, lon, length=10):
    lat = min(lat, 90.0 - 1e-7) if lat >= 90 else lat
    lat += 90.0
    lon = (lon + 180.0) % 360.0
    code, digits = "", 0
    for res in OLC_RESOLUTIONS:
        if digits >= length:
            break
        lat_digit = int(lat / res)
        lon_digit = int(lon / res)
        code += OLC_ALPHABET[lat_digit]
        code += OLC_ALPHABET[lon_digit]
        lat -= lat_digit * res
        lon -= lon_digit * res
        digits += 2
        if digits == 8 and length > 8:
            code += "+"
    if length <= 8:
        return code.ljust(8, "0") + "+"
    lat_res = lon_res = 0.000125
    while digits < length:
        lat_res /= 5.0
        lon_res /= 4.0
        row = min(int(lat / lat_res), 4)
        col = min(int(lon / lon_res), 3)
        code += OLC_ALPHABET[row * 4 + col]
        lat -= row * lat_res
        lon -= col * lon_res
        digits += 1
    return code


def olc_decode_centre(code):
    digits = [OLC_ALPHABET.index(c) for c in code
              if c not in "+0"]
    lat, lon = -90.0, -180.0
    lat_res = lon_res = 20.0
    pair = 0
    while pair < 5 and pair * 2 + 1 < len(digits):
        lat_res = lon_res = OLC_RESOLUTIONS[pair]
        lat += digits[pair * 2] * lat_res
        lon += digits[pair * 2 + 1] * lon_res
        pair += 1
    index = pair * 2
    while index < len(digits):
        lat_res /= 5.0
        lon_res /= 4.0
        lat += (digits[index] // 4) * lat_res
        lon += (digits[index] % 4) * lon_res
        index += 1
    return lat + lat_res / 2, lon + lon_res / 2


def olc_shorten(code, ref_lat, ref_lon):
    centre_lat, centre_lon = olc_decode_centre(code)
    range_ = max(abs(ref_lat - centre_lat),
                 abs(ref_lon - centre_lon))
    for i in range(4, 0, -1):
        precision = OLC_RESOLUTIONS[i - 1]
        if range_ < precision * 0.3:
            return code[i * 2:]
    return ""


def olc_recover(code, ref_lat, ref_lon):
    if code.index("+") == 8:
        return code
    ref_lat = max(-90.0, min(90.0, ref_lat))
    ref_lon = (ref_lon + 180.0) % 360.0 - 180.0
    digits_to_recover = 8 - code.index("+")
    prefix_precision = 20.0 ** (2 - digits_to_recover // 2)
    recovered = (olc_encode(ref_lat, ref_lon, 10)
                 [:digits_to_recover] + code)
    lat, lon = olc_decode_centre(recovered)
    if lat - ref_lat > prefix_precision / 2 \
            and lat - prefix_precision > -90:
        lat -= prefix_precision
    elif lat - ref_lat < -prefix_precision / 2 \
            and lat + prefix_precision < 90:
        lat += prefix_precision
    if lon - ref_lon > prefix_precision / 2:
        lon -= prefix_precision
    elif lon - ref_lon < -prefix_precision / 2:
        lon += prefix_precision
    length = len([c for c in recovered if c != "+"])
    return olc_encode(lat, lon, length)


YEV_PROGRAM = r'''
import "std/dns_signing14.yev";
import "std/maps_pluscode14.yev";

fn kv_int(label: &String, value: Int) -> Unit {
    println(label);
    println(value);
}
fn kv_bool(label: &String, value: Bool) -> Unit {
    println(label);
    println(value);
}
fn kv_str(label: &String, value: &String) -> Unit {
    println(label);
    println(value);
}
fn seed_bytes(first: Int) -> String {
    var out = "";
    var i = 0;
    while i < 32 {
        out += byte_string((first + i) & 255);
        i = i + 1;
    }
    return out;
}

fn main() -> Int {
    let inception = 1700000000;
    let expiration = inception + 14 * 86400;
    let ksk = dns14_key_from_seed(&"example.com",
        &seed_bytes(1), true, 3600);
    let zsk = dns14_key_from_seed(&"example.com",
        &seed_bytes(101), false, 3600);
    kv_bool(&"ksk_ok", ksk.ok);
    kv_int(&"ksk_flags", ksk.flags);
    kv_int(&"zsk_flags", zsk.flags);
    kv_int(&"ksk_keytag", ksk.key_tag);
    kv_int(&"zsk_keytag", zsk.key_tag);
    kv_str(&"ksk_pubkey_hex", &dns_hex(&ksk.public_key));
    kv_str(&"zsk_pubkey_hex", &dns_hex(&zsk.public_key));
    kv_str(&"ksk_dnskey_hex",
           &dns_hex(&dns_record_wire(&ksk.dnskey)));
    let view = dns14_key_public_view(&ksk);
    kv_bool(&"public_view_has_no_seed",
        dns_hex(&ksk.seed).len() > 0
        && view.len() > 0);
    // The seed hex itself must not appear in the view:
    // checked in Python against the known seed bytes.
    kv_str(&"ksk_public_view", &view);
    kv_bool(&"bad_seed_refused",
        !dns14_key_from_seed(&"example.com", &"short",
                             true, 3600).ok);
    kv_bool(&"bad_zone_refused",
        !dns14_key_from_seed(&"bad..name",
                             &seed_bytes(7), true, 3600).ok);

    let ds256 = dns14_ds_record(&ksk, 2, 3600);
    let ds384 = dns14_ds_record(&ksk, 4, 3600);
    kv_str(&"ds256_hex",
           &dns_hex(&dns_record_wire(&ds256)));
    kv_str(&"ds384_hex",
           &dns_hex(&dns_record_wire(&ds384)));
    kv_int(&"ds_sha1_refused_len",
           dns14_ds_record(&ksk, 1, 3600).name_wire.len());
    kv_str(&"cds_hex", &dns_hex(&dns_record_wire(
        &dns14_cds_record(&ksk, 2, 3600))));
    kv_str(&"cdnskey_hex", &dns_hex(&dns_record_wire(
        &dns14_cdnskey_record(&ksk))));
    kv_str(&"cds_delete_hex", &dns_hex(&dns_record_wire(
        &dns14_cds_delete_record(&"example.com", 3600))));
    kv_str(&"cdnskey_delete_hex",
           &dns_hex(&dns_record_wire(
               &dns14_cdnskey_delete_record(
                   &"example.com", 3600))));
    let revoked = dns14_key_revoked(&ksk);
    kv_int(&"revoked_flags", revoked.flags);
    kv_int(&"revoked_keytag", revoked.key_tag);
    kv_bool(&"revoked_detected",
            dns14_key_is_revoked(&revoked));

    // Zone: apex, www A+AAAA, mail, wildcard, an empty
    // non-terminal (sub), a delegation with DS + glue,
    // and a stale RRSIG that must be regenerated away.
    var zone = dns12_zone_new(&"example.com",
        &"ns1.example.com", &"hostmaster.example.com",
        2026122601, 3600);
    dns12_zone_add(&mut zone, &dns_make_record(
        &"example.com", DNS_TYPE_NS, 3600,
        &dns_rdata_name(&"ns1.example.com")));
    dns12_zone_add(&mut zone, &dns_make_record(
        &"example.com", DNS_TYPE_MX, 3600,
        &dns_rdata_mx(10, &"mail.example.com")));
    dns12_zone_add(&mut zone, &dns_make_record(
        &"www.example.com", DNS_TYPE_A, 300,
        &dns_rdata_a(&"192.0.2.1")));
    dns12_zone_add(&mut zone, &dns_make_record(
        &"www.example.com", DNS_TYPE_AAAA, 300,
        &dns_rdata_aaaa(&"2001:db8::1")));
    dns12_zone_add(&mut zone, &dns_make_record(
        &"mail.example.com", DNS_TYPE_A, 300,
        &dns_rdata_a(&"192.0.2.2")));
    var wild = dns_make_record(&"\\052.example.com",
        DNS_TYPE_A, 300, &dns_rdata_a(&"192.0.2.99"));
    wild.name_wire = dns12_name_wire(&"*.example.com");
    dns12_zone_add(&mut zone, &wild);
    dns12_zone_add(&mut zone, &dns_make_record(
        &"deep.sub.example.com", DNS_TYPE_TXT, 300,
        &dns_rdata_txt(&["hello"])));
    dns12_zone_add(&mut zone, &dns_make_record(
        &"child.example.com", DNS_TYPE_NS, 3600,
        &dns_rdata_name(&"ns1.child.example.com")));
    var child_ds_rdata = dns_u16be(12345)
        + byte_string(15) + byte_string(2);
    var di = 0;
    while di < 32 {
        child_ds_rdata += byte_string(di);
        di = di + 1;
    }
    dns12_zone_add(&mut zone, &dns_make_record(
        &"child.example.com", DNS_TYPE_DS, 3600,
        &child_ds_rdata));
    dns12_zone_add(&mut zone, &dns_make_record(
        &"ns1.child.example.com", DNS_TYPE_A, 3600,
        &dns_rdata_a(&"192.0.2.53")));
    dns12_zone_add(&mut zone, &dns_make_record(
        &"www.example.com", DNS_TYPE_RRSIG, 300,
        &"stale-stale-stale-stale"));

    let signed = dns14_sign_zone(&zone, &ksk, &zsk,
                                 inception, expiration);
    kv_bool(&"sign_ok", signed.ok);
    kv_str(&"sign_error", &signed.error);
    kv_int(&"records_count", signed.records.len());
    kv_int(&"nsec_count", signed.nsec_count);
    kv_int(&"rrsig_count", signed.rrsig_count);
    kv_int(&"ds_count", signed.ds_records.len());
    var i = 0;
    while i < signed.records.len() {
        kv_str(&("rec_" + to_string(i)),
               &dns_hex(&dns_record_wire(
                   &signed.records[i])));
        i = i + 1;
    }

    // Refusals.
    let other_key = dns14_key_from_seed(&"other.example",
        &seed_bytes(55), false, 3600);
    kv_bool(&"wrong_zone_key_refused",
        !dns14_sign_zone(&zone, &ksk, &other_key,
                         inception, expiration).ok);
    kv_bool(&"revoked_signer_refused",
        !dns14_sign_zone(&zone, &ksk,
                         &dns14_key_revoked(&zsk),
                         inception, expiration).ok);
    kv_bool(&"bad_window_refused",
        !dns14_sign_zone(&zone, &ksk, &zsk,
                         expiration, inception).ok);
    var mixed: List<DnsRawRecord> = [
        dns_make_record(&"www.example.com", DNS_TYPE_A,
                        300, &dns_rdata_a(&"192.0.2.1")),
        dns_make_record(&"www.example.com", DNS_TYPE_A,
                        600, &dns_rdata_a(&"192.0.2.2"))
    ];
    kv_int(&"mixed_ttl_refused_len",
        dns14_rrsig_sign(&mixed, &zsk, inception,
                         expiration).name_wire.len());
    var outside: List<DnsRawRecord> = [
        dns_make_record(&"www.other.example", DNS_TYPE_A,
                        300, &dns_rdata_a(&"192.0.2.1"))
    ];
    kv_int(&"outside_rrset_refused_len",
        dns14_rrsig_sign(&outside, &zsk, inception,
                         expiration).name_wire.len());

    // Validator verdicts on the signed www A RRset.
    var www: List<DnsRawRecord> = [];
    var www_sigs: List<DnsRawRecord> = [];
    i = 0;
    while i < signed.records.len() {
        if &signed.records[i].name == &"www.example.com"
            && signed.records[i].rtype == DNS_TYPE_A {
            www.push(dns_clone_raw_record(
                &signed.records[i]));
        }
        if &signed.records[i].name == &"www.example.com"
            && signed.records[i].rtype == DNS_TYPE_RRSIG {
            let parsed = dns_parse_rrsig(
                &signed.records[i]);
            if parsed.ok && parsed.covered == DNS_TYPE_A {
                www_sigs.push(dns_clone_raw_record(
                    &signed.records[i]));
            }
        }
        i = i + 1;
    }
    kv_str(&"verdict_secure", &dns_validate_rrset(
        &www, &www_sigs, &signed.dnskeys,
        inception + 3600).outcome);
    kv_str(&"verdict_expired", &dns_validate_rrset(
        &www, &www_sigs, &signed.dnskeys,
        expiration + 3600).outcome);

    // Windows and rollover timers.
    kv_int(&"seconds_left",
           dns14_signature_seconds_left(expiration,
                                        inception));
    kv_bool(&"resign_due_inside_margin",
            dns14_resign_due(expiration,
                             expiration - 86400, 172800));
    kv_bool(&"resign_not_due_outside_margin",
            dns14_resign_due(expiration, inception,
                             172800));
    kv_int(&"inception_backdated",
           dns14_inception_for(inception, 3600));
    let zroll = dns14_zsk_rollover(1000000, 3600, 86400);
    kv_int(&"zsk_activate", zroll.activate_at);
    kv_int(&"zsk_retire", zroll.retire_old_at);
    kv_int(&"zsk_remove", zroll.remove_old_at);
    let kroll = dns14_ksk_rollover(1000000, 3600, 172800);
    kv_int(&"ksk_submit_ds", kroll.activate_at);
    kv_int(&"ksk_retire", kroll.retire_old_at);
    kv_int(&"ksk_remove", kroll.remove_old_at);
    kv_bool(&"rollover_negative_ttl_refused",
            !dns14_zsk_rollover(0, 0 - 1, 10).ok);

    // ---- Plus Codes ----
    let zurich = MapsPoint { lat: 47.365590,
                             lon: 8.524997 };
    let full = maps_plus_code_encode(&zurich, 10);
    kv_str(&"olc_full", &full);
    kv_str(&"olc_shorten_near", &maps14_plus_code_shorten(
        &full, &MapsPoint { lat: 47.5, lon: 8.5 }));
    kv_str(&"olc_shorten_centre",
        &maps14_plus_code_shorten(&full, &zurich));
    kv_str(&"olc_shorten_far", &maps14_plus_code_shorten(
        &full, &MapsPoint { lat: 40.0, lon: 0.0 }));
    kv_str(&"olc_recover", &maps14_plus_code_recover_nearest(
        &"9G8F+6X", &MapsPoint { lat: 47.4, lon: 8.6 }));
    kv_str(&"olc_recover_8f",
        &maps14_plus_code_recover_nearest(
            &"8F+6X", &MapsPoint { lat: 47.4, lon: 8.6 }));
    kv_str(&"olc_recover_full_itself",
        &maps14_plus_code_recover_nearest(
            &full, &MapsPoint { lat: 0.0, lon: 0.0 }));
    kv_str(&"olc_recover_lowercase",
        &maps14_plus_code_recover_nearest(
            &"9g8f+6x", &MapsPoint { lat: 47.4,
                                     lon: 8.6 }));
    kv_str(&"olc_shorten_padded_refused",
        &maps14_plus_code_shorten(
            &"8FVC0000+", &zurich));
    kv_str(&"olc_recover_invalid",
        &maps14_plus_code_recover_nearest(
            &"9G8F+6", &zurich));
    // Reference across a prefix boundary: the short
    // code's cell sits in the neighbouring 1-degree
    // block, so recovery must shift by one step.
    let boundary_full = maps_plus_code_encode(
        &MapsPoint { lat: 47.9999, lon: 8.9999 }, 10);
    kv_str(&"olc_boundary_full", &boundary_full);
    kv_str(&"olc_boundary_short",
        &maps14_plus_code_shorten(&boundary_full,
            &MapsPoint { lat: 47.9999, lon: 8.9999 }));
    kv_str(&"olc_boundary_recover",
        &maps14_plus_code_recover_nearest(
            &maps14_plus_code_shorten(&boundary_full,
                &MapsPoint { lat: 47.9999, lon: 8.9999 }),
            &MapsPoint { lat: 48.0001, lon: 9.0001 }));
    // Antimeridian: reference just west of -180.
    let fiji = maps_plus_code_encode(
        &MapsPoint { lat: 0.0 - 17.7134, lon: 178.0650 },
        10);
    kv_str(&"olc_fiji_full", &fiji);
    kv_str(&"olc_fiji_short", &maps14_plus_code_shorten(
        &fiji, &MapsPoint { lat: 0.0 - 17.7, lon: 178.1 }));
    kv_str(&"olc_fiji_recover",
        &maps14_plus_code_recover_nearest(
            &maps14_plus_code_shorten(&fiji,
                &MapsPoint { lat: 0.0 - 17.7,
                             lon: 178.1 }),
            &MapsPoint { lat: 0.0 - 17.75, lon: 178.0 }));
    // Classification table.
    kv_bool(&"olc_valid_full",
            maps14_plus_code_is_valid(&"8FVC9G8F+6X"));
    kv_bool(&"olc_valid_short",
            maps14_plus_code_is_valid(&"9G8F+6X"));
    kv_bool(&"olc_valid_padded",
            maps14_plus_code_is_valid(&"8FVC0000+"));
    kv_bool(&"olc_invalid_first_lat",
            maps14_plus_code_is_valid(&"XFFFFFFF+FF"));
    kv_bool(&"olc_invalid_first_lon",
            maps14_plus_code_is_valid(&"8XFFFFFF+FF"));
    kv_bool(&"olc_invalid_odd_separator",
            maps14_plus_code_is_valid(&"9G8+6X"));
    kv_bool(&"olc_invalid_single_after",
            maps14_plus_code_is_valid(&"9G8F+6"));
    kv_bool(&"olc_invalid_padding_short",
            maps14_plus_code_is_valid(&"9G00+6X"));
    kv_bool(&"olc_invalid_chars",
            maps14_plus_code_is_valid(&"9G8F+6!"));
    kv_bool(&"olc_is_short",
            maps14_plus_code_is_short(&"9G8F+6X"));
    kv_bool(&"olc_is_full",
            maps14_plus_code_is_full(&"8FVC9G8F+6X"));
    kv_int(&"olc_length_full",
           maps14_plus_code_length(&"8FVC9G8F+6X"));
    kv_int(&"olc_length_short",
           maps14_plus_code_length(&"9G8F+6X"));
    let area = maps14_plus_code_area(&full);
    kv_bool(&"olc_area_ok", area.ok);
    kv_int(&"olc_area_length", area.length);
    // Bounds scaled to integer micro-degrees.
    kv_int(&"olc_area_south_udeg",
           toInt(area.south_lat * 1000000.0));
    kv_int(&"olc_area_north_udeg",
           toInt(area.north_lat * 1000000.0));
    kv_int(&"olc_area_west_udeg",
           toInt(area.west_lon * 1000000.0));
    kv_int(&"olc_area_east_udeg",
           toInt(area.east_lon * 1000000.0));
    kv_bool(&"olc_contains_centre",
            maps14_plus_code_contains(&full, &zurich));
    kv_bool(&"olc_contains_far",
            maps14_plus_code_contains(&full,
                &MapsPoint { lat: 48.0, lon: 9.0 }));
    return 0;
}
'''


def build_yev(td, name, source):
    src = ROOT / f".closure14-{name}.yev"
    src.write_text(source)
    out = Path(td) / name
    try:
        built = subprocess.run(
            [str(YEVC), "build", str(src), "-o", str(out)],
            capture_output=True, text=True, timeout=300)
        if built.returncode != 0:
            return None, built.stderr
        return out, ""
    finally:
        src.unlink(missing_ok=True)


def main():
    with tempfile.TemporaryDirectory(
            dir=tmp_parent()) as td:
        client, err = build_yev(td, "client", YEV_PROGRAM)
        if not check("yev program builds",
                     client is not None, err[-2000:]):
            return 1
        ran = subprocess.run([str(client)],
                             capture_output=True, text=True,
                             timeout=120)
        if not check("yev program runs",
                     ran.returncode == 0,
                     (ran.stderr + ran.stdout)[-2000:]):
            return 1
        example_bin = Path(td) / "example"
        built = subprocess.run(
            [str(YEVC), "build",
             str(ROOT / "examples"
                 / "stage1213_closure14.yev"),
             "-o", str(example_bin)],
            capture_output=True, text=True, timeout=300)
        example_lines = []
        if built.returncode == 0:
            example_ran = subprocess.run(
                [str(example_bin)], capture_output=True,
                text=True, timeout=60)
            example_lines = \
                example_ran.stdout.strip().splitlines()
    lines = ran.stdout.strip().splitlines()
    values = {}
    for i in range(0, len(lines) - 1, 2):
        values[lines[i]] = lines[i + 1]

    def iv(name):
        return int(values[name])

    def bv(name):
        return values[name] == "true"

    def hx(name):
        return bytes.fromhex(values[name])

    # ---- keys ----
    check("ksk/zsk flags", iv("ksk_flags") == 257
          and iv("zsk_flags") == 256)
    dnskey = parse_record(hx("ksk_dnskey_hex"))
    check("dnskey rdata shape",
          dnskey["type"] == 48
          and dnskey["rdata"][:4]
          == struct.pack(">HBB", 257, 3, 15)
          and dnskey["rdata"][4:].hex()
          == values["ksk_pubkey_hex"])
    check("key tags recomputed",
          iv("ksk_keytag") == key_tag(dnskey["rdata"]))
    seed_hex = bytes((1 + i) & 255
                     for i in range(32)).hex()
    check("public view carries no seed",
          seed_hex not in values["ksk_public_view"]
          and values["ksk_pubkey_hex"]
          in values["ksk_public_view"])
    check("bad seed / zone refused",
          bv("bad_seed_refused") and bv("bad_zone_refused"))
    check("revoked flags/keytag",
          iv("revoked_flags") == 257 | 128
          and bv("revoked_detected"))

    # ---- DS / CDS / CDNSKEY ----
    owner_wire = enc_name("example.com")
    for label, digest_type, hasher in (
            ("ds256_hex", 2, hashlib.sha256),
            ("ds384_hex", 4, hashlib.sha384)):
        ds = parse_record(hx(label))
        expected = hasher(owner_wire
                          + dnskey["rdata"]).digest()
        check(f"DS digest type {digest_type}",
              ds["type"] == 43
              and struct.unpack(">HBB", ds["rdata"][:4])
              == (iv("ksk_keytag"), 15, digest_type)
              and ds["rdata"][4:] == expected)
    check("DS SHA-1 refused",
          iv("ds_sha1_refused_len") == 0)
    cds = parse_record(hx("cds_hex"))
    check("CDS mirrors DS rdata at type 59",
          cds["type"] == 59
          and cds["rdata"]
          == parse_record(hx("ds256_hex"))["rdata"])
    cdnskey = parse_record(hx("cdnskey_hex"))
    check("CDNSKEY mirrors DNSKEY rdata at type 60",
          cdnskey["type"] == 60
          and cdnskey["rdata"] == dnskey["rdata"])
    cds_del = parse_record(hx("cds_delete_hex"))
    cdnskey_del = parse_record(hx("cdnskey_delete_hex"))
    check("RFC 8078 delete signalling",
          cds_del["type"] == 59
          and cds_del["rdata"] == b"\x00\x00\x00\x00\x00"
          and cdnskey_del["type"] == 60
          and cdnskey_del["rdata"]
          == b"\x00\x00\x03\x00\x00")

    # ---- signed zone ----
    check("zone signs", bv("sign_ok"),
          values.get("sign_error", ""))
    records = [parse_record(hx(f"rec_{i}"))
               for i in range(iv("records_count"))]
    by_owner_type = {}
    for rec in records:
        by_owner_type.setdefault(
            (rec["name"], rec["type"]), []).append(rec)
    check("glue below delegation excluded",
          ("ns1.child.example.com", 1)
          not in by_owner_type)
    check("delegation NS present, DS present",
          ("child.example.com", 2) in by_owner_type
          and ("child.example.com", 43) in by_owner_type)
    check("stale RRSIG regenerated (one www A sig)",
          len([r for r in records
               if r["name"] == "www.example.com"
               and r["type"] == 46
               and struct.unpack(">H", r["rdata"][:2])[0]
               == 1]) == 1)
    dnskeys = by_owner_type[("example.com", 48)]
    check("two DNSKEYs at apex", len(dnskeys) == 2)
    pubkeys = {}
    for key_rec in dnskeys:
        flags, proto, alg = struct.unpack(
            ">HBB", key_rec["rdata"][:4])
        pubkeys[key_tag(key_rec["rdata"])] = (
            flags, key_rec["rdata"][4:])
    check("dnskey flags/alg in zone",
          sorted(f for f, _ in pubkeys.values())
          == [256, 257])

    # Every RRSIG verifies independently; DNSKEY RRset
    # signed by KSK, the rest by ZSK; delegation NS has
    # no RRSIG.
    inception, expiration = 1700000000, 1700000000 \
        + 14 * 86400
    sigs = [r for r in records if r["type"] == 46]
    check("rrsig count matches",
          len(sigs) == iv("rrsig_count"))
    all_verify = True
    signer_roles_ok = True
    for sig in sigs:
        covered, alg, labels, ottl, exp, inc, tag = \
            struct.unpack(">HBBIIIH", sig["rdata"][:18])
        signer, pos = parse_name(sig["rdata"], 18)
        signature = sig["rdata"][pos:]
        rrset = by_owner_type[(sig["name"], covered)]
        owner_wire_sig = sig["name_wire"]
        if labels < len(canonical_key(owner_wire_sig)):
            sign_owner = (b"\x01*"
                          + enc_name(
                              ".".join(
                                  sig["name"].split(
                                      ".")[1:])))
        else:
            sign_owner = owner_wire_sig
        signed_data = sig["rdata"][:18] \
            + enc_name(signer)
        for rdata in sorted({r["rdata"] for r in rrset}):
            signed_data += sign_owner + struct.pack(
                ">HHIH", covered, rrset[0]["class"],
                ottl, len(rdata)) + rdata
        flags, pubkey = pubkeys[tag]
        if not ed25519_verify(pubkey, signed_data,
                              signature):
            all_verify = False
            print("  bad sig", sig["name"], covered)
        if covered == 48 and flags != 257:
            signer_roles_ok = False
        if covered != 48 and flags != 256:
            signer_roles_ok = False
        if (alg, inc, exp, signer) != (15, inception,
                                       expiration,
                                       "example.com"):
            signer_roles_ok = False
    check("every RRSIG verifies (pure-Python Ed25519)",
          all_verify)
    check("KSK signs DNSKEY only, ZSK the rest",
          signer_roles_ok)
    check("delegation NS unsigned",
          not any(r["name"] == "child.example.com"
                  and struct.unpack(
                      ">H", r["rdata"][:2])[0] == 2
                  for r in sigs))
    # Tamper evidence: flipping one rdata byte breaks
    # verification of the www A signature.
    www_sig = [r for r in sigs
               if r["name"] == "www.example.com"
               and struct.unpack(">H", r["rdata"][:2])[0]
               == 1][0]
    tag = struct.unpack(">H", www_sig["rdata"][16:18])[0]
    signer, pos = parse_name(www_sig["rdata"], 18)
    tampered = www_sig["rdata"][:18] + enc_name(signer) \
        + enc_name("www.example.com") + struct.pack(
            ">HHIH", 1, 1, 300, 4) + bytes([192, 0, 2, 2])
    check("tampered RRset fails verification",
          not ed25519_verify(pubkeys[tag][1], tampered,
                             www_sig["rdata"][pos:]))
    wild_sig = [r for r in sigs
                if r["name"] == "*.example.com"][0]
    check("wildcard RRSIG labels excludes star",
          wild_sig["rdata"][3] == 2)

    # NSEC chain: canonical order, next pointers, ENT,
    # bitmaps, TTL = SOA minimum.
    nsecs = [r for r in records if r["type"] == 47]
    check("nsec count matches",
          len(nsecs) == iv("nsec_count"))
    owners = sorted((r["name_wire"] for r in nsecs),
                    key=canonical_key)
    chain_ok = True
    bitmaps = {}
    for rec in nsecs:
        nxt, pos = parse_name(rec["rdata"], 0)
        bitmaps[rec["name"]] = parse_bitmap(
            rec["rdata"][pos:])
        idx = owners.index(rec["name_wire"])
        expected_next = owners[(idx + 1) % len(owners)]
        if enc_name(nxt) != expected_next:
            chain_ok = False
        if rec["ttl"] != 3600:
            chain_ok = False
    check("NSEC chain canonical order + wrap + TTL",
          chain_ok)
    check("empty non-terminal in chain",
          "sub.example.com" in bitmaps
          and bitmaps["sub.example.com"] == [46, 47])
    check("apex bitmap", bitmaps["example.com"]
          == [2, 6, 15, 46, 47, 48])
    check("www bitmap", bitmaps["www.example.com"]
          == [1, 28, 46, 47])
    check("wildcard bitmap",
          bitmaps["*.example.com"] == [1, 46, 47])
    check("delegation bitmap has NS+DS",
          bitmaps["child.example.com"] == [2, 43, 46, 47])
    check("deep bitmap",
          bitmaps["deep.sub.example.com"] == [16, 46, 47])
    check("mail bitmap",
          bitmaps["mail.example.com"] == [1, 46, 47])

    check("signing refusals",
          bv("wrong_zone_key_refused")
          and bv("revoked_signer_refused")
          and bv("bad_window_refused")
          and iv("mixed_ttl_refused_len") == 0
          and iv("outside_rrset_refused_len") == 0)
    check("validator secure / expired bogus",
          values["verdict_secure"] == "secure"
          and values["verdict_expired"] == "bogus")
    check("window arithmetic",
          iv("seconds_left") == 14 * 86400
          and bv("resign_due_inside_margin")
          and not bv("resign_not_due_outside_margin")
          and iv("inception_backdated")
          == 1700000000 - 3600)
    check("rollover timers",
          iv("zsk_activate") == 1003600
          and iv("zsk_retire") == 1003600 + 86400
          and iv("zsk_remove") == 1003600 + 86400 + 3600
          and iv("ksk_submit_ds") == 1003600
          and iv("ksk_retire") == 1003600 + 172800
          and iv("ksk_remove") == 1003600 + 172800 + 3600
          and bv("rollover_negative_ttl_refused"))

    # ---- Plus Codes ----
    check("published Zurich full code",
          values["olc_full"] == "8FVC9G8F+6X")
    check("shorten near reference",
          values["olc_shorten_near"]
          == olc_shorten("8FVC9G8F+6X", 47.5, 8.5)
          == "9G8F+6X")
    check("shorten at centre removes 8",
          values["olc_shorten_centre"]
          == olc_shorten("8FVC9G8F+6X", 47.365590,
                         8.524997))
    check("shorten too far refused",
          values["olc_shorten_far"] == "")
    check("recover short code",
          values["olc_recover"]
          == olc_recover("9G8F+6X", 47.4, 8.6)
          == "8FVC9G8F+6X")
    check("recover 8F+6X",
          values["olc_recover_8f"]
          == olc_recover("8F+6X", 47.4, 8.6))
    check("recover full is itself",
          values["olc_recover_full_itself"]
          == "8FVC9G8F+6X")
    check("recover lowercase normalised",
          values["olc_recover_lowercase"]
          == "8FVC9G8F+6X")
    check("shorten padded refused",
          values["olc_shorten_padded_refused"] == "")
    check("recover invalid refused",
          values["olc_recover_invalid"] == "")
    boundary_full = olc_encode(47.9999, 8.9999, 10)
    check("boundary full code",
          values["olc_boundary_full"] == boundary_full)
    boundary_short = olc_shorten(boundary_full, 47.9999,
                                 8.9999)
    check("boundary shorten",
          values["olc_boundary_short"] == boundary_short)
    check("boundary recover shifts one step",
          values["olc_boundary_recover"]
          == olc_recover(boundary_short, 48.0001, 9.0001)
          == boundary_full)
    fiji_full = olc_encode(-17.7134, 178.0650, 10)
    check("fiji full/short/recover",
          values["olc_fiji_full"] == fiji_full
          and values["olc_fiji_short"]
          == olc_shorten(fiji_full, -17.7, 178.1)
          and values["olc_fiji_recover"]
          == olc_recover(values["olc_fiji_short"],
                         -17.75, 178.0)
          == fiji_full)
    check("validity classification",
          bv("olc_valid_full") and bv("olc_valid_short")
          and bv("olc_valid_padded")
          and not bv("olc_invalid_first_lat")
          and not bv("olc_invalid_first_lon")
          and not bv("olc_invalid_odd_separator")
          and not bv("olc_invalid_single_after")
          and not bv("olc_invalid_padding_short")
          and not bv("olc_invalid_chars")
          and bv("olc_is_short") and bv("olc_is_full")
          and iv("olc_length_full") == 10
          and iv("olc_length_short") == 6)
    centre_lat, centre_lon = olc_decode_centre(
        "8FVC9G8F+6X")
    check("code area bounds",
          bv("olc_area_ok") and iv("olc_area_length") == 10
          and abs(iv("olc_area_south_udeg")
                  - int((centre_lat - 0.0000625)
                        * 1000000)) <= 1
          and abs(iv("olc_area_north_udeg")
                  - int((centre_lat + 0.0000625)
                        * 1000000)) <= 1
          and abs(iv("olc_area_west_udeg")
                  - int((centre_lon - 0.0000625)
                        * 1000000)) <= 1
          and abs(iv("olc_area_east_udeg")
                  - int((centre_lon + 0.0000625)
                        * 1000000)) <= 1)
    check("contains",
          bv("olc_contains_centre")
          and not bv("olc_contains_far"))

    # ---- outside-developer example ----
    check("example builds and runs",
          len(example_lines) >= 14,
          repr(example_lines))
    if len(example_lines) >= 14:
        check("example signed zone secure",
              example_lines[2] == "true"
              and example_lines[8] == "secure")
        check("example plus code round trip",
              example_lines[10] == "8FVC9G8F+6X"
              and example_lines[11] == "9G8F+6X"
              and example_lines[12] == "8FVC9G8F+6X")

    print(f"\n{sum(CHECKS)}/{len(CHECKS)} checks passed")
    return 0 if all(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
