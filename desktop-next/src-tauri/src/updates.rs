/// Stage 10 – Trusted update configuration, strict RFC 8032 / libsodium Ed25519
/// signature verification, signed installer manifest authentication (`release_updater.py`),
/// and signed patch verification & isolated staging (`signed_patch.py`).
///
/// Preserves the exact Ed25519 public key root from `uygulama/update_config.py`.
use crate::media::remux::sha256_bytes;
use flate2::read::DeflateDecoder;
use regex::Regex;
use serde_json::{Map, Value};
use sha2::{Digest, Sha512};
use std::{
    collections::{BTreeMap, HashSet},
    fs::{self, OpenOptions},
    io::{Read, Write},
    path::{Path, PathBuf},
};

pub const TRUSTED_SIGNING_PUBLIC_KEY: &str =
    "89827de7d64c2802ffc7095d3df77d92c0408090e494f02e98c2a58268fac304";
pub const DEFAULT_REPOSITORY: &str = env!("MEDIASIST_UPDATE_REPOSITORY");
pub const DEFAULT_ASSET_PREFIX: &str = "MediAsist";
pub const DEFAULT_TAG_PREFIX: &str = "MediAsist-v";
/// Version embedded by Cargo at compile time; never read from mutable runtime settings.
pub const CURRENT_VERSION: &str = env!("CARGO_PKG_VERSION");

pub const MAX_INSTALLER_BYTES: u64 = 2 * 1024 * 1024 * 1024;
pub const MAX_PATCH_ARCHIVE_BYTES: usize = 32 * 1024 * 1024;
pub const MAX_PATCH_FILE_BYTES: usize = 8 * 1024 * 1024;
pub const MAX_PATCH_FILES: usize = 32;
pub const MAX_PATCH_MANIFEST_BYTES: usize = 65_536;

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct UpdateConfig {
    pub version: String,
    pub repository: String,
    pub asset_prefix: String,
    pub signing_public_key: String,
    pub tag_prefix: String,
    pub install_scope: String,
    #[serde(default)]
    pub patches_disabled: bool,
    #[serde(default)]
    pub frozen_installed: bool,
}

impl Default for UpdateConfig {
    fn default() -> Self {
        Self {
            version: CURRENT_VERSION.to_owned(),
            repository: DEFAULT_REPOSITORY.to_owned(),
            asset_prefix: DEFAULT_ASSET_PREFIX.to_owned(),
            signing_public_key: TRUSTED_SIGNING_PUBLIC_KEY.to_owned(),
            tag_prefix: DEFAULT_TAG_PREFIX.to_owned(),
            install_scope: "machine".to_owned(),
            patches_disabled: true,
            frozen_installed: false,
        }
    }
}

// ---------------------------------------------------------------------------
// Pure-Rust RFC 8032 + libsodium strict Ed25519 signature verifier
// ---------------------------------------------------------------------------

type Fe = [u64; 5];
const MASK51: u64 = (1u64 << 51) - 1;
const FE_ZERO: Fe = [0; 5];
const FE_ONE: Fe = [1, 0, 0, 0, 0];

// d = -121665 / 121666 mod p
const FE_D: Fe = [
    929955233495203,
    466365720129213,
    1662059464998953,
    2033849074728123,
    1442794654840575,
];
// 2 * d mod p
const FE_2D: Fe = [
    1859910466990425,
    932731440258426,
    1072319116312658,
    1815898335770999,
    633789495995903,
];
// sqrt(-1) = 2^((p-1)/4) mod p
const FE_SQRT_M1: Fe = [
    1718705420411056,
    234908883556509,
    2233514472574048,
    2117202627021982,
    765476049583133,
];

fn fe_carry(mut h: Fe) -> Fe {
    for _ in 0..2 {
        let c0 = h[0] >> 51;
        h[0] &= MASK51;
        h[1] += c0;
        let c1 = h[1] >> 51;
        h[1] &= MASK51;
        h[2] += c1;
        let c2 = h[2] >> 51;
        h[2] &= MASK51;
        h[3] += c2;
        let c3 = h[3] >> 51;
        h[3] &= MASK51;
        h[4] += c3;
        let c4 = h[4] >> 51;
        h[4] &= MASK51;
        h[0] += c4 * 19;
    }
    h
}

fn fe_add(a: &Fe, b: &Fe) -> Fe {
    fe_carry([
        a[0] + b[0],
        a[1] + b[1],
        a[2] + b[2],
        a[3] + b[3],
        a[4] + b[4],
    ])
}

fn fe_sub(a: &Fe, b: &Fe) -> Fe {
    // Add 2*p before subtracting so limbs never underflow
    const TWO_P0: u64 = 2 * ((1u64 << 51) - 19);
    const TWO_PK: u64 = 2 * ((1u64 << 51) - 1);
    fe_carry([
        (a[0] + TWO_P0) - b[0],
        (a[1] + TWO_PK) - b[1],
        (a[2] + TWO_PK) - b[2],
        (a[3] + TWO_PK) - b[3],
        (a[4] + TWO_PK) - b[4],
    ])
}

fn fe_neg(a: &Fe) -> Fe {
    fe_sub(&FE_ZERO, a)
}

fn fe_mul(a: &Fe, b: &Fe) -> Fe {
    let a0 = a[0] as u128;
    let a1 = a[1] as u128;
    let a2 = a[2] as u128;
    let a3 = a[3] as u128;
    let a4 = a[4] as u128;

    let b0 = b[0] as u128;
    let b1 = b[1] as u128;
    let b2 = b[2] as u128;
    let b3 = b[3] as u128;
    let b4 = b[4] as u128;

    let b1_19 = b1 * 19;
    let b2_19 = b2 * 19;
    let b3_19 = b3 * 19;
    let b4_19 = b4 * 19;

    let mut r0 = a0 * b0 + a1 * b4_19 + a2 * b3_19 + a3 * b2_19 + a4 * b1_19;
    let mut r1 = a0 * b1 + a1 * b0 + a2 * b4_19 + a3 * b3_19 + a4 * b2_19;
    let mut r2 = a0 * b2 + a1 * b1 + a2 * b0 + a3 * b4_19 + a4 * b3_19;
    let mut r3 = a0 * b3 + a1 * b2 + a2 * b1 + a3 * b0 + a4 * b4_19;
    let mut r4 = a0 * b4 + a1 * b3 + a2 * b2 + a3 * b1 + a4 * b0;

    let m = MASK51 as u128;
    let c0 = r0 >> 51;
    r0 &= m;
    r1 += c0;
    let c1 = r1 >> 51;
    r1 &= m;
    r2 += c1;
    let c2 = r2 >> 51;
    r2 &= m;
    r3 += c2;
    let c3 = r3 >> 51;
    r3 &= m;
    r4 += c3;
    let c4 = r4 >> 51;
    r4 &= m;
    r0 += c4 * 19;
    let c0b = r0 >> 51;
    r0 &= m;
    r1 += c0b;

    fe_carry([r0 as u64, r1 as u64, r2 as u64, r3 as u64, r4 as u64])
}

fn fe_sq(a: &Fe) -> Fe {
    fe_mul(a, a)
}

fn fe_to_bytes(a: &Fe) -> [u8; 32] {
    let mut t = fe_carry(*a);
    // Final canonical reduction mod p = 2^255 - 19:
    // Compute q = floor((t + 19) / 2^255), which is 1 iff t >= p else 0.
    let mut q = (t[0] + 19) >> 51;
    q = (t[1] + q) >> 51;
    q = (t[2] + q) >> 51;
    q = (t[3] + q) >> 51;
    q = (t[4] + q) >> 51;

    t[0] += 19 * q;
    let c0 = t[0] >> 51;
    t[0] &= MASK51;
    t[1] += c0;
    let c1 = t[1] >> 51;
    t[1] &= MASK51;
    t[2] += c1;
    let c2 = t[2] >> 51;
    t[2] &= MASK51;
    t[3] += c2;
    let c3 = t[3] >> 51;
    t[3] &= MASK51;
    t[4] = (t[4] + c3) & MASK51;

    // Pack 5x51-bit limbs into 4x64-bit little-endian words
    let w0 = t[0] | (t[1] << 51);
    let w1 = (t[1] >> 13) | (t[2] << 38);
    let w2 = (t[2] >> 26) | (t[3] << 25);
    let w3 = (t[3] >> 39) | (t[4] << 12);

    let mut out = [0u8; 32];
    out[0..8].copy_from_slice(&w0.to_le_bytes());
    out[8..16].copy_from_slice(&w1.to_le_bytes());
    out[16..24].copy_from_slice(&w2.to_le_bytes());
    out[24..32].copy_from_slice(&w3.to_le_bytes());
    out
}

fn fe_from_bytes_canonical(bytes: &[u8; 32]) -> Option<Fe> {
    if (bytes[31] & 0x80) != 0 {
        return None;
    }
    let w0 = u64::from_le_bytes(bytes[0..8].try_into().unwrap());
    let w1 = u64::from_le_bytes(bytes[8..16].try_into().unwrap());
    let w2 = u64::from_le_bytes(bytes[16..24].try_into().unwrap());
    let w3 = u64::from_le_bytes(bytes[24..32].try_into().unwrap());

    let fe = [
        w0 & MASK51,
        ((w0 >> 51) | (w1 << 13)) & MASK51,
        ((w1 >> 38) | (w2 << 26)) & MASK51,
        ((w2 >> 25) | (w3 << 39)) & MASK51,
        (w3 >> 12) & MASK51,
    ];
    // Reject non-canonical encodings (>= p)
    if &fe_to_bytes(&fe) != bytes {
        return None;
    }
    Some(fe)
}

fn fe_eq(a: &Fe, b: &Fe) -> bool {
    fe_to_bytes(a) == fe_to_bytes(b)
}

/// Exponentiate `base` by a 256-bit little-endian byte exponent.
fn fe_pow_bytes(base: &Fe, exp_le: &[u8; 32]) -> Fe {
    let mut result = FE_ONE;
    for byte_idx in (0..32).rev() {
        let byte = exp_le[byte_idx];
        for bit in (0..8).rev() {
            result = fe_sq(&result);
            if ((byte >> bit) & 1) == 1 {
                result = fe_mul(&result, base);
            }
        }
    }
    result
}

fn fe_invert(z: &Fe) -> Fe {
    // p - 2 = 2^255 - 21
    let mut exp = [0xffu8; 32];
    exp[0] = 0xeb; // 235 = 256 - 21
    exp[31] = 0x7f;
    fe_pow_bytes(z, &exp)
}

fn fe_pow_p_minus_5_div_8(z: &Fe) -> Fe {
    // (p - 5) / 8 = (2^255 - 24) / 8 = 2^252 - 3
    let mut exp = [0xffu8; 32];
    exp[0] = 0xfd; // 253
    exp[31] = 0x0f;
    fe_pow_bytes(z, &exp)
}

#[derive(Clone, Copy)]
struct EdPoint {
    x: Fe,
    y: Fe,
    z: Fe,
    t: Fe,
}

const ED_NEUTRAL: EdPoint = EdPoint {
    x: FE_ZERO,
    y: FE_ONE,
    z: FE_ONE,
    t: FE_ZERO,
};

fn point_add(p1: &EdPoint, p2: &EdPoint) -> EdPoint {
    // Complete unified addition on -x^2 + y^2 = 1 + d*x^2*y^2 (Hisil et al. 2008)
    let a = fe_mul(&fe_sub(&p1.y, &p1.x), &fe_sub(&p2.y, &p2.x));
    let b = fe_mul(&fe_add(&p1.y, &p1.x), &fe_add(&p2.y, &p2.x));
    let c = fe_mul(&fe_mul(&p1.t, &FE_2D), &p2.t);
    let z1_2 = fe_add(&p1.z, &p1.z);
    let d = fe_mul(&z1_2, &p2.z);
    let e = fe_sub(&b, &a);
    let f = fe_sub(&d, &c);
    let g = fe_add(&d, &c);
    let h = fe_add(&b, &a);
    EdPoint {
        x: fe_mul(&e, &f),
        y: fe_mul(&g, &h),
        t: fe_mul(&e, &h),
        z: fe_mul(&f, &g),
    }
}

fn point_neg(p: &EdPoint) -> EdPoint {
    EdPoint {
        x: fe_neg(&p.x),
        y: p.y,
        z: p.z,
        t: fe_neg(&p.t),
    }
}

fn point_encode(p: &EdPoint) -> [u8; 32] {
    let z_inv = fe_invert(&p.z);
    let x = fe_mul(&p.x, &z_inv);
    let y = fe_mul(&p.y, &z_inv);
    let x_bytes = fe_to_bytes(&x);
    let mut y_bytes = fe_to_bytes(&y);
    y_bytes[31] |= (x_bytes[0] & 1) << 7;
    y_bytes
}

fn point_decode_canonical(bytes: &[u8; 32]) -> Option<EdPoint> {
    let sign = (bytes[31] >> 7) & 1;
    let mut y_raw = *bytes;
    y_raw[31] &= 0x7f;
    let y = fe_from_bytes_canonical(&y_raw)?;

    let y2 = fe_sq(&y);
    let u = fe_sub(&y2, &FE_ONE); // y^2 - 1
    let v = fe_add(&fe_mul(&FE_D, &y2), &FE_ONE); // d*y^2 + 1

    let v2 = fe_sq(&v);
    let v3 = fe_mul(&v2, &v);
    let v7 = fe_mul(&fe_sq(&v3), &v);
    let uv7 = fe_mul(&u, &v7);
    let mut x = fe_mul(&fe_mul(&u, &v3), &fe_pow_p_minus_5_div_8(&uv7));

    let vx2 = fe_mul(&v, &fe_sq(&x));
    if !fe_eq(&vx2, &u) {
        if fe_eq(&vx2, &fe_neg(&u)) {
            x = fe_mul(&x, &FE_SQRT_M1);
        } else {
            return None;
        }
    }

    let x_bytes = fe_to_bytes(&x);
    if x_bytes == [0u8; 32] && sign == 1 {
        return None;
    }
    if (x_bytes[0] & 1) != sign {
        x = fe_neg(&x);
    }

    Some(EdPoint {
        x,
        y,
        z: FE_ONE,
        t: fe_mul(&x, &y),
    })
}

fn point_scalar_mul(base: &EdPoint, scalar_le: &[u8; 32]) -> EdPoint {
    let mut result = ED_NEUTRAL;
    for byte_idx in (0..32).rev() {
        let byte = scalar_le[byte_idx];
        for bit in (0..8).rev() {
            result = point_add(&result, &result);
            if ((byte >> bit) & 1) == 1 {
                result = point_add(&result, base);
            }
        }
    }
    result
}

fn basepoint() -> EdPoint {
    // RFC 8032 basepoint B has y = 4/5 mod p, sign(x) = 0:
    // encoded bytes: 58 66 66 66 ... 66 (0x58 followed by thirty-one 0x66 bytes)
    let mut b_bytes = [0x66u8; 32];
    b_bytes[0] = 0x58;
    point_decode_canonical(&b_bytes).expect("RFC 8032 basepoint")
}

// Group order L = 2^252 + 27742317777372353535851937790883648493 (little-endian u64 limbs)
const ORDER_L: [u64; 4] = [
    0x5812_631a_5cf5_d3ed,
    0x14de_f9de_a2f7_9cd6,
    0x0000_0000_0000_0000,
    0x1000_0000_0000_0000,
];

fn u256_from_le_bytes(b: &[u8; 32]) -> [u64; 4] {
    [
        u64::from_le_bytes(b[0..8].try_into().unwrap()),
        u64::from_le_bytes(b[8..16].try_into().unwrap()),
        u64::from_le_bytes(b[16..24].try_into().unwrap()),
        u64::from_le_bytes(b[24..32].try_into().unwrap()),
    ]
}

fn u256_to_le_bytes(w: &[u64; 4]) -> [u8; 32] {
    let mut out = [0u8; 32];
    out[0..8].copy_from_slice(&w[0].to_le_bytes());
    out[8..16].copy_from_slice(&w[1].to_le_bytes());
    out[16..24].copy_from_slice(&w[2].to_le_bytes());
    out[24..32].copy_from_slice(&w[3].to_le_bytes());
    out
}

fn u256_ge(a: &[u64; 4], b: &[u64; 4]) -> bool {
    for i in (0..4).rev() {
        if a[i] != b[i] {
            return a[i] > b[i];
        }
    }
    true
}

fn u256_sub(a: &[u64; 4], b: &[u64; 4]) -> [u64; 4] {
    let mut out = [0u64; 4];
    let mut borrow = 0u128;
    for i in 0..4 {
        let diff = (a[i] as u128)
            .wrapping_sub(b[i] as u128)
            .wrapping_sub(borrow);
        out[i] = diff as u64;
        borrow = (diff >> 127) & 1;
    }
    out
}

fn reduce_512_mod_l(hash_le: &[u8; 64]) -> [u8; 32] {
    let mut acc = [0u64; 4];
    for byte_idx in (0..64).rev() {
        let byte = hash_le[byte_idx];
        for bit in (0..8).rev() {
            // acc = acc * 2 + bit
            let c0 = acc[0] >> 63;
            let c1 = acc[1] >> 63;
            let c2 = acc[2] >> 63;
            acc[0] = (acc[0] << 1) | (((byte >> bit) & 1) as u64);
            acc[1] = (acc[1] << 1) | c0;
            acc[2] = (acc[2] << 1) | c1;
            acc[3] = (acc[3] << 1) | c2;
            while u256_ge(&acc, &ORDER_L) {
                acc = u256_sub(&acc, &ORDER_L);
            }
        }
    }
    u256_to_le_bytes(&acc)
}

fn is_small_order_point(p: &EdPoint) -> bool {
    let p2 = point_add(p, p);
    let p4 = point_add(&p2, &p2);
    let p8 = point_add(&p4, &p4);
    let enc = point_encode(&p8);
    let mut neutral_enc = [0u8; 32];
    neutral_enc[0] = 1;
    enc == neutral_enc
}

fn constant_time_eq_32(a: &[u8; 32], b: &[u8; 32]) -> bool {
    let mut diff = 0u8;
    for i in 0..32 {
        diff |= a[i] ^ b[i];
    }
    diff == 0
}

/// Strict Ed25519 signature verification matching `update_signature.py::verify()` (PyNaCl / libsodium).
pub fn verify_ed25519(public_key: &[u8], message: &[u8], signature: &[u8]) -> bool {
    let Ok(pk_bytes): Result<&[u8; 32], _> = public_key.try_into() else {
        return false;
    };
    let Ok(sig_bytes): Result<&[u8; 64], _> = signature.try_into() else {
        return false;
    };
    let r_bytes: [u8; 32] = sig_bytes[0..32].try_into().unwrap();
    let s_bytes: [u8; 32] = sig_bytes[32..64].try_into().unwrap();

    // 1. Canonical S < L
    let s_u256 = u256_from_le_bytes(&s_bytes);
    if u256_ge(&s_u256, &ORDER_L) {
        return false;
    }

    // 2. Canonical public key A on curve and NOT small-order
    let Some(a_point) = point_decode_canonical(pk_bytes) else {
        return false;
    };
    if is_small_order_point(&a_point) {
        return false;
    }
    // Also check R is a canonical curve point
    if point_decode_canonical(&r_bytes).is_none() {
        return false;
    }

    // 3. k = SHA512(R || A || message) mod L
    let mut hasher = Sha512::new();
    hasher.update(r_bytes);
    hasher.update(pk_bytes);
    hasher.update(message);
    let digest: [u8; 64] = hasher.finalize().as_slice().try_into().unwrap();
    let k_scalar = reduce_512_mod_l(&digest);

    // 4. R_expected = [S]B - [k]A
    let sb = point_scalar_mul(&basepoint(), &s_bytes);
    let ka = point_scalar_mul(&a_point, &k_scalar);
    let r_calc = point_add(&sb, &point_neg(&ka));
    let r_calc_bytes = point_encode(&r_calc);

    constant_time_eq_32(&r_calc_bytes, &r_bytes)
}

pub fn decode_hex(hex_str: &str) -> Option<Vec<u8>> {
    let trimmed = hex_str.trim();
    if !trimmed.len().is_multiple_of(2) {
        return None;
    }
    let mut out = Vec::with_capacity(trimmed.len() / 2);
    for chunk in trimmed.as_bytes().as_chunks::<2>().0 {
        let hi = (chunk[0] as char).to_digit(16)?;
        let lo = (chunk[1] as char).to_digit(16)?;
        out.push(((hi << 4) | lo) as u8);
    }
    Some(out)
}

// ---------------------------------------------------------------------------
// Strict duplicate-key-rejecting ASCII JSON parser (`_manifest_json`)
// ---------------------------------------------------------------------------

struct StrictJsonScanner<'a> {
    bytes: &'a [u8],
    pos: usize,
}

impl<'a> StrictJsonScanner<'a> {
    fn skip_ws(&mut self) {
        while self.pos < self.bytes.len()
            && matches!(self.bytes[self.pos], b' ' | b'\t' | b'\r' | b'\n')
        {
            self.pos += 1;
        }
    }

    fn verify_no_duplicate_keys(&mut self) -> Result<(), ()> {
        self.skip_ws();
        let &b = self.bytes.get(self.pos).ok_or(())?;
        match b {
            b'{' => {
                self.pos += 1;
                self.skip_ws();
                if self.bytes.get(self.pos) == Some(&b'}') {
                    self.pos += 1;
                    return Ok(());
                }
                let mut seen = HashSet::new();
                loop {
                    self.skip_ws();
                    let key = self.read_string()?;
                    if !seen.insert(key) {
                        return Err(());
                    }
                    self.skip_ws();
                    if self.bytes.get(self.pos) != Some(&b':') {
                        return Err(());
                    }
                    self.pos += 1;
                    self.verify_no_duplicate_keys()?;
                    self.skip_ws();
                    match self.bytes.get(self.pos) {
                        Some(&b',') => self.pos += 1,
                        Some(&b'}') => {
                            self.pos += 1;
                            break;
                        }
                        _ => return Err(()),
                    }
                }
                Ok(())
            }
            b'[' => {
                self.pos += 1;
                self.skip_ws();
                if self.bytes.get(self.pos) == Some(&b']') {
                    self.pos += 1;
                    return Ok(());
                }
                loop {
                    self.verify_no_duplicate_keys()?;
                    self.skip_ws();
                    match self.bytes.get(self.pos) {
                        Some(&b',') => self.pos += 1,
                        Some(&b']') => {
                            self.pos += 1;
                            break;
                        }
                        _ => return Err(()),
                    }
                }
                Ok(())
            }
            b'"' => {
                let _ = self.read_string()?;
                Ok(())
            }
            _ => {
                // Primitive token (number, true, false, null): advance until delimiter
                let start = self.pos;
                while self.pos < self.bytes.len()
                    && !matches!(
                        self.bytes[self.pos],
                        b' ' | b'\t' | b'\r' | b'\n' | b',' | b'}' | b']'
                    )
                {
                    self.pos += 1;
                }
                if self.pos == start {
                    return Err(());
                }
                Ok(())
            }
        }
    }

    fn read_string(&mut self) -> Result<String, ()> {
        if self.bytes.get(self.pos) != Some(&b'"') {
            return Err(());
        }
        let start = self.pos;
        self.pos += 1;
        while self.pos < self.bytes.len() {
            match self.bytes[self.pos] {
                b'\\' => {
                    self.pos += 2;
                }
                b'"' => {
                    self.pos += 1;
                    let slice = std::str::from_utf8(&self.bytes[start..self.pos]).map_err(|_| ())?;
                    return serde_json::from_str::<String>(slice).map_err(|_| ());
                }
                _ => self.pos += 1,
            }
        }
        Err(())
    }
}

pub fn parse_strict_unique_ascii_json(raw: &[u8]) -> Result<Map<String, Value>, String> {
    if !raw.is_ascii() {
        return Err("İmzalı manifesto ASCII olmalı.".to_owned());
    }
    let val: Value = serde_json::from_slice(raw)
        .map_err(|_| "Signed release record could not be read.".to_owned())?;
    let mut scanner = StrictJsonScanner { bytes: raw, pos: 0 };
    scanner
        .verify_no_duplicate_keys()
        .map_err(|()| "Duplicate signed field".to_owned())?;
    scanner.skip_ws();
    if scanner.pos != raw.len() {
        return Err("Signed release record could not be read.".to_owned());
    }
    val.as_object()
        .cloned()
        .ok_or_else(|| "Signed release record could not be read.".to_owned())
}

// ---------------------------------------------------------------------------
// release_updater.py parity: version, URL allowlist, candidate & manifest auth
// ---------------------------------------------------------------------------

/// Parse `v?X.Y[.Z[.W]]` into a 4-tuple (`release_updater.py::version`).
pub fn parse_update_version(value: &str) -> Result<[u32; 4], String> {
    let re = Regex::new(r"^v?\d+(?:\.\d+){1,3}$").expect("valid static regex");
    if !re.is_match(value) {
        return Err("Geçersiz sürüm.".to_owned());
    }
    let clean = value.strip_prefix('v').unwrap_or(value);
    let mut parts = [0u32; 4];
    for (idx, seg) in clean.split('.').enumerate() {
        parts[idx] = seg.parse().map_err(|_| "Geçersiz sürüm.".to_owned())?;
    }
    Ok(parts)
}

/// Select the highest stable MediAsist release, not the newest release of another app.
/// Empty or unrelated pages are not evidence that the application is current.
pub fn newest_application_release<'a>(config: &UpdateConfig, releases: &'a [Value]) -> Result<Option<&'a Value>, String> {
    let mut best: Option<([u32; 4], &Value)> = None;
    let mut ambiguous = false;
    for release in releases {
        if release.get("draft").and_then(Value::as_bool) != Some(false)
            || release.get("prerelease").and_then(Value::as_bool) != Some(false) { continue; }
        let Some(raw) = release.get("tag_name").and_then(Value::as_str).and_then(|tag| tag.strip_prefix(&config.tag_prefix)) else { continue; };
        let Ok(version) = parse_update_version(raw) else { continue; };
        match best {
            None => { best = Some((version, release)); ambiguous = false; }
            Some((current, _)) if version > current => { best = Some((version, release)); ambiguous = false; }
            Some((current, _)) if version == current => { ambiguous = true; }
            _ => {}
        }
    }
    if ambiguous { return Err("En yeni MediAsist sürümü birden fazla etiketle eşleşiyor.".into()); }
    Ok(best.map(|(_, release)| release))
}

/// Locate exactly the signed full-installer manifest pair (never a patch signature).
pub fn installer_manifest_urls(config: &UpdateConfig, release: &Value, version: &str) -> Result<(String, String), String> {
    let tag = release.get("tag_name").and_then(Value::as_str).ok_or("Yayın etiketi eksik.")?;
    let assets = release.get("assets").and_then(Value::as_array).ok_or("Yayın ekleri eksik.")?;
    let manifest = format!("{}-{}-manifest.json", config.asset_prefix, version);
    let prefix = format!("https://github.com/{}/releases/download/{tag}/", config.repository);
    let find = |name: &str| -> Result<String, String> {
        let matches: Vec<_> = assets.iter().filter(|asset| asset.get("name").and_then(Value::as_str) == Some(name)).collect();
        if matches.len() != 1 || matches[0].get("state").and_then(Value::as_str) != Some("uploaded") {
            return Err(format!("İmzalı kurulum eki eksik veya belirsiz: {name}"));
        }
        let url = matches[0].get("browser_download_url").and_then(Value::as_str).ok_or("Yayın eki adresi eksik.")?;
        if url != format!("{prefix}{name}") { return Err("Yayın eki adresi etiketle eşleşmiyor.".into()); }
        is_allowed_update_url(url)?;
        Ok(url.to_owned())
    };
    Ok((find(&manifest)?, find(&format!("{manifest}.sig"))?))
}

/// HTTPS GitHub host allowlist (`release_updater.py::allowed_url`).
pub fn is_allowed_update_url(url: &str) -> Result<&str, String> {
    let Some(rest) = url.strip_prefix("https://") else {
        return Err("Güncelleme adresi doğrulanamadı.".to_owned());
    };
    let authority = match rest.find(['/', '?', '#']) {
        Some(idx) => &rest[..idx],
        None => rest,
    };
    if authority.is_empty() || authority.contains('@') {
        return Err("Güncelleme adresi doğrulanamadı.".to_owned());
    }
    let host = if let Some((h, port)) = authority.split_once(':') {
        if port != "443" {
            return Err("Güncelleme adresi doğrulanamadı.".to_owned());
        }
        h.to_ascii_lowercase()
    } else {
        authority.to_ascii_lowercase()
    };
    if !matches!(
        host.as_str(),
        "api.github.com"
            | "github.com"
            | "release-assets.githubusercontent.com"
            | "objects.githubusercontent.com"
    ) {
        return Err("Güncelleme adresi doğrulanamadı.".to_owned());
    }
    Ok(url)
}

/// Safe Windows `.exe` installer filename (`release_updater.py::safe_installer_name`).
pub fn is_safe_installer_name(name: &str) -> bool {
    let re = Regex::new(r"(?i)^[A-Za-z0-9][A-Za-z0-9._-]{0,119}\.exe$").expect("valid static regex");
    !name.contains("..") && !name.contains('/') && !name.contains('\\') && re.is_match(name)
        && crate::file_safety::windows_relative_path(name).is_ok()
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct VerifiedInstallerItem {
    pub version: String,
    pub tag: String,
    pub name: String,
    pub url: String,
    pub size: u64,
    pub sha256: String,
    pub manifest: String,
    pub signature: String,
}

/// Authenticate a signed installer manifest + release metadata against `config` (`release_updater.py::signed_item` & `authenticate`).
pub fn verify_signed_installer_release(
    config: &UpdateConfig,
    release: &Value,
    manifest_ascii: &str,
    signature_hex: &str,
) -> Result<VerifiedInstallerItem, String> {
    if release.get("draft").and_then(|v| v.as_bool()).unwrap_or(false)
        || release
            .get("prerelease")
            .and_then(|v| v.as_bool())
            .unwrap_or(false)
    {
        return Err("Taslak veya ön sürüm kabul edilmez.".to_owned());
    }
    let full_tag = release
        .get("tag_name")
        .and_then(|v| v.as_str())
        .unwrap_or("");
    let Some(raw_tag_ver) = full_tag.strip_prefix(&config.tag_prefix) else {
        return Err("Etiket öneki eşleşmiyor.".to_owned());
    };
    if parse_update_version(raw_tag_ver)? <= parse_update_version(&config.version)? {
        return Err("Daha yeni bir sürüm değil.".to_owned());
    }
    let item_version = raw_tag_ver.strip_prefix('v').unwrap_or(raw_tag_ver);

    if !manifest_ascii.is_ascii() || manifest_ascii.len() > 16 * 1024 {
        return Err("İmzalı sürüm kaydı geçersiz.".to_owned());
    }
    let key = decode_hex(&config.signing_public_key)
        .ok_or_else(|| "Signed release record could not be read.".to_owned())?;
    let sig = decode_hex(signature_hex)
        .ok_or_else(|| "Signed release record could not be read.".to_owned())?;
    let signed = parse_strict_unique_ascii_json(manifest_ascii.as_bytes())?;

    if !verify_ed25519(&key, manifest_ascii.as_bytes(), &sig) {
        return Err("Release record signature could not be verified.".to_owned());
    }

    let expected_keys: HashSet<&str> = ["schema", "app", "version", "tag", "name", "size", "sha256"]
        .into_iter()
        .collect();
    let actual_keys: HashSet<&str> = signed.keys().map(String::as_str).collect();
    if actual_keys != expected_keys {
        return Err("Signed installer record does not match the selected release.".to_owned());
    }

    let schema = signed.get("schema").and_then(|v| v.as_u64());
    let app = signed.get("app").and_then(|v| v.as_str());
    let m_ver = signed.get("version").and_then(|v| v.as_str());
    let m_tag = signed.get("tag").and_then(|v| v.as_str());
    let name = signed.get("name").and_then(|v| v.as_str()).unwrap_or("");
    let size = signed.get("size").and_then(|v| v.as_u64()).unwrap_or(0);
    let sha256 = signed.get("sha256").and_then(|v| v.as_str()).unwrap_or("");

    let expected_tag = format!("{}{item_version}", config.tag_prefix);
    if schema != Some(1)
        || app != Some(config.asset_prefix.as_str())
        || m_ver != Some(item_version)
        || m_tag != Some(expected_tag.as_str())
        || full_tag != expected_tag
        || !is_safe_installer_name(name)
        || size == 0
        || size > MAX_INSTALLER_BYTES
    {
        return Err("Signed installer identity or filename is invalid.".to_owned());
    }

    let assets = release
        .get("assets")
        .and_then(|v| v.as_array())
        .ok_or_else(|| "Release metadata is missing.".to_owned())?;
    let matches: Vec<&Value> = assets
        .iter()
        .filter(|a| {
            a.get("name").and_then(|v| v.as_str()) == Some(name)
        })
        .collect();
    if matches.len() != 1 || matches[0].get("state").and_then(Value::as_str) != Some("uploaded") {
        return Err("The signed installer asset is missing or ambiguous.".to_owned());
    }
    let asset = matches[0];
    let digest = asset.get("digest").and_then(|v| v.as_str()).unwrap_or("");
    let asset_size = asset.get("size").and_then(|v| v.as_u64()).unwrap_or(0);
    let digest_re = Regex::new(r"^sha256:[0-9a-f]{64}$").expect("valid static regex");
    if !digest_re.is_match(digest) || &digest[7..] != sha256 || asset_size != size {
        return Err("Published installer metadata does not match its signed record.".to_owned());
    }

    let prefix = format!(
        "https://github.com/{}/releases/download/{full_tag}/",
        config.repository
    );
    let url = asset
        .get("browser_download_url")
        .and_then(|v| v.as_str())
        .unwrap_or("");
    is_allowed_update_url(url)?;
    if !url.starts_with(&prefix) || &url[prefix.len()..] != name {
        return Err("Signed installer URL does not match the release.".to_owned());
    }

    Ok(VerifiedInstallerItem {
        version: item_version.to_owned(),
        tag: full_tag.to_owned(),
        name: name.to_owned(),
        url: url.to_owned(),
        size,
        sha256: sha256.to_owned(),
        manifest: manifest_ascii.to_owned(),
        signature: signature_hex.trim().to_owned(),
    })
}

// ---------------------------------------------------------------------------
// signed_patch.py parity: verify_patch & stage_patch
// ---------------------------------------------------------------------------

/// Verify a signed patch manifest, Ed25519 signature, archive SHA-256, allowlisted
/// `uygulama/<Module>.py` paths and per-file SHA-256 without writing or executing anything.
/// Mirrors `signed_patch.py::verify_patch()`.
pub fn verify_signed_patch(
    config: &UpdateConfig,
    manifest_bytes: &[u8],
    signature_hex: &str,
    archive_bytes: &[u8],
) -> Result<BTreeMap<String, Vec<u8>>, String> {
    if archive_bytes.len() > MAX_PATCH_ARCHIVE_BYTES || manifest_bytes.len() > MAX_PATCH_MANIFEST_BYTES {
        return Err("Yama boyutu izin verilen sınırı aşıyor.".to_owned());
    }
    let sig = decode_hex(signature_hex)
        .ok_or_else(|| "Yama imzası veya kaydı okunamıyor.".to_owned())?;
    let key = decode_hex(&config.signing_public_key)
        .ok_or_else(|| "Yama imzası veya kaydı okunamıyor.".to_owned())?;
    let manifest = parse_strict_unique_ascii_json(manifest_bytes)
        .map_err(|_| "Yama imzası veya kaydı okunamıyor.".to_owned())?;

    if !verify_ed25519(&key, manifest_bytes, &sig) {
        return Err("Yama imzası doğrulanamadı.".to_owned());
    }

    let expected_keys: HashSet<&str> = [
        "schema",
        "app",
        "base_version",
        "version",
        "archive_sha256",
        "files",
    ]
    .into_iter()
    .collect();
    let actual_keys: HashSet<&str> = manifest.keys().map(String::as_str).collect();
    if actual_keys != expected_keys {
        return Err("Yama kaydı geçersiz.".to_owned());
    }
    if manifest.get("schema").and_then(|v| v.as_u64()) != Some(1)
        || manifest.get("app").and_then(|v| v.as_str()) != Some(config.asset_prefix.as_str())
    {
        return Err("Yama uygulaması uyuşmuyor.".to_owned());
    }
    let ver_re = Regex::new(r"^[0-9]+(?:\.[0-9]+){3}$").expect("valid static regex");
    let base_ver = manifest.get("base_version").and_then(|v| v.as_str());
    let patch_ver = manifest.get("version").and_then(|v| v.as_str()).unwrap_or("");
    if base_ver != Some(config.version.as_str()) || !ver_re.is_match(patch_ver) {
        return Err("Yama temel sürümü uyuşmuyor.".to_owned());
    }
    let archive_sha = manifest
        .get("archive_sha256")
        .and_then(|v| v.as_str())
        .unwrap_or("");
    if sha256_bytes(archive_bytes) != archive_sha {
        return Err("Yama arşivi değiştirilmiş.".to_owned());
    }

    let Some(files_obj) = manifest.get("files").and_then(|v| v.as_object()) else {
        return Err("Yama dosya listesi geçersiz.".to_owned());
    };
    if files_obj.is_empty() || files_obj.len() > MAX_PATCH_FILES {
        return Err("Yama dosya listesi geçersiz.".to_owned());
    }

    let allowed_path_re =
        Regex::new(r"^uygulama/[A-Za-z_][A-Za-z_0-9]*\.py$").expect("valid static regex");
    let hex64_re = Regex::new(r"^[0-9a-f]{64}$").expect("valid static regex");
    let mut expected_files: BTreeMap<String, String> = BTreeMap::new();
    for (p, d_val) in files_obj {
        let Some(d) = d_val.as_str() else {
            return Err("Yama dosya yolu veya özeti geçersiz.".to_owned());
        };
        if !allowed_path_re.is_match(p) || !hex64_re.is_match(d) {
            return Err("Yama dosya yolu veya özeti geçersiz.".to_owned());
        }
        expected_files.insert(p.clone(), d.to_owned());
    }

    extract_and_verify_patch_zip(archive_bytes, &expected_files)
}

fn extract_and_verify_patch_zip(
    bytes: &[u8],
    expected: &BTreeMap<String, String>,
) -> Result<BTreeMap<String, Vec<u8>>, String> {
    if bytes.len() < 22 {
        return Err("Yama arşivi okunamadı.".to_owned());
    }
    let search_start = bytes.len().saturating_sub(22 + 65535);
    let mut eocd_pos = None;
    for pos in (search_start..=bytes.len() - 22).rev() {
        if &bytes[pos..pos + 4] == b"PK\x05\x06" {
            let comment_len = u16::from_le_bytes([bytes[pos + 20], bytes[pos + 21]]) as usize;
            if pos + 22 + comment_len == bytes.len() {
                eocd_pos = Some(pos);
                break;
            }
        }
    }
    let eocd = eocd_pos.ok_or_else(|| "Yama arşivi okunamadı.".to_owned())?;
    let total_entries = u16::from_le_bytes([bytes[eocd + 10], bytes[eocd + 11]]) as usize;
    let cd_size = u32::from_le_bytes(bytes[eocd + 12..eocd + 16].try_into().unwrap()) as usize;
    let cd_offset = u32::from_le_bytes(bytes[eocd + 16..eocd + 20].try_into().unwrap()) as usize;

    if cd_offset.saturating_add(cd_size) > eocd || total_entries != expected.len() {
        return Err("Yama içeriği beklenen dosyalarla eşleşmiyor.".to_owned());
    }

    let mut seen_names = HashSet::new();
    let mut total_unpacked = 0usize;
    let mut result = BTreeMap::new();
    let mut cursor = cd_offset;

    for _ in 0..total_entries {
        if cursor + 46 > cd_offset + cd_size || &bytes[cursor..cursor + 4] != b"PK\x01\x02" {
            return Err("Yama arşivi okunamadı.".to_owned());
        }
        let flags = u16::from_le_bytes([bytes[cursor + 8], bytes[cursor + 9]]);
        let method = u16::from_le_bytes([bytes[cursor + 10], bytes[cursor + 11]]);
        let crc32 = u32::from_le_bytes(bytes[cursor + 16..cursor + 20].try_into().unwrap());
        let comp_size =
            u32::from_le_bytes(bytes[cursor + 20..cursor + 24].try_into().unwrap()) as usize;
        let uncomp_size =
            u32::from_le_bytes(bytes[cursor + 24..cursor + 28].try_into().unwrap()) as usize;
        let name_len = u16::from_le_bytes([bytes[cursor + 28], bytes[cursor + 29]]) as usize;
        let extra_len = u16::from_le_bytes([bytes[cursor + 30], bytes[cursor + 31]]) as usize;
        let comment_len = u16::from_le_bytes([bytes[cursor + 32], bytes[cursor + 33]]) as usize;
        let ext_attr = u32::from_le_bytes(bytes[cursor + 38..cursor + 42].try_into().unwrap());
        let lh_offset =
            u32::from_le_bytes(bytes[cursor + 42..cursor + 46].try_into().unwrap()) as usize;

        let header_end = cursor + 46 + name_len + extra_len + comment_len;
        if header_end > cd_offset + cd_size {
            return Err("Yama arşivi okunamadı.".to_owned());
        }
        let name = std::str::from_utf8(&bytes[cursor + 46..cursor + 46 + name_len])
            .map_err(|_| "Yama arşivi okunamadı.".to_owned())?;
        cursor = header_end;

        let unix_mode = (ext_attr >> 16) & 0o170000;
        if (flags & 1) != 0
            || name.ends_with('/')
            || unix_mode == 0o040000
            || unix_mode == 0o120000
            || uncomp_size > MAX_PATCH_FILE_BYTES
        {
            return Err("Yama içinde desteklenmeyen dosya var.".to_owned());
        }
        let Some(expected_sha) = expected.get(name) else {
            return Err("Yama içeriği beklenen dosyalarla eşleşmiyor.".to_owned());
        };
        if !seen_names.insert(name.to_owned()) {
            return Err("Yama içeriği beklenen dosyalarla eşleşmiyor.".to_owned());
        }
        total_unpacked = total_unpacked.saturating_add(uncomp_size);
        if total_unpacked > MAX_PATCH_ARCHIVE_BYTES {
            return Err("Yama açılmış boyut sınırını aşıyor.".to_owned());
        }

        if lh_offset + 30 > bytes.len() || &bytes[lh_offset..lh_offset + 4] != b"PK\x03\x04" {
            return Err("Yama arşivi okunamadı.".to_owned());
        }
        let lh_nlen = u16::from_le_bytes([bytes[lh_offset + 26], bytes[lh_offset + 27]]) as usize;
        let lh_elen = u16::from_le_bytes([bytes[lh_offset + 28], bytes[lh_offset + 29]]) as usize;
        let d_start = lh_offset + 30 + lh_nlen + lh_elen;
        let d_end = d_start.saturating_add(comp_size);
        if d_end > bytes.len() {
            return Err("Yama arşivi okunamadı.".to_owned());
        }
        let comp_slice = &bytes[d_start..d_end];

        let mut data = Vec::with_capacity(uncomp_size);
        match method {
            0 => data.extend_from_slice(comp_slice),
            8 => {
                let mut dec = DeflateDecoder::new(comp_slice).take((MAX_PATCH_FILE_BYTES + 1) as u64);
                dec.read_to_end(&mut data)
                    .map_err(|_| "Yama arşivi okunamadı.".to_owned())?;
            }
            _ => return Err("Yama içinde desteklenmeyen dosya var.".to_owned()),
        }

        let mut crc = crc32fast::Hasher::new();
        crc.update(&data);
        if data.len() != uncomp_size
            || crc.finalize() != crc32
            || &sha256_bytes(&data) != expected_sha
        {
            return Err("Yama dosyası doğrulanamadı.".to_owned());
        }
        result.insert(name.to_owned(), data);
    }

    Ok(result)
}

/// Verify and stage a signed patch into an isolated directory without activating or executing code.
/// Mirrors `signed_patch.py::stage_patch()`.
pub fn stage_verified_patch(
    config: &UpdateConfig,
    manifest_bytes: &[u8],
    signature_hex: &str,
    archive_bytes: &[u8],
    stage_parent: &Path,
) -> Result<PathBuf, String> {
    let verified = verify_signed_patch(config, manifest_bytes, signature_hex, archive_bytes)?;
    fs::create_dir_all(stage_parent).map_err(|e| e.to_string())?;
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let root = stage_parent.join(format!("mediassist-verified-patch-{nanos:x}"));
    fs::create_dir_all(&root).map_err(|e| e.to_string())?;

    let write_res = (|| -> Result<(), String> {
        for (relative, content) in &verified {
            let destination = root.join(relative);
            if let Some(parent) = destination.parent() {
                fs::create_dir_all(parent).map_err(|e| e.to_string())?;
            }
            let mut stream = OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(&destination)
                .map_err(|e| e.to_string())?;
            stream.write_all(content).map_err(|e| e.to_string())?;
            stream
                .flush()
                .and_then(|()| stream.sync_all())
                .map_err(|e| e.to_string())?;
        }
        Ok(())
    })();

    if let Err(err) = write_res {
        let _ = fs::remove_dir_all(&root);
        return Err(err);
    }
    Ok(root)
}

// ---------------------------------------------------------------------------
// patch_runtime.py::Store parity: atomic activation, TRUSTED guard & crash rollback
// ---------------------------------------------------------------------------

pub const TRUSTED_BOOTSTRAP_MODULES: &[&str] = &[
    "baslat",
    "signed_patch",
    "patch_runtime",
    "release_updater",
    "update_signature",
    "update_config",
    "update_ui",
    "yollar",
];

#[derive(Clone, Debug, Default, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct PatchRuntimeState {
    pub current: Option<String>,
    pub previous: Option<String>,
    pub pending: bool,
    pub attempt: Option<String>,
}

pub type PatchSession = (String, BTreeMap<String, Vec<u8>>, String);

pub struct PatchStore {
    pub root: PathBuf,
    pub config: UpdateConfig,
}

impl PatchStore {
    pub fn new(root: PathBuf, config: UpdateConfig) -> Self {
        Self { root, config }
    }

    pub fn read_state(&self) -> Result<PatchRuntimeState, String> {
        let state_path = self.root.join("state.json");
        let bytes = match fs::read(&state_path) {
            Ok(b) => b,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => {
                return Ok(PatchRuntimeState::default());
            }
            Err(e) => return Err(e.to_string()),
        };
        let obj = parse_strict_unique_ascii_json(&bytes)
            .map_err(|_| "Yama durumu geçersiz.".to_owned())?;
        let expected: HashSet<&str> = ["current", "previous", "pending", "attempt"]
            .into_iter()
            .collect();
        let actual: HashSet<&str> = obj.keys().map(String::as_str).collect();
        if actual != expected {
            return Err("Yama durumu geçersiz.".to_owned());
        }
        let hex64 = Regex::new(r"^[0-9a-f]{64}$").expect("valid static regex");
        for key in ["current", "previous"] {
            if let Some(val) = obj.get(key)
                && !val.is_null()
            {
                let Some(s) = val.as_str() else {
                    return Err("Yama kimliği geçersiz.".to_owned());
                };
                if !hex64.is_match(s) {
                    return Err("Yama kimliği geçersiz.".to_owned());
                }
            }
        }
        serde_json::from_slice(&bytes).map_err(|_| "Yama durumu geçersiz.".to_owned())
    }

    fn write_state(&self, state: &PatchRuntimeState) -> Result<(), String> {
        fs::create_dir_all(&self.root).map_err(|e| e.to_string())?;
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos();
        let temp = self.root.join(format!("{nanos:x}.partial"));
        let data = serde_json::to_vec(state).map_err(|e| e.to_string())?;
        let res = (|| {
            let mut f = OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(&temp)
                .map_err(|e| e.to_string())?;
            f.write_all(&data).map_err(|e| e.to_string())?;
            f.flush()
                .and_then(|()| f.sync_all())
                .map_err(|e| e.to_string())?;
            drop(f);
            fs::rename(&temp, self.root.join("state.json")).map_err(|e| e.to_string())
        })();
        let _ = fs::remove_file(&temp);
        res
    }

    pub fn validate(
        &self,
        manifest: &[u8],
        signature: &str,
        archive: &[u8],
    ) -> Result<(String, BTreeMap<String, Vec<u8>>), String> {
        if self.config.patches_disabled {
            return Err("Derlenmiş masaüstü ikilisinde modül yaması devre dışıdır; tam kurulum kullanın.".to_owned());
        }
        let files = verify_signed_patch(&self.config, manifest, signature, archive)?;
        for rel in files.keys() {
            let stem = Path::new(rel)
                .file_stem()
                .and_then(|s| s.to_str())
                .unwrap_or("")
                .to_ascii_lowercase();
            if TRUSTED_BOOTSTRAP_MODULES.contains(&stem.as_str()) {
                return Err("Güncelleme altyapısı için tam kurulum gerekli.".to_owned());
            }
        }
        let info: Value = serde_json::from_slice(manifest).map_err(|e| e.to_string())?;
        let ver = info
            .get("version")
            .and_then(|v| v.as_str())
            .unwrap_or("");
        if parse_update_version(ver)? <= parse_update_version(&self.config.version)? {
            return Err("Yama sürümü temel sürümden yeni olmalı.".to_owned());
        }
        Ok((ver.to_owned(), files))
    }

    pub fn load_bundle(&self, identity: &str) -> Result<(String, BTreeMap<String, Vec<u8>>), String> {
        let dir = self.root.join(identity);
        let manifest = fs::read(dir.join("manifest.json")).map_err(|e| e.to_string())?;
        let sig_bytes = fs::read(dir.join("signature")).map_err(|e| e.to_string())?;
        let archive = fs::read(dir.join("archive.zip")).map_err(|e| e.to_string())?;
        if manifest.len() > MAX_PATCH_MANIFEST_BYTES
            || sig_bytes.len() > 1024
            || archive.len() > MAX_PATCH_ARCHIVE_BYTES
        {
            return Err("Yama boyutu geçersiz.".to_owned());
        }
        if sha256_bytes(&manifest) != identity {
            return Err("Yama kimliği eşleşmiyor.".to_owned());
        }
        let sig = std::str::from_utf8(&sig_bytes).map_err(|_| "Yama imzası geçersiz.".to_owned())?;
        self.validate(&manifest, sig, &archive)
    }

    pub fn activate(&self, manifest: &[u8], signature: &str, archive: &[u8]) -> Result<String, String> {
        let (new_version, _) = self.validate(manifest, signature, archive)?;
        let identity = sha256_bytes(manifest);
        fs::create_dir_all(&self.root).map_err(|e| e.to_string())?;
        let state = self.read_state()?;
        if state.pending {
            return Err("Önce bekleyen yamanın açılışını tamamlayın.".to_owned());
        }
        let current_version = match &state.current {
            Some(cur_id) => self.load_bundle(cur_id)?.0,
            None => self.config.version.clone(),
        };
        if parse_update_version(&new_version)? <= parse_update_version(&current_version)? {
            return Err("Eski veya aynı yama yüklenemez.".to_owned());
        }
        let target = self.root.join(&identity);
        if !target.exists() {
            let nanos = std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap_or_default()
                .as_nanos();
            let staging = self.root.join(format!("{nanos:x}.staging"));
            fs::create_dir_all(&staging).map_err(|e| e.to_string())?;
            let write_res = (|| -> Result<(), String> {
                for (name, content) in [
                    ("manifest.json", manifest),
                    ("signature", signature.as_bytes()),
                    ("archive.zip", archive),
                ] {
                    let mut f = OpenOptions::new()
                        .write(true)
                        .create_new(true)
                        .open(staging.join(name))
                        .map_err(|e| e.to_string())?;
                    f.write_all(content).map_err(|e| e.to_string())?;
                    f.flush()
                        .and_then(|()| f.sync_all())
                        .map_err(|e| e.to_string())?;
                }
                fs::rename(&staging, &target).map_err(|e| e.to_string())
            })();
            if let Err(e) = write_res {
                let _ = fs::remove_dir_all(&staging);
                return Err(e);
            }
        }
        let _ = self.load_bundle(&identity)?;
        self.write_state(&PatchRuntimeState {
            current: Some(identity),
            previous: state.current,
            pending: true,
            attempt: None,
        })?;
        Ok(new_version)
    }

    pub fn begin_session(&self) -> Result<Option<PatchSession>, String> {
        let mut state = self.read_state()?;
        if state.pending && state.attempt.is_some() {
            // Crash rollback! Previous attempt never reached `mark_healthy`.
            state = PatchRuntimeState {
                current: state.previous.take(),
                previous: None,
                pending: false,
                attempt: None,
            };
            self.write_state(&state)?;
        }
        let Some(cur) = state.current.clone() else {
            return Ok(None);
        };
        let (ver, files) = match self.load_bundle(&cur) {
            Ok(pair) => pair,
            Err(_) => {
                // Corrupt bundle rollback
                state = PatchRuntimeState {
                    current: state.previous.take(),
                    previous: None,
                    pending: false,
                    attempt: None,
                };
                self.write_state(&state)?;
                let Some(fallback) = state.current.clone() else {
                    return Ok(None);
                };
                self.load_bundle(&fallback)?
            }
        };
        let token = format!(
            "{:032x}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap_or_default()
                .as_nanos()
        );
        if state.pending {
            state.attempt = Some(token.clone());
            self.write_state(&state)?;
        }
        Ok(Some((ver, files, token)))
    }

    pub fn mark_healthy(&self, token: &str) -> Result<(), String> {
        let mut state = self.read_state()?;
        if state.pending && state.attempt.as_deref() == Some(token) {
            state.pending = false;
            state.attempt = None;
            self.write_state(&state)?;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn shared_repository_selects_highest_stable_application_version() {
        let cfg = UpdateConfig::default();
        let release = |tag: &str, draft: bool, prerelease: bool| serde_json::json!({"tag_name":tag,"draft":draft,"prerelease":prerelease});
        let mut list = vec![release("OtherApp-v9999.0.0", false, false), release("MediAsist-v2026.10.9", false, false),
            release("MediAsist-v2026.10.10", false, false), release("MediAsist-v9999.0.0", true, false),
            release("MediAsist-v9999.0.0", false, true), release("MediAsist-vbad", false, false)];
        assert_eq!(newest_application_release(&cfg, &list).unwrap().unwrap()["tag_name"], "MediAsist-v2026.10.10");
        assert!(newest_application_release(&cfg, &list[..1]).unwrap().is_none());
        list.push(release("MediAsist-v2026.10.10.0", false, false));
        assert!(newest_application_release(&cfg, &list).is_err());
    }

    #[test]
    fn manifest_pair_is_exact_not_patch_or_unrelated_signature() {
        let cfg = UpdateConfig::default();
        let tag = "MediAsist-v2026.12.13";
        let asset = |name: &str| serde_json::json!({"name":name,"state":"uploaded","browser_download_url":format!("https://github.com/{}/releases/download/{tag}/{name}", cfg.repository)});
        let manifest = "MediAsist-2026.12.13-manifest.json";
        let signature = "MediAsist-2026.12.13-manifest.json.sig";
        let mut release = serde_json::json!({"tag_name":tag,"assets":[asset("MediAsist-2026.12.13-patch-manifest.json.sig"),asset(manifest),asset(signature)]});
        let (m, sig) = installer_manifest_urls(&cfg, &release, "2026.12.13").unwrap();
        assert!(m.ends_with(manifest)); assert!(sig.ends_with(signature));
        release["assets"].as_array_mut().unwrap().push(asset(signature));
        assert!(installer_manifest_urls(&cfg, &release, "2026.12.13").is_err());
    }

    #[test]
    fn signed_full_installer_fixture_is_independent_of_python() {
        let fixture: Value = serde_json::from_str(include_str!("../../contracts/v1/signed_installer.fixture.json")).unwrap();
        let cfg = UpdateConfig { version: "2026.12.12".into(), repository: fixture["repository"].as_str().unwrap().into(),
            signing_public_key: fixture["public_key"].as_str().unwrap().into(), ..UpdateConfig::default() };
        let manifest = fixture["manifest"].as_str().unwrap();
        let signature = fixture["signature"].as_str().unwrap();
        let release = &fixture["release"];
        let result = verify_signed_installer_release(&cfg, release, manifest, signature).unwrap();
        assert_eq!(result.name, "Custom-Installer-x64.exe");
        assert_eq!(result.sha256, sha256_bytes(fixture["payload"].as_str().unwrap().as_bytes()));
        assert!(verify_signed_installer_release(&cfg, release, &format!("{manifest} "), signature).is_err());
        let mut duplicate = release.clone();
        duplicate["assets"].as_array_mut().unwrap().push(release["assets"][0].clone());
        assert!(verify_signed_installer_release(&cfg, &duplicate, manifest, signature).is_err());
        let mut wrong_size = release.clone(); wrong_size["assets"][0]["size"] = serde_json::json!(1);
        assert!(verify_signed_installer_release(&cfg, &wrong_size, manifest, signature).is_err());
        let mut wrong_url = release.clone(); wrong_url["assets"][0]["browser_download_url"] = serde_json::json!("https://github.com/another/repo/releases/download/v1/a.exe");
        assert!(verify_signed_installer_release(&cfg, &wrong_url, manifest, signature).is_err());
        let mut current = cfg.clone(); current.version = result.version;
        assert!(verify_signed_installer_release(&current, release, manifest, signature).is_err());
    }

    #[test]
    fn ed25519_matches_rfc8032_vectors_and_rejects_small_order_and_noncanonical() {
        // Exact vectors from `update_tests/test_signature_vectors.py`
        let key = decode_hex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
            .unwrap();
        let sig = decode_hex(
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e0652249015\
             55fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b",
        )
        .unwrap();

        assert!(verify_ed25519(&key, b"", &sig));
        assert!(!verify_ed25519(&key, b"modified", &sig));

        // RFC 8032 Section 7.1 TEST 2 (1-byte message 0x72)
        let key2 = decode_hex("3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c")
            .unwrap();
        let sig2 = decode_hex(
            "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da\
             085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00",
        )
        .unwrap();
        assert!(verify_ed25519(&key2, &[0x72], &sig2));

        // Identity point (small-order public key) and non-canonical S >= L rejected!
        let mut neutral_key = [0u8; 32];
        neutral_key[0] = 1;
        let mut neutral_sig = [0u8; 64];
        neutral_sig[0] = 1;
        assert!(!verify_ed25519(&neutral_key, b"message", &neutral_sig));
        assert!(!verify_ed25519(&[0u8; 32], b"message", &[0xffu8; 64]));
    }

    #[test]
    fn runtime_update_version_matches_compiled_app_version() {
        let cfg = UpdateConfig::default();
        assert_eq!(cfg.version, crate::contracts::AppInfo::current().build_version);
        assert_eq!(cfg.version, CURRENT_VERSION);
        assert!(parse_update_version(&cfg.version).is_ok());
        #[cfg(windows)]
        assert_eq!(crate::commands::release_preferences::get_release_trust_info().base_version, CURRENT_VERSION);
    }

    #[test]
    fn rejects_duplicate_json_fields_bad_urls_and_preserves_trusted_key() {
        assert_eq!(
            UpdateConfig::default().signing_public_key,
            TRUSTED_SIGNING_PUBLIC_KEY
        );
        assert!(parse_strict_unique_ascii_json(br#"{"schema":1,"schema":2}"#).is_err());
        assert!(parse_strict_unique_ascii_json(br#"{"schema":1,"app":"MediAsist"}"#).is_ok());

        assert!(is_allowed_update_url("https://github.com/mburakharput/uygulama-guncellemeleri/releases/download/v1/a.exe").is_ok());
        assert!(is_allowed_update_url("http://github.com/a.exe").is_err());
        assert!(is_allowed_update_url("https://evil.com/a.exe").is_err());
        assert!(is_safe_installer_name("MediAsist-Setup-2026.10.28.2.exe"));
        assert!(!is_safe_installer_name("../MediAsist.exe"));
        assert!(!is_safe_installer_name("MediAsist.msi"));
    }

    #[test]
    #[ignore = "requires archived Python source and its dependencies; run explicitly for migration acceptance"]
    fn stage10_python_pynacl_and_rust_ed25519_installer_and_patch_runtime_match() {
        let workspace_root = Path::new(env!("CARGO_MANIFEST_DIR"))
            .parent()
            .and_then(Path::parent)
            .expect("workspace root");
        let uygulama_dir = workspace_root.join("uygulama");
        assert!(uygulama_dir.join("release_updater.py").is_file(), "Archived Python source required for this parity test");
        let python = std::env::var_os("MEDIASIST_TEST_PYTHON")
            .map(PathBuf::from)
            .unwrap_or_else(|| {
                let venv = workspace_root.join(".venv").join("Scripts").join("python.exe");
                if venv.is_file() {
                    venv
                } else {
                    PathBuf::from("python")
                }
            });

        let tmp = std::env::temp_dir().join(format!(
            "mediasist_stage10_upd_{:x}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&tmp).unwrap();

        let py_script = r#"
import hashlib, io, json, sys, zipfile
from pathlib import Path
from nacl.signing import SigningKey

uyg = Path(sys.argv[1])
tmp = Path(sys.argv[2])
sys.path.insert(0, str(uyg))

import release_updater, signed_patch

sk = SigningKey.generate()
pk_hex = sk.verify_key.encode().hex()

installer_bytes = b"MZ-fake-installer-binary"
installer_sha = hashlib.sha256(installer_bytes).hexdigest()
installer_manifest = json.dumps({
    "schema": 1,
    "app": "MediAsist",
    "version": "2026.10.28.2",
    "tag": "MediAsist-v2026.10.28.2",
    "name": "MediAsist-Setup-2026.10.28.2.exe",
    "size": len(installer_bytes),
    "sha256": installer_sha,
}, separators=(",", ":"))
installer_sig = sk.sign(installer_manifest.encode("ascii")).signature.hex()

release_json = {
    "draft": False,
    "prerelease": False,
    "tag_name": "MediAsist-v2026.10.28.2",
    "assets": [
        {
            "name": "MediAsist-Setup-2026.10.28.2.exe",
            "state": "uploaded",
            "size": len(installer_bytes),
            "digest": "sha256:" + installer_sha,
            "browser_download_url": "https://github.com/mburakharput/uygulama-guncellemeleri/releases/download/MediAsist-v2026.10.28.2/MediAsist-Setup-2026.10.28.2.exe",
        }
    ],
}

# Build valid patch archive & trusted-module rejected patch archive
def make_patch(rel_path, code_bytes, patch_ver):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(rel_path, code_bytes)
    arch = buf.getvalue()
    man = json.dumps({
        "schema": 1,
        "app": "MediAsist",
        "base_version": "2026.10.28.1",
        "version": patch_ver,
        "archive_sha256": hashlib.sha256(arch).hexdigest(),
        "files": {rel_path: hashlib.sha256(code_bytes).hexdigest()},
    }, separators=(",", ":")).encode("ascii")
    sig = sk.sign(man).signature.hex()
    return man, sig, arch

p1_man, p1_sig, p1_arch = make_patch("uygulama/OrnekModul.py", b"VALUE = 1\n", "2026.10.28.2")
p2_man, p2_sig, p2_arch = make_patch("uygulama/OrnekModul.py", b"VALUE = 2\n", "2026.10.28.3")
bad_trusted_man, bad_trusted_sig, bad_trusted_arch = make_patch("uygulama/release_updater.py", b"HACK = 1\n", "2026.10.28.4")

cfg = {
    "version": "2026.10.28.1",
    "repository": "mburakharput/uygulama-guncellemeleri",
    "asset_prefix": "MediAsist",
    "signing_public_key": pk_hex,
    "tag_prefix": "MediAsist-v",
    "install_scope": "machine",
}
py_verified = signed_patch.verify_patch(cfg, p1_man, p1_sig, p1_arch)
assert py_verified == {"uygulama/OrnekModul.py": b"VALUE = 1\n"}

(tmp / "p1.zip").write_bytes(p1_arch)
(tmp / "p2.zip").write_bytes(p2_arch)
(tmp / "bad_trusted.zip").write_bytes(bad_trusted_arch)

out = {
    "pk_hex": pk_hex,
    "installer_manifest": installer_manifest,
    "installer_sig": installer_sig,
    "installer_sha": installer_sha,
    "release_json": release_json,
    "p1_man": p1_man.decode("ascii"),
    "p1_sig": p1_sig,
    "p2_man": p2_man.decode("ascii"),
    "p2_sig": p2_sig,
    "bad_trusted_man": bad_trusted_man.decode("ascii"),
    "bad_trusted_sig": bad_trusted_sig,
}
sys.stdout.buffer.write(json.dumps(out).encode("utf-8"))
"#;

        let out = std::process::Command::new(&python)
            .args(["-B", "-c", py_script])
            .arg(&uygulama_dir)
            .arg(&tmp)
            .output()
            .expect("spawn python pynacl oracle");
        assert!(
            out.status.success(),
            "python pynacl failed: {}",
            String::from_utf8_lossy(&out.stderr)
        );
        let py: Value = serde_json::from_slice(&out.stdout).unwrap();

        let cfg = UpdateConfig {
            version: "2026.10.28.1".to_owned(), // fixed historical oracle fixture
            repository: "mburakharput/uygulama-guncellemeleri".into(),
            patches_disabled: false,
            signing_public_key: py["pk_hex"].as_str().unwrap().to_owned(),
            ..UpdateConfig::default()
        };

        // 1. Signed installer manifest accepted; tampered signature or wrong public key rejected!
        let item = verify_signed_installer_release(
            &cfg,
            &py["release_json"],
            py["installer_manifest"].as_str().unwrap(),
            py["installer_sig"].as_str().unwrap(),
        )
        .expect("valid signed installer");
        assert_eq!(item.version, "2026.10.28.2");
        assert_eq!(item.sha256, py["installer_sha"].as_str().unwrap());

        assert!(
            verify_signed_installer_release(
                &UpdateConfig::default(), // pinned prod key != generated test key
                &py["release_json"],
                py["installer_manifest"].as_str().unwrap(),
                py["installer_sig"].as_str().unwrap(),
            )
            .is_err()
        );

        // 2. PatchStore: activate v2 -> healthy -> activate v3 -> simulate crash -> automatic rollback to v2!
        let p1_arch = fs::read(tmp.join("p1.zip")).unwrap();
        let p2_arch = fs::read(tmp.join("p2.zip")).unwrap();
        let bad_trusted_arch = fs::read(tmp.join("bad_trusted.zip")).unwrap();

        let store = PatchStore::new(tmp.join("patch_store"), cfg.clone());

        // Rejects patching `release_updater.py` (TRUSTED bootstrap module)
        assert!(
            store
                .activate(
                    py["bad_trusted_man"].as_str().unwrap().as_bytes(),
                    py["bad_trusted_sig"].as_str().unwrap(),
                    &bad_trusted_arch
                )
                .is_err()
        );

        // Activate v2 and mark healthy
        let v2 = store
            .activate(
                py["p1_man"].as_str().unwrap().as_bytes(),
                py["p1_sig"].as_str().unwrap(),
                &p1_arch,
            )
            .unwrap();
        assert_eq!(v2, "2026.10.28.2");
        let (boot_v2, files_v2, tok_v2) = store.begin_session().unwrap().unwrap();
        assert_eq!(boot_v2, "2026.10.28.2");
        assert_eq!(files_v2["uygulama/OrnekModul.py"], b"VALUE = 1\n");
        store.mark_healthy(&tok_v2).unwrap();

        // Activate v3, begin_session (sets attempt token), DO NOT call mark_healthy -> next begin_session rolls back to v2!
        let v3 = store
            .activate(
                py["p2_man"].as_str().unwrap().as_bytes(),
                py["p2_sig"].as_str().unwrap(),
                &p2_arch,
            )
            .unwrap();
        assert_eq!(v3, "2026.10.28.3");
        let (boot_v3, _, _crashed_tok) = store.begin_session().unwrap().unwrap();
        assert_eq!(boot_v3, "2026.10.28.3");

        // Next boot after simulated crash automatically falls back to v2!
        let (recovered_ver, recovered_files, _) = store.begin_session().unwrap().unwrap();
        assert_eq!(recovered_ver, "2026.10.28.2");
        assert_eq!(recovered_files["uygulama/OrnekModul.py"], b"VALUE = 1\n");

        let _ = fs::remove_dir_all(&tmp);
    }
}
