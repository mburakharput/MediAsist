use crate::{
    archive::{IntegrityState, ManifestSaveError, compare_snapshot, duplicates, load_integrity_manifest,
        save_integrity_manifest, snapshot, snapshot_excluding},
    contracts::{AppError, ErrorCode},
    file_safety::{ExistingPathError, PublishError, check_destination},
};
use std::{collections::BTreeMap, path::{Path, PathBuf}, sync::{Arc, Mutex, atomic::{AtomicBool, Ordering}}};
use tauri::{Runtime, State, WebviewWindow};

const RESULT_LIMIT: usize = 10_000;

#[derive(Default)]
pub struct IntegrityJobs {
    active: Arc<Mutex<Option<Arc<AtomicBool>>>>,
    staged_root: Arc<Mutex<Option<PathBuf>>>,
}

struct IntegrityJob {
    active: Arc<Mutex<Option<Arc<AtomicBool>>>>,
    cancel: Arc<AtomicBool>,
}

impl IntegrityJobs {
    fn start(&self) -> Result<IntegrityJob, AppError> {
        let mut active = self.active.lock().map_err(|_| integrity_error("Tarama başlatılamadı."))?;
        if active.is_some() {
            return Err(integrity_error("Başka bir bütünlük denetimi çalışıyor."));
        }
        let cancel = Arc::new(AtomicBool::new(false));
        *active = Some(Arc::clone(&cancel));
        Ok(IntegrityJob { active: Arc::clone(&self.active), cancel })
    }

    fn set_staged(&self, root: Option<PathBuf>) {
        if let Ok(mut guard) = self.staged_root.lock() {
            *guard = root;
        }
    }

    fn get_staged(&self) -> Option<PathBuf> {
        self.staged_root.lock().ok().and_then(|g| g.clone()).filter(|p| p.exists())
    }
}

impl Drop for IntegrityJob {
    fn drop(&mut self) {
        if let Ok(mut active) = self.active.lock() { *active = None; }
    }
}

fn cancelled() -> AppError {
    AppError { code: ErrorCode::Cancelled, message: "Tarama durduruldu.".into(), retryable: true }
}

#[tauri::command]
pub fn cancel_archive_integrity(state: State<'_, IntegrityJobs>) -> Result<bool, AppError> {
    let active = state.active.lock().map_err(|_| integrity_error("Tarama durdurulamadı."))?;
    if let Some(cancel) = active.as_ref() { cancel.store(true, Ordering::Relaxed); }
    Ok(active.is_some())
}

#[tauri::command]
pub async fn set_archive_integrity_source<R: Runtime>(
    window: WebviewWindow<R>,
    jobs: State<'_, IntegrityJobs>,
    dropped: State<'_, super::archive::ArchiveDropState>,
    drop_id: Option<u32>,
    clear: Option<bool>,
) -> Result<Option<String>, AppError> {
    if clear == Some(true) {
        jobs.set_staged(None);
        return Ok(None);
    }
    let (root, display_name) = match drop_id {
        Some(id) => {
            let paths = dropped
                .take(id)
                .ok_or_else(|| integrity_error("Dosyaları yeniden bırakın."))?;
            let first = paths
                .into_iter()
                .next()
                .ok_or_else(|| integrity_error("Geçerli bir klasör veya dosya bırakın."))?;
            let label = first
                .file_name()
                .and_then(|n| n.to_str())
                .map(str::to_owned)
                .unwrap_or_else(|| first.to_string_lossy().into_owned());
            (first, label)
        }
        None => {
            let dir = super::folder_picker::pick_folder(window).await?;
            let label = dir
                .file_name()
                .and_then(|n| n.to_str())
                .map(str::to_owned)
                .unwrap_or_else(|| dir.to_string_lossy().into_owned());
            (dir, label)
        }
    };
    jobs.set_staged(Some(root));
    Ok(Some(display_name))
}

fn integrity_error(message: &str) -> AppError {
    AppError { code: ErrorCode::Io, message: message.into(), retryable: true }
}

fn split_manifest(path: &Path) -> Result<(&Path, &str), AppError> {
    let error = || integrity_error("Geçerli bir JSON bütünlük kaydı seçin.");
    let root = path.parent().filter(|parent| parent.is_absolute()).ok_or_else(error)?;
    let name = path.file_name().and_then(|name| name.to_str()).ok_or_else(error)?;
    if !path.extension().and_then(|extension| extension.to_str())
        .is_some_and(|extension| extension.eq_ignore_ascii_case("json")) {
        return Err(error());
    }
    Ok((root, name))
}

#[derive(serde::Serialize)]
pub struct SavedIntegrity {
    name: String,
    files: usize,
}

#[tauri::command]
pub async fn create_archive_integrity<R: Runtime>(
    window: WebviewWindow<R>,
    jobs: State<'_, IntegrityJobs>,
    dropped: State<'_, super::archive::ArchiveDropState>,
    drop_id: Option<u32>,
) -> Result<SavedIntegrity, AppError> {
    let root = match drop_id {
        Some(id) => {
            let paths = dropped
                .take(id)
                .ok_or_else(|| integrity_error("Dosyaları yeniden bırakın."))?;
            let first = paths
                .into_iter()
                .next()
                .ok_or_else(|| integrity_error("Geçerli bir klasör veya dosya bırakın."))?;
            let dir = if first.is_dir() {
                first
            } else {
                first
                    .parent()
                    .filter(|p| p.is_dir())
                    .map(Path::to_path_buf)
                    .ok_or_else(|| integrity_error("Bırakılan dosyanın klasörü okunamadı."))?
            };
            jobs.set_staged(Some(dir.clone()));
            dir
        }
        None => match jobs.get_staged() {
            Some(p) if p.is_dir() => p,
            Some(_) => return Err(integrity_error("Bütünlük kaydı oluşturmak için tek dosya yerine bir klasör seçin.")),
            None => {
                let dir = super::folder_picker::pick_folder(window.clone()).await?;
                jobs.set_staged(Some(dir.clone()));
                dir
            }
        },
    };
    let destination = super::folder_picker::pick_manifest_output(window).await?;
    let job = jobs.start()?;
    tauri::async_runtime::spawn_blocking(move || {
        let job = job;
        let (directory, name) = split_manifest(&destination)?;
        check_destination(directory, name).map_err(|error| match error {
            ExistingPathError::DestinationExists(_) => integrity_error("Bu adla bir dosya zaten var. Yeni bir kayıt adı seçin."),
            _ => integrity_error("Bütünlük kaydının hedef klasörü kullanılamadı."),
        })?;
        let snapshot = snapshot(&root, &job.cancel).map_err(|_| integrity_error("Arşiv okunamadı."))?;
        if job.cancel.load(Ordering::Relaxed) { return Err(cancelled()); }
        save_integrity_manifest(directory, name, &snapshot, &job.cancel).map_err(|error| match error {
            _ if job.cancel.load(Ordering::Relaxed) => cancelled(),
            ManifestSaveError::Incomplete => integrity_error("Bazı dosyalar okunamadı. Eksik kayıt kaydedilmedi."),
            ManifestSaveError::Publish(PublishError::Path(ExistingPathError::DestinationExists(_))) =>
                integrity_error("Bu adla bir dosya zaten var. Yeni bir kayıt adı seçin."),
            _ => integrity_error("Bütünlük kaydı kaydedilemedi."),
        })?;
        Ok(SavedIntegrity { name: name.into(), files: snapshot.records.len() })
    }).await.map_err(|_| integrity_error("Bütünlük kaydı oluşturulamadı."))?
}

#[derive(serde::Serialize)]
pub struct IntegrityRow {
    path: String,
    status: &'static str,
    bytes: String,
    sha256: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    group: Option<usize>,
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct IntegrityReport {
    counts: BTreeMap<&'static str, usize>,
    total: usize,
    issues: usize,
    rows: Vec<IntegrityRow>,
}

#[tauri::command]
pub async fn compare_archive_integrity<R: Runtime>(window: WebviewWindow<R>, jobs: State<'_, IntegrityJobs>) -> Result<IntegrityReport, AppError> {
    let root = match jobs.get_staged() {
        Some(p) if p.is_dir() => p,
        Some(_) => return Err(integrity_error("Eski kayıtla karşılaştırmak için tek dosya yerine bir klasör seçin.")),
        None => {
            let dir = super::folder_picker::pick_folder(window.clone()).await?;
            jobs.set_staged(Some(dir.clone()));
            dir
        }
    };
    let manifest = super::folder_picker::pick_file(window).await?;
    let job = jobs.start()?;
    tauri::async_runtime::spawn_blocking(move || {
        let job = job;
        let (directory, name) = split_manifest(&manifest)?;
        let baseline = load_integrity_manifest(directory, name).map_err(|message| integrity_error(&message))?;
        let canonical_root = std::fs::canonicalize(&root).unwrap_or_else(|_| root.clone());
        let canonical_manifest = std::fs::canonicalize(&manifest).unwrap_or(manifest);
        let relative_manifest = canonical_manifest.strip_prefix(canonical_root).ok()
            .and_then(Path::to_str).map(|relative| relative.replace('\\', "/"));
        let current = snapshot_excluding(&root, relative_manifest.as_deref(), &job.cancel)
            .map_err(|_| integrity_error("Arşiv okunamadı."))?;
        if current.cancelled || job.cancel.load(Ordering::Relaxed) { return Err(cancelled()); }
        let compared = compare_snapshot(&baseline, &current);
        let mut counts = BTreeMap::new();
        let mut rows = Vec::with_capacity(compared.len().min(RESULT_LIMIT));
        let total = compared.len();
        for (record, state) in compared {
            let status = match state {
                IntegrityState::Same => "Aynı",
                IntegrityState::Changed => "Değişmiş",
                IntegrityState::New => "Yeni dosya",
                IntegrityState::Missing => "Eksik",
                IntegrityState::Unreadable => "Okunamadı",
                IntegrityState::Unverified => "Doğrulanamadı",
            };
            *counts.entry(status).or_insert(0) += 1;
            if rows.len() < RESULT_LIMIT {
                rows.push(IntegrityRow { path: record.path.clone(), status, bytes: record.size.to_string(),
                    sha256: record.sha256.clone(), group: None });
            }
        }
        Ok(IntegrityReport { counts, total, issues: current.issues.len(), rows })
    }).await.map_err(|_| integrity_error("Bütünlük karşılaştırması tamamlanamadı."))?
}

#[tauri::command]
pub async fn find_archive_duplicates<R: Runtime>(window: WebviewWindow<R>, jobs: State<'_, IntegrityJobs>) -> Result<IntegrityReport, AppError> {
    let root = match jobs.get_staged() {
        Some(p) if p.is_dir() => p,
        Some(_) => return Err(integrity_error("Kopya taraması için tek dosya yerine bir klasör seçin.")),
        None => {
            let dir = super::folder_picker::pick_folder(window).await?;
            jobs.set_staged(Some(dir.clone()));
            dir
        }
    };
    let job = jobs.start()?;
    tauri::async_runtime::spawn_blocking(move || {
        let job = job;
        let result = duplicates(&root, &job.cancel).map_err(|_| integrity_error("Arşiv okunamadı."))?;
        if result.cancelled || job.cancel.load(Ordering::Relaxed) { return Err(cancelled()); }
        let total = result.groups.iter().map(|group| group.paths.len()).sum::<usize>();
        let counts = BTreeMap::from([("Aynı içerik grubu", result.groups.len()), ("Taranan dosya", result.files)]);
        let mut rows = Vec::with_capacity(RESULT_LIMIT.min(total));
        for (index, group) in result.groups.into_iter().enumerate() {
            let sha256 = crate::media::remux::hex_encode(&group.sha256);
            for path in group.paths.into_iter().take(RESULT_LIMIT - rows.len()) {
                rows.push(IntegrityRow { path, status: "Aynı içerik", bytes: group.size.to_string(),
                    sha256: sha256.clone(), group: Some(index + 1) });
            }
            if rows.len() == RESULT_LIMIT { break; }
        }
        Ok(IntegrityReport { counts, total, issues: result.issues.len(), rows })
    }).await.map_err(|_| integrity_error("Kopya taraması tamamlanamadı."))?
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct MissingSeasonRow {
    season: u64,
    total_episodes: u64,
    present_count: u64,
    missing_episodes: Vec<String>,
    present_files: Vec<String>,
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct MissingEpisodesReport {
    show_title: String,
    provider: String,
    total_present: usize,
    total_missing: usize,
    seasons: Vec<MissingSeasonRow>,
}

fn clean_radar_folder_title(raw: &str) -> String {
    let trimmed = raw.trim();
    let without_years = trimmed
        .split('(')
        .next()
        .unwrap_or(trimmed)
        .split('[')
        .next()
        .unwrap_or(trimmed)
        .trim();
    let replaced = without_years.replace(['.', '_'], " ");
    let mut parts: Vec<&str> = Vec::new();
    for tok in replaced.split_whitespace() {
        let lower = tok.to_ascii_lowercase();
        let is_season_tag = lower
            .strip_prefix('s')
            .is_some_and(|rest| !rest.is_empty() && rest.bytes().take_while(|b| b.is_ascii_digit()).count() > 0 && {
                let digits = rest.bytes().take_while(|b| b.is_ascii_digit()).count();
                digits == rest.len()
                    || rest[digits..].strip_prefix('e').is_some_and(|e| !e.is_empty() && e.bytes().all(|b| b.is_ascii_digit()))
            });
        if is_season_tag || matches!(lower.as_str(), "season" | "sezon") {
            break;
        }
        parts.push(tok);
    }
    let cleaned = if parts.is_empty() {
        replaced
    } else {
        parts.join(" ")
    };
    cleaned.trim_end_matches(['-', '–', '—', ' ']).to_owned()
}

fn radar_url_encode(input: &str) -> String {
    let mut out = String::with_capacity(input.len() * 2);
    for b in input.bytes() {
        if b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.' | b'~') {
            out.push(b as char);
        } else if b == b' ' {
            out.push_str("%20");
        } else {
            out.push_str(&format!("%{b:02X}"));
        }
    }
    out
}

#[tauri::command]
pub async fn scan_missing_episodes<R: Runtime>(
    app: tauri::AppHandle<R>,
    window: WebviewWindow<R>,
    jobs: State<'_, IntegrityJobs>,
) -> Result<MissingEpisodesReport, AppError> {
    let root = match jobs.get_staged() {
        Some(p) if p.is_dir() => p,
        Some(_) => return Err(integrity_error("Eksik bölüm radarı yalnızca dizi klasörü üzerinde çalışır. Tek dosya/arşiv yerine dizinin klasörünü bırakın.")),
        None => {
            let dir = super::folder_picker::pick_folder(window).await?;
            jobs.set_staged(Some(dir.clone()));
            dir
        }
    };
    let job = jobs.start()?;
    let tmdb_token = crate::commands::release_preferences::settings_path(&app, "tmdb.dpapi")
        .ok()
        .map(|(path, _)| crate::settings::dpapi_load_token(&path))
        .filter(|t| !t.trim().is_empty());

    tauri::async_runtime::spawn_blocking(move || {
        let job = job;
        let mut disk_episodes: BTreeMap<u64, std::collections::BTreeSet<u64>> = BTreeMap::new();
        let mut disk_files: BTreeMap<u64, std::collections::BTreeSet<String>> = BTreeMap::new();
        let mut inferred_title = root
            .file_name()
            .and_then(|n| n.to_str())
            .map(clean_radar_folder_title)
            .filter(|s| !s.is_empty())
            .unwrap_or_default();

        fn collect_videos_recursive(dir: &Path, depth: usize, out: &mut Vec<std::path::PathBuf>) {
            if depth == 0 {
                return;
            }
            let Ok(entries) = std::fs::read_dir(dir) else {
                return;
            };
            for entry in entries.flatten() {
                let path = entry.path();
                if path.is_dir() {
                    collect_videos_recursive(&path, depth - 1, out);
                } else if path.is_file() {
                    let ext = path
                        .extension()
                        .and_then(|e| e.to_str())
                        .map(|e| e.to_ascii_lowercase())
                        .unwrap_or_default();
                    if matches!(ext.as_str(), "mkv" | "mp4" | "avi" | "mov" | "m4v" | "ts" | "webm") {
                        out.push(path);
                    }
                }
            }
        }
        let mut video_files = Vec::new();
        collect_videos_recursive(&root, 4, &mut video_files);
        for video_path in video_files {
            if job.cancel.load(Ordering::Relaxed) {
                return Err(cancelled());
            }
            if let Ok(meta) = crate::naming::filename_metadata(&video_path, crate::naming::NamingKind::Dizi)
                && let (Some(s), Some(e)) = (
                    meta.get("season").and_then(|v| v.parse::<u64>().ok()),
                    meta.get("number").and_then(|v| v.parse::<u64>().ok()),
                )
            {
                if inferred_title.is_empty()
                    && let Some(t) = meta.get("title").map(|v| v.trim()).filter(|v| !v.is_empty())
                {
                    inferred_title = t.to_owned();
                }
                let rel_label = video_path
                    .strip_prefix(&root)
                    .ok()
                    .map(|p| p.to_string_lossy().replace('\\', "/"))
                    .or_else(|| video_path.file_name().and_then(|n| n.to_str()).map(str::to_owned))
                    .unwrap_or_default();
                if !rel_label.is_empty() {
                    disk_files.entry(s).or_default().insert(rel_label);
                }
                disk_episodes.entry(s).or_default().insert(e);
                if let Some(last) = meta.get("number_last").and_then(|v| v.parse::<u64>().ok())
                    && last > e
                    && last - e <= 10
                {
                    for ep in (e + 1)..=last {
                        disk_episodes.entry(s).or_default().insert(ep);
                    }
                }
            }
        }
        if disk_episodes.is_empty() {
            return Err(integrity_error("Seçilen klasörde sezon/bölüm kodlu (S01E01 vb.) video dosyası bulunamadı."));
        }
        if inferred_title.is_empty() {
            return Err(integrity_error("Dizi adı klasör veya dosya adından çıkarılamadı."));
        }

        let mut expected_seasons: BTreeMap<u64, Vec<u64>> = BTreeMap::new();
        let mut matched_title = inferred_title.clone();
        let mut provider = String::new();

        if let Some(token) = tmdb_token.as_deref() {
            let token = token.trim();
            let q = radar_url_encode(&inferred_title);
            let bearer = format!("Bearer {token}");
            let fetch = |path: &str| -> Option<serde_json::Value> {
                let sep = if path.contains('?') { '&' } else { '?' };
                let (url, headers) = if token.contains('.') {
                    (format!("https://api.themoviedb.org/3{path}"), vec![("Authorization", bearer.as_str())])
                } else {
                    (format!("https://api.themoviedb.org/3{path}{sep}api_key={token}"), Vec::new())
                };
                let resp = crate::winhttp::https_get(&url, &["api.themoviedb.org"], &headers, 8_000, 512 * 1024).ok()?;
                (resp.status == 200).then(|| serde_json::from_slice(&resp.body).ok()).flatten()
            };
            if let Some(search) = fetch(&format!("/search/tv?query={q}"))
                && let Some(first) = search["results"].as_array().and_then(|arr| arr.first())
                && let Some(tv_id) = first["id"].as_u64()
                && let Some(detail) = fetch(&format!("/tv/{tv_id}"))
            {
                if let Some(name) = detail["name"].as_str().map(str::trim).filter(|s| !s.is_empty()) {
                    matched_title = name.to_owned();
                }
                if let Some(seasons) = detail["seasons"].as_array() {
                    for s in seasons {
                        let num = s["season_number"].as_u64().unwrap_or(0);
                        let count = s["episode_count"].as_u64().unwrap_or(0);
                        if num >= 1 && count > 0 {
                            expected_seasons.insert(num, (1..=count).collect());
                        }
                    }
                }
                if !expected_seasons.is_empty() {
                    provider = "TMDB".to_owned();
                }
            }
        }

        if expected_seasons.is_empty() {
            let q = radar_url_encode(&inferred_title);
            let url = format!("https://api.tvmaze.com/singlesearch/shows?q={q}&embed=episodes");
            if let Ok(resp) = crate::winhttp::https_get(&url, &["api.tvmaze.com"], &[], 8_000, 2 * 1024 * 1024)
                && resp.status == 200
                && let Ok(val) = serde_json::from_slice::<serde_json::Value>(&resp.body)
            {
                if let Some(name) = val["name"].as_str().map(str::trim).filter(|s| !s.is_empty()) {
                    matched_title = name.to_owned();
                }
                if let Some(eps) = val["_embedded"]["episodes"].as_array() {
                    for ep in eps {
                        if let (Some(s), Some(n)) = (ep["season"].as_u64(), ep["number"].as_u64())
                            && s >= 1
                            && n >= 1
                        {
                            expected_seasons.entry(s).or_default().push(n);
                        }
                    }
                    for list in expected_seasons.values_mut() {
                        list.sort_unstable();
                        list.dedup();
                    }
                }
                if !expected_seasons.is_empty() {
                    provider = "TVmaze".to_owned();
                }
            }
        }

        if expected_seasons.is_empty() {
            return Err(integrity_error("Bu dizi için TMDB veya TVmaze üzerinden sezon/bölüm listesi alınamadı."));
        }

        let mut all_seasons: std::collections::BTreeSet<u64> = expected_seasons.keys().copied().collect();
        all_seasons.extend(disk_episodes.keys().copied());
        let mut seasons = Vec::new();
        let mut total_present = 0usize;
        let mut total_missing = 0usize;
        for season in all_seasons {
            let expected = expected_seasons.get(&season);
            let present_set = disk_episodes.get(&season);
            let mut missing = Vec::new();
            let (total_episodes, present_count) = match expected {
                Some(exp) => {
                    let mut count = 0u64;
                    for ep in exp {
                        if present_set.is_some_and(|set| set.contains(ep)) {
                            count += 1;
                        } else {
                            missing.push(format!("S{season:02}E{ep:02}"));
                        }
                    }
                    // Include any extra episode numbers found on disk beyond TMDB's expected list.
                    if let Some(set) = present_set {
                        for ep in set {
                            if !exp.contains(ep) {
                                count += 1;
                            }
                        }
                    }
                    let total = (exp.len() as u64).max(count);
                    (total, count)
                }
                None => {
                    let count = present_set.map(|set| set.len() as u64).unwrap_or(0);
                    (count, count)
                }
            };
            total_present += present_count as usize;
            total_missing += missing.len();
            seasons.push(MissingSeasonRow {
                season,
                total_episodes,
                present_count,
                missing_episodes: missing,
                present_files: disk_files
                    .get(&season)
                    .map(|set| set.iter().cloned().collect())
                    .unwrap_or_default(),
            });
        }
        Ok(MissingEpisodesReport {
            show_title: matched_title,
            provider,
            total_present,
            total_missing,
            seasons,
        })
    })
    .await
    .map_err(|_| integrity_error("Eksik bölüm taraması tamamlanamadı."))?
}
