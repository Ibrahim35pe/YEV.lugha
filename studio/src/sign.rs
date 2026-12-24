//! Ed25519 package signing for the registry server: verify at
//! publish time, sign from `yev-studio publish --sign-key`.
//!
//! The crypto section below is duplicated from yevc's src/tools.rs
//! (the two crates are std-only and share no library); keep them in
//! sync. Both copies are tested against the RFC 8032 test vector.

// Ed25519 package signing (RFC 8032), implemented from scratch
// because YEV is std-only (no external crates). This section is
// duplicated into studio/src/sign.rs so the registry server can
// verify signatures at publish time; keep the two copies in sync
// (both are tested against the RFC 8032 test vector).
//
// Honest limits: the scalar multiplication is variable-time
// (double-and-add), so this is not hardened against timing side
// channels on the signing machine; it does not implement a
// certificate chain or publisher identity beyond possession of the
// seed. A signature proves the package bytes were approved by
// whoever holds the seed for the stated public key — deciding
// which public keys to trust is the consumer's policy
// (YEV_TRUSTED_PUBLIC_KEYS / YEV_REQUIRE_SIGNATURE in yevc).

/// One file of a package, as listed in signed metadata.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PackageFile {
    pub path: String,
    pub sha256: String,
    pub size: u64,
}

/// The exact bytes a package signature covers. Deterministic:
/// files sorted by path, one `sha256 size path` line each.
pub fn canonical_package_payload(
    name: &str,
    version: &str,
    entry: &str,
    entry_hash: &str,
    files: &[PackageFile],
) -> Vec<u8> {
    let mut sorted: Vec<&PackageFile> = files.iter().collect();
    sorted.sort_by(|a, b| a.path.cmp(&b.path));
    let mut out = format!(
        "yev-package-signature v1\nalg=ed25519\nname={name}\nversion={version}\nentry={entry}\nentry-hash={entry_hash}\nfiles={}\n",
        sorted.len()
    );
    for f in sorted {
        out.push_str(&format!("{} {} {}\n", f.sha256, f.size, f.path));
    }
    out.into_bytes()
}

pub fn hex_encode(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

pub fn hex_decode(text: &str) -> Option<Vec<u8>> {
    let text = text.trim();
    if text.len() % 2 != 0 || !text.chars().all(|c| c.is_ascii_hexdigit()) {
        return None;
    }
    (0..text.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&text[i..i + 2], 16).ok())
        .collect()
}

/// SHA-512 (FIPS 180-4), needed by Ed25519.
pub fn sha512(data: &[u8]) -> [u8; 64] {
    const K: [u64; 80] = [
        0x428a2f98d728ae22,
        0x7137449123ef65cd,
        0xb5c0fbcfec4d3b2f,
        0xe9b5dba58189dbbc,
        0x3956c25bf348b538,
        0x59f111f1b605d019,
        0x923f82a4af194f9b,
        0xab1c5ed5da6d8118,
        0xd807aa98a3030242,
        0x12835b0145706fbe,
        0x243185be4ee4b28c,
        0x550c7dc3d5ffb4e2,
        0x72be5d74f27b896f,
        0x80deb1fe3b1696b1,
        0x9bdc06a725c71235,
        0xc19bf174cf692694,
        0xe49b69c19ef14ad2,
        0xefbe4786384f25e3,
        0x0fc19dc68b8cd5b5,
        0x240ca1cc77ac9c65,
        0x2de92c6f592b0275,
        0x4a7484aa6ea6e483,
        0x5cb0a9dcbd41fbd4,
        0x76f988da831153b5,
        0x983e5152ee66dfab,
        0xa831c66d2db43210,
        0xb00327c898fb213f,
        0xbf597fc7beef0ee4,
        0xc6e00bf33da88fc2,
        0xd5a79147930aa725,
        0x06ca6351e003826f,
        0x142929670a0e6e70,
        0x27b70a8546d22ffc,
        0x2e1b21385c26c926,
        0x4d2c6dfc5ac42aed,
        0x53380d139d95b3df,
        0x650a73548baf63de,
        0x766a0abb3c77b2a8,
        0x81c2c92e47edaee6,
        0x92722c851482353b,
        0xa2bfe8a14cf10364,
        0xa81a664bbc423001,
        0xc24b8b70d0f89791,
        0xc76c51a30654be30,
        0xd192e819d6ef5218,
        0xd69906245565a910,
        0xf40e35855771202a,
        0x106aa07032bbd1b8,
        0x19a4c116b8d2d0c8,
        0x1e376c085141ab53,
        0x2748774cdf8eeb99,
        0x34b0bcb5e19b48a8,
        0x391c0cb3c5c95a63,
        0x4ed8aa4ae3418acb,
        0x5b9cca4f7763e373,
        0x682e6ff3d6b2b8a3,
        0x748f82ee5defb2fc,
        0x78a5636f43172f60,
        0x84c87814a1f0ab72,
        0x8cc702081a6439ec,
        0x90befffa23631e28,
        0xa4506cebde82bde9,
        0xbef9a3f7b2c67915,
        0xc67178f2e372532b,
        0xca273eceea26619c,
        0xd186b8c721c0c207,
        0xeada7dd6cde0eb1e,
        0xf57d4f7fee6ed178,
        0x06f067aa72176fba,
        0x0a637dc5a2c898a6,
        0x113f9804bef90dae,
        0x1b710b35131c471b,
        0x28db77f523047d84,
        0x32caab7b40c72493,
        0x3c9ebe0a15c9bebc,
        0x431d67c49c100d4c,
        0x4cc5d4becb3e42b6,
        0x597f299cfc657e2a,
        0x5fcb6fab3ad6faec,
        0x6c44198c4a475817,
    ];
    let mut h: [u64; 8] = [
        0x6a09e667f3bcc908,
        0xbb67ae8584caa73b,
        0x3c6ef372fe94f82b,
        0xa54ff53a5f1d36f1,
        0x510e527fade682d1,
        0x9b05688c2b3e6c1f,
        0x1f83d9abfb41bd6b,
        0x5be0cd19137e2179,
    ];
    let bit_len = (data.len() as u128).wrapping_mul(8);
    let mut msg = data.to_vec();
    msg.push(0x80);
    while msg.len() % 128 != 112 {
        msg.push(0);
    }
    msg.extend_from_slice(&bit_len.to_be_bytes());
    let (blocks, _) = msg.as_chunks::<128>();
    for chunk in blocks {
        let mut w = [0u64; 80];
        for i in 0..16 {
            w[i] = u64::from_be_bytes(chunk[i * 8..i * 8 + 8].try_into().unwrap());
        }
        for i in 16..80 {
            let s0 = w[i - 15].rotate_right(1) ^ w[i - 15].rotate_right(8) ^ (w[i - 15] >> 7);
            let s1 = w[i - 2].rotate_right(19) ^ w[i - 2].rotate_right(61) ^ (w[i - 2] >> 6);
            w[i] = w[i - 16]
                .wrapping_add(s0)
                .wrapping_add(w[i - 7])
                .wrapping_add(s1);
        }
        let (mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh) =
            (h[0], h[1], h[2], h[3], h[4], h[5], h[6], h[7]);
        for i in 0..80 {
            let s1 = e.rotate_right(14) ^ e.rotate_right(18) ^ e.rotate_right(41);
            let ch = (e & f) ^ ((!e) & g);
            let t1 = hh
                .wrapping_add(s1)
                .wrapping_add(ch)
                .wrapping_add(K[i])
                .wrapping_add(w[i]);
            let s0 = a.rotate_right(28) ^ a.rotate_right(34) ^ a.rotate_right(39);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);
            hh = g;
            g = f;
            f = e;
            e = d.wrapping_add(t1);
            d = c;
            c = b;
            b = a;
            a = t1.wrapping_add(t2);
        }
        for (slot, v) in h.iter_mut().zip([a, b, c, d, e, f, g, hh]) {
            *slot = slot.wrapping_add(v);
        }
    }
    let mut out = [0u8; 64];
    for (i, v) in h.iter().enumerate() {
        out[i * 8..i * 8 + 8].copy_from_slice(&v.to_be_bytes());
    }
    out
}

// Field arithmetic mod p = 2^255 - 19, radix-2^51 limbs.
type Fe = [u64; 5];
const MASK51: u64 = (1 << 51) - 1;
const FE_ZERO: Fe = [0, 0, 0, 0, 0];
const FE_ONE: Fe = [1, 0, 0, 0, 0];

fn fe_carry(mut h: Fe) -> Fe {
    for _ in 0..3 {
        for i in 0..5 {
            let c = h[i] >> 51;
            h[i] &= MASK51;
            if i == 4 {
                h[0] += c * 19;
            } else {
                h[i + 1] += c;
            }
        }
    }
    h
}

fn fe_add(a: Fe, b: Fe) -> Fe {
    let mut out = [0u64; 5];
    for i in 0..5 {
        out[i] = a[i] + b[i];
    }
    fe_carry(out)
}

fn fe_sub(a: Fe, b: Fe) -> Fe {
    // a + 2p - b, with inputs normalized first so nothing underflows.
    let (a, b) = (fe_carry(a), fe_carry(b));
    let two_p: Fe = [
        (1 << 52) - 38,
        (1 << 52) - 2,
        (1 << 52) - 2,
        (1 << 52) - 2,
        (1 << 52) - 2,
    ];
    let mut out = [0u64; 5];
    for i in 0..5 {
        out[i] = a[i] + two_p[i] - b[i];
    }
    fe_carry(out)
}

fn fe_neg(a: Fe) -> Fe {
    fe_sub(FE_ZERO, a)
}

fn fe_mul(a: Fe, b: Fe) -> Fe {
    let (a, b) = (fe_carry(a), fe_carry(b));
    let mut s = [0u128; 5];
    for i in 0..5 {
        for j in 0..5 {
            let prod = a[i] as u128 * b[j] as u128;
            if i + j < 5 {
                s[i + j] += prod;
            } else {
                s[i + j - 5] += prod * 19;
            }
        }
    }
    for _ in 0..2 {
        for i in 0..5 {
            let c = s[i] >> 51;
            s[i] &= MASK51 as u128;
            if i == 4 {
                s[0] += c * 19;
            } else {
                s[i + 1] += c;
            }
        }
    }
    let mut out = [0u64; 5];
    for i in 0..5 {
        out[i] = s[i] as u64;
    }
    fe_carry(out)
}

fn fe_sq(a: Fe) -> Fe {
    fe_mul(a, a)
}

fn fe_from_u64(v: u64) -> Fe {
    fe_carry([v, 0, 0, 0, 0])
}

/// a^e where `bit(i)` gives exponent bit i, for i in 0..=top.
fn fe_pow(a: Fe, top: usize, bit: impl Fn(usize) -> bool) -> Fe {
    let mut result = FE_ONE;
    for i in (0..=top).rev() {
        result = fe_sq(result);
        if bit(i) {
            result = fe_mul(result, a);
        }
    }
    result
}

fn fe_inv(a: Fe) -> Fe {
    // p - 2 = 2^255 - 21: bits 5..=254 set, plus bits 0, 1, 3.
    fe_pow(a, 254, |i| i >= 5 || matches!(i, 0 | 1 | 3))
}

fn fe_encode(a: Fe) -> [u8; 32] {
    let mut h = fe_carry(a);
    // Conditional subtract p so the encoding is canonical.
    let p: Fe = [(1 << 51) - 19, MASK51, MASK51, MASK51, MASK51];
    let ge_p = {
        let mut ge = true;
        for i in (0..5).rev() {
            if h[i] != p[i] {
                ge = h[i] > p[i];
                break;
            }
        }
        ge
    };
    if ge_p {
        let mut borrow: i128 = 0;
        for i in 0..5 {
            let v = h[i] as i128 - p[i] as i128 - borrow;
            if v < 0 {
                h[i] = (v + (1i128 << 51)) as u64;
                borrow = 1;
            } else {
                h[i] = v as u64;
                borrow = 0;
            }
        }
    }
    let mut out = [0u8; 32];
    let mut acc: u128 = 0;
    let mut acc_bits = 0usize;
    let mut pos = 0usize;
    for limb in h {
        acc |= (limb as u128) << acc_bits;
        acc_bits += 51;
        while acc_bits >= 8 {
            out[pos] = (acc & 0xff) as u8;
            pos += 1;
            acc >>= 8;
            acc_bits -= 8;
        }
    }
    if pos < 32 {
        out[pos] = (acc & 0xff) as u8;
    }
    out
}

/// Decode a field element; rejects non-canonical y >= p.
/// Returns the element and the sign bit (x parity).
fn fe_decode(bytes: &[u8; 32]) -> Option<(Fe, bool)> {
    let sign = bytes[31] >> 7 == 1;
    let mut masked = *bytes;
    masked[31] &= 0x7f;
    let mut limbs = [0u64; 5];
    let mut acc: u128 = 0;
    let mut acc_bits = 0usize;
    let mut pos = 0usize;
    for limb in limbs.iter_mut() {
        while acc_bits < 51 {
            acc |= (masked[pos] as u128) << acc_bits;
            pos += 1;
            acc_bits += 8;
        }
        *limb = (acc as u64) & MASK51;
        acc >>= 51;
        acc_bits -= 51;
    }
    if fe_encode(limbs) != masked {
        return None;
    }
    Some((limbs, sign))
}

fn fe_eq(a: Fe, b: Fe) -> bool {
    fe_encode(a) == fe_encode(b)
}

fn fe_is_zero(a: Fe) -> bool {
    fe_encode(a) == [0u8; 32]
}

fn fe_odd(a: Fe) -> bool {
    fe_encode(a)[0] & 1 == 1
}

/// d = -121665/121666 mod p.
fn fe_d() -> Fe {
    static D: std::sync::OnceLock<Fe> = std::sync::OnceLock::new();
    *D.get_or_init(|| fe_neg(fe_mul(fe_from_u64(121665), fe_inv(fe_from_u64(121666)))))
}

/// sqrt(-1) = 2^((p-1)/4) mod p.
fn fe_sqrt_m1() -> Fe {
    static I: std::sync::OnceLock<Fe> = std::sync::OnceLock::new();
    *I.get_or_init(|| {
        // (p-1)/4 = 2^253 - 5: bits 5..=252 set, plus bits 0,1,3,4.
        fe_pow(fe_from_u64(2), 252, |i| {
            i >= 5 || matches!(i, 0 | 1 | 3 | 4)
        })
    })
}

#[derive(Clone, Copy)]
struct Point {
    x: Fe,
    y: Fe,
    z: Fe,
    t: Fe,
}

fn point_identity() -> Point {
    Point {
        x: FE_ZERO,
        y: FE_ONE,
        z: FE_ONE,
        t: FE_ZERO,
    }
}

fn point_add(p: Point, q: Point) -> Point {
    let d2 = fe_add(fe_d(), fe_d());
    let a = fe_mul(fe_sub(p.y, p.x), fe_sub(q.y, q.x));
    let b = fe_mul(fe_add(p.y, p.x), fe_add(q.y, q.x));
    let c = fe_mul(d2, fe_mul(p.t, q.t));
    let d = fe_mul(fe_add(p.z, p.z), q.z);
    let e = fe_sub(b, a);
    let f = fe_sub(d, c);
    let g = fe_add(d, c);
    let h = fe_add(b, a);
    Point {
        x: fe_mul(e, f),
        y: fe_mul(g, h),
        t: fe_mul(e, h),
        z: fe_mul(f, g),
    }
}

fn point_double(p: Point) -> Point {
    let a = fe_sq(p.x);
    let b = fe_sq(p.y);
    let c = fe_add(fe_sq(p.z), fe_sq(p.z));
    let d = fe_neg(a);
    let e = fe_sub(fe_sub(fe_sq(fe_add(p.x, p.y)), a), b);
    let g = fe_add(d, b);
    let f = fe_sub(g, c);
    let h = fe_sub(d, b);
    Point {
        x: fe_mul(e, f),
        y: fe_mul(g, h),
        t: fe_mul(e, h),
        z: fe_mul(f, g),
    }
}

fn point_encode(p: Point) -> [u8; 32] {
    let z_inv = fe_inv(p.z);
    let x = fe_mul(p.x, z_inv);
    let y = fe_mul(p.y, z_inv);
    let mut out = fe_encode(y);
    if fe_odd(x) {
        out[31] |= 0x80;
    }
    out
}

fn point_decode(bytes: &[u8; 32]) -> Option<Point> {
    let (y, sign) = fe_decode(bytes)?;
    let y2 = fe_sq(y);
    let u = fe_sub(y2, FE_ONE);
    let v = fe_add(fe_mul(fe_d(), y2), FE_ONE);
    // x = (u v^3) (u v^7)^((p-5)/8)
    let v2 = fe_sq(v);
    let v3 = fe_mul(v2, v);
    let v7 = fe_mul(fe_sq(v3), v);
    // (p-5)/8 = 2^252 - 3: bits 5..=251 set, plus bits 0,2,3,4.
    let pow = fe_pow(fe_mul(u, v7), 251, |i| i >= 5 || matches!(i, 0 | 2 | 3 | 4));
    let mut x = fe_mul(fe_mul(u, v3), pow);
    let vx2 = fe_mul(v, fe_sq(x));
    if fe_eq(vx2, fe_neg(u)) {
        x = fe_mul(x, fe_sqrt_m1());
    } else if !fe_eq(vx2, u) {
        return None;
    }
    if fe_is_zero(x) && sign {
        return None;
    }
    if fe_odd(x) != sign {
        x = fe_neg(x);
    }
    Some(Point {
        x,
        y,
        z: FE_ONE,
        t: fe_mul(x, y),
    })
}

fn point_eq(p: Point, q: Point) -> bool {
    fe_eq(fe_mul(p.x, q.z), fe_mul(q.x, p.z)) && fe_eq(fe_mul(p.y, q.z), fe_mul(q.y, p.z))
}

fn point_is_small_order(p: Point) -> bool {
    let p2 = point_double(p);
    let p4 = point_double(p2);
    let p8 = point_double(p4);
    point_eq(p8, point_identity())
}

/// Variable-time double-and-add (see the limits note above).
fn point_scalarmul(p: Point, scalar: &[u8; 32]) -> Point {
    let mut result = point_identity();
    for i in (0..256).rev() {
        result = point_double(result);
        if scalar[i / 8] >> (i % 8) & 1 == 1 {
            result = point_add(result, p);
        }
    }
    result
}

fn base_point() -> Point {
    static B: std::sync::OnceLock<Point> = std::sync::OnceLock::new();
    *B.get_or_init(|| {
        // By = 4/5, Bx even (sign bit 0 in the standard encoding).
        let y = fe_mul(fe_from_u64(4), fe_inv(fe_from_u64(5)));
        point_decode(&fe_encode(y)).expect("base point decodes")
    })
}

// Scalar arithmetic mod L = 2^252 + 27742317777372353535851937790883648493.
const L_LIMBS: [u64; 4] = [
    0x5812631a5cf5d3ed,
    0x14def9dea2f79cd6,
    0,
    0x1000000000000000,
];

fn scalar_cmp(a: &[u64; 4], b: &[u64; 4]) -> std::cmp::Ordering {
    for i in (0..4).rev() {
        match a[i].cmp(&b[i]) {
            std::cmp::Ordering::Equal => continue,
            other => return other,
        }
    }
    std::cmp::Ordering::Equal
}

fn scalar_sub(a: &mut [u64; 4], b: &[u64; 4]) {
    let mut borrow = 0u64;
    for i in 0..4 {
        let (v, b1) = a[i].overflowing_sub(b[i]);
        let (v, b2) = v.overflowing_sub(borrow);
        a[i] = v;
        borrow = (b1 || b2) as u64;
    }
}

fn limbs_to_bytes(limbs: &[u64; 4]) -> [u8; 32] {
    let mut out = [0u8; 32];
    for (i, limb) in limbs.iter().enumerate() {
        out[i * 8..i * 8 + 8].copy_from_slice(&limb.to_le_bytes());
    }
    out
}

fn bytes_to_limbs(bytes: &[u8; 32]) -> [u64; 4] {
    let mut out = [0u64; 4];
    for i in 0..4 {
        out[i] = u64::from_le_bytes(bytes[i * 8..i * 8 + 8].try_into().unwrap());
    }
    out
}

/// Reduce a 64-byte little-endian integer mod L (bitwise; simple
/// and obviously correct, fast enough at package-signing rates).
fn scalar_reduce_wide(bytes: &[u8; 64]) -> [u8; 32] {
    let mut rem = [0u64; 4];
    for i in (0..512).rev() {
        // rem = rem * 2 + bit
        let mut carry = (bytes[i / 8] >> (i % 8) & 1) as u64;
        for limb in rem.iter_mut() {
            let next = *limb >> 63;
            *limb = (*limb << 1) | carry;
            carry = next;
        }
        if scalar_cmp(&rem, &L_LIMBS) != std::cmp::Ordering::Less {
            scalar_sub(&mut rem, &L_LIMBS);
        }
    }
    limbs_to_bytes(&rem)
}

fn scalar_mul_mod(a: &[u8; 32], b: &[u8; 32]) -> [u8; 32] {
    let (a, b) = (bytes_to_limbs(a), bytes_to_limbs(b));
    let mut wide = [0u64; 8];
    for i in 0..4 {
        let mut carry: u128 = 0;
        for (j, b_limb) in b.iter().enumerate() {
            let idx = i + j;
            let v = wide[idx] as u128 + a[i] as u128 * *b_limb as u128 + carry;
            wide[idx] = v as u64;
            carry = v >> 64;
        }
        wide[i + 4] = carry as u64;
    }
    let mut bytes = [0u8; 64];
    for (i, limb) in wide.iter().enumerate() {
        bytes[i * 8..i * 8 + 8].copy_from_slice(&limb.to_le_bytes());
    }
    scalar_reduce_wide(&bytes)
}

fn scalar_add_mod(a: &[u8; 32], b: &[u8; 32]) -> [u8; 32] {
    let (a, b) = (bytes_to_limbs(a), bytes_to_limbs(b));
    let mut out = [0u64; 4];
    let mut carry = 0u64;
    for i in 0..4 {
        let (v, c1) = a[i].overflowing_add(b[i]);
        let (v, c2) = v.overflowing_add(carry);
        out[i] = v;
        carry = (c1 || c2) as u64;
    }
    if carry == 1 || scalar_cmp(&out, &L_LIMBS) != std::cmp::Ordering::Less {
        scalar_sub(&mut out, &L_LIMBS);
    }
    limbs_to_bytes(&out)
}

fn clamped_scalar(hash: &[u8; 64]) -> [u8; 32] {
    let mut a = [0u8; 32];
    a.copy_from_slice(&hash[..32]);
    a[0] &= 248;
    a[31] &= 63;
    a[31] |= 64;
    a
}

/// Ed25519 public key for a 32-byte seed.
pub fn ed25519_public_key(seed: &[u8; 32]) -> [u8; 32] {
    let hash = sha512(seed);
    point_encode(point_scalarmul(base_point(), &clamped_scalar(&hash)))
}

/// Ed25519 signature (64 bytes) of `message` under `seed`.
pub fn ed25519_sign(seed: &[u8; 32], message: &[u8]) -> [u8; 64] {
    let hash = sha512(seed);
    let a = clamped_scalar(&hash);
    let public = point_encode(point_scalarmul(base_point(), &a));
    let mut r_input = Vec::with_capacity(32 + message.len());
    r_input.extend_from_slice(&hash[32..]);
    r_input.extend_from_slice(message);
    let r = scalar_reduce_wide(&sha512(&r_input));
    let r_point = point_encode(point_scalarmul(base_point(), &r));
    let mut k_input = Vec::with_capacity(64 + message.len());
    k_input.extend_from_slice(&r_point);
    k_input.extend_from_slice(&public);
    k_input.extend_from_slice(message);
    let k = scalar_reduce_wide(&sha512(&k_input));
    let s = scalar_add_mod(&r, &scalar_mul_mod(&k, &a));
    let mut sig = [0u8; 64];
    sig[..32].copy_from_slice(&r_point);
    sig[32..].copy_from_slice(&s);
    sig
}

/// Strict Ed25519 verification: canonical encodings, S < L, and
/// small-order public keys / R values are rejected.
pub fn ed25519_verify(public_key: &[u8; 32], message: &[u8], signature: &[u8; 64]) -> bool {
    let Some(a_point) = point_decode(public_key) else {
        return false;
    };
    if point_is_small_order(a_point) {
        return false;
    }
    let r_bytes: [u8; 32] = signature[..32].try_into().unwrap();
    let Some(r_point) = point_decode(&r_bytes) else {
        return false;
    };
    if point_is_small_order(r_point) {
        return false;
    }
    let s_bytes: [u8; 32] = signature[32..].try_into().unwrap();
    if scalar_cmp(&bytes_to_limbs(&s_bytes), &L_LIMBS) != std::cmp::Ordering::Less {
        return false;
    }
    let mut k_input = Vec::with_capacity(64 + message.len());
    k_input.extend_from_slice(&r_bytes);
    k_input.extend_from_slice(public_key);
    k_input.extend_from_slice(message);
    let k = scalar_reduce_wide(&sha512(&k_input));
    let lhs = point_scalarmul(base_point(), &s_bytes);
    let rhs = point_add(r_point, point_scalarmul(a_point, &k));
    point_eq(lhs, rhs)
}

/// Short human fingerprint of a signer public key (hex).
pub fn key_fingerprint(public_key_hex: &str) -> String {
    match hex_decode(public_key_hex) {
        Some(bytes) => format!("SHA256:{}", &crate::hash::sha256_hex(&bytes)[..32]),
        None => "SHA256:invalid".to_string(),
    }
}

/// Load a signing seed: 64 hex chars in a text file, as written by
/// `yevc keygen` (blank lines and `#` comments allowed).
pub fn load_signing_seed(path: &std::path::Path) -> Result<[u8; 32], String> {
    let text = std::fs::read_to_string(path)
        .map_err(|e| format!("cannot read signing key {}: {e}", path.display()))?;
    for line in text.lines() {
        let line = line.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let token = line.split_whitespace().next().unwrap_or("");
        return hex_decode(token)
            .and_then(|b| b.try_into().ok())
            .ok_or_else(|| {
                format!(
                    "signing key {} does not contain a 32-byte hex seed",
                    path.display()
                )
            });
    }
    Err(format!("signing key {} is empty", path.display()))
}

/// Sign package metadata fields; returns (public key hex, signature hex).
pub fn sign_package(
    seed: &[u8; 32],
    name: &str,
    version: &str,
    entry: &str,
    entry_hash: &str,
    files: &[PackageFile],
) -> (String, String) {
    let payload = canonical_package_payload(name, version, entry, entry_hash, files);
    (
        hex_encode(&ed25519_public_key(seed)),
        hex_encode(&ed25519_sign(seed, &payload)),
    )
}

/// Verify a package signature; `Ok(signer hex)` or an error message.
pub fn verify_package_signature(
    name: &str,
    version: &str,
    entry: &str,
    entry_hash: &str,
    files: &[PackageFile],
    public_key_hex: &str,
    signature_hex: &str,
) -> Result<String, String> {
    let public: [u8; 32] = hex_decode(public_key_hex)
        .and_then(|b| b.try_into().ok())
        .ok_or("signing-public-key is not 32 bytes of hex")?;
    let sig: [u8; 64] = hex_decode(signature_hex)
        .and_then(|b| b.try_into().ok())
        .ok_or("signature is not 64 bytes of hex")?;
    let payload = canonical_package_payload(name, version, entry, entry_hash, files);
    if ed25519_verify(&public, &payload, &sig) {
        Ok(public_key_hex.to_ascii_lowercase())
    } else {
        Err(format!(
            "package `{name}` {version} signature verification FAILED (signer {})",
            key_fingerprint(public_key_hex)
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ed25519_rfc8032_test1() {
        let seed: [u8; 32] =
            hex_decode("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
                .unwrap()
                .try_into()
                .unwrap();
        let public = ed25519_public_key(&seed);
        assert_eq!(
            hex_encode(&public),
            "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
        );
        let sig = ed25519_sign(&seed, b"");
        assert_eq!(
            hex_encode(&sig),
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155\
             5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"
        );
        assert!(ed25519_verify(&public, b"", &sig));
        assert!(!ed25519_verify(&public, b"x", &sig));
    }
}
