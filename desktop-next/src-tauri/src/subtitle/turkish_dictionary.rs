//! Native Turkish TDK circumflex (`tdk_dogrulanmis_sapka.json`), sentence-start capitalization,
//! and translator-credit/ad review engine (`OnarmaOnizleme.py` parity without Python runtime).

use super::{
    compare::QualityFinding,
    model::Cue,
    transforms::{lower_tr, upper_tr},
};
use regex::Regex;
use serde::Deserialize;
use std::{
    collections::{HashMap, HashSet},
    sync::LazyLock,
};

const EMBEDDED_TDK_SAPKA_JSON: &str =
    include_str!("../../../../uygulama/Sozluk/tdk_dogrulanmis_sapka.json");

#[derive(Clone, Debug, Deserialize)]
struct TdkSapkaFile {
    kayitlar: Vec<TdkSapkaEntry>,
}

#[derive(Clone, Debug, Deserialize)]
struct TdkSapkaEntry {
    ifade: String,
    oneriler: Vec<String>,
    otomatik: bool,
}

struct DictionaryTables {
    words: HashMap<String, TdkSapkaEntry>,
    phrases: Vec<(Regex, TdkSapkaEntry)>,
}

static TABLES: LazyLock<DictionaryTables> = LazyLock::new(|| {
    let parsed: TdkSapkaFile =
        serde_json::from_str(EMBEDDED_TDK_SAPKA_JSON).expect("valid embedded TDK sapka json");
    let legacy: HashSet<&str> = ["klasik", "mesela", "evlat", "felaket", "ilan", "reklam"]
        .into_iter()
        .collect();
    let mut words = HashMap::new();
    let mut phrases = Vec::new();
    for entry in parsed.kayitlar {
        if entry.ifade.contains(' ') {
            let escaped_parts: Vec<String> = entry
                .ifade
                .split_whitespace()
                .map(regex::escape)
                .collect();
            let pat = format!(r"(?i){}", escaped_parts.join(r"\s+"));
            if let Ok(re) = Regex::new(&pat) {
                phrases.push((re, entry));
            }
        } else if !legacy.contains(entry.ifade.as_str()) {
            words.insert(entry.ifade.clone(), entry);
        }
    }
    DictionaryTables { words, phrases }
});

static CREDIT_RE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(
        r"(?i)^(?:(?:çeviri|çeviren|tercüme|senkron|senkronizasyon|altyazı hazırlayan|translated by|subtitles? by|sync by|resync by)|çeviri\s*(?:ve|&|/)\s*senkron)\s*[:：-]\s*[\p{L}\p{N}_ .@-]{2,70}$",
    )
    .expect("valid credit regex")
});

static AD_RE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(
        r"(?i)^(?:https?://|www\.)\S+\s*[-–:]?\s*(?:ücretsiz izle|film izle|dizi izle|altyazı indir|hemen üye ol|reklam)\s*[.!]*$",
    )
    .expect("valid ad regex")
});

static TAG_RE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"<[^>]*>|\{\\[^}]*\}").expect("valid tag regex")
});

static WORD_RE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"\p{L}+").expect("valid word regex")
});

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct NativeTurkishProposal {
    pub index: usize,
    pub cue: usize,
    pub category: String,
    pub phrase: String,
    pub choices: Vec<String>,
    pub start: i64,
    pub end: i64,
    pub decision: String,
    pub replacement: String,
    pub note: String,
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct NativeTurkishReviewReport {
    pub ruleset_id: String,
    pub proposals: Vec<NativeTurkishProposal>,
    pub review_findings: Vec<QualityFinding>,
}

pub fn native_ruleset_id() -> String {
    use crate::media::remux::sha256_bytes;
    format!("native-tdk-v1-{}", &sha256_bytes(EMBEDDED_TDK_SAPKA_JSON.as_bytes())[..16])
}

fn is_word_boundary(text: &str, start: usize, end: usize) -> bool {
    let prev_word = text[..start]
        .chars()
        .next_back()
        .is_some_and(|c| c.is_alphanumeric() || c == '_');
    let next_word = text[end..]
        .chars()
        .next()
        .is_some_and(|c| c.is_alphanumeric() || c == '_');
    !prev_word && !next_word
}

fn strip_tags_flat(text: &str) -> String {
    let stripped = TAG_RE.replace_all(text, "");
    stripped.split_whitespace().collect::<Vec<_>>().join(" ")
}

fn is_cleanup_block(text: &str) -> bool {
    let stripped = TAG_RE.replace_all(text, "");
    let visible = stripped.trim();
    if visible.contains('\n') || visible.chars().count() > 160 {
        return false;
    }
    CREDIT_RE.is_match(visible) || AD_RE.is_match(visible)
}

fn ends_sentence(text: &str) -> bool {
    let flat = strip_tags_flat(text);
    let trimmed = flat.trim_end();
    if trimmed.ends_with(['"', '”', '’', '\'', '»', ')', ']'])
        || trimmed.ends_with("...")
        || trimmed.ends_with('…')
    {
        return false;
    }
    if trimmed.ends_with(['!', '?']) {
        return true;
    }
    if let Some(without_dot) = trimmed.strip_suffix('.') {
        let last_word = without_dot
            .rsplit(|c: char| c.is_whitespace() || c == '.')
            .next()
            .unwrap_or("");
        if last_word.chars().count() <= 1 || last_word.chars().all(|c| c.is_ascii_digit()) {
            return false;
        }
        let lw = lower_tr(last_word);
        return !matches!(
            lw.as_str(),
            "dr" | "prof" | "doç" | "sn" | "bay" | "bayan" | "vb" | "vs" | "bkz" | "no" | "st" | "mr" | "mrs" | "ms"
        );
    }
    false
}

fn is_sentence_start(cues: &[Cue], index: usize, byte_pos: usize) -> bool {
    let prefix = strip_tags_flat(&cues[index].text[..byte_pos]);
    if prefix.chars().any(|c| c.is_alphanumeric()) {
        return ends_sentence(&prefix);
    }
    let stripped_punct = prefix.trim_matches(|c: char| {
        matches!(c, ' ' | '-' | '–' | '—' | '"' | '“' | '”' | '‘' | '’' | '\'' | '«' | '»' | '(')
    });
    if !stripped_punct.is_empty() {
        return false;
    }
    if index == 0 {
        return true;
    }
    let mut prev = index;
    while prev > 0 {
        prev -= 1;
        if !is_cleanup_block(&cues[prev].text) {
            return ends_sentence(&cues[prev].text);
        }
    }
    true
}

fn excluded_tag_spans(text: &str) -> Vec<(usize, usize)> {
    TAG_RE.find_iter(text).map(|m| (m.start(), m.end())).collect()
}

fn word_matches<'a>(text: &'a str, excluded: &[(usize, usize)]) -> Vec<regex::Match<'a>> {
    WORD_RE
        .find_iter(text)
        .filter(|m| {
            is_word_boundary(text, m.start(), m.end())
                && !excluded.iter().any(|&(a, b)| a <= m.start() && m.start() < b)
        })
        .collect()
}

fn apply_phrase_circumflex(original: &str, target: &str) -> Option<String> {
    let orig_excl = excluded_tag_spans(original);
    let tgt_excl = excluded_tag_spans(target);
    let src_words = word_matches(original, &orig_excl);
    let dst_words = word_matches(target, &tgt_excl);
    if src_words.len() != dst_words.len() {
        return None;
    }
    let mut out = original.to_owned();
    for (src, dst) in src_words.into_iter().zip(dst_words).rev() {
        let src_plain = lower_tr(src.as_str()).replace('â', "a");
        let dst_plain = lower_tr(dst.as_str()).replace('â', "a");
        if src_plain != dst_plain {
            return None;
        }
        let src_chars: Vec<char> = src.as_str().chars().collect();
        let dst_chars: Vec<char> = lower_tr(dst.as_str()).chars().collect();
        if src_chars.len() != dst_chars.len() {
            return None;
        }
        let replaced: String = src_chars
            .into_iter()
            .zip(dst_chars)
            .map(|(a, b)| {
                if b == 'â' {
                    if a.is_uppercase() { 'Â' } else { 'â' }
                } else {
                    a
                }
            })
            .collect();
        out.replace_range(src.start()..src.end(), &replaced);
    }
    Some(out)
}

fn capitalize_first_tr(word: &str) -> String {
    let mut chars = word.chars();
    let Some(first) = chars.next() else {
        return String::new();
    };
    format!("{}{}", upper_tr(&first.to_string()), chars.as_str())
}

fn is_title_case(word: &str) -> bool {
    let mut chars = word.chars();
    let Some(first) = chars.next() else {
        return false;
    };
    first.is_uppercase() && chars.all(|c| c.is_lowercase())
}

pub fn inspect_cues_turkish_dictionary(
    cues: &[Cue],
    stem_hint: &str,
) -> NativeTurkishReviewReport {
    let tables = &*TABLES;
    let mut protected_names: HashSet<String> = HashSet::new();
    for m in WORD_RE.find_iter(stem_hint) {
        if m.as_str().chars().count() > 1 {
            protected_names.insert(lower_tr(m.as_str()));
        }
    }
    // Collect mid-sentence capitalized tokens as likely proper nouns
    for (i, cue) in cues.iter().enumerate() {
        let excl = excluded_tag_spans(&cue.text);
        for m in word_matches(&cue.text, &excl) {
            let tok = m.as_str();
            let norm = lower_tr(tok);
            if norm == "pekala" || norm == "hala" {
                continue;
            }
            if tok.chars().next().is_some_and(|c| c.is_uppercase())
                && !tok.chars().all(|c| c.is_uppercase())
                && !is_sentence_start(cues, i, m.start())
            {
                protected_names.insert(norm);
            }
        }
    }

    let mut proposals = Vec::new();
    let mut review_findings = Vec::new();

    for (i, cue) in cues.iter().enumerate() {
        if is_cleanup_block(&cue.text) {
            let idx = proposals.len();
            proposals.push(NativeTurkishProposal {
                index: idx,
                cue: i,
                category: "Otomatik imza/reklam temizliği".to_owned(),
                phrase: cue.text.clone(),
                choices: vec![String::new()],
                start: 0,
                end: cue.text.len() as i64,
                decision: "Beklet".to_owned(),
                replacement: String::new(),
                note: "Çevirmen imzası veya reklam bloğu tespit edildi.".to_owned(),
            });
            review_findings.push(QualityFinding {
                tur: "yazim_uyarisi".to_owned(),
                baslangic_ms: cue.start,
                bitis_ms: cue.end,
                aciklama: "Çevirmen imzası veya reklam bloğu incelenmeli.".to_owned(),
                hedef_satirlari: vec![i],
                onem: "uyari".to_owned(),
            });
            continue;
        }

        let excl = excluded_tag_spans(&cue.text);
        let mut covered: Vec<(usize, usize)> = Vec::new();

        // 1. Multi-word phrases
        let mut phrase_hits = Vec::new();
        for (re, row) in &tables.phrases {
            for m in re.find_iter(&cue.text) {
                if !is_word_boundary(&cue.text, m.start(), m.end())
                    || excl.iter().any(|&(a, b)| a < m.end() && m.start() < b)
                {
                    continue;
                }
                let choices: Vec<String> = row
                    .oneriler
                    .iter()
                    .filter_map(|t| apply_phrase_circumflex(m.as_str(), t))
                    .filter(|v| v != m.as_str())
                    .collect();
                if !choices.is_empty() {
                    phrase_hits.push((m.start(), m.end(), m.as_str().to_owned(), row, choices));
                }
            }
        }
        phrase_hits.sort_by(|a, b| (b.1 - b.0).cmp(&(a.1 - a.0)).then_with(|| a.0.cmp(&b.0)));
        for (start, end, phrase, row, choices) in phrase_hits {
            if covered.iter().any(|&(a, b)| start.max(a) < end.min(b)) {
                continue;
            }
            covered.push((start, end));
            let auto = row.otomatik && choices.len() == 1;
            let idx = proposals.len();
            proposals.push(NativeTurkishProposal {
                index: idx,
                cue: i,
                category: if auto {
                    "Otomatik TDK ifade düzeltmesi".to_owned()
                } else {
                    "TDK ifade — bağlam kontrolü".to_owned()
                },
                phrase: phrase.clone(),
                replacement: if auto { choices[0].clone() } else { String::new() },
                choices,
                start: start as i64,
                end: end as i64,
                decision: if auto { "Otomatik".to_owned() } else { "Beklet".to_owned() },
                note: "TDK doğrulamalı çok sözcüklü ifade.".to_owned(),
            });
            if !auto {
                review_findings.push(QualityFinding {
                    tur: "yazim_uyarisi".to_owned(),
                    baslangic_ms: cue.start,
                    bitis_ms: cue.end,
                    aciklama: format!("TDK ifade kontrolü: {phrase}"),
                    hedef_satirlari: vec![i],
                    onem: "bilgi".to_owned(),
                });
            }
        }

        // 2. Single words
        let all_words = word_matches(&cue.text, &excl);
        let single_word_cue = all_words.len() == 1;
        for m in all_words {
            if covered.iter().any(|&(a, b)| a <= m.start() && m.start() < b) {
                continue;
            }
            let token = m.as_str();
            let norm = lower_tr(token);
            if matches!(norm.as_str(), "ama" | "ee" | "aa" | "eh" | "vah" | "tabii") {
                continue;
            }
            if protected_names.contains(&norm)
                || cue.text[m.end()..].starts_with(['\'', '’'])
            {
                continue;
            }
            let plain = norm.replace('â', "a");
            let beginning = is_sentence_start(cues, i, m.start());
            if let Some(row) = tables.words.get(&plain) {
                if row.oneriler.iter().any(|c| c == &norm) {
                    continue;
                }
                let candidates: Vec<&String> =
                    row.oneriler.iter().filter(|c| *c != &norm).collect();
                if candidates.is_empty() {
                    continue;
                }
                let all_upper = token.chars().all(|c| c.is_uppercase());
                let first_upper = token.chars().next().is_some_and(|c| c.is_uppercase());
                let choices: Vec<String> = candidates
                    .into_iter()
                    .map(|cand| {
                        if all_upper {
                            upper_tr(cand)
                        } else if first_upper || beginning {
                            capitalize_first_tr(cand)
                        } else {
                            cand.clone()
                        }
                    })
                    .collect();
                let auto = row.otomatik
                    && choices.len() == 1
                    && (token.chars().all(|c| c.is_lowercase())
                        || (beginning && is_title_case(token) && !single_word_cue)
                        || (norm == "pekala" && is_title_case(token)));
                let idx = proposals.len();
                proposals.push(NativeTurkishProposal {
                    index: idx,
                    cue: i,
                    category: if auto {
                        "Otomatik şapkalı harf düzeltmesi".to_owned()
                    } else {
                        "Şapkalı harf — bağlam kontrolü".to_owned()
                    },
                    phrase: token.to_owned(),
                    replacement: if auto { choices[0].clone() } else { String::new() },
                    choices: choices.clone(),
                    start: m.start() as i64,
                    end: m.end() as i64,
                    decision: if auto { "Otomatik".to_owned() } else { "Beklet".to_owned() },
                    note: if auto {
                        "Anlam ayrımı gerektirmeyen TDK sözlük düzeltmesi.".to_owned()
                    } else {
                        format!(
                            "Anlamı ve özel isim olup olmadığını kontrol edin ({}).",
                            choices.join(" / ")
                        )
                    },
                });
                if !auto {
                    review_findings.push(QualityFinding {
                        tur: "yazim_uyarisi".to_owned(),
                        baslangic_ms: cue.start,
                        bitis_ms: cue.end,
                        aciklama: format!("Şapkalı harf kontrolü: {token} → {}", choices.join(" / ")),
                        hedef_satirlari: vec![i],
                        onem: "bilgi".to_owned(),
                    });
                }
            }
        }
    }

    NativeTurkishReviewReport {
        ruleset_id: native_ruleset_id(),
        proposals,
        review_findings,
    }
}

/// Applies accepted (`"Otomatik"` or `"Kabul"`) proposals to `cues` cleanly in reverse byte order per cue.
pub fn apply_accepted_turkish_proposals(
    cues: &[Cue],
    proposals: &[NativeTurkishProposal],
) -> Vec<Cue> {
    let mut updated = cues.to_vec();
    let mut by_cue: HashMap<usize, Vec<&NativeTurkishProposal>> = HashMap::new();
    for p in proposals {
        if matches!(p.decision.as_str(), "Otomatik" | "Kabul") && p.start >= 0 && p.end >= p.start {
            by_cue.entry(p.cue).or_default().push(p);
        }
    }
    for (cue_idx, mut list) in by_cue {
        let Some(cue) = updated.get_mut(cue_idx) else {
            continue;
        };
        list.sort_by(|a, b| b.start.cmp(&a.start));
        let mut last_start = usize::MAX;
        for p in list {
            let s = p.start as usize;
            let e = p.end as usize;
            if e <= last_start
                && e <= cue.text.len()
                && cue.text.is_char_boundary(s)
                && cue.text.is_char_boundary(e)
                && cue.text[s..e] == p.phrase
            {
                let repl = if !p.replacement.is_empty() {
                    p.replacement.as_str()
                } else {
                    p.choices.first().map(String::as_str).unwrap_or("")
                };
                cue.text.replace_range(s..e, repl);
                last_start = s;
            }
        }
    }
    updated
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn detects_automatic_and_contextual_tdk_circumflex_and_credit_blocks() {
        let cues = vec![
            Cue {
                start: 1000,
                end: 2500,
                text: "pekala hala buradayız.".into(),
            },
            Cue {
                start: 3000,
                end: 4500,
                text: "Çeviri: Deneme Çevirmen".into(),
            },
        ];
        let report = inspect_cues_turkish_dictionary(&cues, "Bolum.S01E01");
        assert!(
            report
                .proposals
                .iter()
                .any(|p| p.phrase == "pekala" && p.decision == "Otomatik" && p.choices == vec!["Pekâlâ"])
        );
        assert!(
            report
                .proposals
                .iter()
                .any(|p| p.phrase == "hala" && p.decision == "Beklet")
        );
        assert!(
            report
                .proposals
                .iter()
                .any(|p| p.category.contains("imza/reklam"))
        );

        let mut accepted = report.proposals.clone();
        for p in &mut accepted {
            if p.phrase == "hala" {
                p.decision = "Kabul".into();
                p.replacement = "hâlâ".into();
            }
        }
        let next = apply_accepted_turkish_proposals(&cues, &accepted);
        assert_eq!(next[0].text, "Pekâlâ hâlâ buradayız.");
    }
}
