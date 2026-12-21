//! Audio & subtitle track language/name normalization and embedded-track UIDs.
//! Mirrors `uygulama/SesIzAdlari.py` without trusting unknown language tags.

use regex::Regex;
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::collections::{HashMap, HashSet};

pub const EMBED_PREFIX: u64 = 0x4D41_5354;

pub const GROUPS: &[(&str, &str)] = &[
    ("tr tur", "Türkçe"),
    ("en eng", "İngilizce"),
    ("ja jpn", "Japonca"),
    ("ko kor", "Korece"),
    ("de deu ger", "Almanca"),
    ("fr fra fre", "Fransızca"),
    ("es spa", "İspanyolca"),
    ("it ita", "İtalyanca"),
    ("pt por", "Portekizce"),
    ("ru rus", "Rusça"),
    ("ar ara", "Arapça"),
    ("zh zho chi cmn", "Çince"),
    ("yue", "Kantonca"),
    ("hi hin", "Hintçe"),
    ("fa fas per", "Farsça"),
    ("nl nld dut", "Felemenkçe"),
    ("sv swe", "İsveççe"),
    ("no nor nb nob nn nno", "Norveççe"),
    ("da dan", "Danca"),
    ("fi fin", "Fince"),
    ("pl pol", "Lehçe"),
    ("cs ces cze", "Çekçe"),
    ("sk slk slo", "Slovakça"),
    ("hu hun", "Macarca"),
    ("el ell gre", "Yunanca"),
    ("ro ron rum", "Rumence"),
    ("bg bul", "Bulgarca"),
    ("uk ukr", "Ukraynaca"),
    ("sr srp", "Sırpça"),
    ("hr hrv", "Hırvatça"),
    ("bs bos", "Boşnakça"),
    ("sl slv", "Slovence"),
    ("he heb", "İbranice"),
    ("id ind", "Endonezce"),
    ("ms msa may", "Malayca"),
    ("th tha", "Tayca"),
    ("vi vie", "Vietnamca"),
    ("ta tam", "Tamilce"),
    ("te tel", "Teluguca"),
    ("bn ben", "Bengalce"),
    ("ur urd", "Urduca"),
    ("az aze", "Azerbaycan Türkçesi"),
    ("ka kat geo", "Gürcüce"),
    ("hy hye arm", "Ermenice"),
    ("et est", "Estonca"),
    ("lv lav", "Letonca"),
    ("lt lit", "Litvanca"),
    ("is isl ice", "İzlandaca"),
    ("mk mkd mac", "Makedonca"),
    ("sq sqi alb", "Arnavutça"),
    ("be bel", "Belarusça"),
    ("ca cat", "Katalanca"),
    ("eu eus baq", "Baskça"),
    ("gl glg", "Galiçyaca"),
    ("fil tl tgl", "Filipince"),
    ("mt mlt", "Maltaca"),
    ("ga gle", "İrlandaca"),
    ("cy cym wel", "Galce"),
    ("af afr", "Afrikaans"),
    ("sw swa", "Svahili"),
    ("kk kaz", "Kazakça"),
    ("uz uzb", "Özbekçe"),
    ("ky kir", "Kırgızca"),
    ("tk tuk", "Türkmence"),
    ("ku kur", "Kürtçe"),
    ("mn mon", "Moğolca"),
    ("ne nep", "Nepalce"),
    ("si sin", "Seylanca"),
    ("mr mar", "Marathi"),
    ("gu guj", "Gucaratça"),
    ("kn kan", "Kannadaca"),
    ("ml mal", "Malayalam"),
    ("pa pan", "Pencapça"),
    ("km khm", "Kmerce"),
    ("my mya bur", "Birmanca"),
    ("am amh", "Amharca"),
    ("la lat", "Latince"),
    ("eo epo", "Esperanto"),
    ("scc", "Sırpça"),
    ("scr", "Hırvatça"),
    ("ku kur", "Kürtçe"),
    ("is isl ice", "İzlandaca"),
    ("ga gle", "İrlandaca"),
    ("cy cym wel", "Galce"),
    ("et est", "Estonca"),
    ("lv lav", "Letonca"),
    ("lt lit", "Litvanca"),
    ("sq sqi alb", "Arnavutça"),
    ("mk mkd mac", "Makedonca"),
    ("af afr", "Afrikanca"),
    ("sw swa", "Svahili"),
];

pub fn language_label(code: &str) -> Option<&'static str> {
    let lower = code.trim().to_ascii_lowercase();
    for &(codes, label) in GROUPS {
        if codes.split_whitespace().any(|c| c == lower) {
            return Some(label);
        }
    }
    None
}

pub fn ietf_for_code(code: &str) -> String {
    let lower = code.trim().to_ascii_lowercase();
    for &(codes, _) in GROUPS {
        let mut parts = codes.split_whitespace();
        if let Some(first) = parts.next()
            && (first == lower || parts.any(|c| c == lower))
        {
            return first.to_owned();
        }
    }
    lower
}

pub fn embedded_uid(value: &str) -> u64 {
    let digest = Sha256::digest(value.as_bytes());
    let low = u32::from_be_bytes([digest[0], digest[1], digest[2], digest[3]]) as u64;
    (EMBED_PREFIX << 32) | low
}

pub fn track_uid(raw_track: &Value) -> u64 {
    raw_track
        .get("properties")
        .and_then(|p| p.get("uid"))
        .and_then(|v| {
            v.as_u64()
                .or_else(|| v.as_str().and_then(|s| s.parse::<u64>().ok()))
        })
        .unwrap_or(0)
}

pub fn is_embedded(raw_track: &Value) -> bool {
    let kind = raw_track.get("type").and_then(|v| v.as_str()).unwrap_or("");
    if kind != "subtitles" && kind != "subtitle" {
        return false;
    }
    let marked = (track_uid(raw_track) >> 32) == EMBED_PREFIX;
    let named = raw_track
        .get("properties")
        .and_then(|p| p.get("track_name"))
        .and_then(|v| v.as_str())
        == Some("MediAsist Türkçe");
    marked || named
}

pub fn stored_code(raw_track: &Value) -> String {
    let props = raw_track.get("properties");
    for field in ["language_ietf", "language"] {
        if let Some(val) = props.and_then(|p| p.get(field)).and_then(|v| v.as_str()) {
            let code = val
                .to_ascii_lowercase()
                .split('-')
                .next()
                .unwrap_or("")
                .trim()
                .to_owned();
            if !code.is_empty() && code != "und" && code != "unknown" {
                return code;
            }
        }
    }
    "und".to_owned()
}

fn norm_turkish_casefold(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for ch in s.chars() {
        match ch {
            'İ' => out.push('i'),
            'I' => out.push('i'),
            'ı' => out.push('i'),
            _ => {
                for lc in ch.to_lowercase() {
                    if lc == 'ı' {
                        out.push('i');
                    } else if lc != '\u{0307}' {
                        out.push(lc);
                    }
                }
            }
        }
    }
    out
}

fn is_word_char(ch: char) -> bool {
    ch.is_alphanumeric() || ch == '_'
}

fn contains_whole_word(haystack: &str, needle: &str) -> bool {
    if needle.is_empty() {
        return false;
    }
    for (idx, _) in haystack.match_indices(needle) {
        let before_ok = haystack[..idx]
            .chars()
            .next_back()
            .is_none_or(|c| !is_word_char(c));
        let after_idx = idx + needle.len();
        let after_ok = haystack[after_idx..]
            .chars()
            .next()
            .is_none_or(|c| !is_word_char(c));
        if before_ok && after_ok {
            return true;
        }
    }
    false
}

pub fn inferred_language(raw_track: &Value) -> Option<String> {
    let kind = raw_track.get("type").and_then(|v| v.as_str()).unwrap_or("");
    if (kind != "audio" && kind != "subtitles" && kind != "subtitle")
        || stored_code(raw_track) != "und"
    {
        return None;
    }
    let name = raw_track
        .get("properties")
        .and_then(|p| p.get("track_name"))
        .and_then(|v| v.as_str())
        .unwrap_or("");
    if name.trim().is_empty() {
        return None;
    }

    let mut names: Vec<(String, String)> = vec![
        ("english".into(), "eng".into()),
        ("turkish".into(), "tur".into()),
        ("japanese".into(), "jpn".into()),
        ("korean".into(), "kor".into()),
        ("german".into(), "deu".into()),
        ("french".into(), "fra".into()),
        ("spanish".into(), "spa".into()),
        ("italian".into(), "ita".into()),
        ("russian".into(), "rus".into()),
        ("portuguese".into(), "por".into()),
        ("arabic".into(), "ara".into()),
        ("chinese".into(), "zho".into()),
        ("hindi".into(), "hin".into()),
    ];
    for &(codes, label) in GROUPS {
        if let Some(last_code) = codes.split_whitespace().last() {
            names.push((label.to_owned(), last_code.to_owned()));
        }
        for code in codes.split_whitespace() {
            if code.len() == 3 {
                names.push((code.to_owned(), code.to_owned()));
            }
        }
    }

    let norm_name = norm_turkish_casefold(name);
    let trimmed_norm = norm_name.trim();
    let mut found_by_label: HashMap<&'static str, String> = HashMap::new();
    let mut has_prefix = false;

    for (word, code) in &names {
        let Some(label) = language_label(code) else {
            continue;
        };
        let norm_word = norm_turkish_casefold(word);
        if contains_whole_word(&norm_name, &norm_word) {
            found_by_label.insert(label, code.clone());
        }
        let pattern = format!(r"^(?:mediasist\s+)?{}", regex::escape(&norm_word));
        if let Ok(re) = Regex::new(&pattern)
            && let Some(m) = re.find(trimmed_norm)
        {
            let after = &trimmed_norm[m.end()..];
            if after.chars().next().is_none_or(|c| !is_word_char(c)) {
                has_prefix = true;
            }
        }
    }

    if found_by_label.len() == 1 && has_prefix {
        found_by_label.into_values().next()
    } else {
        None
    }
}

pub fn planning_language(raw_track: &Value) -> String {
    inferred_language(raw_track).unwrap_or_else(|| stored_code(raw_track))
}

const ENGLISH_LANGUAGE_WORDS: &[&str] = &[
    "english",
    "turkish",
    "japanese",
    "korean",
    "german",
    "french",
    "spanish",
    "italian",
    "russian",
    "portuguese",
    "arabic",
    "chinese",
    "hindi",
];

pub fn track_name_update(raw_track: &Value) -> Option<String> {
    let kind = raw_track.get("type").and_then(|v| v.as_str()).unwrap_or("");
    if kind != "audio" && kind != "subtitles" && kind != "subtitle" {
        return None;
    }
    let code = planning_language(raw_track);
    let label = language_label(&code)?;
    let old = raw_track
        .get("properties")
        .and_then(|p| p.get("track_name"))
        .and_then(|v| v.as_str())
        .unwrap_or("");

    if old == label || old == "MediAsist Türkçe" {
        return Some(String::new());
    }
    let old_lower = old.to_lowercase();
    if ENGLISH_LANGUAGE_WORDS.contains(&old_lower.as_str()) {
        let synthetic = serde_json::json!({
            "type": kind,
            "properties": { "language": "und", "track_name": old }
        });
        if let Some(inf) = inferred_language(&synthetic)
            && language_label(&inf) == Some(label)
        {
            return Some(String::new());
        }
    }
    let prefix = format!("{label} · ");
    if let Some(rest) = old.strip_prefix(&prefix) {
        return Some(rest.to_owned());
    }
    None
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct TrackMetadataChanges {
    pub names: HashMap<u64, String>,
    pub languages: HashMap<u64, String>,
    pub uids: HashMap<u64, u64>,
}

impl TrackMetadataChanges {
    pub fn is_empty(&self) -> bool {
        self.names.is_empty() && self.languages.is_empty() && self.uids.is_empty()
    }
}

pub fn metadata_changes(raw_data: &Value, filter_ids: Option<&HashSet<u64>>) -> TrackMetadataChanges {
    let mut changes = TrackMetadataChanges::default();
    let Some(tracks) = raw_data.get("tracks").and_then(|v| v.as_array()) else {
        return changes;
    };

    for t in tracks {
        let Some(id) = t.get("id").and_then(|v| v.as_u64()) else {
            continue;
        };
        if let Some(allowed) = filter_ids
            && !allowed.contains(&id)
        {
            continue;
        }
        let current_name = t
            .get("properties")
            .and_then(|p| p.get("track_name"))
            .and_then(|v| v.as_str())
            .unwrap_or("");
        if let Some(updated_name) = track_name_update(t)
            && updated_name != current_name
        {
            changes.names.insert(id, updated_name);
        }
        if let Some(code) = inferred_language(t) {
            changes.languages.insert(id, code);
        }
        let kind = t.get("type").and_then(|v| v.as_str()).unwrap_or("");
        if (kind == "subtitles" || kind == "subtitle") && current_name == "MediAsist Türkçe" {
            let seed = {
                let u = track_uid(t);
                if u > 0 { u.to_string() } else { id.to_string() }
            };
            changes.uids.insert(id, embedded_uid(&seed));
        }
    }

    changes
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn stored_code_prefers_valid_ietf_and_skips_und() {
        let track = json!({
            "type": "audio",
            "properties": { "language_ietf": "und", "language": "tur" }
        });
        assert_eq!(stored_code(&track), "tur");

        let ietf_track = json!({
            "type": "subtitles",
            "properties": { "language_ietf": "en-US", "language": "und" }
        });
        assert_eq!(stored_code(&ietf_track), "en");
    }

    #[test]
    fn infers_unambiguous_language_from_track_name_when_und() {
        let tr = json!({
            "type": "subtitles",
            "properties": { "language": "und", "track_name": "MediAsist Türkçe" }
        });
        assert_eq!(inferred_language(&tr).as_deref(), Some("tur"));

        let ambig = json!({
            "type": "subtitles",
            "properties": { "language": "und", "track_name": "Turkish / English" }
        });
        assert_eq!(inferred_language(&ambig), None);

        let unknown = json!({
            "type": "subtitles",
            "properties": { "language": "und", "track_name": "Director Commentary" }
        });
        assert_eq!(inferred_language(&unknown), None);
    }

    #[test]
    fn strips_redundant_language_track_names_and_marks_embedded_uid() {
        let data = json!({
            "tracks": [
                {
                    "id": 1,
                    "type": "audio",
                    "properties": { "language": "eng", "track_name": "İngilizce · Surround" }
                },
                {
                    "id": 2,
                    "type": "subtitles",
                    "properties": { "language": "und", "track_name": "MediAsist Türkçe", "uid": 77 }
                }
            ]
        });
        let changes = metadata_changes(&data, None);
        assert_eq!(changes.names.get(&1).map(String::as_str), Some("Surround"));
        assert_eq!(changes.names.get(&2).map(String::as_str), Some(""));
        assert_eq!(changes.languages.get(&2).map(String::as_str), Some("tur"));
        let uid = *changes.uids.get(&2).expect("embedded uid");
        assert_eq!(uid >> 32, EMBED_PREFIX);
    }
}
