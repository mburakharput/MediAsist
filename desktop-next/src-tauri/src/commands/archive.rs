use crate::{
    archive::{group_entries, inventory},
    contracts::{AppError, ErrorCode},
};
use std::{path::PathBuf, sync::atomic::AtomicBool};
use tauri::{Runtime, State, WebviewWindow};
#[cfg(not(debug_assertions))]
use std::{path::Path, sync::{Mutex, atomic::{AtomicU32, Ordering}}, time::{Duration, Instant}};

const SAMPLE_LIMIT: usize = 20;

#[cfg(any(debug_assertions, test))]
pub struct DevelopmentArchive(pub Option<PathBuf>);

#[cfg(all(not(test), debug_assertions))]
impl DevelopmentArchive {
    pub fn from_environment() -> Self {
        Self(
            std::env::var_os("MEDIASIST_DEV_ARCHIVE_ROOT")
                .map(PathBuf::from)
                .filter(|path| path.is_absolute()),
        )
    }
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ArchiveSummary {
    schema_version: u32,
    files: usize,
    bytes: String,
    issues: usize,
    sample: Vec<ArchiveSample>,
    video_files: usize,
    media_group_count: usize,
    media_groups: Vec<MediaGroupSummary>,
    #[serde(skip_serializing_if = "Option::is_none")]
    cache_unreadable: Option<bool>,
}

#[derive(serde::Serialize)]
struct ArchiveSample {
    path: String,
    bytes: String,
}

#[derive(serde::Serialize)]
struct MediaGroupSummary {
    key: String,
    title: String,
    year: String,
    series: bool,
    files: usize,
    episodes: usize,
    #[serde(skip_serializing_if = "Option::is_none")]
    cached_coverage: Option<CachedArchiveCoverage>,
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
struct CachedArchiveCoverage {
    expected: usize,
    missing_count: usize,
    missing: Vec<String>,
}

#[cfg(any(debug_assertions, test))]
#[tauri::command]
pub async fn scan_development_archive<R: Runtime>(
    window: WebviewWindow<R>,
    archive: State<'_, DevelopmentArchive>,
) -> Result<ArchiveSummary, AppError> {
    let root = match archive.0.clone() {
        Some(root) => root,
        None => super::folder_picker::pick_folder(window).await?,
    };
    tauri::async_runtime::spawn_blocking(move || summarize(root, None, false))
        .await
        .map_err(|_| scan_error())?
}

#[cfg(not(debug_assertions))]
#[derive(Default)]
pub struct LastScannedArchive(pub Mutex<Option<PathBuf>>);

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn scan_release_archive<R: Runtime>(
    window: WebviewWindow<R>,
    app: tauri::AppHandle<R>,
    last: State<'_, LastScannedArchive>,
) -> Result<ArchiveSummary, AppError> {
    let root = super::folder_picker::pick_folder(window).await?;
    if let Ok(mut guard) = last.0.lock() {
        *guard = Some(root.clone());
    }
    tauri::async_runtime::spawn_blocking(move || summarize_release(&app, root))
        .await.map_err(|_| scan_error())?
}

#[cfg(not(debug_assertions))]
fn summarize_release<R: Runtime>(app: &tauri::AppHandle<R>, root: PathBuf) -> Result<ArchiveSummary, AppError> {
    let records = super::release_preferences::settings_path(app, "arsiv_analiz.json")
        .ok().and_then(|(path, _directories)| crate::archive::providers::load_cache(path.parent()?).ok());
    let cache_unreadable = records.is_none();
    summarize(root, records, cache_unreadable)
}

fn summarize(
    root: PathBuf,
    records: Option<serde_json::Map<String, serde_json::Value>>,
    cache_unreadable: bool,
) -> Result<ArchiveSummary, AppError> {
    let cancel = AtomicBool::new(false);
    let inventory = inventory(&root, &cancel).map_err(|_| scan_error())?;
    let grouped = group_entries(&inventory.entries, &cancel);
    let bytes: u128 = inventory.entries.iter().map(|entry| u128::from(entry.size)).sum();
    let issues = inventory.issues.len() + grouped.metadata_issues.len();
    let today = chrono::Local::now().format("%Y-%m-%d").to_string();
    Ok(ArchiveSummary {
            schema_version: 1,
            files: inventory.entries.len(),
            bytes: bytes.to_string(),
            issues,
            sample: inventory.entries
                .into_iter()
                .take(SAMPLE_LIMIT)
                .map(|entry| ArchiveSample { path: entry.relative, bytes: entry.size.to_string() })
                .collect(),
            video_files: grouped.video_count,
            media_group_count: grouped.groups.len(),
            cache_unreadable: cache_unreadable.then_some(true),
            media_groups: grouped.groups.into_iter().take(SAMPLE_LIMIT).map(|group| {
                let cached_coverage = records.as_ref().filter(|_| issues == 0)
                    .and_then(|records| group.cached_coverage(records, &today))
                    .map(|coverage| CachedArchiveCoverage {
                        expected: coverage.expected,
                        missing_count: coverage.missing.len(),
                        missing: coverage.missing.into_iter().take(SAMPLE_LIMIT)
                            .map(|episode| format!("S{:02}E{:02}", episode.season, episode.number))
                            .collect(),
                    });
                MediaGroupSummary {
                    key: group.key, title: group.title, year: group.year, series: group.series,
                    files: group.files, episodes: group.episodes.len(), cached_coverage,
                }
            }).collect(),
    })
}

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
pub struct ImportedArchive {
    pub(super) folder: PathBuf,
    files: usize,
    summary: Option<ArchiveSummary>,
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn import_release_media_zip<R: Runtime>(
    window: WebviewWindow<R>,
    app: tauri::AppHandle<R>,
    last: State<'_, LastScannedArchive>,
) -> Result<ImportedArchive, AppError> {
    let source = super::folder_picker::pick_file(window).await?;
    let imported = tauri::async_runtime::spawn_blocking(move || import_zip_at(&app, &source))
        .await.map_err(|_| scan_error())??;
    *last.0.lock().map_err(|_| scan_error())? = Some(imported.folder.clone());
    Ok(imported)
}

#[cfg(not(debug_assertions))]
pub(crate) fn import_zip_at<R: Runtime>(app: &tauri::AppHandle<R>, source: &Path) -> Result<ImportedArchive, AppError> {
    import_zip_at_with_cancel(app, source, &AtomicBool::new(false))
}

#[cfg(not(debug_assertions))]
pub(super) fn import_zip_at_with_cancel<R: Runtime>(
    app: &tauri::AppHandle<R>,
    source: &Path,
    cancel: &AtomicBool,
) -> Result<ImportedArchive, AppError> {
    if cancel.load(Ordering::Acquire) {
        return Err(super::release_jobs::job_cancelled_error());
    }
    let input_error = || AppError { code: ErrorCode::InvalidInput,
        message: "Bir ZIP dosyası seçin.".into(), retryable: true };
    if !source.extension().and_then(|ext| ext.to_str()).is_some_and(|ext| ext.eq_ignore_ascii_case("zip")) {
        return Err(input_error());
    }
    let root = source.parent().filter(|parent| parent.is_absolute()).ok_or_else(input_error)?;
    let name = source.file_name().and_then(|name| name.to_str()).ok_or_else(input_error)?;
    let (path, _folders) = super::release_preferences::data_path(app, "IceriAktarilanlar/.unused")?;
    let target = path.parent().ok_or_else(scan_error)?;
    let imported = crate::archive::media_zip::import_zip_cancellable(root, name, target, cancel).map_err(|message| {
        if cancel.load(Ordering::Acquire) {
            super::release_jobs::job_cancelled_error()
        } else {
            AppError { code: ErrorCode::Io, message, retryable: true }
        }
    })?;
    if cancel.load(Ordering::Acquire) {
        let _ = std::fs::remove_dir_all(&imported.folder);
        return Err(super::release_jobs::job_cancelled_error());
    }
    let summary = summarize_release(app, imported.folder.clone()).ok();
    Ok(ImportedArchive { folder: imported.folder, files: imported.files, summary })
}

#[cfg(not(debug_assertions))]
#[derive(Default)]
pub struct ArchiveDropState {
    next_id: AtomicU32,
    pending: Mutex<Option<(u32, Vec<PathBuf>, Instant)>>,
}

#[cfg(not(debug_assertions))]
#[derive(Clone, serde::Serialize)]
pub struct ArchiveDropNotice {
    pub(crate) id: u32,
    name: String,
    count: usize,
}

#[cfg(not(debug_assertions))]
impl ArchiveDropState {
    pub fn remember(&self, paths: &[PathBuf]) -> Option<ArchiveDropNotice> {
        let mut pending = self.pending.lock().ok()?;
        if paths.is_empty() || paths.len() > 500 || paths.iter().any(|path| !path.is_absolute()) {
            *pending = None;
            return None;
        }
        if let Some((_, prev_paths, at)) = pending.as_ref()
            && at.elapsed() < Duration::from_millis(500)
            && prev_paths == paths
        {
            return None;
        }
        let name = paths[0].file_name().map(|name| name.to_string_lossy().into_owned())
            .unwrap_or_else(|| "Arşiv klasörü".into());
        let id = self.next_id.fetch_add(1, Ordering::Relaxed);
        *pending = Some((id, paths.to_vec(), Instant::now()));
        Some(ArchiveDropNotice { id, name, count: paths.len() })
    }

    pub(crate) fn take(&self, id: u32) -> Option<Vec<PathBuf>> {
        let mut pending = self.pending.lock().ok()?;
        if pending.as_ref().is_some_and(|(pending_id, _, time)| {
            *pending_id == id && time.elapsed() <= Duration::from_secs(120)
        }) {
            return pending.take().map(|(_, path, _)| path);
        }
        None
    }
}

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
#[serde(tag = "kind", rename_all = "camelCase")]
pub enum DroppedArchive {
    Folder { summary: ArchiveSummary },
    Zip { imported: ImportedArchive },
    Rar { imported: ImportedArchive },
}

#[cfg(not(debug_assertions))]
#[derive(Default)]
pub struct ReleaseRarTools(Mutex<Option<PathBuf>>);

#[cfg(not(debug_assertions))]
fn approved_rar_tools(folder: &Path) -> Result<Vec<crate::file_safety::OpenedFile>, AppError> {
    let error = || AppError { code: ErrorCode::ExternalTool,
        message: "Bu klasörde geçerli 7-Zip (7z.exe ve 7z.dll) bileşeni bulunamadı.".into(),
        retryable: true };
    ["7z.exe", "7z.dll"].into_iter().map(|name| {
        let mut file = crate::file_safety::open_existing_file(folder, name).map_err(|_| error())?;
        let fp = file.fingerprint(&AtomicBool::new(false)).map_err(|_| error())?;
        if fp.size == 0 {
            return Err(error());
        }
        Ok(file)
    }).collect()
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn select_release_rar_tools<R: Runtime>(
    window: WebviewWindow<R>, state: State<'_, ReleaseRarTools>,
) -> Result<(), AppError> {
    let folder = super::folder_picker::pick_folder(window).await?;
    let checked = tauri::async_runtime::spawn_blocking(move || {
        let _tools = approved_rar_tools(&folder)?;
        Ok::<_, AppError>(folder)
    }).await.map_err(|_| scan_error())??;
    *state.0.lock().map_err(|_| scan_error())? = Some(checked);
    Ok(())
}

#[cfg(any(not(debug_assertions), test))]
#[derive(Debug, PartialEq, Eq)]
enum ArchiveFileKind { Zip, SevenZip }

#[cfg(any(not(debug_assertions), test))]
fn archive_file_kind(source: &std::path::Path) -> Option<ArchiveFileKind> {
    // The shared 7-Zip adapter also recognizes ZIP; prefer native ZIP extraction.
    if source.extension().and_then(|ext| ext.to_str()).is_some_and(|ext| ext.eq_ignore_ascii_case("zip")) {
        Some(ArchiveFileKind::Zip)
    } else if source.file_name().and_then(|name| name.to_str()).is_some_and(crate::archive::media_rar::is_rar_name) {
        Some(ArchiveFileKind::SevenZip)
    } else {
        None
    }
}

#[cfg(test)]
#[test]
fn unified_archive_picker_routes_supported_formats() {
    use std::path::Path;
    for name in ["test.zip", "TEST.ZIP"] {
        assert_eq!(archive_file_kind(Path::new(name)), Some(ArchiveFileKind::Zip));
    }
    for name in ["test.rar", "test.part02.rar", "test.r01", "test.7z"] {
        assert_eq!(archive_file_kind(Path::new(name)), Some(ArchiveFileKind::SevenZip));
    }
    assert_eq!(archive_file_kind(Path::new("test.exe")), None);
}

#[cfg(not(debug_assertions))]
async fn resolve_import_rar_tools<R: Runtime>(window: WebviewWindow<R>, tools: &ReleaseRarTools) -> Result<PathBuf, AppError> {
    let found = match rar_tools(tools).and_then(|folder| {
        let _verified = approved_rar_tools(&folder)?;
        Ok(folder)
    }) {
        Ok(folder) => folder,
        Err(_) => {
            let folder = super::folder_picker::pick_rar_tools_folder(window).await?;
            let checked = tauri::async_runtime::spawn_blocking(move || {
                let _verified = approved_rar_tools(&folder)?;
                Ok::<_, AppError>(folder)
            }).await.map_err(|_| scan_error())??;
            *tools.0.lock().map_err(|_| scan_error())? = Some(checked.clone());
            checked
        }
    };
    Ok(found)
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn import_release_media_archive<R: Runtime>(
    window: WebviewWindow<R>, app: tauri::AppHandle<R>, tools: State<'_, ReleaseRarTools>,
    last: State<'_, LastScannedArchive>,
) -> Result<ImportedArchive, AppError> {
    let source = super::folder_picker::pick_archive_file(window.clone()).await?;
    let imported = match archive_file_kind(&source) {
        Some(ArchiveFileKind::Zip) => tauri::async_runtime::spawn_blocking(move || import_zip_at(&app, &source))
            .await.map_err(|_| scan_error())??,
        Some(ArchiveFileKind::SevenZip) => {
            let folder = resolve_import_rar_tools(window, &tools).await?;
            tauri::async_runtime::spawn_blocking(move || import_rar_at(&app, &source, &folder))
                .await.map_err(|_| scan_error())??
        }
        None => return Err(AppError { code: ErrorCode::InvalidInput,
            message: "Bir ZIP, RAR, 7Z dosyası veya RAR arşiv parçası seçin.".into(), retryable: true }),
    };
    *last.0.lock().map_err(|_| scan_error())? = Some(imported.folder.clone());
    Ok(imported)
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn import_release_media_rar<R: Runtime>(
    window: WebviewWindow<R>, app: tauri::AppHandle<R>, tools: State<'_, ReleaseRarTools>,
    last: State<'_, LastScannedArchive>,
) -> Result<ImportedArchive, AppError> {
    let tools = rar_tools(&tools)?;
    let source = super::folder_picker::pick_file(window).await?;
    let imported = tauri::async_runtime::spawn_blocking(move || import_rar_at(&app, &source, &tools))
        .await.map_err(|_| scan_error())??;
    *last.0.lock().map_err(|_| scan_error())? = Some(imported.folder.clone());
    Ok(imported)
}

#[cfg(not(debug_assertions))]
pub(crate) fn rar_tools(state: &ReleaseRarTools) -> Result<PathBuf, AppError> {
    if let Some(chosen) = state.0.lock().map_err(|_| scan_error())?.clone() {
        return Ok(chosen);
    }
    // Auto-discover verified 7-Zip from MediAsist managed components or Program Files
    let mut candidates = Vec::new();
    if let Some(local) = std::env::var_os("LOCALAPPDATA").map(PathBuf::from) {
        candidates.push(local.join("MediAsist").join("components").join("7zip"));
    }
    candidates.push(PathBuf::from(r"C:\Program Files\7-Zip"));
    for cand in candidates {
        if cand.is_dir() && approved_rar_tools(&cand).is_ok() {
            if let Ok(mut guard) = state.0.lock() {
                *guard = Some(cand.clone());
            }
            return Ok(cand);
        }
    }
    Err(AppError {
        code: ErrorCode::ExternalTool,
        message: "Önce onaylı 7-Zip klasörünü seçin.".into(),
        retryable: true,
    })
}

#[cfg(not(debug_assertions))]
pub(crate) fn import_rar_at<R: Runtime>(app: &tauri::AppHandle<R>, source: &Path, tools: &Path) -> Result<ImportedArchive, AppError> {
    import_rar_at_with_cancel(app, source, tools, &AtomicBool::new(false))
}

#[cfg(not(debug_assertions))]
pub(super) fn import_rar_at_with_cancel<R: Runtime>(
    app: &tauri::AppHandle<R>,
    source: &Path,
    tools: &Path,
    cancel: &AtomicBool,
) -> Result<ImportedArchive, AppError> {
    if cancel.load(Ordering::Acquire) {
        return Err(super::release_jobs::job_cancelled_error());
    }
    let input = || AppError { code: ErrorCode::InvalidInput,
        message: "Bir RAR dosyası veya arşiv parçası seçin.".into(), retryable: true };
    let root = source.parent().filter(|root| root.is_absolute()).ok_or_else(input)?;
    let name = source.file_name().and_then(|name| name.to_str())
        .filter(|name| crate::archive::media_rar::is_rar_name(name)).ok_or_else(input)?;
    let _tools = approved_rar_tools(tools)?;
    let (path, _folders) = super::release_preferences::data_path(app, "IceriAktarilanlar/.unused")?;
    let target = path.parent().ok_or_else(scan_error)?;
    let imported = crate::archive::media_rar::import_rar(tools, root, name, target, cancel)
        .map_err(|message| {
            if cancel.load(Ordering::Acquire) {
                super::release_jobs::job_cancelled_error()
            } else {
                AppError { code: ErrorCode::Io, message, retryable: true }
            }
        })?;
    if cancel.load(Ordering::Acquire) {
        let _ = std::fs::remove_dir_all(&imported.folder);
        return Err(super::release_jobs::job_cancelled_error());
    }
    let summary = summarize_release(app, imported.folder.clone()).ok();
    Ok(ImportedArchive { folder: imported.folder, files: imported.files, summary })
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn open_dropped_archive<R: Runtime>(
    window: WebviewWindow<R>,
    app: tauri::AppHandle<R>,
    state: State<'_, ArchiveDropState>,
    tools: State<'_, ReleaseRarTools>,
    last: State<'_, LastScannedArchive>,
    id: u32,
) -> Result<DroppedArchive, AppError> {
    let paths = state.take(id).ok_or_else(|| AppError { code: ErrorCode::InvalidInput,
        message: "Dosya seçiminin süresi doldu. Yeniden bırakın.".into(), retryable: true })?;
    // Allow: (1) single folder/archive, (2) multi-volume single RAR family, or (3) multiple ZIP/RAR/7Z archives.
    let all_archives = paths.len() > 1 && paths.iter().all(|p| p.is_file() && archive_file_kind(p).is_some());
    if all_archives && crate::archive::media_rar::resolve_dropped_rar_paths(&paths).is_none() {
        let needs_tools = paths.iter().any(|p| archive_file_kind(p) == Some(ArchiveFileKind::SevenZip));
        let rar_tools = if needs_tools {
            Some(resolve_import_rar_tools(window, &tools).await?)
        } else {
            None
        };
        let res = tauri::async_runtime::spawn_blocking(move || {
            let (unused_path, _folders) = super::release_preferences::data_path(&app, "IceriAktarilanlar/.unused")?;
            let base_target = unused_path.parent().ok_or_else(scan_error)?;
            let stamp = std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map(|d| d.as_millis())
                .unwrap_or(0);
            let batch_dir = base_target.join(format!("Toplu-{stamp}"));
            std::fs::create_dir_all(&batch_dir).map_err(|_| scan_error())?;
            let cancel = AtomicBool::new(false);
            let mut total_files = 0usize;
            for path in &paths {
                let root = path.parent().filter(|p| p.is_absolute()).ok_or_else(|| AppError {
                    code: ErrorCode::InvalidInput,
                    message: "Geçersiz arşiv dosya yolu.".into(),
                    retryable: true,
                })?;
                let name = path.file_name().and_then(|n| n.to_str()).ok_or_else(|| AppError {
                    code: ErrorCode::InvalidInput,
                    message: "Geçersiz arşiv dosya adı.".into(),
                    retryable: true,
                })?;
                if archive_file_kind(path) == Some(ArchiveFileKind::SevenZip) {
                    let t = rar_tools.as_ref().ok_or_else(|| AppError {
                        code: ErrorCode::ExternalTool,
                        message: "RAR/7Z açmak için 7-Zip aracı gerekli.".into(),
                        retryable: true,
                    })?;
                    let _verified = approved_rar_tools(t)?;
                    let imported = crate::archive::media_rar::import_rar(t, root, name, &batch_dir, &cancel)
                        .map_err(|message| AppError { code: ErrorCode::Io, message, retryable: true })?;
                    total_files = total_files.saturating_add(imported.files);
                } else {
                    let imported = crate::archive::media_zip::import_zip_cancellable(root, name, &batch_dir, &cancel)
                        .map_err(|message| AppError { code: ErrorCode::Io, message, retryable: true })?;
                    total_files = total_files.saturating_add(imported.files);
                }
            }
            let summary = summarize_release(&app, batch_dir.clone()).ok();
            let imported = ImportedArchive {
                folder: batch_dir.clone(),
                files: total_files,
                summary,
            };
            Ok::<_, AppError>((Some(batch_dir), DroppedArchive::Zip { imported }))
        })
        .await
        .map_err(|_| AppError { code: ErrorCode::Io, message: "Arşivler açılamadı.".into(), retryable: true })??;
        if let (Some(folder), Ok(mut guard)) = (res.0, last.0.lock()) {
            *guard = Some(folder);
        }
        return Ok(res.1);
    }
    let source = if let Some(rar_first) = crate::archive::media_rar::resolve_dropped_rar_paths(&paths) {
        rar_first
    } else {
        let [single]: [PathBuf; 1] = paths.try_into().map_err(|_| AppError {
            code: ErrorCode::InvalidInput,
            message: "Bir klasör, ZIP veya aynı arşive ait RAR parçalarını bırakın.".into(),
            retryable: true,
        })?;
        single
    };
    let tools = if source.is_file() && archive_file_kind(&source) == Some(ArchiveFileKind::SevenZip) {
        Some(resolve_import_rar_tools(window, &tools).await?)
    } else {
        None
    };
    let res = tauri::async_runtime::spawn_blocking(move || {
        if crate::file_safety::inspect_root(&source).is_ok() {
            let summary = summarize_release(&app, source.clone())?;
            Ok((Some(source), DroppedArchive::Folder { summary }))
        } else if let Some(tools) = tools {
            let imported = import_rar_at(&app, &source, &tools)?;
            Ok((Some(imported.folder.clone()), DroppedArchive::Rar { imported }))
        } else {
            let imported = import_zip_at(&app, &source)?;
            Ok((Some(imported.folder.clone()), DroppedArchive::Zip { imported }))
        }
    }).await.map_err(|_| scan_error())??;
    if let (Some(folder), Ok(mut guard)) = (res.0, last.0.lock()) {
        *guard = Some(folder);
    }
    Ok(res.1)
}

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ReleaseProviderResult {
    pub tvmaze_status: String,
    pub matched_title: String,
    pub imdb_status: String,
    pub imdb_rating: String,
    pub episodes: usize,
    pub candidates: Vec<serde_json::Value>,
    pub missing_count: Option<usize>,
    pub missing: Vec<String>,
    pub missing_links: Vec<MissingEpisodeLink>,
}

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
pub struct MissingEpisodeLink {
    code: String,
    title: String,
    url: String,
}

#[cfg(not(debug_assertions))]
pub(super) fn load_stored_omdb_key<R: Runtime>(app: &tauri::AppHandle<R>) -> Option<String> {
    if let Ok((path, _dirs)) = super::release_preferences::settings_path(app, "omdb.dpapi") {
        let tok = crate::settings::dpapi_load_token(&path);
        if !tok.trim().is_empty() {
            return Some(tok);
        }
    }
    if let Some(local) = std::env::var_os("LOCALAPPDATA").map(PathBuf::from) {
        for cand in [
            local.join("MediAsist").join("Ayarlar").join("omdb.dpapi"),
            local.join("Programs").join("MediAsist").join("Ayarlar").join("omdb.dpapi"),
        ] {
            let tok = crate::settings::dpapi_load_token(&cand);
            if !tok.trim().is_empty() {
                return Some(tok);
            }
        }
    }
    None
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn lookup_release_archive<R: Runtime>(
    app: tauri::AppHandle<R>,
    last: State<'_, LastScannedArchive>,
    key: String,
    title: String,
    year: String,
    series: bool,
    force_refresh: Option<bool>,
) -> Result<ReleaseProviderResult, AppError> {
    if title.trim().is_empty() || title.chars().count() > 512 {
        return Err(AppError {
            code: ErrorCode::InvalidInput,
            message: "Geçerli bir başlık girin.".into(),
            retryable: false,
        });
    }
    let archive_root = last.0.lock().ok().and_then(|g| g.clone());
    let (cache_file, _dirs) = super::release_preferences::settings_path(&app, "arsiv_analiz.json")?;
    let settings_dir = cache_file
        .parent()
        .ok_or_else(scan_error)?
        .to_path_buf();
    let omdb_key = load_stored_omdb_key(&app);
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_err(|_| scan_error())?
        .as_secs_f64();

    tauri::async_runtime::spawn_blocking(move || {
        let cancel = AtomicBool::new(false);
        let res = crate::archive::providers::native_cached_lookup(
            &settings_dir,
            crate::archive::providers::ArchiveLookup {
                key: &key,
                title: title.trim(),
                year: &year,
                series,
                omdb_key: omdb_key.as_deref(),
                now,
                force_refresh: force_refresh.unwrap_or(false),
            },
            &cancel,
        )
        .map_err(|_| scan_error())?;

        let mut missing_count = None;
        let mut missing = Vec::new();
        let mut missing_links = Vec::new();
        if series && res.tvmaze["match_status"] == "Eşleşti"
            && let Some(root) = archive_root.as_deref()
            && let Ok(inv) = crate::archive::media_inventory(root, &cancel)
            && let Some(grp) = crate::archive::find_series(&inv, title.trim(), &year)
        {
            let today = chrono::Local::now().format("%Y-%m-%d").to_string();
            if let Some(cov) = grp.coverage(&res.tvmaze, &today) {
                missing_count = Some(cov.missing.len());
                missing = cov
                    .missing
                    .into_iter()
                    .take(20)
                    .map(|ep| {
                        let code = format!("S{:02}E{:02}", ep.season, ep.number);
                        if let Some(row) = res.tvmaze["episodes"].as_array().into_iter().flatten().find(|row|
                            row["season"].as_u64() == Some(ep.season.into()) &&
                            row["number"].as_u64() == Some(ep.number.into()))
                            && let Some(url) = row["url"].as_str().and_then(crate::archive::providers::official_episode_url)
                        {
                            missing_links.push(MissingEpisodeLink {
                                code: code.clone(), title: row["name"].as_str().unwrap_or("").into(), url: url.into(),
                            });
                        }
                        code
                    })
                    .collect();
            }
        }

        let candidates = res.tvmaze["candidates"]
            .as_array()
            .cloned()
            .unwrap_or_default();
        let imdb_rating = res.omdb["imdb_rating"]
            .as_str()
            .map(str::to_owned)
            .or_else(|| res.omdb["imdb_rating"].as_number().map(ToString::to_string))
            .unwrap_or_default();

        Ok(ReleaseProviderResult {
            tvmaze_status: res.tvmaze["match_status"].as_str().unwrap_or("").to_owned(),
            matched_title: res.tvmaze["matched_title"].as_str().unwrap_or("").to_owned(),
            imdb_status: res.omdb["imdb_status"].as_str().unwrap_or("").to_owned(),
            imdb_rating,
            episodes: res.tvmaze["episodes"].as_array().map_or(0, Vec::len),
            candidates,
            missing_count,
            missing,
            missing_links,
        })
    })
    .await
    .map_err(|_| scan_error())?
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn select_release_show<R: Runtime>(
    app: tauri::AppHandle<R>,
    key: String,
    show_id: u32,
) -> Result<(), AppError> {
    if !(1..=i32::MAX as u32).contains(&show_id) {
        return Err(AppError {
            code: ErrorCode::InvalidInput,
            message: "Geçersiz dizi seçimi.".into(),
            retryable: false,
        });
    }
    let (cache_file, _dirs) = super::release_preferences::settings_path(&app, "arsiv_analiz.json")?;
    let settings_dir = cache_file.parent().ok_or_else(scan_error)?.to_path_buf();
    tauri::async_runtime::spawn_blocking(move || {
        crate::archive::providers::update_cache(
            &settings_dir,
            &key,
            crate::archive::providers::CacheUpdate::SelectCandidate { show_id },
            &AtomicBool::new(false),
        )
        .map_err(|_| scan_error())
    })
    .await
    .map_err(|_| scan_error())?
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub fn discard_dropped_archive(state: State<'_, ArchiveDropState>, id: u32) {
    let _ = state.take(id);
}

fn scan_error() -> AppError {
    AppError {
        code: ErrorCode::Io,
        message: "Arşiv klasörü taranamadı.".into(),
        retryable: false,
    }
}
