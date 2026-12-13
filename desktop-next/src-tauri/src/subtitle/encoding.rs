/// SRT / legacy-encoding detection and lossless conversion.
/// Mirrors `SrtBicimi.py` and `AltyaziKodlama.py`.
use regex::Regex;

#[derive(Debug, Clone, Copy, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub enum SrtEncoding {
    Utf8,
    Utf8Bom,
    Utf16Le,
    Utf16Be,
    Cp1254,
}

impl SrtEncoding {
    /// Python-compatible label matching `SrtBicimi.py::decode()`.
    pub fn label(self) -> &'static str {
        match self {
            Self::Utf8 => "utf-8",
            Self::Utf8Bom => "utf-8-sig",
            Self::Utf16Le | Self::Utf16Be => "utf-16",
            Self::Cp1254 => "cp1254",
        }
    }

    pub fn from_label(label: &str) -> Result<Self, String> {
        match label.trim().to_ascii_lowercase().as_str() {
            "utf-8" | "utf8" => Ok(Self::Utf8),
            "utf-8-sig" | "utf8-sig" | "utf-8-bom" => Ok(Self::Utf8Bom),
            "cp1254" | "windows-1254" | "1254" => Ok(Self::Cp1254),
            "utf-16" | "utf16" | "utf-16le" => Ok(Self::Utf16Le),
            "utf-16be" => Ok(Self::Utf16Be),
            _ => Err("Desteklenmeyen hedef kodlama.".to_owned()),
        }
    }
}

/// Decode raw subtitle bytes; return `(text, detected_encoding)`.
pub fn decode(raw: &[u8]) -> Result<(String, SrtEncoding), String> {
    if raw.starts_with(b"\xff\xfe") {
        let text = decode_utf16(&raw[2..], false)?;
        return Ok((text, SrtEncoding::Utf16Le));
    }
    if raw.starts_with(b"\xfe\xff") {
        let text = decode_utf16(&raw[2..], true)?;
        return Ok((text, SrtEncoding::Utf16Be));
    }
    if let Some(stripped) = raw.strip_prefix(b"\xef\xbb\xbf") {
        if let Ok(text) = std::str::from_utf8(stripped) {
            return Ok((text.to_owned(), SrtEncoding::Utf8Bom));
        }
    } else if let Ok(text) = std::str::from_utf8(raw) {
        return Ok((text.to_owned(), SrtEncoding::Utf8));
    }

    let text = decode_cp1254(raw);
    if text.contains('\u{FFFD}') {
        return Err("SRT kodlaması okunamadı.".to_owned());
    }
    Ok((text, SrtEncoding::Cp1254))
}

fn decode_utf16(data: &[u8], big_endian: bool) -> Result<String, String> {
    if !data.len().is_multiple_of(2) {
        return Err("SRT kodlaması okunamadı.".to_owned());
    }
    let pairs: Vec<u16> = data
        .as_chunks::<2>()
        .0
        .iter()
        .map(|&[c0, c1]| {
            if big_endian {
                u16::from_be_bytes([c0, c1])
            } else {
                u16::from_le_bytes([c0, c1])
            }
        })
        .collect();
    char::decode_utf16(pairs)
        .collect::<Result<String, _>>()
        .map_err(|_| "SRT kodlaması okunamadı.".to_owned())
}

const fn cp1254_table() -> [char; 256] {
    let mut table = ['\0'; 256];
    let mut i = 0u16;
    while i < 128 {
        table[i as usize] = unsafe { char::from_u32_unchecked(i as u32) };
        i += 1;
    }
    let hi: [(u8, u32); 32] = [
        (0x80, 0x20AC), (0x81, 0xFFFD), (0x82, 0x201A), (0x83, 0x0192),
        (0x84, 0x201E), (0x85, 0x2026), (0x86, 0x2020), (0x87, 0x2021),
        (0x88, 0x02C6), (0x89, 0x2030), (0x8A, 0x0160), (0x8B, 0x2039),
        (0x8C, 0x0152), (0x8D, 0xFFFD), (0x8E, 0xFFFD), (0x8F, 0xFFFD),
        (0x90, 0xFFFD), (0x91, 0x2018), (0x92, 0x2019), (0x93, 0x201C),
        (0x94, 0x201D), (0x95, 0x2022), (0x96, 0x2013), (0x97, 0x2014),
        (0x98, 0x02DC), (0x99, 0x2122), (0x9A, 0x0161), (0x9B, 0x203A),
        (0x9C, 0x0153), (0x9D, 0xFFFD), (0x9E, 0xFFFD), (0x9F, 0x0178),
    ];
    let mut j = 0;
    while j < hi.len() {
        let (byte, cp) = hi[j];
        table[byte as usize] = unsafe { char::from_u32_unchecked(cp) };
        j += 1;
    }
    let lo: [(u8, u32); 96] = [
        (0xA0, 0x00A0), (0xA1, 0x00A1), (0xA2, 0x00A2), (0xA3, 0x00A3),
        (0xA4, 0x00A4), (0xA5, 0x00A5), (0xA6, 0x00A6), (0xA7, 0x00A7),
        (0xA8, 0x00A8), (0xA9, 0x00A9), (0xAA, 0x00AA), (0xAB, 0x00AB),
        (0xAC, 0x00AC), (0xAD, 0x00AD), (0xAE, 0x00AE), (0xAF, 0x00AF),
        (0xB0, 0x00B0), (0xB1, 0x00B1), (0xB2, 0x00B2), (0xB3, 0x00B3),
        (0xB4, 0x00B4), (0xB5, 0x00B5), (0xB6, 0x00B6), (0xB7, 0x00B7),
        (0xB8, 0x00B8), (0xB9, 0x00B9), (0xBA, 0x00BA), (0xBB, 0x00BB),
        (0xBC, 0x00BC), (0xBD, 0x00BD), (0xBE, 0x00BE), (0xBF, 0x00BF),
        (0xC0, 0x00C0), (0xC1, 0x00C1), (0xC2, 0x00C2), (0xC3, 0x00C3),
        (0xC4, 0x00C4), (0xC5, 0x00C5), (0xC6, 0x00C6), (0xC7, 0x00C7),
        (0xC8, 0x00C8), (0xC9, 0x00C9), (0xCA, 0x00CA), (0xCB, 0x00CB),
        (0xCC, 0x00CC), (0xCD, 0x00CD), (0xCE, 0x00CE), (0xCF, 0x00CF),
        (0xD0, 0x011E), (0xD1, 0x00D1), (0xD2, 0x00D2), (0xD3, 0x00D3),
        (0xD4, 0x00D4), (0xD5, 0x00D5), (0xD6, 0x00D6), (0xD7, 0x00D7),
        (0xD8, 0x00D8), (0xD9, 0x00D9), (0xDA, 0x00DA), (0xDB, 0x00DB),
        (0xDC, 0x00DC), (0xDD, 0x0130), (0xDE, 0x015E), (0xDF, 0x00DF),
        (0xE0, 0x00E0), (0xE1, 0x00E1), (0xE2, 0x00E2), (0xE3, 0x00E3),
        (0xE4, 0x00E4), (0xE5, 0x00E5), (0xE6, 0x00E6), (0xE7, 0x00E7),
        (0xE8, 0x00E8), (0xE9, 0x00E9), (0xEA, 0x00EA), (0xEB, 0x00EB),
        (0xEC, 0x00EC), (0xED, 0x00ED), (0xEE, 0x00EE), (0xEF, 0x00EF),
        (0xF0, 0x011F), (0xF1, 0x00F1), (0xF2, 0x00F2), (0xF3, 0x00F3),
        (0xF4, 0x00F4), (0xF5, 0x00F5), (0xF6, 0x00F6), (0xF7, 0x00F7),
        (0xF8, 0x00F8), (0xF9, 0x00F9), (0xFA, 0x00FA), (0xFB, 0x00FB),
        (0xFC, 0x00FC), (0xFD, 0x0131), (0xFE, 0x015F), (0xFF, 0x00FF),
    ];
    let mut k = 0;
    while k < lo.len() {
        let (byte, cp) = lo[k];
        table[byte as usize] = unsafe { char::from_u32_unchecked(cp) };
        k += 1;
    }
    table
}

static CP1254_TABLE: [char; 256] = cp1254_table();

pub fn decode_cp1254(raw: &[u8]) -> String {
    raw.iter().map(|&b| CP1254_TABLE[b as usize]).collect()
}

pub fn encode_cp1254(text: &str) -> Result<Vec<u8>, String> {
    let mut out = Vec::with_capacity(text.len());
    for ch in text.chars() {
        if ch == '\u{FFFD}' {
            return Err(
                "Bazı karakterler Windows Türkçe kodlamasında yok. UTF-8 seçin; kaynak değiştirilmedi."
                    .to_owned(),
            );
        }
        let byte = CP1254_TABLE
            .iter()
            .position(|&c| c == ch)
            .ok_or_else(|| {
                "Bazı karakterler Windows Türkçe kodlamasında yok. UTF-8 seçin; kaynak değiştirilmedi."
                    .to_owned()
            })?;
        out.push(byte as u8);
    }
    Ok(out)
}

pub fn encode_with_encoding(text: &str, encoding: SrtEncoding) -> Result<Vec<u8>, String> {
    match encoding {
        SrtEncoding::Utf8 => Ok(text.as_bytes().to_vec()),
        SrtEncoding::Utf8Bom => {
            let mut v = Vec::with_capacity(3 + text.len());
            v.extend_from_slice(b"\xef\xbb\xbf");
            v.extend_from_slice(text.as_bytes());
            Ok(v)
        }
        SrtEncoding::Utf16Le => {
            let mut v = b"\xff\xfe".to_vec();
            for unit in text.encode_utf16() {
                v.extend_from_slice(&unit.to_le_bytes());
            }
            Ok(v)
        }
        SrtEncoding::Utf16Be => {
            let mut v = b"\xfe\xff".to_vec();
            for unit in text.encode_utf16() {
                v.extend_from_slice(&unit.to_be_bytes());
            }
            Ok(v)
        }
        SrtEncoding::Cp1254 => encode_cp1254(text),
    }
}

/// Re-encode subtitle bytes to an explicit target encoding (`utf-8-sig` or `cp1254`).
/// Mirrors `AltyaziKodlama.py::convert()`.
pub fn convert_encoding(raw: &[u8], target: SrtEncoding) -> Result<(String, Vec<u8>, SrtEncoding), String> {
    if !matches!(target, SrtEncoding::Utf8Bom | SrtEncoding::Cp1254) {
        return Err("Desteklenmeyen hedef kodlama.".to_owned());
    }
    let (text, source) = decode(raw)?;
    if text.contains('\u{FFFD}') {
        return Err(
            "Metinde bozuk karakter işareti var. Dönüşüm kayıp harfleri onaramaz.".to_owned(),
        );
    }
    let payload = encode_with_encoding(&text, target)?;
    let (round, _) = decode(&payload)?;
    if round != text {
        return Err("Karakter doğrulaması başarısız; kopya oluşturulmadı.".to_owned());
    }
    Ok((text, payload, source))
}

/// Remove blocks whose text lines (after index + timing) are entirely blank.
/// Mirrors `SrtBicimi.py::remove_empty_blocks()`.
pub fn remove_empty_blocks(content: &str) -> Result<String, String> {
    let split_re = Regex::new(r"\r?\n[ \t]*\r?\n").expect("valid static regex");
    let parts: Vec<&str> = split_re
        .split(content.trim())
        .filter(|block| {
            let lines: Vec<&str> = block.lines().collect();
            lines.len() > 2 && lines[2..].iter().any(|l| !l.trim().is_empty())
        })
        .collect();
    if parts.is_empty() {
        return Err("Temizleme sonrası altyazı metni kalmadı; çıktı kaydedilmedi.".to_owned());
    }
    let newline = if content.contains("\r\n") { "\r\n" } else { "\n" };
    let sep = format!("{newline}{newline}");
    Ok(parts.join(&sep) + newline)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn decodes_plain_utf8_bom_utf16_and_cp1254() {
        let raw = "1\r\n00:00:01,000 --> 00:00:02,000\r\nMerhaba\r\n".as_bytes();
        let (text, enc) = decode(raw).unwrap();
        assert_eq!(enc, SrtEncoding::Utf8);
        assert!(text.contains("Merhaba"));

        let mut bom = b"\xef\xbb\xbf".to_vec();
        bom.extend_from_slice("Şğüöçıİ".as_bytes());
        let (t_bom, e_bom) = decode(&bom).unwrap();
        assert_eq!(e_bom, SrtEncoding::Utf8Bom);
        assert_eq!(e_bom.label(), "utf-8-sig");
        assert_eq!(t_bom, "Şğüöçıİ");

        let utf16_be = encode_with_encoding("Türkçe UTF16", SrtEncoding::Utf16Be).unwrap();
        let (t16, e16) = decode(&utf16_be).unwrap();
        assert_eq!(e16, SrtEncoding::Utf16Be);
        assert_eq!(t16, "Türkçe UTF16");

        let cp = [0xDD_u8, 0x79, 0x69, 0x20, 0xFE, 0x61, 0x6E, 0x73]; // "İyi şans"
        let (tcp, ecp) = decode(&cp).unwrap();
        assert_eq!(ecp, SrtEncoding::Cp1254);
        assert_eq!(tcp, "İyi şans");
    }

    #[test]
    fn convert_encoding_rejects_replacement_and_non_cp1254_glyphs() {
        let emoji_utf8 = "Merhaba 🎬".as_bytes();
        assert!(convert_encoding(emoji_utf8, SrtEncoding::Cp1254).is_err());

        let replacement_utf8 = "Bozuk \u{FFFD} metin".as_bytes();
        assert!(convert_encoding(replacement_utf8, SrtEncoding::Utf8Bom).is_err());

        let tr_utf8 = "1\r\n00:00:01,000 --> 00:00:02,000\r\nÇalışma ğüşıöç İĞÜŞÖÇ\r\n".as_bytes();
        let (_, cp_bytes, _) = convert_encoding(tr_utf8, SrtEncoding::Cp1254).unwrap();
        let (_, back_bom, _) = convert_encoding(&cp_bytes, SrtEncoding::Utf8Bom).unwrap();
        assert!(back_bom.starts_with(b"\xef\xbb\xbf"));
        assert_eq!(&back_bom[3..], tr_utf8);
    }

    #[test]
    fn remove_empty_blocks_handles_whitespace_separators() {
        let content = "1\r\n00:00:01,000 --> 00:00:02,000\r\nTest\r\n \t \r\n\
                       2\r\n00:00:03,000 --> 00:00:04,000\r\n   \r\n\r\n\
                       3\r\n00:00:05,000 --> 00:00:06,000\r\nSon\r\n";
        let result = remove_empty_blocks(content).unwrap();
        assert!(result.contains("Test"));
        assert!(result.contains("Son"));
        assert_eq!(result.matches("-->").count(), 2);
    }
}
