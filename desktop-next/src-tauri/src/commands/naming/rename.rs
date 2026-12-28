use super::{DevelopmentProfile, invalid};
use crate::{
    contracts::{AppError, ErrorCode},
    file_safety::{
        ExistingPathError, inspect_existing, inspect_root,
        journal::{JournalError, describe_journal, undo_committed},
        open_existing_file, windows_relative_path,
    },
    naming::{BatchError, BatchItem, RenameEntry, check_rename_plan, execute_batch},
};
use std::{
    collections::HashSet,
    fs, io,
    path::{Path, PathBuf},
    sync::{Mutex, atomic::{AtomicBool, AtomicU64, Ordering}},
    time::{SystemTime, UNIX_EPOCH},
};
use tauri::{Emitter, Manager, Runtime, State, WebviewWindow};

static NEXT_PLAN: AtomicU64 = AtomicU64::new(1);
const MAX_BATCH: usize = 500;

pub struct DevelopmentRenameState {
    root: Option<PathBuf>,
    selected_root: Mutex<Option<PathBuf>>,
    last_output_dir: Mutex<Option<PathBuf>>,
    prepared: Mutex<Option<PreparedRename>>,
}

impl DevelopmentRenameState {
    pub fn new(root: Option<PathBuf>) -> Self {
        Self {
            root,
            selected_root: Mutex::new(None),
            last_output_dir: Mutex::new(None),
            prepared: Mutex::new(None),
        }
    }

    pub fn resolve_naming_file_path(&self, source: &str) -> Option<PathBuf> {
        if let Ok(guard) = self.prepared.lock()
            && let Some(plan) = guard.as_ref()
        {
            let candidate = plan.root.join(source);
            if candidate.is_file() {
                return Some(candidate);
            }
        }
        if let Ok(guard) = self.last_output_dir.lock()
            && let Some(dir) = guard.as_ref()
        {
            let candidate = dir.join(source);
            if candidate.is_file() {
                return Some(candidate);
            }
        }
        None
    }

    pub fn last_working_dir(&self) -> Option<PathBuf> {
        if let Ok(guard) = self.last_output_dir.lock()
            && let Some(dir) = guard.as_ref()
            && dir.is_dir()
        {
            return Some(dir.clone());
        }
        if let Ok(guard) = self.prepared.lock()
            && let Some(plan) = guard.as_ref()
        {
            let dir = plan.archive_origin.as_ref().unwrap_or(&plan.root);
            if dir.is_dir() {
                return Some(dir.clone());
            }
        }
        if let Ok(guard) = self.selected_root.lock()
            && let Some(dir) = guard.as_ref()
            && dir.is_dir()
        {
            return Some(dir.clone());
        }
        None
    }

    #[cfg(all(not(test), debug_assertions))]
    pub fn from_environment() -> Self {
        Self::new(
            std::env::var_os("MEDIASIST_DEV_RENAME_ROOT")
                .map(PathBuf::from)
                .filter(|root| root.is_absolute()),
        )
    }

    fn history_root(&self) -> Result<PathBuf, AppError> {
        self.root.clone().or_else(|| self.selected_root.lock().ok()?.clone())
            .ok_or_else(|| invalid("Önce bir dosya taşıma klasörü seçin."))
    }

    pub fn set_selected_root(&self, root: PathBuf) {
        if let Ok(mut guard) = self.selected_root.lock() {
            *guard = Some(root);
        }
    }
}

const ARCHIVE_HISTORY_PREFIX: &str = ".mediasist-archive-history-";
const ARCHIVE_TRANSFER_PREFIX: &str = ".mediasist-archive-transfer-";
const ARCHIVE_UNDO_PREFIX: &str = ".mediasist-archive-undo-";

#[derive(serde::Serialize, serde::Deserialize)]
struct ArchiveHistory {
    staging: PathBuf,
    destination: PathBuf,
    name: String,
}

fn archive_history_root<R: Runtime>(app: &tauri::AppHandle<R>) -> Option<PathBuf> {
    app.path().app_local_data_dir().ok().map(|path| path.join("ArchiveHistory"))
}

fn save_archive_history(root: &Path, id: &str, record: &ArchiveHistory, cancel: &AtomicBool) -> Result<(), AppError> {
    fs::create_dir_all(root).map_err(|_| invalid("Arşiv geçmişi klasörü açılamadı."))?;
    let data = serde_json::to_vec(record).map_err(|_| invalid("Arşiv geçmişi kaydedilemedi."))?;
    crate::file_safety::publish_bytes(root, &format!("{ARCHIVE_HISTORY_PREFIX}{id}{LOG_SUFFIX}"), &data, cancel)
        .map_err(|_| invalid("Arşiv geçmişi kaydedilemedi."))
}

fn read_archive_history(root: &Path, id: &str) -> Option<ArchiveHistory> {
    use std::io::Read;
    let mut file = open_existing_file(root, &format!("{ARCHIVE_HISTORY_PREFIX}{id}{LOG_SUFFIX}")).ok()?;
    let mut data = Vec::new();
    file.reader().take(64 * 1024 + 1).read_to_end(&mut data).ok()?;
    if data.len() > 64 * 1024 { return None; }
    let record: ArchiveHistory = serde_json::from_slice(&data).ok()?;
    if !record.staging.is_absolute() || !record.destination.is_absolute()
        || windows_relative_path(&record.name).is_err() { return None; }
    Some(record)
}

fn archive_history_entry(id: &str, record: &ArchiveHistory) -> HistoryEntry {
    use crate::file_safety::transfer::describe_transfer;
    let forward = describe_transfer(&record.staging, &record.destination,
        &format!("{ARCHIVE_TRANSFER_PREFIX}{id}{LOG_SUFFIX}"));
    let reverse_name = format!("{ARCHIVE_UNDO_PREFIX}{id}{LOG_SUFFIX}");
    let status = match forward {
        Ok(forward) if forward.committed && forward.source == record.name && forward.target == record.name => {
            match inspect_existing(&record.destination, &reverse_name) {
                Ok(_) if describe_transfer(&record.destination, &record.staging, &reverse_name)
                    .is_ok_and(|reverse| reverse.committed && reverse.reverses(&forward)) => "undone",
                Err(ExistingPathError::Io { source, .. }) if source.kind() == io::ErrorKind::NotFound => "committed",
                _ => "review",
            }
        }
        _ => "review",
    };
    HistoryEntry {
        id: id.to_owned(),
        source: record.staging.join(&record.name).display().to_string(),
        target: record.destination.join(&record.name).display().to_string(),
        status,
        can_undo: status == "committed",
        can_resume: false,
        resume_undo: false,
    }
}

struct PreparedRename {
    id: String,
    root: PathBuf,
    archive_origin: Option<PathBuf>,
    items: Vec<BatchItem>,
    nested_archives: Vec<(PathBuf, Vec<PathBuf>)>,
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct RenamePreview {
    schema_version: u8,
    id: String,
    source: String,
    target: String,
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct AppliedRename {
    schema_version: u8,
    id: String,
    target: String,
    warnings: Vec<String>,
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct BatchRenamePreview {
    schema_version: u8,
    id: String,
    moves: Vec<PlannedMove>,
}

#[derive(serde::Serialize, serde::Deserialize)]
pub struct PlannedMove {
    source: String,
    target: String,
}

fn error(code: ErrorCode, message: &str, retryable: bool) -> AppError {
    AppError { code, message: message.into(), retryable }
}

#[tauri::command]
pub async fn prepare_development_rename<R: Runtime>(
    window: WebviewWindow<R>,
    state: State<'_, DevelopmentRenameState>,
    filename: String,
    profile: DevelopmentProfile,
) -> Result<RenamePreview, AppError> {
    let root = selection_root(window, &state).await?;
    let plan = prepare_plan(root, &state, vec![filename], profile).await?;
    Ok(single_preview(plan))
}

#[cfg(not(debug_assertions))]
async fn unpack_archive_if_needed<R: Runtime>(
    app: &tauri::AppHandle<R>,
    rar_state: &State<'_, crate::commands::archive::ReleaseRarTools>,
    paths: Vec<PathBuf>,
) -> Result<Vec<PathBuf>, AppError> {
    let rar_first = crate::archive::media_rar::resolve_dropped_rar_paths(&paths);
    let is_zip = paths.len() == 1
        && paths[0]
            .extension()
            .and_then(|e| e.to_str())
            .is_some_and(|e| e.eq_ignore_ascii_case("zip"));
    let is_dir = paths.len() == 1 && paths[0].is_dir();
    if rar_first.is_none() && !is_zip && !is_dir {
        return Ok(paths);
    }
    let rar_tools = if rar_first.is_some() {
        Some(crate::commands::archive::rar_tools(rar_state)?)
    } else {
        None
    };
    let app_clone = app.clone();
    tauri::async_runtime::spawn_blocking(move || {
        let folder = if let Some(first) = rar_first {
            let tools = rar_tools.expect("rar tools checked");
            crate::commands::archive::import_rar_at(&app_clone, &first, &tools)?.folder
        } else if is_zip {
            crate::commands::archive::import_zip_at(&app_clone, &paths[0])?.folder
        } else {
            paths[0].clone()
        };
        let inv = crate::archive::inventory(&folder, &AtomicBool::new(false))
            .map_err(|_| invalid("Seçilen klasör veya arşiv taranamadı."))?;
        let mut by_parent: std::collections::BTreeMap<PathBuf, Vec<PathBuf>> = std::collections::BTreeMap::new();
        for entry in inv.entries {
            let full = folder.join(&entry.relative);
            if let Some(parent) = full.parent() {
                by_parent.entry(parent.to_path_buf()).or_default().push(full);
            }
        }
        let files = by_parent
            .into_values()
            .find(|v| !v.is_empty())
            .unwrap_or_default()
            .into_iter()
            .take(MAX_BATCH)
            .collect::<Vec<_>>();
        if files.is_empty() {
            return Err(invalid("Seçilen klasör veya arşivde işlenebilir dosya bulunamadı."));
        }
        Ok::<_, AppError>(files)
    })
    .await
    .map_err(|_| invalid("Seçilen kaynak çözümlenemedi."))?
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn prepare_selected_rename<R: Runtime>(
    window: WebviewWindow<R>,
    app: tauri::AppHandle<R>,
    state: State<'_, DevelopmentRenameState>,
    rar_state: State<'_, crate::commands::archive::ReleaseRarTools>,
    profile: DevelopmentProfile,
    automatic_kind: Option<bool>,
) -> Result<RenamePreview, AppError> {
    let selected = crate::commands::folder_picker::pick_file(window).await?;
    let resolved = unpack_archive_if_needed(&app, &rar_state, vec![selected]).await?;
    let first = resolved.into_iter().next().ok_or_else(|| invalid("Geçerli bir dosya seçin."))?;
    prepare_single_selection(&first, &state, profile, automatic_kind.unwrap_or(false)).await
}

#[cfg(debug_assertions)]
#[tauri::command]
pub async fn prepare_selected_rename<R: Runtime>(
    window: WebviewWindow<R>,
    state: State<'_, DevelopmentRenameState>,
    profile: DevelopmentProfile,
) -> Result<RenamePreview, AppError> {
    let selected = crate::commands::folder_picker::pick_file(window).await?;
    prepare_single_selection(&selected, &state, profile, false).await
}

async fn prepare_single_selection(
    selected: &Path, state: &DevelopmentRenameState, profile: DevelopmentProfile, automatic_kind: bool,
) -> Result<RenamePreview, AppError> {
    let filename = selected.file_name().and_then(|name| name.to_str())
        .ok_or_else(|| invalid("Geçerli bir dosya seçin."))?.to_owned();
    let root = selected.parent().filter(|root| root.is_absolute())
        .ok_or_else(|| invalid("Dosyanın bulunduğu klasör okunamadı."))?.to_owned();
    let plan = prepare_plan_with_options(root, state, vec![filename], profile, false, None, None, automatic_kind).await?;
    Ok(single_preview(plan))
}

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
#[serde(tag = "kind", rename_all = "camelCase")]
pub enum DroppedRenamePlan {
    Single { plan: RenamePreview },
    Batch { plan: BatchRenamePreview },
}

#[cfg(not(debug_assertions))]
fn is_archive_path(p: &Path) -> bool {
    p.is_file()
        && p.extension()
            .and_then(|e| e.to_str())
            .is_some_and(|e| matches!(e.to_ascii_lowercase().as_str(), "zip" | "rar" | "7z"))
}

#[cfg(not(debug_assertions))]
fn emit_archive_extract_progress<R: Runtime>(app: &tauri::AppHandle<R>, arch_abs: &Path) {
    let ext = arch_abs
        .extension()
        .and_then(|e| e.to_str())
        .map(|e| e.to_ascii_lowercase())
        .unwrap_or_default();
    let label = match ext.as_str() {
        "rar" => "RAR",
        "zip" => "ZIP",
        "7z" => "7Z",
        _ => "arşiv",
    };
    let _ = app.emit("mediasist-naming-progress", format!("Dosyalar {label} arşivinden ayıklanıyor…"));
}

#[cfg(not(debug_assertions))]
fn extract_single_archive_to_temp<R: Runtime>(
    app: &tauri::AppHandle<R>,
    arch_abs: &Path,
    rar_tools: Option<&Path>,
) -> Option<PathBuf> {
    emit_archive_extract_progress(app, arch_abs);
    let ext = arch_abs
        .extension()
        .and_then(|e| e.to_str())
        .map(|e| e.to_ascii_lowercase())
        .unwrap_or_default();
    if ext == "zip" {
        crate::commands::archive::import_zip_at(app, arch_abs)
            .map(|i| i.folder)
            .or_else(|_| {
                if let Some(tools) = rar_tools {
                    crate::commands::archive::import_rar_at(app, arch_abs, tools).map(|i| i.folder)
                } else {
                    Err(invalid("ZIP açılamadı."))
                }
            })
            .ok()
    } else if let Some(tools) = rar_tools {
        crate::commands::archive::import_rar_at(app, arch_abs, tools)
            .map(|i| i.folder)
            .ok()
    } else {
        None
    }
}

#[cfg(not(debug_assertions))]
fn extract_multiple_archives_to_staging<R: Runtime>(
    app: &tauri::AppHandle<R>,
    archives: &[PathBuf],
    rar_tools: Option<&Path>,
) -> Result<(PathBuf, Vec<String>), AppError> {
    let base_dir = app
        .path()
        .app_local_data_dir()
        .unwrap_or_else(|_| std::env::temp_dir())
        .join("ArchiveStaging");
    fs::create_dir_all(&base_dir).map_err(|_| invalid("Geçici arşiv çalışma klasörü açılamadı."))?;
    let stamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    let staging = base_dir.join(format!("batch-{stamp}"));
    fs::create_dir_all(&staging).map_err(|_| invalid("Geçici arşiv klasörü oluşturulamadı."))?;

    let mut collected = Vec::new();
    for (idx, arch_abs) in archives.iter().enumerate() {
        let Some(tmp_dir) = extract_single_archive_to_temp(app, arch_abs, rar_tools) else {
            continue;
        };
        let stem = arch_abs
            .file_stem()
            .and_then(|s| s.to_str())
            .filter(|s| !s.is_empty())
            .unwrap_or("arsiv");
        let bucket_name = if archives.len() == 1 {
            String::new()
        } else {
            format!("{:02}_{stem}", idx + 1)
        };
        let dest_base = if bucket_name.is_empty() {
            staging.clone()
        } else {
            staging.join(&bucket_name)
        };
        if let Ok(inv) = crate::archive::inventory(&tmp_dir, &AtomicBool::new(false)) {
            for entry in inv.entries {
                let src = tmp_dir.join(&entry.relative);
                let dst = dest_base.join(&entry.relative);
                if let Some(p) = dst.parent() {
                    let _ = fs::create_dir_all(p);
                }
                if fs::rename(&src, &dst).is_ok() || fs::copy(&src, &dst).is_ok() {
                    if let Ok(rel) = dst.strip_prefix(&staging) {
                        collected.push(rel.to_string_lossy().replace('\\', "/"));
                    }
                }
            }
        }
        let _ = fs::remove_dir_all(&tmp_dir);
    }
    if collected.is_empty() {
        let _ = fs::remove_dir_all(&staging);
        return Err(invalid("Seçilen arşivlerde işlenebilir dosya bulunamadı."));
    }
    Ok((staging, collected))
}

#[cfg(not(debug_assertions))]
fn collect_nested_archives(dir: &Path, out: &mut Vec<PathBuf>, depth: usize) {
    if depth > 6 {
        return;
    }
    let Ok(entries) = fs::read_dir(dir) else { return };
    for entry in entries.flatten() {
        let p = entry.path();
        if p.is_dir() {
            collect_nested_archives(&p, out, depth + 1);
        } else if is_archive_path(&p) {
            out.push(p);
        }
    }
}

#[cfg(not(debug_assertions))]
fn extract_nested_archives_videos_in_targets<R: Runtime>(
    app: &tauri::AppHandle<R>,
    root: &Path,
    targets: &[PathBuf],
    rar_tools: Option<&Path>,
) -> (Vec<String>, Vec<(PathBuf, Vec<PathBuf>)>) {
    let is_video = |rel: &str| {
        Path::new(rel)
            .extension()
            .and_then(|e| e.to_str())
            .is_some_and(|e| matches!(
                e.to_ascii_lowercase().as_str(),
                "mkv" | "mp4" | "avi" | "mov" | "m4v" | "wmv" | "ts" | "webm" | "flv" | "mpg" | "mpeg"
            ))
    };
    let mut archives = Vec::new();
    for target in targets {
        if target.is_dir() {
            collect_nested_archives(target, &mut archives, 0);
        } else if is_archive_path(target) {
            archives.push(target.clone());
        }
    }
    archives.sort();
    archives.dedup();
    let mut extra_entries = Vec::new();
    let mut nested_archives = Vec::new();
    for arch_abs in archives {
        let Some(tmp_dir) = extract_single_archive_to_temp(app, &arch_abs, rar_tools) else {
            continue;
        };
        let mut extracted_from_this = Vec::new();
        if let Ok(inv) = crate::archive::inventory(&tmp_dir, &AtomicBool::new(false)) {
            let zip_videos: Vec<String> = inv
                .entries
                .into_iter()
                .map(|e| e.relative)
                .filter(|r| is_video(r))
                .collect();
            if !zip_videos.is_empty() {
                let arch_parent = arch_abs.parent().unwrap_or(root);
                let arch_stem = arch_abs
                    .file_stem()
                    .and_then(|s| s.to_str())
                    .unwrap_or("arsiv");
                let dest_dir = arch_parent.join(arch_stem);
                if fs::create_dir_all(&dest_dir).is_ok() {
                    for rel_v in zip_videos {
                        let src_v = tmp_dir.join(&rel_v);
                        let dst_v = dest_dir.join(&rel_v);
                        if let Some(p) = dst_v.parent() {
                            let _ = fs::create_dir_all(p);
                        }
                        if (!dst_v.exists() && fs::copy(&src_v, &dst_v).is_ok()) || dst_v.exists() {
                            if let Ok(rel_to_root) = dst_v.strip_prefix(root) {
                                extra_entries.push(
                                    rel_to_root.to_string_lossy().replace('\\', "/"),
                                );
                                extracted_from_this.push(dst_v);
                            }
                        }
                    }
                }
            }
        }
        if !extracted_from_this.is_empty() {
            nested_archives.push((arch_abs, extracted_from_this));
        }
        let _ = fs::remove_dir_all(&tmp_dir);
    }
    (extra_entries, nested_archives)
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn prepare_dropped_rename<R: Runtime>(
    app: tauri::AppHandle<R>,
    state: State<'_, DevelopmentRenameState>,
    dropped: State<'_, crate::commands::archive::ArchiveDropState>,
    rar_state: State<'_, crate::commands::archive::ReleaseRarTools>,
    id: u32,
    profile: DevelopmentProfile,
    automatic_kind: Option<bool>,
    append_to: Option<String>,
) -> Result<DroppedRenamePlan, AppError> {
    let paths = dropped.take(id).ok_or_else(|| invalid("Dosya seçiminin süresi doldu. Yeniden bırakın."))?;

    if let Some(id) = append_to.as_ref().filter(|_| !paths.is_empty() && paths.iter().all(|p| !is_archive_path(p))).cloned() {
        let plan = append_selected_files(&state, id, &paths, profile, automatic_kind.unwrap_or(false)).await?;
        return Ok(if plan.moves.len() == 1 {
            DroppedRenamePlan::Single { plan: single_preview(plan) }
        } else {
            DroppedRenamePlan::Batch { plan }
        });
    }
    let is_zip = paths.len() == 1
        && paths[0].extension().and_then(|e| e.to_str()).is_some_and(|e| e.eq_ignore_ascii_case("zip"));
    let rar_first = if is_zip {
        None
    } else {
        crate::archive::media_rar::resolve_dropped_rar_paths(&paths)
    };
    let all_archives = !paths.is_empty() && paths.iter().all(|p| is_archive_path(p));
    let has_dir = paths.iter().any(|p| p.is_dir());
    let has_any_archive = paths.iter().any(|p| is_archive_path(p));

    if rar_first.is_some() || is_zip || all_archives || has_dir || has_any_archive {
        let archive_origin = if rar_first.is_some() || is_zip || all_archives {
            paths[0].parent().filter(|p| p.is_absolute()).map(Path::to_path_buf)
        } else {
            None
        };
        let rar_tools = if rar_first.is_some() {
            Some(crate::commands::archive::rar_tools(&rar_state)?)
        } else {
            crate::commands::archive::rar_tools(&rar_state).ok()
        };
        let app_clone = app.clone();
        let (folder, relative_files, new_nested_archives) = tauri::async_runtime::spawn_blocking(move || {
            let is_video = |rel: &str| {
                Path::new(rel)
                    .extension()
                    .and_then(|e| e.to_str())
                    .is_some_and(|e| matches!(
                        e.to_ascii_lowercase().as_str(),
                        "mkv" | "mp4" | "avi" | "mov" | "m4v" | "wmv" | "ts" | "webm" | "flv" | "mpg" | "mpeg"
                    ))
            };
            let (folder, all_entries): (PathBuf, Vec<String>) = if let Some(ref first) = rar_first {
                emit_archive_extract_progress(&app_clone, first);
                let tools = rar_tools.as_ref().expect("rar tools checked");
                let extracted = crate::commands::archive::import_rar_at(&app_clone, first, tools)?.folder;
                let inv = crate::archive::inventory(&extracted, &AtomicBool::new(false))
                    .map_err(|_| invalid("Bırakılan arşiv taranamadı."))?;
                (extracted, inv.entries.into_iter().map(|e| e.relative).collect())
            } else if is_zip {
                let extracted = extract_single_archive_to_temp(&app_clone, &paths[0], rar_tools.as_deref())
                    .ok_or_else(|| invalid("Bırakılan ZIP arşivi açılamadı."))?;
                let inv = crate::archive::inventory(&extracted, &AtomicBool::new(false))
                    .map_err(|_| invalid("Bırakılan ZIP arşivi taranamadı."))?;
                (extracted, inv.entries.into_iter().map(|e| e.relative).collect())
            } else if all_archives {
                extract_multiple_archives_to_staging(&app_clone, &paths, rar_tools.as_deref())?
            } else if paths.len() == 1 && paths[0].is_dir() {
                let root = paths[0].clone();
                let inv = crate::archive::inventory(&root, &AtomicBool::new(false))
                    .map_err(|_| invalid("Bırakılan klasör taranamadı."))?;
                (root, inv.entries.into_iter().map(|e| e.relative).collect())
            } else {
                let root = paths[0]
                    .parent()
                    .filter(|p| p.is_absolute())
                    .ok_or_else(|| invalid("Bırakılan öğelerin ortak klasörü okunamadı."))?
                    .to_path_buf();
                let mut rels = Vec::new();
                for p in &paths {
                    if p.is_dir() {
                        let prefix = p.strip_prefix(&root).map_err(|_| invalid("Tüm öğeler aynı üst klasörden seçilmelidir."))?;
                        let inv = crate::archive::inventory(p, &AtomicBool::new(false))
                            .map_err(|_| invalid("Bırakılan alt klasör taranamadı."))?;
                        for entry in inv.entries {
                            let joined = prefix.join(&entry.relative).to_string_lossy().replace('\\', "/");
                            rels.push(joined);
                        }
                    } else if p.is_file() && !is_archive_path(p) {
                        let rel = p.strip_prefix(&root).map_err(|_| invalid("Tüm öğeler aynı üst klasörden seçilmelidir."))?;
                        rels.push(rel.to_string_lossy().replace('\\', "/"));
                    }
                }
                (root, rels)
            };
            let (extra_entries, mut new_nested_archives) = if !is_zip && rar_first.is_none() && !all_archives {
                extract_nested_archives_videos_in_targets(&app_clone, &folder, &paths, rar_tools.as_deref())
            } else {
                (Vec::new(), Vec::new())
            };
            let mut all_combined = all_entries;
            for item in extra_entries {
                if !all_combined.contains(&item) {
                    all_combined.push(item);
                }
            }
            let mut videos: Vec<String> = all_combined.iter()
                .filter(|rel| is_video(rel))
                .cloned()
                .collect();
            videos.sort();
            let mut files = if !videos.is_empty() {
                videos
            } else {
                let mut all: Vec<String> = all_combined
                    .into_iter()
                    .filter(|rel| !is_subtitle_path(Path::new(rel)))
                    .collect();
                all.sort();
                all
            };
            files.truncate(500);
            if files.is_empty() {
                return Err(invalid("Arşiv Yöneticisi'ne altyazı dosyaları eklenemez; yalnızca medya dosyalarını seçin."));
            }
            if is_zip || rar_first.is_some() || all_archives {
                let extracted_abs: Vec<PathBuf> = files.iter().map(|rel| folder.join(rel)).collect();
                for arch in &paths {
                    if is_archive_path(arch) && arch.is_file() {
                        new_nested_archives.push((arch.clone(), extracted_abs.clone()));
                    }
                }
            }
            Ok::<_, AppError>((folder, files, new_nested_archives))
        })
        .await
        .map_err(|_| invalid("Bırakılan kaynak çözümlenemedi."))??;

        let plan = if let Some(existing_id) = append_to.as_deref() {
            let new_fulls: Vec<PathBuf> = relative_files.iter().map(|rel| folder.join(rel)).collect();
            let existing_info = {
                let stored = state.prepared.lock().map_err(|_| invalid("Taşıma planı okunamadı."))?;
                stored.as_ref().filter(|p| p.id == existing_id).map(|p| {
                    let fulls: Vec<PathBuf> = p.items.iter().map(|item| p.root.join(&item.rename.source)).collect();
                    (p.root.clone(), p.archive_origin.clone(), fulls, p.nested_archives.clone())
                })
            };
            if let Some((existing_root, existing_origin, existing_fulls, existing_nested)) = existing_info {
                let merged_origin = existing_origin
                    .or_else(|| archive_origin.clone())
                    .or_else(|| Some(existing_root.clone()));
                let mut existing_names: std::collections::HashSet<String> = existing_fulls
                    .iter()
                    .filter_map(|p| p.file_name().and_then(|n| n.to_str()).map(|s| s.to_ascii_lowercase()))
                    .collect();
                let mut existing_paths: std::collections::HashSet<String> = existing_fulls
                    .iter()
                    .map(|p| p.to_string_lossy().to_ascii_lowercase())
                    .collect();
                let mut unique_new: Vec<PathBuf> = Vec::new();
                for p in new_fulls {
                    let path_key = p.to_string_lossy().to_ascii_lowercase();
                    let name_key = p.file_name().and_then(|n| n.to_str()).map(|s| s.to_ascii_lowercase());
                    if existing_paths.contains(&path_key)
                        || name_key.as_ref().is_some_and(|n| existing_names.contains(n))
                    {
                        continue;
                    }
                    existing_paths.insert(path_key);
                    if let Some(n) = name_key {
                        existing_names.insert(n);
                    }
                    unique_new.push(p);
                }
                if unique_new.is_empty() {
                    return Err(invalid(if relative_files.len() == 1 {
                        "Uyarı: Bu dosya zaten listede ekli."
                    } else {
                        "Uyarı: Seçilen dosyalar zaten listede ekli."
                    }));
                }
                let mut merged_root = existing_root.clone();
                for p in &unique_new {
                    let parent = p.parent().unwrap_or(p);
                    merged_root = common_ancestor_dir(&merged_root, parent)
                        .ok_or_else(|| invalid("Farklı disk sürücülerindeki arşiv ve klasör dosyaları aynı planda birleştirilemez."))?;
                }
                let mut combined: Vec<String> = Vec::new();
                let mut seen = std::collections::HashSet::new();
                for p in existing_fulls.into_iter().chain(unique_new.into_iter()) {
                    let rel = p
                        .strip_prefix(&merged_root)
                        .ok()
                        .and_then(Path::to_str)
                        .map(|s| s.replace('\\', "/"))
                        .ok_or_else(|| invalid("Ortak klasör yolu çözümlenemedi."))?;
                    if seen.insert(rel.to_ascii_lowercase()) {
                        combined.push(rel);
                    }
                }
                combined.truncate(500);
                let built = prepare_plan_with_options(merged_root, &state, combined, profile, true, merged_origin, None, automatic_kind.unwrap_or(false)).await?;
                let mut all_nested = existing_nested;
                all_nested.extend(new_nested_archives);
                attach_nested_archives(&state, &built.id, all_nested);
                built
            } else {
                let built = prepare_plan_with_options(folder, &state, relative_files, profile, true, archive_origin, None, automatic_kind.unwrap_or(false)).await?;
                attach_nested_archives(&state, &built.id, new_nested_archives);
                built
            }
        } else {
            let built = prepare_plan_with_options(folder, &state, relative_files, profile, true, archive_origin, None, automatic_kind.unwrap_or(false)).await?;
            attach_nested_archives(&state, &built.id, new_nested_archives);
            built
        };
        if plan.moves.len() == 1 {
            return Ok(DroppedRenamePlan::Single { plan: single_preview(plan) });
        }
        return Ok(DroppedRenamePlan::Batch { plan });
    }

    let media_paths: Vec<PathBuf> = paths.into_iter().filter(|p| !is_subtitle_path(p)).collect();
    if media_paths.is_empty() {
        return Err(invalid("Arşiv Yöneticisi'ne altyazı dosyaları eklenemez; yalnızca medya dosyalarını seçin."));
    }
    if let [path] = media_paths.as_slice() {
        let plan = prepare_single_selection(path, &state, profile, automatic_kind.unwrap_or(false)).await?;
        return Ok(DroppedRenamePlan::Single { plan });
    }
    let (root, filenames) = batch_selection(&media_paths)?;
    let plan = prepare_plan_with_options(root, &state, filenames, profile, false, None, None, automatic_kind.unwrap_or(false)).await?;
    Ok(DroppedRenamePlan::Batch { plan })
}

fn single_preview(plan: BatchRenamePreview) -> RenamePreview {
    let mut moves = plan.moves.into_iter();
    let entry = moves.next().expect("single move");
    RenamePreview {
        schema_version: 1,
        id: plan.id,
        source: entry.source,
        target: entry.target,
    }
}

#[cfg(debug_assertions)]
#[tauri::command]
pub async fn prepare_selected_batch<R: Runtime>(
    window: WebviewWindow<R>,
    state: State<'_, DevelopmentRenameState>,
    profile: DevelopmentProfile,
    append_to: Option<String>,
) -> Result<BatchRenamePreview, AppError> {
    let selected = crate::commands::folder_picker::pick_files(window, MAX_BATCH).await?;

    if let Some(id) = append_to {
        return append_selected_files(&state, id, &selected, profile, false).await;
    }
    let (root, names) = batch_selection(&selected)?;
    prepare_plan(root, &state, names, profile).await
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn prepare_selected_batch<R: Runtime>(
    window: WebviewWindow<R>,
    app: tauri::AppHandle<R>,
    state: State<'_, DevelopmentRenameState>,
    rar_state: State<'_, crate::commands::archive::ReleaseRarTools>,
    profile: DevelopmentProfile,
    automatic_kind: Option<bool>,
    append_to: Option<String>,
) -> Result<BatchRenamePreview, AppError> {
    let selected = crate::commands::folder_picker::pick_files(window, MAX_BATCH).await?;

    if let Some(id) = append_to {
        return append_selected_files(&state, id, &selected, profile, automatic_kind.unwrap_or(false)).await;
    }
    let is_zip = selected.len() == 1
        && selected[0].extension().and_then(|e| e.to_str()).is_some_and(|e| e.eq_ignore_ascii_case("zip"));
    let rar_first = if is_zip {
        None
    } else {
        crate::archive::media_rar::resolve_dropped_rar_paths(&selected)
    };
    let all_archives = !selected.is_empty() && selected.iter().all(|p| is_archive_path(p));
    if rar_first.is_some() || is_zip || all_archives {
        let archive_origin = selected[0].parent().filter(|p| p.is_absolute()).map(Path::to_path_buf);
        let rar_tools = if rar_first.is_some() {
            Some(crate::commands::archive::rar_tools(&rar_state)?)
        } else {
            crate::commands::archive::rar_tools(&rar_state).ok()
        };
        let app_clone = app.clone();
        let (folder, relative_files, new_nested_archives) = tauri::async_runtime::spawn_blocking(move || {
            let folder = if let Some(first) = rar_first {
                emit_archive_extract_progress(&app_clone, &first);
                let tools = rar_tools.expect("rar tools checked");
                crate::commands::archive::import_rar_at(&app_clone, &first, &tools)?.folder
            } else if is_zip {
                extract_single_archive_to_temp(&app_clone, &selected[0], rar_tools.as_deref())
                    .ok_or_else(|| invalid("Seçilen ZIP arşivi açılamadı."))?
            } else {
                let (staging, _) = extract_multiple_archives_to_staging(&app_clone, &selected, rar_tools.as_deref())?;
                staging
            };
            let files = collect_folder_videos(&folder)?;
            let extracted_abs: Vec<PathBuf> = files.iter().map(|rel| folder.join(rel)).collect();
            let mut nested = Vec::new();
            for arch in &selected {
                if is_archive_path(arch) && arch.is_file() {
                    nested.push((arch.clone(), extracted_abs.clone()));
                }
            }
            Ok::<_, AppError>((folder, files, nested))
        })
        .await
        .map_err(|_| invalid("Seçilen arşiv çözümlenemedi."))??;
        let built = prepare_plan_with_options(folder, &state, relative_files, profile, true, archive_origin, None, automatic_kind.unwrap_or(false)).await?;
        attach_nested_archives(&state, &built.id, new_nested_archives);
        return Ok(built);
    }
    let (root, names) = batch_selection(&selected)?;
    prepare_plan_with_options(root, &state, names, profile, false, None, None, automatic_kind.unwrap_or(false)).await
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn load_naming_presets<R: Runtime>(
    app: tauri::AppHandle<R>,
) -> Result<serde_json::Value, AppError> {
    let (path, _dirs) = crate::commands::release_preferences::settings_path(&app, "adlandirma_profilleri.json")?;
    tauri::async_runtime::spawn_blocking(move || {
        match fs::read_to_string(&path) {
            Ok(raw) => serde_json::from_str(&raw).map_err(|_| invalid("Kayıtlı profiller okunamadı.")),
            Err(err) if err.kind() == io::ErrorKind::NotFound => Ok(serde_json::json!([])),
            Err(_) => Err(error(ErrorCode::Io, "Kayıtlı profiller okunamadı.", true)),
        }
    })
    .await
    .map_err(|_| error(ErrorCode::Internal, "Kayıtlı profiller okunamadı.", false))?
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn save_naming_presets<R: Runtime>(
    app: tauri::AppHandle<R>,
    presets: serde_json::Value,
) -> Result<(), AppError> {
    if !presets.is_array() {
        return Err(invalid("Geçersiz profil listesi."));
    }
    let encoded = serde_json::to_string_pretty(&presets)
        .map_err(|_| invalid("Profil listesi serileştirilemedi."))?;
    if encoded.len() > 256 * 1024 {
        return Err(invalid("Profil listesi çok büyük."));
    }
    let (path, _dirs) = crate::commands::release_preferences::settings_path(&app, "adlandirma_profilleri.json")?;
    tauri::async_runtime::spawn_blocking(move || {
        if let Some(parent) = path.parent() {
            fs::create_dir_all(parent).map_err(|_| error(ErrorCode::Io, "Ayar klasörü oluşturulamadı.", true))?;
        }
        fs::write(&path, encoded.as_bytes()).map_err(|_| error(ErrorCode::Io, "Profiller kaydedilemedi.", true))
    })
    .await
    .map_err(|_| error(ErrorCode::Internal, "Profiller kaydedilemedi.", false))?
}

fn common_ancestor_dir(a: &Path, b: &Path) -> Option<PathBuf> {
    let mut out = PathBuf::new();
    let mut matched = false;
    for (ca, cb) in a.components().zip(b.components()) {
        if ca.as_os_str().eq_ignore_ascii_case(cb.as_os_str()) {
            out.push(ca.as_os_str());
            matched = true;
        } else {
            break;
        }
    }
    if matched && out.is_dir() { Some(out) } else { None }
}

async fn append_selected_files(
    state: &DevelopmentRenameState,
    id: String,
    selected: &[PathBuf],
    profile: DevelopmentProfile,
    automatic_kind: bool,
) -> Result<BatchRenamePreview, AppError> {
    let (existing_root, existing_archive_origin, existing_full_paths) = {
        let stored = state.prepared.lock().map_err(|_| invalid("Taşıma planı okunamadı."))?;
        let plan = stored.as_ref().filter(|plan| plan.id == id)
            .ok_or_else(|| invalid("Plan değişti. Dosyaları yeniden seçin."))?;
        let fulls: Vec<PathBuf> = plan
            .items
            .iter()
            .map(|item| plan.root.join(&item.rename.source))
            .filter(|p| p.is_file())
            .collect();
        (plan.root.clone(), plan.archive_origin.clone(), fulls)
    };

    let selected_owned = selected.to_vec();
    let expanded_new: Vec<PathBuf> = tauri::async_runtime::spawn_blocking(move || {
        let is_video = |p: &Path| {
            p.extension()
                .and_then(|e| e.to_str())
                .is_some_and(|e| matches!(
                    e.to_ascii_lowercase().as_str(),
                    "mkv" | "mp4" | "avi" | "mov" | "m4v" | "wmv" | "ts" | "webm" | "flv" | "mpg" | "mpeg"
                ))
        };
        let mut out = Vec::new();
        for p in selected_owned {
            if p.is_dir() {
                let inv = crate::archive::inventory(&p, &AtomicBool::new(false))
                    .map_err(|_| invalid("Bırakılan klasör taranamadı."))?;
                let all_dir: Vec<PathBuf> = inv
                    .entries
                    .into_iter()
                    .map(|e| p.join(&e.relative))
                    .filter(|f| !is_subtitle_path(f))
                    .collect();
                let vids: Vec<PathBuf> = all_dir.iter().filter(|f| is_video(f)).cloned().collect();
                if !vids.is_empty() {
                    out.extend(vids);
                } else {
                    out.extend(all_dir);
                }
            } else if p.is_file() && !is_subtitle_path(&p) {
                out.push(p);
            }
        }
        Ok::<_, AppError>(out)
    })
    .await
    .map_err(|_| invalid("Eklenen dosyalar çözümlenemedi."))??;

    if expanded_new.is_empty() {
        return Err(invalid("Arşiv Yöneticisi'ne altyazı dosyaları eklenemez; yalnızca medya dosyalarını seçin."));
    }

    let total_requested = expanded_new.len();
    let mut existing_names: std::collections::HashSet<String> = existing_full_paths
        .iter()
        .filter_map(|p| p.file_name().and_then(|n| n.to_str()).map(|s| s.to_ascii_lowercase()))
        .collect();
    let mut existing_paths: std::collections::HashSet<String> = existing_full_paths
        .iter()
        .map(|p| p.to_string_lossy().to_ascii_lowercase())
        .collect();
    let mut unique_new: Vec<PathBuf> = Vec::new();
    for p in expanded_new {
        let path_key = p.to_string_lossy().to_ascii_lowercase();
        let name_key = p.file_name().and_then(|n| n.to_str()).map(|s| s.to_ascii_lowercase());
        if existing_paths.contains(&path_key)
            || name_key.as_ref().is_some_and(|n| existing_names.contains(n))
        {
            continue;
        }
        existing_paths.insert(path_key);
        if let Some(n) = name_key {
            existing_names.insert(n);
        }
        unique_new.push(p);
    }
    if unique_new.is_empty() {
        return Err(invalid(if total_requested == 1 {
            "Uyarı: Bu dosya zaten listede ekli."
        } else {
            "Uyarı: Seçilen dosyalar zaten listede ekli."
        }));
    }

    // If all previous files were moved/renamed/deleted on disk, start cleanly from the newly dropped files.
    if existing_full_paths.is_empty() {
        let mut new_root = unique_new[0].parent().unwrap_or(&unique_new[0]).to_path_buf();
        for p in unique_new.iter().skip(1) {
            let parent = p.parent().unwrap_or(p);
            new_root = common_ancestor_dir(&new_root, parent)
                .ok_or_else(|| invalid("Farklı disk sürücülerindeki dosyalar aynı planda birleştirilemez."))?;
        }
        let rels = unique_new
            .into_iter()
            .map(|p| {
                p.strip_prefix(&new_root)
                    .ok()
                    .and_then(Path::to_str)
                    .map(|s| s.replace('\\', "/"))
                    .ok_or_else(|| invalid("Dosya yolu çözümlenemedi."))
            })
            .collect::<Result<Vec<_>, _>>()?;
        return prepare_plan_with_options(new_root, state, rels, profile, true, None, None, automatic_kind).await;
    }

    // Check if all new files already reside inside existing_root
    let all_within_existing = unique_new.iter().all(|p| p.strip_prefix(&existing_root).is_ok());
    if all_within_existing {
        let names = unique_new
            .into_iter()
            .map(|path| {
                path.strip_prefix(&existing_root)
                    .ok()
                    .and_then(Path::to_str)
                    .map(|s| s.replace('\\', "/"))
                    .ok_or_else(|| invalid("Dosya yolu çözümlenemedi."))
            })
            .collect::<Result<Vec<_>, _>>()?;
        return prepare_plan_with_options(existing_root, state, names, profile, true, existing_archive_origin, Some(id), automatic_kind).await;
    }

    // Widen root to common ancestor directory so sibling/other folders on the same drive merge cleanly
    let mut merged_root = existing_root.clone();
    for p in &unique_new {
        let parent = p.parent().unwrap_or(p);
        merged_root = common_ancestor_dir(&merged_root, parent)
            .ok_or_else(|| invalid("Farklı disk sürücülerindeki dosyalar aynı planda birleştirilemez."))?;
    }

    let mut combined: Vec<String> = Vec::new();
    let mut seen = std::collections::HashSet::new();
    for p in existing_full_paths.into_iter().chain(unique_new.into_iter()) {
        let rel = p
            .strip_prefix(&merged_root)
            .ok()
            .and_then(Path::to_str)
            .map(|s| s.replace('\\', "/"))
            .ok_or_else(|| invalid("Ortak klasör yolu çözümlenemedi."))?;
        if seen.insert(rel.to_ascii_lowercase()) {
            combined.push(rel);
        }
    }
    combined.truncate(500);
    prepare_plan_with_options(merged_root, state, combined, profile, true, existing_archive_origin, None, automatic_kind).await
}

fn is_subtitle_path(path: &Path) -> bool {
    path.extension()
        .and_then(|e| e.to_str())
        .is_some_and(|e| matches!(
            e.to_ascii_lowercase().as_str(),
            "srt" | "sub" | "ass" | "ssa" | "vtt" | "idx" | "sup"
        ))
}

fn batch_selection(selected: &[PathBuf]) -> Result<(PathBuf, Vec<String>), AppError> {
    let media: Vec<&PathBuf> = selected.iter().filter(|p| !is_subtitle_path(p)).collect();
    if media.is_empty() {
        return Err(invalid("Arşiv Yöneticisi'ne altyazı dosyaları eklenemez; yalnızca medya dosyalarını seçin."));
    }
    if !(1..=MAX_BATCH).contains(&media.len()) {
        return Err(invalid("Aynı klasörden 1–20 dosya seçin."));
    }
    let root = media[0].parent().filter(|root| root.is_absolute())
        .ok_or_else(|| invalid("Dosya klasörü okunamadı."))?;
    let names = media.into_iter().map(|path| {
        if path.parent() != Some(root) {
            return Err(invalid("Toplu adlandırma için aynı klasörden dosya seçin."));
        }
        path.file_name().and_then(|name| name.to_str()).map(str::to_owned)
            .ok_or_else(|| invalid("Dosya adı okunamadı."))
    }).collect::<Result<Vec<_>, _>>()?;
    Ok((root.to_owned(), names))
}

#[tauri::command]
pub async fn prepare_development_batch<R: Runtime>(
    window: WebviewWindow<R>,
    state: State<'_, DevelopmentRenameState>,
    filenames: Vec<String>,
    profile: DevelopmentProfile,
) -> Result<BatchRenamePreview, AppError> {
    if !(2..=MAX_BATCH).contains(&filenames.len()) {
        return Err(invalid("Taşıma için 2–20 dosya adı girin."));
    }
    let root = selection_root(window, &state).await?;
    prepare_plan(root, &state, filenames, profile).await
}

async fn selection_root<R: Runtime>(
    window: WebviewWindow<R>,
    state: &DevelopmentRenameState,
) -> Result<PathBuf, AppError> {
    match state.root.clone() {
        Some(root) => Ok(root),
        None => crate::commands::folder_picker::pick_folder(window).await,
    }
}

async fn prepare_plan(
    root: PathBuf,
    state: &DevelopmentRenameState,
    filenames: Vec<String>,
    profile: DevelopmentProfile,
) -> Result<BatchRenamePreview, AppError> {
    prepare_plan_with_options(root, state, filenames, profile, false, None, None, false).await
}

fn discover_ffprobe_dir() -> Option<PathBuf> {
    #[cfg(not(debug_assertions))]
    if let Some(dir) = crate::video_preview::discover_verified_tool_folder("ffmpeg", None) {
        return Some(dir);
    }
    let mut candidates = Vec::new();
    if let Some(local) = std::env::var_os("LOCALAPPDATA").map(PathBuf::from) {
        candidates.push(local.join("MediAsist").join("araclar").join("ffmpeg").join("bin"));
        candidates.push(local.join("MediAsist").join("araclar").join("ffmpeg"));
        candidates.push(local.join("MediAsist").join("components").join("ffmpeg"));
    }
    candidates.push(PathBuf::from(r"C:\Program Files\ffmpeg\bin"));
    if let Some(path_var) = std::env::var_os("PATH") {
        candidates.extend(std::env::split_paths(&path_var));
    }
    candidates.into_iter().find(|dir| dir.join("ffprobe.exe").is_file())
}

fn detect_video_bit_depth(raw: &serde_json::Value) -> Option<String> {
    let stream = raw.get("streams")?.as_array()?
        .iter()
        .find(|s| s["codec_type"] == "video")?;
    if let Some(bits) = stream.get("bits_per_raw_sample").and_then(|v| v.as_str()).and_then(|s| s.parse::<u8>().ok())
        && (8..=16).contains(&bits)
    {
        return Some(format!("{bits}bit"));
    }
    let pix_fmt = stream.get("pix_fmt").and_then(|v| v.as_str())?.to_ascii_lowercase();
    if pix_fmt.contains("12") || pix_fmt.contains("p012") {
        Some("12bit".into())
    } else if pix_fmt.contains("10") || pix_fmt.contains("p010") {
        Some("10bit".into())
    } else if !pix_fmt.is_empty() {
        Some("8bit".into())
    } else {
        None
    }
}

fn probe_video_tech(raw: &serde_json::Value) -> std::collections::BTreeMap<String, String> {
    let mut tech = std::collections::BTreeMap::new();
    let Some(stream) = raw
        .get("streams")
        .and_then(|s| s.as_array())
        .and_then(|arr| arr.iter().find(|s| s["codec_type"] == "video"))
    else {
        return tech;
    };
    let width = stream.get("width").and_then(|v| v.as_u64()).unwrap_or(0);
    let height = stream.get("height").and_then(|v| v.as_u64()).unwrap_or(0);
    let res = if width >= 3800 || height >= 2100 {
        Some("2160p")
    } else if width >= 2500 || height >= 1400 {
        Some("1440p")
    } else if width >= 1900 || height >= 1000 {
        Some("1080p")
    } else if width >= 1200 || height >= 700 {
        Some("720p")
    } else if height >= 540 {
        Some("576p")
    } else if height > 0 {
        Some("480p")
    } else {
        None
    };
    if let Some(r) = res {
        tech.insert("resolution".into(), r.into());
    }
    if let Some(bit) = detect_video_bit_depth(raw) {
        tech.insert("bit".into(), bit);
    }
    if let Some(codec_name) = stream.get("codec_name").and_then(|v| v.as_str()) {
        let label = match codec_name.to_ascii_lowercase().as_str() {
            "hevc" | "h265" => Some("HEVC"),
            "h264" | "avc" => Some("AVC"),
            "av1" => Some("AV1"),
            "vp9" => Some("VP9"),
            _ => None,
        };
        if let Some(c) = label {
            tech.insert("codec".into(), c.into());
        }
    }
    if let Some(audio) = raw
        .get("streams")
        .and_then(|s| s.as_array())
        .and_then(|arr| arr.iter().find(|s| s["codec_type"] == "audio"))
        && let Some(ch) = audio.get("channels").and_then(|v| v.as_u64())
        && (1..=16).contains(&ch)
    {
        tech.insert("channels".into(), format!("{ch}CH"));
    }
    tech
}

fn check_archive_destination(root: &Path, relative: &str, create: bool) -> Result<(), AppError> {
    let conflict = || error(ErrorCode::Conflict, &format!("Arşiv hedefi dolu veya kullanılamıyor: {relative}"), true);
    match crate::file_safety::open_parent(root, relative, create) {
        Ok((_path, _parents)) => crate::file_safety::check_destination(root, relative).map_err(|_| conflict()),
        Err(ExistingPathError::Io { source, .. }) if !create && source.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(_) => Err(conflict()),
    }
}

fn detected_film(source: &str) -> bool {
    let path = Path::new(source);
    let media = path.extension().and_then(|ext| ext.to_str()).is_some_and(|ext| matches!(
        ext.to_ascii_lowercase().as_str(), "mkv" | "mp4" | "avi" | "mov" | "m4v" | "wmv" | "ts" | "webm" | "flv" | "mpg" | "mpeg"
    ));
    media && crate::naming::filename_metadata(path, crate::naming::NamingKind::Dizi)
        .is_ok_and(|data| data["number"].is_empty())
}

fn detected_profile(profile: &DevelopmentProfile, source: &str) -> DevelopmentProfile {
    use super::BuiltinNamingProfile::{Movie, SeriesCompact};
    let film = detected_film(source);
    match profile {
        DevelopmentProfile::Builtin(_) => DevelopmentProfile::Builtin(if film { Movie } else { SeriesCompact }),
        DevelopmentProfile::Custom(custom) => {
            let mut next = custom.clone();
            let kind = if film { "Film" } else { "Dizi" };
            if custom.kind != kind {
                next.kind = kind.into();
                if custom.folder != "Klasörleme yok" {
                    next.folder = if film { "Film Klasörü" } else { "Kompakt Düzen" }.into();
                    next.include_series_folder = Some(true);
                    next.include_season_folder = Some(!film);
                }
                next.series_first_year = None;
                next.series_last_year = None;
                next.season_first_year = None;
                next.season_last_year = None;
                next.season_year_map = None;
                next.root_template = None;
                next.season_template = None;
                next.year_parentheses = film;
                next.fields = None;
            }
            DevelopmentProfile::Custom(next)
        }
    }
}

#[cfg(test)]
#[test]
fn automatic_kind_plans_film_and_episodes_under_the_opposite_profile() {
    let initial: DevelopmentProfile = serde_json::from_value(serde_json::json!({
        "kind": "Dizi", "separator": ".", "folder": "Kompakt Düzen", "yearParentheses": false,
    })).unwrap();
    let film = "The.Family.Plan.2.2025.720p.WEBRip.mkv";
    let profile = detected_profile(&initial, film);
    assert!(matches!(&profile, DevelopmentProfile::Custom(custom) if custom.kind == "Film"));
    let target = super::preview_development_name_with_probed(film.into(), profile.clone(), None).unwrap().target;
    assert!(target.starts_with("The Family Plan 2 (2025)/"), "{target}");
    let episode = "Sample.Show.1x02.720p.WEBRip.mkv";
    assert!(!detected_film(episode));
    let profile = detected_profile(&profile, episode);
    assert!(matches!(&profile, DevelopmentProfile::Custom(custom) if custom.kind == "Dizi"));
    let target = super::preview_development_name_with_probed(episode.into(), profile, None).unwrap().target;
    assert!(target.contains("S01E02"), "{target}");
}

async fn prepare_plan_with_options(
    root: PathBuf,
    state: &DevelopmentRenameState,
    filenames: Vec<String>,
    profile: DevelopmentProfile,
    _skip_compliant: bool,
    archive_origin: Option<PathBuf>,
    append_to: Option<String>,
    automatic_kind: bool,
) -> Result<BatchRenamePreview, AppError> {
    prepare_plan_with_profiles(root, state, filenames, profile, archive_origin, append_to, automatic_kind, Default::default(), None).await
}

async fn prepare_plan_with_profiles(
    root: PathBuf,
    state: &DevelopmentRenameState,
    filenames: Vec<String>,
    profile: DevelopmentProfile,
    archive_origin: Option<PathBuf>,
    append_to: Option<String>,
    automatic_kind: bool,
    source_profiles: std::collections::HashMap<String, super::CustomNamingProfile>,
    expected_plan: Option<String>,
) -> Result<BatchRenamePreview, AppError> {
    let previous = if let Some(id) = append_to.as_ref() {
        let stored = state.prepared.lock().map_err(|_| invalid("Taşıma planı okunamadı."))?;
        let plan = stored.as_ref().filter(|plan| &plan.id == id)
            .ok_or_else(|| invalid("Plan değişti. Dosyaları yeniden seçin."))?;
        plan.items.iter()
            .filter(|item| plan.root.join(&item.rename.source).is_file())
            .map(|item| BatchItem {
                rename: RenameEntry { source: item.rename.source.clone(), target: item.rename.target.clone() },
                expected: item.expected,
                journal: item.journal.clone(),
                rollback_journal: item.rollback_journal.clone(),
            }).collect::<Vec<_>>()
    } else {
        Vec::new()
    };
    let plan = tauri::async_runtime::spawn_blocking(move || {
        let known: HashSet<_> = previous.iter().map(|item| item.rename.source.to_lowercase().replace('\\', "/")).collect();
        let filenames: Vec<_> = filenames.into_iter()
            .filter(|name| !known.contains(&name.to_lowercase().replace('\\', "/"))).collect();
        if previous.len() + filenames.len() > MAX_BATCH {
            return Err(invalid("Bir plana en fazla 500 dosya eklenebilir."));
        }
        let mut sources = HashSet::new();
        let mut entries = Vec::with_capacity(filenames.len());
        let (wants_res, wants_bit, wants_channels, wants_codec, probe_kind) = match &profile {
            DevelopmentProfile::Custom(custom) => {
                let f = custom.fields.as_deref();
                let has = |k: &str| f.map(|list| list.iter().any(|x| x == k)).unwrap_or(true);
                let kind = if matches!(custom.kind.as_str(), "Film" | "movie") {
                    crate::naming::NamingKind::Film
                } else {
                    crate::naming::NamingKind::Dizi
                };
                (has("resolution"), has("bit"), has("channels"), has("codec"), kind)
            }
            DevelopmentProfile::Builtin(super::BuiltinNamingProfile::Movie) => {
                (true, true, true, true, crate::naming::NamingKind::Film)
            }
            DevelopmentProfile::Builtin(super::BuiltinNamingProfile::SeriesCompact) => {
                (true, true, true, true, crate::naming::NamingKind::Dizi)
            }
        };
        let ffprobe_dir = if wants_res || wants_bit || wants_channels || wants_codec {
            discover_ffprobe_dir()
        } else {
            None
        };
        let cancel = AtomicBool::new(false);
        let mut probed_tech: Vec<Option<std::collections::BTreeMap<String, String>>> =
            vec![None; filenames.len()];

        // Parallelize ffprobe technical detection (resolution, bit depth, channels, codec) only for files
        // missing any enabled technical field in their filename.
        if let Some(dir) = ffprobe_dir.as_deref() {
            let need_probe: Vec<usize> = filenames
                .iter()
                .enumerate()
                .filter_map(|(i, source)| {
                    let kind = if let Some(custom) = source_profiles.get(source) {
                        if custom.kind == "Film" { crate::naming::NamingKind::Film } else { crate::naming::NamingKind::Dizi }
                    } else if automatic_kind && detected_film(source) { crate::naming::NamingKind::Film }
                        else if automatic_kind { crate::naming::NamingKind::Dizi } else { probe_kind };
                    let meta = crate::naming::filename_metadata(Path::new(source), kind).ok()?;
                    let missing_res = wants_res && meta.get("resolution").map(|s| s.is_empty()).unwrap_or(true);
                    let missing_bit = wants_bit && meta.get("bit").map(|s| s.is_empty()).unwrap_or(true);
                    let missing_ch = wants_channels && meta.get("channels").map(|s| s.is_empty()).unwrap_or(true);
                    let missing_codec = wants_codec && meta.get("codec").map(|s| s.is_empty()).unwrap_or(true);
                    (missing_res || missing_bit || missing_ch || missing_codec).then_some(i)
                })
                .collect();
            if need_probe.len() > 1 {
                let results: Mutex<Vec<(usize, std::collections::BTreeMap<String, String>)>> = Mutex::new(Vec::new());
                let chunk_size = need_probe.len().div_ceil(6);
                std::thread::scope(|s| {
                    for chunk in need_probe.chunks(chunk_size) {
                        let files_ref = &filenames;
                        let root_ref = &root;
                        let cancel_ref = &cancel;
                        let results_ref = &results;
                        s.spawn(move || {
                            for &idx in chunk {
                                if let Ok(report) = crate::media::inspection::inspect_ffprobe(dir, root_ref, &files_ref[idx], cancel_ref) {
                                    let tech = probe_video_tech(&report.raw);
                                    if !tech.is_empty() && let Ok(mut g) = results_ref.lock() {
                                        g.push((idx, tech));
                                    }
                                }
                            }
                        });
                    }
                });
                if let Ok(found) = results.into_inner() {
                    for (idx, tech) in found {
                        probed_tech[idx] = Some(tech);
                    }
                }
            } else if let Some(&idx) = need_probe.first()
                && let Ok(report) = crate::media::inspection::inspect_ffprobe(dir, &root, &filenames[idx], &cancel)
            {
                let tech = probe_video_tech(&report.raw);
                if !tech.is_empty() {
                    probed_tech[idx] = Some(tech);
                }
            }
        }

        let episode_dedup_key = |source: &str| -> Option<((String, String), bool)> {
            let p = Path::new(source);
            let is_video = p.extension().and_then(|e| e.to_str()).is_some_and(|ext| {
                matches!(
                    ext.to_ascii_lowercase().as_str(),
                    "mkv" | "mp4" | "avi" | "mov" | "wmv" | "m4v" | "ts" | "webm"
                )
            });
            if !is_video {
                return None;
            }
            let meta = crate::naming::filename_metadata(p, crate::naming::NamingKind::Dizi).ok()?;
            let ep = meta.get("episode").map(|s| s.trim()).filter(|s| !s.is_empty())?.to_ascii_uppercase();
            let title = meta.get("title").map(|s| s.trim()).filter(|s| !s.is_empty())?;
            let norm_title: String = title
                .chars()
                .filter(|c| c.is_alphanumeric())
                .flat_map(|c| c.to_lowercase())
                .collect();
            if norm_title.is_empty() {
                return None;
            }
            let has_ep_title = meta.get("episode_title").is_some_and(|s| !s.trim().is_empty());
            Some(((norm_title, ep), has_ep_title))
        };
        let existing_episodes: HashSet<(String, String)> = previous
            .iter()
            .filter_map(|item| episode_dedup_key(&item.rename.source).map(|(k, _)| k))
            .collect();
        let mut best_new_episode_idx: std::collections::HashMap<(String, String), (usize, bool)> =
            std::collections::HashMap::new();
        for (idx, src) in filenames.iter().enumerate() {
            if let Some((key, has_ep_title)) = episode_dedup_key(src) {
                if existing_episodes.contains(&key) {
                    continue;
                }
                match best_new_episode_idx.get(&key) {
                    None => {
                        best_new_episode_idx.insert(key, (idx, has_ep_title));
                    }
                    Some(&(_, prev_has_title)) if !prev_has_title && has_ep_title => {
                        best_new_episode_idx.insert(key, (idx, true));
                    }
                    _ => {}
                }
            }
        }

        let mut raw_targets: Vec<(String, String, bool)> = Vec::with_capacity(filenames.len());
        for (idx, (source, mut probed)) in filenames.into_iter().zip(probed_tech).enumerate() {
            if let Some((key, _)) = episode_dedup_key(&source) {
                if existing_episodes.contains(&key) {
                    continue;
                }
                if best_new_episode_idx.get(&key).is_some_and(|&(winner, _)| winner != idx) {
                    continue;
                }
            }
            let basename = Path::new(&source)
                .file_name()
                .and_then(|name| name.to_str())
                .unwrap_or(&source)
                .to_owned();
            let selected = if let Some(custom) = source_profiles.get(&source) {
                let mut custom = custom.clone();
                if let DevelopmentProfile::Custom(base) = &profile {
                    custom.episode_titles = base.episode_titles.clone();
                }
                DevelopmentProfile::Custom(custom)
            }
                else if automatic_kind { detected_profile(&profile, &source) } else { profile.clone() };
            let keep_in_source_dir = matches!(&selected, DevelopmentProfile::Custom(custom) if custom.folder == "Klasörleme yok")
                || matches!(&selected, DevelopmentProfile::Builtin(super::BuiltinNamingProfile::Movie));
            let kind = if matches!(&selected, DevelopmentProfile::Builtin(super::BuiltinNamingProfile::Movie))
                || matches!(&selected, DevelopmentProfile::Custom(custom) if matches!(custom.kind.as_str(), "Film" | "movie"))
            {
                crate::naming::NamingKind::Film
            } else {
                crate::naming::NamingKind::Dizi
            };
            if basename != source
                && let Ok(metadata) = crate::naming::filename_metadata(Path::new(&source), kind)
                && let Some(label) = metadata.get("source").filter(|value| !value.is_empty())
            {
                probed.get_or_insert_with(Default::default).insert("source".into(), label.clone());
            }
            if let DevelopmentProfile::Custom(custom) = &selected
                && let Some(title) = custom.episode_titles.as_ref().and_then(|titles| titles.get(&source))
            {
                probed.get_or_insert_with(Default::default).insert("episode_title".into(), title.clone());
            }
            let target = super::preview_development_name_with_probed(basename, selected, probed.as_ref())?.target;
            raw_targets.push((source, target, keep_in_source_dir));
        }

        let dest_root_for_targets = archive_origin.as_deref().unwrap_or(&root);
        for (source, mut target, keep_in_source_dir) in raw_targets {
            if keep_in_source_dir
                && archive_origin.is_none()
                && let Some(parent) = Path::new(&source).parent().filter(|p| !p.as_os_str().is_empty())
            {
                target = parent.join(&target).to_string_lossy().replace('\\', "/");
            }
            let mut has_country_prefix = false;
            if let DevelopmentProfile::Custom(custom) = &profile
                && let Some(category) = custom.country_folders.as_ref().and_then(|folders| folders.get(&source))
            {
                if !category.split(" & ").all(|code| code.len() == 2 && code.bytes().all(|byte| byte.is_ascii_uppercase())) {
                    return Err(invalid("Geçersiz ülke klasörü."));
                }
                target = format!("{category}/{target}");
                has_country_prefix = true;
            }
            if !keep_in_source_dir || has_country_prefix {
                target = strip_existing_root_prefix(dest_root_for_targets, &target);
            }
            if !sources.insert(source.to_uppercase()) {
                return Err(invalid("Aynı kaynak dosya iki kez seçildi."));
            }
            entries.push(RenameEntry { source, target });
        }
        if entries.is_empty() && previous.is_empty() {
            return Err(invalid("İşlenecek dosya bulunamadı."));
        }
        let all_entries: Vec<_> = previous.iter().map(|item| &item.rename)
            .chain(&entries).map(|entry| RenameEntry {
                source: entry.source.clone(), target: entry.target.clone(),
            }).collect();
        let plan_issues = check_rename_plan(&root, &all_entries);
        let dest_root = archive_origin.as_deref().unwrap_or(&root);
        let effective_issues = |entry: &RenameEntry, issues: &[crate::naming::PlanIssue]| -> Vec<crate::naming::PlanIssue> {
            use crate::naming::PlanIssue;
            let mut filtered: Vec<PlanIssue> = issues
                .iter()
                .filter(|issue| **issue != PlanIssue::TargetTooLong)
                .cloned()
                .collect();
            if dest_root.join(&entry.target).as_os_str().to_string_lossy().chars().count() > 1000 {
                filtered.push(PlanIssue::TargetTooLong);
            }
            filtered
        };
        if let Some((entry, issues)) = all_entries
            .iter()
            .zip(plan_issues.iter())
            .map(|(entry, issues)| (entry, effective_issues(entry, issues)))
            .find(|(_, issues)| !issues.is_empty())
        {
            use crate::naming::PlanIssue;
            let message = if issues.contains(&PlanIssue::TargetTooLong) {
                let len = dest_root.join(&entry.target).as_os_str().to_string_lossy().chars().count();
                format!("Hedef yol çok uzun ({len} krk). Sezon stilini 'S01' gibi daha kısa bir biçim yapın veya üst klasörü kısaltın.")
            } else if issues.contains(&PlanIssue::ExistingTarget) {
                format!("Hedef konumda aynı adda bir dosya zaten var: {}", entry.target)
            } else if issues.contains(&PlanIssue::DuplicateTarget) {
                "Birden fazla dosya aynı hedef adına denk geliyor.".to_owned()
            } else if issues.contains(&PlanIssue::MissingSource) {
                "Kaynak dosyalardan biri artık bulunamıyor.".to_owned()
            } else if issues.contains(&PlanIssue::BlockedParent) {
                "Hedef klasör adıyla aynı adda bir dosya bulunuyor.".to_owned()
            } else {
                "Kaynak veya hedef taşıma için uygun değil.".to_owned()
            };
            return Err(error(ErrorCode::Conflict, &message, false));
        }
        if let Some(origin) = &archive_origin {
            for entry in &entries { check_archive_destination(origin, &entry.target, false)?; }
        }
        let timestamp = SystemTime::now().duration_since(UNIX_EPOCH)
            .map_err(|_| error(ErrorCode::Internal, "Sistem saati okunamadı.", false))?.as_nanos();
        let mut batch_id = String::new();
        let mut items = previous;
        for entry in entries {
            let mut file = open_existing_file(&root, &entry.source)
                .map_err(|_| error(ErrorCode::Io, "Kaynak dosya doğrulanamadı.", false))?;
            let expected = file.fast_fingerprint(&AtomicBool::new(false))
                .map_err(|_| error(ErrorCode::Io, "Kaynak dosya doğrulanamadı.", false))?;
            let sequence = NEXT_PLAN.fetch_add(1, Ordering::Relaxed);
            let id = format!("{}-{timestamp}-{sequence}", std::process::id());
            if batch_id.is_empty() {
                batch_id = id.clone();
            }
            items.push(BatchItem {
                rename: entry,
                expected,
                journal: format!("{MOVE_PREFIX}{id}{LOG_SUFFIX}"),
                rollback_journal: format!(".mediasist-rollback-{id}{LOG_SUFFIX}"),
            });
        }
        let mut plan = PreparedRename { id: batch_id, root, archive_origin, items, nested_archives: Vec::new() };
        if !known.is_empty() {
            renew_plan_id(&mut plan, timestamp);
        }
        Ok(plan)
    }).await.map_err(|_| error(ErrorCode::Internal, "Taşıma planı hazırlanamadı.", false))??;
    let response = BatchRenamePreview {
        schema_version: 1,
        id: plan.id.clone(),
        moves: plan.items.iter().map(|item| PlannedMove {
            source: item.rename.source.clone(),
            target: item.rename.target.clone(),
        }).collect(),
    };
    let mut stored = state.prepared.lock()
        .map_err(|_| error(ErrorCode::Internal, "Taşıma planı saklanamadı.", false))?;
    if append_to.as_ref().or(expected_plan.as_ref()).is_some_and(|id| stored.as_ref().is_none_or(|plan| &plan.id != id)) {
        return Err(invalid("Plan değişti. Dosyaları yeniden seçin."));
    }
    let mut plan = plan;
    if append_to.as_ref().or(expected_plan.as_ref()).is_some()
        && let Some(existing) = stored.as_ref()
    {
        plan.nested_archives = existing.nested_archives.clone();
    }
    *state.selected_root.lock()
        .map_err(|_| error(ErrorCode::Internal, "Taşıma klasörü saklanamadı.", false))? =
        Some(plan.root.clone());
    *stored = Some(plan);
    Ok(response)
}

#[cfg(not(debug_assertions))]
fn naming_lookup_metadata(
    state: &DevelopmentRenameState, id: &str, source: &str, series: bool,
) -> Result<std::collections::BTreeMap<String, String>, AppError> {
    use crate::naming::{NamingKind, filename_metadata};
    {
        let plan = state.prepared.lock().map_err(|_| invalid("Taşıma planı okunamadı."))?;
        if !plan.as_ref().is_some_and(|plan| plan.id == id
            && plan.items.iter().any(|item| item.rename.source == source))
        {
            return Err(invalid("Dosya artık geçerli planda bulunmuyor."));
        }
    }
    let kind = if series { NamingKind::Dizi } else { NamingKind::Film };
    filename_metadata(Path::new(source), kind)
        .map_err(|_| invalid("Dosya adı çevrimiçi arama için çözümlenemedi."))
}

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct NamingOnlineInfo {
    matched_title: String,
    episode_name: Option<String>,
    tvmaze_status: String,
    imdb_status: String,
    imdb_rating: String,
    candidates: Vec<NamingShowCandidate>,
}

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
pub struct NamingShowCandidate {
    id: u32,
    name: String,
    premiered: String,
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn lookup_naming_episode<R: Runtime>(
    app: tauri::AppHandle<R>,
    state: State<'_, DevelopmentRenameState>,
    id: String,
    source: String,
    series: bool,
    show_id: Option<u32>,
) -> Result<NamingOnlineInfo, AppError> {
    use crate::archive::providers::{ArchiveLookup, CacheUpdate, native_cached_lookup, update_cache};

    let metadata = naming_lookup_metadata(&state, &id, &source, series)?;
    let title = metadata["title"].trim();
    if title.is_empty() { return Err(invalid("Dosya adından arama başlığı çıkarılamadı.")); }
    let title = title.to_owned();
    let year = metadata["year"].clone();
    let season = metadata["season"].parse::<u64>().ok();
    let episode = metadata["number"].parse::<u64>().ok();
    let key = format!("naming-v1:{}:{}:{year}", if series { "series" } else { "movie" }, title.to_lowercase());
    let (cache, _directories) = crate::commands::release_preferences::settings_path(&app, "arsiv_analiz.json")?;
    let settings = cache.parent().ok_or_else(|| invalid("Arama önbelleği açılamadı."))?.to_owned();
    let omdb_key = crate::commands::archive::load_stored_omdb_key(&app);
    let failure = || error(ErrorCode::Io, "Çevrimiçi sorgu tamamlanamadı.", true);
    let now = SystemTime::now().duration_since(UNIX_EPOCH).map_err(|_| failure())?.as_secs_f64();
    tauri::async_runtime::spawn_blocking(move || {
        let cancel = AtomicBool::new(false);
        if let Some(show_id) = show_id {
            if !series || !(1..=i32::MAX as u32).contains(&show_id) {
                return Err(invalid("Geçersiz TVmaze dizi adayı."));
            }
            update_cache(&settings, &key, CacheUpdate::SelectCandidate { show_id }, &cancel)
                .map_err(|_| invalid("Dizi adayı artık geçerli değil. Aramayı yenileyin."))?;
        }
        let result = native_cached_lookup(&settings, ArchiveLookup {
            key: &key, title: &title, year: &year, series, omdb_key: omdb_key.as_deref(),
            now, force_refresh: show_id.is_some(),
        }, &cancel).map_err(|_| failure())?;
        let episode_name = season.zip(episode).and_then(|(season, number)| {
            if result.tvmaze["match_status"] != "Eşleşti" { return None; }
            result.tvmaze["episodes"].as_array()?.iter()
                .find(|episode| episode["season"].as_u64() == Some(season)
                    && episode["number"].as_u64() == Some(number))?["name"]
                .as_str().map(str::to_owned)
        });
        let candidates = result.tvmaze["candidates"].as_array().into_iter().flatten()
            .filter_map(|row| Some(NamingShowCandidate {
                id: u32::try_from(row["id"].as_u64()?).ok()?,
                name: row["name"].as_str()?.to_owned(),
                premiered: row["premiered"].as_str().unwrap_or("").to_owned(),
            })).take(20).collect();
        Ok(NamingOnlineInfo {
            candidates,
            episode_name,
            matched_title: result.tvmaze["matched_title"].as_str().unwrap_or("").into(),
            tvmaze_status: result.tvmaze["match_status"].as_str().unwrap_or("").into(),
            imdb_status: result.omdb["imdb_status"].as_str().unwrap_or("").into(),
            imdb_rating: result.omdb["imdb_rating"].as_str().map(str::to_owned)
                .or_else(|| result.omdb["imdb_rating"].as_number().map(ToString::to_string))
                .unwrap_or_default(),
        })
    }).await.map_err(|_| failure())?
}

#[cfg(not(debug_assertions))]
#[derive(Clone, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct YearLookupCandidateDto {
    pub source: String,
    pub id: u64,
    pub title: String,
    pub year: String,
    pub detail: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub poster_url: Option<String>,
}

#[cfg(not(debug_assertions))]
fn encode_base64_bytes(bytes: &[u8]) -> String {
    const TABLE: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(bytes.len().div_ceil(3) * 4);
    for chunk in bytes.chunks(3) {
        let b0 = chunk[0];
        let b1 = *chunk.get(1).unwrap_or(&0);
        let b2 = *chunk.get(2).unwrap_or(&0);
        out.push(TABLE[(b0 >> 2) as usize] as char);
        out.push(TABLE[(((b0 & 0x03) << 4) | (b1 >> 4)) as usize] as char);
        out.push(if chunk.len() > 1 { TABLE[(((b1 & 0x0f) << 2) | (b2 >> 6)) as usize] as char } else { '=' });
        out.push(if chunk.len() > 2 { TABLE[(b2 & 0x3f) as usize] as char } else { '=' });
    }
    out
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn fetch_candidate_poster_preview(poster_url: String) -> Result<String, AppError> {
    let trimmed = poster_url.trim().to_owned();
    let allowed_host = if trimmed.starts_with("https://static.tvmaze.com/") {
        "static.tvmaze.com"
    } else if trimmed.starts_with("https://image.tmdb.org/t/p/") {
        "image.tmdb.org"
    } else if trimmed.starts_with("https://m.media-amazon.com/images/") {
        "m.media-amazon.com"
    } else {
        return Err(invalid("Desteklenmeyen poster adresi."));
    };
    if trimmed.len() > 512 {
        return Err(invalid("Poster adresi çok uzun."));
    }
    tauri::async_runtime::spawn_blocking(move || {
        let resp = crate::winhttp::https_get(&trimmed, &[allowed_host], &[], 6_000, 2 * 1024 * 1024)
            .map_err(|_| error(ErrorCode::ExternalTool, "Poster alınamadı.", true))?;
        if resp.status != 200 || resp.body.is_empty() {
            return Err(error(ErrorCode::ExternalTool, "Poster görüntüsü bulunamadı.", true));
        }
        let mime = if resp.body.starts_with(b"\x89PNG\r\n\x1a\n") {
            "image/png"
        } else if resp.body.len() >= 12 && &resp.body[0..4] == b"RIFF" && &resp.body[8..12] == b"WEBP" {
            "image/webp"
        } else {
            "image/jpeg"
        };
        Ok(format!("data:{mime};base64,{}", encode_base64_bytes(&resp.body)))
    })
    .await
    .map_err(|_| error(ErrorCode::Internal, "Poster önizlemesi hazırlanamadı.", false))?
}

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ArchiveSeriesYearsDto {
    pub matched_title: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub original_title: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub turkish_title: Option<String>,
    pub provider: Option<String>,
    pub provider_id: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub imdb_id: Option<String>,
    pub production_kind: Option<&'static str>,
    pub classification_evidence: Option<String>,
    pub identity_matched: bool,
    pub production_countries: Vec<String>,
    pub series_first_year: String,
    pub series_last_year: String,
    pub season_years: std::collections::HashMap<String, [String; 2]>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub candidates: Vec<YearLookupCandidateDto>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub poster_url: Option<String>,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub detail: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub overview: String,
}

#[cfg(not(debug_assertions))]
fn country_values(show: &serde_json::Value, field: &str, code_field: Option<&str>) -> Vec<String> {
    let mut countries: Vec<_> = show[field].as_array().into_iter().flatten().filter_map(|item| {
        let code = if let Some(key) = code_field { item[key].as_str()? } else { item.as_str()? };
        (code.len() == 2 && code.bytes().all(|byte| byte.is_ascii_alphabetic())).then(|| code.to_ascii_uppercase())
    }).collect();
    countries.sort();
    countries.dedup();
    countries
}

#[cfg(any(test, not(debug_assertions)))]
fn documentary_genre(show: &serde_json::Value) -> bool {
    show["genres"].as_array().is_some_and(|genres| genres.iter().any(|genre| {
        genre.as_str().or_else(|| genre["name"].as_str())
            .is_some_and(|name| name.eq_ignore_ascii_case("documentary") || name.eq_ignore_ascii_case("belgesel"))
            || genre["id"].as_u64() == Some(99)
    })) || show["Genre"].as_str().is_some_and(|genres| genres.split(',').any(|name| name.trim().eq_ignore_ascii_case("documentary")))
}

#[cfg(any(test, not(debug_assertions)))]
fn animation_genre(show: &serde_json::Value) -> bool {
    show["genres"].as_array().is_some_and(|genres| genres.iter().any(|genre| {
        genre.as_str().or_else(|| genre["name"].as_str())
            .is_some_and(|name| {
                name.eq_ignore_ascii_case("animation")
                    || name.eq_ignore_ascii_case("anime")
                    || name.eq_ignore_ascii_case("animasyon")
            })
            || genre["id"].as_u64() == Some(16)
    })) || show["Genre"].as_str().is_some_and(|genres| genres.split(',').any(|name| {
        let t = name.trim();
        t.eq_ignore_ascii_case("animation") || t.eq_ignore_ascii_case("anime")
    }))
}

#[cfg(any(test, not(debug_assertions)))]
fn classify_production(show: &serde_json::Value) -> &'static str {
    let kind = show["type"].as_str().unwrap_or("").to_ascii_lowercase();
    if kind == "documentary" || documentary_genre(show) { "Belgesel" }
    else if kind == "animation" || animation_genre(show) { "Animasyon" }
    else if matches!(kind.as_str(), "miniseries" | "mini-series" | "mini series" | "limited series") { "Mini Dizi" }
    else { "Dizi" }
}

#[cfg(any(test, not(debug_assertions)))]
fn classification_evidence(show: &serde_json::Value, provider: &str) -> Option<String> {
    let kind = classify_production(show);
    let raw = show["type"].as_str().unwrap_or("");
    if kind != "Dizi" {
        return Some(format!("{provider}: {kind}"));
    }
    // TVmaze Scripted alone does not distinguish a limited series from a regular series.
    let multi_season = show["number_of_seasons"].as_u64().is_some_and(|n| n > 1)
        || show.pointer("/_embedded/episodes").and_then(|v| v.as_array()).is_some_and(|episodes| {
            episodes.iter().filter_map(|episode| episode["season"].as_u64()).filter(|n| *n > 0).collect::<std::collections::HashSet<_>>().len() > 1
        });
    if multi_season || (provider == "TMDB" && matches!(raw.to_ascii_lowercase().as_str(), "scripted" | "reality" | "talk show" | "news" | "video" | "variety")) {
        Some(format!("{provider}: {kind}"))
    } else { None }
}

#[allow(dead_code)]
fn normalized_title_key(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    for ch in text.chars().flat_map(char::to_lowercase) {
        match ch {
            'æ' => out.push_str("ae"),
            'œ' => out.push_str("oe"),
            'ß' => out.push_str("ss"),
            'þ' => out.push_str("th"),
            'á' | 'à' | 'â' | 'ä' | 'ã' | 'å' | 'ā' | 'ă' | 'ą' => out.push('a'),
            'é' | 'è' | 'ê' | 'ë' | 'ē' | 'ĕ' | 'ė' | 'ę' | 'ě' => out.push('e'),
            'í' | 'ì' | 'î' | 'ï' | 'ı' | 'ī' | 'ĭ' | 'į' => out.push('i'),
            'ó' | 'ò' | 'ô' | 'ö' | 'õ' | 'ø' | 'ō' | 'ŏ' | 'ő' => out.push('o'),
            'ú' | 'ù' | 'û' | 'ü' | 'ū' | 'ŭ' | 'ů' | 'ű' | 'ų' => out.push('u'),
            'ç' | 'ć' | 'ĉ' | 'ċ' | 'č' => out.push('c'),
            'ğ' | 'ĝ' | 'ġ' | 'ģ' => out.push('g'),
            'ş' | 'ś' | 'ŝ' | 'š' => out.push('s'),
            'ñ' | 'ń' | 'ņ' | 'ň' => out.push('n'),
            'ý' | 'ÿ' | 'ŷ' => out.push('y'),
            'ð' | 'đ' | 'ď' => out.push('d'),
            'ł' | 'ĺ' | 'ļ' | 'ľ' => out.push('l'),
            'ž' | 'ź' | 'ż' => out.push('z'),
            'ř' | 'ŕ' | 'ŗ' => out.push('r'),
            c if c.is_alphanumeric() => out.push(c),
            _ => {}
        }
    }
    out
}

#[allow(dead_code)]
fn core_title_key(text: &str) -> String {
    let head = text
        .split(" - ")
        .next()
        .and_then(|s| s.split(" – ").next())
        .and_then(|s| s.split(" — ").next())
        .and_then(|s| s.split(": ").next())
        .unwrap_or(text);
    normalized_title_key(head)
}

#[allow(dead_code)]
fn same_production_title(value: &str, title: &str) -> bool {
    !title.is_empty() && normalized_title_key(value) == normalized_title_key(title)
}

#[allow(dead_code)]
fn title_tokens_for_acronym(input: &str) -> Vec<String> {
    input
        .replace('&', " ")
        .split(|c: char| !c.is_alphanumeric())
        .filter(|w| !w.is_empty())
        .map(|w| w.to_lowercase())
        .filter(|w| w != "and")
        .collect()
}

fn titles_match_with_acronym(a: &str, b: &str) -> bool {
    let ta = title_tokens_for_acronym(a);
    let tb = title_tokens_for_acronym(b);
    if ta.is_empty() || tb.is_empty() {
        return false;
    }
    let check = |short: &[String], full: &[String]| -> bool {
        if short.len() < 2 || short.len() >= full.len() {
            return false;
        }
        let prefix = short.len() - 1;
        if short[..prefix] != full[..prefix] {
            return false;
        }
        let acronym = &short[prefix];
        let rest = &full[prefix..];
        if acronym.len() < 2 || rest.len() != acronym.len() {
            return false;
        }
        let initials: String = rest.iter().filter_map(|w| w.chars().next()).collect();
        initials == *acronym
    };
    check(&ta, &tb) || check(&tb, &ta)
}

fn titles_refer_to_same_show(a: &str, b: &str) -> bool {
    let norm_a = normalized_title_key(a);
    let norm_b = normalized_title_key(b);
    if norm_a.is_empty() || norm_b.is_empty() {
        return false;
    }
    if norm_a == norm_b {
        return true;
    }
    if titles_match_with_acronym(a, b) {
        return true;
    }
    let core_a = core_title_key(a);
    let core_b = core_title_key(b);
    if core_a.len() >= 4 && core_a == core_b {
        return true;
    }
    if (core_a.len() >= 5 && norm_b.starts_with(&core_a))
        || (core_b.len() >= 5 && norm_a.starts_with(&core_b))
    {
        return true;
    }
    if (norm_a.starts_with(&norm_b) && norm_b.len() >= 5)
        || (norm_b.starts_with(&norm_a) && norm_a.len() >= 5)
    {
        return true;
    }
    if (norm_a.ends_with(&norm_b) && norm_b.len() >= 6)
        || (norm_b.ends_with(&norm_a) && norm_a.len() >= 6)
    {
        return true;
    }
    false
}

#[allow(dead_code)]
fn is_same_cross_provider_candidate(
    a_title: &str,
    a_orig: Option<&str>,
    a_year: &str,
    b_title: &str,
    b_orig: Option<&str>,
    b_year: &str,
) -> bool {
    if a_year.is_empty() || b_year.is_empty() || a_year != b_year {
        return false;
    }
    let a_names = [Some(a_title), a_orig];
    let b_names = [Some(b_title), b_orig];
    for na in a_names.into_iter().flatten() {
        for nb in b_names.into_iter().flatten() {
            if titles_refer_to_same_show(na, nb) {
                return true;
            }
        }
    }
    false
}

#[cfg(test)]
#[test]
fn production_classifier_does_not_infer_miniseries_from_one_season() {
    let single = serde_json::json!({"type":"Scripted","number_of_seasons":1});
    assert_eq!(classify_production(&single), "Dizi");
    assert!(classification_evidence(&single, "TVmaze").is_none());
    assert_eq!(classify_production(&serde_json::json!({"type":"Miniseries"})), "Mini Dizi");
    assert_eq!(classify_production(&serde_json::json!({"genres":[{"id":99}],"type":"Miniseries"})), "Belgesel");
    assert!(documentary_genre(&serde_json::json!({"Genre":"Drama, Documentary"})));
}

#[cfg(test)]
#[test]
fn cross_provider_dedup_merges_localized_same_year_show_and_keeps_distinct_remakes() {
    assert!(is_same_cross_provider_candidate(
        "Maxton Hall - Aramızdaki Dünya",
        Some("Maxton Hall - Die Welt zwischen uns"),
        "2024",
        "Maxton Hall",
        None,
        "2024",
    ));
    assert!(titles_refer_to_same_show(
        "Maxton Hall - Die Welt zwischen uns",
        "Maxton Hall The World Between Us",
    ));
    assert!(titles_refer_to_same_show(
        "Maxton Hall - Die Welt zwischen uns",
        "Die Welt zwischen uns",
    ));
    assert!(!is_same_cross_provider_candidate(
        "The Office",
        None,
        "2001",
        "The Office",
        None,
        "2005",
    ));
}

#[cfg(not(debug_assertions))]
fn plain_show_overview(raw: &str) -> String {
    let mut text = String::new();
    let mut in_tag = false;
    for ch in raw.chars() {
        match ch {
            '<' => in_tag = true,
            '>' if in_tag => {
                in_tag = false;
                text.push(' ');
            }
            _ if !in_tag => text.push(ch),
            _ => {}
        }
    }
    text.split_whitespace().collect::<Vec<_>>().join(" ")
}

#[cfg(not(debug_assertions))]
fn parse_tvmaze_show_years(show: &serde_json::Value, fallback_title: &str) -> ArchiveSeriesYearsDto {
    use std::collections::HashMap;
    let mut season_bounds: HashMap<u64, (String, String)> = HashMap::new();
    let mut global_min = String::new();
    let mut global_max = String::new();
    if let Some(eps) = show.pointer("/_embedded/episodes").and_then(|v| v.as_array()) {
        for ep in eps {
            let Some(season_num) = ep["season"].as_u64() else { continue };
            let Some(airdate) = ep["airdate"].as_str() else { continue };
            let yr: String = airdate.chars().take(4).collect();
            if yr.len() != 4 || !yr.bytes().all(|b| b.is_ascii_digit()) {
                continue;
            }
            if global_min.is_empty() || yr < global_min {
                global_min = yr.clone();
            }
            if global_max.is_empty() || yr > global_max {
                global_max = yr.clone();
            }
            season_bounds
                .entry(season_num)
                .and_modify(|(mn, mx)| {
                    if yr < *mn { *mn = yr.clone(); }
                    if yr > *mx { *mx = yr.clone(); }
                })
                .or_insert_with(|| (yr.clone(), yr));
        }
    }
    let premiered_year: String = show["premiered"].as_str().unwrap_or("").chars().take(4).collect();
    let ended_year: String = show["ended"].as_str().unwrap_or("").chars().take(4).collect();
    let status = show["status"].as_str().unwrap_or("");
    let is_ongoing = ended_year.is_empty()
        && (matches!(status, "Running" | "In Development" | "To Be Determined")
            || (show["ended"].is_null() && status != "Ended"));
    let series_first = if premiered_year.len() == 4 { premiered_year } else { global_min };
    let series_last = if ended_year.len() == 4 {
        ended_year
    } else if is_ongoing && !series_first.is_empty() {
        "–".to_owned()
    } else if !global_max.is_empty() && global_max != series_first {
        global_max
    } else {
        series_first.clone()
    };
    let season_years: HashMap<String, [String; 2]> = season_bounds
        .into_iter()
        .map(|(k, (mn, mx))| (k.to_string(), [mn, mx]))
        .collect();
    ArchiveSeriesYearsDto {
        matched_title: show["name"].as_str().unwrap_or(fallback_title).to_owned(),
        original_title: None,
        turkish_title: None,
        provider: Some("tvmaze".into()),
        provider_id: show["id"].as_u64(),
        imdb_id: show.pointer("/externals/imdb").and_then(|v| v.as_str()).filter(|id| valid_imdb_id(id)).map(str::to_owned),
        production_kind: Some(classify_production(show)),
        classification_evidence: classification_evidence(show, "TVmaze"),
        identity_matched: show["name"].as_str().is_some_and(|name| same_production_title(name, fallback_title)),
        production_countries: Vec::new(),
        series_first_year: series_first,
        series_last_year: series_last,
        season_years,
        candidates: Vec::new(),
        poster_url: show
            .pointer("/image/medium")
            .or_else(|| show.pointer("/image/original"))
            .and_then(|v| v.as_str())
            .map(|s| s.replace("http://", "https://"))
            .filter(|s| s.starts_with("https://static.tvmaze.com/")),
        detail: {
            let genres = show["genres"]
                .as_array()
                .map(|a| a.iter().filter_map(|g| g.as_str()).collect::<Vec<_>>().join(", "))
                .unwrap_or_default();
            let net = show.pointer("/network/name")
                .or_else(|| show.pointer("/webChannel/name"))
                .and_then(|v| v.as_str())
                .unwrap_or("");
            let rating = show.pointer("/rating/average")
                .and_then(|v| v.as_f64())
                .map(|r| format!("★ {r:.1}"))
                .unwrap_or_default();
            [net.to_owned(), genres, rating, format!("TVmaze")]
                .into_iter()
                .filter(|s| !s.is_empty())
                .collect::<Vec<_>>()
                .join(" · ")
        },
        overview: plain_show_overview(show["summary"].as_str().unwrap_or("")),
    }
}

#[cfg(not(debug_assertions))]
fn tmdb_get_json(path_and_query: &str, token: &str) -> Result<serde_json::Value, AppError> {
    use crate::winhttp::https_get;
    let sep = if path_and_query.contains('?') { '&' } else { '?' };
    let bearer = format!("Bearer {token}");
    let (url, headers): (String, Vec<(&str, &str)>) = if token.contains('.') {
        (
            format!("https://api.themoviedb.org/3{path_and_query}"),
            vec![("Authorization", bearer.as_str())],
        )
    } else {
        (
            format!("https://api.themoviedb.org/3{path_and_query}{sep}api_key={token}"),
            Vec::new(),
        )
    };
    let resp = https_get(&url, &["api.themoviedb.org"], &headers, 8_000, 512 * 1024)
        .map_err(|_| error(ErrorCode::ExternalTool, "TMDB bağlantısı kurulamadı.", true))?;
    if resp.status != 200 {
        return Err(error(ErrorCode::ExternalTool, "TMDB sorgusu tamamlanamadı.", true));
    }
    serde_json::from_slice(&resp.body)
        .map_err(|_| error(ErrorCode::ExternalTool, "TMDB yanıtı okunamadı.", true))
}

#[cfg(not(debug_assertions))]
fn fetch_tvmaze_by_id(show_id: u64, fallback_title: &str, token: Option<&str>, omdb_key: Option<&str>) -> Result<ArchiveSeriesYearsDto, AppError> {
    let url = format!("https://api.tvmaze.com/shows/{show_id}?embed=episodes");
    let resp = crate::winhttp::https_get(&url, &["api.tvmaze.com"], &[], 8_000, 1024 * 1024)
        .map_err(|_| error(ErrorCode::ExternalTool, "TVmaze bağlantısı kurulamadı.", true))?;
    if resp.status != 200 {
        return Err(invalid("Seçilen yapım TVmaze üzerinden okunamadı."));
    }
    let show: serde_json::Value = serde_json::from_slice(&resp.body)
        .map_err(|_| invalid("TVmaze yanıtı okunamadı."))?;
    Ok(add_verified_series_countries(parse_tvmaze_show_years(&show, fallback_title),
        show.pointer("/externals/imdb").and_then(serde_json::Value::as_str), token, omdb_key))
}

#[cfg(not(debug_assertions))]
fn add_verified_series_countries(
    mut result: ArchiveSeriesYearsDto,
    imdb_id: Option<&str>,
    token: Option<&str>,
    omdb_key: Option<&str>,
) -> ArchiveSeriesYearsDto {
    if let Some((imdb, token)) = imdb_id.zip(token)
        && imdb.starts_with("tt") && imdb.len() > 2 && imdb[2..].bytes().all(|byte| byte.is_ascii_digit())
        && let Ok(found) = tmdb_get_json(&format!("/find/{imdb}?external_source=imdb_id"), token)
        && let Some(show) = found["tv_results"].as_array().and_then(|rows| rows.first())
    {
        result.production_countries = country_values(show, "origin_country", None);
        if (result.production_kind == Some("Dizi") || result.classification_evidence.is_none())
            && let Some(tmdb_id) = show["id"].as_u64()
            && let Ok(details) = tmdb_get_json(&format!("/tv/{tmdb_id}"), token)
        {
            let tmdb_kind = classify_production(&details);
            if tmdb_kind != "Dizi" || result.classification_evidence.is_none() {
                result.production_kind = Some(tmdb_kind);
                result.classification_evidence = classification_evidence(&details, "TMDB");
            }
        }
    }
    if result.production_countries.is_empty()
        && let Some((imdb, key)) = imdb_id.zip(omdb_key)
    {
        let url = format!("https://www.omdbapi.com/?i={}&apikey={}", crate::winhttp::url_encode_component(imdb), crate::winhttp::url_encode_component(key));
        if let Ok(response) = crate::winhttp::https_get(&url, &["www.omdbapi.com"], &[], 8_000, 512 * 1024)
            && response.status == 200
            && let Ok(show) = serde_json::from_slice::<serde_json::Value>(&response.body)
            && show["imdbID"] == imdb && show["Type"] == "series"
        {
            result.production_countries = omdb_countries(&show);
        }
    }
    result
}

#[cfg(not(debug_assertions))]
fn omdb_countries(production: &serde_json::Value) -> Vec<String> {
    production["Country"].as_str().unwrap_or("").split(',')
        .map(str::trim).filter(|country| !country.is_empty() && *country != "N/A")
        .map(str::to_owned).collect()
}

#[cfg(not(debug_assertions))]
fn tmdb_english_title(val: &serde_json::Value, orig_field: &str, trans_field: &str) -> Option<String> {
    if val["original_language"].as_str() == Some("en")
        && let Some(orig) = val[orig_field].as_str().map(str::trim).filter(|s| !s.is_empty())
    {
        return Some(orig.to_owned());
    }
    let rows = val.pointer("/translations/translations")?.as_array()?;
    let pick = |country: Option<&str>| {
        rows.iter().find_map(|row| {
            if row["iso_639_1"].as_str() != Some("en") {
                return None;
            }
            if let Some(cc) = country
                && row["iso_3166_1"].as_str() != Some(cc)
            {
                return None;
            }
            row.pointer(&format!("/data/{trans_field}"))
                .and_then(|v| v.as_str())
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .map(str::to_owned)
        })
    };
    pick(Some("US")).or_else(|| pick(None))
}

#[cfg(not(debug_assertions))]
fn fetch_tmdb_by_id(tv_id: u64, token: &str, fallback_title: &str) -> Result<ArchiveSeriesYearsDto, AppError> {
    use std::collections::HashMap;
    let show = tmdb_get_json(&format!("/tv/{tv_id}?language=tr-TR&append_to_response=external_ids,translations"), token)?;
    let first: String = show["first_air_date"].as_str().unwrap_or("").chars().take(4).collect();
    let last: String = show["last_air_date"].as_str().unwrap_or("").chars().take(4).collect();
    let mut season_years: HashMap<String, [String; 2]> = HashMap::new();
    if let Some(seasons) = show["seasons"].as_array() {
        for s in seasons {
            let Some(num) = s["season_number"].as_u64() else { continue };
            if num == 0 { continue; }
            let yr: String = s["air_date"].as_str().unwrap_or("").chars().take(4).collect();
            if yr.len() == 4 && yr.bytes().all(|b| b.is_ascii_digit()) {
                season_years.insert(num.to_string(), [yr.clone(), yr]);
            }
        }
    }
    let series_first = if first.len() == 4 { first } else { String::new() };
    let in_production = show["in_production"].as_bool().unwrap_or(false);
    let tmdb_status = show["status"].as_str().unwrap_or("");
    let is_ongoing = in_production
        || matches!(tmdb_status, "Returning Series" | "In Production" | "Planned");
    let series_last = if is_ongoing && !series_first.is_empty() {
        "–".to_owned()
    } else if last.len() == 4 && !series_first.is_empty() && last >= series_first {
        last
    } else {
        series_first.clone()
    };
    let tr_name = show["name"].as_str().map(str::trim).filter(|s| !s.is_empty());
    let orig_name = show["original_name"].as_str().map(str::trim).filter(|s| !s.is_empty());
    let en_name = tmdb_english_title(&show, "original_name", "name");
    let matched_title = en_name
        .or_else(|| orig_name.map(str::to_owned))
        .or_else(|| tr_name.map(str::to_owned))
        .unwrap_or_else(|| fallback_title.to_owned());
    let original_title = orig_name
        .filter(|s| !same_production_title(s, &matched_title))
        .map(str::to_owned);
    let turkish_title = tr_name
        .filter(|s| !same_production_title(s, &matched_title))
        .map(str::to_owned);
    let mut result = ArchiveSeriesYearsDto {
        matched_title,
        original_title,
        turkish_title,
        provider: Some("tmdb".into()),
        provider_id: Some(tv_id),
        imdb_id: show.pointer("/external_ids/imdb_id").and_then(|v| v.as_str())
            .filter(|id| valid_imdb_id(id)).map(str::to_owned),
        production_kind: Some(classify_production(&show)),
        classification_evidence: classification_evidence(&show, "TMDB"),
        identity_matched: ["name", "original_name"].iter().any(|field| show[*field].as_str().is_some_and(|name| same_production_title(name, fallback_title))),
        production_countries: country_values(&show, "origin_country", None),
        series_first_year: series_first,
        series_last_year: series_last,
        season_years,
        candidates: Vec::new(),
        poster_url: show["poster_path"]
            .as_str()
            .filter(|p| p.starts_with('/'))
            .map(|p| format!("https://image.tmdb.org/t/p/w500{p}")),
        detail: {
            let genres = show["genres"]
                .as_array()
                .map(|a| a.iter().filter_map(|g| g["name"].as_str()).collect::<Vec<_>>().join(", "))
                .unwrap_or_default();
            let net = show["networks"]
                .as_array()
                .and_then(|a| a.first())
                .and_then(|n| n["name"].as_str())
                .unwrap_or("");
            let rating = show["vote_average"]
                .as_f64()
                .filter(|r| *r > 0.0)
                .map(|r| format!("★ {r:.1}"))
                .unwrap_or_default();
            [net.to_owned(), genres, rating, "TMDB".to_owned()]
                .into_iter()
                .filter(|s| !s.is_empty())
                .collect::<Vec<_>>()
                .join(" · ")
        },
        overview: plain_show_overview(show["overview"].as_str().unwrap_or("")),
    };
    maybe_promote_miniseries_from_imdb(&mut result);
    Ok(result)
}

#[cfg(not(debug_assertions))]
fn maybe_promote_miniseries_from_imdb(result: &mut ArchiveSeriesYearsDto) {
    if result.production_kind != Some("Dizi") || result.season_years.len() > 1 {
        return;
    }
    let Some(imdb_id) = result.imdb_id.as_deref().filter(|id| valid_imdb_id(id)) else {
        return;
    };
    let url = format!("https://v3.sg.media-imdb.com/suggestion/t/{imdb_id}.json");
    let Ok(resp) = crate::winhttp::https_get(
        &url,
        &["v3.sg.media-imdb.com"],
        &[("Accept", "application/json")],
        3_500,
        256 * 1024,
    ) else {
        return;
    };
    if resp.status != 200 {
        return;
    }
    let Ok(json) = serde_json::from_slice::<serde_json::Value>(&resp.body) else {
        return;
    };
    let Some(items) = json["d"].as_array() else {
        return;
    };
    let is_mini = items.iter().any(|item| {
        if item["id"].as_str() != Some(imdb_id) {
            return false;
        }
        let qid = item["qid"].as_str().unwrap_or("").to_ascii_lowercase();
        let q = item["q"].as_str().unwrap_or("").to_ascii_lowercase();
        qid == "tvminiseries" || q.contains("mini-series") || q.contains("mini series")
    });
    if is_mini {
        result.production_kind = Some("Mini Dizi");
        result.classification_evidence = Some("IMDb: Mini Dizi".to_owned());
    }
}

#[cfg(not(debug_assertions))]
fn film_result(title: String, year: String) -> ArchiveSeriesYearsDto {
    ArchiveSeriesYearsDto {
        matched_title: title, original_title: None, turkish_title: None, provider: None, provider_id: None, imdb_id: None, production_kind: Some("Film"),
        classification_evidence: None, identity_matched: false,
        production_countries: Vec::new(),
        series_first_year: year.clone(), series_last_year: year, season_years: Default::default(),
        candidates: Vec::new(), poster_url: None, detail: String::new(), overview: String::new(),
    }
}

#[cfg(not(debug_assertions))]
fn film_year(value: &str) -> String {
    let year = value.get(..4).unwrap_or("");
    if year.bytes().all(|byte| byte.is_ascii_digit()) { year.to_owned() } else { String::new() }
}

#[cfg(not(debug_assertions))]
fn fetch_tmdb_film(id: u64, token: &str, title: &str) -> Result<ArchiveSeriesYearsDto, AppError> {
    let movie = tmdb_get_json(&format!("/movie/{id}?language=tr-TR&append_to_response=translations"), token)?;
    let tr_title = movie["title"].as_str().map(str::trim).filter(|s| !s.is_empty());
    let orig_title = movie["original_title"].as_str().map(str::trim).filter(|s| !s.is_empty());
    let en_title = tmdb_english_title(&movie, "original_title", "title");
    let matched = en_title
        .or_else(|| orig_title.map(str::to_owned))
        .or_else(|| tr_title.map(str::to_owned))
        .unwrap_or_else(|| title.to_owned());
    let mut result = film_result(
        matched,
        film_year(movie["release_date"].as_str().unwrap_or("")),
    );
    result.production_countries = country_values(&movie, "production_countries", Some("iso_3166_1"));
    result.provider = Some("tmdbMovie".into());
    result.provider_id = Some(id);
    result.original_title = orig_title
        .filter(|s| !same_production_title(s, &result.matched_title))
        .map(str::to_owned);
    result.turkish_title = tr_title
        .filter(|s| !same_production_title(s, &result.matched_title))
        .map(str::to_owned);
    result.imdb_id = movie["imdb_id"].as_str().filter(|id| valid_imdb_id(id)).map(str::to_owned);
    result.identity_matched = ["title", "original_title"].iter().any(|field| movie[*field].as_str().is_some_and(|name| same_production_title(name, title)));
    if documentary_genre(&movie) { result.production_kind = Some("Belgesel"); }
    else if animation_genre(&movie) { result.production_kind = Some("Animasyon"); }
    if movie["genres"].as_array().is_some_and(|genres| !genres.is_empty()) {
        result.classification_evidence = Some(format!("TMDB: {}", result.production_kind.unwrap_or("Film")));
    }
    result.poster_url = movie["poster_path"].as_str().filter(|path| path.starts_with('/'))
        .map(|path| format!("https://image.tmdb.org/t/p/w500{path}"));
    let genres = movie["genres"].as_array().into_iter().flatten()
        .filter_map(|genre| genre["name"].as_str()).collect::<Vec<_>>().join(", ");
    let rating = movie["vote_average"].as_f64().filter(|rating| *rating > 0.0)
        .map(|rating| format!("★ {rating:.1}")).unwrap_or_default();
    result.detail = [genres.as_str(), rating.as_str(), "TMDB"].into_iter()
        .filter(|part| !part.is_empty()).collect::<Vec<_>>().join(" · ");
    result.overview = plain_show_overview(movie["overview"].as_str().unwrap_or(""));
    Ok(result)
}

#[cfg(not(debug_assertions))]
fn lookup_archive_film(
    title: &str, year: &str, imdb: Option<&str>, selection: Option<u64>,
    tmdb_token: Option<&str>, omdb_key: Option<&str>,
) -> Result<ArchiveSeriesYearsDto, AppError> {
    use crate::winhttp::{https_get, url_encode_component};
    if let Some(id) = selection {
        let token = tmdb_token.ok_or_else(|| invalid("Film adayını açmak için TMDB anahtarı gerekli."))?;
        return fetch_tmdb_film(id, token, title);
    }
    if let Some(token) = tmdb_token {
        if let Some(imdb) = imdb {
            if let Ok(found) = tmdb_get_json(&format!("/find/{imdb}?external_source=imdb_id"), token)
                && let Some(id) = found["movie_results"][0]["id"].as_u64()
                && let Ok(result) = fetch_tmdb_film(id, token, title)
            { return Ok(result); }
        } else if !title.is_empty() {
            let filter = if year.is_empty() { String::new() } else { format!("&year={}", url_encode_component(year)) };
            let query = format!("/search/movie?query={}&language=tr-TR{filter}", url_encode_component(title));
            if let Ok(found) = tmdb_get_json(&query, token) {
                let key = normalized_title_key(title);
                let movies: Vec<_> = found["results"].as_array().into_iter().flatten().take(16).collect();
                let exact: Vec<_> = movies.iter().copied().filter(|movie| {
                    ["title", "original_title"].into_iter().any(|field| movie[field].as_str()
                        .is_some_and(|name| normalized_title_key(name) == key))
                }).collect();
                if let [movie] = exact.as_slice()
                    && let Some(id) = movie["id"].as_u64()
                    && let Ok(result) = fetch_tmdb_film(id, token, title)
                { return Ok(result); }
                if exact.is_empty()
                    && let [movie] = movies.as_slice()
                    && !year.is_empty()
                    && film_year(movie["release_date"].as_str().unwrap_or("")) == year
                    && let Some(id) = movie["id"].as_u64()
                    && let Ok(mut result) = fetch_tmdb_film(id, token, title)
                {
                    result.identity_matched = true;
                    return Ok(result);
                }
                let mut result = film_result(title.into(), String::new());
                result.candidates = (if exact.is_empty() { movies } else { exact }).into_iter().filter_map(|movie| {
                    Some(YearLookupCandidateDto {
                        source: "tmdbMovie".into(),
                        id: movie["id"].as_u64()?,
                        title: movie["title"].as_str()?.into(),
                        year: film_year(movie["release_date"].as_str().unwrap_or("")),
                        detail: "TMDB · Film".into(),
                        poster_url: movie["poster_path"].as_str().filter(|path| path.starts_with('/'))
                            .map(|path| format!("https://image.tmdb.org/t/p/w342{path}")),
                    })
                }).collect();
                if !result.candidates.is_empty() { return Ok(result); }
            }
        }
    }
    if let Some(key) = omdb_key {
        let query = if let Some(imdb) = imdb { format!("i={}", url_encode_component(imdb)) }
            else { format!("t={}&type=movie&y={}", url_encode_component(title), url_encode_component(year)) };
        let url = format!("https://www.omdbapi.com/?{query}&plot=short&apikey={}", url_encode_component(key));
        if let Ok(response) = https_get(&url, &["www.omdbapi.com"], &[], 8_000, 512 * 1024)
            && response.status == 200
            && let Ok(movie) = serde_json::from_slice::<serde_json::Value>(&response.body)
            && movie["Response"] == "True" && movie["Type"] == "movie"
        {
            let mut result = film_result(movie["Title"].as_str().unwrap_or(title).into(),
                film_year(movie["Year"].as_str().unwrap_or("")));
            result.detail = ["Genre", "Runtime", "imdbRating"].into_iter().filter_map(|field|
                movie[field].as_str().filter(|value| !value.is_empty() && *value != "N/A"))
                .chain(std::iter::once("OMDb")).collect::<Vec<_>>().join(" · ");
            result.provider = Some("omdbMovie".into());
            result.imdb_id = movie["imdbID"].as_str().filter(|id| valid_imdb_id(id)).map(str::to_owned);
            result.provider_id = movie["imdbID"].as_str().and_then(|id| id.strip_prefix("tt")).and_then(|id| id.parse().ok());
            result.identity_matched = movie["Title"].as_str().is_some_and(|name| same_production_title(name, title));
            if documentary_genre(&movie) { result.production_kind = Some("Belgesel"); }
            else if animation_genre(&movie) { result.production_kind = Some("Animasyon"); }
            if movie["Genre"].as_str().is_some_and(|genre| !genre.is_empty() && genre != "N/A") {
                result.classification_evidence = Some(format!("OMDb: {}", result.production_kind.unwrap_or("Film")));
            }
            result.production_countries = omdb_countries(&movie);
            result.overview = movie["Plot"].as_str().filter(|plot| *plot != "N/A").unwrap_or("").to_owned();
            result.poster_url = movie["Poster"].as_str().filter(|url| url.starts_with("https://m.media-amazon.com/images/")).map(str::to_owned);
            return Ok(result);
        }
    }
    if imdb.is_none() && !title.is_empty() {
        let queries: Vec<String> = if year.is_empty() {
            vec![title.to_owned()]
        } else {
            vec![format!("{title} {year}"), title.to_owned()]
        };
        let normalized = |name: &str| {
            name.chars()
                .filter(|ch| ch.is_alphanumeric())
                .flat_map(char::to_lowercase)
                .collect::<String>()
        };
        let key = normalized(title);
        let is_movie_item = |item: &serde_json::Value| {
            let qid = item["qid"].as_str().unwrap_or("");
            let q_label = item["q"].as_str().unwrap_or("");
            matches!(qid, "movie" | "tvMovie" | "short" | "video")
                || q_label.eq_ignore_ascii_case("feature")
                || q_label.eq_ignore_ascii_case("TV movie")
        };
        let target_year: Option<i64> = year.parse().ok();
        for q in queries {
            let url = format!(
                "https://v3.sg.media-imdb.com/suggestion/x/{}.json",
                url_encode_component(&q)
            );
            if let Ok(response) = https_get(
                &url,
                &["v3.sg.media-imdb.com"],
                &[("Accept", "application/json")],
                6_000,
                512 * 1024,
            ) && response.status == 200
                && let Ok(json) = serde_json::from_slice::<serde_json::Value>(&response.body)
                && let Some(items) = json["d"].as_array()
            {
                let movie_matches: Vec<&serde_json::Value> = items
                    .iter()
                    .filter(|item| {
                        is_movie_item(item)
                            && item["id"].as_str().is_some_and(valid_imdb_id)
                            && item["l"].as_str().is_some_and(|name| normalized(name) == key)
                    })
                    .collect();
                let matched = movie_matches
                    .iter()
                    .copied()
                    .find(|item| {
                        year.is_empty()
                            || item["y"].as_u64().map(|y| y.to_string()).as_deref() == Some(year)
                    })
                    .or_else(|| {
                        target_year.and_then(|ty| {
                            movie_matches.iter().copied().find(|item| {
                                item["y"].as_u64().map_or(true, |y| (y as i64 - ty).abs() <= 1)
                            })
                        })
                    });
                if let Some(movie) = matched {
                    let matched_title = movie["l"].as_str().unwrap_or(title).to_owned();
                    let matched_year = movie["y"]
                        .as_u64()
                        .map(|y| y.to_string())
                        .unwrap_or_else(|| year.to_owned());
                    let imdb_str = movie["id"].as_str().unwrap_or("");
                    let mut result = film_result(matched_title, matched_year);
                    result.provider = Some("imdbMovie".into());
                    result.imdb_id = Some(imdb_str.to_owned());
                    result.provider_id = imdb_str.strip_prefix("tt").and_then(|s| s.parse().ok());
                    result.identity_matched = true;
                    result.classification_evidence = Some("IMDb: Film".into());
                    let cast = movie["s"].as_str().unwrap_or("").trim();
                    result.detail = if cast.is_empty() {
                        "Film · IMDb".into()
                    } else {
                        format!("{cast} · IMDb")
                    };
                    result.poster_url = movie["i"]["imageUrl"]
                        .as_str()
                        .filter(|u| u.starts_with("https://m.media-amazon.com/images/"))
                        .map(|u| u.replace("._V1_.jpg", "._V1_UX360_.jpg"));
                    return Ok(result);
                }
            }
        }
    }
    if imdb.is_none() && !year.is_empty() {
        let mut result = film_result(title.into(), year.into());
        result.detail = "Dosya adındaki yıl · Çevrimiçi film bilgisi alınamadı".into();
        return Ok(result);
    }
    Err(invalid("Film bilgisi bulunamadı. TMDB veya OMDb ayarlarını ve film adını kontrol edin."))
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn lookup_archive_series_years<R: Runtime>(
    app: tauri::AppHandle<R>,
    state: State<'_, DevelopmentRenameState>,
    id: Option<String>,
    title: Option<String>,
    year: Option<String>,
    automatic: Option<bool>,
    selected_source: Option<String>,
    selected_id: Option<u64>,
    imdb_id: Option<String>,
    movie: Option<bool>,
    source_file: Option<String>,
) -> Result<ArchiveSeriesYearsDto, AppError> {
    use crate::winhttp::{https_get, url_encode_component};

    let movie = movie.unwrap_or(false);
    let failure = || error(ErrorCode::Io, "Yapım bilgileri alınamadı.", true);
    let (title, alt_title, file_year) = if let Some(id) = id {
        let source = {
            let store = state.prepared.lock().map_err(|_| failure())?;
            let plan = store.as_ref().filter(|plan| plan.id == id)
                .ok_or_else(|| invalid("Plan süresi doldu; dosyaları yeniden seçin."))?;
            if automatic.unwrap_or(false) && source_file.is_none() && !movie {
                use crate::naming::{NamingKind, filename_metadata};
                let mut titles = plan.items.iter().map(|item| {
                    filename_metadata(Path::new(&item.rename.source), NamingKind::Dizi).ok()
                        .filter(|data| !data["number"].is_empty())
                        .map(|data| data["title"].trim().to_lowercase())
                });
                let first = titles.next().flatten().filter(|title| !title.is_empty());
                if first.is_none() || titles.any(|title| title != first) {
                    return Err(invalid("Yapım türü otomatik belirlenemedi."));
                }
            }
            plan.items.iter().find(|item| source_file.as_ref().is_none_or(|source| &item.rename.source == source))
                .map(|item| item.rename.source.clone())
                .ok_or_else(|| invalid("Planlanan dosya bulunamadı."))?
        };
        let metadata = naming_lookup_metadata(&state, &id, &source, !movie)?;
        let alt = metadata
            .get("alt_title")
            .map(|s| s.trim().to_owned())
            .filter(|s| !s.is_empty());
        (metadata["title"].trim().to_owned(), alt, metadata["year"].trim().to_owned())
    } else {
        let raw_title = title.as_deref().unwrap_or("").trim();
        if raw_title.is_empty() || raw_title.len() > 256 || raw_title.chars().any(char::is_control) {
            return Err(invalid("Arama için geçerli bir dizi adı girin."));
        }
        let (primary, alt) = crate::naming::metadata::split_aka_title(raw_title);
        let year = year.as_deref().unwrap_or("").trim();
        let year = if year.len() == 4 && year.bytes().all(|byte| byte.is_ascii_digit()) { year } else { "" };
        (primary, alt, year.to_owned())
    };
    let tmdb_token = crate::commands::release_preferences::settings_path(&app, "tmdb.dpapi")
        .ok()
        .map(|(p, _)| crate::settings::dpapi_load_token(&p).trim().to_owned())
        .filter(|t| !t.is_empty() && t.len() <= 4096 && t.bytes().all(|b| b.is_ascii_alphanumeric() || b"-_.".contains(&b)));
    let clean_imdb = imdb_id
        .as_deref()
        .map(str::trim)
        .filter(|s| s.starts_with("tt") && s.len() >= 6 && s[2..].bytes().all(|b| b.is_ascii_digit()))
        .map(str::to_owned);

    let omdb_key = crate::commands::archive::load_stored_omdb_key(&app);
    tauri::async_runtime::spawn_blocking(move || {
        if movie {
            let primary = lookup_archive_film(&title, &file_year, clean_imdb.as_deref(), selected_id, tmdb_token.as_deref(), omdb_key.as_deref());
            if selected_id.is_none()
                && clean_imdb.is_none()
                && let Some(alt) = alt_title.as_deref()
                && (primary.is_err() || primary.as_ref().is_ok_and(|r| r.provider.is_none()))
            {
                let fallback = lookup_archive_film(alt, &file_year, None, None, tmdb_token.as_deref(), omdb_key.as_deref());
                if fallback.as_ref().is_ok_and(|r| r.provider.is_some() || !r.candidates.is_empty()) {
                    return fallback;
                }
            }
            return primary;
        }
        // 1. Explicit candidate chosen by the user
        if let (Some(src), Some(cid)) = (selected_source.as_deref(), selected_id) {
            return match src {
                "tvmaze" => fetch_tvmaze_by_id(cid, &title, tmdb_token.as_deref(), omdb_key.as_deref()),
                "tmdb" => {
                    let token = tmdb_token.as_deref().ok_or_else(|| invalid("TMDB anahtarı bulunamadı."))?;
                    fetch_tmdb_by_id(cid, token, &title)
                }
                _ => Err(invalid("Geçersiz yapım kaynağı.")),
            };
        }

        // 2. Exact IMDb ID lookup (TVmaze first, then TMDB fallback)
        if let Some(imdb) = clean_imdb {
            let url = format!("https://api.tvmaze.com/lookup/shows?imdb={}", url_encode_component(&imdb));
            if let Ok(resp) = https_get(&url, &["api.tvmaze.com"], &[], 8_000, 256 * 1024)
                && resp.status == 200
                && let Ok(val) = serde_json::from_slice::<serde_json::Value>(&resp.body)
                && let Some(sid) = val["id"].as_u64()
            {
                return fetch_tvmaze_by_id(sid, &title, tmdb_token.as_deref(), omdb_key.as_deref());
            }
            if let Some(token) = tmdb_token.as_deref()
                && let Ok(val) = tmdb_get_json(&format!("/find/{imdb}?external_source=imdb_id"), token)
                && let Some(tid) = val["tv_results"].as_array().and_then(|a| a.first()).and_then(|r| r["id"].as_u64())
            {
                return fetch_tmdb_by_id(tid, token, &title);
            }
            return Err(invalid("Girilen IMDb ID ile eşleşen yapım bulunamadı."));
        }

        if title.is_empty() {
            return Err(invalid("Dosya adından yapım adı çıkarılamadı."));
        }

        // 3. Stage 1 & 2: TMDB (preferred) + TVmaze candidate search (with cross-provider dedup & A.K.A. fallback)
        type TaggedCandidate = (YearLookupCandidateDto, Option<String>);
        let collect_candidates = |query_title: &str| -> (Vec<TaggedCandidate>, bool, bool) {
            let mut found: Vec<TaggedCandidate> = Vec::new();
            let mut tv_ok = false;
            let mut tmdb_ok = false;
            let mut seen_keys: std::collections::HashSet<(String, String)> = std::collections::HashSet::new();

            // Query TMDB first when available (verified origin_country, TR metadata, accurate classification)
            if let Some(token) = tmdb_token.as_deref()
                && let Ok(val) = tmdb_get_json(
                    &format!("/search/tv?query={}&language=tr-TR", url_encode_component(query_title)),
                    token,
                )
                && let Some(rows) = val["results"].as_array()
            {
                tmdb_ok = true;
                for row in rows.iter().take(8) {
                    let Some(tid) = row["id"].as_u64() else { continue };
                    let Some(name) = row["name"].as_str().or_else(|| row["original_name"].as_str()).map(str::trim).filter(|s| !s.is_empty()) else { continue };
                    let orig_name = row["original_name"].as_str().map(str::trim).filter(|s| !s.is_empty() && *s != name).map(str::to_owned);
                    let yr: String = row["first_air_date"].as_str().unwrap_or("").chars().take(4).collect();
                    let key = (name.to_lowercase(), yr.clone());
                    if seen_keys.contains(&key) {
                        continue;
                    }
                    seen_keys.insert(key);
                    let origin = row["origin_country"]
                        .as_array()
                        .and_then(|a| a.first())
                        .and_then(|v| v.as_str())
                        .unwrap_or("");
                    let poster_url = row["poster_path"]
                        .as_str()
                        .filter(|p| p.starts_with('/'))
                        .map(|p| format!("https://image.tmdb.org/t/p/w342{p}"));
                    found.push((
                        YearLookupCandidateDto {
                            source: "tmdb".into(),
                            id: tid,
                            title: name.to_owned(),
                            year: yr,
                            detail: if origin.is_empty() { "TMDB".into() } else { format!("{origin} · TMDB") },
                            poster_url,
                        },
                        orig_name,
                    ));
                }
            }

            let tv_url = format!("https://api.tvmaze.com/search/shows?q={}", url_encode_component(query_title));
            if let Ok(resp) = https_get(&tv_url, &["api.tvmaze.com"], &[], 8_000, 512 * 1024)
                && resp.status == 200
                && let Ok(arr) = serde_json::from_slice::<Vec<serde_json::Value>>(&resp.body)
            {
                tv_ok = true;
                for item in arr.into_iter().take(8) {
                    let show = &item["show"];
                    let Some(sid) = show["id"].as_u64() else { continue };
                    let Some(name) = show["name"].as_str().map(str::trim).filter(|s| !s.is_empty()) else { continue };
                    let yr: String = show["premiered"].as_str().unwrap_or("").chars().take(4).collect();
                    let key = (name.to_lowercase(), yr.clone());
                    if seen_keys.contains(&key) {
                        continue;
                    }
                    // Skip TVmaze duplicate when TMDB already returned the same show (e.g. localized vs English title, same year)
                    let duplicate_of_tmdb = found.iter().any(|(existing, existing_orig)| {
                        existing.source == "tmdb"
                            && is_same_cross_provider_candidate(
                                &existing.title,
                                existing_orig.as_deref(),
                                &existing.year,
                                name,
                                None,
                                &yr,
                            )
                    });
                    if duplicate_of_tmdb {
                        continue;
                    }
                    seen_keys.insert(key);
                    let country = show.pointer("/network/country/code")
                        .or_else(|| show.pointer("/webChannel/country/code"))
                        .and_then(|v| v.as_str())
                        .unwrap_or("");
                    let net = show.pointer("/network/name")
                        .or_else(|| show.pointer("/webChannel/name"))
                        .and_then(|v| v.as_str())
                        .unwrap_or("");
                    let detail = [country, net].into_iter().filter(|s| !s.is_empty()).collect::<Vec<_>>().join(" · ");
                    let poster_url = show
                        .pointer("/image/medium")
                        .or_else(|| show.pointer("/image/original"))
                        .and_then(|v| v.as_str())
                        .map(|s| s.replace("http://", "https://"))
                        .filter(|s| s.starts_with("https://static.tvmaze.com/"));
                    found.push((
                        YearLookupCandidateDto {
                            source: "tvmaze".into(),
                            id: sid,
                            title: name.to_owned(),
                            year: yr,
                            detail,
                            poster_url,
                        },
                        None,
                    ));
                }
            }
            (found, tv_ok, tmdb_ok)
        };

        let candidate_exact_matches = |(c, orig): &TaggedCandidate, q: &str| {
            same_production_title(&c.title, q)
                || orig.as_deref().is_some_and(|o| same_production_title(o, q))
        };
        let candidate_loosely_matches = |(c, orig): &TaggedCandidate, primary: &str, alt: Option<&str>| {
            let names = [Some(c.title.as_str()), orig.as_deref()];
            let queries = [Some(primary), alt];
            names.into_iter().flatten().any(|n| {
                queries.into_iter().flatten().any(|q| titles_refer_to_same_show(n, q))
            })
        };

        let (mut candidates, mut tvmaze_search_ok, mut tmdb_search_ok) = collect_candidates(&title);
        let mut active_title = title.clone();
        let primary_has_exact = candidates.iter().any(|c| candidate_exact_matches(c, &title));
        if (candidates.is_empty() || !primary_has_exact)
            && let Some(alt) = alt_title.as_deref()
        {
            let (alt_candidates, alt_tv_ok, alt_tmdb_ok) = collect_candidates(alt);
            if !alt_candidates.is_empty()
                && (candidates.is_empty() || alt_candidates.iter().any(|c| candidate_exact_matches(c, alt)))
            {
                candidates = alt_candidates;
                active_title = alt.to_owned();
                tvmaze_search_ok = tvmaze_search_ok || alt_tv_ok;
                tmdb_search_ok = tmdb_search_ok || alt_tmdb_ok;
            }
        }

        if candidates.is_empty() && !(automatic.unwrap_or(false) && tvmaze_search_ok && (tmdb_token.is_none() || tmdb_search_ok)) {
            return Err(invalid("Yapım bulunamadı. IMDb ID (tt...) ile deneyebilir veya yılı elle girebilirsiniz."));
        }

        // Sort exact title matches first, then TMDB over TVmaze, then newest year first
        candidates.sort_by(|a, b| {
            let a_exact = candidate_exact_matches(a, &active_title)
                || alt_title.as_deref().is_some_and(|alt| candidate_exact_matches(a, alt));
            let b_exact = candidate_exact_matches(b, &active_title)
                || alt_title.as_deref().is_some_and(|alt| candidate_exact_matches(b, alt));
            let a_tmdb = a.0.source == "tmdb";
            let b_tmdb = b.0.source == "tmdb";
            b_exact
                .cmp(&a_exact)
                .then_with(|| b_tmdb.cmp(&a_tmdb))
                .then_with(|| b.0.year.cmp(&a.0.year))
        });
        candidates.truncate(8);

        let exact_matches: Vec<&TaggedCandidate> = candidates
            .iter()
            .filter(|c| {
                candidate_exact_matches(c, &active_title)
                    || alt_title.as_deref().is_some_and(|alt| candidate_exact_matches(c, alt))
            })
            .collect();
        let single_auto: Option<&TaggedCandidate> = if automatic.unwrap_or(false) {
            let mut matching = candidates.iter().filter(|candidate| {
                (candidate_exact_matches(candidate, &active_title)
                    || alt_title.as_deref().is_some_and(|alt| candidate_exact_matches(candidate, alt)))
                    && (file_year.is_empty() || candidate.0.year == file_year)
            });
            let first = matching.next();
            if first.is_some() && matching.next().is_none() {
                first
            } else if first.is_none()
                && candidates.len() == 1
                && ((!file_year.is_empty() && candidates[0].0.year == file_year)
                    || ((file_year.is_empty() || candidates[0].0.year == file_year)
                        && candidate_loosely_matches(&candidates[0], &title, alt_title.as_deref())))
            {
                Some(&candidates[0])
            } else {
                None
            }
        } else if candidates.len() == 1 {
            Some(&candidates[0])
        } else if exact_matches.len() == 1 {
            Some(exact_matches[0])
        } else if !file_year.is_empty() {
            let by_year: Vec<&TaggedCandidate> = exact_matches
                .iter()
                .copied()
                .filter(|c| c.0.year == file_year)
                .collect();
            if by_year.len() == 1 { Some(by_year[0]) } else { None }
        } else {
            None
        };

        if let Some((chosen, chosen_orig)) = single_auto {
            let unique_year_match = candidates.len() == 1 && !file_year.is_empty() && chosen.year == file_year;
            let mark_identity = |result: &mut ArchiveSeriesYearsDto| {
                if !result.identity_matched
                    && (unique_year_match
                        || titles_refer_to_same_show(&result.matched_title, &title)
                        || alt_title.as_deref().is_some_and(|alt| titles_refer_to_same_show(&result.matched_title, alt))
                        || chosen_orig.as_deref().is_some_and(|orig| {
                            titles_refer_to_same_show(orig, &title)
                                || alt_title.as_deref().is_some_and(|alt| titles_refer_to_same_show(orig, alt))
                        }))
                {
                    result.identity_matched = true;
                }
            };
            return match chosen.source.as_str() {
                "tvmaze" => {
                    let mut result = fetch_tvmaze_by_id(chosen.id, &active_title, tmdb_token.as_deref(), omdb_key.as_deref())?;
                    if automatic.unwrap_or(false) && result.production_kind == Some("Dizi")
                        && let Some(token) = tmdb_token.as_deref()
                    {
                        let query = url_encode_component(&result.matched_title);
                        let path = format!("/search/tv?query={query}&first_air_date_year={}", result.series_first_year);
                        if let Ok(found) = tmdb_get_json(&path, token)
                            && let Some(rows) = found["results"].as_array()
                        {
                            let mut exact = rows.iter().filter(|row| {
                                ["name", "original_name"].iter().any(|field| row[*field].as_str()
                                    .is_some_and(|name| titles_refer_to_same_show(name, &result.matched_title)))
                                    && row["first_air_date"].as_str()
                                        .is_some_and(|date| !result.series_first_year.is_empty() && date.starts_with(&result.series_first_year))
                            });
                            if let Some(id) = exact.next().and_then(|row| row["id"].as_u64())
                                && exact.next().is_none()
                                && let Ok(show) = tmdb_get_json(&format!("/tv/{id}"), token)
                            {
                                let new_kind = classify_production(&show);
                                if new_kind != "Dizi" || result.classification_evidence.is_none() {
                                    result.production_kind = Some(new_kind);
                                    result.classification_evidence = classification_evidence(&show, "TMDB");
                                }
                            }
                        }
                    }
                    maybe_promote_miniseries_from_imdb(&mut result);
                    mark_identity(&mut result);
                    Ok(result)
                },
                "tmdb" => {
                    let token = tmdb_token.as_deref().ok_or_else(|| invalid("TMDB anahtarı bulunamadı."))?;
                    let mut result = fetch_tmdb_by_id(chosen.id, token, &active_title)?;
                    mark_identity(&mut result);
                    Ok(result)
                }
                _ => Err(invalid("Geçersiz yapım kaynağı.")),
            };
        }

        let candidates: Vec<YearLookupCandidateDto> = candidates.into_iter().map(|(c, _)| c).collect();

        // Multiple candidates with same/similar title -> ask user to pick!
        Ok(ArchiveSeriesYearsDto {
            matched_title: active_title,
            original_title: None,
            turkish_title: None,
            provider: None,
            provider_id: None,
            imdb_id: None,
            production_kind: None, classification_evidence: None, identity_matched: false,
            production_countries: Vec::new(),
            series_first_year: String::new(),
            series_last_year: String::new(),
            season_years: std::collections::HashMap::new(),
            candidates,
            poster_url: None,
            detail: String::new(),
            overview: String::new(),
        })
    })
    .await
    .map_err(|_| failure())?
}

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TmdbNamingMatch {
    id: u64,
    title: String,
    original_title: String,
    year: String,
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn search_naming_tmdb<R: Runtime>(
    app: tauri::AppHandle<R>,
    state: State<'_, DevelopmentRenameState>,
    id: String,
    source: String,
    series: bool,
) -> Result<Vec<TmdbNamingMatch>, AppError> {
    use crate::winhttp::{https_get, url_encode_component};

    let metadata = naming_lookup_metadata(&state, &id, &source, series)?;
    let title = metadata["title"].trim();
    if title.is_empty() { return Err(invalid("Dosya adından TMDB arama başlığı çıkarılamadı.")); }
    let (path, directories) = crate::commands::release_preferences::settings_path(&app, "tmdb.dpapi")?;
    let token = crate::settings::dpapi_load_token(&path);
    drop(directories);
    let token = token.trim().to_owned();
    if token.is_empty() {
        return Err(invalid("Ayarlar → Servis Anahtarları bölümüne TMDB anahtarını ekleyin."));
    }
    if token.len() > 4096 || !token.bytes().all(|byte| byte.is_ascii_alphanumeric() || b"-_.".contains(&byte)) {
        return Err(invalid("TMDB anahtarının biçimi geçersiz."));
    }
    let (kind, title_field, original_field, date_field, year_parameter) = if series {
        ("tv", "name", "original_name", "first_air_date", "first_air_date_year")
    } else {
        ("movie", "title", "original_title", "release_date", "year")
    };
    let mut url = format!("https://api.themoviedb.org/3/search/{kind}?language=tr-TR&include_adult=false&query={}", url_encode_component(title));
    if let Ok(year) = metadata["year"].parse::<u16>() {
        url.push_str(&format!("&{year_parameter}={year}"));
    }
    tauri::async_runtime::spawn_blocking(move || {
        let mut headers = vec![("Accept", "application/json")];
        let authorization = format!("Bearer {token}");
        if token.contains('.') {
            headers.push(("Authorization", authorization.as_str()));
        } else {
            url.push_str("&api_key=");
            url.push_str(&url_encode_component(&token));
        }
        let failure = || error(ErrorCode::ExternalTool, "TMDB sorgusu tamamlanamadı.", true);
        let response = https_get(&url, &["api.themoviedb.org"], &headers, 8_000, 512 * 1024)
            .map_err(|_| failure())?;
        match response.status {
            200 => {}
            401 | 403 => return Err(invalid("TMDB anahtarı reddedildi.")),
            _ => return Err(failure()),
        }
        let body: serde_json::Value = serde_json::from_slice(&response.body).map_err(|_| failure())?;
        let rows = body["results"].as_array().ok_or_else(failure)?;
        Ok(rows.iter().filter_map(|row| {
            Some(TmdbNamingMatch {
                id: row["id"].as_u64()?,
                title: row[title_field].as_str()?.trim().to_owned(),
                original_title: row[original_field].as_str().unwrap_or("").trim().to_owned(),
                year: row[date_field].as_str().and_then(|date| date.get(..4)).unwrap_or("").into(),
            })
        }).take(10).collect())
    }).await.map_err(|_| error(ErrorCode::ExternalTool, "TMDB sorgusu tamamlanamadı.", true))?
}

#[cfg(not(debug_assertions))]
fn collect_folder_videos(folder: &Path) -> Result<Vec<String>, AppError> {
    let inv = crate::archive::inventory(folder, &AtomicBool::new(false))
        .map_err(|_| invalid("Klasör veya arşiv taranamadı."))?;
    let is_video = |rel: &str| {
        Path::new(rel)
            .extension()
            .and_then(|e| e.to_str())
            .is_some_and(|e| matches!(
                e.to_ascii_lowercase().as_str(),
                "mkv" | "mp4" | "avi" | "mov" | "m4v" | "wmv" | "ts" | "webm" | "flv" | "mpg" | "mpeg"
            ))
    };
    let mut videos: Vec<String> = inv.entries.iter()
        .filter(|entry| is_video(&entry.relative))
        .map(|entry| entry.relative.clone())
        .collect();
    videos.sort();
    let mut files = if !videos.is_empty() {
        videos
    } else {
        let mut all: Vec<String> = inv.entries.into_iter().map(|entry| entry.relative).collect();
        all.sort();
        all
    };
    files.truncate(MAX_BATCH);
    if files.is_empty() {
        return Err(invalid("Klasör veya arşivde işlenebilir dosya bulunamadı."));
    }
    Ok(files)
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn prepare_selected_folder<R: Runtime>(
    app: tauri::AppHandle<R>,
    window: WebviewWindow<R>,
    state: State<'_, DevelopmentRenameState>,
    rar_state: State<'_, crate::commands::archive::ReleaseRarTools>,
    profile: DevelopmentProfile,
    automatic_kind: Option<bool>,
) -> Result<BatchRenamePreview, AppError> {
    let folder = crate::commands::folder_picker::pick_folder(window).await?;
    let rar_tools = crate::commands::archive::rar_tools(&rar_state).ok();
    let folder_scan = folder.clone();
    let app_clone = app.clone();
    let (relative_files, new_nested_archives) = tauri::async_runtime::spawn_blocking(move || {
        let (_, nested) = extract_nested_archives_videos_in_targets(&app_clone, &folder_scan, &[folder_scan.clone()], rar_tools.as_deref());
        let files = collect_folder_videos(&folder_scan)?;
        Ok::<_, AppError>((files, nested))
    })
        .await
        .map_err(|_| invalid("Seçilen klasör taranamadı."))??;
    let built = prepare_plan_with_options(folder, &state, relative_files, profile, true, None, None, automatic_kind.unwrap_or(false)).await?;
    attach_nested_archives(&state, &built.id, new_nested_archives);
    Ok(built)
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn replan_naming_profile(
    state: State<'_, DevelopmentRenameState>,
    id: String,
    profile: DevelopmentProfile,
    source_profiles: Option<std::collections::HashMap<String, super::CustomNamingProfile>>,
) -> Result<BatchRenamePreview, AppError> {
    let conflict = || error(ErrorCode::Conflict, "Plan değişti. Dosyaları yeniden seçin.", true);
    let (root, sources, archive_origin) = {
        let stored = state.prepared.lock().map_err(|_| conflict())?;
        let plan = stored.as_ref().filter(|plan| plan.id == id).ok_or_else(conflict)?;
        let sources = plan.items.iter().map(|item| item.rename.source.clone()).collect::<Vec<_>>();
        (plan.root.clone(), sources, plan.archive_origin.clone())
    };
    let automatic = source_profiles.is_some();
    let overrides = source_profiles.unwrap_or_default();
    if overrides.keys().any(|source| !sources.contains(source)) {
        return Err(invalid("Yapım türü seçilen dosya planda bulunmuyor."));
    }
    prepare_plan_with_profiles(root, &state, sources, profile, archive_origin, None, automatic, overrides, Some(id)).await
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn revise_naming_targets_batch(
    state: State<'_, DevelopmentRenameState>,
    id: String,
    revisions: Vec<PlannedMove>,
    archive_season: Option<bool>,
) -> Result<BatchRenamePreview, AppError> {
    let conflict = || error(ErrorCode::Conflict, "Plan değişti. Dosyaları yeniden seçin.", true);
    if revisions.is_empty() {
        return Err(invalid("Güncellenecek hedef bulunamadı."));
    }
    let (root, archive_origin, entries) = {
        let stored = state.prepared.lock().map_err(|_| conflict())?;
        let plan = stored.as_ref().filter(|plan| plan.id == id).ok_or_else(conflict)?;
        let rev_map: std::collections::HashMap<&str, &str> = revisions
            .iter()
            .map(|r| (r.source.as_str(), r.target.as_str()))
            .collect();
        let mut entries = Vec::with_capacity(plan.items.len());
        for item in &plan.items {
            if let Some(&new_name) = rev_map.get(item.rename.source.as_str()) {
                let old_target = Path::new(&item.rename.target);
                let target_path = windows_relative_path(new_name)
                    .map_err(|_| invalid("Geçerli bir hedef dosya adı girin."))?;
                if (!archive_season.unwrap_or(false) && target_path.components().count() != 1)
                    || !old_target.extension().and_then(|ext| ext.to_str()).unwrap_or_default()
                        .eq_ignore_ascii_case(target_path.extension().and_then(|ext| ext.to_str()).unwrap_or_default())
                {
                    return Err(invalid("Yalnızca dosya adını değiştirin ve uzantıyı koruyun."));
                }
                let dest_root = plan.archive_origin.as_deref().unwrap_or(&plan.root);
                let new_target = if archive_season.unwrap_or(false) {
                    let raw = target_path.to_string_lossy().replace('\\', "/");
                    strip_existing_root_prefix(dest_root, &raw)
                } else {
                    old_target.with_file_name(&target_path).to_string_lossy().replace('\\', "/")
                };
                entries.push(RenameEntry { source: item.rename.source.clone(), target: new_target });
            } else {
                entries.push(RenameEntry {
                    source: item.rename.source.clone(),
                    target: item.rename.target.clone(),
                });
            }
        }
        (plan.root.clone(), plan.archive_origin.clone(), entries)
    };
    let entries = tauri::async_runtime::spawn_blocking(move || {
        let dest_root = archive_origin.as_deref().unwrap_or(&root);
        let has_plan_issue = check_rename_plan(&root, &entries)
            .into_iter()
            .zip(entries.iter())
            .any(|(issues, entry)| {
                issues.iter().any(|issue| *issue != crate::naming::PlanIssue::TargetTooLong)
                    || dest_root.join(&entry.target).as_os_str().to_string_lossy().chars().count() > 1000
            });
        if has_plan_issue {
            return Err(error(ErrorCode::Conflict, "Hedeflerden biri kullanılamıyor veya çakışıyor.", false));
        }
        if let Some(origin) = archive_origin.as_deref() {
            for entry in &entries { check_archive_destination(origin, &entry.target, false)?; }
        }
        Ok(entries)
    }).await.map_err(|_| error(ErrorCode::Internal, "Hedef adları doğrulanamadı.", false))??;
    let timestamp = SystemTime::now().duration_since(UNIX_EPOCH)
        .map_err(|_| error(ErrorCode::Internal, "Sistem saati okunamadı.", false))?.as_nanos();
    let mut stored = state.prepared.lock().map_err(|_| conflict())?;
    let plan = stored.as_mut().filter(|plan| plan.id == id).ok_or_else(conflict)?;
    for (item, entry) in plan.items.iter_mut().zip(entries) {
        item.rename = entry;
    }
    renew_plan_id(plan, timestamp);
    Ok(batch_preview(plan))
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn revise_naming_target(
    state: State<'_, DevelopmentRenameState>,
    id: String,
    source: String,
    target: String,
) -> Result<BatchRenamePreview, AppError> {
    let conflict = || error(ErrorCode::Conflict, "Plan değişti. Dosyaları yeniden seçin.", true);
    let (root, entries) = {
        let stored = state.prepared.lock().map_err(|_| conflict())?;
        let plan = stored.as_ref().filter(|plan| plan.id == id).ok_or_else(conflict)?;
        let edited = plan.items.iter().position(|item| item.rename.source == source)
            .ok_or_else(|| invalid("Dosya bu planda bulunamadı."))?;
        let old_target = Path::new(&plan.items[edited].rename.target);
        let target_path = windows_relative_path(&target).map_err(|_| invalid("Geçerli bir hedef dosya adı girin."))?;
        if target_path.components().count() != 1
            || !old_target.extension().and_then(|ext| ext.to_str()).unwrap_or_default()
                .eq_ignore_ascii_case(target_path.extension().and_then(|ext| ext.to_str()).unwrap_or_default())
        {
            return Err(invalid("Yalnızca dosya adını değiştirin ve uzantıyı koruyun."));
        }
        let new_target = old_target.with_file_name(&target_path).to_string_lossy().into_owned();
        let entries = plan.items.iter().enumerate().map(|(index, item)| RenameEntry {
            source: item.rename.source.clone(),
            target: if index == edited { new_target.clone() } else { item.rename.target.clone() },
        }).collect::<Vec<_>>();
        (plan.root.clone(), entries)
    };

    let entries = tauri::async_runtime::spawn_blocking(move || {
        if check_rename_plan(&root, &entries).iter().any(|issues| !issues.is_empty()) {
            return Err(error(ErrorCode::Conflict, "Hedef kullanılamıyor veya başka bir dosyayla çakışıyor.", false));
        }
        Ok(entries)
    }).await.map_err(|_| error(ErrorCode::Internal, "Hedef adı doğrulanamadı.", false))??;
    let timestamp = SystemTime::now().duration_since(UNIX_EPOCH)
        .map_err(|_| error(ErrorCode::Internal, "Sistem saati okunamadı.", false))?.as_nanos();
    let mut stored = state.prepared.lock().map_err(|_| conflict())?;
    let plan = stored.as_mut().filter(|plan| plan.id == id).ok_or_else(conflict)?;
    for (item, entry) in plan.items.iter_mut().zip(entries) {
        item.rename = entry;
    }
    renew_plan_id(plan, timestamp);
    Ok(batch_preview(plan))
}

fn renew_plan_id(plan: &mut PreparedRename, timestamp: u128) {
    for (index, item) in plan.items.iter_mut().enumerate() {
        let sequence = NEXT_PLAN.fetch_add(1, Ordering::Relaxed);
        let journal_id = format!("{}-{timestamp}-{sequence}", std::process::id());
        if index == 0 { plan.id = journal_id.clone(); }
        item.journal = format!("{MOVE_PREFIX}{journal_id}{LOG_SUFFIX}");
        item.rollback_journal = format!(".mediasist-rollback-{journal_id}{LOG_SUFFIX}");
    }
}

fn batch_preview(plan: &PreparedRename) -> BatchRenamePreview {
    BatchRenamePreview {
        schema_version: 1,
        id: plan.id.clone(),
        moves: plan.items.iter().map(|item| PlannedMove {
            source: item.rename.source.clone(), target: item.rename.target.clone(),
        }).collect(),
    }
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn add_naming_sidecars(
    state: State<'_, DevelopmentRenameState>,
    id: String,
) -> Result<BatchRenamePreview, AppError> {
    let stale = || invalid("Plan değişti. Dosyaları yeniden seçin.");
    let (root, entries) = {
        let stored = state.prepared.lock().map_err(|_| stale())?;
        let plan = stored.as_ref().filter(|plan| plan.id == id).ok_or_else(stale)?;
        (plan.root.clone(), plan.items.iter().map(|item| RenameEntry {
            source: item.rename.source.clone(), target: item.rename.target.clone(),
        }).collect::<Vec<_>>())
    };
    let additions = tauri::async_runtime::spawn_blocking(move || {
        let mut entries = entries;
        let mut known: HashSet<_> = entries.iter().map(|entry| entry.source.to_uppercase()).collect();
        let mut additions = Vec::new();
        for entry in &entries {
            let source = Path::new(&entry.source);
            if !source.extension().and_then(|part| part.to_str()).is_some_and(|ext|
                matches!(ext.to_ascii_lowercase().as_str(), "mkv" | "mp4" | "avi" | "mov" | "webm" | "m4v")) {
                continue;
            }
            for extension in ["srt", "tr.srt", "tur.srt", "en.srt", "eng.srt"] {
                let relative = source.with_extension(extension).to_string_lossy().replace('\\', "/");
                if known.contains(&relative.to_uppercase()) { continue; }
                let mut file = match open_existing_file(&root, &relative) {
                    Ok(file) => file,
                    Err(ExistingPathError::Io { source, .. }) if source.kind() == io::ErrorKind::NotFound => continue,
                    Err(_) => return Err(invalid("Eş altyazı güvenli biçimde açılamadı.")),
                };
                let expected = file.fast_fingerprint(&AtomicBool::new(false))
                    .map_err(|_| invalid("Eş altyazı doğrulanamadı."))?;
                known.insert(relative.to_uppercase());
                let target = Path::new(&entry.target).with_extension(extension).to_string_lossy().replace('\\', "/");
                additions.push(BatchItem { rename: RenameEntry { source: relative, target },
                    expected, journal: String::new(), rollback_journal: String::new() });
            }
        }
        if additions.is_empty() { return Err(invalid("Aynı adlı yeni SRT bulunamadı.")); }
        if entries.len() + additions.len() > MAX_BATCH { return Err(invalid("Eş altyazılarla birlikte plan sınırı aşıldı.")); }
        entries.extend(additions.iter().map(|item| RenameEntry { source: item.rename.source.clone(), target: item.rename.target.clone() }));
        if check_rename_plan(&root, &entries).iter().any(|issues| !issues.is_empty()) {
            return Err(error(ErrorCode::Conflict, "Eş altyazı hedefi başka bir dosyayla çakışıyor.", true));
        }
        Ok(additions)
    }).await.map_err(|_| invalid("Eş altyazılar taranamadı."))??;
    let timestamp = SystemTime::now().duration_since(UNIX_EPOCH)
        .map_err(|_| invalid("Sistem saati okunamadı."))?.as_nanos();
    let mut stored = state.prepared.lock().map_err(|_| stale())?;
    let plan = stored.as_mut().filter(|plan| plan.id == id).ok_or_else(stale)?;
    plan.items.extend(additions);
    renew_plan_id(plan, timestamp);
    Ok(batch_preview(plan))
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub fn retain_naming_plan_sources(
    state: State<'_, DevelopmentRenameState>,
    id: String,
    sources: Vec<String>,
) -> Result<BatchRenamePreview, AppError> {
    let count = sources.len();
    let sources = sources.into_iter().collect::<HashSet<_>>();
    if count == 0 || count > MAX_BATCH || sources.len() != count {
        return Err(invalid("En az bir geçerli dosya seçin."));
    }
    let timestamp = SystemTime::now().duration_since(UNIX_EPOCH)
        .map_err(|_| error(ErrorCode::Internal, "Sistem saati okunamadı.", false))?.as_nanos();
    let conflict = || error(ErrorCode::Conflict, "Plan değişti. Dosyaları yeniden seçin.", true);
    let mut stored = state.prepared.lock().map_err(|_| conflict())?;
    let plan = stored.as_mut().filter(|plan| plan.id == id).ok_or_else(conflict)?;
    if plan.items.iter().filter(|item| sources.contains(&item.rename.source)).count() != count {
        return Err(invalid("Seçilen dosyalardan biri planda yok."));
    }
    plan.items.retain(|item| sources.contains(&item.rename.source));
    renew_plan_id(plan, timestamp);
    Ok(batch_preview(plan))
}

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct NamingMediaInfo {
    source: String,
    episode_from_provider: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    episode_language: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    provider_show: Option<NamingProviderShow>,
    filename: std::collections::BTreeMap<String, String>,
    video: Option<String>,
    dimensions: Option<String>,
    audio: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    internal_title: Option<String>,
    probe_status: &'static str,
}

#[cfg(not(debug_assertions))]
#[derive(serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct MatchedShowInspectInput {
    pub provider: String,
    pub id: u64,
    pub source: String,
    pub episode_language: Option<String>,
}

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
struct NamingProviderShow {
    id: u64,
    title: String,
    premiered: String,
}

#[cfg(not(debug_assertions))]
fn strip_part_number_suffix(name: &str) -> Option<&str> {
    let trimmed = name.trim();
    let without_close = trimmed.strip_suffix(')')?;
    let open = without_close.rfind('(')?;
    let inside = &without_close[open + 1..];
    if inside.is_empty() || !inside.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    let base = without_close[..open].trim_end();
    (!base.is_empty()).then_some(base)
}

fn preserve_episode_apostrophes(existing: &str, provider: &str) -> String {
    let existing = existing.trim();
    let provider = provider.trim();
    if existing.is_empty() || provider.is_empty() {
        return provider.to_owned();
    }
    let count_apos = |s: &str| s.chars().filter(|c| matches!(c, '\'' | '\u{2019}')).count();
    let key = |s: &str| {
        s.chars()
            .filter(|c| !matches!(c, '\'' | '\u{2019}'))
            .flat_map(|c| c.to_lowercase())
            .collect::<String>()
    };
    if count_apos(existing) > count_apos(provider) && key(existing) == key(provider) {
        existing.replace('\u{2019}', "'")
    } else {
        provider.to_owned()
    }
}

#[cfg(not(debug_assertions))]
fn find_naming_episode(
    episodes: &serde_json::Value, season_field: &str, number_field: &str, season: u64, number: u64,
) -> Option<String> {
    let list = episodes.as_array()?;
    let raw = list.iter()
        .find(|episode| episode[season_field].as_u64() == Some(season)
            && episode[number_field].as_u64() == Some(number))?["name"]
        .as_str().map(str::trim).filter(|name| !name.is_empty())?;
    if let Some(base) = strip_part_number_suffix(raw) {
        let base_lower = base.to_lowercase();
        let shares_base_in_season = list.iter()
            .filter(|ep| ep[season_field].as_u64() == Some(season))
            .filter_map(|ep| {
                let other = ep["name"].as_str()?.trim();
                let other_base = strip_part_number_suffix(other).unwrap_or(other);
                (other_base.to_lowercase() == base_lower).then_some(())
            })
            .count() > 1;
        if !shares_base_in_season {
            return Some(base.to_owned());
        }
    }
    Some(raw.to_owned())
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn inspect_naming_plan<R: Runtime>(
    app: tauri::AppHandle<R>,
    state: State<'_, DevelopmentRenameState>,
    id: String,
    series: bool,
    matched_provider: Option<String>,
    matched_id: Option<u64>,
    matched_source: Option<String>,
    selected_sources: Option<Vec<String>>,
    episode_language: Option<String>,
    matched_shows: Option<Vec<MatchedShowInspectInput>>,
) -> Result<Vec<NamingMediaInfo>, AppError> {
    use crate::{
        archive::providers::{ArchiveLookup, native_cached_lookup},
        media::inspection::inspect_ffprobe,
        naming::{NamingKind, filename_metadata},
        video_preview::discover_verified_tool_folder,
    };

    let (root, sources) = {
        let prepared = state.prepared.lock()
            .map_err(|_| invalid("Taşıma planı okunamadı."))?;
        let plan = prepared.as_ref().filter(|plan| plan.id == id)
            .ok_or_else(|| invalid("Plan artık geçerli değil. Dosyaları yeniden seçin."))?;
        let selection = selected_sources.map(|sources| sources.into_iter().collect::<HashSet<_>>());
        let sources = plan.items.iter()
            .filter(|item| selection.as_ref().is_none_or(|selected| selected.contains(&item.rename.source)))
            .map(|item| (item.rename.source.clone(), item.expected))
            .collect::<Vec<_>>();
        (plan.root.clone(), sources)
    };
    let mut show_matches: std::collections::HashMap<String, (String, u64, Option<String>)> = std::collections::HashMap::new();
    let mut register_match = |provider: String, id: u64, reference: String, ep_lang: Option<String>| {
        if !(1..=i32::MAX as u64).contains(&id) {
            return;
        }
        let Some(ref_title) = filename_metadata(Path::new(&reference), NamingKind::Dizi)
            .ok()
            .and_then(|metadata| metadata.get("title").map(|title| title.trim().to_lowercase()))
            .filter(|title| !title.is_empty())
        else {
            return;
        };
        let has_matching_source = sources.iter().any(|(source, _)| {
            source == &reference
                || Path::new(source).file_name() == Path::new(&reference).file_name()
                || filename_metadata(Path::new(source), NamingKind::Dizi)
                    .ok()
                    .and_then(|m| m.get("title").map(|t| t.trim().to_lowercase()))
                    .as_deref()
                    == Some(ref_title.as_str())
        });
        if has_matching_source {
            show_matches.entry(ref_title).or_insert((provider, id, ep_lang));
        }
    };
    if let Some(items) = matched_shows {
        for item in items {
            register_match(item.provider, item.id, item.source, item.episode_language);
        }
    }
    if let (Some(provider), Some(id), Some(reference)) = (matched_provider, matched_id, matched_source) {
        register_match(provider, id, reference, episode_language);
    }
    let needs_tmdb = show_matches.values().any(|(provider, _, _)| provider == "tmdb");
    let tmdb_token = if needs_tmdb {
        crate::commands::release_preferences::settings_path(&app, "tmdb.dpapi").ok()
            .map(|(path, _)| crate::settings::dpapi_load_token(&path))
            .filter(|token| !token.trim().is_empty())
    } else {
        None
    };
    let settings = crate::commands::release_preferences::settings_path(&app, "arsiv_analiz.json")
        .ok()
        .and_then(|(cache, _)| cache.parent().map(Path::to_path_buf));
    let now = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs_f64()).unwrap_or(0.0);

    tauri::async_runtime::spawn_blocking(move || {
        let folder = discover_verified_tool_folder("ffmpeg", None).or_else(|| {
            let mut candidates = vec![PathBuf::from(r"C:\Program Files\ffmpeg\bin")];
            if let Some(path_var) = std::env::var_os("PATH") {
                candidates.extend(std::env::split_paths(&path_var));
            }
            candidates.into_iter().find(|dir| dir.join("ffprobe.exe").is_file())
        });
        let cancel = AtomicBool::new(false);
        let mut tvmaze_episodes_by_id: std::collections::HashMap<u64, Option<serde_json::Value>> = std::collections::HashMap::new();
        let mut tmdb_orig_lang_by_id: std::collections::HashMap<u64, Option<String>> = std::collections::HashMap::new();
        let mut tmdb_seasons: std::collections::HashMap<(u64, u64, String), Option<serde_json::Value>> = std::collections::HashMap::new();
        let mut automatic_shows = std::collections::HashMap::new();
        sources.into_iter().map(|(source, expected)| {
            let mut opened = open_existing_file(&root, &source)
                .map_err(|_| invalid("Kaynak dosya açılamadı."))?;
            if opened.fast_fingerprint(&cancel).ok() != Some(expected) {
                return Err(error(ErrorCode::Conflict, "Kaynak dosya değişti. Yeni bir plan hazırlayın.", false));
            }
            let kind = if series { NamingKind::Dizi } else { NamingKind::Film };
            let mut filename = filename_metadata(Path::new(&source), kind).unwrap_or_default();
            let mut episode_from_provider = false;
            let mut resolved_ep_lang: Option<String> = None;
            let mut provider_show = None;
            if series {
                let title = filename.get("title").map(|s| s.trim()).unwrap_or("");
                let year = filename.get("year").map(|s| s.trim()).unwrap_or("");
                let season = filename.get("season").and_then(|s| s.parse::<u64>().ok());
                let episode = filename.get("number").and_then(|s| s.parse::<u64>().ok());
                if !title.is_empty() && let Some((season, episode)) = season.zip(episode) {
                    let episode_name = if let Some((provider, show_id, req_lang)) = show_matches.get(&title.to_lowercase()) {
                        if provider == "tvmaze" {
                            let episodes = tvmaze_episodes_by_id.entry(*show_id).or_insert_with(|| {
                                let url = format!("https://api.tvmaze.com/shows/{show_id}/episodes");
                                let response = crate::winhttp::https_get(&url, &["api.tvmaze.com"], &[], 8_000, 4 * 1024 * 1024).ok()?;
                                (response.status == 200).then(|| serde_json::from_slice::<serde_json::Value>(&response.body).ok()).flatten()
                            });
                            let found = episodes.as_ref().and_then(|ep| find_naming_episode(ep, "season", "number", season, episode));
                            if found.is_some() {
                                resolved_ep_lang = Some("EN".to_owned());
                            }
                            found
                        } else if provider == "tmdb" && let Some(token) = tmdb_token.as_deref() {
                            let lang_query: Option<String> = match req_lang.as_deref().map(str::trim) {
                                Some("original") => tmdb_orig_lang_by_id.entry(*show_id).or_insert_with(|| {
                                    tmdb_get_json(&format!("/tv/{show_id}"), token.trim())
                                        .ok()
                                        .and_then(|show| show["original_language"].as_str().map(str::trim).filter(|s| !s.is_empty()).map(str::to_owned))
                                }).clone(),
                                Some("tr-TR") => Some("tr-TR".to_owned()),
                                _ => None,
                            };
                            let lang_key = lang_query.clone().unwrap_or_default();
                            let localized = tmdb_seasons.entry((*show_id, season, lang_key)).or_insert_with(|| {
                                let path = match lang_query.as_deref() {
                                    Some(lang) => format!("/tv/{show_id}/season/{season}?language={lang}"),
                                    None => format!("/tv/{show_id}/season/{season}"),
                                };
                                tmdb_get_json(&path, token.trim()).ok()
                            });
                            let found = localized.as_ref().and_then(|value| find_naming_episode(
                                &value["episodes"], "season_number", "episode_number", season, episode,
                            ));
                            if found.is_some() {
                                let badge = lang_query
                                    .as_deref()
                                    .and_then(|l| l.split(['-', '_']).next())
                                    .filter(|s| !s.is_empty())
                                    .unwrap_or("EN")
                                    .to_ascii_uppercase();
                                resolved_ep_lang = Some(badge);
                                found
                            } else if lang_query.is_some() {
                                let fallback = tmdb_seasons.entry((*show_id, season, String::new())).or_insert_with(|| {
                                    tmdb_get_json(&format!("/tv/{show_id}/season/{season}"), token.trim()).ok()
                                });
                                let fb = fallback.as_ref().and_then(|value| find_naming_episode(
                                    &value["episodes"], "season_number", "episode_number", season, episode,
                                ));
                                if fb.is_some() {
                                    resolved_ep_lang = Some("EN".to_owned());
                                }
                                fb
                            } else {
                                None
                            }
                        } else {
                            None
                        }
                    } else {
                        settings.as_deref().and_then(|settings_dir| {
                            let key = format!("naming-v1:series:{}:{year}", title.to_lowercase());
                            let show = automatic_shows.entry(key.clone()).or_insert_with(|| {
                                let lookup = |force_refresh| native_cached_lookup(settings_dir, ArchiveLookup {
                                    key: &key, title, year, series: true, omdb_key: None, now, force_refresh,
                                }, &cancel).ok();
                                let previous = lookup(false)?;
                                let updated = if previous.tvmaze["match_status"] == "Eşleşme gerekli" {
                                    lookup(true).unwrap_or(previous)
                                } else {
                                    previous
                                };
                                (updated.tvmaze["match_status"] == "Eşleşti").then_some(updated.tvmaze)
                            });
                            let show = show.as_ref()?;
                            let name = find_naming_episode(&show["episodes"], "season", "number", season, episode)?;
                            if let Some(id) = show["show_id"].as_u64()
                                && let Some(title) = show["matched_title"].as_str()
                                && let Some(premiered) = show["premiered"].as_str()
                            {
                                provider_show = Some(NamingProviderShow { id, title: title.into(), premiered: premiered.into() });
                            }
                            resolved_ep_lang = Some("EN".to_owned());
                            Some(name)
                        })
                    };
                    if let Some(name) = episode_name {
                        let existing_ep = filename.get("episode_title").map(String::as_str).unwrap_or("");
                        let chosen = preserve_episode_apostrophes(existing_ep, &name);
                        filename.insert("episode_title".into(), crate::naming::title_case_production_title(&chosen));
                        episode_from_provider = true;
                    }
                }
            }
            let report = folder.as_deref()
                .map(|folder| inspect_ffprobe(folder, &root, &source, &cancel));
            let mut result = NamingMediaInfo {
                source, filename, episode_from_provider, episode_language: resolved_ep_lang, provider_show, video: None, dimensions: None, audio: None, internal_title: None,
                probe_status: "FFprobe bulunamadı",
            };
            match report {
                Some(Ok(report)) => {
                    result.probe_status = "Dosyadan okundu";
                    result.internal_title = report.raw.get("format")
                        .and_then(|format| format.get("tags"))
                        .and_then(|tags| tags.get("title").or_else(|| tags.get("TITLE")))
                        .and_then(|value| value.as_str())
                        .map(str::trim)
                        .filter(|value| !value.is_empty())
                        .map(str::to_owned);
                    let bit_depth = detect_video_bit_depth(&report.raw);
                    if let Some(bit) = bit_depth.as_ref() {
                        result.filename.insert("bit".into(), bit.clone());
                    }
                    let base_video = report.tracks.iter().find(|track| track.kind == "video")
                        .and_then(|track| track.codec.clone());
                    result.video = match (base_video, bit_depth) {
                        (Some(v), Some(b)) => Some(format!("{v} · {b}")),
                        (Some(v), None) => Some(v),
                        (None, Some(b)) => Some(b),
                        (None, None) => None,
                    };
                    result.audio = report.tracks.iter().find(|track| track.kind == "audio")
                        .and_then(|track| track.codec.clone());
                    result.dimensions = report.raw.get("streams").and_then(|streams| streams.as_array())
                        .and_then(|streams| streams.iter().find(|stream| stream["codec_type"] == "video"))
                        .and_then(|stream| Some(format!("{} × {}", stream.get("width")?.as_u64()?, stream.get("height")?.as_u64()?)));
                }
                Some(Err(_)) => result.probe_status = "Teknik bilgiler okunamadı",
                None => {}
            }
            Ok(result)
        }).collect()
    }).await.map_err(|_| error(ErrorCode::Internal, "Dosya incelemesi tamamlanamadı.", false))?
}

fn read_backup_and_log_preferences<R: Runtime>(app: &tauri::AppHandle<R>) -> (bool, bool, bool, bool) {
    let Ok(dir) = app.path().app_local_data_dir() else {
        return (false, false, true, false);
    };
    let path = dir.join("Ayarlar").join("uygulama.json");
    if !path.is_file() {
        return (false, false, true, false);
    }
    let prefs = crate::settings::load_preferences(&path);
    (
        prefs.mkv_backup,
        prefs.mkv_log,
        prefs.delete_source_archives,
        prefs.archive_cleanup_mode == "recycle",
    )
}

#[tauri::command]
pub async fn apply_development_rename<R: Runtime>(
    app: tauri::AppHandle<R>,
    state: State<'_, DevelopmentRenameState>,
    id: String,
    sync_internal_title: Option<bool>,
) -> Result<AppliedRename, AppError> {
    let (keep_backup, keep_log, delete_source_archives, recycle_source_archives) = read_backup_and_log_preferences(&app);
    let app_emit = app.clone();
    let emit: Option<std::sync::Arc<dyn Fn(String) + Send + Sync>> = Some(std::sync::Arc::new(move |msg: String| {
        let _ = app_emit.emit("mediasist-naming-progress", msg);
    }));
    let (plan, warnings, _) = apply_plan(&state, id, true, sync_internal_title.unwrap_or(false), keep_backup, keep_log, delete_source_archives, recycle_source_archives, archive_history_root(&app), emit, None).await?;
    Ok(AppliedRename {
        schema_version: 1,
        id: plan.id,
        target: plan.items.into_iter().next().expect("single move").rename.target,
        warnings,
    })
}

#[derive(serde::Serialize)]
pub struct AppliedBatch {
    count: usize,
    warnings: Vec<String>,
    remaining: Option<BatchRenamePreview>,
}

#[tauri::command]
pub async fn apply_development_batch<R: Runtime>(
    app: tauri::AppHandle<R>,
    state: State<'_, DevelopmentRenameState>,
    id: String,
    sync_internal_title: Option<bool>,
    sources: Option<Vec<String>>,
) -> Result<AppliedBatch, AppError> {
    let (keep_backup, keep_log, delete_source_archives, recycle_source_archives) = read_backup_and_log_preferences(&app);
    let app_emit = app.clone();
    let emit: Option<std::sync::Arc<dyn Fn(String) + Send + Sync>> = Some(std::sync::Arc::new(move |msg: String| {
        let _ = app_emit.emit("mediasist-naming-progress", msg);
    }));
    let (plan, warnings, remaining) = apply_plan(&state, id, false, sync_internal_title.unwrap_or(false), keep_backup, keep_log, delete_source_archives, recycle_source_archives, archive_history_root(&app), emit, sources).await?;
    Ok(AppliedBatch { count: plan.items.len(), warnings, remaining })
}

fn discover_mkvtoolnix_dir() -> Option<PathBuf> {
    crate::video_preview::discover_verified_tool_folder("mkvtoolnix", None)
}

#[cfg(windows)]
fn hide_windows_journal_file(path: &Path) {
    use std::os::windows::ffi::OsStrExt;
    const FILE_ATTRIBUTE_HIDDEN: u32 = 0x2;
    unsafe extern "system" {
        fn GetFileAttributesW(lpFileName: *const u16) -> u32;
        fn SetFileAttributesW(lpFileName: *const u16, dwFileAttributes: u32) -> i32;
    }
    let wide: Vec<u16> = path.as_os_str().encode_wide().chain(std::iter::once(0)).collect();
    unsafe {
        let attrs = GetFileAttributesW(wide.as_ptr());
        if attrs != u32::MAX {
            let _ = SetFileAttributesW(wide.as_ptr(), attrs | FILE_ATTRIBUTE_HIDDEN);
        }
    }
}

fn cleanup_empty_source_dirs(root: &Path, moved: &[BatchItem]) {
    let mut dirs: Vec<PathBuf> = moved
        .iter()
        .filter_map(|item| Path::new(&item.rename.source).parent())
        .filter(|rel| !rel.as_os_str().is_empty())
        .map(|rel| root.join(rel))
        .collect();
    dirs.sort_by(|a, b| b.components().count().cmp(&a.components().count()));
    dirs.dedup();
    for mut dir in dirs {
        while dir != root && dir.starts_with(root) {
            if fs::remove_dir(&dir).is_err() {
                break;
            }
            match dir.parent() {
                Some(parent) => dir = parent.to_path_buf(),
                None => break,
            }
        }
    }
}

async fn apply_plan(
    state: &DevelopmentRenameState,
    id: String,
    single: bool,
    sync_title: bool,
    keep_backup: bool,
    keep_log: bool,
    delete_source_archives: bool,
    recycle_source_archives: bool,
    archive_history: Option<PathBuf>,
    progress: Option<std::sync::Arc<dyn Fn(String) + Send + Sync>>,
    sources: Option<Vec<String>>,
) -> Result<(PreparedRename, Vec<String>, Option<BatchRenamePreview>), AppError> {
    let mut plan = {
        let mut stored = state.prepared.lock()
            .map_err(|_| error(ErrorCode::Internal, "Taşıma planı okunamadı.", false))?;
        if stored.as_ref().is_none_or(|plan| plan.id != id || (plan.items.len() == 1) != single) {
            return Err(error(ErrorCode::Conflict, "Taşıma planını yeniden hazırlayın.", true));
        }
        if let Some(names) = &sources {
            let selected: HashSet<_> = names.iter().collect();
            let current = stored.as_ref().expect("matching plan");
            if names.is_empty() || current.items.iter().filter(|item| selected.contains(&item.rename.source)).count() != names.len() {
                return Err(invalid("Seçilen dosyalar planda bulunamadı."));
            }
        }
        stored.take().expect("matching plan")
    };
    let mut remaining = None;
    if let Some(names) = sources {
        let selected: HashSet<_> = names.into_iter().collect();
        let (chosen, rest): (Vec<_>, Vec<_>) = plan.items.into_iter()
            .partition(|item| selected.contains(&item.rename.source));
        plan.items = chosen;
        if !rest.is_empty() {
            let mut next = PreparedRename {
                id: String::new(), root: plan.root.clone(), archive_origin: plan.archive_origin.clone(),
                items: rest, nested_archives: plan.nested_archives.clone(),
            };
            renew_plan_id(&mut next, SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_nanos());
            remaining = Some(next);
        }
    }
    let (plan, output_root, warnings) = tauri::async_runtime::spawn_blocking(move || {
        let cancel = AtomicBool::new(false);
        if let Some(origin) = &plan.archive_origin {
            for item in &plan.items {
                check_archive_destination(origin, &item.rename.target, true)?;
            }
        }
        let moving_items: Vec<BatchItem> = plan
            .items
            .iter()
            .filter(|item| {
                windows_relative_path(&item.rename.source).ok()
                    != windows_relative_path(&item.rename.target).ok()
            })
            .map(|item| BatchItem {
                rename: RenameEntry {
                    source: item.rename.source.clone(),
                    target: item.rename.target.clone(),
                },
                expected: item.expected,
                journal: item.journal.clone(),
                rollback_journal: item.rollback_journal.clone(),
            })
            .collect();
        if !moving_items.is_empty() {
            execute_batch(&plan.root, &moving_items, &cancel)
                .map_err(|cause| match cause {
                    BatchError::Apply { rollback_failures, .. } if !rollback_failures.is_empty() =>
                        error(ErrorCode::Io, "Taşıma tamamlanamadı. İşlem günlüğünü inceleyin.", false),
                    BatchError::InvalidPlan(_) | BatchError::Verification { .. } |
                    BatchError::DuplicatePath(_) =>
                        error(ErrorCode::Conflict, "Kaynak veya hedef değişti. Taşıma uygulanmadı.", true),
                    _ => error(ErrorCode::Io, "Taşıma tamamlanamadı.", false),
                })?;
        }
        let mut warnings = Vec::new();
        if sync_title {
            let tool = discover_mkvtoolnix_dir();
            let mkv_total = plan.items.iter().filter(|it| {
                plan.root.join(&it.rename.target).extension().and_then(|e| e.to_str())
                    .is_some_and(|e| e.eq_ignore_ascii_case("mkv"))
            }).count();
            let mut mkv_idx = 0usize;
            for item in &plan.items {
                let destination = plan.root.join(&item.rename.target);
                if !destination.extension().and_then(|ext| ext.to_str())
                    .is_some_and(|ext| ext.eq_ignore_ascii_case("mkv")) { continue; }
                mkv_idx += 1;
                if let Some(ref emit) = progress {
                    emit(format!("MKV iç başlığı eşitleniyor ({mkv_idx}/{mkv_total})…"));
                }
                let result = tool.as_ref().zip(destination.parent()).zip(destination.file_name().and_then(|name| name.to_str()))
                    .and_then(|((dir, parent), name)| crate::media::metadata::sync_internal_title_with_backup(
                        dir, parent, name, keep_backup, &cancel,
                    ).ok());
                let Some(result) = result else {
                    warnings.push(format!("MKV iç başlığı eşitlenemedi: {}", item.rename.target));
                    continue;
                };
                if result.unchanged {
                    continue;
                }
                let backup_rel = if result.backup.is_empty() {
                    String::new()
                } else {
                    Path::new(&item.rename.target).parent().unwrap_or(Path::new(""))
                        .join(&result.backup)
                        .to_string_lossy()
                        .into_owned()
                };
                let changed_name = windows_relative_path(&item.rename.source).ok()
                    != windows_relative_path(&item.rename.target).ok();
                let recorded = !changed_name || plan.archive_origin.is_some() ||
                    result.fingerprint.is_some_and(|replacement| {
                        crate::file_safety::journal::update_after_metadata(
                            &plan.root, &item.journal, &backup_rel, &replacement, &cancel,
                        ).is_ok()
                    });
                if !recorded {
                    warnings.push(format!("MKV iç başlığı değişti, geri alma kaydı güncellenemedi: {}", item.rename.target));
                } else if !keep_backup && !backup_rel.is_empty() {
                    let _ = fs::remove_file(plan.root.join(&backup_rel));
                }
            }
        }
        if !moving_items.is_empty() {
            cleanup_empty_source_dirs(&plan.root, &moving_items);
            if !keep_log {
                #[cfg(windows)]
                for item in &moving_items {
                    hide_windows_journal_file(&plan.root.join(&item.journal));
                }
            }
        }
        let output_root = if let Some(origin) = plan.archive_origin.as_ref() {
            use crate::file_safety::transfer::{Transfer, move_verified, undo_transfer};
            let mut committed: Vec<(&str, String, String)> = Vec::new();
            let history = archive_history.as_deref().ok_or_else(|| invalid("Arşiv geçmişi klasörü bulunamadı."))?;
            let total = plan.items.len();
            for (idx, item) in plan.items.iter().enumerate() {
                let name = &item.rename.target;
                if let Some(ref emit) = progress {
                    emit(format!("Dosyalar hedefe taşınıyor ({}/{total})…", idx + 1));
                }
                let id = item.journal.trim_start_matches(MOVE_PREFIX).trim_end_matches(LOG_SUFFIX);
                let record = ArchiveHistory { staging: plan.root.clone(), destination: origin.clone(), name: name.clone() };
                let journal = format!("{ARCHIVE_TRANSFER_PREFIX}{id}{LOG_SUFFIX}");
                let undo = format!("{ARCHIVE_UNDO_PREFIX}{id}{LOG_SUFFIX}");
                let src_abs = crate::file_safety::win_long_path(&plan.root.join(name));
                let dst_abs = crate::file_safety::win_long_path(&origin.join(name));
                // Fast path: atomic same-volume rename avoids multi-GB copy + double SHA-256 hashing.
                let fast_moved = !dst_abs.exists()
                    && dst_abs.parent().is_none_or(|p| fs::create_dir_all(p).is_ok())
                    && save_archive_history(history, id, &record, &cancel).is_ok()
                    && fs::rename(&src_abs, &dst_abs).is_ok();
                let result = if fast_moved {
                    true
                } else {
                    let transfer = Transfer {
                        source_root: &plan.root, source: name, target_root: origin, target: name,
                        journal: &journal,
                    };
                    save_archive_history(history, id, &record, &cancel).is_ok() && open_existing_file(&plan.root, name)
                        .map_err(crate::file_safety::transfer::TransferError::Path)
                        .and_then(|mut file| file.fingerprint(&cancel)
                            .map_err(crate::file_safety::transfer::TransferError::Verification))
                        .and_then(|fingerprint| move_verified(transfer, &fingerprint, &cancel)).is_ok()
                };
                if !result {
                    let mut rollback_failed = false;
                    for (previous, previous_journal, undo_log) in committed.into_iter().rev() {
                        rollback_failed |= undo_transfer(Transfer {
                            source_root: &plan.root, source: previous, target_root: origin,
                            target: previous, journal: &previous_journal,
                        }, &undo_log, &cancel).is_err();
                    }
                    return Err(error(ErrorCode::Io, &format!(
                        "Arşiv çıktısı yayımlanamadı: {name}. {} Çalışma klasörü: {}",
                        if rollback_failed { "Geri alma eksik; aktarım günlüklerini inceleyin." }
                        else { "Arşiv ve çalışma kopyalarını kontrol edin." }, plan.root.display()
                    ), true));
                }
                if !keep_log {
                    #[cfg(windows)]
                    hide_windows_journal_file(&origin.join(&journal));
                }
                committed.push((name.as_str(), journal, undo));
            }
            origin.clone()
        } else {
            plan.root.clone()
        };
        if delete_source_archives {
            let removed_archive_dirs = cleanup_completed_nested_archives(
                &plan.root,
                plan.archive_origin.as_deref(),
                &output_root,
                &plan.items,
                &plan.nested_archives,
                recycle_source_archives,
                &mut warnings,
            );
            cleanup_empty_dirs_under_root(&plan.root, &removed_archive_dirs);
        }
        Ok((plan, output_root, warnings))
    }).await.map_err(|_| error(ErrorCode::Internal, "Taşıma tamamlanamadı.", false))??;
    if let Ok(mut guard) = state.last_output_dir.lock() {
        *guard = Some(output_root);
    }
    let mut preview = None;
    if let Some(next) = remaining {
        let mut stored = state.prepared.lock().map_err(|_| invalid("Kalan plan saklanamadı."))?;
        if stored.is_none() {
            preview = Some(batch_preview(&next));
            *stored = Some(next);
        }
    }
    Ok((plan, warnings, preview))
}

#[tauri::command]
pub fn open_naming_result_folder(state: State<'_, DevelopmentRenameState>) -> Result<(), AppError> {
    let dir = state
        .last_output_dir
        .lock()
        .ok()
        .and_then(|g| g.clone())
        .or_else(|| state.selected_root.lock().ok().and_then(|g| g.clone()))
        .ok_or_else(|| invalid("Açılacak hedef klasör bulunamadı."))?;
    if !dir.is_dir() {
        return Err(invalid("Hedef klasör artık bulunamıyor."));
    }
    std::process::Command::new("explorer.exe")
        .arg(&dir)
        .spawn()
        .map_err(|_| error(ErrorCode::Io, "Klasör Windows Gezgini’nde açılamadı.", true))?;
    Ok(())
}

const MOVE_PREFIX: &str = ".mediasist-move-";
const LOG_SUFFIX: &str = ".jsonl";

pub(super) fn journal_id(id: &str) -> Option<(u128, u64)> {
    if id.len() > 64 {
        return None;
    }
    let mut parts = id.split('-');
    let mut next = || parts.next().filter(|part| {
        !part.is_empty() && part.bytes().all(|byte| byte.is_ascii_digit())
    });
    next()?.parse::<u32>().ok()?;
    let timestamp = next()?.parse().ok()?;
    let sequence = next()?.parse().ok()?;
    if parts.next().is_some() {
        return None;
    }
    Some((timestamp, sequence))
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct HistoryEntry {
    pub(super) id: String,
    pub(super) source: String,
    pub(super) target: String,
    pub(super) status: &'static str,
    pub(super) can_undo: bool,
    pub(super) can_resume: bool,
    pub(super) resume_undo: bool,
}

pub(super) fn newest_journal_ids(root: &Path, prefix: &str) -> Result<Vec<String>, AppError> {
    inspect_root(root).map_err(|_| error(ErrorCode::Io, "Taşıma klasörü okunamadı.", false))?;
    let entries = fs::read_dir(root).map_err(|_| error(ErrorCode::Io, "İşlem geçmişi okunamadı.", false))?;
    let mut entries: Vec<_> = entries.filter_map(Result::ok).filter_map(|entry| {
        let name = entry.file_name();
        let id = name.to_str()?.strip_prefix(prefix)?.strip_suffix(LOG_SUFFIX)?;
        Some((journal_id(id)?, id.to_owned()))
    }).collect();
    entries.sort_unstable_by(|left, right| right.cmp(left));
    Ok(entries.into_iter().take(20).map(|(_, id)| id).collect())
}

fn history_entry(root: &Path, id: &str) -> Option<HistoryEntry> {
    let record = match describe_journal(root, &format!("{MOVE_PREFIX}{id}{LOG_SUFFIX}")) {
        Ok(record) => record,
        Err(JournalError::Path(ExistingPathError::Io { source, .. }))
            if source.kind() == io::ErrorKind::NotFound => return None,
        Err(_) => return Some(HistoryEntry {
            id: id.to_owned(),
            source: String::new(),
            target: String::new(),
            status: "review",
            can_undo: false,
            can_resume: false,
            resume_undo: false,
        }),
    };
    let undo = format!(".mediasist-rollback-{id}{LOG_SUFFIX}");
    let status = match inspect_existing(root, &undo) {
        Ok(_) => {
            if describe_journal(root, &undo).is_ok_and(|undo| {
                undo.committed && undo.source == record.target && undo.target == record.source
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
    Some(HistoryEntry {
        id: id.to_owned(),
        source: record.source,
        target: record.target,
        status,
        can_undo: status == "committed",
        can_resume: false,
        resume_undo: false,
    })
}

#[tauri::command]
pub async fn list_development_rename_history<R: Runtime>(
    app: tauri::AppHandle<R>,
    state: State<'_, DevelopmentRenameState>,
) -> Result<Vec<HistoryEntry>, AppError> {
    let root = state.history_root().ok();
    let catalog = archive_history_root(&app);
    tauri::async_runtime::spawn_blocking(move || {
        let mut entries = Vec::new();
        if let Some(catalog) = catalog.filter(|path| path.is_dir()) {
            for id in newest_journal_ids(&catalog, ARCHIVE_HISTORY_PREFIX)? {
                if let Some(record) = read_archive_history(&catalog, &id) {
                    entries.push(archive_history_entry(&id, &record));
                }
            }
        }
        if let Some(root) = root {
            for id in newest_journal_ids(&root, MOVE_PREFIX)? {
                if !entries.iter().any(|entry| entry.id == id)
                    && let Some(entry) = history_entry(&root, &id)
                {
                    entries.push(entry);
                }
            }
        }
        entries.sort_unstable_by_key(|entry| std::cmp::Reverse(journal_id(&entry.id)));
        entries.truncate(20);
        Ok(entries)
    }).await.map_err(|_| error(ErrorCode::Internal, "İşlem geçmişi okunamadı.", false))?
}

#[tauri::command]
pub async fn undo_development_rename<R: Runtime>(
    app: tauri::AppHandle<R>,
    state: State<'_, DevelopmentRenameState>,
    id: String,
) -> Result<String, AppError> {
    if journal_id(&id).is_none() {
        return Err(invalid("Geçersiz işlem kaydı."));
    }
    let catalog = archive_history_root(&app);
    let root = state.history_root();
    tauri::async_runtime::spawn_blocking(move || {
        if let Some(record) = catalog.and_then(|root| read_archive_history(&root, &id)) {
            use crate::file_safety::transfer::{Transfer, undo_transfer};
            let entry = archive_history_entry(&id, &record);
            if !entry.can_undo {
                return Err(error(ErrorCode::Conflict, "Geri alınabilecek arşiv aktarımı bulunamadı.", false));
            }
            undo_transfer(Transfer {
                source_root: &record.staging, source: &record.name,
                target_root: &record.destination, target: &record.name,
                journal: &format!("{ARCHIVE_TRANSFER_PREFIX}{id}{LOG_SUFFIX}"),
            }, &format!("{ARCHIVE_UNDO_PREFIX}{id}{LOG_SUFFIX}"), &AtomicBool::new(false))
                .map_err(|_| error(ErrorCode::Conflict, "Arşiv çıktısı değişti, çalışma konumu dolu veya geri alma tamamlanamadı. İşlem günlüğünü inceleyin.", true))?;
            return Ok(entry.source);
        }
        let root = root?;
        let entry = history_entry(&root, &id).filter(|entry| entry.can_undo).ok_or_else(|| {
            error(ErrorCode::Conflict, "Geri alınabilecek taşıma bulunamadı.", false)
        })?;
        match undo_committed(
            &root, &format!("{MOVE_PREFIX}{id}{LOG_SUFFIX}"),
            &format!(".mediasist-rollback-{id}{LOG_SUFFIX}"), &AtomicBool::new(false),
        ) {
            Ok(()) => Ok(entry.source),
            Err(JournalError::UndoConflict) =>
                Err(error(ErrorCode::Conflict, "Eski ad dolu veya taşınan dosya değişti.", true)),
            Err(JournalError::CommitRecord(_)) =>
                Err(error(ErrorCode::Io, "Dosya geri taşındı. İşlem günlüğünü inceleyin.", false)),
            Err(_) => Err(error(ErrorCode::Io, "Geri alma tamamlanamadı. İşlem günlüğünü inceleyin.", false)),
        }
    }).await.map_err(|_| error(ErrorCode::Internal, "Geri alma tamamlanamadı.", false))?
}


#[cfg(test)]
mod archive_history_tests {
    use super::*;
    use crate::file_safety::{
        tests::TestDirectory,
        transfer::{Transfer, move_verified, undo_transfer},
    };

    #[test]
    fn persisted_archive_history_can_undo_published_output() {
        let staging = TestDirectory::new();
        let destination = TestDirectory::new();
        let catalog = TestDirectory::new();
        let id = "4-12-7";
        let name = "Episode.mkv";
        let cancel = AtomicBool::new(false);
        fs::write(staging.0.join(name), b"edited title").unwrap();
        fs::write(destination.0.join("original.zip"), b"source archive").unwrap();
        let record = ArchiveHistory { staging: staging.0.clone(), destination: destination.0.clone(), name: name.into() };
        save_archive_history(&catalog.0, id, &record, &cancel).unwrap();
        let expected = open_existing_file(&staging.0, name).unwrap().fingerprint(&cancel).unwrap();
        let journal = format!("{ARCHIVE_TRANSFER_PREFIX}{id}{LOG_SUFFIX}");
        let reverse = format!("{ARCHIVE_UNDO_PREFIX}{id}{LOG_SUFFIX}");
        let transfer = || Transfer { source_root: &staging.0, source: name, target_root: &destination.0, target: name, journal: &journal };
        move_verified(transfer(), &expected, &cancel).unwrap();

        let record = read_archive_history(&catalog.0, id).unwrap();
        assert!(archive_history_entry(id, &record).can_undo);
        fs::write(staging.0.join(name), b"unrelated file").unwrap();
        assert!(undo_transfer(transfer(), &reverse, &cancel).is_err());
        assert_eq!(fs::read(destination.0.join(name)).unwrap(), b"edited title");
        fs::remove_file(staging.0.join(name)).unwrap();
        undo_transfer(transfer(), &reverse, &cancel).unwrap();
        assert_eq!(archive_history_entry(id, &record).status, "undone");
        assert_eq!(fs::read(staging.0.join(name)).unwrap(), b"edited title");
        assert_eq!(fs::read(destination.0.join("original.zip")).unwrap(), b"source archive");
        assert!(!destination.0.join(name).exists());
    }
}

#[cfg(all(test, not(debug_assertions)))]
#[test]
#[ignore = "requires a local MKV fixture; optionally uses recorded TVmaze episode names"]
fn season_naming_add_lookup_sidecars_apply_and_undo() {
    use crate::file_safety::tests::TestDirectory;
    use super::BuiltinNamingProfile;

    tauri::async_runtime::block_on(async {
        let root = TestDirectory::new();
        let fixture = std::env::var_os("MEDIASIST_TEST_SEASON_MKV").expect("local MKV fixture");
        let incoming = root.0.join("Incoming/Season");
        fs::create_dir_all(&incoming).unwrap();
        let mut videos = Vec::new();
        for episode in 1..=5 {
            let video = incoming.join(format!("Chernobyl.2019.S01E{episode:02}.720p.8bit.H264-GRP.mkv"));
            fs::copy(&fixture, &video).unwrap();
            fs::write(video.with_extension("tr.srt"), format!("1\n00:00:00,000 --> 00:00:01,000\nBölüm {episode}\n")).unwrap();
            videos.push(video);
        }

        let app = tauri::test::mock_app();
        app.manage(DevelopmentRenameState::new(Some(root.0.clone())));
        let state = app.state::<DevelopmentRenameState>();
        let profile = || DevelopmentProfile::Builtin(BuiltinNamingProfile::SeriesCompact);
        let first = prepare_plan(root.0.clone(), &state, vec![
            videos[0].strip_prefix(&root.0).unwrap().to_str().unwrap().to_owned(),
        ], profile()).await.unwrap();
        let batch = append_selected_files(&state, first.id, &videos[1..], profile(), false).await.unwrap();
        assert_eq!(batch.moves.len(), 5);

        let episodes = if let Some(path) = std::env::var_os("MEDIASIST_TEST_SEASON_EPISODES") {
            eprintln!("using recorded TVmaze episodes");
            let fixture: serde_json::Value = serde_json::from_slice(&fs::read(path).unwrap()).unwrap();
            batch.moves.iter().map(|item| {
                let meta = crate::naming::filename_metadata(Path::new(&item.source), crate::naming::NamingKind::Dizi).unwrap();
                let season = meta["season"].parse().unwrap();
                let number = meta["number"].parse().unwrap();
                let title = find_naming_episode(&fixture, "season", "number", season, number).expect("episode found");
                (item.source.clone(), meta["number"].clone(), title)
            }).collect::<Vec<_>>()
        } else {
            eprintln!("using live TVmaze episodes");
            let analysis = inspect_naming_plan(app.handle().clone(), state.clone(), batch.id.clone(), true,
                Some("tvmaze".into()), Some(30770), Some(batch.moves[0].source.clone()), None, None, None).await.unwrap();
            analysis.into_iter().map(|item| (item.source, item.filename["number"].clone(),
                item.filename["episode_title"].clone())).collect()
        };
        assert_eq!(episodes[0].2, "1:23:45");
        let changes = episodes.into_iter().map(|(source, number, title)| {
            let name = title.replace([':', '?', '*', '"', '/', '\\', '<', '>', '|'], "");
            PlannedMove { source, target: format!("Chernobyl.S01E{number}.{name}.mkv") }
        }).collect::<Vec<_>>();
        assert_eq!(changes.len(), 5);
        let titles = revise_naming_targets_batch(state.clone(), batch.id, changes, None).await.unwrap();
        let full = add_naming_sidecars(state.clone(), titles.id).await.unwrap();
        assert_eq!(full.moves.len(), 10);

        let (applied, warnings, _) = apply_plan(&state, full.id, false, false, false, true, true, false, None, None, None).await.unwrap();
        assert!(warnings.is_empty());
        assert!(!root.0.join("Incoming").exists());
        assert!(applied.items.iter().all(|item| root.0.join(&item.rename.target).is_file()));
        for item in &applied.items {
            let id = item.journal.strip_prefix(MOVE_PREFIX).unwrap().strip_suffix(LOG_SUFFIX).unwrap();
            undo_development_rename(app.handle().clone(), state.clone(), id.to_owned()).await.unwrap();
        }
        for (index, video) in videos.iter().enumerate() {
            assert_eq!(fs::read(video).unwrap(), fs::read(&fixture).unwrap());
            assert!(fs::read_to_string(video.with_extension("tr.srt")).unwrap().contains(&format!("Bölüm {}", index + 1)));
        }
        assert!(applied.items.iter().all(|item| !root.0.join(&item.rename.target).exists()));
    });
}

fn attach_nested_archives(
    state: &DevelopmentRenameState,
    plan_id: &str,
    nested: Vec<(PathBuf, Vec<PathBuf>)>,
) {
    if nested.is_empty() {
        return;
    }
    if let Ok(mut stored) = state.prepared.lock()
        && let Some(plan) = stored.as_mut().filter(|p| p.id == plan_id)
    {
        for (arch, files) in nested {
            if !plan.nested_archives.iter().any(|(a, _)| a == &arch) {
                plan.nested_archives.push((arch, files));
            }
        }
    }
}

fn cleanup_empty_dirs_under_root(root: &Path, dirs: &[PathBuf]) {
    let mut dirs = dirs.to_vec();
    dirs.sort_by_key(|dir| std::cmp::Reverse(dir.components().count()));
    dirs.dedup();
    for mut dir in dirs {
        while dir != root && dir.starts_with(root) {
            if fs::read_dir(&dir).ok().and_then(|mut it| it.next()).is_some() {
                break;
            }
            if fs::remove_dir(&dir).is_err() {
                break;
            }
            let Some(parent) = dir.parent() else { break };
            dir = parent.to_path_buf();
        }
    }
}

fn send_file_to_recycle_bin(path: &Path) -> io::Result<()> {
    crate::settings::send_file_to_recycle_bin(path)
}

fn cleanup_completed_nested_archives(
    root: &Path,
    archive_origin: Option<&Path>,
    output_root: &Path,
    applied_items: &[BatchItem],
    nested_archives: &[(PathBuf, Vec<PathBuf>)],
    recycle: bool,
    warnings: &mut Vec<String>,
) -> Vec<PathBuf> {
    if nested_archives.is_empty() || applied_items.is_empty() {
        return Vec::new();
    }
    let norm = |p: &Path| p.to_string_lossy().replace('\\', "/").to_lowercase();
    let applied_map: std::collections::HashMap<String, &str> = applied_items
        .iter()
        .map(|item| (norm(&root.join(&item.rename.source)), item.rename.target.as_str()))
        .collect();
    let mut removed_parents = Vec::new();
    for (arch_path, extracted_files) in nested_archives {
        let allowed_root = arch_path.starts_with(root)
            || archive_origin.is_some_and(|origin| arch_path.starts_with(origin));
        if extracted_files.is_empty() || !allowed_root || !arch_path.is_file() {
            continue;
        }
        let all_done = extracted_files.iter().all(|src_abs| {
            let key = norm(src_abs);
            applied_map
                .get(&key)
                .is_some_and(|target| output_root.join(target).is_file())
        });
        if !all_done {
            continue;
        }
        let removed = if recycle {
            send_file_to_recycle_bin(arch_path)
        } else {
            fs::remove_file(arch_path)
        };
        match removed {
            Ok(()) => {
                if let Some(parent) = arch_path.parent()
                    && parent.starts_with(root)
                {
                    removed_parents.push(parent.to_path_buf());
                }
            }
            Err(_) => {
                let name = arch_path
                    .file_name()
                    .and_then(|n| n.to_str())
                    .unwrap_or("arşiv");
                warnings.push(format!("Kaynak arşiv temizlenemedi: {name}"));
            }
        }
    }
    removed_parents
}

fn strip_existing_root_prefix(dest_root: &Path, target: &str) -> String {
    let normalized = target.replace('\\', "/");
    let parts: Vec<&str> = normalized.split('/').filter(|s| !s.is_empty()).collect();
    if parts.len() <= 1 {
        return normalized;
    }
    let dir_parts = &parts[..parts.len() - 1];
    let root_parts: Vec<String> = dest_root
        .components()
        .filter_map(|c| match c {
            std::path::Component::Normal(os) => os.to_str().map(|s| s.to_lowercase()),
            _ => None,
        })
        .collect();
    let max_k = root_parts.len().min(dir_parts.len());
    for k in (1..=max_k).rev() {
        let root_tail = &root_parts[root_parts.len() - k..];
        let matches = root_tail
            .iter()
            .zip(&dir_parts[..k])
            .all(|(r, d)| *r == d.to_lowercase());
        if matches {
            return parts[k..].join("/");
        }
    }
    normalized
}

fn valid_imdb_id(id: &str) -> bool {
    id.strip_prefix("tt").is_some_and(|digits| {
        (7..=14).contains(&digits.len()) && digits.bytes().all(|b| b.is_ascii_digit())
            && digits.bytes().any(|b| b != b'0')
    })
}

// Accept only typed identifiers. The webview cannot supply a URL, executable,
// command line, query string or alternate protocol to the OS shell.
fn production_page_url(site: &str, id: &str) -> Option<String> {
    if site == "imdb" && valid_imdb_id(id) {
        return Some(format!("https://www.imdb.com/title/{id}/"));
    }
    if id.is_empty() || id.len() > 16 || !id.bytes().all(|b| b.is_ascii_digit())
        || id.starts_with('0') || id.parse::<u64>().ok()? > 9_007_199_254_740_991 {
        return None;
    }
    let kind = match site { "tmdbMovie" => "movie", "tmdbTv" => "tv", _ => return None };
    Some(format!("https://www.themoviedb.org/{kind}/{id}"))
}

#[derive(Clone, Debug, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TvdbSeriesHitDto {
    pub tvdb_id: String,
    pub name: String,
    pub year: String,
    pub overview: String,
}

#[tauri::command]
pub async fn search_tvdb_series<R: Runtime>(
    app: tauri::AppHandle<R>,
    query: String,
) -> Result<Vec<TvdbSeriesHitDto>, AppError> {
    let trimmed = query.trim().to_owned();
    if trimmed.is_empty() {
        return Err(invalid("TheTVDB araması için bir yapım adı girin."));
    }
    let api_key = crate::commands::release_preferences::load_stored_service_key(
        &app,
        crate::commands::release_preferences::ServiceKey::Tvdb,
    )
    .ok_or_else(|| invalid("Önce Ayarlar → Servis Anahtarları bölümünden TheTVDB anahtarını kaydedin."))?;
    tauri::async_runtime::spawn_blocking(move || {
        let login_body = serde_json::to_vec(&serde_json::json!({ "apikey": api_key }))
            .map_err(|_| error(ErrorCode::Internal, "TheTVDB giriş isteği hazırlanamadı.", false))?;
        let login_resp = crate::winhttp::https_post(
            "https://api4.thetvdb.com/v4/login",
            &["api4.thetvdb.com"],
            &[("Content-Type", "application/json"), ("Accept", "application/json")],
            &login_body,
            10_000,
            512 * 1024,
        )
        .map_err(|_| error(ErrorCode::ExternalTool, "TheTVDB girişi başarısız oldu.", true))?;
        if matches!(login_resp.status, 401 | 403) {
            return Err(invalid("TheTVDB API anahtarı geçersiz."));
        }
        if login_resp.status != 200 {
            return Err(error(ErrorCode::ExternalTool, &format!("TheTVDB HTTP {} döndürdü.", login_resp.status), true));
        }
        let login_json: serde_json::Value = serde_json::from_slice(&login_resp.body)
            .map_err(|_| error(ErrorCode::ExternalTool, "TheTVDB giriş yanıtı okunamadı.", true))?;
        let token = login_json["data"]["token"]
            .as_str()
            .ok_or_else(|| error(ErrorCode::ExternalTool, "TheTVDB oturum anahtarı alınamadı.", true))?;
        let auth = format!("Bearer {token}");
        let encoded = crate::winhttp::url_encode_component(&trimmed);
        let url = format!("https://api4.thetvdb.com/v4/search?query={encoded}&type=series");
        let resp = crate::winhttp::https_get(
            &url,
            &["api4.thetvdb.com"],
            &[("Authorization", auth.as_str()), ("Accept", "application/json")],
            10_000,
            1024 * 1024,
        )
        .map_err(|_| error(ErrorCode::ExternalTool, "TheTVDB araması başarısız oldu.", true))?;
        if resp.status != 200 {
            return Err(error(ErrorCode::ExternalTool, &format!("TheTVDB arama HTTP {} döndürdü.", resp.status), true));
        }
        let parsed: serde_json::Value = serde_json::from_slice(&resp.body)
            .map_err(|_| error(ErrorCode::ExternalTool, "TheTVDB arama yanıtı okunamadı.", true))?;
        let mut out = Vec::new();
        if let Some(items) = parsed["data"].as_array() {
            for item in items.iter().take(15) {
                let tvdb_id = item["tvdb_id"]
                    .as_str()
                    .map(str::to_owned)
                    .or_else(|| item["tvdb_id"].as_i64().map(|v| v.to_string()))
                    .unwrap_or_default();
                let name = item["name"].as_str().unwrap_or("").trim().to_owned();
                if tvdb_id.is_empty() || name.is_empty() {
                    continue;
                }
                let year = item["year"].as_str().unwrap_or("").to_owned();
                let overview = item["overview"].as_str().unwrap_or("").to_owned();
                out.push(TvdbSeriesHitDto { tvdb_id, name, year, overview });
            }
        }
        Ok(out)
    })
    .await
    .map_err(|_| error(ErrorCode::Internal, "TheTVDB araması tamamlanamadı.", false))?
}

#[tauri::command]
pub fn open_production_page(site: String, id: String) -> Result<(), AppError> {
    let url = production_page_url(&site, &id).ok_or_else(|| invalid("Geçersiz yapım kimliği."))?;
    #[cfg(windows)]
    {
        #[link(name = "shell32")]
        unsafe extern "system" {
            fn ShellExecuteW(hwnd: *mut core::ffi::c_void, operation: *const u16,
                file: *const u16, parameters: *const u16, directory: *const u16,
                show: i32) -> isize;
        }
        let wide = |text: &str| text.encode_utf16().chain(std::iter::once(0)).collect::<Vec<u16>>();
        let verb = wide("open");
        let target = wide(&url);
        let result = unsafe { ShellExecuteW(std::ptr::null_mut(), verb.as_ptr(), target.as_ptr(),
            std::ptr::null(), std::ptr::null(), 1) };
        if result <= 32 { return Err(error(ErrorCode::Io, "Yapım sayfası tarayıcıda açılamadı.", true)); }
        Ok(())
    }
    #[cfg(not(windows))]
    { let _ = url; Err(invalid("Tarayıcı bağlantısı Windows sürümünde kullanılabilir.")) }
}

#[cfg(test)]
#[test]
fn cleanup_completed_nested_archives_only_removes_when_all_targets_exist() {
    use crate::file_safety::tests::TestDirectory;
    let dir = TestDirectory::new();
    let root = &dir.0;
    let sub = root.join("sub");
    fs::create_dir_all(&sub).unwrap();
    let done_arch = sub.join("done.zip");
    let partial_arch = sub.join("partial.zip");
    let missing_arch = sub.join("missing.zip");
    fs::write(&done_arch, b"zip").unwrap();
    fs::write(&partial_arch, b"zip").unwrap();
    fs::write(&missing_arch, b"zip").unwrap();
    let done_target = root.join("Season 01/ep1.mkv");
    fs::create_dir_all(done_target.parent().unwrap()).unwrap();
    fs::write(&done_target, b"mkv").unwrap();

    let fp = open_existing_file(root, "Season 01/ep1.mkv")
        .unwrap()
        .fast_fingerprint(&AtomicBool::new(false))
        .unwrap();
    let items = vec![
        BatchItem {
            rename: RenameEntry { source: "done/ep1.mkv".into(), target: "Season 01/ep1.mkv".into() },
            expected: fp,
            journal: String::new(),
            rollback_journal: String::new(),
        },
        BatchItem {
            rename: RenameEntry { source: "missing/ep2.mkv".into(), target: "Season 01/ep2.mkv".into() },
            expected: fp,
            journal: String::new(),
            rollback_journal: String::new(),
        },
    ];
    let nested = vec![
        (done_arch.clone(), vec![root.join("done/ep1.mkv")]),
        (partial_arch.clone(), vec![root.join("done/ep1.mkv"), root.join("not_applied/ep3.mkv")]),
        (missing_arch.clone(), vec![root.join("missing/ep2.mkv")]),
    ];
    let mut warnings = Vec::new();
    let parents = cleanup_completed_nested_archives(root, None, root, &items, &nested, false, &mut warnings);
    assert!(warnings.is_empty());
    assert!(!done_arch.exists());
    assert!(partial_arch.exists());
    assert!(missing_arch.exists());
    assert_eq!(parents, vec![sub]);

    // Standalone archive under archive_origin is removed only once target exists at output_root.
    let origin_dir = TestDirectory::new();
    let standalone_arch = origin_dir.0.join("standalone.zip");
    fs::write(&standalone_arch, b"zip").unwrap();
    let standalone_target = origin_dir.0.join("Season 01/ep1.mkv");
    fs::create_dir_all(standalone_target.parent().unwrap()).unwrap();
    fs::write(&standalone_target, b"mkv").unwrap();
    let standalone_nested = vec![(standalone_arch.clone(), vec![root.join("done/ep1.mkv")])];
    let mut standalone_warnings = Vec::new();
    let origin_parents = cleanup_completed_nested_archives(
        root,
        Some(&origin_dir.0),
        &origin_dir.0,
        &items,
        &standalone_nested,
        false,
        &mut standalone_warnings,
    );
    assert!(standalone_warnings.is_empty());
    assert!(!standalone_arch.exists());
    assert!(origin_parents.is_empty());
}

#[cfg(test)]
#[test]
fn titles_refer_to_same_show_handles_subtitle_acronyms() {
    assert!(titles_refer_to_same_show(
        "Law and Order SVU",
        "Law & Order: Special Victims Unit"
    ));
    assert!(titles_refer_to_same_show("CSI NY", "CSI: New York"));
    assert!(!titles_refer_to_same_show("Law and Order SVU", "Law & Order: Criminal Intent"));
}

#[cfg(test)]
#[test]
fn preserve_episode_apostrophes_keeps_official_possessive() {
    assert_eq!(
        preserve_episode_apostrophes("The Devil's Patch", "The Devils Patch"),
        "The Devil's Patch"
    );
    assert_eq!(
        preserve_episode_apostrophes("The Devil’s Patch", "The Devils Patch"),
        "The Devil's Patch"
    );
    assert_eq!(
        preserve_episode_apostrophes("Pilot", "The Devil's Patch"),
        "The Devil's Patch"
    );
    assert_eq!(
        preserve_episode_apostrophes("Different Title", "The Devils Patch"),
        "The Devils Patch"
    );
}

#[cfg(test)]
#[test]
fn strip_existing_root_prefix_avoids_duplicate_nested_folders() {
    assert_eq!(
        strip_existing_root_prefix(
            Path::new(r"D:\Diziler\The Gilded Age (2022)"),
            "The Gilded Age (2022)/Season 01/The Gilded Age S01E01.mkv",
        ),
        "Season 01/The Gilded Age S01E01.mkv"
    );
    assert_eq!(
        strip_existing_root_prefix(
            Path::new(r"D:\Diziler\The Gilded Age (2022)\Season 01"),
            "The Gilded Age (2022)/Season 01/The Gilded Age S01E01.mkv",
        ),
        "The Gilded Age S01E01.mkv"
    );
    assert_eq!(
        strip_existing_root_prefix(
            Path::new(r"D:\Diziler\The Gilded Age (2022)\season 01"),
            "Season 01/The Gilded Age S01E01.mkv",
        ),
        "The Gilded Age S01E01.mkv"
    );
    assert_eq!(
        strip_existing_root_prefix(
            Path::new(r"D:\Filmler\Inception (2010)"),
            "Inception (2010)/Inception (2010).mkv",
        ),
        "Inception (2010).mkv"
    );
    assert_eq!(
        strip_existing_root_prefix(
            Path::new(r"D:\Diziler\US\The Gilded Age (2022)\Season 01"),
            "US/The Gilded Age (2022)/Season 01/The Gilded Age S01E01.mkv",
        ),
        "The Gilded Age S01E01.mkv"
    );
    assert_eq!(
        strip_existing_root_prefix(
            Path::new(r"D:\Indirilenler"),
            "The Gilded Age (2022)/Season 01/The Gilded Age S01E01.mkv",
        ),
        "The Gilded Age (2022)/Season 01/The Gilded Age S01E01.mkv"
    );
    assert_eq!(
        strip_existing_root_prefix(
            Path::new(r"D:\Diziler\The Gilded Age (2022)\Season 01"),
            "The Gilded Age (2022)/Season 02/The Gilded Age S02E01.mkv",
        ),
        "The Gilded Age (2022)/Season 02/The Gilded Age S02E01.mkv"
    );
    assert_eq!(
        strip_existing_root_prefix(
            Path::new(r"D:\Diziler\The Gilded Age (2022)"),
            "The Gilded Age S01E01.mkv",
        ),
        "The Gilded Age S01E01.mkv"
    );
}

#[cfg(test)]
#[test]
fn production_page_accepts_only_known_hosts_and_identifiers() {
    assert_eq!(production_page_url("imdb", "tt0123456").as_deref(), Some("https://www.imdb.com/title/tt0123456/"));
    assert_eq!(production_page_url("tmdbMovie", "42").as_deref(), Some("https://www.themoviedb.org/movie/42"));
    assert_eq!(production_page_url("tmdbTv", "42").as_deref(), Some("https://www.themoviedb.org/tv/42"));
    for (site, id) in [("imdb", "tt0000000"), ("imdb", "tt1234567/evil"), ("tmdbMovie", "42?x=1"), ("tmdbTv", "0"), ("tmdbTv", "01"), ("other", "42"), ("tmdbTv", "https://example.org")] {
        assert!(production_page_url(site, id).is_none());
    }
}
