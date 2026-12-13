#![cfg_attr(test, allow(dead_code))]

use crate::{
    commands::media::DevelopmentMedia,
    contracts::{AppError, ErrorCode, TaskState},
    media::MediaTool,
    recovery::{
        JobRegistry, OperationCenterSnapshot, RecoveryFinding, RestorePreviewPlan,
        preview_backup_restore, restore_backup, scan_recovery_candidates,
    },
};
use std::{path::{Path, PathBuf}, sync::Arc};
use tauri::State;

pub struct DevelopmentRecovery {
    pub root: Option<PathBuf>,
    pub jobs: Arc<JobRegistry>,
}

impl DevelopmentRecovery {
    pub fn from_environment() -> Self {
        let root = std::env::var_os("MEDIASIST_DEV_MEDIA_ROOT")
            .map(PathBuf::from)
            .filter(|p| p.is_absolute());
        Self {
            root,
            jobs: Arc::new(JobRegistry::new()),
        }
    }
}

fn err_invalid(msg: &str) -> AppError {
    AppError {
        code: ErrorCode::InvalidInput,
        message: msg.to_owned(),
        retryable: false,
    }
}

fn err_io(msg: &str) -> AppError {
    AppError {
        code: ErrorCode::Io,
        message: msg.to_owned(),
        retryable: false,
    }
}

#[tauri::command]
pub fn get_development_operations(
    state: State<'_, DevelopmentRecovery>,
) -> Result<OperationCenterSnapshot, AppError> {
    Ok(state.jobs.snapshot())
}

#[tauri::command]
pub fn cancel_development_operation(
    task_id: String,
    state: State<'_, DevelopmentRecovery>,
) -> Result<bool, AppError> {
    Ok(state.jobs.cancel_task(&task_id))
}

#[tauri::command]
pub async fn scan_development_recovery(
    state: State<'_, DevelopmentRecovery>,
    media_state: State<'_, DevelopmentMedia>,
) -> Result<Vec<RecoveryFinding>, AppError> {
    let root = state
        .root
        .clone()
        .ok_or_else(|| err_invalid("Kurtarma klasörü yapılandırılmadı."))?;
    let mkv_folder = media_state.find_tool_folder(MediaTool::Mkvmerge);
    let jobs = Arc::clone(&state.jobs);
    let (task_id, cancel) = jobs.start_task("Kurtarma taraması sürüyor…");

    tauri::async_runtime::spawn_blocking(move || {
        match scan_recovery_candidates(&root, mkv_folder.as_deref(), &cancel) {
            Ok(findings) => {
                let final_state = if cancel.load(std::sync::atomic::Ordering::Relaxed) {
                    TaskState::Cancelled
                } else {
                    TaskState::Succeeded
                };
                jobs.finish_task(
                    &task_id,
                    final_state,
                    &format!("Kurtarma taraması tamamlandı: {} kalıntı.", findings.len()),
                );
                Ok(findings)
            }
            Err(err) => {
                jobs.finish_task(&task_id, TaskState::Failed, &err);
                Err(err_invalid(&err))
            }
        }
    })
    .await
    .map_err(|_| err_io("Kurtarma taraması yarıda kesildi."))?
}

#[tauri::command]
pub async fn preview_development_restore(
    backup_relative: String,
    state: State<'_, DevelopmentRecovery>,
    media_state: State<'_, DevelopmentMedia>,
) -> Result<RestorePreviewPlan, AppError> {
    let root = state
        .root
        .clone()
        .ok_or_else(|| err_invalid("Kurtarma klasörü yapılandırılmadı."))?;
    if backup_relative.is_empty()
        || Path::new(&backup_relative).is_absolute()
        || Path::new(&backup_relative)
            .components()
            .any(|c| matches!(c, std::path::Component::ParentDir))
    {
        return Err(err_invalid("Geçersiz yedek yolu."));
    }
    let mkv_folder = media_state.find_tool_folder(MediaTool::Mkvmerge);
    let jobs = Arc::clone(&state.jobs);
    let (task_id, cancel) = jobs.start_task(&format!("Yedek önizleniyor: {backup_relative}"));

    tauri::async_runtime::spawn_blocking(move || {
        let backup_full = root.join(&backup_relative);
        match preview_backup_restore(&backup_full, mkv_folder.as_deref(), &cancel) {
            Ok(plan) => {
                jobs.finish_task(&task_id, TaskState::Succeeded, "Yedek geri yüklemeye uygun.");
                Ok(plan)
            }
            Err(err) => {
                jobs.finish_task(&task_id, TaskState::Failed, &err);
                Err(err_invalid(&err))
            }
        }
    })
    .await
    .map_err(|_| err_io("Yedek önizlemesi yarıda kesildi."))?
}

#[tauri::command]
pub async fn apply_development_restore(
    plan: RestorePreviewPlan,
    state: State<'_, DevelopmentRecovery>,
) -> Result<String, AppError> {
    let root = state
        .root
        .clone()
        .ok_or_else(|| err_invalid("Kurtarma klasörü yapılandırılmadı."))?;
    let root_canon = std::fs::canonicalize(&root).unwrap_or_else(|_| root.clone());
    let backup_path = PathBuf::from(&plan.backup);
    if !backup_path.starts_with(&root_canon) && !backup_path.starts_with(&root) {
        return Err(err_invalid(
            "Yalnız yapılandırılan klasör içindeki yedekler geri yüklenebilir.",
        ));
    }
    let jobs = Arc::clone(&state.jobs);
    let (task_id, cancel) = jobs.start_task("Yedek geri yükleniyor…");

    tauri::async_runtime::spawn_blocking(move || match restore_backup(&plan, &cancel) {
        Ok(restored) => {
            let rel = restored
                .strip_prefix(&root_canon)
                .or_else(|_| restored.strip_prefix(&root))
                .unwrap_or(&restored)
                .to_string_lossy()
                .replace('\\', "/");
            jobs.finish_task(
                &task_id,
                TaskState::Succeeded,
                &format!("Geri yüklendi: {rel}"),
            );
            Ok(rel)
        }
        Err(err) => {
            jobs.finish_task(&task_id, TaskState::Failed, &err);
            Err(err_io(&err))
        }
    })
    .await
    .map_err(|_| err_io("Geri yükleme yarıda kesildi."))?
}
