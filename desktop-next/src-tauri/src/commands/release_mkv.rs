//! Production MKV Center (`MKV Merkezi`) commands wired to the verified Rust media core
//! (`remux_mkv`, `plan_subtitles`, `sync_internal_title`, `extract_track`, `merge_tracks`, `clip_video`)
//! and unified `ReleaseJobCenter` with real FFmpeg & MKVToolNix verification.
#![cfg(windows)]
#![cfg_attr(test, allow(dead_code))]

use crate::{
    contracts::{AppError, ErrorCode},
    file_safety::{OpenedFile, open_existing_file},
    media::{
        MediaTrack, SubtitlePlan,
        components::pinned_files,
        export::{ExportError, ExportResult, MergeSelection, clip_video, extract_track_to, merge_tracks},
        inspection::inspect_mkvmerge,
        metadata::{TitleSyncResult, sync_internal_title_with_backup},
        remux::{EmbedSubtitlePlan, RemuxError, RemuxPlan, RemuxResult, hex_encode, remux_mkv, sha256_bytes},
        tracks::plan_subtitles,
    },
    video_preview::discover_verified_tool_folder,
};
use std::{
    collections::HashMap,
    fs,
    path::{Path, PathBuf},
    sync::{
        Mutex,
        atomic::{AtomicBool, AtomicU32, Ordering},
    },
};
use tauri::{AppHandle, Manager, Runtime, State, WebviewWindow};

use super::release_jobs::{ReleaseJobCenter, job_cancelled_error};

#[derive(Default)]
pub struct ReleaseMkvTools {
    mkvtoolnix_override: Mutex<Option<PathBuf>>,
    ffmpeg_override: Mutex<Option<PathBuf>>,
    next_id: AtomicU32,
    selected_files: Mutex<HashMap<u32, PathBuf>>,
    staged_srt: Mutex<HashMap<u32, (PathBuf, String)>>,
    archive_roots: Mutex<HashMap<PathBuf, (PathBuf, PathBuf)>>,
}

impl ReleaseMkvTools {
    fn resolve_mkvtoolnix(&self) -> Result<PathBuf, AppError> {
        let manual = self
            .mkvtoolnix_override
            .lock()
            .map_err(|_| failure("MKVToolNix seçimi okunamadı."))?
            .clone();
        discover_verified_tool_folder("mkvtoolnix", manual.as_deref()).ok_or_else(|| {
            failure("Doğrulanmış MKVToolNix bulunamadı. Lütfen MKVToolNix klasörünü seçin.")
        })
    }

    fn resolve_ffmpeg(&self) -> Result<PathBuf, AppError> {
        let manual = self
            .ffmpeg_override
            .lock()
            .map_err(|_| failure("FFmpeg seçimi okunamadı."))?
            .clone();
        discover_verified_tool_folder("ffmpeg", manual.as_deref())
            .ok_or_else(|| failure("Doğrulanmış FFmpeg ve FFprobe bulunamadı. Lütfen FFmpeg klasörünü seçin."))
    }

    fn lookup_file(&self, file_id: u32) -> Result<PathBuf, AppError> {
        self.selected_files
            .lock()
            .map_err(|_| failure("Seçili MKV listesi okunamadı."))?
            .get(&file_id)
            .cloned()
            .ok_or_else(|| invalid("Seçili MKV kaydı bulunamadı; dosyayı yeniden analiz edin."))
    }
}

#[cfg(not(debug_assertions))]
fn import_mkv_archive<R: Runtime>(
    app: &AppHandle<R>,
    archive: &Path,
    tools: Option<&Path>,
    cancel: &AtomicBool,
) -> Result<super::archive::ImportedArchive, AppError> {
    let parent = archive.parent().ok_or_else(|| invalid("Arşiv klasörü okunamadı."))?;
    let imported = match tools {
        Some(tools) => super::archive::import_rar_at_with_cancel(app, archive, tools, cancel)?,
        None => super::archive::import_zip_at_with_cancel(app, archive, cancel)?,
    };
    app.state::<ReleaseMkvTools>().archive_roots.lock()
        .map_err(|_| failure("Arşiv kaynak klasörü saklanamadı."))?
        .insert(imported.folder.clone(), (parent.to_path_buf(), archive.to_path_buf()));
    Ok(imported)
}

fn failure(message: &str) -> AppError {
    AppError {
        code: ErrorCode::ExternalTool,
        message: message.into(),
        retryable: true,
    }
}

fn invalid(message: &str) -> AppError {
    AppError {
        code: ErrorCode::InvalidInput,
        message: message.into(),
        retryable: false,
    }
}

fn verify_mkvmerge(folder: &Path) -> Result<OpenedFile, AppError> {
    let bad = || failure("Bu klasörde doğrulanmış MKVToolNix bulunamadı.");
    let name = "mkvmerge.exe";
    let expected = pinned_files("mkvtoolnix").ok_or_else(bad)?;
    let mut tool = open_existing_file(folder, name).map_err(|_| bad())?;
    let fingerprint = tool.fingerprint(&AtomicBool::new(false)).map_err(|_| bad())?;
    if expected.get(name) != Some(&hex_encode(&fingerprint.sha256)) {
        return Err(bad());
    }
    Ok(tool)
}

#[tauri::command]
pub async fn select_release_mkv_tools<R: Runtime>(
    window: WebviewWindow<R>,
    state: State<'_, ReleaseMkvTools>,
) -> Result<(), AppError> {
    let folder = super::folder_picker::pick_folder(window).await?;
    let folder = tauri::async_runtime::spawn_blocking(move || {
        let _tool = verify_mkvmerge(&folder)?;
        Ok::<_, AppError>(folder)
    })
    .await
    .map_err(|_| failure("MKVToolNix doğrulaması tamamlanamadı."))??;
    *state
        .mkvtoolnix_override
        .lock()
        .map_err(|_| failure("MKVToolNix seçimi saklanamadı."))? = Some(folder);
    Ok(())
}

#[tauri::command]
pub async fn select_release_ffmpeg_tools<R: Runtime>(
    window: WebviewWindow<R>,
    state: State<'_, ReleaseMkvTools>,
) -> Result<(), AppError> {
    let folder = super::folder_picker::pick_folder(window).await?;
    let folder = tauri::async_runtime::spawn_blocking(move || {
        if crate::video_preview::verify_pinned_tool_folder("ffmpeg", &folder).is_none() {
            return Err(failure("Bu klasörde doğrulanmış FFmpeg ve FFprobe bulunamadı."));
        }
        Ok::<_, AppError>(folder)
    })
    .await
    .map_err(|_| failure("FFmpeg doğrulaması tamamlanamadı."))??;
    *state
        .ffmpeg_override
        .lock()
        .map_err(|_| failure("FFmpeg seçimi saklanamadı."))? = Some(folder);
    Ok(())
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct MkvAnalysis {
    pub file_id: u32,
    pub name: String,
    pub tracks: Vec<MediaTrack>,
    pub duration_seconds: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub file_size_bytes: Option<u64>,
    pub subtitle_plan: SubtitlePlan,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub staged_srt_name: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub staged_srt_language: Option<String>,
}

fn detect_srt_language(name: &str, cues: &[crate::subtitle::Cue]) -> String {
    // 1) Analyze actual subtitle cue text first (prevents false positives like ".HI.srt" -> Hindi or "It.2017" -> Italian)
    let mut sample = String::new();
    for cue in cues.iter().take(50) {
        sample.push(' ');
        sample.push_str(&cue.text);
        if sample.len() > 3000 {
            break;
        }
    }
    let (mut cyr, mut ara, mut kor, mut jpn, mut hin, mut cjk, mut tr_chars) =
        (0usize, 0, 0, 0, 0, 0, 0);
    for ch in sample.chars() {
        match ch {
            '\u{0400}'..='\u{04FF}' => cyr += 1,
            '\u{0600}'..='\u{06FF}' => ara += 1,
            '\u{AC00}'..='\u{D7AF}' => kor += 1,
            '\u{3040}'..='\u{30FF}' => jpn += 1,
            '\u{0900}'..='\u{097F}' => hin += 1,
            '\u{4E00}'..='\u{9FFF}' => cjk += 1,
            'ğ' | 'Ğ' | 'ş' | 'Ş' | 'ı' | 'İ' => tr_chars += 1,
            _ => {}
        }
    }
    if cyr >= 5 { return "rus".into(); }
    if ara >= 5 { return "ara".into(); }
    if kor >= 3 { return "kor".into(); }
    if jpn >= 3 { return "jpn".into(); }
    if hin >= 3 { return "hin".into(); }
    if cjk >= 5 { return "zho".into(); }

    let (mut tr_words, mut en_words, mut de_words, mut fr_words, mut es_words) =
        (0usize, 0, 0, 0, 0);
    for w in sample.to_lowercase().split(|c: char| !c.is_alphabetic()) {
        match w {
            "bir" | "ve" | "bu" | "için" | "değil" | "ama" | "evet" | "hayır" | "ben" | "sen" | "var" | "yok" | "neden" | "şimdi" | "burada" => tr_words += 1,
            "the" | "and" | "you" | "that" | "this" | "with" | "for" | "have" | "not" | "what" | "are" | "from" | "they" | "your" | "was" => en_words += 1,
            "der" | "die" | "das" | "und" | "nicht" | "ich" | "ist" | "ein" | "wir" | "haben" => de_words += 1,
            "les" | "des" | "une" | "pas" | "vous" | "est" | "pour" | "dans" | "avec" | "nous" => fr_words += 1,
            "que" | "los" | "las" | "una" | "por" | "para" | "pero" | "como" | "está" | "todo" => es_words += 1,
            _ => {}
        }
    }
    if tr_chars >= 2 || (tr_words >= 2 && tr_words > en_words) {
        return "tur".into();
    }
    if en_words >= 3 && en_words >= de_words && en_words >= fr_words && en_words >= es_words {
        return "eng".into();
    }
    if de_words >= 3 && de_words > en_words { return "deu".into(); }
    if fr_words >= 3 && fr_words > en_words { return "fra".into(); }
    if es_words >= 3 && es_words > en_words { return "spa".into(); }

    // 2) Filename fallback: unambiguous full/3-letter tags anywhere, or trailing 2-letter tag before .srt/.forced/.sdh/.hi
    // Note: "hi" is NEVER treated as Hindi (it means Hearing Impaired / SDH in subtitle filenames).
    let lower = name.to_lowercase();
    let stem = lower.strip_suffix(".srt").unwrap_or(&lower);
    let tokens: Vec<&str> = stem
        .split(|c: char| !c.is_alphanumeric())
        .filter(|t| !t.is_empty())
        .collect();
    for &token in &tokens {
        match token {
            "tur" | "turkish" | "turkce" | "türkçe" => return "tur".into(),
            "eng" | "english" | "ingilizce" => return "eng".into(),
            "deu" | "ger" | "german" | "deutsch" | "almanca" => return "deu".into(),
            "fra" | "fre" | "french" | "fransizca" => return "fra".into(),
            "spa" | "spanish" | "ispanyolca" => return "spa".into(),
            "ita" | "italian" | "italyanca" => return "ita".into(),
            "por" | "portuguese" => return "por".into(),
            "rus" | "russian" | "rusca" => return "rus".into(),
            "ara" | "arabic" | "arapca" => return "ara".into(),
            "jpn" | "japanese" | "japonca" => return "jpn".into(),
            "kor" | "korean" | "korece" => return "kor".into(),
            "zho" | "chi" | "chinese" => return "zho".into(),
            "hin" | "hindi" => return "hin".into(),
            _ => {}
        }
    }
    // Check trailing language tag (skipping accessibility/forced suffixes like hi, sdh, cc, forced)
    if let Some(&last_lang) = tokens
        .iter()
        .rev()
        .find(|&&t| !matches!(t, "hi" | "sdh" | "cc" | "forced" | "default" | "nonhi" | "orig" | "original"))
    {
        match last_lang {
            "tr" => return "tur".into(),
            "en" => return "eng".into(),
            "de" => return "deu".into(),
            "fr" => return "fra".into(),
            "es" => return "spa".into(),
            "it" => return "ita".into(),
            "pt" => return "por".into(),
            "ru" => return "rus".into(),
            "ar" => return "ara".into(),
            "ja" => return "jpn".into(),
            "ko" => return "kor".into(),
            "zh" => return "zho".into(),
            _ => {}
        }
    }
    "und".into()
}

#[cfg(not(debug_assertions))]
fn extract_episode_key(stem: &str) -> Option<(u32, u32)> {
    let bytes = stem.as_bytes();
    let len = bytes.len();
    for i in 0..len {
        // S01E02
        if (bytes[i] == b's' || bytes[i] == b'S') && i + 3 < len && bytes[i + 1].is_ascii_digit() {
            let mut j = i + 1;
            while j < len && bytes[j].is_ascii_digit() { j += 1; }
            if j < len && (bytes[j] == b'e' || bytes[j] == b'E') && j + 1 < len && bytes[j + 1].is_ascii_digit() {
                let mut k = j + 1;
                while k < len && bytes[k].is_ascii_digit() { k += 1; }
                if let (Ok(s), Ok(e)) = (stem[i + 1..j].parse::<u32>(), stem[j + 1..k].parse::<u32>()) {
                    return Some((s, e));
                }
            }
        }
        // 1x02
        if bytes[i].is_ascii_digit() && (i == 0 || !bytes[i - 1].is_ascii_alphanumeric()) {
            let mut j = i;
            while j < len && bytes[j].is_ascii_digit() { j += 1; }
            if j < len && (bytes[j] == b'x' || bytes[j] == b'X') && j + 1 < len && bytes[j + 1].is_ascii_digit() {
                let mut k = j + 1;
                while k < len && bytes[k].is_ascii_digit() { k += 1; }
                if (k == len || !bytes[k].is_ascii_alphanumeric())
                    && let (Ok(s), Ok(e)) = (stem[i..j].parse::<u32>(), stem[j + 1..k].parse::<u32>())
                {
                    return Some((s, e));
                }
            }
        }
    }
    None
}

#[cfg(not(debug_assertions))]
fn stage_srt_candidate(candidate: &Path) -> Option<(PathBuf, String, String, String)> {
    let name = candidate.file_name().and_then(|n| n.to_str())?.to_owned();
    let raw = fs::read(candidate).ok()?;
    let (cues, _) = crate::subtitle::parse_srt_bytes(&raw).ok()?;
    let _ = crate::subtitle::srt_bytes_utf8_bom(&cues).ok()?;
    let lang = detect_srt_language(&name, &cues);
    let sha = sha256_bytes(&raw);
    Some((candidate.to_path_buf(), name, sha, lang))
}

#[cfg(not(debug_assertions))]
fn pair_srts_to_mkvs(
    mkv_files: &[PathBuf],
    srt_files: &[PathBuf],
) -> Vec<Option<(PathBuf, String, String, String)>> {
    let mut paired: Vec<Option<usize>> = vec![None; mkv_files.len()];
    if srt_files.is_empty() {
        return vec![None; mkv_files.len()];
    }
    let mut used_srt = std::collections::HashSet::new();
    let mkv_stems: Vec<String> = mkv_files
        .iter()
        .map(|p| p.file_stem().and_then(|s| s.to_str()).unwrap_or_default().to_ascii_lowercase())
        .collect();
    let srt_stems: Vec<String> = srt_files
        .iter()
        .map(|p| p.file_stem().and_then(|s| s.to_str()).unwrap_or_default().to_ascii_lowercase())
        .collect();

    // Tier 1: Exact or prefix stem match
    for (mi, mkv_stem) in mkv_stems.iter().enumerate() {
        if let Some(si) = srt_stems.iter().enumerate().find_map(|(si, s)| {
            if used_srt.contains(&si) {
                return None;
            }
            let exact_or_prefix = s == mkv_stem
                || s.starts_with(&format!("{mkv_stem}."))
                || s.starts_with(&format!("{mkv_stem}_"))
                || s.starts_with(&format!("{mkv_stem}-"))
                || s.starts_with(&format!("{mkv_stem} "));
            exact_or_prefix.then_some(si)
        }) {
            paired[mi] = Some(si);
            used_srt.insert(si);
        }
    }

    // Tier 2: Season/Episode key match (S01E02 / 1x02)
    let srt_keys: Vec<Option<(u32, u32)>> = srt_stems.iter().map(|s| extract_episode_key(s)).collect();
    for (mi, mkv_stem) in mkv_stems.iter().enumerate() {
        if paired[mi].is_some() {
            continue;
        }
        if let Some(mkey) = extract_episode_key(mkv_stem)
            && let Some(si) = srt_keys.iter().enumerate().find_map(|(si, skey)| {
                (!used_srt.contains(&si) && *skey == Some(mkey)).then_some(si)
            })
        {
            paired[mi] = Some(si);
            used_srt.insert(si);
        }
    }

    // Tier 3: Positional 1-to-1 fallback for remaining unmatched MKVs & SRTs
    let remaining_srts: Vec<usize> = (0..srt_files.len()).filter(|si| !used_srt.contains(si)).collect();
    let mut rem_iter = remaining_srts.into_iter();
    for slot in &mut paired {
        if slot.is_none()
            && let Some(si) = rem_iter.next()
        {
            *slot = Some(si);
        }
    }

    paired
        .into_iter()
        .map(|slot| slot.and_then(|si| stage_srt_candidate(&srt_files[si])))
        .collect()
}

#[cfg(not(debug_assertions))]
#[derive(Clone, Copy, Default, serde::Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum MkvInput {
    #[default]
    Files,
    Folder,
    Zip,
    Rar,
}

#[cfg(any(not(debug_assertions), test))]
const MAX_MKV_INPUTS: usize = 100;

#[cfg(any(not(debug_assertions), test))]
fn collect_nested_mkv_archives(dir: &Path, out: &mut Vec<PathBuf>, depth: usize) {
    if depth > 6 {
        return;
    }
    let Ok(entries) = fs::read_dir(dir) else { return };
    for entry in entries.flatten() {
        let p = entry.path();
        if p.is_dir() {
            collect_nested_mkv_archives(&p, out, depth + 1);
        } else if p.is_file()
            && p.extension()
                .and_then(|e| e.to_str())
                .is_some_and(|e| matches!(e.to_ascii_lowercase().as_str(), "zip" | "rar" | "7z"))
        {
            out.push(p);
        }
    }
}

#[cfg(not(debug_assertions))]
fn mkvs_in_folder_with_archives<R: Runtime>(
    app: &tauri::AppHandle<R>,
    root: &Path,
    rar_tools: Option<&Path>,
    cancel: &AtomicBool,
) -> Result<Vec<PathBuf>, AppError> {
    let mut combined = mkvs_in_folder(root, cancel).unwrap_or_default();
    let mut archives = Vec::new();
    collect_nested_mkv_archives(root, &mut archives, 0);
    archives.sort();
    for arch in archives {
        if cancel.load(Ordering::Acquire) {
            return Err(job_cancelled_error());
        }
        let ext = arch
            .extension()
            .and_then(|e| e.to_str())
            .map(|e| e.to_ascii_lowercase())
            .unwrap_or_default();
        let extracted = if ext == "zip" {
            import_mkv_archive(app, &arch, None, cancel)
                .map(|i| i.folder)
                .or_else(|_| {
                    if let Some(tools) = rar_tools {
                        import_mkv_archive(app, &arch, Some(tools), cancel).map(|i| i.folder)
                    } else {
                        Err(invalid("ZIP açılamadı."))
                    }
                })
                .ok()
        } else if let Some(tools) = rar_tools {
            import_mkv_archive(app, &arch, Some(tools), cancel)
                .map(|i| i.folder)
                .ok()
        } else {
            None
        };
        if let Some(dir) = extracted {
            if let Ok(mut found) = mkvs_in_folder(&dir, cancel) {
                combined.append(&mut found);
            }
        }
    }
    if combined.is_empty() {
        return Err(invalid("Seçilen klasör veya içindeki arşivlerde MKV dosyası bulunamadı."));
    }
    if combined.len() > MAX_MKV_INPUTS * 2 {
        combined.truncate(MAX_MKV_INPUTS * 2);
    }
    Ok(combined)
}

#[cfg(any(not(debug_assertions), test))]
fn mkvs_in_folder(root: &Path, cancel: &AtomicBool) -> Result<Vec<PathBuf>, AppError> {
    if cancel.load(Ordering::Acquire) {
        return Err(job_cancelled_error());
    }
    let inventory = crate::archive::inventory(root, cancel)
        .map_err(|_| invalid("Seçilen klasör taranamadı."))?;
    if inventory.cancelled || cancel.load(Ordering::Acquire) {
        return Err(job_cancelled_error());
    }
    let mut mkvs = Vec::new();
    let mut srts = Vec::new();
    for entry in inventory.entries {
        let path = Path::new(&entry.relative);
        if let Some(ext) = path.extension().and_then(|part| part.to_str()) {
            if ext.eq_ignore_ascii_case("mkv") {
                mkvs.push(root.join(path));
            } else if ext.eq_ignore_ascii_case("srt") {
                srts.push(root.join(path));
            }
        }
    }
    if mkvs.is_empty() { return Err(invalid("Seçilen kaynakta MKV dosyası bulunamadı.")); }
    if mkvs.len() > MAX_MKV_INPUTS {
        return Err(invalid("Bir işlemde en fazla 100 MKV dosyası analiz edilebilir."));
    }
    mkvs.extend(srts);
    Ok(mkvs)
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn analyze_release_mkv<R: Runtime>(
    window: WebviewWindow<R>,
    app: tauri::AppHandle<R>,
    state: State<'_, ReleaseMkvTools>,
    rar_state: State<'_, super::archive::ReleaseRarTools>,
    input: Option<MkvInput>,
    jobs: State<'_, ReleaseJobCenter>,
) -> Result<Vec<MkvAnalysis>, AppError> {
    enum PickedMkvInput {
        Files(Vec<PathBuf>),
        Folder(PathBuf),
        Zip(PathBuf),
        Rar { source: PathBuf, tools: PathBuf },
    }

    let folder = state.resolve_mkvtoolnix()?;
    let input = input.unwrap_or_default();
    let (picked, initial_detail) = match input {
        MkvInput::Files => (
            PickedMkvInput::Files(super::folder_picker::pick_files(window, MAX_MKV_INPUTS).await?),
            "Analiz hazırlanıyor…",
        ),
        MkvInput::Folder => (
            PickedMkvInput::Folder(super::folder_picker::pick_folder(window).await?),
            "Klasör taranıyor…",
        ),
        MkvInput::Zip => (
            PickedMkvInput::Zip(super::folder_picker::pick_file(window).await?),
            "ZIP arşivi açılıyor…",
        ),
        MkvInput::Rar => {
            let tools = super::archive::rar_tools(&rar_state)?;
            let source = super::folder_picker::pick_file(window).await?;
            (PickedMkvInput::Rar { source, tools }, "RAR arşivi açılıyor…")
        }
    };
    let optional_rar_tools = super::archive::rar_tools(&rar_state).ok();
    let (job_id, cancel) = jobs.start_job("MKV dosya analizi", initial_detail);
    let active_job_id = job_id.clone();
    let worker_cancel = cancel.clone();
    let result = tauri::async_runtime::spawn_blocking(move || {
        let jobs = app.state::<ReleaseJobCenter>();
        let files = match picked {
            PickedMkvInput::Files(files) => files,
            PickedMkvInput::Folder(selected) => {
                jobs.update_detail(&active_job_id, "Klasör ve içindeki arşivler taranıyor…");
                mkvs_in_folder_with_archives(&app, &selected, optional_rar_tools.as_deref(), &worker_cancel)?
            }
            PickedMkvInput::Zip(source) => {
                jobs.update_detail(&active_job_id, "ZIP arşivi açılıyor…");
                let extracted = import_mkv_archive(&app, &source, None, &worker_cancel)?.folder;
                if worker_cancel.load(Ordering::Acquire) {
                    let _ = fs::remove_dir_all(&extracted);
                    return Err(job_cancelled_error());
                }
                jobs.update_detail(&active_job_id, "Açılan ZIP klasörü taranıyor…");
                mkvs_in_folder(&extracted, &worker_cancel)?
            }
            PickedMkvInput::Rar { source, tools } => {
                jobs.update_detail(&active_job_id, "RAR arşivi açılıyor…");
                let extracted = import_mkv_archive(&app, &source, Some(&tools), &worker_cancel)?.folder;
                if worker_cancel.load(Ordering::Acquire) {
                    let _ = fs::remove_dir_all(&extracted);
                    return Err(job_cancelled_error());
                }
                jobs.update_detail(&active_job_id, "Açılan RAR klasörü taranıyor…");
                mkvs_in_folder(&extracted, &worker_cancel)?
            }
        };
        if worker_cancel.load(Ordering::Acquire) {
            return Err(job_cancelled_error());
        }
        let mut mkv_files = Vec::new();
        let mut srt_files = Vec::new();
        for source in files {
            if source
                .extension()
                .and_then(|p| p.to_str())
                .is_some_and(|p| p.eq_ignore_ascii_case("srt"))
            {
                srt_files.push(source);
            } else if source
                .extension()
                .and_then(|p| p.to_str())
                .is_some_and(|p| p.eq_ignore_ascii_case("mkv"))
            {
                mkv_files.push(source);
            } else {
                return Err(failure("Yalnızca MKV ve isteğe bağlı SRT dosyalarını seçin."));
            }
        }
        if mkv_files.is_empty() {
            return Err(failure("Seçilen dosyalar arasında en az bir MKV dosyası olmalıdır."));
        }
        mkv_files.sort_by_key(|p| p.to_string_lossy().to_ascii_lowercase());
        srt_files.sort_by_key(|p| p.to_string_lossy().to_ascii_lowercase());
        let paired_srts = pair_srts_to_mkvs(&mkv_files, &srt_files);
        let total = mkv_files.len();
        let _tool = verify_mkvmerge(&folder)?;
        mkv_files.into_iter().zip(paired_srts).enumerate().map(|(index, (source, paired_srt))| {
            if worker_cancel.load(Ordering::Acquire) { return Err(job_cancelled_error()); }
            let name = source.file_name().and_then(|name| name.to_str())
                .ok_or_else(|| failure("Geçerli bir MKV dosyası seçin."))?.to_owned();
            jobs.update_detail(&active_job_id, &format!("{}/{} · {name}", index + 1, total));
            let root = source.parent().ok_or_else(|| failure("MKV klasörü okunamadı."))?;
            let report = inspect_mkvmerge(&folder, root, &name, &worker_cancel)
                .map_err(|cause| match cause {
                    crate::media::InspectionError::Process(crate::media::ToolProcessError::Cancelled) => job_cancelled_error(),
                    _ => failure(&format!("{name} analiz edilemedi.")),
                })?;
            let sub_plan = plan_subtitles(&report);
            let duration = report.raw.pointer("/container/properties/duration")
                .and_then(serde_json::Value::as_u64).map(|value| value / 1_000_000_000);
            Ok((source, name, report.tracks, duration, sub_plan, paired_srt))
        }).collect::<Result<Vec<_>, AppError>>()
    }).await.map_err(|_| failure("MKV analizi yarıda kesildi.")).and_then(|value| value);
    let inspected = match result {
        Ok(_) if cancel.load(Ordering::Acquire) => {
            let error = job_cancelled_error();
            jobs.finish_job(&job_id, "cancelled", &error.message);
            return Err(error);
        }
        Ok(inspected) => inspected,
        Err(error) => {
            jobs.finish_job(&job_id,
                if error.code == ErrorCode::Cancelled { "cancelled" } else { "failed" }, &error.message);
            return Err(error);
        }
    };

    let mut map = state.selected_files.lock().map_err(|_| {
        let error = failure("MKV seçimi saklanamadı.");
        jobs.finish_job(&job_id, "failed", &error.message);
        error
    })?;
    let mut staged_map = state.staged_srt.lock().map_err(|_| {
        let error = failure("Harici SRT seçimi saklanamadı.");
        jobs.finish_job(&job_id, "failed", &error.message);
        error
    })?;
    let mut out = Vec::with_capacity(inspected.len());
    for (source, name, tracks, duration_seconds, subtitle_plan, paired_srt) in inspected {
        let id = state.next_id.fetch_add(1, Ordering::Relaxed) + 1;
        let file_size_bytes = fs::metadata(&source).ok().map(|m| m.len());
        map.insert(id, source);
        let (staged_srt_name, staged_srt_language) = if let Some((srt_path, srt_name, srt_sha, srt_lang)) = paired_srt {
            staged_map.insert(id, (srt_path, srt_sha));
            (Some(srt_name), Some(srt_lang))
        } else {
            (None, None)
        };
        out.push(MkvAnalysis {
            file_id: id,
            name,
            tracks,
            duration_seconds,
            file_size_bytes,
            subtitle_plan,
            staged_srt_name,
            staged_srt_language,
        });
    }
    jobs.finish_job(&job_id, "done", &format!("{} MKV dosyası analiz edildi.", out.len()));
    Ok(out)
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn analyze_dropped_mkv<R: Runtime>(
    app: tauri::AppHandle<R>,
    state: State<'_, ReleaseMkvTools>,
    dropped: State<'_, super::archive::ArchiveDropState>,
    rar_state: State<'_, super::archive::ReleaseRarTools>,
    jobs: State<'_, ReleaseJobCenter>,
    id: u32,
    existing_file_ids: Option<Vec<u32>>,
) -> Result<Vec<MkvAnalysis>, AppError> {
    enum DroppedMkvKind {
        Mixed(Vec<PathBuf>),
        Folder(PathBuf),
        Zip(PathBuf),
        Rar { source: PathBuf, tools: PathBuf },
    }

    let folder = state.resolve_mkvtoolnix()?;
    let paths = dropped
        .take(id)
        .ok_or_else(|| invalid("Dosya seçiminin süresi doldu. Yeniden bırakın."))?;
    let existing_mkvs: Vec<(u32, PathBuf)> = existing_file_ids
        .unwrap_or_default()
        .into_iter()
        .filter_map(|fid| state.lookup_file(fid).ok().map(|p| (fid, p)))
        .collect();
    let is_single_zip = paths.len() == 1
        && paths[0]
            .extension()
            .and_then(|e| e.to_str())
            .is_some_and(|e| e.eq_ignore_ascii_case("zip"));
    let rar_first = if is_single_zip {
        None
    } else {
        crate::archive::media_rar::resolve_dropped_rar_paths(&paths)
    };
    let (picked, initial_detail) = if let Some(source) = rar_first {
        let tools = super::archive::rar_tools(&rar_state)?;
        (DroppedMkvKind::Rar { source, tools }, "RAR arşivi açılıyor…")
    } else if is_single_zip {
        (DroppedMkvKind::Zip(paths[0].clone()), "ZIP arşivi açılıyor…")
    } else if paths.len() == 1 && paths[0].is_dir() {
        (DroppedMkvKind::Folder(paths[0].clone()), "Klasör taranıyor…")
    } else {
        (DroppedMkvKind::Mixed(paths), "Analiz hazırlanıyor…")
    };

    let optional_rar_tools = super::archive::rar_tools(&rar_state).ok();
    let (job_id, cancel) = jobs.start_job("MKV dosya analizi", initial_detail);
    let active_job_id = job_id.clone();
    let worker_cancel = cancel.clone();
    enum DropWorkerOutcome {
        Analyzed(Vec<(PathBuf, String, Vec<MediaTrack>, Option<u64>, SubtitlePlan, Option<(PathBuf, String, String, String)>)>),
        StagedOnly(Vec<(u32, PathBuf, String, String, String)>),
    }
    let result = tauri::async_runtime::spawn_blocking(move || {
        let jobs = app.state::<ReleaseJobCenter>();
        let mut extracted_roots: Vec<PathBuf> = Vec::new();
        let files = match picked {
            DroppedMkvKind::Mixed(items) => {
                let mut collected = Vec::new();
                for item in items {
                    if item.is_dir() {
                        jobs.update_detail(&active_job_id, "Alt klasörler ve arşivler taranıyor…");
                        if let Ok(mut found) = mkvs_in_folder_with_archives(&app, &item, optional_rar_tools.as_deref(), &worker_cancel) {
                            collected.append(&mut found);
                        }
                        let mut dir_srts = Vec::new();
                        collect_srt_files_recursive(&item, &mut dir_srts);
                        collected.extend(dir_srts);
                        extracted_roots.push(item);
                    } else if item.is_file() {
                        let ext = item.extension().and_then(|e| e.to_str()).map(|e| e.to_ascii_lowercase()).unwrap_or_default();
                        if ext == "zip" {
                            let imp_folder = import_mkv_archive(&app, &item, None, &worker_cancel)
                                .map(|i| i.folder)
                                .ok()
                                .or_else(|| {
                                    optional_rar_tools.as_deref().and_then(|tools| {
                                        import_mkv_archive(&app, &item, Some(tools), &worker_cancel)
                                            .map(|i| i.folder)
                                            .ok()
                                    })
                                });
                            if let Some(dir) = imp_folder {
                                if let Ok(mut found) = mkvs_in_folder(&dir, &worker_cancel) {
                                    collected.append(&mut found);
                                }
                                let mut arch_srts = Vec::new();
                                collect_srt_files_recursive(&dir, &mut arch_srts);
                                collected.extend(arch_srts);
                                extracted_roots.push(dir);
                            }
                        } else if matches!(ext.as_str(), "rar" | "7z") {
                            if let Some(tools) = optional_rar_tools.as_deref() {
                                if let Ok(imp) = import_mkv_archive(&app, &item, Some(tools), &worker_cancel) {
                                    if let Ok(mut found) = mkvs_in_folder(&imp.folder, &worker_cancel) {
                                        collected.append(&mut found);
                                    }
                                    let mut arch_srts = Vec::new();
                                    collect_srt_files_recursive(&imp.folder, &mut arch_srts);
                                    collected.extend(arch_srts);
                                    extracted_roots.push(imp.folder);
                                }
                            }
                        } else {
                            collected.push(item);
                        }
                    }
                    if collected.len() > MAX_MKV_INPUTS * 4 {
                        return Err(invalid("Bir işlemde en fazla 100 MKV dosyası analiz edilebilir."));
                    }
                }
                if collected.is_empty() {
                    return Err(invalid("Bırakılan kaynaklarda MKV veya SRT dosyası bulunamadı."));
                }
                collected
            }
            DroppedMkvKind::Folder(selected) => {
                jobs.update_detail(&active_job_id, "Klasör ve içindeki arşivler taranıyor…");
                let mut found = mkvs_in_folder_with_archives(&app, &selected, optional_rar_tools.as_deref(), &worker_cancel)
                    .unwrap_or_default();
                let mut dir_srts = Vec::new();
                collect_srt_files_recursive(&selected, &mut dir_srts);
                found.extend(dir_srts);
                extracted_roots.push(selected);
                found
            }
            DroppedMkvKind::Zip(source) => {
                jobs.update_detail(&active_job_id, "ZIP arşivi açılıyor…");
                let extracted = import_mkv_archive(&app, &source, None, &worker_cancel)
                    .map(|i| i.folder)
                    .or_else(|e| {
                        if let Some(tools) = optional_rar_tools.as_deref() {
                            import_mkv_archive(&app, &source, Some(tools), &worker_cancel).map(|i| i.folder)
                        } else {
                            Err(e)
                        }
                    })?;
                if worker_cancel.load(Ordering::Acquire) {
                    let _ = fs::remove_dir_all(&extracted);
                    return Err(job_cancelled_error());
                }
                jobs.update_detail(&active_job_id, "Açılan ZIP klasörü taranıyor…");
                let mut found = mkvs_in_folder(&extracted, &worker_cancel).unwrap_or_default();
                let mut arch_srts = Vec::new();
                collect_srt_files_recursive(&extracted, &mut arch_srts);
                found.extend(arch_srts);
                extracted_roots.push(extracted);
                found
            }
            DroppedMkvKind::Rar { source, tools } => {
                jobs.update_detail(&active_job_id, "RAR arşivi açılıyor…");
                let extracted = import_mkv_archive(&app, &source, Some(&tools), &worker_cancel)?.folder;
                if worker_cancel.load(Ordering::Acquire) {
                    let _ = fs::remove_dir_all(&extracted);
                    return Err(job_cancelled_error());
                }
                jobs.update_detail(&active_job_id, "Açılan RAR klasörü taranıyor…");
                let mut found = mkvs_in_folder(&extracted, &worker_cancel).unwrap_or_default();
                let mut arch_srts = Vec::new();
                collect_srt_files_recursive(&extracted, &mut arch_srts);
                found.extend(arch_srts);
                extracted_roots.push(extracted);
                found
            }
        };
        if worker_cancel.load(Ordering::Acquire) {
            return Err(job_cancelled_error());
        }
        let mut mkv_files = Vec::new();
        let mut srt_files = Vec::new();
        let mut other_video_exts: Vec<String> = Vec::new();
        for source in files {
            let ext = source
                .extension()
                .and_then(|p| p.to_str())
                .map(|p| p.to_ascii_lowercase());
            match ext.as_deref() {
                Some("srt") => srt_files.push(source),
                Some("mkv") => mkv_files.push(source),
                Some(e @ ("mp4" | "m4v" | "avi" | "mov" | "wmv" | "ts" | "webm" | "flv" | "mpg" | "mpeg")) => {
                    let upper = e.to_ascii_uppercase();
                    if !other_video_exts.contains(&upper) {
                        other_video_exts.push(upper);
                    }
                }
                _ => {}
            }
        }
        srt_files.sort_by_key(|p| p.to_string_lossy().to_ascii_lowercase());
        srt_files.dedup();
        mkv_files.sort_by_key(|p| p.to_string_lossy().to_ascii_lowercase());
        mkv_files.dedup();

        // If only SRTs were dropped (e.g. a subtitle ZIP/RAR/SRT drop) and MKVs are already loaded,
        // automatically match & attach those SRTs to the loaded MKV files!
        if mkv_files.is_empty() && !srt_files.is_empty() {
            if existing_mkvs.is_empty() {
                if !other_video_exts.is_empty() {
                    return Err(invalid(&format!(
                        "Klasörde MKV dosyası bulunamadı ({} bulundu). MKV Merkezi yalnızca .mkv dosyalarını işler.",
                        other_video_exts.join("/")
                    )));
                }
                return Err(invalid("Önce MKV dosyalarını ekleyin, ardından harici altyazı (.srt / .zip / .rar) bırakın."));
            }
            let root_for_rel = extracted_roots.first().map(|p| p.as_path()).unwrap_or_else(|| Path::new(""));
            let allow_fallback = existing_mkvs.len() == 1;
            let mut matched = Vec::new();
            for (fid, mkv_path) in &existing_mkvs {
                if let Some(best) = pick_best_srt_for_mkv(mkv_path, &srt_files, root_for_rel, allow_fallback) {
                    if let Ok((p, name, sha, lang)) = validate_and_stage_srt(&best) {
                        matched.push((*fid, p, name, sha, lang));
                    }
                }
            }
            if matched.is_empty() && existing_mkvs.len() > 1 {
                let non_hi: Vec<PathBuf> = srt_files.iter().filter(|p| !is_hi_or_sdh_name(p)).cloned().collect();
                let pool = if non_hi.len() == existing_mkvs.len() { &non_hi } else { &srt_files };
                if pool.len() == existing_mkvs.len() {
                    for ((fid, _), srt_p) in existing_mkvs.iter().zip(pool.iter()) {
                        if let Ok((p, name, sha, lang)) = validate_and_stage_srt(srt_p) {
                            matched.push((*fid, p, name, sha, lang));
                        }
                    }
                }
            }
            if matched.is_empty() {
                return Err(invalid("Bırakılan altyazılar mevcut MKV bölümleriyle eşleştirilemedi."));
            }
            return Ok(DropWorkerOutcome::StagedOnly(matched));
        }

        if mkv_files.is_empty() {
            return Err(failure("Bırakılan kaynaklarda MKV dosyası bulunamadı."));
        }
        let paired_srts = pair_srts_to_mkvs(&mkv_files, &srt_files);
        let total = mkv_files.len();
        let _tool = verify_mkvmerge(&folder)?;
        let analyzed = mkv_files.into_iter().zip(paired_srts).enumerate().map(|(index, (source, paired_srt))| {
            if worker_cancel.load(Ordering::Acquire) { return Err(job_cancelled_error()); }
            let name = source.file_name().and_then(|name| name.to_str())
                .ok_or_else(|| failure("Geçerli bir MKV dosyası bırakın."))?.to_owned();
            jobs.update_detail(&active_job_id, &format!("{}/{} · {name}", index + 1, total));
            let root = source.parent().ok_or_else(|| failure("MKV klasörü okunamadı."))?;
            let report = inspect_mkvmerge(&folder, root, &name, &worker_cancel)
                .map_err(|cause| match cause {
                    crate::media::InspectionError::Process(crate::media::ToolProcessError::Cancelled) => job_cancelled_error(),
                    _ => failure(&format!("{name} analiz edilemedi.")),
                })?;
            let sub_plan = plan_subtitles(&report);
            let duration = report.raw.pointer("/container/properties/duration")
                .and_then(serde_json::Value::as_u64).map(|value| value / 1_000_000_000);
            Ok((source, name, report.tracks, duration, sub_plan, paired_srt))
        }).collect::<Result<Vec<_>, AppError>>()?;
        Ok(DropWorkerOutcome::Analyzed(analyzed))
    }).await.map_err(|_| failure("MKV analizi yarıda kesildi.")).and_then(|value| value);

    let outcome = match result {
        Ok(_) if cancel.load(Ordering::Acquire) => {
            let error = job_cancelled_error();
            jobs.finish_job(&job_id, "cancelled", &error.message);
            return Err(error);
        }
        Ok(outcome) => outcome,
        Err(error) => {
            jobs.finish_job(&job_id,
                if error.code == ErrorCode::Cancelled { "cancelled" } else { "failed" }, &error.message);
            return Err(error);
        }
    };

    match outcome {
        DropWorkerOutcome::StagedOnly(staged_items) => {
            let mut staged_map = state.staged_srt.lock().map_err(|_| {
                let error = failure("Harici SRT seçimi saklanamadı.");
                jobs.finish_job(&job_id, "failed", &error.message);
                error
            })?;
            let mut out = Vec::with_capacity(staged_items.len());
            for (fid, srt_path, srt_name, srt_sha, srt_lang) in staged_items {
                staged_map.insert(fid, (srt_path, srt_sha));
                out.push(MkvAnalysis {
                    file_id: fid,
                    name: String::new(),
                    tracks: Vec::new(),
                    duration_seconds: None,
                    file_size_bytes: None,
                    subtitle_plan: SubtitlePlan {
                        kept: Vec::new(),
                        removed: Vec::new(),
                        unclear: Vec::new(),
                        default_id: None,
                    },
                    staged_srt_name: Some(srt_name),
                    staged_srt_language: Some(srt_lang),
                });
            }
            jobs.finish_job(&job_id, "done", &format!("{} harici altyazı eşleştirildi.", out.len()));
            Ok(out)
        }
        DropWorkerOutcome::Analyzed(inspected) => {
            let mut map = state.selected_files.lock().map_err(|_| {
                let error = failure("MKV seçimi saklanamadı.");
                jobs.finish_job(&job_id, "failed", &error.message);
                error
            })?;
            let mut staged_map = state.staged_srt.lock().map_err(|_| {
                let error = failure("Harici SRT seçimi saklanamadı.");
                jobs.finish_job(&job_id, "failed", &error.message);
                error
            })?;
            let mut out = Vec::with_capacity(inspected.len());
            for (source, name, tracks, duration_seconds, subtitle_plan, paired_srt) in inspected {
                let id = state.next_id.fetch_add(1, Ordering::Relaxed) + 1;
                let file_size_bytes = fs::metadata(&source).ok().map(|m| m.len());
                map.insert(id, source);
                let (staged_srt_name, staged_srt_language) = if let Some((srt_path, srt_name, srt_sha, srt_lang)) = paired_srt {
                    staged_map.insert(id, (srt_path, srt_sha));
                    (Some(srt_name), Some(srt_lang))
                } else {
                    (None, None)
                };
                out.push(MkvAnalysis { file_id: id, name, tracks, duration_seconds, file_size_bytes, subtitle_plan, staged_srt_name, staged_srt_language });
            }
            jobs.finish_job(&job_id, "done", &format!("{} MKV dosyası analiz edildi.", out.len()));
            Ok(out)
        }
    }
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct MatchedEmbedSubtitleDto {
    pub file_id: u32,
    pub file_name: String,
    pub sha256: String,
    pub language: String,
}

#[derive(Clone, Debug, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct StagedEmbedSubtitleDto {
    pub file_name: String,
    pub sha256: String,
    pub language: String,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub matched_items: Vec<MatchedEmbedSubtitleDto>,
}

fn collect_srt_files_recursive(dir: &Path, out: &mut Vec<PathBuf>) {
    let Ok(entries) = fs::read_dir(dir) else { return };
    for entry in entries.flatten() {
        let p = entry.path();
        if p.is_dir() {
            collect_srt_files_recursive(&p, out);
        } else if p.is_file()
            && p.extension()
                .and_then(|e| e.to_str())
                .is_some_and(|e| e.eq_ignore_ascii_case("srt"))
        {
            out.push(p);
        }
    }
}

fn is_hi_or_sdh_name(path: &Path) -> bool {
    let lower = path
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("")
        .to_ascii_lowercase();
    lower
        .split(|c: char| !c.is_alphanumeric())
        .any(|t| matches!(t, "hi" | "sdh" | "cc"))
}

fn srt_relative_match_text(extracted_root: &Path, srt_path: &Path) -> String {
    srt_path
        .strip_prefix(extracted_root)
        .unwrap_or(srt_path)
        .to_string_lossy()
        .replace('\\', "/")
}

fn extract_episode_number_only(text: &str) -> Option<u32> {
    let re = regex::Regex::new(r"(?i)(?:^|[^a-z0-9])(?:e|ep|episode|bolum|bölüm|part)[\s._-]*(\d{1,3})(?:[^0-9]|$)").ok()?;
    if let Some(c) = re.captures(text) {
        return c.get(1)?.as_str().parse::<u32>().ok();
    }
    let stem = Path::new(text).file_stem().and_then(|s| s.to_str()).unwrap_or(text);
    if stem.chars().all(|c| c.is_ascii_digit()) && !stem.is_empty() && stem.len() <= 3 {
        return stem.parse::<u32>().ok();
    }
    None
}

fn extract_season_episode_from_text(text: &str) -> Option<(String, String)> {
    static SE_RE: std::sync::OnceLock<regex::Regex> = std::sync::OnceLock::new();
    let re = SE_RE.get_or_init(|| {
        regex::Regex::new(r"(?i)(?:s(\d{1,2})[\s._-]*e(\d{1,3})|(\d{1,2})x(\d{1,3}))").unwrap()
    });
    if let Some(c) = re.captures(text) {
        let s = c.get(1).or_else(|| c.get(3)).map(|m| m.as_str()).unwrap_or("").trim_start_matches('0').to_owned();
        let e = c.get(2).or_else(|| c.get(4)).map(|m| m.as_str()).unwrap_or("").trim_start_matches('0').to_owned();
        if !s.is_empty() && !e.is_empty() {
            return Some((s, e));
        }
    }
    static SEP_S_RE: std::sync::OnceLock<regex::Regex> = std::sync::OnceLock::new();
    static SEP_E_RE: std::sync::OnceLock<regex::Regex> = std::sync::OnceLock::new();
    let s_re = SEP_S_RE.get_or_init(|| {
        regex::Regex::new(r"(?i)(?:^|[^a-z0-9])(?:season|sezon|s)[\s._-]*(\d{1,2})(?:[^0-9]|$)").unwrap()
    });
    let e_re = SEP_E_RE.get_or_init(|| {
        regex::Regex::new(r"(?i)(?:^|[^a-z0-9])(?:episode|bolum|bölüm|ep|e)[\s._-]*(\d{1,3})(?:[^0-9]|$)").unwrap()
    });
    if let (Some(sc), Some(ec)) = (s_re.captures(text), e_re.captures(text)) {
        let s = sc.get(1).map(|m| m.as_str()).unwrap_or("").trim_start_matches('0').to_owned();
        let e = ec.get(1).map(|m| m.as_str()).unwrap_or("").trim_start_matches('0').to_owned();
        if !s.is_empty() && !e.is_empty() {
            return Some((s, e));
        }
    }
    None
}

fn pick_best_srt_for_mkv(
    mkv: &Path,
    srts: &[PathBuf],
    extracted_root: &Path,
    allow_fallback_first: bool,
) -> Option<PathBuf> {
    if srts.is_empty() {
        return None;
    }
    let mkv_stem = mkv
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("")
        .to_ascii_lowercase();
    let exact_matches: Vec<&PathBuf> = srts
        .iter()
        .filter(|p| {
            let s = p.file_stem().and_then(|x| x.to_str()).unwrap_or("").to_ascii_lowercase();
            s == mkv_stem || s.starts_with(&format!("{mkv_stem}."))
        })
        .collect();
    if !exact_matches.is_empty() {
        return Some(
            exact_matches
                .iter()
                .find(|p| !is_hi_or_sdh_name(p))
                .copied()
                .unwrap_or(exact_matches[0])
                .clone(),
        );
    }
    let mkv_ep = extract_season_episode_from_text(&mkv_stem);
    if let Some(target_ep) = mkv_ep.as_ref() {
        // Match against relative path inside archive (filename + subfolders, excluding temp root)
        let ep_matches: Vec<&PathBuf> = srts
            .iter()
            .filter(|p| {
                let rel = srt_relative_match_text(extracted_root, p);
                extract_season_episode_from_text(&rel).as_ref() == Some(target_ep)
            })
            .collect();
        if !ep_matches.is_empty() {
            return Some(
                ep_matches
                    .iter()
                    .find(|p| !is_hi_or_sdh_name(p))
                    .copied()
                    .unwrap_or(ep_matches[0])
                    .clone(),
            );
        }
        // Tier 3: match by episode number alone (e.g. "Episode 02/sub.srt" or "02.srt")
        if let Ok(target_ep_num) = target_ep.1.parse::<u32>() {
            let by_num: Vec<&PathBuf> = srts
                .iter()
                .filter(|p| {
                    let rel = srt_relative_match_text(extracted_root, p);
                    extract_episode_number_only(&rel) == Some(target_ep_num)
                })
                .collect();
            if !by_num.is_empty() {
                return Some(
                    by_num
                        .iter()
                        .find(|p| !is_hi_or_sdh_name(p))
                        .copied()
                        .unwrap_or(by_num[0])
                        .clone(),
                );
            }
        }
    }
    if allow_fallback_first {
        return Some(
            srts.iter()
                .find(|p| !is_hi_or_sdh_name(p))
                .unwrap_or(&srts[0])
                .clone(),
        );
    }
    None
}

fn parse_srt_lenient_for_embed(raw: &[u8]) -> Result<Vec<crate::subtitle::Cue>, AppError> {
    if let Ok((cues, _)) = crate::subtitle::parse_srt_bytes(raw) {
        return Ok(cues);
    }
    let text = String::from_utf8_lossy(raw);
    let cleaned = text.trim_start_matches('\u{feff}');
    let mut cues = Vec::new();
    let lines: Vec<&str> = cleaned.lines().collect();
    let mut i = 0;
    while i < lines.len() {
        if lines[i].contains("-->") {
            let mut body = Vec::new();
            i += 1;
            while i < lines.len() && !lines[i].trim().is_empty() {
                body.push(lines[i].trim());
                i += 1;
            }
            cues.push(crate::subtitle::Cue {
                start: 0,
                end: 1000,
                text: body.join("\n"),
            });
        } else {
            i += 1;
        }
    }
    if cues.is_empty() {
        return Err(invalid("Seçilen dosya geçerli SRT zaman satırları içermiyor."));
    }
    Ok(cues)
}

fn validate_and_stage_srt(srt_path: &Path) -> Result<(PathBuf, String, String, String), AppError> {
    let name = srt_path
        .file_name()
        .and_then(|n| n.to_str())
        .ok_or_else(|| invalid("Geçersiz altyazı dosya adı."))?
        .to_owned();
    let root = srt_path
        .parent()
        .filter(|p| p.is_absolute())
        .ok_or_else(|| invalid("Altyazı klasörü okunamadı."))?;
    let _lease = open_existing_file(root, &name)
        .map_err(|_| invalid("Harici SRT dosyası açılamadı."))?;
    let raw = fs::read(srt_path).map_err(|_| failure("Harici SRT okunamadı."))?;
    let cues = parse_srt_lenient_for_embed(&raw)?;
    let lang = detect_srt_language(&name, &cues);
    let sha = sha256_bytes(&raw);
    Ok((srt_path.to_path_buf(), name, sha, lang))
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn select_release_mkv_embed_srt<R: Runtime>(
    app: tauri::AppHandle<R>,
    window: WebviewWindow<R>,
    file_id: u32,
    state: State<'_, ReleaseMkvTools>,
    rar_state: State<'_, super::archive::ReleaseRarTools>,
    same_name: Option<bool>,
    all_file_ids: Option<Vec<u32>>,
) -> Result<StagedEmbedSubtitleDto, AppError> {
    let mkv = state.lookup_file(file_id)?;
    let target_ids = all_file_ids.unwrap_or_else(|| vec![file_id]);
    let target_mkvs: Vec<(u32, PathBuf)> = target_ids
        .into_iter()
        .filter_map(|id| state.lookup_file(id).ok().map(|p| (id, p)))
        .collect();
    let picked = if same_name.unwrap_or(false) {
        mkv.with_extension("srt")
    } else {
        super::folder_picker::pick_file(window).await?
    };
    let ext = picked
        .extension()
        .and_then(|e| e.to_str())
        .map(|e| e.to_ascii_lowercase())
        .unwrap_or_default();
    let rar_tools_opt = if matches!(ext.as_str(), "rar" | "7z") {
        Some(super::archive::rar_tools(&rar_state)?)
    } else {
        super::archive::rar_tools(&rar_state).ok()
    };

    let staged_list = tauri::async_runtime::spawn_blocking(move || {
        let cancel = AtomicBool::new(false);
        if ext == "srt" {
            let one = validate_and_stage_srt(&picked)?;
            return Ok::<_, AppError>(vec![(file_id, one.0, one.1, one.2, one.3)]);
        }
        let extracted = match ext.as_str() {
            "zip" => super::archive::import_zip_at_with_cancel(&app, &picked, &cancel)
                .map(|i| i.folder)
                .or_else(|e| {
                    if let Some(ref tools) = rar_tools_opt {
                        super::archive::import_rar_at_with_cancel(&app, &picked, tools, &cancel).map(|i| i.folder)
                    } else {
                        Err(e)
                    }
                })?,
            "rar" | "7z" => {
                let tools = rar_tools_opt.ok_or_else(|| invalid("RAR/7Z açmak için 7-Zip aracı bulunamadı."))?;
                super::archive::import_rar_at_with_cancel(&app, &picked, &tools, &cancel)?.folder
            }
            _ => return Err(invalid("Gömülecek dosya .srt, .zip, .rar veya .7z uzantılı olmalı.")),
        };
        let mut srts = Vec::new();
        collect_srt_files_recursive(&extracted, &mut srts);
        srts.sort();
        if srts.is_empty() {
            return Err(invalid("Seçilen arşiv içinde .srt altyazı dosyası bulunamadı."));
        }
        let mut out = Vec::new();
        let allow_fallback = target_mkvs.len() == 1;
        for (fid, mkv_path) in &target_mkvs {
            if let Some(best) = pick_best_srt_for_mkv(mkv_path, &srts, &extracted, allow_fallback) {
                if let Ok((p, name, sha, lang)) = validate_and_stage_srt(&best) {
                    out.push((*fid, p, name, sha, lang));
                }
            }
        }
        // Tier 4: 1-to-1 sorted fallback when archive has same number of non-HI (or total) SRTs as MKVs
        if out.is_empty() && target_mkvs.len() > 1 {
            let non_hi: Vec<PathBuf> = srts.iter().filter(|p| !is_hi_or_sdh_name(p)).cloned().collect();
            let pool = if non_hi.len() == target_mkvs.len() { &non_hi } else { &srts };
            if pool.len() == target_mkvs.len() {
                for ((fid, _), srt_p) in target_mkvs.iter().zip(pool.iter()) {
                    if let Ok((p, name, sha, lang)) = validate_and_stage_srt(srt_p) {
                        out.push((*fid, p, name, sha, lang));
                    }
                }
            }
        }
        if out.is_empty() {
            // Fallback to active file if episode codes didn't match
            if let Some(best) = pick_best_srt_for_mkv(&mkv, &srts, &extracted, true) {
                let (p, name, sha, lang) = validate_and_stage_srt(&best)?;
                out.push((file_id, p, name, sha, lang));
            }
        }
        if out.is_empty() {
            return Err(invalid("Arşiv içindeki .srt dosyaları doğrulanamadı."));
        }
        Ok(out)
    })
    .await
    .map_err(|_| failure("Harici SRT doğrulanamadı."))??;

    {
        let mut guard = state
            .staged_srt
            .lock()
            .map_err(|_| failure("Harici SRT seçimi saklanamadı."))?;
        for (fid, full_path, _, sha, _) in &staged_list {
            guard.insert(*fid, (full_path.clone(), sha.clone()));
        }
    }

    let primary = staged_list
        .iter()
        .find(|(fid, ..)| *fid == file_id)
        .unwrap_or(&staged_list[0]);
    let matched_items: Vec<MatchedEmbedSubtitleDto> = staged_list
        .iter()
        .map(|(fid, _, fname, sha, lang)| MatchedEmbedSubtitleDto {
            file_id: *fid,
            file_name: fname.clone(),
            sha256: sha.clone(),
            language: lang.clone(),
        })
        .collect();

    Ok(StagedEmbedSubtitleDto {
        file_name: primary.2.clone(),
        sha256: primary.3.clone(),
        language: primary.4.clone(),
        matched_items,
    })
}

#[tauri::command]
pub async fn match_folder_subtitles_for_mkv<R: Runtime>(
    window: WebviewWindow<R>,
    file_id: u32,
    state: State<'_, ReleaseMkvTools>,
    all_file_ids: Option<Vec<u32>>,
) -> Result<StagedEmbedSubtitleDto, AppError> {
    let mkv = state.lookup_file(file_id)?;
    let target_ids = all_file_ids.unwrap_or_else(|| vec![file_id]);
    let target_mkvs: Vec<(u32, PathBuf)> = target_ids
        .into_iter()
        .filter_map(|id| state.lookup_file(id).ok().map(|p| (id, p)))
        .collect();
    let folder = super::folder_picker::pick_folder(window).await?;
    let staged_list = tauri::async_runtime::spawn_blocking(move || {
        let mut srts = Vec::new();
        collect_srt_files_recursive(&folder, &mut srts);
        srts.sort();
        if srts.is_empty() {
            return Err(invalid("Seçilen klasörde .srt altyazı dosyası bulunamadı."));
        }
        let mut out = Vec::new();
        let allow_fallback = target_mkvs.len() == 1;
        for (fid, mkv_path) in &target_mkvs {
            if let Some(best) = pick_best_srt_for_mkv(mkv_path, &srts, &folder, allow_fallback)
                && let Ok((p, name, sha, lang)) = validate_and_stage_srt(&best)
            {
                out.push((*fid, p, name, sha, lang));
            }
        }
        if out.is_empty() && target_mkvs.len() > 1 {
            let non_hi: Vec<PathBuf> = srts.iter().filter(|p| !is_hi_or_sdh_name(p)).cloned().collect();
            let pool = if non_hi.len() == target_mkvs.len() { &non_hi } else { &srts };
            if pool.len() == target_mkvs.len() {
                for ((fid, _), srt_p) in target_mkvs.iter().zip(pool.iter()) {
                    if let Ok((p, name, sha, lang)) = validate_and_stage_srt(srt_p) {
                        out.push((*fid, p, name, sha, lang));
                    }
                }
            }
        }
        if out.is_empty()
            && let Some(best) = pick_best_srt_for_mkv(&mkv, &srts, &folder, true)
            && let Ok((p, name, sha, lang)) = validate_and_stage_srt(&best)
        {
            out.push((file_id, p, name, sha, lang));
        }
        if out.is_empty() {
            return Err(invalid("Klasördeki .srt dosyaları MKV bölümleriyle (SxxExx) eşleştirilemedi."));
        }
        Ok(out)
    })
    .await
    .map_err(|_| failure("Klasörden altyazı eşleştirme tamamlanamadı."))??;

    {
        let mut guard = state
            .staged_srt
            .lock()
            .map_err(|_| failure("Harici SRT seçimi saklanamadı."))?;
        for (fid, full_path, _, sha, _) in &staged_list {
            guard.insert(*fid, (full_path.clone(), sha.clone()));
        }
    }
    let primary = staged_list.iter().find(|(fid, ..)| *fid == file_id).unwrap_or(&staged_list[0]);
    let matched_items: Vec<MatchedEmbedSubtitleDto> = staged_list
        .iter()
        .map(|(fid, _, fname, sha, lang)| MatchedEmbedSubtitleDto {
            file_id: *fid,
            file_name: fname.clone(),
            sha256: sha.clone(),
            language: lang.clone(),
        })
        .collect();
    Ok(StagedEmbedSubtitleDto {
        file_name: primary.2.clone(),
        sha256: primary.3.clone(),
        language: primary.4.clone(),
        matched_items,
    })
}

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct StudioBridgeExtractDto {
    drop_id: u32,
    path: String,
    file_name: String,
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn extract_mkv_subtitle_for_studio<R: Runtime>(
    app: tauri::AppHandle<R>,
    file_id: u32,
    track_id: u64,
    state: State<'_, ReleaseMkvTools>,
    dropped: State<'_, super::archive::ArchiveDropState>,
) -> Result<StudioBridgeExtractDto, AppError> {
    let tools = state.resolve_ffmpeg()?;
    let source = state.lookup_file(file_id)?;
    let root = source.parent().filter(|p| p.is_absolute())
        .ok_or_else(|| invalid("MKV klasörü okunamadı."))?.to_path_buf();
    let name = source.file_name().and_then(|n| n.to_str())
        .ok_or_else(|| invalid("Geçersiz dosya adı."))?.to_owned();
    let stem = source.file_stem().and_then(|n| n.to_str()).unwrap_or("parca").to_owned();
    let bridge_root = app
        .path()
        .app_local_data_dir()
        .unwrap_or_else(|_| std::env::temp_dir().join("MediAsist"))
        .join("StudioBridge");
    let out_name = format!("{stem}.parca-{track_id}.srt");
    let source_for_extract = source.clone();
    let bridge_for_extract = bridge_root.clone();
    let out_name_for_extract = out_name.clone();
    tauri::async_runtime::spawn_blocking(move || {
        fs::create_dir_all(&bridge_for_extract).map_err(|_| failure("Köprü klasörü oluşturulamadı."))?;
        let out_file = bridge_for_extract.join(&out_name_for_extract);
        let _ = fs::remove_file(&out_file);
        let cancel = AtomicBool::new(false);
        extract_track_to(
            &tools,
            &root,
            &name,
            track_id,
            "SRT",
            &bridge_for_extract,
            &out_name_for_extract,
            &cancel,
        )
        .map_err(|_| failure("Altyazı parçası dışa aktarılamadı."))?;
        Ok::<PathBuf, AppError>(out_file)
    })
    .await
    .map_err(|_| failure("Altyazı parçası dışa aktarılamadı."))??;

    let out_path = bridge_root.join(&out_name);
    let notice = dropped
        .remember(&[out_path.clone(), source_for_extract])
        .ok_or_else(|| failure("Altyazı Stüdyosu aktarımı hazırlanamadı."))?;
    Ok(StudioBridgeExtractDto {
        drop_id: notice.id,
        path: out_path.to_string_lossy().into_owned(),
        file_name: out_name,
    })
}

#[tauri::command]
pub fn stage_mkv_embed_srt_path(
    file_id: u32,
    path: String,
    state: State<'_, ReleaseMkvTools>,
) -> Result<StagedEmbedSubtitleDto, AppError> {
    let _ = state.lookup_file(file_id)?;
    let srt_path = PathBuf::from(path.trim());
    if !srt_path.is_absolute() || !srt_path.is_file() {
        return Err(invalid("Düzenlenmiş SRT dosyası bulunamadı."));
    }
    let (full_path, file_name, sha256, language) = validate_and_stage_srt(&srt_path)?;
    {
        let mut guard = state
            .staged_srt
            .lock()
            .map_err(|_| failure("Harici SRT seçimi saklanamadı."))?;
        guard.insert(file_id, (full_path, sha256.clone()));
    }
    Ok(StagedEmbedSubtitleDto {
        file_name: file_name.clone(),
        sha256: sha256.clone(),
        language: language.clone(),
        matched_items: vec![MatchedEmbedSubtitleDto {
            file_id,
            file_name,
            sha256,
            language,
        }],
    })
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ReleaseRemuxRequest {
    pub kept_subtitles: Vec<MediaTrack>,
    pub default_subtitle_id: Option<u64>,
    pub default_audio_id: Option<u64>,
    pub audio_kept: Option<Vec<u64>>,
    pub track_names: Option<HashMap<u64, String>>,
    pub track_languages: Option<HashMap<u64, String>>,
    pub embed_staged_srt: bool,
    #[serde(default)]
    pub staged_srt_language: Option<String>,
    #[serde(default)]
    pub staged_srt_title: Option<String>,
    pub normalize_audio_names: bool,
    pub keep_backup: bool,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ReleaseRemuxOutcomeDto {
    pub result: RemuxResult,
    pub updated_tracks: Vec<MediaTrack>,
    pub output_path: Option<String>,
}

fn map_remux_err(err: RemuxError) -> AppError {
    match err {
        RemuxError::Process(crate::media::ToolProcessError::Cancelled) => job_cancelled_error(),
        RemuxError::InvalidSelection(m) => invalid(&m),
        RemuxError::SourceChanged => AppError {
            code: ErrorCode::Conflict,
            message: "Kaynak MKV dosyası işlem sırasında değişti; hiçbir değişiklik uygulanmadı.".into(),
            retryable: true,
        },
        RemuxError::ExternalSubtitleChanged => AppError {
            code: ErrorCode::Conflict,
            message: "Harici SRT dosyası işlem sırasında değişti; gömme iptal edildi.".into(),
            retryable: true,
        },
        RemuxError::InsufficientDiskSpace { .. } => {
            failure("Diskte güvenli remux için yeterli boş alan yok.")
        }
        RemuxError::Verification(v) => {
            failure(&format!("MKV remux doğrulaması başarısız ({v:?}); kaynak dosya korundu."))
        }
        RemuxError::Process(p) => {
            failure(&format!("MKV aracı hata döndürdü ({p:?}); kaynak dosya korundu."))
        }
        RemuxError::Io(e) => {
            failure(&format!("MKV dosya işlemi başarısız ({e}); kaynak dosya korundu."))
        }
        other => failure(&format!("MKV remux işlemi tamamlanamadı ({other:?}); kaynak dosya korundu.")),
    }
}

fn map_export_err(err: ExportError) -> AppError {
    match err {
        ExportError::Process(crate::media::ToolProcessError::Cancelled)
        | ExportError::Inspection(crate::media::InspectionError::Process(crate::media::ToolProcessError::Cancelled)) => job_cancelled_error(),
        ExportError::InvalidFormat(m) => invalid(&m),
        ExportError::BitmapSubtitleRequiresOcr => {
            invalid("Görüntü tabanlı (PGS/VobSub) altyazı metin biçimine doğrudan çıkarılamaz; Özgün altyazı (.mks) seçin.")
        }
        ExportError::TargetAlreadyExists | ExportError::TargetOverwritesSource => AppError {
            code: ErrorCode::Conflict,
            message: "Hedef dosya zaten mevcut veya kaynakla aynı; üzerine yazılmadı.".into(),
            retryable: true,
        },
        ExportError::SourceChanged => AppError {
            code: ErrorCode::Conflict,
            message: "Kaynak medya dosyası işlem sırasında değişti; çıktı yayımlanmadı.".into(),
            retryable: true,
        },
        _ => failure("Medya dışa aktarma işlemi tamamlanamadı; kaynak dosya korundu."),
    }
}

#[tauri::command]
pub async fn apply_release_mkv_remux<R: Runtime>(
    app: AppHandle<R>,
    file_id: u32,
    request: ReleaseRemuxRequest,
    confirmed: bool,
    state: State<'_, ReleaseMkvTools>,
    jobs: State<'_, ReleaseJobCenter>,
) -> Result<ReleaseRemuxOutcomeDto, AppError> {
    if !confirmed {
        return Err(invalid("MKV remux işlemini başlatmak için açık onay gerekli."));
    }
    let (delete_source_archives, archive_cleanup_mode) = app
        .path()
        .app_local_data_dir()
        .ok()
        .map(|d| crate::settings::read_archive_cleanup_prefs(&d))
        .unwrap_or((true, "permanent".to_owned()));
    let mkv_dir = state.resolve_mkvtoolnix()?;
    let source = state.lookup_file(file_id)?;
    let archive_origin = state.archive_roots.lock()
        .map_err(|_| failure("Arşiv kaynak klasörü okunamadı."))?
        .iter().find(|(extracted, _)| source.starts_with(extracted))
        .map(|(extracted, origin)| (extracted.clone(), origin.clone()));
    let staged_embed = if request.embed_staged_srt {
        state
            .staged_srt
            .lock()
            .map_err(|_| failure("Harici SRT durumu okunamadı."))?
            .get(&file_id)
            .cloned()
    } else {
        None
    };

    let file_name = source
        .file_name()
        .and_then(|n| n.to_str())
        .ok_or_else(|| invalid("Geçersiz MKV dosya adı."))?
        .to_owned();
    let root = source
        .parent()
        .filter(|p| p.is_absolute())
        .ok_or_else(|| invalid("MKV klasörü okunamadı."))?
        .to_path_buf();

    let (job_id, cancel_token) = jobs.start_job(
        &format!("MKV Remux · {file_name}"),
        "Parça düzenleme ve doğrulama yürütülüyor…",
    );

    let run_res = tauri::async_runtime::spawn_blocking(move || {
        if let Some((_, (destination, _))) = &archive_origin {
            crate::file_safety::check_destination(destination, &file_name)
                .map_err(|_| failure("Arşivin yanında aynı adlı dosya var veya hedef klasöre yazılamıyor."))?;
        }
        // If external SRT is in another folder or CP1254, stage a temporary UTF-8 BOM copy in `root`
        let mut temp_local_srt: Option<PathBuf> = None;
        let embed_plan = if let Some((srt_path, expected_sha)) = staged_embed {
            let raw = fs::read(&srt_path).map_err(|_| invalid("Harici SRT okunamadı."))?;
            if sha256_bytes(&raw) != expected_sha {
                return Err(AppError {
                    code: ErrorCode::Conflict,
                    message: "Seçilen harici SRT dosyası değişti; yeniden seçin.".into(),
                    retryable: true,
                });
            }
            let (cues, _) = crate::subtitle::parse_srt_bytes(&raw).map_err(|m| invalid(&m))?;
            let utf8_bytes = crate::subtitle::srt_bytes_utf8_bom(&cues).map_err(|m| invalid(&m))?;
            let nanos = std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap_or_default()
                .as_nanos();
            let local_name = format!(".mediasist-stage-embed-{nanos:x}.srt");
            let local_full = root.join(&local_name);
            crate::subtitle::model::exclusive_write_fsync(&local_full, &utf8_bytes)
                .map_err(|_| failure("Harici SRT geçici kopyası hazırlanamadı."))?;
            let staged_sha = sha256_bytes(&utf8_bytes);
            temp_local_srt = Some(local_full);
            Some(EmbedSubtitlePlan {
                relative_path: local_name,
                sha256: staged_sha,
                language: request.staged_srt_language.clone(),
                track_name: request.staged_srt_title.clone(),
            })
        } else {
            None
        };

        let plan = RemuxPlan {
            kept_subtitles: request.kept_subtitles,
            default_subtitle_id: request.default_subtitle_id,
            default_audio_id: request.default_audio_id,
            audio_kept: request.audio_kept,
            audio_names: request.track_names,
            track_languages: request.track_languages,
            embed_subtitle: embed_plan,
            normalize_audio_names: Some(request.normalize_audio_names),
            keep_backup: Some(request.keep_backup),
        };

        let outcome = remux_mkv(&mkv_dir, &root, &file_name, &plan, &cancel_token);
        if let Some(tmp) = temp_local_srt {
            let _ = fs::remove_file(tmp);
        }
        let remux_res = outcome.map_err(map_remux_err)?;
        let refreshed = inspect_mkvmerge(&mkv_dir, &root, &file_name, &AtomicBool::new(false))
            .map_err(|_| failure("Güncellenen MKV yeniden okunamadı."))?;
        let output_path = if let Some((extracted, (destination, source_archive))) = archive_origin {
            let cancel = AtomicBool::new(false);
            let mut output = open_existing_file(&root, &file_name)
                .map_err(|_| failure("Remux çıktısı okunamadı."))?;
            let fingerprint = output.fingerprint(&cancel)
                .map_err(|_| failure("Remux çıktısı doğrulanamadı."))?;
            drop(output);
            let nonce = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)
                .unwrap_or_default().as_nanos();
            let journal = format!(".mediasist-remux-export-{}-{nonce}.jsonl", std::process::id());
            let transfer = crate::file_safety::transfer::Transfer {
                source_root: &root,
                source: &file_name,
                target_root: &destination,
                target: &file_name,
                journal: &journal,
            };
            crate::file_safety::transfer::move_verified(transfer, &fingerprint, &cancel)
                .map_err(|_| failure(&format!("Remux çıktısı arşivin yanına taşınamadı. Geçici kaynak: {}", root.display())))?;
            let _ = fs::remove_file(root.join(journal));
            super::subtitle::prune_empty_pairing_extract(&extracted);
            let final_out = destination.join(&file_name);
            if final_out.is_file() {
                let _ = crate::settings::cleanup_source_archive_if_enabled(
                    &source_archive,
                    delete_source_archives,
                    &archive_cleanup_mode,
                );
            }
            Some(final_out)
        } else {
            None
        };
        Ok::<_, AppError>((ReleaseRemuxOutcomeDto {
            result: remux_res,
            updated_tracks: refreshed.tracks,
            output_path: output_path.as_ref().map(|path| path.display().to_string()),
        }, output_path))
    })
    .await
    .map_err(|_| failure("MKV remux görevi yarıda kesildi."))?;

    match &run_res {
        Ok((ok, path)) => {
            if let Some(path) = path {
                state.selected_files.lock().map_err(|_| failure("Güncel MKV konumu saklanamadı."))?
                    .insert(file_id, path.clone());
            }
            jobs.finish_job(
            &job_id,
            "done",
            &format!(
                "Tamamlandı ({} ses, {} altyazı parçası doğrulandı).",
                ok.result.verified_audio, ok.result.verified_subtitles
            ),
        );
        }
        Err(err) if err.code == ErrorCode::Cancelled => {
            jobs.finish_job(&job_id, "cancelled", "Kullanıcı tarafından iptal edildi; kaynak korundu.");
        }
        Err(err) => jobs.finish_job(&job_id, "failed", &err.message),
    }
    run_res.map(|(outcome, _)| outcome)
}

#[tauri::command]
pub async fn open_naming_item_in_mkv(
    source: String,
    naming_state: State<'_, super::naming::rename::DevelopmentRenameState>,
    state: State<'_, ReleaseMkvTools>,
    jobs: State<'_, ReleaseJobCenter>,
) -> Result<Vec<MkvAnalysis>, AppError> {
    let mkv_dir = state.resolve_mkvtoolnix()?;
    let file_path = naming_state
        .resolve_naming_file_path(&source)
        .ok_or_else(|| invalid("Seçilen MKV dosyası artık konumunda bulunamadı."))?;
    let name = file_path
        .file_name()
        .and_then(|n| n.to_str())
        .ok_or_else(|| invalid("Geçersiz MKV dosya adı."))?
        .to_owned();
    let root = file_path
        .parent()
        .filter(|p| p.is_absolute())
        .ok_or_else(|| invalid("MKV klasörü okunamadı."))?
        .to_path_buf();
    let (job_id, cancel) = jobs.start_job(&format!("MKV analizi · {name}"), "Parçalar okunuyor…");
    let worker_cancel = cancel.clone();
    let name_clone = name.clone();
    let res = tauri::async_runtime::spawn_blocking(move || {
        let _tool = verify_mkvmerge(&mkv_dir)?;
        let report = inspect_mkvmerge(&mkv_dir, &root, &name_clone, &worker_cancel)
            .map_err(|_| failure(&format!("{name_clone} analiz edilemedi.")))?;
        let sub_plan = plan_subtitles(&report);
        let duration = report
            .raw
            .pointer("/container/properties/duration")
            .and_then(serde_json::Value::as_u64)
            .map(|v| v / 1_000_000_000);
        Ok::<_, AppError>((report.tracks, duration, sub_plan))
    })
    .await
    .map_err(|_| failure("MKV analizi yarıda kesildi."))?;

    let (tracks, duration_seconds, subtitle_plan) = match res {
        Ok(data) => data,
        Err(err) => {
            jobs.finish_job(&job_id, "failed", &err.message);
            return Err(err);
        }
    };
    let id = state.next_id.fetch_add(1, Ordering::Relaxed) + 1;
    let file_size_bytes = fs::metadata(&file_path).ok().map(|m| m.len());
    state
        .selected_files
        .lock()
        .map_err(|_| failure("MKV seçimi saklanamadı."))?
        .insert(id, file_path);
    jobs.finish_job(&job_id, "done", &format!("{name} analiz edildi."));
    Ok(vec![MkvAnalysis {
        file_id: id,
        name,
        tracks,
        duration_seconds,
        file_size_bytes,
        subtitle_plan,
        staged_srt_name: None,
        staged_srt_language: None,
    }])
}

#[tauri::command]
pub fn open_release_mkv_folder(
    file_id: u32,
    state: State<'_, ReleaseMkvTools>,
) -> Result<(), AppError> {
    let source = state.lookup_file(file_id)?;
    let folder = source
        .parent()
        .filter(|p| p.is_dir())
        .ok_or_else(|| invalid("MKV klasörü bulunamadı."))?;
    std::process::Command::new("explorer.exe")
        .arg(folder)
        .spawn()
        .map_err(|_| failure("Klasör Gezgin'de açılamadı."))?;
    Ok(())
}

#[tauri::command]
pub async fn sync_release_mkv_title<R: Runtime>(
    app: AppHandle<R>,
    file_id: u32,
    state: State<'_, ReleaseMkvTools>,
    jobs: State<'_, ReleaseJobCenter>,
) -> Result<TitleSyncResult, AppError> {
    let keep_backup = app
        .path()
        .app_local_data_dir()
        .ok()
        .map(|d| d.join("Ayarlar").join("uygulama.json"))
        .filter(|p| p.is_file())
        .map(|p| crate::settings::load_preferences(&p).mkv_backup)
        .unwrap_or(false);
    let mkv_dir = state.resolve_mkvtoolnix()?;
    let source = state.lookup_file(file_id)?;
    let file_name = source
        .file_name()
        .and_then(|n| n.to_str())
        .ok_or_else(|| invalid("Geçersiz MKV dosya adı."))?
        .to_owned();
    let root = source
        .parent()
        .filter(|p| p.is_absolute())
        .ok_or_else(|| invalid("MKV klasörü okunamadı."))?
        .to_path_buf();

    let (job_id, cancel_token) = jobs.start_job(
        &format!("MKV İç Başlık Eşitleme · {file_name}"),
        "mkvpropedit çalıştırılıyor…",
    );
    let res = tauri::async_runtime::spawn_blocking(move || {
        sync_internal_title_with_backup(&mkv_dir, &root, &file_name, keep_backup, &cancel_token)
            .map_err(|_| failure("MKV iç başlığı eşitlenemedi; kaynak korundu."))
    })
    .await
    .map_err(|_| failure("Başlık eşitleme görevi yarıda kesildi."))?;

    match &res {
        Ok(ok) => jobs.finish_job(&job_id, "done", &format!("Başlık eşitlendi: {}", ok.title)),
        Err(err) => jobs.finish_job(&job_id, "failed", &err.message),
    }
    res
}

fn extension_for_export_format(format_name: &str) -> &'static str {
    match format_name {
        "MP3" => "mp3",
        "WAV" => "wav",
        "FLAC" => "flac",
        "AAC / M4A" | "AAC" | "M4A" => "m4a",
        "Özgün ses" => "mka",
        "MP4" => "mp4",
        "MKV" | "Özgün görüntü" => "mkv",
        "AVI" => "avi",
        "MPEG" => "mpeg",
        "Opus" => "opus",
        "AC3" => "ac3",
        "SRT" => "srt",
        "ASS" => "ass",
        "WebVTT" => "vtt",
        "Özgün altyazı" => "mks",
        _ => "mkv",
    }
}

#[tauri::command]
pub async fn extract_release_mkv_track<R: Runtime>(
    window: WebviewWindow<R>,
    file_id: u32,
    track_id: u64,
    format_name: String,
    state: State<'_, ReleaseMkvTools>,
    jobs: State<'_, ReleaseJobCenter>,
) -> Result<ExportResult, AppError> {
    let ffmpeg_dir = state.resolve_ffmpeg()?;
    let source = state.lookup_file(file_id)?;
    let file_name = source
        .file_name()
        .and_then(|n| n.to_str())
        .ok_or_else(|| invalid("Geçersiz MKV dosya adı."))?
        .to_owned();
    let stem = source
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("parca");
    let root = source
        .parent()
        .filter(|p| p.is_absolute())
        .ok_or_else(|| invalid("MKV klasörü okunamadı."))?
        .to_path_buf();

    let ext = extension_for_export_format(&format_name);
    let default_out = format!("{stem}.parca-{track_id}.{ext}");
    let picked_out = super::folder_picker::pick_save_path(window, ext, &default_out).await?;
    let output_root = picked_out.parent().filter(|p| p.is_absolute())
        .ok_or_else(|| invalid("Hedef klasör okunamadı."))?.to_path_buf();
    let out_name = picked_out
        .file_name()
        .and_then(|n| n.to_str())
        .ok_or_else(|| invalid("Geçersiz çıktı dosya adı."))?
        .to_owned();

    let (job_id, cancel_token) = jobs.start_job(
        &format!("MKV Parça Çıkarma · {file_name} (#{track_id})"),
        &format!("{format_name} olarak dışa aktarılıyor…"),
    );

    let res = tauri::async_runtime::spawn_blocking(move || {
        extract_track_to(
            &ffmpeg_dir,
            &root,
            &file_name,
            track_id,
            &format_name,
            &output_root,
            &out_name,
            &cancel_token,
        )
        .map(|mut out| { out.output_path = picked_out.display().to_string(); out })
        .map_err(map_export_err)
    })
    .await
    .map_err(|_| failure("Parça çıkarma görevi yarıda kesildi."))
    .and_then(|result| result);

    match &res {
        Ok(ok) => jobs.finish_job(&job_id, "done", &format!("Çıktı hazır: {}", ok.output_path)),
        Err(err) if err.code == ErrorCode::Cancelled => {
            jobs.finish_job(&job_id, "cancelled", "Parça çıkarma iptal edildi; kaynak korundu.");
        }
        Err(err) => jobs.finish_job(&job_id, "failed", &err.message),
    }
    res
}

#[derive(serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TrackExportRequest {
    track_id: u64,
    format_name: String,
}

#[derive(serde::Serialize)]
pub struct BatchExportResult {
    folder: String,
    completed: Vec<u64>,
    errors: Vec<String>,
    cancelled: bool,
}

fn run_track_exports(
    folder: &Path,
    stem: &str,
    tracks: Vec<TrackExportRequest>,
    cancel: &AtomicBool,
    mut export: impl FnMut(u64, &str, &str) -> Result<(), ExportError>,
) -> BatchExportResult {
    let mut batch = BatchExportResult {
        folder: folder.display().to_string(),
        completed: vec![],
        errors: vec![],
        cancelled: false,
    };
    for request in tracks {
        if cancel.load(Ordering::Relaxed) {
            batch.cancelled = true;
            break;
        }
        let id = request.track_id;
        let ext = extension_for_export_format(&request.format_name);
        let target = format!("{stem}.parca-{id}.{ext}");
        match export(id, &request.format_name, &target) {
            Ok(()) => batch.completed.push(id),
            Err(err) => {
                let error = map_export_err(err);
                if error.code == ErrorCode::Cancelled || cancel.load(Ordering::Relaxed) {
                    batch.cancelled = true;
                    break;
                }
                batch.errors.push(format!("#{id} {}", error.message));
            }
        }
    }
    batch
}

#[tauri::command]
pub async fn extract_release_mkv_tracks<R: Runtime>(
    window: WebviewWindow<R>,
    file_id: u32,
    tracks: Vec<TrackExportRequest>,
    state: State<'_, ReleaseMkvTools>,
    jobs: State<'_, ReleaseJobCenter>,
) -> Result<BatchExportResult, AppError> {
    let mut seen = std::collections::HashSet::new();
    if tracks.is_empty() || tracks.iter().any(|t| !seen.insert(t.track_id)) {
        return Err(invalid("Dışa aktarılacak parçaları kontrol edin."));
    }
    let tools = state.resolve_ffmpeg()?;
    let source = state.lookup_file(file_id)?;
    let root = source.parent().filter(|p| p.is_absolute())
        .ok_or_else(|| invalid("MKV klasörü okunamadı."))?.to_path_buf();
    let name = source.file_name().and_then(|n| n.to_str())
        .ok_or_else(|| invalid("Geçersiz dosya adı."))?.to_owned();
    let stem = source.file_stem().and_then(|n| n.to_str()).unwrap_or("parca").to_owned();
    let folder = super::folder_picker::pick_folder(window).await?;
    if !folder.is_absolute() || !folder.is_dir() {
        return Err(invalid("Hedef klasör okunamadı."));
    }
    let count = tracks.len();
    let (job, cancel) = jobs.start_job(&format!("Parçaları dışa aktar · {name}"), &format!("{count} parça"));
    let result = tauri::async_runtime::spawn_blocking(move || {
        run_track_exports(&folder, &stem, tracks, &cancel, |id, format, target| {
            extract_track_to(&tools, &root, &name, id, format, &folder, target, &cancel).map(|_| ())
        })
    }).await.map_err(|_| failure("Toplu dışa aktarma yarıda kesildi."));
    match &result {
        Ok(batch) => {
            let status = if batch.cancelled { "cancelled" } else if batch.errors.is_empty() { "done" } else { "failed" };
            jobs.finish_job(&job, status, &format!("{}/{count} parça kaydedildi. {}", batch.completed.len(), batch.errors.join(" ")));
        }
        Err(err) => jobs.finish_job(&job, "failed", &err.message),
    }
    result
}

#[tauri::command]
pub async fn clip_release_mkv_video<R: Runtime>(
    window: WebviewWindow<R>,
    file_id: u32,
    start_ms: u64,
    end_ms: u64,
    format_name: String,
    state: State<'_, ReleaseMkvTools>,
    jobs: State<'_, ReleaseJobCenter>,
) -> Result<ExportResult, AppError> {
    if end_ms <= start_ms {
        return Err(invalid("Bitiş zamanı başlangıç zamanından büyük olmalıdır."));
    }
    let ffmpeg_dir = state.resolve_ffmpeg()?;
    let source = state.lookup_file(file_id)?;
    let file_name = source
        .file_name()
        .and_then(|n| n.to_str())
        .ok_or_else(|| invalid("Geçersiz MKV dosya adı."))?
        .to_owned();
    let stem = source
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("kesit");
    let root = source
        .parent()
        .filter(|p| p.is_absolute())
        .ok_or_else(|| invalid("MKV klasörü okunamadı."))?
        .to_path_buf();

    let ext = if format_name == "MP4" { "mp4" } else { "mkv" };
    let default_out = format!("{stem}.kesit.{ext}");
    let picked_out = super::folder_picker::pick_save_path(window, ext, &default_out).await?;
    if picked_out.parent() != Some(root.as_path()) {
        return Err(invalid("Kesit çıktısı kaynak MKV ile aynı klasöre kaydedilmelidir."));
    }
    let out_name = picked_out
        .file_name()
        .and_then(|n| n.to_str())
        .ok_or_else(|| invalid("Geçersiz kesit dosya adı."))?
        .to_owned();

    let (job_id, cancel_token) = jobs.start_job(
        &format!("MKV Kesit Alma · {file_name}"),
        &format!("{start_ms}–{end_ms} ms aralığı dışa aktarılıyor…"),
    );

    let res = tauri::async_runtime::spawn_blocking(move || {
        clip_video(
            &ffmpeg_dir,
            &root,
            &file_name,
            start_ms,
            end_ms,
            &format_name,
            &out_name,
            &cancel_token,
        )
        .map_err(map_export_err)
    })
    .await
    .map_err(|_| failure("Kesit alma görevi yarıda kesildi."))?;

    match &res {
        Ok(ok) => jobs.finish_job(&job_id, "done", &format!("Kesit hazır: {}", ok.output_path)),
        Err(err) if err.code == ErrorCode::Cancelled => {
            jobs.finish_job(&job_id, "cancelled", "Kesit alma iptal edildi; kaynak korundu.");
        }
        Err(err) => jobs.finish_job(&job_id, "failed", &err.message),
    }
    res
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ReleaseMergeItem {
    pub file_id: u32,
    pub track_id: u64,
}

#[tauri::command]
pub async fn merge_release_mkv_tracks<R: Runtime>(
    window: WebviewWindow<R>,
    items: Vec<ReleaseMergeItem>,
    state: State<'_, ReleaseMkvTools>,
    jobs: State<'_, ReleaseJobCenter>,
) -> Result<ExportResult, AppError> {
    if items.is_empty() {
        return Err(invalid("Birleştirilecek en az bir parça seçin."));
    }
    let ffmpeg_dir = state.resolve_ffmpeg()?;
    let first_path = state.lookup_file(items[0].file_id)?;
    let root = first_path
        .parent()
        .filter(|p| p.is_absolute())
        .ok_or_else(|| invalid("MKV klasörü okunamadı."))?
        .to_path_buf();

    let mut selections = Vec::with_capacity(items.len());
    for item in items {
        let p = state.lookup_file(item.file_id)?;
        if p.parent() != Some(root.as_path()) {
            return Err(invalid("Birleştirilecek MKV dosyaları aynı klasörde olmalıdır."));
        }
        let rel = p
            .file_name()
            .and_then(|n| n.to_str())
            .ok_or_else(|| invalid("Geçersiz kaynak dosya adı."))?
            .to_owned();
        selections.push(MergeSelection {
            relative: rel,
            track_id: item.track_id,
        });
    }

    let picked_out =
        super::folder_picker::pick_save_path(window, "mkv", "Birlestirilmis.mkv").await?;
    if picked_out.parent() != Some(root.as_path()) {
        return Err(invalid("Birleştirme çıktısı kaynak MKV'lerle aynı klasöre kaydedilmelidir."));
    }
    let out_name = picked_out
        .file_name()
        .and_then(|n| n.to_str())
        .ok_or_else(|| invalid("Geçersiz çıktı dosya adı."))?
        .to_owned();

    let (job_id, cancel_token) = jobs.start_job(
        &format!("MKV Parça Birleştirme ({} parça)", selections.len()),
        "Seçilen parçalar yeni MKV içine birleştiriliyor…",
    );

    let res = tauri::async_runtime::spawn_blocking(move || {
        merge_tracks(&ffmpeg_dir, &root, &selections, &out_name, &cancel_token)
            .map_err(map_export_err)
    })
    .await
    .map_err(|_| failure("Parça birleştirme görevi yarıda kesildi."))?;

    match &res {
        Ok(ok) => jobs.finish_job(&job_id, "done", &format!("Birleştirildi: {}", ok.output_path)),
        Err(err) if err.code == ErrorCode::Cancelled => {
            jobs.finish_job(&job_id, "cancelled", "Birleştirme iptal edildi; kaynaklar korundu.");
        }
        Err(err) => jobs.finish_job(&job_id, "failed", &err.message),
    }
    res
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{file_safety::tests::TestDirectory, media::{export::extract_track, remux::sha256_file}};
    use std::collections::HashMap;
    use std::process::Command;

    #[test]
    fn batch_track_exports_keep_successes_continue_after_conflict_and_stop_on_cancel() {
        let requests = || vec![
            TrackExportRequest { track_id: 1, format_name: "MP3".into() },
            TrackExportRequest { track_id: 2, format_name: "MP3".into() },
            TrackExportRequest { track_id: 3, format_name: "SRT".into() },
        ];
        let folder = TestDirectory::new();
        let cancel = AtomicBool::new(false);
        let mut names = Vec::new();
        let result = run_track_exports(&folder.0, "Ornek", requests(), &cancel, |id, _, target| {
            names.push(target.to_owned());
            if id == 2 { Err(ExportError::TargetAlreadyExists) } else { Ok(()) }
        });
        assert_eq!(names, ["Ornek.parca-1.mp3", "Ornek.parca-2.mp3", "Ornek.parca-3.srt"]);
        assert_eq!(result.completed, vec![1, 3]);
        assert_eq!(result.errors.len(), 1);
        assert!(result.errors[0].starts_with("#2 "));
        assert!(!result.cancelled);
        let result = run_track_exports(&folder.0, "Ornek", requests(), &cancel, |id, _, _| {
            assert_eq!(id, 1);
            cancel.store(true, Ordering::Relaxed);
            Ok(())
        });
        assert_eq!(result.completed, vec![1]);
        assert!(result.cancelled);
        assert!(result.errors.is_empty());
    }

    #[test]
    fn real_mkvtoolnix_and_ffmpeg_remux_edit_embed_extract_clip_and_preserve_source_on_cancel_or_failure() {
        let Some(ffmpeg_dir) = discover_verified_tool_folder("ffmpeg", None) else {
            panic!("Expected verified FFmpeg 9.0.2 on host");
        };
        let Some(mkv_dir) = discover_verified_tool_folder("mkvtoolnix", None) else {
            panic!("Expected verified MKVToolNix 103.0 on host");
        };

        let dir = TestDirectory::new();
        let src_mkv = dir.0.join("Ornek.Dizi.S01E01.1080p.mkv");
        let eng_srt = dir.0.join("eng_in.srt");
        let tr_ext_srt = dir.0.join("Ornek.Dizi.S01E01.tr.srt");

        fs::write(
            &eng_srt,
            "1\r\n00:00:00,500 --> 00:00:02,000\r\nHello there\r\n",
        )
        .unwrap();
        fs::write(
            &tr_ext_srt,
            "\u{feff}1\r\n00:00:00,500 --> 00:00:02,000\r\nMerhaba oradakiler\r\n",
        )
        .unwrap();

        // Generate real 3-second MKV with 1 video, 2 audio tracks (eng + jpn), and 1 embedded eng subtitle
        let gen_status = Command::new(ffmpeg_dir.join("ffmpeg.exe"))
            .args([
                "-nostdin",
                "-y",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=teal:s=320x180:r=24:d=3",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:sample_rate=48000:duration=3",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=660:sample_rate=48000:duration=3",
                "-i",
            ])
            .arg(&eng_srt)
            .args([
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-map",
                "2:a:0",
                "-map",
                "3:s:0",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-c:a",
                "aac",
                "-c:s",
                "srt",
                "-metadata:s:a:0",
                "language=eng",
                "-metadata:s:a:0",
                "title=Original English",
                "-metadata:s:a:1",
                "language=jpn",
                "-metadata:s:s:0",
                "language=eng",
            ])
            .arg(&src_mkv)
            .status()
            .expect("generate fixture mkv");
        let _ = fs::remove_file(&eng_srt);
        assert!(gen_status.success(), "ffmpeg fixture generation failed");

        let cancel = AtomicBool::new(false);
        let initial_sha = sha256_file(&src_mkv).unwrap();

        // 1. Pre-cancelled remux leaves source 100% untouched and leaves zero temp/backup files
        let pre_cancelled = AtomicBool::new(true);
        let initial_report =
            inspect_mkvmerge(&mkv_dir, &dir.0, "Ornek.Dizi.S01E01.1080p.mkv", &cancel).unwrap();
        let dummy_plan = RemuxPlan {
            kept_subtitles: Vec::new(),
            default_subtitle_id: None,
            default_audio_id: None,
            audio_kept: Some(vec![1]),
            audio_names: None,
            track_languages: None,
            embed_subtitle: None,
            normalize_audio_names: Some(false),
            keep_backup: Some(false),
        };
        assert!(remux_mkv(
            &mkv_dir,
            &dir.0,
            "Ornek.Dizi.S01E01.1080p.mkv",
            &dummy_plan,
            &pre_cancelled
        )
        .is_err());
        assert_eq!(sha256_file(&src_mkv).unwrap(), initial_sha);

        // 2. Failed remux (invalid/tampered external SRT hash) aborts cleanly and preserves source SHA-256
        let bad_embed_plan = RemuxPlan {
            kept_subtitles: Vec::new(),
            default_subtitle_id: None,
            default_audio_id: None,
            audio_kept: Some(vec![1]),
            audio_names: None,
            track_languages: None,
            embed_subtitle: Some(EmbedSubtitlePlan {
                relative_path: "Ornek.Dizi.S01E01.tr.srt".into(),
                sha256: "0000000000000000000000000000000000000000000000000000000000000000".into(),
                language: None,
                track_name: None,
            }),
            normalize_audio_names: Some(false),
            keep_backup: Some(false),
        };
        assert!(matches!(
            remux_mkv(
                &mkv_dir,
                &dir.0,
                "Ornek.Dizi.S01E01.1080p.mkv",
                &bad_embed_plan,
                &cancel
            ),
            Err(RemuxError::ExternalSubtitleChanged)
        ));
        assert_eq!(sha256_file(&src_mkv).unwrap(), initial_sha);

        // 3. Real remux: keep only audio track #1, edit its language to `tur` & title to `Türkçe Dublaj`,
        // keep subtitle track #3, embed external Turkish SRT, and keep `.backup`!
        let audio_ids: Vec<u64> = initial_report
            .tracks
            .iter()
            .filter(|t| t.kind == "audio")
            .map(|t| t.id)
            .collect();
        let sub_tracks: Vec<MediaTrack> = initial_report
            .tracks
            .iter()
            .filter(|t| t.kind == "subtitles" || t.kind == "subtitle")
            .cloned()
            .collect();
        assert_eq!(audio_ids.len(), 2);
        assert_eq!(sub_tracks.len(), 1);

        let mut names = HashMap::new();
        names.insert(audio_ids[0], "Türkçe Dublaj".to_owned());
        let mut langs = HashMap::new();
        langs.insert(audio_ids[0], "tur".to_owned());

        let tr_sha = sha256_bytes(&fs::read(&tr_ext_srt).unwrap());
        let real_plan = RemuxPlan {
            kept_subtitles: sub_tracks,
            default_subtitle_id: None,
            default_audio_id: Some(audio_ids[0]),
            audio_kept: Some(vec![audio_ids[0]]),
            audio_names: Some(names),
            track_languages: Some(langs),
            embed_subtitle: Some(EmbedSubtitlePlan {
                relative_path: "Ornek.Dizi.S01E01.tr.srt".into(),
                sha256: tr_sha,
                language: None,
                track_name: None,
            }),
            normalize_audio_names: Some(false),
            keep_backup: Some(true),
        };

        let remux_out = remux_mkv(
            &mkv_dir,
            &dir.0,
            "Ornek.Dizi.S01E01.1080p.mkv",
            &real_plan,
            &cancel,
        )
        .expect("real remux succeeds");
        assert_eq!(remux_out.verified_audio, 1);
        assert_eq!(remux_out.verified_subtitles, 2);
        let backup_rel = remux_out.backup.expect("backup kept");
        assert_eq!(sha256_file(&dir.0.join(&backup_rel)).unwrap(), initial_sha);

        let post_report =
            inspect_mkvmerge(&mkv_dir, &dir.0, "Ornek.Dizi.S01E01.1080p.mkv", &cancel).unwrap();
        let post_audio = post_report
            .tracks
            .iter()
            .find(|t| t.kind == "audio")
            .unwrap();
        assert_eq!(post_audio.language.as_deref(), Some("tur"));
        assert_eq!(post_audio.name.as_deref(), Some("Türkçe Dublaj"));

        // 4. Track extraction (SRT) + Video Clip export via real FFmpeg & FFprobe without mutating MKV
        let remuxed_sha = sha256_file(&src_mkv).unwrap();
        let tr_sub_id = post_report
            .tracks
            .iter()
            .find(|t| (t.kind == "subtitles" || t.kind == "subtitle") && t.is_default)
            .unwrap()
            .id;
        let extracted = extract_track(
            &ffmpeg_dir,
            &dir.0,
            "Ornek.Dizi.S01E01.1080p.mkv",
            tr_sub_id,
            "SRT",
            "cikarilan.tr.srt",
            &cancel,
        )
        .expect("extract embedded SRT");
        assert!(extracted.bytes > 10);
        let extracted_text = fs::read_to_string(dir.0.join("cikarilan.tr.srt")).unwrap();
        assert!(extracted_text.contains("Merhaba oradakiler"));

        // A separate destination is valid; an existing target is never overwritten.
        let other = TestDirectory::new();
        let name = "Ornek.Dizi.S01E01.1080p.mkv";
        let out_name = "cikarilan.tr.srt";
        let outside = extract_track_to(&ffmpeg_dir, &dir.0, name, tr_sub_id, "SRT", &other.0, out_name, &cancel)
            .expect("extract to separately selected folder");
        assert!(outside.bytes > 10);
        let preserved = fs::read(other.0.join(out_name)).unwrap();
        assert!(matches!(extract_track_to(&ffmpeg_dir, &dir.0, name, tr_sub_id, "SRT", &other.0, out_name, &cancel),
            Err(ExportError::TargetAlreadyExists)));
        assert_eq!(fs::read(other.0.join(out_name)).unwrap(), preserved);
        assert!(fs::read_dir(&other.0).unwrap().all(|entry| !entry.unwrap().file_name().to_string_lossy().starts_with(".MediAsist-export-")));

        // Real multi-track export continues after a collision in the chosen folder.
        let batch_audio_id = post_audio.id;
        let collision = other.0.join(format!("Toplu.parca-{batch_audio_id}.mka"));
        fs::write(&collision, b"existing file").unwrap();
        let batch = run_track_exports(&other.0, "Toplu", vec![
            TrackExportRequest { track_id: batch_audio_id, format_name: "Özgün ses".into() },
            TrackExportRequest { track_id: tr_sub_id, format_name: "SRT".into() },
        ], &cancel, |id, format, target| {
            extract_track_to(&ffmpeg_dir, &dir.0, name, id, format, &other.0, target, &cancel).map(|_| ())
        });
        assert_eq!(batch.completed, vec![tr_sub_id]);
        assert_eq!(batch.errors.len(), 1);
        assert!(!batch.cancelled);
        assert_eq!(fs::read(&collision).unwrap(), b"existing file");
        assert!(fs::read_to_string(other.0.join(format!("Toplu.parca-{tr_sub_id}.srt"))).unwrap().contains("Merhaba oradakiler"));

        let clipped = clip_video(
            &ffmpeg_dir,
            &dir.0,
            "Ornek.Dizi.S01E01.1080p.mkv",
            500,
            2000,
            "MKV",
            "kesit.mkv",
            &cancel,
        )
        .expect("clip MKV");
        assert!(clipped.bytes > 100);

        // 5. Source MKV after remux was not altered by extract or clip
        assert_eq!(sha256_file(&src_mkv).unwrap(), remuxed_sha);
    }

    #[test]
    fn mkv_folder_scan_and_zip_extraction_respect_operation_center_cancellation() {
        struct GuardDir(PathBuf);
        impl Drop for GuardDir {
            fn drop(&mut self) {
                let _ = fs::remove_dir_all(&self.0);
            }
        }
        let dir = GuardDir(std::env::temp_dir().join(format!(
            "mediasist-mkv-cancel-stages-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap_or_default()
                .as_nanos()
        )));
        fs::create_dir_all(&dir.0).unwrap();
        let mkv_file = dir.0.join("Ornek.S01E01.mkv");
        fs::write(&mkv_file, b"fake-mkv-payload").unwrap();
        let mkv_sha = crate::media::remux::sha256_file(&mkv_file).unwrap();

        // 1. Folder scan stage cancellation via ReleaseJobCenter
        let jobs = ReleaseJobCenter::default();
        let (scan_job, scan_cancel) = jobs.start_job("MKV dosya analizi", "Klasör taranıyor…");
        assert!(jobs.cancel(Some(&scan_job)));
        let scan_err = mkvs_in_folder(&dir.0, &scan_cancel).unwrap_err();
        assert_eq!(scan_err.code, ErrorCode::Cancelled);
        jobs.finish_job(&scan_job, "cancelled", &scan_err.message);
        assert_eq!(crate::media::remux::sha256_file(&mkv_file).unwrap(), mkv_sha);

        // 2. ZIP extraction stage cancellation via ReleaseJobCenter
        let zip_src = dir.0.join("ornek.zip");
        // Minimal valid empty ZIP EOCD (22 bytes)
        let eocd: [u8; 22] = [
            0x50, 0x4B, 0x05, 0x06, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
        ];
        fs::write(&zip_src, eocd).unwrap();
        let zip_sha = crate::media::remux::sha256_file(&zip_src).unwrap();
        let extract_dest = dir.0.join("extracted");
        fs::create_dir_all(&extract_dest).unwrap();

        let (zip_job, zip_cancel) = jobs.start_job("MKV dosya analizi", "ZIP arşivi açılıyor…");
        assert!(jobs.cancel(Some(&zip_job)));
        let zip_err = crate::archive::media_zip::import_zip_cancellable(
            &dir.0,
            "ornek.zip",
            &extract_dest,
            &zip_cancel,
        )
        .err()
        .expect("cancelled zip extraction must fail");
        assert!(zip_err.contains("iptal"), "unexpected error: {zip_err}");
        jobs.finish_job(&zip_job, "cancelled", &zip_err);
        assert_eq!(crate::media::remux::sha256_file(&zip_src).unwrap(), zip_sha);
        assert_eq!(fs::read_dir(&extract_dest).unwrap().count(), 0);
    }
}
