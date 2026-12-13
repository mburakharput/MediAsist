//! Production Recovery Center (`Kurtarma Merkezi`): scans `.backup` / `.temp.mkv` / `.failed.mkv`
//! remnants (`KurtarmaV2.py`), performs guarded non-overwriting `.backup` restore (`KurtarmaGuvenli.py`),
//! scans and safely undoes `.mediasist-move-*.jsonl` journals (`GecmisIslem.py` / `journal.rs`),
//! and enforces strict conflict rejection when files were edited or replaced after move.
#![cfg(windows)]
#![cfg_attr(test, allow(dead_code))]

use crate::{
    contracts::{AppError, ErrorCode},
    file_safety::{
        ExistingPathError, inspect_existing, inspect_root,
        journal::{JournalError, describe_journal, undo_committed},
    },
    recovery::{
        RecoveryFinding, RestorePreviewPlan, plan_legacy_journal_undo, preview_backup_restore,
        restore_backup, save_recovery_report_csv, scan_recovery_candidates,
    },
    video_preview::discover_verified_tool_folder,
};
use std::{
    fs, io,
    path::{Path, PathBuf},
    sync::{Mutex, atomic::AtomicBool},
};
use tauri::{Runtime, State, WebviewWindow};

use super::release_jobs::{ReleaseJobCenter, job_cancelled_error};

#[derive(Default)]
pub struct ReleaseRecoveryState {
    last_folder: Mutex<Option<PathBuf>>,
    last_findings: Mutex<Vec<RecoveryFinding>>,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct RecoveryJournalEntryDto {
    pub id: String,
    pub kind: String, // "rename" | "legacy"
    pub source: String,
    pub target: String,
    pub status: String, // "committed" | "undone" | "review"
    pub can_undo: bool,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ReleaseRecoveryScanDto {
    pub folder: String,
    pub remnants: Vec<RecoveryFinding>,
    pub journals: Vec<RecoveryJournalEntryDto>,
}

fn invalid(msg: &str) -> AppError {
    AppError {
        code: ErrorCode::InvalidInput,
        message: msg.to_owned(),
        retryable: false,
    }
}

fn conflict(msg: &str) -> AppError {
    AppError {
        code: ErrorCode::Conflict,
        message: msg.to_owned(),
        retryable: true,
    }
}

fn io_err(msg: &str) -> AppError {
    AppError {
        code: ErrorCode::Io,
        message: msg.to_owned(),
        retryable: false,
    }
}

pub fn scan_folder_journals(root: &Path) -> Vec<RecoveryJournalEntryDto> {
    let Ok(entries) = fs::read_dir(root) else {
        return Vec::new();
    };
    let mut names: Vec<String> = entries
        .flatten()
        .filter_map(|e| e.file_name().into_string().ok())
        .filter(|n| n.starts_with(".mediasist-move-") && n.ends_with(".jsonl"))
        .collect();
    names.sort();
    names.reverse();

    let mut out = Vec::new();
    for name in names.into_iter().take(40) {
        let Some(id) = name
            .strip_prefix(".mediasist-move-")
            .and_then(|s| s.strip_suffix(".jsonl"))
        else {
            continue;
        };
        let record = match describe_journal(root, &name) {
            Ok(rec) => rec,
            Err(_) => {
                out.push(RecoveryJournalEntryDto {
                    id: id.to_owned(),
                    kind: "rename".to_owned(),
                    source: name,
                    target: String::new(),
                    status: "review".to_owned(),
                    can_undo: false,
                });
                continue;
            }
        };
        let rollback_name = format!(".mediasist-rollback-{id}.jsonl");
        let status = match inspect_existing(root, &rollback_name) {
            Ok(_) => {
                if describe_journal(root, &rollback_name).is_ok_and(|u| {
                    u.committed && u.source == record.target && u.target == record.source
                }) {
                    "undone"
                } else {
                    "review"
                }
            }
            Err(ExistingPathError::Io { source, .. }) if source.kind() == io::ErrorKind::NotFound => {
                if record.committed { "committed" } else { "review" }
            }
            Err(_) => "review",
        };
        out.push(RecoveryJournalEntryDto {
            id: id.to_owned(),
            kind: "rename".to_owned(),
            source: record.source,
            target: record.target,
            status: status.to_owned(),
            can_undo: status == "committed",
        });
    }

    // Also inspect legacy Python `GecmisIslem.py` JSONL logs (`Islemler.jsonl` and `MediAsist_*.jsonl`)
    let mut legacy_logs: Vec<PathBuf> = Vec::new();
    let default_legacy = root.join("Islemler.jsonl");
    if default_legacy.is_file() {
        legacy_logs.push(default_legacy);
    }
    if let Ok(entries) = fs::read_dir(root) {
        let mut py_logs: Vec<PathBuf> = entries
            .flatten()
            .filter_map(|e| {
                let name = e.file_name().into_string().ok()?;
                if name.starts_with("MediAsist_") && name.ends_with(".jsonl") && e.path().is_file() {
                    Some(e.path())
                } else {
                    None
                }
            })
            .collect();
        py_logs.sort();
        py_logs.reverse();
        legacy_logs.extend(py_logs.into_iter().take(20));
    }

    let mut legacy_idx = 0usize;
    for legacy_log in legacy_logs {
        let file_label = legacy_log
            .file_name()
            .and_then(|n| n.to_str())
            .unwrap_or("legacy.jsonl")
            .to_owned();
        match plan_legacy_journal_undo(&legacy_log, &AtomicBool::new(false)) {
            Ok(steps) => {
                for (current_path, original_path) in steps.into_iter().take(20) {
                    out.push(RecoveryJournalEntryDto {
                        id: format!("legacy-{legacy_idx}"),
                        kind: "legacy".to_owned(),
                        source: original_path.to_string_lossy().into_owned(),
                        target: current_path.to_string_lossy().into_owned(),
                        status: "committed".to_owned(),
                        can_undo: false,
                    });
                    legacy_idx += 1;
                }
            }
            Err(reason) => {
                out.push(RecoveryJournalEntryDto {
                    id: format!("legacy-{legacy_idx}"),
                    kind: "legacy".to_owned(),
                    source: file_label,
                    target: reason,
                    status: "review".to_owned(),
                    can_undo: false,
                });
                legacy_idx += 1;
            }
        }
    }

    out
}

#[tauri::command]
pub async fn scan_release_recovery_folder<R: Runtime>(
    window: WebviewWindow<R>,
    pick_new_folder: bool,
    state: State<'_, ReleaseRecoveryState>,
    jobs: State<'_, ReleaseJobCenter>,
) -> Result<ReleaseRecoveryScanDto, AppError> {
    let folder = if pick_new_folder {
        super::folder_picker::pick_folder(window).await?
    } else {
        let prev = state
            .last_folder
            .lock()
            .map_err(|_| io_err("Kurtarma klasörü okunamadı."))?
            .clone();
        match prev {
            Some(f) => f,
            None => super::folder_picker::pick_folder(window).await?,
        }
    };

    let folder_label = folder
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("Klasör")
        .to_owned();
    let (job_id, cancel) = jobs.start_job(
        &format!("Kurtarma Taraması · {folder_label}"),
        "Yedek kalıntıları ve işlem günlükleri taranıyor…",
    );

    let mkv_dir = discover_verified_tool_folder("mkvtoolnix", None);
    let scan_res = tauri::async_runtime::spawn_blocking(move || {
        let (root, _) = inspect_root(&folder).map_err(|_| invalid("Geçerli bir klasör seçin."))?;
        let remnants =
            scan_recovery_candidates(&root, mkv_dir.as_deref(), &cancel).map_err(|m| io_err(&m))?;
        if cancel.load(std::sync::atomic::Ordering::Relaxed) {
            return Err(job_cancelled_error());
        }
        let journals = scan_folder_journals(&root);
        Ok::<_, AppError>((root, remnants, journals))
    })
    .await
    .map_err(|_| io_err("Kurtarma taraması yarıda kesildi."))?;

    match scan_res {
        Ok((root, remnants, journals)) => {
            *state
                .last_folder
                .lock()
                .map_err(|_| io_err("Klasör saklanamadı."))? = Some(root.clone());
            *state
                .last_findings
                .lock()
                .map_err(|_| io_err("Bulgular saklanamadı."))? = remnants.clone();
            jobs.finish_job(
                &job_id,
                "done",
                &format!(
                    "{} kalıntı · {} işlem günlüğü bulundu.",
                    remnants.len(),
                    journals.len()
                ),
            );
            Ok(ReleaseRecoveryScanDto {
                folder: root.to_string_lossy().into_owned(),
                remnants,
                journals,
            })
        }
        Err(err) if err.code == ErrorCode::Cancelled => {
            jobs.finish_job(&job_id, "cancelled", "Tarama iptal edildi.");
            Err(err)
        }
        Err(err) => {
            jobs.finish_job(&job_id, "failed", &err.message);
            Err(err)
        }
    }
}

#[tauri::command]
pub async fn export_release_recovery_csv<R: Runtime>(
    window: WebviewWindow<R>,
    state: State<'_, ReleaseRecoveryState>,
) -> Result<String, AppError> {
    let findings = state
        .last_findings
        .lock()
        .map_err(|_| io_err("Kurtarma bulguları okunamadı."))?
        .clone();
    let dir = super::folder_picker::pick_folder(window).await?;
    tauri::async_runtime::spawn_blocking(move || {
        let saved = save_recovery_report_csv(&dir, &findings).map_err(|m| io_err(&m))?;
        Ok(saved
            .file_name()
            .and_then(|n| n.to_str())
            .unwrap_or("Kurtarma_Raporu.csv")
            .to_owned())
    })
    .await
    .map_err(|_| io_err("Kurtarma CSV raporu kaydedilemedi."))?
}

#[tauri::command]
pub async fn preview_release_backup_restore(
    backup_file: String,
    state: State<'_, ReleaseRecoveryState>,
) -> Result<RestorePreviewPlan, AppError> {
    let root = state
        .last_folder
        .lock()
        .map_err(|_| io_err("Kurtarma klasörü okunamadı."))?
        .clone()
        .ok_or_else(|| invalid("Önce bir klasör tarayın."))?;
    let mkv_dir = discover_verified_tool_folder("mkvtoolnix", None);
    tauri::async_runtime::spawn_blocking(move || {
        let candidate = PathBuf::from(&backup_file);
        let canon_root = fs::canonicalize(&root).unwrap_or(root);
        let canon_cand =
            fs::canonicalize(&candidate).map_err(|_| invalid("Yedek dosyası bulunamadı."))?;
        if !canon_cand.starts_with(&canon_root) {
            return Err(invalid("Yalnız taranan klasör içindeki yedekler geri yüklenebilir."));
        }
        preview_backup_restore(&canon_cand, mkv_dir.as_deref(), &AtomicBool::new(false))
            .map_err(|m| conflict(&m))
    })
    .await
    .map_err(|_| io_err("Yedek geri yükleme önizlemesi hazırlanamadı."))?
}

#[tauri::command]
pub async fn apply_release_backup_restore(
    plan: RestorePreviewPlan,
    confirmed: bool,
    jobs: State<'_, ReleaseJobCenter>,
) -> Result<String, AppError> {
    if !confirmed {
        return Err(invalid("Yedek geri yükleme için açık onay gerekli."));
    }
    let (job_id, cancel) =
        jobs.start_job("Yedek Geri Yükleme", "SHA-256 doğrulanarak geri yükleniyor…");
    let res = tauri::async_runtime::spawn_blocking(move || {
        let out = restore_backup(&plan, &cancel).map_err(|m| conflict(&m))?;
        Ok::<_, AppError>(
            out.file_name()
                .and_then(|n| n.to_str())
                .unwrap_or("kurtarilan.mkv")
                .to_owned(),
        )
    })
    .await
    .map_err(|_| io_err("Yedek geri yükleme tamamlanamadı."))?;

    match &res {
        Ok(name) => jobs.finish_job(&job_id, "done", &format!("Geri yüklendi: {name} (.backup korundu)")),
        Err(err) => jobs.finish_job(&job_id, "failed", &err.message),
    }
    res
}

#[tauri::command]
pub async fn undo_release_recovery_journal(
    id: String,
    state: State<'_, ReleaseRecoveryState>,
    jobs: State<'_, ReleaseJobCenter>,
) -> Result<String, AppError> {
    let root = state
        .last_folder
        .lock()
        .map_err(|_| io_err("Kurtarma klasörü okunamadı."))?
        .clone()
        .ok_or_else(|| invalid("Önce bir klasör tarayın."))?;
    if id.is_empty()
        || id.len() > 80
        || !id.chars().all(|c| c.is_ascii_alphanumeric() || c == '-')
    {
        return Err(invalid("Geçersiz işlem günlüğü kimliği."));
    }

    let (job_id, cancel) = jobs.start_job("Günlükten Geri Alma", &format!("İşlem #{id} geri alınıyor…"));
    let res = tauri::async_runtime::spawn_blocking(move || {
        let journal_name = format!(".mediasist-move-{id}.jsonl");
        let rollback_name = format!(".mediasist-rollback-{id}.jsonl");
        let desc = describe_journal(&root, &journal_name)
            .map_err(|_| invalid("Taşıma günlüğü okunamadı."))?;
        undo_committed(&root, &journal_name, &rollback_name, &cancel).map_err(|e| match e {
            JournalError::UndoConflict | JournalError::Verification(_) => {
                conflict("Taşınan dosya sonradan değişmiş veya eski ad dolu; güvenli geri alma reddedildi.")
            }
            _ => io_err("Taşıma geri alınamadı."),
        })?;
        Ok::<_, AppError>(desc.source)
    })
    .await
    .map_err(|_| io_err("Geri alma görevi yarıda kesildi."))?;

    match &res {
        Ok(restored) => jobs.finish_job(&job_id, "done", &format!("Geri alındı: {restored}")),
        Err(err) => jobs.finish_job(&job_id, "failed", &err.message),
    }
    res
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        file_safety::{open_existing_file, tests::TestDirectory},
        naming::{BatchItem, RenameEntry, execute_batch},
    };

    #[test]
    fn post_move_modified_file_and_occupied_source_trigger_conflict_without_data_loss() {
        let dir = TestDirectory::new();
        let src = dir.0.join("Film.2024.mkv");
        let tgt = dir.0.join("Film.(2024).mkv");
        fs::write(&src, b"original-video-bytes").unwrap();

        let cancel = AtomicBool::new(false);
        let expected = open_existing_file(&dir.0, "Film.2024.mkv")
            .unwrap()
            .fingerprint(&cancel)
            .unwrap();
        let items = vec![BatchItem {
            rename: RenameEntry {
                source: "Film.2024.mkv".into(),
                target: "Film.(2024).mkv".into(),
            },
            expected,
            journal: ".mediasist-move-testconflict1.jsonl".into(),
            rollback_journal: ".mediasist-rollback-testconflict1.jsonl".into(),
        }];
        execute_batch(&dir.0, &items, &cancel).unwrap();
        assert!(!src.exists());
        assert_eq!(fs::read(&tgt).unwrap(), b"original-video-bytes");

        // 1. Scan journals detects committed entry
        let scanned = scan_folder_journals(&dir.0);
        assert_eq!(scanned.len(), 1);
        assert_eq!(scanned[0].status, "committed");
        assert!(scanned[0].can_undo);

        // 2. Modify target file after move -> undo MUST reject with UndoConflict and preserve modified bytes!
        fs::write(&tgt, b"user-edited-after-rename-bytes").unwrap();
        let err = undo_committed(
            &dir.0,
            ".mediasist-move-testconflict1.jsonl",
            ".mediasist-rollback-testconflict1.jsonl",
            &cancel,
        )
        .unwrap_err();
        assert!(matches!(err, JournalError::UndoConflict));
        assert_eq!(fs::read(&tgt).unwrap(), b"user-edited-after-rename-bytes");
        assert!(!src.exists());

        // 3. Restore original bytes, place another file at source -> undo MUST reject collision!
        fs::write(&tgt, b"original-video-bytes").unwrap();
        fs::write(&src, b"new-unrelated-file").unwrap();
        let err2 = undo_committed(
            &dir.0,
            ".mediasist-move-testconflict1.jsonl",
            ".mediasist-rollback-testconflict1b.jsonl",
            &cancel,
        )
        .unwrap_err();
        assert!(matches!(err2, JournalError::UndoConflict));
        assert_eq!(fs::read(&src).unwrap(), b"new-unrelated-file");
        assert_eq!(fs::read(&tgt).unwrap(), b"original-video-bytes");
    }
}
