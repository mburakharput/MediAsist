/// Stage 9 – Typed job/operation center state, cancellation tokens,
/// read-only recovery candidate scanning (`KurtarmaV2.py`), guarded non-overwriting
/// backup restoration (`KurtarmaGuvenli.py`), and legacy JSONL undo planning (`GecmisIslem.py`).
use crate::{
    contracts::TaskState,
    file_safety::open_existing_file,
    media::{MediaTool, process, remux::sha256_file},
};
use regex::Regex;
use std::{
    collections::{HashMap, VecDeque},
    fs::{self, OpenOptions},
    io::{Read, Write},
    path::{Path, PathBuf},
    process::Command,
    sync::{
        Arc, Mutex,
        atomic::{AtomicBool, AtomicU64, Ordering},
    },
    time::{Duration, UNIX_EPOCH},
};

const MAX_OPERATION_LOG: usize = 500;
const MAX_MESSAGE_CHARS: usize = 300;
const MAX_JOURNAL_BYTES: u64 = 20 * 1024 * 1024;

#[derive(Clone, Debug, PartialEq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct OperationLogEntry {
    pub task_id: String,
    pub state: TaskState,
    pub state_label: String,
    pub message: String,
}

#[derive(Clone, Debug, PartialEq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct OperationCenterSnapshot {
    pub active_status: String,
    pub active_task_ids: Vec<String>,
    pub entries: Vec<OperationLogEntry>,
}

/// Thread-safe session operation center & cancellation registry (`IslemMerkezi.py` + `run_task`).
/// Never fabricates numeric percentages or fake pause states.
pub struct JobRegistry {
    next_id: AtomicU64,
    active_tokens: Mutex<HashMap<String, Arc<AtomicBool>>>,
    log: Mutex<VecDeque<OperationLogEntry>>,
}

impl Default for JobRegistry {
    fn default() -> Self {
        Self::new()
    }
}

impl JobRegistry {
    pub fn new() -> Self {
        Self {
            next_id: AtomicU64::new(1),
            active_tokens: Mutex::new(HashMap::new()),
            log: Mutex::new(VecDeque::with_capacity(MAX_OPERATION_LOG)),
        }
    }

    pub fn start_task(&self, message: &str) -> (String, Arc<AtomicBool>) {
        let id_num = self.next_id.fetch_add(1, Ordering::Relaxed);
        let task_id = format!("job-{id_num}");
        let token = Arc::new(AtomicBool::new(false));
        if let Ok(mut active) = self.active_tokens.lock() {
            active.insert(task_id.clone(), Arc::clone(&token));
        }
        self.record(&task_id, TaskState::Running, message);
        (task_id, token)
    }

    pub fn finish_task(&self, task_id: &str, state: TaskState, message: &str) {
        if let Ok(mut active) = self.active_tokens.lock() {
            active.remove(task_id);
        }
        self.record(task_id, state, message);
    }

    pub fn cancel_task(&self, task_id: &str) -> bool {
        if let Ok(active) = self.active_tokens.lock()
            && let Some(token) = active.get(task_id)
        {
            token.store(true, Ordering::Release);
            return true;
        }
        false
    }

    pub fn record(&self, task_id: &str, state: TaskState, message: &str) {
        let truncated: String = message.chars().take(MAX_MESSAGE_CHARS).collect();
        let state_label = match state {
            TaskState::Queued => "Bekliyor",
            TaskState::Running => "Sürüyor",
            TaskState::Succeeded => "Tamamlandı",
            TaskState::Failed => "Hata",
            TaskState::Cancelled => "İptal edildi",
        }
        .to_owned();
        if let Ok(mut log) = self.log.lock() {
            log.push_front(OperationLogEntry {
                task_id: task_id.to_owned(),
                state,
                state_label,
                message: truncated,
            });
            while log.len() > MAX_OPERATION_LOG {
                log.pop_back();
            }
        }
    }

    pub fn snapshot(&self) -> OperationCenterSnapshot {
        let active_task_ids: Vec<String> = self
            .active_tokens
            .lock()
            .map(|m| {
                let mut ids: Vec<String> = m.keys().cloned().collect();
                ids.sort();
                ids
            })
            .unwrap_or_default();
        let entries: Vec<OperationLogEntry> = self
            .log
            .lock()
            .map(|q| q.iter().cloned().collect())
            .unwrap_or_default();
        let active_status = entries
            .iter()
            .find(|e| e.state == TaskState::Running && active_task_ids.contains(&e.task_id))
            .map(|e| e.message.clone())
            .unwrap_or_else(|| "Devam eden işlem yok.".to_owned());

        OperationCenterSnapshot {
            active_status,
            active_task_ids,
            entries,
        }
    }
}

// ---------------------------------------------------------------------------
// KurtarmaV2.py parity: read-only remnant scanning & report generation
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct RecoveryFinding {
    pub file: String,
    pub kind: String,
    pub token: String,
    pub original: String,
    pub size: u64,
    pub status: String,
    pub mkv_durumu: String,
    pub video_izi: usize,
    pub ses_izi: usize,
    pub altyazi_izi: usize,
    pub aciklama: String,
}

fn recovery_pattern() -> Regex {
    Regex::new(r"(?i)^\.(.+)\.([0-9a-f]{12})\.(backup|temp\.mkv|failed\.mkv)$")
        .expect("valid static regex")
}

pub fn locate_original(path: &Path) -> Option<(String, String, Option<PathBuf>)> {
    let name = path.file_name()?.to_str()?;
    let caps = recovery_pattern().captures(name)?;
    let orig_name = caps[1].to_owned();
    let token = caps[2].to_owned();
    let kind = caps[3].to_ascii_lowercase();
    let original = if kind == "backup" {
        Some(path.with_file_name(&orig_name))
    } else {
        None
    };
    Some((kind, token, original))
}

fn is_symlink_or_reparse(path: &Path) -> bool {
    let Ok(meta) = fs::symlink_metadata(path) else {
        return false;
    };
    if meta.file_type().is_symlink() {
        return true;
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x0400;
        if (meta.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT) != 0 {
            return true;
        }
    }
    false
}

/// Read-only MKV structure probe matching `KurtarmaV2.py::inspect_mkv()`.
pub fn inspect_recovery_mkv(
    path: &Path,
    mkvmerge_dir: Option<&Path>,
    cancel: &AtomicBool,
) -> (String, (usize, usize, usize), String) {
    let counts = (0, 0, 0);
    let Ok(meta) = fs::metadata(path) else {
        return (
            "DOGRULANAMADI".to_owned(),
            counts,
            "Dosya bilgisi okunamadi.".to_owned(),
        );
    };
    if meta.len() == 0 {
        return (
            "GECERSIZ".to_owned(),
            counts,
            "Dosya bos (0 bayt).".to_owned(),
        );
    }
    let Some(tool_dir) = mkvmerge_dir else {
        return (
            "DOGRULANAMADI".to_owned(),
            counts,
            "mkvmerge bulunamadi.".to_owned(),
        );
    };
    let exe = MediaTool::Mkvmerge.layout().1;
    let Ok(_exe_lease) = open_existing_file(tool_dir, exe) else {
        return (
            "DOGRULANAMADI".to_owned(),
            counts,
            "mkvmerge bulunamadi.".to_owned(),
        );
    };

    let mut cmd = Command::new(tool_dir.join(exe));
    cmd.current_dir(tool_dir).env_clear();
    if let Some(system_root) = std::env::var_os("SystemRoot") {
        cmd.env("SystemRoot", system_root);
    }
    cmd.arg("-J").arg(path);

    match process::run(cmd, Duration::from_secs(90), 8 * 1024 * 1024, cancel) {
        Ok(out) => {
            let Ok(data) = serde_json::from_slice::<serde_json::Value>(&out.stdout) else {
                return (
                    "DOGRULANAMADI".to_owned(),
                    counts,
                    "Kontrol tamamlanamadi: gecersiz JSON.".to_owned(),
                );
            };
            let tracks = data
                .get("tracks")
                .and_then(|v| v.as_array())
                .cloned()
                .unwrap_or_default();
            let v_cnt = tracks
                .iter()
                .filter(|t| t.get("type").and_then(|x| x.as_str()) == Some("video"))
                .count();
            let a_cnt = tracks
                .iter()
                .filter(|t| t.get("type").and_then(|x| x.as_str()) == Some("audio"))
                .count();
            let s_cnt = tracks
                .iter()
                .filter(|t| t.get("type").and_then(|x| x.as_str()) == Some("subtitles"))
                .count();
            let recognized = data
                .get("container")
                .and_then(|c| c.get("recognized"))
                .and_then(|r| r.as_bool())
                .unwrap_or(false);
            if !recognized || v_cnt == 0 {
                (
                    "GECERSIZ".to_owned(),
                    (v_cnt, a_cnt, s_cnt),
                    "Taninmis kapsayici veya video izi yok.".to_owned(),
                )
            } else {
                (
                    "YAPI_OKUNDU".to_owned(),
                    (v_cnt, a_cnt, s_cnt),
                    "mkvmerge izleri okudu; medya verisinin tumu test edilmedi.".to_owned(),
                )
            }
        }
        Err(process::ToolProcessError::Failed(_)) => (
            "GECERSIZ".to_owned(),
            counts,
            "mkvmerge kimlik tespiti basarisiz.".to_owned(),
        ),
        Err(e) => (
            "DOGRULANAMADI".to_owned(),
            counts,
            format!("Kontrol tamamlanamadi: {e:?}"),
        ),
    }
}

/// Recursively scan a folder for `.backup`, `.temp.mkv` and `.failed.mkv` remnants without mutating anything.
/// Mirrors `KurtarmaV2.py::scan()`.
pub fn scan_recovery_candidates(
    folder: &Path,
    mkvmerge_dir: Option<&Path>,
    cancel: &AtomicBool,
) -> Result<Vec<RecoveryFinding>, String> {
    if is_symlink_or_reparse(folder) || !folder.is_dir() {
        return Err("İncelenecek klasör geçerli değil.".to_owned());
    }
    let mut findings = Vec::new();
    let mut stack = vec![folder.to_path_buf()];

    while let Some(dir) = stack.pop() {
        if cancel.load(Ordering::Relaxed) {
            break;
        }
        let Ok(entries) = fs::read_dir(&dir) else {
            continue;
        };
        let mut child_dirs = Vec::new();
        let mut child_files = Vec::new();
        for entry in entries.flatten() {
            let p = entry.path();
            if is_symlink_or_reparse(&p) {
                continue;
            }
            if p.is_dir() {
                child_dirs.push(p);
            } else if p.is_file() {
                child_files.push(p);
            }
        }
        child_dirs.sort();
        child_files.sort();
        for d in child_dirs.into_iter().rev() {
            stack.push(d);
        }

        for path in child_files {
            if cancel.load(Ordering::Relaxed) {
                break;
            }
            let Some((kind, token, original)) = locate_original(&path) else {
                continue;
            };
            let Ok(meta) = fs::metadata(&path) else {
                continue;
            };
            let (state, counts, detail) = inspect_recovery_mkv(&path, mkvmerge_dir, cancel);
            let status = if kind == "backup" {
                if original.as_ref().is_some_and(|o| o.exists()) {
                    "ORIJINAL MEVCUT - ELLE INCELE"
                } else if state == "YAPI_OKUNDU" {
                    "ORIJINAL EKSIK - KURTARMA ADAYI (ONAY GEREKLI)"
                } else {
                    "ORIJINAL EKSIK - YEDEK DOGRULANAMADI"
                }
            } else if kind == "temp.mkv" {
                "GECICI CIKTI - ELLE INCELE"
            } else {
                "BASARISIZ CIKTI - ELLE INCELE"
            }
            .to_owned();

            findings.push(RecoveryFinding {
                file: path.to_string_lossy().into_owned(),
                kind,
                token,
                original: original
                    .map(|o| o.to_string_lossy().into_owned())
                    .unwrap_or_default(),
                size: meta.len(),
                status,
                mkv_durumu: state,
                video_izi: counts.0,
                ses_izi: counts.1,
                altyazi_izi: counts.2,
                aciklama: detail,
            });
        }
    }

    Ok(findings)
}

fn csv_semi_escape(val: &str) -> String {
    if val.contains([';', '"', '\n', '\r']) {
        format!("\"{}\"", val.replace('"', "\"\""))
    } else {
        val.to_owned()
    }
}

/// Write UTF-8-BOM `;`-delimited recovery audit CSV to `report_dir` without touching user media folders.
/// Mirrors `KurtarmaV2.py::save_report()`.
pub fn save_recovery_report_csv(
    report_dir: &Path,
    findings: &[RecoveryFinding],
) -> Result<PathBuf, String> {
    fs::create_dir_all(report_dir).map_err(|e| e.to_string())?;
    let stamp = chrono::Local::now().format("%Y%m%d_%H%M%S_%6f");
    let target = report_dir.join(format!("Kurtarma_V2_Raporu_{stamp}.csv"));
    let mut f = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&target)
        .map_err(|e| e.to_string())?;

    f.write_all(b"\xef\xbb\xbf").map_err(|e| e.to_string())?;
    f.write_all(
        b"file;kind;token;original;size;status;mkv_durumu;video_izi;ses_izi;altyazi_izi;aciklama\r\n",
    )
    .map_err(|e| e.to_string())?;

    for item in findings {
        let row = [
            csv_semi_escape(&item.file),
            csv_semi_escape(&item.kind),
            csv_semi_escape(&item.token),
            csv_semi_escape(&item.original),
            item.size.to_string(),
            csv_semi_escape(&item.status),
            csv_semi_escape(&item.mkv_durumu),
            item.video_izi.to_string(),
            item.ses_izi.to_string(),
            item.altyazi_izi.to_string(),
            csv_semi_escape(&item.aciklama),
        ]
        .join(";");
        f.write_all(row.as_bytes()).map_err(|e| e.to_string())?;
        f.write_all(b"\r\n").map_err(|e| e.to_string())?;
    }
    f.flush()
        .and_then(|()| f.sync_all())
        .map_err(|e| e.to_string())?;
    Ok(target)
}

// ---------------------------------------------------------------------------
// KurtarmaGuvenli.py parity: non-overwriting backup preview & hardlink restore
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct RestorePreviewPlan {
    pub backup: String,
    pub destination: String,
    pub size: u64,
    pub mtime_ns: u128,
    pub tracks: (usize, usize, usize),
    pub sha256: String,
    pub detail: String,
}

fn file_mtime_ns(meta: &fs::Metadata) -> u128 {
    meta.modified()
        .ok()
        .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
        .map(|d| d.as_nanos())
        .unwrap_or(0)
}

/// Mirrors `KurtarmaGuvenli.py::preview()`.
pub fn preview_backup_restore(
    backup_path: &Path,
    mkvmerge_dir: Option<&Path>,
    cancel: &AtomicBool,
) -> Result<RestorePreviewPlan, String> {
    if is_symlink_or_reparse(backup_path) || !backup_path.is_file() {
        return Err("Yedek bulunamadi.".to_owned());
    }
    let backup = fs::canonicalize(backup_path).unwrap_or_else(|_| backup_path.to_path_buf());
    let Some((kind, _, Some(destination))) = locate_original(&backup) else {
        return Err("Sadece taninan .backup dosyalari geri yuklenebilir.".to_owned());
    };
    if kind != "backup" {
        return Err("Sadece taninan .backup dosyalari geri yuklenebilir.".to_owned());
    }
    if destination.parent() != backup.parent() {
        return Err("Hedef yolu dogrulanamadi.".to_owned());
    }
    if destination.exists() || is_symlink_or_reparse(&destination) {
        return Err("Orijinal/hedef zaten mevcut; uzerine yazma yasak.".to_owned());
    }

    let (state, counts, detail) = inspect_recovery_mkv(&backup, mkvmerge_dir, cancel);
    if state != "YAPI_OKUNDU" {
        return Err(format!("Yedek yapisi dogrulanamadi: {state} - {detail}"));
    }

    let meta = fs::metadata(&backup).map_err(|e| e.to_string())?;
    let sha = sha256_file(&backup).map_err(|e| e.to_string())?;

    Ok(RestorePreviewPlan {
        backup: backup.to_string_lossy().into_owned(),
        destination: destination.to_string_lossy().into_owned(),
        size: meta.len(),
        mtime_ns: file_mtime_ns(&meta),
        tracks: counts,
        sha256: sha,
        detail,
    })
}

/// Copy backup to exclusive `.restoretmp`, fsync, verify SHA-256, publish via hardlink
/// (never overwriting destination and never deleting `.backup`).
/// Mirrors `KurtarmaGuvenli.py::restore()`.
pub fn restore_backup(plan: &RestorePreviewPlan, cancel: &AtomicBool) -> Result<PathBuf, String> {
    let backup = PathBuf::from(&plan.backup);
    let target = PathBuf::from(&plan.destination);

    if is_symlink_or_reparse(&backup) || !backup.is_file() {
        return Err("Yedek onizlemeden sonra degismis; islemi tekrarlayin.".to_owned());
    }
    let meta = fs::metadata(&backup).map_err(|e| e.to_string())?;
    if meta.len() != plan.size || file_mtime_ns(&meta) != plan.mtime_ns {
        return Err("Yedek onizlemeden sonra degismis; islemi tekrarlayin.".to_owned());
    }
    if target.exists() || is_symlink_or_reparse(&target) {
        return Err("Hedef zaten mevcut; uzerine yazilmayacak.".to_owned());
    }
    if sha256_file(&backup).map_err(|e| e.to_string())? != plan.sha256 {
        return Err("Yedek SHA-256 ozeti degismis.".to_owned());
    }

    let parent = target.parent().unwrap_or_else(|| Path::new("."));
    let target_name = target
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("restored.mkv");
    let nanos = std::time::SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let temporary = parent.join(format!(".{target_name}.{nanos:x}.restoretmp"));

    let result = (|| -> Result<PathBuf, String> {
        let mut reader = fs::File::open(&backup).map_err(|e| e.to_string())?;
        let mut writer = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&temporary)
            .map_err(|e| e.to_string())?;
        let mut buf = vec![0u8; 4 * 1024 * 1024];
        loop {
            if cancel.load(Ordering::Relaxed) {
                return Err("Kurtarma işlemi iptal edildi.".to_owned());
            }
            let n = reader.read(&mut buf).map_err(|e| e.to_string())?;
            if n == 0 {
                break;
            }
            writer.write_all(&buf[..n]).map_err(|e| e.to_string())?;
        }
        writer
            .flush()
            .and_then(|()| writer.sync_all())
            .map_err(|e| e.to_string())?;
        drop(writer);

        if sha256_file(&temporary).map_err(|e| e.to_string())? != plan.sha256 {
            return Err("Geri yukleme kopyasi SHA-256 uyusmuyor.".to_owned());
        }
        if sha256_file(&backup).map_err(|e| e.to_string())? != plan.sha256 {
            return Err("Yedek kopyalama esnasinda degismis.".to_owned());
        }
        if cancel.load(Ordering::Relaxed) {
            return Err("Kurtarma işlemi iptal edildi.".to_owned());
        }
        if target.exists() || is_symlink_or_reparse(&target) {
            return Err("Hedef zaten mevcut; uzerine yazilmayacak.".to_owned());
        }

        // Publish via hardlink; on Windows fall back to atomic non-overwriting MoveFileExW(flags=0)
        // matching KurtarmaGuvenli.py lines 73-76 while strictly refusing target overwrite!
        if let Err(link_err) = fs::hard_link(&temporary, &target) {
            if target.exists() || is_symlink_or_reparse(&target) {
                return Err("Hedef zaten mevcut; uzerine yazilmayacak.".to_owned());
            }
            #[cfg(windows)]
            {
                use std::os::windows::ffi::OsStrExt;
                unsafe extern "system" {
                    fn MoveFileExW(
                        existing_file_name: *const u16,
                        new_file_name: *const u16,
                        flags: u32,
                    ) -> i32;
                }
                let mut src_w: Vec<u16> = temporary.as_os_str().encode_wide().collect();
                src_w.push(0);
                let mut dst_w: Vec<u16> = target.as_os_str().encode_wide().collect();
                dst_w.push(0);
                let ok = unsafe { MoveFileExW(src_w.as_ptr(), dst_w.as_ptr(), 0) };
                if ok == 0 {
                    let os_err = std::io::Error::last_os_error();
                    if os_err.kind() == std::io::ErrorKind::AlreadyExists || target.exists() {
                        return Err("Hedef zaten mevcut; uzerine yazilmayacak.".to_owned());
                    }
                    return Err(format!("Hedef yayimlanamadi: {os_err} ({link_err})"));
                }
            }
            #[cfg(not(windows))]
            {
                return Err(format!("Hedef yayimlanamadi: {link_err}"));
            }
        }

        if sha256_file(&target).map_err(|e| e.to_string())? != plan.sha256 {
            return Err("Hedef SHA-256 uyusmuyor; elle kontrol edin.".to_owned());
        }
        Ok(target.clone())
    })();

    let _ = fs::remove_file(&temporary);
    result
}

// ---------------------------------------------------------------------------
// GecmisIslem.py parity: legacy JSONL undo plan validation
// ---------------------------------------------------------------------------

/// Validate legacy JSONL file-move journal and return reverse `(current, original)` pairs.
/// Mirrors `GecmisIslem.py::undo_plan()`.
pub fn plan_legacy_journal_undo(
    journal_path: &Path,
    cancel: &AtomicBool,
) -> Result<Vec<(PathBuf, PathBuf)>, String> {
    let meta = fs::metadata(journal_path).map_err(|e| e.to_string())?;
    if meta.len() > MAX_JOURNAL_BYTES {
        return Err("İşlem günlüğü çok büyük.".to_owned());
    }
    let content = fs::read_to_string(journal_path).map_err(|_| "Günlük kaydı bozuk.".to_owned())?;

    let hex_re = Regex::new(r"^[a-f0-9]{64}$").expect("valid static regex");
    let mut ordered_keys: Vec<(String, String)> = Vec::new();
    let mut entries: HashMap<(String, String), serde_json::Value> = HashMap::new();

    for line in content.lines() {
        if line.trim().is_empty() {
            continue;
        }
        let rec: serde_json::Value =
            serde_json::from_str(line).map_err(|_| "Günlük kaydı bozuk.".to_owned())?;
        let Some(obj) = rec.as_object() else {
            return Err("Günlük kaydı bozuk.".to_owned());
        };
        let Some(state) = obj.get("state").and_then(|v| v.as_str()) else {
            return Err("Günlük kaydı bozuk.".to_owned());
        };
        let Some(source) = obj.get("source").and_then(|v| v.as_str()) else {
            return Err("Günlük kaydı bozuk.".to_owned());
        };
        let Some(target) = obj.get("target").and_then(|v| v.as_str()) else {
            return Err("Günlük kaydı bozuk.".to_owned());
        };
        let _ = state;
        let key = (source.to_owned(), target.to_owned());
        if !entries.contains_key(&key) {
            ordered_keys.push(key.clone());
        }
        entries.insert(key, rec);
    }

    let mut jobs: Vec<(PathBuf, PathBuf)> = Vec::new();
    for key in ordered_keys.into_iter().rev() {
        if cancel.load(Ordering::Relaxed) {
            return Err("İptal edildi.".to_owned());
        }
        let rec = &entries[&key];
        if rec.get("state").and_then(|v| v.as_str()) == Some("rolled_back") {
            continue;
        }
        let old = PathBuf::from(&key.0);
        let new = PathBuf::from(&key.1);
        if old.exists() && !new.exists() {
            continue;
        }
        let digest = rec.get("sha256").and_then(|v| v.as_str()).unwrap_or("");
        if !hex_re.is_match(digest) {
            return Err(
                "Bu eski günlükte dosya özeti yok; otomatik geri alma güvenli değil.".to_owned(),
            );
        }
        if old.exists() || !new.is_file() {
            return Err(format!(
                "Dosyaların son konumu belirsiz; üzerine yazmadan işlem durduruldu: {}",
                new.display()
            ));
        }
        let actual_digest = sha256_file(&new).map_err(|e| e.to_string())?;
        if actual_digest != digest {
            return Err(format!(
                "İşlemden sonra dosya değişmiş; geri alınmadı: {}",
                new.display()
            ));
        }
        jobs.push((new, old));
    }

    let mut target_counts: HashMap<String, usize> = HashMap::new();
    for (_, tgt) in &jobs {
        let k = tgt.to_string_lossy().to_lowercase();
        *target_counts.entry(k).or_insert(0) += 1;
    }
    for (src, tgt) in &jobs {
        if !src.is_file() {
            return Err(format!("Kaynak bulunamadı: {}", src.display()));
        }
        let k = tgt.to_string_lossy().to_lowercase();
        if target_counts.get(&k).copied().unwrap_or(0) > 1 {
            return Err(format!("Aynı hedef birden fazla seçildi: {}", tgt.display()));
        }
        if tgt.exists() && src != tgt {
            return Err(format!("Hedef mevcut: {}", tgt.display()));
        }
    }

    Ok(jobs)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::media::remux::sha256_bytes;

    #[test]
    fn job_registry_tracks_cancellation_and_bounded_operation_log() {
        let reg = JobRegistry::new();
        assert_eq!(reg.snapshot().active_status, "Devam eden işlem yok.");

        let (id, tok) = reg.start_task("MKV taranıyor: Bölüm 1");
        assert!(!tok.load(Ordering::Acquire));
        assert_eq!(reg.snapshot().active_status, "MKV taranıyor: Bölüm 1");
        assert!(reg.cancel_task(&id));
        assert!(tok.load(Ordering::Acquire));

        reg.finish_task(&id, TaskState::Cancelled, "Kullanıcı tarafından durduruldu.");
        assert_eq!(reg.snapshot().active_status, "Devam eden işlem yok.");
        assert_eq!(reg.snapshot().entries[0].state, TaskState::Cancelled);
    }

    #[test]
    fn scans_remnants_plans_legacy_journal_undo_and_rejects_post_move_edits() {
        let tmp = std::env::temp_dir().join(format!(
            "mediasist_stage9_rec_{:x}",
            std::time::SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&tmp).unwrap();

        // 1. Remnant scan without mkvmerge classifies missing original vs existing original vs temp
        let b1 = tmp.join(".Film.2024.mkv.aabbccddeeff.backup");
        let t1 = tmp.join(".Film.2024.112233445566.temp.mkv");
        fs::write(&b1, b"nonempty").unwrap();
        fs::write(&t1, b"").unwrap();

        let cancel = AtomicBool::new(false);
        let findings = scan_recovery_candidates(&tmp, None, &cancel).unwrap();
        assert_eq!(findings.len(), 2);
        let b_find = findings.iter().find(|f| f.kind == "backup").unwrap();
        assert_eq!(b_find.status, "ORIJINAL EKSIK - YEDEK DOGRULANAMADI");
        let t_find = findings.iter().find(|f| f.kind == "temp.mkv").unwrap();
        assert_eq!(t_find.mkv_durumu, "GECERSIZ");

        // Write report CSV outside archive
        let rep_dir = tmp.join("raporlar");
        let csv_path = save_recovery_report_csv(&rep_dir, &findings).unwrap();
        assert!(csv_path.is_file());

        // 2. Legacy journal undo plan succeeds when untouched, fails when modified!
        let moved_file = tmp.join("YeniAd.mkv");
        let orig_file = tmp.join("EskiAd.mkv");
        let content = b"video-icerigi";
        fs::write(&moved_file, content).unwrap();
        let sha = sha256_bytes(content);

        let j_path = tmp.join("islem.jsonl");
        let line = serde_json::json!({
            "state": "committed",
            "source": orig_file.to_string_lossy(),
            "target": moved_file.to_string_lossy(),
            "sha256": sha,
        });
        fs::write(&j_path, format!("{line}\n")).unwrap();

        let jobs = plan_legacy_journal_undo(&j_path, &cancel).unwrap();
        assert_eq!(jobs, vec![(moved_file.clone(), orig_file.clone())]);

        // Modify moved file -> undo refused!
        fs::write(&moved_file, b"degisti").unwrap();
        assert!(plan_legacy_journal_undo(&j_path, &cancel).is_err());

        let _ = fs::remove_dir_all(&tmp);
    }

    #[test]
    #[ignore = "requires MEDIASIST_TEST_MKVMERGE_DIR and MEDIASIST_TEST_FFPROBE_DIR"]
    fn real_mkvmerge_backup_preview_and_hardlink_restore_preserves_backup_and_refuses_overwrite() {
        let ff_dir = PathBuf::from(std::env::var_os("MEDIASIST_TEST_FFPROBE_DIR").unwrap());
        let mkv_dir = PathBuf::from(std::env::var_os("MEDIASIST_TEST_MKVMERGE_DIR").unwrap());

        let tmp = std::env::temp_dir().join(format!(
            "mediasist_stage9_real_{:x}",
            std::time::SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&tmp).unwrap();

        let backup_file = tmp.join(".Kurtarma.Test.mkv.abcdef012345.backup");
        let status = Command::new(ff_dir.join("ffmpeg.exe"))
            .args([
                "-v", "error", "-y",
                "-f", "lavfi", "-i", "color=c=black:s=32x32:d=1:r=25",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-f", "matroska",
            ])
            .arg(&backup_file)
            .status()
            .unwrap();
        assert!(status.success());

        let cancel = AtomicBool::new(false);
        let findings = scan_recovery_candidates(&tmp, Some(&mkv_dir), &cancel).unwrap();
        assert_eq!(findings.len(), 1);
        assert_eq!(
            findings[0].status,
            "ORIJINAL EKSIK - KURTARMA ADAYI (ONAY GEREKLI)"
        );

        let plan = preview_backup_restore(&backup_file, Some(&mkv_dir), &cancel).unwrap();
        let restored = restore_backup(&plan, &cancel).unwrap();
        assert_eq!(restored, tmp.join("Kurtarma.Test.mkv"));
        assert!(backup_file.is_file()); // Backup preserved!
        assert_eq!(fs::read(&restored).unwrap(), fs::read(&backup_file).unwrap());

        // Second restore attempt fails closed because destination now exists!
        assert!(restore_backup(&plan, &cancel).is_err());

        let _ = fs::remove_dir_all(&tmp);
    }

    #[test]
    #[ignore = "requires MEDIASIST_TEST_PYTHON and the local Python source tree"]
    fn stage9_python_and_rust_recovery_scan_and_legacy_undo_plan_match() {
        let python = std::env::var_os("MEDIASIST_TEST_PYTHON").expect("set MEDIASIST_TEST_PYTHON");
        let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        let uygulama_dir = manifest_dir
            .parent()
            .and_then(|p| p.parent())
            .expect("workspace root")
            .join("uygulama");

        let tmp = std::env::temp_dir().join(format!(
            "mediasist_stage9_diff_{:x}",
            std::time::SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&tmp).unwrap();

        let b_empty = tmp.join(".Ornek.2024.mkv.123456abcdef.backup");
        let f_empty = tmp.join(".Ornek.2024.abcdef123456.failed.mkv");
        fs::write(&b_empty, b"").unwrap();
        fs::write(&f_empty, b"").unwrap();

        let cur = tmp.join("SonAd.mkv");
        let orig = tmp.join("IlkAd.mkv");
        let payload = b"ornek-medya-baytlari";
        fs::write(&cur, payload).unwrap();
        let sha = sha256_bytes(payload);
        let j_path = tmp.join("gecmis.jsonl");
        let line = serde_json::json!({
            "state": "committed",
            "source": orig.to_string_lossy(),
            "target": cur.to_string_lossy(),
            "sha256": sha,
        });
        fs::write(&j_path, format!("{line}\n")).unwrap();

        let py_script = r#"
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import KurtarmaV2, GecmisIslem

folder = Path(sys.argv[2])
findings = sorted(KurtarmaV2.scan(folder), key=lambda x: x["file"])
jobs = [[str(s), str(t)] for s, t in GecmisIslem.undo_plan(folder / "gecmis.jsonl")]
sys.stdout.buffer.write(json.dumps({"findings": findings, "jobs": jobs}, ensure_ascii=False).encode("utf-8"))
"#;
        let out = Command::new(python)
            .args(["-I", "-B", "-c", py_script])
            .arg(&uygulama_dir)
            .arg(&tmp)
            .output()
            .expect("run stage 9 python oracle");
        assert!(
            out.status.success(),
            "python stderr: {}",
            String::from_utf8_lossy(&out.stderr)
        );
        let oracle: serde_json::Value = serde_json::from_slice(&out.stdout).unwrap();

        let cancel = AtomicBool::new(false);
        let mut r_findings = scan_recovery_candidates(&tmp, None, &cancel).unwrap();
        r_findings.sort_by(|a, b| a.file.cmp(&b.file));
        assert_eq!(serde_json::to_value(&r_findings).unwrap(), oracle["findings"]);

        let r_jobs: Vec<Vec<String>> = plan_legacy_journal_undo(&j_path, &cancel)
            .unwrap()
            .into_iter()
            .map(|(s, t)| vec![s.to_string_lossy().into_owned(), t.to_string_lossy().into_owned()])
            .collect();
        assert_eq!(serde_json::to_value(r_jobs).unwrap(), oracle["jobs"]);

        let _ = fs::remove_dir_all(&tmp);
    }
}
