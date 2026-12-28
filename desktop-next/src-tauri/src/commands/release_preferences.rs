#![cfg_attr(debug_assertions, allow(dead_code))]

use crate::{
    contracts::{AppError, ErrorCode},
    file_safety::{ExistingPathError, inspect_existing, open_parent, windows_relative_path},
    settings::{
        AppPreferences, LegacyImportSummary, PAGES, dpapi_load_token, dpapi_save_token,
        import_user_data, load_preferences, save_preferences_atomic,
    },
    updates::{
        CURRENT_VERSION, DEFAULT_REPOSITORY, TRUSTED_SIGNING_PUBLIC_KEY, UpdateConfig, VerifiedInstallerItem,
        parse_update_version, verify_signed_installer_release, newest_application_release, installer_manifest_urls,
    },
    winhttp::{https_get_strict, https_get_strict_into},
};
use std::{fs::File, path::PathBuf, sync::{Arc, Mutex}};
use tauri::{AppHandle, Manager, Runtime, State, WebviewWindow};

#[derive(Default)]
pub struct PreferencesLock(Arc<Mutex<()>>);

#[derive(Clone, Debug, serde::Deserialize, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ReleasePreferences {
    pub theme: String,
    pub font_size: String,
    pub start_page: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub window: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub subtitle_preview_size: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub subtitle_preview_contrast: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub recursive: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub subtitle_tags: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mkv_backup: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mkv_log: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub delete_source_archives: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub archive_cleanup_mode: Option<String>,
}

impl From<AppPreferences> for ReleasePreferences {
    fn from(preferences: AppPreferences) -> Self {
        let start_page = if PAGES.contains(&preferences.start_page.as_str()) {
            preferences.start_page
        } else {
            "İsimlendirme".into()
        };
        Self {
            theme: preferences.theme,
            font_size: preferences.ui_font_size,
            start_page,
            window: Some(preferences.window),
            subtitle_preview_size: Some(preferences.subtitle_preview_size),
            subtitle_preview_contrast: Some(preferences.subtitle_preview_contrast),
            recursive: Some(preferences.recursive),
            subtitle_tags: Some(preferences.subtitle_tags),
            mkv_backup: Some(preferences.mkv_backup),
            mkv_log: Some(preferences.mkv_log),
            delete_source_archives: Some(preferences.delete_source_archives),
            archive_cleanup_mode: Some(preferences.archive_cleanup_mode),
        }
    }
}

fn settings_error(message: &str) -> AppError {
    AppError { code: ErrorCode::Io, message: message.into(), retryable: true }
}

fn preferences_path<R: Runtime>(app: &AppHandle<R>) -> Result<(PathBuf, Vec<File>), AppError> {
    settings_path(app, "uygulama.json")
}

pub(super) fn settings_path<R: Runtime>(app: &AppHandle<R>, file: &str) -> Result<(PathBuf, Vec<File>), AppError> {
    data_path(app, &format!("Ayarlar/{file}"))
}

pub(super) fn data_path<R: Runtime>(app: &AppHandle<R>, relative: &str) -> Result<(PathBuf, Vec<File>), AppError> {
    let error = || settings_error("Kullanıcı ayarları klasörü açılamadı.");
    let root = app.path().app_local_data_dir().map_err(|_| error())?;
    let parent = root.parent().ok_or_else(error)?;
    let folder = root.file_name().and_then(|part| part.to_str()).ok_or_else(error)?;
    windows_relative_path(folder).map_err(|_| error())?;
    open_parent(parent, &format!("{folder}/{relative}"), true).map_err(|_| error())
}

#[tauri::command]
pub fn load_release_preferences<R: Runtime>(
    app: AppHandle<R>,
    state: State<'_, PreferencesLock>,
) -> Result<ReleasePreferences, AppError> {
    let _lock = state.0.lock().map_err(|_| settings_error("Ayarlar okunamadı."))?;
    let (path, _directories) = preferences_path(&app)?;
    let mut preferences = load_preferences(&path);
    if !path.exists() {
        preferences.theme = "Koyu".into();
    }
    Ok(preferences.into())
}

use std::sync::atomic::{AtomicBool, Ordering};

static LAST_MAXIMIZED: AtomicBool = AtomicBool::new(false);
static SUPPRESS_MAX_SYNC: AtomicBool = AtomicBool::new(false);
static PREVIOUS_NON_MAX_LAYOUT: std::sync::OnceLock<Mutex<String>> = std::sync::OnceLock::new();

fn prev_layout_store() -> &'static Mutex<String> {
    PREVIOUS_NON_MAX_LAYOUT.get_or_init(|| Mutex::new("Kompakt".to_owned()))
}

pub(crate) fn apply_window_layout_to_main<R: Runtime>(app: &AppHandle<R>, prefs: &AppPreferences) {
    let Some(win) = app.get_webview_window("main") else {
        return;
    };
    if prefs.window != "Ekranı kapla"
        && let Ok(mut prev) = prev_layout_store().lock()
    {
        *prev = prefs.window.clone();
    }
    SUPPRESS_MAX_SYNC.store(true, Ordering::SeqCst);
    if prefs.window == "Ekranı kapla" {
        let _ = win.maximize();
        LAST_MAXIMIZED.store(true, Ordering::SeqCst);
        SUPPRESS_MAX_SYNC.store(false, Ordering::SeqCst);
        return;
    }
    let scale = win.scale_factor().unwrap_or(1.0).max(0.5);
    let (area_w, area_h) = win
        .current_monitor()
        .ok()
        .flatten()
        .or_else(|| win.primary_monitor().ok().flatten())
        .map(|m| {
            let sz = m.size();
            (
                ((sz.width as f64) / scale).round() as i64,
                ((sz.height as f64) / scale).round() as i64,
            )
        })
        .unwrap_or((1920, 1080));
    let (base_w, base_h) = match prefs.window.as_str() {
        "Dar" => (1024_i64, 720_i64),
        "Geniş" => (1360_i64, 860_i64),
        "Son boyutu hatırla" => (prefs.last_width, prefs.last_height),
        _ => (1180_i64, 760_i64),
    };
    let target_w = base_w.min(area_w.max(900)).max(900);
    let target_h = base_h.min(400_i64.max(area_h.max(600) - 32)).max(600);
    if win.is_maximized().unwrap_or(false) {
        let _ = win.unmaximize();
    }
    let _ = win.set_size(tauri::Size::Logical(tauri::LogicalSize::new(
        target_w as f64,
        target_h as f64,
    )));
    let _ = win.center();
    LAST_MAXIMIZED.store(false, Ordering::SeqCst);
    SUPPRESS_MAX_SYNC.store(false, Ordering::SeqCst);
}

pub(crate) fn sync_window_maximize_state<R: Runtime>(window: &tauri::Window<R>) {
    use tauri::Emitter;
    if SUPPRESS_MAX_SYNC.load(Ordering::SeqCst) || window.is_minimized().unwrap_or(false) {
        return;
    }
    let is_max = window.is_maximized().unwrap_or(false);
    let was_max = LAST_MAXIMIZED.swap(is_max, Ordering::SeqCst);
    if is_max == was_max {
        return;
    }
    let app = window.app_handle();
    let pref_state = app.try_state::<PreferencesLock>();
    let _lock = pref_state.as_ref().and_then(|s| s.0.lock().ok());
    let Ok((path, _dirs)) = preferences_path(app) else {
        return;
    };
    let mut all = load_preferences(&path);
    let next_layout = if is_max {
        if all.window != "Ekranı kapla"
            && let Ok(mut prev) = prev_layout_store().lock()
        {
            *prev = all.window.clone();
        }
        "Ekranı kapla".to_owned()
    } else {
        prev_layout_store()
            .lock()
            .ok()
            .map(|g| g.clone())
            .filter(|v| v != "Ekranı kapla")
            .unwrap_or_else(|| "Kompakt".to_owned())
    };
    if all.window != next_layout {
        all.window = next_layout.clone();
        if let Ok(values) = serde_json::to_value(&all) {
            let _ = save_preferences_atomic(&path, &values);
        }
    }
    let _ = app.emit("release-window-layout-changed", next_layout);
}

pub(crate) fn apply_saved_window_layout<R: Runtime>(app: &AppHandle<R>) {
    let Ok((path, _dirs)) = preferences_path(app) else {
        return;
    };
    if !path.exists() {
        return;
    }
    let prefs = load_preferences(&path);
    apply_window_layout_to_main(app, &prefs);
}

pub(crate) fn persist_current_window_size<R: Runtime>(window: &tauri::Window<R>) {
    if window.is_minimized().unwrap_or(false) || window.is_maximized().unwrap_or(false) {
        return;
    }
    let Ok(size) = window.inner_size() else {
        return;
    };
    let scale = window.scale_factor().unwrap_or(1.0).max(0.5);
    let w = ((size.width as f64) / scale).round() as i64;
    let h = ((size.height as f64) / scale).round() as i64;
    if w < 640 || h < 480 {
        return;
    }
    let app = window.app_handle();
    let pref_state = app.try_state::<PreferencesLock>();
    let _lock = pref_state.as_ref().and_then(|s| s.0.lock().ok());
    let Ok((path, _dirs)) = preferences_path(app) else {
        return;
    };
    let mut all = load_preferences(&path);
    all.last_width = w.clamp(900, 4000);
    all.last_height = h.clamp(600, 3000);
    if let Ok(values) = serde_json::to_value(&all) {
        let _ = save_preferences_atomic(&path, &values);
    }
}

#[tauri::command]
pub fn save_release_preferences<R: Runtime>(
    app: AppHandle<R>,
    state: State<'_, PreferencesLock>,
    preferences: ReleasePreferences,
) -> Result<ReleasePreferences, AppError> {
    let _lock = state.0.lock().map_err(|_| settings_error("Ayarlar kaydedilemedi."))?;
    let (path, _directories) = preferences_path(&app)?;
    let mut all = load_preferences(&path);
    all.theme = preferences.theme;
    all.ui_font_size = preferences.font_size;
    all.start_page = preferences.start_page;
    let mut should_apply_window = false;
    if let Some(w) = preferences.window {
        should_apply_window = w != "Son boyutu hatırla";
        all.window = w;
        if all.window == "Son boyutu hatırla"
            && let Some(win) = app.get_webview_window("main")
            && !win.is_minimized().unwrap_or(false)
            && !win.is_maximized().unwrap_or(false)
            && let Ok(size) = win.inner_size()
        {
            let scale = win.scale_factor().unwrap_or(1.0).max(0.5);
            all.last_width = (((size.width as f64) / scale).round() as i64).clamp(900, 4000);
            all.last_height = (((size.height as f64) / scale).round() as i64).clamp(600, 3000);
        }
    }
    if let Some(sps) = preferences.subtitle_preview_size {
        all.subtitle_preview_size = sps;
    }
    if let Some(spc) = preferences.subtitle_preview_contrast {
        all.subtitle_preview_contrast = spc;
    }
    if let Some(r) = preferences.recursive {
        all.recursive = r;
    }
    if let Some(st) = preferences.subtitle_tags {
        all.subtitle_tags = st;
    }
    if let Some(mb) = preferences.mkv_backup {
        all.mkv_backup = mb;
    }
    if let Some(ml) = preferences.mkv_log {
        all.mkv_log = ml;
    }
    if let Some(dsa) = preferences.delete_source_archives {
        all.delete_source_archives = dsa;
    }
    if let Some(m) = preferences.archive_cleanup_mode
        && matches!(m.as_str(), "permanent" | "recycle")
    {
        all.archive_cleanup_mode = m;
    }
    let values = serde_json::to_value(&all).map_err(|_| settings_error("Ayarlar hazırlanamadı."))?;
    let saved = save_preferences_atomic(&path, &values).map_err(|message| settings_error(&message))?;
    if should_apply_window {
        apply_window_layout_to_main(&app, &saved);
    }
    Ok(saved.into())
}

#[derive(serde::Serialize)]
pub struct ImportedPreferences {
    summary: LegacyImportSummary,
    preferences: ReleasePreferences,
}

#[tauri::command]
pub async fn import_release_user_data<R: Runtime>(
    window: WebviewWindow<R>,
    app: AppHandle<R>,
    state: State<'_, PreferencesLock>,
) -> Result<ImportedPreferences, AppError> {
    let source = crate::commands::folder_picker::pick_folder(window).await?;
    let target = app.path().app_local_data_dir().map_err(|_| settings_error("Kullanıcı veri klasörü açılamadı."))?;
    let lock = Arc::clone(&state.0);
    tauri::async_runtime::spawn_blocking(move || {
        let _lock = lock.lock().map_err(|_| settings_error("Ayarlar şu anda kullanılıyor."))?;
        let (path, _directories) = preferences_path(&app)?;
        let summary = import_user_data(&source, &target).map_err(|message| settings_error(&message))?;
        Ok(ImportedPreferences { summary, preferences: load_preferences(&path).into() })
    }).await.map_err(|_| settings_error("Veri aktarımı tamamlanamadı."))?
}

#[derive(Clone, Copy, serde::Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum ServiceKey {
    Tmdb,
    Omdb,
    Google,
    Opensubtitles,
    Tvdb,
    Deepl,
    Microsoft,
}

impl ServiceKey {
    fn file(self) -> &'static str {
        match self {
            Self::Tmdb => "tmdb.dpapi",
            Self::Omdb => "omdb.dpapi",
            Self::Google => "google.dpapi",
            Self::Opensubtitles => "opensubtitles.dpapi",
            Self::Tvdb => "tvdb.dpapi",
            Self::Deepl => "deepl.dpapi",
            Self::Microsoft => "microsoft.dpapi",
        }
    }
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub enum ServiceKeyStatus {
    Missing,
    Stored,
    Unreadable,
}

#[derive(serde::Serialize)]
pub struct ServiceKeyStatuses {
    tmdb: ServiceKeyStatus,
    omdb: ServiceKeyStatus,
    google: ServiceKeyStatus,
    opensubtitles: ServiceKeyStatus,
    tvdb: ServiceKeyStatus,
    deepl: ServiceKeyStatus,
    microsoft: ServiceKeyStatus,
}

fn key_status<R: Runtime>(app: &AppHandle<R>, service: ServiceKey) -> Result<ServiceKeyStatus, AppError> {
    let (path, _directories) = settings_path(app, service.file())?;
    let root = path.parent().ok_or_else(|| settings_error("Anahtar klasörü açılamadı."))?;
    Ok(match inspect_existing(root, service.file()) {
        Ok(info) if info.is_file() && info.len() <= 128 * 1024 => {
            if dpapi_load_token(&path).is_empty() { ServiceKeyStatus::Unreadable } else { ServiceKeyStatus::Stored }
        }
        Err(ExistingPathError::Io { source, .. }) if source.kind() == std::io::ErrorKind::NotFound => ServiceKeyStatus::Missing,
        _ => ServiceKeyStatus::Unreadable,
    })
}

#[tauri::command]
pub fn load_release_service_keys<R: Runtime>(
    app: AppHandle<R>,
    state: State<'_, PreferencesLock>,
) -> Result<ServiceKeyStatuses, AppError> {
    let _lock = state.0.lock().map_err(|_| settings_error("Anahtar durumu okunamadı."))?;
    Ok(ServiceKeyStatuses {
        tmdb: key_status(&app, ServiceKey::Tmdb)?,
        omdb: key_status(&app, ServiceKey::Omdb)?,
        google: key_status(&app, ServiceKey::Google)?,
        opensubtitles: key_status(&app, ServiceKey::Opensubtitles)?,
        tvdb: key_status(&app, ServiceKey::Tvdb)?,
        deepl: key_status(&app, ServiceKey::Deepl)?,
        microsoft: key_status(&app, ServiceKey::Microsoft)?,
    })
}

#[tauri::command]
pub fn save_release_service_key<R: Runtime>(
    app: AppHandle<R>,
    state: State<'_, PreferencesLock>,
    service: ServiceKey,
    token: String,
) -> Result<ServiceKeyStatus, AppError> {
    let token = token.trim();
    if token.is_empty() || token.len() > 4096 || token.chars().any(char::is_control) {
        return Err(AppError {
            code: ErrorCode::InvalidInput, message: "Geçerli bir servis anahtarı girin.".into(), retryable: true,
        });
    }
    let _lock = state.0.lock().map_err(|_| settings_error("Anahtar kaydedilemedi."))?;
    let (path, _directories) = settings_path(&app, service.file())?;
    dpapi_save_token(&path, token).map_err(|message| settings_error(&message))?;
    Ok(ServiceKeyStatus::Stored)
}

#[tauri::command]
pub fn remove_release_service_key<R: Runtime>(
    app: AppHandle<R>,
    state: State<'_, PreferencesLock>,
    service: ServiceKey,
) -> Result<ServiceKeyStatus, AppError> {
    let error = || settings_error("Servis anahtarı silinemedi.");
    let _lock = state.0.lock().map_err(|_| error())?;
    let (path, _directories) = settings_path(&app, service.file())?;
    let root = path.parent().ok_or_else(error)?;
    match inspect_existing(root, service.file()) {
        Ok(info) if info.is_file() => match std::fs::remove_file(&path) {
            Ok(()) => {}
            Err(cause) if cause.kind() == std::io::ErrorKind::NotFound => {}
            Err(_) => return Err(error()),
        },
        Err(ExistingPathError::Io { source, .. }) if source.kind() == std::io::ErrorKind::NotFound => {}
        _ => return Err(error()),
    }
    Ok(ServiceKeyStatus::Missing)
}

pub(crate) fn load_stored_service_key<R: Runtime>(app: &AppHandle<R>, service: ServiceKey) -> Option<String> {
    let (path, _directories) = settings_path(app, service.file()).ok()?;
    let token = dpapi_load_token(&path);
    let trimmed = token.trim();
    if trimmed.is_empty() {
        None
    } else {
        Some(trimmed.to_owned())
    }
}

pub(crate) fn load_stored_google_api_key<R: Runtime>(app: &AppHandle<R>) -> Option<String> {
    load_stored_service_key(app, ServiceKey::Google)
}

#[tauri::command]
pub fn reveal_release_service_key<R: Runtime>(
    app: AppHandle<R>,
    state: State<'_, PreferencesLock>,
    service: ServiceKey,
) -> Result<String, AppError> {
    let _lock = state.0.lock().map_err(|_| settings_error("Anahtar okunamadı."))?;
    let (path, _directories) = settings_path(&app, service.file())?;
    let token = dpapi_load_token(&path);
    if token.trim().is_empty() {
        return Err(settings_error("Kayıtlı servis anahtarı okunamadı."));
    }
    Ok(token.trim().to_owned())
}

#[tauri::command]
pub fn copy_release_service_key<R: Runtime>(
    app: AppHandle<R>,
    state: State<'_, PreferencesLock>,
    service: ServiceKey,
) -> Result<(), AppError> {
    use std::io::Write;
    use std::os::windows::process::CommandExt;
    use std::process::{Command, Stdio};

    let _lock = state.0.lock().map_err(|_| settings_error("Servis anahtarı okunamadı."))?;
    let (path, _directories) = settings_path(&app, service.file())?;
    let token = crate::settings::dpapi_load_token(&path);
    let trimmed = token.trim();
    if trimmed.is_empty() {
        return Err(settings_error("Kayıtlı servis anahtarı bulunamadı."));
    }
    let mut child = Command::new("clip.exe")
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .creation_flags(0x0800_0000)
        .spawn()
        .map_err(|_| settings_error("Pano aracı başlatılamadı."))?;
    if let Some(mut stdin) = child.stdin.take() {
        stdin.write_all(trimmed.as_bytes()).map_err(|_| settings_error("Anahtar panoya yazılamadı."))?;
    }
    let status = child.wait().map_err(|_| settings_error("Pano işlemi tamamlanamadı."))?;
    if !status.success() {
        return Err(settings_error("Anahtar panoya kopyalanamadı."));
    }
    Ok(())
}

#[derive(Clone, Debug, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ReleaseTrustInfoDto {
    pub trusted_signing_public_key: String,
    pub repository: String,
    pub base_version: String,
    pub open_components_on_startup: bool,
}

#[tauri::command]
pub fn get_release_trust_info() -> ReleaseTrustInfoDto {
    let open_components_on_startup = std::env::args().any(|a| a == "--bilesen-kurulum");
    ReleaseTrustInfoDto {
        trusted_signing_public_key: TRUSTED_SIGNING_PUBLIC_KEY.to_owned(),
        repository: DEFAULT_REPOSITORY.to_owned(),
        base_version: CURRENT_VERSION.to_owned(),
        open_components_on_startup,
    }
}

#[derive(Clone, Debug, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct OnlineUpdateCheckDto {
    pub status: String,
    pub current_version: String,
    pub latest_version: Option<String>,
    pub verified_installer: Option<VerifiedInstallerItem>,
}

#[tauri::command]
pub async fn check_release_online_updates() -> Result<OnlineUpdateCheckDto, AppError> {
    tauri::async_runtime::spawn_blocking(check_online_sync)
        .await.map_err(|_| settings_error("Güncelleme denetimi tamamlanamadı."))?
}

fn check_online_sync() -> Result<OnlineUpdateCheckDto, AppError> {
        let cfg = UpdateConfig::default();
        let mut releases = Vec::new();
        let mut complete = false;
        for page in 1..=20 {
            let url = format!("https://api.github.com/repos/{}/releases?per_page=100&page={page}", cfg.repository);
            let resp = https_get_strict(&url, &["api.github.com"], &[("Accept", "application/vnd.github+json")], 12_000, 16 * 1024 * 1024)
                .map_err(|m| settings_error(&m))?;
            if resp.status != 200 {
                return Err(settings_error(&format!("GitHub güncelleme sunucusu HTTP {} döndürdü.", resp.status)));
            }
            let entries: Vec<serde_json::Value> = serde_json::from_slice(&resp.body)
                .map_err(|_| settings_error("GitHub sürüm listesi çözümlenemedi."))?;
            let last = entries.len() < 100;
            releases.extend(entries.into_iter().filter(|r| r["tag_name"].as_str().is_some_and(|t| t.starts_with(&cfg.tag_prefix))));
            if last { complete = true; break; }
        }
        if !complete { return Err(settings_error("Yayın tarama sınırına ulaşıldı; güncellik doğrulanamadı.")); }
        let Some(release) = newest_application_release(&cfg, &releases).map_err(|m| settings_error(&m))? else {
            return Ok(OnlineUpdateCheckDto {
                status: "MediAsist için uygun kararlı yayın bulunamadı; güncellik doğrulanamadı.".to_owned(),
                current_version: cfg.version, latest_version: None, verified_installer: None,
            });
        };
        let tag = release["tag_name"].as_str().ok_or_else(|| settings_error("Yayın etiketi eksik."))?;
        let raw_ver = tag.strip_prefix(&cfg.tag_prefix).ok_or_else(|| settings_error("Yayın etiketi geçersiz."))?;
        let cur_t = parse_update_version(&cfg.version).map_err(|m| settings_error(&m))?;
        let new_t = parse_update_version(raw_ver).map_err(|m| settings_error(&m))?;
        if new_t <= cur_t {
            return Ok(OnlineUpdateCheckDto {
                status: format!("Uygulama güncel ({}).", cfg.version),
                current_version: cfg.version,
                latest_version: Some(raw_ver.to_owned()),
                verified_installer: None,
            });
        }

        let (m_url, s_url) = installer_manifest_urls(&cfg, release, raw_ver).map_err(|m| settings_error(&m))?;
        let allowed = ["github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"];
        let m_resp = https_get_strict(&m_url, &allowed, &[], 10_000, 16_384).map_err(|m| settings_error(&m))?;
        let s_resp = https_get_strict(&s_url, &allowed, &[], 10_000, 4_096).map_err(|m| settings_error(&m))?;
        if m_resp.status != 200 || s_resp.status != 200 { return Err(settings_error("İmzalı yayın ekleri indirilemedi.")); }
        let m_str = String::from_utf8(m_resp.body).map_err(|_| settings_error("Manifest ASCII değil."))?;
        let s_str = String::from_utf8(s_resp.body).map_err(|_| settings_error("İmza metni geçersiz."))?;
        let verified = verify_signed_installer_release(&cfg, release, &m_str, s_str.trim())
            .map_err(|m| settings_error(&format!("İmza doğrulaması reddedildi: {m}")))?;
        Ok(OnlineUpdateCheckDto {
            status: format!("Yeni imzalı sürüm doğrulandı: {}", verified.version),
            current_version: cfg.version,
            latest_version: Some(verified.version.clone()),
            verified_installer: Some(verified),
        })
}

/// Never accepts a URL or a manifest from the renderer. Recheck the signed
/// release and require the exact version/digest the user approved. The native
/// picker chooses the destination; only a fully verified EXE is published.
#[tauri::command]
pub async fn download_release_installer<R: Runtime>(
    window: WebviewWindow<R>, expected_version: String, expected_sha256: String,
) -> Result<String, AppError> {
    let folder = crate::commands::folder_picker::pick_folder(window).await?;
    tauri::async_runtime::spawn_blocking(move || {
        let item = check_online_sync()?.verified_installer.ok_or_else(|| settings_error("Doğrulanmış yeni kurulum paketi bulunamadı."))?;
        if item.version != expected_version || item.sha256 != expected_sha256 {
            return Err(settings_error("Yayın değişti; yeniden denetleyip onaylayın."));
        }
        download_verified_to_folder(&folder, &item)
    }).await.map_err(|_| settings_error("Kurulum paketi indirilemedi."))?
}

fn download_verified_to_folder(folder: &std::path::Path, item: &VerifiedInstallerItem) -> Result<String, AppError> {
    download_verified_with(folder, item, |consume| {
        https_get_strict_into(&item.url, &["github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"], &[], 30_000, item.size, consume)
    })
}

fn download_verified_with(
    folder: &std::path::Path, item: &VerifiedInstallerItem,
    fetch: impl FnOnce(&mut dyn FnMut(&[u8]) -> Result<(), String>) -> Result<u16, String>,
) -> Result<String, AppError> {
    use std::{fs::OpenOptions, io::Write, os::windows::fs::OpenOptionsExt, sync::atomic::{AtomicBool, AtomicU64, Ordering}};
    use sha2::{Digest, Sha256};
    static NEXT: AtomicU64 = AtomicU64::new(0);
    crate::file_safety::check_destination(folder, &item.name)
        .map_err(|_| settings_error("Hedef dosya mevcut veya güvenli değil."))?;
    let nonce = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_err(|_| settings_error("Sistem saati geçersiz."))?.as_nanos();
    let name = format!("mediasist-update-{}-{nonce:x}-{}.part", std::process::id(), NEXT.fetch_add(1, Ordering::Relaxed));
    let (stage, _parents) = open_parent(folder, &name, false).map_err(|_| settings_error("İndirme klasörü güvenli değil."))?;
    let mut file = OpenOptions::new().write(true).create_new(true).share_mode(0).open(&stage)
        .map_err(|_| settings_error("Geçici indirme dosyası oluşturulamadı."))?;
    let result = (|| {
        let mut hash = Sha256::new();
        let mut size = 0u64;
        let status = fetch(&mut |chunk| {
            size = size.checked_add(chunk.len() as u64).ok_or("İndirme boyutu geçersiz.")?;
            if size > item.size { return Err("İndirme imzalı boyut sınırını aştı.".into()); }
            file.write_all(chunk).map_err(|_| "İndirme dosyası yazılamadı.".to_owned())?;
            hash.update(chunk); Ok(())
        }).map_err(|m| settings_error(&m))?;
        let digest: [u8; 32] = hash.finalize().into();
        let hex: String = digest.iter().map(|byte| format!("{byte:02x}")).collect();
        if status != 200 || size != item.size || hex != item.sha256 { return Err(settings_error("İndirilen dosyanın boyutu veya SHA-256 değeri imzalı manifestle eşleşmiyor.")); }
        file.sync_all().map_err(|_| settings_error("İndirme diske yazılamadı."))?;
        Ok(())
    })();
    drop(file);
    let published = result.and_then(|()| {
        let cancel = AtomicBool::new(false);
        let mut opened = crate::file_safety::open_existing_file(folder, &name).map_err(|_| settings_error("Geçici dosya doğrulanamadı."))?;
        let fingerprint = opened.fingerprint(&cancel).map_err(|_| settings_error("Geçici dosya özeti hesaplanamadı."))?;
        let hex: String = fingerprint.sha256.iter().map(|byte| format!("{byte:02x}")).collect();
        if fingerprint.size != item.size || hex != item.sha256 { return Err(settings_error("Geçici dosya doğrulama sırasında değişti.")); }
        drop(opened);
        crate::file_safety::publish_prepared(folder, &name, &item.name, &fingerprint, &cancel)
            .map_err(|_| settings_error("Doğrulanmış dosya yayımlanamadı; mevcut dosyalar korundu."))?;
        Ok(folder.join(&item.name).to_string_lossy().into_owned())
    });
    if published.is_err() { let _ = std::fs::remove_file(&stage); }
    published
}

#[tauri::command]
pub fn verify_release_signed_manifest(
    release: serde_json::Value,
    manifest_ascii: String,
    signature_hex: String,
) -> Result<VerifiedInstallerItem, AppError> {
    let cfg = UpdateConfig::default();
    verify_signed_installer_release(&cfg, &release, &manifest_ascii, &signature_hex)
        .map_err(|m| AppError {
            code: ErrorCode::InvalidInput,
            message: m,
            retryable: false,
        })
}

#[cfg(windows)]
fn run_reg_hidden(args: &[&str]) -> bool {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    std::process::Command::new("reg.exe")
        .args(args)
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .map(|out| out.status.success())
        .unwrap_or(false)
}

const CONTEXT_MENU_TARGETS: &[(&str, &str)] = &[
    (r"HKCU\Software\Classes\Directory\shell\MediAsist", "%V"),
    (r"HKCU\Software\Classes\SystemFileAssociations\.mkv\shell\MediAsist", "%1"),
    (r"HKCU\Software\Classes\SystemFileAssociations\.srt\shell\MediAsist", "%1"),
    (r"HKCU\Software\Classes\SystemFileAssociations\.rar\shell\MediAsist", "%1"),
    (r"HKCU\Software\Classes\SystemFileAssociations\.zip\shell\MediAsist", "%1"),
];

#[tauri::command]
pub fn get_windows_context_menu_status() -> Result<bool, AppError> {
    #[cfg(windows)]
    {
        Ok(run_reg_hidden(&["query", CONTEXT_MENU_TARGETS[0].0]))
    }
    #[cfg(not(windows))]
    {
        Ok(false)
    }
}

#[tauri::command]
pub fn set_windows_context_menu(enabled: bool) -> Result<bool, AppError> {
    #[cfg(windows)]
    {
        if enabled {
            let exe = std::env::current_exe()
                .map_err(|_| settings_error("Uygulama yürütülebilir yolu okunamadı."))?;
            let exe_str = exe.to_string_lossy();
            let icon_val = format!("\"{exe_str}\",0");
            for (key, arg) in CONTEXT_MENU_TARGETS {
                let cmd_key = format!(r"{key}\command");
                let cmd_val = format!("\"{exe_str}\" \"{arg}\"");
                if !run_reg_hidden(&["add", key, "/ve", "/d", "MediAsist ile Aç", "/f"])
                    || !run_reg_hidden(&["add", key, "/v", "Icon", "/d", &icon_val, "/f"])
                    || !run_reg_hidden(&["add", &cmd_key, "/ve", "/d", &cmd_val, "/f"])
                {
                    return Err(settings_error("Windows sağ tık menüsü kaydedilemedi."));
                }
            }
            Ok(true)
        } else {
            for (key, _) in CONTEXT_MENU_TARGETS {
                let _ = run_reg_hidden(&["delete", key, "/f"]);
            }
            Ok(false)
        }
    }
    #[cfg(not(windows))]
    {
        let _ = enabled;
        Ok(false)
    }
}

#[cfg(test)]
mod updater_download_tests {
    use super::*;
    use crate::file_safety::tests::TestDirectory;
    use crate::media::remux::sha256_bytes;

    #[test]
    fn verified_download_only_publishes_exact_signed_bytes_and_never_overwrites() {
        let root = TestDirectory::new();
        let bytes = b"isolated test payload, never executed";
        let item = VerifiedInstallerItem { name: "Custom-Installer.exe".into(), version: "10.30.0".into(), tag: "MediAsist-v10.30.0".into(),
            url: String::new(), size: bytes.len() as u64, sha256: sha256_bytes(bytes), manifest: String::new(), signature: String::new() };
        // Partial, altered, oversized and unsuccessful responses leave no files.
        for (body, status) in [(&bytes[..4], 200u16), (&b"altered payload"[..], 200), (&b"too large and not matching the signed payload at all"[..], 200), (&bytes[..], 503)] {
            assert!(download_verified_with(&root.0, &item, |consume| { consume(body)?; Ok(status) }).is_err());
            assert_eq!(std::fs::read_dir(&root.0).unwrap().count(), 0);
        }
        let saved = download_verified_with(&root.0, &item, |consume| { consume(&bytes[..10])?; consume(&bytes[10..])?; Ok(200) }).unwrap();
        assert_eq!(std::fs::read(saved).unwrap(), bytes);
        assert!(download_verified_with(&root.0, &item, |_| panic!("existing destination must prevent network fetch")).is_err());
        assert_eq!(std::fs::read_dir(&root.0).unwrap().count(), 1);
    }
}
