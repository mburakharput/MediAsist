/// Episode pairing, archive subtitle audit, and read-only season subtitle audit.
///
/// Mirrors: `AltyaziEsleme.py` and `SezonAltyaziDenetimi.py`.
use super::{
    compare::{
        compare_subtitles, find_missing_translation_candidates, quality_findings,
    },
    model::{Cue, read_srt},
};
use crate::naming::{NamingKind, filename_metadata};
use regex::Regex;
use std::{
    collections::{BTreeMap, HashMap, HashSet},
    fs,
    path::{Path, PathBuf},
    sync::atomic::{AtomicBool, Ordering},
};

pub const VIDEO_EXTENSIONS: &[&str] = &[".mkv", ".mp4", ".avi", ".m4v", ".ts", ".wmv", ".mov", ".webm"];
pub const SUB_EXTENSIONS: &[&str] = &[".srt", ".ass", ".ssa", ".vtt", ".sub", ".idx"];
pub const SUFFIX_TAGS: &[&str] = &[
    "tr", "tur", "turkish", "en", "eng", "english", "de", "deu", "ger", "fr", "fra", "fre",
    "es", "spa", "it", "ita", "ar", "ara", "ru", "rus", "pt", "por", "ja", "jpn", "ko", "kor",
    "zh", "chi", "zho", "forced", "sdh", "cc", "hi", "default",
];

pub const SEASON_SCHEMA: &str = "mediasist.season-audit.v1";
const LANG_TR: &[&str] = &["tr", "tur", "turkish"];
const LANG_SOURCE: &[&str] = &[
    "en", "eng", "english", "de", "deu", "ger", "fr", "fra", "fre", "es", "spa", "it", "ita",
    "ar", "ara", "ru", "rus", "pt", "por", "ja", "jpn", "ko", "kor", "zh", "chi", "zho",
];
const MAX_SRT_SIZE: u64 = 12 * 1024 * 1024;
pub const MAX_SEASON_FILES: usize = 100_000;
pub const MAX_SEASON_DIRECTORIES: usize = 50_000;

fn is_word_char(ch: char) -> bool {
    ch.is_alphanumeric() || ch == '_'
}

fn normalize_1x02_stem(stem: &str) -> String {
    let re = Regex::new(r"(?i)(\d{1,2})x(\d{1,3})").expect("valid static regex");
    let mut out = String::with_capacity(stem.len() + 4);
    let mut last = 0usize;
    for caps in re.captures_iter(stem) {
        let full = caps.get(0).unwrap();
        let before_ok = stem[..full.start()]
            .chars()
            .next_back()
            .is_none_or(|c| !is_word_char(c));
        let after_ok = stem[full.end()..]
            .chars()
            .next()
            .is_none_or(|c| !c.is_numeric());
        if before_ok && after_ok {
            out.push_str(&stem[last..full.start()]);
            let s: u32 = caps[1].parse().unwrap_or(0);
            let e: u32 = caps[2].parse().unwrap_or(0);
            out.push_str(&format!("S{s:02}E{e:02}"));
            last = full.end();
        }
    }
    out.push_str(&stem[last..]);
    out
}

/// Mirrors `AltyaziEsleme.py::episode()`.
pub fn episode_tuple(path: &Path) -> Option<(i32, i32, i32)> {
    let stem = path.file_stem()?.to_str()?;
    let norm = normalize_1x02_stem(stem);
    let fake_path = PathBuf::from(format!("{norm}.srt"));
    let data = filename_metadata(&fake_path, NamingKind::Dizi).ok()?;
    let num_str = data.get("number")?;
    if num_str.is_empty() {
        return None;
    }
    let season: i32 = data.get("season")?.parse().ok()?;
    let number: i32 = num_str.parse().ok()?;
    let last_str = data
        .get("number_last")
        .filter(|s| !s.is_empty())
        .unwrap_or(num_str);
    let number_last: i32 = last_str.parse().ok()?;
    Some((season, number, number_last))
}

/// Mirrors `AltyaziEsleme.py::title()`.
pub fn normalized_series_title(path: &Path) -> String {
    let Some(stem) = path.file_stem().and_then(|s| s.to_str()) else {
        return String::new();
    };
    let norm = normalize_1x02_stem(stem);
    let fake_path = PathBuf::from(format!("{norm}.srt"));
    let Ok(data) = filename_metadata(&fake_path, NamingKind::Dizi) else {
        return String::new();
    };
    let Some(raw_title) = data.get("title") else {
        return String::new();
    };
    let mut folded = String::with_capacity(raw_title.len());
    for ch in raw_title.chars() {
        for lc in ch.to_lowercase() {
            if is_word_char(lc) {
                folded.push(lc);
            }
        }
    }
    folded
}

/// Mirrors `AltyaziEsleme.py::suffix_tags()`.
pub fn suffix_tags(path: &Path) -> String {
    let Some(stem) = path.file_stem().and_then(|s| s.to_str()) else {
        return String::new();
    };
    let split_re = Regex::new(r"[. _-]+").expect("valid static regex");
    let mut parts: Vec<&str> = split_re.split(stem).collect();
    let mut out: Vec<&str> = Vec::new();
    while let Some(&last) = parts.last() {
        let lower = last.to_lowercase();
        if SUFFIX_TAGS.contains(&lower.as_str()) {
            out.insert(0, parts.pop().unwrap());
        } else {
            break;
        }
    }
    let mut res = String::new();
    for s in out {
        res.push('.');
        res.push_str(s);
    }
    res
}

/// Mirrors `AltyaziEsleme.py::selected_suffix()`.
pub fn selected_suffix(path: &Path, language: bool, forced: bool, sdh: bool) -> String {
    let tags = suffix_tags(path);
    if tags.is_empty() {
        return String::new();
    }
    let mut out = String::new();
    for part in tags.split('.').skip(1) {
        let key = part.to_lowercase();
        let keep = if key == "forced" {
            forced
        } else if matches!(key.as_str(), "sdh" | "cc" | "hi") {
            sdh
        } else {
            language
        };
        if keep {
            out.push('.');
            out.push_str(part);
        }
    }
    out
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct PairingRow {
    pub source: String,
    pub video: Option<String>,
    pub target: Option<String>,
    pub state: String,
    pub jobs: Vec<(String, String)>,
    pub blocked: bool,
}

fn path_key_casefold(path: &Path) -> String {
    fs::canonicalize(path)
        .unwrap_or_else(|_| path.to_path_buf())
        .to_string_lossy()
        .to_lowercase()
}

fn validate_jobs(jobs: &[(PathBuf, PathBuf)]) -> Vec<String> {
    let mut counts: HashMap<String, usize> = HashMap::new();
    for (_, t) in jobs {
        *counts.entry(path_key_casefold(t)).or_insert(0) += 1;
    }
    let mut errors = Vec::new();
    for (source, target) in jobs {
        if !source.is_file() {
            errors.push(format!("Kaynak bulunamadı: {}", source.display()));
        }
        if counts.get(&path_key_casefold(target)).copied().unwrap_or(0) > 1 {
            errors.push(format!("Aynı hedef birden fazla seçildi: {}", target.display()));
        }
        if target.exists() && source != target {
            errors.push(format!("Hedef mevcut: {}", target.display()));
        }
        let mut parent = target.parent().unwrap_or_else(|| Path::new("."));
        while !parent.exists() {
            let Some(next) = parent.parent() else {
                break;
            };
            if next == parent {
                break;
            }
            parent = next;
        }
        if !parent.is_dir()
            && let Some(tp) = target.parent()
        {
            errors.push(format!("Hedef klasör yolu engelli: {}", tp.display()));
        }
        let resolved_len = fs::canonicalize(target)
            .unwrap_or_else(|_| target.clone())
            .to_string_lossy()
            .chars()
            .count();
        if resolved_len > 250 {
            errors.push(format!("Windows için yol çok uzun: {}", target.display()));
        }
    }
    errors
}

/// Mirrors `AltyaziEsleme.py::plan()`.
#[allow(clippy::too_many_arguments)]
pub fn plan_subtitle_pairing(
    videos: &[PathBuf],
    subtitles: &[PathBuf],
    manual: Option<&HashMap<String, String>>,
    preserve: bool,
    rename_video: bool,
    preserve_forced: Option<bool>,
    preserve_sdh: Option<bool>,
) -> Vec<PairingRow> {
    let forced = preserve_forced.unwrap_or(preserve);
    let sdh = preserve_sdh.unwrap_or(preserve);

    struct InternalRow {
        source: PathBuf,
        video: Option<PathBuf>,
        target: Option<PathBuf>,
        state: String,
        jobs: Vec<(PathBuf, PathBuf)>,
        blocked: bool,
    }

    let mut rows: Vec<InternalRow> = Vec::with_capacity(subtitles.len());

    for sub in subtitles {
        let sub_str = sub.to_string_lossy().into_owned();
        let chosen = manual.and_then(|m| m.get(&sub_str));
        let (candidates, reason): (Vec<PathBuf>, &str) = if let Some(chosen_str) = chosen {
            let c = videos
                .iter()
                .filter(|v| v.to_string_lossy() == chosen_str.as_str())
                .cloned()
                .collect();
            (c, "Elle eşleştirildi")
        } else {
            let sub_stem = sub.file_stem().and_then(|s| s.to_str()).unwrap_or("");
            let sub_stem_fold = sub_stem.to_lowercase();
            let sub_tags = suffix_tags(sub);

            let exact: Vec<PathBuf> = videos
                .iter()
                .filter(|v| {
                    let v_stem = v.file_stem().and_then(|s| s.to_str()).unwrap_or("");
                    let with_tags = format!("{v_stem}{sub_tags}").to_lowercase();
                    sub_stem_fold == with_tags || sub_stem_fold == v_stem.to_lowercase()
                })
                .cloned()
                .collect();

            if !exact.is_empty() {
                (exact, "Bölüm eşleşti")
            } else {
                let ep = episode_tuple(sub);
                let mut ep_cands: Vec<PathBuf> = videos
                    .iter()
                    .filter(|v| ep.is_some() && episode_tuple(v) == ep)
                    .cloned()
                    .collect();
                let sub_t = normalized_series_title(sub);
                let same: Vec<PathBuf> = ep_cands
                    .iter()
                    .filter(|v| normalized_series_title(v) == sub_t)
                    .cloned()
                    .collect();
                if !same.is_empty() {
                    ep_cands = same;
                } else if !sub_t.is_empty() {
                    ep_cands.clear();
                }
                (ep_cands, "Bölüm eşleşti")
            }
        };

        let mut video = (candidates.len() == 1).then(|| candidates[0].clone());
        let sub_ext = sub
            .extension()
            .and_then(|e| e.to_str())
            .map(|e| format!(".{e}"))
            .unwrap_or_default();
        let mut target = video.as_ref().map(|v| {
            let v_stem = v.file_stem().and_then(|s| s.to_str()).unwrap_or("");
            let sel = selected_suffix(sub, preserve, forced, sdh);
            v.with_file_name(format!("{v_stem}{sel}{sub_ext}"))
        });
        let mut state = if video.is_some() {
            reason.to_owned()
        } else if !candidates.is_empty() {
            "Birden fazla aday: elle seçin".to_owned()
        } else {
            "Eşleşme yok: elle seçin".to_owned()
        };

        if let Some(ref v) = video
            && chosen.is_none()
            && let Some(sub_ep) = episode_tuple(sub)
            && episode_tuple(v) != Some(sub_ep)
        {
            video = None;
            target = None;
            state = "Bölüm bilgisi farklı".to_owned();
        }

        let mut jobs = Vec::new();
        if let Some(ref v) = video {
            if rename_video {
                let sub_stem = sub.file_stem().and_then(|s| s.to_str()).unwrap_or("");
                let tags = suffix_tags(sub);
                let base_stem = if !tags.is_empty() && sub_stem.len() >= tags.len() {
                    &sub_stem[..sub_stem.len() - tags.len()]
                } else {
                    sub_stem
                };
                let v_ext = v
                    .extension()
                    .and_then(|e| e.to_str())
                    .map(|e| format!(".{e}"))
                    .unwrap_or_default();
                let new_v_target = v.with_file_name(format!("{base_stem}{v_ext}"));
                let sub_name = sub.file_name().unwrap_or_default();
                let sub_dest = v.parent().unwrap_or_else(|| Path::new(".")).join(sub_name);
                target = Some(new_v_target.clone());
                jobs.push((v.clone(), new_v_target));
                jobs.push((sub.clone(), sub_dest));
            } else if let Some(ref tgt) = target {
                jobs.push((sub.clone(), tgt.clone()));
            }
        }

        rows.push(InternalRow {
            source: sub.clone(),
            video,
            target,
            state,
            jobs,
            blocked: false,
        });
    }

    let mut target_counts: HashMap<String, usize> = HashMap::new();
    let mut video_counts: HashMap<String, usize> = HashMap::new();
    for r in &rows {
        for (_, t) in &r.jobs {
            *target_counts.entry(path_key_casefold(t)).or_insert(0) += 1;
        }
        if let Some(ref v) = r.video {
            *video_counts.entry(path_key_casefold(v)).or_insert(0) += 1;
        }
    }

    for r in &mut rows {
        if r.target.is_some() {
            let mut errors = validate_jobs(&r.jobs);
            if r.jobs
                .iter()
                .any(|(_, t)| target_counts.get(&path_key_casefold(t)).copied().unwrap_or(0) > 1)
            {
                errors.push("Aynı hedefe birden fazla dosya".to_owned());
            }
            if rename_video
                && let Some(ref v) = r.video
                && video_counts.get(&path_key_casefold(v)).copied().unwrap_or(0) > 1
            {
                errors.push(
                    "Bir video için birden fazla altyazı seçildi; elle tek eş seçin".to_owned(),
                );
            }
            if let Some(first_err) = errors.first() {
                r.state = format!("Çakışma: {first_err}");
                r.blocked = true;
            } else if r.jobs.iter().all(|(s, t)| s == t) {
                r.state = "Zaten aynı".to_owned();
            }
        }
    }

    rows.into_iter()
        .map(|r| PairingRow {
            source: r.source.to_string_lossy().into_owned(),
            video: r.video.map(|p| p.to_string_lossy().into_owned()),
            target: r.target.map(|p| p.to_string_lossy().into_owned()),
            state: r.state,
            jobs: r
                .jobs
                .into_iter()
                .map(|(s, t)| {
                    (
                        s.to_string_lossy().into_owned(),
                        t.to_string_lossy().into_owned(),
                    )
                })
                .collect(),
            blocked: r.blocked,
        })
        .collect()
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

fn has_ext_in(path: &Path, allowed: &[&str]) -> bool {
    path.extension()
        .and_then(|e| e.to_str())
        .is_some_and(|e| {
            let dot = format!(".{}", e.to_ascii_lowercase());
            allowed.contains(&dot.as_str())
        })
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ArchiveAuditFinding {
    pub category: String,
    pub path: String,
    pub detail: String,
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ArchiveSubtitleAudit {
    pub findings: Vec<ArchiveAuditFinding>,
    pub video_count: usize,
    pub subtitle_count: usize,
    pub cancelled: bool,
}

/// Mirrors `AltyaziEsleme.py::audit_archive()`.
pub fn audit_subtitle_archive(folder: &Path, cancel: &AtomicBool) -> Result<ArchiveSubtitleAudit, String> {
    if is_symlink_or_reparse(folder) || !folder.is_dir() {
        return Err("Arşiv kökü geçerli bir klasör olmalı.".to_owned());
    }
    let root = fs::canonicalize(folder).unwrap_or_else(|_| folder.to_path_buf());
    let mut videos = Vec::new();
    let mut subtitles = Vec::new();

    let mut stack = vec![root];
    while let Some(dir) = stack.pop() {
        if cancel.load(Ordering::Relaxed) {
            break;
        }
        let Ok(entries) = fs::read_dir(&dir) else {
            continue;
        };
        let mut child_dirs = Vec::new();
        for entry in entries.flatten() {
            if cancel.load(Ordering::Relaxed) {
                break;
            }
            let p = entry.path();
            if is_symlink_or_reparse(&p) {
                continue;
            }
            if p.is_dir() {
                child_dirs.push(p);
            } else if p.is_file() {
                if has_ext_in(&p, VIDEO_EXTENSIONS) {
                    videos.push(p);
                } else if has_ext_in(&p, SUB_EXTENSIONS) {
                    subtitles.push(p);
                }
            }
        }
        child_dirs.sort_by_key(|p| p.to_string_lossy().to_lowercase());
        for d in child_dirs.into_iter().rev() {
            stack.push(d);
        }
    }

    videos.sort_by_key(|p| p.to_string_lossy().to_lowercase());
    subtitles.sort_by_key(|p| p.to_string_lossy().to_lowercase());

    let mut by_stem: HashMap<String, Vec<PathBuf>> = HashMap::new();
    let mut by_episode: HashMap<(i32, i32, i32), Vec<PathBuf>> = HashMap::new();
    let mut video_titles: HashMap<PathBuf, String> = HashMap::new();

    for v in &videos {
        let stem = v
            .file_stem()
            .and_then(|s| s.to_str())
            .unwrap_or("")
            .to_lowercase();
        by_stem.entry(stem).or_default().push(v.clone());
        if let Some(ep) = episode_tuple(v) {
            by_episode.entry(ep).or_default().push(v.clone());
        }
        video_titles.insert(v.clone(), normalized_series_title(v));
    }

    let mut findings = Vec::new();
    let mut matched_videos: HashSet<PathBuf> = HashSet::new();
    let mut matched_subtitles: HashSet<PathBuf> = HashSet::new();
    let mut ambiguous: Vec<(PathBuf, Vec<PathBuf>)> = Vec::new();

    for sub in &subtitles {
        if cancel.load(Ordering::Relaxed) {
            break;
        }
        let stem = sub.file_stem().and_then(|s| s.to_str()).unwrap_or("");
        let tags = suffix_tags(sub);
        let base = if !tags.is_empty() && stem.len() >= tags.len() {
            &stem[..stem.len() - tags.len()]
        } else {
            stem
        };
        let mut candidates = by_stem.get(&base.to_lowercase()).cloned().unwrap_or_default();
        if candidates.is_empty() {
            candidates = episode_tuple(sub)
                .and_then(|ep| by_episode.get(&ep).cloned())
                .unwrap_or_default();
            let sub_title = normalized_series_title(sub);
            if !sub_title.is_empty() {
                candidates.retain(|v| video_titles.get(v) == Some(&sub_title));
            }
        }
        if candidates.len() == 1 {
            matched_videos.insert(candidates[0].clone());
            matched_subtitles.insert(sub.clone());
        } else if !candidates.is_empty() {
            ambiguous.push((sub.clone(), candidates));
        }
    }

    for v in &videos {
        if cancel.load(Ordering::Relaxed) {
            break;
        }
        if !matched_videos.contains(v) {
            findings.push(ArchiveAuditFinding {
                category: "Altyazı eksik".to_owned(),
                path: v.to_string_lossy().into_owned(),
                detail: "Bu video için güvenilir bir eş altyazı bulunamadı.".to_owned(),
            });
        }
    }

    for sub in &subtitles {
        if cancel.load(Ordering::Relaxed) {
            break;
        }
        if matched_subtitles.contains(sub) {
            continue;
        }
        if let Some((_, cands)) = ambiguous.iter().find(|(s, _)| s == sub) {
            let related: Vec<String> = cands
                .iter()
                .filter_map(|p| p.file_name().and_then(|n| n.to_str()).map(str::to_owned))
                .collect();
            findings.push(ArchiveAuditFinding {
                category: "Belirsiz eşleşme".to_owned(),
                path: sub.to_string_lossy().into_owned(),
                detail: format!("Olası videolar: {}", related.join(", ")),
            });
        } else {
            findings.push(ArchiveAuditFinding {
                category: "Eşleşmeyen altyazı".to_owned(),
                path: sub.to_string_lossy().into_owned(),
                detail: "Bu altyazı için güvenilir bir video bulunamadı.".to_owned(),
            });
        }
    }

    type EpisodeIdentityKey = (String, (i32, i32, i32));
    let mut identities: BTreeMap<EpisodeIdentityKey, Vec<PathBuf>> = BTreeMap::new();
    for v in &videos {
        if let Some(ep) = episode_tuple(v) {
            identities
                .entry((normalized_series_title(v), ep))
                .or_default()
                .push(v.clone());
        }
    }
    for ((_, ep), eps) in identities {
        if eps.len() > 1 {
            let names: Vec<String> = eps
                .iter()
                .filter_map(|p| p.file_name().and_then(|n| n.to_str()).map(str::to_owned))
                .collect();
            findings.push(ArchiveAuditFinding {
                category: "Bölüm kimliği tekrarı".to_owned(),
                path: eps[0].to_string_lossy().into_owned(),
                detail: format!(
                    "{:02}x{:02} kimliği birden fazla videoda bulundu: {}",
                    ep.0,
                    ep.1,
                    names.join(", ")
                ),
            });
        }
    }

    Ok(ArchiveSubtitleAudit {
        findings,
        video_count: videos.len(),
        subtitle_count: subtitles.len(),
        cancelled: cancel.load(Ordering::Relaxed),
    })
}

/// Mirrors `SezonAltyaziDenetimi.py::language()`.
pub fn season_language(path: &Path) -> &'static str {
    let tags_str = suffix_tags(path);
    let tags: HashSet<String> = tags_str
        .split('.')
        .filter(|s| !s.is_empty())
        .map(|s| s.to_lowercase())
        .collect();
    let has_tr = tags.iter().any(|t| LANG_TR.contains(&t.as_str()));
    let has_src = tags.iter().any(|t| LANG_SOURCE.contains(&t.as_str()));
    if has_tr && has_src {
        "bilinmiyor"
    } else if has_tr {
        "tr"
    } else if has_src {
        "kaynak"
    } else {
        "bilinmiyor"
    }
}

fn verify_no_reparse_ancestors(path: &Path) -> Result<PathBuf, String> {
    if is_symlink_or_reparse(path) {
        return Err("Sezon kökü bağlantı olmamalıdır.".to_owned());
    }
    let abs = if path.is_absolute() {
        path.to_path_buf()
    } else {
        std::env::current_dir()
            .map_err(|e| e.to_string())?
            .join(path)
    };
    let mut cur = PathBuf::new();
    for comp in abs.components() {
        cur.push(comp);
        if matches!(
            comp,
            std::path::Component::Prefix(_) | std::path::Component::RootDir
        ) {
            continue;
        }
        if is_symlink_or_reparse(&cur) {
            return Err("Sezon yolu sembolik bağlantı veya junction içeremez.".to_owned());
        }
    }
    if !abs.is_dir() || is_symlink_or_reparse(&abs) {
        return Err("Sezon kökü normal bir klasör olmalıdır.".to_owned());
    }
    Ok(abs)
}

fn read_bounded_srt(path: &Path) -> Result<Vec<Cue>, String> {
    if is_symlink_or_reparse(path) {
        return Err("Bağlantılı dosya okunmaz.".to_owned());
    }
    let meta = fs::metadata(path).map_err(|e| e.to_string())?;
    if meta.len() > MAX_SRT_SIZE {
        return Err("SRT boyutu 12 MB sınırını aşıyor.".to_owned());
    }
    let (_, cues, _) = read_srt(path)?;
    Ok(cues)
}

/// Mirrors `SezonAltyaziDenetimi.py::analyze_season()`, returning the exact `mediasist.season-audit.v1` JSON structure.
pub fn analyze_season(folder: &Path, cancel: &AtomicBool) -> Result<serde_json::Value, String> {
    let root = verify_no_reparse_ancestors(folder)?;

    let mut found = Vec::new();
    let mut directory_count = 0usize;
    let mut dir_stack = vec![root.clone()];

    while let Some(here) = dir_stack.pop() {
        if cancel.load(Ordering::Relaxed) {
            break;
        }
        directory_count += 1;
        if directory_count > MAX_SEASON_DIRECTORIES {
            return Err(format!(
                "Seçilen klasörde {MAX_SEASON_DIRECTORIES} klasör sınırı aşıldı; daha dar bir klasör seçin."
            ));
        }
        let entries = fs::read_dir(&here).map_err(|e| e.to_string())?;
        let mut child_dirs = Vec::new();
        let mut child_files = Vec::new();
        for entry in entries.flatten() {
            let p = entry.path();
            if is_symlink_or_reparse(&p) {
                continue;
            }
            if p.is_dir() {
                child_dirs.push(p);
            } else if p.is_file() {
                child_files.push(p);
            }
        }
        child_dirs.sort_by_key(|d| {
            d.file_name()
                .and_then(|n| n.to_str())
                .unwrap_or("")
                .to_lowercase()
        });
        child_files.sort_by_key(|f| {
            f.file_name()
                .and_then(|n| n.to_str())
                .unwrap_or("")
                .to_lowercase()
        });

        for f in child_files {
            if cancel.load(Ordering::Relaxed) {
                break;
            }
            let is_media = has_ext_in(&f, VIDEO_EXTENSIONS) || has_ext_in(&f, &[".srt"]);
            if is_media {
                if found.len() >= MAX_SEASON_FILES {
                    return Err(format!(
                        "Seçilen klasörde {MAX_SEASON_FILES} medya dosyası sınırı aşıldı; hiçbir dosya sessizce atlanmadı. Daha dar bir klasör seçin."
                    ));
                }
                found.push(f);
            }
        }

        for d in child_dirs.into_iter().rev() {
            dir_stack.push(d);
        }
    }

    #[derive(Default)]
    struct EpisodeAssets {
        videos: Vec<PathBuf>,
        tr: Vec<PathBuf>,
        kaynak: Vec<PathBuf>,
        bilinmiyor: Vec<PathBuf>,
    }

    let mut grouped: BTreeMap<(String, i32, i32, i32), EpisodeAssets> = BTreeMap::new();
    let mut issues: Vec<serde_json::Value> = Vec::new();

    for path in found {
        if cancel.load(Ordering::Relaxed) {
            break;
        }
        let ident = episode_tuple(&path).and_then(|ep| {
            let series = normalized_series_title(&path);
            (!series.is_empty()).then_some((series, ep.0, ep.1, ep.2))
        });
        let Some(key) = ident else {
            issues.push(serde_json::json!({
                "type": "kimlik_belirsiz",
                "file": path.to_string_lossy(),
                "detail": "Dizi ve bölüm kimliği güvenilir biçimde okunamadı.",
            }));
            continue;
        };
        let entry = grouped.entry(key).or_default();
        if has_ext_in(&path, VIDEO_EXTENSIONS) {
            entry.videos.push(path);
        } else {
            match season_language(&path) {
                "tr" => entry.tr.push(path),
                "kaynak" => entry.kaynak.push(path),
                _ => entry.bilinmiyor.push(path),
            }
        }
    }

    let mut rows: Vec<serde_json::Value> = Vec::new();
    let mut total_videos = 0usize;
    let mut total_tr = 0usize;
    let mut total_src = 0usize;
    let mut total_quality = 0usize;
    let mut total_candidates = 0usize;

    for (key, assets) in grouped {
        if cancel.load(Ordering::Relaxed) {
            break;
        }
        let suffix_ep = if key.3 != key.2 {
            format!("-E{:02}", key.3)
        } else {
            String::new()
        };
        let ident = format!("{} S{:02}E{:02}{suffix_ep}", key.0, key.1, key.2);

        let mut notes: Vec<String> = Vec::new();
        let mut quality_json: Vec<serde_json::Value> = Vec::new();
        let mut missing_json: Vec<serde_json::Value> = Vec::new();

        if assets.videos.is_empty() {
            notes.push("Video eksik".to_owned());
        }
        if assets.tr.is_empty() {
            notes.push("Türkçe SRT eksik".to_owned());
        }
        if assets.kaynak.is_empty() {
            notes.push("Kaynak dil SRT eksik; eksik çeviri karşılaştırması yapılamaz".to_owned());
        }
        if !assets.bilinmiyor.is_empty() {
            notes.push(
                "Dil etiketi olmayan/çelişkili altyazı var; elle sınıflandırın".to_owned(),
            );
        }
        if assets.videos.len() > 1 || assets.tr.len() > 1 || assets.kaynak.len() > 1 {
            notes.push(
                "Aynı bölümde birden fazla aday var; farklı kurgu olabilir, otomatik eşleştirme yapılmadı"
                    .to_owned(),
            );
        }
        if assets.videos.len() == 1 && assets.tr.len() == 1 {
            if assets.videos[0].parent() != assets.tr[0].parent() {
                notes.push("Video ve Türkçe SRT farklı klasörde; kurgu eşleşmesi belirsiz".to_owned());
            }
            if assets.kaynak.len() == 1 && assets.kaynak[0].parent() != assets.videos[0].parent() {
                notes.push("Kaynak SRT video ile farklı klasörde; kurgu eşleşmesi belirsiz".to_owned());
            }
        }

        let tr_cues = if assets.tr.len() == 1 {
            match read_bounded_srt(&assets.tr[0]) {
                Ok(cues) => {
                    match quality_findings(&cues) {
                        Ok(findings) => {
                            for f in findings {
                                quality_json.push(serde_json::json!({
                                    "type": f.tur,
                                    "severity": f.onem,
                                    "start_ms": f.baslangic_ms,
                                    "end_ms": f.bitis_ms,
                                    "lines": f.hedef_satirlari.iter().map(|i| i + 1).collect::<Vec<_>>(),
                                    "detail": f.aciklama,
                                }));
                            }
                        }
                        Err(e) => notes.push(format!("Türkçe SRT incelenemedi: {e}")),
                    }
                    Some(cues)
                }
                Err(e) => {
                    notes.push(format!("Türkçe SRT incelenemedi: {e}"));
                    None
                }
            }
        } else {
            None
        };

        let src_cues = if assets.kaynak.len() == 1 {
            match read_bounded_srt(&assets.kaynak[0]) {
                Ok(cues) => Some(cues),
                Err(e) => {
                    notes.push(format!("Kaynak SRT incelenemedi: {e}"));
                    None
                }
            }
        } else {
            None
        };

        if let (Some(tr_c), Some(src_c)) = (&tr_cues, &src_cues) {
            let safe_pair = assets.videos.len() == 1
                && assets.tr.len() == 1
                && assets.kaynak.len() == 1
                && assets.videos[0].parent() == assets.tr[0].parent()
                && assets.tr[0].parent() == assets.kaynak[0].parent();
            if safe_pair {
                match compare_subtitles(src_c, tr_c, 0, 1.0, 0.35, 4, &[])
                    .and_then(|m| find_missing_translation_candidates(&m, 500, true))
                {
                    Ok(cands) => {
                        for cand in cands {
                            let mut obj = cand.to_python_dict();
                            if let Some(map) = obj.as_object_mut() {
                                map.insert(
                                    "classification".to_owned(),
                                    serde_json::json!(
                                        "İnceleme adayı; doğrulanmış eksik çeviri değil"
                                    ),
                                );
                            }
                            missing_json.push(obj);
                        }
                    }
                    Err(e) => notes.push(format!("Karşılaştırma yapılamadı: {e}")),
                }
            } else {
                notes.push(
                    "Bölüm sürümü belirsiz; eksik çeviri karşılaştırması atlandı".to_owned(),
                );
            }
        }

        let status = if !notes.is_empty() || !quality_json.is_empty() || !missing_json.is_empty() {
            "inceleme"
        } else {
            "uyarı_yok"
        };

        total_videos += assets.videos.len();
        total_tr += assets.tr.len();
        total_src += assets.kaynak.len();
        total_quality += quality_json.len();
        total_candidates += missing_json.len();

        rows.push(serde_json::json!({
            "episode": ident,
            "videos": assets.videos.iter().map(|p| p.to_string_lossy()).collect::<Vec<_>>(),
            "tr": assets.tr.iter().map(|p| p.to_string_lossy()).collect::<Vec<_>>(),
            "source": assets.kaynak.iter().map(|p| p.to_string_lossy()).collect::<Vec<_>>(),
            "unknown": assets.bilinmiyor.iter().map(|p| p.to_string_lossy()).collect::<Vec<_>>(),
            "quality": quality_json,
            "missing_candidates": missing_json,
            "notes": notes,
            "status": status,
        }));
    }

    Ok(serde_json::json!({
        "schema": SEASON_SCHEMA,
        "root": root.to_string_lossy(),
        "cancelled": cancel.load(Ordering::Relaxed),
        "summary": {
            "episodes": rows.len(),
            "videos": total_videos,
            "tr_subtitles": total_tr,
            "source_subtitles": total_src,
            "quality_issues": total_quality,
            "translation_candidates": total_candidates,
            "unmatched_files": issues.len(),
        },
        "issues": issues,
        "episodes": rows,
    }))
}

pub fn season_report_json(result: &serde_json::Value) -> Result<String, String> {
    if result.get("schema").and_then(|v| v.as_str()) != Some(SEASON_SCHEMA) {
        return Err("Geçersiz sezon raporu.".to_owned());
    }
    serde_json::to_string_pretty(result).map_err(|e| e.to_string())
}

fn csv_safe_cell(value: &str) -> String {
    let trimmed_left = value.trim_start_matches(' ');
    if trimmed_left.starts_with(['=', '+', '-', '@', '\t', '\r']) {
        format!("'{value}")
    } else {
        value.to_owned()
    }
}

fn csv_encode_field(field: &str) -> String {
    let safe = csv_safe_cell(field);
    if safe.contains([',', '"', '\n', '\r']) {
        format!("\"{}\"", safe.replace('"', "\"\""))
    } else {
        safe
    }
}

/// Mirrors `SezonAltyaziDenetimi.py::report_csv()` including formula-injection guard and CRLF row endings.
pub fn season_report_csv(result: &serde_json::Value) -> Result<String, String> {
    if result.get("schema").and_then(|v| v.as_str()) != Some(SEASON_SCHEMA) {
        return Err("Geçersiz sezon raporu.".to_owned());
    }
    let episodes = result
        .get("episodes")
        .and_then(|v| v.as_array())
        .ok_or_else(|| "Geçersiz sezon raporu.".to_owned())?;

    let mut out = String::from(
        "Bölüm,Durum,Video,TR SRT,Kaynak SRT,Kalite uyarısı,Eksik çeviri adayı,Notlar\r\n",
    );
    for row in episodes {
        let join_arr = |key: &str, sep: &str| -> String {
            row.get(key)
                .and_then(|v| v.as_array())
                .map(|arr| {
                    arr.iter()
                        .filter_map(|x| x.as_str())
                        .collect::<Vec<_>>()
                        .join(sep)
                })
                .unwrap_or_default()
        };
        let ep = row.get("episode").and_then(|v| v.as_str()).unwrap_or("");
        let st = row.get("status").and_then(|v| v.as_str()).unwrap_or("");
        let q_len = row
            .get("quality")
            .and_then(|v| v.as_array())
            .map_or(0, |a| a.len())
            .to_string();
        let m_len = row
            .get("missing_candidates")
            .and_then(|v| v.as_array())
            .map_or(0, |a| a.len())
            .to_string();

        let cells = [
            csv_encode_field(ep),
            csv_encode_field(st),
            csv_encode_field(&join_arr("videos", "; ")),
            csv_encode_field(&join_arr("tr", "; ")),
            csv_encode_field(&join_arr("source", "; ")),
            csv_encode_field(&q_len),
            csv_encode_field(&m_len),
            csv_encode_field(&join_arr("notes", " | ")),
        ];
        out.push_str(&cells.join(","));
        out.push_str("\r\n");
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pairs_episodes_audits_season_and_guards_csv_formula_injection() {
        let tmp = std::env::temp_dir().join(format!(
            "mediasist_season_test_{:x}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&tmp).unwrap();

        let vid = tmp.join("Ornek.Dizi.S01E01.1080p.mkv");
        let sub_tr = tmp.join("Ornek.Dizi.1x01.tr.srt");
        let sub_en = tmp.join("Ornek.Dizi.S01E01.en.srt");
        fs::write(&vid, b"video").unwrap();
        fs::write(
            &sub_tr,
            "1\r\n00:00:01,000 --> 00:00:02,500\r\nMerhaba\r\n",
        )
        .unwrap();
        fs::write(
            &sub_en,
            "1\r\n00:00:01,000 --> 00:00:02,500\r\nHello\r\n\r\n2\r\n00:00:05,000 --> 00:00:06,500\r\nUntranslated\r\n",
        )
        .unwrap();

        let plan = plan_subtitle_pairing(
            std::slice::from_ref(&vid),
            std::slice::from_ref(&sub_tr),
            None,
            true,
            false,
            None,
            None,
        );
        assert_eq!(plan.len(), 1);
        assert!(!plan[0].blocked);
        assert!(plan[0]
            .target
            .as_deref()
            .unwrap()
            .ends_with("Ornek.Dizi.S01E01.1080p.tr.srt"));

        let cancel = AtomicBool::new(false);
        let report = analyze_season(&tmp, &cancel).unwrap();
        assert_eq!(report["summary"]["episodes"], 1);
        assert_eq!(report["summary"]["translation_candidates"], 1);

        let csv = season_report_csv(&report).unwrap();
        assert!(csv.contains("ornekdizi S01E01"));

        // Formula injection protection
        assert_eq!(csv_safe_cell("=CMD()"), "'=CMD()");

        let _ = fs::remove_dir_all(&tmp);
    }
}
