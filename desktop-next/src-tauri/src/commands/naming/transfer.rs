use super::{DevelopmentProfile, invalid, preview_development_name};
use super::rename::{HistoryEntry, journal_id, newest_journal_ids};
use crate::{
    contracts::{AppError, ErrorCode},
    file_safety::{
        ExistingPathError, Fingerprint, FingerprintError, ensure_destination_parent, inspect_existing, inspect_root,
        open_existing_file,
        transfer::{Transfer, TransferError, describe_transfer, move_verified, resume_transfer, undo_transfer},
    },
};
use std::{
    io,
    path::{Path, PathBuf},
    sync::{Mutex, atomic::{AtomicBool, AtomicU64, Ordering}},
    time::{SystemTime, UNIX_EPOCH},
};
use tauri::State;

static NEXT_PLAN: AtomicU64 = AtomicU64::new(1);
const TRANSFER_PREFIX: &str = ".mediasist-transfer-";

pub struct DevelopmentTransfer {
    roots: Option<(PathBuf, PathBuf)>,
    selected_roots: Mutex<Option<(PathBuf, PathBuf)>>,
    pending: Mutex<Option<Plan>>,
}

impl DevelopmentTransfer {
    pub fn new(roots: Option<(PathBuf, PathBuf)>) -> Self {
        Self { roots, selected_roots: Mutex::new(None), pending: Mutex::new(None) }
    }

    fn active_roots(&self) -> Option<(PathBuf, PathBuf)> {
        self.roots
            .clone()
            .or_else(|| self.selected_roots.lock().ok()?.clone())
    }

    #[cfg(all(not(test), debug_assertions))]
    pub fn from_environment() -> Self {
        let root = |key| std::env::var_os(key).map(PathBuf::from).filter(|path| path.is_absolute());
        Self::new(root("MEDIASIST_DEV_RENAME_ROOT").zip(root("MEDIASIST_DEV_TRANSFER_TARGET")))
    }
}

struct Plan {
    id: String,
    roots: (PathBuf, PathBuf),
    source: String,
    target: String,
    journal: String,
    expected: Fingerprint,
}

impl Plan {
    fn transfer(&self) -> Transfer<'_> {
        Transfer {
            source_root: &self.roots.0,
            source: &self.source,
            target_root: &self.roots.1,
            target: &self.target,
            journal: &self.journal,
        }
    }
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TransferPreview {
    schema_version: u8,
    id: String,
    source: String,
    target: String,
}

fn error(code: ErrorCode, message: &str, retryable: bool) -> AppError {
    AppError { code, message: message.to_owned(), retryable }
}

fn operation_error(cause: TransferError) -> AppError {
    match cause {
        TransferError::UndoConflict => error(
            ErrorCode::Conflict, "Eski ad dolu veya taşınan dosya değişti.", true,
        ),
        TransferError::RecoveryConflict | TransferError::Verification(FingerprintError::Conflict) =>
            error(ErrorCode::Conflict, "Kaynak veya doğrulanmış hedef değişti.", false),
        TransferError::Commit(_) => error(
            ErrorCode::Io, "Dosya taşındı, ancak son günlük kaydı yazılamadı.", false,
        ),
        _ => error(ErrorCode::Io, "İşlem tamamlanamadı. Taşıma günlüğünü inceleyin.", false),
    }
}

fn take_plan(store: &Mutex<Option<Plan>>, id: &str) -> Result<Plan, AppError> {
    let mut stored = store.lock().map_err(|_| error(
        ErrorCode::Internal, "Taşıma planı okunamadı.", false,
    ))?;
    if stored.as_ref().is_none_or(|plan| plan.id != id) {
        return Err(error(ErrorCode::Conflict, "Geçerli taşıma planı bulunamadı.", false));
    }
    Ok(stored.take().expect("matching plan"))
}

#[cfg(any(debug_assertions, test))]
#[tauri::command]
pub async fn prepare_development_transfer(
    state: State<'_, DevelopmentTransfer>,
    filename: String,
    profile: DevelopmentProfile,
) -> Result<TransferPreview, AppError> {
    let target = preview_development_name(filename.clone(), profile)?.target;
    let roots = state.active_roots().ok_or_else(|| invalid("İkinci taşıma klasörü yapılandırılmadı."))?;
    build_and_store_transfer_plan(&state, roots, filename, target).await
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn prepare_selected_transfer<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    state: State<'_, DevelopmentTransfer>,
    profile: DevelopmentProfile,
) -> Result<TransferPreview, AppError> {
    let selected = crate::commands::folder_picker::pick_file(window.clone()).await?;
    let filename = selected
        .file_name()
        .and_then(|n| n.to_str())
        .ok_or_else(|| invalid("Geçerli bir kaynak dosya seçin."))?
        .to_owned();
    let from_root = selected
        .parent()
        .filter(|p| p.is_absolute())
        .ok_or_else(|| invalid("Kaynak dosya klasörü okunamadı."))?
        .to_owned();
    let to_root = crate::commands::folder_picker::pick_folder(window).await?;
    if from_root == to_root {
        return Err(invalid("Aktarım için kaynaktan farklı bir hedef klasör seçin."));
    }
    let target = preview_development_name(filename.clone(), profile)?.target;
    *state
        .selected_roots
        .lock()
        .map_err(|_| error(ErrorCode::Internal, "Hedef klasör saklanamadı.", false))? =
        Some((from_root.clone(), to_root.clone()));
    build_and_store_transfer_plan(&state, (from_root, to_root), filename, target).await
}

async fn build_and_store_transfer_plan(
    state: &DevelopmentTransfer,
    roots: (PathBuf, PathBuf),
    filename: String,
    target: String,
) -> Result<TransferPreview, AppError> {
    let plan = tauri::async_runtime::spawn_blocking(move || {
        for root in [&roots.0, &roots.1] {
            inspect_root(root).map_err(|_| invalid("Taşıma klasörü kullanılamıyor."))?;
        }
        match inspect_existing(&roots.1, &target) {
            Err(ExistingPathError::Io { source, .. }) if source.kind() == io::ErrorKind::NotFound => {}
            _ => return Err(error(ErrorCode::Conflict, "Hedef yol boş veya kullanılabilir değil.", false)),
        }
        let expected = open_existing_file(&roots.0, &filename)
            .map_err(|_| error(ErrorCode::Io, "Kaynak dosya açılamadı.", false))?
            .fast_fingerprint(&AtomicBool::new(false))
            .map_err(|_| error(ErrorCode::Io, "Kaynak dosya doğrulanamadı.", false))?;
        let stamp = SystemTime::now().duration_since(UNIX_EPOCH)
            .map_err(|_| error(ErrorCode::Internal, "Sistem saati okunamadı.", false))?.as_nanos();
        let sequence = NEXT_PLAN.fetch_add(1, Ordering::Relaxed);
        let id = format!("{}-{stamp}-{sequence}", std::process::id());
        Ok(Plan {
            journal: format!(".mediasist-transfer-{id}.jsonl"),
            roots, source: filename, target, id, expected,
        })
    }).await.map_err(|_| error(ErrorCode::Internal, "Taşıma planı hazırlanamadı.", false))??;
    let response = TransferPreview {
        schema_version: 1, id: plan.id.clone(), source: plan.source.clone(), target: plan.target.clone(),
    };
    *state.pending.lock().map_err(|_| error(ErrorCode::Internal, "Taşıma planı saklanamadı.", false))? =
        Some(plan);
    Ok(response)
}

#[tauri::command]
pub async fn apply_development_transfer(
    state: State<'_, DevelopmentTransfer>,
    id: String,
) -> Result<String, AppError> {
    let plan = take_plan(&state.pending, &id)?;
    let plan = tauri::async_runtime::spawn_blocking(move || {
        let cancel = AtomicBool::new(false);
        open_existing_file(&plan.roots.0, &plan.source)
            .map_err(|_| error(ErrorCode::Conflict, "Kaynak dosya değişti.", true))?
            .verify_fingerprint(&plan.expected, &cancel)
            .map_err(|_| error(ErrorCode::Conflict, "Kaynak dosya değişti.", true))?;
        ensure_destination_parent(&plan.roots.1, &plan.target)
            .map_err(|_| error(ErrorCode::Conflict, "Hedef artık kullanılamıyor.", true))?;
        move_verified(plan.transfer(), &plan.expected, &cancel).map_err(operation_error)?;
        Ok(plan)
    }).await.map_err(|_| error(ErrorCode::Internal, "Taşıma tamamlanamadı.", false))??;
    Ok(plan.target)
}

fn history_entry(from: &Path, to: &Path, id: &str) -> HistoryEntry {
    let journal = format!("{TRANSFER_PREFIX}{id}.jsonl");
    let mut entry = HistoryEntry {
        id: id.to_owned(), source: String::new(), target: String::new(),
        status: "review", can_undo: false, can_resume: false, resume_undo: false,
    };
    let Ok(record) = describe_transfer(from, to, &journal) else {
        return entry;
    };
    let resumable = record.resumable();
    let reverse = format!("{TRANSFER_PREFIX}undo-{id}.jsonl");
    match inspect_existing(to, &reverse) {
        Ok(_) => {
            if let Ok(reverse) = describe_transfer(to, from, &reverse)
                && reverse.reverses(&record)
            {
                if reverse.committed {
                    entry.status = "undone";
                } else if reverse.resumable() {
                    entry.can_resume = true;
                    entry.resume_undo = true;
                }
            }
        }
        Err(ExistingPathError::Io { source, .. })
            if source.kind() == io::ErrorKind::NotFound && record.committed =>
        {
            entry.status = "committed";
            entry.can_undo = true;
        }
        Err(ExistingPathError::Io { source, .. })
            if source.kind() == io::ErrorKind::NotFound && resumable =>
        {
            entry.can_resume = true;
        }
        _ => {}
    }
    entry.source = record.source;
    entry.target = record.target;
    entry
}

#[tauri::command]
pub async fn resume_development_transfer(
    state: State<'_, DevelopmentTransfer>,
    id: String,
) -> Result<String, AppError> {
    if journal_id(&id).is_none() {
        return Err(invalid("Geçersiz işlem kaydı."));
    }
    let (from, to) = state.active_roots().ok_or_else(|| invalid("İkinci taşıma klasörü yapılandırılmadı."))?;
    tauri::async_runtime::spawn_blocking(move || {
        let entry = history_entry(&from, &to, &id);
        if !entry.can_resume {
            return Err(error(ErrorCode::Conflict, "Devam ettirilebilecek taşıma bulunamadı.", false));
        }
        let (source_root, target_root, source, target, journal) = if entry.resume_undo {
            (&to, &from, &entry.target, &entry.source, format!("{TRANSFER_PREFIX}undo-{id}.jsonl"))
        } else {
            (&from, &to, &entry.source, &entry.target, format!("{TRANSFER_PREFIX}{id}.jsonl"))
        };
        resume_transfer(
            Transfer { source_root, target_root, source, target, journal: &journal },
            &AtomicBool::new(false),
        ).map_err(operation_error)?;
        Ok(target.clone())
    }).await.map_err(|_| error(ErrorCode::Internal, "Taşıma tamamlanamadı.", false))?
}

#[tauri::command]
pub async fn list_development_transfer_history(
    state: State<'_, DevelopmentTransfer>,
) -> Result<Vec<HistoryEntry>, AppError> {
    let Some((from, to)) = state.active_roots() else {
        return Ok(Vec::new());
    };
    tauri::async_runtime::spawn_blocking(move || {
        Ok(newest_journal_ids(&from, TRANSFER_PREFIX)?.into_iter()
            .map(|id| history_entry(&from, &to, &id)).collect())
    }).await.map_err(|_| error(ErrorCode::Internal, "Taşıma geçmişi okunamadı.", false))?
}

#[tauri::command]
pub async fn undo_development_transfer(
    state: State<'_, DevelopmentTransfer>,
    id: String,
) -> Result<String, AppError> {
    if journal_id(&id).is_none() {
        return Err(invalid("Geçersiz işlem kaydı."));
    }
    let (from, to) = state.active_roots().ok_or_else(|| invalid("İkinci taşıma klasörü yapılandırılmadı."))?;
    tauri::async_runtime::spawn_blocking(move || {
        let entry = history_entry(&from, &to, &id);
        if !entry.can_undo {
            return Err(error(ErrorCode::Conflict, "Geri alınabilecek taşıma bulunamadı.", false));
        }
        let journal = format!("{TRANSFER_PREFIX}{id}.jsonl");
        let reverse = format!("{TRANSFER_PREFIX}undo-{id}.jsonl");
        undo_transfer(
            Transfer { source_root: &from, target_root: &to, source: &entry.source,
                target: &entry.target, journal: &journal },
            &reverse,
            &AtomicBool::new(false),
        ).map_err(operation_error)?;
        Ok(entry.source)
    }).await.map_err(|_| error(ErrorCode::Internal, "Geri alma tamamlanamadı.", false))?
}
