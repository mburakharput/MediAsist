/// Stage 10 – Validated preferences with unknown-key preservation & backup,
/// idempotent legacy user-data migration (`Yollar.py`), review session validation
/// (`IncelemeOturumu.py`), and Windows DPAPI credential storage (`PosterMotoru.py`).
use crate::{
    media::remux::{sha256_bytes, sha256_file},
    subtitle::model::exclusive_write_fsync,
};
use serde_json::{Map, Value};
#[cfg(test)]
use crate::media::remux::hex_encode;
#[cfg(test)]
use sha2::{Digest, Sha256};
use std::{
    collections::HashSet,
    fs,
    path::{Path, PathBuf},
};

pub const PAGES: &[&str] = &[
    "Arşiv Yöneticisi",
    "Arşiv & İsimlendirme",
    "İsimlendirme",
    "Arşiv Düzenleyici",
    "Altyazı Stüdyosu",
    "MKV Merkezi",
    "İşlem Merkezi",
    "Kurtarma Merkezi",
];
pub const LEGACY_USER_FOLDERS: &[&str] = &["Ayarlar", "Raporlar", "Oturumlar"];
const MAX_SESSION_BYTES: u64 = 50 * 1024 * 1024;

#[derive(Default, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct LegacyImportSummary {
    pub copied: usize,
    pub existing: usize,
    pub failed: usize,
}

/// Copies a user-selected legacy data tree to an existing application data root.
/// Source files are verified and each destination is published exclusively.
pub fn import_user_data(source: &Path, target: &Path) -> Result<LegacyImportSummary, String> {
    use crate::{
        archive::inventory,
        file_safety::{ExistingPathError, PublishError, copy_verified, ensure_destination_parent,
            inspect_existing, inspect_root, open_existing_file},
    };
    use std::sync::atomic::AtomicBool;

    let (source, _) = inspect_root(source).map_err(|_| "Eski veri klasörü açılamadı.")?;
    let (target, _) = inspect_root(target).map_err(|_| "Hedef veri klasörü açılamadı.")?;
    let source_key = fs::canonicalize(&source).unwrap_or_else(|_| source.clone()).to_string_lossy().to_lowercase();
    let target_key = fs::canonicalize(&target).unwrap_or_else(|_| target.clone()).to_string_lossy().to_lowercase();
    if Path::new(&source_key).starts_with(&target_key) || Path::new(&target_key).starts_with(&source_key) {
        return Err("Kaynak ve hedef ayrı veri klasörleri olmalı.".into());
    }
    let mut summary = LegacyImportSummary::default();
    let cancel = AtomicBool::new(false);
    let mut found_folder = false;
    for &folder in LEGACY_USER_FOLDERS {
        match inspect_existing(&source, folder) {
            Ok(metadata) if metadata.is_dir() => found_folder = true,
            Err(ExistingPathError::Io { source, .. }) if source.kind() == std::io::ErrorKind::NotFound => continue,
            _ => {
                summary.failed += 1;
                continue;
            }
        }
        let Ok(files) = inventory(&source.join(folder), &cancel) else {
            summary.failed += 1;
            continue;
        };
        summary.failed += files.issues.len();
        for entry in files.entries {
            let relative = format!("{folder}/{}", entry.relative);
            let copy = (|| {
                ensure_destination_parent(&target, &relative).map_err(PublishError::Path)?;
                let expected = open_existing_file(&source, &relative).map_err(PublishError::Path)?
                    .fingerprint(&cancel).map_err(PublishError::Source)?;
                copy_verified(&source, &relative, &target, &relative, &expected, &cancel)
            })();
            match copy {
                Ok(()) => summary.copied += 1,
                Err(PublishError::Path(ExistingPathError::DestinationExists(_))) => summary.existing += 1,
                Err(_) => summary.failed += 1,
            }
        }
    }
    if !found_folder && summary.failed == 0 {
        return Err("Seçilen klasörde Ayarlar, Raporlar veya Oturumlar bulunamadı.".into());
    }
    Ok(summary)
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct AppPreferences {
    pub theme: String,
    pub window: String,
    pub start_page: String,
    pub recursive: bool,
    pub poster_auto: bool,
    pub subtitle_tags: bool,
    pub mkv_log: bool,
    pub mkv_backup: bool,
    pub delete_source_archives: bool,
    pub archive_cleanup_mode: String,
    pub ui_font_size: String,
    pub subtitle_preview_size: String,
    pub subtitle_preview_contrast: bool,
    pub archive_root: String,
    pub last_width: i64,
    pub last_height: i64,
    pub last_maximized: bool,
    #[serde(flatten)]
    pub unknown_fields: Map<String, Value>,
}

impl Default for AppPreferences {
    fn default() -> Self {
        Self {
            theme: "Açık".to_owned(),
            window: "Kompakt".to_owned(),
            start_page: "İsimlendirme".to_owned(),
            recursive: true,
            poster_auto: false,
            subtitle_tags: true,
            mkv_log: false,
            mkv_backup: false,
            delete_source_archives: true,
            archive_cleanup_mode: "permanent".to_owned(),
            ui_font_size: "Normal".to_owned(),
            subtitle_preview_size: "Normal".to_owned(),
            subtitle_preview_contrast: true,
            archive_root: String::new(),
            last_width: 1180,
            last_height: 760,
            last_maximized: false,
            unknown_fields: Map::new(),
        }
    }
}

const KNOWN_PREF_KEYS: &[&str] = &[
    "theme",
    "window",
    "start_page",
    "recursive",
    "poster_auto",
    "subtitle_tags",
    "mkv_log",
    "mkv_backup",
    "delete_source_archives",
    "archive_cleanup_mode",
    "ui_font_size",
    "subtitle_preview_size",
    "subtitle_preview_contrast",
    "archive_root",
    "last_width",
    "last_height",
    "last_maximized",
];

/// Validate preference values against `UygulamaAyarlari.py::clean()` while preserving
/// unknown keys safely (`FEATURE_INVENTORY.md` SET-01).
pub fn clean_preferences(raw: &Value) -> AppPreferences {
    let mut pref = AppPreferences::default();
    let Some(obj) = raw.as_object() else {
        return pref;
    };

    if let Some(t) = obj.get("theme").and_then(|v| v.as_str())
        && matches!(t, "Açık" | "Koyu")
    {
        pref.theme = t.to_owned();
    }
    if let Some(w) = obj.get("window").and_then(|v| v.as_str())
        && matches!(w, "Dar" | "Kompakt" | "Geniş" | "Ekranı kapla" | "Son boyutu hatırla")
    {
        pref.window = w.to_owned();
    }
    if let Some(sp) = obj.get("start_page").and_then(|v| v.as_str())
        && PAGES.contains(&sp)
    {
        pref.start_page = sp.to_owned();
    }
    if let Some(uf) = obj.get("ui_font_size").and_then(|v| v.as_str())
        && matches!(uf, "Küçük" | "Normal" | "Büyük")
    {
        pref.ui_font_size = uf.to_owned();
    }
    if let Some(sps) = obj.get("subtitle_preview_size").and_then(|v| v.as_str())
        && matches!(sps, "Normal" | "Büyük" | "Çok büyük")
    {
        pref.subtitle_preview_size = sps.to_owned();
    }

    if let Some(b) = obj.get("recursive").and_then(|v| v.as_bool()) {
        pref.recursive = b;
    }
    if let Some(b) = obj.get("poster_auto").and_then(|v| v.as_bool()) {
        pref.poster_auto = b;
    }
    if let Some(b) = obj.get("subtitle_tags").and_then(|v| v.as_bool()) {
        pref.subtitle_tags = b;
    }
    if let Some(b) = obj.get("mkv_log").and_then(|v| v.as_bool()) {
        pref.mkv_log = b;
    }
    if let Some(b) = obj.get("mkv_backup").and_then(|v| v.as_bool()) {
        pref.mkv_backup = b;
    }
    if let Some(b) = obj.get("delete_source_archives").and_then(|v| v.as_bool()) {
        pref.delete_source_archives = b;
    }
    if let Some(m) = obj.get("archive_cleanup_mode").and_then(|v| v.as_str())
        && matches!(m, "permanent" | "recycle")
    {
        pref.archive_cleanup_mode = m.to_owned();
    }
    if let Some(b) = obj
        .get("subtitle_preview_contrast")
        .and_then(|v| v.as_bool())
    {
        pref.subtitle_preview_contrast = b;
    }
    if let Some(b) = obj.get("last_maximized").and_then(|v| v.as_bool()) {
        pref.last_maximized = b;
    }

    if let Some(ar) = obj.get("archive_root").and_then(|v| v.as_str()) {
        pref.archive_root = ar.chars().take(2048).collect();
    }
    if let Some(w) = obj.get("last_width").and_then(|v| v.as_i64()) {
        pref.last_width = w.clamp(960, 4000);
    }
    if let Some(h) = obj.get("last_height").and_then(|v| v.as_i64()) {
        pref.last_height = h.clamp(620, 2500);
    }

    for (k, v) in obj {
        if !KNOWN_PREF_KEYS.contains(&k.as_str()) {
            pref.unknown_fields.insert(k.clone(), v.clone());
        }
    }

    pref
}

/// Read `(delete_source_archives, archive_cleanup_mode)` from `Ayarlar/uygulama.json`.
pub fn read_archive_cleanup_prefs(app_local_data: &Path) -> (bool, String) {
    let path = app_local_data.join("Ayarlar").join("uygulama.json");
    if !path.is_file() {
        return (true, "permanent".to_owned());
    }
    let prefs = load_preferences(&path);
    (prefs.delete_source_archives, prefs.archive_cleanup_mode)
}

/// Send a single file to the Windows Recycle Bin (no prompt, no error dialog).
pub fn send_file_to_recycle_bin(path: &Path) -> std::io::Result<()> {
    #[cfg(windows)]
    {
        use std::os::windows::ffi::OsStrExt;
        #[repr(C)]
        struct ShFileOpStructW {
            hwnd: *mut core::ffi::c_void,
            w_func: u32,
            p_from: *const u16,
            p_to: *const u16,
            f_flags: u16,
            f_any_operations_aborted: i32,
            h_name_mappings: *mut core::ffi::c_void,
            lpsz_progress_title: *const u16,
        }
        #[link(name = "shell32")]
        unsafe extern "system" {
            fn SHFileOperationW(lp_file_op: *mut ShFileOpStructW) -> i32;
        }
        const FO_DELETE: u32 = 3;
        const FOF_SILENT: u16 = 0x0004;
        const FOF_NOCONFIRMATION: u16 = 0x0010;
        const FOF_ALLOWUNDO: u16 = 0x0040;
        const FOF_NOERRORUI: u16 = 0x0400;
        let mut from: Vec<u16> = path.as_os_str().encode_wide().collect();
        from.push(0);
        from.push(0);
        let mut op = ShFileOpStructW {
            hwnd: std::ptr::null_mut(),
            w_func: FO_DELETE,
            p_from: from.as_ptr(),
            p_to: std::ptr::null(),
            f_flags: FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI,
            f_any_operations_aborted: 0,
            h_name_mappings: std::ptr::null_mut(),
            lpsz_progress_title: std::ptr::null(),
        };
        let code = unsafe { SHFileOperationW(&mut op) };
        if code != 0 || op.f_any_operations_aborted != 0 {
            return Err(std::io::Error::other(format!("SHFileOperationW failed: {code}")));
        }
        Ok(())
    }
    #[cfg(not(windows))]
    {
        fs::remove_file(path)
    }
}

/// Remove a verified source archive according to the user's Settings preference.
/// Returns `Ok(true)` if the archive was removed/recycled, `Ok(false)` if skipped.
pub fn cleanup_source_archive_if_enabled(
    path: &Path,
    delete_enabled: bool,
    mode: &str,
) -> std::io::Result<bool> {
    if !delete_enabled || !path.is_file() {
        return Ok(false);
    }
    if mode == "recycle" {
        send_file_to_recycle_bin(path)?;
    } else {
        fs::remove_file(path)?;
    }
    Ok(true)
}

/// Compute initial window dimensions matching `UygulamaAyarlari.py::startup_size()`.
pub fn startup_window_size(pref: &AppPreferences, area_width: i64, area_height: i64) -> (i64, i64) {
    let (w, h) = match pref.window.as_str() {
        "Dar" => (1024, 720),
        "Geniş" => (1360, 860),
        "Son boyutu hatırla" => (pref.last_width, pref.last_height),
        _ => (1180, 760),
    };
    (w.min(area_width), h.min(400.max(area_height - 32)))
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

/// Load `uygulama.json`; returns defaults if missing or malformed without overwriting the file!
pub fn load_preferences(path: &Path) -> AppPreferences {
    if is_symlink_or_reparse(path) {
        return AppPreferences::default();
    }
    let Ok(raw_text) = fs::read_to_string(path) else {
        return AppPreferences::default();
    };
    let stripped = raw_text.strip_prefix('\u{feff}').unwrap_or(&raw_text);
    let Ok(val) = serde_json::from_str::<Value>(stripped) else {
        return AppPreferences::default();
    };
    clean_preferences(&val)
}

/// Atomically save cleaned preferences while preserving unknown keys from any existing valid JSON
/// and keeping a `.bak` backup for rollback safety.
pub fn save_preferences_atomic(path: &Path, input: &Value) -> Result<AppPreferences, String> {
    if is_symlink_or_reparse(path) {
        return Err("Ayarlar dosyası sembolik bağlantı olamaz.".to_owned());
    }
    if let Some(parent) = path.parent() {
        if is_symlink_or_reparse(parent) {
            return Err("Ayarlar klasörü sembolik bağlantı olamaz.".to_owned());
        }
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }

    let mut merged = Map::new();
    if path.is_file()
        && let Ok(existing_raw) = fs::read_to_string(path)
        && let Ok(Value::Object(existing_obj)) =
            serde_json::from_str::<Value>(existing_raw.strip_prefix('\u{feff}').unwrap_or(&existing_raw))
    {
        for (k, v) in existing_obj {
            if !KNOWN_PREF_KEYS.contains(&k.as_str()) {
                merged.insert(k, v);
            }
        }
    }
    if let Some(in_obj) = input.as_object() {
        for (k, v) in in_obj {
            merged.insert(k.clone(), v.clone());
        }
    }

    let cleaned = clean_preferences(&Value::Object(merged));
    let payload = serde_json::to_vec_pretty(&cleaned).map_err(|e| e.to_string())?;

    let parent = path.parent().unwrap_or_else(|| Path::new("."));
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let temp = parent.join(format!(".uygulama-{nanos:x}.tmp"));
    let backup = path.with_extension("json.bak");
    let backup_temp = parent.join(format!(".uygulama-backup-{nanos:x}.tmp"));

    let res = (|| -> Result<AppPreferences, String> {
        exclusive_write_fsync(&temp, &payload).map_err(|e| e.to_string())?;
        if path.is_file() {
            if is_symlink_or_reparse(&backup) {
                return Err("Ayarlar yedeği sembolik bağlantı olamaz.".to_owned());
            }
            let previous = fs::read(path).map_err(|error| error.to_string())?;
            exclusive_write_fsync(&backup_temp, &previous).map_err(|error| error.to_string())?;
            fs::rename(&backup_temp, &backup).map_err(|error| error.to_string())?;
        }
        fs::rename(&temp, path).map_err(|e| e.to_string())?;
        Ok(cleaned)
    })();
    let _ = fs::remove_file(&temp);
    let _ = fs::remove_file(&backup_temp);
    res
}

// ---------------------------------------------------------------------------
// Yollar.py::_copy_legacy_settings parity: idempotent, non-overwriting migration
// ---------------------------------------------------------------------------

/// Copy only `Ayarlar`, `Raporlar`, `Oturumlar` from `source` to `target` without
/// deleting originals or overwriting existing files (`Yollar.py::_copy_legacy_settings`).
pub fn migrate_legacy_user_data(source: &Path, target: &Path) -> Result<usize, String> {
    if is_symlink_or_reparse(source) || is_symlink_or_reparse(target) {
        return Err("Veri klasörü sembolik bağlantı olamaz.".to_owned());
    }
    fs::create_dir_all(target).map_err(|e| e.to_string())?;
    let src_canon = fs::canonicalize(source).unwrap_or_else(|_| source.to_path_buf());
    let tgt_canon = fs::canonicalize(target).unwrap_or_else(|_| target.to_path_buf());
    if src_canon.to_string_lossy().to_lowercase() == tgt_canon.to_string_lossy().to_lowercase() {
        return Ok(0);
    }

    let mut copied_count = 0usize;
    for &folder_name in LEGACY_USER_FOLDERS {
        let old_dir = source.join(folder_name);
        if !old_dir.is_dir() || is_symlink_or_reparse(&old_dir) {
            continue;
        }
        let mut stack = vec![old_dir];
        while let Some(dir) = stack.pop() {
            let Ok(entries) = fs::read_dir(&dir) else {
                continue;
            };
            let mut dirs = Vec::new();
            let mut files = Vec::new();
            for entry in entries.flatten() {
                let p = entry.path();
                if is_symlink_or_reparse(&p) {
                    continue;
                }
                if p.is_dir() {
                    dirs.push(p);
                } else if p.is_file() {
                    files.push(p);
                }
            }
            dirs.sort();
            files.sort();
            for d in dirs.into_iter().rev() {
                stack.push(d);
            }

            for item in files {
                let Ok(rel) = item.strip_prefix(source) else {
                    continue;
                };
                let destination = target.join(rel);
                if destination.exists() || is_symlink_or_reparse(&destination) {
                    continue;
                }
                let Some(dest_parent) = destination.parent() else {
                    continue;
                };
                fs::create_dir_all(dest_parent).map_err(|e| e.to_string())?;
                if is_symlink_or_reparse(dest_parent) {
                    continue;
                }

                let data = fs::read(&item).map_err(|e| e.to_string())?;
                let nanos = std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .unwrap_or_default()
                    .as_nanos();
                let temp = dest_parent.join(format!(".migration-{nanos:x}.tmp"));
                let write_res = (|| -> Result<bool, String> {
                    exclusive_write_fsync(&temp, &data).map_err(|e| e.to_string())?;
                    if destination.exists() {
                        return Ok(false);
                    }
                    match fs::rename(&temp, &destination) {
                        Ok(()) => Ok(true),
                        Err(_) if destination.exists() => Ok(false),
                        Err(e) => Err(e.to_string()),
                    }
                })();
                let _ = fs::remove_file(&temp);
                if write_res? {
                    copied_count += 1;
                }
            }
        }
    }

    Ok(copied_count)
}

// ---------------------------------------------------------------------------
// IncelemeOturumu.py parity: ruleset digest & session validation/persistence
// ---------------------------------------------------------------------------

#[cfg(test)]
pub const RULESET_FILES: &[&str] = &[
    "OnarmaOnizleme.py",
    "IslemUyarlari.py",
    "SrtBicimi.py",
    "Sozluk/tdk_dogrulanmis_sapka.json",
    "Sozluk/tdk_sozcuk_dizini.json",
];

/// Exact SHA-256 ruleset fingerprint matching `IncelemeOturumu.py::ruleset_id()`.
#[cfg(test)]
pub fn compute_ruleset_id(uygulama_dir: &Path) -> Result<String, String> {
    let mut hasher = Sha256::new();
    for rel in RULESET_FILES {
        let bytes = fs::read(uygulama_dir.join(rel))
            .map_err(|e| format!("Kural dosyası okunamadı ({rel}): {e}"))?;
        hasher.update(&bytes);
    }
    Ok(hex_encode(hasher.finalize().as_slice()))
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct SessionProposalRecord {
    pub cue: usize,
    pub category: String,
    pub phrase: String,
    pub choices: Vec<String>,
    pub start: i64,
    pub end: i64,
    pub decision: String,
    pub replacement: String,
    pub note: String,
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct SessionReviewEntry {
    pub source: String,
    pub sha256: String,
    pub proposals: Vec<SessionProposalRecord>,
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ValidatedSession {
    pub kind: String,
    pub version: u32,
    pub ruleset: String,
    pub cursor: Option<[usize; 2]>,
    pub draft: String,
    pub visited: Vec<[usize; 2]>,
    pub finished: bool,
    pub legacy: bool,
    pub reviews: Vec<SessionReviewEntry>,
}

/// Validate and load a `.inceleme.json` review session against `expected_ruleset` and live SRT hashes.
/// Mirrors `IncelemeOturumu.py::load_session()`.
pub fn load_and_validate_session(
    session_path: &Path,
    expected_ruleset: &str,
) -> Result<ValidatedSession, String> {
    if is_symlink_or_reparse(session_path) || !session_path.is_file() {
        return Err("Geçersiz inceleme dosyası.".to_owned());
    }
    let meta = fs::metadata(session_path).map_err(|e| e.to_string())?;
    if meta.len() > MAX_SESSION_BYTES {
        return Err("İnceleme dosyası beklenenden büyük.".to_owned());
    }
    let raw = fs::read_to_string(session_path)
        .map_err(|_| "Geçersiz inceleme dosyası.".to_owned())?;
    let stripped = raw.strip_prefix('\u{feff}').unwrap_or(&raw);
    let payload: Value =
        serde_json::from_str(stripped).map_err(|_| "Geçersiz inceleme dosyası.".to_owned())?;
    let Some(obj) = payload.as_object() else {
        return Err("Geçersiz inceleme dosyası.".to_owned());
    };

    // Legacy `{kararlar, kaynak, sha256}` detection
    if obj.contains_key("kararlar") && obj.contains_key("kaynak") {
        let src = obj
            .get("kaynak")
            .and_then(|v| v.as_str())
            .ok_or_else(|| "Eski oturum kaynağı eksik.".to_owned())?;
        let sha = obj
            .get("sha256")
            .and_then(|v| v.as_str())
            .ok_or_else(|| "Eski oturum özeti eksik.".to_owned())?;
        let src_path = Path::new(src);
        if !src_path
            .extension()
            .is_some_and(|e| e.eq_ignore_ascii_case("srt"))
            || !src_path.is_file()
        {
            return Err(format!("Kaynak SRT bulunamadı: {src}"));
        }
        let actual_sha = sha256_file(src_path).map_err(|e| e.to_string())?;
        if actual_sha != sha {
            return Err("Kaynak SRT değişmiş veya farklı dosya seçilmiş.".to_owned());
        }
        return Ok(ValidatedSession {
            kind: "dizi_inceleme_oturumu".to_owned(),
            version: 1,
            ruleset: expected_ruleset.to_owned(),
            cursor: None,
            draft: String::new(),
            visited: Vec::new(),
            finished: false,
            legacy: true,
            reviews: vec![SessionReviewEntry {
                source: src.to_owned(),
                sha256: sha.to_owned(),
                proposals: Vec::new(),
            }],
        });
    }

    if obj.get("kind").and_then(|v| v.as_str()) != Some("dizi_inceleme_oturumu")
        || obj.get("version").and_then(|v| v.as_u64()) != Some(1)
    {
        return Err("Bu dosya desteklenen bir inceleme oturumu değil.".to_owned());
    }
    if obj.get("ruleset").and_then(|v| v.as_str()) != Some(expected_ruleset) {
        return Err(
            "İnceleme farklı düzeltme kurallarıyla kaydedilmiş. Kaynak SRT’yi yeniden denetleyin; eski kararlar otomatik uygulanmadı."
                .to_owned(),
        );
    }

    let entries = obj
        .get("reviews")
        .and_then(|v| v.as_array())
        .filter(|a| !a.is_empty())
        .ok_or_else(|| "Oturumda SRT kaydı yok.".to_owned())?;

    let expected_prop_keys: HashSet<&str> = [
        "cue",
        "category",
        "phrase",
        "choices",
        "start",
        "end",
        "decision",
        "replacement",
        "note",
    ]
    .into_iter()
    .collect();

    let mut reviews = Vec::with_capacity(entries.len());
    for entry in entries {
        let Some(e_obj) = entry.as_object() else {
            return Err("Geçersiz inceleme kaydı.".to_owned());
        };
        let source = e_obj
            .get("source")
            .and_then(|v| v.as_str())
            .ok_or_else(|| "Oturumdaki kaynak eksik.".to_owned())?;
        let sha256 = e_obj
            .get("sha256")
            .and_then(|v| v.as_str())
            .ok_or_else(|| "Oturumdaki SHA-256 eksik.".to_owned())?;
        let src_path = Path::new(source);
        if !src_path
            .extension()
            .is_some_and(|e| e.eq_ignore_ascii_case("srt"))
        {
            return Err("Oturumdaki kaynak bir SRT dosyası olmalı.".to_owned());
        }
        if !src_path.is_file() || is_symlink_or_reparse(src_path) {
            return Err(format!("Kaynak SRT bulunamadı: {source}"));
        }
        let src_bytes = fs::read(src_path).map_err(|e| e.to_string())?;
        if sha256_bytes(&src_bytes) != sha256 {
            let name = src_path
                .file_name()
                .and_then(|n| n.to_str())
                .unwrap_or("altyazi.srt");
            return Err(format!(
                "Kaynak SRT değişmiş veya farklı dosya seçilmiş. Eski kararlar uygulanmadı: {name}"
            ));
        }

        let prop_arr = e_obj
            .get("proposals")
            .and_then(|v| v.as_array())
            .ok_or_else(|| "Öneri listesi eksik.".to_owned())?;

        let mut seen_dups = HashSet::new();
        let mut proposals = Vec::with_capacity(prop_arr.len());
        for rec in prop_arr {
            let Some(r_obj) = rec.as_object() else {
                return Err("İnceleme önerisi eksik veya bozuk.".to_owned());
            };
            let actual_keys: HashSet<&str> = r_obj.keys().map(String::as_str).collect();
            if actual_keys != expected_prop_keys {
                return Err("İnceleme önerisi eksik veya bozuk.".to_owned());
            }
            let p: SessionProposalRecord = serde_json::from_value(rec.clone())
                .map_err(|_| "İnceleme önerisi eksik veya bozuk.".to_owned())?;
            if !matches!(
                p.decision.as_str(),
                "Kabul" | "Reddet" | "Beklet" | "Otomatik"
            ) {
                return Err("Geçersiz inceleme kararı.".to_owned());
            }
            if !((p.start == -1 && p.end == -1) || (0 <= p.start && p.start <= p.end)) {
                return Err("Geçersiz öneri aralığı.".to_owned());
            }
            let dup_key = (
                p.cue,
                p.category.clone(),
                p.phrase.clone(),
                p.start,
                p.end,
                p.choices.clone(),
            );
            if !seen_dups.insert(dup_key) {
                return Err("Oturumda yinelenen öneri var.".to_owned());
            }
            proposals.push(p);
        }

        reviews.push(SessionReviewEntry {
            source: source.to_owned(),
            sha256: sha256.to_owned(),
            proposals,
        });
    }

    let valid_point = |pt: &Value| -> Option<[usize; 2]> {
        let arr = pt.as_array()?;
        if arr.len() != 2 {
            return None;
        }
        let r = arr[0].as_u64()? as usize;
        let p = arr[1].as_u64()? as usize;
        if r < reviews.len() && p < reviews[r].proposals.len() {
            Some([r, p])
        } else {
            None
        }
    };

    let cursor = match obj.get("cursor") {
        None | Some(Value::Null) => None,
        Some(v) => Some(valid_point(v).ok_or_else(|| "Son inceleme konumu geçersiz.".to_owned())?),
    };

    let draft = match obj.get("draft") {
        None => String::new(),
        Some(Value::String(s)) => s.clone(),
        _ => return Err("İnceleme ilerleme bilgisi geçersiz.".to_owned()),
    };

    let mut visited = Vec::new();
    if let Some(vis_val) = obj.get("visited") {
        let Some(vis_arr) = vis_val.as_array() else {
            return Err("İnceleme ilerleme bilgisi geçersiz.".to_owned());
        };
        for item in vis_arr {
            let pt =
                valid_point(item).ok_or_else(|| "İnceleme ilerleme bilgisi geçersiz.".to_owned())?;
            visited.push(pt);
        }
    }

    let finished = obj
        .get("finished")
        .and_then(|v| v.as_bool())
        .unwrap_or(false);

    Ok(ValidatedSession {
        kind: "dizi_inceleme_oturumu".to_owned(),
        version: 1,
        ruleset: expected_ruleset.to_owned(),
        cursor,
        draft,
        visited,
        finished,
        legacy: false,
        reviews,
    })
}

/// Atomically write a review session JSON file (`IncelemeOturumu.py::save_session()`).
pub fn save_session_atomic(path: &Path, session: &ValidatedSession) -> Result<PathBuf, String> {
    if session.reviews.is_empty() {
        return Err("Kaydedilecek inceleme yok.".to_owned());
    }
    let Some(parent) = path.parent() else {
        return Err("Geçersiz oturum yolu.".to_owned());
    };
    fs::create_dir_all(parent).map_err(|e| e.to_string())?;

    let payload = serde_json::json!({
        "kind": "dizi_inceleme_oturumu",
        "version": 1,
        "ruleset": session.ruleset,
        "saved_at": chrono::Local::now().format("%Y-%m-%dT%H:%M:%S").to_string(),
        "cursor": session.cursor,
        "draft": session.draft,
        "visited": session.visited,
        "finished": session.finished,
        "reviews": session.reviews,
    });
    let bytes = serde_json::to_vec_pretty(&payload).map_err(|e| e.to_string())?;
    let stem = path
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("Inceleme");
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let temp = parent.join(format!(".{stem}_{nanos:x}.tmp"));
    let res = (|| {
        exclusive_write_fsync(&temp, &bytes).map_err(|e| e.to_string())?;
        fs::rename(&temp, path).map_err(|e| e.to_string())
    })();
    let _ = fs::remove_file(&temp);
    res?;
    Ok(path.to_path_buf())
}

// ---------------------------------------------------------------------------
// PosterMotoru.py::save_token / load_token parity: Windows DPAPI (`Crypt32.dll`)
// ---------------------------------------------------------------------------

#[cfg(windows)]
#[repr(C)]
struct CryptoApiBlob {
    cb_data: u32,
    pb_data: *mut u8,
}

#[cfg(windows)]
#[link(name = "crypt32")]
unsafe extern "system" {
    fn CryptProtectData(
        data_in: *const CryptoApiBlob,
        data_descr: *const u16,
        optional_entropy: *const CryptoApiBlob,
        reserved: *mut core::ffi::c_void,
        prompt_struct: *const core::ffi::c_void,
        flags: u32,
        data_out: *mut CryptoApiBlob,
    ) -> i32;

    fn CryptUnprotectData(
        data_in: *const CryptoApiBlob,
        data_descr: *mut *mut u16,
        optional_entropy: *const CryptoApiBlob,
        reserved: *mut core::ffi::c_void,
        prompt_struct: *const core::ffi::c_void,
        flags: u32,
        data_out: *mut CryptoApiBlob,
    ) -> i32;
}

#[cfg(windows)]
unsafe extern "system" {
    fn LocalFree(hmem: *mut core::ffi::c_void) -> *mut core::ffi::c_void;
}

/// Encrypt a credential string under the current Windows user account via DPAPI
/// and save atomically (`PosterMotoru.py::save_token`). Never logs plaintext.
#[cfg(windows)]
pub fn dpapi_save_token(path: &Path, token: &str) -> Result<(), String> {
    use std::os::windows::ffi::OsStrExt;
    if is_symlink_or_reparse(path) {
        return Err("Anahtar dosyası sembolik bağlantı olamaz.".to_owned());
    }
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|_| "Anahtar klasörü oluşturulamadı.".to_owned())?;
    }

    let mut plain = token.as_bytes().to_vec();
    let in_blob = CryptoApiBlob {
        cb_data: plain.len() as u32,
        pb_data: plain.as_mut_ptr(),
    };
    let mut descr: Vec<u16> = std::ffi::OsStr::new("MediAsist TMDB")
        .encode_wide()
        .collect();
    descr.push(0);
    let mut out_blob = CryptoApiBlob {
        cb_data: 0,
        pb_data: std::ptr::null_mut(),
    };

    let ok = unsafe {
        CryptProtectData(
            &in_blob,
            descr.as_ptr(),
            std::ptr::null(),
            std::ptr::null_mut(),
            std::ptr::null(),
            0,
            &mut out_blob,
        )
    };
    plain.fill(0);
    if ok == 0 || out_blob.pb_data.is_null() {
        return Err("Windows DPAPI koruması başarısız oldu.".to_owned());
    }

    let encrypted =
        unsafe { std::slice::from_raw_parts(out_blob.pb_data, out_blob.cb_data as usize).to_vec() };
    unsafe {
        LocalFree(out_blob.pb_data.cast());
    }

    let parent = path.parent().unwrap_or_else(|| Path::new("."));
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let temp = parent.join(format!(".token-{nanos:x}.tmp"));
    let res = (|| {
        exclusive_write_fsync(&temp, &encrypted)
            .map_err(|_| "Anahtar dosyası yazılamadı.".to_owned())?;
        fs::rename(&temp, path).map_err(|_| "Anahtar dosyası güncellenemedi.".to_owned())
    })();
    let _ = fs::remove_file(&temp);
    res
}

/// Decrypt a DPAPI-protected token file; returns empty string on any error (`PosterMotoru.py::load_token`).
#[cfg(windows)]
pub fn dpapi_load_token(path: &Path) -> String {
    use std::io::Read;
    const MAX_ENCRYPTED_BYTES: u64 = 128 * 1024;
    if is_symlink_or_reparse(path) || !path.is_file() {
        return String::new();
    }
    let Ok(file) = fs::File::open(path) else {
        return String::new();
    };
    let mut encrypted = Vec::new();
    if file.take(MAX_ENCRYPTED_BYTES + 1).read_to_end(&mut encrypted).is_err()
        || encrypted.is_empty() || encrypted.len() as u64 > MAX_ENCRYPTED_BYTES {
        return String::new();
    }
    let in_blob = CryptoApiBlob {
        cb_data: encrypted.len() as u32,
        pb_data: encrypted.as_mut_ptr(),
    };
    let mut out_blob = CryptoApiBlob {
        cb_data: 0,
        pb_data: std::ptr::null_mut(),
    };
    let ok = unsafe {
        CryptUnprotectData(
            &in_blob,
            std::ptr::null_mut(),
            std::ptr::null(),
            std::ptr::null_mut(),
            std::ptr::null(),
            0,
            &mut out_blob,
        )
    };
    if ok == 0 || out_blob.pb_data.is_null() {
        return String::new();
    }
    let raw =
        unsafe { std::slice::from_raw_parts(out_blob.pb_data, out_blob.cb_data as usize).to_vec() };
    unsafe {
        std::ptr::write_bytes(out_blob.pb_data, 0, out_blob.cb_data as usize);
        LocalFree(out_blob.pb_data.cast());
    }
    String::from_utf8(raw).unwrap_or_default()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn protected_keys_replace_only_the_chosen_service_and_reject_oversized_blobs() {
        let folder = crate::file_safety::tests::TestDirectory::new();
        let tmdb = folder.0.join("tmdb.dpapi");
        let omdb = folder.0.join("omdb.dpapi");
        dpapi_save_token(&tmdb, "test-tmdb").unwrap();
        dpapi_save_token(&omdb, "test-omdb").unwrap();
        let other_file = fs::read(&omdb).unwrap();
        dpapi_save_token(&tmdb, "rotated-tmdb").unwrap();
        assert_eq!(dpapi_load_token(&tmdb), "rotated-tmdb");
        assert!(!fs::read(&tmdb).unwrap().windows(12).any(|part| part == b"rotated-tmdb"));
        assert_eq!(fs::read(&omdb).unwrap(), other_file);
        assert_eq!(dpapi_load_token(&omdb), "test-omdb");
        fs::write(&omdb, vec![0; 128 * 1024 + 1]).unwrap();
        assert!(dpapi_load_token(&omdb).is_empty());
    }

    #[test]
    fn imports_selected_legacy_tree_without_overwriting_or_recopying_files() {
        let source = crate::file_safety::tests::TestDirectory::new();
        let target = crate::file_safety::tests::TestDirectory::new();
        for folder in ["Ayarlar", "Raporlar/nested", "Oturumlar", "Diger"] {
            fs::create_dir_all(source.0.join(folder)).unwrap();
        }
        fs::create_dir_all(target.0.join("Ayarlar")).unwrap();
        fs::write(source.0.join("Ayarlar/uygulama.json"), b"legacy").unwrap();
        fs::write(source.0.join("Raporlar/nested/rapor.csv"), b"report").unwrap();
        fs::write(source.0.join("Oturumlar/ornek.json"), b"session").unwrap();
        fs::write(source.0.join("Diger/unrelated.txt"), b"unrelated").unwrap();
        fs::write(target.0.join("Ayarlar/uygulama.json"), b"current").unwrap();
        let first = import_user_data(&source.0, &target.0).unwrap();
        assert_eq!((first.copied, first.existing, first.failed), (2, 1, 0));
        let again = import_user_data(&source.0, &target.0).unwrap();
        assert_eq!((again.copied, again.existing, again.failed), (0, 3, 0));
        assert_eq!(fs::read(source.0.join("Ayarlar/uygulama.json")).unwrap(), b"legacy");
        assert_eq!(fs::read(target.0.join("Ayarlar/uygulama.json")).unwrap(), b"current");
        assert_eq!(fs::read(target.0.join("Raporlar/nested/rapor.csv")).unwrap(), b"report");
        assert_eq!(fs::read(target.0.join("Oturumlar/ornek.json")).unwrap(), b"session");
        assert!(!target.0.join("Diger").exists());
        assert!(import_user_data(&source.0, &source.0).is_err());
    }

    #[test]
    fn native_import_preserves_settings_dpapi_cache_profiles_and_stale_session() {
        let source = crate::file_safety::tests::TestDirectory::new();
        let target = crate::file_safety::tests::TestDirectory::new();
        for folder in ["Ayarlar", "Raporlar", "Oturumlar"] {
            fs::create_dir_all(source.0.join(folder)).unwrap();
        }
        let prefs = serde_json::json!({"theme":"Koyu", "recursive":false, "future_flag":true});
        fs::write(source.0.join("Ayarlar/uygulama.json"), serde_json::to_vec(&prefs).unwrap()).unwrap();
        // Same filenames and Windows DPAPI format used by the archived installed application.
        for service in ["tmdb", "omdb"] {
            dpapi_save_token(&source.0.join(format!("Ayarlar/{service}.dpapi")), &format!("synthetic-{service}")).unwrap();
        }
        let cache = br#"{"version":1,"records":{}}"#;
        let profiles = r#"{"Film":{"fields":["title","year"],"separator":".","folder":"Klasörleme yok"}}"#;
        // Use UTF-8 strings for fixtures containing Turkish text.
        fs::write(source.0.join("Ayarlar/arsiv_analiz.json"), cache).unwrap();
        fs::write(source.0.join("Ayarlar/profiller.json"), profiles).unwrap();
        fs::write(source.0.join("Raporlar/Islemler.jsonl"), b"{}\n").unwrap();
        let srt = source.0.join("Oturumlar/test.srt");
        fs::write(&srt, b"1\r\n00:00:01,000 --> 00:00:02,000\r\nMerhaba\r\n").unwrap();
        let session = serde_json::json!({"kind":"dizi_inceleme_oturumu", "version":1, "ruleset":"old-ruleset", "reviews":[{"source":srt,"sha256":sha256_file(&srt).unwrap(),"proposals":[]} ]});
        let session_bytes = serde_json::to_vec(&session).unwrap();
        fs::write(source.0.join("Oturumlar/test.inceleme.json"), &session_bytes).unwrap();
        let first = import_user_data(&source.0, &target.0).unwrap();
        assert_eq!((first.copied, first.existing, first.failed), (8,0,0));
        let imported = load_preferences(&target.0.join("Ayarlar/uygulama.json"));
        assert_eq!(imported.theme, "Koyu");
        assert!(!imported.recursive);
        assert_eq!(imported.unknown_fields["future_flag"], true);
        for service in ["tmdb", "omdb"] {
            let relative = format!("Ayarlar/{service}.dpapi");
            assert_eq!(fs::read(source.0.join(&relative)).unwrap(), fs::read(target.0.join(&relative)).unwrap());
            assert_eq!(dpapi_load_token(&target.0.join(&relative)), format!("synthetic-{service}"));
        }
        assert_eq!(fs::read(target.0.join("Ayarlar/arsiv_analiz.json")).unwrap(), cache);
        assert_eq!(fs::read(target.0.join("Ayarlar/profiller.json")).unwrap(), profiles.as_bytes());
        assert_eq!(fs::read(target.0.join("Oturumlar/test.inceleme.json")).unwrap(), session_bytes);
        // Never replay decisions from an incompatible review ruleset automatically.
        assert!(load_and_validate_session(&target.0.join("Oturumlar/test.inceleme.json"), &crate::subtitle::native_ruleset_id()).is_err());
        let again = import_user_data(&source.0, &target.0).unwrap();
        assert_eq!((again.copied, again.existing, again.failed), (0,8,0));
    }

    #[test]
    fn settings_backup_preserves_previous_bytes_on_each_save() {
        let directory = crate::file_safety::tests::TestDirectory::new();
        let path = directory.0.join("Ayarlar").join("uygulama.json");
        save_preferences_atomic(&path, &serde_json::json!({"theme": "Açık", "future": 5})).unwrap();
        for theme in ["Koyu", "Açık"] {
            let previous = fs::read(&path).unwrap();
            let saved = save_preferences_atomic(&path, &serde_json::json!({"theme": theme})).unwrap();
            assert_eq!(saved.theme, theme);
            assert_eq!(load_preferences(&path).unknown_fields["future"], 5);
            assert_eq!(fs::read(path.with_extension("json.bak")).unwrap(), previous);
        }
    }

    #[test]
    fn preferences_clean_preserve_unknown_keys_and_migrate_legacy_data_idempotently() {
        let tmp = std::env::temp_dir().join(format!(
            "mediasist_stage10_set_{:x}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&tmp).unwrap();

        let settings_path = tmp.join("Ayarlar").join("uygulama.json");
        let initial_json = serde_json::json!({
            "theme": "Koyu",
            "window": "GeçersizBoyut",
            "last_width": 9000,
            "future_plugin_flag": "korunmali",
        });
        let saved = save_preferences_atomic(&settings_path, &initial_json).unwrap();
        assert_eq!(saved.theme, "Koyu");
        assert_eq!(saved.window, "Kompakt"); // invalid falls back to default
        assert_eq!(saved.last_width, 4000); // clamped to 4000
        assert_eq!(
            saved.unknown_fields.get("future_plugin_flag"),
            Some(&Value::String("korunmali".into()))
        );

        // Second save without `future_plugin_flag` still preserves it from existing disk file!
        let update_json = serde_json::json!({ "theme": "Açık", "mkv_backup": true });
        let saved2 = save_preferences_atomic(&settings_path, &update_json).unwrap();
        assert_eq!(saved2.theme, "Açık");
        assert!(saved2.mkv_backup);
        assert_eq!(
            saved2.unknown_fields.get("future_plugin_flag"),
            Some(&Value::String("korunmali".into()))
        );
        assert!(settings_path.with_extension("json.bak").is_file());

        // Legacy folder migration copies only Ayarlar, Raporlar, Oturumlar and never overwrites
        let legacy_src = tmp.join("legacy");
        let new_dst = tmp.join("new_appdata");
        fs::create_dir_all(legacy_src.join("Ayarlar")).unwrap();
        fs::create_dir_all(legacy_src.join("Raporlar")).unwrap();
        fs::create_dir_all(legacy_src.join("YabanciKlasor")).unwrap();
        fs::write(legacy_src.join("Ayarlar").join("profiller.json"), b"eski-profil").unwrap();
        fs::write(legacy_src.join("Raporlar").join("r1.csv"), b"rapor1").unwrap();
        fs::write(legacy_src.join("YabanciKlasor").join("gizli.txt"), b"alma").unwrap();

        let count1 = migrate_legacy_user_data(&legacy_src, &new_dst).unwrap();
        assert_eq!(count1, 2);
        assert!(!new_dst.join("YabanciKlasor").exists());

        // Modify target profiller.json and re-run migration -> idempotent, target not overwritten!
        fs::write(new_dst.join("Ayarlar").join("profiller.json"), b"yeni-profil").unwrap();
        let count2 = migrate_legacy_user_data(&legacy_src, &new_dst).unwrap();
        assert_eq!(count2, 0);
        assert_eq!(
            fs::read(new_dst.join("Ayarlar").join("profiller.json")).unwrap(),
            b"yeni-profil"
        );

        // DPAPI round-trip
        let tok_path = tmp.join("Ayarlar").join("tmdb.bin");
        dpapi_save_token(&tok_path, "gizli-anahtar-123").unwrap();
        assert_ne!(fs::read(&tok_path).unwrap(), b"gizli-anahtar-123");
        assert_eq!(dpapi_load_token(&tok_path), "gizli-anahtar-123");

        let _ = fs::remove_dir_all(&tmp);
    }

    #[test]
    #[ignore = "requires archived Python source and its dependencies; run explicitly for migration acceptance"]
    fn stage10_python_and_rust_ruleset_session_and_dpapi_interoperate() {
        let workspace_root = Path::new(env!("CARGO_MANIFEST_DIR"))
            .parent()
            .and_then(Path::parent)
            .expect("workspace root");
        let uygulama_dir = workspace_root.join("uygulama");
        assert!(uygulama_dir.join("IncelemeOturumu.py").is_file(), "Archived Python source required for this parity test");
        let python = std::env::var_os("MEDIASIST_TEST_PYTHON")
            .map(PathBuf::from)
            .unwrap_or_else(|| {
                let venv = workspace_root.join(".venv").join("Scripts").join("python.exe");
                if venv.is_file() {
                    venv
                } else {
                    PathBuf::from("python")
                }
            });

        let tmp = std::env::temp_dir().join(format!(
            "mediasist_stage10_py_diff_{:x}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&tmp).unwrap();

        let rust_tok = tmp.join("rust_to_py.bin");
        dpapi_save_token(&rust_tok, "rust-dpapi-secret-çğöşü").unwrap();

        let srt_path = tmp.join("ornek.srt");
        fs::write(
            &srt_path,
            "1\r\n00:00:01,000 --> 00:00:02,500\r\nhala buradayiz\r\n",
        )
        .unwrap();

        let py_script = r#"
import json, sys
from pathlib import Path

uyg = Path(sys.argv[1])
tmp = Path(sys.argv[2])
sys.path.insert(0, str(uyg))

import IncelemeOturumu, OnarmaOnizleme, PosterMotoru, UygulamaAyarlari

# 1. Read Rust DPAPI token in Python and write Python DPAPI token for Rust
decoded_from_rust = PosterMotoru.load_token(tmp / "rust_to_py.bin")
PosterMotoru.save_token(tmp / "py_to_rust.bin", "python-dpapi-secret-İıÖö")

# 2. Save a real review session in Python and export ruleset_id
rev = OnarmaOnizleme.Review.load(tmp / "ornek.srt")
sess_path = tmp / "oturum.inceleme.json"
IncelemeOturumu.save_session(sess_path, [rev], cursor=None, draft="taslak", visited=[], finished=False)

# 3. Clean preferences in Python
cleaned = UygulamaAyarlari.clean({
    "theme": "Koyu",
    "window": "Bozuk",
    "last_width": 500,
    "last_height": 3000,
    "mkv_backup": True,
})

out = {
    "ruleset": IncelemeOturumu.ruleset_id(),
    "decoded_from_rust": decoded_from_rust,
    "cleaned": cleaned,
}
sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))
"#;

        let out = std::process::Command::new(&python)
            .args(["-B", "-c", py_script])
            .arg(&uygulama_dir)
            .arg(&tmp)
            .output()
            .expect("spawn python settings oracle");
        assert!(
            out.status.success(),
            "python settings oracle failed: {}",
            String::from_utf8_lossy(&out.stderr)
        );
        let py: Value = serde_json::from_slice(&out.stdout).unwrap();

        // Ruleset SHA-256 matches byte-for-byte
        let rust_ruleset = compute_ruleset_id(&uygulama_dir).unwrap();
        assert_eq!(rust_ruleset, py["ruleset"].as_str().unwrap());

        // Bilateral DPAPI interoperability: Python read Rust's token AND Rust reads Python's token!
        assert_eq!(
            py["decoded_from_rust"].as_str().unwrap(),
            "rust-dpapi-secret-çğöşü"
        );
        assert_eq!(
            dpapi_load_token(&tmp.join("py_to_rust.bin")),
            "python-dpapi-secret-İıÖö"
        );

        // Rust validates and loads Python's saved `.inceleme.json` session, and rejects tampered SRT!
        let loaded_sess =
            load_and_validate_session(&tmp.join("oturum.inceleme.json"), &rust_ruleset).unwrap();
        assert_eq!(loaded_sess.draft, "taslak");
        assert_eq!(loaded_sess.reviews.len(), 1);

        fs::write(&srt_path, "1\r\n00:00:01,000 --> 00:00:02,500\r\ndegisti\r\n").unwrap();
        assert!(
            load_and_validate_session(&tmp.join("oturum.inceleme.json"), &rust_ruleset).is_err()
        );

        // Preferences clamping matches Python
        let rust_cleaned = clean_preferences(&serde_json::json!({
            "theme": "Koyu",
            "window": "Bozuk",
            "last_width": 500,
            "last_height": 3000,
            "mkv_backup": true,
        }));
        assert_eq!(rust_cleaned.theme, py["cleaned"]["theme"].as_str().unwrap());
        assert_eq!(
            rust_cleaned.window,
            py["cleaned"]["window"].as_str().unwrap()
        );
        assert_eq!(
            rust_cleaned.last_width,
            py["cleaned"]["last_width"].as_i64().unwrap()
        );
        assert_eq!(
            rust_cleaned.last_height,
            py["cleaned"]["last_height"].as_i64().unwrap()
        );
        assert_eq!(
            rust_cleaned.mkv_backup,
            py["cleaned"]["mkv_backup"].as_bool().unwrap()
        );

        let _ = fs::remove_dir_all(&tmp);
    }
}
