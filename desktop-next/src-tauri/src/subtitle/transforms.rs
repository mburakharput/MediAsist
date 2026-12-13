/// Pure, non-mutating subtitle timing and text transformations plus Turkish case folding.
/// Mirrors `AltyaziAraclari.py` and `AltyaziBicimIslemleri.py` (`upper_tr`, `lower_tr`).
use super::{
    model::{Cue, validate_cues},
    sub::{gcd_i128, round_ties_even_rational},
};
use regex::Regex;
use std::collections::HashSet;

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct CueDiffRow {
    pub old_index: Option<usize>,
    pub new_index: Option<usize>,
    pub before: Option<Cue>,
    pub after: Option<Cue>,
}

/// Rational affine timing transform: `round(t * (num / den) + (offset_num / offset_den))`.
/// Mirrors `AltyaziAraclari.py::affine()`.
pub fn affine_rational(
    cues: &[Cue],
    scale_num: i128,
    scale_den: i128,
    offset_num: i128,
    offset_den: i128,
) -> Result<Vec<Cue>, String> {
    if scale_den == 0 || offset_den == 0 {
        return Err("Zaman ölçeği sıfırdan büyük olmalı.".to_owned());
    }
    let (sn, sd) = if scale_den < 0 {
        (-scale_num, -scale_den)
    } else {
        (scale_num, scale_den)
    };
    if sn <= 0 {
        return Err("Zaman ölçeği sıfırdan büyük olmalı.".to_owned());
    }
    let (on, od) = if offset_den < 0 {
        (-offset_num, -offset_den)
    } else {
        (offset_num, offset_den)
    };
    let g_scale = gcd_i128(sn, sd);
    let sn = sn / g_scale;
    let sd = sd / g_scale;
    let g_off = gcd_i128(on, od);
    let on = on / g_off;
    let od = od / g_off;

    // t * (sn / sd) + (on / od) = (t * sn * od + on * sd) / (sd * od)
    let common_den = sd * od;
    let mut output: Vec<Cue> = cues
        .iter()
        .map(|c| {
            let new_start = round_ties_even_rational(
                (c.start as i128) * sn * od + on * sd,
                common_den,
            );
            let new_end = round_ties_even_rational(
                (c.end as i128) * sn * od + on * sd,
                common_den,
            );
            Cue {
                start: new_start,
                end: new_end,
                text: c.text.clone(),
            }
        })
        .collect();
    validate_cues(&output)?;
    Ok(std::mem::take(&mut output))
}

pub fn affine_cues(
    cues: &[Cue],
    numerator: i64,
    denominator: i64,
    offset_ms: i64,
) -> Result<Vec<Cue>, String> {
    affine_rational(cues, numerator as i128, denominator as i128, offset_ms as i128, 1)
}

/// Two-point linear synchronization. Mirrors `AltyaziAraclari.py::two_points()`.
pub fn two_points_sync(
    cues: &[Cue],
    source_first: i64,
    target_first: i64,
    source_last: i64,
    target_last: i64,
) -> Result<Vec<Cue>, String> {
    if [source_first, target_first, source_last, target_last]
        .iter()
        .any(|&t| t < 0)
    {
        return Err("Referans zamanları negatif olamaz.".to_owned());
    }
    if source_last <= source_first || target_last <= target_first {
        return Err("İkinci referans her iki tarafta da ilk referanstan sonra olmalı.".to_owned());
    }
    let sn = (target_last - target_first) as i128;
    let sd = (source_last - source_first) as i128;
    // offset = target_first - source_first * (sn / sd) = (target_first * sd - source_first * sn) / sd
    let on = (target_first as i128) * sd - (source_first as i128) * sn;
    affine_rational(cues, sn, sd, on, sd)
}

fn parse_fps_fraction_1_to_240(s: &str) -> Result<(i128, i128), String> {
    let trimmed = s.trim();
    let err = || "FPS 1–240 aralığında olmalı (örnek: 25 veya 24000/1001).".to_owned();
    let (num, den) = if let Some((a, b)) = trimmed.split_once('/') {
        let n: i128 = a.trim().parse().map_err(|_| err())?;
        let d: i128 = b.trim().parse().map_err(|_| err())?;
        (n, d)
    } else if let Some((ip, fp)) = trimmed.split_once('.') {
        if fp.is_empty() || !fp.bytes().all(|b| b.is_ascii_digit()) {
            return Err(err());
        }
        let sign: i128 = if ip.starts_with('-') { -1 } else { 1 };
        let clean_ip = ip.trim_start_matches(['+', '-']);
        if clean_ip.is_empty() || !clean_ip.bytes().all(|b| b.is_ascii_digit()) {
            return Err(err());
        }
        let i_val: i128 = clean_ip.parse().map_err(|_| err())?;
        let f_val: i128 = fp.parse().map_err(|_| err())?;
        let scale = 10i128.checked_pow(fp.len() as u32).ok_or_else(err)?;
        (sign * (i_val * scale + f_val), scale)
    } else {
        let n: i128 = trimmed.parse().map_err(|_| err())?;
        (n, 1)
    };
    if den == 0 {
        return Err(err());
    }
    let (n, d) = if den < 0 { (-num, -den) } else { (num, den) };
    if n < d || n > 240 * d {
        return Err(err());
    }
    let g = gcd_i128(n, d);
    Ok((n / g, d / g))
}

/// Mirrors `AltyaziAraclari.py::fps_convert()`.
pub fn fps_convert(cues: &[Cue], source_fps: &str, target_fps: &str) -> Result<Vec<Cue>, String> {
    let (bn, bd) = parse_fps_fraction_1_to_240(source_fps)?;
    let (an, ad) = parse_fps_fraction_1_to_240(target_fps)?;
    // before / after = (bn * ad) / (bd * an)
    affine_rational(cues, bn * ad, bd * an, 0, 1)
}

fn wrap_words_no_break(text: &str, width: usize, subsequent_indent: &str) -> Vec<String> {
    let words: Vec<&str> = text.split_whitespace().collect();
    if words.is_empty() {
        return vec![text.to_owned()];
    }
    let mut lines: Vec<String> = Vec::new();
    let mut current = String::new();
    let mut current_chars = 0usize;

    for word in words {
        let word_chars = word.chars().count();
        if current.is_empty() {
            if !lines.is_empty() && !subsequent_indent.is_empty() {
                current.push_str(subsequent_indent);
                current_chars = subsequent_indent.chars().count();
            }
            current.push_str(word);
            current_chars += word_chars;
        } else if current_chars + 1 + word_chars <= width {
            current.push(' ');
            current.push_str(word);
            current_chars += 1 + word_chars;
        } else {
            lines.push(std::mem::take(&mut current));
            if !subsequent_indent.is_empty() {
                current.push_str(subsequent_indent);
                current_chars = subsequent_indent.chars().count();
            } else {
                current_chars = 0;
            }
            current.push_str(word);
            current_chars += word_chars;
        }
    }
    if !current.is_empty() {
        lines.push(current);
    }
    lines
}

/// Mirrors `AltyaziAraclari.py::line_wrap()`.
pub fn line_wrap(
    cues: &[Cue],
    width: usize,
    indices: Option<&[usize]>,
) -> Result<Vec<Cue>, String> {
    if !(15..=100).contains(&width) {
        return Err("Satır uzunluğu 15–100 karakter olmalı.".to_owned());
    }
    let selected: Option<HashSet<usize>> = indices.map(|ix| ix.iter().copied().collect());
    let markup_re = Regex::new(r"<[^>]+>|\{[^}]+\}|[♪♫]").expect("valid static regex");
    let speaker_line_re = Regex::new(r"^\s*[-–—]\s*\S").expect("valid static regex");
    let speaker_trim_re = Regex::new(r"^[-–—]\s*\S").expect("valid static regex");
    let space_re = Regex::new(r"[ \t]+").expect("valid static regex");

    let mut output = cues.to_vec();
    for (idx, cue) in output.iter_mut().enumerate() {
        if let Some(ref sel) = selected
            && !sel.contains(&idx)
        {
            continue;
        }
        // Preserve formatting tags and lyric rows verbatim; never damage markup.
        if markup_re.is_match(&cue.text) {
            continue;
        }
        let raw_lines: Vec<&str> = cue.text.lines().collect();
        let has_speakers = raw_lines.iter().any(|l| speaker_line_re.is_match(l));
        let groups: Vec<String> = if has_speakers {
            raw_lines.iter().map(|l| (*l).to_owned()).collect()
        } else {
            vec![raw_lines.join(" ")]
        };
        let mut wrapped = Vec::new();
        for group in groups {
            let cleaned = space_re.replace_all(group.trim(), " ").into_owned();
            let continuation = if speaker_trim_re.is_match(&cleaned) {
                "  "
            } else {
                ""
            };
            wrapped.extend(wrap_words_no_break(&cleaned, width, continuation));
        }
        cue.text = wrapped.join("\n");
    }
    validate_cues(&output)?;
    Ok(output)
}

fn is_word_char_py(ch: char) -> bool {
    ch.is_alphanumeric() || ch == '_'
}

fn replace_in_plain_segment(
    segment: &str,
    re: &Regex,
    replacement: &str,
    whole_word: bool,
) -> String {
    let mut result = String::with_capacity(segment.len());
    let mut last_end = 0usize;
    for m in re.find_iter(segment) {
        if whole_word {
            let before_ok = segment[..m.start()]
                .chars()
                .next_back()
                .is_none_or(|c| !is_word_char_py(c));
            let after_ok = segment[m.end()..]
                .chars()
                .next()
                .is_none_or(|c| !is_word_char_py(c));
            if !before_ok || !after_ok {
                continue;
            }
        }
        result.push_str(&segment[last_end..m.start()]);
        result.push_str(replacement);
        last_end = m.end();
    }
    result.push_str(&segment[last_end..]);
    result
}

/// Replace visible text only, preserving `<...>` and `{...}` markup tags.
/// Mirrors `AltyaziAraclari.py::replace_text()`.
pub fn replace_text(
    cues: &[Cue],
    search: &str,
    replacement: &str,
    case_sensitive: bool,
    whole_word: bool,
    indices: Option<&[usize]>,
) -> Result<Vec<Cue>, String> {
    if search.is_empty() {
        return Err("Aranacak metin boş olamaz.".to_owned());
    }
    let selected: Option<HashSet<usize>> = indices.map(|ix| ix.iter().copied().collect());
    let escaped = regex::escape(search);
    let pat = if case_sensitive {
        escaped
    } else {
        format!("(?i){escaped}")
    };
    let expr = Regex::new(&pat).map_err(|e| format!("Geçersiz arama ifadesi: {e}"))?;
    let tag_re = Regex::new(r"<[^>]*>|\{[^}]*\}").expect("valid static regex");

    let mut output = cues.to_vec();
    for (idx, cue) in output.iter_mut().enumerate() {
        if let Some(ref sel) = selected
            && !sel.contains(&idx)
        {
            continue;
        }
        let mut rebuilt = String::with_capacity(cue.text.len());
        let mut cursor = 0usize;
        for tag_match in tag_re.find_iter(&cue.text) {
            let plain = &cue.text[cursor..tag_match.start()];
            rebuilt.push_str(&replace_in_plain_segment(plain, &expr, replacement, whole_word));
            rebuilt.push_str(tag_match.as_str());
            cursor = tag_match.end();
        }
        rebuilt.push_str(&replace_in_plain_segment(
            &cue.text[cursor..],
            &expr,
            replacement,
            whole_word,
        ));
        cue.text = rebuilt;
    }
    validate_cues(&output)?;
    Ok(output)
}

/// Mirrors `AltyaziAraclari.py::insert_text()`.
pub fn insert_cue(
    cues: &[Cue],
    start: i64,
    end: i64,
    text: &str,
    gap_ms: i64,
) -> Result<Vec<Cue>, String> {
    let candidate = Cue {
        start,
        end,
        text: text.trim().to_owned(),
    };
    validate_cues(std::slice::from_ref(&candidate))?;
    if gap_ms < 0 {
        return Err("Boşluk süresi negatif olamaz.".to_owned());
    }
    if cues
        .iter()
        .any(|c| start < c.end + gap_ms && end > c.start - gap_ms)
    {
        return Err(
            "Bu zaman aralığı mevcut bir altyazıyla veya seçilen güvenlik boşluğuyla çakışıyor."
                .to_owned(),
        );
    }
    let mut output = cues.to_vec();
    output.push(candidate);
    output.sort_by_key(|c| c.start);
    validate_cues(&output)?;
    Ok(output)
}

/// Turkish-aware uppercase (`i -> İ`, `ı -> I`).
pub fn upper_tr(value: &str) -> String {
    let mut out = String::with_capacity(value.len());
    for ch in value.chars() {
        match ch {
            'i' => out.push('İ'),
            'ı' => out.push('I'),
            _ => {
                for u in ch.to_uppercase() {
                    out.push(u);
                }
            }
        }
    }
    out
}

/// Turkish-aware lowercase (`İ -> i`, `I -> ı`).
pub fn lower_tr(value: &str) -> String {
    let mut out = String::with_capacity(value.len());
    for ch in value.chars() {
        match ch {
            'İ' => out.push('i'),
            'I' => out.push('ı'),
            '\u{0307}' => {}
            _ => {
                for l in ch.to_lowercase() {
                    out.push(l);
                }
            }
        }
    }
    out
}

/// LCS-based cue difference report mirroring `AltyaziAraclari.py::differences()`.
pub fn cue_differences(before: &[Cue], after: &[Cue]) -> Vec<CueDiffRow> {
    let n = before.len();
    let m = after.len();
    let mut dp = vec![vec![0usize; m + 1]; n + 1];
    for i in (0..n).rev() {
        for j in (0..m).rev() {
            dp[i][j] = if before[i] == after[j] {
                1 + dp[i + 1][j + 1]
            } else {
                dp[i + 1][j].max(dp[i][j + 1])
            };
        }
    }

    let mut rows = Vec::new();
    let mut i = 0;
    let mut j = 0;
    while i < n || j < m {
        if i < n && j < m && before[i] == after[j] {
            i += 1;
            j += 1;
            continue;
        }
        // Collect contiguous unequal chunk [a..b) and [c..d) up to next LCS match
        let a = i;
        let c = j;
        while i < n || j < m {
            if i < n && j < m && before[i] == after[j] {
                break;
            }
            if i < n && (j == m || dp[i + 1][j] >= dp[i][j + 1]) {
                i += 1;
            } else {
                j += 1;
            }
        }
        let b = i;
        let d = j;
        let max_span = (b - a).max(d - c);
        for k in 0..max_span {
            let old_idx = (a + k < b).then_some(a + k);
            let new_idx = (c + k < d).then_some(c + k);
            rows.push(CueDiffRow {
                old_index: old_idx,
                new_index: new_idx,
                before: old_idx.map(|ix| before[ix].clone()),
                after: new_idx.map(|ix| after[ix].clone()),
            });
        }
    }
    rows
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn affine_two_points_fps_wrap_replace_insert_and_tr_case_match_oracle() {
        let base = vec![
            Cue {
                start: 1000,
                end: 2000,
                text: "<i>Merhaba</i> dünya, bu satır oldukça uzundur ve kırılmalıdır.".into(),
            },
            Cue {
                start: 3000,
                end: 4500,
                text: "Bu satır biçim etiketi içermez ve kırk iki karakter sınırına göre sarılır."
                    .into(),
            },
        ];

        // Markup row preserved verbatim by line_wrap; plain row wrapped
        let wrapped = line_wrap(&base, 35, None).unwrap();
        assert_eq!(wrapped[0].text, base[0].text);
        assert!(wrapped[1].text.contains('\n'));

        // Replace preserves <i> tag name when searching "i"!
        let replaced = replace_text(&base, "i", "X", true, false, Some(&[0])).unwrap();
        assert!(replaced[0].text.starts_with("<i>"));
        assert!(replaced[0].text.contains("satır"));
        assert_eq!(replaced[1].text, base[1].text);

        // Two-point sync
        let synced = two_points_sync(&base, 1000, 1500, 3000, 3500).unwrap();
        assert_eq!(synced[0].start, 1500);
        assert_eq!(synced[1].start, 3500);

        // FPS convert 25 -> 24000/1001
        let fps_out = fps_convert(&base, "25", "24000/1001").unwrap();
        assert_eq!(fps_out[0].start, 1043); // round(1000 * 25 * 1001 / 24000) = round(1042.7083) = 1043

        // Insert cue with safety gap
        assert!(insert_cue(&base, 2050, 2900, "Ara satır", 100).is_err());
        let inserted = insert_cue(&base, 2100, 2900, "Ara satır", 100).unwrap();
        assert_eq!(inserted.len(), 3);
        assert_eq!(inserted[1].text, "Ara satır");

        // Turkish upper/lower
        assert_eq!(upper_tr("istanbul ışık"), "İSTANBUL IŞIK");
        assert_eq!(lower_tr("İSTANBUL IŞIK"), "istanbul ışık");
    }
}
