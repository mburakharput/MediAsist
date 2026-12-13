use super::{
    audio_names::{ietf_for_code, is_embedded, planning_language, stored_code, track_uid},
    inspection::{MediaReport, MediaTrack, inspect_mkvmerge},
};
use regex::Regex;
use serde_json::Value;
use std::{
    collections::{HashMap, HashSet},
    path::Path,
    sync::atomic::AtomicBool,
};

pub const KEEP_LANGUAGES: &[&str] = &["tr", "tur", "en", "eng"];
pub const UNKNOWN_LANGUAGES: &[&str] = &["", "und", "unknown", "mul", "zxx"];

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SubtitlePlan {
    pub kept: Vec<MediaTrack>,
    pub removed: Vec<MediaTrack>,
    pub unclear: Vec<MediaTrack>,
    pub default_id: Option<u64>,
}

pub fn is_sdh(track: &MediaTrack, raw_track: Option<&Value>) -> bool {
    if let Some(raw) = raw_track {
        let props = raw.get("properties");
        if props
            .and_then(|p| p.get("hearing_impaired"))
            .and_then(|v| v.as_bool())
            .unwrap_or(false)
            || props
                .and_then(|p| p.get("text_descriptions"))
                .and_then(|v| v.as_bool())
                .unwrap_or(false)
        {
            return true;
        }
    }
    let name_str = raw_track
        .and_then(|r| r.get("properties"))
        .and_then(|p| p.get("track_name"))
        .and_then(|v| v.as_str())
        .or(track.name.as_deref());
    if let Some(name) = name_str {
        let pattern =
            Regex::new(r"(?i)(?:\bSDH\b|\bCC\b|closed[\s._-]*captions?|hearing[\s._-]*impaired)")
                .expect("valid static regex");
        if pattern.is_match(name) {
            return true;
        }
    }
    false
}

fn effective_planning_language(track: &MediaTrack, raw_track: Option<&Value>) -> String {
    if let Some(raw) = raw_track {
        return planning_language(raw);
    }
    track
        .language
        .as_deref()
        .unwrap_or("")
        .trim()
        .to_ascii_lowercase()
}

pub fn plan_subtitles(report: &MediaReport) -> SubtitlePlan {
    let raw_tracks = report.raw.get("tracks").and_then(|t| t.as_array());
    let mut kept = Vec::new();
    let mut removed = Vec::new();
    let mut unclear = Vec::new();
    let mut default_id = None;

    for track in &report.tracks {
        if track.kind != "subtitles" && track.kind != "subtitle" {
            continue;
        }
        let raw_track = raw_tracks.and_then(|arr| {
            arr.iter()
                .find(|t| t.get("id").and_then(|id| id.as_u64()) == Some(track.id))
        });
        let lang = effective_planning_language(track, raw_track);

        if UNKNOWN_LANGUAGES.contains(&lang.as_str()) {
            unclear.push(track.clone());
        } else if KEEP_LANGUAGES.contains(&lang.as_str()) && !is_sdh(track, raw_track) {
            if default_id.is_none() && (lang == "tr" || lang == "tur") {
                default_id = Some(track.id);
            }
            kept.push(track.clone());
        } else {
            removed.push(track.clone());
        }
    }

    SubtitlePlan {
        kept,
        removed,
        unclear,
        default_id,
    }
}

pub fn track_signature(raw: &Value) -> Vec<(String, Option<String>)> {
    track_signature_filtered(raw, None)
}

pub fn track_signature_filtered(
    raw: &Value,
    audio_kept_ids: Option<&HashSet<u64>>,
) -> Vec<(String, Option<String>)> {
    let mut sig = Vec::new();
    if let Some(tracks) = raw.get("tracks").and_then(|t| t.as_array()) {
        for t in tracks {
            let kind = t.get("type").and_then(|v| v.as_str()).unwrap_or("").to_owned();
            if kind == "subtitles" || kind == "subtitle" {
                continue;
            }
            if kind == "audio"
                && let Some(allowed) = audio_kept_ids
            {
                let id = t.get("id").and_then(|v| v.as_u64()).unwrap_or(u64::MAX);
                if !allowed.contains(&id) {
                    continue;
                }
            }
            let codec = t.get("codec").and_then(|v| v.as_str()).map(|s| s.to_owned());
            sig.push((kind, codec));
        }
    }
    sig.sort();
    sig
}

pub fn source_signature(raw: &Value) -> String {
    let normalized = serde_json::json!({
        "attachments": raw.get("attachments").cloned().unwrap_or_else(|| serde_json::json!([])),
        "chapters": raw.get("chapters").cloned().unwrap_or_else(|| serde_json::json!([])),
        "container": raw.get("container").cloned().unwrap_or_else(|| serde_json::json!({})),
        "tracks": raw.get("tracks").cloned().unwrap_or_else(|| serde_json::json!([])),
    });
    serde_json::to_string(&normalized).unwrap_or_default()
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ExpectedDefaultSubtitle {
    None,
    TrackId(u64),
    AnySingleTurkish,
    AnySingleLanguage(String),
}

#[derive(Debug)]
pub enum VerifyError {
    OutputMissingOrEmpty,
    NotMatroska,
    TrackSignatureMismatch,
    AudioMismatch,
    SubtitleMismatch(String),
    DefaultSubtitleMismatch,
    EmbeddedUidMismatch,
    AttachmentsMismatch,
    ChaptersMismatch,
    Inspect(super::inspection::InspectionError),
}

#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
struct ExpectedSubTuple {
    language: String,
    codec: String,
    name: String,
}

#[allow(clippy::too_many_arguments)]
pub fn verify_remux(
    tool_dir: &Path,
    source_data: &Value,
    output_root: &Path,
    output_relative: &str,
    expected_kept_subtitles: &[MediaTrack],
    expected_default_id: Option<u64>,
    audio_kept_ids: Option<&[u64]>,
    audio_names: Option<&HashMap<u64, String>>,
    cancel: &AtomicBool,
) -> Result<MediaReport, VerifyError> {
    let default_rule = match expected_default_id {
        Some(id) => ExpectedDefaultSubtitle::TrackId(id),
        None => ExpectedDefaultSubtitle::None,
    };
    verify_remux_detailed(
        tool_dir,
        source_data,
        output_root,
        output_relative,
        expected_kept_subtitles,
        default_rule,
        &[],
        audio_kept_ids,
        audio_names,
        cancel,
    )
}

#[allow(clippy::too_many_arguments)]
pub fn verify_remux_detailed(
    tool_dir: &Path,
    source_data: &Value,
    output_root: &Path,
    output_relative: &str,
    expected_kept_subtitles: &[MediaTrack],
    expected_default: ExpectedDefaultSubtitle,
    expected_embedded_uids: &[u64],
    audio_kept_ids: Option<&[u64]>,
    audio_names: Option<&HashMap<u64, String>>,
    cancel: &AtomicBool,
) -> Result<MediaReport, VerifyError> {
    let output_file = output_root.join(output_relative);
    let meta = std::fs::metadata(&output_file).map_err(|_| VerifyError::OutputMissingOrEmpty)?;
    if meta.len() == 0 {
        return Err(VerifyError::OutputMissingOrEmpty);
    }

    let result = inspect_mkvmerge(tool_dir, output_root, output_relative, cancel)
        .map_err(VerifyError::Inspect)?;

    if result
        .raw
        .get("container")
        .and_then(|c| c.get("type"))
        .and_then(|v| v.as_str())
        != Some("Matroska")
    {
        return Err(VerifyError::NotMatroska);
    }

    let audio_filter_set: Option<HashSet<u64>> =
        audio_kept_ids.map(|ids| ids.iter().copied().collect());
    let source_sig = track_signature_filtered(source_data, audio_filter_set.as_ref());
    let output_sig = track_signature(&result.raw);
    if source_sig != output_sig {
        return Err(VerifyError::TrackSignatureMismatch);
    }

    if audio_kept_ids.is_some() || audio_names.is_some() {
        let src_tracks = source_data
            .get("tracks")
            .and_then(|t| t.as_array())
            .cloned()
            .unwrap_or_default();
        let mut expected_audio = Vec::new();
        for t in &src_tracks {
            if t.get("type").and_then(|v| v.as_str()) != Some("audio") {
                continue;
            }
            let id = t.get("id").and_then(|v| v.as_u64()).unwrap_or(u64::MAX);
            if let Some(ref allowed) = audio_filter_set
                && !allowed.contains(&id)
            {
                continue;
            }
            let lang = stored_code(t);
            let codec = t
                .get("codec")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_owned();
            let channels = t
                .get("properties")
                .and_then(|p| p.get("audio_channels"))
                .and_then(|v| v.as_u64())
                .unwrap_or(0);
            let name = audio_names
                .and_then(|m| m.get(&id).cloned())
                .unwrap_or_else(|| {
                    t.get("properties")
                        .and_then(|p| p.get("track_name"))
                        .and_then(|v| v.as_str())
                        .unwrap_or("")
                        .to_owned()
                });
            expected_audio.push((lang, codec, channels, name));
        }
        expected_audio.sort();

        let out_tracks = result
            .raw
            .get("tracks")
            .and_then(|t| t.as_array())
            .cloned()
            .unwrap_or_default();
        let mut actual_audio = Vec::new();
        for t in &out_tracks {
            if t.get("type").and_then(|v| v.as_str()) != Some("audio") {
                continue;
            }
            let lang = stored_code(t);
            let codec = t
                .get("codec")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_owned();
            let channels = t
                .get("properties")
                .and_then(|p| p.get("audio_channels"))
                .and_then(|v| v.as_u64())
                .unwrap_or(0);
            let name = t
                .get("properties")
                .and_then(|p| p.get("track_name"))
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_owned();
            actual_audio.push((lang, codec, channels, name));
        }
        actual_audio.sort();

        if expected_audio != actual_audio {
            return Err(VerifyError::AudioMismatch);
        }
    }

    let out_raw_subs: Vec<&Value> = result
        .raw
        .get("tracks")
        .and_then(|t| t.as_array())
        .map(|arr| {
            arr.iter()
                .filter(|t| {
                    matches!(
                        t.get("type").and_then(|v| v.as_str()),
                        Some("subtitles" | "subtitle")
                    )
                })
                .collect()
        })
        .unwrap_or_default();

    if out_raw_subs.len() != expected_kept_subtitles.len() {
        return Err(VerifyError::SubtitleMismatch(
            "Altyazı sayısı uyuşmuyor.".into(),
        ));
    }

    let normalize_lang = |l: Option<&str>| {
        let s = l.unwrap_or("").trim().to_ascii_lowercase();
        let first = s.split('-').next().unwrap_or("");
        if first.is_empty() || first == "und" || first == "unknown" {
            "und".to_owned()
        } else {
            ietf_for_code(first)
        }
    };

    let mut exp_tuples: Vec<ExpectedSubTuple> = expected_kept_subtitles
        .iter()
        .map(|t| ExpectedSubTuple {
            language: normalize_lang(t.language.as_deref()),
            codec: t.codec.clone().unwrap_or_default(),
            name: t.name.clone().unwrap_or_default(),
        })
        .collect();
    exp_tuples.sort();

    let mut act_tuples: Vec<ExpectedSubTuple> = out_raw_subs
        .iter()
        .map(|t| ExpectedSubTuple {
            language: ietf_for_code(&stored_code(t)),
            codec: t
                .get("codec")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_owned(),
            name: t
                .get("properties")
                .and_then(|p| p.get("track_name"))
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_owned(),
        })
        .collect();
    act_tuples.sort();

    if exp_tuples != act_tuples {
        return Err(VerifyError::SubtitleMismatch(
            "Altyazı etiketleri, dilleri veya kodekleri doğrulanamadı.".into(),
        ));
    }

    if !expected_embedded_uids.is_empty() {
        let mut exp_uids = expected_embedded_uids.to_vec();
        exp_uids.sort_unstable();
        let mut act_uids: Vec<u64> = out_raw_subs
            .iter()
            .filter(|t| is_embedded(t))
            .map(|t| track_uid(t))
            .collect();
        act_uids.sort_unstable();
        if exp_uids != act_uids {
            return Err(VerifyError::EmbeddedUidMismatch);
        }
    }

    let defaults: Vec<&&Value> = out_raw_subs
        .iter()
        .filter(|t| {
            t.get("properties")
                .and_then(|p| p.get("default_track"))
                .and_then(|v| v.as_bool())
                .unwrap_or(false)
        })
        .collect();

    match expected_default {
        ExpectedDefaultSubtitle::None => {
            if !defaults.is_empty() {
                return Err(VerifyError::DefaultSubtitleMismatch);
            }
        }
        ExpectedDefaultSubtitle::TrackId(_) => {
            if defaults.len() != 1 {
                return Err(VerifyError::DefaultSubtitleMismatch);
            }
        }
        ExpectedDefaultSubtitle::AnySingleTurkish => {
            if defaults.len() != 1 {
                return Err(VerifyError::DefaultSubtitleMismatch);
            }
            let lang = stored_code(defaults[0]);
            if lang != "tr" && lang != "tur" {
                return Err(VerifyError::DefaultSubtitleMismatch);
            }
        }
        ExpectedDefaultSubtitle::AnySingleLanguage(expected_lang) => {
            if defaults.len() != 1 {
                return Err(VerifyError::DefaultSubtitleMismatch);
            }
            let lang = stored_code(defaults[0]);
            let norm = expected_lang.trim().to_ascii_lowercase();
            let norm_ietf = super::audio_names::ietf_for_code(&norm);
            if !norm.is_empty() && norm != "und" && lang != norm && lang != norm_ietf {
                return Err(VerifyError::DefaultSubtitleMismatch);
            }
        }
    }

    let src_attach_count = source_data
        .get("attachments")
        .and_then(|a| a.as_array())
        .map_or(0, |a| a.len());
    let out_attach_count = result
        .raw
        .get("attachments")
        .and_then(|a| a.as_array())
        .map_or(0, |a| a.len());
    if src_attach_count != out_attach_count {
        return Err(VerifyError::AttachmentsMismatch);
    }

    let empty_arr = serde_json::json!([]);
    let src_chapters = source_data.get("chapters").unwrap_or(&empty_arr);
    let out_chapters = result.raw.get("chapters").unwrap_or(&empty_arr);
    if src_chapters != out_chapters {
        return Err(VerifyError::ChaptersMismatch);
    }

    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn plans_subtitles_following_legacy_rules_including_inferred_language() {
        let tr_sub = MediaTrack {
            id: 1,
            kind: "subtitles".into(),
            codec: Some("SubRip/SRT".into()),
            language: Some("tur".into()),
            name: Some("Türkçe".into()),
            is_default: false,
            channels: None,
        };
        let sdh_sub = MediaTrack {
            id: 2,
            kind: "subtitles".into(),
            codec: Some("SubRip/SRT".into()),
            language: Some("tur".into()),
            name: Some("Türkçe [SDH]".into()),
            is_default: false,
            channels: None,
        };
        let en_inferred_sub = MediaTrack {
            id: 3,
            kind: "subtitles".into(),
            codec: Some("SubRip/SRT".into()),
            language: Some("und".into()),
            name: Some("English".into()),
            is_default: false,
            channels: None,
        };
        let fr_sub = MediaTrack {
            id: 4,
            kind: "subtitles".into(),
            codec: Some("SubRip/SRT".into()),
            language: Some("fra".into()),
            name: Some("Français".into()),
            is_default: false,
            channels: None,
        };
        let und_sub = MediaTrack {
            id: 5,
            kind: "subtitles".into(),
            codec: Some("SubRip/SRT".into()),
            language: Some("und".into()),
            name: None,
            is_default: false,
            channels: None,
        };
        let video = MediaTrack {
            id: 0,
            kind: "video".into(),
            codec: Some("AVC".into()),
            language: None,
            name: None,
            is_default: true,
            channels: None,
        };

        let report = MediaReport {
            tracks: vec![
                video,
                tr_sub,
                sdh_sub,
                en_inferred_sub,
                fr_sub,
                und_sub,
            ],
            raw: serde_json::json!({
                "tracks": [
                    {"id": 0, "type": "video", "codec": "AVC"},
                    {"id": 1, "type": "subtitles", "codec": "SubRip/SRT", "properties": {"language": "tur", "track_name": "Türkçe"}},
                    {"id": 2, "type": "subtitles", "codec": "SubRip/SRT", "properties": {"language": "tur", "track_name": "Türkçe [SDH]", "hearing_impaired": true}},
                    {"id": 3, "type": "subtitles", "codec": "SubRip/SRT", "properties": {"language": "und", "track_name": "English"}},
                    {"id": 4, "type": "subtitles", "codec": "SubRip/SRT", "properties": {"language": "fra", "track_name": "Français"}},
                    {"id": 5, "type": "subtitles", "codec": "SubRip/SRT", "properties": {"language": "und"}},
                ]
            }),
        };

        let plan = plan_subtitles(&report);
        assert_eq!(plan.kept.len(), 2);
        assert_eq!(plan.kept[0].id, 1);
        assert_eq!(plan.kept[1].id, 3);
        assert_eq!(plan.default_id, Some(1));
        assert_eq!(plan.removed.len(), 2);
        assert_eq!(plan.removed[0].id, 2);
        assert_eq!(plan.removed[1].id, 4);
        assert_eq!(plan.unclear.len(), 1);
        assert_eq!(plan.unclear[0].id, 5);
    }
}
