//! Unified Operation Center (`İşlem Merkezi`) for production & development builds:
//! tracks active jobs with real cancellation tokens, progress details, persistent JSONL
//! history (`Oturumlar/islem-merkezi.jsonl`), and live CPU/RAM system metrics.
#![cfg(windows)]
#![cfg_attr(test, allow(dead_code))]

use crate::{
    contracts::{AppError, ErrorCode},
    system_metrics::{LiveSystemMetricsDto, SystemMetricsState},
};
use std::{
    collections::{HashMap, VecDeque},
    fs,
    path::PathBuf,
    sync::{
        Arc, Mutex,
        atomic::{AtomicBool, AtomicU64, Ordering},
    },
};
use tauri::State;

const MAX_ENTRIES: usize = 300;

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ReleaseJobEntryDto {
    pub id: String,
    pub title: String,
    pub state: String, // "active" | "done" | "failed" | "cancelled"
    pub detail: String,
    pub updated_at: String,
    #[serde(default)]
    pub updated_date: String,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ReleaseOperationsSnapshotDto {
    pub entries: Vec<ReleaseJobEntryDto>,
    pub active_count: usize,
    pub done_count: usize,
    pub failed_count: usize,
    pub cancelled_count: usize,
    pub metrics: LiveSystemMetricsDto,
}

pub struct ReleaseJobCenter {
    next_id: AtomicU64,
    active_tokens: Mutex<HashMap<String, Arc<AtomicBool>>>,
    entries: Mutex<VecDeque<ReleaseJobEntryDto>>,
    log_path: Option<PathBuf>,
}

impl Default for ReleaseJobCenter {
    fn default() -> Self {
        let log_path = default_operation_log_path();
        let loaded = log_path
            .as_deref()
            .map(load_persisted_entries)
            .unwrap_or_default();
        Self {
            next_id: AtomicU64::new(1000),
            active_tokens: Mutex::new(HashMap::new()),
            entries: Mutex::new(loaded),
            log_path,
        }
    }
}

fn default_operation_log_path() -> Option<PathBuf> {
    let base = std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .map(|p| p.join("MediAsist").join("Oturumlar"))?;
    if fs::create_dir_all(&base).is_ok() {
        Some(base.join("islem-merkezi.jsonl"))
    } else {
        None
    }
}

fn load_persisted_entries(path: & std::path::Path) -> VecDeque<ReleaseJobEntryDto> {
    let Ok(raw) = fs::read_to_string(path) else {
        return VecDeque::new();
    };
    let mut out = VecDeque::new();
    for line in raw.lines().rev().take(MAX_ENTRIES) {
        if let Ok(mut entry) = serde_json::from_str::<ReleaseJobEntryDto>(line) {
            if entry.state == "active" {
                entry.state = "failed".to_owned();
                entry.detail = format!("{} (Önceki oturum beklenmedik biçimde kapandı)", entry.detail);
            }
            out.push_back(entry);
        }
    }
    out
}

fn now_stamp() -> String {
    chrono::Local::now().format("%H:%M:%S").to_string()
}

fn now_date() -> String {
    chrono::Local::now().format("%Y-%m-%d").to_string()
}

impl ReleaseJobCenter {
    pub fn start_job(&self, title: &str, detail: &str) -> (String, Arc<AtomicBool>) {
        let seq = self.next_id.fetch_add(1, Ordering::Relaxed);
        let started_at = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH).unwrap_or_default().as_nanos();
        let id = format!("op-{}-{started_at}-{seq}", std::process::id());
        let token = Arc::new(AtomicBool::new(false));
        if let Ok(mut map) = self.active_tokens.lock() {
            map.insert(id.clone(), Arc::clone(&token));
        }
        let entry = ReleaseJobEntryDto {
            id: id.clone(),
            title: title.to_owned(),
            state: "active".to_owned(),
            detail: detail.to_owned(),
            updated_at: now_stamp(),
            updated_date: now_date(),
        };
        if let Ok(mut list) = self.entries.lock() {
            list.push_front(entry.clone());
            while list.len() > MAX_ENTRIES {
                list.pop_back();
            }
        }
        self.rewrite_persisted_snapshot();
        (id, token)
    }

    pub fn update_detail(&self, id: &str, detail: &str) {
        if let Ok(mut list) = self.entries.lock()
            && let Some(item) = list.iter_mut().find(|e| e.id == id)
        {
            item.detail = detail.to_owned();
            item.updated_at = now_stamp();
            item.updated_date = now_date();
        }
    }

    pub fn finish_job(&self, id: &str, state: &str, detail: &str) {
        if let Ok(mut map) = self.active_tokens.lock() {
            map.remove(id);
        }
        let mut updated = None;
        if let Ok(mut list) = self.entries.lock()
            && let Some(item) = list.iter_mut().find(|e| e.id == id)
        {
            item.state = state.to_owned();
            item.detail = detail.to_owned();
            item.updated_at = now_stamp();
            item.updated_date = now_date();
            updated = Some(item.clone());
        }
        if let Some(entry) = updated {
            self.rewrite_persisted_snapshot();
            let _ = entry;
        }
    }

    pub fn cancel(&self, id: Option<&str>) -> bool {
        let Ok(map) = self.active_tokens.lock() else {
            return false;
        };
        if let Some(target) = id {
            if let Some(tok) = map.get(target) {
                tok.store(true, Ordering::Release);
                return true;
            }
            return false;
        }
        if map.is_empty() {
            return false;
        }
        for tok in map.values() {
            tok.store(true, Ordering::Release);
        }
        true
    }

    pub fn clear_finished(&self) {
        if let Ok(mut list) = self.entries.lock() {
            list.retain(|e| e.state == "active");
        }
        self.rewrite_persisted_snapshot();
    }

    pub fn snapshot(&self, metrics: LiveSystemMetricsDto) -> ReleaseOperationsSnapshotDto {
        let entries: Vec<ReleaseJobEntryDto> = self
            .entries
            .lock()
            .map(|q| q.iter().cloned().collect())
            .unwrap_or_default();
        let active_count = entries.iter().filter(|e| e.state == "active").count();
        let done_count = entries.iter().filter(|e| e.state == "done").count();
        let failed_count = entries.iter().filter(|e| e.state == "failed").count();
        let cancelled_count = entries.iter().filter(|e| e.state == "cancelled").count();
        ReleaseOperationsSnapshotDto {
            entries,
            active_count,
            done_count,
            failed_count,
            cancelled_count,
            metrics,
        }
    }

    fn rewrite_persisted_snapshot(&self) {
        let Some(path) = self.log_path.as_deref() else { return };
        let Some((root, name)) = path.parent().zip(path.file_name().and_then(|name| name.to_str())) else { return };
        let Ok(entries) = self.entries.lock() else { return };
        let mut payload = Vec::new();
        for entry in entries.iter().rev() {
            if let Err(error) = serde_json::to_writer(&mut payload, entry) {
                eprintln!("İşlem günlüğü hazırlanamadı: {error}");
                return;
            }
            payload.push(b'\n');
        }
        if crate::file_safety::replace_owned_bytes(root, name, &payload, &AtomicBool::new(false)).is_err() {
            eprintln!("İşlem günlüğü kaydedilemedi.");
        }
    }

}

#[tauri::command]
pub fn get_release_operations_snapshot(
    jobs: State<'_, ReleaseJobCenter>,
    metrics: State<'_, SystemMetricsState>,
) -> Result<ReleaseOperationsSnapshotDto, AppError> {
    Ok(jobs.snapshot(metrics.sample()))
}

#[tauri::command]
pub fn cancel_release_operation(
    task_id: Option<String>,
    jobs: State<'_, ReleaseJobCenter>,
    integrity: State<'_, super::release_integrity::IntegrityJobs>,
) -> Result<bool, AppError> {
    let mut cancelled_any = jobs.cancel(task_id.as_deref());
    if task_id.is_none()
        && let Ok(c) = super::release_integrity::cancel_archive_integrity(integrity)
    {
        cancelled_any |= c;
    }
    Ok(cancelled_any)
}

#[tauri::command]
pub fn clear_release_operation_history(
    jobs: State<'_, ReleaseJobCenter>,
) -> Result<(), AppError> {
    jobs.clear_finished();
    Ok(())
}

pub fn job_cancelled_error() -> AppError {
    AppError {
        code: ErrorCode::Cancelled,
        message: "İşlem kullanıcı tarafından iptal edildi.".to_owned(),
        retryable: true,
    }
}
