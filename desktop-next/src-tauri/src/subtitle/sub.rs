/// Read text SUB formats (MicroDVD, MPL2, SubViewer) into guarded SRT working copies.
/// Mirrors `SubMetin.py` with exact rational FPS arithmetic and bitmap VobSub rejection.
use super::{
    encoding::decode,
    model::{Cue, exclusive_write_fsync, srt_bytes_utf8_bom, validate_cues},
};
use regex::Regex;
use std::{
    fs,
    io::Read,
    path::{Path, PathBuf},
};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RationalFps {
    pub num: i128,
    pub den: i128,
}

pub fn gcd_i128(mut a: i128, mut b: i128) -> i128 {
    a = a.abs();
    b = b.abs();
    while b != 0 {
        let t = a % b;
        a = b;
        b = t;
    }
    if a == 0 { 1 } else { a }
}

/// Python-compatible round-half-to-even for `num / den` (`den > 0`).
pub fn round_ties_even_rational(num: i128, den: i128) -> i64 {
    debug_assert!(den > 0);
    let q = num.div_euclid(den);
    let r = num.rem_euclid(den);
    let twice_r = r * 2;
    let rounded = if twice_r < den {
        q
    } else if twice_r > den {
        q + 1
    } else if q.rem_euclid(2) == 0 {
        q
    } else {
        q + 1
    };
    rounded as i64
}

impl RationalFps {
    pub fn new(num: i128, den: i128) -> Result<Self, String> {
        if den == 0 {
            return Err("Geçerli bir FPS girin.".to_owned());
        }
        let (n, d) = if den < 0 { (-num, -den) } else { (num, den) };
        let g = gcd_i128(n, d);
        let rn = n / g;
        let rd = d / g;
        if rn <= 0 || rn > 240 * rd {
            return Err("FPS 0’dan büyük ve en fazla 240 olmalı.".to_owned());
        }
        Ok(Self { num: rn, den: rd })
    }

    pub fn parse(value: &str) -> Result<Self, String> {
        let normalized = value.trim().replace(',', ".");
        let mapped = match normalized.as_str() {
            "23.976" => "24000/1001",
            "29.97" => "30000/1001",
            "59.94" => "60000/1001",
            other => other,
        };
        if let Some((a, b)) = mapped.split_once('/') {
            let num: i128 = a
                .trim()
                .parse()
                .map_err(|_| "Geçerli bir FPS girin.".to_owned())?;
            let den: i128 = b
                .trim()
                .parse()
                .map_err(|_| "Geçerli bir FPS girin.".to_owned())?;
            return Self::new(num, den);
        }
        if let Some((int_part, frac_part)) = mapped.split_once('.') {
            if frac_part.is_empty() || !frac_part.bytes().all(|b| b.is_ascii_digit()) {
                return Err("Geçerli bir FPS girin.".to_owned());
            }
            let sign: i128 = if int_part.starts_with('-') { -1 } else { 1 };
            let clean_int = int_part.trim_start_matches(['+', '-']);
            if clean_int.is_empty() || !clean_int.bytes().all(|b| b.is_ascii_digit()) {
                return Err("Geçerli bir FPS girin.".to_owned());
            }
            let ip: i128 = clean_int
                .parse()
                .map_err(|_| "Geçerli bir FPS girin.".to_owned())?;
            let fp: i128 = frac_part
                .parse()
                .map_err(|_| "Geçerli bir FPS girin.".to_owned())?;
            let scale = 10i128
                .checked_pow(frac_part.len() as u32)
                .ok_or_else(|| "Geçerli bir FPS girin.".to_owned())?;
            return Self::new(sign * (ip * scale + fp), scale);
        }
        let num: i128 = mapped
            .parse()
            .map_err(|_| "Geçerli bir FPS girin.".to_owned())?;
        Self::new(num, 1)
    }

    pub fn display_python(&self) -> String {
        if self.den == 1 {
            format!("{}", self.num)
        } else {
            format!("{}/{}", self.num, self.den)
        }
    }

    pub fn frame_to_ms(&self, frame: i64) -> i64 {
        // round(frame * 1000 / (num / den)) == round(frame * 1000 * den / num)
        round_ties_even_rational((frame as i128) * 1000 * self.den, self.num)
    }
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SubParseInfo {
    pub format: String,
    pub fps: Option<String>,
    pub source: String,
}

#[derive(Debug, PartialEq, Eq)]
pub enum SubParseError {
    FpsRequired(String),
    BitmapSub(String),
    Invalid(String),
}

impl SubParseError {
    pub fn message(&self) -> &str {
        match self {
            Self::FpsRequired(m) | Self::BitmapSub(m) | Self::Invalid(m) => m,
        }
    }
}

pub fn micro_text(value: &str) -> String {
    let style_re = Regex::new(r"^\{[yY]:([ibusIBUS]+)\}").expect("valid static regex");
    let mut result = Vec::new();
    for part in value.split('|') {
        let mut line = part.to_owned();
        let mut flags: Vec<char> = Vec::new();
        while let Some(caps) = style_re.captures(&line) {
            for ch in caps[1].chars() {
                let lc = ch.to_ascii_lowercase();
                if !flags.contains(&lc) {
                    flags.push(lc);
                }
            }
            let end = caps.get(0).unwrap().end();
            line = line[end..].to_owned();
        }
        for flag in flags.into_iter().rev() {
            line = format!("<{flag}>{line}</{flag}>");
        }
        result.push(line);
    }
    result.join("\n")
}

pub fn parse_sub_clock(value: &str) -> Result<i64, String> {
    let re =
        Regex::new(r"^(\d{1,3}):([0-5]\d):([0-5]\d)[.,](\d{1,3})$").expect("valid static regex");
    let caps = re
        .captures(value.trim())
        .ok_or_else(|| "SUB zaman satırı geçersiz.".to_owned())?;
    let h: i64 = caps[1].parse().unwrap_or(0);
    let m: i64 = caps[2].parse().unwrap_or(0);
    let s: i64 = caps[3].parse().unwrap_or(0);
    let ms_raw = &caps[4];
    let padded = format!("{ms_raw:0<3}");
    let ms: i64 = padded.parse().unwrap_or(0);
    Ok(((h * 60 + m) * 60 + s) * 1000 + ms)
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

pub fn parse_sub(path: &Path, fps: Option<&str>) -> Result<(Vec<Cue>, SubParseInfo), SubParseError> {
    if is_symlink_or_reparse(path) || !path.is_file() {
        return Err(SubParseError::Invalid(
            "Kaynak normal bir SUB dosyası olmalı.".to_owned(),
        ));
    }
    let mut sample = [0u8; 4];
    let sample_len = {
        let mut f =
            fs::File::open(path).map_err(|e| SubParseError::Invalid(format!("SUB okunamadı: {e}")))?;
        f.read(&mut sample).unwrap_or(0)
    };
    if sample_len >= 4
        && (&sample == b"\x00\x00\x01\xba" || &sample == b"\x00\x00\x01\xbd")
    {
        return Err(SubParseError::BitmapSub(
            "Bu IDX/SUB görüntü altyazısıdır. Metin/SRT için OCR gerekir; kaynak değiştirilmedi."
                .to_owned(),
        ));
    }
    let meta = fs::metadata(path).map_err(|e| SubParseError::Invalid(e.to_string()))?;
    if meta.len() > 32 * 1024 * 1024 {
        return Err(SubParseError::Invalid(
            "SUB metin dosyası için beklenenden büyük; görüntü tabanlı olabilir.".to_owned(),
        ));
    }

    let raw = fs::read(path).map_err(|e| SubParseError::Invalid(e.to_string()))?;
    let (decoded, _) = decode(&raw).map_err(SubParseError::Invalid)?;
    let normalized = decoded.replace("\r\n", "\n").replace('\r', "\n");
    let lines: Vec<&str> = normalized.trim().lines().collect();

    let frame_re = Regex::new(r"^\{(\d+)\}\{(\d+)\}(.*)$").expect("valid static regex");
    let mpl2_re = Regex::new(r"^\[(\d+)\]\[(\d+)\](.*)$").expect("valid static regex");
    let header_num_re = Regex::new(r"^\d+(?:\.\d+)?$").expect("valid static regex");

    let mut cues = Vec::new();
    let (format_name, fps_label) = if lines.iter().any(|l| frame_re.is_match(l.trim())) {
        let mut parsed = Vec::new();
        let mut header_fps: Option<RationalFps> = None;
        for line in &lines {
            let trimmed = line.trim();
            if trimmed.is_empty() {
                continue;
            }
            let caps = frame_re.captures(trimmed).ok_or_else(|| {
                SubParseError::Invalid(
                    "MicroDVD SUB içinde tanınmayan satır var; veri atlanmadı.".to_owned(),
                )
            })?;
            let begin: i64 = caps[1].parse().map_err(|_| {
                SubParseError::Invalid("MicroDVD kare numarası geçersiz.".to_owned())
            })?;
            let end: i64 = caps[2].parse().map_err(|_| {
                SubParseError::Invalid("MicroDVD kare numarası geçersiz.".to_owned())
            })?;
            let body = caps.get(3).unwrap().as_str();
            if begin == end && (begin == 0 || begin == 1) && header_num_re.is_match(body.trim()) {
                header_fps = Some(
                    RationalFps::parse(body.trim()).map_err(SubParseError::Invalid)?,
                );
                continue;
            }
            parsed.push((begin, end, body));
        }
        let rate = match (fps, header_fps) {
            (Some(explicit), _) => RationalFps::parse(explicit).map_err(SubParseError::Invalid)?,
            (None, Some(hdr)) => hdr,
            (None, None) => {
                return Err(SubParseError::FpsRequired(
                    "MicroDVD SUB kare tabanlıdır. Doğru zamanlama için FPS seçin.".to_owned(),
                ));
            }
        };
        for (begin, end, body) in parsed {
            cues.push(Cue {
                start: rate.frame_to_ms(begin),
                end: rate.frame_to_ms(end),
                text: micro_text(body),
            });
        }
        ("MicroDVD".to_owned(), Some(rate.display_python()))
    } else if lines.iter().any(|l| mpl2_re.is_match(l.trim())) {
        for line in &lines {
            let trimmed = line.trim();
            if trimmed.is_empty() {
                continue;
            }
            let caps = mpl2_re.captures(trimmed).ok_or_else(|| {
                SubParseError::Invalid(
                    "MPL2 SUB içinde tanınmayan satır var; veri atlanmadı.".to_owned(),
                )
            })?;
            let begin: i64 = caps[1]
                .parse()
                .map_err(|_| SubParseError::Invalid("MPL2 zamanı geçersiz.".to_owned()))?;
            let end: i64 = caps[2]
                .parse()
                .map_err(|_| SubParseError::Invalid("MPL2 zamanı geçersiz.".to_owned()))?;
            let parts: Vec<String> = caps[3]
                .split('|')
                .map(|part| {
                    if let Some(rest) = part.strip_prefix('/') {
                        format!("<i>{rest}</i>")
                    } else {
                        part.to_owned()
                    }
                })
                .collect();
            cues.push(Cue {
                start: begin * 100,
                end: end * 100,
                text: parts.join("\n"),
            });
        }
        ("MPL2".to_owned(), None)
    } else {
        let time_line_re = Regex::new(
            r"^(\d{1,3}:[0-5]\d:[0-5]\d[.,]\d{1,3})\s*,\s*(\d{1,3}:[0-5]\d:[0-5]\d[.,]\d{1,3})$",
        )
        .expect("valid static regex");
        let br_re = Regex::new(r"(?i)\[br\]").expect("valid static regex");
        let mut current: Option<(i64, i64)> = None;
        let mut body: Vec<&str> = Vec::new();

        let finish = |cur: &mut Option<(i64, i64)>,
                      b: &mut Vec<&str>,
                      out: &mut Vec<Cue>| {
            if let Some((st, en)) = cur.take() {
                let joined = b.join("\n");
                let replaced = br_re.replace_all(&joined, "\n").trim().to_owned();
                out.push(Cue {
                    start: st,
                    end: en,
                    text: replaced,
                });
                b.clear();
            }
        };

        for line in &lines {
            let trimmed = line.trim();
            if let Some(caps) = time_line_re.captures(trimmed) {
                finish(&mut current, &mut body, &mut cues);
                let st = parse_sub_clock(&caps[1]).map_err(SubParseError::Invalid)?;
                let en = parse_sub_clock(&caps[2]).map_err(SubParseError::Invalid)?;
                current = Some((st, en));
            } else if current.is_some() {
                if trimmed.is_empty() {
                    finish(&mut current, &mut body, &mut cues);
                } else {
                    body.push(line);
                }
            }
        }
        finish(&mut current, &mut body, &mut cues);
        ("SubViewer".to_owned(), None)
    };

    if cues.is_empty() {
        if path.with_extension("idx").is_file() {
            return Err(SubParseError::BitmapSub(
                "Bu IDX/SUB görüntü altyazısı olabilir; SRT için OCR gerekir.".to_owned(),
            ));
        }
        return Err(SubParseError::Invalid(
            "Metin SUB biçimi tanınmadı. MicroDVD, MPL2 ve SubViewer desteklenir.".to_owned(),
        ));
    }

    validate_cues(&cues).map_err(SubParseError::Invalid)?;
    let recheck = fs::read(path).map_err(|e| SubParseError::Invalid(e.to_string()))?;
    if recheck != raw {
        return Err(SubParseError::Invalid(
            "SUB okuma sırasında değişti; işlem durduruldu.".to_owned(),
        ));
    }

    let resolved = fs::canonicalize(path)
        .unwrap_or_else(|_| path.to_path_buf())
        .to_string_lossy()
        .replace('\\', "/");

    Ok((
        cues,
        SubParseInfo {
            format: format_name,
            fps: fps_label,
            source: resolved,
        },
    ))
}

/// Create a guarded converted `.converted.srt` working copy under `cache_root`.
/// Mirrors `SubMetin.py::working_copy()`.
pub fn create_sub_working_copy(
    path: &Path,
    cache_root: &Path,
    fps: Option<&str>,
) -> Result<(PathBuf, Vec<Cue>, SubParseInfo), SubParseError> {
    let (cues, info) = parse_sub(path, fps)?;
    fs::create_dir_all(cache_root).map_err(|e| SubParseError::Invalid(e.to_string()))?;
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let folder = cache_root.join(format!("sub-{nanos:x}"));
    fs::create_dir_all(&folder).map_err(|e| SubParseError::Invalid(e.to_string()))?;
    let stem = path
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("subtitle");
    let target = folder.join(format!("{stem}.converted.srt"));
    let payload = srt_bytes_utf8_bom(&cues).map_err(SubParseError::Invalid)?;
    if let Err(e) = exclusive_write_fsync(&target, &payload) {
        let _ = fs::remove_dir_all(&folder);
        return Err(SubParseError::Invalid(e.to_string()));
    }
    Ok((target, cues, info))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_microdvd_mpl2_subviewer_and_rejects_vobsub() {
        let tmp = std::env::temp_dir().join(format!(
            "mediasist_sub_test_{:x}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&tmp).unwrap();

        // 1. MicroDVD without FPS header requires explicit FPS
        let micro_no_hdr = tmp.join("a.sub");
        fs::write(&micro_no_hdr, "{25}{50}{y:i}Merhaba|{y:b}Dünya\r\n").unwrap();
        assert!(matches!(
            parse_sub(&micro_no_hdr, None),
            Err(SubParseError::FpsRequired(_))
        ));
        let (cues_m, info_m) = parse_sub(&micro_no_hdr, Some("25")).unwrap();
        assert_eq!(info_m.format, "MicroDVD");
        assert_eq!(cues_m[0].start, 1000);
        assert_eq!(cues_m[0].end, 2000);
        assert_eq!(cues_m[0].text, "<i>Merhaba</i>\n<b>Dünya</b>");

        // 2. MPL2
        let mpl2_path = tmp.join("b.sub");
        fs::write(&mpl2_path, "[15][30]/İtalik satır|Normal satır\n").unwrap();
        let (cues_mpl, info_mpl) = parse_sub(&mpl2_path, None).unwrap();
        assert_eq!(info_mpl.format, "MPL2");
        assert_eq!(cues_mpl[0].start, 1500);
        assert_eq!(cues_mpl[0].end, 3000);
        assert_eq!(cues_mpl[0].text, "<i>İtalik satır</i>\nNormal satır");

        // 3. SubViewer
        let sv_path = tmp.join("c.sub");
        fs::write(
            &sv_path,
            "[INFORMATION]\n[SUBTITLE]\n00:00:01.20,00:00:03.05\nBirinci[BR]İkinci\n\n",
        )
        .unwrap();
        let (cues_sv, info_sv) = parse_sub(&sv_path, None).unwrap();
        assert_eq!(info_sv.format, "SubViewer");
        assert_eq!(cues_sv[0].start, 1200);
        assert_eq!(cues_sv[0].end, 3050);
        assert_eq!(cues_sv[0].text, "Birinci\nİkinci");

        // 4. VobSub MPEG-PS binary header rejected cleanly
        let vob_path = tmp.join("vob.sub");
        fs::write(&vob_path, b"\x00\x00\x01\xbabinary_vobsub_payload").unwrap();
        assert!(matches!(
            parse_sub(&vob_path, Some("25")),
            Err(SubParseError::BitmapSub(_))
        ));

        let _ = fs::remove_dir_all(&tmp);
    }
}
