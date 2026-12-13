#![cfg_attr(test, allow(dead_code))]

use crate::{
    contracts::{AppError, ErrorCode},
    settings::{
        AppPreferences, ValidatedSession, dpapi_load_token, dpapi_save_token,
        load_and_validate_session, load_preferences, migrate_legacy_user_data,
        save_preferences_atomic,
    },
    updates::{
        TRUSTED_SIGNING_PUBLIC_KEY, UpdateConfig, VerifiedInstallerItem,
        verify_signed_installer_release,
    },
};
use serde_json::Value;
use std::path::{Path, PathBuf};
use tauri::State;

pub struct DevelopmentSettings {
    pub data_root: Option<PathBuf>,
    pub legacy_root: Option<PathBuf>,
    pub update_config: UpdateConfig,
}

impl DevelopmentSettings {
    pub fn from_environment() -> Self {
        let data_root = std::env::var_os("MEDIASIST_DEV_SETTINGS")
            .map(PathBuf::from)
            .filter(|p| p.is_absolute())
            .or_else(|| {
                std::env::var_os("LOCALAPPDATA")
                    .map(PathBuf::from)
                    .map(|p| p.join("MediAsist"))
            });
        let legacy_root = std::env::var_os("MEDIASIST_DEV_LEGACY_USERDATA")
            .map(PathBuf::from)
            .filter(|p| p.is_absolute());
        Self {
            data_root,
            legacy_root,
            update_config: UpdateConfig::default(),
        }
    }

    fn settings_json_path(&self) -> Result<PathBuf, AppError> {
        let root = self
            .data_root
            .as_ref()
            .ok_or_else(|| err_invalid("Ayarlar klasörü yapılandırılmadı."))?;
        Ok(root.join("Ayarlar").join("uygulama.json"))
    }

    fn token_path(&self, key_name: &str) -> Result<PathBuf, AppError> {
        if !matches!(key_name, "tmdb" | "omdb") {
            return Err(err_invalid("Geçersiz anahtar kimliği."));
        }
        let root = self
            .data_root
            .as_ref()
            .ok_or_else(|| err_invalid("Ayarlar klasörü yapılandırılmadı."))?;
        Ok(root.join("Ayarlar").join(format!("{key_name}.dpapi.bin")))
    }
}

fn err_invalid(msg: &str) -> AppError {
    AppError {
        code: ErrorCode::InvalidInput,
        message: msg.to_owned(),
        retryable: false,
    }
}

#[derive(Clone, Debug, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct SettingsSummaryDto {
    pub preferences: AppPreferences,
    pub trusted_signing_public_key: String,
    pub repository: String,
    pub base_version: String,
    pub has_tmdb_token: bool,
    pub has_omdb_token: bool,
}

#[tauri::command]
pub fn load_development_preferences(
    state: State<'_, DevelopmentSettings>,
) -> Result<SettingsSummaryDto, AppError> {
    let pref = match state.settings_json_path() {
        Ok(p) => load_preferences(&p),
        Err(_) => AppPreferences::default(),
    };
    let has_tmdb = state
        .token_path("tmdb")
        .map(|p| !dpapi_load_token(&p).is_empty())
        .unwrap_or(false);
    let has_omdb = state
        .token_path("omdb")
        .map(|p| !dpapi_load_token(&p).is_empty())
        .unwrap_or(false);

    Ok(SettingsSummaryDto {
        preferences: pref,
        trusted_signing_public_key: TRUSTED_SIGNING_PUBLIC_KEY.to_owned(),
        repository: state.update_config.repository.clone(),
        base_version: state.update_config.version.clone(),
        has_tmdb_token: has_tmdb,
        has_omdb_token: has_omdb,
    })
}

#[tauri::command]
pub fn save_development_preferences(
    preferences: Value,
    state: State<'_, DevelopmentSettings>,
) -> Result<AppPreferences, AppError> {
    let path = state.settings_json_path()?;
    save_preferences_atomic(&path, &preferences).map_err(|e| err_invalid(&e))
}

#[tauri::command]
pub fn save_development_dpapi_token(
    key_name: String,
    token: String,
    state: State<'_, DevelopmentSettings>,
) -> Result<bool, AppError> {
    let trimmed = token.trim();
    if trimmed.is_empty() {
        return Err(err_invalid("Anahtar boş olamaz."));
    }
    let path = state.token_path(&key_name)?;
    dpapi_save_token(&path, trimmed).map_err(|e| err_invalid(&e))?;
    Ok(true)
}

#[tauri::command]
pub fn migrate_development_legacy_userdata(
    state: State<'_, DevelopmentSettings>,
) -> Result<usize, AppError> {
    let src = state
        .legacy_root
        .as_ref()
        .ok_or_else(|| err_invalid("Eski veri klasörü yapılandırılmadı."))?;
    let dst = state
        .data_root
        .as_ref()
        .ok_or_else(|| err_invalid("Hedef veri klasörü yapılandırılmadı."))?;
    migrate_legacy_user_data(src, dst).map_err(|e| err_invalid(&e))
}

#[tauri::command]
pub fn validate_development_session(
    session_relative: String,
    state: State<'_, DevelopmentSettings>,
) -> Result<ValidatedSession, AppError> {
    let root = state
        .data_root
        .as_ref()
        .ok_or_else(|| err_invalid("Veri klasörü yapılandırılmadı."))?;
    if session_relative.is_empty()
        || Path::new(&session_relative).is_absolute()
        || Path::new(&session_relative)
            .components()
            .any(|c| matches!(c, std::path::Component::ParentDir))
    {
        return Err(err_invalid("Geçersiz oturum yolu."));
    }
    load_and_validate_session(&root.join(session_relative), &crate::subtitle::native_ruleset_id()).map_err(|e| err_invalid(&e))
}

#[tauri::command]
pub fn verify_development_release_manifest(
    release: Value,
    manifest_ascii: String,
    signature_hex: String,
    state: State<'_, DevelopmentSettings>,
) -> Result<VerifiedInstallerItem, AppError> {
    verify_signed_installer_release(
        &state.update_config,
        &release,
        &manifest_ascii,
        &signature_hex,
    )
    .map_err(|e| err_invalid(&e))
}
