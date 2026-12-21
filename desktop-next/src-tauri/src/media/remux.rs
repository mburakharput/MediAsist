use super::{
    MediaTool, ToolProcessError,
    audio_names::{embedded_uid, ietf_for_code, is_embedded, metadata_changes, track_uid},
    inspection::{InspectionError, MediaTrack, inspect_mkvmerge},
    process,
    tracks::{ExpectedDefaultSubtitle, VerifyError, verify_remux_detailed},
};
use crate::file_safety::{ExistingPathError, open_existing_file};
use sha2::{Digest, Sha256};
use std::{
    collections::{HashMap, HashSet},
    fs::{self, OpenOptions},
    io::{Read, Write},
    path::Path,
    process::Command,
    sync::atomic::AtomicBool,
    time::Duration,
};

fn default_track_name_for_lang(lang: &str) -> &'static str {
    super::audio_names::language_label(lang).unwrap_or("")
}

fn is_editorial_track_title(lower: &str) -> bool {
    const EDITORIAL: &[&str] = &[
        "commentary",
        "director",
        "yorum",
        "dublaj",
        "audio description",
        "descriptive",
        "signs",
        "songs",
        "karaoke",
        "lyrics",
        "cast",
        "crew",
        "isolated",
        "score",
        "music",
    ];
    EDITORIAL.iter().any(|k| lower.contains(k))
}

fn is_promo_video_title(lower: &str) -> bool {
    const PROMO: &[&str] = &[
        "galaxytv",
        "small excellence",
        "torrentgalaxy",
        "rarbg",
        "yify",
        "yts",
        "tgx",
        "pahe",
        "psa",
        "ettv",
        "eztv",
        "etrg",
        "megusta",
        "encoded by",
        "ripped by",
        "www.",
        ".com",
        ".org",
        ".net",
        ".to",
        "http://",
        "https://",
    ];
    PROMO.iter().any(|k| lower.contains(k))
}

fn normalized_language_title(name: &str, turkish_label: &str) -> Option<String> {
    let trimmed = name.trim();
    if trimmed.is_empty() {
        return Some(turkish_label.to_owned());
    }
    let lower = trimmed.to_lowercase();
    if is_editorial_track_title(&lower) {
        return None;
    }
    let mut is_forced = false;
    let mut is_sdh = false;
    for tok in lower.split(|c: char| !c.is_alphanumeric()) {
        if tok == "forced" || tok == "zorunlu" {
            is_forced = true;
        } else if tok == "sdh" || tok == "hi" || tok == "cc" {
            is_sdh = true;
        }
    }
    let next = if is_forced {
        format!("{turkish_label} (Forced)")
    } else if is_sdh {
        format!("{turkish_label} (SDH)")
    } else {
        turkish_label.to_owned()
    };
    if trimmed == next { None } else { Some(next) }
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct EmbedSubtitlePlan {
    pub relative_path: String,
    pub sha256: String,
    #[serde(default)]
    pub language: Option<String>,
    #[serde(default)]
    pub track_name: Option<String>,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct RemuxPlan {
    pub kept_subtitles: Vec<MediaTrack>,
    pub default_subtitle_id: Option<u64>,
    #[serde(default)]
    pub default_audio_id: Option<u64>,
    pub audio_kept: Option<Vec<u64>>,
    pub audio_names: Option<HashMap<u64, String>>,
    #[serde(default)]
    pub track_languages: Option<HashMap<u64, String>>,
    #[serde(default)]
    pub embed_subtitle: Option<EmbedSubtitlePlan>,
    #[serde(default)]
    pub normalize_audio_names: Option<bool>,
    #[serde(default)]
    pub keep_backup: Option<bool>,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct RemuxResult {
    pub target: String,
    pub backup: Option<String>,
    pub verified_subtitles: usize,
    pub verified_audio: usize,
}

#[derive(Debug)]
pub enum RemuxError {
    Inspection(InspectionError),
    Verification(VerifyError),
    Process(ToolProcessError),
    Path(ExistingPathError),
    Io(std::io::Error),
    InvalidSelection(String),
    SourceChanged,
    ExternalSubtitleChanged,
    InsufficientDiskSpace { free: u64, required: u64 },
    TargetAlreadyExists,
    TempCollision,
}

#[cfg(windows)]
unsafe extern "system" {
    fn GetDiskFreeSpaceExW(
        directory_name: *const u16,
        free_bytes_available: *mut u64,
        total_number_of_bytes: *mut u64,
        total_number_of_free_bytes: *mut u64,
    ) -> i32;
}

fn disk_free_bytes(path: &Path) -> Option<u64> {
    #[cfg(windows)]
    {
        use std::os::windows::ffi::OsStrExt;
        let mut path_u16: Vec<u16> = path.as_os_str().encode_wide().collect();
        path_u16.push(0);
        let mut free_bytes_available: u64 = 0;
        let mut total_number_of_bytes: u64 = 0;
        let mut total_number_of_free_bytes: u64 = 0;
        let res = unsafe {
            GetDiskFreeSpaceExW(
                path_u16.as_ptr(),
                &mut free_bytes_available,
                &mut total_number_of_bytes,
                &mut total_number_of_free_bytes,
            )
        };
        if res != 0 {
            Some(free_bytes_available)
        } else {
            None
        }
    }
    #[cfg(not(windows))]
    {
        let _ = path;
        None
    }
}

fn generate_token() -> String {
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    format!("{now:012x}")
}

pub(crate) fn hex_encode(bytes: &[u8]) -> String {
    let mut out = String::with_capacity(bytes.len() * 2);
    for &b in bytes {
        use std::fmt::Write;
        let _ = write!(&mut out, "{b:02x}");
    }
    out
}

pub(crate) fn sha256_bytes(bytes: &[u8]) -> String {
    let digest = Sha256::digest(bytes);
    hex_encode(digest.as_slice())
}

pub(crate) fn sha256_file(path: &Path) -> Result<String, std::io::Error> {
    let mut file = fs::File::open(path)?;
    let mut hasher = Sha256::new();
    let mut buf = vec![0u8; 1024 * 1024];
    loop {
        let n = file.read(&mut buf)?;
        if n == 0 {
            break;
        }
        hasher.update(&buf[..n]);
    }
    Ok(hex_encode(hasher.finalize().as_slice()))
}

pub fn remux_mkv(
    tool_dir: &Path,
    root: &Path,
    relative: &str,
    plan: &RemuxPlan,
    cancel: &AtomicBool,
) -> Result<RemuxResult, RemuxError> {
    let mut source_lease = open_existing_file(root, relative).map_err(RemuxError::Path)?;
    let source_full = root.join(relative);
    let initial_meta = fs::metadata(&source_full).map_err(RemuxError::Io)?;
    let source_size = initial_meta.len();
    let initial_mtime = initial_meta.modified().ok();
    let initial_fp = source_lease
        .fast_fingerprint(cancel)
        .map_err(|_| RemuxError::SourceChanged)?;
    let required_space = (source_size * 11 / 10) + 100_000_000;

    if let Some(free) = disk_free_bytes(root)
        && free < required_space
    {
        return Err(RemuxError::InsufficientDiskSpace {
            free,
            required: required_space,
        });
    }

    let initial_report =
        inspect_mkvmerge(tool_dir, root, relative, cancel).map_err(RemuxError::Inspection)?;

    let source_audio_ids: Vec<u64> = initial_report
        .tracks
        .iter()
        .filter(|t| t.kind == "audio")
        .map(|t| t.id)
        .collect();
    if let Some(audio_ids) = &plan.audio_kept {
        let unique: HashSet<u64> = audio_ids.iter().copied().collect();
        let source_set: HashSet<u64> = source_audio_ids.iter().copied().collect();
        if unique.len() != audio_ids.len() || !unique.is_subset(&source_set) {
            return Err(RemuxError::InvalidSelection("Geçersiz ses seçimi.".into()));
        }
        if !source_audio_ids.is_empty() && audio_ids.is_empty() {
            return Err(RemuxError::InvalidSelection(
                "En az bir ses parçası korunmalı.".into(),
            ));
        }
    }

    let path_rel = Path::new(relative);
    let stem = path_rel
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("media");
    let file_name = path_rel
        .file_name()
        .and_then(|s| s.to_str())
        .unwrap_or("media.mkv");
    let parent = path_rel.parent().unwrap_or_else(|| Path::new(""));

    let token = generate_token();
    let token_short = if token.len() >= 12 { &token[..12] } else { &token };

    let temp_name = format!(".{stem}.{token_short}.temp.mkv");
    let temp_rel = parent.join(&temp_name);
    let temp_full = root.join(&temp_rel);

    let embed_temp_name = format!(".{stem}.{token_short}.embed.srt");
    let embed_temp_rel = parent.join(&embed_temp_name);
    let embed_temp_full = root.join(&embed_temp_rel);

    let backup_name = format!(".{file_name}.{token_short}.backup");
    let backup_rel = parent.join(&backup_name);
    let backup_full = root.join(&backup_rel);

    if temp_full.exists() || backup_full.exists() || embed_temp_full.exists() {
        return Err(RemuxError::TempCollision);
    }

    let is_inplace = path_rel
        .extension()
        .is_some_and(|ext| ext.eq_ignore_ascii_case("mkv"));
    let target_rel = if is_inplace {
        path_rel.to_path_buf()
    } else {
        parent.join(format!("{stem}.mkv"))
    };
    let target_full = root.join(&target_rel);

    if !is_inplace && target_full.exists() {
        return Err(RemuxError::TargetAlreadyExists);
    }

    let executable = MediaTool::Mkvmerge.layout().1;
    let _executable_lease = open_existing_file(tool_dir, executable).map_err(RemuxError::Path)?;

    let mut external_sub_info: Option<(Vec<u8>, MediaTrack, u64)> = None;
    if let Some(embed) = &plan.embed_subtitle {
        let ext_path = Path::new(&embed.relative_path);
        if !ext_path
            .extension()
            .is_some_and(|e| e.eq_ignore_ascii_case("srt"))
        {
            return Err(RemuxError::InvalidSelection("Geçersiz harici SRT.".into()));
        }
        let _ext_lease =
            open_existing_file(root, &embed.relative_path).map_err(RemuxError::Path)?;
        let ext_full = root.join(&embed.relative_path);
        let ext_meta = fs::metadata(&ext_full).map_err(RemuxError::Io)?;
        if ext_meta.len() == 0 || ext_meta.len() > 20 * 1024 * 1024 {
            return Err(RemuxError::InvalidSelection("Geçersiz harici SRT boyutu.".into()));
        }
        let ext_raw = fs::read(&ext_full).map_err(RemuxError::Io)?;
        let actual_hash = sha256_bytes(&ext_raw);
        if !actual_hash.eq_ignore_ascii_case(&embed.sha256) {
            return Err(RemuxError::ExternalSubtitleChanged);
        }
        let ext_inspect = inspect_mkvmerge(tool_dir, root, &embed.relative_path, cancel)
            .map_err(RemuxError::Inspection)?;
        let ext_subs: Vec<&MediaTrack> = ext_inspect
            .tracks
            .iter()
            .filter(|t| t.kind == "subtitles" || t.kind == "subtitle")
            .collect();
        if ext_subs.len() != 1 {
            return Err(RemuxError::InvalidSelection(
                "Harici altyazıda tek bir metin parçası bulunmalı.".into(),
            ));
        }
        let uid = embedded_uid(&embed.sha256.to_ascii_lowercase());
        let embed_lang = embed
            .language
            .as_deref()
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .unwrap_or("tur")
            .to_ascii_lowercase();
        let embed_name = embed
            .track_name
            .as_deref()
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(str::to_owned)
            .or_else(|| {
                let d = default_track_name_for_lang(&embed_lang);
                (!d.is_empty()).then(|| d.to_owned())
            });
        let expected_ext_track = MediaTrack {
            id: u64::MAX,
            kind: "subtitles".into(),
            codec: ext_subs[0].codec.clone(),
            language: Some(embed_lang),
            name: embed_name,
            is_default: true,
            channels: None,
        };
        external_sub_info = Some((ext_raw, expected_ext_track, uid));
    }

    let selected_audio_ids: Vec<u64> = plan
        .audio_kept
        .clone()
        .unwrap_or_else(|| source_audio_ids.clone());
    let mut filter_set: HashSet<u64> = selected_audio_ids.iter().copied().collect();
    for s in &plan.kept_subtitles {
        filter_set.insert(s.id);
    }

    let auto_changes = if plan.normalize_audio_names.unwrap_or(false) {
        metadata_changes(&initial_report.raw, Some(&filter_set))
    } else {
        Default::default()
    };

    let mut effective_languages: HashMap<u64, String> = auto_changes.languages.clone();
    if let Some(explicit_langs) = &plan.track_languages {
        for (k, v) in explicit_langs {
            let clean = v.trim().to_ascii_lowercase();
            if !clean.is_empty()
                && clean.len() <= 12
                && clean.chars().all(|c| c.is_ascii_alphanumeric() || c == '-')
            {
                effective_languages.insert(*k, clean);
            }
        }
    }

    let mut effective_names: HashMap<u64, String> = auto_changes.names.clone();
    if let Some(explicit_names) = &plan.audio_names {
        for (k, v) in explicit_names {
            effective_names.insert(*k, v.clone());
        }
    }
    if plan.normalize_audio_names.unwrap_or(false)
        && let Some(raw_tracks) = initial_report.raw.get("tracks").and_then(|v| v.as_array())
    {
        for raw_t in raw_tracks {
            let Some(id) = raw_t.get("id").and_then(|v| v.as_u64()) else {
                continue;
            };
            if !filter_set.contains(&id) {
                continue;
            }
            let kind = raw_t.get("type").and_then(|v| v.as_str()).unwrap_or("");
            if kind == "video" {
                let current_name = effective_names
                    .get(&id)
                    .map(String::as_str)
                    .or_else(|| {
                        raw_t
                            .get("properties")
                            .and_then(|p| p.get("track_name"))
                            .and_then(|v| v.as_str())
                    })
                    .unwrap_or("");
                if !current_name.trim().is_empty() && is_promo_video_title(&current_name.to_lowercase()) {
                    effective_names.insert(id, String::new());
                }
                continue;
            }
            if kind != "audio" && kind != "subtitles" && kind != "subtitle" {
                continue;
            }
            let lang_code = effective_languages
                .get(&id)
                .cloned()
                .unwrap_or_else(|| super::audio_names::planning_language(raw_t));
            if let Some(turkish_label) = super::audio_names::language_label(&lang_code) {
                let current_name = effective_names
                    .get(&id)
                    .map(|s| s.as_str())
                    .or_else(|| {
                        raw_t
                            .get("properties")
                            .and_then(|p| p.get("track_name"))
                            .and_then(|v| v.as_str())
                    })
                    .unwrap_or("");
                if let Some(clean_title) = normalized_language_title(current_name, turkish_label) {
                    effective_names.insert(id, clean_title);
                }
            }
        }
    }

    let mut expected_subs: Vec<MediaTrack> = plan
        .kept_subtitles
        .iter()
        .map(|t| {
            let mut copy = t.clone();
            if let Some(new_name) = effective_names.get(&t.id) {
                copy.name = if new_name.is_empty() {
                    None
                } else {
                    Some(new_name.clone())
                };
            }
            if let Some(new_lang) = effective_languages.get(&t.id) {
                copy.language = Some(ietf_for_code(new_lang));
            }
            copy
        })
        .collect();

    let mut expected_embedded_uids: Vec<u64> = Vec::new();
    if let Some(raw_tracks) = initial_report.raw.get("tracks").and_then(|t| t.as_array()) {
        let kept_ids: HashSet<u64> = plan.kept_subtitles.iter().map(|t| t.id).collect();
        for rt in raw_tracks {
            let Some(id) = rt.get("id").and_then(|v| v.as_u64()) else {
                continue;
            };
            if !kept_ids.contains(&id) {
                continue;
            }
            if let Some(&new_uid) = auto_changes.uids.get(&id) {
                expected_embedded_uids.push(new_uid);
            } else if is_embedded(rt) {
                expected_embedded_uids.push(track_uid(rt));
            }
        }
    }

    let effective_default_for_source = if external_sub_info.is_some() {
        None
    } else {
        plan.default_subtitle_id
            .filter(|def_id| plan.kept_subtitles.iter().any(|t| t.id == *def_id))
    };

    let expected_default_rule = if let Some((_, ref ext_track, uid)) = external_sub_info {
        expected_subs.push(ext_track.clone());
        expected_embedded_uids.push(uid);
        ExpectedDefaultSubtitle::AnySingleLanguage(
            ext_track.language.clone().unwrap_or_else(|| "und".into()),
        )
    } else if let Some(def_id) = effective_default_for_source {
        ExpectedDefaultSubtitle::TrackId(def_id)
    } else {
        ExpectedDefaultSubtitle::None
    };

    let mut verification_source = initial_report.raw.clone();
    if !effective_languages.is_empty()
        && let Some(arr) = verification_source
            .get_mut("tracks")
            .and_then(|t| t.as_array_mut())
    {
        for t in arr {
            if let Some(id) = t.get("id").and_then(|v| v.as_u64())
                && let Some(code) = effective_languages.get(&id)
            {
                let ietf = ietf_for_code(code);
                if let Some(props) = t.get_mut("properties").and_then(|p| p.as_object_mut()) {
                    props.insert("language".into(), serde_json::json!(code));
                    props.insert("language_ietf".into(), serde_json::json!(ietf));
                }
            }
        }
    }

    let temp_str = temp_rel.to_string_lossy().into_owned();
    let _target_str = target_rel.to_string_lossy().into_owned();
    let keep_backup = plan.keep_backup.unwrap_or(true);

    let result = (|| -> Result<RemuxResult, RemuxError> {
        let mut command = Command::new(tool_dir.join(executable));
        command.current_dir(tool_dir).env_clear();
        if let Some(system_root) = std::env::var_os("SystemRoot") {
            command.env("SystemRoot", system_root);
        }

        command.arg("-o").arg(&temp_full);

        if let Some(audio_ids) = &plan.audio_kept {
            if audio_ids.is_empty() {
                command.arg("--no-audio");
            } else {
                let ids_str: Vec<String> = audio_ids.iter().map(|id| id.to_string()).collect();
                command.arg("--audio-tracks").arg(ids_str.join(","));
                let default_audio = plan
                    .default_audio_id
                    .filter(|aid| audio_ids.contains(aid))
                    .or_else(|| {
                        initial_report
                            .tracks
                            .iter()
                            .find(|t| t.kind == "audio" && audio_ids.contains(&t.id) && t.is_default)
                            .map(|t| t.id)
                    })
                    .unwrap_or(audio_ids[0]);
                for &aid in audio_ids {
                    command.arg("--default-track-flag").arg(format!(
                        "{aid}:{}",
                        if aid == default_audio { "yes" } else { "no" }
                    ));
                }
            }
        }

        let kept_track_ids: HashSet<u64> = initial_report
            .tracks
            .iter()
            .filter(|t| {
                if t.kind == "video" {
                    true
                } else if t.kind == "audio" {
                    plan.audio_kept.as_ref().is_none_or(|kept| kept.contains(&t.id))
                } else if t.kind == "subtitles" || t.kind == "subtitle" {
                    plan.kept_subtitles.iter().any(|k| k.id == t.id)
                } else {
                    true
                }
            })
            .map(|t| t.id)
            .collect();

        for (id, name) in &effective_names {
            if kept_track_ids.contains(id) {
                command.arg("--track-name").arg(format!("{id}:{name}"));
            }
        }
        for (id, code) in &effective_languages {
            if kept_track_ids.contains(id) {
                command.arg("--language").arg(format!("{id}:{code}"));
            }
        }

        if plan.kept_subtitles.is_empty() {
            command.arg("--no-subtitles");
        } else {
            let kept_ids: Vec<String> =
                plan.kept_subtitles.iter().map(|t| t.id.to_string()).collect();
            command.arg("--subtitle-tracks").arg(kept_ids.join(","));

            for track in &plan.kept_subtitles {
                let is_default = effective_default_for_source == Some(track.id);
                command.arg("--default-track-flag").arg(format!(
                    "{}:{}",
                    track.id,
                    if is_default { "yes" } else { "no" }
                ));
            }
        }

        command.arg(&source_full);

        if let Some((ref ext_raw, _, _)) = external_sub_info {
            let text = std::str::from_utf8(
                ext_raw.strip_prefix(b"\xef\xbb\xbf").unwrap_or(ext_raw),
            )
            .map_err(|_| RemuxError::InvalidSelection("Harici SRT UTF-8 kodlamasında değil.".into()))?;
            let mut f = OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(&embed_temp_full)
                .map_err(RemuxError::Io)?;
            f.write_all(b"\xef\xbb\xbf").map_err(RemuxError::Io)?;
            f.write_all(text.as_bytes()).map_err(RemuxError::Io)?;
            f.sync_all().map_err(RemuxError::Io)?;

            let embed_lang = plan
                .embed_subtitle
                .as_ref()
                .and_then(|e| e.language.as_deref())
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .unwrap_or("tur")
                .to_ascii_lowercase();
            let embed_name = plan
                .embed_subtitle
                .as_ref()
                .and_then(|e| e.track_name.as_deref())
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .unwrap_or_else(|| default_track_name_for_lang(&embed_lang));
            command
                .arg("--sub-charset")
                .arg("0:UTF-8")
                .arg("--language")
                .arg(format!("0:{embed_lang}"))
                .arg("--track-name")
                .arg(format!("0:{embed_name}"))
                .arg("--default-track-flag")
                .arg("0:yes")
                .arg(&embed_temp_full);
        }

        // mkvmerge exits with 0 on clean success and 1 on success with warnings (common on WEBRip MKVs).
        match process::run(command, Duration::from_secs(3600), 16 * 1024 * 1024, cancel) {
            Ok(_) => {}
            Err(crate::media::ToolProcessError::Failed(status)) if status.code() == Some(1) => {}
            Err(err) => return Err(RemuxError::Process(err)),
        }

        if let (Some(embed), Some((ext_raw, _, _))) = (&plan.embed_subtitle, &external_sub_info)
        {
            let ext_current = fs::read(root.join(&embed.relative_path)).map_err(RemuxError::Io)?;
            if &ext_current != ext_raw {
                return Err(RemuxError::ExternalSubtitleChanged);
            }
        }

        let kept_uid_changes: Vec<(u64, u64)> = auto_changes
            .uids
            .iter()
            .filter(|(track_id, _)| kept_track_ids.contains(track_id))
            .map(|(&id, &uid)| (id, uid))
            .collect();
        if !kept_uid_changes.is_empty() || external_sub_info.is_some() {
            let propedit_exe = MediaTool::Mkvpropedit.layout().1;
            let _propedit_lease =
                open_existing_file(tool_dir, propedit_exe).map_err(RemuxError::Path)?;
            let mut edit_cmd = Command::new(tool_dir.join(propedit_exe));
            edit_cmd.current_dir(tool_dir).env_clear();
            if let Some(system_root) = std::env::var_os("SystemRoot") {
                edit_cmd.env("SystemRoot", system_root);
            }
            edit_cmd.arg(&temp_full);

            if let Some(raw_tracks) = initial_report.raw.get("tracks").and_then(|t| t.as_array()) {
                for &(track_id, new_uid) in &kept_uid_changes {
                    let old_uid = raw_tracks
                        .iter()
                        .find(|t| t.get("id").and_then(|v| v.as_u64()) == Some(track_id))
                        .map(track_uid)
                        .unwrap_or(0);
                    if old_uid == 0 {
                        return Err(RemuxError::InvalidSelection(
                            "Altyazı kimliği doğrulanamadı.".into(),
                        ));
                    }
                    edit_cmd
                        .arg("--edit")
                        .arg(format!("track:@{old_uid}"))
                        .arg("--set")
                        .arg(format!("track-uid={new_uid}"));
                }
            }
            if let Some((_, _, uid)) = external_sub_info {
                edit_cmd
                    .arg("--edit")
                    .arg(format!("track:s{}", plan.kept_subtitles.len() + 1))
                    .arg("--set")
                    .arg(format!("track-uid={uid}"));
            }
            process::run(edit_cmd, Duration::from_secs(120), 4 * 1024 * 1024, cancel)
                .map_err(RemuxError::Process)?;
        }

        let audio_names_only: HashMap<u64, String> = effective_names
            .iter()
            .filter(|(id, _)| selected_audio_ids.contains(id))
            .map(|(k, v)| (*k, v.clone()))
            .collect();
        let verify_audio_ids: Option<&[u64]> =
            if plan.audio_kept.is_some() || !audio_names_only.is_empty() {
                Some(&selected_audio_ids)
            } else {
                None
            };
        let verify_audio_names = if audio_names_only.is_empty() {
            None
        } else {
            Some(&audio_names_only)
        };

        let verified = verify_remux_detailed(
            tool_dir,
            &verification_source,
            root,
            &temp_str,
            &expected_subs,
            expected_default_rule,
            &expected_embedded_uids,
            verify_audio_ids,
            verify_audio_names,
            cancel,
        )
        .map_err(RemuxError::Verification)?;

        let latest_meta = fs::metadata(&source_full).map_err(RemuxError::Io)?;
        let latest_fp = source_lease
            .fast_fingerprint(cancel)
            .map_err(|_| RemuxError::SourceChanged)?;
        if latest_meta.len() != source_size
            || latest_meta.modified().ok() != initial_mtime
            || latest_fp != initial_fp
        {
            return Err(RemuxError::SourceChanged);
        }

        drop(source_lease);

        let sub_count = verified
            .tracks
            .iter()
            .filter(|t| t.kind == "subtitles" || t.kind == "subtitle")
            .count();
        let audio_count = verified
            .tracks
            .iter()
            .filter(|t| t.kind == "audio")
            .count();

        let mut backup_created = None;
        if is_inplace {
            fs::rename(&source_full, &backup_full).map_err(RemuxError::Io)?;
            if let Err(e) = fs::rename(&temp_full, &target_full) {
                let _ = fs::rename(&backup_full, &source_full);
                return Err(RemuxError::Io(e));
            }
            if keep_backup {
                backup_created = Some(backup_rel.to_string_lossy().replace('\\', "/"));
            } else {
                let _ = fs::remove_file(&backup_full);
            }
            Ok(RemuxResult {
                target: target_rel.to_string_lossy().replace('\\', "/"),
                backup: backup_created,
                verified_subtitles: sub_count,
                verified_audio: audio_count,
            })
        } else {
            fs::rename(&temp_full, &target_full).map_err(RemuxError::Io)?;
            Ok(RemuxResult {
                target: target_rel.to_string_lossy().replace('\\', "/"),
                backup: None,
                verified_subtitles: sub_count,
                verified_audio: audio_count,
            })
        }
    })();

    let _ = fs::remove_file(&temp_full);
    let _ = fs::remove_file(&embed_temp_full);

    result
}
