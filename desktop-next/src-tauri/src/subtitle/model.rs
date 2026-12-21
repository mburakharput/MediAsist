/// Strict SRT reading, validation, diagnostics and guarded atomic persistence.
/// Mirrors `AltyaziMotoru.py` and `AltyaziAraclari.py::validate_cues`.
use super::encoding::{SrtEncoding, decode, encode_with_encoding};
use regex::Regex;
use std::{
    collections::{BTreeMap, HashSet},
    fs::{self, OpenOptions},
    io::Write,
    path::{Path, PathBuf},
    sync::OnceLock,
};

fn time_regex() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r"^(\d{2,3}):([0-5]\d):([0-5]\d)[,.](\d{3})$").expect("valid static regex"))
}

fn blank_line_regex() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r"\n[ \t]*\n").expect("valid static regex"))
}

fn block_split_regex() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r"\n\s*\n").expect("valid static regex"))
}

fn tag_regex() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r"<[^>]*>").expect("valid static regex"))
}

fn ws_regex() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r"\s+").expect("valid static regex"))
}

pub const MAX_TIME_MS: i64 = 1000 * 3_600_000 - 1;

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct Cue {
    pub start: i64,
    pub end: i64,
    pub text: String,
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct LoadedSrt {
    pub cues: Vec<Cue>,
    pub encoding: String,
    pub byte_length: usize,
    pub sha256: String,
}

pub fn parse_millis(value: &str) -> Result<i64, String> {
    let caps = time_regex()
        .captures(value.trim())
        .ok_or_else(|| "Zaman biçimi: 00:00:00,000".to_owned())?;
    let h: i64 = caps[1].parse().map_err(|_| "Zaman biçimi: 00:00:00,000".to_owned())?;
    let m: i64 = caps[2].parse().map_err(|_| "Zaman biçimi: 00:00:00,000".to_owned())?;
    let s: i64 = caps[3].parse().map_err(|_| "Zaman biçimi: 00:00:00,000".to_owned())?;
    let ms: i64 = caps[4].parse().map_err(|_| "Zaman biçimi: 00:00:00,000".to_owned())?;
    Ok(((h * 60 + m) * 60 + s) * 1000 + ms)
}

pub fn format_stamp(value: i64) -> String {
    let h = value / 3_600_000;
    let rem1 = value % 3_600_000;
    let m = rem1 / 60_000;
    let rem2 = rem1 % 60_000;
    let s = rem2 / 1000;
    let ms = rem2 % 1000;
    format!("{h:02}:{m:02}:{s:02},{ms:03}")
}

pub fn validate_cues(cues: &[Cue]) -> Result<(), String> {
    if cues.is_empty() {
        return Err("Altyazı listesi boş olamaz.".to_owned());
    }
    let blank_line_re = blank_line_regex();
    for cue in cues {
        if cue.start < 0 || cue.end <= cue.start || cue.end > MAX_TIME_MS {
            return Err(
                "Zamanlar geçerli ve artan olmalı; negatif veya 1000 saat ve üzeri değer kabul edilmez."
                    .to_owned(),
            );
        }
        let normalized = cue.text.replace("\r\n", "\n");
        if cue.text.trim().is_empty()
            || cue.text.contains("-->")
            || blank_line_re.is_match(&normalized)
        {
            return Err(
                "Metin boş olamaz; zaman kodu veya blok ayıran boş satır içeremez.".to_owned(),
            );
        }
    }
    Ok(())
}

pub fn parse_srt_bytes(raw: &[u8]) -> Result<(Vec<Cue>, SrtEncoding), String> {
    let (decoded, encoding) = decode(raw)?;
    let normalized = decoded.replace("\r\n", "\n").replace('\r', "\n");
    let trimmed = normalized.trim();
    if trimmed.is_empty() {
        return Err("SRT içinde satır bulunamadı".to_owned());
    }

    let block_split = block_split_regex();
    let mut cues = Vec::new();
    let mut seen_numbers = HashSet::new();

    for block in block_split.split(trimmed) {
        let lines: Vec<&str> = block.lines().collect();
        if lines.len() < 2 {
            return Err(
                "SRT bloğunda sıra numarası veya zaman satırı eksik; kaynak dosya değiştirilmedi."
                    .to_owned(),
            );
        }
        let number_text = lines[0].trim();
        if number_text.is_empty() || !number_text.bytes().all(|b| b.is_ascii_digit()) {
            return Err(
                "SRT sıra numarası geçersiz; kaynak dosya değiştirilmedi.".to_owned(),
            );
        }
        let number: u64 = number_text
            .parse()
            .map_err(|_| "SRT sıra numarası geçersiz; kaynak dosya değiştirilmedi.".to_owned())?;
        if number < 1 {
            return Err(
                "SRT sıra numarası geçersiz; kaynak dosya değiştirilmedi.".to_owned(),
            );
        }
        if !seen_numbers.insert(number) {
            return Err(format!(
                "SRT sıra numarası yineleniyor: {number}; kaynak dosya değiştirilmedi."
            ));
        }
        if !lines[1].contains("-->") {
            return Err(
                "SRT zaman satırı eksik veya geçersiz; kaynak dosya değiştirilmedi.".to_owned(),
            );
        }
        if lines.len() < 3 {
            return Err(format!(
                "SRT bloğunun metni boş (sıra {number}); dosya sessizce atlanmadı."
            ));
        }
        let time_parts: Vec<&str> = lines[1].split("-->").collect();
        if time_parts.len() != 2 {
            return Err(format!(
                "SRT zaman satırı geçersiz (sıra {number}); kaynak dosya değiştirilmedi."
            ));
        }
        let start = parse_millis(time_parts[0]).map_err(|_| {
            format!("SRT zaman kodu geçersiz (sıra {number}); kaynak dosya değiştirilmedi.")
        })?;
        let end = parse_millis(time_parts[1]).map_err(|_| {
            format!("SRT zaman kodu geçersiz (sıra {number}); kaynak dosya değiştirilmedi.")
        })?;
        let body = lines[2..].join("\n").trim().to_owned();
        if end <= start {
            return Err(format!(
                "SRT bitiş zamanı başlangıçtan büyük olmalı (sıra {number})."
            ));
        }
        if body.is_empty() {
            return Err(format!(
                "SRT bloğunun metni boş (sıra {number}); dosya sessizce atlanmadı."
            ));
        }
        cues.push(Cue {
            start,
            end,
            text: body,
        });
    }

    if cues.is_empty() {
        return Err("SRT içinde satır bulunamadı".to_owned());
    }
    Ok((cues, encoding))
}

fn parse_millis_lenient(value: &str) -> Option<i64> {
    static LENIENT_TIME: OnceLock<Regex> = OnceLock::new();
    let re = LENIENT_TIME.get_or_init(|| {
        Regex::new(r"(\d{1,3}):([0-5]?\d):([0-5]?\d)[,.](\d{1,3})").expect("valid lenient time regex")
    });
    let caps = re.captures(value.trim())?;
    let h: i64 = caps[1].parse().ok()?;
    let m: i64 = caps[2].parse().ok()?;
    let s: i64 = caps[3].parse().ok()?;
    let ms_raw = &caps[4];
    let ms: i64 = match ms_raw.len() {
        1 => ms_raw.parse::<i64>().ok()? * 100,
        2 => ms_raw.parse::<i64>().ok()? * 10,
        _ => ms_raw.parse::<i64>().ok()?,
    };
    Some(((h * 60 + m) * 60 + s) * 1000 + ms)
}

/// Real-world SRT reader: tries strict `parse_srt_bytes` first, then falls back
/// to a lenient timestamp-driven parser so common downloads (cue #0, duplicate
/// numbers, trailing coordinates, empty blocks, stray footers) still open cleanly.
pub fn parse_srt_bytes_lenient(raw: &[u8]) -> Result<(Vec<Cue>, SrtEncoding), String> {
    if let Ok(parsed) = parse_srt_bytes(raw) {
        return Ok(parsed);
    }
    let (decoded, encoding) = decode(raw)?;
    let normalized = decoded.replace("\r\n", "\n").replace('\r', "\n");
    let lines: Vec<&str> = normalized.lines().collect();
    let mut cues = Vec::new();
    let mut i = 0;
    while i < lines.len() {
        let line = lines[i].trim();
        if line.contains("-->") {
            let mut parts = line.splitn(2, "-->");
            let left = parts.next().unwrap_or("");
            let right = parts.next().unwrap_or("");
            if let (Some(start), Some(raw_end)) = (parse_millis_lenient(left), parse_millis_lenient(right)) {
                let end = if raw_end <= start {
                    (start + 100).min(MAX_TIME_MS)
                } else {
                    raw_end.min(MAX_TIME_MS)
                };
                i += 1;
                let mut body_lines = Vec::new();
                while i < lines.len() {
                    let cur = lines[i].trim();
                    if cur.is_empty() {
                        break;
                    }
                    // Stop if this line is a sequence number immediately followed by a timestamp line
                    if cur.bytes().all(|b| b.is_ascii_digit())
                        && lines.get(i + 1).is_some_and(|next| next.contains("-->"))
                    {
                        break;
                    }
                    if cur.contains("-->") {
                        break;
                    }
                    body_lines.push(lines[i].trim_end());
                    i += 1;
                }
                let text = body_lines.join("\n").trim().to_owned();
                if !text.is_empty() && start < MAX_TIME_MS {
                    cues.push(Cue { start, end, text });
                }
                continue;
            }
        }
        i += 1;
    }
    if cues.is_empty() {
        return Err("SRT içinde geçerli zaman satırı bulunamadı.".to_owned());
    }
    Ok((cues, encoding))
}

pub fn read_srt(path: &Path) -> Result<(Vec<u8>, Vec<Cue>, SrtEncoding), String> {
    let raw = fs::read(path).map_err(|e| format!("SRT okunamadı: {e}"))?;
    let (cues, enc) = parse_srt_bytes(&raw)?;
    Ok((raw, cues, enc))
}

pub fn render_srt_text(cues: &[Cue], newline: &str) -> Result<String, String> {
    validate_cues(cues)?;
    let sep = format!("{newline}{newline}");
    let blocks: Vec<String> = cues
        .iter()
        .enumerate()
        .map(|(i, c)| {
            let clean_body = c.text.replace('\r', "").replace('\n', newline);
            format!(
                "{}{newline}{} --> {}{newline}{clean_body}",
                i + 1,
                format_stamp(c.start),
                format_stamp(c.end)
            )
        })
        .collect();
    Ok(blocks.join(&sep) + newline)
}

pub fn srt_bytes_utf8_bom(cues: &[Cue]) -> Result<Vec<u8>, String> {
    let rendered = render_srt_text(cues, "\r\n")?;
    encode_with_encoding(&rendered, SrtEncoding::Utf8Bom)
}

pub fn cue_cps(cue: &Cue) -> f64 {
    let stripped = tag_regex().replace_all(&cue.text, "").replace('\n', "");
    let char_count = stripped.chars().count() as f64;
    let duration_sec = ((cue.end - cue.start) as f64 / 1000.0).max(0.001);
    char_count / duration_sec
}

/// Returns a normalized screen-position key for a cue based on ASS/SSA
/// positioning tags (`{\an8}`, `{\pos(x,y)}`, `{\move(...)}`, `{\aN}`).
/// Cues without an explicit non-default position share `"an2"` (bottom-center).
pub fn cue_position_key(text: &str) -> String {
    static POS_RE: OnceLock<Regex> = OnceLock::new();
    static MOVE_RE: OnceLock<Regex> = OnceLock::new();
    static AN_RE: OnceLock<Regex> = OnceLock::new();
    static A_RE: OnceLock<Regex> = OnceLock::new();

    let pos_re = POS_RE.get_or_init(|| Regex::new(r"(?i)\{[^}]*\\pos\s*\(([^)]+)\)").expect("valid regex"));
    if let Some(caps) = pos_re.captures(text) {
        let coords: String = caps[1].chars().filter(|c| !c.is_whitespace()).collect();
        return format!("pos:{coords}");
    }
    let move_re = MOVE_RE.get_or_init(|| Regex::new(r"(?i)\{[^}]*\\move\s*\(([^)]+)\)").expect("valid regex"));
    if let Some(caps) = move_re.captures(text) {
        let coords: String = caps[1].chars().filter(|c| !c.is_whitespace()).collect();
        return format!("move:{coords}");
    }
    let an_re = AN_RE.get_or_init(|| Regex::new(r"(?i)\{[^}]*\\an([1-9])(?:[^0-9]|$)").expect("valid regex"));
    if let Some(caps) = an_re.captures(text) {
        return format!("an{}", &caps[1]);
    }
    let a_re = A_RE.get_or_init(|| Regex::new(r"(?i)\{[^}]*\\a([0-9]+)").expect("valid regex"));
    if let Some(caps) = a_re.captures(text) {
        return if &caps[1] == "2" { "an2".to_owned() } else { format!("a{}", &caps[1]) };
    }
    "an2".to_owned()
}

/// Mirrors `AltyaziMotoru.py::issues()`.
pub fn diagnose_issues(cues: &[Cue]) -> BTreeMap<usize, Vec<String>> {
    let ws_re = ws_regex();
    let mut found: BTreeMap<usize, Vec<String>> = BTreeMap::new();
    let mut max_end_by_pos: BTreeMap<String, (i64, usize)> = BTreeMap::new();

    for (i, cue) in cues.iter().enumerate() {
        let mut warnings = Vec::new();
        let pos_key = cue_position_key(&cue.text);
        if let Some(&(max_end, max_index)) = max_end_by_pos.get(&pos_key)
            && cue.start < max_end
        {
            warnings.push("Zaman çakışması".to_owned());
            let prev_entry = found.entry(max_index).or_default();
            if !prev_entry.iter().any(|w| w == "Zaman çakışması") {
                prev_entry.push("Zaman çakışması".to_owned());
            }
        }
        match max_end_by_pos.get_mut(&pos_key) {
            Some(entry) => {
                if cue.end > entry.0 {
                    *entry = (cue.end, i);
                }
            }
            None => {
                max_end_by_pos.insert(pos_key, (cue.end, i));
            }
        }
        if i > 0 && cue.start < cues[i - 1].start {
            warnings.push("Sıra dışı zaman".to_owned());
        }
        if cue_cps(cue) > 20.0 {
            warnings.push("Hızlı okuma".to_owned());
        }
        let lines: Vec<&str> = cue.text.lines().collect();
        if lines.len() > 2 || lines.iter().any(|l| l.chars().count() > 42) {
            warnings.push("Uzun satır".to_owned());
        }
        if i > 0 {
            let cur_norm = ws_re.replace_all(&cue.text, " ").trim().to_owned();
            let prev_norm = ws_re.replace_all(&cues[i - 1].text, " ").trim().to_owned();
            if cur_norm == prev_norm && cue.start - cues[i - 1].end < 2000 {
                warnings.push("Tekrarlanan metin".to_owned());
            }
        }
        if !warnings.is_empty() {
            found.entry(i).or_default().extend(warnings);
        }
    }
    found
}

fn is_symlink_or_reparse(path: &Path) -> bool {
    let Ok(meta) = fs::symlink_metadata(path) else {
        return false;
    };
    if meta.file_type().is_symlink() {
        return true;
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x0400;
        if (meta.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT) != 0 {
            return true;
        }
    }
    false
}

pub fn exclusive_write_fsync(target: &Path, payload: &[u8]) -> Result<(), std::io::Error> {
    let mut f = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(target)?;
    let res = (|| {
        f.write_all(payload)?;
        f.flush()?;
        f.sync_all()
    })();
    if res.is_err() {
        drop(f);
        let _ = fs::remove_file(target);
    }
    res
}

/// Non-overwriting versioned export: `<stem>.MediAsist.v<N>.srt` in UTF-8 with BOM.
/// Mirrors `AltyaziMotoru.py::save_srt()`.
pub fn save_srt_versioned(
    source: &Path,
    expected_raw: &[u8],
    cues: &[Cue],
) -> Result<PathBuf, String> {
    save_srt_versioned_with_encoding(source, expected_raw, cues, SrtEncoding::Utf8Bom)
}

pub fn save_srt_versioned_with_encoding(
    source: &Path,
    expected_raw: &[u8],
    cues: &[Cue],
    encoding: SrtEncoding,
) -> Result<PathBuf, String> {
    let current = fs::read(source).map_err(|_| "Kaynak dosya okunamadı.".to_owned())?;
    if current != expected_raw {
        return Err("Kaynak dosya değişti; yeniden açın.".to_owned());
    }
    let payload = encode_with_encoding(&render_srt_text(cues, "\r\n")?, encoding)?;
    let stem = source
        .file_stem()
        .and_then(|s| s.to_str())
        .ok_or_else(|| "Geçersiz kaynak dosya adı.".to_owned())?;
    let parent = source.parent().unwrap_or_else(|| Path::new("."));

    for version in 1..100_000u32 {
        let target = parent.join(format!("{stem}.MediAsist.v{version}.srt"));
        match exclusive_write_fsync(&target, &payload) {
            Ok(()) => return Ok(target),
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(e) => return Err(format!("SRT kaydedilemedi: {e}")),
        }
    }
    Err("Yeni sürüm adı bulunamadı".to_owned())
}

/// Atomically update the opened SRT in place, preserving original encoding & line endings.
/// Mirrors `AltyaziMotoru.py::save_srt_in_place()`.
pub fn save_srt_in_place(
    source: &Path,
    expected_raw: &[u8],
    cues: &[Cue],
) -> Result<Vec<u8>, String> {
    save_srt_in_place_with_encoding(source, expected_raw, cues, None)
}

pub fn save_srt_in_place_with_encoding(
    source: &Path,
    expected_raw: &[u8],
    cues: &[Cue],
    target_encoding: Option<SrtEncoding>,
) -> Result<Vec<u8>, String> {
    if is_symlink_or_reparse(source) || !source.is_file() {
        return Err("Kaynak normal bir SRT dosyası olmalı.".to_owned());
    }
    let current = fs::read(source).map_err(|_| "Kaynak dosya okunamadı.".to_owned())?;
    if current != expected_raw {
        return Err("Kaynak SRT başka bir işlemde değişti; üzerine yazılmadı.".to_owned());
    }
    validate_cues(cues)?;
    let (original_text, original_encoding) = decode(expected_raw)?;
    let encoding = target_encoding.unwrap_or(original_encoding);
    let newline = if original_text.contains("\r\n") {
        "\r\n"
    } else {
        "\n"
    };
    let rendered = render_srt_text(cues, newline)?;
    let payload = encode_with_encoding(&rendered, encoding).map_err(|_| {
        "Metin seçilen SRT kodlamasında yazılamıyor; dosya değiştirilmedi.".to_owned()
    })?;

    let parent = source.parent().unwrap_or_else(|| Path::new("."));
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let temp = parent.join(format!(".mediasist-{nanos:x}.tmp"));

    let result = (|| -> Result<Vec<u8>, String> {
        exclusive_write_fsync(&temp, &payload)
            .map_err(|e| format!("Geçici SRT yazılamadı: {e}"))?;
        let recheck = fs::read(source).map_err(|_| "Kaynak SRT okunamadı.".to_owned())?;
        if recheck != expected_raw {
            return Err("Kaynak SRT bu sırada değişti; üzerine yazılmadı.".to_owned());
        }
        fs::rename(&temp, source).map_err(|e| format!("SRT güncellenemedi: {e}"))?;
        Ok(payload)
    })();

    let _ = fs::remove_file(&temp);
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn strict_srt_roundtrip_preserves_bom_cp1254_and_line_endings() {
        let tmp = std::env::temp_dir().join(format!(
            "mediasist_srt_test_{:x}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&tmp).unwrap();

        // 1. CP1254 LF file round-trips byte-for-byte via save_srt_in_place
        let lf_text = "1\n00:00:01,250 --> 00:00:03,500\nİyi akşamlar İstanbul\n\n2\n00:00:04,000 --> 00:00:05,000\n<i>Görüşürüz</i>\n";
        let cp_raw = encode_with_encoding(lf_text, SrtEncoding::Cp1254).unwrap();
        let srt_path = tmp.join("ornek.srt");
        fs::write(&srt_path, &cp_raw).unwrap();

        let (read_raw, cues, enc) = read_srt(&srt_path).unwrap();
        assert_eq!(enc, SrtEncoding::Cp1254);
        assert_eq!(cues.len(), 2);
        assert_eq!(cues[0].start, 1250);
        assert_eq!(cues[0].end, 3500);
        assert_eq!(cues[0].text, "İyi akşamlar İstanbul");

        let saved_payload = save_srt_in_place(&srt_path, &read_raw, &cues).unwrap();
        assert_eq!(saved_payload, cp_raw);
        assert_eq!(fs::read(&srt_path).unwrap(), cp_raw);

        // 2. Concurrent source change is rejected without overwriting
        let mut edited = cues.clone();
        edited[0].text = "Yeni metin".into();
        let tampered = encode_with_encoding(
            "1\n00:00:01,000 --> 00:00:02,000\nDışarıdan değişti\n",
            SrtEncoding::Cp1254,
        )
        .unwrap();
        fs::write(&srt_path, &tampered).unwrap();
        assert!(save_srt_in_place(&srt_path, &read_raw, &edited).is_err());
        assert_eq!(fs::read(&srt_path).unwrap(), tampered);

        // 3. Versioned save creates .MediAsist.v1.srt and .v2.srt without touching source
        let v1 = save_srt_versioned(&srt_path, &tampered, &edited).unwrap();
        let v2 = save_srt_versioned(&srt_path, &tampered, &edited).unwrap();
        assert!(v1.ends_with("ornek.MediAsist.v1.srt"));
        assert!(v2.ends_with("ornek.MediAsist.v2.srt"));
        let legacy = save_srt_versioned_with_encoding(&srt_path, &tampered, &cues, SrtEncoding::Cp1254).unwrap();
        assert!(legacy.ends_with("ornek.MediAsist.v3.srt"));
        let (converted, detected) = decode(&fs::read(legacy).unwrap()).unwrap();
        assert_eq!(detected, SrtEncoding::Cp1254);
        assert!(converted.contains("İyi akşamlar İstanbul"));
        assert_eq!(fs::read(&srt_path).unwrap(), tampered);

        let crlf_text = lf_text.replace('\n', "\r\n");
        let utf16_raw = encode_with_encoding(&crlf_text, SrtEncoding::Utf16Be).unwrap();
        fs::write(&srt_path, &utf16_raw).unwrap();
        let preserved = save_srt_in_place(&srt_path, &utf16_raw, &cues).unwrap();
        let (preserved_text, preserved_encoding) = decode(&preserved).unwrap();
        assert_eq!(preserved_encoding, SrtEncoding::Utf16Be);
        assert_eq!(preserved_text, crlf_text);
        let converted = save_srt_in_place_with_encoding(
            &srt_path, &preserved, &cues, Some(SrtEncoding::Utf8Bom),
        ).unwrap();
        let (converted_text, converted_encoding) = decode(&converted).unwrap();
        assert_eq!(converted_encoding, SrtEncoding::Utf8Bom);
        assert_eq!(converted_text, crlf_text);

        let _ = fs::remove_dir_all(&tmp);
    }

    #[test]
    fn rejects_malformed_srt_inputs_without_dropping_data() {
        // Duplicate cue number
        let dup = b"1\n00:00:01,000 --> 00:00:02,000\nA\n\n1\n00:00:03,000 --> 00:00:04,000\nB\n";
        assert!(parse_srt_bytes(dup).is_err());

        // End <= start
        let bad_time = b"1\n00:00:02,000 --> 00:00:02,000\nA\n";
        assert!(parse_srt_bytes(bad_time).is_err());

        // Empty text block
        let empty_body = b"1\n00:00:01,000 --> 00:00:02,000\n   \n";
        assert!(parse_srt_bytes(empty_body).is_err());
    }

    #[test]
    fn diagnoses_overlap_cps_length_and_repeats() {
        let cues = vec![
            Cue {
                start: 1000,
                end: 3000,
                text: "Aynı cümle".into(),
            },
            Cue {
                start: 2500,
                end: 2700,
                text: "Aynı cümle".into(),
            },
        ];
        let found = diagnose_issues(&cues);
        assert!(found[&0].contains(&"Zaman çakışması".to_owned()));
        assert!(found[&1].contains(&"Zaman çakışması".to_owned()));
        assert!(found[&1].contains(&"Hızlı okuma".to_owned()));
        assert!(found[&1].contains(&"Tekrarlanan metin".to_owned()));
    }
}
