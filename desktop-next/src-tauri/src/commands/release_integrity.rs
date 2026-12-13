use crate::{
    archive::{IntegrityState, ManifestSaveError, compare_snapshot, duplicates, load_integrity_manifest,
        save_integrity_manifest, snapshot, snapshot_excluding},
    contracts::{AppError, ErrorCode},
    file_safety::{ExistingPathError, PublishError, check_destination},
};
use std::{collections::BTreeMap, path::Path, sync::{Arc, Mutex, atomic::{AtomicBool, Ordering}}};
use tauri::{Runtime, State, WebviewWindow};

const RESULT_LIMIT: usize = 10_000;

#[derive(Default)]
pub struct IntegrityJobs(Arc<Mutex<Option<Arc<AtomicBool>>>>);

struct IntegrityJob {
    active: Arc<Mutex<Option<Arc<AtomicBool>>>>,
    cancel: Arc<AtomicBool>,
}

impl IntegrityJobs {
    fn start(&self) -> Result<IntegrityJob, AppError> {
        let mut active = self.0.lock().map_err(|_| integrity_error("Tarama başlatılamadı."))?;
        if active.is_some() {
            return Err(integrity_error("Başka bir bütünlük denetimi çalışıyor."));
        }
        let cancel = Arc::new(AtomicBool::new(false));
        *active = Some(Arc::clone(&cancel));
        Ok(IntegrityJob { active: Arc::clone(&self.0), cancel })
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
    let active = state.0.lock().map_err(|_| integrity_error("Tarama durdurulamadı."))?;
    if let Some(cancel) = active.as_ref() { cancel.store(true, Ordering::Relaxed); }
    Ok(active.is_some())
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
pub async fn create_archive_integrity<R: Runtime>(window: WebviewWindow<R>, jobs: State<'_, IntegrityJobs>) -> Result<SavedIntegrity, AppError> {
    let root = super::folder_picker::pick_folder(window.clone()).await?;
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
    let root = super::folder_picker::pick_folder(window.clone()).await?;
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
    let root = super::folder_picker::pick_folder(window).await?;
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
